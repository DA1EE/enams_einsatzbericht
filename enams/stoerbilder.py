"""Störbilder: Störer-Merkmale, die vermutlich dieselbe Ursache haben, zu einer Gruppe zusammenfassen (Architektur 7k).

Verfahren (deterministisch, ohne KI):
1. Je Störer-Merkmal (Art „stoerer“ im Wissenskatalog, ab 0.2.0 ohne Merkmale mit Kennzahl relevant = False, z. B.
   Rasterstörer außerhalb der Amateurfunkbänder, ab 0.3.0 auch ohne Merkmale mit eigenstaendig = False, die nur einen
   schon gemeldeten Störer beschreiben, z. B. Dauerträger auf den Linien eines Kamms) eine Aktivitätsreihe auf den vorhandenen Messzeitpunkten:
   1 = Messzeitpunkt liegt in einem Zeitbereich des Merkmals, sonst 0. Zeitpunkte ohne Messung zählen nicht, ab 0.4.0
   auch nicht die, über die der Helfer nichts aussagt (Kennzahl nicht_ausgewertet, z. B. Tage mit weniger als der Hälfte
   der Messungen beim Helfer kanten): Dort gilt das Merkmal weder als aktiv noch als ruhig.
2. Paarweise Korrelation dieser Reihen (Pearson; bei 0/1-Reihen der Phi-Koeffizient) über die Messzeitpunkte, über die
   beide Helfer etwas aussagen.
3. Gruppierung mit vollständiger Verknüpfung (complete linkage): Merkmale bilden nur dann ein gemeinsames Störbild,
   wenn JEDES Paar darin mindestens die Schwelle interference_patterns.correlation_min erreicht. Ketten (A ähnlich B,
   B ähnlich C, A aber nicht C) werden so nicht zusammengefasst.
   Merkmale, deren Reihe sich nicht ändert (an allen Messzeitpunkten aktiv oder an keinem), haben keine bestimmte
   Korrelation; eine Kopplung lässt sich zeitlich nicht nachweisen.
4. Wiederkehr (abschaltbar mit interference_patterns.recurrence): Viele Helfer melden jedes Auftreten als eigenes Merkmal, etwa
   den abendlichen Breitbandstörer in 80 m an jedem Tag. Zwei Merkmale gelten als Wiederholung, wenn sie dieselbe
   Kategorie haben und ihre Frequenzbereiche sich überwiegend decken (Schnitt / Vereinigung mindestens
   interference_patterns.frequency_overlap_min). Kämme müssen ab 0.5.0 außerdem denselben Linienabstand haben
   (_gleicher_kamm): Sie sind breit, über den Frequenzbereich allein passte fast jeder zu jedem. Die Gruppen aus Schritt 3,
   die eine Wiederholung verbindet, werden zusammengeführt (transitiv). Merkmale ohne Frequenzbereich werden so nicht
   verbunden. Merkmale ohne Partner bilden ein Störbild mit nur einem Merkmal.
   Haben Kämme verschiedener Störbilder den gleichen, doppelten oder halben Abstand, kann es dieselbe Quelle sein, etwa
   wenn in einem Band nur jede zweite Linie sichtbar ist. Das ist nur ein Hinweis (Stoerbild.verwandt); als Regel für die
   Verbindung ergäbe es Ketten aus fremden Kämmen.
5. Kennzeichnung mit Großbuchstaben A … Z, AA, AB …, chronologisch nach erstem Auftreten (Merkmalsnummern sind
   ebenfalls chronologisch, daher hat Störbild A das Merkmal mit der kleinsten Nummer).

6. Farbe: die Farbe der Hauptkategorie aus dem Wissenskatalog (Kategorie mit den meisten Merkmalen im Störbild,
   bei Gleichstand die des ersten Merkmals); dieselbe Farbe in Tabellen und Diagrammen.
7. Priorität in dB·h (bewerte): Dauer × Erhöhung. Dauer = aktive Messzeitpunkte des Störbilds × Messraster.
   Erhöhung = Median über die aktiven Messzeitpunkte der Pegelerhöhung gegenüber der Ruhe: je Frequenzbereich eines
   aktiven Merkmals Rauschboden (Median über die Bins) minus Ruhepegel desselben Bereichs, bei mehreren Bereichen
   der größte Wert. Ruhepegel aus vergleichbaren Messungen ohne aktives Merkmal des Störbilds (Ruhemessungen):
   bevorzugt die innerhalb ±2 h (vor dem Einschalten, nach dem Ausschalten), sonst dieselbe Uhrzeit an anderen Tagen
   (siehe _ruhepegel). Hat weniger als die Hälfte der aktiven Messzeitpunkte einen Ruhepegel, bleiben Erhöhung und
   Priorität offen; fehlen dafür die Ruhemessungen und nicht die Pegel, ist das Störbild dauernd oder lange aktiv
   (lange_aktiv). Bis 0.3.0 galt ersatzweise der Median aller Ruhemessungen: Bei fast immer aktiven Störern verglich
   das verschiedene Tageszeiten, und wenige Ruhemessungen ergaben die höchste Priorität.
   Ab 0.6.0 gibt es auch keine Priorität, wenn die Erhöhung unter ERHOEHUNG_MESSBAR_DB liegt. So viel misst das Verfahren
   auch für Zeiten, die nichts mit dem Störbild zu tun haben; bei langer Dauer ergäbe das hohe Prioritäten aus Zufall.
8. Höhe in dB (hoehe, ab 0.4.0): Maß für Störbilder ohne Priorität, weil sie dauernd oder lange aktiv sind. Sie braucht
   keine Ruhemessungen, denn sie vergleicht mit dem Rauschen auf den Nachbarfrequenzen: mittlere Höhe der Linien über
   dem Rauschboden, bei Kanten die Stufe im Rauschboden. Je aktivem Messzeitpunkt zählt das höchste Merkmal, für das
   Störbild der Median. Sie ist keine Erhöhung des Bandpegels und geht nicht in die Priorität ein.
9. Sammelzeile (ab 0.5.0): Störbilder nur aus Kämmen ohne messbare Erhöhung. Es sind so viele, dass der Bericht sie
   zusammenfasst; die Diagramme zeigen sie unter einem gemeinsamen Kennzeichen (fuer_diagramme).

Ein Störbild ist eine Hypothese (gleiche Ursache), keine bestätigte Störquelle.
Versionsregel wie bei den Analyse-Helfern (tools/versions_pruefung.py prüft VERSION).
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np
from .merkmale import Merkmal, ohne_urteil

VERSION = "0.6.0"
KORRELATION_MIN = 0.8                      # Default für interference_patterns.correlation_min
FREQUENZ_UEBERDECKUNG_MIN = 0.5            # Default für interference_patterns.frequency_overlap_min
KAMM = "RASTERSTOERER"
ABSTAND_TOLERANZ = 0.03                    # Default für interference_patterns.comb_spacing_tolerance (lässt eine Drift zu)
ABSTAND_HINWEIS_TOLERANZ = 0.002           # gleicher, doppelter, halber Abstand: darüber treffen sich Kämme meist zufällig
ABSTAND_HINWEIS = {"gleich": (1, "gleicher Abstand wie"), "doppelt": (2, "doppelter Abstand von"),        # Vielfaches, Text
                   "halb": (0.5, "halber Abstand von")}
RUHE_MIN_JE_UHRZEIT = 2                    # Ruhemessungen zur selben Uhrzeit für den Ruhepegel je Uhrzeit
RUHE_UMGEBUNG = np.timedelta64(2, "h")     # Ruhemessungen vor dem Einschalten und nach dem Ausschalten …
RUHE_MIN_UMGEBUNG = 3                      # … mindestens so viele, sonst Ruhepegel je Uhrzeit
VERGLEICHBAR_MIN = 0.5                     # Anteil der aktiven Messungen mit Ruhepegel; darunter bleibt die Priorität offen
ERHOEHUNG_MESSBAR_DB = 1.0                 # 93 bis 95 % der Werte für zufällig verschobene Zeiten liegen darunter
SAMMELKENNUNG = "Σ"                        # Kämme der Sammelzeile in den Diagrammen
LINIENHOEHE = {"RASTERSTOERER": "anhebung_db", "OBERWELLEN_TAKTFREQUENZ": "anhebung_db",       # Kennzahl mit der Höhe der Linien
               "SCHMALBANDIGER_DAUERTRAEGER": "hub_db"}                                        # (des Merkmals oder je Linie)
FARBE_OHNE_KATALOG = "#283593"


@dataclass
class Stoerbild:
    kennung: str                           # A, B, … Z, AA, AB …
    merkmale: list[Merkmal]                # nach Nummer sortiert
    korrelation_min: float | None = None   # kleinste Korrelation in den gleichzeitigen Gruppen (None: keine)
    gleichzeitig: list[list[int]] = field(default_factory=list)    # Gruppen aus Schritt 3 mit mehr als einem Merkmal
    wiederkehrend: list[dict] = field(default_factory=list)        # je Kategorie: Merkmale, Tage (Schritt 4)
    verwandt: dict[str, list[str]] = field(default_factory=dict)   # Hinweis: Schlüssel aus ABSTAND_HINWEIS -> Störbilder
    aktive_messungen: int = 0              # Messzeitpunkte, an denen mindestens ein Merkmal aktiv ist
    hauptkategorie: str = ""
    farbe: str = FARBE_OHNE_KATALOG
    dauer_h: float | None = None           # aus bewerte()
    aktiv_prozent: int | None = None       # Anteil der gültigen Messungen, in denen das Störbild aktiv ist
    erhoehung_db: float | None = None      # ≥ 0; ohne messbaren Anstieg 0
    erhoehung_roh_db: float | None = None  # gemessen, auch negativ (Protokoll)
    vergleichbar_prozent: int | None = None   # Anteil der aktiven Messungen, zu denen es vergleichbare Ruhemessungen gibt
    lange_aktiv: bool = False              # … bei weniger als der Hälfte: Störbild dauernd oder viele Stunden aktiv
    prioritaet_dbh: float | None = None    # None: lange_aktiv, ohne_messbare_erhoehung oder ohne Pegel (z. B. ohne Frequenzbereich)
    hoehe_db: float | None = None          # None: weder Linien noch Kanten
    sammelzeile: bool = False              # nur Kämme, ohne messbare Erhöhung (Schritt 9)
    kennzahlen: dict = field(default_factory=dict)

    @property
    def nummern(self) -> list[int]:
        return [f.nr for f in self.merkmale]

    @property
    def ohne_messbare_erhoehung(self) -> bool:
        """The elevation is known, but the method measures as much by chance (step 7)."""
        return self.erhoehung_db is not None and self.erhoehung_db < ERHOEHUNG_MESSBAR_DB

    @property
    def spans(self) -> list[tuple[dt.datetime, dt.datetime]]:
        """Vereinigung der Zeitbereiche aller Merkmale (überlappende und aneinanderstoßende Bereiche verbunden)."""
        out: list[list[dt.datetime]] = []
        for a, b in sorted(s for f in self.merkmale for s in f.spans):
            if out and a <= out[-1][1]:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return [(a, b) for a, b in out]


def schriftfarbe(farbe: str) -> str:
    """Schwarz oder Weiß, je nachdem, was auf der Hintergrundfarbe den höheren Kontrast hat (WCAG)."""
    def kanal(x):
        x = int(x, 16) / 255
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = (kanal(farbe[i:i + 2]) for i in (1, 3, 5))
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#000000" if (y + 0.05) / 0.05 > 1.05 / (y + 0.05) else "#ffffff"


def kennung(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA, 28 -> AB (wie Tabellenspalten)."""
    if n < 1:
        raise ValueError("Störbilder werden ab 1 gezählt")
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def ist_stoerer(f: Merkmal, katalog: dict) -> bool:
    """Merkmal einer Störer-Kategorie, das nicht als irrelevant gekennzeichnet ist (Kennzahl relevant = False, z. B.
    ein Rasterstörer außerhalb der Amateurfunkbänder) und nicht nur einen schon gemeldeten Störer beschreibt (Kennzahl
    eigenstaendig = False, z. B. Dauerträger, die Linien eines Kamms sind)."""
    k = katalog.get(f.kategorie)
    return (k is not None and k.art == "stoerer" and f.kennzahlen.get("relevant", True) is not False
            and f.kennzahlen.get("eigenstaendig", True) is not False)


def aktivitaet(merkmale: list[Merkmal], zeiten: list[dt.datetime]) -> np.ndarray:
    """Matrix Merkmale × Messzeitpunkte (bool): Messzeitpunkt t liegt in einem Zeitbereich [a, b) des Merkmals."""
    return _in_bereichen([f.spans for f in merkmale], zeiten)


def beurteilt(merkmale: list[Merkmal], zeiten: list[dt.datetime]) -> np.ndarray:
    """Matrix findings × measurement times (bool): the helper judged at this time whether the finding is present."""
    return ~_in_bereichen([ohne_urteil(f) for f in merkmale], zeiten)


def _in_bereichen(bereiche: list[list[tuple[dt.datetime, dt.datetime]]], zeiten: list[dt.datetime]) -> np.ndarray:
    z = np.array(sorted(_naiv(t) for t in zeiten), dtype="datetime64[us]")
    x = np.zeros((len(bereiche), z.size), bool)
    for i, eigene in enumerate(bereiche):
        for a, b in eigene:
            lo = np.searchsorted(z, np.datetime64(_naiv(a), "us"), side="left")
            hi = np.searchsorted(z, np.datetime64(_naiv(b), "us"), side="left")
            x[i, lo:hi] = True
    return x


def _naiv(t: dt.datetime) -> dt.datetime:
    """UTC ohne Zeitzonenangabe (numpy datetime64 kennt keine Zeitzonen)."""
    return t.astimezone(dt.timezone.utc).replace(tzinfo=None) if t.tzinfo else t


def korrelation(x: np.ndarray, beurteilt: np.ndarray | None = None) -> np.ndarray:
    """Paarweise Pearson-Korrelation der 0/1-Reihen in den Zeilen, je Paar nur über die Spalten, die für beide beurteilt sind
    (None = alle); nicht bestimmbar (Reihe ohne Änderung) = NaN, Diagonale 1."""
    b = np.ones(x.shape) if beurteilt is None else beurteilt.astype(float)
    v = x * b
    n, aktiv, beide = b @ b.T, v @ b.T, v @ v.T          # je Paar: Zeitpunkte, aktive der ersten Reihe, in beiden aktive
    varianz = aktiv * (n - aktiv)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (n * beide - aktiv * aktiv.T) / np.sqrt(varianz * varianz.T)          # 0/0 = NaN, wenn eine Reihe konstant ist
    np.fill_diagonal(r, 1.0)
    return r


def _gruppen(r: np.ndarray, schwelle: float) -> list[list[int]]:
    """Vollständige Verknüpfung: Gruppen, in denen jedes Paar r >= schwelle hat."""
    n = r.shape[0]
    if n <= 1:
        return [[i] for i in range(n)]
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    d = 1.0 - np.where(np.isnan(r), -1.0, r)               # nicht bestimmbar wie völlig gegenläufig: nie gemeinsam
    d = np.clip((d + d.T) / 2, 0.0, 2.0)
    np.fill_diagonal(d, 0.0)
    marke = fcluster(linkage(squareform(d, checks=False), method="complete"), t=1.0 - schwelle + 1e-9,
                     criterion="distance")
    gruppen: dict[int, list[int]] = {}
    for i, g in enumerate(marke):
        gruppen.setdefault(int(g), []).append(i)
    return list(gruppen.values())


def frequenzen_mhz(f: Merkmal) -> list[tuple[float, float]] | None:
    """Frequenzbereiche eines Merkmals in MHz (Kennzahl bereiche vor von_mhz/bis_mhz); None = ohne Frequenzbezug."""
    if f.kennzahlen.get("bereiche"):
        return [(b["von_mhz"], b["bis_mhz"]) for b in f.kennzahlen["bereiche"]]
    a, b = f.kennzahlen.get("von_mhz"), f.kennzahlen.get("bis_mhz")
    return None if a is None or b is None else [(a, b)]


def _laenge(bereiche: list[tuple[float, float]]) -> float:
    summe, ende = 0.0, None
    for a, b in sorted(bereiche):
        if ende is None or a > ende:
            summe += b - a
            ende = b
        elif b > ende:
            summe += b - ende
            ende = b
    return summe


def ueberdeckung(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Schnitt / Vereinigung zweier Frequenzbereichsmengen (1 = gleich, 0 = getrennt)."""
    vereinigung = _laenge(a + b)
    if vereinigung <= 0:
        return 1.0 if sorted(a) == sorted(b) else 0.0
    schnitt = _laenge(a) + _laenge(b) - vereinigung
    return max(0.0, schnitt) / vereinigung


def _gleicher_kamm(f: Merkmal, g: Merkmal, toleranz: float) -> bool:
    """Same line spacing within the tolerance, which allows for drift. A known source (key figure quelle, found by the position of
    the lines) has a crystal clock and does not drift: if only one of the two combs fits it, the other is a different comb."""
    a, b = (x.kennzahlen.get("abstand_khz") for x in (f, g))
    quelle, andere = ((x.kennzahlen.get("quelle") or {}).get("name") for x in (f, g))
    return bool(a and b) and max(a, b) / min(a, b) - 1 <= toleranz and quelle == andere


def wiederholung(f: Merkmal, g: Merkmal, min_ueberdeckung: float = FREQUENZ_UEBERDECKUNG_MIN,
                 abstand_toleranz: float = ABSTAND_TOLERANZ) -> bool:
    """Gleiche Kategorie und überwiegend gleicher Frequenzbereich, bei Kämmen auch gleicher Abstand: vermutlich dieselbe
    Quelle, erneut aufgetreten."""
    if f.kategorie != g.kategorie or f.kategorie == KAMM and not _gleicher_kamm(f, g, abstand_toleranz):
        return False
    a, b = frequenzen_mhz(f), frequenzen_mhz(g)
    return a is not None and b is not None and ueberdeckung(a, b) >= min_ueberdeckung


def abstaende(sb: Stoerbild) -> list[float]:
    """Linienabstände der Kämme eines Störbilds in kHz."""
    return [f.kennzahlen["abstand_khz"] for f in sb.merkmale if f.kategorie == KAMM and f.kennzahlen.get("abstand_khz")]


def _verwandte_kaemme(stoerbilder: list[Stoerbild]) -> None:
    """Fills Stoerbild.verwandt: other patterns with a comb of the same, double or half spacing."""
    for sb in stoerbilder:
        for name, (vielfaches, _) in ABSTAND_HINWEIS.items():
            andere = [x.kennung for x in stoerbilder if x is not sb and any(
                abs(a / (vielfaches * b) - 1) <= ABSTAND_HINWEIS_TOLERANZ for a in abstaende(sb) for b in abstaende(x))]
            if andere:
                sb.verwandt[name] = andere


def _z(x: float, stellen: int = 2) -> str:
    return f"{x:.{stellen}f}".replace(".", ",")


def bilde(merkmale: list[Merkmal], katalog: dict, vorhanden: set[dt.datetime] | list[dt.datetime],
          cfg: dict | None = None) -> list[Stoerbild]:
    """Störbilder aus den Störer-Merkmalen eines Berichts. Die Merkmale müssen nummeriert sein."""
    c = (cfg or {}).get("interference_patterns") or {}
    schwelle = float(c.get("correlation_min", KORRELATION_MIN))
    mit_wiederkehr = bool(c.get("recurrence", True))
    grenzen = (float(c.get("frequency_overlap_min", FREQUENZ_UEBERDECKUNG_MIN)),
               float(c.get("comb_spacing_tolerance", ABSTAND_TOLERANZ)))
    stoerer = sorted((f for f in merkmale if ist_stoerer(f, katalog)), key=lambda f: f.nr)
    if not stoerer:
        return []
    x = aktivitaet(stoerer, list(vorhanden))
    r = korrelation(x, beurteilt(stoerer, list(vorhanden)))
    gleichzeitig = [sorted(g) for g in _gruppen(r, schwelle)]          # Indizes; Reihenfolge = Nummern

    # Schritt 4: Gruppen über Wiederholungen verbinden (Union-Find über die Gruppen)
    gruppe_von = {i: k for k, g in enumerate(gleichzeitig) for i in g}
    eltern = list(range(len(gleichzeitig)))

    def wurzel(k):
        while eltern[k] != k:
            eltern[k] = eltern[eltern[k]]
            k = eltern[k]
        return k
    verbunden: set[int] = set()
    if mit_wiederkehr:
        for i in range(len(stoerer)):
            for j in range(i + 1, len(stoerer)):
                if wiederholung(stoerer[i], stoerer[j], *grenzen):
                    verbunden |= {i, j}
                    a, b = wurzel(gruppe_von[i]), wurzel(gruppe_von[j])
                    if a != b:
                        eltern[max(a, b)] = min(a, b)
    zusammen: dict[int, list[list[int]]] = {}
    for k, g in enumerate(gleichzeitig):
        zusammen.setdefault(wurzel(k), []).append(g)
    bilder = sorted(zusammen.values(), key=lambda gs: min(i for g in gs for i in g))   # chronologisch

    out = []
    for n, teile in enumerate(bilder, start=1):
        alle = sorted(i for g in teile for i in g)
        mehrere = [g for g in teile if len(g) > 1]
        r_min = [min(r[i, j] for k, i in enumerate(g) for j in g[k + 1:]) for g in mehrere]
        wieder = {}
        for i in alle:
            if i in verbunden and any(wiederholung(stoerer[i], stoerer[j], *grenzen) for j in alle if j != i):
                wieder.setdefault(stoerer[i].kategorie, []).append(i)
        zahl: dict[str, int] = {}
        for i in alle:
            zahl[stoerer[i].kategorie] = zahl.get(stoerer[i].kategorie, 0) + 1
        haupt = max(zahl, key=lambda k: (zahl[k], -min(stoerer[i].nr for i in alle if stoerer[i].kategorie == k)))
        farbe = getattr(katalog.get(haupt), "farbe", "") or FARBE_OHNE_KATALOG
        sb = Stoerbild(kennung(n), [stoerer[i] for i in alle], hauptkategorie=haupt, farbe=farbe,
                       korrelation_min=round(float(min(r_min)), 3) if r_min else None,
                       gleichzeitig=[[stoerer[i].nr for i in g] for g in mehrere],
                       wiederkehrend=[{"kategorie": kat, "merkmale": [stoerer[i].nr for i in idx],
                                       "tage": len({a.date() for i in idx for a, _ in stoerer[i].spans})}
                                      for kat, idx in wieder.items()],
                       aktive_messungen=int(x[alle].any(axis=0).sum()))
        sb.kennzahlen = {"merkmale": sb.nummern, "hauptkategorie": haupt, "farbe": farbe,
                         "korrelation_min": sb.korrelation_min, "gleichzeitig": sb.gleichzeitig,
                         "wiederkehrend": sb.wiederkehrend, "verwandt": sb.verwandt, "aktive_messungen": sb.aktive_messungen}
        out.append(sb)
    _verwandte_kaemme(out)
    return out


def _ruhepegel(reihe: dict, ruhe: list[dt.datetime]):
    """Ruhepegel zu einem Messzeitpunkt t, in dieser Reihenfolge: Median der Ruhemessungen innerhalb ±RUHE_UMGEBUNG
    um t (mindestens RUHE_MIN_UMGEBUNG; vor dem Einschalten und nach dem Ausschalten), Median der Ruhemessungen zur
    selben Uhrzeit an anderen Tagen (mindestens RUHE_MIN_JE_UHRZEIT). None, wenn es beides nicht gibt: Messungen zu
    anderen Uhrzeiten sind kein Vergleich, der Rauschboden ändert sich im Lauf des Tages auch ohne Störer."""
    werte = sorted((t, reihe[t]) for t in ruhe if t in reihe and np.isfinite(reihe[t]))
    zeiten = np.array([_naiv(t) for t, _ in werte], dtype="datetime64[us]")
    w = np.array([x for _, x in werte])
    je_uhrzeit: dict[tuple[int, int], list[float]] = {}
    for t, x in werte:
        je_uhrzeit.setdefault((t.hour, t.minute), []).append(x)
    median = {k: float(np.median(v)) for k, v in je_uhrzeit.items() if len(v) >= RUHE_MIN_JE_UHRZEIT}

    def basis(t: dt.datetime) -> float | None:
        mitte = np.datetime64(_naiv(t), "us")
        i0, i1 = np.searchsorted(zeiten, [mitte - RUHE_UMGEBUNG, mitte + RUHE_UMGEBUNG], side="left")
        if i1 - i0 >= RUHE_MIN_UMGEBUNG:
            return float(np.median(w[i0:i1]))
        return median.get((t.hour, t.minute))
    return basis


def hoehe(f: Merkmal) -> float | None:
    """How far a finding stands out from the noise on the frequencies beside it: median height of its lines over the noise
    floor, for edges and notches in the noise floor the median step. None for findings without either."""
    kz, name = f.kennzahlen, LINIENHOEHE.get(f.kategorie)
    werte = [x[name] for x in kz.get("linien", [kz])] if name else \
        [abs(x["db"]) for x in kz.get("kanten", [])] + [x["tiefe_db"] for x in kz.get("notches", [])]
    return float(np.median(werte)) if werte else None


def _hoehe(merkmale: list[Merkmal], x: np.ndarray) -> float | None:
    """Median over the active measurements (x: findings × measurements) of the largest height among the active findings, so
    that a finding present for a short time does not stand for the whole pattern."""
    hoehen = np.array([np.nan if (h := hoehe(f)) is None else h for f in merkmale])
    mit = ~np.isnan(hoehen)
    je_messung = np.where(x[mit], hoehen[mit, None], 0).max(axis=0, initial=0)
    je_messung = je_messung[je_messung > 0]
    return round(float(np.median(je_messung)), 1) if je_messung.size else None


def bewerte(stoerbilder: list[Stoerbild], pegel, zeiten, raster_min: int) -> None:
    """Dauer, Erhöhung und Priorität (dB·h), Höhe und Sammelzeile je Störbild. pegel(lo_mhz, hi_mhz) liefert {Messzeitpunkt:
    Pegel in dB(µV/m)} (Rauschboden des Frequenzbereichs) oder None, wenn der Bereich nicht in den Daten liegt. zeiten:
    gültige Messzeitpunkte (ohne die ungültigen aus Merkmalen mit Schweregrad fehler). Eine negative Erhöhung (kein
    messbarer Anstieg) zählt als 0."""
    z = sorted(zeiten)
    for sb in stoerbilder:
        x = aktivitaet(sb.merkmale, z)
        aktiv = x.any(axis=0)
        ruhe = [t for t, r in zip(z, ~aktiv & beurteilt(sb.merkmale, z).all(axis=0)) if r]
        erhoehung: dict[dt.datetime, float] = {}
        for f, akt in zip(sb.merkmale, x):
            for lo, hi in frequenzen_mhz(f) or []:
                reihe = pegel(lo, hi) or {}
                basis = _ruhepegel(reihe, ruhe)
                for t, a in zip(z, akt):
                    if a and t in reihe and np.isfinite(reihe[t]) and (b := basis(t)) is not None:
                        erhoehung[t] = max(erhoehung.get(t, -np.inf), reihe[t] - b)
        anzahl, mindestens = int(aktiv.sum()), VERGLEICHBAR_MIN * aktiv.sum()
        ruhe_zu = _ruhepegel(dict.fromkeys(ruhe, 0.0), ruhe)            # nur ob es Ruhemessungen gibt, ohne Pegel
        vergleichbar = sum(ruhe_zu(t) is not None for t, a in zip(z, aktiv) if a)
        sb.dauer_h = round(anzahl * raster_min / 60, 2)
        sb.aktiv_prozent = round(100 * anzahl / len(z)) if z else None
        sb.vergleichbar_prozent = round(100 * vergleichbar / anzahl) if anzahl else None
        sb.lange_aktiv = bool(vergleichbar < mindestens)
        sb.erhoehung_roh_db = round(float(np.median(list(erhoehung.values()))), 1) \
            if erhoehung and len(erhoehung) >= mindestens else None
        sb.erhoehung_db = None if sb.erhoehung_roh_db is None else max(0.0, sb.erhoehung_roh_db)
        sb.prioritaet_dbh = None if sb.erhoehung_db is None or sb.ohne_messbare_erhoehung else round(sb.dauer_h * sb.erhoehung_db)
        sb.hoehe_db = _hoehe(sb.merkmale, x)
        sb.sammelzeile = sb.ohne_messbare_erhoehung and all(f.kategorie == KAMM for f in sb.merkmale)
        sb.kennzahlen.update({name: getattr(sb, name) for name in (
            "dauer_h", "aktiv_prozent", "vergleichbar_prozent", "lange_aktiv", "erhoehung_db", "erhoehung_roh_db",
            "prioritaet_dbh", "hoehe_db", "sammelzeile")})


def abstand_hinweise(sb: Stoerbild) -> list[str]:
    """Kämme anderer Störbilder mit gleichem, doppeltem oder halbem Abstand, z. B. „doppelter Abstand von K, M“."""
    return [f"{ABSTAND_HINWEIS[name][1]} {', '.join(andere)}" for name, andere in sb.verwandt.items()]


def begruendung(sb: Stoerbild, titel=lambda kategorie: kategorie) -> list[str]:
    """Lesbare Grundlage eines Störbilds für den Bericht."""
    out = []
    if len(sb.gleichzeitig) == 1:
        out.append(f"gleichzeitig: Merkmale {', '.join(map(str, sb.gleichzeitig[0]))} (r ≥ {_z(sb.korrelation_min)})")
    elif sb.gleichzeitig:
        out.append(f"gleichzeitig: {len(sb.gleichzeitig)} Gruppen (r ≥ {_z(sb.korrelation_min)})")
    for w in sb.wiederkehrend:
        out.append(f"wiederkehrend: {titel(w['kategorie'])}, {len(w['merkmale'])} Merkmale an {w['tage']} "
                   f"{'Tag' if w['tage'] == 1 else 'Tagen'}")
    return (out or ["unabhängig"]) + abstand_hinweise(sb)


def zuordnung(stoerbilder: list[Stoerbild]) -> dict[int, str]:
    """Merkmalsnummer -> Kennung des Störbilds."""
    return {f.nr: sb.kennung for sb in stoerbilder for f in sb.merkmale}


def fuer_diagramme(merkmale: list[Merkmal], stoerbilder: list[Stoerbild]) -> list[Merkmal | Stoerbild]:
    """Was die Diagramme kennzeichnen: Störbilder statt ihrer Störer-Merkmale, alle übrigen Merkmale mit Nummer. Die Kämme der
    Sammelzeile teilen sich ein Kennzeichen; einzeln wären es in einem Band bis zu zwölf, die das Diagramm verdecken."""
    in_stoerbild = {id(f) for sb in stoerbilder for f in sb.merkmale}
    out = [f for f in merkmale if id(f) not in in_stoerbild] + [sb for sb in stoerbilder if not sb.sammelzeile]
    if kaemme := [sb for sb in stoerbilder if sb.sammelzeile]:
        out.append(Stoerbild(SAMMELKENNUNG, [f for sb in kaemme for f in sb.merkmale], farbe=kaemme[0].farbe, sammelzeile=True))
    return out
