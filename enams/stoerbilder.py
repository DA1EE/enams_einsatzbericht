"""Störbilder: Störer-Merkmale, die vermutlich dieselbe Ursache haben, zu einer Gruppe zusammenfassen (Architektur 7k).

Verfahren (deterministisch, ohne KI):
0. Doppelmeldungen (verknuepfe_doppelmeldungen, ab 0.7.0): Zwei Helfer können denselben Störer melden, jeder mit einer anderen
   Frage, etwa aenderung die Schaltzeiten je Band und breitband die Form über den ganzen Messbereich. Die zweite Meldung
   verweist auf die erste (Feld doppelmeldung_zu), gehört zu deren Störbild und zählt nicht als eigenes Störer-Merkmal.
   Welche Kategorie auf welche verweist, steht in DOPPELMELDUNG. Bedingungen:
   a) Breitband-Ereignis, Breitbandimpuls oder tägliches Zeitfenster zu einem geschalteten Breitbandstörer: gemeinsamer
      Frequenzbereich, und mindestens die Hälfte der Zeitbereiche deckt sich mit einem des anderen Merkmals zu mindestens
      duplicate_overlap_min (Schnitt / Vereinigung). Das Maß ist niedrig, weil jeder Helfer Beginn und Ende anders
      bestimmt; zufällig verschobene Zeiten erreichen es selten.
      Ein Zeitfenster nennt jeden aktiven Tag dieselben Stunden, auch wenn der Störer früher aus war. Wo es sich mit einem
      geschalteten Störer deckt, gelten im Störbild dessen gemessene Zeiten (Stoerbild.zeitbereiche). Sonst fehlten
      Ruhemessungen, und dem wichtigsten Störbild bliebe die Priorität oft offen.
   b) Linien im Langwellenbereich zu einem Kamm: Die Grundfrequenz stimmt auf related_spacing_tolerance mit dessen Abstand
      überein, und beide sind zeitweise gleichzeitig aktiv. Mehr ist nicht verlangt: Der Kamm ist oft nur in einem kleinen Teil
      der Zeit stark genug.
1. Je Störer-Merkmal (Art „stoerer“ im Wissenskatalog, ab 0.2.0 ohne Merkmale mit relevant = False, z. B.
   Rasterstörer außerhalb der Amateurfunkbänder, ab 0.3.0 auch ohne Merkmale mit eigenstaendig = False, die nur einen
   schon gemeldeten Störer beschreiben, z. B. Dauerträger auf den Linien eines Kamms) eine Aktivitätsreihe auf den vorhandenen Messzeitpunkten:
   1 = Messzeitpunkt liegt in einem Zeitbereich des Merkmals, sonst 0. Zeitpunkte ohne Messung zählen nicht, ab 0.4.0
   auch nicht die, über die der Helfer nichts aussagt (Feld nicht_ausgewertet, z. B. Tage mit weniger als der Hälfte
   der Messungen beim Helfer kanten): Dort gilt das Merkmal weder als aktiv noch als ruhig. Zeiten, in denen ein Kamm nur
   an der Höhe seiner Linien zu sehen ist (Feld nicht_erkannt, ab 0.8.1), zählen hier und in Schritt 7 als nicht aktiv.
   Aktiv wären schwache Kämme sonst durchgehend. Ihr Ruhepegel käme dann von anderen Tagen, und jede fremde Änderung des
   Rauschbodens zwischen den Tagen ergäbe eine hohe Priorität.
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
   Ab 0.7.0 kommen auch Doppelmeldungen aus Schritt 0 in das Störbild der ersten Meldung (unabhängig von recurrence).
   Ab 0.9.0 bilden die fernen breitbandigen Aussendungen (FERN) aller Bänder zusammen ein eigenes Störbild, unabhängig von
   Korrelation und recurrence: Sie wechseln Band und Frequenz, und mit einem örtlichen Störer haben sie nichts zu tun.
   Kämme mit doppeltem oder halbem Abstand werden nicht verbunden, auch wenn es dieselbe Quelle sein kann (etwa wenn in
   einem Band nur jede zweite Linie sichtbar ist): Es ergäbe Ketten aus fremden Kämmen.
5. Kennzeichnung mit Großbuchstaben A … Z, AA, AB …, chronologisch nach erstem Auftreten; ab 0.8.0 zuerst die Störbilder,
   die im Bericht stehen (Schritt 9), damit dessen Buchstaben keine Lücken haben, danach die übrigen.
6. Farbe: die Farbe der Hauptkategorie aus dem Wissenskatalog (Kategorie mit den meisten Merkmalen im Störbild, bei
   Gleichstand die des ersten Merkmals; Doppelmeldungen zählen für die Kategorie der ersten Meldung); dieselbe Farbe in
   Tabellen und Diagrammen.
7. Priorität in dB·h (bewerte): Dauer × Erhöhung. Dauer = aktive Messzeitpunkte des Störbilds × Messraster.
   Erhöhung = Median über die aktiven Messzeitpunkte der Pegelerhöhung gegenüber der Ruhe: je Frequenzbereich eines
   aktiven Merkmals Rauschboden (Median über die Bins) minus Ruhepegel desselben Bereichs, bei mehreren Bereichen
   der größte Wert. Ruhepegel aus vergleichbaren Messungen ohne aktives Merkmal des Störbilds (Ruhemessungen):
   bevorzugt die innerhalb ±2 h (vor dem Einschalten, nach dem Ausschalten), sonst dieselbe Uhrzeit an anderen Tagen
   (siehe _ruhepegel). Hat weniger als die Hälfte der aktiven Messzeitpunkte einen Ruhepegel, bleiben Erhöhung und
   Priorität offen; fehlen dafür die Ruhemessungen und nicht die Pegel, ist das Störbild dauernd oder lange aktiv
   (lange_aktiv). Bis 0.3.0 galt ersatzweise der Median aller Ruhemessungen: Bei fast immer aktiven Störern verglich
   das verschiedene Tageszeiten, und wenige Ruhemessungen ergaben die höchste Priorität.
   Ab 0.6.0 gibt es auch keine Priorität, wenn die Erhöhung unter measurable_db liegt. So viel misst das Verfahren
   auch für Zeiten, die nichts mit dem Störbild zu tun haben; bei langer Dauer ergäbe das hohe Prioritäten aus Zufall.
   Ferne Aussendungen haben nie eine (ab 0.9.0): Die Priorität ordnet, was sich vor Ort zu suchen lohnt.
8. Höhe in dB (hoehe, ab 0.4.0): Maß für Störbilder ohne Priorität, weil sie dauernd oder lange aktiv sind. Sie braucht
   keine Ruhemessungen, denn sie vergleicht mit dem Rauschen auf den Nachbarfrequenzen: mittlere Höhe der Linien über
   dem Rauschboden, bei Kanten die Stufe im Rauschboden, bei Rauschbuckeln und fernen Aussendungen deren Höhe. Je aktivem Messzeitpunkt zählt das höchste Merkmal, für das
   Störbild der Median. Sie ist keine Erhöhung des Bandpegels und geht nicht in die Priorität ein.
9. Schwelle für den Bericht (Stoerbild.im_bericht, ab 0.8.0): Ein Störbild steht nur dann im Bericht, wenn es eine Priorität hat,
   den Rauschboden also messbar anhebt, oder in mindestens report_min_active_fraction der gültigen Messungen aktiv ist. Das
   zweite erfasst Störbilder, deren Priorität offen bleibt, und schwache, die lange anhalten. Ferne Aussendungen stehen immer
   darin, als eine Zeile: Im Wasserfall fallen sie auf und sähen sonst wie ein übersehener Störer aus. Alle übrigen stehen nur im
   Protokoll, ebenso Merkmale von Störern und Nutzsignalen ohne Störbild (fuer_bericht).

Ein Störbild ist eine Hypothese (gleiche Ursache), keine bestätigte Störquelle.
Versionsregel wie bei den Analyse-Helfern (tools/versions_pruefung.py prüft VERSION).
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass, field
import numpy as np
from .konfig import abschnitt
from .merkmale import Merkmal
from .texte import beschreibung, doppelmeldung, kamm_abstand, merkmal_nummern
from .zeitreihen import vereinigen, z

VERSION = "0.9.0"
# Defaults of the configuration section interference_patterns
STANDARD = {"correlation_min": 0.8, "recurrence": True, "frequency_overlap_min": 0.5,
            "comb_spacing_tolerance": 0.03,        # gleicher Abstand zweier Kämme bei der Wiederkehr (lässt eine Drift zu)
            "related_spacing_tolerance": 0.002,    # Grundfrequenz der Linien = Abstand des Kamms: darüber meist zufällig
            "duplicate_overlap_min": 0.25,         # Zeitbereiche; Ereignisse mindestens 0,33, Tage der Zeitfenster ab 0,29 oder bis 0,24
            "duplicate_min_fraction": 0.5,         # Anteil der Zeitbereiche des Merkmals, die sich so decken
            "quiet_window_h": 2.0,                 # Ruhemessungen vor dem Einschalten und nach dem Ausschalten …
            "quiet_min_in_window": 3,              # … mindestens so viele, sonst Ruhepegel je Uhrzeit
            "quiet_min_same_time": 2,              # Ruhemessungen zur selben Uhrzeit für den Ruhepegel je Uhrzeit
            "comparable_min_fraction": 0.5,        # Anteil der aktiven Messungen mit Ruhepegel; darunter bleibt die Priorität offen
            "measurable_db": 1.0,                  # 93 bis 95 % der Werte für zufällig verschobene Zeiten liegen darunter
            "report_min_active_fraction": 0.15}    # ohne Priorität nur im Bericht, wenn so oft aktiv (Schritt 9)
KAMM, LINIEN, GESCHALTET = "RASTERSTOERER", "OBERWELLEN_TAKTFREQUENZ", "GESCHALTETER_BREITBANDSTOERER"
FERN = "BREITBANDIGE_AUSSENDUNG"           # source far away: one pattern for all bands, never a priority, always in the report
ZEITFENSTER = ("WIEDERKEHRENDER_STOERER", "DAEMMERUNGSSTOERER", "SOLAR_WECHSELRICHTER")            # jeden aktiven Tag dieselben Stunden
DOPPELMELDUNG = {**dict.fromkeys(("BREITBAND_EREIGNIS", "KURZER_BREITBANDIMPULS", *ZEITFENSTER), GESCHALTET),
                 LINIEN: KAMM}             # Kategorie der zweiten Meldung -> Kategorie der ersten
HOEHE = {KAMM: "anhebung_db", LINIEN: "anhebung_db",                                             # Kennzahl mit der Höhe (des Merkmals
         **dict.fromkeys(("SCHMALBANDIGER_DAUERTRAEGER", "RAUSCHBUCKEL", FERN), "hub_db")}       # oder je Linie)
FARBE_OHNE_KATALOG = "#283593"


def parameter(cfg: dict | None = None) -> dict:
    """Parameters of the method: STANDARD, overridden by the configuration section interference_patterns."""
    return abschnitt(cfg, "interference_patterns", STANDARD)


@dataclass
class Stoerbild:
    kennung: str                           # A, B, … Z, AA, AB …
    merkmale: list[Merkmal]                # nach Nummer sortiert
    korrelation_min: float | None = None   # kleinste Korrelation in den gleichzeitigen Gruppen (None: keine)
    gleichzeitig: list[list[int]] = field(default_factory=list)    # Gruppen aus Schritt 3 mit mehr als einem Merkmal
    wiederkehrend: list[dict] = field(default_factory=list)        # je Kategorie: Merkmale, Tage (Schritt 4)
    doppelt_gemeldet: list[int] = field(default_factory=list)      # Merkmale, die einen Störer des Störbilds noch einmal melden
    aktive_messungen: int = 0              # Messzeitpunkte, in denen das Störbild erkannt ist
    hauptkategorie: str = ""
    farbe: str = FARBE_OHNE_KATALOG
    dauer_h: float | None = None           # aus bewerte()
    aktiv_prozent: int | None = None       # Anteil der gültigen Messungen, in denen das Störbild aktiv ist
    erhoehung_db: float | None = None      # ≥ 0; ohne messbaren Anstieg 0
    erhoehung_roh_db: float | None = None  # gemessen, auch negativ (Protokoll)
    vergleichbar_prozent: int | None = None   # Anteil der aktiven Messungen, zu denen es vergleichbare Ruhemessungen gibt
    lange_aktiv: bool = False              # … bei weniger als der Hälfte: Störbild dauernd oder viele Stunden aktiv
    prioritaet_dbh: float | None = None    # None: fern, lange_aktiv, ohne_messbare_erhoehung oder ohne Pegel (z. B. ohne Frequenzbereich)
    hoehe_db: float | None = None          # None: weder Linien noch Kanten, Rauschbuckel oder ferne Aussendungen
    im_bericht: bool = False               # über der Schwelle (Schritt 9); sonst nur im Protokoll
    kennzahlen: dict = field(default_factory=dict)
    p: dict = field(default_factory=parameter, repr=False)         # Parameter des Verfahrens

    @property
    def nummern(self) -> list[int]:
        return [f.nr for f in self.merkmale]

    @property
    def fern(self) -> bool:
        """Distant emissions, no interferer at the location (step 4)."""
        return self.hauptkategorie == FERN

    @property
    def ohne_messbare_erhoehung(self) -> bool:
        """The elevation is known, but the method measures as much by chance (step 7)."""
        return self.erhoehung_db is not None and self.erhoehung_db < self.p["measurable_db"]

    def zeitbereiche(self, f: Merkmal) -> list[tuple[dt.datetime, dt.datetime]]:
        """Time ranges of one of the findings as they count for the pattern. A daily window that is a second report counts only on
        days without a matching switched finding; on the others the switching times measured there apply (step 0)."""
        if f.kategorie not in ZEITFENSTER or not ist_doppelmeldung(f):
            return f.spans
        erste = [g for g in self.merkmale if g.nr in f.doppelmeldung_zu]
        return [s for s in f.spans if not _deckungsgleich(s, erste, self.p["duplicate_overlap_min"])]

    @property
    def spans(self) -> list[tuple[dt.datetime, dt.datetime]]:
        """Vereinigung der Zeitbereiche aller Merkmale (überlappende und aneinanderstoßende Bereiche verbunden)."""
        return vereinigen(s for f in self.merkmale for s in self.zeitbereiche(f))

    def aktivitaet(self, zeiten: list[dt.datetime]) -> np.ndarray:
        """Like the function of the same name, with the time ranges as they count for the pattern."""
        return _erkannt([self.zeitbereiche(f) for f in self.merkmale], self.merkmale, zeiten)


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
    """Merkmal einer Störer-Kategorie, das nicht als irrelevant gekennzeichnet ist (relevant = False, z. B.
    ein Rasterstörer außerhalb der Amateurfunkbänder) und nicht nur einen schon gemeldeten Störer beschreibt
    (eigenstaendig = False, z. B. Dauerträger, die Linien eines Kamms sind)."""
    k = katalog.get(f.kategorie)
    return k is not None and k.art == "stoerer" and f.relevant is not False and f.eigenstaendig


def ist_doppelmeldung(f: Merkmal) -> bool:
    """Another helper has already reported the source of this finding (step 0); it does not count as a finding of its own."""
    return bool(f.doppelmeldung_zu)


def aktivitaet(merkmale: list[Merkmal], zeiten: list[dt.datetime]) -> np.ndarray:
    """Matrix Merkmale × Messzeitpunkte (bool): Messzeitpunkt t liegt in einem Zeitbereich [a, b) des Merkmals, und es ist dort erkannt."""
    return _erkannt([f.spans for f in merkmale], merkmale, zeiten)


def _anfaenge(f: Merkmal) -> list[dt.datetime]:
    """When the finding is recognised anew: at the beginning of its time ranges and after times without recognition."""
    return [a for a, _ in f.spans] + [b for _, b in f.nicht_erkannt]


def _erkannt(bereiche: list[list[tuple[dt.datetime, dt.datetime]]], merkmale: list[Merkmal], zeiten: list[dt.datetime]) -> np.ndarray:
    return _in_bereichen(bereiche, zeiten) & ~_in_bereichen([f.nicht_erkannt for f in merkmale], zeiten)


def beurteilt(merkmale: list[Merkmal], zeiten: list[dt.datetime]) -> np.ndarray:
    """Matrix findings × measurement times (bool): the helper judged at this time whether the finding is present."""
    return ~_in_bereichen([f.nicht_ausgewertet for f in merkmale], zeiten)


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


def _laenge(bereiche: list[tuple[float, float]]) -> float:
    return sum((b - a for a, b in vereinigen(bereiche)), 0.0)


def ueberdeckung(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Schnitt / Vereinigung zweier Mengen von Frequenz- oder Zeitbereichen (1 = gleich, 0 = getrennt)."""
    vereinigung = _laenge(a + b)
    if vereinigung <= 0:
        return 1.0 if sorted(a) == sorted(b) else 0.0
    schnitt = _laenge(a) + _laenge(b) - vereinigung
    return max(0.0, schnitt) / vereinigung


def linienabstand(f: Merkmal) -> float | None:
    """Spacing of a comb or base frequency of lines that switch together, in kHz; None if unknown and for other findings."""
    return f.kennzahlen.get({KAMM: "abstand_khz", LINIEN: "grundfrequenz_khz"}.get(f.kategorie))


def _deckungsgleich(span: tuple[dt.datetime, dt.datetime], merkmale: list[Merkmal], mindestens: float) -> list[Merkmal]:
    """The findings with a time range that largely matches span: common time / time covered by both at least mindestens."""
    def sekunden(s):
        return [(s[0].timestamp(), s[1].timestamp())]
    return [g for g in merkmale if any(ueberdeckung(sekunden(span), sekunden(s)) >= mindestens for s in g.spans)]


def _erste_meldungen(f: Merkmal, andere: list[Merkmal], p: dict) -> list[Merkmal]:
    """The findings among andere that report the source of f as well (step 0). There may be several: A source that switches
    differently in two bands, or on several days, is one event or one daily window but several switched findings."""
    if f.kategorie == LINIEN:
        def gleich(a, b):                                                          # so genau trifft es selten zufällig
            return bool(a and b) and abs(a / b - 1) <= p["related_spacing_tolerance"]
        return [g for g in andere if gleich(linienabstand(f), linienabstand(g))
                and any(a < d and c < b for a, b in f.spans for c, d in g.spans)]
    andere = [g for g in andere if ueberdeckung(f.frequenzbereiche() or [], g.frequenzbereiche() or []) > 0]
    je_zeitbereich = [_deckungsgleich(s, andere, p["duplicate_overlap_min"]) for s in f.spans]
    if sum(map(bool, je_zeitbereich)) < p["duplicate_min_fraction"] * len(je_zeitbereich):
        return []
    nummern = {g.nr for treffer in je_zeitbereich for g in treffer}
    return [g for g in andere if g.nr in nummern]


def verknuepfe_doppelmeldungen(merkmale: list[Merkmal], katalog: dict, cfg: dict | None = None) -> None:
    """Step 0: The second report refers to the first, in the field doppelmeldung_zu (numbers of the findings) and in its
    text. The findings have to be numbered and their time ranges final. Calling it again changes nothing."""
    p, stoerer = parameter(cfg), [f for f in merkmale if ist_stoerer(f, katalog)]
    for f in stoerer:
        if ist_doppelmeldung(f):
            continue
        erste = _erste_meldungen(f, [g for g in stoerer if g.kategorie == DOPPELMELDUNG.get(f.kategorie)], p)
        if not erste:
            continue
        f.doppelmeldung_zu = [g.nr for g in erste]
        was = f"Kamm mit {kamm_abstand(erste[0].kennzahlen)}" if f.kategorie == LINIEN else erste[0].typ
        verweis = beschreibung(doppelmeldung(f.doppelmeldung_zu, was))
        f.text += f"; {verweis['text']}"
        if f.gliederung:
            f.gliederung = [*f.gliederung, *verweis["gliederung"]]


def _gleicher_kamm(f: Merkmal, g: Merkmal, toleranz: float) -> bool:
    """Same line spacing within the tolerance, which allows for drift. A known source (key figure quelle, found by the position of
    the lines) has a crystal clock and does not drift: if only one of the two combs fits it, the other is a different comb."""
    a, b = (x.kennzahlen.get("abstand_khz") for x in (f, g))
    quelle, andere = ((x.kennzahlen.get("quelle") or {}).get("name") for x in (f, g))
    return bool(a and b) and max(a, b) / min(a, b) - 1 <= toleranz and quelle == andere


def wiederholung(f: Merkmal, g: Merkmal, p: dict) -> bool:
    """Gleiche Kategorie und überwiegend gleicher Frequenzbereich, bei Kämmen auch gleicher Abstand: vermutlich dieselbe
    Quelle, erneut aufgetreten."""
    if f.kategorie != g.kategorie or f.kategorie == KAMM and not _gleicher_kamm(f, g, p["comb_spacing_tolerance"]):
        return False
    a, b = f.frequenzbereiche(), g.frequenzbereiche()
    return a is not None and b is not None and ueberdeckung(a, b) >= p["frequency_overlap_min"]


def bilde(merkmale: list[Merkmal], katalog: dict, vorhanden: set[dt.datetime] | list[dt.datetime],
          cfg: dict | None = None) -> list[Stoerbild]:
    """Störbilder aus den Störer-Merkmalen eines Berichts. Die Merkmale müssen nummeriert sein."""
    p = parameter(cfg)
    stoerer = sorted((f for f in merkmale if ist_stoerer(f, katalog)), key=lambda f: f.nr)
    if not stoerer:
        return []
    x = aktivitaet(stoerer, list(vorhanden))
    r, fern = korrelation(x, beurteilt(stoerer, list(vorhanden))), [i for i, f in enumerate(stoerer) if f.kategorie == FERN]
    r[fern, :] = r[:, fern] = np.nan                                               # never with a local interferer
    gleichzeitig = [sorted(g) for g in _gruppen(r, p["correlation_min"])]          # Indizes; Reihenfolge = Nummern

    # Schritt 4: Gruppen über Wiederholungen und Doppelmeldungen verbinden (Union-Find über die Gruppen)
    gruppe_von = {i: k for k, g in enumerate(gleichzeitig) for i in g}
    eltern = list(range(len(gleichzeitig)))

    def wurzel(k):
        while eltern[k] != k:
            eltern[k] = eltern[eltern[k]]
            k = eltern[k]
        return k

    def verbinde(i, j):
        a, b = wurzel(gruppe_von[i]), wurzel(gruppe_von[j])
        eltern[max(a, b)] = min(a, b)
    index = {f.nr: i for i, f in enumerate(stoerer)}
    for i, f in enumerate(stoerer):
        for nr in f.doppelmeldung_zu:
            verbinde(i, index[nr])
    for i in fern:
        verbinde(fern[0], i)
    verbunden: set[int] = set()
    if p["recurrence"]:
        for i in range(len(stoerer)):
            for j in range(i + 1, len(stoerer)):
                if wiederholung(stoerer[i], stoerer[j], p):
                    verbunden |= {i, j}
                    verbinde(i, j)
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
            if i in verbunden and any(wiederholung(stoerer[i], stoerer[j], p) for j in alle if j != i):
                wieder.setdefault(stoerer[i].kategorie, []).append(i)
        doppelt = [i for i in alle if ist_doppelmeldung(stoerer[i])]
        je_kategorie: dict[str, list[int]] = {}
        for i in alle:
            kat = stoerer[i].kategorie
            je_kategorie.setdefault(DOPPELMELDUNG[kat] if i in doppelt else kat, []).append(stoerer[i].nr)
        haupt = max(je_kategorie, key=lambda k: (len(je_kategorie[k]), -min(je_kategorie[k])))
        farbe = getattr(katalog.get(haupt), "farbe", "") or FARBE_OHNE_KATALOG
        sb = Stoerbild(kennung(n), [stoerer[i] for i in alle], hauptkategorie=haupt, farbe=farbe,
                       korrelation_min=round(float(min(r_min)), 3) if r_min else None,
                       gleichzeitig=[[stoerer[i].nr for i in g] for g in mehrere],
                       wiederkehrend=[{"kategorie": kat, "merkmale": [stoerer[i].nr for i in idx],
                                       "tage": len({t.date() for f in (stoerer[i] for i in idx) for t in _anfaenge(f)})}
                                      for kat, idx in wieder.items()],
                       doppelt_gemeldet=[stoerer[i].nr for i in doppelt], p=p)
        sb.aktive_messungen = int(sb.aktivitaet(list(vorhanden)).any(axis=0).sum())
        sb.kennzahlen = {"merkmale": sb.nummern, "hauptkategorie": haupt, "farbe": farbe,
                         "korrelation_min": sb.korrelation_min, "gleichzeitig": sb.gleichzeitig,
                         "wiederkehrend": sb.wiederkehrend, "doppelt_gemeldet": sb.doppelt_gemeldet,
                         "aktive_messungen": sb.aktive_messungen}
        out.append(sb)
    return out


def _ruhepegel(reihe: dict, ruhe: list[dt.datetime], p: dict):
    """Ruhepegel zu einem Messzeitpunkt t, in dieser Reihenfolge: Median der Ruhemessungen innerhalb ±quiet_window_h
    um t (mindestens quiet_min_in_window; vor dem Einschalten und nach dem Ausschalten), Median der Ruhemessungen zur
    selben Uhrzeit an anderen Tagen (mindestens quiet_min_same_time). None, wenn es beides nicht gibt: Messungen zu
    anderen Uhrzeiten sind kein Vergleich, der Rauschboden ändert sich im Lauf des Tages auch ohne Störer."""
    werte = sorted((t, reihe[t]) for t in ruhe if t in reihe and np.isfinite(reihe[t]))
    zeiten = np.array([_naiv(t) for t, _ in werte], dtype="datetime64[us]")
    w = np.array([x for _, x in werte])
    je_uhrzeit: dict[tuple[int, int], list[float]] = {}
    for t, x in werte:
        je_uhrzeit.setdefault((t.hour, t.minute), []).append(x)
    median = {k: float(np.median(v)) for k, v in je_uhrzeit.items() if len(v) >= p["quiet_min_same_time"]}
    umgebung = np.timedelta64(dt.timedelta(hours=p["quiet_window_h"]))

    def basis(t: dt.datetime) -> float | None:
        mitte = np.datetime64(_naiv(t), "us")
        i0, i1 = np.searchsorted(zeiten, [mitte - umgebung, mitte + umgebung], side="left")
        if i1 - i0 >= p["quiet_min_in_window"]:
            return float(np.median(w[i0:i1]))
        return median.get((t.hour, t.minute))
    return basis


def hoehe(f: Merkmal) -> float | None:
    """How far a finding stands out from the noise on the frequencies beside it: median height of its lines over the noise
    floor, for edges and notches in the noise floor the median step, for humps and distant emissions their height. None for
    findings without any of them."""
    kz, name = f.kennzahlen, HOEHE.get(f.kategorie)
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
    """Dauer, Erhöhung und Priorität (dB·h) und Höhe je Störbild. pegel(lo_mhz, hi_mhz) liefert {Messzeitpunkt: Pegel in
    dB(µV/m)} (Rauschboden des Frequenzbereichs) oder None, wenn der Bereich nicht in den Daten liegt. zeiten: gültige
    Messzeitpunkte (ohne die ungültigen aus Merkmalen mit Schweregrad fehler). Eine negative Erhöhung (kein messbarer
    Anstieg) zählt als 0.
    Danach steht fest, welche Störbilder in den Bericht kommen (Schritt 9): Die Liste wird entsprechend umsortiert und neu
    gekennzeichnet (Schritt 5)."""
    z = sorted(zeiten)
    for sb in stoerbilder:
        x = sb.aktivitaet(z)
        aktiv = x.any(axis=0)
        ruhe = [t for t, r in zip(z, ~aktiv & beurteilt(sb.merkmale, z).all(axis=0)) if r]
        erhoehung: dict[dt.datetime, float] = {}
        for f, akt in zip(sb.merkmale, x):
            for lo, hi in (f.frequenzbereiche() or []) if not sb.fern else []:
                reihe = pegel(lo, hi) or {}
                basis = _ruhepegel(reihe, ruhe, sb.p)
                for t, a in zip(z, akt):
                    if a and t in reihe and np.isfinite(reihe[t]) and (b := basis(t)) is not None:
                        erhoehung[t] = max(erhoehung.get(t, -np.inf), reihe[t] - b)
        anzahl, mindestens = int(aktiv.sum()), sb.p["comparable_min_fraction"] * aktiv.sum()
        ruhe_zu = _ruhepegel(dict.fromkeys(ruhe, 0.0), ruhe, sb.p)            # nur ob es Ruhemessungen gibt, ohne Pegel
        vergleichbar = sum(ruhe_zu(t) is not None for t, a in zip(z, aktiv) if a)
        sb.dauer_h = round(anzahl * raster_min / 60, 2)
        sb.aktiv_prozent = round(100 * anzahl / len(z)) if z else None
        sb.vergleichbar_prozent = round(100 * vergleichbar / anzahl) if anzahl else None
        sb.lange_aktiv = bool(vergleichbar < mindestens) and not sb.fern
        sb.erhoehung_roh_db = round(float(np.median(list(erhoehung.values()))), 1) \
            if erhoehung and len(erhoehung) >= mindestens else None
        sb.erhoehung_db = None if sb.erhoehung_roh_db is None else max(0.0, sb.erhoehung_roh_db)
        sb.prioritaet_dbh = None if sb.erhoehung_db is None or sb.ohne_messbare_erhoehung else round(sb.dauer_h * sb.erhoehung_db)
        sb.hoehe_db = _hoehe(sb.merkmale, x)
        haeufig = bool(anzahl) and anzahl >= sb.p["report_min_active_fraction"] * len(z)      # ungerundet, anders als aktiv_prozent
        sb.im_bericht = sb.prioritaet_dbh is not None or haeufig or sb.fern
        sb.kennzahlen.update({name: getattr(sb, name) for name in (
            "dauer_h", "aktiv_prozent", "vergleichbar_prozent", "lange_aktiv", "erhoehung_db", "erhoehung_roh_db",
            "prioritaet_dbh", "hoehe_db", "im_bericht")})
    stoerbilder.sort(key=lambda sb: not sb.im_bericht)                       # stabil: in beiden Teilen bleibt es chronologisch
    for n, sb in enumerate(stoerbilder, start=1):
        sb.kennung = kennung(n)


def begruendung(sb: Stoerbild, titel=lambda kategorie: kategorie) -> list[str]:
    """Lesbare Grundlage eines Störbilds für den Bericht."""
    if sb.fern:
        return ["ferne Aussendungen auf allen Bändern zusammen"]
    out = []
    if len(sb.gleichzeitig) == 1:
        out.append(f"gleichzeitig: {merkmal_nummern(sb.gleichzeitig[0])} (r ≥ {z(sb.korrelation_min, 2)})")
    elif sb.gleichzeitig:
        out.append(f"gleichzeitig: {len(sb.gleichzeitig)} Gruppen (r ≥ {z(sb.korrelation_min, 2)})")
    for w in sb.wiederkehrend:
        out.append(f"wiederkehrend: {titel(w['kategorie'])}, {len(w['merkmale'])} Merkmale an {w['tage']} "
                   f"{'Tag' if w['tage'] == 1 else 'Tagen'}")
    if sb.doppelt_gemeldet:
        out.append(f"doppelt gemeldet: {merkmal_nummern(sb.doppelt_gemeldet)}")
    return out or ["unabhängig"]


def zuordnung(stoerbilder: list[Stoerbild]) -> dict[int, str]:
    """Merkmalsnummer -> Kennung des Störbilds."""
    return {f.nr: sb.kennung for sb in stoerbilder for f in sb.merkmale}


def fuer_bericht(merkmale: list[Merkmal], stoerbilder: list[Stoerbild], katalog: dict) -> list[Merkmal]:
    """The findings the report shows (step 9): those of the patterns in the report, and all statements on data quality, device,
    reference, configuration and interventions. The findings of the other patterns, and interferers and wanted signals without
    a pattern (e.g. a grid outside the amateur bands, broadcast channels), are only in the protocol."""
    zu_sb = {f.nr: sb for sb in stoerbilder for f in sb.merkmale}

    def zeigen(f: Merkmal) -> bool:
        if sb := zu_sb.get(f.nr):
            return sb.im_bericht
        return getattr(katalog.get(f.kategorie), "art", "") not in ("stoerer", "nutzsignal")
    return [f for f in merkmale if zeigen(f)]


def fuer_diagramme(im_bericht: list[Merkmal], stoerbilder: list[Stoerbild]) -> list[Merkmal | Stoerbild]:
    """What the diagrams mark, from the findings of the report (fuer_bericht): its patterns instead of their findings, the
    others with their number."""
    in_stoerbild = zuordnung(stoerbilder)
    return [f for f in im_bericht if f.nr not in in_stoerbild] + [sb for sb in stoerbilder if sb.im_bericht]
