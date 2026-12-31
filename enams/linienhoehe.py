"""Height of spectral lines above their surroundings. The comb search (pauses of a comb, architecture 7i) and the weekly comparison
(lines worth a mark, 7b) use the same measure, so that both mean the same by a visible line.

Height = highest level within ±SPITZE_BINS around the line minus the median over the ±UMGEBUNG_BINS around it (61 bins, 19 kHz).
From SICHTBAR_DB on, a line stands out in the waterfall; below that, a mark beside the diagram points at nothing visible.
"""
from __future__ import annotations
import numpy as np

SPITZE_BINS, UMGEBUNG_BINS = 2, 30
SICHTBAR_DB = 6.0


def linienhoehen(f_hz: np.ndarray, werte_db: np.ndarray, linien_hz: np.ndarray) -> np.ndarray:
    """Height in dB of each line (rows) in each measurement (columns). werte_db: bins x measurements, f_hz: frequency of the bins.
    A measurement without values (own radio operation is masked) stays NaN."""
    bins = np.abs(np.subtract.outer(f_hz, np.asarray(linien_hz, float))).argmin(axis=0)
    out = np.empty((bins.size, werte_db.shape[1]))
    for n, i in enumerate(bins):
        spitze, umgebung = (werte_db[max(0, i - b):i + b + 1] for b in (SPITZE_BINS, UMGEBUNG_BINS))
        out[n] = spitze.max(axis=0) - np.median(umgebung, axis=0)
    return out
