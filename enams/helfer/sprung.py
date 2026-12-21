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
   Vorher werden Zeitpunkt und Ende jedes Kandidaten genau bestimmt (Schritte 2a und 2b).
2a. Genauer Zeitpunkt am Rand der Daten: Eine Stufe, nach der bis zum Ende der Daten weniger als min_stunden Daten
   folgen, kann die Segmentierung nicht an ihren Ort legen; der Kandidat landet früher (am Beginn der Daten umgekehrt
   später). Liegt ein Kandidat weniger als 2·min_stunden Daten vor dem Ende (nach dem Beginn), wird zwischen ihm und
   dem Ende (Beginn) die scharfe Kante gesucht (Kantenerkennung wie im Helfer aenderung, auf dem Residuum), deren
   Sprung in derselben Richtung mindestens die halbe grobe Stufe und schwelle_db erreicht und die die Stufe erklärt:
   Zwischen Kandidat und einer späteren Kante liegt der Pegel noch beim Pegel davor, zwischen einer früheren Kante und
   dem Kandidaten schon beim Pegel danach (jeweils höchstens die halbe Stufe entfernt). Die größte solche Kante
   bestimmt den Zeitpunkt; ohne sie (allmählicher Übergang) bleibt der Zeitpunkt der Segmentierung. Zwischen zwei Kandidaten gilt
   das nicht: Eine Stufe, die weniger als min_stunden vor dem nächsten Kandidaten liegt, wäre ohnehin ein Ereignis.
2b. Rückkehr: Fällt der Pegel nach der Stufe bis zum nächsten Kandidaten wieder zurück (Teilung des Abschnitts danach
   mit mindestens min_rueckkehr_stunden Daten auf beiden Seiten, Gegensprung mindestens schwelle_db, danach höchstens
   die halbe Stufe vom Pegel davor entfernt), endet die Stufe dort; genau bei der größten scharfen Gegenkante von
   mindestens der halben Stufe und schwelle_db, nach der der Pegel beim Pegel davor liegt (sonst beim Teilungspunkt).
   Nach 2a und 2b müssen vor und nach dem genauen Zeitpunkt (bis zum Ende der Stufe) weiterhin mindestens min_stunden
   Daten liegen; sonst war es keine dauerhafte Stufe.
Geschaltete Ereignisse von wenigen Stunden findet der Helfer aenderung, auch solche mit offenem Ende vor einer Datenlücke;
hier geht es um neue Geräte, Defekte oder Abschaltungen, die mindestens min_stunden anhalten.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, basislinie, nanmedian, z
from . import helfer
from .aenderung import kanten, STANDARD as KANTEN

STANDARD = {"threshold_db": 3.0, "min_hours": 24, "min_fraction_days": 0.8, "max_jumps": 3, "max_depth": 3,
            "min_return_hours": 2}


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
    if abs(stufe) < p["threshold_db"]:
        return None
    tage = sorted({t.date() for t in zeiten[i:]})
    je_tag = [nanmedian(rest[[k for k, t in enumerate(zeiten[i:]) if t.date() == d]]) for d in tage]
    je_tag = [x for x in je_tag if not np.isnan(x)]
    anteil = float(np.mean([x * np.sign(stufe) >= abs(stufe) / 2 for x in je_tag])) if je_tag else 0.0
    if anteil < p["min_fraction_days"]:
        return None
    return {"stufe_db": round(stufe, 1), "anteil_tage": round(anteil, 2), "tage_danach": len(je_tag)}


def feinlage(res: np.ndarray, zeiten: list, a: int, b: int, i: int, n_min: int, raster_min: int, p: dict) -> int:
    """Genauer Zeitpunkt einer Stufe (Schritt 2a). Nur für einen Kandidaten i, der weniger als 2·n_min Messungen vor dem
    Ende der Daten liegt (letzter Abschnitt, b = Ende), bzw. nach ihrem Beginn (erster Abschnitt, a = 0): Gesucht wird
    zwischen i und dem Ende bzw. Beginn die größte scharfe Kante in Richtung der Stufe mit mindestens der halben groben
    Stufe und schwelle_db, die die Stufe erklärt: Zwischen i und einer späteren Kante liegt der Pegel noch beim Pegel
    davor, zwischen einer früheren Kante und i schon beim Pegel danach (jeweils höchstens die halbe Stufe entfernt).
    Sonst bleibt i."""
    vor, nach = float(np.median(res[a:i])), float(np.median(res[i:b]))
    grob = nach - vor
    w = KANTEN["window"]
    lo = 0 if a == 0 and i < 2 * n_min else max(a, i - w)
    hi = b if b == res.size and b - i < 2 * n_min else min(b, i + w)
    if lo == max(a, i - w) and hi == min(b, i + w):
        return i
    ks = kanten(res[lo:hi], zeiten[lo:hi], dt.timedelta(minutes=raster_min), {**KANTEN, "threshold_db": max(p["threshold_db"], abs(grob) / 2)})
    passend = []
    for k in ks:
        j = lo + k["i"]
        if np.sign(k["sprung"]) != np.sign(grob):
            continue
        if abs(j - i) > KANTEN["window"]:
            zwischen = float(np.median(res[i:j] if j > i else res[j:i]))
            if abs(zwischen - (vor if j > i else nach)) > abs(grob) / 2:
                continue
        passend.append((abs(k["sprung"]), j))
    return max(passend)[1] if passend else i


def rueckkehr(res: np.ndarray, zeiten: list, a: int, i: int, b: int, p: dict, n_rueck: int, raster_min: int) -> int | None:
    """Index, ab dem der Pegel nach der Stufe bei i wieder beim Pegel davor liegt (Schritt 2b); None ohne Rückkehr.
    Genau liegt die Rückkehr bei der größten scharfen Gegenkante (mindestens die halbe Stufe und schwelle_db), nach der der Pegel bis b
    beim Pegel davor liegt; ohne solche Kante beim Teilungspunkt."""
    k = teilung(res[i:b], n_rueck)
    if k is None:
        return None
    j = i + k[0]
    vor, oben, danach = (float(np.median(x)) for x in (res[a:i], res[i:j], res[j:b]))
    stufe = oben - vor
    if np.sign(k[1]) == np.sign(stufe) or abs(k[1]) < p["threshold_db"] or abs(danach - vor) > abs(stufe) / 2:
        return None
    ks = kanten(res[i:b], zeiten[i:b], dt.timedelta(minutes=raster_min), {**KANTEN, "threshold_db": max(p["threshold_db"], abs(stufe) / 2)})
    passend = [(abs(x["sprung"]), i + x["i"]) for x in ks if np.sign(x["sprung"]) != np.sign(stufe)
               and abs(float(np.median(res[i + x["i"]:b])) - vor) <= abs(stufe) / 2]
    return max(passend)[1] if passend else j


def stufen(zeiten: list, pegel: np.ndarray, raster_min: int, p: dict) -> list[dict]:
    n_min = int(p["min_hours"] * 60 / raster_min)
    ok = ~np.isnan(pegel)
    zs, ps = [t for t, o in zip(zeiten, ok) if o], pegel[ok]
    if ps.size < 2 * n_min:
        return []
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
    out = []
    n_rueck = int(p["min_return_hours"] * 60 / raster_min)
    for n, i in enumerate(punkte, start=1):
        a, b = grenzen[n - 1], grenzen[n + 1]
        i = feinlage(res, zs, a, b, i, n_min, raster_min, p)
        e = rueckkehr(res, zs, a, i, b, p, n_rueck, raster_min)
        if i - a < n_min or (e or b) - i < n_min:                   # zu kurz: Ereignis, keine dauerhafte Stufe
            continue
        s = pruefe_stufe(zs[a:e or b], ps[a:e or b], i - a, raster_min, p)
        if s:
            out.append({**s, "zeitpunkt": zs[i], "index": i, "rueckkehr": e})
    out = sorted(sorted(out, key=lambda x: -abs(x["stufe_db"]))[:p["max_jumps"]], key=lambda x: x["zeitpunkt"])
    for x, folgende in zip(out, [*out[1:], None]):            # gilt bis zur Rückkehr bzw. nächsten bestätigten Stufe
        ende = min(x["rueckkehr"] or ps.size, folgende["index"] if folgende else ps.size)
        x.update(bis=zs[ende - 1], bis_ende=ende == ps.size, zurueck=ende == x["rueckkehr"])
        del x["index"], x["rueckkehr"]
    return out


@helfer("sprung", "0.2.2", "Dauerhafte Pegelstufe ab einem Zeitpunkt je Band (binäre Segmentierung)", ("PEGELSPRUNG_DAUERHAFT",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("sprung", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    out = []
    for r in bandpegel(k.spektren, k.cfg):
        for s in stufen(r.zeiten, r.pegel, k.raster_min, p):
            t = s["zeitpunkt"]
            richtung = "steigt" if s["stufe_db"] > 0 else "sinkt"
            bis = "bis zum Ende des Zeitraums" if s["bis_ende"] else f"bis {s['bis']:%d.%m. %H:%M} UTC" + (
                ", danach wieder auf dem Pegel davor" if s["zurueck"] else "")
            text = (f"{r.name}: Pegel {richtung} ab {t:%d.%m. %H:%M} UTC um {z(abs(s['stufe_db']))} dB und bleibt so {bis} "
                    f"(an {round(s['anteil_tage'] * 100)} % der {s['tage_danach']} Tage) – neues Gerät, Defekt, Abschaltung "
                    "oder Änderung am Messaufbau?")
            kz = {**r.kennzahlen, "stufe_db": s["stufe_db"], "anteil_tage": s["anteil_tage"], "tage_danach": s["tage_danach"],
                  "zeitpunkt": t.isoformat(), "bis": s["bis"].isoformat(), "rueckkehr": s["zurueck"]}
            gliederung = [mm.punkt(f"{r.name}: Pegel {richtung} um {z(abs(s['stufe_db']))} dB"),
                          mm.punkt(f"ab {t:%d.%m. %H:%M} UTC, bleibt so {bis}"),
                          mm.punkt(f"an {round(s['anteil_tage'] * 100)} % der {s['tage_danach']} Tage"),
                          mm.punkt("neues Gerät, Defekt, Abschaltung oder Änderung am Messaufbau?")]
            out.append(mm.Merkmal("Dauerhafter Pegelsprung", "warnung", text, [(t, t + schritt)],
                                  kategorie="PEGELSPRUNG_DAUERHAFT", kennzahlen=kz, gliederung=gliederung))
    return out
