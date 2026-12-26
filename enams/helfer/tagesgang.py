"""Helfer 'tagesgang': Tagesprofil des Rauschbodens je Band (Muster M5, Funktionen F6 und F7).

Drei Formen, die auf eine Quelle hinweisen (nur eine Station, keine Peilung):
1. Folgt dem Sonnenstand (SOLAR_WECHSELRICHTER): Median tagsüber (Sonnenhöhe > 5°) mindestens threshold_db über dem
   Median nachts (Sonnenhöhe < −6°) und Korrelation des Pegels mit max(sin Sonnenhöhe, 0) mindestens min_r_sun
   (F6, F7). Liegen Wetterdaten mit Sonnenscheindauer vor, wird der Tag-Nacht-Abstand je Tag mit der
   Sonnenscheindauer verglichen: sonnige Tage stärker = Hinweis auf Photovoltaik (warnung), sonst bleibt
   Ausbreitung als Erklärung möglich (info). Ab 0.3.0 zählt der Vergleich nur, wenn die Rangkorrelation mindestens
   min_r_irradiance beträgt und der Zufall sie höchstens mit max_p_irradiance ergäbe (zeitreihen.rangtest, einseitig);
   dafür braucht es mindestens vier Tage. Bis 0.2.0 fehlte diese Prüfung: Ohne jeden Zusammenhang entstand der Hinweis
   bei vier Tagen in 35 %, bei sieben in 16 % der Fälle, jetzt in 2 bis 6 %.
2. Von Dämmerung zu Dämmerung (DAEMMERUNGSSTOERER): nachts mindestens threshold_db über tagsüber, und der Anstieg am
   Abend ist an mindestens min_fraction_days der Tage eine scharfe Kante (größter Einzelschritt ≥ min_steepness des
   Anstiegs) höchstens twilight_tolerance_min vom Sonnenuntergang entfernt. Die Raumwelle steigt dagegen allmählich.
3. Feste Uhrzeiten (WIEDERKEHRENDER_STOERER): ein tägliches Fenster in Ortszeit. Ab 0.3.0 gilt der Tag als Ring:
   Fenster dürfen über Mitternacht reichen und länger als 12 h sein (dann nennt der Text auch die Zeit der Absenkung).
   a) Suche im mittleren Tagesprofil (Median je Uhrzeit, jeder Tag um seinen Median bereinigt): das Fenster, das sich
      am deutlichsten von der übrigen Zeit abhebt (bogen), danach im Rest das nächste. Sinkt der Pegel darin zwischendurch
      um mindestens die halbe Höhe und threshold_db, sind es zwei Fenster mit einer Pause (hohe_zeiten). Höhe = Median im
      Fenster minus Median aller Pausen, mindestens threshold_db; Fenster und Pausen mindestens min_duration_min.
   b) Prüfung an jedem einzelnen Tag (vorkommen): Aktiv ist die Quelle, wenn der Pegel im Fenster mindestens die halbe
      Höhe über den Pausen davor und danach liegt. Beginn und Ende sind scharf, wenn der Pegel höchstens
      edge_tolerance_min daneben um mindestens die halbe Höhe springt, und zwar zwischen zwei Messungen und im Median
      dreier Messungen davor und danach. Aktiv sein muss sie an mindestens min_fraction_days der Tage und an mindestens
      min_days Tagen. Von allen Kanten dieser Tage, Beginn und Ende zusammen, müssen mindestens min_fraction_days scharf
      sein; Kanten in einer Messlücke oder am Rand der Daten zählen nicht mit.
   Die Kanten der einzelnen Tage trennen eine Quelle von der Ausbreitung: Nachts steigt das Rauschen der unteren Bänder
   jeden Tag zur selben Zeit, aber allmählich. Gemeinsam zählen sie, weil viele Quellen nur auf einer Seite pünktlich
   schalten (Beginn jeden Abend gleich, Ende nach Belieben). Beginnt das Fenster eines Dämmerungsstörers (2) mit dem
   Sonnenuntergang, ist es dieselbe Quelle und kein eigenes Merkmal.
Alle Formen brauchen mindestens min_days Tage mit Daten (je Tag mindestens die Hälfte der Messungen).
Tage (1, 3) und Nächte (2), für die zu wenige Messungen vorliegen, nennt ab 0.2.0 die Kennzahl nicht_ausgewertet (3: ab 0.3.0),
auch die Nacht vor dem ersten Tag. Vorher galten sie als Zeit ohne den Störer.
"""
from __future__ import annotations
import datetime as dt, math
from collections.abc import Iterator
from zoneinfo import ZoneInfo
import numpy as np
from .. import merkmale as mm
from ..referenz import sonnenhoehe, sonnenzeiten_utc
from ..zeitreihen import UTC, Bandreihe, bandpegel, ganze_tage, nanmedian, rangtest, slot, tagesbereiche, z
from . import NichtPruefbar, helfer, zu_wenige
from .aenderung import kanten
from .sprung import tagesform

STANDARD = {"threshold_db": 3.0, "min_days": 3, "min_r_sun": 0.7, "min_r_irradiance": 0.4, "max_p_irradiance": 0.05,
            "twilight_tolerance_min": 45, "min_fraction_days": 0.6, "min_steepness": 0.4, "min_duration_min": 60,
            "edge_tolerance_min": 60, "timezone": "Europe/Berlin"}
TAG = dt.timedelta(days=1)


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


def tag_nacht(r: Bandreihe, h: np.ndarray) -> tuple[np.ndarray, np.ndarray, bool]:
    """Measurements by day and by night (height of the sun h), and whether there are enough of both to compare them."""
    gueltig = ~np.isnan(r.pegel)
    tag, nacht = gueltig & (h > 5), gueltig & (h < -6)
    return tag, nacht, bool(min(tag.sum(), nacht.sum()) >= 6)


def sonne(r, h: np.ndarray, p: dict, wetter) -> dict | None:
    gueltig = ~np.isnan(r.pegel)
    tag, nacht, _ = tag_nacht(r, h)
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
    test = None if len(gemeinsam) < 4 else rangtest(                 # Wetterlagen halten einige Tage an: Abhängigkeit bis 3 Tage
        [dt.datetime.combine(d, dt.time(), UTC) for d in gemeinsam], np.array([je_tag[d] for d in gemeinsam]),
        np.array([sonnenschein[d] for d in gemeinsam]), 3, TAG, nur_gleichsinnig=True)
    return {"tag_minus_nacht_db": round(abstand, 1), "r_sonne": round(rs, 2),
            "r_sonnenschein": round(test["r"], 2) if test else None, "p_sonnenschein": round(test["p"], 4) if test else None,
            "tage_sonnenschein": len(gemeinsam), "tage": len(je_tag),
            "tage_mit_anstieg": [d.isoformat() for d, v in je_tag.items() if v >= p["threshold_db"] / 2],
            **mm.nicht_ausgewertet(tagesbereiche({t.date() for t in r.zeiten} - je_tag.keys()))}


def daemmerung(r, h: np.ndarray, schritt: dt.timedelta, standort: dict, p: dict) -> dict | None:
    gueltig = ~np.isnan(r.pegel)
    tag, nacht, _ = tag_nacht(r, h)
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


def bogen(profil: np.ndarray, frei: np.ndarray, w: int) -> np.ndarray | None:
    """The part of the day that stands out most above the rest (True = inside); the day is a ring, a part may reach across
    midnight. Of all parts with at least w slots inside and outside, and w free slots to every part found before, the one with
    the largest (mean inside − mean outside) · √(l · (n − l) / n), l of n free slots inside (circular binary segmentation,
    Olshen et al. 2004). None if there is no such part."""
    n, m = profil.size, int(frei.sum())
    if m < 2 * w:
        return None
    summe, anzahl = (np.concatenate([[0], np.cumsum(np.tile(x, 3))]) for x in (np.where(frei, profil, 0.0), frei))
    s, l = n + np.arange(n)[:, None], np.arange(w, m - w + 1)[None, :]                     # beginnings in the second of three rounds
    innen, erlaubt = summe[s + l] - summe[s], anzahl[s + l + w] - anzahl[s - w] == l + 2 * w
    g = np.where(erlaubt, (innen / l - (summe[n] - innen) / (m - l)) * np.sqrt(l * (m - l) / m), -np.inf)
    i, j = np.unravel_index(int(np.argmax(g)), g.shape)
    return np.isin(np.arange(n), (i + np.arange(w + j)) % n) if np.isfinite(g[i, j]) else None


def hohe_zeiten(profil: np.ndarray, bereich: np.ndarray, w: int, schwelle: float) -> np.ndarray:
    """Which times of a region of the day (True = belongs to it) stand out above the rest of the region by the threshold
    (medians)? Pauses inside a part found do not belong to it: there the level drops by at least half of its height. They are
    found by the same search upside down."""
    hoch, rest = np.zeros(bereich.size, bool), bereich.copy()
    while (teil := bogen(profil, rest, w)) is not None:
        rest &= ~teil
        hoehe = float(np.median(profil[teil]) - np.median(profil[rest]))
        if hoehe < schwelle:
            break
        hoch |= teil & ~hohe_zeiten(-profil, teil, w, max(schwelle, hoehe / 2))
    return hoch


def fenster(r: Bandreihe, raster_min: int, tz: ZoneInfo, p: dict) -> Iterator[tuple[dt.time, dt.timedelta, float, np.ndarray]]:
    """Windows of the mean daily profile in local time: beginning, duration, height in dB above the pauses (times of day outside
    all windows), and which measurements belong to the pauses."""
    schritt, n, w = dt.timedelta(minutes=raster_min), 24 * 60 // raster_min, max(p["min_duration_min"] // raster_min, 1)
    lokal = [t.astimezone(tz) for t in r.zeiten]
    ganze = set(ganze_tage((t for t, x in zip(lokal, r.pegel) if not np.isnan(x)), raster_min)[0])
    if len(ganze) < p["min_days"]:
        return
    slots, profil = np.array([slot(t, raster_min) for t in lokal]), np.full(n, np.nan)
    profil[slots] = tagesform(lokal, np.where([t.date() in ganze for t in lokal], r.pegel, np.nan), raster_min)
    ring = np.flatnonzero(~np.isnan(profil))                                    # times of day with data: skips a daily gap
    profil = profil[ring]
    hoch = hohe_zeiten(profil, np.ones(ring.size, bool), w, p["threshold_db"])
    for i in np.flatnonzero(hoch & ~np.roll(hoch, 1)):
        folge = (i + np.arange(ring.size)) % ring.size
        folge = folge[:int(np.argmin(hoch[folge]))]                             # from the beginning up to the next pause
        hoehe = float(np.median(profil[folge]) - np.median(profil[~hoch]))
        if hoehe >= p["threshold_db"]:
            erster, letzter = int(ring[folge[0]]), int(ring[folge[-1]])
            yield dt.time(*divmod(erster * raster_min, 60)), ((letzter - erster) % n + 1) * schritt, hoehe, np.isin(slots, ring[~hoch])


def vorkommen(r: Bandreihe, von: dt.time, dauer: dt.timedelta, hoehe: float, pause: np.ndarray, tz: ZoneInfo,
              schritt: dt.timedelta, p: dict) -> list[dict]:
    """The window on every single day of the data, also on the day before the first one, whose night belongs to them. span: time
    range; aktiv: is the level in the window at least half the height above the pauses before and after (measurements with
    pause = True, up to one day away)? None = less than half of the window or less than one hour of the pauses measured.
    beginn, ende: sharp edge within the tolerance? None = not observable because of a gap or the border of the data."""
    zeiten, ok, tol = np.array(r.zeiten), ~np.isnan(r.pegel), dt.timedelta(minutes=p["edge_tolerance_min"])
    spruenge = [(r.zeiten[k["i"]], k["sprung"] > 0)
                for k in kanten(r.pegel, r.zeiten, schritt, {"window": 3, "threshold_db": hoehe / 2, "min_steepness": 0.0})
                if abs(r.pegel[k["i"]] - r.pegel[k["i"] - 1]) >= hoehe / 2]
    out, tag, ende = [], r.zeiten[0].astimezone(tz).date() - TAG, r.zeiten[-1] + schritt
    while (beginn := dt.datetime.combine(tag, von, tz)) < ende:
        a, b = beginn.astimezone(UTC), (beginn + dauer).astimezone(UTC)         # duration in local time: the clocks may change
        tag += TAG
        if b <= r.zeiten[0]:
            continue
        v = {"span": (max(a, r.zeiten[0]), min(b, ende)), "aktiv": None}
        innen, aussen = ok & (zeiten >= a) & (zeiten < b), ok & pause & (zeiten >= b - TAG) & (zeiten < a + TAG)
        if innen.sum() >= dauer / schritt / 2 and aussen.sum() * schritt >= dt.timedelta(hours=1):
            v["aktiv"] = bool(np.median(r.pegel[innen]) - np.median(r.pegel[aussen]) >= hoehe / 2)
        for name, t, steigt in (("beginn", a, True), ("ende", b, False)):
            nah = ok & (zeiten >= t - tol - 3 * schritt) & (zeiten < t + tol + 3 * schritt)
            scharf = any(auf == steigt and abs(x - t) <= tol for x, auf in spruenge)
            v[name] = scharf or (False if nah.sum() >= 2 * (tol / schritt + 3) else None)
        out.append(v)
    return out


def feste_zeiten(r: Bandreihe, raster_min: int, tz: ZoneInfo, p: dict) -> list[dict]:
    """Daily windows with a higher level (form 3): those of the daily profile that hold on the single days."""
    out, schritt = [], dt.timedelta(minutes=raster_min)
    for von, dauer, hoehe, pause in fenster(r, raster_min, tz, p):
        tage = vorkommen(r, von, dauer, hoehe, pause, tz, schritt, p)
        aktiv, beurteilt = [v for v in tage if v["aktiv"]], [v for v in tage if v["aktiv"] is not None]
        if len(aktiv) < max(p["min_days"], p["min_fraction_days"] * len(beurteilt)):
            continue
        beginn, ende = ([v[x] for v in aktiv if v[x] is not None] for x in ("beginn", "ende"))       # observable edges
        if len(beginn + ende) >= p["min_days"] and np.mean(beginn + ende) >= p["min_fraction_days"]:
            out.append({"von": von, "bis": (dt.datetime.combine(dt.date.min, von) + dauer).time(), "dauer": dauer,
                        "anstieg_db": round(hoehe, 1), "tage_aktiv": len(aktiv), "tage": len(beurteilt),
                        "beginn_scharf": [sum(beginn), len(beginn)], "ende_scharf": [sum(ende), len(ende)],
                        "spans": [v["span"] for v in aktiv], "offen": [v["span"] for v in tage if v["aktiv"] is None]})
    return out


def beginnt_mit_daemmerung(spans: list, nacht: dict, p: dict) -> bool:
    """Does the window begin at sunset (median over its days)? Then it is the source of form 2."""
    abstand = [abs(a - nacht[a.date()][0]) / dt.timedelta(minutes=1) for a, _ in spans if a.date() in nacht]
    return bool(abstand) and float(np.median(abstand)) <= p["twilight_tolerance_min"]


@helfer("tagesgang", "0.3.1", "Tagesprofil je Band: folgt dem Sonnenstand, von Dämmerung zu Dämmerung oder feste Uhrzeiten",
        ("SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER", "WIEDERKEHRENDER_STOERER"))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("tagesgang", {}).items() if x in STANDARD}, **parameter}
    if not k.standort:
        raise NichtPruefbar("kein Standort für den Sonnenstand")
    tz, schritt = ZoneInfo(p["timezone"]), dt.timedelta(minutes=k.raster_min)
    lat, lon = k.standort["lat"], k.standort["lon"]
    out, mit_sonnenstand = [], False
    reihen = [(r, tage_mit_daten(r, k.raster_min)) for r in bandpegel(k.spektren, k.cfg)]
    anzahl = max((len(tage) for _, tage in reihen), default=0)
    if anzahl < p["min_days"]:
        raise NichtPruefbar(zu_wenige("Tage mit genug Messwerten", anzahl, p["min_days"]))
    for r, tage in reihen:
        if len(tage) < p["min_days"]:
            continue
        h = np.array([sonnenhoehe(t, lat, lon) for t in r.zeiten])
        vergleichbar = tag_nacht(r, h)[2]
        mit_sonnenstand |= vergleichbar
        s = sonne(r, h, p, getattr(k, "wetter", None)) if vergleichbar else None
        if s:
            belegt, zusammenhang = False, ""
            if s["r_sonnenschein"] is not None:
                belegt = s["r_sonnenschein"] >= p["min_r_irradiance"] and s["p_sonnenschein"] <= p["max_p_irradiance"]
                zusammenhang = (f"r = {z(s['r_sonnenschein'], 2)} mit der Sonnenscheindauer an {s['tage_sonnenschein']} Tagen, "
                                f"p {'< 0,001' if s['p_sonnenschein'] < 0.001 else '= ' + z(s['p_sonnenschein'], 3)}")
            text = (f"{r.name}: Pegel tagsüber {z(s['tag_minus_nacht_db'])} dB über nachts und folgt dem Sonnenstand "
                    f"(r = {z(s['r_sonne'], 2)})")
            text += (f"; an sonnigen Tagen stärker ({zusammenhang}) – Hinweis auf Photovoltaik" if belegt else
                     (f"; an sonnigen Tagen nicht nachweisbar stärker ({zusammenhang})" if zusammenhang else "")
                     + "; Ausbreitung über die Ionosphäre als Erklärung nicht ausgeschlossen")
            spans = []
            for d in s["tage_mit_anstieg"]:
                auf, unter = sonnenzeiten_utc(dt.date.fromisoformat(d), lat, lon)
                if auf is not None:
                    spans.append((auf, unter))
            gliederung = [mm.punkt(f"{r.name}: Pegel tagsüber {z(s['tag_minus_nacht_db'])} dB über nachts"),
                          mm.punkt(f"folgt dem Sonnenstand (r = {z(s['r_sonne'], 2)})"),
                          mm.punkt(f"an sonnigen Tagen stärker ({zusammenhang})", "Hinweis auf Photovoltaik") if belegt else
                          mm.punkt("Ausbreitung über die Ionosphäre als Erklärung nicht ausgeschlossen",
                                   f"an sonnigen Tagen nicht nachweisbar stärker ({zusammenhang})" if zusammenhang else "")]
            out.append(mm.Merkmal("Tagesgang Sonne", "warnung" if belegt else "info", text, spans or [(r.zeiten[0], r.zeiten[-1])],
                                  kategorie="SOLAR_WECHSELRICHTER", kennzahlen={**r.kennzahlen, **s}, gliederung=gliederung))
        dm = daemmerung(r, h, schritt, k.standort, p) if vergleichbar else None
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
            if dm and beginnt_mit_daemmerung(f["spans"], nacht, p):
                continue
            von, bis = f"{f['von']:%H:%M}", f"{f['bis']:%H:%M}"
            hoeher = f"{z(f['anstieg_db'])} dB höher als in der übrigen Zeit"
            if f["dauer"] > TAG / 2:
                hoeher += f" (Absenkung {bis}–{von} Uhr)"
            an_tagen = f"an {f['tage_aktiv']} von {f['tage']} Tagen"
            scharf = "mit scharfen Kanten (" + ", ".join(
                f"{name} {ja} von {n}" if n else f"{name} wegen einer Messlücke nicht prüfbar"
                for name, (ja, n) in (("Beginn", f["beginn_scharf"]), ("Ende", f["ende_scharf"]))) + ")"
            out.append(mm.Merkmal(
                "Wiederkehrend zu festen Uhrzeiten", "warnung",
                f"{r.name}: täglich {von}–{bis} Uhr Ortszeit um {hoeher}, {an_tagen}, {scharf}", f["spans"],
                kategorie="WIEDERKEHRENDER_STOERER",
                kennzahlen={**r.kennzahlen, "von": von, "bis": bis, "zeitzone": p["timezone"],
                            **{x: f[x] for x in ("anstieg_db", "tage_aktiv", "tage", "beginn_scharf", "ende_scharf")},
                            **mm.nicht_ausgewertet(f["offen"])},
                gliederung=[mm.punkt(f"{r.name}: täglich {von}–{bis} Uhr Ortszeit"), mm.punkt(f"{hoeher}, {scharf}"), mm.punkt(an_tagen)]))
    if not mit_sonnenstand:
        k.nicht_geprueft.update(dict.fromkeys(("SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER"),
                                              "zu wenige Messwerte am Tag oder in der Nacht für einen Vergleich"))
    return out
