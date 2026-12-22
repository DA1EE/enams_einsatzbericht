"""Tage der Merkmale und Schaltfenster der Eingriffe in der KI-Eingabe (Programmversion 0.28.0)."""
import datetime as dt

UTC = dt.timezone.utc


def t(tag, h, m=0):
    return dt.datetime(2026, 12, tag, h, m, tzinfo=UTC)


def test_tage_aller_beruehrten_tage():
    """Ein Zeitbereich über die ganze Woche zählt alle Tage; ein Ende um Mitternacht keinen weiteren Tag."""
    from enams.bericht.erzeugen import _tage
    assert len(_tage([(t(14, 0), t(21, 0))])) == 7
    assert _tage([(t(14, 22), t(15, 2))]) == [dt.date(2026, 12, 14), dt.date(2026, 12, 15)]
    assert _tage([(t(14, 10), t(14, 11)), (t(16, 23, 50), t(17, 0))]) == [dt.date(2026, 12, 14), dt.date(2026, 12, 16)]


def test_merkmal_zeile_tage_ganze_woche():
    """Bisher stand bei einem Merkmal über die ganze Woche nur der erste Tag („14.12.“)."""
    from enams.bericht.erzeugen import _merkmal_zeilen
    from enams.merkmale import Merkmal
    woche = Merkmal("Kanten", "warnung", "Kanten im Rauschboden", [(t(14, 0), t(21, 0))], nr=2, kategorie="PLATEAU_KANTEN")
    kurz = Merkmal("Impuls", "info", "Impuls", [(t(14, 15, 10), t(14, 15, 20))], nr=29, kategorie="KURZER_BREITBANDIMPULS")
    z = _merkmal_zeilen([woche, kurz], {})
    assert [x["tage"] for x in z] == ["7 Tage", "14.12."]
    assert z[0]["schaltfenster"] == [] and z[1]["schaltfenster"] == []          # ohne Eingriffe keine Fenster


def _eingriffe():
    from enams.protokoll import Eingriff, kennzeichnen
    liste = [Eingriff(332, t(14, 14, 14), "eingeschaltet", "TS2000 Funkbetrieb"),        # a₁ ─┐ ein
             Eingriff(332, t(14, 17, 7), "ausgeschaltet", "TS2000 Funkbetrieb"),         # a₂ ─┘
             Eingriff(332, t(15, 8), "ausgeschaltet", "Wallbox"),                         # b₁ ─┐ aus
             Eingriff(332, t(15, 10), "eingeschaltet", "Wallbox"),                        # b₂ ─┘
             Eingriff(332, t(16, 6), "eingeschaltet", "Lampe", ende_utc=t(16, 7)),        # c    mit Ende
             Eingriff(332, t(17, 6), "umgesteckt", "Antenne", ende_utc=t(17, 7))]         # d    kein Schaltzustand
    kennzeichnen(liste)
    return liste


def test_schaltfenster_aus_paaren_und_eintraegen_mit_ende():
    from enams.protokoll import schaltfenster
    f = schaltfenster(_eingriffe())
    assert [(x["buchstaben"], x["zustand"], x["von"], x["bis"]) for x in f] == [
        ("a₁–a₂", "eingeschaltet", t(14, 14, 14), t(14, 17, 7)),
        ("b₁–b₂", "ausgeschaltet", t(15, 8), t(15, 10)),
        ("c", "eingeschaltet", t(16, 6), t(16, 7))]


def test_im_schaltfenster_ganz_teilweise_und_dauerzustand():
    """Ganz: alle Messungen im Fenster (die letzte Messung eines Bereichs liegt ein Raster vor seinem Ende); teilweise
    mit Zahl der berührenden Zeitbereiche; Zeitbereiche ab 24 Stunden zählen nicht."""
    from enams.bericht.erzeugen import _im_schaltfenster
    from enams.protokoll import schaltfenster
    f = schaltfenster(_eingriffe())
    ganz = _im_schaltfenster([(t(14, 15, 10), t(14, 15, 50)), (t(14, 17, 0), t(14, 17, 10))], f, 10)
    assert ganz == [{"eingriffe": "a₁–a₂", "geraet": "TS2000 Funkbetrieb", "zustand": "eingeschaltet",
                     "fenster_utc": "14.12. 14:14–17:07", "lage": "ganz"}]
    teil = _im_schaltfenster([(t(14, 4), t(14, 5)), (t(14, 16), t(15, 7))], f, 10)
    assert teil == [{"eingriffe": "a₁–a₂", "geraet": "TS2000 Funkbetrieb", "zustand": "eingeschaltet",
                     "fenster_utc": "14.12. 14:14–17:07", "lage": "teilweise", "zeitbereiche_im_fenster": "1 von 2"}]
    assert _im_schaltfenster([(t(14, 0), t(21, 0))], f, 10) == []                       # Dauerzustand über die Woche
    assert _im_schaltfenster([(t(14, 17, 10), t(14, 18))], f, 10) == []                 # erst nach dem Ausschalten
    aus = _im_schaltfenster([(t(15, 8, 30), t(15, 9))], f, 10)
    assert [(x["eingriffe"], x["zustand"], x["lage"]) for x in aus] == [("b₁–b₂", "ausgeschaltet", "ganz")]


def test_schaltfenster_in_merkmal_und_stoerbild_zeilen():
    """Merkmal und Störbild nennen ihr Fenster; die Eingriffswirkung selbst und ein Störbild daraus nicht."""
    from enams.bericht.erzeugen import _merkmal_zeilen, _stoerbild_zeilen
    from enams.merkmale import Merkmal
    from enams.protokoll import schaltfenster
    from enams.stoerbilder import Stoerbild
    f = schaltfenster(_eingriffe())
    m = Merkmal("Breitband", "warnung", "Pegel steigt", [(t(14, 15, 10), t(14, 15, 50))], nr=28,
                kategorie="GESCHALTETER_BREITBANDSTOERER")
    w = Merkmal("Wirkung", "info", "Eingriff a₂", [(t(14, 16, 37), t(14, 17, 37))], nr=34, kategorie="EINGRIFF_WIRKUNG")
    zeilen = {z["nr"]: z for z in _merkmal_zeilen([m, w], {}, fenster=f, raster_min=10)}
    assert [x["eingriffe"] for x in zeilen[28]["schaltfenster"]] == ["a₁–a₂"]
    assert zeilen[34]["schaltfenster"] == []
    sb = {z["kennung"]: z for z in _stoerbild_zeilen([Stoerbild("M", [m], hauptkategorie=m.kategorie),
                                                       Stoerbild("L", [w], hauptkategorie=w.kategorie)], {}, f, 10)}
    assert sb["M"]["schaltfenster"][0]["lage"] == "ganz"
    assert sb["L"]["schaltfenster"] == []


def test_systemanweisung_erklaert_schaltfenster():
    from enams.bericht.ki import SYSTEM
    assert "im_schaltfenster" in SYSTEM and "eigene Signal" in SYSTEM
