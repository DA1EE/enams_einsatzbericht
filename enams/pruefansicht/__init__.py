"""Prüfansicht: die Messdaten dort ansehen, wo die Analyse-Helfer Störer gefunden haben (Architektur 7n).

Grundlage ist das Protokoll eines Berichts (*_Protokoll.json): Es enthält je Merkmal Zeitbereiche, Frequenzbereiche
(Kennzahlen von_mhz/bis_mhz bzw. bereiche), Helfer mit Version und Störbild sowie die Tages-ZIPs mit SHA-256.
Die Prüfansicht wählt Merkmale aus, lädt die Messdaten des Ausschnitts in voller Auflösung aus den Tages-ZIPs und
zeichnet je Ausschnitt Wasserfall, Pegelverlauf und Spektrenvergleich (diagramm.py) in eine HTML-Seite (seite.py).
Urteile (bestätigt / verworfen / offen) landen als Vorkommen in der Wissensdatenbank (urteile.py).

Ablauf und Regeln (deterministisch; Parameter unter review in der Konfiguration, siehe STANDARD):
- Auswahl: ohne Nummern nur Merkmale, deren Kategorie im Wissenskatalog die Art stoerer hat (mit --all-kinds alle);
  Filter nach Störbild, Helfer und Kategorie wirken zusammen (und); --sample zieht eine Stichprobe mit Seed.
- Zeitfenster: je Zeitbereich der Bereich ± time_margin_h, mindestens min_window_h lang. Ist das länger als
  max_window_h, zwei Fenster um Beginn und Ende (± edge_window_h), denn dort zeigt sich das Ein- und Ausschalten.
  Überlappende Fenster werden verbunden, solange das Ergebnis nicht länger als max_window_h wird; von mehr als max_windows Fenstern bleiben gleichmäßig verteilte
  (erstes, mittlere, letztes). Fenster enden an den Grenzen des Berichtszeitraums.
- Frequenzfenster: je Frequenzbereich der Bereich ± max(freq_margin × Breite, min_freq_margin_khz), begrenzt auf den
  Messbereich; überlappende Fenster werden verbunden, höchstens max_freq_groups (nach Frequenz).
- Darstellung: Hat ein Fenster mehr als max_bins RMS-Bins, zeigt der Wasserfall den Median über Blöcke benachbarter
  Bins (wie die Übersicht im Bericht); Pegelverlauf und Spektrenvergleich rechnen immer mit allen Bins.
"""
from __future__ import annotations
import datetime as dt, json, random
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
from ..merkmale import Merkmal
from ..modell import Spektren
from ..quellen.csv_dateien import lese_tageszip, ergaenzung_pfad

UTC = dt.timezone.utc
MESSBEREICH_HZ = (66e3, 31.1e6)
STANDARD = {"time_margin_h": 2.0, "min_window_h": 6.0, "max_window_h": 30.0, "edge_window_h": 6.0, "max_windows": 3,
            "freq_margin": 0.5, "min_freq_margin_khz": 20.0, "max_freq_groups": 3, "max_bins": 600, "cached_days": 4}


def parameter(cfg: dict, **ueberschrieben) -> dict:
    """Parameter der Prüfansicht: STANDARD, darüber review aus der Konfiguration, darüber Kommandozeile."""
    p = {**STANDARD, **{k: v for k, v in (cfg.get("review") or {}).items() if k in STANDARD}}
    p.update({k: v for k, v in ueberschrieben.items() if v is not None})
    return p


# ---------- Protokoll ----------

@dataclass
class Protokoll:
    pfad: Path
    station: int
    bericht_id: str
    version: int
    programm: str
    zeitraum: tuple[dt.date, dt.date]
    von_utc: dt.datetime                       # ausgewertete Zeit [von, bis): ganze Tage oder begrenzt durch den Einsatz
    bis_utc: dt.datetime
    merkmale: list[Merkmal]
    stoerbild_von: dict[int, str]              # Merkmalsnummer -> Kennung des Störbilds
    stoerbild_farbe: dict[str, str]            # Kennung -> Farbe
    eingaben: list[dict]                       # Datei, SHA-256, Ergänzung

    def merkmal(self, nr: int) -> Merkmal | None:
        return next((f for f in self.merkmale if f.nr == nr), None)


def _zeit(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s)
    return t.astimezone(UTC) if t.tzinfo else t.replace(tzinfo=UTC)


def lade_protokoll(pfad: str | Path) -> Protokoll:
    """Protokoll eines Berichts lesen und seine Merkmale wiederherstellen. Fehler: ValueError mit verständlichem Text."""
    pfad = Path(pfad)
    try:
        d = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as fehler:
        raise ValueError(f"Protokoll {pfad} nicht lesbar: {fehler}") from fehler
    fehlend = [k for k in ("station", "zeitraum", "merkmale", "bericht_id") if k not in d]
    if fehlend:
        raise ValueError(f"{pfad.name} ist kein Berichtsprotokoll (es fehlt: {', '.join(fehlend)})")
    merkmale, zuordnung = [], {}
    for m in d["merkmale"]:
        merkmale.append(Merkmal(typ=m.get("typ", ""), schwere=m.get("schwere", "info"), text=m.get("text", ""),
                                spans=[(_zeit(a), _zeit(b)) for a, b in m.get("zeitbereiche", [])], nr=int(m["nr"]),
                                kategorie=m.get("kategorie", ""), helfer=m.get("helfer", ""),
                                helfer_version=m.get("helfer_version", ""), kennzahlen=m.get("kennzahlen") or {}))
        if m.get("stoerbild"):
            zuordnung[int(m["nr"])] = m["stoerbild"]
    sb = d.get("stoerbilder") or {}
    farben = {x["kennung"]: x.get("farbe", "") for x in (sb.get("liste", []) if isinstance(sb, dict) else [])}
    erster, letzter = (dt.date.fromisoformat(x) for x in d["zeitraum"])
    grenzen = d.get("zeitraum_utc") or [erster.isoformat(), (letzter + dt.timedelta(days=1)).isoformat()]   # fehlt vor 0.38.0
    return Protokoll(pfad=pfad, station=int(d["station"]), bericht_id=str(d["bericht_id"]), version=int(d.get("version", 1)),
                     programm=d.get("programm", ""),
                     zeitraum=(erster, letzter), von_utc=_zeit(grenzen[0]), bis_utc=_zeit(grenzen[1]),
                     merkmale=merkmale, stoerbild_von=zuordnung, stoerbild_farbe=farben, eingaben=d.get("eingaben", []))


# ---------- Auswahl ----------

def frequenzbereiche_hz(f: Merkmal) -> list[tuple[float, float]] | None:
    """Frequenzbereiche eines Merkmals in Hz (wie im Bericht: Kennzahl bereiche vor von_mhz/bis_mhz); None = ohne."""
    from ..bericht.diagramme import frequenzbereiche
    return frequenzbereiche(f)


def nummern(werte: list[str] | None) -> list[int]:
    """'3,17' '20' -> [3, 17, 20]."""
    out = []
    for w in werte or []:
        for teil in str(w).split(","):
            if teil.strip():
                out.append(int(teil))
    return out


def auswaehlen(p: Protokoll, katalog: dict, *, nummern_: list[int] | None = None, stoerbilder: list[str] | None = None,
               helfer: list[str] | None = None, kategorien: list[str] | None = None, alle_arten: bool = False,
               ausser: set[int] | None = None, stichprobe: int | None = None, seed: int | None = None) -> list[Merkmal]:
    """Merkmale für die Prüfung auswählen, nach Nummer sortiert. Unbekannte Nummern: ValueError."""
    if nummern_:
        fehlend = [n for n in nummern_ if p.merkmal(n) is None]
        if fehlend:
            raise ValueError(f"Merkmal(e) {', '.join(map(str, fehlend))} nicht im Protokoll")
        wahl = [p.merkmal(n) for n in dict.fromkeys(nummern_)]
    else:
        wahl = [f for f in p.merkmale if alle_arten or getattr(katalog.get(f.kategorie), "art", "") == "stoerer"]
    if stoerbilder:
        kennungen = {s.upper() for s in stoerbilder}
        wahl = [f for f in wahl if p.stoerbild_von.get(f.nr) in kennungen]
    if helfer:
        wahl = [f for f in wahl if f.helfer in helfer]
    if kategorien:
        wahl = [f for f in wahl if f.kategorie in {k.upper() for k in kategorien}]
    if ausser:
        wahl = [f for f in wahl if f.nr not in ausser]
    if stichprobe is not None and stichprobe < len(wahl):
        wahl = random.Random(seed).sample(wahl, stichprobe)
    return sorted(wahl, key=lambda f: f.nr)


# ---------- Fenster ----------

def _verbinden(fenster: list[tuple], hoechstens=None) -> list[list]:
    """Überlappende Fenster verbinden; mit hoechstens nur, solange das verbundene Fenster nicht länger wird."""
    out: list[list] = []
    for a, b in sorted(fenster):
        if out and a <= out[-1][1] and (hoechstens is None or max(out[-1][1], b) - out[-1][0] <= hoechstens):
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def gleichmaessig(n: int, k: int) -> list[int]:
    """k gleichmäßig verteilte Indizes aus range(n), erster und letzter eingeschlossen."""
    if n <= k:
        return list(range(n))
    if k == 1:
        return [0]
    return sorted({int(round(i * (n - 1) / (k - 1))) for i in range(k)})


def zeitfenster(spans: list[tuple[dt.datetime, dt.datetime]], p: dict,
                grenzen: tuple[dt.datetime, dt.datetime] | None = None) -> list[tuple[dt.datetime, dt.datetime]]:
    """Zeitfenster für die Zeitbereiche eines Merkmals (Regeln im Modulkommentar)."""
    rand, kante = dt.timedelta(hours=p["time_margin_h"]), dt.timedelta(hours=p["edge_window_h"])
    mindestens, hoechstens = dt.timedelta(hours=p["min_window_h"]), dt.timedelta(hours=p["max_window_h"])
    fenster = []
    for a, b in spans:
        if (b - a) + 2 * rand <= hoechstens:
            x0, x1 = a - rand, b + rand
            if x1 - x0 < mindestens:
                mitte = a + (b - a) / 2
                x0, x1 = mitte - mindestens / 2, mitte + mindestens / 2
            fenster.append((x0, x1))
        else:
            fenster += [(a - kante, a + kante), (b - kante, b + kante)]
    if grenzen:
        fenster = [(max(a, grenzen[0]), min(b, grenzen[1])) for a, b in fenster]
        fenster = [(a, b) for a, b in fenster if b > a]
    verbunden = _verbinden(fenster, hoechstens)
    return [tuple(verbunden[i]) for i in gleichmaessig(len(verbunden), int(p["max_windows"]))]


@dataclass
class Frequenzfenster:
    lo_hz: float
    hi_hz: float
    markiert: list[tuple[float, float]]        # erkannte Bereiche im Fenster (Hz)
    marken_hz: list[float] = field(default_factory=list)    # einzelne Frequenzen (Linien, Kamm, Kanten)
    marken_text: str = ""                      # Legende der Marken


def frequenzfenster(bereiche: list[tuple[float, float]], p: dict,
                    grenzen: tuple[float, float] = MESSBEREICH_HZ) -> tuple[list[Frequenzfenster], int]:
    """Frequenzfenster für die Frequenzbereiche eines Merkmals; Rückgabe: Fenster und Zahl der nicht gezeigten."""
    gepolstert = []
    for lo, hi in bereiche:
        rand = max(p["freq_margin"] * (hi - lo), p["min_freq_margin_khz"] * 1e3)
        gepolstert.append((max(lo - rand, grenzen[0]), min(hi + rand, grenzen[1])))
    gruppen = _verbinden(gepolstert)
    fenster = [Frequenzfenster(a, b, [(lo, hi) for lo, hi in bereiche if lo < b and hi > a]) for a, b in gruppen]
    k = int(p["max_freq_groups"])
    return fenster[:k], max(0, len(fenster) - k)


# ---------- Messdaten ----------

@dataclass
class Ausschnitt:
    """Messwerte eines Fensters auf dem Messraster; fehlende Messungen sind NaN."""
    zeiten: list[dt.datetime]                  # Raster (Spaltenanfänge)
    raster_min: int
    f_hz: np.ndarray                           # RMS-Bins
    rms: np.ndarray                            # (Bins × Zeiten) dBµV/m
    bin_breite_hz: float
    peak_f_hz: np.ndarray | None = None
    peak: np.ndarray | None = None
    peak_bin_breite_hz: float | None = None

    @property
    def vorhanden(self) -> np.ndarray:
        return np.isfinite(self.rms).any(axis=0) if self.rms.size else np.zeros(len(self.zeiten), bool)


class Messdaten:
    """Tages-ZIPs einer Station; hält die zuletzt gelesenen Tage (volles Spektrum) im Speicher."""

    def __init__(self, ordner: Path, station: int, tage_im_speicher: int = 4):
        self.ordner, self.station, self.max_tage = Path(ordner), station, tage_im_speicher
        self._speicher: OrderedDict = OrderedDict()

    def zip(self, tag: dt.date) -> Path:
        return self.ordner / f"{self.station}_{tag.isoformat()}.zip"

    def _tag(self, tag: dt.date, art: str) -> Spektren | None:
        schluessel = (tag, art)
        if schluessel in self._speicher:
            self._speicher.move_to_end(schluessel)
            return self._speicher[schluessel]
        pfad = self.zip(tag)
        sp = None
        if pfad.exists():
            sp = lese_tageszip(pfad, art)
            sp.werte_dbuvm = sp.werte_dbuvm.astype(np.float32)
        self._speicher[schluessel] = sp
        while len(self._speicher) > 2 * self.max_tage:
            self._speicher.popitem(last=False)
        return sp

    def raster_min(self, tage: list[dt.date]) -> int:
        for t in tage:
            sp = self._tag(t, "RMS")
            if sp is not None and len(sp.zeiten_utc) > 1:
                return sp.raster_minuten()
        return 10

    def ausschnitt(self, von: dt.datetime, bis: dt.datetime, lo_hz: float, hi_hz: float, peak: bool = True) -> Ausschnitt:
        tage = sorted(tage_der_fenster([(von, bis)]))
        r = self.raster_min(tage)
        start = von.replace(minute=(von.minute // r) * r, second=0, microsecond=0)
        zeiten = []
        t = start
        while t < bis:
            zeiten.append(t)
            t += dt.timedelta(minutes=r)
        spalte = {z: i for i, z in enumerate(zeiten)}

        def fuellen(art: str):
            f = werte = breite = None
            for tag in tage:
                sp = self._tag(tag, art)
                if sp is None:
                    continue
                m = (sp.frequenzen_hz >= lo_hz) & (sp.frequenzen_hz <= hi_hz)
                if f is None:
                    f, breite = sp.frequenzen_hz[m], sp.bin_breite_hz
                    werte = np.full((int(m.sum()), len(zeiten)), np.nan, np.float32)
                elif int(m.sum()) != f.size:
                    continue                                       # andere Frequenzachse: Tag nicht mischen
                for j, z in enumerate(sp.zeiten_utc):
                    if z in spalte:
                        werte[:, spalte[z]] = sp.werte_dbuvm[m, j]
            if f is None:
                return np.zeros(0), np.full((0, len(zeiten)), np.nan, np.float32), None
            return f, werte, breite
        f, rms, breite = fuellen("RMS")
        a = Ausschnitt(zeiten, r, f, rms, breite or 305.17)
        if peak:
            a.peak_f_hz, a.peak, a.peak_bin_breite_hz = fuellen("Peak")
        return a


def aktiv(zeiten: list[dt.datetime], spans: list[tuple[dt.datetime, dt.datetime]]) -> np.ndarray:
    """Spalten, deren Messzeitpunkt in einem Zeitbereich [a, b) liegt."""
    return np.array([any(a <= t < b for a, b in spans) for t in zeiten], bool)


# ---------- Datenstand ----------

def pruefe_eingaben(p: Protokoll, daten: Messdaten, tage: set[dt.date], sha=None) -> list[dict]:
    """Tages-ZIPs der benötigten Tage gegen die SHA-256 im Protokoll prüfen.
    Ergebnis je Datei: datei, status (gleich / abweichend / fehlt / neu / unbekannt), sha256_protokoll, sha256_jetzt."""
    from ..bericht_id import sha256
    sha = sha or sha256
    erwartet = {e["datei"]: e.get("sha256") for e in p.eingaben}
    out = []
    for tag in sorted(tage):
        for pfad in (daten.zip(tag), ergaenzung_pfad(daten.zip(tag))):
            soll = erwartet.get(pfad.name)
            if not pfad.exists():
                if soll is not None or pfad == daten.zip(tag):
                    out.append({"datei": pfad.name, "status": "fehlt", "sha256_protokoll": soll, "sha256_jetzt": None})
                continue
            ist = sha(str(pfad))
            status = "neu" if pfad.name not in erwartet else "unbekannt" if not soll else "gleich" if soll == ist else "abweichend"
            out.append({"datei": pfad.name, "status": status, "sha256_protokoll": soll, "sha256_jetzt": ist})
    return out


def tage_der_fenster(fenster: list[tuple[dt.datetime, dt.datetime]]) -> set[dt.date]:
    out = set()
    for a, b in fenster:
        t = a.date()
        while t <= (b - dt.timedelta(microseconds=1)).date():
            out.add(t)
            t += dt.timedelta(days=1)
    return out


def runden_khz(x: float) -> str:
    """Frequenz lesbar: unter 1 MHz in kHz, sonst in MHz (deutsches Dezimalkomma)."""
    if x < 1e6:
        return f"{x / 1e3:.1f} kHz".replace(".", ",")
    stellen = 4 if x < 10e6 else 3
    return f"{x / 1e6:.{stellen}f} MHz".replace(".", ",")
