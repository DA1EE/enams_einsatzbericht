"""Helfer 'streuung': Schwankung des Pegels zwischen aufeinanderfolgenden Messungen (Muster M8, Funktion F9).

Je Band und Tag die Kurzzeitstreuung: MAD der Differenzen aufeinanderfolgender Messungen (Abstand höchstens 1,5
Messschritte) geteilt durch √2. Ein einzelner Schaltvorgang trägt nur zwei Differenzen bei und ändert den Wert kaum;
eine Impuls- oder Lastquelle (Motor, Dimmer, Plasma-TV, Funken) lässt ihn deutlich steigen. Bezug ist der Median der
Tageswerte des Zeitraums (mindestens min_tage Tage). Ein Tag fällt auf, wenn seine Streuung mindestens faktor-mal so
hoch und mindestens min_db ist. Auffällige Bänder desselben Tages ergeben ein Merkmal.
Zeitbereich (ab 0.2.0): von der ersten bis zur letzten Messung des Tages, die in die Kennzahl eingeht, plus einen
Messschritt; an einem vollständigen Tag 00:00–24:00 UTC. Bis 0.1.1 immer der ganze UTC-Tag, auch wenn ein Teil des
Tages ohne Messungen war.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, mad, z
from . import helfer

STANDARD = {"factor": 2.5, "min_db": 1.0, "min_days": 3, "min_pairs": 36}


def kurzzeit(zeiten: list[dt.datetime], pegel: np.ndarray, schritt: dt.timedelta,
             min_paare: int) -> dict[dt.date, tuple[float, dt.datetime, dt.datetime]]:
    """Je Tag: Kurzzeitstreuung und erste bzw. letzte Messung dieses Tages, die in ein Paar eingeht."""
    diffs: dict[dt.date, list[float]] = {}
    grenzen: dict[dt.date, tuple[dt.datetime, dt.datetime]] = {}
    for i in range(1, len(zeiten)):
        if zeiten[i] - zeiten[i - 1] <= 1.5 * schritt and not np.isnan(pegel[i]) and not np.isnan(pegel[i - 1]):
            d = zeiten[i].date()
            diffs.setdefault(d, []).append(pegel[i] - pegel[i - 1])
            erste = zeiten[i - 1] if zeiten[i - 1].date() == d else zeiten[i]     # Paar über Mitternacht
            a, b = grenzen.get(d, (erste, zeiten[i]))
            grenzen[d] = (min(a, erste), max(b, zeiten[i]))
    return {d: (float(mad(np.array(x)) / np.sqrt(2)), *grenzen[d]) for d, x in diffs.items() if len(x) >= min_paare}


@helfer("streuung", "0.2.1", "Kurzzeitstreuung des Pegels je Band und Tag gegen den Median des Zeitraums", ("ERHOEHTE_STREUUNG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("streuung", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    je_tag: dict[dt.date, list[tuple[dict, dt.datetime, dt.datetime]]] = {}      # je Tag: Band, erste, letzte Messung
    for r in bandpegel(k.spektren, k.cfg):
        s = kurzzeit(r.zeiten, r.pegel, schritt, p["min_pairs"])
        if len(s) < p["min_days"]:
            continue
        typisch = float(np.median([v for v, _, _ in s.values()]))
        for d, (v, erste, letzte) in s.items():
            if v >= p["min_db"] and v >= p["factor"] * typisch:
                je_tag.setdefault(d, []).append(({**r.kennzahlen, "streuung_db": round(v, 2), "typisch_db": round(typisch, 2)},
                                                 erste, letzte))
    out = []
    for d, eintraege in sorted(je_tag.items()):
        baender = sorted((b for b, _, _ in eintraege), key=lambda b: b["von_mhz"])
        tag0 = dt.datetime.combine(d, dt.time(), dt.timezone.utc)
        start = max(tag0, min(a for _, a, _ in eintraege))
        ende = min(tag0 + dt.timedelta(days=1), max(b for _, _, b in eintraege) + schritt)
        teil = "" if (start, ende) == (tag0, tag0 + dt.timedelta(days=1)) else \
            f" (Messungen {start:%H:%M}–{'24:00' if ende == tag0 + dt.timedelta(days=1) else f'{ende:%H:%M}'} UTC)"
        liste = ", ".join(f"{b['band']} {z(b['streuung_db'])} dB statt {z(b['typisch_db'])} dB" for b in baender)
        out.append(mm.Merkmal("Erhöhte Streuung", "info",
                              f"Pegel schwankt am {d:%d.%m.}{teil} stark von Messung zu Messung ({liste}) – Impuls- oder Lastquelle?",
                              [(start, ende)], kategorie="ERHOEHTE_STREUUNG",
                              kennzahlen={"bereiche": baender, "von_mhz": baender[0]["von_mhz"],
                                          "bis_mhz": max(b["bis_mhz"] for b in baender)},
                              gliederung=[mm.punkt("Pegel schwankt stark von Messung zu Messung (Streuung statt typisch):",
                                                   *(f"{b['band']} {z(b['streuung_db'])} dB statt {z(b['typisch_db'])} dB"
                                                     for b in baender)),
                                          mm.punkt("Impuls- oder Lastquelle?")]))
    return out
