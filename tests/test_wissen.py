"""Wissensdatenbank: Katalog, Zuordnung zu den Helfern, Vorkommen und Historie."""
import datetime as dt, json
import pandas as pd
import pytest
from conftest import WURZEL, KW48

UTC = dt.timezone.utc


@pytest.fixture(scope="module")
def katalog():
    from enams.wissen import lade_katalog
    return lade_katalog(WURZEL / "wissen" / "kategorien")


def test_katalog_konsistent(katalog):
    from enams.wissen import pruefe_katalog
    assert len(katalog) == 27
    assert pruefe_katalog(katalog) == []
    assert {k.status for k in katalog.values()} == {"umgesetzt", "geplant"}
    assert all(len(k.beschreibung) > 150 for k in katalog.values())   # genug Text für die KI-Interpretation
    stoerer = [k for k in katalog.values() if k.art == "stoerer"]
    assert len({k.farbe for k in stoerer}) == len(stoerer) == 15         # je Störer-Kategorie eine eigene Farbe (7k)


def test_katalog_und_helfer_muessen_zusammenpassen(katalog):
    """Only the helper names its categories; the catalogue must have an entry for each and know which ones are implemented."""
    from dataclasses import replace
    from enams.wissen import pruefe_katalog
    def fehler(schluessel, **erkennung):
        k = katalog[schluessel]
        return pruefe_katalog({**katalog, schluessel: replace(k, erkennung={**k.erkennung, **erkennung})})
    assert fehler("NUTZSIGNAL_FT8", status="umgesetzt") == ["NUTZSIGNAL_FT8: Status umgesetzt, aber kein Helfer prüft sie"]
    assert fehler("RASTERSTOERER", status="geplant") == ["RASTERSTOERER: Status geplant, aber Helfer raster prüft sie"]
    assert fehler("RASTERSTOERER", helfer="raster") == ["RASTERSTOERER: unbekannte Angaben unter erkennung: helfer"]
    kein_text = replace(katalog["RASTERSTOERER"], ursachen=[{"Ethernet": "Router"}])      # YAML without quotes: "- Ethernet: Router"
    assert pruefe_katalog({**katalog, "RASTERSTOERER": kein_text}) == [
        "RASTERSTOERER: ursachen enthält einen Eintrag, der kein Text ist (Anführungszeichen fehlen): {'Ethernet': 'Router'}"]
    ohne = {s: replace(k, abgrenzung=[]) for s, k in katalog.items() if s != "PLATEAU_KANTEN"}
    assert pruefe_katalog(ohne) == ["PLATEAU_KANTEN: Helfer kanten prüft sie, aber der Katalogeintrag fehlt"]


@pytest.mark.testdaten
def test_kw48_mit_kategorien_und_historie(katalog, kw48_dcf_fenster, cfg, tmp_path):
    from enams.dcf77 import kennzahlen
    from enams.erkenner import Kontext, erkenne
    from enams.wissen import oeffne, speichere, historie, bewerte, ki_eintraege
    zeilen = []
    for sp in kw48_dcf_fenster.values():
        k = kennzahlen(sp)
        zeilen += [(z, k["traeger"][j], k["rauschen"][j], k["1.52 kHz"][j], k["9.15 kHz"][j]) for j, z in enumerate(sp.zeiten_utc)]
    ktx = Kontext(cfg=cfg, tage=KW48, raster_min=10, vorhanden={z for sp in kw48_dcf_fenster.values() for z in sp.zeiten_utc},
                  dcf=pd.DataFrame(zeilen, columns=["zeit", "traeger", "rauschen", "l152", "l915"]),
                  standort=cfg["default_location"], standort_ist_default=True)
    f = erkenne(katalog, ktx)
    assert [x.kategorie for x in f] == ["STANDORT_UNBEKANNT", "SYSTEMATISCHE_LUECKE", "KEINE_MESSDATEN",
                                        "GERAETEFEHLER_PEGELEINBRUCH", "KEINE_MESSDATEN"]
    conn = oeffne(tmp_path / "wissen.sqlite")
    assert speichere(conn, 332, "019aeb2c-6f3e-7c1a-9d2b-4e5f60718293", f) == 11   # je Zeitbereich: 1 + 7 + 1 + 1 + 1
    assert speichere(conn, 332, "019aeb2c-6f3e-7c1a-9d2b-4e5f60718293", f) == 0                      # kein Doppel
    h = historie(conn, "KEINE_MESSDATEN", 332)
    assert h["n"] == 2 and h["erstes"] == "2026-11-25T07:50:00Z" and h["stationen"] == 1
    vid = conn.execute("SELECT id FROM vorkommen WHERE kategorie = 'GERAETEFEHLER_PEGELEINBRUCH'").fetchone()[0]
    bewerte(conn, vid, "bestaetigt", "Stecker feucht")
    assert historie(conn, "GERAETEFEHLER_PEGELEINBRUCH")["bestaetigt"] == 1
    assert all(x.helfer and x.helfer_version for x in f)                                    # jedes Merkmal nennt seinen Helfer
    assert conn.execute("SELECT DISTINCT helfer_version FROM vorkommen").fetchall()[0][0] == "0.1.1"
    text = json.dumps(ki_eintraege(katalog, f, conn, 332), ensure_ascii=False)
    assert "Antenne" in text and "historie_station" in text and "019aeb2c" not in text
