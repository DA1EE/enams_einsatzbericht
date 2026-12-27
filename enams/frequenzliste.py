"""Zentrale Frequenzliste (wissen/frequenzliste.yaml): einzige Quelle für Frequenzen bekannter Sender.

- eintraege (entries): zugewiesene Bereiche und bekannte Frequenzen. Der Helfer dauertraeger prüft gefundene Linien dagegen.
  Einträge dürfen sich überlappen; zugeordnet werden alle Einträge, deren Bereich die Frequenz enthält (mit Toleranz), der
  schmalste zuerst.
- rundfunk (broadcast_bands): Rundfunkbänder; breitband, kanten und dauertraeger blenden sie aus.
- sender_khz (transmitters): Sender im Langwellenbereich; linien und dauertraeger lassen sie aus.
- kanalraster: bekannte Raster für den Helfer raster, aus allen Bereichen mit Kanalabstand (Rundfunkbänder, CB-Funk).

Bänder des Amateurfunks und FT8-Bereiche stehen in der Konfiguration (bands_khz, ft8_khz).
"""
from __future__ import annotations
import functools
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
import yaml

BEWERTUNGEN = {"allowed": "zulässig", "suspicious": "auffällig"}     # assessment in der Datei -> Text im Bericht
PFLICHT = ("from_khz", "to_khz", "label", "service", "assessment")
PFLICHT_RUNDFUNK = ("from_khz", "to_khz", "label")
PFLICHT_SENDER = ("khz", "label")
SENDER_TOLERANZ = {"known_tolerance_khz": 0.8}      # configuration section linien, whose STANDARD includes it; also for dauertraeger


@dataclass(frozen=True)
class Eintrag:
    von_khz: float
    bis_khz: float
    bezeichnung: str
    dienst: str
    bewertung: str                    # allowed | suspicious
    hinweis: str = ""
    quelle: str = ""

    @property
    def auffaellig(self) -> bool:
        return self.bewertung == "suspicious"

    def kennzahl(self) -> dict:
        return {"bezeichnung": self.bezeichnung, "dienst": self.dienst, "bewertung": BEWERTUNGEN[self.bewertung],
                "von_khz": self.von_khz, "bis_khz": self.bis_khz}


@dataclass(frozen=True)
class Frequenzliste:
    version: int | None = None
    eintraege: tuple[Eintrag, ...] = ()
    rundfunk_khz: tuple[tuple[float, float], ...] = ()
    sender_khz: tuple[float, ...] = ()
    kanalraster: tuple[dict, ...] = field(default=(), hash=False)      # name, spacing_khz, offset_khz, from_khz, to_khz


def _geprueft(datei: str, abschnitt: str, eintraege: list[dict], pflicht: tuple[str, ...]) -> list[dict]:
    """Entries of one section; ValueError if a mandatory field is missing or a range is the wrong way round."""
    for i, e in enumerate(eintraege, 1):
        wo = f"{datei}, {abschnitt}, Eintrag {i}"
        if fehlend := [k for k in pflicht if e.get(k) in (None, "")]:
            raise ValueError(f"{wo}: Pflichtfelder fehlen: {', '.join(fehlend)}")
        if "from_khz" in pflicht and float(e["from_khz"]) > float(e["to_khz"]):
            raise ValueError(f"{wo}: from_khz {float(e['from_khz'])} liegt über to_khz {float(e['to_khz'])}")
        if "assessment" in pflicht and e["assessment"] not in BEWERTUNGEN:
            raise ValueError(f"{wo}: assessment {e['assessment']!r} unbekannt (erlaubt: {', '.join(BEWERTUNGEN)})")
        if "spacing_khz" in e and e.get("offset_khz") is None:
            raise ValueError(f"{wo}: zu spacing_khz fehlt offset_khz")
    return eintraege


def lade(pfad: str | Path) -> Frequenzliste:
    """Frequenzliste lesen und prüfen (Abschnitte, Pflichtfelder, Bereich, Bewertung)."""
    d, datei = yaml.safe_load(Path(pfad).read_text(encoding="utf-8")) or {}, Path(pfad).name
    pflicht = {"entries": PFLICHT, "broadcast_bands": PFLICHT_RUNDFUNK, "transmitters": PFLICHT_SENDER}
    if fehlend := [x for x in pflicht if x not in d]:                    # without them broadcasting would count as noise
        raise ValueError(f"{datei}: Abschnitte fehlen: {', '.join(fehlend)} (ohne Einträge: [])")
    eintraege, rundfunk, sender = (_geprueft(datei, x, d[x] or [], felder) for x, felder in pflicht.items())
    return Frequenzliste(
        version=d.get("version"),
        eintraege=tuple(Eintrag(float(e["from_khz"]), float(e["to_khz"]), str(e["label"]), str(e["service"]), e["assessment"],
                                str(e.get("note") or "").strip(), str(e.get("source") or "")) for e in eintraege),
        rundfunk_khz=tuple((e["from_khz"], e["to_khz"]) for e in rundfunk),
        sender_khz=tuple(float(e["khz"]) for e in sender),
        kanalraster=tuple({"name": e["label"], **{x: e[x] for x in ("spacing_khz", "offset_khz", "from_khz", "to_khz")}}
                          for e in (*rundfunk, *eintraege) if "spacing_khz" in e))


@functools.lru_cache(maxsize=4)
def _lade_gepuffert(pfad: str, geaendert_ns: int) -> Frequenzliste:
    return lade(pfad)


def pfad_aus_konfig(cfg: dict) -> Path | None:
    """Datei laut knowledge.frequency_list (relativ zum Programmordner); None, wenn nicht konfiguriert."""
    from .konfig import WURZEL
    name = (cfg.get("knowledge") or {}).get("frequency_list")
    return WURZEL / name if name else None                               # an absolute name replaces WURZEL


def aus_konfig(cfg: dict) -> Frequenzliste:
    """Frequenzliste der Konfiguration; leer, wenn nicht konfiguriert (dann ist auch kein Rundfunkband bekannt)."""
    pfad = pfad_aus_konfig(cfg)
    return _lade_gepuffert(str(pfad), pfad.stat().st_mtime_ns) if pfad else Frequenzliste()


def herkunft(cfg: dict) -> dict | None:
    """File, version and checksum of the frequency list for the log of a report."""
    from .bericht_id import sha256
    pfad = pfad_aus_konfig(cfg)
    return {"datei": pfad.name, "version": aus_konfig(cfg).version, "sha256": sha256(str(pfad))} if pfad else None


def zuordnen(f_khz: float, eintraege: Iterable[Eintrag], toleranz_khz: float = 0.0) -> list[Eintrag]:
    """Alle Einträge, deren Bereich f_khz enthält (± toleranz_khz), der schmalste zuerst."""
    treffer = [e for e in eintraege if e.von_khz - toleranz_khz <= f_khz <= e.bis_khz + toleranz_khz]
    return sorted(treffer, key=lambda e: e.bis_khz - e.von_khz)
