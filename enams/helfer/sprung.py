"""Helfer 'sprung': dauerhafte Pegelstufe ab einem Zeitpunkt je Band (Muster M11, Funktion F10).

Verfahren je Band (binäre Segmentierung, robust mit Medianen):
1. Residuum = Pegel − Tagesform (Median derselben Tageszeit über alle Tage, nachdem jeder Tag um seinen Median
   bereinigt wurde): Der Tagesgang ist herausgerechnet, die Stufe bleibt zur richtigen Uhrzeit stehen.
2. Kandidaten durch binäre Segmentierung: In einem Abschnitt ist der Teilungspunkt mit dem größten Betrag von
   Median danach − Median davor der Kandidat (mindestens min_stunden Daten auf beiden Seiten); beide Teile werden bis
   zur Tiefe max_tiefe erneut geteilt.
3. Prüfung jedes Kandidaten gegen die Abschnitte bis zu den benachbarten Kandidaten: Residuum der Messungen danach,
   bezogen auf den Tagesgang der Messungen davor. Die Stufe zählt, wenn ihr Median mindestens schwelle_db beträgt und
   an mindestens min_anteil_tage der Tage danach mindestens die halbe Stufe in dieselbe Richtung erreicht wird
   (dauerhaft, kein einzelnes Ereignis). Gemeldet werden höchstens max_spruenge Stufen je Band, die größten zuerst.
Geschaltete Ereignisse von wenigen Stunden findet der Helfer aenderung; hier geht es um neue Geräte, Defekte oder
Abschaltungen, die mindestens min_stunden anhalten.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, basislinie, nanmedian, z
from . import helfer

STANDARD = {"schwelle_db": 3.0, "min_stunden": 24, "min_anteil_tage": 0.8, "max_spruenge": 3, "max_tiefe": 3}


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


def pruefe_stufe(zeiten: list, pegel: np.ndarray, i: int, raster_min: int, p: dict) -> dict | None:
    vorher = basislinie(zeiten[:i], pegel[:i], raster_min)
    slots_vorher = {((t.hour * 60 + t.minute) // raster_min): b for t, b in zip(zeiten[:i], vorher)}
    rest = np.array([pegel[j] - slots_vorher.get((t.hour * 60 + t.minute) // raster_min, np.nan)
                     for j, t in enumerate(zeiten[i:], start=i)])
    if np.isnan(rest).all():
        return None
    stufe = float(nanmedian(rest))
    if abs(stufe) < p["schwelle_db"]:
        return None
    tage = sorted({t.date() for t in zeiten[i:]})
    je_tag = [nanmedian(rest[[k for k, t in enumerate(zeiten[i:]) if t.date() == d]]) for d in tage]
    je_tag = [x for x in je_tag if not np.isnan(x)]
    anteil = float(np.mean([x * np.sign(stufe) >= abs(stufe) / 2 for x in je_tag])) if je_tag else 0.0
    if anteil < p["min_anteil_tage"]:
        return None
    return {"stufe_db": round(stufe, 1), "anteil_tage": round(anteil, 2), "tage_danach": len(je_tag)}


def stufen(zeiten: list, pegel: np.ndarray, raster_min: int, p: dict) -> list[dict]:
    n_min = int(p["min_stunden"] * 60 / raster_min)
    ok = ~np.isnan(pegel)
    zs, ps = [t for t, o in zip(zeiten, ok) if o], pegel[ok]
    if ps.size < 2 * n_min:
        return []
    res = ps - tagesform(zs, ps, raster_min)
    punkte: list[int] = []
    offen = [(0, ps.size, 0)]
    while offen:
        a, b, tiefe = offen.pop()
        k = teilung(res[a:b], n_min) if tiefe < p["max_tiefe"] else None
        if k is None:
            continue
        punkte.append(a + k[0])
        offen += [(a, a + k[0], tiefe + 1), (a + k[0], b, tiefe + 1)]
    punkte.sort()
    grenzen = [0, *punkte, ps.size]
    out = []
    for n, i in enumerate(punkte, start=1):
        a, b = grenzen[n - 1], grenzen[n + 1]
        s = pruefe_stufe(zs[a:b], ps[a:b], i - a, raster_min, p)
        if s:
            out.append({**s, "zeitpunkt": zs[i], "index": i})
    out = sorted(sorted(out, key=lambda x: -abs(x["stufe_db"]))[:p["max_spruenge"]], key=lambda x: x["zeitpunkt"])
    for x, folgende in zip(out, [*out[1:], None]):            # gilt bis zur nächsten bestätigten Stufe
        ende = folgende["index"] if folgende else ps.size
        x.update(bis=zs[ende - 1], bis_ende=folgende is None)
        del x["index"]
    return out


@helfer("sprung", "0.1.0", "Dauerhafte Pegelstufe ab einem Zeitpunkt je Band (binäre Segmentierung)", ("PEGELSPRUNG_DAUERHAFT",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("sprung", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    out = []
    for r in bandpegel(k.spektren, k.cfg):
        for s in stufen(r.zeiten, r.pegel, k.raster_min, p):
            t = s["zeitpunkt"]
            richtung = "steigt" if s["stufe_db"] > 0 else "sinkt"
            bis = "bis zum Ende des Zeitraums" if s["bis_ende"] else f"bis {s['bis']:%d.%m. %H:%M} UTC"
            text = (f"{r.name}: Pegel {richtung} ab {t:%d.%m. %H:%M} UTC um {z(abs(s['stufe_db']))} dB und bleibt so {bis} "
                    f"(an {round(s['anteil_tage'] * 100)} % der {s['tage_danach']} Tage) – neues Gerät, Defekt, Abschaltung "
                    "oder Änderung am Messaufbau?")
            kz = {**r.kennzahlen, "stufe_db": s["stufe_db"], "anteil_tage": s["anteil_tage"], "tage_danach": s["tage_danach"],
                  "zeitpunkt": t.isoformat(), "bis": s["bis"].isoformat()}
            out.append(mm.Merkmal("Dauerhafter Pegelsprung", "warnung", text, [(t, t + schritt)],
                                  kategorie="PEGELSPRUNG_DAUERHAFT", kennzahlen=kz))
    return out
