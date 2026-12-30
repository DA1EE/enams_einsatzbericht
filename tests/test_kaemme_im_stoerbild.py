"""Combs in interference patterns (architecture 7k, stoerbilder 0.5.0): one pattern only for the same line spacing."""
import pytest
from test_prioritaet import SCHRITT, T0, _bilder, _merkmal, katalog  # noqa: F401 (fixture)

ETHERNET = {"quelle": {"name": "100-Mbit-Ethernet", "linien_passend": 20, "linien": 20}}


def _kamm(nr, abstand, *bereiche, mhz=(28.0, 29.7), **kennzahlen):
    return _merkmal(nr, "RASTERSTOERER", *bereiche, von_mhz=mhz[0], bis_mhz=mhz[1], abstand_khz=abstand, anhebung_db=9.0, **kennzahlen)


# ---------- same source only with the same spacing ----------

@pytest.mark.parametrize("abstand, kennzahlen, verbunden", [
    (20.0, {}, True), (20.59, {}, True), (19.42, {}, True),                        # drift up to 3 % in both directions
    (20.7, {}, False), (40.0, {}, False), (27.3, {}, False),                       # double spacing is another comb as well
    (20.0, {"mhz": (24.89, 24.99)}, False),                                        # as before: the ranges have to match
    (None, {}, False), (20.1, ETHERNET, False)])                                   # the lines of only one comb fit a crystal clock
def test_kaemme_nur_bei_gleichem_abstand_ein_stoerbild(katalog, abstand, kennzahlen, verbunden):  # noqa: F811
    """Two combs at different times. Up to 0.4.0 the range alone decided: combs are wide, almost every one matched every other."""
    sb = _bilder(katalog, [_kamm(1, 20.0, (10, 20)), _kamm(2, abstand, (100, 110), **kennzahlen)], None, 432)
    assert [x.nummern for x in sb] == ([[1, 2]] if verbunden else [[1], [2]])
    assert [w["merkmale"] for x in sb for w in x.wiederkehrend] == ([[1, 2]] if verbunden else [])


def test_dieselbe_bekannte_quelle_und_eigene_toleranz(katalog):  # noqa: F811
    from enams.stoerbilder import bilde
    kaemme = [_kamm(1, 61.06, (10, 20), **ETHERNET), _kamm(2, 60.71, (100, 110), **ETHERNET), _kamm(3, 63.2, (200, 210), **ETHERNET)]
    zeiten = {T0 + i * SCHRITT for i in range(432)}
    assert [x.nummern for x in bilde(kaemme, katalog, zeiten)] == [[1, 2], [3]]
    weit, eng = ({"interference_patterns": {"comb_spacing_tolerance": x}} for x in (0.04, 0.001))
    assert [x.nummern for x in bilde(kaemme, katalog, zeiten, weit)] == [[1, 2, 3]]
    assert [x.nummern for x in bilde(kaemme, katalog, zeiten, eng)] == [[1], [2], [3]]


def test_gleichzeitige_kaemme_bleiben_ein_stoerbild(katalog):  # noqa: F811
    """One device may produce several combs; that they switch together is the stronger evidence."""
    a, b = _kamm(1, 2.647, (10, 20), (160, 170), mhz=(24.89, 24.99)), _kamm(2, 5.87, (10, 20), (160, 170))
    sb, = _bilder(katalog, [a, b], None, 432)
    assert sb.nummern == [1, 2] and sb.gleichzeitig == [[1, 2]] and sb.wiederkehrend == []
