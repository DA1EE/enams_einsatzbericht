"""Helfer 'streuung': Schwankung des Pegels zwischen aufeinanderfolgenden Messungen (Muster M8, Funktion F9).

Je Band und Tag die Kurzzeitstreuung: MAD der Differenzen aufeinanderfolgender Messungen (Abstand höchstens 1,5
Messschritte) geteilt durch √2. Ein einzelner Schaltvorgang trägt nur zwei Differenzen bei und ändert den Wert kaum;
eine Impuls- oder Lastquelle (Motor, Dimmer, Plasma-TV, Funken) lässt ihn deutlich steigen. Bezug ist der Median der
Tageswerte des Zeitraums (mindestens min_tage Tage). Ein Tag fällt auf, wenn seine Streuung mindestens faktor-mal so
hoch und mindestens min_db ist. Auffällige Bänder desselben Tages ergeben ein Merkmal.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, mad, z
from . import helfer

STANDARD = {"faktor": 2.5, "min_db": 1.0, "min_tage": 3, "min_paare": 36}


def kurzzeit(zeiten: list[dt.datetime], pegel: np.ndarray, schritt: dt.timedelta, min_paare: int) -> dict[dt.date, float]:
    diffs: dict[dt.date, list[float]] = {}
    for i in range(1, len(zeiten)):
        if zeiten[i] - zeiten[i - 1] <= 1.5 * schritt and not np.isnan(pegel[i]) and not np.isnan(pegel[i - 1]):
            diffs.setdefault(zeiten[i].date(), []).append(pegel[i] - pegel[i - 1])
    return {d: float(mad(np.array(x)) / np.sqrt(2)) for d, x in diffs.items() if len(x) >= min_paare}


@helfer("streuung", "0.1.0", "Kurzzeitstreuung des Pegels je Band und Tag gegen den Median des Zeitraums", ("ERHOEHTE_STREUUNG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("streuung", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    je_tag: dict[dt.date, list[dict]] = {}
    for r in bandpegel(k.spektren, k.cfg):
        s = kurzzeit(r.zeiten, r.pegel, schritt, p["min_paare"])
        if len(s) < p["min_tage"]:
            continue
        typisch = float(np.median(list(s.values())))
        for d, v in s.items():
            if v >= p["min_db"] and v >= p["faktor"] * typisch:
                je_tag.setdefault(d, []).append({**r.kennzahlen, "streuung_db": round(v, 2), "typisch_db": round(typisch, 2)})
    out = []
    for d, baender in sorted(je_tag.items()):
        baender.sort(key=lambda b: b["von_mhz"])
        start = dt.datetime.combine(d, dt.time(), dt.timezone.utc)
        liste = ", ".join(f"{b['band']} {z(b['streuung_db'])} dB statt {z(b['typisch_db'])} dB" for b in baender)
        out.append(mm.Merkmal("Erhöhte Streuung", "info",
                              f"Pegel schwankt am {d:%d.%m.} stark von Messung zu Messung ({liste}) – Impuls- oder Lastquelle?",
                              [(start, start + dt.timedelta(days=1))], kategorie="ERHOEHTE_STREUUNG",
                              kennzahlen={"bereiche": baender, "von_mhz": baender[0]["von_mhz"],
                                          "bis_mhz": max(b["bis_mhz"] for b in baender)}))
    return out
