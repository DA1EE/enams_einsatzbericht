"""Helfer 'aenderung': geschaltete Breitbandstörer über scharfe Pegelsprünge finden.

Ein Gerät, das ein- und ausgeschaltet wird, hebt den Rauschboden eines oder mehrerer Bänder schlagartig an
und senkt ihn später ebenso schlagartig wieder ab. Natürliche Ausbreitung ändert sich dagegen allmählich.

Verfahren je Frequenzbereich (z. B. Band):
1. Pegel je Messung = Median über alle Bins (robust gegen einzelne Signale).
2. Kanten: Median der Messungen im Fenster (window) nach einem Zeitpunkt minus Median im gleich langen Fenster davor.
   Kandidat, wenn der Betrag mindestens threshold_db erreicht, die Messungen in beiden Fenstern lückenlos
   aufeinander folgen und der größte Einzelschritt im Übergang mindestens min_steepness des Sprungs ausmacht
   (scharfe Kante, kein allmählicher Verlauf). Je Kante wird nur das lokale Maximum behalten.
3. Ereignis = Anstieg und der nächste Abfall, nach dem der Pegel wieder beim Ausgangswert liegt
   (Abweichung höchstens max(return_db, return_fraction · Anstieg)), Dauer mindestens min_measurements und
   höchstens max_duration_h (24 h: für längere ist der Helfer sprung zuständig). Der Pegel muss während des Ereignisses
   (Median) mindestens threshold_db über dem Ausgangswert liegen – sonst waren Anstieg und Abfall zwei unabhängige
   Sprünge – und mindestens min_plateau der Messungen dazwischen über der halben Sprunghöhe (ein Rechteck, keine Folge
   einzelner Spitzen).
   Messungen ohne Pegel (Lücken in den Daten) beenden jede Kante. Ab 0.4.0 müssen Anstieg und Abfall im selben
   lückenlosen Abschnitt und höchstens max_duration_h auseinander liegen; ein späterer Abfall verdeckt kein offenes Ereignis.
   Ein Einbruch (erst Abfall, dann Anstieg) ist kein Ereignis; Gerätefehler meldet der Helfer dcf77.
3a. Offene Ereignisse: Ein Anstieg ohne passenden Abfall, nach dem der Pegel bis zum Ende des lückenlosen Abschnitts
   (Ende der Daten, Datenlücke, eigener Funkbetrieb oder Messung ohne Pegel) oben bleibt, ist ein Ereignis mit offenem Ende; umgekehrt ist
   ein Abfall ohne vorausgehenden Anstieg, vor dem der Pegel seit Beginn des Abschnitts oben war, ein Ereignis mit
   offenem Beginn. Es gelten Mindestdauer, Anhebung und Plateau wie in Schritt 3; max_duration_h nicht, weil die Dauer
   unbekannt ist. Liegt im Abschnitt eine Gegenflanke von mindestens der halben Sprunghöhe, ist das Ereignis nicht offen;
   ebenso, wenn die Flanke nur zum Pegel vor einer Gegenflanke zurückführt (Einbruch: erst Abfall, dann Anstieg,
   ab 0.4.0 höchstens max_duration_h auseinander). Eine Gegenflanke, die schon zu einem anderen Ereignis gehört, ist kein
   Teil eines Einbruchs; bis 0.4.6 galt das nur beim offenen Ende, ein Störer, der zu Beginn der Daten lief und später
   noch einmal schaltete, verlor dadurch sein erstes Ereignis.
   Der Ausgangswert (Pegel ohne Störer) muss mindestens beim üblichen Rauschboden liegen (Quantil open_floor_quantile
   des Bandpegels abzüglich der Rückkehr-Toleranz); ein Abfall weit darunter ist ein Gerätefehler, kein Abschalten.
3b. Allmählicher Rückgang (ab 0.4.0): Liegt der Pegel am offenen Rand mindestens min_measurements lang unter der halben
   Anhebung, ist die Rückkehr beobachtet, nur ohne scharfe Kante. Das Ereignis endet dann nach der letzten Messung über
   der halben Anhebung (ende_allmaehlich) statt offen am Rand; spiegelbildlich beginnt es dort (beginn_allmaehlich).
   Die Dauer ist damit bekannt, max_duration_h gilt.
4. Ereignisse mehrerer Bereiche mit gleichen Schaltzeiten (± tolerance_steps Messschritte) werden ein Merkmal.
4a. Nachbarvergleich (ab 0.4.0): Ein Breitbandstörer hebt auch das Rauschen neben dem Band an, Funksignale im Band
   (Amateurfunkverkehr, ein breites Signal) nicht. Je Messung und Seite zählt der Median über Blöcke von
   beside_block_khz, je Block das untere Quartil der Bins (nachbarpegel). Die Änderung während des Ereignisses, gemittelt
   über beide Seiten, muss in mindestens einem Bereich beside_min_fraction des Anstiegs erreichen. Ohne Daten neben dem
   Band entfällt die Prüfung. Was hier wegfällt, steht in kontext.verworfen und damit im Protokoll des Berichts (ab 0.4.2).
5. Differenzspektrum je Bereich (Ereignis minus Zustand davor und danach): enthält es eine deutliche Periode
   (Maximum der Autokorrelation ≥ min_period_r über mindestens 8 Perioden, das sich ab 0.4.0 um mindestens
   min_period_prominence von seiner Umgebung abhebt; der abfallende Rand bei kleinen Abständen zählt nicht), steckt im Breitbandstörer ein Kammspektrum;
   die Periode erscheint in den Kennzahlen.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import find_peaks
from .. import merkmale as mm, texte
from ..tagesauszug import NACHBARN, nachbarreihe
from ..zeitreihen import (KANTE_FENSTER, KANTE_STEILHEIT, bandmedian, bereiche_zusammenfuehren, folgt, kanten, laeufe, mittel_db,
                          nanmedian)
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"threshold_db": 3.0, "window": KANTE_FENSTER, "min_steepness": KANTE_STEILHEIT, "return_db": 1.5, "return_fraction": 0.3,
            "min_measurements": 3, "max_duration_h": 24.0, "min_plateau": 0.8, "tolerance_steps": 2, "open_floor_quantile": 0.1, "min_period_r": 0.4, "min_period_prominence": 0.2,
            "period_min_khz": 2.0, "period_max_khz": 100.0,
            "beside_min_fraction": 0.25, **NACHBARN}
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def anstieg_daneben(reihe: np.ndarray | None, innen: list[int], ref: list[int]) -> float | None:
    """Change of the noise beside the range during the event against the state without it, mean of the two sides in dB."""
    if reihe is None or not len(innen) or not len(ref):
        return None
    d = nanmedian(reihe[:, innen], 1) - nanmedian(reihe[:, ref], 1)
    return float(np.nanmean(d)) if np.isfinite(d).any() else None


def abschnitt(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, i: int) -> tuple[int, int]:
    """Grenzen [von, bis) des lückenlosen Abschnitts um Messung i: Eine Lücke in der Zeit (mehr als 1,5 Messschritte)
    oder eine Messung ohne Pegel beendet ihn."""
    a = i
    while a > 0 and not np.isnan(pegel[a - 1]) and folgt(zeiten[a - 1], zeiten[a], schritt):
        a -= 1
    e = i + 1
    while e < len(pegel) and not np.isnan(pegel[e]) and folgt(zeiten[e - 1], zeiten[e], schritt):
        e += 1
    return a, e


def laengster_abschnitt(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta) -> int:
    """Largest number of consecutive measurements with a level; an edge needs window of them on both sides."""
    return max((b - a + 1 for a, b in laeufe(~np.isnan(pegel), zeiten, schritt)), default=0)


def _plateau_ok(innen: np.ndarray, basis: float, p: dict) -> tuple[bool, float]:
    """Anhebung (Median über basis) und Plateau-Anteil prüfen (Schritt 3). Rückgabe (erfüllt, Anhebung)."""
    if not innen.size:
        return False, 0.0
    anstieg = float(np.nanmedian(innen) - basis)
    plateau = float(np.mean(innen > basis + 0.5 * anstieg))
    return anstieg >= p["threshold_db"] and plateau >= p["min_plateau"], anstieg


def allmaehlicher_rand(innen: np.ndarray, basis: float, anstieg: float, p: dict) -> int:
    """Number of measurements at the end of an open event in which the level has already returned (below half the rise);
    0 = still raised at the edge. A running median ignores single spikes."""
    oben = np.flatnonzero(median_filter(innen, size=3, mode="nearest") > basis + 0.5 * anstieg)
    zurueck = innen.size - 1 - int(oben[-1]) if oben.size else 0
    return zurueck if zurueck >= p["min_measurements"] else 0


def offenes_ereignis(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, k: dict, ks: list[dict], verbraucht: set[int],
                     boden: float, p: dict) -> dict | None:
    """Event of a single edge k (steps 3a and 3b): a rise after which the level stays up until the end of the gapless section,
    or, the same backwards in time, a fall before which it was up since the beginning. None = no event. ks: all edges,
    verbraucht: index i of those that already belong to an event."""
    anstieg = k["sprung"] > 0
    ohne, mit = (k["vor"], k["nach"]) if anstieg else (k["nach"], k["vor"])                # level without and with the interferer
    hoehe = abs(k["sprung"])
    toleranz = max(p["return_db"], p["return_fraction"] * hoehe)
    von, bis = abschnitt(pegel, zeiten, schritt, k["i"])
    for g in ks:                                                      # opposite edges in the same section
        if g["sprung"] * k["sprung"] >= 0 or not von <= g["i"] < bis or abs(g["sprung"]) < 0.5 * hoehe:
            continue
        if (g["i"] > k["i"]) == anstieg:                              # on the raised side: not open
            return None
        # On the other side: a dip that ends at the level before it. An edge of another event is no part of a dip.
        if (g["i"] not in verbraucht and abs(zeiten[k["i"]] - zeiten[g["i"]]) <= dt.timedelta(hours=p["max_duration_h"])
                and abs((g["vor"] if anstieg else g["nach"]) - mit) <= toleranz):
            return None
    beginn, ende = (k["beginn"], bis) if anstieg else (von, k["beginn"])
    innen = pegel[beginn + 1:ende] if anstieg else pegel[beginn:ende][::-1]                 # from the edge to the open side
    ok, erhoehung = _plateau_ok(innen, ohne, p)
    if not ok or ende - beginn < p["min_measurements"] or ohne < boden - toleranz:
        return None
    seite = "ende" if anstieg else "beginn"
    zurueck = allmaehlicher_rand(innen, ohne, erhoehung, p)
    if zurueck:
        erhoehung = float(np.median(innen[:-zurueck]) - ohne)
        beginn, ende = (beginn, ende - zurueck) if anstieg else (beginn + zurueck, ende)
    return {"beginn": beginn, "ende": ende, "anstieg_db": erhoehung, "vorher_db": ohne if anstieg else None,
            "nachher_db": None if anstieg else ohne, f"{seite}_{'allmaehlich' if zurueck else 'offen'}": True}


def ereignisse(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, p: dict) -> list[dict]:
    """Anstieg mit dem nächsten passenden Abfall zu einem Ereignis [beginn, ende) verbinden; Anstiege ohne Abfall und
    Abfälle ohne Anstieg innerhalb eines lückenlosen Abschnitts ergeben Ereignisse mit offenem Ende bzw. Beginn."""
    ks = kanten(pegel, zeiten, schritt, p["threshold_db"], p["window"], p["min_steepness"])
    hoechstens = dt.timedelta(hours=p["max_duration_h"])
    out, belegt, verbraucht = [], -1, set()
    with np.errstate(all="ignore"):
        boden = float(np.nanquantile(pegel, p["open_floor_quantile"])) if np.isfinite(pegel).any() else np.nan

    def zu_lang(e: dict) -> bool:                                     # an open event has no known duration
        return ("ende_allmaehlich" in e or "beginn_allmaehlich" in e) and zeiten[e["ende"]] - zeiten[e["beginn"]] > hoechstens
    for a in ks:
        if a["sprung"] <= 0 or a["i"] <= belegt:
            continue
        toleranz = max(p["return_db"], p["return_fraction"] * a["sprung"])
        gepaart = False
        _, bis = abschnitt(pegel, zeiten, schritt, a["i"])
        for b in ks:
            if b["i"] <= a["i"] or b["sprung"] >= 0:
                continue
            if b["i"] >= bis or zeiten[b["beginn"]] - zeiten[a["beginn"]] > hoechstens:
                break
            if abs(b["nach"] - a["vor"]) <= toleranz and -b["sprung"] >= 0.5 * a["sprung"]:
                gepaart = True
                innen = pegel[a["beginn"] + 1:b["beginn"]]
                anstieg = float(np.nanmedian(innen) - a["vor"]) if innen.size else a["sprung"]
                plateau = float(np.mean(innen > a["vor"] + 0.5 * anstieg)) if innen.size else 0.0
                if (b["beginn"] - a["beginn"] >= p["min_measurements"]
                        and anstieg >= p["threshold_db"] and plateau >= p["min_plateau"]):
                    out.append({"beginn": a["beginn"], "ende": b["beginn"], "anstieg_db": anstieg,
                                "vorher_db": a["vor"], "nachher_db": b["nach"]})
                    belegt = b["i"]
                    verbraucht |= {a["i"], b["i"]}
                break
        if not gepaart and (e := offenes_ereignis(pegel, zeiten, schritt, a, ks, verbraucht, boden, p)):
            verbraucht.add(a["i"])
            belegt = e["ende"] - 1
            if not zu_lang(e):
                out.append(e)
    for b in ks:                                                      # after all rises: only now their falls are known
        if b["sprung"] >= 0 or b["i"] in verbraucht or any(e["beginn"] <= b["i"] < e["ende"] for e in out):
            continue
        if (e := offenes_ereignis(pegel, zeiten, schritt, b, ks, verbraucht, boden, p)) and not zu_lang(e):
            out.append(e)
    return sorted(out, key=lambda e: e["beginn"])


def periode(f: np.ndarray, d: np.ndarray, bw: float, p: dict) -> tuple[float, float] | None:
    """Stärkste Periode eines Differenzspektrums (Autokorrelation nach Abzug des Verlaufs). None = keine deutliche."""
    if f.size < 50:
        return None
    x = d - median_filter(d, size=min(301, (f.size // 2) * 2 - 1), mode="nearest")
    x = np.clip(np.nan_to_num(x), -3, 3)
    x = x - x.mean()
    if not x.any():
        return None
    ak = np.correlate(x, x, "full")[x.size - 1:]
    ak = ak / ak[0]
    lag_khz = np.arange(ak.size) * bw / 1e3
    span_khz = (f[-1] - f[0]) / 1e3
    m = (lag_khz >= p["period_min_khz"]) & (lag_khz <= min(p["period_max_khz"], span_khz / 8))
    spitzen, _ = find_peaks(ak, prominence=p["min_period_prominence"])
    spitzen = spitzen[m[spitzen]]
    if not spitzen.size:
        return None
    j = spitzen[np.argmax(ak[spitzen])]
    if ak[j] < p["min_period_r"]:
        return None
    # Feinere Lage: gewichteter Schwerpunkt der Nachbarbins
    lo, hi = max(j - 1, 0), min(j + 2, ak.size)
    gew = np.clip(ak[lo:hi], 0, None)
    lage = float((lag_khz[lo:hi] * gew).sum() / gew.sum()) if gew.sum() > 0 else float(lag_khz[j])
    return lage, float(ak[j])


RAND_ARTEN = ("ende_offen", "beginn_offen", "ende_allmaehlich", "beginn_allmaehlich")      # how an edge without a sharp jump ends


def grenze(zeiten: list, i: int, nachbar: int, schritt: dt.timedelta, gesperrt: set) -> str:
    """Warum die Beobachtung zwischen Messung i und der Messung nachbar endet: Rand der Daten, eigener Funkbetrieb
    (nachbar folgt lückenlos und ist gesperrt) oder Datenlücke."""
    if not 0 <= nachbar < len(zeiten):
        return "datenende" if nachbar > i else "datenbeginn"
    return "funkbetrieb" if folgt(*sorted((zeiten[i], zeiten[nachbar])), schritt) and zeiten[nachbar] in gesperrt else "datenluecke"


def gemeinsamer_grund(gruende: list[str]) -> str:
    """Grund für ein Merkmal aus mehreren Bereichen; bei verschiedenen Gründen geht die Datenlücke vor."""
    return gruende[0] if len(set(gruende)) == 1 else ("datenluecke" if "datenluecke" in gruende else "funkbetrieb")


@helfer("aenderung", "0.4.7", "Scharfe Pegelsprünge je Band, gepaart zu Ein-/Ausschaltvorgängen; Periode im Differenzspektrum",
        ("GESCHALTETER_BREITBANDSTOERER",), STANDARD)
def pruefe(k, p):
    schritt = dt.timedelta(minutes=k.raster_min)
    roh, laengster = [], 0                                                      # Ereignisse je Bereich
    for b in bereiche_zusammenfuehren(k.spektren):
        pegel = bandmedian(b["werte"])
        laengster = max(laengster, laengster_abschnitt(pegel, b["zeiten"], schritt))
        daneben = nachbarreihe(k.nachbarn, b["f"][0], b["f"][-1], b["zeiten"])
        for e in ereignisse(pegel, b["zeiten"], schritt, p):
            w, n = p["window"], len(b["zeiten"])
            ende_offen, beginn_offen = e.get("ende_offen", False), e.get("beginn_offen", False)
            # Innen ohne die Flanken; Vergleich nur mit beobachteten Zuständen ohne Störer (ohne scharfen Abfall nur davor)
            nur_davor, nur_danach = ende_offen or "ende_allmaehlich" in e, beginn_offen or "beginn_allmaehlich" in e
            drin = list(range(e["beginn"] + (0 if nur_danach else 1), e["ende"] if nur_davor else max(e["ende"] - 1, e["beginn"] + 2)))
            innen = b["werte"][:, drin]
            davor = [] if nur_danach else list(range(max(e["beginn"] - w, 0), e["beginn"]))
            danach = [] if nur_davor else list(range(e["ende"], min(e["ende"] + w, n)))
            ref = b["werte"][:, davor + danach]
            per = periode(b["f"], mittel_db(innen) - mittel_db(ref), b["bw"], p) if innen.size and ref.size else None
            bis = b["zeiten"][e["ende"] - 1] + schritt if ende_offen else b["zeiten"][e["ende"]]
            grund = (grenze(b["zeiten"], e["ende"] - 1, e["ende"], schritt, k.gesperrt) if ende_offen else
                     grenze(b["zeiten"], e["beginn"], e["beginn"] - 1, schritt, k.gesperrt) if beginn_offen else None)
            roh.append({**e, "grund": grund, "von": b["zeiten"][e["beginn"]], "bis": bis, "ende_offen": ende_offen, "beginn_offen": beginn_offen,
                        "f_lo": float(b["f"][0]), "f_hi": float(b["f"][-1]), "periode": per,
                        "daneben_db": anstieg_daneben(daneben, drin, davor + danach)})
    if laengster < 2 * p["window"]:
        raise NichtPruefbar(zu_wenige("Messungen ohne Lücke hintereinander", laengster, 2 * p["window"]))
    tol = p["tolerance_steps"] * schritt
    gruppen: list[list[dict]] = []                                              # gleiche Schaltzeiten -> ein Merkmal
    for e in sorted(roh, key=lambda x: x["von"]):
        for g in gruppen:
            if (abs(e["von"] - g[0]["von"]) <= tol and abs(e["bis"] - g[0]["bis"]) <= tol
                    and all(bool(e.get(x)) == bool(g[0].get(x)) for x in RAND_ARTEN)):
                g.append(e); break
        else:
            gruppen.append([e])
    out = []
    for g in gruppen:
        von, bis = min(e["von"] for e in g), max(e["bis"] for e in g)
        g.sort(key=lambda e: e["f_lo"])
        bereiche = [{"von_mhz": round(e["f_lo"] / 1e6, 3), "bis_mhz": round(e["f_hi"] / 1e6, 3), "anstieg_db": round(e["anstieg_db"], 1),
                     **({"daneben_db": round(e["daneben_db"], 1)} if e["daneben_db"] is not None else {}),
                     **({"periode_khz": round(e["periode"][0], 2), "periode_r": round(e["periode"][1], 2)} if e["periode"] else {})} for e in g]
        if all(e["daneben_db"] is not None and e["daneben_db"] < p["beside_min_fraction"] * e["anstieg_db"] for e in g):
            k.verworfen.setdefault("GESCHALTETER_BREITBANDSTOERER", []).append(
                {"von": von.isoformat(), "bis": bis.isoformat(), "bereiche": bereiche, "grund": mm.NUR_IM_BAND})
            continue                                                            # Signale im Band, kein Breitbandstörer
        kz = {"anstieg_max_db": max(b["anstieg_db"] for b in bereiche),
              "dauer_min": int((bis - von).total_seconds() // 60), "wochentag": WOCHENTAGE[von.weekday()],
              "messungen": int((bis - von) / schritt)}
        if rand := next((x for x in RAND_ARTEN if g[0].get(x)), None):
            kz[rand] = True
            if rand.endswith("_offen"):
                kz[rand.replace("offen", "grund")] = gemeinsamer_grund([e["grund"] for e in g])
        out.append(mm.Merkmal("Geschalteter Breitbandstörer", "warnung", spans=[(von, bis)], kategorie="GESCHALTETER_BREITBANDSTOERER",
                              kennzahlen=kz, bereiche=bereiche, von_mhz=bereiche[0]["von_mhz"],
                              bis_mhz=max(b["bis_mhz"] for b in bereiche),
                              **texte.geschalteter_stoerer({**kz, "bereiche": bereiche}, von, bis)))
    return out
