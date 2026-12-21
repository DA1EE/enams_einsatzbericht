"""Eingriffsprotokoll vor Ort: Erfassen, nachträglich ändern, Import aus der Vorlage, Buchstaben, Wirkung."""
import datetime as dt
import numpy as np
import pytest
from conftest import WURZEL

UTC = dt.timezone.utc


def test_buchstaben():
    from enams.protokoll import buchstabe
    assert [buchstabe(i) for i in (1, 2, 26, 27, 28, 52, 53)] == ["a", "b", "z", "aa", "ab", "az", "ba"]


def test_kennung_je_geraet_und_schaltpaare():
    """Gleiches Gerät: gleicher Buchstabe mit tiefgestellter Nummer; Paare je Gerät ab dem ersten bekannten Vorgang,
    nur am selben UTC-Tag; unbekannter Schaltzustand oder zwei gleiche Vorgänge beginnen die Paarbildung neu."""
    from enams.protokoll import Eingriff, kennzeichnen, schaltpaare
    t = lambda tag, h: dt.datetime(2026, 11, tag, h, 0, tzinfo=UTC)                     # noqa: E731
    liste = [Eingriff(332, t(23, 8), "ausgeschaltet", "Wallbox"),             # a₁ ─┐ Aus → Ein, 23.11.
             Eingriff(332, t(23, 9), "ausgeschaltet", "Router"),              # b     (einziger Eingriff am Router)
             Eingriff(332, t(23, 10), "eingeschaltet", " wallbox "),          # a₂ ─┘ gleiches Gerät (Schreibweise)
             Eingriff(332, t(23, 22), "ausgeschaltet", "Wallbox"),            # a₃ ─┐ über Mitternacht: keine Linie
             Eingriff(332, t(24, 1), "eingeschaltet", "Wallbox"),             # a₄ ─┘
             Eingriff(332, t(24, 6), "sonstiges", "Heizlüfter"),              # c₁    Schaltzustand unbekannt
             Eingriff(332, t(24, 7), "eingeschaltet", "Heizlüfter"),          # c₂ ─┐ beginnt neu: Ein → Aus
             Eingriff(332, t(24, 8), "ausgeschaltet", "Heizlüfter"),          # c₃ ─┘
             Eingriff(332, t(25, 7), "eingeschaltet", "Lampe"),               # d₁    zwei gleiche hintereinander
             Eingriff(332, t(25, 8), "eingeschaltet", "Lampe"),               # d₂ ─┐ beginnt neu
             Eingriff(332, t(25, 9), "ausgeschaltet", "Lampe")]               # d₃ ─┘
    kennzeichnen(liste)
    assert [e.buchstabe for e in liste] == ["a₁", "b", "a₂", "a₃", "a₄", "c₁", "c₂", "c₃", "d₁", "d₂", "d₃"]
    assert [(a.buchstabe, b.buchstabe) for a, b in schaltpaare(liste)] == [("a₁", "a₂"), ("c₂", "c₃"), ("d₂", "d₃")]
    mit_ende = [Eingriff(332, t(23, 8), "ausgeschaltet", "LED", ende_utc=t(23, 9)), Eingriff(332, t(23, 10), "eingeschaltet", "LED")]
    assert schaltpaare(mit_ende) == []                                        # Eintrag mit Ende erscheint schon als Bereich


def test_ortszeit_wird_utc():
    from enams.protokoll import nach_utc
    assert nach_utc("23.11.2026 19:00") == dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC)          # MEZ
    assert nach_utc("15.07.2026 19:00") == dt.datetime(2026, 7, 15, 17, 0, tzinfo=UTC)           # MESZ
    assert nach_utc("2026-11-23T18:00Z") == dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC)


def test_nachtrag_aenderung_historie(tmp_path):
    from enams.protokoll import oeffne, erfasse, aendere, loesche, fuer_zeitraum, Eingriff
    conn = oeffne(tmp_path / "p.sqlite")
    t = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC)
    a = erfasse(conn, Eingriff(332, t, "ausgeschaltet", "LED-Beleuchtung Wohnzimmer", person="DA1EE", quelle="nachtrag"))
    erfasse(conn, Eingriff(332, t - dt.timedelta(hours=2), "eingeschaltet", "Wallbox", ende_utc=t - dt.timedelta(hours=1)))
    erfasse(conn, Eingriff(332, t + dt.timedelta(hours=1), "ausgeschaltet", "Router"))
    aendere(conn, a, "DA1EE", ende_utc=t + dt.timedelta(minutes=40), notiz="Ende nachgetragen")
    liste = fuer_zeitraum(conn, 332, dt.datetime(2026, 11, 23, tzinfo=UTC), dt.datetime(2026, 11, 24, tzinfo=UTC))
    assert [(e.buchstabe, e.geraet) for e in liste] == [("a", "Wallbox"), ("b", "LED-Beleuchtung Wohnzimmer"), ("c", "Router")]
    assert liste[1].ende_utc == t + dt.timedelta(minutes=40)
    hist = conn.execute("SELECT aktion FROM eingriffe_historie WHERE eingriff_id = ? ORDER BY id", (a,)).fetchall()
    assert [h[0] for h in hist] == ["angelegt", "geaendert"]
    loesche(conn, a, "DA1EE")
    assert [e.geraet for e in fuer_zeitraum(conn, 332, t - dt.timedelta(days=1), t + dt.timedelta(days=1))] == ["Wallbox", "Router"]
    with pytest.raises(ValueError):
        erfasse(conn, Eingriff(332, t, "zerlegt", "Toaster"))


def test_import_vorlage(tmp_path):
    from enams.protokoll import oeffne, importiere_csv, fuer_zeitraum
    datei = tmp_path / "protokoll.csv"
    datei.write_text((WURZEL / "vorlagen" / "eingriffsprotokoll.csv").read_text(encoding="utf-8-sig")
                     + "23.11.2026 19:00;23.11.2026 19:40;ausgeschaltet;LED-Beleuchtung;Wohnzimmer;DA1EE;Test\n"
                     + "24.11.2026 20:00;;Eingeschaltet;Heizlüfter;Keller;DA1EE;\n", encoding="utf-8")
    conn = oeffne(tmp_path / "p.sqlite")
    assert len(importiere_csv(conn, datei, 332)) == 2
    assert importiere_csv(conn, datei, 332) == []                                    # erneuter Import: keine Doppel
    e = fuer_zeitraum(conn, 332, dt.datetime(2026, 11, 23, tzinfo=UTC), dt.datetime(2026, 11, 25, tzinfo=UTC))
    assert e[0].beginn_utc == dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC) and e[1].art == "eingeschaltet" and e[1].ende_utc is None


KAT = {"Ecoflow Delta 3": "6e4f288d-bfbc-42a3-9d5c-58fa44c09577", "Hausstrom": "fc03123c-d013-4cfa-b098-78feb9c2cefb",
       "Router": "ed7c0416-b83a-44aa-9085-e104252f484c", "Wallbox": "00000000-0000-4000-8000-000000000095"}
EINSATZ = "66989ccb-1dc7-4646-9d2b-36a270805095"


def _u(n):
    return f"00000000-0000-4000-8000-{n:012d}"


def _app_export(eintraege, station=332, **kopf):
    """Export enams-interventions/1 (Anhang G.5), Zeitraum 01.–07.12.2026."""
    return {"format": "enams-interventions/1", "station": station, "app_version": "0.2.1", "schema_version": 1,
            "created_utc": "2026-12-08T10:00:00Z", "deployment_uid": None,
            "period": {"from": "2026-12-01T00:00:00Z", "to": "2026-12-07T23:59:59Z"}, **kopf, "interventions": eintraege}


def _app_eintrag(uid, zeit, schaltung, kategorie, beschreibung, storniert=None, unsicherheit=None):
    return {"uid": uid, "occurred_utc": zeit, "uncertainty_min": unsicherheit, "switching": schaltung,
            "description": beschreibung, "category": kategorie, "category_uid": KAT[kategorie],
            "recorded_utc": "2026-12-08T09:45:00Z", "cancelled_utc": storniert, "deployment_uid": EINSATZ,
            "central_transfer_allowed": True}


def _gesamtexport(eintraege, enams_id=332):
    """Dieselben Eingriffe als enams-full/1: ohne Kategorienamen (Tabelle categories), mit cancel_reason und row_version."""
    return {"format": "enams-full/1", "app_version": "0.3.0", "schema_version": 2, "created_utc": "2026-12-08T10:00:00Z",
            "device": None if enams_id is None else {"uid": _u(90), "enams_id": enams_id, "device_name": "Musterstation",
                                                      "serial_number": "7", "updated_utc": "2026-11-16T08:00:00Z", "row_version": 1},
            "categories": [{"uid": u, "name": n, "created_utc": "2026-11-16T08:00:00Z"} for n, u in KAT.items()],
            "deployments": [], "change_log": [],
            "interventions": [{**{k: v for k, v in e.items() if k not in ("category", "deployment_uid", "central_transfer_allowed")},
                               "cancel_reason": None, "row_version": 1} for e in eintraege]}


def _schreibe(tmp_path, daten, name="enams-interventions_332.json"):
    import json
    datei = tmp_path / name
    datei.write_text(json.dumps(daten), encoding="utf-8")
    return datei


def test_import_app_json(tmp_path):
    """Export der App: Schaltvorgänge mit uid; erneuter Import ändert nichts, Änderung und Storno wirken."""
    from enams.protokoll import oeffne, importiere_json, fuer_zeitraum
    eintraege = [_app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt zur Stromversorgung des ENAMS"),
                 _app_eintrag(_u(2), "2026-12-07T16:36:00Z", "off", "Hausstrom", "Haus vom Stromnetz getrennt", unsicherheit=5),
                 _app_eintrag(_u(3), "2026-12-07T17:00:00Z", "off", "Router", "nie wirksam", storniert="2026-12-07T18:00:00Z"),
                 _app_eintrag(_u(4), "2026-12-07T18:00:00Z", "undefined", "Wallbox", "Wallbox piept")]
    datei = _schreibe(tmp_path, _app_export(eintraege))
    conn = oeffne(tmp_path / "p.sqlite")
    assert importiere_json(conn, datei, 332) == {"neu": 3, "geaendert": 0, "storniert": 0, "entfernt": 0, "unveraendert": 0,
                                                 "uebersprungen": 1}
    tag = lambda d: dt.datetime(2026, 12, d, tzinfo=UTC)                                          # noqa: E731
    e = fuer_zeitraum(conn, 332, tag(6), tag(8))
    assert [(x.buchstabe, x.beginn_utc, x.art, x.geraet, x.ende_utc, x.quelle) for x in e] == [
        ("a", dt.datetime(2026, 12, 6, 15, 7, tzinfo=UTC), "eingeschaltet", "Ecoflow Delta 3", None, "import"),
        ("b", dt.datetime(2026, 12, 7, 16, 36, tzinfo=UTC), "ausgeschaltet", "Hausstrom", None, "import"),
        ("c", dt.datetime(2026, 12, 7, 18, 0, tzinfo=UTC), "sonstiges", "Wallbox", None, "import")]
    assert e[1].notiz == "Haus vom Stromnetz getrennt (Zeit unsicher ± 5 min)" and e[1].person == "" and e[0].uid == _u(1)
    assert importiere_json(conn, datei, 332)["unveraendert"] == 3                    # erneuter Import: keine Doppel
    eintraege[0]["occurred_utc"] = "2026-12-06T15:05:00Z"                           # in der App korrigiert
    eintraege[1]["cancelled_utc"] = "2026-12-08T09:00:00Z"                          # in der App storniert
    del eintraege[3]                                                                 # in der App gelöscht (Regel R13)
    datei = _schreibe(tmp_path, _app_export(eintraege))
    assert importiere_json(conn, datei) == {"neu": 0, "geaendert": 1, "storniert": 1, "entfernt": 1, "unveraendert": 0,
                                            "uebersprungen": 1}
    e = fuer_zeitraum(conn, 332, tag(6), tag(8))
    assert [(x.geraet, x.beginn_utc.minute) for x in e] == [("Ecoflow Delta 3", 5)]
    hist = conn.execute("SELECT h.aktion FROM eingriffe_historie h JOIN eingriffe e ON e.id = h.eingriff_id "
                        "WHERE e.uid = ? ORDER BY h.id", (_u(2),)).fetchall()
    assert [h[0] for h in hist] == ["angelegt", "geloescht"]


def test_momentaufnahme_nur_im_zeitraum(tmp_path):
    """Ein Export ersetzt die Eingriffe seines Zeitraums (G.9); frühere Eingriffe außerhalb bleiben."""
    from enams.protokoll import oeffne, importiere_json, fuer_zeitraum
    conn = oeffne(tmp_path / "p.sqlite")
    nov = _app_eintrag(_u(1), "2026-11-20T10:00:00Z", "on", "Wallbox", "Laden")
    importiere_json(conn, _schreibe(tmp_path, _app_export([nov], period={"from": "2026-11-01T00:00:00Z",
                                                                          "to": "2026-11-30T23:59:59Z"})), 332)
    dez = _app_eintrag(_u(2), "2026-12-02T10:00:00Z", "off", "Wallbox", "Laden beendet")
    assert importiere_json(conn, _schreibe(tmp_path, _app_export([dez])), 332)["entfernt"] == 0
    alle = fuer_zeitraum(conn, 332, dt.datetime(2026, 11, 1, tzinfo=UTC), dt.datetime(2026, 12, 8, tzinfo=UTC))
    assert [x.uid for x in alle] == [_u(1), _u(2)]


def test_import_gesamtexport(tmp_path):
    """enams-full/1: Kategorie über categories, Station aus device; dieselben uids wie im Eingriffs-Export."""
    from enams.protokoll import oeffne, importiere_json, fuer_zeitraum
    eintraege = [_app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt"),
                 _app_eintrag(_u(2), "2026-12-07T17:00:00Z", "off", "Router", "nie wirksam", storniert="2026-12-07T18:00:00Z")]
    conn = oeffne(tmp_path / "p.sqlite")
    z = importiere_json(conn, _schreibe(tmp_path, _gesamtexport(eintraege), "enams-full_332.json"))
    assert (z["neu"], z["uebersprungen"]) == (1, 1)
    assert importiere_json(conn, _schreibe(tmp_path, _app_export(eintraege)), 332)["unveraendert"] == 1
    e, = fuer_zeitraum(conn, 332, dt.datetime(2026, 12, 6, tzinfo=UTC), dt.datetime(2026, 12, 8, tzinfo=UTC))
    assert (e.geraet, e.art, e.notiz) == ("Ecoflow Delta 3", "eingeschaltet", "angesteckt")
    assert importiere_json(conn, _schreibe(tmp_path, _gesamtexport([]), "enams-full_332.json"))["entfernt"] == 1   # alles gelöscht


def test_station_fehlt_im_export(tmp_path):
    """Ohne Geräteangaben in der App (station null): geduldet, wenn --station die Station nennt."""
    from enams.protokoll import oeffne, importiere_json
    conn = oeffne(tmp_path / "p.sqlite")
    eintrag = _app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt")
    datei = _schreibe(tmp_path, _app_export([eintrag], station=None))
    with pytest.raises(ValueError, match="bitte --station angeben"):
        importiere_json(conn, datei)
    assert importiere_json(conn, datei, 332)["neu"] == 1
    voll = _schreibe(tmp_path, _gesamtexport([eintrag], enams_id=None), "enams-full_x.json")
    assert importiere_json(conn, voll, 332)["unveraendert"] == 1


@pytest.mark.parametrize("kopf, eintrag, meldung", [
    ({"format": "enams-eingriffe/2"}, None, "Format enams-eingriffe/2 wird nicht unterstützt"),
    ({"format": "enams-logbook/1"}, None, "Format enams-logbook/1 wird nicht unterstützt"),
    ({"station": 333}, None, "Station 333"),
    ({}, {"switching": "umgesteckt"}, "interventions/1/switching"),
    ({}, {"occurred_utc": "2026-12-06T15:07:00"}, "interventions/1/occurred_utc"),
    ({}, {"uid": ""}, "interventions/1/uid"),
    ({}, {"uncertainty_min": 0}, "interventions/1/uncertainty_min"),
    ({}, {"uid": _u(1)}, "kommt mehrfach vor"),
])
def test_import_app_json_fehler(tmp_path, kopf, eintrag, meldung):
    """Falsches Format, falsche Station oder ein fehlerhafter Eintrag (JSON-Schema): nichts wird importiert."""
    from enams.protokoll import oeffne, importiere_json
    gut = _app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt")
    schlecht = {**_app_eintrag(_u(2), "2026-12-06T16:00:00Z", "off", "Wallbox", "aus"), **(eintrag or {})}
    datei = _schreibe(tmp_path, {**_app_export([gut, schlecht]), **kopf})
    conn = oeffne(tmp_path / "p.sqlite")
    with pytest.raises(ValueError, match=meldung):
        importiere_json(conn, datei, 332)
    assert conn.execute("SELECT COUNT(*) FROM eingriffe").fetchone()[0] == 0


def test_alte_ablage_bekommt_uid_spalte(tmp_path):
    """Protokoll aus der Zeit vor dem JSON-Import (ohne Spalte uid): wird beim Öffnen ergänzt, Einträge bleiben."""
    import sqlite3
    from enams.protokoll import oeffne, fuer_zeitraum
    pfad = tmp_path / "alt.sqlite"
    alt = sqlite3.connect(pfad)
    alt.executescript("""CREATE TABLE eingriffe (id INTEGER PRIMARY KEY, station INTEGER NOT NULL, beginn_utc TEXT NOT NULL,
        ende_utc TEXT, art TEXT NOT NULL, geraet TEXT NOT NULL, ort TEXT, person TEXT, notiz TEXT, quelle TEXT NOT NULL,
        erfasst_utc TEXT NOT NULL, geaendert_utc TEXT, geloescht INTEGER NOT NULL DEFAULT 0);
        INSERT INTO eingriffe (station, beginn_utc, art, geraet, quelle, erfasst_utc)
        VALUES (332, '2026-11-23T18:00:00Z', 'ausgeschaltet', 'Wallbox', 'web', '2026-11-23T18:05:00Z');""")
    alt.commit(); alt.close()
    conn = oeffne(pfad)
    e, = fuer_zeitraum(conn, 332, dt.datetime(2026, 11, 23, tzinfo=UTC), dt.datetime(2026, 11, 24, tzinfo=UTC))
    assert e.geraet == "Wallbox" and e.uid is None


def test_kommandozeile_import_und_liste(tmp_path, capsys):
    from enams.protokoll import main
    datei = _schreibe(tmp_path, _app_export([_app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt")]))
    db = tmp_path / "p.sqlite"
    assert main(["--database", str(db), "import", str(datei)]) == 0
    assert "neu 1" in capsys.readouterr().out
    assert main(["--database", str(db), "list", "--station", "332", "--from", "2026-12-06", "--to", "2026-12-06"]) == 0
    assert "a  06.12.2026 15:07 UTC  eingeschaltet Ecoflow Delta 3 – angesteckt" in capsys.readouterr().out
    assert main(["--database", str(db), "import", str(datei), "--station", "333"]) == 1


def test_wirkung_eines_eingriffs():
    """Synthetisch: Gerät um 19:00 aus -> Pegel sinkt um 8 dB, um 19:40 wieder an -> steigt um 8 dB."""
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    from enams.protokoll import Eingriff
    from enams.helfer import eingriffe
    t0 = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC)
    zeiten = [t0 + dt.timedelta(minutes=10 * i) for i in range(18)]
    werte = np.full((50, 18), 20.0)
    aus, an = t0 + dt.timedelta(hours=1), t0 + dt.timedelta(hours=1, minutes=40)
    for j, t in enumerate(zeiten):
        if aus <= t < an:
            werte[:, j] -= 8
    sp = Spektren(332, "RMS", 3.5e6 + 305.173 * np.arange(50), zeiten, werte, 305.173, "test")
    e = Eingriff(332, aus, "ausgeschaltet", "LED-Beleuchtung", ende_utc=an); e.buchstabe = "a"
    f = eingriffe.pruefe(Kontext(cfg={}, tage=[t0.date()], raster_min=10, spektren=[sp], eingriffe=[e]))
    assert [(x.kennzahlen["schaltvorgang"], x.kennzahlen["differenz_db"]) for x in f] == [("Schalten", -8.0), ("Rückschalten", 8.0)]
    assert f[0].helfer == "eingriffe" and f[0].kategorie == "EINGRIFF_WIRKUNG" and "Eingriff a" in f[0].text


def test_import_beim_bericht(tmp_path, capsys):
    """--interventions: python -m enams.bericht übernimmt den Export vor dem Bericht ins Eingriffsprotokoll (0.23.0);
    passt die Station nicht, wird nichts geschrieben und der Bericht bricht mit Meldung ab."""
    from enams.bericht.__main__ import _importiere_eingriffe
    from enams.protokoll import oeffne, fuer_zeitraum
    eintraege = [_app_eintrag(_u(1), "2026-12-06T15:07:00Z", "on", "Ecoflow Delta 3", "angesteckt"),
                 _app_eintrag(_u(2), "2026-12-07T16:36:00Z", "off", "Hausstrom", "getrennt")]
    datei = _schreibe(tmp_path, _gesamtexport(eintraege), "enams-full_332_x.json")
    db = tmp_path / "daten" / "protokoll.sqlite"
    assert _importiere_eingriffe(datei, db, 999).startswith("Export gehört zu Station 332")
    assert fuer_zeitraum(oeffne(db), 332, dt.datetime(2026, 12, 1, tzinfo=UTC), dt.datetime(2026, 12, 8, tzinfo=UTC)) == []
    assert _importiere_eingriffe(datei, db, None) is None
    assert "Eingriffe aus enams-full_332_x.json übernommen: neu 2" in capsys.readouterr().out
    e = fuer_zeitraum(oeffne(db), 332, dt.datetime(2026, 12, 1, tzinfo=UTC), dt.datetime(2026, 12, 8, tzinfo=UTC))
    assert [x.geraet for x in e] == ["Ecoflow Delta 3", "Hausstrom"]
    assert _importiere_eingriffe(datei, db, 332) is None and "unveraendert 2" in capsys.readouterr().out
    assert "erwartet wird ein Export der App" in _importiere_eingriffe(tmp_path / "protokoll.csv", db, 332)
    assert "nicht gefunden" in _importiere_eingriffe(tmp_path / "fehlt.json", db, 332)


def test_import_beim_bericht_fehler_bricht_ab(tmp_path, capsys):
    """Ein kaputter Export verhindert den Bericht (Rückgabe 1), bevor Daten gelesen werden."""
    from enams.bericht.__main__ import main
    kaputt = _schreibe(tmp_path, {"format": "enams-interventions/1"}, "enams-interventions_332_x.json")
    rc = main(["--day-zips", str(tmp_path), "--from", "2026-12-01", "--to", "2026-12-01", "--html-only", "--no-ai",
               "--interventions", str(kaputt), "--intervention-log", str(tmp_path / "p.sqlite")])
    assert rc == 1 and "Fehler beim Import der Eingriffe: enams-interventions_332_x.json" in capsys.readouterr().err
