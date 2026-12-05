import datetime as dt, os, sys
from pathlib import Path
import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
TESTDATEN = Path(os.environ.get("ENAMS_TESTDATEN", WURZEL / "testdaten"))
KW48 = [dt.date(2026, 11, 23) + dt.timedelta(days=i) for i in range(7)]


def pytest_collection_modifyitems(config, items):
    if not TESTDATEN.exists():
        skip = pytest.mark.skip(reason=f"Testdaten fehlen: {TESTDATEN}")
        for it in items:
            if "testdaten" in it.keywords:
                it.add_marker(skip)


@pytest.fixture(scope="session")
def cfg():
    from enams.konfig import lade
    c = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    c["wetter"]["aktiv"] = False                     # Tests rufen nie einen Wetterdienst im Internet ab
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
