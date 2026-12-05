"""Helfer 'kalibrierung': Gegenprobe Datenbank (+106,99 dB) gegen kalibrierte CSV."""
from .. import merkmale as mm
from . import helfer


@helfer("kalibrierung", "0.1.1", "Maximale Abweichung CSV gegen Datenbank für dieselben Messzeitpunkte", ("KALIBRIERABWEICHUNG",))
def pruefe(k):
    return [f for tag, a, b in k.kalibrier_paare for f in mm.kalibrier_gegenprobe(a, b, tag, k.cfg)]
