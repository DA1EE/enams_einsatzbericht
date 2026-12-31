"""Diagramme des Berichts (matplotlib, ohne Bildschirm). Rückgabe als PNG-Bytes; die Wochen-Spektren für das PDF
mit vektor=True als SVG (Linien als Vektoren, ab Programmversion 0.14.0).

- DCF77-Referenzsignal über den Berichtszeitraum (Architektur 7e)
- Planetarer Kp-Index des GFZ Potsdam je 3 Stunden (Messbedingungen, 7d)
- Wochenvergleich je Band: 7 Tages-Wasserfälle Mo–So in dB über Rural (7b)
- Wochen-Spektrendiagramm je Band: 00/06/12/18 UTC je Tag in einer Bandbreite (7c)
- Tages-Wasserfall über den gesamten Messbereich 66 kHz–31 MHz (7a, Anhang C)
- Tages-Wasserfall je Band: die Bänder des Berichts übereinander über einer gemeinsamen Zeitachse (Anhang C)
- Zeitverlauf der Störbild-Kategorien je Band über den Berichtszeitraum (7k)
Merkmale erscheinen als nummerierte Marker oben (über der Zeit bzw. über ihrem Frequenzbereich), Störer-Merkmale
zusammengefasst als Störbild mit Großbuchstaben (7k), Eingriffe als Kleinbuchstaben unten (7f, 7j). In den
Wochenvergleichen je Band stehen rechts als zweite Frequenzachse die Störbilder mit
Frequenzbezug, die am jeweiligen Tag aktiv sind: Striche an ihren sichtbaren Linien (Kamm, Dauerträger) und Kanten,
Klammern über Frequenzbereichen ohne einzelne Linien, je Störbild eine Spalte mit seinem Großbuchstaben.
Stunden mit unruhigem Erdmagnetfeld sind in den Wasserfällen an der Zeitachse hinterlegt, in den Farben des Kp-Diagramms.
Die Diagrammfunktionen erhalten dazu die Kennzeichen aus stoerbilder.fuer_diagramme(), also nur, was der Bericht zeigt.
"""
from __future__ import annotations
import datetime as dt, io, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                 # noqa: E402
import matplotlib.dates as mdates               # noqa: E402
import matplotlib.transforms as mtrans          # noqa: E402
import matplotlib.patheffects as patheffects    # noqa: E402
from matplotlib.patches import Patch            # noqa: E402
from ..diagramm_marker import ebenen, zusammenfassen   # noqa: E402
from ..linienhoehe import linienhoehen, sichtbar_ab    # noqa: E402
from ..merkmale import Merkmal                         # noqa: E402
from ..protokoll import schaltpaare                    # noqa: E402
from ..stoerbilder import Stoerbild, schriftfarbe      # noqa: E402
from ..modell import Spektren                          # noqa: E402
from ..quellen.csv_dateien import auf_tagesraster      # noqa: E402
from ..quellen.kp_index import INTERVALL_H, STURM_AB, UNRUHIG_AB       # noqa: E402
from ..referenz import KATEGORIEN_DB_UEBER_RURAL, db_ueber_rural, sonnenzeiten_utc  # noqa: E402
from ..spektrum import BANDBREITEN_BINS, db_ueber_rural_bandbreite  # noqa: E402
from ..zeitreihen import vereinigen, z, zeitbereiche   # noqa: E402
from .daten import Berichtsdaten, DCF_FENSTER_HZ                       # noqa: E402

UTC = dt.timezone.utc
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
SKALA = (-5, 40)                                  # feste Farbskala dB über Rural (7a/7b)
FARBE_FEHLER, FARBE_MARKER = "#c62828", "#424242"
FARBEN_BANDBREITE = {"1.52 kHz": "#1f77b4", "2.75 kHz": "#ff7f0e", "9.15 kHz": "#2ca02c"}
FARBEN_ZEITPUNKT = {"00:00": "#0d2b6b", "06:00": "#5fa8e8", "12:00": "#f28e1c", "18:00": "#7b3fa0"}
DPI = 150
SPALTEN = round(11 * DPI)                         # Pixelspalten der Diagrammbreite (11 Zoll) beim Ausdünnen der Linien


def skala_farbe(x: float | None) -> str:
    """Farbe eines Werts in dB über Rural auf der Farbskala der Wasserfalldiagramme (turbo, SKALA); "" ohne Wert."""
    if x is None or not np.isfinite(x):
        return ""
    t = (min(max(float(x), SKALA[0]), SKALA[1]) - SKALA[0]) / (SKALA[1] - SKALA[0])
    return matplotlib.colors.to_hex(matplotlib.colormaps["turbo"](t))


def skala_verlauf(stufen: int = 10) -> str:
    """CSS-Farbverlauf (links nach rechts) der Farbskala für die Legende."""
    werte = np.linspace(SKALA[0], SKALA[1], stufen + 1)
    return "linear-gradient(to right, " + ", ".join(skala_farbe(w) for w in werte) + ")"


def _png(fig) -> bytes:
    puffer = io.BytesIO()
    fig.savefig(puffer, format="png", dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    return puffer.getvalue()


def _svg(fig) -> bytes:
    """SVG mit Schrift als Pfaden (gleiches Schriftbild in Browser und PDF) und ohne Zeitstempel und zufällige
    Kennungen, damit gleiche Daten dieselbe Datei ergeben (Prüfsummen)."""
    puffer = io.BytesIO()
    with matplotlib.rc_context({"svg.fonttype": "path", "svg.hashsalt": "enams"}):
        fig.savefig(puffer, format="svg", dpi=DPI, bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)
    return puffer.getvalue()


def ausduennen(x: np.ndarray, y: np.ndarray, von: float, bis: float, spalten: int = SPALTEN) -> tuple[np.ndarray, np.ndarray]:
    """Linie für die Vektorgrafik ausdünnen: je Pixelspalte zwischen von und bis nur kleinster und größter Wert, in
    ihrer Reihenfolge. Das ergibt dasselbe Bild wie die Rastergrafik mit dieser Breite (Spitzen bleiben erhalten),
    mit weniger Punkten. Fehlende Werte (NaN) bleiben als Lücke erhalten. Bei höchstens zwei Werten je Spalte unverändert."""
    if x.size <= 2 * spalten or bis <= von:
        return x, y
    spalte = np.clip(((x - von) / (bis - von) * spalten).astype(int), 0, spalten - 1)
    grenzen = np.flatnonzero(np.diff(spalte)) + 1
    behalten = []
    for a, b in zip(np.r_[0, grenzen], np.r_[grenzen, x.size]):
        teil = y[a:b]
        luecke = np.isnan(teil)
        if luecke.all():
            behalten.append(a)
            continue
        idx = {a + int(np.nanargmin(teil)), a + int(np.nanargmax(teil))}
        if luecke.any():
            idx.add(a + int(np.argmax(luecke)))
        behalten.extend(sorted(idx))
    behalten = np.asarray(behalten)
    return x[behalten], y[behalten]


# ---------- Marker ----------

def betrifft(f: Merkmal, lo_hz: float, hi_hz: float) -> bool:
    """Merkmale mit Frequenzbereich (z. B. Raster, Breitbandstörer oder Eingriffe) gehören nur in Diagramme,
    die diesen Bereich zeigen; Merkmale ohne Frequenzbezug (Lücken, Gerätefehler) gehören in alle."""
    bereiche = f.frequenzbereiche_hz()
    return bereiche is None or any(a <= hi_hz and b >= lo_hz for a, b in bereiche)


def _marken(eintraege: list, lo_hz: float, hi_hz: float) -> list[tuple[str, list, list | None, str, str | None]]:
    """Kennzeichen für einen Frequenzausschnitt: (Text, Zeitbereiche, Frequenzbereiche in Hz oder None, Schwere,
    Farbe des Störbilds bzw. None bei einem Merkmal). Ein Störbild trägt nur die Zeit- und Frequenzbereiche seiner
    Merkmale, die den Ausschnitt betreffen, mit denselben Zeiten wie in der Störbild-Tabelle (Stoerbild.zeitbereiche).
    Merkmale ohne Frequenzbezug von einem Tag oder länger (z. B. Standort unbekannt) betreffen jede Messung und erhalten
    keine Klammer."""
    out = []
    for e in eintraege:
        ist_sb = isinstance(e, Stoerbild)
        teile = [f for f in (e.merkmale if ist_sb else [e]) if betrifft(f, lo_hz, hi_hz)]
        if not teile:
            continue
        bereiche = [f.frequenzbereiche_hz() for f in teile]
        spans = [s for f in teile for s in (e.zeitbereiche(f) if ist_sb else f.spans)]
        ohne_bezug = any(b is None for b in bereiche)
        if ohne_bezug and not ist_sb:
            spans = [(a, b) for a, b in spans if b - a < dt.timedelta(days=1)]
        out.append((e.kennung if ist_sb else str(e.nr), sorted(spans), None if ohne_bezug else [x for b in bereiche for x in b],
                    "fehler" if any(f.schwere == "fehler" for f in teile) else teile[0].schwere,
                    e.farbe if ist_sb else None))
    return out


def _stuecke(x0: float, x1: float, gestrichelt: list[tuple[float, float]]) -> list[tuple[float, float, object]]:
    """Pieces of a bracket over [x0, x1] with their line style: dashed within the given ranges (ascending, disjoint)."""
    out, x = [], x0
    for a, b in gestrichelt:
        if b > x and a < x1:
            out += [(x, a, "-")] if a > x else []
            out.append((max(a, x), min(b, x1), (0, (2, 2))))
            x = min(b, x1)
    return out + ([(x, x1, "-")] if x < x1 or not out else [])


def _zeichne_marker(ax, positionen: list, min_abstand: float, gestrichelt: list[tuple[float, float]] = ()):
    """positionen: (x-Mitte, (Text, x0, x1, Linienfarbe, Kennfarbe, Schwere)); Klammer über [x0, x1] mit Kennzeichen,
    überlappende untereinander, Störbilder oben. Merkmale: Zahl im Kreis (rot bei fehler, sonst grau); Störbilder:
    Großbuchstabe im abgerundeten Quadrat in der Farbe ihrer Kategorie (7k), bei fehler mit rotem Rand. Klammern mit
    Kontur, damit sie auf dem Wasserfall sichtbar bleiben. gestrichelt: Bereiche der x-Achse ohne Auswertung (eigener
    Funkbetrieb)."""
    trans = mtrans.blended_transform_factory(ax.transData, ax.transAxes)
    gestaffelt = ebenen(sorted(positionen, key=lambda m: m[1][4] is None), min_abstand, klammer=lambda m: m[1:3])
    abstand = min(0.13, 0.8 / (1 + max((e for _, e, _ in gestaffelt), default=0)))            # so that all levels fit
    for x, ebene, (text, x0, x1, linie, kennfarbe, schwere) in gestaffelt:
        y = 0.93 - abstand * ebene
        ist_sb = kennfarbe is not None
        box = kennfarbe if ist_sb else (FARBE_FEHLER if schwere == "fehler" else FARBE_MARKER)
        schrift = schriftfarbe(box)
        kontur = "#000000" if schrift == "#000000" else "#ffffff"
        kontur = [patheffects.withStroke(linewidth=2.2, foreground=kontur, alpha=0.7)] if ist_sb else None
        for a, b, stil in [(x0, x0, "-"), (x1, x1, "-"), *_stuecke(x0, x1, gestrichelt)]:            # both ends, then the line
            ax.plot([a, b], [y - 0.04 if a == b else y, y], transform=trans, color=linie, lw=1, ls=stil, clip_on=False, path_effects=kontur)
        ax.text(x, y, text, transform=trans, ha="center", va="center", fontsize=6.5, color=schrift, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3" if ist_sb else "circle,pad=0.25", fc=box,
                          ec=FARBE_FEHLER if ist_sb and schwere == "fehler" else "none", lw=1.5),
                clip_on=False, zorder=5)


def _linienfarbe(schwere: str, kennfarbe: str | None) -> str:
    return kennfarbe or (FARBE_FEHLER if schwere == "fehler" else FARBE_MARKER)


def _ausschnitt(spans: list, von: dt.datetime, bis: dt.datetime, nach_x) -> list[tuple[float, float]]:
    """The parts of the time ranges within [von, bis) on the x axis."""
    return [(nach_x(max(a, von)), nach_x(min(b, bis))) for a, b in spans if a < bis and b > von]


def _marker_merkmale(ax, eintraege: list, von: dt.datetime, bis: dt.datetime, nach_x, min_abstand: float,
                     frequenz: tuple[float, float], sperren: list = ()):
    """Marker für Merkmale (Nummer) und Störbilder (Großbuchstabe), deren Zeitbereiche [von, bis) berühren; in Sperrzeiten
    mit eigenem Funkbetrieb gestrichelt."""
    positionen = []
    for text, spans, _, schwere, kennfarbe in _marken(eintraege, *frequenz):
        for x0, x1 in zusammenfassen(_ausschnitt(spans, von, bis, nach_x), min_abstand):
            positionen.append(((x0 + x1) / 2, (text, x0, x1, _linienfarbe(schwere, kennfarbe), kennfarbe, schwere)))
    _zeichne_marker(ax, positionen, min_abstand, vereinigen(_ausschnitt([(s.von, s.bis) for s in sperren], von, bis, nach_x)))


def _marker_frequenz(ax, eintraege: list, zeitpunkte: list[dt.datetime], lo_hz: float, hi_hz: float):
    """Marker in Spektren (x = Frequenz in MHz): Merkmale und Störbilder, die zu einem der gezeigten Zeitpunkte aktiv
    sind, über ihrem Frequenzbereich im Band; ohne Frequenzbezug über das ganze Band. Die Klammer hat die Farbe des
    Zeitpunkts, wenn nur zu einem der gezeigten Zeitpunkte aktiv, sonst die Markerfarbe; das Kennzeichen eines
    Störbilds behält immer die Farbe seiner Kategorie."""
    positionen = []
    for text, spans, bereiche, schwere, kennfarbe in _marken(eintraege, lo_hz, hi_hz):
        aktiv = [t for t in zeitpunkte for a, b in spans if a <= t < b]
        if not aktiv:
            continue
        linie = FARBE_FEHLER if schwere == "fehler" else (
            FARBEN_ZEITPUNKT.get(f"{aktiv[0]:%H:%M}", FARBE_MARKER) if len(set(aktiv)) == 1 else _linienfarbe(schwere, kennfarbe))
        teile = [(max(a, lo_hz) / 1e6, min(b, hi_hz) / 1e6) for a, b in (bereiche or [(lo_hz, hi_hz)]) if a <= hi_hz and b >= lo_hz]
        for x0, x1 in zusammenfassen(teile, 0.0):
            positionen.append(((x0 + x1) / 2, (text, x0, x1, linie, kennfarbe, schwere)))
    _zeichne_marker(ax, positionen, (hi_hz - lo_hz) / 1e6 * 0.035)


FUNK_SCHRAFFUR = "#555555"                       # Sperrzeiten mit eigenem Funkbetrieb: graue Schraffur über den Daten


def _marker_funkbetrieb(ax, sperren: list, von: dt.datetime, bis: dt.datetime, nach_x):
    """Sperrzeiten mit eigenem Funkbetrieb (protokoll.Sperrzeit) schraffiert über die ganze Höhe; die Messdaten
    darunter bleiben sichtbar, werden aber nicht ausgewertet."""
    for x0, x1 in _ausschnitt([(s.von, s.bis) for s in sperren], von, bis, nach_x):
        ax.axvspan(x0, x1, facecolor="none", edgecolor=FUNK_SCHRAFFUR, hatch="////", lw=0, alpha=0.55, zorder=3)


def _marker_eingriffe(ax, eingriffe: list, von: dt.datetime, bis: dt.datetime, nach_x, sperren: list = ()):
    _marker_funkbetrieb(ax, sperren, von, bis, nach_x)
    trans = mtrans.blended_transform_factory(ax.transData, ax.transAxes)
    for e in eingriffe:
        a, b = e.beginn_utc, e.ende_utc or e.beginn_utc
        if a >= bis or b < von:
            continue
        x0, x1 = nach_x(max(a, von)), nach_x(min(b, bis))
        if x1 > x0:
            ax.axvspan(x0, x1, color="#ffe082", alpha=0.25, lw=0)
        else:
            ax.axvline(x0, color="#8d6e00", lw=0.8)
        ax.text(x0, 0.16, e.buchstabe, transform=trans, ha="center", va="bottom", fontsize=6.5, fontweight="bold",
                bbox=dict(boxstyle="square,pad=0.2", fc="white", ec="#8d6e00"), zorder=5)
    # zusammengehörige Schaltvorgänge eines Geräts am selben UTC-Tag (protokoll.schaltpaare): dünne gestrichelte Linie
    # auf Höhe der Buchstaben, hinter den Kästchen; nur wenn beide Vorgänge im gezeigten Zeitraum liegen
    mitte = mtrans.offset_copy(trans, fig=ax.figure, y=3.6, units="points")    # Mitte der Kästchen über y = 0,16
    for a, b in schaltpaare(eingriffe):
        if von <= a.beginn_utc < bis and von <= b.beginn_utc < bis:
            ax.plot([nach_x(a.beginn_utc), nach_x(b.beginn_utc)], [0.16, 0.16], transform=mitte, color="#8d6e00", lw=0.6,
                    ls=(0, (3, 2)), zorder=4)


# ---------- Störbilder rechts an der Frequenzachse ----------

RECHTS_SPALTE = 0.034                             # Breite einer Störbild-Spalte rechts der Achse (Anteil der Achsenbreite)
STRICHE_MAX = 8                                   # Striche je Störbild und Teildiagramm: die höchsten Linien, die übrigen als Zahl


def frequenzlinien(f: Merkmal, tag: dt.date) -> list[float] | None:
    """Einzelne Linien eines Merkmals in Hz: beobachtete Kammlinien (linien_mhz, bei einem wandernden Kamm die des Tages aus je_tag),
    Dauerträger (frequenz_khz) oder Kanten (kanten mit mhz). None = keine einzelnen Linien bekannt (dann zählt der Frequenzbereich)."""
    kz = f.kennzahlen
    if kz.get("linien_mhz"):
        return [x * 1e6 for x in kz["linien_mhz"]]
    if (am_tag := (kz.get("je_tag") or {}).get(tag.isoformat())) and "linien_mhz" in am_tag:
        return [x * 1e6 for x in am_tag["linien_mhz"]]
    if kz.get("frequenz_khz") is not None:
        return [kz["frequenz_khz"] * 1e3]
    if isinstance(kz.get("kanten"), list) and kz["kanten"] and all(isinstance(x, dict) and "mhz" in x for x in kz["kanten"]):
        return [x["mhz"] * 1e6 for x in kz["kanten"]]
    return None


def _sichtbar(f: Merkmal, linien: list[float], sp: Spektren, gesperrt: set[dt.datetime]) -> dict[float, float]:
    """Those of the lines that are visible in the spectra of a day, with their height in dB: in the median over the measurements
    in which the finding is active, without own radio operation; the lines of a drifting comb are those of one hour. Edges are steps and
    no lines, they always count."""
    kz = f.kennzahlen
    if isinstance(kz.get("kanten"), list):
        return dict.fromkeys(linien, math.inf)
    aktiv = [j for j, t in enumerate(sp.zeiten_utc) if t not in gesperrt and any(a <= t < b for a, b in f.spans)]
    if aktiv and not kz.get("linien_mhz") and (am_tag := (kz.get("je_tag") or {}).get(sp.zeiten_utc[aktiv[0]].date().isoformat())):
        aktiv = [j for j in aktiv if sp.zeiten_utc[j].hour == am_tag["linien_stunde"]]
    if not linien or not aktiv:
        return {}
    breite = kz.get("breite_khz", 0.0)
    hoehen = linienhoehen(sp.frequenzen_hz, np.median(sp.werte_dbuvm[:, aktiv], axis=1, keepdims=True), np.array(linien), breite)[:, 0]
    return {x: float(h) for x, h in zip(linien, hoehen) if h >= sichtbar_ab(breite)}


def frequenz_marken(eintraege: list, lo_hz: float, hi_hz: float, von: dt.datetime, bis: dt.datetime, sp: Spektren,
                    gesperrt: set[dt.datetime] = frozenset()) -> list[dict]:
    """Störbilder mit Frequenzbezug im Ausschnitt [lo_hz, hi_hz], von denen ein Merkmal in [von, bis) aktiv ist:
    je Störbild Kennung, Farbe, Schwere, Linien in Hz (die höchsten sichtbaren der aktiven Merkmale, höchstens STRICHE_MAX),
    Zahl der weiteren sichtbaren Linien und Bereiche in Hz (Merkmale ohne einzelne Linien). sp: Spektren dieses Ausschnitts."""
    out = []
    for e in eintraege:
        if not isinstance(e, Stoerbild):
            continue
        linien, bereiche, fehler = {}, [], False
        for f in e.merkmale:
            fb = f.frequenzbereiche_hz()
            if fb is None or not betrifft(f, lo_hz, hi_hz) or not any(a < bis and b > von for a, b in f.spans):
                continue
            fehler |= f.schwere == "fehler"
            fl = frequenzlinien(f, von.date())
            if fl is None:
                bereiche += [(max(a, lo_hz), min(b, hi_hz)) for a, b in fb if a <= hi_hz and b >= lo_hz]
            else:
                linien |= _sichtbar(f, [x for x in fl if lo_hz <= x <= hi_hz], sp, gesperrt)
        if linien or bereiche:
            hoechste = sorted(linien, key=lambda x: -linien[x])[:STRICHE_MAX]
            out.append({"kennung": e.kennung, "farbe": e.farbe, "schwere": "fehler" if fehler else "warnung",
                        "linien": sorted(hoechste), "weitere": len(linien) - len(hoechste),
                        "bereiche": [tuple(b) for b in zusammenfassen(bereiche, 0.0)]})
    return out


def rechts_spalten(je_achse: list[list[dict]]) -> dict[str, int]:
    """Feste Spalte je Störbild für alle Teildiagramme einer Abbildung, in der Reihenfolge der Kennung (A, B, … AA)."""
    kennungen = {m["kennung"] for marken in je_achse for m in marken}
    return {k: i for i, k in enumerate(sorted(kennungen, key=lambda k: (len(k), k)))}


def _marker_rechts(ax, marken: list[dict], spalte: dict[str, int]):
    """Zweite Frequenzachse rechts: je Störbild eine Spalte (fest je Abbildung) mit kurzen Strichen an seinen Linien
    bzw. einer Klammer über seinen Bereichen, in der Farbe des Störbilds, daneben sein Großbuchstabe (bei fehler mit
    rotem Rand), darunter die Zahl der sichtbaren Linien ohne Strich."""
    trans = mtrans.blended_transform_factory(ax.transAxes, ax.transData)
    kontur = [patheffects.withStroke(linewidth=1.8, foreground="#ffffff", alpha=0.8)]
    for m in marken:
        x0 = 1.008 + spalte[m["kennung"]] * RECHTS_SPALTE
        farbe = m["farbe"] or FARBE_MARKER
        for y in m["linien"]:
            ax.plot([x0, x0 + 0.011], [y / 1e6] * 2, transform=trans, color=farbe, lw=0.9, clip_on=False,
                    solid_capstyle="butt", path_effects=kontur)
        for a, b in m["bereiche"]:
            ax.plot([x0 + 0.011, x0 + 0.004, x0 + 0.004, x0 + 0.011], [a / 1e6, a / 1e6, b / 1e6, b / 1e6], transform=trans,
                    color=farbe, lw=1.0, clip_on=False, path_effects=kontur)
        werte = m["linien"] + [x for b in m["bereiche"] for x in b]
        mitte = (min(werte) + max(werte)) / 2e6
        ax.text(x0 + 0.021, mitte, m["kennung"], transform=trans, ha="center", va="center",
                fontsize=6, fontweight="bold", color=schriftfarbe(farbe), clip_on=False, zorder=6,
                bbox=dict(boxstyle="round,pad=0.25", fc=farbe, ec=FARBE_FEHLER if m["schwere"] == "fehler" else "none", lw=1.2))
        if m["weitere"]:
            ax.annotate(f"+{m['weitere']}", (x0 + 0.021, mitte), xycoords=trans, xytext=(0, -7), textcoords="offset points",
                        ha="center", va="top", fontsize=5.5, annotation_clip=False)


# ---------- DCF77 ----------

def dcf77_kennzeichen(eintraege: list) -> list:
    """Antennenprüfung ohne Störbilder: nur Merkmale mit Nummer (Datenqualität, Gerät, Referenz); Eingriffe separat."""
    return [e for e in eintraege if not isinstance(e, Stoerbild)]


def dcf77(daten: Berichtsdaten, merkmale: list, cfg: dict) -> bytes:
    c = cfg["dcf77"]
    lo, hi = c["expected_dbuvm"] - c["tolerance_db"], c["expected_dbuvm"] + c["tolerance_db"]
    von = dt.datetime.combine(daten.tage[0], dt.time(), UTC)
    bis = von + dt.timedelta(days=len(daten.tage))
    raster = dt.timedelta(minutes=daten.raster_min)
    slots = [von + raster * i for i in range(int((bis - von) / raster))]
    df = daten.dcf.set_index("zeit").reindex(slots)           # Lücken bleiben NaN -> Linie unterbrochen
    x = mdates.date2num(slots)

    fig, ax = plt.subplots(figsize=(11, 3.6))
    ax.axhspan(0, lo, color="#ffcdd2", alpha=0.5, lw=0)
    ax.axhspan(lo, hi, color="#c8e6c9", alpha=0.7, lw=0)
    ax.axhspan(hi, 80, color="#ffcdd2", alpha=0.5, lw=0)
    for spalte, name in (("l152", "1.52 kHz"), ("l275", "2.75 kHz"), ("l915", "9.15 kHz")):
        ax.plot(x, df[spalte].to_numpy(float), lw=0.9, color=FARBEN_BANDBREITE[name], label=name.replace(".", ","))
    for t in daten.tage[1:]:
        ax.axvline(mdates.date2num(dt.datetime.combine(t, dt.time(), UTC)), color="#757575", lw=0.6, ls=":")
    ax.set_xlim(x[0], mdates.date2num(bis))
    ax.set_ylim(0, 80)
    ax.set_ylabel("Pegel in dB(µV/m)")
    ax.xaxis.set_major_locator(mdates.DayLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m."))
    if len(daten.tage) <= 7:
        ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=[6, 12, 18]))
    ax.grid(axis="y", color="white", lw=0.6)
    ax.legend(loc="lower left", fontsize=7, ncol=3, title="Bandbreite", title_fontsize=7, framealpha=0.9)
    ax.set_title(f"DCF77 (77,5 kHz), gültig {z(lo, 0)}–{z(hi, 0)} dB(µV/m), Zeit in UTC", fontsize=9)
    sperren = getattr(daten, "funkbetrieb", [])
    _marker_merkmale(ax, dcf77_kennzeichen(merkmale), von, bis, lambda t: mdates.date2num(t),
                     min_abstand=len(daten.tage) * 0.04, frequenz=DCF_FENSTER_HZ, sperren=sperren)
    _marker_eingriffe(ax, daten.eingriffe, von, bis, lambda t: mdates.date2num(t), sperren)
    return _png(fig)


# ---------- Kp-Index (GFZ Potsdam) ----------

FARBEN_KP = {"ruhig": "#66bb6a", "unruhig": "#ffa726", "sturm": "#e53935"}   # Kp < 4, 4 ≤ Kp < 5, Kp ≥ 5


def _kp_stufe(kp: float) -> str:
    return "sturm" if kp >= STURM_AB else "unruhig" if kp >= UNRUHIG_AB else "ruhig"


def _kp_stunden(ax, kp, tag: dt.date):
    """Hour labels (ticks at 0 … 24) of the hours with a disturbed geomagnetic field on a background in the colour of the Kp
    diagram; kp None = no data, labels unchanged."""
    stufen = {w["beginn"].hour + h: _kp_stufe(w["kp"]) for w in (kp.werte if kp else []) if w["beginn"].date() == tag
              for h in range(INTERVALL_H)}
    for stunde, text in zip(ax.get_xticks(), ax.get_xticklabels()):
        if (stufe := stufen.get(int(stunde), "ruhig")) != "ruhig":
            text.set(color=schriftfarbe(FARBEN_KP[stufe]), fontweight="bold", bbox=dict(boxstyle="square,pad=0.2", fc=FARBEN_KP[stufe], ec="none"))


def kp_index(kp, tage: list[dt.date]) -> bytes:
    """Planetarer Kp-Index je 3 Stunden als Balken über den Berichtszeitraum; Farbe nach Aktivität, Linie bei Kp 5 (Sturm)."""
    von = dt.datetime.combine(tage[0], dt.time(), UTC)
    bis = von + dt.timedelta(days=len(tage))
    werte = [w for w in kp.werte if von <= w["beginn"] < bis]
    breite = INTERVALL_H / 24
    fig, ax = plt.subplots(figsize=(11, 2.6))
    ax.bar([mdates.date2num(w["beginn"]) for w in werte], [w["kp"] for w in werte], width=breite * 0.9, align="edge",
           color=[FARBEN_KP[_kp_stufe(w["kp"])] for w in werte], edgecolor="none")
    ax.axhline(STURM_AB, color=FARBEN_KP["sturm"], lw=0.8, ls="--")
    ax.text(1.0, STURM_AB, " Sturm", transform=mtrans.blended_transform_factory(ax.transAxes, ax.transData),
            va="center", ha="left", fontsize=7, color=FARBEN_KP["sturm"])
    for t in tage[1:]:
        ax.axvline(mdates.date2num(dt.datetime.combine(t, dt.time(), UTC)), color="#757575", lw=0.6, ls=":")
    ax.set_xlim(mdates.date2num(von), mdates.date2num(bis))
    ax.set_ylim(0, 9)
    ax.set_yticks(range(0, 10))
    ax.set_ylabel("Kp")
    ax.xaxis.set_major_locator(mdates.DayLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m."))
    if len(tage) <= 7:
        ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=[6, 12, 18]))
    ax.grid(axis="y", color="#e0e0e0", lw=0.5)
    ax.set_axisbelow(True)
    ax.legend(handles=[Patch(color=FARBEN_KP["ruhig"], label="ruhig (Kp < 4)"),
                       Patch(color=FARBEN_KP["unruhig"], label="unruhig (Kp 4)"),
                       Patch(color=FARBEN_KP["sturm"], label="Sturm (Kp ≥ 5)")],
              loc="upper left", fontsize=7, ncol=3, framealpha=0.9)
    ax.set_title("Planetarer Kp-Index je 3 Stunden, Zeit in UTC – Daten: GFZ Potsdam, CC BY 4.0", fontsize=9)
    return _png(fig)


# ---------- Wochen ----------

def wochen(tage: list[dt.date]) -> list[list[dt.date]]:
    """Kalenderwochen (Mo–So), die den Zeitraum berühren; je Woche die 7 Tage."""
    montage = sorted({t - dt.timedelta(days=t.weekday()) for t in tage})
    return [[m + dt.timedelta(days=i) for i in range(7)] for m in montage]


def wochen_titel(woche: list[dt.date]) -> str:
    j, kw, _ = woche[0].isocalendar()
    return f"KW {kw:02d}/{j}"


def _stunden(tag: dt.date):
    start = dt.datetime.combine(tag, dt.time(), UTC)
    return lambda t: (t - start).total_seconds() / 3600


def wochenvergleich(daten: Berichtsdaten, band: str, woche: list[dt.date], merkmale: list, standort: dict, kp=None) -> bytes:
    lo, hi = daten.baender[band]
    sperren = getattr(daten, "funkbetrieb", [])
    fig, achsen = plt.subplots(7, 1, figsize=(11, 13), sharex=True, sharey=True)
    bild, rechts = None, []
    for ax, tag in zip(achsen, woche):
        ax.set_facecolor("#eeeeee")
        ax.set_ylabel(f"{WOCHENTAGE[tag.weekday()]} {tag:%d.%m.}", fontsize=8)
        start = dt.datetime.combine(tag, dt.time(), UTC)
        ende = start + dt.timedelta(days=1)
        marken = []
        sp = daten.rms.get(tag) if tag in daten.tage else None
        if sp is not None:
            sp = sp.band(lo, hi)
        if sp is None or sp.frequenzen_hz.size == 0 or not sp.zeiten_utc:
            ax.text(12, (lo + hi) / 2e6, "keine Daten", ha="center", va="center", fontsize=9, color="#616161")
        else:
            gitter, slots = auf_tagesraster(sp, tag, daten.raster_min)
            d = db_ueber_rural(gitter, sp.frequenzen_hz, sp.bin_breite_hz)
            x = np.arange(len(slots) + 1) * daten.raster_min / 60
            f = sp.frequenzen_hz / 1e6
            y = np.concatenate([f - sp.bin_breite_hz / 2e6, [f[-1] + sp.bin_breite_hz / 2e6]])
            bild = ax.pcolormesh(x, y, np.ma.masked_invalid(d), cmap="turbo", vmin=SKALA[0], vmax=SKALA[1], shading="flat",
                                 rasterized=True)
            auf, unter = sonnenzeiten_utc(tag, standort["lat"], standort["lon"])
            for t, zeichen in ((auf, "↑"), (unter, "↓")):
                if t is not None:
                    h = _stunden(tag)(t)
                    ax.axvline(h, color="white", lw=0.9, ls="--")
                    ax.text(h, 0.03, f"{zeichen} {t:%H:%M}", transform=mtrans.blended_transform_factory(ax.transData, ax.transAxes),
                            fontsize=6, color="white", ha="center", va="bottom",
                            bbox=dict(boxstyle="round,pad=0.15", fc="black", alpha=0.4, ec="none"))
            marken = frequenz_marken(merkmale, lo, hi, start, ende, sp, getattr(daten, "gesperrt", set()))
        _marker_merkmale(ax, merkmale, start, ende, _stunden(tag), min_abstand=0.9, frequenz=(lo, hi), sperren=sperren)
        _marker_eingriffe(ax, daten.eingriffe, start, ende, _stunden(tag), sperren)
        rechts.append(marken)
        ax.set_xlim(0, 24)
        ax.set_ylim(lo / 1e6, hi / 1e6)
        ax.set_xticks(range(0, 25, 1))
        ax.set_xticks(np.arange(0, 24, daten.raster_min / 60), minor=True)
        ax.tick_params(labelbottom=True, labelsize=6.5)
        ax.tick_params(axis="x", which="minor", length=1.5)
        _kp_stunden(ax, kp, tag)
    achsen[-1].set_xlabel("Uhrzeit (UTC)")
    fig.supylabel("Frequenz in MHz", fontsize=9)
    fig.suptitle(f"Wochenvergleich {band}, {wochen_titel(woche)}, Station {daten.station} – Pegel in dB über Rural", fontsize=10)
    spalte = rechts_spalten(rechts)
    for a, marken in zip(achsen, rechts):
        _marker_rechts(a, marken, spalte)
        for kind in a.lines + a.texts:                            # Platz für die Störbild-Spalten rechts selbst bemessen
            kind.set_in_layout(False)
    fig.tight_layout(rect=(0, 0, 0.93 - len(spalte) * RECHTS_SPALTE * 0.86, 0.98))
    if bild is not None:
        cax = fig.add_axes((0.94, 0.15, 0.012, 0.7))
        fig.colorbar(bild, cax=cax).set_label("dB über Rural", fontsize=8)
    return _png(fig)


def _ft8(ax, band: str, cfg: dict):
    if band not in cfg.get("ft8_khz", {}):
        return
    a, b = (x / 1e3 for x in cfg["ft8_khz"][band])
    ax.axvspan(a, b, color="#fff59d", alpha=0.6, lw=0)
    ax.text((a + b) / 2, 0.02, f"FT8 {z(a, 3)}–{z(b, 3)}", transform=mtrans.blended_transform_factory(ax.transData, ax.transAxes),
            fontsize=5.5, ha="center", va="bottom", bbox=dict(boxstyle="square,pad=0.15", fc="#fdd835", ec="none"))


def wochen_spektren(daten: Berichtsdaten, band: str, woche: list[dt.date], merkmale: list, cfg: dict,
                    vektor: bool = True) -> bytes:
    """Spektren je Tag zu festen Zeitpunkten. vektor: SVG mit ausgedünnten Linien (Standard), sonst PNG."""
    lo, hi = daten.baender[band]
    bandbreite, zeitpunkte = cfg["report"]["spectra_bandwidth"], cfg["report"]["spectra_times_utc"]
    n_bins = BANDBREITEN_BINS[bandbreite]
    fig, achsen = plt.subplots(7, 1, figsize=(11, 13), sharex=True, sharey=True)
    for ax, tag in zip(achsen, woche):
        titel = f"{WOCHENTAGE[tag.weekday()]} {tag:%d.%m.}"
        ax.set_ylabel(titel, fontsize=8)
        for name, d in KATEGORIEN_DB_UEBER_RURAL.items():
            ax.axhline(d, color="#9e9e9e", lw=0.6, ls="-" if d == 0 else ":")
            ax.text(hi / 1e6, d, f" {name}", fontsize=5.5, color="#757575", va="center", ha="left")
        _ft8(ax, band, cfg)
        sp = daten.rms.get(tag) if tag in daten.tage else None
        if sp is not None:
            sp = sp.band(lo - n_bins * sp.bin_breite_hz, hi + n_bins * sp.bin_breite_hz)
        if sp is None or sp.frequenzen_hz.size == 0:
            ax.text((lo + hi) / 2e6, 17, "keine Daten", ha="center", va="center", fontsize=9, color="#616161")
        else:
            index = {t.strftime("%H:%M"): j for j, t in enumerate(sp.zeiten_utc)}
            fehlend, gezeigt = [], []
            for zp in zeitpunkte:
                if zp not in index:
                    fehlend.append(zp[:2] + "z")
                    continue
                j = index[zp]
                werte = db_ueber_rural_bandbreite(sp.frequenzen_hz, sp.werte_dbuvm[:, [j]], sp.bin_breite_hz, n_bins)[:, 0]
                m = (sp.frequenzen_hz >= lo) & (sp.frequenzen_hz <= hi)
                fx, wx = sp.frequenzen_hz[m] / 1e6, werte[m]
                if vektor:
                    fx, wx = ausduennen(fx, wx, lo / 1e6, hi / 1e6)
                ax.plot(fx, wx, lw=0.7, color=FARBEN_ZEITPUNKT.get(zp, None), label=f"{zp[:2]}z")
                gezeigt.append(sp.zeiten_utc[j])
            _marker_frequenz(ax, merkmale, gezeigt, lo, hi)
            if fehlend:
                ax.set_title(titel + " – keine Daten " + ", ".join(fehlend), fontsize=7, loc="left")
        ax.set_xlim(lo / 1e6, hi / 1e6)
        ax.set_ylim(*SKALA)
        ax.grid(color="#eeeeee", lw=0.5)
        ax.tick_params(labelbottom=True, labelsize=6.5)
    handles = [plt.Line2D([], [], color=c, lw=1.2, label=f"{z[:2]}z") for z, c in FARBEN_ZEITPUNKT.items() if z in zeitpunkte]
    achsen[0].legend(handles=handles, fontsize=6.5, ncol=len(handles), loc="upper right", framealpha=0.9)
    achsen[-1].set_xlabel("Frequenz in MHz")
    fig.supylabel("dB über Rural", fontsize=9)
    fig.suptitle(f"Wochen-Spektren {band}, {wochen_titel(woche)}, Station {daten.station} – Bandbreite "
                 f"{bandbreite.replace('.', ',')}, Zeit in UTC", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    return _svg(fig) if vektor else _png(fig)


# ---------- Tages-Wasserfall gesamter Bereich (Anhang C) ----------

def tages_wasserfall(daten: Berichtsdaten, tag: dt.date, standort: dict, kp=None) -> bytes:
    """Wasserfall eines Tages über den gesamten Messbereich in dB über Rural (verdichtet, siehe daten.verdichten);
    rechts die Bänder des Berichts, gestrichelt Sonnenauf- und -untergang."""
    fig, ax = plt.subplots(figsize=(11, 5.6))
    ax.set_facecolor("#eeeeee")
    sp = daten.uebersicht.get(tag)
    bild = None
    if sp is None or sp.frequenzen_hz.size < 2 or not sp.zeiten_utc:
        ax.text(12, 15.5, "keine Daten", ha="center", va="center", fontsize=10, color="#616161")
        f_lo, f_hi = 0.0, 31.0
    else:
        gitter, slots = auf_tagesraster(sp, tag, daten.raster_min)
        d = db_ueber_rural(gitter, sp.frequenzen_hz, sp.bin_breite_hz)
        x = np.arange(len(slots) + 1) * daten.raster_min / 60
        f = sp.frequenzen_hz / 1e6
        halb = np.median(np.diff(f)) / 2
        y = np.concatenate([f - halb, [f[-1] + halb]])
        bild = ax.pcolormesh(x, y, np.ma.masked_invalid(d), cmap="turbo", vmin=SKALA[0], vmax=SKALA[1], shading="flat",
                             rasterized=True)
        f_lo, f_hi = 0.0, float(np.ceil(y[-1]))
        auf, unter = sonnenzeiten_utc(tag, standort["lat"], standort["lon"])
        for t, zeichen in ((auf, "↑"), (unter, "↓")):
            if t is not None:
                h = _stunden(tag)(t)
                ax.axvline(h, color="white", lw=0.9, ls="--")
                ax.text(h, 0.01, f"{zeichen} {t:%H:%M}", transform=mtrans.blended_transform_factory(ax.transData, ax.transAxes),
                        fontsize=6.5, color="white", ha="center", va="bottom",
                        bbox=dict(boxstyle="round,pad=0.15", fc="black", alpha=0.4, ec="none"))
    trans = mtrans.blended_transform_factory(ax.transAxes, ax.transData)
    for name, (lo, hi) in daten.baender.items():                  # Bänder als Markierung am rechten Rand
        mitte = (lo + hi) / 2e6
        ax.plot([1.0, 1.012], [mitte, mitte], transform=trans, color="#424242", lw=0.8, clip_on=False)
        ax.text(1.015, mitte, name, transform=trans, fontsize=6, va="center", ha="left", color="#424242")
    ax.set_xlim(0, 24)
    ax.set_ylim(f_lo, f_hi)
    ax.set_xticks(range(0, 25, 1))
    ax.set_xticks(np.arange(0, 24, daten.raster_min / 60), minor=True)
    ax.tick_params(labelsize=7)
    ax.tick_params(axis="x", which="minor", length=1.5)
    _kp_stunden(ax, kp, tag)
    ax.set_xlabel("Uhrzeit (UTC)", fontsize=8)
    ax.set_ylabel("Frequenz in MHz", fontsize=8)
    ax.set_title(f"Tages-Wasserfall {WOCHENTAGE[tag.weekday()]} {tag:%d.%m.%Y}, Station {daten.station} – "
                 f"66 kHz bis 31 MHz, Pegel in dB über Rural", fontsize=9)
    if bild is not None:
        cax = fig.add_axes((0.955, 0.12, 0.012, 0.76))
        fig.colorbar(bild, cax=cax).set_label("dB über Rural", fontsize=8)
        cax.tick_params(labelsize=7)
    fig.subplots_adjust(left=0.06, right=0.9, top=0.93, bottom=0.1)
    return _png(fig)


def tages_baender(daten: Berichtsdaten, tag: dt.date, standort: dict, kp=None) -> bytes:
    """Wasserfall eines Tages je Band in voller Auflösung: je Band ein Teildiagramm mit eigener Frequenzachse,
    übereinander (höchstes Band oben) über der gemeinsamen Zeitachse 00–24 UTC; feste Skala in dB über Rural,
    gestrichelt Sonnenauf- und -untergang, Kleinbuchstaben = Eingriffe. Ohne Störbilder an einer zweiten Frequenzachse
    (ab Programmversion 0.25.0), damit der Tagesverlauf die volle Breite behält."""
    baender = sorted(daten.baender.items(), key=lambda b: -b[1][0])
    fig, achsen = plt.subplots(len(baender), 1, figsize=(11, max(4.0, 1.25 * len(baender) + 1.2)), sharex=True,
                               squeeze=False)
    achsen = achsen[:, 0]
    sp_tag = daten.rms.get(tag) if tag in daten.tage else None
    start = dt.datetime.combine(tag, dt.time(), UTC)
    auf, unter = sonnenzeiten_utc(tag, standort["lat"], standort["lon"])
    bild = None
    for ax, (band, (lo, hi)) in zip(achsen, baender):
        ax.set_facecolor("#eeeeee")
        ax.set_ylabel(band, fontsize=8, rotation=0, ha="right", va="center")
        sp = sp_tag.band(lo, hi) if sp_tag is not None else None
        if sp is None or sp.frequenzen_hz.size == 0 or not sp.zeiten_utc:
            ax.text(12, (lo + hi) / 2e6, "keine Daten", ha="center", va="center", fontsize=8, color="#616161")
        else:
            gitter, slots = auf_tagesraster(sp, tag, daten.raster_min)
            d = db_ueber_rural(gitter, sp.frequenzen_hz, sp.bin_breite_hz)
            x = np.arange(len(slots) + 1) * daten.raster_min / 60
            f = sp.frequenzen_hz / 1e6
            y = np.concatenate([f - sp.bin_breite_hz / 2e6, [f[-1] + sp.bin_breite_hz / 2e6]])
            bild = ax.pcolormesh(x, y, np.ma.masked_invalid(d), cmap="turbo", vmin=SKALA[0], vmax=SKALA[1], shading="flat",
                                 rasterized=True)
            for t in (auf, unter):
                if t is not None:
                    ax.axvline(_stunden(tag)(t), color="white", lw=0.8, ls="--")
        _marker_eingriffe(ax, daten.eingriffe, start, start + dt.timedelta(days=1), _stunden(tag), getattr(daten, "funkbetrieb", []))
        ax.set_ylim(lo / 1e6, hi / 1e6)
        ax.yaxis.set_major_locator(plt.MaxNLocator(3))
        ax.tick_params(labelsize=6)
    for t, zeichen in ((auf, "↑"), (unter, "↓")):                 # Sonnenzeiten einmal, im untersten Band
        if t is not None:
            ax = achsen[-1]
            ax.text(_stunden(tag)(t), 0.03, f"{zeichen} {t:%H:%M}",
                    transform=mtrans.blended_transform_factory(ax.transData, ax.transAxes), fontsize=6, color="white",
                    ha="center", va="bottom", bbox=dict(boxstyle="round,pad=0.15", fc="black", alpha=0.4, ec="none"))
    ax = achsen[-1]
    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, 1))
    ax.set_xticks(np.arange(0, 24, daten.raster_min / 60), minor=True)
    ax.tick_params(axis="x", labelsize=7)
    ax.tick_params(axis="x", which="minor", length=1.5)
    _kp_stunden(ax, kp, tag)
    ax.set_xlabel("Uhrzeit (UTC)", fontsize=8)
    fig.supylabel("Frequenz in MHz", fontsize=8)
    fig.suptitle(f"Bänder am {WOCHENTAGE[tag.weekday()]} {tag:%d.%m.%Y}, Station {daten.station} – "
                 f"Pegel in dB über Rural", fontsize=9)
    fig.subplots_adjust(left=0.1, right=0.92, top=0.95, bottom=0.07, hspace=0.12)
    if bild is not None:
        cax = fig.add_axes((0.94, 0.15, 0.012, 0.7))
        fig.colorbar(bild, cax=cax).set_label("dB über Rural", fontsize=8)
        cax.tick_params(labelsize=7)
    return _png(fig)


# ---------- Zeitverlauf der Störbild-Kategorien je Band (7k) ----------

def _zeilen_titel(text: str, breite: int = 30) -> str:
    """Kategorietitel für die y-Achse auf höchstens zwei Zeilen umbrechen."""
    import textwrap
    zeilen = textwrap.wrap(text, breite)
    return "\n".join(zeilen[:2]) + ("…" if len(zeilen) > 2 else "")


def _bereiche_ohne_messung(daten: Berichtsdaten, von: dt.datetime, bis: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    """Zusammenhängende Rasterzeitpunkte ohne Messung im Zeitraum [von, bis)."""
    raster = dt.timedelta(minutes=daten.raster_min)
    soll = (von + i * raster for i in range(math.ceil((bis - von) / raster)))
    return zeitbereiche((t for t in soll if t not in daten.vorhanden), raster, 0)


def stoerbild_verlauf(daten: Berichtsdaten, stoerbilder: list[Stoerbild], katalog: dict, standort: dict) -> bytes:
    """Je Band ein Teildiagramm über den Berichtszeitraum: eine Zeile je Störer-Kategorie, Balken = Zeitbereiche der
    Störer-Merkmale dieser Kategorie, die das Band betreffen (Frequenzbereich überlappt das Band; Merkmale ohne
    Frequenzbezug in allen Bändern). Balken in der Farbe der Kategorie, darauf die Kennung des Störbilds, zu dem das
    Merkmal gehört. Grau schraffiert = keine Messung, hellgrau = Nacht (Sonnenunter- bis -aufgang)."""
    von = dt.datetime.combine(daten.tage[0], dt.time(), UTC)
    bis = von + dt.timedelta(days=len(daten.tage))
    x0, x1 = mdates.date2num(von), mdates.date2num(bis)
    min_abstand = (x1 - x0) * 0.035                              # Abstand der Kennungen in einer Zeile

    # je Band: Kategorie -> [(Störbild, Merkmal)], Kategorien in der Reihenfolge ihres ersten Auftretens
    reihenfolge: dict[str, dt.datetime] = {}
    for sb in stoerbilder:
        for f in sb.merkmale:
            beginn = min(a for a, _ in f.spans)
            reihenfolge[f.kategorie] = min(reihenfolge.get(f.kategorie, beginn), beginn)
    je_band: dict[str, dict[str, list]] = {}
    for band, (lo, hi) in daten.baender.items():
        zeilen: dict[str, list] = {}
        for sb in stoerbilder:
            for f in sb.merkmale:
                if betrifft(f, lo, hi):
                    zeilen.setdefault(f.kategorie, []).append((sb, f))
        je_band[band] = dict(sorted(zeilen.items(), key=lambda kv: reihenfolge[kv[0]]))

    hoehen = [max(1, len(z)) for z in je_band.values()]
    # Legende oben: alle Kategorien, die in mindestens einem Band vorkommen, in der Reihenfolge der Zeilen
    gezeigt = sorted({kat for z in je_band.values() for kat in z}, key=lambda kat: reihenfolge[kat])
    legende = [Patch(fc=getattr(katalog.get(kat), "farbe", "") or FARBE_MARKER,
                     label=katalog[kat].titel if kat in katalog else kat) for kat in gezeigt]
    spalten = 3
    kopf_zoll = 0.25 + (0.12 + 0.18 * -(-len(legende) // spalten) if legende else 0)   # Titel, Legende mit Überschrift
    hoehe = 0.7 + kopf_zoll + 0.34 * sum(hoehen) + 0.4 * len(hoehen)
    fig, achsen = plt.subplots(len(hoehen), 1, figsize=(11, hoehe),
                               sharex=True, gridspec_kw={"height_ratios": hoehen}, squeeze=False)
    achsen = achsen[:, 0]
    luecken = _bereiche_ohne_messung(daten, von, bis)
    for ax, (band, zeilen) in zip(achsen, je_band.items()):
        n = max(1, len(zeilen))
        for tag in daten.tage:                                   # Nacht hellgrau
            auf, unter = sonnenzeiten_utc(tag, standort["lat"], standort["lon"])
            start = dt.datetime.combine(tag, dt.time(), UTC)
            if auf is not None and unter is not None:
                for a, b in ((start, auf), (unter, start + dt.timedelta(days=1))):
                    ax.axvspan(mdates.date2num(a), mdates.date2num(b), color="#eceff1", lw=0, zorder=0)
        for a, b in luecken:                                     # keine Messung: schraffiert
            ax.axvspan(mdates.date2num(a), mdates.date2num(b), fc="none", ec="#9e9e9e", hatch="////", lw=0, zorder=0.5)
        for t in daten.tage[1:]:
            ax.axvline(mdates.date2num(dt.datetime.combine(t, dt.time(), UTC)), color="#757575", lw=0.6, ls=":", zorder=1)
        titel = []
        for i, (kat, eintraege) in enumerate(zeilen.items()):
            y = n - 1 - i                                        # erste Kategorie oben
            k = katalog.get(kat)
            farbe = getattr(k, "farbe", "") or FARBE_MARKER
            titel.append((y, _zeilen_titel(k.titel if k else kat)))
            ax.broken_barh([(mdates.date2num(max(a, von)), mdates.date2num(min(b, bis)) - mdates.date2num(max(a, von)))
                            for _, f in eintraege for a, b in f.spans if a < bis and b > von],
                           (y - 0.32, 0.64), fc=farbe, ec=farbe, lw=0.6, zorder=2)
            positionen = []                                      # Kennung je Störbild über nahe beieinander liegenden Bereichen
            for sb in {s.kennung: s for s, _ in eintraege}.values():
                spans = [(mdates.date2num(max(a, von)), mdates.date2num(min(b, bis)))
                         for s, f in eintraege if s is sb for a, b in f.spans if a < bis and b > von]
                for a, b in zusammenfassen(spans, min_abstand):
                    positionen.append(((a + b) / 2, sb))
            for x, ebene, sb in ebenen(positionen, min_abstand * 0.6):
                ax.text(x, y + (0.0, 0.3, -0.3)[ebene % 3], sb.kennung, ha="center", va="center",
                        fontsize=6.5, fontweight="bold", color=schriftfarbe(sb.farbe), zorder=4,
                        bbox=dict(boxstyle="round,pad=0.2", fc=sb.farbe, ec="white", lw=0.5))
        if not zeilen:
            ax.text((x0 + x1) / 2, 0, "keine Störbilder in diesem Band", ha="center", va="center", fontsize=8, color="#616161")
        _marker_eingriffe(ax, daten.eingriffe, von, bis, lambda t: mdates.date2num(t), getattr(daten, "funkbetrieb", []))
        ax.set_ylim(-0.6, n - 0.4)
        ax.set_yticks([y for y, _ in titel], [t for _, t in titel], fontsize=7.5)
        ax.tick_params(axis="y", length=0)
        ax.set_title(band, loc="left", fontsize=9.5, fontweight="bold", pad=3)
        for seite in ("top", "right"):
            ax.spines[seite].set_visible(False)
    ax = achsen[-1]
    ax.set_xlim(x0, x1)
    ax.xaxis.set_major_locator(mdates.DayLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m."))
    if len(daten.tage) <= 7:
        ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=[6, 12, 18]))
    ax.tick_params(axis="x", labelsize=7)
    ax.set_xlabel("Datum (Zeit in UTC)", fontsize=8)
    fig.suptitle(f"Störbild-Kategorien im Zeitverlauf je Band, Station {daten.station}", fontsize=9,
                 y=1 - 0.08 / hoehe, va="top")
    if legende:
        fig.legend(handles=legende, loc="upper center", bbox_to_anchor=(0.5, 1 - 0.3 / hoehe), ncol=spalten,
                   fontsize=7.5, frameon=False, handlelength=1.6, handleheight=0.9, columnspacing=2.0,
                   title="Kategorie der Störer-Merkmale", title_fontsize=7.5)
    fig.tight_layout(rect=(0, 0, 1, 1 - kopf_zoll / hoehe))
    return _png(fig)
