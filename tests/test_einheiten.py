"""Tests ohne Messdaten: Formeln, IDs, Dateinamen, Marker."""
import datetime as dt
import numpy as np
import pytest

UTC = dt.timezone.utc


def test_rural_referenz():
    from enams.referenz import e_rural_dbuvm, pegel_bandbreite
    assert float(e_rural_dbuvm(21.2e6, 305.173)) == pytest.approx(-13.7, abs=0.05)
    f = 77_000 + 305.173 * np.arange(40)
    v = np.full((40, 1), 10.0)
    assert pegel_bandbreite(f, v, 77_500, 5)[0] == pytest.approx(10 + 10 * np.log10(5))


def test_dbm_umrechnung():
    from enams.quellen.datenbank import DBM_ZU_DBUV
    assert DBM_ZU_DBUV == pytest.approx(106.99, abs=0.001)


@pytest.mark.parametrize("tag,auf,unter", [(dt.date(2026, 11, 23), "06:52", "15:26"),
                                           (dt.date(2026, 11, 29), "07:01", "15:21")])
def test_sonnenzeiten_baunatal(tag, auf, unter):
    from enams.referenz import sonnenzeiten_utc
    a, u = sonnenzeiten_utc(tag, 51.2577, 9.4183)
    assert abs((a - dt.datetime.combine(tag, dt.time.fromisoformat(auf), UTC)).total_seconds()) <= 60
    assert abs((u - dt.datetime.combine(tag, dt.time.fromisoformat(unter), UTC)).total_seconds()) <= 60


def test_standort_default():
    from enams.konfig import standort
    cfg = {"standort_default": {"name": "Baunatal", "lat": 51.2577, "lon": 9.4183, "land": "DE"}}
    s, ist_default = standort({"standort": "Bayreuth", "lat": None, "lon": None}, cfg)
    assert ist_default and s["name"] == "Baunatal"


def test_uuid7_und_dateiname():
    from enams.bericht_id import uuid7, dateiname
    a, b = uuid7(1_000), uuid7(2_000)
    assert a.version == 7 and a.variant == "specified in RFC 4122" and a < b
    n = dateiname(dt.datetime(2026, 12, 4, 0, 30, tzinfo=UTC), 332, "KW48-2026", a, 1, "Bericht", "pdf")
    assert n.startswith("2026-12-04_ENAMS-332_KW48-2026_") and n.endswith(f"{a}_v1_Bericht.pdf")


def test_marker():
    from enams.diagramm_marker import zusammenfassen, ebenen
    assert zusammenfassen([(12.8, 13.0), (13.3, 13.7)], 0.45) == [[12.8, 13.7]]
    assert [e for _, e, _ in ebenen([(7.3, "a"), (7.5, "b"), (10.0, "c")], 0.45)] == [0, 1, 0]


def test_gleitende_leistungssumme_wie_einzelfenster():
    from enams.spektrum import gleitende_leistungssumme
    from enams.referenz import pegel_bandbreite
    rng = np.random.default_rng(1)
    f = 3.5e6 + 305.173 * np.arange(200)
    v = rng.normal(10, 3, (200, 2))
    for n in (5, 9, 30):
        g = gleitende_leistungssumme(v, n)
        c = 100
        assert g[c] == pytest.approx(pegel_bandbreite(f, v, f[c], n))
