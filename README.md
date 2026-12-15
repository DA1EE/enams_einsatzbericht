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
| `wissen/frequenzliste.yaml` | Zentrale Frequenzliste: zugewiesene Bereiche und bekannte Frequenzen, gegen die Dauerträger geprüft werden |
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

**KI-Interpretation:** Kernaussagen und Interpretation (Abschnitt 7) schreibt ein Sprachmodell (Abschnitt
`language_model` der Konfiguration). Unter `models` stehen beliebig viele benannte Modelle, je Modell der Anbieter
(`provider`: `anthropic`, `openai` für ChatGPT, `ollama` für lokale Modelle) und eigene Einstellungen; `default` ist das
Standardmodell, `--model NAME` wählt ein anderes, `--models` listet alle. Zugang einmal je Anbieter unter `access`.
Claude: `ant auth login` (Anmeldung im Browser) oder `language_model.access.anthropic.api_key` bzw. `ENAMS_LLM_API_KEY`;
ChatGPT: `language_model.access.openai.api_key` bzw. `ENAMS_OPENAI_API_KEY` oder `OPENAI_API_KEY`. Beispiel für
`config.local.json` (Claude und ChatGPT kommen aus `config.default.json` dazu; Einträge mit `_` sind Kommentare):

```json
{"language_model": {
  "default": "qwen4",
  "access": {"ollama": {"url": "http://127.0.0.1:11435"}, "anthropic": {"api_key": ""}},
  "models": {
    "qwen4":   {"provider": "ollama", "model": "qwen4:latest", "think": false, "max_tokens": 4096, "timeout_s": 7200},
    "qwen3.6": {"provider": "ollama", "model": "qwen3.6:27b", "think": false, "max_tokens": 4096, "timeout_s": 7200},
    "_excluded": {"phi:latest": "Kontext nur 2048 Tokens"}}}}
```

```bash
python -m enams.bericht --models                                   # konfigurierte Modelle, * = Standard
python -m enams.bericht --weeks --model claude                    # diesen Bericht mit Claude
```

Ohne erreichbares Modell entsteht der Bericht mit dem Hinweis „Interpretation nicht verfügbar“; `--no-ai` verzichtet
bewusst auf die Anfrage.

## Befehle

| Befehl | Wirkung |
| --- | --- |
| `python -m enams.bericht --from 2026-11-23 --to 2026-11-29` | Einsatzbericht (PDF, HTML, Protokoll; Rohdaten-ZIP nur mit `--raw-data`) nach `berichte/`; Daten aus `ENAMS_TESTDATEN` oder `--day-zips`, Optionen mit `--help` |
| `python -m enams.bericht --deployment Bayreuth` | Bericht für einen Einsatz aus dem Gerätebuch (Nummer, Standort oder `latest`); Zeitraum aus dem Gerätebuch, ein laufender Einsatz bis heute. `--deployments` listet die Einsätze mit Nummer |
| `python -m enams.bericht --weeks` / `--weeks 2` | Bericht für die laufende Kalenderwoche bzw. die letzten beiden Wochen, jeweils Montag bis heute (UTC); mit `--deployment` auf dessen Tage begrenzt |
| `python -m enams.bericht … --image-format png` | alle Diagramme als PNG einbetten wie bis 0.13.0 (Default `webp`: im HTML verlustfrei als WebP, im PDF die Wochen-Spektren als Vektorgrafik SVG; KW 48: HTML 12 statt 25 MB, PDF 15,5 statt 18 MB) |
| `python -m enams.bericht --report-id <ID> -m "Was geändert wurde"` | Neue Version eines vorhandenen Berichts; Zeitraum, Bänder und Änderungshistorie von der Vorgängerversion. Ohne `-m` öffnet sich ein Texteditor für die Beschreibung (wie `git commit`) |
| `python -m enams.abruf --from 2026-11-23 --to 2026-11-29` | Tage aus der Datenbank des Empfängers als Tages-ZIPs nach `ENAMS_TESTDATEN` (oder `--target`) holen; ohne Datum die letzten 7 Tage. Dateien des Geräts werden nie überschrieben |
| `python -m enams.bericht --from-database --from … --to …` | wie oben, fehlende Tage vorher aus der Datenbank holen; Kalibrierdatum, Gerätesoftware und Umweltdaten aus der Datenbank in den Bericht |
|  | Umfasst der Zeitraum mehrere Einsätze laut Gerätebuch, entsteht je Einsatz ein eigener Bericht; der Tag eines Wechsels gehört zu beiden, Tage ohne Einsatz werden nicht ausgewertet |
|  | Störer-Merkmale werden zu Störbildern A, B … zusammengefasst: gleichzeitig (Korrelation ≥ `interference_patterns.correlation_min`, Default 0,8) und wiederkehrend (gleiche Kategorie, Frequenzbereiche decken sich zu ≥ `interference_patterns.frequency_overlap_min`, Default 0,5); die Diagramme zeigen die Störbilder in der Farbe ihrer Kategorie, der Bericht sortiert sie nach Priorität (Dauer in h × Erhöhung des Rauschbodens in dB) |
| `python -m enams.protokoll import enams-interventions_332_….json` | Eingriffe vor Ort aus der App (`enams-interventions/1` oder Gesamtexport `enams-full/1`, geprüft gegen das JSON-Schema) oder der Vorlage (`.csv`, dann mit `--station`) ins Eingriffsprotokoll `daten/protokoll.sqlite`; erneuter Import erzeugt keine Doppel, in der App gelöschte Eingriffe des Exportzeitraums werden entfernt. `… list --station 332 --from … --to …` zeigt sie mit den Buchstaben wie im Bericht |
| `make test` | Tests ausführen (liest `.env`; Tests mit Testdaten werden ohne `ENAMS_TESTDATEN` übersprungen) |
| `make geheimnisse` | Alle versionierten Dateien auf Zugangsdaten prüfen |
| `make docs` | Architektur als HTML und PDF nach `build/` (benötigt Pandoc, PlantUML, WeasyPrint oder `Dockerfile.docs`) |
| `make bilder` | Abbildungen in `docs/bilder/` aus Testdaten neu erzeugen |

## Betrieb mit Docker

Ein Container `enams` enthält Code, Default-Konfiguration, Katalog und Vorlagen (Python 3.14, WeasyPrint mit Pango,
DejaVu-Schriften). Zugangsdaten, Messdaten und Berichte liegen außerhalb des Images in eingehängten Ordnern; welche das
sind, steht in einer `.env` neben `docker-compose.yml` (Vorlage: `vorlagen/docker.env`). Der Bericht liest Tages-ZIPs;
fehlende Tage holt `enams.abruf` bzw. `enams.bericht --from-database` aus der Datenbank des Empfängers; der Tagesdatei des Geräts fehlt die letzte Stunde (Export bis 22:50), sie kommt als `<Station>_<Datum>_ergaenzung.zip` daneben.

| Ordner im Container | Inhalt | Variable in `.env` |
| --- | --- | --- |
| `/tageszips` | Tages-ZIPs und Gerätebuch aus der App (`enams-logbook_*.json` oder `enams-full_*.json`, der neueste gilt); der Abgleich schreibt fehlende Tage hinein | `ENAMS_ORDNER_TAGESZIPS` |
| `/app/daten` | Wissensdatenbank, Eingriffsprotokoll (SQLite) | `ENAMS_ORDNER_DATEN` (Default `./daten`) |
| `/app/berichte` | erzeugte Berichte | `ENAMS_ORDNER_BERICHTE` (Default `./berichte`) |
| `/konfig` | `config.local.json` mit Zugangsdaten, Logo, Formular-YAML | `ENAMS_ORDNER_KONFIG` (Default `./konfig`) |

**Datenbank des Empfängers**

Zugangsdaten in `konfig/config.local.json` (nur die Abweichungen vom Default; die Adresse kann sich per DHCP ändern):

```json
{"database": {"access": {"host": "192.168.x.y", "user": "enams", "password": "…"}}}
```

Das Programm öffnet die Verbindung schreibgeschützt und setzt nur SELECT ab. Eine aus der Datenbank erzeugte
Tagesdatei hat das Format des Geräts, enthält aber den ganzen Tag (die CSV des Geräts endet um 22:50 UTC) und trägt im
ZIP-Kommentar Programmversion und Abrufzeit. Tage, die vor Tagesende + `database.trailing_min` (60 min) geholt
wurden, holt der nächste Abgleich erneut.

**Test auf dem eigenen Rechner (Linux Mint)**

```sh
sudo apt install docker-compose-v2            # einmalig, falls „docker compose“ fehlt
echo 'ENAMS_ORDNER_TAGESZIPS=/pfad/zu/den/tageszips' >> .env   # z. B. derselbe Ordner wie ENAMS_TESTDATEN
mkdir -p daten berichte konfig                # vorher anlegen, sonst legt Docker sie mit root als Besitzer an
docker compose build
docker compose run --rm enams enams.helfer list
docker compose run --rm enams enams.bericht --from 2026-11-23 --to 2026-11-29
docker compose run --rm enams enams.bericht --from-database --from 2026-12-01 --to 2026-12-07
```

Die Berichte landen in `berichte/` wie beim Aufruf ohne Container. Ohne `-m` öffnet eine neue Berichtsversion im
Container den Editor nano.

**Synology NAS**

Voraussetzungen: DSM 7.2 mit Container Manager und ein Modell mit x86_64 oder ARMv8 (64 Bit); für 32-Bit-ARM gibt es die
Python-Pakete nicht fertig gebaut. Der Projektordner wird per Synology Drive auf die NAS synchronisiert. Die `.env` darf
aber nicht im Projektordner liegen, denn Rechner und NAS brauchen verschiedene Pfade. Deshalb bekommt die NAS einen
eigenen Betriebsordner:

1. In der File Station `docker/enams/` mit den Unterordnern `daten`, `berichte` und `konfig` anlegen.
2. `docker-compose.yml` aus dem Projektordner dorthin kopieren und `vorlagen/docker.env` als `.env` daneben legen.
   Darin den Quellordner (`ENAMS_QUELLCODE`), den Ordner der Tages-ZIPs und die Benutzerkennung eintragen.
   Die Benutzerkennung zeigt `id BENUTZER` per SSH; DSM-Benutzer beginnen meist bei 1026, die Gruppe users ist 100.
3. Per SSH bauen und aufrufen:

   ```sh
   cd /volume1/docker/enams
   sudo docker compose build          # holt Python-Image und Pakete aus dem Internet, dauert einige Minuten
   sudo docker compose run --rm enams enams.bericht --from 2026-11-23 --to 2026-11-29
   ```

   Auf älteren DSM-Versionen heißt der Befehl `docker-compose`.

Alternativ lässt sich das Image auf dem Rechner bauen und übertragen, wenn die NAS ebenfalls x86_64 hat:
`docker save enams-auswertung:latest | ssh BENUTZER@NAS sudo docker load`.
Nach jedem Update des Codes: `docker compose build` erneut ausführen.

## Lizenz

[MIT](LICENSE)
