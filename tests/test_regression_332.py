"""Regressionstests mit den Beispieldaten von Station 332 (Architektur 2a)."""
import datetime as dt
import numpy as np
import pandas as pd
import pytest
from conftest import TESTDATEN, KW48

pytestmark = pytest.mark.testdaten
UTC = dt.timezone.utc


def test_csv_tagesdatei():
    from enams.quellen.csv_dateien import lese_tageszip
    sp = lese_tageszip(TESTDATEN / "332_2026-11-30.zip", "Peak")
    assert sp.station == 332 and sp.art == "Peak"
    assert len(sp.frequenzen_hz) == 3166 and len(sp.zeiten_utc) == 138
    assert sp.raster_minuten() == 10
    assert sp.zeiten_utc[-1] == dt.datetime(2026, 11, 30, 22, 50, tzinfo=UTC)


def test_datenbank_vollstaendig_und_versatz(db_messungen):
    assert len(db_messungen) == 144                                         # Datenbank hat alle Messungen
    assert {m["meta"]["versatz_mstart_min"] for m in db_messungen} == {60}  # M_Start 1 h vor echter Messzeit
    assert min(m["messzeit_utc"] for m in db_messungen) == dt.datetime(2026, 11, 30, 1, 0, tzinfo=UTC)
    assert all(len(m["rms_dbuvm"]) == 101704 and len(m["peak_dbuvm"]) == 3166 for m in db_messungen)
    assert {m["meta"]["R_VERS"] for m in db_messungen} == {"2023-08-06"}
    assert {m["meta"]["P_VERS"] for m in db_messungen} == {"2025-01-08"}


@pytest.mark.parametrize("art,schluessel", [("RMS", "rms_dbuvm"), ("Peak", "peak_dbuvm")])
def test_kalibrierung_db_gleich_csv(db_messungen, cfg, art, schluessel):
    """Datenbankwert + 106,99 dB entspricht der kalibrierten CSV auf 0,01 dB."""
    from enams.quellen.csv_dateien import lese_tageszip
    from enams.merkmale import kalibrier_gegenprobe
    csv = lese_tageszip(TESTDATEN / "332_2026-11-30.zip", art)
    db = {m["messzeit_utc"]: m[schluessel] for m in db_messungen}
    gemeinsam = [j for j, t in enumerate(csv.zeiten_utc) if t in db]
    assert len(gemeinsam) == 132                      # 00:00–00:50 liegt in der Datenbank beim Vortag
    a = csv.werte_dbuvm[:, gemeinsam]
    b = np.column_stack([db[csv.zeiten_utc[j]] for j in gemeinsam])
    assert np.nanmax(np.abs(a - b)) <= 0.011
    assert kalibrier_gegenprobe(a, b, dt.date(2026, 11, 30), cfg) == []


def test_kalibrierdatensatz():
    from enams.quellen.sqldump import lese_tabelle
    from enams.quellen.datenbank import dekodiere_kalibrierung
    k = dekodiere_kalibrierung(lese_tabelle(str(TESTDATEN / "alignment.sql"), "alignmentdata")[0])
    assert k["station"] == 332 and k["kalibrierdatum_utc"] == dt.datetime(2026, 7, 6, 11, 40)
    assert k["band_trennung_hz"] == 7.5e6
    assert len(k["CAL_1"]) == 31616 and len(k["CAL_2"]) == 86124


def test_geraetebuch():
    from enams.quellen.geraetebuch import finde_geraetebuch, lese_geraetebuch, einsatz_fuer, umfeld, umfeld_wert
    pfad = finde_geraetebuch(TESTDATEN)
    if pfad is None:
        pytest.skip("kein Export des Gerätebuchs (enams-logbook_*.json oder enams-full_*.json) in den Testdaten")
    gb = lese_geraetebuch(pfad)
    assert gb["station"] == {"id": 332, "name": "Franken 2", "seriennummer": "35"}
    t = dt.datetime(2026, 11, 30, 12, tzinfo=UTC)
    e = einsatz_fuer(gb, t)
    assert e["standort"] == "Bayreuth" and (e["lat"], e["lon"], e["land"]) == (49.9, 11.6, "DE")   # auf 0,1° gerundet
    assert umfeld_wert(umfeld(gb, e, t, t + dt.timedelta(hours=1)), "classification") == "residential"


def _dcf_tabelle(fenster):
    from enams.dcf77 import kennzahlen
    zeilen = []
    for sp in fenster.values():
        k = kennzahlen(sp)
        for j, t in enumerate(sp.zeiten_utc):
            zeilen.append((t, k["traeger"][j], k["rauschen"][j], k["1.52 kHz"][j], k["9.15 kHz"][j]))
    return pd.DataFrame(zeilen, columns=["zeit", "traeger", "rauschen", "l152", "l915"])


def test_dcf77_kw48(kw48_dcf_fenster, cfg):
    from enams.dcf77 import bewertung, kennzahlen
    k = {n: np.concatenate([kennzahlen(sp)[n] for sp in kw48_dcf_fenster.values()])
         for n in ["1.52 kHz", "2.75 kHz", "9.15 kHz", "traeger", "rauschen"]}
    b = bewertung(k, cfg)
    assert b["1.52 kHz"]["median"] == pytest.approx(60.4, abs=0.1)
    assert b["1.52 kHz"]["anteil_gueltig"] == pytest.approx(0.899, abs=0.005)
    assert b["differenz_915_152"]["median"] == pytest.approx(0.12, abs=0.05)


def test_merkmale_kw48(kw48_dcf_fenster, cfg):
    from enams.merkmale import luecken, dcf77_regeln, nummerieren
    vorhanden = {t for sp in kw48_dcf_fenster.values() for t in sp.zeiten_utc}
    f = nummerieren(luecken(KW48, vorhanden, 10, cfg) + dcf77_regeln(_dcf_tabelle(kw48_dcf_fenster), 10, cfg))
    assert [x.typ for x in f] == ["Datenlücke", "Datenlücke", "DCF77 Bandbreitenabweichung", "Gerätefehler",
                                  "Datenlücke", "DCF77 Bandbreitenabweichung"]
    assert len(f[0].spans) == 7                       # systematische Lücke 23:00–00:00 an 7 Tagen
    assert f[3].spans == [(dt.datetime(2026, 11, 27, 7, 10, tzinfo=UTC), dt.datetime(2026, 11, 27, 7, 40, tzinfo=UTC))]
    assert len(f[5].spans) == 2                       # So 12:50–13:00 und 13:20–13:40 zusammengefasst
