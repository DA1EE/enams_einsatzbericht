"""Erkennung: der Kontext mit den Messdaten eines Zeitraums und der Lauf aller Analyse-Helfer darüber.

Welcher Helfer welche Kategorie des Wissenskatalogs prüft, steht nur beim Helfer selbst (enams/helfer). Name und Version des
Helfers stehen an jedem Merkmal.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import pandas as pd
from .helfer import je_kategorie
from .merkmale import Merkmal, nummerieren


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
    traeger: list = field(default_factory=list)          # je Tag Kandidaten für Dauerträger (tagesauszug.tageslinien)
    nachbarn: list = field(default_factory=list)         # je Tag Rauschen neben jedem Bereich (tagesauszug.nachbarpegel)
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
    # Ergebnis der Helfer neben den Merkmalen, je Kategorie des letzten Aufrufs (helfer.helfer)
    nicht_geprueft: dict[str, str] = field(default_factory=dict)      # Grund: weder Befund noch „kein Befund“
    verworfen: dict[str, list[dict]] = field(default_factory=dict)    # gefundene Änderungen, die kein Merkmal wurden, mit Grund


def erkenne(katalog: dict, kontext: Kontext) -> list[Merkmal]:
    """Alle umgesetzten Kategorien des Katalogs prüfen, jeder Helfer läuft einmal. Welche Kategorien nicht prüfbar waren, steht
    danach mit Grund in kontext.nicht_geprueft."""
    zustaendig = je_kategorie()
    je = {s: [] for s, k in katalog.items() if k.status == "umgesetzt" and s in zustaendig}
    # in the order of the catalogue: raster runs before dauertraeger, which otherwise would start the comb search itself
    for h in {zustaendig[s].name: zustaendig[s] for s in je}.values():
        for f in h.funktion(kontext):
            if f.kategorie in je:
                je[f.kategorie].append(f)
    return nummerieren([f for merkmale in je.values() for f in merkmale])   # findings of the same start in the order of the catalogue
