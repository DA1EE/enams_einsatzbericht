"""Helfer 'linien': gemeinsam schaltende Linien im LF-Bereich (66–200 kHz) und ihre Grundfrequenz finden.

Schaltnetzteile und Umrichter arbeiten mit einer festen Taktfrequenz (typisch 10–100 kHz). Im LF-Bereich
erscheinen deren Oberwellen als schmale, kräftige Linien, die mit dem Gerät ein- und ausschalten. In den
Amateurfunkbändern ist derselbe Störer oft nur als flacher Kamm sichtbar, der für die Raster-Erkennung zu
schwach ist. Die LF-Linien sind dann die deutlichste Spur und liefern die genauen Schaltzeiten.

Der Befund ist das gemeinsame Schalten. Die Grundfrequenz ist eine Deutung und kann gesichert, möglich oder nicht
erkennbar sein (Schritt 5 und 7).

Verfahren:
1. Je Messung Erhöhung über dem gleitenden Median (boden_khz); Linie = Bin mit Erhöhung > schwelle_db.
2. Je Frequenz (Nachbarbins zusammengefasst) die Zeiten, in denen die Linie da ist. Geschaltet heißt: in
   mindestens min_messungen aufeinanderfolgenden Messungen da und in höchstens max_anteil aller Messungen.
   Dauerhafte Sender und bekannte Frequenzen (bekannte_khz, z. B. DCF77, Langwelle) zählen nicht. Ab 0.3.0 hat eine Linie
   in mindestens der Hälfte ihrer Messungen ein eigenes Maximum; sonst ist sie die Flanke eines Nachbarsignals.
3. Linien, die gemeinsam schalten (Übereinstimmung der Zeiten ≥ min_gleichlauf), bilden eine Gruppe.
4. Genaue Lage (ab 0.3.0): Scheitel der Parabel durch das Maximum und seine Nachbarbins, gemittelt über die Messungen, in
   denen die meisten Linien der Gruppe da sind. Echte Oberwellen liegen so meist auf 0,1 Bin (30 Hz) genau auf ihrem
   Vielfachen; der Bin allein ließe fast jede Grundfrequenz zu.
5. Grundfrequenz (ab 0.3.0): die Frequenz im Bereich min_khz–max_khz, deren Vielfache die Linien mit der kleinsten
   Zufallswahrscheinlichkeit erklären (grundfrequenz); passen mehrere etwa gleich gut, die größte davon. Gesichert ist sie,
   wenn mindestens drei Linien passen, die Zufallswahrscheinlichkeit höchstens max_chance_probability beträgt und keine
   andere Frequenz etwa gleich gut passt, oder durch den Kamm aus Schritt 7; möglich bis max_chance_possible, sonst nicht
   erkennbar. Zwei Linien allein sichern sie nicht: Zu zwei Oberwellen passt oft auch ein Vielfaches des Takts, etwa zur
   2. und 4. Oberwelle das Doppelte.
6. Gruppen derselben Quelle zusammenfassen: gleiche Linien, alle um denselben Faktor verschoben (die Taktfrequenz wandert,
   bis 1 %), oder gleiche, mindestens mögliche Grundfrequenz (±1 %).
7. Gegenprobe in den Bändern (Kontext.spektren): je Zeitbereich Differenzspektrum während minus direkt davor
   und danach. Ein Vergleichsblock (davor bzw. danach) zählt nur, wenn der Bandpegel dort nicht ebenfalls angehoben
   ist (höchstens max(ref_toleranz_db, halbe Anhebung) über dem niedrigeren Block); sonst läuft der Störer im Band
   noch, etwa weil die LF-Linie wegen wandernder Taktfrequenz früher verloren geht. Zwei Nachweise:
   a) Kamm: Differenzspektrum mit f0 periodisch – Autokorrelation bei f0 um mindestens min_band_r höher als im Tal
      bei f0/2, 1,5·f0 und (ab 0.3.0) f0/3. Der Kamm sichert auch die Grundfrequenz: Beim Doppelten oder Dreifachen des
      wahren Abstands läge an einer dieser Stellen ebenfalls eine Spitze.
   b) Gleichlauf: Der Bandpegel (Median über die Bins) hat am Beginn oder Ende des Zeitbereichs eine scharfe Kante
      (Kantenerkennung des Helfers aenderung, mindestens gleichlauf_db) höchstens gleichlauf_schritte Messschritte
      neben der Schaltzeit der LF-Linien, und liegt im Zeitbereich mindestens gleichlauf_db über dem Vergleich.
      Das trägt auch dann, wenn der Kamm im Band breitbandig verwischt ist (wandernde Taktfrequenz, hohe Ordnung).
      Ab 0.3.0 muss das in mindestens der Hälfte der prüfbaren Zeitbereiche so sein (sync_min_fraction): Bei vielen
      Schaltzeiten trifft eine davon meist auch zufällig auf eine Kante im Band.
Frequenzbereiche des Merkmals (ab 0.3.0): das Stück von der tiefsten bis zur höchsten LF-Linie und die Bänder mit Nachweis.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from scipy.ndimage import maximum_filter1d, median_filter
from scipy.stats import binom
from .. import merkmale as mm
from . import NichtPruefbar, helfer, zu_wenige
from .aenderung import bereiche_zusammenfuehren

STANDARD = {"floor_khz": 10.0, "threshold_db": 10.0, "min_measurements": 3, "max_fraction": 0.8, "min_sync": 0.6,
            "min_khz": 2.0, "max_khz": 100.0, "max_order": 40,
            "max_chance_probability": 0.01, "max_chance_possible": 0.2,          # base frequency secured / possible
            "min_band_r": 0.5, "ref_tolerance_db": 1.5, "sync_db": 3.0, "sync_steps": 1, "sync_min_fraction": 0.5,
            "known_khz": [77.5, 129.1, 135.6, 139.0, 147.3, 153.0, 162.0, 171.0, 177.0, 183.0, 189.0, 198.0],
            "known_tolerance_khz": 0.8}
GIPFEL_BIN = 2                              # a line has a maximum of its own at most this many bins away
TOLERANZEN_BIN = (0.1, 0.2, 0.5)            # distance of a line from the multiple of the base frequency, one search for each
SICHER_LINIEN = 3                           # lines on multiples of a secured base frequency (without a comb in a band)
MEHRDEUTIG = 10                             # candidates up to this multiple of the least chance are about as good as the best one
WANDERUNG = 0.01                            # a source keeps its base frequency to this share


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


def _gipfel(werte: np.ndarray) -> np.ndarray:
    """Bins (rows) that are a maximum over the frequency, per measurement (columns)."""
    out = np.zeros(werte.shape, bool)
    out[1:-1] = (werte[1:-1] >= werte[:-2]) & (werte[1:-1] >= werte[2:])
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
    # flank of a neighbouring signal: no maximum of its own (e.g. beside a strong transmitter outside known_tolerance_khz)
    gipfel = maximum_filter1d(_gipfel(werte), 2 * GIPFEL_BIN + 1, axis=0)
    return sorted((l for l in zusammen if gipfel[l["i"], l["an"]].mean() >= 0.5), key=lambda x: x["f"])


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


def genaue_lagen(f: np.ndarray, werte: np.ndarray, gruppe: list[dict]) -> list[dict]:
    """Lines of a group with their exact frequency (step 4), sorted by it. All positions come from the same measurements if
    possible: a drift then shifts all lines alike. Lines less than one bin apart are the same line, the stronger one stays."""
    bw, gipfel = float(np.median(np.diff(f))), _gipfel(werte)
    zahl = np.sum([l["an"] for l in gruppe], axis=0)
    out = []
    for l in sorted(gruppe, key=lambda x: -x["anhebung_db"]):
        lo, hi = max(l["i"] - GIPFEL_BIN, 1), min(l["i"] + GIPFEL_BIN, f.size - 2) + 1
        da = l["an"] & gipfel[lo:hi].any(axis=0)
        gemeinsam = da & (zahl == zahl.max())
        j = np.flatnonzero(gemeinsam if gemeinsam.any() else da)
        i = lo + np.where(gipfel[lo:hi, j], werte[lo:hi, j], -np.inf).argmax(axis=0)
        links, mitte, rechts = (werte[i + x, j] for x in (-1, 0, 1))
        lage = float(np.mean(f[i] + bw * 0.5 * (links - rechts) / np.minimum(links - 2 * mitte + rechts, -1e-9)))
        if all(abs(lage - x["f"]) >= bw for x in out):
            out.append({**l, "f": lage})
    return sorted(out, key=lambda x: x["f"])


def grundfrequenz(freqs: list[float], bw: float, p: dict) -> dict:
    """Base frequency whose multiples explain at least two lines (step 5): f0 or None, zufall = the probability that chance does it
    as well, sicher = secured by the position of the lines.

    Every line divided by 1 … max_order is a candidate. It explains that line by construction; each of the N - 1 others lies on
    a multiple by chance with the probability 2 · tolerance / candidate (binomial distribution). One of the many candidates
    fits easily, the smaller the more easily. The chance therefore is the sum over all candidates that are at least as large,
    times the number of tolerances (upper bound). Random lines stay below 1 % in 0.3 to 1 % of all cases (2 to 10 lines).

    The least chance alone does not decide: A line of another source often fits a fraction of the true base frequency, which then
    explains one line more. Of all candidates about as good as the best one (MEHRDEUTIG) the largest counts, not secured."""
    fs = np.asarray(freqs, float)
    d = (fs[:, None] / np.arange(1, p["max_order"] + 1)).ravel()
    d = np.sort(d[(d >= p["min_khz"] * 1e3) & (d <= p["max_khz"] * 1e3)])[::-1]
    ordnung = np.round(fs / d[:, None])
    rest = np.abs(fs - ordnung * d[:, None]) / bw
    funde = []                                                         # (chance, base frequency, number of lines)
    for tol in TOLERANZEN_BIN:
        passt = rest <= tol
        treffer = passt.sum(axis=1)
        for n in range(2, fs.size + 1):
            if (treffer == n).any():
                i = int(np.argmax(treffer == n))                       # largest candidate with n lines: the least chance
                z = len(TOLERANZEN_BIN) * float(binom.sf(n - 2, fs.size - 1, np.minimum(1.0, 2 * tol * bw / d[:i + 1])).sum())
                funde.append((min(1.0, z), float(np.median(fs[passt[i]] / ordnung[i, passt[i]])), n))
    if not funde:
        return {"f0": None, "zufall": 1.0, "sicher": False}
    gut = [x for x in funde if x[0] <= MEHRDEUTIG * min(funde)[0]]
    gleich = [x for x in gut if x[1] >= (1 - WANDERUNG) * max(f0 for _, f0, _ in gut)]
    zufall, f0, n = min(gleich)
    return {"f0": f0, "zufall": zufall,
            "sicher": len(gleich) == len(gut) and n >= SICHER_LINIEN and zufall <= p["max_chance_probability"]}


def _verschiebung(a: list[dict], b: list[dict], bw: float) -> float | None:
    """Factor by which group b lies above group a if both contain the same lines: every line of the smaller group is one of
    the larger group, all shifted by the same factor (up to WANDERUNG). None = different lines."""
    gross, klein = (np.array([l["f"] for l in g]) for g in sorted((a, b), key=len, reverse=True))
    faktor = klein[0] / gross                                      # the first line may be any line of the larger group
    rest = np.abs(klein[:, None, None] - gross[:, None] * faktor).min(axis=1).max(axis=0)
    rest[np.abs(faktor - 1) > WANDERUNG] = np.inf
    i = int(np.argmin(rest))
    if rest[i] > TOLERANZEN_BIN[-1] * bw:
        return None
    return float(faktor[i] if len(a) >= len(b) else 1 / faktor[i])


def quellen(gruppen: list[dict], bw: float, p: dict) -> list[list[dict]]:
    """Groups of the same source (step 6), the one with the best proven base frequency first. New key faktor: the lines of the
    group lie higher than those of the first group by this factor."""
    out: list[list[dict]] = []
    for g in sorted(gruppen, key=lambda x: (not x["sicher"], x["zufall"])):
        for quelle in out:
            erste = quelle[0]
            faktor = _verschiebung(erste["linien"], g["linien"], bw)
            if faktor is None and erste["f0"] and g["f0"] and g["zufall"] <= p["max_chance_possible"] \
                    and abs(g["f0"] / erste["f0"] - 1) <= WANDERUNG:
                faktor = g["f0"] / erste["f0"]
            if faktor is not None:
                quelle.append({**g, "faktor": faktor})
                break
        else:
            out.append([{**g, "faktor": 1.0}])
    return out


def linien_der_quelle(quelle: list[dict], f0: float | None, bw: float) -> list[dict]:
    """Every line of a source once: f = its frequencies in the groups (Hz), ordnung = which multiple of f0 it is or None."""
    out = []
    for g in quelle:
        for l in g["linien"]:
            lage = l["f"] / g["faktor"]                            # without the drift
            gleiche = next((x for x in out if abs(x["lage"] - lage) < bw), None)
            if gleiche:
                gleiche["f"].append(l["f"])
                gleiche["anhebung_db"] = max(gleiche["anhebung_db"], l["anhebung_db"])
            else:
                n = round(lage / f0) if f0 else 0
                passt = n > 0 and abs(lage - n * f0) <= TOLERANZEN_BIN[-1] * bw
                out.append({"lage": lage, "f": [l["f"]], "ordnung": n if passt else None, "anhebung_db": l["anhebung_db"]})
    return sorted(out, key=lambda x: x["lage"])


def _periodizitaet(d: np.ndarray, bw: float, f0: float) -> float | None:
    """Autokorrelation des Differenzspektrums bei f0 minus beim Tal (f0/3, f0/2 und 1,5·f0). Echte Kämme zeigen dort einen
    deutlichen Unterschied, zufällige Strukturen nicht. None = Bereich zu schmal."""
    x = d - median_filter(d, size=min(301, (d.size // 2) * 2 - 1), mode="nearest")
    x = np.clip(np.nan_to_num(x), -3, 3); x = x - x.mean()
    lag = f0 / bw
    if not x.any() or d.size < 8 * lag:
        return None
    ak = np.correlate(x, x, "full")[x.size - 1:]; ak = ak / ak[0]
    wert = lambda l: float(ak[max(int(round(l)) - 1, 0):int(round(l)) + 2].max())  # noqa: E731
    tal = lambda l: float(ak[max(int(round(l)) - 1, 0):int(round(l)) + 2].min())   # noqa: E731
    return wert(lag) - max(tal(lag / 3), tal(lag / 2), tal(1.5 * lag))


def _vergleich(zeiten: list, pegel: np.ndarray, a: dt.datetime, e: dt.datetime, schritt: dt.timedelta,
               p: dict) -> tuple[list[int], list[int], list[int]] | None:
    """Messungen (Index) im Zeitbereich [a, e) sowie direkt davor und danach (je bis zu 6, gleicher Tag), damit Tagesgang und
    andere Ereignisse den Vergleich nicht überdecken. Ein Block, in dem der Störer im Band noch läuft (Schritt 7), ist leer.
    None = kein Vergleich möglich."""
    innen = [j for j, t in enumerate(zeiten) if a <= t < e]
    vor = [j for j, t in enumerate(zeiten) if a - 6 * schritt <= t < a and t.date() == a.date()]
    nach = [j for j, t in enumerate(zeiten) if e <= t < e + 6 * schritt and t.date() == (e - schritt).date()]
    if len(innen) < p["min_measurements"] or not vor + nach:
        return None
    p_innen, *p_block = (float(np.nanmedian(pegel[x])) if x else np.inf for x in (innen, vor, nach))
    grenze = min(p_block) + max(p["ref_tolerance_db"], 0.5 * (p_innen - min(p_block)))
    vor, nach = (x if y <= grenze else [] for x, y in zip((vor, nach), p_block))
    return (innen, vor, nach) if len(vor + nach) >= 2 else None


def band_nachweis(baender: list[dict], spans: list[tuple], kaemme: list[tuple], schritt: dt.timedelta, p: dict) -> list[dict]:
    """Ist die Quelle in einem Band nachweisbar (Schritt 7)? spans: Zeitbereiche der Quelle (Gleichlauf); kaemme: (Beginn, Ende,
    Grundfrequenz) je Gruppe, denn über eine gewanderte Grundfrequenz gemittelt verwischt der Kamm. Rückgabe je Band mit
    Nachweis: Kamm-Zeitbereiche (zeitbereiche, r) und Gleichlauf-Zeitbereiche (gleichlauf_zeitbereiche)."""
    from .aenderung import _mittel_db, kanten, STANDARD as KANTEN
    out, tol = [], p["sync_steps"] * schritt
    for b in baender:
        with np.errstate(all="ignore"):
            pegel = np.array([np.nanmedian(c) if np.isfinite(c).any() else np.nan for c in b["werte"].T])
        kamm, gleich, geprueft = [], [], 0                         # (Güte oder Anhebung, Zeitbereich, Anhebung)
        for a, e, f0 in kaemme:
            if v := _vergleich(b["zeiten"], pegel, a, e, schritt, p):
                d = _mittel_db(b["werte"][:, v[0]]) - _mittel_db(b["werte"][:, v[1] + v[2]])
                r = _periodizitaet(d, b["bw"], f0)
                if r is not None and r >= p["min_band_r"]:
                    kamm.append((round(r, 2), f"{a:%d.%m. %H:%M}–{e:%H:%M}", round(float(np.nanmedian(d)), 1)))
        ks = kanten(pegel, b["zeiten"], schritt, {**KANTEN, "threshold_db": p["sync_db"]})
        for a, e in spans:
            if v := _vergleich(b["zeiten"], pegel, a, e, schritt, p):
                geprueft += 1
                innen, vor, nach = v
                anhebung = float(np.nanmedian(pegel[innen])) - float(np.nanmedian(pegel[vor + nach]))
                kante_an = vor and any(k["sprung"] > 0 and abs(b["zeiten"][k["i"]] - a) <= tol for k in ks)
                kante_aus = nach and any(k["sprung"] < 0 and abs(b["zeiten"][k["i"]] - e) <= tol for k in ks)
                if (kante_an or kante_aus) and anhebung >= p["sync_db"]:
                    gleich.append((round(anhebung, 1), f"{a:%d.%m. %H:%M}–{e:%H:%M}"))
        if len(gleich) < p["sync_min_fraction"] * geprueft:        # chance hits among many time ranges
            gleich = []
        if kamm or gleich:
            r, _, anhebung = max(kamm, default=(None, "", 0.0))
            out.append({"von_mhz": round(float(b["f"][0]) / 1e6, 3), "bis_mhz": round(float(b["f"][-1]) / 1e6, 3),
                        "r": r, "anhebung_db": anhebung if kamm else max(gleich)[0],
                        "zeitbereiche": [z for _, z, _ in kamm], "gleichlauf_zeitbereiche": [z for _, z in gleich],
                        **({"gleichlauf_anhebung_db": max(gleich)[0]} if gleich else {})})
    return out


def _deutung(f0s: list[float], zufall: float, sicher: bool, kamm: bool, p: dict) -> tuple[str, str]:
    """What can be said about the base frequency (step 5): status gesichert, möglich or unklar and the wording for the text.
    f0s: base frequency of each group, the first one is that of the source."""
    prozent = "unter 0,1" if zufall < 0.001 else _z(100 * zufall, 1 if zufall < 0.1 else 0)
    chance = f"Zufallswahrscheinlichkeit {prozent} %"
    belege = []
    if sicher:
        belege.append(f"die Lage der Linien ({chance})")
    if kamm:
        belege.append("den Kamm im Band")
    if not f0s or not belege and zufall > p["max_chance_possible"]:
        return "unklar", "keine gemeinsame Grundfrequenz erkennbar"
    takt = _z(f0s[0] / 1e3, 2) + " kHz"
    if max(f0s) - min(f0s) >= 10:
        takt += f" ({_z(min(f0s) / 1e3, 2)}–{_z(max(f0s) / 1e3, 2)})"
    if belege:
        return "gesichert", f"Grundfrequenz {takt}, gesichert durch {' und '.join(belege)}"
    return "möglich", f"mögliche Grundfrequenz {takt} oder ein ganzzahliger Bruchteil davon ({chance})"


def _linientext(l: dict) -> str:
    """Eine Linie im Text: Ordnung, falls bekannt, Frequenz (wandert die Quelle: Bereich) und Anhebung."""
    lo, hi = min(l["f"]) / 1e3, max(l["f"]) / 1e3
    text = f"{_z(lo) if hi - lo < 0.05 else f'{_z(lo)}–{_z(hi)}'} kHz +{_z(l['anhebung_db'], 0)} dB"
    return text if l["ordnung"] is None else f"{l['ordnung']}. {text}"


def _beschreibung(linien: list[dict], spans: list[tuple], deutung: str, nachweis: list[dict]) -> tuple[str, list[dict]]:
    """Text of the finding and its outline for the table of patterns (without the time ranges, they have their own column)."""
    def mhz(n):
        return f"{_z(n['von_mhz'], 2)}–{_z(n['bis_mhz'], 2)} MHz"
    zeit = (", ".join(f"{a:%d.%m. %H:%M}–{e:%H:%M}" for a, e in spans) + " UTC") if len(spans) <= 4 else \
        f"{len(spans)} Zeitbereiche zwischen {spans[0][0]:%d.%m. %H:%M} und {spans[-1][1]:%d.%m. %H:%M} UTC"
    je_linie = [_linientext(l) for l in linien]
    in_baendern = {
        "Kamm nachweisbar in": [f"{mhz(n)} ({', '.join(n['zeitbereiche'])})" for n in nachweis if n["zeitbereiche"]],
        "Rauschboden schaltet mit in": [f"{mhz(n)} (+{_z(n['gleichlauf_anhebung_db'])} dB; {', '.join(n['gleichlauf_zeitbereiche'])})"
                                        for n in nachweis if n["gleichlauf_zeitbereiche"]]}
    in_baendern = {k: v for k, v in in_baendern.items() if v}
    kopf = "Linien im Langwellenbereich schalten gemeinsam"
    text = "; ".join([f"{kopf} ({', '.join(je_linie)}; {zeit})", deutung] + [f"{k} {', '.join(v)}" for k, v in in_baendern.items()])
    felder = "Ordnung, Frequenz, Anhebung" if any(l["ordnung"] for l in linien) else "Frequenz, Anhebung"
    return text, [mm.punkt(kopf), mm.punkt(deutung[0].upper() + deutung[1:]), mm.punkt(f"Linien ({felder}):", *je_linie)] \
        + [mm.punkt(f"{k}:", *v) for k, v in in_baendern.items()]


@helfer("linien", "0.3.1", "Gemeinsam schaltende Linien im Langwellenbereich (66–200 kHz), ihre Grundfrequenz, soweit belegt, und "
        "ihr Nachweis in den Bändern über Kamm oder gleichzeitig schaltenden Rauschboden",
        ("OBERWELLEN_TAKTFREQUENZ",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("linien", {}).items() if x in STANDARD}, **parameter}
    schritt = dt.timedelta(minutes=k.raster_min)
    lf = bereiche_zusammenfuehren(getattr(k, "lf", []))
    if not lf:
        raise NichtPruefbar("keine Spektren im Langwellenbereich (66–200 kHz)")
    f, werte, bw, zeiten = (lf[0][x] for x in ("f", "werte", "bw", "zeiten"))
    gemessen = int(np.isfinite(werte).any(axis=0).sum())
    if gemessen < p["min_measurements"]:
        raise NichtPruefbar(zu_wenige("Messungen im Langwellenbereich", gemessen, p["min_measurements"]))
    baender = bereiche_zusammenfuehren(k.spektren) if k.spektren else []
    gruppen = []
    for g in gruppiere(geschaltete_linien(f, werte, zeiten, schritt, p), p):
        g = genaue_lagen(f, werte, g)
        if len(g) >= 2:
            gruppen.append({"linien": g, **grundfrequenz([l["f"] for l in g], bw, p)})

    def zeitbereiche(gruppen):
        an = np.any([l["an"] for g in gruppen for l in g["linien"]], axis=0)
        return an, [(zeiten[a], zeiten[e] + schritt) for a, e in _intervalle(an, zeiten, schritt, p["min_measurements"])]
    out = []
    for quelle in quellen(gruppen, bw, p):
        an, spans = zeitbereiche(quelle)
        f0, zufall = quelle[0]["f0"], quelle[0]["zufall"]
        f0s = [f0 * g["faktor"] for g in quelle] if f0 else []
        kaemme = sorted((a, e, x) for g, x in zip(quelle, f0s) for a, e in zeitbereiche([g])[1])
        nachweis = band_nachweis(baender, spans, kaemme, schritt, p)
        linien = linien_der_quelle(quelle, f0, bw)
        status, deutung = _deutung(f0s, zufall, quelle[0]["sicher"], any(n["zeitbereiche"] for n in nachweis), p)
        if status == "unklar":
            f0s, linien = [], [{**l, "ordnung": None} for l in linien]
        f0_khz = [round(x / 1e3, 3) for x in f0s] or [None]
        kz = {"grundfrequenz": status, "grundfrequenz_khz": f0_khz[0], "grundfrequenz_min_khz": min(f0_khz),
              "grundfrequenz_max_khz": max(f0_khz), "zufall": float(f"{zufall:.2g}"),
              "linien": [{"f_khz": round(float(np.median(l["f"])) / 1e3, 2), "ordnung": l["ordnung"],
                          "anhebung_db": round(l["anhebung_db"], 1)} for l in linien],
              "baender_nachgewiesen": nachweis, "messungen": int(an.sum()),
              "tage": len({zeiten[j].date() for j in np.flatnonzero(an)}), "zeitbereiche": len(spans),
              "bereiche": [{"von_mhz": round(min(linien[0]["f"]) / 1e6, 4), "bis_mhz": round(max(linien[-1]["f"]) / 1e6, 4)}]
              + [{"von_mhz": n["von_mhz"], "bis_mhz": n["bis_mhz"]} for n in nachweis]}
        text, gliederung = _beschreibung(linien, spans, deutung, nachweis)
        out.append(mm.Merkmal("Gemeinsam schaltende Linien im Langwellenbereich", "warnung", text, spans,
                              kategorie="OBERWELLEN_TAKTFREQUENZ", kennzahlen=kz, gliederung=gliederung))
    return out
