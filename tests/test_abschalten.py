"""Switched-off helpers and interference patterns (configuration, analysis): nothing of them runs, and the report says so instead
of reporting that nothing was found."""
import datetime as dt, json, re
import pytest
from conftest import WURZEL
from test_bericht import _tages_zip

TAG = dt.date(2026, 11, 23)


@pytest.fixture
def bericht(tmp_path, monkeypatch, ohne_diagramme):
    """Function: report of one day with a gap at the end, with the given helpers switched on; and what the language model got."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    _tages_zip(tmp_path, 999, TAG, fehlend_ab=120, seed=1)                   # 20:00–24:00 missing
    gesehen = {}

    def anfrage(p, system, nutzer):
        gesehen.update(json.loads(nutzer.split("\n", 1)[1]))
        e = {"text": "Aussage.", "merkmale": [], "stoerbilder": [], "abschnitte": ["Median je Band"]}
        return {"antwort": {"kernaussagen": [e] * 3, "interpretation": [e, e]}, "modell": "claude-test", "request_id": "r",
                "stop_reason": "end_turn", "tokens_ein": 1, "tokens_aus": 1}
    monkeypatch.setattr(ki, "anfrage", anfrage)

    def lauf(*helfer):
        cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
        for s in ("weather", "kp_index", "thunderstorm"):
            cfg[s]["enabled"] = False
        cfg["language_model"]["enabled"] = True
        cfg["analysis"] = {"helpers": {n: n in helfer for n in cfg["analysis"]["helpers"]}, "interference_patterns": False}
        e = erzeuge(Auftrag(tageszips=tmp_path, von=TAG, bis=TAG, ausgabe=tmp_path / "aus", cfg=cfg, baender=["80 m"],
                            rohdaten_zip=False, pdf=False))
        html = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", e.dateien["html"].read_text(encoding="utf-8")))
        return html, json.loads(e.dateien["protokoll"].read_text(encoding="utf-8")), gesehen
    return lauf


def test_alles_abgeschaltet(bericht):
    """No finding, no pattern, and no sentence that reads as if something had been checked."""
    from enams.helfer import alle
    html, protokoll, ki = bericht()
    assert protokoll["merkmale"] == [] and protokoll["abgeschaltet"] == {"helfer": sorted(alle()), "stoerbilder": True}
    assert protokoll["nicht_geprueft"] == {} and protokoll["verworfen"] == {}
    assert "Abgeschaltet und nicht Teil dieses Berichts" in html
    for negativ in ("keine Störbilder erkannt", "Keine Störbilder", "Keine Merkmale", "ohne Befund"):
        assert negativ not in html, negativ
    assert ki["ohne_befund"] == [] and ki["abgeschaltet"]["stoerbilder"] and len(ki["abgeschaltet"]["pruefungen"]) > len(alle())


def test_ein_helfer_eingeschaltet(bericht):
    """Only this helper runs and is named as used; the others stay switched off."""
    html, protokoll, ki = bericht("luecken")
    assert {m["helfer"] for m in protokoll["merkmale"]} == {"luecken"}
    assert "luecken" not in protokoll["abgeschaltet"]["helfer"] and len(protokoll["abgeschaltet"]["helfer"]) == 15
    assert "Messlücke" not in ki["abgeschaltet"]["pruefungen"] and "Störbild" not in str(ki["merkmale"])


def test_einzelaufruf_trotz_schalter():
    """The evaluation needs the result of helpers that are not released yet."""
    from types import SimpleNamespace
    from enams import erkenner
    gelaufen = []
    katalog = {"A": SimpleNamespace(status="umgesetzt"), "B": SimpleNamespace(status="umgesetzt")}
    helfer = {s: SimpleNamespace(name=s.lower(), version="0.1.0", kategorien=[s], funktion=lambda k, s=s: gelaufen.append(s) or [])
              for s in katalog}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(erkenner, "je_kategorie", lambda: helfer)
        m.setattr(erkenner, "eingeschaltet", lambda cfg: {"a"})
        k = SimpleNamespace(cfg={}, nicht_geprueft={}, verworfen={})
        erkenner.erkenne(katalog, k)
        erkenner.erkenne(katalog, k, nur="b")
    assert gelaufen == ["A", "B"]


def test_schalter():
    """Without the section all helpers are on; with it, a helper that is not listed is off."""
    from enams.helfer import alle, eingeschaltet
    assert eingeschaltet({}) == set(alle())
    assert eingeschaltet({"analysis": {"helpers": {"luecken": True, "dcf77": False}}}) == {"luecken"}
    assert eingeschaltet({"analysis": {}}) == set()
