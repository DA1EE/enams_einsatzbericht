"""Eingriffsprotokoll vor Ort: was die Person am Standort an- oder ausgeschaltet hat (z. B. zur Störungssuche).

- Einträge sind jederzeit erfass- und änderbar, auch nachträglich. Jede Änderung wird mit Zeitpunkt,
  Person und altem Stand in einer Historie festgehalten, damit ein früher erzeugter Bericht nachvollziehbar bleibt.
- Zeiten werden in UTC gespeichert. Erfasst wird meist in Ortszeit; die Umrechnung übernimmt das Programm
  (Zeitzone je Eintrag, Default Europe/Berlin), auch über die Sommerzeitumstellung hinweg.
- In Diagrammen erscheinen Eingriffe mit Kleinbuchstaben (a, b, ... z, aa, ab ...), Merkmale mit Zahlen;
  Großbuchstaben sind den Störbildern vorbehalten (Architektur 7k).
- Ablage lokal (SQLite im Datenvolume), nicht im Repository: Einträge enthalten Personen und Orte.
"""
from __future__ import annotations
import csv, datetime as dt, io, json, sqlite3
from dataclasses import dataclass, asdict
from pathlib import Path
from zoneinfo import ZoneInfo

ARTEN = {"ausgeschaltet", "eingeschaltet", "umgesteckt", "verlegt", "sonstiges"}
QUELLEN = {"web", "import", "papier", "nachtrag"}
VORLAGE_SPALTEN = ["Beginn (Ortszeit)", "Ende (Ortszeit, leer = einmaliger Schaltvorgang)", "Art", "Gerät", "Ort am Standort",
                   "Person (Rufzeichen)", "Notiz"]


@dataclass
class Eingriff:
    station: int
    beginn_utc: dt.datetime
    art: str
    geraet: str
    ende_utc: dt.datetime | None = None
    ort: str = ""
    person: str = ""
    notiz: str = ""
    quelle: str = "web"
    id: int | None = None
    erfasst_utc: dt.datetime | None = None
    buchstabe: str = ""                 # wird je Bericht vergeben


def buchstabe(n: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa, 28 -> ab (wie Tabellenspalten). Kleinbuchstaben: Großbuchstaben sind den Störbildern vorbehalten."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


def nach_utc(text: str, zeitzone: str = "Europe/Berlin") -> dt.datetime:
    """Ortszeit 'TT.MM.JJJJ HH:MM' oder ISO 8601 in UTC umrechnen; Angaben mit Zone/Z bleiben unverändert."""
    text = text.strip()
    for muster in ("%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M:%S"):
        try:
            return dt.datetime.strptime(text, muster).replace(tzinfo=ZoneInfo(zeitzone)).astimezone(dt.timezone.utc)
        except ValueError:
            pass
    t = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=ZoneInfo(zeitzone))).astimezone(dt.timezone.utc)


# ---------- Ablage ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS eingriffe (
  id INTEGER PRIMARY KEY, station INTEGER NOT NULL, beginn_utc TEXT NOT NULL, ende_utc TEXT,
  art TEXT NOT NULL, geraet TEXT NOT NULL, ort TEXT, person TEXT, notiz TEXT, quelle TEXT NOT NULL,
  erfasst_utc TEXT NOT NULL, geaendert_utc TEXT, geloescht INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS eingriffe_historie (
  id INTEGER PRIMARY KEY, eingriff_id INTEGER NOT NULL, zeitpunkt_utc TEXT NOT NULL,
  person TEXT, aktion TEXT NOT NULL, vorher TEXT
);
CREATE INDEX IF NOT EXISTS eingriffe_zeit ON eingriffe (station, beginn_utc);
"""


def _iso(t: dt.datetime | None) -> str | None:
    return None if t is None else t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _zeit(s: str | None) -> dt.datetime | None:
    return None if s is None else dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _jetzt() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def oeffne(pfad: str | Path) -> sqlite3.Connection:
    Path(pfad).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(pfad)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _pruefen(e: Eingriff) -> None:
    if e.art not in ARTEN:
        raise ValueError(f"Art '{e.art}' unbekannt, erlaubt: {', '.join(sorted(ARTEN))}")
    if e.quelle not in QUELLEN:
        raise ValueError(f"Quelle '{e.quelle}' unbekannt")
    if not e.geraet.strip():
        raise ValueError("Gerät muss angegeben werden")
    if e.ende_utc and e.ende_utc < e.beginn_utc:
        raise ValueError("Ende liegt vor dem Beginn")


def erfasse(conn: sqlite3.Connection, e: Eingriff) -> int:
    """Neuen Eintrag anlegen (auch nachträglich: Beginn darf beliebig in der Vergangenheit liegen)."""
    _pruefen(e)
    jetzt = _jetzt()
    cur = conn.execute("INSERT INTO eingriffe (station, beginn_utc, ende_utc, art, geraet, ort, person, notiz, quelle, erfasst_utc) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (e.station, _iso(e.beginn_utc), _iso(e.ende_utc), e.art, e.geraet.strip(), e.ort, e.person, e.notiz, e.quelle, _iso(jetzt)))
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion) VALUES (?, ?, ?, 'angelegt')",
                 (cur.lastrowid, _iso(jetzt), e.person))
    conn.commit()
    return cur.lastrowid


def aendere(conn: sqlite3.Connection, eingriff_id: int, person: str, **felder) -> None:
    """Eintrag ändern; der alte Stand landet in der Historie. Zeiten als datetime (UTC) übergeben."""
    alt = conn.execute("SELECT * FROM eingriffe WHERE id = ?", (eingriff_id,)).fetchone()
    if alt is None:
        raise KeyError(eingriff_id)
    erlaubt = {"beginn_utc", "ende_utc", "art", "geraet", "ort", "person", "notiz"}
    if set(felder) - erlaubt:
        raise ValueError(f"Nicht änderbar: {set(felder) - erlaubt}")
    neu = {k: (_iso(v) if isinstance(v, dt.datetime) else v) for k, v in felder.items()}
    probe = _aus_zeile({**dict(alt), **neu})
    _pruefen(probe)
    jetzt = _iso(_jetzt())
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion, vorher) VALUES (?, ?, ?, 'geaendert', ?)",
                 (eingriff_id, jetzt, person, json.dumps(dict(alt), ensure_ascii=False)))
    sets = ", ".join(f"{k} = ?" for k in neu)
    conn.execute(f"UPDATE eingriffe SET {sets}, geaendert_utc = ? WHERE id = ?", (*neu.values(), jetzt, eingriff_id))
    conn.commit()


def loesche(conn: sqlite3.Connection, eingriff_id: int, person: str) -> None:
    """Nur als gelöscht markieren; der Eintrag bleibt für die Nachvollziehbarkeit erhalten."""
    alt = conn.execute("SELECT * FROM eingriffe WHERE id = ?", (eingriff_id,)).fetchone()
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion, vorher) VALUES (?, ?, ?, 'geloescht', ?)",
                 (eingriff_id, _iso(_jetzt()), person, json.dumps(dict(alt), ensure_ascii=False)))
    conn.execute("UPDATE eingriffe SET geloescht = 1, geaendert_utc = ? WHERE id = ?", (_iso(_jetzt()), eingriff_id))
    conn.commit()


def _aus_zeile(r) -> Eingriff:
    r = dict(r)
    return Eingriff(station=r["station"], beginn_utc=_zeit(r["beginn_utc"]), ende_utc=_zeit(r["ende_utc"]), art=r["art"],
                    geraet=r["geraet"], ort=r.get("ort") or "", person=r.get("person") or "", notiz=r.get("notiz") or "",
                    quelle=r["quelle"], id=r.get("id"), erfasst_utc=_zeit(r.get("erfasst_utc")))


def fuer_zeitraum(conn: sqlite3.Connection, station: int, von: dt.datetime, bis: dt.datetime) -> list[Eingriff]:
    """Eingriffe, die den Zeitraum berühren, chronologisch und mit Kleinbuchstaben a, b, c ..."""
    zeilen = conn.execute("SELECT * FROM eingriffe WHERE station = ? AND geloescht = 0 AND beginn_utc < ? "
                          "AND COALESCE(ende_utc, beginn_utc) >= ? ORDER BY beginn_utc, id", (station, _iso(bis), _iso(von))).fetchall()
    out = [_aus_zeile(z) for z in zeilen]
    for i, e in enumerate(out, 1):
        e.buchstabe = buchstabe(i)
    return out


def protokollstand(conn: sqlite3.Connection, station: int) -> str | None:
    """Zeitpunkt der letzten Erfassung oder Änderung; steht im Bericht ("Protokollstand")."""
    r = conn.execute("SELECT MAX(COALESCE(geaendert_utc, erfasst_utc)) FROM eingriffe WHERE station = ?", (station,)).fetchone()
    return r[0]


# ---------- Vorlage und Import (Papier oder Tabelle während des Einsatzes) ----------

def vorlage_csv() -> str:
    """Leere Vorlage zum Ausfüllen am Standort (Semikolon, Ortszeit, Excel/LibreOffice-tauglich)."""
    puffer = io.StringIO()
    csv.writer(puffer, delimiter=";").writerow(VORLAGE_SPALTEN)
    return puffer.getvalue()


def importiere_csv(conn: sqlite3.Connection, pfad: str | Path, station: int, zeitzone: str = "Europe/Berlin",
                   quelle: str = "import") -> list[int]:
    """Ausgefüllte Vorlage einlesen. Bereits vorhandene gleiche Einträge (Beginn + Gerät) werden übersprungen."""
    ids = []
    with open(pfad, encoding="utf-8-sig", newline="") as fh:
        for zeile in csv.DictReader(fh, delimiter=";"):
            werte = [(zeile.get(s) or "").strip() for s in VORLAGE_SPALTEN]
            if not werte[0]:
                continue
            e = Eingriff(station=station, beginn_utc=nach_utc(werte[0], zeitzone),
                         ende_utc=nach_utc(werte[1], zeitzone) if werte[1] else None, art=werte[2].lower(), geraet=werte[3],
                         ort=werte[4], person=werte[5], notiz=werte[6], quelle=quelle)
            if conn.execute("SELECT 1 FROM eingriffe WHERE station = ? AND beginn_utc = ? AND geraet = ? AND geloescht = 0",
                            (station, _iso(e.beginn_utc), e.geraet)).fetchone():
                continue
            ids.append(erfasse(conn, e))
    return ids
