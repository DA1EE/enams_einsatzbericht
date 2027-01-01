"""Erkennung: der Kontext mit den Messdaten eines Zeitraums und der Lauf aller Analyse-Helfer darüber.

Welcher Helfer welche Kategorie des Wissenskatalogs prüft, steht nur beim Helfer selbst (enams/helfer). Name und Version des
Helfers stehen an jedem Merkmal.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import pandas as pd
from .helfer import eingeschaltet, je_kategorie
from .merkmale import Merkmal, nummerieren
from .modell import Messzeitraum


@dataclass(kw_only=True)
class Kontext(Messzeitraum):
    """Eingaben der Helfer; Bericht, Kommandozeile und Skripte bauen ihn mit bericht.kontext."""
    cfg: dict
    daten: object | None = None                          # die geladenen Daten (bericht.daten.Berichtsdaten), nichts ausgeblendet
    dcf: pd.DataFrame | None = None                      # Spalten zeit, traeger, rauschen, l152, l915
    meta: list = field(default_factory=list)             # je Messung aus der Datenbank (Versatz M_Start)
    standort: dict | None = None
    standort_ist_default: bool = False
    spektren: list = field(default_factory=list)         # Spektren je Frequenzbereich (z. B. je Band), ohne ferne Aussendungen
    lf: list = field(default_factory=list)               # Spektren je Tag im LF-Bereich 66–200 kHz (Helfer linien)
    uebersicht: list = field(default_factory=list)       # je Tag gesamter Messbereich, verdichtet (breitband, kanten, eingriffe)
    traeger: list = field(default_factory=list)          # je Tag Kandidaten für Dauerträger (tagesauszug.tageslinien)
    nachbarn: list = field(default_factory=list)         # je Tag Rauschen neben jedem Bereich (tagesauszug.nachbarpegel)
    aussendungen: dict = field(default_factory=dict)     # je Band ferne breitbandige Aussendungen (tagesauszug.aussendungen)
    zellen: list = field(default_factory=list)           # je Tag Rauschboden in schmalen Zellen (tagesauszug.rauschzellen)
    wetter: object | None = None                         # Wetterdaten am Einsatzort (quellen.wetter.Wetter) oder None
    gewitter: object | None = None                       # Gewitter in der Umgebung (quellen.gewitter.Gewitter) oder None
    ausfall: dict[str, str] = field(default_factory=dict)             # wetter, gewitter -> Grund, warum die Angaben fehlen
    tageszips: dict = field(default_factory=dict)        # Tag -> Tagesdatei; Helfer raster liest daraus den ganzen Messbereich
    raster_kaemme: list | None = None                    # gefundene Kämme mit ihren Linien (raster.kaemme)
    # Messzeitpunkte der Tagesdateien, die nicht ausgewertet werden: eigener Funkbetrieb (in den Daten maskiert) und Zeit
    # außerhalb des Einsatzes (in den Daten nicht enthalten)
    gesperrt: set = field(default_factory=set)
    # Ergebnis der Helfer neben den Merkmalen, je Kategorie des letzten Aufrufs (helfer.helfer)
    nicht_geprueft: dict[str, str] = field(default_factory=dict)      # Grund: weder Befund noch „kein Befund“
    verworfen: dict[str, list[dict]] = field(default_factory=dict)    # gefundene Änderungen, die kein Merkmal wurden, mit Grund


def erkenne(katalog: dict, kontext: Kontext, nur: str | None = None) -> list[Merkmal]:
    """Alle umgesetzten Kategorien des Katalogs prüfen, jeder eingeschaltete Helfer läuft einmal; nur: Name des einzigen Helfers,
    der laufen soll, auch wenn er abgeschaltet ist. Welche Kategorien nicht prüfbar waren, steht danach mit Grund in
    kontext.nicht_geprueft."""
    zustaendig, laufen = je_kategorie(), {nur} if nur else eingeschaltet(kontext.cfg)
    je = {s: [] for s, k in katalog.items() if k.status == "umgesetzt" and s in zustaendig and zustaendig[s].name in laufen}
    # in the order of the catalogue: raster runs before dauertraeger, which otherwise would start the comb search itself
    for h in {zustaendig[s].name: zustaendig[s] for s in je}.values():
        for f in h.funktion(kontext):
            if f.kategorie in je:
                je[f.kategorie].append(f)
    return nummerieren([f for merkmale in je.values() for f in merkmale])   # findings of the same start in the order of the catalogue
