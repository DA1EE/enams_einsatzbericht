"""Helfer 'luecken': fehlende Messzeitpunkte im Raster finden, einzeln und systematisch. Was erst nach dem Abruf der Tagesdatei
gemessen wurde, ist kein Ausfall, sondern noch nicht abgerufen (Hinweis statt Warnung)."""
from .. import merkmale as mm
from . import helfer, zu_wenige


@helfer("luecken", "1.0.0", "Fehlende Messzeitpunkte im Messraster, einzeln und als Tagesmuster",
        ("KEINE_MESSDATEN", "NOCH_NICHT_ABGERUFEN", "SYSTEMATISCHE_LUECKE"))
def pruefe(k):
    noetig = k.cfg["findings"]["systematic_min_days"]
    if len(k.tage) < noetig:
        k.nicht_geprueft["SYSTEMATISCHE_LUECKE"] = zu_wenige("Tage", len(k.tage), noetig)
    return mm.luecken(k.tage, k.vorhanden, k.raster_min, k.cfg, k.von_utc, k.bis_utc, k.abgerufen)
