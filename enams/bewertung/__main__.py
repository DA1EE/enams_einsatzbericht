"""Analyse-Helfer gemeinsam bewerten (Architektur 7o).

  python -m enams.bewertung serve                      (öffnet die Seite http://127.0.0.1:8767/ im Browser)
  python -m enams.bewertung prepare --helper luecken   (neue Runde: Helfer über alle Einsätze laufen lassen; --helper mehrfach)
  python -m enams.bewertung results --helper luecken   (Urteile der letzten Runde; --json für alle Angaben)

Ordner der Tagesdateien und der Gerätebücher kommen ohne Angabe aus ENAMS_ORDNER_TAGESZIPS und ENAMS_EQUIPMENT_LOG_DIR
(Umgebung oder .env).
"""
from __future__ import annotations
import argparse, json, os, sys, threading, webbrowser
from pathlib import Path
from ..helfer import alle
from ..konfig import DEFAULT_PFAD, LOKAL_PFAD, WURZEL, lade
from ..starter.server import env_datei
from ..wissen import lade_katalog
from . import ABGRENZUNG, URTEILE, trefferquote
from .server import STANDARD_PORT, Bewertung
from .speicher import PFAD, Speicher
from .vorbereiten import bereite_vor, verschwunden


def _ordner(wert: Path | None, variable: str) -> Path | None:
    text = wert or os.environ.get(variable) or env_datei().get(variable)
    return Path(text).expanduser() if text else None


def ergebnisse(speicher: Speicher, helfer: str) -> dict:
    """Everything recorded on the latest round of a helper."""
    runden = speicher.runden(helfer)
    faelle = speicher.faelle(runden[0]["id"]) if runden else []
    return {"helfer": helfer, "version": alle()[helfer].version, "runde": runden[0] if runden else None, "faelle": faelle,
            "trefferquote": trefferquote(faelle), "verschwunden": verschwunden(speicher, runden),
            "uebersehen": speicher.uebersehen(helfer), "gesamturteile": speicher.gesamturteile(helfer)}


def _zeige(e: dict, katalog: dict) -> None:
    if e["runde"] is None:
        print(f"{e['helfer']}: noch keine Runde")
        return
    faelle = e["faelle"]
    bewertet = [f for f in faelle if f["urteil"] or f["notiz"] or f["fehlende_daten"]]
    quote = "" if e["trefferquote"] is None else f", Trefferquote {e['trefferquote'] * 100:.0f} %"
    print(f"{e['helfer']} {e['runde']['version']}, Runde {e['runde']['nummer']}: {len(bewertet)} von {len(faelle)} Fällen bewertet{quote}")
    for f in bewertet:
        kat = katalog.get(f["kategorie"])
        urteil = URTEILE[f["urteil"]][0 if kat and kat.art == "stoerer" else 1] if f["urteil"] else "ohne Urteil"
        print(f"{f['rang']:>4}  {urteil}  {f['kategorie']}  {f['station']}  {f['merkmal']['text']}")
        for titel, text in (("Abgrenzung", ", ".join(ABGRENZUNG[x] for x in f["abgrenzung"])), ("Fehlende Daten", f["fehlende_daten"]),
                            ("Notiz", f["notiz"])):
            if text:
                print(f"{'':6}{titel}: {text}")
    for u in e["uebersehen"]:
        bereich = "" if u["lo_hz"] is None else f", {u['lo_hz'] / 1e6:.3f}–{u['hi_hz'] / 1e6:.3f} MHz"
        print(f"Nicht erkannt: {u['station']}, {u['von_utc']} bis {u['bis_utc']}{bereich}: {u['notiz']}")
    for g in e["gesamturteile"][:1]:
        print(f"Gesamturteil zu {g['version']}: {g['urteil']}. {g['begruendung']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.bewertung", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database", dest="datenbank", metavar="FILE", type=Path, default=PFAD, help="Ablage (SQLite), Default: %(default)s")
    teile = ap.add_subparsers(dest="aktion", required=True)
    s = teile.add_parser("serve", help="Bewertungsseite starten")
    s.add_argument("--port", type=int, default=STANDARD_PORT, help="Port (Default: %(default)s)")
    s.add_argument("--no-browser", dest="ohne_browser", action="store_true", help="Browser nicht automatisch öffnen")
    p = teile.add_parser("prepare", help="neue Runde für einen Helfer vorbereiten")
    p.add_argument("--equipment-log-dir", dest="geraetebuecher", metavar="DIR", type=Path, help="Ordner mit den Gesamtexporten der App")
    p.add_argument("--fetch-weather", dest="wetter_abrufen", action="store_true", help="Wetter und Gewitter wie der Bericht im Netz abrufen")
    p.add_argument("--check-database", dest="gegen_datenbank", action="store_true",
                   help="Vergleichswerte für zeitversatz und kalibrierung aus der Gerätedatenbank lesen")
    p.add_argument("--workers", dest="prozesse", type=int, default=4, help="Einsätze gleichzeitig (Default: %(default)s)")
    r = teile.add_parser("results", help="Urteile der letzten Runde ausgeben")
    r.add_argument("--json", action="store_true", help="alle Angaben als JSON")
    p.add_argument("--helper", dest="helfer", metavar="NAME", required=True, action="append", choices=list(alle()),
                   help="Name des Helfers; mehrfach möglich, die Messdaten werden dann nur einmal geladen")
    r.add_argument("--helper", dest="helfer", metavar="NAME", required=True, choices=list(alle()), help="Name des Helfers")
    for x in (s, p):
        x.add_argument("--day-zips", dest="tageszips", metavar="DIR", type=Path, help="Ordner mit Tages-ZIPs")
    a = ap.parse_args(argv)
    speicher = Speicher(a.datenbank)
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    if a.aktion == "results":
        e = ergebnisse(speicher, a.helfer)
        print(json.dumps(e, ensure_ascii=False, indent=2)) if a.json else _zeige(e, lade_katalog(WURZEL / cfg["knowledge"]["catalog"]))
        return 0
    ordner = _ordner(a.tageszips, "ENAMS_ORDNER_TAGESZIPS")
    if ordner is None or not ordner.is_dir():
        print("Ordner der Tagesdateien fehlt: bitte --day-zips angeben.", file=sys.stderr)
        return 2
    if a.aktion == "prepare":
        try:
            runden = bereite_vor(list(dict.fromkeys(a.helfer)), ordner, _ordner(a.geraetebuecher, "ENAMS_EQUIPMENT_LOG_DIR"), cfg, speicher,
                                {"wetter_abrufen": a.wetter_abrufen, "gegen_datenbank": a.gegen_datenbank}, prozesse=a.prozesse)
        except (ValueError, OSError) as fehler:
            print(f"Fehler: {fehler}", file=sys.stderr)
            return 1
        for name, runde in runden.items():
            faelle = speicher.faelle(runde)
            je = {v: sum(f["vergleich"] == v for f in faelle) for v in ("neu", "geaendert", "gleich")}
            print(f"{name}: {len(faelle)} Fälle ({je['neu']} neu, {je['geaendert']} geändert, {je['gleich']} wie in der letzten Runde)")
        return 0
    try:
        server = Bewertung(ordner, cfg, speicher, a.port)
    except OSError as fehler:
        print(f"Fehler: Port {a.port} nicht verfügbar ({fehler.strerror}); anderen mit --port wählen.", file=sys.stderr)
        return 1
    print(f"Bewertung der Analyse-Helfer: {server.url}  (beenden mit Strg+C)", flush=True)
    if not a.ohne_browser:
        threading.Timer(0.5, webbrowser.open, (server.url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
