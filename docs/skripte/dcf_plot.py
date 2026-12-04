import sys, os, json, datetime as dt, numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
base = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(base, "lib"))
from dcf77 import levels, BANDWIDTHS
from findings import check
d, out = sys.argv[1], sys.argv[2]
cfg = json.load(open(os.path.join(base, "config.json")))["dcf77"]
exp, tol = cfg["erwartung_dbuvm"], cfg["toleranz_db"]; lo_ok, hi_ok = exp - tol, exp + tol
F0, DF = 66222.0, 305.173
days = [dt.date(2026,11,23)+dt.timedelta(i) for i in range(7)]; wd = ["Mo","Di","Mi","Do","Fr","Sa","So"]
a, b = int((70000-F0)//DF), int((85000-F0)//DF)+1
t_all, series, present, dcf = [], {k: [] for k in BANDWIDTHS}, {}, []
for day in days:
    df = pd.read_csv(f"{d}/RSFS332_{day}_300.csv", sep=";", decimal=",", index_col=0, skiprows=lambda r: r != 0 and not (a+1 <= r <= b+1))
    f = df.index.values.astype(float); grid = np.full((len(f), 144), np.nan)
    for c in df.columns:
        h, m = map(int, c.split(":")); grid[:, (h*60+m)//10] = df[c].values
    present[day] = set(np.where(~np.all(np.isnan(grid), axis=0))[0])
    lv = levels(f, grid)
    for k in BANDWIDTHS: series[k].extend(lv[k])
    t_all.extend([dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=10*s) for s in range(144)])
    car = (f > 77300) & (f < 77700); noi = ((f > 75500) & (f < 77000)) | ((f > 78000) & (f < 79500))
    for s in sorted(present[day]): dcf.append((day, s, grid[car, s].max(), np.median(grid[noi, s]), lv["1.52 kHz"][s], lv["9.15 kHz"][s]))
t_all = np.array(t_all); findings = check(days, present, pd.DataFrame(dcf, columns=["tag","slot","traeger","rauschen","l152","l915"]), bw_thresh=cfg["bandbreiten_schwelle_db"])
for fd in findings: print(fd.nr, fd.typ, "|", fd.text)
# Kennzahlen
print(f"Gültig {lo_ok:.0f}–{hi_ok:.0f} dBµV/m")
stats = {}
for k, v in series.items():
    v = np.array(v); m = ~np.isnan(v); ok = (v[m] >= lo_ok) & (v[m] <= hi_ok)
    stats[k] = (np.median(v[m]), 100*ok.mean(), 100*(v[m] < lo_ok).mean(), 100*(v[m] > hi_ok).mean())
    print(f"{k}: Median {stats[k][0]:.1f}, gültig {stats[k][1]:.1f} %, darunter {stats[k][2]:.1f} %, darüber {stats[k][3]:.1f} %, n={m.sum()}")
dd = np.array(series["9.15 kHz"]) - np.array(series["1.52 kHz"]); dd = dd[~np.isnan(dd)]
print("Differenz 9,15 - 1,52 kHz: Median %.2f dB, p95 %.2f, max %.2f, Anteil > 1 dB %.1f %%, > 3 dB %.1f %%" % (np.median(dd), np.percentile(dd,95), dd.max(), 100*(dd>1).mean(), 100*(dd>3).mean()))
dd2 = np.array(series["2.75 kHz"]) - np.array(series["1.52 kHz"]); dd2 = dd2[~np.isnan(dd2)]
print("Differenz 2,75 - 1,52 kHz: Median %.2f dB, p95 %.2f, max %.2f" % (np.median(dd2), np.percentile(dd2,95), dd2.max()))
# Plot
fig, ax = plt.subplots(figsize=(13, 5.2), constrained_layout=True)
t0, t1 = dt.datetime(2026,11,23), dt.datetime(2026,11,30)
ax.axhspan(lo_ok, hi_ok, color="#d9f2d9", zorder=0); ax.axhspan(0, lo_ok, color="#fbe0e0", zorder=0); ax.axhspan(hi_ok, 80, color="#fbe0e0", zorder=0)
ax.axhline(exp, color="#5a8f5a", lw=0.8, ls=":", zorder=1)
cols = {"1.52 kHz": "#257de0", "2.75 kHz": "#f47230", "9.15 kHz": "#6a4ce2"}
lws = {"1.52 kHz": 1.2, "2.75 kHz": 1.2, "9.15 kHz": 1.2}
for k in BANDWIDTHS:
    ax.plot(t_all, series[k], color=cols[k], lw=lws[k], label=f"{k}  (Median {stats[k][0]:.1f} dBµV/m, {stats[k][1]:.0f} % gültig)", zorder=3)
for day in days[1:]: ax.axvline(dt.datetime.combine(day, dt.time()), color="#888", lw=0.6, zorder=2)
for i, day in enumerate(days):
    ax.text(dt.datetime.combine(day, dt.time(12)), 78, f"{wd[i]} {day.strftime('%d.%m.')}", ha="center", va="top", fontsize=9, color="#222")
from markers import place, cluster
items = []
for fd in findings:
    for x0, x1 in cluster([(mdates.date2num(a), mdates.date2num(b)) for a, b in fd.spans], 0.12):
        items.append(((x0+x1)/2, (fd, mdates.num2date(x0), mdates.num2date(x1))))
for x, lvl, (fd, s0, s1) in place(items, min_dx=0.12):
    c = "#c00000" if fd.schwere == "fehler" else "#222"; y = 68 + 4.5*lvl
    ax.plot([s0, s0, s1, s1], [y-2, y, y, y-2], color=c, lw=1.4, zorder=6)
    ax.text(mdates.num2date(x), y, str(fd.nr), ha="center", va="center", fontsize=8, fontweight="bold", color=c, zorder=7,
            bbox=dict(boxstyle="circle,pad=0.22", fc="white", ec=c, lw=1.2))
ax.text(t0 + dt.timedelta(hours=1), hi_ok + 0.6, f"gültig {lo_ok:.0f}–{hi_ok:.0f} dBµV/m ({cfg['standort']}, {exp:.0f} ± {tol:.0f})", fontsize=8, color="#2e6b2e", va="bottom")
ax.set_xlim(t0, t1); ax.set_ylim(0, 80); ax.set_yticks(range(0, 81, 10))
ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 6, 12, 18])); ax.xaxis.set_major_formatter(mdates.DateFormatter("%H"))
ax.set_ylabel("Feldstärke / dBµV/m", fontsize=9); ax.set_xlabel("Uhrzeit (UTC)", fontsize=9); ax.tick_params(labelsize=8, colors="#444")
for sp in ax.spines.values(): sp.set_color("#bbbbbb")
ax.legend(loc="lower left", fontsize=8.5, frameon=True, facecolor="white", edgecolor="#ccc")
ax.set_title("DCF77-Referenzsignal (77,5 kHz) · Station 332 · KW 48/2026 · Antennenprüfung", loc="left", fontsize=11, color="#111")
fig.savefig(f"{out}/DCF77_KW48_2026.png", dpi=120)
