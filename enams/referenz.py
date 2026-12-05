"""Referenzen: Rauschkategorien nach ITU-R P.372, Bandbreitenumrechnung, Sonnenstand.

Geprüft gegen die enams.de-Diagramme (Station 332, 30.11.2026): Abweichung ca. ±1–2 dB.
"""
from __future__ import annotations
import datetime as dt, math
import numpy as np

# ITU-R P.372: Fam = c - d*log10(f/MHz); Abstände der Kategorien zu "rural"
KATEGORIEN_DB_UEBER_RURAL = {"rural": 0.0, "residential": 5.3, "city": 9.6}


def fa_rural_db(f_hz) -> np.ndarray:
    return 67.2 - 27.7 * np.log10(np.asarray(f_hz, float) / 1e6)


def e_rural_dbuvm(f_hz, bandbreite_hz: float) -> np.ndarray:
    """Feldstärke der Rural-Kurve in dBµV/m für die Bandbreite b: E = Fa + 20 log f + 10 log b - 95,5."""
    f_mhz = np.asarray(f_hz, float) / 1e6
    return fa_rural_db(f_hz) + 20 * np.log10(f_mhz) + 10 * np.log10(bandbreite_hz) - 95.5


def db_ueber_rural(werte_dbuvm: np.ndarray, f_hz: np.ndarray, bandbreite_hz: float) -> np.ndarray:
    """Messwerte (Bins x Zeiten) in dB über Rural umrechnen."""
    return werte_dbuvm - e_rural_dbuvm(f_hz, bandbreite_hz)[:, None]


def leistungssumme_db(werte_db: np.ndarray, achse: int = 0) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return 10 * np.log10(np.sum(10 ** (np.asarray(werte_db) / 10), axis=achse))


def pegel_bandbreite(f_hz: np.ndarray, werte_dbuvm: np.ndarray, mitte_hz: float, n_bins: int) -> np.ndarray:
    """Pegel in einer breiteren Bandbreite: Leistungssumme von n_bins benachbarten Bins um mitte_hz.
    1,52 kHz = 5, 2,75 kHz = 9, 9,15 kHz = 30 Bins à 305,17 Hz."""
    c = int(np.argmin(np.abs(f_hz - mitte_hz)))
    lo = c - n_bins // 2
    if lo < 0 or lo + n_bins > len(f_hz):
        raise ValueError("Frequenzfenster nicht vollständig in den Daten enthalten")
    return leistungssumme_db(werte_dbuvm[lo:lo + n_bins], achse=0)


# ---------- Sonnenstand (NOAA-Algorithmus, ca. 1 Minute genau) ----------

def sonnenzeiten_utc(tag: dt.date, lat: float, lon: float):
    """Sonnenauf- und -untergang in UTC; (None, None) bei Polarnacht/Mitternachtssonne."""
    n = tag.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    cos_ha = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
    if not -1 <= cos_ha <= 1:
        return None, None
    ha = math.degrees(math.acos(cos_ha))
    mitternacht = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    auf = mitternacht + dt.timedelta(minutes=720 - 4 * (lon + ha) - eqtime)
    unter = mitternacht + dt.timedelta(minutes=720 - 4 * (lon - ha) - eqtime)
    return auf, unter


def sonnenhoehe(t: dt.datetime, lat: float, lon: float) -> float:
    """Höhe der Sonne über dem Horizont in Grad zum Zeitpunkt t (UTC), NOAA-Näherung ohne Refraktion."""
    t = t.astimezone(dt.timezone.utc)
    g = 2 * math.pi / 365 * (t.timetuple().tm_yday - 1 + (t.hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    wahre_zeit = t.hour * 60 + t.minute + t.second / 60 + eqtime + 4 * lon
    ha, phi = math.radians(wahre_zeit / 4 - 180), math.radians(lat)
    return math.degrees(math.asin(math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)))
