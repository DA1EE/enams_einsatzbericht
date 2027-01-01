"""Helfer 'dcf77': Antennenprüfung am DCF77-Träger (Gerätefehler, Sender aus)."""
from .. import merkmale as mm
from . import NichtPruefbar, helfer


@helfer("dcf77", "1.2.0", "DCF77-Träger und Rauschen daneben je Messung",
        ("GERAETEFEHLER_PEGELEINBRUCH", "REFERENZSENDER_AUS"))
def pruefe(k):
    if k.dcf is None or k.dcf[["traeger", "rauschen"]].dropna().empty:
        raise NichtPruefbar("keine Messwerte um 77,5 kHz")
    return mm.dcf77_regeln(k.dcf, k.raster_min, k.cfg)
