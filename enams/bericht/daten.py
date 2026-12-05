"""Messdaten, Gerätebuch und Eingriffe für einen Berichtszeitraum laden (CSV-Modus: Tages-ZIPs).

Jede Tagesdatei wird genau einmal gelesen, begrenzt auf die Frequenzbereiche, die der Bericht braucht:
LF-Bereich 66–200 kHz (mit DCF77-Fenster) und die ausgewählten Bänder.
"""
from __future__ import annotations
import datetime as dt, re
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd
from ..modell import Spektren
from ..quellen.csv_dateien import lese_tageszip
from ..dcf77 import kennzahlen as dcf_kennzahlen

DCF_FENSTER_HZ = (70e3, 85e3)
LF_BEREICH_HZ = (66e3, 200e3)                       # LF-Oberwellen (Helfer linien), enthält das DCF77-Fenster
ZIP_MUSTER = re.compile(r"^(?P<station>\d+)_(?P<datum>\d{4}-\d{2}-\d{2})\.zip$")


@dataclass
class Berichtsdaten:
    station: int
    tage: list[dt.date]
    zips: dict[dt.date, Path]                       # vorhandene Tagesdateien
    rms: dict[dt.date, Spektren]                    # je Tag, begrenzt auf die benötigten Bereiche
    baender: dict[str, tuple[float, float]]         # Name -> (lo_hz, hi_hz)
    dcf: pd.DataFrame                               # zeit, traeger, rauschen, l152, l275, l915
    raster_min: int
    vorhanden: set[dt.datetime]
    geraetebuch: dict | None = None
    einsatz: dict | None = None
    eingriffe: list = field(default_factory=list)
    protokollstand: str | None = None

    def ausschnitt(self, lo_hz: float, hi_hz: float) -> list[Spektren]:
        return [sp.band(lo_hz, hi_hz) for sp in self.rms.values()]


def tage_im_zeitraum(von: dt.date, bis: dt.date) -> list[dt.date]:
    if bis < von:
        raise ValueError("Ende des Zeitraums liegt vor dem Beginn")
    return [von + dt.timedelta(days=i) for i in range((bis - von).days + 1)]


def finde_zips(ordner: Path, tage: list[dt.date], station: int | None = None) -> dict[dt.date, Path]:
    """Tages-ZIPs <Station>_<Datum>.zip im Zeitraum. Mehrere Stationen im Ordner -> --station nötig."""
    gefunden: dict[dt.date, Path] = {}
    stationen = set()
    for z in sorted(Path(ordner).glob("*.zip")):
        m = ZIP_MUSTER.match(z.name)
        if not m:
            continue
        tag = dt.date.fromisoformat(m["datum"])
        if tag not in tage or (station is not None and int(m["station"]) != station):
            continue
        stationen.add(int(m["station"]))
        gefunden[tag] = z
    if len(stationen) > 1:
        raise ValueError(f"Tagesdateien mehrerer Stationen im Ordner ({', '.join(map(str, sorted(stationen)))}) – bitte --station angeben")
    return gefunden


def band_bereiche(cfg: dict, namen: list[str]) -> dict[str, tuple[float, float]]:
    alle = cfg["baender_khz"]
    unbekannt = [n for n in namen if n not in alle]
    if unbekannt:
        raise ValueError(f"Unbekannte Bänder: {', '.join(unbekannt)} (verfügbar: {', '.join(alle)})")
    return {n: (alle[n][0] * 1e3, alle[n][1] * 1e3) for n in namen}


def lade(ordner: Path, tage: list[dt.date], cfg: dict, baender: list[str], station: int | None = None,
         geraetebuch_pfad: Path | None = None, protokoll_pfad: Path | None = None) -> Berichtsdaten:
    zips = finde_zips(ordner, tage, station)
    if not zips:
        raise FileNotFoundError(f"Keine Tagesdateien für {tage[0]}–{tage[-1]} in {ordner}")
    bd = band_bereiche(cfg, baender)
    bereiche = [LF_BEREICH_HZ, *bd.values()]
    rms = {t: lese_tageszip(z, "RMS", bereiche) for t, z in sorted(zips.items())}
    station_nr = next(iter(rms.values())).station

    zeilen = []
    for sp in rms.values():
        kz = dcf_kennzahlen(sp.band(*DCF_FENSTER_HZ))
        zeilen += list(zip(sp.zeiten_utc, kz["traeger"], kz["rauschen"], kz["1.52 kHz"], kz["2.75 kHz"], kz["9.15 kHz"]))
    dcf = pd.DataFrame(zeilen, columns=["zeit", "traeger", "rauschen", "l152", "l275", "l915"])

    vorhanden = {t for sp in rms.values() for t in sp.zeiten_utc}
    zeiten = sorted(vorhanden)
    raster_min = int(round(np.median(np.diff([t.timestamp() for t in zeiten])) / 60)) if len(zeiten) > 1 else 10

    daten = Berichtsdaten(station=station_nr, tage=tage, zips=zips, rms=rms, baender=bd,
                          dcf=dcf, raster_min=raster_min, vorhanden=vorhanden)
    if geraetebuch_pfad and Path(geraetebuch_pfad).exists():
        from ..quellen.geraetebuch import lese_geraetebuch, einsatz_fuer
        daten.geraetebuch = lese_geraetebuch(str(geraetebuch_pfad))
        if daten.geraetebuch["station"].get("id") not in (None, station_nr):
            raise ValueError(f"Gerätebuch gehört zu Station {daten.geraetebuch['station']['id']}, Messdaten zu {station_nr}")
        daten.einsatz = einsatz_fuer(daten.geraetebuch, zeiten[0]) if zeiten else None
    if protokoll_pfad and Path(protokoll_pfad).exists():
        from .. import protokoll
        conn = protokoll.oeffne(protokoll_pfad)
        von = dt.datetime.combine(tage[0], dt.time(), dt.timezone.utc)
        daten.eingriffe = protokoll.fuer_zeitraum(conn, station_nr, von, von + dt.timedelta(days=len(tage)))
        daten.protokollstand = protokoll.protokollstand(conn, station_nr)
        conn.close()
    return daten
