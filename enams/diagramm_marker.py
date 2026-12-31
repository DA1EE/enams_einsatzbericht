"""Platzierung der Merkmalsmarker in Zeitdiagrammen ohne Überlappung."""
from __future__ import annotations


def zusammenfassen(spans: list[tuple[float, float]], min_abstand: float) -> list[list[float]]:
    """Nahe Zeitbereiche desselben Merkmals zu einem Marker zusammenfassen (x numerisch, z. B. Stunden)."""
    out: list[list[float]] = []
    for x0, x1 in sorted(spans):
        if out and x0 - out[-1][1] < min_abstand:
            out[-1][1] = max(out[-1][1], x1)
        else:
            out.append([x0, x1])
    return out


def ebenen(positionen: list[tuple[float, object]], min_abstand: float, klammer=None) -> list[tuple[float, int, object]]:
    """Marker, die sich berühren würden, rücken eine Ebene weiter. Rückgabe: (x, ebene, nutzlast). klammer: Nutzlast -> Bereich
    der Klammer auf der x-Achse. Dann teilen sich auch überlappende Klammern keine Ebene, sonst verdeckte die eine die Pausen
    der anderen; die zuerst genannten Marker bekommen die ersten Ebenen."""
    gesetzt: list[tuple[float, int, object, tuple[float, float]]] = []
    for x, p in positionen if klammer else sorted(positionen, key=lambda t: t[0]):
        a, b = klammer(p) if klammer else (x, x)
        belegt = {e for gx, e, _, (ga, gb) in gesetzt if abs(x - gx) < min_abstand or (a < gb and b > ga)}
        gesetzt.append((x, next(e for e in range(len(gesetzt) + 1) if e not in belegt), p, (a, b)))
    return [(x, e, p) for x, e, p, _ in gesetzt]
