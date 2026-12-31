"""Marken je Kategorie in den allgemeinen Ausschnitten (± Rand um jeden Frequenzbereich).

- OBERWELLEN_TAKTFREQUENZ (linien): im Ausschnitt mit den LF-Linien die Vielfachen der Grundfrequenz, ohne erkennbare
  Grundfrequenz die Linien selbst. Markiert sind dort nur die Linien, nicht das ganze Stück dazwischen: Der Pegelverlauf
  zeigt so ihr Schalten.
- RASTERSTOERER (raster): Kammzähne f = n × Abstand + Versatz als Marken.
- SCHMALBANDIGER_DAUERTRAEGER (dauertraeger): die Trägerfrequenz als Marke.
- PLATEAU_KANTEN (kanten): die Kanten als Marken.
- DCF77_*: 77,5 kHz als Marke.
Zeitfenster: PEGELSPRUNG_DAUERHAFT (sprung) wird an der Stufe und an der Rückkehr gezeigt (merkmale.anzeigebereiche), nicht
über die ganze Zeit mit dem höheren Pegel; der Rand ist dort mindestens ZEITRAND_H Stunden, damit Davor und Danach zu sehen
sind.
Alle übrigen Kategorien: allgemeiner Ausschnitt ohne Marken. Breitbandige Merkmale (z. B. breitband ab 1,5 MHz)
ergeben so den ganzen Messbereich, im Wasserfall verdichtet.
"""
from __future__ import annotations
import math
from ..merkmale import Merkmal
from ..zeitreihen import z
from . import Frequenzfenster, frequenzfenster

LINIE_HZ = 1.5 * 305.17                          # halbe Breite einer LF-Linie
MAX_MARKEN = 80                                  # dichter gezeichnet wären Marken nicht mehr zu unterscheiden
ZEITRAND_H = {"PEGELSPRUNG_DAUERHAFT": 12.0}


def zeitparameter(f: Merkmal, p: dict) -> dict:
    """Parameter der Zeitfenster für ein Merkmal (größerer Rand je Kategorie, siehe ZEITRAND_H)."""
    rand = ZEITRAND_H.get(f.kategorie)
    return {**p, "time_margin_h": max(p["time_margin_h"], rand)} if rand else p


def _kamm(lo: float, hi: float, abstand: float, versatz: float = 0.0) -> list[float]:
    if abstand <= 0:
        return []
    n0, n1 = math.ceil((lo - versatz) / abstand), math.floor((hi - versatz) / abstand)
    if n1 - n0 + 1 > MAX_MARKEN:
        return []
    return [n * abstand + versatz for n in range(max(n0, 1), n1 + 1)]


def ansicht(f: Merkmal, p: dict) -> tuple[list[Frequenzfenster], int]:
    """Frequenzfenster eines Merkmals und Zahl der nicht gezeigten; leer, wenn das Merkmal keinen Frequenzbezug hat."""
    kz = f.kennzahlen
    bereiche = f.frequenzbereiche_hz()
    if not bereiche:
        return [], 0
    fenster, ohne = frequenzfenster(bereiche, p)
    for w in fenster:
        if f.kategorie == "RASTERSTOERER" and kz.get("abstand_khz"):
            tage = {t: x["linien_mhz"] for t, x in (kz.get("je_tag") or {}).items() if x.get("linien_mhz")}
            if kz.get("bezugslinie_khz"):        # the offset at 0 Hz would be extrapolated and too inaccurate
                d = kz["abstand_genau_khz"] * 1e3
                w.marken_hz = _kamm(w.lo_hz, w.hi_hz, d, kz["bezugslinie_khz"] * 1e3 % d)
                w.marken_text = f"Kamm: Abstand {z(kz['abstand_genau_khz'], 3)} kHz, Bezugslinie {z(kz['bezugslinie_khz'], 2)} kHz"
            elif tage:                           # drifting comb: lines of the day with most of them
                tag = max(tage, key=lambda t: len(tage[t]))
                w.marken_hz = [x * 1e6 for x in tage[tag] if w.lo_hz <= x * 1e6 <= w.hi_hz][:MAX_MARKEN]
                w.marken_text = f"Kamm: Abstand {z(kz['abstand_khz'], 3)} kHz, Linien vom {tag}"
            else:                                # protocols up to raster 0.8
                w.marken_hz = _kamm(w.lo_hz, w.hi_hz, kz["abstand_khz"] * 1e3, kz.get("versatz_khz", 0.0) * 1e3)
                w.marken_text = f"Kamm: Abstand {z(kz['abstand_khz'], 3)} kHz, Versatz {z(kz.get('versatz_khz', 0.0), 2)} kHz"
            if kz.get("besetzung") is not None:
                w.marken_text += f", {kz['besetzung'] * 100:.0f} % der Plätze belegt"
        elif f.kategorie == "OBERWELLEN_TAKTFREQUENZ":
            linien = [x["f_khz"] * 1e3 for x in kz.get("linien", []) if w.lo_hz <= x["f_khz"] * 1e3 <= w.hi_hz]
            if linien:                                    # not in the bands: the high order multiplies the error of the base frequency
                w.markiert = [(x - LINIE_HZ, x + LINIE_HZ) for x in linien]
                w.marken_hz, w.marken_text = linien, "Linien"
                if kz.get("grundfrequenz_khz"):
                    w.marken_hz = _kamm(w.lo_hz, w.hi_hz, kz["grundfrequenz_khz"] * 1e3)
                    w.marken_text = f"Vielfache der Grundfrequenz {z(kz['grundfrequenz_khz'], 3)} kHz"
        elif f.kategorie == "SCHMALBANDIGER_DAUERTRAEGER" and kz.get("frequenz_khz"):
            w.marken_hz = [kz["frequenz_khz"] * 1e3]
            w.marken_text = f"Träger {z(kz['frequenz_khz'], 2)} kHz"
        elif f.kategorie == "PLATEAU_KANTEN" and kz.get("kanten"):
            w.marken_hz = [k["mhz"] * 1e6 for k in kz["kanten"] if w.lo_hz <= k["mhz"] * 1e6 <= w.hi_hz]
            w.marken_text = "Kanten"
        elif f.kategorie.startswith("DCF77"):
            w.marken_hz = [77.5e3]
            w.marken_text = "DCF77 77,5 kHz"
    return fenster, ohne
