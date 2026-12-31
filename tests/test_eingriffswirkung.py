"""Reversal test of an intervention (eingriffe 0.6.0): its effect on the noise floor is proven if far more frequency blocks change with
the switching and back with the counter-operation than at the same times on the other days. An effect is neither an interferer
nor part of an interference pattern."""
import copy, datetime as dt, html, json, re, statistics, zipfile
from collections import Counter
import numpy as np
import pandas as pd
import pytest
from enams.erkenner import Kontext
from enams.helfer import eingriffe
from enams.modell import Spektren
from enams.protokoll import Eingriff, erfasse, kennzeichnen, oeffne

UTC = dt.timezone.utc
MIN, TAG = dt.timedelta(minutes=1), dt.timedelta(days=1)
ZEITEN = [dt.datetime(2026, 11, 23, tzinfo=UTC) + 10 * i * MIN for i in range(5 * 144)]
F_HZ = 1.515e6 + 30e3 * np.arange(100)                                   # blocks of the overview, 1.5 to 4.5 MHz with the 80-m band
AUS, EIN = dt.datetime(2026, 11, 25, 12, tzinfo=UTC), dt.datetime(2026, 11, 25, 14, tzinfo=UTC)
EINZELN, ZU_WENIGE = "kein Gegenvorgang am selben Tag", "zu wenige Messungen davor, dazwischen oder danach"
KEIN_VERGLEICH = "weniger als 3 Vergleichstage"


def _e(zeit, art="ausgeschaltet", geraet="Netzteil", **kw):
    return Eingriff(999, zeit, art, geraet, **kw)


def _paar(aus=AUS, ein=EIN, geraet="Netzteil", **kw):
    return [_e(aus, geraet=geraet, **kw), _e(ein, "eingeschaltet", geraet, **kw)]


def _pegel(*aenderungen, zeiten=ZEITEN):
    """Noise floor per block and measurement: 10 dB(µV/m), changed by (first block, number of blocks, dB, from, to)."""
    werte = np.full((F_HZ.size, len(zeiten)), 10.0)
    for erster, anzahl, db, von, bis in aenderungen:
        werte[erster:erster + anzahl, [i for i, z in enumerate(zeiten) if von <= z < bis]] += db
    return werte


def _kontext(cfg, werte, *liste, zeiten=ZEITEN):
    """One overview per day as from the day files; the report has the 80-m band."""
    tage = sorted({z.date() for z in zeiten})
    je_tag = [[i for i, z in enumerate(zeiten) if z.date() == tag] for tag in tage]
    kennzeichnen(liste)
    return Kontext(cfg=cfg, tage=tage, raster_min=10, vorhanden=set(zeiten), eingriffe=list(liste),
                   uebersicht=[Spektren(999, "RMS", F_HZ, [zeiten[i] for i in ix], werte[:, ix], 305.2, "test") for ix in je_tag],
                   spektren=[Spektren(999, "RMS", np.array([3.5e6, 3.8e6]), [], np.zeros((2, 0)), 305.2, "test")])


# ---------- what is proven ----------

def test_umkehr_ist_nachgewiesen(cfg):
    """40 blocks fall by 5 dB with the switching and rise again, part of them in the 80-m band: one finding over both operations."""
    f, = eingriffe.pruefe(_kontext(cfg, _pegel((40, 40, -5, AUS, EIN)), *_paar()))
    assert f.spans == [(AUS, EIN)] and f.frequenzbereiche() == [(2.7, 3.9)]
    assert f.bereiche == [{"von_mhz": 2.7, "bis_mhz": 3.9, "bloecke": 40, "differenz_db": [-5.0, 5.0]}]
    assert f.kennzahlen == {"eingriff": "a₁", "gegenvorgang": "a₂", "bloecke": 40, "andere_tage_max": 0, "vergleichstage": 4,
                            "baender": [{"band": "80 m", "differenz_db": [-5.0, 5.0]}]}
    assert f.text == ("Eingriffe a₁ und a₂ (Netzteil ausgeschaltet und wieder eingeschaltet): Rauschpegel sinkt und steigt danach wieder, vor "
                      "allem 2,70–3,90 MHz (−5,0 und +5,0 dB), 80 m (−5,0 und +5,0 dB); 40 Blöcke zu 30 kHz mit Umkehr, an 4 anderen Tagen zur "
                      "selben Uhrzeit höchstens 0")


@pytest.mark.parametrize("aenderungen, bloecke, andere_tage, belegt", [
    ([(20, 15, -2.5, AUS, EIN)], 15, [0] * 4, True), ([(20, 14, -9, AUS, EIN)], 14, [0] * 4, False),
    ([(20, 40, -2.4, AUS, EIN)], 0, [0] * 4, False),                                                       # too small
    ([(20, 40, -5, AUS, ZEITEN[-1])], 0, [0] * 4, False), ([(20, 40, 5, AUS, EIN)], 0, [0] * 4, False),    # no reversal, wrong direction
    ([(20, 40, -5, AUS, EIN), (0, 20, -5, AUS - TAG, EIN - TAG)], 40, [0, 20, 0, 0], True),
    ([(20, 40, -5, AUS, EIN), (0, 21, -5, AUS + TAG, EIN + TAG)], 40, [0, 0, 21, 0], False)])              # often without the device
def test_wann_eine_umkehr_zaehlt(cfg, aenderungen, bloecke, andere_tage, belegt):
    """At least 15 blocks with 2.5 dB each, and twice as many as at the same times on any other day."""
    k = _kontext(cfg, _pegel(*aenderungen), *_paar())
    r, = eingriffe.umkehrtest(k)
    assert (r.bloecke, r.andere_tage, r.belegt, r.grund) == (bloecke, andere_tage, belegt, "")
    assert len(eingriffe.pruefe(k)) == belegt and not k.nicht_geprueft                       # tested, whatever the result


@pytest.mark.parametrize("hub, text", [(-5, "sinkt und steigt"), (5, "steigt und sinkt")])
def test_eintrag_mit_ende_und_unbekannter_richtung(cfg, hub, text):
    """An entry with an end is a pair of its own. Plugged in elsewhere: the level may fall or rise. A dot in the name stays a dot."""
    f, = eingriffe.pruefe(_kontext(cfg, _pegel((0, 40, hub, AUS, EIN)), _e(AUS, "umgesteckt", "Fa. Meier 2.0", ende_utc=EIN)))
    assert f.spans == [(AUS, EIN)] and f.kennzahlen["eingriff"] == f.kennzahlen["gegenvorgang"] == "a"
    assert f.text.startswith(f"Eingriff a (Fa. Meier 2.0 umgesteckt): Rauschpegel {text} danach wieder, vor allem 1,50–2,70 MHz")


def test_zwei_geraetenamen_ein_versuch(cfg):
    """One cable removed, another one plugged in (DR4W, 2026-12-27): the text names both."""
    f, = eingriffe.pruefe(_kontext(cfg, _pegel((20, 40, -5, AUS, EIN)), _e(AUS, geraet="ungeschirmtes Netzwerkkabel"),
                                   _e(EIN, "eingeschaltet", "geschirmtes Netzwerkkabel")))
    assert f.text.startswith("Eingriffe a und b (ungeschirmtes Netzwerkkabel ausgeschaltet, geschirmtes Netzwerkkabel eingeschaltet): ")


def test_frequenzbereiche_ueberbruecken_zwei_bloecke(cfg):
    """Up to two blocks without reversal in between, e.g. with a strong transmitter, do not divide a frequency range, three do."""
    werte = _pegel((20, 40, -5, AUS, EIN), (30, 2, 5, AUS, EIN), (50, 3, 5, AUS, EIN))
    f, = eingriffe.pruefe(_kontext(cfg, werte, *_paar()))
    assert [(x["von_mhz"], x["bis_mhz"], x["bloecke"]) for x in f.bereiche] == [(2.1, 3.0, 28), (3.09, 3.3, 7)]


# ---------- which measurements count ----------

def test_zeitunsicherheit_bleibt_frei(cfg):
    """Noted 12:00, switched at 12:20. If the uncertainty is noted, the measurements in between count on neither side."""
    werte = _pegel((20, 40, -5, AUS + 20 * MIN, EIN))
    ergebnis = [eingriffe.umkehrtest(_kontext(cfg, werte, _e(AUS, unsicherheit_min=u), _e(EIN, "eingeschaltet")))[0] for u in (None, 30)]
    assert [(r.bloecke, r.belegt) for r in ergebnis] == [(0, False), (40, True)]


def test_vergleichstage(cfg):
    """A day with another intervention at the same time is no comparison, and three comparisons are necessary."""
    werte, lampe = _pegel((20, 40, -5, AUS, EIN)), [_e(AUS - TAG, geraet="Lampe"), _e(EIN + TAG + 20 * MIN, geraet="Lampe")]
    for weitere, tage, grund in ((lampe[:0], 4, ""), (lampe[:1], 3, ""), (lampe, 0, KEIN_VERGLEICH)):
        r = {x.a.geraet: x for x in eingriffe.umkehrtest(_kontext(cfg, werte, *_paar(), *weitere))}["Netzteil"]
        assert (len(r.andere_tage), r.grund, r.belegt) == (tage, grund, not grund)


def test_gesperrte_messungen_fehlen(cfg):
    """Own radio operation is masked in the data. On another day that day drops out, on the day itself there is no result."""
    for tag, tage, grund in ((-TAG, 3, ""), (0 * TAG, 0, ZU_WENIGE)):
        werte = _pegel((20, 40, -5, AUS, EIN))
        werte[:, [i for i, z in enumerate(ZEITEN) if AUS + tag - 30 * MIN <= z < AUS + tag]] = np.nan
        r, = eingriffe.umkehrtest(_kontext(cfg, werte, *_paar()))
        assert (len(r.andere_tage), r.grund, r.belegt) == (tage, grund, not grund)


def test_nicht_geprueft(cfg):
    """No finding is only a result if at least one pair could be tested; otherwise the report names every reason once."""
    def grund(*liste, zeiten=ZEITEN):
        k = _kontext(cfg, _pegel(zeiten=zeiten), *liste, zeiten=zeiten)
        assert eingriffe.pruefe(k) == []
        return k.nicht_geprueft.get("EINGRIFF_WIRKUNG")
    kurz = [_e(EIN + 2 * MIN, geraet="Lampe"), _e(EIN + 9 * MIN, "eingeschaltet", "Lampe")]             # no measurement in between
    assert grund(_e(AUS), _e(EIN, geraet="Drucker")) == EINZELN and grund(_e(AUS), *kurz) == f"{EINZELN}; {ZU_WENIGE}"
    assert grund(*_paar(), zeiten=ZEITEN[:3 * 144]) == KEIN_VERGLEICH
    assert grund(_e(AUS), *kurz, *_paar(geraet="Drucker")) is None
    assert grund() == grund(*_paar(funkbetrieb=True)) == "keine Eingriffe außer eigenem Funkbetrieb protokolliert"


def test_nachgerechnet(cfg):
    """Every result, recalculated from the definition with plain loops: uncertain times, short and long pairs, an entry with an end, a
    gap, blocked measurements, pairs at the edge of the data, a device that is switched every morning. Only one has an effect."""
    zeiten = [z for z in ZEITEN if not AUS - 21 * 60 * MIN <= z < AUS - 19 * 60 * MIN]                  # 24.11. 15:00 to 17:00
    zufall = np.random.default_rng(5)
    werte = 10 + np.repeat(zufall.normal(0, 2, (10, len(zeiten))), 10, axis=0) + zufall.normal(0, 0.5, (100, len(zeiten)))
    werte[:, [i for i, z in enumerate(zeiten) if AUS + TAG <= z < AUS + TAG + 60 * MIN]] = np.nan
    werte += _pegel((30, 30, -8, AUS - 3 * 60 * MIN, EIN + 3 * 60 * MIN), zeiten=zeiten) - 10
    liste = [_e(ZEITEN[1]), _e(ZEITEN[9], "eingeschaltet"), *_paar(AUS + 7 * MIN, AUS + 28 * MIN, unsicherheit_min=3),
             *_paar(EIN - TAG, EIN - TAG + 60 * MIN, "Lampe", unsicherheit_min=10), *_paar(EIN, EIN + 45 * MIN, "Drucker"),
             _e(EIN + 6 * 60 * MIN, "umgesteckt", "Router", ende_utc=EIN + 9 * 60 * MIN), *_paar(ZEITEN[-9], ZEITEN[-2], "Radio"),
             *_paar(AUS - 3 * 60 * MIN, EIN + 3 * 60 * MIN, "Monitor", unsicherheit_min=20), *_paar(AUS, EIN, "Sender", funkbetrieb=True),
             *(e for x in range(3) for e in _paar(ZEITEN[36] + x * (TAG + 10 * MIN), ZEITEN[42] + x * (TAG + 10 * MIN), "Kaffeemaschine"))]
    k = _kontext(cfg, werte, *liste, zeiten=zeiten)
    da = [(z, werte[:, i].tolist()) for i, z in enumerate(zeiten) if werte[0, i] == werte[0, i]]
    paare = [(a, b) for a, b in zip(liste, liste[1:]) if a.geraet == b.geraet and a.art != b.art and a.beginn_utc.date() == b.beginn_utc.date()]
    paare = [(a, a.beginn_utc, b, b.beginn_utc) for a, b in paare] + [(e, e.beginn_utc, e, e.ende_utc) for e in liste if e.ende_utc]
    alle = [(e, t) for e in liste if not e.funkbetrieb for t in (e.beginn_utc, e.ende_utc) if t]

    def u(e):
        return (e.unsicherheit_min or 0) * MIN

    def aenderung(e, t, n):
        """Change of every block at an operation, None without enough measurements close to it."""
        davor, danach = [x for x in da if x[0] < t - u(e)][-n:], [x for x in da if x[0] >= t + u(e)][:n]
        if min(len(davor), len(danach)) < n or davor[0][0] < t - u(e) - n * 10 * MIN or danach[-1][0] > t + u(e) + n * 10 * MIN:
            return None
        return [statistics.median(w[i] for _, w in danach) - statistics.median(w[i] for _, w in davor) for i in range(F_HZ.size)]

    def anzahl(a, d1, d2):
        richtungen = {"ausgeschaltet": [-1], "eingeschaltet": [1]}.get(a.art, [-1, 1])
        return max(sum(r * x >= 2.5 and r * y <= -2.5 for x, y in zip(d1, d2)) for r in richtungen)

    erwartet = []
    for a, ta, b, tb in sorted((x for x in paare if not x[0].funkbetrieb), key=lambda x: x[1]):
        n = min(3, (sum(ta + u(a) <= z < tb - u(b) for z, _ in da) + 1) // 2)
        d = [aenderung(a, ta, n), aenderung(b, tb, n)] if n else [None]
        if None in d:
            erwartet.append((a.buchstabe, ZU_WENIGE, 0, [], False))
            continue
        andere = []
        for x in range(-5, 6):
            frei = all(abs(t + x * TAG - s) > n * 10 * MIN + u(e) + u(f) for e, t in ((a, ta), (b, tb)) for f, s in alle)
            v = [aenderung(a, ta + x * TAG, n), aenderung(b, tb + x * TAG, n)]
            if x and frei and None not in v:
                andere.append(anzahl(a, *v))
        bloecke = anzahl(a, *d)
        erwartet.append((a.buchstabe, KEIN_VERGLEICH, 0, [], False) if len(andere) < 3 else
                        (a.buchstabe, "", bloecke, andere, bloecke >= max(15, 2 * max(andere))))
    assert [(r.a.buchstabe, r.grund, r.bloecke, r.andere_tage, r.belegt) for r in eingriffe.umkehrtest(k)] == erwartet
    assert Counter(x[1] for x in erwartet) == {"": 4, ZU_WENIGE: 3, KEIN_VERGLEICH: 3} and [x[0] for x in erwartet if x[4]] == ["f₁"]


# ---------- report ----------

def _tagesdateien(ordner, tage, pegel):
    """Day files in the format of the device: window of DCF77 and 3.5 to 4.1 MHz (19 blocks) at the given level per measurement time."""
    zufall = np.random.default_rng(1)
    f = np.concatenate([lo + 305.173 * np.arange(n) for lo, n in ((70066.0, 49), (3.499e6, 1960))])
    for tag in tage:
        zeiten = [z for z in ZEITEN if z.date() == tag]
        werte = zufall.normal(10, 0.5, (f.size, len(zeiten)))
        werte[49:] += [pegel(z) for z in zeiten]
        werte[np.argmin(np.abs(f - 77.5e3))] = 60.0                       # DCF77
        tabelle = pd.DataFrame(werte, index=f, columns=[f"{z:%H:%M}" for z in zeiten])
        with zipfile.ZipFile(ordner / f"999_{tag}.zip", "w") as z:
            z.writestr(f"RSFS999_{tag}_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
            z.writestr(f"PSFS999_{tag}.csv", ";00:00\n")


def _text(teil):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", teil)).split())


def test_bericht_nennt_wirkung_als_hinweis_und_nicht_als_stoerer(tmp_path, monkeypatch, cfg, ohne_diagramme):
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    c = copy.deepcopy(cfg)
    c["language_model"]["enabled"], c["cache"]["directory"] = True, str(tmp_path / "cache")
    anfragen = []

    def anfrage(p, system, nutzer):
        anfragen.append((system, json.loads(nutzer.split("\n", 1)[1])))
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": [], "abschnitte": ["Median je Band"]}
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e] * 2}, "modell": "test"}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    tage = [z.date() for z in ZEITEN[:4 * 144:144]]
    _tagesdateien(tmp_path, tage, lambda z: -4 * (AUS <= z < EIN))
    conn = oeffne(tmp_path / "protokoll.sqlite")
    for e in (_e(AUS - 30 * 60 * MIN, geraet="Lampe"), *_paar(AUS - 18 * 60 * MIN, AUS - 17 * 60 * MIN, "Drucker"), *_paar(notiz="Versuch")):
        erfasse(conn, e)
    conn.close()
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tage[0], bis=tage[-1], ausgabe=tmp_path / "aus", cfg=c, baender=["80 m"],
                        protokoll=tmp_path / "protokoll.sqlite", rohdaten_zip=False, pdf=False))
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    wirkung, = [m for m in protokoll["merkmale"] if m["kategorie"] == "EINGRIFF_WIRKUNG"]
    nr = wirkung["nr"]
    assert wirkung["kennzahlen"]["baender"] == [{"band": "80 m", "differenz_db": [-4.0, 4.0]}]
    assert protokoll["eingriffe_umkehrtest"] == [
        {"eingriff": "a", "gegenvorgang": "a", "belegt": False, "grund": EINZELN},
        {"eingriff": "b₁", "gegenvorgang": "b₂", "belegt": False, "bloecke": 0, "andere_tage": [0, 0, 0]},
        {"eingriff": "c₁", "gegenvorgang": "c₂", "belegt": True, "bloecke": 19, "andere_tage": [0, 0, 0]}]

    # table 6.2, how to read it, and how often it is wrong
    bericht = re.sub(r' data-erklaerung="[^"]*"', "", e.dateien["html"].read_text(encoding="utf-8"))
    abschnitt = bericht.split('id="eingriffe"')[1].split('id="abschnitt-7"')[0]
    zeilen = [[_text(z) for z in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)] for r in re.findall(r"<tr>.*?</tr>", abschnitt, re.S)]
    zellen = {z[0]: z[-1] for z in zeilen if len(z) == 6}
    assert zellen["c₁"].startswith(f"Rauschpegel sinkt, Umkehr mit c₂ ( {nr} ): 3,51–4,08 MHz −4,0 dB 80 m −4,0 dB")
    assert zellen["c₂"].startswith(f"Rauschpegel steigt, Umkehr mit c₁ ( {nr} ): 3,51–4,08 MHz +4,0 dB 80 m +4,0 dB")
    assert zellen["a"] == f"Rauschpegel: nicht prüfbar ({EINZELN})"
    assert zellen["b₁"] == zellen["b₂"] == "Rauschpegel: keine Umkehr nachweisbar"
    assert "Die Wirkung gilt als nachgewiesen ab 15 Blöcken" in _text(abschnitt) and "2 bis 3 von 100 Paaren zufällig" in _text(abschnitt)

    # own switching is no interferer: not counted, in no pattern, not among the findings of the plausibility check
    assert wirkung["stoerbild"] is None and all(nr not in s["merkmale"] for s in protokoll["stoerbilder"]["liste"])
    kz = protokoll["kennzahlen"]
    assert kz["stoerer"] + kz["doppelmeldungen"] == sum(len(s["merkmale"]) for s in protokoll["stoerbilder"]["liste"])
    pruefung = _text(bericht.split('id="merkmale"')[1].split('id="verworfen"')[0])
    assert "Rauschpegel sinkt und steigt" not in pruefung and "in Abschnitt 6.2 die Wirkung von Eingriffen" in pruefung
    anhang = e.dateien["anhang_html"].read_text(encoding="utf-8")
    assert "Rauschpegel sinkt und steigt danach wieder" in _text(anhang.split(f'<tr id="merkmal-{nr}">')[1].split("</tr>")[0])

    # language model: result of each test, the effect only where it is proven, and the rule how to read both
    (system, eingabe), = anfragen
    je_eingriff = {x["buchstabe"]: {k: x[k] for k in ("umkehrtest", "gegenvorgang", "merkmal", "wirkung") if k in x} for x in eingabe["eingriffe"]}
    keine = {"umkehrtest": "keine Umkehr nachweisbar"}
    assert je_eingriff == {"a": {"umkehrtest": f"nicht prüfbar ({EINZELN})"}, "b₁": keine, "b₂": keine, **{
        x: {"umkehrtest": "nachgewiesen", "gegenvorgang": y, "merkmal": nr,
            "wirkung": [{"bereich": wo, "differenz_db": db} for wo in ("3,51–4,08 MHz", "80 m")]}
        for x, y, db in (("c₁", "c₂", -4.0), ("c₂", "c₁", 4.0))}}
    assert "- umkehrtest (bei einem Eingriff)" in system
    assert {k["kategorie"]: k["art"] for k in eingabe["kategorien"]}["EINGRIFF_WIRKUNG"] == "eingriff"
