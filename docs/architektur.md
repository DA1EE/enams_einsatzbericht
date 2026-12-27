# ENAMS-Auswertung – Architekturdokument (Stand Phase 1)

## 1. Ziel und Kontext

Auswertung von Messdaten des ENAMS-Systems (Electrical Noise Area Measurement System). Die Empfänger erfassen den Störpegel von ca. 66 kHz bis 31 MHz im einstellbaren Raster von 2, 5 oder 10 Minuten (Standard 10 Minuten), jeweils als RMS-Wert (305 Hz Bin-Breite) und Peak-Wert (ca. 9,7 kHz Bin-Breite). Die Daten liegen über Tage bis Wochen in einer Datenbank vor.

Schwerpunkte:

- Detaillierte Analyse der Amateurfunkbänder im Messbereich über den Zeitverlauf
- Darstellung des Tagesverlaufs (insb. Tag/Nacht-Unterschiede)
- Vergleich mit dem Referenzniveau „Rural“ (IARU, basierend auf ITU-R P.372)

## 2. Gesamtarchitektur

Schichten:

1. **Datenzugriffsschicht** – Abstrakte Repository-Schnittstelle mit austauschbaren Adaptern für lokalen und zentralen Modus (siehe 4a).
2. **Analysekern** – Gemeinsame Berechnungslogik für Web und Berichte; alle Kennzahlen werden deterministisch hier berechnet.
3. **Referenzmodul** – Rural-Referenzkurve nach ITU-R P.372 / IARU; zusätzlich Residential (+5,3 dB) und City (+9,6 dB) als Hilfslinien, wie in den Referenzdiagrammen (siehe 9); Sonnenstand-Modul für Sonnenauf- und -untergang (NOAA-Algorithmus, ca. 1 Minute genau, ohne externe Abhängigkeit), genutzt für Diagramm-Referenzlinien und die Tag/Nacht-Auswertung (z. B. Solaranlage, 7d).
4. **Darstellung**
   - Web-Oberfläche (interaktiv)
   - Berichtsmodul (PDF auf Knopfdruck oder per Zeitplan)
5. **Textgenerierung** – Sprachmodell formuliert Analysetexte ausschließlich auf Basis der vom Analysekern berechneten Kennzahlen (keine Rohdaten, keine eigenen Zahlen).

**Abbildung 1 – Komponenten und Datenfluss.** Alle Quellen laufen über die Repository-Schnittstelle in den Analysekern; Web und Bericht nutzen dieselben Ergebnisse, das Sprachmodell erhält nur Kennzahlen und Merkmale.

```plantuml
@startuml komponenten
title Abbildung 1 – Komponenten und Datenfluss der ENAMS-Auswertung
skinparam componentStyle rectangle
left to right direction

package "Datenquellen" {
  database "Gerätedatenbank\nENAMSpublic (MariaDB)" as gdb
  database "Zentrale ENAMS-DB\n(Internet, Zugang offen)" as zdb
  file "Tages-ZIP\nRSFS/PSFS-CSV" as csv
  file "Gerätebuch\n(JSON-Export der App)" as gb
}

package "Paket enams (Python)" {
  component "Datenzugriff\nRepository-Schnittstelle" as repo
  component "Analysekern\nKennzahlen, Merkmale" as kern
  component "Referenzmodul\nITU-R P.372, Sonnenstand" as ref
  component "Analyse-Helfer\nversioniert, Kommandozeile" as helfer
  component "Wissenskatalog\nKategorien, Historie" as wissen
  component "Textgenerierung" as ki
}

package "Darstellung" {
  component "Web-Oberfläche\nFastAPI, Plotly" as web
  component "Berichtsmodul\nHTML -> PDF (WeasyPrint)" as rep
}

cloud "Externe Dienste" {
  component "Bright Sky (DE)" as bs
  component "Open-Meteo (Ausland)" as om
  component "GFZ (Kp-Index)" as kp
  component "IEM (Gewitter)" as iem
  component "Sprachmodell-API" as llm
}

gdb --> repo
zdb ..> repo
csv --> repo
gb --> repo
repo --> kern
ref --> kern
repo --> helfer
helfer --> kern : Merkmale mit\nHelfer und Version
wissen --> kern
wissen --> ki
kern --> web
kern --> rep
kern --> ki : nur Kennzahlen\nund Merkmale
ki --> llm
ki --> rep : KI-Texte (blau)
rep --> bs
rep --> om
rep --> kp
rep --> iem
@enduml
```

## 2a. Grundsatz: Daten liest das Programm selbst

Alle Werte aus Gerät, Datenbank, Dateien und Gerätebuch ermittelt das Programm zur Laufzeit über eigene Funktionen; nichts davon wird aus der Entwicklungsarbeit mit einem Sprachmodell von Hand eingetragen oder fest im Code hinterlegt. Die in diesem Dokument genannten Werte (z. B. Kalibrierdatum, Software-Versionen, Zeitversatz, Bin-Anzahlen, Messwerte der Testwoche) sind Prüfergebnisse mit Beispieldaten und dienen nur als Erwartungswerte für automatische Tests.

| Wert | Programmfunktion |
| --- | --- |
| Tabellen und Spalten der Gerätedatenbank | Schema-Erkennung über INFORMATION\_SCHEMA; fehlende oder geänderte Spalten werden gemeldet |
| Binärformat der Spektren | Formatprüfung je Datensatz: Bytelänge passend zu Bin\_Count bzw. Peak\_Bin\_Count |
| Frequenzachse | aus F\_Lower, BIN\_Width und Bin\_Count je Datensatz bzw. aus der CSV-Kopfspalte |
| Kalibrierdatum, Korrekturkurven | Leser für alignmentdata je DEV\_ID; Standardwert 2019-10-01 erkennt das Programm als „unbekannt“ |
| Umrechnung Datenbankwert → dBµV/m | Konstante 90 + 10·log10(50 Ω) = 106,99 dB als physikalische Formel; Gegenprobe gegen CSV automatisch, sobald beide Quellen für denselben Tag vorliegen, Abweichung > 0,1 dB als Merkmal |
| Tatsächliche Messzeit, Zeitversatz von M\_Start | je Datensatz aus M\_Times (Unix-Zeit); Versatz wird berechnet, nicht angenommen |
| Software-Versionen und Einstellungen | aus R\_VERS, P\_VERS, FFT\_Window, Sample\_Rate usw. je Datensatz; Änderungen im Berichtszeitraum werden gemeldet |
| Umweltdaten | aus aligneddata je Messung |
| Station, Einsatz, Einordnung, Umfeld des Standorts | Import des Gerätebuchs |
| Vollständigkeit, Lücken, DCF77-Kennzahlen, Merkmale | Analysekern bei jeder Auswertung neu |

- Fest im Programm stehen nur physikalische Formeln (z. B. Rural-Kurve, dBm-Umrechnung); einstellbare Größen (Schwellwerte, Erwartungswerte, Standorte, Bandgrenzen) stehen in der Konfiguration.
- Die Beispieldaten dieser Phase (KW 48 und 30.11.2026, Station 332) werden als Testdatensatz abgelegt; die hier dokumentierten Ergebnisse werden zu automatischen Regressionstests (z. B. Offset 106,99 dB ± 0,01 dB, 144 Messungen am 30.11., Versatz M\_Start 1 Stunde, 6 Merkmale in KW 48).

## 3. Technologie-Stack (Vorschlag)

- Sprache: Python
- Datenverarbeitung: pandas, NumPy, SciPy (Filter und Rangkorrelation in den Analyse-Helfern)
- Web-Backend: FastAPI
- Diagramme: Plotly (interaktiv im Web, statisch als Bild im PDF)
- Deployment: Docker / Docker Compose; getrennte Container für Web-Anwendung und Berichtserzeugung mit gemeinsamem Analysekern

## 3a. Konfiguration und Zugangsdaten

Das Projekt soll auf GitHub veröffentlicht werden können, ohne Passwörter oder Zugänge preiszugeben. Deshalb gibt es zwei Konfigurationsdateien.

| Datei | Inhalt | Im Repository |
| --- | --- | --- |
| config.default.json | alle Default-Werte (Standort-Default, DCF77, Schwellwerte, Bänder, FT8, Datenbank- und Tabellennamen); Felder für Zugangsdaten nur leer. Die Schwellwerte der Helfer zeigt sie nur, Quelle ist der Code (7i); bekannte Sender stehen in der Frequenzliste | ja |
| config.local.json | wird beim ersten Programmstart automatisch angelegt und bleibt danach dauerhaft erhalten; enthält Zugangsdaten (Datenbank, Sprachmodell) und lokale Abweichungen von den Defaults | nein, steht in .gitignore |

- Laden: Default-Datei, darüber die lokale Datei, darüber Umgebungsvariablen (ENAMS\_DB\_HOST, ENAMS\_DB\_USER, ENAMS\_DB\_PASSWORD, ENAMS\_LLM\_API\_KEY, ENAMS\_OPENAI\_API\_KEY). Zu jeder gibt es `<VARIABLE>_FILE` mit dem Pfad einer Datei, die den Wert enthält (Docker-Secrets unter `/run/secrets`). So bleibt z. B. der Schlüssel für Claude in einer Datei auf dem Host und steht weder im Image noch in der Konfiguration oder den Umgebungsvariablen des Containers. Die Variable selbst hat Vorrang vor `_FILE`, eine leere Datei gilt als nicht gesetzt. Die lokale Datei muss nur die Werte enthalten, die vom Default abweichen.
- Erster Start: Fehlt die lokale Datei, legt das Programm ein Gerüst mit leeren Zugangsfeldern an, nur für den Besitzer les- und schreibbar (Rechte 0600), und meldet, dass die Zugangsdaten einzutragen sind.
- Schutz: Das Programm verweigert den Start, wenn in der Default-Datei ein Passwort, API-Schlüssel oder Token eingetragen ist; ein Test prüft das zusätzlich bei jedem Lauf.
- .gitignore: config.local.json, weitere \*.local.json, .env, secrets/, Mess- und Testdaten (testdaten/, daten/, berichte/, \*.zip, \*.sql) sowie Python-Zwischendateien.
- Docker: Die lokale Datei liegt in einem Volume (Pfad über ENAMS\_CONFIG\_LOCAL einstellbar), damit sie Neustarts und Updates des Containers übersteht.
- Schlüsselnamen: englisch (z. B. `language_model.default`, `raster.threshold_db`); die Abschnitte der Analyse-Helfer heißen wie der Helfer (`tagesgang`, `raster` usw.). Eine lokale Datei mit den früheren deutschen Namen (z. B. `sprachmodell.auswahl`, `raster.schwelle_db`) gilt weiter: Das Programm übernimmt sie beim Laden unter dem neuen Namen und meldet, welche umbenannt werden sollten (Zuordnung `UMBENANNT` in `enams/konfig.py`).

**Abbildung 2 – Deployment.** Zwei Container teilen sich ein Konfigurations- und ein Datenvolume; die Gerätedatenbank wird nur lesend angesprochen, die lokale Konfiguration liegt außerhalb des Images.

Stand der Umsetzung (05.12.2026): Es gibt einen Container `enams` (`Dockerfile`, `docker-compose.yml`) für Helfer und Berichte über die Kommandozeile, getestet auf einem Linux-Rechner im Netz des Empfängers; vorgesehen ist zusätzlich eine Synology NAS (Container Manager, x86\_64 oder ARMv8). Eingehängt werden der Ordner der Tages-ZIPs (nur lesend), `daten/`, `berichte/` und ein Konfigurationsordner mit `config.local.json` (`ENAMS_CONFIG_LOCAL=/konfig/config.local.json`). Das Image enthält nur Code, Default-Konfiguration, Katalog und Vorlagen (Positivliste in `.dockerignore`). Die Gerätedatenbank im lokalen Netz erreicht der Container über das Standardnetz von Docker; der Abgleich (4a) schreibt die Tagesdateien in den Ordner der Tages-ZIPs, der deshalb beschreibbar eingehängt ist. Seit 16.12.2026 gibt es zusätzlich den Dienst `web` mit der Weboberfläche (7m). Noch offen: Zeitplan für die Wochenberichte und ein spaltenorientierter Cache (Parquet) statt der Tages-ZIPs.

```plantuml
@startuml deployment
title Abbildung 2 – Deployment mit Docker Compose
node "Docker-Host" {
  node "Container web" {
    component "Web-Oberfläche" as w
  }
  node "Container bericht" {
    component "Berichtsmodul\nZeitplan montags" as r
  }
  folder "Volume config" {
    file "config.local.json\nZugangsdaten, Rechte 0600" as loc
  }
  folder "Volume daten" {
    file "Cache (Parquet)\nBerichte (PDF + ZIP)" as cache
  }
  file "config.default.json\nim Image, ohne Zugangsdaten" as def
}
node "ENAMS-Gerät (lokales Netz)" {
  database "MariaDB ENAMSpublic\nPort 3306, nur lesend" as db
}
cloud "Internet" {
  database "Zentrale ENAMS-DB" as zdb
  component "Bright Sky / Open-Meteo" as wetter
  component "GFZ Potsdam (Kp-Index)" as kp
  component "Iowa Environmental Mesonet\n(Flughafen-Meldungen, Gewitter)" as iem
  component "Sprachmodell-API" as llm
}
w --> db
r --> db
w ..> zdb
r ..> zdb
r --> wetter
r --> kp
r --> iem
r --> llm
w --> loc
r --> loc
w --> def
r --> def
w --> cache
r --> cache
@enduml
```

## 3b. Schutz vor veröffentlichten Zugangsdaten (Git-Hooks)

Vor jedem Commit und jedem Push prüfen ein eigenes Skript und zusätzlich [gitleaks](https://github.com/gitleaks/gitleaks) (falls installiert), ob Passwörter, private Schlüssel oder private Dateien ins Repository gelangen würden, und brechen dann ab. Geprüft werden nur neu hinzugefügte Zeilen und Dateien. gitleaks bringt viele fertige Muster für Tokens weiterer Dienste mit; ohne gitleaks geben die Hooks nur einen Hinweis aus und prüfen mit dem eigenen Skript.

| Stufe | Wann | Prüft |
| --- | --- | --- |
| pre-commit (`.githooks/pre-commit`) | bei jedem `git commit` | die vorgemerkten Änderungen |
| pre-push (`.githooks/pre-push`) | bei jedem `git push` | jeden Commit, der noch nicht auf dem Server ist, einzeln – auch solche, die ohne Hook entstanden sind. Ist der Stand des Servers lokal unbekannt (nicht abgerufen oder anderes Hash-Verfahren, z. B. ein SHA-256-Repository auf GitHub), prüft er alles, was auf keinem bekannten Server-Zweig liegt; lassen sich die Commits gar nicht bestimmen, bricht der Push ab (seit 08.12.2026; vorher ging der Push dann ungeprüft durch) |
| GitHub Actions (`.github/workflows/geheimnisse.yml`) | bei jedem Push und Pull Request | alle versionierten Dateien und die neuen Commits, mit eigenem Skript und gitleaks (per apt installiert, dieselbe Version wie unter Ubuntu 24.04 lokal); greift auch, wenn lokal keine Hooks aktiv sind |

**Erkannt werden:**

- Dateien: `config.local.json` und andere `*.local.json`, `.env`, `secrets/`, Schlüssel- und Zertifikatsdateien (`.pem`, `.key`, `.p12`, `.pfx`, `.asc`, `id_rsa` usw.), Testdaten (`testdaten/`), Datenbank-Dumps (`.sql`).
- Inhalte: private Schlüssel (`-----BEGIN … PRIVATE KEY-----`), Zugangsschlüssel und Tokens (AWS, GitHub, Anthropic, `sk-…`, Slack), Datenbank-URLs mit Passwort, `ein Passwort direkt hinter -p im mysql-Aufruf`, Zuweisungen wie `"passwort": "…"` oder `api_key = '…'` mit nicht-leerem Wert. Leere Felder, Platzhalter wie `${…}` und `<…>` sind erlaubt.

**Bedienung:**

- Einmal nach dem Klonen: `make hooks` (setzt `git config core.hooksPath .githooks`). Git überträgt Hooks nicht automatisch, deshalb zusätzlich die Prüfung in GitHub Actions.
- Gesamtprüfung jederzeit: `make geheimnisse`.
- gitleaks installieren (optional, empfohlen): `sudo apt install gitleaks`.
- Fehlalarm: die Zeile mit dem Kommentar `geheimnis-pruefung: ignorieren` markieren, bei einem gitleaks-Treffer zusätzlich mit `gitleaks:allow`. `--no-verify` überspringt die Hooks nur bewusst im Einzelfall; GitHub Actions prüft trotzdem.
- Ist ein Geheimnis doch veröffentlicht worden: Passwort bzw. Schlüssel sofort ändern, denn die Git-Historie behält alte Stände.
- Das Skript `tools/geheimnis_pruefung.py` braucht nur Python und git; getestet mit 20 Fällen (Treffer, erlaubte Zeilen, Dateinamen) und in einem Test-Repository für Commit und Push.

**Versions-Prüfung im selben Hook:** Nach der Geheimnis-Prüfung vergleicht `tools/versions_pruefung.py` die Versionsnummern im Index mit dem letzten Commit (Regeln in 7i):

- Jede Nummer (Programm, Berichtsvorlage, Störbild-Verfahren, Grundlagen, jeder Analyse-Helfer) bleibt gleich oder steigt um genau eine Stufe: x+1.0.0, x.y+1.0 oder x.y.z+1. Die Frequenzliste zählt ganzzahlig. Springt oder sinkt eine Nummer, bricht der Commit ab.
- Neue Helfer beginnen mit 0.1.0.
- Einmalige, bewusste Rücksetzungen stehen fest im Skript (`RUECKSETZUNGEN`, genau ein Schritt alt → neu, siehe Versionsstand in 7i); sie gelten auch bei der Prüfung von Bereichen.
- Ändern sich Dateien der Berichtsvorlage (`enams/bericht/vorlage/`), des Störbild-Verfahrens (`enams/stoerbilder.py`, 7k) oder eines Helfers (seine Datei in `enams/helfer/`), muss dessen Version steigen. Ab Programmversion 0.54.0 gilt das auch für die Grundlagen (gemeinsame Module und Werte der Konfiguration, siehe 7i) und für `wissen/frequenzliste.yaml`. Bewusst ohne neue Version, z. B. bei reinen Kommentaränderungen: `ENAMS_VERSION_UNVERAENDERT=1 git commit …`. Die Programmversion steigt bei Releases und ist davon ausgenommen.
- Der pre-push-Hook prüft Versionen nicht, weil ältere Commits vor Einführung der Regel entstanden sind. Einzelne Bereiche lassen sich manuell prüfen, z. B. `python3 -I tools/versions_pruefung.py --range HEAD~3..HEAD`.

```sh
#!/bin/sh
# .githooks/pre-commit
# Verhindert Commits mit Passwörtern, Schlüsseln oder privaten Dateien (eigenes Skript und gitleaks, falls installiert)
# und prüft, dass jede Versionsnummer je Commit höchstens einmal steigt.
wurzel="$(git rev-parse --show-toplevel)"
python3 -I "$wurzel/tools/geheimnis_pruefung.py" --staged || exit 1
if command -v gitleaks >/dev/null 2>&1; then
  gitleaks protect --staged --redact --verbose --no-banner \
    || { echo "Commit abgebrochen: gitleaks meldet mögliche Geheimnisse." >&2; exit 1; }
else
  echo "Hinweis: gitleaks ist nicht installiert, nur tools/geheimnis_pruefung.py hat geprüft." >&2
fi
exec python3 -I "$wurzel/tools/versions_pruefung.py" --staged
```

```sh
#!/bin/sh
# .githooks/pre-push
# Prüft vor dem Push alle neuen Commits einzeln (zweite Sicherung, falls ein Commit ohne Hook entstand),
# zusätzlich mit gitleaks, falls installiert.
# Lassen sich die neuen Commits nicht bestimmen, bricht der Push ab, statt ungeprüft durchzugehen.
pruefung="$(git rev-parse --show-toplevel)/tools/geheimnis_pruefung.py"
ist_null() { case "$1" in *[!0]*) return 1 ;; *) return 0 ;; esac; }     # 40 (SHA-1) oder 64 (SHA-256) Nullen
abbruch() { echo "Push abgebrochen: $1" >&2; exit 1; }
mit_gitleaks=1
command -v gitleaks >/dev/null 2>&1 \
  || { mit_gitleaks=0; echo "Hinweis: gitleaks ist nicht installiert, nur tools/geheimnis_pruefung.py prüft." >&2; }
while read -r lokal_ref lokal_sha remote_ref remote_sha; do
  ist_null "$lokal_sha" && continue                                       # Zweig wird gelöscht
  if ! ist_null "$remote_sha" && git cat-file -e "$remote_sha^{commit}" 2>/dev/null; then
    bereich="$remote_sha..$lokal_sha"
    commits=$(git rev-list "$remote_sha..$lokal_sha") \
      || abbruch "neue Commits für $remote_ref nicht bestimmbar ($remote_sha..$lokal_sha)."
  else
    # Neuer Zweig oder Stand des Servers lokal unbekannt (nicht abgerufen, anderes Hash-Verfahren):
    # alles prüfen, was auf keinem bekannten Server-Zweig liegt.
    bereich="$lokal_sha --not --remotes"
    commits=$(git rev-list "$lokal_sha" --not --remotes) \
      || abbruch "neue Commits für $remote_ref nicht bestimmbar ($lokal_sha)."
  fi
  [ -n "$commits" ] || continue
  for c in $commits; do
    python3 -I "$pruefung" --range "$c^!" || abbruch "Geheimnis-Prüfung schlägt an (Commit $c)."
  done
  if [ "$mit_gitleaks" = 1 ]; then
    gitleaks detect --log-opts="$bereich" --redact --verbose --no-banner \
      || abbruch "gitleaks meldet mögliche Geheimnisse in den Commits für $remote_ref."
  fi
done
exit 0
```

## 4. Datenmodell

- **Station** – ENAMS-ID (z. B. 332), Gerätename (z. B. „Franken 2“), Seriennummer. Architektur für mehrere Stationen ausgelegt, Start mit einer Station.
- **Einsatz (Deployment)** – Station, Zeitraum von/bis (bis ausschließlich, leer = laufend), Standort, Land (ISO-Code), Koordinaten, Umfeld des Standorts: Einordnung (rural/residential/city), Solaranlage, Wallbox, Wärmepumpe, Batteriespeicher, Powerline-Adapter (je ja/nein/unbekannt; gelten für den ganzen Einsatz, bei einer Änderung beginnt in der App ein neuer Einsatz). Eine Station hat mehrere Einsätze. Quelle: Gerätebuch (siehe 4d).
- **Messung** – gehört zu einem Einsatz; Zeitstempel, Frequenz, Pegel RMS, Pegel Peak.
- **Aggregate** – voraggregierte Werte (z. B. Stundenmittel pro Band) als Zwischenspeicher, v. a. für Heatmaps.
- **Diagrammlinie (Serie)** – Attribute: Typ (Referenz/Zwischenwert), Zeitstempel, Abweichung je Methode, Vorauswahl sichtbar ja/nein.
- **Merkmal** – Ergebnis der Plausibilitätsprüfung: Nummer, Typ (z. B. Datenlücke, Gerätefehler, Referenzsender aus), Schweregrad (info/warnung/fehler), Beschreibung, Kennzahlen, ein oder mehrere Zeitbereiche (UTC), optional Frequenzbereich, Kategorie (Schlüssel aus dem Wissenskatalog, 7h); gehört zu Einsatz und Berichtszeitraum.
  - **Kategorie** – Eintrag im Wissenskatalog (7h): Schlagwort, KI-taugliche Beschreibung, Verfahren der Erkennung.
  - **Vorkommen** – ein gespeichertes Auftreten einer Kategorie mit Station, Zeitbereich, Bericht und Bewertung; Grundlage der Historie.
- **Eingriff** – Angabe der Person vor Ort, was sie wann geschaltet hat (7j): Beginn, Ende, Art, Gerät, Ort, Person, Notiz, Quelle; je Bericht mit Kleinbuchstabe a, b, …; Änderungen mit Historie.
- **Bericht** – Bericht-ID (UUID v7, siehe 7d), Version, Datum, Einsatz, Berichtszeitraum, Textblöcke mit Herkunft (formular/messung/ki), Anhänge (Bilder, Rohdaten-ZIP mit Prüfsumme), Änderungshistorie.

Vergleichsfähigkeit: Zwei Einsätze derselben Station (unterschiedliche Standorte/Zeiträume) können gegenübergestellt werden.

**Abbildung 3 – Datenmodell.** Eine Station hat mehrere Einsätze; Messungen, Berichte und Merkmale hängen am Einsatz, jeder Textblock eines Berichts trägt seine Herkunft.

```plantuml
@startuml datenmodell
title Abbildung 3 – Datenmodell
hide empty methods
hide circle

class Station {
  id : int (ENAMS-ID)
  name : str
  seriennummer : str
}
class Einsatz {
  von : datetime UTC
  bis : datetime UTC, leer = laufend
  standort : str
  land : str (ISO, Default DE)
  lat, lon : float, optional
  einordnung : rural / residential / city
  merkmale : Solaranlage, ...
}
class Messung {
  messzeit_utc : datetime (aus M_Times)
  art : RMS / Peak
  frequenzen_hz : float[]
  werte_dbuvm : float[]
  meta : Versionen, Umweltdaten
}
class Kalibrierung {
  kalibrierdatum_utc : datetime, optional
  CAL, AKF : float[] je Band
}
class Diagrammlinie {
  typ : Referenz / Zwischenwert
  abweichung : je Methode A, B, C
  vorauswahl_sichtbar : bool
}
class Merkmal {
  nr : int
  typ : str
  schwere : info / warnung / fehler
  zeitbereiche : (start, ende)[]
  kategorie : Schlüssel
}
class Kategorie {
  schluessel : str
  art : str
  beschreibung : Text für KI
  erkennung : Funktion, Status
  version : int
}
class Vorkommen {
  station : int
  zeitbereich : start, ende
  bewertung : offen / bestaetigt / verworfen
}
class Eingriff {
  beginn_utc, ende_utc : datetime
  art : aus / ein / umgesteckt / verlegt / sonstiges
  geraet, ort, person, notiz : str
  quelle : web / import / papier / nachtrag
  buchstabe : a, b, ... je Bericht
}
class Bericht {
  id : UUID v7
  version : int
  zeitraum : von, bis
  anhaenge : PDF, Rohdaten-ZIP, SHA-256
  aenderungshistorie
}
class Textblock {
  herkunft : formular / messung / ki / system
  inhalt : str
}

Station "1" -- "0..*" Einsatz
Station "1" -- "0..*" Kalibrierung
Einsatz "1" -- "0..*" Messung
Messung "1" -- "0..*" Diagrammlinie
Einsatz "1" -- "0..*" Bericht
Bericht "1" *-- "1..*" Textblock
Bericht "1" o-- "0..*" Merkmal
Kategorie "1" -- "0..*" Merkmal
Kategorie "1" -- "0..*" Vorkommen
Merkmal "1" -- "1..*" Vorkommen : je Zeitbereich
Einsatz "1" -- "0..*" Eingriff
Bericht "1" o-- "0..*" Eingriff
@enduml
```

## 4a. Datenquellen und Betriebsmodi

Zwei Betriebsmodi über austauschbare Adapter hinter derselben Repository-Schnittstelle; Analysekern, Web und Berichte merken keinen Unterschied.

- **Lokaler Modus:** direkter Zugriff auf die MariaDB im ENAMS-2.0-Empfänger im selben Netzwerk (Port 3306; Datenbank „ENAMSpublic“, Tabelle „aligneddata“; „exportdata“ aus der Anleitung ist eine Tabelle in dieser Datenbank, nicht die Datenbank selbst – Datenbank- und Tabellenname konfigurierbar, Schema siehe 4e). Es ist genau ein Gerät auswertbar. Da der Empfänger per DHCP wechselnde Adressen bekommt, ist die Geräteadresse in der Oberfläche einstellbar.
- **Zentraler Modus:** Zugriff auf die zentrale ENAMS-SQL-Datenbank im Internet mit den Daten aller Geräte. Zugang, Schema und Rechte sind noch offen.
- **Datei-Import (Startpunkt):** Datei-Import der Tages-ZIP-Archive (RSFS/PSFS-CSV bzw. .bin) aus /home/admin/data, z. B. für Geräte ohne Netzwerkzugriff.
- Zugangsdaten nie im Code und nie in der veröffentlichten Konfiguration, sondern in config.local.json oder Umgebungsvariablen (siehe 3a); Datenbankzugriff ausschließlich lesend. Der Gerätebenutzer „enams“ hat SELECT und DELETE auf alle Datenbanken sowie DELETE, DROP und CREATE VIEW auf ENAMSpublic.aligneddata – zu viel für eine Auswertesoftware. Einen eigenen Lesebenutzer gibt es auf dem Gerät nicht. Die Anwendung nutzt daher den Benutzer „enams“, öffnet jede Sitzung schreibgeschützt (SET SESSION TRANSACTION READ ONLY) und setzt ausschließlich SELECT-Abfragen ab.
- Lokaler Cache in der Anwendung, damit Auswertungen nicht bei jedem Aufruf die Gerätedatenbank oder die Internetverbindung belasten.
- **Umsetzung lokaler Modus (05.12.2026):** Der Abgleich (`python -m enams.abruf`, im Bericht `--from-database`, Modul `enams/quellen/tagesdateien.py`) holt fehlende Tage aus aligneddata und schreibt sie als Tages-ZIP im Format des Geräts (RSFS/PSFS-CSV) in den Ordner der Tagesdateien. Bericht, Helfer und Rohdaten-ZIP arbeiten unverändert damit, und die Dateien sind zugleich der lokale Cache. Gegenüber der CSV des Geräts enthalten sie den ganzen Tag einschließlich der letzten Stunde. Kennung im ZIP-Kommentar: Programmversion, Quelle, Abrufzeit, Zahl der Messungen. Tagesdateien des Geräts (ohne Kennung) werden nie überschrieben; eine selbst erzeugte Datei, die vor Tagesende + `database.trailing_min` (60 min) geholt wurde, ersetzt der nächste Abgleich. Die Station kommt aus der Datenbank (DEV\_ID), das Schema wird vor jedem Abgleich geprüft. Geprüft mit dem Dump vom 30.11.2026: gleiche Frequenzachse wie die CSV des Geräts, Werte auf 0,0003 dB gleich; etwa 51 MB und 20 s je Tag.
- **Ergänzung der Gerätedateien (Programmversion 0.9.0):** Der CSV-Export des Geräts endet um 22:50 UTC; die letzte Stunde fehlt in jeder Tagesdatei des Geräts und auch in der des Folgetags (geprüft an 23.–30.11.2026: 138 statt 144 Zeitspalten), in der Datenbank ist sie vorhanden. Ursache vermutlich der Versatz von M\_Start (4e). Der Abgleich ergänzt deshalb Tage mit Gerätedatei: Er bestimmt die fehlenden Messzeiten des Tagesrasters, holt nur den Zeitraum von der ersten bis zur letzten fehlenden Messzeit aus aligneddata (meist 23:00–24:00) und schreibt die dort vorhandenen Messungen in `<Station>_<Datum>_ergaenzung.zip` neben die Gerätedatei (gleiches Format, Kennung im ZIP-Kommentar mit `ergaenzt` = Name der Gerätedatei). Die Gerätedatei bleibt unverändert. Für die Ergänzung gelten die Regeln einer selbst erzeugten Datei (vollständig nach Tagesende + Nachlauf, `--refresh`). `lese_tageszip` und `zeiten_aus_tageszip` führen beide Dateien zusammen; bei gleicher Messzeit gilt die Gerätedatei, eine andere Frequenzachse ist ein Fehler. Der Bericht führt die Ergänzung als eigene Eingabedatei mit SHA-256 (Protokoll: `eingaben[].ergaenzung`), legt sie ins Rohdaten-ZIP und nennt in Abschnitt 7 die Zahl der ergänzten Messungen. Ohne Datenbank bleibt die Lücke und erscheint als Merkmal (SYSTEMATISCHE\_LUECKE).
- **Gerätedaten im Bericht (Programmversion 0.8.0):** Die Tages-ZIPs enthalten nur Spektren. Mit `--from-database` liest der Bericht je Einsatz zusätzlich das Kalibrierdatum (nur CAL\_DATE aus alignmentdata), die Gerätesoftware (R\_VERS, P\_VERS, zusammenhängende Abschnitte gleicher Versionen) und die Umweltdaten (Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp als Minimum, Median und Maximum) aus aligneddata, ohne Spektren und ohne LOC\_GEO (`enams/geraetedaten.py`, `datenbank.lese_geraetedaten`, `abruf.geraetedaten`). Abschnitt 5 zeigt Kalibrierstatus und Gerätesoftware, Abschnitt 6 die Umweltdaten mit dem Hinweis „nicht kalibriert“, das Protokoll den Abschnitt `geraetedaten`. Ohne `--from-database` oder ohne Verbindung nennt der Bericht an diesen Stellen den Grund („nicht abgerufen – …“); die Fehlermeldung der Verbindung steht nur in der Ausgabe, nicht im Bericht.
- **Gegenprobe mit der Datenbank (ab Programmversion 0.30.0):** Mit `--from-database` erhalten die Helfer zeitversatz und kalibrierung ihre Daten aus der Gerätedatenbank (`abruf.gegenprobe`): M\_Start und M\_Times je Messung und je Tag `findings.calibration_samples_per_day` (Default 4) über den Tag verteilte RMS-Spektren, umgerechnet in dBµV/m, zum Vergleich mit der Tagesdatei. Verglichen werden nur Tagesdateien, die das Gerät selbst geschrieben hat; vom Programm erzeugte stammen aus derselben Datenbank und stimmten immer überein. Ohne Datenbank oder bei fehlender Verbindung gelten diese Prüfungen als nicht prüfbar und stehen nicht unter „Geprüft, kein Befund“. Dasselbe gilt für wetterbezug ohne Wetterdaten.
- **Nicht prüfbar (ab Programmversion 0.30.0, seit 0.51.0 meldet es jeder Helfer selbst):** Reichen die Daten in keinem Band für eine Prüfung, gilt sie als nicht prüfbar, mit Grund, z. B. „zu kurzer Zeitraum: Tage 2, nötig 5“. Kein Merkmal heißt sonst „geprüft, kein Befund“. Bricht ein Helfer ab, löst er die Ausnahme `NichtPruefbar(grund)` aus (`enams/helfer/__init__.py`); der Grund gilt für alle seine Kategorien. Kann er nur einen Teil davon prüfen, trägt er die übrigen selbst in `Kontext.nicht_geprueft` ein. Reicht ein einziges Band, gilt die Prüfung als erledigt. Mindestens nötig sind mit den Vorgaben der Konfiguration:
  - tagesgang: 3 Tage mit genug Messwerten; für Sonne und Dämmerung zusätzlich je 6 Messungen am Tag und in der Nacht
  - streuung: 3 Tage oder 3 Nächte mit genug Messwerten zu denselben Uhrzeiten
  - wochengang: 2 Wochen mit Werktagen und Wochenende, 3 Werktage und die Hälfte der Stunden von 6 bis 18 Uhr
  - sprung: 48 h Messwerte; wetterbezug: 48 h mit Messwerten und Wetterdaten (Niederschlag: je 6 h mit und ohne Regen)
  - systematische Lücken: 5 Tage
  - aenderung: 6 Messungen ohne Lücke hintereinander
  - breitband: 12 Messungen über 1,5 MHz, für die Neigung ein Tag mit mindestens der Hälfte der Messungen; kanten: ein solcher Tag
  - raster und linien: 2 bzw. 3 Messungen; dauertraeger, dcf77, kalibrierung, zeitversatz und eingriffe: ihre Daten überhaupt

  Bis 0.50.0 prüfte ein eigenes Modul die Mindestdauer für fünf Helfer und systematische Lücken ein zweites Mal. breitband, kanten, dcf77 und andere lieferten bei zu wenigen Daten nur eine leere Liste und galten damit als „ohne Befund“.
- **Verworfenes (ab Programmversion 0.51.0):** Was aenderung und sprung nur deshalb verwerfen, weil sich das Rauschen neben dem Band nicht mitändert, steht mit Zeit, Band, Höhe und Grund im Protokoll des Berichts (`verworfen`: je Kategorie `anzahl` und `aenderungen`). Im Bericht und in der Eingabe des Sprachmodells erscheint es nicht.
- **Frequenzachse der Datenbank:** gleichmäßig von F\_Lower bis F\_Upper mit Bin\_Count Werten, wie in der CSV. BIN\_Width (305,176 Hz) und Peak\_Bin\_Width (9.765,62 Hz) sind nicht der Abstand der Bins (305,1727 bzw. 9.801,5 Hz); mit ihnen läge die Achse am oberen Ende um 1 RMS-Bin bzw. rund 113 kHz daneben (bis Programmversion 0.4.0 so im Adapter).

**Abbildung des Gerätedatensatzes auf das Datenmodell (laut Bedienungsanleitung):**

- DEV\_ID → Station; LOC\_ID und LOC\_GEO → Einsatz/Standort.
- M\_Start → Zeitstempel der Messung.
- PowerSpectrum\_RMS → kalibriertes Spektrum in dBm an 50 Ω je Bin (Feldstärke = Wert + 106,99 dB in dBµV/m, siehe 4e), 305 Hz Bin-Breite, ca. 101.703 Bins; Frequenzachse aus F\_Lower, F\_Upper, BIN\_Width, Bin\_Count.
- PowerSpectrum\_Peak → dto. mit ca. 9,7 kHz Bin-Breite, ca. 3.161 Bins; Frequenzachse aus den Peak\_\*-Feldern.
- F\_Switch, B\_Switch, Segment\_Duplicates → Übergang Low-/High-Band bei ca. 7,5 MHz; doppelt gemessene Segmente beim Einlesen bereinigen.
- Umweltdaten (Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp) → Plausibilitäts- und Zustandsprüfung, optional eigene Auswertung.
- Spektren liegen als Binärfelder vor → eigenes Decoder-Modul nach Vorlage der mitgelieferten .py/.h-Datenstruktur.

**Folgen für die Analyse:**

- Das Messraster wird nicht fest angenommen, sondern aus den Daten abgeleitet (2, 5 oder 10 Minuten).
- Umrechnung Datenbankwert in Feldstärke: + 106,99 dB ergibt dBµV/m je Bin (Kalibrierung bereits auf dem Gerät angewendet), und auf eine Empfängerbandbreite B über +10·log10(B).

## 4b. CSV-Tagesdateien (geprüft mit Beispieldaten)

Die Tages-ZIP-Dateien sind direkt verwertbar und werden die erste Datenquelle, solange das Datenbankschema nicht vorliegt. Geprüft mit 332\_2026-11-30.zip.

| Datei | Inhalt | Bin-Breite | Frequenzen | Bereich | Größe/Tag |
| --- | --- | --- | --- | --- | --- |
| RSFS332\_2026-11-30\_300.csv | RMS | 305,17 Hz | 101.704 | 66,2 kHz – 31,10 MHz | ca. 147 MB |
| PSFS332\_2026-11-30.csv | Peak | 9.801,5 Hz | 3.166 | 73,9 kHz – 31,10 MHz | ca. 4 MB |

- Format: Semikolon-getrennt, Dezimalkomma; Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC (HH:MM), Wert = Feldstärke in dBµV/m (kalibriert, bezogen auf die Bin-Breite).
- Frequenzraster gleichmäßig und lückenlos; der Low/High-Übergang ist bereits bereinigt.
- Der Beispieltag enthält nur 00:00–22:50 (138 Messungen), die letzte Stunde fehlt. Der Import muss unvollständige Tage erkennen und kennzeichnen.
- Beim Import in ein spaltenorientiertes Format (z. B. Parquet) überführen; eine Woche RMS sind sonst rund 1 GB CSV.

**Rural-Referenz geprüft:** Mit den Formeln aus ITU-R P.372 stimmen die berechneten Werte auf ca. ±1–2 dB mit den enams.de-Diagrammen überein (z. B. 21,2 MHz ca. 5 dB, 80 m nachts ca. 11 dB über Rural).

```latex
F_{a,rural} = 67{,}2 - 27{,}7 \cdot \log_{10}(f/\mathrm{MHz})\\
E_{rural} = F_{a,rural} + 20 \cdot \log_{10}(f/\mathrm{MHz}) + 10 \cdot \log_{10}(b/\mathrm{Hz}) - 95{,}5\ \mathrm{dB\mu V/m}
```

## 4c. Erkenntnisse aus der Testwoche (KW 48/2026, Station 332)

Der Wochenvergleich 80 m ließ sich mit den CSV-Dateien vom 23.–29.11.2026 umsetzen. Daraus folgen Anforderungen an Import und Analyse.

| Befund | Folge für die Architektur |
| --- | --- |
| Jeden Tag fehlt 23:00–23:50 UTC; die Tagesdatei entsteht um 23:51 Ortszeit (22:51 UTC) | Geklärt: Die Datenbank hat alle 144 Messungen (30.11.2026), nur der CSV-Export ist abgeschnitten → Datenbank ist die bevorzugte Quelle; Import prüft Vollständigkeit |
| Ausfälle Mi 25.11. 07:50–14:50 und Fr 27.11. 07:40–12:30 UTC | Lücken als „keine Daten“ darstellen (Wochenvergleich bestätigt) |
| Fr 27.11. 07:00–07:30: Pegel über das ganze Spektrum ca. 17 dB zu niedrig, kurz vor dem Ausfall | Plausibilitätsprüfung (sprunghafter Breitbandabfall, Antennenspannung) markiert solche Messungen als ungültig |
| Dauerlinie bei 3,573 MHz (FT8) und dichte Signale 3,50–3,58 MHz am Wochenende 28./29.11. (CQ WW DX CW Contest) | Nutzsignale sind keine Störer: Rauschboden-Methode und konfigurierbare Masken für bekannte Nutzfrequenzen; Contest-Kalender als Annotation |
| Mo 17:50–21:30 und Di 18:20–21:10 UTC Breitbandanhebung mit scharfen Kanten; So 15:00–16:30 UTC starker Block | Typische geschaltete Störer – genau das Muster, das der Wochenvergleich sichtbar machen soll |

## 4d. Gerätebuch als Stammdatenquelle

Das Gerätebuch liefert die Stammdaten zu Station und Einsätzen, die in den Messdaten fehlen. Seit Programmversion 0.15.0 kommt es aus der App „Eingriffsprotokoll und Gerätebuch“, die die frühere Tabelle `ENAMS_Gerätebuch.ods` ersetzt; den Aufbau der Exporte legt deren Schnittstellenspezifikation fest (Anhang G zum Architekturdokument der App, JSON-Schemata in `enams/quellen/schemas/`). Das Modul `enams/quellen/geraetebuch.py` liest zwei Formate:

- `enams-logbook/1`, den Export für die Auswertung („Mehr → Exporte für die Auswertung“), am besten ohne Zeitraum: Ein Export mit Zeitraum enthält nur Einsätze, die ihn berühren; deckt er den Bericht nicht ab, warnt der Aufruf.
- `enams-full/1`, den Gesamtexport für Sicherung und Gerätetausch. Stornierte Einsätze fallen weg.

Jede Datei wird gegen das JSON-Schema ihres Formats geprüft. Unbekannte Formatkennungen, Verstöße gegen das Schema, doppelte Kennungen und überlappende Einsätze brechen mit Meldung ab. Felder, die das Programm nicht kennt, werden ignoriert, auch künftige Angaben zum Umfeld am Einsatz (G.12). Exporte der alten Fassung (App bis 0.2.1, `schema_version` 1, Umfeld als Feldkatalog `site_fields` mit Werten und Gültigkeitszeiträumen) erfüllen das Schema nicht und werden mit der Bitte abgewiesen, neu zu exportieren. Fehlt die Station, weil in der App noch keine Geräteangaben erfasst sind, wird das geduldet; eine andere Station als die der Messdaten bricht ab. Ohne `--equipment-log` gilt der Export mit dem spätesten Exportzeitpunkt (`created_utc`) im Ordner der Tagesdateien (`enams-logbook_*.json`, `enams-full_*.json`).

| Export der App | Datenmodell | Beispiel |
| --- | --- | --- |
| `device.enams_id` (bzw. `station`) | Station.id | 332 |
| `device.device_name` | Station.name | Franken 2 |
| `device.serial_number` | Station.seriennummer | 35 |
| `start_utc` / `end_utc` | Einsatz.von / Einsatz.bis, UTC; Ende ausschließlich, `null` = laufend. Ein reines Datum steht als `…T23:59:59Z` im Export und bleibt unverändert; der Tag zählt bei der Aufteilung als ganz abgedeckt | 16.11.2026 / offen |
| `location_name` | Einsatz.standort | Baunatal |
| `latitude_deg` / `longitude_deg` | Einsatz.lat / Einsatz.lon (Dezimalgrad, in der App schon auf 0,1° gerundet, beim Einlesen nochmals gerundet) | 51,3 / 9,4 |
| `country` | Einsatz.land (ISO 3166-1 Alpha-2) | DE |
| `classification`, `solar_plant`, `wallbox`, `heat_pump`, `battery_storage`, `powerline` | Einsatz.umfeld: Umfeld des Standorts, gültig für den ganzen Einsatz; Anzeige `rural`/`residential`/`city` → ländlich/Wohngebiet/Stadt, `yes`/`no` → ja/nein, `null` → unbekannt | `wallbox` = `yes` |

- **Umfeld im Bericht (Template-Version 0.15.0, Programmversion 0.15.1):** Abschnitt 2 nennt die sechs Angaben des Einsatzes: Einordnung, Solaranlage, Wallbox, Wärmepumpe, Batteriespeicher und Powerline-Adapter. Sie gelten für den ganzen Einsatz; ändert sich das Umfeld, legt die App einen neuen Einsatz an, und es entsteht ein eigener Bericht. Für den Vergleich mit der gemessenen Kategorie (Abschnitt 4) gilt die Einordnung des Einsatzes. Die KI-Eingabe erhält das Umfeld als `umfeld_laut_geraetebuch`. Eine verantwortliche Person gibt es seit Template-Version 0.15.0 nicht mehr, weder im Gerätebuch noch im Formular oder auf der Titelseite.
- Das Protokoll des Berichts nennt Datei, Format, App-Version und Exportzeitpunkt des Gerätebuchs sowie die Angaben zum Umfeld (`umfeld`: Schlüssel → Wert), ohne Koordinaten.

- Messungen werden über Zeitstempel und ENAMS-ID automatisch dem passenden Einsatz zugeordnet; Messungen außerhalb aller Einsätze werden gemeldet.
- **Bericht je Einsatz (Programmversion 0.6.0):** Umfasst der angefragte Zeitraum mehrere Einsätze, entsteht je Einsatz ein eigener Bericht (eigene Bericht-ID) mit Standort, Koordinaten, Einordnung und Umgebungsmerkmalen dieses Einsatzes, auch für den Wetterabruf. Ein Tag (UTC) gehört zu jedem Einsatz, der einen Teil von ihm abdeckt: Am Tag eines Wechsels (z. B. Ende und Beginn am 30.11. um 06:00 UTC) steht er in beiden Berichten, seit Programmversion 0.38.0 jeweils nur mit den Messungen des eigenen Einsatzes (nächster Punkt); die Ausgabe nennt solche Tage mit den Uhrzeiten, ebenso Tage, die ein Einsatz nur teilweise abdeckt. Tage ohne Einsatz werden nicht ausgewertet, die Ausgabe nennt sie; liegt kein Tag in einem Einsatz, bricht der Aufruf mit Fehlermeldung ab. Mit `--from-database` werden nur Tage mit Einsatz geholt. Eine neue Version (`--report-id`) gilt für genau einen Bericht; umfasst ihr Zeitraum mehrere Einsätze, bricht der Aufruf ab, sofern `--deployment` nicht einen davon auswählt (den Zeitraum dann mit `--from`/`--to` angeben, sonst gilt der ganze Einsatz). Ohne Gerätebuch entsteht wie bisher ein Bericht mit Ersatzstandort und dem Merkmal STANDORT\_UNBEKANNT.
- **Nur Messungen des eigenen Einsatzes (Programmversion 0.38.0):** Beginnt oder endet der Einsatz innerhalb des Zeitraums, lässt das Einlesen (`bericht.daten.lade`) alle Messungen davor bzw. danach weg, bevor irgendetwas berechnet wird. Helfer, Kennzahlen, Störbilder und Diagramme sehen sie nicht und brauchen keine eigene Regel für den Tag eines Umzugs. Anlass war der Umzug der Station 332 am 12.12.2026: Der Bericht vom neuen Standort meldete die 13 Stunden am alten Standort als breitbandiges Ereignis (rund 12 dB) mit der höchsten Priorität.
  - Nur drei Stellen kennen die Grenzen (`Berichtsdaten.von_utc` und `bis_utc`; gesetzt nur, wo der Einsatz den Zeitraum wirklich begrenzt, sonst gelten ganze Tage): Erwartete Messungen zählen nur innerhalb (Helfer luecken, Datenabdeckung, unvollständige Tage; `modell.sollzeiten`). Der Helfer raster liest die Tagesdateien selbst und überspringt die weggelassenen Zeitpunkte wie Zeiten mit eigenem Funkbetrieb (`Kontext.gesperrt`). Zeitbereiche der Merkmale enden an den Grenzen, auch wenn ein Helfer ganze Tage oder feste Uhrzeiten meldet (`bericht.kennzahlen.ermittle_merkmale`).
  - Ebenso begrenzt sind die Eingriffe mit den Sperrzeiten für eigenen Funkbetrieb und die Angaben aus der Gerätedatenbank (`enams.abruf.geraetedaten` und `gegenprobe`).
  - Ganze Tage bleiben die Eingabedateien und das Rohdaten-ZIP (Tagesdateien unverändert) sowie Wetter und Kp-Index. Die Helfer auf der Kommandozeile halten die Grenzen seit Programmversion 0.52.0 ebenfalls ein (7i).
  - Der Bericht nennt den Zeitraum auf die Minute mit dem Zusatz „ab Beginn des Einsatzes“ oder „bis Ende des Einsatzes“ und in Abschnitt 7 die Zahl der weggelassenen Messungen. Das Protokoll enthält beides (`zeitraum_utc`, `messungen_ausserhalb_einsatz`), `zeitraum` nennt weiter die Tage. Die Ausgabe nennt zusätzlich, wie viele der Messungen in keinem Einsatz liegen.
  - Am Tag eines Wechsels braucht das Gerätebuch Uhrzeiten. Zwei reine Datumsangaben (Ende und Beginn am selben Tag) gelten als überlappende Einsätze, und das Einlesen bricht mit Meldung ab.
- **Zeitraum aus Gerätebuch oder Kalender (Programmversion 0.10.0):** `--deployment` wählt einen Einsatz nach Nummer (nach Beginn sortiert, `--deployments` listet sie), Standort (Groß-/Kleinschreibung egal, ein eindeutiger Teil des Namens genügt) oder `latest` (spätester Beginn). Ohne Zeitraum gilt der ganze Einsatz, ein laufender bis heute (UTC); mit `--from`/`--to` oder `--weeks` nur dessen Tage darin. Es entsteht genau ein Bericht, auch wenn der erste oder letzte Tag mit einem anderen Einsatz geteilt ist. `--weeks` ersetzt `--from`/`--to`: ohne Zahl die laufende Kalenderwoche, mit N die letzten N Wochen, jeweils von Montag bis heute; die Aufteilung nach Einsätzen gilt wie oben.
- Koordinaten des Einsatzes bestimmen den Standort für Sonnenstand und Wetter. Der Import rundet sie sofort auf eine Nachkommastelle (0,1° ≈ 11 km Nord-Süd, ≈ 7 km Ost-West). Damit reicht die Genauigkeit für Sonnenauf- und -untergang (Fehler unter 1 Minute) und für die Wahl der Wetterstation, der genaue Standort gelangt aber weder in Bericht, Protokoll noch Rohdaten-ZIP. Die App speichert ohnehin nur 0,1°.
- Die Einordnung bestimmt die erwartete Referenzlinie im Bericht (rural 0 dB, residential +5,3 dB, city +9,6 dB über Rural).
- Später optional: Pflege der Einsätze direkt in der Web-Oberfläche statt per Datei.

## 4e. Datenbankschema ENAMSpublic (lokales Gerät)

Die Gerätedatenbank enthält drei Tabellen; die Auswertung liest Messungen aus aligneddata und Kalibrierdaten aus alignmentdata. Schema ausgelesen am 04.12.2026 von Station 332 (MariaDB 10.11.14).

| Tabelle | Inhalt | Verwendung |
| --- | --- | --- |
| aligneddata | Eine Zeile je Messung, Low- und High-Band bereits zusammengeführt; eindeutig über DEV\_ID + M\_Start | Hauptquelle Messdaten, Umweltdaten, Einstellungen |
| alignmentdata | Kalibrierdatensatz je Gerät: CAL\_DATE, Korrekturkurven AKF\_1/2 und CAL\_1/2 für Low- und High-Band (RMS), AKF9/CAL9 für das 9-kHz-Raster; derzeit 1 Datensatz | Kalibrierdatum für den Bericht (mit `--from-database`); Umrechnung dBm/Hz in dBµV/m |
| exportdata | Rohform vor dem Zusammenführen (getrennte Spektren M\_PS\_1/2, Korrekturen K\_Rx, K\_Tx, K\_Bn, K\_F); aligneddata.M\_ID verweist darauf | Nur zur Rückverfolgung |

**Zuordnung aligneddata zu Datenmodell und Bericht:**

- Station und Einsatz: DEV\_ID, LOC\_ID, LOC\_GEO; Zeit: M\_Start, M\_Duration, M\_Times.
- Spektren: PowerSpectrum\_RMS (Bin\_Count, BIN\_Width, F\_Lower, F\_Upper) und PowerSpectrum\_Peak (Peak\_Bin\_Count, Peak\_Bin\_Width, Peak\_F\_Lower, Peak\_F\_Upper); Übergang Low/High: F\_Switch, B\_Switch, Segment\_Duplicates.
- Software und Einstellungen für Bericht Abschnitt 5: R\_VERS, P\_VERS, DAT\_TYP, FFT\_Window, Noise\_Bandwidth, Eval\_Type, Sample\_Rate, STFFT\_Length, Overlap, Samples\_Per\_FFT sowie die Peak\_\*-Parameter.
- Umweltdaten für Bericht Abschnitt 6 (nicht kalibriert): Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp; Gerätezustand: Free\_MB\_SHM, Free\_Memory.
- Integrität: CRC je Datensatz – Prüfung als zusätzliche Plausibilitätsregel (Merkmal bei Abweichung).
- Nicht in der Datenbank: Gerätetyp und Seriennummer → Gerätebuch bzw. Formular.

**Hinweise für den Zugriff:**

- **Zeitstempel:** M\_Start liegt in UTC-Sicht 1 Stunde vor der tatsächlichen Messzeit (geprüft 30.11.2026: M\_Start 00:00 ↔ Unix-Zeit in M\_Times 01:00:04 UTC ↔ INSERTION 01:01 UTC ↔ CSV-Spalte 01:00). Ursache vermutlich: UTC-Zeit wird in einer Sitzung mit deutscher Ortszeit geschrieben. Die tatsächliche Messzeit wird daher aus M\_Times (Unix-Zeit, eindeutig UTC) abgeleitet; M\_Start dient nur als Schlüssel. Plausibilitätsregel: Versatz zwischen M\_Start und M\_Times je Datensatz prüfen, Sprünge (z. B. Sommerzeitumstellung) als Merkmal melden.
- Import inkrementell über den eindeutigen Schlüssel (DEV\_ID, M\_Start).
- Ein RMS-Spektrum hat ca. 101.700 Werte, also rund 400 kB je Zeile bei 4 Byte pro Wert, etwa 58 MB pro Tag.
- CAL\_DATE hat den Standardwert 2019-10-01 10:00:00; steht genau dieser Wert drin, meldet der Bericht „Kalibrierdatum unbekannt“ statt eines Datums.
- Binärfelder: 32-Bit-Float, Little Endian – bestätigt an alignmentdata (Anzahl Werte = BIN\_ANZ); auch für die Spektren in aligneddata bestätigt (101.704 RMS- und 3.166 Peak-Werte je Messung).

  **Kalibrierdatensatz Station 332 (alignmentdata, ausgelesen 04.12.2026):**

  | Feld | Wert |
  | --- | --- |
  | CAL\_DATE | 2026-07-06 11:40 UTC |
  | Bandaufteilung F\_12 | 7,5 MHz (Low-Band bis Bin 24.413, High-Band ab Bin 6.825) |
  | Low-Band | 49,7 kHz – 9,698 MHz, 31.616 Bins à 305,176 Hz |
  | High-Band | 5,417 – 31,700 MHz, 86.124 Bins à 305,176 Hz |
  | 9-kHz-Raster | 9.765,62 Hz; 988 bzw. 2.692 Werte |
  | CAL (dB) | Low-Band ca. 25,8–28 dB, High-Band ca. 16,7–18 dB im genutzten Bereich |
  | AKF (dB) | Low-Band +0,16 bis −0,07 dB, High-Band −0,07 bis −2,5 dB |

  **Kalibrierung geprüft (30.11.2026, 132 Messungen, RMS und Peak):** Die Spektren in aligneddata sind bereits kalibriert. Feldstärke in dBµV/m = Datenbankwert + 106,99 dB (= 90 + 10·log10(50 Ω), Umrechnung dBm an 50 Ω in dBµV); Abweichung zur CSV höchstens 0,01 dB. CAL und AKF sind damit auf dem Gerät schon angewendet und dienen im Bericht nur der Nachweisführung (Kalibrierdatum, Korrekturkurven).

  **Weitere Befunde aus dem Datensatz:** R\_VERS 2023-08-06, P\_VERS 2025-01-08 (Software-Versionen für Bericht Abschnitt 5); LOC\_ID 99 und LOC\_GEO leer – Standortdaten werden auf dem Gerät nicht gepflegt, Quelle bleibt das Gerätebuch; CRC immer 0 – Integritätsprüfung darüber nicht möglich; Temp\_Outside ca. 17 °C nachts Ende November bei CPU\_Temp 43 °C – der Sensor misst vermutlich im Gehäuse, Hinweis im Bericht Abschnitt 6.

## 5. Bandkonfiguration

Bandgrenzen und FT8-Bereiche (160 m 1,840, 80 m 3,573, 60 m 5,357, 40 m 7,074, 30 m 10,136, 20 m 14,074, 17 m 18,100, 15 m 21,074, 12 m 24,915, 10 m 28,074 MHz, jeweils bis +3 kHz) in einer Konfigurationsdatei. Im Messbereich: 2200 m, 630 m, 160 m, 80 m, 60 m, 40 m, 30 m, 20 m, 17 m, 15 m, 12 m, 10 m.

## 6. Band-Diagramm (Frequenz-Liniendiagramm)

- Pro Band ein eigenes Diagramm: X-Achse Frequenz, Y-Achse Pegel.
- Rural-Referenzkurve als zusätzliche Linie.
- Jede Linie entspricht einem Messzeitpunkt (keine Mittelwerte – Mittelwerte sind für Heatmaps vorgesehen).
- **Referenzlinien:** Messung zur vollen Stunde, durchgezogen, standardmäßig sichtbar.
- **Zwischenwerte:** Messungen zwischen den vollen Stunden (je nach Raster alle 2, 5 oder 10 Minuten), gestrichelt; werden automatisch eingeblendet, wenn die Abweichung zur Stunden-Referenz den Schwellwert überschreitet (Standard 5 dB, konfigurierbar), sonst ausgeblendet aber abrufbar.
- Einstellbare Zeitauflösung: Standard stündlich; frei wählbares Zeitfenster in voller Messauflösung (z. B. zur Eingrenzung kurzzeitiger Störer).
- Farbgebung nach Tageszeit (Nacht kühl, Tag warm).
- Im Web: Linien einzeln ein-/ausblendbar, Vorauswahl aus der Analyse.

## 7. Abweichungsanalyse (austauschbare Module)

Gemeinsame Schnittstelle, mehrere Implementierungen:

- **Methode A – Maximum:** größte Differenz an einer Einzelfrequenz im Band (erkennt schmalbandige Störer).
- **Methode B – Mittelwert:** mittlere Differenz über das gesamte Band.
- Beide Werte werden je Linie gespeichert; im Web umschaltbar, welche Methode die Vorauswahl steuert.
- Methode C – Rauschboden: niedriges Perzentil (z. B. 10 %) über die Bins eines Frequenzfensters; blendet Nutzsignale wie FT8 oder Contestbetrieb aus, die Methode A sonst als Störer meldet (Befund Testwoche, siehe 4c). Weitere Methoden über dieselbe Schnittstelle ergänzbar.

## 7a. Wasserfall-Heatmap

Hauptheatmap als Wasserfall: X-Achse Zeit, Y-Achse Frequenz, Farbe = Pegel; ein Diagramm pro Bild (z. B. ein Tag oder ein ganzer Einsatz). Darstellung angelehnt an die bestehenden Diagramme auf enams.de.

- Standard: gesamter Messbereich 66 kHz bis 31 MHz.
- Basis: voraggregierte bzw. gemittelte Werte. Farbe umschaltbar zwischen absolutem Pegel (dBµV/m) und Rauschzahl Fa in dB über Rural, jeweils mit fester Farbskala (Referenz: −5 bis 40 dB über Rural), damit Tage und Einsätze vergleichbar bleiben.
- Bandgrenzen aus derselben Konfigurationsdatei wie die Banddiagramme.
- Optional später: Tagesmuster-Heatmap pro Band (X Datum, Y Uhrzeit, Farbe = Abstand zur Rural-Kurve).
- Zeitachse: bei Tagesdarstellung jede volle Stunde beschriftet, Hilfsstriche im Messraster (wie 7b).
- Farbpalette: wie enams.de (Turbo, blau = niedrig, rot = hoch), Skala fest −5 bis 40 dB über Rural; gilt auch für den Wochenvergleich (7b). Fehlende Daten hellgrau schraffiert.
- **Umsetzung im Bericht (Anhang C):** ein Wasserfall je Tag über 66 kHz bis 31 MHz; rechts die Bänder des Berichts, gestrichelt Sonnenauf- und -untergang. Das Berichtsmodul liest jede Tagesdatei einmal vollständig (0,8 s je Tag, schneller als die Auswahl einzelner Zeilen beim Lesen) und verdichtet für die Übersicht je 30 kHz (`report.overview_block_khz`) auf den Median der Bins. Das zeigt den Rauschboden wie die Diagramme auf enams.de; einzelne schmale Träger fallen dabei heraus, sie stehen in den Banddiagrammen. Speicherbedarf rund 0,4 MB je Tag statt 112 MB.
- **Bänder je Tag (Anhang C, Template-Version 0.12.0):** unter jedem Tages-Wasserfall ein zweites Diagramm desselben Tages mit den Bändern des Berichts in voller Auflösung (Template-Versionen 0.20.0 bis 0.23.0 rechts je Band die an diesem Tag aktiven Störbilder mit Frequenzbezug wie im Wochenvergleich, 7b; ab Template-Version 0.24.0 ohne sie, damit der Tagesverlauf die volle Breite behält): gemeinsame Zeitachse 0–24 UTC, je Band ein Teildiagramm mit eigener Frequenzachse, übereinander mit dem höchsten Band oben (wie die Frequenzachse des Tages-Wasserfalls), gleiche Farbskala −5 bis 40 dB über Rural; gestrichelt Sonnenauf- und -untergang, Kleinbuchstaben = Eingriffe (6.2). So lassen sich Schaltzeitpunkte über alle Bänder hinweg vergleichen, etwa ein Störer, der gleichzeitig auf 160 m, 80 m und 40 m einsetzt (`diagramme.tages_baender`).

## 7b. Wochenvergleich pro Band

Pro Amateurfunkband und Kalenderwoche ein Diagramm mit maximal 7 Subplots, um wiederkehrende Störer nach Wochentag zu erkennen.

- Jeder Subplot = ein Tages-Wasserfall: X-Achse Uhrzeit 0–24 Uhr, Y-Achse Frequenz innerhalb des Bandes, Farbe = Pegel.
- Feste Reihenfolge Montag bis Sonntag untereinander, beschriftet mit Wochentag und Datum.
- Gemeinsame Achsen und gemeinsame Farbskala über alle Subplots.
- Tage ohne Daten im Einsatz bleiben als leeres Feld erhalten („keine Daten“), damit Wochen und Einsätze deckungsgleich vergleichbar sind.
- Berichtszeitraum über mehrere Wochen = ein Diagramm je Woche und Band.
- Zeitachse: jede volle Stunde beschriftet (00–24 UTC), Hilfsstriche im Messraster (z. B. 10 Minuten); Beschriftung unter jedem Subplot, nicht nur unter dem letzten.
- Sonnenauf- und -untergang je Tag als gestrichelte senkrechte Referenzlinien, beschriftet mit Uhrzeit in UTC (↑ 06:52 / ↓ 15:26). Standort für die Berechnung konfigurierbar (`sun_location`: Name, Breite, Länge); Default Baunatal (51,26° N, 9,42° E). Im Bericht werden die Koordinaten des Einsatzes verwendet; fehlen sie, gilt Baunatal mit deutlicher Kennzeichnung (siehe 7d, Standort-Default).
- Störbilder mit Frequenzbezug (ab Programmversion 0.21.0, Template-Version 0.20.0): rechts neben jedem Subplot als zweite Frequenzachse die Störbilder (7k), von denen an diesem Tag ein Merkmal im Band aktiv ist; je Störbild eine feste Spalte für die ganze Abbildung (Reihenfolge A, B, …), in der Farbe des Störbilds und mit seinem Großbuchstaben (bei fehler mit rotem Rand). Kurze Striche markieren einzelne Linien: beobachtete Kammlinien (Kennzahl `linien_mhz`, raster ab 0.5.0), Dauerträger (`frequenz_khz`) und Kanten (`kanten`). Merkmale ohne einzelne Linien (z. B. Breitbandstörer) erscheinen als Klammer über ihrem Frequenzbereich im Band, ebenso gemeinsam schaltende LF-Linien in den Bändern, in denen der Helfer linien sie nachweist (`bereiche`). Merkmale ohne Frequenzbezug erscheinen dort nicht. Dasselbe galt bis Template-Version 0.23.0 für die Bänder je Tag in Anhang C (7a); dort entfällt die Spalte seit 0.24.0. Kämme ohne messbare Erhöhung teilen sich seit Programmversion 0.48.0 die letzte Spalte mit dem Kennzeichen Σ (7k). Umsetzung: `diagramme.frequenz_marken`, `frequenzlinien`.

**Abbildung 4 – Wochenvergleich 80 m, KW 48/2026, Station 332** (Diagramm des Berichts aus den Testdaten, Datei `wochenvergleich_80m_kw48.png`, Skript `docs/skripte/week80.py`). Sichtbar: Störbild I (geschalteter Breitbandstörer, Priorität 99) an fast jedem Abend, z. B. Mo 17:50–21:30 und Di 18:20–21:10 UTC, Störbild K (Kammspektrum) mehrmals kurz; Ausfälle Mi und Fr (Merkmale 11 und 20, grau), Gerätefehler Fr 07:10–07:40 (Merkmal 19, rot); FT8-Linie bei 3,573 MHz, Contestbetrieb am Wochenende im unteren Bandteil, Sonnenauf- und -untergang gestrichelt.

![Abbildung 4 – Wochenvergleich 80 m, KW 48/2026 (wochenvergleich_80m_kw48.png)](bilder/wochenvergleich_80m_kw48.png)

## 7c. Spektrumsdiagramm (dB über Rural)

Ein Messzeitpunkt über den gesamten Messbereich, dargestellt als Abstand zur Rural-Kurve statt als absoluter Pegel.

- X-Achse: Frequenz, je Amateurfunkband ein eigenes Diagramm (Bandgrenzen aus der Konfigurationsdatei), damit feine Strukturen wie Störer im 100-kHz-Raster sichtbar werden; optional zusätzlich eine Übersicht 66 kHz bis 31 MHz; Y-Achse: dB über Rural; die Rural-Kurve ist die Nulllinie.
- Drei Linien, je eine Empfängerbandbreite: Messwerte werden zuerst auf die jeweilige Bandbreite umgerechnet und dann mit der Rural-Kurve bei gleicher Bandbreite verglichen.
- Die drei Bandbreiten sind konfigurierbar (festgelegt: 1,52 / 2,75 / 9,15 kHz). Referenz enams.de: 1,52 kHz und 2,75 kHz (5 bzw. 9 RMS-Bins à 305 Hz) sowie 9,15 kHz (30 RMS-Bins), dort jedoch als absolute Feldstärke in dBµV/m. Diagrammtitel enthält die Umweltdaten des Messzeitpunkts (Antennenspannung, CPU-Temperatur, Außentemperatur, Feuchte, Luftdruck).
- Berechnung je Bandbreite als gleitende Leistungssumme über 5 / 9 / 30 RMS-Bins (zentriertes Fenster), verglichen mit der Rural-Kurve derselben Bandbreite. Breitbandiges Rauschen liegt dadurch in allen drei Bandbreiten gleich hoch; schmale Träger erscheinen in der breiten Bandbreite niedriger und verbreitert.
- Feste Zeitpunkte: für jeden Tag 00, 06, 12 und 18 UTC (Liste konfigurierbar), je Band und Tag ein 2×2-Diagramm mit den drei Bandbreiten; zusätzlich auffällige Zeitpunkte. Feste y-Achse −5 bis 40 dB über Rural, Hilfslinien Rural, Residential, City. Fehlt eine Messung, steht „keine Daten“ im Feld; betroffene Merkmale stehen im Titel.
- **Wochen-Spektrendiagramm** (analog zum Wochenvergleich 7b): je Band und Kalenderwoche ein Diagramm mit 7 Zeilen Montag bis Sonntag; jede Zeile zeigt die Spektren um 00, 06, 12 und 18 UTC als vier Linien in einer Bandbreite (konfigurierbar, Default 2,75 kHz). Farben nach Tageszeit (00z dunkelblau, 06z hellblau, 12z orange, 18z violett), gemeinsame Achsen, Tage ohne Daten bleiben als leeres Feld, fehlende Zeitpunkte im Zeilentitel. Merkmale, die zu einem der gezeigten Zeitpunkte aktiv sind, erscheinen als nummerierte Marker über ihrem Frequenzbereich im Band (ohne Frequenzbezug über das ganze Band). Die Klammer trägt die Farbe des Zeitpunkts, wenn das Merkmal nur zu einem der gezeigten Zeitpunkte aktiv ist. Merkmale mit Kennzahl `bereiche` (z. B. geschalteter Breitbandstörer) erscheinen nur in den Bändern, die sie tatsächlich betreffen; das gilt auch für den Wochenvergleich (7b).
- FT8-Bereich in allen Spektrumsdiagrammen: an der x-Achse als farbiger Balken mit eigener Beschriftung „FT8“ und Frequenzbereich (z. B. 3,573–3,576 MHz), im Diagramm hell hinterlegt. Damit ist die Dauerlinie bei FT8 sofort als Nutzsignal erkennbar. Bereiche je Band in der Konfiguration (`ft8_khz`, Dial-Frequenz bis +3 kHz).
- Peak-Werte in allen Spektrumsdiagrammen als eigene Linie: gleiche Farbe wie die zugehörige RMS-Linie, aber gestrichelt; Stufenlinie im Peak-Raster (ca. 9,8 kHz), umgerechnet in dB über der Rural-Kurve derselben Bandbreite. Im Tagesspektrum (2×2) trägt Peak die Farbe der nächstliegenden RMS-Bandbreite (9,15 kHz), im Wochen-Spektrendiagramm die Farbe des Zeitpunkts. Peak liegt erwartungsgemäß rund 10 dB über RMS (Spitzen- statt Effektivwert) und ist nicht direkt mit der Rural-Kurve vergleichbar.

**Abbildung 5 – Wochen-Spektrendiagramm 80 m, KW 48/2026** (Diagramm des Berichts als Rasterbild, Datei `wochenvergleich_spektren_80m_kw48.png`, Skript `docs/skripte/spektren80.py`). Mittags (12z) liegt das Band am ruhigsten, knapp auf City-Niveau; Montag 18z liegt das ganze Band deutlich höher (Störbild I); am Wochenende Contestbetrieb im unteren Bandteil; Mi und Fr fehlt 12z (Ausfall).

![Abbildung 5 – Wochen-Spektrendiagramm 80 m, KW 48/2026 (wochenvergleich_spektren_80m_kw48.png)](bilder/wochenvergleich_spektren_80m_kw48.png)

**Abbildung 6 – Tagesspektren 80 m, Mo 23.11.2026, 00/06/12/18z** (Datei `spektren_80m_2026-11-23.png`, Skript `docs/skripte/spektren80.py`; im Bericht noch nicht enthalten, Daten und Umrechnung aus dem Paket `enams`). Breitbandiges Rauschen liegt in allen drei RMS-Bandbreiten gleich; schmale Träger erscheinen in 9,15 kHz niedriger und verbreitert; Peak (9,8 kHz, gestrichelt) rund 10 dB über RMS; um 18 UTC ist der geschaltete Breitbandstörer aktiv (Merkmal 9).

![Abbildung 6 – Tagesspektren 80 m, 23.11.2026 (spektren_80m_2026-11-23.png)](bilder/spektren_80m_2026-11-23.png)

## 7d. Einsatzbericht – Struktur

Der Einsatzbericht hat acht feste Abschnitte und eine Executive Summary. Reihenfolge: erste Seite mit Abschnitt 1, Executive Summary (Seite 2), Inhaltsverzeichnis, Abschnitte 2 bis 8. Die Anhänge stehen seit Template-Version 0.19.0 in einem eigenen Dokument, dem Anhang-Dokument (`…_Anhang.pdf` bzw. `…_Anhang.html`, gleiche Bericht-ID und Version; ab Programmversion 0.32.0 entstehen Bericht und Anhang standardmäßig nur als PDF, mit `--output-format html` nur als HTML, mit `both` in beiden Formaten): Titel mit Bericht-ID, Version und Dateiname des Berichts, eigenes Inhaltsverzeichnis, dann Anhang A (Parameter der Auswertung), Anhang B (Verzeichnis aller Merkmale, nach Nummer; auf diese Nummern verweisen die Diagramme), Anhang C (Tages-Wasserfälle über den gesamten Messbereich und je Tag die Bänder übereinander, 7a), Anhang D (Wochen-Spektren je Band und Woche, 7c) und Anhang E (Glossar der im Bericht verwendeten Begriffe, alphabetisch; Abschnitt 5 verweist darauf). Der Bericht nennt das Anhang-Dokument im Inhaltsverzeichnis (mit den Anhängen A–E als Links) und in Abschnitt 8 (Dateiname und SHA-256). Beide Dokumente verweisen mit relativen Links aufeinander, das HTML auf das HTML, das PDF auf das PDF; sie müssen dafür im selben Ordner liegen. Verweise im Bericht auf Merkmale, Anhänge und Glossarbegriffe führen in das Anhang-Dokument, Verweise im Anhang auf Abschnitte (z. B. den Wochenvergleich in 6.2) in den Bericht. Im PDF entstehen die Links ohne Basisadresse, damit sie relativ bleiben; ob ein PDF-Betrachter die Sprungmarke im anderen Dokument anspringt oder nur die Datei öffnet, hängt vom Betrachter ab. Jeder Textbaustein trägt eine Herkunft – Formular, Messdaten oder KI-Interpretation –, und nur KI-Interpretationen erscheinen in blauer Schrift.

| Abschnitt | Inhalte | Quelle |
| --- | --- | --- |
| 1. Rahmen und Identifikation | Titel, eindeutige Bericht-ID, Version, Datum | Formular; Bericht-ID automatisch |
| 2. Messobjekt | Eindeutige Bezeichnung (ENAMS-ID, Gerätename, S/N); Fotos und Beschreibungen des Aufbaus | Gerätebuch, Formular, Bild-Upload |
| 3. Ergebnisse | Kennzahlen und Diagramme: Wasserfall, Tagesübersicht, je Band Banddiagramm und Wochenvergleich (die Wochen-Spektrendiagramme stehen seit Template-Version 0.18.0 in Anhang D, seit 0.19.0 im Anhang-Dokument); Störertabelle (Tagesspektren im Anhang nach Abschnitt 8) | Analysekern |
| 4. Bewertung | Plausibilitätsprüfung; Vergleich mit Erwartungswerten (Rural/Residential/City, DCF77 63 ± 6 dBµV/m, Einordnung laut Gerätebuch); Einschränkungen, Störeinflüsse, Auffälligkeiten, negative Ergebnisse; Messwerte und Interpretation getrennt | Analysekern (schwarz), KI-Interpretation (blau) |
| 5. Methode und Messmittel | Messprinzip, Abweichungen vom geplanten Vorgehen; Erläuterung, was auf Messungen beruht und was KI-Interpretation ist, mit Farbschlüssel; Geräte mit Typ, S/N, Kalibrierstatus und -datum; Software mit Version und relevanten Einstellungen (Gerät und Auswerteprogramm) | Formular; Datenbank des Einsatzes, Fallback Gerätebuch/Formular; Version und Konfiguration des Auswerteprogramms und aller verwendeten Analyse-Helfer (7i) |
| 6. Messbedingungen und Durchführung | Ort, Zeitraum, durchführende Person; Umgebungsbedingungen aus internen Gerätedaten (Hinweis: nicht kalibriert), ergänzt um Wetterdaten aus dem Internet (Hinweis: Abschätzung, nicht gemessen), Gewitter in der Umgebung nach den Wettermeldungen der Flughäfen und den planetaren Kp-Index des GFZ Potsdam (Tabelle und Diagramm, Quelle und Lizenz CC BY 4.0); Messaufbau als Skizze oder Foto, Ablauf; DCF77-Antennenprüfung als erstes Diagramm des Berichts (7e); Eingriffe vor Ort mit Buchstaben und Protokollstand (7j) | Gerätebuch, Datenbank (Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp), Wetterdienst, IEM (Flughafen-Meldungen), GFZ (Kp-Index), Formular |
| 7. Daten und Auswertung | Rohdaten als ZIP-Anhang; Auswerteverfahren, Formeln und Korrekturen (Rural-Referenz, Bandbreitenumrechnung, DCF77-Pegel); begründeter Umgang mit Ausreißern und verworfenen Werten; Merkmale außer Störern (7f), das vollständige Verzeichnis steht in Anhang B | Analysekern, Konfiguration |
| 8. Qualitätssicherung und Archivierung | Änderungshistorie; Archivierung von Bericht und Rohdaten mit Dateinamen und Prüfsummen | System, Formular |

**Regeln für alle Abschnitte:**

- **Textherkunft:** Jeder Textblock hat das Attribut herkunft = formular | messung | ki. Formular- und Messdatentexte in Schwarz, KI-Interpretationen in Blau; Abschnitt 5 erläutert Blau als Kennzeichen KI-generierter Texte. KI-Blöcke tragen zusätzlich einen Randbalken und das Kürzel „KI“, damit die Trennung auch im Schwarzweißdruck erhalten bleibt.
- **KI-Texte:** Das Sprachmodell erhält nur Kennzahlen und Merkmale. Jede Zahl im KI-Text wird automatisch gegen die Kennzahlen geprüft; passt sie nicht, wird der Text verworfen und neu erzeugt. Negative Werte in dB über Rural schreibt es wie der übrige Fließtext ohne Vorzeichen als „… dB unter Rural“ (Regel der Systemanweisung); die Zahlenprüfung vergleicht Beträge, „0,4 dB unter Rural“ passt also zur Kennzahl −0,4.
  - **Umsetzung** (`enams/bericht/ki.py`, Programmversion 0.11.0, Ollama ab 0.12.0, mehrere Modelle und OpenAI ab 0.13.0).
  - **Konfiguration mehrerer Modelle** (ab 0.13.0): `language_model.models` enthält benannte Modelle, je Modell `provider`, `model` und die Einstellungen unten; `language_model.default` ist das Standardmodell (Default `claude`), `python -m enams.bericht --model NAME` wählt für einen Aufruf ein anderes, `--models` listet alle (unbekannter Name: Abbruch vor dem Bericht). Adresse und API-Schlüssel stehen einmal je Anbieter unter `language_model.access.<provider>`, Werte eines Modells haben Vorrang; ein Schlüssel geht nur an seinen Anbieter. Einträge, deren Name mit `_` beginnt, sind Kommentare (JSON kennt keine); `language_model.models._excluded` nennt installierte Modelle, die für den Bericht nicht taugen, mit Grund. Gemeinsam für alle Modelle: `enabled`, `attempts`. Die alte, flache Form (`provider`, `model` usw. direkt im Abschnitt, Schlüssel unter `language_model.api_key`) gilt weiter als einzelnes Modell `standard`. Das Protokoll nennt das gewählte Modell (`ki.auswahl`). Drei Anbieter:
    - `anthropic` (Default): Claude Opus 5.5 (`claude-opus-5-5`) in der Cloud über das Python-SDK `anthropic`; `api_key` (nur lokale Datei oder `ENAMS_LLM_API_KEY`; leer: `ANTHROPIC_API_KEY` bzw. Anmeldung mit `ant auth login`), `effort` (Default high), `fallbacks` (Default `default`: lehnt das Modell eine Anfrage ab, übernimmt serverseitig das vom Anbieter empfohlene Ersatzmodell).
    - `ollama`: lokales Modell über die Ollama-Schnittstelle `/api/chat` (`url`, Default `http://127.0.0.1:11434`), nur Python-Standardbibliothek, Daten verlassen das Netz nicht. Antwort im selben JSON-Schema (Parameter `format`); `num_ctx` ergibt sich aus der Länge der Eingabe (2,5 Zeichen je Token, plus `max_tokens`, aufgerundet auf 4096), weil Ollama eine zu lange Eingabe sonst stillschweigend kürzt; `think` schaltet das Nachdenken von Modellen wie Qwen ein oder aus (leer: Voreinstellung des Modells). Im Docker-Container ist `127.0.0.1` der Container selbst: dort die Adresse des Rechners mit Ollama eintragen.
    - `openai`: ChatGPT-Modelle über die Chat-Completions-Schnittstelle (`url`, Default `https://api.openai.com/v1`), nur Python-Standardbibliothek; Antwort im selben JSON-Schema (`response_format` mit `strict`), `max_tokens` als `max_completion_tokens`, `effort` als `reasoning_effort` (leer: Voreinstellung des Modells); Schlüssel aus `access.openai.api_key` bzw. `ENAMS_OPENAI_API_KEY`, sonst `OPENAI_API_KEY`. Abgelehnter Schlüssel, erschöpftes Kontingent, unbekanntes Modell: kein weiterer Versuch.
    - Je Modell: `model`, `timeout_s`, `max_tokens` (Voreinstellung je Anbieter: Claude und ChatGPT 300 s und 16000, Ollama 3600 s und 4096), `enabled` (einzelnes Modell abschalten). Lokale Einstellung des Entwicklungsrechners (13.12.2026): Standard `qwen4` (`qwen4:latest`), außerdem `qwen3.6` (`qwen3.6:27b`), `gemma4` (`gemma4:31b`), `claude` und `chatgpt`; Ollama (Alpaca) unter `127.0.0.1:11435`, `timeout_s` 7200; `qwen4` mit `think` an und `max_tokens` 32768 (bei Ollama zählen die Denk-Tokens mit), die anderen lokalen Modelle mit `think` aus und `max_tokens` 4096. Ausgeschlossen: `phi` (Kontext 2048 Tokens), `llama3.2:3b`, `mistral:7b` (Kontext 32 768, schwaches Deutsch), `hermes3:8b` und `llama3.2-vision:11b` (Llama 3.1 8B, zu klein für Eingabe und Zahlenprüfung). Messung KW 48 nur auf der CPU: `qwen3.6:27b` (12.12.2026) ca. 12 Tokens/s beim Einlesen und 3 Tokens/s beim Schreiben, KI-Teil 39 min; `qwen4:latest` (13.12.2026, Mixture of Experts, je Token ca. 3 Mrd. Parameter aktiv) 49 bzw. 10 Tokens/s, KI-Teil 11 min (43 s Laden, 374 s Einlesen von 18 431 Tokens, 234 s Schreiben von 2 339 Tokens); mit Denkmodus (13.12.2026) KI-Teil 35 min (37 s Laden, 358 s Einlesen von 18 624 Tokens, 1723 s Schreiben von 15 818 Tokens samt ca. 36 000 Zeichen Denken), deshalb `max_tokens` 32768 statt 16384. Die Antwort kommt als JSON nach festem Schema (structured outputs): 3 bis 5 Kernaussagen und 2 bis 5 Absätze Interpretation, je Eintrag Text und Verweise (Merkmalsnummern, Störbild-Kennungen, Abschnitte); die Verweise setzt das Programm als Sprungmarken hinter den Text.
  - **Eingabe** (kompaktes JSON, KW 48 mit 52 Merkmalen ca. 40 000 Zeichen): Methode, Zeitraum (ab 0.38.0 mit Uhrzeit unter `ausgewertet`, wenn der Einsatz darin beginnt oder endet), Kennzahlen (Abdeckung, DCF77, Einordnung, Median je Band, ungültige Messungen), alle Merkmale mit Text und Zeitbereich (ab 0.38.0 ohne nächtliche Unruhe, 7f), Störbilder (ab 0.40.0 bei dauernd oder lange aktiven mit `lange_aktiv`, `aktiv_prozent` und `hoehe_db`, 7k; die Systemanweisung verlangt, sie neben dem Störbild mit der höchsten Priorität zu nennen und nicht als unwichtig zu behandeln; ab 0.48.0 Kämme der Sammelzeile nur kurz mit `ohne_messbare_erhoehung`, Dauer, Höhe und Hinweisen, ihre Anzahl bei den Kennzahlen, mit der Regel, sie zusammen zu behandeln; ab 0.49.0 auch die übrigen Störbilder ohne messbare Erhöhung mit `ohne_messbare_erhoehung`, Höhe und leerer Priorität, mit der Regel, sie nicht zu den wichtigsten zu zählen; ab 0.50.0 die Zahl der Doppelmeldungen bei den Kennzahlen, mit der Regel, denselben Störer nur einmal zu beschreiben), Eingriffe (Buchstabe, Zeit, Art, Gerät, gemessene Wirkung, ab 0.29.0 `funkbetrieb` = true beim eigenen Funkbetrieb; ohne Personen und Notizen; ab 0.42.0 mit der Regel, eine einzelne Pegeländerung höchstens als Hinweis zu nennen, 7j), ab 0.28.0 je Merkmal und Störbild unter `im_schaltfenster` die Schaltfenster der Eingriffe, in die es fällt (`protokoll.schaltfenster`: Zeit zwischen den Vorgängen eines Schaltpaars oder eines Eintrags mit Ende, mit Gerät, Zustand im Fenster und Lage „ganz“ oder „teilweise“; gezählt werden Messungen im Fenster, Zeitbereiche ab 24 Stunden zählen nicht, die Eingriffswirkung selbst erhält kein Fenster) – die Systemanweisung nennt ein eingeschaltetes Gerät, in dessen Fenster ein Störbild ganz liegt, als naheliegende Ursache und eine Pegelerhöhung bei eigenem Funkbetrieb als eigenes Signal, je Kategorie Katalogwissen mit Historie aus der Wissensdatenbank, falls vorhanden (`wissen.ki_eintraege()`, nur lesend), und die Nummern ihrer Merkmale (deren Text steht nur einmal in der Liste der Merkmale), die negativen Ergebnisse (`ohne_befund`, `wissen.ki_ohne_befund()`, ab 0.13.0: jede umgesetzte Prüfung ohne Merkmal mit Titel, Verfahren und Helfer samt Version; die Eingriffswirkung nur, wenn mindestens ein Eingriff messbar war), ab 0.30.0 die Prüfungen, für die Daten fehlten oder der Zeitraum zu kurz war, mit Grund (`nicht_geprueft`, `wissen.ki_nicht_geprueft()`; sie dürfen nicht als negatives Ergebnis gelten), und die Liste der Abschnitte, auf die verwiesen werden darf. Nicht enthalten: Rohdaten, Bericht-ID, Koordinaten, Formularangaben.
  - **Prüfung:** Jede Zahl im Text muss sich aus einer Zahl der Eingabe ergeben, auch gerundet (z. B. 57,534 → 57,5 oder 58; Anteile auch als Prozent), Datum (TT.MM.) und Uhrzeit (UTC) aus den Zeitangaben der Eingabe; Zahlen in Bezeichnern (DCF77, FT8, P.372) zählen nicht. Verweise müssen auf vorhandene Merkmale, Störbilder und Abschnitte zeigen, jede Kernaussage hat mindestens einen. Besteht ein Entwurf nicht, folgt ein neuer Versuch mit der Liste der Fehler; nach `attempts` Fehlversuchen oder bei fehlendem Zugang erscheint „Interpretation nicht verfügbar“.
  - **Nachvollziehbarkeit:** Das Protokoll (`ki`) enthält Anbieter, angefragtes und tatsächlich verwendetes Modell, Effort bzw. Ollama-Adresse und `think`, Prüfsummen von Systemanweisung und Eingabe, die vollständige Eingabe und je Versuch Antwort, verworfene Stellen, Request-ID, Tokenzahlen, bei Ollama `num_ctx`, Dauer und deren Anteile laut Ollama (`laden_s`, `eingabe_s`, `ausgabe_s`, ab 0.13.0), mit Denkmodus die Länge des Nachdenkens in Zeichen (`denken_zeichen`); bei Ausfall den Grund. Abschnitt 5 nennt Modell und Anbieter („Anthropic, Cloud“ bzw. „lokal, Ollama“). `--no-ai` erzeugt den Bericht ohne Anfrage; Tests rufen nie ein Sprachmodell ab (`language_model.enabled` aus, Anfrage ersetzt).
- **Keine selektive Berichterstattung:** Auffällige oder ungültige Messungen werden markiert, nie gelöscht, und bleiben in den Diagrammen sichtbar. Der Bericht nennt die Zahl verworfener Werte je Grund und führt alle Merkmale auf, auch negative Ergebnisse.
- **Einheiten und Stellen:** Feldstärkepegel in dB(µV/m) (Bezug 1 µV/m), Frequenzen in Hz, kHz oder MHz, Zeiten in UTC nach ISO 8601. Pegel mit 0,1 dB, Anteile mit 0,1 %, Frequenzen in Bin-Auflösung; Rundungsregeln zentral konfiguriert.
- **Rohdaten-ZIP:** Das Berichtspaket besteht aus PDF und einem ZIP mit den Rohdaten des Zeitraums, die das Programm aus der Datenbank erzeugt (Tagesdateien im CSV-Format der Geräte, vollständig inklusive der letzten Stunde), dem Kalibrierdatensatz, der verwendeten Konfiguration und der Frequenzliste (ab Programmversion 0.53.0); der Bericht nennt Dateiname, Größe und SHA-256-Prüfsumme (KW 48: ca. 350 MB gepackt). Um Speicherplatz zu sparen, ist das ZIP optional und standardmäßig aus, bei den automatischen Wochenberichten wie bei Berichten auf Knopfdruck; Abschnitt 7 nennt stattdessen Station, Zeitraum und Datenquelle, aus denen die Rohdaten jederzeit neu erzeugt werden können. Mit `--raw-data` legt ein Bericht das ZIP an (Konfiguration `report.raw_data_zip_manual` / `report.raw_data_zip_automatic`, beide `false`; mit `report.raw_data_zip_manual: true` ist es wieder standardmäßig dabei und mit `--no-raw-data` abwählbar).
- **Wetterdaten:** stündlich für die Koordinaten des Einsatzes beim Erstellen des Berichts abgerufen; Auswahl der Quelle nach dem Land des Einsatzes. Standort in Deutschland: Bright Sky (api.brightsky.dev, aufbereitete DWD-Stationsmessungen, Abfrage mit Koordinaten und Zeitraum, kein Schlüssel, maximaler Stationsabstand konfigurierbar, Default 50 km; es gelten die Nutzungsbedingungen des DWD). Standort außerhalb Deutschlands: Open-Meteo Historical Weather API (archive-api.open-meteo.com, weltweite stündliche Reanalyse-Modelldaten, kein Schlüssel für nicht-kommerzielle Nutzung, Namensnennung nach CC BY 4.0 im Bericht: „Weather data by Open-Meteo.com“), weil Bright Sky Beobachtungen fast nur für Deutschland liefert. Der Bericht nennt Quelle, Station bzw. Modell, Entfernung zum Einsatzort, Abrufzeit und den Hinweis „Abschätzung, nicht am Messort gemessen“, bei DWD-Daten zusätzlich „vorläufig“, solange die Qualitätskontrolle nicht abgeschlossen ist. Liefert die Quelle keine Daten, erscheint im Bericht nur der Textblock „Wetterdaten konnten nicht automatisch bestimmt werden.“ (Herkunft: System, schwarz). Der Container braucht Internetzugang zu beiden Diensten und zu denen für Kp-Index und Gewitter (unten).
  - **Umsetzung** (`enams/quellen/wetter.py`, nur Python-Standardbibliothek): Abruf mit den auf 0,1° gerundeten Einsatzkoordinaten, Timeout 20 s, Konfigurationsabschnitt `weather` (`enabled`, `max_distance_km`, `timeout_s`, Dienst-URLs). Bright Sky: Zeitraum [erster Tag 00:00, letzter Tag + 1 00:00] UTC; Stationen mit Anteil an den Stunden; Hinweis „vorläufig“, wenn Werte nicht aus dem qualitätsgeprüften Archiv (`historical`) stammen. Im Bericht (Abschnitt 6) eine Tagestabelle: Temperatur min/max, Niederschlag, Wind und Böen max, Stunden mit Daten; dazu Stunden mit Gewitter, die nicht vom Wetterdienst kommen, sondern von den Flughäfen (siehe „Gewitter“ unten). Für die Muster-Helfer (7i) zusätzlich je Stunde Bewölkung (%), relative Luftfeuchte (%) und Sonnenscheindauer (min); bei Open-Meteo `cloud_cover`, `relative_humidity_2m` und `sunshine_duration`.
  - **Bezugsstunde (ab Programmversion 0.43.0):** Das Programm führt jede Stunde unter ihrem Beginn, beim Wetter wie beim Pegel. Die Dienste geben Werte über eine ganze Stunde dagegen mit deren Ende an: Bright Sky Niederschlag, Sonnenschein, Wind und Böen ([API-Beschreibung](https://api.brightsky.dev/openapi.json)), Open-Meteo Niederschlag und Sonnenschein ([Dokumentation](https://open-meteo.com/en/docs/historical-weather-api), Spalte „Valid time“). Beim Einlesen kommen sie in die richtige Stunde (`wetter.STUNDE_DAVOR`). Alle übrigen Werte gelten zum Zeitpunkt selbst und bleiben dort. Bis 0.42.0 lagen die Stundenwerte eine Stunde zu spät, und in der Tagestabelle zählte die letzte Stunde eines Tages zum nächsten (Regen am 14.12.2026 bei DR4W: 7,7 statt 8,5 mm).
    - *Geprüft* für Juni und Juli 2026: Nach der alten Zuordnung hätte in Frankfurt (Bright Sky) 20 h und in Wien (Open-Meteo) 28 h lang nachts die Sonne geschienen, nach der neuen keine Minute. Niederschlag, Wind und Sonnenschein stimmen mit den 10-Minuten-Werten des DWD für die Stunde vor dem Zeitstempel überein, Böen auf 10 min genau.
    - *Letzte Stunde:* Ihre Werte stehen beim Zeitstempel 00:00 des Folgetags. Open-Meteo wird deshalb einen Tag länger abgefragt, höchstens bis heute, denn spätere Tage lehnt der Dienst ab (HTTP 400). Früher gespeicherte Wetterdateien bleiben gültig; nur in denen von Open-Meteo fehlen Niederschlag und Sonnenschein der letzten Stunde.
    - *Momentanwerte:* Der Wert zu Beginn beschreibt die Stunde gut. Bei der Luftfeuchte beträgt die Rangkorrelation mit dem Median der Stunde 0,90, beim Wert am Ende 0,85 (Flughafen Frankfurt, sechsmal 14 Tage, ohne Tagesgang). Der Mittelwert aus beiden käme auf 0,95; für diesen kleinen Gewinn gibt es keine eigene Regel.
  - **Reproduzierbarkeit:** Die unveränderte Antwort liegt jedem Bericht als eigene Datei bei (`…_v<Version>_Wetter-brightsky.json` bzw. `…_Wetter-open-meteo.json`, in der Prüfsummendatei; seit Programmversion 0.16.0, unabhängig vom Rohdaten-ZIP) und zusätzlich im Rohdaten-ZIP, falls es angelegt wird (`wetter/brightsky.json` bzw. `wetter/open-meteo.json`). Prüfsumme, Dateiname (`berichtsdatei`), Stationen und Abrufzeit stehen im Protokoll (`wetter`; bei Ausfall der Grund). Der Wetterdienst ersetzt vorläufige Daten später durch geprüfte und ergänzt fehlende Stunden aus Nachbarstationen; ein neuer Abruf kann deshalb andere Werte liefern (beobachtet für den 12.–15.12.2026: beim Bericht 25 % der Stunden aus einer zweiten Station, beim späteren Abruf alle aus einer). Eine neue Berichtsversion mit denselben Wetterdaten: `--weather-file <Wetterdatei oder Rohdaten-ZIP des früheren Berichts>`. Tests rufen nie das Internet ab (`weather.enabled` aus, gespeicherte Beispielantworten).
- **Kp-Index (ab Programmversion 0.27.0):** planetarer Kp-Index je 3 Stunden und Tageswert Ap vom GFZ Helmholtz-Zentrum für Geowissenschaften, Potsdam (Webservice `kp.gfz.de/app/json`, kein Schlüssel). Der Kp-Index beschreibt die geomagnetische Aktivität weltweit; er kann Ausbreitung und Rauschpegel auf allen Bändern beeinflussen, erklärt aber keinen örtlichen Störer. Abgefragt wird nur der Zeitraum, keine Koordinaten.
  - **Umsetzung** (`enams/quellen/kp_index.py`, nur Python-Standardbibliothek): je Abfrage ein Index, deshalb zwei Abfragen (Kp, Ap), Timeout 20 s, Konfigurationsabschnitt `kp_index` (`enabled`, `timeout_s`, `url`). Im Bericht (Abschnitt 6, „Geomagnetische Aktivität (Kp-Index)“) ein Balkendiagramm über den Zeitraum (grün Kp unter 4, orange Kp 4, rot ab Kp 5, gestrichelte Linie bei Kp 5; Abbildung 1, DCF77 wird dann Abbildung 2) und eine Tabelle je Tag mit den acht Kp-Werten in Drittelschreibweise (2+ = 2⅓, 3- = 2⅔), Tagesmaximum und Ap; Werte ab Kp 5 fett, Tage mit vorläufigen Werten mit Stern. Ohne Daten nur der Textblock „Der Kp-Index konnte nicht automatisch bestimmt werden.“; der Grund steht im Protokoll.
  - **Lizenz:** Das GFZ stellt Kp und die abgeleiteten Indizes unter CC BY 4.0 bereit und bittet, das GFZ als Datenquelle zu nennen und Matzka et al. (2021) zu zitieren. Der Bericht nennt deshalb unter der Tabelle Quelle, Lizenz mit ausgeschriebenem Link (https://creativecommons.org/licenses/by/4.0/), beide Zitate mit DOI (Matzka, Stolle, Yamazaki, Bronkalla, Morschhauser 2021, Space Weather, https://doi.org/10.1029/2020SW002641; Datensatz Matzka, Bronkalla, Tornow, Elger, Stolle 2021, GFZ Data Services, https://doi.org/10.5880/Kp.0001) und die Aufbereitung (Werte unverändert, Drittelschreibweise, Tagesmaximum berechnet, Tabelle und Diagramm), wie CC BY 4.0 es bei veränderter Darstellung verlangt. Die Überschrift des Diagramms nennt GFZ und Lizenz, damit die Angabe beim Herauslösen des Bilds erhalten bleibt. Das Protokoll (`kp_index`) trägt Quelle, Lizenz, Zitate und Aufbereitung, weil die Rohdatei mit dem Bericht weitergegeben wird.
  - **Reproduzierbarkeit:** Beide Antworten kommen byte-genau in eine gemeinsame Datei `{"Kp": <Antwort>, "Ap": <Antwort>}`; sie liegt jedem Bericht bei (`…_v<Version>_Kp-gfz.json`, in der Prüfsummendatei) und im Rohdaten-ZIP (`kp/gfz.json`), Prüfsumme und Dateiname (`berichtsdatei`) im Protokoll. Das GFZ ersetzt vorläufige Werte (Status `pre`, `now`) später durch endgültige (`def`); eine neue Berichtsversion mit denselben Werten: `--kp-file <Kp-Datei oder Rohdaten-ZIP des früheren Berichts>`, in der Weboberfläche das Feld „Gespeicherter Kp-Index“. Tests rufen das GFZ nie ab (`kp_index.enabled` aus, Abruf in `tests/conftest.py` sitzungsweit gesperrt).
  - **Sprachmodell:** Die KI-Eingabe enthält unter `kp_index` alle 3-Stunden-Werte in Drittelschreibweise, Tagesmaximum und Ap je Tag mit kurzer Erklärung der Skala; die Systemanweisung ergänzt, dass der Kp-Index keinen örtlichen Störer erklärt und nur zu nennen ist, wenn er eine Aussage trägt (z. B. ab Kp 5 gleichzeitig mit einer Pegeländerung über viele Bänder).
  - Geprüft 05.12.2026 mit KW 48, Station 332: DWD-Station Creußen-Bühl, 6,2 km, 168 von 168 Stunden, alle qualitätsgeprüft.
- **Gewitter (ab Programmversion 0.44.0):** Eine Stunde zählt als Gewitterstunde, wenn darin mindestens ein Flughafen im Umkreis von 100 km (`thunderstorm.max_distance_km`) ein Gewitter meldet. Grundlage sind die Wettermeldungen der Flughäfen (METAR): `TS` bedeutet Gewitter am Flughafen, `VCTS` Gewitter in 8 bis 16 km Abstand von ihm. Quelle ist das Archiv des Iowa Environmental Mesonet der Iowa State University (IEM, mesonet.agron.iastate.edu, kein Schlüssel). Übertragen werden nur Land und Zeitraum, keine Koordinaten: Das Programm holt die Meldungen aller Flughäfen des Landes und berechnet die Abstände selbst.
  - **Anlass:** Bis 0.43.0 suchte das Programm Gewitter in den Wetterdaten, die sie aber nicht enthalten. Bright Sky nannte am Flughafen Frankfurt von Juni bis August 2026 in 2211 h nur „trocken“ oder „Regen“, der Flughafen selbst meldete in 23 h ein Gewitter. Open-Meteo hält mit seinen Daten eine Aussage über Gewitter für nicht möglich ([Dokumentation](https://open-meteo.com/en/docs/historical-weather-api), `weather_code`). Die Spalte „Gewitter“ der Wettertabelle blieb deshalb immer leer.
  - **Umsetzung** (`enams/quellen/gewitter.py`, nur Python-Standardbibliothek): zwei Abfragen, die Liste der Flughäfen mit Koordinaten (`airports_url`) und ihre Meldungen im Zeitraum (`reports_url`, nur das Feld `wxcodes`); für Deutschland und eine Woche zusammen rund 0,5 MB in 2 bis 5 s. Konfigurationsabschnitt `thunderstorm` (`enabled`, `max_distance_km`, `timeout_s`, beide Adressen). Abruf und Einlesen früherer Dateien teilen sich Wetter, Kp-Index und Gewitter in `enams/quellen/webdienst.py`.
  - **Im Bericht** (Abschnitt 6): Die Wettertabelle nennt je Tag die Stunden mit Gewitter („0 h“ = geprüft, keines gemeldet; „–“ = nicht geprüft). Der Abschnitt „Gewitter in der Umgebung“ nennt die Zeiten, den nächsten meldenden Flughafen mit Kennung und Abstand, die Zahl der Flughäfen und die Stunden ohne Meldungen; er erscheint auch, wenn der Wetterdienst ausfällt. Fehlen die Meldungen, steht dort nur der Textblock „Ob es in der Umgebung Gewitter gab, konnte nicht automatisch geprüft werden.“; der Grund steht im Protokoll (`gewitter`).
  - **Breitbandige Ereignisse:** Der Helfer breitband (ab 0.4.0, 7i) nennt die Gewitterstunden während eines Ereignisses und den Abstand des nächsten meldenden Flughafens. Dessen Namen lässt er weg, weil der Text auch an das Sprachmodell geht und der Name die Gegend verraten würde. Auf der Kommandozeile der Helfer entfällt die Prüfung: Dort ist der Einsatzort nicht bekannt, die Abstände wären falsch.
  - **Umkreis:** Mit 100 km findet das Programm rund drei Viertel der Gewitterstunden an einem Ort und meldet nur in etwa 4 % der Sommerstunden ein Gewitter. Gemessen mit den deutschen Flughäfen von Juni bis August 2026: Jeder der 68 mit nahezu lückenlosen Meldungen war einmal der Einsatzort, seine eigenen Meldungen dienten nur zum Vergleich.

    | Umkreis | Orte in Deutschland ohne Flughafen im Umkreis | Gewitterstunden am Ort, die ein anderer Flughafen meldet (± 1 h) | Stunden mit Gewitter im Umkreis (Median) |
    | --- | --- | --- | --- |
    | 50 km | 27 % | 46 % | 0,9 % |
    | 75 km | 10 % | 67 % | 2,3 % |
    | **100 km** | 3 % | 77 % | 3,9 % |
    | 150 km | 0 % | 87 % | 7,0 % |

  - **Grenzen:** Ein Gewitter zwischen den Flughäfen kann fehlen, ebenso eines, das nur Flughäfen jenseits der Landesgrenze melden. Ein Treffer ist ein Hinweis, kein Beleg dafür, dass Blitze den Rauschpegel angehoben haben. Umgekehrt können auf den unteren Bändern auch Gewitter weit außerhalb des Umkreises stören.
  - **Zeitlimit:** 60 s je Abfrage statt 20 s wie bei den anderen Diensten. Nach mehreren Verbindungen in kurzer Folge nahm der Server eine neue erst nach rund 20 s an (beim Testen am 26.12.2026, sonst nach 0,1 s); ein Bericht braucht nur zwei. Zwei Abfragen von Meldungen innerhalb von etwa 1 s lehnt der Dienst ab (HTTP 429). Mehrere Berichte eines Laufs liegen weiter auseinander.
  - **Lizenz:** Die Daten sind gemeinfrei, das IEM bittet um Nennung ([Nutzungshinweise](https://mesonet.agron.iastate.edu/disclaimer.php)). Bericht und Protokoll nennen Quelle und Lizenz.
  - **Reproduzierbarkeit:** Beide Antworten kommen in eine gemeinsame Datei `{"network": <Flughäfen>, "reports": [<Zeilen der Meldungen>]}`; sie liegt jedem Bericht bei (`…_v<Version>_Gewitter-iem.json`, in der Prüfsummendatei) und im Rohdaten-ZIP (`gewitter/iem.json`). Das Protokoll nennt Prüfsumme, Umkreis, Flughäfen mit Abstand und jede Gewitterstunde. Eine neue Berichtsversion mit denselben Meldungen: `--thunderstorm-file <Gewitterdatei oder Rohdaten-ZIP des früheren Berichts>`, in der Weboberfläche das Feld „Gespeicherte Gewitterdaten“. Tests rufen das Archiv nie ab (`thunderstorm.enabled` aus, Abruf in `tests/conftest.py` sitzungsweit gesperrt, dort jetzt für alle drei Dienste).
  - **Verworfen:** stündliche Wetterart des DWD (nur 25 von 203 Stationen meldeten im Sommer 2026 Gewitter, die nächste 57 km von Bayreuth und 96 km von Kronach entfernt); Vorhersagearchiv von Open-Meteo (Modellrechnung, fand an zwölf Flughäfen 29 % der Gewitterstunden); Blitzsensor der Meteosat-Satelliten (auf rund 5 km genau, aber 30 bis 40 MB je Tag, API-Schlüssel und zusätzliches Paket nötig).
- **Formular:** Web-Formular je Bericht für Rahmen, Aufbau, Ablauf und Bilder.
- **Versionen:** Bericht-ID bleibt gleich, die Version steigt; jede Version wird archiviert, die Änderungshistorie entsteht automatisch und wird um einen Freitext ergänzt (Ablauf wie bei einem git commit, siehe 7g „Änderungshistorie“).
- **Optional:** Tag/Nacht-Vergleich bei Solaranlage (Sonnenstand-Modul) als Teil der Bewertung.
- **Bericht-ID:** keine fortlaufende Nummer, sondern eine UUID Version 7 nach RFC 9562 (z. B. 019aeb2c-6f3e-7c1a-9d2b-4e5f60718293). Sie wird lokal ohne zentrale Zählstelle erzeugt und ist damit auch bei unabhängig voneinander erzeugten Berichten eindeutig; zusätzlich ist sie zeitlich sortierbar. Daneben steht ein lesbarer Kurztitel (z. B. „ENAMS 332 · KW 48/2026“), der nicht eindeutig sein muss. Eine Version wird als ID plus Versionsnummer referenziert; die Dateinamen von PDF und Rohdaten-ZIP enthalten die ID.
  - **Dateinamen:** Bericht und alle Anhänge beginnen mit dem Erzeugungsdatum im Format YYYY-MM-DD (UTC), getrennt durch einen Unterstrich vom restlichen Namen: `YYYY-MM-DD_ENAMS-<Station>_<Zeitraum>_<Bericht-ID>_v<Version>_<Inhalt>.<Endung>`. Beispiel: `2026-12-04_ENAMS-332_KW48-2026_019aeb2c-6f3e-7c1a-9d2b-4e5f60718293_v1_Bericht.pdf`, `…_v1_Anhang.pdf` (Anhänge A–E, seit Template-Version 0.19.0) und `2026-12-04_ENAMS-332_KW48-2026_019aeb2c-6f3e-7c1a-9d2b-4e5f60718293_v1_Rohdaten.zip`. Erlaubt sind nur Buchstaben, Ziffern, Bindestrich, Unterstrich und Punkt.
- **Standort:** Stehen im Gerätebuch Koordinaten zum Einsatz, gelten sie, auf 0,1° gerundet (4d), für Sonnenstand und Wetterdaten. Der Bericht nennt sie beim Einsatzort (Abschnitt 1, z. B. „Baunatal (51,3° N, 9,4° O)“) und in Abschnitt 6 mit dem Vermerk „laut Gerätebuch, bewusst auf 0,1° gerundet“. Fehlt das Land, gilt DE.
- **Standort-Default:** Fehlen für einen Einsatz die Koordinaten, verwendet das Programm für Sonnenstand und Wetterdaten Baunatal (51,26° N, 9,42° E, DE). Der Bericht hebt das deutlich hervor: ein gerahmter Hinweiskasten mit Warnsymbol und fetter Überschrift „Standort unbekannt – Ersatzstandort Baunatal“ am Anfang von Abschnitt 6 sowie ein Vermerk im Kopf (Abschnitt 1) und bei jedem betroffenen Diagramm; Text: „Für diesen Einsatz liegen keine Standortdaten vor. Sonnenauf- und -untergang sowie Wetterdaten gelten für Baunatal, nicht für den Messort.“ Zusätzlich entsteht ein Merkmal (Schweregrad warnung). Die Hervorhebung nutzt kein Blau, das ist KI-Texten vorbehalten, und bleibt im Schwarzweißdruck erkennbar.
- **Executive Summary** (Seite 2, direkt nach der ersten Seite und vor dem Inhaltsverzeichnis, höchstens eine Seite; bis Template-Version 0.15.0 „Zusammenfassung“ nach dem Inhaltsverzeichnis): die wichtigsten Inhalte und Kernaussagen des Berichts.
  - Kennzahlen-Tabelle aus den Messdaten (schwarz), je Angabe eine Zeile: Berichtszeitraum und Einsatz; Datenabdeckung (Anteil, Messungen von erwarteten im Raster, Tage mit Daten, Zahl der unvollständigen Tage); Einordnung laut Gerätebuch gegen gemessene Kategorie mit Median aller Bänder über Rural; Anzahl Merkmale je Schweregrad; Anzahl erkannter Störer und Störbilder, seit Template-Version 0.33.0 auch der Kämme ohne messbare Erhöhung mit der größten Höhe ihrer Linien, seit 0.35.0 auch der Doppelmeldungen, die bei den Störern nicht mitzählen (7k). Die DCF77-Antennenprüfung steht nur in Abschnitt 6.1.
  - Störbilder kompakt: die fünf mit der höchsten Priorität (Störbilder ohne messbare Erhöhung haben keine, 7k; die Fußnote nennt sie), je Störbild eine Zeile mit Kennzeichen, Hauptkategorie (weitere als „+n“), Frequenz und Zeitbereich von – bis (mehrere getrennte Bereiche als „(n×)“) und Priorität mit Dauer × Erhöhung. Darunter seit Template-Version 0.30.0 als eigene Gruppe die dauernd oder lange aktiven, deren Priorität offen bleibt (7k): je Hauptkategorie eine Zeile mit dem höchsten Störbild, seiner Frequenz, dem Anteil der Messungen, in denen es aktiv ist, und seiner Höhe; die übrigen der Kategorie nur mit Kennung („auch C, D“), weil sonst einzelne Dauerträger die Liste füllen.
  - Median je Band in dB über Rural als Tabelle mit den Bändern in den Spalten und den Zeilen Tag, Nacht und Gesamt; jede Zelle in der Farbe ihres Werts auf der Farbskala der Wasserfalldiagramme (turbo, −5 bis 40 dB über Rural, Schrift schwarz oder weiß nach Kontrast), darunter die Farbskala als Legende.
  - Kernaussagen in 3 bis 5 Sätzen vom Sprachmodell (blau, Randbalken, „KI“), jede mit Verweis auf den Abschnitt oder die Merkmalsnummer, aus der sie stammt; Zahlen werden gegen die Kennzahlen geprüft.
  - Hinweiskasten Standort-Default, falls zutreffend, auch hier.
  - Ist das Sprachmodell nicht erreichbar, enthält die Executive Summary nur die Tabellen und den Hinweis „Interpretation nicht verfügbar“.
  - Höchstens eine Seite: Vor dem PDF setzt das Programm die Executive Summary allein mit WeasyPrint und zählt ihre Seiten (`erzeugen.summary_seiten`). Ist sie länger als eine Seite, meist wegen langer Kernaussagen, wird sie in zwei Stufen kompakter gesetzt (kleinere Schrift und Abstände, CSS-Klassen `dichte-1`, `dichte-2`); passt sie auch dann nicht, meldet die Ausgabe einen Hinweis. Die HTML-Fassung hat keine Seiten und bleibt in normaler Dichte.

## 7e. Antennenprüfung mit DCF77

Der Zeitzeichensender DCF77 (77,5 kHz, Mainflingen) liegt im Messbereich von RMS und Peak und dient als bekanntes Referenzsignal: Ist sein Träger stabil und deutlich über dem Rauschen, ist die Antenne plausibel aufgebaut und hat gute „Sicht“.

- Kennzahlen je Messung: Trägerpegel (höchster Bin 77,3–77,7 kHz), Rauschen daneben (Median 75,5–77,0 und 78,0–79,5 kHz), Abstand Träger zu Rauschen.
- Bewertung je Einsatz: Median und Streuung des Trägerpegels; ein Pegel deutlich unter dem Erwartungswert deutet auf Abschattung, schlechte Erdung oder ungünstigen Aufbau.
- Unterscheidung bei Ausreißern: Träger fehlt, Rauschen normal → Sender aus (extern, kein Gerätefehler); Träger und Rauschen fallen gemeinsam → Antenne oder Empfänger gestört, Messungen als ungültig markieren.
- Erwartungswert und Toleranz je Standort konfigurierbar (`dcf77`: standort, erwartung\_dbuvm, toleranz\_db); Default Süddeutschland 63 dBµV/m ± 6 dB, gültig also 57–69 dBµV/m (bis 2026-12-21: 60 dBµV/m ± 3 dB, gültig 57–63 dBµV/m).
- Pegel je Bandbreite als Leistungssumme benachbarter RMS-Bins um 77,5 kHz: 1,52 kHz = 5 Bins, 2,75 kHz = 9 Bins, 9,15 kHz = 30 Bins à 305,17 Hz. Referenz für die Bewertung ist 1,52 kHz (konfigurierbar).
- Erstes Diagramm des Berichts (7d, Abschnitt 6): Zeitverlauf über den Berichtszeitraum, feste y-Achse 0–80 dBµV/m, gültiger Bereich hellgrün, ungültige Bereiche hellrot, Tagesgrenzen und Merkmalsmarker; alle drei Linien gleich dick – sie sollen nahezu übereinanderliegen.
- Bandbreitenvergleich als Prüfung: DCF77 ist nicht frequenzmoduliert, die Energie liegt im Träger. Die Pegel bei 1,52 / 2,75 / 9,15 kHz müssen daher nahezu gleich sein. Liegt 1,52 kHz deutlich unter 9,15 kHz, steckt zusätzliche Energie im breiten Fenster (frequenzmoduliertes Signal oder Breitbandstörer) – die Messung ist auffällig. Kennzahl: Differenz 9,15 − 1,52 kHz je Messung; Schwelle konfigurierbar, Vorschlag 3 dB. Test KW 48: Median 0,1 dB, 95 % der Messungen unter 1 dB, Maximum 6,9 dB; 0,9 % über 3 dB.

| Testdaten Station 332 (Bayreuth) | Wert |
| --- | --- |
| Trägerpegel KW 48, Median je Tag | 57,5–61,2 dBµV/m |
| Abstand zum Rauschen, Median je Tag | 27–30 dB |
| Tagesgang | ca. 2 dB (nachts höher) |
| Fr 27.11. 07:10–07:30 UTC | Träger ca. 66 dB, Rauschen ca. 37 dB tiefer → Gerätefehler |
| Mo 30.11. 01:10–04:10 UTC | Träger ca. 29 dBµV/m, Rauschen normal → Sender vermutlich abgeschaltet |

Test KW 48 mit 60 ± 3 dBµV/m: Median 60,4 dBµV/m (1,52 und 2,75 kHz) bzw. 60,7 dBµV/m (9,15 kHz); rund 90 % der Messungen gültig, knapp 10 % darüber (v. a. Nacht Di/Mi bis ca. 65 dBµV/m), unter 0,5 % darunter (Gerätefehler, Merkmal 3).

**Abbildung 7 – DCF77-Referenzsignal, KW 48/2026** (Diagramm des Berichts, Datei `dcf77_kw48.png`, Skript `docs/skripte/dcf_plot.py`). Die drei Bandbreiten liegen fast übereinander im gültigen Bereich 57–69 dB(µV/m), Median 60,4 dB(µV/m) in 1,52 kHz; Einbruch am Freitag 07:10 (Merkmal 78), Ausfälle Mi und Fr (Merkmale 59 und 80). Die kurzen Bandbreitenabweichungen Do und So gehören zu einem Störbild und erscheinen deshalb hier nicht (seit Programmversion 0.8.1).

![Abbildung 7 – DCF77-Referenzsignal, KW 48/2026 (dcf77_kw48.png)](bilder/dcf77_kw48.png)

## 7f. Merkmale der Plausibilitätsprüfung

Die Plausibilitätsprüfung erzeugt eine nummerierte Liste von Merkmalen; jede Nummer erscheint als Marker an der passenden Zeit in allen Diagrammen mit Zeitachse, damit sich jedes Merkmal direkt an der Grafik prüfen lässt.

- Nummerierung fortlaufend je Bericht, chronologisch nach erstem Auftreten; dieselbe Nummer in Liste, Wasserfall, Wochenvergleich und Web-Oberfläche.
- Ein Merkmal kann mehrere Zeitbereiche haben (z. B. systematische Lücke an jedem Tag); jeder Bereich trägt dieselbe Nummer.
- Marker: Klammer über dem Zeitbereich mit nummeriertem Kreis am oberen Diagrammrand; Farbe nach Schweregrad (fehler rot, sonst dunkelgrau), nie Farbe allein – Nummer und Typ stehen immer in der Liste.
- Störer-Merkmale erscheinen seit Programmversion 0.7.0 nicht einzeln, sondern als ihr Störbild: Großbuchstabe in einem abgerundeten Quadrat in der Farbe der Kategorie (Wissenskatalog, Feld `farbe`; bei fehler mit rotem Rand) über der Vereinigung der Zeitbereiche seiner Merkmale im gezeigten Frequenzbereich (7k). Kämme ohne messbare Erhöhung stehen seit Programmversion 0.48.0 gemeinsam unter Σ.
- Eingriffe vor Ort (7j) erscheinen in denselben Diagrammen mit Kleinbuchstaben statt Zahlen: Buchstabe im Quadrat am unteren Rand, Bereich hell hinterlegt.
- Diagramme mit Frequenzachse (Banddiagramm, Spektrum) zeigen keine Marker, aber im Titel die Nummern der Merkmale, die den dargestellten Messzeitpunkt betreffen.
- Liste je Eintrag: Nummer, Typ, Schweregrad, betroffene Tage, Zeitbereich, Beschreibung, Kategorie und erzeugender Helfer mit Version (7i); im Bericht unter Daten und Auswertung (7d, Abschnitt 7), im Web als Tabelle neben den Diagrammen; Klick auf ein Merkmal springt zur Zeit, Hover auf einen Marker zeigt den Eintrag.
- Erste Prüfregeln: Lücken (einzeln und systematisch, ab 5 Tagen gleiches Zeitfenster), Gerätefehler (DCF77-Träger und Rauschen gemeinsam > 20 dB unter Median), Referenzsender aus (Träger > 6 dB unter Median bei normalem Rauschen), DCF77-Bandbreitenabweichung (Pegel 9,15 kHz mehr als \`bandbreiten\_schwelle\_db\`, Default 3 dB, über 1,52 kHz; Schweregrad warnung). Weitere Regeln über dieselbe Schnittstelle ergänzbar.
- Merkmale gehen als Kennzahlen an das Sprachmodell; Texte verweisen auf die Nummern („siehe Merkmal 3“).
- Nur in Anhang B (ab Programmversion 0.24.0, `erzeugen.NUR_IM_ANHANG`): Merkmale der Kategorie Funkdienst im Kanalraster (RUNDFUNK\_RASTER, Nutzsignale; bis Programmversion 0.33.0 „Rundfunk im Kanalraster“) stehen nicht einzeln in Abschnitt 7.1 und in der Bewertung, sondern als Satz mit ihrer Anzahl und Verweis auf Anhang B. Das Sprachmodell erhält sie nicht als Merkmale, sondern bei ihrer Kategorie nur `anzahl_merkmale` und `einzeln_in`: „Anhang B“ und kann deshalb nicht auf ihre Nummern verweisen.
- Nächtliche Unruhe (ab Programmversion 0.38.0, `diagramme.naechtliche_unruhe`): Merkmale der Kategorie ERHOEHTE\_STREUUNG mit `relevant` = False (7i, streuung) stehen nur im Anhang, weil sie natürliche Ursachen haben können. Sie bilden kein Störbild, tragen im Wochenvergleich (7b) keine Nummer, und das Sprachmodell erhält weder sie noch ihre Kategorie. Unter `ohne_befund` steht die Prüfung dann ebenfalls nicht, sonst schriebe es „keine erhöhte Streuung“. Anhang B führt sie auf, die Wochen-Spektren (Anhang D) zeigen ihre Nummer. Rasterstörer und Dauerträger mit `relevant` = False erhält das Sprachmodell weiterhin, weil sie Hinweise auf die Ursache eines Störbilds geben können.
- Gliederung (ab Programmversion 0.26.0, Feld `Merkmal.gliederung`): Merkmale mit aufzählenden Texten (raster, dauertraeger, aenderung, linien, breitband, kanten, tagesgang, streuung, wetterbezug, sprung, wochengang) haben ihre Beschreibung zusätzlich als Punkte mit optionalen Unterpunkten, ohne die Zeitbereiche. Beide Fassungen entstehen aus derselben Liste von Punkten (`enams/texte.py`, 7i). Die Störbild-Tabelle (7k) zeigt sie als Liste; Anhang B, Bewertung und Sprachmodell nutzen weiter den Fließtext `text`. Merkmale ohne Gliederung (z. B. DCF77, Eingriffe) erscheinen auch in der Störbild-Tabelle als Fließtext.
- Bewertung, „Einschränkungen und Auffälligkeiten“ (ab Template-Version 0.25.0): ein Hinweis erklärt, dass nur Merkmale mit Schweregrad fehler und warnung (ohne `NUR_IM_ANHANG`) aufgeführt sind und alle in Anhang B stehen. Merkmale, deren Frequenzbereich kein Amateurfunkband aus `bands_khz` berührt oder die Kennzahl `relevant` = False tragen, stehen grau (`erzeugen.amateurfunk`); Merkmale ohne Frequenzbezug (Lücken, Gerätefehler) bleiben schwarz.
- Nicht geprüfte Kategorien (ab Template-Version 0.36.0, `erzeugen._nicht_geprueft_zeilen`): Tabelle in Abschnitt 7.1 mit den Kategorien, für die die Daten des Zeitraums in keinem Band reichen, je Grund eine Zeile. „Einschränkungen und Auffälligkeiten“ zählt sie auf und verweist auf die Tabelle. Bis 0.35.0 standen sie nur im Protokoll.
- Zusammenfassen: Treffer derselben Regel am selben Tag mit höchstens 30 Minuten Abstand bilden ein Merkmal mit mehreren Zeitbereichen (Abstand konfigurierbar).
- Marker ohne Überlappung: Zeitbereiche eines Merkmals, die im Diagramm dicht beieinanderliegen, erhalten einen gemeinsamen Marker; Marker verschiedener Merkmale, die sich berühren würden, rücken eine Ebene nach oben.

Test KW 48, Station 332: 6 Merkmale – (1) systematische Lücke 23:00–00:00 UTC an 7 Tagen, (2) Ausfall Mi 25.11. 07:50–15:00, (3) DCF77-Bandbreitenabweichung Do 26.11. 13:50–14:10, (4) Gerätefehler Fr 27.11. 07:10–07:40, (5) Ausfall Fr 27.11. 07:40–12:40, (6) DCF77-Bandbreitenabweichung So 29.11. 12:50–13:00 und 13:20–13:40 UTC.

## 7g. Berichtslayout und Versionen

Der Bericht entsteht aus der Vorlage **Einsatzbericht ENAMS**. Vorlage und Programm haben getrennte Versionsnummern nach Semantic Versioning (MAJOR.MINOR.PATCH); beide stehen im Bericht.

| Element | Inhalt |
| --- | --- |
| Diagramme | mit matplotlib gezeichnet (150 dpi) und in HTML und PDF eingebettet. Ab Programmversion 0.14.0 (`--image-format webp`, Standard): im HTML alle Diagramme verlustfrei als WebP (Pillow, Aufwand 4: gleiche Pixel wie das PNG, etwa halbe Größe; Aufwand 6 spart kaum mehr, dauert aber zehnmal so lange). Für das PDF wird die Vorlage ein zweites Mal gefüllt, darin die Wochen-Spektren als SVG mit Schrift als Pfaden, jede Linie je Pixelspalte (11 Zoll × 150 dpi) auf kleinsten und größten Wert ausgedünnt (`diagramme.ausduennen`, gleiches Bild wie die Rastergrafik, Spitzen und Lücken bleiben); im PDF bleiben sie beim Vergrößern scharf. Grund für die Aufteilung: Im HTML ist das SVG größer als WebP (KW 48: 5,5 statt 3,2 MB), im PDF kleiner, weil WeasyPrint Rasterbilder selbst neu mit Flate packt (WebP bringt dort nichts), Vektoren aber übernimmt. KW 48 mit zehn Bändern: HTML 12,0 statt 24,7 MB, PDF 15,5 statt 18,3 MB, Laufzeit ohne KI 155 statt 125 s. `--image-format png` bettet alle Diagramme in HTML und PDF als PNG ein wie bis 0.13.0; das Protokoll nennt das Format (`bildformat`). Verworfen: 256 Farben (Stufen in der Farbskala), JPEG (unscharfe Schrift, kaum kleiner), verlustfreies JPEG 2000 im PDF (dreimal so groß), Flate-Stufe 9 (−2 %), Ghostscript (größer), Wasserfälle in Originalauflösung als SVG (PDF −18 %, HTML größer; die Größe steckt im Messrauschen, nicht in der Pixelzahl) |
| Logo | DARC-Logo auf der ersten Seite oben und verkleinert in der Kopfzeile ab Seite 2 (vor Kurztitel und Bericht-ID); offizielle Logodatei des DARC, Pfad in der Konfiguration (`report.logo`, Default `vorlagen/DARC_Logo.svg`), wird nicht aus dem Internet geladen, sondern in HTML und PDF eingebettet. Die Datei ist nicht im Repository (`.gitignore`); fehlt sie, entsteht der Bericht ohne Logo |
| Kopfzeile (alle Seiten außer der ersten) | links Berichtsname (Kurztitel) und Bericht-ID (UUID), rechts das Kapitel, in dem die Seite liegt (laufende Kopfzeile) |
| Hinweis zur Reproduzierbarkeit | am unteren Rand der ersten Seite über der Fußzeile, kleine Schrift, graue Trennlinie, Überschrift „Hinweis“, nicht blau: „Die Auswertefunktionen dieses Berichts wurden mit Unterstützung künstlicher Intelligenz (KI) entwickelt. Die Auswertung selbst führen ausschließlich versionierte, deterministische Analyseprogramme ohne KI durch: Bei gleicher Softwareversion, gleichen Parametern und gleichen Eingangsdaten liefern sie stets dieselben Ergebnisse. …“ mit Verweis auf Versionen (Abschnitt 5), Parameter (Anhang A) und Prüfsummen (Protokoll); danach: Ergebnisse nicht verifiziert und vorläufig; Berichtsgenerator als privates Projekt des Template Owners, kein offizieller Bestandteil von ENAMS, vom ENAMS-Projektteam weder entwickelt noch geprüft, freigegeben oder betreut; Nutzung ohne Gewähr (MIT-Lizenz); Fragen und Fehlermeldungen über GitHub (Adresse ausgeschrieben, damit sie auch gedruckt lesbar ist) und als QR-Code (Datei `vorlage/fehlermeldung-qr.svg`, einmalig erzeugt, keine Laufzeitabhängigkeit) in der rechten unteren Ecke des Hinweises |
| Fußzeile erste Seite | links: „Vorlage Einsatzbericht ENAMS · Template-Version 0.9.1 · Template Owner: Lucas, DA1EE · erstellt mit ENAMS-Auswertung 0.9.0“; rechts: „Seite 1 von Y“ |
| Fußzeile alle Seiten | rechts „Seite X von Y“ |
| Inhaltsverzeichnis | nach der ersten Seite, alle Kapitel und Unterkapitel mit Seitenzahl; jeder Eintrag ist eine Sprungmarke zum Kapitel; zusätzlich PDF-Lesezeichen |
| Programmversion | Version dieses Auswerteprogramms in Abschnitt 5 (Software) und in der Fußzeile der ersten Seite; Startversion 0.1.0, eine einzige Quelle im Code (`enams.__version__`). 0.2.0: „Merkmal“ statt „Finding“ in Bericht, Protokoll (`merkmale`) und Konfiguration (`merkmale`, alter Abschnitt `findings` wird übernommen). 0.3.0: Änderungshistorie mit Beschreibung je Version (`-m`, `-F` oder Texteditor), neue Version mit `--bericht-id` allein. 0.4.0: Muster-Helfer tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten und dauertraeger (7i); Wetterdaten mit Bewölkung, Luftfeuchte und Sonnenscheindauer. 0.5.0: Abgleich mit der Gerätedatenbank (`python -m enams.abruf`, `--aus-datenbank`), Frequenzachse der Datenbank korrigiert (4a), Betrieb mit Docker (Abb. 2). 0.6.0: je Einsatz im Gerätebuch ein eigener Bericht, der Tag eines Wechsels gehört zu beiden, Tage ohne Einsatz werden nicht ausgewertet, „Bis“ ohne Uhrzeit zählt einschließlich (4d). 0.7.0: Störer-Merkmale werden zu Störbildern zusammengefasst, die Diagramme zeigen Störbilder (7k). 0.8.0: mit `--aus-datenbank` Kalibrierdatum, Gerätesoftware und Umweltdaten aus der Gerätedatenbank im Bericht (4a). 0.8.1: Antennenprüfung mit DCF77 ohne Störbilder (7k). 0.9.0: Tagesdateien des Geräts um die fehlende letzte Stunde aus der Gerätedatenbank ergänzt (`…_ergaenzung.zip`, 4a). 0.10.0: Eingriffe vor Ort aus der Erfassungs-App (JSON) oder der Vorlage (CSV) ins Eingriffsprotokoll (`python -m enams.protokoll import`, `… liste`), im Bericht mit Buchstabe, Ortszeit und gemessener Änderung; Bericht für einen Einsatz aus dem Gerätebuch (`--einsatz`, `--einsaetze`) und für die laufende bzw. die letzten N Wochen (`--wochen`, 4d). 0.11.0: KI-Interpretation im Bericht – Kernaussagen und Interpretation (Abschnitt 7) vom Sprachmodell Claude, jede Zahl und jeder Verweis automatisch geprüft, `--ohne-ki` (7d, KI-Texte). 0.12.0: KI-Interpretation auch mit einem lokalen Modell über Ollama (`language_model.provider` = `ollama`); Eingabe für das Sprachmodell etwa halb so groß (Merkmale nur einmal, kompaktes JSON). 0.13.0: mehrere Sprachmodelle in der Konfiguration (`language_model.models`, `auswahl`, Zugang je Anbieter), Auswahl mit `--modell`, Liste mit `--modelle`; ChatGPT als dritter Anbieter (`openai`); Eingabe für das Sprachmodell mit den negativen Ergebnissen (gelaufene Prüfungen ohne Merkmal); Systemanweisung mit Regeln zu Priorität der Störbilder, Bändern, negativen Ergebnissen („nicht erkannt“ statt „scheidet aus“) und Sprache; Protokoll mit Lade-, Einlese- und Schreibzeit des lokalen Modells. 0.14.0: Diagramme im HTML verlustfrei als WebP statt PNG (gleiche Pixel), im PDF die Wochen-Spektren als Vektorgrafik (SVG, Linien je Pixelspalte ausgedünnt); KW 48: HTML 12,0 statt 24,7 MB, PDF 15,5 statt 18,3 MB; `--bildformat png` für das bisherige Format, Protokoll mit `bildformat`. 0.15.0: Gerätebuch und Eingriffe aus den JSON-Exporten der App „Eingriffsprotokoll und Gerätebuch“ (`enams-logbook/1`, `enams-interventions/1`, Gesamtexport `enams-full/1`) mit Prüfung gegen das JSON-Schema; der Import der ODS-Tabelle entfällt; Ende eines Einsatzes ausschließlich wie in der App; Umfeld des Standorts mit Gültigkeitszeiträumen (4d, 7j). 0.15.1: Gerätebuch im geänderten Format der App ab 0.3.0 (`enams-logbook/1` und `enams-full/1`, `schema_version` 2): Umfeld als sechs feste Angaben am Einsatz, gültig für den ganzen Einsatz, statt Feldkatalog und Werten mit Gültigkeit; Exporte der alten Fassung werden mit der Bitte abgewiesen, neu zu exportieren; im Bericht kein Wechsel des Umfelds mehr innerhalb eines Einsatzes; Protokoll mit `umfeld` als Schlüssel → Wert (4d). 0.16.0: Wetterdaten immer als eigene Datei beim Bericht (`…_Wetter-<Dienst>.json`, Protokoll `wetter.berichtsdatei`, Weboberfläche verlinkt sie); unvollständige Tage (Abdeckung unter `report.complete_day_min_coverage`, Default 1,0 = jede fehlende Messung) als Hinweis in der Executive Summary (nur Gesamtwert), je Tag in Anhang C und im Protokoll (`kennzahlen.unvollstaendige_tage`, mit `laufend` für einen bei der Erstellung noch nicht abgeschlossenen Tag); Helfer wetterbezug 0.2.0 mit Absicherung gegen Zufallsbefunde (7i). 0.17.0: Prüfansicht der Helfer-Ergebnisse (`python -m enams.pruefansicht show`, `list`, `rate`): Messdaten der erkannten Stellen in voller Auflösung aus dem Protokoll eines Berichts, Urteile als Vorkommen mit Bewertung in der Wissensdatenbank (Spalten `bewertet_utc` und `abweichungen` für schlecht abgegrenzte, aber echte Störer), Parameter `review` (7n); Helfer streuung 0.2.0: Zeitbereich nur über die Messungen des Tages statt des ganzen UTC-Tags (7i). 0.18.0: Helfer raster 0.4.0 – Grundraster nach Besetzung statt Bruchteilen, gedeckelte Gewichte starker Einzelträger, Teiler und Vielfache desselben Kamms in einem Merkmal, Kennzahlen Besetzung, Kohärenz und Teiler, auch in der Prüfansicht; Suche über den ganzen Messbereich, Rasterstörer außerhalb der Amateurfunkbänder als nicht relevant (info, kein Störbild, Störbild-Verfahren 0.2.0); Kurzwellen-Rundfunk als bekanntes 5-kHz-Raster (7i, 7n). 0.19.0: Wochen-Spektren aller Bänder im neuen Anhang D, Abschnitt 6 je Band nur mit Wochenvergleich, Glossar in Anhang E (Template-Version 0.18.0). 0.20.0: Anhänge A–E als eigenes Dokument (`…_Anhang.pdf`, `…_Anhang.html`) mit relativen Links zwischen Bericht und Anhang (Template-Version 0.19.0); der Starter liefert Berichtsdateien auch unter `/datei/<Pfad>` aus, damit die Links zwischen den Dokumenten im Browser funktionieren. 0.21.0: Störbilder mit Frequenzbezug rechts als zweite Frequenzachse im Wochenvergleich und in den Bändern je Tag (Striche an Linien, z. B. jede Linie eines Kamms, Klammern über Bereichen; 7b); Helfer raster 0.5.0 mit den beobachteten Linien (`linien_mhz`, 7i) und einem Zwischenspeicher der Treffer je Tagesdatei (`daten/cache`, Konfiguration `cache`, 7i). 0.21.1: der Starter liefert auch den Anhang (`…_Anhang.pdf`, `…_Anhang.html`) aus, bisher „Datei nicht freigegeben“. 0.22.0: Übersicht der Störbilder je Kategorie und Band am Anfang von Abschnitt 6 „Störbilder“ (Template-Version 0.21.0, 7k). 0.23.0: `--interventions` übernimmt vor dem Bericht die Eingriffe aus einem Export der App ins Eingriffsprotokoll (wie `python -m enams.protokoll import`); die Weboberfläche bietet dafür das Feld „Eingriffe“ (Gesamtexport aus dem Gerätebuch, eigener Export oder keiner, 7m). 0.24.0: Eingriffe am selben Gerät mit demselben Buchstaben und tiefgestellter Nummer (a₁, a₂ …), in den Diagrammen zusammengehörige Schaltvorgänge am selben UTC-Tag mit gestrichelter Linie verbunden (7j); Merkmale der Kategorie Rundfunk im Kanalraster in Abschnitt 7.1 und in der KI-Eingabe nur als Anzahl mit Verweis auf Anhang B; Ergebnisse und Bewertung als Abschnitte 3 und 4 vor Methode und Messmittel (Template-Version 0.23.0) 0.25.0: Bänder je Tag (Anhang C) ohne die Störbilder an der zweiten Frequenzachse rechts; der Tagesverlauf nutzt die volle Breite (Template-Version 0.24.0). 0.26.0: Störbild-Tabelle neu gegliedert (Kennzeichen in der Spalte Beschreibung, Beschreibung als Liste aus der Gliederung der Helfer, Zeitbereiche einzeln je Zeile, Frequenzen auf 2 Nachkommastellen); Dauerträger außerhalb der Amateurfunkbänder sind nicht relevant und bilden kein Störbild (dauertraeger 0.3.0); in der Bewertung Merkmale ohne Amateurfunkband grau, mit Hinweis auf Anhang B (Template-Version 0.25.0). 0.27.0: planetarer Kp-Index und Ap des GFZ Potsdam in Abschnitt 6 (Diagramm und Tabelle, Quelle und Lizenz CC BY 4.0), als eigene Datei beim Bericht (`…_Kp-gfz.json`) und im Rohdaten-ZIP, `--kp-file` und Feld in der Weboberfläche für eine neue Version mit denselben Werten, in der KI-Eingabe alle 3-Stunden-Werte (Template-Version 0.26.0). 0.28.0: KI-Eingabe mit den Schaltfenstern der Eingriffe je Merkmal und Störbild (`im_schaltfenster`) und Regel dazu in der Systemanweisung, damit Ereignisse während des eigenen Funkbetriebs diesem zugeordnet werden; Spalte „Tage“ der Merkmale (Abschnitt 7.1, Anhang B, KI-Eingabe) zählt alle Tage, die ein Zeitbereich berührt, statt nur der Anfangstage (ein Merkmal über die ganze Woche hieß bisher „14.12.“ statt „7 Tage“). 0.29.0: Eigener Funkbetrieb als eigene Art von Eingriff (7j): Import von `category_kind` bzw. `kind` der Kategorie aus der App (ab App-Version 0.4.0), Felder `funkbetrieb` und `unsicherheit_min` im Protokoll, Sperrzeiten mit Sicherheitsabstand (Konfiguration `radio_operation`), Messwerte in Sperrzeiten vor der Erkennung ausgeblendet (keine Merkmale, Störbilder und Kennzahlen daraus), ungültige Messungen mit Grund „Funkbetrieb“, Funkbetrieb nicht mehr als Schaltfenster und nicht in der Eingriffswirkung, schraffierte Bereiche in den Diagrammen, KI-Eingabe mit `funkbetrieb` je Eingriff (Template-Version 0.27.0). 0.30.0: Gegenprobe mit der Gerätedatenbank für Zeitversatz und Kalibrierung (4a); Prüfungen ohne Daten oder mit zu kurzem Zeitraum erscheinen als `nicht_geprueft` in KI-Eingabe und Protokoll statt als „kein Befund“; „nicht messbar“ zählt ausgeblendete Messungen nicht mehr mit; überlappende Zeitbereiche zählen bei den ungültigen Messungen einmal; Punkte in Gerätenamen bleiben erhalten (Template-Version 0.27.1). 0.31.0: Diagramme werden auf mehrere Prozesse verteilt gezeichnet (`enams/bericht/parallel.py`, Konfiguration `report.diagram_workers`, Default 6, höchstens so viele wie Prozessorkerne; 1 = nacheinander, ebenso ohne fork, z. B. unter Windows), die Bilder sind unverändert; Helfer raster 0.6.1 rechnet schneller, Ergebnisse unverändert. 0.32.0: Bericht und Anhang entstehen standardmäßig nur als PDF; `--output-format html` oder `both` wählt HTML oder beide Formate (`--html-only` bleibt als Kurzform), ebenso in der Weboberfläche. 0.32.1: Vorkommen in der Wissensdatenbank sind eindeutig über Kategorie, Station, Zeitbereich und Frequenzbereich (Spalte `frequenz`, aus `von_mhz`/`bis_mhz` bzw. `bereiche` der Kennzahlen, auf 100 Hz gerundet); bisher teilten sich Merkmale derselben Kategorie mit gleichen Zeitbereichen, aber verschiedenen Frequenzen (z. B. mehrere Dauerträger mit Tageszeitbereichen, Rundfunkraster) ein Vorkommen, sodass nur das erste gespeichert wurde und ein Urteil zu einem anderen das erste überschrieb. Bestehende Datenbanken werden beim Öffnen umgebaut, Urteile bleiben erhalten (7h, 7n). 0.33.0: Frequenzliste Version 2 mit den Bakenabschnitten und dem Datenstationsabschnitt 3590–3600 kHz des IARU-R1-Bandplans (7h); Dauerträger in Amateurfunkbändern mit zulässiger Nutzung laut Frequenzliste sind Nutzsignale ohne Störbild, breite Signale gelten nicht mehr als Dauerträger (dauertraeger 0.4.0, Template-Version 0.27.3, 7i). 0.34.0: Rasterstörer erhalten seltener einen falschen Abstand und zerfallen seltener in mehrere Merkmale; CB-Funk ist ein Nutzsignal im Kanalraster; ein Rasterstörer nennt eine passende bekannte Quelle, z. B. 100-Mbit-Ethernet, und die Prüfansicht zeichnet die Kammlinien nach der Bezugslinie statt nach dem ungenauen Versatz (raster 0.7.0, 7i). 0.35.0: Dauerträger, die Linien eines Kamms sind, stehen je Kamm in einem Merkmal mit Verweis auf den Rasterstörer und bilden kein eigenes Störbild (dauertraeger 0.5.0, Störbild-Verfahren 0.3.0); die Tabelle der Eingriffe nennt Störer-Merkmale, die zeitgleich mit einem Schaltvorgang beginnen oder enden (eingriffe 0.4.0, Template-Version 0.28.0, 7j). 0.36.0: Ein geschalteter Breitbandstörer muss auch das Rauschen neben dem Band anheben, Funksignale im Band zählen nicht mehr; Perioden im Differenzspektrum nur noch an einem deutlichen Maximum; offene Ereignisse werden nicht mehr durch weit entfernte Flanken verdeckt und enden beim beobachteten allmählichen Rückgang (aenderung 0.4.0, 7i). 0.36.1: Kommt die Ergänzung einer Tagesdatei (4a) erst nach der ersten Auswertung des Tages dazu, sucht der Helfer raster die Kämme neu; bisher fehlten Raster in der ergänzten letzten Stunde (raster 0.7.2, 7i). 0.37.0: Breitbandige Ereignisse fehlen nicht mehr, wenn sie länger als etwa ein Zehntel des Zeitraums dauern (Grenze jetzt etwa 30 %); der Parameter `breitband.occupied_db` entfällt. Endet ein Ereignis an einem anderen Tag, nennt sein Text das Datum (breitband 0.2.0, 7i). 0.38.0: Beginnt oder endet der Einsatz innerhalb des Zeitraums, wertet der Bericht nur seine Messungen aus; am Tag eines Umzugs erscheinen die Messungen vom anderen Standort nicht mehr als Ereignis, fehlende Zeit außerhalb des Einsatzes nicht als Lücke (4d, luecken 0.1.2, Template-Version 0.29.0). Ein Bericht, in dem kein Störbild eine Priorität hat, bricht nicht mehr ab. Ob der Pegel an einem angebrochenen Tag ungewöhnlich stark schwankt, entscheidet der Vergleich mit denselben Uhrzeiten der anderen Tage statt mit ganzen Tagen; zusätzlich werden Abschnitte von 8 h geprüft, auch über Mitternacht (streuung 0.3.0, 7i). Unruhe, die auf 160 bis 40 m fast nur bei Dunkelheit auftritt, steht nur noch im Anhang. 0.39.0: Ein dauerhafter Pegelsprung zählt mit der ganzen Zeit, in der der Pegel höher lag (sinkt er, ist das die Zeit davor), statt nur mit der Messung an der Stufe; seine Priorität war dadurch fast immer 0. Der Zeitpunkt der Stufe ist genauer, und ein Pegel, der weniger als 24 h anhält, gilt nicht mehr als dauerhafte Stufe (sprung 0.3.0, 7i). 0.40.0: Die Priorität eines Störbilds entsteht nur noch aus vergleichbaren Messungen ohne das Störbild (kurz davor und danach oder zur selben Uhrzeit an anderen Tagen). Fehlen sie für mehr als die Hälfte seiner Dauer, bleibt sie offen; bisher bekamen fast immer aktive Störer aus wenigen Messungen zu anderen Tageszeiten oft die höchste Priorität. Die Executive Summary zeigt dauernd oder lange aktive Störbilder als eigene Gruppe mit ihrer Höhe über dem Rauschboden. Tage mit zu wenigen Messungen zählen bei Kanten, Neigung und Tagesgang weder als aktiv noch als ruhig (stoerbilder 0.4.0, 7k; kanten 0.2.0, breitband 0.3.0, tagesgang 0.2.0, 7i). 0.41.0: Ein dauerhafter Pegelsprung zählt nur noch, wenn sich auch das Rauschen neben dem Band ändert. Funkbetrieb im Band, etwa ein Contest über ein Wochenende, erscheint nicht mehr als Störer (sprung 0.4.0, 7i). 0.42.0: Ob sich der Rauschpegel durch einen Eingriff ändert, misst der Bericht jetzt auch über Mitternacht und mit Abstand bei unsicherer Uhrzeit. Statt der festen Schwelle von 3 dB zählt, ob sich dasselbe Band ohne Eingriff nur selten so stark ändert. Die Wirkung eines Eingriffs ist kein Störer mehr: Sie bildet kein Störbild und zählt nicht in der Kurzfassung (eingriffe 0.5.0, Template-Version 0.31.0, 7j). 0.43.0: Regen, Sonnenschein und Wind stehen in der Stunde, für die sie gelten; bisher lagen sie eine Stunde zu spät. Dadurch erkennt der Bericht, wenn kurze Schauer oder Wind den Pegel anheben, und die Tageswerte in der Wettertabelle ändern sich leicht (wetterbezug 0.3.0, 7d). 0.44.0: Gewitter kommen jetzt aus den Wettermeldungen der Flughäfen im Umkreis von 100 km. Bisher suchte das Programm sie in den Wetterdaten, die sie nicht enthalten; die Spalte „Gewitter“ der Wettertabelle blieb deshalb immer leer. Ein breitbandiges Ereignis nennt Gewitter, die währenddessen in der Umgebung gemeldet wurden. Neue Datei `…_Gewitter-iem.json`, neue Option `--thunderstorm-file`, neuer Konfigurationsabschnitt `thunderstorm` (breitband 0.4.0, Template-Version 0.32.0, 7d). 0.45.0: Anhang B nennt jetzt alle Dauerträger in Amateurfunkbändern und zählt die übrigen vollständig. Bisher fehlten Linien in gleichem Abstand ohne Hinweis; welche, hing vom Zeitraum ab. Linien eines nachgewiesenen Kamms stehen weiter in einem gemeinsamen Merkmal, jetzt vollständig und nach Bändern geordnet. Die Zahl der eigenen Störer-Kandidaten ändert sich kaum (dauertraeger 0.6.0, raster 0.7.3, 7i). 0.46.0: Schalten Linien im Langwellenbereich gemeinsam, nennt der Bericht ihre Grundfrequenz nur noch mit Beleg, als gesichert oder als möglich. Bisher stand sie auch bei zufälligen Linien fast immer dabei. Der Frequenzbereich umfasst nur noch die Linien und die Bänder mit Nachweis, nicht mehr alles dazwischen (linien 0.3.0, 7i). 0.47.0: Wiederkehrende Störer zu festen Uhrzeiten findet der Bericht jetzt auch über Mitternacht und bei mehr als 12 h Dauer. Er prüft sie an jedem einzelnen Tag und erkennt dadurch auch Quellen, die nicht auf die Minute pünktlich schalten, z. B. den abendlichen Störer auf 80 m in Bayreuth. Als aktiv gelten nur noch die Tage, an denen der Pegel zu dieser Uhrzeit höher lag. Auf Photovoltaik weist der Bericht nur noch hin, wenn der Zusammenhang mit dem Sonnenschein kaum Zufall sein kann (tagesgang 0.3.0, wetterbezug 0.3.1, 7i). 0.48.0: Ein Störbild vereint Kämme nur noch, wenn sie denselben Linienabstand haben oder gleichzeitig auftreten. Bisher genügte ein ähnlicher Frequenzbereich, deshalb standen fast alle Kämme eines Berichts in wenigen Störbildern. Auf den gleichen, doppelten oder halben Abstand in einem anderen Störbild weist der Bericht hin. Kämme, die den Rauschboden nicht messbar anheben, stehen in einer Sammelzeile, in den Diagrammen unter Σ, und nicht mehr in der Rangfolge (Verfahren `stoerbilder` 0.5.0, Template-Version 0.33.0, 7k). 0.49.0: Störbilder, die den Rauschboden nicht messbar anheben (unter 1 dB), haben jetzt in allen Kategorien keine Priorität mehr, nicht nur Kämme. Bisher kamen sie bei langer Dauer trotzdem auf vordere Ränge der Executive Summary. Die Störbild-Tabelle zeigt bei ihnen die Höhe der Linien (Verfahren `stoerbilder` 0.6.0, Template-Version 0.34.0, 7k). 0.50.0: Finden zwei Helfer denselben Störer, zählt er nur noch einmal. Das zweite Merkmal verweist auf das erste und gehört zu dessen Störbild, z. B. ein breitbandiges Ereignis oder ein tägliches Zeitfenster zu einem geschalteten Breitbandstörer. Bisher zählten beide, und der abendliche Störer auf 80 m stand in KW 48 zweimal auf den vorderen Rängen. Der Hinweis auf gleichen, doppelten oder halben Abstand gilt jetzt auch für Linien im Langwellenbereich (Verfahren `stoerbilder` 0.7.0, Template-Version 0.35.0, 7k). 0.51.0: Kategorien, für die die Daten nicht reichen, gelten nicht mehr als „ohne Befund“. Jeder Helfer meldet das selbst mit Grund, und der Bericht nennt es (Template-Version 0.36.0, 4a, 7f). Was aenderung und sprung nach dem Vergleich mit dem Rauschen neben dem Band verwerfen, steht im Protokoll. `wochengang.min_weekend_days` entfällt. 0.51.1: Gemeinsame Funktionen für Messreihen stehen nur noch an einer Stelle (7i); ein doppelter Messzeitpunkt bricht die Auswertung nicht mehr ab. 0.51.2: Texte der Merkmale in einem eigenen Modul, steuernde Angaben als feste Felder (7i); die Ergebnisse sind unverändert. 0.51.3: Welcher Helfer eine Kategorie prüft, steht nur noch beim Helfer, und jeder Helfer läuft je Bericht einmal (7h); die Ergebnisse sind unverändert. 0.52.0: Bericht, Kommandozeile der Helfer und Abbildungsskripte bauen den Kontext an einer Stelle. Ein Helfer findet einzeln aufgerufen dieselben Merkmale wie im Bericht (7i); neue Optionen `--deployment`, `--equipment-log`, `--intervention-log`, `--station`, `--thunderstorm-file`, `--fetch-weather` und `--check-database`. Berichte sind unverändert. 0.53.0: Jeder Konfigurationswert hat nur noch eine Quelle (7i, „Parameter und Frequenzen“). Bekannte Sender und Rundfunkbänder stehen nur in der Frequenzliste; `raster.known`, `linien.known_khz` und `broadcast_khz` entfallen. Die Toleranzen der Kammlinien und acht Grenzwerte der Störbilder sind einstellbar. Protokoll, JSON der Helfer und Rohdaten-ZIP nennen bzw. enthalten die Frequenzliste. Die Ergebnisse sind unverändert. 0.54.0: Der gemeinsame Teil aller Helfer hat als „Grundlagen“ eine eigene Version (7i). Sie steht in Abschnitt 5, im Protokoll und im JSON der Helfer, und die Versions-Prüfung verlangt bei Änderungen eine neue. Die Ergebnisse sind unverändert. |
| Template-Version | Startversion 0.1.0, steht in den Metadaten der Vorlage; ändert sich nur, wenn sich die Vorlage ändert. 0.2.0: Formularfelder Ziel, Autor:innen, Auftraggeber, Herkunft und Zustand des Messobjekts sowie Verfahrensanweisung entfernt. 0.3.0: Abschnitt 5.1 zeigt nur noch Merkmale, die keine Störer sind; alle Merkmale stehen in Anhang B. 0.4.0: Marker der Merkmale in den Wochen-Spektren; Anhang C mit Tages-Wasserfällen über den gesamten Messbereich; Hinweis zur Reproduzierbarkeit auf der ersten Seite; Wettertabelle in Abschnitt 4. 0.5.0: Anhang D Glossar, Begriffe im Text mit Sprungmarke zum Glossar (HTML: Erklärung beim Darüberfahren); „Merkmal“ statt „Finding“; Eingriffe mit Kleinbuchstaben, Hinweis dazu in Abschnitt 4.2. 0.6.0: Änderungshistorie in Abschnitt 8 mit allen Versionen (Erstellzeit, Software, Beschreibung), Glossarbegriff „Änderungshistorie“. 0.7.0: Abschnitt „Störbilder“ statt „Störer“ in Abschnitt 6 mit Priorität (Dauer × Erhöhung) und Kategoriefarben, Störer-Merkmale nach Störbild in Anhang B.1, die fünf wichtigsten Störbilder in der Zusammenfassung, Großbuchstaben der Störbilder in den Diagrammen (Farbe der Kategorie) statt der Nummern der Störer-Merkmale, Spalte Störbild in Anhang B, Zeitbereiche der ungültigen Messungen in 5.2, Verfahren in Abschnitt 5, Parameter in Anhang A, Glossarbegriffe „Störbild“ und „Priorität“. 0.8.0: Kalibrierstatus und Gerätesoftware (Abschnitt 3) sowie Tabelle der Umweltdaten (Abschnitt 4) aus der Gerätedatenbank; ohne Datenbank der Grund statt „im CSV-Modus nicht verfügbar“. 0.8.1: Abbildung 1 (DCF77) ohne Störbilder, Bildunterschrift angepasst; Tabelle der Störbilder in Abschnitt 6 nach Störbild statt nach Priorität sortiert. 0.9.0: Abschnitt 5 nennt die aus der Gerätedatenbank ergänzten Messungen, Rohdaten-Inhalt mit Ergänzungsdateien. 0.9.1: DARC-Logo verkleinert in der Kopfzeile ab Seite 2. 0.10.0: Abbildung der Störbild-Kategorien im Zeitverlauf je Band in Abschnitt 6. 0.11.0: Tabelle der Eingriffe in Abschnitt 4.2 mit Zeitpunkt in UTC und Ortszeit, Notiz und gemessener Änderung je Band (Merkmalsnummer); Spalten Ende und Ort entfallen. 0.12.0: Anhang C zeigt je Tag zusätzlich die Bänder des Berichts übereinander über derselben Zeitachse. 0.13.0: Spalte Person in der Tabelle der Eingriffe (4.2) entfällt. 0.14.0: KI-Texte – Kernaussagen als Liste in der Zusammenfassung, Interpretation in Abschnitt 7, jeweils mit Verweisen (Merkmal, Störbild, Abschnitt) als Sprungmarke; Sprachmodell in Abschnitt 3 (Erläuterung und Software); Zeilen in Anhang B mit Sprungmarke je Merkmal (`#merkmal-<Nr>`). 0.14.1: Abschnitt 3 nennt zum Sprachmodell den Anbieter („Anthropic, Cloud“ bzw. „lokal, Ollama“). 0.14.2: Anhang A nennt die Parameter mit ihren englischen Namen aus der Konfiguration (`findings.…`, `interference_patterns.…`). 0.15.0: Abschnitt 2 mit dem Umfeld des Standorts laut Gerätebuch (alle Felder, Wechsel im Berichtszeitraum) und dem Stand des Exports; durchführende Person nur noch aus dem Formular; Formularfeld `verantwortlich` und die verantwortliche Person auf der Titelseite entfallen. 0.16.0: „Executive Summary“ statt „Zusammenfassung“, auf Seite 2 vor dem Inhaltsverzeichnis und höchstens eine Seite lang (im PDF bei Bedarf kompakter gesetzt); ohne DCF77-Antennenprüfung; Datenabdeckung und Einordnung je eine Zeile; Störbilder kompakt (eine Zeile je Störbild); Median je Band transponiert (Bänder als Spalten, Zeilen Tag, Nacht, Gesamt) mit Zellfarbe auf der Farbskala der Wasserfalldiagramme und Legende. 0.16.1: Im Fließtext stehen negative Werte in dB über Rural ohne Vorzeichen als „… dB unter Rural“ (Einordnung in der Executive Summary und in Abschnitt 7, Glossar); Tabellen behalten das Vorzeichen. 0.17.0: Hinweiskasten „Unvollständige Tage“ in der Executive Summary (Zahl der Tage mit fehlenden Messungen und zusammen vorhandene von erwarteten Messungen an diesen Tagen, ohne Aufstellung je Tag; Hinweis auf einen noch laufenden Tag), Vermerk in der Zeile Datenabdeckung und in den Bildunterschriften von Anhang C; Abschnitt 4 nennt die Wetterdatei des Berichts statt des Rohdaten-ZIPs. 0.18.0: Wochen-Spektren aller Bänder im neuen Anhang D (je Band D.n mit Eintrag im Inhaltsverzeichnis und Verweis zurück auf den Wochenvergleich); Abschnitt 6 zeigt je Band nur noch den Wochenvergleich mit Verweis auf Anhang D; das Glossar wird Anhang E. 0.19.0: Anhänge A–E in einem eigenen Dokument (Vorlage `anhang.html.j2`, Dateien `…_Anhang.pdf` und `…_Anhang.html`) mit Titel, Bezug zum Bericht und eigenem Inhaltsverzeichnis; der Bericht verweist darauf im Inhaltsverzeichnis und in Abschnitt 8 (Dateiname, SHA-256), Merkmals-, Anhang- und Glossarverweise führen als relative Links dorthin; gemeinsame Makros in `makros.html.j2`. 0.20.0: Bildunterschriften des Wochenvergleichs und von Anhang C erklären die Störbilder an der zweiten Frequenzachse rechts. 0.21.0: Übersichtstabelle am Anfang von Abschnitt 6 „Störbilder“: Zeilen Störer-Kategorien, Spalten Bänder des Berichts, je Zelle Zahl der Störbilder und der Störer-Merkmale. 0.22.0: Zeile Speicherort in Abschnitt 8 (Archivierung) und Formularfeld `speicherort` entfallen. 0.22.1: Hinweis auf der ersten Seite ergänzt – Ergebnisse nicht verifiziert und vorläufig, Berichtsgenerator als privates Projekt (Template Owner) und kein offizieller Bestandteil von ENAMS, Nutzung ohne Gewähr, Fehlermeldungen über GitHub mit ausgeschriebener Adresse und QR-Code. 0.23.0: Neue Reihenfolge der Abschnitte: 3. Ergebnisse und 4. Bewertung vor 5. Methode und Messmittel, 6. Messbedingungen und Durchführung (Eingriffe 6.2, DCF77 6.1) und 7. Daten und Auswertung (Merkmale 7.1, ungültige Messungen 7.2), alle Verweise, Glossar und KI-Abschnittsliste angepasst; Abschnitt 7.1 nennt die Merkmale der Kategorie Rundfunk im Kanalraster nur als Anzahl mit Verweis auf Anhang B; Eingriffe am selben Gerät mit tiefgestellter Nummer, Erläuterung der gestrichelten Linien in 6.2 0.24.0: Bänder je Tag in Anhang C ohne Störbilder an der zweiten Frequenzachse; die Erläuterung verweist für deren Frequenzen auf die Wochenvergleiche in Abschnitt 3. 0.25.0: Störbild-Tabelle mit den Spalten „Störbild, Kategorie und Beschreibung“ (Beschreibung als Liste), „Merkmal-Nr. und Grundlage“, Zeitbereiche einzeln je Zeile ohne Umbruch (Datum nur beim ersten Bereich eines Tages, Uhrzeiten untereinander), Frequenz auf 2 Nachkommastellen je Bereich eine Zeile, schmalere Spalte Priorität; Erläuterung, dass Rasterstörer und Dauerträger außerhalb der Amateurfunkbänder kein Störbild bilden; Bewertung mit Hinweis, welche Merkmale aufgeführt sind, und Merkmalen ohne Amateurfunkband in Grau. 0.26.0: Abschnitt 6 mit „Geomagnetische Aktivität (Kp-Index)“: Balkendiagramm (Abbildung 1; DCF77 wird Abbildung 2), Tabelle je Tag mit acht Kp-Werten, Maximum und Ap, Quelle, Lizenz CC BY 4.0 mit Link, Zitate mit DOI und Hinweis zur Aufbereitung; ohne Daten ein Hinweistext; Glossarbegriff „Kp-Index“. 0.27.0: In 6.2 Funkbetrieb in der Tabelle der Eingriffe als Gerät „Funkbetrieb“ mit Wirkung „nicht bewertet (Funkbetrieb)“ und neuer Unterabschnitt „Eigener Funkbetrieb“ mit den Sperrzeiten (Zeitraum, Gerät, Eingriffe, Zahl ausgeblendeter Messungen, Hinweis); 7.2 nennt Funkbetrieb als Grund ungültiger Messungen. 0.27.1: Erläuterung zu „nicht messbar“ in 6.2 nennt auswertbare Messungen ohne Zeiten mit Funkbetrieb. 0.27.2: Abschnitt 8 nennt nur die Dateiformate, die erzeugt wurden. 0.27.3: Erläuterung der Störbilder nennt auch Dauerträger mit zulässiger Nutzung laut Frequenzliste (Bake, Datenstation) als Merkmale ohne Störbild. 0.28.0: Tabelle der Eingriffe in 6.2 mit den zeitgleichen Störer-Merkmalen und dem Zusatz „Schaltpaar“. 0.29.0: Berichtszeitraum auf Titelseite, in 6 und im Anhang auf die Minute, mit Zusatz, wenn der Einsatz darin beginnt oder endet; Executive Summary nennt den Beginn des Einsatzes mit Uhrzeit; Abschnitt 7 nennt die Zahl der Messungen außerhalb des Einsatzes, die Bildunterschriften weisen auf die leere Zeit hin. Die Erläuterung der Störbilder und Anhang B nennen Unruhe, die auf 160 bis 40 m fast nur bei Dunkelheit auftritt, als Merkmal ohne Störbild. 0.30.0: Executive Summary mit der Gruppe „Dauernd oder lange aktiv, Priorität offen“ (Anteil der Messungen und Höhe); in der Störbild-Tabelle „offen“ mit Dauer und Höhe, darüber eine Erläuterung, wenn es solche Störbilder gibt; Abschnitt 7 und Glossar beschreiben Ruhepegel und Höhe. Die Kopfzeile der Störbild-Tabelle steht im PDF nicht mehr allein am Seitenende. 0.31.0: Die Tabelle der Eingriffe (6.2) nennt auffällige Änderungen des Rauschpegels statt aller ab 3 dB. Darunter steht, ab wie viel dB jedes Band auffällig ist und an wie vielen Zeitpunkten das auch ohne Eingriff vorkommt. Abschnitt 7.1 enthält die Wirkung von Eingriffen nicht und verweist dafür auf 6.2. 0.32.0: Abschnitt 6 mit „Gewitter in der Umgebung“ (Stunden, Zeiten, nächster meldender Flughafen, Grenzen, Quelle). Die Spalte „Gewitter“ der Wettertabelle zählt die Meldungen der Flughäfen: „0 h“ heißt geprüft und keines gemeldet, „–“ nicht geprüft. Glossar mit METAR. 0.33.0: Die Störbild-Tabelle endet mit einer Sammelzeile der Kämme ohne messbare Erhöhung, je Kamm eine kurze Zeile mit Abstand, Bändern, Dauer, Tagen, Höhe und Hinweis; ein Absatz über der Tabelle erklärt sie. Executive Summary mit der Zahl dieser Kämme und der größten Höhe ihrer Linien, sie stehen nicht in der Rangfolge. Bildunterschriften und Anhang B und D erklären das Kennzeichen Σ. Abschnitt 7 beschreibt die Regel für Kämme, Glossar mit „Kamm“. 0.34.0: Störbilder ohne messbare Erhöhung haben in der Störbild-Tabelle „–“ statt einer Priorität, darunter Dauer, Erhöhung und, falls es Linien sind, deren Höhe. Die Fußnote der Executive Summary nennt sie. Der Absatz über der Tabelle, Abschnitt 7 und das Glossar erklären die Regel für alle Kategorien. 0.35.0: Die Executive Summary nennt neben der Zahl der Störer-Merkmale die der Doppelmeldungen, die nicht mitzählen. In der Störbild-Tabelle steht unter Grundlage „doppelt gemeldet“ mit den Merkmalsnummern, die Beschreibung beginnt mit dem Merkmal, das zählt. Der Absatz über der Tabelle, Abschnitt 7 und das Glossar erklären Doppelmeldungen. 0.36.0: Abschnitt 7.1 mit der Tabelle „Nicht geprüfte Kategorien“ samt Gründen, Hinweis darauf unter „Einschränkungen und Auffälligkeiten“. 0.36.1: Der Satz zum Rohdaten-ZIP nennt die Frequenzliste. 0.37.0: Abschnitt 5 nennt unter Software die Version der Grundlagen. |

- Technik: HTML-Vorlage mit CSS Paged Media, umgewandelt mit WeasyPrint. WeasyPrint beherrscht laufende Kopfzeilen mit dem aktuellen Kapitel (string-set), „Seite X von Y“ (counter(page), counter(pages)), Seitenzahlen im Inhaltsverzeichnis (target-counter), interne Links und PDF-Lesezeichen; dieselbe Vorlage dient als Vorschau im Web.
- Das Nutzungsrecht am DARC-Logo liegt beim DARC; die Logodatei wird vom Template Owner bereitgestellt.
- Sprachmodell: Cloud-Modell über eine Schnittstelle, Anbieter und Modell in der Konfiguration austauschbar (umgesetzt: Anthropic mit Claude Opus 5.5 und lokale Modelle über Ollama; siehe KI-Texte). Ist das Modell nicht erreichbar, entsteht der Bericht trotzdem: ohne KI-Texte, stattdessen der Hinweis „Interpretation nicht verfügbar“ (Herkunft System, schwarz).
- Berichtszeitraum: frei wählbar, vorbelegt mit dem Zeitraum des Einsatzes (laufender Einsatz: bis zur letzten Messung). Automatischer Bericht jeden Montag für die Vorwoche (Montag 00:00 bis Sonntag 24:00 UTC) für jeden Einsatz mit Messungen in dieser Woche, begrenzt auf die Einsatzgrenzen; Startzeit des Laufs in der Konfiguration.
- Umfang: Bänder für den Bericht auswählbar, Standard 160 bis 10 m; je Band und Woche das Wochen-Spektrendiagramm (7c), seit Template-Version 0.18.0 in Anhang D „Wochen-Spektren“, seit 0.19.0 im Anhang-Dokument (D.1, D.2 … in der Reihenfolge der Bandabschnitte in Abschnitt 3, die auf ihr Diagramm verweisen; im PDF als Vektorgrafik); die Tagesspektren für 00, 06, 12 und 18 UTC und für auffällige Zeitpunkte (Merkmale und Messungen über dem Abweichungs-Schwellwert) stehen im Anhang des PDFs nach Abschnitt 8, geordnet nach Band und Tag, mit Eintrag im Inhaltsverzeichnis.
- Sprache: Deutsch; alle festen Texte der Vorlage liegen als Textbausteine mit Schlüssel vor, damit später eine Übersetzung (z. B. Englisch) möglich ist.
- Glossar (Anhang E, seit Template-Version 0.19.0 im Anhang-Dokument; bis 0.17.0 Anhang D): Begriffe und Erklärungen in `enams/bericht/vorlage/glossar.yaml` (je Eintrag `begriff`, `erklaerung` und optional `formen`, weitere Schreibweisen wie Plural oder Genitiv); als Teil der Vorlage erhöht jede Änderung die Template-Version. Das Programm sortiert alphabetisch (Umlaute wie ihr Grundbuchstabe) und prüft die Einträge. Aufgenommen werden nur Begriffe, die der Bericht verwendet, und nur Erklärungen ohne Messwerte des Einsatzes. Kommt ein neuer Fachbegriff in den Bericht, gehört er ins Glossar.
  - **Verlinkung** (`enams/bericht/glossar.py`): Nach dem Rendern setzt das Programm um das erste Vorkommen jedes Begriffs je Abschnitt eine Sprungmarke zur Erklärung (`#begriff-…`, z. B. `#begriff-db-ueber-rural`); gesucht wird groß-/kleinschreibungsgenau und nur als ganzes Wort. Ausgenommen sind Überschriften, Tabellenköpfe, Inhaltsverzeichnis, vorhandene Links, Dateinamen und Prüfsummen (`.mono`) und das Glossar selbst.
  - **Darstellung:** gepunktet unterstrichen in der Farbe des umgebenden Texts, bewusst nicht blau (Blau = KI-Text). Im PDF ist der Begriff eine Sprungmarke; in der HTML-Fassung erscheint die Erklärung zusätzlich beim Darüberfahren mit der Maus oder bei Tastaturfokus (Attribut `data-erklaerung`, CSS nur für den Bildschirm).
- **Änderungshistorie** (Abschnitt 8, `enams/bericht/historie.py`), angelehnt an einen git commit:
  - Jede Version trägt die vollständige Historie im Protokoll (`historie`): je Version Nummer, Erstellzeit (UTC), Programm- und Template-Version und die Beschreibung der Änderung. Eine neue Version übernimmt die Einträge ihrer Vorgängerin aus deren Protokoll und ergänzt einen eigenen; der Bericht zeigt alle Einträge, die aktuelle Version hervorgehoben. Das Protokoll wird erst nach HTML und PDF geschrieben; liegt es vor, ist die Version fertig.
  - Neue Version: `python -m enams.bericht --report-id <ID> -m "…"`. Gesucht wird die höchste vorhandene Version im Ausgabeordner, die neue ist die nächste; Zeitraum und Bänder werden übernommen, wenn sie nicht angegeben sind (abweichender Zeitraum: Hinweis). Liegt die Vorgängerin woanders: `--predecessor <Protokoll.json>`. Eine schon vorhandene Version oder eine Lücke (z. B. v4 ohne v3) bricht ab.
  - Beschreibung: `-m` (mehrfach = Absätze), `-F <Datei>` oder Formularfeld `aenderungsnotiz`. Fehlt sie bei Version > 1, öffnet sich vor dem Erzeugen ein Texteditor (`ENAMS_EDITOR`, `VISUAL`, `EDITOR`, sonst nano bzw. vi; z. B. `ENAMS_EDITOR="code --wait"`) mit einer Vorlage, die Bericht-ID, neue Version und die bisherige Historie als Kommentar (`#`) zeigt. Kommentarzeilen werden entfernt; bleibt nichts übrig, wird der Bericht nicht erzeugt. Erste Zeile = kurze Zusammenfassung, nach einer Leerzeile Einzelheiten; Zeilenumbrüche bleiben im Bericht erhalten. Version 1 ohne Beschreibung: „Ersterstellung“.
  - Protokolle aus der Zeit vor der Änderungshistorie ergeben einen rekonstruierten Eintrag („nicht dokumentiert“).

**Abbildung 8 – Ablauf der Berichtserzeugung.** Der Bericht entsteht auch dann, wenn einer der Dienste für Wetter, Kp-Index, Gewitter oder Interpretation ausfällt; an seiner Stelle steht dann ein fester Hinweistext.

```plantuml
@startuml berichtserzeugung
title Abbildung 8 – Ablauf der Berichtserzeugung
actor "Nutzer oder Zeitplan" as u
participant "Berichtsmodul" as b
participant "Datenzugriff" as d
participant "Analysekern" as k
participant "Wetterdienst" as w
participant "GFZ (Kp-Index)" as g
participant "IEM (Flughäfen)" as i
participant "Sprachmodell" as l
participant "WeasyPrint" as p

u -> b : Zeitraum (vorbelegt: Einsatz bzw. Vorwoche)
b -> d : Messungen, Kalibrierung, Gerätebuch
d --> b : Spektren, Messzeit aus M_Times
b -> w : Wetter für Einsatzkoordinaten\n(fehlen sie: Baunatal, deutlich markiert)
alt Daten verfügbar
  w --> b : stündliche Werte
else keine Daten
  b -> b : Textblock "Wetterdaten konnten\nnicht automatisch bestimmt werden."
end
b -> g : Kp und Ap für den Zeitraum\n(ohne Koordinaten)
alt Daten verfügbar
  g --> b : 3-Stunden-Werte, Tageswerte
else keine Daten
  b -> b : Textblock "Der Kp-Index konnte\nnicht automatisch bestimmt werden."
end
b -> i : Flughäfen des Landes, ihre Meldungen\nim Zeitraum (ohne Koordinaten)
alt Daten verfügbar
  i --> b : Wettermeldungen
  b -> b : Abstände berechnen, Stunden\nmit Gewitter im Umkreis
else keine Daten
  b -> b : Textblock "Ob es in der Umgebung Gewitter gab,\nkonnte nicht automatisch geprüft werden."
end
b -> k : Auswertung, auch mit Wetter und Gewittern
k --> b : Kennzahlen, Merkmale, Diagramme
b -> l : nur Kennzahlen und Merkmale
alt erreichbar
  l --> b : Kernaussagen und Bewertung
  b -> b : Zahlen gegen Kennzahlen prüfen
else nicht erreichbar
  b -> b : Hinweis "Interpretation nicht verfügbar"
end
b -> p : HTML-Vorlage "Einsatzbericht ENAMS"
p --> b : PDF
opt Bericht auf Knopfdruck (automatisch: kein ZIP)
  b -> b : Rohdaten-ZIP aus der Datenbank, SHA-256
end
b --> u : PDF (und ZIP), Dateinamen mit Datum
@enduml
```

## 7h. Wissensdatenbank: Kategorien von Störern und Merkmalen

Ein Merkmal beschreibt ein einzelnes Ereignis (wann, wo). Die Wissensdatenbank sammelt darüber hinaus **Kategorien**: wiederkehrende Arten von Störern und Auffälligkeiten mit ihrer Beschreibung, dem Verfahren ihrer Erkennung und den Erfahrungen aus allen früheren Berichten. Spätere Berichte und die KI-Interpretation greifen darauf zurück.

| Teil | Inhalt | Ablage |
| --- | --- | --- |
| Katalog | je Kategorie eine Datei: Schlagwort, KI-taugliche Beschreibung, Merkmale, Ursachen, Abgrenzung, Maßnahmen, Verfahren der Erkennung, Beispiele, Version | `wissen/kategorien/<schluessel>.yaml` im Repository, über Git versioniert und reviewbar |
| Vorkommen | jedes gefundene Vorkommen: Kategorie, Station, Zeitbereich, Frequenzbereich, Schwere, Bericht-ID, Bewertung (offen / bestätigt / verworfen), Notiz | SQLite `daten/wissen.sqlite` im Datenvolume, nicht im Repository (enthält Standortbezug) |
| Frequenzliste | zugewiesene Bereiche und bekannte Frequenzen mit Funkdienst und Bewertung, gegen die der Helfer dauertraeger jede Linie prüft (7i); ab Version 2 (24.12.2026) auch die Abschnitte des IARU-R1-Bandplans mit Dauersendungen (Bakenabschnitte; Datenstationen nur 3590–3600 kHz, wo eine nachgewiesen ist), bewusst ohne die übrigen Abschnitte für Datenstationen und für alle Betriebsarten, damit örtliche Störer dort Kandidaten bleiben; ab Version 3 (26.12.2026) die einzige Stelle für bekannte Frequenzen, mit den Abschnitten `broadcast_bands` (Rundfunkbänder), `transmitters` (Sender im Langwellenbereich) und `entries` (Einträge zur Bewertung der Linien). Feste Kanalraster stehen beim Bereich (`spacing_khz`, `offset_khz`) | `wissen/frequenzliste.yaml` im Repository, Pfad in `knowledge.frequency_list` |

**Frequenzliste.** Eine zentrale Liste für alle Einsätze, gepflegt aus den Linien der Berichte, die (noch) keinen Eintrag haben. Felder je Eintrag (Schlüssel englisch, Texte deutsch): `from_khz`, `to_khz` (Bereich, Grenzen eingeschlossen), `label` (kurz, steht im Berichtstext), `service` (Funkdienst oder Nutzung), `assessment` (`allowed` = zulässige Nutzung, `suspicious` = auffällig, z. B. bekannter Bereich für Piratensender), dazu optional `note`, `source` (z. B. FreqV) und `observed_khz` (Linien aus Berichten, die zum Eintrag geführt haben). Bereiche dürfen sich überlappen: Ein Kanal oder Teilbereich präzisiert eine breite Zuweisung, zugeordnet wird der schmalste Eintrag zuerst. Das Programm prüft die Datei beim Laden (Pflichtfelder, `from_khz` ≤ `to_khz`, Bewertung). Stand 14.12.2026: 12 Einträge (Seefunk, Flugfunk, fester Funkdienst, ISM 13,56 und 27,12 MHz, CB-Funk, Zeitzeichen, Piratensender 6925–6950 kHz) aus den Linien der Berichte für Station 332.

**Felder eines Katalogeintrags**

| Feld | Zweck |
| --- | --- |
| `schluessel`, `titel` | Schlagwort, z. B. `KEINE_MESSDATEN` / „Keine Messdaten (Ausfall)“ |
| `art` | datenqualitaet, geraet, referenz, konfiguration, stoerer, nutzsignal oder eingriff (Wirkung einer eigenen Schalthandlung, weder Störer noch Befund der Plausibilitätsprüfung; seit Programmversion 0.42.0) |
| `schwere_default` | info, warnung oder fehler |
| `beschreibung` | Fließtext für Mensch und KI: was es ist, woran man es erkennt, was es für die Bewertung bedeutet |
| `merkmale`, `ursachen`, `massnahmen` | Listen in kurzen Sätzen |
| `abgrenzung` | Verweise auf ähnliche Kategorien mit dem Unterschied |
| `erkennung` | `funktion` (Python-Pfad), `status` (umgesetzt / geplant), `verfahren` (Plan für geplante Funktionen), `parameter` (Konfigurationsschlüssel), `liefert` (Kennzahlen) |
| `beispiele` | bekannte Vorkommen als Orientierung |
| `farbe` | nur Art stoerer, Pflicht: Farbe der Störbilder dieser Kategorie in Tabellen und Diagrammen (`#rrggbb`, je Kategorie verschieden, 7k) |
| `version`, `geaendert` | Änderungsstand des Eintrags |

**Katalog (27 Kategorien, Stand 05.12.2026)**

| Schlüssel | Art | Erkennung |
| --- | --- | --- |
| KEINE\_MESSDATEN | datenqualitaet | umgesetzt |
| SYSTEMATISCHE\_LUECKE | datenqualitaet | umgesetzt |
| ZEITVERSATZ\_MSTART | datenqualitaet | umgesetzt |
| GERAETEFEHLER\_PEGELEINBRUCH | geraet | umgesetzt |
| KALIBRIERABWEICHUNG | geraet | umgesetzt |
| REFERENZSENDER\_AUS | referenz | umgesetzt |
| DCF77\_BANDBREITENABWEICHUNG | stoerer | umgesetzt |
| STANDORT\_UNBEKANNT | konfiguration | umgesetzt |
| GESCHALTETER\_BREITBANDSTOERER | stoerer | umgesetzt |
| WIEDERKEHRENDER\_STOERER | stoerer | umgesetzt |
| KURZER\_BREITBANDIMPULS | stoerer | umgesetzt |
| SCHMALBANDIGER\_DAUERTRAEGER | stoerer | umgesetzt |
| SOLAR\_WECHSELRICHTER | stoerer | umgesetzt |
| DAEMMERUNGSSTOERER | stoerer | umgesetzt |
| WOCHENMUSTER | stoerer | umgesetzt |
| ERHOEHTE\_STREUUNG | stoerer | umgesetzt |
| PEGELSPRUNG\_DAUERHAFT | stoerer | umgesetzt |
| WETTERBEZUG | stoerer | umgesetzt |
| BREITBAND\_EREIGNIS | stoerer | umgesetzt |
| BREITBAND\_NEIGUNG | stoerer | umgesetzt |
| PLATEAU\_KANTEN | stoerer | umgesetzt |
| NUTZSIGNAL\_FT8 | nutzsignal | geplant |
| NUTZSIGNAL\_CONTEST | nutzsignal | geplant |

Dazu kommen RASTERSTOERER (stoerer) und RUNDFUNK\_RASTER (nutzsignal), beide umgesetzt durch den Helfer raster (7i), EINGRIFF\_WIRKUNG (eingriff), umgesetzt durch den Helfer eingriffe (7j), sowie OBERWELLEN\_TAKTFREQUENZ (stoerer), umgesetzt durch den Helfer linien (7i). GESCHALTETER\_BREITBANDSTOERER prüft der Helfer aenderung. Die Kategorien ab WIEDERKEHRENDER\_STOERER prüfen die Muster-Helfer (7i, „Muster in den Messdaten“). Welcher Helfer eine Kategorie prüft, steht nur beim Helfer selbst (Tabelle in 7i); `python -m enams.helfer list` gibt die Zuordnung aus.

**Zusammenspiel**

- Erkennung: Jeder Helfer nennt seine Kategorien in `@helfer(…)`, sonst steht die Zuordnung nirgends (ab Programmversion 0.51.3). `erkenne()` in `enams/erkenner.py` lässt jeden Helfer, der mindestens eine umgesetzte Kategorie prüft, genau einmal laufen und ordnet seine Merkmale nach Kategorie. Bis 0.51.2 lief ein Helfer einmal je Kategorie, zusammen 25 statt 17 Läufe. Welche Kategorien nicht prüfbar waren und warum, steht danach in `Kontext.nicht_geprueft`, was Helfer verworfen haben, in `Kontext.verworfen` (ab Programmversion 0.51.0).
- Konsistenz: `pruefe_katalog()` und ein Test stellen sicher, dass genau die als umgesetzt markierten Kategorien einen Helfer haben, kein Helfer eine Kategorie ohne Katalogeintrag prüft und Abgrenzungen auf vorhandene Kategorien zeigen. Beanspruchen zwei Helfer dieselbe Kategorie oder liefert einer ein Merkmal einer nicht angemeldeten Kategorie, bricht das Programm mit einem Fehler ab.
- Erfahrung: Nach jedem Bericht werden die Vorkommen gespeichert; ein erneut erzeugter Bericht legt sie nicht doppelt an. Im Review werden Vorkommen bestätigt oder als Fehlalarm verworfen.
- Bericht: Abschnitt 4 nennt je Kategorie die Historie, z. B. „an dieser Station 12-mal seit 23.11.2026, 10 bestätigt“, und den Vergleich mit anderen Stationen.
- KI: Das Sprachmodell erhält je vorkommender Kategorie die Katalogbeschreibung, die aktuellen Merkmale und die Historie (Funktion `ki_kontext()` bzw. `ki_eintraege()`), aber keine Rohdaten und keine Bericht-IDs.
- Pflege: Neue Kategorie als YAML-Datei mit Status geplant per Pull Request anlegen, Helfer schreiben (ein Modul in `enams/helfer/`, das von selbst gefunden wird) oder die Kategorie bei einem vorhandenen ergänzen, Muster in die synthetischen Tage des Ergebnisvergleichs aufnehmen (7i, entfällt, wenn KW 48 die Kategorie enthält), Status auf umgesetzt setzen; Tests erzwingen die Konsistenz.

```yaml
# wissen/kategorien/keine_messdaten.yaml (Auszug)
schluessel: KEINE_MESSDATEN
titel: Keine Messdaten (Ausfall)
art: datenqualitaet
schwere_default: warnung
beschreibung: >-
  Für ein zusammenhängendes Zeitfenster fehlen alle Messungen der Station, das Raster
  (2, 5 oder 10 Minuten) hat Lücken. Es gibt in diesem Fenster weder RMS- noch Peak-Spektren.
  Aussagen über Störer oder den Rauschpegel sind für diese Zeit nicht möglich; Diagramme zeigen
  das Fenster schraffiert als "keine Daten". Ein Ausfall ist kein Messwert und darf nicht als
  ruhige Zeit gedeutet werden.
merkmale:
  - alle Frequenzen gleichzeitig ohne Werte
  - Beginn und Ende fallen auf Rasterzeitpunkte
  - kein Muster über die Wochentage (sonst siehe SYSTEMATISCHE_LUECKE)
abgrenzung:
  - kategorie: SYSTEMATISCHE_LUECKE
    unterschied: gleiches Uhrzeitfenster an vielen Tagen
erkennung:
  status: umgesetzt
  parameter: [findings.systematic_min_days]
  liefert: [Zeitbereiche, Dauer in Minuten]
version: 1
geaendert: 2026-12-04
```

## 7i. Analyse-Helfer: versionierte Prüfprogramme ohne KI

Alles, was sich aus den Messdaten berechnen lässt, erledigen eigenständige Analyse-Helfer – rein analytisch, reproduzierbar und ohne KI. Die KI interpretiert nur deren Ergebnisse.

**Grundsätze**

- Jeder Helfer hat einen Namen und eine Version nach Semantic Versioning: MAJOR = Ergebnisse mit früheren Versionen nicht mehr vergleichbar, MINOR = neue Erkennung oder Kennzahl, PATCH = Korrektur ohne geänderte Ergebnisse auf den Testdaten. Ändert sich ein Regressionstest-Ergebnis oder die Referenz des Ergebnisvergleichs, muss die Version steigen. Für alle Versionsnummern (Programm, Berichtsvorlage, Störbild-Verfahren, Grundlagen, Helfer) gilt: Je Commit steigt jede Nummer höchstens einmal, gemessen am Stand des letzten Commits. Umfasst ein Commit mehrere Änderungen, bestimmt die gewichtigste die Stufe (z. B. eine neue Funktion und eine Korrektur: nur MINOR, 0.3.0 → 0.4.0). Weitere Änderungen vor dem Commit bleiben in derselben Version. Der pre-commit-Hook prüft das automatisch (3b).
- Ergebnisvergleich (`tests/test_ergebnisvergleich.py`): Bei jedem Testlauf werden alle Merkmale, Kennzahlen und Störbilder sowie die Angaben zum Pegelvergleich der Eingriffe (messbare Eingriffe, Nachweisgrenze je Band, Zufallsanteil; 7j) mit einer versionierten Referenz verglichen (`tests/referenz/`) und Abweichungen mit altem und neuem Wert genannt. Ausgewertet werden KW 48 und zehn synthetische Tage für die Kategorien, die in KW 48 nicht vorkommen. Nach einer beabsichtigten Änderung schreibt `make referenz` die Referenz neu; im selben Commit zeigt ihr Diff, welche Ergebnisse sich geändert haben. Die Referenz hält den jeweiligen Stand fest, sie belegt nicht seine Richtigkeit.
- Jedes Merkmal trägt Name und Version des Helfers, der es erzeugt hat. Beides steht im Bericht in der Merkmalsliste („erkannt durch raster 0.3.1“), in Abschnitt 5 als Liste aller verwendeten Helfer mit Version und in der Wissensdatenbank bei jedem Vorkommen. So bleibt nachvollziehbar, welche Version zu welcher Aussage geführt hat.
- **Grundlagen (ab Programmversion 0.54.0):** Was alle Helfer gemeinsam nutzen, hat eine eigene Version (`GRUNDLAGEN_VERSION` in `enams/__init__.py`, Start 0.1.0) nach denselben Stufen. Bis dahin konnte eine Korrektur in `zeitreihen.py` oder an der Bezugsstunde des Wetters Ergebnisse ändern, ohne dass eine Versionsnummer das zeigte.
  - Dazu gehören die Module, die Daten einlesen, gemeinsam rechnen oder Merkmale formulieren (`GRUNDLAGEN_DATEIEN` in `tools/versions_pruefung.py`), und die ergebnisrelevanten Werte, die nur in `config.default.json` stehen (`GRUNDLAGEN_WERTE`: `default_location`, `dcf77`, `findings`, `bands_khz`, `ft8_khz`, `raster.sources`, `report.bands`, `report.overview_block_khz`). Die Prüfung vergleicht diese Werte einzeln; ein neues Sprachmodell oder Logo verlangt also keine neue Version.
  - Nicht dazu gehören `konfig.py` (die verwendeten Werte stehen in Anhang A und im Protokoll), `zwischenspeicher.py` und Module nur für die Darstellung. `test_jedes_modul_der_auswertung_ist_zugeordnet` folgt den Importen der Auswertung und schlägt fehl, wenn ein Modul weder zugeordnet noch mit Grund ausgenommen ist.
  - **Grenze:** `analysiere` in `enams/bericht/erzeugen.py` ruft die Schritte nacheinander auf (Merkmale, Störbilder, Priorität) und ist nicht erfasst, weil dieselbe Datei den Bericht aufbaut. Eine Änderung dort zeigt der Ergebnisvergleich.
- Reichen die Daten für eine Prüfung nicht, meldet der Helfer das mit Grund (`NichtPruefbar`), statt eine leere Liste zu liefern (ab Programmversion 0.51.0).
- Abhängigkeiten haben eine Richtung (ab Programmversion 0.51.1): Helfer, Datenschicht und Bericht nutzen die Grundmodule (`zeitreihen`, `tagesauszug`, `merkmale` u. a.), nie umgekehrt. Ein Helfer importiert einen anderen nur, um dessen Ergebnis zu verwenden (dauertraeger die Kämme von raster). `tests/test_zeitreihen.py` prüft beides.
- Der Helfer liefert nur Werte, der Wortlaut steht in `enams/texte.py` (ab Programmversion 0.51.2). Je Art von Merkmal zählt dort eine Funktion die Punkte der Beschreibung einmal auf (`Punkt`: Punkt der Gliederung, Unterpunkte und, wo er abweicht, der Wortlaut im Fließtext). `beschreibung` macht daraus Gliederung und Fließtext. Ein geänderter Satz ändert damit keinen Helfer und keine Helferversion, und die gespeicherten Treffer der Kammsuche bleiben gültig.
- Angaben, nach denen mehrere Module entscheiden, sind feste Felder von `Merkmal` (ab Programmversion 0.51.2): `von_mhz`, `bis_mhz` und `bereiche` (Frequenzbereiche, abgeleitet nur in `Merkmal.frequenzbereiche`), `relevant`, `eigenstaendig`, `kaemme`, `doppelmeldung_zu` und `nicht_ausgewertet`. Stehen sie versehentlich unter `kennzahlen`, bricht das Anlegen des Merkmals mit einem Fehler ab. `kennzahlen` enthält nur noch Messwerte, die höchstens Code für genau diese Kategorie auswertet, z. B. den Linienabstand eines Kamms. Protokoll, Wissensdatenbank, Kommandozeile und Sprachmodell bekommen beides zusammen unter den bisherigen Namen (`alle_kennzahlen`); frühere Protokolle bleiben lesbar (`Merkmal.aus_kennzahlen`). Ein neues festes Feld gehört ans Ende der Klasse und erscheint dann von selbst im Protokoll. `tests/test_texte.py` prüft beide Regeln.
- Jeder Helfer ist einzeln von der Kommandozeile aufrufbar und schreibt auf Wunsch ein JSON-Protokoll mit Programmversion, Helferversion, Parametern, Eingabedateien samt SHA-256, allen Merkmalen mit Kennzahlen, nicht prüfbaren Kategorien (`nicht_geprueft`) und Verworfenem (`verworfen`).
- Jeder Helfer bedient eine oder mehrere Kategorien des Wissenskatalogs (7h) und nennt sie als einzige Stelle; ein Test prüft, dass Helfer und Katalog zusammenpassen.

| Helfer | Version | Kategorien | Prüft |
| --- | --- | --- | --- |
| luecken | 0.1.3 | KEINE\_MESSDATEN, SYSTEMATISCHE\_LUECKE | fehlende Messzeitpunkte im Raster, einzeln und als Tagesmuster |
| dcf77 | 1.0.1 | GERAETEFEHLER\_PEGELEINBRUCH, REFERENZSENDER\_AUS, DCF77\_BANDBREITENABWEICHUNG | DCF77-Träger, Rauschen daneben, Pegel 1,52/9,15 kHz |
| zeitversatz | 0.1.2 | ZEITVERSATZ\_MSTART | Versatz M\_Start gegen M\_Times, Sprünge |
| kalibrierung | 0.1.2 | KALIBRIERABWEICHUNG | Datenbank gegen CSV für dieselben Messzeitpunkte |
| standort | 0.1.1 | STANDORT\_UNBEKANNT | Koordinaten für Sonnenstand und Wetter vorhanden |
| raster | 0.7.7 | RASTERSTOERER, RUNDFUNK\_RASTER | Linien in regelmäßigem Frequenzabstand (Kammspektrum) |
| eingriffe | 0.5.3 | EINGRIFF\_WIRKUNG | Pegel vor und nach jedem protokollierten Eingriff vor Ort je Band, verglichen mit den Änderungen ohne Eingriff (7j), ohne eigenen Funkbetrieb; dazu Störer-Merkmale, die zeitgleich beginnen oder enden |
| aenderung | 0.4.5 | GESCHALTETER\_BREITBANDSTOERER | Scharfe Pegelsprünge je Band, gepaart zu Ein- und Ausschaltvorgängen, bestätigt durch das Rauschen neben dem Band; einzelne Flanke bei offenem Beginn oder Ende |
| linien | 0.3.4 | OBERWELLEN\_TAKTFREQUENZ | Gemeinsam schaltende Linien im Langwellenbereich (66–200 kHz), ihre Grundfrequenz, soweit belegt, und ihr Nachweis in den Bändern über Kamm oder gleichzeitig schaltenden Rauschboden |
| tagesgang | 0.3.4 | SOLAR\_WECHSELRICHTER, DAEMMERUNGSSTOERER, WIEDERKEHRENDER\_STOERER | Tagesprofil je Band: folgt der Sonne, Dämmerung zu Dämmerung, feste Uhrzeiten (auch über Mitternacht) |
| wochengang | 0.1.5 | WOCHENMUSTER | Werktage gegen Wochenende je Band |
| streuung | 0.3.4 | ERHOEHTE\_STREUUNG | Kurzzeitschwankung von Messung zu Messung je Band, für ganze Tage und Abschnitte von 8 h, verglichen mit denselben Uhrzeiten der anderen Tage; Zeitbereich bei Tagen von der ersten bis zur letzten Messung (bis 0.1.1 immer der ganze UTC-Tag), bei Abschnitten der unruhige Teil; auf Bändern bis 10 MHz fast nur nachts: `relevant` = False |
| sprung | 0.4.4 | PEGELSPRUNG\_DAUERHAFT | Dauerhafte Pegelstufe ab einem Zeitpunkt je Band, bestätigt durch das Rauschen neben dem Band; Zeitbereich ist die Zeit mit dem höheren Pegel (bis 0.2.2 nur die Messung an der Stufe) |
| wetterbezug | 0.3.4 | WETTERBEZUG | Pegel gegen Bewölkung, Luftfeuchte, Wind und Niederschlag, abgesichert gegen Autokorrelation und viele Tests |
| breitband | 0.4.4 | KURZER\_BREITBANDIMPULS, BREITBAND\_EREIGNIS, BREITBAND\_NEIGUNG | Breitbandanteil je Messung über den gesamten Messbereich, Ereignisform, Neigung, Gewitter in der Umgebung |
| kanten | 0.2.3 | PLATEAU\_KANTEN | Scharfe Kanten, Plateaus und Notches an Amateurfunkbändern im Rauschboden; Zeitbereich sind die ausgewerteten Tage (bis 0.1.3 die ganze Zeit vom ersten bis zum letzten davon) |
| dauertraeger | 0.6.4 | SCHMALBANDIGER\_DAUERTRAEGER | Schmale Linien über lange Zeit auf derselben Frequenz, geprüft gegen die Frequenzliste und die Kämme des Helfers raster |

Versionsstand 05.12.2026: PATCH-Stufe für luecken, dcf77, zeitversatz, kalibrierung, standort, raster, aenderung und linien, weil im Code „Finding“ zu „Merkmal“ umbenannt wurde (7k); die Ergebnisse sind unverändert. eingriffe 0.2.0: Eingriffe im Text und in der Kennzahl `eingriff` mit Kleinbuchstaben.

Versionsstand 07.12.2026: aenderung 0.2.0 meldet Ereignisse mit offenem Beginn oder Ende; linien 0.2.0 vergleicht nur mit Messungen ohne Störer und weist die Quelle in einem Band auch über den gleichzeitig schaltenden Rauschboden nach. Anlass war der 06.12.2026 ab 15:10 UTC (160 m +17 dB), den bis dahin kein Helfer zur richtigen Zeit meldete.

Versionsstand 08.12.2026: aenderung 0.3.0 verbindet Anstieg und Abfall bis 24 h statt 12 h auseinander; damit gibt es zwischen den Ereignissen von aenderung und den dauerhaften Stufen von sprung (ab 24 h) keine Lücke mehr. sprung 0.2.0 legt Stufen am Rand der Daten auf die scharfe Kante und erkennt die Rückkehr auf den alten Pegel. sprung 0.1.0 hatte den Störer vom 06.12. als dauerhafte Stufe ab 13:30 UTC (je nach Zeitraum 13:10–14:20 UTC) „bis zum Ende des Zeitraums“ gemeldet, obwohl er am 07.12. vor 11:30 UTC wieder aus war.

Versionsstand 13.12.2026: PATCH-Stufe für raster, eingriffe, aenderung, linien, tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten und dauertraeger, weil ihre Parameter in der Konfiguration englische Namen bekommen haben (z. B. `threshold_db` statt `schwelle_db`); die Ergebnisse sind unverändert.

Versionsstand 14.12.2026: dauertraeger 0.2.0 prüft jede Linie gegen die zentrale Frequenzliste (`wissen/frequenzliste.yaml`, 7h) und nennt das Ergebnis im Text und in der Kennzahl `frequenzliste`; welche Linien gefunden werden, ist unverändert.

Versionsstand 20.12.2026: raster 0.4.0 bestimmt das Grundraster nach der Besetzung der Rasterplätze und fasst Teiler und Vielfache desselben Kamms zu einem Merkmal zusammen (Helfer „raster“, Version 0.4.0); es durchsucht den ganzen Messbereich und meldet Rasterstörer außerhalb der Amateurfunkbänder als nicht relevant.

raster 0.5.0 (20.12.2026) liefert zusätzlich die beobachteten Linien des Kamms (`linien_mhz`) für die Marker in den Wasserfällen (7b) und speichert die Treffer je Tagesdatei zwischen; Erkennung und Merkmale sind unverändert.

Versionsstand 21.12.2026: dauertraeger 0.3.0 fasst Linien außerhalb der Amateurfunkbänder in einem eigenen Merkmal mit Kennzahl `relevant` = False zusammen; für den Amateurfunk sind sie keine Störer und bilden kein Störbild (wie bei raster ab 0.4.0). Bis 0.2.0 standen sie mit den übrigen Linien in Amateurfunkbändern (über 5 je Band) in einem Merkmal; diese fasst jetzt ein eigenes Merkmal zusammen. PATCH-Stufe für raster, aenderung, linien, tagesgang, wochengang, streuung, sprung, wetterbezug, breitband und kanten: Ihre Merkmale liefern die Beschreibung zusätzlich gegliedert (Feld `gliederung`, siehe 7f) für die Störbild-Tabelle; Erkennung, Texte und Kennzahlen sind unverändert.

Versionsstand 22.12.2026: eingriffe 0.3.0 übergeht Eingriffe des eigenen Funkbetriebs (7j), ihre Pegeländerung ist das eigene Signal; raster 0.6.0 verwirft Treffer in Messungen, die in einer Sperrzeit des Funkbetriebs liegen (der Zwischenspeicher der Treffer je Tagesdatei enthält sie weiter). Alle übrigen Helfer erhalten in Sperrzeiten ausgeblendete Werte (NaN) und bleiben unverändert.

Versionsstand 23.12.2026: eingriffe 0.3.1 zählt nur Messungen mit Messwert und lässt Punkte in Gerätenamen stehen; aenderung 0.3.3 nennt bei offenen Ereignissen an einer Sperrzeit den eigenen Funkbetrieb als Grund statt „Datenlücke“. Die Erkennung selbst ist unverändert.

raster 0.6.1 (23.12.2026) führt Grundabstand, Frequenzbereich und Toleranz einer Gruppe je Treffer fort, statt sie jedes Mal aus allen Treffern zu bestimmen (der Aufwand wuchs quadratisch mit dem Zeitraum), und rechnet die Suche in Blöcken, die in den Cache eines Prozessorkerns passen (die parallelen Prozesse je Tag bremsten sich sonst am Arbeitsspeicher aus). Die Ergebnisse sind unverändert.

dauertraeger 0.4.0 (24.12.2026): Eine Linie in einem Amateurfunkband, die laut Frequenzliste einer zulässigen Nutzung entspricht (z. B. Bake oder Datenstation laut Bandplan, kein auffälliger Eintrag), ist ein Nutzsignal: eigenes Merkmal mit Kennzahl `relevant` = False und Zusatz „Nutzsignal, nicht relevant“, kein Störbild, kein Platz unter den höchstens fünf Merkmalen je Band. Anlass: Prüfung V03, 3594,6 kHz ist eine Datenstation (8a). Bis 0.3.0 galt sie als Störer-Kandidat mit eigenem Störbild. Außerdem prüft der Helfer die Gesamtbreite eines Signals (7i): Breite Signale, von denen nur die Spitze 80 % Anteil erreicht, gelten nicht mehr als Dauerträger. Anlass: Prüfung V03, 1859 kHz ist ein rund 3 kHz breites Signal, das auch der WebSDR Twente empfängt. Auf 14.–23.12.2026 (Station 332) entfallen dadurch 1859,7, 2607,7, 6500,2 und 8494,8 kHz (8–9 Bins); alle übrigen 59 Linien sind unverändert (höchstens 5 Bins).

raster 0.7.0 (24.12.2026), Anlass Prüfung V01 (8a): Das Grundraster wird nach der Zufallswahrscheinlichkeit gewählt statt nach dem festen Anteil von 75 % der Plätze (Schritt 4a; `raster.fundamental_advantage` ersetzt `raster.fundamental_min_share`). CB-Funk (26560–27410 kHz, Abstand 10 kHz, Versatz 5 kHz) ist ein bekanntes Kanalraster und damit Nutzsignal. Treffer desselben Rasters gehören auch bei einer Lücke bis 1 MHz zwischen den Frequenzbereichen (`raster.max_gap_khz`) und bis zum Teiler 15 (`raster.max_divisor`, bisher 10) zusammen (Schritt 5). Rasterstörer der Station 332: DR4W 14.–23.12.2026 12 statt 18, Kronach 14.11.2026 23 statt 28, Bayreuth (20.11., 30.11., 08.12. und 11.12.2026) 36 statt 37. Die Suche dauert rund 5 % länger. Außerdem liefert der Helfer die absolute Lage des Kamms (Bezugslinie, Schritt 8) und vergleicht sie mit bekannten Störquellen (`raster.sources`, Schritt 9); Prüfansicht und Merkmalstext nutzen beides.

dauertraeger 0.5.0, eingriffe 0.4.0 und raster 0.7.1 (24.12.2026): Die Helfer nutzen Ergebnisse anderer Helfer, statt dieselbe Suche zu wiederholen. raster stellt dafür seine Kämme mit den beobachteten Linien bereit (`raster.kaemme`, `raster.auf_kamm`), seine Ergebnisse sind unverändert. Einzelheiten zu dauertraeger in „Muster im Zeitverlauf“, zu eingriffe in 7j. Ein Merkmal, das auf einen Kamm verweist, trägt die Kennzahl `kaemme`; die Merkmalsnummer setzt `merkmale.verweise_einsetzen` nach dem Nummerieren in Text und Kennzahl ein.

aenderung 0.4.0 (24.12.2026), Anlass Prüfung V02 (8a): Nachbarvergleich (Schritt 4a), Periode nur an einem deutlichen Maximum der Autokorrelation (Schritt 5), Paarung und Einbruch-Regel mit begrenzter Reichweite (Schritte 3 und 3a), allmählicher Rückgang vor dem Rand der Daten (Schritt 3b). Neue Kennzahl `daneben_db` je Bereich. Der Pegel neben den Bändern entsteht beim Einlesen je Tagesdatei (`aenderung.nachbarpegel`, `Kontext.nachbarn`), wie die Kandidaten der Dauerträger.

raster 0.7.2 (25.12.2026): Der Zwischenspeicher berücksichtigt die Ergänzung einer Tagesdatei. Bis 0.7.1 galten die gespeicherten Treffer eines Tages weiter, wenn die Ergänzung erst nach der ersten Auswertung dazukam; in KW 48 fehlten so alle 425 Treffer ab 23:00 UTC. Suche und Zusammenfassung sind unverändert.

breitband 0.2.0 (25.12.2026): Ein längeres Ereignis blendet seine eigenen Blöcke nicht mehr aus. Bis 0.1.2 ließ die Übersicht außer den Rundfunkbändern auch „dauerhaft belegte“ Blöcke weg: solche, deren 90-%-Quantil über die Zeit mehr als 6 dB über dem Median lag (`breitband.occupied_db`, entfallen). Bei einem Dauerträger sind beide Werte gleich, er blieb also drin. Getroffen wurde, was sich änderte: Dauerte ein Ereignis mehr als etwa ein Zehntel des Zeitraums, verschwand es samt seinen Blöcken, und dieselbe Anhebung stand je nach Berichtszeitraum im Bericht oder nicht. Jetzt entscheidet nur noch die Frequenz, welche Blöcke ausgewertet werden. Prüfung auf echten Messdaten mit künstlicher Anhebung um 10 dB (Stationen 331 und 332, 1 bis 7 Tage): 0.1.2 fand Ereignisse bis 10 % des Zeitraums vollständig und ab 15 % keines, 0.2.0 meldet bei 30 % noch mindestens 95 % ihrer Dauer. Vergleich auf 230 Zeiträumen von 1 bis 42 Tagen (Station 332, 13.11.–24.12.2026): In den 197 Zeiträumen ohne den Standortwechsel am 12.12. entstehen dieselben Neigungsmerkmale, und die Anhebung eines Ereignisses ändert sich um höchstens 0,3 dB. In den 33 Zeiträumen mit dem Wechsel waren bis zu 86 % der Blöcke ausgeblendet; Neigungen, Ereignisse und Impulse, die nur aus dem Rest entstanden, entfallen. Dafür erscheint dort die Zeit am alten Standort als Ereignis (12.12. bis 13:10 UTC, rund 12 dB höherer Rauschboden): Das ist der Ortswechsel und keine Störung; seit Programmversion 0.38.0 wertet der Bericht nur die Messungen des eigenen Einsatzes aus (4d), und das Ereignis entfällt. Endet ein Ereignis an einem anderen Tag, nennt sein Text das Datum. kanten 0.1.3: angepasster Aufruf der gemeinsamen Übersicht, Ergebnisse unverändert.

luecken 0.1.2 (25.12.2026): Am Tag, an dem der Einsatz beginnt oder endet, erwartet der Helfer nur Messungen innerhalb des Einsatzes (`Kontext.von_utc`, `bis_utc`; 4d). Für ganze Tage sind die Ergebnisse unverändert.

streuung 0.3.0 (25.12.2026): Der Bezug eines Tages entsteht nur aus den Uhrzeiten, zu denen er selbst Messungen hat. Bis 0.2.1 stand auch ein angebrochener Tag, z. B. der Abend nach einem Umzug, ganzen Tagen gegenüber. Die Streuung hängt aber von der Uhrzeit ab: In Abschnitten von 6 h liegt ihr Median je Band beim 0,6- bis 1,8-Fachen des ganzen Tages, von 160 bis 40 m beim 0,7- bis 1,4-Fachen (Station 332, 16.11.–23.12.2026). Anlass: 80 m am 12.12.2026 mit Messungen ab 14:50 UTC streute mit 1,2 dB 2,8-mal so stark wie ganze Tage (0,4 dB) und wurde gemeldet; gegenüber den übrigen Abenden (0,5 dB) ist es das 2,2-Fache, der angebrochene Tag als Ganzes also unauffällig; gemeldet wird nur sein unruhiger Teil (siehe unten). Für die 320 geprüften Bandtage ohne Lücken ist der Bezug exakt gleich geblieben. Allgemein seltener werden die Meldungen dadurch nicht: Von 12 840 künstlich gekürzten Tagen, die als ganze Tage unauffällig sind, meldet 0.2.1 24 und 0.3.0 27, davon 23 dieselben. Diese Reste schwanken auch gegenüber denselben Uhrzeiten mindestens 2,5-mal so stark; am ganzen Tag überwiegt der ruhige Teil. Eine Mindestabdeckung der Vergleichstage (50 oder 80 % der Uhrzeiten) verhinderte keine Fehlmeldung, machte aber in Zeiträumen von 3 bis 7 Tagen 4 bis 18 % der ganzen Tage unprüfbar; darauf verzichtet der Helfer.

Dieselbe Version prüft zusätzlich Tagesabschnitte (7i), weil Unruhe von wenigen Stunden den Wert eines ganzen Tages kaum ändert. Gemessen wurde auf echten Pegelreihen (Station 332 in Bayreuth 16.11.–12.12. und DR4W 12.–24.12., Station 331 14.11.–02.12.2026, je zehn Bänder):

- **Versatz:** Beginnen die Abschnitte alle 2 h, auch über Mitternacht, fällt eine künstliche Unruhe von 6 h bei Zusatzschwankungen von 1,5/2/4 dB in 66/91/99 % der Fälle auf, alle 4 h nur innerhalb des Tages in 55/72/87 %; jede Stunde bringt kaum mehr (70/91/99 %; alle Werte mit Faktor 2,5).
- **Eigener Faktor:** Abschnitte streuen von Natur aus stärker um ihren typischen Wert als ganze Tage; das 99-%-Quantil des Verhältnisses liegt bei 2,3 bis 5,0 statt 1,8 bis 2,8. Mit Faktor 3 statt 2,5 meldet der Helfer auf diesen Daten 16 statt 28 Ereignisse. Auf ruhigen Bändern (typisch unter 0,4 dB) entgehen ihm dadurch höchstens 3 von 100 künstlichen Störungen von 8 h, auf unruhigen bis zu 18.
- **Beginn und Ende:** Die Grenzen der Abschnitte treffen den wahren Beginn und das wahre Ende selten (beide auf 60 min genau in höchstens 22 % der Fälle). Mit der Eingrenzung auf die großen Differenzen sind es je nach Stärke 71 bis 88 %, der mittlere Fehler (Median) beträgt 0 bis 10 min.
- **Ergebnis:** Neu gemeldet werden in Bayreuth die Nächte 25.11. (160 m) und 27./28.11. (160 und 80 m), bei DR4W die Abende 12.12. 15:50–22:00 (80 m, 1,9 statt 0,5 dB), 19./20.12. 17:10–00:10 (40 m) und 21.12. 15:00–23:30 UTC (60 m). Alle sechs Merkmale liegen nachts auf 160 bis 40 m. In den Stunden der drei Merkmale aus Bayreuth war auch Station 331 in Kronach, rund 40 km entfernt, auf demselben Band unruhig (3,4- bis 7,3-Faches des Üblichen); für die Tage bei DR4W liegen von dort keine Daten vor.
- **Nächtliche Unruhe:** Auf Bändern bis 10 MHz zählt Unruhe nicht als Störer, wenn sie fast nur bei Dunkelheit auftritt (Festlegung 25.12.2026). Die sechs Merkmale liegen zu 98 bis 100 % im Dunkeln. An Station 331 blieb 40 m am 15.11. von 00:30 bis 11:10 UTC auch am Vormittag unruhig (58 % im Dunkeln) und gilt weiter als Störer; „mehr als die Hälfte im Dunkeln“ hätte dort zu viel verborgen. Die Grenze von einem Viertel bei Tageslicht allein genügt nicht: Sind an einem Wintertag beide Nachthälften unruhig (künstlich +3 dB auf allen 128 Bandtagen der Station 332 von 160 bis 40 m), fällt 113-mal der ganze Tag auf, und der ist nie zu drei Vierteln dunkel. Mit der zweiten Bedingung (bei Tageslicht überwiegen die kleinen Differenzen) gelten 92 % dieser Tage als nächtlich; an den übrigen war das Band auch bei Tageslicht unruhiger als sonst. Von künstlich rund um die Uhr unruhigen Tagen gelten 7 % als nächtlich, fast alle vom 25. und 27.11., an denen die meisten Messungen bei Tageslicht fehlen.

sprung 0.3.0 (26.12.2026): Zeitbereich ist die Zeit mit dem höheren Pegel. Bis 0.2.2 trug das Merkmal nur die Messung an der Stufe. In die Priorität (7k) gingen dadurch 10 min ein, und als Ruhepegel galt auch die Zeit mit dem höheren Pegel: In den gespeicherten Berichten hatten 21 von 22 solchen Störbildern die Priorität 0. Sinkt der Pegel dauerhaft, war der Störer vorher aktiv; dann zählt dieser Abschnitt (Festlegung 25.12.2026). Damit der Zeitbereich stimmt, bestimmt der Helfer Zeitpunkt und Dauer jetzt nach der Mehrheit der Messungen (7i). Gemessen mit künstlichen Störern auf echten Pegelreihen (Station 332 in Bayreuth 16.11.–12.12. und DR4W 12.–24.12., Station 331 14.11.–02.12.2026, je zehn Bänder):

- **Priorität:** Bei Störern von 5 und 10 dB über 30 bis 96 h stimmt der Zeitbereich in Zeiträumen von einer Woche in 90 bis 96 % der Fälle zu mindestens 80 % mit dem wahren überein, über einen ganzen Einsatz in 80 bis 83 %. Die Priorität liegt in 94 bis 97 bzw. 85 bis 89 % der Fälle zwischen dem 0,5- und dem 1,5-Fachen des wahren Werts; 0.2.2 ergab immer 0.
- **Zeitpunkt:** Stufen von 4/6/10 dB in der Mitte einer Woche liegen in 88/95/99 % der Fälle auf 1 h genau (0.2.2: 45/53/56 %), Stufen 26 bis 50 h vor dem Ende oder nach dem Beginn der Daten in 95 % (52 bis 57 %). Gefunden werden etwa gleich viele: 91/97/106 von je 120 (94/98/107).
- **Ende:** Endet ein Störer von 4/5/10 dB schon 6 oder 18 h vor dem Ende der Daten, nennt der Text in 83/86/96 % der Fälle das richtige Ende (0.2.2: 15/15/19 %, sonst meist „bis zum Ende des Zeitraums“). Hält er bis zum Ende an, nennt der Text in 1 bis 3 % der Fälle zu Unrecht eine Rückkehr.
- **Kurze Ereignisse:** Von je 240 Ereignissen mit 20 h Dauer erscheint der Beginn 3-mal und das Ende 10-mal als dauerhafte Stufe (0.2.2: 38- und 115-mal), bei 14 h 2- und 6-mal (5- und 23-mal).
- **Ergebnis:** Auf den drei Einsätzen und ihren Kalenderwochen bleiben 8 von 12 Stufen. Vier entfallen, weil ein Pegel dort weniger als 24 h anhielt, z. B. 160 m am 07.12. 11:30 UTC: Das ist das Ende des Ereignisses vom 06.12. 15:10. Die übrigen haben jetzt Prioritäten von 73 bis 962 dB·h.
- **Grenze Funkbetrieb:** Die Stufe auf 40 m bei DR4W am 20.12. 14:00 UTC (73 dB·h) ist keine Störung, sondern das Ende des [9A DX Contest](https://www.dxzone.com/events/contest/9a-dx-contest/) (19.12. 14:00 bis 20.12. 14:00 UTC): Im Band sinkt der Pegel um 2,5 dB, daneben im Mittel nur um 0,4 dB (16 %). Bei den übrigen sieben Stufen ändert sich das Rauschen neben dem Band um 83 bis 131 % der Änderung im Band. Ab sprung 0.4.0 entfällt sie (siehe unten).
- **Grenze großräumige Ursache:** Ein höherer Pegel über Tage muss keine Quelle vor Ort haben. In Kronach (Station 331) steht jetzt ein Pegelsprung auf 160, 80 und 60 m mit 962 dB·h auf Rang 1 (22.–30.11.2026). In denselben Tagen lag der Pegel auch im rund 40 km entfernten Bayreuth höher: auf 160/80/60 m um 3,1/2,7/2,6 dB, in Kronach um 5,0/4,5/3,6 dB; die Mediane über je 6 h beider Stationen korrelieren mit r = 0,79/0,77/0,56. Das spricht für eine großräumige Ursache. Der Katalogeintrag rät deshalb zum Vergleich mit einer anderen Station.

kanten 0.2.0, breitband 0.3.0 und tagesgang 0.2.0 (26.12.2026): Die Helfer nennen die Zeiten, über die sie nichts aussagen. Sie beurteilen ganze Tage (kanten, breitband bei der Neigung, tagesgang bei der Sonne) oder Nächte (tagesgang bei der Dämmerung) und lassen Tage mit weniger als der Hälfte der Messungen aus, z. B. den Tag, an dem ein Einsatz beginnt. Bisher galten solche Zeiten als Zeit ohne den Störer: für die Priorität als Ruhe, für die Gruppierung als „nicht aktiv“ (7k); bei kanten galten sie zwischen zwei ausgewerteten Tagen als aktiv. Jetzt stehen sie in der Kennzahl `nicht_ausgewertet` (Zeitbereiche, nur wenn es welche gibt; `merkmale.nicht_ausgewertet`), und das Störbild zählt sie weder als aktiv noch als ruhig. Welche Merkmale entstehen, ist unverändert. Es ist eine Kennzahl und kein neues Feld von `Merkmal`, weil nur diese drei Helfer sie brauchen; die übrigen beurteilen auch angebrochene Tage (streuung ab 6 h) oder den Zeitraum als Ganzes.

sprung 0.4.0 (26.12.2026): Nachbarvergleich wie bei aenderung. Eine Stufe zählt nur noch, wenn sich das Rauschen neben dem Band im Mittel beider Seiten um mindestens 40 % der Stufe in dieselbe Richtung ändert (`sprung.beside_min_fraction`). Neue Kennzahl `daneben_db`. Gemessen auf allen Einsätzen (Station 332 in Kronach, Bayreuth und bei DR4W, Station 331; zwölf Bänder, zusammen 13.11.–24.12.2026):

- **Ergebnis:** Über ganze Einsätze entfällt 1 von 16 Stufen, das Ende des 9A DX Contest auf 40 m bei DR4W (im Band −3,8 dB, daneben −0,9 dB). Im Bericht 12.–24.12.2026 stand sie mit 73 dB·h auf Rang 1; dort steht jetzt ein geschalteter Breitbandstörer mit 32 dB·h. In Wochenfenstern, die alle 6 h beginnen, entfallen 17 von 220 Stufen: alle 12 aus zwei Contests auf 40 m (9A DX bei DR4W und CQ WW DX CW am 28./29.11. in Kronach) und 5 auf 630 m. Die übrigen Stufen sind unverändert.
- **Schwelle:** Bei diesen Contests änderte sich das Rauschen daneben um höchstens 34 % der Stufe, bei allen anderen Stufen in den zehn Bändern des Berichts um mindestens 74 % (ganze Einsätze, Wochenfenster und 2628 Berichtszeiträume aus ganzen Tagen). Mit den 25 % von aenderung bliebe der 9A DX Contest in 5 von 10 Wochenfenstern stehen, mit 30 % noch in 3 von 30 Berichtszeiträumen. Der Grund: Über Tage ändert sich das Rauschen auch von selbst um etwa 1 dB, bei einer Stufe von 3 bis 4 dB ist das schon ein Viertel. Die Ereignisse von aenderung dauern nur Stunden, dort bleibt es bei 25 %.
- **Leistung:** Künstliche Signale nur im Band (4/6/10 dB über 30 bis 96 h auf echten Pegelreihen) werden in 3/1/0 % der Fälle noch gemeldet. Eine Quelle mit gleichmäßigem Spektrum geht in 1/0/0 % verloren, eine, die nur auf einer Seite über das Band hinausreicht, in 10 bis 16 %.
- **Grenze 630 m:** Die Stufe bei DR4W am 16.12.2026 (+3,0 bis +4,2 dB) liegt je nach Zeitraum bei 31 bis 55 % und fehlt deshalb in manchen kürzeren Zeiträumen. Neben diesem Band liegen Funkfeuer und ab 526,5 kHz Mittelwellen-Rundfunk; wahrscheinlich verdecken sie dort einen Teil der Änderung. 630 m gehört nicht zu den Bändern des Berichts.

Eine verworfene Stufe hinterließ wie bei aenderung keine Spur im Protokoll (seit sprung 0.4.1 und aenderung 0.4.2 steht sie dort). aenderung 0.4.1 macht die Funktion `nachbarreihe` für sprung zugänglich; seine Ergebnisse sind unverändert.

eingriffe 0.5.0 (26.12.2026): Der Pegelvergleich läuft je Band über alle Tage statt je Tagesdatei, berücksichtigt die Unsicherheit der Uhrzeit und prüft jede Änderung gegen die Änderungen ohne Eingriff. Die Kategorie hat die eigene Art „eingriff“. Verfahren, Messwerte und verworfene Varianten stehen in 7j.

wetterbezug 0.3.0 (26.12.2026): Pegel und Wetter gehören jetzt zur selben Stunde (Bezugsstunde, 7d). Bis 0.2.1 lagen Niederschlag und Wind eine Stunde zu spät. Das Verfahren selbst ist unverändert. Gemessen mit denselben Wetterdaten, nach der alten und der neuen Zuordnung eingelesen, je Fall rund 40 h Regen mit Pausen von mindestens 1 h:

| Künstlicher Pegel, 12 Tage, je 40 Fälle | 0.2.1 | 0.3.0 |
| --- | --- | --- |
| Regen hebt ihn um 5 dB an, jeweils 1 h am Stück | 0 gefunden, −0,1 dB | 40 gefunden, +5,0 dB |
| 2 h am Stück | 0 gefunden, +2,4 dB | 40 gefunden, +5,0 dB |
| 3 h am Stück | 40 gefunden, +4,6 dB | 40 gefunden, +5,0 dB |
| 6 h am Stück | 40 gefunden, +4,7 dB | 40 gefunden, +4,9 dB |
| 12 h am Stück | 40 gefunden, +4,2 dB | 40 gefunden, +4,3 dB |
| 13 h am Stück | 0 gefunden, +0,7 dB | 0 gefunden, +0,8 dB |
| er folgt dem Wind, der sich von Stunde zu Stunde ändert | 0 gefunden, r = −0,03 | 40 gefunden, r = 0,76 |
| er folgt dem Wind, der sich über 6 h ändert | 31 gefunden, r = 0,54 | 40 gefunden, r = 0,71 |

- **Echter Pegel und echtes Wetter mit eingespielter Wirkung** (Station 332 bei DR4W, 12.–23.12.2026, zehn Bänder): Folgt der Pegel dem Wind mit 1 dB je Standardabweichung, fällt das in 4 Bändern auf statt in keinem, mit 3 dB in 9 statt 5. Heben die 13 Schauer bis 6 h Dauer den Pegel um 5 dB an, zeigt sich das in allen zehn Bändern statt in keinem.
- **Grenze Dauerregen:** Regnet es länger als 12 h am Stück, zieht der gleitende 24-h-Median die Wirkung mit ab (Tabelle, 12 und 13 h). Am 14./15.12. regnete es 22 h. Hebt auch dieser Regen den Pegel um 5 dB an, meldet der Helfer in keinem Band etwas, vorher wie jetzt; die Schauer gehen dabei mit unter. Mit einem Median über 72 h wären es 9 von 10 Bändern; wie viele Scheinbefunde das brächte, ist nicht untersucht.
- **Ohne Zusammenhang:** Am echten Pegel gibt es in dieser Zeit keinen Befund (Regen höchstens 0,3 dB, beim Wind |r| ≤ 0,2), auch nicht mit um 1 bis 11 Tage verschobenem Wetter (0 von 1000 Tests, vorher ebenso).

breitband 0.4.0 (26.12.2026): Ob während eines Ereignisses ein Gewitter in der Umgebung war, sagen jetzt die Meldungen der Flughäfen (7d). Bis 0.3.0 kam die Kennzahl `gewitterstunden` aus den Wetterdaten, die Gewitter nicht enthalten, und war deshalb immer 0. Jetzt zählt sie die Stunden mit Gewitter im Umkreis; leer (`null`) heißt nicht geprüft. Neu ist `gewitter_abstand_km`, der Abstand des nächsten meldenden Flughafens. Welche Ereignisse der Helfer findet, ist unverändert. In den bisherigen Messzeiten (14.11.–25.12.2026) meldete kein Flughafen näher als 130 km ein Gewitter; der Hinweis ist deshalb noch nicht an Messdaten geprüft (8a, V11).

dauertraeger 0.6.0 und raster 0.7.3 (26.12.2026): Kämme findet nur noch der Helfer raster. Bis 0.5.0 suchte dauertraeger zusätzlich selbst nach Linien in gleichem Abstand und ließ sie ohne Hinweis weg, auch in Amateurfunkbändern und ohne nachgewiesenen Kamm. Je mehr Linien es gab, desto mehr solche Kämme fand er. Jetzt steht jeder Dauerträger in genau einem Merkmal: als eigener Kandidat, als Nutzsignal, als Linie eines Kamms oder bei den Linien außerhalb der Bänder. Gemessen auf allen Einsätzen (Station 332 in Kronach, Bayreuth und bei DR4W, Station 331; 13.11.–24.12.2026):

| Gemeldete Dauerträger | 0.5.0 | 0.6.0 | davon in Amateurfunkbändern | eigene Störer-Kandidaten |
| --- | --- | --- | --- | --- |
| 4 ganze Einsätze | 107 | 247 | 21 → 69 | 8 → 7 |
| 12 Kalenderwochen | 343 | 829 | 44 → 207 | 25 → 20 |
| 62 einzelne Tage | 1879 | 4380 | 256 → 1173 | 149 → 138 |

- **Zuordnung:** Neu sichtbar sind fast nur Linien der nachgewiesenen Kämme; sie stehen je Kamm in einem Merkmal. Bei DR4W (12.–24.12.) nennt es 40 statt 8 Linien, außerhalb der Bänder sind es 132 statt 51, davon 112 auf dem Kamm. Eigene Kandidaten bleiben dort 1874,98 und 29696,05 kHz (2,44 kHz neben dem Kamm); 29696,05 kHz fehlte bisher in KW 51 und an 7 von 13 Tagen.
- **Toleranz (raster 0.7.3):** Der Abstand zwischen Träger und beobachteter Kammlinie wächst mit der Frequenz, weil mehrere Takte leicht verschieden schnell laufen (rund 50 ppm, bei 30 MHz 0,9 kHz). `raster.auf_kamm` lässt deshalb 0,7 kHz + 15 ppm der Frequenz zu (1,1 kHz bei 29 MHz), weiterhin höchstens 5 % des Rasterabstands (`raster.comb_tolerance_khz`, `comb_tolerance_ppm`, `comb_tolerance_fraction`). Von 2899 echten Kammlinien verfehlt das 7; die festen 0,7 kHz verfehlten 430, und 0,5 kHz + 25 ppm verfehlten 47, fast alle unter 4 MHz.
- **Schwache Kämme:** Ein Kamm erklärt Dauerträger, wenn raster ihn in mindestens der Hälfte der Messungen findet (`dauertraeger.comb_min_presence`) oder wenn auf mindestens vier verschiedenen seiner Linien Dauerträger liegen (`dauertraeger.comb_min_lines`, vorher Mindestzahl der eigenen Kammsuche). Den Kamm mit 58,26 kHz an Station 331 findet raster nur in 16 bis 38 % der Messungen, obwohl 5 bis 11 seiner Linien dauernd da sind. Ohne die zweite Bedingung stünden dort an 19 Tagen 55 statt 12 eigene Kandidaten. Drei Linien genügen nicht: 1912,5 kHz passt nur zufällig zu einem Kamm mit 76,6 kHz Abstand (3 bis 4 kHz daneben) und würde an vier Tagen wegerklärt, 7172,2 kHz durch Zufallskämme aus höchstens 1,4 % der Messungen.
- **Zwei Kämme:** Liegt eine Linie bei zwei Kämmen, gehört sie zu dem mit den meisten Dauerträgern. Nach der Zahl der Messungen geordnet, wäre sie auf den Tagen in Bayreuth neunmal beim falschen Kamm gelandet.
- **Bekannte Sender:** Die Liste steht in der Frequenzliste (Abschnitt `transmitters`), die Toleranz ist dieselbe wie im Helfer linien (`known_tolerance_khz` = 0,8 kHz); bis 0.5.0 galt hier ±1,0 kHz.
- **Grenze:** Ein fremder Dauerträger neben einem Kammplatz wird zufällig dem Kamm zugeordnet, bei 30,5 kHz Abstand in rund 10 % und bei 61 kHz in 6 bis 10 % der Lagen (gemessen mit künstlichen Trägern). Das ist mehr als die Toleranz selbst, weil raster jede Spitze bis 5 % des Abstands neben einem Kammplatz als Linie aufnimmt; ein dauernd vorhandener Träger wird so selbst zur beobachteten Linie. Auf den vier Einsätzen liegen 184 von 187 zugeordneten Linien auf dem angepassten Raster.

Der Parameter `dauertraeger.tolerance_bins` entfällt. Ruft man den Helfer einzeln auf der Kommandozeile auf, durchsucht raster jetzt auch dort die Tagesdateien nach Kämmen. Bis 0.5.0 fand es keinen, und Kammlinien erschienen als eigene Kandidaten, soweit die eigene Kammsuche sie nicht wegließ. raster selbst findet dieselben Kämme wie bisher; weil sich sein Quelltext ändert, rechnet er die Kammsuche für jeden Tag einmal neu.

linien 0.3.0 (26.12.2026): Die Grundfrequenz gilt nur noch mit Beleg. Bis 0.2.2 war sie die größte Frequenz, zu deren Vielfachen mindestens zwei Linien auf 1,5 Bins genau passen. Das gelang bei zwei zufälligen Linien in 96 % der Fälle, ab drei Linien immer. Jetzt misst der Helfer die Lage der Linien genauer als einen Bin, berechnet die Zufallswahrscheinlichkeit und nennt die Grundfrequenz gesichert, möglich oder gar nicht. Der Befund, das gemeinsame Schalten, bleibt davon unberührt; der Katalog heißt entsprechend „Gemeinsam schaltende Linien im Langwellenbereich“ statt „Geschaltete Oberwellen einer Taktfrequenz“. Verfahren, Eichung und Ergebnisse stehen unter Helfer „linien“.

tagesgang 0.3.0 (26.12.2026): Für wiederkehrende Störer zu festen Uhrzeiten gilt der Tag jetzt als Ring, und jeder Tag wird einzeln geprüft. Bis 0.2.0 musste ein Fenster ganz zwischen 0 und 24 Uhr Ortszeit liegen, zu jeder seiner Uhrzeiten an 60 % der Tage 3 dB über dem Tagesmedian sein und im mittleren Tagesprofil zwei scharfe Kanten haben. Unbemerkt blieben deshalb meist Verbraucher, die nachts nach Zeitplan laufen, Fenster von 12 h und mehr und Quellen, deren Zeiten etwas schwanken. Gemessen mit künstlichen Fenstern auf echten Pegelreihen (Stationen 331 und 332, zwölf Bänder, je 7 Tage), gefunden in %:

| Fenster in Ortszeit, 6 dB höher | 0.2.0 | 0.3.0 |
| --- | --- | --- |
| 18–20 Uhr | 96 | 94 |
| 20–23 Uhr | 96 | 97 |
| 06–17 Uhr | 32 | 92 |
| an oder über Mitternacht: 21–24, 00–03, 22–02, 22–06 und 23–06 Uhr | 0 bis 3 | 64 bis 94 |
| ab 12 h: 08–20, 06–19, 16–08 und 08–07 Uhr | 0 | 67 bis 92 |
| alle zwölf Fenster im Mittel | 19 | 86 |
| dieselben, 4 dB höher | 13 | 67 |
| dieselben, 10 dB höher | 24 | 95 |
| Zeiten schwanken um ± 40 min, an 80 % der Tage aktiv | 8 | 72 |
| Beginn auf ± 20 min pünktlich, Ende um ± 2 h verschieden | 6 | 80 |
| Zufall: jeder Tag um eine beliebige Zeit verschoben | 0 | 1 |

- **Fehlende Fenster:** Bei 6 dB meldet 0.3.0 fast immer etwas, manchmal aber mit anderen Zeiten: Bei 18–20 Uhr folgt in den übrigen Fällen im selben Band direkt danach eine echte abendliche Quelle, beide zusammen ergeben z. B. 18:00–22:40 Uhr. Bei 00–03 Uhr nennt der Helfer an Station 331 meist 01:00 als Beginn, weil die Tagesdateien dort die Stunde davor nicht enthalten.
- **Mehrere Fenster am Tag:** Die Suche fasst zunächst auch zwei Fenster mit kurzer Pause zusammen, aus 06–12 und 18–24 Uhr würde 18–12 Uhr. Sie teilt deshalb jedes Fenster an Pausen ab 1 h, in denen der Pegel um mindestens die halbe Höhe und 3 dB sinkt. Bis zu sechs Fenster von je 2 h am Tag findet sie so einzeln.
- **Natürlicher Nachtanstieg:** Den Tag nur zum Ring zu schließen, reicht nicht. Nachts steigt das Rauschen der unteren Bänder jeden Tag zur selben Zeit; ein solcher Anstieg um 8 bis 12 dB ohne jede Quelle würde in 40 bis 86 % der Fälle gemeldet. Er verläuft aber allmählich. Deshalb entscheiden die Kanten der einzelnen Tage: Bei 8 dB bleiben 0 bis 4 %, bei 12 dB 0 bis 1 %. *Grenze:* Ein schwacher Anstieg um 4 dB wird noch in 4 bis 21 % der Fälle gemeldet, vor allem auf 160 und 60 m, weil dort schon das Rauschen selbst von Messung zu Messung um die halbe Höhe springt.
- **Beginn und Ende zusammen:** Viele Quellen sind nur auf einer Seite pünktlich. Der Störer auf 80 m in Bayreuth begann in KW 48 an allen sieben Abenden höchstens eine Stunde vor oder nach 19:20 Uhr, endete aber nur an zwei Abenden so nah an 23:50 Uhr. Deshalb müssen 60 % aller Kanten scharf sein, nicht 60 % auf jeder Seite.
- **Ergebnis auf echten Daten:** In 380 Bandwochen (je 7 Tage, um einen Tag versetzt; zehn Bänder des Berichts, 14.11.–24.12.2026) findet der Helfer 39 Fenster statt 6. Auf 80 m in Bayreuth meldet er die abendliche Quelle in 16 von 21 Wochen (vorher in 3), auf 160 m in Kronach eine abendliche in allen 12 (vorher in 3), auf 15 m in Kronach in 6 von 12 eine, die morgens gegen 07:10 Uhr einschaltet. Fraglich sind zwei Fenster auf 60 m (3,0 dB, 15:30 bzw. 16:00 bis 09:50 Uhr), eher Ausbreitung.
- **Zeitbereiche:** Sie umfassen nur noch die Tage, an denen der Pegel im Fenster mindestens um die halbe Höhe über den Pausen lag, und auch die Nacht vor dem ersten Tag. Bis 0.2.0 galten alle Tage mit Messwerten als aktiv. Dauer, Priorität und Gruppierung der Störbilder (7k) folgen dem. Tage mit zu wenigen Messungen stehen in `nicht_ausgewertet`. Die Kennzahlen `tage_aktiv`, `beginn_scharf` und `ende_scharf` ersetzen `anteil_tage`.
- **Dämmerung:** Beginnt ein Fenster mit dem Sonnenuntergang und ist die Quelle schon als DAEMMERUNGSSTOERER gemeldet, entfällt es. Ohne diese Regel stünde dieselbe Beleuchtung in 89 bis 98 % der Fälle zweimal im Bericht, jetzt in 0 bis 5 %.
- **Photovoltaik:** Der Hinweis verlangt zusätzlich zu r ≥ 0,4, dass der Zufall einen solchen Zusammenhang in höchstens 5 % der Fälle ergäbe (`tagesgang.max_p_irradiance`). Ohne jeden Zusammenhang erscheint er damit in 2 bis 6 % der Fälle; bis 0.2.0 waren es bei 4/5/7/10/14 Tagen 35/25/16/13/7 %. Folgt die Störung dem Sonnenschein deutlich (r um 0,9), erscheint er in 41/59/84/90/99 %. Den Rangtest von wetterbezug nutzen jetzt beide Helfer (`zeitreihen.rangtest`). Für Photovoltaik fragt er einseitig, ob sonnige Tage stärker gestört sind, und rechnet bis acht Tage exakt über alle Vertauschungen. Zweiseitig läge p bei vier Tagen nie unter 0,083, der Hinweis könnte also nie erscheinen.

wetterbezug 0.3.1 (26.12.2026): Der Rangtest steht jetzt in `enams/zeitreihen.py`. Die Ergebnisse sind unverändert.

dcf77 1.0.0 (23.12.2026): Der Helfer ist an echten Messdaten geprüft und plausibel (8a, V04); Erkennung und Ergebnisse sind unverändert gegenüber 0.2.0. Als erster Helfer hat er die Erprobung verlassen. Begründung: (1) Die Pegel stimmen mit den offiziellen Messdaten auf enams.de überein, die erzeugten Diagramme sind plausibel. (2) Die als „Referenzsender aus“ gemeldeten Zeiten (Station 332, 14.11.–23.12.2026) decken sich mit dem Abschaltprotokoll der PTB ([Bulletin DCF77 2026](https://www.ptb.de/cms/fileadmin/internet/fachabteilungen/abteilung_4/4.4_zeit_und_frequenz/4.42/time_bulletins/dcf/log_2026.dcf), Abschaltungen über 2 min, UTC): Alle 68 gemeldeten Messungen liegen in einer veröffentlichten Abschaltung, es gibt keinen Fehlalarm; alle Abschaltungen ab 15 min sind erkannt. Nicht erkannt sind nur kurze Abschaltungen (≤ 13 min), die das 10-min-Messraster am Rand oder gar nicht trifft. (3) Gerätefehler (Träger und Rauschen brechen gemeinsam ein) liegen außerhalb der PTB-Abschaltungen und werden davon getrennt gemeldet. Nach dem 09.12. enthält das Protokoll beim Abruf am 23.12.2026 keine Einträge, und der Helfer meldet ebenfalls keine.

Rücksetzung 05.12.2026: luecken, dcf77, zeitversatz, kalibrierung und standort standen seit dem ersten Commit auf 1.0.0 und gehen einmalig von 1.0.1 auf 0.1.1 zurück. Alle Helfer waren damals noch in Erprobung. 1.0.0 bekommt ein Helfer erst, wenn sein Punkt in 8a erledigt ist: Seine Ergebnisse sind an echten Messdaten geprüft, möglichst gegen eine unabhängige Referenz (z. B. Messdaten auf enams.de, Abschaltprotokoll der PTB, Eingriffsprotokoll), und als plausibel bestätigt. Ein Einsatz genügt, wenn er die Fälle des Helfers abdeckt. Eine neue Helferversion mit geänderten Ergebnissen öffnet den Punkt wieder (8a). Ältere Berichte und Einträge der Wissensdatenbank nennen noch 1.0.0 bzw. 1.0.1; sie entsprechen inhaltlich 0.1.0 bzw. 0.1.1.

Versionsstand 26.12.2026, Programmversion 0.51.0: PATCH-Stufe für alle Helfer außer standort. Sie melden selbst, wenn die Daten für eine Prüfung nicht reichen (4a). Beispiel: Am ersten, nur teilweise gemessenen Tag eines Einsatzes (Station 331, 14.11.2026) galten Neigung und Kanten als „ohne Befund“, obwohl kein Tag genug Messwerte hatte. Die Merkmale sind auf KW 48 und vier weiteren Zeiträumen beider Stationen unverändert. Außerdem:

- **aenderung 0.4.2, sprung 0.4.1:** Durch den Nachbarvergleich Verworfenes steht im Protokoll. sprung prüft das Rauschen neben dem Band jetzt zuletzt, damit nur dasteht, was sonst gemeldet worden wäre.
- **breitband 0.4.1, kanten 0.2.1:** Messungen, die der eigene Funkbetrieb ausblendet, zählen nicht mehr als vorhandene Messungen.
- **wochengang 0.1.3:** `wochengang.min_weekend_days` entfällt. Der Wert 1 war wirkungslos, weil `min_weekends` = 2 mehr verlangt.

Versionsstand 26.12.2026, Programmversion 0.51.1: PATCH-Stufe für aenderung, linien, raster, dauertraeger, breitband, sprung, tagesgang und streuung sowie für das Verfahren `stoerbilder` (0.7.1). Funktionen, die mehrere Module brauchen, stehen nur noch in `enams/zeitreihen.py` und `enams/tagesauszug.py` (siehe „Muster in den Messdaten“). Die Merkmale und Störbilder sind auf KW 48 und vier weiteren Zeiträumen beider Stationen unverändert. Ein doppelter Messzeitpunkt bricht die Auswertung nicht mehr mit einem Fehler ab: Die erste Messung zählt.

Versionsstand 26.12.2026, Programmversion 0.51.2: PATCH-Stufe für raster, dauertraeger, aenderung, linien, breitband, kanten, tagesgang, wochengang, streuung, sprung, wetterbezug und eingriffe sowie für das Verfahren `stoerbilder` (0.7.2). Ihre Texte stehen jetzt in `enams/texte.py`, die steuernden Angaben in festen Feldern von `Merkmal` (siehe Grundsätze). Merkmale, Texte, Kennzahlen und Störbilder sind unverändert. luecken, dcf77, zeitversatz, kalibrierung und standort behalten ihre Version: Ihre Regeln und bisher auch ihre Texte liegen in `enams/merkmale.py`, die Helferdateien sind unverändert.

Versionsstand 26.12.2026, Programmversion 0.51.3: Kein Helfer steigt. Neu ist nur, wie sie gefunden und aufgerufen werden: Der Helfer nennt seine Kategorien als einzige Stelle, und jeder läuft je Bericht einmal statt einmal je Kategorie (7h). Im Katalog entfallen `erkennung.funktion` und `erkennung.helfer`; Inhalt und Version der Einträge bleiben. Merkmale, Kennzahlen und Störbilder sind unverändert.

Versionsstand 26.12.2026, Programmversion 0.52.0: Kein Helfer steigt. Sie bekommen auf der Kommandozeile jetzt dieselben Eingaben wie im Bericht (siehe „Kommandozeile“ unten); die Merkmale des Berichts sind unverändert.

Versionsstand 26.12.2026, Programmversion 0.53.0: PATCH-Stufe für die zwölf Helfer mit Parametern (raster, eingriffe, aenderung, linien, tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten, dauertraeger) und für das Verfahren `stoerbilder` (0.7.3). Sie bekommen ihre Parameter fertig gemischt und die bekannten Sender aus der Frequenzliste (siehe „Parameter und Frequenzen“). Merkmale, Kennzahlen und Störbilder sind unverändert. In sechs Katalogeinträgen sind falsche oder veraltete Parameternamen berichtigt.

Versionsstand 27.12.2026, Programmversion 0.54.0: Kein Helfer steigt. Neu ist die Version der Grundlagen (0.1.0, siehe Grundsätze).

**Parameter und Frequenzen (ab Programmversion 0.53.0)**

- **Eine Quelle je Wert:** Die Voreinstellung eines Helfers steht in seinem `STANDARD`. `config.default.json` zeigt dieselben Werte; `test_default_datei_zeigt_jede_voreinstellung` vergleicht beide vollständig. Dasselbe gilt für `interference_patterns`, `review`, `cache` und die Datenquellen. Werte ohne Voreinstellung im Code stehen nur in `config.default.json`, z. B. `bands_khz`, `ft8_khz`, `dcf77`, `findings` und `raster.sources`.
- **Eine Stelle zum Mischen:** `konfig.abschnitt` legt über die Voreinstellung den Abschnitt der Konfiguration und darüber die Werte des Aufrufs. Unbekannte Schlüssel der Konfiguration lässt es weg. Ein Helfer meldet seinen `STANDARD` in `@helfer(…)` an und bekommt die fertigen Parameter als zweites Argument (`pruefe(k, p)`). Andere Stellen holen sie mit `helfer.parameter(cfg, name)`.
- **Bekannte Frequenzen** stehen nur in `wissen/frequenzliste.yaml`: Rundfunkbänder, Sender im Langwellenbereich, Einträge zur Bewertung der Linien und feste Kanalraster. Eine eigene Liste braucht alle drei Abschnitte (leer: `[]`) und wird mit `knowledge.frequency_list` gewählt. Stehen die entfallenen Schlüssel `raster.known`, `linien.known_khz` oder `broadcast_khz` noch in einer lokalen Datei, wirken sie nicht mehr, und beim Laden erscheint ein Hinweis.
- **Nachvollziehbarkeit:** Protokoll des Berichts und JSON der Helfer nennen Datei, Version und SHA-256 der Frequenzliste.
- **Konstanten im Code** bleiben nur reine Rechengrößen, z. B. `GIPFEL_BIN` in linien.

**Helfer „raster“: Störer im Frequenzraster**

Viele Störquellen erzeugen Linien im festen Abstand, etwa alle 20 kHz als Oberwellen eines Schaltnetzteil-Takts. Der Abstand hängt von der Quelle ab und wird deshalb nicht vorgegeben, sondern aus den Daten bestimmt (Suchbereich 2–200 kHz, konfigurierbar).

Suchbereich: Bis 0.3.2 untersuchte der Helfer nur die ausgewählten Bänder des Berichts. Ab 0.4.0 liest er die Tagesdateien selbst und durchsucht den ganzen Messbereich in Fenstern von 2 MHz, versetzt um 1 MHz (`raster.window_khz`, `raster.window_step_khz`), je Fenster und Messung höchstens ein unbekanntes Raster. Die Tage laufen parallel (`raster.workers`, 0 = Anzahl Prozessorkerne). Grund: Ein Kamm, der über ein schmales Band hinausreicht (z. B. 61 kHz über 12–31 MHz), hat im Band allein zu wenige Rasterplätze (20 m: 6 von mindestens 8), im Fenster um das Band aber genug. Ruft man den Helfer mit Spektren eines einzelnen Bands auf (Kommandozeile, Tests), ist das Band das einzige Fenster.

1. Rauschboden je Messung als gleitender Median (30 kHz), Spitzen = lokale Maxima mehr als 6 dB darüber.
2. Spitzen auf bekannten Kanalrastern (Rundfunk Lang- und Mittelwelle 9 kHz, ab 0.4.0 Kurzwellen-Rundfunkbänder 5 kHz, ab 0.7.0 CB-Funk 10 kHz) zählen und aus der weiteren Suche nehmen. Ein unbekanntes Raster, dessen Linien überwiegend im Bereich eines bekannten liegen und dessen Abstand ein Vielfaches oder Teiler davon ist, wird nicht gemeldet.
3. Für jeden Kandidatenabstand die Phasenkohärenz der übrigen Spitzen berechnen, gewichtet mit ihrer Leistung, ab 0.4.0 gedeckelt auf das Zehnfache des Medians (`raster.weight_cap`); der größte Abstand mit nahezu maximaler Kohärenz ist der Kandidat (Teiler sind ebenfalls kohärent).
4. Abstand und Lage durch Anpassen einer Geraden f = f0 + n·d an die zugeordneten Linien verfeinern. Es müssen mindestens 8 verschiedene Rasterplätze belegt sein (`raster.min_teeth`); bis 0.3.2 zählten Spitzen, sodass mehrere Spitzen am selben Platz (breite Linie, Nachbarsignal) in schmalen Bändern Raster mit nur 4–6 Plätzen ergaben. Zufallstest (ab 0.4.0): Die Wahrscheinlichkeit, dass die N Spitzen des Fensters zufällig mindestens so viele Plätze treffen, darf höchstens 10⁻⁴ sein (`raster.max_chance_probability`; Binomialverteilung, je Spitze 2 · Toleranz / Abstand). Ohne ihn ergab die Suche über den ganzen Messbereich viermal so viele Merkmale, vor allem kleine Abstände mit wenigen Prozent Besetzung (bei 2 kHz Abstand trifft fast jede zweite Spitze einen Platz). Treffer des 61-kHz-Kamms liegen bei 10⁻⁵ bis 10⁻¹¹, Zufallsraster bei 10⁻³ bis 0,3.
4a. Grundraster (ab 0.4.0): Jedes Vielfache m·d des Kandidaten wird neu eingepasst. Ab 0.7.0 ist das Vielfache mit mindestens `min_teeth` Plätzen und der kleinsten Zufallswahrscheinlichkeit (Binomialtest) das Grundraster (Kennzahl `grundraster_faktor` = m), wenn sie mindestens um den Faktor 100 (`raster.fundamental_advantage`, 0 = aus) kleiner ist als die des Kandidaten. Bis 0.6.1 galt das größte Vielfache, das noch 75 % der Plätze des Kandidaten belegte; bei kleinen Abständen treffen viele fremde Spitzen zufällig einen Platz, das wahre Raster verfehlte dann die 75 %.
4b. Breite Linien: Findet dieser Durchlauf kein Raster, folgt ein zweiter auf dem über 2,7 kHz geglätteten Spektrum (`raster.smoothing_khz`) mit einer Schwelle von 3 dB (`raster.threshold_wide_db`), ab einem Abstand vom Dreifachen der Glättungsbreite. So ergibt eine breite, flache Linie genau eine Spitze.
5. Treffer desselben Rasters über alle Messungen und Tage zu einem Merkmal mit mehreren Zeitbereichen zusammenfassen. Gleiches Raster heißt: Abstand innerhalb der Toleranz um den Median des Rasters und überlappender Frequenzbereich; die Toleranz ist `raster.tolerance_spacing` (Default 0,5 %) oder die Messgenauigkeit des Abstands (Linienbreite / (Anzahl Linien · Abstand)), je nachdem, was größer ist; der Versatz zählt nicht, weil er bei großen Abständen von Messung zu Messung schwankt. Bei einem unbekannten Raster zählen nur Zeitbereiche mit mindestens zwei aufeinanderfolgenden Treffern derselben Linienform (schmal oder breit), einzelne Treffer gelten als Zufall. Vielfache eines bekannten Rasters werden nicht gemeldet. Ab 0.4.0 gehört bei einem unbekannten Raster auch ein Treffer mit einem ganzzahligen Teiler oder Vielfachen des Abstands bis 15 (`raster.max_divisor`, bis 0.6.1: 10) zum selben Merkmal. Ab 0.7.0 dürfen die Frequenzbereiche unbekannter Raster dabei bis 1 MHz auseinanderliegen (`raster.max_gap_khz`), sonst zerfällt ein Kamm mit einzelnen Lücken in mehrere Merkmale. Jeder Treffer behält seine Stufe (Abstand ≈ Grundabstand · m); Bezug der Gruppe ist der Abstand ihrer häufigsten Stufe (Median von Abstand / m), damit sich verschiedene Raster nicht über Ketten von Vielfachen verbinden und ein zufälliger erster Treffer den Bezug nicht festlegt. Gruppen desselben Rasters, die getrennt entstanden sind (der erste Treffer überlappte keine bestehende Gruppe im Frequenzbereich), werden zuletzt vereint. Gemeldet wird die Stufe mit den meisten Treffern; die übrigen Abstände werden umgerechnet.

Kennzahlen je Merkmal: Abstand in kHz (Median, kleinster und größter Wert), Versatz, erste und letzte Linie, Anzahl Linien (ab 0.4.0 belegte Plätze), Anhebung über dem Rauschboden, Anzahl Messungen, Tage und Zeitbereiche. Ab 0.4.0 bei unbekannten Rastern zusätzlich `kohaerenz_median`, `besetzung_median` (belegte Plätze / Plätze von der ersten bis zur letzten Linie), `teiler` (Treffer je Verhältnis gemeldeter / gemessener Abstand, z. B. `{"1": 16, "2": 1}`) und `grundraster_korrigiert` (Treffer, deren Abstand Schritt 4a angehoben hat) und `zufall_median` (Median der Zufallswahrscheinlichkeit). Die Prüfansicht zeigt Besetzung, Kohärenz und Teiler an der Marke (7n).

6. Relevanz (ab 0.4.0): Ein Rasterstörer betrifft die Amateurfunkbänder (alle aus `bands_khz`, auch nicht für den Bericht ausgewählte), in denen der Kamm in mindestens zwei Messungen eine Linie hat (Kennzahl `baender`: Band → Messungen). Seine Frequenzbereiche (`bereiche`) sind die Schnitte mit diesen Bändern; danach richten sich Marken in den Diagrammen, Störbilder und Priorität. Liegt er ganz außerhalb, wird er mit Schweregrad info und dem Zusatz „außerhalb der Amateurfunkbänder, nicht relevant“ gemeldet (`relevant` = false); er steht in Anhang B, geht aber in kein Störbild und nicht in die Zahl der Störer ein.

7. Linien (ab 0.5.0): Kennzahl `linien_mhz` mit den beobachteten Linien des Kamms, für die Marker an der zweiten Frequenzachse der Wasserfälle (7b). Die Linien aller Treffer werden gehäuft (Lücke über 1 kHz trennt); eine Häufung zählt, wenn sie in mindestens `raster.min_measurements` Messungen vorkommt, ihr Wert ist der Median. Bei einem Kamm in Amateurfunkbändern nur die Linien in diesen Bändern; bei Rastern außerhalb (nicht relevant) entfällt die Kennzahl. Aus Abstand und Versatz berechnete Linien wären zu ungenau: Beim 61-kHz-Kamm liegen Abstand und Versatz über die Messungen um rund ±0,12 kHz auseinander, bei 14 MHz (Ordnung 230) sind das rund ±28 kHz.

8. Absolute Lage (ab 0.7.0): Der Versatz gilt bei 0 Hz und ist dorthin extrapoliert; bei hohen Frequenzen ist er beliebig (Hauptkamm bei DR4W: je Messung zwischen −15 und +15 kHz, Vorhersage der Linien im Mittel 5,5 kHz daneben). Deshalb passt der Helfer f = f_ref + n·d an die beobachteten Linien aller Bereiche an, die in mindestens 5 % der Messungen vorkommen (`raster.reference_min_fraction`). Kennzahlen: `bezugslinie_khz` (angepasste Linie in der Mitte), `bezugslinie_streuung_khz` (Effektivwert der Abweichung der Linien vom Raster) und `abstand_genau_khz`. Sie fehlen, wenn die Linien kein festes Raster bilden, z. B. bei driftenden Schaltnetzteilen. Beim Vergleich ist der Frequenzfehler der Station zu beachten (rund 0,4 kHz bei 28 MHz, 8a). `versatz_khz` bleibt erhalten.

9. Bekannte Störquellen (ab 0.7.0): `raster.sources` enthält Quellen mit festem Raster (`name`, `spacing_khz`, `offset_khz`, `tolerance_khz`, `tolerance_ppm`, `min_share`). Liegen mindestens 75 % der Linien aus Schritt 8 innerhalb der Toleranz auf dem Raster und ist das nicht durch Zufall zu erklären, nennt das Merkmal die Quelle, z. B. „passt zu 100-Mbit-Ethernet (335 von 339 Linien)“, Kennzahl `quelle`. Eingetragen ist 100-Mbit-Ethernet: ungerade Vielfache von 125 MHz/2047/4 = 15,266 kHz, Toleranz 0,5 kHz und 60 ppm. Es zählt die absolute Lage; ein Kamm mit gleichem Abstand an anderer Lage passt nicht. Der Hinweis nennt die Art der Quelle, kein bestimmtes Gerät. Geprüft: Hauptkamm in Kronach 85 von 85, Bayreuth 103 von 112, DR4W 335 von 339 Linien; kein anderer Kamm der drei Standorte erhält den Hinweis.

Zwischenspeicher (ab 0.5.0, Programmversion 0.21.0): Die Treffer je Tagesdatei (Schritte 1–4a über den ganzen Messbereich, etwa 0,5 s je Messung und Prozessorkern) speichert der Helfer in `daten/cache/raster/` (`enams/zwischenspeicher.py`; Konfiguration `cache.enabled`, Default an, und `cache.directory`, Default `daten/cache` relativ zum Projektordner, im Container `/app/daten/cache`). Ein Eintrag je Tagesdatei, gzip-komprimiertes JSON, Name `<Tagesdatei>_<Schlüssel>.json.gz`. Der Schlüssel enthält die SHA-256 der Tagesdatei und ihrer Ergänzung (4a; erst ab 0.7.2), die SHA-256 der Quelltexte von `raster.py` und der Einleseroutine (`quellen/csv_dateien.py`) sowie die Parameter (ohne `workers`) und die bekannten Raster. Damit greift kein veraltetes Ergebnis: Eine nachgeladene oder ergänzte Tagesdatei, eine Codeänderung (auch ohne neue Versionsnummer) oder andere Parameter ergeben einen neuen Schlüssel. Der Hauptprozess liest zuerst die vorhandenen Einträge; nur fehlende Tage gehen an die parallelen Prozesse. Beim Schreiben entfallen ältere Einträge derselben Tagesdatei. Schlägt das Schreiben fehl (z. B. Ordner schreibgeschützt), rechnet der Helfer ohne Speicher weiter. Der Ordner darf jederzeit gelöscht werden. Die Merkmale sind mit und ohne Speicher gleich (geprüft auf KW 48). Die Tests lesen die Tagesdateien ohne Ergänzung und nutzen den eigenen Ordner `daten/cache/tests/`, damit sich ihre Einträge und die des Programms nicht verdrängen.

Version 0.2.0: Bis 0.1.0 entstand bei jeder kleinen Drift von Abstand oder Versatz ein neues Merkmal; auf den Testdaten (KW 48, Bänder 160–10 m) waren das 103 Merkmale, davon die meisten für ein einziges Raster von rund 61 kHz auf 10 m. Seit 0.2.0 ist dieses Raster ein Merkmal (625 Messungen an 7 Tagen), insgesamt bleiben 23.

Version 0.3.0: Breite, flache Linien werden erkannt. Testfall 160 m, 29.11.2026 11:00–12:50 UTC: Linien im Abstand 15,97 kHz, jeweils 3–4 kHz breit und nur 3–6 dB über dem Rauschboden; bis 0.2.0 lagen sie unter der Schwelle von 6 dB. Auf KW 48 (Bänder 160–10 m) kommt dieses Merkmal hinzu, zwei Merkmale mit rund 76 kHz auf 160 m werden zu einem (breite Linien, 11 Messungen an 2 Tagen); weitere neue Merkmale entstehen nicht.

Version 0.4.0: Ein Kamm mit 86,03 kHz auf 10 m (Kronach, 14.11.2026, 14:40–16:20 UTC) wurde je Messung als 86, 43, 28,7, 12,3 oder 9,6 kHz erkannt und deshalb erst ab 15:50 UTC gemeldet. Ursachen: Ein bis drei starke Träger neben dem Kamm bestimmten über die Leistungsgewichtung die Kohärenz (15:50 UTC: ein Träger mit 38 dB, 71 % des Gewichts, genau zwischen zwei Linien; R(86 kHz) = 0,53, R(43 kHz) = 0,99), ein Teiler passt zusätzliche Träger leichter ein, und die Besetzung der Plätze wurde nicht geprüft (bei 86 kHz 85–100 %, bei den Bruchteilen 12–59 %). Mit Gewichtsdeckel, Grundraster nach Besetzung und Gruppierung über Teiler ergibt jede Messung von 14:40 bis 16:20 UTC rund 86 kHz. Auf allen drei Einsätzen (Kronach, Bayreuth, DR4W bis 15.12.2026, zehn Bänder) bleiben 56 statt 135 Rasterstörer; 57 frühere sind wiedergefunden (gleicher Zeitbereich, gleicher Abstand oder ganzzahliges Verhältnis), 44 waren Scheinraster mit mehr Spitzen als Plätzen, die übrigen 34 gehen größtenteils im 61-kHz-Kamm auf (z. B. 5,088 = 61/12 und 4,362 = 61/14 kHz, 197–200 kHz an der Suchgrenze) oder sind der 61-kHz-Kamm in 15 m und 20 m, wo nur 6–7 Plätze ins Band passen (bis 0.3.2 als 30,5 bzw. 20,4 kHz gemeldet). 25 Merkmale sind neu, fast alle mit 2–8 Messungen und geringer Besetzung (Median 0,4). Grenzfall: Treffer mit 86,47 kHz (17:50–18:40 UTC) liegen 0,5 % neben 86,03 kHz, also genau an `raster.tolerance_spacing`. Diese Zahlen gelten für die Suche nur in den Bändern.

Mit der Suche über den ganzen Messbereich (Fenster, Zufallstest, Relevanz) ergeben dieselben Einsätze 129 Rasterstörer, davon 104 in Amateurfunkbändern (Kronach 14, Bayreuth 70, DR4W 20) und 25 außerhalb (info). Der 61-kHz-Kamm bei DR4W reicht über 10–31 MHz und betrifft 30, 20, 17, 15, 12 und 10 m statt nur 10 m; der 86-kHz-Kamm in Kronach erscheint auch auf 20–12 m, ein Kamm mit 58,26 kHz auf 160 und 80 m (610 Messungen). Mehr Merkmale als mit der Suche nur in den Bändern (56) gibt es vor allem auf 160, 80, 17 und 12 m. Laufzeit: etwa 0,5 s je Messung und Prozessorkern; Kronach (19 Tage) 5,4 min auf 12 Kernen, die Testsuite 4,6 statt 2,4 min.

Geprüft: Ohne Vorwissen findet der Helfer auf der Mittelwelle nachts (30.11.2026, Station 332) ein Raster von 9,000 kHz mit Versatz 0 und rund 70–90 Sendern – genau das europäische Kanalraster; mittags verschwindet es, weil die Raumwelle gedämpft ist. Ein künstlicher Störer mit Linien alle 20 kHz wird mit 20,00 kHz und richtiger erster Linie erkannt. Im Berichtsmodul untersucht der Helfer ab 0.4.0 den ganzen Messbereich (bis 0.3.2 die ausgewählten Bänder des Berichts).

**Helfer „aenderung“: geschaltete Breitbandstörer**

Ein Gerät, das ein- und ausgeschaltet wird, hebt den Rauschboden eines oder mehrerer Bänder schlagartig an und senkt ihn später ebenso schlagartig wieder ab; im Wasserfall erscheint ein Rechteck. Ausbreitung ändert sich dagegen allmählich. Der Raster-Helfer sieht solche Störer nicht, weil er Linien innerhalb einer Messung sucht und keine Änderungen über die Zeit.

1. Pegel je Messung und Band = Median über alle Bins (robust gegen einzelne Signale).
2. Kanten: Median der 3 Messungen nach einem Zeitpunkt minus Median der 3 davor (`aenderung.window`). Kandidat ab 3 dB (`aenderung.threshold_db`), wenn beide Fenster lückenlos sind und der größte Einzelschritt mindestens 40 % des Sprungs ausmacht (`aenderung.min_steepness`). Die Kante liegt beim größten Einzelschritt.
3. Ereignis = Anstieg und der nächste Abfall, nach dem der Pegel wieder beim Ausgangswert liegt (Abweichung höchstens 1,5 dB oder 30 % des Anstiegs). Dauer mindestens 3 Messungen und höchstens 24 Stunden (`aenderung.max_duration_h`; bis 0.2.0 12 Stunden). Was länger anhält, ist Sache des Helfers sprung (dauerhafte Stufe ab 24 h). Dazwischen liegt der Pegel im Median mindestens 3 dB über dem Ausgangswert, und mindestens 80 % der Messungen liegen über der halben Sprunghöhe (`aenderung.min_plateau`). So bleiben einzelne Spitzen in unruhigen Phasen außen vor. Ab 0.4.0 müssen Anstieg und Abfall im selben lückenlosen Abschnitt liegen; ein Abfall nach einer Datenlücke oder nach mehr als 24 Stunden zählt nicht als Gegenstück und verdeckt kein offenes Ereignis.
3a. Offene Ereignisse (ab 0.2.0): Ein Anstieg ohne passenden Abfall, nach dem der Pegel bis zum Ende des lückenlosen Abschnitts oben bleibt, ist ein Ereignis mit offenem Ende; der Abschnitt endet mit den Daten, an einer Datenlücke (mehr als 1,5 Messschritte) oder an einer Messung ohne Pegel. Umgekehrt ist ein Abfall ohne Anstieg seit Beginn des Abschnitts ein Ereignis mit offenem Beginn. Es gelten Mindestdauer, Anhebung und Plateau aus Schritt 3, die Höchstdauer nicht, weil die Dauer unbekannt ist. Nicht offen ist ein Ereignis, wenn im Abschnitt eine Gegenflanke von mindestens der halben Sprunghöhe liegt, wenn die Flanke nur zum Pegel vor einer Gegenflanke zurückführt (Einbruch; ab 0.4.0 höchstens 24 Stunden auseinander) oder wenn der Pegel ohne Störer unter dem üblichen Rauschboden liegt (10-%-Quantil des Bandpegels minus Rückkehr-Toleranz, `aenderung.open_floor_quantile`; ein Abfall weit darunter ist ein Gerätefehler). Text und Kennzahlen nennen `ende_offen` bzw. `beginn_offen` mit Grund (Ende bzw. Beginn der Daten, Datenlücke oder ab 0.3.3 eigener Funkbetrieb); das Differenzspektrum vergleicht dann nur mit der beobachteten Seite.
3b. Allmählicher Rückgang (ab 0.4.0): Liegt der Pegel am offenen Rand mindestens drei Messungen lang unter der halben Anhebung (gleitender Median über drei Messungen), ist die Rückkehr beobachtet, nur ohne scharfe Kante. Das Ereignis endet dann nach der letzten Messung über der halben Anhebung; Text „geht danach allmählich zurück“, Kennzahl `ende_allmaehlich`. Spiegelbildlich gilt das für den Beginn (`beginn_allmaehlich`). Weil die Dauer bekannt ist, gilt die Höchstdauer. Welche Anstiege als Ereignis zählen, ändert sich dadurch nicht: Das Plateau wird weiter bis zum Rand geprüft.
4. Ereignisse mehrerer Bänder mit gleichen Schaltzeiten (± 2 Messschritte) und gleicher Art (geschlossen, Ende offen, Beginn offen) werden ein Merkmal.
4a. Nachbarvergleich (ab 0.4.0): Ein Breitbandstörer endet nicht an der Bandgrenze, Amateurfunkverkehr oder ein breites Funksignal im Band dagegen schon. Je Messung wird das Rauschen unter und über dem Band bestimmt: 10 kHz Abstand (`aenderung.beside_gap_khz`), Breite wie das Band, mindestens 150 kHz (`aenderung.beside_width_khz`), je Block von 10 kHz (`aenderung.beside_block_khz`) das untere Quartil der Bins, davon der Median. Während des Ereignisses muss es im Mittel beider Seiten um mindestens 25 % des Anstiegs im Band steigen (`aenderung.beside_min_fraction`). Bei Ereignissen in mehreren Bändern genügt ein Band. Fehlen Daten neben einem Band, wird das Ereignis ohne diese Prüfung gemeldet. Dieselben Pegel neben dem Band nutzt der Helfer sprung. Ein verworfenes Ereignis steht ab 0.4.2 im Protokoll (`verworfen`).
5. Differenzspektrum je Band (während minus davor und danach): Hat es eine deutliche Periode (Maximum der Autokorrelation ≥ 0,4 über mindestens 8 Perioden), steckt im Störer ein Kammspektrum; die Periode steht in Kennzahlen und Text. Ab 0.4.0 muss sich das Maximum um mindestens 0,2 von seiner Umgebung abheben (`aenderung.min_period_prominence`). Bis 0.3.3 zählte auch der abfallende Rand der Autokorrelation an der unteren Suchgrenze von 2 kHz; Perioden um 2,1 kHz in älteren Berichten sind deshalb keine Kämme.

Kennzahlen: Bereiche mit Anstieg im Band und daneben (und Periode), größter Anstieg, Frequenzumfang, Dauer, Wochentag, Messungen.

Ergebnis auf KW 48 (Bänder 160–10 m): 11 Merkmale. Darunter sind die Katalogbeispiele 80 m 23.11. 17:50–21:30 und 24.11. 18:20–21:10 sowie 80 m 26.11. 10:20–11:30. Dazu kommt das Ereignis 29.11. 14:50–16:30 gleichzeitig in 160, 80, 60, 30, 17 und 15 m mit bis zu 19 dB. Die bis 0.3.3 genannte Periode von 2,10 kHz war keine (Schritt 5). Abends schaltet auf 80 m und 40 m häufig etwas für 1–3 Stunden. Weil die Schaltzeiten zwischen den Bändern um mehr als 20 Minuten abweichen, bleiben das getrennte Merkmale.

Ergebnis 0.2.0 (16.11.–07.12.2026): Die geschlossenen Ereignisse sind unverändert (38). Neu ist ein Ereignis mit offenem Ende ab 06.12. 15:10 UTC in 160 m (+17,3 dB) und 80 m (+6,6 dB) bis mindestens 07.12. 11:10 UTC, danach Datenlücke. Der Pegeleinbruch am 27.11. 07:10 UTC (alle Bänder rund 20 dB unter dem Rauschboden, danach Datenlücke) erscheint nicht als offenes Ereignis.

Ergebnis 0.3.0 (13.11.–07.12.2026, KW 48 und 30.11.–07.12., alle Bänder): Die Merkmale sind identisch mit 0.2.0 (53, 14 und 11). Es gibt acht Paare aus Anstieg und passendem Abfall mit 12–24 h Abstand, etwa 12 m 22.11. 17:00 bis 23.11. 08:30; keines ist ein Rechteck. Dazwischen liegt der Pegel im Median nur 0,5–2,9 dB über dem Ausgangswert und nur zu 12–65 % über der halben Sprunghöhe, es sind also zwei voneinander unabhängige Kanten. Die Höchstdauer war auf diesen Daten nie der Grund, ein Ereignis zu verwerfen; sie schließt die Lücke für künftige Störer, die 12–24 h laufen. Zeitbereiche ab einem Tag bekommen im Diagramm keine Markierung (7k). Ein Ereignis von genau 24 h oder ein Merkmal, dessen Bänder um bis zu zwei Messschritte versetzt schalten und zusammen auf 24 h oder mehr kommen, bleibt deshalb ohne Markierung; es steht dann nur in der Liste der Merkmale.

Ergebnis 0.4.0 (alle drei Einsätze bis 24.12.2026, Bänder 160–10 m): Kronach 4 statt 2 Merkmale, Bayreuth 42 statt 43, DR4W 7 statt 15; Perioden nur noch vier, alle in 160 m bei DR4W (4,27–4,88 kHz). Einordnung in 8a, V02.

**Helfer „linien“: Gemeinsam schaltende Linien im LF-Bereich**

Schaltnetzteile und Motorsteuerungen takten typischerweise mit 5–100 kHz. Ihre Oberwellen erscheinen im LF-Bereich 66–200 kHz als einzelne schmale Linien, die gemeinsam ein- und ausschalten; in den Bändern bilden dieselben Oberwellen einen Kamm, der dort oft nur wenige dB über dem Rauschen liegt. Der Helfer erkennt die Quelle im LF-Bereich und prüft den Kamm in den Bändern gegen. Der Befund ist das gemeinsame Schalten; die Grundfrequenz ist eine Deutung und braucht ab 0.3.0 einen Beleg.

1. Linien: Bins mindestens 10 dB über dem gleitenden Median (10 kHz) (`linien.threshold_db`), ±1 Bin Toleranz. Bekannte Sender (DCF77, DCF49, Langwellen-Rundfunk; Abschnitt `transmitters` der Frequenzliste, ±0,8 kHz nach `linien.known_tolerance_khz`) werden ausgelassen, ebenso im Helfer dauertraeger. Eine Linie muss zeitweise fehlen (höchstens 80 % der Messungen, `linien.max_fraction`) und mindestens einmal 3 Messungen am Stück anliegen; Dauerträger meldet sie nicht. Ab 0.3.0 braucht sie in mindestens der Hälfte ihrer Messungen ein eigenes Maximum (höchstens 2 Bins entfernt). Sonst ist sie die Flanke eines Nachbarsignals, z. B. von DCF49, die mit dessen Pegel über die Schwelle steigt.
2. Linien, die gemeinsam schalten (Jaccard-Ähnlichkeit der An-Zeiten ≥ 0,6, `linien.min_sync`), bilden eine Gruppe.
3. Genaue Lage (ab 0.3.0): Scheitel der Parabel durch das Maximum und seine beiden Nachbarbins, gemittelt über die Messungen, in denen die meisten Linien der Gruppe da sind. Echte Oberwellen liegen damit meist auf 0,1 Bin (30 Hz) genau auf ihrem Vielfachen.
4. Grundfrequenz (ab 0.3.0): Kandidaten sind alle Linien geteilt durch 1 bis 40, soweit das Ergebnis zwischen 2 und 100 kHz liegt. Liegen n von N Linien auf 0,1, 0,2 oder 0,5 Bins genau auf Vielfachen eines Kandidaten, ist die Zufallswahrscheinlichkeit die Binomialwahrscheinlichkeit für mindestens n − 1 der übrigen N − 1 Linien, summiert über alle mindestens so großen Kandidaten und mal drei für die drei Toleranzen. Es gilt der Kandidat mit dem kleinsten Wert. Passen andere etwa gleich gut (höchstens das Zehnfache), gilt der größte von ihnen: Eine fremde Linie passt oft zu einem Bruchteil der wahren Grundfrequenz, der dann eine Linie mehr erklärt. Einstufung:
   - gesichert, wenn mindestens drei Linien passen, der Wert höchstens 1 % beträgt (`linien.max_chance_probability`) und keine andere Frequenz etwa gleich gut passt, oder durch den Kamm in einem Band (Schritt 6);
   - möglich bis 20 % (`linien.max_chance_possible`). Der Text nennt dann die Frequenz „oder ein ganzzahliger Bruchteil davon“, denn zu zwei Oberwellen passt oft auch ein Vielfaches des Takts, zur 2. und 4. etwa das Doppelte. Zwei Linien allein sichern die Grundfrequenz deshalb nie;
   - sonst unklar: Der Text nennt keine Grundfrequenz und keine Ordnungen.
5. Quellen: Gruppen gehören zusammen, wenn sie dieselben Linien haben, alle um denselben Faktor bis 1 % verschoben (die Taktfrequenz wandert), oder dieselbe, mindestens mögliche Grundfrequenz auf 1 % genau. Die Grundfrequenz gibt die am besten belegte Gruppe vor.
6. Gegenprobe je Band und Zeitbereich: Differenzspektrum (während minus bis zu 6 Messungen davor und danach am selben Tag). Ab 0.2.0 zählt ein Vergleichsblock (davor bzw. danach) nur, wenn der Bandpegel dort nicht ebenfalls angehoben ist (höchstens 1,5 dB bzw. die halbe Anhebung über dem niedrigeren Block, `linien.ref_tolerance_db`). Sonst läuft der Störer im Band noch, z. B. weil die LF-Linie wegen wandernder Taktfrequenz früher verloren geht. Zwei Nachweise:
   - Kamm: Ist die Autokorrelation bei der Grundfrequenz um mindestens 0,5 höher als in den Tälern bei der halben und anderthalbfachen, ab 0.3.0 auch bei einem Drittel der Grundfrequenz (`linien.min_band_r`), gilt der Kamm im Band als nachgewiesen. Er sichert auch die Grundfrequenz: Beim Doppelten oder Dreifachen des wahren Abstands läge in einem der Täler ebenfalls eine Spitze. Ab 0.3.0 wird jede Gruppe in ihrer eigenen Zeit und mit ihrer eigenen Grundfrequenz geprüft, denn über eine wandernde Grundfrequenz gemittelt verwischt der Kamm.
   - Gleichlauf (ab 0.2.0): Der Bandpegel (Median über die Bins) hat am Beginn oder Ende des Zeitbereichs eine scharfe Kante von mindestens 3 dB (Kantenerkennung des Helfers aenderung, `linien.sync_db`) höchstens einen Messschritt neben der Schaltzeit der LF-Linien (`linien.sync_steps`) und liegt im Zeitbereich mindestens 3 dB über dem Vergleich. Das trägt auch, wenn der Kamm im Band verwischt ist: Wandert die Taktfrequenz, verschieben sich hohe Ordnungen um mehr als den Linienabstand (am 06.12. über Nacht um 0,6 %, bei 1,9 MHz also rund 12 kHz). Ab 0.3.0 muss das in mindestens der Hälfte der prüfbaren Zeitbereiche so sein (`linien.sync_min_fraction`). Vorher genügte einer: Mit zufällig verschobenen Zeitbereichen fand der Helfer so in 36 % der Fälle mindestens ein Band, jetzt in 10 %.

Kennzahlen: Einstufung der Grundfrequenz (`grundfrequenz`: gesichert, möglich, unklar), ihr Wert mit dem kleinsten und größten Wert der Gruppen, Zufallswahrscheinlichkeit (`zufall`), Linien mit Frequenz, Anhebung und Ordnung (leer = kein Vielfaches), Bänder mit Nachweis (`zeitbereiche` und `r` für den Kamm, `gleichlauf_zeitbereiche` und `gleichlauf_anhebung_db` für den Gleichlauf), Messungen, Tage, Zeitbereiche. Der Frequenzbereich (`bereiche`, ab 0.3.0) besteht aus dem Stück von der tiefsten bis zur höchsten LF-Linie und den Bändern mit Nachweis. Bis 0.2.2 reichte er von der tiefsten Linie bis zum höchsten Band mit Nachweis, z. B. 0,08 bis 29,7 MHz.

Eichung mit künstlichen LF-Spektren (je 600 Fälle; Oberwellen mit 5–60 kHz Takt; „fremde“ Linien schalten zufällig gleichzeitig):

| Linien der Gruppe | gesichert | möglich | gesichert ist: der Takt | ein Vielfaches | ein Bruchteil |
| --- | --- | --- | --- | --- | --- |
| 2 zufällige | 0 % | 4 % | – | – | – |
| 3 zufällige | 0,2 % | 7 % | – | – | – |
| 6 zufällige | 0,5 % | 8 % | – | – | – |
| 2 Oberwellen | 0 % | 80 % | – | – | – |
| 3 Oberwellen | 94 % | 6 % | 92 % | 8 % | 0 % |
| 4 Oberwellen | 98 % | 2 % | 99 % | 1 % | 0 % |
| 3 Oberwellen, 1 fremde | 65 % | 34 % | 90 % | 8 % | 2 % |
| 4 Oberwellen, 2 fremde | 88 % | 12 % | 96 % | 2 % | 2 % |

Grenze: Eine gesicherte Grundfrequenz ist nicht immer der Takt. Sind z. B. nur gerade Ordnungen sichtbar, liegt sie beim Doppelten; das ist aus der Lage der Linien nicht zu erkennen. Die Angabe „möglich … oder ein ganzzahliger Bruchteil davon“ trifft bei Oberwellen mit fremden Linien in 95 bis 100 % der Fälle zu.

Ergebnis auf KW 48: 3 Merkmale. Das wichtigste ist eine Quelle mit 15,98 kHz Takt (Oberwellen bei 79,9 und 95,8 kHz) am 25.11. 15:50–16:40, am 26.11. 11:10–14:10 und am 29.11. 10:50–13:40 und 14:20–17:10. Die beiden Linien allein belegen den Takt nicht (Zufallswahrscheinlichkeit 6 %), gesichert ist er durch den Kamm im 160-m-Band am 26.11. und 29.11. Es ist derselbe Kamm, den der Helfer raster mit 15,97 kHz findet (Version 0.3.0 am 29.11. im 160-m-Band, 0.7.3 am 26.11. 13:40–14:10 im ganzen Messbereich); der Bericht verknüpft beide seit Programmversion 0.50.0 als Doppelmeldung (7k). Die Quelle erklärt auch die DCF77-Bandbreitenabweichung an diesen Tagen (80 kHz liegt im 9,15-kHz-Fenster). Dazu kommen zwei Quellen ohne Nachweis in den Bändern: eine mit 5,32 kHz am 23. und 24.11. morgens, gesichert durch sechs Linien, und zwei Linien bei 90,1 und 120,0 kHz am 23.11. 08:20–15:20 mit der möglichen Grundfrequenz 30,02 kHz (10 %).

Ergebnis 0.3.0 je Kalenderwoche auf allen Einsätzen (Station 332 in Kronach, Bayreuth und bei DR4W, Station 331; 13.11.–24.12.2026): 32 statt 36 Merkmale, die Grundfrequenz ist bei 8 gesichert, bei 15 möglich und bei 9 unklar. Bis 0.2.2 stand sie bei allen 36.

- **Eine Quelle statt zwei:** Station 331 meldete am 15.11. 15,64 kHz und am 16.11. mit nur zwei der vier Linien das Dreifache, 46,91 kHz. Über den ganzen Einsatz ist es jetzt ein Merkmal mit 15,63 kHz, gesichert durch die Lage der Linien und den Kamm in 80 m.
- **06.12. ab 15:10 UTC:** Zwei Linien (153,8 und 160,0 kHz) schalten, und mit ihnen der Rauschboden in 160 m (+17,1 dB), 80 m (+7,3 dB) und 40 m (+5,5 dB). Die bis 0.2.2 dazu genannten 6,40 kHz waren falsch. Nach der genauen Lage der Linien sind es 6,15 kHz, bis zum Morgen 6,17 kHz; diesen Abstand zeigt ab 20:20 UTC auch der Kamm im 160-m-Band. Beide Tage zusammen ausgewertet, nennt der Helfer keine Grundfrequenz, weil die Linien über Nacht um 1 bis 1,5 kHz wandern; der Gleichlauf bleibt.
- **16.11.:** Linien bei 80,0, 120,0 und 160,0 kHz (Takt 40,01 kHz) schalten dreimal, der Rauschboden von 160 bis 17 m nur beim ersten Mal (14:30–15:40, Ereignis des Helfers aenderung). Das gilt nicht mehr als Gleichlauf.

**Kommandozeile**

Ab Programmversion 0.52.0 bekommt ein einzeln aufgerufener Helfer dieselben Eingaben wie im Bericht und findet dieselben Merkmale; nur Verweise auf Merkmale anderer Helfer fehlen. Bericht, Kommandozeile und Abbildungsskripte bauen den Kontext an einer Stelle (`enams/bericht/kontext.py`): `lade` aus Ordner, Zeitraum und Konfiguration, `aus_daten` aus schon geladenen Daten. Der Kontext verweist auf die geladenen Daten (`Kontext.daten`). Felder, die beide unverändert brauchen, stehen nur in der gemeinsamen Basisklasse `modell.Messzeitraum`.

- Gerätebuch: das neueste im Ordner der Tagesdateien oder `--equipment-log`. Standort und Grenzen des Einsatzes gelten wie im Bericht. Umfasst der Zeitraum mehrere Einsätze, bricht der Aufruf mit deren Liste ab, und `--deployment` wählt einen aus.
- Eingriffsprotokoll: aus der Konfiguration oder `--intervention-log`. Zeiten mit eigenem Funkbetrieb sind ausgeblendet.
- Netz und Gerätedatenbank nur auf Wunsch: `--fetch-weather` ruft Wetter und Gewitter ab, `--weather-file` und `--thunderstorm-file` lesen die Dateien eines Berichts, `--check-database` holt die Vergleichswerte für zeitversatz und kalibrierung. Ohne sie weichen tagesgang, wetterbezug und breitband vom Bericht ab; die Zeile „Eingaben: …“ (Fehlerausgabe) und `ausfall` im JSON nennen, was fehlt.
- `--range` ersetzt die Bänder des Berichts. raster sucht dann nur in diesen Bereichen, sonst wie im Bericht im ganzen Messbereich der Tagesdateien.
- Im JSON stehen alle Eingabedateien, auch die Ergänzungen aus der Gerätedatenbank, und unter `parameter` jetzt auch `findings` und `eingriffe`. Bis 0.51.3 war `parameter.merkmale` immer leer, weil der Abschnitt anders heißt. Ab 0.53.0 nennt `frequenzliste` die verwendete Liste mit Version und Prüfsumme.

Bis 0.51.3 baute die Kommandozeile einen eigenen Kontext ohne Gerätebuch und Eingriffe. eingriffe, zeitversatz und kalibrierung fanden dort nie etwas, eigener Funkbetrieb erschien als Störer, und raster durchsuchte nur 0,45–1,75 MHz. Für KW 48 der Station 332 fand er so 2 statt 47 Merkmale.

```sh
python -m enams.helfer list
python -m enams.helfer luecken --day-zips testdaten --from 2026-11-23 --to 2026-11-29
python -m enams.helfer raster  --day-zips testdaten --from 2026-11-30 --to 2026-11-30 --range 0.45-1.75 --json   # nur Mittelwelle
python -m enams.helfer aenderung --day-zips testdaten --from 2026-11-29 --to 2026-11-29        # Bänder aus report.bands
python -m enams.helfer linien    --day-zips testdaten --from 2026-11-26 --to 2026-11-26 --range 1.81-2.0
python -m enams.helfer tagesgang --day-zips testdaten --from 2026-11-13 --to 2026-12-03 --weather-file <Rohdaten-ZIP>
python -m enams.helfer breitband --day-zips testdaten --from 2026-11-23 --to 2026-11-29     # gesamter Messbereich
python -m enams.helfer dauertraeger --day-zips testdaten --from 2026-11-24 --to 2026-11-24  # mit Kammsuche, beim ersten Mal rund 30 s je Tag
```

```text
raster 0.3.1: 1 Merkmal(e), 1 Tag(e)
  1  RUNDFUNK_RASTER   info  Rundfunk Mittelwelle: Raster 9,000 kHz, 72 Linien, 0,531–1,602 MHz (118 Messungen an 1 Tag; 30.11. 00:00–08:50, 30.11. 12:10–23:00 UTC)
linien 0.3.0: 1 Merkmal(e), 1 Tag(e)
  1  OBERWELLEN_TAKTFREQUENZ  warnung  Linien im Langwellenbereich schalten gemeinsam (5. 79,9 kHz +18 dB, 6. 95,8 kHz +15 dB; 26.11. 11:10–14:10 UTC); Grundfrequenz 15,97 kHz, gesichert durch den Kamm im Band; Kamm nachweisbar in 1,81–2,00 MHz (26.11. 11:10–14:10)
```

**Muster in den Messdaten (Nachschlagewerk „Kurzwellen-Störungen in ENAMS-Messreihen“)**

Das Nachschlagewerk zur Klassifikation beschreibt elf Muster (M1–M11) und die Funktionen, mit denen sie sich aus den Messreihen berechnen lassen. Umgesetzt ist alles, was eine einzelne Station braucht; Muster, die mehrere ENAMS-Empfänger voraussetzen, bleiben außen vor.

| Muster | Inhalt | Helfer | Stand |
| --- | --- | --- | --- |
| M1 | Breitbandanhebung und Neigung des Rauschbodens gegen die Rural-Kurve (F1, F2) | breitband | neu 05.12.2026 |
| M2 | Schmalbandige Dauerträger (F3) | dauertraeger | neu 05.12.2026 |
| M3 | Kammspektren, Oberwellen einer Taktfrequenz | raster, linien, aenderung (Periode im Differenzspektrum) | vorhanden |
| M4 | Plateaus, scharfe Kanten, Notches an Amateurfunkbändern (PLC, VDSL; F5) | kanten | neu 05.12.2026 |
| M5 | Tagesgang: Sonne, Dämmerung, feste Uhrzeiten (F6, F7) | tagesgang | neu 05.12.2026 |
| M6 | Wochengang (F8) | wochengang | neu 05.12.2026 |
| M7 | Ereignisform: kurzer Impuls, scharf geschaltet oder allmählich | breitband (über den gesamten Messbereich), aenderung (je Band, gepaart) | breitband neu, aenderung vorhanden |
| M8 | Erhöhte Streuung (F9) | streuung | neu 05.12.2026 |
| M9 | Wetterbezug | wetterbezug | neu 05.12.2026 |
| M10 | Vergleich mehrerer Stationen | – | ausgenommen (mehrere Empfänger) |
| M11 | Dauerhafter Pegelsprung (F10) | sprung | neu 05.12.2026 |

Die Zerlegung des Spektrogramms in Teilquellen (F12, nichtnegative Matrixfaktorisierung) ist im Nachschlagewerk optional und noch nicht umgesetzt (8).

Gemeinsame Grundlagen stehen in `enams/zeitreihen.py`: Bandpegel je Messung (Median über die Bins eines Bandes), Tagesgang-Basislinie (Median je Tageszeit) und Tagesform (ohne den Pegel der Tage), scharfe Kanten (`kanten`), Folgen von Messungen und Zeitbereiche (`folgt`: mehr als 1,5 Messschritte sind eine Lücke; `laeufe`, `folgen`, `zeitbereiche`, `vereinigen`), das Zahlenformat aller Texte (`z`), MAD, die verdichtete Übersicht über den gesamten Messbereich in dB über Rural (ab 1,5 MHz, ohne Rundfunkbänder), die Tage, die ein Helfer als Ganzes beurteilen kann (`ganze_tage`: mindestens die Hälfte der Messungen; die übrigen stehen in der Kennzahl `nicht_ausgewertet`), und der Rangtest für zwei Zeitreihen (`rangtest`, für tagesgang und wetterbezug). `enams/tagesauszug.py` berechnet beim Einlesen, wofür das volle Spektrum eines Tages nötig ist: das Rauschen neben den Bändern (`nachbarpegel`, für aenderung und sprung) und die Linienkandidaten (`tageslinien`, für dauertraeger). `referenz.sonnenhoehe()` liefert die Sonnenhöhe je Zeitpunkt (NOAA). Der Kontext der Erkenner hat dafür drei neue Felder: `uebersicht` (verdichtete Tagesspektren), `traeger` (Linienkandidaten je Tag aus dem vollen Spektrum, beim Einlesen berechnet, weil nur dann alle Bins im Speicher sind) und `wetter` (stündliche Wetterdaten, falls abgerufen). Alle Parameter stehen im gleichnamigen Abschnitt von `config.default.json` (Quelle ist der Code, siehe „Parameter und Frequenzen“); die Rundfunkbänder kommen aus der Frequenzliste. Die Muster-Helfer melden Kategorien der Art stoerer und erscheinen im Bericht in der Störer-Tabelle.

- **tagesgang:** Tagsüber (Sonnenhöhe über 5°) gegen nachts (unter −6°). *Folgt der Sonne:* mindestens 3 dB höher am Tag und Korrelation mit max(sin Sonnenhöhe, 0) ab 0,7. Mit Wetterdaten wird der Tag-Nacht-Abstand je Tag mit der Sonnenscheindauer verglichen: sonnige Tage stärker = Photovoltaik (warnung), sonst bleibt Ausbreitung möglich (info). Nötig sind Spearman ab 0,4 und seit 0.3.0 p ≤ 0,05 (Rangtest, einseitig, mindestens 4 Tage). *Dämmerung zu Dämmerung:* nachts mindestens 3 dB höher, und der Anstieg am Abend ist an mindestens 60 % der Tage eine scharfe Kante höchstens 45 min vom Sonnenuntergang (die Raumwelle steigt allmählich). *Feste Uhrzeiten:* tägliches Fenster in Ortszeit (Europe/Berlin), siehe unten. Alle Formen brauchen mindestens 3 Tage.
  - *Suche (0.3.0):* im mittleren Tagesprofil (Median je Uhrzeit, jeder Tag um seinen Median bereinigt), das als Ring gilt: das Fenster, das sich am deutlichsten von der übrigen Zeit abhebt (zirkuläre binäre Segmentierung, [Olshen et al. 2004](https://doi.org/10.1093/biostatistics/kxh008)), danach im Rest das nächste. Sinkt der Pegel darin zwischendurch um mindestens die halbe Höhe und 3 dB, sind es zwei Fenster mit einer Pause (dieselbe Suche innerhalb des Fensters, mit umgekehrtem Vorzeichen). Ein Fenster darf über Mitternacht reichen und länger als 12 h dauern; dann nennt der Text zusätzlich die Zeit der Absenkung. Es liegt mindestens 3 dB über den Pausen; Fenster und Pausen dauern mindestens 60 min.
  - *Prüfung an jedem Tag (0.3.0):* Aktiv ist die Quelle, wenn der Pegel im Fenster mindestens um die halbe Höhe über den Pausen davor und danach liegt; nötig an 60 % der Tage und an mindestens drei. Beginn und Ende sind scharf, wenn der Pegel höchstens 60 min daneben (`tagesgang.edge_tolerance_min`) von einer Messung zur nächsten um mindestens die halbe Höhe springt. Von allen Kanten der aktiven Tage, Beginn und Ende zusammen, müssen 60 % scharf sein; Kanten in einer Messlücke oder am Rand der Daten zählen nicht mit.
  - *Grenze:* Täglicher Funkbetrieb zur selben Zeit ist von einer Störquelle nicht zu unterscheiden, denn einen Vergleich mit dem Rauschen neben dem Band wie bei aenderung und sprung gibt es hier nicht. Von den 39 Fenstern auf echten Daten (Versionsstand 0.3.0) betrifft das zwei auf 40 m in Kronach: Daneben steigt das Rauschen nur um 3 und 35 % der Höhe, bei den übrigen 37 um 65 bis 200 %.
- **wochengang:** Je Stunde der Ortszeit (06–18 Uhr) Median der Werktage minus Median des Wochenendes. Merkmal ab 3 dB, wenn 70 % der Stunden dieselbe Richtung zeigen und jede Woche für sich mindestens die halbe Schwelle erreicht. Mindestens zwei Wochenenden, sonst ließe sich ein Wochenmuster nicht von einer Änderung im Lauf der Woche trennen. Feiertage zählen als Werktage.
- **streuung:** Je Band und Tag MAD der Differenzen aufeinanderfolgender Messungen / √2. Auffällig ist ein Tag ab dem 2,5-Fachen des Medians aller Tage und mindestens 1 dB. *Gleiche Uhrzeiten (0.3.0):* In den Median geht jeder Tag nur mit den Uhrzeiten ein, zu denen auch der geprüfte Tag Messungen hat, und nur, wenn dort mindestens 36 Differenzen (`streuung.min_pairs`) vorliegen; nötig sind 3 solche Tage, der geprüfte eingeschlossen. Ein einzelner Schaltvorgang ändert den Wert kaum; Motoren, Dimmer oder Funken lassen ihn steigen. Zeitbereich ist der Teil des Tages mit Messungen (ab 0.2.0; an einem angebrochenen Tag z. B. 14:10–24:00 UTC, im Text vermerkt). *Tagesabschnitte (0.3.0):* Der MAD folgt der Mehrheit der Messungen, wenige unruhige Stunden ändern den Tageswert kaum. Deshalb prüft der Helfer je Band zusätzlich Abschnitte von 8 h (`streuung.section_hours`, 0 = aus), die alle 2 h beginnen, auch über Mitternacht, gegen dieselben Uhrzeiten der anderen Tage. Auffällig sind sie ab dem 3-Fachen (`streuung.section_factor`) und 1 dB. Abschnitte, die einen als Ganzes auffälligen Tag berühren, entfallen; überlappende Abschnitte eines Bandes ergeben ein Merkmal. Sein Zeitbereich ist der Teil, in dem die großen Differenzen am deutlichsten überwiegen; groß heißt über dem geometrischen Mittel aus typischer und gemessener Streuung. Beginn und Ende sind Schätzwerte (im Text „etwa“). *Leistung:* Eine künstliche Zusatzschwankung von 1,5/2/4 dB auf echten Pegelreihen (Stationen 331 und 332, je zehn Bänder) fällt bei 4 h Dauer in 15/23/57 % der Fälle auf, bei 6 h in 55/88/98 %, ab 8 h in 85 bis 100 %; mit ganzen Tagen allein wären es bei 6 h 1 bis 3 %, bei 12 h 5 bis 38 %. *Grenzen:* Kürzere Unruhe bleibt meist unerkannt, ebenso eine Quelle, die an den meisten Tagen zur selben Zeit läuft, denn sie bestimmt den typischen Wert mit. *Nächtliche Unruhe (0.3.0):* Nachts tragen die Bänder bis 10 MHz auch Störungen aus großer Entfernung, etwa von fernen Gewittern. Tritt die Unruhe dort fast nur bei Dunkelheit auf, erhält das Merkmal deshalb die Kennzahl `relevant` = False: Es gilt nicht als Störer, bildet kein Störbild und steht nur im Anhang (7f). Bedingung ist, dass höchstens ein Viertel seiner Differenzen aus der Zeit mit der Sonne über dem Horizont stammt oder dass dort die kleinen überwiegen; das zweite trifft ganze Tage, die allein wegen ihrer Nachtstunden auffallen. An einem Tag, an dem weitere Bänder auch am Tag unruhig sind, bilden die nur nachts unruhigen ein eigenes Merkmal. Eine Quelle vor Ort, die nur nachts läuft, kann der Helfer davon nicht unterscheiden; sie steht dann ebenfalls nur im Anhang.
- **sprung:** Binäre Segmentierung des Bandpegels nach Abzug der Tagesform (Median je Tageszeit über die um ihren Tagesmedian bereinigten Tage; so bleibt die Stufe zur richtigen Uhrzeit stehen). Kandidaten bis zur Tiefe 3, mindestens 24 h Daten auf beiden Seiten. Eine Stufe zählt ab 3 dB gegen den Tagesgang davor, wenn sie an mindestens 80 % der folgenden Tage mindestens zur Hälfte anhält; höchstens 3 Stufen je Band. Der Text nennt, bis wann der neue Pegel gilt (Rückkehr, nächste Stufe oder Ende des Zeitraums).
  - *Rückkehr (0.2.0):* Fällt der Pegel nach der Stufe bis zum nächsten Kandidaten wieder auf den alten Pegel (Teilung mit mindestens `min_return_hours` = 2 h je Seite, Gegensprung mindestens 3 dB, danach höchstens die halbe Stufe vom alten Pegel entfernt), wird die Stufe nur bis dort geprüft.
  - *Zeitpunkt und Dauer (0.3.0):* Die Mediane ändern sich in der Nähe der Stufe kaum, der Kandidat liegt deshalb oft Stunden daneben. Genau bestimmt beides die Mehrheit: Jede Messung zählt zu dem Pegel, auf dessen Seite der Mitte zwischen beiden sie liegt. Die Stufe liegt dort, wo die wenigsten Messungen auf der falschen Seite liegen. Ein Pegel dauert so lange, wie seine Messungen die des anderen am deutlichsten überwiegen: Einzelne Ausreißer beenden ihn nicht, ein Überschuss des anderen Pegels von 24 h schon. Liegt der Pegel danach noch mindestens 2 h wieder auf der alten Seite, ist das die Rückkehr; der Text lautet dann „bis … UTC, danach wieder auf dem Pegel davor“, Kennzahl `rueckkehr`. Die Mehrheit ersetzt die Suche nach einer scharfen Kante (0.2.0), die nur am Rand der Daten half und bei allmählichen Übergängen gar nicht.
  - *Stufe oder Ereignis:* Hält der alte oder der neue Pegel weniger als 24 h an, meldet sprung nichts: Das ist ein geschaltetes Ereignis, für das aenderung zuständig ist (auch mit offenem Ende).
  - *Zeitbereich (0.3.0):* die Zeit mit dem höheren Pegel, denn dann ist der Störer aktiv. Nach einem Anstieg reicht sie von der Stufe bis zu ihrem Ende (Rückkehr, nächste Stufe oder Ende des Zeitraums). Sinkt der Pegel, war der Störer vorher aktiv (Festlegung 25.12.2026): Dann zählt die Zeit vor der Stufe, frühestens ab der letzten Änderung davor, und wieder ab einer Rückkehr. Aus diesem Zeitbereich entstehen Störbild, Dauer und Priorität (7k). Zwei Stufen, die denselben hohen Pegel begrenzen, haben denselben Zeitbereich und zählen im Störbild nur einmal.
  - *Nachbarvergleich (0.4.0):* Funkbetrieb, etwa ein Contest über zwei Tage, hebt nur den Pegel im Band an. Eine Quelle, ein Gerätefehler oder ein Umbau ändert auch das Rauschen daneben. Der Helfer misst es auf jeder Seite wie die Stufe selbst, über dieselben Messungen gegen den Tagesgang davor. Im Mittel beider Seiten muss es sich um mindestens 40 % der Stufe in dieselbe Richtung ändern (`sprung.beside_min_fraction`). Welche Frequenzen neben dem Band zählen, legt aenderung fest (Schritt 4a dort: `beside_gap_khz`, `beside_width_khz`, `beside_block_khz`). Fehlen Daten auf einer Seite, entscheidet die andere; fehlen sie auf beiden, wird die Stufe ohne diese Prüfung gemeldet. Eine verworfene Stufe begrenzt keine andere: Der Zeitbereich einer echten Quelle läuft über einen Contest hinweg.
  - *Grenzen:* Ob ein höherer Pegel von einer Quelle vor Ort oder aus großer Entfernung stammt, erkennt der Helfer nicht (Beispiel im Versionsstand sprung 0.3.0 oben).
  - *Ergebnis 0.2.0:* Auf acht Zeiträumen zwischen 13.11. und 07.12.2026 (alle Bänder) sind alle Stufen gleich wie mit 0.1.0, auch 13.11.–03.12. und KW 48. Es entfallen nur die Stufen vom 06.12. (2200, 160, 80, 60 und 40 m), weil der Störer nach etwa 20 h wieder aus war.
- **wetterbezug:** Stundenwerte von Pegel und Wettergröße, ab 0.3.0 aus derselben Stunde (Bezugsstunde, 7d), jeweils ohne den üblichen Tagesgang und ohne langsame Änderungen über Tage (gleitender Median über 24 h abgezogen; Regen über 12 h am Stück fällt dadurch nicht auf, siehe Versionsstand 0.3.0). Bewölkung, Luftfeuchte und Wind: Spearman ab |r| = 0,5 bei mindestens 48 Stunden. Niederschlag: Pegel in Regenstunden mindestens 3 dB über trockenen Stunden, mindestens 6 Regenstunden. Seit 0.2.0 außerdem signifikant: p-Wert je Test aus der effektiven Stichprobengröße N / (1 + 2 Σₖ (1 − k/N) ρx(k) ρy(k)) mit den Autokorrelationen beider Rangreihen bis 24 h Abstand (Pyper & Peterman 1998; `zeitreihen.rangtest`), Niederschlag als Reihe Regen ja/nein; danach Benjamini-Hochberg über alle Tests des Laufs (Bänder × Größen, bei zehn Bändern 40), Befund ab q ≤ `wetterbezug.max_q` (0,05). Anlass: Bis 0.1.1 entstanden auf zwei Tagen Befunde mit entgegengesetzten Vorzeichen (12./13.12.2026: Luftfeuchte 40 m r = +0,66, 60 m r = −0,58), und ein Befund der Berichte vom 14./16.12. (Luftfeuchte 10 m und 12 m, r ≈ −0,6) war mit den später geprüften Wetterdaten nicht mehr vorhanden. Auf unabhängigen, glatten Zufallsreihen ergab nur |r| ≥ 0,5 in jedem Fall Scheinbefunde; eine effektive Stichprobe allein aus dem Abstand von einer Stunde (Bretherton et al. 1999) lieferte noch in 20 % der Tests p < 0,05, die Summe bis 24 h 2–6 % (2 bis 14 Tage). Stammen die Wetterdaten aus mehreren Stationen, nennt das Merkmal sie mit Anteil und warnt, dass der Wechsel der Station einen Zusammenhang vortäuschen kann (`wetter_gemischt`). Die Temperatur ist bewusst nicht dabei: Über wenige Wochen folgt sie dem Tagesgang und den Wetterlagen und ergab auf den Testdaten Scheinkorrelationen in allen Bändern.
- **breitband:** Übersicht über den gesamten Messbereich. *Kurzer Impuls:* höchstens 2 Messungen, in denen über mindestens 50 % der Blöcke und 3 MHz Breite der Pegel deutlich über den 6 Messungen davor und danach liegt. *Ereignis:* mindestens 3 Messungen über der Basislinie je Block und Tageszeit; Ereignisform scharf (Schaltvorgang) oder allmählich (Wetter, Ausbreitung), als Gegenprobe Gewitter in der Umgebung nach den Meldungen der Flughäfen (ab 0.4.0, 7d). *Grenze:* Die Schwelle (3 · MAD je Block) wächst mit der Dauer des Ereignisses. Eine Anhebung um 10 dB wird bis etwa 30 % des Zeitraums vollständig gefunden, bei 40 % je nach Schwankung des Rauschbodens noch ganz oder gar nicht; ab der Hälfte ist sie selbst die Basislinie. *Neigung:* Regressionsgerade gegen log10 f; ab −6 dB je Dekade bei einem Rauschboden mindestens 5,3 dB über Rural (Residential) ein Merkmal je Tagesfolge.
- **kanten:** Tagesmedian der Übersicht. Kanten ab 5 dB, scharf (größter Einzelschritt mindestens die Hälfte), an mindestens der Hälfte der Tage; steigende und fallende Kante im Abstand ab 1 MHz bilden ein Plateau. Notches: Amateurfunkband auf beiden Seiten mindestens 3 dB tiefer als daneben; Kanten an ihren Rändern gehören zur Notch. Ab zwei Notches lautet der Text „Muster von Powerline (PLC) oder VDSL“, sonst „technische Quelle?“.
- **dauertraeger:** Beim Einlesen je Tag aus dem vollen Spektrum alle Bins, die in mindestens der Hälfte der Messungen 6 dB über dem Rauschboden (Median von 64 Bins) liegen. Über den Zeitraum zählen Linien mit mindestens 80 % Anteil und höchstens 3 Bins Breite. *Gesamtbreite (0.4.0):* Zusätzlich darf das ganze Signal höchstens 5 Bins (rund 1,5 kHz, `dauertraeger.max_signal_width_bins`) breit sein. Dazu zählen alle an die Spitze angrenzenden Bins, auch unter 80 % Anteil, mit mindestens dem halben Anteil der Spitze (`width_fraction`) und höchstens 6 dB weniger Hub (`width_drop_db`). Ausgenommen sind Rundfunkbänder, FT8-Bereiche und bekannte Sender (Abschnitt `transmitters` der Frequenzliste, ± `known_tolerance_khz`). Kämme sucht der Helfer nicht selbst (ab 0.6.0). In Amateurfunkbändern entsteht je Linie ein Merkmal (höchstens 5 je Band), die übrigen Linien in Amateurfunkbändern fasst ein Merkmal zusammen. *Außerhalb der Amateurfunkbänder (0.3.0):* Linien außerhalb von `bands_khz` fasst ein eigenes Merkmal mit Kennzahl `relevant` = False zusammen (Text endet auf „nicht relevant“); es steht nur in Anhang B und bildet kein Störbild (7k). *Frequenzliste (0.2.0):* Jede Linie wird mit ±0,5 kHz (`dauertraeger.list_tolerance_khz`) gegen die zentrale Frequenzliste geprüft (7h). Das Merkmal einer Linie im Amateurfunkband nennt den passenden Eintrag oder „nicht in der Frequenzliste, Störer-Kandidat“. Das zusammenfassende Merkmal hängt an jede der stärksten Linien die Bezeichnung des Eintrags und zählt die Linien: zulässiger Nutzung zugeordnet, auffällig, ohne Eintrag (mit Frequenzen). Angezeigt wird ein auffälliger Eintrag vor einem zulässigen, sonst der schmalste; die Kennzahl `frequenzliste` enthält alle passenden Einträge. Auf 16.11.–12.12.2026 (Station 332) sind von 14 Linien außerhalb der Bänder 11 zulässiger Nutzung zugeordnet, 6933,2 kHz ist auffällig (Piratensender), 27891,6 und 27952,6 kHz haben keinen Eintrag und liegen auf dem Kamm mit 61 kHz Abstand. *Kammlinien (0.5.0, erweitert in 0.6.0):* Ein Störer-Kandidat in einem Amateurfunkband, der neben einer beobachteten Linie eines Kamms aus raster liegt, ist kein eigener Störer. Der Abstand darf 0,7 kHz + 15 ppm der Frequenz betragen, höchstens 5 % des Rasterabstands. Je Kamm fasst ein Merkmal diese Linien mit allen Frequenzen, nach Bändern geordnet, zusammen und verweist auf den Rasterstörer (Kennzahlen `kaemme`, `eigenstaendig` = False); es bildet kein Störbild, und die Linien belegen keinen der fünf Plätze je Band. Verglichen wird mit den beobachteten Linien, nicht mit dem berechneten Raster. Der Kamm muss in mindestens der Hälfte der Messungen vorkommen (`dauertraeger.comb_min_presence`) oder auf mindestens vier verschiedenen seiner Linien Dauerträger haben (`dauertraeger.comb_min_lines`); zwei Träger auf derselben Kammlinie zählen einmal. Liegt eine Linie bei zwei Kämmen, gehört sie zu dem mit den meisten Dauerträgern. Bei den Linien außerhalb der Bänder steht nur die Zahl der Kammlinien. Auf 12.–24.12.2026 (DR4W) sind 40 von 42 Kandidaten Kammlinien; eigene Kandidaten bleiben 1874,98 und 29696,05 kHz (2,44 kHz neben dem Kamm). Grenze: Ein fremder Träger wird bei 30,5 kHz Abstand in rund 10 % der Lagen zufällig dem Kamm zugeordnet, und eine zweite Quelle auf derselben Frequenz bleibt möglich.

Jeder Helfer hat synthetische Tests mit eingebautem Muster und Gegenprobe (`tests/test_muster.py`).

Ergebnis auf den Testdaten (Station 332, 13.11.–03.12.2026 und KW 48), mit Wetterdaten von Bright Sky:

| Helfer | 13.11.–03.12. | KW 48 |
| --- | --- | --- |
| tagesgang (0.3.0) | 80 m täglich 19:20–23:20 Uhr Ortszeit +4,5 dB, an 19 von 21 Tagen | 80 m täglich 19:20–23:50 Uhr Ortszeit +4,4 dB, an 7 von 7 Tagen |
| wochengang, wetterbezug | keine Merkmale | keine Merkmale |
| streuung | drei unruhige Nächte: 14./15.11. (Kronach) auf 160, 80 und 60 m, 25.11. auf 160 m, 27./28.11. auf 160 und 80 m | 25.11. 160 m; 27./28.11. 160 und 80 m |
| sprung (0.4.0) | 630 m −6,7 dB ab 15.11. 14:00 bis 23.11. 15:20 und +3,7 dB ab 24.11. 22:40; 160 m −3,4 dB ab 15.11. 14:50 bis 23.11. 16:50; 80 m −3,5 dB ab 15.11. 16:30; 2200 m −3,1 dB ab 16.11. 01:00 bis 23.11. 09:00 UTC | 630 m +3,7 dB ab 24.11. 23:30 UTC |
| breitband | Impuls 20.11. 07:10; Ereignisse 13.11. 12:00–14:50 (allmählich) und 16.11. 15:10–15:40 (scharf) | Ereignis 29.11. 15:20–16:30, scharf, Neigung −15,8 dB/Dekade |
| kanten | Kanten bei 20,87 und 27,80 MHz, Notch 10 m (technische Quelle?) | Kante bei 20,90 MHz, Notch 10 m |
| dauertraeger (0.6.0) | 2 Linien in Bändern (1912,52 und 7171,86 kHz), dazu 10 auf dem Kamm mit 61 kHz Abstand; 13 außerhalb | 2 Linien in Bändern, dazu 12 auf dem Kamm; 20 außerhalb |

Das breitbandige Ereignis am 29.11. ist dasselbe, das der Helfer aenderung in sechs Bändern findet; breitband bestätigt den Schaltvorgang über den gesamten Messbereich. Das Fenster auf 80 m ist der abendliche Störer, dessen einzelne Abende auch aenderung findet; bis 0.2.0 fehlte er, weil Beginn und Ende von Abend zu Abend schwanken. Seit Programmversion 0.50.0 verweisen das Ereignis und das Fenster als Doppelmeldungen auf die Merkmale von aenderung (7k). Dass wochengang und wetterbezug auf drei Wochen nichts melden, ist gewollt: Die Schwellen sind so gesetzt, dass Ausbreitung und Wetterlagen allein kein Merkmal ergeben. Für streuung gilt das seit der Prüfung von Tagesabschnitten (0.3.0) nicht mehr: In den beiden Nächten in Bayreuth war auch Station 331 in Kronach, rund 40 km entfernt, zur selben Zeit unruhig, eine Quelle vor Ort ist also unwahrscheinlich. Für den 14./15.11. fehlt dieser Vergleich, weil da beide Stationen in Kronach standen. Das Ergebnis von wetterbezug stammt aus einer Version vor 0.3.0; die Wetterdaten dieser Zeiträume sind nicht gespeichert. Mit den Daten einer Station lässt sich die Ursache nicht erkennen; nächtliche Unruhe auf den Bändern bis 10 MHz gilt deshalb nicht als Störer und steht nur im Anhang.

## 7j. Eingriffsprotokoll vor Ort

Wer das Gerät bei sich stehen hat, schaltet zur Störungssuche oft einzelne Geräte aus oder ein. Das Eingriffsprotokoll hält fest, wann was geschaltet wurde. Die Auswertung zeigt diese Bereiche in allen Diagrammen mit Zeitachse – mit Buchstaben statt Zahlen – und misst, ob sich der Rauschpegel dabei ändert.

**Datenfelder je Eingriff**

| Feld | Inhalt | Pflicht |
| --- | --- | --- |
| Beginn | Zeitpunkt des Schaltens; Erfassung in Ortszeit, Ablage in UTC | ja |
| Ende | Zeitpunkt des Zurückschaltens; leer = einmaliger Schaltvorgang | nein |
| Art | ausgeschaltet, eingeschaltet, umgesteckt, verlegt, sonstiges | ja |
| Gerät | was geschaltet wurde, z. B. „Wallbox“, „LED-Beleuchtung Wohnzimmer“, „Stromkreis Keller (Sicherung F3)“ | ja |
| Ort am Standort | Raum oder Entfernung zur Antenne | nein |
| Person | Rufzeichen | nein |
| Notiz | Beobachtung, z. B. „Brummen auf 80 m am Empfänger weg“ | nein |
| Quelle | web, import, papier, nachtrag | automatisch |
| Kennung (uid) | Kennung des Eingriffs in der App; nur beim JSON-Import, verhindert Doppel | automatisch |
| Funkbetrieb | Eingriff gehört zum eigenen Funkbetrieb am Standort (`funkbetrieb`, ab 0.29.0); aus der Art der Kategorie in der App | automatisch |
| Unsicherheit | Zeitunsicherheit in Minuten aus der App (`unsicherheit_min`, ab 0.29.0); verbreitert die Sperrzeit | nein |

**Erfassung – auch nachträglich**

- Web-Formular, für das Handy ausgelegt: Knopf „Jetzt“ setzt den Beginn auf die aktuelle Uhrzeit; bei offenen Eingriffen setzt „Zurückgeschaltet – jetzt“ das Ende. Zuletzt geschaltete Geräte stehen als Auswahl bereit.
- Papier oder Tabelle: Vorlage `vorlagen/eingriffsprotokoll.csv` (Semikolon, Ortszeit als TT.MM.JJJJ HH:MM, öffnet in Excel und LibreOffice), ausgedruckt beim Gerät. Später als Datei im Web-Formular hochladen; Einträge mit gleichem Beginn und Gerät werden übersprungen, mehrfaches Hochladen ist unschädlich.
- Nachträglich: Einträge lassen sich jederzeit anlegen, ändern und löschen, auch für zurückliegende Tage. Jede Änderung wird mit Zeitpunkt, Person und altem Stand in einer Historie gespeichert; Löschen markiert den Eintrag nur.
- App „Eingriffsprotokoll und Gerätebuch“ (JSON-Export, Programmversion 0.15.0): Formate `enams-interventions/1` und Gesamtexport `enams-full/1` nach der Schnittstellenspezifikation der App (Anhang G), geprüft gegen das JSON-Schema. Jeder Eingriff ist ein einzelner Schaltvorgang mit Zeitpunkt `occurred_utc`, `switching` on/off/undefined, Kategorie, Beschreibung und Kennung `uid`. Einlesen mit `python -m enams.protokoll import enams-interventions_332_….json` oder, ab Programmversion 0.23.0, beim Bericht mit `python -m enams.bericht … --interventions <Export>` (gleicher Import vor dem Erzeugen; schlägt er fehl, entsteht kein Bericht); Übernahme: `on` → eingeschaltet, `off` → ausgeschaltet, `undefined` → sonstiges; Kategorie (`category`, im Gesamtexport über `category_uid` aus `categories`) → Gerät; `description` → Notiz (mit „Zeit unsicher ± N min“, falls `uncertainty_min` gesetzt); Quelle „import“; ein Ende wird nicht gebildet, jeder Schaltvorgang bleibt ein eigener Eintrag. Je `uid` entsteht genau ein Eintrag: Erneuter Import derselben Datei ändert nichts, in der App geänderte Angaben werden als Änderung übernommen (alter Stand in der Historie), `cancelled_utc` markiert den Eintrag als gelöscht. Ein Export ist eine Momentaufnahme seines Zeitraums (`period`, beim Gesamtexport alles): Früher importierte Eingriffe der Station in diesem Zeitraum, die im Export fehlen, wurden in der App gelöscht und werden als gelöscht markiert. Fehlt die Station im Export (keine Geräteangaben in der App), ist `--station` Pflicht. Passen Format, Schema oder Station nicht, wird nichts importiert. Das frühere Prototyp-Format `enams-eingriffe/2` wird nicht mehr gelesen. Ab 0.29.0 setzt der Import das Feld Funkbetrieb aus `category_kind` = `radio_operation` des Eingriffs bzw. beim Gesamtexport aus `kind` der Kategorie (Exporte älterer App-Versionen ohne diese Felder: kein Funkbetrieb); ändert sich die Art einer Kategorie in der App, gelten die Eingriffe beim nächsten Import als geändert. Die Vorlage (CSV) lässt sich ebenso einlesen: `python -m enams.protokoll import protokoll.csv --station 332`. Kontrolle wie im Bericht: `python -m enams.protokoll list --station 332 --from 2026-11-30 --to 2026-12-07`.
- Ablage: SQLite `daten/protokoll.sqlite` im Datenvolume, nicht im Repository (enthält Personen und Räume). Zeiten in UTC; die Umrechnung aus Ortszeit übernimmt das Programm (Zeitzone konfigurierbar, Default Europe/Berlin, auch über die Sommerzeitumstellung).

**Darstellung in den Diagrammen**

- Kleinbuchstaben a, b, c … nach z weiter mit aa, ab …, je Bericht neu vergeben: ein Buchstabe je Gerät in der Reihenfolge seines ersten Eingriffs (gleiches Gerät = gleiche Angabe Gerät bzw. Kategorie der App, ohne Rücksicht auf Leerzeichen und Groß-/Kleinschreibung). Hat ein Gerät mehrere Eingriffe, unterscheidet sie eine tiefgestellte Nummer in zeitlicher Folge (a₁, a₂ …; Unicode-Tiefziffern, dieselbe Kennung in Tabelle, Diagrammen, Protokoll, Merkmalstext und KI-Eingabe; ab Programmversion 0.24.0, `protokoll.kennzeichnen`). Merkmale behalten ihre Zahlen; Großbuchstaben sind den Störbildern vorbehalten (7k). Abschnitt 6.2 des Berichts nennt diese Kennzeichnung ausdrücklich.
- Diagramme mit Zeitachse (Wochenvergleich, Wasserfall, DCF77, Pegelverlauf je Band): senkrechte violette Linie beim Beginn, gepunktete Linie beim Ende, dazwischen hell hinterlegt; Buchstabe im Quadrat am unteren Rand. Zusammengehörige Schaltvorgänge eines Geräts verbindet auf Höhe der Buchstaben eine dünne gestrichelte Linie (`protokoll.schaltpaare`, ab 0.24.0): Die Vorgänge eines Geräts werden der Reihe nach zu Paaren verbunden, beginnt das Gerät im Berichtszeitraum mit Einschalten von Ein nach Aus, beginnt es mit Ausschalten von Aus nach Ein. Keine Linie, wenn die beiden Vorgänge an verschiedenen UTC-Tagen liegen (die Paarbildung läuft danach weiter) oder wenn der Schaltzustand unbekannt ist (Art sonstiges, umgesteckt, verlegt oder ein Eintrag mit Ende, der schon als Bereich erscheint); nach einem solchen Vorgang und nach zwei gleichen Vorgängen hintereinander (ein, ein) beginnt die Paarbildung neu. Merkmale stehen als Kreis mit Zahl am oberen Rand. Form, Lage und Beschriftung unterscheiden beide, nicht die Farbe allein. Marker ohne Überlappung wie bei den Merkmalen (7f).
- Diagramme mit Frequenzachse (Banddiagramm, Spektren): der Titel nennt die Buchstaben der Eingriffe, die zum dargestellten Messzeitpunkt wirksam waren.
- Liste „Eingriffe vor Ort“ unter der Merkmalsliste: Buchstabe, Beginn und Ende (UTC und Ortszeit), Art, Gerät, Ort, Person, Notiz, gemessene Pegeländerung.

**Wirkung messen: Helfer eingriffe 0.5.0** (0.2.0: Eingriffe im Text und in der Kennzahl `eingriff` mit Kleinbuchstaben; 0.3.0: ohne eigenen Funkbetrieb; 0.4.0: zeitgleiche Störer-Merkmale; 0.5.0: Pegelvergleich über Mitternacht, mit Zeitunsicherheit und Zufallsprüfung)

*Pegelvergleich (`eingriffe.pegelvergleich`):* Der Helfer vergleicht für jeden Schalt- und Rückschaltzeitpunkt und jedes Band den Rauschpegel danach mit dem davor. Eine auffällige Änderung wird ein Merkmal der Kategorie EINGRIFF\_WIRKUNG (Schweregrad info, Art „eingriff“, 7h).

1. Reihe: je Band eine Pegelreihe über alle Tage des Zeitraums (`zeitreihen.bandpegel`: Median über die Bins je Messung). Die Fenster reichen deshalb auch über Mitternacht.
2. Fenster: Median der 30 Minuten danach (`eingriffe.window_min`) minus Median der 30 Minuten davor, je mindestens zwei Messungen (`eingriffe.min_measurements`). Vor und nach dem Zeitpunkt bleibt ein Abstand in Höhe seiner Unsicherheit frei. Ein Fenster endet am vorigen bzw. nächsten Vorgang desselben Geräts. Sonst höbe das Zurückschalten die Wirkung in der Rechnung auf, und das Gerät erschiene zu Unrecht als wirkungslos.
3. Vergleich ohne Eingriff: Dieselben Fenster liegen an allen anderen Zeitpunkten, die um ganze Messabstände versetzt sind; so enthalten sie gleich viele Messungen. Ausgenommen sind Zeitpunkte, zwischen deren Fensteranfang und -ende ein Vorgang liegen kann. So entsteht für jeden Vorgang der Anteil der Zeitpunkte ohne Eingriff, an denen sich dieses Band mindestens so stark ändert.
4. Auffällig ist eine Änderung ab 1 dB (`eingriffe.threshold_db`), die ohne Eingriff an höchstens 2,5 % der Zeitpunkte so groß ausfällt (`eingriffe.max_chance_single`).

Kennzahlen des Merkmals: Eingriff, Schaltvorgang, Band, Differenz, Pegel vorher und nachher, Zahl der Messungen, `zufall` (Anteil aus Schritt 3) und `vergleichszeitpunkte`. Zum Bericht gehören außerdem je Band die kleinste auffällige Änderung bei genau bekannter Uhrzeit (`nachweisgrenze_db`) und der Anteil der Zeitpunkte ohne Eingriff, an denen mindestens ein Band auffällig ist (`zufall`); beide stehen im Protokoll unter `eingriffe_pegelvergleich`.

Warum nicht mehr 3 dB für alle Bänder: Ohne jeden Eingriff ändert sich der Pegel zwischen zwei benachbarten Fenstern je nach Band und Standort sehr unterschiedlich. Kleinste auffällige Änderung in dB (ohne die Mindeständerung von 1 dB; Station 331 14.11.–02.12., Station 332 in Bayreuth 16.11.–12.12. und bei DR4W 12.–24.12.2026):

| Standort | 160 m | 80 m | 60 m | 40 m | 30 m | 20 m | 17 m | 15 m | 12 m | 10 m |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Kronach (331) | 5,7 | 1,9 | 4,5 | 7,5 | 11,5 | 6,3 | 6,9 | 13,0 | 4,9 | 0,6 |
| Bayreuth | 2,3 | 4,5 | 1,6 | 2,8 | 1,7 | 0,8 | 1,1 | 1,3 | 2,6 | 2,8 |
| DR4W | 4,2 | 2,8 | 5,4 | 3,6 | 3,8 | 1,0 | 0,7 | 0,7 | 0,5 | 0,4 |

Gemessen mit künstlichen Stufen an jedem Zeitpunkt ohne Eingriff zwischen 05 und 22 UTC auf diesen Pegelreihen (zehn Bänder, Zeiträume von einer Woche; Reihenfolge Kronach/Bayreuth/DR4W, in Klammern die feste Schwelle von 3 dB):

- **Trefferquote:** Eine Änderung um 2 dB auf 10, 12 und 15 m fällt in 99,8/94/100 % der Fälle in mindestens einem dieser Bänder auf (14/19/0,5 %), eine um 6 dB auf 80 m in 99,8/94/99 % (99,5/97/99 %). Auf unruhigen Bändern entgeht dem Helfer mehr als mit der festen Schwelle: 6 dB auf 40 m findet er in 15/65/94 % der Fälle (95/98/97 %), auf 160 m in 58/99,5/89 % (92/99/97 %). Dort ändert sich der Pegel auch ohne Eingriff öfter so stark, ein einzelner Treffer sagt also wenig aus.
- **Zufällige Treffer:** An 12,7/20,6/16,3 % der Zeitpunkte ohne Eingriff ist mindestens eines der zehn Bänder auffällig (29,6/14,4/18,0 %). Das liegt an der Zahl der Bänder. Eine einzelne Änderung ist deshalb nur ein Hinweis. Ein Beleg wird sie, wenn sie sich beim Zurückschalten umkehrt oder beim Wiederholen bestätigt. In sehr kurzen Zeiträumen fehlen Vergleichszeitpunkte, dort sind es 41 bis 45 % (3 h) und 26 bis 31 % (6 h).
- **Dämmerung:** Innerhalb von 90 min um Sonnenauf- und -untergang ändert sich der Pegel in Bayreuth und bei DR4W auf fast allen Bändern häufiger ohne Eingriff, meist zwei- bis viermal so oft wie sonst, am stärksten auf 60 m (7,3 statt 0,9 % und 9,6 statt 0,6 % der Zeitpunkte über der Grenze des Bandes). An Station 331 in Kronach zeigt sich das nicht.
- **Ergebnis auf echten Berichten:** KW 49 nennt 8 statt 4 Wirkungen, KW 51 4 statt 0, der Bericht 12.–24.12.2026 4 statt 1. Dort entfällt die bisher einzige (60 m, −4,2 dB am 23.12.): Die Uhrzeit war auf ±45 min unsicher, das Fenster aber nur 30 min lang. Paare, die sich beim Gegenvorgang umkehren, sind 160 m am 06.12. (+4,2 und −3,0 dB; mit fester Schwelle stand nur der Anstieg im Bericht) und 630 m am 11.12. (−1,8 und +2,3 dB, jeweils an 3 von rund 600 Zeitpunkten ohne Eingriff; 630 m gehört nicht zu den Bändern des Berichts).

Verworfen:

- Vergleich nur mit ähnlichen Uhrzeiten (±1,5 bis ±3 h): Zufällige Treffer werden kaum seltener (bei ±3 h 11,5/15,9/14,2 statt 11,8/19,9/14,9 %), die Trefferquote sinkt aber oft deutlich, z. B. bei 6 dB auf 80 m in Bayreuth von 93 auf 68 % und auf 40 m bei DR4W von 91 auf 48 %.
- Eine gemeinsame Grenze für alle Bänder zusammen: Zufällige Treffer sinken auf 1,7 bis 2,7 %, 6 dB auf 80 m fallen in Bayreuth und bei DR4W aber nur noch in 22 und 32 % der Fälle auf.
- Den mittleren Tagesgang vorher abziehen: Zufällige Treffer bleiben gleich häufig (9,5/15,4/12,3 statt 9,7/15,2/12,6 % aller Zeitpunkte).
- Zusätzlich eine scharfe Stufe am Schaltzeitpunkt verlangen: Liegt die Änderung nur eine Messung neben der notierten Uhrzeit, findet der Helfer in einem einzelnen Band noch 1 bis 7 % der Änderungen um 6 dB. Sucht er die Stufe in beiden Fenstern, bringt sie gegenüber dem Vergleich ohne Eingriff nichts.

*Zeitgleiche Merkmale (0.4.0, `eingriffe.zeitbezug`):* Ein Störer aus einzelnen Linien ändert den Median des Pegels kaum. Der Helfer sucht nicht selbst nach Linien, sondern vergleicht die Schaltzeiten mit den Zeitbereichen der Störer-Merkmale aller anderen Helfer. Er läuft deshalb nach dem Nummerieren und erzeugt kein eigenes Merkmal, sondern Verweise.

- Treffer: Ein Merkmal beginnt oder endet höchstens eine Messung neben dem Eingriff, zuzüglich dessen Zeitunsicherheit. Grenzen an Datenlücken und Sperrzeiten zählen nicht. Beginnt und endet es am selben Eingriff, ist es nur kurz aktiv und kein Treffer. Seit sprung 0.3.0 kann auch ein dauerhafter Pegelsprung ein Treffer sein, z. B. wenn ein Gerät abgeschaltet wird und der Pegel ab dann niedriger bleibt.
- Schaltpaar: Das Merkmal endet beim ersten Vorgang eines Geräts und beginnt beim zweiten wieder (oder umgekehrt), ohne Wechsel dazwischen. Das ist ein starker Hinweis auf das Gerät. Ein Treffer an einem einzelnen Eingriff ist nur ein zeitliches Zusammentreffen.
- Zufallsprüfung: Anteil aller Messzeitpunkte, die ebenso nah an einer gleichartigen Grenze des Merkmals liegen; höchstens `max_chance_single` (0,025), beim Schaltpaar das Produkt beider Anteile, höchstens `max_chance_pair` (0,001). Bei vielen Merkmalen und Eingriffen sind einzelne zufällige Treffer trotzdem zu erwarten.
- Ergebnis auf echten Daten: Beim Abschalttest der Netzwerkkomponenten (2026-12-24, 8a) endet der Hauptkamm um 09:00 und beginnt um 10:00 UTC; Schaltpaar, Zufall 4·10⁻⁶, als einziges von 10 Schaltpaaren (Bayreuth 05.–12.12. und DR4W 13.–24.12.). Einzelne Treffer: 10, darunter drei am Einschalten der Powerstation (2026-12-06, 15:07 UTC).
- Verworfen: eine eigene Suche nach verschwindenden Linien in den vollen Spektren. Sie fand den Hauptkamm ebenfalls (166 Linien gegen höchstens 2 ohne Eingriff), wiederholte aber die Arbeit von raster und benannte das betroffene Merkmal nicht.
- Grenzen: Was kein Helfer meldet, bleibt unbemerkt, ebenso eine Abschwächung ohne Verschwinden. raster überbrückt bis zu zwei fehlende Messungen; ein Schaltzustand muss deshalb mindestens 30 Minuten dauern, besser länger.

**Im Bericht**

- Abschnitt 6.2: Tabelle der Eingriffe (Template-Version 0.11.0) mit Buchstabe, Zeitpunkt in UTC und darunter in Ortszeit (Zeitzone `intervention_log.entry_timezone`, MEZ/MESZ), Art, Gerät, Notiz und gemessener Änderung sowie Protokollstand (Zeitpunkt der letzten Änderung). Zeitpunkt, Art, Gerät und Notiz sind Angaben der Person vor Ort, nicht gemessen. Die gemessene Änderung stammt aus den Merkmalen EINGRIFF\_WIRKUNG dieses Eingriffs: je Band die Differenz mit Vorzeichen und der Merkmalsnummer, beim Rückschalten mit Zusatz. Darunter stehen die zeitgleichen Störer-Merkmale mit Nummer, „beginnt“ oder „endet“ und gegebenenfalls „Schaltpaar“ (Template-Version 0.28.0). Ohne Merkmal EINGRIFF\_WIRKUNG steht „Rauschpegel: keine auffällige“, wenn der Pegelvergleich in mindestens einem Band möglich war (`Pegelvergleich.messbar`), sonst „Rauschpegel: nicht messbar“. Unter der Tabelle stehen die Regel, der Anteil zufälliger Treffer und je Band die kleinste auffällige Änderung (Template-Version 0.31.0). Ende und Ort des Eingriffs erscheinen nicht, weil die Erfassung sie praktisch nie füllt; die erfassende Person erscheint ebenfalls nicht (Template-Version 0.13.0), sie bleibt im Protokoll.
- Abschnitt 3: Buchstaben-Marker in den Diagrammen.
- Anhang B: Merkmale EINGRIFF\_WIRKUNG mit der Angabe, an wie vielen Zeitpunkten ohne Eingriff sich der Pegel ebenso stark ändert. Sie zählen nicht als Störer und bilden kein Störbild (seit 0.42.0); vorher waren in KW 49 vier von 66 Störer-Merkmalen eigene Schalthandlungen.
- Das Sprachmodell erhält Art, Gerät, Zeit und gemessene Änderung je Eingriff, aber keine Personen. Eine einzelne Änderung nennt es höchstens als Hinweis.
- Nachtrag nach Berichtserzeugung: Ändert sich das Protokoll für einen bereits berichteten Zeitraum, zeigt die Web-Oberfläche „Protokoll seit Bericht geändert“; der Bericht kann als neue Version erzeugt werden (7d, Versionen).

**Eigener Funkbetrieb (ab Programmversion 0.29.0, Festlegung 22.12.2026)**

Sendet die Station vor Ort selbst, überdeckt das eigene Signal den Empfänger; Merkmale und Störbilder aus dieser Zeit wären Artefakte. In der App ist Funkbetrieb eine Art der Kategorie (`radio_operation`, Anhang G der App, App-Version 0.4.0); erfasst wird wie bei jedem Gerät mit ein und aus. Die Auswertung bildet daraus je Kategorie Sperrzeiten (`protokoll.funkbetrieb_zeitraeume`):

| Fall | Sperrzeit | Hinweis im Bericht |
| --- | --- | --- |
| ein … aus | vom Einschalten bis zum Ausschalten | nur wenn länger als `max_open_min`: bitte prüfen |
| Eintrag mit Ende | von Beginn bis Ende | – |
| ein ohne aus | bis zum nächsten ein derselben Kategorie, höchstens `max_open_min` | Ende nicht protokolliert |
| aus ohne ein | höchstens `max_open_min` vor dem aus | Beginn nicht protokolliert |
| ohne Schaltung | nur um den Zeitpunkt | – |

Jede Grenze rückt um die Zeitunsicherheit des Eingriffs und um `margin_min` nach außen. Konfiguration `radio_operation`: `margin_min` (Default 10 min, eine Messung), `max_open_min` (Default 240 min). Für die Fenster lädt die Auswertung Eingriffe bis `max_open_min` vor und nach dem Berichtszeitraum (`bericht.daten.lade_eingriffe`), ab 0.38.0 aber nie aus einem anderen Einsatz: Ein am alten Standort nicht abgemeldeter Funkbetrieb sperrt keine Messungen am neuen.

Wirkung:

- Messungen mit Zeitpunkt in einer Sperrzeit (von ≤ t < bis) werden vor der Erkennung ausgeblendet (`bericht.daten.maskiert`, Werte NaN): Spektren, LF, Übersicht und DCF77. Daraus entstehen keine Merkmale, Störbilder und Kennzahlen (Median je Band, Einordnung); raster verwirft Treffer in Sperrzeiten (0.6.0).
- Die Rohdaten bleiben erhalten; Diagramme mit Zeitachse zeigen sie weiter und schraffieren die Sperrzeit grau (`////`, `#555555`), zusätzlich zu den Buchstaben der Eingriffe.
- Abschnitt 7.2: Die ausgeblendeten Messungen zählen als ungültig mit Grund „Funkbetrieb“.
- Abschnitt 6.2: Unterabschnitt „Eigener Funkbetrieb“ mit Zeitraum (UTC), Kategorie, Eingriffen, Zahl ausgeblendeter Messungen und Hinweis; in der Tabelle der Eingriffe steht als Wirkung „nicht bewertet (Funkbetrieb)“. Das Berichtsprotokoll enthält die Sperrzeiten (`funkbetrieb`).
- Funkbetrieb bildet keine Schaltfenster (`protokoll.schaltfenster`) und keine Merkmale EINGRIFF\_WIRKUNG; das Sprachmodell erhält `funkbetrieb` = true je Eingriff und die Regel, Pegelerhöhungen dort als eigenes Signal zu werten.
- Altbestand: Ältere Exporte kennen die Art nicht. Kategorien wie „TS2000 Funkbetrieb“ (Station 332) werden in der App auf die Art Funkbetrieb umgestellt und neu exportiert; eine Namensliste in der Konfiguration gibt es bewusst nicht.

**Empfehlungen für die Person vor Ort**

1. Uhrzeit auf die Minute notieren (Handy-Uhr), Ortszeit genügt.
2. Ein Gerät pro Schritt schalten und den Zustand mindestens 30 Minuten halten – ENAMS misst alle 10 Minuten, der Helfer braucht davor und danach je zwei bis drei Messungen.
3. Das Zurückschalten ebenfalls notieren; ideal ist eine Wiederholung (aus – an – aus). Erst wenn sich die Änderung umkehrt oder wiederholt, ist das Gerät als Quelle gut belegt.
4. Sofort eintragen, am Handy oder auf dem Zettel am Gerät; Zettel später hochladen oder abtippen.
5. Auch Eingriffe ohne erkennbare Wirkung eintragen – ein negatives Ergebnis grenzt die Suche ein.
6. Zeiten wählen, zu denen die Störung sichtbar ist (z. B. abends, wenn ein geschalteter Störer läuft), aber nicht die Dämmerung: Dann ändert sich der Rauschpegel oft auch ohne Eingriff.
7. Eigenen Funkbetrieb in der App unter einer Kategorie der Art Funkbetrieb mit Einschalten und Ausschalten eintragen; diese Zeit wird nicht ausgewertet. Störungssuche und Funkbetrieb nicht gleichzeitig.

**Abbildung 9 – Eingriffe vor Ort im Pegelverlauf 80 m, Mo 23.11.2026** (Datei `eingriffe_80m_2026-11-23_beispiel.png`, Skript `docs/skripte/eingriffe_80m.py`; Pegelverlauf im Bericht noch nicht enthalten, Wirkung und Marker wie im Bericht). Messdaten echt, Eingriffe fiktiv: Die drei Eingriffe an der Wallbox tragen denselben Buchstaben mit Nummer (a₁–a₃); das Ein- und Ausschalten a₂–a₃ am selben UTC-Tag verbindet eine gestrichelte Linie, a₁ hat eine Endzeit und steht allein. Wallbox, LED-Beleuchtung (b) und Router (c) haben laut Helfer `eingriffe` keine auffällige Wirkung; die Pegelerhöhung 17:50–21:30 UTC ist Störbild I und stammt von einer anderen Quelle.

![Abbildung 9 – Eingriffe vor Ort, 80 m, 23.11.2026 (eingriffe_80m_2026-11-23_beispiel.png)](bilder/eingriffe_80m_2026-11-23_beispiel.png)

## 7k. Begriffe und Kennzeichnung: Merkmal, Eingriff, Störbild

Seit Programmversion 0.2.0 und Template-Version 0.5.0 heißt das Ergebnis einer automatischen Prüfung überall **Merkmal** statt „Finding“: im Bericht, im Glossar, im Protokoll (Schlüssel `merkmale`), in der Konfiguration bis zur Umstellung auf englische Schlüssel (Abschnitt `merkmale`, seitdem wieder `findings`) und im Code (Modul `enams/merkmale.py`, Klasse `Merkmal`). Auch Aussagen zur Datenqualität (Lücken, Gerätefehler, Kalibrierung) sind Merkmale; unterschieden werden sie über die Art im Wissenskatalog (7h) und den Schweregrad. Einen eigenen Begriff „Hinweis“ dafür gibt es bewusst nicht, weil „Hinweis“ im Bericht für den Schweregrad info steht.

**Kennzeichnung im Bericht und in den Diagrammen**

| Kennzeichen | Bedeutung | Beispiel |
| --- | --- | --- |
| Zahlen 1, 2, 3 … | Merkmale, chronologisch nach erstem Auftreten (7f) | Merkmal 12 |
| Kleinbuchstaben a, b, … z, aa, ab … | Eingriffe vor Ort, chronologisch nach Beginn (7j) | Eingriff c |
| Großbuchstaben A, B, … Z, AA, AB … | Störbilder, chronologisch nach erstem Auftreten (seit Programmversion 0.7.0) | Störbild A |
| Σ | in den Diagrammen alle Kämme ohne messbare Erhöhung gemeinsam (seit Programmversion 0.48.0); in den Tabellen behält jeder seinen Buchstaben | Σ |

**Begriffsordnung**

| Begriff | Bedeutung | Stand |
| --- | --- | --- |
| **Merkmal** | Ergebnis einer automatischen Prüfung: beobachtete Eigenschaft eines Signals (Linie, Raster, Kamm, Breitband-Anstieg, Periodizität, Eingriffswirkung) oder Aussage zu Datenqualität, Gerät, Referenz und Konfiguration | umgesetzt |
| **Doppelmeldung** | Merkmal, mit dem ein zweiter Helfer einen schon gemeldeten Störer noch einmal findet; es verweist auf das erste Merkmal und zählt nicht als eigenes Störer-Merkmal, ebenfalls als Hypothese | umgesetzt (0.50.0) |
| **Störbild** | Gruppe von Merkmalen, die zeitlich gekoppelt auftreten und deshalb vermutlich dieselbe Ursache haben; Kennzeichnung mit Großbuchstaben (Störbild A, B …), ausdrücklich als Hypothese | umgesetzt (0.7.0) |
| **Störquelle** | einem Störbild zugeordnetes Gerät, erst nach Bestätigung durch einen Eingriff (7j) | geplant |

Eine einzelne Störquelle zeigt sich meist in mehreren Merkmalen zugleich, etwa als Linienkamm und als Breitband-Anstieg. Störbilder fassen solche Merkmale zusammen.

**Störbilder (Programmversion 0.7.0, Template-Version 0.7.0, Verfahren `stoerbilder` 0.1.0)**

Konzept des Template Owners (05.12.2026): Die Merkmale der Art „stoerer“ (Wissenskatalog, 7h) werden paarweise auf Korrelation geprüft. Ist sie sehr hoch, bilden die Merkmale ein gemeinsames Störbild; unabhängige Merkmale bilden ein Störbild mit nur einem Merkmal. Die Diagramme zeigen statt der Störer-Merkmale die Störbilder. Ergänzt am selben Tag: Wiederkehrende Ereignisse derselben Quelle (gleiche Kategorie, gleicher Frequenzbereich) werden ebenfalls zu einem Störbild zusammengeführt.

Umsetzung in `enams/stoerbilder.py` (deterministisch, ohne KI; eigene Versionsnummer `VERSION`, geprüft von `tools/versions_pruefung.py`):

1. Je Störer-Merkmal eine Aktivitätsreihe über die vorhandenen Messzeitpunkte des Berichts. Seit Verfahren 0.2.0 (Programmversion 0.18.0) zählen Merkmale mit der Kennzahl `relevant` = false nicht als Störer-Merkmal (z. B. Rasterstörer außerhalb der Amateurfunkbänder oder nächtliche Unruhe auf den unteren Bändern, 7i); sie bilden kein Störbild und zählen nicht zu den Störern der Kurzfassung. Die Reihe ist 1, wenn der Zeitpunkt in einem Zeitbereich des Merkmals liegt, sonst 0. Zeitpunkte ohne Messung zählen nicht. Seit Verfahren 0.3.0 (Programmversion 0.35.0) gilt das auch für Merkmale mit `eigenstaendig` = false, die nur einen schon gemeldeten Störer beschreiben (Dauerträger auf Kammlinien, 7i). Seit Verfahren 0.4.0 (Programmversion 0.40.0) zählen auch Zeiten nicht, über die der Helfer nichts aussagt (Kennzahl `nicht_ausgewertet`, 7i): Dort gilt das Merkmal weder als aktiv noch als ruhig.
2. Paarweise Korrelation nach Pearson (bei 0/1-Reihen der Phi-Koeffizient), seit 0.4.0 je Paar nur über die Messzeitpunkte, über die beide Helfer etwas aussagen.
3. Gruppierung mit vollständiger Verknüpfung (complete linkage, scipy): Ein Störbild entsteht nur, wenn **jedes** Paar darin mindestens `interference_patterns.correlation_min` erreicht (Default 0,8). Ketten (A ähnlich B, B ähnlich C, A aber nicht C) werden nicht zusammengefasst.
4. Merkmale, deren Reihe sich nicht ändert (an allen Messzeitpunkten aktiv oder an keinem, z. B. Dauerträger oder Kanten über den ganzen Zeitraum), haben keine bestimmbare Korrelation.
5. Wiederkehr (`interference_patterns.recurrence`, Default an): Zwei Merkmale gelten als erneutes Auftreten derselben Quelle, wenn sie dieselbe Kategorie haben und sich ihre Frequenzbereiche überwiegend decken (Schnitt durch Vereinigung mindestens `interference_patterns.frequency_overlap_min`, Default 0,5; Kennzahl `bereiche` vor `von_mhz`/`bis_mhz`). Kämme müssen seit Verfahren 0.5.0 außerdem denselben Linienabstand haben (siehe unten). Die Gruppen aus Schritt 3, die eine solche Wiederholung verbindet, werden zusammengeführt, auch über mehrere Schritte (transitiv). Merkmale ohne Frequenzbereich werden so nicht verbunden. Seit Verfahren 0.7.0 kommt außerdem jede Doppelmeldung in das Störbild des Merkmals, auf das sie verweist, auch ohne `recurrence` (siehe unten). Ohne Verbindung bildet ein Merkmal ein Störbild für sich.
6. Kennzeichnung A … Z, dann AA, AB …, chronologisch nach erstem Auftreten (Störbild A enthält das Merkmal mit der kleinsten Nummer). Jedes Störer-Merkmal gehört zu genau einem Störbild.
7. Farbe: die der Hauptkategorie (Kategorie mit den meisten Merkmalen im Störbild, bei Gleichstand die des ersten Merkmals; eine Doppelmeldung zählt für die Kategorie, auf die sie verweist). Jede der 16 Störer-Kategorien hat im Wissenskatalog eine eigene Farbe (`farbe`, geprüft von `pruefe_katalog`). Die Farben sind nach größtem Farbabstand (OKLab) gewählt; die häufigsten Kategorien haben die deutlichsten. Bei 16 Farben sind nicht alle Paare für farbfehlsichtige Leser unterscheidbar, deshalb stehen Buchstabe und Kategoriename immer dabei. Die Schrift auf dem Kennzeichen ist schwarz oder weiß, je nach Kontrast.
8. Priorität in dB h = Dauer × Erhöhung (`bewerte`). Dauer: gültige Messungen (ohne die ungültigen aus 5.2), in denen ein Merkmal des Störbilds aktiv ist, × Messraster. Erhöhung: Median über diese Messungen; je Messung der größte Wert über die Frequenzbereiche der aktiven Merkmale von Rauschboden (Median über die Bins, `kennzahlen.pegelreihe`; volle Bins, wenn sie 80 % des Bereichs abdecken, sonst die Übersicht) minus Ruhepegel. Ruhepegel aus vergleichbaren Messungen ohne das Störbild: innerhalb ±2 h (mindestens 3, vor dem Einschalten und nach dem Ausschalten), sonst zur selben Uhrzeit an anderen Tagen (mindestens 2); einstellbar als `quiet_window_h`, `quiet_min_in_window` und `quiet_min_same_time`. Seit 0.4.0 haben nur Störbilder eine Priorität, bei denen mindestens die Hälfte der aktiven Messungen einen Ruhepegel hat (`interference_patterns.comparable_min_fraction`). Fehlen dafür die Ruhemessungen, ist das Störbild dauernd oder viele Stunden am Stück aktiv (`lange_aktiv`), und die Priorität bleibt „offen“; fehlen nur die Pegel (ohne Frequenzbereich, Bereich nicht in den Daten), steht „–“, seit 0.6.0 auch ohne messbare Erhöhung (siehe unten). Ein Absinken zählt als 0 (gemessener Wert im Protokoll als `erhoehung_roh_db`).
9. Höhe in dB (`hoehe`, seit 0.4.0), das Maß für Störbilder mit offener Priorität: je aktiver Messung das höchste Merkmal, davon der Median. Höhe eines Merkmals ist die mittlere Höhe seiner Linien über dem Rauschboden (Kämme, LF-Linien, Dauerträger), bei Kanten und Notches der Median der Stufen im Rauschboden; andere Kategorien haben keine. Sie vergleicht mit dem Rauschen auf den Nachbarfrequenzen und braucht deshalb keine Messungen ohne das Störbild. Sie ist keine Erhöhung des Bandpegels und geht nicht in die Priorität ein.

Bis Verfahren 0.3.0 galt ersatzweise der Median aller Messungen ohne das Störbild (mindestens 6). Bei fast immer aktiven Störern verglich das verschiedene Tageszeiten, und je weniger ruhige Messungen es gab, desto zufälliger und oft höher war die Priorität. Beispiele von Station 332: In KW 48 beruhten die 368 dB·h des Rasters von 15 bis 10 m (147 h) auf 7 Messungen; im Einsatz Bayreuth (16.11.–12.12.2026) stand ein Kamm mit 1467 dB·h auf Rang 1, dessen Ruhepegel aus 20 Messungen kam; bei DR4W (12.–24.12.2026) lagen Kanten, Hauptkamm und ein Dauerträger mit 484, 301 und 264 dB·h vorn, alle zu mindestens 93 % der Zeit aktiv. Alle fünf sind jetzt „offen“; auf Rang 1 stehen bei DR4W und Bayreuth Pegelsprünge mit 73 und 193 dB·h. Dass ein Störbild dauernd aktiv ist, entscheidet allein die Zeit und nicht der Pegel: Ein Dauerträger am Bandrand hat keine eigene Pegelreihe und erschiene sonst als „–“.

**Ohne messbare Erhöhung (seit Verfahren 0.6.0, Programmversion 0.49.0, Template-Version 0.34.0)**

Liegt die Erhöhung unter 1 dB (`interference_patterns.measurable_db`), hat das Störbild keine Priorität und steht nicht in der Rangfolge der Executive Summary. Mit Verfahren 0.5.0 galt das nur für Kämme.

- **Grenze:** So viel misst das Verfahren auch ohne Störer. Verschiebt man die Zeiten der Störbilder zufällig, liegt die Erhöhung im Median bei 0,1 dB. Unter 1,0 dB bleibt sie bei Kämmen in 95 % der 1360 Fälle, bei den übrigen Störbildern in 93 % der 930 Fälle.
- **Wirkung:** Eine lange Dauer macht aus solchen Werten sonst einen vorderen Rang. Ohne die Regel stünden in KW 47 zwei Kämme auf Rang 2 und 3 der Executive Summary, einer davon mit 117 h × 0,6 dB = 70, in KW 48, 49 und 50 je einer auf Rang 2 oder 3. Außer den Kämmen betrifft sie 19 Störbilder in zwölf Zeiträumen (Wochen und Einsätze der Stationen 331 und 332, teils überlappend), 0 bis 4 je Zeitraum. Sechs davon standen unter den ersten fünf, z. B. in KW 51 Langwellenlinien mit 28,5 h × 0,0 dB auf Rang 2 und an Station 331 (14.11.–02.12.2026) ein Tagesmuster mit 250 h × 0,3 dB = 75 auf Rang 5.
- **Nicht unwichtig:** Die Erhöhung ist ein Median über die Bins. Auch starke Linien heben ihn kaum an, einzelne Frequenzen können trotzdem gestört sein. Zehn der 19 Störbilder sind gemeinsam schaltende Langwellenlinien, 9 bis 23 dB über dem Rauschboden. Die Störbild-Tabelle nennt deshalb auch ihre Höhe.
- **Scharfe Grenze:** Ab 1,0 dB zählt die Dauer voll. Im Einsatz Bayreuth steht ein Kamm mit 496 h × 1,1 dB = 546 auf Rang 1.
- **Protokoll:** Dauer und Erhöhung bleiben erhalten, `prioritaet_dbh` ist leer (`null`).

**Doppelmeldungen (seit Verfahren 0.7.0, Programmversion 0.50.0, Template-Version 0.35.0)**

Zwei Helfer können denselben Störer melden. Beide Meldungen bleiben im Bericht, denn sie beantworten verschiedene Fragen, etwa aenderung die Schaltzeiten je Band und breitband die Form über den ganzen Messbereich. Die zweite verweist aber auf die erste, gehört zu deren Störbild und zählt nicht als eigenes Störer-Merkmal. Das geschieht zentral, nachdem alle Merkmale nummeriert sind (`stoerbilder.verknuepfe_doppelmeldungen`); die Helfer wissen nichts voneinander.

| Zweite Meldung | Erste Meldung | Bedingungen |
| --- | --- | --- |
| breitbandiges Ereignis, kurzer Breitbandimpuls (breitband) | geschalteter Breitbandstörer (aenderung) | gemeinsamer Frequenzbereich; mindestens die Hälfte der Zeitbereiche deckt sich zu mindestens 25 % mit einem der ersten Meldung (Schnitt durch Vereinigung) |
| tägliches Zeitfenster: feste Uhrzeiten, Dämmerung, Sonne (tagesgang) | geschalteter Breitbandstörer (aenderung) | dieselben |
| gemeinsam schaltende Linien im Langwellenbereich (linien) | Kamm (raster) | Grundfrequenz auf 0,2 % gleich dem Abstand, zeitweise gleichzeitig aktiv |

- **Mehrere erste Meldungen:** Schaltet eine Quelle in zwei Bändern verschieden oder an mehreren Tagen, gehören zu einem Ereignis oder Fenster mehrere Merkmale von aenderung. Der Verweis nennt alle.
- **Schwelle:** 25 % (`interference_patterns.duplicate_overlap_min`, Mindestanteil der Zeitbereiche `duplicate_min_fraction`) sind wenig, weil jeder Helfer Beginn und Ende anders bestimmt. In zwölf Zeiträumen (Wochen und Einsätze der Stationen 331 und 332, teils überlappend) erreichen alle 33 breitbandigen Ereignisse mindestens 33 %. Von 13 täglichen Fenstern erreichen sieben an der Hälfte ihrer Tage mindestens 32 %, die übrigen höchstens 18 %. Von elf Impulsen sind fünf verknüpft.
- **Zufall:** Verschiebt man die Zeiten der geschalteten Störer, erfüllen trotzdem 6 % (Station 332) bzw. 14 % (Station 331) der Ereignisse die Bedingung, bei Impulsen und Fenstern 2 bis 5 %. Eine Doppelmeldung ist deshalb eine Vermutung, und der Text sagt das. Eine zufällige Grundfrequenz passt nur in 0,7 % der Fälle zu einem gleichzeitigen Kamm.
- **Linien und Kamm:** Eine Mindestdauer verlangt die Regel nicht. Der Kamm ist in den Bändern oft nur kurz stark genug: Die Quelle mit 16 kHz in KW 48 schaltet ihre Langwellenlinien 9,5 h lang, raster findet ihren Kamm in zwei Messungen.
- **Zeitfenster zählen nur an Tagen ohne gemessene Schaltzeiten** (`Stoerbild.zeitbereiche`): Ein Fenster nennt jeden aktiven Tag dieselben Stunden, auch wenn die Quelle früher aus war. Zählte es immer ganz, fehlten Ruhemessungen: In fünf von sieben Fällen wären nur 51 bis 68 % der aktiven Messungen vergleichbar, und im Referenzlauf der KW 48 bliebe die Priorität des wichtigsten Störbilds offen. Ganz ohne das Fenster fehlten die Abende, deren Kanten aenderung nicht findet: In KW 50 sänke die Priorität von 62 auf 24. Jetzt sind 72 bis 100 % vergleichbar. Ereignisse, Impulse, Linien und Kämme zählen mit allen Zeitbereichen, denn die sind gemessen.
- **Wirkung:** 52 der 672 Störer-Merkmale sind Doppelmeldungen, aus 303 Störbildern werden 278, keines verliert seine Priorität. Der abendliche Störer auf 80 m stand in KW 48 mit 97 und 57 auf Rang 1 und 2, jetzt einmal mit 28,3 h × 4,0 dB = 113. Im Einsatz Bayreuth rückt er mit 550 vor einen Kamm mit 546 auf Rang 1.

| Zeitraum | Störer-Merkmale | davon Doppelmeldungen | Störbilder 0.6.0 | Störbilder 0.7.0 |
| --- | --- | --- | --- | --- |
| Station 332, KW 47 | 69 | 3 | 35 | 32 |
| KW 48 | 50 | 3 | 34 | 32 |
| KW 49 | 60 | 1 | 42 | 41 |
| KW 50 | 38 | 1 | 31 | 30 |
| KW 51 und 52, DR4W (12.–24.12.2026) | 15, 15, 22 | 0 | 12, 13, 14 | unverändert |
| Einsatz Bayreuth, 16.11.–12.12.2026 | 126 | 4 | 51 | 47 |
| Station 331, KW 47 | 56 | 8 | 15 | 13 |
| Station 331, KW 48 | 53 | 7 | 19 | 16 |
| Station 331, 30.11.–02.12.2026 | 25 | 5 | 15 | 10 |
| Station 331, 14.11.–02.12.2026 (ganzer Einsatz) | 143 | 20 | 22 | 18 |

**Kämme (seit Verfahren 0.5.0, Programmversion 0.48.0, Template-Version 0.33.0)**

Kämme sind breit. Über den Frequenzbereich allein passte deshalb fast jeder zu jedem: In den 21 gespeicherten Protokollen vereinten 67 von 76 Störbildern mit mehreren Kämmen Abstände, die nicht zusammengehören, das größte 41 Kämme von 4,4 bis 120 kHz.

- **Verbindung:** Zwei Kämme gelten nur noch als Wiederholung, wenn auch ihr Linienabstand übereinstimmt, auf `interference_patterns.comb_spacing_tolerance` genau (Default 3 %). Passen nur die Linien des einen zu einer bekannten Quelle (Kennzahl `quelle`, bisher 100-Mbit-Ethernet), bleiben sie getrennt: Ihr Takt kommt aus einem Quarz und driftet kaum. Ohne diese Bedingung hätten 5 der 14 Paare (nächster Punkt) dem Ethernet-Kamm einen fremden Kamm zugeordnet, z. B. einen mit 31,30 dem mit 30,53 kHz. Gleichzeitige Kämme (Schritt 3) bleiben auch bei verschiedenem Abstand ein Störbild, denn ein Gerät kann mehrere erzeugen.
- **Toleranz:** 3 % lassen eine Drift zu. In neun unabhängigen Zeiträumen der Stationen 331 und 332 weichen 14 Paare von Kämmen im selben Frequenzbereich um höchstens 3 % voneinander ab, knapp 5 je Prozent. Zwischen 3 und 20 % ist es nur noch etwa 1 je Prozent, und so viele treffen sich vermutlich zufällig: Etwa 3 der 14 Paare wären demnach ebenfalls Zufall.
- **Hinweis:** Haben Kämme verschiedener Störbilder den gleichen, doppelten oder halben Abstand, nennt der Bericht das andere Störbild (`Stoerbild.verwandt`, z. B. „doppelter Abstand von K“ bei 68,40 und 34,17 kHz). Es kann dieselbe Quelle sein, etwa wenn in einem Band nur jede zweite Linie sichtbar ist. Verbunden werden sie nicht, sonst entstünden wieder Ketten: Mit ganzzahligen Verhältnissen als Regel enthielte das größte Störbild 36 Kämme, und 37 von 84 hätten fremde Abstände. Der Hinweis verlangt 0,2 % Genauigkeit (`interference_patterns.related_spacing_tolerance`), denn ohne gemeinsamen Frequenzbereich ist der Abstand der einzige Beleg. In denselben neun Zeiträumen gibt es so 10 Paare mit gleichem und 5 mit doppeltem Abstand, davon je etwa 2 durch Zufall. Seit Verfahren 0.7.0 gilt der Hinweis auch für die Grundfrequenz gemeinsam schaltender Langwellenlinien, z. B. 40,01 kHz in Bayreuth: Linien und Kamm treten dort nie gleichzeitig auf.
- **Sammelzeile:** Ohne weitere Regel hätte die Störbild-Tabelle der KW 48 jetzt 34 statt 18 Zeilen. Störbilder nur aus Kämmen ohne messbare Erhöhung teilen sich deshalb die letzte Zeile, darin je Kamm eine kurze Zeile mit Kennung, Abstand, Bändern, Dauer, Tagen, Höhe (Median 7,7 dB, 95 % unter 14 dB) und Hinweis.
- **Diagramme:** Die Kämme der Sammelzeile haben ein gemeinsames Kennzeichen Σ (`stoerbilder.fuer_diagramme`); einzeln wären es in einem Band bis zu zwölf (KW 47, 10 m). Im Wochenvergleich steht es nur in der letzten Spalte rechts, weil eine Klammer fast den ganzen Tag umfasste.

| Zeitraum | Störbilder bis 0.4.0 | Störbilder 0.5.0 | davon in der Sammelzeile | Zeilen der Tabelle |
| --- | --- | --- | --- | --- |
| Station 332, KW 47 | 17 | 35 | 22 | 14 |
| KW 48 | 18 | 34 | 21 | 14 |
| KW 49 | 20 | 42 | 28 | 15 |
| KW 50 | 15 | 31 | 21 | 11 |
| KW 51 | 9 | 12 | 5 | 8 |
| KW 52 | 11 | 13 | 6 | 8 |
| Einsatz Bayreuth, 16.11.–12.12.2026 | 25 | 51 | 32 | 20 |
| Station 331, 14.11.–02.12.2026 | 18 | 22 | 7 | 16 |

Darstellung:

- Diagramme (Wochenvergleich, Wochen-Spektren): Großbuchstabe in einem abgerundeten Quadrat in der Farbe des Störbilds (bei Schweregrad fehler mit rotem Rand) statt der Zahl im Kreis; die Klammer in derselben Farbe mit Kontur, damit sie auf dem Wasserfall sichtbar bleibt. In einem Banddiagramm trägt die Klammer nur die Zeit- und Frequenzbereiche der Merkmale des Störbilds, die dieses Band betreffen. Ein dauerhafter Pegelsprung ist nur an der Stufe und an der Rückkehr markiert (`merkmale.anzeigebereiche`, seit Programmversion 0.39.0), weil sein Zeitbereich Tage umfasst. Ein tägliches Zeitfenster, das eine Doppelmeldung ist, trägt wie in der Störbild-Tabelle nur die Tage ohne gemessene Schaltzeiten bei. Merkmale anderer Art (Datenqualität, Gerät, Referenz) behalten ihre Nummer, nächtliche Unruhe nur in den Wochen-Spektren (7f). Die Antennenprüfung mit DCF77 (Abbildung 1) zeigt keine Störbilder, nur diese Merkmale und die Eingriffe (`diagramme.dcf77_kennzeichen`, seit Programmversion 0.8.1).
- Bericht, Abschnitt 3 „Störbilder“: zuerst eine Übersicht (seit Template-Version 0.21.0, `erzeugen._stoerbild_uebersicht`): je Störer-Kategorie eine Zeile (farbiges Quadrat und Titel, Reihenfolge nach erstem Auftreten wie in der Abbildung im Zeitverlauf), je Band des Berichts eine Spalte; in der Zelle oben fett die Zahl der Störbilder mit einem Merkmal dieser Kategorie im Band, darunter grau die Zahl dieser Störer-Merkmale („M.“), hier einschließlich Doppelmeldungen. Bandzugehörigkeit wie in den Diagrammen (`diagramme.betrifft`: Frequenzbereich berührt das Band, Merkmale ohne Frequenzbezug in allen Bändern); ein Störbild zählt in jedem Band und jeder Kategorie, die es berührt; keine Summen, da breitbandige Störbilder sonst mehrfach zählten. Kategorien, die keines der Bänder berühren, fehlen. Danach die Erläuterung der Priorität mit Beispiel, dann die Störbild-Tabelle, nach Störbild sortiert (A … Z, AA …, seit Template-Version 0.8.1; die fünf mit der höchsten Priorität und die dauernd oder lange aktiven stehen in der Executive Summary). Spalten (seit Template-Version 0.25.0): Störbild, Kategorie und Beschreibung (zuerst das farbige Kennzeichen, dann je Kategorie farbiges Quadrat, Titel und Beschreibung des ersten Merkmals als Liste aus seiner Gliederung, sonst als Fließtext; darunter grau „und n weitere Merkmale dieser Kategorie“; Doppelmeldungen seit Template-Version 0.35.0 zuletzt); Merkmal-Nr. und Grundlage („gleichzeitig“ mit kleinster Korrelation, „wiederkehrend“ mit Zahl der Merkmale und Tage, „doppelt gemeldet“ mit den Merkmalsnummern); Zeitbereiche je einzeln in einer Zeile ohne Umbruch, mit Datum und Uhrzeit von und bis (Datum beim Ende nur, wenn es ein anderer Tag ist), nicht zusammengefasst; folgt ein Bereich am selben Tag, entfällt sein Datum, dessen Platz bleibt frei, sodass die Uhrzeiten untereinander stehen (`erzeugen._zeiten_tabelle`); Frequenz in MHz auf 2 Nachkommastellen, je Bereich eine Zeile; Priorität (schmal) ohne Einheit, darunter klein und grau Dauer in h und Erhöhung in dB, seit Template-Version 0.30.0 bei dauernd oder lange aktiven „offen“ mit Dauer und Höhe, seit 0.34.0 ohne messbare Erhöhung „–“ mit Dauer, Erhöhung und Höhe der Linien; je ein Absatz über der Tabelle erklärt das, wenn es solche gibt. Letzte Zeile ist seit Template-Version 0.33.0 die Sammelzeile der Kämme (`erzeugen._kamm_zeile`). Bis Template-Version 0.24.0 stand das Kennzeichen in einer eigenen Spalte, mehr als 4 Zeitbereiche wurden zu „n Zeitbereiche, von bis“ zusammengefasst und Frequenzen hatten 3 Nachkommastellen. Rasterstörer und Dauerträger außerhalb der Amateurfunkbänder und nächtliche Unruhe auf 160 bis 40 m (`relevant` = False) bilden kein Störbild; die Erläuterung über der Tabelle nennt das.
- Executive Summary: Absatz „Störbilder“ mit den fünf Störbildern höchster Priorität, kompakt je eine Zeile (Kennzeichen, Hauptkategorie, Frequenz und Zeitbereich von – bis, Priorität mit Dauer × Erhöhung), darunter die dauernd oder lange aktiven mit offener Priorität, je Hauptkategorie eine Zeile (`erzeugen._lange_aktive`: höchstes Störbild, Anteil der Messungen, Höhe). Ohne diese Gruppe fielen sie heraus: In 21 gespeicherten Berichten hatten schon mit Verfahren 0.3.0 und früher 109 von 393 Störbildern keine Priorität, meist Dauerträger und Kanten. Eine Zeile je Störbild ergäbe überwiegend einzelne Dauerträger; der Hauptkamm bei DR4W stünde erst auf Platz 3 bis 5.
- Anhang B: Spalte Störbild mit farbigem Kennzeichen; B.1 „Störer-Merkmale nach Störbild“ (früher in Abschnitt 6). Verfahren und Priorität in Abschnitt 7, Parameter in Anhang A, Verfahren mit Version in Abschnitt 5; Kurzfassung „N Merkmale in M Störbildern“, seit Template-Version 0.35.0 mit der Zahl der Doppelmeldungen, die nicht mitzählen; Glossarbegriffe „Störbild“, „Doppelmeldung“ und „Priorität“.
- Protokoll: `stoerbilder` (Verfahren mit Version, Parameter, je Störbild Kennung, Merkmalsnummern, gleichzeitige Gruppen mit kleinster Korrelation, wiederkehrende Merkmale je Kategorie, aktive Messungen, Zeitbereiche, Dauer, Erhöhung, Priorität (leer, wenn es keine gibt); seit 0.4.0 `aktiv_prozent` und `vergleichbar_prozent` als Anteil der aktiven Messungen an allen und der vergleichbaren an den aktiven, `lange_aktiv`, `hoehe_db`; seit 0.5.0 `verwandt` und `sammelzeile`; seit 0.7.0 `doppelt_gemeldet` mit den Nummern der Doppelmeldungen) und je Merkmal `stoerbild`; bei einer Doppelmeldung nennt die Kennzahl `doppelmeldung_zu` die ersten Merkmale.

Grenzen (bewusst so umgesetzt, Stand 05.12.2026):

- Ergebnis Station 332 (alle Bänder, Verfahren 0.7.0): KW 48 ergibt aus 50 Störer-Merkmalen, darunter 3 Doppelmeldungen, 32 Störbilder, davon 21 Kämme in der Sammelzeile. Der abendliche geschaltete Breitbandstörer in 80 m und 40 m ist ein Störbild (KW 48: 12 Merkmale an 7 Tagen und das tägliche Zeitfenster).
- Die Zusammenführung ist transitiv: Ein einziges gleichzeitiges Paar verbindet zwei wiederkehrende Gruppen. In KW 48 gehört so die DCF77-Auffälligkeit vom 29.11. zum Störbild eines Kamms (15,97 kHz) vom 26.11., weil an diesem Tag eine gleiche gleichzeitig mit ihm auftrat. Bei Kämmen gilt die Toleranz je Paar: Eine Drift kann über Zwischenstufen mehr als 3 % überbrücken (KW 51: 19,64, 20,16 und 20,40 kHz).
- Das Ergebnis hängt von den ausgewählten Bändern ab: Mit nur 80 m ist der geschaltete Breitbandstörer am 29.11. ein 80-m-Ereignis und kehrt damit wieder; das gleichzeitige Breitband-Ereignis landet dann im abendlichen Störbild. Mit allen Bändern reicht derselbe Störer von 1,81 bis 21,45 MHz und bildet mit dem Breitband-Ereignis ein eigenes Störbild.
- Ein gemeinsamer Tagesrhythmus (Ausbreitung, abendliche Nutzung) kann bei Merkmalen mit vielen Zeitbereichen eine Kopplung vortäuschen. Ein Vergleich mit um ganze Tage verschobenen Reihen oder gemeinsame Schaltflanken als Kriterium (früherer Entwurf) sind nicht umgesetzt.
- Doppelmeldungen gibt es nur zwischen den Kategorien der Tabelle oben. Zeigt sich eine Quelle als Kamm und als Breitband-Anstieg, sind das zwei Merkmale mit verschiedenem Inhalt. Sie zählen beide und bilden nur dann ein Störbild, wenn sie gleichzeitig auftreten (Schritt 3), sonst zwei.
- Zeitbereiche haben je nach Helfer unterschiedliche Bedeutung: die ganze Zeit mit dem höheren Pegel beim Pegelsprung, jeden aktiven Tag dasselbe Fenster beim Tagesmuster, ganze Tage (bzw. der Teil mit Messungen) oder einige Stunden mit geschätztem Beginn und Ende bei Streuung, ganze Tage bei Breitband-Neigung und Kanten, 6 bis 18 Uhr Ortszeit an den Werktagen oder am Wochenende beim Wochenmuster, der ganze Zeitraum beim Wetterbezug. Die Korrelation behandelt alle gleich.
- Die Priorität misst den Rauschboden. Schmale Linien und Kämme heben ihn kaum und erhalten eine niedrige Priorität oder, wenn die Erhöhung nicht messbar ist, keine (KW 48: Kamm mit 76,7 kHz von 630 bis 80 m, 29 h, 0,2 dB, Höhe der Linien 11 dB). Das Leistungsmittel über die Bins war als Maß ungeeignet, weil Amateurfunkverkehr und Contest-Betrieb es dominieren (der abendliche 80-m-Störer erschien mit −6,6 dB).
- Der Ruhepegel aus denselben Uhrzeiten anderer Tage ist bei wenigen Tagen und Contest-Wochenenden unzuverlässig; deshalb haben die Messungen unmittelbar vor und nach dem Störbild Vorrang. KW 48: abendlicher Störer 28,3 h × 4,0 dB = 113, Breitband-Ereignis 29.11. 1,7 h × 19,6 dB = 33.
- Offen bleibt die Priorität nicht nur bei Dauerstörern. In einem Bericht über einen Tag fehlt der Vergleich mit anderen Tagen, Störer ab gut 6 h Dauer sind dort „offen“. In längeren Berichten trifft es Störer, die täglich mehr als gut 6 h zur selben Zeit laufen, z. B. Beleuchtung von Dämmerung zu Dämmerung oder eine Photovoltaikanlage: Ob ein Band nachts oder tagsüber ohnehin höher liegt, trennt die Messung an einem Ort nicht. Ihre Erhöhung lässt sich mit einem Eingriff vor Ort messen (7j).
- Störquelle (ein Störbild, durch einen Eingriff bestätigt, 7j) ist noch nicht umgesetzt.

## 7l. Qualitäten nach ISO/IEC 25010

Dieser Abschnitt ordnet die Qualitätsanforderungen an die ENAMS-Auswertung nach dem Produktqualitätsmodell der ISO/IEC 25010:2023. Die Norm unterscheidet neun Qualitätsmerkmale. Gegenüber der Fassung von 2011 heißt Benutzbarkeit jetzt Interaktionsfähigkeit und Übertragbarkeit jetzt Flexibilität; neu ist die Betriebssicherheit (safety). Die deutschen Bezeichnungen sind sinngemäß übersetzt.

Jede Qualität wird über **Szenarien** greifbar: Ein Szenario beschreibt einen Auslöser in einer bestimmten Lage, die erwartete Reaktion des Systems und ein Maß, an dem sich prüfen lässt, ob sie erreicht ist. Die Spalte **Stand** bezieht sich auf Programmversion 0.14.0 (13.12.2026) und die Kommandozeile; die Web-Oberfläche ist noch nicht gebaut und hier nicht bewertet.

- **erfüllt:** nachgewiesen durch automatischen Test oder Messung (genannt in der Spalte Maß)
- **teilweise:** umgesetzt, aber nicht in allen Lagen geprüft oder Ziel nur zum Teil erreicht
- **offen:** noch nicht umgesetzt oder nicht gemessen

### Qualitätsziele

Die Prioritäten sind ein Vorschlag, abgeleitet aus den bisherigen Entscheidungen in diesem Dokument.

| Rang | Qualitätsziel | Merkmale nach ISO/IEC 25010 | Begründung |
| --- | --- | --- | --- |
| 1 | Nachvollziehbare, korrekte Ergebnisse | Funktionale Eignung (Korrektheit, Vollständigkeit), Sicherheit (Integrität, Verantwortlichkeit) | Ein Bericht kann Grundlage für Gespräche mit Nachbarn oder für eine Störungsmeldung sein. Jede Aussage muss sich auf Messwerte, Verfahren und Version zurückführen lassen (2a, 7i). |
| 2 | Keine Zugangsdaten und privaten Daten nach außen | Sicherheit (Vertraulichkeit) | Das Projekt soll auf GitHub veröffentlicht werden (3a, 3b); Berichte, Rohdaten-ZIPs und Anfragen an Sprachmodelle verlassen den Rechner. |
| 3 | Einfach erweiterbar | Wartbarkeit (Modularität, Modifizierbarkeit, Testbarkeit) | Prüfverfahren, Sprachmodelle und Datenquellen ändern sich laufend; ein Hobbyprojekt braucht kleine, sichere Änderungsschritte. |
| 4 | Robuster Betrieb im eigenen Netz | Zuverlässigkeit, Betriebssicherheit, Kompatibilität | Die Auswertung läuft neben dem messenden Gerät, oft ohne Aufsicht, und darf dessen Daten nie gefährden. |
| 5 | Verständlicher Bericht in vertretbarer Zeit und Größe | Interaktionsfähigkeit, Leistungseffizienz, Flexibilität | Leser sind Funkamateure; Betrieb auf einem Linux-Rechner oder einer NAS ohne Grafikkarte. |

**Abbildung 10 – Qualitätsbaum.** Merkmale mit Priorität und den Kennungen ihrer Szenarien.

```plantuml
@startmindmap qualitaetsbaum
title Abbildung 10 – Qualitätsbaum der ENAMS-Auswertung nach ISO/IEC 25010:2023
* Produktqualität\nENAMS-Auswertung
** Funktionale Eignung\n(hoch)
*** Korrektheit: F1–F3
*** Vollständigkeit: F4
*** Angemessenheit: F5
** Sicherheit\n(hoch)
*** Vertraulichkeit: S1–S3
*** Integrität: S4
*** Verantwortlichkeit: S5
*** Authentizität: S6
** Wartbarkeit\n(hoch)
*** Modularität: W1
*** Modifizierbarkeit: W2, W3
*** Analysierbarkeit: W4
*** Testbarkeit: W5, W6
** Zuverlässigkeit\n(mittel)
*** Fehlertoleranz: Z1–Z3
*** Wiederherstellbarkeit: Z4, Z5
left side
** Betriebssicherheit\n(mittel)
*** Betriebsbeschränkung: B1
*** Ausfallsicherheit: B2
*** Gefahrenwarnung: B3
** Kompatibilität\n(mittel)
*** Interoperabilität: K1, K2
*** Koexistenz: K3
** Leistungseffizienz\n(mittel)
*** Zeitverhalten: L1, L2
*** Ressourcennutzung: L3, L4
*** Kapazität: L5
** Interaktionsfähigkeit\n(mittel)
*** Erkennbarkeit: I1
*** Erlernbarkeit: I2
*** Schutz vor Bedienfehlern: I3, I4
*** Inklusivität: I5
** Flexibilität\n(mittel)
*** Installierbarkeit: X1
*** Anpassbarkeit: X2, X3
*** Ersetzbarkeit: X4
*** Skalierbarkeit: X5
@endmindmap
```

### Funktionale Eignung (hoch)

Leistet das Programm, was die Leser eines Berichts brauchen, und sind die Ergebnisse richtig?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| F1 | Ein Funkamateur erzeugt den Bericht für KW 48 aus den Tages-ZIPs der Station 332. | Kennzahlen und Merkmale stimmen mit den geprüften Werten der Testwoche überein. | Regressionstest `test_bericht_kw48_pdf`: Abdeckung, DCF77-Median 60,4 dB(µV/m) ± 0,1 dB, Gerätefehler 27.11. 07:10, Ausfall 25.11. 07:50 | erfüllt |
| F2 | Das Sprachmodell schreibt eine Zahl in die Interpretation, die nicht aus den Kennzahlen folgt. | Der Entwurf wird verworfen und mit der Fehlerliste neu angefordert; nach `attempts` Fehlversuchen erscheint „Interpretation nicht verfügbar“. | Keine ungeprüfte Zahl im Bericht; Tests in `tests/test_ki.py` | erfüllt |
| F3 | Derselbe Tag liegt als CSV des Geräts und in der Gerätedatenbank vor. | Beide Quellen ergeben dieselbe Frequenzachse und dieselben Pegel; eine Abweichung über 0,1 dB wird Merkmal. | Dump vom 30.11.2026: Werte auf 0,0003 dB gleich (4a) | erfüllt |
| F4 | Am 25.11. fällt das Gerät von 07:50 bis 15:00 UTC aus. | Die Lücke erscheint als Merkmal und zählt nicht als ruhige Zeit; der Bericht nennt die Zahl verworfener Werte je Grund und alle Merkmale, auch die negativen Ergebnisse. | Merkmal KEINE\_MESSDATEN im Regressionstest; Regel „keine selektive Berichterstattung“ (7d) | erfüllt |
| F5 | Ein Leser will wissen, welcher Störer am meisten stört. | Die Executive Summary nennt die fünf wichtigsten Störbilder nach Priorität (Dauer × Erhöhung), nicht nach Zahl der Merkmale, und darunter die dauernd aktiven, für deren Priorität der Vergleich fehlt. | KW 48: Störbild O (Priorität 97) vor P (57) und AH (33); der Kamm D, zu 91 % der Zeit aktiv, in der zweiten Gruppe | erfüllt |

### Leistungseffizienz (mittel)

Wie schnell ist der Bericht fertig, und wie viel Speicher, Platz und Netz braucht er?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| L1 | Wochenbericht KW 48 mit zehn Bändern ohne Sprachmodell auf einem Rechner ohne Grafikkarte | Bericht mit HTML und PDF in wenigen Minuten | höchstens 5 min; gemessen 155 s | erfüllt |
| L2 | Derselbe Bericht mit lokalem Sprachmodell (Ollama, nur CPU) | Bericht ist bis zum nächsten Morgen sicher fertig, auch mit Wiederholungen. | gemessen: `qwen4` 13 min, mit Denkmodus 37 min; `qwen3.6` 41 min. Ziel unter 15 min mit Denkmodus braucht eine Grafikkarte (8). | teilweise |
| L3 | Ein Wochenbericht wird per E-Mail verschickt oder archiviert. | Dateien bleiben handlich, ohne Verlust an Bildqualität. | KW 48: HTML 12,0 MB, PDF 15,5 MB (vorher 24,7 und 18,3 MB, 7g); Arbeitsspeicher ca. 0,9 GB | erfüllt |
| L4 | Der Abgleich holt eine Woche aus der Gerätedatenbank. | Jeder Tag wird nur einmal geholt; danach dienen die Tagesdateien als Cache. | ca. 20 s und 51 MB je Tag (4a) | erfüllt |
| L5 | Bericht über einen Einsatz von vier Wochen | Eingabe für das Sprachmodell passt in dessen Kontext; `num_ctx` wird aus der Eingabelänge bestimmt. | eine Woche ca. 18 600 Tokens; vier Wochen nicht gemessen | offen |

### Kompatibilität (mittel)

Arbeitet das Programm mit Gerät, Dateien und anderen Werkzeugen zusammen, ohne sie zu stören?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| K1 | Tagesdateien kommen teils vom Gerät, teils aus dem Abgleich mit der Datenbank. | Selbst erzeugte Dateien haben das Format des Geräts (RSFS/PSFS-CSV im ZIP) und sind mit denselben Werkzeugen lesbar; Ergänzungen der letzten Stunde liegen in eigener Datei daneben. | gleiche Frequenzachse und Werte (F3); Gerätedatei bleibt unverändert | erfüllt |
| K2 | Ein Software-Update des Geräts ändert Spalten der Datenbank. | Die Schemaprüfung vor jedem Abgleich meldet fehlende oder geänderte Spalten, statt falsche Werte zu liefern. | Schema-Erkennung über INFORMATION\_SCHEMA (2a) | erfüllt |
| K3 | Die Auswertung läuft im Netz des Empfängers, während das Gerät misst. | Messbetrieb und Datenbank des Geräts werden nicht beeinträchtigt. | nur lesende Sitzungen (B1), Cache statt wiederholter Abfragen; Last auf dem Gerät nicht gemessen | teilweise |

### Interaktionsfähigkeit (mittel)

Verstehen die Leser den Bericht, und kommen Nutzer mit der Bedienung zurecht?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| I1 | Ein Leser ohne Vorwissen will wissen, welche Aussagen gemessen und welche vom Sprachmodell formuliert sind. | KI-Texte sind blau, mit Randbalken und Kürzel „KI“; Abschnitt 5 erklärt den Farbschlüssel. Die Trennung bleibt im Schwarzweißdruck erhalten. | Herkunft je Textblock (7d); Test der Kennzeichnung `data-herkunft="ki"` in `tests/test_ki.py` | erfüllt |
| I2 | Ein neuer Nutzer will seinen ersten Wochenbericht erzeugen. | Ein Befehl genügt (`python -m enams.bericht --weeks`); Fachbegriffe im Bericht führen zum Glossar (Anhang E). | erster Bericht nach README ohne fremde Hilfe in 30 min; nicht mit Nutzern erprobt | offen |
| I3 | Der Nutzer gibt widersprüchliche oder falsche Optionen an, z. B. `--weeks` und `--from` zugleich oder ein unbekanntes Sprachmodell. | Abbruch vor der Auswertung mit verständlicher Meldung, ohne halbe Ausgabedateien. | Rückgabewert 2; Tests in `tests/test_einsaetze.py`, `tests/test_bericht.py` und `tests/test_ki.py` | erfüllt |
| I4 | Der Nutzer erzeugt eine neue Version eines Berichts und vergisst die Beschreibung der Änderung. | Ein Texteditor öffnet sich; eine leere Beschreibung bricht ab (wie `git commit`). | Tests zur Änderungshistorie | erfüllt |
| I5 | Ein Leser mit Screenreader öffnet das PDF. | Überschriften, Tabellen und Abbildungen sind als Struktur erkennbar; Diagramme haben einen Alternativtext. | Alternativtexte vorhanden; PDF ohne Tags (WeasyPrint-Option `pdf_tags` aus) | teilweise |

### Zuverlässigkeit (mittel)

Entsteht ein brauchbarer Bericht, auch wenn Dienste oder Verbindungen ausfallen?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| Z1 | Das Sprachmodell ist nicht erreichbar, lehnt ab oder überschreitet die Zeit. | Der Bericht entsteht trotzdem, mit „Interpretation nicht verfügbar“; der Grund steht im Protokoll. | Tests in `tests/test_ki.py`; Option `--no-ai` | erfüllt |
| Z2 | Der Wetterdienst oder das Archiv der Flughafen-Meldungen liefert keine Daten. | Der Bericht entsteht trotzdem. An der Stelle der Werte steht ein fester Satz, z. B. „Wetterdaten konnten nicht automatisch bestimmt werden.“; der Grund steht im Protokoll. | Tests in `tests/test_wetter.py` und `tests/test_gewitter.py` | erfüllt |
| Z3 | Mit `--from-database` ist die Gerätedatenbank nicht erreichbar. | Der Bericht entsteht aus den vorhandenen Tagesdateien und nennt an den betroffenen Stellen den Grund („nicht abgerufen – …“). | 4a, Gerätedaten im Bericht | erfüllt |
| Z4 | Ein Abgleich holt einen Tag, bevor er abgeschlossen ist, oder bricht ab. | Der nächste Abgleich ersetzt die selbst erzeugte Datei; Dateien des Geräts werden nie überschrieben. | Kennung im ZIP-Kommentar, Nachlauf 60 min (4a) | erfüllt |
| Z5 | Die Berichtserzeugung bricht während des PDFs ab. | Es bleibt keine scheinbar fertige Version zurück: Das Protokoll wird als Letztes geschrieben und steht für „Version fertig“. | Reihenfolge in `erzeugen.py` | erfüllt |

### Sicherheit (hoch)

Sind Zugangsdaten und private Daten geschützt, und lässt sich nachweisen, was ein Bericht enthält und wer ihn geändert hat?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| S1 | Ein Entwickler will versehentlich `config.local.json`, `.env` oder einen API-Schlüssel committen. | Der pre-commit-Hook bricht ab; pre-push und GitHub Actions prüfen ein zweites und drittes Mal (3b). | 20 Testfälle der Geheimnis-Prüfung; Gesamtprüfung `make geheimnisse` | erfüllt |
| S2 | Ein Bericht mit Rohdaten-ZIP wird an Dritte weitergegeben. | Konfiguration in Bericht, Protokoll und ZIP enthält keine Passwörter und Schlüssel. | `test_rohdaten_zip_ohne_zugangsdaten`, `ohne_geheimnisse` | erfüllt |
| S3 | Für die Interpretation werden Daten an ein Sprachmodell in der Cloud geschickt. | Nur Kennzahlen und Merkmale gehen hinaus, keine Rohdaten, Koordinaten, Bericht-ID, Personen oder Notizen; wer keine Daten nach außen geben will, nutzt ein lokales Modell (`--model qwen4`). | Inhalt der Eingabe im Protokoll (`ki.eingabe`), 7d | erfüllt |
| S4 | Der Empfänger eines Berichts will prüfen, ob PDF, HTML und ZIP unverändert sind. | Prüfsummendatei mit SHA-256 je Datei; das Protokoll führt jede Eingabedatei mit SHA-256. | `…_Pruefsummen.sha256`, `eingaben[].sha256` | erfüllt |
| S5 | Jemand fragt, wer eine Version erzeugt hat und was sich gegenüber der vorigen geändert hat. | Änderungshistorie mit Zeit, Software-Versionen und Beschreibung je Version; Versionen von Programm, Vorlage, Verfahren und Helfern im Bericht. | Abschnitt 8 des Berichts, Protokoll `historie` | erfüllt |
| S6 | Ein Dritter will sicher sein, dass ein Bericht wirklich von dieser Station stammt. | Bericht ist digital signiert. | Prüfsummen zeigen nur Unverändertheit, nicht die Herkunft. | offen |

### Wartbarkeit (hoch)

Lässt sich das Programm mit kleinen, sicheren Schritten ändern und erweitern?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| W1 | Ein neues Prüfverfahren soll Störer einer neuen Art erkennen. | Neue Datei in `enams/helfer/` mit `@helfer("name", "0.1.0")` und Katalogeintrag; Analysekern und Bericht bleiben unverändert, der Helfer erscheint mit Version im Bericht. | Aufbau der vorhandenen Helfer (7i) | erfüllt |
| W2 | Ein weiterer Anbieter von Sprachmodellen soll angebunden werden. | Eine Anfragefunktion in `ki.py` und ein Eintrag in der Konfiguration; Prüfung, Protokoll und Bericht bleiben gleich. | so geschehen für OpenAI (0.13.0) | erfüllt |
| W3 | Ein Schwellwert oder eine Bandgrenze soll sich ändern. | Änderung in der Konfiguration, nicht im Code; der Wert erscheint in Anhang A und im Protokoll. | Grundsatz 2a | erfüllt |
| W4 | Ein Leser meldet einen auffälligen Satz in der Interpretation. | Aus dem Protokoll lassen sich Eingabe, Systemanweisung (Prüfsumme), Modell, jede Antwort und die verworfenen Stellen nachvollziehen. | Protokoll `ki` (7d) | erfüllt |
| W5 | Ein Entwickler ändert den Analysekern. | Die Testsuite läuft ohne Netz und ohne Sprachmodell durch, mit Testdaten zusätzlich die Regression KW 48. Der Ergebnisvergleich nennt jedes Merkmal, jede Kennzahl und jedes Störbild, das sich geändert hat (7i). | 756 Tests in 60 bis 90 s (`make test-parallel`) | erfüllt |
| W6 | Ein Helfer oder ein gemeinsames Modul wird geändert, aber die Version nicht erhöht. | Der Commit bricht ab; jede Version steigt je Commit um höchstens eine Stufe. | `tools/versions_pruefung.py` im pre-commit-Hook (3b) | erfüllt |

### Flexibilität (mittel)

Lässt sich das Programm in anderen Umgebungen betreiben und an andere Einsätze anpassen?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| X1 | Betrieb auf einer Synology NAS (x86\_64 oder ARMv8) im Container Manager | Container `enams` startet mit eingehängten Ordnern; Konfiguration und Daten überstehen Updates. | getestet auf Linux-Rechner; NAS noch nicht | teilweise |
| X2 | Einsatz außerhalb Deutschlands | Wetter kommt von Open-Meteo statt Bright Sky, Gewitter von den Flughäfen des Landes; DCF77-Erwartungswerte passen zur Region. | Wetter und Gewitter umgesetzt; Erwartungswerte bisher nur Süddeutschland (8) | teilweise |
| X3 | Ein Gerät ohne Netzwerkzugang | Auswertung allein aus den Tages-ZIPs; Gerätedaten fehlen mit Begründung. | Datei-Import (4a) | erfüllt |
| X4 | Daten sollen das eigene Netz nicht verlassen. | Cloud-Modell wird durch ein lokales ersetzt, mit derselben Prüfung und demselben Bericht. | `--model qwen4` (7d) | erfüllt |
| X5 | Auswertung vieler Stationen über die zentrale ENAMS-Datenbank | Zweiter Adapter hinter derselben Repository-Schnittstelle | Zugang und Schema ungeklärt (8) | offen |

### Betriebssicherheit (mittel)

Kann das Programm Schaden anrichten, an den Messdaten des Geräts oder durch falsche Schlüsse im Bericht?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| B1 | Die Auswertung greift auf die Gerätedatenbank zu; der Gerätebenutzer „enams“ darf auch löschen. | Jede Sitzung ist schreibgeschützt, es gibt nur SELECT-Abfragen; die Messdaten auf dem Gerät können nicht verändert werden. | `SET SESSION TRANSACTION READ ONLY` (4a) | erfüllt |
| B2 | Eine Prüfung ist unsicher, z. B. die Zahlenprüfung der Interpretation schlägt fehl. | Lieber keine Aussage als eine ungeprüfte: Das Programm lässt den Text weg und sagt, warum. | F2, Z1 | erfüllt |
| B3 | Ein Bericht wird als Beleg gegen einen vermuteten Störer in der Nachbarschaft verwendet. | Der Bericht trennt Messung und Interpretation, nennt Unsicherheiten („Abschätzung“, „nicht kalibriert“) und formuliert negative Ergebnisse als „nicht erkannt“ statt „ausgeschlossen“. Eine Störquelle wird erst nach Bestätigung durch einen Eingriff benannt. | Regeln der Systemanweisung (7d); Benennung nach Eingriff noch nicht umgesetzt (8) | teilweise |

### Zielkonflikte

- **Nachvollziehbarkeit gegen Speicherplatz:** Das Rohdaten-ZIP macht einen Bericht vollständig prüfbar, kostet aber ca. 350 MB je Woche. Berichte lassen es deshalb standardmäßig weg (nur mit `--raw-data`) und nennen stattdessen, wie sich die Rohdaten neu erzeugen lassen (7d).
- **Vertraulichkeit gegen Zeit und Textqualität:** Ein lokales Sprachmodell hält alle Daten im Netz, braucht ohne Grafikkarte aber 13 bis 41 Minuten und schreibt schwächere Texte als das Cloud-Modell (7d).
- **Dateigröße gegen Bildqualität:** Die Diagramme werden nur verlustfrei verkleinert (WebP, SVG); verlustbehaftete Verfahren wurden verworfen, weil feine Linien im Wasserfall Messinformation sind (7g).
- **Korrektheit gegen Verfügbarkeit der Interpretation:** Die strenge Zahlenprüfung verwirft manche brauchbaren Texte. Gewollt ist lieber keine Interpretation als eine mit erfundener Zahl (B2).

## 7m. Weboberfläche zum Starten der Berichte

`python -m enams.starter` startet einen kleinen Server (nur Standardbibliothek, `http.server`) auf
`http://127.0.0.1:8765/` und öffnet die Seite im Browser; `--port` wählt einen anderen Port, `--no-browser` öffnet
keinen Browser. Die Seite ist ein Formular für die Optionen von `python -m enams.bericht`. Sie erzeugt den Bericht
nicht selbst, sondern startet die Kommandozeile im Hintergrund. So bleibt die Kommandozeile die einzige Stelle mit der
Logik und das Ergebnis ist dasselbe wie im Terminal.

- **Auswahllisten:**
  - Gerätebücher: Exporte der App im Ordner der Tages-ZIPs und in den beiden Ordnern darüber, der neueste zuerst.
  - Einsätze: aus dem gewählten Gerätebuch, mit der Nummer, die `--deployment` versteht.
  - Eingriffe (ab Programmversion 0.23.0): Export der App, den der Bericht mit `--interventions` vorher ins
    Eingriffsprotokoll übernimmt. Zur Wahl stehen der Gesamtexport aus dem Gerätebuch (nur bei `enams-full`, dann
    voreingestellt), die Exporte `enams-interventions_*.json` und `enams-full_*.json` aus denselben Ordnern wie die
    Gerätebücher, eine andere Datei oder „nicht übernehmen“ (der Bericht nimmt dann nur, was schon im
    Eingriffsprotokoll steht). Unter dem Feld stehen Station, Zahl der Eingriffe, Zeitraum und Zeitpunkt des Exports.
  - Bestehende Berichte für eine neue Version: aus den Protokollen im Ausgabeordner.
  - Sprachmodelle: aus `language_model.models`.
- **Formular:**
  - Die Seite zeigt den fertigen Befehl zum Kopieren an.
  - Die Eingaben bleiben im Browser gespeichert (`localStorage`), außer der Änderungsbeschreibung.
  - Ordner der Tages-ZIPs, Gerätebuch, Eingriffe, gespeicherte Daten (Wetter, Kp-Index, Gewitter) und Ausgabeordner
    lassen sich per Dateidialog wählen.
    Ein Datei-Feld im Browser verrät keinen Pfad. Deshalb öffnet der Server auf demselben Rechner den Dialog
    des Systems (`zenity`, sonst `kdialog`, sonst Tk), höchstens einen zugleich, und gibt den gewählten Pfad zurück.
  - Werte übergibt die Seite als `--option=wert`, damit ein Text mit führendem „-“ keine Option wird.
- **Lauf:**
  - Es läuft immer nur ein Bericht.
  - Die Ausgabe erscheint live auf der Seite, am Ende mit Links zu den erzeugten Dateien.
  - Abbrechen beendet die ganze Prozessgruppe.
  - Auf Wunsch läuft der Bericht unter `systemd-inhibit --what=sleep:idle`. Der Rechner geht dann während des Laufs
    nicht in den Ruhezustand, der einen Lauf sonst bis zum Aufwachen anhält.
- **Schutz:**
  - Ohne `--host` lauscht der Server nur auf 127.0.0.1.
  - Im Netz (`--host 0.0.0.0`, im Container) beantwortet er nur Anfragen von diesem Rechner und aus
    `--allowed-networks` (Container: `ENAMS_WEB_ALLOWED_NETWORKS`, Default `192.168.10.0/24`).
  - Gegen DNS-Rebinding nimmt er als `Host` nur localhost, IP-Adressen (nur im Netzbetrieb), den Rechnernamen und
    `--hostname` an.
  - Gegen Aufrufe aus fremden Webseiten nimmt er POST nur als JSON und vom selben Ursprung (`Origin`) an.
  - Dateien liefert er nur als Berichtsdateien (Name mit Bericht-ID und Version) aus den Ausgabeordnern. Die Links der Seite haben die Form `/datei/<absoluter Pfad>` (ab Programmversion 0.20.0; `/datei?pfad=…` gilt weiter), damit relative Links zwischen Bericht und Anhang-Dokument im selben Ordner funktionieren.
- **Container (Dienst `web` in `docker-compose.yml`):**
  - Mit `--browse-root` nimmt der Server nur Pfade in den eingehängten Ordnern an (`/tageszips`, `/geraetebuch`,
    `/app/berichte`).
  - Statt des Dateidialogs bietet die Seite eine eigene Auswahl an, die nur diese Ordner zeigt.
  - Auf dem Laptop nutzen die Container das Host-Netz (`docker-compose.laptop.yml`) und erreichen so das lokale
    Ollama auf 127.0.0.1.
  - Schlüssel für Cloud-Modelle kommen als Docker-Secret aus einer Datei auf dem Host (3a, `<VARIABLE>_FILE`).

## 7n. Prüfansicht der Helfer-Ergebnisse

Die Analyse-Helfer (7i) melden Störer als Merkmale mit Zeit- und Frequenzbereich. Ob die Messdaten das tragen, zeigt
der Bericht nur verdichtet. Die Prüfansicht (`python -m enams.pruefansicht`, ab Programmversion 0.17.0) zeigt die
Messdaten der erkannten Stellen in voller Auflösung, damit ein Mensch die Ergebnisse von Zeit zu Zeit stichprobenartig
prüft. Sie läuft nur bei Bedarf und ändert weder Helfer noch Bericht.

- **Grundlage:** das Protokoll eines Berichts (`…_Protokoll.json`). Es enthält je Merkmal die Zeitbereiche, die
  Frequenzbereiche (Kennzahlen `bereiche` bzw. `von_mhz`/`bis_mhz`), Helfer mit Version und Störbild. Geprüft wird
  also genau das, was im Bericht stand. Die Messwerte kommen aus den Tages-ZIPs (RMS und Peak). Ihre SHA-256 werden
  gegen `eingaben` im Protokoll geprüft. Weichen sie ab, fehlen sie oder ist eine Ergänzung neu, warnt die Ausgabe und
  die Seite zeigt es oben rot an.
- **Auswahl:** Ohne `--finding` nur Merkmale, deren Kategorie die Art `stoerer` hat (`--all-kinds`: alle, auch die Wirkung
  von Eingriffen). Filter
  `--pattern` (Störbild), `--helper`, `--category` wirken zusammen. `--unrated` lässt Merkmale mit Urteil weg.
  `--sample N` zieht eine Stichprobe; der Seed steht in der Ausgabe und auf der Seite, `--seed` wiederholt sie.
- **Ausschnitte (Parameter `review`):**
  - Zeit: je Zeitbereich ± `time_margin_h` (2 h), mindestens `min_window_h` (6 h). Wäre ein Fenster länger als
    `max_window_h` (30 h), entstehen zwei Fenster um Beginn und Ende (± `edge_window_h`, 6 h): Dort zeigt sich das
    Ein- und Ausschalten. Überlappende Fenster werden verbunden, solange sie nicht länger als `max_window_h` werden.
    Von mehr als `max_windows` (3) Fenstern bleiben gleichmäßig verteilte (erstes, mittlere, letztes); eine
    Zeitleiste je Merkmal zeigt alle Zeitbereiche und die gezeigten Ausschnitte. Fenster enden am Berichtszeitraum,
    am Tag eines Umzugs an Beginn bzw. Ende des Einsatzes (`zeitraum_utc` im Protokoll, ab Programmversion 0.38.0).
  - Frequenz: je Bereich ± max(`freq_margin` × Breite, `min_freq_margin_khz`), begrenzt auf 66 kHz–31,1 MHz;
    überlappende verbunden, höchstens `max_freq_groups` (3).
  - Je Kategorie (`ansichten.py`): LF-Linien (linien) mit den Vielfachen der Grundfrequenz als Marken, ohne erkennbare
    Grundfrequenz mit den Linien selbst, dazu die Bänder mit Nachweis; Raster mit den Kammzähnen n × Abstand + Versatz;
    Dauerträger mit der Trägerfrequenz; Kanten; DCF77 mit 77,5 kHz. Pegelsprung: Ausschnitte nur an der Stufe und an der
    Rückkehr, Rand mindestens 12 h, damit beide Pegel zu sehen sind.
- **Prüfbild je Zeit- und Frequenzfenster (SVG):**
  - Wasserfall in dB über Rural (Farbskala wie im Bericht, −5 bis 40 dB). Der erkannte Bereich ist weiß gestrichelt
    umrandet, andere Merkmale im Ausschnitt grau gepunktet mit Nummer, grau = keine Messung. Über `max_bins` (600)
    Bins zeigt der Wasserfall den Median über Blöcke benachbarter Bins: Mehr Pixel hat die Frequenzachse nicht.
  - Daneben auf derselben Frequenzachse der Spektrenvergleich: Median der Messungen im Zeitbereich gegen den der
    übrigen Messungen im Ausschnitt (Ruhe), mit allen Bins.
  - Darunter auf derselben Zeitachse der Pegelverlauf: Median über die erkannten Bins und über die übrigen Bins des
    Ausschnitts (Umgebung), in dB über Rural. Rechte Achse: Maximum der Peak-Bins in dBµV/m. Peak hat 9,8-kHz-Bins;
    bezogen auf Rural läge ein schmaler Träger dort scheinbar unter dem RMS-Pegel.
  - Laufen Bereich und Umgebung gleich, hat sich eher der ganze Ausschnitt verändert als ein Störer im Bereich.
- **Ausgabe:** HTML-Seite mit eingebetteten SVGs und ein JSON des Prüflaufs (Auswahl, Seed, Parameter, Datenstand mit
  SHA-256, Programm- und Helferversionen, gezeigte Fenster) nach `berichte/pruefansicht/` oder `--output`.
- **Urteile:** `rate --finding N --rating confirmed|rejected|open --note …` legt das Merkmal je Zeitbereich als
  Vorkommen in der Wissensdatenbank an (7h, `wissen.speichere`) und setzt die Bewertung `bestaetigt`, `verworfen`
  (Fehlalarm) oder `offen` (unklar, Grund in der Notiz) mit Zeitpunkt (`bewertet_utc`). Die Prüfansicht zeigt bei jedem
  Merkmal das bisherige Urteil mit der damaligen Helferversion und ähnliche bewertete Vorkommen (gleiche Kategorie und
  Station, zeitlich und im Frequenzbereich überschneidend). So zeigt sich über die Zeit, ob eine neue Helferversion
  Fehlalarme abbaut.
- **Abweichungen der Abgrenzung:** Ist der Störer echt, aber schlecht abgegrenzt, kommt zum Urteil `confirmed` oder
  `open` die Option `--issue` hinzu (mehrfach möglich). `time-too-short` heißt, der Störer ist auch vor oder nach dem
  Zeitbereich zu sehen; dazu gibt es `time-too-long`, `freq-too-narrow`, `freq-too-wide` und `wrong-category`.
  Gespeichert wird das in der Spalte `abweichungen` (`zeit_zu_kurz`, `zeit_zu_lang`, `frequenz_zu_schmal`,
  `frequenz_zu_breit`, `falsche_kategorie`), getrennt von der Bewertung. Die Historie zählt das Vorkommen so weiter
  als bestätigt, und Abgrenzungsfehler lassen sich je Helferversion auswerten. Mit `rejected` ist `--issue` nicht
  erlaubt: Ein Fehlalarm hat keine Abgrenzung. Ein neues Urteil ersetzt das alte samt Abweichungen. Die Urteile fließen in die Historie späterer Berichte und damit in die Eingabe der KI ein.
  Einschränkung: Der Bericht speichert seine Vorkommen noch nicht selbst (7h), die Historie enthält bisher nur
  geprüfte Merkmale.

## 8. Offene Punkte

- Zentrale ENAMS-Datenbank: Zugang, Zugangsdaten und Schema klären
- Qualitätsszenarien mit Stand „offen“ oder „teilweise“ (7l): I2, I5, K3, L2, L5, S6, X1, X2, X5, B3
- Einsatzbericht: Web-Formular ausarbeiten; Formular für das Eingriffsprotokoll (Handy) gestalten

* Sprachmodell: Betrieb in der Cloud festgelegt (7g); Anbieter Anthropic (Claude Opus 5.5) (0.11.0), Ollama (lokal, 0.12.0) und OpenAI (ChatGPT, 0.13.0, noch nicht mit echtem Zugang getestet) umgesetzt, Modellwahl je Aufruf (0.13.0) – Qualität der Texte an echten Wochenberichten vergleichen; lokal ist eine Grafikkarte nötig, damit ein Bericht nicht über eine Stunde dauert
* Darstellung von RMS und Peak: in den Spektren festgelegt (Peak gestrichelt, 7c); für Wasserfall, Banddiagramm und Wochenvergleich noch offen (Vorschlag: RMS, Peak im Web umschaltbar)

- DCF77: Erwartungswerte für weitere Regionen außer Süddeutschland festlegen und klären, ob Abschaltzeiten des Senders als Annotation eingebunden werden können
- Dokumentation: PlantUML-Syntax der vier Diagramme beim ersten echten Pipeline-Lauf prüfen (in der Entwicklungsumgebung war PlantUML nicht verfügbar)

* Glättungsverfahren der Übersichtsdiagramme in der Referenz klären
* Störbilder (7k): Tagesrhythmus als Scheinkopplung ausschließen; Rangfolge für Linien und Kämme (ihre Höhe über dem Rauschboden steht bisher nur dort, wo es keine Priorität gibt, 7k); Störquelle nach Bestätigung durch einen Eingriff
* Analyse-Helfer: jeden Helfer einzeln an echten Messdaten verifizieren, Punkte V01 bis V17 in 8a
* Muster-Helfer (7i): Schwellen an weiteren Einsätzen prüfen, vor allem mit bekannten Quellen (PV-Anlage, PLC, Gewerbe); bisher nur Station 332 über drei Wochen
* Zerlegung in Teilquellen (F12, nichtnegative Matrixfaktorisierung) aus dem Nachschlagewerk: optional, noch nicht umgesetzt
* Vergleich mehrerer Stationen (M10): braucht mehrere ENAMS-Empfänger, bewusst ausgenommen
* wochengang: Feiertage berücksichtigen (zählen derzeit als Werktage)
* NUTZSIGNAL\_FT8 und NUTZSIGNAL\_CONTEST umsetzen
* Wissensdatenbank: Vorkommen nach jedem Bericht speichern (7h); bisher entstehen sie nur über die Urteile der Prüfansicht (7n)

### 8a. Verifikation der Analyse-Helfer

Stand 2026-12-23: Geprüft ist bisher nur dcf77 (V04); alle übrigen Helfer sind noch nicht an echten Messdaten systematisch verifiziert. Die automatischen Tests sichern den Code ab, sie belegen aber nicht, dass ein gemeldetes Merkmal fachlich stimmt. Jeder Punkt wird einzeln abgearbeitet; oben stehen die Helfer mit den meisten Merkmalen im Bericht DR4W vom 14. bis 23.12.2026.

**Vorgehen je Helfer:**

1. Stichprobe ansehen: `python -m enams.pruefansicht show --protocol <…_Protokoll.json> --helper <Name> --sample 10 --unrated`. Für Helfer, die keine Störer melden (z. B. dcf77, luecken), zusätzlich `--all-kinds`.
2. Jedes Merkmal mit `python -m enams.pruefansicht rate` als `confirmed`, `rejected` oder `open` bewerten, falsche Abgrenzung mit `--issue` festhalten (7n).
3. Auch nach übersehenen Fällen suchen: Zeiten mit bekannter Quelle (Eingriffsprotokoll), zu denen der Helfer nichts meldet.
4. Meldet der Helfer im Zeitraum nichts, einen Zeitraum oder Einsatz mit bekannter Quelle wählen.

**Erledigt**, wenn Helferversion, Zeitraum, Zahl der bestätigten, verworfenen und übersehenen Fälle hier beim Punkt stehen und nötige Korrekturen am Helfer umgesetzt sind. Eine neue Helferversion mit geänderten Ergebnissen öffnet den Punkt wieder.

- [ ] **V01 raster** (RASTERSTOERER, RUNDFUNK\_RASTER): Sind die Linien wirklich ein Kamm, stimmt der Abstand (kein Teiler oder Vielfaches), und sind Rundfunk und technische Störer richtig getrennt?
  Zwischenstand 2026-12-24, Version 0.6.1, Station 332 bei DR4W, 14.–23.12.2026 (18 RASTERSTOERER, 13 RUNDFUNK\_RASTER), geprüft an den Messdaten, noch nicht vor Ort:
  **Hauptkamm 30,534 kHz: echt, Abstand richtig, sehr wahrscheinlich 100-Mbit-Ethernet.** Die Linien liegen auf ungeraden Vielfachen von 15,26624 kHz = 125 MHz/2047/4 (Leitungstakt 125 MHz, 11-Bit-Scrambler mit 2047 Bit Periode; aus diesen Werten berechnet, keine Veröffentlichung mit diesem Linienabstand gefunden). Bei DR4W liegen 178 von 228 Dauerlinien zwischen 9 und 31 MHz darauf, zufällig wären es rund 21; in Kronach 24 von 32, in Bayreuth 14 von 21. Ab dem 13.12. (Umzug zu DR4W) ist der Kamm sprunghaft stärker. Doppellinien mit rund 1 kHz Abstand bei 25 MHz sprechen für zwei Verbindungen mit leicht verschiedenem Takt.
  **Übrige 17 Rasterstörer:** 4 echt (Nr. 26, 27, 29, 44; 19,6–20,5 kHz, nur 08:50–12:50 UTC, vermutlich zwei Quellen, möglich PV-Wechselrichter, siehe V10); 5 Bruchstücke oder Vielfache des Hauptkamms (28, 32, 34, 39, 43; bei 32, 34 und 39 weniger sicher); 3 mit falschem Abstand, tatsächlich ein 100-kHz-Kamm (36, 37, 51); 1 Mischung aus 80- und 100-kHz-Kamm (38); 1 unklar (25); 1 Nutzsignal CB-Funk (24); 2 wahrscheinlich Zufall (30, 42).
  **Rundfunkraster:** Mittelwelle eindeutig, 49, 41, 31 und 25 m gut belegt. Auf 90, 22, 16 und 13 m liegen oft kaum mehr Linien auf den Kanälen, als zufällig zu erwarten sind, denn bekannte Raster durchlaufen keinen Zufallstest; Nr. 50 (11 m) beruht auf einer Messung. Ohne Folgen für Störbilder.
  **Korrigiert in 0.7.0 (2026-12-24):** Auswahl des Grundrasters nach der Zufallswahrscheinlichkeit, CB-Funk als bekanntes Raster, Zusammenfassen über Lücken bis 1 MHz und bis zum Teiler 15 (7i).
  DR4W 12 statt 18 Rasterstörer: 100,0 und 80,0 kHz richtig, Nr. 26 und 44 vereint, CB-Funk als Nutzsignal; 2,035, 2,180, 5,552, 9,092, 11,11 und 25,0 kHz entfallen. Kronach 14.11. 23 statt 28, Bayreuth (20.11., 30.11., 08.12., 11.12.) 36 statt 37. Mit der neuen Auswahl allein waren es in Bayreuth 42, weil derselbe Kamm in mehrere Frequenzbereiche zerfiel; erst das Zusammenfassen behebt das. Die einzelnen Merkmale in Kronach und Bayreuth sind nicht wie die von DR4W geprüft.
  Verbleibende Schwächen: einzelne schwache Treffer mit 2–3 Messungen, neu dabei 9,01 und 95,2 kHz. Der 86,03-kHz-Kamm auf 10 m (Kronach) erscheint bei der Suche über den ganzen Messbereich weder mit 0.6.1 noch mit 0.7.0. Mehrere Kämme je Suchfenster zu suchen ist verworfen (am 17.12. sieben zusätzliche Scheinkämme).
  **Netzwerktest anhand der Messdaten (2026-12-24):** Jeder Netzwerkanschluss hat einen eigenen Takt; dessen Abweichung vom Sollwert verschiebt die Kammlinien und dient als Kennzeichen der Quelle (kalibriert an Rundfunkträgern). Voraussetzung ist die Deutung als 100-Mbit-Ethernet.
  1. *Takt um −64 ppm:* Netzwerkverbindung der ENAMS-Station, durch den Abschalttest belegt (siehe unten). In Kronach am 14.11. bis etwa 10 UTC, in Bayreuth vom 27.11. bis 12.12. (mit Unterbrechung am 06./07.12.), bei DR4W schwach.
  2. *Takt rund −10 ppm:* in Kronach und Bayreuth (−9,5 ppm) gleich, auch über den Umzug hinweg; bei DR4W erst sichtbar, wenn die dortigen Netzwerkkomponenten aus sind (siehe unten). Weder die Netzwerkverbindung der Station noch diese Netzwerkkomponenten; wahrscheinlich reist die Quelle mit der Messstation, nachgewiesen ist das nicht.
  3. *Takte −15,5 und +27 ppm (Hauptkamm bei DR4W):* nur dort, ab dem 12.12. 15 UTC (Beginn der Messung), seither ohne Unterbrechung bis zum Abschalttest der Netzwerkkomponenten, der sie als Quelle belegt (siehe unten).
  **Abschalttest Netzwerk der ENAMS-Station (2026-12-23):** WLAN-Dongle laut Eingriffsprotokoll ab 08:45 UTC (±45 min) stromlos, ab 18:40 UTC (±10 min) wieder versorgt. Ausgewertet sind die Kammlinien von 20 bis 31 MHz, Anhebung über dem Rauschboden im Mittel über alle Linien:

  | Takt | vorher (04:00–07:50) | ohne Netzwerk (09:40–18:20) | danach (19:00–23:50) |
  | --- | --- | --- | --- |
  | −64 ppm | 0,37 dB | 0,00 dB | 0,59 dB |
  | −15,5 ppm | 4,2 dB | 5,0 dB | 4,7 dB |
  | +27 ppm | 3,4 dB | 4,7 dB | 4,6 dB |

  Die Komponente bei −64 ppm nimmt ab 08:00 UTC ab, ist ab etwa 10 UTC ganz weg und mit der Messung um 18:40 UTC schlagartig zurück; sie bleibt bis zum Ende der abgerufenen Daten (24.12. 08:40 UTC, im Mittel 0,40 dB). 22 von 360 Linien fallen im Testfenster um mehr als 2 dB, an fünf Vergleichstagen zu denselben Uhrzeiten nur 2 bis 4. Damit ist belegt, dass eine Netzwerkverbindung diesen Kamm erzeugt, und die Deutung als 100-Mbit-Ethernet ist gestützt. Ob Kabel, Buchse oder Dongle abstrahlt, trennt der Test nicht.
  Der Hauptkamm bei DR4W stammt dagegen nicht von dieser Verbindung: Er blieb während der ganzen Abschaltung bestehen. Sein Anstieg verlief allmählich (etwa 07:50 bis 10:00 UTC) und ging nach dem Einschalten nicht zurück, ist also keine Wirkung des Eingriffs. In den Amateurfunkbändern trägt die Station nur einzelne schwache Linien bei (2–5 dB, am stärksten 29233,4 kHz).
  Nebenergebnis: Die Frequenzachse der ENAMS-Station zeigt rund 14,5 ppm (13–16 ppm) zu hoch an, bei 28 MHz rund 0,4 kHz. Das erklärt den Versatz zum KiwiSDR.
  **Abschalttest Netzwerkkomponenten bei DR4W (2026-12-24):** laut Eingriffsprotokoll aus um 09:00 UTC, wieder ein um 10:00 UTC. Mittlere Anhebung der Kammlinien von 20 bis 31 MHz:

  | Takt | vorher (08:00–08:50) | Netzwerkkomponenten aus (09:00–09:50) | danach (10:10–10:30) |
  | --- | --- | --- | --- |
  | −15,5 und −10 ppm (nicht trennbar) | 4,8 dB | 0,8 dB | 4,3 dB |
  | +27 ppm | 4,4 dB | 0,05 dB | 3,8 dB |
  | −64 ppm (Netzwerk der Station) | 0,3 dB | 0,3 dB | 0,2 dB |

  **Die abgeschalteten Netzwerkkomponenten (Geräte, ihre Netzwerkkabel oder die mitgeschaltete Versorgung) verursachen den Hauptkamm bei DR4W.** Beide Takte verschwinden mit der ersten Messung nach dem Abschalten und kehren mit dem Einschalten zurück. Auf den Kammlinien von 20 bis 31 MHz stammen rund 87 % der Leistung über dem Rauschboden von ihnen (12 m 97 %, 15 m 91 %, 10 m 84 %).
  Dauerlinien (über 6 dB in mindestens 80 % der Messungen, 9,4–31 MHz): 227 von 258 (88 %) fallen um mehr als 3 dB und kehren zurück, 224 davon liegen auf dem Kamm; in den Amateurfunkbändern ab 10 MHz sind es 25 von 28. Der Rauschboden zwischen den Linien ändert sich nicht erkennbar. Unter 9,4 MHz ist kein Anteil bestimmbar, dort überwiegen Funksignale und deren Schwankung.
  Der Rest von 0,8 dB liegt bei rund −10 ppm (Punkt 2).
  **Offen:** Welche Netzwerkkomponente oder welches Kabel den größten Anteil hat (einzeln abschalten, je mindestens 30 Minuten). Messung über die drei Messungen nach dem Einschalten hinaus fortsetzen. Danach Version 1.0.0 entscheiden.
- [ ] **V02 aenderung** (GESCHALTETER\_BREITBANDSTOERER): Ein- und Ausschaltzeiten gegen protokollierte Eingriffe mit bekannter Quelle halten; Fehlalarme durch Ausbreitung (Bandöffnung) und Gewitter suchen
  Geprüft 2026-12-24, Version 0.3.3, Station 332, 13.11.–24.12.2026, Bänder 160–10 m: alle Meldungen gegen das Rauschen neben dem Band und gegen Spektrogramme gehalten, in Bayreuth bis 02.12. auch gegen Station 331 in Kronach (rund 40 km entfernt). Die einzige bekannte Quelle ist das Netzteil am 06.12. ab 15:07 UTC.

  | Einsatz | Meldungen 0.3.3 | örtliche Breitbandstörung | falsch | unklar | Meldungen 0.4.0 |
  |---|---|---|---|---|---|
  | Kronach | 2 | 2 | 0 | 0 | 4 |
  | Bayreuth | 43 | 42 | 0 | 1 | 42 |
  | DR4W | 15 | 6 | 8 | 1 | 7 |

  **Bestätigt:** Die abendlichen Ereignisse in Bayreuth auf 80 m und 40 m sind örtliche Störungen, keine Ausbreitung: Das Rauschen neben dem Band steigt mit, Station 331 zeigt zur selben Zeit nichts Vergleichbares. Bei DR4W sind es sechs Ereignisse auf 160 m, meist rund eine Stunde lang, vier davon mit Kammstruktur (4,27–4,88 kHz). Unklar: 21.11. 01:10 auf 160 m (Station 331 zeigt ebenfalls rund 3 dB).
  **Verworfen (DR4W):** fünf Fälle mit Funksignalen im Band (80 m 12.12., 40 m 13. und 23.12., 30 m 14. und 17.12.) und drei nächtliche Anstiege auf 160 m (13., 21. und 23.12.). Bis auf den 21.12. meldet 0.4.0 sie nicht mehr, auch nicht den unklaren Fall 30 m 18.12.
  **Übersehen, behoben:** 06.12. 80 m (+6,6 dB) sowie Kronach 80 m 13.11. 16:40 und 14.11. 16:10; weit entfernte Flanken verdeckten die offenen Ereignisse. Das Ereignis vom 13.11. endet um 21:50 UTC mit einem allmählichen Rückgang (Schritt 3b), nicht erst am Rand der Daten um 23:00 UTC.
  **Bekannte Grenzen von 0.4.0:** (1) 03.12. 19:40 auf 80 m ist echt, wird aber nicht mehr gemeldet: Der Rauschboden im Band springt um rund 3 dB, daneben nur um rund 0,5 dB. Der Rauschboden innerhalb des Bandes taugt nicht als Ersatz, er steigt auch bei dichtem Funkverkehr. (2) Der nächtliche Anstieg auf 160 m vom 21. zum 22.12. bleibt gemeldet, weil auch das Rauschen daneben steigt. (3) 06.12. 40 m fehlt, weil der Pegel nachts absinkt. (4) In 2200 m und 630 m, die standardmäßig nicht im Bericht stehen, meldet 0.3.3 meist den nachts stärkeren Sender auf 135,6 kHz; 0.4.0 ist dort nicht geprüft.
  **Offen:** Die Schwelle von 25 % ist an denselben Daten gewählt, an denen sie geprüft ist (verworfen bis 0,19, behalten ab 0,28): an neuen Messtagen bestätigen. Schwächere Eingriffe 06.12. 09:48, 10.12. 16:41 und 11.12. 16:43 UTC vergleichen. Geschaltete Störquelle gezielt ein- und ausschalten. Danach Version 1.0.0 entscheiden.
- [ ] **V03 dauertraeger** (SCHMALBANDIGER\_DAUERTRAEGER): Gemeldete Frequenzen gegen Frequenzliste und bekannte Sender halten; Fehlalarme durch Nutzsignale suchen
  Geprüft 2026-12-24, Version 0.4.0 (gemeldete Linien aus 0.3.0), Station 332, 14.–23.12.2026: Linien in Amateurfunkbändern einzeln angehört, am KiwiSDR DR4W und zum Vergleich am WebSDR Twente. Auf den hohen Bändern belegt nachts nicht das Fehlen in Twente, sondern der Empfang bei geschlossenem Band eine Quelle in der Umgebung. Die Linien außerhalb der Amateurfunkbänder sind nicht geprüft.
  **Bestätigt:** 5 (1875,0, 14335,2, 24960,4, 24961,3 und 28288,3 kHz), örtliche Störer-Kandidaten; für 24960,4 und 28288,3 kHz siehe Standortvergleich. **Verworfen:** 2, echte Signale, aber keine Störer: 1859,4 kHz (rund 3 kHz breites Signal, Fernempfang) und 3594,6 kHz (Datenstation); beide sind in 0.4.0 korrigiert (Gesamtbreite, Nutzsignale). **Zu Recht nicht gemeldet:** 1900 kHz (rund 3 kHz breites Signal, Fernempfang) und 7040,0 kHz (auch in Twente, vermutlich WSPR, nicht dekodiert; mit 75 % Anteil knapp unter der Schwelle).
  **Übersehen:** 4, alle unter 80 % Anteil: 14091,0 kHz (rund 60 %, Liniengruppe mit 1-kHz-Kamm), 24971,4 kHz (30 %) und 28123,2 kHz (51 %), beide nur bei Dunkelheit und mit gleichartiger Umschaltung, sowie 28289,5 kHz (rund 70 %). Bekannte Grenze des Helfers, die Schwelle bleibt: Ein getrennter Anteil für Tag und Nacht fände bei 80 % keinen davon (28123,2 kHz erreicht nachts 79 % im stärksten Bin). Eine Schwelle von 60 % fände nur 28289,5 kHz und verlöre 14335,2 und 28288,3 kHz, weil die Kammsuche mit mehr Linien mehr Kämme bildet. Ab 0.6.0 gibt es diese Kammsuche nicht mehr; 60 % blieben trotzdem schlechter: 14274,2, 14335,2, 21052,3 und 21053,0 kHz wären dann breiter als 3 Bins und fielen weg, und 7040,0 und 10100,9 kHz (wahrscheinlich Nutzsignale) kämen als Kandidaten dazu (14.–23.12.2026).
  **Standortvergleich (2026-12-24):** Anteil der Messungen je Standort, stärkster Bin: 28288,3–28288,6 kHz in Kronach (14.–15.11.) 97 %, in Bayreuth (17.11.–11.12.) 79 %, bei DR4W (13.–23.12.) 98 %; 24960,4 kHz 76 %, 39 % und 99 %. 1875,0, 14335,2 und 24961,3 kHz gibt es nur bei DR4W (81–97 %). 28288,3 und 24960,4 kHz gehören damit wahrscheinlich nicht zum Standort DR4W; möglich sind Netzteil, Rechner oder Router der Messstation oder ein weitverbreiteter Gerätetyp.
  **Zusammenhang mit raster (2026-12-24):** 14335,2, 24960,4, 24961,3 und 28288,3 kHz liegen auf dem Kamm von V01, der sehr wahrscheinlich von 100-Mbit-Ethernet stammt; dauertraeger meldete damit bis 0.4.0 einzelne Kammlinien doppelt; ab 0.5.0 stehen sie in einem Merkmal mit Verweis auf den Kamm. Bis dahin fehlten je nach Zeitraum bis zu zwei der vier ohne Hinweis, weil der Helfer sie selbst als Kamm aussortierte (z. B. 14335,2 kHz am 12.–24.12.); ab 0.6.0 stehen in jedem Zeitraum alle vier. Der Abschalttest vom 2026-12-23 (V01) zeigt: Alle vier Linien blieben ohne Netzwerkverbindung der ENAMS-Station bestehen (14335,2 kHz 13 dB, 24960,4 kHz 19 dB, 24961,3 kHz 18 dB, 28288,3 kHz 8 dB über dem Rauschboden). Sie kommen nicht von dieser Verbindung. Der Abschalttest der Netzwerkkomponenten vom 2026-12-24 (V01) klärt sie weitgehend: 14335,2 und 24961,3 kHz verschwinden mit den Netzwerkkomponenten (auf 1–2 dB), ebenso die übersehenen Linien 14091,0 und 28289,5 kHz. 24960,4 kHz fällt von 17 auf 4 dB, 28288,3 kHz von 9 auf 3 dB; der Rest gehört zur Quelle bei −10 ppm, die es auch in Kronach und Bayreuth gab. 1875,0 kHz bleibt unverändert, die Quelle ist weiter offen. 24971,4 und 28123,2 kHz waren im Testfenster ohnehin nicht aktiv (nur bei Dunkelheit).
  **Offen, Abschalttest der ganzen Station** (klärt nur noch den Rest von 3–4 dB; Netzwerkverbindung der Station und die abgeschalteten Netzwerkkomponenten sind dafür ausgeschlossen): ENAMS-Station samt Zubehör kurz ausschalten und dabei im KiwiSDR DR4W 24960,0 und 28288,0 kHz beobachten (ENAMS zeigt dort rund 0,3 kHz mehr an). Verschwinden die Linien, stammen sie von der Messstation. Das Abschalten als Eingriff eintragen, es entsteht eine Messlücke. Danach Bewertung der beiden Linien und Version 1.0.0 entscheiden.
  **Gegenprobe Bayreuth (17.11.–11.12.):** Die Gesamtbreite (0.4.0) entfernt in den Amateurfunkbändern nur das mindestens 8 Bins breite Signal bei 21038–21039 kHz. Eine Variante mit getrenntem Anteil für Tag und Nacht, 70 % Schwelle und Kammsuche nur aus Linien ab 80 % ist verworfen: im ganzen Zeitraum 5 statt 2 Linien, davon zwei wahrscheinlich Nutzsignale (WSPR 7040,0 kHz, DWD 10100,9 kHz), und 7171,9 kHz (95 %, 14 dB) ging vom 17. bis 25.11. verloren.
  28123,2 kHz schaltet täglich zur bürgerlichen Dämmerung (ein 15:50–16:00, letzte Messung 06:30–06:40 UTC), vermutlich eine Beleuchtung mit Dämmerungsschalter; möglicher Prüffall für V10 (DAEMMERUNGSSTOERER).
- [x] **V04 dcf77** (GERAETEFEHLER\_PEGELEINBRUCH, REFERENZSENDER\_AUS, DCF77\_BANDBREITENABWEICHUNG): Abschaltungen gegen veröffentlichte Abschaltzeiten des Senders halten; Gerätefehler und Senderausfall richtig unterschieden?
  Geprüft 2026-12-23, Version 1.0.0, Station 332, 14.11.–23.12.2026 (5587 Messungen, Raster 10 min): Pegel gegen die offiziellen Messdaten auf enams.de abgeglichen, erzeugte Diagramme plausibilisiert; keine Korrekturen am Helfer nötig.
  REFERENZSENDER\_AUS gegen das [Abschaltprotokoll der PTB](https://www.ptb.de/cms/fileadmin/internet/fachabteilungen/abteilung_4/4.4_zeit_und_frequenz/4.42/time_bulletins/dcf/log_2026.dcf) (Abschaltungen über 2 min, UTC): 27 Abschaltungen im Zeitraum, 21 davon mit mindestens einer Messung darin. **Bestätigt:** 15 Abschaltungen, alle ab 15 min Dauer (30.11. 00:42–04:12, 08:33–08:59; 01.12. 12:48–13:02; 06.12. 09:12–10:24; 07.12. 01:56–03:00; 08.12. 12:05–14:55, 21:15–21:57; 09.12. 04:13–04:40 sowie sieben kurze); 68 von 76 Messungen innerhalb einer Abschaltung gemeldet. **Verworfen:** 0, jede gemeldete Messung liegt in einer veröffentlichten Abschaltung. **Übersehen:** 6 kurze Abschaltungen von 3–13 min (17.11. 10:31–10:40, 11:00–11:03; 07.12. 10:46–10:51; 08.12. 07:59–08:05, 08:35–08:47, 21:09–21:12): Die Messung liegt am Rand der Abschaltung oder zeigt einen normalen Träger, einmal ist zugleich das Rauschen erhöht (07.12. 10:50, +18 dB); am Rand einer langen Abschaltung ebenso 08.12. 14:40 (Rauschen +8 dB). Bei 10 min Raster ist das zu erwarten. Messungen mit nur um 8–10 dB abgesenktem Träger (z. B. 30.11. 00:50, 06.12. 09:00) liegen ebenfalls in Abschaltungen; die Einordnung als „Referenzsender aus“ ist dort richtig.
  GERAETEFEHLER\_PEGELEINBRUCH (27.11., 14.12., 19.12., 23.12.) liegt außerhalb aller PTB-Abschaltungen; Gerätefehler und Senderausfall sind richtig unterschieden. Das Protokoll enthielt beim Abruf am 23.12.2026 keine Einträge nach dem 09.12.; der Helfer meldet danach ebenfalls keine Abschaltung.
- [ ] **V05 linien** (OBERWELLEN\_TAKTFREQUENZ): Grundfrequenz und Schaltzeiten an einer bekannten Quelle nachmessen; Zuordnung der Wirkung in den Bändern prüfen
- [ ] **V06 kanten** (PLATEAU\_KANTEN): Kanten und Notches im Spektrum ansehen: technische Quelle (PLC, VDSL) oder Bandgrenze, Rundfunkband, Geräteeigenschaft?
- [ ] **V07 sprung** (PEGELSPRUNG\_DAUERHAFT): Bleibt die Stufe wirklich bestehen, und gibt es eine Ursache (Umbau, neues Gerät, Ausbreitung)? Ändert sich der Pegel an einer anderen Station ebenso?
  Vorab aus der Umsetzung von 0.3.0 (7i): 40 m am 20.12.2026 ist das Ende eines Contests und entfällt ab 0.4.0; die Stufen vom 22. bis 30.11.2026 in Kronach (160, 80, 60 m) haben wahrscheinlich eine großräumige Ursache.
- [ ] **V08 luecken** (KEINE\_MESSDATEN, SYSTEMATISCHE\_LUECKE): Gemeldete Lücken gegen Tages-ZIPs und Gerätedatenbank zählen; Ergänzungen richtig berücksichtigt?
- [ ] **V09 eingriffe** (EINGRIFF\_WIRKUNG): Berechnete Wirkung an Ein-/Aus-Versuchen mit bekannter Quelle nachrechnen; Fälle ohne Wirkung und „nicht messbar“ einbeziehen; ab 0.4.0 auch die zeitgleichen Merkmale: Trefferquote bei Quellen, die bekannt sind, und Zahl zufälliger Treffer
  Vorab aus der Umsetzung von 0.5.0 (7j): Paare mit Umkehr sind 160 m am 06.12. (09:48 und 11:51 UTC) und 630 m am 11.12.2026 (11:06 und 12:13 UTC). Die Änderung auf 30 m am 14.12. (05:20 UTC, −7,6 dB) kommt wahrscheinlich von einem starken Signal im Band kurz davor.
- [ ] **V10 tagesgang** (SOLAR\_WECHSELRICHTER, DAEMMERUNGSSTOERER, WIEDERKEHRENDER\_STOERER): Einsatz mit bekannter PV-Anlage auswerten; Verwechslung mit dem natürlichen Tagesgang der Ausbreitung ausschließen
  Vorab aus der Umsetzung von 0.3.0 (7i): Drei tägliche Quellen sind noch nicht bestimmt (Ortszeit): 80 m in Bayreuth abends ab etwa 19:20 Uhr, im Dezember ab 17:00 Uhr; 160 m in Kronach abends ab 17 bis 19 Uhr; 15 m in Kronach von etwa 07:10 bis 22:10 Uhr
- [ ] **V11 breitband** (KURZER\_BREITBANDIMPULS, BREITBAND\_EREIGNIS, BREITBAND\_NEIGUNG): Ereignisse gegen Gewitterdaten und Eingriffe halten; Form und Neigung am Spektrum nachvollziehen
  Vorab aus der Umsetzung von 0.4.0 (7d): Vom 14.11. bis 25.12.2026 meldete kein Flughafen im Umkreis der Messorte ein Gewitter. Der Hinweis auf Gewitter lässt sich erst mit Messungen aus der Gewittersaison prüfen.
- [ ] **V12 streuung** (ERHOEHTE\_STREUUNG): Gemeldete Tage und Nächte ansehen: technische Ursache, Gewitter oder Ausbreitung? Nächte unter 10 MHz mit einer zweiten Station vergleichen (25.11. und 27./28.11.2026 in Bayreuth waren auch an Station 331 in Kronach unruhig; offen sind 14./15.11., als beide Stationen in Kronach standen, und die Abende 12., 19. und 21.12. bei DR4W). Schwelle an ruhigen Tagen prüfen
- [ ] **V13 wetterbezug** (WETTERBEZUG): Mehrwöchige Daten mit bekanntem Wettereinfluss auswerten; Häufigkeit von Scheinzusammenhängen bestimmen
  Vorab aus der Umsetzung von 0.3.0 (7i): 12.–23.12.2026 bei DR4W ohne Wettereinfluss und ohne Scheinzusammenhang; Regen über 12 h am Stück fällt nicht auf
- [ ] **V14 wochengang** (WOCHENMUSTER): Mindestens zwei volle Wochen an einem Standort mit Gewerbe auswerten; Wirkung von Feiertagen prüfen
- [ ] **V15 zeitversatz** (ZEITVERSATZ\_MSTART): Gemeldete Sprünge gegen M\_Start und M\_Times in der Datenbank halten
- [ ] **V16 kalibrierung** (KALIBRIERABWEICHUNG): Bericht mit Gerätedatei und Datenbankwerten desselben Tages erzeugen und die Abweichung nachrechnen
- [ ] **V17 standort** (STANDORT\_UNBEKANNT): Je ein Bericht mit und ohne Standort im Gerätebuch: Meldung erscheint nur ohne Koordinaten

## 9. Referenzdiagramme (enams.de)

Bereitgestellte Diagramme der bestehenden Auswertung (Station MST\_ID 332, 30.11.2026) als Vorlage:

- **Wasserfall Fa:** X-Achse Zeit 0–24 UTC, Y-Achse Frequenz 0–31 MHz, Farbe = ITU-Rauschzahl Fa in dB über Rural, feste Skala −5 bis 40 dB.
- **Tagesübersicht dB über Rural:** vier Diagramme pro Tag mit je sechs Stundenlinien (00–05, 06–11, 12–17, 18–23 UTC), gesamter Frequenzbereich, b = 305 Hz, Kurven geglättet; Hilfslinien City (+9,6 dB), Residential (+5,3 dB) und Rural (0 dB) bis 30 MHz.
- **Absolutes Spektrum:** ein Messzeitpunkt, Feldstärke in dBµV/m, drei Bandbreiten 1,52 / 2,75 / 9,15 kHz; Titel mit Umweltdaten.

**Übernahme in die Architektur (Vorschläge):**

- City- und Residential-Linien im Referenzmodul.
- Tagesübersicht als zusätzliches Übersichtsdiagramm über den gesamten Bereich, ergänzend zu den Banddiagrammen.
- Glättung (z. B. gleitender Median über N Bins) als Parameter für Übersichten; Banddiagramme standardmäßig ungeglättet.
- Umweltdaten im Diagrammtitel.
- Fa-Farbskala mit festen Grenzen für den Wasserfall.

## 10. Dokumentation: Abbildungen und Build-Pipeline

Das Architekturdokument bleibt Text (Markdown), damit es in Git versioniert und verglichen werden kann. Für das Review erzeugt eine Pipeline daraus eine lesbare Fassung mit gerenderten Diagrammen und Bildern.

**Konventionen**

- Architekturdiagramme als PlantUML-Quelltext in Codeblöcken mit Sprache `plantuml`. Jede Quelle beginnt mit `@startuml <name>` (wird Dateiname der Grafik) und hat einen `title` (wird Bildunterschrift). In Claude Docs und auf GitHub erscheinen diese Blöcke als Quelltext; gerendert werden sie von der Pipeline.
- Beispielbilder als PNG unter `docs/bilder/`, Dateiname klein und ohne Leerzeichen. Der Dateiname steht im Alternativtext, z. B. `![Abbildung 4 – … (wochenvergleich_80m_kw48.png)](bilder/wochenvergleich_80m_kw48.png)`.
- Vor jedem Diagramm und Bild steht eine fette Bildunterschrift „Abbildung n – …“ mit der Kernaussage in einem Satz, damit das Dokument auch ohne Rendering lesbar bleibt.
- Die Daten hinter jedem Bild liegen als Text vor: Erzeugungsskript in `docs/skripte/`, Eingangsdaten sind die Testdaten von Station 332, die Kennzahlen stehen im Fließtext. Bilder werden nur neu erzeugt, nie von Hand bearbeitet.
- Die Skripte nutzen das Paket `enams` (seit 13.12.2026): Laden und Auswerten wie im Bericht über `enams.bericht.erzeugen.analysiere` (gemeinsamer Teil `docs/skripte/_gemeinsam.py`), Abbildungen 4, 5 und 7 sind die Diagrammfunktionen des Berichts, Abbildungen 6 und 9 zeichnen Darstellungen, die der Bericht noch nicht hat, mit Daten, Merkmalen und Markern aus dem Paket. Testdaten aus `ENAMS_TESTDATEN` (Makefile liest `.env`) oder `testdaten/`, nur `config.default.json`, ohne Wetterdaten: gleiche Bilder auf jedem Rechner, kein Internet nötig. Aufruf einzeln: `python3 -I docs/skripte/week80.py <Zielordner>`.

**Pipeline**

| Schritt | Werkzeug | Ergebnis |
| --- | --- | --- |
| 1. Quelle | `docs/architektur.md` im Repository; bis zum Umzug Export aus Claude Docs als Markdown, danach `docs/pipeline/bilder_verknuepfen.py` (stellt Bildverweise auf `docs/bilder/` um) | versionierter Text |
| 2. Bilder | `make bilder`: Skripte in `docs/skripte/` erzeugen die PNGs mit dem Paket `enams` aus den Testdaten | `docs/bilder/*.png` |
| 3. Diagramme | Pandoc mit Lua-Filter `docs/pipeline/plantuml.lua`: jeder `plantuml`-Block → `plantuml -tsvg` | `build/diagramme/*.svg` |
| 4. HTML | Pandoc mit Inhaltsverzeichnis, CSS, alle Bilder eingebettet | `build/architektur.html` (eine Datei) |
| 5. PDF | WeasyPrint aus der HTML-Fassung (dieselbe Engine wie der Einsatzbericht), Seitenzahlen „Seite X von Y“ | `build/architektur.pdf` |
| 6. Automatik | GitHub Actions bei jeder Änderung unter `docs/` | HTML und PDF als Build-Artefakt |

- Alle Werkzeuge stecken in einem eigenen Container (`Dockerfile.docs`: Pandoc, PlantUML mit Java und Graphviz, WeasyPrint); lokal reicht `make docs` bzw. `docker run --rm -v "$PWD":/work enams-docs`.
- Geprüft: Der Pandoc-Durchlauf mit Lua-Filter, Bildverknüpfung und eingebetteten Bildern läuft (mit einem Platzhalter für PlantUML). PlantUML selbst und WeasyPrint waren in der Entwicklungsumgebung nicht installierbar; die Diagramm-Syntax wird beim ersten echten Lauf geprüft.
- Erster Lauf in GitHub Actions (08.12.2026) scheiterte: Debian Bookworm liefert Pandoc 2.17, das `--embed-resources` noch nicht kennt (ab 2.19). Seitdem baut der Container auf Debian Trixie (Pandoc 3.1). WeasyPrint 62.3 läuft nur mit pydyf bis 0.10 (neuere Versionen brechen die PDF-Erzeugung ab), deshalb ist pydyf festgelegt. Das PDF entsteht aus der HTML-Fassung, weil WeasyPrint beim Aufruf über Pandoc die Bilder aus `docs/bilder/` nicht fand (Pfade vom Projektordner aus aufgelöst; das PDF hatte keine Bilder). Ergebnis im Container: HTML und PDF (93 Seiten) mit allen Bildern und Diagrammen.

````lua
-- docs/pipeline/plantuml.lua: rendert ```plantuml-Blöcke zu SVG und ersetzt sie durch eine Abbildung
local ausgabe = os.getenv("DIAGRAMM_VERZEICHNIS") or "build/diagramme"
local plantuml = os.getenv("PLANTUML") or "plantuml"

function CodeBlock(el)
  if not el.classes:includes("plantuml") then
    return nil
  end
  os.execute("mkdir -p " .. ausgabe)
  local name = el.text:match("@startuml%s+([%w_%-]+)") or pandoc.utils.sha1(el.text):sub(1, 12)
  local datei = ausgabe .. "/" .. name .. ".svg"
  local svg = pandoc.pipe(plantuml, {"-tsvg", "-pipe", "-charset", "UTF-8"}, el.text)
  local f = assert(io.open(datei, "w"))
  f:write(svg)
  f:close()
  local titel = el.text:match("\ntitle%s+([^\n]+)") or name
  return pandoc.Para({pandoc.Image({pandoc.Str(titel)}, datei, titel)})
end
````

```makefile
# Makefile: Markdown + PlantUML + Bilder -> HTML und PDF
DOC    := docs/architektur.md
BUILD  := build
FILTER := docs/pipeline/plantuml.lua
CSS    := docs/pipeline/stil.css
TITEL  := ENAMS-Auswertung – Architektur
PANDOC := pandoc $(DOC) --from=markdown --resource-path=docs:. --lua-filter=$(FILTER) \
          --toc --toc-depth=2 --standalone --metadata title="$(TITEL)" --css=$(CSS)

.PHONY: docs bilder test clean

docs: $(BUILD)/architektur.html $(BUILD)/architektur.pdf

$(BUILD)/architektur.html: $(DOC) $(FILTER) $(CSS) $(wildcard docs/bilder/*)
	mkdir -p $(BUILD)
	$(PANDOC) --embed-resources -o $@

# PDF aus der HTML-Fassung: Dort sind Bilder und Diagramme schon eingebettet
$(BUILD)/architektur.pdf: $(BUILD)/architektur.html
	weasyprint $< $@

PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

bilder:
	for s in docs/skripte/[!_]*.py; do $(PYTHON) -I "$$s" docs/bilder || exit 1; done

test:
	python3 -m pytest -q

clean:
	rm -rf $(BUILD)
```

```dockerfile
# Dockerfile.docs: Werkzeuge für die Lesefassung
FROM python:3.12-slim-trixie
RUN apt-get update \
 && apt-get install -y --no-install-recommends make pandoc plantuml graphviz fonts-dejavu-core \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir weasyprint==62.3 pydyf==0.10.0
WORKDIR /work
CMD ["make", "docs"]
```

```yaml
# .github/workflows/docs.yml
name: Dokumentation
on:
  push:
    paths: ["docs/**", "Makefile", "Dockerfile.docs", ".github/workflows/docs.yml"]
  workflow_dispatch:

jobs:
  lesefassung:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - name: Werkzeug-Image bauen
        run: docker build -f Dockerfile.docs -t enams-docs .
      - name: HTML und PDF erzeugen
        run: docker run --rm -v "$PWD":/work enams-docs make docs
      - uses: actions/upload-artifact@v7
        with:
          name: architektur-lesefassung
          path: |
            build/architektur.html
            build/architektur.pdf
```

## 11. Anhang: Code-Snippets

Die folgenden Module setzen alles um, was sich mit den gelieferten Daten von Station 332 bereits prüfen ließ; alle 51 Tests laufen gegen diese Daten erfolgreich (Python 3.13, pandas, NumPy; pymysql für den Datenbankzugriff, odfpy für das Gerätebuch). Noch nicht enthalten: Diagramme (Prototypen mit matplotlib, Zielarchitektur Plotly), Wetterabruf, Berichtserzeugung und Sprachmodell, weil dafür noch keine Daten oder Entscheidungen vorliegen.

```text
enams-auswertung/
├── .gitignore               schützt config.local.json und Messdaten
├── config.default.json      Default-Werte, ohne Zugangsdaten
├── config.local.json        beim ersten Start angelegt, nicht im Repository
├── enams/
│   ├── modell.py            gemeinsames Datenformat Spektren
│   ├── konfig.py            Konfiguration, Standort-Default
│   ├── quellen/
│   │   ├── csv_dateien.py   Tages-ZIP mit RSFS/PSFS
│   │   ├── datenbank.py     ENAMSpublic: aligneddata, alignmentdata
│   │   ├── sqldump.py       Offline-Import aus mysqldump
│   │   ├── tagesdateien.py  Tages-ZIPs aus der Datenbank schreiben, Abgleich, Ergänzung der Gerätedateien
│   │   ├── geraetebuch.py   Gerätebuch (seit 0.15.0 JSON-Export der App, 4d)
│   │   ├── wetter.py        Wetterdaten (Bright Sky / Open-Meteo)
│   │   ├── kp_index.py      Kp-Index und Ap (GFZ Potsdam)
│   │   ├── gewitter.py      Gewitter in der Umgebung aus den Meldungen der Flughäfen (IEM)
│   │   └── webdienst.py     Abruf und Einlesen gespeicherter Dateien für diese drei Dienste
│   ├── referenz.py          Rural/ITU-R P.372, Bandbreiten, Sonnenstand
│   ├── dcf77.py             Antennenprüfung
│   ├── merkmale.py          Merkmale (Klasse Merkmal, feste Felder), Plausibilitätsprüfung
│   ├── texte.py             Beschreibungen der Merkmale: Fließtext und Gliederung aus denselben Punkten
│   ├── diagramm_marker.py   Marker ohne Überlappung
│   ├── bericht_id.py        UUID v7, Dateinamen, SHA-256
│   ├── spektrum.py          Spektren je Bandbreite in dB über Rural
│   ├── wissen.py            Wissenskatalog, Vorkommen (SQLite), Historie, KI-Kontext
│   ├── erkenner.py          Kontext mit den Messdaten, Lauf aller Helfer
│   ├── protokoll.py         Eingriffsprotokoll vor Ort (SQLite, Historie, Vorlage, Import)
│   ├── bericht/             Einsatzbericht: daten, kontext (Eingaben der Helfer), kennzahlen, diagramme, erzeugen, glossar (Verlinkung),
│   │                        historie (Änderungshistorie), ki (KI-Interpretation, Zahlenprüfung);
│   │                        vorlage/ mit bericht.html.j2, bericht.css, glossar.yaml
│   ├── zeitreihen.py        gemeinsame Funktionen für Messreihen: Bandpegel, Kanten, Zeitbereiche, Übersicht, Rangtest, Zahlenformat
│   ├── tagesauszug.py       je Tag aus dem vollen Spektrum: Rauschen neben den Bändern, Kandidaten für Dauerträger
│   ├── abruf.py             Abgleich Gerätedatenbank -> Tages-ZIPs (Kommandozeile)
│   ├── stoerbilder.py       Störer-Merkmale zu Störbildern zusammenfassen, Doppelmeldungen verknüpfen (7k)
│   ├── geraetedaten.py      Kalibrierdatum, Gerätesoftware, Umweltdaten für den Bericht (4a)
│   └── helfer/              versionierte Analyse-Helfer + Kommandozeile (luecken, dcf77, zeitversatz,
│                            kalibrierung, standort, raster, eingriffe, aenderung, linien, tagesgang,
│                            wochengang, streuung, sprung, wetterbezug, breitband, kanten, dauertraeger)
├── wissen/kategorien/       27 Katalogeinträge (YAML)
├── vorlagen/                eingriffsprotokoll.csv zum Ausfüllen am Standort
├── tools/geheimnis_pruefung.py   Prüfung für Git-Hooks und CI
├── tools/versions_pruefung.py    Versionsnummern je Commit (pre-commit-Hook)
├── .githooks/               pre-commit, pre-push
├── docs/                    Architektur, Bilder, Skripte, Pipeline
└── tests/                   Regressionstests mit Station 332, Ergebnisvergleich (Referenz in referenz/)
```

### config.default.json

```json
{
  "default_location": {"name": "Baunatal", "lat": 51.2577, "lon": 9.4183, "country": "DE"},
  "database": {
    "database": "ENAMSpublic",
    "table_measurements": "aligneddata",
    "table_calibration": "alignmentdata",
    "trailing_min": 60,
    "access": {"host": "", "port": 3306, "user": "", "password": ""}
  },
  "language_model": {
    "enabled": true, "default": "claude", "attempts": 3,
    "access": {"anthropic": {"api_key": ""}, "openai": {"url": "https://api.openai.com/v1", "api_key": ""},
               "ollama": {"url": "http://127.0.0.1:11434"}},
    "models": {
      "claude": {"provider": "anthropic", "model": "claude-opus-5-5", "effort": "high", "fallbacks": "default",
                 "timeout_s": 300, "max_tokens": 16000},
      "chatgpt": {"provider": "openai", "model": "gpt-5", "effort": "medium", "timeout_s": 300, "max_tokens": 16000}}
  },
  "report": {"logo": "vorlagen/DARC_Logo.svg", "raw_data_zip_manual": true, "raw_data_zip_automatic": false},
  "intervention_log": {"database": "daten/protokoll.sqlite", "entry_timezone": "Europe/Berlin"},
  "cache": {"enabled": true, "directory": "daten/cache"},
  "eingriffe": {"window_min": 30, "threshold_db": 1.0, "min_measurements": 2, "max_chance_single": 0.025, "max_chance_pair": 0.001},
  "dcf77": {
    "location": "Süddeutschland",
    "expected_dbuvm": 63.0,
    "tolerance_db": 6.0,
    "reference_bandwidth": "1.52 kHz",
    "bandwidth_threshold_db": 3.0
  },
  "findings": {
    "systematic_min_days": 5,
    "transmitter_off_tolerance_db": 6.0,
    "device_fault_drop_db": 20.0,
    "merge_max_gap_min": 30,
    "calibration_tolerance_db": 0.1,
    "calibration_samples_per_day": 4
  },
  "interference_patterns": {
    "correlation_min": 0.8,
    "recurrence": true,
    "frequency_overlap_min": 0.5,
    "comb_spacing_tolerance": 0.03,
    "related_spacing_tolerance": 0.002,
    "duplicate_overlap_min": 0.25,
    "duplicate_min_fraction": 0.5,
    "quiet_window_h": 2.0,
    "quiet_min_in_window": 3,
    "quiet_min_same_time": 2,
    "comparable_min_fraction": 0.5,
    "measurable_db": 1.0
  },
  "review": {
    "time_margin_h": 2.0, "min_window_h": 6.0, "max_window_h": 30.0, "edge_window_h": 6.0, "max_windows": 3,
    "freq_margin": 0.5, "min_freq_margin_khz": 20.0, "max_freq_groups": 3, "max_bins": 600, "cached_days": 4
  },
  "bands_khz": {
    "2200 m": [135.7, 137.8], "630 m": [472.0, 479.0], "160 m": [1810.0, 2000.0],
    "80 m": [3500.0, 3800.0], "60 m": [5351.5, 5366.5], "40 m": [7000.0, 7200.0],
    "30 m": [10100.0, 10150.0], "20 m": [14000.0, 14350.0], "17 m": [18068.0, 18168.0],
    "15 m": [21000.0, 21450.0], "12 m": [24890.0, 24990.0], "10 m": [28000.0, 29700.0]
  },
  "ft8_khz": {
    "160 m": [1840.0, 1843.0], "80 m": [3573.0, 3576.0], "60 m": [5357.0, 5360.0], "40 m": [7074.0, 7077.0],
    "30 m": [10136.0, 10139.0], "20 m": [14074.0, 14077.0], "17 m": [18100.0, 18103.0],
    "15 m": [21074.0, 21077.0], "12 m": [24915.0, 24918.0], "10 m": [28074.0, 28077.0]
  }
}
```

### .gitignore

```text
# Lokale Konfiguration mit Zugangsdaten – nie veröffentlichen
config.local.json
*.local.json
.env
secrets/

# Mess- und Testdaten (personen- und standortbezogen, groß)
testdaten/
daten/
berichte/
*.zip
*.sql

# Python
__pycache__/
*.pyc
.pytest_cache/
.venv/

# Build-Ausgaben
build/
```

### enams/modell.py

```python
"""Gemeinsames Datenformat aller Quellen: ein Tag bzw. Zeitraum als Spektren-Matrix."""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np

RASTER_MIN = 10  # Standardraster; tatsächliches Raster wird aus den Daten bestimmt


@dataclass
class Spektren:
    """Messwerte einer Station: Zeilen = Frequenz-Bins, Spalten = Messzeitpunkte (UTC)."""
    station: int
    art: str                      # "RMS" oder "Peak"
    frequenzen_hz: np.ndarray     # (n_bins,)
    zeiten_utc: list[dt.datetime] # (n_zeiten,), tatsächliche Messzeit
    werte_dbuvm: np.ndarray       # (n_bins, n_zeiten), Feldstärke je Bin in dBµV/m
    bin_breite_hz: float
    quelle: str                   # "csv" oder "datenbank"
    meta: list[dict] = field(default_factory=list)  # je Messung: Versionen, Umweltdaten, ...

    def raster_minuten(self) -> int:
        """Messraster aus den Daten ableiten (2, 5 oder 10 Minuten), nicht annehmen."""
        if len(self.zeiten_utc) < 2:
            return RASTER_MIN
        d = np.diff([t.timestamp() for t in self.zeiten_utc]) / 60
        return int(round(float(np.median(d))))

    def band(self, f_lo_hz: float, f_hi_hz: float) -> "Spektren":
        m = (self.frequenzen_hz >= f_lo_hz) & (self.frequenzen_hz <= f_hi_hz)
        return Spektren(self.station, self.art, self.frequenzen_hz[m], self.zeiten_utc,
                        self.werte_dbuvm[m], self.bin_breite_hz, self.quelle, self.meta)
```

### enams/konfig.py

```python
"""Konfiguration in zwei Dateien.

- config.default.json: Default-Werte, liegt im Repository, enthält NIE Zugangsdaten.
- config.local.json:   wird beim ersten Start angelegt, bleibt dauerhaft erhalten, steht in .gitignore.
                       Enthält Zugangsdaten (Datenbank, Sprachmodell) und lokale Abweichungen.

Geladen wird: Default <- lokale Datei <- Umgebungsvariablen (für Docker-Secrets).
"""
from __future__ import annotations
import copy, json, os, stat
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
DEFAULT_PFAD = Path(os.environ.get("ENAMS_CONFIG_DEFAULT", WURZEL / "config.default.json"))
LOKAL_PFAD = Path(os.environ.get("ENAMS_CONFIG_LOCAL", WURZEL / "config.local.json"))

# Gerüst der lokalen Datei beim ersten Start; Werte trägt der Betreiber selbst ein.
LOKAL_VORLAGE = {
    "_note": "Lokale Konfiguration. Nicht veröffentlichen (steht in .gitignore). "
                "Werte hier überschreiben config.default.json.",
    "database": {"access": {"host": "", "port": 3306, "user": "", "password": ""}},
    "language_model": {"access": {"anthropic": {"api_key": ""}, "openai": {"api_key": ""}}},
}
# Schlüsselnamen, die in der Default-Datei leer bleiben müssen
GEHEIM = {"passwort", "password", "api_schluessel", "api_key", "token", "secret"}
# Umgebungsvariablen haben Vorrang (z. B. Docker-Secrets): Variable -> Pfad in der Konfiguration
UMGEBUNG = {
    "ENAMS_DB_HOST": ("database", "access", "host"),
    "ENAMS_DB_USER": ("database", "access", "user"),
    "ENAMS_DB_PASSWORD": ("database", "access", "password"),
    "ENAMS_LLM_API_KEY": ("language_model", "access", "anthropic", "api_key"),
    "ENAMS_OPENAI_API_KEY": ("language_model", "access", "openai", "api_key"),
}


def _zusammenfuehren(basis: dict, ueber: dict) -> dict:
    out = copy.deepcopy(basis)
    for k, v in ueber.items():
        out[k] = _zusammenfuehren(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def geheimnisse_in(cfg, pfad: str = "") -> list[str]:
    """Pfade aller nicht-leeren Geheimnis-Felder (zum Schutz der Default-Datei)."""
    funde = []
    if isinstance(cfg, dict):
        for k, v in cfg.items():
            p = f"{pfad}.{k}" if pfad else k
            if k.lower() in GEHEIM and v not in ("", None):
                funde.append(p)
            funde += geheimnisse_in(v, p)
    return funde


def lege_lokal_an(pfad: Path = LOKAL_PFAD) -> bool:
    """Legt die lokale Datei beim ersten Start an (nur Besitzer darf lesen/schreiben). True = neu angelegt."""
    if pfad.exists():
        return False
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(LOKAL_VORLAGE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(pfad, stat.S_IRUSR | stat.S_IWUSR)
    return True


def lade(default_pfad: Path = DEFAULT_PFAD, lokal_pfad: Path | None = LOKAL_PFAD, umgebung: bool = True) -> dict:
    with open(default_pfad, encoding="utf-8") as fh:
        cfg = json.load(fh)
    funde = geheimnisse_in(cfg)
    if funde:
        raise ValueError(f"Zugangsdaten in {default_pfad} gefunden ({', '.join(funde)}) – gehören in die lokale Datei")
    if lokal_pfad is not None:
        if lege_lokal_an(lokal_pfad):
            print(f"Lokale Konfiguration angelegt: {lokal_pfad} – bitte Zugangsdaten eintragen.")
        with open(lokal_pfad, encoding="utf-8") as fh:
            cfg = _zusammenfuehren(cfg, json.load(fh))
    if umgebung:
        for var, pfad in UMGEBUNG.items():
            if os.environ.get(var):
                ziel = cfg
                for k in pfad[:-1]:
                    ziel = ziel.setdefault(k, {})
                ziel[pfad[-1]] = os.environ[var]
    return cfg


def standort(einsatz: dict | None, cfg: dict) -> tuple[dict, bool]:
    """Standort des Einsatzes laut Gerätebuch oder Default (Baunatal). Rückgabe: (standort, ist_default).
    Einsatzkoordinaten werden auf 0,1° gerundet verwendet (bewusst nicht der genaue Standort).
    ist_default=True muss der Bericht deutlich kennzeichnen (Architektur 7d, Standort-Default)."""
    from .quellen.geraetebuch import KOORDINATEN_NACHKOMMASTELLEN as n
    if einsatz and einsatz.get("lat") is not None and einsatz.get("lon") is not None:
        return {"name": einsatz.get("standort") or "Einsatzort", "lat": round(float(einsatz["lat"]), n),
                "lon": round(float(einsatz["lon"]), n), "land": einsatz.get("land") or "DE", "gerundet_grad": 10.0 ** -n}, False
    return dict(cfg["default_location"]), True
```

### enams/quellen/csv\_dateien.py

```python
"""Import der ENAMS-Tagesdateien (ZIP mit RSFS/PSFS-CSV).

Format (geprüft mit Station 332, 23.–30.11.2026): Semikolon, Dezimalkomma,
Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC (HH:MM), Wert = Feldstärke je Bin in dBµV/m.
"""
from __future__ import annotations
import datetime as dt, io, re, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
from ..modell import Spektren

DATEI_MUSTER = re.compile(r"(?P<art>RSFS|PSFS)(?P<station>\d+)_(?P<datum>\d{4}-\d{2}-\d{2})(?:_\d+)?\.csv$")


def _zeilen_auswahl(freq_hz: np.ndarray, bereiche: list[tuple[float, float]] | None):
    if not bereiche:
        return None
    keep = np.zeros(len(freq_hz), bool)
    for lo, hi in bereiche:
        keep |= (freq_hz >= lo) & (freq_hz <= hi)
    return set(np.where(keep)[0] + 1)  # +1: Kopfzeile


def lese_csv(quelle, name: str, bereiche_hz: list[tuple[float, float]] | None = None) -> Spektren:
    """Eine RSFS- oder PSFS-Datei lesen. bereiche_hz begrenzt die eingelesenen Frequenzen (spart Speicher)."""
    m = DATEI_MUSTER.search(name)
    if not m:
        raise ValueError(f"Unbekannter Dateiname: {name}")
    tag = dt.date.fromisoformat(m["datum"])
    oeffne = (lambda: io.TextIOWrapper(quelle.open(name), encoding="utf-8")) if isinstance(quelle, zipfile.ZipFile) \
        else (lambda: open(Path(quelle) / name, encoding="utf-8"))
    zeilen = None
    if bereiche_hz:
        with oeffne() as fh:
            freq = pd.read_csv(fh, sep=";", decimal=",", usecols=[0]).iloc[:, 0].to_numpy(float)
        zeilen = _zeilen_auswahl(freq, bereiche_hz)
    with oeffne() as fh:
        df = pd.read_csv(fh, sep=";", decimal=",", index_col=0,
                         skiprows=(lambda r: r != 0 and r not in zeilen) if zeilen is not None else None)
    zeiten = [dt.datetime.combine(tag, dt.time.fromisoformat(c), dt.timezone.utc) for c in df.columns]
    f = df.index.to_numpy(float)
    return Spektren(station=int(m["station"]), art="RMS" if m["art"] == "RSFS" else "Peak",
                    frequenzen_hz=f, zeiten_utc=zeiten, werte_dbuvm=df.to_numpy(float),
                    bin_breite_hz=float(np.median(np.diff(f))), quelle="csv")


def lese_tageszip(zip_pfad, art: str = "RMS", bereiche_hz=None) -> Spektren:
    """Tages-ZIP (z. B. 332_2026-11-30.zip) öffnen und RMS- oder Peak-Datei lesen."""
    praefix = "RSFS" if art == "RMS" else "PSFS"
    with zipfile.ZipFile(zip_pfad) as z:
        name = next(n for n in z.namelist() if Path(n).name.startswith(praefix) and n.endswith(".csv"))
        return lese_csv(z, name, bereiche_hz)


def auf_tagesraster(sp: Spektren, tag: dt.date, raster_min: int | None = None):
    """Messungen auf das volle Tagesraster legen; fehlende Zeitpunkte werden NaN (Lücken, 'keine Daten')."""
    r = raster_min or sp.raster_minuten()
    start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    slots = [start + dt.timedelta(minutes=r * i) for i in range(24 * 60 // r)]
    grid = np.full((len(sp.frequenzen_hz), len(slots)), np.nan)
    index = {t: i for i, t in enumerate(slots)}
    for j, t in enumerate(sp.zeiten_utc):
        if t in index:
            grid[:, index[t]] = sp.werte_dbuvm[:, j]
    return grid, slots
```

### enams/quellen/datenbank.py

```python
"""Lesender Zugriff auf die Gerätedatenbank ENAMSpublic (MariaDB auf dem ENAMS-Gerät).

Befunde aus Station 332 (04.12.2026), die hier umgesetzt sind:
- Spektren sind 32-Bit-Float, Little Endian, bereits kalibriert in dBm an 50 Ohm je Bin.
  Feldstärke in dBµV/m = Wert + 90 + 10*log10(50) = Wert + 106,99 dB.
- M_Start liegt in UTC-Sicht 1 h vor der echten Messzeit. Die echte Messzeit kommt aus M_Times
  (Unix-Zeit); M_Start dient nur als Schlüssel. Der Versatz wird je Datensatz berechnet.
- CAL_DATE = 2019-10-01 10:00:00 ist der Standardwert und bedeutet "unbekannt".
"""
from __future__ import annotations
import datetime as dt, math, re
import numpy as np
from ..modell import Spektren

DBM_ZU_DBUV = 90.0 + 10 * math.log10(50.0)  # 106,99 dB, physikalische Umrechnung dBm (50 Ohm) -> dBµV
CAL_DATE_DEFAULT = dt.datetime(2019, 10, 1, 10, 0, 0)

SPALTEN_MESSUNG = [
    "DEV_ID", "LOC_ID", "LOC_GEO", "M_Start", "M_Times", "M_Duration", "R_VERS", "P_VERS", "DAT_TYP",
    "BIN_Width", "Bin_Count", "F_Lower", "F_Upper", "F_Switch", "B_Switch", "Segment_Duplicates",
    "FFT_Window", "Noise_Bandwidth", "Eval_Type", "Sample_Rate", "STFFT_Length", "Overlap", "Samples_Per_FFT",
    "Peak_Bin_Width", "Peak_Bin_Count", "Peak_F_Lower", "Peak_F_Upper", "Peak_Type", "Peak_Window",
    "CPU_Temp", "V_Antenna", "Temp_Outside", "Humidity", "Air_Pressure", "Free_MB_SHM", "Free_Memory", "CRC",
    "PowerSpectrum_RMS", "PowerSpectrum_Peak",
]
META_FELDER = ["R_VERS", "P_VERS", "DAT_TYP", "FFT_Window", "Noise_Bandwidth", "Eval_Type", "Sample_Rate",
               "STFFT_Length", "Overlap", "Samples_Per_FFT", "Peak_Type", "Peak_Window", "CPU_Temp", "V_Antenna",
               "Temp_Outside", "Humidity", "Air_Pressure", "Free_MB_SHM", "Free_Memory", "LOC_ID", "LOC_GEO", "CRC"]


# ---------- Verbindung und Schema ----------

def verbinde(cfg: dict):
    """Schreibgeschützte Verbindung. Zugangsdaten stehen nie im Repository."""
    import pymysql  # erst hier, damit der CSV-Weg ohne Datenbanktreiber läuft
    c = cfg["database"]; z = c["access"]  # Zugangsdaten aus config.local.json oder Umgebungsvariablen
    if not (z.get("host") and z.get("user")):
        raise RuntimeError("Datenbankzugang fehlt – in config.local.json eintragen")
    conn = pymysql.connect(host=z["host"], port=int(z.get("port", 3306)), user=z["user"],
                           password=z.get("password", ""), database=c["database"], autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        # Bewusst KEIN 'SET time_zone': M_Start dient nur als Schlüssel, die Messzeit kommt aus M_Times.
    return conn


def pruefe_schema(conn, datenbank: str, tabelle: str, erwartet: list[str]) -> list[str]:
    """Liefert fehlende Spalten (leer = Schema passt). Wird beim Start und vor jedem Import ausgeführt."""
    with conn.cursor() as cur:
        cur.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                    (datenbank, tabelle))
        vorhanden = {r[0] for r in cur.fetchall()}
    return [s for s in erwartet if s not in vorhanden]


# ---------- Dekodierung (rein, ohne Datenbankverbindung testbar) ----------

def blob_zu_float32(b: bytes, anzahl: int | None = None) -> np.ndarray:
    if len(b) % 4:
        raise ValueError(f"Blob-Länge {len(b)} ist kein Vielfaches von 4")
    a = np.frombuffer(b, "<f4").astype(np.float64)
    if anzahl is not None and len(a) != anzahl:
        raise ValueError(f"Blob hat {len(a)} Werte, erwartet {anzahl}")
    return a


def messzeit_aus_mtimes(m_times) -> dt.datetime:
    """Erste Unix-Zeit aus M_Times (gespeichert als Text einer Python-Liste) = Messbeginn in UTC."""
    text = m_times.decode("utf-8", "replace") if isinstance(m_times, (bytes, bytearray)) else str(m_times)
    zahl = re.search(r"\d{9,}\.?\d*", text)
    if not zahl:
        raise ValueError("M_Times enthält keine Unix-Zeit")
    t = dt.datetime.fromtimestamp(float(zahl.group()), dt.timezone.utc)
    return t.replace(second=0, microsecond=0)  # auf Rasterminute


def _zahl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return x


def dekodiere_messung(rec: dict) -> dict:
    """Eine Zeile aus aligneddata in Frequenzachsen, Feldstärken (dBµV/m) und Metadaten umwandeln."""
    n_rms, n_pk = int(rec["Bin_Count"]), int(rec["Peak_Bin_Count"])
    rms = blob_zu_float32(rec["PowerSpectrum_RMS"], n_rms) + DBM_ZU_DBUV
    pk = blob_zu_float32(rec["PowerSpectrum_Peak"], n_pk) + DBM_ZU_DBUV
    f_rms = np.linspace(float(rec["F_Lower"]), float(rec["F_Upper"]), n_rms)          # wie die CSV des Geräts
    f_pk = np.linspace(float(rec["Peak_F_Lower"]), float(rec["Peak_F_Upper"]), n_pk)
    messzeit = messzeit_aus_mtimes(rec["M_Times"])
    m_start = rec["M_Start"] if isinstance(rec["M_Start"], dt.datetime) else dt.datetime.fromisoformat(str(rec["M_Start"]))
    versatz_min = round((messzeit.replace(tzinfo=None) - m_start).total_seconds() / 60)
    meta = {k: _zahl(rec.get(k)) for k in META_FELDER}
    meta.update(M_Start=m_start, messzeit_utc=messzeit, versatz_mstart_min=versatz_min)
    return {"station": int(rec["DEV_ID"]), "messzeit_utc": messzeit, "f_rms": f_rms, "rms_dbuvm": rms,
            "bin_breite": float(rec["BIN_Width"]), "f_peak": f_pk, "peak_dbuvm": pk,
            "peak_bin_breite": float(rec["Peak_Bin_Width"]), "meta": meta}


def zu_spektren(dekodiert: list[dict], art: str = "RMS") -> Spektren:
    """Mehrere dekodierte Messungen zu einer Spektren-Matrix zusammenfassen (zeitlich sortiert)."""
    d = sorted(dekodiert, key=lambda x: x["messzeit_utc"])
    key_f, key_v, key_b = ("f_rms", "rms_dbuvm", "bin_breite") if art == "RMS" else ("f_peak", "peak_dbuvm", "peak_bin_breite")
    return Spektren(station=d[0]["station"], art=art, frequenzen_hz=d[0][key_f],
                    zeiten_utc=[x["messzeit_utc"] for x in d], werte_dbuvm=np.column_stack([x[key_v] for x in d]),
                    bin_breite_hz=d[0][key_b], quelle="datenbank", meta=[x["meta"] for x in d])


# ---------- Abfragen ----------

def lese_messungen(conn, cfg: dict, station: int, von_utc: dt.datetime, bis_utc: dt.datetime) -> list[dict]:
    """Messungen eines Zeitraums. Weil M_Start versetzt sein kann, wird großzügig abgefragt
    und anschließend nach der echten Messzeit (M_Times) gefiltert."""
    t = cfg["database"]["table_measurements"]
    puffer = dt.timedelta(hours=3)
    sql = f"SELECT {', '.join(SPALTEN_MESSUNG)} FROM {t} WHERE DEV_ID=%s AND M_Start >= %s AND M_Start < %s ORDER BY M_Start"
    with conn.cursor() as cur:
        cur.execute(sql, (station, (von_utc - puffer).replace(tzinfo=None), (bis_utc + puffer).replace(tzinfo=None)))
        zeilen = [dict(zip(SPALTEN_MESSUNG, r)) for r in cur.fetchall()]
    out = [dekodiere_messung(z) for z in zeilen]
    return [m for m in out if von_utc <= m["messzeit_utc"] < bis_utc]


def dekodiere_kalibrierung(rec: dict) -> dict:
    cal = rec["CAL_DATE"] if isinstance(rec["CAL_DATE"], dt.datetime) else dt.datetime.fromisoformat(str(rec["CAL_DATE"]))
    k = {"station": int(rec["DEV_ID"]), "kalibrierdatum_utc": None if cal == CAL_DATE_DEFAULT else cal,
         "band_trennung_hz": float(rec["F_12"]), "bin_breite_hz": float(rec["BIN_WID"])}
    for band in ("1", "2"):
        n = int(rec[f"BIN_ANZ_{band}"])
        k[f"f_{band}"] = float(rec[f"F_UG_{band}"]) + k["bin_breite_hz"] * np.arange(n)
        k[f"CAL_{band}"] = blob_zu_float32(rec[f"CAL_{band}"], n)
        k[f"AKF_{band}"] = blob_zu_float32(rec[f"AKF_{band}"], n)
    return k


def lese_kalibrierung(conn, cfg: dict, station: int) -> dict | None:
    """Neuester Kalibrierdatensatz einer Station; dient im Bericht der Nachweisführung
    (die Korrekturen sind in den Spektren bereits angewendet)."""
    t = cfg["database"]["table_calibration"]
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {t} WHERE DEV_ID=%s ORDER BY CAL_DATE DESC LIMIT 1", (station,))
        r = cur.fetchone()
        if not r:
            return None
        return dekodiere_kalibrierung(dict(zip([d[0] for d in cur.description], r)))
```

### enams/quellen/sqldump.py

```python
"""Liest Tabellen aus einer mysqldump-Datei (mit --hex-blob) ohne Datenbankverbindung.
Nutzen: Offline-Import und Testdaten (gleiches Zeilenformat wie eine Datenbankabfrage)."""
from __future__ import annotations
import re


def _spalten(text: str, tabelle: str) -> list[str]:
    block = text.split(f"CREATE TABLE `{tabelle}`", 1)[1].split("PRIMARY KEY", 1)[0]
    return re.findall(r"^\s+`(\w+)`", block, re.M)


def _werte(teil: str) -> list[str]:
    vals, cur, in_str, esc = [], [], False, False
    for ch in teil:
        if in_str:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == "'": in_str = False
            cur.append(ch); continue
        if ch == "'": in_str = True; cur.append(ch); continue
        if ch == ",": vals.append("".join(cur)); cur = []; continue
        cur.append(ch)
    vals.append("".join(cur))
    return vals


def _wert(x: str):
    if x == "NULL": return None
    if x.startswith("0x"): return bytes.fromhex(x[2:])
    if x.startswith("'"): return x[1:-1].replace("\\'", "'")
    return x


def lese_tabelle(pfad: str, tabelle: str) -> list[dict]:
    with open(pfad, encoding="utf-8") as fh:
        kopf = fh.read(50000)
    spalten = _spalten(kopf, tabelle)
    zeilen, aktiv = [], False
    with open(pfad, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(f"INSERT INTO `{tabelle}`"):
                aktiv = True; continue
            if aktiv and line.startswith("("):
                body = line.strip().rstrip(";").rstrip(",")
                for teil in body[1:-1].split("),("):
                    zeilen.append(dict(zip(spalten, (_wert(v) for v in _werte(teil)))))
                if line.rstrip().endswith(";"): aktiv = False
    return zeilen
```

### enams/quellen/geraetebuch.py

Stand der ersten Phase (ODS-Tabelle). Seit Programmversion 0.15.0 liest das Modul die JSON-Exporte der App (4d).

```python
"""Import des Gerätebuchs (ODS, Entwurf). Die Zellpositionen stehen hier zentral;
ändert sich der Entwurf, wird nur diese Zuordnung angepasst.

Koordinaten (Spalten Breitengrad, Längengrad; Dezimalgrad, Süd und West negativ) werden schon beim Einlesen
auf KOORDINATEN_NACHKOMMASTELLEN gerundet (0,1° ≈ 11 km bzw. 7 km): Für Sonnenstand und Wetter reicht das,
und der genaue Standort gelangt so weder in Bericht noch Protokoll."""
from __future__ import annotations
import datetime as dt
import pandas as pd

KOPF_ZEILE_EINSAETZE = "Von"  # Zeile, in der die Einsatztabelle beginnt
KOORDINATEN_NACHKOMMASTELLEN = 1


def _text(v):
    return None if pd.isna(v) else str(v).strip()


def koordinate(v, grenze: float, name: str) -> float | None:
    """Zelle als Dezimalgrad (Zahl oder Text, Komma oder Punkt), gerundet; leer = None."""
    if v is None or (not isinstance(v, str) and pd.isna(v)) or str(v).strip() == "":
        return None
    try:
        x = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except ValueError:
        raise ValueError(f"Gerätebuch: {name} „{v}“ ist keine Zahl (Dezimalgrad, z. B. 49,9)") from None
    if not -grenze <= x <= grenze:
        raise ValueError(f"Gerätebuch: {name} {x} liegt außerhalb von ±{grenze:g}°")
    return round(x, KOORDINATEN_NACHKOMMASTELLEN)


def lese_geraetebuch(pfad: str) -> dict:
    df = pd.read_excel(pfad, engine="odf", header=None)
    station = {}
    for _, z in df.iterrows():
        werte = [_text(v) for v in z.tolist()]
        for i, w in enumerate(werte[:-1]):
            if w == "ENAMS-ID": station["id"] = int(float(werte[i + 1]))
            elif w == "Gerätename": station["name"] = werte[i + 1]
            elif w == "Geräte S/N": station["seriennummer"] = werte[i + 1].split(".")[0] if werte[i + 1] else None
    kopf_idx = df.index[df.iloc[:, 0].astype(str).str.strip() == KOPF_ZEILE_EINSAETZE][0]
    kopf = [_text(v) for v in df.loc[kopf_idx].tolist()]
    einsaetze = []
    for _, z in df.loc[kopf_idx + 1:].iterrows():
        r = dict(zip(kopf, z.tolist()))
        if pd.isna(r.get("Von")):
            continue
        bis = r.get("Bis")
        einsaetze.append({
            "station": station.get("id"),
            "von": pd.Timestamp(r["Von"]).to_pydatetime().replace(tzinfo=dt.timezone.utc),
            "bis": None if pd.isna(bis) else pd.Timestamp(bis).to_pydatetime().replace(tzinfo=dt.timezone.utc),
            "verantwortlicher": _text(r.get("Verantwortlicher")),
            "standort": _text(r.get("Standort")),
            "einordnung": _text(r.get("Einordnung (rural/residential/city)")),
            "merkmale": {"solaranlage": _text(r.get("Solaranlage"))},
            "lat": koordinate(r.get("Breitengrad"), 90, "Breitengrad"),
            "lon": koordinate(r.get("Längengrad"), 180, "Längengrad"),
            "land": (_text(r.get("Land")) or "").upper() or None,
        })
    return {"station": station, "einsaetze": einsaetze}


def einsatz_fuer(geraetebuch: dict, zeitpunkt_utc: dt.datetime) -> dict | None:
    """Einsatz, zu dem ein Messzeitpunkt gehört; None = Messung außerhalb aller Einsätze (wird gemeldet)."""
    for e in geraetebuch["einsaetze"]:
        if e["von"] <= zeitpunkt_utc and (e["bis"] is None or zeitpunkt_utc < e["bis"]):
            return e
    return None
```

### enams/referenz.py

```python
"""Referenzen: Rauschkategorien nach ITU-R P.372, Bandbreitenumrechnung, Sonnenstand.

Geprüft gegen die enams.de-Diagramme (Station 332, 30.11.2026): Abweichung ca. ±1–2 dB.
"""
from __future__ import annotations
import datetime as dt, math
import numpy as np

# ITU-R P.372: Fam = c - d*log10(f/MHz); Abstände der Kategorien zu "rural"
KATEGORIEN_DB_UEBER_RURAL = {"rural": 0.0, "residential": 5.3, "city": 9.6}


def fa_rural_db(f_hz) -> np.ndarray:
    return 67.2 - 27.7 * np.log10(np.asarray(f_hz, float) / 1e6)


def e_rural_dbuvm(f_hz, bandbreite_hz: float) -> np.ndarray:
    """Feldstärke der Rural-Kurve in dBµV/m für die Bandbreite b: E = Fa + 20 log f + 10 log b - 95,5."""
    f_mhz = np.asarray(f_hz, float) / 1e6
    return fa_rural_db(f_hz) + 20 * np.log10(f_mhz) + 10 * np.log10(bandbreite_hz) - 95.5


def db_ueber_rural(werte_dbuvm: np.ndarray, f_hz: np.ndarray, bandbreite_hz: float) -> np.ndarray:
    """Messwerte (Bins x Zeiten) in dB über Rural umrechnen."""
    return werte_dbuvm - e_rural_dbuvm(f_hz, bandbreite_hz)[:, None]


def leistungssumme_db(werte_db: np.ndarray, achse: int = 0) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return 10 * np.log10(np.sum(10 ** (np.asarray(werte_db) / 10), axis=achse))


def pegel_bandbreite(f_hz: np.ndarray, werte_dbuvm: np.ndarray, mitte_hz: float, n_bins: int) -> np.ndarray:
    """Pegel in einer breiteren Bandbreite: Leistungssumme von n_bins benachbarten Bins um mitte_hz.
    1,52 kHz = 5, 2,75 kHz = 9, 9,15 kHz = 30 Bins à 305,17 Hz."""
    c = int(np.argmin(np.abs(f_hz - mitte_hz)))
    lo = c - n_bins // 2
    if lo < 0 or lo + n_bins > len(f_hz):
        raise ValueError("Frequenzfenster nicht vollständig in den Daten enthalten")
    return leistungssumme_db(werte_dbuvm[lo:lo + n_bins], achse=0)


# ---------- Sonnenstand (NOAA-Algorithmus, ca. 1 Minute genau) ----------

def sonnenzeiten_utc(tag: dt.date, lat: float, lon: float):
    """Sonnenauf- und -untergang in UTC; (None, None) bei Polarnacht/Mitternachtssonne."""
    n = tag.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    cos_ha = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
    if not -1 <= cos_ha <= 1:
        return None, None
    ha = math.degrees(math.acos(cos_ha))
    mitternacht = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    auf = mitternacht + dt.timedelta(minutes=720 - 4 * (lon + ha) - eqtime)
    unter = mitternacht + dt.timedelta(minutes=720 - 4 * (lon - ha) - eqtime)
    return auf, unter
```

### enams/dcf77.py

```python
"""DCF77-Antennenprüfung (77,5 kHz): Pegel in drei Bandbreiten, Träger und Rauschen."""
from __future__ import annotations
import numpy as np
from .modell import Spektren
from .referenz import pegel_bandbreite

F_DCF77_HZ = 77_500.0
BANDBREITEN_BINS = {"1.52 kHz": 5, "2.75 kHz": 9, "9.15 kHz": 30}


def kennzahlen(sp: Spektren) -> dict[str, np.ndarray]:
    """Je Messzeitpunkt: Pegel je Bandbreite, Trägerpegel (stärkster Bin 77,3–77,7 kHz), Rauschen daneben."""
    if sp.art != "RMS":
        raise ValueError("DCF77-Prüfung benötigt RMS-Spektren")
    f, v = sp.frequenzen_hz, sp.werte_dbuvm
    out = {name: pegel_bandbreite(f, v, F_DCF77_HZ, n) for name, n in BANDBREITEN_BINS.items()}
    traeger = (f > 77_300) & (f < 77_700)
    rauschen = ((f > 75_500) & (f < 77_000)) | ((f > 78_000) & (f < 79_500))
    out["traeger"] = np.nanmax(v[traeger], axis=0)
    out["rauschen"] = np.nanmedian(v[rauschen], axis=0)
    return out


def bewertung(k: dict[str, np.ndarray], cfg: dict) -> dict:
    """Anteil gültiger Messungen je Bandbreite im Bereich Erwartung ± Toleranz (Konfiguration je Standort)."""
    c = cfg["dcf77"]
    lo, hi = c["expected_dbuvm"] - c["tolerance_db"], c["expected_dbuvm"] + c["tolerance_db"]
    res = {"gueltig_von": lo, "gueltig_bis": hi, "standort": c["location"]}
    for name in BANDBREITEN_BINS:
        v = k[name][~np.isnan(k[name])]
        res[name] = {"median": float(np.median(v)), "anteil_gueltig": float(np.mean((v >= lo) & (v <= hi))),
                     "anteil_darunter": float(np.mean(v < lo)), "anteil_darueber": float(np.mean(v > hi))}
    d = k["9.15 kHz"] - k["1.52 kHz"]
    res["differenz_915_152"] = {"median": float(np.nanmedian(d)), "p95": float(np.nanpercentile(d, 95))}
    return res
```

### enams/merkmale.py

```python
"""Plausibilitätsprüfung: erzeugt nummerierte Merkmale mit Zeitbereichen (UTC).

Regeln (Architektur 7f): Lücken (einzeln/systematisch), Gerätefehler und Referenzsender aus (DCF77),
DCF77-Bandbreitenabweichung, Versatz M_Start, Kalibrier-Gegenprobe CSV/DB, Standort-Default.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np
import pandas as pd


@dataclass
class Merkmal:
    typ: str
    schwere: str                       # info | warnung | fehler
    text: str
    spans: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)
    nr: int = 0


def _bereiche(zeiten, raster: dt.timedelta, max_luecke: dt.timedelta = dt.timedelta(0)):
    """Aufeinanderfolgende Zeitpunkte zu Bereichen [start, ende) zusammenfassen."""
    out = []
    for t in sorted(zeiten):
        if out and t - out[-1][1] <= max_luecke:
            out[-1][1] = t + raster
        else:
            out.append([t, t + raster])
    return [tuple(b) for b in out]


def _hm(t): return t.strftime("%H:%M")


def luecken(tage: list[dt.date], vorhanden: set[dt.datetime], raster_min: int, cfg: dict) -> list[Merkmal]:
    r = dt.timedelta(minutes=raster_min)
    pro_tag = {}
    for tag in tage:
        start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
        fehl = [start + r * i for i in range(24 * 60 // raster_min) if start + r * i not in vorhanden]
        pro_tag[tag] = _bereiche(fehl, r)
    # systematisch: gleiches Uhrzeitfenster an mindestens N Tagen
    fenster = {}
    for tag, bs in pro_tag.items():
        for a, b in bs:
            fenster.setdefault((a.time(), b - a), []).append((a, b))
    min_tage = cfg["findings"]["systematic_min_days"]
    systematisch = {k for k, v in fenster.items() if len(v) >= min_tage}
    out = []
    for (t0, dauer), spans in fenster.items():
        if (t0, dauer) in systematisch:
            a, b = spans[0]
            out.append(Merkmal("Datenlücke", "warnung",
                               f"Systematische Lücke {_hm(a)}–{_hm(b)} UTC an {len(spans)} von {len(tage)} Tagen", spans))
        else:
            for a, b in spans:
                out.append(Merkmal("Datenlücke", "warnung", f"Keine Messungen {_hm(a)}–{_hm(b)} UTC (Ausfall)", [(a, b)]))
    return out


def dcf77_regeln(dcf: pd.DataFrame, raster_min: int, cfg: dict) -> list[Merkmal]:
    """dcf: Spalten zeit (UTC), traeger, rauschen, l152, l915 (siehe dcf77.kennzahlen)."""
    f, d = cfg["findings"], cfg["dcf77"]
    r = dt.timedelta(minutes=raster_min)
    zus = dt.timedelta(minutes=f["merge_max_gap_min"])
    med_t, med_r = dcf.traeger.median(), dcf.rauschen.median()
    fehler = dcf[(dcf.traeger < med_t - f["device_fault_drop_db"]) & (dcf.rauschen < med_r - f["device_fault_drop_db"])]
    sender_aus = dcf[(dcf.traeger < med_t - f["transmitter_off_tolerance_db"]) & ((dcf.rauschen - med_r).abs() < f["transmitter_off_tolerance_db"])]
    bandbreite = dcf[((dcf.l915 - dcf.l152) > d["bandwidth_threshold_db"]) & ~dcf.index.isin(fehler.index)]
    regeln = [
        (fehler, "Gerätefehler", "fehler", "DCF77-Träger und Rauschen gemeinsam eingebrochen → Antenne/Empfänger gestört, ungültig"),
        (sender_aus, "Referenzsender aus", "info", "DCF77-Träger fehlt bei normalem Rauschen → Sender vermutlich abgeschaltet"),
        (bandbreite, "DCF77 Bandbreitenabweichung", "warnung",
         f"DCF77 bei 9,15 kHz > {d['bandwidth_threshold_db']:.0f} dB über 1,52 kHz → Breitbandstörer oder moduliertes Signal im Fenster"),
    ]
    out = []
    for sub, typ, schwere, text in regeln:
        for tag, gruppe in sub.groupby(sub.zeit.dt.date):
            spans = _bereiche(list(gruppe.zeit), r)
            # Treffer desselben Tages mit kleinem Abstand zu einem Merkmal zusammenfassen
            gruppen = []
            for a, b in spans:
                if gruppen and a - gruppen[-1][-1][1] <= zus: gruppen[-1].append((a, b))
                else: gruppen.append([(a, b)])
            for g in gruppen:
                zeiten = ", ".join(f"{_hm(a)}–{_hm(b)}" for a, b in g)
                out.append(Merkmal(typ, schwere, f"{text} ({zeiten} UTC)", g))
    return out


def versatz_mstart(meta: list[dict]) -> list[Merkmal]:
    """Meldet, wenn der Versatz zwischen M_Start und echter Messzeit im Zeitraum springt (z. B. Zeitumstellung)."""
    if not meta:
        return []
    werte = pd.Series([m["versatz_mstart_min"] for m in meta], index=[m["messzeit_utc"] for m in meta])
    if werte.nunique() <= 1:
        return []
    spruenge = werte[werte.diff().fillna(0) != 0]
    return [Merkmal("Zeitversatz", "warnung", f"Versatz M_Start springt auf {int(v)} min", [(t, t)]) for t, v in spruenge.items()]


def kalibrier_gegenprobe(csv_werte: np.ndarray, db_werte: np.ndarray, tag: dt.date, cfg: dict) -> list[Merkmal]:
    """CSV (dBµV/m) gegen Datenbank (bereits + 106,99 dB) für dieselben Messzeitpunkte."""
    d = np.nanmax(np.abs(csv_werte - db_werte))
    if d <= cfg["findings"]["calibration_tolerance_db"]:
        return []
    start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    return [Merkmal("Kalibrierung", "fehler", f"CSV und Datenbank weichen um bis zu {d:.2f} dB ab", [(start, start + dt.timedelta(days=1))])]


def standort_default(ist_default: bool, standort: dict, von: dt.datetime, bis: dt.datetime) -> list[Merkmal]:
    if not ist_default:
        return []
    return [Merkmal("Standort unbekannt", "warnung",
                    f"Keine Standortdaten – Sonnenstand und Wetter für Ersatzstandort {standort['name']}", [(von, bis)])]


def nummerieren(merkmale: list[Merkmal]) -> list[Merkmal]:
    """Chronologisch nach erstem Auftreten nummerieren (gleiche Nummer in Liste und allen Diagrammen)."""
    merkmale.sort(key=lambda f: min(s[0] for s in f.spans))
    for i, f in enumerate(merkmale, 1):
        f.nr = i
    return merkmale
```

### enams/diagramm\_marker.py

```python
"""Platzierung der Merkmalsmarker in Zeitdiagrammen ohne Überlappung."""
from __future__ import annotations


def zusammenfassen(spans: list[tuple[float, float]], min_abstand: float) -> list[list[float]]:
    """Nahe Zeitbereiche desselben Merkmals zu einem Marker zusammenfassen (x numerisch, z. B. Stunden)."""
    out: list[list[float]] = []
    for x0, x1 in sorted(spans):
        if out and x0 - out[-1][1] < min_abstand:
            out[-1][1] = max(out[-1][1], x1)
        else:
            out.append([x0, x1])
    return out


def ebenen(positionen: list[tuple[float, object]], min_abstand: float) -> list[tuple[float, int, object]]:
    """Marker, die sich berühren würden, rücken eine Ebene nach oben. Rückgabe: (x, ebene, nutzlast)."""
    gesetzt: list[tuple[float, int, object]] = []
    for x, p in sorted(positionen, key=lambda t: t[0]):
        e = 0
        while any(abs(x - gx) < min_abstand and ge == e for gx, ge, _ in gesetzt):
            e += 1
        gesetzt.append((x, e, p))
    return gesetzt
```

### enams/bericht\_id.py

```python
"""Bericht-ID (UUID Version 7 nach RFC 9562) und Dateinamen des Berichtspakets."""
from __future__ import annotations
import datetime as dt, hashlib, os, re, time, uuid


def uuid7(zeit_ms: int | None = None) -> uuid.UUID:
    """UUID v7: 48 Bit Unix-Zeit in ms + Zufall. Lokal erzeugt, ohne zentrale Zählstelle eindeutig, zeitlich sortierbar."""
    ms = int(time.time() * 1000) if zeit_ms is None else zeit_ms
    zufall = int.from_bytes(os.urandom(10), "big")
    wert = (ms & ((1 << 48) - 1)) << 80
    wert |= 0x7 << 76                                  # Version 7
    wert |= ((zufall >> 62) & 0xFFF) << 64             # rand_a (12 Bit)
    wert |= 0b10 << 62                                 # Variante RFC 9562
    wert |= zufall & ((1 << 62) - 1)                   # rand_b (62 Bit)
    return uuid.UUID(int=wert)


ERLAUBT = re.compile(r"[^A-Za-z0-9._-]")


def dateiname(erzeugt_utc: dt.datetime, station: int, zeitraum: str, bericht_id: uuid.UUID,
              version: int, inhalt: str, endung: str) -> str:
    """YYYY-MM-DD_ENAMS-<Station>_<Zeitraum>_<ID>_v<Version>_<Inhalt>.<Endung>; Datum = Erzeugung in UTC."""
    teile = [erzeugt_utc.astimezone(dt.timezone.utc).strftime("%Y-%m-%d"), f"ENAMS-{station}",
             ERLAUBT.sub("-", zeitraum), str(bericht_id), f"v{version}", ERLAUBT.sub("-", inhalt)]
    return "_".join(teile) + "." + endung.lstrip(".")


def sha256(pfad: str) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
```

### tests/test\_regression\_332.py

Die Regressionstests halten die Prüfergebnisse dieser Phase fest (Grundsatz 2a). Die Testdaten liegen im Ordner `testdaten/` (Tages-ZIPs 23.–30.11.2026, Datenbank-Dump 30.11.2026, Kalibrierdatensatz, Gerätebuch); ohne diesen Ordner werden die Tests übersprungen. Die Regressionswerte gelten für die Tagesdateien des Geräts; liegen im Ordner Ergänzungen aus der Gerätedatenbank (`*_ergaenzung.zip`, 4a), lesen die Tests eine Spiegelung des Ordners ohne sie (`tests/conftest.py`). Daneben prüft `tests/test_einheiten.py` Formeln, Sonnenzeiten, UUID v7, Dateinamen und Marker ohne Messdaten.

```python
"""Regressionstests mit den Beispieldaten von Station 332 (Architektur 2a)."""
import datetime as dt
import numpy as np
import pandas as pd
import pytest
from conftest import TESTDATEN, KW48

pytestmark = pytest.mark.testdaten
UTC = dt.timezone.utc


def test_csv_tagesdatei():
    from enams.quellen.csv_dateien import lese_tageszip
    sp = lese_tageszip(TESTDATEN / "332_2026-11-30.zip", "Peak")
    assert sp.station == 332 and sp.art == "Peak"
    assert len(sp.frequenzen_hz) == 3166 and len(sp.zeiten_utc) == 138
    assert sp.raster_minuten() == 10
    assert sp.zeiten_utc[-1] == dt.datetime(2026, 11, 30, 22, 50, tzinfo=UTC)


def test_datenbank_vollstaendig_und_versatz(db_messungen):
    assert len(db_messungen) == 144                                         # Datenbank hat alle Messungen
    assert {m["meta"]["versatz_mstart_min"] for m in db_messungen} == {60}  # M_Start 1 h vor echter Messzeit
    assert min(m["messzeit_utc"] for m in db_messungen) == dt.datetime(2026, 11, 30, 1, 0, tzinfo=UTC)
    assert all(len(m["rms_dbuvm"]) == 101704 and len(m["peak_dbuvm"]) == 3166 for m in db_messungen)
    assert {m["meta"]["R_VERS"] for m in db_messungen} == {"2023-08-06"}
    assert {m["meta"]["P_VERS"] for m in db_messungen} == {"2025-01-08"}


@pytest.mark.parametrize("art,schluessel", [("RMS", "rms_dbuvm"), ("Peak", "peak_dbuvm")])
def test_kalibrierung_db_gleich_csv(db_messungen, cfg, art, schluessel):
    """Datenbankwert + 106,99 dB entspricht der kalibrierten CSV auf 0,01 dB."""
    from enams.quellen.csv_dateien import lese_tageszip
    from enams.merkmale import kalibrier_gegenprobe
    csv = lese_tageszip(TESTDATEN / "332_2026-11-30.zip", art)
    db = {m["messzeit_utc"]: m[schluessel] for m in db_messungen}
    gemeinsam = [j for j, t in enumerate(csv.zeiten_utc) if t in db]
    assert len(gemeinsam) == 132                      # 00:00–00:50 liegt in der Datenbank beim Vortag
    a = csv.werte_dbuvm[:, gemeinsam]
    b = np.column_stack([db[csv.zeiten_utc[j]] for j in gemeinsam])
    assert np.nanmax(np.abs(a - b)) <= 0.011
    assert kalibrier_gegenprobe(a, b, dt.date(2026, 11, 30), cfg) == []


def test_kalibrierdatensatz():
    from enams.quellen.sqldump import lese_tabelle
    from enams.quellen.datenbank import dekodiere_kalibrierung
    k = dekodiere_kalibrierung(lese_tabelle(str(TESTDATEN / "alignment.sql"), "alignmentdata")[0])
    assert k["station"] == 332 and k["kalibrierdatum_utc"] == dt.datetime(2026, 7, 6, 11, 40)
    assert k["band_trennung_hz"] == 7.5e6
    assert len(k["CAL_1"]) == 31616 and len(k["CAL_2"]) == 86124


def test_geraetebuch():
    from enams.quellen.geraetebuch import lese_geraetebuch, einsatz_fuer
    gb = lese_geraetebuch(str(TESTDATEN / "ENAMS_Geraetebuch.ods"))
    assert gb["station"] == {"id": 332, "name": "Franken 2", "seriennummer": "35"}
    e = einsatz_fuer(gb, dt.datetime(2026, 11, 30, 12, tzinfo=UTC))
    assert e["standort"] == "Bayreuth" and e["einordnung"] == "residential" and e["verantwortlicher"] == "DA1EE"
    assert e["bis"] is None and (e["lat"], e["lon"], e["land"]) == (49.9, 11.6, "DE")   # auf 0,1° gerundet


def _dcf_tabelle(fenster):
    from enams.dcf77 import kennzahlen
    zeilen = []
    for sp in fenster.values():
        k = kennzahlen(sp)
        for j, t in enumerate(sp.zeiten_utc):
            zeilen.append((t, k["traeger"][j], k["rauschen"][j], k["1.52 kHz"][j], k["9.15 kHz"][j]))
    return pd.DataFrame(zeilen, columns=["zeit", "traeger", "rauschen", "l152", "l915"])


def test_dcf77_kw48(kw48_dcf_fenster, cfg):
    from enams.dcf77 import bewertung, kennzahlen
    k = {n: np.concatenate([kennzahlen(sp)[n] for sp in kw48_dcf_fenster.values()])
         for n in ["1.52 kHz", "2.75 kHz", "9.15 kHz", "traeger", "rauschen"]}
    b = bewertung(k, cfg)
    assert b["1.52 kHz"]["median"] == pytest.approx(60.4, abs=0.1)
    assert b["1.52 kHz"]["anteil_gueltig"] == pytest.approx(0.899, abs=0.005)
    assert b["differenz_915_152"]["median"] == pytest.approx(0.12, abs=0.05)


def test_merkmale_kw48(kw48_dcf_fenster, cfg):
    from enams.merkmale import luecken, dcf77_regeln, nummerieren
    vorhanden = {t for sp in kw48_dcf_fenster.values() for t in sp.zeiten_utc}
    f = nummerieren(luecken(KW48, vorhanden, 10, cfg) + dcf77_regeln(_dcf_tabelle(kw48_dcf_fenster), 10, cfg))
    assert [x.typ for x in f] == ["Datenlücke", "Datenlücke", "DCF77 Bandbreitenabweichung", "Gerätefehler",
                                  "Datenlücke", "DCF77 Bandbreitenabweichung"]
    assert len(f[0].spans) == 7                       # systematische Lücke 23:00–00:00 an 7 Tagen
    assert f[3].spans == [(dt.datetime(2026, 11, 27, 7, 10, tzinfo=UTC), dt.datetime(2026, 11, 27, 7, 40, tzinfo=UTC))]
    assert len(f[5].spans) == 2                       # So 12:50–13:00 und 13:20–13:40 zusammengefasst
```

### enams/protokoll.py

```python
"""Eingriffsprotokoll vor Ort: was die Person am Standort an- oder ausgeschaltet hat (z. B. zur Störungssuche).

- Einträge sind jederzeit erfass- und änderbar, auch nachträglich. Jede Änderung wird mit Zeitpunkt,
  Person und altem Stand in einer Historie festgehalten, damit ein früher erzeugter Bericht nachvollziehbar bleibt.
- Zeiten werden in UTC gespeichert. Erfasst wird meist in Ortszeit; die Umrechnung übernimmt das Programm
  (Zeitzone je Eintrag, Default Europe/Berlin), auch über die Sommerzeitumstellung hinweg.
- In Diagrammen erscheinen Eingriffe mit Kleinbuchstaben (a, b, ... z, aa, ab ...), Merkmale mit Zahlen;
  Großbuchstaben sind den Störbildern vorbehalten (Architektur 7k).
- Ablage lokal (SQLite im Datenvolume), nicht im Repository: Einträge enthalten Personen und Orte.
"""
from __future__ import annotations
import csv, datetime as dt, io, json, sqlite3
from dataclasses import dataclass, asdict
from pathlib import Path
from zoneinfo import ZoneInfo

ARTEN = {"ausgeschaltet", "eingeschaltet", "umgesteckt", "verlegt", "sonstiges"}
QUELLEN = {"web", "import", "papier", "nachtrag"}
VORLAGE_SPALTEN = ["Beginn (Ortszeit)", "Ende (Ortszeit, leer = einmaliger Schaltvorgang)", "Art", "Gerät", "Ort am Standort",
                   "Person (Rufzeichen)", "Notiz"]


@dataclass
class Eingriff:
    station: int
    beginn_utc: dt.datetime
    art: str
    geraet: str
    ende_utc: dt.datetime | None = None
    ort: str = ""
    person: str = ""
    notiz: str = ""
    quelle: str = "web"
    id: int | None = None
    erfasst_utc: dt.datetime | None = None
    buchstabe: str = ""                 # wird je Bericht vergeben


def buchstabe(n: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa, 28 -> ab (wie Tabellenspalten). Kleinbuchstaben: Großbuchstaben sind den Störbildern vorbehalten."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


def nach_utc(text: str, zeitzone: str = "Europe/Berlin") -> dt.datetime:
    """Ortszeit 'TT.MM.JJJJ HH:MM' oder ISO 8601 in UTC umrechnen; Angaben mit Zone/Z bleiben unverändert."""
    text = text.strip()
    for muster in ("%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M:%S"):
        try:
            return dt.datetime.strptime(text, muster).replace(tzinfo=ZoneInfo(zeitzone)).astimezone(dt.timezone.utc)
        except ValueError:
            pass
    t = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=ZoneInfo(zeitzone))).astimezone(dt.timezone.utc)


# ---------- Ablage ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS eingriffe (
  id INTEGER PRIMARY KEY, station INTEGER NOT NULL, beginn_utc TEXT NOT NULL, ende_utc TEXT,
  art TEXT NOT NULL, geraet TEXT NOT NULL, ort TEXT, person TEXT, notiz TEXT, quelle TEXT NOT NULL,
  erfasst_utc TEXT NOT NULL, geaendert_utc TEXT, geloescht INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS eingriffe_historie (
  id INTEGER PRIMARY KEY, eingriff_id INTEGER NOT NULL, zeitpunkt_utc TEXT NOT NULL,
  person TEXT, aktion TEXT NOT NULL, vorher TEXT
);
CREATE INDEX IF NOT EXISTS eingriffe_zeit ON eingriffe (station, beginn_utc);
"""


def _iso(t: dt.datetime | None) -> str | None:
    return None if t is None else t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _zeit(s: str | None) -> dt.datetime | None:
    return None if s is None else dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _jetzt() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def oeffne(pfad: str | Path) -> sqlite3.Connection:
    Path(pfad).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(pfad)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _pruefen(e: Eingriff) -> None:
    if e.art not in ARTEN:
        raise ValueError(f"Art '{e.art}' unbekannt, erlaubt: {', '.join(sorted(ARTEN))}")
    if e.quelle not in QUELLEN:
        raise ValueError(f"Quelle '{e.quelle}' unbekannt")
    if not e.geraet.strip():
        raise ValueError("Gerät muss angegeben werden")
    if e.ende_utc and e.ende_utc < e.beginn_utc:
        raise ValueError("Ende liegt vor dem Beginn")


def erfasse(conn: sqlite3.Connection, e: Eingriff) -> int:
    """Neuen Eintrag anlegen (auch nachträglich: Beginn darf beliebig in der Vergangenheit liegen)."""
    _pruefen(e)
    jetzt = _jetzt()
    cur = conn.execute("INSERT INTO eingriffe (station, beginn_utc, ende_utc, art, geraet, ort, person, notiz, quelle, erfasst_utc) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (e.station, _iso(e.beginn_utc), _iso(e.ende_utc), e.art, e.geraet.strip(), e.ort, e.person, e.notiz, e.quelle, _iso(jetzt)))
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion) VALUES (?, ?, ?, 'angelegt')",
                 (cur.lastrowid, _iso(jetzt), e.person))
    conn.commit()
    return cur.lastrowid


def aendere(conn: sqlite3.Connection, eingriff_id: int, person: str, **felder) -> None:
    """Eintrag ändern; der alte Stand landet in der Historie. Zeiten als datetime (UTC) übergeben."""
    alt = conn.execute("SELECT * FROM eingriffe WHERE id = ?", (eingriff_id,)).fetchone()
    if alt is None:
        raise KeyError(eingriff_id)
    erlaubt = {"beginn_utc", "ende_utc", "art", "geraet", "ort", "person", "notiz"}
    if set(felder) - erlaubt:
        raise ValueError(f"Nicht änderbar: {set(felder) - erlaubt}")
    neu = {k: (_iso(v) if isinstance(v, dt.datetime) else v) for k, v in felder.items()}
    probe = _aus_zeile({**dict(alt), **neu})
    _pruefen(probe)
    jetzt = _iso(_jetzt())
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion, vorher) VALUES (?, ?, ?, 'geaendert', ?)",
                 (eingriff_id, jetzt, person, json.dumps(dict(alt), ensure_ascii=False)))
    sets = ", ".join(f"{k} = ?" for k in neu)
    conn.execute(f"UPDATE eingriffe SET {sets}, geaendert_utc = ? WHERE id = ?", (*neu.values(), jetzt, eingriff_id))
    conn.commit()


def loesche(conn: sqlite3.Connection, eingriff_id: int, person: str) -> None:
    """Nur als gelöscht markieren; der Eintrag bleibt für die Nachvollziehbarkeit erhalten."""
    alt = conn.execute("SELECT * FROM eingriffe WHERE id = ?", (eingriff_id,)).fetchone()
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion, vorher) VALUES (?, ?, ?, 'geloescht', ?)",
                 (eingriff_id, _iso(_jetzt()), person, json.dumps(dict(alt), ensure_ascii=False)))
    conn.execute("UPDATE eingriffe SET geloescht = 1, geaendert_utc = ? WHERE id = ?", (_iso(_jetzt()), eingriff_id))
    conn.commit()


def _aus_zeile(r) -> Eingriff:
    r = dict(r)
    return Eingriff(station=r["station"], beginn_utc=_zeit(r["beginn_utc"]), ende_utc=_zeit(r["ende_utc"]), art=r["art"],
                    geraet=r["geraet"], ort=r.get("ort") or "", person=r.get("person") or "", notiz=r.get("notiz") or "",
                    quelle=r["quelle"], id=r.get("id"), erfasst_utc=_zeit(r.get("erfasst_utc")))


def fuer_zeitraum(conn: sqlite3.Connection, station: int, von: dt.datetime, bis: dt.datetime) -> list[Eingriff]:
    """Eingriffe, die den Zeitraum berühren, chronologisch und mit Kleinbuchstaben a, b, c ..."""
    zeilen = conn.execute("SELECT * FROM eingriffe WHERE station = ? AND geloescht = 0 AND beginn_utc < ? "
                          "AND COALESCE(ende_utc, beginn_utc) >= ? ORDER BY beginn_utc, id", (station, _iso(bis), _iso(von))).fetchall()
    out = [_aus_zeile(z) for z in zeilen]
    for i, e in enumerate(out, 1):
        e.buchstabe = buchstabe(i)
    return out


def protokollstand(conn: sqlite3.Connection, station: int) -> str | None:
    """Zeitpunkt der letzten Erfassung oder Änderung; steht im Bericht ("Protokollstand")."""
    r = conn.execute("SELECT MAX(COALESCE(geaendert_utc, erfasst_utc)) FROM eingriffe WHERE station = ?", (station,)).fetchone()
    return r[0]


# ---------- Vorlage und Import (Papier oder Tabelle während des Einsatzes) ----------

def vorlage_csv() -> str:
    """Leere Vorlage zum Ausfüllen am Standort (Semikolon, Ortszeit, Excel/LibreOffice-tauglich)."""
    puffer = io.StringIO()
    csv.writer(puffer, delimiter=";").writerow(VORLAGE_SPALTEN)
    return puffer.getvalue()


def importiere_csv(conn: sqlite3.Connection, pfad: str | Path, station: int, zeitzone: str = "Europe/Berlin",
                   quelle: str = "import") -> list[int]:
    """Ausgefüllte Vorlage einlesen. Bereits vorhandene gleiche Einträge (Beginn + Gerät) werden übersprungen."""
    ids = []
    with open(pfad, encoding="utf-8-sig", newline="") as fh:
        for zeile in csv.DictReader(fh, delimiter=";"):
            werte = [(zeile.get(s) or "").strip() for s in VORLAGE_SPALTEN]
            if not werte[0]:
                continue
            e = Eingriff(station=station, beginn_utc=nach_utc(werte[0], zeitzone),
                         ende_utc=nach_utc(werte[1], zeitzone) if werte[1] else None, art=werte[2].lower(), geraet=werte[3],
                         ort=werte[4], person=werte[5], notiz=werte[6], quelle=quelle)
            if conn.execute("SELECT 1 FROM eingriffe WHERE station = ? AND beginn_utc = ? AND geraet = ? AND geloescht = 0",
                            (station, _iso(e.beginn_utc), e.geraet)).fetchone():
                continue
            ids.append(erfasse(conn, e))
    return ids
```

### enams/helfer/eingriffe.py

```python
"""Helfer 'eingriffe': misst die Wirkung eines protokollierten Eingriffs vor Ort auf den Rauschpegel.

Für jeden Eingriff (z. B. "Wallbox ausgeschaltet um 19:00") und jeden untersuchten Frequenzbereich:
Median des Pegels über alle Bins in den Messungen eines Fensters vor dem Schaltzeitpunkt gegen das
Fenster danach. Bei Eingriffen mit Ende wird zusätzlich das Wiedereinschalten bewertet.
Ändert sich der Pegel um mehr als die Schwelle, entsteht ein Merkmal: Hinweis darauf, dass das
geschaltete Gerät zur Störung beiträgt (oder nicht, wenn sich nichts ändert).
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from . import helfer

STANDARD = {"window_min": 30, "threshold_db": 3.0, "min_measurements": 2}


def _median(sp, von, bis):
    j = [i for i, t in enumerate(sp.zeiten_utc) if von <= t < bis]
    return (float(np.nanmedian(sp.werte_dbuvm[:, j])), len(j)) if j else (np.nan, 0)


@helfer("eingriffe", "0.1.0", "Pegel vor und nach jedem protokollierten Eingriff je Frequenzbereich", ("EINGRIFF_WIRKUNG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **k.cfg.get("eingriffe", {}), **parameter}
    w = dt.timedelta(minutes=p["window_min"])
    out = []
    for e in getattr(k, "eingriffe", []):
        zeitpunkte = [("Schalten", e.beginn_utc)] + ([("Rückschalten", e.ende_utc)] if e.ende_utc else [])
        for was, t in zeitpunkte:
            for sp in k.spektren:
                vor, n1 = _median(sp, t - w, t)
                nach, n2 = _median(sp, t, t + w)
                if min(n1, n2) < p["min_measurements"] or np.isnan(vor) or np.isnan(nach):
                    continue
                d = nach - vor
                if abs(d) >= p["threshold_db"]:
                    bereich = f"{sp.frequenzen_hz[0] / 1e6:.2f}–{sp.frequenzen_hz[-1] / 1e6:.2f} MHz".replace(".", ",")
                    out.append(mm.Merkmal("Wirkung Eingriff", "info",
                                          f"Eingriff {e.buchstabe} ({e.geraet} {e.art}, {was}): Rauschpegel {bereich} "
                                          f"{'sinkt' if d < 0 else 'steigt'} um {abs(d):.1f} dB".replace(".", ","),
                                          [(t - w, t + w)], kategorie="EINGRIFF_WIRKUNG",
                                          kennzahlen={"eingriff": e.buchstabe, "schaltvorgang": was, "differenz_db": round(d, 1),
                                                      "vorher_db": round(vor, 1), "nachher_db": round(nach, 1),
                                                      "messungen_vorher": n1, "messungen_nachher": n2,
                                                      "von_mhz": round(sp.frequenzen_hz[0] / 1e6, 3), "bis_mhz": round(sp.frequenzen_hz[-1] / 1e6, 3)}))
    return out
```
