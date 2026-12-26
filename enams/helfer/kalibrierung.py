"""Helfer 'kalibrierung': Gegenprobe Datenbank (+106,99 dB) gegen kalibrierte CSV."""
from .. import merkmale as mm
from . import NichtPruefbar, helfer


@helfer("kalibrierung", "0.1.2", "Maximale Abweichung CSV gegen Datenbank für dieselben Messzeitpunkte", ("KALIBRIERABWEICHUNG",))
def pruefe(k):
    if not k.kalibrier_paare:
        raise NichtPruefbar("keine Vergleichswerte aus der Gerätedatenbank zu Tagesdateien des Geräts")
    return [f for tag, a, b in k.kalibrier_paare for f in mm.kalibrier_gegenprobe(a, b, tag, k.cfg)]
