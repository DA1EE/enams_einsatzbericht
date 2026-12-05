"""Analyse-Helfer: versionierte, rein analytische Prüfprogramme ohne KI.

Jeder Helfer
- hat einen Namen und eine Version nach Semantic Versioning,
- prüft die Messdaten eines Kontexts (Zeitraum, Station) und liefert Merkmale,
- stempelt jedes Merkmal mit seinem Namen und seiner Version (erscheint im Bericht und in der Historie),
- ist einzeln von der Kommandozeile aufrufbar: python -m enams.helfer <name> ...

Versionsregel: MAJOR = Ergebnisse mit früheren Versionen nicht mehr vergleichbar,
MINOR = neue Erkennung oder Kennzahl, PATCH = Korrektur ohne geänderte Ergebnisse auf den Testdaten.
Ändert sich ein Regressionstest-Ergebnis, muss die Version steigen.
"""
from __future__ import annotations
import functools, re
from dataclasses import dataclass
from typing import Callable

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass(frozen=True)
class HelferInfo:
    name: str
    version: str
    beschreibung: str
    kategorien: tuple[str, ...]
    funktion: Callable


HELFER: dict[str, HelferInfo] = {}


def helfer(name: str, version: str, beschreibung: str, kategorien: tuple[str, ...]):
    """Registriert einen Helfer und stempelt alle seine Merkmale mit Name und Version."""
    if not SEMVER.match(version):
        raise ValueError(f"Helfer {name}: Version {version} ist keine Semantic-Versioning-Angabe")

    def registrieren(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def ausfuehren(kontext, **parameter):
            merkmale = fn(kontext, **parameter)
            for f in merkmale:
                f.helfer, f.helfer_version = name, version
            return merkmale
        if name in HELFER:
            raise ValueError(f"Helfer {name} doppelt registriert")
        HELFER[name] = HelferInfo(name, version, beschreibung, tuple(kategorien), ausfuehren)
        return ausfuehren
    return registrieren


def alle() -> dict[str, HelferInfo]:
    """Alle Helfer laden und zurückgeben."""
    from . import (luecken, dcf77_pruefung, zeitversatz, kalibrierung, standort, raster, eingriffe, aenderung, linien,  # noqa: F401
                   tagesgang, wochengang, streuung, sprung, wetterbezug, breitband, kanten, dauertraeger)
    return dict(sorted(HELFER.items()))
