"""Analyse-Helfer von der Kommandozeile aufrufen (ohne KI, nur Messdaten).

  python -m enams.helfer list
  python -m enams.helfer luecken --day-zips testdaten --from 2026-11-23 --to 2026-11-29
  python -m enams.helfer raster  --day-zips testdaten --from 2026-11-30 --to 2026-11-30 --range 0.45-1.75 --json
  python -m enams.helfer tagesgang --day-zips testdaten --from 2026-11-23 --to 2026-11-29 --weather-file <Rohdaten.zip>

Jedes Merkmal nennt den Helfer und dessen Version. Mit --json entsteht ein maschinenlesbares Protokoll
inklusive der verwendeten Parameter und Eingabedateien (SHA-256), damit das Ergebnis nachvollziehbar bleibt.
"""
from __future__ import annotations
import argparse, datetime as dt, json, re, sys
from pathlib import Path
import numpy as np
import pandas as pd
from .. import __version__
from ..konfig import lade, standort, LOKAL_PFAD, DEFAULT_PFAD
from ..bericht_id import sha256
from ..quellen.csv_dateien import lese_tageszip, zeiten_aus_tageszip
from . import alle


def _tage(von: str, bis: str) -> list[dt.date]:
    a, b = dt.date.fromisoformat(von), dt.date.fromisoformat(bis)
    return [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]


def _zips(ordner: Path, tage: list[dt.date]) -> dict[dt.date, Path]:
    out = {}
    for z in sorted(ordner.glob("*_*.zip")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})\.zip$", z.name)
        if m and dt.date.fromisoformat(m.group(1)) in tage:
            out[dt.date.fromisoformat(m.group(1))] = z
    return out


BAND_HELFER = ("raster", "aenderung", "linien", "tagesgang", "wochengang", "streuung", "sprung", "wetterbezug")


def baue_kontext(helfer_name: str, ordner: Path, tage: list[dt.date], bereiche: list[tuple[float, float]], cfg: dict,
                 wetter_datei: Path | None = None):
    from ..erkenner import Kontext
    from ..dcf77 import kennzahlen
    zips = _zips(ordner, tage)
    vorhanden = {t for z in zips.values() for t in zeiten_aus_tageszip(z)}
    zeiten = sorted(vorhanden)
    raster_min = int(round(np.median(np.diff([t.timestamp() for t in zeiten])) / 60)) if len(zeiten) > 1 else 10
    k = Kontext(cfg=cfg, tage=tage, raster_min=raster_min, vorhanden=vorhanden)
    k.standort, k.standort_ist_default = standort(None, cfg)
    if helfer_name == "dcf77":
        zeilen = []
        for z in zips.values():
            sp = lese_tageszip(z, "RMS", [(70e3, 85e3)])
            kz = kennzahlen(sp)
            zeilen += [(t, kz["traeger"][j], kz["rauschen"][j], kz["1.52 kHz"][j], kz["9.15 kHz"][j]) for j, t in enumerate(sp.zeiten_utc)]
        k.dcf = pd.DataFrame(zeilen, columns=["zeit", "traeger", "rauschen", "l152", "l915"])
    if helfer_name in ("aenderung", "sprung"):                          # ranges and the noise beside them in one pass
        from ..tagesauszug import nachbarpegel
        for z in zips.values():
            voll = lese_tageszip(z, "RMS")
            k.spektren += [voll.band(lo * 1e6, hi * 1e6) for lo, hi in bereiche]
            k.nachbarn.append(nachbarpegel(voll, [(lo * 1e6, hi * 1e6) for lo, hi in bereiche], cfg))
    elif helfer_name in BAND_HELFER:
        k.spektren = [lese_tageszip(z, "RMS", [(lo * 1e6, hi * 1e6)]) for lo, hi in bereiche for z in zips.values()]
    if helfer_name in ("breitband", "kanten", "dauertraeger"):          # volles Spektrum je Tag
        from ..bericht.daten import verdichten
        from ..tagesauszug import tageslinien
        for z in zips.values():
            voll = lese_tageszip(z, "RMS")
            if helfer_name == "dauertraeger":
                k.traeger.append(tageslinien(voll, cfg))
            else:
                k.uebersicht.append(verdichten(voll, cfg.get("report", {}).get("overview_block_khz", 30.0) * 1e3))
    if helfer_name == "dauertraeger":                                   # raster searches the day files for the combs of the carriers
        k.tageszips = zips
    if wetter_datei:
        from ..quellen.wetter import lade_datei
        k.wetter = lade_datei(wetter_datei, tage[0], tage[-1])
    if helfer_name == "linien":
        k.lf = [lese_tageszip(z, "RMS", [(66e3, 200e3)]) for z in zips.values()]
    return k, zips


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.helfer", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("helfer", help="Name des Helfers oder 'list'")
    ap.add_argument("--day-zips", dest="tageszips", metavar="DIR", type=Path, help="Ordner mit Tages-ZIPs (z. B. 332_2026-11-30.zip)")
    ap.add_argument("--from", dest="von", metavar="DATE"); ap.add_argument("--to", dest="bis", metavar="DATE")
    ap.add_argument("--range", dest="bereich", metavar="RANGE", action="append", default=[], help="Frequenzbereich in MHz, z. B. 0.45-1.75 (mehrfach möglich)")
    ap.add_argument("--json", action="store_true", help="Protokoll als JSON ausgeben")
    ap.add_argument("--weather-file", dest="wetter_datei", metavar="FILE", type=Path, help="gespeicherte Wetterdaten (JSON oder Rohdaten-ZIP) für tagesgang, wetterbezug")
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
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    if a.bereich:
        bereiche = [tuple(float(x) for x in b.split("-")) for b in a.bereich]
    elif a.helfer in BAND_HELFER[1:]:                         # Default: Bänder des Berichts
        bereiche = [tuple(x / 1e3 for x in cfg["bands_khz"][n]) for n in cfg.get("report", {}).get("bands", [])]
    else:
        bereiche = [(0.45, 1.75)]
    k, zips = baue_kontext(a.helfer, a.tageszips, _tage(a.von, a.bis), bereiche, cfg, a.wetter_datei)
    h = helfer[a.helfer]
    merkmale = h.funktion(k)
    merkmale.sort(key=lambda f: min(s[0] for s in f.spans))
    if a.json:
        print(json.dumps({
            "programm": f"ENAMS-Auswertung {__version__}", "helfer": h.name, "version": h.version, "kategorien": h.kategorien,
            "zeitraum": [a.von, a.bis], "bereiche_mhz": bereiche if a.helfer in BAND_HELFER else None,
            "parameter": {s: cfg.get(s) for s in ("merkmale", "dcf77", "raster", "aenderung", "linien", "tagesgang", "wochengang",
                                                  "streuung", "sprung", "wetterbezug", "breitband", "kanten", "dauertraeger",
                                                  "broadcast_khz")},
            "nicht_geprueft": k.nicht_geprueft, "verworfen": k.verworfen,
            "eingaben": [{"datei": z.name, "sha256": sha256(str(z))} for z in zips.values()],
            "merkmale": [{"kategorie": f.kategorie, "schwere": f.schwere, "text": f.text, "kennzahlen": f.alle_kennzahlen(),
                          "zeitbereiche": [[x.isoformat(), y.isoformat()] for x, y in f.spans],
                          "helfer": f.helfer, "helfer_version": f.helfer_version} for f in merkmale],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"{h.name} {h.version}: {len(merkmale)} Merkmal(e), {len(zips)} Tag(e)")
        for i, f in enumerate(merkmale, 1):
            print(f"{i:>3}  {f.kategorie:<28} {f.schwere:<8} {f.text}")
        for kategorie, grund in sorted((s, g) for s, g in k.nicht_geprueft.items() if s in h.kategorien):
            print(f"  –  {kategorie:<28} nicht geprüft: {grund}")
        for kategorie, liste in sorted(k.verworfen.items()):
            print(f"  –  {kategorie:<28} verworfen: {len(liste)} (Einzelheiten mit --json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
