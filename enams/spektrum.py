"""Spektren in dB über Rural für Empfängerbandbreiten (Architektur 7c)."""
from __future__ import annotations
import numpy as np
from .referenz import e_rural_dbuvm

BANDBREITEN_BINS = {"1.52 kHz": 5, "2.75 kHz": 9, "9.15 kHz": 30}
FESTE_ZEITPUNKTE_UTC = ["00:00", "06:00", "12:00", "18:00"]


def gleitende_leistungssumme(werte_db: np.ndarray, n_bins: int) -> np.ndarray:
    """Pegel in n_bins-facher Bandbreite für jeden Bin (zentriertes Fenster, Leistungssumme).
    werte_db: (Bins x Zeiten). Ränder, an denen das Fenster nicht vollständig ist, werden NaN."""
    lin = 10 ** (np.asarray(werte_db, float) / 10)
    kum = np.vstack([np.zeros((1,) + lin.shape[1:]), np.nancumsum(lin, axis=0)])
    out = np.full(lin.shape, np.nan)
    lo = n_bins // 2
    summe = kum[n_bins:] - kum[:-n_bins]                     # Fenster [i, i+n)
    out[lo:lo + summe.shape[0]] = 10 * np.log10(summe)
    return out


def db_ueber_rural_bandbreite(f_hz: np.ndarray, werte_dbuvm: np.ndarray, bin_breite_hz: float, n_bins: int) -> np.ndarray:
    """Spektrum für die Bandbreite n_bins * bin_breite in dB über der Rural-Kurve derselben Bandbreite."""
    e = gleitende_leistungssumme(werte_dbuvm, n_bins)
    return e - e_rural_dbuvm(f_hz, n_bins * bin_breite_hz)[:, None]
