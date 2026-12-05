"""Helfer 'standort': meldet, wenn mangels Standortdaten der Ersatzstandort verwendet wird."""
import datetime as dt
from .. import merkmale as mm
from . import helfer


@helfer("standort", "1.0.1", "Prüft, ob Koordinaten für Sonnenstand und Wetter vorliegen", ("STANDORT_UNBEKANNT",))
def pruefe(k):
    if not k.tage:
        return []
    von = dt.datetime.combine(k.tage[0], dt.time(), dt.timezone.utc)
    bis = dt.datetime.combine(k.tage[-1], dt.time(), dt.timezone.utc) + dt.timedelta(days=1)
    return mm.standort_default(k.standort_ist_default, k.standort or {"name": "?"}, von, bis)
