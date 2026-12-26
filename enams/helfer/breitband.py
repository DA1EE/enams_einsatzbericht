"""Helfer 'breitband': Breitbandanteil, Ereignisform und Neigung über den gesamten Messbereich (Muster M1, M7; F1, F2).

Grundlage ist die verdichtete Übersicht (Median je Block, also der Rauschboden) in dB über Rural, ab ab_khz und ohne
Rundfunkbänder (zeitreihen.uebersicht). Sender außerhalb der Rundfunkbänder bleiben drin: Dauernd belegte Blöcke heben
sich im Residuum auf, zeitweise belegte sind zu wenige für min_anteil.
- Neigung (F2): Regressionsgerade dB über Rural gegen log10 f je Messung, in dB je Dekade. 0 = Verlauf wie die
  Rural-Kurve nach ITU-R P.372; negativ = fällt zu hohen Frequenzen stärker ab (Schaltnetzteile, LED, Stromleitung,
  Gewitter). Liegt der Tagesmedian unter neigung_schwelle_db und der Rauschboden mindestens neigung_min_niveau_db über
  Rural, entsteht je Tagesfolge ein Merkmal BREITBAND_NEIGUNG. Tage mit weniger als der Hälfte der Messungen werden dafür
  nicht ausgewertet; ab 0.3.0 nennt die Kennzahl nicht_ausgewertet sie, vorher galten sie als Tage ohne die Neigung.
- Kurzer Impuls (F1 gegen die Nachbarn): Residuum gegen den Median der nachbarn Messungen davor und danach; Anteil der
  Blöcke über max(faktor_mad · MAD, min_hub_db). Höchstens impuls_max_messungen Messungen in Folge mit Anteil über
  min_anteil und betroffene Blöcke über mindestens min_breite_mhz: KURZER_BREITBANDIMPULS (je Tag ein Merkmal).
- Ereignis (F1 gegen die Basislinie): Residuum gegen den Median je Block und Tageszeit (ab 5 Tagen, sonst gegen den
  Median des Zeitraums); mindestens ereignis_min_messungen in Folge mit Anteil über min_anteil: BREITBAND_EREIGNIS.
  Ebenso Folgen gegen die Nachbarn, die länger als ein Impuls und höchstens nachbarn Messungen lang sind. Impulse
  innerhalb eines Ereignisses werden nicht gesondert gemeldet.
  Grenze: Die Schwelle (MAD) wächst mit der Dauer des Ereignisses. Eine Anhebung um 10 dB wird bis etwa 30 % des
  Zeitraums vollständig gefunden; ab der Hälfte wäre sie selbst die Basislinie.
  Ereignisform (M7): scharf, wenn der Breitbandpegel (Median des Residuums über alle Blöcke) an Beginn und Ende in
  einem Messschritt mindestens min_steilheit der Anhebung zurücklegt (Schaltvorgang), sonst allmählich (Wetter,
  Ausbreitung). Gesucht wird die Kante im Bereich ± ereignis_min_messungen Messungen um Beginn und Ende der Folge.
  Gegenprobe Gewitter: Meldete während des Ereignisses ein Flughafen in der Umgebung ein Gewitter (quellen.gewitter), nennt
  das Merkmal die Stunden und den Abstand des nächsten dieser Flughäfen. gewitterstunden = None heißt nicht geprüft; so
  ist es immer auf der Kommandozeile der Helfer, die den Einsatzort nicht kennt. Bis 0.3.0 kamen die Stunden aus den
  Wetterdaten, die Gewitter nicht enthalten; die Kennzahl war deshalb immer 0.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import merkmale as mm
from ..zeitreihen import Uebersicht, ganze_tage, mad, nanmedian, tagesbereiche, uebersicht, z
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"start_khz": 1500.0, "factor_mad": 3.0, "min_swing_db": 1.5, "min_fraction": 0.5, "min_width_mhz": 3.0,
            "neighbors": 6, "impulse_max_measurements": 2, "event_min_measurements": 3, "min_steepness": 0.5, "slope_threshold_db": -6.0,
            "slope_min_level_db": 5.3}


def neigung(u: Uebersicht) -> np.ndarray:
    """dB je Dekade je Messung (NaN bei zu wenig Blöcken)."""
    x = np.log10(u.f_hz / 1e6)
    out = np.full(u.werte.shape[1], np.nan)
    for j in range(u.werte.shape[1]):
        ok = ~np.isnan(u.werte[:, j])
        if ok.sum() >= 20 and np.ptp(x[ok]) > 0.3:
            out[j] = np.polyfit(x[ok], u.werte[ok, j], 1)[0]
    return out


def anteil_ueber(r: np.ndarray, u: Uebersicht, p: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Je Messung: Anteil der Blöcke über der Schwelle, Median des Residuums dieser Blöcke, Frequenzspanne in MHz."""
    schwelle = np.maximum(p["factor_mad"] * mad(r, achse=1), p["min_swing_db"])[:, None]
    ueber = r > schwelle
    with np.errstate(all="ignore"):
        anteil = np.nanmean(np.where(np.isnan(r), np.nan, ueber), axis=0)
    hub = np.array([nanmedian(r[ueber[:, j], j]) if ueber[:, j].any() else np.nan for j in range(r.shape[1])])
    breite = np.array([(u.f_hz[ueber[:, j]].max() - u.f_hz[ueber[:, j]].min()) / 1e6 if ueber[:, j].sum() > 1 else 0.0
                       for j in range(r.shape[1])])
    return np.nan_to_num(anteil), hub, breite


def residuum_nachbarn(u: Uebersicht, n: int) -> np.ndarray:
    r = np.full(u.werte.shape, np.nan)
    for j in range(u.werte.shape[1]):
        nb = np.concatenate([u.werte[:, max(0, j - n):j], u.werte[:, j + 1:j + 1 + n]], axis=1)
        if nb.shape[1] >= n:
            r[:, j] = u.werte[:, j] - nanmedian(nb, 1)
    return r


def residuum_basis(u: Uebersicht, raster_min: int) -> np.ndarray:
    tage = {t.date() for t in u.zeiten}
    if len(tage) < 5:
        return u.werte - nanmedian(u.werte, 1)[:, None]
    slots = np.array([(t.hour * 60 + t.minute) // raster_min for t in u.zeiten])
    basis = np.full(u.werte.shape, np.nan)
    for s in np.unique(slots):
        m = slots == s
        basis[:, m] = nanmedian(u.werte[:, m], 1)[:, None]
    return u.werte - basis


def laeufe(an: np.ndarray, zeiten: list[dt.datetime], schritt: dt.timedelta) -> list[tuple[int, int]]:
    """Folgen aufeinanderfolgender Messungen mit an = True; [i0, i1] inklusive."""
    out: list[list[int]] = []
    for j in np.where(an)[0]:
        if out and j == out[-1][1] + 1 and zeiten[j] - zeiten[j - 1] <= 1.5 * schritt:
            out[-1][1] = j
        else:
            out.append([j, j])
    return [(a, b) for a, b in out]


def _scharf(pegel: np.ndarray, a: int, b: int, p: dict) -> bool:
    """Steile Kante des Breitbandpegels an Beginn und Ende eines Ereignisses [a, b]."""
    n = p["event_min_measurements"]
    vor, nach = pegel[max(0, a - n):a], pegel[b + 1:b + 1 + n]
    innen = nanmedian(pegel[a:b + 1])
    if vor.size == 0 or nach.size == 0 or np.isnan(vor).all() or np.isnan(nach).all():
        return False
    an, aus = innen - nanmedian(vor), innen - nanmedian(nach)
    d_an = np.diff(pegel[max(0, a - n):min(len(pegel), a + n)])
    d_aus = -np.diff(pegel[max(0, b - n + 1):min(len(pegel), b + n + 1)])
    return bool(an > 0 and aus > 0 and np.nanmax(d_an, initial=0) >= p["min_steepness"] * an
                and np.nanmax(d_aus, initial=0) >= p["min_steepness"] * aus)


@helfer("breitband", "0.4.1", "Breitbandanteil je Messung über den gesamten Messbereich, Ereignisform und Neigung des Rauschbodens",
        ("KURZER_BREITBANDIMPULS", "BREITBAND_EREIGNIS", "BREITBAND_NEIGUNG"))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("breitband", {}).items() if x in STANDARD}, **parameter}
    u = uebersicht(getattr(k, "uebersicht", []), p["start_khz"], k.cfg.get("broadcast_khz"))
    if u is None or u.werte.shape[0] < 20:
        raise NichtPruefbar(f"zu wenige Frequenzen über {z(p['start_khz'] / 1e3)} MHz außerhalb der Rundfunkbänder")
    gemessen = u.gemessen
    if len(gemessen) < 2 * p["neighbors"]:
        raise NichtPruefbar(zu_wenige("Messungen", len(gemessen), 2 * p["neighbors"]))
    schritt = dt.timedelta(minutes=k.raster_min)
    steig = neigung(u)
    niveau = nanmedian(u.werte, 0)
    out = []

    # Folgen gegen die Nachbarmessungen (kurz) und gegen die Basislinie (länger)
    nb = anteil_ueber(residuum_nachbarn(u, p["neighbors"]), u, p)
    bl = anteil_ueber(residuum_basis(u, k.raster_min), u, p)
    folgen_nb = laeufe((nb[0] > p["min_fraction"]) & (nb[2] >= p["min_width_mhz"]), u.zeiten, schritt)
    folgen_bl = laeufe((bl[0] > p["min_fraction"]) & (bl[2] >= p["min_width_mhz"]), u.zeiten, schritt)
    ereignisse = [(a, b, bl) for a, b in folgen_bl if b - a + 1 >= p["event_min_measurements"]]
    for a, b in folgen_nb:
        if p["impulse_max_measurements"] < b - a + 1 <= p["neighbors"] and not any(a <= e[1] and b >= e[0] for e in ereignisse):
            ereignisse.append((a, b, nb))
    ereignisse.sort()

    # kurze Impulse, je Tag ein Merkmal; nicht innerhalb eines Ereignisses
    anteil, hub, breite = nb
    impulse: dict[dt.date, list[dict]] = {}
    for a, b in folgen_nb:
        if b - a + 1 <= p["impulse_max_measurements"] and not any(a <= e[1] and b >= e[0] for e in ereignisse):
            j = a + int(np.argmax(anteil[a:b + 1]))
            impulse.setdefault(u.zeiten[a].date(), []).append(
                {"von": u.zeiten[a], "bis": u.zeiten[b] + schritt, "anteil": round(float(anteil[j]), 2),
                 "hub_db": round(float(hub[j]), 1), "breite_mhz": round(float(breite[j]), 1),
                 "neigung_db_dekade": None if np.isnan(steig[j]) else round(float(steig[j]), 1)})
    for tag, liste in sorted(impulse.items()):
        zeiten = ", ".join(f"{i['von']:%H:%M} (+{z(i['hub_db'])} dB, {round(i['anteil'] * 100)} %)" for i in liste)
        kz = {"impulse": [{**i, "von": i["von"].isoformat(), "bis": i["bis"].isoformat()} for i in liste],
              "von_mhz": round(p["start_khz"] / 1e3, 3), "bis_mhz": round(float(u.f_hz.max()) / 1e6, 3)}
        out.append(mm.Merkmal("Kurzer Breitbandimpuls", "info",
                              f"Spektrum am {tag:%d.%m.} für höchstens {p['impulse_max_measurements']} Messungen breitbandig angehoben: "
                              f"{zeiten} UTC (Anteil der Frequenzblöcke)", [(i["von"], i["bis"]) for i in liste],
                              kategorie="KURZER_BREITBANDIMPULS", kennzahlen=kz,
                              gliederung=[mm.punkt(f"Spektrum für höchstens {p['impulse_max_measurements']} Messungen breitbandig angehoben"),
                                          mm.punkt("Impulse (UTC, Anhebung, Anteil der Frequenzblöcke):",
                                                   *(f"{i['von']:%d.%m. %H:%M} +{z(i['hub_db'])} dB, {round(i['anteil'] * 100)} %"
                                                     for i in liste))]))

    # längere Ereignisse
    pegel = nanmedian(residuum_basis(u, k.raster_min), 0)
    for a, b, (anteil, hub, breite) in ereignisse:
        scharf = _scharf(pegel, a, b, p)
        von, bis = u.zeiten[a], u.zeiten[b] + schritt
        gewitter_h, flughafen = k.gewitter.im_zeitraum(von, bis) if k.gewitter else (None, None)
        kz = {"anteil_max": round(float(anteil[a:b + 1].max()), 2), "hub_db": round(float(nanmedian(hub[a:b + 1])), 1),
              "breite_mhz": round(float(np.max(breite[a:b + 1])), 1), "messungen": int(b - a + 1),
              "ereignisform": "scharf" if scharf else "allmählich", "gewitterstunden": gewitter_h,
              "gewitter_abstand_km": flughafen["abstand_km"] if flughafen else None,
              "neigung_db_dekade": None if np.isnan(steig[a:b + 1]).all() else round(float(nanmedian(steig[a:b + 1])), 1),
              "von_mhz": round(p["start_khz"] / 1e3, 3), "bis_mhz": round(float(u.f_hz.max()) / 1e6, 3)}
        bis_text = f"{bis:{'%H:%M' if bis.date() == von.date() else '%d.%m. %H:%M'}}"
        text = (f"Rauschboden {von:%d.%m. %H:%M}–{bis_text} UTC über bis zu {round(kz['anteil_max'] * 100)} % des Messbereichs "
                f"angehoben (Median +{z(kz['hub_db'])} dB, {z(kz['breite_mhz'])} MHz breit), Ereignisform {kz['ereignisform']}"
                + (" – Schaltvorgang?" if scharf else ""))
        if kz["neigung_db_dekade"] is not None:
            text += f", Neigung {z(kz['neigung_db_dekade'])} dB/Dekade"
        gewitter = flughafen and (f"Gewitter laut Flughafen-Meldungen ({gewitter_h} h, nächster meldender Flughafen "
                                  f"{flughafen['abstand_km']} km entfernt)")
        if gewitter:
            text += f"; {gewitter}"
        # Version 0.1.2: Beschreibung gegliedert für die Störbild-Tabelle (ohne Zeitbereich)
        gliederung = [mm.punkt(f"Rauschboden über bis zu {round(kz['anteil_max'] * 100)} % des Messbereichs angehoben"),
                      mm.punkt(f"Median +{z(kz['hub_db'])} dB, {z(kz['breite_mhz'])} MHz breit"),
                      mm.punkt(f"Ereignisform {kz['ereignisform']}" + (" – Schaltvorgang?" if scharf else ""))]
        if kz["neigung_db_dekade"] is not None:
            gliederung.append(mm.punkt(f"Neigung {z(kz['neigung_db_dekade'])} dB/Dekade"))
        if gewitter:
            gliederung.append(mm.punkt(gewitter))
        out.append(mm.Merkmal("Breitbandiges Ereignis", "info", text, [(von, bis)], kategorie="BREITBAND_EREIGNIS", kennzahlen=kz,
                              gliederung=gliederung))

    # Neigung je Tag
    tage, uebrige = ganze_tage(gemessen, k.raster_min)
    if not tage:
        k.nicht_geprueft["BREITBAND_NEIGUNG"] = zu_wenige("Tage mit genug Messwerten", 0, 1)
    auffaellig = []
    for d in tage:
        m = np.array([t.date() == d for t in u.zeiten])
        s, n = float(nanmedian(steig[m])), float(nanmedian(niveau[m]))
        if s <= p["slope_threshold_db"] and n >= p["slope_min_level_db"]:
            auffaellig.append((d, s, n))
    gruppen: list[list[tuple]] = []
    for e in auffaellig:
        if gruppen and (e[0] - gruppen[-1][-1][0]).days == 1:
            gruppen[-1].append(e)
        else:
            gruppen.append([e])
    for g in gruppen:
        s, n = float(np.median([e[1] for e in g])), float(np.median([e[2] for e in g]))
        von = dt.datetime.combine(g[0][0], dt.time(), dt.timezone.utc)
        bis = dt.datetime.combine(g[-1][0], dt.time(), dt.timezone.utc) + dt.timedelta(days=1)
        zeitraum = f"{g[0][0]:%d.%m.}" if len(g) == 1 else f"{g[0][0]:%d.%m.}–{g[-1][0]:%d.%m.}"
        out.append(mm.Merkmal("Breitband mit Abfall nach oben", "info",
                              f"Rauschboden {zeitraum} {z(n)} dB über Rural und fällt zu hohen Frequenzen um {z(abs(s))} dB je Dekade "
                              "stärker ab als die Rural-Kurve (Schaltnetzteile, LED, Stromleitung?)", [(von, bis)],
                              kategorie="BREITBAND_NEIGUNG",
                              kennzahlen={"neigung_db_dekade": round(s, 1), "niveau_db": round(n, 1), "tage": len(g),
                                          "von_mhz": round(p["start_khz"] / 1e3, 3), "bis_mhz": round(float(u.f_hz.max()) / 1e6, 3),
                                          **mm.nicht_ausgewertet(tagesbereiche(uebrige))},
                              gliederung=[mm.punkt(f"Rauschboden {z(n)} dB über Rural"),
                                          mm.punkt(f"fällt zu hohen Frequenzen um {z(abs(s))} dB je Dekade stärker ab als die Rural-Kurve"),
                                          mm.punkt("mögliche Quellen: Schaltnetzteile, LED, Stromleitung")]))
    return out
