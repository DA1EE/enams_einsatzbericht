import sys, os, json, datetime as dt, numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.patheffects as pe
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from sun import sun_times, fmt, DEFAULT_LOCATION
from findings import check
from dcf77 import levels
d, out = sys.argv[1], sys.argv[2]
cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
cfg = json.load(open(cfg_path)) if os.path.exists(cfg_path) else {}
loc = cfg.get("sun_location", DEFAULT_LOCATION)
F0, DF, B = 66222.0, 305.173, 305.173
def rows_for(lo, hi): return int(np.ceil((lo-F0)/DF)), int(np.floor((hi-F0)/DF))
def rural_dbuv(f_hz, b=B):
    fm = f_hz/1e6; return 67.2-27.7*np.log10(fm) + 20*np.log10(fm) + 10*np.log10(b) - 95.5
def load(day, ranges):
    idx = set()
    for lo, hi in ranges:
        a, b = rows_for(lo, hi); idx |= set(range(a+1, b+2))
    df = pd.read_csv(f"{d}/RSFS332_{day}_300.csv", sep=";", decimal=",", index_col=0, skiprows=lambda r: r != 0 and r not in idx)
    f = df.index.values.astype(float); grid = np.full((len(f), 144), np.nan)
    for c in df.columns:
        h, m = map(int, c.split(":")); grid[:, (h*60+m)//10] = df[c].values
    return f, grid
days = [dt.date(2026,11,23)+dt.timedelta(i) for i in range(7)]
wd = ["Mo","Di","Mi","Do","Fr","Sa","So"]
data, present, dcf = {}, {}, []
for day in days:
    f, g = load(day.isoformat(), [(3.5e6, 3.8e6), (70000, 85000)])
    band = (f >= 3.5e6); fb = f[band]; data[day] = (fb, g[band] - rural_dbuv(fb)[:, None])
    present[day] = set(np.where(~np.all(np.isnan(g), axis=0))[0])
    fl = f[~band]; gl = g[~band]
    car = (fl > 77300) & (fl < 77700); noi = ((fl > 75500) & (fl < 77000)) | ((fl > 78000) & (fl < 79500))
    lv = levels(fl, gl)
    for s in sorted(present[day]):
        dcf.append((day, s, gl[car, s].max(), np.median(gl[noi, s]), lv["1.52 kHz"][s], lv["9.15 kHz"][s]))
findings = check(days, present, pd.DataFrame(dcf, columns=["tag", "slot", "traeger", "rauschen", "l152", "l915"]),
                 bw_thresh=cfg.get("dcf77", {}).get("bandbreiten_schwelle_db", 3.0))
cmap = matplotlib.colormaps["turbo"].copy(); cmap.set_bad("#f2f2f2")
stroke = [pe.Stroke(linewidth=3, foreground="black"), pe.Normal()]
sev_col = {"fehler": "#c00000", "warnung": "#222222", "info": "#555555"}
fig = plt.figure(figsize=(13, 19.5), constrained_layout=True)
gs = fig.add_gridspec(8, 1, height_ratios=[1]*7 + [0.9])
axes = [fig.add_subplot(gs[i]) for i in range(7)]
for ax in axes[1:]: ax.sharex(axes[0]); ax.sharey(axes[0])
for ax, day, w in zip(axes, days, wd):
    f, g = data[day]
    im = ax.pcolormesh(np.arange(145)/6, np.r_[f, f[-1]+DF]/1e6, g, cmap=cmap, vmin=-5, vmax=40, shading="flat", rasterized=True)
    for a, b in [(min(r), max(r)) for r in [[s] for s in []]]: pass
    miss = sorted(set(range(144)) - present[day]); 
    for s in miss: ax.axvspan(s/6, (s+1)/6, facecolor="none", edgecolor="#9a9a9a", hatch="///", lw=0)
    rise, sset = sun_times(day, loc)
    for h, sym in [(rise, "↑"), (sset, "↓")]:
        ax.axvline(h, color="white", lw=1.4, ls=(0, (5, 3)), path_effects=stroke, zorder=5)
        ax.text(h, 1.01, f"{sym} {fmt(h)}", transform=ax.get_xaxis_transform(), ha="center", va="bottom", fontsize=8, color="#222")
    # Findings-Marker (ohne Überlappung)
    from markers import place, cluster
    items = []
    for fd in findings:
        sp = [(s0.hour + s0.minute/60, s0.hour + s0.minute/60 + (s1 - s0).total_seconds()/3600) for s0, s1 in fd.spans if s0.date() == day]
        for x0, x1 in cluster(sp, 0.45):
            items.append(((x0+x1)/2, (fd, x0, x1)))
    for x, lvl, (fd, x0, x1) in place(items, min_dx=0.45):
        c = sev_col[fd.schwere]; y = 0.86 - 0.13*lvl
        ax.plot([x0, x0, x1, x1], [y-0.06, y, y, y-0.06], transform=ax.get_xaxis_transform(), color=c, lw=1.6, zorder=7, clip_on=False)
        ax.text(x, y, str(fd.nr), transform=ax.get_xaxis_transform(), ha="center", va="center", fontsize=8.5,
                fontweight="bold", color=c, zorder=8, bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec=c, lw=1.4))
    ax.set_title(f"{w} {day.strftime('%d.%m.%Y')}", loc="left", fontsize=10, color="#222")
    ax.set_ylabel("MHz", fontsize=9)
    ax.set_xticks(range(0, 25)); ax.set_xticks(np.arange(0, 24, 1/6), minor=True)
    ax.tick_params(axis="x", which="both", labelbottom=True, labelsize=8, colors="#444"); ax.tick_params(axis="y", labelsize=8, colors="#444")
    ax.set_xticklabels([f"{h:02d}" for h in range(25)]); ax.set_xlim(0, 24)
    for sp in ax.spines.values(): sp.set_color("#bbbbbb")
axes[-1].set_xlabel("Uhrzeit (UTC)", fontsize=9)
cb = fig.colorbar(im, ax=axes, shrink=0.45, pad=0.01); cb.set_label("dB über Rural (b = 305 Hz)", fontsize=9); cb.ax.tick_params(labelsize=8)
lax = fig.add_subplot(gs[7]); lax.axis("off")
lax.text(0, 1, "Findings der Plausibilitätsprüfung", fontsize=11, fontweight="bold", va="top", color="#111", transform=lax.transAxes)
for i, fd in enumerate(findings):
    ds = sorted({s[0].date() for s in fd.spans})
    lab = lambda x: wd[x.weekday()] + " " + x.strftime("%d.%m.")
    days_txt = f"{lab(ds[0])}–{lab(ds[-1])}, täglich" if len(ds) >= 5 else ", ".join(lab(x) for x in ds)
    y = 0.80 - i*0.14
    c = sev_col[fd.schwere]
    lax.text(0.008, y, f"{fd.nr}", fontsize=9, fontweight="bold", color=c, va="center", ha="center", transform=lax.transAxes,
             bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec=c, lw=1.2), in_layout=False)
    lax.text(0.03, y, f"{fd.typ} · {fd.schwere} · {days_txt}:  {fd.text}", fontsize=8.5, va="center", color="#222", transform=lax.transAxes, in_layout=False)
fig.suptitle(f"Wochenvergleich 80 m (3,5–3,8 MHz) · Station 332 · KW 48/2026 · RMS     "
             f"gestrichelt: Sonnenaufgang ↑ / -untergang ↓, {loc['name']} ({loc['lat']:.2f}° N, {loc['lon']:.2f}° E)",
             x=0.01, ha="left", fontsize=11, color="#111")
fig.savefig(f"{out}/Wochenvergleich_80m_KW48_2026.png", dpi=110)
for fd in findings: print(fd.nr, fd.typ, fd.schwere, fd.text, len(fd.spans))
