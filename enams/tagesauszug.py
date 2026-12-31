"""Was beim Einlesen je Tag aus dem vollen Spektrum entsteht (Architektur 7i): Danach bleiben nur Bänder und Übersicht im Speicher.

- nachbarpegel(): Rauschen neben jedem Band, für die Helfer aenderung und sprung (Nachbarvergleich); nachbarreihe() ordnet es
  den Messungen eines Bandes zu.
- tageslinien(): Kandidaten für Dauerträger, für den Helfer dauertraeger.
- tagesbloecke(): breite, glatte Blöcke je Messung, wie sie ein Überhorizontradar erzeugt. aussendungen() macht daraus die
  Aussendungen eines Zeitraums: für den Helfer bloecke und für den Kontext, der sie in den Bändern ausblendet (ohne_aussendungen).
- rauschzellen(): Rauschboden in schmalen Zellen in und neben jedem Band, für die Rauschbuckel des Helfers bloecke.

Die Datenschicht des Berichts und die Kommandozeile der Helfer rufen diese Funktionen auf, die Helfer lesen nur das Ergebnis.
"""
from __future__ import annotations
import datetime as dt, warnings
from collections.abc import Iterable
from dataclasses import dataclass, replace
import numpy as np
from scipy.ndimage import uniform_filter1d
from .konfig import abschnitt
from .zeitreihen import folgen, nanmedian

# Defaults of the parameters used here; the helpers include them in their own STANDARD
NACHBARN = {"beside_gap_khz": 10.0, "beside_width_khz": 150.0, "beside_block_khz": 10.0}     # configuration section aenderung
TRAEGER = {"threshold_db": 6.0, "block_bins": 64}                                            # configuration section dauertraeger
BLOECKE = {"start_khz": 5000.0, "min_width_khz": 8.0, "edge_db": 6.0, "min_height_db": 10.0, "max_roughness_db": 3.5,
           "min_measurements": 3}                                                            # configuration section bloecke

BLOCK_RAND_HZ = 60e3                               # tagesbloecke: also looked at beside the band, a block may reach beyond it
GLATT_BINS, MITTEL_BINS, RAUHEIT_BINS = 5, 9, 27   # … smoothing for the edges, for the roughness, and range of the roughness
RAND_BINS = MITTEL_BINS // 2 + RAUHEIT_BINS // 2   # … this far beside a steep edge the roughness is high although the block is smooth
UEBLICH_PROZENT = 10                               # … usual level: exceeded in 90 % of the day
ZELLE_BINS, ZELLEN_RAND_HZ = 16, 400e3             # rauschzellen: 4.9 kHz per cell, range beside the band


def schluessel(f_hz: np.ndarray, lo_hz: float, hi_hz: float) -> tuple[int, int] | None:
    """First and last bin within the range, rounded to Hz: identifies the range in all extracts and in the spectra of the bands.
    None = the range is not in the data."""
    im_band = f_hz[(f_hz >= lo_hz) & (f_hz <= hi_hz)]
    return (round(float(im_band[0])), round(float(im_band[-1]))) if im_band.size else None


def nachbarpegel(sp, bereiche: list[tuple[float, float]], cfg: dict) -> dict:
    """Noise floor beside each range for one day (full spectrum): {"zeiten": [...], "bereiche": {(first bin, last bin):
    array (2, n_times) with the level below and above the range}}. A side without a complete block is NaN."""
    p = abschnitt(cfg, "aenderung", NACHBARN)
    f, n = sp.frequenzen_hz, max(1, int(round(p["beside_block_khz"] * 1e3 / sp.bin_breite_hz)))
    out = {}
    for lo, hi in bereiche:
        band = schluessel(f, lo, hi)
        if band is None:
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
        out[band] = seiten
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
    p = abschnitt(cfg, "dauertraeger", TRAEGER)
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


# ---------- smooth blocks (distant wideband emissions) and fine cells (humps of the noise floor) ----------

@dataclass(frozen=True)
class Block:
    """A wide, smooth block in one measurement."""
    zeit: dt.datetime
    band: tuple[int, int]             # first and last bin of the band in Hz (schluessel)
    von_hz: float
    bis_hz: float
    hub_db: float                     # height above the usual level of the same frequencies on this day


def _mittel(v: np.ndarray, bins: int) -> np.ndarray:
    """Mean power over neighbouring bins in dB (rows = measurements)."""
    return 10 * np.log10(uniform_filter1d(10 ** (v / 10), bins, axis=1, mode="nearest"))


def tagesbloecke(sp, bereiche: list[tuple[float, float]], cfg: dict) -> list[Block]:
    """Wide, smooth blocks in the bands for one day (full spectrum). The level of a block is even like noise, radio traffic
    consists of many narrow signals. Per measurement and band, with BLOCK_RAND_HZ beside it:
    1. Height of each bin (mean over GLATT_BINS) above the noise floor of the measurement (lower quartile of its bins), minus the
       height usual on this day, if positive: what stands out there nearly all day is a local source and no block. An emission
       may stay for more than half the day, so the usual height is not the median but a low percentile (UEBLICH_PROZENT).
    2. A block is a run of bins that are all at least edge_db high and smooth: the standard deviation of the bins around their
       mean (MITTEL_BINS) is below max_roughness_db. It is at least min_width_khz wide, touches the band and is at least
       min_height_db high in the median. Radio traffic right beside it does not matter.
    3. A steep edge makes the bins beside it rough. The block therefore reaches up to RAND_BINS further, as long as they are high."""
    p, f, out = abschnitt(cfg, "bloecke", BLOECKE), sp.frequenzen_hz, []
    n = max(1, int(round(p["min_width_khz"] * 1e3 / sp.bin_breite_hz)))
    for lo, hi in bereiche:
        band = schluessel(f, lo, hi)
        if band is None or lo < p["start_khz"] * 1e3:
            continue
        m = (f >= lo - BLOCK_RAND_HZ) & (f <= hi + BLOCK_RAND_HZ)
        fb, v = f[m], sp.werte_dbuvm[m].T.astype(float)
        da = np.isfinite(v).all(axis=1)                               # own radio operation is masked
        if not da.any():
            continue
        v, zeiten = v[da], [t for t, x in zip(sp.zeiten_utc, da) if x]
        ueber = _mittel(v, GLATT_BINS) - np.percentile(v, 25, axis=1)[:, None]
        ueber -= np.maximum(np.percentile(ueber, UEBLICH_PROZENT, axis=0), 0)
        rauheit = np.sqrt(uniform_filter1d((v - _mittel(v, MITTEL_BINS)) ** 2, RAUHEIT_BINS, axis=1, mode="nearest"))
        for j, t in enumerate(zeiten):
            hoch = ueber[j] >= p["edge_db"]
            grenze = np.diff(np.r_[0, (hoch & (rauheit[j] < p["max_roughness_db"])).astype(int), 0])
            for a, b in zip(np.flatnonzero(grenze == 1), np.flatnonzero(grenze == -1)):
                if b - a < n or fb[b - 1] < lo or fb[a] > hi:
                    continue
                hub = float(np.median(ueber[j, a:b]))
                if hub >= p["min_height_db"]:
                    a -= int(np.argmin(np.r_[hoch[max(0, a - RAND_BINS):a][::-1], False]))       # to the first bin that is not high
                    b += int(np.argmin(np.r_[hoch[b:b + RAND_BINS], False]))
                    out.append(Block(t, band, float(fb[a]), float(fb[b - 1]), hub))
    return out


def aussendungen(bloecke: Iterable[Block], raster_min: int, cfg: dict) -> dict[tuple[int, int], list[list[Block]]]:
    """The blocks that last, per band in time ranges: at least min_measurements measurements in a row, one may be missing in
    between. Shorter ones are often local or by chance."""
    je_band: dict[tuple[int, int], list[Block]] = {}
    for b in bloecke:
        je_band.setdefault(b.band, []).append(b)
    out = {}
    for band, eigene in sorted(je_band.items()):
        gruppen = [set(g) for g in folgen((b.zeit for b in eigene), 2 * dt.timedelta(minutes=raster_min))]
        lang = [g for g in gruppen if len(g) >= abschnitt(cfg, "bloecke", BLOECKE)["min_measurements"]]
        if lang:
            out[band] = [sorted((b for b in eigene if b.zeit in g), key=lambda b: (b.zeit, b.von_hz)) for g in lang]
    return out


def ohne_aussendungen(sp, folgen_je_band: dict[tuple[int, int], list[list[Block]]]):
    """Copy of the spectrum of a band without the blocks (NaN): They change the level of the band, but come from far away. The
    spectrum itself if there is none."""
    spalte = {t: j for j, t in enumerate(sp.zeiten_utc)}
    eigene = [b for g in folgen_je_band.get(schluessel(sp.frequenzen_hz, -np.inf, np.inf), []) for b in g if b.zeit in spalte]
    if not eigene:
        return sp
    werte = sp.werte_dbuvm.astype(float, copy=True)
    for b in eigene:
        werte[(sp.frequenzen_hz >= b.von_hz) & (sp.frequenzen_hz <= b.bis_hz), spalte[b.zeit]] = np.nan
    return replace(sp, werte_dbuvm=werte)


def rauschzellen(sp, bereiche: list[tuple[float, float]]) -> dict:
    """Noise floor in cells of ZELLE_BINS bins in and beside each range for one day (full spectrum): {"zeiten": [...], "bereiche":
    {schluessel: (centres of the cells in Hz, array (cells, n_times))}}. The lower quartile of the bins hides lines, combs and
    most radio traffic; a masked measurement stays NaN."""
    f, out = sp.frequenzen_hz, {}
    for lo, hi in bereiche:
        band = schluessel(f, lo, hi)
        m = np.flatnonzero((f >= lo - ZELLEN_RAND_HZ) & (f <= hi + ZELLEN_RAND_HZ))
        n = m.size // ZELLE_BINS
        if band is None or not n:
            continue
        m = m[:n * ZELLE_BINS]
        quartil = np.percentile(sp.werte_dbuvm[m].reshape(n, ZELLE_BINS, -1), 25, axis=1)
        out[band] = f[m].reshape(n, ZELLE_BINS).mean(axis=1), quartil.astype(np.float32)
    return {"zeiten": list(sp.zeiten_utc), "bereiche": out}
