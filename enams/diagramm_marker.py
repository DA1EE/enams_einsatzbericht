"""Platzierung der Findings-Marker in Zeitdiagrammen ohne Überlappung."""
from __future__ import annotations


def zusammenfassen(spans: list[tuple[float, float]], min_abstand: float) -> list[list[float]]:
    """Nahe Zeitbereiche desselben Findings zu einem Marker zusammenfassen (x numerisch, z. B. Stunden)."""
    out: list[list[float]] = []
    for x0, x1 in sorted(spans):
        if out and x0 - out[-1][1] < min_abstand:
            out[-1][1] = max(out[-1][1], x1)
        else:
            out.append([x0, x1])
    return out


def ebenen(positionen: list[tuple[float, object]], min_abstand: float) -> list[tuple[float, int, object]]:
    """Marker, die sich berühren würden, rücken eine Ebene nach oben. Rückgabe: (x, ebene, nutzlast)."""
    gesetzt: list[tuple[float, int, object]] = []
    for x, p in sorted(positionen, key=lambda t: t[0]):
        e = 0
        while any(abs(x - gx) < min_abstand and ge == e for gx, ge, _ in gesetzt):
            e += 1
        gesetzt.append((x, e, p))
    return gesetzt
