"""Gerätedaten aus der Gerätedatenbank (Kalibrierdatum, Gerätesoftware, Umweltdaten) – ohne Datenbankverbindung."""
import datetime as dt
import pytest
from conftest import TESTDATEN

UTC = dt.timezone.utc


def _zeile(minute, r_vers="2023-08-06", p_vers="2025-01-08", temp="17.15", spannung="13.7033"):
    """Zeile aus aligneddata wie von pymysql (Spalten SPALTEN_GERAET); M_Start liegt 1 h vor der Messzeit."""
    messzeit = dt.datetime(2026, 11, 30, 1, 0, 4, tzinfo=UTC) + dt.timedelta(minutes=minute)
    return ((messzeit - dt.timedelta(hours=1)).replace(tzinfo=None, second=0), f"[{messzeit.timestamp()}]",
            r_vers, p_vers, "42.8", spannung, temp, "21.7", "985.66")


class Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args):
        self.conn.sql.append((sql, args))

    def fetchall(self):
        return self.conn.zeilen

    def fetchone(self):
        return self.conn.kalibrierung


class Verbindung:
    def __init__(self, zeilen=(), kalibrierung=None):
        self.zeilen, self.kalibrierung, self.sql, self.geschlossen = list(zeilen), kalibrierung, [], False

    def cursor(self):
        return Cursor(self)

    def close(self):
        self.geschlossen = True


def test_kalibrierdatum_standardwert_heisst_unbekannt(cfg):
    from enams.quellen.datenbank import kalibrierdatum, lese_kalibrierdatum
    assert kalibrierdatum("2019-10-01 10:00:00") is None
    assert kalibrierdatum(dt.datetime(2026, 7, 6, 11, 40)) == dt.datetime(2026, 7, 6, 11, 40)
    assert lese_kalibrierdatum(Verbindung(kalibrierung=("2026-07-06 11:40:00",)), cfg, 332) == \
        {"vorhanden": True, "datum": dt.datetime(2026, 7, 6, 11, 40)}
    assert lese_kalibrierdatum(Verbindung(kalibrierung=None), cfg, 332) == {"vorhanden": False, "datum": None}


def test_geraetedaten_ohne_spektren_und_standort(cfg):
    from enams.quellen.datenbank import lese_geraetedaten
    conn = Verbindung([_zeile(0), _zeile(10, temp=None), _zeile(24 * 60)])          # letzte Zeile: Folgetag
    von = dt.datetime(2026, 11, 30, tzinfo=UTC)
    z = lese_geraetedaten(conn, cfg, 332, von, von + dt.timedelta(days=1))
    sql = conn.sql[0][0]
    assert "PowerSpectrum" not in sql and "LOC_GEO" not in sql
    assert [x["messzeit_utc"].strftime("%H:%M") for x in z] == ["01:00", "01:10"]       # Messzeit aus M_Times
    assert z[0]["Temp_Outside"] == 17.15 and z[1]["Temp_Outside"] is None and z[0]["R_VERS"] == "2023-08-06"


def test_zusammenfassen_softwarewechsel_und_umwelt():
    from enams.quellen.datenbank import SPALTEN_GERAET, dekodiere_geraetedaten
    from enams.geraetedaten import zusammenfassen, protokoll
    zeilen = [dekodiere_geraetedaten(dict(zip(SPALTEN_GERAET, _zeile(m, p_vers=p, spannung=v))))
              for m, p, v in ((0, "2025-01-08", "13.70"), (10, "2025-01-08", "13.72"), (20, "2025-02-01", "13.74"))]
    g = zusammenfassen(zeilen, {"vorhanden": True, "datum": None})
    assert g["status"] == "ok" and g["messungen"] == 3
    assert [(s["p_vers"], s["messungen"]) for s in g["software"]] == [("2025-01-08", 2), ("2025-02-01", 1)]
    u = {x["feld"]: x for x in g["umwelt"]}
    assert set(u) == {"Temp_Outside", "Humidity", "Air_Pressure", "V_Antenna", "CPU_Temp"}
    assert (u["V_Antenna"]["min"], u["V_Antenna"]["median"], u["V_Antenna"]["max"]) == (13.70, 13.72, 13.74)
    assert protokoll(g)["software"][0]["von"] == "2026-11-30T01:00:00+00:00"
    assert protokoll(None)["status"] == "ohne_datenbank"


def test_abruf_geraetedaten(cfg, monkeypatch):
    from enams import abruf
    from enams.quellen import datenbank as db
    conn = Verbindung([_zeile(0), _zeile(10)], kalibrierung=("2026-07-06 11:40:00",))
    monkeypatch.setattr(db, "verbinde", lambda c: conn)
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: [])
    g = abruf.geraetedaten(cfg, 332, dt.date(2026, 11, 30), dt.date(2026, 11, 30))
    assert g["messungen"] == 2 and g["kalibrierung"]["datum"] == dt.datetime(2026, 7, 6, 11, 40) and conn.geschlossen
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: ["Humidity"])
    with pytest.raises(abruf.AbrufFehler, match="Humidity"):
        abruf.geraetedaten(cfg, 332, dt.date(2026, 11, 30), dt.date(2026, 11, 30))


def test_abruf_geraetedaten_nur_im_einsatz(cfg, monkeypatch):
    from enams import abruf
    from enams.quellen import datenbank as db
    zeitraum = []
    monkeypatch.setattr(db, "verbinde", lambda c: Verbindung([], kalibrierung=()))
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: [])
    monkeypatch.setattr(db, "lese_geraetedaten", lambda conn, cfg, station, von, bis: zeitraum.append((von, bis)) or [])
    monkeypatch.setattr(db, "lese_kalibrierdatum", lambda *a: {"vorhanden": False, "datum": None})
    tag, ende = dt.date(2026, 11, 30), dt.datetime(2026, 11, 30, 13, tzinfo=UTC)
    abruf.geraetedaten(cfg, 332, tag, tag, {"von": dt.datetime(2026, 11, 16, tzinfo=UTC), "bis": ende, "standort": "A"})
    assert zeitraum == [(dt.datetime(2026, 11, 30, tzinfo=UTC), ende)]


@pytest.mark.testdaten
def test_geraetedaten_aus_dump(dump_zeilen):
    from enams.quellen.sqldump import lese_tabelle
    from enams.quellen.datenbank import dekodiere_geraetedaten, kalibrierdatum
    from enams.geraetedaten import zusammenfassen
    zeilen = [dekodiere_geraetedaten(z) for z in dump_zeilen]
    cal = lese_tabelle(str(TESTDATEN / "alignment.sql"), "alignmentdata")[0]["CAL_DATE"]
    g = zusammenfassen(zeilen, {"vorhanden": True, "datum": kalibrierdatum(cal)})
    assert g["kalibrierung"]["datum"] == dt.datetime(2026, 7, 6, 11, 40)
    assert [(s["r_vers"], s["p_vers"]) for s in g["software"]] == [("2023-08-06", "2025-01-08")]
    u = {x["feld"]: x for x in g["umwelt"]}
    assert 13.6 < u["V_Antenna"]["median"] < 13.8 and 980 < u["Air_Pressure"]["median"] < 995
