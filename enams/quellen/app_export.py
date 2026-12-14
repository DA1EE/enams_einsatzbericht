"""Exporte der App „Eingriffsprotokoll und Gerätebuch“ einlesen (Schnittstellenspezifikation, Anhang G).

Formate: enams-logbook/1 (Gerätebuch), enams-interventions/1 (Eingriffe) und enams-full/1 (Gesamtexport, beides).
Jede Datei wird gegen das JSON-Schema ihres Formats geprüft (Draft 2020-12, Ordner schemas/). Die Schemata erlauben
zusätzliche Felder; Felder, die das Programm nicht kennt, werden ignoriert (G.12).
"""
from __future__ import annotations
import datetime as dt
import functools
import json
from pathlib import Path

SCHEMA_ORDNER = Path(__file__).parent / "schemas"
SCHEMATA = {"enams-logbook/1": "enams-logbook-1.schema.json",
            "enams-interventions/1": "enams-interventions-1.schema.json",
            "enams-full/1": "enams-full-1.schema.json"}
MAX_SCHEMA_FEHLER = 5
ALTE_FASSUNG = ("enams-logbook/1", "enams-full/1")   # bis App 0.2.1 mit Feldkatalog site_fields (G.12, einmalige Ausnahme)


class ExportFehler(ValueError):
    """Datei ist kein gültiger Export eines unterstützten Formats."""


@functools.cache
def _pruefer(format_: str):
    import jsonschema
    schema = json.loads((SCHEMA_ORDNER / SCHEMATA[format_]).read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def lese(pfad: str | Path, formate: tuple[str, ...]) -> dict:
    """Export lesen und prüfen (G.13 Nr. 1–3): gültiges JSON in UTF-8, bekanntes Format, erfüllt das Schema.
    formate: die Formate, die der Aufrufer verarbeiten kann. Verstoß: ExportFehler mit Dateiname und Grund."""
    name = Path(pfad).name
    try:
        daten = json.loads(Path(pfad).read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        raise ExportFehler(f"{name}: keine UTF-8-Datei") from None
    except json.JSONDecodeError as e:
        raise ExportFehler(f"{name}: kein gültiges JSON ({e.msg}, Zeile {e.lineno})") from None
    format_ = daten.get("format") if isinstance(daten, dict) else None
    if format_ not in formate:
        raise ExportFehler(f"{name}: Format {format_ or '(ohne Kennung)'} wird nicht unterstützt, erwartet "
                           + " oder ".join(formate))
    fehler = sorted(_pruefer(format_).iter_errors(daten), key=lambda f: list(f.absolute_path))
    if fehler and format_ in ALTE_FASSUNG and "site_fields" in daten:
        raise ExportFehler(f"{name}: {format_} in der alten Fassung (App {daten.get('app_version')}, schema_version "
                           f"{daten.get('schema_version')}, Umfeld mit Gültigkeitszeiträumen) wird nicht mehr unterstützt; "
                           "bitte mit der App ab 0.3.0 neu exportieren")
    if fehler:
        zeilen = [f"  {'/'.join(str(x) for x in f.absolute_path) or '(Wurzel)'}: {f.message}" for f in fehler[:MAX_SCHEMA_FEHLER]]
        mehr = f"\n  … und {len(fehler) - MAX_SCHEMA_FEHLER} weitere" if len(fehler) > MAX_SCHEMA_FEHLER else ""
        raise ExportFehler(f"{name}: erfüllt das Schema von {format_} nicht:\n" + "\n".join(zeilen) + mehr)
    return daten


def zeit(text: str | None) -> dt.datetime | None:
    """Zeitpunkt YYYY-MM-DDTHH:MM:SSZ (vom Schema geprüft) als datetime in UTC; None bleibt None."""
    return None if text is None else dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def station(daten: dict) -> int | None:
    """ENAMS-ID der Station: im Kopf (station) oder, beim Gesamtexport, aus device.enams_id; None = nicht erfasst.
    Weichen Kopf und Geräteangaben voneinander ab, ist die Datei beschädigt oder von Hand bearbeitet (G.13 Nr. 4)."""
    kopf = daten.get("station")
    geraet = (daten.get("device") or {}).get("enams_id")
    if kopf is not None and geraet is not None and kopf != geraet:
        raise ExportFehler(f"Station im Kopf ({kopf}) und in den Geräteangaben ({geraet}) weichen voneinander ab")
    return kopf if kopf is not None else geraet


def doppelte_uids(datensaetze: list[dict], was: str) -> None:
    """uids sind je Tabelle eindeutig (von der App garantiert); sonst ist die Datei beschädigt."""
    gesehen: set[str] = set()
    for d in datensaetze:
        if d["uid"] in gesehen:
            raise ExportFehler(f"{was} {d['uid']} kommt mehrfach vor")
        gesehen.add(d["uid"])
