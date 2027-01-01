# ENAMS-Auswertung

Auswertung von Messdaten des ENAMS-Systems (Electrical Noise Area Measurement System):
Störpegel von ca. 66 kHz bis 31 MHz, Analyse der Amateurfunkbänder im Zeitverlauf,
Tag/Nacht-Vergleich und Vergleich mit dem Referenzniveau „Rural“ (IARU / ITU-R P.372).

Details: [Architekturdokument](docs/architektur.md)

## Struktur

| Ordner / Datei | Inhalt |
| --- | --- |
| `enams/` | Analysekern, Datenquellen (`quellen/`), Prüfprogramme (`helfer/`), Berichtserzeugung (`bericht/`), Prüfansicht der Helfer-Ergebnisse (`pruefansicht/`), Bewertung der Helfer (`bewertung/`), Weboberfläche zum Starten (`starter/`) |
| `wissen/kategorien/` | Wissensdatenbank: Kategorien von Störern und Merkmalen (YAML) |
| `wissen/frequenzliste.yaml` | Zentrale Frequenzliste: zugewiesene Bereiche und bekannte Frequenzen, gegen die Dauerträger geprüft werden |
| `tests/` | pytest-Tests |
| `vorlagen/` | Vorlagen, z. B. Eingriffsprotokoll |
| `tools/` | Geheimnis- und Versions-Prüfung für Git-Hooks und CI |
| `docs/` | Architektur, Abbildungen, Build-Pipeline für HTML/PDF |
| `config.default.json` | Default-Konfiguration (ohne Zugangsdaten) |
| [`CHANGELOG.md`](CHANGELOG.md) | Änderungen je Version: Programm, Berichtsvorlage, Störbild-Verfahren, Grundlagen, Frequenzliste und jeder Helfer |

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

**KI-Interpretation:** Kernaussagen und Interpretation (Abschnitt 4) schreibt ein Sprachmodell (Abschnitt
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
| `python -m enams.bericht --from 2026-11-23 --to 2026-11-29` | Einsatzbericht (PDF, Protokoll, abgerufene Daten zu Wetter, Kp-Index und Gewittern als `…_Wetter-<Dienst>.json`, `…_Kp-gfz.json` und `…_Gewitter-iem.json`; Rohdaten-ZIP nur mit `--raw-data`) nach `berichte/`; Dateinamen `YYYY-MM-DD_hh-mm_ENAMS-<Station>_<Zeitraum>_v<Version>_…` (Erzeugung in UTC), mit Bericht-ID nur, wenn der Name schon vergeben ist; Daten aus `ENAMS_TESTDATEN` oder `--day-zips`, Optionen mit `--help` |
| `python -m enams.bericht --deployment Bayreuth` | Bericht für einen Einsatz aus dem Gerätebuch (Nummer, Standort oder `latest`); Zeitraum aus dem Gerätebuch, ein laufender Einsatz bis heute. `--deployments` listet die Einsätze mit Nummer |
| `python -m enams.bericht --weeks` / `--weeks 2` | Bericht für die laufende Kalenderwoche bzw. die letzten beiden Wochen, jeweils Montag bis heute (UTC); mit `--deployment` auf dessen Tage begrenzt |
| `python -m enams.bericht … --output-format html` / `both` | Bericht und Anhang als HTML statt PDF bzw. in beiden Formaten (Default `pdf`: nur PDF) |
| `python -m enams.bericht … --image-format png` | alle Diagramme als PNG einbetten wie bis 0.13.0 (Default `webp`: im HTML verlustfrei als WebP, im PDF die Wochen-Spektren als Vektorgrafik SVG; KW 48: HTML 12 statt 25 MB, PDF 15,5 statt 18 MB) |
| `python -m enams.bericht --report-id <ID> -m "Was geändert wurde"` | Neue Version eines vorhandenen Berichts (die Bericht-ID steht auf seiner ersten Seite); Zeitraum, Bänder und Änderungshistorie von der Vorgängerversion. Ohne `-m` öffnet sich ein Texteditor für die Beschreibung (wie `git commit`) |
| `python -m enams.abruf --from 2026-11-23 --to 2026-11-29` | Tage aus der Datenbank des Empfängers als Tages-ZIPs nach `ENAMS_TESTDATEN` (oder `--target`) holen; ohne Datum die letzten 7 Tage. Dateien des Geräts werden nie überschrieben |
| `python -m enams.bericht --from-database --from … --to …` | wie oben, fehlende Tage vorher aus der Datenbank holen; Kalibrierdatum, Gerätesoftware und Umweltdaten aus der Datenbank in den Bericht; Zeitversatz und Kalibrierung der Tagesdateien gegen die Datenbank prüfen |
|  | Umfasst der Zeitraum mehrere Einsätze laut Gerätebuch, entsteht je Einsatz ein eigener Bericht; der Tag eines Wechsels gehört zu beiden, jeder wertet nur die Messungen seines Einsatzes aus; Tage ohne Einsatz werden nicht ausgewertet |
|  | Störer-Merkmale werden zu Störbildern A, B … zusammengefasst: gleichzeitig (Korrelation ≥ `interference_patterns.correlation_min`, Default 0,8) und wiederkehrend (gleiche Kategorie, Frequenzbereiche decken sich zu ≥ `interference_patterns.frequency_overlap_min`, Default 0,5; bei Kämmen außerdem gleicher Linienabstand auf `interference_patterns.comb_spacing_tolerance`, Default 3 %). Finden zwei Helfer denselben Störer, verweist das zweite Merkmal auf das erste, gehört zu dessen Störbild und zählt nicht als eigenes Störer-Merkmal (Doppelmeldung). Die Diagramme zeigen die Störbilder in der Farbe ihrer Kategorie. Der Bericht zeigt Störbilder, die den Rauschboden messbar anheben (mindestens 1 dB, `interference_patterns.measurable_db`) oder in mindestens 15 % der Messungen aktiv sind (`interference_patterns.report_min_active_fraction`); alle übrigen stehen nur im Protokoll. Die Executive Summary nennt die mit der höchsten Priorität (Dauer in h × Erhöhung des Rauschbodens in dB) und getrennt davon die ohne Priorität, die oft aktiv sind |
| `python -m enams.starter` | Weboberfläche auf `http://127.0.0.1:8765/`: Formular für die Optionen des Berichts (Einsatz aus dem Gerätebuch oder Zeitraum, Gerätebuch, KI-Auswertung und Modell, Datenbankabgleich, Rohdaten, neue Version eines bestehenden Berichts), Ordner und Dateien auch per Dateidialog; Start mit Live-Ausgabe und Links zu den erzeugten Dateien; `--port`, `--no-browser` |
| `python -m enams.bericht … --interventions enams-full_332_….json` | vor dem Bericht die Eingriffe aus einem Export der App (`enams-interventions/1` oder `enams-full/1`) ins Eingriffsprotokoll übernehmen, wie der Import darunter; in der Weboberfläche das Feld „Eingriffe“ |
| `python -m enams.protokoll import enams-interventions_332_….json` | Eingriffe vor Ort aus der App (`enams-interventions/1` oder Gesamtexport `enams-full/1`, geprüft gegen das JSON-Schema) oder der Vorlage (`.csv`, dann mit `--station`) ins Eingriffsprotokoll `daten/protokoll.sqlite`; erneuter Import erzeugt keine Doppel, in der App gelöschte Eingriffe des Exportzeitraums werden entfernt. `… list --station 332 --from … --to …` zeigt sie mit den Buchstaben wie im Bericht |
| `python -m enams.bewertung serve` | Seite auf `http://127.0.0.1:8767/`, um die Analyse-Helfer zu bewerten: Fälle mit Messdaten beurteilen, ganze Tage ansehen, nicht erkannte Störer eintragen, Gesamturteil je Helfer. In den Bericht gehen nur Helfer ein, die in der Konfiguration eingeschaltet sind (`analysis.helpers`) |
| `python -m enams.bewertung prepare --helper luecken` | neue Runde für diese Seite: den Helfer über alle Einsätze laufen lassen (`--helper` mehrfach möglich); `results --helper luecken` gibt die Urteile aus |
| `python -m enams.pruefansicht show --protocol <…_Protokoll.json> --pattern B` | Prüfansicht: Messdaten in voller Auflösung dort, wo die Helfer Störer erkannt haben (Wasserfall in dB über Rural, Pegelverlauf, Spektrenvergleich) als HTML nach `berichte/pruefansicht/`. Auswahl mit `--finding`, `--pattern`, `--helper`, `--category`, `--unrated`, `--sample N` (`--seed`); Daten aus `ENAMS_TESTDATEN` oder `--day-zips`, die SHA-256 der Tages-ZIPs werden gegen das Protokoll geprüft. `list` zeigt die Auswahl mit bisherigem Urteil. Parameter unter `review` in der Konfiguration |
| `python -m enams.pruefansicht rate --protocol <…> --finding 17 --rating rejected --note "…"` | Urteil zu Merkmalen festhalten (`confirmed`, `rejected` = Fehlalarm, `open`); echt, aber schlecht abgegrenzt zusätzlich `--issue time-too-short` (auch davor/danach zu sehen), `time-too-long`, `freq-too-narrow`, `freq-too-wide`, `wrong-category`: als Vorkommen mit Bewertung in der Wissensdatenbank `daten/wissen.sqlite`; spätere Prüfansichten und Berichte (Historie) sehen es |
| `make test` | Tests ausführen (liest `.env`; Testdaten aus `ENAMS_TESTDATEN`, sonst aus `tests/testdaten/`; fehlen sie, werden die Tests mit Testdaten übersprungen) |
| `make test-parallel` | alle Tests in fünf Gruppen gleichzeitig, auf dem Laptop etwa 45 s statt 2:30 Minuten (nach einer Änderung an `raster.py` oder `csv_dateien.py` einmal etwa 2 Minuten, die Kammsuche rechnet dann neu); eine Gruppe allein mit `make testgruppe-1` bis `testgruppe-5` |
| `make referenz` | Referenz des Ergebnisvergleichs (`tests/referenz/`) nach einer beabsichtigten Änderung der Ergebnisse neu schreiben und die Unterschiede ausgeben; der Vergleich läuft als Testgruppe 4 bei jedem Testlauf mit |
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
| `/geraetebuch` | Exporte der App, nur lesend (für die Weboberfläche und `--equipment-log /geraetebuch/…`) | `ENAMS_EQUIPMENT_LOG_DIR` (Default: Ordner der Tages-ZIPs) |
| `/app/daten` | Wissensdatenbank, Eingriffsprotokoll (SQLite) | `ENAMS_ORDNER_DATEN` (Default `./daten`) |
| `/app/berichte` | erzeugte Berichte | `ENAMS_ORDNER_BERICHTE` (Default `./berichte`) |
| `/konfig` | `config.local.json` mit Zugangsdaten, Logo, Formular-YAML | `ENAMS_ORDNER_KONFIG` (Default `./konfig`) |

**Weboberfläche im Container**

`docker compose up -d web` startet den Starter (`enams.starter`) als dauerhaften Dienst. Er ist erreichbar unter
`http://<Rechner>:8765/` (Port `ENAMS_WEB_PORT`) und läuft nach einem Neustart des Rechners wieder an; beenden mit
`docker compose stop web`.

- **Zugriff:** nur von diesem Rechner und aus `ENAMS_WEB_ALLOWED_NETWORKS` (Default `192.168.10.0/24`). Aufruf über
  die IP-Adresse oder den Rechnernamen; weitere Namen in `ENAMS_WEB_HOSTNAMES`.
- **Ordner:** Die Seite bietet nur die eingehängten Ordner `/tageszips`, `/geraetebuch` und `/app/berichte` an und
  nimmt keine Pfade außerhalb davon an.
- **Laufender Bericht:** Ein Neustart des Containers (auch `docker compose build` mit anschließendem `up`) bricht
  ihn ab.
- **Ruhezustand:** Der Container hält den Rechner nicht wach. Den Haken dafür gibt es nur im Starter ohne Container.

**Sprachmodelle im Container**

- **Laptop:** Mit `COMPOSE_FILE=docker-compose.yml:docker-compose.laptop.yml` in der `.env` nutzen die Container das
  Netz des Rechners (Host-Netz). Sie erreichen das lokale Ollama dann unter derselben Adresse wie die Programme auf
  dem Rechner (`127.0.0.1:11435`), ohne dass Ollama anders eingestellt werden muss. Die Weboberfläche liegt dort auf
  Port 8766 (`ENAMS_WEB_PORT`), damit 8765 für den Starter ohne Container frei bleibt.
- **Modelle im Netz:** Ein Modell auf einem anderen Rechner, z. B. im Modell-Container der NAS, bekommt in
  `config.local.json` eine eigene `url`. Die gilt dann vor `language_model.access.ollama.url`:

  ```json
  {"language_model": {"models": {
    "nas-qwen": {"provider": "ollama", "model": "qwen3:8b", "url": "http://192.168.10.5:11434", "timeout_s": 7200}}}}
  ```

**Schlüssel für Cloud-Modelle außerhalb des Containers**

Die Schlüssel für Claude und ChatGPT gehören nicht in `konfig/config.local.json`, sondern je in eine eigene Datei.
Die Datei liegt außerhalb des per Synology Drive synchronisierten Projektordners und enthält nur den Schlüssel:

```sh
mkdir -p ~/.config/enams && install -m 600 /dev/null ~/.config/enams/anthropic_api_key
nano ~/.config/enams/anthropic_api_key                       # Schlüssel eintragen
echo 'ENAMS_SECRET_ANTHROPIC_API_KEY=/home/BENUTZER/.config/enams/anthropic_api_key' >> .env
```

- **Durchreichen:** Docker reicht die Datei nur zur Laufzeit als Secret unter `/run/secrets/anthropic_api_key` durch.
  Das Programm liest sie über `ENAMS_LLM_API_KEY_FILE`, die Variable enthält also nur den Pfad.
- **Nicht gespeichert:** Im Image, in der Konfiguration, in den Umgebungsvariablen und in `docker inspect` steht der
  Schlüssel nicht.
- **Rechte:** Besitzer der Datei muss die Benutzerkennung des Containers sein (`ENAMS_UID`).
- **Ohne Eintrag:** Fehlt `ENAMS_SECRET_…`, steht an seiner Stelle `/dev/null`, also kein Schlüssel.
- **ChatGPT:** Für ChatGPT gilt dasselbe mit `ENAMS_SECRET_OPENAI_API_KEY`.

`<VARIABLE>_FILE` funktioniert für alle Zugangsdaten aus Abschnitt 3a der Architektur (z. B. `ENAMS_DB_PASSWORD_FILE`),
auch ohne Docker.

**Datenbank des Empfängers**

Zugangsdaten in `konfig/config.local.json` (nur die Abweichungen vom Default; die Adresse kann sich per DHCP ändern):

```json
{"database": {"access": {"host": "192.168.x.y", "user": "enams", "password": "…"}}}
```

Das Programm öffnet die Verbindung schreibgeschützt und setzt nur SELECT ab. Eine aus der Datenbank erzeugte
Tagesdatei hat das Format des Geräts, enthält aber den ganzen Tag (die CSV des Geräts endet um 22:50 UTC) und trägt im
ZIP-Kommentar Programmversion und Abrufzeit. Tage, die vor Tagesende + `database.trailing_min` (60 min) geholt
wurden, holt der nächste Abgleich erneut. Bleibt eine Antwort der Datenbank länger als `database.timeout_s` (120 s) aus,
endet der Abgleich mit einer Fehlermeldung; fertig geholte Tage bleiben gespeichert.

**Test auf dem eigenen Rechner (Linux Mint)**

```sh
sudo apt install docker-compose-v2            # einmalig, falls „docker compose“ fehlt
echo 'ENAMS_ORDNER_TAGESZIPS=/pfad/zu/den/tageszips' >> .env   # z. B. derselbe Ordner wie ENAMS_TESTDATEN
mkdir -p daten berichte konfig                # vorher anlegen, sonst legt Docker sie mit root als Besitzer an
docker compose build
docker compose run --rm enams enams.helfer list
docker compose run --rm enams enams.bericht --from 2026-11-23 --to 2026-11-29
docker compose run --rm enams enams.bericht --from-database --from 2026-12-01 --to 2026-12-07
docker compose up -d web                      # Weboberfläche, auf dem Laptop http://127.0.0.1:8766/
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
