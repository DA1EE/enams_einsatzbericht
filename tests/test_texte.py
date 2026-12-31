"""Findings (enams/merkmale.py): fixed fields for what several modules decide by, and descriptions apart from the detection
(enams/texte.py, Architektur 7i)."""
import ast
import datetime as dt
import json
import re
import pytest
from enams import merkmale as mm, texte
from enams.texte import Punkt, beschreibung
from conftest import WURZEL

T0 = dt.datetime(2026, 11, 23, tzinfo=dt.timezone.utc)
TAG = dt.timedelta(days=1)


def _merkmal(**felder):
    return mm.Merkmal("x", "info", spans=[(T0, T0 + TAG)], kategorie="TEST", **felder)


# ---------- fixed fields ----------

def test_feste_felder_stehen_im_protokoll_bei_den_kennzahlen():
    """Same names and values as before 0.51.2, so older protocols and the entries of the knowledge database stay readable."""
    f = _merkmal(kennzahlen={"abstand_khz": 20.0}, von_mhz=7.0, bis_mhz=7.2, bereiche=[{"band": "40 m", "von_mhz": 7.0, "bis_mhz": 7.2}],
                 relevant=False, eigenstaendig=False, kaemme=[{"abstand_khz": 20.0}], doppelmeldung_zu=[3], nicht_ausgewertet=[(T0, T0 + TAG)],
                 nicht_erkannt=[(T0, T0 + TAG)])
    alle = f.alle_kennzahlen()
    assert alle == {"abstand_khz": 20.0, "von_mhz": 7.0, "bis_mhz": 7.2, "bereiche": [{"band": "40 m", "von_mhz": 7.0, "bis_mhz": 7.2}],
                    "relevant": False, "eigenstaendig": False, "kaemme": [{"abstand_khz": 20.0}], "doppelmeldung_zu": [3],
                    **dict.fromkeys(("nicht_ausgewertet", "nicht_erkannt"), [["2026-11-23T00:00:00+00:00", "2026-11-24T00:00:00+00:00"]])}
    assert set(mm.FESTE_FELDER) == alle.keys() - {"abstand_khz"}                      # a new field needs a line here
    gelesen = mm.Merkmal.aus_kennzahlen(json.loads(json.dumps(alle)), typ="x", schwere="info", spans=f.spans, kategorie="TEST")
    assert gelesen == f


def test_nur_gesetzte_felder_im_protokoll():
    assert _merkmal(kennzahlen={"hub_db": 6.0}).alle_kennzahlen() == {"hub_db": 6.0}
    assert _merkmal(relevant=True, von_mhz=0.0).alle_kennzahlen() == {"relevant": True, "von_mhz": 0.0}


def test_steuernde_angabe_unter_den_kennzahlen_ist_ein_fehler():
    """There nobody would read it: the finding would count as an interferer without any notice."""
    with pytest.raises(ValueError, match="TEST: bereiche, relevant gehört"):
        _merkmal(kennzahlen={"relevant": False, "hub_db": 6.0, "bereiche": []})


@pytest.mark.parametrize("felder, erwartet", [
    ({}, None), ({"von_mhz": 7.0}, None), ({"von_mhz": 7.0, "bis_mhz": 7.2}, [(7.0, 7.2)]),
    ({"von_mhz": 1.8, "bis_mhz": 7.2, "bereiche": [{"von_mhz": 1.8, "bis_mhz": 2.0}, {"von_mhz": 7.0, "bis_mhz": 7.2}]},
     [(1.8, 2.0), (7.0, 7.2)])])                                                     # single ranges before the whole one
def test_frequenzbereiche_aus_feldern_und_gespeicherten_kennzahlen(felder, erwartet):
    f = _merkmal(**felder)
    assert f.frequenzbereiche() == mm.frequenzbereiche(f.alle_kennzahlen()) == erwartet
    assert f.frequenzbereiche_hz() == (erwartet and [(a * 1e6, b * 1e6) for a, b in erwartet])


# ---------- running text and outline from one list ----------

def test_fliesstext_und_gliederung_aus_denselben_punkten():
    d = beschreibung(Punkt("Pegel steigt um 5 dB", satz="Pegel steigt ab 10:00 UTC um 5 dB"), None, Punkt("an 2 Tagen", satz="(an 2 Tagen)", mit=" "),
                     Punkt("Linien:", ("80 kHz", "", "96 kHz"), ""), Punkt("", satz="nicht relevant"), Punkt("neues Gerät?", mit=" – "))
    assert d == {"text": "Pegel steigt ab 10:00 UTC um 5 dB (an 2 Tagen); nicht relevant – neues Gerät?",
                 "gliederung": [{"text": "Pegel steigt um 5 dB", "unter": []}, {"text": "an 2 Tagen", "unter": []},
                                {"text": "Linien:", "unter": ["80 kHz", "96 kHz"]}, {"text": "neues Gerät?", "unter": []}]}


def _baum(pfad):
    return ast.parse((WURZEL / "enams" / pfad).read_text())


def test_helfer_enthalten_keinen_text_eines_merkmals():
    """A changed sentence must not change a helper: that would raise its version and, for raster, discard the stored comb search."""
    dateien = ["merkmale.py", *(f"helfer/{p.name}" for p in (WURZEL / "enams" / "helfer").glob("[!_]*.py"))]
    genutzt = set()
    for d in dateien:
        for n in ast.walk(_baum(d)):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "Merkmal":
                assert len(n.args) == 2 and not {"text", "gliederung"} & {k.arg for k in n.keywords}, f"{d}:{n.lineno}"
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "texte":
                genutzt.add(n.attr)
    oeffentlich = {n.name for n in _baum("texte.py").body if isinstance(n, ast.FunctionDef) and n.name[0] != "_"}
    assert genutzt <= oeffentlich and oeffentlich - genutzt == {"beschreibung", "nur_satz", "merkmal_nummern", "doppelmeldung"}


def test_feste_felder_nicht_aus_den_kennzahlen_gelesen():
    lesen = re.compile(rf"""(?:kennzahlen|\bkz)(?:\[|\.get\()["'](?:{'|'.join(mm.FESTE_FELDER)})["']""")
    stellen = {p.relative_to(WURZEL / "enams").as_posix() for p in (WURZEL / "enams").rglob("*.py") if lesen.search(p.read_text())}
    assert stellen == {"merkmale.py"}                                                # frequenzbereiche() for stored key figures


# ---------- wording ----------

@pytest.mark.parametrize("von, bis, text", [
    ((23, 10), (23, 12), "23.11. 10:00–12:00 UTC"), ((23, 22), (24, 0), "23.11. 22:00–00:00 UTC"),
    ((23, 22), (24, 2), "23.11. 22:00–24.11. 02:00 UTC")])
def test_zeiten_eines_kamms(von, bis, text):
    span = tuple(dt.datetime(2026, 11, *x, tzinfo=dt.timezone.utc) for x in (von, bis))
    assert texte._kammzeiten([span]) == text
    assert texte._kammzeiten([span] * 4).startswith("4 Zeitbereiche zwischen 23.11.")
