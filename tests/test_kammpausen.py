"""Pauses of a comb (raster): when its known lines are missing in the amateur bands, a second device of the same type with lines
elsewhere does not bridge the time. No pause is a time in which the lines are still there and only the search does not recognise the comb,
nor a time without evaluation."""
import datetime as dt
import numpy as np
import pytest
from enams.erkenner import Kontext
from enams.helfer import raster
from enams.linienhoehe import linienhoehen
from enams.modell import Spektren

UTC, BIN = dt.timezone.utc, 305.173
T0, SCHRITT = dt.datetime(2026, 12, 27, 10, tzinfo=UTC), dt.timedelta(minutes=10)
BEREICHE = ((21.0e6, 21.4e6), (21.6e6, 22.0e6), (22.2e6, 22.8e6))                  # two amateur bands, the third range is outside
PAUSE = range(12, 18)                                                              # 12:00 to 13:00


def _t(i):
    return T0 + i * SCHRITT


def _kontext(hoehe, gesperrt=(), n=30):
    """Comb with lines every 30.533 kHz in all three ranges; hoehe(range, measurement) -> height in dB, and offset of the lines in Hz."""
    spektren = []
    for b, (lo, hi) in enumerate(BEREICHE):
        f = np.arange(lo, hi, BIN)
        werte = np.random.default_rng(b).normal(0, 1.5, (f.size, n))
        for i in range(n):
            db, versatz = hoehe(b, i)
            linien = np.arange(21.01e6, 22.8e6, 30.533e3) + versatz
            for x in linien[(linien >= lo) & (linien < hi)]:
                werte[np.argmin(np.abs(f - x)), i] += db
        werte[:, list(gesperrt)] = np.nan
        spektren.append(Spektren(999, "RMS", f, [_t(i) for i in range(n)], werte, BIN, "test"))
    return Kontext(cfg={"raster": {}, "bands_khz": {"A": [21000, 21400], "B": [21600, 22000]}}, tage=[T0.date()], raster_min=10,
                   spektren=spektren, vorhanden={_t(i) for i in range(n)}, gesperrt={_t(i) for i in gesperrt})


def test_hoehe_ueber_der_umgebung():
    """Highest value within two bins, minus the median around; own radio operation has no height."""
    werte = np.full((200, 2), 10.0)
    werte[[52, 120, 199], 0] = 22, 15, 18                                          # lines, one at the edge of the range
    werte[:, 1] = np.nan
    f = 7e6 + BIN * np.arange(200)
    h = linienhoehen(f, werte, f[[50, 53, 55, 120, 198]])
    assert h[:, 0].tolist() == [12, 12, 0, 5, 8] and np.isnan(h[:, 1]).all()


@pytest.mark.parametrize("im_band", [pytest.param(0, id="nur außerhalb"), pytest.param(5, id="auch in einem der Bänder")])
def test_zweites_geraet_ueberbrueckt_keine_pause(monkeypatch, im_band):
    """DR4W, 2026-12-27: the comb was off from 12:50 to 14:30, only weak lines remained, nearly all of them outside the amateur bands."""
    k = _kontext(lambda b, i: ((0, im_band, 15)[b] if i in PAUSE else 15, 0))
    f, = raster.pruefe(k)
    assert f.spans == [(_t(0), _t(12)), (_t(18), _t(30))] and f.kennzahlen["messungen"] == 24
    monkeypatch.setattr(raster, "PAUSE_BAENDER", 3)                                # without the rule: one time range
    f, = raster.pruefe(k)
    assert f.spans == [(_t(0), _t(30))] and f.kennzahlen["messungen"] == 30


def _nur_ausserhalb(monkeypatch, messungen):
    """The search finds only the lines outside the amateur bands in these measurements."""
    alle, dort = raster._alle_treffer, {_t(i) for i in messungen}
    monkeypatch.setattr(raster, "_alle_treffer", lambda *a: [
        (s, [t for t in zeiten if t not in dort or e["linien_hz"][0] > 22.1e6], e) for s, zeiten, e in alle(*a)])


@pytest.mark.parametrize("hoehe", [
    pytest.param(lambda i: 5, id="ein Drittel der Höhe"),
    pytest.param(lambda i: 15 if i == 14 else 0, id="dazwischen eine Messung mit Linien")])
def test_was_eine_pause_ist(monkeypatch, hoehe):
    _nur_ausserhalb(monkeypatch, PAUSE)
    f, = raster.pruefe(_kontext(lambda b, i: (hoehe(i) if b < 2 and i in PAUSE else 15, 0)))
    assert f.spans == [(_t(0), _t(12)), (_t(18), _t(30))] and f.kennzahlen["messungen"] == 24


@pytest.mark.parametrize("hoehe, treffer_im_band", [
    pytest.param(lambda b, i: (0 if b == 0 and i in PAUSE else 15, 0), False, id="nur ein Band"),
    pytest.param(lambda b, i: (0 if b < 2 and i in PAUSE[:2] else 15, 0), False, id="nur zwei Messungen"),
    pytest.param(lambda b, i: (9 if b < 2 and i in PAUSE else 15, 0), False, id="mehr als die halbe Höhe"),
    pytest.param(lambda b, i: (15, 4e3 if i in PAUSE else 0), True, id="Drift")])   # nothing at the known frequencies, lines in the bands
def test_was_keine_pause_ist(monkeypatch, hoehe, treffer_im_band):
    if not treffer_im_band:                                                        # then only the height of the known lines decides
        _nur_ausserhalb(monkeypatch, PAUSE)
    f, = raster.pruefe(_kontext(hoehe))
    assert f.spans == [(_t(0), _t(30))] and f.kennzahlen["messungen"] == 30


@pytest.mark.parametrize("wieder_ab, spans", [(18, [(0, 30)]), (20, [(0, 30)]), (21, [(0, 12), (21, 30)])])
def test_eigener_funkbetrieb_ist_keine_pause(wieder_ab, spans):
    """Before and after it, with at most two missing measurements, the comb counts as active. The finding names the time without evaluation."""
    f, = raster.pruefe(_kontext(lambda b, i: (0 if 12 <= i < wieder_ab else 15, 0), gesperrt=PAUSE))
    assert f.spans == [(_t(a), _t(b)) for a, b in spans]
    assert f.nicht_ausgewertet == ([(_t(12), _t(18))] if len(spans) == 1 else [])
    assert f.kennzahlen["messungen"] == 30 - (wieder_ab - 12)                       # the measurements in which the comb was found


def _nicht_erkannt(monkeypatch, messungen):
    """The search finds nothing in these measurements, as often with weak combs."""
    alle, ohne = raster._alle_treffer, {_t(i) for i in messungen}
    monkeypatch.setattr(raster, "_alle_treffer", lambda *a: [(s, frei, e) for s, zeiten, e in alle(*a) if (frei := [t for t in zeiten if t not in ohne])])


@pytest.mark.parametrize("hoehe, baender, aktiv", [
    pytest.param(lambda b, i: 15, None, True, id="Linien noch da"),
    pytest.param(lambda b, i: 9 if i in PAUSE else 15, None, True, id="mehr als die halbe Höhe"),
    pytest.param(lambda b, i: 0 if i in PAUSE[:2] else 15, None, True, id="zwei Messungen ohne Linien"),
    pytest.param(lambda b, i: 0 if i in PAUSE[:3] else 15, None, False, id="drei Messungen ohne Linien"),
    pytest.param(lambda b, i: 0 if b == 0 and i in PAUSE else 15, None, False, id="in einem Band weg"),
    pytest.param(lambda b, i: 15, {"A": [21000, 21060], "B": [21600, 21660]}, False, id="nur zwei Linien je Band")])
def test_linien_noch_da(monkeypatch, hoehe, baender, aktiv):
    """With 35 of 56 real combs, the lines were still there in at least 97 % of the measurements between their time ranges (up to 48 per week)."""
    _nicht_erkannt(monkeypatch, PAUSE)
    k = _kontext(lambda b, i: (hoehe(b, i), 0))
    k.cfg["bands_khz"] = baender or k.cfg["bands_khz"]
    f, = raster.pruefe(k)
    assert f.spans == ([(_t(0), _t(30))] if aktiv else [(_t(0), _t(12)), (_t(18), _t(30))])
    assert f.nicht_erkannt == ([(_t(12), _t(18))] if aktiv else []) and not f.nicht_ausgewertet
    assert (f.kennzahlen["messungen"], f.kennzahlen.get("messungen_nicht_erkannt")) == (24, 6 if aktiv else None)
    assert ("in 6 weiteren Messungen nicht erkannt, Linien aber sichtbar" in f.text) is aktiv


def test_linien_noch_da_neben_eigenem_funkbetrieb(monkeypatch):
    """Own radio operation from 12:00, after it the lines are there again, the comb is recognised only from 13:00 on."""
    _nicht_erkannt(monkeypatch, PAUSE)
    f, = raster.pruefe(_kontext(lambda b, i: (15, 0), gesperrt=PAUSE[:3]))
    assert f.spans == [(_t(0), _t(30))] and f.nicht_ausgewertet == [(_t(12), _t(15))] and f.nicht_erkannt == [(_t(12), _t(18))]
    assert f.kennzahlen["messungen_nicht_erkannt"] == 3
