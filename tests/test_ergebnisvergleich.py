"""Comparison of all results with a stored reference run (Architektur 7i).

The other tests check selected properties; this one shows every finding, key figure and interference pattern that a change
of the code alters. Two data sets, evaluated like every report (enams.bericht.erzeugen.analysiere):
- kw48: station 332, 2026-11-23 to 2026-11-29, all bands of the report (needs the test data),
- muster: ten synthetic days with one pattern per band, for the categories that do not occur in KW 48.

Reference: tests/referenz/<name>.json (versioned). It records the present state, not what is right. After an intended change
"make referenz" (pytest --update-reference) rewrites it; its diff then shows in the commit which results have changed.
"""
import datetime as dt, json, math, os, re
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import numpy as np
import pandas as pd
import pytest
from conftest import KW48, TESTDATEN, WURZEL, ohne_kanalraster
from test_bloecke import anheben, spektren as volle_spektren
from test_muster import BERLIN, BIN, STANDORT, UTC, _band, _uebersicht, _zeiten
from enams import merkmale as mm
from enams.bericht import daten as daten_mod
from enams.bericht.erzeugen import analysiere
from enams.bericht.kontext import aus_daten
from enams.protokoll import Eingriff
from enams.quellen.wetter import parse_brightsky
from enams.referenz import sonnenhoehe
from enams.tagesauszug import rauschzellen, tagesbloecke
from enams.wissen import lade_katalog

REFERENZ = WURZEL / "tests" / "referenz"
NUMMERN = {"nr", "merkmal", "merkmale", "gleichzeitig", "doppelmeldung_zu", "doppelt_gemeldet"}   # fields with numbers of findings
FEHLT = object()                                                    # stands for a value that exists on one side only


# ---------- data sets ----------

def kw48(cfg):
    """Without weather, interventions and cross-check with the device database; muster covers those."""
    return analysiere(aus_daten(daten_mod.lade(TESTDATEN, KW48, cfg, cfg["report"]["bands"], 332), cfg, STANDORT))


def muster(cfg):
    """Friday to Sunday of the following week, station 999. Some patterns lie on purpose where results change easily: across
    midnight, at an uncertain switching time, in short showers (one ends together with the last switching). Without the known channel
    grids: they cost time and occur in KW 48."""
    tage = daten_mod.tage_im_zeitraum(dt.date(2026, 11, 20), dt.date(2026, 11, 29))
    zeiten = _zeiten(tage[0], len(tage))
    ort = [t.astimezone(BERLIN) for t in zeiten]
    i = np.arange(len(zeiten))
    stunde, tag, n = i // 6, i // 144, 24 * len(tage)
    zufall = np.random.default_rng(48)

    # weather as delivered by Bright Sky: rain and sunshine belong to the hour before the time stamp
    sonnig, regen = zufall.uniform(0.1, 1.0, len(tage)), np.arange(n) % 29 < 3
    feuchte = 80 + 10 * np.convolve(zufall.normal(0, 1, n + 4), np.ones(5) / 5, "valid")
    stunden = [{"timestamp": zeiten[6 * h].isoformat(), "relative_humidity": feuchte[h], "precipitation": float(regen[h - 1]),
                "sunshine": 60 * sonnig[h // 24] * (7 < h % 24 <= 15), "cloud_cover": 50, "wind_speed": 10} for h in range(n)]
    wetter = parse_brightsky(json.dumps({"weather": stunden}).encode(), tage[0], tage[-1])

    sonne = np.array([sonnenhoehe(t, STANDORT["lat"], STANDORT["lon"]) for t in zeiten])
    schalten = 5 * 144 + np.array([60, 84, 144, 168])               # device on 10 m: 10:00 on, 14:00 off, 00:00 on, 04:00 off
    pegel = {"160 m": 5 * np.array([o.weekday() < 5 and 7 <= o.hour < 17 for o in ort]),      # working hours
             "80 m": 30 * sonnig[tag] * np.sin(np.radians(sonne)).clip(0),                    # photovoltaics
             "60 m": 6 * (sonne < -2),                                                        # lighting at night
             "40 m": 6 * np.array([o.hour in (18, 19, 23, 0, 1) for o in ort]),               # timer, twice a day
             "30 m": zufall.normal(0, 3, i.size) * (tag == 4),                                # scatter on one day
             "20 m": 5 * (stunde >= 60), "17 m": 5 * (stunde < 150),                          # rising and falling step
             "15 m": (feuchte[stunde] - 80) / 2, "12 m": 5 * regen[stunde],                   # weather: no helper reports it
             "10 m": 6 * (np.searchsorted(schalten + [1, 0, 0, 0], i, "right") % 2)}          # first time logged 10 min too early
    baender = daten_mod.band_bereiche(cfg, list(pegel))
    spektren = [_band(zeiten, 10 + p, seed, lo) for seed, (p, (lo, _)) in enumerate(zip(pegel.values(), baender.values()))]
    # noise beside the bands: only the device and the two steps, otherwise the helper aenderung reports all other patterns as well
    daneben = {(round(s[0].frequenzen_hz[0]), round(s[0].frequenzen_hz[-1])): np.tile(p * (b in ("20 m", "17 m", "10 m")), (2, 1))
               for s, (b, p) in zip(spektren, pegel.items())}
    # whole range: falls to high frequencies, one impulse, the device on 10 m and beside it
    geraet = dict(zip(zeiten, pegel["10 m"]))
    uebersicht = _uebersicht(zeiten, lambda f, t: 13 - 10 * np.log10(f / 1.5e6) + 8 * (t == zeiten[200]) + geraet[t] * (f > 27.5e6))

    # full spectrum around two bands: a distant emission on 15 m, a hump of the noise floor on 12 m that is off for three hours
    def fern(f, w, t):
        anheben(w, f, t, 20978, 21006, 20, zeiten[3 * 144 + 60], zeiten[3 * 144 + 80])

    def buckel(f, w, t):
        anheben(w, f, t, 24880, 24930, 3, zeiten[0], zeiten[7 * 144 + 60])
        anheben(w, f, t, 24880, 24930, 3, zeiten[7 * 144 + 78], zeiten[-1])
    breit = {b: volle_spektren((spektren[n][0].frequenzen_hz[0], spektren[n][0].frequenzen_hz[-1]), tage, inhalt, bin_hz=BIN)
             for b, n, inhalt in (("15 m", 7, fern), ("12 m", 8, buckel))}
    bloecke, zellen = {}, {}
    for t, *je_band in zip(tage, *breit.values()):
        grenzen = [(sp.frequenzen_hz[0], sp.frequenzen_hz[-1]) for sp in (spektren[7][0], spektren[8][0])]
        bloecke[t] = [x for sp, g in zip(je_band, grenzen) for x in tagesbloecke(sp, [g], cfg)]
        zellen[t] = {"zeiten": je_band[0].zeiten_utc, "bereiche": {
            b: x for sp, g in zip(je_band, grenzen) for b, x in rauschzellen(sp, [g])["bereiche"].items()}}

    d = daten_mod.Berichtsdaten(
        station=999, tage=tage, bloecke=bloecke, zellen=zellen, zips={}, baender=baender, raster_min=10,
        vorhanden=set(zeiten[:-1]), abgerufen={tage[-1]: zeiten[-2] + dt.timedelta(minutes=2)},      # retrieved at 23:42 on the last day
        rms={t: replace(s[0], frequenzen_hz=np.concatenate([x.frequenzen_hz for x in s]),
                        werte_dbuvm=np.vstack([x.werte_dbuvm for x in s])) for t, s in zip(tage, zip(*spektren))},
        dcf=pd.DataFrame({"zeit": zeiten, "traeger": np.where(stunde == 52, 20.0, 60.0),      # transmitter off for one hour
                          "rauschen": 15.0, "l152": 60.0, "l275": 60.0, "l915": 60.0}),
        uebersicht=dict(zip(tage, uebersicht)), nachbarn={tage[0]: {"zeiten": zeiten, "bereiche": daneben}},
        eingriffe=[Eingriff(999, zeiten[x], art, "Testgerät", buchstabe=f"a{nr}", unsicherheit_min=10 if nr == "₁" else None)
                   for x, art, nr in zip(schalten, ("eingeschaltet", "ausgeschaltet") * 2, "₁₂₃₄")],
        zeitversatz=[{"messzeit_utc": t, "versatz_mstart_min": 60 if t < zeiten[1000] else 0} for t in zeiten],
        kalibrier_paare=[(tage[8], np.zeros((3, 2)), np.full((3, 2), 0.5))])
    return analysiere(aus_daten(d, cfg, STANDORT, ist_default=True, wetter=wetter))


# ---------- results as JSON ----------

def _namen(merkmale) -> dict[int, str]:
    """Number -> category, beginning and frequency range. The number itself would shift with every additional finding."""
    out = {}
    for f in merkmale:
        name, mhz = f"{f.kategorie} {min(a for a, _ in f.spans):%Y-%m-%d %H:%M}", f.frequenzbereiche()
        if mhz:
            name += f" {min(a for a, _ in mhz):.3f}–{max(b for _, b in mhz):.3f} MHz".replace(".", ",")
        gleiche = sum(re.sub(r" \(\d+\)$", "", x) == name for x in out.values())
        out[f.nr] = f"{name} ({gleiche + 1})" if gleiche else name
    return out


def _einfach(x, namen, feld=""):
    """JSON values only: names instead of numbers of findings, time ranges as text, floats with 7 significant digits."""
    if isinstance(x, dict):
        return {str(k): _einfach(v, namen, k) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        if len(x) == 2 and all(isinstance(t, dt.datetime) for t in x):
            a, b = x
            return f"{a:%Y-%m-%d %H:%M}–{b:{'%H:%M' if a.date() == b.date() else '%Y-%m-%d %H:%M'}}"
        return [_einfach(y, namen, feld) for y in x]
    if feld in NUMMERN:
        return namen[x]
    if isinstance(x, str):                                          # key figures name the findings to which the text refers
        return re.sub(r" \(Merkmal \d+\)|(?<=derselbe Störer wie )Merkmale? \d+(, \d+)* ", "", x)
    x = x.item() if hasattr(x, "item") else x
    return x if not isinstance(x, float) else None if math.isnan(x) else float(f"{x:.7g}")


def ergebnis(an) -> dict:
    """Everything analysiere determines, findings and patterns by name instead of number and letter. All fields of a finding
    except the version of the helper; those that change most come first, next to the name."""
    namen = _namen(an.merkmale)
    merkmale = {namen[f.nr]: {"text": f.text, "spans": f.spans, "kennzahlen": f.alle_kennzahlen(),
                              **{k: v for k, v in vars(f).items() if k not in ("nr", "kategorie", "helfer_version", "kennzahlen", *mm.FESTE_FELDER)}}
                for f in an.merkmale}
    stoerbilder = {namen[s.merkmale[0].nr]: {k: v for k, v in s.kennzahlen.items() if k != "farbe"} for s in an.stoerbilder}
    umkehr = {f"{r.a.buchstabe}–{r.b.buchstabe}": {"belegt": r.belegt, "grund": r.grund, "bloecke": r.bloecke, "andere_tage": r.andere_tage}
              for r in an.umkehrtest}
    return _einfach({"kennzahlen": {**vars(an.kz), "baender": {b.band: vars(b) for b in an.kz.baender}},
                     "nicht_geprueft": an.nicht_geprueft, "verworfen": an.verworfen, "zeitbezug": an.zeitbezug,
                     "umkehrtest": umkehr,
                     "merkmale": dict(sorted(merkmale.items())), "stoerbilder": dict(sorted(stoerbilder.items()))}, namen)


def als_text(x, tiefe=3, einzug="\n") -> str:
    """JSON with one line per field of a finding: a diff shows the change next to the name of the finding."""
    if not (tiefe and x and isinstance(x, dict)):
        return json.dumps(x, ensure_ascii=False)
    innen = einzug + "  "
    zeilen = (f"{innen}{json.dumps(k, ensure_ascii=False)}: {als_text(v, tiefe - 1, innen)}" for k, v in x.items())
    return "{" + ",".join(zeilen) + einzug + "}"


# ---------- comparison ----------

def unterschiede(alt, neu, pfad=()) -> list[tuple]:
    """(path, old value, new value) for every difference."""
    if isinstance(alt, dict) and isinstance(neu, dict):
        return [u for k in {**alt, **neu} for u in unterschiede(alt.get(k, FEHLT), neu.get(k, FEHLT), (*pfad, k))]
    return [] if alt == neu else [(pfad, alt, neu)]


def wie_vorher(alt, neu):
    """neu, but parts with the same values keep the order of alt, so that a new reference differs only where values changed."""
    if alt == neu:
        return alt
    return {k: wie_vorher(alt.get(k), v) for k, v in neu.items()} if isinstance(alt, dict) and isinstance(neu, dict) else neu


def _alt_neu(alt, neu, breite=110) -> str:
    """Old → new; of lists only the elements that disappear or appear, of long texts only the part from the difference on."""
    def text(x):
        return "–" if x is FEHLT else x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)

    def teil(x, ab=0):
        return ("…" if ab else "") + x[ab:ab + breite] + ("…" if len(x) > ab + breite else "")
    if isinstance(alt, list) and isinstance(neu, list):
        weg, dazu = ([text(x) for x in a if x not in b] for a, b in ((alt, neu), (neu, alt)))
        return "; ".join(f"{wort} {teil(', '.join(x))}" for wort, x in (("entfällt", weg), ("neu", dazu)) if x) or "andere Reihenfolge"
    a, b = text(alt), text(neu)
    ab = max(0, len(os.path.commonprefix([a, b])) - 30)
    return f"{teil(a, ab)} → {teil(b, ab)}"


def lesbar(liste: list[tuple], hoechstens=80) -> str:
    """One line per finding or pattern, below it the values that differ."""
    zeilen = []
    for (kopf, *feld), alt, neu in liste:
        if kopf in ("merkmale", "stoerbilder"):
            kopf = f"{kopf}: {feld.pop(0)}"
        if not feld:
            zeilen.append(f"{kopf}  {'NEU' if alt is FEHLT else 'ENTFÄLLT'}")
            continue
        if kopf not in zeilen:
            zeilen.append(kopf)
        zeilen.append(f"    {'.'.join(feld)}: {_alt_neu(alt, neu)}")
    mehr = len(zeilen) - hoechstens
    return "\n".join(zeilen[:hoechstens] + ([f"… und {mehr} weitere Zeilen"] if mehr > 0 else []))


# ---------- tests ----------

@pytest.mark.parametrize("name", [pytest.param("kw48", marks=pytest.mark.testdaten), "muster"])
def test_ergebnisse_wie_referenz(name, cfg, request, capsys, tmp_path):
    datei = REFERENZ / f"{name}.json"
    satz = kw48(deepcopy(cfg)) if name == "kw48" else muster(ohne_kanalraster(cfg, tmp_path))
    neu = json.loads(als_text(ergebnis(satz)))
    alt = json.loads(datei.read_text(encoding="utf-8")) if datei.exists() else dict.fromkeys(neu, {})
    liste, ort = unterschiede(alt, neu), datei.relative_to(WURZEL)
    if request.config.getoption("--update-reference"):
        REFERENZ.mkdir(exist_ok=True)
        datei.write_text(als_text(wie_vorher(alt, neu)) + "\n", encoding="utf-8")
        with capsys.disabled():
            print(f"\n{ort} geschrieben, " + (f"geändert:\n{lesbar(liste)}" if liste else "Ergebnisse unverändert"))
    elif liste:
        pytest.fail(f"Ergebnisse weichen von {ort} ab (Referenz → jetzt):\n{lesbar(liste)}\n"
                    "Beabsichtigt? „make referenz“ schreibt die Referenz neu; sie gehört in denselben Commit.", pytrace=False)


def test_referenz_enthaelt_alle_umgesetzten_kategorien(cfg):
    """A category without a finding could change unnoticed: a new one needs a pattern in muster, unless it occurs in KW 48."""
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    vorhanden = {name.split()[0] for d in REFERENZ.glob("*.json") for name in json.loads(d.read_text(encoding="utf-8"))["merkmale"]}
    assert {k for k, v in katalog.items() if v.status == "umgesetzt"} - vorhanden == set()


def test_vergleich_nennt_nur_echte_aenderungen():
    """A new finding shifts the numbers of all later ones; that alone is no difference. The last finding refers to the one before,
    as a second report does."""
    def lauf(*hub):                                                 # one finding per hour, None = none; the last forms a pattern
        t = [dt.datetime(2026, 11, 23, h, tzinfo=UTC) for h in range(len(hub) + 1)]
        f = mm.nummerieren([mm.Merkmal("Test", "info", f"{db} dB", [(t[h], t[h + 1])], kategorie="TEST", kennzahlen={"hub_db": db})
                            for h, db in enumerate(hub) if db is not None])
        f[-1].text += f"; Doppelmeldung: vermutlich derselbe Störer wie Merkmal {f[-2].nr} (Test)"
        f[-1].doppelmeldung_zu = [f[-2].nr]
        sb = SimpleNamespace(merkmale=f[-1:], kennzahlen={"merkmale": [f[-1].nr], "doppelt_gemeldet": [f[-1].nr]})
        return ergebnis(SimpleNamespace(merkmale=f, kz=SimpleNamespace(stoerer=len(f), baender=[]), nicht_geprueft={}, verworfen={}, zeitbezug={},
                                        umkehrtest=[], stoerbilder=[sb]))
    alt = lauf(None, 5.0, 6.0, None, 8.0)
    assert unterschiede(alt, lauf(None, 5.0, 6.0, None, 8.0)) == []
    assert alt["merkmale"]["TEST 2026-11-23 04:00"].items() >= {
        "text": "8.0 dB; Doppelmeldung: vermutlich derselbe Störer wie (Test)",
        "kennzahlen": {"hub_db": 8.0, "doppelmeldung_zu": ["TEST 2026-11-23 02:00"]}}.items()
    assert lesbar(unterschiede(alt, lauf(4.0, 5.0, 6.5, None, 8.0))).splitlines() == [
        "kennzahlen", "    stoerer: 3 → 4",
        "merkmale: TEST 2026-11-23 02:00", "    text: 6.0 dB → 6.5 dB", "    kennzahlen.hub_db: 6.0 → 6.5",
        "merkmale: TEST 2026-11-23 00:00  NEU"]
    assert "merkmale: TEST 2026-11-23 01:00  ENTFÄLLT" in lesbar(unterschiede(alt, lauf(None, None, 6.0, None, 8.0)))
