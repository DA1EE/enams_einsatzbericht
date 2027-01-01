# Changelog

Dieses Changelog enthält die Versionsgeschichte aller Teile der ENAMS-Auswertung. Den aktuellen Aufbau beschreibt das [Architekturdokument](docs/architektur.md).

- Programm, Berichtsvorlage, Störbild-Verfahren, Grundlagen, Frequenzliste und jeder Analyse-Helfer haben eigene Versionsnummern. Die Regeln dafür stehen im Architekturdokument (7i), der pre-commit-Hook prüft sie (3b).
- Wer eine Version erhöht, ergänzt hier den Eintrag. Ein Test bricht ab, wenn die aktuelle Version eines Teils fehlt.
- In jedem Teil steht die neueste Version oben. Das Datum ist das des Commits.
- Angaben wie 7i oder 8a meinen Abschnitte des Architekturdokuments, „Schritt 4a“ einen Schritt der Beschreibung des Helfers in 7i.
- Ältere Einträge nennen Optionen, Schlüssel und Abschnitte des Berichts so, wie sie damals hießen.

## Programm

**0.67.0** (2027-01-01): Die Bewertungsseite (7o) zeigt das Spektrum zu einem Zeitpunkt: in den Wasserfall klicken oder den Regler an seinem oberen Rand bewegen. Bis zu drei Zeitpunkte lassen sich festhalten, vergleichen und einzeln ein- und ausblenden.

- Die Kurven haben 1000 statt 500 Punkte, auch im Spektrum rechts neben dem Wasserfall.
- Die Tasten 1 bis 4 urteilen auch, wenn zuletzt der Regler oder ein Häkchen benutzt wurde.
- Behoben: Unter „Was der Helfer erkennt“ stand „[object HTMLHeadingElement]“ statt Beschreibung, Merkmalen und Abgrenzung. Im Wissenskatalog waren bei RUNDFUNK_RASTER zwei Merkmale kein Text; die Katalogprüfung meldet das jetzt.

**0.66.0** (2027-01-01): Der Helfer dcf77 ist als zweiter wieder eingeschaltet (dcf77 1.2.0, 8a V04). Der Bericht nennt damit wieder Gerätefehler und Abschaltungen des Senders. Alle übrigen Helfer außer luecken und das Störbild-Verfahren bleiben abgeschaltet.

- „Referenzsender aus“ meldet nur noch einen fehlenden DCF77-Träger, nicht mehr einen schwächeren (Grundlagen 0.10.0). Der Text lautet jetzt „DCF77-Träger fehlt → Sender vermutlich abgeschaltet“, ohne „bei normalem Rauschen“.
- Konfiguration: `findings.transmitter_off_tolerance_db` steigt von 6 auf 15 dB und gilt nur noch für den Träger.

**0.65.0** (2027-01-01): Die Prüfung „DCF77 – zusätzliche Energie im breiten Messfenster“ (DCF77_BANDBREITENABWEICHUNG) ist gestrichen (dcf77 1.1.0, Grundlagen 0.9.0, Template-Version 0.44.1, 7e). Sie meldete entweder einen schwächeren Träger ein zweites Mal oder eine Linie bei 80 kHz, die der Helfer linien genauer beschreibt.

- Konfiguration: `dcf77.bandwidth_threshold_db` entfällt.
- Die Pegel in drei Bandbreiten und ihre Differenz bleiben im DCF77-Abschnitt des Berichts.

**0.64.0** (2027-01-01): Der Helfer luecken ist als erster wieder eingeschaltet (luecken 1.0.0, 8a V08). Der Bericht nennt damit wieder einzelne und systematische Messlücken. Alle übrigen Helfer und das Störbild-Verfahren bleiben abgeschaltet.

- Fehlen Messungen nur, weil die Tagesdatei vorher abgerufen wurde, nennt der Bericht das „noch nicht abgerufen“ und führt es als Hinweis, nicht mehr als Ausfall mit Warnung (neue Kategorie NOCH_NICHT_ABGERUFEN, 7f, Grundlagen 0.8.0).
- `python -m enams.bewertung results` nennt ein bestätigtes Merkmal, das kein Störer ist, jetzt „trifft zu“ statt „echter Störer“.

**0.63.0** (2027-01-01): Alle Analyse-Helfer und das Störbild-Verfahren sind vorläufig abgeschaltet, weil zu viele Fehlalarme im Bericht standen (neuer Konfigurationsabschnitt `analysis`, 7i; Template-Version 0.44.0, Grundlagen 0.7.0). Sie werden einzeln bewertet und wieder eingeschaltet.

- Der Bericht nennt in Abschnitt 5, was abgeschaltet ist. Wo sonst „nichts erkannt“ stünde, steht „nicht ausgewertet“, auch für das Sprachmodell. Diagramme, Kennzahlen, Wetter und Eingriffe bleiben.
- Neu ist `python -m enams.bewertung` (7o): eine Seite auf diesem Rechner, auf der man die Fälle eines Helfers mit Wasserfall, Spektrum und Pegelverlauf beurteilt, nicht erkannte Störer einträgt und entscheidet, ob er reif ist. Ein reifer Helfer steigt mindestens auf Version 1.0.0.
- Einzeln aufrufen lassen sich die Helfer weiterhin alle (`python -m enams.helfer`).
- Starter und Bewertungsseite teilen sich die Zugriffsprüfung in `enams/webserver.py`; am Starter ändert sich nichts.

**0.62.0** (2026-12-31): Abschnitt 3 des Berichts beginnt mit einer Übersicht, wie weit der Rauschboden je Band und Tagesviertel über oder unter dem Üblichen liegt (Grundlagen 0.6.0, Template-Version 0.43.0, 7b). Das Übliche ist der Median zur selben Uhrzeit an allen Tagen des Berichts; nötig sind mindestens fünf Tage.

- Bei DR4W (14. bis 27.12.2026) fällt damit der Anstieg auf 80 m am 20.12. auf, 2,5 und 2,2 dB zwischen 06 und 18 Uhr UTC. Er liegt unter den Schwellen der Helfer.
- Als Rauschboden zählt das ruhigste Fünftel der Frequenzen eines Bandes, damit Funkverkehr kaum Einfluss hat.
- Merkmale, Störbilder und Prioritäten sind unverändert. Die Werte stehen im Protokoll (`kennzahlen.abweichung`); das Sprachmodell erhält sie nicht.

**0.61.0** (2026-12-31): Die Kammsuche arbeitet mit Stundenmitteln statt mit einzelnen Messungen (raster 0.9.0, Grundlagen 0.5.0, Template-Version 0.42.0). Ein Verfahren findet schmale und breite Linien und mehrere Kämme zugleich.

- Neue Kämme bei DR4W (14. bis 27.12.2026): 242,44 kHz auf 15, 12 und 10 m, 79,4 kHz mit 10 kHz breiten Linien auf 20 m und rund 345 kHz auf 10 m. Der Kamm auf 80 m ist jetzt an jedem Tag da, auch am 15.12., mit 20,05 statt 20,4 kHz Abstand.
- Weniger Scheinkämme: In KW 47 bis 50 (Station 332) sinkt die Zahl der Rasterstörer in Amateurfunkbändern von 111 auf 86. Ein Kamm mit 239,08 kHz Abstand erschien bisher als mehrere Kämme mit einem Bruchteil davon.
- Drift: Wandert der Abstand um 0,2 % oder mehr, steht das im Text, auch, ob er der Außentemperatur folgt. Der Kamm auf 80 m bei DR4W tut das.
- Anzeige: Linien ab 3 kHz Breite bekommen in den Wochenvergleichen schon ab 3 dB einen Strich, ein driftender Kamm die Linien des jeweiligen Tages.
- Im Bericht stehen mehr Störbilder: 13 statt 9 bei DR4W. Insgesamt sind es 17 statt 18, weil echte Kämme mit langer Dauer an die Stelle kurzer Bruchstücke treten.
- Rechenzeit: Die Kammsuche braucht rund 11 statt 43 Sekunden eines Prozessorkerns je Tag. Der erste Lauf je Zeitraum rechnet sie neu.
- Konfiguration, Abschnitt `raster`: Neu sind `threshold_h`, `min_height_db`, `min_hours`, `drift_min_percent` und `temperature_min_correlation`. Es entfallen `max_khz`, `smoothing_khz`, `threshold_wide_db`, `min_coherence`, `min_measurements`, `weight_cap`, `fundamental_advantage`, `max_divisor` und `window_step_khz`. `window_khz` ist jetzt eine Liste. Neue Werte haben `min_khz` (8 statt 2), `floor_khz` (120 statt 30), `max_gap_khz` (1500 statt 1000) und `comb_tolerance_ppm` (40 statt 15).

**0.60.0** (2026-12-31): Der Bericht erkennt breitbandige Aussendungen aus der Ferne, vermutlich Überhorizontradar, und dauerhafte Rauschbuckel (neuer Helfer bloecke 0.1.0, Verfahren `stoerbilder` 0.9.0, Grundlagen 0.4.0, Template-Version 0.41.0).

- Aussendungen: 20 bis 30 kHz breite Blöcke, die für Minuten bis Stunden erscheinen, auf 40 m bei DR4W in 24 % der Messungen. Bisher nannte sie kein Helfer, oder der Bericht verwarf sie als Funkbetrieb. Sie stehen für alle Bänder zusammen in einer Zeile ohne Priorität, weil sich vor Ort nichts gegen sie tun lässt.
- Übrige Helfer: Sie sehen die Bänder ohne diese Blöcke (7i, bloecke). In sieben Zeiträumen der Stationen 331 und 332 tauchen dadurch vier Pegelanstiege und ein Pegelsprung, die nur daraus bestanden, nicht mehr als verworfen auf. Ein Merkmal entfällt: ein Tagesmuster auf 40 m in Kronach (KW 48, +3,1 dB), das nur knapp über der Schwelle lag. Bei vier weiteren ändern sich nur einzelne Werte, alle übrigen bleiben gleich.
- Rauschbuckel: Bereiche von 30 bis 250 kHz Breite, in denen der Rauschboden fast immer um einige dB höher liegt, bei DR4W auf 80 und 10 m.
- Konfiguration: neuer Abschnitt `bloecke`. Protokoll: neue Kategorien BREITBANDIGE_AUSSENDUNG und RAUSCHBUCKEL.
- Der erste Lauf je Zeitraum rechnet die Kammsuche neu, weil sich der Helfer raster geändert hat.

**0.59.0** (2026-12-31): Die Diagramme zeigen nur noch, was zu sehen ist, und Eingriffe vor Ort gelten erst als wirksam, wenn sich die Änderung umkehrt (raster 0.8.0, eingriffe 0.6.0, Verfahren `stoerbilder` 0.8.1, Grundlagen 0.3.0, Template-Version 0.40.0).

- Anzeige (7b, 7f): Striche an den Frequenzen eines Störbilds stehen nur noch an Linien, die an diesem Tag mindestens 6 dB über ihrer Umgebung liegen, höchstens acht je Band. Beim Hauptkamm bei DR4W sind es am 14.12.2026 noch 21 statt 93. Klammern gibt es jetzt auch für Störbilder, die länger als einen Tag laufen. Stunden mit unruhigem Erdmagnetfeld sind in den Wasserfällen farbig hinterlegt, Merkmalsnummern führen zu ihrer Beschreibung in Anhang B.
- Schwache Kämme (7i, raster): Ein Kamm, den die Suche nur zeitweise erkennt, zerfällt nicht mehr in viele Zeitbereiche, solange seine Linien zu sehen sind. In KW 47 bis 50 (Station 332) nennt der Bericht dadurch zusammen 252 statt 789 Zeitbereiche. Dauer und Priorität bleiben gleich.
- Eigener Funkbetrieb (7b, 7k): Er sieht nicht mehr wie eine Pause des Störers aus. Die Klammer läuft gestrichelt weiter, und die Störbild-Tabelle nennt die nicht bewerteten Zeiten in Grau. Dauer und Priorität zählen sie wie bisher nicht mit.
- Eingriffe (7j): Ein Umkehrtest über den ganzen Messbereich ersetzt den Pegelvergleich je Band. Vom 14. bis 27.12.2026 nennt der Bericht damit drei nachgewiesene Paare statt acht einzelner, großteils zweifelhafter Änderungen. Geräte mit verschiedenen Namen bilden ein Schaltpaar, wenn ihre Namen ein Wort teilen.
- Konfiguration: Im Abschnitt `eingriffe` entfallen `window_min` und `min_measurements`; neu sind `max_measurements`, `min_blocks`, `min_ratio` und `min_days`, und `threshold_db` ist jetzt 2,5 statt 1. Im Protokoll heißt der Schlüssel `eingriffe_umkehrtest` statt `eingriffe_pegelvergleich`.

**0.58.0** (2026-12-30): Der Abschnitt „Kennzahlen je Band“ des Berichts entfällt, weil die Mediane je Band schon in der Executive Summary stehen. Die Tabelle der Eingabedateien in Abschnitt 7 nennt dafür die Zahl der ausgewerteten Messungen je Datei, ebenso das Protokoll (`eingaben[].messungen`). Die Zahl je Band, getrennt nach Tag und Nacht, steht nur noch im Protokoll (`kennzahlen.baender`). Das Sprachmodell verweist für die Mediane auf „Median je Band“ statt auf Abschnitt 3.1. Die Ergebnisse sind unverändert (Template-Version 0.39.0).

**0.57.0** (2026-12-30): Die Helfer wetterbezug und wochengang entfallen, mit ihnen die Kategorien WETTERBEZUG und WOCHENMUSTER und die gleichnamigen Abschnitte der Konfiguration. Ein Wochenmuster stand in keinem Bericht, ein Wetterbezug nur in drei Berichten vom Dezember 2026 vor der statistischen Absicherung (wetterbezug 0.1.1). Der Bericht nennt die beiden Prüfungen nicht mehr unter „ohne Befund“ und „nicht geprüft“. Die Wettertabelle und der Vergleich mit dem Sonnenschein (tagesgang) bleiben. Alle übrigen Merkmale sind unverändert. Ältere Protokolle bleiben lesbar; ihre Merkmale zum Wetterbezug zeigt die Prüfansicht mit `--all-kinds`.

**0.56.0** (2026-12-30): Die Dateien eines Berichts beginnen mit Datum und Uhrzeit der Erzeugung in UTC, z. B. `2026-12-30_21-05_ENAMS-332_KW48-2026_v1_Bericht.pdf`. Die Bericht-ID steht nur noch im Namen, wenn er im Ausgabeordner schon vergeben ist (7d). Vorgängerversionen und die Berichtsliste der Weboberfläche findet das Programm über das Protokoll statt über den Dateinamen. Vorhandene Berichte behalten ihren Namen und werden weiter erkannt. Die Ergebnisse sind unverändert (Template-Version 0.38.1).

**0.55.0** (2026-12-30): Der Bericht zeigt nur noch Störbilder, die den Rauschboden messbar anheben (mindestens 1 dB) oder in mindestens 15 % der Messungen aktiv sind (neuer Wert `interference_patterns.report_min_active_fraction`). In acht Wochen der Stationen 331 und 332 sind das 95 von 191 Störbildern und 288 von 571 Merkmalen. Alle übrigen stehen weiter im Protokoll (`im_bericht` = false) und in der Prüfansicht, auch nächtliche Unruhe und Funkdienste im Kanalraster, die bisher im Anhang standen. Diagramme und Sprachmodell erhalten nur, was der Bericht zeigt. Die Sammelzeile Σ und die Hinweise auf gleichen, doppelten oder halben Abstand entfallen. Schwache Kämme, die zwar an vielen Tagen, aber jeweils nur kurz auftreten, nennt der Bericht damit nicht mehr. Erkennung, Gruppen und Prioritäten sind unverändert (Verfahren `stoerbilder` 0.8.0, Template-Version 0.38.0, 7k).

**0.54.4** (2026-12-27): Bricht die Verbindung zur Gerätedatenbank während des Abgleichs ab, endet er nach `database.timeout_s` (120 s) mit einer Fehlermeldung, statt unbegrenzt zu warten (4a). Fertig geholte Tage bleiben gespeichert. Die Ergebnisse sind unverändert.

**0.54.3** (2026-12-27): Läuft ein geschalteter Breitbandstörer schon zu Beginn der Daten und schaltet innerhalb eines Tages noch einmal ein und aus, fehlt sein erstes Ereignis nicht mehr (aenderung 0.4.7, 7i). In den vorhandenen Wochenberichten ändert sich dadurch kein Merkmal.

**0.54.2** (2026-12-27): Die Beschreibungen der Helfer im Quelltext nennen die heutigen, englischen Parameternamen; ein Test verhindert, dass alte Namen zurückkehren. Neun Einträge im Katalog der Kategorien (7h) entsprechen wieder dem Programm, vor allem Wetterbezug (Absicherung gegen Zufall), Schmalbandiger Dauerträger (Breite, Dauer, Nutzsignale) und Wiederkehrender Störer, der jetzt „Tagesmuster“ statt „Tages- oder Wochenmuster“ heißt, weil das Wochenmuster eine eigene Kategorie ist. Diese Texte gehen auch an das Sprachmodell. Merkmale und Störbilder sind unverändert.

**0.54.1** (2026-12-27): Altlasten entfernt: Übersetzung der früheren deutschen Schlüsselnamen, frühere Formen von `language_model`, frühere Adressen und Felder der Startseite, Umbau alter Datenbanken (Eingriffsprotokoll vor 0.29.0, Wissensdatenbank vor 0.32.1) und Funktionen ohne Aufrufer. Unbekannte Schlüssel einer lokalen Konfiguration nennt das Programm beim Laden. Die Ergebnisse sind unverändert.

**0.54.0** (2026-12-27): Der gemeinsame Teil aller Helfer hat als „Grundlagen“ eine eigene Version (7i). Sie steht in Abschnitt 5, im Protokoll und im JSON der Helfer, und die Versions-Prüfung verlangt bei Änderungen eine neue. Die Ergebnisse sind unverändert.

**0.53.0** (2026-12-27): Jeder Konfigurationswert hat nur noch eine Quelle (7i, „Parameter und Frequenzen“). Bekannte Sender und Rundfunkbänder stehen nur in der Frequenzliste; `raster.known`, `linien.known_khz` und `broadcast_khz` entfallen. Die Toleranzen der Kammlinien und acht Grenzwerte der Störbilder sind einstellbar. Protokoll, JSON der Helfer und Rohdaten-ZIP nennen bzw. enthalten die Frequenzliste. Die Ergebnisse sind unverändert.

**0.52.0** (2026-12-26): Bericht, Kommandozeile der Helfer und Abbildungsskripte bauen den Kontext an einer Stelle. Ein Helfer findet einzeln aufgerufen dieselben Merkmale wie im Bericht (7i); neue Optionen `--deployment`, `--equipment-log`, `--intervention-log`, `--station`, `--thunderstorm-file`, `--fetch-weather` und `--check-database`. Berichte sind unverändert.

**0.51.3** (2026-12-26): Welcher Helfer eine Kategorie prüft, steht nur noch beim Helfer, und jeder Helfer läuft je Bericht einmal (7h); die Ergebnisse sind unverändert.

**0.51.2** (2026-12-26): Texte der Merkmale in einem eigenen Modul, steuernde Angaben als feste Felder (7i); die Ergebnisse sind unverändert.

**0.51.1** (2026-12-26): Gemeinsame Funktionen für Messreihen stehen nur noch an einer Stelle (7i); ein doppelter Messzeitpunkt bricht die Auswertung nicht mehr ab.

**0.51.0** (2026-12-26): Kategorien, für die die Daten nicht reichen, gelten nicht mehr als „ohne Befund“. Jeder Helfer meldet das selbst mit Grund, und der Bericht nennt es (Template-Version 0.36.0, 4a, 7f). Was aenderung und sprung nach dem Vergleich mit dem Rauschen neben dem Band verwerfen, steht im Protokoll. `wochengang.min_weekend_days` entfällt.

**0.50.0** (2026-12-26): Finden zwei Helfer denselben Störer, zählt er nur noch einmal. Das zweite Merkmal verweist auf das erste und gehört zu dessen Störbild, z. B. ein breitbandiges Ereignis oder ein tägliches Zeitfenster zu einem geschalteten Breitbandstörer. Bisher zählten beide, und der abendliche Störer auf 80 m stand in KW 48 zweimal auf den vorderen Rängen. Der Hinweis auf gleichen, doppelten oder halben Abstand gilt jetzt auch für Linien im Langwellenbereich (Verfahren `stoerbilder` 0.7.0, Template-Version 0.35.0, 7k).

**0.49.0** (2026-12-26): Störbilder, die den Rauschboden nicht messbar anheben (unter 1 dB), haben jetzt in allen Kategorien keine Priorität mehr, nicht nur Kämme. Bisher kamen sie bei langer Dauer trotzdem auf vordere Ränge der Executive Summary. Die Störbild-Tabelle zeigt bei ihnen die Höhe der Linien (Verfahren `stoerbilder` 0.6.0, Template-Version 0.34.0, 7k).

**0.48.0** (2026-12-26): Ein Störbild vereint Kämme nur noch, wenn sie denselben Linienabstand haben oder gleichzeitig auftreten. Bisher genügte ein ähnlicher Frequenzbereich, deshalb standen fast alle Kämme eines Berichts in wenigen Störbildern. Auf den gleichen, doppelten oder halben Abstand in einem anderen Störbild weist der Bericht hin. Kämme, die den Rauschboden nicht messbar anheben, stehen in einer Sammelzeile, in den Diagrammen unter Σ, und nicht mehr in der Rangfolge (Verfahren `stoerbilder` 0.5.0, Template-Version 0.33.0, 7k).

**0.47.0** (2026-12-26): Wiederkehrende Störer zu festen Uhrzeiten findet der Bericht jetzt auch über Mitternacht und bei mehr als 12 h Dauer. Er prüft sie an jedem einzelnen Tag und erkennt dadurch auch Quellen, die nicht auf die Minute pünktlich schalten, z. B. den abendlichen Störer auf 80 m in Bayreuth. Als aktiv gelten nur noch die Tage, an denen der Pegel zu dieser Uhrzeit höher lag. Auf Photovoltaik weist der Bericht nur noch hin, wenn der Zusammenhang mit dem Sonnenschein kaum Zufall sein kann (tagesgang 0.3.0, wetterbezug 0.3.1, 7i).

**0.46.0** (2026-12-26): Schalten Linien im Langwellenbereich gemeinsam, nennt der Bericht ihre Grundfrequenz nur noch mit Beleg, als gesichert oder als möglich. Bisher stand sie auch bei zufälligen Linien fast immer dabei. Der Frequenzbereich umfasst nur noch die Linien und die Bänder mit Nachweis, nicht mehr alles dazwischen (linien 0.3.0, 7i).

**0.45.0** (2026-12-26): Anhang B nennt jetzt alle Dauerträger in Amateurfunkbändern und zählt die übrigen vollständig. Bisher fehlten Linien in gleichem Abstand ohne Hinweis; welche, hing vom Zeitraum ab. Linien eines nachgewiesenen Kamms stehen weiter in einem gemeinsamen Merkmal, jetzt vollständig und nach Bändern geordnet. Die Zahl der eigenen Störer-Kandidaten ändert sich kaum (dauertraeger 0.6.0, raster 0.7.3, 7i).

**0.44.0** (2026-12-26): Gewitter kommen jetzt aus den Wettermeldungen der Flughäfen im Umkreis von 100 km. Bisher suchte das Programm sie in den Wetterdaten, die sie nicht enthalten; die Spalte „Gewitter“ der Wettertabelle blieb deshalb immer leer. Ein breitbandiges Ereignis nennt Gewitter, die währenddessen in der Umgebung gemeldet wurden. Neue Datei `…_Gewitter-iem.json`, neue Option `--thunderstorm-file`, neuer Konfigurationsabschnitt `thunderstorm` (breitband 0.4.0, Template-Version 0.32.0, 7d).

**0.43.0** (2026-12-26): Regen, Sonnenschein und Wind stehen in der Stunde, für die sie gelten; bisher lagen sie eine Stunde zu spät. Dadurch erkennt der Bericht, wenn kurze Schauer oder Wind den Pegel anheben, und die Tageswerte in der Wettertabelle ändern sich leicht (wetterbezug 0.3.0, 7d).

**0.42.0** (2026-12-26): Ob sich der Rauschpegel durch einen Eingriff ändert, misst der Bericht jetzt auch über Mitternacht und mit Abstand bei unsicherer Uhrzeit. Statt der festen Schwelle von 3 dB zählt, ob sich dasselbe Band ohne Eingriff nur selten so stark ändert. Die Wirkung eines Eingriffs ist kein Störer mehr: Sie bildet kein Störbild und zählt nicht in der Kurzfassung (eingriffe 0.5.0, Template-Version 0.31.0, 7j).

**0.41.0** (2026-12-26): Ein dauerhafter Pegelsprung zählt nur noch, wenn sich auch das Rauschen neben dem Band ändert. Funkbetrieb im Band, etwa ein Contest über ein Wochenende, erscheint nicht mehr als Störer (sprung 0.4.0, 7i).

**0.40.0** (2026-12-26): Die Priorität eines Störbilds entsteht nur noch aus vergleichbaren Messungen ohne das Störbild (kurz davor und danach oder zur selben Uhrzeit an anderen Tagen). Fehlen sie für mehr als die Hälfte seiner Dauer, bleibt sie offen; bisher bekamen fast immer aktive Störer aus wenigen Messungen zu anderen Tageszeiten oft die höchste Priorität. Die Executive Summary zeigt dauernd oder lange aktive Störbilder als eigene Gruppe mit ihrer Höhe über dem Rauschboden. Tage mit zu wenigen Messungen zählen bei Kanten, Neigung und Tagesgang weder als aktiv noch als ruhig (stoerbilder 0.4.0, 7k; kanten 0.2.0, breitband 0.3.0, tagesgang 0.2.0, 7i).

**0.39.0** (2026-12-26): Ein dauerhafter Pegelsprung zählt mit der ganzen Zeit, in der der Pegel höher lag (sinkt er, ist das die Zeit davor), statt nur mit der Messung an der Stufe; seine Priorität war dadurch fast immer 0. Der Zeitpunkt der Stufe ist genauer, und ein Pegel, der weniger als 24 h anhält, gilt nicht mehr als dauerhafte Stufe (sprung 0.3.0, 7i).

**0.38.0** (2026-12-25): Beginnt oder endet der Einsatz innerhalb des Zeitraums, wertet der Bericht nur seine Messungen aus; am Tag eines Umzugs erscheinen die Messungen vom anderen Standort nicht mehr als Ereignis, fehlende Zeit außerhalb des Einsatzes nicht als Lücke (4d, luecken 0.1.2, Template-Version 0.29.0). Ein Bericht, in dem kein Störbild eine Priorität hat, bricht nicht mehr ab. Ob der Pegel an einem angebrochenen Tag ungewöhnlich stark schwankt, entscheidet der Vergleich mit denselben Uhrzeiten der anderen Tage statt mit ganzen Tagen; zusätzlich werden Abschnitte von 8 h geprüft, auch über Mitternacht (streuung 0.3.0, 7i). Unruhe, die auf 160 bis 40 m fast nur bei Dunkelheit auftritt, steht nur noch im Anhang.

**0.37.0** (2026-12-25): Breitbandige Ereignisse fehlen nicht mehr, wenn sie länger als etwa ein Zehntel des Zeitraums dauern (Grenze jetzt etwa 30 %); der Parameter `breitband.occupied_db` entfällt. Endet ein Ereignis an einem anderen Tag, nennt sein Text das Datum (breitband 0.2.0, 7i).

**0.36.1** (2026-12-25): Kommt die Ergänzung einer Tagesdatei (4a) erst nach der ersten Auswertung des Tages dazu, sucht der Helfer raster die Kämme neu; bisher fehlten Raster in der ergänzten letzten Stunde (raster 0.7.2, 7i).

**0.36.0** (2026-12-24): Ein geschalteter Breitbandstörer muss auch das Rauschen neben dem Band anheben, Funksignale im Band zählen nicht mehr; Perioden im Differenzspektrum nur noch an einem deutlichen Maximum; offene Ereignisse werden nicht mehr durch weit entfernte Flanken verdeckt und enden beim beobachteten allmählichen Rückgang (aenderung 0.4.0, 7i).

**0.35.0** (2026-12-24): Dauerträger, die Linien eines Kamms sind, stehen je Kamm in einem Merkmal mit Verweis auf den Rasterstörer und bilden kein eigenes Störbild (dauertraeger 0.5.0, Störbild-Verfahren 0.3.0); die Tabelle der Eingriffe nennt Störer-Merkmale, die zeitgleich mit einem Schaltvorgang beginnen oder enden (eingriffe 0.4.0, Template-Version 0.28.0, 7j).

**0.34.0** (2026-12-24): Rasterstörer erhalten seltener einen falschen Abstand und zerfallen seltener in mehrere Merkmale; CB-Funk ist ein Nutzsignal im Kanalraster; ein Rasterstörer nennt eine passende bekannte Quelle, z. B. 100-Mbit-Ethernet, und die Prüfansicht zeichnet die Kammlinien nach der Bezugslinie statt nach dem ungenauen Versatz (raster 0.7.0, 7i).

**0.33.0** (2026-12-24): Frequenzliste Version 2 mit den Bakenabschnitten und dem Datenstationsabschnitt 3590–3600 kHz des IARU-R1-Bandplans (7h); Dauerträger in Amateurfunkbändern mit zulässiger Nutzung laut Frequenzliste sind Nutzsignale ohne Störbild, breite Signale gelten nicht mehr als Dauerträger (dauertraeger 0.4.0, Template-Version 0.27.3, 7i).

**0.32.1** (2026-12-23): Vorkommen in der Wissensdatenbank sind eindeutig über Kategorie, Station, Zeitbereich und Frequenzbereich (Spalte `frequenz`, aus `von_mhz`/`bis_mhz` bzw. `bereiche` der Kennzahlen, auf 100 Hz gerundet); bisher teilten sich Merkmale derselben Kategorie mit gleichen Zeitbereichen, aber verschiedenen Frequenzen (z. B. mehrere Dauerträger mit Tageszeitbereichen, Rundfunkraster) ein Vorkommen, sodass nur das erste gespeichert wurde und ein Urteil zu einem anderen das erste überschrieb. Bestehende Datenbanken werden beim Öffnen umgebaut, Urteile bleiben erhalten (7h, 7n).

**0.32.0** (2026-12-23): Bericht und Anhang entstehen standardmäßig nur als PDF; `--output-format html` oder `both` wählt HTML oder beide Formate (`--html-only` bleibt als Kurzform), ebenso in der Weboberfläche.

**0.31.0** (2026-12-23): Diagramme werden auf mehrere Prozesse verteilt gezeichnet (`enams/bericht/parallel.py`, Konfiguration `report.diagram_workers`, Default 6, höchstens so viele wie Prozessorkerne; 1 = nacheinander, ebenso ohne fork, z. B. unter Windows), die Bilder sind unverändert; Helfer raster 0.6.1 rechnet schneller, Ergebnisse unverändert.

**0.30.0** (2026-12-23): Gegenprobe mit der Gerätedatenbank für Zeitversatz und Kalibrierung (4a); Prüfungen ohne Daten oder mit zu kurzem Zeitraum erscheinen als `nicht_geprueft` in KI-Eingabe und Protokoll statt als „kein Befund“; „nicht messbar“ zählt ausgeblendete Messungen nicht mehr mit; überlappende Zeitbereiche zählen bei den ungültigen Messungen einmal; Punkte in Gerätenamen bleiben erhalten (Template-Version 0.27.1).

**0.29.0** (2026-12-23): Eigener Funkbetrieb als eigene Art von Eingriff (7j): Import von `category_kind` bzw. `kind` der Kategorie aus der App (ab App-Version 0.4.0), Felder `funkbetrieb` und `unsicherheit_min` im Protokoll, Sperrzeiten mit Sicherheitsabstand (Konfiguration `radio_operation`), Messwerte in Sperrzeiten vor der Erkennung ausgeblendet (keine Merkmale, Störbilder und Kennzahlen daraus), ungültige Messungen mit Grund „Funkbetrieb“, Funkbetrieb nicht mehr als Schaltfenster und nicht in der Eingriffswirkung, schraffierte Bereiche in den Diagrammen, KI-Eingabe mit `funkbetrieb` je Eingriff (Template-Version 0.27.0).

**0.28.0** (2026-12-22): KI-Eingabe mit den Schaltfenstern der Eingriffe je Merkmal und Störbild (`im_schaltfenster`) und Regel dazu in der Systemanweisung, damit Ereignisse während des eigenen Funkbetriebs diesem zugeordnet werden; Spalte „Tage“ der Merkmale (Abschnitt 7.1, Anhang B, KI-Eingabe) zählt alle Tage, die ein Zeitbereich berührt, statt nur der Anfangstage (ein Merkmal über die ganze Woche hieß bisher „14.12.“ statt „7 Tage“).

**0.27.0** (2026-12-22): Planetarer Kp-Index und Ap des GFZ Potsdam in Abschnitt 6 (Diagramm und Tabelle, Quelle und Lizenz CC BY 4.0), als eigene Datei beim Bericht (`…_Kp-gfz.json`) und im Rohdaten-ZIP, `--kp-file` und Feld in der Weboberfläche für eine neue Version mit denselben Werten, in der KI-Eingabe alle 3-Stunden-Werte (Template-Version 0.26.0).

**0.26.0** (2026-12-22): Störbild-Tabelle neu gegliedert (Kennzeichen in der Spalte Beschreibung, Beschreibung als Liste aus der Gliederung der Helfer, Zeitbereiche einzeln je Zeile, Frequenzen auf 2 Nachkommastellen); Dauerträger außerhalb der Amateurfunkbänder sind nicht relevant und bilden kein Störbild (dauertraeger 0.3.0); in der Bewertung Merkmale ohne Amateurfunkband grau, mit Hinweis auf Anhang B (Template-Version 0.25.0).

**0.25.0** (2026-12-21): Bänder je Tag (Anhang C) ohne die Störbilder an der zweiten Frequenzachse rechts; der Tagesverlauf nutzt die volle Breite (Template-Version 0.24.0).

**0.24.0** (2026-12-21): Eingriffe am selben Gerät mit demselben Buchstaben und tiefgestellter Nummer (a₁, a₂ …), in den Diagrammen zusammengehörige Schaltvorgänge am selben UTC-Tag mit gestrichelter Linie verbunden (7j); Merkmale der Kategorie Rundfunk im Kanalraster in Abschnitt 7.1 und in der KI-Eingabe nur als Anzahl mit Verweis auf Anhang B; Ergebnisse und Bewertung als Abschnitte 3 und 4 vor Methode und Messmittel (Template-Version 0.23.0).

**0.23.0** (2026-12-20): `--interventions` übernimmt vor dem Bericht die Eingriffe aus einem Export der App ins Eingriffsprotokoll (wie `python -m enams.protokoll import`); die Weboberfläche bietet dafür das Feld „Eingriffe“ (Gesamtexport aus dem Gerätebuch, eigener Export oder keiner, 7m).

**0.22.0** (2026-12-20): Übersicht der Störbilder je Kategorie und Band am Anfang von Abschnitt 6 „Störbilder“ (Template-Version 0.21.0, 7k).

**0.21.1** (2026-12-20): Der Starter liefert auch den Anhang (`…_Anhang.pdf`, `…_Anhang.html`) aus, bisher „Datei nicht freigegeben“.

**0.21.0** (2026-12-20): Störbilder mit Frequenzbezug rechts als zweite Frequenzachse im Wochenvergleich und in den Bändern je Tag (Striche an Linien, z. B. jede Linie eines Kamms, Klammern über Bereichen; 7b); Helfer raster 0.5.0 mit den beobachteten Linien (`linien_mhz`, 7i) und einem Zwischenspeicher der Treffer je Tagesdatei (`daten/cache`, Konfiguration `cache`, 7i).

**0.20.0** (2026-12-20): Anhänge A–E als eigenes Dokument (`…_Anhang.pdf`, `…_Anhang.html`) mit relativen Links zwischen Bericht und Anhang (Template-Version 0.19.0); der Starter liefert Berichtsdateien auch unter `/datei/<Pfad>` aus, damit die Links zwischen den Dokumenten im Browser funktionieren.

**0.19.0** (2026-12-20): Wochen-Spektren aller Bänder im neuen Anhang D, Abschnitt 6 je Band nur mit Wochenvergleich, Glossar in Anhang E (Template-Version 0.18.0).

**0.18.0** (2026-12-20): Helfer raster 0.4.0 – Grundraster nach Besetzung statt Bruchteilen, gedeckelte Gewichte starker Einzelträger, Teiler und Vielfache desselben Kamms in einem Merkmal, Kennzahlen Besetzung, Kohärenz und Teiler, auch in der Prüfansicht; Suche über den ganzen Messbereich, Rasterstörer außerhalb der Amateurfunkbänder als nicht relevant (info, kein Störbild, Störbild-Verfahren 0.2.0); Kurzwellen-Rundfunk als bekanntes 5-kHz-Raster (7i, 7n).

**0.17.0** (2026-12-20): Prüfansicht der Helfer-Ergebnisse (`python -m enams.pruefansicht show`, `list`, `rate`): Messdaten der erkannten Stellen in voller Auflösung aus dem Protokoll eines Berichts, Urteile als Vorkommen mit Bewertung in der Wissensdatenbank (Spalten `bewertet_utc` und `abweichungen` für schlecht abgegrenzte, aber echte Störer), Parameter `review` (7n); Helfer streuung 0.2.0: Zeitbereich nur über die Messungen des Tages statt des ganzen UTC-Tags (7i).

**0.16.0** (2026-12-19): Wetterdaten immer als eigene Datei beim Bericht (`…_Wetter-<Dienst>.json`, Protokoll `wetter.berichtsdatei`, Weboberfläche verlinkt sie); unvollständige Tage (Abdeckung unter `report.complete_day_min_coverage`, Default 1,0 = jede fehlende Messung) als Hinweis in der Executive Summary (nur Gesamtwert), je Tag in Anhang C und im Protokoll (`kennzahlen.unvollstaendige_tage`, mit `laufend` für einen bei der Erstellung noch nicht abgeschlossenen Tag); Helfer wetterbezug 0.2.0 mit Absicherung gegen Zufallsbefunde (7i).

**0.15.1** (2026-12-14): Gerätebuch im geänderten Format der App ab 0.3.0 (`enams-logbook/1` und `enams-full/1`, `schema_version` 2): Umfeld als sechs feste Angaben am Einsatz, gültig für den ganzen Einsatz, statt Feldkatalog und Werten mit Gültigkeit; Exporte der alten Fassung werden mit der Bitte abgewiesen, neu zu exportieren; im Bericht kein Wechsel des Umfelds mehr innerhalb eines Einsatzes; Protokoll mit `umfeld` als Schlüssel → Wert (4d).

**0.15.0** (2026-12-14): Gerätebuch und Eingriffe aus den JSON-Exporten der App „Eingriffsprotokoll und Gerätebuch“ (`enams-logbook/1`, `enams-interventions/1`, Gesamtexport `enams-full/1`) mit Prüfung gegen das JSON-Schema; der Import der ODS-Tabelle entfällt; Ende eines Einsatzes ausschließlich wie in der App; Umfeld des Standorts mit Gültigkeitszeiträumen (4d, 7j).

**0.14.0** (2026-12-13): Diagramme im HTML verlustfrei als WebP statt PNG (gleiche Pixel), im PDF die Wochen-Spektren als Vektorgrafik (SVG, Linien je Pixelspalte ausgedünnt); KW 48: HTML 12,0 statt 24,7 MB, PDF 15,5 statt 18,3 MB; `--bildformat png` für das bisherige Format, Protokoll mit `bildformat`.

**0.13.0** (2026-12-13): Mehrere Sprachmodelle in der Konfiguration (`language_model.models`, `auswahl`, Zugang je Anbieter), Auswahl mit `--modell`, Liste mit `--modelle`; ChatGPT als dritter Anbieter (`openai`); Eingabe für das Sprachmodell mit den negativen Ergebnissen (gelaufene Prüfungen ohne Merkmal); Systemanweisung mit Regeln zu Priorität der Störbilder, Bändern, negativen Ergebnissen („nicht erkannt“ statt „scheidet aus“) und Sprache; Protokoll mit Lade-, Einlese- und Schreibzeit des lokalen Modells.

**0.12.0** (2026-12-12): KI-Interpretation auch mit einem lokalen Modell über Ollama (`language_model.provider` = `ollama`); Eingabe für das Sprachmodell etwa halb so groß (Merkmale nur einmal, kompaktes JSON).

**0.11.0** (2026-12-12): KI-Interpretation im Bericht – Kernaussagen und Interpretation (Abschnitt 7) vom Sprachmodell Claude, jede Zahl und jeder Verweis automatisch geprüft, `--ohne-ki` (7d, KI-Texte).

**0.10.0** (2026-12-12): Eingriffe vor Ort aus der Erfassungs-App (JSON) oder der Vorlage (CSV) ins Eingriffsprotokoll (`python -m enams.protokoll import`, `… liste`), im Bericht mit Buchstabe, Ortszeit und gemessener Änderung; Bericht für einen Einsatz aus dem Gerätebuch (`--einsatz`, `--einsaetze`) und für die laufende bzw. die letzten N Wochen (`--wochen`, 4d).

**0.9.0** (2026-12-06): Tagesdateien des Geräts um die fehlende letzte Stunde aus der Gerätedatenbank ergänzt (`…_ergaenzung.zip`, 4a).

**0.8.1** (2026-12-06): Antennenprüfung mit DCF77 ohne Störbilder (7k).

**0.8.0** (2026-12-06): Mit `--aus-datenbank` Kalibrierdatum, Gerätesoftware und Umweltdaten aus der Gerätedatenbank im Bericht (4a).

**0.7.0** (2026-12-05): Störer-Merkmale werden zu Störbildern zusammengefasst, die Diagramme zeigen Störbilder (7k).

**0.6.0** (2026-12-05): Je Einsatz im Gerätebuch ein eigener Bericht, der Tag eines Wechsels gehört zu beiden, Tage ohne Einsatz werden nicht ausgewertet, „Bis“ ohne Uhrzeit zählt einschließlich (4d).

**0.5.0** (2026-12-05): Abgleich mit der Gerätedatenbank (`python -m enams.abruf`, `--aus-datenbank`), Frequenzachse der Datenbank korrigiert (4a), Betrieb mit Docker (Abb. 2).

**0.4.0** (2026-12-05): Muster-Helfer tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten und dauertraeger (7i); Wetterdaten mit Bewölkung, Luftfeuchte und Sonnenscheindauer.

**0.3.0** (2026-12-05): Änderungshistorie mit Beschreibung je Version (`-m`, `-F` oder Texteditor), neue Version mit `--bericht-id` allein.

**0.2.0** (2026-12-05): „Merkmal“ statt „Finding“ in Bericht, Protokoll (`merkmale`) und Konfiguration (`merkmale`, alter Abschnitt `findings` wird übernommen).

**0.1.0** (2026-12-04): Startversion.

## Berichtsvorlage

**0.44.1** (2027-01-01): Anhang A nennt die Bandbreitenschwelle nicht mehr, weil die Prüfung dazu gestrichen ist (Programm 0.65.0).

**0.44.0** (2027-01-01): Sind Helfer oder das Störbild-Verfahren abgeschaltet, steht an deren Stellen „nicht ausgewertet“ mit Verweis auf Abschnitt 5, der alle abgeschalteten Teile nennt (Programm 0.63.0).

**0.43.0** (2026-12-31): Abschnitt 3 beginnt mit der Tabelle „Abweichung vom Üblichen je Band und Tagesviertel“: orange gefüllt über dem Üblichen, graue Zahl mit Minuszeichen darunter, höchstens 14 Tage je Tabelle (Programm 0.62.0).

**0.42.0** (2026-12-31): Die Legende der Wochenvergleiche nennt die Schwelle für breite Linien (ab 3 kHz Breite 3 dB). Striche zeigen auch breite Linien und driftende Kämme (Programm 0.61.0).

**0.41.0** (2026-12-31): Breitbandige Aussendungen stehen als eine Zeile unter „Ohne Priorität“, in der Störbild-Tabelle mit „–“ statt einer Priorität, je Band mit Anteil der Messungen, Breite und Höhe. Die Überschrift „Ohne Priorität, aber oft aktiv“ heißt nur noch „Ohne Priorität“, weil diese Zeile auch bei seltenen Aussendungen erscheint. Abschnitt 7 beschreibt die Regel, das Glossar den Begriff Überhorizontradar. Das Sprachmodell erfährt, dass eine Aussendung kein Störer vor Ort ist (Programm 0.60.0).

**0.40.0** (2026-12-31): Die Legende der Wochenvergleiche steht einmal am Anfang von Abschnitt 3 statt unter jedem Diagramm; Abschnitt 3 beginnt dafür direkt nach Abschnitt 2 und jedes Band auf einer eigenen Seite. Merkmalsnummern sind Links nach Anhang B. Die Störbild-Tabelle nennt in Grau die Zeiten mit eigenem Funkbetrieb. Die Legende erklärt, dass ein Störbild in einer Lücke seiner Klammer nicht erkannt wurde, und der Absatz zur Priorität, dass nur erkannte Messungen als Dauer zählen. In Abschnitt 6.2 stehen das Ergebnis des Umkehrtests und seine Regel statt der Änderungen und Nachweisgrenzen je Band. Die Hinweise zu den Tages-Wasserfällen in Anhang C erklären die farbig hinterlegten Uhrzeiten (Programm 0.59.0).

**0.39.0** (2026-12-30): Abschnitt 3.1 „Kennzahlen je Band“ entfällt; die Bänder beginnen bei 3.1, die Störbilder folgen direkt nach dem letzten Band. Die Tabelle der Eingabedateien in Abschnitt 7 hat die Spalte „Messungen“; Dateinamen und Prüfsummen darin sind kleiner gesetzt, damit die Tabelle auf die Seite passt (Programm 0.58.0).

**0.38.1** (2026-12-30): Glossar: Die Bericht-ID steht nicht mehr in jedem Dateinamen (Programm 0.56.0).

**0.38.0** (2026-12-30): Nur noch Störbilder über der Schwelle (Programm 0.55.0); die Zahl der übrigen steht in der Executive Summary und in Abschnitt 3. Die Executive Summary zählt Störbilder statt Merkmale und fasst alle ohne Priorität in der Gruppe „Ohne Priorität, aber oft aktiv“ zusammen, je Kategorie eine Zeile, zuerst die mit offener Priorität. „Einschränkungen und Auffälligkeiten“ führt nur noch Merkmale zu Daten und Gerät auf, die Tabelle der Eingriffe nennt Störbilder statt einzelner Merkmale. Anhang B enthält die Merkmale, auf denen der Bericht beruht. Sammelzeile Σ entfallen, Erklärungen zu den Störbildern gekürzt.

**0.37.0** (2026-12-27): Abschnitt 5 nennt unter Software die Version der Grundlagen.

**0.36.1** (2026-12-27): Der Satz zum Rohdaten-ZIP nennt die Frequenzliste.

**0.36.0** (2026-12-26): Abschnitt 7.1 mit der Tabelle „Nicht geprüfte Kategorien“ samt Gründen, Hinweis darauf unter „Einschränkungen und Auffälligkeiten“.

**0.35.0** (2026-12-26): Die Executive Summary nennt neben der Zahl der Störer-Merkmale die der Doppelmeldungen, die nicht mitzählen. In der Störbild-Tabelle steht unter Grundlage „doppelt gemeldet“ mit den Merkmalsnummern, die Beschreibung beginnt mit dem Merkmal, das zählt. Der Absatz über der Tabelle, Abschnitt 7 und das Glossar erklären Doppelmeldungen.

**0.34.0** (2026-12-26): Störbilder ohne messbare Erhöhung haben in der Störbild-Tabelle „–“ statt einer Priorität, darunter Dauer, Erhöhung und, falls es Linien sind, deren Höhe. Die Fußnote der Executive Summary nennt sie. Der Absatz über der Tabelle, Abschnitt 7 und das Glossar erklären die Regel für alle Kategorien.

**0.33.0** (2026-12-26): Die Störbild-Tabelle endet mit einer Sammelzeile der Kämme ohne messbare Erhöhung, je Kamm eine kurze Zeile mit Abstand, Bändern, Dauer, Tagen, Höhe und Hinweis; ein Absatz über der Tabelle erklärt sie. Executive Summary mit der Zahl dieser Kämme und der größten Höhe ihrer Linien, sie stehen nicht in der Rangfolge. Bildunterschriften und Anhang B und D erklären das Kennzeichen Σ. Abschnitt 7 beschreibt die Regel für Kämme, Glossar mit „Kamm“.

**0.32.0** (2026-12-26): Abschnitt 6 mit „Gewitter in der Umgebung“ (Stunden, Zeiten, nächster meldender Flughafen, Grenzen, Quelle). Die Spalte „Gewitter“ der Wettertabelle zählt die Meldungen der Flughäfen: „0 h“ heißt geprüft und keines gemeldet, „–“ nicht geprüft. Glossar mit METAR.

**0.31.0** (2026-12-26): Die Tabelle der Eingriffe (6.2) nennt auffällige Änderungen des Rauschpegels statt aller ab 3 dB. Darunter steht, ab wie viel dB jedes Band auffällig ist und an wie vielen Zeitpunkten das auch ohne Eingriff vorkommt. Abschnitt 7.1 enthält die Wirkung von Eingriffen nicht und verweist dafür auf 6.2.

**0.30.0** (2026-12-26): Executive Summary mit der Gruppe „Dauernd oder lange aktiv, Priorität offen“ (Anteil der Messungen und Höhe); in der Störbild-Tabelle „offen“ mit Dauer und Höhe, darüber eine Erläuterung, wenn es solche Störbilder gibt; Abschnitt 7 und Glossar beschreiben Ruhepegel und Höhe. Die Kopfzeile der Störbild-Tabelle steht im PDF nicht mehr allein am Seitenende.

**0.29.0** (2026-12-25): Berichtszeitraum auf Titelseite, in 6 und im Anhang auf die Minute, mit Zusatz, wenn der Einsatz darin beginnt oder endet; Executive Summary nennt den Beginn des Einsatzes mit Uhrzeit; Abschnitt 7 nennt die Zahl der Messungen außerhalb des Einsatzes, die Bildunterschriften weisen auf die leere Zeit hin. Die Erläuterung der Störbilder und Anhang B nennen Unruhe, die auf 160 bis 40 m fast nur bei Dunkelheit auftritt, als Merkmal ohne Störbild.

**0.28.0** (2026-12-24): Tabelle der Eingriffe in 6.2 mit den zeitgleichen Störer-Merkmalen und dem Zusatz „Schaltpaar“.

**0.27.3** (2026-12-24): Erläuterung der Störbilder nennt auch Dauerträger mit zulässiger Nutzung laut Frequenzliste (Bake, Datenstation) als Merkmale ohne Störbild.

**0.27.2** (2026-12-23): Abschnitt 8 nennt nur die Dateiformate, die erzeugt wurden.

**0.27.1** (2026-12-23): Erläuterung zu „nicht messbar“ in 6.2 nennt auswertbare Messungen ohne Zeiten mit Funkbetrieb.

**0.27.0** (2026-12-23): In 6.2 Funkbetrieb in der Tabelle der Eingriffe als Gerät „Funkbetrieb“ mit Wirkung „nicht bewertet (Funkbetrieb)“ und neuer Unterabschnitt „Eigener Funkbetrieb“ mit den Sperrzeiten (Zeitraum, Gerät, Eingriffe, Zahl ausgeblendeter Messungen, Hinweis); 7.2 nennt Funkbetrieb als Grund ungültiger Messungen.

**0.26.0** (2026-12-22): Abschnitt 6 mit „Geomagnetische Aktivität (Kp-Index)“: Balkendiagramm (Abbildung 1; DCF77 wird Abbildung 2), Tabelle je Tag mit acht Kp-Werten, Maximum und Ap, Quelle, Lizenz CC BY 4.0 mit Link, Zitate mit DOI und Hinweis zur Aufbereitung; ohne Daten ein Hinweistext; Glossarbegriff „Kp-Index“.

**0.25.0** (2026-12-22): Störbild-Tabelle mit den Spalten „Störbild, Kategorie und Beschreibung“ (Beschreibung als Liste), „Merkmal-Nr. und Grundlage“, Zeitbereiche einzeln je Zeile ohne Umbruch (Datum nur beim ersten Bereich eines Tages, Uhrzeiten untereinander), Frequenz auf 2 Nachkommastellen je Bereich eine Zeile, schmalere Spalte Priorität; Erläuterung, dass Rasterstörer und Dauerträger außerhalb der Amateurfunkbänder kein Störbild bilden; Bewertung mit Hinweis, welche Merkmale aufgeführt sind, und Merkmalen ohne Amateurfunkband in Grau.

**0.24.0** (2026-12-21): Bänder je Tag in Anhang C ohne Störbilder an der zweiten Frequenzachse; die Erläuterung verweist für deren Frequenzen auf die Wochenvergleiche in Abschnitt 3.

**0.23.0** (2026-12-21): Neue Reihenfolge der Abschnitte: 3. Ergebnisse und 4. Bewertung vor 5. Methode und Messmittel, 6. Messbedingungen und Durchführung (Eingriffe 6.2, DCF77 6.1) und 7. Daten und Auswertung (Merkmale 7.1, ungültige Messungen 7.2), alle Verweise, Glossar und KI-Abschnittsliste angepasst; Abschnitt 7.1 nennt die Merkmale der Kategorie Rundfunk im Kanalraster nur als Anzahl mit Verweis auf Anhang B; Eingriffe am selben Gerät mit tiefgestellter Nummer, Erläuterung der gestrichelten Linien in 6.2.

**0.22.1** (2026-12-21): Hinweis auf der ersten Seite ergänzt – Ergebnisse nicht verifiziert und vorläufig, Berichtsgenerator als privates Projekt (Template Owner) und kein offizieller Bestandteil von ENAMS, Nutzung ohne Gewähr, Fehlermeldungen über GitHub mit ausgeschriebener Adresse und QR-Code.

**0.22.0** (2026-12-20): Zeile Speicherort in Abschnitt 8 (Archivierung) und Formularfeld `speicherort` entfallen.

**0.21.0** (2026-12-20): Übersichtstabelle am Anfang von Abschnitt 6 „Störbilder“: Zeilen Störer-Kategorien, Spalten Bänder des Berichts, je Zelle Zahl der Störbilder und der Störer-Merkmale.

**0.20.0** (2026-12-20): Bildunterschriften des Wochenvergleichs und von Anhang C erklären die Störbilder an der zweiten Frequenzachse rechts.

**0.19.0** (2026-12-20): Anhänge A–E in einem eigenen Dokument (Vorlage `anhang.html.j2`, Dateien `…_Anhang.pdf` und `…_Anhang.html`) mit Titel, Bezug zum Bericht und eigenem Inhaltsverzeichnis; der Bericht verweist darauf im Inhaltsverzeichnis und in Abschnitt 8 (Dateiname, SHA-256), Merkmals-, Anhang- und Glossarverweise führen als relative Links dorthin; gemeinsame Makros in `makros.html.j2`.

**0.18.0** (2026-12-20): Wochen-Spektren aller Bänder im neuen Anhang D (je Band D.n mit Eintrag im Inhaltsverzeichnis und Verweis zurück auf den Wochenvergleich); Abschnitt 6 zeigt je Band nur noch den Wochenvergleich mit Verweis auf Anhang D; das Glossar wird Anhang E.

**0.17.0** (2026-12-19): Hinweiskasten „Unvollständige Tage“ in der Executive Summary (Zahl der Tage mit fehlenden Messungen und zusammen vorhandene von erwarteten Messungen an diesen Tagen, ohne Aufstellung je Tag; Hinweis auf einen noch laufenden Tag), Vermerk in der Zeile Datenabdeckung und in den Bildunterschriften von Anhang C; Abschnitt 4 nennt die Wetterdatei des Berichts statt des Rohdaten-ZIPs.

**0.16.1** (2026-12-15): Im Fließtext stehen negative Werte in dB über Rural ohne Vorzeichen als „… dB unter Rural“ (Einordnung in der Executive Summary und in Abschnitt 7, Glossar); Tabellen behalten das Vorzeichen.

**0.16.0** (2026-12-15): „Executive Summary“ statt „Zusammenfassung“, auf Seite 2 vor dem Inhaltsverzeichnis und höchstens eine Seite lang (im PDF bei Bedarf kompakter gesetzt); ohne DCF77-Antennenprüfung; Datenabdeckung und Einordnung je eine Zeile; Störbilder kompakt (eine Zeile je Störbild); Median je Band transponiert (Bänder als Spalten, Zeilen Tag, Nacht, Gesamt) mit Zellfarbe auf der Farbskala der Wasserfalldiagramme und Legende.

**0.15.0** (2026-12-14): Abschnitt 2 mit dem Umfeld des Standorts laut Gerätebuch (alle Felder, Wechsel im Berichtszeitraum) und dem Stand des Exports; durchführende Person nur noch aus dem Formular; Formularfeld `verantwortlich` und die verantwortliche Person auf der Titelseite entfallen.

**0.14.2** (2026-12-13): Anhang A nennt die Parameter mit ihren englischen Namen aus der Konfiguration (`findings.…`, `interference_patterns.…`).

**0.14.1** (2026-12-12): Abschnitt 3 nennt zum Sprachmodell den Anbieter („Anthropic, Cloud“ bzw. „lokal, Ollama“).

**0.14.0** (2026-12-12): KI-Texte – Kernaussagen als Liste in der Zusammenfassung, Interpretation in Abschnitt 7, jeweils mit Verweisen (Merkmal, Störbild, Abschnitt) als Sprungmarke; Sprachmodell in Abschnitt 3 (Erläuterung und Software); Zeilen in Anhang B mit Sprungmarke je Merkmal (`#merkmal-<Nr>`).

**0.13.0** (2026-12-12): Spalte Person in der Tabelle der Eingriffe (4.2) entfällt.

**0.12.0** (2026-12-10): Anhang C zeigt je Tag zusätzlich die Bänder des Berichts übereinander über derselben Zeitachse.

**0.11.0** (2026-12-09): Tabelle der Eingriffe in Abschnitt 4.2 mit Zeitpunkt in UTC und Ortszeit, Notiz und gemessener Änderung je Band (Merkmalsnummer); Spalten Ende und Ort entfallen.

**0.10.0** (2026-12-07): Abbildung der Störbild-Kategorien im Zeitverlauf je Band in Abschnitt 6.

**0.9.1** (2026-12-06): DARC-Logo verkleinert in der Kopfzeile ab Seite 2.

**0.9.0** (2026-12-06): Abschnitt 5 nennt die aus der Gerätedatenbank ergänzten Messungen, Rohdaten-Inhalt mit Ergänzungsdateien.

**0.8.1** (2026-12-06): Abbildung 1 (DCF77) ohne Störbilder, Bildunterschrift angepasst; Tabelle der Störbilder in Abschnitt 6 nach Störbild statt nach Priorität sortiert.

**0.8.0** (2026-12-06): Kalibrierstatus und Gerätesoftware (Abschnitt 3) sowie Tabelle der Umweltdaten (Abschnitt 4) aus der Gerätedatenbank; ohne Datenbank der Grund statt „im CSV-Modus nicht verfügbar“.

**0.7.0** (2026-12-05): Abschnitt „Störbilder“ statt „Störer“ in Abschnitt 6 mit Priorität (Dauer × Erhöhung) und Kategoriefarben, Störer-Merkmale nach Störbild in Anhang B.1, die fünf wichtigsten Störbilder in der Zusammenfassung, Großbuchstaben der Störbilder in den Diagrammen (Farbe der Kategorie) statt der Nummern der Störer-Merkmale, Spalte Störbild in Anhang B, Zeitbereiche der ungültigen Messungen in 5.2, Verfahren in Abschnitt 5, Parameter in Anhang A, Glossarbegriffe „Störbild“ und „Priorität“.

**0.6.0** (2026-12-05): Änderungshistorie in Abschnitt 8 mit allen Versionen (Erstellzeit, Software, Beschreibung), Glossarbegriff „Änderungshistorie“.

**0.5.0** (2026-12-05): Anhang D Glossar, Begriffe im Text mit Sprungmarke zum Glossar (HTML: Erklärung beim Darüberfahren); „Merkmal“ statt „Finding“; Eingriffe mit Kleinbuchstaben, Hinweis dazu in Abschnitt 4.2.

**0.4.0** (2026-12-05): Marker der Merkmale in den Wochen-Spektren; Anhang C mit Tages-Wasserfällen über den gesamten Messbereich; Hinweis zur Reproduzierbarkeit auf der ersten Seite; Wettertabelle in Abschnitt 4.

**0.3.0** (2026-12-05): Abschnitt 5.1 zeigt nur noch Merkmale, die keine Störer sind; alle Merkmale stehen in Anhang B.

**0.2.0** (2026-12-05): Formularfelder Ziel, Autor:innen, Auftraggeber, Herkunft und Zustand des Messobjekts sowie Verfahrensanweisung entfernt.

**0.1.0** (2026-12-05): Startversion.

## Störbild-Verfahren

**0.9.0** (2026-12-31): Ferne breitbandige Aussendungen aller Bänder bilden ein eigenes Störbild (Programm 0.60.0). Es verbindet sich nie mit einem örtlichen Störer, auch wenn beide gleichzeitig auftreten, hat nie eine Priorität und steht immer im Bericht. Rauschbuckel und Aussendungen haben eine Höhe. Gruppen, Dauer, Erhöhung und Priorität der übrigen Störbilder ändert das Verfahren nicht.

**0.8.1** (2026-12-31): Zeiten im neuen Feld `nicht_erkannt` eines Merkmals zählen nicht als aktiv (raster 0.8.0, Programm 0.59.0). Gruppen, Dauer, Erhöhung und Priorität bleiben dadurch gleich, obwohl ein schwacher Kamm jetzt durchgehende Zeitbereiche hat.

**0.8.0** (2026-12-30): Schwelle für den Bericht (Feld `im_bericht`, Schritt 9; Programm 0.55.0). Die Großbuchstaben beginnen mit den Störbildern des Berichts, die übrigen schließen daran an. Die Felder `sammelzeile` und `verwandt` entfallen. Gruppen, Dauer, Erhöhung und Priorität unverändert.

**0.7.3** (2026-12-27): Bekommt seine Parameter fertig gemischt; acht Grenzwerte sind einstellbar (Programm 0.53.0). Störbilder unverändert.

**0.7.2** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Störbilder unverändert.

**0.7.1** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Störbilder unverändert.

**0.7.0** (2026-12-26): Doppelmeldungen sind verknüpft; der Hinweis auf verwandte Abstände gilt auch für die Grundfrequenz gemeinsam schaltender Langwellenlinien (Programm 0.50.0, Regeln in 7k).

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

**0.6.0** (2026-12-26): Störbilder ohne messbare Erhöhung haben in allen Kategorien keine Priorität, nicht nur Kämme (Programm 0.49.0).

**0.5.0** (2026-12-26): Kämme gelten nur noch als Wiederholung, wenn auch ihr Linienabstand übereinstimmt; Kämme ohne messbare Erhöhung stehen in einer Sammelzeile (Programm 0.48.0, Regeln in 7k).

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

**0.4.0** (2026-12-26): Die Priorität entsteht nur noch aus vergleichbaren Messungen, dauernd aktive Störbilder bekommen stattdessen eine Höhe; Zeiten, über die ein Helfer nichts aussagt, zählen weder als aktiv noch als ruhig (Programm 0.40.0). Bis Verfahren 0.3.0 galt ersatzweise der Median aller Messungen ohne das Störbild (mindestens 6). Bei fast immer aktiven Störern verglich das verschiedene Tageszeiten, und je weniger ruhige Messungen es gab, desto zufälliger und oft höher war die Priorität. Beispiele von Station 332: In KW 48 beruhten die 368 dB·h des Rasters von 15 bis 10 m (147 h) auf 7 Messungen; im Einsatz Bayreuth (16.11.–12.12.2026) stand ein Kamm mit 1467 dB·h auf Rang 1, dessen Ruhepegel aus 20 Messungen kam; bei DR4W (12.–24.12.2026) lagen Kanten, Hauptkamm und ein Dauerträger mit 484, 301 und 264 dB·h vorn, alle zu mindestens 93 % der Zeit aktiv. Alle fünf sind jetzt „offen“; auf Rang 1 stehen bei DR4W und Bayreuth Pegelsprünge mit 73 und 193 dB·h. Dass ein Störbild dauernd aktiv ist, entscheidet allein die Zeit und nicht der Pegel: Ein Dauerträger am Bandrand hat keine eigene Pegelreihe und erschiene sonst als „–“.

**0.3.0** (2026-12-24): Das gilt auch für Merkmale mit `eigenstaendig` = false, die nur einen schon gemeldeten Störer beschreiben, z. B. Dauerträger auf Kammlinien (Programm 0.35.0).

**0.2.0** (2026-12-20): Merkmale mit der Kennzahl `relevant` = false bilden kein Störbild und zählen nicht zu den Störern der Kurzfassung (Programm 0.18.0).

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version: Störer-Merkmale werden nach Gleichzeitigkeit und Wiederkehr zu Störbildern zusammengefasst (Programm 0.7.0).

## Grundlagen

**0.10.0** (2027-01-01): Regel und Text zu „Referenzsender aus“ geändert, `findings.transmitter_off_tolerance_db` 15 statt 6 dB (dcf77 1.2.0, Programm 0.66.0).

**0.9.0** (2027-01-01): Regel und Text der DCF77-Bandbreitenabweichung und der Wert `dcf77.bandwidth_threshold_db` entfallen (dcf77 1.1.0, Programm 0.65.0).

**0.8.0** (2027-01-01): `tagesdateien.py` bestimmt, wann die Daten eines Tages abgerufen wurden, und der Kontext gibt es an die Helfer weiter (`abgerufen`). `merkmale.py` trennt danach Ausfälle von noch nicht abgerufenen Messungen (luecken 1.0.0, Programm 0.64.0).

**0.7.0** (2027-01-01): `erkenner.py` lässt nur eingeschaltete Helfer laufen (`analysis.helpers`). Die Ergebnisse eines eingeschalteten Helfers sind unverändert (Programm 0.63.0).

**0.6.0** (2026-12-31): `kennzahlen.py` bestimmt je Band und Tagesviertel die Abweichung des Rauschbodens vom Üblichen (Programm 0.62.0). Kein Helfer verwendet sie; Merkmale unverändert.

**0.5.0** (2026-12-31): `linienhoehe.py` misst auch breite Linien, mit einer Umgebung bis zum 1,5-Fachen ihrer Breite auf jeder Seite; ab 3 kHz Breite gilt eine Linie ab 3 statt 6 dB als sichtbar. Der Text eines Kamms nennt die Breite der Linien und die Drift; der Hinweis auf Teiler und Vielfache entfällt (Programm 0.61.0).

**0.4.0** (2026-12-31): `tagesauszug.py` bestimmt je Tag die glatten Blöcke in den Bändern und den Rauschboden in schmalen Zellen. Der Kontext blendet die Blöcke aus, die mindestens drei Messungen dauern; alle Helfer rechnen in den Bändern ohne sie. Neue Texte für Aussendungen und Rauschbuckel (Programm 0.60.0).

**0.3.0** (2026-12-31): Neues Modul `linienhoehe.py`: Höhe einer Linie über ihrer Umgebung, gemeinsam für die Pausen eines Kamms (raster) und die Striche in den Diagrammen. Schaltpaare verbinden auch verschieden benannte Geräte, die ein Wort ab vier Buchstaben teilen (`protokoll.py`, 7j). Neues festes Feld `nicht_erkannt` in `merkmale.py`: Zeiten, in denen ein Störer noch zu sehen war, aber nicht erkannt wurde (raster). Neuer Text für die Wirkung eines Eingriffs (Programm 0.59.0).

**0.2.1** (2026-12-30): Die Texte der gestrichenen Helfer wetterbezug und wochengang entfallen (Programm 0.57.0). Merkmale der übrigen Helfer unverändert.

**0.2.0** (2026-12-30): Neue Kennzahl `stoerbilder_im_bericht` (Programm 0.55.0). Merkmale unverändert.

**0.1.3** (2026-12-27): Zeitgrenze für ausbleibende Antworten der Gerätedatenbank in `datenbank.py` (Programm 0.54.4). Ergebnisse unverändert.

**0.1.2** (2026-12-27): Ein Kommentar in `zeitreihen.py` nennt den heutigen Parameternamen (Programm 0.54.2). Ergebnisse unverändert.

**0.1.1** (2026-12-27): Ungenutzter Code entfallen (Programm 0.54.1). Ergebnisse unverändert.

**0.1.0** (2026-12-27): Startversion (Programm 0.54.0). Bis dahin konnte eine Korrektur in `zeitreihen.py` oder an der Bezugsstunde des Wetters Ergebnisse ändern, ohne dass eine Versionsnummer das zeigte.

## Frequenzliste

**3** (2026-12-27): Einzige Stelle für bekannte Frequenzen: neue Abschnitte `broadcast_bands` und `transmitters`, feste Kanalraster beim Bereich (Programm 0.53.0).

**2** (2026-12-24): Abschnitte des IARU-R1-Bandplans mit Dauersendungen: Bakenabschnitte und Datenstationen 3590–3600 kHz (Programm 0.33.0).

**1** (2026-12-14): Erste Version: 12 Einträge aus den Linien der Berichte für Station 332 (dauertraeger 0.2.0).

## Analyse-Helfer

### Gemeinsame Änderungen

Hier stehen Änderungen, die mehrere Helfer zugleich betrafen. Beim einzelnen Helfer steht dazu nur ein kurzer Satz.

**2026-12-30:** Programm 0.57.0: wetterbezug und wochengang sind gestrichen. Ihre Geschichte bleibt unten stehen. Die übrigen Helfer behalten ihre Version.

**2026-12-27:** Programm 0.54.0: Kein Helfer steigt. Neu ist die Version der Grundlagen (0.1.0).

**2026-12-27:** Programm 0.53.0: PATCH-Stufe für die zwölf Helfer mit Parametern (raster, eingriffe, aenderung, linien, tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten, dauertraeger) und für das Verfahren `stoerbilder` (0.7.3). Sie bekommen ihre Parameter fertig gemischt und die bekannten Sender aus der Frequenzliste (7i, „Parameter und Frequenzen“). Merkmale, Kennzahlen und Störbilder sind unverändert. In sechs Katalogeinträgen sind falsche oder veraltete Parameternamen berichtigt.

**2026-12-26:** Programm 0.52.0: Kein Helfer steigt. Sie bekommen auf der Kommandozeile jetzt dieselben Eingaben wie im Bericht (7i, „Kommandozeile“); die Merkmale des Berichts sind unverändert.

**2026-12-26:** Programm 0.51.3: Kein Helfer steigt. Neu ist nur, wie sie gefunden und aufgerufen werden: Der Helfer nennt seine Kategorien als einzige Stelle, und jeder läuft je Bericht einmal statt einmal je Kategorie (7h). Im Katalog entfallen `erkennung.funktion` und `erkennung.helfer`; Inhalt und Version der Einträge bleiben. Merkmale, Kennzahlen und Störbilder sind unverändert.

**2026-12-26:** Programm 0.51.2: PATCH-Stufe für raster, dauertraeger, aenderung, linien, breitband, kanten, tagesgang, wochengang, streuung, sprung, wetterbezug und eingriffe sowie für das Verfahren `stoerbilder` (0.7.2). Ihre Texte stehen jetzt in `enams/texte.py`, die steuernden Angaben in festen Feldern von `Merkmal` (7i, „Grundsätze“). Merkmale, Texte, Kennzahlen und Störbilder sind unverändert. luecken, dcf77, zeitversatz, kalibrierung und standort behalten ihre Version: Ihre Regeln und bisher auch ihre Texte liegen in `enams/merkmale.py`, die Helferdateien sind unverändert.

**2026-12-26:** Programm 0.51.1: PATCH-Stufe für aenderung, linien, raster, dauertraeger, breitband, sprung, tagesgang und streuung sowie für das Verfahren `stoerbilder` (0.7.1). Funktionen, die mehrere Module brauchen, stehen nur noch in `enams/zeitreihen.py` und `enams/tagesauszug.py` (7i, „Muster in den Messdaten“). Die Merkmale und Störbilder sind auf KW 48 und vier weiteren Zeiträumen beider Stationen unverändert. Ein doppelter Messzeitpunkt bricht die Auswertung nicht mehr mit einem Fehler ab: Die erste Messung zählt.

**2026-12-26:** Programm 0.51.0: PATCH-Stufe für alle Helfer außer standort. Sie melden selbst, wenn die Daten für eine Prüfung nicht reichen (4a). Beispiel: Am ersten, nur teilweise gemessenen Tag eines Einsatzes (Station 331, 14.11.2026) galten Neigung und Kanten als „ohne Befund“, obwohl kein Tag genug Messwerte hatte. Die Merkmale sind auf KW 48 und vier weiteren Zeiträumen beider Stationen unverändert.

**2026-12-22:** Programm 0.26.0: PATCH-Stufe für raster, aenderung, linien, tagesgang, wochengang, streuung, sprung, wetterbezug, breitband und kanten: Ihre Merkmale liefern die Beschreibung zusätzlich gegliedert (Feld `gliederung`, siehe 7f) für die Störbild-Tabelle; Erkennung, Texte und Kennzahlen sind unverändert.

**2026-12-13:** PATCH-Stufe für raster, eingriffe, aenderung, linien, tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten und dauertraeger, weil ihre Parameter in der Konfiguration englische Namen bekommen haben (z. B. `threshold_db` statt `schwelle_db`); die Ergebnisse sind unverändert.

**2026-12-05:** Rücksetzung: luecken, dcf77, zeitversatz, kalibrierung und standort standen seit dem ersten Commit auf 1.0.0 und gehen einmalig von 1.0.1 auf 0.1.1 zurück. Alle Helfer waren damals noch in Erprobung. Ältere Berichte und Einträge der Wissensdatenbank nennen noch 1.0.0 bzw. 1.0.1; sie entsprechen inhaltlich 0.1.0 bzw. 0.1.1.

**2026-12-05:** Programm 0.2.0: PATCH-Stufe für luecken, dcf77, zeitversatz, kalibrierung, standort, raster, aenderung und linien, weil im Code „Finding“ zu „Merkmal“ umbenannt wurde (7k); die Ergebnisse sind unverändert.

### luecken

**1.0.0** (2027-01-01): Als reif bewertet und eingeschaltet (Programm 0.64.0, 8a V08): 16 von 16 Fällen an 64 Messtagen bestätigt, keiner übersehen.

- Lücken nach dem Abruf der Tagesdatei sind „noch nicht abgerufen“ (Hinweis) statt „Ausfall“ (Warnung); eine Lücke über den Abruf hinweg wird geteilt. Das betrifft fünf der 16 Fälle, die übrigen sind unverändert.
- Ein täglich gleiches Fenster bleibt eine systematische Lücke mit Warnung.

**0.1.3** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.1.2** (2026-12-25): Am Tag, an dem der Einsatz beginnt oder endet, erwartet der Helfer nur Messungen innerhalb des Einsatzes (`Kontext.von_utc`, `bis_utc`; 4d). Für ganze Tage sind die Ergebnisse unverändert.

**0.1.1** (2026-12-05): Rücksetzung von 1.0.1, siehe „Gemeinsame Änderungen“.

**1.0.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**1.0.0** (2026-12-04): Erste Version.

### dcf77

**1.2.0** (2027-01-01): REFERENZSENDER_AUS erst, wenn der Träger mehr als 15 dB (bisher 6 dB) unter dem Median liegt, und unabhängig vom Rauschen, solange kein Gerätefehler vorliegt (Programm 0.66.0, 8a V04). Auf den Daten der Stationen 331 und 332 (13.11.–27.12.2026) sind das 84 statt 92 Messungen. Alle 84 liegen in einer Abschaltung nach dem Protokoll der PTB und nach dcf77logs.de.

- Es entfallen 11 Messungen mit nur schwächerem Träger, darunter ein echter Fehlalarm (21.12. 22:10).
- Es kommen 3 Messungen dazu, in denen ein höheres oder niedrigeres Rauschen die Abschaltung verdeckte (01.12. 12:10, 06.12. 09:40, 08.12. 14:40).

**1.1.0** (2027-01-01): DCF77_BANDBREITENABWEICHUNG ist gestrichen (Programm 0.65.0, 7e). Von 311 gemeldeten Messungen (Stationen 331 und 332, 13.11.–27.12.2026) war 84-mal nur der Träger schwächer, 213-mal lag ein Signal bei 80 bis 81 kHz daneben. GERAETEFEHLER_PEGELEINBRUCH und REFERENZSENDER_AUS sind unverändert.

**1.0.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**1.0.0** (2026-12-23): Der Helfer ist an echten Messdaten geprüft und plausibel (8a, V04); Erkennung und Ergebnisse sind unverändert gegenüber 0.2.0. Als erster Helfer hat er die Erprobung verlassen. Begründung: (1) Die Pegel stimmen mit den offiziellen Messdaten auf enams.de überein, die erzeugten Diagramme sind plausibel. (2) Die als „Referenzsender aus“ gemeldeten Zeiten (Station 332, 14.11.–23.12.2026) decken sich mit dem Abschaltprotokoll der PTB ([Bulletin DCF77 2026](https://www.ptb.de/cms/fileadmin/internet/fachabteilungen/abteilung_4/4.4_zeit_und_frequenz/4.42/time_bulletins/dcf/log_2026.dcf), Abschaltungen über 2 min, UTC): Alle 68 gemeldeten Messungen liegen in einer veröffentlichten Abschaltung, es gibt keinen Fehlalarm; alle Abschaltungen ab 15 min sind erkannt. Nicht erkannt sind nur kurze Abschaltungen (≤ 13 min), die das 10-min-Messraster am Rand oder gar nicht trifft. (3) Gerätefehler (Träger und Rauschen brechen gemeinsam ein) liegen außerhalb der PTB-Abschaltungen und werden davon getrennt gemeldet. Nach dem 09.12. enthält das Protokoll beim Abruf am 23.12.2026 keine Einträge, und der Helfer meldet ebenfalls keine.

**0.2.0** (2026-12-07): Die Bandbreitenabweichung nennt ihren Frequenzbereich, das breite Messfenster um 77,5 kHz. Bisher galt sie in den Diagrammen für alle Bänder.

**0.1.1** (2026-12-05): Rücksetzung von 1.0.1, siehe „Gemeinsame Änderungen“.

**1.0.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**1.0.0** (2026-12-04): Erste Version.

### zeitversatz

**0.1.2** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.1.1** (2026-12-05): Rücksetzung von 1.0.1, siehe „Gemeinsame Änderungen“.

**1.0.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**1.0.0** (2026-12-04): Erste Version.

### kalibrierung

**0.1.2** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.1.1** (2026-12-05): Rücksetzung von 1.0.1, siehe „Gemeinsame Änderungen“.

**1.0.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**1.0.0** (2026-12-04): Erste Version.

### standort

**0.1.1** (2026-12-05): Rücksetzung von 1.0.1, siehe „Gemeinsame Änderungen“.

**1.0.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**1.0.0** (2026-12-04): Erste Version.

### raster

**0.9.0** (2026-12-31): Neues Suchverfahren in Stundenmitteln mit dem H-Test aus der Pulsarsuche (7i, Programm 0.61.0). Abstände, Zeitbereiche und Zahl der Kämme sind mit 0.8.1 nur eingeschränkt vergleichbar.

- Ersetzt: Suche je Messung mit zwei Durchläufen für schmale und breite Linien, Phasenkohärenz mit Gewichtsdeckel, Auswahl des Grundrasters, Teiler und Vielfache bis 15. Der Quelltext ist trotzdem etwa gleich lang (rund 560 Zeilen Code), weil Drift, Tageswerte und das Verfolgen einzelner Linien dazugekommen sind.
- Suchbereich: Abstände von 8 bis 800 kHz statt 2 bis 200 kHz. Kämme, die kürzer als etwa 40 Minuten laufen, findet der Helfer nicht mehr; engere als 8 kHz erscheinen als mehrere Kämme mit Vielfachen ihres Abstands.
- Rundfunkbänder: Nur noch die Träger auf den Kanälen kommen aus der Suche, nicht mehr der ganze Bereich.
- Pausen: Ein Treffer während einer Pause zählt nur, wenn er in mindestens so vielen Amateurfunkbändern Linien hat, wie fehlen. Bisher genügte eine Linie. Die Pause bei DR4W am 27.12.2026 von 12:50 bis 14:30 UTC bleibt dadurch sichtbar.
- Betroffene Bänder: Ein Band zählt ab zwei Stunden und 5 % der Stunden des Kamms.
- Toleranz einer Kammlinie 40 statt 15 ppm (`comb_tolerance_ppm`): Die Doppellinien zweier Netzwerkgeräte mit leicht verschiedenem Takt gehören damit zum selben Kamm und erscheinen nicht als eigene Dauerträger.
- Kennzahlen: neu `stunden`, `breite_khz`, `besetzung`, `h`, `drift_prozent`, `temperatur_korrelation` und `je_tag`; `baender` zählt Stunden statt Messungen. Es entfallen `versatz_khz`, `linienform`, `kohaerenz_median`, `besetzung_median`, `teiler`, `grundraster_korrigiert` und `zufall_median`.
- Kontrolle: Auf einer verbogenen Frequenzachse, auf der es keinen Kamm geben kann, bleiben von rund 310 Treffern je Tag 3 bis 4 (55 Tage, zwei Stationen).

**0.8.1** (2026-12-31): Verdeckt eine breitbandige Aussendung einen Teil der Linien eines Kamms, entscheiden die übrigen, ob er noch an ist (Schritt 5a, Programm 0.60.0). Ohne diese Korrektur zerfiele sein Zeitbereich während der Aussendung. Die Rasterstörer sind in sieben Zeiträumen gleich; bei einem Kamm in KW 49, der nur im Protokoll steht, ändern sich die Zeitbereiche.

**0.8.0** (2026-12-31): Unterscheidet, ob ein Kamm in einer Lücke aus war oder nur nicht erkannt wurde, an der Höhe seiner Linien (Schritt 5a). Die Zahl der Rasterstörer ist in allen sieben geprüften Zeiträumen gleich.

- Pausen: Ein zweites Gerät mit demselben Abstand, das währenddessen schwach weiterläuft, überbrückt sie nicht mehr. Die Pause des Hauptkamms bei DR4W am 27.12.2026 von 12:50 bis 14:30 UTC ist dadurch sichtbar. In sechs weiteren Wochen der Stationen 331 und 332 entfällt ein einziger Treffer.
- Lücken: Sind die Linien noch da, bleibt der Zeitbereich eines schwachen Kamms durchgehend, z. B. in KW 47 bei 79,7 kHz einer statt 48. Die Zeiten dazwischen stehen im Feld `nicht_erkannt`, ihre Zahl in der Kennzahl `messungen_nicht_erkannt`.
- Eigener Funkbetrieb unterbricht den Zeitbereich nicht mehr, er steht im Feld `nicht_ausgewertet`. Der Hauptkamm bei DR4W hat vom 14. bis 27.12.2026 drei statt zehn Zeitbereiche.

**0.7.9** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.7.8** (2026-12-27): Ungenutzter Code entfallen: eine Funktion nur für Tests und das Merken der Treffer am Kontext, das seit 0.51.3 (ein Lauf je Bericht) keinen Zweck mehr hatte (Programm 0.54.1). Merkmale unverändert.

**0.7.7** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.7.6** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.7.5** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.7.4** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.7.3** (2026-12-26): Kämme findet nur noch dieser Helfer; `raster.auf_kamm` lässt mit der Frequenz wachsende Abweichungen zu. Messwerte bei dauertraeger 0.6.0.

**0.7.2** (2026-12-25): Der Zwischenspeicher berücksichtigt die Ergänzung einer Tagesdatei. Bis 0.7.1 galten die gespeicherten Treffer eines Tages weiter, wenn die Ergänzung erst nach der ersten Auswertung dazukam; in KW 48 fehlten so alle 425 Treffer ab 23:00 UTC. Suche und Zusammenfassung sind unverändert.

**0.7.1** (2026-12-24): Stellt seine Kämme mit den beobachteten Linien für andere Helfer bereit (`raster.kaemme`, `raster.auf_kamm`). Ein Merkmal, das auf einen Kamm verweist, trägt die Kennzahl `kaemme`; die Merkmalsnummer setzt `merkmale.verweise_einsetzen` nach dem Nummerieren in Text und Kennzahl ein. Ergebnisse unverändert.

**0.7.0** (2026-12-24): Anlass Prüfung V01 (8a): Das Grundraster wird nach der Zufallswahrscheinlichkeit gewählt statt nach dem festen Anteil von 75 % der Plätze (Schritt 4a; `raster.fundamental_advantage` ersetzt `raster.fundamental_min_share`). CB-Funk (26560–27410 kHz, Abstand 10 kHz, Versatz 5 kHz) ist ein bekanntes Kanalraster und damit Nutzsignal. Treffer desselben Rasters gehören auch bei einer Lücke bis 1 MHz zwischen den Frequenzbereichen (`raster.max_gap_khz`) und bis zum Teiler 15 (`raster.max_divisor`, bisher 10) zusammen (Schritt 5). Rasterstörer der Station 332: DR4W 14.–23.12.2026 12 statt 18, Kronach 14.11.2026 23 statt 28, Bayreuth (20.11., 30.11., 08.12. und 11.12.2026) 36 statt 37. Die Suche dauert rund 5 % länger. Außerdem liefert der Helfer die absolute Lage des Kamms (Bezugslinie, Schritt 8) und vergleicht sie mit bekannten Störquellen (`raster.sources`, Schritt 9); Prüfansicht und Merkmalstext nutzen beides.

**0.6.1** (2026-12-23): Führt Grundabstand, Frequenzbereich und Toleranz einer Gruppe je Treffer fort, statt sie jedes Mal aus allen Treffern zu bestimmen (der Aufwand wuchs quadratisch mit dem Zeitraum), und rechnet die Suche in Blöcken, die in den Cache eines Prozessorkerns passen (die parallelen Prozesse je Tag bremsten sich sonst am Arbeitsspeicher aus). Die Ergebnisse sind unverändert.

**0.6.0** (2026-12-23): Verwirft Treffer in Messungen, die in einer Sperrzeit des Funkbetriebs liegen (der Zwischenspeicher der Treffer je Tagesdatei enthält sie weiter).

**0.5.1** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.5.0** (2026-12-20): Liefert zusätzlich die beobachteten Linien des Kamms (`linien_mhz`) für die Marker in den Wasserfällen (7b) und speichert die Treffer je Tagesdatei zwischen; Erkennung und Merkmale sind unverändert.

**0.4.0** (2026-12-20): Bestimmt das Grundraster nach der Besetzung der Rasterplätze und fasst Teiler und Vielfache desselben Kamms zu einem Merkmal zusammen; durchsucht den ganzen Messbereich und meldet Rasterstörer außerhalb der Amateurfunkbänder als nicht relevant.

Ein Kamm mit 86,03 kHz auf 10 m (Kronach, 14.11.2026, 14:40–16:20 UTC) wurde je Messung als 86, 43, 28,7, 12,3 oder 9,6 kHz erkannt und deshalb erst ab 15:50 UTC gemeldet. Ursachen: Ein bis drei starke Träger neben dem Kamm bestimmten über die Leistungsgewichtung die Kohärenz (15:50 UTC: ein Träger mit 38 dB, 71 % des Gewichts, genau zwischen zwei Linien; R(86 kHz) = 0,53, R(43 kHz) = 0,99), ein Teiler passt zusätzliche Träger leichter ein, und die Besetzung der Plätze wurde nicht geprüft (bei 86 kHz 85–100 %, bei den Bruchteilen 12–59 %). Mit Gewichtsdeckel, Grundraster nach Besetzung und Gruppierung über Teiler ergibt jede Messung von 14:40 bis 16:20 UTC rund 86 kHz. Auf allen drei Einsätzen (Kronach, Bayreuth, DR4W bis 15.12.2026, zehn Bänder) bleiben 56 statt 135 Rasterstörer; 57 frühere sind wiedergefunden (gleicher Zeitbereich, gleicher Abstand oder ganzzahliges Verhältnis), 44 waren Scheinraster mit mehr Spitzen als Plätzen, die übrigen 34 gehen größtenteils im 61-kHz-Kamm auf (z. B. 5,088 = 61/12 und 4,362 = 61/14 kHz, 197–200 kHz an der Suchgrenze) oder sind der 61-kHz-Kamm in 15 m und 20 m, wo nur 6–7 Plätze ins Band passen (bis 0.3.2 als 30,5 bzw. 20,4 kHz gemeldet). 25 Merkmale sind neu, fast alle mit 2–8 Messungen und geringer Besetzung (Median 0,4). Grenzfall: Treffer mit 86,47 kHz (17:50–18:40 UTC) liegen 0,5 % neben 86,03 kHz, also genau an `raster.tolerance_spacing`. Diese Zahlen gelten für die Suche nur in den Bändern.

Mit der Suche über den ganzen Messbereich (Fenster, Zufallstest, Relevanz) ergeben dieselben Einsätze 129 Rasterstörer, davon 104 in Amateurfunkbändern (Kronach 14, Bayreuth 70, DR4W 20) und 25 außerhalb (info). Der 61-kHz-Kamm bei DR4W reicht über 10–31 MHz und betrifft 30, 20, 17, 15, 12 und 10 m statt nur 10 m; der 86-kHz-Kamm in Kronach erscheint auch auf 20–12 m, ein Kamm mit 58,26 kHz auf 160 und 80 m (610 Messungen). Mehr Merkmale als mit der Suche nur in den Bändern (56) gibt es vor allem auf 160, 80, 17 und 12 m. Laufzeit: etwa 0,5 s je Messung und Prozessorkern; Kronach (19 Tage) 5,4 min auf 12 Kernen, die Testsuite 4,6 statt 2,4 min.

**0.3.2** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.3.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**0.3.0** (2026-12-05): Breite, flache Linien werden erkannt. Testfall 160 m, 29.11.2026 11:00–12:50 UTC: Linien im Abstand 15,97 kHz, jeweils 3–4 kHz breit und nur 3–6 dB über dem Rauschboden; bis 0.2.0 lagen sie unter der Schwelle von 6 dB. Auf KW 48 (Bänder 160–10 m) kommt dieses Merkmal hinzu, zwei Merkmale mit rund 76 kHz auf 160 m werden zu einem (breite Linien, 11 Messungen an 2 Tagen); weitere neue Merkmale entstehen nicht.

**0.2.0** (2026-12-05): Bis 0.1.0 entstand bei jeder kleinen Drift von Abstand oder Versatz ein neues Merkmal; auf den Testdaten (KW 48, Bänder 160–10 m) waren das 103 Merkmale, davon die meisten für ein einziges Raster von rund 61 kHz auf 10 m. Seit 0.2.0 ist dieses Raster ein Merkmal (625 Messungen an 7 Tagen), insgesamt bleiben 23.

**0.1.0** (2026-12-04): Erste Version.

### eingriffe

**0.6.0** (2026-12-31): Der Umkehrtest ersetzt den Pegelvergleich je Band: Eine Wirkung zählt erst, wenn sich der Pegel beim Schalten ändert und beim Gegenvorgang umkehrt, in mindestens 15 Blöcken zu 30 kHz und mindestens doppelt so vielen wie an jedem anderen Tag zur selben Uhrzeit. Ohne Eingriff gelingt das 2,4 % der Paare; beim Pegelvergleich war an 13 bis 21 % der Zeitpunkte ohne Eingriff mindestens ein Band auffällig. Je Paar entsteht ein Merkmal statt eines je Vorgang und Band. Wirkungen, die schmaler als 450 kHz sind, weist der Test nicht nach. Verfahren, Messwerte und verworfene Varianten stehen in 7j.

**0.5.3** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.5.2** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.5.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.5.0** (2026-12-26): Der Pegelvergleich läuft je Band über alle Tage statt je Tagesdatei, berücksichtigt die Unsicherheit der Uhrzeit und prüft jede Änderung gegen die Änderungen ohne Eingriff. Die Kategorie hat die eigene Art „eingriff“. Verfahren, Messwerte und verworfene Varianten standen bis 0.5.3 in 7j.

**0.4.0** (2026-12-24): Nennt Störer-Merkmale, die zeitgleich mit einem Schaltvorgang beginnen oder enden. Die Helfer nutzen Ergebnisse anderer Helfer, statt dieselbe Suche zu wiederholen. Einzelheiten in 7j.

**0.3.1** (2026-12-23): Zählt nur Messungen mit Messwert und lässt Punkte in Gerätenamen stehen. Die Erkennung selbst ist unverändert.

**0.3.0** (2026-12-23): Übergeht Eingriffe des eigenen Funkbetriebs (7j), ihre Pegeländerung ist das eigene Signal. Alle übrigen Helfer erhalten in Sperrzeiten ausgeblendete Werte (NaN) und bleiben unverändert.

**0.2.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.2.0** (2026-12-05): Eingriffe im Text und in der Kennzahl `eingriff` mit Kleinbuchstaben.

**0.1.0** (2026-12-04): Erste Version.

### aenderung

**0.4.7** (2026-12-27): Offener Beginn und offenes Ende (Schritt 3a) prüft jetzt dieselbe Funktion, einmal rückwärts und einmal vorwärts in der Zeit. Bis 0.4.6 beachtete nur das offene Ende, dass eine Gegenflanke schon zu einem anderen Ereignis gehören kann; aus „an, aus, an, aus“ ab Beginn der Daten wurde deshalb ein Ereignis statt zwei. Gemessen an 63 Tagesdateien der Stationen 331 und 332, zehn Bänder und zwei weitere, Zeiträume von 7 Tagen ab jedem Starttag: in 8 von 756 Messreihen ein Ereignis mehr (1725 → 1733), keines entfällt. Nach Kalenderwochen ausgewertet bleiben alle Merkmale gleich.

**0.4.6** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.4.5** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.4.4** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.4.3** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.4.2** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert. Durch den Nachbarvergleich Verworfenes steht im Protokoll.

**0.4.1** (2026-12-26): Die Funktion `nachbarreihe` ist für sprung zugänglich. Ergebnisse unverändert.

**0.4.0** (2026-12-24): Anlass Prüfung V02 (8a): Nachbarvergleich (Schritt 4a), Periode nur an einem deutlichen Maximum der Autokorrelation (Schritt 5), Paarung und Einbruch-Regel mit begrenzter Reichweite (Schritte 3 und 3a), allmählicher Rückgang vor dem Rand der Daten (Schritt 3b). Neue Kennzahl `daneben_db` je Bereich. Der Pegel neben den Bändern entsteht beim Einlesen je Tagesdatei (`aenderung.nachbarpegel`, `Kontext.nachbarn`), wie die Kandidaten der Dauerträger.

Ergebnis auf allen drei Einsätzen bis 24.12.2026, Bänder 160–10 m: Kronach 4 statt 2 Merkmale, Bayreuth 42 statt 43, DR4W 7 statt 15; Perioden nur noch vier, alle in 160 m bei DR4W (4,27–4,88 kHz). Einordnung in 8a, V02. Die bis 0.3.3 in KW 48 genannte Periode von 2,10 kHz war keine.

**0.3.3** (2026-12-23): Nennt bei offenen Ereignissen an einer Sperrzeit den eigenen Funkbetrieb als Grund statt „Datenlücke“. Die Erkennung selbst ist unverändert.

**0.3.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.3.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.3.0** (2026-12-08): Verbindet Anstieg und Abfall bis 24 h statt 12 h auseinander; damit gibt es zwischen den Ereignissen von aenderung und den dauerhaften Stufen von sprung (ab 24 h) keine Lücke mehr.

Ergebnis 13.11.–07.12.2026, KW 48 und 30.11.–07.12., alle Bänder: Die Merkmale sind identisch mit 0.2.0 (53, 14 und 11). Es gibt acht Paare aus Anstieg und passendem Abfall mit 12–24 h Abstand, etwa 12 m 22.11. 17:00 bis 23.11. 08:30; keines ist ein Rechteck. Dazwischen liegt der Pegel im Median nur 0,5–2,9 dB über dem Ausgangswert und nur zu 12–65 % über der halben Sprunghöhe, es sind also zwei voneinander unabhängige Kanten. Die Höchstdauer war auf diesen Daten nie der Grund, ein Ereignis zu verwerfen; sie schließt die Lücke für künftige Störer, die 12–24 h laufen. Zeitbereiche ab einem Tag bekommen im Diagramm keine Markierung (7k). Ein Ereignis von genau 24 h oder ein Merkmal, dessen Bänder um bis zu zwei Messschritte versetzt schalten und zusammen auf 24 h oder mehr kommen, bleibt deshalb ohne Markierung; es steht dann nur in der Liste der Merkmale.

**0.2.0** (2026-12-08): Meldet Ereignisse mit offenem Beginn oder Ende. Anlass war der 06.12.2026 ab 15:10 UTC (160 m +17 dB), den bis dahin kein Helfer zur richtigen Zeit meldete.

Ergebnis 16.11.–07.12.2026: Die geschlossenen Ereignisse sind unverändert (38). Neu ist ein Ereignis mit offenem Ende ab 06.12. 15:10 UTC in 160 m (+17,3 dB) und 80 m (+6,6 dB) bis mindestens 07.12. 11:10 UTC, danach Datenlücke. Der Pegeleinbruch am 27.11. 07:10 UTC (alle Bänder rund 20 dB unter dem Rauschboden, danach Datenlücke) erscheint nicht als offenes Ereignis.

**0.1.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version.

### linien

**0.3.6** (2026-12-31): Die Suche nach dem Kamm in einem Band (Schritt 6) verträgt Bereiche, in denen eine breitbandige Aussendung ausgeblendet ist (Programm 0.60.0). Merkmale unverändert.

**0.3.5** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.3.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.3.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.3.2** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.3.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.3.0** (2026-12-26): Die Grundfrequenz gilt nur noch mit Beleg. Bis 0.2.2 war sie die größte Frequenz, zu deren Vielfachen mindestens zwei Linien auf 1,5 Bins genau passen. Das gelang bei zwei zufälligen Linien in 96 % der Fälle, ab drei Linien immer. Jetzt misst der Helfer die Lage der Linien genauer als einen Bin, berechnet die Zufallswahrscheinlichkeit und nennt die Grundfrequenz gesichert, möglich oder gar nicht. Der Befund, das gemeinsame Schalten, bleibt davon unberührt; der Katalog heißt entsprechend „Gemeinsam schaltende Linien im Langwellenbereich“ statt „Geschaltete Oberwellen einer Taktfrequenz“. Verfahren, Eichung und Ergebnisse stehen in 7i, Helfer „linien“.

**0.2.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.2.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.2.0** (2026-12-08): Vergleicht nur mit Messungen ohne Störer und weist die Quelle in einem Band auch über den gleichzeitig schaltenden Rauschboden nach. Anlass war der 06.12.2026 ab 15:10 UTC (160 m +17 dB), den bis dahin kein Helfer zur richtigen Zeit meldete.

**0.1.1** (2026-12-05): „Merkmal“ statt „Finding“ im Code (Programm 0.2.0). Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version.

### tagesgang

**0.3.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.3.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.3.2** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.3.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.3.0** (2026-12-26): Für wiederkehrende Störer zu festen Uhrzeiten gilt der Tag jetzt als Ring, und jeder Tag wird einzeln geprüft. Bis 0.2.0 musste ein Fenster ganz zwischen 0 und 24 Uhr Ortszeit liegen, zu jeder seiner Uhrzeiten an 60 % der Tage 3 dB über dem Tagesmedian sein und im mittleren Tagesprofil zwei scharfe Kanten haben. Unbemerkt blieben deshalb meist Verbraucher, die nachts nach Zeitplan laufen, Fenster von 12 h und mehr und Quellen, deren Zeiten etwas schwanken. Gemessen mit künstlichen Fenstern auf echten Pegelreihen (Stationen 331 und 332, zwölf Bänder, je 7 Tage), gefunden in %:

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

**0.2.0** (2026-12-26): Nennt die Zeiten, über die er nichts aussagt, siehe kanten 0.2.0.

**0.1.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### wochengang (gestrichen)

Mit Programm 0.57.0 entfernt.

**0.1.6** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.1.5** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.1.4** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.1.3** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert. `wochengang.min_weekend_days` entfällt. Der Wert 1 war wirkungslos, weil `min_weekends` = 2 mehr verlangt.

**0.1.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### streuung

**0.3.5** (2026-12-30): Beschreibung angepasst: Nächtliche Unruhe steht nur noch im Protokoll (Programm 0.55.0). Merkmale unverändert.

**0.3.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.3.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.3.2** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.3.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.3.0** (2026-12-25): Der Bezug eines Tages entsteht nur aus den Uhrzeiten, zu denen er selbst Messungen hat. Bis 0.2.1 stand auch ein angebrochener Tag, z. B. der Abend nach einem Umzug, ganzen Tagen gegenüber. Die Streuung hängt aber von der Uhrzeit ab: In Abschnitten von 6 h liegt ihr Median je Band beim 0,6- bis 1,8-Fachen des ganzen Tages, von 160 bis 40 m beim 0,7- bis 1,4-Fachen (Station 332, 16.11.–23.12.2026). Anlass: 80 m am 12.12.2026 mit Messungen ab 14:50 UTC streute mit 1,2 dB 2,8-mal so stark wie ganze Tage (0,4 dB) und wurde gemeldet; gegenüber den übrigen Abenden (0,5 dB) ist es das 2,2-Fache, der angebrochene Tag als Ganzes also unauffällig; gemeldet wird nur sein unruhiger Teil (siehe unten). Für die 320 geprüften Bandtage ohne Lücken ist der Bezug exakt gleich geblieben. Allgemein seltener werden die Meldungen dadurch nicht: Von 12 840 künstlich gekürzten Tagen, die als ganze Tage unauffällig sind, meldet 0.2.1 24 und 0.3.0 27, davon 23 dieselben. Diese Reste schwanken auch gegenüber denselben Uhrzeiten mindestens 2,5-mal so stark; am ganzen Tag überwiegt der ruhige Teil. Eine Mindestabdeckung der Vergleichstage (50 oder 80 % der Uhrzeiten) verhinderte keine Fehlmeldung, machte aber in Zeiträumen von 3 bis 7 Tagen 4 bis 18 % der ganzen Tage unprüfbar; darauf verzichtet der Helfer.

Dieselbe Version prüft zusätzlich Tagesabschnitte (7i), weil Unruhe von wenigen Stunden den Wert eines ganzen Tages kaum ändert. Gemessen wurde auf echten Pegelreihen (Station 332 in Bayreuth 16.11.–12.12. und DR4W 12.–24.12., Station 331 14.11.–02.12.2026, je zehn Bänder):

- **Versatz:** Beginnen die Abschnitte alle 2 h, auch über Mitternacht, fällt eine künstliche Unruhe von 6 h bei Zusatzschwankungen von 1,5/2/4 dB in 66/91/99 % der Fälle auf, alle 4 h nur innerhalb des Tages in 55/72/87 %; jede Stunde bringt kaum mehr (70/91/99 %; alle Werte mit Faktor 2,5).
- **Eigener Faktor:** Abschnitte streuen von Natur aus stärker um ihren typischen Wert als ganze Tage; das 99-%-Quantil des Verhältnisses liegt bei 2,3 bis 5,0 statt 1,8 bis 2,8. Mit Faktor 3 statt 2,5 meldet der Helfer auf diesen Daten 16 statt 28 Ereignisse. Auf ruhigen Bändern (typisch unter 0,4 dB) entgehen ihm dadurch höchstens 3 von 100 künstlichen Störungen von 8 h, auf unruhigen bis zu 18.
- **Beginn und Ende:** Die Grenzen der Abschnitte treffen den wahren Beginn und das wahre Ende selten (beide auf 60 min genau in höchstens 22 % der Fälle). Mit der Eingrenzung auf die großen Differenzen sind es je nach Stärke 71 bis 88 %, der mittlere Fehler (Median) beträgt 0 bis 10 min.
- **Ergebnis:** Neu gemeldet werden in Bayreuth die Nächte 25.11. (160 m) und 27./28.11. (160 und 80 m), bei DR4W die Abende 12.12. 15:50–22:00 (80 m, 1,9 statt 0,5 dB), 19./20.12. 17:10–00:10 (40 m) und 21.12. 15:00–23:30 UTC (60 m). Alle sechs Merkmale liegen nachts auf 160 bis 40 m. In den Stunden der drei Merkmale aus Bayreuth war auch Station 331 in Kronach, rund 40 km entfernt, auf demselben Band unruhig (3,4- bis 7,3-Faches des Üblichen); für die Tage bei DR4W liegen von dort keine Daten vor.
- **Nächtliche Unruhe:** Auf Bändern bis 10 MHz zählt Unruhe nicht als Störer, wenn sie fast nur bei Dunkelheit auftritt (Festlegung 25.12.2026). Die sechs Merkmale liegen zu 98 bis 100 % im Dunkeln. An Station 331 blieb 40 m am 15.11. von 00:30 bis 11:10 UTC auch am Vormittag unruhig (58 % im Dunkeln) und gilt weiter als Störer; „mehr als die Hälfte im Dunkeln“ hätte dort zu viel verborgen. Die Grenze von einem Viertel bei Tageslicht allein genügt nicht: Sind an einem Wintertag beide Nachthälften unruhig (künstlich +3 dB auf allen 128 Bandtagen der Station 332 von 160 bis 40 m), fällt 113-mal der ganze Tag auf, und der ist nie zu drei Vierteln dunkel. Mit der zweiten Bedingung (bei Tageslicht überwiegen die kleinen Differenzen) gelten 92 % dieser Tage als nächtlich; an den übrigen war das Band auch bei Tageslicht unruhiger als sonst. Von künstlich rund um die Uhr unruhigen Tagen gelten 7 % als nächtlich, fast alle vom 25. und 27.11., an denen die meisten Messungen bei Tageslicht fehlen.

**0.2.1** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.2.0** (2026-12-20): Zeitbereich nur über die Messungen des Tages von der ersten bis zur letzten statt des ganzen UTC-Tags (Programm 0.17.0).

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### sprung

**0.4.5** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.4.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.4.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.4.2** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.4.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert. Durch den Nachbarvergleich Verworfenes steht im Protokoll. Der Helfer prüft das Rauschen neben dem Band jetzt zuletzt, damit nur dasteht, was sonst gemeldet worden wäre.

**0.4.0** (2026-12-26): Nachbarvergleich wie bei aenderung. Eine Stufe zählt nur noch, wenn sich das Rauschen neben dem Band im Mittel beider Seiten um mindestens 40 % der Stufe in dieselbe Richtung ändert (`sprung.beside_min_fraction`). Neue Kennzahl `daneben_db`. Gemessen auf allen Einsätzen (Station 332 in Kronach, Bayreuth und bei DR4W, Station 331; zwölf Bänder, zusammen 13.11.–24.12.2026):

- **Ergebnis:** Über ganze Einsätze entfällt 1 von 16 Stufen, das Ende des 9A DX Contest auf 40 m bei DR4W (im Band −3,8 dB, daneben −0,9 dB). Im Bericht 12.–24.12.2026 stand sie mit 73 dB·h auf Rang 1; dort steht jetzt ein geschalteter Breitbandstörer mit 32 dB·h. In Wochenfenstern, die alle 6 h beginnen, entfallen 17 von 220 Stufen: alle 12 aus zwei Contests auf 40 m (9A DX bei DR4W und CQ WW DX CW am 28./29.11. in Kronach) und 5 auf 630 m. Die übrigen Stufen sind unverändert.
- **Schwelle:** Bei diesen Contests änderte sich das Rauschen daneben um höchstens 34 % der Stufe, bei allen anderen Stufen in den zehn Bändern des Berichts um mindestens 74 % (ganze Einsätze, Wochenfenster und 2628 Berichtszeiträume aus ganzen Tagen). Mit den 25 % von aenderung bliebe der 9A DX Contest in 5 von 10 Wochenfenstern stehen, mit 30 % noch in 3 von 30 Berichtszeiträumen. Der Grund: Über Tage ändert sich das Rauschen auch von selbst um etwa 1 dB, bei einer Stufe von 3 bis 4 dB ist das schon ein Viertel. Die Ereignisse von aenderung dauern nur Stunden, dort bleibt es bei 25 %.
- **Leistung:** Künstliche Signale nur im Band (4/6/10 dB über 30 bis 96 h auf echten Pegelreihen) werden in 3/1/0 % der Fälle noch gemeldet. Eine Quelle mit gleichmäßigem Spektrum geht in 1/0/0 % verloren, eine, die nur auf einer Seite über das Band hinausreicht, in 10 bis 16 %.
- **Grenze 630 m:** Die Stufe bei DR4W am 16.12.2026 (+3,0 bis +4,2 dB) liegt je nach Zeitraum bei 31 bis 55 % und fehlt deshalb in manchen kürzeren Zeiträumen. Neben diesem Band liegen Funkfeuer und ab 526,5 kHz Mittelwellen-Rundfunk; wahrscheinlich verdecken sie dort einen Teil der Änderung. 630 m gehört nicht zu den Bändern des Berichts.

Eine verworfene Stufe hinterließ wie bei aenderung keine Spur im Protokoll (seit sprung 0.4.1 und aenderung 0.4.2 steht sie dort).

**0.3.0** (2026-12-26): Zeitbereich ist die Zeit mit dem höheren Pegel. Bis 0.2.2 trug das Merkmal nur die Messung an der Stufe. In die Priorität (7k) gingen dadurch 10 min ein, und als Ruhepegel galt auch die Zeit mit dem höheren Pegel: In den gespeicherten Berichten hatten 21 von 22 solchen Störbildern die Priorität 0. Sinkt der Pegel dauerhaft, war der Störer vorher aktiv; dann zählt dieser Abschnitt (Festlegung 25.12.2026). Damit der Zeitbereich stimmt, bestimmt der Helfer Zeitpunkt und Dauer jetzt nach der Mehrheit der Messungen (7i). Gemessen mit künstlichen Störern auf echten Pegelreihen (Station 332 in Bayreuth 16.11.–12.12. und DR4W 12.–24.12., Station 331 14.11.–02.12.2026, je zehn Bänder):

- **Priorität:** Bei Störern von 5 und 10 dB über 30 bis 96 h stimmt der Zeitbereich in Zeiträumen von einer Woche in 90 bis 96 % der Fälle zu mindestens 80 % mit dem wahren überein, über einen ganzen Einsatz in 80 bis 83 %. Die Priorität liegt in 94 bis 97 bzw. 85 bis 89 % der Fälle zwischen dem 0,5- und dem 1,5-Fachen des wahren Werts; 0.2.2 ergab immer 0.
- **Zeitpunkt:** Stufen von 4/6/10 dB in der Mitte einer Woche liegen in 88/95/99 % der Fälle auf 1 h genau (0.2.2: 45/53/56 %), Stufen 26 bis 50 h vor dem Ende oder nach dem Beginn der Daten in 95 % (52 bis 57 %). Gefunden werden etwa gleich viele: 91/97/106 von je 120 (94/98/107).
- **Ende:** Endet ein Störer von 4/5/10 dB schon 6 oder 18 h vor dem Ende der Daten, nennt der Text in 83/86/96 % der Fälle das richtige Ende (0.2.2: 15/15/19 %, sonst meist „bis zum Ende des Zeitraums“). Hält er bis zum Ende an, nennt der Text in 1 bis 3 % der Fälle zu Unrecht eine Rückkehr.
- **Kurze Ereignisse:** Von je 240 Ereignissen mit 20 h Dauer erscheint der Beginn 3-mal und das Ende 10-mal als dauerhafte Stufe (0.2.2: 38- und 115-mal), bei 14 h 2- und 6-mal (5- und 23-mal).
- **Ergebnis:** Auf den drei Einsätzen und ihren Kalenderwochen bleiben 8 von 12 Stufen. Vier entfallen, weil ein Pegel dort weniger als 24 h anhielt, z. B. 160 m am 07.12. 11:30 UTC: Das ist das Ende des Ereignisses vom 06.12. 15:10. Die übrigen haben jetzt Prioritäten von 73 bis 962 dB·h.
- **Grenze Funkbetrieb:** Die Stufe auf 40 m bei DR4W am 20.12. 14:00 UTC (73 dB·h) ist keine Störung, sondern das Ende des [9A DX Contest](https://www.dxzone.com/events/contest/9a-dx-contest/) (19.12. 14:00 bis 20.12. 14:00 UTC): Im Band sinkt der Pegel um 2,5 dB, daneben im Mittel nur um 0,4 dB (16 %). Bei den übrigen sieben Stufen ändert sich das Rauschen neben dem Band um 83 bis 131 % der Änderung im Band. Ab sprung 0.4.0 entfällt sie.
- **Grenze großräumige Ursache:** Ein höherer Pegel über Tage muss keine Quelle vor Ort haben. In Kronach (Station 331) steht jetzt ein Pegelsprung auf 160, 80 und 60 m mit 962 dB·h auf Rang 1 (22.–30.11.2026). In denselben Tagen lag der Pegel auch im rund 40 km entfernten Bayreuth höher: auf 160/80/60 m um 3,1/2,7/2,6 dB, in Kronach um 5,0/4,5/3,6 dB; die Mediane über je 6 h beider Stationen korrelieren mit r = 0,79/0,77/0,56. Das spricht für eine großräumige Ursache. Der Katalogeintrag rät deshalb zum Vergleich mit einer anderen Station.

**0.2.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.2.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.2.0** (2026-12-08): Legt Stufen am Rand der Daten auf die scharfe Kante und erkennt die Rückkehr auf den alten Pegel. sprung 0.1.0 hatte den Störer vom 06.12. als dauerhafte Stufe ab 13:30 UTC (je nach Zeitraum 13:10–14:20 UTC) „bis zum Ende des Zeitraums“ gemeldet, obwohl er am 07.12. vor 11:30 UTC wieder aus war.

Ergebnis: Auf acht Zeiträumen zwischen 13.11. und 07.12.2026 (alle Bänder) sind alle Stufen gleich wie mit 0.1.0, auch 13.11.–03.12. und KW 48. Es entfallen nur die Stufen vom 06.12. (2200, 160, 80, 60 und 40 m), weil der Störer nach etwa 20 h wieder aus war.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### wetterbezug (gestrichen)

Mit Programm 0.57.0 entfernt.

**0.3.5** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.3.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.3.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.3.2** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.3.1** (2026-12-26): Der Rangtest steht jetzt in `enams/zeitreihen.py`. Die Ergebnisse sind unverändert.

**0.3.0** (2026-12-26): Pegel und Wetter gehören jetzt zur selben Stunde (Bezugsstunde, 7d). Bis 0.2.1 lagen Niederschlag und Wind eine Stunde zu spät. Das Verfahren selbst ist unverändert. Gemessen mit denselben Wetterdaten, nach der alten und der neuen Zuordnung eingelesen, je Fall rund 40 h Regen mit Pausen von mindestens 1 h:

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

**0.2.1** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.2.0** (2026-12-19): Befunde müssen signifikant sein: p-Wert je Test aus der effektiven Stichprobengröße, danach Benjamini-Hochberg über alle Tests des Laufs (7i). Anlass: Bis 0.1.1 entstanden auf zwei Tagen Befunde mit entgegengesetzten Vorzeichen (12./13.12.2026: Luftfeuchte 40 m r = +0,66, 60 m r = −0,58), und ein Befund der Berichte vom 14./16.12. (Luftfeuchte 10 m und 12 m, r ≈ −0,6) war mit den später geprüften Wetterdaten nicht mehr vorhanden. Auf unabhängigen, glatten Zufallsreihen ergab nur |r| ≥ 0,5 in jedem Fall Scheinbefunde; eine effektive Stichprobe allein aus dem Abstand von einer Stunde (Bretherton et al. 1999) lieferte noch in 20 % der Tests p < 0,05, die Summe bis 24 h 2–6 % (2 bis 14 Tage).

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### breitband

**0.4.5** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Die Beschreibung nennt auch, wie die Gegenprobe mit Gewittern auf der Kommandozeile arbeitet. Merkmale unverändert.

**0.4.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.4.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.4.2** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.4.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert. Messungen, die der eigene Funkbetrieb ausblendet, zählen nicht mehr als vorhandene Messungen.

**0.4.0** (2026-12-26): Ob während eines Ereignisses ein Gewitter in der Umgebung war, sagen jetzt die Meldungen der Flughäfen (7d). Bis 0.3.0 kam die Kennzahl `gewitterstunden` aus den Wetterdaten, die Gewitter nicht enthalten, und war deshalb immer 0. Jetzt zählt sie die Stunden mit Gewitter im Umkreis; leer (`null`) heißt nicht geprüft. Neu ist `gewitter_abstand_km`, der Abstand des nächsten meldenden Flughafens. Welche Ereignisse der Helfer findet, ist unverändert. In den bisherigen Messzeiten (14.11.–25.12.2026) meldete kein Flughafen näher als 130 km ein Gewitter; der Hinweis ist deshalb noch nicht an Messdaten geprüft (8a, V11).

**0.3.0** (2026-12-26): Nennt die Zeiten, über die er nichts aussagt, siehe kanten 0.2.0.

**0.2.0** (2026-12-25): Ein längeres Ereignis blendet seine eigenen Blöcke nicht mehr aus. Bis 0.1.2 ließ die Übersicht außer den Rundfunkbändern auch „dauerhaft belegte“ Blöcke weg: solche, deren 90-%-Quantil über die Zeit mehr als 6 dB über dem Median lag (`breitband.occupied_db`, entfallen). Bei einem Dauerträger sind beide Werte gleich, er blieb also drin. Getroffen wurde, was sich änderte: Dauerte ein Ereignis mehr als etwa ein Zehntel des Zeitraums, verschwand es samt seinen Blöcken, und dieselbe Anhebung stand je nach Berichtszeitraum im Bericht oder nicht. Jetzt entscheidet nur noch die Frequenz, welche Blöcke ausgewertet werden. Prüfung auf echten Messdaten mit künstlicher Anhebung um 10 dB (Stationen 331 und 332, 1 bis 7 Tage): 0.1.2 fand Ereignisse bis 10 % des Zeitraums vollständig und ab 15 % keines, 0.2.0 meldet bei 30 % noch mindestens 95 % ihrer Dauer. Vergleich auf 230 Zeiträumen von 1 bis 42 Tagen (Station 332, 13.11.–24.12.2026): In den 197 Zeiträumen ohne den Standortwechsel am 12.12. entstehen dieselben Neigungsmerkmale, und die Anhebung eines Ereignisses ändert sich um höchstens 0,3 dB. In den 33 Zeiträumen mit dem Wechsel waren bis zu 86 % der Blöcke ausgeblendet; Neigungen, Ereignisse und Impulse, die nur aus dem Rest entstanden, entfallen. Dafür erscheint dort die Zeit am alten Standort als Ereignis (12.12. bis 13:10 UTC, rund 12 dB höherer Rauschboden): Das ist der Ortswechsel und keine Störung; seit Programmversion 0.38.0 wertet der Bericht nur die Messungen des eigenen Einsatzes aus (4d), und das Ereignis entfällt. Endet ein Ereignis an einem anderen Tag, nennt sein Text das Datum.

**0.1.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### kanten

**0.2.4** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.2.3** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.2.2** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.2.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert. Messungen, die der eigene Funkbetrieb ausblendet, zählen nicht mehr als vorhandene Messungen.

**0.2.0** (2026-12-26): kanten, breitband 0.3.0 und tagesgang 0.2.0: Die Helfer nennen die Zeiten, über die sie nichts aussagen. Sie beurteilen ganze Tage (kanten, breitband bei der Neigung, tagesgang bei der Sonne) oder Nächte (tagesgang bei der Dämmerung) und lassen Tage mit weniger als der Hälfte der Messungen aus, z. B. den Tag, an dem ein Einsatz beginnt. Bisher galten solche Zeiten als Zeit ohne den Störer: für die Priorität als Ruhe, für die Gruppierung als „nicht aktiv“ (7k); bei kanten galten sie zwischen zwei ausgewerteten Tagen als aktiv. Jetzt stehen sie in der Kennzahl `nicht_ausgewertet` (Zeitbereiche, nur wenn es welche gibt; `merkmale.nicht_ausgewertet`), und das Störbild zählt sie weder als aktiv noch als ruhig. Welche Merkmale entstehen, ist unverändert. Es ist eine Kennzahl und kein neues Feld von `Merkmal`, weil nur diese drei Helfer sie brauchen; die übrigen beurteilen auch angebrochene Tage (streuung ab 6 h) oder den Zeitraum als Ganzes.

**0.1.3** (2026-12-25): Angepasster Aufruf der gemeinsamen Übersicht. Ergebnisse unverändert.

**0.1.2** (2026-12-22): Beschreibung zusätzlich gegliedert (Programm 0.26.0). Ergebnisse unverändert.

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).

### bloecke

**0.1.0** (2026-12-31): Neuer Helfer für breitbandige Aussendungen aus der Ferne und dauerhafte Rauschbuckel (7i, Programm 0.60.0).

- Aussendungen vom 14. bis 27.12.2026 bei DR4W: 40 m in 24,5 % der Messungen, 17 m 4,5 %, 30 m 3,9 %, 15 m 3,6 %, 12 m 0,3 %. Auf irgendeinem Band waren es 36 %, in den Wochen davor 10 bis 21 %.
- Rauschbuckel: bei DR4W 3,681–3,730 MHz (+2,3 dB) und 28,064–28,098 MHz (+4,4 dB), in Kronach (KW 47) 3,696–3,852 MHz (+2,9 dB), sonst keine.
- Verworfene Fassungen der Regel für Blöcke: Mit dem Tagesmedian als üblichem Pegel fehlte eine Aussendung, die am 20.12.2026 auf 40 m 13,5 Stunden lang dieselbe Frequenz belegte. War die Glattheit im Mittel über den ganzen erhöhten Bereich verlangt, fehlten Blöcke mit Funkbetrieb direkt daneben, und eine driftende örtliche Linie auf 10 m galt als Aussendung.

### dauertraeger

**0.6.5** (2026-12-27): Die Beschreibung im Quelltext nennt die heutigen Parameternamen (Programm 0.54.2). Merkmale unverändert.

**0.6.4** (2026-12-27): Bekommt seine Parameter fertig gemischt (Programm 0.53.0). Merkmale unverändert.

**0.6.3** (2026-12-26): Texte aus `enams/texte.py`, steuernde Angaben in festen Feldern (Programm 0.51.2). Merkmale unverändert.

**0.6.2** (2026-12-26): Gemeinsame Funktionen aus `enams/zeitreihen.py` und `enams/tagesauszug.py` (Programm 0.51.1). Merkmale unverändert.

**0.6.1** (2026-12-26): Meldet selbst, wenn die Daten für eine Prüfung nicht reichen (Programm 0.51.0). Merkmale unverändert.

**0.6.0** (2026-12-26): dauertraeger 0.6.0 und raster 0.7.3: Kämme findet nur noch der Helfer raster. Bis 0.5.0 suchte dauertraeger zusätzlich selbst nach Linien in gleichem Abstand und ließ sie ohne Hinweis weg, auch in Amateurfunkbändern und ohne nachgewiesenen Kamm. Je mehr Linien es gab, desto mehr solche Kämme fand er. Jetzt steht jeder Dauerträger in genau einem Merkmal: als eigener Kandidat, als Nutzsignal, als Linie eines Kamms oder bei den Linien außerhalb der Bänder. Gemessen auf allen Einsätzen (Station 332 in Kronach, Bayreuth und bei DR4W, Station 331; 13.11.–24.12.2026):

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

**0.5.0** (2026-12-24): Dauerträger, die Linien eines Kamms aus raster sind, stehen je Kamm in einem Merkmal mit Verweis auf den Rasterstörer und bilden kein eigenes Störbild. Der Helfer nutzt dafür das Ergebnis von raster, statt dieselbe Suche zu wiederholen (Programm 0.35.0).

**0.4.0** (2026-12-24): Eine Linie in einem Amateurfunkband, die laut Frequenzliste einer zulässigen Nutzung entspricht (z. B. Bake oder Datenstation laut Bandplan, kein auffälliger Eintrag), ist ein Nutzsignal: eigenes Merkmal mit Kennzahl `relevant` = False und Zusatz „Nutzsignal, nicht relevant“, kein Störbild, kein Platz unter den höchstens fünf Merkmalen je Band. Anlass: Prüfung V03, 3594,6 kHz ist eine Datenstation (8a). Bis 0.3.0 galt sie als Störer-Kandidat mit eigenem Störbild. Außerdem prüft der Helfer die Gesamtbreite eines Signals (7i): Breite Signale, von denen nur die Spitze 80 % Anteil erreicht, gelten nicht mehr als Dauerträger. Anlass: Prüfung V03, 1859 kHz ist ein rund 3 kHz breites Signal, das auch der WebSDR Twente empfängt. Auf 14.–23.12.2026 (Station 332) entfallen dadurch 1859,7, 2607,7, 6500,2 und 8494,8 kHz (8–9 Bins); alle übrigen 59 Linien sind unverändert (höchstens 5 Bins).

**0.3.0** (2026-12-22): Fasst Linien außerhalb der Amateurfunkbänder in einem eigenen Merkmal mit Kennzahl `relevant` = False zusammen; für den Amateurfunk sind sie keine Störer und bilden kein Störbild (wie bei raster ab 0.4.0). Bis 0.2.0 standen sie mit den übrigen Linien in Amateurfunkbändern (über 5 je Band) in einem Merkmal; diese fasst jetzt ein eigenes Merkmal zusammen. Die Beschreibung ist zusätzlich gegliedert (Programm 0.26.0).

**0.2.0** (2026-12-14): Prüft jede Linie gegen die zentrale Frequenzliste (`wissen/frequenzliste.yaml`, 7h) und nennt das Ergebnis im Text und in der Kennzahl `frequenzliste`; welche Linien gefunden werden, ist unverändert.

**0.1.1** (2026-12-13): Parameter mit englischen Namen. Ergebnisse unverändert.

**0.1.0** (2026-12-05): Erste Version (Programm 0.4.0).
