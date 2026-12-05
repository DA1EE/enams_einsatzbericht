"""Prototyp: Banddiagramm 80 m (10-min-Werte) mit Merkmalen (Zahlen) und Eingriffen vor Ort (Buchstaben). Eingriffe = fiktives Beispiel."""
import sys, os, datetime as dt, numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
d, out = sys.argv[1], sys.argv[2]
F0, DF = 66222.0, 305.173
day = dt.date(2026, 11, 23)
a, b = int(np.ceil((3.5e6-F0)/DF)), int(np.floor((3.8e6-F0)/DF))
df = pd.read_csv(f"{d}/RSFS332_{day}_300.csv", sep=";", decimal=",", index_col=0, skiprows=lambda r: r != 0 and not (a+1 <= r <= b+1))
f = df.index.values.astype(float); g = np.full((len(f), 144), np.nan)
for c in df.columns:
    h, m = map(int, c.split(":")); g[:, (h*60+m)//10] = df[c].values
fm = f/1e6; rural = 67.2-27.7*np.log10(fm)+20*np.log10(fm)+10*np.log10(DF)-95.5
y = np.nanmedian(g - rural[:, None], axis=0)
t = np.array([dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=10*s) for s in range(144)])
# Merkmale (Zahlen) – aus den Daten: Stunde 23 UTC fehlt im CSV-Tagesexport
leer = np.isnan(y)
merkmale = [(1, "Systematische Lücke 23:00–24:00 UTC (CSV-Tagesexport)", [(t[leer][0], t[leer][-1] + dt.timedelta(minutes=10))])] if leer.any() else []
# Eingriffe (Buchstaben) – FIKTIVES BEISPIEL
E = [("a", "Wallbox ausgeschaltet", dt.datetime(2026,11,23,16,0), dt.datetime(2026,11,23,16,40)),
     ("b", "LED-Beleuchtung Wohnzimmer ausgeschaltet", dt.datetime(2026,11,23,18,30), None),
     ("c", "Router umgesteckt (andere Steckdosenleiste)", dt.datetime(2026,11,23,18,50), dt.datetime(2026,11,23,20,10))]
def med(t0, t1):
    j = [(t0 <= x < t1) and not np.isnan(v) for x, v in zip(t, y)]
    return np.median(y[j]) if sum(j) >= 2 else np.nan
w = dt.timedelta(minutes=30)
fig = plt.figure(figsize=(13, 6.4)); ax = fig.add_axes([0.06, 0.36, 0.92, 0.56])
ax.axhline(5, color="#c00000", lw=0.9, ls="--", zorder=2); ax.text(t[1], 5.4, "Schwelle 5 dB", fontsize=8, color="#c00000")
ax.axhline(0, color="#666", lw=0.8, zorder=2)
for e in E:                                         # Eingriffsbereich: hinterlegt, Buchstabe im Quadrat unten
    t0, t1 = e[2], e[3] or e[2]
    if e[3]: ax.axvspan(t0, t1, color="#e8e0f5", zorder=0)
    ax.axvline(t0, color="#5b3fa8", lw=1.1, zorder=3)
    if e[3]: ax.axvline(t1, color="#5b3fa8", lw=1.1, ls=":", zorder=3)
    ax.text(t0, -7.2, e[0], ha="center", va="center", fontsize=8.5, fontweight="bold", color="#5b3fa8", zorder=7,
            bbox=dict(boxstyle="square,pad=0.28", fc="white", ec="#5b3fa8", lw=1.2))
ax.plot(t, y, color="#257de0", lw=1.6, zorder=4, label="80 m, Median über das Band, 10-min-Werte (RMS)")
for nr, _, spans in merkmale:                       # Merkmale: Klammer + Zahl im Kreis oben
    for s0, s1 in spans:
        ax.plot([s0, s0, s1, s1], [25, 26.5, 26.5, 25], color="#222", lw=1.3, zorder=6)
        ax.text(s0 + (s1-s0)/2, 26.5, str(nr), ha="center", va="center", fontsize=8, fontweight="bold", color="#222", zorder=7,
                bbox=dict(boxstyle="circle,pad=0.22", fc="white", ec="#222", lw=1.2))
ax.set_xlim(t[0], t[0] + dt.timedelta(days=1)); ax.set_ylim(-10, 30)
ax.xaxis.set_major_locator(mdates.HourLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%H"))
ax.set_ylabel("dB über Rural (ITU-R P.372)", fontsize=9); ax.set_xlabel("Uhrzeit (UTC)", fontsize=9); ax.tick_params(labelsize=8, colors="#444")
for sp in ax.spines.values(): sp.set_color("#bbb")
ax.legend(loc="upper left", fontsize=8.5, frameon=True, edgecolor="#ccc")
ax.set_title("80 m · Station 332 · Mo 23.11.2026 · Merkmale (1, 2, …) und Eingriffe vor Ort (a, b, …)", loc="left", fontsize=11)
ax.text(0.5, 0.5, "BEISPIEL – Eingriffe fiktiv", transform=ax.transAxes, fontsize=30, color="#5b3fa8", alpha=0.10, ha="center", va="center", rotation=12)
zeilen = ["Merkmale"] + [f"  {nr}  {txt}" for nr, txt, _ in merkmale] + ["", "Eingriffe vor Ort (Beispiel, fiktiv)  –  Zeiten UTC  –  Pegeländerung 80 m (Median 30 min davor/danach)"]
for bu, txt, t0, t1 in E:
    d1 = round(med(t0, t0+w) - med(t0-w, t0), 1) + 0.0
    s = f"  {bu}  {(format(t0, '%H:%M') + ('–' + format(t1, '%H:%M') if t1 else '')):<11}  {txt:<48} Schalten {d1:+.1f} dB"
    if t1: s += f",  Rückschalten {med(t1, t1+w) - med(t1-w, t1):+.1f} dB"
    zeilen.append(s.replace(".", ","))
zeilen.append("  → Änderungen unter 3 dB: kein Merkmal 'Wirkung Eingriff' (Schwelle konfigurierbar)")
fig.text(0.06, 0.25, "\n".join(zeilen), fontsize=8.6, family="DejaVu Sans Mono", va="top", color="#222")
fig.savefig(f"{out}/eingriffe_80m_2026-11-23_beispiel.png", dpi=120)
