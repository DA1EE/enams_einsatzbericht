"""Störbilder: Störer-Merkmale mit stark korrelierter Aktivität zusammenfassen (Architektur 7k)."""
import datetime as dt, types
import numpy as np
import pytest

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 11, 23, tzinfo=UTC)
RASTER = dt.timedelta(minutes=10)
ZEITEN = [T0 + RASTER * i for i in range(3 * 144)]                          # drei Tage, lückenlos
KATALOG = {"RASTER": types.SimpleNamespace(art="stoerer", titel="Raster", farbe="#ccc81a"),
           "BREIT": types.SimpleNamespace(art="stoerer", titel="Breitband", farbe="#0667b8"),
           "LUECKE": types.SimpleNamespace(art="datenqualitaet", titel="Lücke")}


def _m(nr, kategorie, *bereiche, bis_mhz=None):
    from enams.merkmale import Merkmal
    spans = [(T0 + RASTER * a, T0 + RASTER * b) for a, b in bereiche]
    return Merkmal("x", "warnung", "", spans, nr=nr, kategorie=kategorie, von_mhz=bis_mhz and bis_mhz - 0.3, bis_mhz=bis_mhz)


def test_kennung_wie_tabellenspalten():
    from enams.stoerbilder import kennung
    assert [kennung(n) for n in (1, 2, 26, 27, 28, 52, 53, 702, 703)] == ["A", "B", "Z", "AA", "AB", "AZ", "BA", "ZZ", "AAA"]
    with pytest.raises(ValueError):
        kennung(0)


def test_gekoppelte_merkmale_ein_stoerbild_unabhaengige_einzeln():
    from enams.stoerbilder import bilde, zuordnung
    m = [_m(1, "RASTER", (10, 20), (160, 170), (300, 310), bis_mhz=3.8),     # schaltet dreimal …
         _m(2, "BREIT", (10, 20), (160, 171), (300, 310), bis_mhz=7.2),      # … gleichzeitig mit 1
         _m(3, "LUECKE", (10, 20)),                                          # keine Störer: kein Störbild
         _m(4, "RASTER", (50, 60), (200, 215), bis_mhz=14.3),                # unabhängig
         _m(5, "BREIT", (12, 18), bis_mhz=21.4)]                             # nur einmal, kurz: Korrelation mit 1 zu klein
    sb = bilde(m, KATALOG, set(ZEITEN))
    assert [(x.kennung, x.nummern) for x in sb] == [("A", [1, 2]), ("B", [4]), ("C", [5])]
    assert sb[0].korrelation_min == pytest.approx(0.983, abs=0.001) and sb[1].korrelation_min is None
    assert sb[0].aktive_messungen == 31 and sb[0].spans[1] == (T0 + RASTER * 160, T0 + RASTER * 171)
    assert zuordnung(sb) == {1: "A", 2: "A", 4: "B", 5: "C"}


def test_schwelle_aus_konfiguration_und_keine_ketten():
    """1–2 und 2–3 hoch korreliert, 1–3 nicht: vollständige Verknüpfung fasst keine Kette zusammen."""
    from enams.stoerbilder import bilde, korrelation, aktivitaet
    m = [_m(1, "RASTER", (0, 10)), _m(2, "RASTER", (0, 14)), _m(3, "RASTER", (4, 14))]
    r = korrelation(aktivitaet(m, ZEITEN))
    assert r[0, 1] > 0.8 and r[1, 2] > 0.8 and r[0, 2] < 0.8
    assert [x.nummern for x in bilde(m, KATALOG, ZEITEN)] == [[1, 2], [3]]
    assert [x.nummern for x in bilde(m, KATALOG, ZEITEN, {"interference_patterns": {"correlation_min": 0.3}})] == [[1, 2, 3]]
    assert [x.nummern for x in bilde(m, KATALOG, ZEITEN, {"interference_patterns": {"correlation_min": 0.99}})] == [[1], [2], [3]]


def test_ohne_aenderung_nicht_zuzuordnen():
    """Dauerhaft aktive Merkmale (und solche ohne Messung im Zeitbereich) haben keine bestimmbare Korrelation."""
    from enams.stoerbilder import bilde
    m = [_m(1, "RASTER", (0, 432)), _m(2, "BREIT", (0, 432)), _m(3, "RASTER", (500, 510))]
    assert [x.nummern for x in bilde(m, KATALOG, ZEITEN)] == [[1], [2], [3]]
    assert bilde([], KATALOG, ZEITEN) == [] and bilde([_m(1, "LUECKE", (0, 5))], KATALOG, ZEITEN) == []


def test_nur_gemessene_zeitpunkte_zaehlen():
    """Ein Zeitbereich in einer Messlücke trägt nichts zur Korrelation bei."""
    from enams.stoerbilder import bilde
    gemessen = [t for i, t in enumerate(ZEITEN) if not 100 <= i < 140]
    m = [_m(1, "RASTER", (10, 20), (100, 140)), _m(2, "BREIT", (10, 20))]
    assert [x.nummern for x in bilde(m, KATALOG, ZEITEN)] == [[1], [2]]
    assert [x.nummern for x in bilde(m, KATALOG, gemessen)] == [[1, 2]]


def test_viele_stoerbilder_nach_z_weiter_mit_aa():
    from enams.stoerbilder import bilde
    m = [_m(i, "RASTER", (i * 10, i * 10 + 3)) for i in range(1, 31)]
    assert [x.kennung for x in bilde(m, KATALOG, ZEITEN)][24:] == ["Y", "Z", "AA", "AB", "AC", "AD"]


def test_diagramme_zeigen_stoerbild_statt_stoerer_merkmalen():
    from enams.stoerbilder import bilde, fuer_diagramme
    from enams.bericht.diagramme import _marken
    m = [_m(1, "RASTER", (10, 20), (160, 170), bis_mhz=3.8), _m(2, "BREIT", (10, 20), (160, 170), bis_mhz=7.2),
         _m(3, "LUECKE", (30, 40))]
    sb = bilde(m, KATALOG, ZEITEN)
    sb[0].im_bericht = True
    eintraege = fuer_diagramme(m, sb)
    assert [getattr(e, "kennung", None) or e.nr for e in eintraege] == [3, "A"]
    im_80m = _marken(eintraege, 3.5e6, 3.8e6)
    assert [(text, farbe) for text, *_, farbe in im_80m] == [("3", None), ("A", sb[0].farbe)]
    text, spans, bereiche, schwere, _ = im_80m[1]
    assert bereiche == [(3.5e6, 3.8e6)] and len(spans) == 2              # im 80-m-Diagramm nur der Anteil von Merkmal 1
    assert [t for t, *_ in _marken(eintraege, 21.0e6, 21.45e6)] == ["3"]   # Störbild A betrifft 15 m nicht


def test_marken_der_frequenzachse_je_band():
    """Second frequency axis: ticks at the lines of a finding, a bracket over a frequency range without single lines. LF lines
    that switch together appear only in the bands with evidence, not in all bands in between."""
    from enams.merkmale import Merkmal
    from enams.modell import Spektren
    from enams.stoerbilder import bilde
    from enams.bericht.diagramme import frequenz_marken
    kz = [{"linien": [{"f_khz": 153.8, "ordnung": 25, "anhebung_db": 20.0}, {"f_khz": 160.0, "ordnung": 26, "anhebung_db": 17.0}],
           "bereiche": [{"von_mhz": 0.1538, "bis_mhz": 0.16}, {"von_mhz": 1.81, "bis_mhz": 2.0}, {"von_mhz": 7.0, "bis_mhz": 7.2}]},
          {"von_mhz": 3.5, "bis_mhz": 3.8, "linien_mhz": [3.51, 3.6]}]
    m = [Merkmal.aus_kennzahlen(x, typ="x", schwere="warnung", spans=[(T0 + RASTER * a, T0 + RASTER * (a + 10))], nr=nr, kategorie="RASTER")
         for nr, a, x in zip((1, 2), (10, 60), kz)]
    sb = bilde(m, KATALOG, ZEITEN)

    def marken(lo, hi):
        f = np.arange(lo * 1e6, hi * 1e6, 305.173)
        pegel = 10 + 12.0 * (np.abs(np.subtract.outer(f, [3.51e6, 3.6e6])).min(axis=1) < 153)          # both lines stand out
        sp = Spektren(999, "RMS", f, ZEITEN[:144], np.tile(pegel[:, None], (1, 144)), 305.173, "test")
        return [(x["kennung"], x["linien"], x["bereiche"]) for x in frequenz_marken(sb, lo * 1e6, hi * 1e6, T0, ZEITEN[-1], sp)]
    a, b = (next(x.kennung for x in sb if x.nummern == [nr]) for nr in (1, 2))
    assert marken(1.81, 2.0) == [(a, [], [(1.81e6, 2.0e6)])] and marken(7.0, 7.2) == [(a, [], [(7.0e6, 7.2e6)])]
    assert marken(3.5, 3.8) == [(b, [3.51e6, 3.6e6], [])]                  # Merkmal 1 reicht nicht über die Lücke dazwischen
    assert marken(14.0, 14.35) == []


def test_ueberdeckung_der_frequenzbereiche():
    from enams.stoerbilder import ueberdeckung
    assert ueberdeckung([(3.5, 3.8)], [(3.5, 3.8)]) == pytest.approx(1.0)
    assert ueberdeckung([(28.0, 29.6)], [(28.4, 29.7)]) == pytest.approx(1.2 / 1.7)
    assert ueberdeckung([(3.5, 3.8)], [(7.0, 7.2)]) == 0.0
    assert ueberdeckung([(1.81, 2.0), (3.5, 3.8)], [(3.5, 3.8)]) == pytest.approx(0.3 / 0.49)


def test_wiederkehrende_ereignisse_ein_stoerbild():
    """Abendlicher Störer in 80 m an drei Tagen, am zweiten Tag gleichzeitig in 40 m: ein Störbild über alle Tage.
    Gleiche Kategorie in anderem Band oder ohne Frequenzbereich: kein Zusammenhang."""
    from enams.stoerbilder import bilde, begruendung
    m = [_m(1, "BREIT", (108, 126), bis_mhz=3.8),                          # 23.11. 18:00–21:00, 80 m
         _m(2, "BREIT", (252, 270), bis_mhz=3.8),                          # 24.11., 80 m …
         _m(3, "BREIT", (252, 270), bis_mhz=7.2),                          # … gleichzeitig 40 m
         _m(4, "RASTER", (260, 262), bis_mhz=29.7),                        # anderes Muster, kurz
         _m(5, "BREIT", (396, 414), bis_mhz=3.8),                          # 25.11., 80 m
         _m(6, "BREIT", (400, 401), bis_mhz=14.3),                         # gleiche Kategorie, anderes Band
         _m(7, "RASTER", (50, 52)), _m(8, "RASTER", (300, 302))]           # ohne Frequenzbereich
    sb = bilde(m, KATALOG, ZEITEN)
    assert [(x.kennung, x.nummern) for x in sb] == [("A", [1, 2, 3, 5]), ("B", [4]), ("C", [6]), ("D", [7]), ("E", [8])]
    a = sb[0]
    assert a.gleichzeitig == [[2, 3]] and a.korrelation_min == pytest.approx(1.0)
    assert a.wiederkehrend == [{"kategorie": "BREIT", "merkmale": [1, 2, 5], "tage": 3}]
    assert begruendung(a, lambda k: KATALOG[k].titel) == ["gleichzeitig: Merkmale 2, 3 (r ≥ 1,00)",
                                                          "wiederkehrend: Breitband, 3 Merkmale an 3 Tagen"]
    assert begruendung(sb[1]) == ["unabhängig"]
    aus = bilde(m, KATALOG, ZEITEN, {"interference_patterns": {"recurrence": False}})
    assert [x.nummern for x in aus][:4] == [[1], [2, 3], [4], [5]]


def test_farbe_der_hauptkategorie_und_schrift():
    from enams.stoerbilder import bilde, schriftfarbe
    m = [_m(1, "RASTER", (10, 20), bis_mhz=3.8), _m(2, "BREIT", (10, 20), bis_mhz=7.2), _m(3, "BREIT", (10, 20), bis_mhz=14.3)]
    sb = bilde(m, KATALOG, ZEITEN)
    assert len(sb) == 1 and sb[0].hauptkategorie == "BREIT" and sb[0].farbe == "#0667b8"   # zwei von drei Merkmalen
    assert schriftfarbe("#0667b8") == "#ffffff" and schriftfarbe("#ccc81a") == "#000000"


def test_prioritaet_dauer_mal_erhoehung_ruhepegel_davor_und_danach():
    """Geschalteter Störer am ersten Abend 18–21 Uhr, +8 dB. An den anderen Abenden ist das Band voll (Contest, +20 dB):
    Ruhepegel aus den Messungen vor dem Einschalten und nach dem Ausschalten, nicht aus denselben Uhrzeiten."""
    from enams.stoerbilder import bilde, bewerte
    stoerer = _m(1, "BREIT", (108, 126), bis_mhz=3.8)                      # 18:00–21:00, 3 h
    ohne_frequenz = _m(2, "RASTER", (300, 301))
    sb = bilde([stoerer, ohne_frequenz], KATALOG, ZEITEN)
    reihe = {t: 10.0 + (8.0 if 108 <= i < 126 else 0.0) + (20.0 if i >= 144 and 108 <= i % 144 < 126 else 0.0)
             for i, t in enumerate(ZEITEN)}
    aufrufe = []

    def pegel(lo, hi):
        aufrufe.append((lo, hi))
        return reihe if hi == 3.8 else None
    bewerte(sb, pegel, ZEITEN, 10)
    a, b = sb
    assert (a.dauer_h, a.erhoehung_db, a.prioritaet_dbh) == (3.0, 8.0, 24)
    assert (b.dauer_h, b.erhoehung_db, b.prioritaet_dbh) == (pytest.approx(1 / 6, abs=0.01), None, None)
    assert len(aufrufe) == 1 and a.kennzahlen["prioritaet_dbh"] == 24


def test_prioritaet_ruhepegel_je_uhrzeit_und_ohne_anstieg():
    """Ohne Messungen davor und danach: Ruhepegel derselben Uhrzeit an anderen Tagen (abends ohnehin +5 dB, Ausbreitung).
    Sinkt der Pegel statt zu steigen, ist die Erhöhung 0 (gemessen bleibt im Protokoll); eine Priorität gibt es dann nicht."""
    from enams.stoerbilder import bilde, bewerte
    zeiten = [t for i, t in enumerate(ZEITEN) if not (96 <= i < 108 or 126 <= i < 138)]
    abend = lambda i: 108 <= i % 144 < 126                                  # noqa: E731
    reihe = {t: 10.0 + (5.0 if abend(i) else 0.0) + (8.0 if 108 <= i < 126 else 0.0) for i, t in enumerate(ZEITEN)}
    sb = bilde([_m(1, "BREIT", (108, 126), bis_mhz=3.8)], KATALOG, zeiten)
    bewerte(sb, lambda lo, hi: reihe, zeiten, 10)
    assert (sb[0].erhoehung_db, sb[0].prioritaet_dbh) == (8.0, 24)       # nicht 13 dB gegenüber dem Tagesmittel
    reihe = {t: 10.0 - (3.0 if 108 <= i < 126 else 0.0) for i, t in enumerate(ZEITEN)}
    sb = bilde([_m(1, "BREIT", (108, 126), bis_mhz=3.8)], KATALOG, ZEITEN)
    bewerte(sb, lambda lo, hi: reihe, ZEITEN, 10)
    assert (sb[0].erhoehung_roh_db, sb[0].erhoehung_db, sb[0].prioritaet_dbh) == (-3.0, 0.0, None)


def test_dcf77_ohne_stoerbilder():
    from enams.stoerbilder import bilde, fuer_diagramme
    from enams.bericht.diagramme import dcf77_kennzeichen
    m = [_m(1, "RASTER", (10, 20), (160, 170), bis_mhz=3.8), _m(2, "BREIT", (10, 20), (160, 170), bis_mhz=7.2),
         _m(3, "LUECKE", (30, 40))]
    sb = bilde(m, KATALOG, ZEITEN)
    sb[0].im_bericht = True
    eintraege = fuer_diagramme(m, sb)
    assert len(eintraege) == 2
    assert [e.nr for e in dcf77_kennzeichen(eintraege)] == [3]           # nur das Merkmal mit Nummer, kein Störbild A
