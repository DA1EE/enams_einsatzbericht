"""Versionierte Analyse-Helfer: Registry, Stempel an Merkmalen, Raster-Erkennung, Kommandozeile."""
import datetime as dt, json, subprocess, sys
import numpy as np
import pytest
from conftest import WURZEL, TESTDATEN

UTC = dt.timezone.utc


def test_registry_und_versionen():
    from enams.helfer import alle, SEMVER
    h = alle()
    assert set(h) == {"luecken", "dcf77", "zeitversatz", "kalibrierung", "standort", "raster", "eingriffe",
                      "aenderung", "linien", "tagesgang", "wochengang", "streuung", "sprung", "wetterbezug", "breitband",
                      "kanten", "dauertraeger"}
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
    assert f[0].helfer == "raster" and f[0].helfer_version == "0.7.2"
    assert f[0].spans == [(t0, t0 + dt.timedelta(minutes=30))]


def test_raster_einzelmessung_wird_nicht_gemeldet():
    from enams.helfer import raster
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    f0, v0 = _kammspektrum(20e3, 7e3, 0)
    sp = Spektren(332, "RMS", f0, [dt.datetime(2026, 11, 23, 18, tzinfo=UTC)], v0[:, None], 305.173, "test")
    assert raster.pruefe(Kontext(cfg={"raster": {}}, tage=[], raster_min=10, spektren=[sp])) == []


def _kamm_reihe(abstaende_hz, versatz_hz, zeiten):
    from enams.modell import Spektren
    spalten = [_kammspektrum(d, v, i) for i, (d, v) in enumerate(zip(abstaende_hz, versatz_hz))]
    return Spektren(332, "RMS", spalten[0][0], zeiten, np.column_stack([v for _, v in spalten]), 305.173, "test")


def test_raster_drift_ueber_tage_ist_ein_merkmal():
    """Gleiches Raster mit leichter Drift von Abstand und Versatz an zwei Tagen und mit Pause dazwischen:
    ein Merkmal mit drei Zeitbereichen statt einem Merkmal je Abschnitt (Version 0.2.0)."""
    from enams.helfer import raster
    from enams.erkenner import Kontext
    t1, t2 = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC), dt.datetime(2026, 11, 24, 6, 0, tzinfo=UTC)
    z = lambda t0, n: [t0 + dt.timedelta(minutes=10 * i) for i in range(n)]  # noqa: E731
    tag1 = _kamm_reihe([20.00e3, 20.04e3, 20.06e3], [7e3, 5e3, 9e3], z(t1, 3))
    tag1_spaeter = _kamm_reihe([20.03e3, 20.02e3], [6e3, 8e3], z(t1 + dt.timedelta(hours=2), 2))
    tag2 = _kamm_reihe([19.98e3, 20.01e3], [4e3, 7e3], z(t2, 2))
    f = raster.pruefe(Kontext(cfg={"raster": {}}, tage=[t1.date(), t2.date()], raster_min=10, spektren=[tag1, tag1_spaeter, tag2]))
    assert len(f) == 1 and f[0].kategorie == "RASTERSTOERER"
    assert len(f[0].spans) == 3 and f[0].kennzahlen["messungen"] == 7 and f[0].kennzahlen["tage"] == 2
    assert f[0].kennzahlen["abstand_khz"] == pytest.approx(20.02, abs=0.03)


def test_raster_verschiedene_abstaende_bleiben_getrennt():
    from enams.helfer import raster
    from enams.erkenner import Kontext
    t0 = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC)
    z = [t0 + dt.timedelta(minutes=10 * i) for i in range(2)]
    f = raster.pruefe(Kontext(cfg={"raster": {}}, tage=[t0.date()], raster_min=10,
                              spektren=[_kamm_reihe([20e3, 20e3], [7e3, 7e3], z), _kamm_reihe([35e3, 35e3], [3e3, 3e3], z)]))
    assert sorted(round(x.kennzahlen["abstand_khz"]) for x in f) == [20, 35]


def test_raster_einzeltreffer_an_verschiedenen_tagen_sind_zufall():
    """Zwei einzelne Treffer mit gleichem Abstand an verschiedenen Tagen ergeben kein Merkmal."""
    from enams.helfer import raster
    from enams.erkenner import Kontext
    t1, t2 = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC), dt.datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
    f = raster.pruefe(Kontext(cfg={"raster": {}}, tage=[t1.date(), t2.date()], raster_min=10,
                              spektren=[_kamm_reihe([20e3], [7e3], [t1]), _kamm_reihe([20e3], [7e3], [t2])]))
    assert f == []


def _breiter_kamm(abstand_hz, seed, hoehe_db=4.0, breite_hz=3.5e3):
    """Bereich ab 1,81 MHz (305 kHz) mit breiten, flachen Linien (Gaußform, 3,5 kHz breit, 4 dB hoch) und zackigem
    Rauschen. Ab Version 0.4.0 zählen belegte Rasterplätze statt Spitzen; mit nur 190 kHz (12 Linien) blieben bei
    manchem Rauschmuster weniger als min_teeth Plätze über der Schwelle."""
    rng = np.random.default_rng(seed)
    f = 1.81e6 + 305.173 * np.arange(1000)
    v = rng.normal(0, 1.2, len(f))
    for fl in np.arange(1.8125e6, f[-1], abstand_hz):
        v += hoehe_db * np.exp(-0.5 * ((f - fl) / (breite_hz / 2.355)) ** 2)
    return f, v


def test_raster_breite_flache_linien():
    """Breite Linien knapp über dem Boden findet erst der geglättete Durchlauf (Version 0.3.0)."""
    from enams.helfer import raster
    from enams.helfer.raster import analysiere_spektrum, STANDARD
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    f, v = _breiter_kamm(15.97e3, 0)
    assert analysiere_spektrum(f, v, {**STANDARD, "smoothing_khz": 0})["unbekannt"] is None        # ohne Glättung: nichts
    t0 = dt.datetime(2026, 11, 29, 11, 0, tzinfo=UTC)
    spalten = [_breiter_kamm(15.97e3, s)[1] for s in range(4)]
    sp = Spektren(332, "RMS", f, [t0 + dt.timedelta(minutes=10 * i) for i in range(4)], np.column_stack(spalten), 305.173, "test")
    r = raster.pruefe(Kontext(cfg={"raster": {}}, tage=[t0.date()], raster_min=10, spektren=[sp]))
    assert len(r) == 1 and r[0].kennzahlen["linienform"] == "breit" and r[0].kennzahlen["messungen"] == 4
    assert r[0].kennzahlen["abstand_khz"] == pytest.approx(15.97, abs=0.15)
    assert "breite Linien" in r[0].text


@pytest.mark.testdaten
def test_raster_160m_breiter_kamm(tageszip):
    """Echte Daten: 160 m, 29.11.2026 – Kamm mit ca. 15,97 kHz Abstand und breiten Linien von 10:50 bis 12:50 UTC.
    Bis Version 0.3.2 begann der Zeitbereich um 11:00: Um 10:50 wurde nur ein Viertel des Abstands (3,995 kHz)
    erkannt, ab 0.4.0 hebt das Grundraster ihn auf den vollen Abstand."""
    from enams.helfer import raster
    from enams.erkenner import Kontext
    sp = tageszip("2026-11-29", "RMS", [(1.81e6, 2.0e6)])
    f = [x for x in raster.pruefe(Kontext(cfg={"raster": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, spektren=[sp]))
         if abs(x.kennzahlen["abstand_khz"] - 15.97) < 0.2]
    assert len(f) == 1 and f[0].kennzahlen["linienform"] == "breit"
    assert f[0].spans == [(dt.datetime(2026, 11, 29, 10, 50, tzinfo=UTC), dt.datetime(2026, 11, 29, 12, 50, tzinfo=UTC))]


@pytest.mark.testdaten
def test_raster_mittelwelle_9khz(tageszip):
    """Echte Daten: europäisches Mittelwellen-Kanalraster nachts 9,000 kHz, mittags kaum Sender."""
    from enams.helfer.raster import analysiere_spektrum, spitzen, raster_suche, STANDARD
    sp = tageszip("2026-11-30", "RMS", [(0.45e6, 1.75e6)])
    nacht = sp.werte_dbuvm[:, sp.zeiten_utc.index(dt.datetime(2026, 11, 30, 0, 0, tzinfo=UTC))]
    roh = raster_suche(*spitzen(sp.frequenzen_hz, nacht, STANDARD), STANDARD)         # ohne Vorwissen gesucht
    assert roh["abstand_khz"] == pytest.approx(9.0, abs=0.005) and abs(roh["versatz_khz"]) < 0.1 and roh["zaehne"] >= 60
    bekannte = [{"name": "Rundfunk Mittelwelle", "spacing_khz": 9.0, "offset_khz": 0.0, "from_khz": 522, "to_khz": 1611}]
    e = analysiere_spektrum(sp.frequenzen_hz, nacht, None, bekannte)
    assert e["bekannt"][0][0]["name"] == "Rundfunk Mittelwelle" and e["unbekannt"] is None
    mittag = sp.werte_dbuvm[:, sp.zeiten_utc.index(dt.datetime(2026, 11, 30, 12, 0, tzinfo=UTC))]
    assert analysiere_spektrum(sp.frequenzen_hz, mittag, None, bekannte)["bekannt"] == []


# --- Helfer aenderung -------------------------------------------------------------------------------------------

def _band_reihe(lo_hz, n_bins, pegel_db, seed=0, kamm_hz=None, kamm_an=(), t0=dt.datetime(2026, 11, 29, 12, 0, tzinfo=UTC)):
    """Band mit Rauschboden je Messung (pegel_db) und optional einem Kamm, der in den Messungen kamm_an anliegt."""
    from enams.modell import Spektren
    rng = np.random.default_rng(seed)
    f = lo_hz + 305.173 * np.arange(n_bins)
    werte = np.column_stack([rng.normal(p, 1.0, n_bins) for p in pegel_db])
    if kamm_hz:
        zahn = (np.abs(((f - lo_hz) % kamm_hz) - kamm_hz / 2) > kamm_hz / 2 - 700)       # ca. 1,4 kHz breite Zähne
        for j in kamm_an:
            werte[zahn, j] += 6
    return Spektren(332, "RMS", f, [t0 + dt.timedelta(minutes=10 * i) for i in range(len(pegel_db))], werte, 305.173, "test")


def test_aenderung_rechteck_in_zwei_baendern_ist_ein_merkmal():
    """Ein Gerät schaltet zwei Bänder gleichzeitig an und wieder aus -> ein Merkmal mit zwei Bereichen."""
    from enams.helfer import aenderung
    from enams.erkenner import Kontext
    pegel = [0.0] * 8 + [8.0] * 6 + [0.0] * 8
    an = range(8, 14)
    b80 = _band_reihe(3.5e6, 984, pegel, 1, kamm_hz=10e3, kamm_an=an)
    b40 = _band_reihe(7.0e6, 656, [p * 0.6 for p in pegel], 2)
    f = aenderung.pruefe(Kontext(cfg={"aenderung": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, spektren=[b80, b40]))
    assert len(f) == 1 and f[0].kategorie == "GESCHALTETER_BREITBANDSTOERER" and f[0].helfer == "aenderung"
    kz = f[0].kennzahlen
    assert [b["von_mhz"] for b in kz["bereiche"]] == [3.5, 7.0] and kz["dauer_min"] == 60
    assert f[0].spans == [(dt.datetime(2026, 11, 29, 13, 20, tzinfo=UTC), dt.datetime(2026, 11, 29, 14, 20, tzinfo=UTC))]
    assert kz["bereiche"][0]["periode_khz"] == pytest.approx(10.0, abs=0.3) and "Kammspektrum" in f[0].text


def test_aenderung_ignoriert_verlauf_spitzen_und_einbruch():
    from enams.helfer import aenderung
    from enams.erkenner import Kontext
    rampe = list(np.linspace(0, 10, 22))                                     # allmählich (Ausbreitung)
    spitzen = [0.0, 0, 0, 0, 0, 0, 9, 0, 9, 0, 9, 0, 0, 0, 0, 0, 0, 0]       # einzelne Spitzen, kein Plateau
    einbruch = [0.0] * 6 + [-8.0] * 6 + [0.0] * 6                           # erst Abfall, dann Anstieg
    for i, pegel in enumerate((rampe, spitzen, einbruch)):
        sp = _band_reihe(3.5e6, 984, pegel, i)
        assert aenderung.pruefe(Kontext(cfg={"aenderung": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, spektren=[sp])) == []


@pytest.mark.testdaten
def test_aenderung_29_11_breitbandstoerer(tageszip):
    """Echte Daten: 29.11.2026 ca. 14:50–16:30 UTC, gleichzeitig in 160, 80, 60, 30, 17 und 15 m."""
    from enams.helfer import aenderung
    from enams.erkenner import Kontext
    import json
    baender = json.loads((WURZEL / "config.default.json").read_text())["bands_khz"]
    bereiche = [(baender[n][0] * 1e3, baender[n][1] * 1e3) for n in ("160 m", "80 m", "40 m", "30 m")]
    sp = tageszip("2026-11-29", "RMS", bereiche)
    f = aenderung.pruefe(Kontext(cfg={"aenderung": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10,
                                 spektren=[sp.band(lo, hi) for lo, hi in bereiche]))
    gross = [x for x in f if len(x.kennzahlen["bereiche"]) >= 3]
    assert len(gross) == 1 and gross[0].kennzahlen["anstieg_max_db"] > 15
    (a, e), = gross[0].spans
    assert dt.datetime(2026, 11, 29, 14, 30, tzinfo=UTC) <= a <= dt.datetime(2026, 11, 29, 15, 0, tzinfo=UTC)
    assert dt.datetime(2026, 11, 29, 16, 20, tzinfo=UTC) <= e <= dt.datetime(2026, 11, 29, 16, 40, tzinfo=UTC)


def _aenderung(spektren):
    from enams.helfer import aenderung
    from enams.erkenner import Kontext
    return aenderung.pruefe(Kontext(cfg={"aenderung": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, spektren=spektren))


def test_aenderung_offenes_ende_und_offener_beginn():
    """Anstieg ohne Abfall bis zum Ende der Daten bzw. Abfall ohne Anstieg seit Beginn -> Ereignis mit offener Seite."""
    t = lambda h, m: dt.datetime(2026, 11, 29, h, m, tzinfo=UTC)                         # noqa: E731
    f, = _aenderung([_band_reihe(1.81e6, 622, [0.0] * 8 + [8.0] * 10, 4)])
    assert f.kennzahlen["ende_offen"] and f.kennzahlen["ende_grund"] == "datenende" and "beginn_offen" not in f.kennzahlen
    assert f.spans == [(t(13, 20), t(15, 0))] and "ein Abfall ist nicht beobachtet" in f.text and "Ende der Daten" in f.text
    f, = _aenderung([_band_reihe(1.81e6, 622, [8.0] * 10 + [0.0] * 8, 5)])
    assert f.kennzahlen["beginn_offen"] and f.kennzahlen["beginn_grund"] == "datenbeginn" and "ende_offen" not in f.kennzahlen
    assert f.spans == [(t(12, 0), t(13, 40))] and "ein Anstieg davor ist nicht beobachtet" in f.text


def test_aenderung_offenes_ende_vor_datenluecke():
    """Der Abfall fällt in eine Datenlücke: Ende offen, Zeitbereich bis zur letzten Messung vor der Lücke."""
    vorher = _band_reihe(1.81e6, 622, [0.0] * 8 + [8.0] * 6, 6)
    spaeter = _band_reihe(1.81e6, 622, [0.0] * 6, 7, t0=dt.datetime(2026, 11, 29, 18, 0, tzinfo=UTC))
    f, = _aenderung([vorher, spaeter])
    assert f.kennzahlen["ende_offen"] and f.kennzahlen["ende_grund"] == "datenluecke" and "danach Datenlücke" in f.text
    assert f.spans == [(dt.datetime(2026, 11, 29, 13, 20, tzinfo=UTC), dt.datetime(2026, 11, 29, 14, 20, tzinfo=UTC))]


def test_aenderung_rechteck_ueber_18_stunden():
    """Ab 0.3.0 gilt ein Anstieg mit Abfall bis 24 h später als Ereignis (bis 0.2.0: 12 h); 18 h über Nacht."""
    t0 = dt.datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    f, = _aenderung([_band_reihe(1.81e6, 622, [0.0] * 12 + [8.0] * 108 + [0.0] * 12, 9)])
    assert "ende_offen" not in f.kennzahlen and "beginn_offen" not in f.kennzahlen
    assert f.spans == [(t0 + dt.timedelta(hours=2), t0 + dt.timedelta(hours=20))] and f.kennzahlen["dauer_min"] == 18 * 60


def test_aenderung_rechteck_ueber_30_stunden_ist_kein_ereignis():
    """Länger als max_dauer_h (24 h): kein Ereignis von aenderung, auch kein offenes (Fall für den Helfer sprung)."""
    assert _aenderung([_band_reihe(1.81e6, 622, [0.0] * 12 + [8.0] * 180 + [0.0] * 12, 10)]) == []


def test_aenderung_geraetefehler_ist_kein_offenes_ereignis():
    """Pegel fällt am Ende weit unter den üblichen Rauschboden (Gerätefehler wie am 27.11.2026) -> kein Merkmal."""
    assert _aenderung([_band_reihe(1.81e6, 622, [0.0] * 30 + [-20.0] * 3, 8)]) == []


@pytest.mark.testdaten
def test_aenderung_06_12_offenes_ende(tageszip):
    """Echte Daten: 06.12.2026 ab 15:10 UTC 160 m +17 dB und 80 m, Abfall in der Datenlücke ab 07.12. 11:10 UTC."""
    bereiche = [(1.81e6, 2.0e6), (3.5e6, 3.8e6)]
    sp = [tageszip(tag, "RMS", bereiche) for tag in ("2026-12-06", "2026-12-07")]
    f = [x for x in _aenderung([s.band(lo, hi) for s in sp for lo, hi in bereiche]) if x.kennzahlen.get("ende_offen")]
    assert len(f) == 1 and f[0].kennzahlen["ende_grund"] == "datenluecke"
    assert f[0].spans == [(dt.datetime(2026, 12, 6, 15, 10, tzinfo=UTC), dt.datetime(2026, 12, 7, 11, 10, tzinfo=UTC))]
    b160, = [b for b in f[0].kennzahlen["bereiche"] if b["von_mhz"] == 1.81]
    assert b160["anstieg_db"] > 15


@pytest.mark.testdaten
def test_sprung_06_12_kein_dauerhafter_sprung(tageszip):
    """Echte Daten 30.11.–07.12.2026: Der Störer ab 06.12. 15:10 UTC (160 m +17 dB) ist am 07.12. vor 11:30 UTC wieder
    aus. sprung 0.1.0 meldete ihn als dauerhafte Stufe ab 13:30 UTC bis zum Ende; es ist ein Ereignis (aenderung)."""
    from enams.helfer import sprung
    from enams.erkenner import Kontext
    tage = [dt.date(2026, 11, 30) + dt.timedelta(days=i) for i in range(8)]
    sp = [tageszip(tag, "RMS", [(1.81e6, 2.0e6)]) for tag in tage]
    assert sprung.pruefe(Kontext(cfg={"sprung": {}, "bands_khz": {"160 m": [1810, 2000]}}, tage=tage, raster_min=10,
                                 spektren=[s.band(1.81e6, 2.0e6) for s in sp])) == []


# --- Helfer linien ----------------------------------------------------------------------------------------------

def _lf_reihe(f0_hz, an, n=20, seed=0):
    """LF 66–200 kHz: DCF77 dauernd, Oberwellen von f0 nur in den Messungen an (+20 dB)."""
    from enams.modell import Spektren
    rng = np.random.default_rng(seed)
    f = 66e3 + 305.173 * np.arange(440)
    werte = rng.normal(0, 1.0, (f.size, n))
    werte[np.argmin(np.abs(f - 77.5e3)), :] += 40
    for k in range(int(66e3 // f0_hz) + 1, int(200e3 // f0_hz) + 1):
        werte[np.argmin(np.abs(f - k * f0_hz)), list(an)] += 20
    t0 = dt.datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
    return Spektren(332, "RMS", f, [t0 + dt.timedelta(minutes=10 * i) for i in range(n)], werte, 305.173, "test")


def test_linien_gemeinsam_schaltende_oberwellen():
    """Oberwellen von 16 kHz schalten gemeinsam -> ein Merkmal; Kamm im 160-m-Band nachgewiesen; DCF77 bleibt außen vor."""
    from enams.helfer import linien
    from enams.erkenner import Kontext
    an = range(6, 14)
    lf = _lf_reihe(16e3, an)
    band = _band_reihe(1.81e6, 622, [0.0] * 20, 3, kamm_hz=16e3, kamm_an=an, t0=lf.zeiten_utc[0])
    f = linien.pruefe(Kontext(cfg={"linien": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, spektren=[band], lf=[lf]))
    assert len(f) == 1 and f[0].kategorie == "OBERWELLEN_TAKTFREQUENZ" and f[0].helfer == "linien"
    kz = f[0].kennzahlen
    assert kz["grundfrequenz_khz"] == pytest.approx(16.0, abs=0.1) and kz["messungen"] == 8
    assert all(abs(l["f_khz"] - 77.5) > 1 for l in kz["linien"])
    assert [n["von_mhz"] for n in kz["baender_nachgewiesen"]] == [1.81]
    assert f[0].spans == [(dt.datetime(2026, 11, 29, 11, 0, tzinfo=UTC), dt.datetime(2026, 11, 29, 12, 20, tzinfo=UTC))]


def test_linien_dauerlinien_sind_kein_merkmal():
    from enams.helfer import linien
    from enams.erkenner import Kontext
    lf = _lf_reihe(16e3, range(20))                                         # immer an: Dauerträger, kein Schaltvorgang
    assert linien.pruefe(Kontext(cfg={"linien": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, lf=[lf])) == []


def _linien_breitband(versatz: int):
    """LF-Oberwellen von 16 kHz in den Messungen 6–13; im 160-m-Band ab Messung 6 + versatz +12 dB breitbandig bis zum
    Ende (ohne Kamm), wie eine Quelle, deren LF-Linie früher verloren geht als ihr Breitbandrauschen."""
    from enams.helfer import linien
    from enams.erkenner import Kontext
    lf = _lf_reihe(16e3, range(6, 14))
    band = _band_reihe(1.81e6, 622, [0.0] * (6 + versatz) + [12.0] * (14 - versatz), 3, t0=lf.zeiten_utc[0])
    return linien.pruefe(Kontext(cfg={"linien": {}}, tage=[dt.date(2026, 11, 29)], raster_min=10, spektren=[band], lf=[lf]))


def test_linien_gleichlauf_ohne_kamm():
    """Rauschboden schaltet mit den LF-Linien ein: Nachweis über Gleichlauf, obwohl kein Kamm im Band; der Block danach
    (Störer im Band noch an) zählt nicht als Vergleich."""
    f, = _linien_breitband(0)
    n, = f.kennzahlen["baender_nachgewiesen"]
    assert n["von_mhz"] == 1.81 and n["zeitbereiche"] == [] and n["r"] is None
    assert n["gleichlauf_zeitbereiche"] == ["29.11. 11:00–12:20"] and n["gleichlauf_anhebung_db"] == pytest.approx(12, abs=1)
    assert "Rauschboden schaltet mit in 1,81–2,00 MHz" in f.text and "Kamm auch" not in f.text


def test_linien_kein_gleichlauf_bei_versetzter_kante():
    """Bandpegel steigt 30 Minuten nach den LF-Linien: kein Gleichlauf (höchstens ein Messschritt Abstand)."""
    f, = _linien_breitband(3)
    assert f.kennzahlen["baender_nachgewiesen"] == []


@pytest.mark.testdaten
def test_linien_06_12_gleichlauf_160m(tageszip):
    """Echte Daten: 6,40-kHz-Quelle ab 06.12.2026 15:10 UTC; Kamm in 160 m verwischt, Rauschboden schaltet mit."""
    from enams.helfer import linien
    from enams.erkenner import Kontext
    lf, band = [], []
    for tag in ("2026-12-06", "2026-12-07"):
        sp = tageszip(tag, "RMS", [(66e3, 200e3), (1.81e6, 2.0e6)])
        lf.append(sp.band(66e3, 200e3)); band.append(sp.band(1.81e6, 2.0e6))
    f = [x for x in linien.pruefe(Kontext(cfg={"linien": {}}, tage=[dt.date(2026, 12, 6), dt.date(2026, 12, 7)],
                                          raster_min=10, spektren=band, lf=lf))
         if abs(x.kennzahlen["grundfrequenz_khz"] - 6.40) < 0.05]
    assert len(f) == 1 and f[0].spans[0][0] == dt.datetime(2026, 12, 6, 15, 10, tzinfo=UTC)
    n, = f[0].kennzahlen["baender_nachgewiesen"]
    assert n["von_mhz"] == 1.81 and n["gleichlauf_zeitbereiche"][0].startswith("06.12. 15:10")
    assert n["gleichlauf_anhebung_db"] > 15


@pytest.mark.testdaten
def test_linien_16khz_quelle(tageszip):
    """Echte Daten: Quelle mit ca. 16 kHz Takt (Oberwellen 80 und 96 kHz) am 26.11. und 29.11.2026, Kamm im 160-m-Band."""
    from enams.helfer import linien
    from enams.erkenner import Kontext
    lf, band = [], []
    for tag in ("2026-11-26", "2026-11-29"):
        sp = tageszip(tag, "RMS", [(66e3, 200e3), (1.81e6, 2.0e6)])
        lf.append(sp.band(66e3, 200e3)); band.append(sp.band(1.81e6, 2.0e6))
    f = [x for x in linien.pruefe(Kontext(cfg={"linien": {}}, tage=[dt.date(2026, 11, 26), dt.date(2026, 11, 29)],
                                          raster_min=10, spektren=band, lf=lf))
         if abs(x.kennzahlen["grundfrequenz_khz"] - 16.0) < 0.2]
    assert len(f) == 1 and f[0].kennzahlen["tage"] == 2
    assert {round(l["f_khz"]) for l in f[0].kennzahlen["linien"]} >= {80, 96}
    nachweis, = f[0].kennzahlen["baender_nachgewiesen"]
    assert nachweis["von_mhz"] == 1.81 and {z[:6] for z in nachweis["zeitbereiche"]} == {"26.11.", "29.11."}


@pytest.mark.testdaten
def test_kommandozeile_json():
    r = subprocess.run([sys.executable, "-m", "enams.helfer", "luecken", "--day-zips", str(TESTDATEN),
                        "--from", "2026-11-23", "--to", "2026-11-29", "--json"], cwd=WURZEL, capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    assert d["helfer"] == "luecken" and d["version"] == "0.1.2" and len(d["eingaben"]) == 7
    assert [f["kategorie"] for f in d["merkmale"]] == ["SYSTEMATISCHE_LUECKE", "KEINE_MESSDATEN", "KEINE_MESSDATEN"]
    assert all(f["helfer_version"] == "0.1.2" and len(x["sha256"]) == 64 for f in d["merkmale"] for x in d["eingaben"])


def _kamm_breitbandig(von_hz, bis_hz, abstand_hz, linien_von_hz, linien_bis_hz, seed):
    """Spektrum von_hz–bis_hz mit Linien (+15 dB) im Abstand abstand_hz zwischen linien_von_hz und linien_bis_hz."""
    rng = np.random.default_rng(seed)
    f = von_hz + 305.173 * np.arange(int((bis_hz - von_hz) / 305.173))
    v = rng.normal(0, 1.5, len(f))
    for fl in np.arange(linien_von_hz, linien_bis_hz, abstand_hz):
        v[np.argmin(np.abs(f - fl))] += 15
    return f, v


def _kontext_breitbandig(spalten, cfg):
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    t0 = dt.datetime(2026, 12, 13, 21, 0, tzinfo=UTC)
    sp = Spektren(332, "RMS", spalten[0][0], [t0 + dt.timedelta(minutes=10 * i) for i in range(len(spalten))],
                  np.column_stack([v for _, v in spalten]), 305.173, "test")
    return Kontext(cfg=cfg, tage=[t0.date()], raster_min=10, spektren=[sp])


def test_raster_suchfenster():
    """Ab 0.4.0: Bereiche breiter als window_khz werden in versetzte Fenster geteilt, ein Band bleibt ein Fenster."""
    from enams.helfer.raster import fenster, STANDARD
    f = np.arange(0.0, 10e6, 305.173)
    fw = fenster(f, STANDARD)
    assert fw[0] == (0.0, 2e6) and fw[1] == (1e6, 3e6) and fw[-1][1] > f[-1] and len(fw) == 9
    band = np.arange(28e6, 29.7e6, 305.173)
    assert fenster(band, STANDARD) == [(band[0], band[-1] + 1.0)]


def test_raster_grundraster_trotz_fremder_spitzen():
    """Ab 0.7.0: Ein Kamm mit 100 kHz neben vielen fremden Spitzen wird mit seinem Abstand gemeldet, nicht mit einem Teiler
    (z. B. 9,09 kHz, DR4W 17.12.2026); ein Kamm mit 20 kHz bleibt bei 20 kHz und wird nicht zu einem Vielfachen."""
    from enams.helfer.raster import raster_suche, STANDARD
    for seed in (2, 6):                                                              # bis 0.6.1: 5,882 und 3,226 kHz
        fremd = np.random.default_rng(seed).uniform(28.05e6, 29.95e6, 20)
        fk = np.concatenate([28.1e6 + 100e3 * np.arange(19), fremd])
        erh = np.concatenate([np.full(19, 10.0), np.full(20, 13.0)])                 # fremde Spitzen stärker als der Kamm
        i = np.argsort(fk)
        e = raster_suche(fk[i], erh[i], 305.173, STANDARD)
        assert e["abstand_khz"] == pytest.approx(100.0, abs=0.05) and e["grundraster_faktor"] > 1, seed
    kamm = 3.507e6 + 20e3 * np.arange(15)
    e = raster_suche(kamm, np.full(kamm.size, 10.0), 305.173, STANDARD)
    assert e["abstand_khz"] == pytest.approx(20.0, abs=0.01) and e["grundraster_faktor"] == 1


def test_raster_gruppen_ueber_luecke_und_teiler():
    """Ab 0.7.0: Treffer desselben Rasters gehören bis zu einer Lücke von max_gap_khz und bis zum Teiler 15 zusammen."""
    from enams.helfer.raster import gruppiere, STANDARD
    t0 = dt.datetime(2026, 11, 20, tzinfo=UTC)

    def treffer(i, d, von, bis):
        return ("unbekannt", t0 + dt.timedelta(minutes=10 * i), {"abstand_khz": d, "von_mhz": von, "bis_mhz": bis})
    luecke, teiler = STANDARD["max_gap_khz"] / 1e3, STANDARD["max_divisor"]
    nah = [treffer(0, 61.055, 10.1, 13.0), treffer(1, 61.055, 13.4, 31.1), treffer(2, 61.055 / 12, 25.9, 28.0)]
    assert [len(g) for _, g in gruppiere(nah, 0.005, teiler, luecke)] == [3]
    fern = [treffer(0, 61.055, 1.0, 3.0), treffer(1, 61.055, 13.4, 31.1)]
    assert [len(g) for _, g in gruppiere(fern, 0.005, teiler, luecke)] == [1, 1]


def test_raster_bezugslinie_und_ethernet(cfg):
    """Ab 0.7.0: Das Merkmal nennt die absolute Lage (Bezugslinie). Nur ein Kamm auf ungeraden Vielfachen von 15,266 kHz
    passt zu 100-Mbit-Ethernet, derselbe Abstand an anderer Lage nicht."""
    from enams.helfer import raster
    from enams.pruefansicht.ansichten import ansicht
    b = 125e6 / 2047 / 4
    konfig = {"raster": cfg["raster"], "bands_khz": cfg["bands_khz"]}
    for versatz, passt in ((0.0, True), (8e3, False)):
        spalten = [_kamm_breitbandig(27.9e6, 29.8e6, 2 * b, 1833 * b + versatz, 29.75e6, s) for s in range(3)]
        f = [x for x in raster.pruefe(_kontext_breitbandig(spalten, konfig)) if x.kategorie == "RASTERSTOERER"]
        assert len(f) == 1
        kz = f[0].kennzahlen
        assert kz["abstand_genau_khz"] == pytest.approx(2 * b / 1e3, abs=0.005)
        platz = (kz["bezugslinie_khz"] * 1e3 - versatz - b) / (2 * b)
        assert abs(platz - round(platz)) * 2 * b < 300 and kz["bezugslinie_streuung_khz"] < 0.3
        assert ("quelle" in kz) is passt and ("passt zu 100-Mbit-Ethernet" in f[0].text) is passt
        kz["bereiche"] = [{"band": "10 m", "von_mhz": 28.0, "bis_mhz": 28.6}]        # wider windows get no markers (MAX_MARKEN)
        fenster, _ = ansicht(f[0], cfg["review"])
        marken = np.concatenate([w.marken_hz for w in fenster])                      # markers of the review view on the real lines
        platz = (marken - versatz - b) / (2 * b)
        assert marken.size and (np.abs(platz - np.round(platz)) * 2 * b < 500).all()


def test_raster_bezugslinie_nur_bei_festem_raster():
    """Ab 0.7.0: Zufällige Linien ergeben weder eine Bezugslinie noch eine Quelle."""
    from enams.helfer.raster import bekannte_quelle, bezugslinie, STANDARD
    zufall = np.sort(np.random.default_rng(1).uniform(20e6, 30e6, 60))
    assert bezugslinie(zufall, 30.53e3, STANDARD) is None
    quelle = {"name": "x", "spacing_khz": 30.53249, "offset_khz": 15.266243, "tolerance_khz": 0.5, "tolerance_ppm": 60.0}
    assert bekannte_quelle(zufall, [quelle], STANDARD) is None


def test_raster_cb_funk_ist_nutzsignal(cfg):
    """Ab 0.7.0: Träger auf CB-Kanälen (10 kHz, Versatz 5 kHz) sind ein bekanntes Raster, kein Rasterstörer."""
    from enams.helfer import raster
    spalten = []
    for s in range(3):
        rng = np.random.default_rng(s)
        f = 26.4e6 + 305.173 * np.arange(int(1.6e6 / 305.173))
        v = rng.normal(0, 1.5, f.size)
        for kanal in range(26965, 27406, 20):
            v[np.argmin(np.abs(f - kanal * 1e3))] += 20
        spalten.append((f, v))
    f = raster.pruefe(_kontext_breitbandig(spalten, {"raster": cfg["raster"], "bands_khz": cfg["bands_khz"]}))
    assert [x.kategorie for x in f] == ["RUNDFUNK_RASTER"] and f[0].text.startswith("CB-Funk: Raster 10,000 kHz")


def test_raster_kamm_ueber_schmales_band():
    """Ab 0.4.0: Ein Kamm mit 61 kHz über 12,6–15,4 MHz hat im 20-m-Band nur 6 Plätze (zu wenig), im Suchfenster
    um das Band genug; das Merkmal nennt 20 m als betroffenes Band, Frequenzbereich = Schnitt mit dem Band."""
    from enams.helfer import raster
    baender = {"20 m": [14000.0, 14350.0], "15 m": [21000.0, 21450.0]}
    spalten = [_kamm_breitbandig(12.5e6, 15.5e6, 61.035e3, 12.6e6, 15.4e6, s) for s in range(3)]
    f = raster.pruefe(_kontext_breitbandig(spalten, {"raster": {}, "bands_khz": baender}))
    assert len(f) == 1 and f[0].schwere == "warnung" and f[0].kennzahlen["relevant"] is True
    assert f[0].kennzahlen["abstand_khz"] == pytest.approx(61.035, abs=0.05)
    assert f[0].kennzahlen["baender"] == {"20 m": 3}
    assert f[0].kennzahlen["bereiche"] == [{"band": "20 m", "von_mhz": 14.0, "bis_mhz": 14.35}]
    assert "Amateurfunkbänder 20 m" in f[0].text
    nur_band = [(x[(x >= 14.0e6) & (x <= 14.35e6)], v[(x >= 14.0e6) & (x <= 14.35e6)]) for x, v in spalten]
    assert raster.pruefe(_kontext_breitbandig(nur_band, {"raster": {}, "bands_khz": baender})) == []


def test_raster_ausserhalb_amateurfunk_nicht_relevant():
    """Ab 0.4.0: Ein Kamm ganz außerhalb der Amateurfunkbänder wird als nicht relevant gemeldet (info, kein Störbild)."""
    from types import SimpleNamespace
    from enams.helfer import raster
    from enams.stoerbilder import ist_stoerer
    spalten = [_kamm_breitbandig(15.5e6, 17.5e6, 20e3, 15.6e6, 17.4e6, s) for s in range(3)]
    f = raster.pruefe(_kontext_breitbandig(spalten, {"raster": {}, "bands_khz": {"20 m": [14000.0, 14350.0]}}))
    assert len(f) == 1 and f[0].schwere == "info" and f[0].kennzahlen["relevant"] is False
    assert f[0].kennzahlen["baender"] == {} and "bereiche" not in f[0].kennzahlen
    assert "außerhalb der Amateurfunkbänder, nicht relevant" in f[0].text
    katalog = {"RASTERSTOERER": SimpleNamespace(art="stoerer")}
    assert not ist_stoerer(f[0], katalog)
    f[0].kennzahlen["relevant"] = True
    assert ist_stoerer(f[0], katalog)
