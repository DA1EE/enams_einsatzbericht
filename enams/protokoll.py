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
- Eigener Funkbetrieb am Standort (Kategorie-Art radio_operation der App, Feld funkbetrieb) ist keine Störquelle:
  Der eigene Sender überdeckt die Messung. Aus seinen Eingriffen werden Sperrzeiten (funkbetrieb_zeitraeume), in
  denen die Auswertung keine Merkmale sucht und keine Kennzahlen bildet (Anhang E der Eingriffsdoku).
- Ablage lokal (SQLite im Datenvolume), nicht im Repository: Einträge enthalten Personen und Orte.
- Import aus der Vorlage (CSV, Ortszeit) oder aus dem Export der App „Eingriffsprotokoll und Gerätebuch“ (JSON,
  Format enams-interventions/1 oder Gesamtexport enams-full/1, Schnittstellenspezifikation Anhang G); Kommandozeile: python -m enams.protokoll import <Datei> bzw. python -m enams.protokoll list.
"""
from __future__ import annotations
import argparse, csv, datetime as dt, json, re, sqlite3, sys
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo
from .konfig import abschnitt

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
    funkbetrieb: bool = False           # eigener Sendebetrieb (App: Kategorie-Art radio_operation), keine Störquelle
    unsicherheit_min: int | None = None # Zeitunsicherheit ± Minuten (App: uncertainty_min); None = zeitgenau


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
  erfasst_utc TEXT NOT NULL, geaendert_utc TEXT, geloescht INTEGER NOT NULL DEFAULT 0, uid TEXT,
  funkbetrieb INTEGER NOT NULL DEFAULT 0, unsicherheit_min INTEGER
);
CREATE TABLE IF NOT EXISTS eingriffe_historie (
  id INTEGER PRIMARY KEY, eingriff_id INTEGER NOT NULL, zeitpunkt_utc TEXT NOT NULL,
  person TEXT, aktion TEXT NOT NULL, vorher TEXT
);
CREATE INDEX IF NOT EXISTS eingriffe_zeit ON eingriffe (station, beginn_utc);
CREATE UNIQUE INDEX IF NOT EXISTS eingriffe_uid ON eingriffe (uid);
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
    if e.unsicherheit_min is not None and not 1 <= e.unsicherheit_min <= 1440:
        raise ValueError("Zeitunsicherheit: 1 bis 1440 Minuten oder keine")


def erfasse(conn: sqlite3.Connection, e: Eingriff) -> int:
    """Neuen Eintrag anlegen (auch nachträglich: Beginn darf beliebig in der Vergangenheit liegen)."""
    _pruefen(e)
    jetzt = _jetzt()
    cur = conn.execute("INSERT INTO eingriffe (station, beginn_utc, ende_utc, art, geraet, ort, person, notiz, quelle, erfasst_utc, uid, "
                       "funkbetrieb, unsicherheit_min) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (e.station, _iso(e.beginn_utc), _iso(e.ende_utc), e.art, e.geraet.strip(), e.ort, e.person, e.notiz, e.quelle,
                        _iso(jetzt), e.uid, int(e.funkbetrieb), e.unsicherheit_min))
    conn.execute("INSERT INTO eingriffe_historie (eingriff_id, zeitpunkt_utc, person, aktion) VALUES (?, ?, ?, 'angelegt')",
                 (cur.lastrowid, _iso(jetzt), e.person))
    conn.commit()
    return cur.lastrowid


def aendere(conn: sqlite3.Connection, eingriff_id: int, person: str, **felder) -> None:
    """Eintrag ändern; der alte Stand landet in der Historie. Zeiten als datetime (UTC) übergeben."""
    alt = conn.execute("SELECT * FROM eingriffe WHERE id = ?", (eingriff_id,)).fetchone()
    if alt is None:
        raise KeyError(eingriff_id)
    erlaubt = {"beginn_utc", "ende_utc", "art", "geraet", "ort", "person", "notiz", "funkbetrieb", "unsicherheit_min"}
    if set(felder) - erlaubt:
        raise ValueError(f"Nicht änderbar: {set(felder) - erlaubt}")
    neu = {k: (_iso(v) if isinstance(v, dt.datetime) else int(v) if isinstance(v, bool) else v) for k, v in felder.items()}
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
                    quelle=r["quelle"], id=r.get("id"), erfasst_utc=_zeit(r.get("erfasst_utc")), uid=r.get("uid"),
                    funkbetrieb=bool(r.get("funkbetrieb")), unsicherheit_min=r.get("unsicherheit_min"))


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


def _namensteile(e: Eingriff) -> set[str]:
    """Words of the device name with at least four letters; they can connect two different names."""
    return {w for w in re.findall(r"[^\W\d_]+", geraet_schluessel(e)) if len(w) >= 4}


def schaltpaare(eingriffe: list[Eingriff]) -> list[tuple[Eingriff, Eingriff]]:
    """Zusammengehörige Schaltvorgänge für Diagramme, Schaltfenster und Umkehrtest, nach Beginn sortiert. Die Vorgänge eines
    Geräts werden der Reihe nach zu Paaren verbunden: Beginnt das Gerät mit Einschalten, von Ein nach Aus, beginnt es mit
    Ausschalten, von Aus nach Ein. Ein Vorgang mit unbekanntem Schaltzustand (sonstiges, umgesteckt, verlegt, oder ein
    Eintrag mit Ende, der schon als Bereich erscheint) gehört zu keinem Paar; danach beginnt die Paarbildung neu. Zwei
    gleiche Vorgänge hintereinander (ein, ein) bilden kein Paar; der zweite beginnt neu. Ein Paar zählt nur, wenn beide
    Vorgänge am selben UTC-Tag liegen.

    Danach verbindet sich jeder übrige Vorgang mit dem nächsten übrigen Gegenvorgang am selben UTC-Tag, dessen Gerätename ein
    Wort ab vier Buchstaben mit seinem teilt, z. B. „ungeschirmtes Netzwerkkabel“ aus und „geschirmtes Netzwerkkabel“ ein. Das
    gilt nicht für Funkbetrieb."""
    def selber_tag(a: Eingriff, b: Eingriff) -> bool:
        return a.beginn_utc.astimezone(dt.timezone.utc).date() == b.beginn_utc.astimezone(dt.timezone.utc).date()
    eingriffe = sorted(eingriffe, key=lambda x: x.beginn_utc)
    paare, offen = [], {}
    for e in eingriffe:
        g = geraet_schluessel(e)
        if e.art not in SCHALTEN or e.ende_utc is not None:
            offen.pop(g, None)
            continue
        a = offen.pop(g, None)
        if a is None or a.art == e.art:
            offen[g] = e
        elif selber_tag(a, e):
            paare.append((a, e))
    gepaart = {id(x) for paar in paare for x in paar}
    uebrig = [e for e in eingriffe if e.art in SCHALTEN and e.ende_utc is None and not e.funkbetrieb and id(e) not in gepaart]
    while uebrig:
        a = uebrig.pop(0)
        for b in uebrig:
            if b.art != a.art and selber_tag(a, b) and geraet_schluessel(a) != geraet_schluessel(b) and _namensteile(a) & _namensteile(b):
                uebrig.remove(b)
                paare.append((a, b))
                break
    return sorted(paare, key=lambda x: x[0].beginn_utc)


def schaltfenster(eingriffe: list[Eingriff]) -> list[dict]:
    """Zeitfenster, in denen ein Gerät vor Ort einen bekannten Schaltzustand hatte: zwischen den beiden Vorgängen eines
    Schaltpaars (schaltpaare) und von Beginn bis Ende eines Eintrags mit Ende. zustand ist der Zustand im Fenster
    (eingeschaltet oder ausgeschaltet), buchstaben die Kennung der Vorgänge, z. B. „c₁–c₂“. Eingriffe mit Funkbetrieb
    bilden keine Schaltfenster, sondern Sperrzeiten (funkbetrieb_zeitraeume)."""
    eingriffe = [e for e in eingriffe if not e.funkbetrieb]          # Funkbetrieb: Sperrzeiten (funkbetrieb_zeitraeume)
    fenster = [{"von": a.beginn_utc, "bis": b.beginn_utc, "zustand": a.art, "geraet": a.geraet,
                "buchstaben": f"{a.buchstabe}–{b.buchstabe}"} for a, b in schaltpaare(eingriffe)]
    fenster += [{"von": e.beginn_utc, "bis": e.ende_utc, "zustand": e.art, "geraet": e.geraet, "buchstaben": e.buchstabe}
                for e in eingriffe if e.art in SCHALTEN and e.ende_utc is not None and e.ende_utc > e.beginn_utc]
    return sorted(fenster, key=lambda f: f["von"])


# ---------- Funkbetrieb: Sperrzeiten ----------

FUNKBETRIEB_STANDARD = {"margin_min": 10, "max_open_min": 240}


@dataclass
class Sperrzeit:
    """Zeitraum mit eigenem Funkbetrieb, in dem die Auswertung keine Merkmale sucht und keine Kennzahlen bildet.
    von einschließlich, bis ausschließlich. art: paar (ein bis aus), bereich (Eintrag mit Ende), einzeln (Eingriff
    ohne Schaltung), ohne_ende (ein ohne aus) oder ohne_beginn (aus ohne ein); hinweis nennt fehlende Gegenereignisse."""
    von: dt.datetime
    bis: dt.datetime
    geraet: str
    buchstaben: str
    art: str
    hinweis: str = ""


def funkbetrieb_parameter(cfg: dict | None) -> dict:
    """Parameter aus radio_operation: margin_min (Rand vor und nach jeder Sperrzeit, Minuten) und max_open_min
    (Höchstdauer, wenn das Gegenereignis fehlt)."""
    return abschnitt(cfg, "radio_operation", FUNKBETRIEB_STANDARD)


def funkbetrieb_zeitraeume(eingriffe: list[Eingriff], cfg: dict | None = None) -> list[Sperrzeit]:
    """Sperrzeiten aus den Eingriffen mit funkbetrieb, je Gerät (Kategorie) der Reihe nach:

    - ein … aus: von ein bis aus, auch über max_open_min hinaus (dann mit Hinweis); ein Eintrag mit Ende: von Beginn
      bis Ende;
    - Eingriff ohne Schaltung (sonstiges u. a.): nur um seinen Zeitpunkt;
    - ein ohne aus (Ende nicht protokolliert): bis zum nächsten ein desselben Geräts, höchstens max_open_min;
    - aus ohne ein (Beginn nicht protokolliert): ab höchstens max_open_min vor dem aus.

    Jede Grenze rückt um die Zeitunsicherheit des Eingriffs und um margin_min nach außen. Sortiert nach Beginn."""
    p = funkbetrieb_parameter(cfg)
    rand = dt.timedelta(minutes=float(p["margin_min"]))
    hoechst = dt.timedelta(minutes=float(p["max_open_min"]))
    u = lambda e: dt.timedelta(minutes=e.unsicherheit_min or 0)          # noqa: E731
    name = lambda e: e.buchstabe or "–"                                  # noqa: E731
    gruppen: dict[str, list[Eingriff]] = {}
    for e in sorted((x for x in eingriffe if x.funkbetrieb), key=lambda x: x.beginn_utc):
        gruppen.setdefault(geraet_schluessel(e), []).append(e)
    out: list[Sperrzeit] = []
    for liste in gruppen.values():
        offen: Eingriff | None = None

        def ohne_ende(a: Eingriff, grenze: dt.datetime | None, grund: str) -> None:
            ende = a.beginn_utc + hoechst if grenze is None else min(a.beginn_utc + hoechst, grenze)
            out.append(Sperrzeit(a.beginn_utc - u(a) - rand, ende + rand, a.geraet, name(a), "ohne_ende",
                                 f"{grund}; ausgeblendet bis höchstens {p['max_open_min']:g} min nach dem Einschalten"))

        for e in liste:
            if e.ende_utc is not None:
                if offen:
                    ohne_ende(offen, e.beginn_utc, f"Ende von {name(offen)} nicht protokolliert")
                    offen = None
                out.append(Sperrzeit(e.beginn_utc - u(e) - rand, e.ende_utc + u(e) + rand, e.geraet, name(e), "bereich"))
            elif e.art == "eingeschaltet":
                if offen:
                    ohne_ende(offen, e.beginn_utc, f"zweimal eingeschaltet ({name(offen)}, {name(e)}), Ende von {name(offen)} nicht protokolliert")
                offen = e
            elif e.art == "ausgeschaltet":
                if offen:
                    lang = e.beginn_utc - offen.beginn_utc > hoechst
                    out.append(Sperrzeit(offen.beginn_utc - u(offen) - rand, e.beginn_utc + u(e) + rand, e.geraet,
                                         f"{name(offen)}–{name(e)}", "paar",
                                         f"länger als {p['max_open_min']:g} min; bitte Ein- und Ausschalten prüfen" if lang else ""))
                    offen = None
                else:
                    out.append(Sperrzeit(e.beginn_utc - hoechst - rand, e.beginn_utc + u(e) + rand, e.geraet, name(e), "ohne_beginn",
                                         f"Beginn vor {name(e)} nicht protokolliert; ausgeblendet ab höchstens "
                                         f"{p['max_open_min']:g} min vor dem Ausschalten"))
            else:
                out.append(Sperrzeit(e.beginn_utc - u(e) - rand, e.beginn_utc + u(e) + rand, e.geraet, name(e), "einzeln"))
        if offen:
            ohne_ende(offen, None, f"Ende von {name(offen)} nicht protokolliert")
    return sorted(out, key=lambda s: (s.von, s.bis))


def gesperrte_messungen(zeiten, sperren: list[Sperrzeit]) -> set[dt.datetime]:
    """Messzeitpunkte, die in einer Sperrzeit liegen (von ≤ t < bis)."""
    return {t for t in zeiten if any(s.von <= t < s.bis for s in sperren)}


def protokollstand(conn: sqlite3.Connection, station: int) -> str | None:
    """Zeitpunkt der letzten Erfassung oder Änderung; steht im Bericht ("Protokollstand")."""
    r = conn.execute("SELECT MAX(COALESCE(geaendert_utc, erfasst_utc)) FROM eingriffe WHERE station = ?", (station,)).fetchone()
    return r[0]


# ---------- Vorlage und Import (Papier oder Tabelle während des Einsatzes) ----------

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


RADIO_OPERATION = "radio_operation"


def _aus_app(eintrag: dict, station: int, kategorien: dict[str, str], arten: dict[str, str] | None = None) -> Eingriff:
    """Ein Eingriff der App ist ein einzelner Schaltvorgang: Zeitpunkt, Schaltung, Kategorie (→ Gerät), Beschreibung.
    Die Zeitunsicherheit steht in der Notiz und in unsicherheit_min. Die Art der Kategorie (App ab 0.4.0: category_kind
    am Eingriff, im Gesamtexport kind an der Kategorie) setzt funkbetrieb; fehlt sie, ist es keiner.
    Format und Werte hat das JSON-Schema bereits geprüft."""
    from .quellen.app_export import zeit, ExportFehler
    kategorie = eintrag.get("category") or kategorien.get(eintrag["category_uid"])
    if not kategorie:
        raise ExportFehler(f"Eingriff {eintrag['uid']}: Kategorie {eintrag['category_uid']} fehlt im Export")
    notiz = eintrag["description"].strip()
    if eintrag.get("uncertainty_min"):
        notiz = f"{notiz} (Zeit unsicher ± {eintrag['uncertainty_min']} min)"
    art = eintrag.get("category_kind") or (arten or {}).get(eintrag["category_uid"])
    return Eingriff(station=station, beginn_utc=zeit(eintrag["occurred_utc"]), art=SCHALTUNG[eintrag["switching"]],
                    geraet=kategorie.strip(), notiz=notiz, quelle="import", uid=eintrag["uid"],
                    funkbetrieb=art == RADIO_OPERATION, unsicherheit_min=eintrag.get("uncertainty_min"))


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
    arten = {k["uid"]: k.get("kind") for k in daten.get("categories", [])}
    ax.doppelte_uids(daten["interventions"], "Eingriff")
    eintraege = [(x, _aus_app(x, st, kategorien, arten)) for x in daten["interventions"]]     # erst alles prüfen, dann schreiben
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
            neu = {"beginn_utc": _iso(e.beginn_utc), "art": e.art, "geraet": e.geraet, "notiz": e.notiz,
                   "funkbetrieb": int(e.funkbetrieb), "unsicherheit_min": e.unsicherheit_min}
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
                ids = importiere_csv(conn, a.datei, a.station, cfg["intervention_log"]["entry_timezone"])
                print(f"{a.datei.name} -> {db}: neu {len(ids)}")
        else:
            von = dt.datetime.combine(a.von, dt.time(), dt.timezone.utc)
            bis = dt.datetime.combine(a.bis + dt.timedelta(days=1), dt.time(), dt.timezone.utc)
            for e in fuer_zeitraum(conn, a.station, von, bis):
                ende = f" bis {e.ende_utc:%d.%m. %H:%M}" if e.ende_utc else ""
                print(f"{e.buchstabe:>3}  {e.beginn_utc:%d.%m.%Y %H:%M} UTC{ende}  {e.art:<13} {e.geraet}"
                      + (" [Funkbetrieb]" if e.funkbetrieb else "") + (f" – {e.notiz}" if e.notiz else ""))
    except ValueError as f:
        print(f"Fehler: {f}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
