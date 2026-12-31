"""What the diagrams and tables mark (template 0.40.0): only lines that stand out in the waterfall, a bracket for every active pattern with
own radio operation dashed, hours with a disturbed geomagnetic field, and finding numbers as links to their description."""
import datetime as dt
from types import SimpleNamespace
import matplotlib.pyplot as plt
import numpy as np
import pytest
from enams.bericht import diagramme
from enams.merkmale import Merkmal
from enams.modell import Spektren
from enams.stoerbilder import Stoerbild
from test_kp_index import VON, BIS, gfz_antworten

UTC, BIN = dt.timezone.utc, 305.173
T0, SCHRITT = dt.datetime(2026, 12, 14, tzinfo=UTC), dt.timedelta(minutes=10)
BAND = (3.5e6, 3.8e6)


def _t(i):
    return T0 + i * SCHRITT


def _bild(*merkmale, kennung="A"):
    return Stoerbild(kennung, list(merkmale), farbe="#ccc81a", im_bericht=True)


def _merkmal(*bereiche, nr=1, von_mhz=3.5, bis_mhz=3.8, **kennzahlen):
    """Finding on 80 m; time ranges as numbers of measurements since T0."""
    return Merkmal("x", "warnung", spans=[(_t(a), _t(b)) for a, b in bereiche], nr=nr, kategorie="RASTERSTOERER", von_mhz=von_mhz,
                   bis_mhz=bis_mhz, kennzahlen=kennzahlen)


def _spektrum(hoehen, n=144, breite_khz=0.0):
    """One day on 80 m, 10 dB(µV/m) and lines: frequency in MHz -> height in dB of every measurement."""
    f = np.arange(*BAND, BIN)
    werte = np.full((f.size, n), 10.0)
    for mhz, db in hoehen.items():
        werte[np.abs(f - mhz * 1e6) <= max(BIN / 2, 500 * breite_khz)] += db
    return Spektren(999, "RMS", f, [_t(i) for i in range(n)], werte, BIN, "test")


def _marken(f, sp, gesperrt=frozenset()):
    m = diagramme.frequenz_marken([_bild(f)], *BAND, T0, _t(144), sp, gesperrt)
    return [([round(x / 1e6, 2) for x in y["linien"]], y["weitere"], y["bereiche"]) for y in m]


# ---------- marks at the second frequency axis ----------

def test_striche_nur_an_sichtbaren_linien():
    """From 6 dB above the surroundings on; at most eight, the highest ones, and the number of the others."""
    hoehen = {3.51: 5.9, 3.53: 6.0, 3.55: 9.0, **{3.57 + 0.02 * i: 10.0 + i for i in range(9)}}
    f = _merkmal((0, 144), linien_mhz=list(hoehen))
    alle = sorted(hoehen)
    assert _marken(f, _spektrum(hoehen)) == [(alle[-8:], 3, [])]                       # 11 visible, without 3.53, 3.55 and 3.57 MHz
    assert _marken(f, _spektrum(dict.fromkeys(alle[:3], 8.0))) == [(alle[:3], 0, [])]
    assert _marken(f, _spektrum(dict.fromkeys(alle, 5.0))) == []                       # active, but nothing to see: no mark at all


@pytest.mark.parametrize("breite_khz, db, sichtbar", [(2.7, 5.9, False), (2.7, 6.0, True), (4.5, 2.9, False), (4.5, 3.0, True), (12.0, 3.0, True)])
def test_breite_linien_sind_ab_drei_db_zu_sehen(breite_khz, db, sichtbar):
    """The eye joins the neighbouring bins. The surroundings are wider than the line, otherwise a line of 12 kHz would have no height."""
    sp = _spektrum({3.6: db, 3.7: db}, breite_khz=breite_khz)
    assert _marken(_merkmal((0, 144), linien_mhz=[3.6, 3.7], breite_khz=breite_khz), sp) == ([([3.6, 3.7], 0, [])] if sichtbar else [])


def test_wandernder_kamm_hat_die_linien_des_tages():
    """Its marks are the lines of the hour with most of them, compared with the spectrum of this hour; a day without lines has none."""
    stunde = np.arange(144) // 6
    sp = _spektrum({3.6: np.where(stunde == 9, 8.0, 0), 3.61: np.where(stunde == 9, 0, 8.0)})
    tag = {"linien_stunde": 9, "linien_mhz": [3.6, 3.61]}
    assert _marken(_merkmal((0, 144), je_tag={"2026-12-14": tag, "2026-12-15": {"linien_stunde": 9, "linien_mhz": [3.7]}}), sp) == [([3.6], 0, [])]
    assert _marken(_merkmal((0, 144), je_tag={"2026-12-14": {"linien_stunde": 9, "linien_mhz": []}}), sp) == []


def test_nur_die_zeit_in_der_das_merkmal_aktiv_ist():
    """The line of a carrier stands out from noon on only, but the finding is active in the morning. Own radio operation does not count."""
    sp = _spektrum({3.6: np.where(np.arange(144) < 72, 0, 20.0)})
    assert _marken(_merkmal((72, 144), frequenz_khz=3600.0), sp) == [([3.6], 0, [])]
    assert _marken(_merkmal((0, 72), frequenz_khz=3600.0), sp) == []
    funk = {_t(i) for i in range(40, 72)}                                              # 40 measurements without, 30 with the line …
    assert [_marken(_merkmal((32, 102), frequenz_khz=3600.0), sp, g) for g in (set(), funk)] == [[], [([3.6], 0, [])]]     # … 8 with 30


def test_kanten_und_bereiche_brauchen_keine_linie():
    """Edges are steps in the noise floor, and findings without lines have a bracket over their frequency range."""
    leer = _spektrum({})
    assert _marken(_merkmal((0, 9), kanten=[{"mhz": 3.62, "stufe_db": 5.0}]), leer) == [([3.62], 0, [])]
    assert _marken(_merkmal((0, 9)), leer) == [([], 0, [BAND])]


# ---------- brackets above ----------

def test_klammern_auch_fuer_lange_zeiten():
    """A pattern has its bracket however long it is active. Only a finding without a frequency that is true for days concerns every
    measurement and has none."""
    lang, kurz = (0, 200), (300, 310)
    ohne = lambda *zeit: _merkmal(*zeit, von_mhz=None, bis_mhz=None)                    # noqa: E731
    klammern = {x: diagramme._marken([e], *BAND)[0][1] for x, e in {
        "Störbild": _bild(_merkmal(lang, kurz)), "Störbild ohne Frequenz": _bild(ohne(lang, kurz)),
        "Merkmal": _merkmal(lang, kurz), "Merkmal ohne Frequenz": ohne(lang, kurz)}.items()}
    beide = [(_t(a), _t(b)) for a, b in (lang, kurz)]
    assert klammern == {"Störbild": beide, "Störbild ohne Frequenz": beide, "Merkmal": beide, "Merkmal ohne Frequenz": beide[1:]}


@pytest.mark.parametrize("sperren, stuecke", [
    ([], [(2, 10, "-")]), ([(4, 5), (6, 7)], [(2, 4, "-"), (4, 5, "--"), (5, 6, "-"), (6, 7, "--"), (7, 10, "-")]),
    ([(0, 3), (9, 12)], [(2, 3, "--"), (3, 9, "-"), (9, 10, "--")]), ([(0, 12)], [(2, 10, "--")]),
    ([(0, 2), (10, 12)], [(2, 10, "-")])])
def test_klammer_im_funkbetrieb_gestrichelt(sperren, stuecke):
    assert [(a, b, "-" if stil == "-" else "--") for a, b, stil in diagramme._stuecke(2, 10, sperren)] == stuecke


def test_jede_klammer_auf_eigener_ebene():
    """Overlapping brackets do not cover each other: the patterns in their order at the top, findings below. Their number does not push
    any of them out of the diagram."""
    fig, ax = plt.subplots()
    ax.set_xlim(0, 24)
    d = SimpleNamespace(von=_t(60), bis=_t(72))                                        # own radio operation 10:00 to 12:00
    eintraege = [_merkmal((0, 100), nr=7), *(_bild(_merkmal((0, 144)), kennung=x) for x in "ABCDEFGH"), _bild(_merkmal((0, 9)), kennung="I"),
                 _bild(_merkmal((20, 29)), kennung="J")]
    diagramme._marker_merkmale(ax, eintraege, T0, _t(144), lambda t: (t - T0).total_seconds() / 3600, 0.9, BAND, [d])
    hoehe = {t.get_text(): t.get_position()[1] for t in ax.texts}
    assert sorted(hoehe, key=lambda x: (-hoehe[x], x)) == [*"ABCDEFGH", "I", "J", "7"] and hoehe["I"] == hoehe["J"]
    assert 0.1 < min(hoehe.values()) and max(hoehe.values()) == pytest.approx(0.93)
    teile = [(x.get_xdata()[0], x.get_xdata()[1], x.is_dashed()) for x in ax.lines if x.get_ydata()[1] == hoehe["A"] == x.get_ydata()[0]]
    assert teile == [(0, 10, False), (10, 12, True), (12, 24, False)]
    plt.close(fig)


# ---------- hours with a disturbed geomagnetic field ----------

def test_stunden_in_den_farben_des_kp_diagramms():
    """14 and 15 December: Kp 5.333 from 09:00 to 12:00 on the second day, once 4.0; without data or in quiet hours the labels stay."""
    from enams.quellen.kp_index import parse, verbinde
    kp = [2.0] * 11 + [5.333, 2.0, 2.0, 2.0, 4.0]
    k = parse(verbinde(*gfz_antworten(kp=kp)), VON, BIS)

    def hinterlegt(kp, tag):
        fig, ax = plt.subplots()
        ax.set_xlim(0, 24)
        ax.set_xticks(range(0, 25))
        diagramme._kp_stunden(ax, kp, tag)
        plt.close(fig)
        return {int(x): plt.matplotlib.colors.to_hex(t.get_bbox_patch().get_facecolor())
                for x, t in zip(ax.get_xticks(), ax.get_xticklabels()) if t.get_bbox_patch()}
    rot, orange = diagramme.FARBEN_KP["sturm"], diagramme.FARBEN_KP["unruhig"]
    assert hinterlegt(k, BIS) == {9: rot, 10: rot, 11: rot, 21: orange, 22: orange, 23: orange}
    assert hinterlegt(k, VON) == hinterlegt(None, BIS) == {}


# ---------- tables ----------

def test_merkmalsnummern_als_links():
    """Lists of numbers and numbers in a text, in the report to the appendix, in the appendix within the document. No link without a
    description to lead to; the rest of the text stays text."""
    from enams.bericht.erzeugen import _umgebung
    vorlage = _umgebung().from_string("{{ x | merkmal_links }}")

    def html(x, **kontext):
        return vorlage.render(x=x, merkmale=[{"nr": 2}, {"nr": 15}], **kontext)
    assert html([2, 3, 15], anhang_href="a.html") == '<a href="a.html#merkmal-2">2</a>, 3, <a href="a.html#merkmal-15">15</a>'
    assert html("<5 dB, wie Merkmale 2, 15 (Kamm) und Merkmal 3, 2 Linien") == (
        '&lt;5 dB, wie Merkmale <a href="#merkmal-2">2</a>, <a href="#merkmal-15">15</a> (Kamm) und Merkmal 3, 2 Linien')
    assert html([]) == ""


def test_stoerbild_tabelle_nennt_zeiten_ohne_bewertung():
    """Own radio operation within an active time, but not the one after its end (14 December, 03:20 to 05:00)."""
    from enams.bericht.erzeugen import _stoerbild_zeilen
    funk = {_t(i) for i in (*range(20, 26), 50, *range(140, 160))}
    z, = _stoerbild_zeilen([_bild(_merkmal((0, 40), (120, 144 + 60)))], {}, (), 10, funk)
    assert [(x["datum"], x["von"], x["bis"]) for x in z["nicht_bewertet"]] == [("14.12.", "03:20", "04:20"), ("14.12.", "23:20", "15.12. 02:40")]
    assert z["nummern"] == [1] and [x["von"] for x in z["zeiten"]] == ["00:00", "20:00"]
