"""Gemeinsame Aufbereitung der Messreihen für die Muster-Helfer (Architektur 7i, „Muster in den Messdaten“).

- bandpegel(): Pegel je Band und Messung als Median über die Bins (Rauschboden, robust gegen einzelne Signale).
- basislinie(): Median je Tageszeit über alle Tage; Residuum = Pegel − Basislinie (Tagesgang herausgerechnet).
- uebersicht(): gesamter Messbereich (verdichtete Blöcke) in dB über Rural, Rundfunkbänder und Frequenzen unter
  ab_khz ausgeblendet.
- robuste Kennwerte (MAD) und Zeitbereiche aus aufeinanderfolgenden Messungen.
- ganze_tage(): welche Tage die Helfer beurteilen, die ganze Tage auswerten, und welche nicht.
- rangtest(): hängen zwei Reihen zusammen, mehr als der Zufall erwarten lässt?

Nur Messdaten, keine KI. Änderungen hier wirken auf mehrere Helfer: deren Versionen gemeinsam prüfen.
"""
from __future__ import annotations
import datetime as dt, warnings
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import permutations
import numpy as np
from .referenz import db_ueber_rural

UTC = dt.timezone.utc
EXAKT_BIS = 8                                       # rangtest: bis zu so vielen Wertepaaren alle Vertauschungen (8! = 40320)
# Rundfunkbänder (kHz) – dort liegen Sender dicht an dicht, sie werden für Rauschanalysen ausgeblendet
RUNDFUNK_KHZ = [(148, 284), (522, 1611), (2300, 2495), (3200, 3400), (3900, 4000), (4750, 5060), (5900, 6200),
                (7200, 7450), (9400, 9900), (11600, 12100), (13570, 13870), (15100, 15800), (17480, 17900),
                (18900, 19020), (21450, 21850), (25670, 26100)]


def z(x: float, n: int = 1) -> str:
    """Zahl für Merkmalstexte: Dezimalkomma, echtes Minuszeichen."""
    return f"{x:.{n}f}".replace(".", ",").replace("-", "−")


def mad(x: np.ndarray, achse=None) -> np.ndarray:
    """Median der absoluten Abweichung, auf die Standardabweichung der Normalverteilung skaliert (· 1,4826)."""
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = np.nanmedian(x, axis=achse, keepdims=achse is not None)
        return 1.4826 * np.nanmedian(np.abs(x - m), axis=achse)


def nanmedian(x, achse=None):
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(x, axis=achse)


@dataclass
class Bandreihe:
    name: str                     # Bandname aus baender_khz oder „a–b MHz“
    lo_hz: float
    hi_hz: float
    zeiten: list[dt.datetime]
    pegel: np.ndarray             # dBµV/m je Messung (Median über die Bins), NaN = keine Daten

    @property
    def kennzahlen(self) -> dict:
        return {"band": self.name, "von_mhz": round(self.lo_hz / 1e6, 3), "bis_mhz": round(self.hi_hz / 1e6, 3)}


def bandname(lo_hz: float, hi_hz: float, cfg: dict) -> str:
    for name, (a, b) in cfg.get("bands_khz", {}).items():
        if abs(a * 1e3 - lo_hz) < 2e3 and abs(b * 1e3 - hi_hz) < 2e3:
            return name
    return f"{z(lo_hz / 1e6, 2)}–{z(hi_hz / 1e6, 2)} MHz"


def bandpegel(spektren: list, cfg: dict) -> list[Bandreihe]:
    """Zeitreihe des Rauschbodens je Frequenzbereich (Spektren je Tag werden je Bereich verbunden)."""
    from .helfer.aenderung import bereiche_zusammenfuehren
    out = []
    for b in bereiche_zusammenfuehren(spektren):
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            pegel = np.nanmedian(b["werte"], axis=0)
        lo, hi = float(b["f"][0]), float(b["f"][-1])
        out.append(Bandreihe(bandname(lo, hi, cfg), lo, hi, b["zeiten"], pegel))
    return out


def slot(t: dt.datetime, raster_min: int) -> int:
    """Index der Tageszeit im Messraster (0 = 00:00 UTC)."""
    return (t.hour * 60 + t.minute) // raster_min


def basislinie(zeiten: list[dt.datetime], werte: np.ndarray, raster_min: int) -> np.ndarray:
    """Median je Tageszeit über alle Tage, für jede Messung; Residuum = werte − basislinie(...)."""
    slots = np.array([slot(t, raster_min) for t in zeiten])
    basis = np.full(werte.shape, np.nan)
    for s in np.unique(slots):
        m = slots == s
        basis[m] = nanmedian(werte[m])
    return basis


def zeitbereiche(zeiten: list[dt.datetime], schritt: dt.timedelta, max_luecke: int = 1) -> list[tuple[dt.datetime, dt.datetime]]:
    """Aufeinanderfolgende Messungen zu Bereichen [Beginn, Ende) verbinden; Abstand bis (max_luecke + 1) Messschritte."""
    out: list[list[dt.datetime]] = []
    for t in sorted(zeiten):
        if out and t - out[-1][1] <= max_luecke * schritt:
            out[-1][1] = t + schritt
        else:
            out.append([t, t + schritt])
    return [(a, b) for a, b in out]


def ganze_tage(zeiten: Iterable[dt.datetime], raster_min: int) -> tuple[list[dt.date], list[dt.date]]:
    """UTC days with at least half of the measurements, which helpers judge as a whole, and the other days with measurements,
    about which they say nothing (merkmale.nicht_ausgewertet)."""
    anzahl = Counter(t.date() for t in zeiten)
    ganze = sorted(d for d, n in anzahl.items() if n >= 0.5 * 24 * 60 / raster_min)
    return ganze, sorted(anzahl.keys() - set(ganze))


def tagesbereiche(tage: Iterable[dt.date]) -> list[tuple[dt.datetime, dt.datetime]]:
    """Time ranges of whole UTC days; consecutive days form one range."""
    return zeitbereiche([dt.datetime.combine(d, dt.time(), UTC) for d in tage], dt.timedelta(days=1), 0)


def _acf(t: list[dt.datetime], x: np.ndarray, abstand: dt.timedelta) -> float:
    """Autokorrelation bei diesem Abstand (nur Paare, deren Zeitabstand genau so groß ist)."""
    index = {s: i for i, s in enumerate(t)}
    j = [(i, index[s + abstand]) for i, s in enumerate(t) if s + abstand in index]
    if len(j) < 3:
        return 0.0
    a, b = x[[i for i, _ in j]], x[[i for _, i in j]]
    if np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def n_effektiv(t: list[dt.datetime], rx: np.ndarray, ry: np.ndarray, max_abstand: int, schritt: dt.timedelta) -> float:
    """Effektive Stichprobengröße N / (1 + 2 Σ (1 − k/N) ρx(k) ρy(k)), k = 1 … max_abstand Schritte (höchstens N)."""
    n = len(t)
    s = sum((1 - k / n) * _acf(t, rx, k * schritt) * _acf(t, ry, k * schritt) for k in range(1, min(max_abstand, n - 1) + 1))
    nenner = 1 + 2 * s
    return float(n if nenner <= 0 else min(n, n / nenner))


def rangtest(t: list[dt.datetime], x: np.ndarray, y: np.ndarray, max_abstand: int, schritt: dt.timedelta = dt.timedelta(hours=1),
             nur_gleichsinnig: bool = False) -> dict | None:
    """Rangkorrelation r, effektive Stichprobengröße und p-Wert; None = nicht bestimmbar. Bis EXAKT_BIS Wertepaare ist der
    p-Wert exakt: Anteil aller Vertauschungen mit mindestens so großem r, Gleichstände eingeschlossen. Darüber folgt er mit der
    t-Verteilung aus der effektiven Stichprobengröße, weil aufeinanderfolgende Werte (Abstand schritt, bis max_abstand Schritte)
    voneinander abhängen. Zweiseitig; nur_gleichsinnig: einseitig, wenn nur r > 0 als Zusammenhang zählt."""
    from scipy.stats import rankdata, t as student
    if np.std(x) == 0 or np.std(y) == 0:
        return None
    n = len(t)
    rx, ry = rankdata(x) - (n + 1) / 2, rankdata(y) - (n + 1) / 2
    r = float(np.corrcoef(rx, ry)[0, 1])
    if n <= EXAKT_BIS:
        n_eff, alle, hier = float(n), np.array(list(permutations(ry))) @ rx, ry @ rx           # proportional zu r
        p = float(np.mean(alle >= hier - 1e-9 if nur_gleichsinnig else np.abs(alle) >= abs(hier) - 1e-9))
    else:
        n_eff = n_effektiv(t, rx, ry, max_abstand, schritt)
        if n_eff <= 3:
            p = 1.0
        else:
            wert = (r if nur_gleichsinnig else abs(r)) * np.sqrt((n_eff - 2) / max(1 - r * r, 1e-12))
            p = float((1 if nur_gleichsinnig else 2) * student.sf(wert, n_eff - 2))
    return {"r": r, "n_eff": n_eff, "p": p}


@dataclass
class Uebersicht:
    f_hz: np.ndarray              # Blockmitten ab ab_khz ohne Rundfunkbänder (ausgewertete Blöcke)
    zeiten: list[dt.datetime]
    werte: np.ndarray             # dB über Rural bei Bin-Bandbreite (Blöcke x Messungen)
    alle_f_hz: np.ndarray         # alle Blöcke ab ab_khz (für Kanten), mit Rundfunk
    alle_werte: np.ndarray
    rundfunk: np.ndarray          # Maske über alle_f_hz: Block liegt in einem Rundfunkband

    @property
    def gemessen(self) -> list[dt.datetime]:
        """Times with values; measurements during own radio operation are masked and have none."""
        return [t for t, da in zip(self.zeiten, np.isfinite(self.werte).any(axis=0)) if da]


def uebersicht(spektren: list, ab_khz: float = 1500.0, rundfunk_khz=None) -> Uebersicht | None:
    """Verdichtete Spektren je Tag zu einer Matrix verbinden. Ausgeblendet werden Blöcke unter ab_khz und in
    Rundfunkbändern. Die Auswahl hängt nur von der Frequenz ab, nicht von den Messwerten: Eine Auswahl nach der
    Schwankung über die Zeit blendete längere Störungen samt ihren Blöcken aus (breitband bis 0.1.2)."""
    teile = [sp for sp in spektren if sp.frequenzen_hz.size and sp.zeiten_utc]
    if not teile:
        return None
    f = teile[0].frequenzen_hz
    paare = sorted((t, db_ueber_rural(sp.werte_dbuvm[:, [j]], sp.frequenzen_hz, sp.bin_breite_hz)[:, 0])
                   for sp in teile if sp.frequenzen_hz.size == f.size for j, t in enumerate(sp.zeiten_utc))
    zeiten = [t for t, _ in paare]
    w = np.column_stack([s for _, s in paare])
    ab = f >= ab_khz * 1e3
    rf = np.zeros(f.size, bool)
    for a, b in (rundfunk_khz or RUNDFUNK_KHZ):
        rf |= (f >= a * 1e3) & (f <= b * 1e3)
    m = ab & ~rf
    return Uebersicht(f[m], zeiten, w[m], f[ab], w[ab], rf[ab])
