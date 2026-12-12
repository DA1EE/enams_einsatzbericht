"""KI-Interpretation: Zahlen- und Verweisprüfung, Neuversuch, Ausfall und Darstellung im Bericht.
Das Sprachmodell wird immer ersetzt (ki.anfrage); kein Test ruft das Internet ab."""
import datetime as dt, json
import pytest
from conftest import WURZEL

UTC = dt.timezone.utc


def _abschnitte():
    from enams.bericht import ki
    return ki.abschnitte("6.3")


def test_zahlen_aus_der_eingabe_gerundet_erlaubt():
    from enams.bericht.ki import erlaubte_zahlen, fremde_zahlen
    e = erlaubte_zahlen({"median": 57.534, "abdeckung": 0.886, "text": "Rauschpegel steigt um 3,2 dB, Merkmal 12",
                         "zeit": "2026-11-27T07:10:00+00:00", "bereich": "23.11. 07:10–07:30", "bandbreite": "1.52 kHz"})
    assert fremde_zahlen("Median 57,5 dB(µV/m), rund 58 dB(µV/m), genau 57,53 dB(µV/m)", e) == []
    assert fremde_zahlen("Abdeckung 88,6 %, Anstieg 3,2 dB, siehe Merkmal 12", e) == []
    assert fremde_zahlen("am 27.11. um 07:10 UTC und am 23.11. bis 07:30 bei 1,52 kHz", e) == []
    assert fremde_zahlen("DCF77, FT8 und ITU-R P.372 sind Bezeichner", e) == []
    assert fremde_zahlen("Median 57,6 dB, 4,1 dB mehr, am 28.11. um 08:10, 57,534 und 57,5341", e) == \
        ["57,6", "4,1", "28.11", "08:10", "57,5341"]


def test_pruefe_anzahl_und_verweise():
    from enams.bericht.ki import erlaubte_zahlen, pruefe
    e = erlaubte_zahlen({"x": [1, 2, 3]})
    gut = {"text": "Aussage zu Merkmal 2.", "merkmale": [2], "stoerbilder": [], "abschnitte": []}
    antwort = {"kernaussagen": [gut, {**gut, "merkmale": [], "stoerbilder": ["A"]}, {**gut, "merkmale": [], "abschnitte": ["4.1"]}],
               "interpretation": [{**gut, "merkmale": []}]}
    assert pruefe(antwort, e, {1, 2}, {"A"}, set(_abschnitte())) == []
    schlecht = {"kernaussagen": [gut, {**gut, "merkmale": [9]}, {**gut, "merkmale": []}, {**gut, "stoerbilder": ["Z"]},
                                 {**gut, "abschnitte": ["9"]}, gut], "interpretation": []}
    fehler = pruefe(schlecht, e, {1, 2}, {"A"}, set(_abschnitte()))
    assert "6 Kernaussagen statt 3 bis 5" in fehler and "0 Absätze der Interpretation statt 2 bis 5" in fehler
    assert "Kernaussage 2 verweist auf Unbekanntes: Merkmal 9" in fehler and "Kernaussage 3 hat keinen Verweis" in fehler
    assert "Kernaussage 4 verweist auf Unbekanntes: Störbild Z" in fehler and "Kernaussage 5 verweist auf Unbekanntes: Abschnitt 9" in fehler


def _daten():
    return {"kennzahlen": {"median": 57.534}, "merkmale": [{"nr": 1, "text": "Pegelsprung um 6,2 dB"}],
            "stoerbilder": [{"kennung": "A"}]}


def _antwort(zahl="57,5"):
    e = lambda text, **v: {"text": text, "merkmale": [], "stoerbilder": [], "abschnitte": [], **v}  # noqa: E731
    return {"kernaussagen": [e(f"Der DCF77-Median liegt bei {zahl} dB(µV/m).", abschnitte=["4.1"]),
                             e("Ein Pegelsprung um 6,2 dB fällt auf.", merkmale=[1]), e("Ein Störbild ist erkannt.", stoerbilder=["A"])],
            "interpretation": [e("Die Messung ist plausibel.", abschnitte=["7"])]}


def test_verworfen_und_neu_erzeugt(monkeypatch):
    from enams.bericht import ki
    anfragen = []

    def anfrage(p, system, nutzer):
        anfragen.append(nutzer)
        return {"antwort": _antwort("59,1" if len(anfragen) == 1 else "57,5"), "modell": "claude-test", "request_id": "req_1",
                "stop_reason": "end_turn", "tokens_ein": 10, "tokens_aus": 5}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    r = ki.interpretiere(_daten(), {"sprachmodell": {"modell": "claude-test"}}, _abschnitte())
    assert r.verfuegbar and len(anfragen) == 2
    assert "verworfen" in anfragen[1] and "59,1" in anfragen[1] and "verworfen" not in anfragen[0]
    assert r.kernaussagen[0]["verweise"] == [{"text": "Abschnitt 4.1", "href": "#dcf77"}]
    assert r.kernaussagen[1]["verweise"] == [{"text": "Merkmal 1", "href": "#merkmal-1"}]
    assert [v["verworfen"] != [] for v in r.protokoll["versuche"]] == [True, False]
    assert r.protokoll["modell"] == "claude-test" and r.protokoll["eingabe"] == _daten()


def test_ausfall_ohne_wiederholung_bei_fehlendem_zugang(monkeypatch):
    from enams.bericht import ki
    aufrufe = []

    def anfrage(p, system, nutzer):
        aufrufe.append(1)
        raise ki.KIFehler("kein Zugang zum Sprachmodell: …", endgueltig=True)
    monkeypatch.setattr(ki, "anfrage", anfrage)
    r = ki.interpretiere(_daten(), {}, _abschnitte())
    assert not r.verfuegbar and len(aufrufe) == 1 and "kein Zugang" in r.grund
    monkeypatch.setattr(ki, "anfrage", lambda *a: {"antwort": _antwort("99,9"), "modell": "m"})
    r = ki.interpretiere(_daten(), {"sprachmodell": {"versuche": 2}}, _abschnitte())
    assert not r.verfuegbar and len(r.protokoll["versuche"]) == 2 and "99,9" in r.grund
    assert not ki.interpretiere(_daten(), {"sprachmodell": {"aktiv": False}}, _abschnitte()).verfuegbar


def test_bericht_mit_ki_texten(tmp_path, monkeypatch):
    """Synthetischer Bericht: KI-Texte blau mit Verweisen, Modell in Abschnitt 3, Eingabe ohne Personen im Protokoll."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=1)
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    cfg["wetter"]["aktiv"] = False
    gesehen = {}

    def anfrage(p, system, nutzer):
        daten = json.loads(nutzer.split("\n", 1)[1])
        gesehen.update(daten)
        nr = daten["merkmale"][0]["nr"]
        e = lambda text, **v: {"text": text, "merkmale": [], "stoerbilder": [], "abschnitte": [], **v}  # noqa: E731
        return {"antwort": {"kernaussagen": [e("Kernaussage eins.", merkmale=[nr]), e("Kernaussage zwei.", abschnitte=["6.1"]),
                                             e("Kernaussage drei.", abschnitte=["Anhang B"])],
                            "interpretation": [e("Erster Absatz der Interpretation."), e("Zweiter Absatz.")]},
                "modell": "claude-test", "request_id": "req_1", "stop_reason": "end_turn", "tokens_ein": 1, "tokens_aus": 1}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "berichte", cfg=cfg, baender=["80 m"],
                        formular={"verantwortlich": "DL0TST"}, rohdaten_zip=False, pdf=False))
    html = e.dateien["html"].read_text(encoding="utf-8")
    zusammenfassung = html.split('id="zusammenfassung"')[1].split('id="abschnitt-2"')[0]
    assert '<ul class="ki-liste" data-herkunft="ki">' in zusammenfassung and "Kernaussage zwei." in zusammenfassung
    assert '(siehe <a href="#kennzahlen-baender">Abschnitt 6.1</a>)' in zusammenfassung
    assert '<a href="#merkmalsverzeichnis">Anhang B</a>' in zusammenfassung and 'href="#merkmal-' in zusammenfassung
    assert '<tr id="merkmal-1">' in html
    bewertung = html.split('id="abschnitt-7"')[1].split('id="abschnitt-8"')[0]
    assert '<p data-herkunft="ki">Erster Absatz der Interpretation.' in bewertung and "Interpretation nicht verfügbar" not in html
    assert "<td>Sprachmodell</td><td>claude-test</td>" in html and "In dieser Version des Berichts sind keine" not in html
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["ki"]["verfuegbar"] and protokoll["ki"]["modell"] == "claude-test"
    assert "DL0TST" not in json.dumps(gesehen) and "bericht_id" not in json.dumps(gesehen)
    assert gesehen["kennzahlen"]["messungen"] == e.kennzahlen.messungen
    assert "6.3" in gesehen["abschnitte"]                                  # Störbilder bei einem Band: Abschnitt 6.3


def test_bericht_ohne_ki_ruft_kein_modell(tmp_path, monkeypatch):
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=1)
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    cfg["wetter"]["aktiv"] = False
    monkeypatch.setattr(ki, "anfrage", lambda *a: pytest.fail("Sprachmodell darf nicht aufgerufen werden"))
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "berichte", cfg=cfg, baender=["80 m"],
                        rohdaten_zip=False, pdf=False, ki=False))
    html = e.dateien["html"].read_text(encoding="utf-8")
    assert html.count("Interpretation nicht verfügbar") == 2 and "In dieser Version des Berichts sind keine" in html
    assert json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))["ki"]["verfuegbar"] is False
