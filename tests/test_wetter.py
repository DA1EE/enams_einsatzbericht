"""Wetterdaten (Bright Sky / Open-Meteo): Auswertung gespeicherter Antworten, ohne Internet."""
import datetime as dt, json, zipfile
import pytest

UTC = dt.timezone.utc
VON, BIS = dt.date(2026, 11, 23), dt.date(2026, 11, 24)


def brightsky_antwort(von=VON, tage=2, gewitter_stunde=None, typ="historical") -> bytes:
    """Antwort wie von api.brightsky.dev/weather: eine Stunde vor und nach dem Zeitraum, zwei Stationen."""
    start = dt.datetime.combine(von, dt.time(), UTC) - dt.timedelta(hours=1)
    weather = []
    for i in range(tage * 24 + 2):
        t = start + dt.timedelta(hours=i)
        weather.append({"timestamp": t.isoformat(), "source_id": 1 if i % 6 else 2, "temperature": 2.0 + (i % 24) / 4,
                        "precipitation": 0.5 if 10 <= i % 24 <= 13 else 0.0, "wind_speed": 10.0 + i % 5,
                        "wind_gust_speed": 25.0 + i % 7, "condition": "thunderstorm" if i == gewitter_stunde else "dry"})
    sources = [{"id": 1, "station_name": "Bayreuth", "distance": 3400, "observation_type": typ},
               {"id": 2, "station_name": "Hof", "distance": 41800, "observation_type": "synop"}]
    return json.dumps({"weather": weather, "sources": sources}).encode()


def test_brightsky_zeitraum_stationen_hinweise():
    from enams.quellen.wetter import parse_brightsky, tageswerte
    w = parse_brightsky(brightsky_antwort(gewitter_stunde=15), VON, BIS)
    assert len(w.stunden) == 48 and w.stunden[0]["zeit"] == dt.datetime(2026, 11, 23, 0, 0, tzinfo=UTC)   # Ränder gefiltert
    assert [s["name"] for s in w.stationen] == ["Bayreuth", "Hof"] and w.stationen[0]["abstand_km"] == 3.4
    assert any("vorläufig" in h for h in w.hinweise) and any("DWD" in h for h in w.hinweise)
    t = tageswerte(w)
    assert [x["tag"] for x in t] == [VON, BIS] and t[0]["stunden"] == 24 and t[0]["gewitter_h"] == 1 and t[1]["gewitter_h"] == 0
    assert t[0]["niederschlag"] == 2.0 and t[0]["t_min"] == 2.0 and t[0]["boe_max"] == 31.0


def test_brightsky_ohne_daten_und_kaputt():
    from enams.quellen.wetter import parse_brightsky, WetterFehler
    with pytest.raises(WetterFehler, match="keine Wetterdaten"):
        parse_brightsky(json.dumps({"weather": [], "sources": []}).encode(), VON, BIS)
    with pytest.raises(WetterFehler, match="kein gültiges JSON"):
        parse_brightsky(b"<html>", VON, BIS)


def test_open_meteo():
    from enams.quellen.wetter import parse_open_meteo, tageswerte
    zeiten = [(dt.datetime(2026, 11, 23) + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(48)]
    roh = json.dumps({"latitude": 49.9, "longitude": 11.6, "hourly": {
        "time": zeiten, "temperature_2m": [1.0] * 47 + [None], "precipitation": [0.1] * 47 + [None],
        "wind_speed_10m": [5.0] * 48, "wind_gusts_10m": [12.0] * 48, "weather_code": [95] + [3] * 47}}).encode()
    w = parse_open_meteo(roh, VON, BIS)
    assert len(w.stunden) == 47 and "Open-Meteo.com" in w.hinweise[0]           # letzte Stunde noch ohne Archivwert
    assert tageswerte(w)[0]["gewitter_h"] == 1


def test_urls_nur_gerundete_koordinaten():
    from enams.quellen.wetter import url_brightsky, url_open_meteo, STANDARD
    u = url_brightsky(STANDARD, 49.9, 11.6, VON, BIS)
    assert "lat=49.9&lon=11.6" in u and "max_dist=50000" in u and "last_date=2026-11-25T00%3A00%2B00%3A00" in u
    assert "latitude=49.9&longitude=11.6" in url_open_meteo(STANDARD, 49.9, 11.6, VON, BIS)


def test_abgeschaltet_ruft_nichts_ab():
    from enams.quellen.wetter import abrufen, WetterFehler
    with pytest.raises(WetterFehler, match="abgeschaltet"):
        abrufen({"lat": 49.9, "lon": 11.6, "land": "DE"}, VON, BIS, {"weather": {"enabled": False}})


def test_lade_datei_aus_rohdaten_zip(tmp_path):
    from enams.quellen.wetter import lade_datei
    roh = brightsky_antwort()
    z = tmp_path / "x_Rohdaten.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("wetter/brightsky.json", roh)
    w = lade_datei(z, VON, BIS)
    assert w.roh == roh and w.datei == "wetter/brightsky.json" and "gespeicherter Datei" in w.abruf
