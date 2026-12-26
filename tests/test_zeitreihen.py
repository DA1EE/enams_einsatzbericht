"""Shared functions for time series (enams/zeitreihen.py), and the direction of the imports: helpers use the base modules, never
the other way round (Architektur 7i)."""
import ast
import datetime as dt
from pathlib import Path
import numpy as np
import pytest
from enams import zeitreihen as zr
from enams.modell import Spektren
from conftest import WURZEL

T0 = dt.datetime(2026, 11, 23, tzinfo=dt.timezone.utc)
SCHRITT = dt.timedelta(minutes=10)


def _t(*nummern) -> list[dt.datetime]:
    return [T0 + n * SCHRITT for n in nummern]


def _spektren(zeiten, pegel, f0=3.5e6) -> Spektren:
    """Five bins with the same level per measurement."""
    return Spektren(999, "RMS", f0 + np.arange(5) * 300.0, zeiten, np.tile(np.asarray(pegel, float), (5, 1)), 300.0, "test")


# ---------- joining days ----------

def test_doppelter_messzeitpunkt_zaehlt_einmal():
    """Up to 0.51.0 a measurement time that occurs twice ended the evaluation with a ValueError."""
    teile = [_spektren(_t(2, 0, 1), [3, 1, 2]), _spektren(_t(2, 3), [99, 4])]
    r, = zr.bandpegel(teile, {"bands_khz": {}})
    assert r.zeiten == _t(0, 1, 2, 3) and r.pegel.tolist() == [1, 2, 3, 4]            # the first one counts
    u = zr.uebersicht(teile, rundfunk_khz=[(1, 2)])
    assert u.zeiten == _t(0, 1, 2, 3) and np.allclose(np.diff(u.werte, axis=1), 1.0)


def test_bereiche_nach_frequenz_und_ohne_leere_tage():
    b = zr.bereiche_zusammenfuehren([_spektren(_t(0), [7], 7e6), _spektren([], []), _spektren(_t(1), [2]), _spektren(_t(0), [1])])
    assert [x["f"][0] for x in b] == [3.5e6, 7e6]
    assert b[0]["zeiten"] == _t(0, 1) and b[0]["werte"].tolist() == [[1, 2]] * 5 and b[0]["bw"] == 300.0


def test_bandmedian_ohne_gueltigen_wert_ist_nan():
    w = np.array([[1.0, np.nan, -np.inf, np.nan], [2.0, np.nan, -np.inf, 5.0], [9.0, np.nan, -np.inf, 7.0]])
    assert np.array_equal(zr.bandmedian(w), [2.0, np.nan, np.nan, 6.0], equal_nan=True)


def test_mittel_db_mittelt_leistungen():
    m = zr.mittel_db(np.array([[10.0, 10.0], [0.0, np.nan], [np.nan, np.nan], [0.0, 20.0]]))
    assert np.allclose(m, [10.0, 0.0, np.nan, 10 * np.log10(50.5)], equal_nan=True)


# ---------- gaps, runs and ranges ----------

def test_folgt_bis_anderthalb_messschritte():
    assert zr.folgt(T0, T0 + 1.5 * SCHRITT, SCHRITT) and not zr.folgt(T0, T0 + 1.6 * SCHRITT, SCHRITT)


def test_laeufe_enden_an_luecken_in_der_zeit():
    an = np.array([1, 1, 0, 1, 1, 1, 0, 1], bool)
    zeiten = _t(0, 1, 2, 3, 4, 7, 8, 9)                                               # gap between index 4 and 5
    assert zr.laeufe(an, zeiten, SCHRITT) == [(0, 1), (3, 4), (5, 5), (7, 7)]
    assert zr.laeufe(an, zeiten, SCHRITT, 2) == [(0, 1), (3, 4)]
    assert zr.laeufe(np.zeros(8, bool), zeiten, SCHRITT) == []


def test_folgen_fuer_zeiten_tage_und_frequenzen():
    assert zr.folgen(_t(5, 0, 3, 3), 3 * SCHRITT) == [_t(0, 3, 5)]
    assert zr.folgen(_t(0, 4), 3 * SCHRITT) == [_t(0), _t(4)]
    tage = [dt.date(2026, 11, 30), dt.date(2026, 12, 1), dt.date(2026, 12, 3)]
    assert zr.folgen(dict.fromkeys(tage), dt.timedelta(days=1)) == [tage[:2], tage[2:]]
    assert zr.folgen([10.0, 10.3, 11.0], 0.45) == [[10.0, 10.3], [11.0]] and zr.folgen([], 1) == []


@pytest.mark.parametrize("max_luecke, erwartet", [(0, [(0, 2), (3, 4), (6, 7)]), (1, [(0, 4), (6, 7)]), (2, [(0, 7)])])
def test_zeitbereiche_nach_zulaessiger_luecke(max_luecke, erwartet):
    assert zr.zeitbereiche(_t(6, 0, 1, 3), SCHRITT, max_luecke) == [tuple(_t(*x)) for x in erwartet]


def test_vereinigen_verbindet_ueberlappende_und_anstossende():
    assert zr.vereinigen([(5, 6), (0, 2), (2, 3), (1, 1.5)]) == [(0, 3), (5, 6)]
    assert zr.vereinigen([(0, 2), (1, 4), (3, 5)], hoechstens=4) == [(0, 4), (3, 5)] and zr.vereinigen([]) == []


# ---------- edges ----------

def test_kanten_scharf_ohne_luecke_und_ueber_der_schwelle():
    pegel, zeiten = np.array([0.0, 0.1, 0.0, 0.2, 0.1, 6.3, 6.1, 6.2, 6.0, 6.1]), _t(*range(10))
    k, = zr.kanten(pegel, zeiten, SCHRITT, 3.0)
    assert (k["i"], k["beginn"], round(k["sprung"], 1), k["vor"], k["nach"]) == (5, 5, 6.1, 0.1, 6.2)
    assert zr.kanten(pegel, zeiten, SCHRITT, 6.5) == []
    assert zr.kanten(pegel, _t(*range(5), *range(6, 11)), SCHRITT, 3.0) == []         # gap at the edge
    rampe = np.array([0.0] * 5 + [1.0, 2.0, 3.0, 4.0, 5.0] + [6.0] * 5)
    assert zr.kanten(rampe, _t(*range(15)), SCHRITT, 2.5) == []                       # gradual
    assert zr.kanten(rampe, _t(*range(15)), SCHRITT, 2.5, min_steilheit=0.0)


# ---------- text ----------

def test_zahlenformat():
    assert [zr.z(3.14159), zr.z(-2.5, 2), zr.z(12.6, 0)] == ["3,1", "−2,50", "13"]


def test_zahlenformat_steht_nur_an_einer_stelle():
    """Decimal comma: only zeitreihen.z; the day files need it for the device format, the diagram for the names of the bandwidths."""
    stellen = {p.relative_to(WURZEL / "enams").as_posix() for p in (WURZEL / "enams").rglob("*.py")
               if any(x in p.read_text() for x in ('replace(".", ",")', "replace('.', ',')"))}
    assert stellen == {"zeitreihen.py", "quellen/tagesdateien.py", "bericht/diagramme.py"}


# ---------- direction of the imports ----------

NUTZEN_HELFER = {"erkenner", "wissen", "bericht.erzeugen"}      # register the helpers or show what they compared
HELFER_UNTEREINANDER = {("dauertraeger", "raster")}             # uses the combs, a result of the other helper


def _importe(pfad: Path) -> set[str]:
    """Modules of the package that the file imports, also within functions, e.g. "helfer.raster" or "zeitreihen"."""
    paket = ("enams", *pfad.relative_to(WURZEL / "enams").parts[:-1])
    out = set()
    for n in ast.walk(ast.parse(pfad.read_text())):
        if isinstance(n, ast.Import):
            namen = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            basis = ".".join((*(paket[:len(paket) - n.level + 1] if n.level else ()), *filter(None, [n.module])))
            namen = [basis, *(f"{basis}.{a.name}" for a in n.names)]
        else:
            continue
        out |= {x.removeprefix("enams.") for x in namen if x.startswith("enams.")}
    return out


def test_grundmodule_importieren_keine_helfer():
    gefunden = set()
    for p in (WURZEL / "enams").rglob("*.py"):
        name = ".".join(p.relative_to(WURZEL / "enams").with_suffix("").parts)
        if not name.startswith("helfer.") and any(x.split(".")[0] == "helfer" for x in _importe(p)):
            gefunden.add(name)
    assert gefunden == NUTZEN_HELFER


def test_helfer_importieren_einander_nur_fuer_ergebnisse():
    ordner = WURZEL / "enams" / "helfer"
    helfer = {p.stem for p in ordner.glob("[!_]*.py")}
    assert {(h, x.split(".")[1]) for h in helfer for x in _importe(ordner / f"{h}.py")
            if x.startswith("helfer.") and x.split(".")[1] in helfer} == HELFER_UNTEREINANDER
