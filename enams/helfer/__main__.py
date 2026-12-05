"""Analyse-Helfer von der Kommandozeile aufrufen (ohne KI, nur Messdaten).

  python -m enams.helfer liste
  python -m enams.helfer luecken --tageszips testdaten --von 2026-11-23 --bis 2026-11-29
  python -m enams.helfer raster  --tageszips testdaten --von 2026-11-30 --bis 2026-11-30 --bereich 0.45-1.75 --json

Jedes Finding nennt den Helfer und dessen Version. Mit --json entsteht ein maschinenlesbares Protokoll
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


def baue_kontext(helfer_name: str, ordner: Path, tage: list[dt.date], bereiche: list[tuple[float, float]], cfg: dict):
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
    if helfer_name in ("raster", "aenderung", "linien"):
        k.spektren = [lese_tageszip(z, "RMS", [(lo * 1e6, hi * 1e6)]) for lo, hi in bereiche for z in zips.values()]
    if helfer_name == "linien":
        k.lf = [lese_tageszip(z, "RMS", [(66e3, 200e3)]) for z in zips.values()]
    return k, zips


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.helfer", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("helfer", help="Name des Helfers oder 'liste'")
    ap.add_argument("--tageszips", type=Path, help="Ordner mit Tages-ZIPs (z. B. 332_2026-11-30.zip)")
    ap.add_argument("--von"); ap.add_argument("--bis")
    ap.add_argument("--bereich", action="append", default=[], help="Frequenzbereich in MHz, z. B. 0.45-1.75 (mehrfach möglich)")
    ap.add_argument("--json", action="store_true", help="Protokoll als JSON ausgeben")
    a = ap.parse_args(argv)
    helfer = alle()
    if a.helfer == "liste":
        for h in helfer.values():
            print(f"{h.name:<13} {h.version:<8} {', '.join(h.kategorien)}\n{'':22}{h.beschreibung}")
        return 0
    if a.helfer not in helfer:
        print(f"Unbekannter Helfer '{a.helfer}'. Verfügbar: {', '.join(helfer)}", file=sys.stderr); return 2
    if not (a.tageszips and a.von and a.bis):
        print("Bitte --tageszips, --von und --bis angeben.", file=sys.stderr); return 2
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    if a.bereich:
        bereiche = [tuple(float(x) for x in b.split("-")) for b in a.bereich]
    elif a.helfer in ("aenderung", "linien"):                 # Default: Bänder des Berichts
        bereiche = [tuple(x / 1e3 for x in cfg["baender_khz"][n]) for n in cfg.get("bericht", {}).get("baender", [])]
    else:
        bereiche = [(0.45, 1.75)]
    k, zips = baue_kontext(a.helfer, a.tageszips, _tage(a.von, a.bis), bereiche, cfg)
    h = helfer[a.helfer]
    findings = h.funktion(k)
    findings.sort(key=lambda f: min(s[0] for s in f.spans))
    if a.json:
        print(json.dumps({
            "programm": f"ENAMS-Auswertung {__version__}", "helfer": h.name, "version": h.version, "kategorien": h.kategorien,
            "zeitraum": [a.von, a.bis], "bereiche_mhz": bereiche if a.helfer in ("raster", "aenderung", "linien") else None,
            "parameter": {s: cfg.get(s) for s in ("findings", "dcf77", "raster", "aenderung", "linien")},
            "eingaben": [{"datei": z.name, "sha256": sha256(str(z))} for z in zips.values()],
            "findings": [{"kategorie": f.kategorie, "schwere": f.schwere, "text": f.text, "kennzahlen": f.kennzahlen,
                          "zeitbereiche": [[x.isoformat(), y.isoformat()] for x, y in f.spans],
                          "helfer": f.helfer, "helfer_version": f.helfer_version} for f in findings],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"{h.name} {h.version}: {len(findings)} Finding(s), {len(zips)} Tag(e)")
        for i, f in enumerate(findings, 1):
            print(f"{i:>3}  {f.kategorie:<28} {f.schwere:<8} {f.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
