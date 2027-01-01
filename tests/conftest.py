import ast, atexit, datetime as dt, os, shutil, sys, tempfile
from pathlib import Path
import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
# Testdaten: ENAMS_TESTDATEN (z. B. aus .env über make test), sonst der lokale, nicht versionierte Ordner tests/testdaten
TESTDATEN_ORDNER = Path(os.environ.get("ENAMS_TESTDATEN", WURZEL / "tests" / "testdaten"))


def _ohne_ergaenzungen(ordner: Path) -> Path:
    """Die Regressionswerte (z. B. KW 48: 893 von 1008 Messungen) gelten für die Tagesdateien des Geräts. Liegen im
    Ordner Ergänzungen aus der Gerätedatenbank (*_ergaenzung.zip, Abgleich), lesen die Tests eine Spiegelung ohne sie
    (symbolische Links, nichts wird kopiert; der Ordner selbst bleibt unverändert)."""
    if not ordner.is_dir() or not any(ordner.glob("*_ergaenzung.zip")):
        return ordner
    spiegel = Path(tempfile.mkdtemp(prefix="enams-testdaten-"))
    atexit.register(shutil.rmtree, spiegel, ignore_errors=True)
    for p in ordner.iterdir():
        if not p.name.endswith("_ergaenzung.zip"):
            (spiegel / p.name).symlink_to(p.resolve())
    return spiegel


TESTDATEN = _ohne_ergaenzungen(TESTDATEN_ORDNER)
KW48 = [dt.date(2026, 11, 23) + dt.timedelta(days=i) for i in range(7)]


def importe(pfad: Path) -> set[str]:
    """Modules of the package that the file imports, also within functions, e.g. "helfer.raster" or "zeitreihen"."""
    paket = ("enams", *pfad.relative_to(WURZEL / "enams").parts[:-1])
    out = set()
    for n in ast.walk(ast.parse(pfad.read_text())):
        if isinstance(n, ast.Import):
            namen = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            basis = ".".join((*(paket[:len(paket) - n.level + 1] if n.level else ()), *filter(None, [n.module])))
            namen = [basis, *(f"{basis}.{a.name}" for a in n.names)]
        else:
            continue
        out |= {x.removeprefix("enams.") for x in namen if x.startswith("enams.")}
    return out


def pytest_addoption(parser):
    parser.addoption("--update-reference", action="store_true",
                     help="Ergebnisvergleich: tests/referenz/*.json mit den aktuellen Ergebnissen neu schreiben (make referenz)")


def pytest_collection_modifyitems(config, items):
    if not TESTDATEN.exists():
        skip = pytest.mark.skip(reason=f"Testdaten fehlen: {TESTDATEN}")
        for it in items:
            if "testdaten" in it.keywords:
                it.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _kein_abruf():
    """Tests rufen nie einen Webdienst ab (Wetter, Kp-Index, Gewitter), auch nicht mit einer frisch geladenen
    config.default.json; sitzungsweit, damit die Sperre auch für Fixtures mit Gültigkeit für ein Modul gilt."""
    from enams.quellen import webdienst

    def gesperrt(url, timeout, programm, dienst, fehler):
        raise fehler(f"Tests rufen {dienst} nicht im Internet ab")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(webdienst, "hole", gesperrt)
        yield


def alles_einschalten(cfg: dict) -> dict:
    """Tests check all helpers and the interference patterns, also those that are switched off in the default configuration."""
    cfg["analysis"] = {"helpers": dict.fromkeys(cfg["analysis"]["helpers"], True), "interference_patterns": True}
    return cfg


@pytest.fixture(scope="session")
def cfg():
    from enams.konfig import lade
    c = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    c["weather"]["enabled"] = False                     # Tests rufen nie einen Wetterdienst im Internet ab
    c["kp_index"]["enabled"] = False                    # … nie den Kp-Index beim GFZ
    c["thunderstorm"]["enabled"] = False                # … nie die Meldungen der Flughäfen
    c["language_model"]["enabled"] = False               # … und nie ein Sprachmodell
    alles_einschalten(c)
    c["cache"]["directory"] = "daten/cache/tests"        # eigener Ordner: sonst verdrängen sich die Einträge von Tests und Programm
    return c


def ohne_kanalraster(cfg, ordner):
    """Copy of the configuration whose frequency list has no channel spacing: the helper raster then does not look for the known
    channel grids, which costs time; broadcast bands and transmitters stay."""
    import copy
    import yaml
    cfg = copy.deepcopy(cfg)
    liste = yaml.safe_load((WURZEL / cfg["knowledge"]["frequency_list"]).read_text(encoding="utf-8"))
    for e in liste["broadcast_bands"] + liste["entries"]:
        e.pop("spacing_khz", None)
    datei = Path(ordner) / "frequenzliste_ohne_raster.yaml"
    datei.write_text(yaml.safe_dump(liste, allow_unicode=True), encoding="utf-8")
    cfg["knowledge"]["frequency_list"] = str(datei)
    return cfg


# 1 × 1 Pixel, statt der Diagramme
PLATZHALTER_BILD = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJ"
                    "RU5ErkJggg==")


@pytest.fixture
def ohne_diagramme(monkeypatch):
    """Bericht mit Platzhaltern statt Diagrammen (spart je Bericht 1–2 s): für Tests, die keine Bilder prüfen. Welche
    Diagramme der Bericht braucht und wo sie stehen, bestimmt weiter das Programm; nur das Zeichnen entfällt."""
    from enams.bericht import parallel
    monkeypatch.setattr(parallel, "ausfuehren", lambda aufgaben, prozesse: [PLATZHALTER_BILD] * len(aufgaben))


# Frequenzbereiche, die Tests aus den RMS-Tagesdateien brauchen; tageszip liest sie je Tag in einem Durchgang
RMS_BEREICHE = [(66e3, 200e3), (0.45e6, 1.75e6), (1.81e6, 2.0e6), (3.5e6, 3.8e6), (7.0e6, 7.2e6), (10.1e6, 10.15e6)]


@pytest.fixture(scope="session")
def tageszip():
    """tageszip(tag, art, bereiche): wie lese_tageszip für die Testdaten von Station 332, liest jede Tagesdatei aber nur
    einmal je Testlauf. Die Werte sind schreibgeschützt, damit ein Test die Daten eines anderen nicht verändern kann."""
    from dataclasses import replace
    import numpy as np
    from enams.quellen.csv_dateien import lese_tageszip
    gelesen = {}

    def lies(tag, art, bereiche):
        schluessel = (str(tag), art, None if bereiche is None else tuple(bereiche))
        if schluessel not in gelesen:
            sp = lese_tageszip(TESTDATEN / f"332_{tag}.zip", art, bereiche)
            for feld in (sp.frequenzen_hz, sp.werte_dbuvm):
                feld.flags.writeable = False
            gelesen[schluessel] = sp
        return gelesen[schluessel]

    def hole(tag, art="RMS", bereiche=None):
        if bereiche is None:
            return lies(tag, art, None)
        if art != "RMS" or not all(any(lo >= a and hi <= b for a, b in RMS_BEREICHE) for lo, hi in bereiche):
            return lies(tag, art, bereiche)                  # Bereich fehlt in RMS_BEREICHE: einzeln lesen
        sp = lies(tag, art, RMS_BEREICHE)
        f = sp.frequenzen_hz
        wahl = np.zeros(f.size, bool)
        for lo, hi in bereiche:
            wahl |= (f >= lo) & (f <= hi)
        teil = replace(sp, frequenzen_hz=f[wahl], zeiten_utc=list(sp.zeiten_utc), werte_dbuvm=sp.werte_dbuvm[wahl],
                       bin_breite_hz=float(np.median(np.diff(f[wahl]))))
        for feld in (teil.frequenzen_hz, teil.werte_dbuvm):
            feld.flags.writeable = False
        return teil
    return hole


@pytest.fixture(scope="session")
def dump_zeilen():
    """Zeilen des Datenbankauszugs aligned_2026-11-30.sql, einmal je Testlauf gelesen."""
    from sqldump import lese_tabelle
    return lese_tabelle(str(TESTDATEN / "aligned_2026-11-30.sql"), "aligneddata")


@pytest.fixture(scope="session")
def db_messungen(dump_zeilen):
    from enams.quellen.datenbank import dekodiere_messung
    return [dekodiere_messung(z) for z in dump_zeilen]


@pytest.fixture(scope="session")
def kw48_dcf_fenster(tageszip):
    """RMS-Daten 70–85 kHz der KW 48 (für Lücken und DCF77)."""
    return {t: tageszip(t, "RMS", [(70e3, 85e3)]) for t in KW48}
