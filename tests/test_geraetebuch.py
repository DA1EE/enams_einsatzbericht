"""Gerätebuch aus der App (Anhang G): Export enams-logbook/1 und Gesamtexport enams-full/1, Schema, Umfeld.
Erfundene Daten nach dem Beispiel in G.14 (Station 100, Musterstadt)."""
import datetime as dt, json
import pytest

UTC = dt.timezone.utc
EINSATZ = "66989ccb-1dc7-4646-9d2b-36a270805095"
FRUEHER = "11111111-2222-4333-8444-555555555555"


def _uid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


UMFELD = {"classification": "residential", "solar_plant": "yes", "wallbox": "no", "heat_pump": None,
          "battery_storage": "no", "powerline": "no"}                     # Musterstadt, ohne Wallbox


def logbook(**kopf) -> dict:
    """Export enams-logbook/1 ohne Zeitraumangabe: früherer Einsatz bis 31.10. (reines Datum) und Musterstadt, laufend."""
    return {"format": "enams-logbook/1", "station": 100, "app_version": "0.3.0", "schema_version": 2,
            "created_utc": "2026-12-08T10:00:00Z", "deployment_uid": None,
            "period": {"from": "2026-10-01T00:00:00Z", "to": "2026-12-08T10:00:00Z"},
            "device": {"enams_id": 100, "device_name": "Musterstation", "serial_number": "007"},
            "deployments": [
                {"uid": EINSATZ, "start_utc": "2026-11-16T00:00:00Z", "end_utc": None, "location_name": "Musterstadt",
                 "latitude_deg": 50, "longitude_deg": 10, "country": "DE", "central_transfer_allowed": True, **UMFELD},
                {"uid": FRUEHER, "start_utc": "2026-10-01T00:00:00Z", "end_utc": "2026-10-31T23:59:59Z",
                 "location_name": "Beispieldorf", "latitude_deg": 51.3, "longitude_deg": -0.1, "country": "GB",
                 "central_transfer_allowed": False, "classification": "rural", "solar_plant": None, "wallbox": None,
                 "heat_pump": None, "battery_storage": None, "powerline": None}],
            **kopf}


def gesamtexport() -> dict:
    """Derselbe Stand als enams-full/1, dazu ein stornierter Einsatz."""
    lb = logbook()
    einsaetze = [e | {"remark": None, "recorded_utc": "2026-11-16T08:00:00Z", "cancelled_utc": None, "cancel_reason": None,
                      "row_version": 1} for e in lb["deployments"]]
    einsaetze.append({**einsaetze[0], "uid": _uid(98), "location_name": "Irrtum", "start_utc": "2026-12-05T00:00:00Z",
                      "wallbox": "yes", "cancelled_utc": "2026-12-05T09:00:00Z", "cancel_reason": "falsch angelegt"})
    return {"format": "enams-full/1", "app_version": "0.3.0", "schema_version": 2, "created_utc": "2026-12-08T10:00:00Z",
            "device": {"uid": _uid(97), **lb["device"], "updated_utc": "2026-11-16T08:00:00Z", "row_version": 1},
            "categories": [{"uid": _uid(96), "name": "Wallbox", "created_utc": "2026-12-01T08:00:00Z"}],
            "deployments": einsaetze, "interventions": [], "change_log": []}


def _schreibe(tmp_path, daten, name="enams-logbook_100.json"):
    p = tmp_path / name
    p.write_text(json.dumps(daten), encoding="utf-8")
    return p


def _t(monat, tag, stunde=0):
    return dt.datetime(2026, monat, tag, stunde, tzinfo=UTC)


@pytest.mark.parametrize("erzeuge", [logbook, gesamtexport])
def test_lesen(tmp_path, erzeuge):
    """Beide Formate ergeben dasselbe Gerätebuch: Einsätze nach Beginn, Stornierte weg, Umfeld am Einsatz."""
    from enams.quellen.geraetebuch import lese_geraetebuch, einsatz_fuer
    gb = lese_geraetebuch(_schreibe(tmp_path, erzeuge()))
    assert gb["station"] == {"id": 100, "name": "Musterstation", "seriennummer": "007"}
    assert [(e["standort"], e["von"], e["bis"]) for e in gb["einsaetze"]] == [
        ("Beispieldorf", _t(10, 1), dt.datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC)), ("Musterstadt", _t(11, 16), None)]
    e = einsatz_fuer(gb, _t(12, 2, 15))
    assert (e["uid"], e["lat"], e["lon"], e["land"]) == (EINSATZ, 50.0, 10.0, "DE")
    assert isinstance(e["lat"], float)                                     # 50 im JSON ist ein int
    assert e["umfeld"] == UMFELD                                            # nicht vom stornierten Einsatz „Irrtum“
    assert gb["einsaetze"][0]["umfeld"]["classification"] == "rural"


def test_ende_als_reines_datum():
    """…T23:59:59Z bleibt unverändert (G.3): die letzte Sekunde gehört zu keinem Einsatz, der Tag zählt aber ganz."""
    from enams.quellen.geraetebuch import einsatz_fuer, einsatz_abschnitte, einsatz_tage
    ende = dt.datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC)
    gb = {"einsaetze": [{"von": _t(10, 1), "bis": ende, "standort": "A"}, {"von": _t(11, 1), "bis": None, "standort": "B"}]}
    assert einsatz_fuer(gb, ende - dt.timedelta(minutes=10))["standort"] == "A"
    assert einsatz_fuer(gb, ende) is None and einsatz_fuer(gb, _t(11, 1))["standort"] == "B"
    tage = [dt.date(2026, 10, 30), dt.date(2026, 10, 31), dt.date(2026, 11, 1)]
    assert [(x["einsatz"]["standort"], x["tage"], x["teiltage"]) for x in einsatz_abschnitte(gb, tage)] == [
        ("A", tage[:2], []), ("B", tage[2:], [])]
    assert einsatz_tage(gb["einsaetze"][0], dt.date(2026, 12, 8)) == (dt.date(2026, 10, 1), dt.date(2026, 10, 31))


def test_umfeld(tmp_path):
    """Alle sechs Angaben des Einsatzes im Bericht, unbekannt = null. Ändert sich das Umfeld, gibt es einen neuen
    Einsatz am selben Standort (G.14: ab 01.12. mit Wallbox); jeder Einsatz hat sein eigenes Umfeld."""
    from enams.quellen.geraetebuch import lese_geraetebuch, einsatz_fuer, umfeld, umfeld_wert, wert_text
    d = logbook()
    d["deployments"][0]["end_utc"] = "2026-12-01T00:00:00Z"
    d["deployments"].append({**d["deployments"][0], "uid": _uid(1), "start_utc": "2026-12-01T00:00:00Z", "end_utc": None,
                             "wallbox": "yes"})
    gb = lese_geraetebuch(_schreibe(tmp_path, d))
    z = umfeld(einsatz_fuer(gb, _t(11, 30, 23)))
    assert [(x["label"], x["text"]) for x in z] == [
        ("Einordnung", "Wohngebiet (residential)"), ("Solaranlage", "ja"), ("Wallbox", "nein"),
        ("Wärmepumpe", "unbekannt"), ("Batteriespeicher", "nein"), ("Powerline-Adapter (dLAN)", "nein")]
    assert umfeld_wert(z, "classification") == "residential" and umfeld_wert(z, "heat_pump") is None
    assert umfeld_wert(umfeld(einsatz_fuer(gb, _t(12, 1))), "wallbox") == "yes"
    assert umfeld(None) == [] and umfeld_wert([], "classification") is None
    assert wert_text("classification", "city") == "Stadt (city)" and wert_text("wallbox", None) == "unbekannt"


def test_unbekannte_angabe_und_station_fehlt(tmp_path):
    """Neue Angaben zum Umfeld und andere unbekannte Felder: ignoriert (G.12). Ohne Geräteangaben (station null): geduldet."""
    from enams.quellen.geraetebuch import lese_geraetebuch, umfeld
    d = logbook(station=None, device=None)
    d["deployments"][0]["garden_pond"] = "yes"
    d["extra_feld_einer_neuen_app"] = 1
    gb = lese_geraetebuch(_schreibe(tmp_path, d))
    assert gb["station"] == {"id": None, "name": None, "seriennummer": None}
    assert "garden_pond" not in gb["einsaetze"][1]["umfeld"]
    assert len(umfeld(gb["einsaetze"][1])) == 6


def test_alte_fassung_abgewiesen(tmp_path):
    """App 0.2.1: Feldkatalog site_fields und Werte mit Gültigkeit je Einsatz; erfüllt das Schema nicht (G.12, G.13 Nr. 3)."""
    from enams.quellen.geraetebuch import lese_geraetebuch, ExportFehler
    d = logbook(app_version="0.2.1", schema_version=1, site_fields=[])
    for e in d["deployments"]:
        for k in UMFELD:
            del e[k]
        e["values"] = []
    with pytest.raises(ExportFehler, match=r"alten Fassung \(App 0\.2\.1, schema_version 1.*neu exportieren"):
        lese_geraetebuch(_schreibe(tmp_path, d))


def _kaputt(pfad):
    d = logbook()
    pfad(d)
    return d


@pytest.mark.parametrize("aendern, meldung", [
    (lambda d: d.update(format="enams-logbook/2"), "Format enams-logbook/2 wird nicht unterstützt"),
    (lambda d: d.update(format="enams-interventions/1"), "Format enams-interventions/1 wird nicht unterstützt"),
    (lambda d: d.pop("device"), "'device' is a required property"),
    (lambda d: d["deployments"][0].update(country="de"), "deployments/0/country"),
    (lambda d: d["deployments"][0].update(start_utc="2026-11-16T00:00:00+01:00"), "deployments/0/start_utc"),
    (lambda d: d.update(station=101), r"Station im Kopf \(101\) und in den Geräteangaben \(100\)"),
    (lambda d: d["deployments"][1].update(end_utc="2026-11-20T00:00:00Z"), "überlappen sich"),
    (lambda d: d["deployments"][1].update(uid=EINSATZ), "kommt mehrfach vor"),
    (lambda d: d["deployments"][0].update(wallbox="ja"), "deployments/0/wallbox"),
    (lambda d: d["deployments"][0].update(classification="suburban"), "deployments/0/classification"),
    (lambda d: d["deployments"][0].pop("powerline"), "'powerline' is a required property"),
    (lambda d: d["deployments"][1].update(end_utc="2026-10-01T00:00:00Z"), "liegt nicht nach dem Beginn"),
])
def test_fehler(tmp_path, aendern, meldung):
    from enams.quellen.geraetebuch import lese_geraetebuch, ExportFehler
    with pytest.raises(ExportFehler, match=meldung):
        lese_geraetebuch(_schreibe(tmp_path, _kaputt(aendern)))


def test_kein_json(tmp_path):
    from enams.quellen.geraetebuch import lese_geraetebuch, ExportFehler
    p = tmp_path / "enams-logbook_100.json"
    p.write_text("{kein json", encoding="utf-8")
    with pytest.raises(ExportFehler, match="kein gültiges JSON"):
        lese_geraetebuch(p)


def test_neuester_export_im_ordner(tmp_path):
    """Ohne --equipment-log: der Export mit dem spätesten created_utc; bei Gleichstand der Gerätebuch-Export."""
    from enams.quellen.geraetebuch import finde_geraetebuch
    assert finde_geraetebuch(tmp_path) is None
    alt = _schreibe(tmp_path, logbook(created_utc="2026-12-01T10:00:00Z"), "enams-logbook_100_alt.json")
    assert finde_geraetebuch(tmp_path) == alt
    voll = _schreibe(tmp_path, gesamtexport(), "enams-full_100.json")
    assert finde_geraetebuch(tmp_path) == voll
    gleich = _schreibe(tmp_path, logbook(), "enams-logbook_100_neu.json")
    assert finde_geraetebuch(tmp_path) == gleich
    (tmp_path / "enams-interventions_100.json").write_text(json.dumps(logbook(created_utc="2027-01-01T00:00:00Z")))
    assert finde_geraetebuch(tmp_path) == gleich                           # Eingriffe sind kein Gerätebuch


def test_protokoll_ohne_koordinaten(tmp_path):
    from enams.quellen.geraetebuch import lese_geraetebuch, protokoll
    p = protokoll(lese_geraetebuch(_schreibe(tmp_path, logbook())))
    assert p["format"] == "enams-logbook/1" and p["station"] == 100 and p["erstellt_utc"] == "2026-12-08T10:00:00+00:00"
    assert "50" not in json.dumps(p) and protokoll(None) is None

