"""Helfer 'dauertraeger': schmale Linien, die über lange Zeit auf derselben Frequenz liegen (Muster M2, Funktion F3).

Vorverarbeitung je Tag (tageslinien, beim Einlesen, weil nur dann das volle Spektrum mit allen Bins im Speicher ist):
Rauschboden je Messung als Median von block_bins benachbarten Bins; ein Bin ist aktiv, wenn er schwelle_db darüber
liegt. Behalten werden Bins, die an diesem Tag in mindestens der Hälfte der Messungen aktiv sind (Anteil, Median-Hub).

Auswertung über den Zeitraum: Anteil je Bin = Mittel der Tagesanteile (fehlender Tag = 0). Dauerträger sind Gruppen
benachbarter Bins mit Anteil ≥ min_fraction und höchstens max_width_bins Breite (breitere Signale sind keine Träger).
Gesamtbreite (0.4.0): zusätzlich alle an die Spitze angrenzenden Bins mit mindestens width_fraction ihres Anteils (auch
unter min_fraction) und höchstens width_drop_db weniger Hub; mehr als max_signal_width_bins sind ein breites Signal (z. B.
Datenübertragung in einem SSB-Kanal), kein Träger. Bis 0.3.0 galt ein solches Signal als Träger, wenn nur seine Spitze
min_fraction erreichte. Die Grenze liegt über max_width_bins, weil eng benachbarte Träger und Übersprechen in
Nachbar-Bins bis zu 5 Bins belegen.
Ausgenommen: Rundfunkbänder, FT8-Bereiche und bekannte Sender (linien.known_khz ± linien.known_tolerance_khz). In einem
Amateurfunkband entsteht je Linie ein Merkmal, höchstens max_per_band; die übrigen Linien in Amateurfunkbändern fasst ein
Merkmal zusammen.
Linien außerhalb der Amateurfunkbänder (bands_khz) fasst ab 0.3.0 ein eigenes Merkmal mit Kennzahl relevant = False
zusammen: Für den Amateurfunk sind sie keine Störer und bilden deshalb kein Störbild (wie beim Helfer raster);
bis 0.2.0 standen sie mit den übrigen Linien in Amateurfunkbändern in einem Merkmal.
Gliederung (0.3.0): Die Merkmale liefern ihre Beschreibung zusätzlich als Punkte für die Störbild-Tabelle.
Nutzsignale (0.4.0): Eine Linie in einem Amateurfunkband, deren Eintrag in der Frequenzliste eine zulässige Nutzung ist
(z. B. Bake, Datenstation laut Bandplan) und kein auffälliger, ist ein Nutzsignal: eigenes Merkmal mit Kennzahl
relevant = False und Zusatz „Nutzsignal, nicht relevant“, kein Störbild; sie belegt keinen der max_per_band Plätze.
Kammlinien (0.5.0): Ein Störer-Kandidat in einem Amateurfunkband, der auf einer beobachteten Linie eines Kamms aus dem
Helfer raster liegt (raster.auf_kamm), ist kein eigener Störer. Je Kamm fasst ein Merkmal diese Linien zusammen und
verweist auf das Merkmal des Kamms (Kennzahlen kaemme und eigenstaendig = False, kein Störbild); sie belegen keinen der
max_per_band Plätze. Im Merkmal der Linien außerhalb der Amateurfunkbänder steht nur ihre Zahl. Eine zweite Quelle auf
derselben Frequenz ist damit nicht ausgeschlossen, alle Frequenzen stehen im Text.
Nur eine Kammlogik (0.6.0): Kämme findet allein der Helfer raster. Bis 0.5.0 suchte dieser Helfer zusätzlich selbst nach
Linien in gleichem Abstand und ließ sie ohne Hinweis weg, auch in Amateurfunkbändern und ohne nachgewiesenen Kamm.
Ein kurz aktiver Kamm erklärt keinen Dauerträger: raster muss ihn in mindestens comb_min_presence der Messungen finden.
Einen schwachen Kamm findet die Suche nur in einem Teil der Messungen, obwohl seine Linien dauernd da sind; darum genügen
auch Dauerträger auf mindestens comb_min_lines verschiedenen seiner Linien (kaemme_zuordnen).

Frequenzliste (0.2.0): Jede Linie wird gegen die zentrale Frequenzliste (knowledge.frequency_list,
wissen/frequenzliste.yaml) geprüft, mit list_tolerance_khz Toleranz. Der Text nennt den passenden Eintrag (der schmalste,
ein auffälliger vor einem zulässigen) und zählt im zusammenfassenden Merkmal zulässige, auffällige und Linien ohne Eintrag;
die Kennzahl frequenzliste enthält alle passenden Einträge.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
from .. import frequenzliste as fl, merkmale as mm
from ..zeitreihen import RUNDFUNK_KHZ, z
from . import NichtPruefbar, helfer, raster
from .linien import STANDARD as LINIEN_STANDARD

STANDARD = {"threshold_db": 6.0, "block_bins": 64, "min_fraction": 0.8, "max_width_bins": 3, "max_per_band": 5,
            "max_signal_width_bins": 5, "width_fraction": 0.5, "width_drop_db": 6.0, "comb_min_lines": 4, "comb_min_presence": 0.5,
            "list_tolerance_khz": 0.5}


def tageslinien(sp, cfg: dict) -> dict | None:
    """Kandidaten eines Tages aus dem vollen Spektrum (alle Bins): Frequenz, Anteil aktiver Messungen, Median-Hub."""
    p = {**STANDARD, **{x: y for x, y in cfg.get("dauertraeger", {}).items() if x in STANDARD}}
    v, n = sp.werte_dbuvm, int(p["block_bins"])
    m = (v.shape[0] // n) * n
    if m == 0 or not sp.zeiten_utc:
        return None
    with np.errstate(all="ignore"):
        boden = np.repeat(np.nanmedian(v[:m].reshape(m // n, n, -1), axis=1), n, axis=0)
        ueber = v[:m] - boden
        gueltig = ~np.isnan(ueber)
        anteil = np.where(gueltig.sum(axis=1) > 0, (ueber > p["threshold_db"]).sum(axis=1) / np.maximum(gueltig.sum(axis=1), 1), 0.0)
        kand = np.where(anteil >= 0.5)[0]
        hub = np.nanmedian(ueber[kand], axis=1) if kand.size else np.array([])
    return {"tag": sp.zeiten_utc[0].date(), "f_hz": sp.frequenzen_hz[kand], "anteil": anteil[kand], "hub_db": hub,
            "bin_breite_hz": float(sp.bin_breite_hz), "von": sp.zeiten_utc[0], "bis": sp.zeiten_utc[-1]}


def kaemme_zuordnen(linien: list[dict], kaemme: list[dict], messungen: float, p: dict) -> list[dict]:
    """Assign the persistent carriers to the combs of the helper raster: x["kamm"] is the comb of a line or None. Returns the
    combs that explain carriers: found in at least comb_min_presence of the measurements, or with carriers on at least
    comb_min_lines different lines (the search finds a weak comb only now and then, although its lines are always there).
    The comb with the most carriers comes first, so a line near two combs goes to the better supported one."""
    f, frei, out = np.array([x["f_hz"] for x in linien]), np.ones(len(linien), bool), []
    for x in linien:
        x["kamm"] = None

    def anzahl(auf: np.ndarray, c: dict) -> int:
        """Number of different comb lines with carriers (gap over half a spacing); the double line of two clocks counts once."""
        return int(auf.any()) + int((np.diff(np.sort(f[auf])) > 0.5e3 * c["abstand_khz"]).sum())

    for auf, c in sorted(((raster.auf_kamm(f, c), c) for c in kaemme), key=lambda y: (-anzahl(*y), -y[1]["messungen"])):
        auf = auf & frei
        if auf.any() and (c["messungen"] >= p["comb_min_presence"] * messungen or anzahl(auf, c) >= p["comb_min_lines"]):
            for i in np.flatnonzero(auf):
                linien[i]["kamm"] = c
            frei &= ~auf
            out.append(c)
    return out


def gesamtbreite(f: float, summe: dict[float, float], hub: dict[float, list[float]], bw: float, p: dict) -> int:
    """Width of the whole signal around the peak f: contiguous bins with enough presence and level relative to the peak."""
    hub_min = np.median(hub[f]) - p["width_drop_db"]
    belegt = np.array(sorted(x for x, s in summe.items()
                             if s >= p["width_fraction"] * summe[f] and np.median(hub[x]) >= hub_min))
    i = int(np.searchsorted(belegt, f))
    luecken = np.where(np.diff(belegt) > 1.5 * bw)[0]                        # gap between belegt[j] and belegt[j + 1]
    links = max((int(j) + 1 for j in luecken if j < i), default=0)
    rechts = min((int(j) for j in luecken if j >= i), default=belegt.size - 1)
    return rechts - links + 1


def _in(f_khz: float, bereiche) -> bool:
    return any(a <= f_khz <= b for a, b in bereiche)


def _haupt(treffer: list[fl.Eintrag]) -> fl.Eintrag | None:
    """Eintrag für den Text: ein auffälliger vor einem zulässigen, sonst der schmalste."""
    return next((e for e in treffer if e.auffaellig), treffer[0] if treffer else None)


@helfer("dauertraeger", "0.6.1", "Schmale Linien über lange Zeit auf derselben Frequenz (ohne Rundfunk, FT8, bekannte Sender), "
        "geprüft gegen die Frequenzliste und die Kämme des Helfers raster", ("SCHMALBANDIGER_DAUERTRAEGER",))
def pruefe(k, **parameter):
    p = {**STANDARD, **{x: y for x, y in k.cfg.get("dauertraeger", {}).items() if x in STANDARD}, **parameter}
    tage = [t for t in getattr(k, "traeger", []) if t]
    if not tage:
        raise NichtPruefbar("keine Spektren über den ganzen Messbereich")
    bw = tage[0]["bin_breite_hz"]
    summe: dict[float, float] = {}
    hub: dict[float, list[float]] = {}
    an_tagen: dict[float, list] = {}
    for t in tage:
        for f, a, h in zip(t["f_hz"], t["anteil"], t["hub_db"]):
            schluessel = round(float(f), 1)
            summe[schluessel] = summe.get(schluessel, 0.0) + float(a)
            hub.setdefault(schluessel, []).append(float(h))
            an_tagen.setdefault(schluessel, []).append(t)
    bins = sorted(f for f, s in summe.items() if s / len(tage) >= p["min_fraction"])
    gruppen: list[list[float]] = []
    for f in bins:
        if gruppen and f - gruppen[-1][-1] <= 1.5 * bw:
            gruppen[-1].append(f)
        else:
            gruppen.append([f])
    linien = []
    for g in gruppen:
        if len(g) > p["max_width_bins"]:
            continue
        f = max(g, key=lambda x: np.median(hub[x]))
        linien.append({"f_hz": f, "anteil": round(summe[f] / len(tage), 2), "hub_db": round(float(np.median(hub[f])), 1),
                       "breite_bins": len(g), "tage": an_tagen[f]})
    rundfunk = k.cfg.get("broadcast_khz") or RUNDFUNK_KHZ
    ft8 = list(k.cfg.get("ft8_khz", {}).values())
    sender = {**LINIEN_STANDARD, **k.cfg.get("linien", {})}              # known senders: same list and tolerance as the helper linien
    linien = [x for x in linien if not _in(x["f_hz"] / 1e3, rundfunk) and not _in(x["f_hz"] / 1e3, ft8)
              and not any(abs(x["f_hz"] / 1e3 - b) <= sender["known_tolerance_khz"] for b in sender["known_khz"])
              and gesamtbreite(round(x["f_hz"], 1), summe, hub, bw, p) <= p["max_signal_width_bins"]]
    liste = fl.aus_konfig(k.cfg)
    for x in linien:
        x["liste"] = fl.zuordnen(x["f_hz"] / 1e3, liste, p["list_tolerance_khz"])
    messungen = sum((t["bis"] - t["von"]) / dt.timedelta(minutes=k.raster_min) + 1 for t in tage)
    kaemme = kaemme_zuordnen(linien, raster.kaemme(k) if linien else [], messungen, p)

    def spans(x):
        return [(t["von"], t["bis"] + dt.timedelta(minutes=k.raster_min)) for t in sorted(x["tage"], key=lambda t: t["von"])]

    def kennzahl(x):
        return {"frequenz_khz": round(x["f_hz"] / 1e3, 2), "anteil": x["anteil"], "hub_db": x["hub_db"], "breite_bins": x["breite_bins"],
                "von_mhz": round(x["f_hz"] / 1e6 - 0.002, 4), "bis_mhz": round(x["f_hz"] / 1e6 + 0.002, 4),
                "frequenzliste": [e.kennzahl() for e in x["liste"]]}

    def einordnung(x) -> str:
        """Ergebnis der Frequenzliste für eine Linie in einem Amateurfunkband."""
        if not liste:
            return "Störer-Kandidat, Frequenz gegen Listen prüfen"
        e = _haupt(x["liste"])
        if e is None:
            return "nicht in der Frequenzliste, Störer-Kandidat"
        return f"laut Frequenzliste {e.bezeichnung} ({e.dienst}), {fl.BEWERTUNGEN[e.bewertung]}" + (", Störer-Kandidat" if e.auffaellig else "")

    def kurz(x) -> str:
        e = _haupt(x["liste"])
        return f"{z(x['f_hz'] / 1e3, 1)} kHz (+{z(x['hub_db'])} dB{', ' + e.bezeichnung if e else ''})"

    def verweis(kamm: dict, anzahl: int) -> dict:
        return {**{x: kamm[x] for x in ("abstand_khz", "von_mhz", "bis_mhz", "beginn_utc")}, "linien": anzahl}

    def kammmerkmal(kamm: dict, xs: list[dict]) -> mm.Merkmal:
        """Dauerträger in Amateurfunkbändern, die Linien desselben Kamms sind (0.5.0): ein Verweis, kein eigener Störer."""
        xs = sorted(xs, key=lambda x: x["f_hz"])
        v = verweis(kamm, len(xs))
        baender = list(dict.fromkeys(x["im_band"] for x in xs))
        wer = f"{len(xs)} Dauerträger" if len(xs) > 1 else "Dauerträger"
        satz = f"{wer} in Amateurfunkbändern ({', '.join(baender)}) {'sind Linien' if len(xs) > 1 else 'ist eine Linie'} " \
               f"des Kamms mit {mm.kamm_abstand(v)}"
        je_band = [(f"{b}: " if len(baender) > 1 else "") + ", ".join(kurz(x) for x in xs if x["im_band"] == b) for b in baender]
        folge = "kein eigener Störer"
        return mm.Merkmal("Dauerträger auf Kammlinien", "info", f"{satz}: {'; '.join(je_band)} – {folge}",
                          [(min(t["von"] for x in xs for t in x["tage"]),
                            max(t["bis"] for x in xs for t in x["tage"]) + dt.timedelta(minutes=k.raster_min))],
                          kategorie="SCHMALBANDIGER_DAUERTRAEGER",
                          kennzahlen={"linien": [kennzahl(x) for x in xs], "anzahl": len(xs), "baender": baender,
                                      "kaemme": [v], "eigenstaendig": False,
                                      "bereiche": [{"von_mhz": kennzahl(x)["von_mhz"], "bis_mhz": kennzahl(x)["bis_mhz"]} for x in xs]},
                          gliederung=[mm.punkt(satz + ":", *je_band), mm.punkt(folge)])

    def sammelmerkmal(xs: list[dict], relevant: bool) -> mm.Merkmal:
        """Ein Merkmal für mehrere Linien (stärkste zuerst): in Amateurfunkbändern (relevant) oder außerhalb."""
        staerkste = [kurz(x) for x in xs[:10]]
        von = min(t["von"] for x in xs for t in x["tage"])
        bis = max(t["bis"] for x in xs for t in x["tage"]) + dt.timedelta(minutes=k.raster_min)
        auff = [x for x in xs if any(e.auffaellig for e in x["liste"])]
        ohne = [x for x in xs if not x["liste"]]
        zul = len(xs) - len(auff) - len(ohne)
        if not liste:
            ergebnis, teile = "Nutzsignal oder Störer, Gegenprobe mit Frequenzlisten", []
        else:
            def frequenzen(ys):
                return ", ".join(z(y["f_hz"] / 1e3, 1) for y in ys[:10]) + (" …" if len(ys) > 10 else "")
            teile = ([f"{zul} zulässiger Nutzung zugeordnet"] if zul else []) \
                + ([f"{len(auff)} auffällig ({frequenzen(auff)} kHz)"] if auff else []) \
                + ([f"{len(ohne)} ohne Eintrag ({frequenzen(ohne)} kHz)"] if ohne else [])
            ergebnis = "Frequenzliste: " + ", ".join(teile) \
                + (" – Nutzsignal oder Störer" if auff or ohne else " – nach Frequenzliste Nutzsignale")
        if relevant:
            baender = sorted({x["im_band"] for x in xs}, key=lambda b: k.cfg["bands_khz"][b][0])
            wo = f"{len(xs)} weitere Dauerträger in Amateurfunkbändern ({', '.join(baender)})"
        else:
            wo = f"{len(xs)} Dauerträger außerhalb der Amateurfunk- und Rundfunkbänder"
        # outside the amateur bands (0.5.0): only the number of lines that belong to a comb
        verweise = [] if relevant else [verweis(c, sum(x["kamm"] is c for x in xs)) for c in kaemme if any(x["kamm"] is c for x in xs)]
        davon = [f"{v['linien']} davon auf dem Kamm mit {mm.kamm_abstand(v)}" for v in verweise]
        text = f"{wo}, die stärksten: {', '.join(staerkste)}{' …' if len(xs) > 10 else ''} – {ergebnis}" \
            + "".join("; " + d for d in davon) + ("" if relevant else "; nicht relevant")
        gliederung = [mm.punkt(wo + ("" if relevant else ", nicht relevant")),
                      mm.punkt("die stärksten:", *staerkste, *(["…"] if len(xs) > 10 else [])),
                      mm.punkt("Frequenzliste:" if teile else ergebnis, *teile), *(mm.punkt(d) for d in davon)]
        return mm.Merkmal("Schmalbandige Dauerträger", "info", text, [(von, bis)], kategorie="SCHMALBANDIGER_DAUERTRAEGER",
                          kennzahlen={"linien": [kennzahl(x) for x in xs], "anzahl": len(xs), "relevant": relevant,
                                      **({"baender": baender} if relevant else {}), **({"kaemme": verweise} if verweise else {}),
                                      "frequenzliste": {"geprueft": bool(liste), "zulaessig": zul, "auffaellig": len(auff),
                                                        "ohne_eintrag": len(ohne)},
                                      "bereiche": [{"von_mhz": kennzahl(x)["von_mhz"], "bis_mhz": kennzahl(x)["bis_mhz"]}
                                                   for x in xs[:10]]},
                          gliederung=gliederung)

    def nutzsignal(x) -> bool:
        """Zulässige Nutzung laut Frequenzliste (kein auffälliger Eintrag): kein Störer (0.4.0)."""
        e = _haupt(x["liste"])
        return e is not None and not e.auffaellig

    def einzelmerkmal(name: str, x: dict, relevant: bool = True) -> mm.Merkmal:
        zusatz = "" if relevant else "; Nutzsignal, nicht relevant"
        return mm.Merkmal("Schmalbandiger Dauerträger", "info",
                          f"{name}: Dauerträger auf {z(x['f_hz'] / 1e3, 2)} kHz, {z(x['hub_db'])} dB über dem Rauschboden, "
                          f"in {round(x['anteil'] * 100)} % der Messungen – {einordnung(x)}{zusatz}",
                          spans(x), kategorie="SCHMALBANDIGER_DAUERTRAEGER",
                          kennzahlen={"band": name, **kennzahl(x), **({} if relevant else {"relevant": False})},
                          gliederung=[mm.punkt(f"{name}: {z(x['f_hz'] / 1e3, 2)} kHz"),
                                      mm.punkt(f"{z(x['hub_db'])} dB über dem Rauschboden, in {round(x['anteil'] * 100)} % der Messungen"),
                                      mm.punkt(einordnung(x) + zusatz)])

    out, rest, auf_kamm = [], [], []
    for name, (lo, hi) in k.cfg.get("bands_khz", {}).items():
        im_band = sorted((x for x in linien if lo <= x["f_hz"] / 1e3 <= hi), key=lambda x: -x["hub_db"])
        auf_kamm += [dict(x, im_band=name) for x in im_band if x["kamm"] and not nutzsignal(x)]
        kandidaten = [x for x in im_band if not x["kamm"] and not nutzsignal(x)]
        for x in kandidaten[:p["max_per_band"]]:
            out.append(einzelmerkmal(name, x))
        out += [einzelmerkmal(name, x, relevant=False) for x in im_band if nutzsignal(x)]
        rest += [dict(x, im_band=name) for x in kandidaten[p["max_per_band"]:]]
        linien = [x for x in linien if not lo <= x["f_hz"] / 1e3 <= hi]
    for c in kaemme:
        if gruppe := [x for x in auf_kamm if x["kamm"] is c]:
            out.append(kammmerkmal(c, gruppe))
    # Sammelmerkmale: übrige Linien in Amateurfunkbändern (über max_per_band) und, ab 0.3.0 getrennt davon, Linien
    # außerhalb der Amateurfunkbänder (Kennzahl relevant = False, wie beim Helfer raster: kein Störer, kein Störbild)
    for gruppe, relevant in ((rest, True), (linien, False)):
        if gruppe:
            out.append(sammelmerkmal(sorted(gruppe, key=lambda x: -x["hub_db"]), relevant))
    return out
