"""Cache of the comb search (Architektur 7i): a stored result only applies to exactly the same input."""
import datetime as dt, zipfile
from types import SimpleNamespace
from enams.helfer import raster
from enams.quellen.csv_dateien import ergaenzung_pfad, zeiten_aus_tageszip

TAG = dt.date(2026, 11, 23)


def _tagesdatei(pfad, *uhrzeiten):
    """Day file or supplement with a single frequency."""
    with zipfile.ZipFile(pfad, "w") as z:
        z.writestr(f"RSFS999_{TAG}_300.csv", f"Hz;{';'.join(uhrzeiten)}\n66000{';10,0' * len(uhrzeiten)}\n")


def test_nachgeholte_ergaenzung_wird_ausgewertet(tmp_path, monkeypatch):
    """The supplement with the last hour of a day may arrive or change after the day has been evaluated."""
    tageszip, gerechnet = tmp_path / f"999_{TAG}.zip", []

    def suche(zips, p, bekannte):                                   # instead of the comb search: one hit per measurement
        gerechnet.extend(zips)
        return [[("unbekannt", [t], {}) for t in zeiten_aus_tageszip(z)] for z in zips]
    monkeypatch.setattr(raster, "_treffer_je_zip", suche)

    def auswertung():                                               # times of all hits, with a new context like every report
        k = SimpleNamespace(cfg={"cache": {"directory": str(tmp_path / "cache")}}, tageszips={TAG: tageszip})
        return [f"{t:%H:%M}" for _, (t,), _ in raster._alle_treffer(k, {}, [])]

    _tagesdatei(tageszip, "22:40", "22:50")
    assert auswertung() == auswertung() == ["22:40", "22:50"] and len(gerechnet) == 1            # second time from the cache
    _tagesdatei(ergaenzung_pfad(tageszip), "23:00")
    assert auswertung() == auswertung() == ["22:40", "22:50", "23:00"] and len(gerechnet) == 2
    _tagesdatei(ergaenzung_pfad(tageszip), "23:00", "23:10")
    assert auswertung() == ["22:40", "22:50", "23:00", "23:10"] and len(gerechnet) == 3
    assert len(list((tmp_path / "cache" / "raster").iterdir())) == 1                             # one entry per day remains
