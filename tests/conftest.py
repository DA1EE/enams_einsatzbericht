import atexit, datetime as dt, os, shutil, sys, tempfile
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


def pytest_collection_modifyitems(config, items):
    if not TESTDATEN.exists():
        skip = pytest.mark.skip(reason=f"Testdaten fehlen: {TESTDATEN}")
        for it in items:
            if "testdaten" in it.keywords:
                it.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _kein_kp_abruf():
    """Tests rufen nie den Kp-Index beim GFZ ab, auch nicht mit einer frisch geladenen config.default.json; sitzungsweit,
    damit die Sperre auch für Fixtures mit Gültigkeit für ein Modul gilt."""
    from enams.quellen import kp_index

    def gesperrt(*_):
        raise kp_index.KpFehler("Tests rufen den Kp-Index nicht im Internet ab")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(kp_index, "_hole", gesperrt)
        yield


@pytest.fixture(scope="session")
def cfg():
    from enams.konfig import lade
    c = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    c["weather"]["enabled"] = False                     # Tests rufen nie einen Wetterdienst im Internet ab
    c["kp_index"]["enabled"] = False                    # … nie den Kp-Index beim GFZ
    c["language_model"]["enabled"] = False               # … und nie ein Sprachmodell
    return c


@pytest.fixture(scope="session")
def db_messungen():
    from enams.quellen.sqldump import lese_tabelle
    from enams.quellen.datenbank import dekodiere_messung
    return [dekodiere_messung(z) for z in lese_tabelle(str(TESTDATEN / "aligned_2026-11-30.sql"), "aligneddata")]


@pytest.fixture(scope="session")
def kw48_dcf_fenster():
    """RMS-Daten 70–85 kHz der KW 48 (für Lücken und DCF77)."""
    from enams.quellen.csv_dateien import lese_tageszip
    return {t: lese_tageszip(TESTDATEN / f"332_{t}.zip", "RMS", [(70e3, 85e3)]) for t in KW48}
