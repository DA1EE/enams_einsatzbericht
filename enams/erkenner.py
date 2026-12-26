"""Erkennungsfunktionen je Kategorie des Wissenskatalogs.

Jede Funktion gehört zu genau einer Kategorie und ruft den versionierten Analyse-Helfer auf, der sie
analytisch prüft (enams/helfer). Der Katalogeintrag (wissen/kategorien/<schluessel>.yaml) nennt Funktion
und Helfer. Name und Version des Helfers stehen an jedem Merkmal.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import pandas as pd
from .helfer import luecken, dcf77_pruefung, zeitversatz as h_zeitversatz, kalibrierung, standort, raster, eingriffe, aenderung, linien
from .helfer import tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten, dauertraeger
from .mindestdauer import zu_kurz
from .wissen import erkenner


@dataclass
class Kontext:
    cfg: dict
    tage: list[dt.date]
    raster_min: int
    vorhanden: set = field(default_factory=set)          # Messzeitpunkte mit Daten (UTC)
    dcf: pd.DataFrame | None = None                      # Spalten zeit, traeger, rauschen, l152, l915
    meta: list = field(default_factory=list)             # je Messung aus der Datenbank (Versatz M_Start)
    kalibrier_paare: list = field(default_factory=list)  # [(tag, csv_werte, db_werte)]
    standort: dict | None = None
    standort_ist_default: bool = False
    spektren: list = field(default_factory=list)         # Spektren je Frequenzbereich (z. B. je Band) für Raster und Eingriffe
    eingriffe: list = field(default_factory=list)        # Eingriffsprotokoll vor Ort (enams.protokoll), mit Kleinbuchstaben
    lf: list = field(default_factory=list)               # Spektren je Tag im LF-Bereich 66–200 kHz (Helfer linien)
    uebersicht: list = field(default_factory=list)       # je Tag gesamter Messbereich, verdichtet (Helfer breitband, kanten)
    traeger: list = field(default_factory=list)          # je Tag Kandidaten für Dauerträger (dauertraeger.tageslinien)
    nachbarn: list = field(default_factory=list)         # je Tag Rauschen neben jedem Bereich (aenderung.nachbarpegel)
    wetter: object | None = None                         # Wetterdaten am Einsatzort (quellen.wetter.Wetter) oder None
    gewitter: object | None = None                       # Gewitter in der Umgebung (quellen.gewitter.Gewitter) oder None
    tageszips: dict = field(default_factory=dict)        # Tag -> Tagesdatei; Helfer raster liest daraus den ganzen Messbereich
    raster_treffer: object | None = None                 # vom Helfer raster gemerkte Einzeltreffer (Parameter, Treffer)
    raster_kaemme: list | None = None                    # gefundene Kämme mit ihren Linien (raster.kaemme)
    # Messzeitpunkte der Tagesdateien, die nicht ausgewertet werden: eigener Funkbetrieb (in den Daten maskiert) und Zeit
    # außerhalb des Einsatzes (in den Daten nicht enthalten)
    gesperrt: set = field(default_factory=set)
    funkbetrieb: list = field(default_factory=list)      # Sperrzeiten (protokoll.Sperrzeit)
    von_utc: dt.datetime | None = None                   # Beginn und Ende des Einsatzes, wo sie den Zeitraum begrenzen;
    bis_utc: dt.datetime | None = None                   # None = ganze Tage


def nicht_pruefbar(k: Kontext) -> dict[str, str]:
    """Kategorien, denen in diesem Kontext Eingangsdaten fehlen oder deren Zeitraum zu kurz ist, mit Grund:
    weder Befund noch „kein Befund“."""
    out = zu_kurz(k)
    if len(k.meta) < 2:
        out["ZEITVERSATZ_MSTART"] = "keine Zeitangaben aus der Gerätedatenbank"
    if not k.kalibrier_paare:
        out["KALIBRIERABWEICHUNG"] = "keine Vergleichswerte aus der Gerätedatenbank zu Tagesdateien des Geräts"
    if k.wetter is None or not k.wetter.stunden:
        out["WETTERBEZUG"] = "keine Wetterdaten"
    if not any(not e.funkbetrieb for e in k.eingriffe):
        out["EINGRIFF_WIRKUNG"] = "keine Eingriffe außer eigenem Funkbetrieb protokolliert"
    elif not eingriffe.pegelvergleich(k).vergleiche:
        out["EINGRIFF_WIRKUNG"] = "zu wenige Messungen vor und nach den Eingriffen"
    if not k.standort:
        out.update(dict.fromkeys(("SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER", "WIEDERKEHRENDER_STOERER"),
                                 "kein Standort für den Sonnenstand"))
    return out


def _nur(merkmale, schluessel):
    return [f for f in merkmale if f.kategorie == schluessel]


@erkenner("KEINE_MESSDATEN")
def keine_messdaten(k: Kontext):
    return _nur(luecken.pruefe(k), "KEINE_MESSDATEN")


@erkenner("SYSTEMATISCHE_LUECKE")
def systematische_luecke(k: Kontext):
    return _nur(luecken.pruefe(k), "SYSTEMATISCHE_LUECKE")


@erkenner("GERAETEFEHLER_PEGELEINBRUCH")
def geraetefehler(k: Kontext):
    return _nur(dcf77_pruefung.pruefe(k), "GERAETEFEHLER_PEGELEINBRUCH")


@erkenner("REFERENZSENDER_AUS")
def referenzsender_aus(k: Kontext):
    return _nur(dcf77_pruefung.pruefe(k), "REFERENZSENDER_AUS")


@erkenner("DCF77_BANDBREITENABWEICHUNG")
def dcf77_bandbreitenabweichung(k: Kontext):
    return _nur(dcf77_pruefung.pruefe(k), "DCF77_BANDBREITENABWEICHUNG")


@erkenner("ZEITVERSATZ_MSTART")
def zeitversatz(k: Kontext):
    return h_zeitversatz.pruefe(k)


@erkenner("KALIBRIERABWEICHUNG")
def kalibrierabweichung(k: Kontext):
    return kalibrierung.pruefe(k)


@erkenner("STANDORT_UNBEKANNT")
def standort_unbekannt(k: Kontext):
    return standort.pruefe(k)


@erkenner("RASTERSTOERER")
def rasterstoerer(k: Kontext):
    return _nur(raster.pruefe(k), "RASTERSTOERER")


@erkenner("RUNDFUNK_RASTER")
def rundfunk_raster(k: Kontext):
    return _nur(raster.pruefe(k), "RUNDFUNK_RASTER")


@erkenner("EINGRIFF_WIRKUNG")
def eingriff_wirkung(k: Kontext):
    return eingriffe.pruefe(k)


@erkenner("GESCHALTETER_BREITBANDSTOERER")
def geschalteter_breitbandstoerer(k: Kontext):
    return aenderung.pruefe(k)


@erkenner("OBERWELLEN_TAKTFREQUENZ")
def oberwellen_taktfrequenz(k: Kontext):
    return linien.pruefe(k)


@erkenner("SOLAR_WECHSELRICHTER")
def solar_wechselrichter(k: Kontext):
    return _nur(tagesgang.pruefe(k), "SOLAR_WECHSELRICHTER")


@erkenner("DAEMMERUNGSSTOERER")
def daemmerungsstoerer(k: Kontext):
    return _nur(tagesgang.pruefe(k), "DAEMMERUNGSSTOERER")


@erkenner("WIEDERKEHRENDER_STOERER")
def wiederkehrender_stoerer(k: Kontext):
    return _nur(tagesgang.pruefe(k), "WIEDERKEHRENDER_STOERER")


@erkenner("WOCHENMUSTER")
def wochenmuster(k: Kontext):
    return wochengang.pruefe(k)


@erkenner("ERHOEHTE_STREUUNG")
def erhoehte_streuung(k: Kontext):
    return streuung.pruefe(k)


@erkenner("PEGELSPRUNG_DAUERHAFT")
def pegelsprung_dauerhaft(k: Kontext):
    return sprung.pruefe(k)


@erkenner("WETTERBEZUG")
def wetter_bezug(k: Kontext):
    return wetterbezug.pruefe(k)


@erkenner("KURZER_BREITBANDIMPULS")
def kurzer_breitbandimpuls(k: Kontext):
    return _nur(breitband.pruefe(k), "KURZER_BREITBANDIMPULS")


@erkenner("BREITBAND_EREIGNIS")
def breitband_ereignis(k: Kontext):
    return _nur(breitband.pruefe(k), "BREITBAND_EREIGNIS")


@erkenner("BREITBAND_NEIGUNG")
def breitband_neigung(k: Kontext):
    return _nur(breitband.pruefe(k), "BREITBAND_NEIGUNG")


@erkenner("PLATEAU_KANTEN")
def plateau_kanten(k: Kontext):
    return kanten.pruefe(k)


@erkenner("SCHMALBANDIGER_DAUERTRAEGER")
def schmalbandiger_dauertraeger(k: Kontext):
    return dauertraeger.pruefe(k)
