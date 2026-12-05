"""Helfer 'luecken': fehlende Messzeitpunkte im Raster finden, einzeln und systematisch."""
from .. import merkmale as mm
from . import helfer


@helfer("luecken", "1.0.1", "Fehlende Messzeitpunkte im Messraster, einzeln und als Tagesmuster",
        ("KEINE_MESSDATEN", "SYSTEMATISCHE_LUECKE"))
def pruefe(k):
    return mm.luecken(k.tage, k.vorhanden, k.raster_min, k.cfg)
