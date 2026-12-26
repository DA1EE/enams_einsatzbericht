"""Prüfansicht als HTML-Seite: je Merkmal Kopf, Zeitleiste und Prüfbilder (SVG, eingebettet), dazu ein JSON mit
Auswahl, Parametern, Datenstand und Versionen, damit sich ein Prüflauf nachvollziehen lässt."""
from __future__ import annotations
import base64, datetime as dt, json, sys
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from .. import __version__
from ..merkmale import Merkmal, anzeigebereiche
from ..stoerbilder import schriftfarbe
from . import Messdaten, Protokoll, frequenzbereiche_hz, pruefe_eingaben, runden_khz, tage_der_fenster, zeitfenster
from .ansichten import ansicht, zeitparameter
from .diagramm import pruefbild, zeitleiste
from .urteile import bisherige

UTC = dt.timezone.utc
FARBE_OHNE_STOERBILD = "#757575"


def _uri(svg: bytes) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg).decode("ascii")


def _zeit(a: dt.datetime, b: dt.datetime) -> str:
    if b.date() == a.date():
        ende = f"{b:%H:%M}"
    elif b.time() == dt.time() and b.date() == a.date() + dt.timedelta(days=1):
        ende = "24:00"
    else:
        ende = f"{b:%d.%m. %H:%M}"
    return f"{a:%d.%m. %H:%M}–{ende}"


def zeitbereiche_text(spans: list, hoechstens: int = 6) -> str:
    teile = [_zeit(a, b) for a, b in spans[:hoechstens]]
    rest = len(spans) - hoechstens
    return ", ".join(teile) + (f" … und {rest} weitere (insgesamt {len(spans)})" if rest > 0 else "")


def frequenz_text(f: Merkmal) -> str:
    bereiche = frequenzbereiche_hz(f)
    if not bereiche:
        return "ohne Frequenzbezug"
    teile = [f"{runden_khz(lo)} – {runden_khz(hi)}" for lo, hi in bereiche[:4]]
    return ", ".join(teile) + (f" … ({len(bereiche)} Bereiche)" if len(bereiche) > 4 else "")


def _befehl(prot: Protokoll, nr: int) -> str:
    return (f"python -m enams.pruefansicht rate --protocol '{prot.pfad}' --finding {nr} "
            f"--rating confirmed|rejected|open [--issue time-too-short|time-too-long|freq-too-narrow|freq-too-wide|wrong-category] "
            f"--note '…'")


def _melde(text: str, still: bool):
    if not still:
        print(text, file=sys.stderr, flush=True)


def erzeuge(prot: Protokoll, auswahl: list[Merkmal], katalog: dict, daten: Messdaten, p: dict, ziel: Path, *,
            conn=None, auswahl_text: str = "", wissen_text: str = "", peak: bool = True, still: bool = False) -> dict:
    """Prüfansicht schreiben (ziel: .html; daneben .json). Rückgabe: das JSON-Protokoll des Prüflaufs."""
    grenzen = (prot.von_utc, prot.bis_utc)
    plan = []
    for f in auswahl:
        fenster_f, ohne_f = ansicht(f, p)
        fenster_t = zeitfenster(anzeigebereiche(f), zeitparameter(f, p), grenzen) if fenster_f else []
        plan.append((f, fenster_f, ohne_f, fenster_t))
    tage = set()
    for _, _, _, ft in plan:
        tage |= tage_der_fenster(ft)
    datenstand = pruefe_eingaben(prot, daten, tage)
    abweichend = [e for e in datenstand if e["status"] != "gleich"]
    for e in abweichend:
        _melde(f"Warnung: {e['datei']}: {e['status']} (gegenüber dem Protokoll)", still)

    andere_alle = [(f, frequenzbereiche_hz(f)) for f in prot.merkmale]
    eintraege, lauf = [], []
    # Merkmale nach erstem Ausschnitt abarbeiten: benachbarte Tage bleiben im Speicher
    for i, (f, fenster_f, ohne_f, fenster_t) in enumerate(sorted(plan, key=lambda x: x[3][0][0] if x[3] else grenzen[1]), 1):
        k = katalog.get(f.kategorie)
        titel = getattr(k, "titel", "") or f.typ or f.kategorie
        sb = prot.stoerbild_von.get(f.nr)
        farbe = prot.stoerbild_farbe.get(sb, "") if sb else ""
        farbe = farbe or getattr(k, "farbe", "") or FARBE_OHNE_STOERBILD
        hinweise, bilder = [], []
        if not fenster_f:
            hinweise.append("Ohne Frequenzbezug (z. B. Lücke oder Gerätefehler): keine Darstellung der Messdaten.")
        if ohne_f:
            hinweise.append(f"{ohne_f} weitere(r) Frequenzbereich(e) nicht gezeigt (höchstens {p['max_freq_groups']}).")
        alle_fenster = tage_der_fenster(fenster_t)
        ohne_grenze = {**zeitparameter(f, p), "max_windows": 10 ** 6}
        if fenster_t and len(zeitfenster(anzeigebereiche(f), ohne_grenze, grenzen)) > len(fenster_t):
            hinweise.append(f"Gezeigt sind {len(fenster_t)} gleichmäßig verteilte Ausschnitte (höchstens {p['max_windows']}); "
                            "alle Zeitbereiche zeigt die Zeitleiste.")
        fehlend = sorted(t for t in alle_fenster if not daten.zip(t).exists())
        if fehlend:
            hinweise.append("Tagesdatei fehlt: " + ", ".join(t.isoformat() for t in fehlend))
        _melde(f"[{i}/{len(plan)}] Merkmal {f.nr} {f.kategorie}: {len(fenster_t)} × {len(fenster_f)} Ausschnitt(e)", still)
        andere = [(str(g.nr), g.spans, b) for g, b in andere_alle if g.nr != f.nr and b]
        n = 0
        for t0, t1 in fenster_t:
            for fw in fenster_f:
                n += 1
                a = daten.ausschnitt(t0, t1, fw.lo_hz, fw.hi_hz, peak=peak)
                kopf = (f"Merkmal {f.nr} – {titel}{f' (Störbild {sb})' if sb else ''}, Station {prot.station}: "
                        f"{t0:%d.%m.%Y %H:%M} – {t1:%d.%m.%Y %H:%M} UTC, {runden_khz(fw.lo_hz)} – {runden_khz(fw.hi_hz)}")
                bilder.append({"nr": n, "titel": f"{t0:%d.%m. %H:%M} – {t1:%d.%m. %H:%M} UTC, "
                                                 f"{runden_khz(fw.lo_hz)} – {runden_khz(fw.hi_hz)}",
                               "uri": _uri(pruefbild(a, fw, f.spans, andere, kopf, int(p["max_bins"]), farbe))})
        bisher = bisherige(conn, prot.station, f)
        eintraege.append({
            "nr": f.nr, "titel": titel, "kategorie": f.kategorie, "schwere": f.schwere, "text": f.text,
            "helfer": f"{f.helfer} {f.helfer_version}".strip() or "–", "stoerbild": sb or "", "farbe": farbe,
            "schriftfarbe": schriftfarbe(farbe), "zeitbereiche": zeitbereiche_text(f.spans) or "–",
            "anzahl_zeitbereiche": len(f.spans), "frequenz": frequenz_text(f),
            "kennzahlen": json.dumps(f.kennzahlen, ensure_ascii=False, indent=1),
            "urteil": bisher["urteil"], "aehnlich": bisher["aehnlich"], "befehl": _befehl(prot, f.nr), "hinweise": hinweise,
            "zeitleiste": _uri(zeitleiste(prot.von_utc, prot.bis_utc, f.spans, fenster_t, farbe)) if f.spans else "",
            "bilder": bilder})
        lauf.append({"nr": f.nr, "kategorie": f.kategorie, "helfer": f.helfer, "helfer_version": f.helfer_version,
                     "stoerbild": sb, "urteil_bisher": (bisher["urteil"] or {}).get("bewertung"),
                     "abweichungen_bisher": (bisher["urteil"] or {}).get("abweichungen") or None,
                     "zeitfenster_utc": [[a.isoformat(), b.isoformat()] for a, b in fenster_t],
                     "frequenzfenster_hz": [[round(w.lo_hz, 1), round(w.hi_hz, 1)] for w in fenster_f]})
    eintraege.sort(key=lambda e: e["nr"])
    lauf.sort(key=lambda e: e["nr"])

    jetzt = dt.datetime.now(UTC)
    kopf = {"titel": f"Station {prot.station}, {prot.zeitraum[0]:%Y-%m-%d} bis {prot.zeitraum[1]:%Y-%m-%d}",
            "protokoll": prot.pfad.name, "bericht_id": prot.bericht_id, "version": prot.version,
            "programm_bericht": prot.programm or "–", "station": prot.station,
            "zeitraum": f"{prot.zeitraum[0]:%Y-%m-%d} bis {prot.zeitraum[1]:%Y-%m-%d}",
            "auswahl": f"{auswahl_text} – {len(auswahl)} Merkmal(e)", "wissen": wissen_text,
            "parameter": ", ".join(f"{k} = {v}" for k, v in sorted(p.items())),
            "erzeugt": f"{jetzt:%Y-%m-%d %H:%M} UTC", "programm": f"ENAMS-Auswertung {__version__}"}
    env = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True, undefined=StrictUndefined,
                      trim_blocks=True, lstrip_blocks=True)
    html = env.get_template("seite.html.j2").render(
        kopf=kopf, merkmale=eintraege, hinweise=[],
        datenstand={"abweichend": abweichend, "geprueft": sum(e["status"] == "gleich" for e in datenstand)})
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(html, encoding="utf-8")
    protokoll = {"programm": f"ENAMS-Auswertung {__version__}", "erzeugt_utc": jetzt.isoformat(),
                 "protokoll": str(prot.pfad), "bericht_id": prot.bericht_id, "version": prot.version,
                 "station": prot.station, "auswahl": auswahl_text, "parameter": p, "peak": peak,
                 "datenstand": datenstand, "merkmale": lauf}
    ziel.with_suffix(".json").write_text(json.dumps(protokoll, ensure_ascii=False, indent=1), encoding="utf-8")
    return protokoll
