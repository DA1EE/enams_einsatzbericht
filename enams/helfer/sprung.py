"""Helfer 'sprung': dauerhafte Pegelstufe ab einem Zeitpunkt je Band (Muster M11, Funktion F10).

Verfahren je Band (binäre Segmentierung, robust mit Medianen):
1. Residuum = Pegel − Tagesform (Median derselben Tageszeit über alle Tage, nachdem jeder Tag um seinen Median
   bereinigt wurde): Der Tagesgang ist herausgerechnet, die Stufe bleibt zur richtigen Uhrzeit stehen.
2. Kandidaten durch binäre Segmentierung: In einem Abschnitt ist der Teilungspunkt mit dem größten Betrag von
   Median danach − Median davor der Kandidat (mindestens min_stunden Daten auf beiden Seiten); beide Teile werden bis
   zur Tiefe max_tiefe erneut geteilt.
3. Rückkehr: Fällt der Pegel nach der Stufe bis zum nächsten Kandidaten wieder zurück (Teilung des Abschnitts danach
   mit mindestens min_rueckkehr_stunden Daten auf beiden Seiten, Gegensprung mindestens schwelle_db, danach höchstens
   die halbe Stufe vom Pegel davor entfernt), endet die Stufe dort.
4. Prüfung jedes Kandidaten gegen die Abschnitte bis zu den benachbarten Kandidaten (danach höchstens bis zur Rückkehr):
   Residuum der Messungen danach, bezogen auf den Tagesgang der Messungen davor. Die Stufe zählt, wenn ihr Median
   mindestens schwelle_db beträgt und an mindestens min_anteil_tage der Tage danach mindestens die halbe Stufe in
   dieselbe Richtung erreicht wird (dauerhaft, kein einzelnes Ereignis). Gemeldet werden höchstens max_spruenge Stufen
   je Band, die größten zuerst.
4a. Nachbarvergleich (ab 0.4.0): Eine Quelle, ein Gerätefehler oder ein Umbau ändert auch das Rauschen neben dem Band,
   Funkbetrieb im Band (z. B. ein Contest über zwei Tage) nicht. Das Rauschen daneben (aenderung.nachbarpegel) wird je Seite
   gemessen wie die Stufe selbst, über dieselben Messungen gegen den Tagesgang davor. Im Mittel beider Seiten muss es sich
   um mindestens beside_min_fraction der Stufe in dieselbe Richtung ändern. Eine Stufe, die daran scheitert, begrenzt auch
   keine andere und zählt nicht zu max_spruenge. Ohne Daten neben dem Band entfällt die Prüfung.
5. Genaue Lage und Dauer nach der Mehrheit (ab 0.3.0): Der Teilungspunkt liegt oft Stunden neben der Stufe, weil sich die
   Mediane in ihrer Nähe kaum ändern. Deshalb zählt jede Messung zu dem Pegel, auf dessen Seite der Mitte zwischen
   beiden sie liegt. Die Stufe liegt dort, wo die wenigsten Messungen auf der falschen Seite liegen. Ein Pegel hält so
   lange an, wie seine Messungen die des anderen am deutlichsten überwiegen (größter Unterschied der Anzahlen):
   Einzelne Ausreißer beenden ihn nicht, ein Überschuss des anderen Pegels von min_stunden Daten schon. Beide Pegel
   müssen mindestens min_stunden Daten anhalten; sonst ist es ein Ereignis und keine dauerhafte Stufe.
6. Zeitbereich (ab 0.3.0, vorher nur die Messung an der Stufe): die Zeit mit dem höheren Pegel, denn dann ist der Störer
   aktiv. Steigt der Pegel, reicht sie von der Stufe bis zu ihrem Ende: Rückkehr (Dauer nach 5, danach mindestens
   min_rueckkehr_stunden Daten), nächste Stufe oder Ende der Daten. Sinkt er, liegt sie vor der Stufe, frühestens ab der
   letzten Änderung davor; kehrt er danach auf den höheren Pegel zurück, zählt auch die Zeit ab der Rückkehr.
Geschaltete Ereignisse von wenigen Stunden findet der Helfer aenderung, auch solche mit offenem Ende vor einer Datenlücke;
hier geht es um neue Geräte, Defekte oder Abschaltungen, die mindestens min_stunden anhalten.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, basislinie, nanmedian, slot, z
from . import NichtPruefbar, helfer, zu_wenige
from .aenderung import nachbarreihe

STANDARD = {"threshold_db": 3.0, "min_hours": 24, "min_fraction_days": 0.8, "max_jumps": 3, "max_depth": 3,
            "min_return_hours": 2, "beside_min_fraction": 0.4}


def teilung(werte: np.ndarray, n_min: int) -> tuple[int, float] | None:
    """Index (erste Messung danach) und Stufe mit dem größten Betrag; None, wenn zu kurz."""
    if werte.size < 2 * n_min:
        return None
    best = (None, 0.0)
    for i in range(n_min, werte.size - n_min + 1):
        d = float(np.median(werte[i:]) - np.median(werte[:i]))
        if abs(d) > abs(best[1]):
            best = (i, d)
    return best if best[0] is not None else None


def tagesform(zeiten: list, werte: np.ndarray, raster_min: int) -> np.ndarray:
    """Form des Tagesgangs ohne Pegel, für jede Messung: Median je Tageszeit über die um ihren Tagesmedian bereinigten
    Tage. Eine Stufe verschiebt nur den Pegel ihrer Tage und bleibt deshalb im Residuum werte − tagesform stehen."""
    tage = np.array([t.date().toordinal() for t in zeiten])
    bereinigt = werte.astype(float).copy()
    for d in np.unique(tage):
        m = tage == d
        bereinigt[m] -= nanmedian(werte[m])
    return basislinie(zeiten, bereinigt, raster_min)


def gegen_vorher(zeiten: list, reihe: np.ndarray, i: int, raster_min: int) -> np.ndarray:
    """Measurements from index i on minus the daily course of those before (Schritt 4); NaN where that has no value."""
    vorher = {slot(t, raster_min): b for t, b in zip(zeiten[:i], basislinie(zeiten[:i], reihe[:i], raster_min))}
    return np.array([x - vorher.get(slot(t, raster_min), np.nan) for t, x in zip(zeiten[i:], reihe[i:])])


def stufe_daneben(zeiten: list, neben: np.ndarray | None, i: int, raster_min: int) -> float | None:
    """Change of the noise beside the band (2, n) at the step i in dB, mean of the two sides (Schritt 4a); None without data."""
    seiten = [] if neben is None else [nanmedian(gegen_vorher(zeiten, s, i, raster_min)) for s in neben]
    return float(np.nanmean(seiten)) if np.isfinite(seiten).any() else None


def pruefe_stufe(zeiten: list, pegel: np.ndarray, i: int, raster_min: int, p: dict, neben: np.ndarray | None = None) -> dict | None:
    rest = gegen_vorher(zeiten, pegel, i, raster_min)
    if np.isnan(rest).all():
        return None
    stufe = float(nanmedian(rest))
    if abs(stufe) < p["threshold_db"]:
        return None
    tage = sorted({t.date() for t in zeiten[i:]})
    je_tag = [nanmedian(rest[[k for k, t in enumerate(zeiten[i:]) if t.date() == d]]) for d in tage]
    je_tag = [x for x in je_tag if not np.isnan(x)]
    anteil = float(np.mean([x * np.sign(stufe) >= abs(stufe) / 2 for x in je_tag])) if je_tag else 0.0
    if anteil < p["min_fraction_days"]:
        return None
    daneben = stufe_daneben(zeiten, neben, i, raster_min)
    return {"stufe_db": round(stufe, 1), "anteil_tage": round(anteil, 2), "tage_danach": len(je_tag),
            "daneben_db": None if daneben is None else round(daneben, 1),
            "nur_im_band": daneben is not None and bool(daneben * np.sign(stufe) < p["beside_min_fraction"] * abs(stufe))}


def anhaltend(auf_seite: np.ndarray, n_min: int) -> int:
    """How long a level lasts (Schritt 5): length of the first part in which the measurements on its side (True) outweigh the
    others most clearly; a majority of n_min others ends it."""
    summe = np.cumsum(np.r_[0, np.where(auf_seite, 1, -1)])
    vorbei = np.maximum.accumulate(summe) - summe >= n_min
    return int(np.argmax(summe[:np.argmax(vorbei)] if vorbei.any() else summe))


def genaue_lage(auf_neuer_seite: np.ndarray) -> int:
    """Index at which the new level begins (Schritt 5): there the fewest measurements lie on the wrong side."""
    return int(np.argmin(np.cumsum(np.r_[0, np.where(auf_neuer_seite, 1, -1)])))


def rueckkehr(res: np.ndarray, a: int, i: int, b: int, p: dict, n_rueck: int, n_min: int) -> int | None:
    """Index, ab dem der Pegel nach der Stufe bei i wieder beim Pegel davor liegt (Schritt 3); None ohne Rückkehr."""
    k = teilung(res[i:b], n_rueck)
    if k is None:
        return None
    j = i + k[0]
    vor, neu, danach = (float(np.median(x)) for x in (res[a:i], res[i:j], res[j:b]))
    if np.sign(k[1]) == np.sign(neu - vor) or abs(k[1]) < p["threshold_db"] or abs(danach - vor) > abs(neu - vor) / 2:
        return None
    return i + anhaltend((res[i:b] > (vor + neu) / 2) == (neu > vor), n_min)


def zeitbereich(res: np.ndarray, zeiten: list, s: dict, grenze: int, n_rueck: int, n_min: int) -> dict:
    """End of the confirmed step s and the ranges with the higher level (Schritt 6); grenze: index of the next step or of
    the end of the data."""
    i, mitte, steigt = s["index"], s["mitte"], s["stufe_db"] > 0
    ende = i + anhaltend((res[i:grenze] > mitte) == steigt, n_min)
    if grenze - ende < n_rueck:                                     # zu kurz für eine Rückkehr
        ende = grenze
    aktiv = [(i, ende)] if steigt else [(i - s["davor"], i), (ende, ende + anhaltend(res[ende:grenze] > mitte, n_min))]
    return {"bis": zeiten[ende - 1], "bis_ende": ende == res.size, "zurueck": ende < grenze, "seit_beginn": i == s["davor"],
            "aktiv": [(zeiten[v], zeiten[w - 1]) for v, w in aktiv if w > v]}


def stufen(zeiten: list, pegel: np.ndarray, raster_min: int, p: dict, neben: np.ndarray | None = None) -> tuple[list[dict], list[dict]]:
    """Lasting steps of the level of one band and those rejected only because the noise beside the band stays the same (radio
    operation in the band, Schritt 4a); neben: noise below and above the band at the same times, (2, n)."""
    n_min = int(p["min_hours"] * 60 / raster_min)
    ok = ~np.isnan(pegel)
    zs, ps, nb = [t for t, o in zip(zeiten, ok) if o], pegel[ok], None if neben is None else neben[:, ok]
    if ps.size < 2 * n_min:
        return [], []
    res = ps - tagesform(zs, ps, raster_min)
    punkte: list[int] = []
    offen = [(0, ps.size, 0)]
    while offen:
        a, b, tiefe = offen.pop()
        k = teilung(res[a:b], n_min) if tiefe < p["max_depth"] else None
        if k is None:
            continue
        punkte.append(a + k[0])
        offen += [(a, a + k[0], tiefe + 1), (a + k[0], b, tiefe + 1)]
    punkte.sort()
    grenzen = [0, *punkte, ps.size]
    out, verworfen, zuletzt = [], [], 0                                      # zuletzt: letzte bestätigte Stufe oder Rückkehr
    n_rueck = int(p["min_return_hours"] * 60 / raster_min)
    for n, i in enumerate(punkte, start=1):
        a, b = grenzen[n - 1], grenzen[n + 1]
        e = rueckkehr(res, a, i, b, p, n_rueck, n_min)
        s = pruefe_stufe(zs[a:e or b], ps[a:e or b], i - a, raster_min, p, None if nb is None else nb[:, a:e or b])
        if not s:
            continue
        steigt, mitte = s["stufe_db"] > 0, float(np.median(res[a:i]) + np.median(res[i:e or b])) / 2
        i = a + genaue_lage((res[a:e or b] > mitte) == steigt)
        davor = anhaltend((res[zuletzt:i][::-1] > mitte) != steigt, n_min)
        danach = anhaltend((res[i:e] > mitte) == steigt, n_min)
        if min(davor, danach) < n_min:                              # ein Pegel hält zu kurz an: Ereignis
            continue
        if s["nur_im_band"]:
            verworfen.append({**s, "zeitpunkt": zs[i]})
            continue
        out.append({**s, "zeitpunkt": zs[i], "index": i, "mitte": mitte, "davor": davor})
        zuletzt = e or i
    out = sorted(sorted(out, key=lambda x: -abs(x["stufe_db"]))[:p["max_jumps"]], key=lambda x: x["zeitpunkt"])
    for x, folgende in zip(out, [*out[1:], None]):            # gilt bis zur Rückkehr bzw. nächsten bestätigten Stufe
        x.update(zeitbereich(res, zs, x, folgende["index"] if folgende else ps.size, n_rueck, n_min))
    return out, verworfen


@helfer("sprung", "0.4.1", "Dauerhafte Pegelstufe ab einem Zeitpunkt je Band (binäre Segmentierung), bestätigt durch das Rauschen daneben",
        ("PEGELSPRUNG_DAUERHAFT",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("sprung", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    out, reihen = [], bandpegel(k.spektren, k.cfg)
    stunden = max((int((~np.isnan(r.pegel)).sum()) for r in reihen), default=0) * k.raster_min / 60
    if stunden < 2 * p["min_hours"]:
        raise NichtPruefbar(zu_wenige("Messwerte für", f"{int(stunden)} h", f"{2 * p['min_hours']} h"))
    for r in reihen:
        bestaetigt, verworfen = stufen(r.zeiten, r.pegel, k.raster_min, p, nachbarreihe(k.nachbarn, r.lo_hz, r.hi_hz, r.zeiten))
        for s in verworfen:
            k.verworfen.setdefault("PEGELSPRUNG_DAUERHAFT", []).append({
                "zeitpunkt": s["zeitpunkt"].isoformat(), **r.kennzahlen, "stufe_db": s["stufe_db"], "daneben_db": s["daneben_db"],
                "grund": mm.NUR_IM_BAND})
        for s in bestaetigt:
            t = s["zeitpunkt"]
            richtung = "steigt" if s["stufe_db"] > 0 else "sinkt"
            bis = "bis zum Ende des Zeitraums" if s["bis_ende"] else f"bis {s['bis']:%d.%m. %H:%M} UTC" + (
                ", danach wieder auf dem Pegel davor" if s["zurueck"] else "")
            tage = f"an {round(s['anteil_tage'] * 100)} % der {s['tage_danach']} Tage"
            frage, davor = "neues Gerät, Defekt oder Änderung am Messaufbau?", ""
            if s["stufe_db"] < 0:
                seit = "Beginn des Zeitraums" if s["seit_beginn"] else f"{s['aktiv'][0][0]:%d.%m. %H:%M} UTC"
                davor = f"Störer vermutlich davor (seit {seit}){' und ab der Rückkehr' if len(s['aktiv']) > 1 else ''} aktiv"
                frage = "Abschaltung, Reparatur oder Änderung am Messaufbau?"
            text = (f"{r.name}: Pegel {richtung} ab {t:%d.%m. %H:%M} UTC um {z(abs(s['stufe_db']))} dB und bleibt so {bis} "
                    f"({tage}){'; ' + davor if davor else ''} – {frage}")
            kz = {**r.kennzahlen, "stufe_db": s["stufe_db"], **({} if s["daneben_db"] is None else {"daneben_db": s["daneben_db"]}),
                  "anteil_tage": s["anteil_tage"], "tage_danach": s["tage_danach"],
                  "zeitpunkt": t.isoformat(), "bis": s["bis"].isoformat(), "rueckkehr": s["zurueck"]}
            gliederung = [mm.punkt(f"{r.name}: Pegel {richtung} um {z(abs(s['stufe_db']))} dB"),
                          mm.punkt(f"ab {t:%d.%m. %H:%M} UTC, bleibt so {bis}"),
                          mm.punkt(tage), *([mm.punkt(davor)] if davor else []), mm.punkt(frage)]
            out.append(mm.Merkmal("Dauerhafter Pegelsprung", "warnung", text, [(v, w + schritt) for v, w in s["aktiv"]],
                                  kategorie="PEGELSPRUNG_DAUERHAFT", kennzahlen=kz, gliederung=gliederung))
    return out
