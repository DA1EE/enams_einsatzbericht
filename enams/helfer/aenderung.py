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
   Messungen ohne Pegel (Lücken in den Daten) beenden jede Kante.
   Ein Einbruch (erst Abfall, dann Anstieg) ist kein Ereignis; Gerätefehler meldet der Helfer dcf77.
3a. Offene Ereignisse: Ein Anstieg ohne passenden Abfall, nach dem der Pegel bis zum Ende des lückenlosen Abschnitts
   (Ende der Daten, Datenlücke, eigener Funkbetrieb oder Messung ohne Pegel) oben bleibt, ist ein Ereignis mit offenem Ende; umgekehrt ist
   ein Abfall ohne vorausgehenden Anstieg, vor dem der Pegel seit Beginn des Abschnitts oben war, ein Ereignis mit
   offenem Beginn. Es gelten Mindestdauer, Anhebung und Plateau wie in Schritt 3; max_dauer_h nicht, weil die Dauer
   unbekannt ist. Liegt im Abschnitt eine Gegenflanke von mindestens der halben Sprunghöhe, ist das Ereignis nicht offen;
   ebenso, wenn die Flanke nur zum Pegel vor einer Gegenflanke zurückführt (Einbruch: erst Abfall, dann Anstieg).
   Der Ausgangswert (Pegel ohne Störer) muss mindestens beim üblichen Rauschboden liegen (Quantil offen_boden_quantil
   des Bandpegels abzüglich der Rückkehr-Toleranz); ein Abfall weit darunter ist ein Gerätefehler, kein Abschalten.
4. Ereignisse mehrerer Bereiche mit gleichen Schaltzeiten (± toleranz_schritte Messschritte) werden ein Merkmal.
5. Differenzspektrum je Bereich (Ereignis minus Zustand davor und danach): enthält es eine deutliche Periode
   (Autokorrelation ≥ min_periode_r über mindestens 8 Perioden), steckt im Breitbandstörer ein Kammspektrum;
   die Periode erscheint in den Kennzahlen.
"""
from __future__ import annotations
import datetime as dt, warnings
import numpy as np
from scipy.ndimage import median_filter
from .. import merkmale as mm
from . import helfer

STANDARD = {"threshold_db": 3.0, "window": 3, "min_steepness": 0.4, "return_db": 1.5, "return_fraction": 0.3,
            "min_measurements": 3, "max_duration_h": 24.0, "min_plateau": 0.8, "tolerance_steps": 2, "open_floor_quantile": 0.1, "min_period_r": 0.4, "period_min_khz": 2.0, "period_max_khz": 100.0}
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


def _plateau_ok(innen: np.ndarray, basis: float, p: dict) -> tuple[bool, float]:
    """Anhebung (Median über basis) und Plateau-Anteil prüfen (Schritt 3). Rückgabe (erfüllt, Anhebung)."""
    if not innen.size:
        return False, 0.0
    anstieg = float(np.nanmedian(innen) - basis)
    plateau = float(np.mean(innen > basis + 0.5 * anstieg))
    return anstieg >= p["threshold_db"] and plateau >= p["min_plateau"], anstieg


def ereignisse(pegel: np.ndarray, zeiten: list, schritt: dt.timedelta, p: dict) -> list[dict]:
    """Anstieg mit dem nächsten passenden Abfall zu einem Ereignis [beginn, ende) verbinden; Anstiege ohne Abfall und
    Abfälle ohne Anstieg innerhalb eines lückenlosen Abschnitts ergeben Ereignisse mit offenem Ende bzw. Beginn."""
    ks = kanten(pegel, zeiten, schritt, p)
    out, belegt, verbraucht = [], -1, set()
    with np.errstate(all="ignore"):
        boden = float(np.nanquantile(pegel, p["open_floor_quantile"])) if np.isfinite(pegel).any() else np.nan
    for a in ks:
        if a["sprung"] <= 0 or a["i"] <= belegt:
            continue
        toleranz = max(p["return_db"], p["return_fraction"] * a["sprung"])
        gepaart = False
        for b in ks:
            if b["i"] <= a["i"] or b["sprung"] >= 0:
                continue
            if abs(b["nach"] - a["vor"]) <= toleranz and -b["sprung"] >= 0.5 * a["sprung"]:
                gepaart = True
                dauer = zeiten[b["beginn"]] - zeiten[a["beginn"]]
                innen = pegel[a["beginn"] + 1:b["beginn"]]
                anstieg = float(np.nanmedian(innen) - a["vor"]) if innen.size else a["sprung"]
                plateau = float(np.mean(innen > a["vor"] + 0.5 * anstieg)) if innen.size else 0.0
                if (b["beginn"] - a["beginn"] >= p["min_measurements"] and dauer <= dt.timedelta(hours=p["max_duration_h"])
                        and anstieg >= p["threshold_db"] and plateau >= p["min_plateau"]):
                    out.append({"beginn": a["beginn"], "ende": b["beginn"], "anstieg_db": anstieg,
                                "vorher_db": a["vor"], "nachher_db": b["nach"]})
                    belegt = b["i"]
                    verbraucht |= {a["i"], b["i"]}
                break
        if gepaart:
            continue
        von, bis = abschnitt(pegel, zeiten, schritt, a["i"])           # Anstieg ohne Abfall: Ende offen?
        if any(b["sprung"] < 0 and a["i"] < b["i"] < bis and -b["sprung"] >= 0.5 * a["sprung"] for b in ks):
            continue
        if any(b["sprung"] < 0 and von <= b["i"] < a["i"] and b["i"] not in verbraucht        # Rückkehr nach einem Einbruch
               and -b["sprung"] >= 0.5 * a["sprung"] and abs(b["vor"] - a["nach"]) <= toleranz for b in ks):
            continue
        ok, anstieg = _plateau_ok(pegel[a["beginn"] + 1:bis], a["vor"], p)
        if ok and bis - a["beginn"] >= p["min_measurements"] and a["vor"] >= boden - toleranz:
            out.append({"beginn": a["beginn"], "ende": bis, "anstieg_db": anstieg, "vorher_db": a["vor"],
                        "nachher_db": None, "ende_offen": True})
            belegt = len(pegel) if bis == len(pegel) else bis - 1
            verbraucht.add(a["i"])
    for b in ks:                                                      # Abfall ohne Anstieg: Beginn offen?
        if b["sprung"] >= 0 or b["i"] in verbraucht or any(e["beginn"] <= b["i"] < e["ende"] for e in out):
            continue
        von, bis = abschnitt(pegel, zeiten, schritt, b["i"])
        if any(a["sprung"] > 0 and von <= a["i"] < b["i"] and a["sprung"] >= 0.5 * -b["sprung"] for a in ks):
            continue
        toleranz = max(p["return_db"], p["return_fraction"] * -b["sprung"])
        if any(a["sprung"] > 0 and b["i"] < a["i"] < bis and a["sprung"] >= 0.5 * -b["sprung"]  # Beginn eines Einbruchs
               and abs(a["nach"] - b["vor"]) <= toleranz for a in ks):
            continue
        ok, anstieg = _plateau_ok(pegel[von:b["beginn"]], b["nach"], p)
        if ok and b["beginn"] - von >= p["min_measurements"] and b["nach"] >= boden - toleranz:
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
    if not m.any():
        return None
    j = np.where(m)[0][np.argmax(ak[m])]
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


@helfer("aenderung", "0.3.3", "Scharfe Pegelsprünge je Band, gepaart zu Ein-/Ausschaltvorgängen; Periode im Differenzspektrum",
        ("GESCHALTETER_BREITBANDSTOERER",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("aenderung", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    roh = []                                                                    # Ereignisse je Bereich
    for b in bereiche_zusammenfuehren(k.spektren):
        with np.errstate(all="ignore"):
            pegel = np.array([np.nanmedian(c) if np.isfinite(c).any() else np.nan for c in b["werte"].T])
        for e in ereignisse(pegel, b["zeiten"], schritt, p):
            w, n = p["window"], len(b["zeiten"])
            ende_offen, beginn_offen = e.get("ende_offen", False), e.get("beginn_offen", False)
            # Innen ohne die Flanken; Vergleich nur mit beobachteten Zuständen ohne Störer (bei offenem Ende nur davor)
            innen = b["werte"][:, e["beginn"] + (0 if beginn_offen else 1):e["ende"] if ende_offen else max(e["ende"] - 1, e["beginn"] + 2)]
            davor = [] if beginn_offen else list(range(max(e["beginn"] - w, 0), e["beginn"]))
            danach = [] if ende_offen else list(range(e["ende"], min(e["ende"] + w, n)))
            ref = b["werte"][:, davor + danach]
            per = periode(b["f"], _mittel_db(innen) - _mittel_db(ref), b["bw"], p) if innen.size and ref.size else None
            bis = b["zeiten"][e["ende"] - 1] + schritt if ende_offen else b["zeiten"][e["ende"]]
            grund = (grenze(b["zeiten"], e["ende"] - 1, e["ende"], schritt, k.gesperrt) if ende_offen else
                     grenze(b["zeiten"], e["beginn"], e["beginn"] - 1, schritt, k.gesperrt) if beginn_offen else None)
            roh.append({**e, "grund": grund, "von": b["zeiten"][e["beginn"]], "bis": bis, "ende_offen": ende_offen, "beginn_offen": beginn_offen,
                        "f_lo": float(b["f"][0]), "f_hi": float(b["f"][-1]), "periode": per})
    tol = p["tolerance_steps"] * schritt
    gruppen: list[list[dict]] = []                                              # gleiche Schaltzeiten -> ein Merkmal
    for e in sorted(roh, key=lambda x: x["von"]):
        for g in gruppen:
            if (abs(e["von"] - g[0]["von"]) <= tol and abs(e["bis"] - g[0]["bis"]) <= tol
                    and (e["ende_offen"], e["beginn_offen"]) == (g[0]["ende_offen"], g[0]["beginn_offen"])):
                g.append(e); break
        else:
            gruppen.append([e])
    out = []
    for g in gruppen:
        von, bis = min(e["von"] for e in g), max(e["bis"] for e in g)
        g.sort(key=lambda e: e["f_lo"])
        bereiche = [{"von_mhz": round(e["f_lo"] / 1e6, 3), "bis_mhz": round(e["f_hi"] / 1e6, 3), "anstieg_db": round(e["anstieg_db"], 1),
                     **({"periode_khz": round(e["periode"][0], 2), "periode_r": round(e["periode"][1], 2)} if e["periode"] else {})} for e in g]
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
