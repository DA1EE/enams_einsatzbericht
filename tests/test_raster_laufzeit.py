"""Helfer raster 0.6.1: schnellere Rechenwege mit unverändertem Ergebnis (Gruppieren fortlaufend, Suche in Blöcken)."""
import datetime as dt
import numpy as np
import pytest
from enams.helfer import raster

START = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)


def _treffer(n: int, seed: int) -> list:
    """Kämme mit wechselnder Stufe (d, d/2, d/3, 2d) in überlappenden Bereichen, dazu bekannte Raster."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        d = rng.choice([86.03, 15.96, 40.2]) * rng.choice([1, 1, 1 / 2, 1 / 3, 2]) * (1 + rng.normal(0, 1e-3))
        von = float(rng.uniform(1.5, 25))
        e = {"abstand_khz": round(float(d), 3), "von_mhz": von, "bis_mhz": von + float(rng.uniform(0.3, 3))}
        if rng.random() < 0.7:
            e["toleranz_rel"] = float(rng.uniform(0, 4e-3))
        out.append(("bekannt:MW" if rng.random() < 0.1 else "unbekannt", START + dt.timedelta(minutes=10 * (i // 4)), e))
    return out


def _alles_neu(g, t, e, m):
    """Rechenweg bis 0.6.0: nach jedem Treffer die ganze Gruppe auswerten."""
    g["treffer"].append((t, e, m))
    raster._aktualisiere(g)


@pytest.mark.parametrize("seed", range(6))
def test_gruppieren_fortlaufend_wie_neu_ausgewertet(monkeypatch, seed):
    treffer = _treffer(400, seed)
    neu = raster.gruppiere(treffer, 0.005, 10)
    monkeypatch.setattr(raster, "_anhaengen", _alles_neu)
    assert neu == raster.gruppiere(treffer, 0.005, 10) and sum(len(g) for _, g in neu) == 400


def test_gruppe_nach_wechsel_der_haeufigsten_stufe():
    """Erster Treffer mit dem halben Abstand: Der Grundabstand folgt der Mehrheit."""
    treffer = [("unbekannt", START + dt.timedelta(minutes=10 * i), {"abstand_khz": d, "von_mhz": 3.0, "bis_mhz": 4.0})
               for i, d in enumerate([20.0, 40.0, 40.0, 40.0])]
    (_, g), = raster.gruppiere(treffer, 0.005, 10)
    assert [float(m) for _, _, m in g] == [0.5, 1, 1, 1]


@pytest.mark.parametrize("anzahl, breite", [(0, 5), (1, 10**9), (1000, 7), (64_000, 1)])
def test_bloecke_decken_alle_zeilen_einmal_ab(anzahl, breite):
    assert [i for b in raster._bloecke(anzahl, breite) for i in range(b.start, b.stop)] == list(range(anzahl))


@pytest.mark.parametrize("abstand_khz", [15.96, 86.03])
def test_suche_unabhaengig_von_der_blockgroesse(monkeypatch, abstand_khz):
    rng = np.random.default_rng(3)
    fk = np.sort(np.concatenate([10e6 + abstand_khz * 1e3 * np.arange(20), rng.uniform(10e6, 10e6 + abstand_khz * 20e3, 8)]))
    erh, p = rng.uniform(6, 20, fk.size), {**raster.STANDARD, "min_coherence": 0.2}
    ergebnisse = []
    for groesse in (raster.BLOCK_WERTE, 1, 10**12):                        # 10**12: ein einziger Block wie bis 0.6.0
        monkeypatch.setattr(raster, "BLOCK_WERTE", groesse)
        ergebnisse.append(raster.raster_suche(fk, erh, 305.0, p))
    assert ergebnisse[0] is not None and ergebnisse[0] == ergebnisse[1] == ergebnisse[2]
