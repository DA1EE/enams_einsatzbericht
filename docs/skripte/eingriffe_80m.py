"""Abbildung 9 des Architekturdokuments: Eingriffe vor Ort im Pegelverlauf 80 m, Mo 23.11.2026, Station 332.

Messdaten echt, die fünf Eingriffe (a₁–a₃, b, c) sind ein FIKTIVES BEISPIEL. Ihre Wirkung bestimmt der Helfer eingriffe wie im
Bericht (Merkmal EINGRIFF_WIRKUNG ab der Schwelle, Tabelle 6.2 über enams.bericht.erzeugen._eingriff_zeilen). Den
Pegelverlauf eines Bandes über einen Tag zeigt der Bericht noch nicht; die Marker zeichnen dieselben Funktionen wie
in den Diagrammen des Berichts.
"""
import datetime as dt, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gemeinsam as g                                                  # noqa: E402
import numpy as np                                                      # noqa: E402
import matplotlib.pyplot as plt                                         # noqa: E402
from enams.bericht import diagramme                                     # noqa: E402
from enams.bericht.erzeugen import _eingriff_zeilen                     # noqa: E402
from enams.protokoll import Eingriff, kennzeichnen                      # noqa: E402
from enams.quellen.csv_dateien import auf_tagesraster                   # noqa: E402
from enams.referenz import db_ueber_rural                               # noqa: E402

UTC = dt.timezone.utc
tag = dt.date(2026, 11, 23)
t = lambda h, m: dt.datetime(2026, 11, 23, h, m, tzinfo=UTC)            # noqa: E731
BEISPIEL = [
    Eingriff(332, t(16, 0), "ausgeschaltet", "Wallbox", ende_utc=t(16, 40)),
    Eingriff(332, t(18, 30), "ausgeschaltet", "LED-Beleuchtung Wohnzimmer"),
    Eingriff(332, t(18, 50), "umgesteckt", "Router (andere Steckdosenleiste)", ende_utc=t(20, 10)),
    # Wallbox ein- und wieder ausgeschaltet: gleicher Buchstabe mit Nummer, gestrichelte Linie als Schaltpaar
    Eingriff(332, t(22, 0), "eingeschaltet", "Wallbox"),
    Eingriff(332, t(23, 30), "ausgeschaltet", "Wallbox")]
kennzeichnen(BEISPIEL)                                                  # wie protokoll.fuer_zeitraum


def main():
    # Hauptprogramm nur beim direkten Aufruf: Der Helfer raster startet Unterprozesse, die dieses Modul neu laden
    ziel = g.ziel()
    cfg, d, standort, an = g.kw48(["80 m"], eingriffe=BEISPIEL)
    lo, hi = d.baender["80 m"]
    sp = d.rms[tag].band(lo, hi)
    gitter, slots = auf_tagesraster(sp, tag, d.raster_min)
    pegel = np.nanmedian(db_ueber_rural(gitter, sp.frequenzen_hz, sp.bin_breite_hz), axis=0)
    start = dt.datetime.combine(tag, dt.time(), UTC)
    nach_x = lambda z: (z - start).total_seconds() / 3600                  # noqa: E731

    fig = plt.figure(figsize=(11, 5.4))
    ax = fig.add_axes((0.07, 0.38, 0.9, 0.54))
    x = np.arange(len(slots)) * d.raster_min / 60
    ax.plot(x, pegel, color="#1f77b4", lw=1.2, label="80 m, Median über das Band je Messung (RMS)")
    ax.axhline(0, color="#9e9e9e", lw=0.6)
    diagramme._marker_merkmale(ax, an.kennzeichen, start, start + dt.timedelta(days=1), nach_x, min_abstand=0.9, frequenz=(lo, hi))
    diagramme._marker_eingriffe(ax, d.eingriffe, start, start + dt.timedelta(days=1), nach_x)
    ax.set_xlim(0, 24)
    ax.set_ylim(-5, 30)
    ax.set_xticks(range(0, 25))
    ax.tick_params(labelsize=7)
    ax.set_xlabel("Uhrzeit (UTC)", fontsize=8)
    ax.set_ylabel("dB über Rural", fontsize=8)
    ax.legend(loc="upper left", fontsize=7, framealpha=0.9)
    ax.set_title(f"80 m, Station {d.station}, Mo {tag:%d.%m.%Y} – Merkmale (Zahl), Störbilder (Großbuchstabe), "
                 "Eingriffe vor Ort (Kleinbuchstabe)", fontsize=9)
    ax.text(0.5, 0.5, "BEISPIEL – Eingriffe fiktiv", transform=ax.transAxes, fontsize=26, color="#8d6e00", alpha=0.12,
            ha="center", va="center", rotation=12)

    zeilen = ["Eingriffe vor Ort (fiktiv) – gemessene Änderung wie in Tabelle 6.2 des Berichts"]
    for z in _eingriff_zeilen(d.eingriffe, an.merkmale, d.vorhanden, cfg):
        e = next(x for x in d.eingriffe if x.buchstabe == z["buchstabe"])
        zeit = f"{e.beginn_utc:%H:%M}" + (f"–{e.ende_utc:%H:%M}" if e.ende_utc else "")
        if z["wirkung"]:
            wirkung = ", ".join(f"{w['band']} {w['differenz_db']:+.1f} dB (Merkmal {w['nr']}"
                                + (", Rückschalten)" if w["rueckschalten"] else ")") for w in z["wirkung"])
        else:
            wirkung = f"keine ab {z['schwelle_db']:.0f} dB" if z["messbar"] else "nicht messbar"
        zeilen.append(f"  {z['buchstabe']:<2}  {zeit:<11}  {e.geraet} {e.art}: {wirkung}".replace(".", ","))
    fig.text(0.07, 0.24, "\n".join(zeilen), fontsize=8, family="DejaVu Sans Mono", va="top")
    g.speichern(diagramme._png(fig), ziel / "eingriffe_80m_2026-11-23_beispiel.png")
    print("\n".join(zeilen))


if __name__ == "__main__":
    main()
