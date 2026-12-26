"""Thunderstorms around the location from the reports of the airports (IEM archive): stored answers, no internet."""
import datetime as dt, hashlib, importlib.util, io, json, re, urllib.error, urllib.request, zipfile
import pytest

UTC = dt.timezone.utc
VON, BIS = dt.date(2026, 7, 13), dt.date(2026, 7, 14)
ORT = {"name": "Testort", "lat": 50.0, "lon": 10.0, "land": "DE"}
# due east of the location; 1° of longitude is 71.5 km at 50° north
FLUGHAEFEN = {"EDNA": ("Nahfeld", 10.5), "EDMI": ("Mittelfeld", 11.2), "EDWE": ("Weitfeld", 11.5), "EDZU": ("Zugfeld", 10.1)}


def zeit(tag, stunde, minute=0):
    return dt.datetime(2026, 7, tag, stunde, minute, tzinfo=UTC)


def antworten(meldungen, von=VON, tage=2, ohne=()) -> tuple[bytes, bytes]:
    """Answers of the archive: list of airports and their reports. Three airports report every half hour, EDZU (closed) never;
    meldungen: (airport, "2026-07-13 14:20") -> weather code; ohne: hours without any report, or (airport, hour)."""
    netz = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": k, "properties": {"sid": k, "sname": name, "network": "DE__ASOS"},
         "geometry": {"type": "Point", "coordinates": [lon, 50.0]}} for k, (name, lon) in FLUGHAEFEN.items()]}
    zeilen = ["station,valid,wxcodes"]
    for i in range(48 * tage):
        t = dt.datetime.combine(von, dt.time(0, 20), UTC) + i * dt.timedelta(minutes=30)
        stunde = t.replace(minute=0)
        zeilen += [f"{k},{t:%Y-%m-%d %H:%M},{meldungen.get((k, f'{t:%Y-%m-%d %H:%M}'), '')}" for k in ("EDNA", "EDMI", "EDWE")
                   if stunde not in ohne and (k, stunde) not in ohne]
    return json.dumps(netz).encode(), ("\n".join(zeilen) + "\n").encode()


# storm on 13 July 14–17 UTC at 86, 36 and 86 km, on 14 July 3–4 UTC only beyond 100 km; rain is no thunderstorm
STURM = {("EDMI", "2026-07-13 14:20"): "VCTS", ("EDNA", "2026-07-13 15:50"): "+TSRA BR", ("EDWE", "2026-07-13 15:20"): "TSGRRA",
         ("EDMI", "2026-07-13 16:20"): "-TSRA", ("EDNA", "2026-07-13 18:20"): "+RA BR", ("EDWE", "2026-07-14 03:20"): "TS"}


def gewitter(meldungen=STURM, umkreis_km=100, von=VON, bis=BIS, **kw):
    from enams.quellen.gewitter import parse, verbinde
    return parse(verbinde(*antworten(meldungen, **kw)), ORT, von, bis, umkreis_km)


# ---------- Auswertung ----------

def test_naechster_flughafen_mit_gewitter_je_stunde():
    g = gewitter()
    assert len(g.stunden) == 48 and [f["kennung"] for f in g.flughaefen] == ["EDNA", "EDMI"]   # EDWE too far, EDZU no reports
    assert [(f["name"], f["abstand_km"], f["anteil"]) for f in g.flughaefen] == [("Nahfeld", 36, 1.0), ("Mittelfeld", 86, 1.0)]
    assert {t: f["abstand_km"] for t, f in g.stunden.items() if f} == {zeit(13, 14): 86, zeit(13, 15): 36, zeit(13, 16): 86}


def test_umkreis_bestimmt_die_flughaefen():
    weit = gewitter(umkreis_km=110)
    assert [f["kennung"] for f in weit.flughaefen] == ["EDNA", "EDMI", "EDWE"] and weit.stunden[zeit(14, 3)]["kennung"] == "EDWE"
    assert weit.stunden[zeit(13, 15)]["kennung"] == "EDNA"                        # EDWE reports one too, but is farther away
    assert sum(f is not None for f in gewitter(umkreis_km=40).stunden.values()) == 1


@pytest.mark.parametrize("von, bis, stunden, km", [
    (zeit(13, 14, 50), zeit(13, 15, 10), 2, 36),              # both hours count that the time range touches
    (zeit(13, 13), zeit(13, 14), 0, None), (zeit(13, 17), zeit(13, 20), 0, None),
    (zeit(13, 0), zeit(15, 0), 3, 36), (zeit(15, 0), zeit(16, 0), None, None)])     # None = not checked
def test_im_zeitraum(von, bis, stunden, km):
    anzahl, flughafen = gewitter().im_zeitraum(von, bis)
    assert anzahl == stunden and (flughafen["abstand_km"] if flughafen else None) == km


def test_nur_der_zeitraum_und_ungepruefte_stunden():
    luecke = {zeit(13, h) for h in range(6)}
    g = gewitter(ohne=luecke)
    assert len(g.stunden) == 42 and g.im_zeitraum(zeit(13, 2), zeit(13, 4)) == (None, None)
    assert set(gewitter(bis=VON).stunden) == {zeit(13, h) for h in range(24)}      # the answer may cover more days
    g = gewitter(ohne={("EDMI", zeit(13, h)) for h in range(12)})                  # one airport closed for a quarter of the time
    assert len(g.stunden) == 48 and [f["anteil"] for f in g.flughaefen] == [1.0, 0.75]


def test_abstand():
    from enams.quellen.gewitter import abstand_km
    grad = 111.195                                                                 # 1° of a great circle
    assert abstand_km((50.0, 10.0), (50.0, 10.0)) == 0 and abstand_km((50.0, 10.0), (51.0, 10.0)) == pytest.approx(grad, abs=0.01)
    assert abstand_km((0, -30), (0, 60)) == pytest.approx(90 * grad, abs=0.1)      # along the equator
    assert abstand_km((60, 0), (60, 180)) == pytest.approx(60 * grad, abs=0.1)     # across the pole, not along the parallel


def test_fehler_ohne_meldungen_und_kaputt():
    from enams.quellen.gewitter import parse, verbinde, GewitterFehler
    netz, meldungen = antworten({})
    with pytest.raises(GewitterFehler, match="kein gültiges JSON"):
        verbinde(b"<html>", meldungen)
    leer = json.dumps({"type": "FeatureCollection", "features": []}).encode()                    # unknown country
    for roh, umkreis in ((verbinde(leer, meldungen), 100), (verbinde(netz, meldungen), 5),
                         (verbinde(netz, b"station,valid,wxcodes\n"), 100), (verbinde(netz, b"ERROR: database\n"), 100)):
        with pytest.raises(GewitterFehler, match=f"Kein Flughafen im Umkreis von {umkreis} km"):
            parse(roh, ORT, VON, BIS, umkreis)
    for roh in (b"<html>", b"[]", b'{"Kp": {}}', verbinde(netz, b"a,b\n1,2\n"), verbinde(netz, b"station,valid,wxcodes\nEDNA,gestern,TS\n")):
        with pytest.raises(GewitterFehler, match="keine Flughafen-Meldungen"):
            parse(roh, ORT, VON, BIS, 100)


# ---------- Abruf und gespeicherte Datei ----------

def test_abruf_uebertraegt_nur_land_und_zeitraum(monkeypatch):
    from enams.quellen import webdienst
    from enams.quellen.gewitter import abrufen
    adressen = []

    def hole(url, *_):
        adressen.append(url)
        return antworten(STURM)[len(adressen) - 1]
    monkeypatch.setattr(webdienst, "hole", hole)
    g = abrufen({"lat": 50.0, "lon": 10.0, "land": "at"}, VON, BIS, {}, "1.2.3")
    assert g.urls == adressen and g.abruf.startswith("abgerufen 20") and g.im_zeitraum(zeit(13, 0), zeit(15, 0))[0] == 3
    assert adressen[0].endswith("/geojson/network/AT__ASOS.geojson")
    assert "network=AT__ASOS&" in adressen[1] and "sts=2026-07-13T00%3A00Z&ets=2026-07-15T00%3A00Z" in adressen[1]
    assert not any(re.search(r"lat|lon|50\.0|10\.0", u) for u in adressen)                         # no coordinates


def test_abgeschaltet_ruft_nichts_ab():
    from enams.quellen.gewitter import abrufen, GewitterFehler
    with pytest.raises(GewitterFehler, match="thunderstorm.enabled"):
        abrufen(ORT, VON, BIS, {"thunderstorm": {"enabled": False}})


def test_lade_datei_aus_rohdaten_zip_und_json(tmp_path):
    from enams.quellen.gewitter import lade_datei, verbinde, DATEINAME, GewitterFehler
    netz, meldungen = antworten(STURM)
    roh = verbinde(netz, meldungen)
    assert json.loads(roh) == {"network": json.loads(netz), "reports": meldungen.decode().splitlines()}
    with zipfile.ZipFile(tmp_path / "x_Rohdaten.zip", "w") as z:
        z.writestr(DATEINAME, roh)
    (tmp_path / "x_Gewitter-iem.json").write_bytes(roh)
    for datei in ("x_Rohdaten.zip", "x_Gewitter-iem.json"):
        g = lade_datei(tmp_path / datei, ORT, VON, BIS, {})
        assert g.roh == roh and f"gespeicherter Datei {datei}" in g.abruf and len(g.flughaefen) == 2
    assert len(lade_datei(tmp_path / datei, ORT, VON, BIS, {"thunderstorm": {"max_distance_km": 50}}).flughaefen) == 1
    with zipfile.ZipFile(tmp_path / "alt_Rohdaten.zip", "w") as z:
        z.writestr("kp/gfz.json", b"{}")
    with pytest.raises(GewitterFehler, match="alt_Rohdaten.zip enthält keine Flughafen-Meldungen"):
        lade_datei(tmp_path / "alt_Rohdaten.zip", ORT, VON, BIS, {})


def test_webdienst_nennt_den_grund(monkeypatch):
    """Shared by weather, Kp index and thunderstorms: answer unchanged, failures with service and reason."""
    spec = importlib.util.find_spec("enams.quellen.webdienst")                     # own copy, conftest locks the other one
    webdienst = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(webdienst)

    class Fehler(Exception):
        pass
    antwort = {}

    def urlopen(anfrage, timeout):
        antwort.update(agent=anfrage.get_header("User-agent"), timeout=timeout)
        if isinstance(antwort["mit"], Exception):
            raise antwort["mit"]
        return io.BytesIO(antwort["mit"])
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    antwort["mit"] = b"roh"
    assert webdienst.hole("https://dienst.example/", 7, "1.2.3", "Dienst", Fehler) == b"roh"
    assert antwort["agent"] == "ENAMS-Auswertung/1.2.3" and antwort["timeout"] == 7
    http = lambda code, text: urllib.error.HTTPError("https://dienst.example/", code, "x", {}, io.BytesIO(text))  # noqa: E731
    for mit, text in ((http(429, b"slow down"), "Dienst antwortet mit HTTP 429$"), (http(400, b'{"detail": "date"}'), "HTTP 400: date$"),
                      (urllib.error.URLError("kein Netz"), r"Dienst nicht erreichbar \(kein Netz\)"), (TimeoutError("zu langsam"), "zu langsam")):
        antwort["mit"] = mit
        with pytest.raises(Fehler, match=text):
            webdienst.hole("https://dienst.example/", 7, "1.2.3", "Dienst", Fehler)


# ---------- Protokoll ----------

def test_protokoll_mit_quelle_und_stunden():
    from enams.quellen.gewitter import protokoll
    p = protokoll(gewitter(), None)
    assert p["verfuegbar"] and "Iowa Environmental Mesonet" in p["quelle"] and p["lizenz"]["name"] == "gemeinfrei"
    assert p["umkreis_km"] == 100 and p["stunden_geprueft"] == 48 and [f["kennung"] for f in p["flughaefen"]] == ["EDNA", "EDMI"]
    assert p["gewitterstunden"][1] == {"beginn": "2026-07-13T15:00:00+00:00", "flughafen": "EDNA", "abstand_km": 36}
    assert protokoll(None, "nicht erreichbar") == {"verfuegbar": False, "grund": "nicht erreichbar"}


# ---------- Helfer breitband ----------

@pytest.mark.parametrize("quelle, stunden, km", [(None, None, None), ({}, 0, None), (STURM, 3, 36)])
def test_breitband_nennt_gewitter_waehrend_des_ereignisses(cfg, quelle, stunden, km):
    """A source that never reported is not the same as a time without thunderstorms: None is not 0."""
    from enams.helfer import breitband
    from test_muster import _kontext, _uebersicht, _zeiten
    zeiten = _zeiten(VON, 2)
    uebersicht = _uebersicht(zeiten, lambda f, t: 12.0 if zeit(13, 14) <= t < zeit(13, 17) else 0.0)
    k = _kontext(cfg, zeiten, uebersicht=uebersicht, gewitter=None if quelle is None else gewitter(quelle))
    ereignis, = [f for f in breitband.pruefe(k) if f.kategorie == "BREITBAND_EREIGNIS"]
    assert ereignis.kennzahlen["gewitterstunden"] == stunden and ereignis.kennzahlen["gewitter_abstand_km"] == km
    text = "Gewitter laut Flughafen-Meldungen (3 h, nächster meldender Flughafen 36 km entfernt)"
    assert ereignis.text.endswith(f"; {text}") == bool(stunden) and ("Gewitter" in ereignis.text) == bool(stunden)
    assert ({"text": text, "unter": []} in ereignis.gliederung) == bool(stunden)


# ---------- Bericht ----------

@pytest.fixture
def bericht(tmp_path, cfg, ohne_diagramme):
    """bericht(meldungen, …): small report over two days from synthetic day files, HTML only, weather from a stored answer."""
    from test_bericht import _tages_zip
    from test_wetter import brightsky_antwort
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.quellen.gewitter import verbinde
    zips = tmp_path / "tageszips"
    zips.mkdir()
    for i, tag in enumerate((VON, BIS)):
        _tages_zip(zips, 999, tag, seed=i)
    (tmp_path / "brightsky.json").write_bytes(brightsky_antwort(VON, 2))

    def lauf(meldungen=STURM, wetter=True, rohdaten=False, fortschritt=lambda text: None, **kw):
        datei = None
        if meldungen is not None:
            datei = tmp_path / "vorher_Gewitter-iem.json"
            # around the substitute location Baunatal (51.26° north, 9.42° east)
            netz, zeilen = antworten(meldungen, **kw)
            netz = json.loads(netz)
            for f in netz["features"]:
                f["geometry"]["coordinates"] = [f["geometry"]["coordinates"][0] - 0.58, 51.26]
            datei.write_bytes(verbinde(json.dumps(netz).encode(), zeilen))
        return erzeuge(Auftrag(tageszips=zips, von=VON, bis=BIS, ausgabe=tmp_path / "aus", cfg=cfg, baender=["80 m"], pdf=False, ki=False,
                               rohdaten_zip=rohdaten, wetter_datei=tmp_path / "brightsky.json" if wetter else None, gewitter_datei=datei,
                               erzeugt_utc=dt.datetime(2026, 7, 15, 10, 0, tzinfo=UTC)), fortschritt)
    return lauf


def _text(e) -> str:
    """Visible text of the report, white space reduced."""
    html = re.sub(r"<[^>]+>", " ", e.dateien["html"].read_text(encoding="utf-8").split("<body>")[1])
    return re.sub(r" ([),.;])", r"\1", re.sub(r"\s+", " ", html)).replace("( ", "(")


def _wetterzeilen(e) -> list[str]:
    """Column „Gewitter“ of the weather table, cell by cell."""
    html = e.dateien["html"].read_text(encoding="utf-8")
    tabelle = html.split("Böen max</th>")[1].split("</table>")[0]
    return [re.sub(r"<td[^>]*>|</td>", "", re.findall(r"<td.*?</td>", z)[5]).replace("\u202f", " ") for z in tabelle.split("<tr>")[1:]]


def test_bericht_mit_gewittern(bericht, monkeypatch):
    from enams.bericht import kennzahlen
    kontexte, ermittle = [], kennzahlen.ermittle_merkmale
    monkeypatch.setattr(kennzahlen, "ermittle_merkmale", lambda katalog, k: kontexte.append(k) or ermittle(katalog, k))
    e = bericht(rohdaten=True)
    assert kontexte[0].gewitter.im_zeitraum(zeit(13, 0), zeit(15, 0))[0] == 3      # the helpers get them too
    text = _text(e)
    assert ("In 3 von 48 geprüften Stunden meldete mindestens ein Flughafen im Umkreis von 100 km ein Gewitter, am nächsten Nahfeld (EDNA) "
            "in 35 km Entfernung. Zeiten in UTC, in Klammern der Abstand des nächsten meldenden Flughafens: 13.07. 14:00–17:00 (35 km).") in text
    assert "Iowa Environmental Mesonet, Iowa State University, gemeinfrei" in text and "Ohne Meldungen" not in text
    assert _wetterzeilen(e) == ["<b>3 h</b>", "0 h"]

    datei = e.dateien["gewitter"]
    assert datei.name.endswith("_v1_Gewitter-iem.json") and f"als eigene Datei bei ({datei.name}, außerdem im Rohdaten-ZIP" in text
    with zipfile.ZipFile(e.dateien["rohdaten"]) as z:
        assert z.read("gewitter/iem.json") == datei.read_bytes() and "wetter/brightsky.json" in z.namelist()
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["gewitter"]["berichtsdatei"] == datei.name and len(protokoll["gewitter"]["gewitterstunden"]) == 3
    assert protokoll["gewitter"]["sha256"] == hashlib.sha256(datei.read_bytes()).hexdigest()
    assert f"  {datei.name}\n" in e.dateien["pruefsummen"].read_text(encoding="utf-8")


def test_bericht_ohne_gewitter_und_mit_luecke(bericht):
    e = bericht({}, ohne={zeit(14, h) for h in range(24)})
    text = _text(e)
    assert ("In 24 geprüften Stunden meldete kein Flughafen im Umkreis von 100 km ein Gewitter. "
            "Ohne Meldungen und deshalb nicht geprüft: 24 h.") in text
    assert _wetterzeilen(e) == ["0 h", "–"]                                       # „–“ = not checked


def test_gewitter_und_wetter_unabhaengig(bericht):
    """Each source is missing on its own; the report says so and stays complete otherwise."""
    text = _text(bericht(wetter=False))
    assert "Wetterdaten konnten nicht automatisch bestimmt werden." in text and "13.07. 14:00–17:00 (35 km)" in text
    meldungen = []
    e = bericht(None, fortschritt=meldungen.append)
    assert "Ob es in der Umgebung Gewitter gab, konnte nicht automatisch geprüft werden." in _text(e) and _wetterzeilen(e) == ["–", "–"]
    grund = "Abruf der Flughafen-Meldungen in der Konfiguration abgeschaltet (thunderstorm.enabled)"
    assert json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))["gewitter"] == {"verfuegbar": False, "grund": grund}
    assert f"Gewitter nicht geprüft: {grund}" in meldungen and "gewitter" not in e.dateien


# ---------- Kommandozeile und Weboberfläche ----------

def test_option_im_starter(tmp_path):
    from enams.starter import server
    from test_starter import CFG, formular
    assert "--thunderstorm-file=/x/roh.zip" in server.argumente(formular(gewitterdatei="/x/roh.zip"), CFG)
    with pytest.raises(server.Eingabefehler, match="Gewitterdaten.*freigegebenen"):
        server.argumente(formular(tageszips=str(tmp_path), geraetebuch="", gewitterdatei="/etc/passwd"), CFG, [tmp_path])
    assert server.DIALOGE["gewitterdatei"][2][1] == "*.zip *.json" and 'data-feld="gewitterdatei"' in server.SEITE.read_text(encoding="utf-8")
    stamm = "2026-07-15_ENAMS-999_x_019aeb2c-0000-7000-8000-000000000000_v1_"
    for name, abrufbar in (("Gewitter-iem.json", True), ("Wetter-open-meteo.json", True), ("Kp-gfz.json", True), ("Notiz-x.json", False)):
        assert bool(server._BERICHTSDATEI.search(stamm + name)) == abrufbar


def test_option_der_kommandozeile(monkeypatch, tmp_path):
    """--thunderstorm-file reaches the report order."""
    from enams.bericht import __main__ as bericht_cli
    from test_bericht import _tages_zip
    _tages_zip(tmp_path, 999, VON)
    auftraege = []

    def erzeuge(auftrag, fortschritt):
        auftraege.append(auftrag)
        raise ValueError("Ende des Tests")
    monkeypatch.setattr(bericht_cli, "erzeuge", erzeuge)
    argumente = ["--day-zips", str(tmp_path), "--from", str(VON), "--to", str(VON), "--no-ai", "--thunderstorm-file", "x.json"]
    assert bericht_cli.main(argumente) == 1 and str(auftraege[0].gewitter_datei) == "x.json"
