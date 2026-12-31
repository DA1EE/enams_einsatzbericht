"""Der Kontext der Analyse-Helfer: eine Stelle für Bericht, Kommandozeile der Helfer und Skripte.

- lade: aus Ordner, Zeitraum und Konfiguration (Tagesdateien, Gerätebuch, Eingriffsprotokoll, Wetter, Gewitter),
- aus_daten: aus schon geladenen Berichtsdaten.

Alle drei bekommen damit dieselben Eingaben und dieselben Merkmale. Der Kontext verweist auf die geladenen Daten
(Kontext.daten); eigene Daten hat er nur dort, wo eigener Funkbetrieb oder eine ferne Aussendung ausgeblendet ist.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import fields
from pathlib import Path
import numpy as np
from .. import __version__
from ..erkenner import Kontext
from ..konfig import standort as standort_bestimmen
from ..modell import Messzeitraum
from ..quellen import geraetebuch as gb_mod, gewitter as gewitter_mod, wetter as wetter_mod
from ..tagesauszug import aussendungen, ohne_aussendungen
from . import daten as daten_mod

NICHT_ABGERUFEN = "nicht abgerufen"


def aus_daten(daten: daten_mod.Berichtsdaten, cfg: dict, standort: dict | None = None, ist_default: bool = False, wetter=None,
              gewitter=None) -> Kontext:
    """Eingaben der Helfer. Ohne standort gilt der des Einsatzes, sonst der Ersatzstandort. Messungen mit eigenem Funkbetrieb
    (daten.gesperrt) sind maskiert: Pegel NaN, die Messzeitpunkte bleiben in vorhanden, damit keine scheinbaren Lücken
    entstehen. In den Spektren der Bänder fehlen außerdem die Bins ferner breitbandiger Aussendungen (tagesauszug.aussendungen,
    gemeldet vom Helfer bloecke): Sie ändern den Pegel des Bands, ohne dass vor Ort etwas geschaltet hat. Messungen außerhalb des Einsatzes fehlen schon in daten; in gesperrt stehen sie für Helfer, die Tagesdateien
    selbst lesen."""
    if standort is None:
        standort, ist_default = standort_bestimmen(daten.einsatz, cfg)
    g, dcf = daten.gesperrt, daten.dcf
    if g:
        dcf = dcf.copy()
        dcf.loc[dcf.zeit.isin(g), [s for s in dcf.columns if s != "zeit"]] = np.nan

    def ausschnitt(lo: float, hi: float) -> list:
        return [daten_mod.maskiert(sp, g) for sp in daten.ausschnitt(lo, hi) if sp.frequenzen_hz.size]
    fern = aussendungen((b for t in sorted(daten.bloecke) for b in daten.bloecke[t]), daten.raster_min, cfg)
    return Kontext(**{f.name: getattr(daten, f.name) for f in fields(Messzeitraum)}, cfg=cfg, daten=daten,
                   standort=standort, standort_ist_default=ist_default, wetter=wetter, gewitter=gewitter,
                   gesperrt=g | daten.ausserhalb, dcf=dcf, tageszips=daten.zips, meta=daten.zeitversatz,
                   spektren=[ohne_aussendungen(sp, fern) for bereich in daten.baender.values() for sp in ausschnitt(*bereich)],
                   lf=ausschnitt(*daten_mod.LF_BEREICH_HZ),
                   uebersicht=[daten_mod.maskiert(daten.uebersicht[t], g) for t in sorted(daten.uebersicht)],
                   traeger=[daten.traeger[t] for t in sorted(daten.traeger)],
                   nachbarn=[daten.nachbarn[t] for t in sorted(daten.nachbarn)],
                   aussendungen=fern, zellen=[daten.zellen[t] for t in sorted(daten.zellen)])


def lade(ordner: Path, tage: list[dt.date], cfg: dict, baender: list[str] | dict[str, tuple[float, float]] | None = None, *,
         station: int | None = None, geraetebuch: Path | None = None, protokoll: Path | None = None, einsatz: dict | None = None,
         gegenprobe: dict | None = None, wetter_datei: Path | None = None, gewitter_datei: Path | None = None,
         webdienste: bool = False, fortschritt=lambda text: None) -> Kontext:
    """Tagesdateien und alle weiteren Angaben laden. baender: Namen aus bands_khz (Default: report.bands) oder eigene Bereiche
    {Name: (lo_hz, hi_hz)}. webdienste: Wetter und Gewitter abrufen, soweit keine gespeicherte Datei angegeben und der Dienst
    in der Konfiguration eingeschaltet ist. Fehlen sie, steht der Grund in Kontext.ausfall."""
    baender = baender or cfg["report"]["bands"] or list(cfg["bands_khz"])
    fortschritt(f"Lese Tagesdateien {tage[0]} bis {tage[-1]} …")
    d = daten_mod.lade(ordner, tage, cfg, baender, station, geraetebuch, protokoll, einsatz, gegenprobe)
    if d.ausserhalb:
        fortschritt(_ausserhalb_text(d))
    k = aus_daten(d, cfg)
    k.wetter, wetter_fehler = _wetter(k.standort, tage, cfg, wetter_datei, webdienste, fortschritt)
    k.gewitter, gewitter_fehler = _gewitter(k.standort, tage, cfg, gewitter_datei, webdienste, fortschritt)
    k.ausfall = {s: grund for s, grund in (("wetter", wetter_fehler), ("gewitter", gewitter_fehler)) if grund}
    return k


def abschnitte(buch: dict | None, tage: list[dt.date], einsatz: dict | None = None) -> list[dict]:
    """Zeitraum nach den Einsätzen im Gerätebuch aufteilen (geraetebuch.einsatz_abschnitte); mit einsatz nur dieser, nicht der
    andere am Tag eines Wechsels. Ohne Gerätebuch ein Abschnitt ohne Einsatz (Ersatzstandort)."""
    if buch is None:
        return [{"einsatz": None, "tage": tage, "teiltage": []}]
    return [x for x in gb_mod.einsatz_abschnitte(buch, tage) if einsatz is None or x["einsatz"] is einsatz]


def _ausserhalb_text(d: daten_mod.Berichtsdaten) -> str:
    """Progress message on the measurements left out; those that belong to no deployment are named separately (G.7)."""
    ohne = sum(gb_mod.einsatz_fuer(d.geraetebuch, t) is None for t in d.ausserhalb) if d.geraetebuch else 0
    return (f"Nicht ausgewertet: {len(d.ausserhalb)} Messungen außerhalb des Einsatzes {d.einsatz.get('standort') or '?'}"
            + (f", davon {ohne} in keinem Einsatz" if ohne else ""))


def _wetter(standort: dict, tage: list[dt.date], cfg: dict, datei: Path | None, webdienste: bool, fortschritt):
    """Weather from a stored file or the web service; (Wetter or None, reason of the failure or None)."""
    try:
        if datei:
            return wetter_mod.lade_datei(datei, tage[0], tage[-1]), None
        if not webdienste:
            return None, NICHT_ABGERUFEN
        if not wetter_mod.parameter(cfg)["enabled"]:
            return None, "Wetterabruf in der Konfiguration abgeschaltet (weather.enabled)"
        fortschritt(f"Rufe Wetterdaten ab ({standort['lat']:.1f}°, {standort['lon']:.1f}°) …")
        return wetter_mod.abrufen(standort, tage[0], tage[-1], cfg, __version__), None
    except (wetter_mod.WetterFehler, OSError) as e:
        fortschritt(f"Wetterdaten nicht verfügbar: {e}")
        return None, str(e)


def _gewitter(standort: dict, tage: list[dt.date], cfg: dict, datei: Path | None, webdienste: bool, fortschritt):
    """Thunderstorms around the location, from a stored file or the archive of airport reports; (Gewitter or None, reason of the
    failure or None)."""
    try:
        if datei:
            return gewitter_mod.lade_datei(datei, standort, tage[0], tage[-1], cfg), None
        if not webdienste:
            return None, NICHT_ABGERUFEN
        if gewitter_mod.parameter(cfg)["enabled"]:
            fortschritt("Rufe Flughafen-Meldungen zu Gewittern ab (Iowa Environmental Mesonet) …")
        return gewitter_mod.abrufen(standort, tage[0], tage[-1], cfg, __version__), None
    except (gewitter_mod.GewitterFehler, OSError) as e:
        fortschritt(f"Gewitter nicht geprüft: {e}")
        return None, str(e)
