"""Helfer 'eingriffe': prüft, ob ein protokollierter Eingriff vor Ort den Rauschpegel oder einen Störer ändert.

Umkehrtest (umkehrtest, ab 0.6.0): Der Rauschpegel ändert sich auch ohne Eingriff ständig, eine einzelne Änderung belegt
deshalb nichts. Geprüft wird jeder Eingriff zusammen mit seinem Gegenvorgang (protokoll.schaltpaare; ein Eintrag mit Ende ist
selbst ein Paar): Der Pegel muss sich beim ersten Vorgang ändern und beim zweiten umkehren.
- Grundlage ist die Übersicht: der ganze Messbereich in Blöcken zu etwa 30 kHz, je Messung der Median eines Blocks
  (Rauschboden). Eine Störung, die nur neben den Bändern liegt, fällt so ebenfalls auf.
- Pegel vor und nach einem Vorgang: Median der nächsten Messungen, bis zu max_measurements. Liegen zwischen den Vorgängen nur
  wenige, sind es auf allen Seiten entsprechend weniger. Die Zeitunsicherheit bleibt davor und danach frei.
- Ein Block zählt, wenn beide Änderungen mindestens threshold_db betragen und zum Schalten passen: Beim Ausschalten sinkt der
  Pegel, beim Einschalten steigt er. Sagt die Art nichts über den Schaltzustand (z. B. umgesteckt), gilt die häufigere Richtung.
- Maßstab sind dieselben Uhrzeiten an den anderen Tagen des Zeitraums, soweit dort kein Eingriff in die Fenster fällt. Belegt
  ist die Wirkung ab min_blocks Blöcken, wenn es mindestens min_ratio-mal so viele sind wie an jedem dieser Tage. Bei weniger
  als min_days Vergleichstagen bleibt der Eingriff ungeprüft, ebenso ohne Gegenvorgang am selben Tag.
- Zufällig, ohne Eingriff, gelingt das 2 bis 3 % der Paare (Architektur 7j).
Je belegtem Paar entsteht ein Merkmal. Eingriffe mit eigenem Funkbetrieb sind keine Störquelle und werden nicht bewertet; ihre
Sperrzeiten sind in den Daten maskiert und gelten hier als fehlende Messungen.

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
from dataclasses import dataclass, field
import numpy as np
from .. import merkmale as mm, texte
from ..zeitreihen import bandname, bereiche_zusammenfuehren, folgen
from . import NichtPruefbar, helfer, parameter

STANDARD = {"threshold_db": 2.5, "max_measurements": 3, "min_blocks": 15, "min_ratio": 2.0, "min_days": 3,
            "max_chance_single": 0.025, "max_chance_pair": 0.001}
TAG_S = 86400.0
MAX_LUECKE = 2                                               # blocks between two counted ones that a frequency range bridges
RICHTUNG = {"ausgeschaltet": (-1,), "eingeschaltet": (1,)}   # expected sign of the first change, others: both are possible


def _paare(eingriffe: list) -> list[tuple]:
    """Interventions with their counter-operation in the order of time (first entry, its time, second entry, its time), without own
    radio operation. An entry with an end is a pair of its own."""
    from ..protokoll import schaltpaare
    eigene = [e for e in eingriffe if not e.funkbetrieb]
    return sorted([(a, a.beginn_utc, b, b.beginn_utc) for a, b in schaltpaare(eigene)]
                  + [(e, e.beginn_utc, e, e.ende_utc) for e in eigene if e.ende_utc], key=lambda x: x[1])


def _unsicher(e) -> float:
    """Uncertainty of the logged time (s)."""
    return 60.0 * (e.unsicherheit_min or 0)


# ---------- reversal test ----------

@dataclass(frozen=True, eq=False)
class Umkehr:
    """Reversal test of an intervention (a, b: the same entry if it has an end or no counter-operation)."""
    a: object                                                # protokoll.Eingriff
    b: object
    grund: str = ""                                          # why there is no result, empty = tested
    bloecke: int = 0                                         # blocks whose level changes and reverses …
    andere_tage: list[int] = field(default_factory=list)     # … and their number at the same times on the other days
    # Only if proven: frequency ranges of these blocks (von_mhz, bis_mhz, bloecke) and bands of the report they touch, each with
    # the median change at both operations (differenz_db); width of a block
    bereiche: list[dict] = field(default_factory=list)
    baender: list[dict] = field(default_factory=list)
    block_khz: float | None = None

    @property
    def belegt(self) -> bool:
        return bool(self.bereiche)

    @property
    def hauptbereich(self) -> dict:
        """The frequency range with most of the blocks."""
        return max(self.bereiche, key=lambda x: x["bloecke"])


@dataclass(frozen=True)
class _Reihe:
    """Overview of the period as one matrix, without measurements during own radio operation."""
    ts: np.ndarray                                           # times of the measurements (s), ascending
    f_hz: np.ndarray                                         # centres of the blocks
    werte: np.ndarray                                        # level, blocks x measurements
    schritt: float                                           # measuring interval (s)

    @classmethod
    def aus(cls, k) -> _Reihe:
        teile = bereiche_zusammenfuehren(k.uebersicht)
        u = max(teile, key=lambda x: len(x["zeiten"])) if teile else {"zeiten": [], "f": np.zeros(0), "werte": np.zeros((0, 0))}
        da = np.isfinite(u["werte"]).any(axis=0)
        return cls(np.array([t.timestamp() for t in u["zeiten"]])[da], u["f"], u["werte"][:, da], 60.0 * k.raster_min)

    def aenderungen(self, n: int, vorgaenge: list[tuple]) -> np.ndarray | None:
        """Change of every block at each operation, given as time and uncertainty (s): median of the n measurements after it
        minus median of the n before. None if one of them is missing."""
        out = []
        for t, u in vorgaenge:
            i, j = np.searchsorted(self.ts, (t - u, t + u))
            if i < n or j + n > self.ts.size or max(t - u - self.ts[i - n], self.ts[j + n - 1] - t - u) > n * self.schritt:
                return None
            out.append(np.median(self.werte[:, j:j + n], axis=1) - np.median(self.werte[:, i - n:i], axis=1))
        return np.array(out)


def _umgekehrt(d: np.ndarray, art: str, schwelle: float) -> np.ndarray:
    """Which blocks change by at least the threshold at both operations and reverse, the first time as the switching suggests?
    If its kind does not say, the direction with more blocks counts."""
    return max(((r * d[0] >= schwelle) & (r * d[1] <= -schwelle) for r in RICHTUNG.get(art, (-1, 1))), key=np.count_nonzero)


def _pruefe_paar(a, ta, b, tb, reihe: _Reihe, alle: list[tuple], baender: dict[str, tuple[float, float]], p: dict) -> Umkehr:
    """Reversal test of one pair (_paare). alle: time and uncertainty (s) of every operation, days with one nearby are no comparison."""
    ts, vorgaenge = reihe.ts, [(ta.timestamp(), _unsicher(a)), (tb.timestamp(), _unsicher(b))]
    (t1, u1), (t2, u2) = vorgaenge
    dazwischen = int(np.searchsorted(ts, t2 - u2) - np.searchsorted(ts, t1 + u1))
    n = min(p["max_measurements"], (dazwischen + 1) // 2)
    d = reihe.aenderungen(n, vorgaenge) if n > 0 else None
    if d is None:
        return Umkehr(a, b, "zu wenige Messungen davor, dazwischen oder danach")
    andere, tage = [], int((ts[-1] - ts[0]) // TAG_S) + 1
    for tag in range(-tage, tage + 1):
        verschoben = [(t + tag * TAG_S, u) for t, u in vorgaenge]
        if tag and all(abs(t - x) > n * reihe.schritt + u + ux for t, u in verschoben for x, ux in alle):
            if (vergleich := reihe.aenderungen(n, verschoben)) is not None:
                andere.append(int(_umgekehrt(vergleich, a.art, p["threshold_db"]).sum()))
    if len(andere) < p["min_days"]:
        return Umkehr(a, b, f"weniger als {p['min_days']} Vergleichstage")
    zaehlt = _umgekehrt(d, a.art, p["threshold_db"])
    bloecke = int(zaehlt.sum())
    if bloecke < max(p["min_blocks"], p["min_ratio"] * max(andere, default=0)):
        return Umkehr(a, b, "", bloecke, andere)

    def aenderung(ix) -> dict:
        return {"differenz_db": [round(float(np.median(x[ix])), 1) for x in d]}
    f = reihe.f_hz
    halb = float(np.median(np.diff(f))) / 2                                      # half the width of a block
    bereiche = [{"von_mhz": round(float(f[g[0]] - halb) / 1e6, 3), "bis_mhz": round(float(f[g[-1]] + halb) / 1e6, 3),
                 "bloecke": len(g), **aenderung(g)} for g in folgen(np.flatnonzero(zaehlt).tolist(), MAX_LUECKE + 1)]
    im_band = {name: (f + halb >= lo) & (f - halb <= hi) for name, (lo, hi) in baender.items()}
    return Umkehr(a, b, "", bloecke, andere, bereiche,
                  [{"band": name, **aenderung(m)} for name, m in im_band.items() if (zaehlt & m).any()], 2e-3 * halb)


def umkehrtest(k, **ueberschrieben) -> list[Umkehr]:
    """Reversal test of every intervention except own radio operation, in the order of time; a pair is one entry."""
    p, paare = parameter(k.cfg, "eingriffe", **ueberschrieben), _paare(k.eingriffe)
    eigene, gepaart = [e for e in k.eingriffe if not e.funkbetrieb], [id(x) for a, _, b, _ in paare for x in (a, b)]
    out = [(e.beginn_utc, Umkehr(e, e, "kein Gegenvorgang am selben Tag")) for e in eigene if id(e) not in gepaart]
    if paare:
        reihe = _Reihe.aus(k)
        alle = [(t.timestamp(), _unsicher(e)) for e in eigene for t in (e.beginn_utc, e.ende_utc) if t]
        grenzen = {(float(sp.frequenzen_hz[0]), float(sp.frequenzen_hz[-1])) for sp in k.spektren if sp.frequenzen_hz.size}
        baender = {bandname(*x, k.cfg): x for x in sorted(grenzen)}
        out += [(x[1], _pruefe_paar(*x, reihe, alle, baender, p)) for x in paare]
    return [r for _, r in sorted(out, key=lambda x: x[0])]


@helfer("eingriffe", "0.6.0", "Umkehrtest: Ändert sich der Rauschpegel beim Schalten und kehrt er sich beim Gegenvorgang um, weit "
        "mehr als an anderen Tagen zur selben Uhrzeit? Dazu Störer-Merkmale, die zeitgleich beginnen oder enden",
        ("EINGRIFF_WIRKUNG",), STANDARD)
def pruefe(k, p):
    ergebnisse = umkehrtest(k, **p)
    if not ergebnisse:
        raise NichtPruefbar("keine Eingriffe außer eigenem Funkbetrieb protokolliert")
    if all(r.grund for r in ergebnisse):
        raise NichtPruefbar("; ".join(dict.fromkeys(r.grund for r in ergebnisse)))
    return [mm.Merkmal(
        "Wirkung Eingriff", "info", spans=[(r.a.beginn_utc, r.b.ende_utc or r.b.beginn_utc)], kategorie="EINGRIFF_WIRKUNG",
        von_mhz=r.bereiche[0]["von_mhz"], bis_mhz=r.bereiche[-1]["bis_mhz"], bereiche=r.bereiche,
        kennzahlen={"eingriff": r.a.buchstabe, "gegenvorgang": r.b.buchstabe, "bloecke": r.bloecke,
                    "andere_tage_max": max(r.andere_tage), "vergleichstage": len(r.andere_tage), "baender": r.baender},
        **texte.eingriff_wirkung(r)) for r in ergebnisse if r.belegt]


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
    p = parameter(cfg, "eingriffe")
    schritt = dt.timedelta(minutes=raster_min)
    zeiten = np.array(sorted(t.timestamp() for t in gueltig))
    vorgaenge = [e for e in eingriffe if not e.funkbetrieb]
    out: dict[str, list[dict]] = {e.buchstabe: [] for e in vorgaenge}
    if not zeiten.size:
        return out
    paare = _paare(eingriffe)

    def toleranz(e) -> float:
        return 60.0 * raster_min + _unsicher(e)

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
        for a, ta, b, tb in paare:
            ka, kb = a.buchstabe, b.buchstabe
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
