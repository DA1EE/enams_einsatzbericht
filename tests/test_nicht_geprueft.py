"""Checks that the data do not allow (Programmversion 0.51.0): each helper reports the reason itself, so that a missing finding
only counts as a result if the check was possible. Changes a helper finds but rejects are recorded with their reason."""
import datetime as dt, json
import numpy as np
import pytest
from conftest import WURZEL
from enams.erkenner import Kontext
from enams.helfer import (NichtPruefbar, aenderung, alle, breitband, dauertraeger, dcf77_pruefung, kanten, linien, luecken, raster,
                          sprung, tagesgang, wochengang)
from enams.wissen import erkenne, ki_ohne_befund, lade_katalog
from test_muster import (CONTEST, QUELLE, TAGE_9, TAGESGANG, _band, _kontext, _neben_dem_band, _uebersicht, _zeiten)

UTC = dt.timezone.utc
MONTAG = dt.date(2026, 11, 23)
TAG = _zeiten(MONTAG, 1)
OHNE_MESSUNGEN = {"KEINE_MESSDATEN", "STANDORT_UNBEKANNT"}                  # these checks need no measurements


def _gruende(helfer, k):
    """Reasons after a call that finds nothing."""
    assert helfer.pruefe(k) == []
    return k.nicht_geprueft


def _maskiert(spektren, ab):
    """Own radio operation: the measurements from number ab on have no values."""
    for sp in spektren:
        sp.werte_dbuvm[:, ab:] = np.nan
    return spektren


# ---------- every helper ----------

@pytest.mark.parametrize("name", alle())
def test_ohne_daten_meldet_jeder_helfer_einen_grund(cfg, name):
    """Also protects helpers added later: without any data a category is either found or reported as not checked."""
    k = Kontext(cfg=cfg, tage=[MONTAG], raster_min=10)
    h = alle()[name]
    gefunden = {f.kategorie for f in h.funktion(k)}
    assert set(k.nicht_geprueft) == set(h.kategorien) - gefunden - OHNE_MESSUNGEN
    assert all(k.nicht_geprueft.values())


def test_rahmen_uebernimmt_den_grund_und_vergisst_den_vorigen_aufruf(cfg):
    """Callers get an empty list, not the exception; only the last call counts, other categories stay."""
    k = _kontext(cfg, TAG, _band(TAG, np.full(144, 10.0)))
    k.nicht_geprueft["WETTERBEZUG"] = "keine Wetterdaten"
    assert sprung.pruefe(k) == [] and set(k.nicht_geprueft) == {"WETTERBEZUG", "PEGELSPRUNG_DAUERHAFT"}
    lang = _zeiten(MONTAG, 2)
    k.spektren = _band(lang, np.full(288, 10.0))
    assert sprung.pruefe(k) == [] and set(k.nicht_geprueft) == {"WETTERBEZUG"}
    with pytest.raises(NichtPruefbar):
        sprung.pruefe.__wrapped__(_kontext(cfg, TAG))


def test_ein_band_genuegt(cfg):
    """One band is long enough, the other one is not: the check was possible."""
    kurz = _band(TAG, np.full(144, 10.0), lo_hz=7.0e6)
    zeiten = _zeiten(MONTAG, 14)
    k = _kontext(cfg, zeiten, [*kurz, *_band(zeiten, np.full(len(zeiten), 10.0))])
    for helfer in (sprung, tagesgang, wochengang):
        assert not _gruende(helfer, k)


# ---------- where each check begins ----------

@pytest.mark.filterwarnings("ignore:Mean of empty slice")                    # as in the report (ermittle_merkmale)
@pytest.mark.parametrize("messungen, erwartet", [
    (11, {"KURZER_BREITBANDIMPULS", "BREITBAND_EREIGNIS", "BREITBAND_NEIGUNG"}), (12, {"BREITBAND_NEIGUNG"}),
    (71, {"BREITBAND_NEIGUNG"}), (72, set())])
@pytest.mark.parametrize("funkbetrieb", [False, True])
def test_breitband(cfg, messungen, erwartet, funkbetrieb):
    """12 measurements for events, half a day for the slope. Measurements during own radio operation have no values and do not
    count; until 0.4.0 they did."""
    u = _maskiert(_uebersicht(TAG), messungen) if funkbetrieb else _uebersicht(TAG[:messungen])
    assert set(_gruende(breitband, _kontext(cfg, TAG, uebersicht=u))) == erwartet


@pytest.mark.parametrize("messungen, geprueft", [(71, False), (72, True)])
@pytest.mark.parametrize("funkbetrieb", [False, True])
def test_kanten(cfg, messungen, geprueft, funkbetrieb):
    u = _maskiert(_uebersicht(TAG), messungen) if funkbetrieb else _uebersicht(TAG[:messungen])
    grund = _gruende(kanten, _kontext(cfg, TAG, uebersicht=u)).get("PLATEAU_KANTEN")
    assert grund == (None if geprueft else "zu kurzer Zeitraum: Tage mit genug Messwerten 0, nötig 1")


def test_schmaler_bereich_reicht_nicht_fuer_breitband_und_kanten(cfg):
    k = _kontext(cfg, TAG, uebersicht=[sp.band(3.5e6, 3.8e6) for sp in _uebersicht(TAG)])
    assert _gruende(breitband, k)["BREITBAND_EREIGNIS"] == "zu wenige Frequenzen über 1,5 MHz außerhalb der Rundfunkbänder"
    assert _gruende(kanten, k)["PLATEAU_KANTEN"] == "zu wenige Frequenzen über 1,5 MHz"


@pytest.mark.parametrize("ohne_pegel, laengster", [([5, 11], 5), ([6, 12], 6)])
def test_aenderung_braucht_messungen_auf_beiden_seiten(cfg, ohne_pegel, laengster):
    """An edge needs three measurements before and three after it without a gap."""
    pegel = np.full(17 if laengster == 5 else 19, 10.0)
    pegel[ohne_pegel] = np.nan
    grund = _gruende(aenderung, _kontext(cfg, TAG, _band(TAG[:pegel.size], pegel))).get("GESCHALTETER_BREITBANDSTOERER")
    assert grund == (None if laengster == 6 else "zu kurzer Zeitraum: Messungen ohne Lücke hintereinander 5, nötig 6")


def test_aenderung_datenluecke_trennt_abschnitte():
    zeiten = TAG[:5] + TAG[8:12]
    assert aenderung.laengster_abschnitt(np.zeros(9), zeiten, dt.timedelta(minutes=10)) == 5
    assert aenderung.laengster_abschnitt(np.full(9, np.nan), zeiten, dt.timedelta(minutes=10)) == 0


def test_dcf77_nur_maskierte_messungen(cfg):
    import pandas as pd
    werte = {"zeit": TAG, "traeger": 60.0, "rauschen": 15.0, "l152": 60.0, "l915": 60.0}
    assert not _gruende(dcf77_pruefung, _kontext(cfg, TAG, dcf=pd.DataFrame(werte)))
    leer = pd.DataFrame({**werte, "traeger": np.nan, "rauschen": np.nan})
    assert set(_gruende(dcf77_pruefung, _kontext(cfg, TAG, dcf=leer)).values()) == {"keine Messwerte um 77,5 kHz"}


@pytest.mark.parametrize("messungen, geprueft", [(2, False), (3, True)])
def test_linien(cfg, messungen, geprueft):
    lf = _maskiert(_band(TAG[:9], np.full(9, 10.0), lo_hz=66e3, n=400), messungen)
    grund = _gruende(linien, _kontext(cfg, TAG, lf=lf)).get("OBERWELLEN_TAKTFREQUENZ")
    assert grund == (None if geprueft else "zu kurzer Zeitraum: Messungen im Langwellenbereich 2, nötig 3")


def test_raster(cfg):
    """A comb needs two measurements; without known grids in the configuration nobody looks for them."""
    def gruende(n, bekannte=cfg["raster"]["known"], **weiteres):
        c = {**cfg, "raster": {**cfg["raster"], "known": bekannte}}
        return _gruende(raster, _kontext(c, TAG, _band(TAG[:n], np.full(n, 10.0)), **weiteres))
    assert set(gruende(1)) == {"RASTERSTOERER"} and not gruende(2)
    assert set(gruende(2, [])) == {"RUNDFUNK_RASTER"}
    assert set(gruende(3, gesperrt=set(TAG[:2]))) == {"RASTERSTOERER"}
    assert set(gruende(3, gesperrt=set(TAG)).values()) == {"keine Messungen"}


def test_dauertraeger_ohne_messungen_fuer_raster(cfg):
    """The carriers are checked although raster, which they ask for combs, cannot check anything."""
    k = _kontext(cfg, TAG, traeger=[{"tag": MONTAG, "f_hz": np.array([7.1e6]), "anteil": np.array([1.0]), "hub_db": np.array([20.0]),
                                     "bin_breite_hz": 305.0, "von": TAG[0], "bis": TAG[-1]}])
    f, = dauertraeger.pruefe(k)
    assert f.kategorie == "SCHMALBANDIGER_DAUERTRAEGER" and "SCHMALBANDIGER_DAUERTRAEGER" not in k.nicht_geprueft
    assert k.raster_kaemme == [] and "RASTERSTOERER" in k.nicht_geprueft


@pytest.mark.parametrize("stunden, erwartet", [((0, 24), set()), ((16, 6), {"SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER"})])
def test_tagesgang_braucht_tag_und_nacht(cfg, stunden, erwartet):
    """14 h per day, all of them in the dark: whole days for the helper, but nothing to compare the night with. Windows at fixed
    times can still be found."""
    von, bis = stunden
    zeiten = [t for t in _zeiten(MONTAG, 5) if (von <= t.hour < bis if von < bis else t.hour >= von or t.hour < bis)]
    assert set(_gruende(tagesgang, _kontext(cfg, zeiten, _band(zeiten, np.full(len(zeiten), 10.0))))) == erwartet


@pytest.mark.parametrize("behalten, grund", [
    (lambda t: True, None),
    (lambda t: t.isocalendar()[1] == 48, "Wochen mit Werktagen und Wochenende 1, nötig 2"),
    (lambda t: t.weekday() in (0, 5) and 5 <= t.hour < 18, "Werktage 2, nötig 3"),
    (lambda t: 8 <= t.hour < 12, "Stunden mit Messwerten an Werktagen und am Wochenende 4, nötig 6")])
def test_wochengang(cfg, behalten, grund):
    zeiten = [t for t in _zeiten(MONTAG, 14) if behalten(t)]
    k = _kontext(cfg, zeiten, _band(zeiten, np.full(len(zeiten), 10.0)))
    assert _gruende(wochengang, k) == ({"WOCHENMUSTER": f"zu kurzer Zeitraum: {grund}"} if grund else {})


def test_systematische_luecke_neben_einzelnen_luecken(cfg):
    """Two days: the single gap is a finding, whether it repeats every day cannot be said."""
    zeiten = _zeiten(MONTAG, 2)
    k = _kontext(cfg, zeiten[:10] + zeiten[12:])
    assert [f.kategorie for f in luecken.pruefe(k)] == ["KEINE_MESSDATEN"]
    assert k.nicht_geprueft == {"SYSTEMATISCHE_LUECKE": "zu kurzer Zeitraum: Tage 2, nötig 5"}


# ---------- rejected changes ----------

def test_aenderung_haelt_verworfene_ereignisse_fest():
    from enams.tagesauszug import nachbarpegel
    from test_nachbarvergleich import B40, B80, RECHTECK, T0, _voll
    teile = [(_voll(*B80, RECHTECK, [0.0] * 22), B80), (_voll(*B40, RECHTECK, RECHTECK, t0=T0 + dt.timedelta(days=1), seed=2), B40)]
    k = Kontext(cfg={}, tage=[T0.date()], raster_min=10, spektren=[sp.band(*b) for sp, b in teile],
                nachbarn=[nachbarpegel(sp, [b], {}) for sp, b in teile])
    for _ in range(2):                                                              # a second call does not count them twice
        f, = aenderung.pruefe(k)
        (v,), = k.verworfen.values()
    assert f.kennzahlen["von_mhz"] == 7.0 and "GESCHALTETER_BREITBANDSTOERER" in k.verworfen and not k.nicht_geprueft
    assert (v["von"], v["bis"]) == tuple((T0 + dt.timedelta(minutes=m)).isoformat() for m in (80, 140))
    b, = v["bereiche"]
    assert b["von_mhz"] == 3.5 and b["anstieg_db"] == pytest.approx(8, abs=0.3) and b["daneben_db"] == pytest.approx(0, abs=0.3)
    assert "Rauschen neben dem Band" in v["grund"]


def test_sprung_haelt_verworfene_stufen_fest(cfg):
    """The contest of test_sprung_contest_begrenzt_keine_echte_quelle is recorded, the source is a finding."""
    spektren = _band(TAGE_9, TAGESGANG + 5 * QUELLE + 8 * CONTEST)
    k = _kontext(cfg, TAGE_9, spektren, nachbarn=_neben_dem_band(spektren, TAGESGANG + 5 * QUELLE))
    f, = sprung.pruefe(k)
    v = k.verworfen["PEGELSPRUNG_DAUERHAFT"]
    assert f.kennzahlen["stufe_db"] == pytest.approx(5, abs=0.3)
    assert [x["zeitpunkt"][:10] for x in v] == ["2026-12-19", "2026-12-20"][:len(v)] and v[0]["stufe_db"] == pytest.approx(8, abs=0.5)
    assert abs(v[0]["daneben_db"]) < 0.5 and "Rauschen neben dem Band" in v[0]["grund"]


def test_sprung_zu_kurze_stufe_gilt_nicht_als_verworfen(cfg):
    """12 h are no lasting step, with or without the noise beside the band."""
    kurz = np.array([dt.datetime(2026, 12, 19, 5, tzinfo=UTC) <= t < dt.datetime(2026, 12, 19, 17, tzinfo=UTC) for t in TAGE_9])
    spektren = _band(TAGE_9, TAGESGANG + 8 * kurz)
    k = _kontext(cfg, TAGE_9, spektren, nachbarn=_neben_dem_band(spektren, TAGESGANG))
    assert sprung.pruefe(k) == [] and not k.verworfen


# ---------- report, protocol, model, command line ----------

@pytest.fixture
def berichtsteile(tmp_path, cfg, ohne_diagramme, monkeypatch):
    """Report on one day of one band; two rejected events of aenderung are added."""
    from enams.bericht import erzeugen
    from test_bericht import _tages_zip
    _tages_zip(tmp_path, 999, MONTAG, seed=1)
    analysiere = erzeugen.analysiere

    def mit_verworfenen(*a, **kw):
        an = analysiere(*a, **kw)
        an.verworfen = {"GESCHALTETER_BREITBANDSTOERER": [{"von": "x"}, {"von": "y"}]}
        return an
    monkeypatch.setattr(erzeugen, "analysiere", mit_verworfenen)
    e = erzeugen.erzeuge(erzeugen.Auftrag(tageszips=tmp_path, von=MONTAG, bis=MONTAG, ausgabe=tmp_path / "b", cfg=cfg, baender=["80 m"],
                                          rohdaten_zip=False, pdf=False, ki=False))
    return e.dateien["html"].read_text(encoding="utf-8"), json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))


def test_bericht_nennt_nicht_gepruefte_kategorien(berichtsteile):
    from test_prioritaet import _tabelle, _text
    html, protokoll = berichtsteile
    abschnitt = html.split('id="nicht-geprueft"')[1].split('id="verworfen"')[0]
    zeilen = {z[1]: z[0] for z in _tabelle(abschnitt, "Grund")}
    assert len(zeilen) == len(set(protokoll["nicht_geprueft"].values()))                           # one row per reason
    assert zeilen["zu wenige Frequenzen über 1,5 MHz"] == lade_katalog(WURZEL / "wissen/kategorien")["PLATEAU_KANTEN"].titel
    assert zeilen["zu kurzer Zeitraum: Tage mit genug Messwerten 1, nötig 3"].count(", ") == 2
    bewertung = _text(html.split('id="abschnitt-4"')[1].split('id="abschnitt-5"')[0])
    assert "Nicht geprüft, weil die Daten dafür nicht reichen:" in bewertung and "Gründe in Abschnitt 7.1" in bewertung
    assert protokoll["verworfen"] == {"GESCHALTETER_BREITBANDSTOERER": {"anzahl": 2, "aenderungen": [{"von": "x"}, {"von": "y"}]}}


def test_zeilen_je_grund(cfg):
    from enams.bericht.erzeugen import _nicht_geprueft_zeilen
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    assert _nicht_geprueft_zeilen(katalog, {}) == []
    a, b = _nicht_geprueft_zeilen(katalog, {"WOCHENMUSTER": "x", "BREITBAND_EREIGNIS": "y", "BREITBAND_NEIGUNG": "y"})
    assert (a["grund"], len(a["titel"]), b["grund"], len(b["titel"])) == ("y", 2, "x", 1)


def test_angebrochener_tag_im_modell(cfg):
    """First day of a deployment with measurements from 13:00 on: slope and edges are not without findings, but not checked."""
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    zeiten = TAG[78:]
    k = _kontext(cfg, zeiten, _band(zeiten, np.full(len(zeiten), 10.0)), uebersicht=_uebersicht(zeiten))
    ohne = {x["kategorie"] for x in ki_ohne_befund(katalog, erkenne(katalog, k), set(k.nicht_geprueft))}
    assert "BREITBAND_EREIGNIS" in ohne and not {"BREITBAND_NEIGUNG", "PLATEAU_KANTEN"} & ohne


def test_kommandozeile_nennt_den_grund(tmp_path, capsys, monkeypatch):
    from enams.helfer import __main__ as zeile
    from test_bericht import _tages_zip
    _tages_zip(tmp_path, 999, MONTAG, seed=1)
    aufruf = ["sprung", "--day-zips", str(tmp_path), "--from", str(MONTAG), "--to", str(MONTAG), "--range", "3.5-3.8"]
    monkeypatch.setattr(zeile, "LOKAL_PFAD", tmp_path / "fehlt.json")
    grund = "zu kurzer Zeitraum: Messwerte für 24 h, nötig 48 h"
    assert zeile.main(aufruf) == 0 and f"nicht geprüft: {grund}" in capsys.readouterr().out
    assert zeile.main([*aufruf, "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["nicht_geprueft"] == {"PEGELSPRUNG_DAUERHAFT": grund} and d["verworfen"] == {} and d["merkmale"] == []
