"""Import der ENAMS-Tagesdateien (ZIP mit RSFS/PSFS-CSV).

Format (geprüft mit Station 332, 23.–30.11.2026): Semikolon, Dezimalkomma,
Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC (HH:MM), Wert = Feldstärke je Bin in dBµV/m.

Ergänzung: Der CSV-Export des Geräts lässt die letzte Stunde des Tages weg (Spalten bis 22:50). Der Abgleich mit der
Gerätedatenbank legt die fehlenden Messungen in <Station>_<Datum>_ergaenzung.zip neben die unveränderte Gerätedatei;
lese_tageszip und zeiten_aus_tageszip führen beide zusammen (bei gleicher Messzeit gilt die Gerätedatei).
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


def ergaenzung_pfad(zip_pfad) -> Path:
    """332_2026-11-30.zip -> 332_2026-11-30_ergaenzung.zip (fehlende Messungen aus der Gerätedatenbank)."""
    p = Path(zip_pfad)
    return p.with_name(f"{p.stem}_ergaenzung.zip")


def eingabedateien(zip_pfad) -> list[Path]:
    """All files lese_tageszip reads for a day: the day file and, if present, its supplement."""
    erg = ergaenzung_pfad(zip_pfad)
    return [Path(zip_pfad)] + ([erg] if erg.exists() else [])


def _lese_einzeln(zip_pfad, art: str, bereiche_hz) -> Spektren:
    praefix = "RSFS" if art == "RMS" else "PSFS"
    with zipfile.ZipFile(zip_pfad) as z:
        name = next(n for n in z.namelist() if Path(n).name.startswith(praefix) and n.endswith(".csv"))
        return lese_csv(z, name, bereiche_hz)


def zusammenfuehren(geraet: Spektren, ergaenzung: Spektren, name: str = "Ergänzung") -> Spektren:
    """Messungen der Ergänzung, die in der Gerätedatei fehlen, zeitlich einsortieren. Frequenzachse muss gleich sein."""
    if ergaenzung.station != geraet.station:
        raise ValueError(f"{name}: Station {ergaenzung.station} statt {geraet.station}")
    if ergaenzung.frequenzen_hz.shape != geraet.frequenzen_hz.shape or \
            not np.allclose(ergaenzung.frequenzen_hz, geraet.frequenzen_hz, rtol=0, atol=1e-3):
        raise ValueError(f"{name}: andere Frequenzachse als die Tagesdatei des Geräts – Datei löschen und neu abgleichen")
    vorhanden = set(geraet.zeiten_utc)
    neu = [i for i, t in enumerate(ergaenzung.zeiten_utc) if t not in vorhanden]
    if not neu:
        return geraet
    zeiten = list(geraet.zeiten_utc) + [ergaenzung.zeiten_utc[i] for i in neu]
    werte = np.column_stack([geraet.werte_dbuvm, ergaenzung.werte_dbuvm[:, neu]])
    ordnung = np.argsort(np.array([t.timestamp() for t in zeiten]), kind="stable")
    return Spektren(station=geraet.station, art=geraet.art, frequenzen_hz=geraet.frequenzen_hz,
                    zeiten_utc=[zeiten[i] for i in ordnung], werte_dbuvm=werte[:, ordnung],
                    bin_breite_hz=geraet.bin_breite_hz, quelle=geraet.quelle, meta=geraet.meta)


def lese_tageszip(zip_pfad, art: str = "RMS", bereiche_hz=None, mit_ergaenzung: bool = True) -> Spektren:
    """Tages-ZIP (z. B. 332_2026-11-30.zip) öffnen und RMS- oder Peak-Datei lesen, mit Ergänzung, falls vorhanden."""
    sp = _lese_einzeln(zip_pfad, art, bereiche_hz)
    erg = ergaenzung_pfad(zip_pfad)
    if mit_ergaenzung and erg.exists():
        sp = zusammenfuehren(sp, _lese_einzeln(erg, art, bereiche_hz), erg.name)
    return sp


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


def zeiten_aus_tageszip(zip_pfad, art: str = "RMS", mit_ergaenzung: bool = True) -> list[dt.datetime]:
    """Nur die Messzeitpunkte (Kopfzeile) einer Tagesdatei lesen – schnell, ohne Messwerte; mit Ergänzung, falls vorhanden."""
    erg = ergaenzung_pfad(zip_pfad)
    zeiten = _zeiten_einzeln(zip_pfad, art)
    if mit_ergaenzung and erg.exists():
        zeiten = sorted(set(zeiten) | set(_zeiten_einzeln(erg, art)))
    return zeiten


def _zeiten_einzeln(zip_pfad, art: str) -> list[dt.datetime]:
    praefix = "RSFS" if art == "RMS" else "PSFS"
    with zipfile.ZipFile(zip_pfad) as z:
        name = next(n for n in z.namelist() if Path(n).name.startswith(praefix) and n.endswith(".csv"))
        tag = dt.date.fromisoformat(DATEI_MUSTER.search(name)["datum"])
        with io.TextIOWrapper(z.open(name), encoding="utf-8") as fh:
            kopf = fh.readline().strip().split(";")[1:]
    return [dt.datetime.combine(tag, dt.time.fromisoformat(c), dt.timezone.utc) for c in kopf]
