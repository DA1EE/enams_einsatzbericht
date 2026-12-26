"""Gemeinsamer Teil der Webdienste (wetter, kp_index, gewitter): eine Adresse abrufen und die Rohdaten eines früheren Berichts
wieder einlesen. Nur Python-Standardbibliothek (urllib), keine Zugangsdaten nötig."""
from __future__ import annotations
import hashlib, json, urllib.error, urllib.request, zipfile
from collections.abc import Collection
from pathlib import Path


def hole(url: str, timeout: float, programm: str, dienst: str, fehler: type[Exception]) -> bytes:
    """Answer of the service `dienst`; without one, `fehler` is raised with the reason for the log."""
    anfrage = urllib.request.Request(url, headers={"User-Agent": f"ENAMS-Auswertung/{programm}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as antwort:
            return antwort.read()
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8", "replace")).get("detail", "")
        except (ValueError, AttributeError):
            detail = ""
        raise fehler(f"{dienst} antwortet mit HTTP {e.code}{': ' + str(detail) if detail else ''}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise fehler(f"{dienst} nicht erreichbar ({getattr(e, 'reason', e)})") from None


def lies_rohdaten(pfad: Path, namen: Collection[str], inhalt: str, fehler: type[Exception]) -> tuple[str, bytes, str]:
    """(name, content, origin as text) of stored raw data: the file itself, or in the raw data ZIP of an earlier report the first
    file with one of the names `namen`. If the ZIP has none, `fehler` says that it does not contain `inhalt`."""
    pfad = Path(pfad)
    if pfad.suffix.lower() == ".zip":
        with zipfile.ZipFile(pfad) as z:
            name = next((n for n in z.namelist() if n in namen), None)
            if name is None:
                raise fehler(f"{pfad.name} enthält {inhalt}")
            roh = z.read(name)
    else:
        name, roh = pfad.name, pfad.read_bytes()
    return name, roh, f"aus gespeicherter Datei {pfad.name} (SHA-256 {hashlib.sha256(roh).hexdigest()[:12]}…)"
