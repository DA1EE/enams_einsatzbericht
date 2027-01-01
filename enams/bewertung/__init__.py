"""Bewertung der Analyse-Helfer: gemeinsam mit dem Nutzer entscheiden, welcher Helfer reif für den Bericht ist (Architektur 7o).

Ablauf je Helfer, in Runden:
1. vorbereiten.py (python -m enams.bewertung prepare): den Helfer über alle Einsätze laufen lassen, auch wenn er abgeschaltet ist.
   Jedes Merkmal wird ein Fall der Runde. Fälle, die es in der letzten Runde genauso gab, behalten ihr Urteil.
2. server.py mit seite.html (python -m enams.bewertung serve): Seite nur auf diesem Rechner. Sie zeigt je Fall die Messdaten, nimmt
   Urteile auf und zeigt auf Wunsch jeden ganzen Tag als Wasserfall, um nicht erkannte Störer einzutragen.
3. Das Gesamturteil entscheidet: reif → Schalter ein (analysis.helpers) und mindestens Version 1.0.0; nachbessern → Korrektur und
   nächste Runde.
4. python -m enams.bewertung results gibt alle Angaben für die Auswertung aus.

Gespeichert wird lokal in daten/bewertung.sqlite (speicher.py). Die Urteile der Prüfansicht in der Wissensdatenbank zählen hier nicht
mit, und die Historie des Berichts kennt die neuen Urteile nicht.
"""
from __future__ import annotations
from ..helfer import alle, eingeschaltet

BLOCK = 20                                                     # cases shown at once; more can be loaded
REIHENFOLGE = ("luecken", "dcf77", "raster")                   # first ones to rate, in this order
ZULETZT = ("eingriffe",)                                       # builds on the other helpers
# Verdict on a case -> label for interferers, label for all other kinds
URTEILE = {"richtig": ("echter Störer", "trifft zu"),
           "unwichtig": ("echtes Signal, aber kein Störer", "trifft zu, aber für den Bericht unwichtig"),
           "fehlalarm": ("Fehlalarm", "Fehlalarm"), "unklar": ("unklar", "unklar")}
ABGRENZUNG = {"zeit_zu_kurz": "Zeit zu kurz", "zeit_zu_lang": "Zeit zu lang", "frequenz_zu_schmal": "Frequenz zu schmal",
              "frequenz_zu_breit": "Frequenz zu breit", "falsche_kategorie": "falsche Kategorie", "text_falsch": "Text falsch"}
GESAMTURTEILE = {"reif": "reif", "nachbessern": "nachbessern", "zurueckstellen": "zurückstellen", "streichen": "streichen"}


def reihenfolge() -> list[str]:
    """All helpers in the order of their evaluation."""
    namen = list(alle())
    mitte = [n for n in namen if n not in REIHENFOLGE and n not in ZULETZT]
    return [n for n in (*REIHENFOLGE, *mitte, *ZULETZT) if n in namen]


def trefferquote(faelle: list[dict]) -> float | None:
    """Share of confirmed cases among those with a clear verdict. Real signals that do not matter count against the helper."""
    klar = [f["urteil"] for f in faelle if f["urteil"] in ("richtig", "unwichtig", "fehlalarm")]
    return klar.count("richtig") / len(klar) if klar else None


def stand(name: str, runde: dict | None, faelle: list[dict], gesamt: dict | None, cfg: dict) -> dict:
    """Status and next step of a helper. gesamt: latest overall verdict; one on an earlier round no longer decides."""
    version, ein = alle()[name].version, name in eingeschaltet(cfg)
    bewertet = sum(f["urteil"] is not None for f in faelle)
    if runde is None:
        status, schritt = "offen", "Claude bereitet die erste Runde vor"
    elif gesamt is None or gesamt["runde"] != runde["id"]:
        status = "in Prüfung"
        schritt = "Gesamturteil abgeben" if bewertet == len(faelle) else "Fälle bewerten"
    else:
        status = {"nachbessern": "nachbessern", "zurueckstellen": "zurückgestellt", "streichen": "gestrichen", "reif": "reif"}[gesamt["urteil"]]
        schritt = {"nachbessern": "Claude wertet aus und schlägt Korrekturen vor", "zurueckstellen": "–",
                   "streichen": "Claude entfernt den Helfer nach Rückfrage", "reif": "–"}[gesamt["urteil"]]
        if status == "reif" and not (ein and int(version.split(".")[0]) >= 1):
            schritt = "Claude schaltet ihn ein" + (" und erhöht auf 1.0.0" if version.startswith("0.") else "")
    return {"name": name, "version": version, "beschreibung": alle()[name].beschreibung, "eingeschaltet": ein, "status": status,
            "schritt": schritt, "runde": runde["nummer"] if runde else None, "faelle": len(faelle), "bewertet": bewertet,
            "trefferquote": trefferquote(faelle)}
