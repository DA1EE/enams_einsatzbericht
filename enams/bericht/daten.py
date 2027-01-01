"""Messdaten, Gerätebuch und Eingriffe für einen Berichtszeitraum laden (CSV-Modus: Tages-ZIPs).

Jede Tagesdatei wird genau einmal vollständig gelesen (schneller als zeilenweise Auswahl beim Lesen). Behalten werden
- die Frequenzbereiche, die der Bericht im Detail braucht: LF-Bereich 66–200 kHz (mit DCF77-Fenster) und die Bänder,
- eine Übersicht über den gesamten Messbereich, verdichtet auf Blöcke von report.overview_block_khz (Median je
  Block und Messung, also der Rauschboden; einzelne Träger fallen dabei heraus) für die Tages-Wasserfälle in Anhang C
  und die Helfer breitband und kanten,
- je Tag die Auszüge des Moduls tagesauszug (Kandidaten für Dauerträger, Rauschen neben den Bändern, glatte Blöcke, Rauschzellen):
  Sie brauchen alle Bins und entstehen deshalb beim Einlesen.

Beginnt oder endet der Einsatz laut Gerätebuch innerhalb des Zeitraums (Aufbau, Abbau, Umzug), entfallen beim Lesen alle
Messungen davor bzw. danach (ab Programmversion 0.38.0). Helfer, Kennzahlen und Diagramme sehen sie deshalb nicht. Drei
Stellen brauchen mehr, alle über die Module kennzahlen und kontext: Erwartete Messungen (Lücken, Datenabdeckung) zählen nur innerhalb
der Grenzen von_utc und bis_utc, ein Helfer, der Tagesdateien selbst liest (raster), überspringt die Zeitpunkte in
ausserhalb, und Zeitbereiche der Merkmale enden an den Grenzen.

Zeiten mit eigenem Funkbetrieb (Sperrzeiten aus dem Eingriffsprotokoll, protokoll.funkbetrieb_zeitraeume) stehen in
funkbetrieb und gesperrt. Die Messdaten bleiben unverändert und in den Diagrammen sichtbar; die Helfer erhalten sie
ohne die gesperrten Messungen (maskiert, kontext.aus_daten). Nur die Auszüge je Tag entstehen hier aus dem maskierten Spektrum.
"""
from __future__ import annotations
import datetime as dt, re, warnings
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd
from ..modell import Messzeitraum, Spektren
from ..quellen.csv_dateien import ergaenzung_pfad, lese_tageszip, zeiten_aus_tageszip
from ..quellen.geraetebuch import einsatz_fuer, einsatz_grenzen, lese_geraetebuch, umfeld
from ..quellen.tagesdateien import abrufzeit
from ..dcf77 import kennzahlen as dcf_kennzahlen
from ..tagesauszug import Block, nachbarpegel, rauschzellen, tagesbloecke, tageslinien

DCF_FENSTER_HZ = (70e3, 85e3)
LF_BEREICH_HZ = (66e3, 200e3)                       # LF-Oberwellen (Helfer linien), enthält das DCF77-Fenster
ZIP_MUSTER = re.compile(r"^(?P<station>\d+)_(?P<datum>\d{4}-\d{2}-\d{2})\.zip$")


@dataclass(kw_only=True)
class Berichtsdaten(Messzeitraum):
    station: int
    zips: dict[dt.date, Path]                       # vorhandene Tagesdateien
    rms: dict[dt.date, Spektren]                    # je Tag, begrenzt auf die benötigten Bereiche
    baender: dict[str, tuple[float, float]]         # Name -> (lo_hz, hi_hz)
    dcf: pd.DataFrame                               # zeit, traeger, rauschen, l152, l275, l915
    geraetebuch: dict | None = None
    einsatz: dict | None = None
    umfeld: list[dict] = field(default_factory=list)  # Umfeld des Standorts laut Einsatz (geraetebuch.umfeld)
    protokollstand: str | None = None
    uebersicht: dict[dt.date, Spektren] = field(default_factory=dict)   # je Tag, gesamter Bereich, verdichtet
    traeger: dict[dt.date, dict] = field(default_factory=dict)          # je Tag Kandidaten für Dauerträger
    nachbarn: dict[dt.date, dict] = field(default_factory=dict)         # je Tag Rauschen neben den Bändern (aenderung)
    bloecke: dict[dt.date, list[Block]] = field(default_factory=dict)   # je Tag breite, glatte Blöcke in den Bändern (bloecke)
    zellen: dict[dt.date, dict] = field(default_factory=dict)           # je Tag Rauschboden in schmalen Zellen (bloecke)
    ergaenzungen: dict[dt.date, Path] = field(default_factory=dict)     # Ergänzungen aus der Gerätedatenbank (Gerätedatei + …)
    gesperrt: set[dt.datetime] = field(default_factory=set)             # Messzeitpunkte in einer Sperrzeit
    zeitversatz: list[dict] = field(default_factory=list)               # je Messung Versatz M_Start (Gerätedatenbank)
    ausserhalb: set[dt.datetime] = field(default_factory=set)           # weggelassene Messungen außerhalb des Einsatzes

    @property
    def zeitraum_utc(self) -> tuple[dt.datetime, dt.datetime]:
        """Evaluated period [begin, end): the days, limited by the deployment."""
        anfang = dt.datetime.combine(self.tage[0], dt.time(), dt.timezone.utc)
        return self.von_utc or anfang, self.bis_utc or anfang + dt.timedelta(days=len(self.tage))

    @property
    def eingabedateien(self) -> list[Path]:
        """Day files, each followed by its supplement from the device database."""
        return [p for t in sorted(self.zips) for p in (self.zips[t], self.ergaenzungen.get(t)) if p]

    def ausschnitt(self, lo_hz: float, hi_hz: float) -> list[Spektren]:
        return [sp.band(lo_hz, hi_hz) for sp in self.rms.values()]


def maskiert(sp: Spektren, gesperrt: set[dt.datetime]) -> Spektren:
    """Kopie ohne die gesperrten Messungen: deren Werte sind NaN, die Messzeitpunkte bleiben (keine scheinbare Lücke).
    Ohne gesperrte Messung an diesem Tag das Spektrum selbst."""
    spalten = [i for i, t in enumerate(sp.zeiten_utc) if t in gesperrt]
    if not spalten:
        return sp
    werte = sp.werte_dbuvm.astype(float, copy=True)
    werte[:, spalten] = np.nan
    return Spektren(sp.station, sp.art, sp.frequenzen_hz, sp.zeiten_utc, werte, sp.bin_breite_hz, sp.quelle, sp.meta)


def kalibrier_paar(sp: Spektren, stichprobe: dict[dt.datetime, np.ndarray]) -> tuple[np.ndarray, np.ndarray] | None:
    """Werte der Tagesdatei und der Gerätedatenbank für dieselben Messzeitpunkte; None = kein gemeinsamer Zeitpunkt mit
    gleicher Zahl an Bins. Einfache Genauigkeit genügt (Datenbank: 32 Bit) und hält den Speicherbedarf klein."""
    j = [i for i, t in enumerate(sp.zeiten_utc) if t in stichprobe and stichprobe[t].size == sp.frequenzen_hz.size]
    if not j:
        return None
    return (sp.werte_dbuvm[:, j].astype(np.float32),
            np.column_stack([stichprobe[sp.zeiten_utc[i]] for i in j]).astype(np.float32))


def lade_eingriffe(protokoll_pfad: Path, station: int, von: dt.datetime, bis: dt.datetime, cfg: dict,
                   einsatz: dict | None = None) -> tuple[list, list, str | None]:
    """Eingriffe im Zeitraum [von, bis) (gekennzeichnet a, b₁ …), Sperrzeiten mit Funkbetrieb und Protokollstand. Für die
    Sperrzeiten zählen auch Eingriffe bis max_open_min vor und nach dem Zeitraum, damit ein Funkbetrieb über die
    Grenze des Zeitraums hinweg nicht als unvollständig gilt; sie tragen keinen Buchstaben. Eingriffe aus einem anderen
    Einsatz zählen nie mit."""
    from .. import protokoll
    conn = protokoll.oeffne(protokoll_pfad)
    try:
        eingriffe = protokoll.fuer_zeitraum(conn, station, von, bis)
        rand = dt.timedelta(minutes=float(protokoll.funkbetrieb_parameter(cfg)["max_open_min"]))
        buchstaben = {e.id: e.buchstabe for e in eingriffe}
        beginn, ende = einsatz_grenzen(einsatz, von - rand, bis + rand)
        erweitert = protokoll.fuer_zeitraum(conn, station, beginn or von - rand, ende or bis + rand)
        for e in erweitert:
            e.buchstabe = buchstaben.get(e.id, "")
        return eingriffe, protokoll.funkbetrieb_zeitraeume(erweitert, cfg), protokoll.protokollstand(conn, station)
    finally:
        conn.close()


def auswahl(sp: Spektren, bereiche: list[tuple[float, float]]) -> Spektren:
    """Nur die Bins in den angegebenen Bereichen behalten (Reihenfolge der Frequenzen bleibt)."""
    m = np.zeros(sp.frequenzen_hz.size, bool)
    for lo, hi in bereiche:
        m |= (sp.frequenzen_hz >= lo) & (sp.frequenzen_hz <= hi)
    return Spektren(sp.station, sp.art, sp.frequenzen_hz[m], sp.zeiten_utc, sp.werte_dbuvm[m], sp.bin_breite_hz, sp.quelle, sp.meta)


def verdichten(sp: Spektren, block_hz: float) -> Spektren:
    """Je Block aus n benachbarten Bins den Median (Feldstärke je Bin). bin_breite_hz bleibt die Bandbreite eines Bins,
    damit db_ueber_rural() richtig rechnet; der Frequenzabstand der Zeilen ist block_hz."""
    n = max(1, int(round(block_hz / sp.bin_breite_hz)))
    m = (sp.frequenzen_hz.size // n) * n
    if m == 0:
        return sp
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        werte = np.nanmedian(sp.werte_dbuvm[:m].reshape(m // n, n, -1), axis=1)
    f = sp.frequenzen_hz[:m].reshape(m // n, n).mean(axis=1)
    return Spektren(sp.station, sp.art, f, sp.zeiten_utc, werte, sp.bin_breite_hz, sp.quelle, sp.meta)


def tage_im_zeitraum(von: dt.date, bis: dt.date) -> list[dt.date]:
    if bis < von:
        raise ValueError("Ende des Zeitraums liegt vor dem Beginn")
    return [von + dt.timedelta(days=i) for i in range((bis - von).days + 1)]


def wochen_zeitraum(wochen: int, heute: dt.date) -> tuple[dt.date, dt.date]:
    """Die laufende Kalenderwoche (wochen = 1) bzw. dazu die wochen − 1 vorigen: von Montag bis heute."""
    if wochen < 1:
        raise ValueError("--weeks braucht eine Zahl ab 1")
    montag = heute - dt.timedelta(days=heute.weekday())
    return montag - dt.timedelta(weeks=wochen - 1), heute


def finde_zips(ordner: Path, tage: list[dt.date], station: int | None = None) -> dict[dt.date, Path]:
    """Tages-ZIPs <Station>_<Datum>.zip im Zeitraum. Mehrere Stationen im Ordner -> --station nötig."""
    gefunden: dict[dt.date, Path] = {}
    stationen = set()
    for z in sorted(Path(ordner).glob("*.zip")):
        m = ZIP_MUSTER.match(z.name)
        if not m:
            continue
        tag = dt.date.fromisoformat(m["datum"])
        if tag not in tage or (station is not None and int(m["station"]) != station):
            continue
        stationen.add(int(m["station"]))
        gefunden[tag] = z
    if len(stationen) > 1:
        raise ValueError(f"Tagesdateien mehrerer Stationen im Ordner ({', '.join(map(str, sorted(stationen)))}) – bitte --station angeben")
    return gefunden


def band_bereiche(cfg: dict, namen: list[str] | dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """Name -> (lo_hz, hi_hz); eigene Bereiche in dieser Form bleiben, wie sie sind."""
    if isinstance(namen, dict):
        return namen
    alle = cfg["bands_khz"]
    unbekannt = [n for n in namen if n not in alle]
    if unbekannt:
        raise ValueError(f"Unbekannte Bänder: {', '.join(unbekannt)} (verfügbar: {', '.join(alle)})")
    return {n: (alle[n][0] * 1e3, alle[n][1] * 1e3) for n in namen}


def lade(ordner: Path, tage: list[dt.date], cfg: dict, baender: list[str] | dict[str, tuple[float, float]], station: int | None = None,
         geraetebuch_pfad: Path | None = None, protokoll_pfad: Path | None = None, einsatz: dict | None = None,
         gegenprobe: dict | None = None) -> Berichtsdaten:
    """einsatz: Einsatz aus dem Gerätebuch, zu dem der Zeitraum gehört (Aufteilung im Aufruf); ohne Angabe der Einsatz
    zum ersten Messzeitpunkt. Messungen außerhalb des Einsatzes entfallen. gegenprobe: Angaben aus der Gerätedatenbank für
    die Helfer zeitversatz und kalibrierung (abruf.gegenprobe)."""
    zips = finde_zips(ordner, tage, station)
    if not zips:
        raise FileNotFoundError(f"Keine Tagesdateien für {tage[0]}–{tage[-1]} in {ordner}")
    station_nr = int(ZIP_MUSTER.match(next(iter(zips.values())).name)["station"])
    buch = None
    if geraetebuch_pfad and Path(geraetebuch_pfad).exists():
        buch = lese_geraetebuch(str(geraetebuch_pfad))
        if buch["station"].get("id") not in (None, station_nr):      # ohne Geräteangaben in der App: geduldet
            raise ValueError(f"Gerätebuch gehört zu Station {buch['station']['id']}, Messdaten zu {station_nr}")
        if einsatz is None:
            erste = next((min(x) for t in sorted(zips) if (x := zeiten_aus_tageszip(zips[t]))), None)
            einsatz = einsatz_fuer(buch, erste) if erste else None
    anfang = dt.datetime.combine(tage[0], dt.time(), dt.timezone.utc)
    schluss = anfang + dt.timedelta(days=len(tage))
    von_utc, bis_utc = einsatz_grenzen(einsatz, anfang, schluss)

    bd = band_bereiche(cfg, baender)
    bereiche = [LF_BEREICH_HZ, *bd.values()]
    block_hz = cfg["report"]["overview_block_khz"] * 1e3
    from ..protokoll import gesperrte_messungen
    eingriffe, sperren, protokollstand = [], [], None
    if protokoll_pfad and Path(protokoll_pfad).exists():          # vor den Messdaten: Sperrzeiten für die Dauerträger
        eingriffe, sperren, protokollstand = lade_eingriffe(Path(protokoll_pfad), station_nr, von_utc or anfang, bis_utc or schluss,
                                                            cfg, einsatz)
    rms, uebersicht, traeger, nachbarn, bloecke, zellen, gesperrt, ausserhalb = {}, {}, {}, {}, {}, {}, set(), set()
    stichproben, paare = (gegenprobe or {}).get("stichproben", {}), []
    for t, z in sorted(zips.items()):
        alle = lese_tageszip(z, "RMS")
        voll = alle.zeitraum(von_utc, bis_utc)
        if voll is not alle:                                      # Tag, an dem der Einsatz beginnt oder endet
            ausserhalb |= set(alle.zeiten_utc) - set(voll.zeiten_utc)
            if not voll.zeiten_utc:                               # keine Messung im Einsatz: Tag ohne Tagesdatei
                del zips[t]
                continue
        del alle
        gesperrt |= gesperrte_messungen(voll.zeiten_utc, sperren)
        rms[t], uebersicht[t] = auswahl(voll, bereiche), verdichten(voll, block_hz)
        with warnings.catch_warnings():                           # gesperrte Messungen: Spalten nur aus NaN
            warnings.simplefilter("ignore", RuntimeWarning)
            sichtbar = maskiert(voll, gesperrt)
            traeger[t] = tageslinien(sichtbar, cfg)
            nachbarn[t] = nachbarpegel(sichtbar, list(bd.values()), cfg)
            bloecke[t], zellen[t] = tagesbloecke(sichtbar, list(bd.values()), cfg), rauschzellen(sichtbar, list(bd.values()))
            del sichtbar
        if t in stichproben and (paar := kalibrier_paar(voll, stichproben[t])):
            paare.append((t, *paar))
        del voll
    if not rms:
        raise FileNotFoundError(f"Keine Messungen im Einsatz {einsatz.get('standort') or '?'} in den Tagesdateien für "
                                f"{tage[0]}–{tage[-1]}")

    zeilen = []
    for sp in rms.values():
        kz = dcf_kennzahlen(sp.band(*DCF_FENSTER_HZ))
        zeilen += list(zip(sp.zeiten_utc, kz["traeger"], kz["rauschen"], kz["1.52 kHz"], kz["2.75 kHz"], kz["9.15 kHz"]))
    dcf = pd.DataFrame(zeilen, columns=["zeit", "traeger", "rauschen", "l152", "l275", "l915"])

    vorhanden = {t for sp in rms.values() for t in sp.zeiten_utc}
    zeiten = sorted(vorhanden)
    raster_min = int(round(np.median(np.diff([t.timestamp() for t in zeiten])) / 60)) if len(zeiten) > 1 else 10

    return Berichtsdaten(station=next(iter(rms.values())).station, tage=tage, zips=zips, rms=rms, baender=bd,
                         dcf=dcf, raster_min=raster_min, vorhanden=vorhanden, uebersicht=uebersicht, traeger=traeger,
                         abgerufen={t: a for t, z in zips.items() if (a := abrufzeit(z))},
                         nachbarn=nachbarn, bloecke=bloecke, zellen=zellen,
                         ergaenzungen={t: ergaenzung_pfad(z) for t, z in zips.items() if ergaenzung_pfad(z).exists()},
                         eingriffe=eingriffe, protokollstand=protokollstand, funkbetrieb=sperren, gesperrt=gesperrt,
                         zeitversatz=(gegenprobe or {}).get("zeitversatz", []), kalibrier_paare=paare,
                         geraetebuch=buch, einsatz=einsatz, umfeld=umfeld(einsatz),
                         von_utc=von_utc, bis_utc=bis_utc, ausserhalb=ausserhalb)
