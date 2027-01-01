"""Tages-ZIPs aus der Gerätedatenbank erzeugen (Abgleich, zugleich lokaler Cache).

Bericht, Helfer und Rohdaten-ZIP arbeiten mit Tages-ZIPs <Station>_<Datum>.zip. Im lokalen Modus holt der Abgleich die
Messungen eines Tages aus ENAMSpublic.aligneddata und schreibt sie im Format des Geräts (RSFS/PSFS-CSV, Semikolon,
Dezimalkomma, Zeile = Frequenz in Hz, Spalte = Uhrzeit UTC, Wert = Feldstärke je Bin in dBµV/m). Anders als der
CSV-Export des Geräts enthalten diese Dateien den ganzen Tag einschließlich der letzten Stunde.

Regeln:
- Eine Tagesdatei des Geräts (ohne Kennung des Programms im ZIP-Kommentar) wird nie überschrieben. Fehlen ihr Messzeiten
  (der CSV-Export des Geräts endet um 22:50), holt der Abgleich nur diesen Zeitraum aus der Datenbank und schreibt die
  dort vorhandenen Messungen in <Station>_<Datum>_ergaenzung.zip daneben (gleiches Format, Kennung im ZIP-Kommentar).
  Für die Ergänzung gelten dieselben Regeln wie für eine selbst erzeugte Tagesdatei.
- Eine selbst erzeugte Datei gilt als vollständig, wenn sie nach Tagesende + nachlauf_min abgerufen wurde; sonst (z. B.
  der laufende Tag) wird sie beim nächsten Abgleich ersetzt.
- Geschrieben wird erst in eine temporäre Datei, dann umbenannt: Ein abgebrochener Abgleich hinterlässt keine halbe Datei.
"""
from __future__ import annotations
import datetime as dt, json, os, zipfile
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from .csv_dateien import eingabedateien, ergaenzung_pfad, zeiten_aus_tageszip

KENNUNG = "ENAMS-Auswertung"
UTC = dt.timezone.utc
GERAET_ZEITZONE = ZoneInfo("Europe/Berlin")           # the device stamps the files in its ZIP with local time


def csv_text(f_hz: np.ndarray, zeiten: list[dt.datetime], werte: np.ndarray) -> bytes:
    """Eine RSFS- bzw. PSFS-Datei wie vom Gerät: Kopf 'Frequency;HH:MM;…', Frequenz mit voller Genauigkeit."""
    kopf = "Frequency;" + ";".join(f"{t:%H:%M}" for t in zeiten) + "\n"
    index = [repr(float(f)).replace(".", ",") for f in f_hz]
    rumpf = pd.DataFrame(werte, index=index).to_csv(sep=";", decimal=",", float_format="%.8g", header=False,
                                                     lineterminator="\n")
    return (kopf + rumpf).encode("utf-8")


def schreibe_tageszip(ziel: Path, station: int, tag: dt.date, messungen: list[dict], abgerufen: dt.datetime,
                      programm: str, ergaenzt: str | None = None) -> Path:
    """Messungen eines Tages (dekodiert, siehe datenbank.dekodiere_messung) als Tages-ZIP schreiben;
    ergaenzt = Name der Gerätedatei, wenn es eine Ergänzung ist."""
    je_zeit = {m["messzeit_utc"]: m for m in messungen}                 # doppelte Messzeit: letzte zählt
    d = [je_zeit[t] for t in sorted(je_zeit)]
    for schluessel in ("rms_dbuvm", "peak_dbuvm"):
        if len({x[schluessel].size for x in d}) > 1:
            raise ValueError(f"{tag}: Messungen mit unterschiedlicher Bin-Zahl ({schluessel}) – Gerätekonfiguration geändert?")
    zeiten = [x["messzeit_utc"] for x in d]
    kommentar = {"erzeugt_von": programm, "quelle": "datenbank", "abgerufen_utc": abgerufen.astimezone(UTC).isoformat(),
                 "messungen": len(d), "erste": zeiten[0].isoformat(), "letzte": zeiten[-1].isoformat()}
    if ergaenzt:
        kommentar["ergaenzt"] = ergaenzt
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


def abrufzeit(zip_pfad: Path) -> dt.datetime | None:
    """When the data of a day were retrieved (UTC), the latest of day file and supplement: from the mark of the program, in a file of
    the device from the time stamps inside the ZIP (the date of the file itself changes with every copy). None = unknown."""
    zeiten = []
    for p in eingabedateien(zip_pfad):
        try:
            if k := herkunft(p):
                zeiten.append(dt.datetime.fromisoformat(k["abgerufen_utc"]).astimezone(UTC))
            else:
                with zipfile.ZipFile(p) as z:
                    zeiten.append(dt.datetime(*max(x.date_time for x in z.infolist()), tzinfo=GERAET_ZEITZONE).astimezone(UTC))
        except (zipfile.BadZipFile, ValueError, KeyError, OSError):
            pass
    return max(zeiten, default=None)


def _vollstaendig(k: dict | None, tag: dt.date, nachlauf_min: float) -> bool:
    """Selbst erzeugte Datei nach Tagesende + Nachlauf abgerufen?"""
    tagesende = dt.datetime.combine(tag + dt.timedelta(days=1), dt.time(), UTC)
    return bool(k) and dt.datetime.fromisoformat(k["abgerufen_utc"]) >= tagesende + dt.timedelta(minutes=nachlauf_min)


def fehlende_zeiten(vorhanden: list[dt.datetime], tag: dt.date, raster_min: int | None = None) -> list[dt.datetime]:
    """Messzeiten des Tagesrasters, die nicht vorhanden sind; Raster aus den vorhandenen Zeiten (sonst 10 min)."""
    if raster_min is None:
        d = np.diff(sorted(t.timestamp() for t in vorhanden))
        raster_min = int(round(np.median(d) / 60)) if len(d) else 10
    raster_min = raster_min if raster_min > 0 else 10
    start = dt.datetime.combine(tag, dt.time(), UTC)
    da = set(vorhanden)
    return [t for t in (start + dt.timedelta(minutes=raster_min * i) for i in range(24 * 60 // raster_min)) if t not in da]


def _ergaenze(ziel: Path, station: int, tag: dt.date, hole: Callable, jetzt: dt.datetime, programm: str,
              nachlauf_min: float, neu: bool) -> dict:
    """Tagesdatei des Geräts: fehlende Messzeiten aus der Datenbank in die Ergänzungsdatei holen."""
    erg = ergaenzung_pfad(ziel)
    vorher = herkunft(erg) if erg.exists() else None
    if vorher and not neu and _vollstaendig(vorher, tag, nachlauf_min):
        return {"tag": tag, "status": "geraet", "ergaenzt": vorher.get("messungen"), "datei": ziel, "ergaenzung": erg}
    geraet = zeiten_aus_tageszip(ziel, mit_ergaenzung=False)
    fehlend = fehlende_zeiten(geraet, tag)
    if not fehlend:
        return {"tag": tag, "status": "geraet", "datei": ziel}
    raster = dt.timedelta(minutes=10) if len(fehlend) < 2 else min(b - a for a, b in zip(fehlend, fehlend[1:]))
    da = set(geraet)
    messungen = [m for m in hole(tag, fehlend[0], fehlend[-1] + raster) if m["messzeit_utc"] not in da]
    if not messungen:
        return {"tag": tag, "status": "geraet", "datei": ziel, "fehlend": len(fehlend),
                **({"ergaenzt": vorher.get("messungen"), "ergaenzung": erg} if vorher else {})}
    schreibe_tageszip(erg, station, tag, messungen, jetzt, programm, ergaenzt=ziel.name)
    return {"tag": tag, "status": "ergaenzt", "messungen": len({m["messzeit_utc"] for m in messungen}),
            "datei": ziel, "ergaenzung": erg}


def abgleich(ordner: Path, tage: list[dt.date], station: int, hole: Callable[..., list[dict]], jetzt: dt.datetime,
             programm: str, nachlauf_min: float = 60, neu: bool = False) -> list[dict]:
    """Fehlende oder unvollständige Tage aus der Datenbank holen. hole(tag, von=None, bis=None) liefert die dekodierten
    Messungen des Tages bzw. des Zeitraums von..bis (UTC, für die Ergänzung einer Gerätedatei).
    Ergebnis je Tag: status geraet | ergaenzt | aktuell | geschrieben | aktualisiert | leer, dazu Messungen und Datei."""
    ordner.mkdir(parents=True, exist_ok=True)
    out = []
    for tag in tage:
        ziel = ordner / f"{station}_{tag}.zip"
        vorher = herkunft(ziel) if ziel.exists() else None
        if ziel.exists() and vorher is None:
            out.append(_ergaenze(ziel, station, tag, hole, jetzt, programm, nachlauf_min, neu))
            continue
        if vorher and not neu and _vollstaendig(vorher, tag, nachlauf_min):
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
