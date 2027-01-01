"""Plausibilitätsprüfung: erzeugt nummerierte Merkmale mit Zeitbereichen (UTC).

Regeln (Architektur 7f): Lücken (einzeln/systematisch), Gerätefehler und Referenzsender aus (DCF77),
DCF77-Bandbreitenabweichung, Versatz M_Start, Kalibrier-Gegenprobe CSV/DB, Standort-Default.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field, fields
import numpy as np
import pandas as pd
from . import texte
from .dcf77 import FENSTER_BREIT_MHZ
from .modell import RASTER_MIN, sollzeiten
from .zeitreihen import zeitbereiche

# Grund, aus dem aenderung und sprung eine Pegeländerung verwerfen (Kontext.verworfen)
NUR_IM_BAND = "Rauschen neben dem Band ändert sich nicht mit: vermutlich Funkbetrieb im Band"


@dataclass
class Merkmal:
    """A finding. What several modules decide by has a field of its own; kennzahlen holds the values measured by the helper, which
    only code for this very category evaluates. Protocol, knowledge database and language model get both together under the same
    names (alle_kennzahlen)."""
    typ: str
    schwere: str                       # info | warnung | fehler
    text: str = ""                     # running text; it and gliederung come from texte
    spans: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)
    nr: int = 0
    kategorie: str = ""              # Schlüssel aus dem Wissenskatalog (wissen/kategorien)
    helfer: str = ""                 # Analyse-Helfer, der das Merkmal erzeugt hat
    helfer_version: str = ""         # dessen Version (Semantic Versioning)
    kennzahlen: dict = field(default_factory=dict)
    # Beschreibung gegliedert für Tabellen (Störbild-Tabelle des Berichts): Punkte mit optionalen Unterpunkten (texte.Punkt);
    # leer = nur der Fließtext. Inhaltlich derselbe Befund wie text, ohne die Zeitbereiche (die stehen eigens).
    gliederung: list[dict] = field(default_factory=list)
    # From here on: fixed fields (FESTE_FELDER)
    von_mhz: float | None = None                                   # frequency range as a whole
    bis_mhz: float | None = None
    bereiche: list[dict] = field(default_factory=list)             # single ranges in it, each with von_mhz, bis_mhz and further values
    relevant: bool | None = None                                   # False: not an interferer for amateur radio (stoerbilder.ist_stoerer)
    eigenstaendig: bool = True                                     # False: only describes the source of another finding
    kaemme: list[dict] = field(default_factory=list)               # combs the text refers to (kamm_verweis, verweise_einsetzen)
    doppelmeldung_zu: list[int] = field(default_factory=list)      # findings that report the same source (stoerbilder)
    # Time ranges the helper says nothing about, e.g. days with less than half of the measurements: neither active nor quiet
    nicht_ausgewertet: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)
    # Time ranges within spans in which the source was still visible but not recognised, or hidden by other noise: without duration and
    # elevation
    nicht_erkannt: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)

    def __post_init__(self):
        if falsch := self.kennzahlen.keys() & FESTE_FELDER:        # without effect there
            raise ValueError(f"Merkmal {self.kategorie or self.typ}: {', '.join(sorted(falsch))} gehört in ein eigenes Feld")

    @classmethod
    def aus_kennzahlen(cls, kennzahlen: dict, **felder) -> Merkmal:
        """Finding from its key figures as stored in a protocol (inverse of alle_kennzahlen)."""
        fest = {x: w for x, w in kennzahlen.items() if x in FESTE_FELDER and w is not None}
        for x in ZEITFELDER & fest.keys():
            fest[x] = [tuple(map(dt.datetime.fromisoformat, bereich)) for bereich in fest[x]]
        return cls(**felder, **fest, kennzahlen={x: w for x, w in kennzahlen.items() if x not in FESTE_FELDER})

    def alle_kennzahlen(self) -> dict:
        """Key figures and fixed fields that are set, for protocol, knowledge database and language model."""
        fest = {x: w for x in FESTE_FELDER if (w := getattr(self, x)) not in (None, []) and (x, w) != ("eigenstaendig", True)}
        for x in ZEITFELDER & fest.keys():
            fest[x] = [[a.isoformat(), b.isoformat()] for a, b in fest[x]]
        return {**fest, **self.kennzahlen}

    def frequenzbereiche(self) -> list[tuple[float, float]] | None:
        """Frequency ranges in MHz, None = without reference to a frequency (gaps, device faults)."""
        return frequenzbereiche(vars(self))

    def frequenzbereiche_hz(self) -> list[tuple[float, float]] | None:
        bereiche = self.frequenzbereiche()
        return None if bereiche is None else [(a * 1e6, b * 1e6) for a, b in bereiche]


FESTE_FELDER = [f.name for f in fields(Merkmal)]
FESTE_FELDER = FESTE_FELDER[FESTE_FELDER.index("von_mhz"):]            # this and all following ones
ZEITFELDER = {"nicht_ausgewertet", "nicht_erkannt"}


def frequenzbereiche(kennzahlen: dict) -> list[tuple[float, float]] | None:
    """Frequency ranges (MHz) from stored key figures (alle_kennzahlen): the single ranges, else the whole one; None = none."""
    if bereiche := kennzahlen.get("bereiche"):
        return [(b["von_mhz"], b["bis_mhz"]) for b in bereiche if "von_mhz" in b and "bis_mhz" in b] or None
    a, b = kennzahlen.get("von_mhz"), kennzahlen.get("bis_mhz")
    return None if a is None or b is None else [(a, b)]


def anzeigebereiche(f: Merkmal) -> list[tuple[dt.datetime, dt.datetime]]:
    """Where the review page shows a finding on the time axis: in its time ranges. A lasting level step (helper sprung, key figure
    zeitpunkt) is shown at the step and at the return, because its time range covers the whole time with the higher level."""
    kz = f.kennzahlen
    if "zeitpunkt" not in kz:
        return f.spans
    zeiten = [kz["zeitpunkt"]] + ([kz["bis"]] if kz.get("rueckkehr") else [])
    return [(t, t + dt.timedelta(minutes=RASTER_MIN)) for t in map(dt.datetime.fromisoformat, zeiten)]


def kamm_verweis(f: Merkmal) -> dict:
    """Reference to a comb finding (RASTERSTOERER): its spacing, frequency range and beginning identify it."""
    return {"abstand_khz": f.kennzahlen["abstand_khz"], "von_mhz": f.von_mhz, "bis_mhz": f.bis_mhz,
            "beginn_utc": f.spans[0][0].isoformat()}


def verweise_einsetzen(merkmale: list[Merkmal]) -> None:
    """Findings that refer to a comb (field kaemme) get its finding number, in the field (merkmal) and in the text. Only possible once all findings are numbered."""
    ziele = {tuple(kamm_verweis(f).values()): f.nr for f in merkmale
             if f.kategorie == "RASTERSTOERER" and f.spans and "abstand_khz" in f.kennzahlen}
    for f in merkmale:
        for v in f.kaemme:
            nr = ziele.get(tuple(v[x] for x in ("abstand_khz", "von_mhz", "bis_mhz", "beginn_utc")))
            if nr is None or "merkmal" in v:
                continue
            v["merkmal"] = nr
            alt = texte.kamm_abstand(v)
            neu = f"{alt} (Merkmal {nr})"

            def einsetzen(text: str) -> str:                     # first mention without a number yet
                i = text.find(alt)
                while i >= 0 and text.startswith(" (Merkmal ", i + len(alt)):
                    i = text.find(alt, i + len(alt))
                return text if i < 0 else text[:i] + neu + text[i + len(alt):]
            f.text = einsetzen(f.text)
            f.gliederung = [{"text": einsetzen(p["text"]), "unter": [einsetzen(u) for u in p["unter"]]} for p in f.gliederung]


def luecken(tage: list[dt.date], vorhanden: set[dt.datetime], raster_min: int, cfg: dict, von: dt.datetime | None = None,
            bis: dt.datetime | None = None, abgerufen: dict[dt.date, dt.datetime] | None = None) -> list[Merkmal]:
    """Missing measurements of the days, only within the deployment [von, bis) (None = whole days). abgerufen: day -> retrieval of its
    day file; what was measured after it is no outage but not retrieved yet. A gap across the retrieval becomes two."""
    r = dt.timedelta(minutes=raster_min)
    letzte = {}
    for t in sorted(vorhanden):
        letzte[t.date()] = t
    # a retrieval before the last measurement cannot be right (e.g. ZIP without a proper time stamp)
    abruf = {tag: a for tag, a in (abgerufen or {}).items() if tag in letzte and a >= letzte[tag]}
    pro_tag, offen = {}, set()
    for tag in tage:
        fehlend = [t for t in sollzeiten(tag, raster_min, von, bis) if t not in vorhanden]
        spaeter = [t for t in fehlend if tag in abruf and t + r > abruf[tag]]           # measurement not finished at the retrieval
        danach = zeitbereiche(spaeter, r, 0)
        offen |= set(danach)
        pro_tag[tag] = zeitbereiche(fehlend[:len(fehlend) - len(spaeter)], r, 0) + danach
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
            out.append(Merkmal("Datenlücke", "warnung", spans=spans, kategorie="SYSTEMATISCHE_LUECKE",
                               **texte.systematische_luecke(spans, len(tage))))
        else:
            out += [Merkmal("Nicht abgerufen", "info", spans=[x], kategorie="NOCH_NICHT_ABGERUFEN",
                            **texte.nicht_abgerufen(x, abruf[x[0].date()])) if x in offen else
                    Merkmal("Datenlücke", "warnung", spans=[x], kategorie="KEINE_MESSDATEN", **texte.luecke(x)) for x in spans]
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
        (fehler, "Gerätefehler", "fehler", texte.geraetefehler, "GERAETEFEHLER_PEGELEINBRUCH"),
        (sender_aus, "Referenzsender aus", "info", texte.referenzsender_aus, "REFERENZSENDER_AUS"),
        (bandbreite, "DCF77 Bandbreitenabweichung", "warnung",
         lambda spans: texte.bandbreitenabweichung(spans, d["bandwidth_threshold_db"]), "DCF77_BANDBREITENABWEICHUNG"),
    ]
    out = []
    for sub, typ, schwere, beschreiben, kat in regeln:
        for tag, gruppe in sub.groupby(sub.zeit.dt.date):
            spans = zeitbereiche(gruppe.zeit, r, 0)
            # Treffer desselben Tages mit kleinem Abstand zu einem Merkmal zusammenfassen
            gruppen = []
            for a, b in spans:
                if gruppen and a - gruppen[-1][-1][1] <= zus: gruppen[-1].append((a, b))
                else: gruppen.append([(a, b)])
            # Bandbreitenabweichung betrifft nur das breite Messfenster um 77,5 kHz (nicht die Amateurfunkbänder);
            # Gerätefehler und Sender aus bleiben ohne Frequenzbereich (betreffen die Messung als Ganzes)
            fest = ({"von_mhz": FENSTER_BREIT_MHZ[0], "bis_mhz": FENSTER_BREIT_MHZ[1]}
                    if kat == "DCF77_BANDBREITENABWEICHUNG" else {})
            out += [Merkmal(typ, schwere, spans=g, kategorie=kat, **fest, **beschreiben(g)) for g in gruppen]
    return out


def versatz_mstart(meta: list[dict]) -> list[Merkmal]:
    """Meldet, wenn der Versatz zwischen M_Start und echter Messzeit im Zeitraum springt (z. B. Zeitumstellung)."""
    if not meta:
        return []
    werte = pd.Series([m["versatz_mstart_min"] for m in meta], index=[m["messzeit_utc"] for m in meta])
    if werte.nunique() <= 1:
        return []
    spruenge = werte[werte.diff().fillna(0) != 0]
    return [Merkmal("Zeitversatz", "warnung", spans=[(t, t)], kategorie="ZEITVERSATZ_MSTART", **texte.zeitversatz(v))
            for t, v in spruenge.items()]


def kalibrier_gegenprobe(csv_werte: np.ndarray, db_werte: np.ndarray, tag: dt.date, cfg: dict) -> list[Merkmal]:
    """CSV (dBµV/m) gegen Datenbank (bereits + 106,99 dB) für dieselben Messzeitpunkte."""
    d = np.nanmax(np.abs(csv_werte - db_werte))
    if d <= cfg["findings"]["calibration_tolerance_db"]:
        return []
    start = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    return [Merkmal("Kalibrierung", "fehler", spans=[(start, start + dt.timedelta(days=1))], kategorie="KALIBRIERABWEICHUNG",
                    **texte.kalibrierung(d))]


def standort_default(ist_default: bool, standort: dict, von: dt.datetime, bis: dt.datetime) -> list[Merkmal]:
    if not ist_default:
        return []
    return [Merkmal("Standort unbekannt", "warnung", spans=[(von, bis)], kategorie="STANDORT_UNBEKANNT",
                    **texte.standort_unbekannt(standort["name"]))]


def nummerieren(merkmale: list[Merkmal]) -> list[Merkmal]:
    """Chronologisch nach erstem Auftreten nummerieren (gleiche Nummer in Liste und allen Diagrammen)."""
    merkmale.sort(key=lambda f: min(s[0] for s in f.spans))
    for i, f in enumerate(merkmale, 1):
        f.nr = i
    verweise_einsetzen(merkmale)
    return merkmale
