"""Ablage der Bewertung (SQLite, nur lokal): Runden mit ihren Fällen, Urteile, nicht erkannte Störer und Gesamturteile."""
from __future__ import annotations
import datetime as dt, json, sqlite3
from contextlib import closing
from pathlib import Path
from ..konfig import WURZEL
from ..merkmale import Merkmal

PFAD = WURZEL / "daten" / "bewertung.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS runde(id INTEGER PRIMARY KEY, helfer TEXT NOT NULL, nummer INTEGER NOT NULL, version TEXT NOT NULL,
  programm TEXT NOT NULL, grundlagen TEXT NOT NULL, erzeugt_utc TEXT NOT NULL, quellen TEXT NOT NULL, parameter TEXT NOT NULL,
  UNIQUE(helfer, nummer));
CREATE TABLE IF NOT EXISTS fall(id INTEGER PRIMARY KEY, runde INTEGER NOT NULL REFERENCES runde(id), rang INTEGER NOT NULL,
  quelle INTEGER NOT NULL, station INTEGER NOT NULL, kategorie TEXT NOT NULL, merkmal TEXT NOT NULL, vergleich TEXT NOT NULL,
  vorgaenger INTEGER REFERENCES fall(id), UNIQUE(runde, rang));
CREATE TABLE IF NOT EXISTS urteil(fall INTEGER PRIMARY KEY REFERENCES fall(id), urteil TEXT, abgrenzung TEXT NOT NULL,
  fehlende_daten TEXT NOT NULL, notiz TEXT NOT NULL, uebernommen INTEGER NOT NULL DEFAULT 0, geaendert_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS uebersehen(id INTEGER PRIMARY KEY, helfer TEXT NOT NULL, runde INTEGER REFERENCES runde(id),
  station INTEGER NOT NULL, von_utc TEXT NOT NULL, bis_utc TEXT NOT NULL, lo_hz REAL, hi_hz REAL, notiz TEXT NOT NULL,
  erfasst_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gesamturteil(id INTEGER PRIMARY KEY, helfer TEXT NOT NULL, runde INTEGER NOT NULL REFERENCES runde(id),
  version TEXT NOT NULL, urteil TEXT NOT NULL, begruendung TEXT NOT NULL, erfasst_utc TEXT NOT NULL);
"""


def jetzt() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def merkmal_json(f: Merkmal) -> dict:
    return {"typ": f.typ, "schwere": f.schwere, "text": f.text, "nr": f.nr, "kategorie": f.kategorie, "helfer": f.helfer,
            "helfer_version": f.helfer_version, "spans": [[a.isoformat(), b.isoformat()] for a, b in f.spans],
            "kennzahlen": f.alle_kennzahlen()}


def merkmal_aus(d: dict) -> Merkmal:
    felder = {x: d[x] for x in ("typ", "schwere", "text", "nr", "kategorie", "helfer", "helfer_version")}
    return Merkmal.aus_kennzahlen(d["kennzahlen"], **felder, spans=[tuple(map(dt.datetime.fromisoformat, x)) for x in d["spans"]])


class Speicher:
    """Every call opens its own connection: the server answers in several threads."""

    def __init__(self, pfad: str | Path = PFAD):
        self.pfad = Path(pfad)
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._verbinde()) as c:
            c.executescript(SCHEMA)

    def _verbinde(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.pfad, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def _lies(self, sql: str, *werte) -> list[dict]:
        with closing(self._verbinde()) as c:
            return [dict(r) for r in c.execute(sql, werte)]

    def _schreibe(self, sql: str, *werte) -> int:
        with closing(self._verbinde()) as c, c:
            return c.execute(sql, werte).lastrowid

    # --- rounds and cases ---
    def neue_runde(self, helfer: str, version: str, programm: str, grundlagen: str, quellen: list[dict], parameter: dict,
                   faelle: list[dict]) -> int:
        """Store a round completely or not at all. faelle in the order of their rank: quelle, station, merkmal, vergleich,
        vorgaenger; a case equal to its predecessor takes over its verdict."""
        with closing(self._verbinde()) as c, c:
            nummer = c.execute("SELECT COALESCE(MAX(nummer), 0) + 1 FROM runde WHERE helfer = ?", (helfer,)).fetchone()[0]
            runde = c.execute("INSERT INTO runde(helfer, nummer, version, programm, grundlagen, erzeugt_utc, quellen, parameter) "
                              "VALUES(?,?,?,?,?,?,?,?)", (helfer, nummer, version, programm, grundlagen, jetzt(),
                                                          json.dumps(quellen, ensure_ascii=False),
                                                          json.dumps(parameter, ensure_ascii=False))).lastrowid
            for rang, f in enumerate(faelle, 1):
                fall = c.execute("INSERT INTO fall(runde, rang, quelle, station, kategorie, merkmal, vergleich, vorgaenger) "
                                 "VALUES(?,?,?,?,?,?,?,?)", (runde, rang, f["quelle"], f["station"], f["merkmal"]["kategorie"],
                                                             json.dumps(f["merkmal"], ensure_ascii=False), f["vergleich"],
                                                             f["vorgaenger"])).lastrowid
                if f["vergleich"] == "gleich":
                    c.execute("INSERT INTO urteil SELECT ?, urteil, abgrenzung, fehlende_daten, notiz, 1, geaendert_utc FROM urteil "
                              "WHERE fall = ?", (fall, f["vorgaenger"]))
            return runde

    def runden(self, helfer: str) -> list[dict]:
        """Rounds of a helper, the latest first."""
        return [{**r, "quellen": json.loads(r["quellen"]), "parameter": json.loads(r["parameter"])}
                for r in self._lies("SELECT * FROM runde WHERE helfer = ? ORDER BY nummer DESC", helfer)]

    def faelle(self, runde: int) -> list[dict]:
        return [self._fall(r) for r in self._lies(self._FALL + "WHERE f.runde = ? ORDER BY f.rang", runde)]

    def fall(self, fall: int) -> dict | None:
        zeilen = self._lies(self._FALL + "WHERE f.id = ?", fall)
        return self._fall(zeilen[0]) if zeilen else None

    _FALL = ("SELECT f.*, u.urteil, u.abgrenzung, u.fehlende_daten, u.notiz, u.uebernommen, u.geaendert_utc "
             "FROM fall f LEFT JOIN urteil u ON u.fall = f.id ")

    @staticmethod
    def _fall(r: dict) -> dict:
        return {**r, "merkmal": json.loads(r["merkmal"]), "abgrenzung": [x for x in (r["abgrenzung"] or "").split(",") if x],
                "fehlende_daten": r["fehlende_daten"] or "", "notiz": r["notiz"] or "", "uebernommen": bool(r["uebernommen"])}

    # --- input of the page ---
    def urteile(self, fall: int, urteil: str | None, abgrenzung: list[str], fehlende_daten: str, notiz: str) -> None:
        self._schreibe("INSERT OR REPLACE INTO urteil(fall, urteil, abgrenzung, fehlende_daten, notiz, uebernommen, geaendert_utc) "
                       "VALUES(?,?,?,?,?,0,?)", fall, urteil, ",".join(abgrenzung), fehlende_daten, notiz, jetzt())

    def melde_uebersehen(self, helfer: str, runde: int | None, station: int, von: dt.datetime, bis: dt.datetime, lo_hz: float | None,
                         hi_hz: float | None, notiz: str) -> int:
        return self._schreibe("INSERT INTO uebersehen(helfer, runde, station, von_utc, bis_utc, lo_hz, hi_hz, notiz, erfasst_utc) "
                              "VALUES(?,?,?,?,?,?,?,?,?)", helfer, runde, station, von.isoformat(), bis.isoformat(), lo_hz, hi_hz, notiz,
                              jetzt())

    def loesche_uebersehen(self, eintrag: int) -> None:
        self._schreibe("DELETE FROM uebersehen WHERE id = ?", eintrag)

    def uebersehen(self, helfer: str) -> list[dict]:
        return self._lies("SELECT * FROM uebersehen WHERE helfer = ? ORDER BY von_utc", helfer)

    def gesamt(self, helfer: str, runde: int, version: str, urteil: str, begruendung: str) -> None:
        self._schreibe("INSERT INTO gesamturteil(helfer, runde, version, urteil, begruendung, erfasst_utc) VALUES(?,?,?,?,?,?)",
                       helfer, runde, version, urteil, begruendung, jetzt())

    def gesamturteile(self, helfer: str) -> list[dict]:
        """Overall verdicts, the latest first."""
        return self._lies("SELECT * FROM gesamturteil WHERE helfer = ? ORDER BY id DESC", helfer)
