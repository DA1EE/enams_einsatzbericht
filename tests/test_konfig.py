"""Zwei Konfigurationsdateien: Default (im Repository) und lokal (gitignored, beim ersten Start angelegt)."""
import json, os, stat
import pytest
from conftest import WURZEL


def test_erster_start_legt_lokale_datei_an(tmp_path):
    from enams.konfig import lade
    lokal = tmp_path / "config.local.json"
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert lokal.exists() and stat.S_IMODE(os.stat(lokal).st_mode) == 0o600
    assert cfg["datenbank"]["zugang"]["passwort"] == ""
    # Eintrag in der lokalen Datei bleibt erhalten und überschreibt den Default
    d = json.loads(lokal.read_text(encoding="utf-8"))
    d["datenbank"]["zugang"].update(host="192.0.2.10", benutzer="enams", passwort="geheim")  # geheimnis-pruefung: ignorieren
    d["dcf77"] = {"erwartung_dbuvm": 58.0}
    lokal.write_text(json.dumps(d), encoding="utf-8")
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert cfg["datenbank"]["zugang"]["passwort"] == "geheim"
    assert cfg["dcf77"]["erwartung_dbuvm"] == 58.0 and cfg["dcf77"]["toleranz_db"] == 3.0


def test_default_datei_ohne_geheimnisse():
    from enams.konfig import geheimnisse_in
    assert geheimnisse_in(json.loads((WURZEL / "config.default.json").read_text(encoding="utf-8"))) == []


def test_geheimnis_in_default_wird_abgelehnt(tmp_path):
    from enams.konfig import lade
    d = json.loads((WURZEL / "config.default.json").read_text(encoding="utf-8"))
    d["datenbank"]["zugang"]["passwort"] = "versehentlich"  # geheimnis-pruefung: ignorieren
    p = tmp_path / "config.default.json"; p.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(ValueError):
        lade(p, None, umgebung=False)


def test_umgebungsvariable_hat_vorrang(tmp_path, monkeypatch):
    from enams.konfig import lade
    monkeypatch.setenv("ENAMS_DB_PASSWORD", "aus-secret")
    cfg = lade(WURZEL / "config.default.json", tmp_path / "l.json")
    assert cfg["datenbank"]["zugang"]["passwort"] == "aus-secret"


def test_gitignore_schuetzt_lokale_datei():
    zeilen = (WURZEL / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "config.local.json" in zeilen and "testdaten/" in zeilen


def test_alter_abschnitt_findings_wird_uebernommen(tmp_path, capsys):
    from enams.konfig import lade
    lokal = tmp_path / "config.local.json"
    lokal.write_text(json.dumps({"findings": {"systematisch_min_tage": 5}}), encoding="utf-8")
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert "findings" not in cfg and cfg["merkmale"]["systematisch_min_tage"] == 5
    assert cfg["merkmale"]["kalibrier_toleranz_db"] is not None                   # übrige Werte aus dem Default
    assert "heißt jetzt „merkmale“" in capsys.readouterr().out
