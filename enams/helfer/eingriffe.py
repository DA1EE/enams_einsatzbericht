"""Helfer 'eingriffe': misst die Wirkung eines protokollierten Eingriffs vor Ort auf den Rauschpegel.

Pegelvergleich (pegelvergleich): Für jeden Schaltvorgang (z. B. "Wallbox ausgeschaltet um 19:00"; ein Eintrag mit Ende hat
zwei) und jedes Band steht der Median des Rauschpegels in einem Fenster danach gegen den in einem Fenster davor. Ist die
Änderung auffällig, entsteht ein Merkmal: ein Hinweis darauf, dass das geschaltete Gerät zur Störung beiträgt.
- Jedes Band ist eine Reihe über alle Tage, die Fenster reichen deshalb auch über Mitternacht (0.5.0, bis 0.4.0 je Tag).
- Vor und nach dem Zeitpunkt bleibt ein Abstand in Höhe seiner Unsicherheit frei. Ein Fenster endet am vorigen bzw. nächsten
  Vorgang desselben Geräts, sonst höbe das Zurückschalten die Wirkung in der Rechnung auf.
- Auffällig ist eine Änderung ab threshold_db, die ohne Eingriff an höchstens max_chance_single der Zeitpunkte ebenso groß
  ist. Dafür liegen dieselben Fenster an allen Zeitpunkten, die ebenso zwischen zwei Messungen liegen (gleich viele Messungen
  je Fenster) und in deren Fenster kein Eingriff fällt. Eine feste Schwelle für alle Bänder passt nicht: Ohne Eingriff ändert
  sich der Pegel je nach Band und Standort um 0,4 bis 13 dB (12/2026).
- Die Prüfung gilt je Band. Bei zehn Bändern ist deshalb auch ohne Eingriff an etwa jedem sechsten Zeitpunkt mindestens ein
  Band auffällig (Pegelvergleich.zufall). Ein Beleg wird die Änderung erst durch Umkehr beim Zurückschalten oder Wiederholung.
Eingriffe mit eigenem Funkbetrieb sind keine Störquelle und werden nicht bewertet; ihre Sperrzeiten sind in den
Spektren maskiert und fehlen deshalb auch in den Fenstern anderer Eingriffe.

Zeitgleiche Merkmale (0.4.0, zeitbezug): Ein Störer aus einzelnen Linien ändert den Median des Pegels kaum. Statt selbst
nach Linien zu suchen, vergleicht der Helfer die Schaltzeiten mit den Zeitbereichen der Störer-Merkmale aller anderen
Helfer: Beginnt oder endet ein Merkmal höchstens eine Messung (zuzüglich Zeitunsicherheit) neben einem Eingriff, ist das
ein Hinweis. Deutlich stärker ist ein Schaltpaar (protokoll.schaltpaare), wenn dasselbe Merkmal beim ersten Vorgang endet
und beim zweiten wieder beginnt oder umgekehrt, ohne Wechsel dazwischen.
- Grenzen an Datenlücken und Sperrzeiten zählen nicht, dort endet nur die Messung.
- Zufallsprüfung: Anteil aller Messzeitpunkte, die ebenso nah an einer gleichartigen Grenze des Merkmals liegen. Ein
  Merkmal, das ständig kommt und geht, passt immer irgendwo und fällt deshalb weg (max_chance_single, für ein Paar das
  Produkt beider Anteile, max_chance_pair).
- Beginnt und endet ein Merkmal am selben Eingriff, ist es nur kurz aktiv und kein Hinweis.
Es entsteht kein neues Merkmal, sondern ein Verweis auf das vorhandene. Was kein Helfer meldet, bleibt hier unbemerkt,
ebenso Unterbrechungen, die ein Helfer überbrückt (raster: bis zwei fehlende Messungen).
"""
from __future__ import annotations
import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import Bandreihe, bandpegel, nanmedian, z
from . import NichtPruefbar, helfer

STANDARD = {"window_min": 30, "threshold_db": 1.0, "min_measurements": 2,
            "max_chance_single": 0.025, "max_chance_pair": 0.001}


def parameter_aus(cfg: dict) -> dict:
    return {**STANDARD, **{x: y for x, y in cfg.get("eingriffe", {}).items() if x in STANDARD}}


# ---------- level comparison ----------

Lage = tuple[float, float, float, float]        # two windows [a, b) and [c, d) around a time, relative to it (s)


@dataclass(frozen=True)
class Vorgang:
    """One switching operation; an entry with an end has two."""
    eingriff: object                            # protokoll.Eingriff
    art: str                                    # "Schalten" or "Rückschalten" (end of an entry)
    zeit: dt.datetime
    unsicher: float                             # uncertainty of the time (s)
    lage: Lage                                  # windows before and after the operation


@dataclass(frozen=True)
class Vergleich:
    """Level of one band before and after an operation, and how often it changes that much without an intervention."""
    vorgang: Vorgang
    reihe: Bandreihe
    vorher_db: float
    nachher_db: float
    messungen: tuple[int, int]                  # before, after
    so_stark: int                               # times without an intervention at which the change is at least as large …
    zeitpunkte: int                             # … out of this number
    auffaellig: bool


@dataclass(frozen=True)
class Pegelvergleich:
    vergleiche: list[Vergleich]                 # every operation in every band where both windows hold enough measurements
    nachweisgrenze_db: dict[str, float]         # per band: smallest change (in 0.1 dB) that stands out at an exact time
    zufall: float                               # share of the times without an intervention at which any band stands out
    parameter: dict                             # used for all this (STANDARD)

    @property
    def messbar(self) -> set[str]:
        """Letters of the interventions that could be measured in at least one band."""
        return {v.vorgang.eingriff.buchstabe for v in self.vergleiche}


def _vorgaenge(eingriffe: list, fenster: float) -> list[Vorgang]:
    """Switching operations except own radio operation, each with its windows."""
    from ..protokoll import geraet_schluessel
    liste = [(e, art, t, 60.0 * (e.unsicherheit_min or 0)) for e in eingriffe if not e.funkbetrieb
             for art, t in (("Schalten", e.beginn_utc), ("Rückschalten", e.ende_utc)) if t is not None]
    out = []
    for e, art, t, u in liste:
        gleiche = [((x - t).total_seconds(), ux) for f, _, x, ux in liste if geraet_schluessel(f) == geraet_schluessel(e)]
        vorige = max((x + ux for x, ux in gleiche if x < 0), default=-np.inf)
        naechste = min((x - ux for x, ux in gleiche if x > 0), default=np.inf)
        out.append(Vorgang(e, art, t, u, (max(-u - fenster, vorige), -u, u, min(u + fenster, naechste))))
    return out


def _median(ts: np.ndarray, pegel: np.ndarray, von: np.ndarray, bis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Median and number of the measurements in each window [von, bis); ts ascending, pegel without NaN."""
    i, j = np.searchsorted(ts, von), np.searchsorted(ts, bis)
    n = np.maximum(j - i, 0)
    spalten = i[:, None] + np.arange(n.max(initial=0))                   # one row per window, short ones filled up with NaN
    return nanmedian(np.where(spalten < j[:, None], pegel[np.minimum(spalten, ts.size - 1)], np.nan), 1), n


def _messen(ts: np.ndarray, pegel: np.ndarray, t: np.ndarray, lage: Lage, mindestens: int) -> np.ndarray:
    """One column per time t: time, level before and after, number of measurements before and after. Times without enough
    measurements in both windows are left out."""
    (vorher, n1), (nachher, n2) = _median(ts, pegel, t + lage[0], t + lage[1]), _median(ts, pegel, t + lage[2], t + lage[3])
    return np.array([t, vorher, nachher, n1, n2])[:, np.minimum(n1, n2) >= mindestens]


def _ohne_eingriff(ts: np.ndarray, pegel: np.ndarray, vorgaenge: list[Vorgang], lage: Lage, versatz: float,
                   mindestens: int) -> tuple[np.ndarray, np.ndarray]:
    """Times from the beginning to the end of whose windows no operation can have taken place, and the change of the level
    there. versatz: distance of these times from the measurement before (s); it decides which measurements a window holds."""
    t = ts + versatz
    for v in vorgaenge:
        s = v.zeit.timestamp()
        t = t[(t + lage[3] <= s - v.unsicher) | (t + lage[0] >= s + v.unsicher)]
    t, vorher, nachher, *_ = _messen(ts, pegel, t, lage, mindestens)
    return t, np.abs(nachher - vorher)


def pegelvergleich(k, **parameter) -> Pegelvergleich:
    """Level before and after every operation in every band, judged by the changes at the times without an intervention."""
    p = {**parameter_aus(k.cfg), **parameter}
    fenster, mindestens, anteil = 60.0 * p["window_min"], p["min_measurements"], p["max_chance_single"]
    vorgaenge = _vorgaenge(k.eingriffe, fenster)
    genau = (-fenster, 0.0, 0.0, fenster)                                # windows if the time is known exactly
    vergleiche, grenzen, geprueft, zufaellig = [], {}, set(), set()
    for r in bandpegel(k.spektren, k.cfg) if vorgaenge else []:
        gueltig = ~np.isnan(r.pegel)
        ts, pegel = np.array([t.timestamp() for t in r.zeiten])[gueltig], r.pegel[gueltig]
        for v in vorgaenge:
            s = v.zeit.timestamp()
            for _, vorher, nachher, n1, n2 in _messen(ts, pegel, np.array([s]), v.lage, mindestens).T:       # one or none
                versatz = s - ts[np.searchsorted(ts, s, "right") - 1]
                _, aenderungen = _ohne_eingriff(ts, pegel, vorgaenge, v.lage, versatz, mindestens)
                if aenderungen.size:
                    d = abs(nachher - vorher)
                    so_stark = int((aenderungen >= d - 1e-9).sum())
                    vergleiche.append(Vergleich(v, r, vorher, nachher, (int(n1), int(n2)), so_stark, aenderungen.size,
                                                bool(d >= p["threshold_db"] and so_stark <= anteil * aenderungen.size)))
        t, d = _ohne_eingriff(ts, pegel, vorgaenge, genau, 0.0, mindestens)
        if d.size:
            zu_haeufig = np.sort(d)[::-1][min(int(anteil * d.size), d.size - 1)]      # largest change that does not stand out
            zehntel = max(np.floor(10 * zu_haeufig + 1e-6) + 1, np.ceil(10 * p["threshold_db"] - 1e-6))   # next one above it
            grenzen[r.name] = float(zehntel) / 10
            geprueft |= set(t)
            zufaellig |= set(t[(d > zu_haeufig) & (d >= p["threshold_db"])])
    return Pegelvergleich(vergleiche, grenzen, len(zufaellig) / max(len(geprueft), 1), p)


@helfer("eingriffe", "0.5.1", "Pegel vor und nach jedem protokollierten Eingriff je Band, verglichen mit den Änderungen ohne "
        "Eingriff, dazu Störer-Merkmale, die zeitgleich beginnen oder enden", ("EINGRIFF_WIRKUNG",))
def pruefe(k, **parameter):
    if all(e.funkbetrieb for e in k.eingriffe):
        raise NichtPruefbar("keine Eingriffe außer eigenem Funkbetrieb protokolliert")
    vergleiche = pegelvergleich(k, **parameter).vergleiche
    if not vergleiche:
        raise NichtPruefbar("zu wenige Messungen vor und nach den Eingriffen")
    out = []
    for v in vergleiche:
        if not v.auffaellig:
            continue
        e, t, d = v.vorgang.eingriff, v.vorgang.zeit, v.nachher_db - v.vorher_db
        out.append(mm.Merkmal(
            "Wirkung Eingriff", "info",
            f"Eingriff {e.buchstabe} ({e.geraet} {e.art}, {v.vorgang.art}): Rauschpegel {v.reihe.name} "
            f"{'sinkt' if d < 0 else 'steigt'} um {z(abs(d))} dB; ohne Eingriff ändert er sich an {v.so_stark} von "
            f"{v.zeitpunkte} Zeitpunkten so stark",
            [tuple(t + dt.timedelta(seconds=v.vorgang.lage[i]) for i in (0, 3))], kategorie="EINGRIFF_WIRKUNG",
            kennzahlen={"eingriff": e.buchstabe, "schaltvorgang": v.vorgang.art, "differenz_db": round(d, 1),
                        "vorher_db": round(v.vorher_db, 1), "nachher_db": round(v.nachher_db, 1),
                        "messungen_vorher": v.messungen[0], "messungen_nachher": v.messungen[1],
                        "zufall": float(f"{v.so_stark / v.zeitpunkte:.2g}"), "vergleichszeitpunkte": v.zeitpunkte,
                        **v.reihe.kennzahlen}))
    return out


# ---------- findings that begin or end at the same time ----------

def _grenzen(f: mm.Merkmal, gueltig: set, schritt: dt.timedelta) -> dict[str, np.ndarray]:
    """Beginn and end times (s) of a finding that are real changes: measured and not blocked on both sides."""
    def echt(t):
        return t in gueltig and t - schritt in gueltig
    return {"beginnt": np.array(sorted(a.timestamp() for a, _ in f.spans if echt(a))),
            "endet": np.array(sorted(b.timestamp() for _, b in f.spans if echt(b)))}


def _nah(grenzen: np.ndarray, zeiten: np.ndarray, toleranz: float) -> np.ndarray:
    """For each time: is there a boundary within the tolerance?"""
    if not grenzen.size:
        return np.zeros(zeiten.size, bool)
    return np.abs(zeiten[:, None] - grenzen[None, :]).min(axis=1) <= toleranz


def zeitbezug(eingriffe: list, merkmale: list[mm.Merkmal], gueltig: set[dt.datetime], raster_min: int, cfg: dict,
              ist_stoerer: Callable[[mm.Merkmal], bool]) -> dict[str, list[dict]]:
    """Per intervention (letter): numbered interference findings that begin or end at the same time, strongest first.
    gueltig: measurement times without own radio operation. Entries: nr, typ, wechsel (beginnt | endet), paar (letters
    of the switching pair or None), zufall (probability of a chance coincidence)."""
    from ..protokoll import schaltpaare
    p = parameter_aus(cfg)
    schritt = dt.timedelta(minutes=raster_min)
    zeiten = np.array(sorted(t.timestamp() for t in gueltig))
    # single switching operations; an entry with an end is a pair of its own
    vorgaenge = [e for e in eingriffe if not getattr(e, "funkbetrieb", False)]
    out: dict[str, list[dict]] = {e.buchstabe: [] for e in vorgaenge}
    if not zeiten.size:
        return out
    paare = [(a.buchstabe, a.beginn_utc, a, b.buchstabe, b.beginn_utc, b) for a, b in schaltpaare(vorgaenge)] \
        + [(e.buchstabe, e.beginn_utc, e, e.buchstabe, e.ende_utc, e) for e in vorgaenge if e.ende_utc]

    def toleranz(e) -> float:
        return (raster_min + (getattr(e, "unsicherheit_min", None) or 0)) * 60.0

    for f in merkmale:
        if not ist_stoerer(f):
            continue
        g = _grenzen(f, gueltig, schritt)
        if not g["beginnt"].size and not g["endet"].size:
            continue
        alle = np.concatenate([g["beginnt"], g["endet"]])

        def treffer(t: dt.datetime, e, wechsel: str) -> tuple[bool, float]:
            tol = toleranz(e)
            return (bool(_nah(g[wechsel], np.array([t.timestamp()]), tol)[0]),
                    float(_nah(g[wechsel], zeiten, tol).mean()))
        erledigt = set()
        for ka, ta, a, kb, tb, b in paare:
            innen = (alle > ta.timestamp() + toleranz(a)) & (alle < tb.timestamp() - toleranz(b))
            if innen.any() or tb - ta < schritt:
                continue
            for w1, w2 in (("endet", "beginnt"), ("beginnt", "endet")):
                (ok1, p1), (ok2, p2) = treffer(ta, a, w1), treffer(tb, b, w2)
                if ok1 and ok2 and p1 * p2 <= p["max_chance_pair"]:
                    kennung = ka if ka == kb else f"{ka}–{kb}"
                    for k, w in dict.fromkeys(((ka, w1), (kb, w2))):
                        out[k].append({"nr": f.nr, "typ": f.typ, "wechsel": w, "paar": kennung, "zufall": float(f"{p1 * p2:.2g}")})
                    erledigt |= {ka, kb}
                    break
        for e in vorgaenge:
            if e.buchstabe in erledigt:
                continue
            passend = {w: treffer(e.beginn_utc, e, w) for w in ("beginnt", "endet")}
            if passend["beginnt"][0] and passend["endet"][0]:              # only briefly active around the switching time
                continue
            for w, (ok, zufall) in passend.items():
                if ok and zufall <= p["max_chance_single"]:
                    out[e.buchstabe].append({"nr": f.nr, "typ": f.typ, "wechsel": w, "paar": None, "zufall": float(f"{zufall:.2g}")})
    return {k: sorted(v, key=lambda x: (x["paar"] is None, x["zufall"], x["nr"])) for k, v in out.items()}
