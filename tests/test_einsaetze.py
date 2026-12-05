"""Berichtszeitraum über mehrere Einsätze: je Einsatz ein eigener Bericht mit den Angaben aus dem Gerätebuch."""
import datetime as dt, json, types, uuid
import pytest

UTC = dt.timezone.utc


def _t(tag, stunde=0):
    return dt.datetime(2026, 11, tag, stunde, tzinfo=UTC) if tag <= 30 else dt.datetime(2026, 12, tag - 30, stunde, tzinfo=UTC)


def _tage(von, bis):
    return [_t(von).date() + dt.timedelta(days=i) for i in range(bis - von + 1)]


GERAETEBUCH = {"station": {"id": 332}, "einsaetze": [
    {"station": 332, "von": _t(16), "bis": _t(30, 6), "standort": "Bayreuth", "lat": 49.9, "lon": 11.6, "land": "DE"},
    {"station": 332, "von": _t(30, 6), "bis": None, "standort": "Kassel", "lat": 51.3, "lon": 9.5, "land": "DE"},
]}


def test_einsatz_abschnitte():
    from enams.quellen.geraetebuch import einsatz_abschnitte
    a = einsatz_abschnitte(GERAETEBUCH, _tage(14, 32))                    # 14.11.–02.12.
    assert [(x["einsatz"] and x["einsatz"]["standort"], x["tage"][0], x["tage"][-1]) for x in a] == [
        (None, _t(14).date(), _t(15).date()),
        ("Bayreuth", _t(16).date(), _t(30).date()),                       # Wechsel 30.11. 06:00: Tag in beiden Berichten
        ("Kassel", _t(30).date(), _t(32).date())]
    assert a[1]["teiltage"] == [_t(30).date()] and a[2]["teiltage"] == [_t(30).date()]
    assert [x["einsatz"] for x in einsatz_abschnitte({"einsaetze": []}, _tage(14, 15))] == [None]


def test_bis_ohne_uhrzeit_zaehlt_einschliesslich():
    from enams.quellen.geraetebuch import einsatz_abschnitte, einsatz_fuer
    gb = {"einsaetze": [{"von": _t(16), "bis": _t(20), "standort": "A"}, {"von": _t(20), "bis": _t(22), "standort": "B"},
                        {"von": _t(25), "bis": None, "standort": "C"}]}
    a = einsatz_abschnitte(gb, _tage(16, 26))
    assert [(x["einsatz"] and x["einsatz"]["standort"], x["tage"][0].day, x["tage"][-1].day, [t.day for t in x["teiltage"]])
            for x in a] == [("A", 16, 20, [20]), ("B", 20, 22, [20]), (None, 23, 24, []), ("C", 25, 26, [])]
    assert einsatz_fuer(gb, _t(20, 12))["standort"] == "A" and einsatz_fuer(gb, _t(22, 23))["standort"] == "B"
    assert einsatz_fuer(gb, _t(23, 1)) is None


@pytest.fixture
def aufruf(tmp_path, monkeypatch):
    """enams.bericht ohne echte Berichtserzeugung: liefert die Aufträge und die Ausgabe."""
    from enams.bericht import __main__ as cli
    from enams.quellen import geraetebuch as gb
    (tmp_path / "ENAMS_Geraetebuch.ods").write_bytes(b"")
    monkeypatch.setattr(gb, "lese_geraetebuch", lambda pfad: GERAETEBUCH)
    auftraege = []

    def erzeuge(auftrag, fortschritt):
        auftraege.append(auftrag)
        kz = types.SimpleNamespace(merkmale_je_schwere={"fehler": 0, "warnung": 0, "info": 0}, abdeckung=1.0)
        return types.SimpleNamespace(bericht_id=uuid.uuid4(), version=auftrag.version, merkmale=[], kennzahlen=kz, dateien={})
    monkeypatch.setattr(cli, "erzeuge", erzeuge)

    def starte(*argumente):
        auftraege.clear()
        rc = cli.main(["--tageszips", str(tmp_path), "--ausgabe", str(tmp_path / "berichte"), *argumente])
        return rc, list(auftraege)
    return starte


def test_je_einsatz_ein_bericht(aufruf, capsys):
    rc, auftraege = aufruf("--von", "2026-11-14", "--bis", "2026-12-02")
    assert rc == 0
    assert [(x.von, x.bis, x.einsatz["standort"]) for x in auftraege] == [
        (_t(16).date(), _t(30).date(), "Bayreuth"), (_t(30).date(), _t(32).date(), "Kassel")]
    aus = capsys.readouterr()
    assert "14.11.–15.11.2026: kein Einsatz im Gerätebuch – nicht ausgewertet" in aus.out
    assert "Der 30.11.2026 gehört zu den Berichten Bayreuth und Kassel" in aus.err


def test_ein_einsatz_wie_bisher(aufruf):
    rc, auftraege = aufruf("--von", "2026-11-23", "--bis", "2026-11-29")
    assert rc == 0 and len(auftraege) == 1 and auftraege[0].einsatz["standort"] == "Bayreuth"
    assert (auftraege[0].von, auftraege[0].bis) == (_t(23).date(), _t(29).date())


def test_kein_einsatz_und_neue_version(aufruf, capsys, tmp_path):
    rc, auftraege = aufruf("--von", "2026-11-01", "--bis", "2026-11-15")
    assert rc == 1 and auftraege == [] and "Kein Einsatz im Gerätebuch" in capsys.readouterr().err
    bid = uuid.uuid4()
    vorgaenger = tmp_path / "v1_Protokoll.json"
    vorgaenger.write_text(json.dumps({"bericht_id": str(bid), "version": 1, "zeitraum": ["2026-11-14", "2026-12-02"]}))
    rc, auftraege = aufruf("--bericht-id", str(bid), "--vorgaenger", str(vorgaenger), "-m", "x")   # Zeitraum der Vorgängerin
    assert rc == 1 and auftraege == [] and "mehrere Einsätze" in capsys.readouterr().err
    rc, auftraege = aufruf("--bericht-id", str(bid), "--vorgaenger", str(vorgaenger), "-m", "x", "--von", "2026-11-16", "--bis", "2026-11-29")
    assert rc == 0 and len(auftraege) == 1 and auftraege[0].version == 2


def test_ohne_geraetebuch_ein_bericht(aufruf, tmp_path):
    (tmp_path / "ENAMS_Geraetebuch.ods").unlink()
    rc, auftraege = aufruf("--von", "2026-11-14", "--bis", "2026-12-02")
    assert rc == 0 and len(auftraege) == 1 and auftraege[0].einsatz is None
