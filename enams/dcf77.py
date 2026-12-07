"""DCF77-Antennenprüfung (77,5 kHz): Pegel in drei Bandbreiten, Träger und Rauschen."""
from __future__ import annotations
import numpy as np
from .modell import Spektren
from .referenz import pegel_bandbreite

F_DCF77_HZ = 77_500.0
BANDBREITEN_BINS = {"1.52 kHz": 5, "2.75 kHz": 9, "9.15 kHz": 30}
BIN_BREITE_HZ = 305.17                     # Bin-Bandbreite des ENAMS (siehe referenz.pegel_bandbreite)
# Breites Messfenster (9,15 kHz) um den Träger in MHz: Frequenzbereich der Merkmale DCF77_BANDBREITENABWEICHUNG
FENSTER_BREIT_MHZ = tuple(round((F_DCF77_HZ + s * BANDBREITEN_BINS["9.15 kHz"] * BIN_BREITE_HZ / 2) / 1e6, 6) for s in (-1, 1))


def kennzahlen(sp: Spektren) -> dict[str, np.ndarray]:
    """Je Messzeitpunkt: Pegel je Bandbreite, Trägerpegel (stärkster Bin 77,3–77,7 kHz), Rauschen daneben."""
    if sp.art != "RMS":
        raise ValueError("DCF77-Prüfung benötigt RMS-Spektren")
    f, v = sp.frequenzen_hz, sp.werte_dbuvm
    out = {name: pegel_bandbreite(f, v, F_DCF77_HZ, n) for name, n in BANDBREITEN_BINS.items()}
    traeger = (f > 77_300) & (f < 77_700)
    rauschen = ((f > 75_500) & (f < 77_000)) | ((f > 78_000) & (f < 79_500))
    out["traeger"] = np.nanmax(v[traeger], axis=0)
    out["rauschen"] = np.nanmedian(v[rauschen], axis=0)
    return out


def bewertung(k: dict[str, np.ndarray], cfg: dict) -> dict:
    """Anteil gültiger Messungen je Bandbreite im Bereich Erwartung ± Toleranz (Konfiguration je Standort)."""
    c = cfg["dcf77"]
    lo, hi = c["erwartung_dbuvm"] - c["toleranz_db"], c["erwartung_dbuvm"] + c["toleranz_db"]
    res = {"gueltig_von": lo, "gueltig_bis": hi, "standort": c["standort"]}
    for name in BANDBREITEN_BINS:
        v = k[name][~np.isnan(k[name])]
        res[name] = {"median": float(np.median(v)), "anteil_gueltig": float(np.mean((v >= lo) & (v <= hi))),
                     "anteil_darunter": float(np.mean(v < lo)), "anteil_darueber": float(np.mean(v > hi))}
    d = k["9.15 kHz"] - k["1.52 kHz"]
    res["differenz_915_152"] = {"median": float(np.nanmedian(d)), "p95": float(np.nanpercentile(d, 95))}
    return res
