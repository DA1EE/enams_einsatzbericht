"""Server der Weboberfläche: Auswahllisten (Gerätebücher, Einsätze, Exporte mit Eingriffen, Berichte, Sprachmodelle),
Befehl aus dem Formular, Lauf von python -m enams.bericht im Hintergrund mit Live-Ausgabe.

Standard: nur 127.0.0.1. Im Netz (z. B. im Container, --host 0.0.0.0) nur für Rechner aus --allowed-networks.
Gegen Aufrufe aus anderen Webseiten im selben Browser: Host muss localhost, eine IP-Adresse oder ein mit --hostname
genannter Name sein (DNS-Rebinding), POST nur als JSON und vom selben Ursprung (CSRF). Mit --browse-root sind nur
Pfade in diesen Ordnern erlaubt, und die Seite wählt Ordner und Dateien selbst statt im Dateidialog des Systems.
Dateien liefert der Server nur als Berichtsdateien aus den Ausgabeordnern.
"""
from __future__ import annotations
import datetime as dt, fnmatch, ipaddress, json, mimetypes, os, re, shlex, shutil, signal, socket, subprocess, sys, \
    threading, time, uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
from ..konfig import DEFAULT_PFAD, LOKAL_PFAD, WURZEL, lade

SEITE = Path(__file__).with_name("seite.html")
STANDARD_PORT = 8765
ZEITRAEUME = ("einsatz", "datum", "wochen", "vorgaenger")
_PROTOKOLL = re.compile(r"_(?P<id>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})_v(?P<v>\d+)_Protokoll\.json$")
_BERICHTSDATEI = re.compile(r"_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}_v\d+_"
                            r"((Bericht|Anhang)\.(pdf|html)|Protokoll\.json|Pruefsummen\.sha256|Rohdaten\.zip|(Wetter|Kp|Gewitter)-[a-z-]+\.json)$")
_DATEI_ZEILE = re.compile(r"^  (?P<art>\w+)\s+(?P<pfad>/.+)$")       # „  pdf          /…/Bericht.pdf“ am Ende eines Laufs


class Eingabefehler(ValueError):
    """Unvollständiges oder ungültiges Formular; Text für die Seite."""


# ---------- Voreinstellungen ----------

def konfig() -> dict:
    return lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)


def env_datei(pfad: Path = WURZEL / ".env") -> dict[str, str]:
    """KEY=VALUE aus .env (wie make sie liest), damit ENAMS_TESTDATEN auch ohne make als Vorschlag dient."""
    werte = {}
    try:
        zeilen = Path(pfad).read_text(encoding="utf-8").splitlines()
    except OSError:
        return werte
    for zeile in zeilen:
        zeile = zeile.strip()
        if zeile and not zeile.startswith("#") and "=" in zeile:
            k, v = zeile.split("=", 1)
            werte[k.strip().removeprefix("export ").strip()] = v.strip().strip("'\"")
    return werte


def standard_tageszips() -> str:
    return os.environ.get("ENAMS_TESTDATEN") or env_datei().get("ENAMS_TESTDATEN") or ""


def standard_ausgabe() -> Path:
    from ..bericht.erzeugen import standard_ausgabe as ausgabe   # gleiche Regel wie die Kommandozeile
    return ausgabe()


def heute_utc() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def optionen(cfg: dict | None = None, wurzeln: list[Path] | None = None) -> dict:
    """Alles, was das Formular zum Start braucht; dialog = system (Dateidialog des Rechners) oder seite (Auswahl in der
    Seite, nur in den freigegebenen Ordnern)."""
    from ..bericht import ki
    cfg = cfg or konfig()
    standard = ki.auswahl(cfg)
    modelle = [{"name": n, "anbieter": m.get("provider") or "anthropic", "modell": m.get("model") or "",
                "aktiv": bool(m.get("enabled", True)), "standard": n == standard}
               for n, m in sorted(ki.modelle(cfg).items())]
    bericht = cfg.get("report") or {}
    return {"tageszips": standard_tageszips(), "ausgabe": str(standard_ausgabe()), "modelle": modelle,
            "ki_aktiv": bool((cfg.get("language_model") or {}).get("enabled", True)),
            "baender": list(bericht.get("bands") or []), "alle_baender": list(cfg.get("bands_khz") or {}),
            "rohdaten": bool(bericht.get("raw_data_zip_manual", False)), "heute_utc": heute_utc().isoformat(),
            "schlafsperre": shutil.which("systemd-inhibit") is not None,
            "dialog": "seite" if wurzeln else "system", "wurzeln": [str(w) for w in wurzeln or []]}


# ---------- Freigegebene Ordner (--browse-root) ----------

def innerhalb(pfad: str | Path, wurzeln: list[Path]) -> bool:
    """Liegt der Pfad (nach Auflösen von .. und Links) in einem der Ordner?"""
    try:
        echt = Path(pfad).expanduser().resolve()
    except (OSError, RuntimeError):
        return False
    return any(echt == w or w in echt.parents for w in wurzeln)


def _nur_in_wurzeln(wurzeln: list[Path] | None, **pfade: str) -> None:
    if not wurzeln:
        return
    for name, pfad in pfade.items():
        if pfad and not innerhalb(pfad, wurzeln):
            raise Eingabefehler(f"{name}: {pfad} liegt nicht in den freigegebenen Ordnern "
                                f"({', '.join(map(str, wurzeln))}).")


def ordnerliste(pfad: str, feld: str, wurzeln: list[Path]) -> dict:
    """Inhalt eines Ordners für die Auswahl in der Seite: Unterordner und (für Dateifelder) passende Dateien.
    Ohne Pfad die freigegebenen Ordner selbst; nie etwas außerhalb davon."""
    if feld not in DIALOGE:
        raise Eingabefehler(f"Keine Auswahl für „{feld}“.")
    art, titel, filter_ = DIALOGE[feld]
    kopf = {"titel": titel, "art": art, "filter": filter_[0] if filter_ else None}
    if not pfad:
        return {**kopf, "pfad": "", "oben": None,
                "eintraege": [{"name": str(w), "pfad": str(w), "ordner": True} for w in wurzeln if w.is_dir()]}
    ordner = Path(pfad).expanduser().resolve()
    if ordner.is_file():
        ordner = ordner.parent
    if not ordner.is_dir() or not innerhalb(ordner, wurzeln):
        raise Eingabefehler(f"{pfad} liegt nicht in den freigegebenen Ordnern.")
    muster = filter_[1].split() if filter_ else []
    eintraege = []
    for kind in sorted(ordner.iterdir(), key=lambda x: (not x.is_dir(), x.name.casefold())):
        if kind.name.startswith("."):
            continue
        if kind.is_dir():
            eintraege.append({"name": kind.name, "pfad": str(kind), "ordner": True})
        elif art == "datei" and any(fnmatch.fnmatch(kind.name, m) for m in muster):
            eintraege.append({"name": kind.name, "pfad": str(kind), "ordner": False})
    oben = "" if ordner in wurzeln or not innerhalb(ordner.parent, wurzeln) else str(ordner.parent)
    return {**kopf, "pfad": str(ordner), "oben": oben, "eintraege": eintraege[:2000]}


# ---------- Auswahllisten ----------

EINGRIFFE_MUSTER = ("enams-interventions_*.json", "enams-full_*.json")   # Exporte der App mit Eingriffen


def _exporte(tageszips: str, wurzeln: list[Path] | None, dateimuster: tuple[str, ...]) -> list[dict] | None:
    """Exporte der App im Ordner der Tages-ZIPs und den beiden Ordnern darüber (mit freigegebenen Ordnern: in diesen),
    der neueste (created_utc) zuerst. None, wenn der Ordner der Tages-ZIPs fehlt oder nicht freigegeben ist."""
    ordner = Path(tageszips).expanduser() if tageszips else None
    if ordner is None or not ordner.is_dir() or (wurzeln and not innerhalb(ordner, wurzeln)):
        return None
    dateien, gesehen = [], set()
    orte = [ordner, *wurzeln] if wurzeln else [ordner, *list(ordner.resolve().parents)[:2]]
    for ort in orte:
        for muster in dateimuster:
            for p in sorted(ort.glob(muster)):
                if p.resolve() in gesehen:
                    continue
                gesehen.add(p.resolve())
                try:
                    erstellt = str(json.loads(p.read_text(encoding="utf-8")).get("created_utc") or "")
                except (OSError, ValueError, AttributeError):
                    erstellt = ""
                dateien.append({"pfad": str(p), "name": p.name, "ordner": str(ort), "erstellt": erstellt})
    dateien.sort(key=lambda d: (d["erstellt"], d["name"]), reverse=True)
    return dateien


def geraetebuecher(tageszips: str, wurzeln: list[Path] | None = None) -> dict:
    """Gerätebücher (Exporte der App), der neueste zuerst. standard = der, den die Kommandozeile ohne --equipment-log
    nähme."""
    from ..quellen.geraetebuch import DATEIMUSTER, finde_geraetebuch
    dateien = _exporte(tageszips, wurzeln, DATEIMUSTER)
    if dateien is None:
        return {"dateien": [], "standard": None}
    standard = finde_geraetebuch(Path(tageszips).expanduser())
    return {"dateien": dateien, "standard": str(standard) if standard else None}


def eingriffsdateien(tageszips: str, wurzeln: list[Path] | None = None) -> dict:
    """Exporte der App mit Eingriffen (enams-interventions_*.json, Gesamtexport enams-full_*.json), der neueste zuerst."""
    return {"dateien": _exporte(tageszips, wurzeln, EINGRIFFE_MUSTER) or []}


def eingriffe(pfad: str, wurzeln: list[Path] | None = None) -> dict:
    """Inhalt eines Exports mit Eingriffen für den Hinweis in der Seite: Format, Station, Zahl der Eingriffe (gültige und
    stornierte), Zeitraum (None beim Gesamtexport: alle Eingriffe) und Zeitpunkt des Exports. Geprüft wie beim Import."""
    from ..protokoll import JSON_FORMATE
    from ..quellen import app_export as ax
    _nur_in_wurzeln(wurzeln, Eingriffe=pfad)
    if not pfad or not Path(pfad).expanduser().is_file():
        raise Eingabefehler(f"Datei mit Eingriffen nicht gefunden: {pfad or '(leer)'}")
    try:
        daten = ax.lese(Path(pfad).expanduser(), JSON_FORMATE)
        station = ax.station(daten)
    except (ValueError, OSError) as fehler:
        raise Eingabefehler(f"Eingriffe nicht lesbar: {fehler}") from fehler
    liste = daten["interventions"]
    storniert = sum(1 for x in liste if x.get("cancelled_utc") is not None)
    periode = daten.get("period") if daten["format"] != "enams-full/1" else None
    return {"format": daten["format"], "station": station, "anzahl": len(liste) - storniert, "storniert": storniert,
            "zeitraum": [periode["from"][:10], periode["to"][:10]] if periode else None, "erstellt": daten["created_utc"]}


def einsaetze(pfad: str, wurzeln: list[Path] | None = None) -> dict:
    """Einsätze im Gerätebuch mit der Nummer, die --deployment versteht (1 = frühester Beginn)."""
    from ..quellen.geraetebuch import einsatz_tage, lese_geraetebuch
    _nur_in_wurzeln(wurzeln, Gerätebuch=pfad)
    if not pfad or not Path(pfad).expanduser().is_file():
        raise Eingabefehler(f"Gerätebuch nicht gefunden: {pfad or '(leer)'}")
    try:
        buch = lese_geraetebuch(Path(pfad).expanduser())
    except (ValueError, OSError) as fehler:
        raise Eingabefehler(f"Gerätebuch nicht lesbar: {fehler}") from fehler
    heute, out = heute_utc(), []
    for i, e in enumerate(buch["einsaetze"], 1):
        von, bis = einsatz_tage(e, max(heute, e["von"].date()))
        out.append({"nummer": i, "standort": e.get("standort") or "?", "von": von.isoformat(),
                    "bis": None if e.get("bis") is None else bis.isoformat()})
    zeitraum = buch["quelle"].get("zeitraum")
    return {"einsaetze": out, "station": buch["station"].get("id"), "format": buch["quelle"]["format"],
            "zeitraum": [z.date().isoformat() for z in zeitraum] if zeitraum else None}


def berichte(ausgabe: str | Path) -> list[dict]:
    """Berichte im Ausgabeordner, je Bericht-ID die neueste Version; zuletzt erzeugte zuerst."""
    ordner = Path(ausgabe).expanduser()
    gruppen: dict[str, list[dict]] = {}
    for p in ordner.glob("*_Protokoll.json") if ordner.is_dir() else []:
        m = _PROTOKOLL.search(p.name)
        if not m:
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("bericht_id") != m["id"] or int(d.get("version") or 0) != int(m["v"]):
            continue
        historie = d.get("historie") or [{}]
        gruppen.setdefault(m["id"], []).append({
            "version": int(m["v"]), "erzeugt": d.get("erzeugt_utc") or "", "zeitraum": d.get("zeitraum"),
            "standort": (d.get("standort") or {}).get("name"), "baender": d.get("baender"),
            "aenderung": historie[-1].get("aenderung"), "ki": ki_text(d.get("ki")), "dateien": berichtsdateien(p)})
    out = []
    for bid, versionen in gruppen.items():
        neueste = max(versionen, key=lambda v: (v["version"], v["erzeugt"]))
        out.append({"id": bid, "versionen": len({v["version"] for v in versionen}), **neueste})
    return sorted(out, key=lambda b: b["erzeugt"], reverse=True)


def ki_text(ki: dict | None) -> str:
    """KI-Auswertung eines Berichts in Kurzform, um Berichte gleichen Zeitraums zu unterscheiden."""
    if not ki:
        return "KI unbekannt"
    if ki.get("verfuegbar"):
        return f"KI {ki.get('auswahl') or ki.get('modell') or '?'}"
    return "ohne KI" if "--no-ai" in str(ki.get("grund") or "") else "KI nicht verfügbar"


def datei_url(pfad: str) -> str:
    """Adresse einer Berichtsdatei als Pfad (/datei/<absoluter Pfad>), damit relative Links zwischen Dateien
    desselben Ordners (Bericht und Anhang) funktionieren; /datei?pfad=… gilt weiter."""
    return "/datei" + quote(str(Path(pfad).resolve().as_posix()))


def berichtsdateien(protokoll: Path) -> list[dict]:
    """Dateien derselben Berichtsversion (Bericht.pdf, Bericht.html, Anhang.pdf, Protokoll.json …) neben dem Protokoll."""
    stamm = protokoll.name.removesuffix("_Protokoll.json")
    return [{"name": p.name, "art": p.name[len(stamm) + 1:], "pfad": str(p)}
            for p in sorted(protokoll.parent.glob(f"{stamm}_*")) if p.is_file()]


# ---------- Befehl aus dem Formular ----------

def _text(p: dict, schluessel: str) -> str:
    wert = p.get(schluessel)
    return wert.strip() if isinstance(wert, str) else ""


def _datum(p: dict, schluessel: str) -> dt.date | None:
    wert = _text(p, schluessel)
    if not wert:
        return None
    try:
        return dt.date.fromisoformat(wert)
    except ValueError as fehler:
        raise Eingabefehler(f"Ungültiges Datum „{wert}“ (JJJJ-MM-TT)") from fehler


def argumente(p: dict, cfg: dict | None = None, wurzeln: list[Path] | None = None) -> list[str]:
    """Optionen für python -m enams.bericht aus den Formularwerten; Eingabefehler mit Text für die Seite.
    Werte als --option=wert, damit ein Text mit führendem „-“ (z. B. die Änderungsbeschreibung) keine Option wird.
    wurzeln: nur Pfade in diesen Ordnern (--browse-root)."""
    cfg = cfg or konfig()
    a: list[str] = []
    tageszips = _text(p, "tageszips")
    if not tageszips:
        raise Eingabefehler("Bitte den Ordner der Tages-ZIPs angeben.")
    _nur_in_wurzeln(wurzeln, **{"Tages-ZIPs": tageszips, "Gerätebuch": _text(p, "geraetebuch"),
                                "Eingriffe": _text(p, "eingriffe"), "Wetterdaten": _text(p, "wetterdatei"),
                                "Kp-Index": _text(p, "kpdatei"), "Gewitterdaten": _text(p, "gewitterdatei"),
                                "Ausgabeordner": _text(p, "ausgabe")})
    a.append(f"--day-zips={tageszips}")
    if geraetebuch := _text(p, "geraetebuch"):
        a.append(f"--equipment-log={geraetebuch}")
    if eingriffe_datei := _text(p, "eingriffe"):
        a.append(f"--interventions={eingriffe_datei}")

    neue_version = p.get("art") == "version"
    if neue_version:
        bericht_id = _text(p, "bericht_id")
        try:
            uuid.UUID(bericht_id)
        except ValueError as fehler:
            raise Eingabefehler("Bitte den Bericht wählen, von dem eine neue Version entstehen soll.") from fehler
        aenderung = _text(p, "aenderung")
        if not aenderung:
            raise Eingabefehler("Bitte beschreiben, was sich in der neuen Version ändert (Änderungshistorie).")
        a += [f"--report-id={bericht_id}", f"--message={aenderung}"]

    zeitraum = p.get("zeitraum") or ("vorgaenger" if neue_version else "einsatz")
    if zeitraum not in ZEITRAEUME or (zeitraum == "vorgaenger" and not neue_version):
        raise Eingabefehler(f"Unbekannte Art des Zeitraums: {zeitraum}")
    von, bis = _datum(p, "von"), _datum(p, "bis")
    if von and bis and von > bis:
        raise Eingabefehler(f"Der erste Tag ({von:%d.%m.%Y}) liegt nach dem letzten ({bis:%d.%m.%Y}).")
    if zeitraum == "einsatz":
        einsatz = _text(p, "einsatz")
        if not einsatz:
            raise Eingabefehler("Bitte einen Einsatz aus dem Gerätebuch wählen.")
        a.append(f"--deployment={einsatz}")
    elif zeitraum == "datum" and not (von and bis):
        raise Eingabefehler("Bitte ersten und letzten Tag angeben.")
    if zeitraum == "wochen":
        try:
            wochen = int(p["wochen"]) if p.get("wochen") not in (None, "") else 1
        except (TypeError, ValueError) as fehler:
            raise Eingabefehler("Anzahl der Wochen muss eine Zahl sein.") from fehler
        if not 1 <= wochen <= 53:
            raise Eingabefehler("Anzahl der Wochen: 1 bis 53.")
        a.append("--weeks" if wochen == 1 else f"--weeks={wochen}")
    elif zeitraum in ("einsatz", "datum"):              # beim Einsatz optional: begrenzt auf diese Tage
        if von:
            a.append(f"--from={von}")
        if bis:
            a.append(f"--to={bis}")

    if p.get("datenbank"):
        a.append("--from-database")
    if p.get("ki", True):
        if modell := _text(p, "modell"):
            from ..bericht import ki
            if modell not in ki.modelle(cfg):
                raise Eingabefehler(f"Sprachmodell „{modell}“ ist nicht konfiguriert.")
            a.append(f"--model={modell}")
    else:
        a.append("--no-ai")
    a.append("--raw-data" if p.get("rohdaten") else "--no-raw-data")

    baender = p.get("baender")
    if baender:                                           # leer/None: Bänder aus report.bands bzw. der Vorgängerin
        bekannt = set(cfg.get("bands_khz") or {})
        unbekannt = [b for b in baender if b not in bekannt]
        if unbekannt:
            raise Eingabefehler(f"Unbekannte Bänder: {', '.join(unbekannt)}")
        a += ["--bands", *baender]
    if p.get("bildformat") == "png":
        a.append("--image-format=png")
    if p.get("nur_html"):                                 # Feld der Seite bis 0.31.0
        a.append("--html-only")
    elif (ausgabeformat := _text(p, "ausgabeformat")) and ausgabeformat != "pdf":
        if ausgabeformat not in ("html", "both"):
            raise Eingabefehler(f"Unbekanntes Ausgabeformat „{ausgabeformat}“ (pdf, html oder both).")
        a.append(f"--output-format={ausgabeformat}")
    if wetter := _text(p, "wetterdatei"):
        a.append(f"--weather-file={wetter}")
    if kp := _text(p, "kpdatei"):
        a.append(f"--kp-file={kp}")
    if gewitter := _text(p, "gewitterdatei"):
        a.append(f"--thunderstorm-file={gewitter}")
    ausgabe = _text(p, "ausgabe")
    if ausgabe and Path(ausgabe).expanduser().resolve() != standard_ausgabe().resolve():
        a.append(f"--output={ausgabe}")
    return a


def befehl(argv: list[str], schlafsperre: bool = False) -> list[str]:
    """Vollständiger Befehl; mit Schlafsperre in systemd-inhibit, damit der Rechner während des Laufs nicht in den
    Ruhezustand geht (sonst hält der Bericht an, bis der Rechner wieder aufwacht)."""
    kern = [sys.executable, "-u", "-m", "enams.bericht", *argv]
    if schlafsperre and shutil.which("systemd-inhibit"):
        return ["systemd-inhibit", "--what=sleep:idle", "--who=ENAMS-Auswertung", "--why=Bericht wird erzeugt",
                "--mode=block", *kern]
    return kern


def anzeige(argv: list[str]) -> str:
    """Befehl zum Kopieren ins Terminal (im Projektordner, mit aktivierter .venv)."""
    return shlex.join(["python", "-m", "enams.bericht", *argv])


# ---------- Dateidialog ----------
# Ein <input type="file"> im Browser verrät keinen Pfad; der Server läuft aber auf demselben Rechner und öffnet den
# Dialog des Systems (zenity, kdialog, sonst Tk) und gibt den gewählten Pfad zurück.

DIALOGE = {                     # Feld der Seite -> (Art, Titel, Dateifilter: Name, Muster)
    "tageszips": ("ordner", "Ordner der Tages-ZIPs wählen", None),
    "geraetebuch": ("datei", "Gerätebuch wählen (Export der App)", ("Gerätebuch (JSON)", "*.json")),
    "eingriffe": ("datei", "Eingriffe wählen (Export der App)", ("Eingriffe (JSON)", "*.json")),
    "ausgabe": ("ordner", "Ausgabeordner der Berichte wählen", None),
    "wetterdatei": ("datei", "Gespeicherte Wetterdaten wählen", ("Rohdaten-ZIP oder Wetterdaten", "*.zip *.json")),
    "kpdatei": ("datei", "Gespeicherten Kp-Index wählen", ("Rohdaten-ZIP oder Kp-Datei", "*.zip *.json")),
    "gewitterdatei": ("datei", "Gespeicherte Gewitterdaten wählen", ("Rohdaten-ZIP oder Gewitterdatei", "*.zip *.json")),
}
_TK = """import sys, tkinter as tk
from tkinter import filedialog
art, start, titel, *f = sys.argv[1:]
w = tk.Tk(); w.withdraw(); w.attributes("-topmost", True)
if art == "ordner":
    p = filedialog.askdirectory(parent=w, title=titel, initialdir=start, mustexist=True)
else:
    typen = [(f[0], f[1].split()), ("Alle Dateien", "*")] if f else [("Alle Dateien", "*")]
    p = filedialog.askopenfilename(parent=w, title=titel, initialdir=start, filetypes=typen)
if p: print(p)
sys.exit(0 if p else 1)
"""


def dialog_start(wert: str) -> Path:
    """Startpunkt des Dialogs: der Wert des Feldes, sonst sein nächster vorhandener Ordner, sonst das Home-Verzeichnis."""
    p = Path(wert).expanduser() if wert and wert.strip() else Path.home()
    while not p.exists() and p != p.parent:
        p = p.parent
    return p if p.exists() else Path.home()


def dialog_befehl(feld: str, start: Path, werkzeug: str | None = None) -> list[str]:
    """Befehl für den Dateidialog; werkzeug = zenity, kdialog oder tk (ohne Angabe: das erste vorhandene)."""
    art, titel, filter_ = DIALOGE[feld]
    werkzeug = werkzeug or next((w for w in ("zenity", "kdialog") if shutil.which(w)), "tk")
    if werkzeug == "zenity":
        b = ["zenity", "--file-selection", f"--title={titel}"]
        if art == "ordner":
            return [*b, "--directory", f"--filename={start}/"]
        b.append(f"--filename={start}/" if start.is_dir() else f"--filename={start}")
        return [*b, f"--file-filter={filter_[0]} | {filter_[1]}", "--file-filter=Alle Dateien | *"] if filter_ else b
    if werkzeug == "kdialog":
        if art == "ordner":
            return ["kdialog", "--title", titel, "--getexistingdirectory", str(start)]
        return ["kdialog", "--title", titel, "--getopenfilename", str(start), *([f"{filter_[1]}|{filter_[0]}"] if filter_ else [])]
    return [sys.executable, "-c", _TK, art, str(start if art == "ordner" or start.is_dir() else start.parent), titel,
            *(filter_ or ())]


def waehle(feld: str, wert: str = "") -> str | None:
    """Dateidialog für ein Feld der Seite öffnen und warten; gewählter Pfad oder None (abgebrochen)."""
    if feld not in DIALOGE:
        raise Eingabefehler(f"Kein Dateidialog für „{feld}“.")
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise Eingabefehler("Kein Bildschirm für den Dateidialog (DISPLAY fehlt); bitte den Pfad eintippen.")
    try:
        r = subprocess.run(dialog_befehl(feld, dialog_start(wert)), capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError as fehler:
        raise Eingabefehler(f"Dateidialog nicht verfügbar: {fehler}") from fehler
    pfad = r.stdout.strip("\r\n")
    if r.returncode == 0 and pfad:
        return pfad
    if r.returncode == 1:                                     # zenity/kdialog/Tk: abgebrochen
        return None
    raise Eingabefehler(f"Dateidialog fehlgeschlagen: {(r.stderr.strip().splitlines() or ['Code ' + str(r.returncode)])[-1]}")


# ---------- Lauf im Hintergrund ----------

class Lauf:
    """Ein Lauf von python -m enams.bericht; Ausgabe (stdout und stderr) zeilenweise im Speicher."""

    def __init__(self, argv: list[str], schlafsperre: bool = False, kommando: list[str] | None = None):
        self.id = uuid.uuid4().hex[:12]
        self.argv = argv
        self.kommando = kommando or befehl(argv, schlafsperre)
        self.zeilen: list[str] = []
        self.start, self.ende, self.rc, self.abgebrochen = time.time(), None, None, False
        self._sperre = threading.Lock()
        self.proc = subprocess.Popen(self.kommando, cwd=WURZEL, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                     bufsize=1, start_new_session=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
        self._leser = threading.Thread(target=self._lesen, daemon=True)
        self._leser.start()

    def _lesen(self) -> None:
        for zeile in self.proc.stdout:
            with self._sperre:
                self.zeilen.append(zeile.rstrip("\n"))
        self.proc.stdout.close()
        self.rc = self.proc.wait()
        self.ende = time.time()

    @property
    def laeuft(self) -> bool:
        return self.ende is None

    @property
    def status(self) -> str:
        if self.laeuft:
            return "laeuft"
        return "abgebrochen" if self.abgebrochen else ("fertig" if self.rc == 0 else "fehler")

    def dateien(self) -> list[dict]:
        out = []
        with self._sperre:
            zeilen = list(self.zeilen)
        for zeile in zeilen:
            if (m := _DATEI_ZEILE.match(zeile)) and Path(m["pfad"]).is_file():
                out.append({"art": m["art"], "name": Path(m["pfad"]).name, "pfad": m["pfad"]})
        return out

    def stand(self, ab: int = 0) -> dict:
        with self._sperre:
            neu = self.zeilen[max(ab, 0):]
            bis = len(self.zeilen)
        return {"id": self.id, "status": self.status, "rc": self.rc, "zeilen": neu, "ab": bis,
                "start": self.start, "dauer_s": round((self.ende or time.time()) - self.start),
                "befehl": anzeige(self.argv), "dateien": [] if self.laeuft else self.dateien()}

    def abbrechen(self) -> None:
        """Ganze Prozessgruppe beenden (auch das Kind von systemd-inhibit)."""
        if self.laeuft:
            self.abgebrochen = True
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def warte(self, timeout: float | None = None) -> None:
        self._leser.join(timeout)


# ---------- Zugriff aus dem Netz ----------

def netze(texte: list[str] | None) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """--allowed-networks: Netze in CIDR-Schreibweise, auch durch Komma getrennt (z. B. 192.168.10.0/24)."""
    out = []
    for teil in (t.strip() for text in texte or [] for t in text.replace(",", " ").split()):
        try:
            out.append(ipaddress.ip_network(teil, strict=False))
        except ValueError as fehler:
            raise ValueError(f"Ungültiges Netz „{teil}“ (z. B. 192.168.10.0/24)") from fehler
    return out


def _ip(text: str):
    try:
        ip = ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


# ---------- HTTP ----------

class Starter(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = STANDARD_PORT, host: str = "127.0.0.1", kommando=None, *,
                 erlaubte_netze: list[str] | None = None, hostnamen: list[str] | None = None,
                 wurzeln: list[str | Path] | None = None):
        if ":" in host:
            self.address_family = socket.AF_INET6
        super().__init__((host, port), Handler)
        self.port = self.server_address[1]
        self.netzbetrieb = not (_ip(host) and _ip(host).is_loopback) and host != "localhost"
        self.netze = netze(erlaubte_netze)
        namen = {n.strip().lower() for text in hostnamen or [] for n in text.split(",") if n.strip()}
        if self.netzbetrieb:
            namen |= {socket.gethostname().lower(), f"{socket.gethostname().lower()}.local"}
        self.namen = {"localhost", *namen}
        self.wurzeln = [Path(w).expanduser().resolve() for w in wurzeln or []]
        self.laeufe: list[Lauf] = []
        self.sperre = threading.Lock()
        self.kommando = kommando                 # Tests: argv -> Befehl statt python -m enams.bericht
        self.ausgaben = {standard_ausgabe().resolve()}
        self.dialog_offen = threading.Lock()     # höchstens ein Dateidialog zugleich

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def client_erlaubt(self, adresse: str) -> bool:
        """Rechner, der anfragt: immer dieser Rechner selbst, sonst nur aus den erlaubten Netzen."""
        ip = _ip(adresse)
        return ip is not None and (ip.is_loopback or any(ip in n for n in self.netze))

    def host_erlaubt(self, host: str) -> bool:
        """Host-Kopfzeile (gegen DNS-Rebinding): localhost, Loopback, im Netzbetrieb jede IP-Adresse und die Namen
        dieses Rechners bzw. aus --hostname. Der Port zählt nicht (im Container kann er außen ein anderer sein)."""
        name = (urlparse(f"//{host}").hostname or "") if host else ""
        ip = _ip(name)
        if ip is not None:
            return ip.is_loopback or self.netzbetrieb
        return name.lower() in self.namen

    def lauf(self, lauf_id: str | None = None) -> Lauf | None:
        if lauf_id is None:
            return self.laeufe[-1] if self.laeufe else None
        return next((x for x in self.laeufe if x.id == lauf_id), None)

    def starte(self, p: dict) -> Lauf:
        argv = argumente(p, wurzeln=self.wurzeln)
        with self.sperre:
            if (letzter := self.lauf()) and letzter.laeuft:
                raise Eingabefehler("Es läuft schon ein Bericht; bitte warten oder abbrechen.")
            ausgabe = _text(p, "ausgabe")
            self.ausgaben.add(Path(ausgabe).expanduser().resolve() if ausgabe else standard_ausgabe().resolve())
            kommando = self.kommando(argv) if self.kommando else None
            lauf = Lauf(argv, bool(p.get("schlafsperre")), kommando)
            self.laeufe = [*self.laeufe[-9:], lauf]
            return lauf

    def beende_laeufe(self) -> None:
        for lauf in self.laeufe:
            lauf.abbrechen()

    def datei_erlaubt(self, pfad: Path) -> bool:
        try:
            echt = pfad.expanduser().resolve(strict=True)
        except (OSError, RuntimeError):
            return False
        # nur Dateien eines Berichts (Name mit Bericht-ID und Version): ein freigegebener Ordner kann auch anderes
        # enthalten, z. B. config.local.json, wenn jemand den Projektordner als Ausgabeordner angibt
        return echt.is_file() and echt.parent in self.ausgaben and bool(_BERICHTSDATEI.search(echt.name))


class Handler(BaseHTTPRequestHandler):
    server: Starter
    server_version = "ENAMS-Starter"

    def log_message(self, format, *args):                 # leise; Fehler sieht man auf der Seite
        pass

    # --- Antworten ---
    def _senden(self, status: int, inhalt: bytes, typ: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(inhalt)

    def _json(self, daten, status: int = 200) -> None:
        self._senden(status, json.dumps(daten, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _fehler(self, text: str, status: int = 400) -> None:
        self._json({"fehler": text}, status)

    def _zugriff(self) -> str | None:
        """Fehlertext, wenn die Anfrage abgewiesen wird: fremder Rechner oder unbekannter Host."""
        if not self.server.client_erlaubt(self.client_address[0]):
            return f"Zugriff von {self.client_address[0]} nicht erlaubt"
        if not self.server.host_erlaubt(self.headers.get("Host", "")):
            return "Unbekannter Host"
        return None

    # --- GET ---
    def do_GET(self):
        if fehler := self._zugriff():
            return self._fehler(fehler, HTTPStatus.FORBIDDEN)
        url = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                csp = ("default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                       "img-src 'self' data:; frame-ancestors 'none'")
                return self._senden(200, SEITE.read_bytes(), "text/html; charset=utf-8", {"Content-Security-Policy": csp})
            if url.path == "/api/optionen":
                o = optionen(wurzeln=self.server.wurzeln)
                lauf = self.server.lauf()
                return self._json({**o, "lauf": lauf.id if lauf else None})
            if url.path == "/api/geraetebuecher":
                return self._json(geraetebuecher(q.get("tageszips", ""), self.server.wurzeln))
            if url.path == "/api/einsaetze":
                return self._json(einsaetze(q.get("geraetebuch", ""), self.server.wurzeln))
            if url.path == "/api/eingriffsdateien":
                return self._json(eingriffsdateien(q.get("tageszips", ""), self.server.wurzeln))
            if url.path == "/api/eingriffe":
                return self._json(eingriffe(q.get("datei", ""), self.server.wurzeln))
            if url.path == "/api/ordner":
                if not self.server.wurzeln:
                    return self._fehler("Keine freigegebenen Ordner (--browse-root)", 404)
                return self._json(ordnerliste(q.get("pfad", ""), q.get("feld", ""), self.server.wurzeln))
            if url.path == "/api/berichte":
                ausgabe = Path(q.get("ausgabe") or standard_ausgabe()).expanduser()
                _nur_in_wurzeln(self.server.wurzeln, Ausgabeordner=str(ausgabe))
                self.server.ausgaben.add(ausgabe.resolve())
                liste = berichte(ausgabe)
                for b in liste:
                    for d in b["dateien"]:
                        d["url"] = datei_url(d["pfad"])
                return self._json(liste)
            if url.path.startswith("/api/lauf"):
                teile = url.path.strip("/").split("/")
                lauf = self.server.lauf(teile[2] if len(teile) > 2 else None)
                if lauf is None:
                    return self._json(None) if len(teile) == 2 else self._fehler("Lauf unbekannt", 404)
                stand = lauf.stand(int(q.get("ab") or 0))
                for d in stand["dateien"]:
                    d["url"] = datei_url(d["pfad"])
                return self._json(stand)
            if url.path == "/datei":
                return self._datei(Path(q.get("pfad", "")))
            if url.path.startswith("/datei/"):                  # Pfadform: relative Links Bericht <-> Anhang
                return self._datei(Path(unquote(url.path[len("/datei"):])))
            return self._fehler("Nicht gefunden", 404)
        except Eingabefehler as fehler:
            return self._fehler(str(fehler))
        except ValueError as fehler:
            return self._fehler(f"Ungültige Anfrage: {fehler}")

    def _datei(self, pfad: Path) -> None:
        if not self.server.datei_erlaubt(pfad):
            return self._fehler("Datei nicht freigegeben", 404)
        echt = pfad.expanduser().resolve()
        typ = mimetypes.guess_type(echt.name)[0] or "application/octet-stream"
        if typ.startswith("text/") or typ == "application/json":
            typ += "; charset=utf-8"
        art = "inline" if echt.suffix.lower() in (".pdf", ".html", ".json", ".sha256", ".log") else "attachment"
        self._senden(200, echt.read_bytes(), typ,
                     {"Content-Disposition": f"{art}; filename*=UTF-8''{quote(echt.name)}"})

    # --- POST ---
    def do_POST(self):
        if fehler := self._zugriff():
            return self._fehler(fehler, HTTPStatus.FORBIDDEN)
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers.get('Host', '')}":
            return self._fehler("Fremde Herkunft", HTTPStatus.FORBIDDEN)
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._fehler("Nur JSON", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
            daten = json.loads(self.rfile.read(min(laenge, 1_000_000)) or b"{}")
            if not isinstance(daten, dict):
                raise ValueError("Objekt erwartet")
        except ValueError as fehler:
            return self._fehler(f"Ungültige Anfrage: {fehler}")
        teile = urlparse(self.path).path.strip("/").split("/")
        try:
            if teile == ["api", "dialog"]:
                if self.server.wurzeln or self.server.netzbetrieb:
                    return self._fehler("Dateidialog nur am Rechner selbst; bitte in der Seite wählen.", 404)
                if not self.server.dialog_offen.acquire(blocking=False):
                    return self._fehler("Es ist schon ein Dateidialog offen.", HTTPStatus.CONFLICT)
                try:
                    return self._json({"pfad": waehle(_text(daten, "feld"), _text(daten, "wert"))})
                finally:
                    self.server.dialog_offen.release()
            if teile == ["api", "befehl"]:
                return self._json({"befehl": anzeige(argumente(daten, wurzeln=self.server.wurzeln))})
            if teile == ["api", "lauf"]:
                lauf = self.server.starte(daten)
                return self._json(lauf.stand(), HTTPStatus.CREATED)
            if len(teile) == 4 and teile[:2] == ["api", "lauf"] and teile[3] == "abbrechen":
                lauf = self.server.lauf(teile[2])
                if lauf is None:
                    return self._fehler("Lauf unbekannt", 404)
                lauf.abbrechen()
                return self._json({"id": lauf.id, "status": "abbrechen"})
            return self._fehler("Nicht gefunden", 404)
        except Eingabefehler as fehler:
            return self._fehler(str(fehler))
        except OSError as fehler:
            return self._fehler(f"Start fehlgeschlagen: {fehler}", 500)
