"""Gemeinsame Aufbereitung der Messreihen für die Muster-Helfer (Architektur 7i, „Muster in den Messdaten“).

- bandpegel(): Pegel je Band und Messung als Median über die Bins (Rauschboden, robust gegen einzelne Signale).
- basislinie(): Median je Tageszeit über alle Tage; Residuum = Pegel − Basislinie (Tagesgang herausgerechnet).
- uebersicht(): gesamter Messbereich (verdichtete Blöcke) in dB über Rural, Rundfunkbänder, Frequenzen unter
  ab_khz und dauerhaft belegte Blöcke (Sender) ausgeblendet.
- robuste Kennwerte (MAD) und Zeitbereiche aus aufeinanderfolgenden Messungen.

Nur Messdaten, keine KI. Änderungen hier wirken auf mehrere Helfer: deren Versionen gemeinsam prüfen.
"""
from __future__ import annotations
import datetime as dt, warnings
from dataclasses import dataclass
import numpy as np
from .referenz import db_ueber_rural

UTC = dt.timezone.utc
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
    for name, (a, b) in cfg.get("baender_khz", {}).items():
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


@dataclass
class Uebersicht:
    f_hz: np.ndarray              # Blockmitten, nur ausgewertete Blöcke
    zeiten: list[dt.datetime]
    werte: np.ndarray             # dB über Rural bei Bin-Bandbreite (Blöcke x Messungen)
    alle_f_hz: np.ndarray         # alle Blöcke ab ab_khz (für Kanten), mit Rundfunk
    alle_werte: np.ndarray
    rundfunk: np.ndarray          # Maske über alle_f_hz: Block liegt in einem Rundfunkband


def uebersicht(spektren: list, ab_khz: float = 1500.0, belegt_db: float = 6.0, rundfunk_khz=None) -> Uebersicht | None:
    """Verdichtete Spektren je Tag zu einer Matrix verbinden. Ausgeblendet werden Blöcke unter ab_khz, in Rundfunkbändern
    und dauerhaft belegte Blöcke (90-%-Quantil über die Zeit mehr als belegt_db über dem Median: Sender)."""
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
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        belegt = np.nanpercentile(w, 90, axis=1) - np.nanmedian(w, axis=1) > belegt_db
    m = ab & ~rf & ~belegt
    return Uebersicht(f[m], zeiten, w[m], f[ab], w[ab], rf[ab])
