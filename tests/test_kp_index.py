"""Kp-Index des GFZ Potsdam: Auswertung gespeicherter Antworten, ohne Internet."""
import datetime as dt, json, zipfile
import pytest

UTC = dt.timezone.utc
VON, BIS = dt.date(2026, 12, 14), dt.date(2026, 12, 15)


def gfz_antworten(von=VON, tage=2, kp=None, status="pre") -> tuple[bytes, bytes]:
    """Antworten wie von kp.gfz.de/app/json für index=Kp und index=Ap."""
    zeiten = [dt.datetime.combine(von, dt.time(), UTC) + dt.timedelta(hours=3 * i) for i in range(8 * tage)]
    kp = kp or [2.333, 2.333, 2.0, 2.0, 2.0, 2.333, 2.333, 2.667, 1.667, 3.0, 3.0, 5.333, 2.667, 2.333, 1.667, 3.0][:8 * tage]
    meta = {"license": "CC BY 4.0", "source": "GFZ Potsdam"}
    roh_kp = json.dumps({"Kp": kp, "datetime": [z.strftime("%Y-%m-%dT%H:%M:%SZ") for z in zeiten], "meta": meta,
                         "status": [status] * len(zeiten)}).encode()
    tage_ = [von + dt.timedelta(days=i) for i in range(tage)]
    roh_ap = json.dumps({"Ap": [9.0, 12.0][:tage], "Apstatus": [status] * tage,
                         "datetime": [f"{t.isoformat()}T00:00:00Z" for t in tage_], "meta": meta}).encode()
    return roh_kp, roh_ap


def test_kp_text_drittel():
    from enams.quellen.kp_index import kp_text
    assert [kp_text(x) for x in (0.0, 0.333, 1.667, 2.0, 2.333, 2.667, 8.667, 9.0, None)] == \
        ["0o", "0+", "2-", "2o", "2+", "3-", "9-", "9o", "–"]


def test_verbinden_byte_genau_und_auswerten():
    from enams.quellen.kp_index import verbinde, parse, tageswerte
    roh_kp, roh_ap = gfz_antworten()
    roh = verbinde(roh_kp, roh_ap)
    assert roh_kp in roh and roh_ap in roh and json.loads(roh)["Kp"] == json.loads(roh_kp)
    k = parse(roh, VON, BIS)
    assert len(k.werte) == 16 and k.vorlaeufig and k.werte[0]["beginn"] == dt.datetime(2026, 12, 14, tzinfo=UTC)
    t = tageswerte(k, VON, BIS)
    assert t[0]["kp_text"] == ["2+", "2+", "2o", "2o", "2o", "2+", "2+", "3-"] and t[0]["kp_max_text"] == "3-"
    assert t[0]["ap"] == 9.0 and not t[0]["sturm"] and t[0]["vollstaendig"]
    assert t[1]["sturm"] and t[1]["kp_max_text"] == "5+"                        # 5,333 ab Kp 5: Sturm


def test_zeitraum_gefiltert_und_fehlende_werte():
    from enams.quellen.kp_index import verbinde, parse, tageswerte
    k = parse(verbinde(*gfz_antworten()), VON, VON)                               # nur der erste Tag
    assert len(k.werte) == 8 and len(k.tage) == 1
    t = tageswerte(k, VON, VON + dt.timedelta(days=1))                            # Folgetag noch ohne Werte
    assert t[1]["kp"] == [None] * 8 and t[1]["kp_max_text"] == "–" and t[1]["ap"] is None and not t[1]["vollstaendig"]


def test_endgueltig_nicht_vorlaeufig():
    from enams.quellen.kp_index import verbinde, parse
    assert not parse(verbinde(*gfz_antworten(status="def")), VON, BIS).vorlaeufig


def test_fehler_ohne_daten_und_kaputt():
    from enams.quellen.kp_index import verbinde, parse, KpFehler
    with pytest.raises(KpFehler, match="kein gültiges JSON"):
        verbinde(b"<html>", b"{}")
    with pytest.raises(KpFehler, match="keinen Kp-Index des GFZ"):
        parse(b'{"Kp": {}}', VON, BIS)
    with pytest.raises(KpFehler, match="keinen Kp-Index"):
        parse(verbinde(*gfz_antworten()), dt.date(2027, 1, 1), dt.date(2027, 1, 2))


def test_abgeschaltet_ruft_nichts_ab():
    from enams.quellen.kp_index import abrufen, KpFehler
    with pytest.raises(KpFehler, match="abgeschaltet"):
        abrufen(VON, BIS, {"kp_index": {"enabled": False}})


def test_url_nur_zeitraum():
    from enams.quellen.kp_index import url, STANDARD
    u = url(STANDARD, "Kp", VON, BIS)
    assert u.startswith("https://kp.gfz.de/app/json/?") and "index=Kp" in u
    assert "start=2026-12-14T00%3A00%3A00Z" in u and "end=2026-12-15T23%3A59%3A59Z" in u and "lat" not in u


def test_lade_datei_aus_rohdaten_zip_und_json(tmp_path):
    from enams.quellen.kp_index import verbinde, lade_datei, DATEINAME
    roh = verbinde(*gfz_antworten())
    z = tmp_path / "x_Rohdaten.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(DATEINAME, roh)
    k = lade_datei(z, VON, BIS)
    assert k.roh == roh and "gespeicherter Datei" in k.abruf
    j = tmp_path / "x_Kp-gfz.json"
    j.write_bytes(roh)
    assert lade_datei(j, VON, BIS).sha256 == k.sha256


def test_protokoll_mit_lizenz_und_zitaten():
    from enams.quellen.kp_index import verbinde, parse, protokoll
    p = protokoll(parse(verbinde(*gfz_antworten()), VON, BIS), None)
    assert p["verfuegbar"] and p["lizenz"]["name"] == "CC BY 4.0" and "creativecommons.org/licenses/by/4.0" in p["lizenz"]["url"]
    assert "GFZ" in p["quelle"] and {z["url"] for z in p["zitate"]} == {"https://doi.org/10.1029/2020SW002641",
                                                                      "https://doi.org/10.5880/Kp.0001"}
    assert p["aufbereitung"] and p["vorlaeufig"]
    assert protokoll(None, "GFZ nicht erreichbar") == {"verfuegbar": False, "grund": "GFZ nicht erreichbar"}


def test_ki_eingabe_alle_3h_werte_und_zahlen_erlaubt():
    from enams.quellen.kp_index import verbinde, parse, ki_eingabe
    from enams.bericht.ki import erlaubte_zahlen, fremde_zahlen
    e = ki_eingabe(parse(verbinde(*gfz_antworten()), VON, BIS), VON, BIS)
    assert [len(t["kp_je_3h_ab_00_utc"]) for t in e["tage"]] == [8, 8] and e["tage"][1]["kp_max"] == "5+"
    assert e["tage"][0]["ap"] == 9 and e["vorlaeufig"]
    erlaubt = erlaubte_zahlen(e)
    assert fremde_zahlen("Am 15.12. erreichte der Kp 5+ (Sturm ab Kp 5), Ap 12.", erlaubt) == []
    assert fremde_zahlen("Kp 7o am 15.12.", erlaubt) == ["7"]


def test_bericht_mit_kp_datei(synthetischer_bericht_kp):
    """Kp-Datei liegt dem Bericht bei, steht in Prüfsummen und Protokoll (mit Lizenz) und im Bericht mit Quelle und Lizenz."""
    import hashlib
    e, kp_datei = synthetischer_bericht_kp
    datei = e.dateien["kp"]
    assert datei.name.endswith("_Kp-gfz.json") and datei.read_bytes() == kp_datei.read_bytes()
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["kp_index"]["berichtsdatei"] == datei.name
    assert protokoll["kp_index"]["sha256"] == hashlib.sha256(datei.read_bytes()).hexdigest()
    assert protokoll["kp_index"]["lizenz"]["name"] == "CC BY 4.0"
    assert datei.name in e.dateien["pruefsummen"].read_text(encoding="utf-8")
    html = e.dateien["html"].read_text(encoding="utf-8")
    assert 'id="kp-index"' in html and "CC BY 4.0" in html and "https://creativecommons.org/licenses/by/4.0/" in html
    assert "https://doi.org/10.1029/2020SW002641" in html and "https://doi.org/10.5880/Kp.0001" in html
    assert "GFZ Helmholtz-Zentrum für Geowissenschaften" in html and "Abbildung 2 – DCF77" in html


def test_bericht_ohne_kp_hinweistext(synthetischer_bericht_ohne_kp):
    import re
    e = synthetischer_bericht_ohne_kp
    html = re.sub(r"<[^>]+>", "", e.dateien["html"].read_text(encoding="utf-8"))      # ohne Glossar-Links
    assert "Der Kp-Index konnte nicht automatisch bestimmt werden." in html and "Abbildung 1 – DCF77" in html
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["kp_index"] == {"verfuegbar": False, "grund": "Abruf des Kp-Index in der Konfiguration abgeschaltet (kp_index.enabled)"}
    assert "kp" not in e.dateien


@pytest.fixture
def _synthetisch(tmp_path, cfg, ohne_diagramme):
    """Kleiner Bericht aus synthetischen Tagesdateien (wie test_bericht), nur HTML, ohne Rohdaten-ZIP."""
    from test_bericht import _tages_zip
    from enams.bericht.erzeugen import Auftrag, erzeuge
    tag = dt.date(2026, 12, 14)
    ordner = tmp_path / "tageszips"
    ordner.mkdir()
    _tages_zip(ordner, 999, tag, seed=1)

    def lauf(kp_datei=None):
        return erzeuge(Auftrag(tageszips=ordner, von=tag, bis=tag, ausgabe=tmp_path / "aus", cfg=cfg, baender=["80 m"],
                               rohdaten_zip=False, pdf=False, ki=False, kp_datei=kp_datei,
                               erzeugt_utc=dt.datetime(2026, 12, 15, 10, 0, tzinfo=UTC)))
    return lauf, tmp_path, tag


@pytest.fixture
def synthetischer_bericht_kp(_synthetisch):
    from enams.quellen.kp_index import verbinde
    lauf, tmp_path, tag = _synthetisch
    kp_datei = tmp_path / "vorher_Kp-gfz.json"
    kp_datei.write_bytes(verbinde(*gfz_antworten(tag, 1)))
    return lauf(kp_datei), kp_datei


@pytest.fixture
def synthetischer_bericht_ohne_kp(_synthetisch):
    lauf, _, _ = _synthetisch
    return lauf()
