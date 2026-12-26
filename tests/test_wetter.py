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


# ---------- time reference: hours by their beginning ----------

FELDER = {"temperatur": 0, "niederschlag": 100, "wind": 200, "boe": 300, "bewoelkung": 400, "feuchte": 500, "sonnenschein": 600}


def _antwort(dienst: str, zeilen: int) -> bytes:
    """Answer with `zeilen` rows from VON 00:00 on. Every value names its field (hundreds) and its row; thunderstorm in row 20."""
    zeiten = [(dt.datetime.combine(VON, dt.time(), UTC) + dt.timedelta(hours=i)).isoformat() for i in range(zeilen)]
    if dienst == "brightsky":
        namen = ("temperature", "precipitation", "wind_speed", "wind_gust_speed", "cloud_cover", "relative_humidity", "sunshine")
        return json.dumps({"weather": [{"timestamp": t, "condition": "thunderstorm" if i == 20 else "dry",
                                        **{n: b + i for n, b in zip(namen, FELDER.values())}} for i, t in enumerate(zeiten)]}).encode()
    namen = ("temperature_2m", "precipitation", "wind_speed_10m", "wind_gusts_10m", "cloud_cover", "relative_humidity_2m")
    return json.dumps({"hourly": {"time": [t[:16] for t in zeiten], "weather_code": [95 if i == 20 else 3 for i in range(zeilen)],
                                  **{n: [b + i for i in range(zeilen)] for n, b in zip(namen, FELDER.values())},
                                  "sunshine_duration": [60 * (600 + i) for i in range(zeilen)]}}).encode()


@pytest.mark.parametrize("dienst, davor", [("brightsky", {"niederschlag", "sonnenschein", "wind", "boe"}),
                                           ("open-meteo", {"niederschlag", "sonnenschein"})])
def test_werte_einer_stunde_stehen_bei_ihrem_beginn(dienst, davor):
    """The services give sums, means and maxima of an hour with the time stamp at its end, momentary values with their time."""
    from enams.quellen import wetter
    lesen = {"brightsky": wetter.parse_brightsky, "open-meteo": wetter.parse_open_meteo}[dienst]
    start = dt.datetime.combine(VON, dt.time(), UTC)
    assert lesen(_antwort(dienst, 60), VON, BIS).stunden == [
        {"zeit": start + dt.timedelta(hours=h), "gewitter": h == 20, **{k: b + h + (k in davor) for k, b in FELDER.items()}}
        for h in range(48)]
    letzte = lesen(_antwort(dienst, 48), VON, BIS).stunden[-1]                   # row at the end of the last hour not delivered
    assert letzte["zeit"] == start + dt.timedelta(hours=47) and {k for k, v in letzte.items() if v is None} == davor


def test_regen_bis_mitternacht_gehoert_zum_alten_tag():
    from enams.quellen.wetter import parse_brightsky, tageswerte
    um_mitternacht = {0: 1.0, 24: 2.0, 48: 4.0}                                  # 1 mm fell before the period
    zeilen = [{"timestamp": (dt.datetime.combine(VON, dt.time(), UTC) + dt.timedelta(hours=i)).isoformat(),
               "precipitation": um_mitternacht.get(i, 0.0)} for i in range(49)]
    w = parse_brightsky(json.dumps({"weather": zeilen}).encode(), VON, BIS)
    assert [(t["tag"], t["niederschlag"], t["stunden"]) for t in tageswerte(w)] == [(VON, 2.0, 24), (BIS, 4.0, 24)]


def test_anteile_der_stationen_nur_im_zeitraum():
    from enams.quellen.wetter import parse_brightsky
    assert [s["anteil"] for s in parse_brightsky(brightsky_antwort(), VON, BIS).stationen] == [40 / 48, 8 / 48]


def test_open_meteo_einen_tag_mehr_aber_hoechstens_bis_heute():
    """The last hour of the period stands in the first row of the next day; a day after today is refused with HTTP 400."""
    from urllib.parse import parse_qs, urlsplit
    from enams.quellen.wetter import url_open_meteo, STANDARD

    def zeitraum(bis):
        q = parse_qs(urlsplit(url_open_meteo(STANDARD, 49.9, 11.6, VON, bis)).query)
        return dt.date.fromisoformat(q["start_date"][0]), dt.date.fromisoformat(q["end_date"][0])
    assert zeitraum(BIS) == (VON, BIS + dt.timedelta(days=1))
    heute = dt.datetime.now(UTC).date()
    for bis in (heute, heute + dt.timedelta(days=3)):
        assert heute <= zeitraum(bis)[1] <= dt.datetime.now(UTC).date()          # not equal only if midnight passes just now
