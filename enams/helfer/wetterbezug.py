"""Helfer 'wetterbezug': Pegel je Band gegen das Wetter am Einsatzort (Muster M9).

Stündliche Werte: Residuum des Bandpegels (Pegel − Median derselben Tageszeit, Median je Stunde) gegen das Residuum
der Wettergröße (Wert − Median derselben Stunde über alle Tage). So zählen nur Abweichungen vom üblichen Tagesgang;
Luftfeuchte und Ausbreitung haben beide einen Tagesgang, der sonst eine Scheinkorrelation ergäbe. Von beiden Reihen wird
zusätzlich der gleitende Median über hochpass_h Stunden abgezogen: Langsame Änderungen über Tage (Wetterlagen, Ausbreitung,
neue Geräte) ergäben sonst bei wenigen unabhängigen Werten scheinbare Zusammenhänge; es zählen Abweichungen über Stunden.
- Bewölkung, Luftfeuchte, Wind: Rangkorrelation nach Spearman; Merkmal ab |r| ≥ min_r bei mindestens min_stunden
  Wertepaaren.
- Niederschlag: Median in Stunden mit Regen (≥ 0,1 mm) minus Median in trockenen Stunden; Merkmal ab regen_schwelle_db
  bei mindestens min_regenstunden Regenstunden.
Feuchte- oder regenabhängige Störungen sprechen für Isolatoren und Freileitungen, Bewölkung für Photovoltaik (prüfen).
Die Wetterdaten sind eine Abschätzung aus der nächsten Wetterstation bzw. einem Modell, nicht am Messort gemessen.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, basislinie, nanmedian, z
from . import helfer

STANDARD = {"min_r": 0.5, "min_stunden": 48, "regen_schwelle_db": 3.0, "min_regenstunden": 6, "hochpass_h": 24}
GROESSEN = {"bewoelkung": "Bewölkung", "feuchte": "Luftfeuchte", "wind": "Wind"}


def hochpass(werte: dict[dt.datetime, float], stunden: int) -> dict[dt.datetime, float]:
    """Wert minus Median der Werte im Fenster ± stunden/2 (nur vorhandene Stunden)."""
    t = sorted(werte)
    x = np.array([werte[s] for s in t])
    zeit = np.array([s.timestamp() for s in t])
    halb = stunden * 1800
    out = {}
    for i, s in enumerate(t):
        m = np.abs(zeit - zeit[i]) <= halb
        if m.sum() >= stunden / 2:
            out[s] = float(x[i] - np.median(x[m]))
    return out


def stundenwerte(zeiten: list[dt.datetime], werte: np.ndarray) -> dict[dt.datetime, float]:
    je: dict[dt.datetime, list[float]] = {}
    for t, v in zip(zeiten, werte):
        if not np.isnan(v):
            je.setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(v)
    return {t: float(np.median(v)) for t, v in je.items()}


def wetter_residuen(stunden: list[dict], groesse: str) -> dict[dt.datetime, float]:
    werte = [(s["zeit"], s.get(groesse)) for s in stunden if s.get(groesse) is not None]
    if len(werte) < 2:
        return {}
    je_stunde: dict[int, list[float]] = {}
    for t, v in werte:
        je_stunde.setdefault(t.hour, []).append(float(v))
    med = {h: float(np.median(v)) for h, v in je_stunde.items()}
    return {t: float(v) - med[t.hour] for t, v in werte}


def bezug(pegel: dict[dt.datetime, float], stunden: list[dict], p: dict) -> list[dict]:
    from scipy.stats import spearmanr
    out = []
    pegel = hochpass(pegel, p["hochpass_h"])
    for g, name in GROESSEN.items():
        w = hochpass(wetter_residuen(stunden, g), p["hochpass_h"])
        t = sorted(set(pegel) & set(w))
        if len(t) < p["min_stunden"]:
            continue
        x, y = np.array([pegel[s] for s in t]), np.array([w[s] for s in t])
        if np.std(x) == 0 or np.std(y) == 0:
            continue
        r = float(spearmanr(x, y).statistic)
        if abs(r) >= p["min_r"]:
            out.append({"groesse": name, "r": round(r, 2), "stunden": len(t)})
    regen = {s["zeit"]: (s.get("niederschlag") or 0) >= 0.1 for s in stunden if s.get("niederschlag") is not None}
    nass = [pegel[t] for t in pegel if regen.get(t) is True]
    trocken = [pegel[t] for t in pegel if regen.get(t) is False]
    if len(nass) >= p["min_regenstunden"] and len(trocken) >= p["min_regenstunden"]:
        d = float(np.median(nass) - np.median(trocken))
        if abs(d) >= p["regen_schwelle_db"]:
            out.append({"groesse": "Niederschlag", "differenz_db": round(d, 1), "stunden": len(nass)})
    return out


@helfer("wetterbezug", "0.1.0", "Bandpegel gegen Bewölkung, Luftfeuchte, Wind und Niederschlag (ohne Tagesgang, über Stunden)",
        ("WETTERBEZUG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("wetterbezug", {}).items() if x in STANDARD}, **parameter}
    wetter = getattr(k, "wetter", None)
    if wetter is None or not wetter.stunden:
        return []
    out = []
    for r in bandpegel(k.spektren, k.cfg):
        ok = ~np.isnan(r.pegel)
        if ok.sum() < p["min_stunden"]:
            continue
        zs = [t for t, o in zip(r.zeiten, ok) if o]
        res = r.pegel[ok] - basislinie(zs, r.pegel[ok], k.raster_min)
        befunde = bezug(stundenwerte(zs, res), wetter.stunden, p)
        if not befunde:
            continue
        teile = [f"{b['groesse']} r = {z(b['r'], 2)} ({b['stunden']} h)" if "r" in b else
                 f"bei Regen {z(b['differenz_db'])} dB {'höher' if b['differenz_db'] > 0 else 'niedriger'} ({b['stunden']} h Regen)"
                 for b in befunde]
        text = f"{r.name}: Pegel hängt mit dem Wetter zusammen – {'; '.join(teile)} (Wetter am Einsatzort geschätzt)"
        out.append(mm.Merkmal("Wetterbezug", "info", text, [(zs[0], zs[-1] + dt.timedelta(minutes=k.raster_min))],
                              kategorie="WETTERBEZUG", kennzahlen={**r.kennzahlen, "befunde": befunde}))
    return out
