"""Merkmale und Kennzahlen eines Berichts (nur aus Messdaten, ohne KI)."""
from __future__ import annotations
import datetime as dt, warnings
from dataclasses import dataclass, field
import numpy as np
from ..dcf77 import bewertung as dcf_bewertung
from ..erkenner import Kontext, erkenne
from ..merkmale import Merkmal
from ..modell import sollzeiten
from ..referenz import KATEGORIEN_DB_UEBER_RURAL, db_ueber_rural, sonnenzeiten_utc
from ..quellen.geraetebuch import umfeld_wert
from ..wissen import Kategorie
from ..stoerbilder import ist_doppelmeldung, ist_stoerer, verknuepfe_doppelmeldungen
from ..zeitreihen import bandmedian, bandname, bereiche_zusammenfuehren, nanmedian, slot, vereinigen
from .daten import Berichtsdaten

UTC = dt.timezone.utc


@dataclass
class Bandkennzahl:
    band: str
    median_tag: float | None
    median_nacht: float | None
    median_gesamt: float | None
    messungen_tag: int
    messungen_nacht: int


@dataclass
class Kennzahlen:
    abdeckung: float                                  # Anteil vorhandener Messzeitpunkte im Raster
    messungen: int
    erwartet: int
    merkmale_je_schwere: dict[str, int]
    dcf: dict                                         # Bewertung je Bandbreite, siehe dcf77.bewertung
    dcf_plausibel: bool | None
    baender: list[Bandkennzahl]
    kategorie_gemessen: str | None
    kategorie_median: float | None
    einordnung_geraetebuch: str | None
    stoerer: int
    ungueltig: list[dict] = field(default_factory=list)   # Grund, Merkmalsnummern, Anzahl Messungen
    stoerbilder: int = 0                              # Störbilder aus den Störer-Merkmalen (stoerbilder.py) …
    stoerbilder_im_bericht: int = 0                   # … davon über der Schwelle für den Bericht
    doppelmeldungen: int = 0                          # Störer-Merkmale, die einen Störer noch einmal melden; nicht in stoerer
    unvollstaendige_tage: list[dict] = field(default_factory=list)   # siehe unvollstaendige_tage(); im Bericht erzeugt
    abweichung: dict = field(default_factory=dict)    # Band → Tag → dB je Tagesviertel, siehe abweichung_vom_ueblichen()


def ermittle_merkmale(katalog: dict[str, Kategorie], k: Kontext, nur: str | None = None) -> list[Merkmal]:
    """Alle umgesetzten Kategorien des Katalogs prüfen, mit nur die des Helfers dieses Namens (Kommandozeile). Maskierte
    Messungen (eigener Funkbetrieb) ergeben Spalten nur aus NaN; die Warnungen von numpy dazu sind erwartet und werden nicht
    ausgegeben.
    Zeitbereiche enden an den Grenzen des Einsatzes, auch wenn ein Helfer ganze Tage oder feste Uhrzeiten meldet.
    Melden zwei Helfer denselben Störer, verweist die zweite Meldung auf die erste (stoerbilder, Schritt 0)."""
    with warnings.catch_warnings():
        for text in ("All-NaN slice encountered", "Mean of empty slice", "Degrees of freedom <= 0"):
            warnings.filterwarnings("ignore", message=text, category=RuntimeWarning)
        merkmale = erkenne(katalog, k, nur)
    von, bis = k.von_utc or dt.datetime.min.replace(tzinfo=UTC), k.bis_utc or dt.datetime.max.replace(tzinfo=UTC)
    for f in merkmale:
        f.spans = [(max(a, von), min(b, bis)) for a, b in f.spans if a < bis and b > von]
    verknuepfe_doppelmeldungen(merkmale, katalog, k.cfg)
    return merkmale


def ist_tag(t: dt.datetime, lat: float, lon: float) -> bool:
    """Zwischen Sonnenaufgang und -untergang am Standort. Ohne Auf-/Untergang (Polargebiet) gilt der Zeitpunkt als Nacht."""
    auf, unter = sonnenzeiten_utc(t.date(), lat, lon)
    return auf is not None and auf <= t < unter


def kategorie_aus_median(db_ueber_rural_median: float | None) -> str | None:
    """Einordnung nach ITU-R P.372: höchste Kategorie, deren Abstand zu Rural erreicht ist."""
    if db_ueber_rural_median is None or np.isnan(db_ueber_rural_median):
        return None
    passend = [n for n, d in KATEGORIEN_DB_UEBER_RURAL.items() if db_ueber_rural_median >= d]
    return max(passend, key=lambda n: KATEGORIEN_DB_UEBER_RURAL[n]) if passend else "rural"


def _median(werte: list[np.ndarray]) -> float | None:
    if not werte:
        return None
    v = np.concatenate([w.ravel() for w in werte])
    v = v[~np.isnan(v)]
    return float(np.median(v)) if v.size else None


def bandkennzahlen(daten: Berichtsdaten, standort: dict, ausgeschlossen: set[dt.datetime]) -> list[Bandkennzahl]:
    """Median je Band in dB über Rural (Bin-Bandbreite), getrennt nach Tag und Nacht am Standort.
    Ungültige Messungen (Merkmale mit Schweregrad fehler) zählen nicht mit, bleiben aber in den Diagrammen."""
    out = []
    for name, (lo, hi) in daten.baender.items():
        tag, nacht = [], []
        for sp in daten.ausschnitt(lo, hi):
            if sp.frequenzen_hz.size == 0:
                continue
            d = db_ueber_rural(sp.werte_dbuvm, sp.frequenzen_hz, sp.bin_breite_hz)
            for j, t in enumerate(sp.zeiten_utc):
                if t in ausgeschlossen:
                    continue
                (tag if ist_tag(t, standort["lat"], standort["lon"]) else nacht).append(d[:, j])
        out.append(Bandkennzahl(name, _median(tag), _median(nacht), _median(tag + nacht), len(tag), len(nacht)))
    return out


# Usual level: days with a measurement at that time of day, share of the quietest frequencies, measured hours per quarter of the day
UEBLICH_TAGE, UEBLICH_ANTEIL, UEBLICH_STUNDEN = 5, 0.2, 2


def abweichung_vom_ueblichen(spektren: list, cfg: dict, raster_min: int,
                             ausgeschlossen: set[dt.datetime]) -> dict[str, dict[str, list[float | None]]]:
    """How far the noise floor of a band is above (+) or below (−) the usual level, in dB per day and quarter of the day (UTC):
    band → day → four values, None = measured for less than UEBLICH_STUNDEN hours. Usual = median over the days at the same time of
    day, so the daily pattern drops out; it needs UEBLICH_TAGE days, otherwise the result is empty.
    The floor is the level that the quietest fifth of the frequencies stays below. The median of the band would rise with the number of
    stations on the air: at DR4W by 4 dB on 40 m on a weekend with a contest, the quietest fifth by 1 dB at most."""
    je_tag, out = 24 * 60 // raster_min, {}
    for b in bereiche_zusammenfuehren(spektren):
        tage = sorted({t.date() for t in b["zeiten"]})
        gueltig = np.isfinite(b["werte"]).any(axis=0) & np.array([t not in ausgeschlossen for t in b["zeiten"]])
        zeiten, pegel = [t for t, x in zip(b["zeiten"], gueltig) if x], np.full((len(tage), je_tag), np.nan)
        if not zeiten:
            continue
        pegel[[tage.index(t.date()) for t in zeiten], [slot(t, raster_min) for t in zeiten]] = np.nanquantile(
            b["werte"][:, gueltig], UEBLICH_ANTEIL, axis=0)
        ueblich = np.where(np.isfinite(pegel).sum(axis=0) >= UEBLICH_TAGE, nanmedian(pegel, 0), np.nan)
        viertel = (pegel - ueblich).reshape(len(tage), 4, -1)
        genug = np.isfinite(viertel).sum(axis=2) * raster_min >= 60 * UEBLICH_STUNDEN
        if genug.any():
            werte = np.where(genug, nanmedian(viertel, 2), np.nan)
            out[bandname(float(b["f"][0]), float(b["f"][-1]), cfg)] = {
                d.isoformat(): [None if np.isnan(x) else round(float(x), 1) + 0.0 for x in w] for d, w in zip(tage, werte)}
    return out


def pegelreihe(daten: Berichtsdaten, lo_hz: float, hi_hz: float) -> dict[dt.datetime, float] | None:
    """Rauschboden eines Frequenzbereichs je Messung in dB(µV/m): Median über die Bins. Einzelne starke Signale
    (Amateurfunkverkehr, Contest, Rundfunk) verschieben ihn kaum; schmale Linien eines Störers zählen deshalb kaum mit.
    Aus den vollen Bins (Bänder, LF-Bereich), wenn sie mindestens 80 % des Bereichs abdecken, sonst aus der Übersicht
    über den gesamten Messbereich (Median je Block, mindestens zwei Blöcke). None = Bereich nicht in den Daten."""
    out: dict[dt.datetime, float] = {}
    for tag in sorted(daten.rms):
        sp = daten.rms[tag]
        m = (sp.frequenzen_hz >= lo_hz) & (sp.frequenzen_hz <= hi_hz)
        if not (m.any() and m.sum() * sp.bin_breite_hz >= 0.8 * (hi_hz - lo_hz)):
            sp = daten.uebersicht.get(tag)
            if sp is None:
                continue
            m = (sp.frequenzen_hz >= lo_hz) & (sp.frequenzen_hz <= hi_hz)
            if m.sum() < 2:
                continue
        out.update(zip(sp.zeiten_utc, bandmedian(sp.werte_dbuvm[m]).tolist()))
    return out or None


FUNKBETRIEB = "Funkbetrieb"


def ungueltige_messungen(merkmale: list[Merkmal], vorhanden: set[dt.datetime],
                         funkbetrieb: list = ()) -> tuple[set[dt.datetime], list[dict]]:
    """Messungen in Zeitbereichen von Merkmalen mit Schweregrad 'fehler' und in Sperrzeiten mit eigenem Funkbetrieb
    (protokoll.Sperrzeit) gelten als ungültig (markiert, nie gelöscht)."""
    alle: set[dt.datetime] = set()
    gruende: dict[str, dict] = {}
    if funkbetrieb:
        betroffen = {t for t in vorhanden if any(s.von <= t < s.bis for s in funkbetrieb)}
        alle |= betroffen
        gruende[FUNKBETRIEB] = {"grund": FUNKBETRIEB, "merkmale": [], "messungen": betroffen,
                                "zeitbereiche": vereinigen([(s.von, s.bis) for s in funkbetrieb])}
    for f in merkmale:
        if f.schwere != "fehler":
            continue
        betroffen = {t for t in vorhanden for a, b in f.spans if a <= t < b}
        alle |= betroffen
        g = gruende.setdefault(f.typ, {"grund": f.typ, "merkmale": [], "messungen": set(), "zeitbereiche": []})
        g["merkmale"].append(f.nr)
        g["messungen"] |= betroffen                            # überlappende Merkmale zählen eine Messung einmal
        g["zeitbereiche"] = vereinigen(g["zeitbereiche"] + list(f.spans))
    return alle, [{**g, "messungen": len(g["messungen"])} for g in gruende.values()]


def erwartete_messungen(daten: Berichtsdaten) -> dict[dt.date, int]:
    """Measurements per day according to the grid; on the day a deployment begins or ends only those within it."""
    von, bis = getattr(daten, "von_utc", None), getattr(daten, "bis_utc", None)
    return {tag: len(sollzeiten(tag, daten.raster_min, von, bis)) for tag in daten.tage}


def unvollstaendige_tage(daten: Berichtsdaten, min_abdeckung: float, erzeugt_utc: dt.datetime | None = None) -> list[dict]:
    """Tage des Zeitraums, an denen Messungen fehlen: Abdeckung (Messungen / Soll im Raster) unter min_abdeckung. Am Tag,
    an dem der Einsatz beginnt oder endet, zählt nur die Zeit im Einsatz.

    Je Tag: tag, messungen, erwartet, abdeckung, erste und letzte Messung (UTC, None ohne Daten) und laufend = der Tag
    war bei der Erzeugung noch nicht vorbei (spätere Messungen können noch folgen, eine neue Berichtsversion kann
    andere Ergebnisse liefern)."""
    je_tag: dict[dt.date, list[dt.datetime]] = {}
    for t in daten.vorhanden:
        je_tag.setdefault(t.astimezone(UTC).date(), []).append(t)
    out = []
    for tag, erwartet in erwartete_messungen(daten).items():
        zs = sorted(je_tag.get(tag, []))
        abdeckung = min(1.0, len(zs) / erwartet) if erwartet else 1.0
        if abdeckung >= min_abdeckung:
            continue
        ende = dt.datetime.combine(tag + dt.timedelta(days=1), dt.time(), UTC)
        out.append({"tag": tag, "messungen": len(zs), "erwartet": erwartet, "abdeckung": abdeckung,
                    "erste": zs[0] if zs else None, "letzte": zs[-1] if zs else None,
                    "laufend": erzeugt_utc is not None and erzeugt_utc < ende})
    return out


def berechne(daten: Berichtsdaten, merkmale: list[Merkmal], katalog: dict[str, Kategorie], cfg: dict, standort: dict) -> Kennzahlen:
    erwartet = sum(erwartete_messungen(daten).values())
    ausgeschlossen, ungueltig = ungueltige_messungen(merkmale, daten.vorhanden, daten.funkbetrieb)
    dcf = daten.dcf[~daten.dcf.zeit.isin(ausgeschlossen)]
    dcf_res = dcf_bewertung({"1.52 kHz": dcf.l152.to_numpy(), "2.75 kHz": dcf.l275.to_numpy(),
                             "9.15 kHz": dcf.l915.to_numpy()}, cfg) if len(dcf) else {}
    ref, min_anteil = cfg["dcf77"]["reference_bandwidth"], cfg["dcf77"]["min_fraction_valid"]
    baender = bandkennzahlen(daten, standort, ausgeschlossen)
    gesamt = [b.median_gesamt for b in baender if b.median_gesamt is not None]
    kat_median = float(np.median(gesamt)) if gesamt else None
    schweren = {s: sum(f.schwere == s for f in merkmale) for s in ("fehler", "warnung", "info")}
    stoerer = [f for f in merkmale if ist_stoerer(f, katalog)]
    doppelt = sum(map(ist_doppelmeldung, stoerer))
    return Kennzahlen(
        abdeckung=len(daten.vorhanden) / erwartet if erwartet else 0.0, messungen=len(daten.vorhanden), erwartet=erwartet,
        merkmale_je_schwere=schweren, dcf=dcf_res,
        dcf_plausibel=(dcf_res[ref]["anteil_gueltig"] >= min_anteil) if dcf_res else None,
        baender=baender, kategorie_gemessen=kategorie_aus_median(kat_median), kategorie_median=kat_median,
        einordnung_geraetebuch=umfeld_wert(daten.umfeld, "classification"), stoerer=len(stoerer) - doppelt, doppelmeldungen=doppelt,
        ungueltig=ungueltig)
