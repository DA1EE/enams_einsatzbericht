"""Gegenprobe mit der Gerätedatenbank (Zeitversatz, Kalibrierung) und nicht prüfbare Kategorien (Programmversion 0.30.0).
Ohne Datenbankverbindung: Die Verbindung ist nachgebildet."""
import datetime as dt
import numpy as np
import pytest
from test_abruf import TAG, _geraetedatei, _messungen

UTC = dt.timezone.utc


class Verbindung:
    """aligneddata aus Messungen wie test_abruf._messungen; versatz_min je Messung (M_Start vor der Messzeit)."""
    def __init__(self, messungen, versatz_min=lambda i: 60, plus_db=0.0):
        from enams.quellen.datenbank import DBM_ZU_DBUV
        self.zeilen = [((m["messzeit_utc"] - dt.timedelta(minutes=versatz_min(i))).replace(tzinfo=None),
                        f"[{m['messzeit_utc'].timestamp()}]", m["rms_dbuvm"].size,
                        (m["rms_dbuvm"] + plus_db - DBM_ZU_DBUV).astype("<f4").tobytes()) for i, m in enumerate(messungen)]
        self.einzeln, self.geschlossen = [], False

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args):
        if "PowerSpectrum_RMS" in sql:
            self.einzeln.append(args[1:])
            self.ergebnis = [z[1:] for z in self.zeilen if z[0] in args[1:]]
        else:
            self.ergebnis = [z[:2] for z in self.zeilen if args[1] <= z[0] < args[2]]

    def fetchall(self):
        return self.ergebnis

    def close(self):
        self.geschlossen = True


def _gegenprobe(monkeypatch, cfg, ordner, conn):
    from enams import abruf
    from enams.quellen import datenbank as db
    monkeypatch.setattr(db, "verbinde", lambda c: conn)
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: [])
    return abruf.gegenprobe(cfg, 332, TAG, TAG, ordner)


def _pruefe(cfg, ordner, probe):
    """Wie im Bericht: Tagesdatei lesen, Paare bilden, beide Helfer laufen lassen."""
    from enams.bericht.daten import kalibrier_paar
    from enams.erkenner import Kontext
    from enams.helfer import kalibrierung, zeitversatz
    from enams.quellen.csv_dateien import lese_tageszip
    paar = kalibrier_paar(lese_tageszip(ordner / f"332_{TAG}.zip"), probe["stichproben"].get(TAG, {}))
    k = Kontext(cfg=cfg, tage=[TAG], raster_min=10, meta=probe["zeitversatz"], kalibrier_paare=[(TAG, *paar)] if paar else [])
    return zeitversatz.pruefe(k), kalibrierung.pruefe(k), k


def test_gegenprobe_uebereinstimmung(tmp_path, cfg, monkeypatch):
    m = _messungen(n=144)
    _geraetedatei(tmp_path, m, 138)
    conn = Verbindung(m)
    probe = _gegenprobe(monkeypatch, cfg, tmp_path, conn)
    assert len(probe["zeitversatz"]) == 144 and {z["versatz_mstart_min"] for z in probe["zeitversatz"]} == {60}
    zeiten = sorted(probe["stichproben"][TAG])                                # vier, erste bis letzte des Geräts
    assert len(zeiten) == 4 and (zeiten[0], zeiten[-1]) == (m[0]["messzeit_utc"], m[137]["messzeit_utc"])
    assert len(conn.einzeln) == 1 and conn.geschlossen
    versatz, kalibrierung, k = _pruefe(cfg, tmp_path, probe)
    assert versatz == [] and kalibrierung == []
    assert not k.nicht_geprueft                                               # geprüft, kein Befund


def test_gegenprobe_findet_abweichung_und_sprung(tmp_path, cfg, monkeypatch):
    m = _messungen(n=144)
    _geraetedatei(tmp_path, m, 138)
    probe = _gegenprobe(monkeypatch, cfg, tmp_path, Verbindung(m, lambda i: 60 if i < 72 else 0, plus_db=0.5))
    versatz, kalibrierung, _ = _pruefe(cfg, tmp_path, probe)
    assert [(f.kategorie, f.spans[0][0]) for f in versatz] == [("ZEITVERSATZ_MSTART", m[72]["messzeit_utc"])]
    assert [f.kategorie for f in kalibrierung] == ["KALIBRIERABWEICHUNG"] and "0.50 dB" in kalibrierung[0].text


def test_gegenprobe_nicht_gegen_selbst_erzeugte_tagesdatei(tmp_path, cfg, monkeypatch):
    """Eine aus der Datenbank erzeugte Tagesdatei stimmt immer mit ihr überein; der Vergleich sagt nichts aus."""
    from enams.quellen.tagesdateien import schreibe_tageszip
    m = _messungen(n=144)
    schreibe_tageszip(tmp_path / f"332_{TAG}.zip", 332, TAG, m, dt.datetime(2026, 12, 5, tzinfo=UTC), "ENAMS-Auswertung x")
    conn = Verbindung(m)
    probe = _gegenprobe(monkeypatch, cfg, tmp_path, conn)
    assert probe["stichproben"] == {} and conn.einzeln == [] and len(probe["zeitversatz"]) == 144
    _, _, k = _pruefe(cfg, tmp_path, probe)
    assert k.nicht_geprueft.keys() == {"KALIBRIERABWEICHUNG"}


def test_gegenprobe_nur_im_einsatz(tmp_path, cfg, monkeypatch):
    """Am Tag eines Umzugs zählen nur Messungen des Einsatzes; auch die Stichproben verteilen sich nur über sie."""
    from enams import abruf
    from enams.quellen import datenbank as db
    m = _messungen(n=144)
    _geraetedatei(tmp_path, m, 138)
    monkeypatch.setattr(db, "verbinde", lambda c: Verbindung(m))
    monkeypatch.setattr(db, "pruefe_schema", lambda *a: [])
    probe = abruf.gegenprobe(cfg, 332, TAG, TAG, tmp_path, {"von": m[90]["messzeit_utc"], "bis": None, "standort": "B"})
    assert len(probe["zeitversatz"]) == 54 and probe["zeitversatz"][0]["messzeit_utc"] == m[90]["messzeit_utc"]
    zeiten = sorted(probe["stichproben"][TAG])
    assert len(zeiten) == 4 and (zeiten[0], zeiten[-1]) == (m[90]["messzeit_utc"], m[137]["messzeit_utc"])


def test_gegenprobe_datenbankfehler(tmp_path, cfg, monkeypatch):
    from enams import abruf
    conn = Verbindung([])
    monkeypatch.setattr(conn, "execute", lambda *a: 1 / 0, raising=False)
    with pytest.raises(abruf.AbrufFehler, match="Gegenprobe"):
        _gegenprobe(monkeypatch, cfg, tmp_path, conn)
    assert conn.geschlossen


def test_stichproben_verteilt():
    from enams.abruf import _verteilt
    assert _verteilt(list(range(10)), 4) == [0, 3, 6, 9] and _verteilt([1, 2], 4) == [1, 2]
    assert _verteilt([1, 2, 3], 1) == [2] and _verteilt([], 4) == [] and _verteilt([1], 0) == []


def test_nicht_pruefbar_ist_kein_negatives_ergebnis(cfg):
    from conftest import WURZEL
    from enams.erkenner import Kontext, erkenne
    from enams.protokoll import Eingriff
    from enams.wissen import ki_nicht_geprueft, ki_ohne_befund, lade_katalog
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    funk = Eingriff(332, dt.datetime(2026, 12, 1, tzinfo=UTC), "eingeschaltet", "Funk", funkbetrieb=True)
    k = Kontext(cfg=cfg, tage=[TAG], raster_min=10, eingriffe=[funk])
    merkmale, gruende = erkenne(katalog, k), k.nicht_geprueft
    assert {f.kategorie for f in merkmale} == {"KEINE_MESSDATEN"} and {"BREITBAND_EREIGNIS", "PLATEAU_KANTEN", "RASTERSTOERER"} <= set(gruende)
    assert {"ZEITVERSATZ_MSTART", "KALIBRIERABWEICHUNG", "WETTERBEZUG", "EINGRIFF_WIRKUNG"} <= set(gruende)
    ohne = {o["kategorie"] for o in ki_ohne_befund(katalog, merkmale, set(gruende))}
    assert ohne == {"STANDORT_UNBEKANNT"}                                     # needs no measurements
    liste = ki_nicht_geprueft(katalog, gruende)
    assert {x["kategorie"] for x in liste} == set(gruende) and all(x["titel"] and x["grund"] for x in liste)


def test_bericht_mit_gegenprobe(tmp_path, cfg, ohne_diagramme):
    """Durch den ganzen Bericht: Abweichung und Sprung erscheinen, das Protokoll nennt nur die nicht prüfbaren."""
    import json
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.quellen.csv_dateien import lese_tageszip
    from test_bericht import _tages_zip
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=1)
    sp = lese_tageszip(tmp_path / f"999_{tag}.zip")
    probe = {"zeitversatz": [{"messzeit_utc": z, "versatz_mstart_min": 60 if i < 72 else 0} for i, z in enumerate(sp.zeiten_utc)],
             "stichproben": {tag: {sp.zeiten_utc[5]: sp.werte_dbuvm[:, 5] + 0.5}}}
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "b", cfg=cfg, baender=["80 m"],
                        rohdaten_zip=False, pdf=False, ki=False, gegenprobe=probe))
    assert {"ZEITVERSATZ_MSTART", "KALIBRIERABWEICHUNG"} <= {f.kategorie for f in e.merkmale}
    p = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert {"WETTERBEZUG", "EINGRIFF_WIRKUNG"} <= set(p["nicht_geprueft"])
    assert not {"ZEITVERSATZ_MSTART", "KALIBRIERABWEICHUNG"} & set(p["nicht_geprueft"])


@pytest.mark.parametrize("tage, erwartet", [
    (1, {"SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER", "WIEDERKEHRENDER_STOERER", "ERHOEHTE_STREUUNG", "PEGELSPRUNG_DAUERHAFT",
         "SYSTEMATISCHE_LUECKE", "WOCHENMUSTER", "WETTERBEZUG"}),
    (2, {"SOLAR_WECHSELRICHTER", "DAEMMERUNGSSTOERER", "WIEDERKEHRENDER_STOERER", "ERHOEHTE_STREUUNG", "SYSTEMATISCHE_LUECKE",
         "WOCHENMUSTER"}),
    (3, {"SYSTEMATISCHE_LUECKE", "WOCHENMUSTER"}), (7, {"WOCHENMUSTER"}), (14, set())])
def test_zu_kurzer_zeitraum_ist_nicht_pruefbar(cfg, tage, erwartet):
    """Je Prüfung die Mindestdauer: darunter nicht prüfbar, ab ihr geprüft (Montag, 2026-11-23, als erster Tag)."""
    from types import SimpleNamespace
    from conftest import WURZEL
    from enams.erkenner import Kontext, erkenne
    from enams.modell import Spektren
    from enams.wissen import lade_katalog
    start = dt.datetime(2026, 11, 23, tzinfo=UTC)
    zeiten = [start + dt.timedelta(minutes=10 * i) for i in range(144 * tage)]
    rng = np.random.default_rng(1)
    sp = Spektren(999, "RMS", np.linspace(3.5e6, 3.8e6, 20), zeiten, rng.normal(10, 1, (20, len(zeiten))), 305.0, "test")
    stunden = [{"zeit": start + dt.timedelta(hours=h), "bewoelkung": float(rng.uniform(0, 100)), "feuchte": 80.0, "wind": 3.0,
                "niederschlag": 0.0} for h in range(24 * tage)]
    k = Kontext(cfg=cfg, tage=[start.date() + dt.timedelta(days=i) for i in range(tage)], raster_min=10, spektren=[sp],
                standort={"lat": 51.0, "lon": 10.0}, wetter=SimpleNamespace(stunden=stunden, stationen=[]))
    erkenne(lade_katalog(WURZEL / cfg["knowledge"]["catalog"]), k)
    assert {s for s, grund in k.nicht_geprueft.items() if grund.startswith("zu kurzer Zeitraum")} == erwartet
    assert not {"GESCHALTETER_BREITBANDSTOERER", "RASTERSTOERER"} & set(k.nicht_geprueft)
