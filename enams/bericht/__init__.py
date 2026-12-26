"""Berichtsmodul: Einsatzbericht ENAMS als HTML und PDF (Architektur 7d, 7g).

Ablauf: Daten laden (daten) -> Merkmale und Kennzahlen (kennzahlen) -> Diagramme (diagramme)
-> HTML-Vorlage mit CSS Paged Media -> PDF mit WeasyPrint (erzeugen).

Stand dieser Version: alle Abschnitte, die sich aus Messdaten, Gerätebuch und Konfiguration füllen lassen.
Formularangaben kommen aus einer optionalen YAML-Datei, Wetterdaten von Bright Sky bzw. Open-Meteo (quellen.wetter), Gewitter
aus den Wettermeldungen der Flughäfen (quellen.gewitter).
KI-Texte (Kernaussagen, Interpretation) liefert ein Sprachmodell (ki); ist es nicht erreichbar oder besteht seine Antwort
die Prüfung nicht, erscheint der festgelegte Hinweistext, ebenso bei Wetterdaten, wenn der Abruf scheitert.

Aufruf: python -m enams.bericht --day-zips <Ordner> --from 2026-11-23 --to 2026-11-29
"""

VORLAGE_NAME = "Einsatzbericht ENAMS"
VORLAGE_VERSION = "0.32.0"  # Template-Version (Semantic Versioning), ändert sich nur mit der Vorlage
VORLAGE_OWNER = "Lucas, DA1EE"
