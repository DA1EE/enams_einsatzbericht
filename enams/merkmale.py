"""Plausibilitätsprüfung: erzeugt nummerierte Merkmale mit Zeitbereichen (UTC).

Regeln (Architektur 7f): Lücken (einzeln/systematisch), Gerätefehler und Referenzsender aus (DCF77),
DCF77-Bandbreitenabweichung, Versatz M_Start, Kalibrier-Gegenprobe CSV/DB, Standort-Default.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from .dcf77 import FENSTER_BREIT_MHZ
from .modell import RASTER_MIN, sollzeiten

# Grund, aus dem aenderung und sprung eine Pegeländerung verwerfen (Kontext.verworfen)
NUR_IM_BAND = "Rauschen neben dem Band ändert sich nicht mit: vermutlich Funkbetrieb im Band"


@dataclass
class Merkmal:
    typ: str
    schwere: str                       # info | warnung | fehler
    text: str
    spans: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)
    nr: int = 0
    kategorie: str = ""              # Schlüssel aus dem Wissenskatalog (wissen/kategorien)
    helfer: str = ""                 # Analyse-Helfer, der das Merkmal erzeugt hat
    helfer_version: str = ""         # dessen Version (Semantic Versioning)
    kennzahlen: dict = field(default_factory=dict)
    # Beschreibung gegliedert für Tabellen (Störbild-Tabelle des Berichts): Punkte mit optionalen Unterpunkten (punkt);
    # leer = nur der Fließtext. Inhaltlich derselbe Befund wie text, ohne die Zeitbereiche (die stehen eigens).
    gliederung: list[dict] = field(default_factory=list)


def punkt(text: str, *unter: str) -> dict:
    """Ein Punkt der Gliederung eines Merkmals; leere Unterpunkte entfallen."""
    return {"text": text, "unter": [u for u in unter if u]}


def nicht_ausgewertet(bereiche: list[tuple[dt.datetime, dt.datetime]]) -> dict:
    """Key figure of helpers that judge whole days or nights: time ranges they say nothing about, e.g. days with less than half
    of the measurements. The finding is neither present nor absent there (ohne_urteil). Empty if there are none."""
    return {"nicht_ausgewertet": [[a.isoformat(), b.isoformat()] for a, b in bereiche]} if bereiche else {}


def ohne_urteil(f: Merkmal) -> list[tuple[dt.datetime, dt.datetime]]:
    """Time ranges in which the helper did not judge whether the finding is present (key figure nicht_ausgewertet)."""
    return [(dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b)) for a, b in f.kennzahlen.get("nicht_ausgewertet", [])]


def anzeigebereiche(f: Merkmal) -> list[tuple[dt.datetime, dt.datetime]]:
    """Where diagrams and the review page show a finding on the time axis: in its time ranges. A lasting level step (helper
    sprung, key figure zeitpunkt) is shown at the step and at the return, because its time range covers the whole time
    with the higher level."""
    kz = f.kennzahlen
    if "zeitpunkt" not in kz:
        return f.spans
    zeiten = [kz["zeitpunkt"]] + ([kz["bis"]] if kz.get("rueckkehr") else [])
    return [(t, t + dt.timedelta(minutes=RASTER_MIN)) for t in map(dt.datetime.fromisoformat, zeiten)]


def kamm_verweis(kz: dict, spans: list) -> dict:
    """Reference to a comb finding (RASTERSTOERER): its spacing, frequency range and beginn identify it."""
    return {"abstand_khz": kz["abstand_khz"], "von_mhz": kz["von_mhz"], "bis_mhz": kz["bis_mhz"],
            "beginn_utc": spans[0][0].isoformat()}


def kamm_abstand(verweis: dict) -> str:
    """Wording for the comb in a text; verweise_einsetzen appends the number of its finding."""
    return f"{verweis['abstand_khz']:.3f}".replace(".", ",") + " kHz Abstand"


def verweise_einsetzen(merkmale: list[Merkmal]) -> None:
    """Findings that refer to a comb (key figure kaemme) get its finding number, in the key figure (merkmal) and in the
    text. Only possible once all findings are numbered."""
    ziele = {tuple(kamm_verweis(f.kennzahlen, f.spans).values()): f.nr for f in merkmale
             if f.kategorie == "RASTERSTOERER" and f.spans and {"abstand_khz", "von_mhz", "bis_mhz"} <= f.kennzahlen.keys()}
    for f in merkmale:
        for v in f.kennzahlen.get("kaemme", []):
            nr = ziele.get(tuple(v[x] for x in ("abstand_khz", "von_mhz", "bis_mhz", "beginn_utc")))
            if nr is None or "merkmal" in v:
                continue
            v["merkmal"] = nr
            alt, neu = kamm_abstand(v), f"{kamm_abstand(v)} (Merkmal {nr})"

            def einsetzen(text: str) -> str:                     # first mention without a number yet
                i = text.find(alt)
                while i >= 0 and text.startswith(" (Merkmal ", i + len(alt)):
                    i = text.find(alt, i + len(alt))
                return text if i < 0 else text[:i] + neu + text[i + len(alt):]
            f.text = einsetzen(f.text)
            f.gliederung = [{"text": einsetzen(p["text"]), "unter": [einsetzen(u) for u in p["unter"]]} for p in f.gliederung]


def _bereiche(zeiten, raster: dt.timedelta, max_luecke: dt.timedelta = dt.timedelta(0)):
    """Aufeinanderfolgende Zeitpunkte zu Bereichen [start, ende) zusammenfassen."""
    out = []
    for t in sorted(zeiten):
        if out and t - out[-1][1] <= max_luecke:
            out[-1][1] = t + raster
        else:
            out.append([t, t + raster])
    return [tuple(b) for b in out]


def _hm(t): return t.strftime("%H:%M")


def luecken(tage: list[dt.date], vorhanden: set[dt.datetime], raster_min: int, cfg: dict, von: dt.datetime | None = None,
            bis: dt.datetime | None = None) -> list[Merkmal]:
    """Missing measurements of the days, only within the deployment [von, bis) (None = whole days)."""
    r = dt.timedelta(minutes=raster_min)
    pro_tag = {tag: _bereiche([t for t in sollzeiten(tag, raster_min, von, bis) if t not in vorhanden], r) for tag in tage}
    # systematisch: gleiches Uhrzeitfenster an mindestens N Tagen
    fenster = {}
    for tag, bs in pro_tag.items():
        for a, b in bs:
            fenster.setdefault((a.time(), b - a), []).append((a, b))
    min_tage = cfg["findings"]["systematic_min_days"]
    systematisch = {k for k, v in fenster.items() if len(v) >= min_tage}
    out = []
    for (t0, dauer), spans in fenster.items():
        if (t0, dauer) in systematisch:
            a, b = spans[0]
            out.append(Merkmal("Datenlücke", "warnung",
                               f"Systematische Lücke {_hm(a)}–{_hm(b)} UTC an {len(spans)} von {len(tage)} Tagen", spans,
                               kategorie="SYSTEMATISCHE_LUECKE"))
        else:
            for a, b in spans:
                out.append(Merkmal("Datenlücke", "warnung", f"Keine Messungen {_hm(a)}–{_hm(b)} UTC (Ausfall)", [(a, b)],
                                   kategorie="KEINE_MESSDATEN"))
    return out


def dcf77_regeln(dcf: pd.DataFrame, raster_min: int, cfg: dict) -> list[Merkmal]:
    """dcf: Spalten zeit (UTC), traeger, rauschen, l152, l915 (siehe dcf77.kennzahlen)."""
    f, d = cfg["findings"], cfg["dcf77"]
    r = dt.timedelta(minutes=raster_min)
    zus = dt.timedelta(minutes=f["merge_max_gap_min"])
    med_t, med_r = dcf.traeger.median(), dcf.rauschen.median()
    fehler = dcf[(dcf.traeger < med_t - f["device_fault_drop_db"]) & (dcf.rauschen < med_r - f["device_fault_drop_db"])]
    sender_aus = dcf[(dcf.traeger < med_t - f["transmitter_off_tolerance_db"]) & ((dcf.rauschen - med_r).abs() < f["transmitter_off_tolerance_db"])]
    bandbreite = dcf[((dcf.l915 - dcf.l152) > d["bandwidth_threshold_db"]) & ~dcf.index.isin(fehler.index)]
    regeln = [
        (fehler, "Gerätefehler", "fehler", "DCF77-Träger und Rauschen gemeinsam eingebrochen → Antenne/Empfänger gestört, ungültig",
         "GERAETEFEHLER_PEGELEINBRUCH"),
        (sender_aus, "Referenzsender aus", "info", "DCF77-Träger fehlt bei normalem Rauschen → Sender vermutlich abgeschaltet",
         "REFERENZSENDER_AUS"),
        (bandbreite, "DCF77 Bandbreitenabweichung", "warnung",
         f"DCF77 bei 9,15 kHz > {d['bandwidth_threshold_db']:.0f} dB über 1,52 kHz → Breitbandstörer oder moduliertes Signal im Fenster",
         "DCF77_BANDBREITENABWEICHUNG"),
    ]
    out = []
    for sub, typ, schwere, text, kat in regeln:
        for tag, gruppe in sub.groupby(sub.zeit.dt.date):
            spans = _bereiche(list(gruppe.zeit), r)
            # Treffer desselben Tages mit kleinem Abstand zu einem Merkmal zusammenfassen
            gruppen = []
            for a, b in spans:
                if gruppen and a - gruppen[-1][-1][1] <= zus: gruppen[-1].append((a, b))
                else: gruppen.append([(a, b)])
            # Bandbreitenabweichung betrifft nur das breite Messfenster um 77,5 kHz (nicht die Amateurfunkbänder);
            # Gerätefehler und Sender aus bleiben ohne Frequenzbereich (betreffen die Messung als Ganzes)
            kz = ({"von_mhz": FENSTER_BREIT_MHZ[0], "bis_mhz": FENSTER_BREIT_MHZ[1]}
                  if kat == "DCF77_BANDBREITENABWEICHUNG" else {})
            for g in gruppen:
                zeiten = ", ".join(f"{_hm(a)}–{_hm(b)}" for a, b in g)
                out.append(Merkmal(typ, schwere, f"{text} ({zeiten} UTC)", g, kategorie=kat, kennzahlen=dict(kz)))
    return out


def versatz_mstart(meta: list[dict]) -> list[Merkmal]:
    """Meldet, wenn der Versatz zwischen M_Start und echter Messzeit im Zeitraum springt (z. B. Zeitumstellung)."""
    if not meta:
        return []
    werte = pd.Series([m["versatz_mstart_min"] for m in meta], index=[m["messzeit_utc"] for m in meta])
    if werte.nunique() <= 1:
        return []
    spruenge = werte[werte.diff().fillna(0) != 0]
    return [Merkmal("Zeitversatz", "warnung", f"Versatz M_Start springt auf {int(v)} min", [(t, t)], kategorie="ZEITVERSATZ_MSTART")
            for t, v in spruenge.items()]


def kalibrier_gegenprobe(csv_werte: np.ndarray, db_werte: np.ndarray, tag: dt.date, cfg: dict) -> list[Merkmal]:
    """CSV (dBµV/m) gegen Datenbank (bereits + 106,99 dB) für dieselben Messzeitpunkte."""
    d = np.nanmax(np.abs(csv_werte - db_werte))
    if d <= cfg["findings"]["calibration_tolerance_db"]:
        return []
    start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    return [Merkmal("Kalibrierung", "fehler", f"CSV und Datenbank weichen um bis zu {d:.2f} dB ab",
                    [(start, start + dt.timedelta(days=1))], kategorie="KALIBRIERABWEICHUNG")]


def standort_default(ist_default: bool, standort: dict, von: dt.datetime, bis: dt.datetime) -> list[Merkmal]:
    if not ist_default:
        return []
    return [Merkmal("Standort unbekannt", "warnung",
                    f"Keine Standortdaten – Sonnenstand und Wetter für Ersatzstandort {standort['name']}", [(von, bis)],
                    kategorie="STANDORT_UNBEKANNT")]


def nummerieren(merkmale: list[Merkmal]) -> list[Merkmal]:
    """Chronologisch nach erstem Auftreten nummerieren (gleiche Nummer in Liste und allen Diagrammen)."""
    merkmale.sort(key=lambda f: min(s[0] for s in f.spans))
    for i, f in enumerate(merkmale, 1):
        f.nr = i
    verweise_einsetzen(merkmale)
    return merkmale
