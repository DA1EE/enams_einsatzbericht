"""Versions-Prüfung für den pre-commit-Hook: je Commit steigt jede Versionsnummer höchstens einmal."""
import importlib.util, json, re, subprocess, sys
import pytest
from conftest import WURZEL, importe

spec = importlib.util.spec_from_file_location("vp", WURZEL / "tools" / "versions_pruefung.py")
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)

VORLAGE = ("enams/bericht/vorlage/",)


def test_erlaubte_schritte():
    assert vp.erlaubte_schritte("0.3.0") == ["1.0.0", "0.4.0", "0.3.1"]
    for neu in ("0.3.0", "0.3.1", "0.4.0", "1.0.0"):
        assert vp.pruefe_schritt("Vorlage", "0.3.0", neu) is None
    for neu in ("0.5.0", "0.3.2", "2.0.0", "0.2.0", "0.4.1"):          # zwei Stufen, gesunken oder gemischt
        assert "höchstens um eine Stufe" in vp.pruefe_schritt("Vorlage", "0.3.0", neu)
    assert "keine Versionsnummer" in vp.pruefe_schritt("Vorlage", "0.3.0", "0.4")


def test_einmalige_ruecksetzung():
    assert vp.pruefe_schritt("Helfer luecken", "1.0.1", "0.1.1") is None              # eingetragen
    assert "höchstens um eine Stufe" in vp.pruefe_schritt("Helfer luecken", "1.0.0", "0.1.1")
    assert "höchstens um eine Stufe" in vp.pruefe_schritt("Helfer luecken", "1.0.1", "0.1.0")
    assert "höchstens um eine Stufe" in vp.pruefe_schritt("Helfer raster", "1.0.1", "0.1.1")


def test_neue_und_entfernte_komponenten():
    assert vp.pruefe_schritt("Helfer neu", None, "0.1.0") is None
    assert "beginnt mit 0.1.0" in vp.pruefe_schritt("Helfer neu", None, "1.0.0")
    assert vp.pruefe_schritt("Helfer alt", "1.0.0", None) is None


def test_geaenderte_dateien_verlangen_neue_version():
    alt = {"Berichtsvorlage": ("0.3.0", VORLAGE), "Helfer raster": ("0.3.0", ("enams/helfer/raster.py",)),
           "Programm": ("0.1.0", ())}
    geaendert = ["enams/bericht/vorlage/bericht.css", "enams/helfer/raster.py", "enams/__init__.py", "README.md"]
    funde = vp.pruefe(alt, alt, geaendert)
    assert len(funde) == 2 and any("Berichtsvorlage" in f for f in funde) and any("Helfer raster" in f for f in funde)
    assert vp.pruefe(alt, alt, geaendert, ohne_erhoehung=True) == []                 # bewusst ohne neue Version
    neu = {**alt, "Berichtsvorlage": ("0.4.0", VORLAGE), "Helfer raster": ("0.3.1", ("enams/helfer/raster.py",))}
    assert vp.pruefe(alt, neu, geaendert) == []
    assert vp.pruefe(alt, alt, ["enams/bericht/erzeugen.py"]) == []                  # nicht Teil der Vorlage


# ---------- shared base ("Grundlagen"), settings and frequency list ----------

# Modules the analysis imports whose changes need no new version of the shared base
OHNE_GRUNDLAGENVERSION = {
    "bericht_id": "numbers and checksums of the report, no result",
    "geraetedaten": "calibration and software of the device, only shown in the report",
    "konfig": "merges the parameters; the values used are in appendix A and in the log",
    "quellen.webdienst": "only fetches; the answers are kept with the report",
    "stoerbilder": "has its own version",
    "wissen": "reads the catalogue, whose entries have versions of their own",
    "zwischenspeicher": "stores results, does not change them",
}


def _modul(name: str):
    basis = WURZEL / "enams" / name.replace(".", "/")
    return next((p for p in (basis.with_suffix(".py"), basis / "__init__.py") if p.is_file()), None)


def test_jedes_modul_der_auswertung_ist_zugeordnet():
    """Everything the analysis imports, directly or indirectly, belongs to a component or is excluded with a reason."""
    offen = {"erkenner", "stoerbilder", "abruf", "bericht.kontext", "bericht.kennzahlen",
             *(f"helfer.{p.stem}" for p in (WURZEL / "enams/helfer").glob("[!_]*.py"))}
    gesehen = set()
    while offen:
        name = offen.pop()
        gesehen.add(name)
        offen |= {x for x in importe(_modul(name)) if _modul(x)} - gesehen
    dateien = {name: _modul(name).relative_to(WURZEL).as_posix() for name in gesehen}
    mit_inhalt = {n: d for n, d in dateien.items() if len((WURZEL / d).read_text(encoding="utf-8").splitlines()) > 1}
    # The package bericht only describes the report and holds the version of the template
    gemeinsam = {n for n, d in mit_inhalt.items() if not (n.startswith("helfer.") and vp.HELFER.search((WURZEL / d).read_text()))} - {"bericht"}
    assert {n for n in gemeinsam if dateien[n] not in vp.GRUNDLAGEN_DATEIEN} == set(OHNE_GRUNDLAGENVERSION)
    assert set(vp.GRUNDLAGEN_DATEIEN) <= set(dateien.values())                       # no leftovers either


def test_jeder_wert_nur_in_der_konfiguration_ist_zugeordnet():
    """A setting without a default in the code belongs to the shared base or has no effect on results."""
    from test_konfig import _abschnitte
    cfg = json.loads((WURZEL / vp.KONFIG).read_text(encoding="utf-8"))
    nur_in_der_datei = {a for a in cfg if a not in _abschnitte()} - {"report"} | {f"report.{x}" for x in cfg["report"]} | {"raster.sources"}
    assert nur_in_der_datei - set(vp.GRUNDLAGEN_WERTE) == {
        "database", "language_model", "knowledge", "intervention_log", "analysis",
        *(f"report.{x}" for x in ("logo", "raw_data_zip_manual", "raw_data_zip_automatic", "spectra_bandwidth", "spectra_times_utc",
                                  "complete_day_min_coverage", "diagram_workers"))}
    assert set(vp.GRUNDLAGEN_WERTE) <= nur_in_der_datei


def test_werte_der_konfiguration_einzeln_verglichen():
    alt = {"dcf77": {"tolerance_db": 6.0}, "raster": {"min_teeth": 8, "sources": [1]}, "language_model": {"default": "a"}}
    neu = {"dcf77": {"tolerance_db": 5.0}, "raster": {"min_teeth": 9, "sources": [1, 2]}, "language_model": {"default": "b"}}
    assert vp.geaenderte_werte(json.dumps(alt), json.dumps(neu)) == ["config.default.json: dcf77", "config.default.json: raster.sources"]
    assert vp.geaenderte_werte(json.dumps(alt), json.dumps({**alt, "language_model": {}})) == []
    assert vp.geaenderte_werte(None, json.dumps(alt)) == ["config.default.json: dcf77", "config.default.json: raster.sources"]


def test_changelog_nennt_jede_aktuelle_version():
    """Whoever raises a version adds an entry: the newest entry below the heading of a component is its current version."""
    aktuell = {f"## {name}": muster.search((WURZEL / pfad).read_text(encoding="utf-8")).group(1)
               for name, pfad, muster, _ in (vp.PROGRAMM, vp.VORLAGE, vp.STOERBILDER, vp.GRUNDLAGEN, vp.FREQUENZLISTE)}
    for datei in (WURZEL / vp.HELFER_ORDNER).glob("*.py"):
        aktuell |= {f"### {name}": version for name, version in vp.HELFER.findall(datei.read_text(encoding="utf-8"))}
    neueste, titel = {}, None
    for zeile in (WURZEL / "CHANGELOG.md").read_text(encoding="utf-8").splitlines():
        if zeile.startswith("#"):
            titel = None if zeile.endswith(" (gestrichen)") else zeile          # history of a removed helper
        elif m := re.match(r"\*\*([\d.]+)\*\* \(\d{4}-\d\d-\d\d\): \S", zeile):
            neueste.setdefault(titel, m.group(1))
    neueste.pop(None, None)
    assert neueste == aktuell


def test_frequenzliste_zaehlt_ganzzahlig():
    assert vp.pruefe_schritt("Frequenzliste", "3", "4") is None and vp.pruefe_schritt("Frequenzliste", None, "1") is None
    for neu in ("5", "2", "0.1.0"):
        assert "erlaubt: 4" in vp.pruefe_schritt("Frequenzliste", "3", neu)


@pytest.fixture
def repo(tmp_path):
    """Small repository with one commit; returns (write files and check the index) as a function."""
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "core.hooksPath=/dev/null", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    def schreibe(dateien):
        for name, text in dateien.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        git("add", "-A")

    def pruefe(dateien):
        schreibe(dateien)
        r = subprocess.run([sys.executable, "-I", str(WURZEL / "tools/versions_pruefung.py"), "--staged"], cwd=tmp_path,
                           capture_output=True, text=True)
        return r.returncode, r.stderr
    git("init", "-q")
    schreibe({"enams/__init__.py": '__version__ = "0.54.0"\nGRUNDLAGEN_VERSION = "0.1.0"\n', "enams/zeitreihen.py": "x = 1\n",
              "wissen/frequenzliste.yaml": "version: 3\nentries: []\n", vp.KONFIG: '{"dcf77": {"a": 1}, "report": {"logo": ""}}'})
    git("commit", "-q", "-m", "x")
    return pruefe


@pytest.mark.parametrize("datei, inhalt, komponente, neue_version", [
    ("enams/zeitreihen.py", "x = 2\n", "Grundlagen: enams/zeitreihen.py geändert, Version bleibt 0.1.0",
     {"enams/__init__.py": '__version__ = "0.54.0"\nGRUNDLAGEN_VERSION = "0.1.1"\n'}),
    (vp.KONFIG, '{"dcf77": {"a": 2}, "report": {"logo": ""}}', "Grundlagen: config.default.json: dcf77 geändert, Version bleibt 0.1.0",
     {"enams/__init__.py": '__version__ = "0.54.0"\nGRUNDLAGEN_VERSION = "0.2.0"\n'}),
    ("wissen/frequenzliste.yaml", "version: 3\nentries: [1]\n", "Frequenzliste: wissen/frequenzliste.yaml geändert, Version bleibt 3",
     {"wissen/frequenzliste.yaml": "version: 4\nentries: [1]\n"})])
def test_index_mit_geaenderten_grundlagen(repo, datei, inhalt, komponente, neue_version):
    rc, meldung = repo({datei: inhalt})
    assert rc == 1 and komponente in meldung
    assert repo(neue_version) == (0, "")


def test_index_mit_anderen_einstellungen(repo):
    assert repo({vp.KONFIG: '{"dcf77": {"a": 1}, "report": {"logo": "x.svg"}}'}) == (0, "")
    rc, meldung = repo({vp.KONFIG: "{"})
    assert rc == 2 and "kein gültiges JSON" in meldung
