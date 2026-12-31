"""Helfer 'raster': Störer oder Signale in einem regelmäßigen Frequenzraster (Kammspektrum) finden.

Viele Störquellen erzeugen Linien im festen Abstand, z. B. alle 20 kHz (Taktfrequenz eines Schaltnetzteils und ihre Oberwellen).
Der Abstand ist vorher nicht bekannt; der Helfer sucht ihn in den Messdaten. Seit 0.9.0 sucht er in Stundenmitteln statt in einzelnen
Messungen: Darin ist das Rauschen so klein, dass ein Verfahren für schmale und breite Linien genügt und mehrere Kämme je Fenster
auffallen, auch schwache mit 2 bis 5 dB. Gesucht wird im ganzen Messbereich, nicht nur in den Amateurfunkbändern; der Helfer liest
dazu die Tagesdateien selbst (parallel je Tag, Parameter workers). Ohne Tagesdateien nimmt er die Spektren des Kontexts.

Suche je Stunde (UTC):
1. Stundenmittel = Median der mindestens vier Messungen; Rauschboden = gleitender Median über floor_khz; e = Pegel − Boden.
2. Bekannte Kanalraster (Frequenzliste, z. B. Mittelwellen-Rundfunk 9 kHz): Spitzen über threshold_db auf ihren Kanälen kommen aus der
   Suche. Sind es mindestens min_teeth Kanäle, ergibt das ein eigenes Merkmal (RUNDFUNK_RASTER).
3. Suchfenster von window_khz Breite, um die halbe Breite versetzt. Jedes sucht Abstände von 1/60 bis 1/10 seiner Breite: In einem viel
   breiteren Fenster zerfällt ein Kamm, dessen Linien in Gruppen liegen, in Scheinabstände (DR4W, 80 m: 19,64 und 20,39 statt 20,0 kHz).
   Das Spektrum des Spektrums e hat bei einem Kamm Spitzen bei allen Vielfachen von 1/Abstand. Der H-Test aus der Pulsarsuche
   (de Jager u. a. 1989) summiert so viele davon, wie sich lohnen: viele bei schmalen, wenige bei breiten Linien. Ab threshold_h ist
   ein Abstand ein Kandidat, der mit dem höchsten Wert zuerst. Bruchteile des wahren Abstands haben kleinere Werte.
4. Über den Kandidaten entscheiden seine Linien: Der dichteste Abschnitt seiner Plätze muss mindestens min_teeth Linien enthalten, die im
   Mittel über ihre Breite min_height_db über dem Boden liegen.
5. Es gilt der kleinste Abstand, bei dem auch die Mehrheit der Plätze dazwischen erhöht ist. Sonst erschiene ein schwacher Kamm oder einer
   mit breiten Linien manchmal mit dem doppelten Abstand. Gefundene Linien sind erklärt und zählen in dieser Stunde nicht mehr mit;
   danach sucht der Helfer weiter, bis kein Kandidat mehr besteht. Über den Rand des Fensters folgt er dem Kamm, bis zwei Plätze
   hintereinander leer sind.
6. Auf 10 Minuten genau wird die Zeit über die Höhe der Linien: Der Kamm ist in den Messungen da, in denen sie mindestens halb so hoch
   sind wie üblich, bis zu eine Stunde über die eigene Stunde hinaus.

Zusammenfassen:
7. Treffer sind ein Kamm, wenn ihr Abstand auf tolerance_spacing oder die Messgenauigkeit (Linienbreite / (Plätze · Abstand)) übereinstimmt
   und die Frequenzbereiche höchstens max_gap_khz auseinanderliegen; weiter entfernte nur bei sehr genauem Abstand. Vielfache gehören
   dazu, wenn ihr Verhältnis sehr genau ganzzahlig ist oder die Mehrheit der Linien auf dem anderen Kamm liegt (verglichen mit der
   nächsten Stunde, denn die Linien eines driftenden Kamms wandern). Ein Kamm braucht min_hours Stunden, sonst gilt er als Zufall.
   Gemeldet wird der Abstand aus den meisten Stunden.
8. Zeitbereiche: Treffer mit höchstens drei Messschritten Abstand. Eigener Funkbetrieb trennt nicht: Läuft der Kamm davor und danach,
   gilt er als durchgehend (Feld nicht_ausgewertet).
9. Pausen: Ob der Störer in einer Lücke aus war oder nur nicht erkannt wurde, zeigt die Höhe seiner bekannten Linien
   (enams.linienhoehe): je Amateurfunkband mit mindestens drei sichtbaren Linien der Median, über drei Messungen geglättet, im Verhältnis
   zum üblichen Wert. In jedem dieser Bänder mindestens die Hälfte: noch da, die Zeitbereiche werden einer (Feld nicht_erkannt; diese
   Zeiten zählen nicht für Dauer, Erhöhung und Störbilder). In mindestens zwei Bändern zugleich weniger, mindestens drei
   Messungen lang: Pause. Dann zählt ein Treffer nur, wenn er in mindestens so vielen Bändern Linien hat, wie fehlen. Sonst stammt er
   von einem anderen Gerät derselben Bauart mit demselben Raster (DR4W, 27.12.2026, 12:50 bis 14:30).
10. Relevanz (wenn bands_khz konfiguriert ist): Amateurfunkbänder, in denen der Kamm in mindestens min_hours Stunden und
   reference_min_fraction seiner Stunden eine Linie hat (Kennzahl baender: Stunden je Band). Ohne ein solches Band: Schweregrad
   info, relevant = False, kein Störbild.
11. Drift: Die Linien werden von Stunde zu Stunde verfolgt; alle Oberwellen eines Takts wandern um denselben Anteil. Das ist viel genauer
   als der Abstand einer Stunde. Ein Quarz wandert höchstens um 0,04 %. Ab drift_min_percent steht die Drift im Text, mit Bezug zur
   Außentemperatur (Wetterdaten), wenn die Rangkorrelation mindestens temperature_min_correlation beträgt und mit den Temperaturen
   aller anderen Tage kleiner ist: Einen Tagesgang hat vieles.
12. Linien und Lage: linien_mhz sind die beobachteten Linien in den Amateurfunkbändern, für die Diagramme. Die Bezugslinie ist die Linie
   in der Mitte aller Linien, aus f = f_ref + n·d an sie angepasst; mit ihr lässt sich ein Kamm wiedererkennen. Ein driftender Kamm
   hat keine feste Lage, seine Linien stehen je Tag in je_tag (Stunde mit den meisten Linien). je_tag enthält für jeden Kamm
   Stunden, Abstand und Höhe je Tag. Bekannte Quellen (raster.sources) sind Kämme mit fester Lage, z. B. 100-Mbit-Ethernet; passt der
   Anteil min_share der Linien und ist das kein Zufall (max_chance_probability), nennt der Text die Quelle.

Kontrolle: Auf einer verbogenen Frequenzachse kann es keinen Kamm geben. Dort findet dieselbe Suche 3 bis 4 statt rund 310 Treffer je
Tag (55 Tage, zwei Stationen); in den Amateurfunkbändern bleiben höchstens drei Kämme je Woche, fast alle davon verbogene echte.
Grenzen: Kürzer als etwa 40 Minuten findet er keinen Kamm. Ein engerer als min_khz (8 kHz) erscheint als mehrere mit Vielfachen seines Abstands.

Zwischenspeicher: Die Treffer je Tagesdatei (Schritte 1 bis 6) landen in daten/cache/raster (enams.zwischenspeicher, Konfiguration cache).
Schlüssel: Inhalt der Tagesdatei und ihrer Ergänzung, Quelltext dieses Helfers und der Einleseroutine, Parameter und bekannte Raster.
"""
from __future__ import annotations
from bisect import bisect_left, bisect_right
import datetime as dt
from collections import Counter
import numpy as np
from scipy import fft
from scipy.ndimage import maximum_filter1d, median_filter, uniform_filter1d
from scipy.stats import binom, spearmanr
from .. import frequenzliste as fl, merkmale as mm, texte
from ..linienhoehe import SICHTBAR_DB, linienhoehen
from ..zeitreihen import bereiche_zusammenfuehren, folgen, laeufe, nanmedian, zeitbereiche
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"min_khz": 8.0,                     # kleinster gesuchter Abstand
            "window_khz": [500.0, 2000.0, 8000.0],   # Breite der Suchfenster; jedes sucht Abstände von 1/60 bis 1/10 seiner Breite
            "floor_khz": 120.0,                 # Rauschboden: gleitender Median über diese Breite
            "threshold_h": 100.0,               # H-Test: ab diesem Wert wird ein Abstand geprüft
            "min_height_db": 2.0,               # so hoch ragt eine Linie im Stundenmittel mindestens über den Rauschboden
            "min_teeth": 8,                     # so viele Linien braucht ein Kamm mindestens
            "min_hours": 2,                     # in so vielen Stunden gefunden, sonst gilt er als Zufall
            "threshold_db": 6.0,                # bekannte Kanalraster: Höhe eines Trägers
            "tolerance_spacing": 0.005,         # gleicher Abstand bis zu dieser relativen Abweichung …
            "max_gap_khz": 1500.0,              # … wenn die Frequenzbereiche höchstens so weit auseinanderliegen
            "max_chance_probability": 1e-4,     # Bezugslinie und Quelle: höchstens so wahrscheinlich als Zufall
            "reference_min_fraction": 0.05,     # Linien dafür und betroffene Bänder: in diesem Anteil der Stunden beobachtet
            "drift_min_percent": 0.2,           # Abstand wandert mindestens so weit: kein Quarztakt (Kämme mit Quarz höchstens 0,04 %)
            "temperature_min_correlation": 0.8, # Rangkorrelation der Drift mit der Außentemperatur, ab der sie im Text steht
            "comb_tolerance_khz": 0.7,          # Abstand einer Linie zu einer beobachteten Kammlinie, bis zu dem sie dazugehört …
            "comb_tolerance_ppm": 40.0,         # … plus dieser Anteil der Frequenz (deckt Doppellinien zweier Takte mit bis zu 62 ppm) …
            "comb_tolerance_fraction": 0.05,    # … höchstens dieser Anteil des Rasterabstands (enge Kämme träfen sonst zufällig)
            "workers": 0}                       # Prozesse für die Tagesdateien (0 = Anzahl Prozessorkerne)

# ---------- comb search in one hourly spectrum (steps 1 to 5) ----------

GRENZEN_DB = -4.0, 6.0                  # heights are limited to this range, so that no strong transmitter decides alone
KAPPE = 60.0                            # nor a single harmonic of the comb (multiple of the noise in the spectrum of the spectrum)
OBERWELLEN = 16, 48                     # harmonics in the first and second pass of the H-test; the third takes all of them
KANDIDATEN, VIELFACHE = 10, 8           # best spacings of the first pass, and their multiples that are tried as well
FENSTER_BINS = 6600                     # wider windows are searched at a lower resolution
ABSTAENDE = 60, 10                      # a window is 10 to 60 times as wide as the spacings searched in it
KAEMME_MAX = 4                          # combs per window
STUNDE_MIN = 4                          # measurements an hour needs

Treffer = tuple[str, list[dt.datetime], dict]           # key, measurements with the comb, comb (kammsuche) of one hour and window


def _leistung(e: np.ndarray) -> tuple[np.ndarray, int]:
    """Power spectrum of a frequency spectrum in multiples of its noise, and the length of the transform. A comb with spacing d has
    peaks at the multiples of 1/d."""
    n = fft.next_fast_len(20 * e.size, real=True)
    x = np.clip(e, *GRENZEN_DB).astype(np.float32)
    P = np.abs(fft.rfft((x - x.mean()) * np.hanning(x.size).astype(np.float32), n)) ** 2
    stuecke = P[:P.size // 64 * 64].reshape(-1, 64).mean(axis=1)
    rauschen = np.interp(np.arange(P.size), np.arange(stuecke.size) * 64 + 32, median_filter(stuecke, 41, mode="nearest"))
    return np.minimum(P / (rauschen + 1e-9), KAPPE).astype(np.float32), n


def _h_test(P: np.ndarray, q: np.ndarray, oberwellen: int) -> np.ndarray:
    """H-test of pulsar astronomy (de Jager et al. 1989) for the basic positions q in P: largest sum over the first m harmonics
    minus 4 per harmonic. So the test picks the number of harmonics itself: many for narrow lines, few for wide ones."""
    i = np.rint(np.multiply.outer(q, np.arange(1, oberwellen + 1)))
    zu_hoch = i >= P.size
    i[zu_hoch] = 0
    summe = np.cumsum(2 * P[i.astype(np.int32)] - 4, axis=-1)
    summe[zu_hoch] = -np.inf
    return summe.max(axis=-1) + 4


def _kandidaten(e: np.ndarray, bw: float, d_min: float, d_max: float, p: dict) -> list[tuple[float, float]]:
    """Spacings (H value, Hz) that reach the threshold of the H-test, best first."""
    stufe = max(1, round(e.size / FENSTER_BINS))
    if stufe > 1:
        e, bw = e[:e.size // stufe * stufe].reshape(-1, stufe).max(axis=1), bw * stufe
    P, n = _leistung(e)
    unten, oben = n * bw / d_max, n * bw / d_min
    q = np.arange(unten, oben, 0.5)
    H = _h_test(P, q, OBERWELLEN[0])
    i = np.flatnonzero((H[1:-1] >= H[:-2]) & (H[1:-1] > H[2:])) + 1
    i = i[np.argsort(-H[i], kind="stable")[:KANDIDATEN]]
    if not i.size:
        return []
    # With narrow lines a fraction d/k of the spacing scores as high as d in the first pass, so the multiples compete as well
    q = np.multiply.outer(q[i], 1 / np.arange(1, VIELFACHE + 1)).ravel()
    q = np.unique(np.round(q[q >= unten], 1))
    for oberwellen, breite in ((OBERWELLEN[1], 0.25), (P.size, 0.06)):
        raster = np.add.outer(q, np.linspace(-breite, breite, 9))
        H = _h_test(P, raster.ravel(), min(oberwellen, int(P.size / unten))).reshape(raster.shape)
        j = np.argsort(-H.max(axis=1), kind="stable")[:2 * VIELFACHE]
        q, H = raster[j, H[j].argmax(axis=1)], H[j].max(axis=1)
    out: list[tuple[float, float]] = []
    for h, d in zip(H, n * bw / q):
        if h >= p["threshold_h"] and all(abs(d / x - 1) > 0.002 for _, x in out):
            out.append((float(h), float(d)))
    return out


def _linienplaetze(e: np.ndarray, abstand: float, bw: float) -> tuple[np.ndarray, int]:
    """Places of the lines (bins, not rounded) for a spacing, and the width of the lines in bins: from the mean over all places."""
    n, schritt = max(8, round(abstand / bw)), abstand / bw
    phase = (np.arange(e.size) / schritt % 1 * n).astype(int) % n
    form = np.bincount(phase, np.clip(e, *GRENZEN_DB), n) / np.maximum(np.bincount(phase, minlength=n), 1)
    form -= np.median(form)
    i = int(form.argmax())
    hoch, links, rechts = form >= form[i] / 2, 0, 0
    while links < n // 4 and hoch[(i - links - 1) % n]:
        links += 1
    while rechts < n // 4 and hoch[(i + rechts + 1) % n]:
        rechts += 1
    return np.arange(((i + (rechts - links) / 2 + 0.5) / n % 1) * schritt - 0.5, e.size - 0.5, schritt), links + rechts + 1


def _hoehen(e: np.ndarray, plaetze: np.ndarray, breite: int) -> np.ndarray:
    """Height at each place, one bin beside it is enough: mean over the width of a line, so that a single noisy bin counts less."""
    return maximum_filter1d(uniform_filter1d(np.minimum(e, 30.0), breite, mode="nearest"), 3)[np.clip(np.rint(plaetze).astype(int), 0, e.size - 1)]


def _dichtester_abschnitt(belegt: np.ndarray) -> tuple[int, int]:
    """Section [a, b) of the places in which most of them are raised: largest sum of +1 per raised and -1 per empty place."""
    beste, summe, a, out = 0, 0, 0, (0, 0)
    for i, x in enumerate(belegt):
        if summe <= 0:
            summe, a = 0, i
        summe += 1 if x else -1
        if summe > beste:
            beste, out = summe, (a, i + 1)
    return out


def _liniendaten(e: np.ndarray, plaetze: np.ndarray, breite: int) -> tuple[np.ndarray, np.ndarray]:
    """Where each line really is and its peak height: centre of the bins around the highest one near its place that reach half its height.
    Only as far as they are connected, or the place of a double line (two clocks) would be in the middle, where there is none."""
    lage, hoehe = [], []
    for x in np.rint(plaetze).astype(int):
        von = max(0, x - breite)
        w = e[von:x + breite + 1]
        a = b = int(w.argmax())
        hoch = float(w[a])
        while a > 0 and w[a - 1] >= hoch / 2:
            a -= 1
        while b < w.size - 1 and w[b + 1] >= hoch / 2:
            b += 1
        lage.append(von + float(np.average(np.arange(a, b + 1), weights=w[a:b + 1])))
        hoehe.append(hoch)
    return np.array(lage), np.array(hoehe)


def _jenseits(e: np.ndarray, rand: float, schritt: float, breite: int, p: dict) -> np.ndarray:
    """Places of the lines beyond the last one found (rand, in the direction of schritt), until two places in a row are empty."""
    x = np.arange(rand + schritt, e.size - 0.5 if schritt > 0 else -0.5, schritt)
    hoch = np.append(_hoehen(e, x, breite) >= p["min_height_db"], [False, False])
    x = x[:np.flatnonzero(~hoch[:-1] & ~hoch[1:])[0]]
    return x[hoch[:x.size]]


def kammsuche(f: np.ndarray, e: np.ndarray, bins: slice, d_min: float, d_max: float, p: dict) -> list[dict]:
    """Combs in one window. f: frequencies, e: height over the noise floor in dB, bins: the window, d_min and d_max: spacings in Hz. The
    lines found are removed from e: they are explained, the next comb has to stand on its own, here and in the following windows."""
    bw, out, im_fenster = float(np.median(np.diff(f))), [], e[bins]
    while len(out) < KAEMME_MAX:
        for h, d in _kandidaten(im_fenster, bw, d_min, d_max, p):
            plaetze, breite = _linienplaetze(im_fenster, d, bw)
            belegt = _hoehen(im_fenster, plaetze, breite) >= p["min_height_db"]
            a, b = _dichtester_abschnitt(belegt)
            if belegt[a:b].sum() >= p["min_teeth"]:
                break
        else:
            return out
        plaetze, belegt = plaetze[a:b], belegt[a:b]
        # The smallest spacing counts for which most of the places in between are raised as well: with weak or wide lines, twice the
        # spacing can have the higher H value
        feiner = d, plaetze, belegt
        for m in range(2, int(d / (p["min_khz"] * 1e3)) + 1):
            alle = plaetze[0] + np.arange((plaetze.size - 1) * m + 1) * d / m / bw
            hoch = _hoehen(im_fenster, alle, breite) >= p["min_height_db"]
            if hoch[np.arange(alle.size) % m > 0].mean() > 0.5:
                feiner = d / m, alle, hoch
        d, plaetze, belegt = feiner
        plaetze, n = plaetze + bins.start, np.flatnonzero(belegt)
        lage, hoehe = _liniendaten(e, plaetze[belegt], breite)
        nah = np.abs((r := lage - plaetze[belegt]) - np.median(r)) <= max(1.0, breite / 2)            # not beside a neighbouring signal
        if np.unique(n[nah]).size >= 3:
            schritt, erste = np.polyfit(n[nah], lage[nah], 1)
            d, plaetze = float(schritt) * bw, erste + schritt * np.arange(plaetze.size)
        weitere = [_jenseits(e, plaetze[i], r * d / bw, breite, p) for i, r in ((0, -1), (-1, 1))]
        lage, hoehe = (np.concatenate(x) for x in zip((lage, hoehe), *(_liniendaten(e, x, breite) for x in weitere)))
        out.append({"abstand_khz": round(d / 1e3, 4), "breite_khz": round(breite * bw / 1e3, 1), "h": round(h),
                    "unsicherheit": float(f"{breite * bw / (plaetze.size * d):.2g}"), "besetzung": round(float(belegt.mean()), 2),
                    "anhebung_db": round(float(np.median(hoehe)), 1),
                    "linien_hz": sorted(round(float(x)) for x in np.interp(lage, np.arange(f.size), f))})
        for x in np.rint(np.concatenate([plaetze, *weitere])).astype(int):
            s = slice(max(0, x - breite), x + breite + 1)
            e[s] = np.minimum(e[s], 0)
    return out


# ---------- hourly spectra of a day (steps 1, 2 and 6) ----------

def fenster(f: np.ndarray, p: dict) -> list[tuple[slice, float, float]]:
    """Search windows over the frequencies f: (bins, smallest and largest spacing in Hz), each half a width further. The range of a
    single amateur band is narrower than the smallest window and then a window of its own. None over a gap in the frequencies."""
    out, spanne, bw = [], float(f[-1] - f[0]), float(np.median(np.diff(f)))
    for breite in sorted(x * 1e3 for x in p["window_khz"]):
        b = min(breite, spanne)
        grenzen = max(p["min_khz"] * 1e3, b / ABSTAENDE[0]), b / ABSTAENDE[1]
        if grenzen[0] < grenzen[1]:
            for lo in f[0] + np.arange(0, max(spanne - b, 0) + b / 2, b / 2)[:None if b < spanne else 1]:
                a, z = np.searchsorted(f, [min(lo, f[-1] - b), min(lo, f[-1] - b) + b])
                if (z - a) * bw > 0.99 * b:
                    out.append((slice(a, z), *grenzen))
        if b == spanne:
            break
    return out


def kanalraster(f: np.ndarray, e: np.ndarray, bekannte: list[dict], p: dict) -> list[tuple[dict, dict]]:
    """Known channel rasters (e.g. broadcasting, 9 kHz) with enough carriers on their channels. All carriers on such channels, also a
    few of them, are removed from e with their modulation: transmitters are no comb."""
    i = np.flatnonzero((e[1:-1] >= e[:-2]) & (e[1:-1] >= e[2:]) & (e[1:-1] > p["threshold_db"])) + 1
    bw, traeger, out = float(np.median(np.diff(f))), [], []
    for b in bekannte:
        d, f0 = b["spacing_khz"] * 1e3, b.get("offset_khz", 0.0) * 1e3
        im = i[(f[i] >= b["from_khz"] * 1e3) & (f[i] <= b["to_khz"] * 1e3)]
        n, auf = _plaetze(f[im], d, f0, max(1.5 * bw, 0.05 * d))
        traeger += [(x, int(d / bw)) for x in im[auf]]
        if np.unique(n[auf]).size >= p["min_teeth"]:
            out.append((b, {"abstand_khz": b["spacing_khz"], "anhebung_db": round(float(np.median(e[im[auf]])), 1),
                            "linien_hz": [round(float(x)) for x in f[im[auf]]]}))
    for x, breite in traeger:
        s = slice(max(0, x - breite), x + breite + 1)
        e[s] = np.minimum(e[s], 0)
    return out


def _zeiten(w: np.ndarray, zeiten: list, stunde: list[int], kamm: dict, f: np.ndarray) -> list[dt.datetime]:
    """Measurements in which the comb of an hour is there: its lines reach half their usual height of this hour. Before and after the
    hour as long as that holds, at most one hour. w: bins x measurements, stunde: the measurements of the hour."""
    bw = float(np.median(np.diff(f)))
    mitte, halb = np.rint(np.interp(kamm["linien_hz"], f, np.arange(f.size))).astype(int), int(kamm["breite_khz"] * 1e3 / bw) // 2
    weit = max(halb + 2, int(min(kamm["abstand_khz"], 120.0) * 500 / bw))
    a, b = dt.timedelta(hours=1), zeiten[stunde[0]].replace(minute=0, second=0, microsecond=0)
    nah = [j for j, t in enumerate(zeiten) if b - a <= t < b + 2 * a]
    def pegel(versatz):
        return w[np.clip(np.add.outer(mitte, versatz), 0, f.size - 1)][:, :, nah]
    hoehe = nanmedian(pegel(np.arange(-halb, halb + 1)).mean(axis=1) - np.median(pegel(np.arange(-weit, weit + 1, max(1, weit // 30))), axis=1), 0)
    da = dict(zip(nah, hoehe >= PAUSE_HOEHE * np.nanmedian(hoehe[[nah.index(j) for j in stunde]])))
    out = [j for j in stunde if da[j]]
    for rand, schritt in ((stunde[0], -1), (stunde[-1], 1)):
        j = rand + schritt
        while da.get(rand) and da.get(j):
            out.append(j)
            j += schritt
    return [zeiten[j] for j in sorted(out)]


def tagestreffer(sp, p: dict, bekannte: list[dict]) -> list[Treffer]:
    """All hits of a set of spectra (e.g. of a day over the whole measuring range), per hour and search window: (key, measurements,
    comb) with the key "bekannt:<name>" or "unbekannt"."""
    f, w, treffer = sp.frequenzen_hz, np.asarray(sp.werte_dbuvm, float), []
    if f.size < 3:
        return treffer
    stunden: dict[dt.datetime, list[int]] = {}
    for j, t in enumerate(sp.zeiten_utc):
        if np.isfinite(w[:, j]).any():
            stunden.setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(j)
    boden_bins, suchfenster = min(int(round(p["floor_khz"] * 1e3 / float(np.median(np.diff(f))))), f.size) | 1, fenster(f, p)
    for stunde, spalten in sorted(stunden.items()):
        if len(spalten) < STUNDE_MIN:
            continue
        v = nanmedian(w[:, spalten], 1)
        fehlt = np.isnan(v)
        if fehlt.any():
            v[fehlt] = np.interp(f[fehlt], f[~fehlt], v[~fehlt])                    # hidden by a distant emission
        e = v - median_filter(v, boden_bins, mode="nearest")
        for b, x in kanalraster(f, e, bekannte, p):
            treffer.append(("bekannt:" + b["name"], [sp.zeiten_utc[j] for j in spalten], {**x, "stunde": stunde.isoformat()}))
        for bins, d_min, d_max in suchfenster:
            for x in kammsuche(f, e, bins, d_min, d_max, p):
                treffer.append(("unbekannt", _zeiten(w, sp.zeiten_utc, spalten, x, f), {**x, "stunde": stunde.isoformat()}))
    return treffer


# ---------- day files and cache ----------

def treffer_aus_tageszip(pfad: str, p: dict, bekannte: list[dict]) -> list[Treffer]:
    """Tagesdatei über den ganzen Messbereich lesen und untersuchen (läuft in einem eigenen Prozess)."""
    from ..quellen.csv_dateien import lese_tageszip
    return tagestreffer(lese_tageszip(pfad, "RMS"), p, bekannte)


def _speicher_inhalt(treffer: list[Treffer]) -> list:
    return [[s, [t.isoformat() for t in zeiten], e] for s, zeiten, e in treffer]


def _aus_speicher(inhalt: list) -> list[Treffer]:
    return [(s, [dt.datetime.fromisoformat(t) for t in zeiten], e) for s, zeiten, e in inhalt]


def _treffer_je_zip(zips: list[str], p: dict, bekannte: list[dict]) -> list[list[Treffer]]:
    """Treffer je Tagesdatei, parallel je Tag (ein Prozess je Tagesdatei, höchstens workers bzw. Prozessorkerne)."""
    import os
    from concurrent.futures import ProcessPoolExecutor
    n = min(len(zips), int(p.get("workers") or 0) or os.cpu_count() or 1)
    if n <= 1:
        return [treffer_aus_tageszip(z, p, bekannte) for z in zips]
    # je Prozess ein BLAS-Thread (polyfit): sonst startet jeder Prozess so viele Threads wie Kerne
    threads = {x: "1" for x in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")}
    vorher = {x: os.environ.get(x) for x in threads}
    os.environ.update(threads)
    try:
        with ProcessPoolExecutor(max_workers=n) as pool:
            return list(pool.map(treffer_aus_tageszip, zips, [p] * len(zips), [bekannte] * len(zips)))
    finally:
        for x, wert in vorher.items():
            if wert is None:
                os.environ.pop(x, None)
            else:
                os.environ[x] = wert


def _alle_treffer(k, p: dict, bekannte: list[dict]) -> list[Treffer]:
    """Treffer aus den Tagesdateien des Kontexts (ganzer Messbereich, parallel je Tag, mit Zwischenspeicher je
    Tagesdatei) oder, ohne Tagesdateien, aus seinen Spektren."""
    zips = [str(z) for _, z in sorted((getattr(k, "tageszips", None) or {}).items())]
    if zips:
        from pathlib import Path
        from .. import zwischenspeicher as zs
        from ..quellen import csv_dateien
        ort = zs.ordner(getattr(k, "cfg", None), "raster")
        teile: dict[str, list] = {}
        dateien: dict[str, Path] = {}
        if ort is not None:
            code = zs.quelltext_hash(__file__, csv_dateien.__file__)
            parameter = {"p": {x: y for x, y in p.items() if x != "workers"}, "bekannte": bekannte}
            for z in zips:
                dateien[z] = zs.pfad(ort, z, zs.schluessel(csv_dateien.eingabedateien(z), code, parameter))
                inhalt = zs.lade(dateien[z])
                if inhalt is not None:
                    teile[z] = _aus_speicher(inhalt)
        fehlend = [z for z in zips if z not in teile]
        for z, neu in zip(fehlend, _treffer_je_zip(fehlend, p, bekannte) if fehlend else []):
            teile[z] = neu
            if z in dateien:
                zs.speichere(dateien[z], _speicher_inhalt(neu))
        gesperrt = getattr(k, "gesperrt", None) or set()            # eigener Funkbetrieb: Tagesdateien sind nicht maskiert
        return [(s, frei, e) for z in zips for s, zeiten, e in teile[z] if (frei := [t for t in zeiten if t not in gesperrt])]
    return [x for sp in k.spektren for x in tagestreffer(sp, p, bekannte)]


# ---------- grouping (step 7) ----------

GENAU = 5e-4                            # combs further apart in frequency are one if their spacings agree that closely


def _plaetze(f: np.ndarray, d: float | np.ndarray, f0: float | np.ndarray, tol) -> tuple[np.ndarray, np.ndarray]:
    """Rasterplatz n je Linie (f ≈ f0 + n·d) und ob sie innerhalb tol auf ihm liegt."""
    n = np.round((f - f0) / d)
    return n, np.abs(f - f0 - n * d) <= tol


def _toleranz(f: np.ndarray, abstand_khz: float | np.ndarray, p: dict) -> np.ndarray:
    """How far a line may be beside a comb line. Covers double lines of two clocks, whose distance grows with the frequency; for narrow
    combs it shrinks with the spacing to keep chance hits rare."""
    return np.minimum(p["comb_tolerance_khz"] * 1e3 + p["comb_tolerance_ppm"] * 1e-6 * f, p["comb_tolerance_fraction"] * abstand_khz * 1e3)


def _dieselben_linien(a: dict, b: dict, p: dict) -> bool:
    """Do most lines of group b lie on the comb of group a, where both are seen? Then b is a multiple of a. Compared with the nearest
    hour of a, because the lines of a drifting comb move over all frequencies."""
    auf, stunden = [], np.array([dt.datetime.fromisoformat(x).timestamp() for x in a["stunden"]])
    for stunde in sorted(b["stunden"])[:24]:
        nah = list(a["stunden"].values())[int(np.abs(stunden - dt.datetime.fromisoformat(stunde).timestamp()).argmin())]
        # The median of the group is more accurate than the spacing of one hit, but it does not follow a drift
        linien, abstand = np.array([(f, a["abstand"] if abs(x["abstand_khz"] / a["abstand"] - 1) <= x["unsicherheit"] else x["abstand_khz"])
                                    for x in nah for f in x["linien_hz"]], float).T
        f, breite = np.array([(f, y["breite_khz"]) for y in b["stunden"][stunde] for f in y["linien_hz"]], float).T
        i = np.abs(np.subtract.outer(f, linien)).argmin(axis=1)
        nahe = np.abs(f - linien[i]) <= p["max_gap_khz"] * 1e3
        tol = np.maximum(_toleranz(f, abstand[i], p), np.minimum(breite * 500, abstand[i] * 100))          # half a line, a tenth of the spacing
        auf += _plaetze(f, abstand[i] * 1e3, linien[i], tol)[1][nahe].tolist()
    return len(auf) >= p["min_teeth"] and sum(auf) > len(auf) / 2


def _abweichung(a: dict, b: dict, p: dict) -> float | None:
    """Relative difference of two spacings, None if they belong to different combs. Neighbouring frequency ranges: within the tolerance or
    the accuracy of the measurement; ranges further apart: only if both are accurate and agree closely."""
    abweichung, unsicher = abs(a["abstand"] / b["abstand"] - 1), max(a["unsicherheit"], b["unsicherheit"])
    nah = max(a["von"] - b["bis"], b["von"] - a["bis"]) <= p["max_gap_khz"] * 1e3
    grenze = max(p["tolerance_spacing"], unsicher) if nah else GENAU if unsicher <= 4 * GENAU else 0
    return abweichung if abweichung <= grenze else None


def _vielfaches(a: dict, b: dict) -> bool:
    """Is one of two accurately measured spacings a small multiple of the other? Then both have the same clock."""
    v = max(a["abstand"], b["abstand"]) / min(a["abstand"], b["abstand"])
    return max(a["unsicherheit"], b["unsicherheit"]) <= 4 * GENAU and round(v) <= VIELFACHE and abs(v / round(v) - 1) <= GENAU / 2


def gruppiere(treffer: list[Treffer], p: dict) -> list[tuple[str, list[Treffer]]]:
    """Hits of the same comb: same key, and the same spacing or the same lines."""
    gruppen: list[dict] = []
    for x in sorted(treffer, key=lambda x: x[2]["stunde"]):
        schluessel, _, e = x
        neu = {"schluessel": schluessel, "abstand": e["abstand_khz"], "unsicherheit": e.get("unsicherheit", 0.0),
               "von": e["linien_hz"][0], "bis": e["linien_hz"][-1], "treffer": [], "stunden": {}}
        passend = [(r, i) for i, g in enumerate(gruppen) if g["schluessel"] == schluessel and (r := _abweichung(neu, g, p)) is not None]
        g = gruppen[min(passend)[1]] if passend else neu
        if g is neu:
            gruppen.append(neu)
        g["treffer"].append(x)
        g["stunden"].setdefault(e["stunde"], []).append(e)
        g["von"], g["bis"] = min(g["von"], neu["von"]), max(g["bis"], neu["bis"])
        g["abstand"], g["unsicherheit"] = (float(np.median([y.get(n, 0.0) for _, _, y in g["treffer"]])) for n in ("abstand_khz", "unsicherheit"))
    out: list[list[dict]] = []                                       # ranges may have grown together, multiples of a comb are no comb
    for g in sorted(gruppen, key=lambda g: -len(g["stunden"])):
        ziel = next((teile for teile in out if any(a["schluessel"] == g["schluessel"] and (_abweichung(a, g, p) is not None
                     or _vielfaches(a, g) or _dieselben_linien(a, g, p) or _dieselben_linien(g, a, p)) for a in teile)), None)
        if ziel is None:
            out.append([g])
        else:
            ziel.append(g)
    return [(teile[0]["schluessel"], [x for g in teile for x in g["treffer"]]) for teile in out]


def _hauptabstand(g: list[Treffer], p: dict) -> dict[str, float]:
    """Spacing per hour (kHz) without the hits that show a multiple of it: the spacing found in most hours, with equal numbers the largest."""
    haufen: list[list[dict]] = []
    for e in sorted((e for _, _, e in g), key=lambda e: e["abstand_khz"]):
        if haufen and e["abstand_khz"] / haufen[-1][-1]["abstand_khz"] - 1 <= max(p["tolerance_spacing"], e.get("unsicherheit", 0.0)):
            haufen[-1].append(e)
        else:
            haufen.append([e])
    haupt = max(reversed(haufen), key=lambda h: len({e["stunde"] for e in h}))
    stunden: dict[str, list[float]] = {}
    for e in haupt:
        stunden.setdefault(e["stunde"], []).append(e["abstand_khz"])
    return {s: float(np.median(x)) for s, x in sorted(stunden.items())}


# ---------- time ranges and pauses (steps 8 and 9) ----------

def _ueber_luecken(bereiche: list[list[dt.datetime]], frei: set[dt.datetime], schritt: dt.timedelta) -> list[tuple[dt.datetime, dt.datetime]]:
    """Time ranges of the hits, joined where all but at most two measurements between them are in frei."""
    out, frei = [], sorted(frei)
    for treffer in bereiche:
        a, b = treffer[0], treffer[-1]
        if out:
            davor = out[-1][1]
            dazwischen = bisect_left(frei, a) - bisect_right(frei, davor)
            if a - davor <= (3 + dazwischen) * schritt:
                out[-1] = out[-1][0], b
                continue
        out.append((a, b))
    return [(a, b + schritt) for a, b in out]


# Step 9: share of the usual height, visible lines per band, bands at once, measurements in a row
PAUSE_HOEHE, PAUSE_LINIEN, PAUSE_BAENDER, PAUSE_MESSUNGEN = 0.5, 3, 2, 3


def _linienhoehen(g: list[Treffer], k, p: dict) -> list[dict[dt.datetime, float]]:
    """How high the known lines of the comb stand, relative to their usual height: for each amateur band with at least PAUSE_LINIEN
    visible lines the median over them per measurement, smoothed over three measurements."""
    baender = k.cfg.get("bands_khz") or {}
    grenzen = [(baender[b][0] * 1e3, baender[b][1] * 1e3) for b in _amateurfunk(g, baender, p)]
    treffer, alle = {t for _, zeiten, _ in g for t in zeiten}, np.array(beobachtete_linien(g, p["min_hours"], grenzen)) * 1e6
    out = []
    for b in bereiche_zusammenfuehren(k.spektren) if alle.size >= PAUSE_LINIEN else []:
        linien = alle[(alle >= b["f"][0]) & (alle <= b["f"][-1])]
        if linien.size < PAUSE_LINIEN:
            continue
        h = linienhoehen(b["f"], b["werte"], linien)
        h = h[nanmedian(h[:, np.array([t in treffer for t in b["zeiten"]], bool)], 1) >= SICHTBAR_DB]
        da = np.isfinite(h).sum(axis=0) >= PAUSE_LINIEN         # own radio operation and distant emissions are masked
        zeiten = [t for t, x in zip(b["zeiten"], da) if x]
        mit = np.array([t in treffer for t in zeiten], bool)
        if mit.any():
            hoehe = median_filter(nanmedian(h[:, da], 0), 3, mode="nearest")
            out.append(dict(zip(zeiten, hoehe / np.median(hoehe[mit]))))
    return out


def _pausentreffer(g: list[Treffer], hoehen: list[dict[dt.datetime, float]], k, gemessen: set[dt.datetime], p: dict) -> set[dt.datetime]:
    """Times of the hits that do not count because the comb pauses: its lines are missing in more amateur bands than the hits have
    lines in, so these come from another device."""
    if len(hoehen) < PAUSE_BAENDER:
        return set()
    zeiten = sorted(gemessen)
    fehlt = {t: sum(h.get(t, 1) < PAUSE_HOEHE for h in hoehen) for t in zeiten}
    pausen = laeufe(np.array([fehlt[t] >= PAUSE_BAENDER for t in zeiten], bool), zeiten, dt.timedelta(minutes=k.raster_min), PAUSE_MESSUNGEN)
    mit_linie: dict[dt.datetime, set[str]] = {}
    for b in _amateurfunk(g, k.cfg["bands_khz"], p):
        lo, hi = (x * 1e3 for x in k.cfg["bands_khz"][b])
        for _, treffer, e in g:
            if any(lo <= f <= hi for f in e["linien_hz"]):
                for t in treffer:
                    mit_linie.setdefault(t, set()).add(b)
    return {t for a, b in pausen for t in zeiten[a:b + 1] if len(mit_linie.get(t, ())) < fehlt[t]}


# ---------- lines, drift, reference line and source (steps 10 to 12) ----------

LINIEN_HAEUFUNG_HZ = 1000.0             # Linien verschiedener Stunden gehören zusammen, solange die Lücke kleiner ist


def beobachtete_linien(g: list[Treffer], min_stunden: int, bereiche_hz: list[tuple[float, float]] | None = None) -> list[float]:
    """Linien des Kamms in MHz, die in mindestens min_stunden Stunden beobachtet wurden (Median je Häufung);
    bereiche_hz: nur Linien in diesen Bereichen (z. B. den betroffenen Amateurfunkbändern)."""
    werte = sorted((f, e["stunde"]) for _, _, e in g for f in e["linien_hz"]
                   if bereiche_hz is None or any(a <= f <= b for a, b in bereiche_hz))
    out, haufen = [], []
    for f, s in werte + [(np.inf, "")]:
        if haufen and f - haufen[-1][0] > LINIEN_HAEUFUNG_HZ:
            if len({x for _, x in haufen}) >= min_stunden:
                out.append(round(float(np.median([x for x, _ in haufen])) / 1e6, 5))
            haufen = []
        haufen.append((f, s))
    return out


def _je_tag(g: list[Treffer], abstaende: dict[str, float], bereiche_hz: list[tuple[float, float]] | None) -> dict[str, dict]:
    """The comb day by day: hours, spacing and height; with bereiche_hz also its lines there in the hour with most of them (for a
    drifting comb, which has no fixed lines)."""
    tage: dict[str, dict[str, list[dict]]] = {}
    for _, _, e in g:
        tage.setdefault(e["stunde"][:10], {}).setdefault(e["stunde"], []).append(e)
    out = {}
    for tag, stunden in sorted(tage.items()):
        out[tag] = {"stunden": len(stunden), "anhebung_db": round(float(np.median([e["anhebung_db"] for es in stunden.values() for e in es])), 1)}
        if d := [abstaende[x] for x in stunden if x in abstaende]:
            out[tag]["abstand_khz"] = round(float(np.median(d)), 3)
        if bereiche_hz is not None:
            je_stunde = {x: {f for e in es for f in e["linien_hz"] if any(a <= f <= b for a, b in bereiche_hz)} for x, es in stunden.items()}
            stunde = max(sorted(je_stunde), key=lambda x: len(je_stunde[x]))
            out[tag] |= {"linien_stunde": dt.datetime.fromisoformat(stunde).hour, "linien_mhz": sorted(round(f / 1e6, 5) for f in je_stunde[stunde])}
    return out


# Drift: hours without the comb that are bridged, lines followed at once, hours of a track, hours for the comparison with the weather
DRIFT_LUECKE_H, DRIFT_LINIEN, DRIFT_STUNDEN, DRIFT_WETTER = 3, 5, 6, 24


def _drift(g: list[Treffer], abstand_khz: float, wetter, p: dict) -> dict:
    """How far the comb drifts: its lines followed from hour to hour, all harmonics move by the same fraction. That is a hundred times
    more accurate than the spacing of one hour. Empty if the comb is not seen for long enough at a time."""
    stunden: dict[dt.datetime, set[int]] = {}
    for _, _, e in g:
        stunden.setdefault(dt.datetime.fromisoformat(e["stunde"]), set()).update(e["linien_hz"])
    spuren, vorher = [], np.zeros(0)
    for t, linien in sorted(stunden.items()):
        f, lage = np.array(sorted(linien), float), None
        if spuren and t - spuren[-1][-1][0] <= dt.timedelta(hours=DRIFT_LUECKE_H):
            schritt = f - vorher[np.abs(np.subtract.outer(f, vorher)).argmin(axis=1)]
            nah = np.abs(schritt) < abstand_khz * 250                # a quarter of the spacing: the same line
            if nah.sum() >= DRIFT_LINIEN:
                lage = spuren[-1][-1][1] + float(np.median((schritt / f)[nah])) * 100
        if lage is None:
            spuren.append([])
        spuren[-1].append((t, lage or 0.0))
        vorher = f
    spuren = [x for x in spuren if len(x) >= DRIFT_STUNDEN]
    if not spuren:
        return {}
    out = {"drift_prozent": round(max(float(np.ptp([y for _, y in x])) for x in spuren), 2)}
    if out["drift_prozent"] >= p["drift_min_percent"] and wetter is not None and (rho := _temperaturbezug(spuren, wetter.stunden)):
        out["temperatur_korrelation"] = rho
    return out


def _temperaturbezug(spuren: list[list[tuple[dt.datetime, float]]], stunden: list[dict]) -> float | None:
    """Rank correlation of the drift with the outside temperature; None if it is no higher than with the temperatures of other days:
    many things have a daily course and a slow trend."""
    grad = {x["zeit"]: x["temperatur"] for x in stunden if x.get("temperatur") is not None}
    tage = len(grad) // 24
    if tage < 3:
        return None
    beginn = min(grad)

    def rho(versatz: int) -> float:
        paare = []
        for spur in spuren:
            x = [(y, grad.get(beginn + dt.timedelta(hours=((t - beginn) // dt.timedelta(hours=1) + 24 * versatz) % (24 * tage)))) for t, y in spur]
            x = np.array([(y, g) for y, g in x if g is not None]).reshape(-1, 2)
            paare.append(x - x.mean(axis=0) if len(x) else x)                      # the position is relative in each track
        y, g = np.concatenate(paare).T
        return float(spearmanr(y, g)[0]) if y.size >= DRIFT_WETTER and np.ptp(y) and np.ptp(g) else 0.0
    eigene = rho(0)
    return round(eigene, 2) if abs(eigene) > max(abs(rho(i)) for i in range(1, tage)) else None


def bezugslinie(linien_hz: np.ndarray, abstand_hz: float, p: dict) -> dict | None:
    """Fit f = f_ref + n·d to the observed lines; f_ref is the fitted line in the middle of them.
    None if the lines do not form one fixed comb (drifting source, too few lines, chance)."""
    f = np.asarray(linien_hz, float)
    if len(f) < p["min_teeth"]:
        return None
    mitte, span = float(np.median(f)), float(f.max() - f.min())
    x, tol = f - mitte, min(LINIEN_HAEUFUNG_HZ, 0.1 * abstand_hz)
    breite = p["tolerance_spacing"] * abstand_hz
    ds = np.arange(abstand_hz - breite, abstand_hz + breite, abstand_hz ** 2 / (40 * span))
    d = float(ds[int(np.argmax(np.abs(np.exp(2j * np.pi * np.multiply.outer(1 / ds, x)).sum(axis=1))))])
    f0 = float(np.angle(np.exp(2j * np.pi * x / d).sum()) / (2 * np.pi) * d)
    for _ in range(3):
        n, auf = _plaetze(x, d, f0, tol)
        if len(np.unique(n[auf])) < p["min_teeth"]:
            return None
        d, f0 = (float(y) for y in np.polyfit(n[auf], x[auf], 1))
    n, auf = _plaetze(x, d, f0, tol)
    zufall = float(binom.sf(int(auf.sum()) - 1, len(f), min(1.0, 2 * tol / d)))
    if len(np.unique(n[auf])) < p["min_teeth"] or zufall > p.get("max_chance_probability", 1.0):
        return None
    streuung = float(np.sqrt(np.mean((x[auf] - f0 - n[auf] * d) ** 2)))
    return {"bezugslinie_khz": round((mitte + f0 + round(float(np.median(n[auf]))) * d) / 1e3, 2),
            "bezugslinie_streuung_khz": round(streuung / 1e3, 2), "abstand_genau_khz": round(d / 1e3, 5)}


def bekannte_quelle(linien_hz: np.ndarray, quellen: list[dict], p: dict) -> dict | None:
    """Known interference source whose fixed comb carries the observed lines: the one with the largest share,
    if that reaches min_share and is not explained by chance. The tolerance grows with the frequency (clock deviation)."""
    f, beste = np.asarray(linien_hz, float), None
    if len(f) < p["min_teeth"]:
        return None
    for q in quellen:
        d = q["spacing_khz"] * 1e3
        tol = q.get("tolerance_khz", 0.5) * 1e3 + f * q.get("tolerance_ppm", 0.0) * 1e-6
        _, auf = _plaetze(f, d, q.get("offset_khz", 0.0) * 1e3, tol)
        anteil = float(auf.mean())
        zufall = float(binom.sf(int(auf.sum()) - 1, len(f), min(1.0, float(np.mean(2 * tol / d)))))
        if anteil >= q.get("min_share", 0.75) and zufall <= p.get("max_chance_probability", 1.0) \
                and (beste is None or anteil > beste[0]):
            beste = anteil, {"name": q["name"], "linien_passend": int(auf.sum()), "linien": len(f)}
    return beste[1] if beste else None


def kaemme(k) -> list[dict]:
    """Combs (RASTERSTOERER) of the context with their observed lines (linien_hz, all ranges, lines seen in at least
    reference_min_fraction of the hours), for other helpers. Runs the comb search if it has not run yet."""
    if getattr(k, "raster_kaemme", None) is None:
        pruefe(k)
    return k.raster_kaemme


def auf_kamm(f_hz, kamm: dict, p: dict = STANDARD) -> np.ndarray:
    """Which frequencies lie on an observed line of the comb (tolerance: _toleranz)?"""
    f, linien = np.atleast_1d(np.asarray(f_hz, float)), np.sort(np.asarray(kamm["linien_hz"], float))
    if not linien.size:
        return np.zeros(f.size, bool)
    i = np.clip(np.searchsorted(linien, f), 1, max(1, linien.size - 1))
    naechste = np.minimum(np.abs(f - linien[i - 1]), np.abs(f - linien[np.minimum(i, linien.size - 1)]))
    return naechste <= _toleranz(f, kamm["abstand_khz"], p)


def _amateurfunk(g: list[Treffer], baender_khz: dict, p: dict) -> dict[str, int]:
    """Amateurfunkbänder, in denen der Kamm eine Linie hat: Band -> Stunden. Es zählen Bänder mit mindestens min_hours Stunden und
    reference_min_fraction aller Stunden; einzelne falsch zugeordnete Treffer ergeben sonst ein weiteres Band."""
    stunden: dict[str, set[str]] = {}
    for _, _, e in g:
        linien = np.asarray(e["linien_hz"])
        for name, (lo, hi) in baender_khz.items():
            if ((linien >= lo * 1e3) & (linien <= hi * 1e3)).any():
                stunden.setdefault(name, set()).add(e["stunde"])
    noetig = _genug_stunden({e["stunde"] for _, _, e in g}, p)
    return {b: len(s) for b, s in stunden.items() if len(s) >= noetig}


def _genug_stunden(stunden, p: dict) -> int:
    """So many of the hours of a comb show that a line or a band belongs to it."""
    return max(p["min_hours"], int(np.ceil(p["reference_min_fraction"] * len(stunden))))


@helfer("raster", "0.9.0", "Linien in regelmäßigem Frequenzabstand (Kammspektrum), Abstand wird aus den Daten bestimmt",
        ("RASTERSTOERER", "RUNDFUNK_RASTER"), STANDARD)
def pruefe(k, p):
    bekannte = list(fl.aus_konfig(k.cfg).kanalraster)
    schritt = dt.timedelta(minutes=k.raster_min)
    k.raster_kaemme = gefunden = []
    gemessen = (set(k.vorhanden) if k.tageszips else {t for sp in k.spektren for t in sp.zeiten_utc}) - k.gesperrt
    if not gemessen:
        raise NichtPruefbar("keine Messungen")
    if len(gemessen) < p["min_hours"] * STUNDE_MIN:
        k.nicht_geprueft["RASTERSTOERER"] = zu_wenige("Messungen", len(gemessen), p["min_hours"] * STUNDE_MIN)
    if not bekannte:
        k.nicht_geprueft["RUNDFUNK_RASTER"] = "keine Kanalraster in der Frequenzliste"
    baender = k.cfg.get("bands_khz") or {}
    out = []
    for schluessel, g in gruppiere(_alle_treffer(k, p, bekannte), p):
        unbekannt = schluessel == "unbekannt"
        if unbekannt and len({e["stunde"] for _, _, e in g}) < p["min_hours"]:
            continue
        hoehen = _linienhoehen(g, k, p) if unbekannt else []
        if pausen := _pausentreffer(g, hoehen, k, gemessen, p):
            g = [(s, rest, e) for s, zeiten, e in g if (rest := [t for t in zeiten if t not in pausen])]
        zeiten = sorted({t for _, z, _ in g for t in z})
        if not zeiten:
            continue
        sichtbar = {t for t in gemessen if (h := [x[t] for x in hoehen if t in x]) and min(h) >= PAUSE_HOEHE}
        erkannt, spans = (_ueber_luecken(list(folgen(zeiten, 3 * schritt)), frei, schritt) for frei in (k.gesperrt, k.gesperrt | sichtbar))
        luecken = [(b, c) for (_, b), (c, _) in zip(erkannt, erkannt[1:]) if any(x < b and c < y for x, y in spans)]
        abstaende = _hauptabstand(g, p)
        je_stunde: dict[str, set[int]] = {}
        for _, _, e in g:
            je_stunde.setdefault(e["stunde"], set()).update(round(f / 2000) for f in e["linien_hz"])
        kz = {"abstand_khz": round(float(np.median(list(abstaende.values()))), 3),
              "abstand_min_khz": round(min(abstaende.values()), 3), "abstand_max_khz": round(max(abstaende.values()), 3),
              "zaehne_median": int(np.median([len(x) for x in je_stunde.values()])),
              "anhebung_db": round(float(np.median([e["anhebung_db"] for _, _, e in g])), 1),
              "messungen": len(zeiten), "stunden": len(je_stunde), "tage": len({t.date() for t in zeiten}), "zeitbereiche": len(spans)}
        fest = {"von_mhz": round(min(e["linien_hz"][0] for _, _, e in g) / 1e6, 4),                                                   # fields of Merkmal
                "bis_mhz": round(max(e["linien_hz"][-1] for _, _, e in g) / 1e6, 4),
                "nicht_ausgewertet": zeitbereiche((t for t in k.gesperrt if any(a <= t < b for a, b in spans)), schritt, 0),
                "nicht_erkannt": luecken}
        if luecken:
            kz["messungen_nicht_erkannt"] = sum(any(a <= t < b for a, b in luecken) for t in gemessen)
        if not unbekannt:
            out.append(mm.Merkmal("Bekanntes Raster", "info", spans=spans, kategorie="RUNDFUNK_RASTER", kennzahlen=kz, **fest,
                                  **texte.bekanntes_raster(schluessel[8:], {**fest, **kz}, spans)))
            continue
        kz |= {n: round(float(np.median([e[n] for _, _, e in g])), 2) for n in ("breite_khz", "besetzung", "h")}
        if baender:                                                  # relevant: the amateur bands with lines of the comb
            kz["baender"] = _amateurfunk(g, baender, p)
            fest["relevant"] = bool(kz["baender"])
            fest["bereiche"] = [{"band": b, "von_mhz": max(baender[b][0] / 1e3, fest["von_mhz"]), "bis_mhz": min(baender[b][1] / 1e3, fest["bis_mhz"])}
                                for b in sorted(kz["baender"], key=lambda b: baender[b][0])]
        # Absolute position and comparison with known sources (lines of all ranges); a drifting comb has no fixed position
        kz |= _drift(g, kz["abstand_khz"], k.wetter, p)
        fest_im_takt = kz.get("drift_prozent", 0) < p["drift_min_percent"]
        alle = np.array(beobachtete_linien(g, _genug_stunden(je_stunde, p))) * 1e6
        bezug = bezugslinie(alle, kz["abstand_khz"] * 1e3, p) if fest_im_takt else None
        kz.update(bezug or {})
        if fest_im_takt and (quelle := bekannte_quelle(alle, (k.cfg.get("raster") or {}).get("sources", []), p)):
            kz["quelle"] = quelle
        im_band = None                                               # lines for the diagrams, in the amateur bands
        if fest.get("relevant") is not False:
            im_band = [(b["von_mhz"] * 1e6, b["bis_mhz"] * 1e6) for b in fest.get("bereiche", [])] or [(0.0, np.inf)]
            if bezug:
                kz["linien_mhz"] = beobachtete_linien(g, p["min_hours"], im_band)
        kz["je_tag"] = _je_tag(g, abstaende, None if bezug else im_band)
        f = mm.Merkmal("Rasterstörer", "info" if fest.get("relevant") is False else "warnung", spans=spans, kategorie="RASTERSTOERER",
                       kennzahlen=kz, **fest, **texte.kamm({**fest, **kz}, spans, p))
        gefunden.append({**mm.kamm_verweis(f), "messungen": kz["messungen"], "linien_hz": alle})
        out.append(f)
    return out
