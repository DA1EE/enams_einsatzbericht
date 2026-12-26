"""Priority of interference patterns only from comparable quiet measurements (architecture 7k, stoerbilder 0.4.0): never compared
with other times of day, open for patterns that are active all the time or for many hours, with their height instead. Days that a
helper does not judge count neither as active nor as quiet. No priority without measurable elevation (0.6.0)."""
import copy, datetime as dt, html, json, re, zipfile
import numpy as np
import pandas as pd
import pytest
from conftest import WURZEL
from test_muster import BIN, STANDORT, _band, _kontext, _uebersicht, _zeiten

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 11, 23, tzinfo=UTC)
SCHRITT = dt.timedelta(minutes=10)


@pytest.fixture(scope="module")
def katalog(cfg):
    from enams.wissen import lade_katalog
    return lade_katalog(WURZEL / cfg["knowledge"]["catalog"])


def _tage(*paare):
    """Time ranges from days of November."""
    return [(dt.datetime(2026, 11, a, tzinfo=UTC), dt.datetime(2026, 11, b, tzinfo=UTC)) for a, b in paare]


def _merkmal(nr, kategorie, *bereiche, ohne_urteil=(), **kennzahlen):
    """Finding on 80 m; time ranges as numbers of measurements since T0."""
    from enams import merkmale as mm
    zeit = lambda paare: [(T0 + a * SCHRITT, T0 + b * SCHRITT) for a, b in paare]                # noqa: E731
    kz = {"von_mhz": 3.5, "bis_mhz": 3.8, **kennzahlen, **mm.nicht_ausgewertet(zeit(ohne_urteil))}
    return mm.Merkmal("x", "warnung", "", zeit(bereiche), nr=nr, kategorie=kategorie, kennzahlen=kz)


def _bilder(katalog, merkmale, pegel, messungen=None):
    """Rated patterns; pegel: noise floor of every measurement, None: the frequency range has no levels."""
    from enams.stoerbilder import bewerte, bilde
    zeiten = [T0 + i * SCHRITT for i in range(messungen or len(pegel))]
    bilder = bilde(merkmale, katalog, set(zeiten))
    bewerte(bilder, lambda lo, hi: None if pegel is None else dict(zip(zeiten, map(float, pegel))), zeiten, 10)
    return bilder


# ---------- priority: only from comparable quiet measurements ----------

def test_ruhe_zu_anderen_tageszeiten_ist_kein_vergleich(katalog):
    """Active for three days except the last five hours, when the band is quieter anyway. Up to 0.3.0 these few measurements
    were the quiet level for every time of day; the pattern got the priority 333."""
    pegel = 10 - 5 * (np.arange(432) >= 400)
    sb, = _bilder(katalog, [_merkmal(1, "RASTERSTOERER", (0, 400), anhebung_db=12.0)], pegel)
    assert sb.lange_aktiv is True and (sb.erhoehung_db, sb.erhoehung_roh_db, sb.prioritaet_dbh) == (None, None, None)
    assert (sb.dauer_h, sb.aktiv_prozent, sb.vergleichbar_prozent, sb.hoehe_db) == (66.67, 93, 2, 12.0)
    assert sb.kennzahlen.items() >= {"dauer_h": 66.67, "aktiv_prozent": 93, "vergleichbar_prozent": 2, "lange_aktiv": True,
                                     "erhoehung_db": None, "erhoehung_roh_db": None, "prioritaet_dbh": None, "hoehe_db": 12.0}.items()


@pytest.mark.parametrize("messungen, offen", [(38, False), (39, True)])
def test_mindestens_die_haelfte_vergleichbar(katalog, messungen, offen):
    """In a report of one day only the measurements shortly before and after the pattern are comparable. They cover half of it
    up to a duration of 6 h 20 min."""
    ein, aus = 50, 50 + messungen
    pegel = [16 if ein <= i < aus else 10 for i in range(144)]
    sb, = _bilder(katalog, [_merkmal(1, "GESCHALTETER_BREITBANDSTOERER", (ein, aus))], pegel)
    assert (sb.lange_aktiv, sb.erhoehung_db, sb.prioritaet_dbh) == ((True, None, None) if offen else (False, 6.0, 38))


@pytest.mark.parametrize("kategorie", ["GESCHALTETER_BREITBANDSTOERER", "RASTERSTOERER"])
@pytest.mark.parametrize("anstieg, prioritaet", [(-2.0, None), (0.9, None), (1.0, 5), (6.0, 30)])
def test_prioritaet_nur_bei_messbarer_erhoehung(katalog, kategorie, anstieg, prioritaet):
    """Five hours. Below 1 dB the method measures as much by chance; over many hours this added up to a high priority."""
    i = np.arange(432)
    sb, = _bilder(katalog, [_merkmal(1, kategorie, (100, 130), anhebung_db=9.0)], 10 + anstieg * ((i >= 100) & (i < 130)))
    assert (sb.dauer_h, sb.erhoehung_roh_db, sb.erhoehung_db) == (5.0, anstieg, max(anstieg, 0))        # all remain in the protocol
    assert sb.prioritaet_dbh == prioritaet == sb.kennzahlen["prioritaet_dbh"]
    assert sb.ohne_messbare_erhoehung is (prioritaet is None)


def test_unbekannte_erhoehung_ist_nicht_ohne_messbare(katalog):
    """Open or without levels: nothing is known about the elevation."""
    offen, = _bilder(katalog, [_merkmal(1, "RASTERSTOERER", (0, 400), anhebung_db=9.0)], np.full(432, 10.0))
    ohne_pegel, = _bilder(katalog, [_merkmal(1, "BREITBAND_EREIGNIS", (100, 130))], None, 432)
    assert offen.lange_aktiv and offen.ohne_messbare_erhoehung is ohne_pegel.ohne_messbare_erhoehung is False


def test_dauernd_aktiv_auch_ohne_pegel(katalog):
    """A carrier at the edge of a band has no noise floor of its own. Whether it is active all the time does not depend on that;
    a short pattern without levels is not determinable, but not open."""
    dauernd, kurz = _bilder(katalog, [_merkmal(1, "SCHMALBANDIGER_DAUERTRAEGER", (0, 432), hub_db=9.0),
                                      _merkmal(2, "BREITBAND_EREIGNIS", (10, 20))], None, messungen=432)
    assert (dauernd.lange_aktiv, dauernd.prioritaet_dbh, dauernd.hoehe_db) == (True, None, 9.0)
    assert (kurz.lange_aktiv, kurz.prioritaet_dbh, kurz.hoehe_db) == (False, None, None)


def test_nicht_ausgewertete_tage_sind_keine_ruhe(katalog):
    """Edges on the first day, too few measurements to judge the next two, where the source is still active, then two quiet
    days: only these are the comparison, even if another finding of the pattern has been judged all the time."""
    pegel = np.repeat([16, 16, 16, 10, 10], 144)
    kanten, kamm = _merkmal(1, "PLATEAU_KANTEN", (0, 144), ohne_urteil=[(144, 432)]), _merkmal(2, "RASTERSTOERER", (0, 144), anhebung_db=9.0)
    for merkmale in ([kanten], [kanten, kamm]):
        sb, = _bilder(katalog, merkmale, pegel)
        assert (sb.dauer_h, sb.aktiv_prozent, sb.vergleichbar_prozent, sb.erhoehung_db) == (24.0, 20, 100, 6.0)
    sb, = _bilder(katalog, [_merkmal(1, "PLATEAU_KANTEN", (0, 144))], pegel)                      # as if they had been judged
    assert sb.erhoehung_db == 3.0


# ---------- grouping: only times judged for both findings ----------

def test_gruppierung_ohne_nicht_ausgewertete_tage(katalog):
    """One source found by two helpers on days 1, 2 and 4; the second one judges whole days and cannot judge the last one."""
    from enams.stoerbilder import bilde
    zeiten = {T0 + i * SCHRITT for i in range(4 * 144)}
    kamm = _merkmal(1, "RASTERSTOERER", (0, 288), (432, 576))

    def gruppen(ohne_urteil):
        return [x.nummern for x in bilde([kamm, _merkmal(2, "PLATEAU_KANTEN", (0, 288), ohne_urteil=ohne_urteil)], katalog, zeiten)]
    assert gruppen([(432, 576)]) == [[1, 2]] and gruppen([]) == [[1], [2]]


def test_korrelation_ueber_die_gemeinsam_beurteilten_zeiten():
    from enams.stoerbilder import korrelation
    rng = np.random.default_rng(5)
    x, beurteilt = rng.random((5, 300)) < 0.4, rng.random((5, 300)) < 0.8
    x[4] = True                                                                                   # never changes
    r = korrelation(x, beurteilt)
    for i in range(4):
        for j in range(i):
            m = beurteilt[i] & beurteilt[j]
            assert r[i, j] == r[j, i] == pytest.approx(np.corrcoef(x[i, m], x[j, m])[0, 1])
    assert np.isnan(r[4, :4]).all() and np.isnan(r[:4, 4]).all() and (np.diag(r) == 1).all()


# ---------- height ----------

def test_hoehe_aus_den_kennzahlen_der_helfer():
    """Every comb, carrier and edge finding of KW 48 has a height; the names of the key figures are those of the helpers."""
    from enams.stoerbilder import LINIENHOEHE, hoehe
    referenz = json.loads((WURZEL / "tests" / "referenz" / "kw48.json").read_text(encoding="utf-8"))["merkmale"]
    hoehen = {}
    for name, f in referenz.items():
        if (kategorie := name.split()[0]) in {*LINIENHOEHE, "PLATEAU_KANTEN"}:
            hoehen.setdefault(kategorie, []).append(hoehe(_merkmal(1, kategorie, **f["kennzahlen"])))
    assert hoehen.keys() == {*LINIENHOEHE, "PLATEAU_KANTEN"} and all(3 < h < 40 for x in hoehen.values() for h in x)

    assert hoehe(_merkmal(1, "OBERWELLEN_TAKTFREQUENZ", linien=[{"anhebung_db": x} for x in (5.0, 9.0, 22.0)])) == 9.0
    assert hoehe(_merkmal(1, "PLATEAU_KANTEN", kanten=[{"db": -6.6}, {"db": 5.0}], notches=[{"tiefe_db": 8.0}])) == 6.6
    assert hoehe(_merkmal(1, "WETTERBEZUG")) is None                                              # neither lines nor edges


def test_hoehe_des_stoerbilds_nach_dauer():
    """The highest finding of each active measurement, over these the median: two strong findings that show for an hour do not
    stand for the pattern, nor does the weak one that lasts longest."""
    from enams.stoerbilder import Stoerbild, bewerte
    sb = Stoerbild("A", [_merkmal(nr, "RASTERSTOERER", (0, bis), anhebung_db=db)
                         for nr, (bis, db) in enumerate([(6, 20.0), (6, 18.0), (100, 8.0), (150, 5.0)], 1)])
    bewerte([sb], lambda lo, hi: None, [T0 + i * SCHRITT for i in range(432)], 10)
    assert sb.hoehe_db == 8.0


# ---------- helpers that judge whole days ----------

def test_ganze_tage_und_ihre_bereiche():
    from enams.zeitreihen import ganze_tage, tagesbereiche
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 4) if not (t.day == 24 and t.hour < 12 or t.day == 25 and t.hour >= 12)][1:]
    zeiten.remove(dt.datetime(2026, 11, 24, 12, tzinfo=UTC))                          # 71 of 144; on the 25th exactly half
    ganze, uebrige = ganze_tage(zeiten, 10)
    assert [d.day for d in ganze] == [23, 25, 26] and [d.day for d in uebrige] == [24]
    assert tagesbereiche(ganze) == _tage((23, 24), (25, 27)) and tagesbereiche([]) == []


def _mit_luecken(tage, *ohne, raster_min=10):
    """Days from 2026-11-23; of the days ohne only the first six hours."""
    return [t for t in _zeiten(T0.date(), tage, raster_min) if t.day not in ohne or t.hour < 6]


def test_kanten_zeitbereich_sind_die_ausgewerteten_tage(cfg):
    """Up to 0.1.3 the time range reached from the first to the last judged day, including the days without judgement between."""
    from enams.helfer import kanten
    from enams.merkmale import ohne_urteil
    for ohne, bereiche, uebrige in (((24, 27), [(23, 24), (25, 27)], [(24, 25), (27, 28)]), ((), [(23, 28)], [])):
        zeiten = _mit_luecken(5, *ohne, raster_min=60)
        k = _kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten, lambda f, t: np.where((f >= 8.0e6) & (f < 9.2e6), 8.0, 0.0)))
        k.raster_min = 60
        f, = kanten.pruefe(k)
        assert f.spans == _tage(*bereiche) and ohne_urteil(f) == _tage(*uebrige)
        assert ("nicht_ausgewertet" in f.kennzahlen) == bool(ohne)


def test_neigung_nennt_nicht_ausgewertete_tage(cfg):
    from enams.helfer import breitband
    from enams.merkmale import ohne_urteil
    zeiten = _mit_luecken(3, 24)
    k = _kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten, lambda f, t: 18 - 10 * np.log10(f / 1.5e6)))
    neigung = [f for f in breitband.pruefe(k) if f.kategorie == "BREITBAND_NEIGUNG"]
    assert [f.spans for f in neigung] == [_tage((23, 24)), _tage((25, 26))]
    assert all(ohne_urteil(f) == _tage((24, 25)) for f in neigung)


def test_tagesgang_nennt_nicht_ausgewertete_tage_und_naechte(cfg):
    """Day 24 has six hours of data. Photovoltaics: the helper says nothing about this day. Lighting: nothing about the night that
    begins on it, nor about the one before the first day, whose switching on nobody measured. Timer: nothing about the evening."""
    from enams.helfer import tagesgang
    from enams.merkmale import ohne_urteil
    from enams.referenz import sonnenhoehe, sonnenzeiten_utc
    lat, lon = STANDORT["lat"], STANDORT["lon"]
    zeiten = _mit_luecken(5, 24)
    pv = [10 + 30 * max(np.sin(np.radians(sonnenhoehe(t, lat, lon))), 0) for t in zeiten]
    f, = tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, pv)))
    assert f.kategorie == "SOLAR_WECHSELRICHTER" and ohne_urteil(f) == _tage((24, 25))

    def nacht(tag):
        d = dt.date(2026, 11, tag)
        return sonnenzeiten_utc(d, lat, lon)[1], sonnenzeiten_utc(d + dt.timedelta(days=1), lat, lon)[0]
    licht = [16 if any(a <= t < b for a, b in map(nacht, range(22, 28))) else 10 for t in zeiten]
    f, = tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, licht)))
    assert f.kategorie == "DAEMMERUNGSSTOERER"
    assert f.spans == [nacht(tag) for tag in (23, 25, 26, 27)] and ohne_urteil(f) == [nacht(22), nacht(24)]

    f, = tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, [16 if t.hour in (17, 18) else 10 for t in zeiten])))
    abend = {tag: (dt.datetime(2026, 11, tag, 17, tzinfo=UTC), dt.datetime(2026, 11, tag, 19, tzinfo=UTC)) for tag in range(23, 28)}
    assert f.kategorie == "WIEDERKEHRENDER_STOERER" and (f.kennzahlen["tage_aktiv"], f.kennzahlen["tage"]) == (4, 4)
    assert f.spans == [abend[tag] for tag in (23, 25, 26, 27)] and ohne_urteil(f) == [abend[24]]


# ---------- report and language model ----------

def test_lange_aktive_je_kategorie_eine_zeile():
    """Single carriers would otherwise fill the Executive Summary and push the comb down."""
    from enams.bericht.erzeugen import _lange_aktive
    zeilen = [{"kennung": k, "hauptkategorie": kat, "lange_aktiv": lange, "hoehe_db": h} for k, kat, lange, h in (
        ("A", "Wetterbezug", True, None), ("B", "Träger", True, 9.0), ("C", "Kamm", True, 8.0), ("D", "Träger", True, 14.0),
        ("E", "Kamm", False, 30.0), ("F", "Träger", True, 12.0))]
    assert [(z["kennung"], z["auch"]) for z in _lange_aktive(zeilen)] == [("D", ["F", "B"]), ("C", []), ("A", [])]
    assert _lange_aktive(zeilen[4:5]) == []


def _tagesdatei(ordner, stuecke, rauschen_db, aendere):
    """Day file 2026-11-23 in the format of the device: noise floor 10 dB(µV/m) with DCF77 in pieces of the spectrum (lowest
    frequency, number of bins); aendere(f, values) adds the interference (bins × 144 measurements)."""
    f = np.concatenate([lo + BIN * np.arange(n) for lo, n in stuecke])
    werte = np.random.default_rng(1).normal(10, rauschen_db, (f.size, 144))
    werte[np.argmin(np.abs(f - 77.5e3))] = 60.0
    aendere(f, werte)
    tabelle = pd.DataFrame(werte, index=f, columns=[f"{i // 6:02d}:{i % 6}0" for i in range(144)])
    with zipfile.ZipFile(ordner / "999_2026-11-23.zip", "w") as z:
        z.writestr("RSFS999_2026-11-23_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
        z.writestr("PSFS999_2026-11-23.csv", ";00:00\n")


def _linien(f, werte, mhz, pegel, zeit=slice(None)):
    """Sets single lines to a level."""
    for x in mhz:
        werte[np.argmin(np.abs(f - x * 1e6)), zeit] = pegel


def _bericht(tmp_path, monkeypatch, cfg, band):
    """Report on the day file in tmp_path, without diagrams: Executive Summary, section with the patterns, and what the language
    model gets (system instruction, input)."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    c, anfragen = copy.deepcopy(cfg), []
    c["language_model"]["enabled"], c["cache"]["directory"] = True, str(tmp_path / "cache")

    def anfrage(p, system, nutzer):
        anfragen.append((system, json.loads(nutzer.split("\n", 1)[1])))
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": ["A"], "abschnitte": ["3.1"]}       # A: valid in every report here
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e] * 2}, "modell": "test"}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    e = erzeuge(Auftrag(tageszips=tmp_path, von=T0.date(), bis=T0.date(), ausgabe=tmp_path / "aus", cfg=c, baender=[band],
                        rohdaten_zip=False, pdf=False))
    seite = re.sub(r' data-erklaerung="[^"]*"', "", e.dateien["html"].read_text(encoding="utf-8"))
    (system, eingabe), = anfragen
    return seite.split('id="zusammenfassung"')[1].split('id="inhalt"')[0], seite.split('id="stoerbilder"')[1], system, eingabe


def _text(teil):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", teil)).split())


def _tabelle(seite, spalte):
    """Cell texts of the rows below the header of the first table with this column; None: no such table."""
    for t in re.findall(r"<table.*?</table>", seite, re.S):
        kopf, *zeilen = [[_text(z) for z in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr.*?</tr>", t, re.S)]
        if spalte in kopf:
            return zeilen
    return None


@pytest.mark.parametrize("traeger, geschaltet", [(True, True), (True, False), (False, True)])
def test_bericht_zeigt_dauernd_aktive_als_eigene_gruppe(tmp_path, monkeypatch, cfg, ohne_diagramme, traeger, geschaltet):
    """Window of DCF77 and 80 m; two carriers all day, broadband source 12:00–14:00."""
    def stoerer(f, werte):
        if traeger:
            _linien(f, werte, [3.6123], 24)
            _linien(f, werte, [3.7171], 28)
        if geschaltet:
            werte[f > 1e6, 72:84] += 6
    _tagesdatei(tmp_path, ((70066.0, 49), (3.499e6, 990)), 1.5, stoerer)
    summary, abschnitt, system, eingabe = _bericht(tmp_path, monkeypatch, cfg, "80 m")
    schalter = "C" if traeger else "A"

    # Executive Summary: ranked patterns first, below them one row for both carriers; no group without patterns
    ohne_wert = "Dauernd oder lange aktiv, Priorität offen"
    assert _tabelle(summary, "Priorität") == (
        [[schalter, "■ Geschalteter Breitbandstörer", "3,5–3,8", "23.11. 12:00–14:00", "12 (2 h × 6,0 dB)"]] if geschaltet else None)
    assert _tabelle(summary, ohne_wert) == (
        [["A", "■ Schmalbandiger Dauerträger auch B", "3,715–3,719", "100 %", "18,0 dB"]] if traeger else None)
    assert ("Geordnet nach Priorität" in _text(summary)) == geschaltet and ("Offen: Es fehlen" in _text(summary)) == traeger
    assert "ließ sich eine Priorität bestimmen" not in _text(summary)

    # table of all patterns
    erwartet = {**({"A": "offen 24,0 h Höhe 18,0 dB", "B": "offen 24,0 h Höhe 14,0 dB"} if traeger else {}),
                **({schalter: "12 2,0 h 6,0 dB"} if geschaltet else {})}
    assert {z[0].split()[0]: z[-1] for z in _tabelle(abschnitt, "Störbild, Kategorie und Beschreibung")} == erwartet
    assert ("„offen“ : Das Störbild ist dauernd oder viele Stunden am Stück aktiv" in _text(abschnitt)) == traeger

    # language model: height instead of rise, and the rule how to read it
    werte = {s["kennung"]: {k: s.get(k) for k in ("lange_aktiv", "aktiv_prozent", "hoehe_db", "erhoehung_db", "prioritaet_dbh")}
             for s in eingabe["stoerbilder"]}
    lange = {"lange_aktiv": True, "aktiv_prozent": 100, "erhoehung_db": None, "prioritaet_dbh": None}
    assert werte == {**({"A": {**lange, "hoehe_db": 18.0}, "B": {**lange, "hoehe_db": 14.0}} if traeger else {}),
                     **({schalter: {"lange_aktiv": None, "aktiv_prozent": None, "hoehe_db": None, "erhoehung_db": 6.0,
                                    "prioritaet_dbh": 12}} if geschaltet else {})}
    assert "lange_aktiv = true" in system and "schreibe nie, ihre Priorität sei niedrig" in system


@pytest.mark.parametrize("geschaltet", [True, False])
def test_bericht_ohne_prioritaet_bei_nicht_messbarer_erhoehung(tmp_path, monkeypatch, cfg, ohne_diagramme, geschaltet):
    """Long-wave range and 80 m: four lines of a switching power supply 16:00–19:00, 20 dB high, that do not raise the noise floor
    between them, and a broadband source 12:00–14:00. The lines are not ranked; the report shows their height."""
    def stoerer(f, werte):
        _linien(f, werte, 0.0234 * np.arange(4, 8), 30, slice(96, 114))
        if geschaltet:
            werte[f > 1e6, 72:84] += 6
    _tagesdatei(tmp_path, ((66.0e3, 440), (3.499e6, 990)), 1.5, stoerer)
    summary, abschnitt, system, eingabe = _bericht(tmp_path, monkeypatch, cfg, "80 m")
    linien = "B" if geschaltet else "A"

    # Executive Summary: only the broadband source is ranked; without it there is no table and no note on its columns
    ohne = f"Keine Priorität haben Störbilder ohne messbare Erhöhung (unter 1,0 dB): {linien}."
    assert _tabelle(summary, "Priorität") == (
        [["A", "■ Geschalteter Breitbandstörer", "3,5–3,8", "23.11. 12:00–14:00", "12 (2 h × 6,0 dB)"]] if geschaltet else None)
    assert ohne in _text(summary) and ("(n×) = n getrennte Bereiche" in _text(summary)) == geschaltet
    assert ("Für keines der Störbilder ließ sich eine Priorität bestimmen." in _text(summary)) != geschaltet

    # table of all patterns: row of its own, the height tells that the lines are strong
    zeilen = {z[0].split()[0]: z[-1] for z in _tabelle(abschnitt, "Störbild, Kategorie und Beschreibung")}
    assert zeilen == {**({"A": "12 2,0 h 6,0 dB"} if geschaltet else {}), linien: "– 3,0 h 0,0 dB Höhe 20,0 dB"}
    assert "Ohne messbare Erhöhung , das heißt unter 1,0 dB, hat ein Störbild keine Priorität" in _text(abschnitt)
    assert "Kämme ohne messbare Erhöhung" not in _text(abschnitt) and ("Beispiel Störbild A: 2,0 h" in _text(abschnitt)) == geschaltet

    # language model: full entry, unlike the combs of the collective row
    assert eingabe["stoerbilder"][-1].keys() == {"kennung", "kategorien", "merkmale", "zeitbereiche_utc", "frequenz_mhz", "grundlage",
                                                 "dauer_h", "erhoehung_db", "prioritaet_dbh", "ohne_messbare_erhoehung", "hoehe_db"}
    werte = {s["kennung"]: {k: s.get(k) for k in ("ohne_messbare_erhoehung", "hoehe_db", "erhoehung_db", "prioritaet_dbh")}
             for s in eingabe["stoerbilder"]}
    assert werte.pop(linien) == {"ohne_messbare_erhoehung": True, "hoehe_db": 20.0, "erhoehung_db": 0.0, "prioritaet_dbh": None}
    assert list(werte.values()) == [{"ohne_messbare_erhoehung": None, "hoehe_db": None, "erhoehung_db": 6.0, "prioritaet_dbh": 12}] * geschaltet
    assert "- ohne_messbare_erhoehung = true: Das Störbild hebt den Rauschboden nicht messbar an" in system
    assert eingabe["kennzahlen"]["kaemme_ohne_messbare_erhoehung"] == 0
