"""Helfer 'bloecke': Bereiche eines Bands, in denen das Rauschen höher liegt als daneben. Zwei Kategorien, je Band geprüft:

BREITBANDIGE_AUSSENDUNG: Blöcke von etwa 8 bis 100 kHz Breite, die für Minuten bis Stunden erscheinen, meist ein Überhorizontradar.
1. Je Messung und Band die glatten Blöcke (tagesauszug.tagesbloecke, beim Einlesen, weil es auch die Bins neben dem Band
   braucht): Sie ragen mindestens min_height_db über den Pegel, den dieselben Frequenzen an diesem Tag üblicherweise haben,
   sind mindestens min_width_khz breit und so gleichmäßig wie Rauschen (max_roughness_db); Funkbetrieb besteht aus vielen
   schmalen Signalen. Erst ab start_khz: Auf 160 und 80 m erfüllen das nur örtliche Störer.
2. Es zählen Folgen von mindestens min_measurements Messungen, dazwischen darf eine fehlen (tagesauszug.aussendungen).
3. Ein Merkmal je Band mit allen Zeitbereichen. Die Quelle ist weit entfernt; die Störbilder führen alle Bänder zusammen und
   ohne Priorität (stoerbilder, Schritt 4). In den Spektren, die die übrigen Helfer bekommen, sind die Blöcke ausgeblendet.

RAUSCHBUCKEL: ein fester Frequenzbereich von 30 bis 250 kHz Breite, in dem der Rauschboden fast immer erhöht ist.
1. Rauschboden in Zellen von 4,9 kHz (tagesauszug.rauschzellen), je Zelle der Median über das ruhigste Drittel der Messungen:
   Schwankendes Rauschen verdeckt einen Buckel sonst. Ruhig heißt: der Median über alle Zellen in und neben dem Band ist klein.
2. Buckel = mindestens hump_db über dem gleitenden Median der 500 kHz darum, hump_min_width_khz bis hump_max_width_khz breit,
   berührt das Band. Schmaler sind einzelne modulierte Linien, breiter ist der Verlauf des Rauschbodens selbst.
3. Je Messung: Pegel im Buckel minus Mittel der Pegel 10 bis 110 kHz beiderseits daneben, gegen den Unterschied, den der Buckel
   mit seiner üblichen Leistung bei diesem Rauschen daneben hätte (beide als gleitender Median über fünf Messungen). Unter
   1 dB ist er im Rauschen verdeckt und nicht zu beurteilen; sonst ist er da, wenn mindestens der halbe Unterschied bleibt.
4. Ein Buckel zählt, wenn er in mindestens hump_min_presence der Messungen da ist, die ihn beurteilen lassen. Sein Zeitbereich
   endet, wo er mindestens eine Stunde fehlt; bis zu zwei Messungen hintereinander dürfen dabei anders aussehen. Verdeckte Zeiten
   bleiben im Zeitbereich, gelten aber als weder aktiv noch ruhig (Merkmal.nicht_erkannt und nicht_ausgewertet).
"""
from __future__ import annotations
import datetime as dt, math
import numpy as np
from scipy.ndimage import median_filter
from .. import merkmale as mm, texte
from ..tagesauszug import BLOECKE
from ..zeitreihen import bandname, folgen, nanmedian, vereinigen, z, zeitbereiche
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {**BLOECKE, "hump_db": 1.5, "hump_min_width_khz": 30.0, "hump_max_width_khz": 250.0, "hump_min_presence": 0.7}

RUHIGSTE = 1 / 3                                   # humps, step 1: share of the measurements
GLATT_ZELLEN, UMFELD_HZ = 5, 500e3                 # step 2: median over neighbouring cells, width of the running median
ABSTAND_HZ, DANEBEN_HZ = 10e3, 100e3               # step 3: gap beside the hump and width of the comparison on each side
MITTEL_MESSUNGEN, SICHTBAR_DB = 5, 1.0             # … running median over the measurements, smallest contrast to judge by
FEHLT_MIN, FEHLT_LUECKE, MINDEST_H = 60, 2, 12     # step 4: shortest absence, other measurements within; fewest hours with data
VERDECKT, FEHLT, DA = -1, 0, 1                     # states of a hump in a measurement


def buckel(f_hz: np.ndarray, pegel: np.ndarray, lo_hz: float, hi_hz: float, p: dict) -> list[tuple[float, float, float]]:
    """Humps of the noise floor that touch the band (step 2): lower and upper edge in Hz, greatest height in dB."""
    zelle = float(f_hz[1] - f_hz[0])
    glatt = median_filter(pegel, GLATT_ZELLEN, mode="nearest")
    ueber = glatt - median_filter(glatt, 2 * round(UMFELD_HZ / zelle / 2) + 1, mode="nearest")
    grenze = np.diff(np.r_[0, (ueber >= p["hump_db"]).astype(int), 0])
    return [(float(f_hz[a] - zelle / 2), float(f_hz[b - 1] + zelle / 2), float(ueber[a:b].max()))
            for a, b in zip(np.flatnonzero(grenze == 1), np.flatnonzero(grenze == -1))
            if p["hump_min_width_khz"] * 1e3 <= (b - a) * zelle <= p["hump_max_width_khz"] * 1e3
            and f_hz[b - 1] > lo_hz and f_hz[a] < hi_hz]


def zustand(f_hz: np.ndarray, zellen: np.ndarray, ruhig: np.ndarray, a_hz: float, b_hz: float) -> np.ndarray:
    """State of the hump between a_hz and b_hz in each measurement (step 3). zellen: cells × measurements; ruhig: the
    measurements that show its usual power."""
    def pegel(lo, hi):
        return np.median(zellen[(f_hz > lo) & (f_hz < hi)], axis=0)

    def gleitend(x):
        rand = np.pad(x, MITTEL_MESSUNGEN // 2, constant_values=np.nan)
        return nanmedian(np.lib.stride_tricks.sliding_window_view(rand, MITTEL_MESSUNGEN), 1)
    innen = pegel(a_hz, b_hz)
    daneben = (pegel(a_hz - ABSTAND_HZ - DANEBEN_HZ, a_hz - ABSTAND_HZ) + pegel(b_hz + ABSTAND_HZ, b_hz + ABSTAND_HZ + DANEBEN_HZ)) / 2
    leistung = max(0.0, float(np.median((10 ** (innen / 10) - 10 ** (daneben / 10))[ruhig])))
    erwartet = gleitend(10 * np.log10(1 + leistung / 10 ** (daneben / 10)))
    return np.where(erwartet < SICHTBAR_DB, VERDECKT, np.where(gleitend(innen - daneben) >= erwartet / 2, DA, FEHLT))


def _zellen(tage: list[dict], band: tuple[int, int]) -> tuple[np.ndarray, list[dt.datetime], np.ndarray]:
    """Cells of one band over all days with the same cells as the first, without masked measurements: centres in Hz, times, levels."""
    teile = [(t["zeiten"], *t["bereiche"][band]) for t in tage if band in t["bereiche"]]
    f = teile[0][1]
    teile = [(zeiten, w) for zeiten, g, w in teile if np.array_equal(g, f)]
    zeiten, w = [t for x, _ in teile for t in x], np.hstack([w for _, w in teile])
    da = np.isfinite(w).all(axis=0)
    return f, [t for t, x in zip(zeiten, da) if x], w[:, da]


def _rauschbuckel(k, band: tuple[int, int], f: np.ndarray, zeiten: list[dt.datetime], w: np.ndarray, p: dict) -> list[mm.Merkmal]:
    schritt, laut = dt.timedelta(minutes=k.raster_min), np.median(w, axis=0)
    ruhig = laut <= np.quantile(laut, RUHIGSTE)
    out = []
    for a, b, hub in buckel(f, np.median(w[:, ruhig], axis=1), *band, p):
        stand = zustand(f, w, ruhig, a, b)
        beurteilt = int((stand != VERDECKT).sum())
        if not beurteilt or (stand == DA).sum() < p["hump_min_presence"] * beurteilt:
            continue
        aus = [(g[0], g[-1]) for g in folgen((t for t, s in zip(zeiten, stand) if s == FEHLT), (FEHLT_LUECKE + 1) * schritt)
               if len(g) * k.raster_min >= FEHLT_MIN]
        spans = zeitbereiche((t for t in k.vorhanden if not any(x <= t <= y for x, y in aus)), schritt)
        verdeckt = zeitbereiche((t for t, s in zip(zeiten, stand) if s == VERDECKT), schritt, 0)
        gesperrt = zeitbereiche((t for t in k.gesperrt if any(x <= t < y for x, y in spans)), schritt, 0)
        kz = {"band": bandname(*band, k.cfg), "hub_db": round(hub, 1), "verdeckt_prozent": round(100 * (1 - beurteilt / len(zeiten)))}
        bereich = {"von_mhz": round(a / 1e6, 3), "bis_mhz": round(b / 1e6, 3)}
        out.append(mm.Merkmal("Rauschbuckel", "info", spans=spans, kategorie="RAUSCHBUCKEL", kennzahlen=kz, **bereich,
                              nicht_ausgewertet=vereinigen(verdeckt + gesperrt), nicht_erkannt=verdeckt,
                              **texte.rauschbuckel({**kz, **bereich})))
    return out


def _aussendung(k, band: tuple[int, int], gruppen: list[list]) -> mm.Merkmal:
    """All emissions in one band as one finding."""
    bloecke, schritt = [b for g in gruppen for b in g], dt.timedelta(minutes=k.raster_min)
    bereiche = [{"von_mhz": round(a / 1e6, 3), "bis_mhz": round(b / 1e6, 3)} for a, b in vereinigen((b.von_hz, b.bis_hz) for b in bloecke)]
    kz = {"band": bandname(*band, k.cfg), "hub_db": round(float(np.median([b.hub_db for b in bloecke])), 1),
          "breite_khz": round(float(np.median([b.bis_hz - b.von_hz for b in bloecke])) / 1e3),
          "anteil_prozent": round(100 * len({b.zeit for b in bloecke}) / max(1, len(k.vorhanden - k.gesperrt)), 1)}
    return mm.Merkmal("Breitbandige Aussendung", "info", spans=[(g[0].zeit, g[-1].zeit + schritt) for g in gruppen],
                      kategorie="BREITBANDIGE_AUSSENDUNG", kennzahlen=kz, bereiche=bereiche, von_mhz=bereiche[0]["von_mhz"],
                      bis_mhz=bereiche[-1]["bis_mhz"], **texte.breitbandige_aussendung([kz]))


@helfer("bloecke", "0.1.0", "Erhöhtes Rauschen in einem Teil eines Bands: breitbandige Aussendungen aus der Ferne, vermutlich "
        "Überhorizontradar, und dauerhafte Rauschbuckel", ("BREITBANDIGE_AUSSENDUNG", "RAUSCHBUCKEL"), STANDARD)
def pruefe(k, p):
    baender = {b: _zellen(k.zellen, b) for b in sorted({b for t in k.zellen for b in t["bereiche"]})}
    baender = {b: x for b, x in baender.items() if x[1]}
    if not baender:
        raise NichtPruefbar("keine Messdaten in den Bändern")
    if not any(lo >= p["start_khz"] * 1e3 for lo, _ in baender):
        k.nicht_geprueft["BREITBANDIGE_AUSSENDUNG"] = f"kein Band ab {z(p['start_khz'] / 1e3)} MHz ausgewertet"
    noetig, meiste = math.ceil(MINDEST_H * 60 / k.raster_min), max(len(zeiten) for _, zeiten, _ in baender.values())
    if meiste < noetig:
        k.nicht_geprueft["RAUSCHBUCKEL"] = zu_wenige("Messungen", meiste, noetig)
    return [_aussendung(k, band, gruppen) for band, gruppen in k.aussendungen.items()] + \
        [f for band, x in baender.items() if len(x[1]) >= noetig for f in _rauschbuckel(k, band, *x, p)]
