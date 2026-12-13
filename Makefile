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

.PHONY: docs bilder test clean hooks geheimnisse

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

clean:
	rm -rf $(BUILD)

# Git-Hooks aktivieren (einmal nach dem Klonen)
hooks:
	git config core.hooksPath .githooks
	@echo "Git-Hooks aktiv: pre-commit und pre-push prüfen auf Passwörter und Schlüssel."

# Alle versionierten Dateien prüfen
geheimnisse:
	python3 -I tools/geheimnis_pruefung.py --alle
