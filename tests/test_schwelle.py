"""Threshold for the report (architecture 7k, stoerbilder 0.8.0): only patterns that raise the noise floor measurably or are active in
at least 15 % of the measurements. The others are only in the protocol, as are findings of interferers and wanted signals that
form no pattern."""
import datetime as dt, json, re
from types import SimpleNamespace
import numpy as np
import pytest
from test_prioritaet import SCHRITT, T0, _bericht, _bilder, _linien, _merkmal, _tabelle, _tagesdatei, _text, katalog  # noqa: F401 (fixture)

KAMM, SCHALTER = "RASTERSTOERER", "GESCHALTETER_BREITBANDSTOERER"


def _kamm(nr, *bereiche, **kennzahlen):
    return _merkmal(nr, KAMM, *bereiche, anhebung_db=9.0, **kennzahlen)


def _pegel(messungen, anstieg, *bereiche):
    """Noise floor of every measurement: 10 dB(µV/m), in the time ranges higher by anstieg."""
    return [10 + anstieg * any(a <= i < b for a, b in bereiche) for i in range(messungen)]


# ---------- which patterns ----------

@pytest.mark.parametrize("anstieg, bereiche, prioritaet, im_bericht", [
    (0.9, [(100, 130), (244, 273)], None, False), (0.9, [(100, 130), (244, 274)], None, True),        # 59 and 60 of 400 measurements
    (-2.0, [(100, 130)], None, False), (1.0, [(100, 130)], 5, True),
    (6.0, [(100, 101)], 1, True)])                                                                    # no minimum duration
def test_messbar_oder_oft_aktiv(katalog, anstieg, bereiche, prioritaet, im_bericht):  # noqa: F811
    """14.75 % is not enough, although the report rounds it to 15 %."""
    sb, = _bilder(katalog, [_kamm(1, *bereiche)], _pegel(400, anstieg, *bereiche))
    assert (sb.prioritaet_dbh, sb.im_bericht, sb.kennzahlen["im_bericht"]) == (prioritaet, im_bericht, im_bericht)


@pytest.mark.parametrize("messungen, im_bericht", [(60, False), (400, True)])
def test_ohne_bekannte_erhoehung_zaehlt_nur_der_anteil(katalog, messungen, im_bericht):  # noqa: F811
    """Without levels, or without a quiet measurement for comparison: the priority is unknown in both cases."""
    ohne_pegel, = _bilder(katalog, [_kamm(1, (0, messungen))], None, 432)
    assert (ohne_pegel.prioritaet_dbh, ohne_pegel.im_bericht) == (None, im_bericht)
    offen, = _bilder(katalog, [_kamm(1, (0, 400))], _pegel(432, 6.0, (0, 400)))
    assert offen.lange_aktiv and offen.im_bericht


def test_anteil_ist_einstellbar_und_braucht_messungen(katalog):  # noqa: F811
    from enams.stoerbilder import bewerte, bilde
    zeiten = [T0 + i * SCHRITT for i in range(100)]
    for anteil, gueltig, im_bericht in ((0.1, zeiten, True), (0.11, zeiten, False), (0.1, [], False), (0, zeiten[10:], False)):
        sb, = bilde([_kamm(1, (0, 10))], katalog, zeiten, {"interference_patterns": {"report_min_active_fraction": anteil}})
        bewerte([sb], lambda lo, hi: None, gueltig, 10)
        assert sb.im_bericht is im_bericht


def test_buchstaben_zuerst_fuer_den_bericht(katalog):  # noqa: F811
    """So the letters of the report have no gaps. Both parts stay in chronological order."""
    m = [_kamm(1, (10, 20), von_mhz=14.0, bis_mhz=14.35), _merkmal(2, SCHALTER, (60, 72)),
         _kamm(3, (90, 100), von_mhz=28.0, bis_mhz=29.7), _merkmal(4, SCHALTER, (200, 212), von_mhz=7.0, bis_mhz=7.2)]
    sb = _bilder(katalog, m, _pegel(432, 6.0, (60, 72), (200, 212)))
    assert [(x.kennung, x.nummern, x.im_bericht) for x in sb] == [
        ("A", [2], True), ("B", [4], True), ("C", [1], False), ("D", [3], False)]


# ---------- which findings ----------

def _alle_arten(katalog):  # noqa: F811
    """1: switched source, 2: weak comb, 3 to 5: neither is part of a pattern, 6 to 8: statements on data, interventions, device."""
    m = [_merkmal(1, SCHALTER, (60, 72)), _kamm(2, (100, 110), linien_mhz=[3.51, 3.6]), _kamm(3, (0, 432), relevant=False),
         _merkmal(4, "ERHOEHTE_STREUUNG", (0, 100), relevant=False), _merkmal(5, "RUNDFUNK_RASTER", (0, 432)),
         _merkmal(6, "KEINE_MESSDATEN", (200, 210)), _merkmal(7, "EINGRIFF_WIRKUNG", (210, 213)), _merkmal(8, "KALIBRIERABWEICHUNG", (300, 310))]
    return m, _bilder(katalog, m, _pegel(432, 6.0, (60, 72)))


def test_merkmale_des_berichts(katalog):  # noqa: F811
    from enams.stoerbilder import fuer_bericht, fuer_diagramme
    m, sb = _alle_arten(katalog)
    assert [(x.nummern, x.im_bericht) for x in sb] == [([1], True), ([2], False)]
    gezeigt = fuer_bericht(m, sb, katalog)
    assert [f.nr for f in gezeigt] == [1, 6, 7, 8]
    assert fuer_diagramme(gezeigt, sb) == [*m[5:], sb[0]]                          # the pattern instead of its finding


def test_diagramme_ohne_die_uebrigen(katalog, monkeypatch):  # noqa: F811
    """Weekly comparison (brackets above, letters on the second frequency axis) and timeline: weak combs are active very often,
    their marks would only cover the waterfall."""
    import matplotlib.axes
    from enams.bericht import diagramme
    from enams.modell import Spektren
    from enams.stoerbilder import fuer_bericht, fuer_diagramme
    m, sb = _alle_arten(katalog)
    marken, tage = fuer_diagramme(fuer_bericht(m, sb, katalog), sb), [T0.date() + dt.timedelta(days=i) for i in range(7)]
    zeiten, f = [T0 + i * SCHRITT for i in range(144)], np.arange(3.5e6, 3.8e6, 305.173)
    werte = 20.0 * (np.abs(np.subtract.outer(f, [3.51e6, 3.6e6])).min(axis=1) < 153)                # the lines of the weak comb stand out
    rms = {tage[0]: Spektren(999, "RMS", f, zeiten, np.tile(werte[:, None], (1, 144)), 305.173, "test")}
    d = SimpleNamespace(baender={"80 m": (3.5e6, 3.8e6)}, tage=tage, rms=rms, raster_min=10, eingriffe=[], station=999,
                        vorhanden={T0 + i * SCHRITT for i in range(7 * 144)})
    texte, text = [], matplotlib.axes.Axes.text
    monkeypatch.setattr(matplotlib.axes.Axes, "text", lambda self, x, y, s, **kw: texte.append(s) or text(self, x, y, s, **kw))
    monkeypatch.setattr(diagramme, "_png", lambda fig: b"")
    standort = {"lat": 49.0, "lon": 11.0}
    diagramme.wochenvergleich(d, "80 m", tage, marken, standort)
    assert sorted({x for x in texte if x in "ABCD" or x.isdigit()}) == ["6", "7", "8", "A"] and texte.count("A") == 2
    texte.clear()
    diagramme.stoerbild_verlauf(d, [sb[0]], katalog, standort)
    assert [x for x in texte if x in "ABCD"] == ["A"]


# ---------- report and language model ----------

@pytest.mark.parametrize("geschaltet", [True, False])
def test_bericht_nennt_die_uebrigen_nur_als_zahl(tmp_path, monkeypatch, cfg, ohne_diagramme, geschaltet):
    """DCF77 and 27–31 MHz: comb 02:00–05:00, comb of 100-Mbit Ethernet 06:40–10:00, both without influence on the noise floor,
    and a broadband source 12:00–14:00. Two helpers find the latter; the event is the second report."""
    def stoerer(f, werte):
        for erste, abstand, zeit in ((27.0e6, 50e3, slice(12, 30)), (27005986.0, 125e6 / 2047, slice(40, 60))):
            _linien(f, werte, np.arange(erste, 30.9e6, abstand) / 1e6, 24, zeit)
        if geschaltet:
            werte[f > 1e6, 72:84] += 6
    _tagesdatei(tmp_path, ((70066.0, 49), (27.0e6, 13100)), 1.0, stoerer)
    summary, abschnitt, system, eingabe = _bericht(tmp_path, monkeypatch, cfg, "10 m")

    # protocol: everything, the combs after the pattern of the report
    protokoll = json.loads(next((tmp_path / "aus").glob("*_Protokoll.json")).read_text(encoding="utf-8"))
    kaemme = [m["nr"] for m in protokoll["merkmale"] if m["kategorie"] == KAMM]
    liste = [(x["merkmale"], x["im_bericht"]) for x in protokoll["stoerbilder"]["liste"]]
    schalter, ereignis = kaemme[-1] + 2, kaemme[-1] + 1
    assert liste == [([ereignis, schalter], True)] * geschaltet + [([nr], False) for nr in kaemme] and len(kaemme) == 2
    assert [m["nr"] for m in protokoll["merkmale"] if not m["im_bericht"]] == kaemme

    # Executive Summary, assessment and the section with the patterns: only the broadband source and the number of the others
    if geschaltet:
        assert "Störbilder 1 im Bericht, 2 schwächere oder seltenere nur im Protokoll" in _text(summary)
        assert _tabelle(summary, "Priorität") == [
            ["A", "■ Geschalteter Breitbandstörer +1", "1,5–30,977", "23.11. 12:00–14:00", "12 (2 h × 6,0 dB)"]]
        assert "2 schwächere oder seltenere stehen nur im Protokoll" in _text(abschnitt)
        assert "Störeinflüsse: 1 Störbild , beschrieben in Abschnitt 3.2 ; die höchste Priorität hat Störbild A." in _text(abschnitt)
        (beschreibung, grundlage, *_), = _tabelle(abschnitt, "Merkmal-Nr. und Grundlage")
        verweis = f"vermutlich derselbe Störer wie Merkmal {schalter} (Geschalteter Breitbandstörer)"
        assert beschreibung.startswith("A ■ Geschalteter Breitbandstörer") and beschreibung.endswith(verweis)       # second report last
        assert grundlage.endswith(f"doppelt gemeldet: Merkmal {ereignis}")
        assert next(m for m in eingabe["merkmale"] if m["nr"] == ereignis)["text"].endswith(verweis)
    else:
        satz = "nur Störer erkannt, die zu schwach oder zu selten für den Bericht sind (2 Störbilder im Protokoll"
        assert "Störbilder 0 im Bericht, 2 schwächere oder seltenere nur im Protokoll" in _text(summary)
        assert satz in _text(summary) and _text(abschnitt).count(satz) == 2 and "keine Störer erkannt" not in _text(summary + abschnitt)
        assert _tabelle(summary, "Priorität") is _tabelle(abschnitt, "Merkmal-Nr. und Grundlage") is None

    # appendix B: the numbers of the combs are missing, a sentence says why
    anhang = next((tmp_path / "aus").glob("*_Anhang.html")).read_text(encoding="utf-8")
    teil = anhang.split('id="merkmalsverzeichnis"')[1].split('id="tages-wasserfaelle"')[0]
    nummern = [m["nr"] for m in protokoll["merkmale"] if m["im_bericht"]]
    assert [int(x) for x in re.findall(r'<tr id="merkmal-(\d+)">', teil)] == nummern
    assert "2 weitere Merkmale stehen nur im Protokoll , deshalb fehlen Nummern" in _text(teil)

    # language model: the same selection; that a check has findings below the threshold is not a negative result
    assert [m["nr"] for m in eingabe["merkmale"]] == nummern and [s["kennung"] for s in eingabe["stoerbilder"]] == ["A"] * geschaltet
    assert eingabe["kennzahlen"].items() >= {"stoerbilder": int(geschaltet), "stoerbilder_nur_im_protokoll": 2, "schwelle_fuer_stoerbilder": {
        "erhoehung_db": 1.0, "anteil_der_messungen_prozent": 15.0}}.items()
    genannt = {k["kategorie"] for x in ("ohne_befund", "nicht_geprueft", "kategorien") for k in eingabe[x]}
    assert KAMM not in genannt and "SYSTEMATISCHE_LUECKE" in genannt
    assert "- Die Eingaben enthalten nur Störbilder, die den Rauschboden messbar anheben oder oft aktiv sind" in system
    assert "- Doppelmeldung (im Text eines Merkmals): Ein zweites Verfahren hat vermutlich denselben Störer gefunden" in system
