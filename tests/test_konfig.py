"""Zwei Konfigurationsdateien: Default (im Repository) und lokal (gitignored, beim ersten Start angelegt)."""
import ast, io, json, os, re, stat, tokenize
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
                                        "dcf77", "findings", "bands_khz", "ft8_khz", "analysis"}


def test_jeder_helfer_hat_einen_schalter():
    """A helper without a switch would silently be missing in every report."""
    from enams.helfer import alle
    schalter = _default()["analysis"]
    assert set(schalter["helpers"]) == set(alle()) and all(isinstance(x, bool) for x in schalter["helpers"].values())
    assert isinstance(schalter["interference_patterns"], bool)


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


# Names in comments and docstrings that no code knows: symbols in formulas, array shapes, names of other systems
FREMDE_NAMEN = {"f_ref", "n_eff", "rand_a", "rand_b", "dd_enams", "n_zeiten", "n_times", "time_zone", "anthropic_api_key"}


def _namen(text):
    """Names with an underscore; single words cannot be told from ordinary text."""
    return {w for w in re.findall(r"[^\W\d]\w*", text) if "_" in w.strip("_") and w.lower() not in FREMDE_NAMEN}


def _schluessel(d):
    return {n for k, v in d.items() for n in {k} | _schluessel(v)} if isinstance(d, dict) else set()


def _quelltext(pfad):
    """(docstring of the module, other docstrings and comments, all words of the code, words of the code that are visible
    from outside: strings, attributes, functions, classes, assignments of modules and classes; no arguments or local variables)."""
    text = pfad.read_text(encoding="utf-8")
    baum = ast.parse(text)
    mit_docstring = [n for n in ast.walk(baum) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(n)]
    docstrings = {(d := n.body[0].value).lineno: d.value for n in mit_docstring}
    teile = list(tokenize.generate_tokens(io.StringIO(text).readline))
    kommentare = [t.string for t in teile if t.type == tokenize.COMMENT]
    code = {w for t in teile if t.type != tokenize.COMMENT and t.start[0] not in docstrings for w in re.findall(r"\w+", t.string)}
    sichtbar = set()
    for n in ast.walk(baum):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.lineno not in docstrings:
            sichtbar |= set(re.findall(r"\w+", n.value))
        elif isinstance(n, ast.Attribute):
            sichtbar.add(n.attr)
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            sichtbar.add(n.name)
        if isinstance(n, (ast.Module, ast.ClassDef)):
            sichtbar |= {z.id for a in n.body if isinstance(a, (ast.Assign, ast.AnnAssign)) for z in ast.walk(a) if isinstance(z, ast.Name)}
    modul = ast.get_docstring(baum) or ""
    return modul, "\n".join([*(ast.get_docstring(n) for n in mit_docstring if n is not baum), *kommentare]), code, sichtbar


def _unbekannte_namen(dateien):
    """Names in comments and docstrings that do not exist: anywhere in the code, and in the docstring of a helper (it describes
    the procedure with its parameters) not even as an argument or a local variable, which keep their German names."""
    quelltexte = {f: _quelltext(f) for f in dateien}
    fest = _schluessel(_default()) | {f.stem for f in (*dateien, *(WURZEL / "tests").glob("*.py"))}
    code, sichtbar = (fest.union(*(q[i] for q in quelltexte.values())) for i in (2, 3))
    return sorted(f"{f.name}: {n}" for f, (modul, uebrige, _, _) in quelltexte.items()
                  for n in _namen(uebrige) - code | _namen(modul) - (sichtbar if f.parent.name == "helfer" else code))


def test_docstrings_und_kommentare_nennen_nur_vorhandene_namen(tmp_path):
    """Renamed parameters must not live on in the descriptions."""
    dateien = sorted([*(WURZEL / "enams").rglob("*.py"), *(WURZEL / "tools").glob("*.py")])
    assert _unbekannte_namen(dateien) == []
    (ordner := tmp_path / "helfer").mkdir()
    (alt := ordner / "alt.py").write_text(
        '"""Schwelle schwelle_db, mindestens min_messungen, Default threshold_db."""\n'
        'def f(min_messungen):\n    """Ab min_messungen, siehe max_dauer_h."""\n    return min_messungen   # wie in ab_khz\n')
    assert _unbekannte_namen([alt]) == ["alt.py: ab_khz", "alt.py: max_dauer_h", "alt.py: min_messungen", "alt.py: schwelle_db"]


def test_katalogtexte_nennen_nur_vorhandene_namen():
    """The descriptions go to the language model; categories are written in capitals and checked by pruefe_katalog."""
    from enams.wissen import lade_katalog
    code = _schluessel(_default()).union(*(_quelltext(f)[2] for f in (WURZEL / "enams").rglob("*.py")))
    ordner = WURZEL / "wissen/kategorien"
    bekannt = code | set(lade_katalog(ordner))
    unbekannt = {f"{f.name}: {n}" for f in ordner.glob("*.yaml") for n in _namen(f.read_text(encoding="utf-8")) - bekannt}
    assert unbekannt == set()


def test_abschnitt_mischt_standard_konfiguration_und_aufruf():
    from enams.konfig import abschnitt
    standard = {"a": 1, "b": 2, "c": 3}
    assert abschnitt({"x": {"b": 20, "c": 30, "unbekannt": 1}}, "x", standard, c=300) == {"a": 1, "b": 20, "c": 300}
    assert abschnitt(None, "x", standard) == abschnitt({"x": None}, "x", standard) == standard == {"a": 1, "b": 2, "c": 3}


def test_unbekannte_schluessel_werden_gemeldet(tmp_path, capsys):
    """Outdated or misspelt names have no effect, but not without a word; values are never printed."""
    from enams.konfig import lade
    (lokal := tmp_path / "l.json").write_text(json.dumps({
        "_note": "x", "datenbank": {"zugang": {"passwort": "geheim"}},                     # geheimnis-pruefung: ignorieren
        "broadcast_khz": [[1, 2]], "raster": {"known": [], "min_teeth": 9, "_note": "y"},
        "language_model": {"default": "lokal", "modell": "x", "access": {"ollama": {"url": "http://x:1", "eigenes": 1}},
                           "models": {"lokal": {"provider": "ollama", "num_ctx": 8192}}}}), encoding="utf-8")
    cfg = lade(WURZEL / "config.default.json", lokal, umgebung=False)
    aus = capsys.readouterr()
    assert "in l.json, ohne Wirkung: datenbank, broadcast_khz, raster.known, language_model.modell. " in aus.err
    assert aus.out == "" and "geheim" not in aus.err                        # stdout carries the JSON of the helpers
    assert cfg["raster"]["min_teeth"] == 9 and cfg["language_model"]["models"]["lokal"]["num_ctx"] == 8192


def test_lokale_datei_ohne_unbekannte_schluessel_bleibt_still(tmp_path, capsys):
    from enams.konfig import LOKAL_VORLAGE, lade
    (lokal := tmp_path / "l.json").write_text(json.dumps(LOKAL_VORLAGE), encoding="utf-8")
    lade(WURZEL / "config.default.json", lokal, umgebung=False)
    assert capsys.readouterr() == ("", "")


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
