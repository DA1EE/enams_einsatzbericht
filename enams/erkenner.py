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
