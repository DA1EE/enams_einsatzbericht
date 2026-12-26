"""Was beim Einlesen je Tag aus dem vollen Spektrum entsteht (Architektur 7i): Danach bleiben nur Bänder und Übersicht im Speicher.

- nachbarpegel(): Rauschen neben jedem Band, für die Helfer aenderung und sprung (Nachbarvergleich); nachbarreihe() ordnet es
  den Messungen eines Bandes zu.
- tageslinien(): Kandidaten für Dauerträger, für den Helfer dauertraeger.

Die Datenschicht des Berichts und die Kommandozeile der Helfer rufen diese Funktionen auf, die Helfer lesen nur das Ergebnis.
"""
from __future__ import annotations
import warnings
import numpy as np
from .zeitreihen import nanmedian

# Defaults of the parameters used here; the helpers include them in their own STANDARD
NACHBARN = {"beside_gap_khz": 10.0, "beside_width_khz": 150.0, "beside_block_khz": 10.0}     # configuration section aenderung
TRAEGER = {"threshold_db": 6.0, "block_bins": 64}                                            # configuration section dauertraeger


def _parameter(cfg: dict, abschnitt: str, standard: dict) -> dict:
    return {**standard, **{x: y for x, y in cfg.get(abschnitt, {}).items() if x in standard}}


def nachbarpegel(sp, bereiche: list[tuple[float, float]], cfg: dict) -> dict:
    """Noise floor beside each range for one day (full spectrum): {"zeiten": [...], "bereiche": {(first bin, last bin):
    array (2, n_times) with the level below and above the range}}. A side without a complete block is NaN."""
    p = _parameter(cfg, "aenderung", NACHBARN)
    f, n = sp.frequenzen_hz, max(1, int(round(p["beside_block_khz"] * 1e3 / sp.bin_breite_hz)))
    out = {}
    for lo, hi in bereiche:
        im_band = f[(f >= lo) & (f <= hi)]
        if not im_band.size:
            continue
        breite, abstand = max(p["beside_width_khz"] * 1e3, hi - lo), p["beside_gap_khz"] * 1e3
        seiten = np.full((2, len(sp.zeiten_utc)), np.nan)
        for s, (a, b) in enumerate(((lo - breite, lo - abstand), (hi + abstand, hi + breite))):
            w = sp.werte_dbuvm[(f >= a) & (f <= b)]
            m = w.shape[0] // n
            if m:
                with warnings.catch_warnings():                       # masked measurements: columns of NaN only
                    warnings.simplefilter("ignore", RuntimeWarning)
                    quartil = np.nanpercentile(w[:m * n].reshape(m, n, -1), 25, axis=1)
                seiten[s] = nanmedian(quartil, 0)
        out[round(float(im_band[0])), round(float(im_band[-1]))] = seiten
    return {"zeiten": list(sp.zeiten_utc), "bereiche": out}


def nachbarreihe(nachbarn: list[dict], lo_hz: float, hi_hz: float, zeiten: list) -> np.ndarray | None:
    """Level beside the range with the first bin lo_hz and the last bin hi_hz at the given times, (2, n), from the days of
    nachbarpegel; None = no data beside the range."""
    schluessel, spalten = (round(float(lo_hz)), round(float(hi_hz))), {}
    for tag in nachbarn:
        if schluessel in tag["bereiche"]:
            spalten.update(zip(tag["zeiten"], tag["bereiche"][schluessel].T))
    if not spalten:
        return None
    leer = np.full(2, np.nan)
    return np.column_stack([spalten.get(t, leer) for t in zeiten])


def tageslinien(sp, cfg: dict) -> dict | None:
    """Kandidaten eines Tages aus dem vollen Spektrum (alle Bins): Frequenz, Anteil aktiver Messungen, Median-Hub."""
    p = _parameter(cfg, "dauertraeger", TRAEGER)
    v, n = sp.werte_dbuvm, int(p["block_bins"])
    m = (v.shape[0] // n) * n
    if m == 0 or not sp.zeiten_utc:
        return None
    with np.errstate(all="ignore"):
        boden = np.repeat(np.nanmedian(v[:m].reshape(m // n, n, -1), axis=1), n, axis=0)
        ueber = v[:m] - boden
        gueltig = ~np.isnan(ueber)
        anteil = np.where(gueltig.sum(axis=1) > 0, (ueber > p["threshold_db"]).sum(axis=1) / np.maximum(gueltig.sum(axis=1), 1), 0.0)
        kand = np.where(anteil >= 0.5)[0]
        hub = np.nanmedian(ueber[kand], axis=1) if kand.size else np.array([])
    return {"tag": sp.zeiten_utc[0].date(), "f_hz": sp.frequenzen_hz[kand], "anteil": anteil[kand], "hub_db": hub,
            "bin_breite_hz": float(sp.bin_breite_hz), "von": sp.zeiten_utc[0], "bis": sp.zeiten_utc[-1]}
