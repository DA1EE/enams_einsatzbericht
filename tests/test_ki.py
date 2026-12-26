"""KI-Interpretation: Zahlen- und Verweisprüfung, Neuversuch, Ausfall und Darstellung im Bericht.
Das Sprachmodell wird immer ersetzt (ki.anfrage); kein Test ruft das Internet ab."""
import datetime as dt, json
import pytest
from conftest import WURZEL

UTC = dt.timezone.utc


def _abschnitte():
    from enams.bericht import ki
    return ki.abschnitte("3.3")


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
    antwort = {"kernaussagen": [gut, {**gut, "merkmale": [], "stoerbilder": ["A"]}, {**gut, "merkmale": [], "abschnitte": ["6.1"]}],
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
    return {"kernaussagen": [e(f"Der DCF77-Median liegt bei {zahl} dB(µV/m).", abschnitte=["6.1"]),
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
    r = ki.interpretiere(_daten(), {"language_model": {"model": "claude-test"}}, _abschnitte())
    assert r.verfuegbar and len(anfragen) == 2
    assert "verworfen" in anfragen[1] and "59,1" in anfragen[1] and "verworfen" not in anfragen[0]
    assert r.kernaussagen[0]["verweise"] == [{"text": "Abschnitt 6.1", "href": "#dcf77"}]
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
    r = ki.interpretiere(_daten(), {"language_model": {"attempts": 2}}, _abschnitte())
    assert not r.verfuegbar and len(r.protokoll["versuche"]) == 2 and "99,9" in r.grund
    assert not ki.interpretiere(_daten(), {"language_model": {"enabled": False}}, _abschnitte()).verfuegbar


def test_bericht_mit_ki_texten(tmp_path, monkeypatch, ohne_diagramme):
    """Synthetischer Bericht: KI-Texte blau mit Verweisen, Modell in Abschnitt 5, Eingabe ohne Personen im Protokoll."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=1)
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    cfg["weather"]["enabled"] = False
    gesehen = {}

    def anfrage(p, system, nutzer):
        daten = json.loads(nutzer.split("\n", 1)[1])
        gesehen.update(daten)
        nr = daten["merkmale"][0]["nr"]
        e = lambda text, **v: {"text": text, "merkmale": [], "stoerbilder": [], "abschnitte": [], **v}  # noqa: E731
        return {"antwort": {"kernaussagen": [e("Kernaussage eins.", merkmale=[nr]), e("Kernaussage zwei.", abschnitte=["3.1"]),
                                             e("Kernaussage drei.", abschnitte=["Anhang B"])],
                            "interpretation": [e("Erster Absatz der Interpretation."), e("Zweiter Absatz.")]},
                "modell": "claude-test", "request_id": "req_1", "stop_reason": "end_turn", "tokens_ein": 1, "tokens_aus": 1}
    monkeypatch.setattr(ki, "anfrage", anfrage)
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "berichte", cfg=cfg, baender=["80 m"],
                        formular={"durchfuehrung": "DL0TST"}, rohdaten_zip=False, pdf=False))
    html = e.dateien["html"].read_text(encoding="utf-8")
    zusammenfassung = html.split('id="zusammenfassung"')[1].split('id="inhalt"')[0]
    assert '<ul class="ki-liste" data-herkunft="ki">' in zusammenfassung and "Kernaussage zwei." in zusammenfassung
    assert '(siehe <a href="#kennzahlen-baender">Abschnitt 3.1</a>)' in zusammenfassung
    anhang_name = e.dateien["anhang_html"].name                             # Merkmale und Anhänge im Anhang-Dokument
    assert f'<a href="{anhang_name}#merkmalsverzeichnis">Anhang B</a>' in zusammenfassung
    assert f'href="{anhang_name}#merkmal-' in zusammenfassung
    assert '<tr id="merkmal-1">' in e.dateien["anhang_html"].read_text(encoding="utf-8")
    bewertung = html.split('id="abschnitt-4"')[1].split('id="abschnitt-5"')[0]
    assert '<p data-herkunft="ki">Erster Absatz der Interpretation.' in bewertung and "Interpretation nicht verfügbar" not in html
    assert "<td>Sprachmodell (Anthropic, Cloud)</td><td>claude-test</td>" in html and "In dieser Version des Berichts sind keine" not in html
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["ki"]["verfuegbar"] and protokoll["ki"]["modell"] == "claude-test"
    assert "DL0TST" not in json.dumps(gesehen) and "bericht_id" not in json.dumps(gesehen)
    assert gesehen["kennzahlen"]["messungen"] == e.kennzahlen.messungen
    assert "3.3" in gesehen["abschnitte"]                                  # Störbilder bei einem Band: Abschnitt 3.3
    # negative Ergebnisse: gelaufene Prüfungen ohne Merkmal, ohne die Eingriffswirkung (keine Eingriffe)
    ohne = {o["kategorie"]: o for o in gesehen["ohne_befund"]}
    gefunden = {m["kategorie"] for m in gesehen["merkmale"]}
    assert ohne and not set(ohne) & gefunden and "EINGRIFF_WIRKUNG" not in ohne and "NUTZSIGNAL_FT8" not in ohne
    assert ohne["GESCHALTETER_BREITBANDSTOERER"]["geprueft_durch"].startswith("aenderung ")
    assert ohne["GESCHALTETER_BREITBANDSTOERER"]["verfahren"]
    # ein Tag ist für Tagesgang, Wochengang, Streuung und Stufen zu kurz, ein Band für Kanten und Breitband-Ereignisse zu
    # schmal: nicht geprüft statt kein Befund
    nicht = {n["kategorie"]: n["grund"] for n in gesehen["nicht_geprueft"]}
    assert not set(nicht) & set(ohne) and not set(nicht) & gefunden
    assert {"SOLAR_WECHSELRICHTER", "WOCHENMUSTER", "ERHOEHTE_STREUUNG", "PEGELSPRUNG_DAUERHAFT", "SYSTEMATISCHE_LUECKE",
            "PLATEAU_KANTEN", "BREITBAND_EREIGNIS"} <= set(nicht)
    assert nicht["SOLAR_WECHSELRICHTER"] == "zu kurzer Zeitraum: Tage mit genug Messwerten 1, nötig 3"


def test_executive_summary_hoechstens_eine_seite(tmp_path, monkeypatch, ohne_diagramme):
    """Lange Kernaussagen: Die Executive Summary wird im PDF kompakter gesetzt, bis sie auf eine Seite passt (Seite 2)."""
    from enams.bericht import erzeugen, ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=1)
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    cfg["weather"]["enabled"] = False
    satz = ("Eine sehr ausführliche Kernaussage mit vielen Nebensätzen, die das Sprachmodell trotz der Regel "
            "„genau ein kurzer Satz“ geschrieben hat, damit die Seite voll wird, ") * 5
    lang = {"text": satz + "Ende.", "merkmale": [], "stoerbilder": [], "abschnitte": ["3.1"]}
    monkeypatch.setattr(ki, "anfrage", lambda p, s, n: {
        "antwort": {"kernaussagen": [lang] * 5, "interpretation": [{**lang, "abschnitte": []}] * 2},
        "modell": "claude-test", "request_id": "r", "stop_reason": "end_turn", "tokens_ein": 1, "tokens_aus": 1})
    seiten = []
    zaehlen = erzeugen.summary_seiten
    monkeypatch.setattr(erzeugen, "summary_seiten", lambda html: seiten.append(zaehlen(html)) or seiten[-1])
    hinweise = []
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "berichte", cfg=cfg, baender=["80 m"],
                        rohdaten_zip=False, pdf=True), fortschritt=hinweise.append)
    assert seiten[0] > 1 and seiten[-1] == 1 and not any("Executive Summary" in h for h in hinweise)
    html = e.dateien["html"].read_text(encoding="utf-8")                   # HTML ohne Seiten: normale Dichte
    assert '<section class="kapitel summary" id="zusammenfassung">' in html
    assert html.index('id="zusammenfassung"') < html.index('id="inhalt"') < html.index('id="abschnitt-2"')
    summary = html.split('id="zusammenfassung"')[1].split('id="inhalt"')[0]
    assert "<h1>Executive Summary</h1>" in summary and "DCF77" not in summary
    assert '<table class="summary-median"' in summary and "<th>Nacht</th>" in summary and "Farbskala wie in den Wasserfalldiagrammen" in summary


def test_bericht_ohne_ki_ruft_kein_modell(tmp_path, monkeypatch, ohne_diagramme):
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=1)
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    cfg["weather"]["enabled"] = False
    monkeypatch.setattr(ki, "anfrage", lambda *a: pytest.fail("Sprachmodell darf nicht aufgerufen werden"))
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "berichte", cfg=cfg, baender=["80 m"],
                        rohdaten_zip=False, pdf=False, ki=False))
    html = e.dateien["html"].read_text(encoding="utf-8")
    assert html.count("Interpretation nicht verfügbar") == 2 and "In dieser Version des Berichts sind keine" in html
    assert json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))["ki"]["verfuegbar"] is False


class _OllamaAntwort:
    def __init__(self, daten, headers=None):
        self.daten = json.dumps(daten).encode()
        self.headers = headers or {}

    def read(self):
        return self.daten

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_ollama_anfrage_schema_kontext_und_fehler(monkeypatch):
    """Ollama: /api/chat mit JSON-Schema, Kontextlänge passend zur Eingabe, Abbruch bei fehlendem Modell."""
    import io, urllib.error
    from enams.bericht import ki
    gesendet = []

    def urlopen(anf, timeout):
        gesendet.append((anf.full_url, json.loads(anf.data), timeout))
        return _OllamaAntwort({"model": "qwen-test", "done_reason": "stop", "prompt_eval_count": 900, "eval_count": 300,
                               "message": {"role": "assistant", "content": json.dumps(_antwort())}})
    monkeypatch.setattr(ki.urllib.request, "urlopen", urlopen)
    cfg = {"language_model": {"provider": "ollama", "url": "http://127.0.0.1:11435/", "model": "qwen-test", "think": False,
                            "max_tokens": 6000, "timeout_s": 3600}}
    r = ki.interpretiere(_daten(), cfg, _abschnitte())
    assert r.verfuegbar and r.protokoll["modell"] == "qwen-test" and r.protokoll["anbieter_text"] == "lokal, Ollama"
    url, body, timeout = gesendet[0]
    assert url == "http://127.0.0.1:11435/api/chat" and timeout == 3600 and body["stream"] is False
    assert body["format"] == ki.SCHEMA and body["think"] is False and body["options"]["num_predict"] == 6000
    assert body["options"]["num_ctx"] % 4096 == 0 and body["options"]["num_ctx"] >= 6000 + len(body["messages"][1]["content"]) / 2.5
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert r.protokoll["versuche"][0]["num_ctx"] == body["options"]["num_ctx"] and "effort" not in r.protokoll

    def fehlt(anf, timeout):
        gesendet.append(1)
        raise urllib.error.HTTPError(anf.full_url, 404, "Not Found", {}, io.BytesIO(b'{"error":"model \'x\' not found"}'))
    monkeypatch.setattr(ki.urllib.request, "urlopen", fehlt)
    gesendet.clear()
    r = ki.interpretiere(_daten(), cfg, _abschnitte())
    assert not r.verfuegbar and len(gesendet) == 1 and "model 'x' not found" in r.grund

    def aus(anf, timeout):
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    monkeypatch.setattr(ki.urllib.request, "urlopen", aus)
    r = ki.interpretiere(_daten(), cfg, _abschnitte())
    assert not r.verfuegbar and "nicht erreichbar" in r.grund and len(r.protokoll["versuche"]) == 1


def test_mehrere_modelle_auswahl_und_zugang():
    """language_model.models: Auswahl per Name (Default auswahl), Zugang je Anbieter, Kommentare (_…) ignoriert,
    alte flache Form als Modell „standard“, unbekannter Name als endgültiger Fehler."""
    from enams.bericht import ki
    from enams.konfig import lade
    cfg = lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)
    assert set(ki.modelle(cfg)) == {"claude", "chatgpt"} and ki.parameter(cfg)["name"] == "claude"
    sm = cfg["language_model"]
    sm["default"] = "lokal"
    sm["access"]["ollama"]["url"] = "http://127.0.0.1:11435"
    sm["access"]["anthropic"]["api_key"] = "test-schluessel"          # Testwert, geheimnis-pruefung: ignorieren
    sm["models"].update(lokal={"provider": "ollama", "model": "qwen-test", "think": False, "_note": "Kommentar"},
                         _excluded={"phi:latest": "Kontext zu klein"})
    p = ki.parameter(cfg)
    assert (p["name"], p["provider"], p["model"], p["url"], p["think"]) == ("lokal", "ollama", "qwen-test",
                                                                              "http://127.0.0.1:11435", False)
    assert p["max_tokens"] == 4096 and "_note" not in p and "api_key" not in p    # Schlüssel nur für seinen Anbieter
    c = ki.parameter(cfg, "claude")
    assert c["api_key"] == "test-schluessel" and c["effort"] == "high" and "url" not in c
    assert ki.parameter(cfg, "chatgpt")["url"] == "https://api.openai.com/v1"
    assert "_excluded" not in ki.modelle(cfg)
    liste = ki.modell_liste(cfg)
    assert "* lokal" in liste and "phi:latest" in liste and "Kontext zu klein" in liste
    with pytest.raises(ki.KIFehler, match="nicht konfiguriert"):
        ki.parameter(cfg, "gibt-es-nicht")
    r = ki.interpretiere(_daten(), cfg, _abschnitte(), modell="gibt-es-nicht")
    assert not r.verfuegbar and "gibt-es-nicht" in r.grund
    sm["models"]["lokal"]["provider"] = "unbekannt"
    with pytest.raises(ki.KIFehler, match="nicht unterstützt"):
        ki.parameter(cfg)
    alt = {"language_model": {"provider": "ollama", "model": "qwen-alt", "url": "http://x:1", "attempts": 2}}
    p = ki.parameter(alt)
    assert (p["name"], p["model"], p["url"], p["attempts"]) == ("standard", "qwen-alt", "http://x:1", 2)


def test_openai_anfrage_schema_und_fehler(monkeypatch):
    """ChatGPT: /chat/completions mit json_schema (strict), Schlüssel als Bearer, Protokoll; Abbruch bei 401."""
    import io, urllib.error
    from enams.bericht import ki
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    gesendet = []

    def urlopen(anf, timeout):
        gesendet.append((anf.full_url, json.loads(anf.data), anf.get_header("Authorization"), timeout))
        return _OllamaAntwort({"model": "gpt-test-2026", "usage": {"prompt_tokens": 900, "completion_tokens": 300},
                               "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "refusal": None,
                                                                                 "content": json.dumps(_antwort())}}]},
                              headers={"x-request-id": "req_oa"})
    monkeypatch.setattr(ki.urllib.request, "urlopen", urlopen)
    cfg = {"language_model": {"default": "gpt", "access": {"openai": {"api_key": "sk-test"}},   # Testwert, geheimnis-pruefung: ignorieren
                            "models": {"gpt": {"provider": "openai", "model": "gpt-test", "effort": "low"}}}}
    r = ki.interpretiere(_daten(), cfg, _abschnitte())
    assert r.verfuegbar and r.protokoll["anbieter_text"] == "OpenAI, Cloud" and r.protokoll["auswahl"] == "gpt"
    assert r.protokoll["modell"] == "gpt-test-2026" and r.protokoll["versuche"][0]["request_id"] == "req_oa"
    url, body, auth, timeout = gesendet[0]
    assert url == "https://api.openai.com/v1/chat/completions" and auth == "Bearer sk-test" and timeout == 300
    assert body["response_format"]["json_schema"]["schema"] == ki.SCHEMA and body["response_format"]["json_schema"]["strict"]
    assert body["reasoning_effort"] == "low" and body["max_completion_tokens"] == 16000
    assert "sk-test" not in json.dumps(r.protokoll)

    def abgelehnt(anf, timeout):
        gesendet.append(1)
        raise urllib.error.HTTPError(anf.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"bad key"}}'))
    monkeypatch.setattr(ki.urllib.request, "urlopen", abgelehnt)
    gesendet.clear()
    r = ki.interpretiere(_daten(), cfg, _abschnitte())
    assert not r.verfuegbar and len(gesendet) == 1 and "API-Schlüssel" in r.grund
    del cfg["language_model"]["access"]
    r = ki.interpretiere(_daten(), cfg, _abschnitte())
    assert not r.verfuegbar and "kein API-Schlüssel" in r.grund


def test_rural_im_text_ohne_vorzeichen():
    """Fließtext: negativer Abstand zu Rural als „unter Rural“; die Zahlenprüfung der KI akzeptiert den Betrag."""
    from enams.bericht import ki
    from enams.bericht.erzeugen import _umgebung
    rural = _umgebung().filters["rural"]
    assert rural(-0.36) == "0,4 dB unter Rural" and rural(11.85) == "11,8 dB über Rural" and rural(-0.36, 2) == "0,36 dB unter Rural"
    assert rural(-0.04) == "0,0 dB über Rural" and rural(None) == "–"
    assert ki.fremde_zahlen("Der Rauschboden liegt 0,36 dB unter Rural.", ki.erlaubte_zahlen({"kategorie_median": -0.36})) == []
    assert "dB unter Rural" in ki.SYSTEM
