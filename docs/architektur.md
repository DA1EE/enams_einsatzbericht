# ENAMS-Auswertung – Architekturdokument

Dieses Dokument beschreibt den aktuellen Stand der Auswertung. Was sich mit welcher Version geändert hat und woran neue Regeln gemessen wurden, steht im [CHANGELOG](../CHANGELOG.md). Offene Punkte sammelt Abschnitt 8, noch nicht umgesetzte Ideen Abschnitt 8b. Code und Konfiguration stehen in den Dateien selbst, Abschnitt 11 gibt eine Übersicht.

## 1. Ziel und Kontext

Auswertung von Messdaten des ENAMS-Systems (Electrical Noise Area Measurement System). Die Empfänger erfassen den Störpegel von ca. 66 kHz bis 31 MHz im einstellbaren Raster von 2, 5 oder 10 Minuten (Standard 10 Minuten), jeweils als RMS-Wert (305 Hz Bin-Breite) und Peak-Wert (ca. 9,7 kHz Bin-Breite). Die Daten liegen über Tage bis Wochen in einer Datenbank vor.

Schwerpunkte:

- Detaillierte Analyse der Amateurfunkbänder im Messbereich über den Zeitverlauf
- Darstellung des Tagesverlaufs (insb. Tag/Nacht-Unterschiede)
- Vergleich mit dem Referenzniveau „Rural“ (IARU, basierend auf ITU-R P.372)

## 2. Gesamtarchitektur

Schichten:

1. **Datenzugriff** – Alle Messdaten kommen aus Tages-ZIPs. Sie stammen vom Gerät oder aus dem Abgleich mit der Gerätedatenbank, der fehlende Tage im selben Format ergänzt (siehe 4a). Die Auswertung kennt deshalb nur eine Quelle.
2. **Analysekern** – Analyse-Helfer (7i), Störbilder (7k) und Kennzahlen; alle Zahlen eines Berichts werden deterministisch hier berechnet.
3. **Referenzmodul** – Rural-Referenzkurve nach ITU-R P.372 / IARU; zusätzlich Residential (+5,3 dB) und City (+9,6 dB) als Hilfslinien, wie in den Referenzdiagrammen (siehe 9); Sonnenstand-Modul für Sonnenauf- und -untergang (NOAA-Algorithmus, ca. 1 Minute genau, ohne externe Abhängigkeit), genutzt für Diagramm-Referenzlinien und die Tag/Nacht-Auswertung (z. B. Solaranlage, 7d).
4. **Darstellung**
   - Einsatzbericht mit Anhang als PDF oder HTML (7d, 7g), Aufruf über die Kommandozeile oder die Weboberfläche zum Starten (7m)
   - Prüfansicht der Helfer-Ergebnisse in voller Auflösung (7n)
5. **Textgenerierung** – Sprachmodell formuliert Analysetexte ausschließlich auf Basis der vom Analysekern berechneten Kennzahlen (keine Rohdaten, keine eigenen Zahlen).

**Abbildung 1 – Komponenten und Datenfluss.** Alle Messdaten laufen über die Tages-ZIPs in Analysekern und Helfer. Der Bericht fasst deren Ergebnisse zusammen, das Sprachmodell erhält nur Kennzahlen und Merkmale.

```plantuml
@startuml komponenten
title Abbildung 1 – Komponenten und Datenfluss der ENAMS-Auswertung
skinparam componentStyle rectangle
left to right direction

package "Datenquellen" {
  database "Gerätedatenbank\nENAMSpublic (MariaDB)" as gdb
  file "Tages-ZIP\nRSFS/PSFS-CSV" as csv
  file "Gerätebuch, Eingriffe\n(JSON-Export der App)" as gb
}

package "Paket enams (Python)" {
  component "Datenzugriff\nTages-ZIPs, Abgleich" as repo
  component "Analysekern\nKennzahlen, Merkmale" as kern
  component "Referenzmodul\nITU-R P.372, Sonnenstand" as ref
  component "Analyse-Helfer\nversioniert, Kommandozeile" as helfer
  component "Wissenskatalog\nKategorien, Historie" as wissen
  component "Textgenerierung" as ki
}

package "Darstellung" {
  component "Weboberfläche zum Starten\n(http.server)" as web
  component "Einsatzbericht\nHTML -> PDF (WeasyPrint)" as rep
  component "Prüfansicht\n(HTML)" as pruef
}

cloud "Externe Dienste" {
  component "Bright Sky (DE)" as bs
  component "Open-Meteo (Ausland)" as om
  component "GFZ (Kp-Index)" as kp
  component "IEM (Gewitter)" as iem
  component "Sprachmodell-API" as llm
}

gdb --> repo
csv --> repo
gb --> repo
repo --> kern
ref --> kern
repo --> helfer
helfer --> kern : Merkmale mit\nHelfer und Version
wissen --> kern
wissen --> ki
web --> rep : startet die\nKommandozeile
kern --> rep
rep --> pruef : Protokoll
pruef --> wissen : Urteile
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
| Frequenzachse | aus F\_Lower, F\_Upper und Bin\_Count je Datensatz (4a) bzw. aus der Frequenzspalte der CSV |
| Kalibrierdatum | CAL\_DATE aus alignmentdata je DEV\_ID; Standardwert 2019-10-01 erkennt das Programm als „unbekannt“ |
| Umrechnung Datenbankwert → dBµV/m | Konstante 90 + 10·log10(50 Ω) = 106,99 dB als physikalische Formel; Gegenprobe gegen CSV automatisch, sobald beide Quellen für denselben Tag vorliegen, Abweichung > 0,1 dB als Merkmal |
| Tatsächliche Messzeit, Zeitversatz von M\_Start | je Datensatz aus M\_Times (Unix-Zeit); Versatz wird berechnet, nicht angenommen |
| Software-Versionen | aus R\_VERS und P\_VERS je Datensatz; der Bericht nennt zusammenhängende Abschnitte gleicher Versionen |
| Umweltdaten | aus aligneddata je Messung |
| Station, Einsatz, Einordnung, Umfeld des Standorts | Import des Gerätebuchs |
| Vollständigkeit, Lücken, DCF77-Kennzahlen, Merkmale | Analysekern bei jeder Auswertung neu |

- Fest im Programm stehen nur physikalische Formeln (z. B. Rural-Kurve, dBm-Umrechnung); einstellbare Größen (Schwellwerte, Erwartungswerte, Standorte, Bandgrenzen) stehen in der Konfiguration.
- Die Beispieldaten (KW 48 und 30.11.2026, Station 332) liegen als Testdatensatz vor, nur lokal. Die hier dokumentierten Ergebnisse prüfen automatische Regressionstests (z. B. Offset 106,99 dB ± 0,01 dB, 144 Messungen am 30.11., Versatz M\_Start 1 Stunde) und der Ergebnisvergleich (7i).

## 3. Technologie-Stack

- Sprache: Python, im Container 3.14; Abhängigkeiten in [requirements.txt](../requirements.txt)
- Datenverarbeitung: pandas, NumPy, SciPy (Filter und Rangkorrelation in den Analyse-Helfern)
- Diagramme: matplotlib, als Bild oder Vektorgrafik in Bericht und Prüfansicht (7g, 7n)
- Bericht: Jinja2-Vorlage (HTML), PDF mit WeasyPrint (7g)
- Weboberfläche zum Starten: `http.server` aus der Standardbibliothek (7m)
- Ablage: Tages-ZIPs für Messdaten, SQLite für Eingriffe und Urteile, gzip-komprimiertes JSON für den Zwischenspeicher der Kammsuche (7i)
- Deployment: Docker Compose, ein Image für Kommandozeile und Weboberfläche (3a)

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
- Schlüsselnamen: englisch (z. B. `language_model.default`, `raster.threshold_db`); die Abschnitte der Analyse-Helfer heißen wie der Helfer (`tagesgang`, `raster` usw.). Schlüssel einer lokalen Datei, die `config.default.json` nicht kennt (veraltet oder vertippt), haben keine Wirkung; das Programm nennt sie beim Laden (`unbekannte_schluessel` in `enams/konfig.py`). Frei wählbar sind die Namen der Bänder und Modelle. Bis Programmversion 0.54.0 galten die früheren deutschen Namen weiter.

**Abbildung 2 – Deployment.** Kommandozeile und Weboberfläche laufen aus demselben Image und nutzen dieselben eingehängten Ordner. Die Gerätedatenbank wird nur lesend angesprochen, die lokale Konfiguration liegt außerhalb des Images.

[docker-compose.yml](../docker-compose.yml) beschreibt zwei Dienste aus demselben Image ([Dockerfile](../Dockerfile)): `enams` für Helfer, Abgleich und Berichte über die Kommandozeile und `web` mit der Weboberfläche (7m). Getestet sind sie auf einem Linux-Rechner im Netz des Empfängers; vorgesehen ist zusätzlich eine Synology NAS (Container Manager, x86\_64 oder ARMv8). Eingehängt werden

- der Ordner der Tages-ZIPs, beschreibbar, weil der Abgleich (4a) fehlende Tage dort ablegt,
- der Ordner mit den Exporten der App (Gerätebuch, Eingriffe), nur lesend,
- `daten/` und `berichte/`,
- ein Konfigurationsordner mit `config.local.json` (`ENAMS_CONFIG_LOCAL=/konfig/config.local.json`).

Das Image enthält nur Code, Default-Konfiguration, Katalog und Vorlagen (Positivliste in `.dockerignore`). Die Gerätedatenbank im lokalen Netz erreicht der Container über das Standardnetz von Docker.

```plantuml
@startuml deployment
title Abbildung 2 – Deployment mit Docker Compose
node "Docker-Host" {
  node "Container web" {
    component "Weboberfläche\n(startet Berichte)" as w
  }
  node "Container enams" {
    component "Kommandozeile\nBericht, Helfer, Abgleich" as r
  }
  folder "Ordner konfig" {
    file "config.local.json\nZugangsdaten, Rechte 0600" as loc
  }
  folder "Tages-ZIPs" as zips
  folder "Exporte der App\n(nur lesend)" as app
  folder "Ordner daten und berichte" {
    file "SQLite, Zwischenspeicher\nBerichte (PDF, HTML, Protokoll)" as cache
  }
  file "config.default.json\nim Image, ohne Zugangsdaten" as def
}
node "ENAMS-Gerät (lokales Netz)" {
  database "MariaDB ENAMSpublic\nPort 3306, nur lesend" as db
}
cloud "Internet" {
  component "Bright Sky / Open-Meteo" as wetter
  component "GFZ Potsdam (Kp-Index)" as kp
  component "Iowa Environmental Mesonet\n(Flughafen-Meldungen, Gewitter)" as iem
  component "Sprachmodell-API" as llm
}
w --> db
r --> db
w --> wetter
r --> wetter
w --> kp
r --> kp
w --> iem
r --> iem
w --> llm
r --> llm
w --> loc
r --> loc
w --> def
r --> def
w --> zips
r --> zips
w --> app
r --> app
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
- Einmalige, bewusste Rücksetzungen stehen fest im Skript (`RUECKSETZUNGEN`, genau ein Schritt alt → neu, siehe [CHANGELOG](../CHANGELOG.md)); sie gelten auch bei der Prüfung von Bereichen.
- Ändern sich Dateien der Berichtsvorlage (`enams/bericht/vorlage/`), des Störbild-Verfahrens (`enams/stoerbilder.py`, 7k) oder eines Helfers (seine Datei in `enams/helfer/`), muss dessen Version steigen. Ab Programmversion 0.54.0 gilt das auch für die Grundlagen (gemeinsame Module und Werte der Konfiguration, siehe 7i) und für `wissen/frequenzliste.yaml`. Bewusst ohne neue Version, z. B. bei reinen Kommentaränderungen: `ENAMS_VERSION_UNVERAENDERT=1 git commit …`. Die Programmversion steigt bei Releases und ist davon ausgenommen.
- Der pre-push-Hook prüft Versionen nicht, weil ältere Commits vor Einführung der Regel entstanden sind. Einzelne Bereiche lassen sich manuell prüfen, z. B. `python3 -I tools/versions_pruefung.py --range HEAD~3..HEAD`.
- Zu jeder neuen Version gehört ein Eintrag im [CHANGELOG](../CHANGELOG.md). Das prüft kein Hook, sondern `tests/test_versions_pruefung.py`.

Quelltexte: [pre-commit](../.githooks/pre-commit), [pre-push](../.githooks/pre-push), [geheimnis_pruefung.py](../tools/geheimnis_pruefung.py), [versions_pruefung.py](../tools/versions_pruefung.py).

## 4. Datenmodell

- **Station** – ENAMS-ID (z. B. 332), Gerätename (z. B. „Franken 2“), Seriennummer. Architektur für mehrere Stationen ausgelegt, Start mit einer Station.
- **Einsatz (Deployment)** – Station, Zeitraum von/bis (bis ausschließlich, leer = laufend), Standort, Land (ISO-Code), Koordinaten, Umfeld des Standorts: Einordnung (rural/residential/city), Solaranlage, Wallbox, Wärmepumpe, Batteriespeicher, Powerline-Adapter (je ja/nein/unbekannt; gelten für den ganzen Einsatz, bei einer Änderung beginnt in der App ein neuer Einsatz). Eine Station hat mehrere Einsätze. Quelle: Gerätebuch (siehe 4d).
- **Messung** – gehört zu einem Einsatz; Zeitstempel, Frequenz, Pegel RMS, Pegel Peak.
- **Zwischenergebnisse** – je Tag beim Einlesen berechnet: verdichtete Übersicht über den Messbereich, Rauschen neben den Bändern und Linienkandidaten (7i); die Treffer der Kammsuche liegen im Zwischenspeicher.
- **Merkmal** – Ergebnis der Plausibilitätsprüfung: Nummer, Typ (z. B. Datenlücke, Gerätefehler, Referenzsender aus), Schweregrad (info/warnung/fehler), Beschreibung, Kennzahlen, ein oder mehrere Zeitbereiche (UTC), optional Frequenzbereich, Kategorie (Schlüssel aus dem Wissenskatalog, 7h); gehört zu Einsatz und Berichtszeitraum.
  - **Kategorie** – Eintrag im Wissenskatalog (7h): Schlagwort, KI-taugliche Beschreibung, Verfahren der Erkennung.
  - **Vorkommen** – ein gespeichertes Auftreten einer Kategorie mit Station, Zeitbereich, Bericht und Bewertung; Grundlage der Historie.
- **Eingriff** – Angabe der Person vor Ort, was sie wann geschaltet hat (7j): Beginn, Ende, Art, Gerät, Ort, Person, Notiz, Quelle; je Bericht mit einem Kleinbuchstaben je Gerät (a, bei mehreren Eingriffen a₁, a₂ …); Änderungen mit Historie.
- **Bericht** – Bericht-ID (UUID v7, siehe 7d), Version, Datum, Einsatz, Berichtszeitraum, Textblöcke mit Herkunft (formular/messung/ki), Anhang-Dokument, Protokoll und auf Wunsch Rohdaten-ZIP mit Prüfsummen, Änderungshistorie.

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
  kennung : a, b1, b2, ... je Bericht
}
class Bericht {
  id : UUID v7
  version : int
  zeitraum : von, bis
  dateien : PDF/HTML, Protokoll, SHA-256
  aenderungshistorie
}
class Textblock {
  herkunft : formular / messung / ki / system
  inhalt : str
}

Station "1" -- "0..*" Einsatz
Station "1" -- "0..*" Kalibrierung
Einsatz "1" -- "0..*" Messung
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

Grundlage jeder Auswertung sind die Tages-ZIPs. Sie kommen auf zwei Wegen, Analysekern, Helfer und Bericht merken keinen Unterschied. Der Zugriff auf die zentrale ENAMS-Datenbank ist nicht umgesetzt (8b).

- **Abgleich mit der Gerätedatenbank:** Zugriff auf die MariaDB im ENAMS-2.0-Empfänger im selben Netzwerk (Port 3306; Datenbank „ENAMSpublic“, Tabelle „aligneddata“; „exportdata“ aus der Anleitung ist eine Tabelle in dieser Datenbank, nicht die Datenbank selbst – Datenbank- und Tabellenname konfigurierbar, Schema siehe 4e). Es ist genau ein Gerät auswertbar. Da der Empfänger per DHCP wechselnde Adressen bekommt, ist die Geräteadresse einstellbar (`database.access.host` oder `ENAMS_DB_HOST`).
- **Tagesdateien des Geräts:** die Tages-ZIP-Archive (RSFS/PSFS-CSV) aus /home/admin/data, auch für Geräte ohne Netzwerkzugriff.
- Zugangsdaten nie im Code und nie in der veröffentlichten Konfiguration, sondern in config.local.json oder Umgebungsvariablen (siehe 3a); Datenbankzugriff ausschließlich lesend. Der Gerätebenutzer „enams“ hat SELECT und DELETE auf alle Datenbanken sowie DELETE, DROP und CREATE VIEW auf ENAMSpublic.aligneddata – zu viel für eine Auswertesoftware. Einen eigenen Lesebenutzer gibt es auf dem Gerät nicht. Die Anwendung nutzt daher den Benutzer „enams“, öffnet jede Sitzung schreibgeschützt (SET SESSION TRANSACTION READ ONLY) und setzt ausschließlich SELECT-Abfragen ab.
- **Umsetzung des Abgleichs:** Er (`python -m enams.abruf`, im Bericht `--from-database`, Modul `enams/quellen/tagesdateien.py`) holt fehlende Tage aus aligneddata und schreibt sie als Tages-ZIP im Format des Geräts (RSFS/PSFS-CSV) in den Ordner der Tagesdateien. Bericht, Helfer und Rohdaten-ZIP arbeiten unverändert damit, und die Dateien sind zugleich der lokale Cache. Gegenüber der CSV des Geräts enthalten sie den ganzen Tag einschließlich der letzten Stunde. Kennung im ZIP-Kommentar: Programmversion, Quelle, Abrufzeit, Zahl der Messungen. Tagesdateien des Geräts (ohne Kennung) werden nie überschrieben; eine selbst erzeugte Datei, die vor Tagesende + `database.trailing_min` (60 min) geholt wurde, ersetzt der nächste Abgleich. Bleibt eine Antwort der Datenbank länger als `database.timeout_s` (120 s) aus, endet der Abgleich mit einer Fehlermeldung; fertig geholte Tage bleiben gespeichert, der nächste Abgleich holt den Rest. Die Station kommt aus der Datenbank (DEV\_ID), das Schema wird vor jedem Abgleich geprüft. Geprüft mit dem Dump vom 30.11.2026: gleiche Frequenzachse wie die CSV des Geräts, Werte auf 0,0003 dB gleich; etwa 51 MB und 20 s je Tag.
- **Ergänzung der Gerätedateien (Programmversion 0.9.0):** Der CSV-Export des Geräts endet um 22:50 UTC; die letzte Stunde fehlt in jeder Tagesdatei des Geräts und auch in der des Folgetags (geprüft an 23.–30.11.2026: 138 statt 144 Zeitspalten), in der Datenbank ist sie vorhanden. Ursache vermutlich der Versatz von M\_Start (4e). Der Abgleich ergänzt deshalb Tage mit Gerätedatei: Er bestimmt die fehlenden Messzeiten des Tagesrasters, holt nur den Zeitraum von der ersten bis zur letzten fehlenden Messzeit aus aligneddata (meist 23:00–24:00) und schreibt die dort vorhandenen Messungen in `<Station>_<Datum>_ergaenzung.zip` neben die Gerätedatei (gleiches Format, Kennung im ZIP-Kommentar mit `ergaenzt` = Name der Gerätedatei). Die Gerätedatei bleibt unverändert. Für die Ergänzung gelten die Regeln einer selbst erzeugten Datei (vollständig nach Tagesende + Nachlauf, `--refresh`). `lese_tageszip` und `zeiten_aus_tageszip` führen beide Dateien zusammen; bei gleicher Messzeit gilt die Gerätedatei, eine andere Frequenzachse ist ein Fehler. Der Bericht führt die Ergänzung als eigene Eingabedatei mit SHA-256 (Protokoll: `eingaben[].ergaenzung`), legt sie ins Rohdaten-ZIP und nennt in Abschnitt 7 die Zahl der ergänzten Messungen. Ohne Datenbank bleibt die Lücke und erscheint als Merkmal (SYSTEMATISCHE\_LUECKE).
- **Gerätedaten im Bericht (Programmversion 0.8.0):** Die Tages-ZIPs enthalten nur Spektren. Mit `--from-database` liest der Bericht je Einsatz zusätzlich das Kalibrierdatum (nur CAL\_DATE aus alignmentdata), die Gerätesoftware (R\_VERS, P\_VERS, zusammenhängende Abschnitte gleicher Versionen) und die Umweltdaten (Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp als Minimum, Median und Maximum) aus aligneddata, ohne Spektren und ohne LOC\_GEO (`enams/geraetedaten.py`, `datenbank.lese_geraetedaten`, `abruf.geraetedaten`). Abschnitt 5 zeigt Kalibrierstatus und Gerätesoftware, Abschnitt 6 die Umweltdaten mit dem Hinweis „nicht kalibriert“, das Protokoll den Abschnitt `geraetedaten`. Ohne `--from-database` oder ohne Verbindung nennt der Bericht an diesen Stellen den Grund („nicht abgerufen – …“); die Fehlermeldung der Verbindung steht nur in der Ausgabe, nicht im Bericht.
- **Gegenprobe mit der Datenbank (ab Programmversion 0.30.0):** Mit `--from-database` erhalten die Helfer zeitversatz und kalibrierung ihre Daten aus der Gerätedatenbank (`abruf.gegenprobe`): M\_Start und M\_Times je Messung und je Tag `findings.calibration_samples_per_day` (Default 4) über den Tag verteilte RMS-Spektren, umgerechnet in dBµV/m, zum Vergleich mit der Tagesdatei. Verglichen werden nur Tagesdateien, die das Gerät selbst geschrieben hat; vom Programm erzeugte stammen aus derselben Datenbank und stimmten immer überein. Ohne Datenbank oder bei fehlender Verbindung gelten diese Prüfungen als nicht prüfbar und stehen nicht unter „Geprüft, kein Befund“.
- **Nicht prüfbar (ab Programmversion 0.30.0, seit 0.51.0 meldet es jeder Helfer selbst):** Reichen die Daten in keinem Band für eine Prüfung, gilt sie als nicht prüfbar, mit Grund, z. B. „zu kurzer Zeitraum: Tage 2, nötig 5“. Kein Merkmal heißt sonst „geprüft, kein Befund“. Bricht ein Helfer ab, löst er die Ausnahme `NichtPruefbar(grund)` aus (`enams/helfer/__init__.py`); der Grund gilt für alle seine Kategorien. Kann er nur einen Teil davon prüfen, trägt er die übrigen selbst in `Kontext.nicht_geprueft` ein. Reicht ein einziges Band, gilt die Prüfung als erledigt. Mindestens nötig sind mit den Vorgaben der Konfiguration:
  - tagesgang: 3 Tage mit genug Messwerten; für Sonne und Dämmerung zusätzlich je 6 Messungen am Tag und in der Nacht
  - streuung: 3 Tage oder 3 Nächte mit genug Messwerten zu denselben Uhrzeiten
  - sprung: 48 h Messwerte
  - systematische Lücken: 5 Tage
  - aenderung: 6 Messungen ohne Lücke hintereinander
  - breitband: 12 Messungen über 1,5 MHz, für die Neigung ein Tag mit mindestens der Hälfte der Messungen; kanten: ein solcher Tag
  - raster: zwei Stunden mit je vier Messungen; linien: 3 Messungen; dauertraeger, dcf77, kalibrierung und zeitversatz: ihre Daten überhaupt
  - eingriffe: ein Eingriff mit Gegenvorgang am selben Tag, Messungen davor, dazwischen und danach sowie 3 Vergleichstage (7j)

  Bis 0.50.0 prüfte ein eigenes Modul die Mindestdauer für fünf Helfer und systematische Lücken ein zweites Mal. breitband, kanten, dcf77 und andere lieferten bei zu wenigen Daten nur eine leere Liste und galten damit als „ohne Befund“.
- **Verworfenes (ab Programmversion 0.51.0):** Was aenderung und sprung nur deshalb verwerfen, weil sich das Rauschen neben dem Band nicht mitändert, steht mit Zeit, Band, Höhe und Grund im Protokoll des Berichts (`verworfen`: je Kategorie `anzahl` und `aenderungen`). Im Bericht und in der Eingabe des Sprachmodells erscheint es nicht.
- **Frequenzachse der Datenbank:** gleichmäßig von F\_Lower bis F\_Upper mit Bin\_Count Werten, wie in der CSV. BIN\_Width (305,176 Hz) und Peak\_Bin\_Width (9.765,62 Hz) sind nicht der Abstand der Bins (305,1727 bzw. 9.801,5 Hz); mit ihnen läge die Achse am oberen Ende um 1 RMS-Bin bzw. rund 113 kHz daneben (bis Programmversion 0.4.0 so im Adapter).

**Abbildung des Gerätedatensatzes auf das Datenmodell (laut Bedienungsanleitung):**

- DEV\_ID → Station; LOC\_ID und LOC\_GEO → Einsatz/Standort.
- M\_Start → Zeitstempel der Messung.
- PowerSpectrum\_RMS → kalibriertes Spektrum in dBm an 50 Ω je Bin (Feldstärke = Wert + 106,99 dB in dBµV/m, siehe 4e), 305 Hz Bin-Breite, ca. 101.703 Bins; Frequenzachse aus F\_Lower, F\_Upper und Bin\_Count.
- PowerSpectrum\_Peak → dto. mit ca. 9,7 kHz Bin-Breite, ca. 3.161 Bins; Frequenzachse aus den Peak\_\*-Feldern.
- F\_Switch, B\_Switch, Segment\_Duplicates → Übergang Low-/High-Band bei ca. 7,5 MHz; doppelt gemessene Segmente beim Einlesen bereinigen.
- Umweltdaten (Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp) → Umgebungsbedingungen im Bericht.
- Spektren liegen als Binärfelder vor; `enams/quellen/datenbank.py` liest sie nach der mitgelieferten .py/.h-Datenstruktur.

**Folgen für die Analyse:**

- Das Messraster wird nicht fest angenommen, sondern aus den Daten abgeleitet (2, 5 oder 10 Minuten).
- Umrechnung Datenbankwert in Feldstärke: + 106,99 dB ergibt dBµV/m je Bin (Kalibrierung bereits auf dem Gerät angewendet), und auf eine Empfängerbandbreite B über +10·log10(B).

## 4b. CSV-Tagesdateien (geprüft mit Beispieldaten)

Geprüft mit 332\_2026-11-30.zip.

| Datei | Inhalt | Bin-Breite | Frequenzen | Bereich | Größe/Tag |
| --- | --- | --- | --- | --- | --- |
| RSFS332\_2026-11-30\_300.csv | RMS | 305,17 Hz | 101.704 | 66,2 kHz – 31,10 MHz | ca. 147 MB |
| PSFS332\_2026-11-30.csv | Peak | 9.801,5 Hz | 3.166 | 73,9 kHz – 31,10 MHz | ca. 4 MB |

- Format: Semikolon-getrennt, Dezimalkomma; Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC (HH:MM), Wert = Feldstärke in dBµV/m (kalibriert, bezogen auf die Bin-Breite).
- Frequenzraster gleichmäßig und lückenlos; der Low/High-Übergang ist bereits bereinigt.
- Der Beispieltag enthält nur 00:00–22:50 (138 Messungen), die letzte Stunde fehlt. Der Abgleich ergänzt sie aus der Gerätedatenbank (4a), sonst meldet der Bericht die Lücke.

**Rural-Referenz geprüft:** Mit den Formeln aus ITU-R P.372 stimmen die berechneten Werte auf ca. ±1–2 dB mit den enams.de-Diagrammen überein (z. B. 21,2 MHz ca. 5 dB, 80 m nachts ca. 11 dB über Rural).

```latex
F_{a,rural} = 67{,}2 - 27{,}7 \cdot \log_{10}(f/\mathrm{MHz})\\
E_{rural} = F_{a,rural} + 20 \cdot \log_{10}(f/\mathrm{MHz}) + 10 \cdot \log_{10}(b/\mathrm{Hz}) - 95{,}5\ \mathrm{dB\mu V/m}
```

## 4c. Erkenntnisse aus der Testwoche (KW 48/2026, Station 332)

Der Wochenvergleich 80 m ließ sich mit den CSV-Dateien vom 23.–29.11.2026 umsetzen. Daraus folgten Anforderungen an Import und Analyse.

| Befund | Folge für die Architektur |
| --- | --- |
| Jeden Tag fehlt 23:00–23:50 UTC; die Tagesdatei entsteht um 23:51 Ortszeit (22:51 UTC) | Geklärt: Die Datenbank hat alle 144 Messungen (30.11.2026), nur der CSV-Export ist abgeschnitten → Datenbank ist die bevorzugte Quelle; Import prüft Vollständigkeit |
| Ausfälle Mi 25.11. 07:50–14:50 und Fr 27.11. 07:40–12:30 UTC | Lücken als „keine Daten“ darstellen (Wochenvergleich bestätigt) |
| Fr 27.11. 07:00–07:30: Pegel über das ganze Spektrum ca. 17 dB zu niedrig, kurz vor dem Ausfall | Plausibilitätsprüfung (sprunghafter Breitbandabfall, Antennenspannung) markiert solche Messungen als ungültig |
| Dauerlinie bei 3,573 MHz (FT8) und dichte Signale 3,50–3,58 MHz am Wochenende 28./29.11. (CQ WW DX CW Contest) | Nutzsignale sind keine Störer: Der Pegel eines Bands ist der Median über die Bins, und Störer müssen auch das Rauschen neben dem Band anheben (7i). Masken und Contest-Kalender: 8b |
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
- Software für Bericht Abschnitt 5: R\_VERS, P\_VERS. Weitere Einstellungen stehen in DAT\_TYP, FFT\_Window, Noise\_Bandwidth, Eval\_Type, Sample\_Rate, STFFT\_Length, Overlap, Samples\_Per\_FFT und den Peak\_\*-Parametern; der Bericht nennt sie nicht.
- Umweltdaten für Bericht Abschnitt 6 (nicht kalibriert): Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp; Gerätezustand: Free\_MB\_SHM, Free\_Memory.
- Integrität: Das Feld CRC ist immer 0 (siehe unten) und taugt nicht zur Prüfung.
- Nicht in der Datenbank: Gerätetyp und Seriennummer → Gerätebuch bzw. Formular.

**Hinweise für den Zugriff:**

- **Zeitstempel:** M\_Start liegt in UTC-Sicht 1 Stunde vor der tatsächlichen Messzeit (geprüft 30.11.2026: M\_Start 00:00 ↔ Unix-Zeit in M\_Times 01:00:04 UTC ↔ INSERTION 01:01 UTC ↔ CSV-Spalte 01:00). Ursache vermutlich: UTC-Zeit wird in einer Sitzung mit deutscher Ortszeit geschrieben. Die tatsächliche Messzeit wird daher aus M\_Times (Unix-Zeit, eindeutig UTC) abgeleitet; M\_Start dient nur als Schlüssel. Plausibilitätsregel: Versatz zwischen M\_Start und M\_Times je Datensatz prüfen, Sprünge (z. B. Sommerzeitumstellung) als Merkmal melden.
- Eindeutiger Schlüssel je Messung: (DEV\_ID, M\_Start).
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

Die Bandgrenzen (`bands_khz`) und FT8-Bereiche (`ft8_khz`) stehen in [config.default.json](../config.default.json). FT8: 160 m 1,840, 80 m 3,573, 60 m 5,357, 40 m 7,074, 30 m 10,136, 20 m 14,074, 17 m 18,100, 15 m 21,074, 12 m 24,915, 10 m 28,074 MHz, jeweils bis +3 kHz. Im Messbereich liegen 2200 m, 630 m, 160 m, 80 m, 60 m, 40 m, 30 m, 20 m, 17 m, 15 m, 12 m und 10 m; der Bericht zeigt ohne andere Angabe 160 bis 10 m.

## 6. Band-Diagramm (Frequenz-Liniendiagramm)

Ein Diagramm je Band mit einer Linie je Messzeitpunkt ist nicht umgesetzt (Entwurf in 8b). Der Bericht zeigt die Bänder als Wochenvergleich (7b) und als Wochen-Spektren (7c).

## 7. Auswertung und Darstellung

Abweichungen vom üblichen Rauschpegel finden die Analyse-Helfer (7i), Störbilder fassen sie zusammen (7k). Diagramme (7a bis 7c, 7e) und Einsatzbericht (7d, 7g) stellen sie dar. Umschaltbare Methoden zur Vorauswahl einzelner Linien waren für das Band-Diagramm gedacht und sind nicht umgesetzt (8b).

## 7a. Wasserfall-Heatmap

Hauptheatmap als Wasserfall: X-Achse Zeit, Y-Achse Frequenz, Farbe = Pegel; ein Diagramm je Tag. Darstellung angelehnt an die bestehenden Diagramme auf enams.de.

- Standard: gesamter Messbereich 66 kHz bis 31 MHz.
- Farbe: Rauschzahl Fa in dB über Rural mit fester Farbskala (−5 bis 40 dB), damit Tage und Einsätze vergleichbar bleiben.
- Bandgrenzen aus derselben Konfigurationsdatei wie die Banddiagramme.
- Zeitachse: bei Tagesdarstellung jede volle Stunde beschriftet, Hilfsstriche im Messraster, Stunden mit unruhigem Erdmagnetfeld hinterlegt (wie 7b).
- Farbpalette: wie enams.de (Turbo, blau = niedrig, rot = hoch), Skala fest −5 bis 40 dB über Rural; gilt auch für den Wochenvergleich (7b). Fehlende Daten hellgrau schraffiert.
- **Umsetzung im Bericht (Anhang C):** ein Wasserfall je Tag über 66 kHz bis 31 MHz; rechts die Bänder des Berichts, gestrichelt Sonnenauf- und -untergang. Das Berichtsmodul liest jede Tagesdatei einmal vollständig (0,8 s je Tag, schneller als die Auswahl einzelner Zeilen beim Lesen) und verdichtet für die Übersicht je 30 kHz (`report.overview_block_khz`) auf den Median der Bins. Das zeigt den Rauschboden wie die Diagramme auf enams.de; einzelne schmale Träger fallen dabei heraus, sie stehen in den Banddiagrammen. Speicherbedarf rund 0,4 MB je Tag statt 112 MB.
- **Bänder je Tag (Anhang C, Template-Version 0.12.0):** unter jedem Tages-Wasserfall ein zweites Diagramm desselben Tages mit den Bändern des Berichts in voller Auflösung, anders als im Wochenvergleich (7b) ohne die Störbilder rechts, damit der Tagesverlauf die volle Breite behält. Gemeinsame Zeitachse 0–24 UTC, je Band ein Teildiagramm mit eigener Frequenzachse, übereinander mit dem höchsten Band oben (wie die Frequenzachse des Tages-Wasserfalls), gleiche Farbskala −5 bis 40 dB über Rural; gestrichelt Sonnenauf- und -untergang, Kleinbuchstaben = Eingriffe (6.2). So lassen sich Schaltzeitpunkte über alle Bänder hinweg vergleichen, etwa ein Störer, der gleichzeitig auf 160 m, 80 m und 40 m einsetzt (`diagramme.tages_baender`).

## 7b. Wochenvergleich pro Band

Pro Amateurfunkband und Kalenderwoche ein Diagramm mit maximal 7 Subplots, um wiederkehrende Störer nach Wochentag zu erkennen.

- Jeder Subplot = ein Tages-Wasserfall: X-Achse Uhrzeit 0–24 Uhr, Y-Achse Frequenz innerhalb des Bandes, Farbe = Pegel.
- Feste Reihenfolge Montag bis Sonntag untereinander, beschriftet mit Wochentag und Datum.
- Gemeinsame Achsen und gemeinsame Farbskala über alle Subplots.
- Tage ohne Daten im Einsatz bleiben als leeres Feld erhalten („keine Daten“), damit Wochen und Einsätze deckungsgleich vergleichbar sind.
- Berichtszeitraum über mehrere Wochen = ein Diagramm je Woche und Band.
- Zeitachse: jede volle Stunde beschriftet (00–24 UTC), Hilfsstriche im Messraster (z. B. 10 Minuten); Beschriftung unter jedem Subplot, nicht nur unter dem letzten.
- Erdmagnetfeld (ab Template-Version 0.40.0): Uhrzeiten mit unruhigem Erdmagnetfeld sind in allen Wasserfällen hinterlegt, orange bei Kp 4 und rot ab Kp 5, in den Farben des Kp-Diagramms (7d). Ein Kp-Wert gilt für drei Stunden. Ohne Kp-Daten bleibt die Achse unverändert (`diagramme._kp_stunden`).
- Sonnenauf- und -untergang je Tag als gestrichelte senkrechte Referenzlinien, beschriftet mit Uhrzeit in UTC (↑ 06:52 / ↓ 15:26). Standort für die Berechnung konfigurierbar (`default_location`); Default Baunatal (51,26° N, 9,42° E). Im Bericht werden die Koordinaten des Einsatzes verwendet; fehlen sie, gilt Baunatal mit deutlicher Kennzeichnung (siehe 7d, Standort-Default).
- Klammern am oberen Rand: Zeiten, in denen ein Störbild oder Merkmal aktiv ist (7f, 7k). In Zeiten mit eigenem Funkbetrieb (7j) sind sie gestrichelt, denn dort ist nichts bewertet. In einer Lücke wurde der Störer nicht erkannt; ein schwacher kann trotzdem aktiv sein (7i, raster, Schritt 9).
- Störbilder mit Frequenzbezug (ab Programmversion 0.21.0, Template-Version 0.20.0): rechts neben jedem Subplot als zweite Frequenzachse die Störbilder (7k), von denen an diesem Tag ein Merkmal im Band aktiv ist; je Störbild eine feste Spalte für die ganze Abbildung (Reihenfolge A, B, …), in der Farbe des Störbilds und mit seinem Großbuchstaben (bei fehler mit rotem Rand). Kurze Striche markieren einzelne Linien: beobachtete Kammlinien (Kennzahl `linien_mhz`, bei einem driftenden Kamm die des Tages aus `je_tag`), Dauerträger (`frequenz_khz`) und Kanten (`kanten`). Merkmale ohne einzelne Linien (z. B. Breitbandstörer) erscheinen als Klammer über ihrem Frequenzbereich im Band, ebenso gemeinsam schaltende LF-Linien in den Bändern, in denen der Helfer linien sie nachweist (`bereiche`). Merkmale ohne Frequenzbezug erscheinen dort nicht. Störbilder unter der Schwelle für den Bericht (7k) fehlen. Umsetzung: `diagramme.frequenz_marken`, `frequenzlinien`.
  - *Nur sichtbare Linien (ab Programmversion 0.59.0):* Eine Linie bekommt einen Strich, wenn sie an diesem Tag mindestens 6 dB über ihrer Umgebung liegt. Ihre Höhe ist der höchste Wert im Bereich von ±2 Bins minus der Median über ±30 Bins (19 kHz), gemessen am Median der Messungen, in denen das Merkmal an diesem Tag aktiv ist. Dieselbe Höhe entscheidet über die Pausen eines Kamms (`enams/linienhoehe.py`, 7i, raster, Schritt 9). Kanten sind Stufen und keine Linien, sie zählen immer.
  - *Breite Linien (ab Programmversion 0.61.0):* Ab 3 kHz Breite genügen 3 dB, weil das Auge die benachbarten Bins verbindet. Der Median der Umgebung reicht dann bis zum 1,5-Fachen der Breite auf jeder Seite, sonst mäße er die Linie selbst. Bei einem driftenden Kamm zählt nur die Stunde, aus der seine Linien stammen.
  - *Höchstens acht Striche* je Störbild und Teildiagramm, die höchsten Linien zuerst. Unter dem Buchstaben steht die Zahl der übrigen sichtbaren Linien, z. B. „+11“.
  - *Grund:* Vorher bekam jede Linie einen Strich, die im ganzen Zeitraum in zwei Messungen vorkam. Bei DR4W hatte der Hauptkamm am 14.12.2026 deshalb 93 Striche. Sichtbar waren 32 Linien, jetzt sind es 21 Striche; auf 15 m drei statt 14.
  - *Grenzen:* Linien knapp unter der Schwelle bekommen keinen Strich, auch wenn man sie im Wasserfall noch erkennt. In Abbildung 4 sind die Linien von Störbild F 2,1 kHz breit und am Dienstag 4,6 bis 5,4 dB hoch; seine Klammer am oberen Rand bleibt. Ein Strich kann auch von einem fremden Signal stammen, das genau auf dem Platz einer Kammlinie liegt, z. B. Störbild C am Sonntag bei 3,627 MHz.

**Abbildung 4 – Wochenvergleich 80 m, KW 48/2026, Station 332** (Diagramm des Berichts aus den Testdaten, Datei `wochenvergleich_80m_kw48.png`, Skript `docs/skripte/week80.py`). Sichtbar: Störbild K (geschalteter Breitbandstörer, Priorität 119) an jedem Abend, z. B. Mo 17:50–21:30 und Di 18:20–21:10 UTC; vier Kammspektren: C (61,06 kHz) die ganze Woche, F (76,7 kHz, driftet) bis Mi 07:50, I (180,18 kHz) nur Mo 08:00–15:20 und M (15,96 kHz) an drei Tagen; Ausfälle Mi und Fr (Merkmale 46 und 62, grau), Gerätefehler Fr 07:10–07:40 (Merkmal 61, rot); FT8-Linie bei 3,573 MHz, Contestbetrieb am Wochenende im unteren Bandteil, Sonnenauf- und -untergang gestrichelt.

![Abbildung 4 – Wochenvergleich 80 m, KW 48/2026 (wochenvergleich_80m_kw48.png)](bilder/wochenvergleich_80m_kw48.png)

**Abweichung vom Üblichen je Band und Tagesviertel** (ab Programmversion 0.62.0, Template-Version 0.43.0): Diese Tabelle steht in Abschnitt 3 des Berichts vor den Wochenvergleichen. Sie zeigt, an welchen Tagen ein Band ungewöhnlich laut oder leise war. Je Tag hat jedes Band vier Felder zu sechs Stunden (UTC), je Tabelle höchstens 14 Tage. Umsetzung: `kennzahlen.abweichung_vom_ueblichen`, `erzeugen._abweichung_tabellen`.

- *Zweck:* Ein Anstieg um 2 dB über Stunden liegt unter den Schwellen der Helfer. Niedrigere Schwellen brächten Fehlalarme. Die Übersicht zeigt nur, wo sich ein Blick in den Wochenvergleich lohnt. Sie erzeugt kein Merkmal, hat keine Priorität und geht nicht an das Sprachmodell. Die Werte stehen im Protokoll unter `kennzahlen.abweichung`.
- *Berechnung:* Der Rauschboden einer Messung ist der Pegel, unter dem das ruhigste Fünftel der Frequenzen des Bandes liegt. Das Übliche ist sein Median zur selben Uhrzeit über alle Tage des Berichts; der normale Tagesgang fällt damit heraus. Der Wert eines Feldes ist der Median der Abweichungen in den sechs Stunden. Ungültige Messungen und Zeiten mit eigenem Funkbetrieb zählen nicht, breitbandige Aussendungen (7i) sind ausgeblendet.
- *Ruhigstes Fünftel statt Median des Bandes:* Der Median steigt mit der Zahl der Stationen. Bei DR4W lag er auf 40 m am Wochenende 19./20.12.2026, vermutlich durch Contestbetrieb, bis zu 4,1 dB über dem Üblichen, das ruhigste Fünftel höchstens 1,0 dB. Der Anstieg auf 80 m am 20.12. bleibt mit 2,5 und 2,2 dB (06–18 Uhr) sichtbar.
- *Mindestens fünf Tage* mit Messungen zur selben Uhrzeit, sonst steht im Bericht „Nicht bestimmbar“. Gegenüber 14 Tagen weichen die Felder dann im Mittel (RMS) um 0,3 dB ab, 1,1 % um mindestens 1 dB; bei drei Tagen sind es 0,5 dB und 4,9 %. Ein Feld braucht außerdem mindestens zwei Stunden Messung.
- *Darstellung:* Zahlen in ganzen dB, unter 1 dB bleibt das Feld leer. Über dem Üblichen ist es in drei Stufen orange gefüllt, darunter steht nur die graue Zahl mit Minuszeichen. So sind beide Richtungen auch bei Farbenfehlsichtigkeit und im Schwarzweißdruck zu unterscheiden. Blau bleibt den KI-Texten vorbehalten.
- *Unter dem Üblichen:* Ein plötzlich leiseres Band kann auf eine Änderung am Aufbau hinweisen. In KW 50 liegen 30 bis 10 m am 12.12.2026 nach einer Datenlücke 10 bis 14 dB tiefer; kein Merkmal nennt das.
- *Grenzen:* Ein Störer, der an den meisten Tagen läuft, gehört zum Üblichen. Ändert sich der Pegel während des Zeitraums auf Dauer, erscheint der kürzere Abschnitt als Abweichung. Auch Ausbreitung und Gewitter ändern den Pegel. Ein Anstieg von weniger als drei Stunden geht im Median eines Feldes meist unter.

## 7c. Spektrumsdiagramm (dB über Rural)

Spektren zu festen Zeitpunkten, dargestellt als Abstand zur Rural-Kurve statt als absoluter Pegel. Der Bericht enthält das Wochen-Spektrendiagramm. Das Tagesspektrum mit drei Bandbreiten und Peak-Werten zeichnet bisher nur `docs/skripte/spektren80.py` (Abbildung 6, 8b).

**Tagesspektrum (Abbildungsskript)**

- X-Achse: Frequenz, je Amateurfunkband ein eigenes Diagramm (Bandgrenzen aus der Konfigurationsdatei), damit feine Strukturen wie Störer im 100-kHz-Raster sichtbar werden; Y-Achse: dB über Rural; die Rural-Kurve ist die Nulllinie.
- Drei Linien, je eine Empfängerbandbreite: Messwerte werden zuerst auf die jeweilige Bandbreite umgerechnet und dann mit der Rural-Kurve bei gleicher Bandbreite verglichen.
- Die drei Bandbreiten sind 1,52 / 2,75 / 9,15 kHz. Referenz enams.de: 1,52 kHz und 2,75 kHz (5 bzw. 9 RMS-Bins à 305 Hz) sowie 9,15 kHz (30 RMS-Bins), dort jedoch als absolute Feldstärke in dBµV/m.
- Berechnung je Bandbreite als gleitende Leistungssumme über 5 / 9 / 30 RMS-Bins (zentriertes Fenster), verglichen mit der Rural-Kurve derselben Bandbreite. Breitbandiges Rauschen liegt dadurch in allen drei Bandbreiten gleich hoch; schmale Träger erscheinen in der breiten Bandbreite niedriger und verbreitert.
- Feste Zeitpunkte: 00, 06, 12 und 18 UTC, je Band und Tag ein 2×2-Diagramm mit den drei Bandbreiten. Feste y-Achse −5 bis 40 dB über Rural, Hilfslinien Rural, Residential, City. Fehlt eine Messung, steht „keine Daten“ im Feld; betroffene Merkmale stehen im Titel.
- Peak-Werte: gleiche Farbe wie die RMS-Linie der nächstliegenden Bandbreite (9,15 kHz), aber gestrichelt; Stufenlinie im Peak-Raster (ca. 9,8 kHz), umgerechnet in dB über der Rural-Kurve derselben Bandbreite. Peak liegt erwartungsgemäß rund 10 dB über RMS (Spitzen- statt Effektivwert) und ist nicht direkt mit der Rural-Kurve vergleichbar.

**Wochen-Spektrendiagramm (Bericht, Anhang D)**

- Analog zum Wochenvergleich (7b): je Band und Kalenderwoche ein Diagramm mit 7 Zeilen Montag bis Sonntag; jede Zeile zeigt die Spektren um 00, 06, 12 und 18 UTC als vier Linien in einer Bandbreite (`report.spectra_bandwidth`, Default 2,75 kHz; Zeitpunkte `report.spectra_times_utc`). Farben nach Tageszeit (00z dunkelblau, 06z hellblau, 12z orange, 18z violett), gemeinsame Achsen, Tage ohne Daten bleiben als leeres Feld, fehlende Zeitpunkte im Zeilentitel. Merkmale, die zu einem der gezeigten Zeitpunkte aktiv sind, erscheinen als nummerierte Marker über ihrem Frequenzbereich im Band (ohne Frequenzbezug über das ganze Band). Die Klammer trägt die Farbe des Zeitpunkts, wenn das Merkmal nur zu einem der gezeigten Zeitpunkte aktiv ist. Merkmale mit Kennzahl `bereiche` (z. B. geschalteter Breitbandstörer) erscheinen nur in den Bändern, die sie tatsächlich betreffen; das gilt auch für den Wochenvergleich (7b).
- FT8-Bereich in beiden Diagrammen: an der x-Achse als farbiger Balken mit eigener Beschriftung „FT8“ und Frequenzbereich (z. B. 3,573–3,576 MHz), im Diagramm hell hinterlegt. Damit ist die Dauerlinie bei FT8 sofort als Nutzsignal erkennbar. Bereiche je Band in der Konfiguration (`ft8_khz`, Dial-Frequenz bis +3 kHz).

**Abbildung 5 – Wochen-Spektrendiagramm 80 m, KW 48/2026** (Diagramm des Berichts als Rasterbild, Datei `wochenvergleich_spektren_80m_kw48.png`, Skript `docs/skripte/spektren80.py`). Mittags (12z) liegt das Band am ruhigsten, knapp auf City-Niveau; Montag 18z liegt das ganze Band deutlich höher (Störbild K); am Wochenende Contestbetrieb im unteren Bandteil; Mi und Fr fehlt 12z (Ausfall).

![Abbildung 5 – Wochen-Spektrendiagramm 80 m, KW 48/2026 (wochenvergleich_spektren_80m_kw48.png)](bilder/wochenvergleich_spektren_80m_kw48.png)

**Abbildung 6 – Tagesspektren 80 m, Mo 23.11.2026, 00/06/12/18z** (Datei `spektren_80m_2026-11-23.png`, Skript `docs/skripte/spektren80.py`; im Bericht noch nicht enthalten, Daten und Umrechnung aus dem Paket `enams`). Breitbandiges Rauschen liegt in allen drei RMS-Bandbreiten gleich; schmale Träger erscheinen in 9,15 kHz niedriger und verbreitert; Peak (9,8 kHz, gestrichelt) rund 10 dB über RMS; um 18 UTC ist der geschaltete Breitbandstörer aktiv (Merkmal 34).

![Abbildung 6 – Tagesspektren 80 m, 23.11.2026 (spektren_80m_2026-11-23.png)](bilder/spektren_80m_2026-11-23.png)

## 7d. Einsatzbericht – Struktur

Der Einsatzbericht hat acht feste Abschnitte und eine Executive Summary. Reihenfolge: erste Seite mit Abschnitt 1, Executive Summary (Seite 2), Inhaltsverzeichnis, Abschnitte 2 bis 8. Die Anhänge stehen in einem eigenen Dokument, dem Anhang-Dokument (`…_Anhang.pdf` bzw. `…_Anhang.html`, gleiche Bericht-ID und Version; Bericht und Anhang entstehen standardmäßig nur als PDF, mit `--output-format html` nur als HTML, mit `both` in beiden Formaten): Titel mit Bericht-ID, Version und Dateiname des Berichts, eigenes Inhaltsverzeichnis, dann Anhang A (Parameter der Auswertung), Anhang B (Verzeichnis der Merkmale, auf denen der Bericht beruht, nach Nummer; auf diese Nummern verweisen die Diagramme), Anhang C (Tages-Wasserfälle über den gesamten Messbereich und je Tag die Bänder übereinander, 7a), Anhang D (Wochen-Spektren je Band und Woche, 7c) und Anhang E (Glossar der im Bericht verwendeten Begriffe, alphabetisch; Abschnitt 5 verweist darauf). Der Bericht nennt das Anhang-Dokument im Inhaltsverzeichnis (mit den Anhängen A–E als Links) und in Abschnitt 8 (Dateiname und SHA-256). Beide Dokumente verweisen mit relativen Links aufeinander, das HTML auf das HTML, das PDF auf das PDF; sie müssen dafür im selben Ordner liegen. Verweise im Bericht auf Merkmale, Anhänge und Glossarbegriffe führen in das Anhang-Dokument, Verweise im Anhang auf Abschnitte (z. B. den Wochenvergleich in 6.2) in den Bericht. Im PDF entstehen die Links ohne Basisadresse, damit sie relativ bleiben; ob ein PDF-Betrachter die Sprungmarke im anderen Dokument anspringt oder nur die Datei öffnet, hängt vom Betrachter ab. Jeder Textbaustein trägt eine Herkunft – Formular, Messdaten oder KI-Interpretation –, und nur KI-Interpretationen erscheinen in blauer Schrift.

| Abschnitt | Inhalte | Quelle |
| --- | --- | --- |
| 1. Rahmen und Identifikation | Titel, eindeutige Bericht-ID, Version, Datum | Formular; Bericht-ID automatisch |
| 2. Messobjekt | Eindeutige Bezeichnung (ENAMS-ID, Gerätename, S/N) und Beschreibung des Aufbaus; Fotos: 8b | Gerätebuch, Formular |
| 3. Ergebnisse | Abweichung vom Üblichen je Band und Tagesviertel (7b), Legende der Wochenvergleiche, je Band der Wochenvergleich (die Wochen-Spektren stehen in Anhang D), Störbild-Kategorien im Zeitverlauf und Störbild-Tabelle (7k) | Analysekern |
| 4. Bewertung | Plausibilitätsprüfung; Vergleich mit Erwartungswerten (Rural/Residential/City, DCF77 63 ± 6 dBµV/m, Einordnung laut Gerätebuch); Einschränkungen, Störeinflüsse, Auffälligkeiten, negative Ergebnisse; Messwerte und Interpretation getrennt | Analysekern (schwarz), KI-Interpretation (blau) |
| 5. Methode und Messmittel | Messprinzip, Abweichungen vom geplanten Vorgehen; Erläuterung, was auf Messungen beruht und was KI-Interpretation ist, mit Farbschlüssel; Geräte mit Typ, S/N, Kalibrierstatus und -datum; Software mit Version und relevanten Einstellungen (Gerät und Auswerteprogramm) | Formular; Datenbank des Einsatzes, Fallback Gerätebuch/Formular; Version und Konfiguration des Auswerteprogramms und aller verwendeten Analyse-Helfer (7i) |
| 6. Messbedingungen und Durchführung | Ort, Zeitraum, durchführende Person; Umgebungsbedingungen aus internen Gerätedaten (Hinweis: nicht kalibriert), ergänzt um Wetterdaten aus dem Internet (Hinweis: Abschätzung, nicht gemessen), Gewitter in der Umgebung nach den Wettermeldungen der Flughäfen und den planetaren Kp-Index des GFZ Potsdam (Tabelle und Diagramm, Quelle und Lizenz CC BY 4.0); Beschreibung von Messaufbau und Ablauf; DCF77-Antennenprüfung (7e); Eingriffe vor Ort mit Buchstaben und Protokollstand (7j) | Gerätebuch, Datenbank (Temp\_Outside, Humidity, Air\_Pressure, V\_Antenna, CPU\_Temp), Wetterdienst, IEM (Flughafen-Meldungen), GFZ (Kp-Index), Formular |
| 7. Daten und Auswertung | Rohdaten, auf Wunsch als ZIP-Anhang; Eingabedateien mit Zahl der ausgewerteten Messungen, Größe und SHA-256; Auswerteverfahren, Formeln und Korrekturen (Rural-Referenz, Bandbreitenumrechnung, DCF77-Pegel); begründeter Umgang mit Ausreißern und verworfenen Werten; Merkmale zu Datenqualität, Gerät, Referenz und Konfiguration (7f), alle Merkmale des Berichts in Anhang B | Analysekern, Konfiguration |
| 8. Qualitätssicherung und Archivierung | Änderungshistorie; Archivierung von Bericht und Rohdaten mit Dateinamen und Prüfsummen | System, Formular |

**Regeln für alle Abschnitte:**

- **Textherkunft:** Jeder Textblock hat das Attribut herkunft = formular | messung | ki. Formular- und Messdatentexte in Schwarz, KI-Interpretationen in Blau; Abschnitt 5 erläutert Blau als Kennzeichen KI-generierter Texte. KI-Blöcke tragen zusätzlich einen Randbalken und das Kürzel „KI“, damit die Trennung auch im Schwarzweißdruck erhalten bleibt.
- **KI-Texte:** Das Sprachmodell erhält nur Kennzahlen, Störbilder und Merkmale des Berichts. Jede Zahl im KI-Text wird automatisch gegen die Kennzahlen geprüft; passt sie nicht, wird der Text verworfen und neu erzeugt. Negative Werte in dB über Rural schreibt es wie der übrige Fließtext ohne Vorzeichen als „… dB unter Rural“ (Regel der Systemanweisung); die Zahlenprüfung vergleicht Beträge, „0,4 dB unter Rural“ passt also zur Kennzahl −0,4.
  - **Umsetzung** (`enams/bericht/ki.py`, Programmversion 0.11.0, Ollama ab 0.12.0, mehrere Modelle und OpenAI ab 0.13.0).
  - **Konfiguration mehrerer Modelle** (ab 0.13.0): `language_model.models` enthält benannte Modelle, je Modell `provider`, `model` und die Einstellungen unten; `language_model.default` ist das Standardmodell (Default `claude`), `python -m enams.bericht --model NAME` wählt für einen Aufruf ein anderes, `--models` listet alle (unbekannter Name: Abbruch vor dem Bericht). Adresse und API-Schlüssel stehen einmal je Anbieter unter `language_model.access.<provider>`, Werte eines Modells haben Vorrang; ein Schlüssel geht nur an seinen Anbieter. Einträge, deren Name mit `_` beginnt, sind Kommentare (JSON kennt keine); `language_model.models._excluded` nennt installierte Modelle, die für den Bericht nicht taugen, mit Grund. Gemeinsam für alle Modelle: `enabled`, `attempts`. Das Protokoll nennt das gewählte Modell (`ki.auswahl`). Drei Anbieter:
    - `anthropic` (Default): Claude Opus 5.5 (`claude-opus-5-5`) in der Cloud über das Python-SDK `anthropic`; `api_key` (nur lokale Datei oder `ENAMS_LLM_API_KEY`; leer: `ANTHROPIC_API_KEY` bzw. Anmeldung mit `ant auth login`), `effort` (Default high), `fallbacks` (Default `default`: lehnt das Modell eine Anfrage ab, übernimmt serverseitig das vom Anbieter empfohlene Ersatzmodell).
    - `ollama`: lokales Modell über die Ollama-Schnittstelle `/api/chat` (`url`, Default `http://127.0.0.1:11434`), nur Python-Standardbibliothek, Daten verlassen das Netz nicht. Antwort im selben JSON-Schema (Parameter `format`); `num_ctx` ergibt sich aus der Länge der Eingabe (2,5 Zeichen je Token, plus `max_tokens`, aufgerundet auf 4096), weil Ollama eine zu lange Eingabe sonst stillschweigend kürzt; `think` schaltet das Nachdenken von Modellen wie Qwen ein oder aus (leer: Voreinstellung des Modells). Im Docker-Container ist `127.0.0.1` der Container selbst: dort die Adresse des Rechners mit Ollama eintragen.
    - `openai`: ChatGPT-Modelle über die Chat-Completions-Schnittstelle (`url`, Default `https://api.openai.com/v1`), nur Python-Standardbibliothek; Antwort im selben JSON-Schema (`response_format` mit `strict`), `max_tokens` als `max_completion_tokens`, `effort` als `reasoning_effort` (leer: Voreinstellung des Modells); Schlüssel aus `access.openai.api_key` bzw. `ENAMS_OPENAI_API_KEY`, sonst `OPENAI_API_KEY`. Abgelehnter Schlüssel, erschöpftes Kontingent, unbekanntes Modell: kein weiterer Versuch.
    - Je Modell: `model`, `timeout_s`, `max_tokens` (Voreinstellung je Anbieter: Claude und ChatGPT 300 s und 16000, Ollama 3600 s und 4096), `enabled` (einzelnes Modell abschalten). Lokale Einstellung des Entwicklungsrechners (13.12.2026): Standard `qwen4` (`qwen4:latest`), außerdem `qwen3.6` (`qwen3.6:27b`), `gemma4` (`gemma4:31b`), `claude` und `chatgpt`; Ollama (Alpaca) unter `127.0.0.1:11435`, `timeout_s` 7200; `qwen4` mit `think` an und `max_tokens` 32768 (bei Ollama zählen die Denk-Tokens mit), die anderen lokalen Modelle mit `think` aus und `max_tokens` 4096. Ausgeschlossen: `phi` (Kontext 2048 Tokens), `llama3.2:3b`, `mistral:7b` (Kontext 32 768, schwaches Deutsch), `hermes3:8b` und `llama3.2-vision:11b` (Llama 3.1 8B, zu klein für Eingabe und Zahlenprüfung). Messung KW 48 nur auf der CPU: `qwen3.6:27b` (12.12.2026) ca. 12 Tokens/s beim Einlesen und 3 Tokens/s beim Schreiben, KI-Teil 39 min; `qwen4:latest` (13.12.2026, Mixture of Experts, je Token ca. 3 Mrd. Parameter aktiv) 49 bzw. 10 Tokens/s, KI-Teil 11 min (43 s Laden, 374 s Einlesen von 18 431 Tokens, 234 s Schreiben von 2 339 Tokens); mit Denkmodus (13.12.2026) KI-Teil 35 min (37 s Laden, 358 s Einlesen von 18 624 Tokens, 1723 s Schreiben von 15 818 Tokens samt ca. 36 000 Zeichen Denken), deshalb `max_tokens` 32768 statt 16384. Die Antwort kommt als JSON nach festem Schema (structured outputs): 3 bis 5 Kernaussagen und 2 bis 5 Absätze Interpretation, je Eintrag Text und Verweise (Merkmalsnummern, Störbild-Kennungen, Abschnitte); die Verweise setzt das Programm als Sprungmarken hinter den Text.
  - **Eingabe** (kompaktes JSON, KW 48 ca. 44 000 Zeichen): nur, was der Bericht zeigt; Störbilder und Merkmale unter der Schwelle (7k) fehlen. Methode, Zeitraum (mit Uhrzeit unter `ausgewertet`, wenn der Einsatz darin beginnt oder endet), Kennzahlen (Abdeckung, DCF77, Einordnung, Median je Band, ungültige Messungen, Merkmale zu Daten und Gerät je Schweregrad, Zahl der Störbilder im Bericht und der übrigen im Protokoll, Schwelle), die Merkmale mit Text und Zeitbereich, die Störbilder mit Dauer, Erhöhung und Priorität (ohne Priorität mit `lange_aktiv` oder `ohne_messbare_erhoehung`, `aktiv_prozent` und `hoehe_db`, 7k). Die Systemanweisung verlangt dazu: Störer als Störbilder beschreiben, nicht als einzelne Merkmale; das mit der höchsten Priorität als wichtigstes nennen, die dauernd oder lange aktiven daneben und nicht als unwichtig; die ohne messbare Erhöhung nicht zu den wichtigsten zählen; eine Doppelmeldung nicht als zweiten Störer beschreiben; von den Störbildern im Protokoll höchstens die Zahl nennen und nicht behaupten, es gebe keine weiteren Störer. Weiter enthält die Eingabe die Eingriffe (Buchstabe, Zeit, Art, Gerät, Ergebnis des Umkehrtests, bei nachgewiesener Wirkung dazu Gegenvorgang, Merkmal und Änderung im Frequenzbereich und in den Bändern, `funkbetrieb` = true beim eigenen Funkbetrieb, unter `zeitgleiche_stoerbilder` die Störbilder, von denen ein Merkmal mit dem Eingriff beginnt oder endet; ohne Personen und Notizen; mit der Regel, „keine Umkehr nachweisbar“ nicht als „keine Wirkung“ wiederzugeben, 7j), je Merkmal und Störbild unter `im_schaltfenster` die Schaltfenster der Eingriffe, in die es fällt (`protokoll.schaltfenster`: Zeit zwischen den Vorgängen eines Schaltpaars oder eines Eintrags mit Ende, mit Gerät, Zustand im Fenster und Lage „ganz“ oder „teilweise“; gezählt werden Messungen im Fenster, Zeitbereiche ab 24 Stunden zählen nicht, die Eingriffswirkung selbst erhält kein Fenster) – die Systemanweisung nennt ein eingeschaltetes Gerät, in dessen Fenster ein Störbild ganz liegt, als naheliegende Ursache und eine Pegelerhöhung bei eigenem Funkbetrieb als eigenes Signal, je Kategorie Katalogwissen mit Historie aus der Wissensdatenbank, falls vorhanden (`wissen.ki_eintraege()`, nur lesend), und die Nummern ihrer Merkmale (deren Text steht nur einmal in der Liste der Merkmale), die negativen Ergebnisse (`ohne_befund`, `wissen.ki_ohne_befund()`: jede umgesetzte Prüfung ohne Merkmal mit Titel, Verfahren und Helfer samt Version; stehen ihre Merkmale nur im Protokoll, zählt sie nicht dazu; die Eingriffswirkung nur, wenn mindestens ein Eingriff prüfbar war), ab 0.30.0 die Prüfungen, für die Daten fehlten oder der Zeitraum zu kurz war, mit Grund (`nicht_geprueft`, `wissen.ki_nicht_geprueft()`; sie dürfen nicht als negatives Ergebnis gelten), und die Liste der Abschnitte, auf die verwiesen werden darf (die Mediane der Bänder als „Median je Band“, Tabelle der Executive Summary). Nicht enthalten: Rohdaten, Bericht-ID, Koordinaten, Formularangaben.
  - **Prüfung:** Jede Zahl im Text muss sich aus einer Zahl der Eingabe ergeben, auch gerundet (z. B. 57,534 → 57,5 oder 58; Anteile auch als Prozent), Datum (TT.MM.) und Uhrzeit (UTC) aus den Zeitangaben der Eingabe; Zahlen in Bezeichnern (DCF77, FT8, P.372) zählen nicht. Verweise müssen auf vorhandene Merkmale, Störbilder und Abschnitte zeigen, jede Kernaussage hat mindestens einen. Besteht ein Entwurf nicht, folgt ein neuer Versuch mit der Liste der Fehler; nach `attempts` Fehlversuchen oder bei fehlendem Zugang erscheint „Interpretation nicht verfügbar“.
  - **Nachvollziehbarkeit:** Das Protokoll (`ki`) enthält Anbieter, angefragtes und tatsächlich verwendetes Modell, Effort bzw. Ollama-Adresse und `think`, Prüfsummen von Systemanweisung und Eingabe, die vollständige Eingabe und je Versuch Antwort, verworfene Stellen, Request-ID, Tokenzahlen, bei Ollama `num_ctx`, Dauer und deren Anteile laut Ollama (`laden_s`, `eingabe_s`, `ausgabe_s`, ab 0.13.0), mit Denkmodus die Länge des Nachdenkens in Zeichen (`denken_zeichen`); bei Ausfall den Grund. Abschnitt 5 nennt Modell und Anbieter („Anthropic, Cloud“ bzw. „lokal, Ollama“). `--no-ai` erzeugt den Bericht ohne Anfrage; Tests rufen nie ein Sprachmodell ab (`language_model.enabled` aus, Anfrage ersetzt).
- **Keine selektive Berichterstattung:** Auffällige oder ungültige Messungen werden markiert, nie gelöscht, und bleiben in den Diagrammen sichtbar. Der Bericht nennt die Zahl verworfener Werte je Grund und auch negative Ergebnisse. Von Störbildern unter der Schwelle (7k) nennt er die Zahl; sie stehen mit allen Merkmalen im Protokoll, das jedem Bericht beiliegt.
- **Einheiten und Stellen:** Feldstärkepegel in dB(µV/m) (Bezug 1 µV/m), Frequenzen in Hz, kHz oder MHz, Zeiten in UTC nach ISO 8601. Pegel mit 0,1 dB, Anteile mit 0,1 %, Frequenzen in Bin-Auflösung.
- **Rohdaten-ZIP:** optional und standardmäßig aus, um Speicherplatz zu sparen (KW 48: ca. 350 MB gepackt). Abschnitt 7 nennt dann Station, Zeitraum und Datenquelle, aus denen sich die Auswertung wiederholen lässt. Mit `--raw-data` legt das Programm es an (Konfiguration `report.raw_data_zip_manual`; mit `true` ist es standardmäßig dabei und mit `--no-raw-data` abwählbar). Es enthält unverändert die Tagesdateien des Zeitraums samt Ergänzungen aus der Gerätedatenbank, die Konfiguration ohne Zugangsdaten, die Frequenzliste, die Antworten der Webdienste und den Kalibrierdatensatz, falls `alignment.sql` im Datenordner liegt. Der Bericht nennt Dateiname, Größe und SHA-256-Prüfsumme.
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
- **Formular:** Angaben zu Rahmen, Aufbau und Ablauf stehen in einer YAML-Datei nach der Vorlage [bericht_formular.yaml](../vorlagen/bericht_formular.yaml), übergeben mit `--form`. Ein Web-Formular mit Bildern ist nicht umgesetzt (8b).
- **Versionen:** Bericht-ID bleibt gleich, die Version steigt; jede Version wird archiviert, die Änderungshistorie entsteht automatisch und wird um einen Freitext ergänzt (Ablauf wie bei einem git commit, siehe 7g „Änderungshistorie“).
- **Bericht-ID:** keine fortlaufende Nummer, sondern eine UUID Version 7 nach RFC 9562 (z. B. 019aeb2c-6f3e-7c1a-9d2b-4e5f60718293). Sie wird lokal ohne zentrale Zählstelle erzeugt und ist damit auch bei unabhängig voneinander erzeugten Berichten eindeutig; zusätzlich ist sie zeitlich sortierbar. Daneben steht ein lesbarer Kurztitel (z. B. „ENAMS 332 · KW 48/2026“), der nicht eindeutig sein muss. Eine Version wird als ID plus Versionsnummer referenziert; die ID steht auf der ersten Seite, in der Kopfzeile und im Protokoll, im Dateinamen nur bei Bedarf.
  - **Dateinamen** (`enams/bericht_id.py`): Alle Dateien eines Berichts beginnen mit Datum und Uhrzeit der Erzeugung (UTC): `YYYY-MM-DD_hh-mm_ENAMS-<Station>_<Zeitraum>_v<Version>_<Inhalt>.<Endung>`. Beispiel: `2026-12-04_10-00_ENAMS-332_KW48-2026_v1_Bericht.pdf`, `…_v1_Anhang.pdf` (Anhänge A–E) und `…_v1_Rohdaten.zip`. Gibt es im Ausgabeordner schon Dateien mit diesem Namen, etwa von einem zweiten Lauf in derselben Minute, steht in allen Dateien des neuen Berichts die Bericht-ID vor der Version (`2026-12-04_10-00_ENAMS-332_KW48-2026_019aeb2c-6f3e-7c1a-9d2b-4e5f60718293_v1_Bericht.pdf`). Damit auch gleichzeitige Läufe sich nicht überschreiben, belegt ein Lauf seinen Namen mit der zunächst leeren Prüfsummendatei. Welche Datei zu welchem Bericht gehört, liest das Programm aus dem Protokoll, nicht aus dem Namen. Dateien mit dem Namen bis Programmversion 0.55.0 (nur Datum, immer mit ID) erkennt es weiterhin. Erlaubt sind nur Buchstaben, Ziffern, Bindestrich, Unterstrich und Punkt.
- **Standort:** Stehen im Gerätebuch Koordinaten zum Einsatz, gelten sie, auf 0,1° gerundet (4d), für Sonnenstand und Wetterdaten. Der Bericht nennt sie beim Einsatzort (Abschnitt 1, z. B. „Baunatal (51,3° N, 9,4° O)“) und in Abschnitt 6 mit dem Vermerk „laut Gerätebuch, bewusst auf 0,1° gerundet“. Fehlt das Land, gilt DE.
- **Standort-Default:** Fehlen für einen Einsatz die Koordinaten, verwendet das Programm für Sonnenstand und Wetterdaten Baunatal (51,26° N, 9,42° E, DE). Der Bericht hebt das deutlich hervor: ein gerahmter Hinweiskasten mit Warnsymbol und fetter Überschrift „Standort unbekannt – Ersatzstandort Baunatal“ am Anfang von Abschnitt 6 sowie ein Vermerk im Kopf (Abschnitt 1) und bei jedem betroffenen Diagramm; Text: „Für diesen Einsatz liegen keine Standortdaten vor. Sonnenauf- und -untergang sowie Wetterdaten gelten für Baunatal, nicht für den Messort.“ Zusätzlich entsteht ein Merkmal (Schweregrad warnung). Die Hervorhebung nutzt kein Blau, das ist KI-Texten vorbehalten, und bleibt im Schwarzweißdruck erkennbar.
- **Executive Summary** (Seite 2, direkt nach der ersten Seite und vor dem Inhaltsverzeichnis, höchstens eine Seite): die wichtigsten Inhalte und Kernaussagen des Berichts.
  - Kennzahlen-Tabelle aus den Messdaten (schwarz), je Angabe eine Zeile: Berichtszeitraum und Einsatz; Datenabdeckung (Anteil, Messungen von erwarteten im Raster, Tage mit Daten, Zahl der unvollständigen Tage); Einordnung laut Gerätebuch gegen gemessene Kategorie mit Median aller Bänder über Rural; Anzahl der Merkmale zu Daten und Gerät je Schweregrad; Anzahl der Störbilder im Bericht und der übrigen, die nur im Protokoll stehen (7k). Die DCF77-Antennenprüfung steht nur in Abschnitt 6.1.
  - Störbilder kompakt: die fünf mit der höchsten Priorität, je Störbild eine Zeile mit Kennzeichen, Hauptkategorie (weitere als „+n“), Frequenz und Zeitbereich von – bis (mehrere getrennte Bereiche als „(n×)“) und Priorität mit Dauer × Erhöhung. Darunter als eigene Gruppe „Ohne Priorität“ die übrigen Störbilder des Berichts, deren Erhöhung nicht messbar ist oder offen bleibt (7k): je Hauptkategorie eine Zeile mit einem Störbild, seiner Frequenz, dem Anteil der Messungen, in denen es aktiv ist, und seiner Höhe; die übrigen der Kategorie nur mit Kennung („auch C, D“), weil sonst einzelne Dauerträger die Liste füllen. Störbilder mit offener Priorität kommen zuerst, weil ihre Wirkung auf den Rauschboden unbekannt ist, danach die ohne messbare Erhöhung, jeweils das höchste vorn.
  - Median je Band in dB über Rural als Tabelle mit den Bändern in den Spalten und den Zeilen Tag, Nacht und Gesamt, nur hier (bis Template-Version 0.38.1 auch in Abschnitt 3.1); jede Zelle in der Farbe ihres Werts auf der Farbskala der Wasserfalldiagramme (turbo, −5 bis 40 dB über Rural, Schrift schwarz oder weiß nach Kontrast), darunter die Farbskala als Legende.
  - Kernaussagen in 3 bis 5 Sätzen vom Sprachmodell (blau, Randbalken, „KI“), jede mit Verweis auf den Abschnitt, das Störbild oder das Merkmal, aus dem sie stammt; Zahlen werden gegen die Kennzahlen geprüft.
  - Hinweiskasten Standort-Default, falls zutreffend, auch hier.
  - Ist das Sprachmodell nicht erreichbar, enthält die Executive Summary nur die Tabellen und den Hinweis „Interpretation nicht verfügbar“.
  - Höchstens eine Seite: Vor dem PDF setzt das Programm die Executive Summary allein mit WeasyPrint und zählt ihre Seiten (`erzeugen.summary_seiten`). Ist sie länger als eine Seite, meist wegen langer Kernaussagen, wird sie in zwei Stufen kompakter gesetzt (kleinere Schrift und Abstände, CSS-Klassen `dichte-1`, `dichte-2`); passt sie auch dann nicht, meldet die Ausgabe einen Hinweis. Die HTML-Fassung hat keine Seiten und bleibt in normaler Dichte.

## 7e. Antennenprüfung mit DCF77

Der Zeitzeichensender DCF77 (77,5 kHz, Mainflingen) liegt im Messbereich von RMS und Peak und dient als bekanntes Referenzsignal: Ist sein Träger stabil und deutlich über dem Rauschen, ist die Antenne plausibel aufgebaut und hat gute „Sicht“.

- Kennzahlen je Messung: Trägerpegel (höchster Bin 77,3–77,7 kHz), Rauschen daneben (Median 75,5–77,0 und 78,0–79,5 kHz), Abstand Träger zu Rauschen.
- Bewertung je Einsatz: Median und Streuung des Trägerpegels; ein Pegel deutlich unter dem Erwartungswert deutet auf Abschattung, schlechte Erdung oder ungünstigen Aufbau.
- Unterscheidung bei Ausreißern: Träger fehlt (mehr als 15 dB unter dem Median), Rauschen bricht nicht mit ein → Sender aus (extern, kein Gerätefehler); Träger und Rauschen fallen gemeinsam um mehr als 20 dB → Antenne oder Empfänger gestört, Messungen als ungültig markieren. Ein nur schwächerer Träger ist kein Merkmal (ab dcf77 1.2.0, Begründung in 8a, V04).
- Erwartungswert und Toleranz je Standort konfigurierbar (`dcf77`: `location`, `expected_dbuvm`, `tolerance_db`); Default Süddeutschland 63 dBµV/m ± 6 dB, gültig also 57–69 dBµV/m.
- Pegel je Bandbreite als Leistungssumme benachbarter RMS-Bins um 77,5 kHz: 1,52 kHz = 5 Bins, 2,75 kHz = 9 Bins, 9,15 kHz = 30 Bins à 305,17 Hz. Referenz für die Bewertung ist 1,52 kHz (konfigurierbar).
- Diagramm im Bericht (7d, Abschnitt 6.1): Zeitverlauf über den Berichtszeitraum, feste y-Achse 0–80 dBµV/m, gültiger Bereich hellgrün, ungültige Bereiche hellrot, Tagesgrenzen und Merkmalsmarker; alle drei Linien gleich dick – sie sollen nahezu übereinanderliegen.
- Bandbreitenvergleich: DCF77 ist nicht frequenzmoduliert, die Energie liegt im Träger. Die Pegel bei 1,52 / 2,75 / 9,15 kHz müssen daher nahezu gleich sein. Der Bericht nennt Median und 95-%-Quantil der Differenz 9,15 − 1,52 kHz (KW 48: Median 0,1 dB, 95 % der Messungen unter 1 dB). Ein Merkmal ist eine größere Differenz nicht mehr (bis dcf77 1.0.1 ab 3 dB, DCF77\_BANDBREITENABWEICHUNG): In 311 von 8733 Messungen der Stationen 331 und 332 (13.11.–27.12.2026) schlug die Prüfung an. 84-mal war nur der Träger schwächer, was REFERENZSENDER\_AUS schon meldet. 213-mal lag das stärkste Signal daneben bei 80 bis 81 kHz; solche Linien sucht der Helfer linien und nennt ihre Frequenz. Die Referenz bei 1,52 kHz änderte sich bei normalem Träger höchstens um 3,7 dB.

| Testdaten Station 332 (Bayreuth) | Wert |
| --- | --- |
| Trägerpegel KW 48, Median je Tag | 57,5–61,2 dBµV/m |
| Abstand zum Rauschen, Median je Tag | 27–30 dB |
| Tagesgang | ca. 2 dB (nachts höher) |
| Fr 27.11. 07:10–07:30 UTC | Träger ca. 66 dB, Rauschen ca. 37 dB tiefer → Gerätefehler |
| Mo 30.11. 01:10–04:10 UTC | Träger ca. 29 dBµV/m, Rauschen normal → Sender vermutlich abgeschaltet |

Test KW 48 mit dem früheren Erwartungswert 60 ± 3 dBµV/m: Median 60,4 dBµV/m (1,52 und 2,75 kHz) bzw. 60,7 dBµV/m (9,15 kHz); rund 90 % der Messungen gültig, knapp 10 % darüber (v. a. Nacht Di/Mi bis ca. 65 dBµV/m), unter 0,5 % darunter (Gerätefehler, Merkmal 3).

**Abbildung 7 – DCF77-Referenzsignal, KW 48/2026** (Diagramm des Berichts, Datei `dcf77_kw48.png`, Skript `docs/skripte/dcf_plot.py`). Die drei Bandbreiten liegen fast übereinander im gültigen Bereich 57–69 dB(µV/m), Median 60,4 dB(µV/m) in 1,52 kHz; Einbruch am Freitag 07:10 (Merkmal 61), Ausfälle Mi und Fr (Merkmale 46 und 62).

![Abbildung 7 – DCF77-Referenzsignal, KW 48/2026 (dcf77_kw48.png)](bilder/dcf77_kw48.png)

## 7f. Merkmale der Plausibilitätsprüfung

Die Plausibilitätsprüfung erzeugt eine nummerierte Liste von Merkmalen. Jede Nummer, die der Bericht nennt, erscheint als Marker an der passenden Zeit in allen Diagrammen mit Zeitachse, damit sich das Merkmal direkt an der Grafik prüfen lässt.

- Nummerierung fortlaufend je Bericht, chronologisch nach erstem Auftreten; dieselbe Nummer in Liste, Wasserfall, Wochenvergleich, Anhang B und Protokoll. Merkmale, die nur im Protokoll stehen, hinterlassen im Bericht eine Lücke in der Nummerierung.
- Ein Merkmal kann mehrere Zeitbereiche haben (z. B. systematische Lücke an jedem Tag); jeder Bereich trägt dieselbe Nummer.
- Marker: Klammer über dem Zeitbereich mit nummeriertem Kreis am oberen Diagrammrand; Farbe nach Schweregrad (fehler rot, sonst dunkelgrau), nie Farbe allein – Nummer und Typ stehen immer in der Liste. Ein Merkmal ohne Frequenzbezug, das einen Tag oder länger dauert (z. B. Standort unbekannt), betrifft jede Messung und erhält keine Klammer. Bis Programmversion 0.58.0 galt das für alle Zeitbereiche ab 24 h, dadurch fehlten die Klammern gerade bei den hartnäckigsten Störern.
- Störer-Merkmale erscheinen seit Programmversion 0.7.0 nicht einzeln, sondern als ihr Störbild: Großbuchstabe in einem abgerundeten Quadrat in der Farbe der Kategorie (Wissenskatalog, Feld `farbe`; bei fehler mit rotem Rand) über der Vereinigung der Zeitbereiche seiner Merkmale im gezeigten Frequenzbereich (7k).
- Eingriffe vor Ort (7j) erscheinen in denselben Diagrammen mit Kleinbuchstaben statt Zahlen: Buchstabe im Quadrat am unteren Rand, Bereich hell hinterlegt.
- Diagramme mit Frequenzachse: Die Wochen-Spektren zeigen Merkmale, die zu einem der gezeigten Zeitpunkte aktiv sind, als Marker über ihrem Frequenzbereich (7c).
- Liste je Eintrag: Nummer, Typ, Schweregrad, betroffene Tage, Zeitbereich, Beschreibung, Kategorie und erzeugender Helfer mit Version (7i); Merkmale zu Daten und Gerät in Abschnitt 7.1, alle Merkmale des Berichts in Anhang B, sämtliche im Protokoll. Eine anklickbare Liste: 8b.
- Prüfregeln: Lücken (einzeln und systematisch, ab 5 Tagen gleiches Zeitfenster; Abrufzeit siehe unten), Gerätefehler (DCF77-Träger und Rauschen gemeinsam > 20 dB unter Median), Referenzsender aus (Träger > 15 dB unter Median, kein Gerätefehler; `findings.transmitter_off_tolerance_db`). Alle weiteren Prüfungen stehen in 7i.
- Lücken nach dem Abruf der Tagesdatei (ab luecken 1.0.0): Was nach dem Abruf gemessen wurde, ist kein Ausfall, sondern „noch nicht abgerufen“ (NOCH\_NICHT\_ABGERUFEN, Schweregrad info). Eine Lücke über den Abruf hinweg wird dort geteilt.
  - *Abrufzeit (`tagesdateien.abrufzeit`):* bei Dateien des Programms aus der Kennung im ZIP-Kommentar, bei Dateien des Geräts aus den Zeitstempeln im ZIP (Ortszeit des Geräts, Europe/Berlin). Das Datum der Datei selbst zählt nicht, es ändert sich beim Kopieren. Von Tagesdatei und Ergänzung gilt der spätere Abruf. An allen 40 Gerätedateien der Stationen 331 und 332 liegt er 1 bis 2 Minuten nach der letzten Messung.
  - *Täglich gleiches Fenster:* bleibt ab 5 Tagen SYSTEMATISCHE\_LUECKE mit Schweregrad warnung, denn ein täglich zu früher Export lässt sich am Gerät oder mit dem Abgleich beheben.
  - *Grenzen:* Ist die Abrufzeit unbekannt, liegt sie vor der letzten Messung oder fehlt die Tagesdatei ganz, gilt die Lücke als Ausfall. Hat auch die Gerätedatenbank für die Zeit nach dem Export nichts, entsteht keine Ergänzung, und die Lücke heißt weiter „noch nicht abgerufen“.
- Die Merkmale des Berichts gehen als Kennzahlen an das Sprachmodell; Texte verweisen auf Störbilder und auf die Nummern („siehe Merkmal 3“).
- Nur im Protokoll (`stoerbilder.fuer_bericht`): Merkmale von Störbildern unter der Schwelle (7k) sowie Störer und Nutzsignale, die kein Störbild bilden. Das sind Funkdienste im Kanalraster (RUNDFUNK\_RASTER), Raster und Dauerträger außerhalb der Amateurfunkbänder oder mit zulässiger Nutzung, auf Kammlinien zusammengefasste Dauerträger und nächtliche Unruhe (ERHOEHTE\_STREUUNG mit `relevant` = False, 7i, streuung), die natürliche Ursachen haben kann. Diagramme und Sprachmodell erhalten sie nicht. Ihre Prüfung gilt trotzdem nicht als ohne Befund, sonst schriebe das Sprachmodell z. B. „keine erhöhte Streuung“.
- Gliederung (ab Programmversion 0.26.0, Feld `Merkmal.gliederung`): Merkmale mit aufzählenden Texten (raster, dauertraeger, aenderung, linien, breitband, kanten, tagesgang, streuung, sprung) haben ihre Beschreibung zusätzlich als Punkte mit optionalen Unterpunkten, ohne die Zeitbereiche. Beide Fassungen entstehen aus derselben Liste von Punkten (`enams/texte.py`, 7i). Die Störbild-Tabelle (7k) zeigt sie als Liste; Anhang B, Bewertung und Sprachmodell nutzen weiter den Fließtext `text`. Merkmale ohne Gliederung (z. B. DCF77, Eingriffe) erscheinen auch in der Störbild-Tabelle als Fließtext.
- Bewertung, „Einschränkungen und Auffälligkeiten“: die Merkmale zu Daten und Gerät mit Schweregrad fehler und warnung, die übrigen stehen in Abschnitt 7.1. Eine Zeile „Störeinflüsse“ nennt die Zahl der Störbilder und das mit der höchsten Priorität; einzelne Störer-Merkmale erscheinen hier nicht.
- Nicht geprüfte Kategorien (ab Template-Version 0.36.0, `erzeugen._nicht_geprueft_zeilen`): Tabelle in Abschnitt 7.1 mit den Kategorien, für die die Daten des Zeitraums in keinem Band reichen, je Grund eine Zeile. „Einschränkungen und Auffälligkeiten“ zählt sie auf und verweist auf die Tabelle.
- Zusammenfassen: Treffer derselben Regel am selben Tag mit höchstens 30 Minuten Abstand bilden ein Merkmal mit mehreren Zeitbereichen (`findings.merge_max_gap_min`).
- Marker ohne Überlappung: Zeitbereiche eines Merkmals, die im Diagramm dicht beieinanderliegen, erhalten einen gemeinsamen Marker; Marker verschiedener Merkmale, die sich berühren würden, rücken eine Ebene weiter. Seit Programmversion 0.59.0 liegen auch überlappende Klammern untereinander, die Störbilder zuerst; auf einer gemeinsamen Ebene verdeckte die eine die Pausen der anderen.
- Links (ab Template-Version 0.40.0): Jede Merkmalsnummer im Text des Berichts führt zu ihrer Beschreibung in Anhang B, in Tabellen ebenso wie in Sätzen („siehe Merkmal 3“). Das übernimmt an einer Stelle der Filter `merkmal_links` (`enams/bericht/erzeugen.py`). Nummern, die nur im Protokoll stehen, bleiben ohne Link, ebenso die Nummern in den Diagrammen, denn die sind Bilder.

Diese Prüfregeln finden in KW 48, Station 332, vier Merkmale (hier für sich nummeriert): (1) systematische Lücke 23:00–00:00 UTC an 7 Tagen, (2) Ausfall Mi 25.11. 07:50–15:00, (3) Gerätefehler Fr 27.11. 07:10–07:40, (4) Ausfall Fr 27.11. 07:40–12:40 UTC.

## 7g. Berichtslayout und Versionen

Der Bericht entsteht aus der Vorlage **Einsatzbericht ENAMS**. Vorlage und Programm haben getrennte Versionsnummern nach Semantic Versioning (MAJOR.MINOR.PATCH); beide stehen im Bericht.

| Element                                  | Inhalt                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Diagramme                                | mit matplotlib gezeichnet (150 dpi) und in HTML und PDF eingebettet. Ab Programmversion 0.14.0 (`--image-format webp`, Standard): im HTML alle Diagramme verlustfrei als WebP (Pillow, Aufwand 4: gleiche Pixel wie das PNG, etwa halbe Größe; Aufwand 6 spart kaum mehr, dauert aber zehnmal so lange). Für das PDF wird die Vorlage ein zweites Mal gefüllt, darin die Wochen-Spektren als SVG mit Schrift als Pfaden, jede Linie je Pixelspalte (11 Zoll × 150 dpi) auf kleinsten und größten Wert ausgedünnt (`diagramme.ausduennen`, gleiches Bild wie die Rastergrafik, Spitzen und Lücken bleiben); im PDF bleiben sie beim Vergrößern scharf. Grund für die Aufteilung: Im HTML ist das SVG größer als WebP (KW 48: 5,5 statt 3,2 MB), im PDF kleiner, weil WeasyPrint Rasterbilder selbst neu mit Flate packt (WebP bringt dort nichts), Vektoren aber übernimmt. KW 48 mit zehn Bändern: HTML 12,0 statt 24,7 MB, PDF 15,5 statt 18,3 MB, Laufzeit ohne KI 155 statt 125 s. `--image-format png` bettet alle Diagramme in HTML und PDF als PNG ein wie bis 0.13.0; das Protokoll nennt das Format (`bildformat`). Verworfen: 256 Farben (Stufen in der Farbskala), JPEG (unscharfe Schrift, kaum kleiner), verlustfreies JPEG 2000 im PDF (dreimal so groß), Flate-Stufe 9 (−2 %), Ghostscript (größer), Wasserfälle in Originalauflösung als SVG (PDF −18 %, HTML größer; die Größe steckt im Messrauschen, nicht in der Pixelzahl) |
| Logo                                     | DARC-Logo auf der ersten Seite oben und verkleinert in der Kopfzeile ab Seite 2 (vor Kurztitel und Bericht-ID); offizielle Logodatei des DARC, Pfad in der Konfiguration (`report.logo`, Default `vorlagen/DARC_Logo.svg`), wird nicht aus dem Internet geladen, sondern in HTML und PDF eingebettet. Die Datei ist nicht im Repository (`.gitignore`); fehlt sie, entsteht der Bericht ohne Logo                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Kopfzeile (alle Seiten außer der ersten) | links Berichtsname (Kurztitel) und Bericht-ID (UUID), rechts das Kapitel, in dem die Seite liegt (laufende Kopfzeile)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| Hinweis zur Reproduzierbarkeit           | am unteren Rand der ersten Seite über der Fußzeile, kleine Schrift, graue Trennlinie, Überschrift „Hinweis“, nicht blau: „Die Auswertefunktionen dieses Berichts wurden mit Unterstützung künstlicher Intelligenz (KI) entwickelt. Die Auswertung selbst führen ausschließlich versionierte, deterministische Analyseprogramme ohne KI durch: Bei gleicher Softwareversion, gleichen Parametern und gleichen Eingangsdaten liefern sie stets dieselben Ergebnisse. …“ mit Verweis auf Versionen (Abschnitt 5), Parameter (Anhang A) und Prüfsummen (Protokoll); danach: Ergebnisse nicht verifiziert und vorläufig; Berichtsgenerator als privates Projekt des Template Owners, kein offizieller Bestandteil von ENAMS, vom ENAMS-Projektteam weder entwickelt noch geprüft, freigegeben oder betreut; Nutzung ohne Gewähr (MIT-Lizenz); Fragen und Fehlermeldungen über GitHub (Adresse ausgeschrieben, damit sie auch gedruckt lesbar ist) und als QR-Code (Datei `vorlage/fehlermeldung-qr.svg`, einmalig erzeugt, keine Laufzeitabhängigkeit) in der rechten unteren Ecke des Hinweises                                                                                                                                                                                                                                                                                                                                                    |
| Fußzeile erste Seite                     | links: „Vorlage Einsatzbericht ENAMS · Template-Version X.Y.Z · Template Owner: Lucas, DA1EE · erstellt mit ENAMS-Auswertung X.Y.Z“; rechts: „Seite 1 von Y“                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Fußzeile alle Seiten                     | rechts „Seite X von Y“                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| Inhaltsverzeichnis                       | nach der ersten Seite, alle Kapitel und Unterkapitel mit Seitenzahl; jeder Eintrag ist eine Sprungmarke zum Kapitel; zusätzlich PDF-Lesezeichen                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Programmversion                          | Version dieses Auswerteprogramms in Abschnitt 5 (Software) und in der Fußzeile der ersten Seite; Startversion 0.1.0, eine einzige Quelle im Code (`enams.__version__`). Änderungen: [CHANGELOG](../CHANGELOG.md), „Programm“                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Template-Version                         | Startversion 0.1.0, steht in den Metadaten der Vorlage; ändert sich nur, wenn sich die Vorlage ändert. Änderungen: [CHANGELOG](../CHANGELOG.md), „Berichtsvorlage“                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |

- Technik: HTML-Vorlage mit CSS Paged Media, umgewandelt mit WeasyPrint. WeasyPrint beherrscht laufende Kopfzeilen mit dem aktuellen Kapitel (string-set), „Seite X von Y“ (counter(page), counter(pages)), Seitenzahlen im Inhaltsverzeichnis (target-counter), interne Links und PDF-Lesezeichen.
- Das Nutzungsrecht am DARC-Logo liegt beim DARC; die Logodatei wird vom Template Owner bereitgestellt.
- Sprachmodell: Cloud-Modell über eine Schnittstelle, Anbieter und Modell in der Konfiguration austauschbar (umgesetzt: Anthropic mit Claude Opus 5.5 und lokale Modelle über Ollama; siehe KI-Texte). Ist das Modell nicht erreichbar, entsteht der Bericht trotzdem: ohne KI-Texte, stattdessen der Hinweis „Interpretation nicht verfügbar“ (Herkunft System, schwarz).
- Berichtszeitraum: frei wählbar, vorbelegt mit dem Zeitraum des Einsatzes (laufender Einsatz: bis zur letzten Messung). Automatische Wochenberichte: 8b.
- Umfang: Bänder für den Bericht auswählbar, Standard 160 bis 10 m; je Band und Woche das Wochen-Spektrendiagramm (7c), in Anhang D „Wochen-Spektren“ (D.1, D.2 … in der Reihenfolge der Bandabschnitte in Abschnitt 3, die auf ihr Diagramm verweisen; im PDF als Vektorgrafik). Tagesspektren: 8b.
- Sprache: Deutsch, die Texte stehen in der Vorlage und in `enams/texte.py` (Übersetzung: 8b).
- Glossar (Anhang E): Begriffe und Erklärungen in `enams/bericht/vorlage/glossar.yaml` (je Eintrag `begriff`, `erklaerung` und optional `formen`, weitere Schreibweisen wie Plural oder Genitiv); als Teil der Vorlage erhöht jede Änderung die Template-Version. Das Programm sortiert alphabetisch (Umlaute wie ihr Grundbuchstabe) und prüft die Einträge. Aufgenommen werden nur Begriffe, die der Bericht verwendet, und nur Erklärungen ohne Messwerte des Einsatzes. Kommt ein neuer Fachbegriff in den Bericht, gehört er ins Glossar.
  - **Verlinkung** (`enams/bericht/glossar.py`): Nach dem Rendern setzt das Programm um das erste Vorkommen jedes Begriffs je Abschnitt eine Sprungmarke zur Erklärung (`#begriff-…`, z. B. `#begriff-db-ueber-rural`); gesucht wird groß-/kleinschreibungsgenau und nur als ganzes Wort. Ausgenommen sind Überschriften, Tabellenköpfe, Inhaltsverzeichnis, vorhandene Links, Dateinamen und Prüfsummen (`.mono`) und das Glossar selbst.
  - **Darstellung:** gepunktet unterstrichen in der Farbe des umgebenden Texts, bewusst nicht blau (Blau = KI-Text). Im PDF ist der Begriff eine Sprungmarke; in der HTML-Fassung erscheint die Erklärung zusätzlich beim Darüberfahren mit der Maus oder bei Tastaturfokus (Attribut `data-erklaerung`, CSS nur für den Bildschirm).
- **Änderungshistorie** (Abschnitt 8, `enams/bericht/historie.py`), angelehnt an einen git commit:
  - Jede Version trägt die vollständige Historie im Protokoll (`historie`): je Version Nummer, Erstellzeit (UTC), Programm- und Template-Version und die Beschreibung der Änderung. Eine neue Version übernimmt die Einträge ihrer Vorgängerin aus deren Protokoll und ergänzt einen eigenen; der Bericht zeigt alle Einträge, die aktuelle Version hervorgehoben. Das Protokoll wird erst nach HTML und PDF geschrieben; liegt es vor, ist die Version fertig.
  - Neue Version: `python -m enams.bericht --report-id <ID> -m "…"`. Gesucht wird die höchste vorhandene Version dieser Bericht-ID in den Protokollen im Ausgabeordner, die neue ist die nächste; Zeitraum und Bänder werden übernommen, wenn sie nicht angegeben sind (abweichender Zeitraum: Hinweis). Liegt die Vorgängerin woanders: `--predecessor <Protokoll.json>`. Eine schon vorhandene Version oder eine Lücke (z. B. v4 ohne v3) bricht ab.
  - Beschreibung: `-m` (mehrfach = Absätze), `-F <Datei>` oder Formularfeld `aenderungsnotiz`. Fehlt sie bei Version > 1, öffnet sich vor dem Erzeugen ein Texteditor (`ENAMS_EDITOR`, `VISUAL`, `EDITOR`, sonst nano bzw. vi; z. B. `ENAMS_EDITOR="code --wait"`) mit einer Vorlage, die Bericht-ID, neue Version und die bisherige Historie als Kommentar (`#`) zeigt. Kommentarzeilen werden entfernt; bleibt nichts übrig, wird der Bericht nicht erzeugt. Erste Zeile = kurze Zusammenfassung, nach einer Leerzeile Einzelheiten; Zeilenumbrüche bleiben im Bericht erhalten. Version 1 ohne Beschreibung: „Ersterstellung“.
  - Protokolle aus der Zeit vor der Änderungshistorie ergeben einen rekonstruierten Eintrag („nicht dokumentiert“).

**Abbildung 8 – Ablauf der Berichtserzeugung.** Der Bericht entsteht auch dann, wenn einer der Dienste für Wetter, Kp-Index, Gewitter oder Interpretation ausfällt; an seiner Stelle steht dann ein fester Hinweistext.

```plantuml
@startuml berichtserzeugung
title Abbildung 8 – Ablauf der Berichtserzeugung
actor Nutzer as u
participant "Berichtsmodul" as b
participant "Datenzugriff" as d
participant "Analysekern" as k
participant "Wetterdienst" as w
participant "GFZ (Kp-Index)" as g
participant "IEM (Flughäfen)" as i
participant "Sprachmodell" as l
participant "WeasyPrint" as p

u -> b : Zeitraum (vorbelegt: Einsatz)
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
opt Rohdaten-ZIP gewünscht
  b -> b : Tagesdateien und Webdaten\nin ein ZIP, SHA-256
end
b --> u : PDF (und ZIP), Dateinamen mit Datum und Uhrzeit
@enduml
```

## 7h. Wissensdatenbank: Kategorien von Störern und Merkmalen

Ein Merkmal beschreibt ein einzelnes Ereignis (wann, wo). Die Wissensdatenbank sammelt darüber hinaus **Kategorien**: wiederkehrende Arten von Störern und Auffälligkeiten mit ihrer Beschreibung, dem Verfahren ihrer Erkennung und den Erfahrungen aus allen früheren Berichten. Spätere Berichte und die KI-Interpretation greifen darauf zurück.

| Teil | Inhalt | Ablage |
| --- | --- | --- |
| Katalog | je Kategorie eine Datei: Schlagwort, KI-taugliche Beschreibung, Merkmale, Ursachen, Abgrenzung, Maßnahmen, Verfahren der Erkennung, Beispiele, Version | `wissen/kategorien/<schluessel>.yaml` im Repository, über Git versioniert und reviewbar |
| Vorkommen | jedes gefundene Vorkommen: Kategorie, Station, Zeitbereich, Frequenzbereich, Schwere, Bericht-ID, Bewertung (offen / bestätigt / verworfen), Notiz | SQLite `daten/wissen.sqlite` im Datenvolume, nicht im Repository (enthält Standortbezug) |
| Frequenzliste | zugewiesene Bereiche und bekannte Frequenzen mit Funkdienst und Bewertung, gegen die der Helfer dauertraeger jede Linie prüft (7i); auch die Abschnitte des IARU-R1-Bandplans mit Dauersendungen (Bakenabschnitte; Datenstationen nur 3590–3600 kHz, wo eine nachgewiesen ist), bewusst ohne die übrigen Abschnitte für Datenstationen und für alle Betriebsarten, damit örtliche Störer dort Kandidaten bleiben. Die Datei ist die einzige Stelle für bekannte Frequenzen, mit den Abschnitten `broadcast_bands` (Rundfunkbänder), `transmitters` (Sender im Langwellenbereich) und `entries` (Einträge zur Bewertung der Linien). Feste Kanalraster stehen beim Bereich (`spacing_khz`, `offset_khz`) | `wissen/frequenzliste.yaml` im Repository, Pfad in `knowledge.frequency_list` |

**Frequenzliste.** Eine zentrale Liste für alle Einsätze, gepflegt aus den Linien der Berichte, die (noch) keinen Eintrag haben. Felder je Eintrag (Schlüssel englisch, Texte deutsch): `from_khz`, `to_khz` (Bereich, Grenzen eingeschlossen), `label` (kurz, steht im Berichtstext), `service` (Funkdienst oder Nutzung), `assessment` (`allowed` = zulässige Nutzung, `suspicious` = auffällig, z. B. bekannter Bereich für Piratensender), dazu optional `note`, `source` (z. B. FreqV) und `observed_khz` (Linien aus Berichten, die zum Eintrag geführt haben). Bereiche dürfen sich überlappen: Ein Kanal oder Teilbereich präzisiert eine breite Zuweisung, zugeordnet wird der schmalste Eintrag zuerst. Das Programm prüft die Datei beim Laden (Pflichtfelder, `from_khz` ≤ `to_khz`, Bewertung). Stand 14.12.2026: 12 Einträge (Seefunk, Flugfunk, fester Funkdienst, ISM 13,56 und 27,12 MHz, CB-Funk, Zeitzeichen, Piratensender 6925–6950 kHz) aus den Linien der Berichte für Station 332.

**Felder eines Katalogeintrags**

| Feld | Zweck |
| --- | --- |
| `schluessel`, `titel` | Schlagwort, z. B. `KEINE_MESSDATEN` / „Keine Messdaten (Ausfall)“ |
| `art` | datenqualitaet, geraet, referenz, konfiguration, stoerer, nutzsignal oder eingriff (Wirkung einer eigenen Schalthandlung, weder Störer noch Befund der Plausibilitätsprüfung) |
| `schwere_default` | info, warnung oder fehler |
| `beschreibung` | Fließtext für Mensch und KI: was es ist, woran man es erkennt, was es für die Bewertung bedeutet |
| `merkmale`, `ursachen`, `massnahmen` | Listen in kurzen Sätzen |
| `abgrenzung` | Verweise auf ähnliche Kategorien mit dem Unterschied |
| `erkennung` | `status` (umgesetzt / geplant), `verfahren` (Ablauf, bei geplanten Kategorien der Plan), `parameter` (Konfigurationsschlüssel), `liefert` (Kennzahlen) |
| `beispiele` | bekannte Vorkommen als Orientierung |
| `farbe` | nur Art stoerer, Pflicht: Farbe der Störbilder dieser Kategorie in Tabellen und Diagrammen (`#rrggbb`, je Kategorie verschieden, 7k) |
| `version`, `geaendert` | Änderungsstand des Eintrags |

**Katalog (27 Kategorien)**

| Schlüssel | Art | Erkennung |
| --- | --- | --- |
| KEINE\_MESSDATEN | datenqualitaet | umgesetzt |
| SYSTEMATISCHE\_LUECKE | datenqualitaet | umgesetzt |
| NOCH\_NICHT\_ABGERUFEN | datenqualitaet | umgesetzt |
| ZEITVERSATZ\_MSTART | datenqualitaet | umgesetzt |
| GERAETEFEHLER\_PEGELEINBRUCH | geraet | umgesetzt |
| KALIBRIERABWEICHUNG | geraet | umgesetzt |
| REFERENZSENDER\_AUS | referenz | umgesetzt |
| STANDORT\_UNBEKANNT | konfiguration | umgesetzt |
| GESCHALTETER\_BREITBANDSTOERER | stoerer | umgesetzt |
| WIEDERKEHRENDER\_STOERER | stoerer | umgesetzt |
| KURZER\_BREITBANDIMPULS | stoerer | umgesetzt |
| SCHMALBANDIGER\_DAUERTRAEGER | stoerer | umgesetzt |
| SOLAR\_WECHSELRICHTER | stoerer | umgesetzt |
| DAEMMERUNGSSTOERER | stoerer | umgesetzt |
| ERHOEHTE\_STREUUNG | stoerer | umgesetzt |
| PEGELSPRUNG\_DAUERHAFT | stoerer | umgesetzt |
| BREITBAND\_EREIGNIS | stoerer | umgesetzt |
| BREITBAND\_NEIGUNG | stoerer | umgesetzt |
| PLATEAU\_KANTEN | stoerer | umgesetzt |
| BREITBANDIGE\_AUSSENDUNG | stoerer | umgesetzt |
| RAUSCHBUCKEL | stoerer | umgesetzt |
| NUTZSIGNAL\_FT8 | nutzsignal | geplant |
| NUTZSIGNAL\_CONTEST | nutzsignal | geplant |

Dazu kommen RASTERSTOERER (stoerer) und RUNDFUNK\_RASTER (nutzsignal), beide umgesetzt durch den Helfer raster (7i), EINGRIFF\_WIRKUNG (eingriff), umgesetzt durch den Helfer eingriffe (7j), sowie OBERWELLEN\_TAKTFREQUENZ (stoerer), umgesetzt durch den Helfer linien (7i). GESCHALTETER\_BREITBANDSTOERER prüft der Helfer aenderung. Die Kategorien ab WIEDERKEHRENDER\_STOERER prüfen die Muster-Helfer (7i, „Muster in den Messdaten“), BREITBANDIGE\_AUSSENDUNG und RAUSCHBUCKEL der Helfer bloecke (7i). BREITBANDIGE\_AUSSENDUNG hat die Art stoerer, weil sie in den Bändern stört, gilt aber nicht als Störer vor Ort (7k). Welcher Helfer eine Kategorie prüft, steht nur beim Helfer selbst (Tabelle in 7i); `python -m enams.helfer list` gibt die Zuordnung aus.

**Zusammenspiel**

- Erkennung: Jeder Helfer nennt seine Kategorien in `@helfer(…)`, sonst steht die Zuordnung nirgends. `erkenne()` in `enams/erkenner.py` lässt jeden Helfer, der mindestens eine umgesetzte Kategorie prüft, genau einmal laufen und ordnet seine Merkmale nach Kategorie. Welche Kategorien nicht prüfbar waren und warum, steht danach in `Kontext.nicht_geprueft`, was Helfer verworfen haben, in `Kontext.verworfen`.
- Konsistenz: `pruefe_katalog()` und ein Test stellen sicher, dass genau die als umgesetzt markierten Kategorien einen Helfer haben, kein Helfer eine Kategorie ohne Katalogeintrag prüft und Abgrenzungen auf vorhandene Kategorien zeigen. Beanspruchen zwei Helfer dieselbe Kategorie oder liefert einer ein Merkmal einer nicht angemeldeten Kategorie, bricht das Programm mit einem Fehler ab.
- Erfahrung: Vorkommen entstehen aus den Urteilen in der Prüfansicht (7n): Beurteilte Merkmale kommen als bestätigt oder verworfen in die Wissensdatenbank, ein erneutes Urteil legt sie nicht doppelt an. Nach jedem Bericht alle Vorkommen zu speichern, ist nicht umgesetzt (8b).
- KI: Das Sprachmodell erhält je vorkommender Kategorie die Katalogbeschreibung, die aktuellen Merkmale und die Historie, soweit vorhanden (Funktion `ki_eintraege()`), aber keine Rohdaten und keine Bericht-IDs.
- Pflege: Neue Kategorie als YAML-Datei mit Status geplant per Pull Request anlegen, Helfer schreiben (ein Modul in `enams/helfer/`, das von selbst gefunden wird) oder die Kategorie bei einem vorhandenen ergänzen, Muster in die synthetischen Tage des Ergebnisvergleichs aufnehmen (7i, entfällt, wenn KW 48 die Kategorie enthält), Status auf umgesetzt setzen; Tests erzwingen die Konsistenz.

Beispiel eines Eintrags: [keine_messdaten.yaml](../wissen/kategorien/keine_messdaten.yaml).

## 7i. Analyse-Helfer: versionierte Prüfprogramme ohne KI

Alles, was sich aus den Messdaten berechnen lässt, erledigen eigenständige Analyse-Helfer – rein analytisch, reproduzierbar und ohne KI. Die KI interpretiert nur deren Ergebnisse.

**Grundsätze**

- Jeder Helfer hat einen Namen und eine Version nach Semantic Versioning: MAJOR = Ergebnisse mit früheren Versionen nicht mehr vergleichbar, MINOR = neue Erkennung oder Kennzahl, PATCH = Korrektur ohne geänderte Ergebnisse auf den Testdaten. Ändert sich ein Regressionstest-Ergebnis oder die Referenz des Ergebnisvergleichs, muss die Version steigen. Für alle Versionsnummern (Programm, Berichtsvorlage, Störbild-Verfahren, Grundlagen, Helfer) gilt: Je Commit steigt jede Nummer höchstens einmal, gemessen am Stand des letzten Commits. Umfasst ein Commit mehrere Änderungen, bestimmt die gewichtigste die Stufe (z. B. eine neue Funktion und eine Korrektur: nur MINOR, 0.3.0 → 0.4.0). Weitere Änderungen vor dem Commit bleiben in derselben Version. Der pre-commit-Hook prüft das automatisch (3b). Was sich mit welcher Version geändert hat, steht im [CHANGELOG](../CHANGELOG.md).
- Ergebnisvergleich (`tests/test_ergebnisvergleich.py`): Bei jedem Testlauf werden alle Merkmale, Kennzahlen und Störbilder sowie der Umkehrtest der Eingriffe (Ergebnis und Zahl der Blöcke je Paar; 7j) mit einer versionierten Referenz verglichen (`tests/referenz/`) und Abweichungen mit altem und neuem Wert genannt. Ausgewertet werden KW 48 und zehn synthetische Tage für die Kategorien, die in KW 48 nicht vorkommen. Nach einer beabsichtigten Änderung schreibt `make referenz` die Referenz neu; im selben Commit zeigt ihr Diff, welche Ergebnisse sich geändert haben. Die Referenz hält den jeweiligen Stand fest, sie belegt nicht seine Richtigkeit.
- Jedes Merkmal trägt Name und Version des Helfers, der es erzeugt hat. Beides steht im Bericht in der Merkmalsliste („erkannt durch raster 0.9.0“), in Abschnitt 5 als Liste aller verwendeten Helfer mit Version und in der Wissensdatenbank bei jedem Vorkommen. So bleibt nachvollziehbar, welche Version zu welcher Aussage geführt hat.
- **Grundlagen (ab Programmversion 0.54.0):** Was alle Helfer gemeinsam nutzen, hat eine eigene Version (`GRUNDLAGEN_VERSION` in `enams/__init__.py`, Start 0.1.0) nach denselben Stufen.
  - Dazu gehören die Module, die Daten einlesen, gemeinsam rechnen oder Merkmale formulieren (`GRUNDLAGEN_DATEIEN` in `tools/versions_pruefung.py`), und die ergebnisrelevanten Werte, die nur in `config.default.json` stehen (`GRUNDLAGEN_WERTE`: `default_location`, `dcf77`, `findings`, `bands_khz`, `ft8_khz`, `raster.sources`, `report.bands`, `report.overview_block_khz`). Die Prüfung vergleicht diese Werte einzeln; ein neues Sprachmodell oder Logo verlangt also keine neue Version.
  - Nicht dazu gehören `konfig.py` (die verwendeten Werte stehen in Anhang A und im Protokoll), `zwischenspeicher.py` und Module nur für die Darstellung. `test_jedes_modul_der_auswertung_ist_zugeordnet` folgt den Importen der Auswertung und schlägt fehl, wenn ein Modul weder zugeordnet noch mit Grund ausgenommen ist.
  - **Grenze:** `analysiere` in `enams/bericht/erzeugen.py` ruft die Schritte nacheinander auf (Merkmale, Störbilder, Priorität) und ist nicht erfasst, weil dieselbe Datei den Bericht aufbaut. Eine Änderung dort zeigt der Ergebnisvergleich.
- Reichen die Daten für eine Prüfung nicht, meldet der Helfer das mit Grund (`NichtPruefbar`), statt eine leere Liste zu liefern (ab Programmversion 0.51.0).
- Abhängigkeiten haben eine Richtung (ab Programmversion 0.51.1): Helfer, Datenschicht und Bericht nutzen die Grundmodule (`zeitreihen`, `tagesauszug`, `merkmale` u. a.), nie umgekehrt. Ein Helfer importiert einen anderen nur, um dessen Ergebnis zu verwenden (dauertraeger die Kämme von raster). `tests/test_zeitreihen.py` prüft beides.
- Der Helfer liefert nur Werte, der Wortlaut steht in `enams/texte.py` (ab Programmversion 0.51.2). Je Art von Merkmal zählt dort eine Funktion die Punkte der Beschreibung einmal auf (`Punkt`: Punkt der Gliederung, Unterpunkte und, wo er abweicht, der Wortlaut im Fließtext). `beschreibung` macht daraus Gliederung und Fließtext. Ein geänderter Satz ändert damit keinen Helfer und keine Helferversion, und die gespeicherten Treffer der Kammsuche bleiben gültig.
- Angaben, nach denen mehrere Module entscheiden, sind feste Felder von `Merkmal` (ab Programmversion 0.51.2): `von_mhz`, `bis_mhz` und `bereiche` (Frequenzbereiche, abgeleitet nur in `Merkmal.frequenzbereiche`), `relevant`, `eigenstaendig`, `kaemme`, `doppelmeldung_zu`, `nicht_ausgewertet` und `nicht_erkannt`. Stehen sie versehentlich unter `kennzahlen`, bricht das Anlegen des Merkmals mit einem Fehler ab. `kennzahlen` enthält nur noch Messwerte, die höchstens Code für genau diese Kategorie auswertet, z. B. den Linienabstand eines Kamms. Protokoll, Wissensdatenbank, Kommandozeile und Sprachmodell bekommen beides zusammen unter den bisherigen Namen (`alle_kennzahlen`); frühere Protokolle bleiben lesbar (`Merkmal.aus_kennzahlen`). Ein neues festes Feld gehört ans Ende der Klasse und erscheint dann von selbst im Protokoll. `tests/test_texte.py` prüft beide Regeln.
- Jeder Helfer ist einzeln von der Kommandozeile aufrufbar und schreibt auf Wunsch ein JSON-Protokoll mit Programmversion, Helferversion, Parametern, Eingabedateien samt SHA-256, allen Merkmalen mit Kennzahlen, nicht prüfbaren Kategorien (`nicht_geprueft`) und Verworfenem (`verworfen`).
- Jeder Helfer bedient eine oder mehrere Kategorien des Wissenskatalogs (7h) und nennt sie als einzige Stelle; ein Test prüft, dass Helfer und Katalog zusammenpassen.
- **Schalter (ab Programmversion 0.63.0):** In den Bericht gehen nur Helfer ein, die in `analysis.helpers` eingeschaltet sind, und Störbilder (7k) nur mit `analysis.interference_patterns`. Am 2027-01-01 wurde beides vollständig abgeschaltet, weil zu viele Fehlalarme im Bericht standen. Die Helfer werden einzeln bewertet (7o) und danach wieder eingeschaltet. Eingeschaltet sind bisher luecken (ab 0.64.0) und dcf77 (ab 0.66.0).
  - Ein abgeschalteter Helfer läuft im Bericht nicht. Abschnitt 5 nennt alle abgeschalteten Teile, das Protokoll führt sie unter `abgeschaltet`. An den Stellen, an denen sonst „nichts erkannt“ stünde, steht „nicht ausgewertet“. Das Sprachmodell erhält dieselbe Angabe mit der Regel, daraus kein negatives Ergebnis zu machen.
  - Ein Helfer ohne Eintrag gilt als abgeschaltet, ein neuer muss also erst freigegeben werden. Fehlt der ganze Abschnitt `analysis`, laufen alle.
  - Ohne das Störbild-Verfahren stehen Störer-Merkmale nur im Protokoll. Den Umkehrtest der Eingriffe (7j) schaltet der Helfer eingriffe mit ab.
  - `python -m enams.helfer` und die Bewertung rufen auch abgeschaltete Helfer auf. Die Tests und die Abbildungen dieses Dokuments verwenden alle Helfer.
- 1.0.0 bekommt ein Helfer erst, wenn er in der Bewertung (7o) als reif gilt; stand er noch unter 1.0.0, steigt er damit auf 1.0.0. Seine Ergebnisse sind dann an echten Messdaten geprüft, möglichst gegen eine unabhängige Referenz (z. B. Messdaten auf enams.de, Abschaltprotokoll der PTB, Eingriffsprotokoll), und als plausibel bestätigt. Ein Einsatz genügt, wenn er die Fälle des Helfers abdeckt. Eine neue Helferversion mit geänderten Ergebnissen öffnet den Punkt wieder. Bisher gilt das für dcf77.

Die aktuelle Version jedes Helfers zeigt `python -m enams.helfer list`, die früheren stehen im [CHANGELOG](../CHANGELOG.md).

| Helfer       | Kategorien                                                                      | Prüft                                                                                                                                                                                                                                                                                                      |
| ------------ | ------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| luecken      | KEINE\_MESSDATEN, NOCH\_NICHT\_ABGERUFEN, SYSTEMATISCHE\_LUECKE                 | fehlende Messzeitpunkte im Raster, einzeln und als Tagesmuster; getrennt davon, was beim Abruf noch nicht gemessen war                                                                                                                                                                                     |
| dcf77        | GERAETEFEHLER\_PEGELEINBRUCH, REFERENZSENDER\_AUS                               | DCF77-Träger, Rauschen daneben                                                                                                                                                                                                                                                                             |
| zeitversatz  | ZEITVERSATZ\_MSTART                                                             | Versatz M\_Start gegen M\_Times, Sprünge                                                                                                                                                                                                                                                                   |
| kalibrierung | KALIBRIERABWEICHUNG                                                             | Datenbank gegen CSV für dieselben Messzeitpunkte                                                                                                                                                                                                                                                           |
| standort     | STANDORT\_UNBEKANNT                                                             | Koordinaten für Sonnenstand und Wetter vorhanden                                                                                                                                                                                                                                                           |
| raster       | RASTERSTOERER, RUNDFUNK\_RASTER                                                 | Linien in regelmäßigem Frequenzabstand (Kammspektrum)                                                                                                                                                                                                                                                      |
| eingriffe    | EINGRIFF\_WIRKUNG                                                               | Umkehrtest: Pegeländerung bei einem protokollierten Eingriff vor Ort und Umkehr beim Gegenvorgang, verglichen mit anderen Tagen (7j), ohne eigenen Funkbetrieb; dazu Störer-Merkmale, die zeitgleich beginnen oder enden                                                                                   |
| aenderung    | GESCHALTETER\_BREITBANDSTOERER                                                  | Scharfe Pegelsprünge je Band, gepaart zu Ein- und Ausschaltvorgängen, bestätigt durch das Rauschen neben dem Band; einzelne Flanke bei offenem Beginn oder Ende                                                                                                                                            |
| linien       | OBERWELLEN\_TAKTFREQUENZ                                                        | Gemeinsam schaltende Linien im Langwellenbereich (66–200 kHz), ihre Grundfrequenz, soweit belegt, und ihr Nachweis in den Bändern über Kamm oder gleichzeitig schaltenden Rauschboden                                                                                                                      |
| tagesgang    | SOLAR\_WECHSELRICHTER, DAEMMERUNGSSTOERER, WIEDERKEHRENDER\_STOERER             | Tagesprofil je Band: folgt der Sonne, Dämmerung zu Dämmerung, feste Uhrzeiten (auch über Mitternacht)                                                                                                                                                                                                      |
| streuung     | ERHOEHTE\_STREUUNG                                                              | Kurzzeitschwankung von Messung zu Messung je Band, für ganze Tage und Abschnitte von 8 h, verglichen mit denselben Uhrzeiten der anderen Tage; Zeitbereich bei Tagen von der ersten bis zur letzten Messung, bei Abschnitten der unruhige Teil; auf Bändern bis 10 MHz fast nur nachts: `relevant` = False |
| sprung       | PEGELSPRUNG\_DAUERHAFT                                                          | Dauerhafte Pegelstufe ab einem Zeitpunkt je Band, bestätigt durch das Rauschen neben dem Band; Zeitbereich ist die Zeit mit dem höheren Pegel                                                                                                                                                              |
| breitband    | KURZER\_BREITBANDIMPULS, BREITBAND\_EREIGNIS, BREITBAND\_NEIGUNG                | Breitbandanteil je Messung über den gesamten Messbereich, Ereignisform, Neigung, Gewitter in der Umgebung                                                                                                                                                                                                  |
| kanten       | PLATEAU\_KANTEN                                                                 | Scharfe Kanten, Plateaus und Notches an Amateurfunkbändern im Rauschboden; Zeitbereich sind die ausgewerteten Tage                                                                                                                                                                                         |
| bloecke      | BREITBANDIGE\_AUSSENDUNG, RAUSCHBUCKEL                                          | Breite, glatte Blöcke für Minuten bis Stunden in den Bändern ab 5 MHz (vermutlich Überhorizontradar); fester Bereich mit dauerhaft höherem Rauschboden                                                                                                                                                     |
| dauertraeger | SCHMALBANDIGER\_DAUERTRAEGER                                                    | Schmale Linien über lange Zeit auf derselben Frequenz, geprüft gegen die Frequenzliste und die Kämme des Helfers raster                                                                                                                                                                                    |

**Parameter und Frequenzen (ab Programmversion 0.53.0)**

- **Eine Quelle je Wert:** Die Voreinstellung eines Helfers steht in seinem `STANDARD`. `config.default.json` zeigt dieselben Werte; `test_default_datei_zeigt_jede_voreinstellung` vergleicht beide vollständig. Dasselbe gilt für `interference_patterns`, `review`, `cache` und die Datenquellen. Werte ohne Voreinstellung im Code stehen nur in `config.default.json`, z. B. `bands_khz`, `ft8_khz`, `dcf77`, `findings` und `raster.sources`.
- **Eine Stelle zum Mischen:** `konfig.abschnitt` legt über die Voreinstellung den Abschnitt der Konfiguration und darüber die Werte des Aufrufs. Unbekannte Schlüssel der Konfiguration lässt es weg. Ein Helfer meldet seinen `STANDARD` in `@helfer(…)` an und bekommt die fertigen Parameter als zweites Argument (`pruefe(k, p)`). Andere Stellen holen sie mit `helfer.parameter(cfg, name)`.
- **Bekannte Frequenzen** stehen nur in `wissen/frequenzliste.yaml`: Rundfunkbänder, Sender im Langwellenbereich, Einträge zur Bewertung der Linien und feste Kanalraster. Eine eigene Liste braucht alle drei Abschnitte (leer: `[]`) und wird mit `knowledge.frequency_list` gewählt. Die entfallenen Schlüssel `raster.known`, `linien.known_khz` und `broadcast_khz` wirken in einer lokalen Datei nicht mehr, und beim Laden erscheint ein Hinweis.
- **Nachvollziehbarkeit:** Protokoll des Berichts und JSON der Helfer nennen Datei, Version und SHA-256 der Frequenzliste.
- **Konstanten im Code** bleiben nur reine Rechengrößen, z. B. `GIPFEL_BIN` in linien.
- **Namen in Beschreibungen:** Kommentare, Docstrings und Katalogtexte nennen Parameter so, wie sie in der Konfiguration heißen. Zwei Tests in `tests/test_konfig.py` prüfen das für Namen mit Unterstrich; einzelne Wörter wie `window` oder `hours` lassen sich nicht von gewöhnlichem Text unterscheiden.

**Helfer „raster“: Störer im Frequenzraster**

Viele Störquellen erzeugen Linien im festen Abstand, etwa alle 20 kHz als Oberwellen eines Schaltnetzteil-Takts. Der Abstand hängt von der Quelle ab und wird deshalb nicht vorgegeben, sondern aus den Daten bestimmt.

Seit 0.9.0 sucht der Helfer in Stundenmitteln statt in einzelnen Messungen. Darin ist das Rauschen so klein, dass ein Verfahren für schmale und breite Linien genügt, mehrere Kämme je Fenster auffallen und auch schwache Kämme mit 2 bis 5 dB sicher sind. Die frühere Suche mit zwei Durchläufen, Phasenkohärenz und Regeln für Teiler und Vielfache entfällt ([CHANGELOG](../CHANGELOG.md), „raster“).

Der Helfer liest die Tagesdateien selbst und durchsucht den ganzen Messbereich, nicht nur die Bänder des Berichts: Ein Kamm mit 61 kHz Abstand hat im 20-m-Band nur 6 Linien, von 12 bis 31 MHz aber mehrere hundert. Die Tage laufen parallel (`raster.workers`, 0 = Anzahl Prozessorkerne). Ruft man ihn mit Spektren einzelner Bänder auf (Kommandozeile mit `--range`, Tests), sucht er nur darin.

*Suche je Stunde (UTC)*

1. Stundenmittel: Median der mindestens vier Messungen, minus Rauschboden (gleitender Median über 120 kHz, `raster.floor_khz`).
2. Bekannte Kanalraster aus der Frequenzliste (Lang- und Mittelwelle 9 kHz, Kurzwellenrundfunk 5 kHz, CB-Funk 10 kHz): Träger ab 6 dB (`raster.threshold_db`) auf ihren Kanälen kommen aus der Suche. Ab 8 Kanälen (`raster.min_teeth`) ergeben sie das Merkmal RUNDFUNK\_RASTER. Der Rest des Rundfunkbands bleibt in der Suche, sonst fehlten Kämme, die darüber hinweglaufen.
3. Suchfenster von 0,5, 2 und 8 MHz Breite (`raster.window_khz`), um die halbe Breite versetzt. Jedes sucht Abstände von 1/60 bis 1/10 seiner Breite, ab 8 kHz (`raster.min_khz`). Den Abstand zeigt das Spektrum des Spektrums: Ein Kamm hat darin Spitzen bei allen Vielfachen von 1/Abstand. Der H-Test aus der Pulsarsuche ([de Jager u. a. 1989](https://ui.adsabs.harvard.edu/abs/1989A%26A...221..180D)) summiert so viele davon, wie sich lohnen, viele bei schmalen und wenige bei breiten Linien. Ab 100 (`raster.threshold_h`) ist ein Abstand ein Kandidat, der mit dem höchsten Wert zuerst.
   - *Suchbereich:* Bis 0.8.1 endete er bei 200 kHz. Ein Kamm mit 239,08 kHz Abstand erschien deshalb in KW 47 bis 50 (Station 332) als 119,5, 79,7, 47,8 kHz und weitere Bruchteile.
   - *Fensterbreite:* In einem viel breiteren Fenster zerfällt ein Kamm, dessen Linien in Gruppen liegen, in Scheinabstände. Der Kamm auf 80 m bei DR4W erschien so mit 19,64 und 20,39 statt 20,0 kHz.
4. Über einen Kandidaten entscheiden seine Linien: Der dichteste Abschnitt seiner Plätze muss mindestens 8 Linien enthalten, die im Mittel über ihre Breite 2 dB über dem Rauschboden liegen (`raster.min_height_db`).
5. Es gilt der kleinste Abstand, bei dem auch die Mehrheit der Plätze dazwischen erhöht ist. Gefundene Linien sind erklärt und zählen in dieser Stunde nicht mehr mit; danach sucht der Helfer weiter, bis kein Kandidat mehr besteht. Über den Rand des Fensters folgt er dem Kamm, bis zwei Plätze hintereinander leer sind.
   - *Warum die Mehrheit:* Bei schwachen Kämmen und breiten Linien hat manchmal der doppelte Abstand den höheren Wert. Von 200 künstlichen Kämmen erschienen ohne diese Regel 17 ganz oder zeitweise mit einem Vielfachen, mit ihr 7, alle mit 15,7 kHz Abstand und neben dem wahren Wert. In den sieben Zeiträumen unten ändert sie wenig.
6. Zeit auf 10 Minuten genau: Der Kamm ist in den Messungen da, in denen seine Linien mindestens halb so hoch sind wie in dieser Stunde üblich, bis zu eine Stunde über die eigene Stunde hinaus.

*Zusammenfassen*

7. Treffer sind ein Kamm, wenn ihr Abstand auf 0,5 % (`raster.tolerance_spacing`) oder die Messgenauigkeit (Linienbreite / (Plätze · Abstand)) übereinstimmt und ihre Frequenzbereiche höchstens 1,5 MHz auseinanderliegen (`raster.max_gap_khz`), weiter entfernte nur bei sehr genauem Abstand. Vielfache gehören dazu, wenn ihr Verhältnis sehr genau ganzzahlig ist oder die Mehrheit der Linien auf dem anderen Kamm liegt. Ein Kamm braucht zwei Stunden (`raster.min_hours`), sonst gilt er als Zufall. Gemeldet wird der Abstand aus den meisten Stunden.
8. Zeitbereiche: Treffer mit höchstens drei Messschritten Abstand. Läuft der Kamm vor und nach einer Zeit mit eigenem Funkbetrieb (7j), gilt er als durchgehend; die nicht bewerteten Messungen stehen im festen Feld `nicht_ausgewertet` und zählen nicht zur Dauer.
9. Pausen (ab 0.8.0): In einer Lücke zwischen zwei Treffern war der Störer aus, oder die Suche hat ihn nur nicht erkannt. Das unterscheidet die Höhe seiner bekannten Linien (`enams/linienhoehe.py`, 7b): je Amateurfunkband mit mindestens drei sichtbaren Linien der Median, über drei Messungen geglättet, im Verhältnis zum üblichen Wert.
   - *Noch da:* In jedem dieser Bänder liegt der Wert mindestens bei der Hälfte. Zwei Zeitbereiche, zwischen denen das für alle bis auf höchstens zwei Messungen gilt, werden zu einem. Die Zeiten dazwischen stehen im festen Feld `nicht_erkannt`. Dauer, Erhöhung und Gruppen der Störbilder rechnen weiter nur mit den Messungen, in denen der Kamm erkannt ist (7k).
     - Verworfen: diese Zeiten auch als aktiv zu werten. Schwache Kämme wären dann fast immer aktiv, ihr Ruhepegel käme von anderen Tagen, und jede fremde Änderung des Rauschbodens ergäbe eine hohe Priorität.
   - *Pause:* In mindestens zwei Bändern gleichzeitig liegt der Wert mindestens drei Messungen lang unter der Hälfte. Dann zählt ein Treffer nur, wenn er in mindestens so vielen Bändern Linien hat, wie fehlen. Sonst stammt er von einem anderen Gerät derselben Bauart, das dasselbe Raster hat: Bei DR4W war der Ethernet-Kamm am 27.12.2026 von 12:50 bis 14:30 UTC aus; ein zweiter, schwacher Kamm hatte in dieser Zeit nur auf 10 m Linien.
     - Bei einem driftenden Kamm sinkt die Höhe an festen Frequenzen, ohne dass er fehlt. In KW 49 und 50 hat der Kamm mit 77 kHz in solchen Zeiten in drei Bändern Linien, zwei fehlen; seine Treffer zählen also.
   - *Verdeckte Linien (0.8.1):* Linien, die eine breitbandige Aussendung verdeckt (Helfer bloecke), bleiben in dieser Messung außer Betracht. Sind weniger als drei übrig, sagt das Band für diese Messung nichts aus.
   - *Grenzen:* Kämme mit weniger als drei sichtbaren Linien je Band behalten ihre Lücken. Die Legende der Diagramme nennt eine Lücke deshalb „nicht erkannt“ und nicht „aus“. Gemessen wird nur in den Bändern des Berichts; mit wenigen Bändern fehlen Linien für den Vergleich.

*Beschreiben*

10. Relevanz: Ein Rasterstörer betrifft die Amateurfunkbänder (alle aus `bands_khz`, auch nicht für den Bericht ausgewählte), in denen der Kamm in mindestens zwei Stunden und 5 % seiner Stunden (`raster.reference_min_fraction`) eine Linie hat; einzelne falsch zugeordnete Linien ergäben sonst ein weiteres Band. Seine Frequenzbereiche (`bereiche`) sind die Schnitte mit diesen Bändern; danach richten sich Marken in den Diagrammen, Störbilder und Priorität. Ohne ein solches Band wird er mit Schweregrad info und dem Zusatz „außerhalb der Amateurfunkbänder, nicht relevant“ gemeldet (`relevant` = false); er bildet kein Störbild und steht nur im Protokoll (7f).
11. Drift (ab 0.9.0): Die Linien werden von Stunde zu Stunde verfolgt. Alle Oberwellen eines Takts wandern um denselben Anteil, das macht die Messung viel genauer als der Abstand einer einzelnen Stunde. Kämme mit Quarztakt wandern höchstens um 0,04 %. Ab 0,2 % (`raster.drift_min_percent`) nennt der Text die Drift als Hinweis auf einen freilaufenden Schaltregler.
    - *Außentemperatur:* Liegen Wetterdaten vor, vergleicht der Helfer die Drift mit der Temperatur (Rangkorrelation nach Spearman, je zusammenhängender Zeit). Im Text steht sie ab einem Betrag von 0,8 (`raster.temperature_min_correlation`) und nur, wenn sie mit den Temperaturen aller anderen Tage kleiner ist, denn einen Tagesgang hat vieles. Mit dem Wetter anderer Tage oder Stationen erreichten 13 von 70 Vergleichen 0,7; beide Bedingungen zusammen erfüllt einer von rund 83.
    - *Beispiel:* Der Kamm auf 80 m bei DR4W (20,05 kHz) wandert vom 14. bis 27.12.2026 um bis zu 0,34 %, Rangkorrelation mit der Außentemperatur −0,90. Der Abstand wird kleiner, wenn es wärmer wird. Die Drift am 17.12. ab etwa 09:30 UTC ist ein Teil davon.
    - *Grenze:* Gemessen wird nur, solange der Kamm ohne größere Lücke zu sehen ist (höchstens drei Stunden). Verschwindet er nachts, zählt die Drift zwischen den Tagen nicht mit, der Wert ist eine Untergrenze.
12. Linien und Lage: `linien_mhz` enthält die beobachteten Linien in den betroffenen Amateurfunkbändern, für die Striche in den Wasserfällen (7b) und für die Pausen (Schritt 9). Linien aus Abstand und Versatz zu berechnen wäre zu ungenau: Beim 61-kHz-Kamm ergibt das bei 14 MHz rund ±28 kHz.
    - *Bezugslinie:* Der Helfer passt f = f_ref + n·d an die beobachteten Linien aller Bereiche an. Kennzahlen: `bezugslinie_khz` (angepasste Linie in der Mitte), `bezugslinie_streuung_khz` (Effektivwert der Abweichung der Linien vom Raster) und `abstand_genau_khz`. Sie fehlen, wenn die Linien kein festes Raster bilden (Zufall höchstens 10⁻⁴, `raster.max_chance_probability`). Beim Vergleich ist der Frequenzfehler der Station zu beachten (rund 0,4 kHz bei 28 MHz, 8a).
    - *Driftender Kamm:* Er hat keine feste Lage. Seine Linien stehen je Tag in `je_tag`, aus der Stunde mit den meisten.
    - *Bekannte Störquellen:* `raster.sources` enthält Quellen mit festem Raster (`name`, `spacing_khz`, `offset_khz`, `tolerance_khz`, `tolerance_ppm`, `min_share`). Liegen mindestens 75 % der Linien innerhalb der Toleranz auf dem Raster und ist das nicht durch Zufall zu erklären, nennt das Merkmal die Quelle, z. B. „passt zu 100-Mbit-Ethernet (160 von 185 Linien)“, Kennzahl `quelle`. Eingetragen ist 100-Mbit-Ethernet: ungerade Vielfache von 125 MHz/2047/4 = 15,266 kHz, Toleranz 0,5 kHz und 60 ppm. Es zählt die absolute Lage; ein Kamm mit gleichem Abstand an anderer Lage passt nicht. Der Hinweis nennt die Art der Quelle, kein bestimmtes Gerät.

Kennzahlen je Merkmal: Abstand in kHz (Median, kleinster und größter Wert), erste und letzte Linie, Anzahl der Linien je Stunde (`zaehne_median`), ihre Breite (`breite_khz`) und Höhe über dem Rauschboden (`anhebung_db`), Anteil der belegten Plätze (`besetzung`), Wert des H-Tests (`h`), Messungen, Stunden, Tage und Zeitbereiche, `baender` (Band → Stunden), `drift_prozent`, `temperatur_korrelation` und bei Bedarf `messungen_nicht_erkannt` (Schritt 9). Dazu kommt `je_tag`: für jeden Tag Stunden, Abstand und Höhe, damit sich der Verlauf ohne neue Rechnung ablesen lässt.

Geprüft an sieben Zeiträumen (Station 331 KW 47 und 48, Station 332 KW 47 bis 50 und 14. bis 27.12.2026, zusammen 55 Tage):

- *Fehlalarme:* Auf einer verbogenen Frequenzachse kann es keinen Kamm geben. Dort findet dieselbe Suche 191 statt 17.250 Treffer, also 3 bis 4 statt rund 310 je Tag. In den Amateurfunkbändern bleiben 0 bis 3 Kämme je Zeitraum, fast alle davon verbogene echte.
- *Wahre Kämme:* Der Ethernet-Kamm bei DR4W fehlt genau in den beiden bekannten Abschaltungen (24.12. 09:00 bis 10:00 und 27.12.2026 12:50 bis 14:30 UTC). Der Kamm auf 80 m ist an jedem Tag da, am 23.12. nur bis 06:40 UTC. Auf der Mittelwelle findet der Helfer nachts ohne Vorwissen das europäische Kanalraster von 9,000 kHz (30.11.2026).
- *Zahl der Kämme in Amateurfunkbändern:*

| Zeitraum             | 0.8.1 | 0.9.0 |
| -------------------- | ----: | ----: |
| Station 331, KW 47   |     6 |     7 |
| Station 331, KW 48   |     5 |     8 |
| Station 332, KW 47   |    24 |    21 |
| Station 332, KW 48   |    27 |    23 |
| Station 332, KW 49   |    36 |    19 |
| Station 332, KW 50   |    24 |    23 |
| DR4W, 14. bis 27.12. |    11 |    12 |

- *Rechenzeit:* je Tag rund 11 statt 43 Sekunden eines Prozessorkerns.
- *Grenzen:* Kämme, die kürzer als etwa 40 Minuten laufen, findet er nicht. Ein Kamm mit weniger als 8 kHz Abstand erscheint, wenn überhaupt, als mehrere Kämme mit Vielfachen davon: In KW 48 stehen am 26.11. ab 19:10 UTC auf 10 m 10,58, 13,22, 26,47 und 29,10 kHz, alles Vielfache von 2,65 kHz. Zerfällt ein Abstand durch Drift um mehr als 0,5 % in mehrere Merkmale, verbindet sie erst das Störbild (7k). Die Schwellen sind an denselben sieben Zeiträumen eingestellt, an denen sie geprüft sind; eine Bestätigung an neuen Wochen steht aus (8a, V01).

Zwischenspeicher (ab 0.5.0, Programmversion 0.21.0): Die Treffer je Tagesdatei (Schritte 1 bis 6 über den ganzen Messbereich) speichert der Helfer in `daten/cache/raster/` (`enams/zwischenspeicher.py`; Konfiguration `cache.enabled`, Default an, und `cache.directory`, Default `daten/cache` relativ zum Projektordner, im Container `/app/daten/cache`). Ein Eintrag je Tagesdatei, gzip-komprimiertes JSON, Name `<Tagesdatei>_<Schlüssel>.json.gz`. Der Schlüssel enthält die SHA-256 der Tagesdatei und ihrer Ergänzung (4a; erst ab 0.7.2), die SHA-256 der Quelltexte von `raster.py` und der Einleseroutine (`quellen/csv_dateien.py`) sowie die Parameter (ohne `workers`) und die bekannten Raster. Damit greift kein veraltetes Ergebnis: Eine nachgeladene oder ergänzte Tagesdatei, eine Codeänderung (auch ohne neue Versionsnummer) oder andere Parameter ergeben einen neuen Schlüssel. Der Hauptprozess liest zuerst die vorhandenen Einträge; nur fehlende Tage gehen an die parallelen Prozesse. Beim Schreiben entfallen ältere Einträge derselben Tagesdatei. Schlägt das Schreiben fehl (z. B. Ordner schreibgeschützt), rechnet der Helfer ohne Speicher weiter. Der Ordner darf jederzeit gelöscht werden. Die Merkmale sind mit und ohne Speicher gleich (geprüft auf KW 48). Die Tests lesen die Tagesdateien ohne Ergänzung und nutzen den eigenen Ordner `daten/cache/tests/`, damit sich ihre Einträge und die des Programms nicht verdrängen.

**Helfer „aenderung“: geschaltete Breitbandstörer**

Ein Gerät, das ein- und ausgeschaltet wird, hebt den Rauschboden eines oder mehrerer Bänder schlagartig an und senkt ihn später ebenso schlagartig wieder ab; im Wasserfall erscheint ein Rechteck. Ausbreitung ändert sich dagegen allmählich. Der Raster-Helfer sieht solche Störer nicht, weil er Linien innerhalb einer Messung sucht und keine Änderungen über die Zeit.

1. Pegel je Messung und Band = Median über alle Bins (robust gegen einzelne Signale).
2. Kanten: Median der 3 Messungen nach einem Zeitpunkt minus Median der 3 davor (`aenderung.window`). Kandidat ab 3 dB (`aenderung.threshold_db`), wenn beide Fenster lückenlos sind und der größte Einzelschritt mindestens 40 % des Sprungs ausmacht (`aenderung.min_steepness`). Die Kante liegt beim größten Einzelschritt.
3. Ereignis = Anstieg und der nächste Abfall, nach dem der Pegel wieder beim Ausgangswert liegt (Abweichung höchstens 1,5 dB oder 30 % des Anstiegs). Dauer mindestens 3 Messungen und höchstens 24 Stunden (`aenderung.max_duration_h`; bis 0.2.0 12 Stunden). Was länger anhält, ist Sache des Helfers sprung (dauerhafte Stufe ab 24 h). Dazwischen liegt der Pegel im Median mindestens 3 dB über dem Ausgangswert, und mindestens 80 % der Messungen liegen über der halben Sprunghöhe (`aenderung.min_plateau`). So bleiben einzelne Spitzen in unruhigen Phasen außen vor. Ab 0.4.0 müssen Anstieg und Abfall im selben lückenlosen Abschnitt liegen; ein Abfall nach einer Datenlücke oder nach mehr als 24 Stunden zählt nicht als Gegenstück und verdeckt kein offenes Ereignis.
3a. Offene Ereignisse (ab 0.2.0): Ein Anstieg ohne passenden Abfall, nach dem der Pegel bis zum Ende des lückenlosen Abschnitts oben bleibt, ist ein Ereignis mit offenem Ende; der Abschnitt endet mit den Daten, an einer Datenlücke (mehr als 1,5 Messschritte) oder an einer Messung ohne Pegel. Umgekehrt ist ein Abfall ohne Anstieg seit Beginn des Abschnitts ein Ereignis mit offenem Beginn. Es gelten Mindestdauer, Anhebung und Plateau aus Schritt 3, die Höchstdauer nicht, weil die Dauer unbekannt ist. Nicht offen ist ein Ereignis, wenn im Abschnitt eine Gegenflanke von mindestens der halben Sprunghöhe liegt, wenn die Flanke nur zum Pegel vor einer Gegenflanke zurückführt (Einbruch; ab 0.4.0 höchstens 24 Stunden auseinander, ab 0.4.7 in beiden Richtungen nur mit einer Gegenflanke, die zu keinem anderen Ereignis gehört) oder wenn der Pegel ohne Störer unter dem üblichen Rauschboden liegt (10-%-Quantil des Bandpegels minus Rückkehr-Toleranz, `aenderung.open_floor_quantile`; ein Abfall weit darunter ist ein Gerätefehler). Text und Kennzahlen nennen `ende_offen` bzw. `beginn_offen` mit Grund (Ende bzw. Beginn der Daten, Datenlücke oder ab 0.3.3 eigener Funkbetrieb); das Differenzspektrum vergleicht dann nur mit der beobachteten Seite.
3b. Allmählicher Rückgang (ab 0.4.0): Liegt der Pegel am offenen Rand mindestens drei Messungen lang unter der halben Anhebung (gleitender Median über drei Messungen), ist die Rückkehr beobachtet, nur ohne scharfe Kante. Das Ereignis endet dann nach der letzten Messung über der halben Anhebung; Text „geht danach allmählich zurück“, Kennzahl `ende_allmaehlich`. Spiegelbildlich gilt das für den Beginn (`beginn_allmaehlich`). Weil die Dauer bekannt ist, gilt die Höchstdauer. Welche Anstiege als Ereignis zählen, ändert sich dadurch nicht: Das Plateau wird weiter bis zum Rand geprüft.
4. Ereignisse mehrerer Bänder mit gleichen Schaltzeiten (± 2 Messschritte) und gleicher Art (geschlossen, Ende offen, Beginn offen) werden ein Merkmal.
4a. Nachbarvergleich (ab 0.4.0): Ein Breitbandstörer endet nicht an der Bandgrenze, Amateurfunkverkehr oder ein breites Funksignal im Band dagegen schon. Je Messung wird das Rauschen unter und über dem Band bestimmt: 10 kHz Abstand (`aenderung.beside_gap_khz`), Breite wie das Band, mindestens 150 kHz (`aenderung.beside_width_khz`), je Block von 10 kHz (`aenderung.beside_block_khz`) das untere Quartil der Bins, davon der Median. Während des Ereignisses muss es im Mittel beider Seiten um mindestens 25 % des Anstiegs im Band steigen (`aenderung.beside_min_fraction`). Bei Ereignissen in mehreren Bändern genügt ein Band. Fehlen Daten neben einem Band, wird das Ereignis ohne diese Prüfung gemeldet. Dieselben Pegel neben dem Band nutzt der Helfer sprung. Ein verworfenes Ereignis steht ab 0.4.2 im Protokoll (`verworfen`).
5. Differenzspektrum je Band (während minus davor und danach): Hat es eine deutliche Periode (Maximum der Autokorrelation ≥ 0,4 über mindestens 8 Perioden), steckt im Störer ein Kammspektrum; die Periode steht in Kennzahlen und Text. Ab 0.4.0 muss sich das Maximum um mindestens 0,2 von seiner Umgebung abheben (`aenderung.min_period_prominence`). Bis 0.3.3 zählte auch der abfallende Rand der Autokorrelation an der unteren Suchgrenze von 2 kHz; Perioden um 2,1 kHz in älteren Berichten sind deshalb keine Kämme.

Kennzahlen: Bereiche mit Anstieg im Band und daneben (und Periode), größter Anstieg, Frequenzumfang, Dauer, Wochentag, Messungen.

Ergebnis auf KW 48 (Bänder 160–10 m): 11 Merkmale. Darunter sind die Katalogbeispiele 80 m 23.11. 17:50–21:30 und 24.11. 18:20–21:10 sowie 80 m 26.11. 10:20–11:30. Dazu kommt das Ereignis 29.11. 14:50–16:30 gleichzeitig in 160, 80, 60, 30, 17 und 15 m mit bis zu 19 dB. Abends schaltet auf 80 m und 40 m häufig etwas für 1–3 Stunden. Weil die Schaltzeiten zwischen den Bändern um mehr als 20 Minuten abweichen, bleiben das getrennte Merkmale.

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

Ergebnis auf KW 48: 3 Merkmale. Das wichtigste ist eine Quelle mit 15,98 kHz Takt (Oberwellen bei 79,9 und 95,8 kHz) am 25.11. 15:50–16:40, am 26.11. 11:10–14:10 und am 29.11. 10:50–13:40 und 14:20–17:10. Die beiden Linien allein belegen den Takt nicht (Zufallswahrscheinlichkeit 6 %), gesichert ist er durch den Kamm im 160-m-Band am 26.11. und 29.11. Es ist derselbe Kamm, den der Helfer raster mit 15,97 kHz findet (Version 0.3.0 am 29.11. im 160-m-Band, 0.7.3 am 26.11. 13:40–14:10 im ganzen Messbereich); der Bericht verknüpft beide seit Programmversion 0.50.0 als Doppelmeldung (7k). Die Quelle hebt an diesen Tagen auch den DCF77-Pegel in 9,15 kHz Bandbreite an (80 kHz liegt in diesem Fenster, 7e). Dazu kommen zwei Quellen ohne Nachweis in den Bändern: eine mit 5,32 kHz am 23. und 24.11. morgens, gesichert durch sechs Linien, und zwei Linien bei 90,1 und 120,0 kHz am 23.11. 08:20–15:20 mit der möglichen Grundfrequenz 30,02 kHz (10 %).

Ergebnis 0.3.0 je Kalenderwoche auf allen Einsätzen (Station 332 in Kronach, Bayreuth und bei DR4W, Station 331; 13.11.–24.12.2026): 32 statt 36 Merkmale, die Grundfrequenz ist bei 8 gesichert, bei 15 möglich und bei 9 unklar. Bis 0.2.2 stand sie bei allen 36.

- **Eine Quelle statt zwei:** Station 331 meldete am 15.11. 15,64 kHz und am 16.11. mit nur zwei der vier Linien das Dreifache, 46,91 kHz. Über den ganzen Einsatz ist es jetzt ein Merkmal mit 15,63 kHz, gesichert durch die Lage der Linien und den Kamm in 80 m.
- **06.12. ab 15:10 UTC:** Zwei Linien (153,8 und 160,0 kHz) schalten, und mit ihnen der Rauschboden in 160 m (+17,1 dB), 80 m (+7,3 dB) und 40 m (+5,5 dB). Die bis 0.2.2 dazu genannten 6,40 kHz waren falsch. Nach der genauen Lage der Linien sind es 6,15 kHz, bis zum Morgen 6,17 kHz; diesen Abstand zeigt ab 20:20 UTC auch der Kamm im 160-m-Band. Beide Tage zusammen ausgewertet, nennt der Helfer keine Grundfrequenz, weil die Linien über Nacht um 1 bis 1,5 kHz wandern; der Gleichlauf bleibt.
- **16.11.:** Linien bei 80,0, 120,0 und 160,0 kHz (Takt 40,01 kHz) schalten dreimal, der Rauschboden von 160 bis 17 m nur beim ersten Mal (14:30–15:40, Ereignis des Helfers aenderung). Das gilt nicht mehr als Gleichlauf.

**Helfer „bloecke“: breitbandige Aussendungen und Rauschbuckel**

Auf 40 m und darüber erscheinen im Wasserfall gleichmäßig helle Rechtecke von 15 bis 30 kHz Breite, für Minuten bis Stunden, danach oft auf einer anderen Frequenz. Das passt zu Überhorizontradar. Kein Helfer fand sie: Sie heben weder das ganze Band an, noch bestehen sie aus Linien. Belegten sie einen großen Teil eines schmalen Bands, meldete aenderung einen Pegelanstieg und verwarf ihn als Funkbetrieb.

*Breitbandige Aussendung* (BREITBANDIGE\_AUSSENDUNG, `tagesauszug.tagesbloecke` und `aussendungen`):

1. Je Messung und Band, mit 60 kHz darüber und darunter, die Höhe jedes Bins über dem Rauschboden der Messung (unteres Quartil). Davon geht die übliche Höhe dieser Frequenz ab, die sie in 90 % des Tages überschreitet. So fallen dauernd aktive örtliche Quellen heraus, eine Aussendung über mehr als den halben Tag aber nicht.
2. Ein Block ist ein zusammenhängender Bereich, der überall mindestens 6 dB hoch (`edge_db`) und glatt ist: Die Bins schwanken um ihr gleitendes Mittel um weniger als 3,5 dB (`max_roughness_db`), bei Funkbetrieb um etwa 10 dB. Er ist mindestens 8 kHz breit (`min_width_khz`) und im Median mindestens 10 dB hoch (`min_height_db`). Funkbetrieb direkt daneben stört nicht.
3. Es zählen Folgen von mindestens drei Messungen (`min_measurements`), dazwischen darf eine fehlen. Gesucht wird erst ab 5 MHz (`start_khz`): Auf 160 m sah die andere Station keinen von 55 Blöcken gleichzeitig, dort sind sie örtlich; auf 80 m gab es keine.
4. Ein Merkmal je Band; die Störbilder führen alle Bänder zusammen, ohne Priorität (7k).

- *Die Quelle ist weit entfernt.* Vom 14.11. bis 02.12.2026 maßen die Stationen 331 (Kronach) und 332 (Bayreuth) zu denselben Zeiten. Auf 40 und 15 m sah jede 84 bis 98 % der Blöcke der anderen gleichzeitig auf überlappenden Frequenzen. Verschiebt man die Zeiten um ganze Tage, sind es 2 bis 3 %. Auf 30 m sah Station 332 nur ein Drittel der 85 Blöcke von Station 331, umgekehrt sah diese 96 %: Station 332 empfängt sie dort meist schwächer als 10 dB.
- *Schwellen:* Bestätigt sind 8 % der Blöcke mit 6 bis 8 dB Höhe, 54 % mit 12 bis 15 dB und 89 % ab 20 dB; 44 % der Blöcke in einer einzelnen Messung und 86 % in Folgen ab vier Messungen.
- *Ausblenden:* `kontext.aus_daten` ersetzt die Blöcke in den Spektren der Bänder durch fehlende Werte. Alle Helfer rechnen dort ohne sie, Diagramme und Median je Band zeigen sie weiter. raster und linien sind darauf eingerichtet (Schritt 9 bzw. 6). Die Kammsuche über den ganzen Messbereich und die Übersicht enthalten die Blöcke noch.
- *Grenzen:*
  - Überhorizontradar ist nicht nachgewiesen. Dafür müsste man die Wiederholrate der Impulse messen; die Daten enthalten nur einen Mittelwert je Messung.
  - Eine örtliche Quelle mit derselben Form ist mit einer Station nicht zu unterscheiden. Für die 14 Tage bei DR4W fehlt eine zweite Station.
  - An steilen Rändern ist die Schwankung hoch, ein Block mit solchen Rändern muss deshalb etwa 18 kHz breit sein. Es fehlen auch Blöcke, die fast den ganzen Tag dieselbe Frequenz belegen oder deren Bereich zum größten Teil von Funkbetrieb überlagert ist.

*Rauschbuckel* (RAUSCHBUCKEL): ein fester Bereich, in dem der Rauschboden fast immer höher liegt als daneben.

1. Rauschboden in Zellen von 4,9 kHz im Band und 400 kHz daneben (`tagesauszug.rauschzellen`: unteres Quartil der Bins, ohne Linien und Funkbetrieb), je Zelle der Median über das ruhigste Drittel der Messungen.
2. Ein Buckel liegt mindestens 1,5 dB über dem gleitenden Median der 500 kHz darum (`hump_db`), ist 30 bis 250 kHz breit (`hump_min_width_khz`, `hump_max_width_khz`) und berührt das Band.
3. Je Messung: Ragt der Buckel mit seiner üblichen Leistung weniger als 1 dB über das Rauschen daneben, ist er verdeckt und nicht zu beurteilen. Sonst ist er da, wenn mindestens die Hälfte davon übrig ist.
4. Er zählt, wenn er in mindestens 70 % der beurteilbaren Messungen da ist (`hump_min_presence`). Fehlt er mindestens eine Stunde, endet sein Zeitbereich. Verdeckte Zeiten stehen in `nicht_erkannt` und `nicht_ausgewertet`: Sie zählen weder als aktiv noch als ruhig.

- *Ergebnis bei DR4W:* 3,681–3,730 MHz (+2,3 dB, in 52 % der Messungen verdeckt) und 28,064–28,098 MHz (+4,4 dB). Beide fehlen am 27.12.2026 ab 12:40 bzw. 13:00 bis 14:40 bzw. 15:10 UTC, während der Eingriffe an der Netzwerkverbindung. Auf 10 m fehlt der Buckel auch an anderen Tagen bis zu fünf Stunden lang.
- *Grenze:* Alle Schwellen beruhen auf sieben Zeiträumen mit drei Buckeln und brauchen eine Bestätigung an anderen Einsätzen (8a, V18). Auf 20 m gibt es bei DR4W mehrere etwa 15 kHz breite Linien im Abstand von 80 kHz; sie sind schmaler und zählen nicht als Buckel.

**Kommandozeile**

Ab Programmversion 0.52.0 bekommt ein einzeln aufgerufener Helfer dieselben Eingaben wie im Bericht und findet dieselben Merkmale; nur Verweise auf Merkmale anderer Helfer fehlen. Bericht, Kommandozeile und Abbildungsskripte bauen den Kontext an einer Stelle (`enams/bericht/kontext.py`): `lade` aus Ordner, Zeitraum und Konfiguration, `aus_daten` aus schon geladenen Daten. Der Kontext verweist auf die geladenen Daten (`Kontext.daten`). Felder, die beide unverändert brauchen, stehen nur in der gemeinsamen Basisklasse `modell.Messzeitraum`.

- Gerätebuch: das neueste im Ordner der Tagesdateien oder `--equipment-log`. Standort und Grenzen des Einsatzes gelten wie im Bericht. Umfasst der Zeitraum mehrere Einsätze, bricht der Aufruf mit deren Liste ab, und `--deployment` wählt einen aus.
- Eingriffsprotokoll: aus der Konfiguration oder `--intervention-log`. Zeiten mit eigenem Funkbetrieb sind ausgeblendet.
- Netz und Gerätedatenbank nur auf Wunsch: `--fetch-weather` ruft Wetter und Gewitter ab, `--weather-file` und `--thunderstorm-file` lesen die Dateien eines Berichts, `--check-database` holt die Vergleichswerte für zeitversatz und kalibrierung. Ohne sie weichen tagesgang und breitband vom Bericht ab; die Zeile „Eingaben: …“ (Fehlerausgabe) und `ausfall` im JSON nennen, was fehlt.
- `--range` ersetzt die Bänder des Berichts. raster sucht dann nur in diesen Bereichen, sonst wie im Bericht im ganzen Messbereich der Tagesdateien.
- Im JSON stehen alle Eingabedateien, auch die Ergänzungen aus der Gerätedatenbank, und unter `parameter` jetzt auch `findings` und `eingriffe`. Bis 0.51.3 war `parameter.merkmale` immer leer, weil der Abschnitt anders heißt. Ab 0.53.0 nennt `frequenzliste` die verwendete Liste mit Version und Prüfsumme.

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
raster 0.9.0: 1 Merkmal(e), 1 Tag(e)
  1  RUNDFUNK_RASTER   info  Rundfunk Mittelwelle: Raster 9,000 kHz, 73 Linien, 0,531–1,602 MHz (124 Messungen an 1 Tag; 30.11. 00:00–08:50, 30.11. 12:10–00:00 UTC)
linien 0.3.5: 1 Merkmal(e), 1 Tag(e)
  1  OBERWELLEN_TAKTFREQUENZ  warnung  Linien im Langwellenbereich schalten gemeinsam (5. 79,9 kHz +18 dB, 6. 95,8 kHz +15 dB; 26.11. 11:10–14:10 UTC); Grundfrequenz 15,97 kHz, gesichert durch den Kamm im Band; Kamm nachweisbar in 1,81–2,00 MHz (26.11. 11:10–14:10)
```

**Muster in den Messdaten (Nachschlagewerk „Kurzwellen-Störungen in ENAMS-Messreihen“)**

Das Nachschlagewerk zur Klassifikation beschreibt elf Muster (M1–M11) und die Funktionen, mit denen sie sich aus den Messreihen berechnen lassen. Umgesetzt ist, was eine einzelne Station braucht, außer Wochengang und Wetterbezug. Muster, die mehrere ENAMS-Empfänger voraussetzen, bleiben außen vor.

| Muster | Inhalt | Helfer | Stand |
| --- | --- | --- | --- |
| M1 | Breitbandanhebung und Neigung des Rauschbodens gegen die Rural-Kurve (F1, F2) | breitband | umgesetzt |
| M2 | Schmalbandige Dauerträger (F3) | dauertraeger | umgesetzt |
| M3 | Kammspektren, Oberwellen einer Taktfrequenz | raster, linien, aenderung (Periode im Differenzspektrum) | umgesetzt |
| M4 | Plateaus, scharfe Kanten, Notches an Amateurfunkbändern (PLC, VDSL; F5) | kanten | umgesetzt |
| M5 | Tagesgang: Sonne, Dämmerung, feste Uhrzeiten (F6, F7) | tagesgang | umgesetzt |
| M6 | Wochengang (F8) | – | nicht umgesetzt (Helfer mit 0.57.0 gestrichen, [CHANGELOG](../CHANGELOG.md)) |
| M7 | Ereignisform: kurzer Impuls, scharf geschaltet oder allmählich | breitband (über den gesamten Messbereich), aenderung (je Band, gepaart) | umgesetzt |
| M8 | Erhöhte Streuung (F9) | streuung | umgesetzt |
| M9 | Wetterbezug | – | nicht umgesetzt (Helfer mit 0.57.0 gestrichen, [CHANGELOG](../CHANGELOG.md)) |
| M10 | Vergleich mehrerer Stationen | – | ausgenommen (mehrere Empfänger) |
| M11 | Dauerhafter Pegelsprung (F10) | sprung | umgesetzt |

Die Zerlegung des Spektrogramms in Teilquellen (F12, nichtnegative Matrixfaktorisierung) ist im Nachschlagewerk optional und nicht umgesetzt (8b).

Gemeinsame Grundlagen stehen in `enams/zeitreihen.py`: Bandpegel je Messung (Median über die Bins eines Bandes), Tagesgang-Basislinie (Median je Tageszeit) und Tagesform (ohne den Pegel der Tage), scharfe Kanten (`kanten`), Folgen von Messungen und Zeitbereiche (`folgt`: mehr als 1,5 Messschritte sind eine Lücke; `laeufe`, `folgen`, `zeitbereiche`, `vereinigen`), das Zahlenformat aller Texte (`z`), MAD, die verdichtete Übersicht über den gesamten Messbereich in dB über Rural (ab 1,5 MHz, ohne Rundfunkbänder), die Tage, die ein Helfer als Ganzes beurteilen kann (`ganze_tage`: mindestens die Hälfte der Messungen; die übrigen stehen in der Kennzahl `nicht_ausgewertet`), und der Rangtest für zwei Zeitreihen (`rangtest`, für tagesgang: bis 8 Wertepaare exakt über alle Vertauschungen, darüber mit der effektiven Stichprobengröße N / (1 + 2 Σₖ (1 − k/N) ρx(k) ρy(k)) aus den Autokorrelationen beider Rangreihen, Pyper & Peterman 1998). `enams/tagesauszug.py` berechnet beim Einlesen, wofür das volle Spektrum eines Tages nötig ist: das Rauschen neben den Bändern (`nachbarpegel`, für aenderung und sprung) und die Linienkandidaten (`tageslinien`, für dauertraeger). `referenz.sonnenhoehe()` liefert die Sonnenhöhe je Zeitpunkt (NOAA). Der Kontext der Erkenner hat dafür die Felder `uebersicht` (verdichtete Tagesspektren), `traeger` (Linienkandidaten je Tag aus dem vollen Spektrum, beim Einlesen berechnet, weil nur dann alle Bins im Speicher sind) und `wetter` (stündliche Wetterdaten, falls abgerufen). Alle Parameter stehen im gleichnamigen Abschnitt von `config.default.json` (Quelle ist der Code, siehe „Parameter und Frequenzen“); die Rundfunkbänder kommen aus der Frequenzliste. Die Muster-Helfer melden Kategorien der Art stoerer und erscheinen im Bericht in der Störer-Tabelle.

- **tagesgang:** Tagsüber (Sonnenhöhe über 5°) gegen nachts (unter −6°). *Folgt der Sonne:* mindestens 3 dB höher am Tag und Korrelation mit max(sin Sonnenhöhe, 0) ab 0,7. Mit Wetterdaten wird der Tag-Nacht-Abstand je Tag mit der Sonnenscheindauer verglichen: sonnige Tage stärker = Photovoltaik (warnung), sonst bleibt Ausbreitung möglich (info). Nötig sind Spearman ab 0,4 und seit 0.3.0 p ≤ 0,05 (Rangtest, einseitig, mindestens 4 Tage). *Dämmerung zu Dämmerung:* nachts mindestens 3 dB höher, und der Anstieg am Abend ist an mindestens 60 % der Tage eine scharfe Kante höchstens 45 min vom Sonnenuntergang (die Raumwelle steigt allmählich). *Feste Uhrzeiten:* tägliches Fenster in Ortszeit (Europe/Berlin), siehe unten. Alle Formen brauchen mindestens 3 Tage.
  - *Suche (0.3.0):* im mittleren Tagesprofil (Median je Uhrzeit, jeder Tag um seinen Median bereinigt), das als Ring gilt: das Fenster, das sich am deutlichsten von der übrigen Zeit abhebt (zirkuläre binäre Segmentierung, [Olshen et al. 2004](https://doi.org/10.1093/biostatistics/kxh008)), danach im Rest das nächste. Sinkt der Pegel darin zwischendurch um mindestens die halbe Höhe und 3 dB, sind es zwei Fenster mit einer Pause (dieselbe Suche innerhalb des Fensters, mit umgekehrtem Vorzeichen). Ein Fenster darf über Mitternacht reichen und länger als 12 h dauern; dann nennt der Text zusätzlich die Zeit der Absenkung. Es liegt mindestens 3 dB über den Pausen; Fenster und Pausen dauern mindestens 60 min.
  - *Prüfung an jedem Tag (0.3.0):* Aktiv ist die Quelle, wenn der Pegel im Fenster mindestens um die halbe Höhe über den Pausen davor und danach liegt; nötig an 60 % der Tage und an mindestens drei. Beginn und Ende sind scharf, wenn der Pegel höchstens 60 min daneben (`tagesgang.edge_tolerance_min`) von einer Messung zur nächsten um mindestens die halbe Höhe springt. Von allen Kanten der aktiven Tage, Beginn und Ende zusammen, müssen 60 % scharf sein; Kanten in einer Messlücke oder am Rand der Daten zählen nicht mit.
  - *Grenze:* Täglicher Funkbetrieb zur selben Zeit ist von einer Störquelle nicht zu unterscheiden, denn einen Vergleich mit dem Rauschen neben dem Band wie bei aenderung und sprung gibt es hier nicht. Von den 39 Fenstern auf echten Daten ([CHANGELOG](../CHANGELOG.md), „tagesgang“, 0.3.0) betrifft das zwei auf 40 m in Kronach: Daneben steigt das Rauschen nur um 3 und 35 % der Höhe, bei den übrigen 37 um 65 bis 200 %.
- **streuung:** Je Band und Tag MAD der Differenzen aufeinanderfolgender Messungen / √2. Auffällig ist ein Tag ab dem 2,5-Fachen des Medians aller Tage und mindestens 1 dB. *Gleiche Uhrzeiten (0.3.0):* In den Median geht jeder Tag nur mit den Uhrzeiten ein, zu denen auch der geprüfte Tag Messungen hat, und nur, wenn dort mindestens 36 Differenzen (`streuung.min_pairs`) vorliegen; nötig sind 3 solche Tage, der geprüfte eingeschlossen. Ein einzelner Schaltvorgang ändert den Wert kaum; Motoren, Dimmer oder Funken lassen ihn steigen. Zeitbereich ist der Teil des Tages mit Messungen (ab 0.2.0; an einem angebrochenen Tag z. B. 14:10–24:00 UTC, im Text vermerkt). *Tagesabschnitte (0.3.0):* Der MAD folgt der Mehrheit der Messungen, wenige unruhige Stunden ändern den Tageswert kaum. Deshalb prüft der Helfer je Band zusätzlich Abschnitte von 8 h (`streuung.section_hours`, 0 = aus), die alle 2 h beginnen, auch über Mitternacht, gegen dieselben Uhrzeiten der anderen Tage. Auffällig sind sie ab dem 3-Fachen (`streuung.section_factor`) und 1 dB. Abschnitte, die einen als Ganzes auffälligen Tag berühren, entfallen; überlappende Abschnitte eines Bandes ergeben ein Merkmal. Sein Zeitbereich ist der Teil, in dem die großen Differenzen am deutlichsten überwiegen; groß heißt über dem geometrischen Mittel aus typischer und gemessener Streuung. Beginn und Ende sind Schätzwerte (im Text „etwa“). *Leistung:* Eine künstliche Zusatzschwankung von 1,5/2/4 dB auf echten Pegelreihen (Stationen 331 und 332, je zehn Bänder) fällt bei 4 h Dauer in 15/23/57 % der Fälle auf, bei 6 h in 55/88/98 %, ab 8 h in 85 bis 100 %; mit ganzen Tagen allein wären es bei 6 h 1 bis 3 %, bei 12 h 5 bis 38 %. *Grenzen:* Kürzere Unruhe bleibt meist unerkannt, ebenso eine Quelle, die an den meisten Tagen zur selben Zeit läuft, denn sie bestimmt den typischen Wert mit. *Nächtliche Unruhe (0.3.0):* Nachts tragen die Bänder bis 10 MHz auch Störungen aus großer Entfernung, etwa von fernen Gewittern. Tritt die Unruhe dort fast nur bei Dunkelheit auf, erhält das Merkmal deshalb die Kennzahl `relevant` = False: Es gilt nicht als Störer, bildet kein Störbild und steht nur im Protokoll (7f). Bedingung ist, dass höchstens ein Viertel seiner Differenzen aus der Zeit mit der Sonne über dem Horizont stammt oder dass dort die kleinen überwiegen; das zweite trifft ganze Tage, die allein wegen ihrer Nachtstunden auffallen. An einem Tag, an dem weitere Bänder auch am Tag unruhig sind, bilden die nur nachts unruhigen ein eigenes Merkmal. Eine Quelle vor Ort, die nur nachts läuft, kann der Helfer davon nicht unterscheiden; sie steht dann ebenfalls nur im Protokoll.
- **sprung:** Binäre Segmentierung des Bandpegels nach Abzug der Tagesform (Median je Tageszeit über die um ihren Tagesmedian bereinigten Tage; so bleibt die Stufe zur richtigen Uhrzeit stehen). Kandidaten bis zur Tiefe 3, mindestens 24 h Daten auf beiden Seiten. Eine Stufe zählt ab 3 dB gegen den Tagesgang davor, wenn sie an mindestens 80 % der folgenden Tage mindestens zur Hälfte anhält; höchstens 3 Stufen je Band. Der Text nennt, bis wann der neue Pegel gilt (Rückkehr, nächste Stufe oder Ende des Zeitraums).
  - *Rückkehr (0.2.0):* Fällt der Pegel nach der Stufe bis zum nächsten Kandidaten wieder auf den alten Pegel (Teilung mit mindestens `min_return_hours` = 2 h je Seite, Gegensprung mindestens 3 dB, danach höchstens die halbe Stufe vom alten Pegel entfernt), wird die Stufe nur bis dort geprüft.
  - *Zeitpunkt und Dauer (0.3.0):* Die Mediane ändern sich in der Nähe der Stufe kaum, der Kandidat liegt deshalb oft Stunden daneben. Genau bestimmt beides die Mehrheit: Jede Messung zählt zu dem Pegel, auf dessen Seite der Mitte zwischen beiden sie liegt. Die Stufe liegt dort, wo die wenigsten Messungen auf der falschen Seite liegen. Ein Pegel dauert so lange, wie seine Messungen die des anderen am deutlichsten überwiegen: Einzelne Ausreißer beenden ihn nicht, ein Überschuss des anderen Pegels von 24 h schon. Liegt der Pegel danach noch mindestens 2 h wieder auf der alten Seite, ist das die Rückkehr; der Text lautet dann „bis … UTC, danach wieder auf dem Pegel davor“, Kennzahl `rueckkehr`. Die Mehrheit ersetzt die Suche nach einer scharfen Kante (0.2.0), die nur am Rand der Daten half und bei allmählichen Übergängen gar nicht.
  - *Stufe oder Ereignis:* Hält der alte oder der neue Pegel weniger als 24 h an, meldet sprung nichts: Das ist ein geschaltetes Ereignis, für das aenderung zuständig ist (auch mit offenem Ende).
  - *Zeitbereich (0.3.0):* die Zeit mit dem höheren Pegel, denn dann ist der Störer aktiv. Nach einem Anstieg reicht sie von der Stufe bis zu ihrem Ende (Rückkehr, nächste Stufe oder Ende des Zeitraums). Sinkt der Pegel, war der Störer vorher aktiv (Festlegung 25.12.2026): Dann zählt die Zeit vor der Stufe, frühestens ab der letzten Änderung davor, und wieder ab einer Rückkehr. Aus diesem Zeitbereich entstehen Störbild, Dauer und Priorität (7k). Zwei Stufen, die denselben hohen Pegel begrenzen, haben denselben Zeitbereich und zählen im Störbild nur einmal.
  - *Nachbarvergleich (0.4.0):* Funkbetrieb, etwa ein Contest über zwei Tage, hebt nur den Pegel im Band an. Eine Quelle, ein Gerätefehler oder ein Umbau ändert auch das Rauschen daneben. Der Helfer misst es auf jeder Seite wie die Stufe selbst, über dieselben Messungen gegen den Tagesgang davor. Im Mittel beider Seiten muss es sich um mindestens 40 % der Stufe in dieselbe Richtung ändern (`sprung.beside_min_fraction`). Welche Frequenzen neben dem Band zählen, legt aenderung fest (Schritt 4a dort: `beside_gap_khz`, `beside_width_khz`, `beside_block_khz`). Fehlen Daten auf einer Seite, entscheidet die andere; fehlen sie auf beiden, wird die Stufe ohne diese Prüfung gemeldet. Eine verworfene Stufe begrenzt keine andere: Der Zeitbereich einer echten Quelle läuft über einen Contest hinweg.
  - *Grenzen:* Ob ein höherer Pegel von einer Quelle vor Ort oder aus großer Entfernung stammt, erkennt der Helfer nicht (Beispiel: [CHANGELOG](../CHANGELOG.md), „sprung“, 0.3.0).
- **breitband:** Übersicht über den gesamten Messbereich. *Kurzer Impuls:* höchstens 2 Messungen, in denen über mindestens 50 % der Blöcke und 3 MHz Breite der Pegel deutlich über den 6 Messungen davor und danach liegt. *Ereignis:* mindestens 3 Messungen über der Basislinie je Block und Tageszeit; Ereignisform scharf (Schaltvorgang) oder allmählich (Wetter, Ausbreitung), als Gegenprobe Gewitter in der Umgebung nach den Meldungen der Flughäfen (ab 0.4.0, 7d). *Grenze:* Die Schwelle (3 · MAD je Block) wächst mit der Dauer des Ereignisses. Eine Anhebung um 10 dB wird bis etwa 30 % des Zeitraums vollständig gefunden, bei 40 % je nach Schwankung des Rauschbodens noch ganz oder gar nicht; ab der Hälfte ist sie selbst die Basislinie. *Neigung:* Regressionsgerade gegen log10 f; ab −6 dB je Dekade bei einem Rauschboden mindestens 5,3 dB über Rural (Residential) ein Merkmal je Tagesfolge.
- **kanten:** Tagesmedian der Übersicht. Kanten ab 5 dB, scharf (größter Einzelschritt mindestens die Hälfte), an mindestens der Hälfte der Tage; steigende und fallende Kante im Abstand ab 1 MHz bilden ein Plateau. Notches: Amateurfunkband auf beiden Seiten mindestens 3 dB tiefer als daneben; Kanten an ihren Rändern gehören zur Notch. Ab zwei Notches lautet der Text „Muster von Powerline (PLC) oder VDSL“, sonst „technische Quelle?“.
- **dauertraeger:** Beim Einlesen je Tag aus dem vollen Spektrum alle Bins, die in mindestens der Hälfte der Messungen 6 dB über dem Rauschboden (Median von 64 Bins) liegen. Über den Zeitraum zählen Linien mit mindestens 80 % Anteil und höchstens 3 Bins Breite. *Gesamtbreite (0.4.0):* Zusätzlich darf das ganze Signal höchstens 5 Bins (rund 1,5 kHz, `dauertraeger.max_signal_width_bins`) breit sein. Dazu zählen alle an die Spitze angrenzenden Bins, auch unter 80 % Anteil, mit mindestens dem halben Anteil der Spitze (`width_fraction`) und höchstens 6 dB weniger Hub (`width_drop_db`). Ausgenommen sind Rundfunkbänder, FT8-Bereiche und bekannte Sender (Abschnitt `transmitters` der Frequenzliste, ± `known_tolerance_khz`). Kämme sucht der Helfer nicht selbst (ab 0.6.0). In Amateurfunkbändern entsteht je Linie ein Merkmal (höchstens 5 je Band), die übrigen Linien in Amateurfunkbändern fasst ein Merkmal zusammen. *Außerhalb der Amateurfunkbänder (0.3.0):* Linien außerhalb von `bands_khz` fasst ein eigenes Merkmal mit Kennzahl `relevant` = False zusammen (Text endet auf „nicht relevant“); es steht nur im Protokoll und bildet kein Störbild (7k). *Frequenzliste (0.2.0):* Jede Linie wird mit ±0,5 kHz (`dauertraeger.list_tolerance_khz`) gegen die zentrale Frequenzliste geprüft (7h). Das Merkmal einer Linie im Amateurfunkband nennt den passenden Eintrag oder „nicht in der Frequenzliste, Störer-Kandidat“. Das zusammenfassende Merkmal hängt an jede der stärksten Linien die Bezeichnung des Eintrags und zählt die Linien: zulässiger Nutzung zugeordnet, auffällig, ohne Eintrag (mit Frequenzen). Angezeigt wird ein auffälliger Eintrag vor einem zulässigen, sonst der schmalste; die Kennzahl `frequenzliste` enthält alle passenden Einträge. Auf 16.11.–12.12.2026 (Station 332) sind von 14 Linien außerhalb der Bänder 11 zulässiger Nutzung zugeordnet, 6933,2 kHz ist auffällig (Piratensender), 27891,6 und 27952,6 kHz haben keinen Eintrag und liegen auf dem Kamm mit 61 kHz Abstand. *Kammlinien (0.5.0, erweitert in 0.6.0):* Ein Störer-Kandidat in einem Amateurfunkband, der neben einer beobachteten Linie eines Kamms aus raster liegt, ist kein eigener Störer. Der Abstand darf 0,7 kHz + 40 ppm der Frequenz betragen (bis raster 0.8.1: 15 ppm), höchstens 5 % des Rasterabstands. So gehören auch die Doppellinien zweier Geräte mit leicht verschiedenem Takt zum Kamm. Je Kamm fasst ein Merkmal diese Linien mit allen Frequenzen, nach Bändern geordnet, zusammen und verweist auf den Rasterstörer (Kennzahlen `kaemme`, `eigenstaendig` = False); es bildet kein Störbild, und die Linien belegen keinen der fünf Plätze je Band. Verglichen wird mit den beobachteten Linien, nicht mit dem berechneten Raster. Der Kamm muss in mindestens der Hälfte der Messungen vorkommen (`dauertraeger.comb_min_presence`) oder auf mindestens vier verschiedenen seiner Linien Dauerträger haben (`dauertraeger.comb_min_lines`); zwei Träger auf derselben Kammlinie zählen einmal. Liegt eine Linie bei zwei Kämmen, gehört sie zu dem mit den meisten Dauerträgern. Bei den Linien außerhalb der Bänder steht nur die Zahl der Kammlinien. Auf 12.–24.12.2026 (DR4W) sind 40 von 42 Kandidaten Kammlinien; eigene Kandidaten bleiben 1874,98 und 29696,05 kHz (2,44 kHz neben dem Kamm). Grenze: Ein fremder Träger wird bei 30,5 kHz Abstand in rund 10 % der Lagen zufällig dem Kamm zugeordnet, und eine zweite Quelle auf derselben Frequenz bleibt möglich.

Jeder Helfer hat synthetische Tests mit eingebautem Muster und Gegenprobe (`tests/test_muster.py`).

Ergebnis auf den Testdaten (Station 332, 13.11.–03.12.2026 und KW 48), mit Wetterdaten von Bright Sky:

| Helfer | 13.11.–03.12. | KW 48 |
| --- | --- | --- |
| tagesgang (0.3.0) | 80 m täglich 19:20–23:20 Uhr Ortszeit +4,5 dB, an 19 von 21 Tagen | 80 m täglich 19:20–23:50 Uhr Ortszeit +4,4 dB, an 7 von 7 Tagen |
| streuung | drei unruhige Nächte: 14./15.11. (Kronach) auf 160, 80 und 60 m, 25.11. auf 160 m, 27./28.11. auf 160 und 80 m | 25.11. 160 m; 27./28.11. 160 und 80 m |
| sprung (0.4.0) | 630 m −6,7 dB ab 15.11. 14:00 bis 23.11. 15:20 und +3,7 dB ab 24.11. 22:40; 160 m −3,4 dB ab 15.11. 14:50 bis 23.11. 16:50; 80 m −3,5 dB ab 15.11. 16:30; 2200 m −3,1 dB ab 16.11. 01:00 bis 23.11. 09:00 UTC | 630 m +3,7 dB ab 24.11. 23:30 UTC |
| breitband | Impuls 20.11. 07:10; Ereignisse 13.11. 12:00–14:50 (allmählich) und 16.11. 15:10–15:40 (scharf) | Ereignis 29.11. 15:20–16:30, scharf, Neigung −15,8 dB/Dekade |
| kanten | Kanten bei 20,87 und 27,80 MHz, Notch 10 m (technische Quelle?) | Kante bei 20,90 MHz, Notch 10 m |
| dauertraeger (0.6.0) | 2 Linien in Bändern (1912,52 und 7171,86 kHz), dazu 10 auf dem Kamm mit 61 kHz Abstand; 13 außerhalb | 2 Linien in Bändern, dazu 12 auf dem Kamm; 20 außerhalb |

Das breitbandige Ereignis am 29.11. ist dasselbe, das der Helfer aenderung in sechs Bändern findet; breitband bestätigt den Schaltvorgang über den gesamten Messbereich. Das Fenster auf 80 m ist der abendliche Störer, dessen einzelne Abende auch aenderung findet; bis 0.2.0 fehlte er, weil Beginn und Ende von Abend zu Abend schwanken. Seit Programmversion 0.50.0 verweisen das Ereignis und das Fenster als Doppelmeldungen auf die Merkmale von aenderung (7k). Die unruhigen Nächte meldet streuung seit der Prüfung von Tagesabschnitten (0.3.0): In den beiden Nächten in Bayreuth war auch Station 331 in Kronach, rund 40 km entfernt, zur selben Zeit unruhig, eine Quelle vor Ort ist also unwahrscheinlich. Für den 14./15.11. fehlt dieser Vergleich, weil da beide Stationen in Kronach standen. Mit den Daten einer Station lässt sich die Ursache nicht erkennen; nächtliche Unruhe auf den Bändern bis 10 MHz gilt deshalb nicht als Störer und steht nur im Protokoll.

## 7j. Eingriffsprotokoll vor Ort

Wer das Gerät bei sich stehen hat, schaltet zur Störungssuche oft einzelne Geräte aus oder ein. Das Eingriffsprotokoll hält fest, wann was geschaltet wurde. Die Auswertung zeigt diese Bereiche in allen Diagrammen mit Zeitachse – mit Buchstaben statt Zahlen – und prüft, ob sich der Rauschpegel beim Schalten ändert und beim Gegenvorgang umkehrt.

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

- App „Eingriffsprotokoll und Gerätebuch“ auf dem Handy: der übliche Weg, auch nachträglich. Ihr JSON-Export wird eingelesen (siehe unten).
- Papier oder Tabelle: Vorlage `vorlagen/eingriffsprotokoll.csv` (Semikolon, Ortszeit als TT.MM.JJJJ HH:MM, öffnet in Excel und LibreOffice), ausgedruckt beim Gerät. Später mit `python -m enams.protokoll import <Datei>.csv --station <Nummer>` einlesen; Einträge mit gleichem Beginn und Gerät werden übersprungen, mehrfaches Einlesen ist unschädlich.
- Änderungen: Beim erneuten Import übernimmt das Protokoll geänderte und gelöschte Einträge der App. Der alte Stand bleibt mit Zeitpunkt und Person in einer Historie, Löschen markiert den Eintrag nur. Eine eigene Oberfläche zum Bearbeiten hat die Auswertung nicht.
- App „Eingriffsprotokoll und Gerätebuch“ (JSON-Export, Programmversion 0.15.0): Formate `enams-interventions/1` und Gesamtexport `enams-full/1` nach der Schnittstellenspezifikation der App (Anhang G), geprüft gegen das JSON-Schema. Jeder Eingriff ist ein einzelner Schaltvorgang mit Zeitpunkt `occurred_utc`, `switching` on/off/undefined, Kategorie, Beschreibung und Kennung `uid`. Einlesen mit `python -m enams.protokoll import enams-interventions_332_….json` oder, ab Programmversion 0.23.0, beim Bericht mit `python -m enams.bericht … --interventions <Export>` (gleicher Import vor dem Erzeugen; schlägt er fehl, entsteht kein Bericht); Übernahme: `on` → eingeschaltet, `off` → ausgeschaltet, `undefined` → sonstiges; Kategorie (`category`, im Gesamtexport über `category_uid` aus `categories`) → Gerät; `description` → Notiz (mit „Zeit unsicher ± N min“, falls `uncertainty_min` gesetzt); Quelle „import“; ein Ende wird nicht gebildet, jeder Schaltvorgang bleibt ein eigener Eintrag. Je `uid` entsteht genau ein Eintrag: Erneuter Import derselben Datei ändert nichts, in der App geänderte Angaben werden als Änderung übernommen (alter Stand in der Historie), `cancelled_utc` markiert den Eintrag als gelöscht. Ein Export ist eine Momentaufnahme seines Zeitraums (`period`, beim Gesamtexport alles): Früher importierte Eingriffe der Station in diesem Zeitraum, die im Export fehlen, wurden in der App gelöscht und werden als gelöscht markiert. Fehlt die Station im Export (keine Geräteangaben in der App), ist `--station` Pflicht. Passen Format, Schema oder Station nicht, wird nichts importiert. Das frühere Prototyp-Format `enams-eingriffe/2` wird nicht mehr gelesen. Ab 0.29.0 setzt der Import das Feld Funkbetrieb aus `category_kind` = `radio_operation` des Eingriffs bzw. beim Gesamtexport aus `kind` der Kategorie (Exporte älterer App-Versionen ohne diese Felder: kein Funkbetrieb); ändert sich die Art einer Kategorie in der App, gelten die Eingriffe beim nächsten Import als geändert. Die Vorlage (CSV) lässt sich ebenso einlesen: `python -m enams.protokoll import protokoll.csv --station 332`. Kontrolle wie im Bericht: `python -m enams.protokoll list --station 332 --from 2026-11-30 --to 2026-12-07`.
- Ablage: SQLite `daten/protokoll.sqlite` im Datenvolume, nicht im Repository (enthält Personen und Räume). Zeiten in UTC; die Umrechnung aus Ortszeit übernimmt das Programm (Zeitzone konfigurierbar, Default Europe/Berlin, auch über die Sommerzeitumstellung).

**Darstellung in den Diagrammen**

- Kleinbuchstaben a, b, c … nach z weiter mit aa, ab …, je Bericht neu vergeben: ein Buchstabe je Gerät in der Reihenfolge seines ersten Eingriffs (gleiches Gerät = gleiche Angabe Gerät bzw. Kategorie der App, ohne Rücksicht auf Leerzeichen und Groß-/Kleinschreibung). Hat ein Gerät mehrere Eingriffe, unterscheidet sie eine tiefgestellte Nummer in zeitlicher Folge (a₁, a₂ …; Unicode-Tiefziffern, dieselbe Kennung in Tabelle, Diagrammen, Protokoll, Merkmalstext und KI-Eingabe; ab Programmversion 0.24.0, `protokoll.kennzeichnen`). Merkmale behalten ihre Zahlen; Großbuchstaben sind den Störbildern vorbehalten (7k). Abschnitt 6.2 des Berichts nennt diese Kennzeichnung ausdrücklich.
- Diagramme mit Zeitachse (Wochenvergleich, Wasserfall, DCF77): senkrechte violette Linie beim Beginn, gepunktete Linie beim Ende, dazwischen hell hinterlegt; Buchstabe im Quadrat am unteren Rand. Zusammengehörige Schaltvorgänge eines Geräts verbindet auf Höhe der Buchstaben eine dünne gestrichelte Linie (`protokoll.schaltpaare`, ab 0.24.0): Die Vorgänge eines Geräts werden der Reihe nach zu Paaren verbunden, beginnt das Gerät im Berichtszeitraum mit Einschalten von Ein nach Aus, beginnt es mit Ausschalten von Aus nach Ein. Keine Linie, wenn die beiden Vorgänge an verschiedenen UTC-Tagen liegen (die Paarbildung läuft danach weiter) oder wenn der Schaltzustand unbekannt ist (Art sonstiges, umgesteckt, verlegt oder ein Eintrag mit Ende, der schon als Bereich erscheint); nach einem solchen Vorgang und nach zwei gleichen Vorgängen hintereinander (ein, ein) beginnt die Paarbildung neu. Bleiben danach Vorgänge übrig, verbindet sich jeder mit dem nächsten übrigen Gegenvorgang desselben UTC-Tags, dessen Gerätename ein Wort ab vier Buchstaben mit seinem teilt (ab Programmversion 0.59.0). Beispiel: „ENAMS ungeschirmtes Netzwerkkabel ausgesteckt“ und „ENAMS geschirmtes Netzwerkkabel angesteckt“; für Funkbetrieb gilt das nicht. Auf diesen Schaltpaaren beruhen auch der Umkehrtest und die Schaltfenster des Sprachmodells. Merkmale stehen als Kreis mit Zahl am oberen Rand. Form, Lage und Beschriftung unterscheiden beide, nicht die Farbe allein. Marker ohne Überlappung wie bei den Merkmalen (7f).
- Die Liste der Eingriffe steht in Abschnitt 6.2 des Berichts (unten „Im Bericht“).

**Wirkung messen: Helfer eingriffe**

*Umkehrtest (ab 0.6.0, `eingriffe.umkehrtest`):* Der Rauschpegel ändert sich auch ohne Eingriff ständig, eine einzelne Änderung belegt deshalb nichts. Der Helfer prüft jeden Eingriff zusammen mit seinem Gegenvorgang: Der Pegel muss sich beim ersten Vorgang ändern und beim zweiten umkehren, und zwar in weit mehr Frequenzen als an anderen Tagen zur selben Uhrzeit. Jedes nachgewiesene Paar wird ein Merkmal der Kategorie EINGRIFF\_WIRKUNG (Schweregrad info, Art „eingriff“, 7h).

1. Paare: die Schaltpaare aus „Darstellung in den Diagrammen“; ein Eintrag mit Ende ist selbst ein Paar.
2. Grundlage: die Übersicht über den ganzen Messbereich (7a), je Block von 30 kHz der Median der Bins. So fällt auch eine Störung auf, die nur neben den Bändern liegt.
3. Änderung je Block: Median der nächsten Messungen nach dem Vorgang minus Median derer davor, je bis zu drei (`eingriffe.max_measurements`). Liegen zwischen den Vorgängen nur wenige Messungen, sind es auf allen Seiten entsprechend weniger. Die Unsicherheit der Uhrzeit bleibt davor und danach frei.
4. Ein Block zählt, wenn beide Änderungen mindestens 2,5 dB betragen (`eingriffe.threshold_db`) und zum Schalten passen: Beim Ausschalten sinkt der Pegel, beim Einschalten steigt er. Sagt die Art nichts über den Schaltzustand (z. B. umgesteckt), gilt die häufigere Richtung.
5. Maßstab: dieselben Uhrzeiten an den anderen Tagen des Zeitraums, soweit dort kein Eingriff in die Fenster fällt; nötig sind drei solche Tage (`eingriffe.min_days`).
6. Nachgewiesen ist die Wirkung ab 15 Blöcken (`eingriffe.min_blocks`), wenn es mindestens doppelt so viele sind wie an jedem dieser Tage (`eingriffe.min_ratio`).

Nicht prüfbar ist ein Eingriff ohne Gegenvorgang am selben UTC-Tag, mit zu wenigen Messungen davor, dazwischen oder danach oder mit weniger als drei Vergleichstagen. Das Merkmal nennt den Frequenzbereich mit den meisten gezählten Blöcken und die Bänder, in denen welche liegen, je mit beiden Änderungen. Kennzahlen sind Eingriff, Gegenvorgang, Zahl der Blöcke, größte Zahl an anderen Tagen und Zahl der Vergleichstage. Das Protokoll enthält unter `eingriffe_umkehrtest` das Ergebnis jedes Eingriffs, auch ohne Nachweis.

Geprüft:

- **DR4W, 14.–27.12.2026:** Von elf Paaren sind drei nachgewiesen, alle an der Netzwerkverbindung der Station. Am stärksten wirken sie bei 1 MHz, also außerhalb der Bänder. Die übrigen acht kommen auf 0 bis 15 Blöcke, ihr Höchstwert an anderen Tagen liegt zwischen 4 und 18.

  | Eingriff | Blöcke | höchstens an anderen Tagen | stärkster Bereich |
  | --- | --- | --- | --- |
  | Netzwerkkabel ab und wieder an (23.12., 08:45 und 18:40 UTC) | 25 | 12 | 0,81–1,29 MHz: −9,5 und +6,1 dB |
  | Kabel ab, geschirmtes Kabel an (27.12., 13:36 und 14:07 UTC) | 71 | 13 | 0,16–1,44 MHz: −7,6 und +7,2 dB; 80 m −1,9 und +4,4 dB |
  | Netzteil des Routers aus und ein (27.12., 18:08 und 18:22 UTC) | 27 | 9 | 0,72–1,26 MHz: −10,2 und +10,5 dB |

- **Zufällige Treffer:** Von 12 267 Paaren zu zufälligen Zeiten ohne Eingriff gelten 2,4 % als nachgewiesen (Stationen 331 und 332, zehn Zeiträume von 7 und 14 Tagen). Es sind 2,6 % bei 7 und 1,7 % bei 14 Tagen, je nach Abstand der Vorgänge 1 % (10 h) bis 3 % (15 bis 30 min). Bei vielen Eingriffen ist ein zufälliger Nachweis also möglich; sicher wird er erst durch eine Wiederholung.
- **Trefferquote** für einen künstlichen Pegelanstieg zwischen den Vorgängen, je nach Breite:

  | Anstieg | 0,3 MHz | 1 MHz | 3 MHz | 10 MHz |
  | --- | --- | --- | --- | --- |
  | 3 dB | 7 % | 55 % | 83 % | 96 % |
  | 4 dB | 9 % | 68 % | 90 % | 98 % |
  | 6 dB | 9 % | 72 % | 92 % | 99 % |

Grenzen:

- Schmale Wirkungen weist der Test nicht nach: 15 Blöcke sind 450 kHz, breiter als die meisten Bänder. Zwei frühere Hinweise mit Umkehr sind deshalb kein Nachweis mehr: 160 m am 06.12.2026 (+4,2 und −3,0 dB; 3 Blöcke, an anderen Tagen bis zu 13) und 630 m am 11.12.2026 (−1,8 und +2,3 dB; 6 Blöcke, an anderen Tagen ebenfalls bis zu 6).
- Einzelne Linien heben den Median eines Blocks kaum an. Beim Abschalttest der Netzwerkkomponenten (24.12.2026) zählen nur 8 Blöcke; ihn belegt der Kamm, der beim Ausschalten endet und beim Einschalten beginnt (siehe „Zeitgleiche Merkmale“).
- Die Schwellen sind an den 14 Tagen bei DR4W gewählt und an weiteren Einsätzen zu bestätigen (8a, V09).

Verworfen:

- Pegelvergleich je Band und Vorgang (bis 0.5.3): Er zählte jeden Vorgang für sich. Ohne Eingriff war an 13 bis 21 % der Zeitpunkte mindestens ein Band auffällig, und Wirkungen neben den Bändern fehlten.
- Nur mehr Blöcke verlangen als an jedem anderen Tag: Zufällig gelingt das 12,5 % der Paare bei 7 und 5,9 % bei 14 Tagen.
- Den Bereich auf 0,21 bis 30,9 MHz beschränken: ändert keine Entscheidung.

*Zeitgleiche Merkmale (0.4.0, `eingriffe.zeitbezug`):* Ein Störer aus einzelnen Linien ändert den Median des Pegels kaum. Der Helfer sucht nicht selbst nach Linien, sondern vergleicht die Schaltzeiten mit den Zeitbereichen der Störer-Merkmale aller anderen Helfer. Er läuft deshalb nach dem Nummerieren und erzeugt kein eigenes Merkmal, sondern Verweise.

- Treffer: Ein Merkmal beginnt oder endet höchstens eine Messung neben dem Eingriff, zuzüglich dessen Zeitunsicherheit. Grenzen an Datenlücken und Sperrzeiten zählen nicht. Beginnt und endet es am selben Eingriff, ist es nur kurz aktiv und kein Treffer. Seit sprung 0.3.0 kann auch ein dauerhafter Pegelsprung ein Treffer sein, z. B. wenn ein Gerät abgeschaltet wird und der Pegel ab dann niedriger bleibt.
- Schaltpaar: Das Merkmal endet beim ersten Vorgang eines Geräts und beginnt beim zweiten wieder (oder umgekehrt), ohne Wechsel dazwischen. Das ist ein starker Hinweis auf das Gerät. Ein Treffer an einem einzelnen Eingriff ist nur ein zeitliches Zusammentreffen.
- Zufallsprüfung: Anteil aller Messzeitpunkte, die ebenso nah an einer gleichartigen Grenze des Merkmals liegen; höchstens `max_chance_single` (0,025), beim Schaltpaar das Produkt beider Anteile, höchstens `max_chance_pair` (0,001). Bei vielen Merkmalen und Eingriffen sind einzelne zufällige Treffer trotzdem zu erwarten.
- Ergebnis auf echten Daten: Beim Abschalttest der Netzwerkkomponenten (2026-12-24, 8a) endet der Hauptkamm um 09:00 und beginnt um 10:00 UTC; Schaltpaar, Zufall 4·10⁻⁶, als einziges von 10 Schaltpaaren (Bayreuth 05.–12.12. und DR4W 13.–24.12.). Einzelne Treffer: 10, darunter drei am Einschalten der Powerstation (2026-12-06, 15:07 UTC). Am 27.12.2026 fehlt derselbe Kamm von 12:50 bis 14:30 UTC (raster, Schritt 9). In dieser Zeit waren fünf Geräte abgeschaltet, keines davon genau so lange; deshalb nennt der Bericht dort nur einzelne Treffer.
- Verworfen: eine eigene Suche nach verschwindenden Linien in den vollen Spektren. Sie fand den Hauptkamm ebenfalls (166 Linien gegen höchstens 2 ohne Eingriff), wiederholte aber die Arbeit von raster und benannte das betroffene Merkmal nicht.
- Grenzen: Was kein Helfer meldet, bleibt unbemerkt, ebenso eine Abschwächung ohne Verschwinden. raster überbrückt bis zu zwei fehlende Messungen; ein Schaltzustand muss deshalb mindestens 30 Minuten dauern, besser länger.

**Im Bericht**

- Abschnitt 6.2: Tabelle der Eingriffe (Template-Version 0.11.0) mit Buchstabe, Zeitpunkt in UTC und darunter in Ortszeit (Zeitzone `intervention_log.entry_timezone`, MEZ/MESZ), Art, Gerät, Notiz und gemessener Änderung sowie Protokollstand (Zeitpunkt der letzten Änderung). Zeitpunkt, Art, Gerät und Notiz sind Angaben der Person vor Ort, nicht gemessen. Unter „Gemessene Änderung“ steht das Ergebnis des Umkehrtests: bei nachgewiesener Wirkung Richtung, Gegenvorgang, Merkmalsnummer sowie die Änderung im stärksten Frequenzbereich und in den betroffenen Bändern, sonst „keine Umkehr nachweisbar“ oder „nicht prüfbar“ mit Grund. Darunter stehen die Störbilder, von denen ein Merkmal zur selben Zeit beginnt oder endet, mit Kennzeichen, „beginnt“ oder „endet“ und gegebenenfalls „Schaltpaar“. Liegt ein Störbild unter der Schwelle (7k), steht statt des Kennzeichens „nur im Protokoll“: Ein Schaltpaar ist auch dann ein starker Hinweis auf das Gerät. Unter der Tabelle stehen die Regel und der Anteil zufälliger Nachweise (Template-Version 0.40.0). Ende und Ort des Eingriffs erscheinen nicht, weil die Erfassung sie praktisch nie füllt; die erfassende Person erscheint ebenfalls nicht (Template-Version 0.13.0), sie bleibt im Protokoll.
- Abschnitt 3: Buchstaben-Marker in den Diagrammen.
- Anhang B: Merkmale EINGRIFF\_WIRKUNG mit der Zahl der Blöcke und der größten Zahl an anderen Tagen. Sie zählen nicht als Störer und bilden kein Störbild (seit 0.42.0); vorher waren in KW 49 vier von 66 Störer-Merkmalen eigene Schalthandlungen.
- Das Sprachmodell erhält Art, Gerät, Zeit, Ergebnis des Umkehrtests und zeitgleiche Störbilder des Berichts je Eingriff, aber keine Personen. „Keine Umkehr nachweisbar“ gibt es nicht als „keine Wirkung“ wieder.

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
2. Ein Gerät pro Schritt schalten und den Zustand mindestens 30 Minuten halten – ENAMS misst alle 10 Minuten, der Helfer nutzt davor, dazwischen und danach je bis zu drei Messungen.
3. Am selben Tag zurückschalten und auch das notieren, am besten unter demselben Gerätenamen: Ohne Gegenvorgang ist ein Eingriff nicht prüfbar. Ideal ist eine Wiederholung (aus – an – aus – an).
4. Sofort eintragen, am Handy oder auf dem Zettel am Gerät; Zettel später einlesen oder abtippen.
5. Auch Eingriffe ohne erkennbare Wirkung eintragen – ein negatives Ergebnis grenzt die Suche ein. Einen Zeitraum wählen, der mindestens drei weitere Tage enthält, denn sie sind der Maßstab.
6. Zeiten wählen, zu denen die Störung sichtbar ist (z. B. abends, wenn ein geschalteter Störer läuft), aber nicht die Dämmerung: Dann ändert sich der Rauschpegel oft auch ohne Eingriff.
7. Eigenen Funkbetrieb in der App unter einer Kategorie der Art Funkbetrieb mit Einschalten und Ausschalten eintragen; diese Zeit wird nicht ausgewertet. Störungssuche und Funkbetrieb nicht gleichzeitig.

**Abbildung 9 – Eingriffe vor Ort im Pegelverlauf 80 m, Mo 23.11.2026** (Datei `eingriffe_80m_2026-11-23_beispiel.png`, Skript `docs/skripte/eingriffe_80m.py`; Pegelverlauf im Bericht noch nicht enthalten, Ergebnis und Marker wie im Bericht). Messdaten echt, Eingriffe fiktiv: Die drei Eingriffe an der Wallbox tragen denselben Buchstaben mit Nummer (a₁–a₃); das Ein- und Ausschalten a₂–a₃ am selben UTC-Tag verbindet eine gestrichelte Linie, a₁ hat eine Endzeit und steht allein. Bei Wallbox und Router (c) weist der Helfer `eingriffe` keine Umkehr nach, die LED-Beleuchtung (b) ist ohne Gegenvorgang nicht prüfbar; die Pegelerhöhung 17:50–21:30 UTC ist Störbild K und stammt von einer anderen Quelle.

![Abbildung 9 – Eingriffe vor Ort, 80 m, 23.11.2026 (eingriffe_80m_2026-11-23_beispiel.png)](bilder/eingriffe_80m_2026-11-23_beispiel.png)

## 7k. Begriffe und Kennzeichnung: Merkmal, Eingriff, Störbild

Das Ergebnis einer automatischen Prüfung heißt überall **Merkmal**: im Bericht, im Glossar, im Protokoll (Schlüssel `merkmale`) und im Code (Modul `enams/merkmale.py`, Klasse `Merkmal`), nur der Abschnitt der Konfiguration heißt englisch `findings`. Auch Aussagen zur Datenqualität (Lücken, Gerätefehler, Kalibrierung) sind Merkmale; unterschieden werden sie über die Art im Wissenskatalog (7h) und den Schweregrad. Einen eigenen Begriff „Hinweis“ dafür gibt es bewusst nicht, weil „Hinweis“ im Bericht für den Schweregrad info steht.

**Kennzeichnung im Bericht und in den Diagrammen**

| Kennzeichen | Bedeutung | Beispiel |
| --- | --- | --- |
| Zahlen 1, 2, 3 … | Merkmale, chronologisch nach erstem Auftreten (7f) | Merkmal 12 |
| Kleinbuchstaben a, b, … z, aa, ab … | Eingriffe vor Ort: ein Buchstabe je Gerät in der Reihenfolge des ersten Eingriffs, bei mehreren Eingriffen mit Nummer (7j) | Eingriff a₂ |
| Großbuchstaben A, B, … Z, AA, AB … | Störbilder, chronologisch nach erstem Auftreten; zuerst die des Berichts, danach die übrigen im Protokoll | Störbild A |

**Begriffsordnung**

| Begriff | Bedeutung | Stand |
| --- | --- | --- |
| **Merkmal** | Ergebnis einer automatischen Prüfung: beobachtete Eigenschaft eines Signals (Linie, Raster, Kamm, Breitband-Anstieg, Periodizität, Eingriffswirkung) oder Aussage zu Datenqualität, Gerät, Referenz und Konfiguration | umgesetzt |
| **Doppelmeldung** | Merkmal, mit dem ein zweiter Helfer einen schon gemeldeten Störer noch einmal findet; es verweist auf das erste Merkmal und zählt nicht als eigenes Störer-Merkmal, ebenfalls als Hypothese | umgesetzt |
| **Störbild** | Gruppe von Merkmalen, die zeitlich gekoppelt auftreten und deshalb vermutlich dieselbe Ursache haben; Kennzeichnung mit Großbuchstaben (Störbild A, B …), ausdrücklich als Hypothese | umgesetzt |
| **Störquelle** | einem Störbild zugeordnetes Gerät, erst nach Bestätigung durch einen Eingriff (7j) | nicht umgesetzt (8b) |

Eine einzelne Störquelle zeigt sich meist in mehreren Merkmalen zugleich, etwa als Linienkamm und als Breitband-Anstieg. Störbilder fassen solche Merkmale zusammen.

**Störbilder (Verfahren `stoerbilder`)**

Konzept des Template Owners (05.12.2026): Die Merkmale der Art „stoerer“ (Wissenskatalog, 7h) werden paarweise auf Korrelation geprüft. Ist sie sehr hoch, bilden die Merkmale ein gemeinsames Störbild; unabhängige Merkmale bilden ein Störbild mit nur einem Merkmal. Die Diagramme zeigen statt der Störer-Merkmale die Störbilder. Ergänzt am selben Tag: Wiederkehrende Ereignisse derselben Quelle (gleiche Kategorie, gleicher Frequenzbereich) werden ebenfalls zu einem Störbild zusammengeführt.

Umsetzung in `enams/stoerbilder.py` (deterministisch, ohne KI; eigene Versionsnummer `VERSION`, geprüft von `tools/versions_pruefung.py`):

1. Je Störer-Merkmal eine Aktivitätsreihe über die vorhandenen Messzeitpunkte des Berichts. Seit Verfahren 0.2.0 (Programmversion 0.18.0) zählen Merkmale mit der Kennzahl `relevant` = false nicht als Störer-Merkmal (z. B. Rasterstörer außerhalb der Amateurfunkbänder oder nächtliche Unruhe auf den unteren Bändern, 7i); sie bilden kein Störbild und stehen nur im Protokoll. Die Reihe ist 1, wenn der Zeitpunkt in einem Zeitbereich des Merkmals liegt, sonst 0. Zeitpunkte ohne Messung zählen nicht. Seit Verfahren 0.3.0 (Programmversion 0.35.0) gilt das auch für Merkmale mit `eigenstaendig` = false, die nur einen schon gemeldeten Störer beschreiben (Dauerträger auf Kammlinien, 7i). Seit Verfahren 0.4.0 (Programmversion 0.40.0) zählen auch Zeiten nicht, über die der Helfer nichts aussagt (Feld `nicht_ausgewertet`, 7i): Dort gilt das Merkmal weder als aktiv noch als ruhig. Dasselbe gilt für Zeiten mit eigenem Funkbetrieb innerhalb eines Zeitbereichs. Zeiten, in denen ein Kamm nur an der Höhe seiner Linien zu sehen ist (Feld `nicht_erkannt`, 7i, raster, Schritt 9), zählen seit Verfahren 0.8.1 (Programmversion 0.59.0) als nicht aktiv.
2. Paarweise Korrelation nach Pearson (bei 0/1-Reihen der Phi-Koeffizient), seit 0.4.0 je Paar nur über die Messzeitpunkte, über die beide Helfer etwas aussagen.
3. Gruppierung mit vollständiger Verknüpfung (complete linkage, scipy): Ein Störbild entsteht nur, wenn **jedes** Paar darin mindestens `interference_patterns.correlation_min` erreicht (Default 0,8). Ketten (A ähnlich B, B ähnlich C, A aber nicht C) werden nicht zusammengefasst.
4. Merkmale, deren Reihe sich nicht ändert (an allen Messzeitpunkten aktiv oder an keinem, z. B. Dauerträger oder Kanten über den ganzen Zeitraum), haben keine bestimmbare Korrelation.
5. Wiederkehr (`interference_patterns.recurrence`, Default an): Zwei Merkmale gelten als erneutes Auftreten derselben Quelle, wenn sie dieselbe Kategorie haben und sich ihre Frequenzbereiche überwiegend decken (Schnitt durch Vereinigung mindestens `interference_patterns.frequency_overlap_min`, Default 0,5; Kennzahl `bereiche` vor `von_mhz`/`bis_mhz`). Kämme müssen seit Verfahren 0.5.0 außerdem denselben Linienabstand haben (siehe unten). Die Gruppen aus Schritt 3, die eine solche Wiederholung verbindet, werden zusammengeführt, auch über mehrere Schritte (transitiv). Merkmale ohne Frequenzbereich werden so nicht verbunden. Seit Verfahren 0.7.0 kommt außerdem jede Doppelmeldung in das Störbild des Merkmals, auf das sie verweist, auch ohne `recurrence` (siehe unten). Ohne Verbindung bildet ein Merkmal ein Störbild für sich. Seit Verfahren 0.9.0 bilden die breitbandigen Aussendungen aller Bänder (7i, bloecke) zusammen ein eigenes Störbild (`Stoerbild.fern`), unabhängig von Korrelation und `recurrence`: Sie wechseln Band und Frequenz und haben mit einem örtlichen Störer nichts zu tun, auch wenn er zufällig gleichzeitig läuft.
6. Kennzeichnung A … Z, dann AA, AB …, chronologisch nach erstem Auftreten. Zuerst kommen die Störbilder des Berichts (Schritt 10), damit dessen Buchstaben keine Lücken haben, danach die übrigen. Jedes Störer-Merkmal gehört zu genau einem Störbild.
7. Farbe: die der Hauptkategorie (Kategorie mit den meisten Merkmalen im Störbild, bei Gleichstand die des ersten Merkmals; eine Doppelmeldung zählt für die Kategorie, auf die sie verweist). Jede der 16 Störer-Kategorien hat im Wissenskatalog eine eigene Farbe (`farbe`, geprüft von `pruefe_katalog`). Die Farben sind nach größtem Farbabstand (OKLab) gewählt; die häufigsten Kategorien haben die deutlichsten. Bei 16 Farben sind nicht alle Paare für farbfehlsichtige Leser unterscheidbar, deshalb stehen Buchstabe und Kategoriename immer dabei. Die Schrift auf dem Kennzeichen ist schwarz oder weiß, je nach Kontrast.
8. Priorität in dB h = Dauer × Erhöhung (`bewerte`). Dauer: gültige Messungen (ohne die ungültigen aus 5.2), in denen ein Merkmal des Störbilds aktiv und erkannt ist, × Messraster. Erhöhung: Median über diese Messungen; je Messung der größte Wert über die Frequenzbereiche der aktiven Merkmale von Rauschboden (Median über die Bins, `kennzahlen.pegelreihe`; volle Bins, wenn sie 80 % des Bereichs abdecken, sonst die Übersicht) minus Ruhepegel. Ruhepegel aus vergleichbaren Messungen ohne das Störbild: innerhalb ±2 h (mindestens 3, vor dem Einschalten und nach dem Ausschalten), sonst zur selben Uhrzeit an anderen Tagen (mindestens 2); einstellbar als `quiet_window_h`, `quiet_min_in_window` und `quiet_min_same_time`. Seit 0.4.0 haben nur Störbilder eine Priorität, bei denen mindestens die Hälfte der aktiven Messungen einen Ruhepegel hat (`interference_patterns.comparable_min_fraction`). Fehlen dafür die Ruhemessungen, ist das Störbild dauernd oder viele Stunden am Stück aktiv (`lange_aktiv`), und die Priorität bleibt „offen“; fehlen nur die Pegel (ohne Frequenzbereich, Bereich nicht in den Daten), steht „–“, seit 0.6.0 auch ohne messbare Erhöhung (siehe unten) und seit 0.9.0 bei breitbandigen Aussendungen aus der Ferne: Die Priorität ordnet, was sich vor Ort zu suchen lohnt. Ein Absinken zählt als 0 (gemessener Wert im Protokoll als `erhoehung_roh_db`).
9. Höhe in dB (`hoehe`), das Maß für Störbilder ohne Priorität: je aktiver Messung das höchste Merkmal, davon der Median. Höhe eines Merkmals ist die mittlere Höhe seiner Linien über dem Rauschboden (Kämme, LF-Linien, Dauerträger), bei Kanten und Notches der Median der Stufen im Rauschboden, bei Rauschbuckeln und breitbandigen Aussendungen deren Höhe; andere Kategorien haben keine. Sie vergleicht mit dem Rauschen auf den Nachbarfrequenzen und braucht deshalb keine Messungen ohne das Störbild. Sie ist keine Erhöhung des Bandpegels und geht nicht in die Priorität ein.
10. Auswahl für den Bericht (`Stoerbild.im_bericht`): Störbilder mit Priorität, solche, die oft aktiv sind, und die breitbandigen Aussendungen (siehe „Schwelle für den Bericht“).

Dass ein Störbild dauernd aktiv ist, entscheidet allein die Zeit und nicht der Pegel: Ein Dauerträger am Bandrand hat keine eigene Pegelreihe und erschiene sonst als „–“. Warum fehlende Ruhemessungen nicht durch andere Tageszeiten ersetzt werden, steht im [CHANGELOG](../CHANGELOG.md), „Störbild-Verfahren“, 0.4.0.

**Ohne messbare Erhöhung**

Liegt die Erhöhung unter 1 dB (`interference_patterns.measurable_db`), hat das Störbild keine Priorität und steht nicht in der Rangfolge der Executive Summary. Im Bericht steht es nur, wenn es oft aktiv ist (siehe „Schwelle für den Bericht“).

- **Grenze:** So viel misst das Verfahren auch ohne Störer. Verschiebt man die Zeiten der Störbilder zufällig, liegt die Erhöhung im Median bei 0,1 dB. Unter 1,0 dB bleibt sie bei Kämmen in 95 % der 1360 Fälle, bei den übrigen Störbildern in 93 % der 930 Fälle.
- **Wirkung:** Eine lange Dauer macht aus solchen Werten sonst einen vorderen Rang. Ohne die Regel stünden in KW 47 zwei Kämme auf Rang 2 und 3 der Executive Summary, einer davon mit 117 h × 0,6 dB = 70, in KW 48, 49 und 50 je einer auf Rang 2 oder 3. Außer den Kämmen betrifft sie 19 Störbilder in zwölf Zeiträumen (Wochen und Einsätze der Stationen 331 und 332, teils überlappend), 0 bis 4 je Zeitraum. Sechs davon standen unter den ersten fünf, z. B. in KW 51 Langwellenlinien mit 28,5 h × 0,0 dB auf Rang 2 und an Station 331 (14.11.–02.12.2026) ein Tagesmuster mit 250 h × 0,3 dB = 75 auf Rang 5.
- **Nicht unwichtig:** Die Erhöhung ist ein Median über die Bins. Auch starke Linien heben ihn kaum an, einzelne Frequenzen können trotzdem gestört sein. Zehn der 19 Störbilder sind gemeinsam schaltende Langwellenlinien, 9 bis 23 dB über dem Rauschboden. Die Störbild-Tabelle nennt deshalb auch ihre Höhe.
- **Scharfe Grenze:** Ab 1,0 dB zählt die Dauer voll. Im Einsatz Bayreuth steht ein Kamm mit 496 h × 1,1 dB = 546 auf Rang 1.
- **Protokoll:** Dauer und Erhöhung bleiben erhalten, `prioritaet_dbh` ist leer (`null`).

**Schwelle für den Bericht**

Ein Störbild steht im Bericht, wenn es eine Priorität hat, den Rauschboden also um mindestens 1 dB anhebt, oder wenn es in mindestens 15 % der gültigen Messungen aktiv ist (`interference_patterns.report_min_active_fraction`). Alle übrigen stehen mit ihren Merkmalen nur im Protokoll, der Bericht nennt ihre Zahl. Die Prüfansicht (7n) arbeitet mit dem Protokoll und zeigt sie deshalb auch.

- **Wirkung:** In acht Wochen (Station 331 in Kronach KW 47 und 48, Station 332 in Bayreuth KW 47 bis 50 und bei DR4W KW 51 und 52) stehen 95 von 191 Störbildern und 288 von 571 Merkmalen im Bericht, je Woche 7 bis 16 statt 12 bis 41 Störbilder. Von den 96 übrigen sind 86 Kämme.
- **Zwei Bedingungen:** Die Erhöhung allein genügt nicht. Bei dauernd aktiven Störbildern ist sie nicht bestimmbar, und starke Linien heben den Rauschboden kaum an. Beide erfasst der Anteil der Messungen.
- **Keine Mindestdauer:** Fünf der 95 Störbilder dauern weniger als 1 h, zwei davon nur 10 min. Mit einer Priorität von 1 oder 2 stehen sie ohnehin hinten in der Rangfolge; eine weitere Regel lohnt für sie nicht.
- **Preis:** Schwache Kämme, die an mehreren Tagen auftreten, aber jeweils nur kurz, fehlen im Bericht. Beispiele (raster 0.8.0): 107 kHz Abstand in Bayreuth (KW 47 und 48, je an 4 Tagen, 3 und 6 % der Messungen, Linien 14 bis 18 dB über dem Rauschboden) und rund 20 kHz bei DR4W (KW 51 und 52, 3 bis 6 %).
- **Breitbandige Aussendungen** (Verfahren 0.9.0) stehen immer im Bericht, für alle Bänder zusammen als ein Störbild. Im Wasserfall fallen sie auf und sähen sonst wie ein übersehener Störer aus.
- **Übrige Merkmale:** Aussagen zu Datenqualität, Gerät, Referenz, Konfiguration und Eingriffen stehen immer im Bericht. Störer und Nutzsignale ohne Störbild stehen nur im Protokoll (7f).

**Doppelmeldungen**

Zwei Helfer können denselben Störer melden. Beide Meldungen bleiben im Bericht, denn sie beantworten verschiedene Fragen, etwa aenderung die Schaltzeiten je Band und breitband die Form über den ganzen Messbereich. Die zweite verweist aber auf die erste, gehört zu deren Störbild und zählt nicht als eigenes Störer-Merkmal. Das geschieht zentral, nachdem alle Merkmale nummeriert sind (`stoerbilder.verknuepfe_doppelmeldungen`); die Helfer wissen nichts voneinander.

| Zweite Meldung | Erste Meldung | Bedingungen |
| --- | --- | --- |
| breitbandiges Ereignis, kurzer Breitbandimpuls (breitband) | geschalteter Breitbandstörer (aenderung) | gemeinsamer Frequenzbereich; mindestens die Hälfte der Zeitbereiche deckt sich zu mindestens 25 % mit einem der ersten Meldung (Schnitt durch Vereinigung) |
| tägliches Zeitfenster: feste Uhrzeiten, Dämmerung, Sonne (tagesgang) | geschalteter Breitbandstörer (aenderung) | dieselben |
| gemeinsam schaltende Linien im Langwellenbereich (linien) | Kamm (raster) | Grundfrequenz auf 0,2 % gleich dem Abstand (`interference_patterns.related_spacing_tolerance`), zeitweise gleichzeitig aktiv |

- **Mehrere erste Meldungen:** Schaltet eine Quelle in zwei Bändern verschieden oder an mehreren Tagen, gehören zu einem Ereignis oder Fenster mehrere Merkmale von aenderung. Der Verweis nennt alle.
- **Schwelle:** 25 % (`interference_patterns.duplicate_overlap_min`, Mindestanteil der Zeitbereiche `duplicate_min_fraction`) sind wenig, weil jeder Helfer Beginn und Ende anders bestimmt. In zwölf Zeiträumen (Wochen und Einsätze der Stationen 331 und 332, teils überlappend) erreichen alle 33 breitbandigen Ereignisse mindestens 33 %. Von 13 täglichen Fenstern erreichen sieben an der Hälfte ihrer Tage mindestens 32 %, die übrigen höchstens 18 %. Von elf Impulsen sind fünf verknüpft.
- **Zufall:** Verschiebt man die Zeiten der geschalteten Störer, erfüllen trotzdem 6 % (Station 332) bzw. 14 % (Station 331) der Ereignisse die Bedingung, bei Impulsen und Fenstern 2 bis 5 %. Eine Doppelmeldung ist deshalb eine Vermutung, und der Text sagt das. Eine zufällige Grundfrequenz passt nur in 0,7 % der Fälle zu einem gleichzeitigen Kamm.
- **Linien und Kamm:** Eine Mindestdauer verlangt die Regel nicht. Der Kamm ist in den Bändern oft nur kurz stark genug: Die Quelle mit 16 kHz in KW 48 schaltet ihre Langwellenlinien 9,5 h lang, raster findet ihren Kamm in zwei Messungen.
- **Zeitfenster zählen nur an Tagen ohne gemessene Schaltzeiten** (`Stoerbild.zeitbereiche`): Ein Fenster nennt jeden aktiven Tag dieselben Stunden, auch wenn die Quelle früher aus war. Zählte es immer ganz, fehlten Ruhemessungen: In fünf von sieben Fällen wären nur 51 bis 68 % der aktiven Messungen vergleichbar, und im Referenzlauf der KW 48 bliebe die Priorität des wichtigsten Störbilds offen. Ganz ohne das Fenster fehlten die Abende, deren Kanten aenderung nicht findet: In KW 50 sänke die Priorität von 62 auf 24. Jetzt sind 72 bis 100 % vergleichbar. Ereignisse, Impulse, Linien und Kämme zählen mit allen Zeitbereichen, denn die sind gemessen.
- **Wirkung:** 52 der 672 Störer-Merkmale sind Doppelmeldungen, aus 303 Störbildern werden 278, keines verliert seine Priorität. Der abendliche Störer auf 80 m stand in KW 48 mit 97 und 57 auf Rang 1 und 2, jetzt einmal mit 28,3 h × 4,0 dB = 113. Im Einsatz Bayreuth rückt er mit 550 vor einen Kamm mit 546 auf Rang 1.

Die Zahlen je Zeitraum stehen im [CHANGELOG](../CHANGELOG.md), „Störbild-Verfahren“, 0.7.0.

**Kämme**

Kämme sind breit. Über den Frequenzbereich allein passte deshalb fast jeder zu jedem: In den 21 gespeicherten Protokollen vereinten 67 von 76 Störbildern mit mehreren Kämmen Abstände, die nicht zusammengehören, das größte 41 Kämme von 4,4 bis 120 kHz.

- **Verbindung:** Zwei Kämme gelten nur noch als Wiederholung, wenn auch ihr Linienabstand übereinstimmt, auf `interference_patterns.comb_spacing_tolerance` genau (Default 3 %). Passen nur die Linien des einen zu einer bekannten Quelle (Kennzahl `quelle`, bisher 100-Mbit-Ethernet), bleiben sie getrennt: Ihr Takt kommt aus einem Quarz und driftet kaum. Ohne diese Bedingung hätten 5 der 14 Paare (nächster Punkt) dem Ethernet-Kamm einen fremden Kamm zugeordnet, z. B. einen mit 31,30 dem mit 30,53 kHz. Gleichzeitige Kämme (Schritt 3) bleiben auch bei verschiedenem Abstand ein Störbild, denn ein Gerät kann mehrere erzeugen.
- **Toleranz:** 3 % lassen eine Drift zu. In neun unabhängigen Zeiträumen der Stationen 331 und 332 weichen 14 Paare von Kämmen im selben Frequenzbereich um höchstens 3 % voneinander ab, knapp 5 je Prozent. Zwischen 3 und 20 % ist es nur noch etwa 1 je Prozent, und so viele treffen sich vermutlich zufällig: Etwa 3 der 14 Paare wären demnach ebenfalls Zufall.
- **Doppelter oder halber Abstand:** verbindet nicht, obwohl es dieselbe Quelle sein kann, etwa wenn in einem Band nur jede zweite Linie sichtbar ist. Es entstünden wieder Ketten: Mit ganzzahligen Verhältnissen als Regel enthielte das größte Störbild 36 Kämme, und 37 von 84 hätten fremde Abstände.

Die Zahlen je Zeitraum stehen im [CHANGELOG](../CHANGELOG.md), „Störbild-Verfahren“, 0.5.0.

Darstellung:

- Diagramme (Wochenvergleich, Wochen-Spektren): Großbuchstabe in einem abgerundeten Quadrat in der Farbe des Störbilds (bei Schweregrad fehler mit rotem Rand) statt der Zahl im Kreis; die Klammer in derselben Farbe mit Kontur, damit sie auf dem Wasserfall sichtbar bleibt. In einem Banddiagramm trägt die Klammer nur die Zeit- und Frequenzbereiche der Merkmale des Störbilds, die dieses Band betreffen. Die Klammern zeigen dieselben Zeiten wie die Störbild-Tabelle (`Stoerbild.zeitbereiche`), seit Programmversion 0.59.0 auch bei Zeitbereichen ab 24 h und bei dauerhaften Pegelsprüngen; ein tägliches Zeitfenster, das eine Doppelmeldung ist, trägt nur die Tage ohne gemessene Schaltzeiten bei. In Zeiten mit eigenem Funkbetrieb ist die Klammer gestrichelt. Merkmale anderer Art (Datenqualität, Gerät, Referenz) behalten ihre Nummer. Störbilder und Merkmale, die nur im Protokoll stehen, erscheinen nicht (`stoerbilder.fuer_diagramme`). Die Antennenprüfung mit DCF77 (7e) zeigt keine Störbilder, nur diese Merkmale und die Eingriffe (`diagramme.dcf77_kennzeichen`, seit Programmversion 0.8.1).
- Bericht, Abschnitt 3 „Störbilder“: zuerst ein Absatz mit der Schwelle und der Zahl der übrigen Störbilder, dann eine Übersicht (`erzeugen._stoerbild_uebersicht`): je Störer-Kategorie eine Zeile (farbiges Quadrat und Titel, Reihenfolge nach erstem Auftreten wie in der Abbildung im Zeitverlauf), je Band des Berichts eine Spalte, in der Zelle die Zahl der Störbilder mit einem Merkmal dieser Kategorie im Band. Bandzugehörigkeit wie in den Diagrammen (`diagramme.betrifft`: Frequenzbereich berührt das Band, Merkmale ohne Frequenzbezug in allen Bändern); ein Störbild zählt in jedem Band und jeder Kategorie, die es berührt; keine Summen, da breitbandige Störbilder sonst mehrfach zählten. Kategorien, die keines der Bänder berühren, fehlen. Danach die Erläuterung der Priorität mit Beispiel, dann die Störbild-Tabelle, nach Störbild sortiert (A … Z, AA …; die fünf mit der höchsten Priorität und die ohne Priorität stehen auch in der Executive Summary). Spalten: Störbild, Kategorie und Beschreibung (zuerst das farbige Kennzeichen, dann je Kategorie farbiges Quadrat, Titel und Beschreibung des ersten Merkmals als Liste aus seiner Gliederung, sonst als Fließtext; darunter grau „und n weitere Merkmale dieser Kategorie“; Doppelmeldungen zuletzt); Merkmal-Nr. und Grundlage („gleichzeitig“ mit kleinster Korrelation, „wiederkehrend“ mit Zahl der Merkmale und Tage, „doppelt gemeldet“ mit den Merkmalsnummern); Zeitbereiche je einzeln in einer Zeile ohne Umbruch, mit Datum und Uhrzeit von und bis (Datum beim Ende nur, wenn es ein anderer Tag ist), nicht zusammengefasst; folgt ein Bereich am selben Tag, entfällt sein Datum, dessen Platz bleibt frei, sodass die Uhrzeiten untereinander stehen (`erzeugen._zeiten_tabelle`), darunter grau die Zeiten mit eigenem Funkbetrieb innerhalb der Zeitbereiche als „nicht bewertet“ (Template-Version 0.40.0; an Dauer und Priorität ändern sie nichts); Frequenz in MHz auf 2 Nachkommastellen, je Bereich eine Zeile; Priorität (schmal) ohne Einheit, darunter klein und grau Dauer in h und Erhöhung in dB, bei dauernd oder lange aktiven „offen“ mit Dauer und Höhe, ohne messbare Erhöhung „–“ mit Dauer, Erhöhung und Höhe der Linien; ein Absatz über der Tabelle erklärt das, wenn es solche gibt. Rasterstörer und Dauerträger außerhalb der Amateurfunkbänder und nächtliche Unruhe auf 160 bis 40 m (`relevant` = False) bilden kein Störbild; die Erläuterung über der Tabelle nennt das.
- Executive Summary: Absatz „Störbilder“ mit den fünf Störbildern höchster Priorität, kompakt je eine Zeile (Kennzeichen, Hauptkategorie, Frequenz und Zeitbereich von – bis, Priorität mit Dauer × Erhöhung), darunter die ohne Priorität, je Hauptkategorie eine Zeile (`erzeugen._ohne_prioritaet`: die mit offener Priorität zuerst, breitbandige Aussendungen zuletzt; Anteil der Messungen und Höhe). Ohne diese Gruppe fielen sie heraus: In 21 gespeicherten Berichten hatten schon mit Verfahren 0.3.0 und früher 109 von 393 Störbildern keine Priorität, meist Dauerträger und Kanten. Eine Zeile je Störbild ergäbe überwiegend einzelne Dauerträger; der Hauptkamm bei DR4W stünde erst auf Platz 3 bis 5.
- Anhang B: die Merkmale des Berichts, Spalte Störbild mit farbigem Kennzeichen, darüber die Zahl der Merkmale, die nur im Protokoll stehen; B.1 „Störer-Merkmale nach Störbild“. Verfahren, Priorität und Schwelle in Abschnitt 7, Parameter in Anhang A, Verfahren mit Version in Abschnitt 5; Glossarbegriffe „Störbild“, „Doppelmeldung“ und „Priorität“.
- Protokoll: `stoerbilder` (Verfahren mit Version, Parameter, je Störbild Kennung, Merkmalsnummern, gleichzeitige Gruppen mit kleinster Korrelation, wiederkehrende Merkmale je Kategorie, aktive Messungen, Zeitbereiche, Dauer, Erhöhung, Priorität (leer, wenn es keine gibt), `aktiv_prozent` und `vergleichbar_prozent` als Anteil der aktiven Messungen an allen und der vergleichbaren an den aktiven, `lange_aktiv`, `hoehe_db`, `im_bericht` und `doppelt_gemeldet` mit den Nummern der Doppelmeldungen) und je Merkmal `stoerbild` und `im_bericht`; bei einer Doppelmeldung nennt die Kennzahl `doppelmeldung_zu` die ersten Merkmale.

Grenzen (bewusst so umgesetzt, Stand 05.12.2026):

- Ergebnis Station 332 (alle Bänder, Verfahren 0.9.0): KW 48 ergibt aus 54 Störer-Merkmalen, darunter 3 Doppelmeldungen, 33 Störbilder, davon 15 im Bericht. Der abendliche geschaltete Breitbandstörer in 80 m und 40 m ist ein Störbild (KW 48: 12 Merkmale an 7 Tagen und das tägliche Zeitfenster).
- Die Zusammenführung ist transitiv: Ein einziges gleichzeitiges Paar verbindet zwei wiederkehrende Gruppen. In KW 48 gehört so die DCF77-Auffälligkeit vom 29.11. zum Störbild eines Kamms (15,97 kHz) vom 26.11., weil an diesem Tag eine gleiche gleichzeitig mit ihm auftrat. Bei Kämmen gilt die Toleranz je Paar: Eine Drift kann über Zwischenstufen mehr als 3 % überbrücken (KW 51: 19,64, 20,16 und 20,40 kHz).
- Das Ergebnis hängt von den ausgewählten Bändern ab: Mit nur 80 m ist der geschaltete Breitbandstörer am 29.11. ein 80-m-Ereignis und kehrt damit wieder; das gleichzeitige Breitband-Ereignis landet dann im abendlichen Störbild. Mit allen Bändern reicht derselbe Störer von 1,81 bis 21,45 MHz und bildet mit dem Breitband-Ereignis ein eigenes Störbild.
- Ein gemeinsamer Tagesrhythmus (Ausbreitung, abendliche Nutzung) kann bei Merkmalen mit vielen Zeitbereichen eine Kopplung vortäuschen. Ein Vergleich mit um ganze Tage verschobenen Reihen oder gemeinsame Schaltflanken als Kriterium (früherer Entwurf) sind nicht umgesetzt.
- Doppelmeldungen gibt es nur zwischen den Kategorien der Tabelle oben. Zeigt sich eine Quelle als Kamm und als Breitband-Anstieg, sind das zwei Merkmale mit verschiedenem Inhalt. Sie zählen beide und bilden nur dann ein Störbild, wenn sie gleichzeitig auftreten (Schritt 3), sonst zwei.
- Zeitbereiche haben je nach Helfer unterschiedliche Bedeutung: die ganze Zeit mit dem höheren Pegel beim Pegelsprung, jeden aktiven Tag dasselbe Fenster beim Tagesmuster, ganze Tage (bzw. der Teil mit Messungen) oder einige Stunden mit geschätztem Beginn und Ende bei Streuung, ganze Tage bei Breitband-Neigung und Kanten. Die Korrelation behandelt alle gleich.
- Die Priorität misst den Rauschboden. Schmale Linien und Kämme heben ihn kaum und erhalten eine niedrige Priorität oder, wenn die Erhöhung nicht messbar ist, keine (KW 48: Kamm mit 76,7 kHz von 630 bis 80 m, 29 h, 0,2 dB, Höhe der Linien 11 dB). Das Leistungsmittel über die Bins war als Maß ungeeignet, weil Amateurfunkverkehr und Contest-Betrieb es dominieren (der abendliche 80-m-Störer erschien mit −6,6 dB).
- Der Ruhepegel aus denselben Uhrzeiten anderer Tage ist bei wenigen Tagen und Contest-Wochenenden unzuverlässig; deshalb haben die Messungen unmittelbar vor und nach dem Störbild Vorrang. KW 48: abendlicher Störer 28,3 h × 4,0 dB = 113, Breitband-Ereignis 29.11. 1,7 h × 19,6 dB = 33.
- Schwache Kämme laufen auch in vielen ihrer Ruhemessungen, dort nur nicht erkannt (7i, raster, Schritt 9). Ihre Erhöhung ist deshalb eher zu klein.
- Offen bleibt die Priorität nicht nur bei Dauerstörern. In einem Bericht über einen Tag fehlt der Vergleich mit anderen Tagen, Störer ab gut 6 h Dauer sind dort „offen“. In längeren Berichten trifft es Störer, die täglich mehr als gut 6 h zur selben Zeit laufen, z. B. Beleuchtung von Dämmerung zu Dämmerung oder eine Photovoltaikanlage: Ob ein Band nachts oder tagsüber ohnehin höher liegt, trennt die Messung an einem Ort nicht. Ihre Erhöhung lässt sich mit einem Eingriff vor Ort messen (7j).
- Störquelle (ein Störbild, durch einen Eingriff bestätigt, 7j) ist nicht umgesetzt (8b).

## 7l. Qualitäten nach ISO/IEC 25010

Dieser Abschnitt ordnet die Qualitätsanforderungen an die ENAMS-Auswertung nach dem Produktqualitätsmodell der ISO/IEC 25010:2023. Die Norm unterscheidet neun Qualitätsmerkmale. Gegenüber der Fassung von 2011 heißt Benutzbarkeit jetzt Interaktionsfähigkeit und Übertragbarkeit jetzt Flexibilität; neu ist die Betriebssicherheit (safety). Die deutschen Bezeichnungen sind sinngemäß übersetzt.

Jede Qualität wird über **Szenarien** greifbar: Ein Szenario beschreibt einen Auslöser in einer bestimmten Lage, die erwartete Reaktion des Systems und ein Maß, an dem sich prüfen lässt, ob sie erreicht ist. Die Spalte **Stand** bezieht sich auf Programmversion 0.54.1 und die Kommandozeile. Zeiten und Größen sind mit 0.14.0 (13.12.2026) gemessen, soweit nichts anderes dabeisteht. Die Weboberfläche zum Starten (7m) ist nicht eigens bewertet.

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
| F4 | Am 25.11. fällt das Gerät von 07:50 bis 15:00 UTC aus. | Die Lücke erscheint als Merkmal und zählt nicht als ruhige Zeit; der Bericht nennt die Zahl verworfener Werte je Grund und auch die negativen Ergebnisse. | Merkmal KEINE\_MESSDATEN im Regressionstest; Regel „keine selektive Berichterstattung“ (7d) | erfüllt |
| F5 | Ein Leser will wissen, welcher Störer am meisten stört. | Die Executive Summary nennt die fünf wichtigsten Störbilder nach Priorität (Dauer × Erhöhung), nicht nach Zahl der Merkmale, und darunter die ohne Priorität, die oft aktiv sind. | KW 48: abendlicher Störer auf 80 und 40 m (Priorität 113) vor dem Breitband-Ereignis vom 29.11. (33); ein Kamm, zu 91 % der Zeit aktiv, in der zweiten Gruppe | erfüllt |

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
| Z4 | Ein Abgleich holt einen Tag, bevor er abgeschlossen ist, oder bricht ab. | Der nächste Abgleich ersetzt die selbst erzeugte Datei; Dateien des Geräts werden nie überschrieben. | Kennung im ZIP-Kommentar, Nachlauf 60 min, Zeitgrenze 120 s je Antwort (4a) | erfüllt |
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
| W1 | Ein neues Prüfverfahren soll Störer einer neuen Art erkennen. | Neue Datei in `enams/helfer/` mit `@helfer(…)` und Katalogeintrag; Analysekern und Bericht bleiben unverändert, der Helfer erscheint mit Version im Bericht. | Aufbau der vorhandenen Helfer (7i) | erfüllt |
| W2 | Ein weiterer Anbieter von Sprachmodellen soll angebunden werden. | Eine Anfragefunktion in `ki.py` und ein Eintrag in der Konfiguration; Prüfung, Protokoll und Bericht bleiben gleich. | so geschehen für OpenAI (0.13.0) | erfüllt |
| W3 | Ein Schwellwert oder eine Bandgrenze soll sich ändern. | Änderung in der Konfiguration, nicht im Code; der Wert erscheint in Anhang A und im Protokoll. | Grundsatz 2a | erfüllt |
| W4 | Ein Leser meldet einen auffälligen Satz in der Interpretation. | Aus dem Protokoll lassen sich Eingabe, Systemanweisung (Prüfsumme), Modell, jede Antwort und die verworfenen Stellen nachvollziehen. | Protokoll `ki` (7d) | erfüllt |
| W5 | Ein Entwickler ändert den Analysekern. | Die Testsuite läuft ohne Netz und ohne Sprachmodell durch, mit Testdaten zusätzlich die Regression KW 48. Der Ergebnisvergleich nennt jedes Merkmal, jede Kennzahl und jedes Störbild, das sich geändert hat (7i). | 752 Tests in 60 bis 90 s (`make test-parallel`) | erfüllt |
| W6 | Ein Helfer oder ein gemeinsames Modul wird geändert, aber die Version nicht erhöht. | Der Commit bricht ab; jede Version steigt je Commit um höchstens eine Stufe. | `tools/versions_pruefung.py` im pre-commit-Hook (3b) | erfüllt |

### Flexibilität (mittel)

Lässt sich das Programm in anderen Umgebungen betreiben und an andere Einsätze anpassen?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| X1 | Betrieb auf einer Synology NAS (x86\_64 oder ARMv8) im Container Manager | Container `enams` startet mit eingehängten Ordnern; Konfiguration und Daten überstehen Updates. | getestet auf Linux-Rechner; NAS noch nicht | teilweise |
| X2 | Einsatz außerhalb Deutschlands | Wetter kommt von Open-Meteo statt Bright Sky, Gewitter von den Flughäfen des Landes; DCF77-Erwartungswerte passen zur Region. | Wetter und Gewitter umgesetzt; Erwartungswerte bisher nur Süddeutschland (8) | teilweise |
| X3 | Ein Gerät ohne Netzwerkzugang | Auswertung allein aus den Tages-ZIPs; Gerätedaten fehlen mit Begründung. | Datei-Import (4a) | erfüllt |
| X4 | Daten sollen das eigene Netz nicht verlassen. | Cloud-Modell wird durch ein lokales ersetzt, mit derselben Prüfung und demselben Bericht. | `--model qwen4` (7d) | erfüllt |
| X5 | Auswertung vieler Stationen über die zentrale ENAMS-Datenbank | Ein weiterer Zugang liefert dieselben Tagesdaten, Auswertung und Bericht bleiben gleich. | nicht umgesetzt, Zugang und Schema ungeklärt (8b) | offen |

### Betriebssicherheit (mittel)

Kann das Programm Schaden anrichten, an den Messdaten des Geräts oder durch falsche Schlüsse im Bericht?

| ID | Szenario | Erwartete Reaktion | Maß | Stand |
| --- | --- | --- | --- | --- |
| B1 | Die Auswertung greift auf die Gerätedatenbank zu; der Gerätebenutzer „enams“ darf auch löschen. | Jede Sitzung ist schreibgeschützt, es gibt nur SELECT-Abfragen; die Messdaten auf dem Gerät können nicht verändert werden. | `SET SESSION TRANSACTION READ ONLY` (4a) | erfüllt |
| B2 | Eine Prüfung ist unsicher, z. B. die Zahlenprüfung der Interpretation schlägt fehl. | Lieber keine Aussage als eine ungeprüfte: Das Programm lässt den Text weg und sagt, warum. | F2, Z1 | erfüllt |
| B3 | Ein Bericht wird als Beleg gegen einen vermuteten Störer in der Nachbarschaft verwendet. | Der Bericht trennt Messung und Interpretation, nennt Unsicherheiten („Abschätzung“, „nicht kalibriert“) und formuliert negative Ergebnisse als „nicht erkannt“ statt „ausgeschlossen“. Eine Störquelle wird erst nach Bestätigung durch einen Eingriff benannt. | Regeln der Systemanweisung (7d); Benennung nach Eingriff nicht umgesetzt (8b) | teilweise |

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
  - Dateien liefert er nur als Berichtsdateien (am Namen erkannt, 7d) aus den Ausgabeordnern. Die Links der Seite haben die Form `/datei/<absoluter Pfad>` (ab Programmversion 0.20.0), damit relative Links zwischen Bericht und Anhang-Dokument im selben Ordner funktionieren.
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
  also genau das, was die Auswertung gefunden hat, auch was unter der Schwelle für den Bericht liegt (7k). Die Messwerte kommen aus den Tages-ZIPs (RMS und Peak). Ihre SHA-256 werden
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
  Einschränkung: Der Bericht speichert seine Vorkommen nicht selbst (7h, 8b), die Historie enthält bisher nur
  geprüfte Merkmale.

## 7o. Bewertung der Analyse-Helfer

`python -m enams.bewertung` (ab Programmversion 0.63.0) begleitet die Entscheidung, welcher Helfer reif für den Bericht ist. Die
Prüfansicht (7n) prüft einzelne Merkmale eines Berichts; die Bewertung prüft einen Helfer über alle Einsätze, in Runden und mit
einem Gesamturteil.

```sh
python -m enams.bewertung prepare --helper luecken --helper dcf77   # neue Runde, Messdaten nur einmal geladen
python -m enams.bewertung serve                                     # Seite auf http://127.0.0.1:8767/
python -m enams.bewertung results --helper luecken                  # Urteile der letzten Runde, mit --json alle Angaben
```

- **Runde vorbereiten (`vorbereiten.py`):** Der Helfer läuft über jeden Einsatz aller Stationen im Ordner der Tagesdateien, mit denselben
  Eingaben wie im Bericht (`helfer.__main__.baue_kontext`). Wetter, Gewitter und Gerätedatenbank fragt `prepare` nur mit `--fetch-weather`
  bzw. `--check-database` ab. Je Station gilt der neueste Gesamtexport der App, der Einsätze enthält. Tage ohne Einsatz
  bilden eine eigene Quelle mit dem Ersatzstandort.
- **Reihenfolge der Fälle:** reihum über Einsätze und Kategorien, darin lange und kurze Fälle gemischt. Schon die ersten 20 geben so einen
  Querschnitt; die Seite lädt je 20 weitere nach.
- **Vergleich mit der letzten Runde:** Maß ist der gemeinsame Anteil der Zeit- und der Frequenzbereiche (Schnitt durch Vereinigung, der
  kleinere von beiden). Ab 90 % ist es derselbe Fall, und das Urteil gilt weiter. Ab 20 % gilt er als geändert und ist neu zu beurteilen; die Seite
  zeigt das frühere Urteil. Fälle ohne Nachfolger stehen als verschwunden auf der Seite: bei Fehlalarmen erwünscht, bei echten Störern ein Rückschritt.
- **Seite (`server.py`, `seite.html`):**
  - Übersicht aller Helfer mit Version, Stand, Trefferquote und nächstem Schritt.
  - Je Fall Wasserfall, Spektrum und Pegelverlauf auf gemeinsamen Achsen, mit Zeiger, Vergrößern, anderem Band und anderer Station. Der
    Pegelverlauf eines Kamms vergleicht seine Linien mit der Mitte zwischen ihnen, denn im Median eines Bands sind schmale Linien nicht
    zu sehen. Die Farben passen sich auf Wunsch an den Ausschnitt an.
  - Spektrum zu einem Zeitpunkt (ab 0.67.0): ein Klick in den Wasserfall oder der Regler an seinem oberen Rand wählt eine Messung, darunter
    erscheint ihr Spektrum mit den Medianen der erkannten und der übrigen Zeit. Bis zu drei Zeitpunkte lassen sich festhalten und
    einzeln ein- und ausblenden; mehr Farben wären nicht sicher zu unterscheiden. Jede Kurve hat höchstens 1000 Punkte, je Punkt den
    höchsten Wert (`/api/spektrum`). Bei breitem Ausschnitt liegt eine einzelne Messung dadurch über dem Median; die Seite weist darauf hin.
  - Urteil je Fall: echter Störer, echtes Signal, aber kein Störer, Fehlalarm oder unklar; bei Kategorien anderer Art „trifft zu“ und „trifft zu, aber für den
    Bericht unwichtig“. Dazu falsche Abgrenzung, Notiz und fehlende Daten. Jede Eingabe wird sofort gespeichert.
  - Ganze Tage als Wasserfall, ausgeblendet, bis man sie aufklappt. Ein aufgezogenes Rechteck wird zu einem Eintrag „nicht erkannt“.
    In der nächsten Runde zeigt die Seite, welcher Fall sich damit überschneidet.
  - Gesamturteil: reif, nachbessern, zurückstellen oder streichen, mit Begründung. Es gilt für die aktuelle Runde.
- **Trefferquote:** bestätigte Fälle geteilt durch alle mit eindeutigem Urteil. Echte Signale, die kein Störer sind, zählen gegen den
  Helfer. Eine Mindestquote gibt es nicht, der Nutzer entscheidet.
- **Ablage:** `daten/bewertung.sqlite` (nicht versioniert, `speicher.py`). Die Urteile der Prüfansicht zählen hier nicht mit, und die Historie des
  Berichts (7h) kennt die neuen nicht.
- **Zugriff:** Der Server lauscht nur auf 127.0.0.1. Die Prüfungen von Host, Ursprung und Inhaltstyp teilt er mit der Weboberfläche (7m)
  in `enams/webserver.py`. Die Seite lädt nichts aus dem Internet.

## 8. Offene Punkte

- Qualitätsszenarien mit Stand „offen“ oder „teilweise“ (7l): I2, I5, K3, L2, L5, S6, X1, X2, X5, B3
- Sprachmodell: Qualität der Texte an echten Wochenberichten vergleichen. OpenAI ist noch nicht mit echtem Zugang getestet. Lokal ist eine Grafikkarte nötig, damit ein Bericht nicht über eine Stunde dauert
- DCF77: Erwartungswerte für weitere Regionen außer Süddeutschland festlegen
- Störbilder (7k): Tagesrhythmus als Scheinkopplung ausschließen
- Analyse-Helfer: jeden Helfer einzeln bewerten (7o) und wieder einschalten, Punkte V01 bis V17 in 8a (V13 und V14 entfallen)
- Sichtbare Linien, Pausen eines Kamms und Umkehrtest (7b, 7i, 7j): Schwellen an weiteren Einsätzen bestätigen; gewählt sind sie an 14 Tagen bei DR4W
- Muster-Helfer (7i): Schwellen an weiteren Einsätzen prüfen, vor allem mit bekannten Quellen (PV-Anlage, PLC, Gewerbe); bisher nur Station 332 über drei Wochen
- Berichtsvorlage: Abschnitt 2 verweist auf „Fotos und Beschreibung des Aufbaus“ in Abschnitt 6, der Bericht kann aber keine Fotos aufnehmen (8b)

### 8a. Verifikation der Analyse-Helfer

Stand 2026-12-23: Geprüft ist bisher nur dcf77 (V04); alle übrigen Helfer sind noch nicht an echten Messdaten systematisch verifiziert. Die automatischen Tests sichern den Code ab, sie belegen aber nicht, dass ein gemeldetes Merkmal fachlich stimmt. Jeder Punkt wird einzeln abgearbeitet; oben stehen die Helfer mit den meisten Merkmalen im Bericht DR4W vom 14. bis 23.12.2026.

**Vorgehen seit 2027-01-01:** Die Helfer werden nacheinander mit `python -m enams.bewertung` bewertet (7o), zuerst luecken, dcf77 und raster, eingriffe und
das Störbild-Verfahren zuletzt. Bis zu seiner Freigabe ist ein Helfer abgeschaltet (7i); freigegeben sind bisher luecken (V08) und dcf77 (V04). Ist ein Helfer reif, wird er eingeschaltet und steigt auf 1.0.0, falls er
noch darunter liegt; das Ergebnis steht dann beim Punkt. Solange Störbilder abgeschaltet sind, stehen Störer-Merkmale nur im Protokoll. Mit dem ersten
freigegebenen Helfer für Störer ist zu entscheiden, wie der Bericht sie bis dahin zeigt.

**Früheres Vorgehen je Helfer:**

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
  Verbleibende Schwächen: einzelne schwache Treffer mit 2–3 Messungen, neu dabei 9,01 und 95,2 kHz. Der 86,03-kHz-Kamm auf 10 m (Kronach, Station 331) erscheint bei der Suche über den ganzen Messbereich weder mit 0.6.1 noch mit 0.7.0. Mehrere Kämme je Suchfenster zu suchen ergab in einzelnen Messungen Scheinkämme (am 17.12. sieben zusätzliche) und war deshalb verworfen.
  **Neu in 0.9.0 (2026-12-31):** Suche in Stundenmitteln (7i). Dort sind mehrere Kämme je Fenster unproblematisch, die Kontrolle auf der verbogenen Achse zeigt kaum Scheinkämme. Bei DR4W kommen Kämme hinzu, die bis 0.8.1 fehlten: 242,44 kHz (15, 12 und 10 m, 199 h an allen 14 Tagen, 16 bis 7 UTC), 79,4 kHz (20 m, 10 kHz breite Linien, 169 h) und rund 345 kHz (10 m). Der Kamm auf 80 m hat 20,0 kHz Abstand. Den 86-kHz-Kamm in Kronach findet die Suche jetzt auch über den ganzen Messbereich (86,04–86,27 kHz, 14.11. 15:10–18:00 UTC); 10 m nennt sie nicht als betroffen, weil er dort nur in einer Stunde Linien hat. Der Punkt bleibt offen: Die neuen Kämme sind an den Messdaten geprüft, aber keiner Quelle zugeordnet, und die Schwellen brauchen eine Bestätigung an anderen Wochen.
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
- [x] **V04 dcf77** (GERAETEFEHLER\_PEGELEINBRUCH, REFERENZSENDER\_AUS): Abschaltungen gegen veröffentlichte Abschaltzeiten des Senders halten; Gerätefehler und Senderausfall richtig unterschieden?
  Geprüft 2026-12-23, Version 1.0.0, Station 332, 14.11.–23.12.2026 (5587 Messungen, Raster 10 min): Pegel gegen die offiziellen Messdaten auf enams.de abgeglichen, erzeugte Diagramme plausibilisiert; keine Korrekturen am Helfer nötig.
  REFERENZSENDER\_AUS gegen das [Abschaltprotokoll der PTB](https://www.ptb.de/cms/fileadmin/internet/fachabteilungen/abteilung_4/4.4_zeit_und_frequenz/4.42/time_bulletins/dcf/log_2026.dcf) (Abschaltungen über 2 min, UTC): 27 Abschaltungen im Zeitraum, 21 davon mit mindestens einer Messung darin. **Bestätigt:** 15 Abschaltungen, alle ab 15 min Dauer (30.11. 00:42–04:12, 08:33–08:59; 01.12. 12:48–13:02; 06.12. 09:12–10:24; 07.12. 01:56–03:00; 08.12. 12:05–14:55, 21:15–21:57; 09.12. 04:13–04:40 sowie sieben kurze); 68 von 76 Messungen innerhalb einer Abschaltung gemeldet. **Verworfen:** 0, jede gemeldete Messung liegt in einer veröffentlichten Abschaltung. **Übersehen:** 6 kurze Abschaltungen von 3–13 min (17.11. 10:31–10:40, 11:00–11:03; 07.12. 10:46–10:51; 08.12. 07:59–08:05, 08:35–08:47, 21:09–21:12): Die Messung liegt am Rand der Abschaltung oder zeigt einen normalen Träger, einmal ist zugleich das Rauschen erhöht (07.12. 10:50, +18 dB); am Rand einer langen Abschaltung ebenso 08.12. 14:40 (Rauschen +8 dB). Bei 10 min Raster ist das zu erwarten. Messungen mit nur um 8–10 dB abgesenktem Träger (z. B. 30.11. 00:50, 06.12. 09:00) liegen ebenfalls in Abschaltungen; die Einordnung als „Referenzsender aus“ ist dort richtig.
  GERAETEFEHLER\_PEGELEINBRUCH (27.11., 14.12., 19.12., 23.12.) liegt außerhalb aller PTB-Abschaltungen; Gerätefehler und Senderausfall sind richtig unterschieden. Korrektur 2027-01-01: Die Einbrüche bei DR4W am 14., 19. und 23.12. fallen in den protokollierten eigenen Funkbetrieb und sind kein Gerätefehler. Die Auswertung blendet diese Zeiten inzwischen aus, der Helfer meldet sie nicht mehr. Das Protokoll enthielt beim Abruf am 23.12.2026 keine Einträge nach dem 09.12.; der Helfer meldet danach ebenfalls keine Abschaltung.
  Erneute Bewertung 2027-01-01 (7o) in drei Runden: Version 1.2.0 ist **reif** und seitdem eingeschaltet. Ergebnis der ersten Runde: DCF77\_BANDBREITENABWEICHUNG bringt keinen Nutzen und ist seit 1.1.0 gestrichen (7e).
  **Zweite Runde (1.1.0, Stationen 331 und 332, 13.11.–27.12.2026, 8733 Messungen):** 16 Fälle, 10 treffen zu, 3 Fehlalarme, 3 unklar. In allen strittigen Fällen war der Träger nur schwächer, nicht weg. Zweite Referenz neben der PTB sind die Empfangsprotokolle von [dcf77logs.de](https://dcf77logs.de/logs) (eine Datei je Tag, eine Zeile je empfangene Minute); jede der 27 PTB-Abschaltungen erscheint dort als Lücke, und alle Lücken ab 3 min liegen in einer PTB-Abschaltung.
  Die Messungen bilden zwei getrennte Gruppen: Träger 17 bis 38 dB unter dem Median (84 Messungen, alle in einer Abschaltung nach beiden Referenzen) und 6 bis 12 dB (11 Messungen, 10 davon in einer PTB-Abschaltung; am 21.12. 22:10 lief der Sender nach dcf77logs.de ohne Unterbrechung). Ab 1.2.0 meldet der Helfer deshalb erst ab 15 dB; jede Schwelle von 12 bis 17 dB ergäbe dasselbe. Das Rauschen ist keine Bedingung mehr: Bis 1.1.0 musste es auf 6 dB genau normal sein, dadurch fehlten 01.12. 12:10 (Kronach), 06.12. 09:40 und 08.12. 14:40 (Bayreuth). Der nur schwächere Träger am Rand von Abschaltungen entfällt (oben noch als richtig eingeordnet).
  **Dritte Runde (1.2.0):** 13 von 13 Fällen bestätigt (12 Abschaltungen, 1 Gerätefehler), 0 verworfen, 0 übersehen. Die drei Fehlalarme der zweiten Runde sind verschwunden.
  **Grenze:** Die Schwelle ist an denselben Daten gewählt, an denen sie geprüft ist. Vom 09.12. mittags bis zum 27.12. zeigt dcf77logs.de keine Abschaltung, und der Helfer meldet dort auch keine; eine Bestätigung an einer späteren Abschaltung steht aus.
- [ ] **V05 linien** (OBERWELLEN\_TAKTFREQUENZ): Grundfrequenz und Schaltzeiten an einer bekannten Quelle nachmessen; Zuordnung der Wirkung in den Bändern prüfen
- [ ] **V06 kanten** (PLATEAU\_KANTEN): Kanten und Notches im Spektrum ansehen: technische Quelle (PLC, VDSL) oder Bandgrenze, Rundfunkband, Geräteeigenschaft?
- [ ] **V07 sprung** (PEGELSPRUNG\_DAUERHAFT): Bleibt die Stufe wirklich bestehen, und gibt es eine Ursache (Umbau, neues Gerät, Ausbreitung)? Ändert sich der Pegel an einer anderen Station ebenso?
  Vorab aus der Umsetzung von 0.3.0 ([CHANGELOG](../CHANGELOG.md)): 40 m am 20.12.2026 ist das Ende eines Contests und entfällt ab 0.4.0; die Stufen vom 22. bis 30.11.2026 in Kronach (160, 80, 60 m) haben wahrscheinlich eine großräumige Ursache.
- [x] **V08 luecken** (KEINE\_MESSDATEN, SYSTEMATISCHE\_LUECKE): Gemeldete Lücken gegen Tages-ZIPs und Gerätedatenbank zählen; Ergänzungen richtig berücksichtigt?
  Bewertet 2027-01-01, Version 0.1.3, **reif**, seitdem 1.0.0 und eingeschaltet. Stationen 331 (Kronach, 14.11.–02.12.2026) und 332 (13.11.–27.12.2026, mit Bayreuth und DR4W), 64 Messtage: 16 von 16 Fällen bestätigt, 0 verworfen, 0 übersehen, alle Zeiten gut abgegrenzt.
  Gegenrechnung: Vorhandene Messungen und gemeldete Lücken ergeben in allen vier Zeiträumen genau die Sollzahl innerhalb des Einsatzes (2736, 432, 3822 und 2216). Ergänzungen aus der Gerätedatenbank waren nicht Teil der Bewertung.
  Korrigiert in 1.0.0: Fünf der 16 Lücken beginnen erst nach dem Abruf der Tagesdatei (331 am 02.12. ab 18:40, 332 am 13., 14. und 15.11. ab 23:00 und am 27.12. ab 20:20 UTC). Sie heißen jetzt „noch nicht abgerufen“ und sind ein Hinweis statt einer Warnung (7f); die übrigen elf sind unverändert.
- [ ] **V09 eingriffe** (EINGRIFF\_WIRKUNG): Umkehrtest an Ein-/Aus-Versuchen mit bekannter Quelle nachrechnen; auch Paare ohne nachweisbare Umkehr einbeziehen; ab 0.4.0 auch die zeitgleichen Merkmale: Trefferquote bei Quellen, die bekannt sind, und Zahl zufälliger Treffer
  Vorab aus der Umsetzung von 0.6.0 (7j): Drei Paare bei DR4W sind nachgewiesen, alle an der Netzwerkverbindung der Station. Alle Schwellen sind an diesem Zeitraum gewählt und brauchen eine Bestätigung an einem anderen Einsatz.
- [ ] **V10 tagesgang** (SOLAR\_WECHSELRICHTER, DAEMMERUNGSSTOERER, WIEDERKEHRENDER\_STOERER): Einsatz mit bekannter PV-Anlage auswerten; Verwechslung mit dem natürlichen Tagesgang der Ausbreitung ausschließen
  Vorab aus der Umsetzung von 0.3.0 ([CHANGELOG](../CHANGELOG.md)): Drei tägliche Quellen sind noch nicht bestimmt (Ortszeit): 80 m in Bayreuth abends ab etwa 19:20 Uhr, im Dezember ab 17:00 Uhr; 160 m in Kronach abends ab 17 bis 19 Uhr; 15 m in Kronach von etwa 07:10 bis 22:10 Uhr
- [ ] **V11 breitband** (KURZER\_BREITBANDIMPULS, BREITBAND\_EREIGNIS, BREITBAND\_NEIGUNG): Ereignisse gegen Gewitterdaten und Eingriffe halten; Form und Neigung am Spektrum nachvollziehen
  Vorab aus der Umsetzung von 0.4.0 (7d, [CHANGELOG](../CHANGELOG.md)): Vom 14.11. bis 25.12.2026 meldete kein Flughafen im Umkreis der Messorte ein Gewitter. Der Hinweis auf Gewitter lässt sich erst mit Messungen aus der Gewittersaison prüfen.
- [ ] **V12 streuung** (ERHOEHTE\_STREUUNG): Gemeldete Tage und Nächte ansehen: technische Ursache, Gewitter oder Ausbreitung? Nächte unter 10 MHz mit einer zweiten Station vergleichen (25.11. und 27./28.11.2026 in Bayreuth waren auch an Station 331 in Kronach unruhig; offen sind 14./15.11., als beide Stationen in Kronach standen, und die Abende 12., 19. und 21.12. bei DR4W). Schwelle an ruhigen Tagen prüfen
- [ ] **V15 zeitversatz** (ZEITVERSATZ\_MSTART): Gemeldete Sprünge gegen M\_Start und M\_Times in der Datenbank halten
- [ ] **V16 kalibrierung** (KALIBRIERABWEICHUNG): Bericht mit Gerätedatei und Datenbankwerten desselben Tages erzeugen und die Abweichung nachrechnen
- [ ] **V17 standort** (STANDORT\_UNBEKANNT): Je ein Bericht mit und ohne Standort im Gerätebuch: Meldung erscheint nur ohne Koordinaten
- [ ] **V18 bloecke** (BREITBANDIGE\_AUSSENDUNG, RAUSCHBUCKEL): Aussendungen an einem Empfänger mit hoher Zeitauflösung oder bei der Bandwacht prüfen; Rauschbuckel durch Abschalten vor Ort einer Quelle zuordnen
  Vorab aus der Umsetzung von 0.1.0 (7i): Zwei Stationen sahen auf 40 und 15 m 84 bis 98 % der Blöcke gleichzeitig, bei verschobenen Zeiten 2 bis 3 %. Die Rauschbuckel sind an drei Fällen eingestellt.

### 8b. Nicht umgesetzte Ideen

Diese Ideen stammen aus früheren Entwürfen. Keine davon ist beauftragt oder begonnen. Wird eine umgesetzt, zieht ihre Beschreibung in den passenden Abschnitt um.

**Datenzugriff und Betrieb**

- **Zentrale ENAMS-Datenbank:** alle Stationen über einen zweiten Zugang auswerten (4a). Zugang, Zugangsdaten und Schema sind nicht geklärt.
- **Schnellerer Zwischenspeicher:** eingelesene Tage in einem spaltenorientierten Format wie Parquet ablegen. Bisher speichert das Programm nur die Treffer der Kammsuche (7i).
- **Automatische Wochenberichte:** jeden Montag ein Bericht für die Vorwoche und jeden Einsatz mit Messungen. `report.raw_data_zip_automatic` ist dafür vorgesehen und hat noch keine Wirkung. Bis dahin startet `python -m enams.bericht --weeks` die Berichte von Hand.
- **Vergleich zweier Einsätze** derselben Station oder mehrerer Standorte.
- **Vergleich mehrerer Stationen (M10):** braucht mehrere ENAMS-Empfänger, bewusst ausgenommen (7i).

**Interaktive Auswertung im Web**

Die Weboberfläche startet bisher nur Berichte (7m). Der erste Entwurf sah eine Auswertung im Browser mit FastAPI und Plotly vor:

- **Diagramm je Band (6):** eine Linie je Messzeitpunkt mit der Rural-Kurve als Referenz, Linien einzeln ein- und ausblendbar.
- **Vorauswahl auffälliger Linien:** drei umschaltbare Methoden, nämlich Abstand zur Rural-Kurve, Abstand zum eigenen Median und Rauschboden statt Spitzen. Abweichungen finden heute die Helfer (7i).
- **Anklickbare Merkmale (7f):** Ein Klick in der Liste springt zur Zeit im Diagramm.
- **Umschalten** zwischen Farbskala über Rural und absolutem Pegel im Wasserfall sowie zwischen RMS und Peak.
- **Web-Formular** für die Angaben zum Bericht, mit Fotos des Aufbaus (7d).
- **„Protokoll seit Bericht geändert“:** Hinweis, wenn sich das Eingriffsprotokoll eines schon berichteten Zeitraums ändert (7j).

**Bericht und Diagramme**

- **Tagesspektren** mit drei Bandbreiten und Peak-Werten (7c, Abbildung 6) und **Pegelverlauf je Band** (7j, Abbildung 9). Beide zeichnen bisher nur die Abbildungsskripte.
- **Tagesmuster:** Heatmap aus Tageszeit und Band über viele Tage (7a).
- **Tagesübersicht dB über Rural** über den ganzen Messbereich wie auf enams.de, mit einstellbarer Glättung (9). Das Glättungsverfahren der Vorlage ist nicht bekannt.
- **Umweltdaten in Diagrammtiteln** (9).
- **Abschaltzeiten von DCF77** als Annotation in der Antennenprüfung (7e).
- **Übersetzung:** Texte der Vorlage als Textbausteine mit Schlüssel, z. B. für Englisch (7g).
- **Barrierefreies PDF** mit Strukturangaben (7l, I5) und **digitale Signatur** (7l, S6).

**Erkennung und Wissensdatenbank**

- **Nutzsignale:** Die Kategorien NUTZSIGNAL\_FT8 und NUTZSIGNAL\_CONTEST stehen im Katalog, haben aber keinen Helfer (7h). Dazu gehören ein Contest-Kalender als Annotation und Masken für bekannte Nutzfrequenzen (4c).
- **Vorkommen aus jedem Bericht speichern** und die Historie je Kategorie im Bericht nennen, z. B. „an dieser Station 12-mal seit 23.11.2026, 10 bestätigt“ (7h). Bisher entstehen Vorkommen nur aus den Urteilen der Prüfansicht (7n).
- **Störquelle:** ein Störbild einem Gerät zuordnen, sobald ein Eingriff es bestätigt (7k).
- **Rangfolge für Linien und Kämme:** Ihre Höhe über dem Rauschboden steht bisher nur dort, wo es keine Priorität gibt (7k).
- **Zerlegung in Teilquellen (F12):** nichtnegative Matrixfaktorisierung aus dem Nachschlagewerk (7i).

## 9. Referenzdiagramme (enams.de)

Bereitgestellte Diagramme der bestehenden Auswertung (Station MST\_ID 332, 30.11.2026) als Vorlage:

- **Wasserfall Fa:** X-Achse Zeit 0–24 UTC, Y-Achse Frequenz 0–31 MHz, Farbe = ITU-Rauschzahl Fa in dB über Rural, feste Skala −5 bis 40 dB.
- **Tagesübersicht dB über Rural:** vier Diagramme pro Tag mit je sechs Stundenlinien (00–05, 06–11, 12–17, 18–23 UTC), gesamter Frequenzbereich, b = 305 Hz, Kurven geglättet; Hilfslinien City (+9,6 dB), Residential (+5,3 dB) und Rural (0 dB) bis 30 MHz.
- **Absolutes Spektrum:** ein Messzeitpunkt, Feldstärke in dBµV/m, drei Bandbreiten 1,52 / 2,75 / 9,15 kHz; Titel mit Umweltdaten.

Übernommen sind die Linien City und Residential (`enams/referenz.py`) und die feste Farbskala der Rauschzahl Fa im Wasserfall. Tagesübersicht, Glättung und Umweltdaten im Titel sind nicht umgesetzt (8b).

## 10. Dokumentation: Abbildungen und Build-Pipeline

Das Architekturdokument bleibt Text (Markdown), damit es in Git versioniert und verglichen werden kann. Für das Review erzeugt eine Pipeline daraus eine lesbare Fassung mit gerenderten Diagrammen und Bildern.

**Konventionen**

- Architekturdiagramme als PlantUML-Quelltext in Codeblöcken mit Sprache `plantuml`. Jede Quelle beginnt mit `@startuml <name>` (wird Dateiname der Grafik) und hat einen `title` (wird Bildunterschrift). Auf GitHub erscheinen diese Blöcke als Quelltext; gerendert werden sie von der Pipeline.
- Beispielbilder als PNG unter `docs/bilder/`, Dateiname klein und ohne Leerzeichen. Der Dateiname steht im Alternativtext, z. B. `![Abbildung 4 – … (wochenvergleich_80m_kw48.png)](bilder/wochenvergleich_80m_kw48.png)`.
- Vor jedem Diagramm und Bild steht eine fette Bildunterschrift „Abbildung n – …“ mit der Kernaussage in einem Satz, damit das Dokument auch ohne Rendering lesbar bleibt.
- Die Daten hinter jedem Bild liegen als Text vor: Erzeugungsskript in `docs/skripte/`, Eingangsdaten sind die Testdaten von Station 332, die Kennzahlen stehen im Fließtext. Bilder werden nur neu erzeugt, nie von Hand bearbeitet.
- Die Skripte nutzen das Paket `enams` (seit 13.12.2026): Laden und Auswerten wie im Bericht über `enams.bericht.erzeugen.analysiere` (gemeinsamer Teil `docs/skripte/_gemeinsam.py`), Abbildungen 4, 5 und 7 sind die Diagrammfunktionen des Berichts, Abbildungen 6 und 9 zeichnen Darstellungen, die der Bericht noch nicht hat, mit Daten, Merkmalen und Markern aus dem Paket. Testdaten aus `ENAMS_TESTDATEN` (Makefile liest `.env`) oder `testdaten/`, nur `config.default.json`, ohne Wetterdaten: gleiche Bilder auf jedem Rechner, kein Internet nötig. Aufruf einzeln: `python3 -I docs/skripte/week80.py <Zielordner>`.

**Pipeline**

| Schritt | Werkzeug | Ergebnis |
| --- | --- | --- |
| 1. Quelle | `docs/architektur.md` im Repository | versionierter Text |
| 2. Bilder | `make bilder`: Skripte in `docs/skripte/` erzeugen die PNGs mit dem Paket `enams` aus den Testdaten | `docs/bilder/*.png` |
| 3. Diagramme | Pandoc mit Lua-Filter `docs/pipeline/plantuml.lua`: jeder `plantuml`-Block → `plantuml -tsvg` | `build/diagramme/*.svg` |
| 4. HTML | Pandoc mit Inhaltsverzeichnis, CSS, alle Bilder eingebettet | `build/architektur.html` (eine Datei) |
| 5. PDF | WeasyPrint aus der HTML-Fassung (dieselbe Engine wie der Einsatzbericht), Seitenzahlen „Seite X von Y“ | `build/architektur.pdf` |
| 6. Automatik | GitHub Actions bei jeder Änderung unter `docs/` | HTML und PDF als Build-Artefakt |

- Alle Werkzeuge stecken in einem eigenen Container (`Dockerfile.docs`: Pandoc, PlantUML mit Java und Graphviz, WeasyPrint); lokal reicht `make docs` bzw. `docker run --rm -v "$PWD":/work enams-docs`.
- Der Container baut auf Debian Trixie auf (Pandoc 3.1), weil Bookworm mit Pandoc 2.17 `--embed-resources` noch nicht kennt. pydyf ist festgelegt, weil WeasyPrint 62.3 nur mit Versionen bis 0.10 läuft. Das PDF entsteht aus der HTML-Fassung, weil WeasyPrint beim Aufruf über Pandoc die Bilder aus `docs/bilder/` nicht findet.
- `docs/pipeline/bilder_verknuepfen.py` stellt Bildverweise eines Exports aus Claude Docs auf `docs/bilder/` um. Für den normalen Ablauf ist es nicht nötig.

Quelltexte: [plantuml.lua](pipeline/plantuml.lua), [stil.css](pipeline/stil.css), [Makefile](../Makefile), [Dockerfile.docs](../Dockerfile.docs), [docs.yml](../.github/workflows/docs.yml).

## 11. Dateien im Projekt

Code und Konfiguration sind hier nicht abgedruckt, maßgeblich sind die Dateien selbst. Alle Werte der Konfiguration mit ihren Voreinstellungen zeigt [config.default.json](../config.default.json), den Einstieg in Bedienung und Einrichtung das [README](../README.md).

```text
Auswerteprogramm/
├── README.md, CHANGELOG.md  Bedienung; Änderungen je Version
├── config.default.json      Voreinstellungen, ohne Zugangsdaten
├── config.local.json        beim ersten Start angelegt, nicht im Repository
├── Makefile                 Tests, Prüfungen, Referenz, Bilder, Dokumentation
├── Dockerfile, docker-compose*.yml    Betrieb im Container (7m)
├── Dockerfile.docs          Container für die Lesefassung der Dokumentation (10)
├── enams/
│   ├── modell.py            gemeinsames Datenformat der Spektren, Messzeitraum
│   ├── konfig.py            Konfiguration laden und mischen, Standort-Default
│   ├── quellen/
│   │   ├── csv_dateien.py   Tages-ZIP mit RSFS/PSFS
│   │   ├── datenbank.py     ENAMSpublic: aligneddata, alignmentdata
│   │   ├── tagesdateien.py  Abgleich: Tages-ZIPs aus der Datenbank schreiben, ergänzen
│   │   ├── geraetebuch.py   Gerätebuch (JSON-Export der App, 4d)
│   │   ├── app_export.py    Exporte der App gegen das JSON-Schema prüfen; schemas/
│   │   ├── wetter.py        Wetterdaten (Bright Sky, Open-Meteo)
│   │   ├── kp_index.py      Kp-Index und Ap (GFZ Potsdam)
│   │   ├── gewitter.py      Gewitter in der Umgebung aus den Meldungen der Flughäfen (IEM)
│   │   └── webdienst.py     Abruf und Einlesen gespeicherter Dateien für diese drei Dienste
│   ├── abruf.py             Abgleich Gerätedatenbank -> Tages-ZIPs (Kommandozeile)
│   ├── geraetedaten.py      Kalibrierdatum, Gerätesoftware, Umweltdaten für den Bericht (4a)
│   ├── referenz.py          Rural/ITU-R P.372, Bandbreiten, Sonnenstand
│   ├── dcf77.py             Antennenprüfung
│   ├── spektrum.py          Spektren je Bandbreite in dB über Rural
│   ├── zeitreihen.py        gemeinsame Funktionen für Messreihen (Bandpegel, Kanten, …)
│   ├── tagesauszug.py       je Tag: Rauschen neben den Bändern, Linienkandidaten, Blöcke
│   ├── linienhoehe.py       Höhe einer Linie über ihrer Umgebung (7b, 7i)
│   ├── zwischenspeicher.py  gespeicherte Treffer der Kammsuche (7i)
│   ├── merkmale.py          Merkmale (Klasse Merkmal, feste Felder), Plausibilitätsprüfung
│   ├── texte.py             Beschreibungen der Merkmale als Fließtext und Gliederung
│   ├── erkenner.py          Kontext mit den Messdaten, Lauf aller Helfer
│   ├── helfer/              versionierte Analyse-Helfer und ihre Kommandozeile (7i)
│   ├── stoerbilder.py       Störbilder, Priorität und Doppelmeldungen (7k)
│   ├── frequenzliste.py     bekannte Frequenzen laden und prüfen (7h)
│   ├── wissen.py            Wissenskatalog, Vorkommen (SQLite), Historie, KI-Kontext
│   ├── protokoll.py         Eingriffsprotokoll vor Ort (SQLite, Historie, Import)
│   ├── diagramm_marker.py   Marker ohne Überlappung
│   ├── bericht_id.py        UUID v7, Dateinamen, SHA-256
│   ├── bericht/             Einsatzbericht: Daten, Kennzahlen, Diagramme, Glossar,
│   │                        Änderungshistorie, KI-Interpretation; Vorlage in vorlage/
│   ├── pruefansicht/        Prüfansicht der Merkmale und Urteile (7n)
│   ├── bewertung/           Bewertung der Analyse-Helfer in Runden, mit lokaler Seite (7o)
│   ├── webserver.py         Zugriffsprüfung und Antworten der beiden Weboberflächen
│   └── starter/             Weboberfläche zum Starten der Berichte (7m)
├── wissen/                  kategorien/ mit 27 Katalogeinträgen, frequenzliste.yaml
├── vorlagen/                Formular, Eingriffsprotokoll, Umgebungsdatei für Docker
├── tools/                   Geheimnis- und Versionsprüfung für Git-Hooks und CI (3b)
├── .githooks/, .github/     pre-commit, pre-push; Prüfung und Dokumentation in GitHub Actions
├── docs/                    Architektur, Bilder, Skripte, Pipeline
└── tests/                   Tests, Ergebnisvergleich mit Referenz in referenz/
```
