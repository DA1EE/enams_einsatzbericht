"""Eingriffsprotokoll vor Ort: was die Person am Standort an- oder ausgeschaltet hat (z. B. zur Störungssuche).

- Einträge sind jederzeit erfass- und änderbar, auch nachträglich. Jede Änderung wird mit Zeitpunkt,
  Person und altem Stand in einer Historie festgehalten, damit ein früher erzeugter Bericht nachvollziehbar bleibt.
- Zeiten werden in UTC gespeichert. Erfasst wird meist in Ortszeit; die Umrechnung übernimmt das Programm
  (Zeitzone je Eintrag, Default Europe/Berlin), auch über die Sommerzeitumstellung hinweg.
- In Diagrammen erscheinen Eingriffe mit Kleinbuchstaben (a, b, ... z, aa, ab ...), Merkmale mit Zahlen;
  Großbuchstaben sind den Störbildern vorbehalten (Architektur 7k). Eingriffe am selben Gerät tragen denselben
  Buchstaben mit tiefgestellter Nummer (a₁, a₂ ...); zusammengehörige Schaltvorgänge am selben UTC-Tag verbindet
  in den Diagrammen eine gestrichelte Linie (schaltpaare). Die Zeit zwischen den Vorgängen eines Paars ist ein
  Schaltfenster (schaltfenster); die KI-Eingabe nennt je Merkmal und Störbild die Fenster, in die es fällt.
- Ablage lokal (SQLite im Datenvolume), nicht im Repository: Einträge enthalten Personen und Orte.
- Import aus der Vorlage (CSV, Ortszeit) oder aus dem Export der App „Eingriffsprotokoll und Gerätebuch“ (JSON,
  Format enams-interventions/1 oder Gesamtexport enams-full/1, Schnittstellenspezifikation Anhang G); Kommandozeile: python -m enams.protokoll import <Datei> bzw. python -m enams.protokoll list.
"""
from __future__ import annotations
import argparse, csv, datetime as dt, io, json, sqlite3, sys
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
    uid: str | None = None              # Kennung aus der App (JSON-Import), verhindert Doppel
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
  erfasst_utc TEXT NOT NULL, geaendert_utc TEXT, geloescht INTEGER NOT NULL DEFAULT 0, uid TEXT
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
    if "uid" not in {r["name"] for r in conn.execute("PRAGMA table_info(eingriffe)")}:     # Ablage vor dem JSON-Import
        conn.execute("ALTER TABLE eingriffe ADD COLUMN uid TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS eingriffe_uid ON eingriffe (uid)")
    conn.commit()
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
    cur = conn.execute("INSERT INTO eingriffe (station, beginn_utc, ende_utc, art, geraet, ort, person, notiz, quelle, erfasst_utc, uid) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (e.station, _iso(e.beginn_utc), _iso(e.ende_utc), e.art, e.geraet.strip(), e.ort, e.person, e.notiz, e.quelle,
                        _iso(jetzt), e.uid))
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
                    quelle=r["quelle"], id=r.get("id"), erfasst_utc=_zeit(r.get("erfasst_utc")), uid=r.get("uid"))


def fuer_zeitraum(conn: sqlite3.Connection, station: int, von: dt.datetime, bis: dt.datetime) -> list[Eingriff]:
    """Eingriffe, die den Zeitraum berühren, chronologisch und gekennzeichnet (kennzeichnen: a, b₁, b₂, c ...)."""
    zeilen = conn.execute("SELECT * FROM eingriffe WHERE station = ? AND geloescht = 0 AND beginn_utc < ? "
                          "AND COALESCE(ende_utc, beginn_utc) >= ? ORDER BY beginn_utc, id", (station, _iso(bis), _iso(von))).fetchall()
    out = [_aus_zeile(z) for z in zeilen]
    kennzeichnen(out)
    return out


TIEF = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def geraet_schluessel(e: Eingriff) -> str:
    """Eingriffe gehören zum selben Gerät, wenn die Angabe Gerät (in der App: Kategorie) bis auf Leerzeichen und
    Groß-/Kleinschreibung gleich ist."""
    return " ".join(e.geraet.split()).casefold()


def kennzeichnen(eingriffe: list[Eingriff]) -> None:
    """Kennung je Eingriff (Liste chronologisch): ein Kleinbuchstabe je Gerät in der Reihenfolge seines ersten Eingriffs;
    hat ein Gerät mehrere Eingriffe, unterscheidet sie eine tiefgestellte Nummer in zeitlicher Folge (a₁, a₂, b, c₁ …)."""
    gruppen: dict[str, list[Eingriff]] = {}
    for e in eingriffe:
        gruppen.setdefault(geraet_schluessel(e), []).append(e)
    for i, gruppe in enumerate(gruppen.values(), 1):
        for j, e in enumerate(gruppe, 1):
            e.buchstabe = buchstabe(i) + (str(j).translate(TIEF) if len(gruppe) > 1 else "")


SCHALTEN = ("eingeschaltet", "ausgeschaltet")


def schaltpaare(eingriffe: list[Eingriff]) -> list[tuple[Eingriff, Eingriff]]:
    """Zusammengehörige Schaltvorgänge je Gerät für die Verbindungslinie in den Diagrammen. Die Vorgänge eines Geräts
    werden der Reihe nach zu Paaren verbunden: Beginnt das Gerät mit Einschalten, von Ein nach Aus, beginnt es mit
    Ausschalten, von Aus nach Ein. Ein Vorgang mit unbekanntem Schaltzustand (sonstiges, umgesteckt, verlegt, oder ein
    Eintrag mit Ende, der schon als Bereich erscheint) gehört zu keinem Paar; danach beginnt die Paarbildung neu. Zwei
    gleiche Vorgänge hintereinander (ein, ein) bilden kein Paar; der zweite beginnt neu. Ein Paar zählt nur, wenn beide
    Vorgänge am selben UTC-Tag liegen."""
    paare, offen = [], {}
    for e in sorted(eingriffe, key=lambda x: x.beginn_utc):
        g = geraet_schluessel(e)
        if e.art not in SCHALTEN or e.ende_utc is not None:
            offen.pop(g, None)
            continue
        a = offen.pop(g, None)
        if a is None or a.art == e.art:
            offen[g] = e
        elif a.beginn_utc.astimezone(dt.timezone.utc).date() == e.beginn_utc.astimezone(dt.timezone.utc).date():
            paare.append((a, e))
    return paare


def schaltfenster(eingriffe: list[Eingriff]) -> list[dict]:
    """Zeitfenster, in denen ein Gerät vor Ort einen bekannten Schaltzustand hatte: zwischen den beiden Vorgängen eines
    Schaltpaars (schaltpaare) und von Beginn bis Ende eines Eintrags mit Ende. zustand ist der Zustand im Fenster
    (eingeschaltet oder ausgeschaltet), buchstaben die Kennung der Vorgänge, z. B. „c₁–c₂“."""
    fenster = [{"von": a.beginn_utc, "bis": b.beginn_utc, "zustand": a.art, "geraet": a.geraet,
                "buchstaben": f"{a.buchstabe}–{b.buchstabe}"} for a, b in schaltpaare(eingriffe)]
    fenster += [{"von": e.beginn_utc, "bis": e.ende_utc, "zustand": e.art, "geraet": e.geraet, "buchstaben": e.buchstabe}
                for e in eingriffe if e.art in SCHALTEN and e.ende_utc is not None and e.ende_utc > e.beginn_utc]
    return sorted(fenster, key=lambda f: f["von"])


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


# ---------- Import aus der App „Eingriffsprotokoll und Gerätebuch“ (JSON) ----------

JSON_FORMATE = ("enams-interventions/1", "enams-full/1")
SCHALTUNG = {"on": "eingeschaltet", "off": "ausgeschaltet", "undefined": "sonstiges"}
ZAEHLER = ("neu", "geaendert", "storniert", "entfernt", "unveraendert", "uebersprungen")


def _aus_app(eintrag: dict, station: int, kategorien: dict[str, str]) -> Eingriff:
    """Ein Eingriff der App ist ein einzelner Schaltvorgang: Zeitpunkt, Schaltung, Kategorie (→ Gerät), Beschreibung.
    Die Zeitunsicherheit steht in der Notiz. Format und Werte hat das JSON-Schema bereits geprüft."""
    from .quellen.app_export import zeit, ExportFehler
    kategorie = eintrag.get("category") or kategorien.get(eintrag["category_uid"])
    if not kategorie:
        raise ExportFehler(f"Eingriff {eintrag['uid']}: Kategorie {eintrag['category_uid']} fehlt im Export")
    notiz = eintrag["description"].strip()
    if eintrag.get("uncertainty_min"):
        notiz = f"{notiz} (Zeit unsicher ± {eintrag['uncertainty_min']} min)"
    return Eingriff(station=station, beginn_utc=zeit(eintrag["occurred_utc"]), art=SCHALTUNG[eintrag["switching"]],
                    geraet=kategorie.strip(), notiz=notiz, quelle="import", uid=eintrag["uid"])


def importiere_json(conn: sqlite3.Connection, pfad: str | Path, station: int | None = None) -> dict:
    """Export der App einlesen: enams-interventions/1 (Eingriffe) oder enams-full/1 (Gesamtexport); beide werden gegen
    ihr JSON-Schema geprüft. Je uid ein Eintrag: neu angelegt, bei geänderten Angaben geändert (alter Stand in der
    Historie), bei Storno (cancelled_utc) als gelöscht markiert. Ein Export ist eine Momentaufnahme seines Zeitraums
    (G.9): Früher importierte Eingriffe der Station in diesem Zeitraum, die im Export fehlen, wurden in der App gelöscht
    und werden hier als gelöscht markiert (entfernt). Erneuter Import derselben Datei ändert nichts.
    station: Kontrolle; Pflicht, wenn der Export keine Station enthält (in der App keine Geräteangaben).
    Rückgabe: Zähler neu, geaendert, storniert, entfernt, unveraendert, uebersprungen (storniert und nie importiert
    oder im Protokoll bereits gelöscht)."""
    from .quellen import app_export as ax
    daten = ax.lese(pfad, JSON_FORMATE)
    st = ax.station(daten)
    if st is None and station is None:
        raise ValueError("Der Export enthält keine Station (in der App sind keine Geräteangaben erfasst); bitte --station angeben")
    if station is not None and st not in (None, station):
        raise ValueError(f"Export gehört zu Station {st}, erwartet {station}")
    st = st if st is not None else station
    kategorien = {k["uid"]: k["name"] for k in daten.get("categories", [])}
    ax.doppelte_uids(daten["interventions"], "Eingriff")
    eintraege = [(x, _aus_app(x, st, kategorien)) for x in daten["interventions"]]     # erst alles prüfen, dann schreiben
    zaehler = dict.fromkeys(ZAEHLER, 0)
    for roh, e in eintraege:
        alt = conn.execute("SELECT * FROM eingriffe WHERE uid = ?", (e.uid,)).fetchone()
        if alt is not None and alt["station"] != st:
            raise ValueError(f"Eintrag {e.uid} gehört im Protokoll zu Station {alt['station']}")
        if roh["cancelled_utc"] is not None:
            if alt is not None and not alt["geloescht"]:
                loesche(conn, alt["id"], "import")
                zaehler["storniert"] += 1
            else:
                zaehler["uebersprungen"] += 1
        elif alt is None:
            erfasse(conn, e)
            zaehler["neu"] += 1
        elif alt["geloescht"]:
            zaehler["uebersprungen"] += 1
        else:
            neu = {"beginn_utc": _iso(e.beginn_utc), "art": e.art, "geraet": e.geraet, "notiz": e.notiz}
            diff = {k: v for k, v in neu.items() if alt[k] != v}
            if diff:
                aendere(conn, alt["id"], "import", **{k: (e.beginn_utc if k == "beginn_utc" else v) for k, v in diff.items()})
                zaehler["geaendert"] += 1
            else:
                zaehler["unveraendert"] += 1
    if daten["format"] == "enams-full/1":                # Gesamtexport: alle Eingriffe, auch stornierte
        sql, zeitraum = "", ()
    else:
        sql, zeitraum = " AND beginn_utc >= ? AND beginn_utc <= ?", (daten["period"]["from"], daten["period"]["to"])
    im_export = {e.uid for _, e in eintraege}
    for z in conn.execute("SELECT id, uid FROM eingriffe WHERE station = ? AND geloescht = 0 AND uid IS NOT NULL"
                          + sql, (st, *zeitraum)).fetchall():
        if z["uid"] not in im_export:
            loesche(conn, z["id"], "import")
            zaehler["entfernt"] += 1
    return zaehler


# ---------- Kommandozeile ----------

def main(argv=None) -> int:
    from .konfig import lade, WURZEL
    ap = argparse.ArgumentParser(prog="python -m enams.protokoll", description="Eingriffsprotokoll: Import und Liste")
    ap.add_argument("--database", dest="datenbank", metavar="FILE", type=Path, help="SQLite-Datei, Default aus der Konfiguration (intervention_log.database)")
    sub = ap.add_subparsers(dest="befehl", required=True)
    imp = sub.add_parser("import", help="Export der App (enams-interventions/1 oder enams-full/1, .json) oder ausgefüllte Vorlage (.csv) einlesen")
    imp.add_argument("datei", type=Path, metavar="file")
    imp.add_argument("--station", type=int, help="bei .json zur Kontrolle (Pflicht, wenn der Export keine Station enthält), bei .csv Pflicht")
    lst = sub.add_parser("list", help="Eingriffe eines Zeitraums mit Buchstaben wie im Bericht")
    lst.add_argument("--station", type=int, required=True)
    lst.add_argument("--from", dest="von", metavar="DATE", type=dt.date.fromisoformat, required=True, help="erster Tag (UTC), JJJJ-MM-TT")
    lst.add_argument("--to", dest="bis", metavar="DATE", type=dt.date.fromisoformat, required=True, help="letzter Tag (UTC), einschließlich")
    a = ap.parse_args(argv)
    cfg = lade()
    db = a.datenbank or WURZEL / cfg["intervention_log"]["database"]
    conn = oeffne(db)
    try:
        if a.befehl == "import":
            if a.datei.suffix.lower() == ".json":
                z = importiere_json(conn, a.datei, a.station)
                print(f"{a.datei.name} -> {db}: " + ", ".join(f"{k} {v}" for k, v in z.items()))
            else:
                if a.station is None:
                    ap.error("--station ist beim CSV-Import Pflicht")
                ids = importiere_csv(conn, a.datei, a.station, cfg["intervention_log"].get("entry_timezone", "Europe/Berlin"))
                print(f"{a.datei.name} -> {db}: neu {len(ids)}")
        else:
            von = dt.datetime.combine(a.von, dt.time(), dt.timezone.utc)
            bis = dt.datetime.combine(a.bis + dt.timedelta(days=1), dt.time(), dt.timezone.utc)
            for e in fuer_zeitraum(conn, a.station, von, bis):
                ende = f" bis {e.ende_utc:%d.%m. %H:%M}" if e.ende_utc else ""
                print(f"{e.buchstabe:>3}  {e.beginn_utc:%d.%m.%Y %H:%M} UTC{ende}  {e.art:<13} {e.geraet}"
                      + (f" – {e.notiz}" if e.notiz else ""))
    except ValueError as f:
        print(f"Fehler: {f}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
