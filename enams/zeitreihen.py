"""Gemeinsame Aufbereitung der Messreihen (Architektur 7i, „Muster in den Messdaten“). Helfer und Bericht nutzen dieses Modul,
nie umgekehrt; was mehrere von ihnen mit Zeiten, Pegeln und Bereichen tun, steht nur hier.

- z(): Zahlenformat aller Texte.
- bereiche_zusammenfuehren(): Spektren je Tag zu einer Matrix je Band verbinden; bandmedian(): Rauschboden je Messung.
- bandpegel(): Pegel je Band und Messung als Median über die Bins (Rauschboden, robust gegen einzelne Signale).
- basislinie(): Median je Tageszeit über alle Tage; Residuum = Pegel − Basislinie (Tagesgang herausgerechnet).
- uebersicht(): gesamter Messbereich (verdichtete Blöcke) in dB über Rural, Rundfunkbänder und Frequenzen unter
  ab_khz ausgeblendet.
- tagesform(): Form des Tagesgangs ohne Pegel.
- folgt(), laeufe(), folgen(), zeitbereiche(), vereinigen(): Lücken, Folgen von Messungen und Bereiche.
- kanten(): scharfe Pegelsprünge.
- robuste Kennwerte (MAD).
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
# Transmitters between 66 and 200 kHz, not interference for linien and dauertraeger (defaults of the configuration section linien)
SENDER_LANGWELLE = {"known_khz": [77.5, 129.1, 135.6, 139.0, 147.3, 153.0, 162.0, 171.0, 177.0, 183.0, 189.0, 198.0],
                    "known_tolerance_khz": 0.8}
KANTE_FENSTER, KANTE_STEILHEIT = 3, 0.4             # kanten: measurements on each side, share of the largest single step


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


def bandmedian(werte: np.ndarray) -> np.ndarray:
    """Noise floor per measurement: median over the bins (rows); NaN for a measurement without a finite value."""
    return np.where(np.isfinite(werte).any(axis=0), nanmedian(werte, 0), np.nan)


def mittel_db(werte: np.ndarray) -> np.ndarray:
    """Mean power per bin (row) in dB; a bin without a valid value (gap in the data) stays NaN."""
    with np.errstate(divide="ignore", invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return 10 * np.log10(np.nanmean(10 ** (werte / 10), axis=1))


# ---------- levels per band ----------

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


def _nach_zeit(teile: Iterable[tuple[list[dt.datetime], np.ndarray]]) -> tuple[list[dt.datetime], np.ndarray]:
    """Join matrices (rows x measurements) with their times in the order of time. If a time occurs twice, the first column counts."""
    spalten: dict[dt.datetime, np.ndarray] = {}
    for zeiten, werte in teile:
        for j, t in enumerate(zeiten):
            spalten.setdefault(t, werte[:, j])
    zeiten = sorted(spalten)
    return zeiten, np.column_stack([spalten[t] for t in zeiten])


def bereiche_zusammenfuehren(spektren: list) -> list[dict]:
    """Join the spectra of the days to one time series per frequency range (same bins = same range), lowest range first."""
    gruppen: dict[tuple, list] = {}
    for sp in spektren:
        if sp.frequenzen_hz.size and sp.zeiten_utc:
            f = sp.frequenzen_hz
            gruppen.setdefault((round(float(f[0])), round(float(f[-1])), f.size), []).append(sp)
    out = []
    for g in gruppen.values():
        zeiten, werte = _nach_zeit((sp.zeiten_utc, sp.werte_dbuvm) for sp in g)
        out.append({"f": g[0].frequenzen_hz, "bw": g[0].bin_breite_hz, "zeiten": zeiten, "werte": werte})
    return sorted(out, key=lambda b: b["f"][0])


def bandpegel(spektren: list, cfg: dict) -> list[Bandreihe]:
    """Zeitreihe des Rauschbodens je Frequenzbereich (Spektren je Tag werden je Bereich verbunden)."""
    out = []
    for b in bereiche_zusammenfuehren(spektren):
        lo, hi = float(b["f"][0]), float(b["f"][-1])
        out.append(Bandreihe(bandname(lo, hi, cfg), lo, hi, b["zeiten"], bandmedian(b["werte"])))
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


def tagesform(zeiten: list, werte: np.ndarray, raster_min: int) -> np.ndarray:
    """Form des Tagesgangs ohne Pegel, für jede Messung: Median je Tageszeit über die um ihren Tagesmedian bereinigten
    Tage. Eine Stufe verschiebt nur den Pegel ihrer Tage und bleibt deshalb im Residuum werte − tagesform stehen."""
    tage = np.array([t.date().toordinal() for t in zeiten])
    bereinigt = werte.astype(float).copy()
    for d in np.unique(tage):
        m = tage == d
        bereinigt[m] -= nanmedian(werte[m])
    return basislinie(zeiten, bereinigt, raster_min)


# ---------- times: gaps, runs and ranges ----------

def folgt(vorher: dt.datetime, nachher: dt.datetime, schritt: dt.timedelta) -> bool:
    """Is nachher the next measurement after vorher? More than 1.5 steps of the grid are a gap."""
    return nachher - vorher <= 1.5 * schritt


def laeufe(an: np.ndarray, zeiten: list[dt.datetime], schritt: dt.timedelta, mindestens: int = 1) -> list[tuple[int, int]]:
    """Runs of consecutive measurements with an = True, first and last index inclusive, with at least mindestens measurements."""
    out: list[list[int]] = []
    for j in np.flatnonzero(an).tolist():
        if out and j == out[-1][1] + 1 and folgt(zeiten[j - 1], zeiten[j], schritt):
            out[-1][1] = j
        else:
            out.append([j, j])
    return [(a, b) for a, b in out if b - a + 1 >= mindestens]


def folgen(werte: Iterable, hoechstens) -> list[list]:
    """Split times, days or frequencies into groups in which neighbours are at most hoechstens apart; ascending, each value once."""
    out: list[list] = []
    for x in sorted(set(werte)):
        if out and x - out[-1][-1] <= hoechstens:
            out[-1].append(x)
        else:
            out.append([x])
    return out


def zeitbereiche(zeiten: Iterable[dt.datetime], schritt: dt.timedelta, max_luecke: int = 1) -> list[tuple[dt.datetime, dt.datetime]]:
    """Aufeinanderfolgende Messungen zu Bereichen [Beginn, Ende) verbinden; Abstand bis (max_luecke + 1) Messschritte."""
    return [(g[0], g[-1] + schritt) for g in folgen(zeiten, (max_luecke + 1) * schritt)]


def vereinigen(bereiche: Iterable[tuple], hoechstens=None) -> list[tuple]:
    """Union of ranges of times or frequencies: overlapping and adjoining ones become one; with hoechstens only as long as the
    joined range does not get longer than that."""
    out: list[list] = []
    for a, b in sorted(bereiche):
        if out and a <= out[-1][1] and (hoechstens is None or max(out[-1][1], b) - out[-1][0] <= hoechstens):
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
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


# ---------- edges ----------

def kanten(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, schwelle_db: float, fenster: int = KANTE_FENSTER,
           min_steilheit: float = KANTE_STEILHEIT) -> list[dict]:
    """Scharfe Pegelsprünge (Schritt 2 des Helfers aenderung): Median der fenster Messungen danach minus davor mindestens schwelle_db,
    größter Einzelschritt mindestens min_steilheit des Sprungs, keine Lücke. Rückgabe je Kante: i = erste Messung nach dem Sprung,
    beginn = Beginn der Flanke, sprung, Pegel vor und nach."""
    w = fenster
    kand = []
    for i in range(w, len(pegel) - w + 1):
        if np.isnan(pegel[i - w:i + w]).any() or not all(folgt(zeiten[k - 1], zeiten[k], schritt) for k in range(i - w + 1, i + w)):
            continue
        vor, nach = np.median(pegel[i - w:i]), np.median(pegel[i:i + w])
        s = nach - vor
        if abs(s) < schwelle_db:
            continue
        schritte = np.diff(pegel[i - w:i + w]) * np.sign(s)
        if schritte.max() < min_steilheit * abs(s):
            continue
        kand.append({"i": i, "sprung": float(s), "vor": float(vor), "nach": float(nach)})
    out = []                                                      # lokales Maximum je Kante
    for k in kand:
        nachbarn = [x for x in kand if abs(x["i"] - k["i"]) < w and np.sign(x["sprung"]) == np.sign(k["sprung"])]
        if abs(k["sprung"]) >= max(abs(x["sprung"]) for x in nachbarn) and not any(
                o["i"] == k["i"] - 1 and np.sign(o["sprung"]) == np.sign(k["sprung"]) for o in out):
            out.append(k)
    for k in out:
        # Gleich große Mediansprünge gibt es an bis zu fenster Positionen; die Kante liegt beim größten Einzelschritt.
        i, s = k["i"], k["sprung"]
        lo, hi = max(i - w + 1, 1), min(i + w, len(pegel))
        i = k["i"] = lo + int(np.argmax(np.diff(pegel[lo - 1:hi]) * np.sign(s)))
        # Beginn der Flanke (bei mehrstufigem Übergang): erster Wert jenseits 20 % des Sprungs
        j = i - w
        while j < i and (pegel[j] - k["vor"]) * np.sign(s) < 0.2 * abs(s):
            j += 1
        k["beginn"] = j
    return out


# ---------- rank test ----------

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


# ---------- overview of the whole range ----------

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
    zeiten, w = _nach_zeit((sp.zeiten_utc, db_ueber_rural(sp.werte_dbuvm, sp.frequenzen_hz, sp.bin_breite_hz))
                           for sp in teile if sp.frequenzen_hz.size == f.size)
    ab = f >= ab_khz * 1e3
    rf = np.zeros(f.size, bool)
    for a, b in (rundfunk_khz or RUNDFUNK_KHZ):
        rf |= (f >= a * 1e3) & (f <= b * 1e3)
    m = ab & ~rf
    return Uebersicht(f[m], zeiten, w[m], f[ab], w[ab], rf[ab])
