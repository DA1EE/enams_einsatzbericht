"""Helfer bloecke (Architektur 7i): breitbandige Aussendungen aus der Ferne und Rauschbuckel, an synthetischen Spektren mit bekanntem Inhalt.

The spectra cover one band and 460 kHz beside it, so that the extracts of a day (tagesauszug) see the same as with a day file.
"""
import datetime as dt
from dataclasses import replace
import numpy as np
import pandas as pd
import pytest
from conftest import WURZEL
from enams import tagesauszug
from enams.bericht import daten as daten_mod
from enams.bericht.kontext import aus_daten
from enams.helfer import aenderung, bloecke, linien, raster
from enams.merkmale import nummerieren
from enams.modell import Spektren
from enams.stoerbilder import begruendung, bewerte, bilde
from enams.wissen import lade_katalog

UTC = dt.timezone.utc
TAG = dt.date(2026, 12, 14)
T0 = dt.datetime.combine(TAG, dt.time(), UTC)
SCHRITT = dt.timedelta(minutes=10)
BIN = 305.17
RAND = 460e3
B80, B40, B30, B10 = (3.5e6, 3.8e6), (7.0e6, 7.2e6), (10.1e6, 10.15e6), (28.0e6, 28.2e6)
STANDORT = {"name": "Test", "lat": 49.9, "lon": 11.6, "land": "DE", "gerundet_grad": 0.1}


def zeit(tag, stunde, minute=0):
    return T0 + dt.timedelta(days=tag, hours=stunde, minutes=minute)


def spektren(band, tage, inhalt, seed=1, bin_hz=BIN):
    """One full spectrum per day around the band: noise of 0 dB with the scatter of real data. inhalt(f, w, zeiten) changes w (bins ×
    measurements of the day) in place. tage: list of days. A bin lies on the lower limit of the band."""
    n = round(RAND / bin_hz)
    rng, f = np.random.default_rng(seed), band[0] + bin_hz * np.arange(-n, round((band[1] - band[0]) / bin_hz) + n)
    out = []
    for tag in tage:
        zeiten = [dt.datetime.combine(tag, dt.time(), UTC) + i * SCHRITT for i in range(144)]
        w = rng.normal(0, 1.2, (f.size, 144))
        inhalt(f, w, zeiten)
        out.append(Spektren(999, "RMS", f, zeiten, w, bin_hz, "test"))
    return out


def anheben(w, f, zeiten, von_khz, bis_khz, db, beginn, ende):
    """Raise a frequency range by db in the measurements from beginn (inclusive) to ende."""
    m = np.array([beginn <= t < ende for t in zeiten])
    w[np.ix_((f >= von_khz * 1e3) & (f <= bis_khz * 1e3), m)] += db


def berichtsdaten(baender, cfg, gesperrt=frozenset()):
    """Like daten.lade from day files. baender: {name: (range in Hz, spectra per day)}, all of the same days."""
    voll = {n: [daten_mod.maskiert(sp, gesperrt) for sp in x] for n, (_, x) in baender.items()}
    grenzen, daten = {n: b for n, (b, _) in baender.items()}, [sp.zeiten_utc[0].date() for sp in next(iter(voll.values()))]
    auszug = [[(tagesauszug.tagesbloecke(sp, [grenzen[n]], cfg), tagesauszug.nachbarpegel(sp, [grenzen[n]], cfg),
                tagesauszug.rauschzellen(sp, [grenzen[n]])) for n, sp in zip(voll, je_tag)] for je_tag in zip(*voll.values())]

    def verbunden(teile):
        return {"zeiten": teile[0]["zeiten"], "bereiche": {b: x for t in teile for b, x in t["bereiche"].items()}}
    rms = [[sp.band(*b) for b, spektren_ in baender.values() for sp in spektren_[i:i + 1]] for i in range(len(daten))]
    return daten_mod.Berichtsdaten(
        station=999, tage=daten, zips={}, baender=grenzen, raster_min=10, gesperrt=set(gesperrt),
        vorhanden={t for sp in next(iter(voll.values())) for t in sp.zeiten_utc},
        rms={t: replace(s[0], frequenzen_hz=np.concatenate([x.frequenzen_hz for x in s]), werte_dbuvm=np.vstack([x.werte_dbuvm for x in s]))
             for t, s in zip(daten, rms)},
        dcf=pd.DataFrame(columns=["zeit", "traeger", "rauschen", "l152", "l275", "l915"]),
        bloecke={t: [b for x in a for b in x[0]] for t, a in zip(daten, auszug)},
        nachbarn={t: verbunden([x[1] for x in a]) for t, a in zip(daten, auszug)},
        zellen={t: verbunden([x[2] for x in a]) for t, a in zip(daten, auszug)})


def tage(n):
    return [TAG + dt.timedelta(days=d) for d in range(n)]


def pruefe(band, n_tage, inhalt, cfg, gesperrt=frozenset()):
    k = aus_daten(berichtsdaten({"Band": (band, spektren(band, tage(n_tage), inhalt))}, cfg, gesperrt), cfg, STANDORT)
    return bloecke.pruefe(k), k


# ---------- distant emissions ----------

def test_aussendung_ueber_mitternacht_mit_frequenzwechsel(cfg):
    """A block that changes its frequency is one emission: 22:00–23:30 at 6.99–7.01, until 01:00 at 7.02–7.045 MHz. A second one the
    next day; a missing measurement in between does not split it."""
    def inhalt(f, w, zeiten):
        anheben(w, f, zeiten, 6990, 7010, 25, zeit(0, 22), zeit(0, 23, 30))
        anheben(w, f, zeiten, 7020, 7045, 20, zeit(0, 23, 30), zeit(1, 1))
        anheben(w, f, zeiten, 7100, 7120, 15, zeit(1, 12), zeit(1, 12, 20))
        anheben(w, f, zeiten, 7100, 7120, 15, zeit(1, 12, 30), zeit(1, 12, 50))
    (f,), _ = pruefe(B40, 2, inhalt, cfg)
    assert f.kategorie == "BREITBANDIGE_AUSSENDUNG" and f.spans == [(zeit(0, 22), zeit(1, 1)), (zeit(1, 12), zeit(1, 12, 50))]
    assert [(b["von_mhz"], b["bis_mhz"]) for b in f.bereiche] == [pytest.approx(x, abs=0.0015) for x in ((6.99, 7.01), (7.02, 7.045), (7.1, 7.12))]
    kz = f.kennzahlen
    assert kz["band"] == "40 m" and kz["anteil_prozent"] == pytest.approx(100 * 22 / 288, abs=0.05)
    assert kz["hub_db"] == pytest.approx(20, abs=1.5) and kz["breite_khz"] == pytest.approx(21, abs=2)
    assert "in 7,6 % der Messungen" in f.text and f.text.endswith("kein Störer vor Ort")


def test_aussendung_ueber_mehr_als_den_halben_tag_neben_funkbetrieb(cfg):
    """20 December 2026 on 40 m: The same frequencies for 14 h of the day, radio traffic right beside, all day long. The usual level
    is that of the remaining hours, and the traffic belongs neither to the block nor hides it."""
    def inhalt(f, w, zeiten):
        _sprache(f, w, zeiten, 7036, 7050, range(144))
        anheben(w, f, zeiten, 7010, 7036, 25, zeit(0, 0), zeit(0, 6))
        anheben(w, f, zeiten, 7010, 7036, 25, zeit(0, 16), zeit(1, 0))
    (f,), _ = pruefe(B40, 1, inhalt, cfg)
    assert f.spans == [(zeit(0, 0), zeit(0, 6)), (zeit(0, 16), zeit(1, 0))]
    assert f.von_mhz == pytest.approx(7.01, abs=0.0015) and 7.034 <= f.bis_mhz <= 7.042


def _sprache(f, w, zeiten, von=7050, bis=7090, messungen=range(60, 72)):
    """Radio traffic: many narrow signals, as high in the mean, but uneven."""
    m = (f >= von * 1e3) & (f <= bis * 1e3)
    w[np.ix_(m, messungen)] += np.random.default_rng(3).normal(20, 9, (m.sum(), len(messungen)))


def _dauernd(f, w, zeiten):
    anheben(w, f, zeiten, 7050, 7080, 20, zeit(0, 0), zeit(0, 22))


def _linien(f, w, zeiten):
    """Comb of a switching power supply, on for two hours."""
    w[np.ix_(np.searchsorted(f, np.arange(6.9e6, 7.3e6, 4e3)), np.arange(60, 72))] += 25


@pytest.mark.parametrize("band, inhalt", [
    (B40, lambda f, w, t: anheben(w, f, t, 7050, 7055, 25, zeit(0, 10), zeit(0, 12))),               # narrow
    (B40, lambda f, w, t: anheben(w, f, t, 7050, 7080, 8, zeit(0, 10), zeit(0, 12))),                # low
    (B40, lambda f, w, t: anheben(w, f, t, 7050, 7080, 25, zeit(0, 10), zeit(0, 10, 20))),           # short
    (B40, lambda f, w, t: anheben(w, f, t, 7220, 7250, 25, zeit(0, 10), zeit(0, 12))),               # beside the band
    (B40, lambda f, w, t: anheben(w, f, t, 0, 9e6, 25, zeit(0, 10), zeit(0, 12))),                   # whole band: switched interferer
    (B80, lambda f, w, t: anheben(w, f, t, 3550, 3580, 25, zeit(0, 10), zeit(0, 12))),               # below start_khz
    (B40, _sprache), (B40, _dauernd), (B40, _linien)])
def test_keine_aussendung(cfg, band, inhalt):
    f, k = pruefe(band, 1, inhalt, cfg)
    assert [x for x in f if x.kategorie == "BREITBANDIGE_AUSSENDUNG"] == [] and k.aussendungen == {}
    assert ("BREITBANDIGE_AUSSENDUNG" in k.nicht_geprueft) == (band == B80)


def test_schwellen_sind_einstellbar(cfg):
    def inhalt(f, w, zeiten):
        anheben(w, f, zeiten, 7050, 7080, 8, zeit(0, 10), zeit(0, 10, 20))
    eigen = {**cfg, "bloecke": {**cfg["bloecke"], "min_height_db": 7.0, "min_measurements": 2}}
    assert [x.kategorie for x in pruefe(B40, 1, inhalt, eigen)[0]] == ["BREITBANDIGE_AUSSENDUNG"]
    eigen["bloecke"]["min_width_khz"] = 32.0
    assert pruefe(B40, 1, inhalt, eigen)[0] == []


def test_eigener_funkbetrieb_ist_keine_aussendung(cfg):
    """Masked measurements contain no block; the block after them counts as usual, and only judged measurements in the share."""
    def inhalt(f, w, zeiten):
        anheben(w, f, zeiten, 7050, 7080, 25, zeit(0, 10), zeit(0, 14))
    gesperrt = {zeit(0, 10) + i * SCHRITT for i in range(12)}
    (f,), _ = pruefe(B40, 1, inhalt, cfg, gesperrt=gesperrt)
    assert f.spans == [(zeit(0, 12), zeit(0, 14))] and f.kennzahlen["anteil_prozent"] == pytest.approx(100 * 12 / 132, abs=0.05)


def test_aussendung_ist_fuer_andere_helfer_ausgeblendet(cfg):
    """A block over most of the 30 m band raises its median by 20 dB. Without masking, the helper aenderung sees a switched interferer
    and discards it as radio traffic in the band; with it, there is nothing to see. The loaded data stay as they are."""
    def inhalt(f, w, zeiten):
        anheben(w, f, zeiten, 10100, 10134, 20, zeit(0, 12), zeit(0, 14))
    d = berichtsdaten({"30 m": (B30, spektren(B30, tage(1), inhalt))}, cfg)
    k = aus_daten(d, cfg, STANDORT)
    (sp,), (original,) = k.spektren, d.ausschnitt(*B30)
    leer = np.isnan(sp.werte_dbuvm)
    assert leer[:, 72:84].any(axis=0).all() and not leer[:, :72].any() and not leer[:, 84:].any() and not np.isnan(original.werte_dbuvm).any()
    assert leer[:, 78].mean() == pytest.approx(34 / 50, abs=0.03) and np.array_equal(sp.werte_dbuvm[~leer], original.werte_dbuvm[~leer])
    assert aenderung.pruefe(k) == [] and not k.verworfen.get("GESCHALTETER_BREITBANDSTOERER")
    ohne = aus_daten(replace(d, bloecke={}), cfg, STANDORT)
    assert aenderung.pruefe(ohne) == [] and len(ohne.verworfen["GESCHALTETER_BREITBANDSTOERER"]) == 1


# ---------- humps ----------

def _buckel(f, w, zeiten, von=3680, bis=3735, db=3.0):
    anheben(w, f, zeiten, von, bis, db, zeiten[0], zeiten[-1] + SCHRITT)


def test_rauschbuckel_fehlt_und_ist_verdeckt(cfg):
    """Hump of 3 dB; at night (18:00–06:00) 15 dB more noise hides it, on the second day it is gone from 10:00 to 14:00, except for three
    of four measurements in between (after smoothing two). Hidden times stay in the time range, but are neither active nor quiet."""
    def inhalt(f, w, zeiten):
        _buckel(f, w, zeiten)
        anheben(w, f, zeiten, 3680, 3735, -3, zeit(1, 10), zeit(1, 14))
        anheben(w, f, zeiten, 3680, 3735, 5, zeit(1, 12), zeit(1, 12, 20))
        anheben(w, f, zeiten, 3680, 3735, 5, zeit(1, 12, 30), zeit(1, 12, 40))
        nachts = np.array([not 6 <= t.hour < 18 for t in zeiten])
        w[:, nachts] = 10 * np.log10(10 ** (w[:, nachts] / 10) + 10 ** 1.5 * 10 ** (np.random.default_rng(5).normal(0, 1.2, (f.size, nachts.sum())) / 10))
    (f,), _ = pruefe(B80, 3, inhalt, cfg)
    assert f.kategorie == "RAUSCHBUCKEL" and (f.von_mhz, f.bis_mhz) == pytest.approx((3.68, 3.735), abs=0.005)
    assert f.kennzahlen["band"] == "80 m" and f.kennzahlen["hub_db"] == pytest.approx(3, abs=0.4)
    (a, b), (c, d) = f.spans
    assert (a, d) == (zeit(0, 0), zeit(3, 0)) and abs(b - zeit(1, 10)) <= 2 * SCHRITT and abs(c - zeit(1, 14)) <= 2 * SCHRITT
    assert f.kennzahlen["verdeckt_prozent"] == pytest.approx(50, abs=3)
    assert f"in {f.kennzahlen['verdeckt_prozent']} % der Messungen von stärkerem Rauschen verdeckt" in f.text
    assert f.nicht_erkannt == f.nicht_ausgewertet and sum((y - x for x, y in f.nicht_erkannt), dt.timedelta()) == pytest.approx(
        dt.timedelta(hours=36), abs=dt.timedelta(hours=2))


def test_eigener_funkbetrieb_im_buckel(cfg):
    """Masked measurements interrupt neither the time range nor the search; they are not judged."""
    gesperrt = {zeit(0, 10) + i * SCHRITT for i in range(12)}
    (f,), _ = pruefe(B80, 1, _buckel, cfg, gesperrt=gesperrt)
    assert f.spans == [(zeit(0, 0), zeit(1, 0))] and f.nicht_ausgewertet == [(zeit(0, 10), zeit(0, 12))] and f.nicht_erkannt == []


def _kamm_breiter_linien(f, w, zeiten):
    """Modulated lines 15 kHz wide, 80 kHz apart (seen on 20 m at DR4W): several sources of noise, but no hump."""
    for x in range(3420, 3900, 80):
        _buckel(f, w, zeiten, x, x + 15, 5)


def _nur_nachts(f, w, zeiten):
    """In the quietest third of the measurements there is a hump, but in the others not, although it would be visible."""
    anheben(w, f, zeiten, 3680, 3735, 3, zeit(0, 0), zeit(0, 10))
    anheben(w, f, zeiten, 0, 9000, 1, zeit(0, 10), zeit(1, 0))


@pytest.mark.parametrize("inhalt", [
    lambda f, w, t: _buckel(f, w, t, db=1.0),                                                        # low
    lambda f, w, t: _buckel(f, w, t, 3300, 3750),                                                    # wide: course of the noise floor
    lambda f, w, t: _buckel(f, w, t, 3860, 3920),                                                    # beside the band
    _nur_nachts, _kamm_breiter_linien])
def test_kein_rauschbuckel(cfg, inhalt):
    f, k = pruefe(B80, 1, inhalt, cfg)
    assert f == [] and "RAUSCHBUCKEL" not in k.nicht_geprueft


def test_zu_wenige_daten_sind_kein_negatives_ergebnis(cfg):
    d = berichtsdaten({"80 m": (B80, spektren(B80, tage(1), _buckel))}, cfg)
    kurz = {t: {"zeiten": x["zeiten"][:71], "bereiche": {b: (f, w[:, :71]) for b, (f, w) in x["bereiche"].items()}} for t, x in d.zellen.items()}
    k = aus_daten(replace(d, zellen=kurz), cfg, STANDORT)
    assert bloecke.pruefe(k) == []
    assert k.nicht_geprueft == {"BREITBANDIGE_AUSSENDUNG": "kein Band ab 5,0 MHz ausgewertet",
                                "RAUSCHBUCKEL": "zu kurzer Zeitraum: Messungen 71, nötig 72"}
    leer = aus_daten(replace(d, zellen={}), cfg, STANDORT)
    assert bloecke.pruefe(leer) == [] and set(leer.nicht_geprueft.values()) == {"keine Messdaten in den Bändern"}


# ---------- patterns and report ----------

def test_ein_stoerbild_fuer_alle_baender_ohne_prioritaet(cfg):
    """Emissions on two bands and a device that switches at exactly the time of one of them: one pattern for both bands, in the report
    despite 8 % of the measurements, without a priority despite a higher level; the local source stays apart."""
    from enams.bericht.erzeugen import _stoerbild_zeilen
    beginn, ende = zeit(0, 12), zeit(0, 14)
    d = berichtsdaten({"40 m": (B40, spektren(B40, tage(1), lambda f, w, t: anheben(w, f, t, 7050, 7070, 25, beginn, ende))),
                       "30 m": (B30, spektren(B30, tage(1), lambda f, w, t: anheben(w, f, t, 10100, 10120, 15, beginn, beginn + 6 * SCHRITT), 2))}, cfg)
    k = aus_daten(d, cfg, STANDORT)
    fern, katalog = bloecke.pruefe(k), lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    ort = replace(fern[0], kategorie="GESCHALTETER_BREITBANDSTOERER", kennzahlen={}, text="Test", gliederung=[], spans=[(beginn, ende)])
    merkmale = nummerieren([*fern, ort])
    bilder = bilde(merkmale, katalog, k.vorhanden, cfg)
    bewerte(bilder, lambda lo, hi: {t: 10.0 * (beginn <= t < ende) for t in k.vorhanden}, k.vorhanden, 10)
    zwei, eins = sorted(bilder, key=lambda sb: -len(sb.merkmale))
    assert zwei.hauptkategorie == "BREITBANDIGE_AUSSENDUNG" and len(zwei.merkmale) == 2 and zwei.fern and not eins.fern
    assert (zwei.prioritaet_dbh, zwei.erhoehung_db, zwei.lange_aktiv, zwei.aktiv_prozent, zwei.im_bericht) == (None, None, False, 8, True)
    assert zwei.hoehe_db == pytest.approx(25, abs=1.5) and eins.prioritaet_dbh == 20 and begruendung(zwei) != begruendung(eins)

    zeile = next(z for z in _stoerbild_zeilen(bilder, katalog) if z["fern"])
    (kategorie,), (text, *_) = zeile["kategorien"], zeile["kategorien"][0]["gliederung"]
    assert [u.split(":")[0] for u in text["unter"]] == ["40 m", "30 m"] and kategorie["weitere"] == 0              # most frequent band first


# ---------- other helpers with masked bins ----------

def test_kammsuche_im_band_vertraegt_ausgeblendete_bins():
    """linien: period of the difference spectrum of a band, a fifth of which a distant emission hides in all measurements."""
    x = np.random.default_rng(1).normal(0, 0.5, 1000)
    x[np.arange(1000) % 50 < 3] += 6
    voll = linien._periodizitaet(x, BIN, 50 * BIN)
    x[400:600] = np.nan
    assert voll > 0.5 and linien._periodizitaet(x, BIN, 50 * BIN) == pytest.approx(voll, abs=0.15)
    assert linien._periodizitaet(np.full(1000, np.nan), BIN, 50 * BIN) is None


def test_hoehe_der_kammlinien_ohne_die_verdeckten(cfg):
    """raster: while a distant emission hides some lines of a comb, the others tell whether it is still on."""
    f, zeiten = np.arange(*B40, BIN), [T0 + i * SCHRITT for i in range(36)]
    linien_hz = f[60::60]
    w = np.random.default_rng(1).normal(0, 0.5, (f.size, 36))
    w[60::60] += 20
    w[:, 24:] -= 20 * np.isin(f, linien_hz)[:, None]                                                 # comb off from 04:00
    w[:300, 6:12] = np.nan                                                                           # hides 5 of 10 lines
    w[:560, 18:21] = np.nan                                                                          # leaves only one
    from enams.erkenner import Kontext
    k = Kontext(cfg=cfg, tage=[TAG], raster_min=10, vorhanden=set(zeiten), spektren=[Spektren(999, "RMS", f, zeiten, w, BIN, "test")])
    treffer = [("unbekannt", zeiten[:6], {"linien_hz": linien_hz.tolist(), "stunde": h}) for h in ("00", "01")]
    (hoehe,) = raster._linienhoehen(treffer, k, raster.STANDARD)
    assert sorted(hoehe) == zeiten[:18] + zeiten[21:]
    assert min(hoehe[t] for t in zeiten[:18] + zeiten[21:23]) > 0.9 and max(hoehe[t] for t in zeiten[25:]) < 0.2
