"""Nächtliche Unruhe auf den unteren Bändern steht nur im Anhang (Programmversion 0.38.0): kein Störbild, keine Nummer im
Wochenvergleich, nichts davon beim Sprachmodell. Synthetische Station 999, fünf Tage auf 80 m, 25./26.11. nachts unruhig."""
import copy, datetime as dt, html, json, re, types, zipfile
import numpy as np
import pandas as pd
import pytest

UTC = dt.timezone.utc
BIN = 305.173
TAGE = [dt.date(2026, 11, 23) + dt.timedelta(days=i) for i in range(5)]


def _t(tag, stunde=0):
    return dt.datetime(2026, 11, tag, stunde, tzinfo=UTC)


def _text(seite):
    return " ".join(html.unescape(re.sub(r"<style.*?</style>|<[^>]+>", "", seite, flags=re.S)).split())


def _tagesdateien(ordner, *unruhig):
    """Day files in the format of the device: window of DCF77 and the 80 m band, whose level jumps by 8 dB in the given ranges."""
    rng = np.random.default_rng(1)
    f = np.concatenate([lo + BIN * np.arange(n) for lo, n in ((70066.0, 49), (3.499e6, 990))])
    for tag in TAGE:
        zeiten = [dt.datetime.combine(tag, dt.time(), UTC) + dt.timedelta(minutes=10 * i) for i in range(144)]
        werte = rng.normal(10, 1.5, (f.size, 144))
        for i, t in enumerate(zeiten):
            if any(a <= t < b for a, b in unruhig):
                werte[49:, i] += 4 * (-1) ** i
        werte[np.argmin(np.abs(f - 77.5e3))] = 60.0                       # DCF77
        tabelle = pd.DataFrame(werte, index=f, columns=[f"{t:%H:%M}" for t in zeiten])
        with zipfile.ZipFile(ordner / f"999_{tag}.zip", "w") as z:
            z.writestr(f"RSFS999_{tag}_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
            z.writestr(f"PSFS999_{tag}.csv", ";00:00\n")


@pytest.mark.parametrize("auch_am_tag", [False, True])
def test_bericht_ohne_naechtliche_unruhe(tmp_path, monkeypatch, cfg, ohne_diagramme, auch_am_tag):
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    c = copy.deepcopy(cfg)
    c["language_model"]["enabled"], c["cache"]["directory"] = True, str(tmp_path / "cache")
    eingaben = []

    def anfrage(p, system, nutzer):
        eingaben.append(json.loads(nutzer.split("\n", 1)[1]))
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": [], "abschnitte": ["3.1"]}
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e] * 2}, "modell": "test"}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    _tagesdateien(tmp_path, (_t(25, 21), _t(26, 3)), *([(_t(27, 8), _t(27, 14))] if auch_am_tag else []))
    e = erzeuge(Auftrag(tageszips=tmp_path, von=TAGE[0], bis=TAGE[-1], ausgabe=tmp_path / "aus", cfg=c, baender=["80 m"],
                        rohdaten_zip=False, pdf=False))
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    nachts, *tags = sorted((m for m in protokoll["merkmale"] if m["kategorie"] == "ERHOEHTE_STREUUNG"), key=lambda m: m["nr"])
    assert nachts["kennzahlen"]["relevant"] is False and nachts["zeitbereiche"] == [["2026-11-25T21:00:00+00:00", "2026-11-26T03:00:00+00:00"]]
    assert len(tags) == auch_am_tag and all("relevant" not in m["kennzahlen"] for m in tags)

    # no picture, not counted; the report explains why, but does not mention the finding
    in_stoerbildern = {n for s in protokoll["stoerbilder"]["liste"] for n in s["merkmale"]}
    assert nachts["nr"] not in in_stoerbildern and {m["nr"] for m in tags} <= in_stoerbildern
    bericht, anhang = (e.dateien[x].read_text(encoding="utf-8") for x in ("html", "anhang_html"))
    assert "25.11. 21:00" not in _text(bericht) and f'#merkmal-{nachts["nr"]}"' not in bericht
    assert ("27.11. 08:00–14:00" in _text(bericht)) == auch_am_tag
    assert ("160 bis 40 m fast nur bei Dunkelheit stark schwankt" in _text(bericht)) == bool(in_stoerbildern)
    zeile = anhang.split(f'<tr id="merkmal-{nachts["nr"]}">')[1].split("</tr>")[0]
    assert "etwa vom 25.11. 21:00 bis 26.11. 03:00 UTC" in _text(zeile) and "deshalb nicht als Störer gewertet" in _text(zeile)
    assert "sb-marke" not in zeile

    # the language model hears nothing about it, not even that the check was without a finding
    eingabe, = eingaben
    assert nachts["nr"] not in {m["nr"] for m in eingabe["merkmale"]} and len(eingabe["merkmale"]) == len(protokoll["merkmale"]) - 1
    kategorien = {k["kategorie"]: k.get("vorkommen") for k in eingabe["kategorien"]}
    assert kategorien.get("ERHOEHTE_STREUUNG") == ([tags[0]["nr"]] if auch_am_tag else None)
    assert "ERHOEHTE_STREUUNG" not in {k["kategorie"] for x in ("ohne_befund", "nicht_geprueft") for k in eingabe[x]}


def test_nummer_nur_in_den_wochenspektren(monkeypatch, cfg):
    """The weekly comparison of the report leaves the number out, the spectra in the appendix keep it."""
    import matplotlib.pyplot as plt
    from enams.bericht import diagramme
    from enams.merkmale import Merkmal
    from enams.modell import Spektren
    from enams.stoerbilder import bilde
    from enams.wissen import lade_katalog
    from conftest import WURZEL
    zeiten = [_t(25, h) for h in (0, 6, 12, 18)]
    f = 3.49e6 + BIN * np.arange(1050)
    daten = types.SimpleNamespace(station=999, tage=TAGE, raster_min=360, eingriffe=[], baender={"80 m": (3.5e6, 3.8e6)},
                                  rms={TAGE[2]: Spektren(999, "RMS", f, zeiten, np.full((f.size, 4), 10.0), BIN, "test")})

    def m(nr, kategorie, **kz):
        return Merkmal("x", "info", "", [(_t(25, 17), _t(25, 23))], nr=nr, kategorie=kategorie,
                       kennzahlen={"von_mhz": 3.5, "bis_mhz": 3.8, **kz})
    merkmale = [m(1, "ERHOEHTE_STREUUNG", relevant=False), m(2, "ERHOEHTE_STREUUNG"), m(3, "RUNDFUNK_RASTER")]
    assert [f.nr for f in (*merkmale, m(4, "RASTERSTOERER", relevant=False)) if diagramme.naechtliche_unruhe(f)] == [1]
    stoerbild, = bilde(merkmale, lade_katalog(WURZEL / cfg["knowledge"]["catalog"]), set(zeiten))
    assert stoerbild.nummern == [2]
    gezeichnet = []
    monkeypatch.setattr(diagramme, "_zeichne_marker", lambda ax, positionen, abstand: gezeichnet.extend(p[1][0] for p in positionen))
    monkeypatch.setattr(diagramme, "_png", lambda fig: plt.close(fig))
    kennzeichen, woche = [merkmale[0], merkmale[2], stoerbild], diagramme.wochen(TAGE)[0]
    diagramme.wochenvergleich(daten, "80 m", woche, kennzeichen, {"lat": 49.9, "lon": 11.6})
    assert sorted(gezeichnet) == ["3", "A"]
    gezeichnet.clear()
    diagramme.wochen_spektren(daten, "80 m", woche, kennzeichen, cfg, vektor=False)
    assert sorted(gezeichnet) == ["1", "3", "A"]
