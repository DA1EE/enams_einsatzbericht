"""Links between findings: persistent carriers on comb lines (dauertraeger 0.5.0) and interference findings that begin or
end together with an intervention (eingriffe 0.4.0)."""
import datetime as dt
import json
from pathlib import Path
import numpy as np
import pytest
from enams import merkmale as mm
from enams.erkenner import Kontext
from enams.helfer import eingriffe, raster
from enams.helfer.dauertraeger import pruefe, tageslinien
from enams.modell import Spektren
from enams.protokoll import Eingriff, kennzeichnen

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
    verweis, = [x for x in m if x.kennzahlen.get("eigenstaendig") is False]
    einzeln = [x for x in m if "band" in x.kennzahlen]
    assert [round(x["frequenz_khz"]) for x in verweis.kennzahlen["linien"]] == [24900, 24961]
    assert [round(x.kennzahlen["frequenz_khz"]) for x in einzeln] == [24935]          # 4,7 kHz beside the comb: a disturber of its own
    assert "2 Dauerträger in Amateurfunkbändern (12 m) sind Linien des Kamms mit 30,534 kHz Abstand" in verweis.text
    assert "24899" in verweis.text or "24900" in verweis.text                         # the frequencies stay visible
    katalog = lade_katalog(WURZEL / "wissen/kategorien")
    assert not ist_stoerer(verweis, katalog) and ist_stoerer(einzeln[0], katalog)


def test_kurz_aktiver_kamm_erklaert_keinen_dauertraeger(cfg):
    m = pruefe(_traeger_kontext(cfg, [24899.8], [_kamm([24869.3, 24899.8, 24930.3], 3)]))
    assert len(m) == 1 and "band" in m[0].kennzahlen and "eigenstaendig" not in m[0].kennzahlen


def test_toleranz_sinkt_bei_engem_kamm():
    weit, eng = _kamm([24900.0, 24930.5], 24), _kamm([24900.0, 24903.0], 24, abstand=3.0)
    assert raster.auf_kamm([24900.6e3, 24900.8e3, 24929.9e3], weit).tolist() == [True, False, True]
    assert raster.auf_kamm([24900.6e3, 24900.1e3], eng).tolist() == [False, True]     # at most 5 % of the spacing
    assert raster.auf_kamm([24900.0e3], _kamm([], 24)).tolist() == [False]
    assert raster.auf_kamm([24900.1e3], _kamm([24900.0], 24)).tolist() == [True]


def _raster_merkmal(spans, abstand=30.534):
    return mm.Merkmal("Rasterstörer", "warnung", "Kamm", spans, kategorie="RASTERSTOERER",
                      kennzahlen={"abstand_khz": abstand, "von_mhz": 9.3, "bis_mhz": 31.1})


def test_verweis_nennt_die_merkmalsnummer():
    spans = [(TAG, TAG + dt.timedelta(hours=9))]
    ziel, fremd = _raster_merkmal(spans), _raster_merkmal([(TAG - dt.timedelta(days=1), TAG)])
    satz = "2 Linien des Kamms mit 30,534 kHz Abstand"
    f = mm.Merkmal("Dauerträger", "info", satz + ": …", [(TAG + dt.timedelta(hours=1), TAG + dt.timedelta(hours=2))],
                   kennzahlen={"kaemme": [mm.kamm_verweis(ziel.kennzahlen, spans)]}, gliederung=[mm.punkt(satz)])
    liste = mm.nummerieren([f, ziel, fremd])
    assert (fremd.nr, ziel.nr) == (1, 2) and f.kennzahlen["kaemme"][0]["merkmal"] == 2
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


def test_tabelle_und_ki_eingabe_nennen_zeitgleiche_merkmale(cfg):
    from enams.bericht.erzeugen import _eingriff_zeilen
    e = _schalten()
    r = _bezug(e, [_raster_merkmal([(_t(0), _t(9)), (_t(10), _t(24))])], cfg)
    zeilen = _eingriff_zeilen(e, [], ZEITEN, cfg, r)
    assert [[(x["nr"], x["wechsel"]) for x in z["zeitgleich"]] for z in zeilen] == [[(1, "endet")], [(1, "beginnt")]]
    assert _eingriff_zeilen(e, [], ZEITEN, cfg)[0]["zeitgleich"] == []
