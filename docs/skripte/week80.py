"""Abbildung 4 des Architekturdokuments: Wochenvergleich 80 m, KW 48/2026, Station 332.
Dasselbe Diagramm wie im Bericht (enams.bericht.diagramme.wochenvergleich) mit Merkmalen und Störbildern als Marker."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gemeinsam as g                                                  # noqa: E402
from enams.bericht import diagramme                                     # noqa: E402


def main():
    # Hauptprogramm nur beim direkten Aufruf: Der Helfer raster startet Unterprozesse, die dieses Modul neu laden
    ziel = g.ziel()
    cfg, d, standort, an = g.kw48(["80 m"])
    g.speichern(diagramme.wochenvergleich(d, "80 m", g.KW48, an.kennzeichen, standort), ziel / "wochenvergleich_80m_kw48.png")
    for f in an.merkmale:
        if diagramme.betrifft(f, *d.baender["80 m"]):
            print(f.nr, f.kategorie, f.schwere, f.text)


if __name__ == "__main__":
    main()
