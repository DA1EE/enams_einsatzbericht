"""Diagramme der Prüfansicht (matplotlib, SVG). Farbskala und Farben wie im Bericht (bericht/diagramme.py).

Prüfbild je Zeit- und Frequenzfenster:
- links oben Wasserfall in dB über Rural (Zeit × Frequenz), erkannte Bereiche gestrichelt weiß umrandet,
  andere Merkmale im Ausschnitt gepunktet grau mit Nummer; grau = keine Messung;
- rechts daneben (gleiche Frequenzachse) der Spektrenvergleich: Median der Messungen im Zeitbereich des Merkmals
  gegen den Median der übrigen Messungen im Ausschnitt (Ruhe), alle Bins (für die Grafik pro Pixel Min/Max);
- darunter (gleiche Zeitachse) der Pegelverlauf: Median über die Bins der erkannten Bereiche, Median über die
  übrigen Bins des Ausschnitts (Umgebung), rechte Achse: Maximum der Peak-Bins in den erkannten Bereichen in dBµV/m
  (Peak hat 9,8-kHz-Bins; bezogen auf Rural läge ein schmaler Träger scheinbar unter dem RMS-Pegel).
Zeitleiste je Merkmal: alle Zeitbereiche über den Berichtszeitraum und die gezeigten Ausschnitte.
"""
from __future__ import annotations
import datetime as dt, warnings
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                 # noqa: E402
import matplotlib.dates as mdates               # noqa: E402
import matplotlib.transforms as mtrans          # noqa: E402
import matplotlib.patheffects as patheffects    # noqa: E402
from matplotlib.patches import Rectangle        # noqa: E402
from matplotlib.ticker import FuncFormatter     # noqa: E402
from ..bericht.diagramme import SKALA, _svg, ausduennen   # noqa: E402
from ..referenz import db_ueber_rural           # noqa: E402
from . import Ausschnitt, Frequenzfenster, aktiv  # noqa: E402

UTC = dt.timezone.utc
FARBE_BEREICH, FARBE_UMGEBUNG, FARBE_PEAK, FARBE_RUHE = "#1f77b4", "#757575", "#ff7f0e", "#9e9e9e"
FARBE_AKTIV = "#c62828"
KONTUR = [patheffects.withStroke(linewidth=2.4, foreground="black")]


def _median(x: np.ndarray, achse: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(x, axis=achse)


def _max(x: np.ndarray, achse: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmax(x, axis=achse)


def verdichten(f: np.ndarray, werte: np.ndarray, max_bins: int) -> tuple[np.ndarray, np.ndarray, int]:
    """Median über Blöcke von n benachbarten Bins, sodass höchstens max_bins Zeilen bleiben; n = 1: unverändert."""
    n = max(1, int(np.ceil(f.size / max_bins)))
    if n == 1:
        return f, werte, 1
    m = (f.size // n) * n
    return f[:m].reshape(-1, n).mean(axis=1), _median(werte[:m].reshape(m // n, n, -1), 1), n


def in_bereichen(f: np.ndarray, bereiche: list[tuple[float, float]], halb: float = 0.0) -> np.ndarray:
    m = np.zeros(f.size, bool)
    for lo, hi in bereiche:
        m |= (f >= lo - halb) & (f <= hi + halb)
    return m


def pegelreihen(a: Ausschnitt, fw: Frequenzfenster) -> dict[str, np.ndarray | None]:
    """Pegelverlauf: bereich (Median der erkannten Bins) und umgebung (Median der übrigen Bins, mindestens 5) in dB
    über Rural; peak (Maximum der Peak-Bins, die einen erkannten Bereich berühren) in dBµV/m."""
    d = db_ueber_rural(a.rms.astype(float), a.f_hz, a.bin_breite_hz)
    drin = in_bereichen(a.f_hz, fw.markiert)
    out: dict[str, np.ndarray | None] = {"bereich": _median(d[drin], 0) if drin.any() else None,
                                         "umgebung": _median(d[~drin], 0) if (~drin).sum() >= 5 and drin.any() else None,
                                         "peak": None}
    if a.peak is not None and a.peak_f_hz is not None and a.peak_f_hz.size:
        pm = in_bereichen(a.peak_f_hz, fw.markiert, (a.peak_bin_breite_hz or 0) / 2)
        if pm.any():
            out["peak"] = _max(a.peak[pm].astype(float), 0)
    return out


def _einheit(fw: Frequenzfenster) -> tuple[float, str]:
    return (1e3, "kHz") if fw.hi_hz < 2e6 or fw.hi_hz - fw.lo_hz < 1e6 else (1e6, "MHz")


def _zeitachse(ax, von: dt.datetime, bis: dt.datetime):
    stunden = (bis - von).total_seconds() / 3600
    schritt = next(s for s in (1, 2, 3, 4, 6, 12, 24) if stunden / s <= 12)
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=schritt, tz=UTC))
    ax.xaxis.set_minor_locator(mdates.MinuteLocator(byminute=[0, 30] if schritt == 1 else [0], tz=UTC))

    def text(x, pos):
        t = mdates.num2date(x, tz=UTC)
        return f"{t:%H:%M}\n{t:%d.%m.}" if t.hour < schritt or pos == 0 else f"{t:%H:%M}"
    ax.xaxis.set_major_formatter(FuncFormatter(text))


def pruefbild(a: Ausschnitt, fw: Frequenzfenster, spans: list[tuple[dt.datetime, dt.datetime]],
              andere: list[tuple[str, list, list]], titel: str, max_bins: int, farbe: str | None = None) -> bytes:
    """Prüfbild eines Ausschnitts als SVG. andere: (Nummer, Zeitbereiche, Frequenzbereiche in Hz) weiterer Merkmale."""
    teiler, einheit = _einheit(fw)
    von, bis = a.zeiten[0], a.zeiten[-1] + dt.timedelta(minutes=a.raster_min)
    fig = plt.figure(figsize=(11, 6.6))
    gs = fig.add_gridspec(2, 3, width_ratios=[5, 1.6, 0.12], height_ratios=[3, 1.35], hspace=0.12, wspace=0.06,
                          left=0.08, right=0.93, top=0.92, bottom=0.09)
    ax_w = fig.add_subplot(gs[0, 0])
    ax_s = fig.add_subplot(gs[0, 1], sharey=ax_w)
    cax = fig.add_subplot(gs[0, 2])
    ax_p = fig.add_subplot(gs[1, 0], sharex=ax_w)
    ax_l = fig.add_subplot(gs[1, 1:])
    ax_l.axis("off")
    fig.suptitle(titel, fontsize=9.5, x=0.08, ha="left")

    # Wasserfall
    ax_w.set_facecolor("#dddddd")
    x = mdates.date2num(a.zeiten + [bis])
    hinweis = ""
    if a.f_hz.size >= 2:
        d = db_ueber_rural(a.rms.astype(float), a.f_hz, a.bin_breite_hz)
        fv, dv, n = verdichten(a.f_hz, d, max_bins)
        halb = (fv[1] - fv[0]) / 2 if fv.size > 1 else a.bin_breite_hz / 2
        y = np.concatenate([fv - halb, [fv[-1] + halb]]) / teiler
        bild = ax_w.pcolormesh(x, y, np.ma.masked_invalid(dv), cmap="turbo", vmin=SKALA[0], vmax=SKALA[1],
                               shading="flat", rasterized=True)
        fig.colorbar(bild, cax=cax).set_label("dB über Rural", fontsize=8)
        if n > 1:
            hinweis = f"Wasserfall: Median über je {n} Bins ({n * a.bin_breite_hz / 1e3:.1f} kHz)".replace(".", ",")
    else:
        ax_w.text(0.5, 0.5, "keine Messdaten im Ausschnitt", transform=ax_w.transAxes, ha="center", va="center",
                  fontsize=10, color="#616161")
        cax.axis("off")
    cax.tick_params(labelsize=7)
    for a0, b0 in spans:
        if b0 <= von or a0 >= bis:
            continue
        x0, x1 = mdates.date2num(max(a0, von)), mdates.date2num(min(b0, bis))
        for lo, hi in fw.markiert:
            r = Rectangle((x0, lo / teiler), x1 - x0, max(hi - lo, a.bin_breite_hz) / teiler, fill=False, ec="white",
                          lw=1.3, ls="--", zorder=3)
            r.set_path_effects(KONTUR)
            ax_w.add_patch(r)
    for nr, sp, bereiche in andere:
        beschriftet = False                                     # Nummer nur am ersten Rechteck je Merkmal
        for a0, b0 in sp:
            if b0 <= von or a0 >= bis:
                continue
            x0, x1 = mdates.date2num(max(a0, von)), mdates.date2num(min(b0, bis))
            for lo, hi in bereiche:
                if hi < fw.lo_hz or lo > fw.hi_hz:
                    continue
                lo, hi = max(lo, fw.lo_hz), min(hi, fw.hi_hz)
                ax_w.add_patch(Rectangle((x0, lo / teiler), x1 - x0, (hi - lo) / teiler, fill=False, ec="#e0e0e0",
                                         lw=0.8, ls=":", zorder=2))
                if not beschriftet:
                    ax_w.text(x0, hi / teiler, nr, fontsize=6, color="white", va="bottom", ha="left", zorder=4,
                              bbox=dict(boxstyle="round,pad=0.1", fc="#424242", alpha=0.7, ec="none"))
                    beschriftet = True
    trans = mtrans.blended_transform_factory(ax_w.transAxes, ax_w.transData)
    for m in fw.marken_hz:
        ax_w.plot([0.985, 1.0], [m / teiler] * 2, transform=trans, color="white", lw=1.0, zorder=4,
                  path_effects=KONTUR)
        ax_s.axhline(m / teiler, color="#9e9e9e", lw=0.5, ls=":", zorder=0)
    ax_w.set_ylim(fw.lo_hz / teiler, fw.hi_hz / teiler)
    ax_w.set_xlim(x[0], x[-1])
    ax_w.set_ylabel(f"Frequenz in {einheit}", fontsize=8)
    ax_w.tick_params(labelsize=7, labelbottom=False)

    # Spektrenvergleich
    ist_aktiv = aktiv(a.zeiten, spans)
    da = a.vorhanden
    linien = []
    if a.f_hz.size >= 2:
        d = db_ueber_rural(a.rms.astype(float), a.f_hz, a.bin_breite_hz)
        for maske, farbe_l, name in ((ist_aktiv & da, FARBE_AKTIV, "im Zeitbereich"), (~ist_aktiv & da, FARBE_RUHE, "Ruhe")):
            if maske.sum() >= (1 if name == "im Zeitbereich" else 3):
                spek = _median(d[:, maske], 1)
                fx, sx = ausduennen(a.f_hz, spek, fw.lo_hz, fw.hi_hz, 700)
                linien += ax_s.plot(sx, fx / teiler, color=farbe_l, lw=0.7,
                                    label=f"Spektrum {name} (Median, {int(maske.sum())} Messungen)")
    for lo, hi in fw.markiert:
        ax_s.axhspan(lo / teiler, hi / teiler, color=FARBE_BEREICH, alpha=0.12, lw=0)
    ax_s.set_xlabel("dB über Rural", fontsize=8)
    ax_s.tick_params(labelsize=7, labelleft=False)
    ax_s.grid(axis="x", color="#e0e0e0", lw=0.5)

    # Pegelverlauf
    reihen = pegelreihen(a, fw) if a.f_hz.size else {"bereich": None, "umgebung": None, "peak": None}
    xm = mdates.date2num(a.zeiten) + a.raster_min / 2880          # Mitte der Spalte
    for schluessel, farbe_l, name in (("bereich", FARBE_BEREICH, "RMS erkannte Bereiche (Median über die Bins)"),
                                      ("umgebung", FARBE_UMGEBUNG, "RMS Umgebung im Ausschnitt (Median)")):
        if reihen[schluessel] is not None:
            linien += ax_p.plot(xm, reihen[schluessel], color=farbe_l, lw=1.0, label=name)
    if reihen["peak"] is not None:
        ax_q = ax_p.twinx()
        linien += ax_q.plot(xm, reihen["peak"], color=FARBE_PEAK, lw=0.8, ls="--",
                            label="Peak erkannte Bereiche (Maximum der 9,8-kHz-Bins), rechte Achse")
        ax_q.set_ylabel("Peak in dBµV/m", fontsize=8, color=FARBE_PEAK)
        ax_q.tick_params(labelsize=7, colors=FARBE_PEAK)
    for a0, b0 in spans:
        if b0 > von and a0 < bis:
            ax_p.axvspan(mdates.date2num(max(a0, von)), mdates.date2num(min(b0, bis)), color=farbe or FARBE_AKTIV,
                         alpha=0.13, lw=0)
    ax_p.axhline(0, color="#bdbdbd", lw=0.6)
    ax_p.set_ylabel("dB über Rural", fontsize=8)
    ax_p.set_xlabel("Zeit (UTC)", fontsize=8)
    ax_p.grid(color="#eeeeee", lw=0.5)
    ax_p.tick_params(labelsize=7)
    _zeitachse(ax_p, von, bis)

    texte = [t for t in (fw.marken_text and f"Marken rechts im Wasserfall: {fw.marken_text}", hinweis,
                         "weiß gestrichelt: erkannter Bereich; grau: keine Messung") if t]
    if linien:
        ax_l.legend(handles=linien, loc="upper left", bbox_to_anchor=(0.1, 1.0), fontsize=6.5, frameon=False)
    ax_l.text(0.1, 0.0, "\n".join(texte), transform=ax_l.transAxes, fontsize=6.5, va="bottom", ha="left",
              color="#424242", wrap=True)
    return _svg(fig)


def zeitleiste(von: dt.datetime, bis: dt.datetime, spans: list[tuple[dt.datetime, dt.datetime]],
               fenster: list[tuple[dt.datetime, dt.datetime]], farbe: str | None = None) -> bytes:
    """Alle Zeitbereiche eines Merkmals über den Berichtszeitraum; die gezeigten Ausschnitte nummeriert darüber."""
    fig, ax = plt.subplots(figsize=(11, 0.95))
    for a, b in spans:
        ax.axvspan(mdates.date2num(a), mdates.date2num(b), ymin=0.1, ymax=0.55, color=farbe or FARBE_AKTIV, lw=0)
    for i, (a, b) in enumerate(fenster, 1):
        ax.axvspan(mdates.date2num(a), mdates.date2num(b), ymin=0.62, ymax=0.9, fc="none", ec="#424242", lw=0.8)
        ax.text(mdates.date2num(a + (b - a) / 2), 0.76, str(i), fontsize=6.5, ha="center", va="center",
                transform=mtrans.blended_transform_factory(ax.transData, ax.transAxes))
    ax.set_xlim(mdates.date2num(von), mdates.date2num(bis))
    ax.set_yticks([])
    tage = (bis - von).days
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, tage // 14), tz=UTC))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m.", tz=UTC))
    ax.tick_params(labelsize=7)
    for s in ("left", "right", "top"):
        ax.spines[s].set_visible(False)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.32)
    return _svg(fig)
