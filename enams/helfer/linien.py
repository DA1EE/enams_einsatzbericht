"""Helfer 'linien': geschaltete Oberwellen einer Taktfrequenz im LF-Bereich (66–200 kHz) finden.

Schaltnetzteile und Umrichter arbeiten mit einer festen Taktfrequenz (typisch 10–100 kHz). Im LF-Bereich
erscheinen deren Oberwellen als schmale, kräftige Linien, die mit dem Gerät ein- und ausschalten. In den
Amateurfunkbändern ist derselbe Störer oft nur als flacher Kamm sichtbar, der für die Raster-Erkennung zu
schwach ist. Die LF-Linien sind dann die deutlichste Spur und liefern die genauen Schaltzeiten.

Verfahren:
1. Je Messung Erhöhung über dem gleitenden Median (boden_khz); Linie = Bin mit Erhöhung > schwelle_db.
2. Je Frequenz (Nachbarbins zusammengefasst) die Zeiten, in denen die Linie da ist. Geschaltet heißt: in
   mindestens min_messungen aufeinanderfolgenden Messungen da und in höchstens max_anteil aller Messungen.
   Dauerhafte Sender und bekannte Frequenzen (bekannte_khz, z. B. DCF77, Langwelle) zählen nicht.
3. Linien, die gemeinsam schalten (Übereinstimmung der Zeiten ≥ min_gleichlauf), bilden eine Gruppe.
4. Grundfrequenz: größte Frequenz f0 im Bereich min_khz–max_khz, deren Vielfache mindestens zwei Linien der
   Gruppe erklären (Abweichung höchstens 1,5 Bins). Gruppen ohne gemeinsame Grundfrequenz werden nicht gemeldet.
5. Gruppen mit nahezu gleicher Grundfrequenz (±1 %, die Taktfrequenz wandert leicht) sind eine Quelle.
6. Gegenprobe in den Bändern (Kontext.spektren): je Zeitbereich Differenzspektrum während minus direkt davor
   und danach. Ein Vergleichsblock (davor bzw. danach) zählt nur, wenn der Bandpegel dort nicht ebenfalls angehoben
   ist (höchstens max(ref_toleranz_db, halbe Anhebung) über dem niedrigeren Block); sonst läuft der Störer im Band
   noch, etwa weil die LF-Linie wegen wandernder Taktfrequenz früher verloren geht. Zwei Nachweise:
   a) Kamm: Differenzspektrum mit f0 periodisch – Autokorrelation bei f0 um mindestens min_band_r höher als im Tal
      bei f0/2 und 1,5·f0.
   b) Gleichlauf: Der Bandpegel (Median über die Bins) hat am Beginn oder Ende des Zeitbereichs eine scharfe Kante
      (Kantenerkennung des Helfers aenderung, mindestens gleichlauf_db) höchstens gleichlauf_schritte Messschritte
      neben der Schaltzeit der LF-Linien, und liegt im Zeitbereich mindestens gleichlauf_db über dem Vergleich.
      Das trägt auch dann, wenn der Kamm im Band breitbandig verwischt ist (wandernde Taktfrequenz, hohe Ordnung).
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from scipy.ndimage import median_filter
from .. import merkmale as mm
from . import helfer
from .aenderung import bereiche_zusammenfuehren

STANDARD = {"floor_khz": 10.0, "threshold_db": 10.0, "min_measurements": 3, "max_fraction": 0.8, "min_sync": 0.6,
            "min_khz": 2.0, "max_khz": 100.0, "max_order": 40, "min_band_r": 0.5,
            "ref_tolerance_db": 1.5, "sync_db": 3.0, "sync_steps": 1,
            "known_khz": [77.5, 129.1, 135.6, 139.0, 147.3, 153.0, 162.0, 171.0, 177.0, 183.0, 189.0, 198.0],
            "known_tolerance_khz": 0.8}


def _z(x: float, n: int = 1) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def _intervalle(an: np.ndarray, zeiten: list, schritt: dt.timedelta, min_n: int) -> list[tuple[int, int]]:
    """Zusammenhängende Läufe (Index von, bis einschließlich) mit mindestens min_n Messungen; Lücken in der Zeit trennen."""
    out, start = [], None
    for j in range(len(an) + 1):
        weiter = j < len(an) and an[j] and (start is None or zeiten[j] - zeiten[j - 1] <= 1.5 * schritt)
        if weiter and start is None:
            start = j
        elif not weiter and start is not None:
            if j - start >= min_n:
                out.append((start, j - 1))
            start = j if j < len(an) and an[j] else None
    return out


def geschaltete_linien(f: np.ndarray, werte: np.ndarray, zeiten: list, schritt: dt.timedelta, p: dict) -> list[dict]:
    bw = float(np.median(np.diff(f)))
    n = int(round(p["floor_khz"] * 1e3 / bw)) | 1
    erh = werte - median_filter(werte, size=(n, 1), mode="nearest")
    ueber = erh > p["threshold_db"]
    ueber = ueber | np.roll(ueber, 1, axis=0) | np.roll(ueber, -1, axis=0)             # Linie darf um ±1 Bin wandern
    bekannt = np.zeros(f.size, bool)
    for fb in p["known_khz"]:
        bekannt |= np.abs(f - fb * 1e3) <= p["known_tolerance_khz"] * 1e3
    linien = []
    for i in range(1, f.size - 1):
        if bekannt[i] or not ueber[i].any():
            continue
        an = ueber[i] & (erh[i] >= erh[i - 1]) | ueber[i] & (erh[i] >= erh[i + 1])     # Bin ist (fast) lokales Maximum
        an &= erh[i] > p["threshold_db"] - 3
        if an.mean() > p["max_fraction"] or an.sum() < p["min_measurements"]:
            continue
        iv = _intervalle(an, zeiten, schritt, p["min_measurements"])
        if not iv:
            continue
        maske = np.zeros(len(zeiten), bool)
        for a, b in iv:
            maske[a:b + 1] = True
        linien.append({"i": i, "f": float(f[i]), "an": maske, "anhebung_db": float(np.median(erh[i, maske]))})
    zusammen = []                                                    # Nachbarbins derselben Linie: stärksten behalten
    for l in sorted(linien, key=lambda x: -x["anhebung_db"]):
        if not any(abs(l["i"] - z["i"]) <= 3 and _gleichlauf(l["an"], z["an"]) >= p["min_sync"] for z in zusammen):
            zusammen.append(l)
    return sorted(zusammen, key=lambda x: x["f"])


def _gleichlauf(a: np.ndarray, b: np.ndarray) -> float:
    beide, eines = (a & b).sum(), (a | b).sum()
    return float(beide / eines) if eines else 0.0


def gruppiere(linien: list[dict], p: dict) -> list[list[dict]]:
    gruppen: list[list[dict]] = []
    for l in sorted(linien, key=lambda x: -x["anhebung_db"]):
        for g in gruppen:
            if _gleichlauf(l["an"], g[0]["an"]) >= p["min_sync"]:
                g.append(l); break
        else:
            gruppen.append([l])
    return gruppen


def grundfrequenz(freqs: list[float], bw: float, p: dict) -> tuple[float, list[int]] | None:
    """Größte Grundfrequenz, deren Vielfache mindestens zwei Linien erklären. Rückgabe (f0, Ordnung je Linie, 0 = keine)."""
    if len(freqs) < 2:
        return None
    best = None
    for fi in freqs:
        for n in range(1, p["max_order"] + 1):
            f0 = fi / n
            if not p["min_khz"] * 1e3 <= f0 <= p["max_khz"] * 1e3:
                continue
            ordnung = [int(round(x / f0)) for x in freqs]
            passt = [o if o >= 1 and abs(x - o * f0) <= 1.5 * bw else 0 for x, o in zip(freqs, ordnung)]
            treffer = sum(o > 0 for o in passt)
            if treffer >= 2 and (best is None or treffer > best[2] or (treffer == best[2] and f0 > best[0])):
                best = (f0, passt, treffer)
    if best is None:
        return None
    f0, passt, _ = best
    f0 = float(np.median([x / o for x, o in zip(freqs, passt) if o]))          # verfeinern
    return f0, passt


def _periodizitaet(d: np.ndarray, bw: float, f0: float) -> float | None:
    """Autokorrelation des Differenzspektrums bei f0 minus beim Tal (f0/2 und 1,5·f0). Echte Kämme zeigen dort einen
    deutlichen Unterschied, zufällige Strukturen nicht. None = Bereich zu schmal."""
    x = d - median_filter(d, size=min(301, (d.size // 2) * 2 - 1), mode="nearest")
    x = np.clip(np.nan_to_num(x), -3, 3); x = x - x.mean()
    lag = f0 / bw
    if not x.any() or d.size < 8 * lag:
        return None
    ak = np.correlate(x, x, "full")[x.size - 1:]; ak = ak / ak[0]
    wert = lambda l: float(ak[max(int(round(l)) - 1, 0):int(round(l)) + 2].max())  # noqa: E731
    tal = lambda l: float(ak[max(int(round(l)) - 1, 0):int(round(l)) + 2].min())   # noqa: E731
    return wert(lag) - max(tal(lag / 2), tal(1.5 * lag))


def band_nachweis(baender: list[dict], spans: list[tuple], f0: float, schritt: dt.timedelta, p: dict) -> list[dict]:
    """Ist die Quelle in einem Band nachweisbar (Schritt 6)? Je Zeitbereich: Mittel während minus Mittel direkt davor und
    danach (je bis zu 6 Messungen, gleicher Tag, nur Blöcke ohne Störer), damit Tagesgang und andere Ereignisse den
    Vergleich nicht überdecken. Rückgabe je Band mit Nachweis: Kamm-Zeitbereiche (zeitbereiche, r) und
    Gleichlauf-Zeitbereiche (gleichlauf_zeitbereiche)."""
    from .aenderung import _mittel_db, kanten, STANDARD as KANTEN
    out = []
    tol = p["sync_steps"] * schritt
    for b in baender:
        with np.errstate(all="ignore"):
            pegel = np.array([np.nanmedian(c) if np.isfinite(c).any() else np.nan for c in b["werte"].T])
        ks = kanten(pegel, b["zeiten"], schritt, {**KANTEN, "threshold_db": p["sync_db"]})
        kamm, gleich, kamm_zb, gleich_zb = None, None, [], []
        for a, e in spans:
            innen = [j for j, t in enumerate(b["zeiten"]) if a <= t < e]
            vor = [j for j, t in enumerate(b["zeiten"]) if a - 6 * schritt <= t < a and t.date() == a.date()]
            nach = [j for j, t in enumerate(b["zeiten"]) if e <= t < e + 6 * schritt and t.date() == (e - schritt).date()]
            bloecke = [x for x in (vor, nach) if x]
            if len(innen) < p["min_measurements"] or not bloecke:
                continue
            p_innen = float(np.nanmedian(pegel[innen]))
            basis = min(float(np.nanmedian(pegel[x])) for x in bloecke)
            grenze = basis + max(p["ref_tolerance_db"], 0.5 * (p_innen - basis))
            sauber = [x for x in bloecke if float(np.nanmedian(pegel[x])) <= grenze]
            ref = [j for x in sauber for j in x]
            if len(ref) < 2:
                continue
            d = _mittel_db(b["werte"][:, innen]) - _mittel_db(b["werte"][:, ref])
            zeit = f"{a:%d.%m. %H:%M}–{e:%H:%M}"
            r = _periodizitaet(d, b["bw"], f0)
            if r is not None and r >= p["min_band_r"]:
                kamm_zb.append(zeit)
                if kamm is None or r > kamm["r"]:
                    kamm = {"r": round(r, 2), "anhebung_db": round(float(np.nanmedian(d)), 1)}
            anhebung = p_innen - float(np.nanmedian(pegel[ref]))
            kante_an = vor in sauber and any(k["sprung"] > 0 and abs(b["zeiten"][k["i"]] - a) <= tol for k in ks)
            kante_aus = nach in sauber and any(k["sprung"] < 0 and abs(b["zeiten"][k["i"]] - e) <= tol for k in ks)
            if (kante_an or kante_aus) and anhebung >= p["sync_db"]:
                gleich_zb.append(zeit)
                if gleich is None or anhebung > gleich["anhebung_db"]:
                    gleich = {"anhebung_db": round(anhebung, 1)}
        if kamm or gleich:
            out.append({"von_mhz": round(float(b["f"][0]) / 1e6, 3), "bis_mhz": round(float(b["f"][-1]) / 1e6, 3),
                        "r": kamm["r"] if kamm else None, "anhebung_db": (kamm or gleich)["anhebung_db"],
                        "zeitbereiche": kamm_zb, "gleichlauf_zeitbereiche": gleich_zb,
                        **({"gleichlauf_anhebung_db": gleich["anhebung_db"]} if gleich else {})})
    return out


def _oberwelle(ordnung: int, linien: list[dict]) -> str:
    """Eine Oberwelle im Text; wandert die Grundfrequenz, erscheint dieselbe Ordnung mehrfach -> Frequenzbereich."""
    fs = [l["f_khz"] for l in linien]
    f = _z(fs[0], 1) if max(fs) - min(fs) < 0.05 else f"{_z(min(fs), 1)}–{_z(max(fs), 1)}"
    return f"{ordnung}. {f} kHz +{_z(max(l['anhebung_db'] for l in linien), 0)} dB"


def zusammenfuehren(gruppen: list[tuple[float, list[dict], list[int]]], toleranz: float = 0.01):
    """Gruppen mit nahezu gleicher Grundfrequenz (Frequenz wandert leicht) gehören zur selben Quelle."""
    out: list[list] = []
    for f0, g, o in sorted(gruppen, key=lambda x: x[0]):
        if out and abs(f0 - out[-1][0]) / out[-1][0] <= toleranz:
            out[-1][1] += g; out[-1][2] += o; out[-1][3].append(f0)
        else:
            out.append([f0, list(g), list(o), [f0]])
    return out


@helfer("linien", "0.2.2", "Geschaltete LF-Linien (66–200 kHz) mit gemeinsamer Grundfrequenz; Gegenprobe des Kamms in den Bändern",
        ("OBERWELLEN_TAKTFREQUENZ",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("linien", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    lf = bereiche_zusammenfuehren(getattr(k, "lf", []))
    if not lf:
        return []
    b = lf[0]
    zeiten = b["zeiten"]
    baender = bereiche_zusammenfuehren(k.spektren) if k.spektren else []
    kandidaten = []
    for g in gruppiere(geschaltete_linien(b["f"], b["werte"], zeiten, schritt, p), p):
        g.sort(key=lambda l: l["f"])
        gf = grundfrequenz([l["f"] for l in g], b["bw"], p)
        if gf is not None:
            kandidaten.append((gf[0], g, gf[1]))
    out = []
    for _, g, ordnung, f0s in zusammenfuehren(kandidaten):
        f0 = float(np.median(f0s))
        linien = sorted([{"f_khz": round(l["f"] / 1e3, 2), "ordnung": o, "anhebung_db": round(l["anhebung_db"], 1)}
                         for l, o in zip(g, ordnung) if o], key=lambda x: x["f_khz"])
        an = np.zeros(len(zeiten), bool)
        for l, o in zip(g, ordnung):
            if o:
                an |= l["an"]
        an_zeiten = {zeiten[j] for j in np.where(an)[0]}
        spans = [(zeiten[a], zeiten[e] + schritt) for a, e in _intervalle(an, zeiten, schritt, p["min_measurements"])]
        if not spans:
            continue
        nachweis = band_nachweis(baender, spans, f0, schritt, p)
        kz = {"grundfrequenz_khz": round(f0 / 1e3, 3), "grundfrequenz_min_khz": round(min(f0s) / 1e3, 3),
              "grundfrequenz_max_khz": round(max(f0s) / 1e3, 3), "linien": linien, "baender_nachgewiesen": nachweis,
              "messungen": int(an.sum()), "tage": len({t.date() for t in an_zeiten}), "zeitbereiche": len(spans),
              "von_mhz": round(min(l["f_khz"] for l in linien) / 1e3, 4),
              "bis_mhz": max([round(max(l["f_khz"] for l in linien) / 1e3, 4)] + [n["bis_mhz"] for n in nachweis])}
        je_oberwelle = [_oberwelle(o, [l for l in linien if l["ordnung"] == o]) for o in sorted({l["ordnung"] for l in linien})]
        oberwellen = ", ".join(je_oberwelle)
        zeit = (", ".join(f"{a:%d.%m. %H:%M}–{e:%H:%M}" for a, e in spans) + " UTC") if len(spans) <= 4 else \
            f"{len(spans)} Zeitbereiche zwischen {spans[0][0]:%d.%m. %H:%M} und {spans[-1][1]:%d.%m. %H:%M} UTC"
        takt = _z(f0 / 1e3, 2) + " kHz"
        if len(f0s) > 1 and max(f0s) - min(f0s) >= 10:
            takt += f" ({_z(min(f0s) / 1e3, 2)}–{_z(max(f0s) / 1e3, 2)})"
        text = f"Oberwellen einer Taktfrequenz von {takt} schalten gemeinsam ({oberwellen}; {zeit})"
        if any(n["zeitbereiche"] for n in nachweis):
            text += "; Kamm auch nachweisbar in " + ", ".join(
                f"{_z(n['von_mhz'], 2)}–{_z(n['bis_mhz'], 2)} MHz ({', '.join(n['zeitbereiche'])})" for n in nachweis if n["zeitbereiche"])
        if any(n["gleichlauf_zeitbereiche"] for n in nachweis):
            text += "; Rauschboden schaltet mit in " + ", ".join(
                f"{_z(n['von_mhz'], 2)}–{_z(n['bis_mhz'], 2)} MHz (+{_z(n['gleichlauf_anhebung_db'])} dB; {', '.join(n['gleichlauf_zeitbereiche'])})"
                for n in nachweis if n["gleichlauf_zeitbereiche"])
        # Version 0.2.2: Beschreibung gegliedert für die Störbild-Tabelle (Zeitbereiche des Merkmals stehen eigens)
        gliederung = [mm.punkt(f"Oberwellen einer Taktfrequenz von {takt} schalten gemeinsam"),
                      mm.punkt("Oberwellen (Ordnung, Frequenz, Anhebung):", *je_oberwelle)]
        if any(n["zeitbereiche"] for n in nachweis):
            gliederung.append(mm.punkt("Kamm auch nachweisbar in:", *(
                f"{_z(n['von_mhz'], 2)}–{_z(n['bis_mhz'], 2)} MHz ({', '.join(n['zeitbereiche'])})" for n in nachweis if n["zeitbereiche"])))
        if any(n["gleichlauf_zeitbereiche"] for n in nachweis):
            gliederung.append(mm.punkt("Rauschboden schaltet mit in:", *(
                f"{_z(n['von_mhz'], 2)}–{_z(n['bis_mhz'], 2)} MHz +{_z(n['gleichlauf_anhebung_db'])} dB ({', '.join(n['gleichlauf_zeitbereiche'])})"
                for n in nachweis if n["gleichlauf_zeitbereiche"])))
        out.append(mm.Merkmal("Geschaltete Oberwellen", "warnung", text, spans, kategorie="OBERWELLEN_TAKTFREQUENZ", kennzahlen=kz,
                              gliederung=gliederung))
    return out
