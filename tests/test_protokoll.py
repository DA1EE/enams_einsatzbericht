"""Eingriffsprotokoll vor Ort: Erfassen, nachträglich ändern, Import aus der Vorlage, Buchstaben, Wirkung."""
import datetime as dt
import numpy as np
import pytest
from conftest import WURZEL

UTC = dt.timezone.utc


def test_buchstaben():
    from enams.protokoll import buchstabe
    assert [buchstabe(i) for i in (1, 2, 26, 27, 28, 52, 53)] == ["a", "b", "z", "aa", "ab", "az", "ba"]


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


def _app_export(eintraege, station=332, **kopf):
    return {"format": "enams-eingriffe/2", "station": station, "app_version": "0.12.0-prototyp", "schema_version": 1,
            "erzeugt_utc": "2026-12-09T22:29:06Z", **kopf, "eingriffe": eintraege}


def _app_eintrag(uid, zeit, schaltung, kategorie, beschreibung, storniert=False, unsicherheit=None):
    return {"uid": uid, "zeitpunkt_utc": zeit, "unsicherheit_min": unsicherheit, "schaltung": schaltung,
            "beschreibung": beschreibung, "kategorie": kategorie, "erfasst_utc": "2026-12-08T19:45:00Z",
            "erfasst_von": "DA1EE", "storniert": storniert}


def test_import_app_json(tmp_path):
    """Export der Erfassungs-App: Schaltvorgänge mit uid; erneuter Import ändert nichts, Änderung und Storno wirken."""
    import json
    from enams.protokoll import oeffne, importiere_json, fuer_zeitraum
    datei = tmp_path / "eingriffe_export.json"
    eintraege = [_app_eintrag("u1", "2026-12-06T15:07:00Z", "ein", "Ecoflow Delta 3", "angesteckt zur Stromversorgung des ENAMS"),
                 _app_eintrag("u2", "2026-12-07T16:36:00Z", "aus", "Hausstrom", "Haus vom Stromnetz getrennt", unsicherheit=5),
                 _app_eintrag("u3", "2026-12-07T17:00:00Z", "aus", "Router", "nie wirksam", storniert=True)]
    datei.write_text(json.dumps(_app_export(eintraege)), encoding="utf-8")
    conn = oeffne(tmp_path / "p.sqlite")
    assert importiere_json(conn, datei, 332) == {"neu": 2, "geaendert": 0, "storniert": 0, "unveraendert": 0, "uebersprungen": 1}
    tag = lambda d: dt.datetime(2026, 12, d, tzinfo=UTC)                                          # noqa: E731
    e = fuer_zeitraum(conn, 332, tag(6), tag(8))
    assert [(x.buchstabe, x.beginn_utc, x.art, x.geraet, x.ende_utc, x.quelle) for x in e] == [
        ("a", dt.datetime(2026, 12, 6, 15, 7, tzinfo=UTC), "eingeschaltet", "Ecoflow Delta 3", None, "import"),
        ("b", dt.datetime(2026, 12, 7, 16, 36, tzinfo=UTC), "ausgeschaltet", "Hausstrom", None, "import")]
    assert e[1].notiz == "Haus vom Stromnetz getrennt (Zeit unsicher ± 5 min)" and e[1].person == "DA1EE" and e[0].uid == "u1"
    assert importiere_json(conn, datei, 332)["unveraendert"] == 2                    # erneuter Import: keine Doppel
    eintraege[0]["zeitpunkt_utc"] = "2026-12-06T15:05:00Z"                          # in der App korrigiert
    eintraege[1]["storniert"] = True                                                 # in der App storniert
    datei.write_text(json.dumps(_app_export(eintraege)), encoding="utf-8")
    assert importiere_json(conn, datei) == {"neu": 0, "geaendert": 1, "storniert": 1, "unveraendert": 0, "uebersprungen": 1}
    e = fuer_zeitraum(conn, 332, tag(6), tag(8))
    assert [(x.geraet, x.beginn_utc.minute) for x in e] == [("Ecoflow Delta 3", 5)]
    hist = conn.execute("SELECT h.aktion FROM eingriffe_historie h JOIN eingriffe e ON e.id = h.eingriff_id "
                        "WHERE e.uid = 'u2' ORDER BY h.id").fetchall()
    assert [h[0] for h in hist] == ["angelegt", "geloescht"]


@pytest.mark.parametrize("kopf, eintrag, meldung", [
    ({"format": "enams-eingriffe/1"}, None, "Format"),
    ({"schema_version": 2}, None, "Schema-Version"),
    ({"station": 333}, None, "Station 333"),
    ({}, {"schaltung": "umgesteckt"}, "Schaltung"),
    ({}, {"zeitpunkt_utc": "2026-12-06T15:07:00"}, "ohne Zeitzone"),
    ({}, {"uid": ""}, "ohne uid"),
])
def test_import_app_json_fehler(tmp_path, kopf, eintrag, meldung):
    """Falsches Format, falsche Station oder ein fehlerhafter Eintrag: nichts wird importiert."""
    import json
    from enams.protokoll import oeffne, importiere_json
    gut = _app_eintrag("u1", "2026-12-06T15:07:00Z", "ein", "Ecoflow Delta 3", "angesteckt")
    schlecht = {**_app_eintrag("u2", "2026-12-06T16:00:00Z", "aus", "Wallbox", "aus"), **(eintrag or {})}
    datei = tmp_path / "x.json"
    datei.write_text(json.dumps({**_app_export([gut, schlecht]), **kopf}), encoding="utf-8")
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
    import json
    from enams.protokoll import main
    datei = tmp_path / "eingriffe_export.json"
    datei.write_text(json.dumps(_app_export([_app_eintrag("u1", "2026-12-06T15:07:00Z", "ein", "Ecoflow Delta 3", "angesteckt")])),
                     encoding="utf-8")
    db = tmp_path / "p.sqlite"
    assert main(["--datenbank", str(db), "import", str(datei)]) == 0
    assert "neu 1" in capsys.readouterr().out
    assert main(["--datenbank", str(db), "liste", "--station", "332", "--von", "2026-12-06", "--bis", "2026-12-06"]) == 0
    assert "a  06.12.2026 15:07 UTC  eingeschaltet Ecoflow Delta 3 – angesteckt" in capsys.readouterr().out
    assert main(["--datenbank", str(db), "import", str(datei), "--station", "333"]) == 1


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
