"""Urteile der Prüfansicht als Vorkommen in der Wissensdatenbank (Architektur 7h: Vorkommen mit Bewertung).

Ein Merkmal wird je Zeitbereich als Vorkommen gespeichert (wissen.speichere, eindeutig über Kategorie, Station,
Beginn und Ende). Das Urteil gilt für alle Zeitbereiche des Merkmals. Ein späterer Bericht mit demselben Zeitbereich
findet dasselbe Vorkommen wieder und zeigt das frühere Urteil samt der damaligen Helferversion.
Bewertungen: confirmed = bestaetigt, rejected = verworfen (Fehlalarm), open = offen (unklar; Grund in der Notiz).
Abweichungen (issue, optional, mehrere): Der Störer ist echt bzw. unklar, aber das Merkmal grenzt ihn schlecht ab,
z. B. time-too-short = der Störer ist auch vor oder nach dem Zeitbereich zu sehen. Sie stehen getrennt von der
Bewertung, damit die Historie (bestätigt / verworfen) unverändert zählt und sich Abgrenzungsfehler je Helferversion
auswerten lassen.
"""
from __future__ import annotations
import datetime as dt, json, sqlite3
from ..merkmale import Merkmal
from ..wissen import _iso, bewerte, speichere

BEWERTUNG = {"confirmed": "bestaetigt", "rejected": "verworfen", "open": "offen"}
TEXT = {"bestaetigt": "bestätigt", "verworfen": "verworfen (Fehlalarm)", "offen": "offen"}
ABWEICHUNG = {"time-too-short": "zeit_zu_kurz", "time-too-long": "zeit_zu_lang", "freq-too-narrow": "frequenz_zu_schmal",
              "freq-too-wide": "frequenz_zu_breit", "wrong-category": "falsche_kategorie"}
TEXT_ABWEICHUNG = {"zeit_zu_kurz": "Zeitbereich zu kurz", "zeit_zu_lang": "Zeitbereich zu lang",
                   "frequenz_zu_schmal": "Frequenzbereich zu schmal", "frequenz_zu_breit": "Frequenzbereich zu breit",
                   "falsche_kategorie": "falsche Kategorie"}


def abweichungen_text(werte) -> str:
    """'zeit_zu_kurz,frequenz_zu_schmal' bzw. Liste -> 'Zeitbereich zu kurz, Frequenzbereich zu schmal'."""
    if isinstance(werte, str):
        werte = [w for w in werte.split(",") if w]
    return ", ".join(TEXT_ABWEICHUNG.get(w, w) for w in sorted(set(werte or [])))


def _zeilen(conn: sqlite3.Connection, station: int, f: Merkmal) -> list[dict]:
    """Vorkommen zu den Zeitbereichen eines Merkmals (als dict: ältere Datenbanken haben nicht alle Spalten)."""
    out = []
    for a, b in f.spans:
        r = conn.execute("SELECT * FROM vorkommen WHERE kategorie = ? AND station = ? AND start_utc = ? AND ende_utc = ?",
                         (f.kategorie, station, _iso(a), _iso(b))).fetchone()
        if r is not None:
            out.append(dict(r))
    return out


def urteilen(conn: sqlite3.Connection, station: int, bericht_id: str, merkmale: list[Merkmal], bewertung: str,
             notiz: str = "", abweichungen: list[str] | tuple[str, ...] = ()) -> int:
    """Merkmale als Vorkommen ablegen (falls noch nicht vorhanden) und bewerten. Rückgabe: bewertete Vorkommen.
    abweichungen: Werte aus ABWEICHUNG (Kommandozeile, englisch), nicht zusammen mit rejected."""
    if bewertung not in BEWERTUNG:
        raise ValueError(f"Bewertung muss eine von {', '.join(BEWERTUNG)} sein")
    unbekannt = [x for x in abweichungen if x not in ABWEICHUNG]
    if unbekannt:
        raise ValueError(f"Unbekannte Abweichung(en) {', '.join(unbekannt)}; erlaubt: {', '.join(ABWEICHUNG)}")
    if abweichungen and bewertung == "rejected":
        raise ValueError("--issue nur mit confirmed oder open: Ein Fehlalarm hat keine Abgrenzung, die abweichen könnte")
    ohne = [f.nr for f in merkmale if not f.kategorie or not f.spans]
    if ohne:
        raise ValueError(f"Merkmal(e) {', '.join(map(str, ohne))} ohne Kategorie oder Zeitbereich lassen sich nicht bewerten")
    speichere(conn, station, bericht_id, merkmale)
    n = 0
    for f in merkmale:
        for r in _zeilen(conn, station, f):
            bewerte(conn, r["id"], BEWERTUNG[bewertung], notiz, tuple(ABWEICHUNG[x] for x in abweichungen))
            n += 1
    return n


def _frequenzen(kz: dict) -> list[tuple[float, float]] | None:
    if kz.get("bereiche"):
        return [(b["von_mhz"], b["bis_mhz"]) for b in kz["bereiche"] if "von_mhz" in b]
    if kz.get("von_mhz") is not None and kz.get("bis_mhz") is not None:
        return [(kz["von_mhz"], kz["bis_mhz"])]
    return None


def _ueberlappt(a: list | None, b: list | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return any(x0 <= y1 and y0 <= x1 for x0, x1 in a for y0, y1 in b)


def bisherige(conn: sqlite3.Connection | None, station: int, f: Merkmal, max_aehnliche: int = 5) -> dict:
    """Frühere Urteile zu einem Merkmal.
    genau: Vorkommen mit denselben Zeitbereichen (dieses Merkmal, ggf. aus einer früheren Berichtsversion);
    aehnlich: bewertete Vorkommen derselben Kategorie und Station, die sich zeitlich und im Frequenzbereich
    überschneiden, aber nicht genau gleich sind (z. B. von einer anderen Helferversion etwas anders abgegrenzt)."""
    if conn is None:
        return {"genau": [], "aehnlich": [], "urteil": None}
    genau = _zeilen(conn, station, f)
    bewertet = {r["bewertung"] for r in genau if r["bewertung"] != "offen" or r.get("bewertet_utc")}
    urteil = None
    if genau and len(bewertet) == 1 and len(genau) == len(f.spans):
        r = max(genau, key=lambda r: r.get("bewertet_utc") or "")
        urteil = {"bewertung": r["bewertung"], "text": TEXT.get(r["bewertung"], r["bewertung"]), "notiz": r.get("notiz") or "",
                  "bewertet_utc": r.get("bewertet_utc"), "abweichungen": abweichungen_text(r.get("abweichungen")),
                  "helfer": f"{r.get('helfer') or ''} {r.get('helfer_version') or ''}".strip()}
    elif bewertet:
        urteil = {"bewertung": "gemischt", "text": "uneinheitlich: " + ", ".join(sorted(TEXT.get(b, b) for b in bewertet)),
                  "notiz": "; ".join(sorted({r["notiz"] for r in genau if r.get("notiz")})), "bewertet_utc": None,
                  "abweichungen": abweichungen_text([w for r in genau for w in (r.get("abweichungen") or "").split(",") if w]),
                  "helfer": ""}
    ids = {r["id"] for r in genau}
    if not f.spans:
        return {"genau": genau, "aehnlich": [], "urteil": urteil}
    von, bis = min(a for a, _ in f.spans), max(b for _, b in f.spans)
    zeilen = conn.execute("SELECT * FROM vorkommen WHERE kategorie = ? AND station = ? AND bewertung != 'offen' "
                          "AND start_utc < ? AND ende_utc > ? ORDER BY start_utc",
                          (f.kategorie, station, _iso(bis), _iso(von))).fetchall()
    eigene = _frequenzen(f.kennzahlen)
    aehnlich = []
    for r in zeilen:
        if r["id"] in ids:
            continue
        a, b = dt.datetime.fromisoformat(r["start_utc"]), dt.datetime.fromisoformat(r["ende_utc"])
        if not any(a < y and x < b for x, y in f.spans):
            continue
        try:
            kz = json.loads(dict(r).get("kennzahlen") or "{}")
        except json.JSONDecodeError:
            kz = {}
        if not _ueberlappt(eigene, _frequenzen(kz)):
            continue
        aehnlich.append({**dict(r), "text_bewertung": TEXT.get(r["bewertung"], r["bewertung"]),
                         "text_abweichungen": abweichungen_text(dict(r).get("abweichungen"))})
        if len(aehnlich) >= max_aehnliche:
            break
    return {"genau": genau, "aehnlich": aehnlich, "urteil": urteil}


def bewertete_nummern(conn: sqlite3.Connection | None, station: int, merkmale: list[Merkmal]) -> set[int]:
    """Nummern der Merkmale, deren Zeitbereiche alle schon ein Urteil haben (für --unrated)."""
    if conn is None:
        return set()
    out = set()
    for f in merkmale:
        z = _zeilen(conn, station, f)
        if f.spans and len(z) == len(f.spans) and all(r["bewertung"] != "offen" or r.get("bewertet_utc") for r in z):
            out.add(f.nr)
    return out
