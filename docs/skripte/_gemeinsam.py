"""Gemeinsamer Teil der Abbildungsskripte in docs/skripte: Testwoche KW 48 der Station 332 mit dem Paket enams laden
und auswerten, genau wie der Bericht (enams.bericht.erzeugen.analysiere).

Aufruf (make bilder):  python3 -I docs/skripte/<skript>.py <Zielordner>
- Tages-ZIPs aus ENAMS_TESTDATEN (Makefile liest .env), sonst aus testdaten/ im Projektordner.
- Gerätebuch (Export der App, enams-logbook_*.json oder enams-full_*.json) im selben Ordner, falls vorhanden
  (Standort und Einsatz), sonst Ersatzstandort.
- Nur config.default.json, keine lokale Konfiguration und keine Umgebungsvariablen: Die Bilder sehen auf jedem Rechner
  gleich aus.
- Ohne Wetterdaten und ohne Eingriffsprotokoll: kein Internet nötig, keine privaten Daten in den Bildern.
"""
from __future__ import annotations
import datetime as dt, os, sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
if str(WURZEL) not in sys.path:                    # mit -I stehen weder Projekt- noch Skriptordner im Suchpfad
    sys.path.insert(0, str(WURZEL))

import matplotlib                                  # noqa: E402
matplotlib.use("Agg")
from enams.bericht import daten as daten_mod                       # noqa: E402
from enams.bericht import kontext as kontext_mod                   # noqa: E402
from enams.bericht.erzeugen import Analyse, analysiere             # noqa: E402
from enams.konfig import lade                                      # noqa: E402

KW48 = daten_mod.tage_im_zeitraum(dt.date(2026, 11, 23), dt.date(2026, 11, 29))


def ziel() -> Path:
    """Zielordner aus dem ersten Argument (make bilder: docs/bilder)."""
    if len(sys.argv) != 2:
        raise SystemExit(f"Aufruf: python3 -I {sys.argv[0]} <Zielordner>")
    pfad = Path(sys.argv[1])
    pfad.mkdir(parents=True, exist_ok=True)
    return pfad


def testdaten() -> Path:
    ordner = Path(os.environ.get("ENAMS_TESTDATEN") or WURZEL / "testdaten")
    if not ordner.is_dir():
        raise SystemExit(f"Testdaten nicht gefunden ({ordner}); ENAMS_TESTDATEN setzen, z. B. in .env")
    return ordner


def kw48(baender: list[str], eingriffe: list | None = None):
    """(Konfiguration, Berichtsdaten, Standort, Analyse) der KW 48 für die Bänder; eingriffe: Eingriffe vor Ort
    (protokoll.Eingriff mit Buchstabe), z. B. ein Beispiel für die Dokumentation."""
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    del cfg["analysis"]                                  # the document describes all helpers, also those switched off in reports
    ordner = testdaten()
    from enams.quellen.geraetebuch import finde_geraetebuch
    d = daten_mod.lade(ordner, KW48, cfg, baender, geraetebuch_pfad=finde_geraetebuch(ordner))
    d.eingriffe = list(eingriffe or [])
    k = kontext_mod.aus_daten(d, cfg)
    an: Analyse = analysiere(k)
    return cfg, d, k.standort, an


def speichern(inhalt: bytes, pfad: Path) -> None:
    pfad.write_bytes(inhalt)
    print(f"{pfad} ({len(inhalt) / 1e3:.0f} kB)")
