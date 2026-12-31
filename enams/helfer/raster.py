"""Helfer 'raster': Störer oder Signale in einem regelmäßigen Frequenzraster (Kammspektrum) finden.

Viele Störquellen erzeugen Linien im festen Abstand, z. B. alle 20 kHz (Taktfrequenz eines Schaltnetzteils
und ihre Oberwellen). Der Abstand ist vorher nicht bekannt; der Helfer sucht ihn in den Messdaten.

Suchbereich (ab 0.4.0): Im Bericht der ganze Messbereich, nicht nur die Amateurfunkbänder; der Helfer liest dazu die
Tagesdateien selbst (parallel je Tag, Parameter workers). So trägt ein Kamm, der über ein schmales Band hinausreicht,
auch dort genug Rasterplätze. Der Bereich wird in Suchfenster von window_khz Breite (versetzt um window_step_khz)
geteilt; je Fenster und Messung höchstens ein unbekanntes Raster. Ein Bereich, der nicht breiter als ein Fenster ist
(z. B. ein einzelnes Band beim Aufruf mit Spektren), ist ein einziges Fenster.

Verfahren je Messzeitpunkt und Suchfenster:
1. Rauschboden = gleitender Median (Fenster floor_khz); Erhöhung r = Pegel - Boden.
2. Spitzen = lokale Maxima mit r > threshold_db.
3. Für jeden Kandidatenabstand d (min_khz ... max_khz) die Phasenkohärenz R(d) = |Σ w·exp(2πi·f/d)| der
   Spitzenfrequenzen f berechnen, Gewicht w = Leistung der Spitze, gedeckelt auf weight_cap × Median (ab 0.4.0).
   Liegen die Spitzen auf einem Raster, ist R nahe 1. Teiler des Rasters (d/2, d/3 ...) sind ebenfalls kohärent;
   gewählt wird daher der größte Abstand mit nahezu maximaler Kohärenz.
4. Abstand und Versatz verfeinern: Spitzen der nächsten Rasterlinie zuordnen und f = f0 + n·d anpassen.
   Es müssen mindestens min_teeth verschiedene Rasterplätze belegt sein (ab 0.4.0; bis 0.3.2 zählten Spitzen).
   Zufallstest (ab 0.4.0): Die Wahrscheinlichkeit, dass die Spitzen des Fensters zufällig so viele Plätze treffen
   (Binomialverteilung, je Spitze 2·Toleranz/Abstand), darf höchstens max_chance_probability sein.
4a. Grundraster (ab 0.4.0): Starke Spitzen neben dem Raster drücken die Kohärenz des wahren Abstands, dann gewinnt
   in Schritt 3 ein Bruchteil d/m (Beispiel Kronach, 14.11.2026, 10 m: ein Kamm mit 86,03 kHz wurde je Messung als
   86, 43, 28,7, 12,3 oder 9,6 kHz erkannt). Darum wird jedes Vielfache m·d neu eingepasst.
   Auswahl (ab 0.7.0): Grundraster ist das Vielfache mit der kleinsten Zufallswahrscheinlichkeit (wie in Schritt 4),
   wenn sie mindestens um den Faktor fundamental_advantage kleiner ist als die des gefundenen Rasters (Kennzahl
   grundraster_faktor = m). Bis 0.6.1 galt das größte Vielfache, das 75 % der belegten Plätze trug: Bei kleinem Abstand
   treffen aber viele fremde Spitzen zufällig einen Platz, das wahre Raster verfehlte dann die 75 % (Beispiel DR4W,
   17.12.2026, 10 m: ein Kamm mit 100 kHz wurde als 9,09 und 25 kHz gemeldet).
0. Vorab: Spitzen auf bekannten Kanalrastern (Frequenzliste, z. B. Mittelwellen-Rundfunk 9 kHz, ab 0.7.0 CB-Funk 10 kHz) zählen und aus der Suche nehmen.
4b. Breite Linien: Findet der Durchlauf für schmale Linien kein Raster, folgt ein zweiter Durchlauf auf dem über
   smoothing_khz geglätteten Spektrum (Leistungsmittel) mit der niedrigeren Schwelle threshold_wide_db. So ergibt
   eine breite, flache Linie (z. B. 3–4 kHz breit, nur 3–6 dB über dem Boden) genau eine Spitze. Weil die Glättung
   Linien mit kleinem Abstand verwischt, sucht dieser Durchlauf erst ab dem Dreifachen der Glättungsbreite.
5. Treffer desselben Rasters über alle Messungen und Tage zu einem Merkmal zusammenfassen: gleiches Raster =
   Abstand innerhalb der Toleranz um den Median des Rasters und überlappender Frequenzbereich. Die Toleranz ist
   tolerance_spacing oder, falls größer, die Messgenauigkeit des Abstands (Linienbreite / (Anzahl Linien · Abstand));
   bei breiten Linien streut der gemessene Abstand stärker. Der Versatz
   zählt dabei nicht, weil er bei großen Abständen von Messung zu Messung stark schwankt. Zeitlich nahe Treffer
   (höchstens 3 Messschritte Abstand) bilden einen Zeitbereich; ein Merkmal kann viele Zeitbereiche haben.
   Bei einem unbekannten Raster zählen nur Zeitbereiche mit mindestens min_measurements Treffern derselben
   Linienform (schmal oder breit); einzelne Treffer gelten als Zufall, auch wenn an anderen Tagen oder im
   anderen Durchlauf ein ähnlicher Abstand vorkommt.
   Ab 0.4.0 gehört bei unbekannten Rastern auch ein Treffer mit einem ganzzahligen Teiler oder Vielfachen des
   Abstands (bis max_divisor) zum selben Raster. Gemeldet wird der Abstand, den die meisten Treffer haben; die
   übrigen werden umgerechnet. Kennzahlen dazu: teiler (Treffer je Verhältnis Abstand/gemessener Abstand),
   kohaerenz_median und besetzung_median (belegte Plätze / Plätze von der ersten bis zur letzten Linie).
   Bezug einer Gruppe ist ein fester Grundabstand (Median von Abstand / Stufe), damit sich verschiedene Raster nicht
   über Ketten von Vielfachen verbinden; Gruppen desselben Rasters, die getrennt entstanden sind, werden vereint.
   Ab 0.7.0 dürfen die Frequenzbereiche bis max_gap_khz auseinanderliegen (sonst zerfällt ein Kamm mit einzelnen
   Lücken in mehrere Merkmale), und max_divisor ist 15 statt 10 (z. B. 5,088 kHz = 61,05/12).
   Treffer mehrerer Suchfenster zur selben Messung werden zusammengefasst (Linien und Plätze aus allen Fenstern).
   Eigener Funkbetrieb (ab 0.8.0): Läuft der Kamm davor und danach, gilt er als durchgehend. Die nicht ausgewerteten
   Messungen stehen im Feld nicht_ausgewertet; bis 0.7.9 sah jede Sperrzeit wie eine Pause des Störers aus.
5a. Pausen (ab 0.8.0): Ob der Störer in einer Lücke aus war oder die Suche ihn nur nicht erkannt hat, zeigt die Höhe seiner
   bekannten Linien (enams.linienhoehe): je Amateurfunkband mit mindestens drei sichtbaren Linien der Median, über drei
   Messungen geglättet, im Verhältnis zum üblichen Wert (Median über die Treffer).
   Linien unter einer ausgeblendeten breitbandigen Aussendung (bloecke) zählen dabei nicht mit (ab 0.8.1).
   Noch da: In jedem dieser Bänder mindestens die Hälfte. Zwei Zeitbereiche, zwischen denen das für alle bis auf höchstens
   zwei Messungen gilt, werden einer. Schwache Kämme erkennt die Suche oft nur in 10 bis 60 % der Messungen; bis 0.7.9
   ergab das bis zu 48 Zeitbereiche je Woche für einen Kamm, der durchgehend lief. Die Zeiten dazwischen stehen im Feld
   nicht_erkannt; für Dauer, Erhöhung und Störbilder zählen sie nicht (stoerbilder).
   Pause: In mindestens zwei Bändern gleichzeitig weniger als die Hälfte, mindestens drei Messungen lang. Dann zählt ein
   Treffer ohne Linie in einem Amateurfunkband nicht, denn zwei Geräte derselben Bauart ergeben dasselbe Raster (Beispiel
   DR4W, 27.12.2026: Der Ethernet-Kamm war von 12:50 bis 14:30 aus, ein zweiter, schwacher mit Linien nur bei 22 bis 24 MHz
   überbrückte die Pause). Treffer mit einer Linie im Band zählen immer: Bei einem driftenden Kamm sinkt die Höhe an festen
   Frequenzen, ohne dass er fehlt.
6. Relevanz (ab 0.4.0, wenn bands_khz konfiguriert ist): Amateurfunkbänder, in denen der Kamm in mindestens
   min_measurements Messungen eine Linie hat (Kennzahl baender, Frequenzbereiche = Schnitt mit diesen Bändern).
   Ohne ein solches Band: Schweregrad info, Feld relevant = False, Zusatz „außerhalb der Amateurfunkbänder,
   nicht relevant“; solche Merkmale gehen in kein Störbild ein.
Zwischenspeicher (ab 0.5.0): Die Treffer je Tagesdatei (Schritte 1–4a über den ganzen Messbereich, der teuerste Teil)
landen in daten/cache/raster (enams.zwischenspeicher, Konfiguration cache). Schlüssel: Inhalt der Tagesdatei und ab
0.7.2 ihrer Ergänzung (letzte Stunde aus der Gerätedatenbank, kommt oft erst später dazu), Quelltext dieses Helfers und
der Einleseroutine, Parameter und bekannte Raster; nur fehlende Tage werden gerechnet.

7. Linien (ab 0.5.0): Kennzahl linien_mhz mit den beobachteten Linien des Kamms, für die Diagramme (Marker je
   Linie). Die Linien aller Treffer werden gehäuft (Lücke über LINIEN_HAEUFUNG_HZ trennt); eine Häufung zählt,
   wenn sie in mindestens min_measurements Messungen vorkommt, ihr Wert ist der Median. Bei einem Kamm in
   Amateurfunkbändern nur die Linien in diesen Bändern. Aus Abstand und Versatz berechnete Linien wären bei hohen
   Frequenzen ungenau (z. B. ±0,1 kHz Abstand × Ordnung 230 bei 14 MHz = ±23 kHz).
8. Absolute Lage (ab 0.7.0): Der Versatz gilt bei 0 Hz und ist dorthin extrapoliert, bei hohen Frequenzen also
   beliebig. Darum wird f = f_ref + n·d an die beobachteten Linien aller Bereiche angepasst (nur Linien, die in
   mindestens reference_min_fraction der Messungen vorkommen); bezugslinie_khz ist die
   angepasste Linie in deren Mitte, bezugslinie_streuung_khz die Streuung der Linien um das Raster (Effektivwert),
   abstand_genau_khz der Abstand daraus. Die Kennzahlen fehlen, wenn die Linien über den Zeitraum kein festes Raster
   bilden (driftende Quelle) oder der Zufallstest aus Schritt 4 nicht erfüllt ist.
9. Bekannte Störquellen (ab 0.7.0, raster.sources): Liegen genug beobachtete Linien auf dem festen Raster einer
   Quelle (z. B. 100-Mbit-Ethernet, ungerade Vielfache von 125 MHz/2047/4 = 15,266 kHz), nennt das Merkmal sie als
   Hinweis (Kennzahl quelle). Geprüft wird die absolute Lage, der Abstand allein genügt nicht. Ein Hinweis auf die Art
   der Quelle, kein Nachweis eines Geräts.

Geprüft: Mittelwelle 0,45–1,75 MHz, Station 332, 30.11.2026 nachts → 9,000 kHz, Versatz 0 (europäisches
Kanalraster), mittags kein Raster (Dämpfung der Raumwelle). Breite Linien: 160 m, 29.11.2026 10:50–12:40 UTC
→ 15,96 kHz, Linien ca. 3–4 kHz breit und 3–6 dB über dem Boden (erst ab Version 0.3.0 erkannt).
"""
from __future__ import annotations
from bisect import bisect_left, bisect_right, insort
import datetime as dt
from collections import Counter
from fractions import Fraction
import numpy as np
from scipy.ndimage import median_filter, uniform_filter1d
from scipy.stats import binom
from .. import frequenzliste as fl, merkmale as mm, texte
from ..linienhoehe import SICHTBAR_DB, linienhoehen
from ..zeitreihen import bereiche_zusammenfuehren, folgen, laeufe, nanmedian, zeitbereiche
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"min_khz": 2.0, "max_khz": 200.0, "floor_khz": 30.0, "threshold_db": 6.0, "min_teeth": 8,
            "min_coherence": 0.6, "tolerance_spacing": 0.005, "min_measurements": 2,
            "smoothing_khz": 2.7, "threshold_wide_db": 3.0,
            "weight_cap": 10.0,                 # Gewicht einer Spitze höchstens dieses Vielfache des Medians (0 = aus)
            "fundamental_advantage": 100.0,     # Vielfaches m·d ist Grundraster, wenn Zufall um diesen Faktor unwahrscheinlicher ist (0 = aus)
            "max_divisor": 15,                  # Treffer mit Abstand d/k (k ≤ max_divisor) gehören zum selben Raster (1 = aus)
            "max_gap_khz": 1000.0,              # Lücke zwischen Frequenzbereichen desselben Rasters, die noch überbrückt wird
            "max_chance_probability": 1e-4,     # höchstens so wahrscheinlich als Zufall (Binomialtest, ab 0.4.0; 1 = aus)
            "reference_min_fraction": 0.05,     # Linien für Bezugslinie und Quellenabgleich: in diesem Anteil der Messungen beobachtet
            "window_khz": 2000.0,               # Suchfenster über den Messbereich (ab 0.4.0); kürzere Bereiche: ein Fenster
            "window_step_khz": 1000.0,          # Versatz der Suchfenster
            "comb_tolerance_khz": 0.7,          # Abstand einer Linie zu einer beobachteten Kammlinie, bis zu dem sie dazugehört …
            "comb_tolerance_ppm": 15.0,         # … plus dieser Anteil der Frequenz (mehrere Takte mit leicht verschiedener Frequenz) …
            "comb_tolerance_fraction": 0.05,    # … höchstens dieser Anteil des Rasterabstands (enge Kämme träfen sonst zufällig)
            "workers": 0}                       # Prozesse für die Tagesdateien (0 = Anzahl Prozessorkerne)


def _gewichte(erh: np.ndarray, p: dict) -> np.ndarray:
    """Gewicht je Spitze = Leistung, gedeckelt auf weight_cap × Median, damit einzelne starke Träger neben dem Raster
    die Kohärenz nicht beherrschen (Version 0.4.0)."""
    w = 10 ** (erh / 10)
    deckel = p.get("weight_cap") or 0
    if deckel > 0:
        w = np.minimum(w, deckel * np.median(w))
    return w / w.sum()


def _plaetze(fk: np.ndarray, d: float, f0: float, tol: float) -> tuple[np.ndarray, np.ndarray]:
    """Rasterplatz n je Spitze (f ≈ f0 + n·d) und ob sie innerhalb tol auf ihm liegt."""
    n = np.round((fk - f0) / d)
    return n, np.abs(fk - f0 - n * d) <= tol


BLOCK_WERTE = 32_000                    # Zwischenwerte je Rechenblock (float64: 256 kB), passt in den L2-Cache eines Kerns


def _bloecke(anzahl: int, breite: int) -> list[slice]:
    """Zeilen 0 … anzahl in Blöcke mit höchstens BLOCK_WERTE Werten (breite je Zeile) teilen. Große Zwischenfelder
    passen nicht in den Cache; die parallelen Prozesse je Tag bremsen sich dann am Arbeitsspeicher gegenseitig aus."""
    n = max(1, BLOCK_WERTE // max(1, breite))
    return [slice(a, min(a + n, anzahl)) for a in range(0, anzahl, n)]


def _kohaerenz(kand: np.ndarray, fk: np.ndarray, w: np.ndarray) -> np.ndarray:
    """R(d) = |Σ w·exp(2πi·f/d)| je Kandidatenabstand. Phase in float64 auf eine Periode reduziert, dann cos/sin in
    float32 (gleiches Ergebnis auf etwa 1e-7, rund dreimal schneller; wichtig für die Suche über den ganzen Messbereich).
    einsum statt @, weil BLAS eigene Threads startet und sich die parallelen Prozesse je Tag dann ausbremsen."""
    w32 = w.astype(np.float32)
    out = np.empty(kand.size, np.float32)
    for teil in _bloecke(kand.size, fk.size):
        x = np.multiply.outer(1.0 / kand[teil], fk)
        x -= np.floor(x)
        x *= 2 * np.pi
        th = x.astype(np.float32)
        out[teil] = np.hypot(np.einsum("ij,j->i", np.cos(th), w32), np.einsum("ij,j->i", np.sin(th), w32))
    return out.astype(float)


def _raster_nahe(fk: np.ndarray, d0: float, tol: float, span: float) -> tuple[float, float, int] | None:
    """Raster mit Abstand in d0 ± 0,5 %, das die meisten Spitzen trägt (ungewichtet gezählt, jede Spitze als möglicher
    Anker), danach f = f0 + n·d angepasst. Rückgabe (Abstand, Versatz, belegte Plätze) oder None."""
    schritt = max(tol * d0 / (4 * span), 1.0)
    ds = np.arange(d0 * 0.995, d0 * 1.005 + schritt / 2, schritt)
    diff = fk[None, :, None] - fk[None, None, :]
    zahl = []
    for teil in _bloecke(ds.size, fk.size ** 2):
        d = ds[teil, None, None]
        rest = diff / d
        rest -= np.round(rest)
        np.abs(rest, out=rest)
        rest *= d
        zahl.append((rest <= tol).sum(axis=2))
    zahl = np.concatenate(zahl)
    i, j = np.unravel_index(int(np.argmax(zahl)), zahl.shape)
    d, f0 = float(ds[i]), float(fk[j])
    for _ in range(2):
        n, auf = _plaetze(fk, d, f0, tol)
        if len(np.unique(n[auf])) < 3:
            return None
        d, f0 = np.polyfit(n[auf], fk[auf], 1)
    n, auf = _plaetze(fk, d, f0, tol)
    return float(d), float(f0), len(np.unique(n[auf]))


def spitzen(f: np.ndarray, v: np.ndarray, p: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """Lokale Maxima über dem Rauschboden: (Frequenzen, Erhöhung in dB, Bin-Breite)."""
    bw = float(np.median(np.diff(f)))
    w_bins = int(round(p["floor_khz"] * 1e3 / bw)) | 1
    r = v - median_filter(v, size=w_bins, mode="nearest")
    lokal = (r[1:-1] >= r[:-2]) & (r[1:-1] >= r[2:]) & (r[1:-1] > p["threshold_db"])
    i = np.where(lokal)[0] + 1
    return f[i], r[i], bw


def _kandidaten(d_min: float, d_max: float, span: float) -> np.ndarray:
    """Kandidatenabstände in Hz: Schrittweite d²/(40·span), damit die Phase über den Bereich stabil bleibt, mindestens
    1 Hz. Der Bereich mit 1-Hz-Schritten wird ohne Schleife erzeugt (bei 2 MHz Spannweite bis rund 9 kHz)."""
    c, d_min, d_max = float(span) * 40, float(d_min), float(d_max)
    grenze = min(d_max, c ** 0.5)
    fein = d_min + np.arange(int(np.ceil(grenze - d_min))) if d_min < grenze else np.empty(0)
    d = float(fein[-1]) + 1.0 if fein.size else d_min
    grob = []
    while d <= d_max:
        grob.append(d)
        d += max(d * d / c, 1.0)
    return np.concatenate([fein, grob])


def raster_suche(fk: np.ndarray, erh: np.ndarray, bw: float, p: dict) -> dict | None:
    """Unbekanntes Raster in einer Liste von Spitzen suchen (Schritte 3 und 4). None = kein Raster."""
    if len(fk) < p["min_teeth"]:
        return None
    span = fk.max() - fk.min()
    if span <= 0:
        return None
    kand = _kandidaten(p["min_khz"] * 1e3, p["max_khz"] * 1e3, span)
    w = _gewichte(erh, p)
    R = _kohaerenz(kand, fk, w)
    if R.max() < p["min_coherence"]:
        return None
    j = int(np.where(R >= 0.9 * R.max())[0].max())
    delta = kand[j]
    f0 = (np.angle((np.exp(2j * np.pi * fk / delta) * w).sum()) / (2 * np.pi) * delta) % delta
    tol = max(1.5 * bw, 0.1 * delta)
    for _ in range(4):
        n = np.round((fk - f0) / delta)
        auf = np.abs(fk - f0 - n * delta) <= tol
        if len(np.unique(n[auf])) < 3:
            return None
        delta, f0 = np.polyfit(n[auf], fk[auf], 1)
        tol = max(1.5 * bw, 0.05 * delta)
    n = np.round((fk - f0) / delta)
    auf = np.abs(fk - f0 - n * delta) <= tol
    # Ab Version 0.4.0 zählen belegte Rasterplätze, nicht Spitzen: Mehrere Spitzen am selben Platz (breite oder
    # modulierte Linie, Nachbarsignal innerhalb der Toleranz) ergaben sonst in schmalen Bändern Raster mit nur 4–6 Plätzen.
    if len(np.unique(n[auf])) < p["min_teeth"]:
        return None
    # Grundraster (Version 0.4.0): Starke Spitzen neben dem Raster können die Kohärenz des wahren Abstands drücken,
    # dann ist ein Bruchteil d/m kohärenter. Ab 0.7.0 gewinnt das Vielfache m·d, das am wenigsten durch Zufall zu erklären
    # ist (ungewichtet gezählt, mit der Toleranz des gefundenen Rasters), sofern der Vorsprung groß genug ist.
    faktor = 1
    vorsprung = p.get("fundamental_advantage") or 0
    if vorsprung > 0:
        def log_zufall(plaetze: int, d: float) -> float:
            return float(binom.logsf(plaetze - 1, len(fk), min(1.0, 2 * tol / d)))
        n0, auf0 = _plaetze(fk, delta, f0, tol)
        grenze, beste = log_zufall(len(np.unique(n0[auf0])), delta) - float(np.log(vorsprung)), None
        for m in range(2, int(p["max_khz"] * 1e3 // delta) + 1):
            r = _raster_nahe(fk, m * delta, tol, span)
            if r and r[2] >= p["min_teeth"]:
                lz = log_zufall(r[2], r[0])
                if lz < grenze:
                    grenze, beste = lz, (r[0], r[1], m)
        if beste:
            delta, f0, faktor = beste
            tol = max(1.5 * bw, 0.05 * delta)
            n, auf = _plaetze(fk, delta, f0, tol)
    # Zufallstest (Version 0.4.0): Wahrscheinlichkeit, dass von len(fk) zufällig verteilten Spitzen mindestens so viele
    # Plätze getroffen werden; je Spitze ist die Trefferwahrscheinlichkeit 2·tol/d. Ohne diesen Test ergibt ein breites
    # Suchfenster mit vielen Spitzen leicht 8 belegte Plätze (bei 2 kHz Abstand trifft fast jede zweite Spitze).
    zaehne = len(np.unique(n[auf]))
    zufall = float(binom.sf(zaehne - 1, len(fk), min(1.0, 2 * tol / delta)))
    if zufall > p.get("max_chance_probability", 1.0):
        return None
    kohaerenz = abs(complex((np.exp(2j * np.pi * fk / delta) * w).sum()))
    versatz = ((f0 + delta / 2) % delta) - delta / 2                # in (-d/2, d/2]
    return {"abstand_khz": round(float(delta) / 1e3, 3), "versatz_khz": round(float(versatz) / 1e3, 2),
            "kohaerenz": round(float(kohaerenz), 3), "zaehne": zaehne, "zufall": float(f"{zufall:.2g}"),
            "linien": int(n[auf].max() - n[auf].min() + 1),
            "von_mhz": round(float(fk[auf].min()) / 1e6, 4), "bis_mhz": round(float(fk[auf].max()) / 1e6, 4),
            "anhebung_db": round(float(np.median(erh[auf])), 1), "grundraster_faktor": faktor,
            "_linien_hz": [float(fk[auf][n[auf] == i].mean()) for i in np.unique(n[auf])]}


def bekannte_raster(fk: np.ndarray, erh: np.ndarray, bw: float, p: dict, bekannte: list[dict]):
    """Spitzen auf bekannten Kanalrastern (z. B. Rundfunk 9 kHz) zählen. Rückgabe: (Treffer, Maske dieser Spitzen)."""
    maske, treffer = np.zeros(len(fk), bool), []
    for b in bekannte:
        d, f0 = b["spacing_khz"] * 1e3, b.get("offset_khz", 0.0) * 1e3
        im = (fk >= b["from_khz"] * 1e3) & (fk <= b["to_khz"] * 1e3)
        n = np.round((fk - f0) / d)
        auf = im & (np.abs(fk - f0 - n * d) <= max(1.5 * bw, 0.05 * d))
        if auf.sum() >= p["min_teeth"]:
            maske |= auf
            treffer.append((b, {"abstand_khz": b["spacing_khz"], "versatz_khz": b.get("offset_khz", 0.0), "zaehne": int(auf.sum()),
                                "von_mhz": round(float(fk[auf].min()) / 1e6, 4), "bis_mhz": round(float(fk[auf].max()) / 1e6, 4),
                                "anhebung_db": round(float(np.median(erh[auf])), 1)}))
    return treffer, maske


def fenster(f: np.ndarray, p: dict) -> list[tuple[float, float]]:
    """Suchfenster [lo, hi) in Hz über den Bereich der Frequenzachse f: window_khz breit, um window_step_khz versetzt.
    Ist der Bereich nicht breiter als ein Fenster (z. B. ein einzelnes Band), ist er selbst das einzige Fenster."""
    lo, hi = float(f[0]), float(f[-1])
    breite, schritt = (p.get("window_khz") or 0) * 1e3, (p.get("window_step_khz") or 0) * 1e3
    if breite <= 0 or schritt <= 0 or hi - lo <= breite:
        return [(lo, hi + 1.0)]
    out, a = [], lo
    while a + breite < hi + schritt:
        out.append((a, min(a + breite, hi + 1.0)))
        a += schritt
    return out


def _rest_eines_bekannten(e: dict, bekannte: list[dict]) -> bool:
    """Unbekanntes Raster, dessen Linien überwiegend im Bereich eines bekannten Rasters liegen und dessen Abstand ein
    Vielfaches oder Teiler davon ist (Rest des bekannten Rasters, Sender neben dem Kanal): nicht melden."""
    linien = np.asarray(e["_linien_hz"])
    for b in bekannte:
        drin = ((linien >= b["from_khz"] * 1e3) & (linien <= b["to_khz"] * 1e3)).mean()
        q = max(e["abstand_khz"], b["spacing_khz"]) / min(e["abstand_khz"], b["spacing_khz"])
        if drin >= 0.5 and abs(q - round(q)) < 0.01 * q:
            return True
    return False


def analysiere_bereich(f: np.ndarray, v: np.ndarray, p: dict | None = None, bekannte: list[dict] = (),
                       fenster_hz: list[tuple[float, float]] | None = None) -> dict:
    """Ein Spektrum untersuchen: Spitzen und bekannte Raster über den ganzen Bereich, dann je Suchfenster ein
    unbekanntes Raster (erst schmale Linien, sonst breite). Rückgabe {"bekannt": [...], "unbekannt": [Treffer je Fenster]}."""
    p = {**STANDARD, **(p or {})}
    bekannte = list(bekannte)
    fk, erh, bw = spitzen(f, v, p)
    bekannt, maske = bekannte_raster(fk, erh, bw, p, bekannte)
    fk, erh = fk[~maske], erh[~maske]
    breit = None                                   # Spitzen des geglätteten Spektrums, erst bei Bedarf berechnet
    unbekannt = []
    for lo, hi in fenster_hz or [(float(f[0]), float(f[-1]) + 1.0)]:
        im = (fk >= lo) & (fk < hi)
        e = raster_suche(fk[im], erh[im], bw, p)
        if e:
            e.update(linienform="schmal", toleranz_rel=bw / (e["linien"] * e["abstand_khz"] * 1e3))
        elif p["smoothing_khz"] and len(f) > 3:
            n = max(3, int(round(p["smoothing_khz"] * 1e3 / bw)) | 1)
            p2 = {**p, "threshold_db": p["threshold_wide_db"], "min_khz": max(p["min_khz"], 3 * n * bw / 1e3)}
            if breit is None:
                glatt = 10 * np.log10(uniform_filter1d(10 ** (np.asarray(v, float) / 10), n, mode="nearest"))
                fk2, erh2, _ = spitzen(f, glatt, p2)
                _, maske2 = bekannte_raster(fk2, erh2, bw, p2, bekannte)
                breit = fk2[~maske2], erh2[~maske2]
            im2 = (breit[0] >= lo) & (breit[0] < hi)
            e = raster_suche(breit[0][im2], breit[1][im2], bw, p2)
            if e:
                e.update(linienform="breit", toleranz_rel=n * bw / (e["linien"] * e["abstand_khz"] * 1e3))
        if e and not _rest_eines_bekannten(e, bekannte):
            unbekannt.append(e)
    return {"bekannt": bekannt, "unbekannt": unbekannt}


def tagestreffer(sp, p: dict, bekannte: list[dict]) -> list[tuple[str, dt.datetime, dict]]:
    """Alle Treffer eines Spektrensatzes (z. B. eines Tages über den ganzen Messbereich), je Messung und Suchfenster:
    (Schlüssel, Zeit, Kennzahlen) mit Schlüssel "bekannt:<Name>" oder "unbekannt"."""
    treffer = []
    if not sp.frequenzen_hz.size:
        return treffer
    fw = fenster(sp.frequenzen_hz, p)
    for j, t in enumerate(sp.zeiten_utc):
        e = analysiere_bereich(sp.frequenzen_hz, sp.werte_dbuvm[:, j], p, bekannte, fw)
        treffer += [("bekannt:" + b["name"], t, kz) for b, kz in e["bekannt"]]
        treffer += [("unbekannt", t, kz) for kz in e["unbekannt"]]
    return treffer


def treffer_aus_tageszip(pfad: str, p: dict, bekannte: list[dict]) -> list[tuple[str, dt.datetime, dict]]:
    """Tagesdatei über den ganzen Messbereich lesen und untersuchen (läuft in einem eigenen Prozess)."""
    from ..quellen.csv_dateien import lese_tageszip
    return tagestreffer(lese_tageszip(pfad, "RMS"), p, bekannte)


def _speicher_inhalt(treffer: list[tuple[str, dt.datetime, dict]]) -> list:
    return [[s, t.isoformat(), kz] for s, t, kz in treffer]


def _aus_speicher(inhalt: list) -> list[tuple[str, dt.datetime, dict]]:
    return [(s, dt.datetime.fromisoformat(t), kz) for s, t, kz in inhalt]


def _treffer_je_zip(zips: list[str], p: dict, bekannte: list[dict]) -> list[list[tuple[str, dt.datetime, dict]]]:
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


def _alle_treffer(k, p: dict, bekannte: list[dict]) -> list[tuple[str, dt.datetime, dict]]:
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
        return [x for z in zips for x in teile[z] if x[1] not in gesperrt]
    return [x for sp in k.spektren for x in tagestreffer(sp, p, bekannte)]


def _teiler(a: float, ref: float, max_teiler: int) -> tuple[int, float] | None:
    """Abstand a im Verhältnis zum Rasterabstand ref: (k, relative Abweichung) mit a ≈ ref / k (k ≥ 1) oder
    a ≈ |k| · ref (k ≤ -2, a ist ein Vielfaches); None, wenn kein ganzzahliges Verhältnis bis max_teiler passt."""
    if a <= ref:
        k = int(round(ref / a))
        return (k, abs(a * k - ref) / ref) if 1 <= k <= max_teiler else None
    k = int(round(a / ref))
    if k == 1:
        return 1, (a - ref) / ref
    return (-k, abs(ref * k - a) / a) if 2 <= k <= max_teiler else None


def _stufe(a: float, basis: float, max_teiler: int) -> tuple[Fraction, float] | None:
    """Stufe m eines Abstands a zum Grundabstand basis (a ≈ basis · m; m = 1/k für einen Teiler, k für ein
    Vielfaches) und relative Abweichung; None, wenn kein ganzzahliges Verhältnis bis max_teiler passt."""
    v = _teiler(a, basis, max_teiler)
    if v is None:
        return None
    return (Fraction(1, v[0]) if v[0] >= 1 else Fraction(-v[0])), v[1]


def gruppiere(treffer: list[tuple[str, dt.datetime, dict]], toleranz: float,
              max_teiler: int = 1, luecke_mhz: float = 0.0) -> list[tuple[str, list[tuple[dt.datetime, dict, Fraction]]]]:
    """Treffer (Schlüssel, Zeit, Kennzahlen) zu Rastern gruppieren: gleicher Schlüssel, überlappender Frequenzbereich
    und Abstand innerhalb der Toleranz um den Grundabstand der Gruppe. Ab Version 0.4.0 gehört bei unbekannten Rastern
    auch ein ganzzahliger Teiler oder ein Vielfaches (bis max_teiler) dazu: Derselbe Kamm wird je nach Messung mit d,
    d/2, d/3 … erkannt. Passen mehrere Gruppen, gewinnt das Verhältnis 1, dann die kleinste Abweichung. Jeder Treffer
    behält seine Stufe m (Abstand ≈ Grundabstand · m); Grundabstand ist der Abstand der häufigsten Stufe (Median von
    Abstand / m), er wandert also nicht mit einzelnen Vielfachen (sonst reihten sich Gruppen über Ketten von
    Vielfachen aneinander).
    Frequenzbereiche unbekannter Raster gelten bis zu einer Lücke von luecke_mhz als überlappend (Version 0.7.0).
    Zuletzt werden Gruppen vereint, deren Grundabstände nach derselben Regel zusammenpassen: Eine Gruppe entsteht
    neu, wenn der erste Treffer keine bestehende Gruppe im Frequenzbereich überlappt; spätere Treffer überbrücken die
    Bereiche, ohne die Gruppen zu vereinen. Rückgabe je Gruppe: (Schlüssel, [(Zeit, Kennzahlen, Stufe)])."""
    gruppen: list[dict] = []
    for schluessel, t, e in sorted(treffer, key=lambda x: x[1]):
        mt, lk = (max_teiler, luecke_mhz) if schluessel == "unbekannt" else (1, 0.0)
        beste = None
        for g in gruppen:
            if g["schluessel"] != schluessel or e["von_mhz"] > g["bis"] + lk or e["bis_mhz"] < g["von"] - lk:
                continue
            v = _stufe(e["abstand_khz"], g["basis"], mt)
            if v and v[1] <= max(toleranz, e.get("toleranz_rel", 0.0), g["toleranz"]):
                rang = (v[0] != 1, v[1])
                if beste is None or rang < beste[0]:
                    beste = (rang, g, v[0])
        if beste is None:
            g, m = {"schluessel": schluessel, "treffer": [], "von": np.inf, "bis": -np.inf}, Fraction(1)
            _summen(g)
            gruppen.append(g)
        else:
            g, m = beste[1], beste[2]
        _anhaengen(g, t, e, m)
    vereint = True
    while vereint:
        vereint = False
        for i, a in enumerate(gruppen):
            mt, lk = (max_teiler, luecke_mhz) if a["schluessel"] == "unbekannt" else (1, 0.0)
            for b in gruppen[i + 1:]:
                if b["schluessel"] != a["schluessel"] or b["von"] > a["bis"] + lk or b["bis"] < a["von"] - lk:
                    continue
                v = _stufe(b["basis"], a["basis"], mt)
                if not v or v[1] > max(toleranz, a["toleranz"], b["toleranz"]):
                    continue
                neu = [(t, e, m * v[0]) for t, e, m in b["treffer"]]
                a["treffer"] = sorted(a["treffer"] + neu, key=lambda x: x[0])
                _aktualisiere(a)
                gruppen.remove(b)
                vereint = True
                break
            if vereint:
                break
    return [(g["schluessel"], g["treffer"]) for g in gruppen]


def _summen(g: dict) -> None:
    """Zahl je Stufe sowie sortierte Grundabstände und Toleranzen aller Treffer, Grundlage für _anhaengen."""
    g["zahl"] = Counter(m for _, _, m in g["treffer"])
    g["abstaende"] = sorted(e["abstand_khz"] / m for _, e, m in g["treffer"])
    g["toleranzen"] = sorted(e.get("toleranz_rel", 0.0) for _, e, _ in g["treffer"])


def _median_sortiert(werte: list[float]) -> float:
    n = len(werte)
    return float(werte[n // 2] if n % 2 else (werte[n // 2 - 1] + werte[n // 2]) / 2)


def _anhaengen(g: dict, t: dt.datetime, e: dict, m: Fraction) -> None:
    """Treffer aufnehmen; gleiches Ergebnis wie _aktualisiere, aber ohne alle Treffer neu auszuwerten (sonst wächst der
    Aufwand quadratisch mit dem Zeitraum). Nur wenn die häufigste Stufe wechselt, wird die Gruppe neu bestimmt."""
    g["treffer"].append((t, e, m))
    zahl = g["zahl"]
    zahl[m] += 1
    if max(zahl, key=lambda x: (zahl[x], x)) != 1:
        _aktualisiere(g)
        _summen(g)
        return
    insort(g["abstaende"], e["abstand_khz"] / m)
    insort(g["toleranzen"], e.get("toleranz_rel", 0.0))
    g["von"], g["bis"] = min(g["von"], e["von_mhz"]), max(g["bis"], e["bis_mhz"])
    g["basis"], g["toleranz"] = _median_sortiert(g["abstaende"]), _median_sortiert(g["toleranzen"])


def _aktualisiere(g: dict) -> None:
    """Frequenzbereich, Grundabstand und Toleranz einer Gruppe aus ihren Treffern neu bestimmen. Bezug ist die häufigste
    Stufe: Sie bekommt m = 1, alle Stufen werden umgerechnet. Sonst hinge der Grundabstand am ersten Treffer, und ein
    zufälliger erster Treffer (z. B. 7,67 kHz vor einem Kamm mit 76,7 kHz) verhinderte das Vereinen mit einer Gruppe,
    deren erster Treffer den richtigen Abstand hatte."""
    zahl = Counter(m for _, _, m in g["treffer"])
    m_haupt = max(zahl, key=lambda m: (zahl[m], m))
    if m_haupt != 1:
        g["treffer"] = [(t, e, m / m_haupt) for t, e, m in g["treffer"]]
    g["von"] = min(e["von_mhz"] for _, e, _ in g["treffer"])
    g["bis"] = max(e["bis_mhz"] for _, e, _ in g["treffer"])
    g["basis"] = float(np.median([e["abstand_khz"] / m for _, e, m in g["treffer"]]))
    g["toleranz"] = float(np.median([e.get("toleranz_rel", 0.0) for _, e, _ in g["treffer"]]))


def _je_messung(g: list[tuple[dt.datetime, dict, Fraction]]) -> list[tuple[dt.datetime, dict, Fraction]]:
    """Treffer einer Gruppe aus mehreren Suchfenstern zur selben Messung zu einem zusammenfassen: Abstand, Versatz,
    Stufe und Güte vom Treffer mit den meisten Zähnen; Frequenzbereich, Linien und belegte Plätze aus allen."""
    nach_zeit: dict = {}
    for t, e, m in g:
        nach_zeit.setdefault(t, []).append((e, m))
    out = []
    for t in sorted(nach_zeit):
        teile = nach_zeit[t]
        e, m = max(teile, key=lambda x: x[0]["zaehne"])
        if len(teile) > 1 and all("_linien_hz" in x for x, _ in teile):
            linien = np.array(sorted({f for x, _ in teile for f in x["_linien_hz"]}))
            d, f0 = e["abstand_khz"] * 1e3, e["versatz_khz"] * 1e3
            n = np.unique(np.round((linien - f0) / d))
            e = {**e, "von_mhz": min(x["von_mhz"] for x, _ in teile), "bis_mhz": max(x["bis_mhz"] for x, _ in teile),
                 "zaehne": len(n), "linien": int(n.max() - n.min() + 1), "_linien_hz": linien.tolist()}
        out.append((t, e, m))
    return out


def _in_zeitbereichen(g: list[tuple[dt.datetime, dict, Fraction]], schritt: dt.timedelta,
                      mindestens: int) -> tuple[list[tuple[dt.datetime, dict, Fraction]], list[list[dt.datetime]]]:
    """Hit times per time range (step 5) and the hits in these ranges: at most two missing measurements between two hits, at least
    mindestens hits of the same line shape."""
    form = {t: e.get("linienform", "schmal") for t, e, _ in g}
    bereiche = [b for b in folgen(form, 3 * schritt) if max(Counter(form[t] for t in b).values()) >= mindestens]
    zeiten = {t for b in bereiche for t in b}
    return [x for x in g if x[0] in zeiten], bereiche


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


# Step 5a: share of the usual height, visible lines per band, bands at once, measurements in a row
PAUSE_HOEHE, PAUSE_LINIEN, PAUSE_BAENDER, PAUSE_MESSUNGEN = 0.5, 3, 2, 3


def _linienhoehen(g: list[tuple[dt.datetime, dict, Fraction]], k, p: dict) -> list[dict[dt.datetime, float]]:
    """How high the known lines of the comb stand, relative to their usual height: for each amateur band with at least PAUSE_LINIEN
    visible lines the median over them per measurement, smoothed over three measurements (step 5a)."""
    baender = k.cfg.get("bands_khz") or {}
    grenzen = [(baender[b][0] * 1e3, baender[b][1] * 1e3) for b in _amateurfunk(g, baender, p["min_measurements"])]
    treffer, alle = {t for t, _, _ in g}, np.array(beobachtete_linien(g, p["min_measurements"], grenzen)) * 1e6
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


def _pausentreffer(g: list[tuple[dt.datetime, dict, Fraction]], hoehen: list[dict[dt.datetime, float]], k, gemessen: set[dt.datetime],
                   p: dict) -> set[dt.datetime]:
    """Times of the hits that do not count because the comb pauses in the amateur bands (step 5a)."""
    if len(hoehen) < PAUSE_BAENDER:
        return set()
    zeiten = sorted(gemessen)
    fehlt = np.array([sum(h.get(t, 1) < PAUSE_HOEHE for h in hoehen) >= PAUSE_BAENDER for t in zeiten], bool)
    pausen = laeufe(fehlt, zeiten, dt.timedelta(minutes=k.raster_min), PAUSE_MESSUNGEN)
    in_pause = {t for a, b in pausen for t in zeiten[a:b + 1]}
    baender = [k.cfg["bands_khz"][b] for b in _amateurfunk(g, k.cfg["bands_khz"], p["min_measurements"])]
    return {t for t, e, _ in g if t in in_pause and not any(lo <= f / 1e3 <= hi for f in e.get("_linien_hz") or [] for lo, hi in baender)}


LINIEN_HAEUFUNG_HZ = 1000.0             # Linien verschiedener Messungen gehören zusammen, solange die Lücke kleiner ist


def beobachtete_linien(g: list[tuple[dt.datetime, dict, Fraction]], min_messungen: int,
                       bereiche_hz: list[tuple[float, float]] | None = None) -> list[float]:
    """Linien des Kamms in MHz, die in mindestens min_messungen Messungen beobachtet wurden (Median je Häufung);
    bereiche_hz: nur Linien in diesen Bereichen (z. B. den betroffenen Amateurfunkbändern)."""
    werte = sorted((f, i) for i, (_, e, _) in enumerate(g) for f in e.get("_linien_hz") or []
                   if bereiche_hz is None or any(a <= f <= b for a, b in bereiche_hz))
    out, haufen = [], []
    for f, i in werte + [(np.inf, -1)]:
        if haufen and f - haufen[-1][0] > LINIEN_HAEUFUNG_HZ:
            if len({j for _, j in haufen}) >= min_messungen:
                out.append(round(float(np.median([x for x, _ in haufen])) / 1e6, 5))
            haufen = []
        haufen.append((f, i))
    return out


def bezugslinie(linien_hz: np.ndarray, abstand_hz: float, p: dict) -> dict | None:
    """Fit f = f_ref + n·d to the observed lines; f_ref is the fitted line in the middle of them (step 8).
    None if the lines do not form one fixed comb (drifting source, too few lines, chance)."""
    f = np.asarray(linien_hz, float)
    if len(f) < p["min_teeth"]:
        return None
    mitte, span = float(np.median(f)), float(f.max() - f.min())
    x, tol = f - mitte, min(LINIEN_HAEUFUNG_HZ, 0.1 * abstand_hz)
    breite = p["tolerance_spacing"] * abstand_hz
    ds = np.arange(abstand_hz - breite, abstand_hz + breite, abstand_hz ** 2 / (40 * span))
    gewicht = np.full(len(f), 1.0 / len(f))
    d = float(ds[int(np.argmax(_kohaerenz(ds, x, gewicht)))])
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
    """Known interference source whose fixed comb carries the observed lines (step 9): the one with the largest share,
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
    reference_min_fraction of the measurements), for other helpers. Runs the comb search if it has not run yet."""
    if getattr(k, "raster_kaemme", None) is None:
        pruefe(k)
    return k.raster_kaemme


def auf_kamm(f_hz, kamm: dict, p: dict = STANDARD) -> np.ndarray:
    """Which frequencies lie on an observed line of the comb? The tolerance covers double lines of two clocks, whose
    observed line is their middle and whose distance grows with the frequency; for narrow combs it shrinks with the
    spacing to keep chance hits rare."""
    f, linien = np.atleast_1d(np.asarray(f_hz, float)), np.sort(np.asarray(kamm["linien_hz"], float))
    if not linien.size:
        return np.zeros(f.size, bool)
    i = np.clip(np.searchsorted(linien, f), 1, max(1, linien.size - 1))
    naechste = np.minimum(np.abs(f - linien[i - 1]), np.abs(f - linien[np.minimum(i, linien.size - 1)]))
    return naechste <= np.minimum(p["comb_tolerance_khz"] * 1e3 + p["comb_tolerance_ppm"] * 1e-6 * f,
                                  p["comb_tolerance_fraction"] * kamm["abstand_khz"] * 1e3)


def _amateurfunk(g: list[tuple[dt.datetime, dict, Fraction]], baender_khz: dict, min_messungen: int) -> dict[str, int]:
    """Amateurfunkbänder, in denen der Kamm in mindestens min_messungen Messungen eine Linie hat: Band -> Messungen."""
    zahl: dict[str, int] = {}
    for _, e, _ in g:
        linien = np.asarray(e.get("_linien_hz") or [])
        for name, (lo, hi) in baender_khz.items():
            if ((linien >= lo * 1e3) & (linien <= hi * 1e3)).any():
                zahl[name] = zahl.get(name, 0) + 1
    return {b: n for b, n in zahl.items() if n >= min_messungen}


@helfer("raster", "0.8.1", "Linien in regelmäßigem Frequenzabstand (Kammspektrum), Abstand wird aus den Daten bestimmt",
        ("RASTERSTOERER", "RUNDFUNK_RASTER"), STANDARD)
def pruefe(k, p):
    bekannte = list(fl.aus_konfig(k.cfg).kanalraster)
    schritt = dt.timedelta(minutes=k.raster_min)
    k.raster_kaemme = gefunden = []
    gemessen = (set(k.vorhanden) if k.tageszips else {t for sp in k.spektren for t in sp.zeiten_utc}) - k.gesperrt
    if not gemessen:
        raise NichtPruefbar("keine Messungen")
    if len(gemessen) < p["min_measurements"]:
        k.nicht_geprueft["RASTERSTOERER"] = zu_wenige("Messungen", len(gemessen), p["min_measurements"])
    if not bekannte:
        k.nicht_geprueft["RUNDFUNK_RASTER"] = "keine Kanalraster in der Frequenzliste"
    treffer = _alle_treffer(k, p, bekannte)
    baender = k.cfg.get("bands_khz")
    out = []
    for schluessel, g in gruppiere(treffer, p["tolerance_spacing"], int(p.get("max_divisor") or 1),
                                   (p.get("max_gap_khz") or 0.0) / 1e3):
        # Zufall ausschließen: je Zeitbereich eines unbekannten Rasters mindestens min_measurements Treffer derselben Linienform
        mindestens = p["min_measurements"] if schluessel == "unbekannt" else 1
        g, bereiche = _in_zeitbereichen(_je_messung(g), schritt, mindestens)
        hoehen = _linienhoehen(g, k, p) if schluessel == "unbekannt" else []
        if pausen := _pausentreffer(g, hoehen, k, gemessen, p):
            g, bereiche = _in_zeitbereichen([x for x in g if x[0] not in pausen], schritt, mindestens)
        if not bereiche:
            continue
        zeiten = [t for t, _, _ in g]
        sichtbar = {t for t in gemessen if (h := [x[t] for x in hoehen if t in x]) and min(h) >= PAUSE_HOEHE}
        erkannt, spans = (_ueber_luecken(bereiche, frei, schritt) for frei in (k.gesperrt, k.gesperrt | sichtbar))
        luecken = [(b, c) for (_, b), (c, _) in zip(erkannt, erkannt[1:]) if any(x < b and c < y for x, y in spans)]
        # Stufe je Treffer (d, d/2, d/3 …): gemeldet wird die Stufe mit den meisten Treffern (bei Gleichstand die
        # mit dem größeren Abstand), alle Abstände werden auf sie umgerechnet
        zahl = Counter(m for _, _, m in g)
        m_haupt = max(zahl, key=lambda m: (zahl[m], m))
        haupt = [e for _, e, m in g if m == m_haupt]
        abstaende = [e["abstand_khz"] * float(m_haupt / m) for _, e, m in g]
        kz = {"abstand_khz": round(float(np.median(abstaende)), 3),
              "abstand_min_khz": round(float(min(abstaende)), 3), "abstand_max_khz": round(float(max(abstaende)), 3),
              "versatz_khz": round(float(np.median([e["versatz_khz"] for e in haupt])), 2),
              "zaehne_median": int(np.median([e["zaehne"] for e in haupt])),
              "anhebung_db": round(float(np.median([e["anhebung_db"] for _, e, _ in g])), 1),
              "messungen": len(zeiten), "tage": len({t.date() for t in zeiten}), "zeitbereiche": len(spans),
              "linienform": "breit" if sum(e.get("linienform") == "breit" for _, e, _ in g) > len(g) / 2 else "schmal"}
        fest = {"von_mhz": min(e["von_mhz"] for _, e, _ in g), "bis_mhz": max(e["bis_mhz"] for _, e, _ in g),       # fields of Merkmal
                "nicht_ausgewertet": zeitbereiche((t for t in k.gesperrt if any(a <= t < b for a, b in spans)), schritt, 0),
                "nicht_erkannt": luecken}
        if luecken:
            kz["messungen_nicht_erkannt"] = sum(any(a <= t < b for a, b in luecken) for t in gemessen)
        if schluessel.startswith("bekannt:"):
            out.append(mm.Merkmal("Bekanntes Raster", "info", spans=spans, kategorie="RUNDFUNK_RASTER", kennzahlen=kz, **fest,
                                  **texte.bekanntes_raster(schluessel[8:], {**fest, **kz}, spans)))
        else:
            # Version 0.4.0: Güte der Erkennung je Treffer, damit Grenzfälle in der Prüfansicht auffallen
            kz["kohaerenz_median"] = round(float(np.median([e["kohaerenz"] for e in haupt])), 3)
            kz["besetzung_median"] = round(float(np.median([e["zaehne"] / e["linien"] for e in haupt])), 2)
            kz["zufall_median"] = float(f"{np.median([e.get('zufall', 0.0) for e in haupt]):.2g}")
            kz["teiler"] = {str(m_haupt / m): n for m, n in sorted(zahl.items(), reverse=True)}
            kz["grundraster_korrigiert"] = sum(e.get("grundraster_faktor", 1) > 1 for _, e, _ in g)
            if baender:
                # Version 0.4.0: Relevanz nach den Amateurfunkbändern, in denen der Kamm Linien hat
                kz["baender"] = _amateurfunk(g, baender, p["min_measurements"])
                fest["relevant"] = bool(kz["baender"])
                fest["bereiche"] = [{"band": b, "von_mhz": max(baender[b][0] / 1e3, fest["von_mhz"]),
                                     "bis_mhz": min(baender[b][1] / 1e3, fest["bis_mhz"])}
                                    for b in sorted(kz["baender"], key=lambda b: baender[b][0])]
            if fest.get("relevant") is not False:
                # Version 0.5.0: beobachtete Linien für die Marker in den Diagrammen (in den betroffenen Bändern)
                kz["linien_mhz"] = beobachtete_linien(
                    g, p["min_measurements"], [(b["von_mhz"] * 1e6, b["bis_mhz"] * 1e6) for b in fest.get("bereiche", [])] or None)
            # Version 0.7.0: absolute Lage des Kamms und Abgleich mit bekannten Störquellen (Linien aller Bereiche)
            mindestens = max(p["min_measurements"], int(np.ceil(p["reference_min_fraction"] * len(g))))
            alle = np.array(beobachtete_linien(g, mindestens)) * 1e6
            kz.update(bezugslinie(alle, kz["abstand_khz"] * 1e3, p) or {})
            quelle = bekannte_quelle(alle, (k.cfg.get("raster") or {}).get("sources", []), p)
            if quelle:
                kz["quelle"] = quelle
            f = mm.Merkmal("Rasterstörer", "info" if fest.get("relevant") is False else "warnung", spans=spans, kategorie="RASTERSTOERER",
                           kennzahlen=kz, **fest, **texte.kamm({**fest, **kz}, spans, len(g) - zahl[m_haupt]))
            gefunden.append({**mm.kamm_verweis(f), "messungen": kz["messungen"], "linien_hz": alle})
            out.append(f)
    return out
