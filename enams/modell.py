"""Gemeinsames Datenformat aller Quellen: ein Tag bzw. Zeitraum als Spektren-Matrix."""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np

RASTER_MIN = 10  # Standardraster; tatsächliches Raster wird aus den Daten bestimmt


@dataclass
class Spektren:
    """Messwerte einer Station: Zeilen = Frequenz-Bins, Spalten = Messzeitpunkte (UTC)."""
    station: int
    art: str                      # "RMS" oder "Peak"
    frequenzen_hz: np.ndarray     # (n_bins,)
    zeiten_utc: list[dt.datetime] # (n_zeiten,), tatsächliche Messzeit
    werte_dbuvm: np.ndarray       # (n_bins, n_zeiten), Feldstärke je Bin in dBµV/m
    bin_breite_hz: float
    quelle: str                   # "csv" oder "datenbank"
    meta: list[dict] = field(default_factory=list)  # je Messung: Versionen, Umweltdaten, ...

    def raster_minuten(self) -> int:
        """Messraster aus den Daten ableiten (2, 5 oder 10 Minuten), nicht annehmen."""
        if len(self.zeiten_utc) < 2:
            return RASTER_MIN
        d = np.diff([t.timestamp() for t in self.zeiten_utc]) / 60
        return int(round(float(np.median(d))))

    def band(self, f_lo_hz: float, f_hi_hz: float) -> "Spektren":
        m = (self.frequenzen_hz >= f_lo_hz) & (self.frequenzen_hz <= f_hi_hz)
        return Spektren(self.station, self.art, self.frequenzen_hz[m], self.zeiten_utc,
                        self.werte_dbuvm[m], self.bin_breite_hz, self.quelle, self.meta)
