"""Tages-ZIPs aus der Gerätedatenbank erzeugen (Abgleich, zugleich lokaler Cache).

Bericht, Helfer und Rohdaten-ZIP arbeiten mit Tages-ZIPs <Station>_<Datum>.zip. Im lokalen Modus holt der Abgleich die
Messungen eines Tages aus ENAMSpublic.aligneddata und schreibt sie im Format des Geräts (RSFS/PSFS-CSV, Semikolon,
Dezimalkomma, Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC, Wert = Feldstärke je Bin in dBµV/m). Anders als der
CSV-Export des Geräts enthalten diese Dateien den ganzen Tag einschließlich der letzten Stunde.

Regeln:
- Eine Tagesdatei des Geräts (ohne Kennung des Programms im ZIP-Kommentar) wird nie überschrieben.
- Eine selbst erzeugte Datei gilt als vollständig, wenn sie nach Tagesende + nachlauf_min abgerufen wurde; sonst (z. B.
  der laufende Tag) wird sie beim nächsten Abgleich ersetzt.
- Geschrieben wird erst in eine temporäre Datei, dann umbenannt: Ein abgebrochener Abgleich hinterlässt keine halbe Datei.
"""
from __future__ import annotations
import datetime as dt, json, os, zipfile
from pathlib import Path
from typing import Callable
import numpy as np
import pandas as pd

KENNUNG = "ENAMS-Auswertung"
UTC = dt.timezone.utc


def csv_text(f_hz: np.ndarray, zeiten: list[dt.datetime], werte: np.ndarray) -> bytes:
    """Eine RSFS- bzw. PSFS-Datei wie vom Gerät: Kopf 'Frequency;HH:MM;…', Frequenz mit voller Genauigkeit."""
    kopf = "Frequency;" + ";".join(f"{t:%H:%M}" for t in zeiten) + "\n"
    index = [repr(float(f)).replace(".", ",") for f in f_hz]
    rumpf = pd.DataFrame(werte, index=index).to_csv(sep=";", decimal=",", float_format="%.8g", header=False,
                                                     lineterminator="\n")
    return (kopf + rumpf).encode("utf-8")


def schreibe_tageszip(ziel: Path, station: int, tag: dt.date, messungen: list[dict], abgerufen: dt.datetime,
                      programm: str) -> Path:
    """Messungen eines Tages (dekodiert, siehe datenbank.dekodiere_messung) als Tages-ZIP schreiben."""
    je_zeit = {m["messzeit_utc"]: m for m in messungen}                 # doppelte Messzeit: letzte zählt
    d = [je_zeit[t] for t in sorted(je_zeit)]
    for schluessel in ("rms_dbuvm", "peak_dbuvm"):
        if len({x[schluessel].size for x in d}) > 1:
            raise ValueError(f"{tag}: Messungen mit unterschiedlicher Bin-Zahl ({schluessel}) – Gerätekonfiguration geändert?")
    zeiten = [x["messzeit_utc"] for x in d]
    kommentar = {"erzeugt_von": programm, "quelle": "datenbank", "abgerufen_utc": abgerufen.astimezone(UTC).isoformat(),
                 "messungen": len(d), "erste": zeiten[0].isoformat(), "letzte": zeiten[-1].isoformat()}
    tmp = ziel.with_name(ziel.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.comment = json.dumps(kommentar).encode("utf-8")
        z.writestr(f"RSFS{station}_{tag}.csv",
                   csv_text(d[0]["f_rms"], zeiten, np.column_stack([x["rms_dbuvm"] for x in d])))
        z.writestr(f"PSFS{station}_{tag}.csv",
                   csv_text(d[0]["f_peak"], zeiten, np.column_stack([x["peak_dbuvm"] for x in d])))
    os.replace(tmp, ziel)
    return ziel


def herkunft(pfad: Path) -> dict | None:
    """Kennung einer vom Programm erzeugten Tagesdatei; None = Datei des Geräts (oder unbekannt)."""
    try:
        with zipfile.ZipFile(pfad) as z:
            k = json.loads(z.comment.decode("utf-8")) if z.comment else None
    except (zipfile.BadZipFile, ValueError, OSError):
        return None
    return k if isinstance(k, dict) and str(k.get("erzeugt_von", "")).startswith(KENNUNG) else None


def abgleich(ordner: Path, tage: list[dt.date], station: int, hole: Callable[[dt.date], list[dict]], jetzt: dt.datetime,
             programm: str, nachlauf_min: float = 60, neu: bool = False) -> list[dict]:
    """Fehlende oder unvollständige Tage aus der Datenbank holen. hole(tag) liefert die dekodierten Messungen des Tages.
    Ergebnis je Tag: status geraet | aktuell | geschrieben | aktualisiert | leer, dazu Messungen und Datei."""
    ordner.mkdir(parents=True, exist_ok=True)
    out = []
    for tag in tage:
        ziel = ordner / f"{station}_{tag}.zip"
        vorher = herkunft(ziel) if ziel.exists() else None
        if ziel.exists() and vorher is None:
            out.append({"tag": tag, "status": "geraet", "datei": ziel})
            continue
        tagesende = dt.datetime.combine(tag + dt.timedelta(days=1), dt.time(), UTC)
        if vorher and not neu and \
                dt.datetime.fromisoformat(vorher["abgerufen_utc"]) >= tagesende + dt.timedelta(minutes=nachlauf_min):
            out.append({"tag": tag, "status": "aktuell", "messungen": vorher.get("messungen"), "datei": ziel})
            continue
        messungen = hole(tag)
        if not messungen:
            out.append({"tag": tag, "status": "leer", "messungen": 0, "datei": ziel if vorher else None})
            continue
        schreibe_tageszip(ziel, station, tag, messungen, jetzt, programm)
        out.append({"tag": tag, "status": "aktualisiert" if vorher else "geschrieben",
                    "messungen": len({m["messzeit_utc"] for m in messungen}), "datei": ziel})
    return out
