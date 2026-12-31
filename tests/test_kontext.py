"""Ein Kontext für Bericht, Kommandozeile der Helfer und Skripte (bericht.kontext).
Synthetische Station 999, zwei Tage an zwei Standorten: Einsatz A endet am ersten Tag um 03:00, B beginnt um 04:00 UTC."""
import datetime as dt, json, re, zipfile
from dataclasses import fields
import numpy as np
import pandas as pd
import pytest
from conftest import WURZEL, ohne_kanalraster

UTC = dt.timezone.utc
BIN = 305.173
TAGE = [dt.date(2026, 11, 23), dt.date(2026, 11, 24)]


def t(stunde, minute=0, tag=0):
    return dt.datetime(2026, 11, 23 + tag, stunde, minute, tzinfo=UTC)


A = {"station": 999, "von": dt.datetime(2026, 11, 16, tzinfo=UTC), "bis": t(3), "standort": "Adorf", "lat": 49.9, "lon": 11.6}
B = {"station": 999, "von": t(4), "bis": None, "standort": "Bdorf", "lat": 51.3, "lon": 9.5}
FUNK, GERAET = (t(18), t(19)), (t(12, tag=1), t(14, tag=1))                  # own transmissions, a device that is switched


@pytest.fixture(scope="module")
def ordner(tmp_path_factory):
    """Noise floor at the rural level, +25 dB during the own transmissions and +9 dB while the device is on."""
    from enams.referenz import e_rural_dbuvm
    ziel, rng = tmp_path_factory.mktemp("kontext"), np.random.default_rng(5)
    f = np.concatenate([lo + BIN * np.arange(98) for lo in (66222.0, *np.arange(1.45e6, 30e6, 0.7e6))])
    for tag in TAGE:
        zeiten = [dt.datetime.combine(tag, dt.time(), UTC) + dt.timedelta(minutes=10 * i) for i in range(144)]
        werte = e_rural_dbuvm(f, BIN)[:, None] + rng.normal(0, 1, (f.size, 144))
        for (von, bis), db in ((FUNK, 25), (GERAET, 9)):
            werte[:, [von <= x < bis for x in zeiten]] += db
        werte[np.argmin(np.abs(f - 77.5e3))] = 60.0                          # DCF77
        tabelle = pd.DataFrame(werte, index=f, columns=[f"{x:%H:%M}" for x in zeiten])
        with zipfile.ZipFile(ziel / f"999_{tag}.zip", "w") as z:
            z.writestr(f"RSFS999_{tag}_300.csv", tabelle.to_csv(sep=";", decimal=",", float_format="%.2f"))
            z.writestr(f"PSFS999_{tag}.csv", ";00:00\n")
    return ziel


@pytest.fixture
def aufbau(ordner, cfg, tmp_path, monkeypatch):
    """Configuration, equipment log and intervention log for the command line and the report."""
    from enams.bericht import daten
    from enams.helfer import __main__ as zeile
    from enams.protokoll import Eingriff, erfasse, oeffne
    from enams.quellen import geraetebuch as gb
    c = ohne_kanalraster(cfg, tmp_path)
    c["cache"]["directory"], c["report"]["bands"] = str(tmp_path / "cache"), ["80 m", "40 m"]
    c["eingriffe"]["min_days"] = 1                                           # only the day before to compare with
    monkeypatch.setattr(zeile, "lade", lambda *_: c)
    for modul in (gb, daten):
        monkeypatch.setattr(modul, "lese_geraetebuch", lambda pfad: {"station": {"id": 999}, "einsaetze": [A, B]})
    monkeypatch.setattr(gb, "protokoll", lambda buch: None)
    (buch := tmp_path / "buch.json").write_text("{}")
    conn = oeffne(db := tmp_path / "p.sqlite")
    for zeiten, geraet, funk in ((FUNK, "Funkgerät", True), (GERAET, "Netzteil", False)):
        for x, art in zip(zeiten, ("eingeschaltet", "ausgeschaltet")):
            erfasse(conn, Eingriff(999, x, art, geraet, quelle="import", funkbetrieb=funk))
    conn.close()
    return c, buch, db


def _aufruf(ordner, aufbau, helfer, *weiteres):
    from enams.helfer.__main__ import main
    _, buch, db = aufbau
    return main([helfer, "--day-zips", str(ordner), "--from", str(TAGE[0]), "--to", str(TAGE[1]), "--equipment-log", str(buch),
                 "--intervention-log", str(db), *weiteres])


def _bericht(ordner, aufbau, **weiteres):
    from enams.bericht.kontext import lade
    c, buch, db = aufbau
    return lade(ordner, TAGE, c, geraetebuch=buch, protokoll=db, einsatz=B, **weiteres)


def test_kommandozeile_findet_dasselbe_wie_der_bericht(ordner, aufbau, capsys):
    """Every helper on its own reports exactly its findings of the report: the effect of the device, nothing about the own
    transmissions, nothing before the deployment. Only references to findings of other helpers are missing."""
    from enams.bericht.erzeugen import analysiere
    from enams.helfer import alle
    an = analysiere(_bericht(ordner, aufbau))
    im_bericht = {(f.helfer, f.kategorie, re.sub(r"; Doppelmeldung: .*", "", f.text), str(f.spans)) for f in an.merkmale}
    assert {"EINGRIFF_WIRKUNG", "BREITBAND_EREIGNIS"} <= {f.kategorie for f in an.merkmale}
    einzeln, gruende = set(), {}
    for h in alle():
        assert _aufruf(ordner, aufbau, h, "--deployment", "Bdorf", "--json") == 0
        d = json.loads(capsys.readouterr().out)
        gruende |= d["nicht_geprueft"]
        for f in d["merkmale"]:
            spans = [tuple(dt.datetime.fromisoformat(x) for x in s) for s in f["zeitbereiche"]]
            assert min(spans)[0] >= B["von"] and all(b <= FUNK[0] or a >= FUNK[1] for a, b in spans if b - a < dt.timedelta(hours=6))
            einzeln.add((f["helfer"], f["kategorie"], f["text"], str(spans)))
    assert einzeln == im_bericht and gruende == an.nicht_geprueft


def test_json_nennt_eingaben_und_parameter(ordner, aufbau, capsys):
    assert _aufruf(ordner, aufbau, "eingriffe", "--deployment", "2", "--json") == 0
    aus = capsys.readouterr()
    d = json.loads(aus.out)
    assert all(d["parameter"].values()) and "device_fault_drop_db" in d["parameter"]["findings"]
    assert d["standort"]["name"] == "Bdorf" and not d["standort_ist_default"] and d["messungen_funkbetrieb"] > 0
    assert d["zeitraum_utc"] == [B["von"].isoformat(), t(0, tag=2).isoformat()] and d["bereiche_mhz"] == [[3.5, 3.8], [7.0, 7.2]]
    assert d["ausfall"] == {"wetter": "nicht abgerufen", "gewitter": "nicht abgerufen"}
    assert "Einsatz Bdorf, 4 Eingriffe" in aus.err and "ohne Wetter (nicht abgerufen)" in aus.err


def test_mehrere_einsaetze_brauchen_eine_auswahl(ordner, aufbau, capsys):
    """Different locations: like the report, a helper never evaluates two deployments together."""
    assert _aufruf(ordner, aufbau, "luecken") == 1
    aus = capsys.readouterr()
    assert aus.out == "" and "mehrere Einsätze: Adorf (2026-11-23 bis 2026-11-23), Bdorf (2026-11-23 bis 2026-11-24)" in aus.err
    assert _aufruf(ordner, aufbau, "luecken", "--deployment", "Adorf") == 0
    assert "luecken 0.1.3: 0 Merkmal(e), 1 Tag(e)" in capsys.readouterr().out


def test_netz_und_datenbank_nur_auf_wunsch(ordner, aufbau, capsys, monkeypatch):
    from enams import abruf
    from enams.quellen import gewitter, wetter
    c, aufrufe = aufbau[0], []

    def ausgefallen(name, fehler):
        def abrufen(*a, **kw):
            aufrufe.append(name)
            raise fehler(f"{name} nicht erreichbar")
        return abrufen
    monkeypatch.setitem(c, "weather", {**c["weather"], "enabled": True})
    monkeypatch.setitem(c, "thunderstorm", {**c["thunderstorm"], "enabled": True})
    monkeypatch.setattr(wetter, "abrufen", ausgefallen("Wetter", wetter.WetterFehler))
    monkeypatch.setattr(gewitter, "abrufen", ausgefallen("Gewitter", gewitter.GewitterFehler))
    monkeypatch.setattr(abruf, "gegenprobe", ausgefallen("Datenbank", abruf.AbrufFehler))
    assert _aufruf(ordner, aufbau, "standort", "--deployment", "2") == 0 and aufrufe == []
    assert _aufruf(ordner, aufbau, "standort", "--deployment", "2", "--fetch-weather") == 0 and aufrufe == ["Wetter", "Gewitter"]
    assert "ohne Wetter (Wetter nicht erreichbar)" in capsys.readouterr().err
    assert _aufruf(ordner, aufbau, "zeitversatz", "--deployment", "2", "--check-database") == 1
    assert "Fehler: Gerätedatenbank: Datenbank nicht erreichbar" in capsys.readouterr().err


def test_bereich_auf_der_kommandozeile(ordner, aufbau, monkeypatch):
    """--range replaces the bands; raster then searches these spectra and leaves the day files alone."""
    from enams.helfer import raster
    gesucht = []
    monkeypatch.setattr(raster, "tagestreffer", lambda sp, p, bekannte: gesucht.append((sp.frequenzen_hz[0], sp.frequenzen_hz[-1])) or [])
    monkeypatch.setattr(raster, "_treffer_je_zip", lambda *_: pytest.fail("whole day files searched"))
    assert _aufruf(ordner, aufbau, "raster", "--deployment", "2", "--range", "4.9-5.1") == 0
    assert len(gesucht) == 2 and all(4.9e6 <= lo and hi <= 5.1e6 for lo, hi in gesucht)
    with pytest.raises(SystemExit):
        _aufruf(ordner, aufbau, "raster", "--range", "80 m")


def test_kontext_verweist_auf_die_daten(ordner, aufbau):
    """The shared fields stand in one base class and are handed over as they are; values are copied only to hide measurements."""
    from enams.bericht.kontext import aus_daten
    from enams.modell import Messzeitraum
    k = _bericht(ordner, aufbau)
    d = k.daten
    assert all(getattr(k, f.name) is getattr(d, f.name) for f in fields(Messzeitraum))
    assert d.gesperrt and k.gesperrt == d.gesperrt | d.ausserhalb and k.dcf.traeger.isna().sum() == len(d.gesperrt) > d.dcf.traeger.isna().sum()
    d.gesperrt = set()
    k = aus_daten(d, k.cfg)
    assert k.dcf is d.dcf and k.tageszips is d.zips and k.uebersicht == list(d.uebersicht.values()) and k.standort["name"] == "Bdorf"


def test_kontext_entsteht_nur_an_einer_stelle():
    """Report, command line and scripts must not build a context of their own again."""
    stellen = {p.relative_to(WURZEL).as_posix() for wurzel in ("enams", "docs/skripte") for p in (WURZEL / wurzel).rglob("*.py")
               if "Kontext(" in p.read_text(encoding="utf-8").replace("class Kontext(", "")}
    assert stellen == {"enams/bericht/kontext.py"}
