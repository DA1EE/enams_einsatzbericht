"""Prüfansicht der Helfer-Ergebnisse (Architektur 7n): Auswahl, Ausschnitte, Datenstand, Urteile, Seite."""
import datetime as dt, io, json, sqlite3, types, zipfile
import numpy as np
import pytest

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 11, 23, tzinfo=UTC)
H = dt.timedelta(hours=1)
P = {"time_margin_h": 2.0, "min_window_h": 6.0, "max_window_h": 30.0, "edge_window_h": 6.0, "max_windows": 3,
     "freq_margin": 0.5, "min_freq_margin_khz": 20.0, "max_freq_groups": 3, "max_bins": 600, "cached_days": 4}
KATALOG = {"RASTERSTOERER": types.SimpleNamespace(art="stoerer", titel="Raster", farbe="#ccc81a"),
           "GESCHALTETER_BREITBANDSTOERER": types.SimpleNamespace(art="stoerer", titel="Breitband", farbe="#0667b8"),
           "KEINE_MESSDATEN": types.SimpleNamespace(art="datenqualitaet", titel="Lücke", farbe="")}
BIN, PEAK_BIN = 305.17268910445273, 9801.500157978386


def _m(nr, kategorie, spans, helfer="raster", **kz):
    from enams.merkmale import Merkmal
    return Merkmal("x", "warnung", f"Merkmal {nr}", spans, nr=nr, kategorie=kategorie, helfer=helfer,
                   helfer_version="0.3.2", kennzahlen=kz)


# ---------- Zeit- und Frequenzfenster ----------

def test_kurzer_zeitbereich_mit_rand_und_mindestlaenge():
    from enams.pruefansicht import zeitfenster
    assert zeitfenster([(T0 + 10 * H, T0 + 12 * H)], P) == [(T0 + 8 * H, T0 + 14 * H)]           # ± 2 h
    a = T0 + 10 * H
    assert zeitfenster([(a, a + dt.timedelta(minutes=10))], P) == [(a + dt.timedelta(minutes=5) - 3 * H,
                                                                     a + dt.timedelta(minutes=5) + 3 * H)]  # 6 h um die Mitte


def test_langer_zeitbereich_zeigt_beginn_und_ende():
    from enams.pruefansicht import zeitfenster
    a, b = T0, T0 + 72 * H
    assert zeitfenster([(a, b)], P) == [(a - 6 * H, a + 6 * H), (b - 6 * H, b + 6 * H)]


def test_viele_zeitbereiche_gleichmaessig_und_verbunden_nur_bis_hoechstlaenge():
    from enams.pruefansicht import zeitfenster
    spans = [(T0 + 24 * H * i + 18 * H, T0 + 24 * H * i + 20 * H) for i in range(10)]           # zehn Abende
    f = zeitfenster(spans, P)
    assert len(f) == 3 and f[0][0] == spans[0][0] - 2 * H and f[-1][1] == spans[-1][1] + 2 * H
    dicht = [(T0 + 3 * H * i, T0 + 3 * H * i + H) for i in range(40)]                           # Fenster überlappen
    assert all(b - a <= 30 * H for a, b in zeitfenster(dicht, {**P, "max_windows": 100}))


def test_zeitfenster_enden_am_berichtszeitraum():
    from enams.pruefansicht import zeitfenster
    grenzen = (T0, T0 + 24 * H)
    assert zeitfenster([(T0, T0 + H)], P, grenzen) == [(T0, T0 + 3.5 * H)]


def test_frequenzfenster_rand_mindestrand_verbinden_und_begrenzen():
    from enams.pruefansicht import frequenzfenster
    f, ohne = frequenzfenster([(7.0e6, 7.2e6)], P)
    assert (f[0].lo_hz, f[0].hi_hz, f[0].markiert, ohne) == (6.9e6, 7.3e6, [(7.0e6, 7.2e6)], 0)
    f, _ = frequenzfenster([(28.685e6, 28.687e6)], P)                                            # schmal: ± 20 kHz
    assert (round(f[0].lo_hz), round(f[0].hi_hz)) == (28_665_000, 28_707_000)
    f, _ = frequenzfenster([(1.5e6, 31.065e6)], P)                                               # begrenzt
    assert f[0].hi_hz == 31.1e6
    f, _ = frequenzfenster([(7.0e6, 7.1e6), (7.12e6, 7.2e6)], P)                                 # überlappend: eins
    assert len(f) == 1 and len(f[0].markiert) == 2
    f, ohne = frequenzfenster([(x * 1e6, x * 1e6 + 1e5) for x in (2, 4, 6, 8, 10)], P)
    assert len(f) == 3 and ohne == 2


def test_ansicht_je_kategorie():
    from enams.pruefansicht.ansichten import ansicht, zeitparameter
    raster = _m(1, "RASTERSTOERER", [(T0, T0 + H)], abstand_khz=86.035, versatz_khz=-0.63, von_mhz=28.04, bis_mhz=29.69)
    w = ansicht(raster, P)[0][0]
    assert w.marken_hz and all(abs((m + 630) % 86035) < 1e-3 or abs((m + 630) % 86035 - 86035) < 1e-3 for m in w.marken_hz)
    luecke = _m(3, "KEINE_MESSDATEN", [(T0, T0 + H)], helfer="luecken")
    assert ansicht(luecke, P) == ([], 0)
    sprung = _m(4, "PEGELSPRUNG_DAUERHAFT", [(T0, T0 + H)], helfer="sprung")
    assert zeitparameter(sprung, P)["time_margin_h"] == 12.0 and zeitparameter(raster, P) is P


def test_ansicht_der_lf_linien():
    """One window over the lines, one for each band with evidence. Only the lines are highlighted, so that the level curve shows
    them switching; the marks are the multiples of the base frequency or, without one, the lines."""
    from enams.pruefansicht.ansichten import ansicht
    kz = dict(linien=[{"f_khz": 88.76, "ordnung": 4}, {"f_khz": 155.33, "ordnung": 7}],
              bereiche=[{"von_mhz": 0.0888, "bis_mhz": 0.1553}, {"von_mhz": 1.81, "bis_mhz": 2.0}])
    f = _m(2, "OBERWELLEN_TAKTFREQUENZ", [(T0, T0 + H)], helfer="linien", grundfrequenz_khz=22.19, **kz)
    (lf, band), ohne = ansicht(f, P)
    assert ohne == 0 and [round(x / 1e3, 1) for x in (lf.lo_hz, lf.hi_hz)] == [66.0, 188.6]       # Messbereich ab 66 kHz
    assert lf.marken_hz == pytest.approx([22190 * n for n in range(3, 9)]) and "22,190 kHz" in lf.marken_text
    assert [round((a + b) / 2e3, 2) for a, b in lf.markiert] == [88.76, 155.33] and all(b - a < 1e3 for a, b in lf.markiert)
    assert band.markiert == [(1.81e6, 2.0e6)] and band.marken_hz == [] and band.marken_text == ""
    f.kennzahlen["grundfrequenz_khz"] = None
    (lf, band), _ = ansicht(f, P)
    assert (lf.marken_hz, lf.marken_text) == ([88.76e3, 155.33e3], "Linien") and band.marken_hz == []


def test_pegelsprung_an_stufe_und_rueckkehr():
    """Its time range is the whole time with the higher level; to be checked are the changes of the level."""
    from enams.merkmale import anzeigebereiche
    from enams.pruefansicht import zeitfenster
    from enams.pruefansicht.ansichten import zeitparameter
    stufe, zurueck = T0 + 60 * H, T0 + 120 * H
    kz = dict(zeitpunkt=stufe.isoformat(), bis=(zurueck - H / 6).isoformat(), rueckkehr=True)
    f = _m(1, "PEGELSPRUNG_DAUERHAFT", [(T0, stufe), (zurueck, T0 + 168 * H)], helfer="sprung", **kz)
    grenzen = (T0, T0 + 130 * H)
    assert zeitfenster(anzeigebereiche(f), zeitparameter(f, P), grenzen) == [
        (stufe - 12 * H, stufe + 12 * H + H / 6), (zurueck - 12 * H - H / 6, grenzen[1])]
    f.kennzahlen["rueckkehr"] = False
    assert zeitfenster(anzeigebereiche(f), zeitparameter(f, P), grenzen) == [(stufe - 12 * H, stufe + 12 * H + H / 6)]
    raster = _m(2, "RASTERSTOERER", [(T0, T0 + H)])
    assert anzeigebereiche(raster) is raster.spans


# ---------- Protokoll und Auswahl ----------

def _protokoll_json(pfad, merkmale, eingaben=()):
    d = {"programm": "ENAMS-Auswertung 0.16.0", "bericht_id": "01a27e0c-2652-735b-959b-b32cf27da071", "version": 1,
         "station": 332, "zeitraum": ["2026-11-23", "2026-11-23"], "eingaben": list(eingaben),
         "merkmale": [{"nr": f.nr, "kategorie": f.kategorie, "typ": f.typ, "schwere": f.schwere, "text": f.text,
                       "zeitbereiche": [[a.isoformat(), b.isoformat()] for a, b in f.spans], "helfer": f.helfer,
                       "helfer_version": f.helfer_version, "kennzahlen": f.kennzahlen,
                       **({"stoerbild": "A"} if f.kategorie != "KEINE_MESSDATEN" else {})} for f in merkmale],
         "stoerbilder": {"liste": [{"kennung": "A", "farbe": "#0667b8"}]}}
    pfad.write_text(json.dumps(d), encoding="utf-8")
    return pfad


def test_protokoll_mit_grenzen_des_einsatzes(tmp_path):
    """Die Ausschnitte enden dort, wo der Bericht am Tag eines Umzugs endet; ältere Protokolle nennen nur Tage."""
    from enams.pruefansicht import lade_protokoll
    pfad = _protokoll_json(tmp_path / "x_Protokoll.json", [])
    p = lade_protokoll(pfad)
    assert (p.von_utc, p.bis_utc) == (T0, T0 + 24 * H)
    d = json.loads(pfad.read_text(encoding="utf-8"))
    d["zeitraum_utc"] = [(T0 + 11 * H).isoformat(), (T0 + 24 * H).isoformat()]
    pfad.write_text(json.dumps(d), encoding="utf-8")
    p = lade_protokoll(pfad)
    assert (p.von_utc, p.bis_utc) == (T0 + 11 * H, T0 + 24 * H) and p.zeitraum == (T0.date(), T0.date())


def test_protokoll_laden_und_auswahl(tmp_path):
    from enams.pruefansicht import auswaehlen, lade_protokoll
    merkmale = [_m(1, "KEINE_MESSDATEN", [(T0, T0 + H)], helfer="luecken"),
                _m(2, "RASTERSTOERER", [(T0 + H, T0 + 2 * H)], von_mhz=28.0, bis_mhz=29.0),
                _m(3, "GESCHALTETER_BREITBANDSTOERER", [(T0 + 3 * H, T0 + 4 * H)], helfer="aenderung", von_mhz=3.5, bis_mhz=3.8)]
    p = lade_protokoll(_protokoll_json(tmp_path / "x_Protokoll.json", merkmale))
    assert p.station == 332 and p.merkmal(2).spans == merkmale[1].spans and p.stoerbild_farbe["A"] == "#0667b8"
    assert [f.nr for f in auswaehlen(p, KATALOG)] == [2, 3]                                      # nur Störer
    assert [f.nr for f in auswaehlen(p, KATALOG, alle_arten=True)] == [1, 2, 3]
    assert [f.nr for f in auswaehlen(p, KATALOG, helfer=["aenderung"])] == [3]
    assert [f.nr for f in auswaehlen(p, KATALOG, stoerbilder=["a"], kategorien=["rasterstoerer"])] == [2]
    assert [f.nr for f in auswaehlen(p, KATALOG, ausser={2})] == [3]
    assert [f.nr for f in auswaehlen(p, KATALOG, nummern_=[1])] == [1]                           # Nummer: jede Art
    with pytest.raises(ValueError, match="99"):
        auswaehlen(p, KATALOG, nummern_=[99])
    zug = [auswaehlen(p, KATALOG, alle_arten=True, stichprobe=2, seed=7) for _ in range(2)]
    assert zug[0] == zug[1] and len(zug[0]) == 2                                                 # Seed wiederholt
    (tmp_path / "kein.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="kein Berichtsprotokoll"):
        lade_protokoll(tmp_path / "kein.json")


# ---------- Urteile in der Wissensdatenbank ----------

def test_urteil_speichern_wiederfinden_und_aehnliche(tmp_path):
    from enams.wissen import oeffne
    from enams.pruefansicht.urteile import bewertete_nummern, bisherige, urteilen
    conn = oeffne(tmp_path / "wissen.sqlite")
    a = _m(17, "RASTERSTOERER", [(T0, T0 + H), (T0 + 24 * H, T0 + 25 * H)], von_mhz=28.0, bis_mhz=29.0)
    assert bisherige(conn, 332, a)["urteil"] is None
    assert urteilen(conn, 332, "id-1", [a], "rejected", "Bandöffnung") == 2                       # je Zeitbereich
    u = bisherige(conn, 332, a)["urteil"]
    assert (u["bewertung"], u["notiz"], u["helfer"]) == ("verworfen", "Bandöffnung", "raster 0.3.2") and u["bewertet_utc"]
    assert urteilen(conn, 332, "id-1", [a], "confirmed") == 2                                     # neues Urteil ersetzt
    assert bisherige(conn, 332, a)["urteil"]["bewertung"] == "bestaetigt"
    assert bewertete_nummern(conn, 332, [a]) == {17}
    # dieselbe Quelle, von einer neuen Helferversion etwas anders abgegrenzt: ähnlich, nicht genau
    b = _m(3, "RASTERSTOERER", [(T0 + 0.5 * H, T0 + 2 * H)], von_mhz=28.5, bis_mhz=29.5)
    x = bisherige(conn, 332, b)
    assert x["urteil"] is None and len(x["aehnlich"]) == 1 and x["aehnlich"][0]["bewertung"] == "bestaetigt"
    andere_frequenz = _m(4, "RASTERSTOERER", [(T0, T0 + H)], von_mhz=7.0, bis_mhz=7.2)
    assert bisherige(conn, 332, andere_frequenz)["aehnlich"] == []
    assert bisherige(conn, 331, b)["aehnlich"] == []                                              # andere Station
    with pytest.raises(ValueError):
        urteilen(conn, 332, "id-1", [a], "gut")


def test_alte_wissensdatenbank_wird_nachgeruestet(tmp_path):
    from enams.wissen import oeffne
    pfad = tmp_path / "alt.sqlite"
    alt = sqlite3.connect(pfad)
    alt.execute("CREATE TABLE vorkommen (id INTEGER PRIMARY KEY, kategorie TEXT NOT NULL, station INTEGER NOT NULL, "
                "bericht_id TEXT, start_utc TEXT NOT NULL, ende_utc TEXT NOT NULL, schwere TEXT NOT NULL, text TEXT, "
                "bewertung TEXT NOT NULL DEFAULT 'offen', notiz TEXT, erfasst_utc TEXT NOT NULL, "
                "UNIQUE (kategorie, station, start_utc, ende_utc))")
    alt.close()
    spalten = {r[1] for r in oeffne(pfad).execute("PRAGMA table_info(vorkommen)")}
    assert {"bewertet_utc", "abweichungen", "helfer", "helfer_version", "kennzahlen", "frequenz"} <= spalten


def test_wissensdatenbank_ohne_frequenz_im_schluessel_wird_umgebaut(tmp_path):
    """Bis 0.32.0 fehlte die Frequenz im Schlüssel; der Umbau behält Urteile und ergänzt die Frequenz aus den Kennzahlen."""
    from enams.wissen import oeffne
    from enams.pruefansicht.urteile import bisherige, urteilen
    pfad = tmp_path / "alt.sqlite"
    alt = sqlite3.connect(pfad)
    alt.execute("CREATE TABLE vorkommen (id INTEGER PRIMARY KEY, kategorie TEXT NOT NULL, station INTEGER NOT NULL, "
                "bericht_id TEXT, start_utc TEXT NOT NULL, ende_utc TEXT NOT NULL, schwere TEXT NOT NULL, text TEXT, "
                "helfer TEXT, helfer_version TEXT, kennzahlen TEXT, bewertung TEXT NOT NULL DEFAULT 'offen', notiz TEXT, "
                "erfasst_utc TEXT NOT NULL, bewertet_utc TEXT, abweichungen TEXT, "
                "UNIQUE (kategorie, station, start_utc, ende_utc))")
    alt.execute("INSERT INTO vorkommen (kategorie, station, bericht_id, start_utc, ende_utc, schwere, text, helfer, "
                "helfer_version, kennzahlen, bewertung, notiz, erfasst_utc, bewertet_utc, abweichungen) VALUES "
                "('SCHMALBANDIGER_DAUERTRAEGER', 332, 'id-1', '2026-11-23T00:00:00Z', '2026-11-24T00:00:00Z', 'info', "
                "'1859 kHz', 'dauertraeger', '0.3.0', '{\"von_mhz\": 1.8574, \"bis_mhz\": 1.8614}', 'bestaetigt', "
                "'Fernempfang', '2026-12-23T22:30:10Z', '2026-12-23T22:30:10Z', 'falsche_kategorie')")
    alt.commit()
    alt.close()
    conn = oeffne(pfad)
    assert [tuple(r) for r in conn.execute("SELECT frequenz, bewertung, notiz FROM vorkommen")] == \
        [("1.8574-1.8614", "bestaetigt", "Fernempfang")]
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'vorkommen_alt'").fetchone() is None
    tag = [(T0, T0 + 24 * H)]
    alt_merkmal = _m(10, "SCHMALBANDIGER_DAUERTRAEGER", tag, helfer="dauertraeger", von_mhz=1.8574, bis_mhz=1.8614)
    neu_merkmal = _m(13, "SCHMALBANDIGER_DAUERTRAEGER", tag, helfer="dauertraeger", von_mhz=14.3332, bis_mhz=14.3372)
    assert bisherige(conn, 332, neu_merkmal)["urteil"] is None              # bisher: Urteil von 1859 kHz übernommen
    urteilen(conn, 332, "id-1", [neu_merkmal], "confirmed", "örtlich")
    assert bisherige(conn, 332, alt_merkmal)["urteil"]["notiz"] == "Fernempfang"
    assert oeffne(pfad).execute("SELECT COUNT(*) FROM vorkommen").fetchone()[0] == 2   # erneutes Öffnen: kein Umbau


def test_gleiche_zeit_verschiedene_frequenz_getrennt(tmp_path):
    """Mehrere Dauerträger mit denselben Tageszeitbereichen: je Frequenz ein eigenes Vorkommen und Urteil."""
    from enams.wissen import frequenz_schluessel, historie, oeffne
    from enams.pruefansicht.urteile import bewertete_nummern, bisherige, urteilen
    conn = oeffne(tmp_path / "wissen.sqlite")
    tage = [(T0, T0 + 24 * H), (T0 + 24 * H, T0 + 48 * H)]
    fern = _m(10, "SCHMALBANDIGER_DAUERTRAEGER", tage, helfer="dauertraeger", von_mhz=1.8574, bis_mhz=1.8614)
    oertlich = _m(13, "SCHMALBANDIGER_DAUERTRAEGER", tage, helfer="dauertraeger", von_mhz=14.3332, bis_mhz=14.3372)
    offen = _m(14, "SCHMALBANDIGER_DAUERTRAEGER", tage, helfer="dauertraeger", von_mhz=24.9593, bis_mhz=24.9633)
    assert urteilen(conn, 332, "id-1", [fern], "confirmed", "Fernempfang", ["wrong-category"]) == 2
    assert urteilen(conn, 332, "id-1", [oertlich], "confirmed", "örtlich") == 2
    assert conn.execute("SELECT COUNT(*) FROM vorkommen").fetchone()[0] == 4
    assert bisherige(conn, 332, fern)["urteil"]["notiz"] == "Fernempfang"                     # nicht überschrieben
    assert bisherige(conn, 332, oertlich)["urteil"]["abweichungen"] == ""
    assert bisherige(conn, 332, offen)["urteil"] is None
    assert bewertete_nummern(conn, 332, [fern, oertlich, offen]) == {10, 13}
    assert historie(conn, "SCHMALBANDIGER_DAUERTRAEGER", 332)["bestaetigt"] == 4
    assert frequenz_schluessel({}) == "" and frequenz_schluessel(None) == ""
    assert frequenz_schluessel({"bereiche": [{"von_mhz": 7.0, "bis_mhz": 7.2}, {"von_mhz": 3.5, "bis_mhz": 3.8}]}) == \
        "3.5000-3.8000;7.0000-7.2000"


def test_echt_aber_schlecht_abgegrenzt(tmp_path):
    """Störer bestätigt, Zeitbereich zu kurz: Bewertung bleibt bestätigt (Historie), Abweichung getrennt gespeichert."""
    from enams.wissen import historie, oeffne
    from enams.pruefansicht.urteile import bisherige, urteilen
    conn = oeffne(tmp_path / "wissen.sqlite")
    a = _m(10, "RASTERSTOERER", [(T0 + 15 * H, T0 + 16 * H)], von_mhz=28.0, bis_mhz=29.7)
    urteilen(conn, 331, "id-1", [a], "confirmed", "Kamm ab 14:40", ["time-too-short", "freq-too-narrow"])
    u = bisherige(conn, 331, a)["urteil"]
    assert (u["bewertung"], u["abweichungen"]) == ("bestaetigt", "Frequenzbereich zu schmal, Zeitbereich zu kurz")
    assert conn.execute("SELECT abweichungen FROM vorkommen").fetchone()[0] == "frequenz_zu_schmal,zeit_zu_kurz"
    assert historie(conn, "RASTERSTOERER", 331)["bestaetigt"] == 1
    urteilen(conn, 331, "id-1", [a], "confirmed")                                                 # neues Urteil ersetzt
    assert bisherige(conn, 331, a)["urteil"]["abweichungen"] == ""
    with pytest.raises(ValueError, match="nur mit confirmed oder open"):
        urteilen(conn, 331, "id-1", [a], "rejected", "", ["time-too-short"])
    with pytest.raises(ValueError, match="Unbekannte"):
        urteilen(conn, 331, "id-1", [a], "open", "", ["zu-kurz"])


# ---------- Seite aus synthetischen Tagesdateien ----------

def _csv(f, zeiten, werte) -> str:
    puffer = io.StringIO()
    puffer.write(";" + ";".join(zeiten) + "\n")
    for fi, zeile in zip(f, werte):
        puffer.write(f"{fi:.3f}".replace(".", ",") + ";" + ";".join(f"{v:.2f}".replace(".", ",") for v in zeile) + "\n")
    return puffer.getvalue()


def _tages_zip(ordner, tag="2026-11-23"):
    """80 m (3,49–3,81 MHz) mit einem Störer 3,60–3,70 MHz von 12:00 bis 14:00 UTC (+15 dB)."""
    rng = np.random.default_rng(0)
    zeiten = [f"{h:02d}:{m:02d}" for h in range(24) for m in range(0, 60, 10)]
    f = 66222.0 + BIN * np.arange(int((3.49e6 - 66222) / BIN), int((3.81e6 - 66222) / BIN) + 1)
    werte = rng.normal(10, 1.5, (len(f), len(zeiten)))
    werte[(f >= 3.6e6) & (f <= 3.7e6), 72:84] += 15
    fp = 73852.0 + PEAK_BIN * np.arange(int((3.49e6 - 73852) / PEAK_BIN), int((3.81e6 - 73852) / PEAK_BIN) + 1)
    peak = rng.normal(30, 2, (len(fp), len(zeiten)))
    with zipfile.ZipFile(ordner / f"332_{tag}.zip", "w") as z:
        z.writestr(f"RSFS332_{tag}_300.csv", _csv(f, zeiten, werte))
        z.writestr(f"PSFS332_{tag}.csv", _csv(fp, zeiten, peak))


def test_seite_mit_datenstand_und_urteil(tmp_path):
    from enams.bericht_id import sha256
    from enams.pruefansicht.__main__ import main
    ordner = tmp_path / "zips"
    ordner.mkdir()
    _tages_zip(ordner)
    merkmal = _m(1, "GESCHALTETER_BREITBANDSTOERER", [(T0 + 12 * H, T0 + 14 * H)], helfer="aenderung",
                 von_mhz=3.6, bis_mhz=3.7)
    eingaben = [{"datei": "332_2026-11-23.zip", "sha256": sha256(str(ordner / "332_2026-11-23.zip"))}]
    prot = _protokoll_json(tmp_path / "x_v1_Protokoll.json", [merkmal], eingaben)
    wissen = tmp_path / "wissen.sqlite"
    ziel = tmp_path / "pruef.html"
    args = ["--protocol", str(prot), "--knowledge-db", str(wissen)]
    assert main(["show", *args, "--day-zips", str(ordner), "--output", str(ziel), "--quiet"]) == 0
    html = ziel.read_text(encoding="utf-8")
    lauf = json.loads(ziel.with_suffix(".json").read_text(encoding="utf-8"))
    assert "Merkmal 1" in html and html.count("data:image/svg+xml;base64,") == 2                  # Zeitleiste + 1 Bild
    assert [e["status"] for e in lauf["datenstand"]] == ["gleich"]
    assert lauf["merkmale"][0]["zeitfenster_utc"] == [["2026-11-23T10:00:00+00:00", "2026-11-23T16:00:00+00:00"]]
    assert "noch keins" in html

    assert main(["rate", *args, "--finding", "1", "--rating", "rejected", "--issue", "time-too-short"]) == 2
    assert main(["rate", *args, "--finding", "1", "--rating", "open", "--issue", "time-too-long", "--note", "?"]) == 0
    assert main(["show", *args, "--day-zips", str(ordner), "--output", str(ziel), "--quiet"]) == 0
    assert "Zeitbereich zu lang" in ziel.read_text(encoding="utf-8")
    assert main(["rate", *args, "--finding", "1", "--rating", "rejected", "--note", "nur Test"]) == 0
    assert main(["show", *args, "--day-zips", str(ordner), "--output", str(ziel), "--quiet"]) == 0
    assert "verworfen (Fehlalarm)" in ziel.read_text(encoding="utf-8")
    assert main(["show", *args, "--day-zips", str(ordner), "--output", str(ziel), "--unrated", "--quiet"]) == 1

    _tages_zip(ordner, "2026-11-23")                                                              # gleich erzeugt …
    with zipfile.ZipFile(ordner / "332_2026-11-23.zip", "a") as z:                                # … dann verändert
        z.writestr("notiz.txt", "x")
    assert main(["show", *args, "--day-zips", str(ordner), "--output", str(ziel), "--quiet"]) == 0
    assert json.loads(ziel.with_suffix(".json").read_text(encoding="utf-8"))["datenstand"][0]["status"] == "abweichend"
    assert "Messdaten weichen vom Bericht ab" in ziel.read_text(encoding="utf-8")


def test_pegelreihen_zeigen_den_stoerer():
    from enams.pruefansicht import Ausschnitt, Frequenzfenster
    from enams.pruefansicht.diagramm import pegelreihen, verdichten
    f = 3.5e6 + BIN * np.arange(400)
    rms = np.full((f.size, 4), 10.0, np.float32)
    rms[(f >= 3.53e6) & (f <= 3.55e6), 2] += 20
    a = Ausschnitt([T0 + dt.timedelta(minutes=10 * i) for i in range(4)], 10, f, rms, BIN)
    r = pegelreihen(a, Frequenzfenster(f[0], f[-1], [(3.53e6, 3.55e6)]))
    assert r["bereich"][2] - r["bereich"][1] == pytest.approx(20) and r["umgebung"][2] == r["umgebung"][1]
    fv, wv, n = verdichten(f, rms, 100)
    assert n == 4 and fv.size == 100 and wv.shape == (100, 4)
