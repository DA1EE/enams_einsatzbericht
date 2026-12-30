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


def test_ende_ist_ausschliesslich():
    """Ende laut App ausschließlich (G.3): „bis 20.11. 00:00“ endet vor dem 20.11.; reines Datum steht als …T23:59:59Z."""
    from enams.quellen.geraetebuch import einsatz_abschnitte, einsatz_fuer
    tagesende = dt.datetime(2026, 11, 22, 23, 59, 59, tzinfo=UTC)
    gb = {"einsaetze": [{"von": _t(16), "bis": _t(20), "standort": "A"}, {"von": _t(20), "bis": tagesende, "standort": "B"},
                        {"von": _t(25), "bis": None, "standort": "C"}]}
    a = einsatz_abschnitte(gb, _tage(16, 26))
    assert [(x["einsatz"] and x["einsatz"]["standort"], x["tage"][0].day, x["tage"][-1].day, [t.day for t in x["teiltage"]])
            for x in a] == [("A", 16, 19, []), ("B", 20, 22, []), (None, 23, 24, []), ("C", 25, 26, [])]
    assert einsatz_fuer(gb, _t(19, 23))["standort"] == "A" and einsatz_fuer(gb, _t(20))["standort"] == "B"
    assert einsatz_fuer(gb, _t(22, 23))["standort"] == "B" and einsatz_fuer(gb, _t(23, 1)) is None


HEUTE = _t(33).date()                                                     # Donnerstag, 03.12.2026


def test_einsatz_waehlen():
    from enams.quellen.geraetebuch import waehle_einsatz, einsatz_tage
    w = lambda text: waehle_einsatz(GERAETEBUCH, text, HEUTE)["standort"]  # noqa: E731
    assert [w("1"), w("2"), w("kassel"), w(" Bay "), w("latest")] == ["Bayreuth", "Kassel", "Kassel", "Bayreuth", "Kassel"]
    with pytest.raises(ValueError, match=r"Nummer 3 gibt es nicht(.|\n)* 2  30.11.2026 – laufend     Kassel"):
        w("3")
    with pytest.raises(ValueError, match="Kein Einsatz mit Standort „Bonn“"):
        w("Bonn")
    doppelt = {"einsaetze": GERAETEBUCH["einsaetze"] + [{"von": _t(1), "bis": _t(5), "standort": "Kassel"}]}
    with pytest.raises(ValueError, match="passt zu 2 Einsätzen"):
        waehle_einsatz(doppelt, "Kassel", HEUTE)
    assert waehle_einsatz(doppelt, "latest", HEUTE)["von"] == _t(30, 6)                 # nach Beginn, nicht nach Zeile
    bayreuth, kassel = GERAETEBUCH["einsaetze"]
    assert einsatz_tage(bayreuth, HEUTE) == (_t(16).date(), _t(30).date())            # Bis mit Uhrzeit: bis zu diesem Tag
    assert einsatz_tage(kassel, HEUTE) == (_t(30).date(), HEUTE)                      # laufend: bis heute
    assert einsatz_tage({"von": _t(1), "bis": _t(20)}, HEUTE) == (_t(1).date(), _t(19).date())   # Ende 00:00 ausschließlich
    tagesende = dt.datetime(2026, 11, 20, 23, 59, 59, tzinfo=UTC)                                 # reines Datum in der App
    assert einsatz_tage({"von": _t(1), "bis": tagesende}, HEUTE) == (_t(1).date(), _t(20).date())
    assert einsatz_tage({"von": _t(1), "bis": _t(40)}, HEUTE)[1] == HEUTE              # geplantes Ende in der Zukunft


def test_wochen_zeitraum():
    from enams.bericht.daten import wochen_zeitraum
    assert wochen_zeitraum(1, HEUTE) == (_t(30).date(), HEUTE)                        # Montag dieser Woche bis heute
    assert wochen_zeitraum(2, HEUTE) == (_t(23).date(), HEUTE)
    assert wochen_zeitraum(1, _t(30).date()) == (_t(30).date(), _t(30).date())        # Montag: nur heute
    with pytest.raises(ValueError):
        wochen_zeitraum(0, HEUTE)


@pytest.fixture
def aufruf(tmp_path, monkeypatch):
    """enams.bericht ohne echte Berichtserzeugung: liefert die Aufträge und die Ausgabe."""
    from enams.bericht import __main__ as cli
    from enams.quellen import geraetebuch as gb
    (tmp_path / "enams-logbook_332.json").write_text("{}")
    monkeypatch.setattr(gb, "lese_geraetebuch", lambda pfad: GERAETEBUCH)
    auftraege = []

    def erzeuge(auftrag, fortschritt):
        auftraege.append(auftrag)
        kz = types.SimpleNamespace(merkmale_je_schwere={"fehler": 0, "warnung": 0, "info": 0}, abdeckung=1.0, stoerbilder=5,
                                   stoerbilder_im_bericht=3)
        return types.SimpleNamespace(bericht_id=uuid.uuid4(), version=auftrag.version, merkmale=[], kennzahlen=kz, dateien={})
    monkeypatch.setattr(cli, "erzeuge", erzeuge)
    monkeypatch.setattr(cli, "_heute", lambda: HEUTE)

    def starte(*argumente):
        auftraege.clear()
        rc = cli.main(["--day-zips", str(tmp_path), "--output", str(tmp_path / "berichte"), *argumente])
        return rc, list(auftraege)
    return starte


def test_je_einsatz_ein_bericht(aufruf, capsys):
    rc, auftraege = aufruf("--from", "2026-11-14", "--to", "2026-12-02")
    assert rc == 0
    assert [(x.von, x.bis, x.einsatz["standort"]) for x in auftraege] == [
        (_t(16).date(), _t(30).date(), "Bayreuth"), (_t(30).date(), _t(32).date(), "Kassel")]
    aus = capsys.readouterr()
    assert "14.11.–15.11.2026: kein Einsatz im Gerätebuch – nicht ausgewertet" in aus.out
    assert "Der 30.11.2026 gehört zu den Berichten Bayreuth und Kassel" in aus.err
    assert aus.out.count("): 3 Störbilder, 2 weitere nur im Protokoll; insgesamt 0 Merkmale (") == 2


def test_ein_einsatz_wie_bisher(aufruf):
    rc, auftraege = aufruf("--from", "2026-11-23", "--to", "2026-11-29")
    assert rc == 0 and len(auftraege) == 1 and auftraege[0].einsatz["standort"] == "Bayreuth"
    assert (auftraege[0].von, auftraege[0].bis) == (_t(23).date(), _t(29).date())


def test_kein_einsatz_und_neue_version(aufruf, capsys, tmp_path):
    rc, auftraege = aufruf("--from", "2026-11-01", "--to", "2026-11-15")
    assert rc == 1 and auftraege == [] and "Kein Einsatz im Gerätebuch" in capsys.readouterr().err
    bid = uuid.uuid4()
    vorgaenger = tmp_path / "v1_Protokoll.json"
    vorgaenger.write_text(json.dumps({"bericht_id": str(bid), "version": 1, "zeitraum": ["2026-11-14", "2026-12-02"]}))
    rc, auftraege = aufruf("--report-id", str(bid), "--predecessor", str(vorgaenger), "-m", "x")   # Zeitraum der Vorgängerin
    assert rc == 1 and auftraege == [] and "mehrere Einsätze" in capsys.readouterr().err
    rc, auftraege = aufruf("--report-id", str(bid), "--predecessor", str(vorgaenger), "-m", "x", "--from", "2026-11-16", "--to", "2026-11-29")
    assert rc == 0 and len(auftraege) == 1 and auftraege[0].version == 2


def test_ohne_geraetebuch_ein_bericht(aufruf, tmp_path):
    (tmp_path / "enams-logbook_332.json").unlink()
    rc, auftraege = aufruf("--from", "2026-11-14", "--to", "2026-12-02")
    assert rc == 0 and len(auftraege) == 1 and auftraege[0].einsatz is None


def test_bericht_fuer_einsatz(aufruf, capsys):
    zeitraum = lambda auftraege: [(x.von, x.bis, x.einsatz["standort"]) for x in auftraege]  # noqa: E731
    rc, auftraege = aufruf("--deployment", "Bayreuth")
    assert rc == 0 and zeitraum(auftraege) == [(_t(16).date(), _t(30).date(), "Bayreuth")]
    rc, auftraege = aufruf("--deployment", "2")                              # laufend: bis heute, ohne Bayreuth am 30.11.
    assert rc == 0 and zeitraum(auftraege) == [(_t(30).date(), HEUTE, "Kassel")]
    rc, auftraege = aufruf("--deployment", "bayreuth", "--from", "2026-11-25")
    assert rc == 0 and zeitraum(auftraege) == [(_t(25).date(), _t(30).date(), "Bayreuth")]
    rc, auftraege = aufruf("--deployment", "Kassel", "--weeks", "2")       # auf den Einsatz begrenzt
    assert rc == 0 and zeitraum(auftraege) == [(_t(30).date(), HEUTE, "Kassel")]
    capsys.readouterr()
    rc, auftraege = aufruf("--deployment", "Kassel", "--from", "2026-11-01", "--to", "2026-11-20")
    assert rc == 1 and auftraege == [] and "außerhalb des Einsatzes Kassel" in capsys.readouterr().err
    rc, auftraege = aufruf("--deployment", "Bonn")
    assert rc == 1 and "1  16.11.2026 – 30.11.2026  Bayreuth" in capsys.readouterr().err
    rc, auftraege = aufruf("--deployments")
    assert rc == 0 and auftraege == [] and "2  30.11.2026 – laufend     Kassel" in capsys.readouterr().out


def test_bericht_fuer_wochen(aufruf, capsys):
    rc, auftraege = aufruf("--weeks")
    assert rc == 0 and [(x.von, x.bis, x.einsatz["standort"]) for x in auftraege] == [
        (_t(30).date(), _t(30).date(), "Bayreuth"), (_t(30).date(), HEUTE, "Kassel")]
    rc, auftraege = aufruf("--weeks", "2")
    assert rc == 0 and [(x.von, x.bis) for x in auftraege] == [(_t(23).date(), _t(30).date()), (_t(30).date(), HEUTE)]
    assert "KW 48–49" in capsys.readouterr().out
    rc, auftraege = aufruf("--weeks", "--from", "2026-11-23")
    assert rc == 2 and auftraege == []


def test_hinweis_nennt_die_grenzen_am_tag_des_wechsels(aufruf, capsys):
    aufruf("--from", "2026-11-29", "--to", "2026-12-01")
    err = capsys.readouterr().err
    assert "Der 30.11.2026 gehört zu den Berichten Bayreuth und Kassel (Wechsel des Einsatzes)" in err
    assert "Bayreuth bis 06:00 UTC, Kassel ab 06:00 UTC" in err
    aufruf("--deployment", "Kassel")
    err = capsys.readouterr().err
    assert "Am 30.11.2026 deckt der Einsatz Kassel nur einen Teil des Tages ab" in err and "nur Messungen ab 06:00 UTC" in err


def test_datenbank_nur_fuer_den_einsatz(aufruf, monkeypatch):
    """Gerätedaten und Gegenprobe erhalten den Einsatz und lassen damit Messungen vom anderen Standort weg."""
    from enams import abruf
    rufe = []
    monkeypatch.setattr(abruf, "abgleichen", lambda cfg, ordner, tage, station: 332)
    monkeypatch.setattr(abruf, "geraetedaten", lambda cfg, station, von, bis, einsatz: rufe.append((von, bis, einsatz["standort"])))
    monkeypatch.setattr(abruf, "gegenprobe", lambda cfg, station, von, bis, ordner, einsatz: rufe.append((von, bis, einsatz["standort"])))
    rc, _ = aufruf("--from-database", "--from", "2026-11-30", "--to", "2026-11-30")
    tag = _t(30).date()
    assert rc == 0 and rufe == [(tag, tag, "Bayreuth")] * 2 + [(tag, tag, "Kassel")] * 2
