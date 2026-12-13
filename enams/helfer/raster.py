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
4b. Breite Linien: Findet der Durchlauf für schmale Linien kein Raster, folgt ein zweiter Durchlauf auf dem über
   glatt_khz geglätteten Spektrum (Leistungsmittel) mit der niedrigeren Schwelle schwelle_breit_db. So ergibt
   eine breite, flache Linie (z. B. 3–4 kHz breit, nur 3–6 dB über dem Boden) genau eine Spitze. Weil die Glättung
   Linien mit kleinem Abstand verwischt, sucht dieser Durchlauf erst ab dem Dreifachen der Glättungsbreite.
5. Treffer desselben Rasters über alle Messungen und Tage zu einem Merkmal zusammenfassen: gleiches Raster =
   Abstand innerhalb der Toleranz um den Median des Rasters und überlappender Frequenzbereich. Die Toleranz ist
   toleranz_abstand oder, falls größer, die Messgenauigkeit des Abstands (Linienbreite / (Anzahl Linien · Abstand));
   bei breiten Linien streut der gemessene Abstand stärker. Der Versatz
   zählt dabei nicht, weil er bei großen Abständen von Messung zu Messung stark schwankt. Zeitlich nahe Treffer
   (höchstens 3 Messschritte Abstand) bilden einen Zeitbereich; ein Merkmal kann viele Zeitbereiche haben.
   Bei einem unbekannten Raster zählen nur Zeitbereiche mit mindestens min_messungen Treffern derselben
   Linienform (schmal oder breit); einzelne Treffer gelten als Zufall, auch wenn an anderen Tagen oder im
   anderen Durchlauf ein ähnlicher Abstand vorkommt.

Geprüft: Mittelwelle 0,45–1,75 MHz, Station 332, 30.11.2026 nachts → 9,000 kHz, Versatz 0 (europäisches
Kanalraster), mittags kein Raster (Dämpfung der Raumwelle). Breite Linien: 160 m, 29.11.2026 10:50–12:40 UTC
→ 15,96 kHz, Linien ca. 3–4 kHz breit und 3–6 dB über dem Boden (erst ab Version 0.3.0 erkannt).
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from scipy.ndimage import median_filter, uniform_filter1d
from .. import merkmale as mm
from . import helfer

def _z(x: float, n: int) -> str:
    return f"{x:.{n}f}".replace(".", ",")


STANDARD = {"min_khz": 2.0, "max_khz": 200.0, "floor_khz": 30.0, "threshold_db": 6.0, "min_teeth": 8,
            "min_coherence": 0.6, "tolerance_spacing": 0.005, "min_measurements": 2,
            "smoothing_khz": 2.7, "threshold_wide_db": 3.0}


def spitzen(f: np.ndarray, v: np.ndarray, p: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """Lokale Maxima über dem Rauschboden: (Frequenzen, Erhöhung in dB, Bin-Breite)."""
    bw = float(np.median(np.diff(f)))
    w_bins = int(round(p["floor_khz"] * 1e3 / bw)) | 1
    r = v - median_filter(v, size=w_bins, mode="nearest")
    lokal = (r[1:-1] >= r[:-2]) & (r[1:-1] >= r[2:]) & (r[1:-1] > p["threshold_db"])
    i = np.where(lokal)[0] + 1
    return f[i], r[i], bw


def raster_suche(fk: np.ndarray, erh: np.ndarray, bw: float, p: dict) -> dict | None:
    """Unbekanntes Raster in einer Liste von Spitzen suchen (Schritte 3 und 4). None = kein Raster."""
    if len(fk) < p["min_teeth"]:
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
    if R.max() < p["min_coherence"]:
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
    if auf.sum() < p["min_teeth"]:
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
        d, f0 = b["spacing_khz"] * 1e3, b.get("offset_khz", 0.0) * 1e3
        im = (fk >= b["from_khz"] * 1e3) & (fk <= b["to_khz"] * 1e3)
        n = np.round((fk - f0) / d)
        auf = im & (np.abs(fk - f0 - n * d) <= max(1.5 * bw, 0.05 * d))
        if auf.sum() >= p["min_teeth"]:
            maske |= auf
            treffer.append((b, {"abstand_khz": b["spacing_khz"], "versatz_khz": b.get("offset_khz", 0.0), "zaehne": int(auf.sum()),
                                "von_mhz": round(float(fk[auf].min()) / 1e6, 4), "bis_mhz": round(float(fk[auf].max()) / 1e6, 4),
                                "anhebung_db": round(float(np.median(erh[auf])), 1)}))
    return treffer, maske


def analysiere_spektrum(f: np.ndarray, v: np.ndarray, p: dict | None = None, bekannte: list[dict] = ()) -> dict:
    """Ein Spektrum untersuchen: erst bekannte Raster abziehen, dann im Rest ein unbekanntes Raster suchen."""
    p = {**STANDARD, **(p or {})}
    fk, erh, bw = spitzen(f, v, p)
    bekannt, maske = bekannte_raster(fk, erh, bw, p, list(bekannte))
    unbekannt = raster_suche(fk[~maske], erh[~maske], bw, p)
    if unbekannt:
        unbekannt.update(linienform="schmal", toleranz_rel=bw / (unbekannt["linien"] * unbekannt["abstand_khz"] * 1e3))
    elif p["smoothing_khz"] and len(f) > 3:
        n = max(3, int(round(p["smoothing_khz"] * 1e3 / bw)) | 1)
        glatt = 10 * np.log10(uniform_filter1d(10 ** (np.asarray(v, float) / 10), n, mode="nearest"))
        p2 = {**p, "threshold_db": p["threshold_wide_db"], "min_khz": max(p["min_khz"], 3 * n * bw / 1e3)}
        fk2, erh2, _ = spitzen(f, glatt, p2)
        _, maske2 = bekannte_raster(fk2, erh2, bw, p2, list(bekannte))
        unbekannt = raster_suche(fk2[~maske2], erh2[~maske2], bw, p2)
        if unbekannt:
            unbekannt.update(linienform="breit", toleranz_rel=n * bw / (unbekannt["linien"] * unbekannt["abstand_khz"] * 1e3))
    for b in bekannte:                         # Rest eines bekannten Rasters (Vielfache/Teiler, Sender neben dem Kanal) nicht melden
        if unbekannt and unbekannt["von_mhz"] * 1e3 <= b["to_khz"] and unbekannt["bis_mhz"] * 1e3 >= b["from_khz"]:
            q = max(unbekannt["abstand_khz"], b["spacing_khz"]) / min(unbekannt["abstand_khz"], b["spacing_khz"])
            if abs(q - round(q)) < 0.01 * q:
                unbekannt = None
    return {"bekannt": bekannt, "unbekannt": unbekannt}


def _zeitbereiche(zeiten: list[dt.datetime], schritt: dt.timedelta) -> list[list[dt.datetime]]:
    """Treffer mit höchstens 3 Messschritten Abstand zu Zeitbereichen zusammenfassen; je Bereich die Trefferzeiten."""
    out: list[list[dt.datetime]] = []
    for t in sorted(set(zeiten)):
        if out and t - out[-1][-1] <= 3 * schritt:
            out[-1].append(t)
        else:
            out.append([t])
    return out


def _zeit_text(spans: list[tuple[dt.datetime, dt.datetime]]) -> str:
    if len(spans) <= 3:
        teile = [f"{a:%d.%m. %H:%M}–{b:%H:%M}" if a.date() == (b - dt.timedelta(seconds=1)).date()
                 else f"{a:%d.%m. %H:%M}–{b:%d.%m. %H:%M}" for a, b in spans]
        return ", ".join(teile) + " UTC"
    return f"{len(spans)} Zeitbereiche zwischen {spans[0][0]:%d.%m. %H:%M} und {spans[-1][1]:%d.%m. %H:%M} UTC"


def gruppiere(treffer: list[tuple[str, dt.datetime, dict]], toleranz: float) -> list[tuple[str, list[tuple[dt.datetime, dict]]]]:
    """Treffer (Schlüssel, Zeit, Kennzahlen) zu Rastern gruppieren: gleicher Schlüssel, Abstand innerhalb der Toleranz
    um den Median der Gruppe, überlappender Frequenzbereich. Passen mehrere Gruppen, gewinnt der nächste Abstand."""
    gruppen: list[dict] = []
    for schluessel, t, e in sorted(treffer, key=lambda x: x[1]):
        beste, best_abw = None, None
        for g in gruppen:
            if g["schluessel"] != schluessel or e["von_mhz"] > g["bis"] or e["bis_mhz"] < g["von"]:
                continue
            abw = abs(e["abstand_khz"] - g["median"]) / g["median"]
            if abw <= max(toleranz, e.get("toleranz_rel", 0.0), g["toleranz"]) and (best_abw is None or abw < best_abw):
                beste, best_abw = g, abw
        if beste is None:
            beste = {"schluessel": schluessel, "treffer": [], "von": e["von_mhz"], "bis": e["bis_mhz"], "toleranz": 0.0}
            gruppen.append(beste)
        beste["treffer"].append((t, e))
        beste["von"], beste["bis"] = min(beste["von"], e["von_mhz"]), max(beste["bis"], e["bis_mhz"])
        beste["median"] = float(np.median([x["abstand_khz"] for _, x in beste["treffer"]]))
        beste["toleranz"] = float(np.median([x.get("toleranz_rel", 0.0) for _, x in beste["treffer"]]))
    return [(g["schluessel"], g["treffer"]) for g in gruppen]


@helfer("raster", "0.3.2", "Linien in regelmäßigem Frequenzabstand (Kammspektrum), Abstand wird aus den Daten bestimmt",
        ("RASTERSTOERER", "RUNDFUNK_RASTER"))
def pruefe(k, **parameter):
    cfg = k.cfg.get("raster", {})
    p = {**STANDARD, **{x: y for x, y in cfg.items() if x in STANDARD}, **parameter}
    bekannte = cfg.get("known", [])
    schritt = dt.timedelta(minutes=k.raster_min)
    treffer: list[tuple[str, dt.datetime, dict]] = []
    for sp in k.spektren:
        for j, t in enumerate(sp.zeiten_utc):
            e = analysiere_spektrum(sp.frequenzen_hz, sp.werte_dbuvm[:, j], p, bekannte)
            treffer += [("bekannt:" + b["name"], t, kz) for b, kz in e["bekannt"]]
            if e["unbekannt"]:
                treffer.append(("unbekannt", t, e["unbekannt"]))
    out = []
    for schluessel, g in gruppiere(treffer, p["tolerance_spacing"]):
        bereiche = _zeitbereiche([t for t, _ in g], schritt)
        if schluessel == "unbekannt":
            # Zufall ausschließen: je Zeitbereich mindestens min_messungen Treffer derselben Linienform
            form = {}
            for t, e in g:
                form.setdefault(t, set()).add(e.get("linienform", "schmal"))
            bereiche = [b for b in bereiche
                        if max(sum(lf in form[t] for t in b) for lf in ("schmal", "breit")) >= p["min_measurements"]]
            if not bereiche:
                continue
            behalten = {t for b in bereiche for t in b}
            g = [(t, e) for t, e in g if t in behalten]
        zeiten = sorted({t for b in bereiche for t in b})
        spans = [(b[0], b[-1] + schritt) for b in bereiche]
        abstaende = [e["abstand_khz"] for _, e in g]
        kz = {"abstand_khz": round(float(np.median(abstaende)), 3),
              "abstand_min_khz": round(float(min(abstaende)), 3), "abstand_max_khz": round(float(max(abstaende)), 3),
              "versatz_khz": round(float(np.median([e["versatz_khz"] for _, e in g])), 2),
              "zaehne_median": int(np.median([e["zaehne"] for _, e in g])),
              "von_mhz": min(e["von_mhz"] for _, e in g), "bis_mhz": max(e["bis_mhz"] for _, e in g),
              "anhebung_db": round(float(np.median([e["anhebung_db"] for _, e in g])), 1),
              "messungen": len(zeiten), "tage": len({t.date() for t in zeiten}), "zeitbereiche": len(spans),
              "linienform": "breit" if sum(e.get("linienform") == "breit" for _, e in g) > len(g) / 2 else "schmal"}
        bereich = f"{_z(kz['von_mhz'], 3)}–{_z(kz['bis_mhz'], 3)} MHz"
        abstand = _z(kz["abstand_khz"], 3) + " kHz"
        if kz["abstand_max_khz"] - kz["abstand_min_khz"] >= 0.001:
            abstand += f" ({_z(kz['abstand_min_khz'], 3)}–{_z(kz['abstand_max_khz'], 3)})"
        umfang = f"{kz['messungen']} Messungen an {kz['tage']} {'Tag' if kz['tage'] == 1 else 'Tagen'}; {_zeit_text(spans)}"
        if schluessel.startswith("bekannt:"):
            out.append(mm.Merkmal("Bekanntes Raster", "info",
                                  f"{schluessel[8:]}: Raster {abstand}, {kz['zaehne_median']} Linien, {bereich} ({umfang})",
                                  spans, kategorie="RUNDFUNK_RASTER", kennzahlen=kz))
        else:
            breit = " breite" if kz["linienform"] == "breit" else ""
            out.append(mm.Merkmal("Rasterstörer", "warnung",
                                  f"Linien im Abstand {abstand}, {kz['zaehne_median']}{breit} Linien, {bereich}, "
                                  f"{_z(kz['anhebung_db'], 1)} dB über Rauschboden ({umfang})",
                                  spans, kategorie="RASTERSTOERER", kennzahlen=kz))
    return out
