"""Einsatzbericht von der Kommandozeile erzeugen.

  python -m enams.bericht --tageszips <Ordner> --von 2026-11-23 --bis 2026-11-29
  python -m enams.bericht --tageszips <Ordner> --von 2026-11-23 --bis 2026-11-29 --baender "80 m" "40 m" --ohne-rohdaten
  python -m enams.bericht ... --bericht-id 019aeb2c-... --version 2 --formular bericht.yaml   (neue Version desselben Berichts)

Ohne --tageszips gilt ENAMS_TESTDATEN. Ausgabe nach --ausgabe, Default berichte/ (oder ENAMS_BERICHTE).
Das Gerätebuch wird als ENAMS_Geraetebuch.ods im Ordner der Tagesdateien gesucht, wenn --geraetebuch fehlt.
"""
from __future__ import annotations
import argparse, datetime as dt, os, sys, time, uuid
from pathlib import Path
from ..konfig import lade, LOKAL_PFAD, DEFAULT_PFAD, WURZEL
from .erzeugen import Auftrag, erzeuge, lade_formular, standard_ausgabe, standard_geraetebuch


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.bericht", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tageszips", type=Path, default=os.environ.get("ENAMS_TESTDATEN"),
                    help="Ordner mit Tages-ZIPs <Station>_<Datum>.zip (Default: ENAMS_TESTDATEN)")
    ap.add_argument("--von", required=True, type=dt.date.fromisoformat, help="erster Tag (UTC), JJJJ-MM-TT")
    ap.add_argument("--bis", required=True, type=dt.date.fromisoformat, help="letzter Tag (UTC), JJJJ-MM-TT")
    ap.add_argument("--station", type=int, help="nur nötig, wenn der Ordner Tagesdateien mehrerer Stationen enthält")
    ap.add_argument("--baender", nargs="+", metavar="BAND", help='Bänder, z. B. "80 m" "40 m" (Default: bericht.baender)')
    ap.add_argument("--ausgabe", type=Path, default=standard_ausgabe(), help="Ausgabeordner (Default: %(default)s)")
    ap.add_argument("--geraetebuch", type=Path, help="Gerätebuch (.ods)")
    ap.add_argument("--protokoll", type=Path, help="Eingriffsprotokoll (SQLite), Default aus der Konfiguration")
    ap.add_argument("--formular", type=Path, help="Formularangaben als YAML (Vorlage: vorlagen/bericht_formular.yaml)")
    ap.add_argument("--bericht-id", type=uuid.UUID, help="bestehende Bericht-ID für eine neue Version")
    ap.add_argument("--version", type=int, default=1, help="Versionsnummer (Default: 1)")
    z = ap.add_mutually_exclusive_group()
    z.add_argument("--mit-rohdaten", dest="rohdaten", action="store_true", default=None, help="Rohdaten-ZIP anlegen")
    z.add_argument("--ohne-rohdaten", dest="rohdaten", action="store_false", help="kein Rohdaten-ZIP")
    ap.add_argument("--nur-html", action="store_true", help="kein PDF erzeugen")
    ap.add_argument("--wetter-datei", type=Path, help="gespeicherte Wetterdaten statt neuem Abruf: Rohdaten-ZIP eines früheren "
                                                       "Berichts oder dessen wetter/*.json (für eine neue Version mit gleichen Daten)")
    a = ap.parse_args(argv)

    if not a.tageszips or not Path(a.tageszips).is_dir():
        print("Bitte --tageszips mit einem vorhandenen Ordner angeben (oder ENAMS_TESTDATEN setzen).", file=sys.stderr)
        return 2
    if a.version < 1 or (a.version > 1 and a.bericht_id is None):
        print("Eine Version > 1 braucht die Bericht-ID der ersten Version (--bericht-id).", file=sys.stderr)
        return 2
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    tageszips = Path(a.tageszips)
    protokoll = a.protokoll or WURZEL / cfg["protokoll"]["datenbank"]
    auftrag = Auftrag(tageszips=tageszips, von=a.von, bis=a.bis, ausgabe=a.ausgabe, cfg=cfg, baender=a.baender, station=a.station,
                      geraetebuch=a.geraetebuch or standard_geraetebuch(tageszips), protokoll=protokoll,
                      formular=lade_formular(a.formular), bericht_id=a.bericht_id, version=a.version,
                      rohdaten_zip=a.rohdaten, pdf=not a.nur_html, wetter_datei=a.wetter_datei)
    start = time.time()
    try:
        e = erzeuge(auftrag, fortschritt=lambda t: print(t, file=sys.stderr, flush=True))
    except (FileNotFoundError, ValueError) as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1
    s = e.kennzahlen.findings_je_schwere
    print(f"Bericht {e.bericht_id} v{e.version}: {len(e.findings)} Findings ({s['fehler']} Fehler, {s['warnung']} Warnungen, "
          f"{s['info']} Hinweise), Datenabdeckung {e.kennzahlen.abdeckung * 100:.1f} %, {time.time() - start:.0f} s")
    for art, pfad in e.dateien.items():
        print(f"  {art:<12} {pfad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
