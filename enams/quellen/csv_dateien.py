"""Import der ENAMS-Tagesdateien (ZIP mit RSFS/PSFS-CSV).

Format (geprüft mit Station 332, 23.–30.11.2026): Semikolon, Dezimalkomma,
Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC (HH:MM), Wert = Feldstärke je Bin in dBµV/m.
"""
from __future__ import annotations
import datetime as dt, io, re, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
from ..modell import Spektren

DATEI_MUSTER = re.compile(r"(?P<art>RSFS|PSFS)(?P<station>\d+)_(?P<datum>\d{4}-\d{2}-\d{2})(?:_\d+)?\.csv$")


def _zeilen_auswahl(freq_hz: np.ndarray, bereiche: list[tuple[float, float]] | None):
    if not bereiche:
        return None
    keep = np.zeros(len(freq_hz), bool)
    for lo, hi in bereiche:
        keep |= (freq_hz >= lo) & (freq_hz <= hi)
    return set(np.where(keep)[0] + 1)  # +1: Kopfzeile


def lese_csv(quelle, name: str, bereiche_hz: list[tuple[float, float]] | None = None) -> Spektren:
    """Eine RSFS- oder PSFS-Datei lesen. bereiche_hz begrenzt die eingelesenen Frequenzen (spart Speicher)."""
    m = DATEI_MUSTER.search(name)
    if not m:
        raise ValueError(f"Unbekannter Dateiname: {name}")
    tag = dt.date.fromisoformat(m["datum"])
    oeffne = (lambda: io.TextIOWrapper(quelle.open(name), encoding="utf-8")) if isinstance(quelle, zipfile.ZipFile) \
        else (lambda: open(Path(quelle) / name, encoding="utf-8"))
    zeilen = None
    if bereiche_hz:
        with oeffne() as fh:
            freq = pd.read_csv(fh, sep=";", decimal=",", usecols=[0]).iloc[:, 0].to_numpy(float)
        zeilen = _zeilen_auswahl(freq, bereiche_hz)
    with oeffne() as fh:
        df = pd.read_csv(fh, sep=";", decimal=",", index_col=0,
                         skiprows=(lambda r: r != 0 and r not in zeilen) if zeilen is not None else None)
    zeiten = [dt.datetime.combine(tag, dt.time.fromisoformat(c), dt.timezone.utc) for c in df.columns]
    f = df.index.to_numpy(float)
    return Spektren(station=int(m["station"]), art="RMS" if m["art"] == "RSFS" else "Peak",
                    frequenzen_hz=f, zeiten_utc=zeiten, werte_dbuvm=df.to_numpy(float),
                    bin_breite_hz=float(np.median(np.diff(f))), quelle="csv")


def lese_tageszip(zip_pfad, art: str = "RMS", bereiche_hz=None) -> Spektren:
    """Tages-ZIP (z. B. 332_2026-11-30.zip) öffnen und RMS- oder Peak-Datei lesen."""
    praefix = "RSFS" if art == "RMS" else "PSFS"
    with zipfile.ZipFile(zip_pfad) as z:
        name = next(n for n in z.namelist() if Path(n).name.startswith(praefix) and n.endswith(".csv"))
        return lese_csv(z, name, bereiche_hz)


def auf_tagesraster(sp: Spektren, tag: dt.date, raster_min: int | None = None):
    """Messungen auf das volle Tagesraster legen; fehlende Zeitpunkte werden NaN (Lücken, 'keine Daten')."""
    r = raster_min or sp.raster_minuten()
    start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    slots = [start + dt.timedelta(minutes=r * i) for i in range(24 * 60 // r)]
    grid = np.full((len(sp.frequenzen_hz), len(slots)), np.nan)
    index = {t: i for i, t in enumerate(slots)}
    for j, t in enumerate(sp.zeiten_utc):
        if t in index:
            grid[:, index[t]] = sp.werte_dbuvm[:, j]
    return grid, slots


def zeiten_aus_tageszip(zip_pfad, art: str = "RMS") -> list[dt.datetime]:
    """Nur die Messzeitpunkte (Kopfzeile) einer Tagesdatei lesen – schnell, ohne Messwerte."""
    praefix = "RSFS" if art == "RMS" else "PSFS"
    with zipfile.ZipFile(zip_pfad) as z:
        name = next(n for n in z.namelist() if Path(n).name.startswith(praefix) and n.endswith(".csv"))
        tag = dt.date.fromisoformat(DATEI_MUSTER.search(name)["datum"])
        with io.TextIOWrapper(z.open(name), encoding="utf-8") as fh:
            kopf = fh.readline().strip().split(";")[1:]
    return [dt.datetime.combine(tag, dt.time.fromisoformat(c), dt.timezone.utc) for c in kopf]
