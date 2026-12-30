"""Nächtliche Unruhe auf den unteren Bändern steht nur im Protokoll: kein Störbild, nichts davon im Bericht oder beim
Sprachmodell. Synthetische Station 999, fünf Tage auf 80 m, 25./26.11. nachts und 27.11. am Tag unruhig."""
import copy, datetime as dt, html, json, re, zipfile
import numpy as np
import pandas as pd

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


def test_bericht_ohne_naechtliche_unruhe(tmp_path, monkeypatch, cfg, ohne_diagramme):
    """The same unrest by day is an interferer. Here it is too short for the report, so neither is mentioned; but the check has
    not been without a finding either."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    c = copy.deepcopy(cfg)
    c["language_model"]["enabled"], c["cache"]["directory"] = True, str(tmp_path / "cache")
    eingaben = []

    def anfrage(p, system, nutzer):
        eingaben.append(json.loads(nutzer.split("\n", 1)[1]))
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": [], "abschnitte": ["Median je Band"]}
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e] * 2}, "modell": "test"}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    _tagesdateien(tmp_path, (_t(25, 21), _t(26, 3)), (_t(27, 8), _t(27, 14)))
    e = erzeuge(Auftrag(tageszips=tmp_path, von=TAGE[0], bis=TAGE[-1], ausgabe=tmp_path / "aus", cfg=c, baender=["80 m"],
                        rohdaten_zip=False, pdf=False))
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    nachts, tags = sorted((m for m in protokoll["merkmale"] if m["kategorie"] == "ERHOEHTE_STREUUNG"), key=lambda m: m["nr"])
    assert nachts["zeitbereiche"] == [["2026-11-25T21:00:00+00:00", "2026-11-26T03:00:00+00:00"]]
    assert nachts["kennzahlen"]["relevant"] is False and "deshalb nicht als Störer gewertet" in nachts["text"]
    assert (nachts["stoerbild"], nachts["im_bericht"]) == (None, False)
    assert "relevant" not in tags["kennzahlen"] and (tags["stoerbild"], tags["im_bericht"]) == ("A", False)

    for art in ("html", "anhang_html"):
        text = _text(e.dateien[art].read_text(encoding="utf-8"))
        assert "25.11. 21:00" not in text and "27.11. 08:00" not in text
    eingabe, = eingaben
    assert not {nachts["nr"], tags["nr"]} & {m["nr"] for m in eingabe["merkmale"]}
    assert "ERHOEHTE_STREUUNG" not in {k["kategorie"] for x in ("kategorien", "ohne_befund", "nicht_geprueft") for k in eingabe[x]}
