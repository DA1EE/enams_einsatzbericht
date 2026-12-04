"""Versionierte Analyse-Helfer: Registry, Stempel an Findings, Raster-Erkennung, Kommandozeile."""
import datetime as dt, json, subprocess, sys
import numpy as np
import pytest
from conftest import WURZEL, TESTDATEN

UTC = dt.timezone.utc


def test_registry_und_versionen():
    from enams.helfer import alle, SEMVER
    h = alle()
    assert set(h) == {"luecken", "dcf77", "zeitversatz", "kalibrierung", "standort", "raster", "eingriffe"}
    assert all(SEMVER.match(x.version) for x in h.values())
    assert h["raster"].kategorien == ("RASTERSTOERER", "RUNDFUNK_RASTER")


def _kammspektrum(abstand_hz, versatz_hz, seed):
    rng = np.random.default_rng(seed)
    f = 3.5e6 + 305.173 * np.arange(984)
    v = rng.normal(0, 1.5, len(f))
    linien = versatz_hz + abstand_hz * np.arange(int(3.5e6 // abstand_hz), int(3.8e6 // abstand_hz) + 1)
    for fl in linien:
        v[np.argmin(np.abs(f - fl))] += 15
    return f, v


def test_raster_findet_unbekanntes_raster():
    """Künstlicher Störer: Linien alle 20 kHz, Versatz 7 kHz, in drei aufeinanderfolgenden Messungen."""
    from enams.helfer import raster
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    t0 = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC)
    spalten = [_kammspektrum(20e3, 7e3, s) for s in range(3)]
    sp = Spektren(332, "RMS", spalten[0][0], [t0 + dt.timedelta(minutes=10 * i) for i in range(3)],
                  np.column_stack([v for _, v in spalten]), 305.173, "test")
    k = Kontext(cfg={"raster": {}}, tage=[t0.date()], raster_min=10, spektren=[sp])
    f = raster.pruefe(k)
    assert len(f) == 1 and f[0].kategorie == "RASTERSTOERER"
    assert f[0].kennzahlen["abstand_khz"] == pytest.approx(20.0, abs=0.01)
    assert f[0].kennzahlen["von_mhz"] == pytest.approx(3.507, abs=0.0005)                     # erste Linie 3 507 kHz
    assert f[0].helfer == "raster" and f[0].helfer_version == "0.1.0"
    assert f[0].spans == [(t0, t0 + dt.timedelta(minutes=30))]


def test_raster_einzelmessung_wird_nicht_gemeldet():
    from enams.helfer import raster
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    f0, v0 = _kammspektrum(20e3, 7e3, 0)
    sp = Spektren(332, "RMS", f0, [dt.datetime(2026, 11, 23, 18, tzinfo=UTC)], v0[:, None], 305.173, "test")
    assert raster.pruefe(Kontext(cfg={"raster": {}}, tage=[], raster_min=10, spektren=[sp])) == []


@pytest.mark.testdaten
def test_raster_mittelwelle_9khz():
    """Echte Daten: europäisches Mittelwellen-Kanalraster nachts 9,000 kHz, mittags kaum Sender."""
    from enams.quellen.csv_dateien import lese_tageszip
    from enams.helfer.raster import analysiere_spektrum, spitzen, raster_suche, STANDARD
    sp = lese_tageszip(TESTDATEN / "332_2026-11-30.zip", "RMS", [(0.45e6, 1.75e6)])
    nacht = sp.werte_dbuvm[:, sp.zeiten_utc.index(dt.datetime(2026, 11, 30, 0, 0, tzinfo=UTC))]
    roh = raster_suche(*spitzen(sp.frequenzen_hz, nacht, STANDARD), STANDARD)         # ohne Vorwissen gesucht
    assert roh["abstand_khz"] == pytest.approx(9.0, abs=0.005) and abs(roh["versatz_khz"]) < 0.1 and roh["zaehne"] >= 60
    bekannte = [{"name": "Rundfunk Mittelwelle", "abstand_khz": 9.0, "versatz_khz": 0.0, "von_khz": 522, "bis_khz": 1611}]
    e = analysiere_spektrum(sp.frequenzen_hz, nacht, None, bekannte)
    assert e["bekannt"][0][0]["name"] == "Rundfunk Mittelwelle" and e["unbekannt"] is None
    mittag = sp.werte_dbuvm[:, sp.zeiten_utc.index(dt.datetime(2026, 11, 30, 12, 0, tzinfo=UTC))]
    assert analysiere_spektrum(sp.frequenzen_hz, mittag, None, bekannte)["bekannt"] == []


@pytest.mark.testdaten
def test_kommandozeile_json():
    r = subprocess.run([sys.executable, "-m", "enams.helfer", "luecken", "--tageszips", str(TESTDATEN),
                        "--von", "2026-11-23", "--bis", "2026-11-29", "--json"], cwd=WURZEL, capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    assert d["helfer"] == "luecken" and d["version"] == "1.0.0" and len(d["eingaben"]) == 7
    assert [f["kategorie"] for f in d["findings"]] == ["SYSTEMATISCHE_LUECKE", "KEINE_MESSDATEN", "KEINE_MESSDATEN"]
    assert all(f["helfer_version"] == "1.0.0" and len(x["sha256"]) == 64 for f in d["findings"] for x in d["eingaben"])
