"""Helfer 'wetterbezug': Pegel je Band gegen das Wetter am Einsatzort (Muster M9).

Stündliche Werte: Residuum des Bandpegels (Pegel − Median derselben Tageszeit, Median je Stunde) gegen das Residuum
der Wettergröße (Wert − Median derselben Stunde über alle Tage). So zählen nur Abweichungen vom üblichen Tagesgang;
Luftfeuchte und Ausbreitung haben beide einen Tagesgang, der sonst eine Scheinkorrelation ergäbe. Von beiden Reihen wird
zusätzlich der gleitende Median über hochpass_h Stunden abgezogen: Langsame Änderungen über Tage (Wetterlagen, Ausbreitung,
neue Geräte) ergäben sonst bei wenigen unabhängigen Werten scheinbare Zusammenhänge; es zählen Abweichungen über Stunden.
- Bewölkung, Luftfeuchte, Wind: Rangkorrelation nach Spearman, mindestens min_hours Wertepaare.
- Niederschlag: Rangkorrelation des Pegels mit der Reihe Regen ja/nein (≥ 0,1 mm), mindestens min_rain_hours Stunden
  mit und ohne Regen; Stärke = Median in Stunden mit Regen minus Median in trockenen Stunden.
Pegel und Wetter gehören zur selben Stunde: Niederschlag und Wind gelten für die ganze Stunde (Open-Meteo: Wind zu ihrem
Beginn), Bewölkung und Luftfeuchte zu ihrem Beginn (quellen.wetter). Bis 0.2.1 lagen Niederschlag und, bei Bright Sky, Wind
eine Stunde zu spät; kurze Schauer blieben dadurch unbemerkt.

Absicherung gegen Zufallsbefunde (ab 0.2.0): Aufeinanderfolgende Stunden sind nicht unabhängig, und je Bericht laufen
viele Tests (Bänder × Wettergrößen). Deshalb
1. p-Wert je Test aus der effektiven Stichprobengröße N_eff = N / (1 + 2 Σₖ (1 − k/N) ρx(k) ρy(k)), k = 1 … highpass_h
   Stunden (Pyper & Peterman 1998), ρx, ρy = Autokorrelation der beiden Rangreihen; t = r · √((N_eff − 2) / (1 − r²)).
   Nur der Abstand von einer Stunde (Bretherton et al. 1999) reicht nicht: Auf unabhängigen Zufallsreihen über 2 Tage
   ergäbe das in 20 % der Tests p < 0,05 statt 5 %; mit der Summe bis 24 h sind es 2–6 % (2 bis 14 Tage).
2. Benjamini-Hochberg über alle Tests des Laufs: Ein Befund braucht q ≤ max_q und außerdem die Mindeststärke
   |r| ≥ min_r bzw. |Differenz| ≥ rain_threshold_db.
Stammen die Wetterdaten aus mehreren Wetterstationen (Bright Sky ergänzt fehlende Stunden aus Nachbarstationen), kann der
Wechsel der Station selbst eine Stufe in den Residuen erzeugen; das Merkmal nennt dann die Stationen und warnt.
Feuchte- oder regenabhängige Störungen sprechen für Isolatoren und Freileitungen, Bewölkung für Photovoltaik (prüfen).
Die Wetterdaten sind eine Abschätzung aus der nächsten Wetterstation bzw. einem Modell, nicht am Messort gemessen.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import bandpegel, basislinie, nanmedian, z
from . import helfer

STANDARD = {"min_r": 0.5, "min_hours": 48, "rain_threshold_db": 3.0, "min_rain_hours": 6, "highpass_h": 24, "max_q": 0.05}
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


def _acf(t: list[dt.datetime], x: np.ndarray, k: int) -> float:
    """Autokorrelation bei k Stunden Abstand (nur Paare, deren Zeitabstand genau k Stunden ist)."""
    index = {s: i for i, s in enumerate(t)}
    j = [(i, index[s + dt.timedelta(hours=k)]) for i, s in enumerate(t) if s + dt.timedelta(hours=k) in index]
    if len(j) < 3:
        return 0.0
    a, b = x[[i for i, _ in j]], x[[i for _, i in j]]
    if np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def n_effektiv(t: list[dt.datetime], rx: np.ndarray, ry: np.ndarray, max_abstand_h: int) -> float:
    """Effektive Stichprobengröße N / (1 + 2 Σ (1 − k/N) ρx(k) ρy(k)), k = 1 … max_abstand_h (höchstens N)."""
    n = len(t)
    s = sum((1 - k / n) * _acf(t, rx, k) * _acf(t, ry, k) for k in range(1, min(max_abstand_h, n - 1) + 1))
    nenner = 1 + 2 * s
    return float(n if nenner <= 0 else min(n, n / nenner))


def rangtest(t: list[dt.datetime], x: np.ndarray, y: np.ndarray, max_abstand_h: int) -> dict | None:
    """Rangkorrelation r, effektive Stichprobengröße und zweiseitiger p-Wert; None = nicht bestimmbar."""
    from scipy.stats import rankdata, t as student
    if np.std(x) == 0 or np.std(y) == 0:
        return None
    rx, ry = rankdata(x), rankdata(y)
    r = float(np.corrcoef(rx, ry)[0, 1])
    n_eff = n_effektiv(t, rx, ry, max_abstand_h)
    if n_eff <= 3:
        p = 1.0
    elif abs(r) >= 1:
        p = 0.0
    else:
        p = float(2 * student.sf(abs(r) * np.sqrt((n_eff - 2) / (1 - r * r)), n_eff - 2))
    return {"r": r, "n_eff": n_eff, "p": p}


def bezug(pegel: dict[dt.datetime, float], stunden: list[dict], p: dict) -> list[dict]:
    """Alle Tests eines Bandes mit p-Wert; ok = Mindeststärke erreicht (die Auswahl nach q folgt in pruefe)."""
    out = []
    pegel = hochpass(pegel, p["highpass_h"])
    for g, name in GROESSEN.items():
        w = hochpass(wetter_residuen(stunden, g), p["highpass_h"])
        t = sorted(set(pegel) & set(w))
        if len(t) < p["min_hours"]:
            continue
        x, y = np.array([pegel[s] for s in t]), np.array([w[s] for s in t])
        e = rangtest(t, x, y, p["highpass_h"])
        if e is None:
            continue
        out.append({"groesse": name, "r": round(e["r"], 2), "stunden": len(t), "n_eff": round(e["n_eff"], 1), "p": e["p"],
                    "ok": abs(e["r"]) >= p["min_r"]})
    regen = {s["zeit"]: (s.get("niederschlag") or 0) >= 0.1 for s in stunden if s.get("niederschlag") is not None}
    t = sorted(s for s in pegel if s in regen)
    nass = [pegel[s] for s in t if regen[s]]
    trocken = [pegel[s] for s in t if not regen[s]]
    if len(nass) >= p["min_rain_hours"] and len(trocken) >= p["min_rain_hours"]:
        e = rangtest(t, np.array([pegel[s] for s in t]), np.array([float(regen[s]) for s in t]), p["highpass_h"])
        if e is not None:
            d = float(np.median(nass) - np.median(trocken))
            out.append({"groesse": "Niederschlag", "differenz_db": round(d, 1), "stunden": len(nass), "n_eff": round(e["n_eff"], 1),
                        "p": e["p"], "ok": abs(d) >= p["rain_threshold_db"]})
    return out


def benjamini_hochberg(p: list[float]) -> list[float]:
    """q-Werte nach Benjamini-Hochberg (Anteil falscher Befunde unter den gemeldeten)."""
    m = len(p)
    if m == 0:
        return []
    ordnung = np.argsort(p)
    q = np.array(p, float)[ordnung] * m / np.arange(1, m + 1)
    q = np.minimum(np.minimum.accumulate(q[::-1])[::-1], 1.0)
    out = np.empty(m)
    out[ordnung] = q
    return [float(x) for x in out]


def gemischte_quellen(wetter) -> list[dict]:
    """Wetterstationen, wenn die Stunden aus mehr als einer stammen (sonst leer)."""
    stationen = getattr(wetter, "stationen", None) or []
    return [{"name": s.get("name"), "anteil": s.get("anteil")} for s in stationen] if len(stationen) > 1 else []


def _stationen_text(stationen: list[dict]) -> str:
    def eine(s: dict) -> str:
        return s["name"] if s.get("anteil") is None else f"{s['name']} ({round(s['anteil'] * 100)} %)"
    return ", ".join(eine(s) for s in stationen)


def _q_text(q: float) -> str:
    return "q < 0,001" if q < 0.001 else f"q = {z(q, 3)}"


@helfer("wetterbezug", "0.3.0", "Bandpegel gegen Bewölkung, Luftfeuchte, Wind und Niederschlag (ohne Tagesgang, über Stunden), "
        "abgesichert gegen Autokorrelation und viele Tests", ("WETTERBEZUG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("wetterbezug", {}).items() if x in STANDARD}, **parameter}
    wetter = getattr(k, "wetter", None)
    if wetter is None or not wetter.stunden:
        return []
    je_band = []                                     # (Bandreihe, Zeiten, alle Tests des Bandes)
    for r in bandpegel(k.spektren, k.cfg):
        ok = ~np.isnan(r.pegel)
        if ok.sum() < p["min_hours"]:
            continue
        zs = [t for t, o in zip(r.zeiten, ok) if o]
        res = r.pegel[ok] - basislinie(zs, r.pegel[ok], k.raster_min)
        je_band.append((r, zs, bezug(stundenwerte(zs, res), wetter.stunden, p)))
    alle = [b for _, _, tests in je_band for b in tests]
    for b, q in zip(alle, benjamini_hochberg([b["p"] for b in alle])):
        b["q"] = q
    gemischt = gemischte_quellen(wetter)
    out = []
    for r, zs, tests in je_band:
        befunde = [{x: (round(y, 4) if x in ("p", "q") else y) for x, y in b.items() if x != "ok"}
                   for b in tests if b["ok"] and b["q"] <= p["max_q"]]
        if not befunde:
            continue
        teile = [f"{b['groesse']} r = {z(b['r'], 2)} ({b['stunden']} h, {_q_text(b['q'])})" if "r" in b else
                 f"bei Regen {z(b['differenz_db'])} dB {'höher' if b['differenz_db'] > 0 else 'niedriger'} "
                 f"({b['stunden']} h Regen, {_q_text(b['q'])})" for b in befunde]
        text = f"{r.name}: Pegel hängt mit dem Wetter zusammen – {'; '.join(teile)} (Wetter am Einsatzort geschätzt)"
        if gemischt:
            text += (f" – Vorsicht: Wetterdaten aus {_stationen_text(gemischt)} zusammengesetzt; der Wechsel der "
                     "Wetterstation kann einen Zusammenhang vortäuschen")
        out.append(mm.Merkmal("Wetterbezug", "info", text, [(zs[0], zs[-1] + dt.timedelta(minutes=k.raster_min))],
                              kategorie="WETTERBEZUG",
                              kennzahlen={**r.kennzahlen, "befunde": befunde, "tests": len(alle),
                                          **({"wetter_gemischt": gemischt} if gemischt else {})},
                              gliederung=[mm.punkt(f"{r.name}: Pegel hängt mit dem Wetter zusammen:", *teile),
                                          mm.punkt("Wetter am Einsatzort geschätzt")]
                              + ([mm.punkt(f"Vorsicht: Wetterdaten aus {_stationen_text(gemischt)} zusammengesetzt",
                                           "der Wechsel der Wetterstation kann einen Zusammenhang vortäuschen")] if gemischt else [])))
    return out
