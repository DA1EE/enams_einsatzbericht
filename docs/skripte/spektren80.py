"""Abbildungen 5 und 6 des Architekturdokuments, KW 48/2026, Station 332, 80 m.

Abbildung 5: Wochen-Spektrendiagramm wie im Bericht (enams.bericht.diagramme.wochen_spektren, Rasterbild).
Abbildung 6: Tagesspektren Mo 23.11. um 00, 06, 12 und 18 UTC in den drei RMS-Bandbreiten, Peak gestrichelt. Diese
Darstellung gibt es im Bericht noch nicht (Tagesspektren im Anhang, 7g); Daten und Umrechnung kommen aus dem Paket enams.
"""
import datetime as dt, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gemeinsam as g                                                  # noqa: E402
import matplotlib.pyplot as plt                                         # noqa: E402
import matplotlib.ticker                                                # noqa: E402
from enams.bericht import diagramme                                     # noqa: E402
from enams.quellen.csv_dateien import lese_tageszip                     # noqa: E402
from enams.referenz import KATEGORIEN_DB_UEBER_RURAL, e_rural_dbuvm     # noqa: E402
from enams.spektrum import BANDBREITEN_BINS, FESTE_ZEITPUNKTE_UTC, db_ueber_rural_bandbreite   # noqa: E402

UTC = dt.timezone.utc

def main():
    # Hauptprogramm nur beim direkten Aufruf: Der Helfer raster startet Unterprozesse, die dieses Modul neu laden
    ziel = g.ziel()
    cfg, d, standort, an = g.kw48(["80 m"])
    lo, hi = d.baender["80 m"]

    # Abbildung 5
    g.speichern(diagramme.wochen_spektren(d, "80 m", g.KW48, an.kennzeichen, cfg, vektor=False),
                ziel / "wochenvergleich_spektren_80m_kw48.png")

    # Abbildung 6
    tag = g.KW48[0]
    rand = max(BANDBREITEN_BINS.values()) * 305.2                           # Randbins für die gleitende Summe
    sp = d.rms[tag].band(lo - rand, hi + rand)
    pk = lese_tageszip(d.zips[tag], "Peak", [(lo - 2e4, hi + 2e4)])
    peak = pk.werte_dbuvm - e_rural_dbuvm(pk.frequenzen_hz, pk.bin_breite_hz)[:, None]
    kurven = {name: db_ueber_rural_bandbreite(sp.frequenzen_hz, sp.werte_dbuvm, sp.bin_breite_hz, n)
              for name, n in BANDBREITEN_BINS.items()}
    im_band = (sp.frequenzen_hz >= lo) & (sp.frequenzen_hz <= hi)
    nummern = [f for f in an.merkmale if diagramme.betrifft(f, lo, hi)]

    fig, achsen = plt.subplots(2, 2, figsize=(11, 7), sharex=True, sharey=True, constrained_layout=True)
    for ax, hm in zip(achsen.flat, FESTE_ZEITPUNKTE_UTC):
        z = dt.datetime.combine(tag, dt.time.fromisoformat(hm), UTC)
        for name, off in KATEGORIEN_DB_UEBER_RURAL.items():
            ax.axhline(off, color="#9e9e9e", lw=0.6, ls="-" if off == 0 else ":")
            ax.text(hi / 1e6, off, f" {name}", fontsize=6, color="#757575", va="center", ha="left")
        a, b = (x / 1e3 for x in cfg["ft8_khz"]["80 m"])
        ax.axvspan(a, b, color="#fff59d", alpha=0.6, lw=0)
        if z in sp.zeiten_utc:
            j = sp.zeiten_utc.index(z)
            for name, werte in kurven.items():
                ax.plot(sp.frequenzen_hz[im_band] / 1e6, werte[im_band, j], lw=0.8, color=diagramme.FARBEN_BANDBREITE[name],
                        label=f"RMS {name}".replace(".", ","))
            if z in pk.zeiten_utc:
                ax.step(pk.frequenzen_hz / 1e6, peak[:, pk.zeiten_utc.index(z)], where="mid", lw=0.9, ls=(0, (4, 2)),
                        color="#424242", label=f"Peak {pk.bin_breite_hz / 1e3:.1f} kHz".replace(".", ","))
        else:
            ax.text(0.5, 0.5, "keine Daten", transform=ax.transAxes, ha="center", color="#616161")
        aktiv = [f.nr for f in nummern if any(s <= z < e for s, e in f.spans)]
        ax.set_title(f"{hm} UTC" + (f" – Merkmal {', '.join(map(str, aktiv))}" if aktiv else ""), loc="left", fontsize=9)
        ax.set_xlim(lo / 1e6, hi / 1e6)
        ax.set_ylim(*diagramme.SKALA)
        ax.grid(color="#eeeeee", lw=0.5)
        ax.tick_params(labelsize=7)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:.2f}".replace(".", ",")))
    for ax in achsen[1]:
        ax.set_xlabel("Frequenz in MHz", fontsize=8)
    for ax in achsen[:, 0]:
        ax.set_ylabel("dB über Rural", fontsize=8)
    achsen[0, 0].legend(fontsize=7, loc="upper right", framealpha=0.9)
    fig.suptitle(f"Tagesspektren 80 m, {diagramme.WOCHENTAGE[tag.weekday()]} {tag:%d.%m.%Y}, Station {d.station} – "
                 "RMS je Bandbreite, Peak gestrichelt, gelb = FT8", fontsize=10)
    pfad = ziel / f"spektren_80m_{tag}.png"
    g.speichern(diagramme._png(fig), pfad)


if __name__ == "__main__":
    main()
