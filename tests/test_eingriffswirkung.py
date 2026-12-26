"""Effect of an intervention on the noise level (eingriffe 0.5.0): across midnight, with uncertain times, compared with the
changes at times without an intervention. An effect is neither an interferer nor part of an interference pattern."""
import copy, datetime as dt, html, json, re, statistics, zipfile
import numpy as np
import pandas as pd
import pytest
from enams.erkenner import Kontext
from enams.helfer import eingriffe
from enams.modell import Spektren
from enams.protokoll import Eingriff, erfasse, kennzeichnen, oeffne

UTC = dt.timezone.utc
MIN = dt.timedelta(minutes=1)
ZEITEN = [dt.datetime(2026, 11, 23, tzinfo=UTC) + 10 * i * MIN for i in range(4 * 144)]


def _t(tag, stunde=0, minute=0):
    return dt.datetime(2026, 11, tag, stunde, minute, tzinfo=UTC)


def _e(zeit, art="ausgeschaltet", geraet="Netzteil", **kw):
    return Eingriff(999, zeit, art, geraet, **kw)


def _kontext(cfg, pegel, *liste, zeiten=ZEITEN):
    """Level per band and measurement, one spectrum per day as from the day files. Interventions in chronological order."""
    spektren = []
    for band, werte in pegel.items():
        for tag in sorted({z.date() for z in zeiten}):
            ix = [i for i, z in enumerate(zeiten) if z.date() == tag]
            spektren.append(Spektren(999, "RMS", np.array(cfg["bands_khz"][band]) * 1e3, [zeiten[i] for i in ix],
                                     np.tile(np.asarray(werte, float)[ix], (2, 1)), 305.2, "test"))
    kennzeichnen(liste)
    return Kontext(cfg=cfg, tage=sorted({z.date() for z in zeiten}), raster_min=10, vorhanden=set(zeiten), spektren=spektren,
                   eingriffe=list(liste))


def _stufe(zeit, vorher, nachher):
    return np.where([z < zeit for z in ZEITEN], float(vorher), float(nachher))


# ---------- windows ----------

@pytest.mark.parametrize("zeit", [(24, 23, 45), (24, 23, 55), (25, 0, 5)])
def test_wirkung_um_mitternacht(cfg, zeit):
    """Both windows reach across the boundary between two day files."""
    aus = _t(*zeit)
    f, = eingriffe.pruefe(_kontext(cfg, {"80 m": _stufe(aus, 20, 10)}, _e(aus)))
    assert "Eingriff a (Netzteil ausgeschaltet, Schalten): Rauschpegel 80 m sinkt um 10,0 dB; ohne Eingriff ändert er sich an 0 von" in f.text
    assert (f.kennzahlen["messungen_vorher"], f.kennzahlen["messungen_nachher"]) == (3, 3)
    assert f.spans == [(aus - 30 * MIN, aus + 30 * MIN)] and f.kennzahlen["band"] == "80 m"


def test_abstand_in_hoehe_der_unsicherheit(cfg):
    """Noted 12:00, switched at 12:20. If the uncertainty is noted, the measurements in between belong to neither window."""
    pegel = {"80 m": _stufe(_t(24, 12, 20), 10, 16)}
    assert eingriffe.pruefe(_kontext(cfg, pegel, _e(_t(24, 12)))) == []
    f, = eingriffe.pruefe(_kontext(cfg, pegel, _e(_t(24, 12), unsicherheit_min=30)))
    assert f.kennzahlen["differenz_db"] == 6.0 and f.spans == [(_t(24, 11), _t(24, 13))]


@pytest.mark.parametrize("minuten, differenzen", [(20, [8.0, -8.0]), (10, [])])
def test_fenster_endet_am_gegenvorgang(cfg, minuten, differenzen):
    """Switched on for 20 min: the window ends with the counter-operation of the device, not with that of another one. After
    10 min there is only one measurement: no result, which is not the same as no change."""
    ein, aus = _t(24, 12), _t(24, 12, minuten)
    k = _kontext(cfg, {"80 m": _stufe(ein, 10, 18) - _stufe(aus, 0, 8)}, _e(ein, "eingeschaltet"), _e(ein + 5 * MIN, geraet="Lampe"),
                 _e(aus, geraet=" netzteil"))
    f = eingriffe.pruefe(k)
    assert [x.kennzahlen["differenz_db"] for x in f if x.kennzahlen["eingriff"] != "b"] == differenzen
    assert eingriffe.pegelvergleich(k).messbar == {"b", *(["a₁", "a₂"] if differenzen else [])}


def test_nicht_messbar_ist_nicht_geprueft(cfg):
    """No finding is only a result if at least one intervention could be measured in at least one band."""
    pegel = {"80 m": _stufe(_t(24), 10, 10)}
    ausserhalb = _e(ZEITEN[-1] + 60 * MIN)

    def grund(k):
        assert eingriffe.pruefe(k) == []
        return k.nicht_geprueft.get("EINGRIFF_WIRKUNG")
    zu_wenige = "zu wenige Messungen vor und nach den Eingriffen"
    assert grund(_kontext(cfg, pegel, ausserhalb)) == zu_wenige
    assert grund(_kontext(cfg, pegel, _e(_t(24, 12)), ausserhalb)) is None
    kurz = slice(6)                                                                 # one hour: nothing left to compare with
    assert grund(_kontext(cfg, {"80 m": np.zeros(6)}, _e(ZEITEN[3]), zeiten=ZEITEN[kurz])) == zu_wenige
    ohne = "keine Eingriffe außer eigenem Funkbetrieb protokolliert"
    assert grund(_kontext(cfg, pegel)) == grund(_kontext(cfg, pegel, _e(_t(24, 12), funkbetrieb=True))) == ohne


# ---------- chance ----------

def test_was_ohne_eingriff_oft_vorkommt_zaehlt_nicht(cfg):
    """The same step of 5 dB in both bands, but the level of 40 m changes that much every three hours anyway."""
    aus, takt = _t(25, 13, 30), np.array([5.0 * (z.hour % 6 < 3) for z in ZEITEN])
    k = _kontext(cfg, {"80 m": _stufe(aus, 5, 0), "40 m": _stufe(aus, 5, 0) + takt}, _e(aus))
    assert [f.kennzahlen["band"] for f in eingriffe.pruefe(k)] == ["80 m"]
    r = eingriffe.pegelvergleich(k)
    assert [(v.reihe.name, v.nachher_db - v.vorher_db, v.auffaellig) for v in r.vergleiche] == [("80 m", -5, True), ("40 m", -5, False)]
    assert r.nachweisgrenze_db == {"80 m": 1.0, "40 m": 5.1}                         # exactly 5 dB does not stand out
    anteil = r.vergleiche[1].so_stark / r.vergleiche[1].zeitpunkte                    # the finding depends on exactly this share
    assert [len(eingriffe.pruefe(k, max_chance_single=anteil + x)) for x in (1e-6, -1e-6)] == [2, 1]


@pytest.mark.parametrize("hub, anzahl", [(0.8, 0), (1.2, 1)])
def test_mindestaenderung(cfg, hub, anzahl):
    """In a band without any other change every tenth of a dB would stand out."""
    assert {x: cfg["eingriffe"][x] for x in eingriffe.STANDARD} == eingriffe.STANDARD
    assert len(eingriffe.pruefe(_kontext(cfg, {"10 m": _stufe(_t(24, 12), hub, 0)}, _e(_t(24, 12))))) == anzahl


def test_nachgerechnet(cfg):
    """Every comparison, the limits and the share of chance, recalculated from the definition with plain loops: uncertain
    times, two devices, an entry with an end, a short radio operation, blocked and missing measurements."""
    zeiten = [z for z in ZEITEN[:2 * 144] if not _t(23, 15) <= z < _t(23, 17)]
    zufall = np.random.default_rng(5)
    pegel = {b: 10 + zufall.normal(0, s, len(zeiten)) for b, s in (("80 m", 1.0), ("20 m", 0.4))}
    for werte in pegel.values():
        werte[[i for i, z in enumerate(zeiten) if _t(24, 9) <= z < _t(24, 10) or z == _t(24, 6)]] = np.nan
        werte[[i for i, z in enumerate(zeiten) if z >= _t(23, 23, 50)]] += 2.5
    liste = [_e(_t(23, 11, 7), unsicherheit_min=5), _e(_t(23, 11, 41), "eingeschaltet", unsicherheit_min=10),
             _e(_t(23, 14, 30), geraet="Lampe", unsicherheit_min=45), _e(_t(23, 23, 50), "eingeschaltet", ende_utc=_t(24, 3, 20)),
             _e(_t(24, 6), "eingeschaltet", "Sender", funkbetrieb=True)]
    k = _kontext(cfg, pegel, *liste, zeiten=zeiten)
    vorgaenge = [(e, t, (e.unsicherheit_min or 0) * MIN) for e in liste if not e.funkbetrieb for t in (e.beginn_utc, e.ende_utc) if t]

    def differenz(reihe, bereiche):
        werte = [[p for z, p in reihe if a <= z < b] for a, b in bereiche]
        return statistics.median(werte[1]) - statistics.median(werte[0]) if min(map(len, werte)) >= 2 else None

    def ohne_eingriff(reihe, bereiche, t):
        """Time -> change with the same windows, moved by whole measuring intervals, wherever no operation can lie between
        their beginning and end."""
        out = {}
        for q in (z + (t - reihe[0][0]) % (10 * MIN) for z, _ in reihe):
            (a, b), (c, d) = ((x + (q - t), y + (q - t)) for x, y in bereiche)
            if all(x + ux <= a or x - ux >= d for _, x, ux in vorgaenge):
                out[q] = differenz(reihe, [(a, b), (c, d)])
        return {q: abs(x) for q, x in out.items() if x is not None}

    erwartet, grenzen, geprueft, auffaellig = [], {}, set(), set()
    for band, werte in pegel.items():
        reihe = [(z, p) for z, p in zip(zeiten, werte.tolist()) if p == p]
        for e, t, u in vorgaenge:
            andere = [(x, ux) for f, x, ux in vorgaenge if f.geraet == e.geraet]
            von = max([t - u - 30 * MIN] + [x + ux for x, ux in andere if x < t])
            bis = min([t + u + 30 * MIN] + [x - ux for x, ux in andere if x > t])
            d, vergleich = (x(reihe, [(von, t - u), (t + u, bis)], *y) for x, y in ((differenz, ()), (ohne_eingriff, (t,))))
            if d is not None:
                so_stark = sum(x >= abs(d) for x in vergleich.values())
                erwartet.append((band, t, round(d, 9), so_stark, len(vergleich), abs(d) >= 1 and so_stark / len(vergleich) <= 0.025))
        genau = ohne_eingriff(reihe, [(ZEITEN[0] - 30 * MIN, ZEITEN[0]), (ZEITEN[0], ZEITEN[0] + 30 * MIN)], ZEITEN[0])
        selten = {q: abs(x) >= 1 and sum(y >= x for y in genau.values()) / len(genau) <= 0.025 for q, x in genau.items()}
        grenzen[band] = next(x / 10 for x in range(10, 999) if sum(10 * y >= x for y in genau.values()) / len(genau) <= 0.025)
        geprueft |= genau.keys()
        auffaellig |= {q for q, ja in selten.items() if ja}

    r = eingriffe.pegelvergleich(k)
    assert [(v.reihe.name, v.vorgang.zeit, round(v.nachher_db - v.vorher_db, 9), v.so_stark, v.zeitpunkte, v.auffaellig)
            for v in r.vergleiche] == erwartet
    assert len(erwartet) == 2 * 4 and 1 <= sum(x[-1] for x in erwartet) < 8        # both kinds, one operation without result
    assert r.nachweisgrenze_db == grenzen and grenzen["80 m"] > grenzen["20 m"] == 1.0
    assert r.zufall == pytest.approx(len(auffaellig) / len(geprueft)) and r.zufall > 0


# ---------- report ----------

def _tagesdateien(ordner, tage, pegel):
    """Day files in the format of the device: window of DCF77 and the 80 m band at the given level per measurement time."""
    zufall = np.random.default_rng(1)
    f = np.concatenate([lo + 305.173 * np.arange(n) for lo, n in ((70066.0, 49), (3.499e6, 990))])
    for tag in tage:
        zeiten = [z for z in ZEITEN if z.date() == tag]
        werte = zufall.normal(10, 1.5, (f.size, len(zeiten)))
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
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": [], "abschnitte": ["3.1"]}
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e] * 2}, "modell": "test"}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    tage = [z.date() for z in ZEITEN[:2 * 144:144]]
    _tagesdateien(tmp_path, tage, lambda z: 4 * (z < _t(23, 23, 50)))
    conn = oeffne(tmp_path / "protokoll.sqlite")
    for e in (_e(_t(23, 12), geraet="Lampe"), _e(_t(23, 18), "eingeschaltet", "Drucker"), _e(_t(23, 18, 10), geraet="Drucker"), _e(_t(23, 23, 50))):
        erfasse(conn, e)
    conn.close()
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tage[0], bis=tage[-1], ausgabe=tmp_path / "aus", cfg=c, baender=["80 m"],
                        protokoll=tmp_path / "protokoll.sqlite", rohdaten_zip=False, pdf=False))
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    wirkung, = [m for m in protokoll["merkmale"] if m["kategorie"] == "EINGRIFF_WIRKUNG"]
    nr = wirkung["nr"]
    assert wirkung["kennzahlen"]["eingriff"] == "c" and wirkung["kennzahlen"]["differenz_db"] == -4.0

    # table 6.2, its limits, and the note on chance
    bericht = re.sub(r' data-erklaerung="[^"]*"', "", e.dateien["html"].read_text(encoding="utf-8"))
    abschnitt = bericht.split('id="eingriffe"')[1].split('id="abschnitt-7"')[0]
    zeilen = [[_text(z) for z in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)] for r in re.findall(r"<tr>.*?</tr>", abschnitt, re.S)]
    zellen = {z[0]: z[-1] for z in zeilen if len(z) == 6}
    assert zellen["c"].startswith(f"80 m −4,0 dB ({nr})")
    assert zellen["a"] == "Rauschpegel: keine auffällige" and {zellen["b₁"], zellen["b₂"]} == {"Rauschpegel: nicht messbar"}
    assert ["Auffällig ab (dB)", "1,0"] in zeilen and "ab 1,0 dB, die ohne Eingriff an höchstens 2,5 % der Zeitpunkte" in _text(abschnitt)
    assert "nur ein Hinweis auf das Gerät" in _text(abschnitt)
    assert protokoll["eingriffe_pegelvergleich"]["nachweisgrenze_db"] == {"80 m": 1.0}

    # own switching is no interferer: not counted, in no pattern, not among the findings of the plausibility check
    assert wirkung["stoerbild"] is None and all(nr not in s["merkmale"] for s in protokoll["stoerbilder"]["liste"])
    kz = protokoll["kennzahlen"]
    assert kz["stoerer"] + kz["doppelmeldungen"] == sum(len(s["merkmale"]) for s in protokoll["stoerbilder"]["liste"])
    pruefung = _text(bericht.split('id="merkmale"')[1].split('id="verworfen"')[0])
    assert "Rauschpegel 80 m sinkt" not in pruefung and "die Wirkung von Eingriffen in Abschnitt 6.2" in pruefung
    anhang = e.dateien["anhang_html"].read_text(encoding="utf-8")
    assert "Rauschpegel 80 m sinkt um 4,0 dB; ohne Eingriff" in _text(anhang.split(f'<tr id="merkmal-{nr}">')[1].split("</tr>")[0])

    # language model: effect, "not measurable" and the rule how to read both
    (system, eingabe), = anfragen
    je_eingriff = {x["buchstabe"]: (x["messbar"], x["wirkung"]) for x in eingabe["eingriffe"]}
    assert je_eingriff == {"a": (True, []), "b₁": (False, []), "b₂": (False, []), "c": (True, [{"band": "80 m", "differenz_db": -4.0, "merkmal": nr}])}
    assert "- wirkung (bei einem Eingriff)" in system and {k["kategorie"]: k["art"] for k in eingabe["kategorien"]}["EINGRIFF_WIRKUNG"] == "eingriff"
