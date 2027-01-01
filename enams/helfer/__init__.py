"""Analyse-Helfer: versionierte, rein analytische Prüfprogramme ohne KI.

Jeder Helfer
- hat einen Namen und eine Version nach Semantic Versioning,
- prüft die Messdaten eines Kontexts (Zeitraum, Station) und liefert Merkmale,
- meldet, wenn die Daten für eine Prüfung nicht reichen (NichtPruefbar): kein Merkmal heißt sonst „geprüft, kein Befund“,
- stempelt jedes Merkmal mit seinem Namen und seiner Version (erscheint im Bericht und in der Historie),
- ist einzeln von der Kommandozeile aufrufbar: python -m enams.helfer <name> ...
- nennt seine Kategorien des Wissenskatalogs; nur hier steht, wer eine Kategorie prüft (je_kategorie),
- nennt die Voreinstellungen seiner Parameter (STANDARD) und bekommt die fertigen Parameter übergeben: STANDARD, darüber der
  Abschnitt der Konfiguration mit dem Namen des Helfers, darüber die Angaben beim Aufruf (parameter).

Ein neuer Helfer braucht zwei Dateien: sein Modul in diesem Ordner (alle() findet es von selbst) und den Eintrag seiner
Kategorie in wissen/kategorien. Hat er Parameter, stehen sie außerdem in config.default.json. Dort steht auch sein Schalter
(analysis.helpers): In den Bericht gehen nur eingeschaltete Helfer ein, einzeln aufrufen lassen sich alle.

Versionsregel: MAJOR = Ergebnisse mit früheren Versionen nicht mehr vergleichbar,
MINOR = neue Erkennung oder Kennzahl, PATCH = Korrektur ohne geänderte Ergebnisse auf den Testdaten.
Ändert sich ein Regressionstest-Ergebnis, muss die Version steigen.
"""
from __future__ import annotations
import functools, importlib, pkgutil, re
from dataclasses import dataclass
from typing import Callable
from ..konfig import abschnitt

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass(frozen=True)
class HelferInfo:
    name: str
    version: str
    beschreibung: str
    kategorien: tuple[str, ...]
    funktion: Callable
    standard: dict | None = None            # defaults of the parameters; None: helper without parameters of its own


HELFER: dict[str, HelferInfo] = {}


class NichtPruefbar(Exception):
    """Raised by a helper that can judge none of its categories in this context: data are missing or the period is too short.
    The message is the reason, in the words of the report. A helper that can judge only some of its categories enters the
    reason for the others in kontext.nicht_geprueft itself. If one band is enough for a check, it counts as done."""


def zu_wenige(was: str, anzahl, noetig) -> str:
    """Reason for NichtPruefbar if the period is too short, e.g. „zu kurzer Zeitraum: Tage 2, nötig 5“."""
    return f"zu kurzer Zeitraum: {was} {anzahl}, nötig {noetig}"


def parameter(cfg: dict, name: str, **ueberschrieben) -> dict:
    """Parameters of a helper: its defaults <- section of the configuration with its name <- keyword arguments."""
    return abschnitt(cfg, name, HELFER[name].standard, **ueberschrieben)


def helfer(name: str, version: str, beschreibung: str, kategorien: tuple[str, ...], standard: dict | None = None):
    """Registriert einen Helfer und stempelt alle seine Merkmale mit Name und Version. Nach jedem Aufruf steht in
    kontext.nicht_geprueft, welche seiner Kategorien nicht prüfbar waren und warum, in kontext.verworfen, was er verworfen hat.
    Eine Kategorie gehört zu genau einem Helfer, und jedes seiner Merkmale zu einer seiner Kategorien.
    standard: Voreinstellungen der Parameter; ein Helfer damit bekommt die fertigen Parameter als zweites Argument."""
    if not SEMVER.match(version):
        raise ValueError(f"Helfer {name}: Version {version} ist keine Semantic-Versioning-Angabe")

    def registrieren(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def ausfuehren(kontext, **ueberschrieben):
            argumente = () if standard is None else (parameter(kontext.cfg, name, **ueberschrieben),)
            for s in kategorien:                                    # only the last call counts
                kontext.nicht_geprueft.pop(s, None)
                kontext.verworfen.pop(s, None)
            try:
                merkmale = fn(kontext, *argumente)
            except NichtPruefbar as grund:
                merkmale = []
                kontext.nicht_geprueft.update(dict.fromkeys(kategorien, str(grund)))
            for f in merkmale:
                if f.kategorie not in kategorien:
                    raise ValueError(f"Helfer {name}: Merkmal der Kategorie {f.kategorie or '(leer)'}, angemeldet sind {', '.join(kategorien)}")
                f.helfer, f.helfer_version = name, version
            return merkmale
        if name in HELFER:
            raise ValueError(f"Helfer {name} doppelt registriert")
        for h in HELFER.values():
            if doppelt := set(h.kategorien) & set(kategorien):
                raise ValueError(f"Helfer {name}: Kategorie {', '.join(sorted(doppelt))} gehört schon zum Helfer {h.name}")
        HELFER[name] = HelferInfo(name, version, beschreibung, tuple(kategorien), ausfuehren, standard)
        return ausfuehren
    return registrieren


def alle() -> dict[str, HelferInfo]:
    """Alle Helfer laden und zurückgeben: jedes Modul dieses Ordners, dessen Name nicht mit _ beginnt."""
    for m in pkgutil.iter_modules(__path__):
        if not m.name.startswith("_"):
            importlib.import_module(f"{__name__}.{m.name}")
    return dict(sorted(HELFER.items()))


def eingeschaltet(cfg: dict) -> set[str]:
    """Names of the helpers that take part in a report (configuration, analysis.helpers). A helper missing there is switched off: a
    new one has to be released first. Without the section, as in a configuration put together by hand, all of them are on."""
    if (schalter := (cfg or {}).get("analysis")) is None:
        return set(alle())
    return {name for name in alle() if (schalter.get("helpers") or {}).get(name)}


def je_kategorie() -> dict[str, HelferInfo]:
    """Kategorie -> Helfer, der sie prüft."""
    return {s: h for h in alle().values() for s in h.kategorien}
