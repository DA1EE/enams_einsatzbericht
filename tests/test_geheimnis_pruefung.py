"""Muster der Geheimnis-Prüfung (Git-Hooks)."""
import importlib.util
import pytest
from conftest import WURZEL

spec = importlib.util.spec_from_file_location("gp", WURZEL / "tools" / "geheimnis_pruefung.py")
gp = importlib.util.module_from_spec(spec); spec.loader.exec_module(gp)


@pytest.mark.parametrize("zeile", [
    '{"passwort": "Geheim123"}',  # geheimnis-pruefung: ignorieren
    "api_key = 'abcd1234efgh'",  # geheimnis-pruefung: ignorieren  gitleaks:allow
    "-----BEGIN RSA PRIVATE KEY-----",  # geheimnis-pruefung: ignorieren
    "mysql -h host -u enams -pGeheim",  # geheimnis-pruefung: ignorieren
    "url = 'mysql://enams:Geheim@host/db'",  # geheimnis-pruefung: ignorieren
    "token: ghp_" + "a" * 36,  # geheimnis-pruefung: ignorieren
])
def test_findet(zeile):
    assert gp.pruefe_zeile(zeile)


@pytest.mark.parametrize("zeile", [
    '{"passwort": ""}',
    'password=z.get("passwort", "")',
    "mysql -h 192.168.30.173 -u enams -p -e \"SHOW DATABASES;\"",
    'passwort="geheim"  # geheimnis-pruefung: ignorieren',
    '"passwort": "${ENAMS_DB_PASSWORD}"',
])
def test_laesst_durch(zeile):
    assert gp.pruefe_zeile(zeile) == []


@pytest.mark.parametrize("pfad,verboten", [
    ("config.local.json", True), ("secrets/db.txt", True), ("deploy/server.key", True),
    ("testdaten/332_2026-11-30.zip", True), ("dump.sql", True), ("config.default.json", False), ("docs/bilder/a.png", False),
])
def test_dateien(pfad, verboten):
    assert bool(gp.pruefe_datei(pfad)) == verboten
