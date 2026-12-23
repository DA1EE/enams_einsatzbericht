"""Diagramme auf mehrere Prozesse verteilt (Programmversion 0.31.0): gleiche Ergebnisse wie nacheinander."""
import copy, datetime as dt, os
import pytest
from enams.bericht import parallel

BRAUCHT_FORK = pytest.mark.skipif(parallel.anzahl_prozesse(2, 2) < 2, reason="kein fork oder nur ein Prozessorkern")


@BRAUCHT_FORK
def test_reihenfolge_und_eigene_prozesse():
    erg = parallel.ausfuehren([lambda i=i: (i, os.getpid()) for i in range(20)], 2)
    assert [i for i, _ in erg] == list(range(20)) and os.getpid() not in {p for _, p in erg}
    assert parallel._AUFGABEN == []


def test_ein_prozess_rechnet_selbst():
    assert parallel.ausfuehren([os.getpid] * 3, 1) == [os.getpid()] * 3 and parallel.ausfuehren([], 6) == []


def test_anzahl_begrenzt(monkeypatch):
    assert parallel.anzahl_prozesse(10**6, 10**6) <= os.cpu_count()
    assert parallel.anzahl_prozesse(6, 1) == 1 and parallel.anzahl_prozesse(0, 5) == 1
    monkeypatch.setattr(parallel.multiprocessing, "get_all_start_methods", lambda: ["spawn"])      # z. B. Windows
    assert parallel.anzahl_prozesse(6, 79) == 1


@BRAUCHT_FORK
def test_fehler_einer_aufgabe_kommt_an():
    with pytest.raises(ZeroDivisionError):
        parallel.ausfuehren([lambda: 1, lambda: 1 / 0], 2)


@BRAUCHT_FORK
def test_abgebrochener_prozess_dann_nacheinander():
    haupt = os.getpid()
    assert parallel.ausfuehren([lambda i=i: i if os.getpid() == haupt else os._exit(1) for i in range(3)], 2) == [0, 1, 2]


@BRAUCHT_FORK
def test_bericht_mit_gleichen_bildern(tmp_path, cfg):
    """Ganzer Bericht mit einem und mit mehreren Prozessen: dasselbe HTML mit allen eingebetteten Diagrammen."""
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.bericht_id import uuid7
    from test_bericht import _tages_zip
    tag, jetzt = dt.date(2026, 11, 23), dt.datetime(2026, 11, 24, 12, tzinfo=dt.timezone.utc)
    _tages_zip(tmp_path, 999, tag, seed=1)
    kennung, html = uuid7(int(jetzt.timestamp() * 1000)), []
    for n in (1, 4):
        c = copy.deepcopy(cfg)
        c["report"]["diagram_workers"] = n
        e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / str(n), cfg=c, baender=["80 m", "40 m"],
                            rohdaten_zip=False, pdf=False, ki=False, bericht_id=kennung, erzeugt_utc=jetzt))
        html.append([e.dateien[x].read_bytes() for x in ("anhang_html", "html")])
    assert html[0] == html[1] and html[0][0].count(b"data:image/webp") + html[0][1].count(b"data:image/webp") >= 7
