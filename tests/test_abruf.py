"""Abgleich Gerätedatenbank -> Tages-ZIPs (lokaler Modus, Architektur 4a). Ohne Datenbankverbindung: Messungen
synthetisch oder aus dem Dump aligned_2026-11-30.sql der Testdaten."""
import datetime as dt, zipfile
import numpy as np
import pytest
from conftest import TESTDATEN

UTC = dt.timezone.utc
TAG = dt.date(2026, 11, 30)


def _messungen(tag=TAG, n=3, seed=0):
    rng = np.random.default_rng(seed)
    f_rms, f_pk = np.linspace(66222.0, 31103200.0, 50), np.linspace(73852.0, 31095600.0, 7)
    return [{"station": 332, "messzeit_utc": dt.datetime.combine(tag, dt.time(), UTC) + dt.timedelta(minutes=10 * i),
             "f_rms": f_rms, "rms_dbuvm": rng.normal(20, 5, 50), "f_peak": f_pk, "peak_dbuvm": rng.normal(40, 5, 7),
             "bin_breite": 305.176, "peak_bin_breite": 9765.62, "meta": {}} for i in range(n)]


def _hole(messungen, aufrufe, bereiche=None):
    def hole(tag, von=None, bis=None):
        aufrufe.append(tag)
        if bereiche is not None:
            bereiche.append((von, bis))
        return [m for m in messungen if m["messzeit_utc"].date() == tag
                and (von is None or von <= m["messzeit_utc"] < bis)]
    return hole


def test_tageszip_wie_vom_geraet(tmp_path):
    from enams.quellen.tagesdateien import abgleich, herkunft
    from enams.quellen.csv_dateien import lese_tageszip
    m = _messungen()
    jetzt = dt.datetime(2026, 12, 5, 12, tzinfo=UTC)
    r = abgleich(tmp_path, [TAG], 332, _hole(m, []), jetzt, "ENAMS-Auswertung 9.9.9")
    assert [(x["status"], x["messungen"]) for x in r] == [("geschrieben", 3)]
    z = tmp_path / "332_2026-11-30.zip"
    with zipfile.ZipFile(z) as zf:
        assert sorted(zf.namelist()) == ["PSFS332_2026-11-30.csv", "RSFS332_2026-11-30.csv"]
        zeilen = zf.read("RSFS332_2026-11-30.csv").decode().split("\n")
    assert zeilen[0] == "Frequency;00:00;00:10;00:20" and zeilen[1].startswith("66222,0;")
    for art, f, w in (("RMS", "f_rms", "rms_dbuvm"), ("Peak", "f_peak", "peak_dbuvm")):
        sp = lese_tageszip(z, art)
        assert sp.station == 332 and [t.minute for t in sp.zeiten_utc] == [0, 10, 20]
        assert np.array_equal(sp.frequenzen_hz, m[0][f])
        assert np.max(np.abs(sp.werte_dbuvm - np.column_stack([x[w] for x in m]))) < 1e-5
    k = herkunft(z)
    assert k["erzeugt_von"] == "ENAMS-Auswertung 9.9.9" and k["quelle"] == "datenbank" and k["messungen"] == 3
    assert not list(tmp_path.glob("*.tmp"))


def test_abgleich_regeln(tmp_path):
    from enams.quellen.tagesdateien import abgleich
    m = _messungen() + _messungen(TAG + dt.timedelta(days=1))
    tage = [TAG, TAG + dt.timedelta(days=1), TAG + dt.timedelta(days=2)]
    with zipfile.ZipFile(tmp_path / "332_2026-12-01.zip", "w") as zf:            # Datei des Geräts (ohne Kennung)
        zf.writestr("RSFS332_2026-12-01_300.csv", "Frequency;00:00\n")
    aufrufe = []
    frueh = dt.datetime(2026, 11, 30, 18, tzinfo=UTC)                          # laufender Tag: unvollständig
    r = abgleich(tmp_path, tage, 332, _hole(m, aufrufe), frueh, "ENAMS-Auswertung x")
    assert [x["status"] for x in r] == ["geschrieben", "ergaenzt", "leer"] and aufrufe == tage   # Gerätedatei: 00:10, 00:20
    assert r[1]["messungen"] == 2 and (tmp_path / "332_2026-12-01_ergaenzung.zip").exists()
    assert not (tmp_path / "332_2026-12-02.zip").exists()
    spaet = dt.datetime(2026, 12, 2, 12, tzinfo=UTC)
    aufrufe.clear()
    r = abgleich(tmp_path, tage[:2], 332, _hole(m, aufrufe), spaet, "ENAMS-Auswertung x")
    assert [x["status"] for x in r] == ["aktualisiert", "ergaenzt"]             # vorher vor Tagesende geholt
    aufrufe.clear()
    r = abgleich(tmp_path, tage[:2], 332, _hole(m, aufrufe), spaet, "ENAMS-Auswertung x")
    assert [x["status"] for x in r] == ["aktuell", "geraet"] and aufrufe == []  # vollständig: keine Abfrage
    assert r[1]["ergaenzt"] == 2
    r = abgleich(tmp_path, tage[:2], 332, _hole(m, aufrufe), spaet, "ENAMS-Auswertung x", neu=True)
    assert [x["status"] for x in r] == ["aktualisiert", "ergaenzt"]             # --refresh, Gerätedatei bleibt trotzdem
    with zipfile.ZipFile(tmp_path / "332_2026-12-01.zip") as zf:
        assert zf.namelist() == ["RSFS332_2026-12-01_300.csv"]


def _geraetedatei(ordner, messungen, bis_index):
    """Tagesdatei wie vom Gerät (ohne Kennung im ZIP-Kommentar) mit den ersten bis_index Messungen."""
    from enams.quellen.tagesdateien import csv_text
    d = messungen[:bis_index]
    zeiten = [x["messzeit_utc"] for x in d]
    pfad = ordner / f"332_{TAG}.zip"
    with zipfile.ZipFile(pfad, "w") as zf:
        zf.writestr(f"RSFS332_{TAG}_300.csv", csv_text(d[0]["f_rms"], zeiten, np.column_stack([x["rms_dbuvm"] for x in d])))
        zf.writestr(f"PSFS332_{TAG}_300.csv", csv_text(d[0]["f_peak"], zeiten, np.column_stack([x["peak_dbuvm"] for x in d])))
    return pfad


def test_ergaenzung_der_letzten_stunde(tmp_path):
    """Der Export des Geräts endet um 22:50: nur 23:00–24:00 aus der Datenbank holen, Gerätedatei bleibt unverändert."""
    from enams.quellen.tagesdateien import abgleich, herkunft
    from enams.quellen.csv_dateien import lese_tageszip, zeiten_aus_tageszip, ergaenzung_pfad
    from enams.bericht_id import sha256
    m = _messungen(n=144)                                                    # Tagesraster 00:00 … 23:50
    geraet = _geraetedatei(tmp_path, m, 138)
    vorher = sha256(str(geraet))
    aufrufe, bereiche = [], []
    spaet = dt.datetime(2026, 12, 5, 12, tzinfo=UTC)
    r = abgleich(tmp_path, [TAG], 332, _hole(m, aufrufe, bereiche), spaet, "ENAMS-Auswertung x")
    assert [(x["status"], x["messungen"]) for x in r] == [("ergaenzt", 6)]
    assert bereiche == [(dt.datetime(2026, 11, 30, 23, tzinfo=UTC), dt.datetime(2026, 12, 1, tzinfo=UTC))]
    erg = ergaenzung_pfad(geraet)
    assert erg.name == "332_2026-11-30_ergaenzung.zip" and herkunft(erg)["ergaenzt"] == geraet.name
    assert sha256(str(geraet)) == vorher                                     # Gerätedatei unverändert
    assert len(zeiten_aus_tageszip(geraet, mit_ergaenzung=False)) == 138 and len(zeiten_aus_tageszip(geraet)) == 144
    for art, w in (("RMS", "rms_dbuvm"), ("Peak", "peak_dbuvm")):
        sp = lese_tageszip(geraet, art)
        assert sp.zeiten_utc == [x["messzeit_utc"] for x in m]
        assert np.max(np.abs(sp.werte_dbuvm - np.column_stack([x[w] for x in m]))) < 1e-5
    aufrufe.clear()
    r = abgleich(tmp_path, [TAG], 332, _hole(m, aufrufe), spaet, "ENAMS-Auswertung x")
    assert r[0]["status"] == "geraet" and r[0]["ergaenzt"] == 6 and aufrufe == []   # Ergänzung vollständig


def test_ergaenzung_ohne_fehlende_zeiten_und_andere_frequenzachse(tmp_path):
    from enams.quellen.tagesdateien import abgleich, schreibe_tageszip
    from enams.quellen.csv_dateien import lese_tageszip, ergaenzung_pfad
    m = _messungen(n=3)
    geraet = _geraetedatei(tmp_path, m, 3)
    aufrufe = []
    r = abgleich(tmp_path, [TAG], 332, _hole(m, aufrufe), dt.datetime(2026, 12, 5, tzinfo=UTC), "ENAMS-Auswertung x")
    assert r[0]["status"] == "geraet" and r[0]["fehlend"] == 141 and not ergaenzung_pfad(geraet).exists()  # DB hat nicht mehr
    spaet = _messungen(n=1)
    spaet[0].update(messzeit_utc=dt.datetime.combine(TAG, dt.time(23, 0), UTC), f_rms=spaet[0]["f_rms"] + 1.0)
    schreibe_tageszip(ergaenzung_pfad(geraet), 332, TAG, spaet, dt.datetime(2026, 12, 5, tzinfo=UTC), "ENAMS-Auswertung x")
    with pytest.raises(ValueError, match="Frequenzachse"):
        lese_tageszip(geraet)
    assert len(lese_tageszip(geraet, mit_ergaenzung=False).zeiten_utc) == 3


def test_abgleichen_station_und_fehler(tmp_path, cfg, monkeypatch):
    from enams import abruf
    from enams.quellen import datenbank as db

    class Verbindung:
        geschlossen = False

        def close(self):
            Verbindung.geschlossen = True
    m = _messungen()
    monkeypatch.setattr(db, "verbinde", lambda c: Verbindung())
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: [])
    monkeypatch.setattr(db, "stationen", lambda *a: [332])
    monkeypatch.setattr(db, "lese_messungen", lambda conn, c, st, von, bis: [x for x in m if von <= x["messzeit_utc"] < bis])
    zeilen = []
    assert abruf.abgleichen(cfg, tmp_path, [TAG], ausgabe=zeilen.append) == 332
    assert (tmp_path / "332_2026-11-30.zip").exists() and Verbindung.geschlossen
    assert any("neu geholt, 3 Messungen" in z for z in zeilen)

    monkeypatch.setattr(db, "stationen", lambda *a: [332, 333])
    with pytest.raises(abruf.AbrufFehler, match="--station"):
        abruf.abgleichen(cfg, tmp_path, [TAG], ausgabe=zeilen.append)
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: ["M_Times"])
    with pytest.raises(abruf.AbrufFehler, match="M_Times"):
        abruf.abgleichen(cfg, tmp_path, [TAG], 332, ausgabe=zeilen.append)

    def kein_netz(c):
        raise OSError("timed out")
    monkeypatch.setattr(db, "verbinde", kein_netz)
    with pytest.raises(abruf.AbrufFehler, match="nicht erreichbar"):
        abruf.abgleichen(cfg, tmp_path, [TAG], ausgabe=zeilen.append)


def test_verbindung_mit_zeitgrenze(cfg, monkeypatch):
    """A missing answer must end the query: the connection carries the limit database.timeout_s."""
    import copy
    import pymysql
    from unittest.mock import MagicMock
    from enams.quellen import datenbank as db
    cfg = copy.deepcopy(cfg)
    cfg["database"]["access"] = {"host": "db.invalid", "port": 3306, "user": "test"}
    assert cfg["database"]["timeout_s"] > 0
    cfg["database"]["timeout_s"] = 7
    verbinden = MagicMock()
    monkeypatch.setattr(pymysql, "connect", verbinden)
    db.verbinde(cfg)
    assert verbinden.call_args.kwargs["read_timeout"] == 7


def test_abbruch_waehrend_des_abgleichs(cfg, tmp_path, monkeypatch, capsys):
    """The connection breaks on the second day: error message instead of a traceback, the first day stays stored."""
    import pymysql
    from enams import abruf
    from enams.quellen import datenbank as db
    geschlossen = []

    class Verbindung:
        def close(self):
            geschlossen.append(True)
    folgetag = TAG + dt.timedelta(days=1)

    def lese(conn, c, station, von, bis):
        if von.date() == folgetag:
            raise pymysql.err.OperationalError(2013, "Lost connection to MySQL server during query (timed out)")
        return _messungen()
    monkeypatch.setattr(db, "verbinde", lambda c: Verbindung())
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: [])
    monkeypatch.setattr(db, "stationen", lambda *a: [332])
    monkeypatch.setattr(db, "lese_messungen", lese)
    monkeypatch.setattr(abruf, "lade", lambda *a: cfg)
    assert abruf.main(["--from", str(TAG), "--to", str(folgetag), "--target", str(tmp_path)]) == 1
    fehler = capsys.readouterr().err
    assert "Abgleich abgebrochen" in fehler and "timed out" in fehler
    assert geschlossen == [True]
    assert [p.name for p in tmp_path.iterdir()] == [f"332_{TAG}.zip"]


def test_ohne_zugangsdaten(cfg, tmp_path):
    from enams import abruf
    with pytest.raises(abruf.AbrufFehler, match="config.local.json"):
        abruf.abgleichen(cfg, tmp_path, [TAG], ausgabe=lambda s: None)


@pytest.mark.testdaten
def test_aus_dump_gleich_geraete_csv(db_messungen, tageszip, tmp_path):
    """Aus der Datenbank erzeugte Tagesdatei = CSV des Geräts: gleiche Frequenzachse, Werte auf 0,001 dB."""
    from enams.quellen.tagesdateien import abgleich
    from enams.quellen.csv_dateien import lese_tageszip
    abgleich(tmp_path, [TAG], 332, _hole(db_messungen, []), dt.datetime(2026, 12, 5, tzinfo=UTC), "ENAMS-Auswertung test")
    for art in ("RMS", "Peak"):
        neu, geraet = lese_tageszip(tmp_path / "332_2026-11-30.zip", art), tageszip("2026-11-30", art)
        assert np.array_equal(neu.frequenzen_hz, geraet.frequenzen_hz) and neu.bin_breite_hz == geraet.bin_breite_hz
        gemeinsam = sorted(set(neu.zeiten_utc) & set(geraet.zeiten_utc))
        assert len(gemeinsam) == 132
        a = neu.werte_dbuvm[:, [neu.zeiten_utc.index(t) for t in gemeinsam]]
        b = geraet.werte_dbuvm[:, [geraet.zeiten_utc.index(t) for t in gemeinsam]]
        assert np.nanmax(np.abs(a - b)) < 0.001
    assert neu.zeiten_utc[-1] == dt.datetime(2026, 11, 30, 23, 50, tzinfo=UTC)   # mit letzter Stunde (Gerät: bis 22:50)


@pytest.mark.testdaten
def test_frequenzachse_datenbank_wie_csv(db_messungen, tageszip):
    for art, f in (("RMS", "f_rms"), ("Peak", "f_peak")):
        assert np.allclose(db_messungen[0][f], tageszip("2026-11-30", art).frequenzen_hz, rtol=0, atol=1e-6)


@pytest.mark.testdaten
def test_ergaenzung_aus_dump(db_messungen, tmp_path):
    """Gerätedatei 30.11. (bis 22:50) + Ergänzung aus dem Dump: 23:00–23:50 kommen dazu, Frequenzachse passt."""
    import shutil
    from enams.quellen.tagesdateien import abgleich
    from enams.quellen.csv_dateien import lese_tageszip
    shutil.copy(TESTDATEN / "332_2026-11-30.zip", tmp_path)
    r = abgleich(tmp_path, [TAG], 332, _hole(db_messungen, []), dt.datetime(2026, 12, 5, tzinfo=UTC), "ENAMS-Auswertung test")
    assert [(x["status"], x["messungen"]) for x in r] == [("ergaenzt", 6)]
    for art in ("RMS", "Peak"):
        sp = lese_tageszip(tmp_path / "332_2026-11-30.zip", art)
        assert len(sp.zeiten_utc) == 144 and sp.zeiten_utc[-1] == dt.datetime(2026, 11, 30, 23, 50, tzinfo=UTC)
