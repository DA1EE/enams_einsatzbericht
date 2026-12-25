# Lesefassung des Architekturdokuments: Markdown + PlantUML + Bilder -> HTML und PDF
DOC    := docs/architektur.md
BUILD  := build
FILTER := docs/pipeline/plantuml.lua
CSS    := docs/pipeline/stil.css
TITEL  := ENAMS-Auswertung – Architektur
PANDOC := pandoc $(DOC) --from=markdown --resource-path=docs:. --lua-filter=$(FILTER) \
          --toc --toc-depth=2 --standalone --metadata title="$(TITEL)" --css=$(CSS)

# Lokale Umgebungsvariablen (z. B. ENAMS_TESTDATEN) aus .env, falls vorhanden
-include .env
export

.PHONY: docs bilder test test-parallel referenz clean hooks geheimnisse

docs: $(BUILD)/architektur.html $(BUILD)/architektur.pdf

$(BUILD)/architektur.html: $(DOC) $(FILTER) $(CSS) $(wildcard docs/bilder/*)
	mkdir -p $(BUILD)
	$(PANDOC) --embed-resources -o $@

# PDF aus der HTML-Fassung: Dort sind Bilder und Diagramme schon eingebettet; direkt aus pandoc fehlten die Bilder
# aus docs/bilder (WeasyPrint löste ihre Pfade vom Projektordner aus auf).
$(BUILD)/architektur.pdf: $(BUILD)/architektur.html
	weasyprint $< $@

# Python der Projektumgebung (.venv), sonst das des Systems
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

# Beispielbilder des Architekturdokuments mit dem Paket enams aus den Testdaten neu erzeugen
# (ENAMS_TESTDATEN aus .env oder Ordner testdaten/; _gemeinsam.py ist kein eigenes Skript)
bilder:
	for s in docs/skripte/[!_]*.py; do $(PYTHON) -I "$$s" docs/bilder || exit 1; done

test:
	python3 -m pytest -q

# Alle Tests in fünf Gruppen gleichzeitig; Gruppen nach gemessener Dauer ausgewogen. Gruppe 3 liest Datenbankauszug und
# KW 48 gemeinsam, Gruppe 4 ist der Ergebnisvergleich. Neue Testdateien kommen von selbst in Gruppe 5. Die Ausgabe je
# Gruppe erscheint am Stück; schlägt eine Gruppe fehl, laufen die anderen zu Ende.
TEST_1 := tests/test_bericht.py
TEST_2 := tests/test_helfer.py tests/test_muster.py
TEST_3 := tests/test_abruf.py tests/test_geraetedaten.py tests/test_regression_332.py tests/test_wissen.py
TEST_4 := tests/test_ergebnisvergleich.py
TEST_5 := $(filter-out $(TEST_1) $(TEST_2) $(TEST_3) $(TEST_4),$(sort $(wildcard tests/test_*.py)))
TESTGRUPPEN := $(addprefix testgruppe-,1 2 3 4 5)

test-parallel:
	@$(MAKE) --no-print-directory --jobs=5 --keep-going --output-sync=target $(TESTGRUPPEN)

.PHONY: $(TESTGRUPPEN)
$(TESTGRUPPEN): testgruppe-%:
	@echo "Testgruppe $*: $(notdir $(TEST_$*))"
	@$(PYTHON) -m pytest -q -p no:cacheprovider $(TEST_$*)

# Ergebnisvergleich: Referenz (tests/referenz) nach einer beabsichtigten Änderung neu schreiben. Sie gehört in denselben
# Commit wie die Änderung; ihr Diff zeigt, welche Ergebnisse sich geändert haben.
referenz:
	$(PYTHON) -m pytest -q -p no:cacheprovider $(TEST_4) --update-reference

clean:
	rm -rf $(BUILD)

# Git-Hooks aktivieren (einmal nach dem Klonen)
hooks:
	git config core.hooksPath .githooks
	@echo "Git-Hooks aktiv: pre-commit und pre-push prüfen auf Passwörter und Schlüssel."

# Alle versionierten Dateien prüfen
geheimnisse:
	python3 -I tools/geheimnis_pruefung.py --all
