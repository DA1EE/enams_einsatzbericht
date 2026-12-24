"""Helfer 'eingriffe': misst die Wirkung eines protokollierten Eingriffs vor Ort auf den Rauschpegel.

Für jeden Eingriff (z. B. "Wallbox ausgeschaltet um 19:00") und jeden untersuchten Frequenzbereich:
Median des Pegels über alle Bins in den Messungen eines Fensters vor dem Schaltzeitpunkt gegen das
Fenster danach. Bei Eingriffen mit Ende wird zusätzlich das Wiedereinschalten bewertet.
Ändert sich der Pegel um mehr als die Schwelle, entsteht ein Merkmal: Hinweis darauf, dass das
geschaltete Gerät zur Störung beiträgt (oder nicht, wenn sich nichts ändert).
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
import numpy as np
from .. import merkmale as mm
from . import helfer

STANDARD = {"window_min": 30, "threshold_db": 3.0, "min_measurements": 2,
            "max_chance_single": 0.025, "max_chance_pair": 0.001}


def _median(sp, von, bis):
    """Median des Pegels und Zahl der Messungen mit Pegel (maskierte Messungen zählen nicht)."""
    j = [i for i, t in enumerate(sp.zeiten_utc) if von <= t < bis and np.isfinite(sp.werte_dbuvm[:, i]).any()]
    return (float(np.nanmedian(sp.werte_dbuvm[:, j])), len(j)) if j else (np.nan, 0)


@helfer("eingriffe", "0.4.0", "Pegel vor und nach jedem protokollierten Eingriff je Frequenzbereich, dazu Störer-Merkmale, "
        "die zeitgleich beginnen oder enden", ("EINGRIFF_WIRKUNG",))
def pruefe(k, **parameter):
    p = {**STANDARD, **k.cfg.get("eingriffe", {}), **parameter}
    w = dt.timedelta(minutes=p["window_min"])
    out = []
    for e in getattr(k, "eingriffe", []):
        if getattr(e, "funkbetrieb", False):
            continue
        zeitpunkte = [("Schalten", e.beginn_utc)] + ([("Rückschalten", e.ende_utc)] if e.ende_utc else [])
        for was, t in zeitpunkte:
            for sp in k.spektren:
                vor, n1 = _median(sp, t - w, t)
                nach, n2 = _median(sp, t, t + w)
                if min(n1, n2) < p["min_measurements"] or np.isnan(vor) or np.isnan(nach):
                    continue
                d = nach - vor
                if abs(d) >= p["threshold_db"]:
                    bereich = f"{sp.frequenzen_hz[0] / 1e6:.2f}–{sp.frequenzen_hz[-1] / 1e6:.2f} MHz".replace(".", ",")
                    betrag = f"{abs(d):.1f}".replace(".", ",")          # nur die Zahl, nicht den Gerätenamen
                    out.append(mm.Merkmal("Wirkung Eingriff", "info",
                                          f"Eingriff {e.buchstabe} ({e.geraet} {e.art}, {was}): Rauschpegel {bereich} "
                                          f"{'sinkt' if d < 0 else 'steigt'} um {betrag} dB",
                                          [(t - w, t + w)], kategorie="EINGRIFF_WIRKUNG",
                                          kennzahlen={"eingriff": e.buchstabe, "schaltvorgang": was, "differenz_db": round(d, 1),
                                                      "vorher_db": round(vor, 1), "nachher_db": round(nach, 1),
                                                      "messungen_vorher": n1, "messungen_nachher": n2,
                                                      "von_mhz": round(sp.frequenzen_hz[0] / 1e6, 3), "bis_mhz": round(sp.frequenzen_hz[-1] / 1e6, 3)}))
    return out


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
    p = {**STANDARD, **cfg.get("eingriffe", {})}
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
        if f.kategorie == "EINGRIFF_WIRKUNG" or not ist_stoerer(f):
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
