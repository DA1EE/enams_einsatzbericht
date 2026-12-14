"""Messdaten, Gerätebuch und Eingriffe für einen Berichtszeitraum laden (CSV-Modus: Tages-ZIPs).

Jede Tagesdatei wird genau einmal vollständig gelesen (schneller als zeilenweise Auswahl beim Lesen). Behalten werden
- die Frequenzbereiche, die der Bericht im Detail braucht: LF-Bereich 66–200 kHz (mit DCF77-Fenster) und die Bänder,
- eine Übersicht über den gesamten Messbereich, verdichtet auf Blöcke von report.overview_block_khz (Median je
  Block und Messung, also der Rauschboden; einzelne Träger fallen dabei heraus) für die Tages-Wasserfälle in Anhang C
  und die Helfer breitband und kanten,
- je Tag die Kandidaten für Dauerträger (Helfer dauertraeger, braucht alle Bins und läuft deshalb beim Einlesen).
"""
from __future__ import annotations
import datetime as dt, re, warnings
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd
from ..modell import Spektren
from ..quellen.csv_dateien import ergaenzung_pfad, lese_tageszip
from ..dcf77 import kennzahlen as dcf_kennzahlen

DCF_FENSTER_HZ = (70e3, 85e3)
UEBERSICHT_BLOCK_KHZ = 30.0                         # Default für report.overview_block_khz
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
    umfeld: list[dict] = field(default_factory=list)  # Umfeld des Standorts im Berichtszeitraum (geraetebuch.umfeld)
    eingriffe: list = field(default_factory=list)
    protokollstand: str | None = None
    uebersicht: dict[dt.date, Spektren] = field(default_factory=dict)   # je Tag, gesamter Bereich, verdichtet
    traeger: dict[dt.date, dict] = field(default_factory=dict)          # je Tag Kandidaten für Dauerträger
    ergaenzungen: dict[dt.date, Path] = field(default_factory=dict)     # Ergänzungen aus der Gerätedatenbank (Gerätedatei + …)

    def ausschnitt(self, lo_hz: float, hi_hz: float) -> list[Spektren]:
        return [sp.band(lo_hz, hi_hz) for sp in self.rms.values()]


def auswahl(sp: Spektren, bereiche: list[tuple[float, float]]) -> Spektren:
    """Nur die Bins in den angegebenen Bereichen behalten (Reihenfolge der Frequenzen bleibt)."""
    m = np.zeros(sp.frequenzen_hz.size, bool)
    for lo, hi in bereiche:
        m |= (sp.frequenzen_hz >= lo) & (sp.frequenzen_hz <= hi)
    return Spektren(sp.station, sp.art, sp.frequenzen_hz[m], sp.zeiten_utc, sp.werte_dbuvm[m], sp.bin_breite_hz, sp.quelle, sp.meta)


def verdichten(sp: Spektren, block_hz: float) -> Spektren:
    """Je Block aus n benachbarten Bins den Median (Feldstärke je Bin). bin_breite_hz bleibt die Bandbreite eines Bins,
    damit db_ueber_rural() richtig rechnet; der Frequenzabstand der Zeilen ist block_hz."""
    n = max(1, int(round(block_hz / sp.bin_breite_hz)))
    m = (sp.frequenzen_hz.size // n) * n
    if m == 0:
        return sp
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        werte = np.nanmedian(sp.werte_dbuvm[:m].reshape(m // n, n, -1), axis=1)
    f = sp.frequenzen_hz[:m].reshape(m // n, n).mean(axis=1)
    return Spektren(sp.station, sp.art, f, sp.zeiten_utc, werte, sp.bin_breite_hz, sp.quelle, sp.meta)


def tage_im_zeitraum(von: dt.date, bis: dt.date) -> list[dt.date]:
    if bis < von:
        raise ValueError("Ende des Zeitraums liegt vor dem Beginn")
    return [von + dt.timedelta(days=i) for i in range((bis - von).days + 1)]


def wochen_zeitraum(wochen: int, heute: dt.date) -> tuple[dt.date, dt.date]:
    """Die laufende Kalenderwoche (wochen = 1) bzw. dazu die wochen − 1 vorigen: von Montag bis heute."""
    if wochen < 1:
        raise ValueError("--weeks braucht eine Zahl ab 1")
    montag = heute - dt.timedelta(days=heute.weekday())
    return montag - dt.timedelta(weeks=wochen - 1), heute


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
    alle = cfg["bands_khz"]
    unbekannt = [n for n in namen if n not in alle]
    if unbekannt:
        raise ValueError(f"Unbekannte Bänder: {', '.join(unbekannt)} (verfügbar: {', '.join(alle)})")
    return {n: (alle[n][0] * 1e3, alle[n][1] * 1e3) for n in namen}


def lade(ordner: Path, tage: list[dt.date], cfg: dict, baender: list[str], station: int | None = None,
         geraetebuch_pfad: Path | None = None, protokoll_pfad: Path | None = None, einsatz: dict | None = None) -> Berichtsdaten:
    """einsatz: Einsatz aus dem Gerätebuch, zu dem der Zeitraum gehört (Aufteilung im Aufruf); ohne Angabe der Einsatz
    zum ersten Messzeitpunkt."""
    zips = finde_zips(ordner, tage, station)
    if not zips:
        raise FileNotFoundError(f"Keine Tagesdateien für {tage[0]}–{tage[-1]} in {ordner}")
    bd = band_bereiche(cfg, baender)
    bereiche = [LF_BEREICH_HZ, *bd.values()]
    block_hz = cfg.get("report", {}).get("overview_block_khz", UEBERSICHT_BLOCK_KHZ) * 1e3
    from ..helfer.dauertraeger import tageslinien
    rms, uebersicht, traeger = {}, {}, {}
    for t, z in sorted(zips.items()):
        voll = lese_tageszip(z, "RMS")
        rms[t], uebersicht[t], traeger[t] = auswahl(voll, bereiche), verdichten(voll, block_hz), tageslinien(voll, cfg)
        del voll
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
                          dcf=dcf, raster_min=raster_min, vorhanden=vorhanden, uebersicht=uebersicht, traeger=traeger,
                          ergaenzungen={t: ergaenzung_pfad(z) for t, z in zips.items() if ergaenzung_pfad(z).exists()})
    if geraetebuch_pfad and Path(geraetebuch_pfad).exists():
        from ..quellen.geraetebuch import lese_geraetebuch, einsatz_fuer, umfeld
        daten.geraetebuch = lese_geraetebuch(str(geraetebuch_pfad))
        if daten.geraetebuch["station"].get("id") not in (None, station_nr):      # ohne Geräteangaben in der App: geduldet
            raise ValueError(f"Gerätebuch gehört zu Station {daten.geraetebuch['station']['id']}, Messdaten zu {station_nr}")
        daten.einsatz = einsatz or (einsatz_fuer(daten.geraetebuch, zeiten[0]) if zeiten else None)
        anfang = dt.datetime.combine(tage[0], dt.time(), dt.timezone.utc)
        daten.umfeld = umfeld(daten.geraetebuch, daten.einsatz, anfang, anfang + dt.timedelta(days=len(tage)))
    if protokoll_pfad and Path(protokoll_pfad).exists():
        from .. import protokoll
        conn = protokoll.oeffne(protokoll_pfad)
        von = dt.datetime.combine(tage[0], dt.time(), dt.timezone.utc)
        daten.eingriffe = protokoll.fuer_zeitraum(conn, station_nr, von, von + dt.timedelta(days=len(tage)))
        daten.protokollstand = protokoll.protokollstand(conn, station_nr)
        conn.close()
    return daten
