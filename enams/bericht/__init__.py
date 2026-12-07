"""Berichtsmodul: Einsatzbericht ENAMS als HTML und PDF (Architektur 7d, 7g).

Ablauf: Daten laden (daten) -> Merkmale und Kennzahlen (kennzahlen) -> Diagramme (diagramme)
-> HTML-Vorlage mit CSS Paged Media -> PDF mit WeasyPrint (erzeugen).

Stand dieser Version: alle Abschnitte, die sich aus Messdaten, Gerätebuch und Konfiguration füllen lassen.
Formularangaben kommen aus einer optionalen YAML-Datei, Wetterdaten von Bright Sky bzw. Open-Meteo (quellen.wetter).
KI-Texte sind noch nicht angebunden und erscheinen mit dem festgelegten Hinweistext; ebenso Wetterdaten, wenn der Abruf scheitert.

Aufruf: python -m enams.bericht --tageszips <Ordner> --von 2026-11-23 --bis 2026-11-29
"""

VORLAGE_NAME = "Einsatzbericht ENAMS"
VORLAGE_VERSION = "0.10.0"  # Template-Version (Semantic Versioning), ändert sich nur mit der Vorlage
VORLAGE_OWNER = "Lucas, DA1EE"
