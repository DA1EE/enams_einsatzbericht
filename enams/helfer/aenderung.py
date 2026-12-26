"""Helfer 'aenderung': geschaltete Breitbandstörer über scharfe Pegelsprünge finden.

Ein Gerät, das ein- und ausgeschaltet wird, hebt den Rauschboden eines oder mehrerer Bänder schlagartig an
und senkt ihn später ebenso schlagartig wieder ab. Natürliche Ausbreitung ändert sich dagegen allmählich.

Verfahren je Frequenzbereich (z. B. Band):
1. Pegel je Messung = Median über alle Bins (robust gegen einzelne Signale).
2. Kanten: Median der fenster Messungen nach einem Zeitpunkt minus Median der fenster Messungen davor.
   Kandidat, wenn der Betrag mindestens schwelle_db erreicht, die Messungen in beiden Fenstern lückenlos
   aufeinander folgen und der größte Einzelschritt im Übergang mindestens min_steilheit des Sprungs ausmacht
   (scharfe Kante, kein allmählicher Verlauf). Je Kante wird nur das lokale Maximum behalten.
3. Ereignis = Anstieg und der nächste Abfall, nach dem der Pegel wieder beim Ausgangswert liegt
   (Abweichung höchstens max(rueckkehr_db, rueckkehr_anteil · Anstieg)), Dauer mindestens min_messungen und
   höchstens max_dauer_h (24 h: länger zuständig ist der Helfer sprung). Der Pegel muss während des Ereignisses (Median) mindestens schwelle_db über dem
   Ausgangswert liegen – sonst waren Anstieg und Abfall zwei unabhängige Sprünge – und mindestens min_plateau
   der Messungen dazwischen über der halben Sprunghöhe (ein Rechteck, keine Folge einzelner Spitzen).
   Messungen ohne Pegel (Lücken in den Daten) beenden jede Kante. Ab 0.4.0 müssen Anstieg und Abfall im selben
   lückenlosen Abschnitt und höchstens max_dauer_h auseinander liegen; ein späterer Abfall verdeckt kein offenes Ereignis.
   Ein Einbruch (erst Abfall, dann Anstieg) ist kein Ereignis; Gerätefehler meldet der Helfer dcf77.
3a. Offene Ereignisse: Ein Anstieg ohne passenden Abfall, nach dem der Pegel bis zum Ende des lückenlosen Abschnitts
   (Ende der Daten, Datenlücke, eigener Funkbetrieb oder Messung ohne Pegel) oben bleibt, ist ein Ereignis mit offenem Ende; umgekehrt ist
   ein Abfall ohne vorausgehenden Anstieg, vor dem der Pegel seit Beginn des Abschnitts oben war, ein Ereignis mit
   offenem Beginn. Es gelten Mindestdauer, Anhebung und Plateau wie in Schritt 3; max_dauer_h nicht, weil die Dauer
   unbekannt ist. Liegt im Abschnitt eine Gegenflanke von mindestens der halben Sprunghöhe, ist das Ereignis nicht offen;
   ebenso, wenn die Flanke nur zum Pegel vor einer Gegenflanke zurückführt (Einbruch: erst Abfall, dann Anstieg,
   ab 0.4.0 höchstens max_dauer_h auseinander).
   Der Ausgangswert (Pegel ohne Störer) muss mindestens beim üblichen Rauschboden liegen (Quantil offen_boden_quantil
   des Bandpegels abzüglich der Rückkehr-Toleranz); ein Abfall weit darunter ist ein Gerätefehler, kein Abschalten.
3b. Allmählicher Rückgang (ab 0.4.0): Liegt der Pegel am offenen Rand mindestens min_messungen lang unter der halben
   Anhebung, ist die Rückkehr beobachtet, nur ohne scharfe Kante. Das Ereignis endet dann nach der letzten Messung über
   der halben Anhebung (ende_allmaehlich) statt offen am Rand; spiegelbildlich beginnt es dort (beginn_allmaehlich).
   Die Dauer ist damit bekannt, max_dauer_h gilt.
4. Ereignisse mehrerer Bereiche mit gleichen Schaltzeiten (± toleranz_schritte Messschritte) werden ein Merkmal.
4a. Nachbarvergleich (ab 0.4.0): Ein Breitbandstörer hebt auch das Rauschen neben dem Band an, Funksignale im Band
   (Amateurfunkverkehr, ein breites Signal) nicht. Je Messung und Seite zählt der Median über Blöcke von
   beside_block_khz, je Block das untere Quartil der Bins (nachbarpegel). Die Änderung während des Ereignisses, gemittelt
   über beide Seiten, muss in mindestens einem Bereich beside_min_fraction des Anstiegs erreichen. Ohne Daten neben dem
   Band entfällt die Prüfung. Was hier wegfällt, steht in kontext.verworfen und damit im Protokoll des Berichts (ab 0.4.2).
5. Differenzspektrum je Bereich (Ereignis minus Zustand davor und danach): enthält es eine deutliche Periode
   (Maximum der Autokorrelation ≥ min_periode_r über mindestens 8 Perioden, das sich ab 0.4.0 um mindestens
   min_period_prominence von seiner Umgebung abhebt; der abfallende Rand bei kleinen Abständen zählt nicht), steckt im Breitbandstörer ein Kammspektrum;
   die Periode erscheint in den Kennzahlen.
"""
from __future__ import annotations
import datetime as dt, warnings
import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import find_peaks
from .. import merkmale as mm
from . import NichtPruefbar, helfer, zu_wenige

STANDARD = {"threshold_db": 3.0, "window": 3, "min_steepness": 0.4, "return_db": 1.5, "return_fraction": 0.3,
            "min_measurements": 3, "max_duration_h": 24.0, "min_plateau": 0.8, "tolerance_steps": 2, "open_floor_quantile": 0.1, "min_period_r": 0.4, "min_period_prominence": 0.2,
            "period_min_khz": 2.0, "period_max_khz": 100.0,
            "beside_min_fraction": 0.25, "beside_gap_khz": 10.0, "beside_width_khz": 150.0, "beside_block_khz": 10.0}
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _z(x: float, n: int = 1) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def bereiche_zusammenfuehren(spektren: list) -> list[dict]:
    """Spektren je Tag zu Zeitreihen je Frequenzbereich verbinden (gleiche Bin-Frequenzen = gleicher Bereich)."""
    gruppen: dict[tuple, dict] = {}
    for sp in spektren:
        if sp.frequenzen_hz.size == 0 or not sp.zeiten_utc:
            continue
        schluessel = (round(float(sp.frequenzen_hz[0])), round(float(sp.frequenzen_hz[-1])), sp.frequenzen_hz.size)
        g = gruppen.setdefault(schluessel, {"f": sp.frequenzen_hz, "bw": sp.bin_breite_hz, "teile": []})
        g["teile"].append(sp)
    out = []
    for g in gruppen.values():
        paare = sorted((t, sp.werte_dbuvm[:, j]) for sp in g["teile"] for j, t in enumerate(sp.zeiten_utc))
        zeiten, spalten = [], []
        for t, s in paare:
            if not zeiten or t != zeiten[-1]:
                zeiten.append(t); spalten.append(s)
        out.append({"f": g["f"], "bw": g["bw"], "zeiten": zeiten, "werte": np.column_stack(spalten)})
    return sorted(out, key=lambda b: b["f"][0])


def parameter_aus(cfg: dict) -> dict:
    return {**STANDARD, **{x: y for x, y in cfg.get("aenderung", {}).items() if x in STANDARD}}


def nachbarpegel(sp, bereiche: list[tuple[float, float]], cfg: dict) -> dict:
    """Noise floor beside each range for one day (full spectrum): {"zeiten": [...], "bereiche": {(first bin, last bin):
    array (2, n_times) with the level below and above the range}}. A side without a complete block is NaN."""
    p = parameter_aus(cfg)
    f, n = sp.frequenzen_hz, max(1, int(round(p["beside_block_khz"] * 1e3 / sp.bin_breite_hz)))
    out = {}
    for lo, hi in bereiche:
        im_band = f[(f >= lo) & (f <= hi)]
        if not im_band.size:
            continue
        breite, abstand = max(p["beside_width_khz"] * 1e3, hi - lo), p["beside_gap_khz"] * 1e3
        seiten = np.full((2, len(sp.zeiten_utc)), np.nan)
        for s, (a, b) in enumerate(((lo - breite, lo - abstand), (hi + abstand, hi + breite))):
            w = sp.werte_dbuvm[(f >= a) & (f <= b)]
            m = w.shape[0] // n
            if m:
                with warnings.catch_warnings():                       # masked measurements: columns of NaN only
                    warnings.simplefilter("ignore", RuntimeWarning)
                    seiten[s] = np.nanmedian(np.nanpercentile(w[:m * n].reshape(m, n, -1), 25, axis=1), axis=0)
        out[round(float(im_band[0])), round(float(im_band[-1]))] = seiten
    return {"zeiten": list(sp.zeiten_utc), "bereiche": out}


def nachbarreihe(nachbarn: list[dict], lo_hz: float, hi_hz: float, zeiten: list) -> np.ndarray | None:
    """Level beside the range with the first bin lo_hz and the last bin hi_hz at the given times, (2, n), from the days of
    nachbarpegel; None = no data beside the range. Also used by the helper sprung."""
    schluessel, spalten = (round(float(lo_hz)), round(float(hi_hz))), {}
    for tag in nachbarn:
        if schluessel in tag["bereiche"]:
            spalten.update(zip(tag["zeiten"], tag["bereiche"][schluessel].T))
    if not spalten:
        return None
    leer = np.full(2, np.nan)
    return np.column_stack([spalten.get(t, leer) for t in zeiten])


def anstieg_daneben(reihe: np.ndarray | None, innen: list[int], ref: list[int]) -> float | None:
    """Change of the noise beside the range during the event against the state without it, mean of the two sides in dB."""
    if reihe is None or not len(innen) or not len(ref):
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        d = np.nanmedian(reihe[:, innen], axis=1) - np.nanmedian(reihe[:, ref], axis=1)
    return float(np.nanmean(d)) if np.isfinite(d).any() else None


def _lueckenlos(zeiten, i0: int, i1: int, schritt: dt.timedelta) -> bool:
    return i0 >= 0 and i1 <= len(zeiten) and all(zeiten[k + 1] - zeiten[k] <= 1.5 * schritt for k in range(i0, i1 - 1))


def kanten(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, p: dict) -> list[dict]:
    """Scharfe Pegelsprünge. Rückgabe je Kante: Index (erste Messung nach dem Sprung), Sprung, Pegel davor/danach."""
    w = p["window"]
    kand = []
    for i in range(w, len(pegel) - w + 1):
        if not _lueckenlos(zeiten, i - w, i + w, schritt):
            continue
        if np.isnan(pegel[i - w:i + w]).any():
            continue
        vor, nach = np.median(pegel[i - w:i]), np.median(pegel[i:i + w])
        s = nach - vor
        if abs(s) < p["threshold_db"]:
            continue
        schritte = np.diff(pegel[i - w:i + w]) * np.sign(s)
        if schritte.max() < p["min_steepness"] * abs(s):
            continue
        kand.append({"i": i, "sprung": float(s), "vor": float(vor), "nach": float(nach)})
    out = []                                                      # lokales Maximum je Kante
    for k in kand:
        nachbarn = [x for x in kand if abs(x["i"] - k["i"]) < w and np.sign(x["sprung"]) == np.sign(k["sprung"])]
        if abs(k["sprung"]) >= max(abs(x["sprung"]) for x in nachbarn) and not any(
                o["i"] == k["i"] - 1 and np.sign(o["sprung"]) == np.sign(k["sprung"]) for o in out):
            out.append(k)
    for k in out:
        # Gleich große Mediansprünge gibt es an bis zu fenster Positionen; die Kante liegt beim größten Einzelschritt.
        i, s = k["i"], k["sprung"]
        lo, hi = max(i - w + 1, 1), min(i + w, len(pegel))
        i = k["i"] = lo + int(np.argmax(np.diff(pegel[lo - 1:hi]) * np.sign(s)))
        # Beginn der Flanke (bei mehrstufigem Übergang): erster Wert jenseits 20 % des Sprungs
        j = i - w
        while j < i and (pegel[j] - k["vor"]) * np.sign(s) < 0.2 * abs(s):
            j += 1
        k["beginn"] = j
    return out


def abschnitt(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, i: int) -> tuple[int, int]:
    """Grenzen [von, bis) des lückenlosen Abschnitts um Messung i: Eine Lücke in der Zeit (mehr als 1,5 Messschritte)
    oder eine Messung ohne Pegel beendet ihn."""
    a = i
    while a > 0 and not np.isnan(pegel[a - 1]) and zeiten[a] - zeiten[a - 1] <= 1.5 * schritt:
        a -= 1
    e = i + 1
    while e < len(pegel) and not np.isnan(pegel[e]) and zeiten[e] - zeiten[e - 1] <= 1.5 * schritt:
        e += 1
    return a, e


def laengster_abschnitt(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta) -> int:
    """Largest number of consecutive measurements with a level; an edge needs window of them on both sides."""
    laengster = n = 0
    for i in range(len(pegel)):
        n = 0 if np.isnan(pegel[i]) else n + 1 if n and zeiten[i] - zeiten[i - 1] <= 1.5 * schritt else 1
        laengster = max(laengster, n)
    return laengster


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


def ereignisse(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, p: dict) -> list[dict]:
    """Anstieg mit dem nächsten passenden Abfall zu einem Ereignis [beginn, ende) verbinden; Anstiege ohne Abfall und
    Abfälle ohne Anstieg innerhalb eines lückenlosen Abschnitts ergeben Ereignisse mit offenem Ende bzw. Beginn."""
    ks = kanten(pegel, zeiten, schritt, p)
    hoechstens = dt.timedelta(hours=p["max_duration_h"])
    out, belegt, verbraucht = [], -1, set()
    with np.errstate(all="ignore"):
        boden = float(np.nanquantile(pegel, p["open_floor_quantile"])) if np.isfinite(pegel).any() else np.nan
    for a in ks:
        if a["sprung"] <= 0 or a["i"] <= belegt:
            continue
        toleranz = max(p["return_db"], p["return_fraction"] * a["sprung"])
        gepaart = False
        von, bis = abschnitt(pegel, zeiten, schritt, a["i"])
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
        if gepaart:
            continue
        # Anstieg ohne Abfall: Ende offen?
        if any(b["sprung"] < 0 and a["i"] < b["i"] < bis and -b["sprung"] >= 0.5 * a["sprung"] for b in ks):
            continue
        if any(b["sprung"] < 0 and von <= b["i"] < a["i"] and b["i"] not in verbraucht        # Rückkehr nach einem Einbruch
               and zeiten[a["i"]] - zeiten[b["i"]] <= hoechstens
               and -b["sprung"] >= 0.5 * a["sprung"] and abs(b["vor"] - a["nach"]) <= toleranz for b in ks):
            continue
        ok, anstieg = _plateau_ok(pegel[a["beginn"] + 1:bis], a["vor"], p)
        if ok and bis - a["beginn"] >= p["min_measurements"] and a["vor"] >= boden - toleranz:
            verbraucht.add(a["i"])
            if zurueck := allmaehlicher_rand(pegel[a["beginn"] + 1:bis], a["vor"], anstieg, p):
                ende = bis - zurueck
                belegt = ende - 1
                if zeiten[ende] - zeiten[a["beginn"]] <= hoechstens:
                    out.append({"beginn": a["beginn"], "ende": ende, "vorher_db": a["vor"], "nachher_db": None,
                                "anstieg_db": float(np.median(pegel[a["beginn"] + 1:ende]) - a["vor"]), "ende_allmaehlich": True})
                continue
            out.append({"beginn": a["beginn"], "ende": bis, "anstieg_db": anstieg, "vorher_db": a["vor"],
                        "nachher_db": None, "ende_offen": True})
            belegt = len(pegel) if bis == len(pegel) else bis - 1
    for b in ks:                                                      # Abfall ohne Anstieg: Beginn offen?
        if b["sprung"] >= 0 or b["i"] in verbraucht or any(e["beginn"] <= b["i"] < e["ende"] for e in out):
            continue
        von, bis = abschnitt(pegel, zeiten, schritt, b["i"])
        if any(a["sprung"] > 0 and von <= a["i"] < b["i"] and a["sprung"] >= 0.5 * -b["sprung"] for a in ks):
            continue
        toleranz = max(p["return_db"], p["return_fraction"] * -b["sprung"])
        if any(a["sprung"] > 0 and b["i"] < a["i"] < bis and a["sprung"] >= 0.5 * -b["sprung"]  # Beginn eines Einbruchs
               and zeiten[a["i"]] - zeiten[b["i"]] <= hoechstens
               and abs(a["nach"] - b["vor"]) <= toleranz for a in ks):
            continue
        ok, anstieg = _plateau_ok(pegel[von:b["beginn"]], b["nach"], p)
        if ok and b["beginn"] - von >= p["min_measurements"] and b["nach"] >= boden - toleranz:
            if zurueck := allmaehlicher_rand(pegel[von:b["beginn"]][::-1], b["nach"], anstieg, p):
                beginn = von + zurueck
                if zeiten[b["beginn"]] - zeiten[beginn] <= hoechstens:
                    out.append({"beginn": beginn, "ende": b["beginn"], "vorher_db": None, "nachher_db": b["nach"],
                                "anstieg_db": float(np.median(pegel[beginn:b["beginn"]]) - b["nach"]), "beginn_allmaehlich": True})
                continue
            out.append({"beginn": von, "ende": b["beginn"], "anstieg_db": anstieg, "vorher_db": None,
                        "nachher_db": b["nach"], "beginn_offen": True})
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


def _mittel_db(werte: np.ndarray) -> np.ndarray:
    """Leistungsmittel je Bin in dB; Bins ohne gültigen Wert (Datenlücke) bleiben NaN."""
    with np.errstate(divide="ignore", invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return 10 * np.log10(np.nanmean(10 ** (werte / 10), axis=1))


RAND_ARTEN = ("ende_offen", "beginn_offen", "ende_allmaehlich", "beginn_allmaehlich")      # how an edge without a sharp jump ends
GRUND_TEXT = {"datenende": "Ende der Daten", "datenbeginn": "Beginn der Daten", "funkbetrieb": "Funkbetrieb", "datenluecke": "Datenlücke"}


def grenze(zeiten: list, i: int, nachbar: int, schritt: dt.timedelta, gesperrt: set) -> str:
    """Warum die Beobachtung zwischen Messung i und der Messung nachbar endet: Rand der Daten, eigener Funkbetrieb
    (nachbar folgt lückenlos und ist gesperrt) oder Datenlücke."""
    if not 0 <= nachbar < len(zeiten):
        return "datenende" if nachbar > i else "datenbeginn"
    lueckenlos = abs(zeiten[nachbar] - zeiten[i]) <= 1.5 * schritt
    return "funkbetrieb" if lueckenlos and zeiten[nachbar] in gesperrt else "datenluecke"


def gemeinsamer_grund(gruende: list[str]) -> str:
    """Grund für ein Merkmal aus mehreren Bereichen; bei verschiedenen Gründen geht die Datenlücke vor."""
    return gruende[0] if len(set(gruende)) == 1 else ("datenluecke" if "datenluecke" in gruende else "funkbetrieb")


@helfer("aenderung", "0.4.2", "Scharfe Pegelsprünge je Band, gepaart zu Ein-/Ausschaltvorgängen; Periode im Differenzspektrum",
        ("GESCHALTETER_BREITBANDSTOERER",))
def pruefe(k, **parameter):
    p = {**parameter_aus(k.cfg), **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    roh, laengster = [], 0                                                      # Ereignisse je Bereich
    for b in bereiche_zusammenfuehren(k.spektren):
        with np.errstate(all="ignore"):
            pegel = np.array([np.nanmedian(c) if np.isfinite(c).any() else np.nan for c in b["werte"].T])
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
            per = periode(b["f"], _mittel_db(innen) - _mittel_db(ref), b["bw"], p) if innen.size and ref.size else None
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
        perioden = [b for b in bereiche if "periode_khz" in b]
        kz = {"bereiche": bereiche, "anstieg_max_db": max(b["anstieg_db"] for b in bereiche),
              "von_mhz": bereiche[0]["von_mhz"], "bis_mhz": max(b["bis_mhz"] for b in bereiche),
              "dauer_min": int((bis - von).total_seconds() // 60), "wochentag": WOCHENTAGE[von.weekday()],
              "messungen": int((bis - von) / schritt)}
        einzeln = [f"{_z(b['von_mhz'], 2)}–{_z(b['bis_mhz'], 2)} MHz +{_z(b['anstieg_db'])} dB" for b in bereiche[:6]]
        liste = ", ".join(einzeln)
        if len(bereiche) > 6:
            liste += f" und {len(bereiche) - 6} weitere Bereiche"
            einzeln.append(f"und {len(bereiche) - 6} weitere Bereiche")
        umfang = f"{len(bereiche)} {'Bereich' if len(bereiche) == 1 else 'Bereiche'}: {liste}"
        bis_text = f"{bis:{'%H:%M' if bis.date() == von.date() else '%d.%m. %H:%M'}}"
        if g[0]["ende_offen"]:
            kz.update(ende_offen=True, ende_grund=gemeinsamer_grund([e["grund"] for e in g]))
            danach = ("" if kz["ende_grund"] == "datenende" else "danach ") + GRUND_TEXT[kz["ende_grund"]]
            text = (f"Pegel steigt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB, ein Abfall ist nicht beobachtet "
                    f"({kz['wochentag']} {von:%d.%m. %H:%M} UTC bis mindestens {bis_text} UTC, {danach}; {umfang})")
            verlauf = [mm.punkt(f"Pegel steigt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB"),
                       mm.punkt(f"ein Abfall ist nicht beobachtet ({danach})")]
        elif g[0]["beginn_offen"]:
            kz.update(beginn_offen=True, beginn_grund=gemeinsamer_grund([e["grund"] for e in g]))
            davor = ("" if kz["beginn_grund"] == "datenbeginn" else "davor ") + GRUND_TEXT[kz["beginn_grund"]]
            text = (f"Pegel fällt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB, ein Anstieg davor ist nicht beobachtet "
                    f"({kz['wochentag']} {von:%d.%m. %H:%M} UTC, {davor}, bis {bis_text} UTC; {umfang})")
            verlauf = [mm.punkt(f"Pegel fällt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB"),
                       mm.punkt(f"ein Anstieg davor ist nicht beobachtet ({davor})")]
        elif g[0].get("ende_allmaehlich") or g[0].get("beginn_allmaehlich"):
            kz["ende_allmaehlich" if g[0].get("ende_allmaehlich") else "beginn_allmaehlich"] = True
            satz = (f"Pegel steigt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB und geht danach allmählich zurück"
                    if "ende_allmaehlich" in kz else
                    f"Pegel steigt allmählich an und fällt danach schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB")
            text = f"{satz} ({kz['wochentag']} {von:%d.%m. %H:%M}–{bis_text} UTC, {umfang})"
            verlauf = [mm.punkt(satz)]
        else:
            text = (f"Pegel steigt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB und fällt wieder ab "
                    f"({kz['wochentag']} {von:%d.%m. %H:%M}–{bis_text} UTC, {umfang})")
            verlauf = [mm.punkt(f"Pegel steigt schlagartig um bis zu {_z(kz['anstieg_max_db'])} dB und fällt wieder ab")]
        if perioden:
            b0 = max(perioden, key=lambda b: b["periode_r"])
            text += f"; Differenzspektrum periodisch mit {_z(b0['periode_khz'], 2)} kHz (Kammspektrum)"
        # Version 0.3.2: Beschreibung gegliedert für die Störbild-Tabelle (ohne Zeitbereich)
        gliederung = verlauf + [mm.punkt(f"{len(bereiche)} {'Bereich' if len(bereiche) == 1 else 'Bereiche'}:", *einzeln)] \
            + ([mm.punkt(f"Differenzspektrum periodisch mit {_z(b0['periode_khz'], 2)} kHz (Kammspektrum)")] if perioden else [])
        out.append(mm.Merkmal("Geschalteter Breitbandstörer", "warnung", text, [(von, bis)],
                              kategorie="GESCHALTETER_BREITBANDSTOERER", kennzahlen=kz, gliederung=gliederung))
    return out
