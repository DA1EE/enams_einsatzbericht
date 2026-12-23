"""Eigener Funkbetrieb: Sperrzeiten aus dem Eingriffsprotokoll und ihre Wirkung auf die Auswertung (Programmversion 0.29.0)."""
import datetime as dt
import json
import numpy as np
import pytest

UTC = dt.timezone.utc


def t(tag, h, m=0):
    return dt.datetime(2026, 12, tag, h, m, tzinfo=UTC)


def _e(zeit, art, geraet="Funkbetrieb KW", funk=True, ende=None, u=None, buchstabe=""):
    from enams.protokoll import Eingriff
    return Eingriff(332, zeit, art, geraet, ende_utc=ende, funkbetrieb=funk, unsicherheit_min=u, buchstabe=buchstabe)


CFG = {"radio_operation": {"margin_min": 10, "max_open_min": 240}}


def _spannen(sperren):
    return [(s.von, s.bis, s.art) for s in sperren]


def test_paar_mit_rand_und_unsicherheit():
    """Ein bis aus, nach außen um Zeitunsicherheit und Rand erweitert; Eingriffe ohne Funkbetrieb zählen nicht."""
    from enams.protokoll import funkbetrieb_zeitraeume
    liste = [_e(t(14, 14), "eingeschaltet", buchstabe="a₁"), _e(t(14, 16), "ausgeschaltet", u=5, buchstabe="a₂"),
             _e(t(14, 15), "eingeschaltet", geraet="Wallbox", funk=False)]
    s = funkbetrieb_zeitraeume(liste, CFG)
    assert _spannen(s) == [(t(14, 13, 50), t(14, 16, 15), "paar")]
    assert s[0].buchstaben == "a₁–a₂" and s[0].hinweis == "" and s[0].geraet == "Funkbetrieb KW"


def test_fehlende_gegenereignisse_hoechstdauer():
    """ein ohne aus: bis höchstens max_open_min (oder bis zum nächsten ein); aus ohne ein: ab höchstens max_open_min
    davor; jeweils mit Hinweis."""
    from enams.protokoll import funkbetrieb_zeitraeume
    liste = [_e(t(14, 8), "eingeschaltet", buchstabe="a₁"),              # zweimal ein: endet beim zweiten ein
             _e(t(14, 9), "eingeschaltet", buchstabe="a₂"),              # ohne aus: höchstens 4 h
             _e(t(15, 20), "ausgeschaltet", buchstabe="b"),              # ohne ein: höchstens 4 h davor
             _e(t(14, 23), "eingeschaltet", geraet="Funkbetrieb KW", funk=False)]
    s = funkbetrieb_zeitraeume([liste[0], liste[1]], CFG) + funkbetrieb_zeitraeume([liste[2]], CFG)
    assert _spannen(s) == [(t(14, 7, 50), t(14, 9, 10), "ohne_ende"), (t(14, 8, 50), t(14, 13, 10), "ohne_ende"),
                           (t(15, 15, 50), t(15, 20, 10), "ohne_beginn")]
    assert "zweimal eingeschaltet (a₁, a₂)" in s[0].hinweis
    assert "Ende von a₂ nicht protokolliert" in s[1].hinweis and "240 min" in s[1].hinweis
    assert "Beginn vor b nicht protokolliert" in s[2].hinweis


def test_langes_paar_bleibt_mit_hinweis():
    """Ein und aus gehören zusammen, auch wenn dazwischen mehr als max_open_min liegen (z. B. ein Contest); Hinweis."""
    from enams.protokoll import funkbetrieb_zeitraeume
    s = funkbetrieb_zeitraeume([_e(t(14, 9), "eingeschaltet", buchstabe="a₁"), _e(t(15, 20), "ausgeschaltet", buchstabe="a₂")], CFG)
    assert _spannen(s) == [(t(14, 8, 50), t(15, 20, 10), "paar")] and "länger als 240 min" in s[0].hinweis


def test_einzeln_und_bereich_und_je_geraet():
    """Eingriff ohne Schaltung: nur um seinen Zeitpunkt; Eintrag mit Ende: Beginn bis Ende; Geräte getrennt."""
    from enams.protokoll import funkbetrieb_zeitraeume
    liste = [_e(t(14, 10), "sonstiges", u=15),
             _e(t(14, 12), "eingeschaltet", geraet="Funkbetrieb 2 m", ende=t(14, 13)),
             _e(t(14, 11), "eingeschaltet"), _e(t(14, 11, 30), "eingeschaltet", geraet="funkbetrieb  kw")]   # dasselbe Gerät
    s = funkbetrieb_zeitraeume(liste, CFG)
    assert _spannen(s) == [(t(14, 9, 35), t(14, 10, 25), "einzeln"), (t(14, 10, 50), t(14, 11, 40), "ohne_ende"),
                           (t(14, 11, 20), t(14, 15, 40), "ohne_ende"), (t(14, 11, 50), t(14, 13, 10), "bereich")]


def test_gesperrte_messungen_ende_ausschliesslich():
    from enams.protokoll import Sperrzeit, gesperrte_messungen
    s = [Sperrzeit(t(14, 10), t(14, 11), "Funk", "a", "paar")]
    zeiten = [t(14, 9, 50), t(14, 10), t(14, 10, 50), t(14, 11)]
    assert gesperrte_messungen(zeiten, s) == {t(14, 10), t(14, 10, 50)}


def _export(eintraege, kopf=None):
    return {"format": "enams-interventions/1", "station": 332, "app_version": "0.4.0", "schema_version": 2,
            "created_utc": "2026-12-15T10:00:00Z", "deployment_uid": None,
            "period": {"from": "2026-12-14T00:00:00Z", "to": "2026-12-14T23:59:59Z"}, **(kopf or {}), "interventions": eintraege}


def _eintrag(n, zeit, schaltung, kategorie, art=None, u=None):
    e = {"uid": f"00000000-0000-4000-8000-{n:012d}", "occurred_utc": zeit, "uncertainty_min": u, "switching": schaltung,
         "description": "Test", "category": kategorie, "category_uid": f"00000000-0000-4000-9000-{len(kategorie):012d}",
         "recorded_utc": "2026-12-14T20:00:00Z", "cancelled_utc": None, "deployment_uid": None,
         "central_transfer_allowed": False}
    if art:
        e["category_kind"] = art
    return e


def test_import_app_category_kind(tmp_path):
    """category_kind = radio_operation setzt funkbetrieb, uncertainty_min die Zeitunsicherheit; ändert sich die Art in der
    App, ändert der nächste Import den Eingriff. Ohne category_kind (App bis 0.3.1) kein Funkbetrieb."""
    from enams.protokoll import oeffne, importiere_json, fuer_zeitraum
    eintraege = [_eintrag(1, "2026-12-14T14:00:00Z", "on", "Funkbetrieb KW", "radio_operation", u=5),
                 _eintrag(2, "2026-12-14T16:00:00Z", "off", "Funkbetrieb KW", "radio_operation"),
                 _eintrag(3, "2026-12-14T18:00:00Z", "on", "Wallbox")]
    datei = tmp_path / "e.json"
    datei.write_text(json.dumps(_export(eintraege)), encoding="utf-8")
    conn = oeffne(tmp_path / "p.sqlite")
    assert importiere_json(conn, datei, 332)["neu"] == 3
    e = fuer_zeitraum(conn, 332, t(14, 0), t(15, 0))
    assert [(x.geraet, x.funkbetrieb, x.unsicherheit_min) for x in e] == [
        ("Funkbetrieb KW", True, 5), ("Funkbetrieb KW", True, None), ("Wallbox", False, None)]
    for x in eintraege[:2]:
        x["category_kind"] = "interference_suspect"                     # in der App umgestellt
    datei.write_text(json.dumps(_export(eintraege)), encoding="utf-8")
    assert importiere_json(conn, datei, 332)["geaendert"] == 2
    assert not any(x.funkbetrieb for x in fuer_zeitraum(conn, 332, t(14, 0), t(15, 0)))


def test_import_gesamtexport_kind_an_der_kategorie(tmp_path):
    """Im Gesamtexport steht die Art an der Kategorie (kind)."""
    from enams.protokoll import oeffne, importiere_json, fuer_zeitraum
    e = _eintrag(1, "2026-12-14T14:00:00Z", "on", "Funkbetrieb KW")
    voll = {"format": "enams-full/1", "app_version": "0.4.0", "schema_version": 2, "created_utc": "2026-12-15T10:00:00Z",
            "device": {"uid": "00000000-0000-4000-8000-000000000090", "enams_id": 332, "device_name": "Muster",
                       "serial_number": "7", "updated_utc": "2026-11-16T08:00:00Z", "row_version": 1},
            "categories": [{"uid": e["category_uid"], "name": "Funkbetrieb KW", "kind": "radio_operation",
                            "created_utc": "2026-11-16T08:00:00Z", "row_version": 2}],
            "deployments": [],
            "change_log": [{"uid": "00000000-0000-4000-8000-000000000091", "change_set_uid": "00000000-0000-4000-8000-000000000092",
                            "table_name": "category", "record_uid": e["category_uid"], "field_name": "kind",
                            "old_value": "interference_suspect", "new_value": "radio_operation", "changed_utc": "2026-12-14T20:00:00Z"}],
            "interventions": [{**{k: v for k, v in e.items() if k not in ("category", "deployment_uid", "central_transfer_allowed")},
                               "cancel_reason": None, "row_version": 1}]}
    datei = tmp_path / "voll.json"
    datei.write_text(json.dumps(voll), encoding="utf-8")
    conn = oeffne(tmp_path / "p.sqlite")
    importiere_json(conn, datei, 332)
    assert [x.funkbetrieb for x in fuer_zeitraum(conn, 332, t(14, 0), t(15, 0))] == [True]


def test_alte_ablage_bekommt_funkbetrieb_spalten(tmp_path):
    import sqlite3
    from enams.protokoll import oeffne, fuer_zeitraum
    pfad = tmp_path / "alt.sqlite"
    c = sqlite3.connect(pfad)
    c.executescript("""CREATE TABLE eingriffe (id INTEGER PRIMARY KEY, station INTEGER NOT NULL, beginn_utc TEXT NOT NULL,
        ende_utc TEXT, art TEXT NOT NULL, geraet TEXT NOT NULL, ort TEXT, person TEXT, notiz TEXT, quelle TEXT NOT NULL,
        erfasst_utc TEXT NOT NULL, geaendert_utc TEXT, geloescht INTEGER NOT NULL DEFAULT 0, uid TEXT);
        INSERT INTO eingriffe (station, beginn_utc, art, geraet, quelle, erfasst_utc)
        VALUES (332, '2026-12-14T14:00:00Z', 'eingeschaltet', 'TS2000 Funkbetrieb', 'import', '2026-12-14T15:00:00Z');""")
    c.commit(); c.close()
    e = fuer_zeitraum(oeffne(pfad), 332, t(14, 0), t(15, 0))
    assert [(x.geraet, x.funkbetrieb, x.unsicherheit_min) for x in e] == [("TS2000 Funkbetrieb", False, None)]


def test_maskiert_kopie_mit_nan():
    from enams.bericht.daten import maskiert
    from enams.modell import Spektren
    zeiten = [t(14, 10), t(14, 10, 10), t(14, 10, 20)]
    sp = Spektren(332, "RMS", np.array([1e6, 2e6]), zeiten, np.arange(6, dtype=float).reshape(2, 3), 305.0, "csv")
    m = maskiert(sp, {t(14, 10, 10)})
    assert np.isnan(m.werte_dbuvm[:, 1]).all() and not np.isnan(m.werte_dbuvm[:, [0, 2]]).any()
    assert m.zeiten_utc == zeiten and not np.isnan(sp.werte_dbuvm).any()          # Original unverändert
    assert maskiert(sp, set()) is sp


def test_ungueltige_messungen_mit_funkbetrieb():
    from enams.bericht.kennzahlen import ungueltige_messungen
    from enams.protokoll import Sperrzeit
    vorhanden = {t(14, 10, m) for m in range(0, 60, 10)}
    sperren = [Sperrzeit(t(14, 10, 5), t(14, 10, 35), "Funk", "a₁–a₂", "paar")]
    alle, gruende = ungueltige_messungen([], vorhanden, sperren)
    assert alle == {t(14, 10, 10), t(14, 10, 20), t(14, 10, 30)}
    assert gruende == [{"grund": "Funkbetrieb", "merkmale": [], "messungen": 3, "zeitbereiche": [(t(14, 10, 5), t(14, 10, 35))]}]


def test_helfer_eingriffe_bewertet_funkbetrieb_nicht():
    """Ein Funkbetrieb ist keine Störquelle: keine Merkmale Wirkung Eingriff, auch bei deutlicher Pegeländerung."""
    from enams.helfer import eingriffe
    from enams.modell import Spektren
    zeiten = [t(14, 9) + dt.timedelta(minutes=10 * i) for i in range(12)]
    werte = np.array([[10.0] * 6 + [30.0] * 6])
    sp = Spektren(332, "RMS", np.array([7.1e6]), zeiten, werte, 305.0, "csv")

    class K:
        cfg = {}
        spektren = [sp]
    K.eingriffe = [_e(t(14, 10), "eingeschaltet", buchstabe="a")]
    assert eingriffe.pruefe(K) == []
    K.eingriffe = [_e(t(14, 10), "eingeschaltet", geraet="Wallbox", funk=False, buchstabe="a")]
    assert len(eingriffe.pruefe(K)) == 1


def test_schaltfenster_ohne_funkbetrieb():
    from enams.protokoll import schaltfenster
    liste = [_e(t(14, 14), "eingeschaltet", buchstabe="a₁"), _e(t(14, 16), "ausgeschaltet", buchstabe="a₂")]
    assert schaltfenster(liste) == []


@pytest.mark.testdaten
def test_lade_und_kontext_maskieren_funkbetrieb(tmp_path, cfg):
    """Mit echten Tagesdaten: Sperrzeit aus dem Protokoll, Rohdaten unverändert, Helfer-Eingaben maskiert, Kennzahlen
    ohne die gesperrten Messungen, Grund Funkbetrieb unter den ungültigen Messungen."""
    from conftest import TESTDATEN, KW48
    from enams.bericht import daten as daten_mod, kennzahlen as kz_mod
    from enams.protokoll import oeffne, erfasse, Eingriff
    tag = KW48[2]
    ein = dt.datetime.combine(tag, dt.time(14, 0), UTC)
    db = tmp_path / "p.sqlite"
    conn = oeffne(db)
    erfasse(conn, Eingriff(332, ein, "eingeschaltet", "Funkbetrieb KW", quelle="import", funkbetrieb=True))
    erfasse(conn, Eingriff(332, ein + dt.timedelta(hours=1), "ausgeschaltet", "Funkbetrieb KW", quelle="import", funkbetrieb=True))
    conn.close()
    d = daten_mod.lade(TESTDATEN, [tag], cfg, ["40 m"], 332, protokoll_pfad=db)
    assert [(s.art, s.buchstaben) for s in d.funkbetrieb] == [("paar", "a₁–a₂")]
    assert d.gesperrt and all(ein - dt.timedelta(minutes=10) <= x < ein + dt.timedelta(minutes=70) for x in d.gesperrt)
    assert d.gesperrt <= d.vorhanden
    roh = d.rms[tag]
    spalten = [i for i, x in enumerate(roh.zeiten_utc) if x in d.gesperrt]
    assert not np.isnan(roh.werte_dbuvm[:, spalten]).all()                       # Rohdaten für die Diagramme unverändert
    k = kz_mod.kontext(d, cfg, {"lat": 49.9, "lon": 11.6}, False)
    assert k.gesperrt == d.gesperrt and k.vorhanden == d.vorhanden
    for sp in k.spektren + k.lf + k.uebersicht:
        j = [i for i, x in enumerate(sp.zeiten_utc) if x in d.gesperrt]
        assert np.isnan(sp.werte_dbuvm[:, j]).all()
    assert k.dcf[k.dcf.zeit.isin(d.gesperrt)][["traeger", "rauschen"]].isna().all().all()
    _, ungueltig = kz_mod.ungueltige_messungen([], d.vorhanden, d.funkbetrieb)
    assert ungueltig[0]["grund"] == "Funkbetrieb" and ungueltig[0]["messungen"] == len(d.gesperrt)


def _band(werte):
    from enams.modell import Spektren
    zeiten = [t(1, 0) + dt.timedelta(minutes=10 * i) for i in range(len(werte))]
    pegel = np.tile(np.array(werte, float), (60, 1)) + np.random.default_rng(3).normal(0, 0.1, (60, len(werte)))
    return Spektren(332, "RMS", np.linspace(3.5e6, 3.8e6, 60), zeiten, pegel, 305.17, "csv")


@pytest.mark.parametrize("stufe, seite, text", [([10] * 20 + [22] * 30, "ende", "danach Funkbetrieb"),
                                                ([22] * 30 + [10] * 20, "beginn", "davor Funkbetrieb")])
def test_aenderung_nennt_funkbetrieb_statt_datenluecke(stufe, seite, text):
    """Endet die Beobachtung an einer gesperrten Messung, ist der Grund Funkbetrieb und keine Datenlücke."""
    from enams.bericht.daten import maskiert
    from enams.erkenner import Kontext
    from enams.helfer import aenderung
    sp = _band(stufe)
    gesperrt = set(sp.zeiten_utc[35:42] if seite == "ende" else sp.zeiten_utc[8:15])
    f = aenderung.pruefe(Kontext(cfg={"aenderung": {}}, tage=[t(1, 0).date()], raster_min=10, spektren=[maskiert(sp, gesperrt)],
                                 gesperrt=gesperrt))
    assert [x.kennzahlen[f"{seite}_grund"] for x in f] == ["funkbetrieb"]
    assert text in f[0].text and "Datenlücke" not in f[0].text


def test_eingriff_im_funkbetrieb_nicht_messbar_und_name_unveraendert(cfg):
    """Gesperrte Messungen zählen nicht zu min_measurements; Punkte im Gerätenamen bleiben stehen."""
    from enams.bericht.daten import maskiert
    from enams.bericht.erzeugen import _eingriff_zeilen
    from enams.erkenner import Kontext
    from enams.helfer import eingriffe
    sp = _band([10] * 25 + [20] * 25)
    e = _e(sp.zeiten_utc[25], "ausgeschaltet", geraet="Fa. Meier 2.0", funk=False, buchstabe="b")
    kontext = lambda s: Kontext(cfg=cfg, tage=[t(1, 0).date()], raster_min=10, spektren=[s], eingriffe=[e])  # noqa: E731
    f = eingriffe.pruefe(kontext(sp))
    assert len(f) == 1 and "Fa. Meier 2.0 ausgeschaltet" in f[0].text and "um 10,0 dB" in f[0].text
    gesperrt = set(sp.zeiten_utc[24:40])                                         # davor 2 Messungen, danach keine
    assert eingriffe.pruefe(kontext(maskiert(sp, gesperrt))) == []
    vorhanden = set(sp.zeiten_utc)
    assert _eingriff_zeilen([e], [], vorhanden, cfg)[0]["messbar"]
    assert not _eingriff_zeilen([e], [], vorhanden - gesperrt, cfg)[0]["messbar"]


def test_ungueltige_messungen_ueberlappend_nur_einmal():
    from enams.bericht.kennzahlen import ungueltige_messungen
    from enams.merkmale import Merkmal
    zeiten = {t(1, 0) + dt.timedelta(minutes=10 * i) for i in range(20)}
    f = [Merkmal("Gerätefehler", "fehler", "", [(t(1, 0), t(1, 1, 40))], nr=1),
         Merkmal("Gerätefehler", "fehler", "", [(t(1, 0, 50), t(1, 2, 30))], nr=2)]
    alle, gruende = ungueltige_messungen(f, zeiten)
    assert len(alle) == 15 and gruende[0]["messungen"] == 15 and gruende[0]["merkmale"] == [1, 2]
