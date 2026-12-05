"""Helfer 'dauertraeger': schmale Linien, die über lange Zeit auf derselben Frequenz liegen (Muster M2, Funktion F3).

Vorverarbeitung je Tag (tageslinien, beim Einlesen, weil nur dann das volle Spektrum mit allen Bins im Speicher ist):
Rauschboden je Messung als Median von block_bins benachbarten Bins; ein Bin ist aktiv, wenn er schwelle_db darüber
liegt. Behalten werden Bins, die an diesem Tag in mindestens der Hälfte der Messungen aktiv sind (Anteil, Median-Hub).

Auswertung über den Zeitraum: Anteil je Bin = Mittel der Tagesanteile (fehlender Tag = 0). Dauerträger sind Gruppen
benachbarter Bins mit Anteil ≥ min_anteil und höchstens max_breite_bins Breite (breitere Signale sind keine Träger).
Ausgenommen: Rundfunkbänder, FT8-Bereiche, bekannte Sender (linien.bekannte_khz) und Linien eines Kamms (mindestens
drei Linien im gleichen Abstand von 2–200 kHz; die meldet der Helfer raster). In einem Amateurfunkband entsteht je Linie
ein Merkmal (Störer-Kandidat, Gegenprobe mit Frequenzlisten), höchstens max_je_band; die übrigen Linien fasst ein
Merkmal zusammen (Nutzsignal oder Störer).
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import RUNDFUNK_KHZ, z
from . import helfer

STANDARD = {"schwelle_db": 6.0, "block_bins": 64, "min_anteil": 0.8, "max_breite_bins": 3, "max_je_band": 5,
            "kamm_min_linien": 3, "toleranz_bins": 1.5}


def tageslinien(sp, cfg: dict) -> dict | None:
    """Kandidaten eines Tages aus dem vollen Spektrum (alle Bins): Frequenz, Anteil aktiver Messungen, Median-Hub."""
    p = {**STANDARD, **{x: y for x, y in cfg.get("dauertraeger", {}).items() if x in STANDARD}}
    v, n = sp.werte_dbuvm, int(p["block_bins"])
    m = (v.shape[0] // n) * n
    if m == 0 or not sp.zeiten_utc:
        return None
    with np.errstate(all="ignore"):
        boden = np.repeat(np.nanmedian(v[:m].reshape(m // n, n, -1), axis=1), n, axis=0)
        ueber = v[:m] - boden
        gueltig = ~np.isnan(ueber)
        anteil = np.where(gueltig.sum(axis=1) > 0, (ueber > p["schwelle_db"]).sum(axis=1) / np.maximum(gueltig.sum(axis=1), 1), 0.0)
        kand = np.where(anteil >= 0.5)[0]
        hub = np.nanmedian(ueber[kand], axis=1) if kand.size else np.array([])
    return {"tag": sp.zeiten_utc[0].date(), "f_hz": sp.frequenzen_hz[kand], "anteil": anteil[kand], "hub_db": hub,
            "bin_breite_hz": float(sp.bin_breite_hz), "von": sp.zeiten_utc[0], "bis": sp.zeiten_utc[-1]}


def kammlinien(f: np.ndarray, tol_hz: float, min_linien: int) -> set[int]:
    """Indizes der Linien eines Kamms: mindestens min_linien Linien im gleichen Abstand (2–200 kHz) und alle weiteren
    Linien, die im Umkreis von 20 Abständen auf dessen Raster liegen (Lücken im Kamm)."""
    out: set[int] = set()
    kaemme: list[tuple[float, float, float, float]] = []                     # Bezug, Abstand, von, bis
    for i in range(f.size):
        for j in range(i + 1, f.size):
            d = f[j] - f[i]
            if d < 2e3:
                continue
            if d > 200e3:
                break
            reihe = [i, j]
            while True:
                naechste = f[reihe[-1]] + d
                k = int(np.argmin(np.abs(f - naechste)))
                if abs(f[k] - naechste) > tol_hz or k in reihe:
                    break
                reihe.append(k)
            if len(reihe) >= min_linien:
                out.update(reihe)
                fr = f[sorted(reihe)]
                d_fein = float(np.polyfit(np.arange(len(fr)), fr, 1)[0])
                kaemme.append((float(fr[0]), d_fein, float(fr[0] - 20 * d_fein), float(fr[-1] + 20 * d_fein)))
    for i, fi in enumerate(f):
        for bezug, d, von, bis in kaemme:
            n = round((fi - bezug) / d)
            if von <= fi <= bis and abs(fi - bezug - n * d) <= tol_hz * max(1.0, abs(n) / 10):
                out.add(i)
    return out


def _in(f_khz: float, bereiche) -> bool:
    return any(a <= f_khz <= b for a, b in bereiche)


@helfer("dauertraeger", "0.1.0", "Schmale Linien über lange Zeit auf derselben Frequenz (ohne Rundfunk, FT8, bekannte Sender, Kämme)",
        ("SCHMALBANDIGER_DAUERTRAEGER",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("dauertraeger", {}).items() if x in STANDARD}, **parameter}
    tage = [t for t in getattr(k, "traeger", []) if t]
    if not tage:
        return []
    bw = tage[0]["bin_breite_hz"]
    summe: dict[float, float] = {}
    hub: dict[float, list[float]] = {}
    an_tagen: dict[float, list] = {}
    for t in tage:
        for f, a, h in zip(t["f_hz"], t["anteil"], t["hub_db"]):
            schluessel = round(float(f), 1)
            summe[schluessel] = summe.get(schluessel, 0.0) + float(a)
            hub.setdefault(schluessel, []).append(float(h))
            an_tagen.setdefault(schluessel, []).append(t)
    bins = sorted(f for f, s in summe.items() if s / len(tage) >= p["min_anteil"])
    gruppen: list[list[float]] = []
    for f in bins:
        if gruppen and f - gruppen[-1][-1] <= 1.5 * bw:
            gruppen[-1].append(f)
        else:
            gruppen.append([f])
    linien = []
    for g in gruppen:
        if len(g) > p["max_breite_bins"]:
            continue
        f = max(g, key=lambda x: np.median(hub[x]))
        linien.append({"f_hz": f, "anteil": round(summe[f] / len(tage), 2), "hub_db": round(float(np.median(hub[f])), 1),
                       "breite_bins": len(g), "tage": an_tagen[f]})
    rundfunk = k.cfg.get("rundfunk_khz") or RUNDFUNK_KHZ
    ft8 = list(k.cfg.get("ft8_khz", {}).values())
    bekannt = k.cfg.get("linien", {}).get("bekannte_khz", [])
    linien = [x for x in linien if not _in(x["f_hz"] / 1e3, rundfunk) and not _in(x["f_hz"] / 1e3, ft8)
              and not any(abs(x["f_hz"] / 1e3 - b) <= 1.0 for b in bekannt)]
    kamm = kammlinien(np.array([x["f_hz"] for x in linien]), p["toleranz_bins"] * bw, p["kamm_min_linien"])
    linien = [x for i, x in enumerate(linien) if i not in kamm]

    def spans(x):
        return [(t["von"], t["bis"] + dt.timedelta(minutes=k.raster_min)) for t in sorted(x["tage"], key=lambda t: t["von"])]

    def kennzahl(x):
        return {"frequenz_khz": round(x["f_hz"] / 1e3, 2), "anteil": x["anteil"], "hub_db": x["hub_db"], "breite_bins": x["breite_bins"],
                "von_mhz": round(x["f_hz"] / 1e6 - 0.002, 4), "bis_mhz": round(x["f_hz"] / 1e6 + 0.002, 4)}

    out, rest = [], []
    for name, (lo, hi) in k.cfg.get("baender_khz", {}).items():
        im_band = sorted((x for x in linien if lo <= x["f_hz"] / 1e3 <= hi), key=lambda x: -x["hub_db"])
        for x in im_band[:p["max_je_band"]]:
            out.append(mm.Merkmal("Schmalbandiger Dauerträger", "info",
                                  f"{name}: Dauerträger auf {z(x['f_hz'] / 1e3, 2)} kHz, {z(x['hub_db'])} dB über dem Rauschboden, "
                                  f"in {round(x['anteil'] * 100)} % der Messungen – Störer-Kandidat, Frequenz gegen Listen prüfen",
                                  spans(x), kategorie="SCHMALBANDIGER_DAUERTRAEGER", kennzahlen={"band": name, **kennzahl(x)}))
        rest += im_band[p["max_je_band"]:]
        linien = [x for x in linien if not lo <= x["f_hz"] / 1e3 <= hi]
    rest += linien
    if rest:
        rest.sort(key=lambda x: -x["hub_db"])
        liste = ", ".join(f"{z(x['f_hz'] / 1e3, 1)} kHz (+{z(x['hub_db'])} dB)" for x in rest[:10])
        von = min(t["von"] for x in rest for t in x["tage"])
        bis = max(t["bis"] for x in rest for t in x["tage"]) + dt.timedelta(minutes=k.raster_min)
        out.append(mm.Merkmal("Schmalbandige Dauerträger", "info",
                              f"{len(rest)} Dauerträger außerhalb der Rundfunkbänder"
                              + (f" (davon {len(rest) - len(linien)} weitere in Amateurfunkbändern)" if len(rest) > len(linien) else "")
                              + f", die stärksten: {liste}{' …' if len(rest) > 10 else ''} – Nutzsignal oder Störer, Gegenprobe mit Frequenzlisten",
                              [(von, bis)], kategorie="SCHMALBANDIGER_DAUERTRAEGER",
                              kennzahlen={"linien": [kennzahl(x) for x in rest], "anzahl": len(rest),
                                          "bereiche": [{"von_mhz": kennzahl(x)["von_mhz"], "bis_mhz": kennzahl(x)["bis_mhz"]} for x in rest[:10]]}))
    return out
