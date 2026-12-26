"""Analyse-Helfer von der Kommandozeile aufrufen (ohne KI, nur Messdaten).

  python -m enams.helfer list
  python -m enams.helfer luecken --day-zips testdaten --from 2026-11-23 --to 2026-11-29
  python -m enams.helfer raster  --day-zips testdaten --from 2026-11-30 --to 2026-11-30 --range 0.45-1.75 --json
  python -m enams.helfer tagesgang --day-zips testdaten --from 2026-11-23 --to 2026-11-29 --weather-file <Rohdaten.zip>

Ein Helfer bekommt hier dieselben Eingaben wie im Bericht (bericht.kontext) und findet dieselben Merkmale: Gerätebuch
(Default: das neueste im Ordner der Tagesdateien) mit Standort und Grenzen des Einsatzes, Eingriffsprotokoll, Zeiten mit
eigenem Funkbetrieb ausgeblendet. Umfasst der Zeitraum mehrere Einsätze, wählt --deployment einen aus.

Netz und Gerätedatenbank fragt der Aufruf nur auf Wunsch ab: Wetter und Gewitter mit --fetch-weather oder aus den Dateien
eines Berichts, Zeitversatz und Kalibrierung mit --check-database. Ohne sie nennt die Ausgabe, was fehlt.

Jedes Merkmal nennt den Helfer und dessen Version. Mit --json entsteht ein maschinenlesbares Protokoll
inklusive der verwendeten Parameter und Eingabedateien (SHA-256), damit das Ergebnis nachvollziehbar bleibt.
"""
from __future__ import annotations
import argparse, datetime as dt, json, sys
from pathlib import Path
from .. import __version__
from ..konfig import lade, LOKAL_PFAD, DEFAULT_PFAD, WURZEL
from ..bericht_id import sha256
from . import alle

# Sections of the configuration that the helpers read
PARAMETER = ("findings", "dcf77", "raster", "eingriffe", "aenderung", "linien", "tagesgang", "wochengang", "streuung", "sprung",
             "wetterbezug", "breitband", "kanten", "dauertraeger", "broadcast_khz")


def _bereich(text: str) -> tuple[str, tuple[float, float]]:
    """„0.45-1.75“ (MHz) -> (name, (lo_hz, hi_hz))"""
    try:
        lo, hi = (float(x) for x in text.split("-"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}: erwartet werden zwei Frequenzen in MHz, z. B. 0.45-1.75") from None
    return f"{lo:g}–{hi:g} MHz", (lo * 1e6, hi * 1e6)


def _einsatz(buch: dict | None, auswahl: str | None, tage: list[dt.date]) -> tuple[dict | None, list[dt.date]]:
    """The deployment to evaluate and its days in the period. A helper works on one location, like a report."""
    from ..bericht.kontext import abschnitte
    from ..quellen.geraetebuch import waehle_einsatz
    if auswahl and buch is None:
        raise ValueError("Kein Gerätebuch gefunden; bitte --equipment-log angeben.")
    gewaehlt = waehle_einsatz(buch, auswahl, dt.datetime.now(dt.timezone.utc).date()) if auswahl else None
    liste = [x for x in abschnitte(buch, tage, gewaehlt) if x["einsatz"] is not None or buch is None]
    if not liste:
        raise ValueError(f"Kein Einsatz im Gerätebuch für {tage[0]} bis {tage[-1]}.")
    if len(liste) > 1:
        namen = ", ".join(f"{x['einsatz'].get('standort') or '?'} ({x['tage'][0]} bis {x['tage'][-1]})" for x in liste)
        raise ValueError(f"Der Zeitraum umfasst mehrere Einsätze: {namen}. Bitte einen mit --deployment wählen.")
    return liste[0]["einsatz"], liste[0]["tage"]


def baue_kontext(a: argparse.Namespace, cfg: dict):
    """The context as in the report, for the options of the command line."""
    from ..bericht import daten as daten_mod, kontext as kontext_mod
    from ..quellen.geraetebuch import finde_geraetebuch, lese_geraetebuch
    melde = lambda text: print(text, file=sys.stderr, flush=True)  # noqa: E731
    pfad = a.geraetebuch or finde_geraetebuch(a.tageszips)
    if pfad and not a.geraetebuch:
        melde(f"Gerätebuch: {pfad}")
    einsatz, tage = _einsatz(lese_geraetebuch(str(pfad)) if pfad else None, a.einsatz,
                             daten_mod.tage_im_zeitraum(dt.date.fromisoformat(a.von), dt.date.fromisoformat(a.bis)))
    probe = None
    if a.gegen_datenbank:
        from ..abruf import AbrufFehler, gegenprobe
        zips = daten_mod.finde_zips(a.tageszips, tage, a.station)
        try:
            if zips:
                probe = gegenprobe(cfg, int(next(iter(zips.values())).name.split("_")[0]), tage[0], tage[-1], a.tageszips, einsatz)
        except AbrufFehler as fehler:
            raise ValueError(f"Gerätedatenbank: {fehler}") from None
    k = kontext_mod.lade(a.tageszips, tage, cfg, dict(a.bereich) or None, station=a.station, geraetebuch=pfad,
                         protokoll=a.protokoll or WURZEL / cfg["intervention_log"]["database"], einsatz=einsatz, gegenprobe=probe,
                         wetter_datei=a.wetter_datei, gewitter_datei=a.gewitter_datei, webdienste=a.wetter_abrufen, fortschritt=melde)
    if a.helfer == "raster" and a.bereich:
        k.tageszips = {}                                          # search only these ranges instead of the whole day files
    return k


def _eingaben_text(k) -> str:
    """What the helper got besides the day files, and what is missing compared with a report."""
    teile = [f"Einsatz {k.daten.einsatz.get('standort') or '?'}" if k.daten.einsatz else "Ersatzstandort, kein Gerätebuch",
             f"{len(k.eingriffe)} Eingriffe"]
    if k.daten.gesperrt:
        teile.append(f"{len(k.daten.gesperrt)} Messungen mit eigenem Funkbetrieb ausgeblendet")
    teile += [f"ohne {name} ({k.ausfall[s]})" for s, name in (("wetter", "Wetter"), ("gewitter", "Gewitter")) if s in k.ausfall]
    return "Eingaben: " + ", ".join(teile)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.helfer", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("helfer", help="Name des Helfers oder 'list'")
    ap.add_argument("--day-zips", dest="tageszips", metavar="DIR", type=Path, help="Ordner mit Tages-ZIPs (z. B. 332_2026-11-30.zip)")
    ap.add_argument("--from", dest="von", metavar="DATE"); ap.add_argument("--to", dest="bis", metavar="DATE")
    ap.add_argument("--station", type=int, help="nur nötig, wenn der Ordner Tagesdateien mehrerer Stationen enthält")
    ap.add_argument("--range", dest="bereich", metavar="RANGE", action="append", default=[], type=_bereich,
                    help="Frequenzbereich in MHz statt der Bänder des Berichts, z. B. 0.45-1.75 (mehrfach möglich); raster sucht "
                         "dann nur darin statt im ganzen Messbereich")
    ap.add_argument("--deployment", dest="einsatz", metavar="DEPLOYMENT", help="Einsatz aus dem Gerätebuch: Nummer, Standort oder „latest“")
    ap.add_argument("--equipment-log", dest="geraetebuch", metavar="FILE", type=Path,
                    help="Gerätebuch: Export der App (.json); Default: das neueste im Ordner der Tagesdateien")
    ap.add_argument("--intervention-log", dest="protokoll", metavar="FILE", type=Path, help="Eingriffsprotokoll (SQLite), Default aus der Konfiguration")
    ap.add_argument("--weather-file", dest="wetter_datei", metavar="FILE", type=Path, help="gespeicherte Wetterdaten (JSON oder Rohdaten-ZIP eines Berichts)")
    ap.add_argument("--thunderstorm-file", dest="gewitter_datei", metavar="FILE", type=Path,
                    help="gespeicherte Flughafen-Meldungen zu Gewittern (JSON oder Rohdaten-ZIP eines Berichts)")
    ap.add_argument("--fetch-weather", dest="wetter_abrufen", action="store_true", help="Wetter und Gewitter wie der Bericht im Netz abrufen")
    ap.add_argument("--check-database", dest="gegen_datenbank", action="store_true",
                    help="Vergleichswerte für zeitversatz und kalibrierung aus der Gerätedatenbank lesen")
    ap.add_argument("--json", action="store_true", help="Protokoll als JSON ausgeben")
    a = ap.parse_args(argv)
    helfer = alle()
    if a.helfer == "list":
        for h in helfer.values():
            print(f"{h.name:<13} {h.version:<8} {', '.join(h.kategorien)}\n{'':22}{h.beschreibung}")
        return 0
    if a.helfer not in helfer:
        print(f"Unbekannter Helfer '{a.helfer}'. Verfügbar: {', '.join(helfer)}", file=sys.stderr); return 2
    if not (a.tageszips and a.von and a.bis):
        print("Bitte --day-zips, --from und --to angeben.", file=sys.stderr); return 2
    from ..bericht.kennzahlen import ermittle_merkmale
    from ..wissen import lade_katalog
    cfg, h = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None), helfer[a.helfer]
    try:
        k = baue_kontext(a, cfg)
    except (ValueError, OSError) as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr); return 1
    merkmale = ermittle_merkmale(lade_katalog(WURZEL / cfg["knowledge"]["catalog"]), k, h.name)
    nicht_geprueft, verworfen = ({s: x for s, x in sorted(y.items()) if s in h.kategorien} for y in (k.nicht_geprueft, k.verworfen))
    print(_eingaben_text(k), file=sys.stderr)
    if a.json:
        print(json.dumps({
            "programm": f"ENAMS-Auswertung {__version__}", "helfer": h.name, "version": h.version, "kategorien": h.kategorien,
            "zeitraum": [a.von, a.bis], "zeitraum_utc": [t.isoformat() for t in k.daten.zeitraum_utc],
            "bereiche_mhz": [[lo / 1e6, hi / 1e6] for lo, hi in k.daten.baender.values()],
            "standort": k.standort, "standort_ist_default": k.standort_ist_default, "ausfall": k.ausfall,
            "messungen_funkbetrieb": len(k.daten.gesperrt), "protokollstand": k.daten.protokollstand,
            "parameter": {s: cfg[s] for s in PARAMETER},
            "nicht_geprueft": nicht_geprueft, "verworfen": verworfen,
            "eingaben": [{"datei": p.name, "sha256": sha256(str(p))} for p in k.daten.eingabedateien],
            "merkmale": [{"kategorie": f.kategorie, "schwere": f.schwere, "text": f.text, "kennzahlen": f.alle_kennzahlen(),
                          "zeitbereiche": [[x.isoformat(), y.isoformat()] for x, y in f.spans],
                          "helfer": f.helfer, "helfer_version": f.helfer_version} for f in merkmale],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"{h.name} {h.version}: {len(merkmale)} Merkmal(e), {len(k.daten.zips)} Tag(e)")
        for f in merkmale:
            print(f"{f.nr:>3}  {f.kategorie:<28} {f.schwere:<8} {f.text}")
        for kategorie, grund in nicht_geprueft.items():
            print(f"  –  {kategorie:<28} nicht geprüft: {grund}")
        for kategorie, liste in verworfen.items():
            print(f"  –  {kategorie:<28} verworfen: {len(liste)} (Einzelheiten mit --json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
