"""Änderungshistorie eines Berichts (Abschnitt 8, Architektur 7g) – ähnlich einem git commit.

Jede Version eines Berichts trägt die vollständige Historie im Protokoll (Schlüssel „historie“): die Einträge der
Vorgängerversion plus einen eigenen mit Version, Erstellzeit, Programm- und Template-Version und der Beschreibung
der Änderung. Die Vorgängerversion wird über ihr Protokoll gefunden (gleiche Bericht-ID, Version − 1).

Die Beschreibung kommt wie bei git aus -m/--message oder -F/--message-file; fehlt sie, öffnet sich ein Texteditor
(ENAMS_EDITOR, VISUAL, EDITOR, sonst nano bzw. vi) mit einer Vorlage, bevor der Bericht gebaut wird. Zeilen mit „#“
am Anfang sind Kommentare und werden entfernt; bleibt nichts übrig, bricht die Erzeugung ab.
"""
from __future__ import annotations
import datetime as dt, json, os, re, shlex, shutil, subprocess, tempfile, uuid
from pathlib import Path

ERSTERSTELLUNG = "Ersterstellung"
NICHT_DOKUMENTIERT = "nicht dokumentiert (erzeugt vor Einführung der Änderungshistorie)"
_VERSION = re.compile(r"_v(\d+)_Protokoll\.json$")


class HistorieFehler(ValueError):
    pass


def eintrag(version: int, erstellt_utc: dt.datetime, programm: str, vorlage: str, aenderung: str) -> dict:
    return {"version": version, "erstellt_utc": erstellt_utc.isoformat(), "programm": programm, "vorlage": vorlage,
            "aenderung": aenderung}


def aus_protokoll(protokoll: dict) -> list[dict]:
    """Historie einer gespeicherten Version; ältere Protokolle ohne Historie ergeben einen rekonstruierten Eintrag."""
    if protokoll.get("historie"):
        return [dict(e) for e in protokoll["historie"]]
    v = int(protokoll["version"])
    return [{"version": v, "erstellt_utc": protokoll.get("erzeugt_utc", ""), "programm": protokoll.get("programm", ""),
             "vorlage": protokoll.get("vorlage", ""), "aenderung": ERSTERSTELLUNG if v == 1 else NICHT_DOKUMENTIERT}]


def protokolle(ordner: Path) -> list[tuple[Path, dict]]:
    """All report protocols in the folder, sorted by file name. The report ID is taken from the protocol, because the file name
    rarely contains it; the version must match the name. Unreadable files, e.g. of a cancelled run, are skipped."""
    out = []
    for pfad in sorted(Path(ordner).glob("*_Protokoll.json")):   # empty if the folder does not exist
        if not (m := _VERSION.search(pfad.name)):
            continue
        try:
            p = json.loads(pfad.read_text(encoding="utf-8"))
            if p.get("bericht_id") and int(p.get("version") or 0) == int(m.group(1)):
                out.append((pfad, p))
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return out


def versionen(ordner: Path, bericht_id: uuid.UUID) -> dict[int, tuple[Path, dict]]:
    """Gespeicherte Versionen eines Berichts im Ordner: Version -> (Protokolldatei, Protokoll)."""
    out: dict[int, tuple[Path, dict]] = {}
    for pfad, p in protokolle(ordner):
        if p["bericht_id"] == str(bericht_id):
            v = int(p["version"])
            if v not in out or p.get("erzeugt_utc", "") > out[v][1].get("erzeugt_utc", ""):
                out[v] = (pfad, p)
    return out


def lade_vorgaenger(pfad: Path, bericht_id: uuid.UUID | None) -> dict:
    """Protokoll einer Vorgängerversion aus einer angegebenen Datei, mit Prüfung der Bericht-ID."""
    p = json.loads(Path(pfad).read_text(encoding="utf-8"))
    if "bericht_id" not in p or "version" not in p:
        raise HistorieFehler(f"{pfad} ist kein Berichtsprotokoll (bericht_id, version fehlen)")
    if bericht_id is not None and p["bericht_id"] != str(bericht_id):
        raise HistorieFehler(f"{pfad} gehört zu Bericht {p['bericht_id']}, nicht zu {bericht_id}")
    return p


def bereinige(text: str) -> str:
    """Kommentarzeilen (#) entfernen, Leerraum am Zeilenende und leere Zeilen am Anfang und Ende kürzen."""
    zeilen = [z.rstrip() for z in text.replace("\r\n", "\n").split("\n") if not z.startswith("#")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(zeilen)).strip("\n")


def editor_vorlage(bericht_id: uuid.UUID, version: int, bisher: list[dict]) -> str:
    zeilen = ["", "# Bitte beschreiben Sie die Änderungen dieser Berichtsversion. Zeilen, die mit „#“ beginnen,",
              "# werden ignoriert. Ist die Beschreibung leer, wird der Bericht nicht erzeugt.",
              "# Erste Zeile: kurze Zusammenfassung; nach einer Leerzeile Einzelheiten.", "#",
              f"# Bericht-ID: {bericht_id}", f"# Neue Version: {version}", "#", "# Bisherige Änderungshistorie:"]
    for e in bisher:
        text = e["aenderung"].splitlines() or [""]
        zeilen.append(f"#   v{e['version']}  {e['erstellt_utc'][:16].replace('T', ' ')} UTC  {text[0]}")
        zeilen += [f"#        {z}" for z in text[1:]]
    return "\n".join(zeilen) + "\n"


def editor_befehl(umgebung=os.environ) -> list[str] | None:
    for var in ("ENAMS_EDITOR", "VISUAL", "EDITOR"):
        if umgebung.get(var, "").strip():
            return shlex.split(umgebung[var])
    for name in ("nano", "vi"):
        if shutil.which(name):
            return [name]
    return None


def per_editor(vorlage: str, befehl: list[str]) -> str:
    """Vorlage in einer temporären Datei im Editor öffnen, Ergebnis bereinigt zurückgeben."""
    fd, name = tempfile.mkstemp(prefix="ENAMS_AENDERUNG_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(vorlage)
        try:
            r = subprocess.run([*befehl, name])
        except FileNotFoundError:
            raise HistorieFehler(f"Editor „{befehl[0]}“ nicht gefunden; bitte ENAMS_EDITOR setzen oder -m verwenden")
        if r.returncode != 0:
            raise HistorieFehler(f"Editor „{' '.join(befehl)}“ mit Fehlercode {r.returncode} beendet; Bericht nicht erzeugt")
        return bereinige(Path(name).read_text(encoding="utf-8"))
    finally:
        os.unlink(name)
