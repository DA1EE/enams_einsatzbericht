"""Comb search in hourly medians (raster 0.9.0, architecture 7i): spacing, several combs, wide lines, groups, drift and false alarms."""
import datetime as dt
from types import SimpleNamespace
import numpy as np
import pytest
from enams.erkenner import Kontext
from enams.helfer import raster
from enams.helfer.raster import STANDARD
from enams.modell import Spektren

UTC, BIN = dt.timezone.utc, 305.173
T0, SCHRITT = dt.datetime(2026, 12, 14, 6, tzinfo=UTC), dt.timedelta(minutes=10)
ETHERNET = 125e6 / 2047 / 4


def _t(i, t0=T0):
    return t0 + i * SCHRITT


def _kamm(abstand, erste, db=15.0, breite=0.0, bis=1e9, an=lambda i: True, lage=lambda i: 1.0):
    """Comb: spacing, first line and last frequency in Hz, height in dB, width of the lines in Hz (0 = one bin); an(i): is it on in
    measurement i, lage(i): factor on all frequencies."""
    return SimpleNamespace(**locals())


def _spektren(lo, hi, *kaemme, n=12, t0=T0, seed=0, rauschen=1.5, linien=()):
    """n measurements every 10 minutes from lo to hi (Hz) with noise, combs and single lines (Hz, dB)."""
    f = lo + BIN * np.arange(int((hi - lo) / BIN))
    werte = np.random.default_rng(seed).normal(10, rauschen, (f.size, n))
    for x, db in linien:
        werte[np.argmin(np.abs(f - x))] += db
    for k in kaemme:
        for i in filter(k.an, range(n)):
            orte = np.arange(k.erste, min(k.bis, 1.01 * hi), k.abstand) * k.lage(i)
            orte = orte[(orte >= lo) & (orte < f[-1])]
            if k.breite:
                for x in orte:
                    werte[:, i] += k.db * np.exp(-0.5 * ((f - x) / (k.breite / 2.355)) ** 2)
            else:
                werte[np.rint((orte - lo) / BIN).astype(int), i] += k.db
    return Spektren(999, "RMS", f, [_t(i, t0) for i in range(n)], werte, BIN, "test")


def _pruefe(*spektren, cfg=None, **kontext):
    k = Kontext(cfg=cfg or {"raster": {}}, tage=sorted({t.date() for sp in spektren for t in sp.zeiten_utc}), raster_min=10,
                spektren=list(spektren), **kontext)
    return [f for f in raster.pruefe(k) if f.kategorie == "RASTERSTOERER"]


def _abstaende(*spektren, **kontext):
    return sorted(round(f.kennzahlen["abstand_khz"], 1) for f in _pruefe(*spektren, **kontext))


# ---------- search ----------

def test_unbekannter_kamm():
    f, = _pruefe(_spektren(3.5e6, 3.8e6, _kamm(20e3, 3.507e6)))
    kz = f.kennzahlen
    assert (f.helfer, f.helfer_version, f.schwere, f.spans) == ("raster", "0.9.0", "warnung", [(_t(0), _t(12))])
    assert kz["abstand_khz"] == pytest.approx(20.0, abs=0.01) and f.von_mhz == pytest.approx(3.507, abs=0.0005)
    assert (kz["messungen"], kz["stunden"], kz["tage"], kz["zaehne_median"], kz["besetzung"]) == (12, 2, 1, 15, 1.0)
    assert kz["breite_khz"] <= 0.6 and "15 Linien, je 0," in f.text and "wandert" not in f.text


def test_eine_stunde_ist_zufall():
    """A comb needs two hours, also on different days: each is a finding of its own."""
    kamm, morgen = _kamm(20e3, 3.507e6), T0 + dt.timedelta(days=2, hours=3)
    assert _pruefe(_spektren(3.5e6, 3.8e6, kamm, n=6)) == []
    f, = _pruefe(_spektren(3.5e6, 3.8e6, kamm, n=6), _spektren(3.5e6, 3.8e6, kamm, n=6, t0=morgen, seed=1))
    assert f.spans == [(_t(0), _t(6)), (morgen, morgen + dt.timedelta(hours=1))] and f.kennzahlen["tage"] == 2


@pytest.mark.parametrize("abstand", [239.076e3, 183.2e3, 61.066e3, 20e3])
def test_abstand_statt_bruchteil(abstand):
    """Up to 0.8 the search ended at 200 kHz and reported 119.5, 79.7 or 47.8 kHz for 239 kHz (DR4W, November 2026)."""
    f, = _pruefe(_spektren(10e6, 16e6, _kamm(abstand, 10.01e6)))
    assert f.kennzahlen["abstand_khz"] == pytest.approx(abstand / 1e3, rel=2e-4)


@pytest.mark.parametrize("abstand, db, breite", [
    pytest.param(239.08e3, 8, 4.3e3, id="breite Linien"), pytest.param(111.94e3, 3, 0, id="schwache Linien")])
def test_abstand_statt_vielfachem(abstand, db, breite):
    """The H-test prefers twice or three times the spacing here; most of the places in between are raised as well."""
    treffer = raster.tagestreffer(_spektren(20e6, 28e6, _kamm(abstand, 20.03e6, db=db, breite=breite), n=6), STANDARD, [])
    assert treffer and all(e["abstand_khz"] == pytest.approx(abstand / 1e3, rel=0.003) for _, _, e in treffer)


@pytest.mark.parametrize("seed", range(3))
def test_schwacher_kamm_mit_weitem_abstand(seed):
    """2.5 dB. In the coarse first pass a fraction of the spacing scores highest, so its multiples have to compete as well."""
    treffer = raster.tagestreffer(_spektren(20e6, 28e6, _kamm(199.98e3, 20.03e6, db=2.5, breite=4.3e3), n=6, seed=seed), STANDARD, [])
    assert [e["abstand_khz"] for _, _, e in treffer] == pytest.approx([199.98] * len(treffer), rel=0.003) and treffer


def test_h_test_waehlt_die_zahl_der_oberwellen():
    """Noise (power 1) must not add up with the number of harmonics; ten strong harmonics count, the noise after them does not."""
    P = np.ones(5000)
    assert raster._h_test(P, np.array([50.0]), 90) == [2]
    P[50:501:50] = 30
    assert raster._h_test(P, np.array([50.0]), 90) == raster._h_test(P, np.array([50.0]), 10) == [10 * 56 + 4]
    assert raster._h_test(P, np.array([25.0]), 90) < 10 * 56                              # half the spacing scores lower


def test_mehrere_kaemme_in_einem_fenster():
    """The lines of the first comb are explained and removed, then the second one stands out."""
    sp = _spektren(14e6, 16e6, _kamm(100e3, 14.03e6, db=20), _kamm(61.066e3, 14.011e6, db=6), _kamm(37e3, 14.02e6, db=12))
    assert _abstaende(sp) == [37.0, 61.1, 100.0]


def test_breite_flache_linien():
    """3.5 kHz wide, 4 dB high, noise of 1.5 dB: single measurements hardly show them."""
    f, = _pruefe(_spektren(1.81e6, 2.115e6, _kamm(15.97e3, 1.8125e6, db=4, breite=3.5e3)))
    assert f.kennzahlen["abstand_khz"] == pytest.approx(15.97, abs=0.05) and 2.4 <= f.kennzahlen["breite_khz"] <= 4.6


def test_gruppen_von_linien_ergeben_keinen_scheinabstand():
    """DR4W, 80 m: in groups of 350 kHz the lines jump by half the spacing. A window of 2 MHz shows 19.64 and 20.39 kHz instead."""
    gruppen = [_kamm(20e3, 3.0e6 + 350e3 * i + 10e3 * (i % 2), db=6, breite=3e3, bis=3.0e6 + 350e3 * (i + 1)) for i in range(5)]
    f, = _pruefe(_spektren(2.95e6, 4.8e6, *gruppen))
    assert f.kennzahlen["abstand_khz"] == pytest.approx(20.0, abs=0.05) and f.von_mhz < 3.05 and f.bis_mhz > 4.65


@pytest.mark.parametrize("seed", range(3))
def test_kein_kamm_auf_verbogener_achse(seed):
    """60 lines whose spacing falls from 130 to 70 % over the range, and 40 single lines of any height at random places."""
    rng, orte = np.random.default_rng(seed), np.linspace(0, 1, 60)
    verbogen = [(14e6 + 2e6 * (x + 0.3 * x * (1 - x)), 15) for x in orte]
    zufall = [(x, db) for x, db in zip(rng.uniform(14e6, 16e6, 40), rng.uniform(6, 40, 40))]
    assert _pruefe(_spektren(14e6, 16e6, seed=seed, linien=verbogen)) == _pruefe(_spektren(14e6, 16e6, seed=seed, linien=zufall)) == []


def test_zeiten_auf_zehn_minuten_genau():
    """On from 06:50 to 09:40. The hour 06 with one measurement belongs to it by its neighbour, the hour 09 has four."""
    sp = _spektren(3.5e6, 3.8e6, _kamm(20e3, 3.507e6, an=lambda i: 5 <= i < 22), n=30)
    f, = _pruefe(sp)
    assert f.spans == [(_t(5), _t(22))] and f.kennzahlen["messungen"] == 17


def test_verdeckte_frequenzen():
    """A distant emission hides a part of the lines (masked by bloecke); the rest is enough."""
    sp = _spektren(21e6, 22e6, _kamm(30.5e3, 21.01e6))
    sp.werte_dbuvm[1000:1600] = np.nan
    assert _abstaende(sp) == [30.5]


def test_suchfenster():
    """A window searches spacings of 1/60 to 1/10 of its width. A single band is narrower and a window of its own."""
    f = np.arange(0.0, 10e6, BIN)
    fw = raster.fenster(f, STANDARD)
    je_breite = {}
    for bins, a, b in fw:
        assert (b - a) > 0 and b == pytest.approx((bins.stop - bins.start) * BIN / 10, rel=1e-3)
        je_breite.setdefault(round(b / 1e3), []).append((bins.start, bins.stop, a))
    assert {x: len(y) for x, y in je_breite.items()} == {50: 39, 200: 9, 800: 2}
    assert {y[0][2] for y in je_breite.values()} == {500e3 / 60, 2e6 / 60, 8e6 / 60}
    for y in je_breite.values():                                                  # each half a width further, up to the end
        assert y[0][0] == 0 and y[-1][1] >= f.size - 1 and all(b[0] <= (a[0] + a[1]) / 2 + 1 for a, b in zip(y, y[1:]))
    (bins, a, b), = raster.fenster(np.arange(28e6, 28.3e6, BIN), STANDARD)
    assert (bins.start, a) == (0, 8e3) and b == pytest.approx(30e3, rel=1e-2)
    assert raster.fenster(np.arange(7e6, 7.05e6, BIN), STANDARD) == []              # 50 kHz: room for no comb from 8 kHz on
    luecke = np.concatenate([np.arange(0, 0.6e6, BIN), np.arange(5e6, 5.6e6, BIN)])
    assert [(f"{luecke[b.start] / 1e6:.1f}", b.stop - b.start) for b, _, _ in raster.fenster(luecke, STANDARD)] == \
        [("0.0", 1639), ("5.0", 1639), ("5.1", 1638)]


def test_kamm_ueber_den_rand_des_fensters():
    """27 lines from 3.107 to 3.757 MHz: 20 of them in the first window, too few in the next one. Behind them, two empty places in a row
    end the comb; a line further away does not belong to it."""
    kamm = _kamm(25e3, 3.107e6, db=8, bis=3.76e6)
    f, = _pruefe(_spektren(3.1e6, 4.4e6, kamm, linien=[(3.107e6 + 32 * 25e3, 8)]))
    assert (f.von_mhz, f.bis_mhz) == (pytest.approx(3.107, abs=1e-3), pytest.approx(3.757, abs=1e-3)) and f.kennzahlen["zaehne_median"] == 27
    gespiegelt = _spektren(2.0e6, 3.3e6, _kamm(25e3, 2.643e6, db=8))
    f, = _pruefe(gespiegelt)
    assert (f.von_mhz, f.bis_mhz) == (pytest.approx(2.643, abs=1e-3), pytest.approx(3.293, abs=1e-3))


# ---------- known channel grids ----------

def test_cb_funk_ist_nutzsignal(cfg):
    """Carriers on CB channels (10 kHz, offset 5 kHz) are a known grid."""
    sp = _spektren(26.4e6, 28.0e6, linien=[(x * 1e3, 20) for x in range(26965, 27406, 20)])
    f, = raster.pruefe(Kontext(cfg={x: cfg[x] for x in ("raster", "bands_khz", "knowledge")}, tage=[T0.date()], raster_min=10, spektren=[sp]))
    assert f.kategorie == "RUNDFUNK_RASTER" and f.text.startswith("CB-Funk: Raster 10,000 kHz") and f.spans == [(_t(0), _t(12))]


def test_wenige_sender_sind_kein_kamm():
    """Seven stations 10 kHz apart, each with its modulation, are too few for the grid of 5 kHz, but with three other lines they would be a
    comb. They are removed all the same; a comb between the channels is still found."""
    bekannte = [{"name": "Rundfunk", "spacing_khz": 5.0, "offset_khz": 0.0, "from_khz": 7200, "to_khz": 7450}]
    sender = [(7.2e6 + 10e3 * i + x, 25 - abs(x) / 100) for i in range(7) for x in (-1500, -900, -300, 0, 300, 900, 1500)]
    linien = sender + [(7.17e6, 20), (7.18e6, 20), (7.19e6, 20)]

    def suche(bekannte, *kaemme):
        return [(s, round(e["abstand_khz"])) for s, _, e in raster.tagestreffer(_spektren(6.5e6, 7.5e6, *kaemme, linien=linien), STANDARD, bekannte)]
    assert set(suche([])) == {("unbekannt", 10)} and suche(bekannte) == []
    assert ("unbekannt", 37) in suche(bekannte, _kamm(37e3, 6.513e6))


# ---------- grouping ----------

def _treffer(stunde, abstand_khz, erste_mhz, n=12, unsicherheit=5e-4, breite=0.6):
    t = T0 + dt.timedelta(hours=stunde)
    return ("unbekannt", [t], {"abstand_khz": abstand_khz, "linien_hz": [erste_mhz * 1e6 + abstand_khz * 1e3 * i for i in range(n)],
                               "unsicherheit": unsicherheit, "breite_khz": breite, "stunde": t.isoformat()})


@pytest.mark.parametrize("treffer, gruppen", [
    pytest.param([(0, 61.06, 10.1), (0, 61.07, 11.6), (1, 61.05, 10.1)], [3], id="gleicher Abstand"),
    pytest.param([(0, 61.06, 1.0), (0, 61.07, 13.4)], [2], id="weit entfernt und genau gleich"),
    pytest.param([(0, 61.06, 1.0, 12, 5e-3), (0, 61.07, 13.4)], [1, 1], id="weit entfernt und ungenau"),
    pytest.param([(0, 61.06, 10.1), (0, 61.9, 10.1)], [1, 1], id="anderer Abstand"),
    pytest.param([(0, 61.06, 10.1), (0, 61.9, 10.1, 12, 0.02)], [2], id="innerhalb der Messgenauigkeit"),
    pytest.param([(0, 45.0, 10.1), (5, 135.0, 20.3)], [2], id="genaues Vielfaches zu anderer Zeit"),
    pytest.param([(0, 45.0, 10.1), (5, 135.1, 20.3)], [1, 1], id="ungenaues Vielfaches"),
    pytest.param([(0, 30.55, 10.1), (0, 61.06, 10.1)], [2], id="Linien auf dem anderen Kamm"),
    pytest.param([(0, 30.55, 10.1), (0, 61.06, 10.115)], [1, 1], id="Linien daneben"),
    pytest.param([(0, 20.0, 3.5, 40, 0.01), (0, 100.1, 3.5015, 8, 0.01, 6)], [2], id="breite Linien leicht daneben"),
    pytest.param([(0, 20.0, 3.5, 40, 0.01), (0, 100.1, 3.5015, 8, 0.01)], [1, 1], id="schmale Linien leicht daneben")])
def test_gruppieren(treffer, gruppen):
    assert sorted(len(g) for _, g in raster.gruppiere([_treffer(*x) for x in treffer], STANDARD)) == gruppen


def test_ein_kamm_mit_feinem_raster_zieht_keinen_fremden_an():
    """Many hits per hour with 30.5 kHz: the lines of a wide comb with 79.3 kHz lie near some of them by chance. Each line counts only
    against its nearest line."""
    eng = [_treffer(h, 30.533 + 0.01 * i, 12.7 + 0.0001 * i, 40, 2e-3) for h in range(3) for i in range(12)]
    weit = [_treffer(h, 79.34, 12.71, 9, 6e-3, 10) for h in range(3)]
    assert sorted(len(g) for _, g in raster.gruppiere(eng + weit, STANDARD)) == [3, 36]


def test_bekannte_raster_je_name():
    treffer = [("bekannt:MW", *_treffer(0, 9.0, 0.6)[1:]), ("bekannt:LW", *_treffer(0, 9.0, 0.6)[1:]), _treffer(0, 9.0, 0.6)]
    assert sorted(s for s, _ in raster.gruppiere(treffer, STANDARD)) == ["bekannt:LW", "bekannt:MW", "unbekannt"]


def test_abstand_aus_den_meisten_stunden():
    """Multiples of the comb belong to the group, but its spacing is the one of most hours, not the median of all hits."""
    g = [_treffer(h, 61.06, 10.1) for h in range(4)] + [_treffer(h, 183.18, 10.1) for h in range(3) for _ in range(5)]
    assert raster._hauptabstand(g, STANDARD) == {(T0 + dt.timedelta(hours=h)).isoformat(): 61.06 for h in range(4)}


# ---------- drift ----------

GRAD = 5 + 3 * np.sin(np.arange(96) / 12 * np.pi - 2) * (1 + 0.7 * np.sin(np.arange(96) / 13)) + np.arange(96) / 40      # °C, four days


def _wetter(grad, t0=T0.replace(hour=0)):
    return SimpleNamespace(stunden=[{"zeit": t0 + dt.timedelta(hours=i), "temperatur": float(x)} for i, x in enumerate(grad)])


def _wandernd(prozent_je_grad, n=96, rauschen=0.0):
    """Hits of four days: 30 lines around 3.6 MHz, position after the temperature."""
    zufall = np.random.default_rng(4).normal(0, rauschen, n)
    return [("unbekannt", [], {"stunde": (T0.replace(hour=0) + dt.timedelta(hours=h)).isoformat(),
                               "linien_hz": [(3.3e6 + 20e3 * i) * (1 + (GRAD[h] * prozent_je_grad + zufall[h]) / 100) for i in range(30)]})
            for h in range(n)]


def test_drift_folgt_der_temperatur():
    x = raster._drift(_wandernd(-0.1, rauschen=0.02), 20.0, _wetter(GRAD), STANDARD)
    assert x["drift_prozent"] == pytest.approx(0.1 * np.ptp(GRAD), abs=0.1) and -1 <= x["temperatur_korrelation"] < -0.95
    assert raster._drift(_wandernd(0.1), 20.0, _wetter(GRAD), STANDARD)["temperatur_korrelation"] == 1


@pytest.mark.parametrize("wetter", [
    pytest.param(None, id="ohne Wetter"), pytest.param(_wetter(np.roll(GRAD, 24)), id="Temperaturen des Vortags passen besser"),
    pytest.param(_wetter(GRAD[:48]), id="nur zwei Tage zum Vergleich"), pytest.param(_wetter(np.full(96, 5.0)), id="gleiche Temperatur")])
def test_drift_ohne_temperaturbezug(wetter):
    assert set(raster._drift(_wandernd(-0.1), 20.0, wetter, STANDARD)) == {"drift_prozent"}


def test_keine_drift():
    """A comb with a quartz, and one that is never seen for six hours at a time (three hours without it are bridged)."""
    assert raster._drift(_wandernd(0.0), 20.0, _wetter(GRAD), STANDARD) == {"drift_prozent": 0.0}
    alle = _wandernd(-0.1)
    assert raster._drift([x for h, x in enumerate(alle) if h % 9 < 5], 20.0, None, STANDARD) == {}
    assert raster._drift([x for h, x in enumerate(alle) if h % 3 == 0], 20.0, None, STANDARD) != {}


def test_wandernder_kamm_im_merkmal():
    """0.4 % in eight hours: no fixed lines, but those of each day for the diagrams, and a sentence."""
    def merkmal(weite, **weiteres):
        f, = _pruefe(_spektren(3.3e6, 3.9e6, _kamm(20e3, 3.307e6, db=8, breite=1.5e3, lage=lambda i: 1 + weite * i / 48), n=48), **weiteres)
        return f
    f = merkmal(-0.004)
    kz = f.kennzahlen
    assert kz["drift_prozent"] == pytest.approx(0.35, abs=0.06) and kz["messungen"] == 48 and len(f.spans) == 1
    assert "Abstand wandert um bis zu 0," in f.text and f.text.endswith("%, vermutlich freilaufender Schaltregler")
    assert not kz.keys() & {"linien_mhz", "bezugslinie_khz", "quelle"}
    tag = kz["je_tag"]["2026-12-14"]
    assert tag["stunden"] == 8 and 6 <= tag["linien_stunde"] < 14 and len(tag["linien_mhz"]) >= 25
    abstaende = np.diff(tag["linien_mhz"]) / 0.02
    assert np.allclose(abstaende, np.round(abstaende), atol=0.05) and tag["abstand_khz"] == pytest.approx(19.96, abs=0.04)
    fest = merkmal(0.0)
    assert "wandert" not in fest.text and len(fest.kennzahlen["linien_mhz"]) == 30 and "bezugslinie_khz" in fest.kennzahlen
    assert fest.kennzahlen["je_tag"]["2026-12-14"].keys() == {"stunden", "abstand_khz", "anhebung_db"}


def test_keine_feste_lage_auch_wenn_der_kamm_erst_spaeter_wandert():
    """The lines of the first four hours alone would give a reference line, and with it marks and a source that do not hold."""
    f, = _pruefe(_spektren(2.0e6, 2.9e6, _kamm(20e3, 2.007e6, db=8, breite=1.5e3, lage=lambda i: 1 - 0.004 * max(0, i - 24) / 24), n=48))
    assert f.kennzahlen["drift_prozent"] >= 0.3 and not f.kennzahlen.keys() & {"linien_mhz", "bezugslinie_khz", "quelle"}


@pytest.mark.parametrize("rho, satz", [
    (-0.85, "Abstand wandert um bis zu 0,3 % und folgt der Außentemperatur (Rangkorrelation −0,85), vermutlich freilaufender Schaltregler im Freien"),
    (0.79, "Abstand wandert um bis zu 0,3 %, vermutlich freilaufender Schaltregler")])
def test_satz_zur_drift(rho, satz):
    from enams import texte
    assert texte._drift({"drift_prozent": 0.31, "temperatur_korrelation": rho}, STANDARD) == satz
    assert texte._drift({"drift_prozent": 0.19, "temperatur_korrelation": rho}, STANDARD) == texte._drift({}, STANDARD) == ""


# ---------- position, source and relevance ----------

def test_bezugslinie_und_ethernet(cfg):
    """The finding names the absolute position. Only a comb on odd multiples of 15.266 kHz matches 100 Mbit Ethernet, the same spacing at
    another position does not."""
    from enams.pruefansicht.ansichten import ansicht
    b = ETHERNET
    for versatz, passt in ((0.0, True), (8e3, False)):
        sp = _spektren(27.9e6, 29.8e6, _kamm(2 * b, 1833 * b + versatz, bis=29.75e6))
        f, = _pruefe(sp, cfg={"raster": cfg["raster"], "bands_khz": cfg["bands_khz"]})
        kz = f.kennzahlen
        assert kz["abstand_genau_khz"] == pytest.approx(2 * b / 1e3, abs=0.005)
        platz = (kz["bezugslinie_khz"] * 1e3 - versatz - b) / (2 * b)
        assert abs(platz - round(platz)) * 2 * b < 300 and kz["bezugslinie_streuung_khz"] < 0.3
        assert ("quelle" in kz) is passt and ("passt zu 100-Mbit-Ethernet" in f.text) is passt
        f.bereiche = [{"band": "10 m", "von_mhz": 28.0, "bis_mhz": 28.6}]          # wider windows get no markers (MAX_MARKEN)
        fenster, _ = ansicht(f, cfg["review"])
        marken = np.concatenate([w.marken_hz for w in fenster])                      # markers of the review view on the real lines
        platz = (marken - versatz - b) / (2 * b)
        assert marken.size and (np.abs(platz - np.round(platz)) * 2 * b < 500).all()


def test_bezugslinie_nur_bei_festem_raster():
    """Random lines give neither a reference line nor a source."""
    zufall = np.sort(np.random.default_rng(1).uniform(20e6, 30e6, 60))
    assert raster.bezugslinie(zufall, 30.53e3, STANDARD) is None
    quelle = {"name": "x", "spacing_khz": 30.53249, "offset_khz": 15.266243, "tolerance_khz": 0.5, "tolerance_ppm": 60.0}
    assert raster.bekannte_quelle(zufall, [quelle], STANDARD) is None


def test_kamm_ueber_schmales_band():
    """A comb with 61 kHz from 12.6 to 15.4 MHz has only 6 lines on 20 m, too few there, but enough in the window around it. The finding
    names the band and the part of the range in it."""
    baender = {"20 m": [14000.0, 14350.0], "15 m": [21000.0, 21450.0]}
    kamm, cfg = _kamm(61.035e3, 12.6e6, bis=15.4e6), {"raster": {}, "bands_khz": baender}
    f, = _pruefe(_spektren(12.5e6, 15.5e6, kamm), cfg=cfg)
    assert f.schwere == "warnung" and f.relevant is True and f.kennzahlen["baender"] == {"20 m": 2}
    assert f.bereiche == [{"band": "20 m", "von_mhz": 14.0, "bis_mhz": 14.35}] and "Amateurfunkbänder 20 m" in f.text
    assert len(f.kennzahlen["linien_mhz"]) == 6
    assert _pruefe(_spektren(14.0e6, 14.35e6, kamm), cfg=cfg) == []


def test_ausserhalb_der_amateurfunkbaender():
    """Not relevant: info, no pattern."""
    from enams.stoerbilder import ist_stoerer
    f, = _pruefe(_spektren(15.5e6, 17.5e6, _kamm(40e3, 15.6e6)), cfg={"raster": {}, "bands_khz": {"20 m": [14000.0, 14350.0]}})
    assert f.schwere == "info" and f.relevant is False and f.kennzahlen["baender"] == {} and f.bereiche == []
    assert "außerhalb der Amateurfunkbänder, nicht relevant" in f.text and "linien_mhz" not in f.kennzahlen
    katalog = {"RASTERSTOERER": SimpleNamespace(art="stoerer")}
    assert not ist_stoerer(f, katalog)
    f.relevant = True
    assert ist_stoerer(f, katalog)


# ---------- cache ----------

def test_linien_des_tages_aus_der_stunde_mit_den_meisten():
    def treffer(stunde, *mhz):
        return "unbekannt", [], {"stunde": f"2026-12-14T{stunde:02}:00:00+00:00", "linien_hz": [x * 1e6 for x in mhz], "anhebung_db": 5.0}
    g = [treffer(6, 3.6), treffer(7, 3.61, 3.63), treffer(7, 3.65, 7.1), treffer(8, 3.62, 3.64)]
    tag = {"stunden": 3, "anhebung_db": 5.0, "linien_stunde": 7, "linien_mhz": [3.61, 3.63, 3.65]}
    assert raster._je_tag(g, {}, [(3.5e6, 3.8e6)]) == {"2026-12-14": tag}


def test_betroffene_baender_brauchen_einen_anteil_der_stunden():
    """Two hours are enough for a short comb; a long one has some wrong lines, so a band needs 5 % of its hours."""
    baender = {"80 m": [3500, 3800], "40 m": [7000, 7200]}
    def treffer(stunden, falsch):
        return [("unbekannt", [], {"stunde": str(h), "linien_hz": [3.6e6] + [7.1e6] * (h < falsch)}) for h in range(stunden)]
    assert raster._amateurfunk(treffer(40, 2), baender, STANDARD) == {"80 m": 40, "40 m": 2}
    assert raster._amateurfunk(treffer(41, 2), baender, STANDARD) == {"80 m": 41}
    assert raster._amateurfunk(treffer(5, 1), baender, STANDARD) == {"80 m": 5}


def test_doppellinien_zweier_takte():
    """Two devices of the same type have slightly different clocks (DR4W: 42 ppm, 1.2 kHz at 28 MHz). The lines keep their place, none
    lies between the two."""
    erste = 28.0e6
    f, = _pruefe(_spektren(28.0e6, 29.7e6, _kamm(61.066e3, erste + 30e3), _kamm(61.066e3, erste + 31.2e3, db=14)))
    orte = np.array([x for _, _, e in raster.tagestreffer(_spektren(28.0e6, 29.7e6, _kamm(61.066e3, erste + 30e3),
                    _kamm(61.066e3, erste + 31.2e3, db=14)), STANDARD, []) for x in e["linien_hz"]])
    lage = (orte - erste - 30e3) % 61.066e3
    assert f.kennzahlen["abstand_khz"] == pytest.approx(61.07, abs=0.05)
    assert np.all((np.abs(lage) < 400) | (np.abs(lage - 1.2e3) < 400) | (lage > 61.066e3 - 400))
    e = np.zeros(100)
    e[[44, 45, 49, 50, 51, 55, 56]] = 4, 9, 5, 10, 6, 9, 4                                             # its place is its own peak, not between two
    assert raster._liniendaten(e, np.array([50.0]), 7)[0] == pytest.approx([50.05], abs=0.05)
    kamm = {"abstand_khz": 61.066, "linien_hz": [erste + 30e3]}
    assert raster.auf_kamm([erste + 31.2e3, erste + 32.5e3], kamm).tolist() == [True, False]


def test_treffer_im_zwischenspeicher():
    import json
    treffer = raster.tagestreffer(_spektren(3.5e6, 3.8e6, _kamm(20e3, 3.507e6)), STANDARD, [])
    assert treffer and raster._aus_speicher(json.loads(json.dumps(raster._speicher_inhalt(treffer)))) == treffer


# ---------- real data ----------

@pytest.mark.testdaten
def test_160m_breiter_kamm(tageszip):
    """160 m, 2026-11-29: comb with about 15.97 kHz and wide lines from 10:50 to 12:50 UTC."""
    f = [x for x in _pruefe(tageszip("2026-11-29", "RMS", [(1.81e6, 2.0e6)])) if abs(x.kennzahlen["abstand_khz"] - 15.97) < 0.2]
    assert len(f) == 1 and f[0].kennzahlen["breite_khz"] >= 2
    (a, b), = f[0].spans
    assert abs(a - dt.datetime(2026, 11, 29, 10, 50, tzinfo=UTC)) <= SCHRITT and abs(b - dt.datetime(2026, 11, 29, 12, 50, tzinfo=UTC)) <= SCHRITT


@pytest.mark.testdaten
def test_mittelwelle_9khz(tageszip):
    """European medium wave: 9.000 kHz at night, hardly any station at noon."""
    sp = tageszip("2026-11-30", "RMS", [(0.45e6, 1.75e6)])
    bekannte = [{"name": "Rundfunk Mittelwelle", "spacing_khz": 9.0, "offset_khz": 0.0, "from_khz": 522, "to_khz": 1611}]
    def stunde(h, bekannte):
        return [(s, e) for s, _, e in raster.tagestreffer(sp, STANDARD, bekannte) if e["stunde"][11:13] == h]
    ohne = max((e for _, e in stunde("00", [])), key=lambda e: len(e["linien_hz"]))            # searched without prior knowledge
    assert ohne["abstand_khz"] == pytest.approx(9.0, abs=0.005) and len(ohne["linien_hz"]) >= 30
    assert ("bekannt:Rundfunk Mittelwelle" in [s for s, _ in stunde("00", bekannte)]) and not [s for s, _ in stunde("12", bekannte) if s != "unbekannt"]
    assert not [e for s, e in stunde("00", bekannte) if s == "unbekannt" and abs(e["abstand_khz"] / 9 - round(e["abstand_khz"] / 9)) < 0.01]
