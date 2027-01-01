"""Gemeinsames Datenformat aller Quellen: ein Tag bzw. Zeitraum als Spektren-Matrix."""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np

RASTER_MIN = 10  # Standardraster; tatsächliches Raster wird aus den Daten bestimmt


def im_zeitraum(t: dt.datetime, von: dt.datetime | None, bis: dt.datetime | None) -> bool:
    """True if t lies in [von, bis); None = no limit on that side."""
    return (von is None or t >= von) and (bis is None or t < bis)


def sollzeiten(tag: dt.date, raster_min: int, von: dt.datetime | None = None, bis: dt.datetime | None = None) -> list[dt.datetime]:
    """Times of a day (UTC) for which the grid asks for a measurement, only within [von, bis)."""
    start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    zeiten = (start + dt.timedelta(minutes=raster_min * i) for i in range(24 * 60 // raster_min))
    return [t for t in zeiten if im_zeitraum(t, von, bis)]


@dataclass(kw_only=True)
class Messzeitraum:
    """Was der Bericht (bericht.daten.Berichtsdaten) und die Helfer (erkenner.Kontext) über einen Zeitraum gleichermaßen
    brauchen. Der Kontext übernimmt diese Felder unverändert; ein neues gehört hierher, solange eigener Funkbetrieb darin
    nicht auszublenden ist."""
    tage: list[dt.date]
    raster_min: int
    vorhanden: set[dt.datetime] = field(default_factory=set)      # Messzeitpunkte mit Daten (UTC)
    abgerufen: dict[dt.date, dt.datetime] = field(default_factory=dict)   # Tag -> Abruf seiner Tagesdatei (UTC), soweit bekannt
    eingriffe: list = field(default_factory=list)                 # Eingriffsprotokoll vor Ort (enams.protokoll), mit Kleinbuchstaben
    funkbetrieb: list = field(default_factory=list)               # Sperrzeiten (protokoll.Sperrzeit)
    kalibrier_paare: list = field(default_factory=list)           # [(Tag, Werte der Tagesdatei, der Datenbank)]
    von_utc: dt.datetime | None = None                            # Beginn und Ende des Einsatzes, wo sie den Zeitraum
    bis_utc: dt.datetime | None = None                            # begrenzen; None = ganze Tage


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

    def zeitraum(self, von: dt.datetime | None, bis: dt.datetime | None) -> "Spektren":
        """Only the measurements in [von, bis); the object itself if that is all of them."""
        j = [i for i, t in enumerate(self.zeiten_utc) if im_zeitraum(t, von, bis)]
        if len(j) == len(self.zeiten_utc):
            return self
        return Spektren(self.station, self.art, self.frequenzen_hz, [self.zeiten_utc[i] for i in j], self.werte_dbuvm[:, j],
                        self.bin_breite_hz, self.quelle, [self.meta[i] for i in j] if self.meta else [])
