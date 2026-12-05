"""Helfer 'zeitversatz': Sprünge im Versatz zwischen M_Start und echter Messzeit (M_Times)."""
from .. import merkmale as mm
from . import helfer


@helfer("zeitversatz", "1.0.1", "Versatz M_Start gegen M_Times je Datensatz, meldet Sprünge", ("ZEITVERSATZ_MSTART",))
def pruefe(k):
    return mm.versatz_mstart(k.meta)
