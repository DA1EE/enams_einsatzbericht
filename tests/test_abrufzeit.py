"""Measurements after the retrieval of a day file are not retrieved yet, which is a note and no outage (luecken 1.0.0)."""
import datetime as dt, zipfile
import pytest
from enams.merkmale import luecken
from enams.quellen.tagesdateien import abrufzeit, schreibe_tageszip
from test_bericht import _tages_zip

UTC = dt.timezone.utc
TAG = dt.date(2026, 11, 23)


def _um(stunde, minute=0, tag=TAG):
    return dt.datetime.combine(tag, dt.time(stunde, minute), UTC)


def _zeiten(tag, *ohne):
    """Grid of 10 min without the measurements in the given ranges of hours."""
    alle = [_um(0, tag=tag) + dt.timedelta(minutes=10 * i) for i in range(144)]
    return {t for t in alle if not any(a <= t.hour + t.minute / 60 < b for a, b in ohne)}


def _stempel(pfad, zeit):
    """Give the files in a ZIP this time stamp, as the device does (local time)."""
    with zipfile.ZipFile(pfad) as z:
        inhalt = [(i.filename, z.read(i)) for i in z.infolist()]
    with zipfile.ZipFile(pfad, "w") as z:
        for name, daten in inhalt:
            z.writestr(zipfile.ZipInfo(name, zeit), daten)


def _befund(merkmale):
    return [(f.kategorie, f.schwere, f"{f.spans[0][0]:%H:%M}", f"{f.spans[0][1]:%H:%M}") for f in merkmale]


@pytest.mark.parametrize("abruf, erwartet", [
    (_um(20, 15), [("NOCH_NICHT_ABGERUFEN", "info", "20:20", "00:00")]),
    (_um(20, 12), [("NOCH_NICHT_ABGERUFEN", "info", "20:20", "00:00")]),
    (_um(22, 51), [("KEINE_MESSDATEN", "warnung", "20:20", "22:50"), ("NOCH_NICHT_ABGERUFEN", "info", "22:50", "00:00")]),
    (_um(6, tag=TAG + dt.timedelta(days=1)), [("KEINE_MESSDATEN", "warnung", "20:20", "00:00")]),
    (_um(12), [("KEINE_MESSDATEN", "warnung", "20:20", "00:00")]),               # before the last measurement: cannot be right
    (None, [("KEINE_MESSDATEN", "warnung", "20:20", "00:00")])])
def test_luecke_am_abruf_geteilt(cfg, abruf, erwartet):
    f = luecken([TAG], _zeiten(TAG, (20.3, 24)), 10, cfg, abgerufen={TAG: abruf} if abruf else None)
    assert _befund(f) == erwartet
    if erwartet[0][0] == "NOCH_NICHT_ABGERUFEN":
        assert f[0].text == f"Messungen 20:20–00:00 UTC noch nicht abgerufen (Tagesdatei von {abruf:%H:%M} UTC)"


def test_luecke_vor_dem_abruf_bleibt_ausfall(cfg):
    f = luecken([TAG], _zeiten(TAG, (8, 10), (23, 24)), 10, cfg, abgerufen={TAG: _um(22, 52)})
    assert _befund(f) == [("KEINE_MESSDATEN", "warnung", "08:00", "10:00"), ("NOCH_NICHT_ABGERUFEN", "info", "23:00", "00:00")]


def test_taeglich_zu_fruehe_tagesdatei_bleibt_warnung(cfg):
    """An export before midnight on every day is a setting to correct, not a single early retrieval."""
    tage = [TAG + dt.timedelta(days=i) for i in range(5)]
    vorhanden = set().union(*(_zeiten(t, (23, 24)) for t in tage))
    f = luecken(tage, vorhanden, 10, cfg, abgerufen={t: _um(22, 52, t) for t in tage})
    assert [(x.kategorie, x.schwere, len(x.spans)) for x in f] == [("SYSTEMATISCHE_LUECKE", "warnung", 5)]


def test_abrufzeit_aus_der_datei_des_geraets(tmp_path):
    """Local time of the device, in winter and in summer; the date of the file itself does not matter."""
    _tages_zip(tmp_path, 999, TAG)
    pfad = tmp_path / f"999_{TAG}.zip"
    for zeit, erwartet in (((2026, 11, 23, 23, 52, 0), _um(22, 52)), ((2026, 7, 1, 23, 52, 0), _um(21, 52, dt.date(2026, 7, 1)))):
        _stempel(pfad, zeit)
        assert abrufzeit(pfad) == erwartet
    pfad.write_bytes(b"no zip")
    assert abrufzeit(pfad) is None


def test_abrufzeit_der_ergaenzung_gilt(tmp_path):
    """Retrieved from the device database: time in the mark of the program; the latest retrieval counts."""
    import numpy as np
    _tages_zip(tmp_path, 999, TAG, fehlend_ab=138)
    pfad, spaeter = tmp_path / f"999_{TAG}.zip", _um(6, tag=TAG + dt.timedelta(days=1))
    _stempel(pfad, (2026, 11, 23, 23, 52, 0))
    f = np.array([1e5, 2e5])
    messung = {"messzeit_utc": _um(23), "f_rms": f, "f_peak": f, "rms_dbuvm": f * 0, "peak_dbuvm": f * 0}
    schreibe_tageszip(tmp_path / f"999_{TAG}_ergaenzung.zip", 999, TAG, [messung], spaeter, "ENAMS-Auswertung 0.64.0", ergaenzt=pfad.name)
    assert abrufzeit(pfad) == spaeter


def test_abrufzeit_erreicht_den_bericht(tmp_path, cfg):
    from enams.bericht.daten import lade
    _tages_zip(tmp_path, 999, TAG, fehlend_ab=120)
    _stempel(tmp_path / f"999_{TAG}.zip", (2026, 11, 23, 20, 52, 0))             # 19:52 UTC, the last measurement is 19:50
    d = lade(tmp_path, [TAG], cfg, ["80 m"])
    assert d.abgerufen == {TAG: _um(19, 52)}
    assert _befund(luecken(d.tage, d.vorhanden, d.raster_min, cfg, abgerufen=d.abgerufen)) == [("NOCH_NICHT_ABGERUFEN", "info", "20:00", "00:00")]
