"""Helfer 'luecken': fehlende Messzeitpunkte im Raster finden, einzeln und systematisch."""
from .. import findings as fr
from . import helfer


@helfer("luecken", "1.0.0", "Fehlende Messzeitpunkte im Messraster, einzeln und als Tagesmuster",
        ("KEINE_MESSDATEN", "SYSTEMATISCHE_LUECKE"))
def pruefe(k):
    return fr.luecken(k.tage, k.vorhanden, k.raster_min, k.cfg)
