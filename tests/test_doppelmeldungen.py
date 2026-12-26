"""Second reports (architecture 7k, stoerbilder 0.7.0): When two helpers report the same source, the second finding refers to the
first, belongs to its pattern and does not count as a finding of its own."""
import pytest
from test_prioritaet import SCHRITT, T0, _bilder, _merkmal, katalog  # noqa: F401 (fixture)

SCHALTER, EREIGNIS, IMPULS, FENSTER = ("GESCHALTETER_BREITBANDSTOERER", "BREITBAND_EREIGNIS", "KURZER_BREITBANDIMPULS",
                                       "WIEDERKEHRENDER_STOERER")
TAG = 144                                                                        # measurements per day


def _zweite(katalog, *merkmale) -> dict[int, list[int]]:  # noqa: F811
    """Number of every second report -> numbers of the first ones."""
    from enams.stoerbilder import verknuepfe_doppelmeldungen
    verknuepfe_doppelmeldungen(list(merkmale), katalog)
    return {f.nr: f.kennzahlen["doppelmeldung_zu"] for f in merkmale if "doppelmeldung_zu" in f.kennzahlen}


def _kamm(nr, abstand, *bereiche, **kennzahlen):
    return _merkmal(nr, "RASTERSTOERER", *bereiche, **{"abstand_khz": abstand, "anhebung_db": 9.0, **kennzahlen})


def _linien(nr, grundfrequenz, *bereiche):
    return _merkmal(nr, "OBERWELLEN_TAKTFREQUENZ", *bereiche, von_mhz=0.07, bis_mhz=0.2, grundfrequenz_khz=grundfrequenz,
                    linien=[{"anhebung_db": 15.0}])


# ---------- which findings refer to which ----------

@pytest.mark.parametrize("kategorie", [EREIGNIS, IMPULS, FENSTER, "DAEMMERUNGSSTOERER", "SOLAR_WECHSELRICHTER"])
@pytest.mark.parametrize("bereich, mhz, verknuepft", [
    ((102, 118), (1.5, 31.0), True), ((100, 105), (1.5, 31.0), True),              # 16 and 5 of 20 measurements in common
    ((100, 104), (1.5, 31.0), False), ((116, 136), (1.5, 31.0), False),            # 4 of 20, 4 of 36
    ((120, 140), (1.5, 31.0), False), ((102, 118), (3.8, 31.0), False)])           # follows directly, no common frequency
def test_zeitgleiche_meldung_verweist_auf_geschalteten_stoerer(katalog, kategorie, bereich, mhz, verknuepft):  # noqa: F811
    m = [_merkmal(1, SCHALTER, (100, 120)), _merkmal(2, kategorie, bereich, von_mhz=mhz[0], bis_mhz=mhz[1])]
    assert _zweite(katalog, *m) == ({2: [1]} if verknuepft else {})


def test_andere_kategorien_verweisen_nicht(katalog):  # noqa: F811
    """Edges of a lasting step, scatter and simultaneous lines describe something else, even at the same time."""
    for kategorie in ("PEGELSPRUNG_DAUERHAFT", "ERHOEHTE_STREUUNG", "WOCHENMUSTER", "BREITBAND_NEIGUNG", "RASTERSTOERER", SCHALTER):
        assert _zweite(katalog, _merkmal(1, SCHALTER, (100, 120)), _merkmal(2, kategorie, (100, 120))) == {}
    assert _zweite(katalog, _merkmal(1, SCHALTER, (100, 120)), _linien(2, 16.0, (100, 120))) == {}


def test_nur_auf_stoerer_die_in_stoerbildern_stehen(katalog):  # noqa: F811
    """A comb outside the amateur bands is in no pattern; a reference to it would lead nowhere."""
    assert _zweite(katalog, _kamm(1, 16.0, (100, 120), relevant=False), _linien(2, 16.0, (90, 130))) == {}


@pytest.mark.parametrize("passend, verknuepft", [(4, True), (2, True), (1, False)])
def test_mindestens_die_haelfte_der_tage(katalog, passend, verknuepft):  # noqa: F811
    """Window on four days, on some of them a switched source at this time; the first evening is one finding in each of two bands."""
    fenster = _merkmal(1, FENSTER, *[(t * TAG + 108, t * TAG + 132) for t in range(4)])
    schalter = [_merkmal(2 + t, SCHALTER, (t * TAG + 108, t * TAG + 126)) for t in range(passend)]
    zweites_band = _merkmal(8, SCHALTER, (108, 120), bereiche=[{"von_mhz": 3.5, "bis_mhz": 3.8}, {"von_mhz": 7.0, "bis_mhz": 7.2}])
    assert _zweite(katalog, fenster, *schalter, zweites_band) == ({1: [f.nr for f in (*schalter, zweites_band)]} if verknuepft else {})


@pytest.mark.parametrize("grundfrequenz, bereich, verknuepft", [
    (16.0, (0, 300), True), (16.03, (109, 300), True), (15.97, (0, 101), True),    # up to 0.2 %, one measurement in common is enough
    (16.04, (0, 300), False), (8.0, (0, 300), False), (None, (0, 300), False),     # other or unknown base frequency
    (16.0, (110, 300), False), (16.0, (0, 100), False)])                           # never active at the same time
def test_linien_und_kamm(katalog, grundfrequenz, bereich, verknuepft):  # noqa: F811
    """The comb is usually strong enough only during a small part of the time, so the lengths do not matter."""
    m = [_linien(1, grundfrequenz, bereich), _kamm(2, 16.0, (100, 110))]
    assert _zweite(katalog, *m) == ({1: [2]} if verknuepft else {})


@pytest.mark.parametrize("ende, verweis", [(112, [2]), (132, None)])
def test_verknuepfung_nach_dem_kuerzen_auf_den_einsatz(katalog, monkeypatch, ende, verweis):  # noqa: F811
    """The report cuts the time ranges at the end of the deployment (18:40 or 22:00). Of the window 18:00–22:00 only the part that
    was measured can match the switched source, which runs until 18:40."""
    from types import SimpleNamespace
    from enams.bericht import kennzahlen
    monkeypatch.setattr(kennzahlen, "erkenne", lambda *_: [_merkmal(1, FENSTER, (108, 132)), _merkmal(2, SCHALTER, (108, 112))])
    fenster, _ = kennzahlen.ermittle_merkmale(katalog, SimpleNamespace(von_utc=None, bis_utc=T0 + ende * SCHRITT))
    assert fenster.spans == [(T0 + 108 * SCHRITT, T0 + ende * SCHRITT)] and fenster.kennzahlen.get("doppelmeldung_zu") == verweis


def test_regeln_nennen_stoerer_kategorien_des_katalogs(katalog):  # noqa: F811
    from enams.stoerbilder import DOPPELMELDUNG
    assert {katalog[k].art for paar in DOPPELMELDUNG.items() for k in paar} == {"stoerer"}
    assert not set(DOPPELMELDUNG) & set(DOPPELMELDUNG.values())                    # a first report is never a second one


# ---------- reference in the finding ----------

def test_verweis_in_text_und_gliederung(katalog):  # noqa: F811
    from enams.merkmale import punkt
    schalter = [_merkmal(nr, SCHALTER, (100, 120)) for nr in (1, 2)]
    ereignis, kamm, linien = _merkmal(3, EREIGNIS, (100, 120)), _kamm(4, 15.967, (200, 210)), _linien(5, 15.98, (190, 300))
    ereignis.text, linien.text, linien.gliederung = "Rauschboden angehoben", "Linien schalten", [punkt("Linien", "79,9 kHz")]
    for f in schalter:
        f.typ = "Geschalteter Breitbandstörer"
    for _ in range(2):                                                             # a second call changes nothing
        assert _zweite(katalog, *schalter, ereignis, kamm, linien) == {3: [1, 2], 5: [4]}
        assert ereignis.text == ("Rauschboden angehoben; Doppelmeldung: vermutlich derselbe Störer wie Merkmale 1, 2 "
                                 "(Geschalteter Breitbandstörer)")
        verweis = "Doppelmeldung: vermutlich derselbe Störer wie Merkmal 4 (Kamm mit 15,967 kHz Abstand)"
        assert linien.text == f"Linien schalten; {verweis}"
        assert linien.gliederung == [punkt("Linien", "79,9 kHz"), punkt(verweis)] and ereignis.gliederung == []
    assert [f.text for f in (*schalter, kamm)] == ["", "", ""]                     # the first report stays as it is


# ---------- pattern ----------

@pytest.mark.parametrize("wiederkehr", [True, False])
def test_doppelmeldung_im_stoerbild_der_ersten(katalog, wiederkehr):  # noqa: F811
    """The event connects two switched findings: the source starts at the same time in two bands but stops at different ones."""
    from enams.stoerbilder import begruendung, bilde
    m = [_merkmal(1, SCHALTER, (100, 130)), _merkmal(2, EREIGNIS, (102, 116), von_mhz=1.5, bis_mhz=31.0),
         _merkmal(3, SCHALTER, (102, 110), von_mhz=7.0, bis_mhz=7.2), _merkmal(4, SCHALTER, (300, 310), von_mhz=14.0, bis_mhz=14.35)]
    zeiten, cfg = {T0 + i * SCHRITT for i in range(432)}, {"interference_patterns": {"recurrence": wiederkehr}}
    assert [x.nummern for x in bilde(m, katalog, zeiten, cfg)] == [[1], [2], [3], [4]]     # not simultaneous enough (r < 0.8)
    assert _zweite(katalog, *m) == {2: [1, 3]}
    a, b = bilde(m, katalog, zeiten, cfg)
    assert (a.nummern, a.doppelt_gemeldet, a.kennzahlen["doppelt_gemeldet"]) == ([1, 2, 3], [2], [2])
    assert (b.nummern, b.doppelt_gemeldet) == ([4], []) and begruendung(b) == ["unabhängig"]
    assert begruendung(a)[-1] == "doppelt gemeldet: Merkmal 2"


def test_hauptkategorie_ist_die_der_ersten_meldung(katalog):  # noqa: F811
    """Two events for one switched finding, two symptoms at 77.5 kHz for a comb and its lines: neither names the pattern."""
    from enams.stoerbilder import verknuepfe_doppelmeldungen
    m = [_merkmal(1, SCHALTER, (100, 130)), _merkmal(2, EREIGNIS, (100, 112)), _merkmal(3, EREIGNIS, (114, 130)),
         _linien(4, 16.0, (200, 300)), _kamm(5, 16.0, (220, 230)), *[_merkmal(nr, "DCF77_BANDBREITENABWEICHUNG", (220, 230)) for nr in (6, 7)]]
    verknuepfe_doppelmeldungen(m, katalog)
    assert [(x.nummern, x.hauptkategorie, x.farbe) for x in _bilder(katalog, m, None, 432)] == [
        ([1, 2, 3], SCHALTER, katalog[SCHALTER].farbe), ([4, 5, 6, 7], "RASTERSTOERER", katalog["RASTERSTOERER"].farbe)]


def _abende():
    """Window 18:00–24:00 on three days; the source runs until 20:00 on two of them, on the third its edges were not found.
    Findings, noise level per measurement, time ranges of the common pattern."""
    m = [_merkmal(1, FENSTER, *[(t * TAG + 108, t * TAG + 144) for t in range(3)]),
         *[_merkmal(2 + t, SCHALTER, (t * TAG + 108, t * TAG + 120)) for t in range(2)]]
    aktiv = [(108, 120), (TAG + 108, TAG + 120), (2 * TAG + 108, 3 * TAG)]
    pegel = [16 if any(a <= i < b for a, b in aktiv) else 10 for i in range(3 * TAG)]
    return m, pegel, [(T0 + a * SCHRITT, T0 + b * SCHRITT) for a, b in aktiv]


def test_zeitfenster_nur_an_tagen_ohne_gemessene_schaltzeiten(katalog):  # noqa: F811
    """With the whole window on every day nothing would be left for comparison: the most important pattern had an open priority."""
    m, pegel, zeiten = _abende()
    fenster, schalter = _bilder(katalog, m, pegel)
    assert fenster.lange_aktiv and fenster.prioritaet_dbh is None and schalter.prioritaet_dbh == 24
    assert _zweite(katalog, *m) == {1: [2, 3]}
    sb, = _bilder(katalog, m, pegel)
    assert sb.spans == zeiten
    assert (sb.aktive_messungen, sb.dauer_h, sb.erhoehung_db, sb.prioritaet_dbh) == (60, 10.0, 6.0, 60)
    assert sb.vergleichbar_prozent == 97                                           # all but two measurements of the third evening


def test_ereignis_und_linien_zaehlen_mit_ihrer_ganzen_zeit(katalog):  # noqa: F811
    """Their time ranges are measured, unlike those of a window."""
    m = [_merkmal(1, SCHALTER, (100, 120)), _merkmal(2, EREIGNIS, (96, 116)), _linien(3, 16.0, (200, 300)), _kamm(4, 16.0, (220, 230))]
    assert _zweite(katalog, *m) == {2: [1], 3: [4]}
    assert [x.aktive_messungen for x in _bilder(katalog, m, None, 432)] == [24, 100]


def test_hinweis_auch_zwischen_linien_und_kamm(katalog):  # noqa: F811
    """The same or half spacing at different times: only a hint, as between two combs."""
    from enams.stoerbilder import begruendung
    m = [_linien(1, 40.006, (10, 20)), _kamm(2, 40.003, (100, 110)), _kamm(3, 80.01, (200, 210), von_mhz=7.0, bis_mhz=7.2)]
    assert _zweite(katalog, *m) == {}
    assert [begruendung(x)[1:] for x in _bilder(katalog, m, None, 432)] == [
        ["gleicher Abstand wie B", "halber Abstand von C"], ["gleicher Abstand wie A", "halber Abstand von C"],
        ["doppelter Abstand von A, B"]]


# ---------- report ----------

def test_klammern_der_diagramme_wie_in_der_tabelle(katalog):  # noqa: F811
    """On days with measured switching times the bracket ends with them. The event counts with its own times, and a window
    without a switched finding with all of its days."""
    from enams.bericht.diagramme import _marken
    m, pegel, zeiten = _abende()
    klammern = lambda: [(text, spans) for text, spans, *_ in _marken(_bilder(katalog, m, pegel), 3.5e6, 3.8e6)]   # noqa: E731
    assert klammern() == [("A", m[0].spans), ("B", [s for f in m[1:] for s in f.spans])]
    m.append(_merkmal(4, EREIGNIS, (TAG + 104, TAG + 118)))
    _zweite(katalog, *m)
    assert klammern() == [("A", sorted([*zeiten, *m[3].spans]))]


def test_tabelle_nennt_doppelmeldungen_zuletzt(katalog):  # noqa: F811
    """The description starts with the finding that counts, although the window begins on an earlier day. An event without a
    switched finding describes its category better than a second report."""
    from enams.bericht.erzeugen import _stoerbild_zeilen
    m = [_merkmal(1, FENSTER, (108, 132), (TAG + 108, TAG + 132)), _merkmal(2, EREIGNIS, (TAG + 108, TAG + 128)),
         _merkmal(3, SCHALTER, (TAG + 108, TAG + 128)), _merkmal(4, EREIGNIS, (300, 310))]
    for f in m:
        f.text = f"Text {f.nr}"
    assert _zweite(katalog, *m) == {1: [3], 2: [3]}
    zeile, = _stoerbild_zeilen(_bilder(katalog, m, None, 432), katalog)
    assert [(k["titel"], k["text"][:6], k["weitere"]) for k in zeile["kategorien"]] == [
        (katalog[SCHALTER].titel, "Text 3", 0), (katalog[EREIGNIS].titel, "Text 4", 1), (katalog[FENSTER].titel, "Text 1", 0)]
    assert zeile["merkmale"] == "1, 2, 3, 4" and "doppelt gemeldet: Merkmale 1, 2" in zeile["grundlage"]
