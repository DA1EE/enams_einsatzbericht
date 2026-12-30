"""Tag eines Umzugs: Jeder Bericht wertet nur die Messungen seines Einsatzes aus (Programmversion 0.38.0).
Synthetische Station 999: Einsatz A endet am ersten von drei Tagen um 10:00, Einsatz B beginnt um 11:40 UTC."""
import datetime as dt, json, re, zipfile
from dataclasses import replace
import numpy as np
import pandas as pd
import pytest
from conftest import ohne_kanalraster

UTC = dt.timezone.utc
BIN = 305.173
R = dt.timedelta(minutes=10)
TAGE = [dt.date(2026, 11, 23) + dt.timedelta(days=i) for i in range(3)]


def t(stunde, minute=0, tag=0):
    return dt.datetime(2026, 11, 23 + tag, stunde, minute, tzinfo=UTC)


ENDE_A, BEGINN_B = t(10), t(11, 40)
A = {"station": 999, "von": dt.datetime(2026, 11, 16, tzinfo=UTC), "bis": ENDE_A, "standort": "Adorf", "lat": 49.9, "lon": 11.6}
B = {"station": 999, "von": BEGINN_B, "bis": None, "standort": "Bdorf", "lat": 51.3, "lon": 9.5}


@pytest.fixture(scope="module")
def ordner(tmp_path_factory):
    """Day files in the format of the device. At site A the noise floor is 12 dB higher; at both sites it falls towards high
    frequencies, which the helper breitband reports for whole days."""
    from enams.referenz import e_rural_dbuvm
    ziel, rng = tmp_path_factory.mktemp("umzug"), np.random.default_rng(5)
    # 98 bins each: one block of the overview; the blocks at 3.55 and 7.05 MHz lie in amateur bands
    f = np.concatenate([lo + BIN * np.arange(98) for lo in (66222.0, *np.arange(1.45e6, 30e6, 0.7e6))])
    for tag in TAGE:
        zeiten = [dt.datetime.combine(tag, dt.time(), UTC) + R * i for i in range(144)]
        werte = (e_rural_dbuvm(f, BIN) + 18 - 10 * np.log10(f / 1.5e6))[:, None] + rng.normal(0, 1, (f.size, 144))
        werte[:, [x < ENDE_A for x in zeiten]] += 12
        werte[np.argmin(np.abs(f - 77.5e3))] = 60.0                       # DCF77
        tabelle = pd.DataFrame(werte, index=f, columns=[f"{x:%H:%M}" for x in zeiten])
        with zipfile.ZipFile(ziel / f"999_{tag}.zip", "w") as z:
            z.writestr(f"RSFS999_{tag}_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
            z.writestr(f"PSFS999_{tag}.csv", ";00:00\n")
    return ziel


@pytest.fixture(scope="module")
def cfg(cfg, tmp_path_factory):
    """Own cache, so that these day files do not displace entries of the other tests."""
    ordner = tmp_path_factory.mktemp("cache")
    c = ohne_kanalraster(cfg, ordner)
    c["cache"]["directory"] = str(ordner)
    return c


def _lade(ordner, cfg, einsatz=None, tage=TAGE, **weiteres):
    from enams.bericht.daten import lade
    return lade(ordner, tage, cfg, ["80 m"], 999, einsatz=einsatz, **weiteres)


def _kontext(d, cfg):
    from enams.bericht.kontext import aus_daten
    return aus_daten(d, cfg, {"lat": 51.3, "lon": 9.5})


# ---------- Grenzen ----------

def test_grenzen_des_einsatzes_im_zeitraum():
    """Nur Grenzen, die den Zeitraum begrenzen; ein Ende um 23:59:59 (reines Datum in der App) zählt als Tagesende."""
    from enams.quellen.geraetebuch import einsatz_grenzen
    von, bis = t(0), t(0, tag=3)
    assert einsatz_grenzen(None, von, bis) == (None, None)
    assert einsatz_grenzen(A, von, bis) == (None, ENDE_A) and einsatz_grenzen(B, von, bis) == (BEGINN_B, None)
    assert einsatz_grenzen({"von": von, "bis": bis}, von, bis) == (None, None)
    datum = dt.datetime(2026, 11, 24, 23, 59, 59, tzinfo=UTC)
    assert einsatz_grenzen({"von": von, "bis": datum}, von, bis) == (None, t(0, tag=2))
    assert einsatz_grenzen({"von": von, "bis": datum}, von, t(0, tag=2)) == (None, None)


def test_sollzeiten_nur_im_einsatz():
    from enams.modell import sollzeiten
    assert len(sollzeiten(TAGE[0], 10)) == 144 and len(sollzeiten(TAGE[0], 5)) == 288
    assert sollzeiten(TAGE[0], 10, None, ENDE_A) == [t(0) + R * i for i in range(60)]
    b = sollzeiten(TAGE[0], 10, BEGINN_B - dt.timedelta(minutes=3), None)           # Beginn zwischen zwei Messungen
    assert (b[0], b[-1], len(b)) == (BEGINN_B, t(23, 50), 74)
    assert sollzeiten(TAGE[1], 10, None, ENDE_A) == []


# ---------- Laden ----------

def test_lade_laesst_messungen_ausserhalb_des_einsatzes_weg(ordner, cfg):
    d = _lade(ordner, cfg, B)
    assert (d.von_utc, d.bis_utc, min(d.vorhanden), len(d.vorhanden)) == (BEGINN_B, None, BEGINN_B, 74 + 2 * 144)
    assert d.ausserhalb == {t(0) + R * i for i in range(70)} and d.einsatz is B
    for sp in (d.rms[TAGE[0]], d.uebersicht[TAGE[0]]):
        assert sp.zeiten_utc[0] == BEGINN_B and sp.werte_dbuvm.shape[1] == len(sp.zeiten_utc) == 74
    assert d.dcf.zeit.min() == d.traeger[TAGE[0]]["von"] == d.nachbarn[TAGE[0]]["zeiten"][0] == BEGINN_B
    a = _lade(ordner, cfg, A, TAGE[:1])
    assert (a.von_utc, a.bis_utc, max(a.vorhanden), len(a.vorhanden)) == (None, ENDE_A, ENDE_A - R, 60)
    ohne = _lade(ordner, cfg)                                             # ohne Einsatz: ganze Tage wie bisher
    assert (ohne.von_utc, ohne.bis_utc, len(ohne.vorhanden), ohne.ausserhalb) == (None, None, 3 * 144, set())


def test_tag_ohne_messung_im_einsatz(ordner, cfg):
    """Beginnt der Einsatz nach der letzten Messung eines Tages, zählt dessen Tagesdatei nicht zum Bericht."""
    from enams.bericht.kennzahlen import berechne, unvollstaendige_tage
    spaet = {**B, "von": t(23, 55)}
    d = _lade(ordner, cfg, spaet)
    assert sorted(d.zips) == sorted(d.rms) == TAGE[1:] and unvollstaendige_tage(d, 1.0) == []
    assert berechne(d, [], {}, cfg, spaet).erwartet == 2 * 144
    with pytest.raises(FileNotFoundError, match="Keine Messungen im Einsatz Bdorf"):
        _lade(ordner, cfg, spaet, TAGE[:1])


def test_eingriffe_und_funkbetrieb_nur_aus_dem_einsatz(ordner, cfg, tmp_path):
    """Ein am Standort A nicht beendeter Funkbetrieb sperrt höchstens 4 h, aber keine Messungen am Standort B."""
    from enams.protokoll import Eingriff, erfasse, oeffne
    db = tmp_path / "eingriffe.sqlite"
    conn = oeffne(db)
    for zeit, art, geraet, funk in ((t(9), "eingeschaltet", "Funkbetrieb KW", True), (t(9, 30), "ausgeschaltet", "Wallbox", False),
                                    (t(15), "eingeschaltet", "Wallbox", False)):
        erfasse(conn, Eingriff(999, zeit, art, geraet, funkbetrieb=funk))
    conn.close()
    b = _lade(ordner, cfg, B, protokoll_pfad=db)
    assert [(e.buchstabe, e.beginn_utc) for e in b.eingriffe] == [("a", t(15))] and b.funkbetrieb == [] and b.gesperrt == set()
    a = _lade(ordner, cfg, A, TAGE[:1], protokoll_pfad=db)
    assert [e.beginn_utc for e in a.eingriffe] == [t(9), t(9, 30)] and a.gesperrt == {t(8, 50) + R * i for i in range(7)}


# ---------- Auswertung ----------

def test_umzug_ist_weder_ereignis_noch_luecke(ordner, cfg):
    """Ohne Einsatz sieht der höhere Rauschboden am Standort A wie ein breitbandiges Ereignis aus. Im Bericht für B fehlt es,
    die Zeit davor gilt nicht als Lücke, und kein Merkmal beginnt vor dem Einsatz, auch keines für ganze Tage."""
    from enams.bericht.erzeugen import analysiere
    from enams.bericht.kontext import aus_daten
    ganz = analysiere(aus_daten(_lade(ordner, cfg), cfg, B))
    assert [f.spans for f in ganz.merkmale if f.kategorie == "BREITBAND_EREIGNIS"] == [[(t(0), ENDE_A)]]
    b = analysiere(aus_daten(_lade(ordner, cfg, B), cfg, B))
    kategorien = {f.kategorie for f in b.merkmale}
    assert not kategorien & {"BREITBAND_EREIGNIS", "KEINE_MESSDATEN", "SYSTEMATISCHE_LUECKE"} and "BREITBAND_NEIGUNG" in kategorien
    assert min(von for f in b.merkmale for von, _ in f.spans) == BEGINN_B
    assert (b.kz.messungen, b.kz.erwartet, b.kz.abdeckung) == (362, 362, 1.0)


def test_luecke_im_einsatz_wird_gemeldet(ordner, cfg):
    from enams.bericht.kennzahlen import unvollstaendige_tage
    from enams.helfer import luecken
    d = _lade(ordner, cfg, B)
    d = replace(d, vorhanden=d.vorhanden - {t(12) + R * i for i in range(6)})
    assert [f.spans for f in luecken.pruefe(_kontext(d, cfg))] == [[(t(12), t(13))]]
    assert [(x["tag"], x["messungen"], x["erwartet"]) for x in unvollstaendige_tage(d, 1.0)] == [(TAGE[0], 68, 74)]


def test_kammsuche_ohne_treffer_ausserhalb_des_einsatzes(ordner, cfg, monkeypatch):
    """Die Kammsuche liest die Tagesdateien selbst, also auch die Messungen vom anderen Standort."""
    from enams.helfer import raster
    from enams.quellen.csv_dateien import zeiten_aus_tageszip
    monkeypatch.setattr(raster, "_treffer_je_zip", lambda zips, p, bekannte: [[("unbekannt", x, {}) for x in zeiten_aus_tageszip(z)]
                                                                              for z in zips])
    d = _lade(ordner, cfg, B)
    k = _kontext(d, {**cfg, "cache": {"enabled": False}})
    assert {x for _, x, _ in raster._alle_treffer(k, {}, [])} == d.vorhanden


# ---------- Bericht ----------

def test_messungen_je_datei_nur_im_einsatz(tmp_path):
    """Am Tag des Abbaus stammen die ergänzten Messungen der letzten Stunde schon vom nächsten Standort."""
    from types import SimpleNamespace
    from enams.bericht.erzeugen import _messungen_je_datei
    datei, ergaenzung = tmp_path / "999_2026-11-23.zip", tmp_path / "999_2026-11-23_ergaenzung.zip"
    for pfad, zeiten in ((datei, "00:00;22:50"), (ergaenzung, "22:50;23:00;23:10")):
        with zipfile.ZipFile(pfad, "w") as z:
            z.writestr("RSFS999_2026-11-23_300.csv", f";{zeiten}\n")
    d = SimpleNamespace(zips={TAGE[0]: datei}, ergaenzungen={TAGE[0]: ergaenzung}, ausserhalb=set())
    assert _messungen_je_datei(d) == {datei: 2, ergaenzung: 2}              # 22:50 zählt nur beim Gerät
    d.ausserhalb = {t(22, 50), t(23), t(23, 10)}
    assert _messungen_je_datei(d) == {datei: 1, ergaenzung: 0}


def _geraetebuch(pfad):
    from test_geraetebuch import EINSATZ, FRUEHER, logbook
    vorlage = logbook(station=999)["deployments"][0]
    zeit = lambda x: x and f"{x:%Y-%m-%dT%H:%M:%SZ}"                       # noqa: E731
    buch = logbook(station=999, deployments=[{**vorlage, "uid": uid, "start_utc": zeit(e["von"]), "end_utc": zeit(e["bis"]),
                                              "location_name": e["standort"]} for uid, e in ((FRUEHER, A), (EINSATZ, B))])
    buch["device"]["enams_id"] = 999
    pfad.write_text(json.dumps(buch), encoding="utf-8")
    return pfad


def test_bericht_nennt_die_grenzen_des_einsatzes(ordner, cfg, tmp_path, ohne_diagramme, monkeypatch):
    from enams.bericht import ki
    from enams.bericht.erzeugen import Auftrag, erzeuge
    buch, meldungen, eingaben = _geraetebuch(tmp_path / "enams-logbook_999.json"), [], []
    monkeypatch.setattr(ki, "aktiv", lambda cfg: True)                     # Eingabe des Sprachmodells festhalten, keine Anfrage
    monkeypatch.setattr(ki, "interpretiere", lambda daten, *_: eingaben.append(daten) or ki.Interpretation(False, "Test"))
    e = erzeuge(Auftrag(tageszips=ordner, von=TAGE[0], bis=TAGE[-1], ausgabe=tmp_path / "b", cfg=cfg, baender=["80 m"], station=999,
                        geraetebuch=buch, einsatz=B, rohdaten_zip=False, pdf=False), meldungen.append)
    text = {a: re.sub(r"<[^>]+>", "", e.dateien[a].read_text(encoding="utf-8")) for a in ("html", "anhang_html")}
    zeitraum = "23.11.2026 11:40 – 25.11.2026 24:00 UTC (3 Tage, ab Beginn des Einsatzes)"
    assert zeitraum in text["html"] and zeitraum in text["anhang_html"]
    assert "Einsatz Bdorf seit 23.11.2026 11:40 UTC" in text["html"] and "Unvollständige Tage" not in text["html"]
    assert "70 Messungen in den Tagesdateien liegen außerhalb des Einsatzes" in text["html"]
    assert any("70 Messungen" in m and "davon 10 in keinem Einsatz" in m for m in meldungen)
    assert eingaben[0]["bericht"]["ausgewertet"] == "23.11.2026 11:40 – 25.11.2026 24:00 UTC, ab Beginn des Einsatzes"
    p = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert sum(x["messungen"] for x in p["eingaben"]) == e.kennzahlen.messungen
    assert p["zeitraum"] == ["2026-11-23", "2026-11-25"]                   # Tage wie bisher, dazu die genauen Grenzen
    assert p["zeitraum_utc"] == ["2026-11-23T11:40:00+00:00", "2026-11-26T00:00:00+00:00"]

    a = erzeuge(Auftrag(tageszips=ordner, von=TAGE[0], bis=TAGE[0], ausgabe=tmp_path / "a", cfg=cfg, baender=["80 m"], station=999,
                        geraetebuch=buch, rohdaten_zip=False, pdf=False, ki=False))         # Einsatz zur ersten Messung: A
    text = re.sub(r"<[^>]+>", "", a.dateien["html"].read_text(encoding="utf-8"))
    assert "23.11.2026 00:00 – 23.11.2026 10:00 UTC (1 Tage, bis Ende des Einsatzes)" in text and a.kennzahlen.messungen == 60
