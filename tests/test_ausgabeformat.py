"""Dateiformat von Bericht und Anhang: --output-format pdf (Default), html oder both."""
import re

import pytest

from enams.bericht import __main__ as cli
from enams.starter import server as st
from test_starter import CFG, formular


@pytest.mark.parametrize("optionen, pdf, html", [
    ([], True, False),
    (["--output-format", "pdf"], True, False),
    (["--output-format", "html"], False, True),
    (["--html-only"], False, True),
    (["--output-format", "both"], True, True),
])
def test_kommandozeile(monkeypatch, tmp_path, optionen, pdf, html):
    auftraege = []

    def erzeuge(auftrag, fortschritt=None):
        auftraege.append(auftrag)
        raise ValueError("nur Auftrag prüfen")
    monkeypatch.setattr(cli, "erzeuge", erzeuge)
    assert cli.main(["--day-zips", str(tmp_path), "--from", "2026-12-01", "--to", "2026-12-01", "--no-ai", *optionen]) == 1
    assert [(a.pdf, a.html) for a in auftraege] == [(pdf, html)]


def test_kommandozeile_widerspruch(tmp_path):
    with pytest.raises(SystemExit):
        cli.main(["--day-zips", str(tmp_path), "--html-only", "--output-format", "both"])


def test_weboberflaeche():
    assert not any("format" in x or "html" in x for x in st.argumente(formular(ausgabeformat="pdf"), CFG))
    assert "--output-format=html" in st.argumente(formular(ausgabeformat="html"), CFG)
    assert "--output-format=both" in st.argumente(formular(ausgabeformat="both"), CFG)
    with pytest.raises(st.Eingabefehler, match="Ausgabeformat"):
        st.argumente(formular(ausgabeformat="docx"), CFG)


@pytest.mark.parametrize("pdf, html", [(True, False), (False, True), (True, True)])
def test_dateien_und_abschnitt_8(monkeypatch, tmp_path, cfg, ohne_diagramme, pdf, html):
    """Es entstehen nur die gewählten Formate; Abschnitt 8, Prüfsummen und Links nennen nur vorhandene Dateien."""
    weasyprint = pytest.importorskip("weasyprint")
    import datetime as dt
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag)
    cfg = {**cfg, "weather": {**cfg["weather"], "enabled": False}, "kp_index": {**cfg["kp_index"], "enabled": False}}
    gesetzt = []

    class Html(weasyprint.HTML):
        def __init__(self, *a, **k):
            gesetzt.append(k.get("string", ""))
            super().__init__(*a, **k)
    monkeypatch.setattr(weasyprint, "HTML", Html)
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "aus", cfg=cfg, baender=["80 m"],
                        ki=False, pdf=pdf, html=html))
    erwartet = ({"pdf", "anhang_pdf"} if pdf else set()) | ({"html", "anhang_html"} if html else set())
    assert set(e.dateien) & {"pdf", "anhang_pdf", "html", "anhang_html"} == erwartet
    vorhanden = {p.name for p in (tmp_path / "aus").iterdir()}
    assert vorhanden == {p.name for p in e.dateien.values()}
    assert not any('src="None"' in g for g in gesetzt)
    text = gesetzt[-1] if pdf else e.dateien["html"].read_text(encoding="utf-8")
    text = text.split("<h2>Archivierung</h2>")[1]                             # ohne die eingebetteten Bilder: Suche schnell
    assert ("Bericht (PDF)" in text, "Bericht (HTML)" in text) == (pdf, html)
    assert ("Anhang A–E (PDF)" in text, "Anhang A–E (HTML)" in text) == (pdf, html)
    genannt = set(re.findall(r"[\w.-]+_(?:Bericht|Anhang)\.(?:pdf|html)", text))
    assert genannt and genannt <= vorhanden
