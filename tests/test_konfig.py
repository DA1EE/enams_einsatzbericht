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
    assert cfg["dcf77"]["expected_dbuvm"] == 58.0 and cfg["dcf77"]["tolerance_db"] == 6.0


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


def test_umgebungsvariable_aus_datei(tmp_path, monkeypatch):
    """Docker-Secret: <VARIABLE>_FILE nennt die Datei; der Schlüssel steht nicht in der Umgebung."""
    from enams.konfig import lade
    datei = tmp_path / "anthropic_api_key"
    datei.write_text("sk-aus-datei\n", encoding="utf-8")  # geheimnis-pruefung: ignorieren
    monkeypatch.setenv("ENAMS_LLM_API_KEY_FILE", str(datei))
    monkeypatch.setenv("ENAMS_OPENAI_API_KEY_FILE", "/dev/null")             # Platzhalter: nicht eingerichtet
    monkeypatch.delenv("ENAMS_LLM_API_KEY", raising=False)
    monkeypatch.delenv("ENAMS_OPENAI_API_KEY", raising=False)
    lokal = tmp_path / "l.json"
    lokal.write_text(json.dumps({"language_model": {"access": {"openai": {"api_key": "aus-lokal"}}}}), encoding="utf-8")  # geheimnis-pruefung: ignorieren
    cfg = lade(WURZEL / "config.default.json", lokal)
    assert cfg["language_model"]["access"]["anthropic"]["api_key"] == "sk-aus-datei"
    assert cfg["language_model"]["access"]["openai"]["api_key"] == "aus-lokal"      # leere Datei überschreibt nicht
    monkeypatch.setenv("ENAMS_LLM_API_KEY", "direkt")                                # Variable selbst hat Vorrang
    assert lade(WURZEL / "config.default.json", lokal)["language_model"]["access"]["anthropic"]["api_key"] == "direkt"
    monkeypatch.delenv("ENAMS_LLM_API_KEY")
    monkeypatch.setenv("ENAMS_LLM_API_KEY_FILE", str(tmp_path / "fehlt"))
    with pytest.raises(ValueError, match="ENAMS_LLM_API_KEY_FILE"):
        lade(WURZEL / "config.default.json", lokal)


def _abschnitte() -> dict[str, dict]:
    """Section of the configuration -> defaults in the code."""
    from enams import protokoll, pruefansicht, stoerbilder, zwischenspeicher
    from enams.helfer import alle
    from enams.quellen import gewitter, kp_index, wetter
    return {**{n: h.standard for n, h in alle().items() if h.standard},
            "interference_patterns": stoerbilder.STANDARD, "cache": zwischenspeicher.STANDARD, "review": pruefansicht.STANDARD,
            "radio_operation": protokoll.FUNKBETRIEB_STANDARD, "weather": wetter.STANDARD, "thunderstorm": gewitter.STANDARD,
            "kp_index": kp_index.STANDARD}


def _default() -> dict:
    return json.loads((WURZEL / "config.default.json").read_text(encoding="utf-8"))


def test_default_datei_zeigt_jede_voreinstellung():
    """The defaults are in the code; the file shows all of them, so that the log of a report contains every threshold. A section
    without defaults in the code has its values only in the file."""
    cfg, standard = _default(), _abschnitte()
    datei = {a: {k: v for k, v in cfg[a].items() if k != "_note"} for a in standard}
    assert datei["raster"].pop("sources")                                    # a list of sources, not a threshold: only in the file
    assert datei == standard
    assert set(cfg) - set(standard) == {"default_location", "database", "language_model", "report", "knowledge", "intervention_log",
                                        "dcf77", "findings", "bands_khz", "ft8_khz"}


def test_default_modell_wie_im_programm():
    from enams.bericht import ki
    lm = _default()["language_model"]
    assert {**ki.STANDARD, "default": ki.STANDARD_AUSWAHL} == {k: lm[k] for k in ("enabled", "attempts", "default")}
    assert lm["models"][ki.STANDARD_AUSWAHL] == {"provider": "anthropic", **ki.ANBIETER_STANDARD["anthropic"]}
    for anbieter in ("openai", "ollama"):
        assert lm["access"][anbieter]["url"] == ki.ANBIETER_STANDARD[anbieter]["url"]


def test_katalog_nennt_nur_vorhandene_parameter():
    from enams.wissen import lade_katalog
    cfg = _default()
    for kategorie in lade_katalog(WURZEL / "wissen/kategorien").values():
        for name in kategorie.erkennung.get("parameter") or []:
            d = cfg
            for teil in name.split("."):
                assert teil in d, f"{kategorie.schluessel}: {name}"
                d = d[teil]


def test_abschnitt_mischt_standard_konfiguration_und_aufruf():
    from enams.konfig import abschnitt
    standard = {"a": 1, "b": 2, "c": 3}
    assert abschnitt({"x": {"b": 20, "c": 30, "unbekannt": 1}}, "x", standard, c=300) == {"a": 1, "b": 20, "c": 300}
    assert abschnitt(None, "x", standard) == abschnitt({"x": None}, "x", standard) == standard == {"a": 1, "b": 2, "c": 3}


def test_frequenzen_in_der_lokalen_datei_ohne_wirkung(tmp_path, capsys):
    """They moved to the frequency list; a local value must not vanish without a word, neither under its old German name."""
    from enams.konfig import lade
    (lokal := tmp_path / "l.json").write_text(json.dumps({"rundfunk_khz": [[1, 2]], "raster": {"known": [], "min_teeth": 9},
                                                          "linien": {"known_khz": [77.5]}}), encoding="utf-8")
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert "broadcast_khz" not in cfg and "known" not in cfg["raster"] and "known_khz" not in cfg["linien"]
    assert cfg["raster"]["min_teeth"] == 9
    assert "raster.known, linien.known_khz, broadcast_khz in der lokalen Konfiguration ohne Wirkung" in capsys.readouterr().out


def test_modell_mit_eigener_url(tmp_path):
    """Modelle im Netz: url je Modell hat Vorrang vor language_model.access.ollama.url."""
    from enams.bericht import ki
    cfg = {"language_model": {"access": {"ollama": {"url": "http://127.0.0.1:11435"}},
                              "models": {"lokal": {"provider": "ollama", "model": "qwen4:latest"},
                                         "nas": {"provider": "ollama", "model": "qwen3:8b", "url": "http://192.168.10.5:11434"}}}}
    assert ki.parameter(cfg, "lokal")["url"] == "http://127.0.0.1:11435"
    assert ki.parameter(cfg, "nas")["url"] == "http://192.168.10.5:11434"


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
        "raster": {"sources": [{"name": "Netzteil", "abstand_khz": 9.0, "versatz_khz": 0.5}]},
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
    assert cfg["raster"]["sources"] == [{"name": "Netzteil", "spacing_khz": 9.0, "offset_khz": 0.5}]
    assert cfg["bands_khz"]["80 m"] == [3500.0, 3800.0] and "baender_khz" not in cfg
    assert "alte Schlüsselnamen" in capsys.readouterr().out
