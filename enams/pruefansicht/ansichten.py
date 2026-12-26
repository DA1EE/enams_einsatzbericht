"""Frequenzfenster und Marken je Kategorie: wo der allgemeine Ausschnitt (± Rand um den Frequenzbereich) nicht passt.

- OBERWELLEN_TAKTFREQUENZ (linien): LF 66–200 kHz mit den Vielfachen der Grundfrequenz als Marken (der Bereich des
  Merkmals reicht bis in die Bänder und wäre als Ganzes zu breit); dazu die Bänder mit nachgewiesenem Kamm.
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
from . import Frequenzfenster, frequenzbereiche_hz, frequenzfenster

LF_HZ = (66e3, 200e3)
MAX_MARKEN = 80                                  # dichter gezeichnet wären Marken nicht mehr zu unterscheiden
ZEITRAND_H = {"PEGELSPRUNG_DAUERHAFT": 12.0}


def zeitparameter(f: Merkmal, p: dict) -> dict:
    """Parameter der Zeitfenster für ein Merkmal (größerer Rand je Kategorie, siehe ZEITRAND_H)."""
    rand = ZEITRAND_H.get(f.kategorie)
    return {**p, "time_margin_h": max(p["time_margin_h"], rand)} if rand else p


def _z(x: float, stellen: int = 2) -> str:
    return f"{x:.{stellen}f}".replace(".", ",")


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
    if f.kategorie == "OBERWELLEN_TAKTFREQUENZ" and kz.get("grundfrequenz_khz"):
        f0 = kz["grundfrequenz_khz"] * 1e3
        linien = [x["f_khz"] * 1e3 for x in kz.get("linien", []) if isinstance(x, dict) and "f_khz" in x]
        breite = 1.5 * 305.17
        lf = Frequenzfenster(*LF_HZ, [(x - breite, x + breite) for x in linien if LF_HZ[0] <= x <= LF_HZ[1]],
                             _kamm(*LF_HZ, f0), f"Vielfache der Grundfrequenz {_z(f0 / 1e3, 3)} kHz")
        baender = [(b["von_mhz"] * 1e6, b["bis_mhz"] * 1e6) for b in kz.get("baender_nachgewiesen", [])
                   if isinstance(b, dict) and "von_mhz" in b]
        weitere, ohne = frequenzfenster(baender, {**p, "max_freq_groups": max(0, int(p["max_freq_groups"]) - 1)})
        return [lf] + weitere, ohne
    bereiche = frequenzbereiche_hz(f)
    if not bereiche:
        return [], 0
    fenster, ohne = frequenzfenster(bereiche, p)
    for w in fenster:
        if f.kategorie == "RASTERSTOERER" and kz.get("abstand_khz"):
            if kz.get("bezugslinie_khz"):        # raster 0.7.0: the offset is extrapolated to 0 Hz and too inaccurate
                d = kz["abstand_genau_khz"] * 1e3
                w.marken_hz = _kamm(w.lo_hz, w.hi_hz, d, kz["bezugslinie_khz"] * 1e3 % d)
                w.marken_text = f"Kamm: Abstand {_z(kz['abstand_genau_khz'], 3)} kHz, Bezugslinie {_z(kz['bezugslinie_khz'])} kHz"
            else:
                w.marken_hz = _kamm(w.lo_hz, w.hi_hz, kz["abstand_khz"] * 1e3, kz.get("versatz_khz", 0.0) * 1e3)
                w.marken_text = f"Kamm: Abstand {_z(kz['abstand_khz'], 3)} kHz, Versatz {_z(kz.get('versatz_khz', 0.0))} kHz"
            # ab raster 0.4.0: Güte der Erkennung, damit Grenzfälle und als Teiler erkannte Messungen auffallen
            if kz.get("besetzung_median") is not None:
                w.marken_text += f", Besetzung {kz['besetzung_median'] * 100:.0f} %"
            if kz.get("kohaerenz_median") is not None:
                w.marken_text += f", Kohärenz {_z(kz['kohaerenz_median'], 2)}"
            teiler = {k: n for k, n in (kz.get("teiler") or {}).items() if k != "1"}
            if teiler:
                w.marken_text += ", als Teiler/Vielfaches erkannt: " + ", ".join(f"{n}× {k}" for k, n in teiler.items())
        elif f.kategorie == "SCHMALBANDIGER_DAUERTRAEGER" and kz.get("frequenz_khz"):
            w.marken_hz = [kz["frequenz_khz"] * 1e3]
            w.marken_text = f"Träger {_z(kz['frequenz_khz'])} kHz"
        elif f.kategorie == "PLATEAU_KANTEN" and kz.get("kanten"):
            w.marken_hz = [k["mhz"] * 1e6 for k in kz["kanten"] if w.lo_hz <= k["mhz"] * 1e6 <= w.hi_hz]
            w.marken_text = "Kanten"
        elif f.kategorie.startswith("DCF77"):
            w.marken_hz = [77.5e3]
            w.marken_text = "DCF77 77,5 kHz"
    return fenster, ohne
