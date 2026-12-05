"""Versions-Prüfung für den pre-commit-Hook: je Commit steigt jede Versionsnummer höchstens einmal."""
import importlib.util
from conftest import WURZEL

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
