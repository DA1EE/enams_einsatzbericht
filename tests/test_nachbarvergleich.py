"""Helper aenderung 0.4.0: noise beside the band as evidence for a broadband source, periods only at a real maximum of the
autocorrelation, pairing of edges limited to one gapless section and max_duration_h, gradual return at an open edge."""
import datetime as dt
import json
from pathlib import Path
import numpy as np
import pytest
from enams.erkenner import Kontext
from enams import tagesauszug
from enams.helfer import aenderung
from enams.modell import Spektren

UTC = dt.timezone.utc
BIN = 305.173
T0 = dt.datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
B80, B40 = (3.5e6, 3.8e6), (7.0e6, 7.2e6)
RECHTECK = [0.0] * 8 + [8.0] * 6 + [0.0] * 8


def _voll(lo, hi, im_band, daneben, t0=T0, seed=1):
    """Spectrum around the band lo–hi: noise with one level per measurement within the band and one beside it."""
    f = np.arange(lo - 400e3, hi + 400e3, BIN)
    w = np.random.default_rng(seed).normal(0, 1, (f.size, len(im_band)))
    b = (f >= lo) & (f <= hi)
    w[b] += np.asarray(im_band)
    w[~b] += np.asarray(daneben)
    return Spektren(999, "RMS", f, [t0 + dt.timedelta(minutes=10 * i) for i in range(len(im_band))], w, BIN, "test")


def _pruefe(teile, mit_nachbarn=True, cfg=None):
    """teile: [(full spectrum, band)]"""
    cfg = cfg or {}
    return aenderung.pruefe(Kontext(cfg=cfg, tage=[T0.date()], raster_min=10, spektren=[sp.band(*b) for sp, b in teile],
                                    nachbarn=[tagesauszug.nachbarpegel(sp, [b], cfg) for sp, b in teile] if mit_nachbarn else []))


def test_signale_im_band_sind_kein_breitbandstoerer():
    """The band fills with radio signals, the noise beside it stays: no finding; without data beside the band as before."""
    sp = _voll(*B80, RECHTECK, [0.0] * 22)
    assert _pruefe([(sp, B80)]) == []
    f, = _pruefe([(sp, B80)], mit_nachbarn=False)
    assert "daneben_db" not in f.kennzahlen["bereiche"][0]


def test_breitbandstoerer_hebt_auch_das_rauschen_daneben():
    f, = _pruefe([(_voll(*B80, RECHTECK, [x / 2 for x in RECHTECK]), B80)])
    b, = f.kennzahlen["bereiche"]
    assert b["anstieg_db"] == pytest.approx(8, abs=0.3) and b["daneben_db"] == pytest.approx(4, abs=0.3)


def test_schwelle_ist_einstellbar():
    teile = [(_voll(*B80, RECHTECK, [x / 2 for x in RECHTECK]), B80)]
    assert _pruefe(teile, cfg={"aenderung": {"beside_min_fraction": 0.6}}) == []


def test_ein_bestaetigter_bereich_genuegt_bei_gleichen_schaltzeiten():
    f, = _pruefe([(_voll(*B80, RECHTECK, RECHTECK), B80), (_voll(*B40, RECHTECK, [0.0] * 22, seed=2), B40)])
    assert [b["von_mhz"] for b in f.kennzahlen["bereiche"]] == [3.5, 7.0]


def test_nachbarpegel_robust_gegen_sender_und_fehlende_seite():
    sp = _voll(*B80, [0.0] * 4, [5.0] * 4)
    f = sp.frequenzen_hz
    sp.werte_dbuvm[(f > 3.85e6) & (f < 3.90e6)] += 40                       # strong wide transmitter above the band
    sp.werte_dbuvm[:, 2] = np.nan                                           # masked measurement (own transmission)
    (reihe,) = tagesauszug.nachbarpegel(sp, [B80], {})["bereiche"].values()
    assert reihe.shape == (2, 4) and np.isnan(reihe[:, 2]).all()
    assert np.nanmax(np.abs(reihe - 5)) < 1.5
    nur_oben = sp.band(3.5e6, 4.2e6)
    (reihe,) = tagesauszug.nachbarpegel(nur_oben, [B80], {})["bereiche"].values()
    assert np.isnan(reihe[0]).all() and np.isfinite(reihe[1, 0])
    assert tagesauszug.nachbarpegel(sp, [B40], {})["bereiche"] == {}          # range outside the data


def test_nachbarreihe_ordnet_nach_messzeit():
    """Days in any order, one measurement without a value beside the band: each value at its own time, NaN where none exists."""
    tage = [_voll(*B80, [0.0] * 3, [x] * 3, t0=T0 + dt.timedelta(days=d)) for d, x in ((1, 8.0), (0, 3.0))]
    nachbarn = [tagesauszug.nachbarpegel(sp, [B80], {}) for sp in tage]
    f = tage[0].band(*B80).frequenzen_hz
    zeiten = [*tage[1].zeiten_utc, T0 + dt.timedelta(hours=6), *tage[0].zeiten_utc]
    reihe = tagesauszug.nachbarreihe(nachbarn, f[0], f[-1], zeiten)
    assert np.isnan(reihe[:, 3]).all() and np.allclose(np.delete(reihe, 3, axis=1), [[3.0] * 3 + [8.0] * 3] * 2, atol=1.0)
    assert tagesauszug.nachbarreihe(nachbarn, *B40, zeiten) is None


def test_periode_nur_an_einem_echten_maximum():
    """A smooth spectrum has a high autocorrelation at small lags; this falling edge is no comb."""
    rng, f = np.random.default_rng(5), 3.5e6 + BIN * np.arange(984)
    glatt = np.convolve(rng.normal(0, 1, f.size + 40), np.ones(41) / 41, "valid") * 8
    assert aenderung.periode(f, glatt, BIN, aenderung.STANDARD) is None
    kamm = rng.normal(0, 1, f.size) + 6 * (np.abs((f - f[0]) % 4500 - 2250) > 1550)
    lage, r = aenderung.periode(f, kamm, BIN, aenderung.STANDARD)
    assert lage == pytest.approx(4.5, abs=0.2) and r >= 0.4


def _reihe(pegel, t0=T0, seed=7):
    return _voll(*B80, pegel, pegel, t0=t0, seed=seed)


def test_abfall_nach_datenluecke_verdeckt_kein_offenes_ereignis():
    """2026-12-06, 80 m: the matching fall 54 h later behind a data gap belongs to another event."""
    spaeter = _reihe([8.0] * 6 + [0.0] * 8, t0=T0 + dt.timedelta(hours=54), seed=8)
    offen = [f for f in _pruefe([(_reihe([0.0] * 10 + [8.0] * 10), B80), (spaeter, B80)]) if f.kennzahlen.get("ende_offen")]
    assert len(offen) == 1 and offen[0].kennzahlen["ende_grund"] == "datenluecke"
    assert offen[0].spans == [(T0 + dt.timedelta(minutes=100), T0 + dt.timedelta(minutes=200))]


@pytest.mark.parametrize("stunden, offen", [(40, 1), (4, 0)])
def test_einbruch_regel_wirkt_nur_innerhalb_der_hoechstdauer(stunden, offen):
    """A fall from the same level hours before the rise means a dip; days before it says nothing about the rise."""
    pegel = list(np.linspace(0, 8, 60)) + [8.0] * 6 + [0.0] * (6 * stunden) + [8.0] * 12
    f = [x for x in _pruefe([(_reihe(pegel), B80)]) if x.kennzahlen.get("ende_offen")]
    assert len(f) == offen


def test_parameter_stehen_in_der_konfiguration():
    """config.default.json names every parameter of the comparison, so that the report's log contains them."""
    cfg = json.loads((Path(__file__).resolve().parent.parent / "config.default.json").read_text(encoding="utf-8"))
    for name in ("beside_min_fraction", "beside_gap_khz", "beside_width_khz", "beside_block_khz", "min_period_prominence"):
        assert cfg["aenderung"][name] == aenderung.STANDARD[name]


ABENDS = [0.0] * 10 + [6.0] * 40 + [5.0, 4.0, 3.5, 2.5, 1.5, 0.5, 0.0, 0.0]     # like 2026-11-13, 80 m: back before the data end


def test_allmaehlicher_rueckgang_ist_kein_offenes_ende():
    f, = _pruefe([(_reihe(ABENDS), B80)])
    assert f.kennzahlen["ende_allmaehlich"] and "ende_offen" not in f.kennzahlen
    assert f.spans == [(T0 + dt.timedelta(minutes=100), T0 + dt.timedelta(minutes=530))]
    assert "geht danach allmählich zurück" in f.text and "nicht beobachtet" not in f.text


def test_allmaehlicher_anstieg_ist_kein_offener_beginn():
    f, = _pruefe([(_reihe(ABENDS[::-1]), B80)])
    assert f.kennzahlen["beginn_allmaehlich"] and "beginn_offen" not in f.kennzahlen
    assert f.spans == [(T0 + dt.timedelta(minutes=50), T0 + dt.timedelta(minutes=480))]
    assert "Pegel steigt allmählich an und fällt danach schlagartig" in f.text


@pytest.mark.parametrize("ende", [[6.0, 6.0, 1.0, 6.0], [5.0, 4.2, 3.4, 2.6, 2.0]])
def test_einzelne_niedrige_messungen_am_rand_lassen_das_ende_offen(ende):
    """A single low value or fewer than min_measurements at the edge do not prove a return."""
    f, = _pruefe([(_reihe([0.0] * 10 + [6.0] * 30 + ende), B80)])
    assert f.kennzahlen["ende_offen"] and "ende_allmaehlich" not in f.kennzahlen
