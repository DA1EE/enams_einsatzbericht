# ENAMS-Auswertung

Auswertung von Messdaten des ENAMS-Systems (Electrical Noise Area Measurement System):
Störpegel von ca. 66 kHz bis 31 MHz, Analyse der Amateurfunkbänder im Zeitverlauf,
Tag/Nacht-Vergleich und Vergleich mit dem Referenzniveau „Rural“ (IARU / ITU-R P.372).

Details: [Architekturdokument](docs/architektur.md)

## Struktur

| Ordner / Datei | Inhalt |
| --- | --- |
| `enams/` | Analysekern, Datenquellen (`quellen/`), Prüfprogramme (`helfer/`), Berichtserzeugung (`bericht/`) |
| `wissen/kategorien/` | Wissensdatenbank: Kategorien von Störern und Merkmalen (YAML) |
| `tests/` | pytest-Tests |
| `vorlagen/` | Vorlagen, z. B. Eingriffsprotokoll |
| `tools/` | Geheimnis- und Versions-Prüfung für Git-Hooks und CI |
| `docs/` | Architektur, Abbildungen, Build-Pipeline für HTML/PDF |
| `config.default.json` | Default-Konfiguration (ohne Zugangsdaten) |

## Einrichtung

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
make hooks                 # Git-Hooks: Zugangsdaten und Versionsnummern (je Commit höchstens eine Stufe)
echo 'ENAMS_TESTDATEN=/pfad/zu/Messdaten' > .env   # Testdaten (nur lokal)
```

Zugangsdaten gehören ausschließlich in `config.local.json` (wird beim ersten Start angelegt,
nicht versioniert) oder in Umgebungsvariablen – siehe Architektur, Abschnitt 3a.

## Befehle

| Befehl | Wirkung |
| --- | --- |
| `python -m enams.bericht --von 2026-11-23 --bis 2026-11-29` | Einsatzbericht (PDF, HTML, Protokoll, Rohdaten-ZIP) nach `berichte/`; Daten aus `ENAMS_TESTDATEN` oder `--tageszips`, Optionen mit `--help` |
| `python -m enams.bericht --bericht-id <ID> -m "Was geändert wurde"` | Neue Version eines vorhandenen Berichts; Zeitraum, Bänder und Änderungshistorie von der Vorgängerversion. Ohne `-m` öffnet sich ein Texteditor für die Beschreibung (wie `git commit`) |
| `make test` | Tests ausführen (liest `.env`; Tests mit Testdaten werden ohne `ENAMS_TESTDATEN` übersprungen) |
| `make geheimnisse` | Alle versionierten Dateien auf Zugangsdaten prüfen |
| `make docs` | Architektur als HTML und PDF nach `build/` (benötigt Pandoc, PlantUML, WeasyPrint oder `Dockerfile.docs`) |
| `make bilder` | Abbildungen in `docs/bilder/` aus Testdaten neu erzeugen |

## Lizenz

[MIT](LICENSE)
