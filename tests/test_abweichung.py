"""Deviation from the usual level per band and quarter of the day (section 3 of the report, architecture 7b): an overview without findings."""
import datetime as dt
import numpy as np
import pytest
from enams.bericht import erzeugen
from enams.bericht.kennzahlen import abweichung_vom_ueblichen
from enams.modell import Spektren

UTC, SCHRITT, JE_TAG = dt.timezone.utc, dt.timedelta(minutes=10), 144
T0 = dt.datetime(2026, 12, 14, tzinfo=UTC)
F = {"80 m": np.arange(3.5e6, 3.8e6, 3e3), "40 m": np.arange(7.0e6, 7.2e6, 2e3)}
CFG = {"bands_khz": {"80 m": [3500, 3797], "40 m": [7000, 7198]}}


def _pegel(tage: int) -> np.ndarray:
    """Level per day and measurement: 10 dB(µV/m) with a daily pattern of 6 dB and different noise every day."""
    return 10 + 6 * np.cos(np.arange(JE_TAG) / JE_TAG * 2 * np.pi) + np.random.default_rng(1).normal(0, 0.3, (tage, JE_TAG))


def _spektren(pegel: np.ndarray, band: str = "80 m") -> list[Spektren]:
    """One spectrum per day, all frequencies with the level of the measurement; a NaN is a time without a measurement."""
    out = []
    for d, zeile in enumerate(pegel):
        j = np.flatnonzero(np.isfinite(zeile))
        out.append(Spektren(999, "RMS", F[band], [T0 + dt.timedelta(days=d) + i * SCHRITT for i in j.tolist()],
                            np.tile(zeile[j], (F[band].size, 1)), 305.173, "test"))
    return out


def _werte(spektren: list, ausgeschlossen=frozenset(), band: str = "80 m") -> np.ndarray:
    """Days x quarters, NaN = no value."""
    return np.array(list(abweichung_vom_ueblichen(spektren, CFG, 10, ausgeschlossen)[band].values()), float)


# ---------- calculation ----------

def test_erhoehung_faellt_auf_und_der_tagesgang_nicht():
    pegel = _pegel(7)
    pegel[2, 36:108] += 2.5                                          # 06:00 to 18:00
    pegel[5, 108:] -= 12
    w = _werte(_spektren(pegel))
    soll = np.zeros((7, 4))
    soll[2, 1:3], soll[5, 3] = 2.5, -12
    assert np.allclose(w, soll, atol=0.3)


def test_ergebnis_je_band_und_tag():
    d = abweichung_vom_ueblichen(_spektren(_pegel(5)) + _spektren(_pegel(5) + 7, "40 m"), CFG, 10, set())
    assert list(d) == ["80 m", "40 m"] and list(d["40 m"]) == [f"2026-12-{x}" for x in range(14, 19)]
    assert all(len(v) == 4 and all(isinstance(x, float) and round(x, 1) == x for x in v) for v in d["40 m"].values())


@pytest.mark.parametrize("anteil, erwartet", [pytest.param(0.7, 0.0, id="Contest"), pytest.param(1.0, 20.0, id="Rauschen")])
def test_funkverkehr_zaehlt_kaum(anteil, erwartet):
    """Stations on 70 % of the frequencies raise the median of the band, but not its floor; noise raises all frequencies."""
    spektren = _spektren(_pegel(7))
    spektren[4].werte_dbuvm[:round(anteil * F["80 m"].size), 36:72] += 20
    assert _werte(spektren)[4, 1] == pytest.approx(erwartet, abs=0.3)


def test_braucht_fuenf_tage_zur_selben_uhrzeit():
    assert abweichung_vom_ueblichen(_spektren(_pegel(4)), CFG, 10, set()) == {}
    pegel = _pegel(5)
    assert np.isfinite(_werte(_spektren(pegel))).all()
    pegel[3, 40:72] = np.nan                                         # 06:40 to 12:00: only 40 min left at five days
    w = _werte(_spektren(pegel))
    assert np.isnan(w[:, 1]).all() and np.isfinite(w[:, [0, 2, 3]]).all()


@pytest.mark.parametrize("gemessen, da", [(11, False), (12, True)])
def test_viertel_braucht_zwei_stunden(gemessen, da):
    pegel = _pegel(7)
    pegel[6, 108 + gemessen:] = np.nan
    w = _werte(_spektren(pegel))
    assert np.isfinite(w[6, 3]) == da and np.isfinite(np.delete(w.ravel(), 27)).all()


def test_ungueltige_und_maskierte_messungen_zaehlen_nicht():
    """Findings of severity „fehler“ and own radio operation (excluded), and measurements that are masked for the helpers (NaN)."""
    pegel = _pegel(7)
    pegel[1, :30] -= 40
    aus = {T0 + dt.timedelta(days=1) + i * SCHRITT for i in range(30)}
    assert _werte(_spektren(pegel))[1, 0] < -30
    assert np.isnan(_werte(_spektren(pegel), aus)[1, 0])
    maskiert = _spektren(pegel)
    maskiert[1].werte_dbuvm[:, :30] = np.nan
    assert np.isnan(_werte(maskiert)[1, 0]) and np.isfinite(_werte(maskiert)[1, 1:]).all()


def test_ohne_gueltige_messung_kein_band():
    leer = _spektren(np.full((6, JE_TAG), 5.0), "40 m")
    for sp in leer:
        sp.werte_dbuvm[:] = np.nan
    assert list(abweichung_vom_ueblichen(_spektren(_pegel(6)) + leer, CFG, 10, set())) == ["80 m"]


def test_anderes_messraster():
    """5 min: 288 measurements per day, two hours are 24 of them."""
    zeiten = [T0 + i * dt.timedelta(minutes=5) for i in range(6 * 288 - 72 + 23)]
    sp = Spektren(999, "RMS", F["80 m"], zeiten, np.full((F["80 m"].size, len(zeiten)), 3.0), 305.173, "test")
    d = list(abweichung_vom_ueblichen([sp], CFG, 5, set())["80 m"].values())
    assert d == [[0.0] * 4] * 5 + [[0.0] * 3 + [None]]


# ---------- table of the report ----------

def _tabellen(werte: list, band="80 m", tage=1):
    alle = [T0.date() + dt.timedelta(days=i) for i in range(tage)]
    return erzeugen._abweichung_tabellen({band: {alle[0].isoformat(): werte}}, ["80 m"], alle)


@pytest.mark.parametrize("wert, text, klasse", [
    (0.9, "", ""), (1.0, "1", "hoch-1"), (1.4, "1", "hoch-1"), (1.6, "2", "hoch-2"), (2.5, "2", "hoch-2"), (2.6, "3", "hoch-3"), (17.2, "17", "hoch-3"),
    (-0.9, "", ""), (-1.0, "−1", "tief"), (-13.7, "−14", "tief"), (None, "", "leer")])
def test_feld_der_tabelle(wert, text, klasse):
    """The colour belongs to the number that is shown; a level below the usual one has a minus sign and no filling."""
    f = _tabellen([wert, 0.0, 0.0, 0.0])[0]["zeilen"][0]["zellen"][0]
    assert (f["text"], f["klasse"]) == (text, klasse)


def test_titel_der_felder():
    a, b, c, d = _tabellen([2.54, -3.0, None, 0.0])[0]["zeilen"][0]["zellen"]
    assert a["titel"] == "80 m, 14.12., 00–06 Uhr: +2,5 dB" and b["titel"] == "80 m, 14.12., 06–12 Uhr: −3,0 dB"
    assert c["titel"] == "80 m, 14.12., 12–18 Uhr: zu wenige Messungen" and d["titel"] == "80 m, 14.12., 18–24 Uhr: 0,0 dB"


def test_je_tabelle_vierzehn_tage():
    t = _tabellen([1.0] * 4, tage=16)
    assert [len(x["tage"]) for x in t] == [14, 2] and t[1]["tage"] == [("Mo", "28.12."), ("Di", "29.12.")]
    assert [len(x["zeilen"][0]["zellen"]) for x in t] == [56, 8]
    assert {f["klasse"] for f in t[1]["zeilen"][0]["zellen"]} == {"leer"}          # days without data, bands without a value
    assert {f["klasse"] for f in _tabellen([1.0] * 4, band="40 m")[0]["zeilen"][0]["zellen"]} == {"leer"}
    assert erzeugen._abweichung_tabellen({}, ["80 m"], [T0.date()]) == []
