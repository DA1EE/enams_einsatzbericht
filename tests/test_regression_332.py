"""Regressionstests mit den Beispieldaten von Station 332 (Architektur 2a)."""
import datetime as dt
import numpy as np
import pandas as pd
import pytest
from conftest import TESTDATEN, KW48

pytestmark = pytest.mark.testdaten
UTC = dt.timezone.utc


def test_csv_tagesdatei(tageszip):
    sp = tageszip("2026-11-30", "Peak")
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
def test_kalibrierung_db_gleich_csv(db_messungen, tageszip, cfg, art, schluessel):
    """Datenbankwert + 106,99 dB entspricht der kalibrierten CSV auf 0,01 dB."""
    from enams.merkmale import kalibrier_gegenprobe
    csv = tageszip("2026-11-30", art)
    db = {m["messzeit_utc"]: m[schluessel] for m in db_messungen}
    gemeinsam = [j for j, t in enumerate(csv.zeiten_utc) if t in db]
    assert len(gemeinsam) == 132                      # 00:00–00:50 liegt in der Datenbank beim Vortag
    a = csv.werte_dbuvm[:, gemeinsam]
    b = np.column_stack([db[csv.zeiten_utc[j]] for j in gemeinsam])
    assert np.nanmax(np.abs(a - b)) <= 0.011
    assert kalibrier_gegenprobe(a, b, dt.date(2026, 11, 30), cfg) == []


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
    assert umfeld_wert(umfeld(e), "classification") == "residential"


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
    assert b["1.52 kHz"]["anteil_gueltig"] == pytest.approx(0.996, abs=0.005)
    assert b["differenz_915_152"]["median"] == pytest.approx(0.12, abs=0.05)


def test_merkmale_kw48(kw48_dcf_fenster, cfg):
    from enams.merkmale import luecken, dcf77_regeln, nummerieren
    vorhanden = {t for sp in kw48_dcf_fenster.values() for t in sp.zeiten_utc}
    f = nummerieren(luecken(KW48, vorhanden, 10, cfg) + dcf77_regeln(_dcf_tabelle(kw48_dcf_fenster), 10, cfg))
    assert [x.typ for x in f] == ["Datenlücke", "Datenlücke", "Gerätefehler", "Datenlücke"]
    assert len(f[0].spans) == 7                       # systematische Lücke 23:00–00:00 an 7 Tagen
    assert f[2].spans == [(dt.datetime(2026, 11, 27, 7, 10, tzinfo=UTC), dt.datetime(2026, 11, 27, 7, 40, tzinfo=UTC))]


def test_dcf77_regeln_am_traeger(cfg):
    """Hits up to 30 minutes apart are one finding. More energy beside the carrier is none (dropped in dcf77 1.1.0), nor is a carrier
    that is only weaker. A missing carrier counts whatever the noise does, unless both collapse: that is a device fault (1.2.0)."""
    from enams.merkmale import dcf77_regeln
    t0 = dt.datetime(2026, 11, 23, tzinfo=UTC)
    d = pd.DataFrame({"zeit": [t0 + i * dt.timedelta(minutes=10) for i in range(144)], "traeger": 60.0, "rauschen": 30.0, "l152": 60.0, "l915": 60.0})
    d.loc[[10, 13, 30], "traeger"] = 40.0
    d.loc[60:70, "l915"] = 75.0
    d.loc[80, "traeger"] = 48.0                             # only 12 dB weaker
    d.loc[[90, 100], "traeger"] = 30.0
    d.loc[[90, 100], "rauschen"] = [40.0, 23.0]             # interference beside the carrier, lower noise
    d.loc[110, ["traeger", "rauschen"]] = [0.0, 5.0]
    assert [(f.kategorie, [(a - t0).seconds // 600 for a, _ in f.spans]) for f in dcf77_regeln(d, 10, cfg)] == [
        ("GERAETEFEHLER_PEGELEINBRUCH", [110]),
        ("REFERENZSENDER_AUS", [10, 13]), ("REFERENZSENDER_AUS", [30]), ("REFERENZSENDER_AUS", [90]), ("REFERENZSENDER_AUS", [100])]
