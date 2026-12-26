"""Helfer 'kanten': Blockkanten und Notches im Rauschboden (Muster M4, Funktion F5).

Grundlage: verdichtete Übersicht in dB über Rural ab ab_khz, je Tag der Median über die Messungen (Rauschboden des
Tages). Rundfunkbänder sind ausgeblendet; eine Kante darf nicht an ihrem Rand liegen.
- Kante: Median der fenster_bloecke Blöcke danach minus davor mindestens kante_db, und der größte Schritt zwischen zwei
  benachbarten Blöcken am Übergang macht mindestens min_steilheit davon aus (scharf). Zählt, wenn sie an mindestens
  min_anteil_tage der Tage an derselben Stelle (± 1 Block) auftritt. Eine steigende und eine folgende fallende Kante im
  Abstand von mindestens plateau_min_mhz bilden ein Plateau.
- Notch: Amateurfunkband (baender_khz, mindestens 3 Blöcke breit), dessen Rauschboden auf beiden Seiten getrennt
  gemessen mindestens notch_db niedriger ist als daneben, an mindestens min_anteil_tage der Tage. Kanten an den Rändern
  einer Notch gehören zu ihr und zählen nicht als eigene Kante.
- Zeitbereich (ab 0.2.0): die ausgewerteten Tage, also die mit mindestens der Hälfte der Messungen. Über die übrigen sagt
  der Helfer nichts aus, auch nicht, dass die Kanten dort fehlen; sie stehen in der Kennzahl nicht_ausgewertet. Bis 0.1.3
  zählten sie am Rand des Zeitraums als Zeit ohne Kanten, dazwischen als Zeit mit Kanten.
Natürliches Rauschen hat keine scharfen Kanten. Notches an mehreren Amateurfunkbändern (ab min_notches) sind das
Erkennungsmerkmal von Powerline (PLC) und VDSL und werden so benannt; Kanten allein gelten als technische Quelle.
"""
from __future__ import annotations
import math
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import ganze_tage, nanmedian, tagesbereiche, uebersicht, z
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"start_khz": 1500.0, "edge_db": 5.0, "window_blocks": 3, "min_steepness": 0.5, "min_fraction_days": 0.5,
            "notch_db": 3.0, "plateau_min_mhz": 1.0, "notch_neighborhood_khz": 300.0, "min_notches": 2}


def kanten_eines_tages(f: np.ndarray, w: np.ndarray, gesperrt: np.ndarray, p: dict) -> list[tuple[int, float]]:
    """(Index des ersten Blocks nach der Kante, Höhe in dB) für ein Tagesspektrum."""
    k = p["window_blocks"]
    kand = []
    for i in range(k, f.size - k + 1):
        vor, nach = w[i - k:i], w[i:i + k]
        if gesperrt[i - k:i + k].any() or np.isnan(vor).any() or np.isnan(nach).any():
            continue
        d = float(np.median(nach) - np.median(vor))
        if abs(d) < p["edge_db"]:
            continue
        schritt = float(np.max(np.diff(w[i - 2:i + 2]) * np.sign(d)))
        if schritt >= p["min_steepness"] * abs(d):
            kand.append((i, d))
    out = []                                                    # je Kante nur der stärkste Index
    for i, d in kand:
        if all(abs(d) >= abs(d2) for i2, d2 in kand if abs(i2 - i) <= k and np.sign(d2) == np.sign(d)) and \
                not any(abs(o[0] - i) <= k and np.sign(o[1]) == np.sign(d) for o in out):
            out.append((i, d))
    return out


def notch(f: np.ndarray, w: np.ndarray, gesperrt: np.ndarray, lo: float, hi: float, umgebung_hz: float) -> float | None:
    """Tiefe der Einsenkung im Band, auf beiden Seiten getrennt gemessen (kleinerer Wert); None = nicht messbar."""
    innen = (f >= lo) & (f <= hi) & ~gesperrt
    breite = max(hi - lo, umgebung_hz)
    links = (f >= lo - breite) & (f < lo) & ~gesperrt
    rechts = (f > hi) & (f <= hi + breite) & ~gesperrt
    if innen.sum() < 3 or links.sum() < 3 or rechts.sum() < 3:
        return None
    m = nanmedian(w[innen])
    return float(min(nanmedian(w[links]) - m, nanmedian(w[rechts]) - m))


@helfer("kanten", "0.2.1", "Scharfe Kanten, Plateaus und Notches an Amateurfunkbändern im Rauschboden (PLC/VDSL-Muster)",
        ("PLATEAU_KANTEN",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("kanten", {}).items() if x in STANDARD}, **parameter}
    u = uebersicht(getattr(k, "uebersicht", []), p["start_khz"], k.cfg.get("broadcast_khz"))
    if u is None or u.alle_f_hz.size < 4 * p["window_blocks"]:
        raise NichtPruefbar(f"zu wenige Frequenzen über {z(p['start_khz'] / 1e3)} MHz")
    f, gesperrt = u.alle_f_hz, u.rundfunk.copy()
    gesperrt[1:] |= u.rundfunk[:-1]                              # Rand eines Rundfunkbands
    gesperrt[:-1] |= u.rundfunk[1:]
    tage, uebrige = ganze_tage(u.gemessen, k.raster_min)
    if not tage:
        raise NichtPruefbar(zu_wenige("Tage mit genug Messwerten", 0, 1))
    spektren = {d: nanmedian(u.alle_werte[:, np.array([t.date() == d for t in u.zeiten])], 1) for d in tage}
    n_min = max(1, math.ceil(p["min_fraction_days"] * len(spektren)))

    notches = []
    for name, (lo, hi) in k.cfg.get("bands_khz", {}).items():
        tiefen = [notch(f, w, gesperrt, lo * 1e3, hi * 1e3, p["notch_neighborhood_khz"] * 1e3) for w in spektren.values()]
        tiefen = [t for t in tiefen if t is not None]
        if tiefen and sum(t >= p["notch_db"] for t in tiefen) >= n_min:
            notches.append({"band": name, "tiefe_db": round(float(np.median(tiefen)), 1), "von_mhz": lo / 1e3, "bis_mhz": hi / 1e3})

    # Ränder der Notches sind selbst scharfe Kanten; sie gehören zur Notch und bilden keine Plateaus
    block_hz = float(np.median(np.diff(f)))
    rand = [x * 1e6 for n in notches for x in (n["von_mhz"], n["bis_mhz"])]
    funde: list[tuple[int, float]] = [x for w in spektren.values() for x in kanten_eines_tages(f, w, gesperrt, p)
                                      if not any(abs(f[x[0]] - r) <= (p["window_blocks"] + 1) * block_hz for r in rand)]
    kanten = []
    for i, d in sorted(funde, key=lambda x: -abs(x[1])):
        if any(abs(i - e["i"]) <= 1 and np.sign(d) == np.sign(e["db"]) for e in kanten):
            continue
        gleich = [d2 for i2, d2 in funde if abs(i2 - i) <= 1 and np.sign(d2) == np.sign(d)]
        if len(gleich) >= n_min:
            kanten.append({"i": i, "db": float(np.median(gleich)), "tage": min(len(gleich), len(spektren))})
    kanten.sort(key=lambda e: e["i"])

    plateaus = []
    for a in (e for e in kanten if e["db"] > 0):
        b = next((e for e in kanten if e["i"] > a["i"] and e["db"] < 0), None)
        if b and (f[b["i"]] - f[a["i"]]) / 1e6 >= p["plateau_min_mhz"] and \
                not any(e["db"] > 0 for e in kanten if a["i"] < e["i"] < b["i"]):
            plateaus.append({"von_mhz": round(float(f[a["i"]]) / 1e6, 2), "bis_mhz": round(float(f[b["i"] - 1]) / 1e6, 2),
                             "hub_db": round(min(a["db"], -b["db"]), 1)})

    if not kanten and not notches:
        return []
    gruppen = []                                    # (Überschrift, Einträge); Version 0.1.2 auch als Gliederung
    if plateaus:
        gruppen.append(("Plateau", [f"{z(x['von_mhz'], 2)}–{z(x['bis_mhz'], 2)} MHz (+{z(x['hub_db'])} dB)" for x in plateaus]))
    if kanten:
        gruppen.append(("Kanten bei", [f"{z(f[e['i']] / 1e6, 2)} MHz ({'+' if e['db'] > 0 else '−'}{z(abs(e['db']))} dB)"
                                       for e in kanten]))
    if notches:
        gruppen.append(("Notches in", [f"{n['band']} (−{z(n['tiefe_db'])} dB)" for n in notches]))
    deutung = "Muster von Powerline (PLC) oder VDSL" if len(notches) >= p["min_notches"] else "technische Quelle?"
    text = ("Rauschboden mit scharfen Strukturen: " + "; ".join(f"{k} {', '.join(e)}" for k, e in gruppen) + " – " + deutung)
    gliederung = [mm.punkt("Rauschboden mit scharfen Strukturen")] + \
        [mm.punkt(f"{k}:", *e) if len(e) > 1 else mm.punkt(f"{k} {e[0]}") for k, e in gruppen] + [mm.punkt(deutung)]
    bereiche = (([{"von_mhz": x["von_mhz"], "bis_mhz": x["bis_mhz"]} for x in plateaus] or
                 [{"von_mhz": round(f[e["i"]] / 1e6 - 0.1, 2), "bis_mhz": round(f[e["i"]] / 1e6 + 0.1, 2)} for e in kanten])
                + [{"von_mhz": n["von_mhz"], "bis_mhz": n["bis_mhz"]} for n in notches])
    kz = {"kanten": [{"mhz": round(float(f[e["i"]]) / 1e6, 3), "db": round(e["db"], 1), "tage": e["tage"]} for e in kanten],
          "plateaus": plateaus, "notches": notches, "tage": len(spektren), "bereiche": bereiche,
          **mm.nicht_ausgewertet(tagesbereiche(uebrige))}
    return [mm.Merkmal("Kanten im Rauschboden", "warnung", text, tagesbereiche(tage), kategorie="PLATEAU_KANTEN", kennzahlen=kz,
                       gliederung=gliederung)]
