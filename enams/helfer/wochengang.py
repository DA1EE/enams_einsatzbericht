"""Helfer 'wochengang': Werktage gegen Wochenende je Band (Muster M6, Funktion F8).

Je Band und Stunde der Ortszeit im Fenster stunden (Default 06–18 Uhr) der Median über die Werktage (Mo–Fr) minus
der Median über Samstag und Sonntag. Liegt der Median dieser Differenzen mindestens schwelle_db über oder unter null
und zeigen mindestens min_anteil der Stunden in dieselbe Richtung, entsteht ein Merkmal: werktags höher spricht für
Gewerbe oder Arbeitszeiten, am Wochenende höher für Haushalte. Photovoltaik und Dauerverbraucher unterscheiden nicht
zwischen Werktag und Wochenende. Voraussetzung: mindestens min_workdays Werktage und min_weekends Wochen, in deren Fenster
an Werktagen und am Wochenende je sechs Messungen liegen, sonst ist nichts prüfbar; jede dieser Wochen für sich (ihr
Wochenende gegen ihre Werktage) muss mindestens die halbe Schwelle in dieselbe Richtung erreichen. Mit nur einem
Wochenende ließe sich ein Wochenmuster nicht von einer Änderung im Lauf der Woche (neues Gerät, Wetterlage) trennen.
Feiertage werden nicht berücksichtigt.
"""
from __future__ import annotations
import datetime as dt, math
from zoneinfo import ZoneInfo
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, nanmedian, z
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"threshold_db": 3.0, "min_workdays": 3, "min_weekends": 2, "hours": [6, 18],
            "min_fraction": 0.7, "timezone": "Europe/Berlin"}


def vergleich(zeiten: list[dt.datetime], pegel: np.ndarray, tz: ZoneInfo, p: dict) -> dict | None:
    """Workdays against weekends for one band; None = no weekly pattern. Too few data for a comparison: NichtPruefbar."""
    lokal = [t.astimezone(tz) for t in zeiten]
    ok = ~np.isnan(pegel)
    werktag = np.array([t.weekday() < 5 for t in lokal])
    stunde = np.array([t.hour for t in lokal])
    tage_wt = {t.date() for t, w, o in zip(lokal, werktag, ok) if w and o}
    tage_we = {t.date() for t, w, o in zip(lokal, werktag, ok) if not w and o}
    im_fenster = ok & (stunde >= p["hours"][0]) & (stunde < p["hours"][1])
    kws, wochen = [t.isocalendar()[:2] for t in lokal], {}
    for kw in sorted(set(kws)):
        w = np.array([x == kw for x in kws]) & im_fenster
        if (w & werktag).sum() >= 6 and (w & ~werktag).sum() >= 6:
            wochen[f"{kw[0]}-W{kw[1]:02d}"] = round(float(nanmedian(pegel[w & werktag]) - nanmedian(pegel[w & ~werktag])), 1)
    if len(wochen) < p["min_weekends"]:
        raise NichtPruefbar(zu_wenige("Wochen mit Werktagen und Wochenende", len(wochen), p["min_weekends"]))
    if len(tage_wt) < p["min_workdays"]:
        raise NichtPruefbar(zu_wenige("Werktage", len(tage_wt), p["min_workdays"]))
    diffs = []
    for h in range(*p["hours"]):
        a, b = ok & werktag & (stunde == h), ok & ~werktag & (stunde == h)
        if a.sum() >= 3 and b.sum() >= 2:
            diffs.append(float(nanmedian(pegel[a]) - nanmedian(pegel[b])))
    noetig = math.ceil((p["hours"][1] - p["hours"][0]) / 2)
    if len(diffs) < noetig:
        raise NichtPruefbar(zu_wenige("Stunden mit Messwerten an Werktagen und am Wochenende", len(diffs), noetig))
    d = float(np.median(diffs))
    gleich = np.mean(np.sign(diffs) == np.sign(d)) if d else 0.0
    if abs(d) < p["threshold_db"] or gleich < p["min_fraction"]:
        return None
    if not all(x * np.sign(d) >= p["threshold_db"] / 2 for x in wochen.values()):
        return None
    return {"werktag_minus_wochenende_db": round(d, 1), "anteil_stunden": round(float(gleich), 2), "je_woche_db": wochen,
            "werktage": len(tage_wt), "wochenendtage": len(tage_we), "stunden": f"{p['hours'][0]:02d}–{p['hours'][1]:02d}"}


@helfer("wochengang", "0.1.3", "Werktage gegen Wochenende je Band zu Arbeitszeiten (Ortszeit)", ("WOCHENMUSTER",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("wochengang", {}).items() if x in STANDARD}, **parameter}
    tz = ZoneInfo(p["timezone"])
    out, reihen, gruende = [], bandpegel(k.spektren, k.cfg), []
    for r in reihen:
        try:
            v = vergleich(r.zeiten, r.pegel, tz, p)
        except NichtPruefbar as grund:
            gruende.append(grund)
            continue
        if not v:
            continue
        hoch_werktags = v["werktag_minus_wochenende_db"] > 0
        a, b = p["hours"]
        spans = []
        for d in sorted({t.astimezone(tz).date() for t in r.zeiten}):
            if (d.weekday() < 5) == hoch_werktags:
                spans.append((dt.datetime.combine(d, dt.time(a), tz).astimezone(dt.timezone.utc),
                              dt.datetime.combine(d, dt.time(b), tz).astimezone(dt.timezone.utc)))
        text = (f"{r.name}: {'werktags' if hoch_werktags else 'am Wochenende'} {v['stunden']} Uhr Ortszeit um "
                f"{z(abs(v['werktag_minus_wochenende_db']))} dB höher als {'am Wochenende' if hoch_werktags else 'werktags'} "
                f"({v['werktage']} Werktage, {v['wochenendtage']} Tage am Wochenende, {len(v['je_woche_db'])} Wochen gleichsinnig) – "
                + ("Hinweis auf Gewerbe oder Arbeitszeiten" if hoch_werktags else "Hinweis auf Haushalte"))
        gliederung = [mm.punkt(f"{r.name}: {'werktags' if hoch_werktags else 'am Wochenende'} {v['stunden']} Uhr Ortszeit um "
                               f"{z(abs(v['werktag_minus_wochenende_db']))} dB höher als {'am Wochenende' if hoch_werktags else 'werktags'}"),
                      mm.punkt(f"{v['werktage']} Werktage, {v['wochenendtage']} Tage am Wochenende, "
                               f"{len(v['je_woche_db'])} Wochen gleichsinnig"),
                      mm.punkt("Hinweis auf Gewerbe oder Arbeitszeiten" if hoch_werktags else "Hinweis auf Haushalte")]
        out.append(mm.Merkmal("Wochenmuster", "info", text, spans, kategorie="WOCHENMUSTER", kennzahlen={**r.kennzahlen, **v},
                              gliederung=gliederung))
    if len(gruende) == len(reihen):                                 # in no band
        raise gruende[0] if gruende else NichtPruefbar("keine Messwerte in den Bändern")
    return out
