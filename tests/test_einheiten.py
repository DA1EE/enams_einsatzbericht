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
    cfg = {"default_location": {"name": "Baunatal", "lat": 51.2577, "lon": 9.4183, "country": "DE"}}
    s, ist_default = standort({"standort": "Bayreuth", "lat": None, "lon": None}, cfg)
    assert ist_default and s["name"] == "Baunatal"


def test_standort_aus_einsatz_gerundet():
    """Koordinaten aus dem Gerätebuch werden nur auf 0,1° gerundet verwendet."""
    from enams.konfig import standort
    cfg = {"default_location": {"name": "Baunatal", "lat": 51.2577, "lon": 9.4183, "country": "DE"}}
    s, ist_default = standort({"standort": "Bayreuth", "lat": 49.94612, "lon": 11.57834, "land": None}, cfg)
    assert not ist_default and s == {"name": "Bayreuth", "lat": 49.9, "lon": 11.6, "land": "DE", "gerundet_grad": 0.1}


def test_geraetebuch_koordinaten():
    import pytest
    from enams.quellen.geraetebuch import koordinate
    assert koordinate(49.94612, 90, "Breitengrad") == 49.9
    assert koordinate("11,578", 180, "Längengrad") == 11.6
    assert koordinate("-0,26", 180, "Längengrad") == -0.3
    assert koordinate(None, 90, "Breitengrad") is None and koordinate(float("nan"), 90, "B") is None and koordinate(" ", 90, "B") is None
    with pytest.raises(ValueError, match="keine Zahl"):
        koordinate("49°56'", 90, "Breitengrad")
    with pytest.raises(ValueError, match="außerhalb"):
        koordinate(120, 90, "Breitengrad")


def test_koordinaten_text():
    from enams.bericht.erzeugen import koordinaten_text
    assert koordinaten_text({"lat": 49.9, "lon": 11.6, "gerundet_grad": 0.1}) == "49,9° N, 11,6° O"
    assert koordinaten_text({"lat": -33.9, "lon": -70.7, "gerundet_grad": 0.1}) == "33,9° S, 70,7° W"
    assert koordinaten_text({"lat": 51.2577, "lon": 9.4183}) == "51,26° N, 9,42° O"


def test_uuid7_und_dateiname():
    from enams.bericht_id import uuid7, dateiname, dateistamm
    a, b = uuid7(1_000), uuid7(2_000)
    assert a.version == 7 and a.variant == "specified in RFC 4122" and a < b
    zeit = dt.datetime(2026, 12, 4, 1, 5, 59, tzinfo=dt.timezone(dt.timedelta(hours=1)))         # Name in UTC
    assert dateiname(dateistamm(zeit, 332, "KW48-2026", 1), "Bericht", "pdf") == "2026-12-04_00-05_ENAMS-332_KW48-2026_v1_Bericht.pdf"
    assert dateistamm(zeit, 332, "KW48-2026", 1, a) == f"2026-12-04_00-05_ENAMS-332_KW48-2026_{a}_v1"


def test_bericht_id_im_namen_nur_wenn_er_vergeben_ist(tmp_path):
    from enams.bericht_id import belege_stamm, uuid7
    zeit, a, b = dt.datetime(2026, 12, 4, 10, 0, tzinfo=UTC), uuid7(1_000), uuid7(2_000)
    kurz = "2026-12-04_10-00_ENAMS-332_KW48-2026_v1"
    assert belege_stamm(tmp_path, zeit, 332, "KW48-2026", 1, a) == kurz
    assert [p.name for p in tmp_path.iterdir()] == [f"{kurz}_Pruefsummen.sha256"]      # belegt, bevor etwas anderes entsteht
    assert belege_stamm(tmp_path, zeit, 332, "KW48-2026", 1, b) == f"2026-12-04_10-00_ENAMS-332_KW48-2026_{b}_v1"
    # andere Minute, Station, Zeitraum oder Version: keine Kollision
    for t, station, zeitraum, version in ((zeit + dt.timedelta(minutes=1), 332, "KW48-2026", 1), (zeit, 331, "KW48-2026", 1),
                                          (zeit, 332, "KW49-2026", 1), (zeit, 332, "KW48-2026", 2)):
        assert str(b) not in belege_stamm(tmp_path, t, station, zeitraum, version, b)
    # eine beliebige Datei mit dem Namen genügt, auch ohne Prüfsummendatei (abgebrochener Lauf)
    (tmp_path / "2026-12-04_10-00_ENAMS-332_KW50-2026_v1_Anhang.pdf").write_bytes(b"x")
    assert str(b) in belege_stamm(tmp_path, zeit, 332, "KW50-2026", 1, b)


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
