"""Wissensdatenbank: Kategorien von Störern und Merkmalen mit Erfahrungen aus früheren Berichten.

Zwei Teile:
- Katalog (wissen/kategorien/*.yaml, im Repository): je Kategorie Schlagwort, KI-taugliche Beschreibung,
  Merkmale, Ursachen, Abgrenzung, Maßnahmen und die Erkennungsfunktion, die sie analytisch findet.
- Vorkommen (SQLite, lokal im Datenvolume, nicht im Repository): jedes gefundene Vorkommen mit Station,
  Zeitraum, Bericht und Bewertung (offen / bestätigt / verworfen). Daraus entsteht die Historie,
  auf die spätere Berichte und die KI-Interpretation zurückgreifen.
"""
from __future__ import annotations
import datetime as dt, json, re, sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
import yaml

# eingriff: effect of an own switching operation, neither an interferer nor a finding of the plausibility check
ARTEN = {"datenqualitaet", "geraet", "referenz", "konfiguration", "stoerer", "nutzsignal", "eingriff"}
SCHWEREN = {"info", "warnung", "fehler"}
STATUS = {"umgesetzt", "geplant"}
BEWERTUNGEN = {"offen", "bestaetigt", "verworfen"}
# Mängel der Abgrenzung bei einem echten oder unklaren Vorkommen (Prüfansicht, Architektur 7n)
ABWEICHUNGEN = {"zeit_zu_kurz", "zeit_zu_lang", "frequenz_zu_schmal", "frequenz_zu_breit", "falsche_kategorie"}
PFLICHT = ["schluessel", "titel", "art", "schwere_default", "beschreibung", "erkennung", "version"]


@dataclass
class Kategorie:
    schluessel: str
    titel: str
    art: str
    schwere_default: str
    beschreibung: str
    erkennung: dict
    version: int
    merkmale: list = field(default_factory=list)
    ursachen: list = field(default_factory=list)
    abgrenzung: list = field(default_factory=list)
    massnahmen: list = field(default_factory=list)
    beispiele: list = field(default_factory=list)
    geaendert: str = ""
    farbe: str = ""                  # Art stoerer: Farbe der Störbilder dieser Kategorie (#rrggbb, Architektur 7k)

    @property
    def status(self) -> str:
        return self.erkennung.get("status", "geplant")


# ---------- Katalog ----------

def lade_katalog(verzeichnis: str | Path) -> dict[str, Kategorie]:
    katalog = {}
    for datei in sorted(Path(verzeichnis).glob("*.yaml")):
        d = yaml.safe_load(datei.read_text(encoding="utf-8"))
        fehlend = [k for k in PFLICHT if not d.get(k)]
        if fehlend:
            raise ValueError(f"{datei.name}: Pflichtfelder fehlen: {', '.join(fehlend)}")
        if d["schluessel"] in katalog:
            raise ValueError(f"{datei.name}: Schlüssel {d['schluessel']} doppelt")
        d["geaendert"] = str(d.get("geaendert", ""))
        katalog[d["schluessel"]] = Kategorie(**d)
    return katalog


# Registry der Erkennungsfunktionen: Schlüssel -> Funktion(kontext) -> list[Merkmal]
ERKENNER: dict[str, Callable] = {}


def erkenner(schluessel: str):
    def registrieren(funktion: Callable) -> Callable:
        ERKENNER[schluessel] = funktion
        return funktion
    return registrieren


def pruefe_katalog(katalog: dict[str, Kategorie]) -> list[str]:
    """Konsistenz von Katalog und Code. Leere Liste = alles in Ordnung."""
    from . import erkenner as _  # noqa: F401  registriert die umgesetzten Funktionen
    fehler = []
    for k in katalog.values():
        if k.art not in ARTEN: fehler.append(f"{k.schluessel}: unbekannte Art {k.art}")
        if k.schwere_default not in SCHWEREN: fehler.append(f"{k.schluessel}: unbekannte Schwere {k.schwere_default}")
        if k.status not in STATUS: fehler.append(f"{k.schluessel}: unbekannter Status {k.status}")
        for a in k.abgrenzung:
            if a.get("kategorie") not in katalog: fehler.append(f"{k.schluessel}: Abgrenzung zu unbekannter Kategorie {a.get('kategorie')}")
        f = ERKENNER.get(k.schluessel)
        if k.status == "umgesetzt":
            from .helfer import alle
            h = alle().get(k.erkennung.get("helfer", ""))
            if h is None:
                fehler.append(f"{k.schluessel}: Helfer {k.erkennung.get('helfer')} nicht vorhanden")
            elif k.schluessel not in h.kategorien:
                fehler.append(f"{k.schluessel}: Helfer {h.name} führt die Kategorie nicht")
            if f is None:
                fehler.append(f"{k.schluessel}: als umgesetzt markiert, aber keine Erkennungsfunktion registriert")
            elif f"{f.__module__}.{f.__name__}" != k.erkennung.get("funktion"):
                fehler.append(f"{k.schluessel}: Funktion {f.__module__}.{f.__name__} statt {k.erkennung.get('funktion')}")
        elif f is not None:
            fehler.append(f"{k.schluessel}: Funktion vorhanden, Status aber noch 'geplant'")
    for s in ERKENNER:
        if s not in katalog: fehler.append(f"{s}: Erkennungsfunktion ohne Katalogeintrag")
    farben: dict[str, str] = {}
    for k in katalog.values():
        if k.art == "stoerer" and not re.fullmatch(r"#[0-9a-f]{6}", k.farbe or ""):
            fehler.append(f"{k.schluessel}: Störer-Kategorie ohne Farbe der Form #rrggbb")
        elif k.farbe and k.farbe in farben:
            fehler.append(f"{k.schluessel}: Farbe {k.farbe} schon bei {farben[k.farbe]}")
        elif k.farbe:
            farben[k.farbe] = k.schluessel
    return fehler


def erkenne(katalog: dict[str, Kategorie], kontext) -> list:
    """Alle umgesetzten Erkennungsfunktionen ausführen; Merkmale tragen ihre Kategorie. Welche Kategorien nicht prüfbar
    waren, steht danach mit Grund in kontext.nicht_geprueft."""
    from . import erkenner as _  # noqa: F401
    from .merkmale import nummerieren
    alle = []
    for schluessel, k in katalog.items():
        if k.status == "umgesetzt" and schluessel in ERKENNER:
            for f in ERKENNER[schluessel](kontext):
                f.kategorie = schluessel
                alle.append(f)
    return nummerieren(alle)


# ---------- Vorkommen und Historie (SQLite) ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS vorkommen (
  id          INTEGER PRIMARY KEY,
  kategorie   TEXT NOT NULL,
  station     INTEGER NOT NULL,
  bericht_id  TEXT,
  start_utc   TEXT NOT NULL,
  ende_utc    TEXT NOT NULL,
  schwere     TEXT NOT NULL,
  text        TEXT,
  helfer      TEXT,
  helfer_version TEXT,
  kennzahlen  TEXT,
  bewertung   TEXT NOT NULL DEFAULT 'offen',
  notiz       TEXT,
  erfasst_utc TEXT NOT NULL,
  bewertet_utc TEXT,
  abweichungen TEXT,
  frequenz    TEXT NOT NULL DEFAULT '',
  UNIQUE (kategorie, station, start_utc, ende_utc, frequenz)
);
CREATE INDEX IF NOT EXISTS vorkommen_kat ON vorkommen (kategorie, station);
"""
# Columns of a table without the frequency key (databases before program version 0.32.1), in this order
_SPALTEN_ALT = ("id", "kategorie", "station", "bericht_id", "start_utc", "ende_utc", "schwere", "text", "helfer",
                "helfer_version", "kennzahlen", "bewertung", "notiz", "erfasst_utc", "bewertet_utc", "abweichungen")


def frequenzen(kennzahlen: dict | None) -> list[tuple[float, float]] | None:
    """Frequency ranges (MHz) of a finding from its key figures: 'bereiche', else von_mhz/bis_mhz; None = none."""
    kz = kennzahlen or {}
    if kz.get("bereiche"):
        return [(b["von_mhz"], b["bis_mhz"]) for b in kz["bereiche"] if "von_mhz" in b and "bis_mhz" in b] or None
    if kz.get("von_mhz") is not None and kz.get("bis_mhz") is not None:
        return [(kz["von_mhz"], kz["bis_mhz"])]
    return None


def frequenz_schluessel(kennzahlen: dict | None) -> str:
    """Part of the occurrence key: frequency ranges rounded to 100 Hz, e.g. '1.8574-1.8614'; '' without frequency.
    Findings of the same category at the same time but on different frequencies (e.g. several carriers) stay apart."""
    f = frequenzen(kennzahlen)
    return ";".join(f"{a:.4f}-{b:.4f}" for a, b in sorted(f)) if f else ""


def _frequenz_nachruesten(conn: sqlite3.Connection) -> None:
    """Rebuild a table without the frequency key: SQLite cannot change a UNIQUE constraint in place.
    The key is filled from the stored key figures; ratings and notes are kept."""
    conn.commit()
    alt = [dict(r) for r in conn.execute("SELECT * FROM vorkommen")]
    spalten = ", ".join(_SPALTEN_ALT + ("frequenz",))
    conn.execute("BEGIN")                       # one transaction: an interrupted rebuild leaves the old table intact
    try:
        conn.execute("ALTER TABLE vorkommen RENAME TO vorkommen_alt")
        conn.execute("DROP INDEX IF EXISTS vorkommen_kat")
        for anweisung in SCHEMA.split(";"):
            if anweisung.strip():
                conn.execute(anweisung)
        for r in alt:
            try:
                kz = json.loads(r.get("kennzahlen") or "{}")
            except json.JSONDecodeError:
                kz = {}
            conn.execute(f"INSERT INTO vorkommen ({spalten}) VALUES ({', '.join('?' * (len(_SPALTEN_ALT) + 1))})",
                         tuple(r.get(s) for s in _SPALTEN_ALT) + (frequenz_schluessel(kz),))
        conn.execute("DROP TABLE vorkommen_alt")
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def oeffne(pfad: str | Path) -> sqlite3.Connection:
    Path(pfad).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(pfad)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    vorhanden = {r[1] for r in conn.execute("PRAGMA table_info(vorkommen)")}
    for spalte in ("helfer", "helfer_version", "kennzahlen", "bewertet_utc", "abweichungen"):   # ältere nachrüsten
        if spalte not in vorhanden:
            conn.execute(f"ALTER TABLE vorkommen ADD COLUMN {spalte} TEXT")
    if "frequenz" not in vorhanden:
        _frequenz_nachruesten(conn)
    return conn


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def speichere(conn: sqlite3.Connection, station: int, bericht_id: str | None, merkmale: list) -> int:
    """Vorkommen ablegen; ein erneut erzeugter Bericht legt dieselben Vorkommen nicht doppelt an.
    Eindeutig über Kategorie, Station, Zeitbereich und Frequenz (frequenz_schluessel)."""
    jetzt, neu = _iso(dt.datetime.now(dt.timezone.utc)), 0
    for f in merkmale:
        if not f.kategorie:
            continue
        for a, b in f.spans:
            cur = conn.execute("INSERT OR IGNORE INTO vorkommen (kategorie, station, bericht_id, start_utc, ende_utc, schwere, text, "
                               "helfer, helfer_version, kennzahlen, erfasst_utc, frequenz) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (f.kategorie, station, bericht_id, _iso(a), _iso(b), f.schwere, f.text,
                                f.helfer, f.helfer_version, json.dumps(f.kennzahlen, ensure_ascii=False), jetzt,
                                frequenz_schluessel(f.kennzahlen)))
            neu += cur.rowcount
    conn.commit()
    return neu


def bewerte(conn: sqlite3.Connection, vorkommen_id: int, bewertung: str, notiz: str = "",
            abweichungen: tuple[str, ...] = ()) -> None:
    """Rückmeldung aus dem Review: bestätigt oder verworfen (Fehlalarm). Fließt in die Historie ein.
    abweichungen: Mängel der Abgrenzung (ABWEICHUNGEN), z. B. Zeitbereich zu kurz; nicht bei verworfen.
    Ein neues Urteil ersetzt das alte samt Abweichungen."""
    if bewertung not in BEWERTUNGEN:
        raise ValueError(f"Bewertung muss eine von {sorted(BEWERTUNGEN)} sein")
    unbekannt = set(abweichungen) - ABWEICHUNGEN
    if unbekannt:
        raise ValueError(f"Unbekannte Abweichung(en) {sorted(unbekannt)}; erlaubt: {sorted(ABWEICHUNGEN)}")
    if abweichungen and bewertung == "verworfen":
        raise ValueError("Ein verworfenes Vorkommen (Fehlalarm) hat keine Abgrenzung, die abweichen könnte")
    conn.execute("UPDATE vorkommen SET bewertung = ?, notiz = ?, bewertet_utc = ?, abweichungen = ? WHERE id = ?",
                 (bewertung, notiz, _iso(dt.datetime.now(dt.timezone.utc)),
                  ",".join(sorted(set(abweichungen))) or None, vorkommen_id))
    conn.commit()


def historie(conn: sqlite3.Connection, kategorie: str, station: int | None = None) -> dict:
    sql = ("SELECT COUNT(*) n, MIN(start_utc) erstes, MAX(start_utc) letztes, "
           "SUM(bewertung = 'bestaetigt') bestaetigt, SUM(bewertung = 'verworfen') verworfen, "
           "COUNT(DISTINCT station) stationen, COUNT(DISTINCT bericht_id) berichte FROM vorkommen WHERE kategorie = ?")
    args: list = [kategorie]
    if station is not None:
        sql += " AND station = ?"; args.append(station)
    r = dict(conn.execute(sql, args).fetchone())
    return {k: (v or 0) if k not in ("erstes", "letztes") else v for k, v in r.items()}


def ki_kontext(katalog: dict[str, Kategorie], merkmale: list, conn: sqlite3.Connection | None, station: int) -> str:
    """Eingabe für das Sprachmodell: nur Katalogwissen, aktuelle Vorkommen und Historie, keine Rohdaten."""
    return json.dumps(ki_eintraege(katalog, merkmale, conn, station), ensure_ascii=False, indent=1)


def ki_eintraege(katalog: dict[str, Kategorie], merkmale: list, conn: sqlite3.Connection | None, station: int) -> list[dict]:
    """Je vorkommender Kategorie: Katalogbeschreibung, aktuelle Merkmale und Historie (ohne Bericht-IDs)."""
    eintraege = []
    for schluessel in sorted({f.kategorie for f in merkmale if f.kategorie}):
        k = katalog[schluessel]
        eintraege.append({
            "kategorie": schluessel, "titel": k.titel, "art": k.art, "beschreibung": k.beschreibung,
            "merkmale": k.merkmale, "ursachen": k.ursachen, "abgrenzung": k.abgrenzung, "massnahmen": k.massnahmen,
            "aktuell": [{"merkmal": f.nr, "schwere": f.schwere, "text": f.text, "kennzahlen": f.kennzahlen,
                         "erkannt_durch": f"{f.helfer} {f.helfer_version}",
                         "zeitbereiche": [[_iso(a), _iso(b)] for a, b in f.spans]} for f in merkmale if f.kategorie == schluessel],
            "historie_station": historie(conn, schluessel, station) if conn else None,
            "historie_alle_stationen": historie(conn, schluessel) if conn else None,
        })
    return eintraege


def ki_ohne_befund(katalog: dict[str, Kategorie], merkmale: list, ohne: set[str] = frozenset()) -> list[dict]:
    """Negative Ergebnisse: umgesetzte Kategorien, deren Erkennung gelaufen ist und kein Merkmal geliefert hat.
    ohne: Kategorien, die nicht prüfbar waren (Kontext.nicht_geprueft); sie stehen in ki_nicht_geprueft."""
    from . import erkenner as _  # noqa: F401
    from .helfer import alle
    helfer = alle()
    gefunden = {f.kategorie for f in merkmale}
    out = []
    for schluessel in sorted(katalog):
        k = katalog[schluessel]
        if k.status != "umgesetzt" or schluessel not in ERKENNER or schluessel in gefunden or schluessel in ohne:
            continue
        h = helfer.get(k.erkennung.get("helfer", ""))
        out.append({"kategorie": schluessel, "titel": k.titel, "art": k.art,
                    **({"verfahren": " ".join(k.erkennung["verfahren"].split())} if k.erkennung.get("verfahren") else {}),
                    "geprueft_durch": f"{h.name} {h.version}" if h else k.erkennung.get("helfer")})
    return out


def ki_nicht_geprueft(katalog: dict[str, Kategorie], gruende: dict[str, str]) -> list[dict]:
    """Umgesetzte Kategorien, die in diesem Zeitraum nicht prüfbar waren (Daten fehlen, Zeitraum zu kurz), mit Grund."""
    return [{"kategorie": s, "titel": katalog[s].titel, "grund": gruende[s]} for s in sorted(gruende)
            if s in katalog and katalog[s].status == "umgesetzt"]


def oeffne_lesend(pfad: str | Path) -> sqlite3.Connection | None:
    """Wissensdatenbank nur lesen (für die Historie im Bericht); None, wenn es sie noch nicht gibt."""
    if not Path(pfad).exists():
        return None
    conn = sqlite3.connect(f"file:{Path(pfad).resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn
