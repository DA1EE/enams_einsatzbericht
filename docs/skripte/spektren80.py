import sys, datetime as dt, numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.ticker
sys.path.insert(0, "/home/claude/enams-auswertung")
from enams.konfig import lade
from enams.quellen.csv_dateien import lese_tageszip
from enams.spektrum import db_ueber_rural_bandbreite, BANDBREITEN_BINS, FESTE_ZEITPUNKTE_UTC
from enams.dcf77 import kennzahlen
from enams.merkmale import luecken, dcf77_regeln, nummerieren
from enams.referenz import KATEGORIEN_DB_UEBER_RURAL, e_rural_dbuvm
T, OUT = "/home/claude/enams-auswertung/testdaten", sys.argv[1]
cfg = lade(__import__("pathlib").Path("/home/claude/enams-auswertung/config.default.json"), lokal_pfad=None, umgebung=False)
UTC = dt.timezone.utc
tage = [dt.date(2026, 11, 23) + dt.timedelta(i) for i in range(7)]
WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
LO, HI = 3.5e6, 3.8e6; RAND = 16 * 305.18
band, dcfw, peak = {}, {}, {}
for t in tage:
    sp = lese_tageszip(f"{T}/332_{t}.zip", "RMS", [(LO - RAND, HI + RAND), (70e3, 85e3)])
    m = sp.frequenzen_hz > 1e6
    band[t] = (sp.frequenzen_hz[m], sp.werte_dbuvm[m], sp.zeiten_utc, sp.bin_breite_hz)
    dcfw[t] = sp.band(70e3, 85e3)
    pk = lese_tageszip(f"{T}/332_{t}.zip", "Peak", [(LO - 2e4, HI + 2e4)])
    peak[t] = (pk.frequenzen_hz, pk.werte_dbuvm - e_rural_dbuvm(pk.frequenzen_hz, pk.bin_breite_hz)[:, None], pk.zeiten_utc, pk.bin_breite_hz)
# Merkmale wie im Bericht
rows = []
for sp in dcfw.values():
    k = kennzahlen(sp)
    rows += [(z, k["traeger"][j], k["rauschen"][j], k["1.52 kHz"][j], k["9.15 kHz"][j]) for j, z in enumerate(sp.zeiten_utc)]
vorh = {z for sp in dcfw.values() for z in sp.zeiten_utc}
F = nummerieren(luecken(tage, vorh, 10, cfg) + dcf77_regeln(pd.DataFrame(rows, columns=["zeit","traeger","rauschen","l152","l915"]), 10, cfg))
def merkmale_bei(z): return [f.nr for f in F if any(a <= z < b for a, b in f.spans)]

ZEITFARBE = {"00:00": "#1b2f6b", "06:00": "#2f8fd8", "12:00": "#e8590c", "18:00": "#8a2c8f"}  # Nacht kühl, Tag warm
def ref_linien(ax):
    for name, off in KATEGORIEN_DB_UEBER_RURAL.items():
        ax.axhline(off, color="#555", lw=0.9, ls={"rural": "-", "residential": "-.", "city": "--"}[name], zorder=3)
FT8 = [x * 1e3 for x in cfg["ft8_khz"]["80 m"]]
def ach(ax):
    ax.set_xlim(LO / 1e6, HI / 1e6); ax.set_ylim(-5, 40); ax.grid(color="#e6e6e6", lw=0.6)
    # FT8-Bereich: hinterlegt im Diagramm und als eigene Beschriftung an der x-Achse
    a, b = FT8[0] / 1e6, FT8[1] / 1e6
    ax.axvspan(a, b, color="#2a9d8f", alpha=0.18, lw=0, zorder=0)
    ax.plot([a, b], [0, 0], transform=ax.get_xaxis_transform(), color="#2a9d8f", lw=4, solid_capstyle="butt", clip_on=False, zorder=6)
    sec = ax.secondary_xaxis("bottom"); sec.set_xticks([(a + b) / 2])
    sec.set_xticklabels([f"FT8\n{FT8[0]/1e6:.3f}–{FT8[1]/1e6:.3f} MHz".replace(".", ",")], fontsize=7.5, color="#1d6f65", fontweight="bold")
    sec.tick_params(length=0, pad=13); sec.spines["bottom"].set_visible(False)
    ax.tick_params(labelsize=8, colors="#444")
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:.2f}".replace(".", ",")))
    for s in ax.spines.values(): s.set_color("#bbbbbb")

# 1) Tagesspektren Mo 23.11. zu 00/06/12/18z, je drei Bandbreiten
t0 = tage[0]; f, v, zeiten, bw = band[t0]
kurven = {name: db_ueber_rural_bandbreite(f, v, bw, n) for name, n in BANDBREITEN_BINS.items()}
BBF = {"1.52 kHz": "#257de0", "2.75 kHz": "#f47230", "9.15 kHz": "#6a4ce2"}
fig, axs = plt.subplots(2, 2, figsize=(13, 8), sharex=True, sharey=True, constrained_layout=True)
for ax, hm in zip(axs.flat, FESTE_ZEITPUNKTE_UTC):
    z = dt.datetime.combine(t0, dt.time.fromisoformat(hm), UTC); ref_linien(ax); ach(ax)
    if z in zeiten:
        j = zeiten.index(z)
        for name in BANDBREITEN_BINS: ax.plot(f / 1e6, kurven[name][:, j], color=BBF[name], lw=1.0, label=f"RMS {name}".replace(".", ","))
        pf, pv, pz, pbw = peak[t0]
        if z in pz:
            ax.step(pf / 1e6, pv[:, pz.index(z)], where="mid", color=BBF["9.15 kHz"], lw=1.1, ls=(0, (4, 2)), label=f"Peak {pbw/1e3:.1f} kHz".replace(".", ","))
    else:
        ax.text(0.5, 0.5, "keine Daten", transform=ax.transAxes, ha="center", color="#444")
    nr = merkmale_bei(z)
    ax.set_title(f"{hm.replace(':','')}z" + (f"  · Merkmal {', '.join(map(str, nr))}" if nr else ""), loc="left", fontsize=10, color="#222")
for ax in axs[1]: ax.set_xlabel("Frequenz / MHz", fontsize=9)
for ax in axs[:, 0]: ax.set_ylabel("dB über Rural", fontsize=9)
h, l = axs[0, 0].get_legend_handles_labels()
h += [plt.Line2D([], [], color="#555", ls=s, lw=0.9) for s in ["-", "-.", "--"]]; l += ["Rural 0 dB", "Residential +5,3 dB", "City +9,6 dB"]
fig.legend(h, l, loc="outside lower center", ncol=6, fontsize=8.5, frameon=False)
fig.suptitle(f"Spektren 80 m · Station 332 · {WD[0]} {t0.strftime('%d.%m.%Y')} · RMS je Bandbreite, Peak gestrichelt · dB über Rural", x=0.01, ha="left", fontsize=11, color="#111")
fig.savefig(f"{OUT}/Spektren_80m_{t0}_00-06-12-18z.png", dpi=110); plt.close(fig)

# 2) Wochen-Spektrendiagramm: Mo–So untereinander, je 4 Linien (00/06/12/18z), eine Bandbreite
BB = "2.75 kHz"
fig, axs = plt.subplots(7, 1, figsize=(12, 16.5), sharex=True, sharey=True, constrained_layout=True)
for ax, t, w in zip(axs, tage, WD):
    f, v, zeiten, bw = band[t]; k = db_ueber_rural_bandbreite(f, v, bw, BANDBREITEN_BINS[BB])
    ref_linien(ax); ach(ax); fehlend, nrs = [], set()
    for hm in FESTE_ZEITPUNKTE_UTC:
        z = dt.datetime.combine(t, dt.time.fromisoformat(hm), UTC); nrs |= set(merkmale_bei(z))
        if z in zeiten: ax.plot(f / 1e6, k[:, zeiten.index(z)], color=ZEITFARBE[hm], lw=1.0, label=f"{hm.replace(':','')}z")
        pf, pv, pz, pbw = peak[t]
        if z in pz: ax.step(pf / 1e6, pv[:, pz.index(z)], where="mid", color=ZEITFARBE[hm], lw=1.0, ls=(0, (4, 2)))
        else: fehlend.append(f"{hm.replace(':','')}z")
    titel = f"{w} {t.strftime('%d.%m.%Y')}"
    if fehlend: titel += f"  · keine Daten: {', '.join(fehlend)}"
    if nrs: titel += f"  · Merkmal {', '.join(map(str, sorted(nrs)))}"
    ax.set_title(titel, loc="left", fontsize=10, color="#222"); ax.set_ylabel("dB ü. Rural", fontsize=8.5)
    ax.tick_params(axis="x", labelbottom=True)
axs[-1].set_xlabel("Frequenz / MHz", fontsize=9)
h = [plt.Line2D([], [], color=c, lw=1.4) for c in ZEITFARBE.values()] + [plt.Line2D([], [], color="#555", ls=s, lw=0.9) for s in ["-", "-.", "--"]]
h += [plt.Line2D([], [], color="#333", lw=1.2), plt.Line2D([], [], color="#333", lw=1.2, ls=(0, (4, 2)))]
l = [f"{k.replace(':','')}z" for k in ZEITFARBE] + ["Rural 0 dB", "Residential +5,3 dB", "City +9,6 dB", f"RMS {BB.replace('.', ',')}", "Peak 9,8 kHz"]
fig.legend(h, l, loc="outside lower center", ncol=9, fontsize=8.5, frameon=False)
fig.suptitle(f"Wochenvergleich Spektren 80 m (3,5–3,8 MHz) · Station 332 · KW 48/2026 · RMS {BB.replace('.', ',')} durchgezogen, Peak gestrichelt · dB über Rural", x=0.01, ha="left", fontsize=11, color="#111")
fig.savefig(f"{OUT}/Wochenvergleich_Spektren_80m_KW48_2026.png", dpi=110); plt.close(fig)
print("Merkmale:", [(x.nr, x.typ) for x in F])
