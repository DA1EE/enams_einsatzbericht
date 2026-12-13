"""Zwei Konfigurationsdateien: Default (im Repository) und lokal (gitignored, beim ersten Start angelegt)."""
import json, os, stat
import pytest
from conftest import WURZEL


def test_erster_start_legt_lokale_datei_an(tmp_path):
    from enams.konfig import lade
    lokal = tmp_path / "config.local.json"
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert lokal.exists() and stat.S_IMODE(os.stat(lokal).st_mode) == 0o600
    assert cfg["database"]["access"]["password"] == ""
    # Eintrag in der lokalen Datei bleibt erhalten und überschreibt den Default
    d = json.loads(lokal.read_text(encoding="utf-8"))
    d["database"]["access"].update(host="192.0.2.10", user="enams", password="geheim")  # geheimnis-pruefung: ignorieren
    d["dcf77"] = {"expected_dbuvm": 58.0}
    lokal.write_text(json.dumps(d), encoding="utf-8")
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert cfg["database"]["access"]["password"] == "geheim"
    assert cfg["dcf77"]["expected_dbuvm"] == 58.0 and cfg["dcf77"]["tolerance_db"] == 3.0


def test_default_datei_ohne_geheimnisse():
    from enams.konfig import geheimnisse_in
    assert geheimnisse_in(json.loads((WURZEL / "config.default.json").read_text(encoding="utf-8"))) == []


def test_geheimnis_in_default_wird_abgelehnt(tmp_path):
    from enams.konfig import lade
    d = json.loads((WURZEL / "config.default.json").read_text(encoding="utf-8"))
    d["database"]["access"]["password"] = "versehentlich"  # geheimnis-pruefung: ignorieren
    p = tmp_path / "config.default.json"; p.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(ValueError):
        lade(p, None, umgebung=False)


def test_umgebungsvariable_hat_vorrang(tmp_path, monkeypatch):
    from enams.konfig import lade
    monkeypatch.setenv("ENAMS_DB_PASSWORD", "aus-secret")
    cfg = lade(WURZEL / "config.default.json", tmp_path / "l.json")
    assert cfg["database"]["access"]["password"] == "aus-secret"


def test_gitignore_schuetzt_lokale_datei():
    zeilen = (WURZEL / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "config.local.json" in zeilen and "testdaten/" in zeilen


def test_alte_deutsche_schluessel_werden_uebernommen(tmp_path, capsys):
    from enams.konfig import lade
    lokal = tmp_path / "config.local.json"
    lokal.write_text(json.dumps({
        "merkmale": {"systematisch_min_tage": 5},
        "datenbank": {"zugang": {"benutzer": "enams", "passwort": "geheim"}},  # geheimnis-pruefung: ignorieren
        "sprachmodell": {"auswahl": "lokal", "zugang": {"ollama": {"url": "http://x:1"}},
                         "modelle": {"lokal": {"anbieter": "ollama", "modell": "qwen", "denken": False},
                                     "_ausgeschlossen": {"phi:latest": "zu klein"}}},
        "raster": {"bekannte": [{"name": "MW", "abstand_khz": 9.0, "von_khz": 522, "bis_khz": 1611}]},
        "baender_khz": {"80 m": [3500.0, 3800.0]},
    }), encoding="utf-8")
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert cfg["findings"]["systematic_min_days"] == 5 and "merkmale" not in cfg
    assert cfg["findings"]["calibration_tolerance_db"] is not None                # übrige Werte aus dem Default
    assert cfg["database"]["access"]["user"] == "enams" and cfg["database"]["access"]["password"] == "geheim"
    lm = cfg["language_model"]
    assert lm["default"] == "lokal" and lm["access"]["ollama"]["url"] == "http://x:1"
    assert lm["models"]["lokal"] == {"provider": "ollama", "model": "qwen", "think": False}
    assert lm["models"]["_excluded"] == {"phi:latest": "zu klein"}
    assert cfg["raster"]["known"] == [{"name": "MW", "spacing_khz": 9.0, "from_khz": 522, "to_khz": 1611}]
    assert cfg["bands_khz"]["80 m"] == [3500.0, 3800.0] and "baender_khz" not in cfg
    assert "alte Schlüsselnamen" in capsys.readouterr().out
