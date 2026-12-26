"""Helfer 'streuung': Schwankung des Pegels zwischen aufeinanderfolgenden Messungen (Muster M8, Funktion F9).

Je Band und Tag die Kurzzeitstreuung: MAD der Differenzen aufeinanderfolgender Messungen (Abstand höchstens 1,5
Messschritte) geteilt durch √2. Ein einzelner Schaltvorgang trägt nur zwei Differenzen bei und ändert den Wert kaum;
eine Impuls- oder Lastquelle (Motor, Dimmer, Plasma-TV, Funken) lässt ihn deutlich steigen. Bezug ist der Median der
Tageswerte des Zeitraums. Ein Tag fällt auf, wenn seine Streuung mindestens factor-mal so hoch und mindestens min_db
ist. Auffällige Bänder desselben Tages ergeben ein Merkmal.
Gleiche Uhrzeiten (ab 0.3.0): Die Streuung hängt von der Uhrzeit ab. Für den Bezug zählt deshalb an jedem Tag nur, was
zu den Uhrzeiten gemessen wurde, zu denen auch der geprüfte Tag Messungen hat. Nötig sind min_days Tage (der geprüfte
eingeschlossen) mit je mindestens min_pairs Differenzen zu diesen Uhrzeiten. Bis 0.2.1 wurde ein Tag, an dem z. B. nur
der Abend gemessen ist, mit ganzen Tagen verglichen. Für einen Tag ohne Lücken ist der Bezug unverändert.
Tagesabschnitte (ab 0.3.0): Unruhe von wenigen Stunden ändert den Wert des ganzen Tages kaum. Zusätzlich werden deshalb
Abschnitte von section_hours Stunden geprüft (0 = aus), die in Schritten von einem Viertel ihrer Länge beginnen und auch
über Mitternacht reichen, ebenfalls gegen dieselben Uhrzeiten der anderen Tage. Ihre Streuung schwankt von Natur aus
stärker als die ganzer Tage, darum gilt für sie section_factor statt factor. Abschnitte, die einen Tag berühren, der
schon als Ganzes auffällt, entfallen. Überlappende auffällige Abschnitte eines Bandes ergeben ein Merkmal.
Zeitbereich: für Tage (ab 0.2.0) von der ersten bis zur letzten Messung des Tages, die in die Kennzahl eingeht, plus
einen Messschritt; an einem vollständigen Tag 00:00–24:00 UTC. Bis 0.1.1 immer der ganze UTC-Tag, auch wenn ein Teil des
Tages ohne Messungen war. Für Abschnitte der Teil, in dem die großen Differenzen am deutlichsten überwiegen; groß heißt:
über dem geometrischen Mittel aus typischer und gemessener Streuung. Beginn und Ende sind damit Schätzwerte.
Nächtliche Unruhe (ab 0.3.0): Auf Bändern bis 10 MHz kommt bei Dunkelheit auch Rauschen aus großer Entfernung an, etwa von
fernen Gewittern. Unruhe, die dort fast nur bei Dunkelheit auftritt, zählt deshalb nicht als Störer (Kennzahl relevant =
False): eigenes Merkmal, kein Störbild, im Bericht nur im Anhang. Bedingung: Höchstens ein Viertel der Differenzen stammt
aus der Zeit mit der Sonne über dem Horizont, oder dort überwiegen die kleinen. Das zweite trifft einen ganzen Wintertag,
der allein wegen seiner Nachtstunden auffällt. Eine Quelle vor Ort, die nur nachts läuft, ist davon nicht zu unterscheiden.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass
from typing import NamedTuple
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from .. import merkmale as mm
from ..referenz import sonnenhoehe
from ..zeitreihen import UTC, Bandreihe, bandpegel, folgt, mad, slot, z
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"factor": 2.5, "min_db": 1.0, "min_days": 3, "min_pairs": 36, "section_hours": 8, "section_factor": 3.0}
RAUMWELLE_BIS_HZ = 10e6           # up to here the ionosphere carries noise from far away at night (no absorption as by day)


class Abschnitt(NamedTuple):
    """Part of the time axis (days × times of day) with its scatter and the typical one at the same times of the other days."""
    von: int                      # position of its first difference
    streuung: float               # dB
    typisch: float                # dB, median over the comparable days
    vergleichstage: int           # days with enough differences at these times, including the day itself


@dataclass
class Zeitwert:
    """Short-term scatter in a time range with its reference; both only use the times of day measured in this range."""
    beginn: dt.datetime           # first measurement
    ende: dt.datetime             # end (exclusive)
    streuung: float
    typisch: float
    vergleichstage: int

    @property
    def tag(self) -> dt.date:
        return self.beginn.date()


def differenzen(zeiten: list[dt.datetime], pegel: np.ndarray, raster_min: int) -> tuple[np.ndarray, np.ndarray]:
    """Differences of consecutive measurements as matrix calendar days × times of day (NaN = none) and, in the same places,
    the index of the later one of the two measurements."""
    form = (zeiten[-1].date() - zeiten[0].date()).days + 1, (24 * 60 - 1) // raster_min + 1
    diff, spaeter = np.full(form, np.nan), np.zeros(form, int)
    for i in range(1, len(zeiten)):
        delta = pegel[i] - pegel[i - 1]
        if folgt(zeiten[i - 1], zeiten[i], dt.timedelta(minutes=raster_min)) and not np.isnan(delta):
            stelle = (zeiten[i].date() - zeiten[0].date()).days, slot(zeiten[i], raster_min)
            diff[stelle], spaeter[stelle] = delta, i
    return diff, spaeter


def abschnitte(diff: np.ndarray, laenge: int, versatz: int, min_paare: int) -> list[Abschnitt]:
    """All sections of the given length with at least min_paare differences; the first one of a day starts at 00:00, the next
    ones every versatz positions. Whole days are sections of the length of a day."""
    if laenge < min_paare:
        return []
    je_tag, out = diff.shape[1], []
    achse = np.append(diff.ravel(), np.full(laenge, np.nan))                     # days one after the other: sections may cross midnight
    for a in range(0, je_tag, versatz):
        zeilen = sliding_window_view(achse, laenge)[a:diff.size:je_tag]          # days × times of day of this section
        gemessen, gleiche_luecken = ~np.isnan(zeilen), {}
        for n, da in enumerate(gemessen):
            if da.sum() >= min_paare:
                gleiche_luecken.setdefault(da.tobytes(), []).append(n)           # these days share their reference
        for tage in gleiche_luecken.values():
            vergleich = zeilen[:, gemessen[tage[0]]]                             # all days, but only at the times of these days
            genug = (~np.isnan(vergleich)).sum(axis=1) >= min_paare
            werte = mad(vergleich, 1) / np.sqrt(2)
            typisch, anzahl = float(np.median(werte[genug])), int(genug.sum())
            out += [Abschnitt(n * je_tag + a, float(werte[n]), typisch, anzahl) for n in tage]
    return sorted(out)


def einzelwerte(diff: np.ndarray) -> np.ndarray:
    """Scatter that each single difference stands for; the median over a time range is the scatter in it."""
    return 1.4826 / np.sqrt(2) * np.abs(diff)


def _gross_ab(streuung: float, typisch: float) -> float:
    """Single differences above the geometric mean of measured and typical scatter count as large."""
    return float(np.sqrt(typisch * streuung))


def _tagesabschnitte(diff: np.ndarray, raster_min: int, p: dict) -> tuple[int, list[Abschnitt]]:
    laenge = round(p["section_hours"] * 60 / raster_min)
    return laenge, abschnitte(diff, laenge, max(1, laenge // 4), p["min_pairs"])


def vergleichstage(zeiten: list[dt.datetime], pegel: np.ndarray, raster_min: int, p: dict) -> int:
    """Largest number of comparable days of any day or section; below min_days nothing can stand out."""
    diff, _ = differenzen(zeiten, pegel, raster_min)
    alle = abschnitte(diff, diff.shape[1], diff.shape[1], p["min_pairs"]) + _tagesabschnitte(diff, raster_min, p)[1]
    return max((a.vergleichstage for a in alle), default=0)


def tageswerte(zeiten: list[dt.datetime], pegel: np.ndarray, raster_min: int, min_paare: int) -> list[Zeitwert]:
    """Scatter and reference of every day with at least min_paare differences of consecutive measurements."""
    diff, spaeter = differenzen(zeiten, pegel, raster_min)
    je_tag, out = diff.shape[1], []
    for a in abschnitte(diff, je_tag, je_tag, min_paare):
        n = a.von // je_tag
        erste, letzte = spaeter[n, ~np.isnan(diff[n])][[0, -1]]
        tag = zeiten[erste].date()
        beginn = zeiten[erste - 1] if zeiten[erste - 1].date() == tag else zeiten[erste]         # not the one before midnight
        mitternacht = dt.datetime.combine(tag, dt.time(), UTC) + dt.timedelta(days=1)
        ende = min(zeiten[letzte] + dt.timedelta(minutes=raster_min), mitternacht)
        out.append(Zeitwert(beginn, ende, a.streuung, a.typisch, a.vergleichstage))
    return out


def kern(werte: np.ndarray, schwelle: float) -> tuple[int, int]:
    """First and last position of the part in which values above the threshold outnumber the others the most (maximum
    subarray; it begins and ends with a value above the threshold). NaN does not count."""
    summe = np.append(0, np.cumsum(np.select([np.isnan(werte), werte > schwelle], [0, 1], -1)))
    ende = int(np.argmax(summe - np.minimum.accumulate(summe)))
    return ende - int(np.argmin(summe[ende::-1])), ende - 1


def _faellt_auf(w: Abschnitt | Zeitwert, faktor: float, p: dict) -> bool:
    return w.vergleichstage >= p["min_days"] and w.streuung >= max(p["min_db"], faktor * w.typisch)


def unruhige_zeiten(zeiten: list[dt.datetime], pegel: np.ndarray, raster_min: int, p: dict, ohne: set[dt.date]) -> list[Zeitwert]:
    """Overlapping conspicuous sections joined to one time range each, with its real begin and end. Sections that touch one of
    the days in ohne (conspicuous as a whole) are left out."""
    diff, spaeter = differenzen(zeiten, pegel, raster_min)
    laenge, teile = _tagesabschnitte(diff, raster_min, p)
    belegt = {(d - zeiten[0].date()).days for d in ohne}
    gruppen: list[list[Abschnitt]] = []
    for a in teile:
        tage = range(a.von // diff.shape[1], (a.von + laenge - 1) // diff.shape[1] + 1)
        if not _faellt_auf(a, p["section_factor"], p) or not belegt.isdisjoint(tage):
            continue
        if gruppen and a.von < gruppen[-1][-1].von + laenge:
            gruppen[-1].append(a)
        else:
            gruppen.append([a])
    einzeln, spaeter = np.append(einzelwerte(diff), np.nan), spaeter.ravel()     # NaN after the last and (index -1) before the first
    out = []
    for g in gruppen:
        typisch = float(np.median([a.typisch for a in g]))
        gross = _gross_ab(max(a.streuung for a in g), typisch)
        i, j = (g[0].von + x for x in kern(einzeln[g[0].von:g[-1].von + laenge], gross))
        # next to a gap the measurement at its edge belongs to the range, otherwise the large difference is the limit
        beginn = zeiten[spaeter[i] - 1] if np.isnan(einzeln[i - 1]) else zeiten[spaeter[i]]
        ende = zeiten[spaeter[j]] + dt.timedelta(minutes=raster_min) if np.isnan(einzeln[j + 1]) else zeiten[spaeter[j]]
        out.append(Zeitwert(beginn, ende, float(np.nanmedian(einzeln[i:j + 1])), typisch, min(a.vergleichstage for a in g)))
    return out


def _band(r: Bandreihe, w: Zeitwert) -> dict:
    return {**r.kennzahlen, "streuung_db": round(w.streuung, 2), "typisch_db": round(w.typisch, 2)}


def nur_nachts(r: Bandreihe, w: Zeitwert, raster_min: int, standort: dict | None) -> bool:
    """Is the band restless almost only in the dark, and one that carries noise from far away then? At most a quarter of the
    differences comes from daylight, or most of those are small: a whole winter day can stand out just because of its nights."""
    if not standort or r.hi_hz > RAUMWELLE_BIS_HZ:
        return False
    diff, spaeter = differenzen(r.zeiten, r.pegel, raster_min)
    da = ~np.isnan(diff)
    im_bereich = [(r.zeiten[i], x) for i, x in zip(spaeter[da], einzelwerte(diff[da])) if w.beginn <= r.zeiten[i] < w.ende]
    hell = [x for t, x in im_bereich if sonnenhoehe(t, standort["lat"], standort["lon"]) > 0]
    return 4 * len(hell) <= len(im_bereich) or bool(np.median(hell) <= _gross_ab(w.streuung, w.typisch))


def _merkmal(wann: str, zeitbereich: tuple[dt.datetime, dt.datetime], baender: list[dict], gleiche_uhrzeiten: bool,
             nachts: bool) -> mm.Merkmal:
    """gleiche_uhrzeiten: mention that only the same times of the other days were compared. nachts: restless almost only in the
    dark (nur_nachts), therefore not rated as a source."""
    liste = [f"{b['band']} {z(b['streuung_db'])} dB statt {z(b['typisch_db'])} dB" for b in baender]
    bezug, zu = ("; Vergleich mit denselben Uhrzeiten anderer Tage", " zu denselben Uhrzeiten") if gleiche_uhrzeiten else ("", "")
    ursachen = ["Impuls- oder Lastquelle?"]
    if nachts:
        ursachen.append(f"Nachts sind auf {'diesem Band' if len(baender) == 1 else 'diesen Bändern'} auch natürliche Ursachen "
                        "möglich, etwa ferne Gewitter; deshalb nicht als Störer gewertet")
    return mm.Merkmal("Erhöhte Streuung", "info",
                      f"Pegel schwankt {wann} stark von Messung zu Messung ({', '.join(liste)}{bezug}) – {' '.join(ursachen)}",
                      [zeitbereich], kategorie="ERHOEHTE_STREUUNG",
                      kennzahlen={"bereiche": baender, "von_mhz": baender[0]["von_mhz"],
                                  "bis_mhz": max(b["bis_mhz"] for b in baender), **({"relevant": False} if nachts else {})},
                      gliederung=[mm.punkt(f"Pegel schwankt stark von Messung zu Messung (Streuung statt typisch{zu}):", *liste),
                                  *(mm.punkt(u) for u in ursachen)])


@helfer("streuung", "0.3.2", "Kurzzeitstreuung des Pegels je Band, ganze Tage und Tagesabschnitte, gegen den Median derselben "
        "Uhrzeiten im Zeitraum", ("ERHOEHTE_STREUUNG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("streuung", {}).items() if x in STANDARD}, **parameter}
    je_tag: dict[tuple[dt.date, bool], list[tuple[dict, Zeitwert]]] = {}         # je Tag: auffällige Bänder (nur nachts: eigens)
    teile, reihen = [], bandpegel(k.spektren, k.cfg)
    for r in reihen:
        ganze = [w for w in tageswerte(r.zeiten, r.pegel, k.raster_min, p["min_pairs"]) if _faellt_auf(w, p["factor"], p)]
        for w in ganze:
            je_tag.setdefault((w.tag, nur_nachts(r, w, k.raster_min, k.standort)), []).append((_band(r, w), w))
        for w in unruhige_zeiten(r.zeiten, r.pegel, k.raster_min, p, {w.tag for w in ganze}):
            wann = (f"am {w.beginn:%d.%m.} etwa von {w.beginn:%H:%M} bis {w.ende:%H:%M} UTC" if w.beginn.date() == w.ende.date()
                    else f"etwa vom {w.beginn:%d.%m. %H:%M} bis {w.ende:%d.%m. %H:%M} UTC")
            teile.append(_merkmal(wann, (w.beginn, w.ende), [_band(r, w)], True, nur_nachts(r, w, k.raster_min, k.standort)))
    if not je_tag and not teile:
        tage = max((vergleichstage(r.zeiten, r.pegel, k.raster_min, p) for r in reihen), default=0)
        if tage < p["min_days"]:
            raise NichtPruefbar(zu_wenige("Tage mit genug Messwerten zu denselben Uhrzeiten", tage, p["min_days"]))
    out = []
    for (d, nachts), eintraege in sorted(je_tag.items()):
        baender = sorted((b for b, _ in eintraege), key=lambda b: b["von_mhz"])
        tag0 = dt.datetime.combine(d, dt.time(), UTC)
        tag1 = tag0 + dt.timedelta(days=1)
        start, ende = min(w.beginn for _, w in eintraege), max(w.ende for _, w in eintraege)
        teil = "" if (start, ende) == (tag0, tag1) else \
            f" (Messungen {start:%H:%M}–{'24:00' if ende == tag1 else f'{ende:%H:%M}'} UTC)"
        out.append(_merkmal(f"am {d:%d.%m.}{teil}{' nachts' if nachts else ''}", (start, ende), baender, bool(teil), nachts))
    return out + teile
