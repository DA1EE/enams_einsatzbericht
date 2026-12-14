"""Zentrale Frequenzliste (wissen/frequenzliste.yaml): zugewiesene Bereiche und bekannte Frequenzen.

Der Helfer dauertraeger prüft gefundene Linien gegen diese Liste. Einträge dürfen sich überlappen; zugeordnet werden
alle Einträge, deren Bereich die Frequenz enthält (mit Toleranz), der schmalste zuerst.
"""
from __future__ import annotations
import functools
from dataclasses import dataclass
from pathlib import Path
import yaml

BEWERTUNGEN = {"allowed": "zulässig", "suspicious": "auffällig"}     # assessment in der Datei -> Text im Bericht
PFLICHT = ("from_khz", "to_khz", "label", "service", "assessment")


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


def lade(pfad: str | Path) -> list[Eintrag]:
    """Frequenzliste lesen und prüfen (Pflichtfelder, Bereich, Bewertung)."""
    d = yaml.safe_load(Path(pfad).read_text(encoding="utf-8")) or {}
    eintraege = []
    for i, e in enumerate(d.get("entries") or [], 1):
        wo = f"{Path(pfad).name}, Eintrag {i}"
        fehlend = [k for k in PFLICHT if e.get(k) in (None, "")]
        if fehlend:
            raise ValueError(f"{wo}: Pflichtfelder fehlen: {', '.join(fehlend)}")
        if e["assessment"] not in BEWERTUNGEN:
            raise ValueError(f"{wo}: assessment {e['assessment']!r} unbekannt (erlaubt: {', '.join(BEWERTUNGEN)})")
        von, bis = float(e["from_khz"]), float(e["to_khz"])
        if von > bis:
            raise ValueError(f"{wo}: from_khz {von} liegt über to_khz {bis}")
        eintraege.append(Eintrag(von, bis, str(e["label"]), str(e["service"]), e["assessment"],
                                 str(e.get("note") or "").strip(), str(e.get("source") or "")))
    return eintraege


@functools.lru_cache(maxsize=4)
def _lade_gepuffert(pfad: str, geaendert_ns: int) -> tuple[Eintrag, ...]:
    return tuple(lade(pfad))


def aus_konfig(cfg: dict) -> list[Eintrag]:
    """Frequenzliste laut knowledge.frequency_list (relativ zum Programmordner); leer, wenn nicht konfiguriert."""
    from .konfig import WURZEL
    name = cfg.get("knowledge", {}).get("frequency_list")
    if not name:
        return []
    pfad = Path(name) if Path(name).is_absolute() else WURZEL / name
    return list(_lade_gepuffert(str(pfad), pfad.stat().st_mtime_ns))


def zuordnen(f_khz: float, eintraege: list[Eintrag], toleranz_khz: float = 0.0) -> list[Eintrag]:
    """Alle Einträge, deren Bereich f_khz enthält (± toleranz_khz), der schmalste zuerst."""
    treffer = [e for e in eintraege if e.von_khz - toleranz_khz <= f_khz <= e.bis_khz + toleranz_khz]
    return sorted(treffer, key=lambda e: e.bis_khz - e.von_khz)
