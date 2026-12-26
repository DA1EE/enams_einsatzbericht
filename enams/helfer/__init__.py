"""Analyse-Helfer: versionierte, rein analytische Prüfprogramme ohne KI.

Jeder Helfer
- hat einen Namen und eine Version nach Semantic Versioning,
- prüft die Messdaten eines Kontexts (Zeitraum, Station) und liefert Merkmale,
- meldet, wenn die Daten für eine Prüfung nicht reichen (NichtPruefbar): kein Merkmal heißt sonst „geprüft, kein Befund“,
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


class NichtPruefbar(Exception):
    """Raised by a helper that can judge none of its categories in this context: data are missing or the period is too short.
    The message is the reason, in the words of the report. A helper that can judge only some of its categories enters the
    reason for the others in kontext.nicht_geprueft itself. If one band is enough for a check, it counts as done."""


def zu_wenige(was: str, anzahl, noetig) -> str:
    """Reason for NichtPruefbar if the period is too short, e.g. „zu kurzer Zeitraum: Tage 2, nötig 5“."""
    return f"zu kurzer Zeitraum: {was} {anzahl}, nötig {noetig}"


def helfer(name: str, version: str, beschreibung: str, kategorien: tuple[str, ...]):
    """Registriert einen Helfer und stempelt alle seine Merkmale mit Name und Version. Nach jedem Aufruf steht in
    kontext.nicht_geprueft, welche seiner Kategorien nicht prüfbar waren und warum, in kontext.verworfen, was er verworfen hat."""
    if not SEMVER.match(version):
        raise ValueError(f"Helfer {name}: Version {version} ist keine Semantic-Versioning-Angabe")

    def registrieren(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def ausfuehren(kontext, **parameter):
            for s in kategorien:                                    # only the last call counts
                kontext.nicht_geprueft.pop(s, None)
                kontext.verworfen.pop(s, None)
            try:
                merkmale = fn(kontext, **parameter)
            except NichtPruefbar as grund:
                merkmale = []
                kontext.nicht_geprueft.update(dict.fromkeys(kategorien, str(grund)))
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
