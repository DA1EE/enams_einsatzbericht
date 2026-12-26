"""Combs in interference patterns (architecture 7k, stoerbilder 0.5.0): one pattern only for the same line spacing, a hint for the same,
double or half spacing in another pattern, and combs without measurable elevation together in one row of the table and under
one mark in the diagrams."""
import copy, datetime as dt, json, re, zipfile
import numpy as np
import pandas as pd
import pytest
from test_prioritaet import SCHRITT, T0, _bilder, _merkmal, _tabelle, _text, katalog  # noqa: F401 (fixture)

ETHERNET = {"quelle": {"name": "100-Mbit-Ethernet", "linien_passend": 20, "linien": 20}}


def _kamm(nr, abstand, *bereiche, mhz=(28.0, 29.7), **kennzahlen):
    return _merkmal(nr, "RASTERSTOERER", *bereiche, von_mhz=mhz[0], bis_mhz=mhz[1], abstand_khz=abstand, anhebung_db=9.0, **kennzahlen)


# ---------- same source only with the same spacing ----------

@pytest.mark.parametrize("abstand, kennzahlen, verbunden", [
    (20.0, {}, True), (20.59, {}, True), (19.42, {}, True),                        # drift up to 3 % in both directions
    (20.7, {}, False), (40.0, {}, False), (27.3, {}, False),                       # double spacing is another comb as well
    (20.0, {"mhz": (24.89, 24.99)}, False),                                        # as before: the ranges have to match
    (None, {}, False), (20.1, ETHERNET, False)])                                   # the lines of only one comb fit a crystal clock
def test_kaemme_nur_bei_gleichem_abstand_ein_stoerbild(katalog, abstand, kennzahlen, verbunden):  # noqa: F811
    """Two combs at different times. Up to 0.4.0 the range alone decided: combs are wide, almost every one matched every other."""
    sb = _bilder(katalog, [_kamm(1, 20.0, (10, 20)), _kamm(2, abstand, (100, 110), **kennzahlen)], None, 432)
    assert [x.nummern for x in sb] == ([[1, 2]] if verbunden else [[1], [2]])
    assert [w["merkmale"] for x in sb for w in x.wiederkehrend] == ([[1, 2]] if verbunden else [])


def test_dieselbe_bekannte_quelle_und_eigene_toleranz(katalog):  # noqa: F811
    from enams.stoerbilder import bilde
    kaemme = [_kamm(1, 61.06, (10, 20), **ETHERNET), _kamm(2, 60.71, (100, 110), **ETHERNET), _kamm(3, 63.2, (200, 210), **ETHERNET)]
    zeiten = {T0 + i * SCHRITT for i in range(432)}
    assert [x.nummern for x in bilde(kaemme, katalog, zeiten)] == [[1, 2], [3]]
    weit, eng = ({"interference_patterns": {"comb_spacing_tolerance": x}} for x in (0.04, 0.001))
    assert [x.nummern for x in bilde(kaemme, katalog, zeiten, weit)] == [[1, 2, 3]]
    assert [x.nummern for x in bilde(kaemme, katalog, zeiten, eng)] == [[1], [2], [3]]


def test_gleichzeitige_kaemme_bleiben_ein_stoerbild(katalog):  # noqa: F811
    """One device may produce several combs; that they switch together is the stronger evidence."""
    a, b = _kamm(1, 2.647, (10, 20), (160, 170), mhz=(24.89, 24.99)), _kamm(2, 5.87, (10, 20), (160, 170))
    sb, = _bilder(katalog, [a, b], None, 432)
    assert sb.nummern == [1, 2] and sb.gleichzeitig == [[1, 2]] and sb.wiederkehrend == []


def test_hinweis_auf_gleichen_doppelten_und_halben_abstand(katalog):  # noqa: F811
    """Only a hint: B and D have the double spacing of A, connecting them would also join B with D and their other combs."""
    from enams.stoerbilder import begruendung
    m = [_kamm(1, 34.17, (10, 20)), _kamm(2, 68.396, (50, 60), mhz=(18.068, 18.168)), _kamm(3, 34.5, (100, 110), mhz=(21.0, 21.45)),
         _kamm(4, 68.3, (200, 210), mhz=(21.0, 21.45)), _kamm(5, 102.5, (300, 310), mhz=(14.0, 14.35)),
         _merkmal(6, "GESCHALTETER_BREITBANDSTOERER", (400, 410))]
    sb = _bilder(katalog, m, None, 432)
    assert [x.nummern for x in sb] == [[1], [2], [3], [4], [5], [6]]
    assert [x.verwandt for x in sb] == [{"halb": ["B", "D"]}, {"gleich": ["D"], "doppelt": ["A"]}, {}, {"gleich": ["B"], "doppelt": ["A"]}, {}, {}]
    assert begruendung(sb[0]) == ["unabhängig", "halber Abstand von B, D"]
    assert begruendung(sb[1]) == ["unabhängig", "gleicher Abstand wie D", "doppelter Abstand von A"]
    assert sb[1].kennzahlen["verwandt"] == {"gleich": ["D"], "doppelt": ["A"]} and begruendung(sb[5]) == ["unabhängig"]


# ---------- combs without measurable elevation ----------

@pytest.mark.parametrize("anstieg, gesammelt", [(-2.0, True), (0.9, True), (1.0, False), (6.0, False)])
def test_sammelzeile_nur_ohne_messbare_erhoehung(katalog, anstieg, gesammelt):  # noqa: F811
    i = np.arange(432)
    kamm, = _bilder(katalog, [_kamm(1, 20.0, (100, 130))], 10 + anstieg * ((i >= 100) & (i < 130)))
    assert kamm.sammelzeile is gesammelt and kamm.kennzahlen["sammelzeile"] is gesammelt
    assert kamm.erhoehung_db == max(anstieg, 0) and kamm.prioritaet_dbh is not None          # both remain in the protocol


def test_sammelzeile_nur_fuer_kaemme_mit_bekannter_erhoehung(katalog):  # noqa: F811
    ruhig = np.full(432, 10.0)
    breitband = _merkmal(2, "GESCHALTETER_BREITBANDSTOERER", (100, 130))
    assert [x.sammelzeile for x in _bilder(katalog, [breitband], ruhig)] == [False]              # another category
    assert [x.sammelzeile for x in _bilder(katalog, [_kamm(1, 20.0, (100, 130)), breitband], ruhig)] == [False]   # one of two is a comb
    offen, = _bilder(katalog, [_kamm(1, 20.0, (0, 400))], ruhig)                                 # active for days, elevation unknown
    ohne_pegel, = _bilder(katalog, [_kamm(1, 20.0, (100, 130))], None, 432)
    assert (offen.lange_aktiv, offen.sammelzeile) == (True, False) and (ohne_pegel.erhoehung_db, ohne_pegel.sammelzeile) == (None, False)


# ---------- diagrams ----------

def _kaemme_und_breitband(katalog):  # noqa: F811
    """A and C: combs without elevation, B: broadband source with 6 dB, D: finding without pattern."""
    from enams import merkmale as mm
    i = np.arange(432)
    m = [_kamm(1, 20.0, (10, 30), linien_mhz=[28.1, 28.12]), _merkmal(2, "GESCHALTETER_BREITBANDSTOERER", (60, 72), von_mhz=28.0, bis_mhz=29.7),
         _kamm(3, 47.8, (90, 120), linien_mhz=[28.5]), mm.Merkmal("x", "info", "", [(T0, T0 + SCHRITT)], nr=4, kategorie="LUECKE_TAG")]
    return m, _bilder(katalog, m, 10 + 6.0 * ((i >= 60) & (i < 72)))


def test_diagramme_ein_kennzeichen_fuer_alle_gesammelten_kaemme(katalog):  # noqa: F811
    from enams.bericht.diagramme import frequenz_marken, rechts_spalten
    from enams.stoerbilder import fuer_diagramme
    m, sb = _kaemme_und_breitband(katalog)
    assert [(x.kennung, x.sammelzeile) for x in sb] == [("A", True), ("B", False), ("C", True)]
    ohne_stoerbild, breitband, gemeinsam = fuer_diagramme(m, sb)
    assert ohne_stoerbild is m[3] and breitband is sb[1]
    assert (gemeinsam.kennung, gemeinsam.nummern, gemeinsam.farbe) == ("Σ", [1, 3], sb[0].farbe)
    assert fuer_diagramme(m[1:2], sb[1:2]) == sb[1:2]                                            # no comb: no common mark
    marken = frequenz_marken([breitband, gemeinsam], 28.0e6, 29.7e6, T0, T0 + dt.timedelta(days=1))
    assert {x["kennung"]: x["linien"] for x in marken} == {"B": [], "Σ": [28.1e6, 28.12e6, 28.5e6]}
    assert rechts_spalten([[{"kennung": k} for k in ("Σ", "AA", "Z")]]) == {"Z": 0, "AA": 1, "Σ": 2}


def test_wochenvergleich_ohne_klammer_zeitverlauf_mit_zeichen(katalog, monkeypatch):  # noqa: F811
    """Combs are active almost all the time: their brackets would only cover the waterfall."""
    from types import SimpleNamespace
    import matplotlib.axes
    from enams.bericht import diagramme
    from enams.stoerbilder import Stoerbild, fuer_diagramme
    m, sb = _kaemme_und_breitband(katalog)
    marken, tage = fuer_diagramme(m, sb), [T0.date() + dt.timedelta(days=i) for i in range(7)]
    d = SimpleNamespace(baender={"10 m": (28.0e6, 29.7e6)}, tage=tage, rms={}, raster_min=10, eingriffe=[], station=999,
                        vorhanden={T0 + i * SCHRITT for i in range(7 * 144)})
    texte, oben = [], []
    text, klammern = matplotlib.axes.Axes.text, diagramme._zeichne_marker
    monkeypatch.setattr(matplotlib.axes.Axes, "text", lambda self, x, y, s, **kw: texte.append(s) or text(self, x, y, s, **kw))
    monkeypatch.setattr(diagramme, "_zeichne_marker", lambda ax, p, a: oben.extend(x[1][0] for x in p) or klammern(ax, p, a))
    monkeypatch.setattr(diagramme, "_png", lambda fig: b"")
    standort = {"lat": 49.0, "lon": 11.0}
    diagramme.wochenvergleich(d, "10 m", tage, marken, standort)
    assert sorted(oben) == ["4", "B"] and texte.count("Σ") == 1 and texte.count("B") == 2         # bracket and column
    texte.clear()
    diagramme.stoerbild_verlauf(d, [e for e in marken if isinstance(e, Stoerbild)], katalog, standort)
    assert sorted(x for x in texte if x in ("A", "B", "C", "Σ")) == ["B", "Σ", "Σ"]


# ---------- report and language model ----------

def test_sammelzeile_nennt_abstand_baender_tage_und_hinweise(katalog):  # noqa: F811
    from enams.bericht.erzeugen import _stoerbild_zeilen
    band_10, band_15 = ({"band": name, "von_mhz": a, "bis_mhz": b} for name, a, b in (("10 m", 28.0, 29.7), ("15 m", 21.0, 21.45)))
    m = [_kamm(1, 61.048, (10, 20), (30, 40), (150, 160), bereiche=[band_10, band_15], **ETHERNET),
         _kamm(2, 58.2, (10, 20), (30, 40), (150, 160), bereiche=[band_10]), _kamm(3, 30.53, (300, 310), bereiche=[band_15]),
         _merkmal(4, "GESCHALTETER_BREITBANDSTOERER", (400, 410))]
    zwei, halb, breitband = _stoerbild_zeilen(_bilder(katalog, m, np.full(432, 10.0)), katalog)
    assert zwei["kamm"] == {"abstand": "58,20 / 61,05", "baender": ["15 m", "10 m"], "tage": 2,
                            "hinweise": ["passt zu 100-Mbit-Ethernet", "doppelter Abstand von B"]}
    assert halb["kamm"] == {"abstand": "30,53", "baender": ["15 m"], "tage": 1, "hinweise": ["halber Abstand von A"]}
    assert (breitband["erhoehung_db"], breitband["sammelzeile"], breitband["kamm"]) == (0.0, False, None)


def _tagesdatei(ordner):
    """Day file in the format of the device, DCF77 and 27–31 MHz: comb 02:00–05:00, comb of 100-Mbit Ethernet 06:40–10:00,
    broadband source 12:00–14:00."""
    bin_hz = 305.173
    f = np.concatenate([lo + bin_hz * np.arange(n) for lo, n in ((70066.0, 49), (27.0e6, 13100))])
    werte = np.random.default_rng(1).normal(10, 1.0, (f.size, 144))
    werte[np.argmin(np.abs(f - 77.5e3))] = 60.0
    for erste, abstand, zeit in ((27.0e6, 50e3, slice(12, 30)), (27005986.0, 125e6 / 2047, slice(40, 60))):
        werte[[np.argmin(np.abs(f - x)) for x in np.arange(erste, 30.9e6, abstand)], zeit] += 14
    werte[49:, 72:84] += 6
    tabelle = pd.DataFrame(werte, index=f, columns=[f"{i // 6:02d}:{i % 6}0" for i in range(144)])
    with zipfile.ZipFile(ordner / "999_2026-11-23.zip", "w") as z:
        z.writestr("RSFS999_2026-11-23_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
        z.writestr("PSFS999_2026-11-23.csv", ";00:00\n")


def test_bericht_mit_sammelzeile(tmp_path, monkeypatch, cfg, ohne_diagramme):
    """Two combs that do not raise the noise floor and a broadband source: only the latter is ranked, for the language model as well."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    c = copy.deepcopy(cfg)
    c["language_model"]["enabled"], c["cache"]["directory"] = True, str(tmp_path / "cache")
    anfragen = []

    def anfrage(p, system, nutzer):
        anfragen.append((system, json.loads(nutzer.split("\n", 1)[1])))
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": ["A"], "abschnitte": ["3.1"]}
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e] * 2}, "modell": "test"}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    _tagesdatei(tmp_path)
    e = erzeuge(Auftrag(tageszips=tmp_path, von=T0.date(), bis=T0.date(), ausgabe=tmp_path / "aus", cfg=c, baender=["10 m"],
                        rohdaten_zip=False, pdf=False))
    seite = re.sub(r' data-erklaerung="[^"]*"', "", e.dateien["html"].read_text(encoding="utf-8"))
    summary, abschnitt = seite.split('id="zusammenfassung"')[1].split('id="inhalt"')[0], seite.split('id="stoerbilder"')[1]
    assert "4 Merkmale in 3 Störbildern , davon 2 Kämme ohne messbare Erhöhung mit Linien bis 14,0 dB über dem Rauschboden" in _text(summary)
    assert [z[0] for z in _tabelle(summary, "Priorität")] == ["C"]
    assert "Kämme ohne messbare Erhöhung (unter 1,0 dB) haben keine Priorität." in _text(summary)
    assert "Σ ■ 2 Kämme ohne messbare Erhöhung" in _text(abschnitt) and "Beispiel Störbild C: 2,0 h" in _text(abschnitt)
    tabelle = abschnitt.split('class="klein stoerbilder"')[1]
    assert re.findall(r'class="sb-marke"[^>]*>([^<]+)<', tabelle.split("</table>")[0]) == ["C", "Σ", "A", "B"]     # combs last
    assert _tabelle(tabelle[tabelle.index('<table class="kaemme"'):], "Abstand (kHz)") == [
        ["A", "50,00", "10 m", "3,0 h", "1", "14,0 dB", "2", ""],
        ["B", "61,06", "10 m", "3,3 h", "1", "14,0 dB", "3", "passt zu 100-Mbit-Ethernet"]]
    (system, eingabe), = anfragen                                                                # the reference to comb A is valid
    assert "- ohne_messbare_erhoehung = true: Kamm" in system and eingabe["kennzahlen"]["kaemme_ohne_messbare_erhoehung"] == 2
    a, b, breitband = eingabe["stoerbilder"]
    assert a == {"kennung": "A", "merkmale": "2", "ohne_messbare_erhoehung": True, "dauer_h": 3.0, "hoehe_db": 14.0}
    assert (b["kennung"], b["hinweise"]) == ("B", ["passt zu 100-Mbit-Ethernet"])
    assert (breitband["kennung"], breitband["prioritaet_dbh"]) == ("C", 12) and "ohne_messbare_erhoehung" not in breitband
