"""Evaluation of the helpers: rounds with cases, comparison between rounds, verdicts, local server and its page."""
import datetime as dt, http.client, json, threading
from urllib.parse import urlencode
import numpy as np
import pytest
from conftest import WURZEL
from enams.merkmale import Merkmal

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 11, 23, tzinfo=UTC)


def _merkmal(beginn_h, dauer_h, von=14.0, bis=14.1, kategorie="RASTERSTOERER", **kz):
    a = T0 + dt.timedelta(hours=beginn_h)
    return Merkmal("x", "warnung", f"Merkmal {beginn_h}", [(a, a + dt.timedelta(hours=dauer_h))], kategorie=kategorie, helfer="raster",
                   helfer_version="0.9.0", von_mhz=von, bis_mhz=bis, kennzahlen=kz)


def _faelle(*merkmale, quelle=0, station=332):
    from enams.bewertung.speicher import merkmal_json
    return [{"quelle": quelle, "station": station, "merkmal": merkmal_json(f)} for f in merkmale]


def _runde(speicher, *merkmale):
    """Store a round as bereite_vor does, without running a helper."""
    from enams.bewertung.vorbereiten import ordne, vergleiche
    alt, neu = speicher.runden("raster"), _faelle(*merkmale)
    vergleiche(neu, speicher.faelle(alt[0]["id"]) if alt else [])
    return speicher.neue_runde("raster", "0.9.0", "0", "0", [{"station": 332, "standort": "Test", "von": "2026-11-23", "bis": "2026-11-24"}],
                               {}, ordne(neu))


@pytest.fixture
def speicher(tmp_path):
    from enams.bewertung.speicher import Speicher
    return Speicher(tmp_path / "b.sqlite")


def test_merkmal_hin_und_zurueck():
    from enams.bewertung.speicher import merkmal_aus, merkmal_json
    f = _merkmal(1, 2, abstand_khz=20.0)
    assert merkmal_aus(json.loads(json.dumps(merkmal_json(f)))) == f


def test_reihenfolge_mischt_einsaetze_und_laengen():
    """The first cases come from every deployment and contain the longest and the shortest one."""
    from enams.bewertung.vorbereiten import ordne, verteilt
    assert verteilt(1) == [0] and sorted(verteilt(23)) == list(range(23)) and verteilt(9)[:3] == [0, 8, 4]
    faelle = _faelle(*(_merkmal(i, i + 1) for i in range(10))) + _faelle(*(_merkmal(i, 1) for i in range(3)), quelle=1)
    geordnet = ordne(faelle)
    assert len(geordnet) == 13 and {f["quelle"] for f in geordnet[:2]} == {0, 1}
    assert [f["merkmal"]["text"] for f in geordnet if f["quelle"] == 0][:2] == ["Merkmal 9", "Merkmal 0"]
    assert ordne([]) == []


def test_naechste_runde_uebernimmt_nur_gleiche_urteile(speicher):
    """The same case keeps its verdict, a changed one has to be rated again, a vanished one is listed."""
    from enams.bewertung.vorbereiten import verschwunden
    _runde(speicher, _merkmal(0, 4), _merkmal(6, 4), _merkmal(12, 4), _merkmal(0, 4, 21.0, 21.1))
    for f in speicher.faelle(1):
        speicher.urteile(f["id"], "fehlalarm" if f["merkmal"]["text"] == "Merkmal 12" else "richtig", ["zeit_zu_kurz"], "", "n")
    _runde(speicher, _merkmal(0, 4), _merkmal(6, 8), _merkmal(20, 1))
    runden = speicher.runden("raster")
    assert [r["nummer"] for r in runden] == [2, 1]
    neu = {f["merkmal"]["text"]: f for f in speicher.faelle(runden[0]["id"])}
    assert (neu["Merkmal 0"]["vergleich"], neu["Merkmal 0"]["urteil"], neu["Merkmal 0"]["uebernommen"]) == ("gleich", "richtig", True)
    assert neu["Merkmal 0"]["abgrenzung"] == ["zeit_zu_kurz"] and neu["Merkmal 0"]["notiz"] == "n"
    assert (neu["Merkmal 6"]["vergleich"], neu["Merkmal 6"]["urteil"]) == ("geaendert", None) and neu["Merkmal 6"]["vorgaenger"]
    assert (neu["Merkmal 20"]["vergleich"], neu["Merkmal 20"]["vorgaenger"]) == ("neu", None)
    assert sorted((f["merkmal"]["text"], f["urteil"]) for f in verschwunden(speicher, runden)) == [("Merkmal 0", "richtig"), ("Merkmal 12", "fehlalarm")]
    speicher.urteile(neu["Merkmal 0"]["id"], "unklar", [], "", "")                         # own verdict replaces the one taken over
    assert not speicher.fall(neu["Merkmal 0"]["id"])["uebernommen"] and speicher.faelle(1)[0]["urteil"]


def test_andere_station_ist_ein_anderer_fall(speicher):
    from enams.bewertung.vorbereiten import vergleiche
    _runde(speicher, _merkmal(0, 4))
    neu = _faelle(_merkmal(0, 4), station=331) + _faelle(_merkmal(0, 4, kategorie="RUNDFUNK_RASTER"))
    vergleiche(neu, speicher.faelle(1))
    assert [f["vergleich"] for f in neu] == ["neu", "neu"]


def test_stand_und_naechster_schritt(speicher, cfg):
    """An overall verdict only counts for its own round; a mature helper stays due until it is switched on with version 1."""
    from enams.bewertung import stand, trefferquote
    aus = {"analysis": {"helpers": {}}}
    assert stand("raster", None, [], None, aus)["status"] == "offen"
    runde = {"id": _runde(speicher, _merkmal(0, 4), _merkmal(8, 4)), "nummer": 1}
    faelle = speicher.faelle(1)
    assert stand("raster", runde, faelle, None, aus)["schritt"] == "Fälle bewerten"
    reif = {"runde": 1, "urteil": "reif"}
    x = stand("raster", runde, faelle, reif, aus)
    assert x["status"] == "reif" and "1.0.0" in x["schritt"] and not x["eingeschaltet"]
    assert stand("dcf77", runde, faelle, reif, aus)["schritt"] == "Claude schaltet ihn ein"                # already version 1
    assert stand("dcf77", runde, faelle, reif, cfg)["schritt"] == "–"
    assert stand("raster", {**runde, "id": 2}, faelle, reif, aus)["status"] == "in Prüfung"
    urteile = ["richtig", "richtig", "unwichtig", "fehlalarm", "unklar", None]
    assert trefferquote([{"urteil": u} for u in urteile]) == 0.5 and trefferquote([{"urteil": "unklar"}]) is None


def test_reihenfolge_der_helfer():
    from enams.bewertung import reihenfolge
    from enams.helfer import alle
    assert reihenfolge()[:3] == ["luecken", "dcf77", "raster"] and reihenfolge()[-1] == "eingriffe" and set(reihenfolge()) == set(alle())


def test_kamm_an_den_linien_gemessen():
    """Thin lines do not show in the median of a band; measured on the lines they do."""
    from enams.bewertung.server import kammlinien, linienpegel
    f_hz = 14e6 + 305.0 * np.arange(400)
    d = np.zeros((400, 3))
    d[50::66, 1] = 10.0
    linien = list(f_hz[50::66])
    assert linienpegel(d, f_hz, linien).tolist() == [0, 10, 0] and linienpegel(d, f_hz, [x + 33 * 305 for x in linien]).tolist() == [0, 0, 0]
    f = _merkmal(0, 4, abstand_khz=20.0, linien_mhz=[14.02], je_tag={"2026-11-24": {"linien_mhz": [14.03]}})
    assert kammlinien(f, dt.date(2026, 11, 23)) == pytest.approx([14.02e6]) and kammlinien(f, dt.date(2026, 11, 24)) == pytest.approx([14.03e6])
    assert kammlinien(_merkmal(0, 4, kategorie="RUNDFUNK_RASTER", linien_mhz=[14.0]), dt.date(2026, 11, 23)) == []


def test_geraetebuch_ohne_einsatz_zaehlt_nicht(tmp_path):
    """The latest log with deployments counts; files of early versions of the app are skipped."""
    from enams.bewertung.vorbereiten import geraetebuecher
    from test_geraetebuch import gesamtexport
    alt, neu = gesamtexport(), gesamtexport()
    alt["created_utc"], neu["created_utc"], neu["deployments"] = "2026-12-10T10:00:00Z", "2026-12-20T10:00:00Z", []
    for name, d in (("enams-full_1.json", alt), ("enams-full_2.json", neu), ("enams-full_3.json", {"format": "enams-full/1"})):
        (tmp_path / name).write_text(json.dumps(d), encoding="utf-8")
    assert [p.name for p in geraetebuecher(tmp_path).values()] == ["enams-full_1.json"]


# ---------- Whole path: run the helper, server, page ----------

@pytest.fixture(scope="module")
def server(tmp_path_factory, cfg):
    """Round of the helper luecken on two synthetic days, the second one without its last hour and with a gap of 2 h before."""
    from enams.bewertung.server import Bewertung
    from enams.bewertung.speicher import Speicher
    from enams.bewertung.vorbereiten import bereite_vor
    from test_bericht import _tages_zip
    ordner = tmp_path_factory.mktemp("zips")
    _tages_zip(ordner, 999, T0.date(), seed=1)
    _tages_zip(ordner, 999, T0.date() + dt.timedelta(days=1), fehlend_ab=120, seed=2)
    aus = {**cfg, "analysis": {"helpers": {}, "interference_patterns": False}, "report": {**cfg["report"], "bands": ["80 m"]}}
    speicher = Speicher(tmp_path_factory.mktemp("db") / "b.sqlite")
    runden = bereite_vor(["luecken", "dcf77"], ordner, None, aus, speicher, melde=lambda text: None, prozesse=1)
    assert set(runden) == {"luecken", "dcf77"}                               # both with one load, although switched off
    s = Bewertung(ordner, aus, speicher, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown(); s.server_close()


def _anfrage(server, methode, pfad, daten=None, **kopf):
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)
    if daten is not None:
        kopf.setdefault("Content-Type", "application/json")
    c.request(methode, pfad, json.dumps(daten) if daten is not None else None, kopf)
    r = c.getresponse()
    inhalt = r.read()
    return r.status, json.loads(inhalt) if "json" in r.headers["Content-Type"] else inhalt


def test_seite_mit_faellen_und_messdaten(server):
    status, seite = _anfrage(server, "GET", "/")
    assert status == 200 and "<title>Bewertung" in seite.decode() and "http://" not in seite.decode().replace("http://www.w3.org/2000/svg", "")
    status, d = _anfrage(server, "GET", "/api/helfer/luecken")
    assert status == 200 and d["runde"]["nummer"] == 1 and {k["schluessel"] for k in d["kategorien"]} == {"KEINE_MESSDATEN", "NOCH_NICHT_ABGERUFEN",
                                                                                                          "SYSTEMATISCHE_LUECKE"}
    fall = d["faelle"][0]
    assert (fall["kategorie"], fall["station"], fall["urteil"], fall["art"]) == ("KEINE_MESSDATEN", 999, None, "datenqualitaet")
    fenster = fall["fenster"]
    assert fenster["frequenzen"][0]["lo"] == 66e3 and fenster["frequenzen"][0]["hi"] == 31.1e6                # a gap has no frequency
    q = {"station": 999, "von": fenster["zeiten"][0][0], "bis": fenster["zeiten"][0][1], "lo": 3.5e6, "hi": 3.8e6}
    status, k = _anfrage(server, "GET", "/api/kurven?" + urlencode({**q, "fall": fall["id"]}))
    assert status == 200 and any(k["fehlend"]) and not all(k["fehlend"]) and k["skala"] == [-5, 40]
    assert [w is None for w in k["bereich"]] == k["fehlend"] and k["aktiv"] is None and len(k["ruhe"]) == len(k["f"])
    for skala in ("", "angepasst"):
        status, bild = _anfrage(server, "GET", "/wasserfall.png?" + urlencode({**q, "skala": skala}))
        assert status == 200 and bild.startswith(b"\x89PNG")
    assert _anfrage(server, "GET", "/api/kurven?" + urlencode({**q, "skala": "angepasst"}))[1]["skala"] != [-5, 40]
    ohne = {**q, "von": "2026-12-20T00:00:00+00:00", "bis": "2026-12-21T00:00:00+00:00"}                      # day without a file
    assert _anfrage(server, "GET", "/api/kurven?" + urlencode(ohne))[1]["leer"] and _anfrage(server, "GET", "/wasserfall.png?" + urlencode(ohne))[0] == 200


def test_spektrum_zu_einem_zeitpunkt(server):
    """The values of one measurement, in the same blocks as the median spectra: the highest bin of each block counts."""
    import numpy as np
    from enams.referenz import db_ueber_rural
    q = {"station": 999, "von": "2026-11-24T18:00:00+00:00", "bis": "2026-11-25T00:00:00+00:00", "lo": 3.5e6, "hi": 3.8e6}
    k = _anfrage(server, "GET", "/api/kurven?" + urlencode(q))[1]
    hole = lambda zeit, **kw: _anfrage(server, "GET", "/api/spektrum?" + urlencode({**q, **kw, "zeit": zeit}))  # noqa: E731
    da, weg = k["fehlend"].index(False), k["fehlend"].index(True)
    status, x = hole(k["zeiten"][da])
    a = server.lies(q)
    soll = db_ueber_rural(a.rms[:, [da]].astype(float), a.f_hz, a.bin_breite_hz)[:, 0]
    assert status == 200 and x["zeit"] == k["zeiten"][da] and len(x["werte"]) == len(k["f"]) == a.f_hz.size
    assert np.allclose(x["werte"], soll, atol=0.006)
    assert hole(k["zeiten"][da].replace(":00+", ":59+"))[1] == x                                              # within the same measurement
    assert hole(k["zeiten"][weg])[1]["werte"] is None
    breit = hole(k["zeiten"][da], lo=1e6, hi=30e6)[1]["werte"]
    assert len(breit) <= 1000 and max(breit) >= max(x["werte"])                                                # no line is lost
    for zeit in ("2026-11-24T17:59:00+00:00", "2026-11-25T00:00:00+00:00", "morgen"):
        assert hole(zeit)[0] == 400


def test_dcf77_fenster_um_den_traeger():
    """Findings on DCF77 carry no or a narrow frequency range; the window shows the noise beside the carrier too."""
    from enams.bewertung.server import fenster
    from enams.pruefansicht import parameter
    f = _merkmal(3, 1, None, None, "REFERENZSENDER_AUS")
    w = fenster(f, parameter({}), (T0, T0 + dt.timedelta(days=1)))
    assert [(x["lo"], x["hi"], x["marken"]) for x in w["frequenzen"]] == [(66e3, 100e3, [77.5e3])] and len(w["zeiten"]) == 1


def test_eingaben_werden_gespeichert(server):
    faelle = _anfrage(server, "GET", "/api/helfer/luecken")[1]["faelle"]
    eingabe = {"fall": faelle[0]["id"], "urteil": "richtig", "abgrenzung": ["zeit_zu_lang"], "fehlende_daten": "Logbuch", "notiz": "ok"}
    assert _anfrage(server, "POST", "/api/urteil", eingabe)[0] == 200
    neu = _anfrage(server, "GET", "/api/helfer/luecken")[1]["faelle"][0]
    assert {s: neu[s] for s in eingabe if s != "fall"} == {s: x for s, x in eingabe.items() if s != "fall"}
    gap = faelle[0]["spans"][0]
    for von, bis, erkannt in ((gap[0], gap[1], [1]), ("2026-11-23 02:00", "2026-11-23 03:00", [])):
        assert _anfrage(server, "POST", "/api/uebersehen", {"helfer": "luecken", "station": "999", "von": von, "bis": bis, "lo": None, "hi": None,
                                                            "notiz": "x"})[0] == 200
        liste = _anfrage(server, "GET", "/api/helfer/luecken")[1]["uebersehen"]
        assert any(u["erkannt"] == erkannt for u in liste)
    stand = {x["name"]: x for x in _anfrage(server, "GET", "/api/uebersicht")[1]["helfer"]}["luecken"]
    assert (stand["uebersehen"], stand["bewertet"], stand["trefferquote"]) == (1, 1, 1.0)
    for u in liste:
        assert _anfrage(server, "POST", "/api/uebersehen/loeschen", {"helfer": "luecken", "id": u["id"]})[0] == 200
    assert _anfrage(server, "GET", "/api/helfer/luecken")[1]["uebersehen"] == []
    assert _anfrage(server, "POST", "/api/gesamturteil", {"helfer": "luecken", "urteil": "reif", "begruendung": "gut"})[0] == 200
    assert _anfrage(server, "GET", "/api/helfer/luecken")[1]["stand"]["status"] == "reif"


@pytest.mark.parametrize("pfad, daten", [
    ("urteil", {"fall": 1, "urteil": "vielleicht"}), ("urteil", {"fall": 9999, "urteil": "richtig"}), ("urteil", {"fall": 1, "abgrenzung": ["x"]}),
    ("gesamturteil", {"helfer": "luecken", "urteil": "gut"}), ("gesamturteil", {"helfer": "raster", "urteil": "reif"}),
    ("gesamturteil", {"helfer": "gibtsnicht", "urteil": "reif"}), ("anderes", {"helfer": "luecken"}),
    ("uebersehen", {"helfer": "luecken", "station": 1, "von": "2026-11-23 03:00", "bis": "2026-11-23 02:00"}),
    ("uebersehen", {"helfer": "luecken", "station": 1, "von": "gestern", "bis": "heute"}),
    ("uebersehen", {"helfer": "luecken", "station": 1, "von": "2026-11-23", "bis": "2026-11-24", "lo": 5, "hi": 4})])
def test_ungueltige_eingaben(server, pfad, daten):
    status, d = _anfrage(server, "POST", "/api/" + pfad, daten)
    assert status == 400 and d["fehler"]


def test_nur_dieser_rechner_und_diese_seite(server):
    """Other pages in the same browser must neither read nor change anything."""
    daten = {"fall": 1, "urteil": "fehlalarm"}
    assert _anfrage(server, "GET", "/api/uebersicht", Host="boese.example")[0] == 403
    assert _anfrage(server, "POST", "/api/urteil", daten, Origin="http://boese.example")[0] == 403
    assert _anfrage(server, "POST", "/api/urteil", daten, **{"Content-Type": "text/plain"})[0] == 415
    assert server.server_address[0] == "127.0.0.1" and _anfrage(server, "GET", "/../config.local.json")[0] == 404
    for q in ({"station": 999}, {"station": 999, "von": "2026-11-01", "bis": "2026-12-01", "lo": 1e6, "hi": 2e6}):
        assert _anfrage(server, "GET", "/api/kurven?" + urlencode(q))[0] == 400


def test_ergebnisse_auf_der_kommandozeile(speicher, capsys):
    from enams.bewertung.__main__ import main
    _runde(speicher, _merkmal(0, 4))
    speicher.urteile(1, "fehlalarm", [], "Wetter", "nur Rauschen")
    assert main(["--database", str(speicher.pfad), "results", "--helper", "raster"]) == 0
    text = capsys.readouterr().out
    assert "1 von 1 Fällen bewertet, Trefferquote 0 %" in text and "Notiz: nur Rauschen" in text and "Fehlende Daten: Wetter" in text
    assert main(["--database", str(speicher.pfad), "results", "--helper", "raster", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["faelle"][0]["urteil"] == "fehlalarm"
    speicher.urteile(1, "richtig", [], "", "")
    assert main(["--database", str(speicher.pfad), "results", "--helper", "raster"]) == 0 and "echter Störer" in capsys.readouterr().out
    _runde(speicher, _merkmal(0, 4, kategorie="KEINE_MESSDATEN"))
    speicher.urteile(2, "richtig", [], "", "")
    assert main(["--database", str(speicher.pfad), "results", "--helper", "raster"]) == 0 and "trifft zu" in capsys.readouterr().out
    assert main(["--database", str(speicher.pfad), "results", "--helper", "linien"]) == 0 and "noch keine Runde" in capsys.readouterr().out
