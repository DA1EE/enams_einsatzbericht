"""Helfer 'luecken': fehlende Messzeitpunkte im Raster finden, einzeln und systematisch."""
from .. import merkmale as mm
from . import helfer


@helfer("luecken", "0.1.2", "Fehlende Messzeitpunkte im Messraster, einzeln und als Tagesmuster",
        ("KEINE_MESSDATEN", "SYSTEMATISCHE_LUECKE"))
def pruefe(k):
    return mm.luecken(k.tage, k.vorhanden, k.raster_min, k.cfg, k.von_utc, k.bis_utc)
