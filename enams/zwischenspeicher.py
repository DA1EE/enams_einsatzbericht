"""Zwischenspeicher für aufwendige Zwischenergebnisse je Eingabedatei (ab Programmversion 0.21.0, Architektur 7i).

Ein Eintrag gilt für genau eine Eingabedatei (z. B. eine Tagesdatei) mit genau diesem Inhalt und genau diesem
Rechenweg: Der Schlüssel enthält die SHA-256 der Eingabedatei und aller Dateien, die mit ihr gelesen werden (z. B.
der Ergänzung einer Tagesdatei), die SHA-256 der Quelltexte, die das Ergebnis bestimmen (z. B. Helfer und
Einleseroutine), und die Parameter. Ändert sich eines davon, auch ohne neue Versionsnummer, passt der Schlüssel
nicht mehr und das Ergebnis wird neu berechnet.

Ablage: <cache.directory>/<Bereich>/<Name der Eingabedatei>_<Schlüssel>.json.gz (gzip-komprimiertes JSON),
Default daten/cache relativ zum Projektordner (im Container /app/daten/cache). Beim Schreiben entfallen ältere
Einträge derselben Eingabedatei im selben Bereich. Abschalten mit cache.enabled = false; der Ordner darf jederzeit
gelöscht werden.
"""
from __future__ import annotations
import gzip, hashlib, json, os, tempfile
from collections.abc import Iterable
from pathlib import Path
from .bericht_id import sha256
from .konfig import WURZEL, abschnitt

STANDARD = {"enabled": True, "directory": "daten/cache"}


def ordner(cfg: dict | None, bereich: str) -> Path | None:
    """Ordner eines Bereichs (z. B. "raster") oder None, wenn der Zwischenspeicher abgeschaltet ist."""
    p = abschnitt(cfg, "cache", STANDARD)
    if not p["enabled"]:
        return None
    basis = Path(p["directory"] or STANDARD["directory"]).expanduser()
    return (basis if basis.is_absolute() else WURZEL / basis) / bereich


def quelltext_hash(*dateien: str | Path) -> str:
    """SHA-256 über die Quelltexte, die ein Ergebnis bestimmen."""
    h = hashlib.sha256()
    for d in dateien:
        h.update(Path(d).read_bytes())
    return h.hexdigest()


def schluessel(eingaben: Iterable[str | Path], code: str, parameter: object) -> str:
    """Schlüssel aus Inhalt aller gelesenen Dateien, Quelltext-Hash und Parametern (als JSON, sortiert)."""
    teile = [*(sha256(str(e)) for e in eingaben), code, json.dumps(parameter, sort_keys=True, default=str, ensure_ascii=False)]
    return hashlib.sha256("\n".join(teile).encode()).hexdigest()[:32]


def pfad(ort: Path, eingabe: str | Path, schl: str) -> Path:
    return ort / f"{Path(eingabe).stem}_{schl}.json.gz"


def _json_wert(x):
    """numpy-Zahlen und andere Skalare mit .item() als Python-Zahl speichern."""
    if hasattr(x, "item"):
        return x.item()
    raise TypeError(f"nicht speicherbar: {type(x).__name__}")


def lade(datei: Path):
    """Gespeicherter Inhalt oder None (fehlt oder unlesbar: dann wird neu berechnet)."""
    try:
        with gzip.open(datei, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, EOFError):
        return None


def speichere(datei: Path, inhalt) -> bool:
    """Atomar schreiben (erst Hilfsdatei, dann umbenennen); ältere Einträge derselben Eingabedatei entfernen.
    Fehler beim Schreiben (z. B. Ordner schreibgeschützt) sind kein Abbruch: Rückgabe False."""
    stamm = datei.name.rsplit("_", 1)[0]
    try:
        datei.parent.mkdir(parents=True, exist_ok=True)
        fd, hilf = tempfile.mkstemp(dir=datei.parent, prefix=".tmp_", suffix=".json.gz")
        try:
            with os.fdopen(fd, "wb") as roh, gzip.open(roh, "wt", encoding="utf-8") as fh:
                json.dump(inhalt, fh, default=_json_wert, ensure_ascii=False, separators=(",", ":"))
            os.replace(hilf, datei)
        except BaseException:
            Path(hilf).unlink(missing_ok=True)
            raise
        for alt in datei.parent.glob(f"{stamm}_*.json.gz"):
            if alt != datei and alt.name.rsplit("_", 1)[0] == stamm:
                alt.unlink(missing_ok=True)
        return True
    except OSError:
        return False
