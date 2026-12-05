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
