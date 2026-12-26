"""Helfer 'dcf77': Antennenprüfung am DCF77-Träger (Gerätefehler, Sender aus, Bandbreitenabweichung)."""
from .. import merkmale as mm
from . import NichtPruefbar, helfer


@helfer("dcf77", "1.0.1", "DCF77-Träger, Rauschen daneben und Pegel in 1,52/9,15 kHz je Messung",
        ("GERAETEFEHLER_PEGELEINBRUCH", "REFERENZSENDER_AUS", "DCF77_BANDBREITENABWEICHUNG"))
def pruefe(k):
    if k.dcf is None or k.dcf[["traeger", "rauschen"]].dropna().empty:
        raise NichtPruefbar("keine Messwerte um 77,5 kHz")
    return mm.dcf77_regeln(k.dcf, k.raster_min, k.cfg)
