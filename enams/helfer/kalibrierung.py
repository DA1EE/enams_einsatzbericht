"""Helfer 'kalibrierung': Gegenprobe Datenbank (+106,99 dB) gegen kalibrierte CSV."""
from .. import findings as fr
from . import helfer


@helfer("kalibrierung", "1.0.0", "Maximale Abweichung CSV gegen Datenbank für dieselben Messzeitpunkte", ("KALIBRIERABWEICHUNG",))
def pruefe(k):
    return [f for tag, a, b in k.kalibrier_paare for f in fr.kalibrier_gegenprobe(a, b, tag, k.cfg)]
