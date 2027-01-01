"""Runde vorbereiten: Helfer über alle Einsätze laufen lassen und die Fälle ordnen und mit der letzten Runde vergleichen."""
from __future__ import annotations
import datetime as dt, re, sys, time
from argparse import Namespace
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from .. import GRUNDLAGEN_VERSION, __version__
from ..helfer import alle
from ..konfig import WURZEL
from ..merkmale import Merkmal
from ..zeitreihen import vereinigen
from .speicher import Speicher, merkmal_aus, merkmal_json

GLEICH, AEHNLICH = 0.9, 0.2                     # shared part of both time and frequency: same case / case that changed
_ZIP = re.compile(r"^(\d+)_(\d{4}-\d\d-\d\d)\.zip$")


def messtage(ordner: Path) -> dict[int, list[dt.date]]:
    """Station -> days with a day file."""
    out = defaultdict(list)
    for p in sorted(Path(ordner).iterdir()):
        if m := _ZIP.match(p.name):
            out[int(m[1])].append(dt.date.fromisoformat(m[2]))
    return dict(out)


def geraetebuecher(ordner: Path) -> dict[int, Path]:
    """Station -> latest complete equipment log (export of the app) in the folder. One without any deployment does not count: after
    the device moved to another person, the app no longer lists the earlier ones."""
    from ..quellen.geraetebuch import lese_geraetebuch
    neueste = {}
    for p in Path(ordner).glob("enams-full_*.json"):
        try:
            buch = lese_geraetebuch(str(p))
        except ValueError:
            continue                                            # export of an early version of the app, no longer readable
        station, stand = buch["station"]["id"], buch["quelle"]["erstellt_utc"]
        if station is not None and buch["einsaetze"] and (station not in neueste or stand > neueste[station][0]):
            neueste[station] = (stand, p)
    return {station: p for station, (_, p) in neueste.items()}


def einsaetze(ordner: Path, buecher: dict[int, Path], ersatz: str) -> list[dict]:
    """One source per deployment: station, location, days, equipment log. Days that belong to no deployment form sources of their own,
    with the default location (ersatz) like in the report."""
    from ..bericht.kontext import abschnitte
    from ..quellen.geraetebuch import lese_geraetebuch
    out = []
    for station, tage in messtage(ordner).items():
        buch = lese_geraetebuch(str(buecher[station])) if station in buecher else None
        for x in abschnitte(buch, tage):
            e = x["einsatz"]
            nummer = str(buch["einsaetze"].index(e) + 1) if e else None
            out.append({"station": station, "standort": (e or {}).get("standort") or f"ohne Einsatz, Ersatzstandort {ersatz}",
                        "von": x["tage"][0].isoformat(), "bis": x["tage"][-1].isoformat(), "einsatz": nummer,
                        "geraetebuch": str(buecher[station]) if e else None})
    return out


def laufe(helfer: list[str], quelle: dict, ordner: str, optionen: dict, cfg: dict) -> dict:
    """Run helpers over one deployment, with the same inputs as their command line. Loading takes longest, so it happens once for all.
    Under helfer: findings and everything not checked or rejected, by helper."""
    from ..bericht.kennzahlen import ermittle_merkmale
    from ..helfer.__main__ import baue_kontext
    from ..wissen import lade_katalog
    t0 = time.monotonic()
    a = Namespace(helfer="", tageszips=Path(ordner), von=quelle["von"], bis=quelle["bis"], station=quelle["station"], bereich=[],
                  einsatz=quelle["einsatz"], geraetebuch=Path(quelle["geraetebuch"]) if quelle["geraetebuch"] else None,
                  protokoll=None, wetter_datei=None, gewitter_datei=None, wetter_abrufen=False, gegen_datenbank=False)
    vars(a).update(optionen)
    k = baue_kontext(a, cfg)
    katalog, je_helfer = lade_katalog(WURZEL / cfg["knowledge"]["catalog"]), {}
    for name in helfer:
        merkmale, eigene = ermittle_merkmale(katalog, k, name), alle()[name].kategorien
        je_helfer[name] = {"merkmale": [merkmal_json(f) for f in merkmale],
                           "nicht_geprueft": {s: g for s, g in k.nicht_geprueft.items() if s in eigene},
                           "verworfen": {s: x for s, x in k.verworfen.items() if s in eigene}}
    return {**quelle, "raster_min": k.raster_min, "tage": len(k.tage), "messungen": len(k.vorhanden), "ausfall": k.ausfall,
            "helfer": je_helfer, "dauer_s": round(time.monotonic() - t0)}


# ---------- Order and comparison ----------

def _dauer_h(f: dict) -> float:
    return sum((dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds() for a, b in f["spans"]) / 3600


def verteilt(n: int) -> list[int]:
    """Order of 0 … n−1 in which every beginning covers the whole range: first and last, then the middle, then the quarters."""
    if n < 3:
        return list(range(n))
    out, teile = [0, n - 1], [(0, n - 1)]
    while teile:
        a, b = teile.pop(0)
        if b - a > 1:
            m = (a + b) // 2
            out.append(m)
            teile += [(a, m), (m, b)]
    return out


def ordne(faelle: list[dict]) -> list[dict]:
    """Cases in the order of their rank: any first 20 contain every deployment and category, short and long cases."""
    gruppen = defaultdict(list)
    for f in faelle:
        gruppen[f["quelle"], f["merkmal"]["kategorie"]].append(f)
    reihen = []
    for schluessel in sorted(gruppen):
        g = sorted(gruppen[schluessel], key=lambda f: -_dauer_h(f["merkmal"]))
        reihen.append([g[i] for i in verteilt(len(g))])
    return [r[i] for i in range(max(map(len, reihen), default=0)) for r in reihen if i < len(r)]


def _anteil(a: list[tuple], b: list[tuple]) -> float:
    """Shared part of two lists of ranges: intersection / union."""
    a, b = vereinigen(a), vereinigen(b)
    laenge = lambda x: sum(((hi - lo) for lo, hi in x), type(x[0][1] - x[0][0])(0))  # noqa: E731
    schnitt = [(max(p, r), min(q, s)) for p, q in a for r, s in b if max(p, r) < min(q, s)]
    return laenge(schnitt) / laenge(vereinigen(a + b)) if schnitt else 0.0


def uebereinstimmung(a: Merkmal, b: Merkmal) -> float:
    """How much of the time and frequency ranges two findings share (the smaller of both parts); 0 for different categories."""
    if a.kategorie != b.kategorie or not a.spans or not b.spans:
        return 0.0
    fa, fb = a.frequenzbereiche(), b.frequenzbereiche()
    if (fa is None) != (fb is None):
        return 0.0
    zeit = _anteil(a.spans, b.spans)
    return zeit if fa is None else min(zeit, _anteil([(lo, hi + 1e-3) for lo, hi in fa], [(lo, hi + 1e-3) for lo, hi in fb]))


def vergleiche(neu: list[dict], alt: list[dict]) -> None:
    """Mark each new case: gleich, geaendert or neu, with its predecessor. Each old case has at most one successor."""
    a, b = [merkmal_aus(f["merkmal"]) for f in neu], [merkmal_aus(f["merkmal"]) for f in alt]
    paare = sorted(((u, i, j) for i, x in enumerate(a) for j, y in enumerate(b)
                    if neu[i]["station"] == alt[j]["station"] and (u := uebereinstimmung(x, y)) >= AEHNLICH), key=lambda p: (-p[0], *p[1:]))
    for f in neu:
        f.update(vergleich="neu", vorgaenger=None)
    vergeben = set()
    for u, i, j in paare:
        if neu[i]["vorgaenger"] is None and j not in vergeben:
            neu[i].update(vergleich="gleich" if u >= GLEICH else "geaendert", vorgaenger=alt[j]["id"])
            vergeben.add(j)


def bereite_vor(helfer: list[str], ordner: Path, buecher: Path | None, cfg: dict, speicher: Speicher, optionen: dict | None = None,
                melde=lambda text: print(text, file=sys.stderr, flush=True), prozesse: int = 4) -> dict[str, int]:
    """Run helpers over all deployments and store the result of each as a new round. Returns helper -> id of the round."""
    quellen = einsaetze(ordner, geraetebuecher(buecher) if buecher else {}, cfg["default_location"]["name"])
    if not quellen:
        raise ValueError(f"Keine Tagesdateien in {ordner}")
    melde("Einsätze: " + ", ".join(f"{q['standort']} ({q['station']}, {q['von']} bis {q['bis']})" for q in quellen))
    aufgaben = [(helfer, q, str(ordner), optionen or {}, cfg) for q in quellen]
    if prozesse > 1 and len(quellen) > 1:
        with ProcessPoolExecutor(min(prozesse, len(quellen)), mp_context=get_context("spawn")) as pool:
            ergebnisse = [x.result() for x in [pool.submit(laufe, *a) for a in aufgaben]]
    else:
        ergebnisse = [laufe(*a) for a in aufgaben]
    for e in ergebnisse:
        melde(f"{e['standort']} ({e['station']}): {e['tage']} Tage, {e['dauer_s']} s")
    je_helfer, runden = [e.pop("helfer") for e in ergebnisse], {}
    for name in helfer:
        faelle = [{"quelle": i, "station": e["station"], "merkmal": m}
                  for i, e in enumerate(ergebnisse) for m in je_helfer[i][name]["merkmale"]]
        alt = speicher.runden(name)
        vergleiche(faelle, speicher.faelle(alt[0]["id"]) if alt else [])
        angaben = [{**e, **{s: x[name][s] for s in ("nicht_geprueft", "verworfen")}} for e, x in zip(ergebnisse, je_helfer)]
        runden[name] = speicher.neue_runde(name, alle()[name].version, __version__, GRUNDLAGEN_VERSION, angaben,
                                           {s: cfg[s] for s in ("findings", "dcf77", name) if s in cfg}, ordne(faelle))
    return runden


def verschwunden(speicher: Speicher, runden: list[dict]) -> list[dict]:
    """Cases of the previous round that have no successor in the latest one: gone false alarms are good, gone interferers are not."""
    if len(runden) < 2:
        return []
    noch_da = {f["vorgaenger"] for f in speicher.faelle(runden[0]["id"])}
    return [f for f in speicher.faelle(runden[1]["id"]) if f["id"] not in noch_da]
