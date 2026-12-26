"""Helfer 'zeitversatz': Sprünge im Versatz zwischen M_Start und echter Messzeit (M_Times)."""
from .. import merkmale as mm
from . import NichtPruefbar, helfer


@helfer("zeitversatz", "0.1.2", "Versatz M_Start gegen M_Times je Datensatz, meldet Sprünge", ("ZEITVERSATZ_MSTART",))
def pruefe(k):
    if len(k.meta) < 2:
        raise NichtPruefbar("keine Zeitangaben aus der Gerätedatenbank")
    return mm.versatz_mstart(k.meta)
