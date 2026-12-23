"""Helfer 'eingriffe': misst die Wirkung eines protokollierten Eingriffs vor Ort auf den Rauschpegel.

Für jeden Eingriff (z. B. "Wallbox ausgeschaltet um 19:00") und jeden untersuchten Frequenzbereich:
Median des Pegels über alle Bins in den Messungen eines Fensters vor dem Schaltzeitpunkt gegen das
Fenster danach. Bei Eingriffen mit Ende wird zusätzlich das Wiedereinschalten bewertet.
Ändert sich der Pegel um mehr als die Schwelle, entsteht ein Merkmal: Hinweis darauf, dass das
geschaltete Gerät zur Störung beiträgt (oder nicht, wenn sich nichts ändert).
Eingriffe mit eigenem Funkbetrieb sind keine Störquelle und werden nicht bewertet; ihre Sperrzeiten sind in den
Spektren maskiert und fehlen deshalb auch in den Fenstern anderer Eingriffe.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from . import helfer

STANDARD = {"window_min": 30, "threshold_db": 3.0, "min_measurements": 2}


def _median(sp, von, bis):
    """Median des Pegels und Zahl der Messungen mit Pegel (maskierte Messungen zählen nicht)."""
    j = [i for i, t in enumerate(sp.zeiten_utc) if von <= t < bis and np.isfinite(sp.werte_dbuvm[:, i]).any()]
    return (float(np.nanmedian(sp.werte_dbuvm[:, j])), len(j)) if j else (np.nan, 0)


@helfer("eingriffe", "0.3.1", "Pegel vor und nach jedem protokollierten Eingriff je Frequenzbereich", ("EINGRIFF_WIRKUNG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **k.cfg.get("eingriffe", {}), **parameter}
    w = dt.timedelta(minutes=p["window_min"])
    out = []
    for e in getattr(k, "eingriffe", []):
        if getattr(e, "funkbetrieb", False):
            continue
        zeitpunkte = [("Schalten", e.beginn_utc)] + ([("Rückschalten", e.ende_utc)] if e.ende_utc else [])
        for was, t in zeitpunkte:
            for sp in k.spektren:
                vor, n1 = _median(sp, t - w, t)
                nach, n2 = _median(sp, t, t + w)
                if min(n1, n2) < p["min_measurements"] or np.isnan(vor) or np.isnan(nach):
                    continue
                d = nach - vor
                if abs(d) >= p["threshold_db"]:
                    bereich = f"{sp.frequenzen_hz[0] / 1e6:.2f}–{sp.frequenzen_hz[-1] / 1e6:.2f} MHz".replace(".", ",")
                    betrag = f"{abs(d):.1f}".replace(".", ",")          # nur die Zahl, nicht den Gerätenamen
                    out.append(mm.Merkmal("Wirkung Eingriff", "info",
                                          f"Eingriff {e.buchstabe} ({e.geraet} {e.art}, {was}): Rauschpegel {bereich} "
                                          f"{'sinkt' if d < 0 else 'steigt'} um {betrag} dB",
                                          [(t - w, t + w)], kategorie="EINGRIFF_WIRKUNG",
                                          kennzahlen={"eingriff": e.buchstabe, "schaltvorgang": was, "differenz_db": round(d, 1),
                                                      "vorher_db": round(vor, 1), "nachher_db": round(nach, 1),
                                                      "messungen_vorher": n1, "messungen_nachher": n2,
                                                      "von_mhz": round(sp.frequenzen_hz[0] / 1e6, 3), "bis_mhz": round(sp.frequenzen_hz[-1] / 1e6, 3)}))
    return out
