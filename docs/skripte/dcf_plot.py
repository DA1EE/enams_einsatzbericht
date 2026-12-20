"""Abbildung 7 des Architekturdokuments: DCF77-Referenzsignal (Antennenprüfung), KW 48/2026, Station 332.
Dasselbe Diagramm wie im Bericht (enams.bericht.diagramme.dcf77); dazu die Kennzahlen aus enams.bericht.kennzahlen."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gemeinsam as g                                                  # noqa: E402
from enams.bericht import diagramme                                     # noqa: E402


def main():
    # Hauptprogramm nur beim direkten Aufruf: Der Helfer raster startet Unterprozesse, die dieses Modul neu laden
    ziel = g.ziel()
    cfg, d, standort, an = g.kw48(["80 m"])
    g.speichern(diagramme.dcf77(d, an.kennzeichen, cfg), ziel / "dcf77_kw48.png")
    runde = lambda v: round(v, 2) if isinstance(v, float) else v                 # noqa: E731
    for name, k in an.kz.dcf.items():
        print(name, {s: runde(v) for s, v in k.items()} if isinstance(k, dict) else runde(k))
    for f in diagramme.dcf77_kennzeichen(an.kennzeichen):
        if getattr(f, "nr", None) and diagramme.betrifft(f, 70e3, 85e3):
            print(f.nr, f.kategorie, f.schwere, f.text)


if __name__ == "__main__":
    main()
