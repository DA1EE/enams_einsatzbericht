"""Helfer 'tagesgang': Tagesprofil des Rauschbodens je Band (Muster M5, Funktionen F6 und F7).

Drei Formen, die auf eine Quelle hinweisen (nur eine Station, keine Peilung):
1. Folgt dem Sonnenstand (SOLAR_WECHSELRICHTER): Median tagsüber (Sonnenhöhe > 5°) mindestens schwelle_db über dem
   Median nachts (Sonnenhöhe < −6°) und Korrelation des Pegels mit max(sin Sonnenhöhe, 0) mindestens min_r_sonne
   (F6, F7). Liegen Wetterdaten mit Sonnenscheindauer vor, wird der Tag-Nacht-Abstand je Tag mit der
   Sonnenscheindauer verglichen: sonnige Tage stärker = Hinweis auf Photovoltaik (warnung), sonst bleibt
   Ausbreitung als Erklärung möglich (info).
2. Von Dämmerung zu Dämmerung (DAEMMERUNGSSTOERER): nachts mindestens schwelle_db über tagsüber, und der Anstieg am
   Abend ist an mindestens min_anteil_tage der Tage eine scharfe Kante (größter Einzelschritt ≥ min_steilheit des
   Anstiegs) höchstens daemmerung_toleranz_min vom Sonnenuntergang entfernt. Die Raumwelle steigt dagegen allmählich.
3. Feste Uhrzeiten (WIEDERKEHRENDER_STOERER): Pegel relativ zum Tagesmedian an mindestens min_anteil_tage der Tage im
   selben Ortszeit-Fenster mindestens schwelle_db höher, mindestens min_dauer_min lang, mit scharfen Kanten im
   mittleren Tagesprofil (Sprung ≥ min_steilheit · schwelle_db zwischen zwei Messungen).
Alle Formen brauchen mindestens min_tage Tage mit Daten (je Tag mindestens die Hälfte der Messungen).
Tage (1) und Nächte (2), für die zu wenige Messungen vorliegen, nennt ab 0.2.0 die Kennzahl nicht_ausgewertet, auch die Nacht
vor dem ersten Tag. Vorher galten sie als Zeit ohne den Störer.
"""
from __future__ import annotations
import datetime as dt, math, warnings
from zoneinfo import ZoneInfo
import numpy as np
from .. import merkmale as mm
from ..referenz import sonnenhoehe, sonnenzeiten_utc
from ..zeitreihen import Bandreihe, bandpegel, ganze_tage, nanmedian, tagesbereiche, z
from . import helfer

STANDARD = {"threshold_db": 3.0, "min_days": 3, "min_r_sun": 0.7, "min_r_irradiance": 0.4, "twilight_tolerance_min": 45,
            "min_fraction_days": 0.6, "min_steepness": 0.4, "min_duration_min": 60, "timezone": "Europe/Berlin"}


def tage_mit_daten(r: Bandreihe, raster_min: int) -> list[dt.date]:
    """UTC days on which at least half of the measurements have a level for this band."""
    return ganze_tage((t for t, x in zip(r.zeiten, r.pegel) if not np.isnan(x)), raster_min)[0]


def naechte(r: Bandreihe, standort: dict) -> dict[dt.date, tuple[dt.datetime, dt.datetime]]:
    """Sunset to sunrise for every night of the period, by the day on which it begins (the first one on the day before)."""
    out, lat, lon = {}, standort["lat"], standort["lon"]
    for i in range(-1, (r.zeiten[-1].date() - r.zeiten[0].date()).days + 1):
        d = r.zeiten[0].date() + dt.timedelta(days=i)
        unter, auf = sonnenzeiten_utc(d, lat, lon)[1], sonnenzeiten_utc(d + dt.timedelta(days=1), lat, lon)[0]
        if unter is not None and auf is not None:
            out[d] = unter, auf
    return out


def sonne(r, h: np.ndarray, p: dict, wetter) -> dict | None:
    gueltig = ~np.isnan(r.pegel)
    tag, nacht = gueltig & (h > 5), gueltig & (h < -6)
    if tag.sum() < 6 or nacht.sum() < 6:
        return None
    abstand = float(nanmedian(r.pegel[tag]) - nanmedian(r.pegel[nacht]))
    x = np.clip(np.sin(np.radians(h)), 0, None)
    rs = float(np.corrcoef(r.pegel[gueltig], x[gueltig])[0, 1]) if np.std(r.pegel[gueltig]) > 0 else 0.0
    if abstand < p["threshold_db"] or rs < p["min_r_sun"]:
        return None
    je_tag, sonnenschein = {}, {}
    for d in sorted({t.date() for t in r.zeiten}):
        m = np.array([t.date() == d for t in r.zeiten])
        if (m & tag).sum() >= 3 and (m & nacht).sum() >= 3:
            je_tag[d] = float(nanmedian(r.pegel[m & tag]) - nanmedian(r.pegel[m & nacht]))
    if wetter is not None:
        for s in wetter.stunden:
            if s.get("sonnenschein") is not None:
                sonnenschein[s["zeit"].date()] = sonnenschein.get(s["zeit"].date(), 0.0) + s["sonnenschein"]
    gemeinsam = [d for d in je_tag if d in sonnenschein]
    r_einstr = None
    if len(gemeinsam) >= 4 and np.std([sonnenschein[d] for d in gemeinsam]) > 0:
        from scipy.stats import spearmanr
        r_einstr = float(spearmanr([je_tag[d] for d in gemeinsam], [sonnenschein[d] for d in gemeinsam]).statistic)
    return {"tag_minus_nacht_db": round(abstand, 1), "r_sonne": round(rs, 2),
            "r_sonnenschein": None if r_einstr is None else round(r_einstr, 2), "tage": len(je_tag),
            "tage_mit_anstieg": [d.isoformat() for d, v in je_tag.items() if v >= p["threshold_db"] / 2],
            **mm.nicht_ausgewertet(tagesbereiche({t.date() for t in r.zeiten} - je_tag.keys()))}


def daemmerung(r, h: np.ndarray, schritt: dt.timedelta, standort: dict, p: dict) -> dict | None:
    gueltig = ~np.isnan(r.pegel)
    tag, nacht = gueltig & (h > 5), gueltig & (h < -6)
    if tag.sum() < 6 or nacht.sum() < 6:
        return None
    hub = float(nanmedian(r.pegel[nacht]) - nanmedian(r.pegel[tag]))
    if hub < p["threshold_db"]:
        return None
    tol = dt.timedelta(minutes=p["twilight_tolerance_min"])
    tage, treffer, beginne = sorted({t.date() for t in r.zeiten}), [], []
    for d in tage:
        _, unter = sonnenzeiten_utc(d, standort["lat"], standort["lon"])
        if unter is None:
            continue
        ix = [i for i, t in enumerate(r.zeiten) if abs(t - unter) <= 3 * tol and gueltig[i]]
        if len(ix) < 6:
            continue
        seg = r.pegel[ix]
        schritte = np.diff(seg)
        j = int(np.argmax(schritte))
        if any(r.zeiten[ix[k + 1]] - r.zeiten[ix[k]] > 1.5 * schritt for k in range(len(ix) - 1)):
            continue
        anstieg = float(nanmedian(seg[j + 1:]) - nanmedian(seg[:j + 1]))
        beginn = r.zeiten[ix[j + 1]]
        if anstieg >= p["threshold_db"] / 2 and schritte[j] >= p["min_steepness"] * anstieg and abs(beginn - unter) <= tol:
            treffer.append(d)
            beginne.append(int((beginn - unter).total_seconds() // 60))
    if len(tage) == 0 or len(treffer) < max(p["min_days"], math.ceil(p["min_fraction_days"] * len(tage))):
        return None
    return {"nacht_minus_tag_db": round(hub, 1), "tage_mit_kante": len(treffer), "tage": len(tage),
            "beginn_nach_sonnenuntergang_min": int(np.median(beginne))}


def feste_zeiten(r, raster_min: int, tz: ZoneInfo, p: dict) -> list[dict]:
    """Ortszeit-Fenster, in denen der Pegel an den meisten Tagen über dem Tagesmedian liegt."""
    n_slots = 24 * 60 // raster_min
    lokal = [t.astimezone(tz) for t in r.zeiten]
    tage = sorted({t.date() for t in lokal})
    hoch = np.zeros((len(tage), n_slots)) * np.nan
    rel = np.zeros((len(tage), n_slots)) * np.nan
    for ti, d in enumerate(tage):
        ix = [i for i, t in enumerate(lokal) if t.date() == d and not np.isnan(r.pegel[i])]
        if len(ix) < n_slots / 2:
            continue
        med = nanmedian(r.pegel[ix])
        for i in ix:
            s = (lokal[i].hour * 60 + lokal[i].minute) // raster_min
            rel[ti, s] = r.pegel[i] - med
            hoch[ti, s] = rel[ti, s] >= p["threshold_db"]
    tage_ok = ~np.all(np.isnan(rel), axis=1)
    if tage_ok.sum() < p["min_days"]:
        return []
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        anteil = np.nanmean(hoch[tage_ok], axis=0)
    profil = nanmedian(rel[tage_ok], 0)
    an = np.nan_to_num(anteil) >= p["min_fraction_days"]
    out, s = [], 0
    while s < n_slots:
        if not an[s]:
            s += 1
            continue
        e = s
        while e + 1 < n_slots and an[e + 1]:
            e += 1
        dauer = (e - s + 1) * raster_min
        kante = p["min_steepness"] * p["threshold_db"]
        links = s > 0 and profil[s] - profil[s - 1] >= kante
        rechts = e + 1 < n_slots and profil[e] - profil[e + 1] >= kante
        if dauer >= p["min_duration_min"] and links and rechts:
            out.append({"von": dt.time(s * raster_min // 60, s * raster_min % 60),
                        "bis": dt.time(((e + 1) * raster_min // 60) % 24, (e + 1) * raster_min % 60),
                        "anstieg_db": round(float(nanmedian(profil[s:e + 1])), 1),
                        "anteil_tage": round(float(np.nanmin(anteil[s:e + 1])), 2), "tage": int(tage_ok.sum())})
        s = e + 1
    return out


def _spans_lokal(r, fenster: dict, tz: ZoneInfo, schritt: dt.timedelta) -> list[tuple[dt.datetime, dt.datetime]]:
    out = []
    for d in sorted({t.astimezone(tz).date() for t in r.zeiten}):
        a = dt.datetime.combine(d, fenster["von"], tz)
        b = dt.datetime.combine(d if fenster["bis"] > fenster["von"] else d + dt.timedelta(days=1), fenster["bis"], tz)
        if any(a <= t < b and not np.isnan(v) for t, v in zip(r.zeiten, r.pegel)):
            out.append((a.astimezone(dt.timezone.utc), b.astimezone(dt.timezone.utc)))
    return out


@helfer("tagesgang", "0.2.0", "Tagesprofil je Band: folgt dem Sonnenstand, von Dämmerung zu Dämmerung oder feste Uhrzeiten",
        ("SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER", "WIEDERKEHRENDER_STOERER"))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("tagesgang", {}).items() if x in STANDARD}, **parameter}
    if not k.standort:
        return []
    tz, schritt = ZoneInfo(p["timezone"]), dt.timedelta(minutes=k.raster_min)
    lat, lon = k.standort["lat"], k.standort["lon"]
    out = []
    for r in bandpegel(k.spektren, k.cfg):
        tage = tage_mit_daten(r, k.raster_min)
        if len(tage) < p["min_days"]:
            continue
        h = np.array([sonnenhoehe(t, lat, lon) for t in r.zeiten])
        s = sonne(r, h, p, getattr(k, "wetter", None))
        if s:
            belegt = s["r_sonnenschein"] is not None and s["r_sonnenschein"] >= p["min_r_irradiance"]
            text = (f"{r.name}: Pegel tagsüber {z(s['tag_minus_nacht_db'])} dB über nachts und folgt dem Sonnenstand "
                    f"(r = {z(s['r_sonne'], 2)})")
            text += (f"; an sonnigen Tagen stärker (r = {z(s['r_sonnenschein'], 2)} mit der Sonnenscheindauer) – Hinweis auf Photovoltaik"
                     if belegt else "; Ausbreitung über die Ionosphäre als Erklärung nicht ausgeschlossen")
            spans = []
            for d in s["tage_mit_anstieg"]:
                auf, unter = sonnenzeiten_utc(dt.date.fromisoformat(d), lat, lon)
                if auf is not None:
                    spans.append((auf, unter))
            gliederung = [mm.punkt(f"{r.name}: Pegel tagsüber {z(s['tag_minus_nacht_db'])} dB über nachts"),
                          mm.punkt(f"folgt dem Sonnenstand (r = {z(s['r_sonne'], 2)})"),
                          mm.punkt(f"an sonnigen Tagen stärker (r = {z(s['r_sonnenschein'], 2)} mit der Sonnenscheindauer)",
                                   "Hinweis auf Photovoltaik") if belegt else
                          mm.punkt("Ausbreitung über die Ionosphäre als Erklärung nicht ausgeschlossen")]
            out.append(mm.Merkmal("Tagesgang Sonne", "warnung" if belegt else "info", text, spans or [(r.zeiten[0], r.zeiten[-1])],
                                  kategorie="SOLAR_WECHSELRICHTER", kennzahlen={**r.kennzahlen, **s}, gliederung=gliederung))
        dm = daemmerung(r, h, schritt, k.standort, p)
        if dm:
            text = (f"{r.name}: Pegel nachts {z(dm['nacht_minus_tag_db'])} dB über tagsüber; Anstieg als scharfe Kante etwa "
                    f"{dm['beginn_nach_sonnenuntergang_min']:+d} min nach Sonnenuntergang an {dm['tage_mit_kante']} von {dm['tage']} Tagen "
                    "(Beleuchtung mit Dämmerungsschalter?)")
            nacht = naechte(r, k.standort)
            spans = [x for d, x in nacht.items() if d in tage]
            gliederung = [mm.punkt(f"{r.name}: Pegel nachts {z(dm['nacht_minus_tag_db'])} dB über tagsüber"),
                          mm.punkt(f"Anstieg als scharfe Kante etwa {dm['beginn_nach_sonnenuntergang_min']:+d} min nach Sonnenuntergang",
                                   f"an {dm['tage_mit_kante']} von {dm['tage']} Tagen"),
                          mm.punkt("Beleuchtung mit Dämmerungsschalter?")]
            out.append(mm.Merkmal("Tagesgang Dämmerung", "warnung", text, spans, kategorie="DAEMMERUNGSSTOERER",
                                  kennzahlen={**r.kennzahlen, **dm, **mm.nicht_ausgewertet([x for d, x in nacht.items() if d not in tage])},
                                  gliederung=gliederung))
        for f in feste_zeiten(r, k.raster_min, tz, p):
            text = (f"{r.name}: täglich {f['von']:%H:%M}–{f['bis']:%H:%M} Uhr Ortszeit um {z(f['anstieg_db'])} dB über dem "
                    f"Tagesmedian, an mindestens {round(f['anteil_tage'] * 100)} % von {f['tage']} Tagen, mit scharfen Kanten")
            gliederung = [mm.punkt(f"{r.name}: täglich {f['von']:%H:%M}–{f['bis']:%H:%M} Uhr Ortszeit"),
                          mm.punkt(f"{z(f['anstieg_db'])} dB über dem Tagesmedian, mit scharfen Kanten"),
                          mm.punkt(f"an mindestens {round(f['anteil_tage'] * 100)} % von {f['tage']} Tagen")]
            out.append(mm.Merkmal("Wiederkehrend zu festen Uhrzeiten", "warnung", text, _spans_lokal(r, f, tz, schritt),
                                  kategorie="WIEDERKEHRENDER_STOERER",
                                  kennzahlen={**r.kennzahlen, **f, "von": f"{f['von']:%H:%M}", "bis": f"{f['bis']:%H:%M}",
                                              "zeitzone": p["timezone"]},
                                  gliederung=gliederung))
    return out
