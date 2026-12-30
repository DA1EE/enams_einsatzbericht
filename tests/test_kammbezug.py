"""Links between findings: persistent carriers on comb lines (dauertraeger 0.5.0) and interference findings that begin or
end together with an intervention (eingriffe 0.4.0)."""
import datetime as dt
import json
import zipfile
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from enams import merkmale as mm
from enams.erkenner import Kontext
from enams.helfer import eingriffe, raster
from enams.helfer.dauertraeger import pruefe
from enams.modell import Spektren
from enams.protokoll import Eingriff, kennzeichnen
from enams.tagesauszug import tageslinien

UTC = dt.timezone.utc
BIN = 305.173
TAG = dt.datetime(2026, 12, 24, tzinfo=UTC)
WURZEL = Path(__file__).resolve().parent.parent


@pytest.fixture
def cfg():
    return json.loads((WURZEL / "config.default.json").read_text(encoding="utf-8"))


def _kamm(linien_khz, messungen, abstand=30.534):
    return {"abstand_khz": abstand, "von_mhz": 9.3, "bis_mhz": 31.1, "beginn_utc": TAG.isoformat(),
            "messungen": messungen, "linien_hz": np.array(linien_khz) * 1e3}


def _traeger_kontext(cfg, frequenzen_khz, kaemme):
    """24 hourly measurements with permanent lines; the combs are given instead of searched."""
    zt = [TAG + dt.timedelta(hours=h) for h in range(24)]
    f = 24.80e6 + BIN * np.arange(1200)                                  # 24,80–25,17 MHz with the 12-m band
    w = np.random.default_rng(3).normal(0, 1, (f.size, len(zt)))
    for x in frequenzen_khz:
        w[np.argmin(np.abs(f - x * 1e3))] += 14
    return Kontext(cfg=cfg, tage=[TAG.date()], raster_min=60, raster_kaemme=kaemme,
                   traeger=[tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), cfg)])


def test_traeger_auf_kammlinien_sind_kein_eigener_stoerer(cfg):
    from enams.stoerbilder import ist_stoerer
    from enams.wissen import lade_katalog
    k = _traeger_kontext(cfg, [24899.8, 24960.9, 24935.0], [_kamm([24869.3, 24899.8, 24930.3, 24960.9], 24)])
    m = pruefe(k)
    verweis, = [x for x in m if x.eigenstaendig is False]
    einzeln = [x for x in m if "band" in x.kennzahlen]
    assert [round(x["frequenz_khz"]) for x in verweis.kennzahlen["linien"]] == [24900, 24961]
    assert [round(x.kennzahlen["frequenz_khz"]) for x in einzeln] == [24935]          # 4,7 kHz beside the comb: a disturber of its own
    assert "2 Dauerträger in Amateurfunkbändern (12 m) sind Linien des Kamms mit 30,534 kHz Abstand" in verweis.text
    assert "24899" in verweis.text or "24900" in verweis.text                         # the frequencies stay visible
    katalog = lade_katalog(WURZEL / "wissen/kategorien")
    assert not ist_stoerer(verweis, katalog) and ist_stoerer(einzeln[0], katalog)


def test_kurz_aktiver_kamm_erklaert_keinen_dauertraeger(cfg):
    m = pruefe(_traeger_kontext(cfg, [24899.8], [_kamm([24869.3, 24899.8, 24930.3], 3)]))
    assert len(m) == 1 and "band" in m[0].kennzahlen and m[0].eigenstaendig


def test_toleranz_sinkt_bei_engem_kamm():
    weit, eng = _kamm([24900.0, 24930.5], 24), _kamm([24900.0, 24903.0], 24, abstand=3.0)
    assert raster.auf_kamm([24900.6e3, 24901.2e3, 24929.9e3], weit).tolist() == [True, False, True]
    assert raster.auf_kamm([24900.6e3, 24900.1e3], eng).tolist() == [False, True]     # at most 5 % of the spacing
    assert raster.auf_kamm([24900.0e3], _kamm([], 24)).tolist() == [False]
    assert raster.auf_kamm([24900.1e3], _kamm([24900.0], 24)).tolist() == [True]


# ---------- dauertraeger 0.6.0: combs come from the helper raster only ----------

def _traeger_direkt(cfg, linien_khz, kaemme=()):
    """24 hourly measurements with permanent carriers at exactly these frequencies, in any band."""
    n = len(linien_khz)
    tag = {"tag": TAG.date(), "f_hz": np.array(linien_khz) * 1e3, "anteil": np.ones(n), "hub_db": np.full(n, 12.0),
           "bin_breite_hz": BIN, "von": TAG, "bis": TAG + dt.timedelta(hours=23)}
    return Kontext(cfg=cfg, tage=[TAG.date()], raster_min=60, raster_kaemme=list(kaemme), traeger=[tag])


def _aufteilung(merkmale):
    """Carriers of their own, and per comb spacing the carriers it explains (amateur bands), in kHz."""
    eigen = sorted(x.kennzahlen["frequenz_khz"] for x in merkmale if "band" in x.kennzahlen)
    return eigen, {x.kaemme[0]["abstand_khz"]: [y["frequenz_khz"] for y in x.kennzahlen["linien"]]
                   for x in merkmale if x.eigenstaendig is False}


ZEHN_M = [round(30.534 * n, 2) for n in range(930, 936)]                              # comb lines between 28396,6 and 28549,3 kHz


def test_gleicher_abstand_allein_ist_kein_kamm(cfg):
    """Up to 0.5.0 evenly spaced carriers vanished without a note, also without a comb found by raster."""
    assert _aufteilung(pruefe(_traeger_direkt(cfg, ZEHN_M[:5]))) == (ZEHN_M[:5], {})


def test_jeder_dauertraeger_steht_in_genau_einem_merkmal(cfg):
    aussen = [7500.0 + 20 * n for n in range(6)]
    drin = [1912.5, *ZEHN_M, *(28600.0 + 20 * n for n in range(8)), 8011.7, *aussen]
    ausgenommen = [77.5, 6100.0, 7075.0]                                              # known sender, broadcast band, FT8
    m = pruefe(_traeger_direkt(cfg, drin + ausgenommen, [_kamm(ZEHN_M, 24), _kamm(aussen, 24, abstand=20.0)]))
    gemeldet = [y["frequenz_khz"] for x in m for y in x.kennzahlen.get("linien", [x.kennzahlen])]
    assert sorted(gemeldet) == sorted(drin)
    neben, = [x for x in m if x.relevant is False]                  # outside the bands: only their number
    assert [(x["abstand_khz"], x["linien"]) for x in neben.kaemme] == [(20.0, 6)]
    assert neben.text.endswith("; 6 davon auf dem Kamm mit 20,000 kHz Abstand; nicht relevant")


def test_selten_gefundener_kamm_braucht_vier_linien(cfg):
    """raster finds a weak comb only now and then (here in 3 of 24 measurements), although its lines are always there."""
    kamm = [_kamm(ZEHN_M, 3)]
    assert _aufteilung(pruefe(_traeger_direkt(cfg, ZEHN_M[:4], kamm))) == ([], {30.534: ZEHN_M[:4]})
    assert _aufteilung(pruefe(_traeger_direkt(cfg, ZEHN_M[:3], kamm))) == (ZEHN_M[:3], {})
    doppelt = sorted(ZEHN_M[:3] + [ZEHN_M[0] + 1.0])                                  # two clocks: two carriers on one comb line
    assert _aufteilung(pruefe(_traeger_direkt(cfg, doppelt, kamm)))[1] == {}
    assert _aufteilung(pruefe(_traeger_direkt(cfg, doppelt, [_kamm(ZEHN_M, 12)]))) == ([], {30.534: doppelt})


def test_traeger_gehoert_zum_kamm_mit_den_meisten_traegern(cfg):
    """A carrier near two combs goes to the better supported one, not to the one found more often, and only once."""
    haeufig, passend = _kamm([28200.0, 28400.0], 24, abstand=200.0), _kamm([28360.0, 28380.0, 28400.0], 13, abstand=20.0)
    for kaemme in ([haeufig, passend], [passend, haeufig]):
        assert _aufteilung(pruefe(_traeger_direkt(cfg, [28360.0, 28380.0, 28400.0], kaemme))) == \
            ([], {20.0: [28360.0, 28380.0, 28400.0]})


def test_toleranz_waechst_mit_der_frequenz():
    """The lines of two clocks drift apart with the frequency: 0,7 kHz + 15 ppm."""
    for f, innen, aussen in ((2000.0, 0.72, 0.74), (29000.0, 1.13, 1.14)):
        assert raster.auf_kamm(np.array([f - innen, f + innen, f - aussen - 0.01, f + aussen]) * 1e3,
                               _kamm([f - 61.0, f, f + 61.0], 24, abstand=61.0)).tolist() == [True, True, False, False]


def test_bekannte_sender_wie_beim_helfer_linien(cfg, tmp_path):
    """One list and one tolerance for both helpers (frequency list, linien.known_tolerance_khz)."""
    (ohne := tmp_path / "liste.yaml").write_text("broadcast_bands: []\ntransmitters: []\nentries: []\n", encoding="utf-8")

    def gemeldet(liste=cfg["knowledge"]["frequency_list"], **p):
        c = dict(cfg, linien={**cfg["linien"], **p}, knowledge={**cfg["knowledge"], "frequency_list": str(liste)})
        return [y["frequenz_khz"] for x in pruefe(_traeger_direkt(c, [128.4, 130.0])) for y in x.kennzahlen["linien"]]
    assert gemeldet() == [130.0]                                                      # 0,7 and 0,9 kHz beside 129,1 kHz
    assert gemeldet(known_tolerance_khz=1.0) == [] and gemeldet(ohne) == [128.4, 130.0]


def test_text_nennt_die_kammlinien_je_band(cfg):
    zwoelf = [24899.8, 24960.9]
    m, = pruefe(_traeger_direkt(cfg, zwoelf + ZEHN_M[:1], [_kamm(zwoelf + ZEHN_M[:1], 24)]))
    assert "(12 m, 10 m) sind Linien des Kamms mit 30,534 kHz Abstand: 12 m: 24899,8 kHz (+12,0 dB), 24960,9 kHz (+12,0 dB); " \
           "10 m: 28396,6 kHz (+12,0 dB) – kein eigener Störer" in m.text
    assert [x.split(":")[0] for x in m.gliederung[0]["unter"]] == ["12 m", "10 m"]
    m, = pruefe(_traeger_direkt(cfg, zwoelf, [_kamm(zwoelf, 24)]))
    assert "Abstand: 24899,8 kHz (+12,0 dB), 24960,9 kHz (+12,0 dB) –" in m.text      # one band: its name stands once


def test_kommandozeile_findet_die_kaemme_der_dauertraeger(cfg, tmp_path):
    """Called on its own, the helper has to give raster the day files. Without them there is no comb, and every line of a comb
    is reported as a disturber of its own."""
    from enams.bericht.kontext import lade
    f = np.concatenate([70e3 + BIN * np.arange(50), 27.0e6 + BIN * np.arange(9800)])          # with the window of DCF77
    linien = np.arange(27.02e6, 29.98e6, 61e3)
    werte = np.random.default_rng(5).normal(10, 1, (f.size, 12))
    werte[[np.argmin(np.abs(f - x)) for x in linien]] += 14
    tabelle = pd.DataFrame(werte, index=f, columns=[f"{i // 6:02d}:{i % 6}0" for i in range(12)])
    with zipfile.ZipFile(tmp_path / f"999_{TAG.date()}.zip", "w") as z:
        z.writestr(f"RSFS999_{TAG.date()}_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
        z.writestr(f"PSFS999_{TAG.date()}.csv", ";00:00\n")
    k = lade(tmp_path, [TAG.date()], dict(cfg, cache={"directory": str(tmp_path / "cache")}))
    eigen, kaemme = _aufteilung(pruefe(k))
    assert eigen == [] and [len(x) for x in kaemme.values()] == [((linien >= 28.0e6) & (linien <= 29.7e6)).sum()]


def _raster_merkmal(spans, abstand=30.534):
    return mm.Merkmal("Rasterstörer", "warnung", "Kamm", spans, kategorie="RASTERSTOERER",
                      kennzahlen={"abstand_khz": abstand}, von_mhz=9.3, bis_mhz=31.1)


def test_verweis_nennt_die_merkmalsnummer():
    spans = [(TAG, TAG + dt.timedelta(hours=9))]
    ziel, fremd = _raster_merkmal(spans), _raster_merkmal([(TAG - dt.timedelta(days=1), TAG)])
    satz = "2 Linien des Kamms mit 30,534 kHz Abstand"
    f = mm.Merkmal("Dauerträger", "info", satz + ": …", [(TAG + dt.timedelta(hours=1), TAG + dt.timedelta(hours=2))],
                   kaemme=[mm.kamm_verweis(ziel)], gliederung=[{"text": satz, "unter": []}])
    liste = mm.nummerieren([f, ziel, fremd])
    assert (fremd.nr, ziel.nr) == (1, 2) and f.kaemme[0]["merkmal"] == 2
    assert f.text == satz + " (Merkmal 2): …" and f.gliederung[0]["text"] == satz + " (Merkmal 2)"
    mm.verweise_einsetzen(liste)
    assert f.text.count("Merkmal 2") == 1                                             # a second run changes nothing


# ---------- eingriffe: findings that begin or end with an intervention ----------

def _t(h, m=0):
    return TAG + dt.timedelta(hours=h, minutes=m)


ZEITEN = {TAG + dt.timedelta(minutes=10 * i) for i in range(144)}


def _bezug(eintraege, merkmale, cfg, gueltig=ZEITEN):
    kennzeichnen(eintraege)
    for i, f in enumerate(merkmale, 1):
        f.nr = i
    return eingriffe.zeitbezug(eintraege, merkmale, set(gueltig), 10, cfg, lambda f: True)


def _schalten(aus=(9, 0), ein=(10, 0), **kw):
    return [Eingriff(332, _t(*aus), "ausgeschaltet", "Gerät", **kw), Eingriff(332, _t(*ein), "eingeschaltet", "Gerät", **kw)]


def test_schaltpaar_mit_unterbrochenem_merkmal(cfg):
    r = _bezug(_schalten(), [_raster_merkmal([(_t(0), _t(9)), (_t(10), _t(24))]), _raster_merkmal([(_t(0), _t(24))])], cfg)
    assert [(k, x["nr"], x["wechsel"], x["paar"]) for k, v in r.items() for x in v] == \
        [("a₁", 1, "endet", "a₁–a₂"), ("a₂", 1, "beginnt", "a₁–a₂")]                   # the uninterrupted finding is not named


def test_kein_schaltpaar_bei_wechsel_dazwischen(cfg):
    f = _raster_merkmal([(_t(0), _t(9)), (_t(9, 20), _t(9, 40)), (_t(10), _t(24))])
    assert not any(x["paar"] for v in _bezug(_schalten(), [f], cfg).values() for x in v)


def test_einzelner_eingriff_ist_nur_ein_zusammentreffen(cfg):
    e = [Eingriff(332, _t(9), "ausgeschaltet", "Gerät")]
    r = _bezug(e, [_raster_merkmal([(_t(0), _t(9))])], cfg)["a"]
    assert [(x["wechsel"], x["paar"]) for x in r] == [("endet", None)] and 0 < r[0]["zufall"] <= 0.025


def test_dauerhafter_pegelsprung_beim_schalten(cfg):
    """A lasting step names the time with the higher level (sprung 0.3.0): the source ends when the device is switched off and
    begins when it is switched on."""
    f = [mm.Merkmal("Dauerhafter Pegelsprung", "warnung", "80 m", [bereich], kategorie="PEGELSPRUNG_DAUERHAFT")
         for bereich in ((_t(0), _t(9)), (_t(9), _t(24)))]
    for zustand, nr, wechsel in (("ausgeschaltet", 1, "endet"), ("eingeschaltet", 2, "beginnt")):
        r, = [x for x in _bezug([Eingriff(332, _t(9), zustand, "Gerät")], f, cfg)["a"] if x["nr"] == nr]
        assert (r["wechsel"], r["paar"]) == (wechsel, None)


def test_haeufig_wechselndes_merkmal_ist_zufall(cfg):
    """A finding that comes and goes every hour has a boundary near any switching time."""
    f = _raster_merkmal([(_t(h), _t(h, 30)) for h in range(0, 24)])
    assert not any(_bezug(_schalten(), [f], cfg).values())


def test_datenluecke_und_funkbetrieb_sind_kein_ende(cfg):
    """The finding ends because the measurement ends (gap or own radio operation), not because of the device."""
    f = _raster_merkmal([(_t(0), _t(9)), (_t(10), _t(24))])
    assert not any(_bezug(_schalten(), [f], cfg, {t for t in ZEITEN if not _t(9) <= t < _t(10)}).values())
    assert not any(_bezug(_schalten(funkbetrieb=True), [f], cfg).values())


def test_zeitunsicherheit_und_eintrag_mit_ende(cfg):
    f = [_raster_merkmal([(_t(0), _t(9)), (_t(12), _t(24))])]
    versetzt = _schalten((8, 30), (12, 0))
    assert not any(x["paar"] for v in _bezug(versetzt, f, cfg).values() for x in v)
    versetzt[0].unsicherheit_min = 30
    assert _bezug(versetzt, f, dict(cfg, eingriffe={**cfg["eingriffe"], "max_chance_pair": 0.01}))["a₁"][0]["paar"] == "a₁–a₂"
    mit_ende = [Eingriff(332, _t(9), "ausgeschaltet", "Gerät", ende_utc=_t(12))]
    assert [(x["wechsel"], x["paar"]) for x in _bezug(mit_ende, f, cfg)["a"]] == [("endet", "a"), ("beginnt", "a")]


def test_tabelle_und_ki_eingabe_nennen_zeitgleiche_stoerbilder(cfg):
    """One entry per pattern, however many of its findings change. A pattern below the threshold for the report has no letter
    there, but the switching pair still points to the device; the language model does not get it."""
    from enams.bericht.erzeugen import _eingriff_zeilen
    from enams.bericht.ki import _zeitgleiche_stoerbilder
    from enams.stoerbilder import Stoerbild
    e = _schalten()
    m = [_raster_merkmal([(_t(0), _t(9)), (_t(10), _t(24))]) for _ in range(3)]
    r = _bezug(e, m, cfg)
    assert [x["nr"] for x in r["a₁"]] == [1, 2, 3]
    bilder = [Stoerbild("A", m[:2], im_bericht=True), Stoerbild("B", m[2:])]
    zeilen = _eingriff_zeilen(e, [], ZEITEN, cfg, r, bilder)
    assert [[(x["stoerbild"], x["typ"], x["wechsel"], x["paar"]) for x in z["zeitgleich"]] for z in zeilen] == [
        [(name, m[0].typ, wechsel, "a₁–a₂") for name in ("A", "")] for wechsel in ("endet", "beginnt")]
    assert [_zeitgleiche_stoerbilder(z) for z in zeilen] == [
        [{"stoerbild": "A", "wechsel": wechsel, "schaltpaar": "a₁–a₂"}] for wechsel in ("endet", "beginnt")]
    assert _eingriff_zeilen(e, [], ZEITEN, cfg)[0]["zeitgleich"] == []
