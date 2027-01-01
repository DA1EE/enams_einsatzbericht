"""Weboberfläche zum Starten des Berichtsgenerators: Befehl aus dem Formular, Auswahllisten, Server und Lauf."""
import http.client, json, socket, sys, threading
from urllib.parse import quote
import pytest
from enams import webserver
from enams.starter import server as st
from enams.konfig import lade, DEFAULT_PFAD

CFG = lade(DEFAULT_PFAD, None)                    # ohne config.local.json: Modelle claude und chatgpt
ID = "01a276cd-e9d3-7d26-87db-d6878f526323"


def formular(**werte):
    return {"tageszips": "/daten/zips", "geraetebuch": "/daten/enams-full_332.json", "art": "neu", "zeitraum": "einsatz",
            "einsatz": "2", "datenbank": True, "ki": True, "modell": "claude", "rohdaten": False, **werte}


def test_argumente_einsatz_mit_ki_ohne_rohdaten():
    assert st.argumente(formular(bis="2026-12-15"), CFG) == [
        "--day-zips=/daten/zips", "--equipment-log=/daten/enams-full_332.json", "--deployment=2", "--to=2026-12-15",
        "--from-database", "--model=claude", "--no-raw-data"]


def test_argumente_eingriffe():
    """Feld Eingriffe: Export der App, den der Bericht vorher ins Eingriffsprotokoll übernimmt (--interventions)."""
    a = st.argumente(formular(eingriffe="/daten/enams-interventions_332.json"), CFG)
    assert a[1:3] == ["--equipment-log=/daten/enams-full_332.json", "--interventions=/daten/enams-interventions_332.json"]
    assert not any(x.startswith("--interventions") for x in st.argumente(formular(eingriffe=""), CFG))


def test_eingriffsdateien_und_inhalt(tmp_path):
    from test_protokoll import _app_eintrag, _app_export, _gesamtexport, _schreibe, _u
    zips = tmp_path / "zips"
    zips.mkdir()
    eintraege = [_app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt"),
                 _app_eintrag(_u(2), "2026-12-07T17:00:00Z", "off", "Router", "nie", storniert="2026-12-07T18:00:00Z")]
    einzeln = _schreibe(zips, _app_export(eintraege), "enams-interventions_332_a.json")
    gesamt = _schreibe(tmp_path, {**_gesamtexport(eintraege), "created_utc": "2026-12-09T10:00:00Z"}, "enams-full_332_b.json")
    _schreibe(zips, {"format": "enams-logbook/1"}, "enams-logbook_332_c.json")          # nur Gerätebuch: keine Eingriffe
    assert [d["pfad"] for d in st.eingriffsdateien(str(zips))["dateien"]] == [str(gesamt), str(einzeln)]   # neuester zuerst
    assert st.eingriffsdateien(str(tmp_path / "fehlt"))["dateien"] == []
    assert st.eingriffe(str(einzeln)) == {"format": "enams-interventions/1", "station": 332, "anzahl": 1, "storniert": 1,
                                          "zeitraum": ["2026-12-01", "2026-12-07"], "erstellt": "2026-12-08T10:00:00Z"}
    assert st.eingriffe(str(gesamt))["zeitraum"] is None                               # Gesamtexport: alle Eingriffe
    with pytest.raises(st.Eingabefehler, match="nicht lesbar"):
        st.eingriffe(str(zips / "enams-logbook_332_c.json"))
    with pytest.raises(st.Eingabefehler, match="nicht gefunden"):
        st.eingriffe(str(tmp_path / "fehlt.json"))


def test_argumente_optionen():
    a = st.argumente(formular(zeitraum="datum", von="2026-12-01", bis="2026-12-07", ki=False, rohdaten=True, datenbank=False,
                              baender=["80 m", "40 m"], bildformat="png", ausgabeformat="html", wetterdatei="/x/roh.zip",
                              ausgabe="/tmp/anderswo", geraetebuch=""), CFG)
    assert a == ["--day-zips=/daten/zips", "--from=2026-12-01", "--to=2026-12-07", "--no-ai", "--raw-data",
                 "--bands", "80 m", "40 m", "--image-format=png", "--output-format=html", "--weather-file=/x/roh.zip",
                 "--output=/tmp/anderswo"]
    assert st.argumente(formular(zeitraum="wochen", wochen="1"), CFG)[2] == "--weeks"
    assert "--weeks=3" in st.argumente(formular(zeitraum="wochen", wochen=3), CFG)
    assert not any(x.startswith("--output") for x in st.argumente(formular(ausgabe=str(st.standard_ausgabe())), CFG))


def test_argumente_neue_version():
    a = st.argumente(formular(art="version", bericht_id=ID, aenderung="-- Bänder ergänzt", zeitraum="vorgaenger"), CFG)
    assert a[2:4] == [f"--report-id={ID}", "--message=-- Bänder ergänzt"]      # führendes „-“ wird keine Option
    assert not any(x.startswith(("--deployment", "--from=", "--to", "--weeks")) for x in a)


@pytest.mark.parametrize("werte, text", [
    ({"tageszips": " "}, "Tages-ZIPs"),
    ({"einsatz": ""}, "Einsatz"),
    ({"zeitraum": "datum", "von": "2026-12-01"}, "ersten und letzten"),
    ({"zeitraum": "datum", "von": "2026-12-08", "bis": "2026-12-01"}, "liegt nach"),
    ({"zeitraum": "datum", "von": "1.12.2026", "bis": "2026-12-01"}, "Ungültiges Datum"),
    ({"zeitraum": "vorgaenger"}, "Art des Zeitraums"),
    ({"zeitraum": "wochen", "wochen": 0}, "Wochen"),
    ({"art": "version", "bericht_id": "kein-uuid", "aenderung": "x"}, "Bericht wählen"),
    ({"art": "version", "bericht_id": ID, "aenderung": "  "}, "was sich"),
    ({"modell": "gibtsnicht"}, "nicht konfiguriert"),
    ({"baender": ["80 m", "3 cm"]}, "3 cm"),
])
def test_argumente_fehler(werte, text):
    with pytest.raises(st.Eingabefehler, match=text):
        st.argumente(formular(**werte), CFG)


def test_argumente_versteht_die_kommandozeile(capsys):
    """Die erzeugten Optionen parst python -m enams.bericht (--models beendet direkt nach dem Parsen)."""
    from enams.bericht.__main__ import main
    a = st.argumente(formular(art="version", bericht_id=ID, aenderung="neu", zeitraum="datum", von="2026-12-01",
                              bis="2026-12-02", baender=["80 m"], bildformat="png", ausgabeformat="html", rohdaten=True), CFG)
    assert main([*a, "--models"]) == 0
    assert "Sprachmodelle" in capsys.readouterr().out


def test_befehl_mit_schlafsperre(monkeypatch):
    monkeypatch.setattr(st.shutil, "which", lambda n: "/usr/bin/systemd-inhibit")
    b = st.befehl(["--weeks"], schlafsperre=True)
    assert b[0] == "systemd-inhibit" and "--what=sleep:idle" in b and b[-4:] == ["-u", "-m", "enams.bericht", "--weeks"]
    assert st.befehl(["--weeks"])[1:] == ["-u", "-m", "enams.bericht", "--weeks"]
    assert st.anzeige(["--message=a b"]) == "python -m enams.bericht '--message=a b'"


def test_geraetebuecher_auch_in_den_ordnern_darueber(tmp_path):
    zips = tmp_path / "Station" / "Messdaten"
    zips.mkdir(parents=True)
    (zips / "enams-logbook_332_a.json").write_text(json.dumps({"created_utc": "2026-12-10T10:00:00Z"}))
    (tmp_path / "enams-full_332_b.json").write_text(json.dumps({"created_utc": "2026-12-14T22:17:00Z"}))
    (tmp_path / "enams-full_332_kaputt.json").write_text("{")
    r = st.geraetebuecher(str(zips))
    assert [d["name"] for d in r["dateien"]] == ["enams-full_332_b.json", "enams-logbook_332_a.json", "enams-full_332_kaputt.json"]
    assert r["standard"] == str(zips / "enams-logbook_332_a.json")      # Kommandozeile: nur im Ordner der Tages-ZIPs
    assert st.geraetebuecher(str(tmp_path / "fehlt")) == {"dateien": [], "standard": None}


def test_einsaetze_fehlende_datei():
    with pytest.raises(st.Eingabefehler, match="nicht gefunden"):
        st.einsaetze("/gibt/es/nicht.json")


def _protokoll(ordner, bid, version, erzeugt, aenderung, bis_0_55=False):
    """Protokoll und Bericht; bis_0_55: Dateiname bis Programmversion 0.55.0 (nur Datum, immer mit Bericht-ID)."""
    zeit = erzeugt[:16].replace("T", "_").replace(":", "-")
    stamm = (f"{erzeugt[:10]}_ENAMS-332_2026-12-12-bis-2026-12-14_{bid}_v{version}" if bis_0_55
             else f"{zeit}_ENAMS-332_2026-12-12-bis-2026-12-14_v{version}")
    (ordner / f"{stamm}_Protokoll.json").write_text(json.dumps({
        "bericht_id": bid, "version": version, "erzeugt_utc": erzeugt, "zeitraum": ["2026-12-12", "2026-12-14"],
        "standort": {"name": "DR4W"}, "baender": ["80 m"], "historie": [{"aenderung": aenderung}]}))
    (ordner / f"{stamm}_Bericht.pdf").write_bytes(b"%PDF")
    return ordner / f"{stamm}_Bericht.pdf"


def test_berichte_neueste_version_je_id(tmp_path):
    andere = "01a26b9e-6f13-71b8-b08f-a2a028d19694"
    _protokoll(tmp_path, ID, 1, "2026-12-14T23:05:00+00:00", "Ersterstellung", bis_0_55=True)
    _protokoll(tmp_path, ID, 2, "2026-12-15T08:00:00+00:00", "Bänder ergänzt")
    _protokoll(tmp_path, andere, 1, "2026-12-12T10:00:00+00:00", "Ersterstellung")
    (tmp_path / f"x_{andere}_v3_Protokoll.json").write_text(json.dumps({"bericht_id": andere, "version": 2}))  # Nummer passt nicht
    (tmp_path / "abgebrochen_v1_Protokoll.json").write_text('{"bericht_id":')
    liste = st.berichte(tmp_path)
    assert [(b["id"], b["version"], b["versionen"]) for b in liste] == [(ID, 2, 2), (andere, 1, 1)]
    assert liste[0]["aenderung"] == "Bänder ergänzt" and liste[0]["standort"] == "DR4W"
    assert liste[0]["ki"] == "KI unbekannt"
    assert [st.ki_text(k) for k in ({"verfuegbar": True, "auswahl": "qwen4"}, {"verfuegbar": False, "grund": "ohne KI-Interpretation erzeugt (--no-ai)"},
                                    {"verfuegbar": False, "grund": "Zeitüberschreitung"})] == ["KI qwen4", "ohne KI", "KI nicht verfügbar"]
    assert {d["art"] for d in liste[0]["dateien"]} == {"Bericht.pdf", "Protokoll.json"}
    assert st.berichte(tmp_path / "fehlt") == []


@pytest.mark.parametrize("name, abrufbar", [
    ("2026-12-14_23-05_ENAMS-332_KW50-2026_v1_Bericht.pdf", True),
    (f"2026-12-14_23-05_ENAMS-332_KW50-2026_{ID}_v1_Pruefsummen.sha256", True),
    (f"2026-12-14_ENAMS-332_KW50-2026_{ID}_v2_Protokoll.json", True),                   # Name bis 0.55.0
    ("2026-12-14_23-05_ENAMS-332_KW50-2026_v1_Notiz.txt", False),
    ("x_v1_Protokoll.json", False), ("config.local.json", False)])
def test_nur_berichtsdateien_abrufbar(name, abrufbar):
    assert bool(st._BERICHTSDATEI.search(name)) == abrufbar


# ---------- Server ----------

@pytest.fixture
def server(tmp_path):
    pdf = tmp_path / "2026-12-16_09-30_ENAMS-332_x_v1_Bericht.pdf"
    pdf.write_bytes(b"%PDF-1.7")
    skript = f"import sys; print('Lese Tagesdateien'); print('Bericht x v1 (16.12.2026): 3 Merkmale'); print('  pdf          {pdf}')"
    s = st.Starter(port=0, kommando=lambda argv: [sys.executable, "-c", skript])
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.beende_laeufe()
    s.shutdown()
    s.server_close()


def anfrage(s, methode, pfad, daten=None, **kopf):
    c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
    kopf.setdefault("Host", f"127.0.0.1:{s.port}")
    koerper = None
    if daten is not None:
        koerper = json.dumps(daten).encode()
        kopf.setdefault("Content-Type", "application/json")
    c.request(methode, pfad, koerper, kopf)
    r = c.getresponse()
    inhalt = r.read()
    c.close()
    return r.status, (json.loads(inhalt) if r.getheader("Content-Type", "").startswith("application/json") else inhalt)


def test_server_seite_und_optionen(server):
    status, seite = anfrage(server, "GET", "/")
    assert status == 200 and b"Bericht erzeugen" in seite
    status, o = anfrage(server, "GET", "/api/optionen")
    assert status == 200 and o["modelle"] and "10 m" in o["baender"] and o["lauf"] is None


def test_server_lauf_mit_live_ausgabe_und_datei(server, tmp_path):
    status, lauf = anfrage(server, "POST", "/api/lauf", formular(ausgabe=str(tmp_path)))
    assert status == 201 and lauf["status"] == "laeuft" and "--output=" in lauf["befehl"]
    server.lauf(lauf["id"]).warte(10)
    status, stand = anfrage(server, "GET", f"/api/lauf/{lauf['id']}?ab=1")
    assert stand["status"] == "fertig" and stand["rc"] == 0 and stand["zeilen"][0].startswith("Bericht x v1")
    assert [d["art"] for d in stand["dateien"]] == ["pdf"]
    status, inhalt = anfrage(server, "GET", stand["dateien"][0]["url"])
    assert status == 200 and inhalt == b"%PDF-1.7"
    assert anfrage(server, "GET", "/api/lauf")[1]["id"] == lauf["id"]


def test_server_nur_ein_lauf_und_abbrechen(server, tmp_path):
    server.kommando = lambda argv: [sys.executable, "-c", "import time; print('warte', flush=True); time.sleep(30)"]
    _, lauf = anfrage(server, "POST", "/api/lauf", formular())
    status, fehler = anfrage(server, "POST", "/api/lauf", formular())
    assert status == 400 and "läuft schon" in fehler["fehler"]
    assert anfrage(server, "POST", f"/api/lauf/{lauf['id']}/abbrechen", {})[0] == 200
    server.lauf(lauf["id"]).warte(10)
    assert anfrage(server, "GET", f"/api/lauf/{lauf['id']}")[1]["status"] == "abgebrochen"


def test_server_befehl_vorschau(server):
    status, r = anfrage(server, "POST", "/api/befehl", formular(ki=False))
    assert status == 200 and r["befehl"].startswith("python -m enams.bericht --day-zips=/daten/zips") and "--no-ai" in r["befehl"]
    status, r = anfrage(server, "POST", "/api/befehl", formular(tageszips=""))
    assert status == 400 and "Tages-ZIPs" in r["fehler"]


def test_server_schutz(server, tmp_path):
    assert anfrage(server, "GET", "/api/optionen", Host="boese.example:80")[0] == 403              # DNS-Rebinding
    assert anfrage(server, "POST", "/api/befehl", formular(), Origin="https://boese.example")[0] == 403   # CSRF
    assert anfrage(server, "POST", "/api/befehl", formular(), Origin=f"http://127.0.0.1:{server.port}")[0] == 200
    assert anfrage(server, "POST", "/api/befehl", formular(), Host=f"localhost:{server.port}",
                   Origin=f"http://localhost:{server.port}")[0] == 200
    assert anfrage(server, "POST", "/api/befehl", formular(), Origin=f"http://localhost:{server.port}")[0] == 403  # anderer Ursprung
    assert anfrage(server, "GET", "/api/optionen", Host=f"192.168.10.66:{server.port}")[0] == 403  # IP nur im Netzbetrieb
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    c.request("POST", "/api/lauf", "tageszips=x", {"Host": f"127.0.0.1:{server.port}", "Content-Type": "text/plain"})
    assert c.getresponse().status == 415                                                      # Formular-POST fremder Seiten
    c.close()
    geheim = tmp_path / "config.local.json"
    geheim.write_text("{}")
    assert anfrage(server, "GET", "/datei" + quote(str(geheim)))[0] == 404              # nicht im Ausgabeordner
    assert anfrage(server, "GET", "/datei" + quote(str(st.standard_ausgabe() / ".." / "config.default.json")))[0] == 404
    assert anfrage(server, "GET", "/api/berichte?ausgabe=" + quote(str(tmp_path)))[0] == 200          # Ordner freigegeben …
    assert anfrage(server, "GET", "/datei" + quote(str(geheim)))[0] == 404              # … aber nur Berichtsdateien


def test_server_liefert_anhang(server, tmp_path):
    bericht = _protokoll(tmp_path, ID, 1, "2026-12-14T23:05:00+00:00", "Ersterstellung")
    for endung in ("pdf", "html"):
        bericht.with_name(bericht.name.replace("_Bericht.pdf", f"_Anhang.{endung}")).write_bytes(b"Anhang")
    status, liste = anfrage(server, "GET", "/api/berichte?ausgabe=" + quote(str(tmp_path)))
    urls = {d["art"]: d["url"] for d in liste[0]["dateien"]}
    assert status == 200 and {"Anhang.pdf", "Anhang.html"} <= urls.keys()
    for art in ("Anhang.pdf", "Anhang.html"):
        assert anfrage(server, "GET", urls[art]) == (200, b"Anhang")


# ---------- Dateidialog ----------

def test_dialog_start(tmp_path):
    datei = tmp_path / "a.json"
    datei.write_text("{}")
    assert st.dialog_start(str(datei)) == datei
    assert st.dialog_start(str(tmp_path / "fehlt" / "tiefer")) == tmp_path
    assert st.dialog_start("") == st.Path.home()


def test_dialog_befehl(tmp_path):
    datei = tmp_path / "enams-full_332.json"
    datei.write_text("{}")
    z = st.dialog_befehl("tageszips", tmp_path, "zenity")
    assert z[:2] == ["zenity", "--file-selection"] and "--directory" in z and z[-1] == f"--filename={tmp_path}/"
    z = st.dialog_befehl("geraetebuch", datei, "zenity")
    assert f"--filename={datei}" in z and "--file-filter=Gerätebuch (JSON) | *.json" in z and "--directory" not in z
    assert st.dialog_befehl("ausgabe", tmp_path, "kdialog")[-2:] == ["--getexistingdirectory", str(tmp_path)]
    assert st.dialog_befehl("geraetebuch", datei, "kdialog")[-3:] == ["--getopenfilename", str(datei), "*.json|Gerätebuch (JSON)"]
    tk = st.dialog_befehl("wetterdatei", datei, "tk")
    assert tk[0] == sys.executable and tk[3:] == ["datei", str(tmp_path), "Gespeicherte Wetterdaten wählen",
                                                  "Rohdaten-ZIP oder Wetterdaten", "*.zip *.json"]


def test_waehle(monkeypatch, tmp_path):
    monkeypatch.setenv("DISPLAY", ":0")
    ergebnis = {}
    def lauf(befehl, **kw):
        ergebnis["befehl"] = befehl
        return st.subprocess.CompletedProcess(befehl, ergebnis["rc"], ergebnis["aus"], "Gtk-Message: ohne Eltern\nzenity: kaputt")
    monkeypatch.setattr(st.subprocess, "run", lauf)
    ergebnis.update(rc=0, aus="/daten/Messdaten mit Leerzeichen\n")
    assert st.waehle("tageszips", str(tmp_path)) == "/daten/Messdaten mit Leerzeichen"
    ergebnis.update(rc=1, aus="")
    assert st.waehle("geraetebuch") is None                                    # abgebrochen
    ergebnis.update(rc=5, aus="")
    with pytest.raises(st.Eingabefehler, match="zenity: kaputt"):
        st.waehle("ausgabe")
    with pytest.raises(st.Eingabefehler, match="Kein Dateidialog"):
        st.waehle("config")                                                   # nur die Felder der Seite
    monkeypatch.delenv("DISPLAY")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(st.sys, "platform", "linux")
    with pytest.raises(st.Eingabefehler, match="Kein Bildschirm"):
        st.waehle("tageszips")


def test_server_dialog(server, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(st, "waehle", lambda feld, wert: aufrufe.append((feld, wert)) or "/gewaehlt/enams-full.json")
    assert anfrage(server, "POST", "/api/dialog", {"feld": "geraetebuch", "wert": "/daten"}) == (200, {"pfad": "/gewaehlt/enams-full.json"})
    assert aufrufe == [("geraetebuch", "/daten")]
    server.dialog_offen.acquire()
    try:
        assert anfrage(server, "POST", "/api/dialog", {"feld": "tageszips"})[0] == 409          # schon einer offen
    finally:
        server.dialog_offen.release()


# ---------- Betrieb im Netz (Container) ----------

def test_netz_und_hostnamen():
    s = st.Starter(port=0, host="127.0.0.1", erlaubte_netze=["192.168.10.0/24, 10.0.0.0/8"], hostnamen=["nas,NAS.fritz.box"])
    try:
        assert not s.netzbetrieb
        assert s.client_erlaubt("127.0.0.1") and s.client_erlaubt("::ffff:192.168.10.20") and s.client_erlaubt("10.1.2.3")
        assert not s.client_erlaubt("192.168.11.5") and not s.client_erlaubt("172.17.0.1")
        assert s.host_erlaubt("localhost:8765") and s.host_erlaubt("nas.fritz.box:8766") and s.host_erlaubt("[::1]:1")
        assert not s.host_erlaubt("192.168.10.66:8765")                    # IP-Adresse nur im Netzbetrieb
        assert not s.host_erlaubt("boese.example") and not s.host_erlaubt("")
    finally:
        s.server_close()
    s = st.Starter(port=0, host="0.0.0.0")
    try:
        assert s.netzbetrieb and s.host_erlaubt("192.168.10.66:8766") and s.host_erlaubt(f"{socket.gethostname()}.local")
        assert not s.client_erlaubt("192.168.10.20")                       # ohne --allowed-networks nur dieser Rechner
        assert not s.host_erlaubt("boese.example:8766")
    finally:
        s.server_close()
    with pytest.raises(ValueError, match="Ungültiges Netz"):
        webserver.netze(["192.168.10.x"])


@pytest.fixture
def wurzeln(tmp_path):
    zips, buch, aus = tmp_path / "tageszips", tmp_path / "geraetebuch", tmp_path / "berichte"
    for o in (zips / "alt", buch, aus):
        o.mkdir(parents=True)
    (buch / "enams-full_332_x.json").write_text(json.dumps({"created_utc": "2026-12-14T22:17:00Z"}))
    (buch / "notiz.txt").write_text("x")
    (zips / "332_2026-12-12.zip").write_bytes(b"")
    (tmp_path / "config.local.json").write_text("{}")
    return [zips, buch, aus]


def test_argumente_nur_in_freigegebenen_ordnern(wurzeln, tmp_path):
    zips, buch, aus = wurzeln
    ok = formular(tageszips=str(zips), geraetebuch=str(buch / "enams-full_332_x.json"), ausgabe=str(aus))
    assert st.argumente(ok, CFG, wurzeln)[0] == f"--day-zips={zips}"
    for feld, pfad in (("tageszips", "/etc"), ("geraetebuch", str(tmp_path / "config.local.json")),
                       ("eingriffe", str(tmp_path / "config.local.json")),
                       ("ausgabe", str(aus / ".." / "..")), ("wetterdatei", "/konfig/config.local.json")):
        with pytest.raises(st.Eingabefehler, match="freigegebenen"):
            st.argumente({**ok, feld: pfad}, CFG, wurzeln)


def test_ordnerliste(wurzeln, tmp_path):
    zips, buch, aus = wurzeln
    start = st.ordnerliste("", "geraetebuch", wurzeln)
    assert [e["pfad"] for e in start["eintraege"]] == [str(w) for w in wurzeln] and start["oben"] is None
    r = st.ordnerliste(str(buch), "geraetebuch", wurzeln)
    assert [e["name"] for e in r["eintraege"]] == ["enams-full_332_x.json"] and r["oben"] == ""   # nur *.json
    r = st.ordnerliste(str(zips / "alt"), "tageszips", wurzeln)
    assert r["oben"] == str(zips) and r["art"] == "ordner"
    assert [e["name"] for e in st.ordnerliste(str(zips), "tageszips", wurzeln)["eintraege"]] == ["alt"]  # keine Dateien
    for pfad in (str(tmp_path), str(zips / ".." / "..")):
        with pytest.raises(st.Eingabefehler, match="freigegebenen"):
            st.ordnerliste(pfad, "tageszips", wurzeln)
    g = st.geraetebuecher(str(zips), wurzeln)
    assert [d["name"] for d in g["dateien"]] == ["enams-full_332_x.json"]          # aus /geraetebuch, nicht von oben
    assert st.geraetebuecher(str(tmp_path), wurzeln)["dateien"] == []


def test_server_mit_freigegebenen_ordnern(wurzeln):
    zips, buch, aus = wurzeln
    s = st.Starter(port=0, wurzeln=wurzeln)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        o = anfrage(s, "GET", "/api/optionen")[1]
        assert o["dialog"] == "seite" and o["wurzeln"] == [str(w) for w in wurzeln]
        status, r = anfrage(s, "GET", "/api/ordner?feld=geraetebuch&pfad=" + quote(str(buch)))
        assert status == 200 and r["eintraege"][0]["name"] == "enams-full_332_x.json"
        assert anfrage(s, "GET", "/api/ordner?feld=tageszips&pfad=%2Fetc")[0] == 400
        assert anfrage(s, "GET", "/api/berichte?ausgabe=%2Fetc")[0] == 400
        assert anfrage(s, "POST", "/api/dialog", {"feld": "tageszips"})[0] == 404               # kein Systemdialog
        status, r = anfrage(s, "POST", "/api/befehl", formular(tageszips="/etc"))
        assert status == 400 and "freigegebenen" in r["fehler"]
    finally:
        s.shutdown()
        s.server_close()
