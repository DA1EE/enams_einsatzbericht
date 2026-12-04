"""Helfer 'raster': Störer oder Signale in einem regelmäßigen Frequenzraster (Kammspektrum) finden.

Viele Störquellen erzeugen Linien im festen Abstand, z. B. alle 20 kHz (Taktfrequenz eines Schaltnetzteils
und ihre Oberwellen). Der Abstand ist vorher nicht bekannt; der Helfer sucht ihn in den Messdaten.

Verfahren je Messzeitpunkt und Frequenzbereich:
1. Rauschboden = gleitender Median (Fenster boden_khz); Erhöhung r = Pegel - Boden.
2. Spitzen = lokale Maxima mit r > schwelle_db.
3. Für jeden Kandidatenabstand d (min_khz ... max_khz) die Phasenkohärenz R(d) = |Σ w·exp(2πi·f/d)| der
   Spitzenfrequenzen f berechnen, Gewicht w = Leistung der Spitze. Liegen die Spitzen auf einem Raster,
   ist R nahe 1. Teiler des Rasters (d/2, d/3 ...) sind ebenfalls kohärent; gewählt wird daher der
   größte Abstand mit nahezu maximaler Kohärenz (= Grundraster).
4. Abstand und Versatz verfeinern: Spitzen der nächsten Rasterlinie zuordnen und f = f0 + n·d anpassen.
0. Vorab: Spitzen auf bekannten Kanalrastern (z. B. Mittelwellen-Rundfunk 9 kHz) zählen und aus der Suche nehmen.
5. Aufeinanderfolgende Messzeitpunkte mit gleichem Raster zu einem Finding zusammenfassen; ein unbekanntes
   Raster muss in mindestens min_messungen Messungen auftreten, sonst gilt es als Zufallstreffer.

Geprüft: Mittelwelle 0,45–1,75 MHz, Station 332, 30.11.2026 nachts → 9,000 kHz, Versatz 0 (europäisches
Kanalraster), mittags kein Raster (Dämpfung der Raumwelle).
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from scipy.ndimage import median_filter
from .. import findings as fr
from . import helfer

def _z(x: float, n: int) -> str:
    return f"{x:.{n}f}".replace(".", ",")


STANDARD = {"min_khz": 2.0, "max_khz": 200.0, "boden_khz": 30.0, "schwelle_db": 6.0, "min_zaehne": 8,
            "min_kohaerenz": 0.6, "toleranz_abstand": 0.005, "min_messungen": 2}


def spitzen(f: np.ndarray, v: np.ndarray, p: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """Lokale Maxima über dem Rauschboden: (Frequenzen, Erhöhung in dB, Bin-Breite)."""
    bw = float(np.median(np.diff(f)))
    w_bins = int(round(p["boden_khz"] * 1e3 / bw)) | 1
    r = v - median_filter(v, size=w_bins, mode="nearest")
    lokal = (r[1:-1] >= r[:-2]) & (r[1:-1] >= r[2:]) & (r[1:-1] > p["schwelle_db"])
    i = np.where(lokal)[0] + 1
    return f[i], r[i], bw


def raster_suche(fk: np.ndarray, erh: np.ndarray, bw: float, p: dict) -> dict | None:
    """Unbekanntes Raster in einer Liste von Spitzen suchen (Schritte 3 und 4). None = kein Raster."""
    if len(fk) < p["min_zaehne"]:
        return None
    span = fk.max() - fk.min()
    if span <= 0:
        return None
    kand, d = [], p["min_khz"] * 1e3
    while d <= p["max_khz"] * 1e3:
        kand.append(d)
        d += max(d * d / (span * 40), 1.0)          # Schrittweite so, dass die Phase über den Bereich stabil bleibt
    kand = np.array(kand)
    w = 10 ** (erh / 10); w = w / w.sum()
    ph = np.exp(2j * np.pi * fk[None, :] / kand[:, None])
    R = np.abs((ph * w[None, :]).sum(axis=1))
    if R.max() < p["min_kohaerenz"]:
        return None
    j = int(np.where(R >= 0.9 * R.max())[0].max())
    delta = kand[j]
    f0 = (np.angle((ph[j] * w).sum()) / (2 * np.pi) * delta) % delta
    tol = max(1.5 * bw, 0.1 * delta)
    for _ in range(4):
        n = np.round((fk - f0) / delta)
        auf = np.abs(fk - f0 - n * delta) <= tol
        if len(np.unique(n[auf])) < 3:
            return None
        delta, f0 = np.polyfit(n[auf], fk[auf], 1)
        tol = max(1.5 * bw, 0.05 * delta)
    n = np.round((fk - f0) / delta)
    auf = np.abs(fk - f0 - n * delta) <= tol
    if auf.sum() < p["min_zaehne"]:
        return None
    versatz = ((f0 + delta / 2) % delta) - delta / 2                # in (-d/2, d/2]
    return {"abstand_khz": round(float(delta) / 1e3, 3), "versatz_khz": round(float(versatz) / 1e3, 2),
            "kohaerenz": round(float(R[j]), 3), "zaehne": int(auf.sum()), "linien": int(n[auf].max() - n[auf].min() + 1),
            "von_mhz": round(float(fk[auf].min()) / 1e6, 4), "bis_mhz": round(float(fk[auf].max()) / 1e6, 4),
            "anhebung_db": round(float(np.median(erh[auf])), 1)}


def bekannte_raster(fk: np.ndarray, erh: np.ndarray, bw: float, p: dict, bekannte: list[dict]):
    """Spitzen auf bekannten Kanalrastern (z. B. Rundfunk 9 kHz) zählen. Rückgabe: (Treffer, Maske dieser Spitzen)."""
    maske, treffer = np.zeros(len(fk), bool), []
    for b in bekannte:
        d, f0 = b["abstand_khz"] * 1e3, b.get("versatz_khz", 0.0) * 1e3
        im = (fk >= b["von_khz"] * 1e3) & (fk <= b["bis_khz"] * 1e3)
        n = np.round((fk - f0) / d)
        auf = im & (np.abs(fk - f0 - n * d) <= max(1.5 * bw, 0.05 * d))
        if auf.sum() >= p["min_zaehne"]:
            maske |= auf
            treffer.append((b, {"abstand_khz": b["abstand_khz"], "versatz_khz": b.get("versatz_khz", 0.0), "zaehne": int(auf.sum()),
                                "von_mhz": round(float(fk[auf].min()) / 1e6, 4), "bis_mhz": round(float(fk[auf].max()) / 1e6, 4),
                                "anhebung_db": round(float(np.median(erh[auf])), 1)}))
    return treffer, maske


def analysiere_spektrum(f: np.ndarray, v: np.ndarray, p: dict | None = None, bekannte: list[dict] = ()) -> dict:
    """Ein Spektrum untersuchen: erst bekannte Raster abziehen, dann im Rest ein unbekanntes Raster suchen."""
    p = {**STANDARD, **(p or {})}
    fk, erh, bw = spitzen(f, v, p)
    bekannt, maske = bekannte_raster(fk, erh, bw, p, list(bekannte))
    unbekannt = raster_suche(fk[~maske], erh[~maske], bw, p)
    for b in bekannte:                         # Rest eines bekannten Rasters (Vielfache/Teiler, Sender neben dem Kanal) nicht melden
        if unbekannt and unbekannt["von_mhz"] * 1e3 <= b["bis_khz"] and unbekannt["bis_mhz"] * 1e3 >= b["von_khz"]:
            q = max(unbekannt["abstand_khz"], b["abstand_khz"]) / min(unbekannt["abstand_khz"], b["abstand_khz"])
            if abs(q - round(q)) < 0.01 * q:
                unbekannt = None
    return {"bekannt": bekannt, "unbekannt": unbekannt}


@helfer("raster", "0.1.0", "Linien in regelmäßigem Frequenzabstand (Kammspektrum), Abstand wird aus den Daten bestimmt",
        ("RASTERSTOERER", "RUNDFUNK_RASTER"))
def pruefe(k, **parameter):
    cfg = k.cfg.get("raster", {})
    p = {**STANDARD, **{x: y for x, y in cfg.items() if x in STANDARD}, **parameter}
    bekannte = cfg.get("bekannte", [])
    schritt = dt.timedelta(minutes=k.raster_min)
    out = []
    for sp in k.spektren:
        reihen: dict[str, list] = {}                                 # Schlüssel je Raster -> [(zeit, kennzahlen)]
        for j, t in enumerate(sp.zeiten_utc):
            e = analysiere_spektrum(sp.frequenzen_hz, sp.werte_dbuvm[:, j], p, bekannte)
            for b, kz in e["bekannt"]:
                reihen.setdefault("bekannt:" + b["name"], []).append((t, kz))
            if e["unbekannt"]:
                reihen.setdefault("unbekannt", []).append((t, e["unbekannt"]))
        for schluessel, treffer in reihen.items():
            gruppen: list[list] = []                                 # zeitlich zusammenhängend, gleicher Abstand
            for t, e in treffer:
                g = gruppen[-1] if gruppen else None
                if g and t - g[-1][0] <= 3 * schritt and abs(e["abstand_khz"] - g[-1][1]["abstand_khz"]) / e["abstand_khz"] <= p["toleranz_abstand"]:
                    g.append((t, e))
                else:
                    gruppen.append([(t, e)])
            for g in gruppen:
                if schluessel == "unbekannt" and len(g) < p["min_messungen"]:
                    continue                                         # einzelne Messung: Zufallstreffer nicht melden
                kz = {"abstand_khz": round(float(np.median([e["abstand_khz"] for _, e in g])), 3),
                      "versatz_khz": round(float(np.median([e["versatz_khz"] for _, e in g])), 2),
                      "zaehne_median": int(np.median([e["zaehne"] for _, e in g])),
                      "von_mhz": min(e["von_mhz"] for _, e in g), "bis_mhz": max(e["bis_mhz"] for _, e in g),
                      "anhebung_db": round(float(np.median([e["anhebung_db"] for _, e in g])), 1), "messungen": len(g)}
                spans = [(g[0][0], g[-1][0] + schritt)]
                bereich = f"{_z(kz['von_mhz'], 3)}–{_z(kz['bis_mhz'], 3)} MHz"
                zeit = f"{g[0][0]:%d.%m. %H:%M}–{spans[0][1]:%H:%M} UTC"
                if schluessel.startswith("bekannt:"):
                    out.append(fr.Finding("Bekanntes Raster", "info",
                                          f"{schluessel[8:]}: Raster {_z(kz['abstand_khz'], 3)} kHz, {kz['zaehne_median']} Linien, {bereich} ({zeit})",
                                          spans, kategorie="RUNDFUNK_RASTER", kennzahlen=kz))
                else:
                    out.append(fr.Finding("Rasterstörer", "warnung",
                                          f"Linien im Abstand {_z(kz['abstand_khz'], 3)} kHz (Versatz {_z(kz['versatz_khz'], 2)} kHz), "
                                          f"{kz['zaehne_median']} Linien, {bereich}, {_z(kz['anhebung_db'], 1)} dB über Rauschboden ({zeit})",
                                          spans, kategorie="RASTERSTOERER", kennzahlen=kz))
    return out
