"""Berichtsmodul: Hilfsfunktionen, Bericht aus synthetischen Tagesdateien, Regression mit Testdaten KW 48."""
import datetime as dt, io, json, re, zipfile
import numpy as np
import pytest
from conftest import WURZEL, TESTDATEN, KW48, alles_einschalten

UTC = dt.timezone.utc
BIN = 305.173


def test_zeitraum_text():
    from enams.bericht.erzeugen import zeitraum_text
    assert zeitraum_text(KW48) == ("KW48-2026", "KW 48/2026")
    assert zeitraum_text([dt.date(2026, 11, 30)]) == ("2026-11-30", "30.11.2026")
    assert zeitraum_text(KW48[2:]) == ("2026-11-25-bis-2026-11-29", "25.11.2026–29.11.2026")


def test_kategorie_aus_median():
    from enams.bericht.kennzahlen import kategorie_aus_median
    assert kategorie_aus_median(-2.0) == "rural"
    assert kategorie_aus_median(5.3) == "residential"
    assert kategorie_aus_median(12.0) == "city"
    assert kategorie_aus_median(None) is None


def test_ohne_geheimnisse_leert_zugangsdaten():
    from enams.bericht.erzeugen import ohne_geheimnisse
    cfg = {"database": {"access": {"host": "h", "password": "geheim"}}, "language_model": {"api_key": "sk-1"}}  # Testwerte, geheimnis-pruefung: ignorieren
    out = ohne_geheimnisse(cfg)
    assert out["database"]["access"] == {"host": "h", "password": ""}
    assert out["language_model"]["api_key"] == ""
    assert cfg["database"]["access"]["password"] == "geheim"          # Original unverändert


def test_bild_webp_verlustfrei_und_png():
    from PIL import Image
    from enams.bericht.erzeugen import _bild
    bild = Image.new("RGBA", (40, 20))
    bild.putdata([(x * 6, y * 12, (x * y) % 256, 255 if x % 3 else 128) for y in range(20) for x in range(40)])
    puffer = io.BytesIO()
    bild.save(puffer, format="PNG")
    png = puffer.getvalue()
    import base64
    assert _bild(png, "png") == "data:image/png;base64," + base64.b64encode(png).decode("ascii")   # unverändert
    uri = _bild(png)
    assert uri.startswith("data:image/webp;base64,")
    webp = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
    assert webp.format == "WEBP" and webp.convert("RGBA").tobytes() == bild.tobytes()               # verlustfrei
    with pytest.raises(ValueError, match="Bildformat"):
        _bild(png, "gif")


def test_ausduennen_je_pixelspalte():
    from enams.bericht.diagramme import ausduennen
    x = np.linspace(0.0, 1.0, 10_000)
    y = np.sin(x * 50) + (x > 0.5) * 3.0
    y[4000:4100] = np.nan                                                     # Lücke ohne Messwerte
    y[7777] = 99.0                                                            # schmale Spitze
    xd, yd = ausduennen(x, y, 0.0, 1.0, spalten=500)
    assert xd.size <= 2 * 500 + 10 and np.all(np.diff(xd) > 0)                # je Spalte höchstens Minimum und Maximum, sortiert
    assert 99.0 in yd and np.isnan(yd).any()                                  # Spitze und Lücke bleiben
    spalte = lambda v: np.minimum((v * 500).astype(int), 499)                # noqa: E731
    for s in (0, 123, 499):                                                   # gleiche Ausdehnung je Pixelspalte
        assert np.nanmax(yd[spalte(xd) == s]) == np.nanmax(y[spalte(x) == s])
        assert np.nanmin(yd[spalte(xd) == s]) == np.nanmin(y[spalte(x) == s])
    xk, yk = ausduennen(x[:900], y[:900], 0.0, 1.0, spalten=500)              # wenige Werte: unverändert
    assert xk.size == 900


def test_verdichten_und_auswahl():
    """Übersicht: Median je Block, Bin-Bandbreite bleibt; Auswahl behält nur die Bereiche."""
    import datetime as dt
    import numpy as np
    from enams.modell import Spektren
    from enams.bericht.daten import verdichten, auswahl
    f = 66e3 + BIN * np.arange(1000)
    w = np.zeros((1000, 2)); w[5, :] = 80                                     # ein Träger im ersten Block
    sp = Spektren(999, "RMS", f, [dt.datetime(2026, 11, 23, 0, 0, tzinfo=dt.timezone.utc)] * 2, w, BIN, "test")
    v = verdichten(sp, 30e3)
    assert v.werte_dbuvm.shape == (10, 2) and v.bin_breite_hz == BIN and float(v.werte_dbuvm.max()) == 0.0
    assert v.frequenzen_hz[0] == pytest.approx(f[:98].mean())
    a = auswahl(sp, [(70e3, 75e3), (200e3, 210e3)])
    assert a.frequenzen_hz.min() >= 70e3 and a.frequenzen_hz.max() <= 210e3 and not ((a.frequenzen_hz > 75e3) & (a.frequenzen_hz < 200e3)).any()


def test_frequenzbereiche_einzelner_baender():
    """Geschalteter Breitbandstörer in 160 m und 80 m betrifft nicht das 120-m-Band dazwischen."""
    from enams.bericht.diagramme import betrifft
    from enams.merkmale import Merkmal
    f = Merkmal("Geschalteter Breitbandstörer", "warnung", von_mhz=1.81, bis_mhz=3.8,
                bereiche=[{"von_mhz": 1.81, "bis_mhz": 2.0}, {"von_mhz": 3.5, "bis_mhz": 3.8}])
    assert f.frequenzbereiche_hz() == [(1.81e6, 2.0e6), (3.5e6, 3.8e6)]
    assert betrifft(f, 3.5e6, 3.8e6) and not betrifft(f, 2.3e6, 2.5e6)


def test_glossar_vollstaendig_und_sortiert(tmp_path):
    from enams.bericht.glossar import lade, anker
    g = lade()
    begriffe = [e["begriff"] for e in g]
    assert len(begriffe) == len(set(begriffe)) >= 20
    assert begriffe.index("Analyse-Helfer") == 0 and begriffe.index("dB über Rural") < begriffe.index("DCF77")
    assert begriffe.index("Störer") < begriffe.index("Tag und Nacht")              # ö wie o einsortiert
    merkmal = next(e for e in g if e["begriff"] == "Merkmal")
    assert merkmal["anker"] == "begriff-merkmal" and "Merkmale" in merkmal["formen"]
    assert anker("dB über Rural") == "begriff-db-ueber-rural"
    kaputt = tmp_path / "g.yaml"
    for text in ("- begriff: X\n  erklaerung: ''\n", "- begriff: X\n  erklaerung: Y\n  formen: Z\n",
                 "- begriff: X\n  erklaerung: Y\n  sonstiges: Z\n"):
        kaputt.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="begriff und erklaerung"):
            lade(kaputt)


GLOSSAR = [{"begriff": "Merkmal", "erklaerung": 'Ergebnis "einer" Prüfung & mehr', "formen": ["Merkmal", "Merkmale"],
            "anker": "begriff-merkmal"},
           {"begriff": "dB über Rural", "erklaerung": "Abstand zu Rural", "formen": ["dB über Rural"],
            "anker": "begriff-db-ueber-rural"}]


def test_glossar_verlinkt_erstes_vorkommen_je_abschnitt():
    from enams.bericht.glossar import verlinken
    html = ("<html><head><title>Merkmal</title></head><body>"
            "<section><h1>Merkmale</h1><p>Zwei Merkmale, 3 dB über Rural.</p><p>Noch ein Merkmal.</p></section>"
            "<section><p>Merkmal 4 &amp; Merkmalsliste</p></section></body></html>")
    out = verlinken(html, GLOSSAR)
    link = '<a class="begriff" href="#begriff-merkmal" data-erklaerung="Ergebnis &quot;einer&quot; Prüfung &amp; mehr">'
    assert out.count(link) == 2                                                     # einmal je Abschnitt
    assert "<h1>Merkmale</h1>" in out and "<title>Merkmal</title>" in out          # Überschriften und Kopf bleiben
    assert f"Zwei {link}Merkmale</a>, 3 <a class=\"begriff\" href=\"#begriff-db-ueber-rural\"" in out
    assert "<p>Noch ein Merkmal.</p>" in out and "&amp; Merkmalsliste" in out      # nur ganze Wörter, Entitäten bleiben


def test_glossar_nicht_in_links_tabellenkoepfen_dateinamen_und_glossar():
    from enams.bericht.glossar import verlinken
    html = ('<body><section><table><tr><th>Merkmal</th></tr><tr><td><span class="klein mono">Merkmal.zip</span></td></tr></table>'
            '<p><a href="#x">Merkmal</a> <img alt="Merkmal"> Merkmal</p></section>'
            '<section id="glossar"><dl><dt id="begriff-merkmal">Merkmal</dt><dd>Merkmal ist …</dd></dl></section></body>')
    out = verlinken(html, GLOSSAR)
    assert out.count('class="begriff"') == 1 and '<img alt="Merkmal"> <a class="begriff"' in out
    assert out.split('id="glossar"')[1] == html.split('id="glossar"')[1]


def test_marker_nur_bei_passendem_frequenzbereich():
    from enams.bericht.diagramme import betrifft
    from enams.merkmale import Merkmal
    raster_mw = Merkmal("Rasterstörer", "warnung", von_mhz=0.46, bis_mhz=1.7)
    luecke = Merkmal("Datenlücke", "warnung", "")
    assert not betrifft(raster_mw, 3.5e6, 3.8e6)
    assert betrifft(raster_mw, 1.0e6, 2.0e6)
    assert betrifft(luecke, 3.5e6, 3.8e6)


def test_eingriff_zeilen_ortszeit_und_umkehrtest(cfg):
    """Each operation with its own change, in the frequency range with most of the blocks and in the bands; the other results in words."""
    from enams.bericht.erzeugen import _eingriff_zeilen, _ortszeit
    from enams.helfer.eingriffe import Umkehr
    from enams.merkmale import Merkmal
    from enams.protokoll import Eingriff

    def e(stunden, art, geraet, buchstabe, **kw):
        return Eingriff(332, dt.datetime(2026, 12, 6, 14, 7, tzinfo=UTC) + dt.timedelta(hours=stunden), art, geraet, buchstabe=buchstabe, **kw)

    def bereich(von, bis, bloecke, *db):
        return {"von_mhz": von, "bis_mhz": bis, "bloecke": bloecke, "differenz_db": list(db)}
    a1 = e(0, "eingeschaltet", "Powerstation", "a₁", notiz="Ecoflow angesteckt", person="DA1EE")
    a2 = e(2, "ausgeschaltet", "Powerstation", "a₂")
    b, c1, c2 = e(3, "ausgeschaltet", "Lampe", "b"), e(4, "ausgeschaltet", "Drucker", "c₁"), e(5, "eingeschaltet", "Drucker", "c₂")
    d = e(6, "umgesteckt", "Router", "d", ende_utc=dt.datetime(2026, 12, 6, 21, tzinfo=UTC))
    funk = e(8, "eingeschaltet", "Sender", "e", funkbetrieb=True)
    ergebnisse = [
        Umkehr(a1, a2, "", 40, [3, 5, 0], [bereich(0.8, 0.86, 2, 9.0, -9.0), bereich(1.2, 2.34, 38, 16.4, -7.6)],
               [{"band": "160 m", "differenz_db": [12.0, -6.5]}], 30.0),
        Umkehr(b, b, "kein Gegenvorgang am selben Tag"), Umkehr(c1, c2, "", 3, [4, 0, 1]),
        Umkehr(d, d, "", 20, [0, 0, 0], [bereich(7.0, 7.6, 20, -4.0, 5.0)], [], 30.0)]
    merkmale = [Merkmal("Wirkung", "info", nr=nr, kategorie="EINGRIFF_WIRKUNG", kennzahlen={"eingriff": x}) for nr, x in ((54, "a₁"), (55, "d"))]
    z = {r["buchstabe"]: r for r in _eingriff_zeilen([a1, a2, b, c1, c2, d, funk], merkmale, ergebnisse, cfg)}
    assert z["a₁"]["beginn_ort"] == "15:07 MEZ" and z["a₁"]["notiz"] == "Ecoflow angesteckt" and "person" not in z["a₁"]
    assert {x: (r["umkehrtest"], r.get("nr"), r.get("gegenvorgang"), [(w["bereich"], w["differenz_db"]) for w in r["wirkung"]])
            for x, r in z.items()} == {
        "a₁": ("nachgewiesen", 54, "a₂", [("1,2–2,34 MHz", 16.4), ("160 m", 12.0)]),
        "a₂": ("nachgewiesen", 54, "a₁", [("1,2–2,34 MHz", -7.6), ("160 m", -6.5)]),
        "b": ("nicht prüfbar (kein Gegenvorgang am selben Tag)", None, None, []), "c₁": ("keine Umkehr nachweisbar", None, None, []),
        "c₂": ("keine Umkehr nachweisbar", None, None, []), "d": ("nachgewiesen", 55, "", [("7–7,6 MHz", -4.0)]),
        "e": ("nicht bewertet (Funkbetrieb)", None, None, [])}
    assert _ortszeit(dt.datetime(2026, 7, 1, 23, 30, tzinfo=UTC), "Europe/Berlin") == "02.07. 01:30 MESZ"


def test_ungueltige_messungen_nur_schwere_fehler():
    from enams.bericht.kennzahlen import ungueltige_messungen
    from enams.merkmale import Merkmal
    t0 = dt.datetime(2026, 11, 27, 7, 0, tzinfo=UTC)
    vorhanden = {t0 + dt.timedelta(minutes=10 * i) for i in range(6)}
    f = [Merkmal("Gerätefehler", "fehler", "", [(t0 + dt.timedelta(minutes=10), t0 + dt.timedelta(minutes=40))], nr=1),
         Merkmal("Datenlücke", "warnung", "", [(t0, t0 + dt.timedelta(hours=1))], nr=2)]
    alle, gruende = ungueltige_messungen(f, vorhanden)
    assert len(alle) == 3
    assert gruende == [{"grund": "Gerätefehler", "merkmale": [1], "messungen": 3,
                        "zeitbereiche": [(t0 + dt.timedelta(minutes=10), t0 + dt.timedelta(minutes=40))]}]


# ---------- synthetische Tagesdateien ----------

def _tages_zip(ordner, station, tag, fehlend_ab=None, seed=0):
    """RSFS-Datei im Geräteformat: DCF77-Fenster und 80-m-Band, 10-Minuten-Raster, Semikolon, Dezimalkomma."""
    rng = np.random.default_rng(seed)
    f = np.concatenate([66222.0 + BIN * np.arange(int((70e3 - 66222) / BIN), int((85e3 - 66222) / BIN) + 1),
                        66222.0 + BIN * np.arange(int((3.49e6 - 66222) / BIN), int((3.81e6 - 66222) / BIN) + 1)])
    zeiten = [f"{h:02d}:{m:02d}" for h in range(24) for m in range(0, 60, 10)]
    if fehlend_ab is not None:
        zeiten = zeiten[:fehlend_ab]
    werte = rng.normal(10, 1.5, (len(f), len(zeiten)))
    werte[np.argmin(np.abs(f - 77.5e3))] = 60.0                               # DCF77-Träger
    puffer = io.StringIO()
    puffer.write(";" + ";".join(zeiten) + "\n")
    for fi, zeile in zip(f, werte):
        puffer.write(f"{fi:.3f}".replace(".", ",") + ";" + ";".join(f"{v:.2f}".replace(".", ",") for v in zeile) + "\n")
    with zipfile.ZipFile(ordner / f"{station}_{tag}.zip", "w") as z:
        z.writestr(f"RSFS{station}_{tag}_300.csv", puffer.getvalue())
        z.writestr(f"PSFS{station}_{tag}.csv", ";00:00\n")


@pytest.fixture(scope="module")
def synthetischer_bericht(tmp_path_factory):
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    ordner = tmp_path_factory.mktemp("tageszips")
    tage = [dt.date(2026, 11, 23), dt.date(2026, 11, 24)]
    _tages_zip(ordner, 999, tage[0], seed=1)
    _tages_zip(ordner, 999, tage[1], fehlend_ab=138, seed=2)                 # 23:00–24:00 fehlt
    cfg = alles_einschalten(lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False))
    cfg["database"]["access"]["password"] = "darf-nicht-ins-zip"
    cfg["language_model"]["enabled"] = False                                     # nie ein Sprachmodell im Internet
    ausgabe = tmp_path_factory.mktemp("berichte")
    from test_wetter import brightsky_antwort                                # gespeicherte Antwort statt Internet
    wetter = ordner / "brightsky.json"
    wetter.write_bytes(brightsky_antwort(tage[0], 2))
    from enams.geraetedaten import zusammenfassen                            # wie mit --from-database
    zeilen = [{"messzeit_utc": dt.datetime(2026, 11, 23, h, tzinfo=UTC), "R_VERS": "2023-08-06", "P_VERS": "2025-01-08",
               "Temp_Outside": 17.0 + h / 10, "Humidity": 22.0, "Air_Pressure": 986.0, "V_Antenna": 13.70, "CPU_Temp": 43.0}
              for h in range(3)]
    geraet = zusammenfassen(zeilen, {"vorhanden": True, "datum": dt.datetime(2026, 7, 6, 11, 40)})
    a = Auftrag(tageszips=ordner, von=tage[0], bis=tage[1], ausgabe=ausgabe, cfg=cfg, baender=["80 m"],
                formular={"titel": "Testbericht <Prüfung>", "durchfuehrung": "DL0TST"}, rohdaten_zip=True, pdf=False,
                erzeugt_utc=dt.datetime(2026, 12, 4, 10, 0, tzinfo=UTC), wetter_datei=wetter, geraetedaten=geraet)
    return erzeuge(a)



def test_wetterdaten_als_eigene_datei_beim_bericht(synthetischer_bericht, tmp_path):
    """Die unveränderte Antwort des Wetterdienstes liegt jedem Bericht bei: Prüfsumme wie im Protokoll, in der
    Prüfsummendatei, im Bericht genannt und als --weather-file wiederverwendbar."""
    import hashlib
    from enams.quellen.wetter import lade_datei
    e = synthetischer_bericht
    datei = e.dateien["wetter"]
    assert datei.name.endswith(f"_v{e.version}_Wetter-brightsky.json") and datei.name.startswith("2026-12-04_10-00_ENAMS-999_")
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["wetter"]["berichtsdatei"] == datei.name
    assert hashlib.sha256(datei.read_bytes()).hexdigest() == protokoll["wetter"]["sha256"]
    assert f"  {datei.name}\n" in e.dateien["pruefsummen"].read_text(encoding="utf-8")
    text = re.sub(r"<[^>]+>", "", e.dateien["html"].read_text(encoding="utf-8"))           # ohne Glossar-Links
    assert f"als eigene Datei bei ({datei.name}, außerdem im Rohdaten-ZIP;" in text
    w = lade_datei(datei, dt.date(2026, 11, 23), dt.date(2026, 11, 24))
    assert w.sha256 == protokoll["wetter"]["sha256"] and w.stunden


def test_unvollstaendige_tage_in_executive_summary(synthetischer_bericht):
    """Am 24.11. fehlen 23:00–24:00 UTC (138 von 144 Messungen): Hinweis in der Executive Summary, Vermerk in der
    Datenabdeckung und in Anhang C, Eintrag im Protokoll; der 23.11. ist vollständig."""
    e = synthetischer_bericht
    tage = e.kennzahlen.unvollstaendige_tage
    assert [(t["tag"], t["messungen"], t["erwartet"], t["laufend"]) for t in tage] == [(dt.date(2026, 11, 24), 138, 144, False)]
    roh = e.dateien["html"].read_text(encoding="utf-8").replace("\u202f", " ")         # schmales Leerzeichen vor %
    html = re.sub(r"<[^>]+>", "", roh)
    summary = re.sub(r"<[^>]+>", "", roh.split("<h1>Executive Summary</h1>", 1)[1].split("<h3>Störbilder</h3>", 1)[0])
    assert "1 Tag unvollständig" in summary and "Unvollständige Tage: 1 von 2" in summary
    assert "An diesen Tagen liegen zusammen 138 von 144 Messungen im 10-min-Raster vor (95,8 %); die Werte je Tag stehen in Anhang C." in summary
    assert "24.11. 95" not in summary                                         # keine Aufstellung je Tag
    assert "lief bei der Erstellung noch" not in summary
    anhang = re.sub(r"<[^>]+>", "", e.dateien["anhang_html"].read_text(encoding="utf-8").replace("\u202f", " "))   # Anhang C
    assert "Tages-Wasserfall 24.11.2026. Unvollständig: 138 von 144 Messungen (95,8 %)." in anhang
    assert "Tages-Wasserfall 23.11.2026. Unvollständig" not in anhang
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert [t["tag"] for t in protokoll["kennzahlen"]["unvollstaendige_tage"]] == ["2026-11-24"]


def test_unvollstaendige_tage_laufend_und_schwelle():
    """Ein Tag, der bei der Erstellung noch lief, ist gekennzeichnet; report.complete_day_min_coverage < 1 lässt
    kleine Lücken zu."""
    from types import SimpleNamespace
    from enams.bericht.kennzahlen import unvollstaendige_tage
    tage = [dt.date(2026, 11, 14) + dt.timedelta(days=i) for i in range(5)]
    start = lambda tag: dt.datetime.combine(tag, dt.time(), UTC)                 # noqa: E731
    vorhanden = set()
    for i, tag in enumerate(tage):
        n = {0: 53, 1: 138, 2: 138, 3: 138, 4: 60}[i]                             # 37 %, 3 × 95 %, laufend
        vorhanden |= {start(tag) + dt.timedelta(minutes=10 * k) for k in range(n)}
    d = SimpleNamespace(tage=tage, vorhanden=vorhanden, raster_min=10)
    erzeugt = start(tage[4]) + dt.timedelta(hours=10, minutes=5)
    u = unvollstaendige_tage(d, 1.0, erzeugt)
    assert [t["laufend"] for t in u] == [False, False, False, False, True]
    assert [t["messungen"] for t in u] == [53, 138, 138, 138, 60]
    assert [t["tag"] for t in unvollstaendige_tage(d, 0.9, erzeugt)] == [tage[0], tage[4]]
    leer = SimpleNamespace(tage=[tage[0]], vorhanden=set(), raster_min=10)
    assert [(t["messungen"], t["erste"]) for t in unvollstaendige_tage(leer, 1.0)] == [(0, None)]

@pytest.mark.parametrize("bildformat, svg_im_pdf", [("webp", True), ("png", False)])
def test_pdf_mit_wochen_spektren_als_svg(tmp_path, monkeypatch, bildformat, svg_im_pdf):
    """webp: HTML-Datei mit WebP, das PDF bekommt die Wochen-Spektren als SVG (Vektoren); png: beide wie bis 0.13.0.
    Die Wochen-Spektren stehen im Anhang-Dokument; es wird vor dem Bericht gesetzt."""
    weasyprint = pytest.importorskip("weasyprint")
    from pathlib import Path
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    tag = dt.date(2026, 11, 23)
    _tages_zip(tmp_path, 999, tag, seed=3)
    cfg = alles_einschalten(lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False))
    cfg["language_model"]["enabled"] = False
    from test_wetter import brightsky_antwort
    wetter = tmp_path / "brightsky.json"
    wetter.write_bytes(brightsky_antwort(tag, 1))
    fuer_pdf = []

    class HTMLAttrappe:                                                       # PDF nicht rendern, nur den Inhalt prüfen
        def __init__(self, string, base_url=None):
            fuer_pdf.append(string)

        def write_pdf(self, ziel):
            Path(ziel).write_bytes(b"%PDF-")
    monkeypatch.setattr(weasyprint, "HTML", HTMLAttrappe)
    from enams.bericht import erzeugen
    monkeypatch.setattr(erzeugen, "summary_seiten", lambda html: 1)          # Executive Summary passt (ohne Satz)
    e = erzeuge(Auftrag(tageszips=tmp_path, von=tag, bis=tag, ausgabe=tmp_path / "aus", cfg=cfg, baender=["80 m"],
                        rohdaten_zip=False, wetter_datei=wetter, bildformat=bildformat))
    html = e.dateien["anhang_html"].read_text(encoding="utf-8")
    spektren = lambda text: text.split('alt="Wochen-Spektren ')[0].rsplit("<img", 1)[1]   # noqa: E731
    assert spektren(html).startswith(f' src="data:image/{bildformat};base64,')
    assert len(fuer_pdf) == 2 and "Anhang zum Einsatzbericht" in fuer_pdf[0] and 'alt="Wochen-Spektren ' not in fuer_pdf[1]
    assert spektren(fuer_pdf[0]).startswith(' src="data:image/svg+xml;base64,' if svg_im_pdf else ' src="data:image/png;base64,')
    teile = lambda text: text.split('alt="Wochen-Spektren ')[1]              # noqa: E731
    pdf_namen = lambda text: text.replace(e.dateien["pdf"].name, e.dateien["html"].name)   # noqa: E731
    assert pdf_namen(teile(fuer_pdf[0])) == teile(html)                       # sonst gleicher Anhang (Links aufs PDF)
    assert f'href="{e.dateien["anhang_pdf"].name}#merkmalsverzeichnis"' in fuer_pdf[1]   # PDF verweist auf PDF


def test_bericht_mit_geraetebuch(tmp_path, ohne_diagramme):
    """Export der App als Gerätebuch: Standort, Umfeld mit allen sechs Angaben, Einordnung, Protokoll;
    ein Gerätebuch einer anderen Station bricht ab, eines ohne Station (keine Geräteangaben) wird geduldet."""
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.konfig import lade
    from test_geraetebuch import logbook
    from test_wetter import brightsky_antwort
    tage = [dt.date(2026, 11, 30), dt.date(2026, 12, 1)]
    for i, tag in enumerate(tage):
        _tages_zip(tmp_path, 999, tag, seed=4 + i)
    buch = logbook(station=999)
    buch["device"]["enams_id"] = 999
    (tmp_path / "enams-logbook_999.json").write_text(json.dumps(buch), encoding="utf-8")
    wetter = tmp_path / "brightsky.json"
    wetter.write_bytes(brightsky_antwort(tage[0], 2))
    cfg = alles_einschalten(lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False))
    cfg["language_model"]["enabled"] = False
    auftrag = lambda gb: Auftrag(tageszips=tmp_path, von=tage[0], bis=tage[1], ausgabe=tmp_path / "aus", cfg=cfg,  # noqa: E731
                                 baender=["80 m"], geraetebuch=gb, rohdaten_zip=False, pdf=False, wetter_datei=wetter)
    e = erzeuge(auftrag(tmp_path / "enams-logbook_999.json"))
    html = re.sub(r' data-erklaerung="[^"]*"', "", e.dateien["html"].read_text(encoding="utf-8"))
    assert "Musterstadt (50,0° N, 10,0° O)" in html and "STANDORT_UNBEKANNT" not in {f.kategorie for f in e.merkmale}
    assert "Musterstation" in html and "16.11.2026 bis laufend, Musterstadt" in html
    assert ("Einordnung: Wohngebiet (residential); Solaranlage: ja; Wallbox: nein; Wärmepumpe: unbekannt; "
            "Batteriespeicher: nein; Powerline-Adapter (dLAN): nein") in re.sub(r"<[^>]+>", "", html)   # ohne Glossar-Link
    assert "Export der App 0.3.0, Stand 2026-12-08T10:00Z" in html
    assert e.kennzahlen.einordnung_geraetebuch == "residential"
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["geraetebuch"]["format"] == "enams-logbook/1" and protokoll["geraetebuch"]["station"] == 999
    assert protokoll["umfeld"] == {"classification": "residential", "solar_plant": "yes", "wallbox": "no",
                                   "heat_pump": None, "battery_storage": "no", "powerline": "no"}
    (tmp_path / "fremd.json").write_text(json.dumps(logbook()), encoding="utf-8")           # Station 100
    with pytest.raises(ValueError, match="Gerätebuch gehört zu Station 100, Messdaten zu 999"):
        erzeuge(auftrag(tmp_path / "fremd.json"))
    (tmp_path / "ohne.json").write_text(json.dumps(logbook(station=None, device=None)), encoding="utf-8")
    e = erzeuge(auftrag(tmp_path / "ohne.json"))
    assert "Musterstadt (50,0° N, 10,0° O)" in e.dateien["html"].read_text(encoding="utf-8")


def test_bericht_dateien_und_namen(synthetischer_bericht):
    e = synthetischer_bericht
    assert set(e.dateien) == {"html", "anhang_html", "protokoll", "rohdaten", "wetter", "pruefsummen"}   # ohne PDF
    for art, pfad in e.dateien.items():
        assert pfad.exists()
        assert pfad.name.startswith("2026-12-04_10-00_ENAMS-999_2026-11-23-bis-2026-11-24_v1_")
    assert str(e.bericht_id)[14] == "7"                                       # UUID Version 7
    namen = {z.split("  ")[1].strip() for z in e.dateien["pruefsummen"].read_text().splitlines()}
    assert namen == {e.dateien[a].name for a in ("html", "anhang_html", "protokoll", "rohdaten", "wetter")}


def test_bericht_inhalt(synthetischer_bericht):
    html = synthetischer_bericht.dateien["html"].read_text(encoding="utf-8")
    anhang = synthetischer_bericht.dateien["anhang_html"].read_text(encoding="utf-8")   # Anhänge A–E, eigenes Dokument
    assert anhang.count('alt="Tages-Wasserfall ') == anhang.count('alt="Bänder am ') == 2  # je Tag beide Diagramme
    assert 'id="tages-wasserfaelle"' not in html and 'id="glossar"' not in html and 'alt="Wochen-Spektren ' not in html
    for abschnitt in range(1, 9):
        assert f'id="abschnitt-{abschnitt}"' in html
    assert "Testbericht &lt;Prüfung&gt;" in html                              # Formularangaben werden maskiert
    assert "Verantwortliche Person" not in html                                # keine verantwortliche Person im Bericht
    assert '<div class="kopfzeile">' in html and "@top-left { content: element(kopfzeile); }" in html   # Kopfzeile ab Seite 2
    if (WURZEL / "vorlagen" / "DARC_Logo.svg").exists():                      # Logo nicht im Repository (.gitignore)
        assert html.count('src="data:image/svg+xml;base64,') == 2              # Titelseite und Kopfzeile
    abweichung = html.split('id="abweichung"')[1].split('id="legende"')[0]     # two days: no usual level
    assert "Nicht bestimmbar" in abweichung and "an mindestens 5 Tagen" in abweichung and "<table" not in abweichung
    assert "Interpretation nicht verfügbar" in html
    assert "Wetter am Einsatzort" in html and "Bayreuth (3,4 km)" in html and "Abschätzung, nicht am Messort gemessen" in html
    assert "Ob es in der Umgebung Gewitter gab, konnte nicht automatisch geprüft werden." in html   # im Test kein Abruf
    assert "Standort unbekannt – Ersatzstandort Baunatal" in html
    assert 'data-herkunft="ki"' not in html.split("<body>")[1].replace('[data-herkunft="ki"]', "")
    assert html.count("data:image/webp;base64,") == 2                         # DCF77 + Wochenvergleich
    assert anhang.count("data:image/webp;base64,") == 5                       # Wochen-Spektren (D) + 2 Tage × 2 (C)
    assert "data:image/png;base64," not in html + anhang                      # Standard: WebP verlustfrei (--image-format)
    protokoll = json.loads(synthetischer_bericht.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["bildformat"] == "webp"
    from enams import GRUNDLAGEN_VERSION                         # shared base of all helpers, named in section 5 and in the log
    assert protokoll["grundlagen"] == GRUNDLAGEN_VERSION
    assert f"<tr><td>Grundlagen der Auswertung</td><td>{GRUNDLAGEN_VERSION}</td>" in html
    assert 'id="tages-wasserfaelle"' in anhang
    bericht_name, anhang_name = (synthetischer_bericht.dateien[a].name for a in ("html", "anhang_html"))
    glossar = anhang.split('id="glossar"')[1]                                # Anhang E am Ende, im Inhaltsverzeichnis verlinkt
    assert 'href="#glossar"' in anhang and '<dt id="begriff-db-ueber-rural">dB über Rural</dt>' in glossar
    assert f'href="{anhang_name}#glossar"' in html                             # Bericht verweist relativ auf das Anhang-Dokument
    assert f'class="begriff" href="{anhang_name}#begriff-merkmal"' in html and 'class="begriff" href="#begriff-merkmal"' in anhang
    assert 'class="begriff"' not in glossar
    assert f'href="{anhang_name}#merkmalsverzeichnis"' in html and f'href="{anhang_name}#spektren-1"' in html
    assert f'href="{bericht_name}#band-1"' in anhang and f'<a href="{bericht_name}">{bericht_name}</a>' in anhang
    archiv = html.split("<h2>Archivierung</h2>")[1]                          # Abschnitt 8: Anhang mit Prüfsumme
    sha = next(z.split()[0] for z in synthetischer_bericht.dateien["pruefsummen"].read_text().splitlines() if anhang_name in z)
    assert f'<a href="{anhang_name}">{anhang_name}</a><br>SHA-256 {sha}' in archiv and "Anhang A–E (PDF)" not in archiv
    assert "Kleinbuchstaben (a, b, c …)" in html                                  # Kennzeichnung der Eingriffe (6.2)
    assert '<td class="aenderung" data-herkunft="formular">Ersterstellung</td>' in html  # Änderungshistorie (8)
    teil51 = html.split('id="merkmale"')[1].split('id="verworfen"')[0]       # 7.1 ohne Störer, Anhang B vollständig
    anhang_b = anhang.split('id="merkmalsverzeichnis"')[1]
    assert "Standort unbekannt" in teil51 and "Standort unbekannt" in anhang_b
    assert "kalibriert am 06.07.2026" in html and "R_VERS 2023-08-06<br>P_VERS 2025-01-08" in html   # Gerätedatenbank
    assert "Antennenspannung" in html and "13,70\u202fV" in html and "17,1\u202f°C" in html and "CSV-Modus" not in html


def test_bericht_kennzahlen_und_merkmale(synthetischer_bericht):
    e = synthetischer_bericht
    assert e.kennzahlen.erwartet == 288 and e.kennzahlen.messungen == 282
    kategorien = {f.kategorie for f in e.merkmale}
    assert {"KEINE_MESSDATEN", "STANDORT_UNBEKANNT"} <= kategorien
    assert e.kennzahlen.dcf["1.52 kHz"]["median"] == pytest.approx(60, abs=1.5)
    assert e.kennzahlen.baender[0].band == "80 m" and e.kennzahlen.baender[0].median_gesamt is not None
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert [f["nr"] for f in protokoll["merkmale"]] == list(range(1, len(e.merkmale) + 1))
    assert protokoll["konfiguration"]["database"]["access"]["password"] == ""
    assert protokoll["geraetedaten"]["kalibrierung"]["datum"] == "2026-07-06T11:40:00" and protokoll["geraetedaten"]["messungen"] == 3


def test_rohdaten_zip_ohne_zugangsdaten(synthetischer_bericht):
    with zipfile.ZipFile(synthetischer_bericht.dateien["rohdaten"]) as z:
        namen = set(z.namelist())
        assert {"tagesdateien/999_2026-11-23.zip", "tagesdateien/999_2026-11-24.zip", "konfiguration.json",
                "frequenzliste.yaml"} <= namen
        assert "darf-nicht-ins-zip" not in z.read("konfiguration.json").decode()
        roh = z.read("wetter/brightsky.json")
    import hashlib
    protokoll = json.loads(synthetischer_bericht.dateien["protokoll"].read_text(encoding="utf-8"))
    assert protokoll["wetter"]["verfuegbar"] and protokoll["wetter"]["sha256"] == hashlib.sha256(roh).hexdigest()


def test_bericht_mit_ergaenzung_der_letzten_stunde(tmp_path, cfg, ohne_diagramme):
    """Gerätedatei bis 22:50 + Ergänzung aus der Gerätedatenbank = vollständiger Tag, beide Dateien in Eingaben und Rohdaten."""
    from enams.bericht.erzeugen import Auftrag, erzeuge
    from enams.quellen.csv_dateien import lese_tageszip
    from enams.quellen.tagesdateien import schreibe_tageszip
    from test_wetter import brightsky_antwort
    ordner = tmp_path / "zips"
    ordner.mkdir()
    tag = dt.date(2026, 11, 24)
    _tages_zip(ordner, 999, tag, fehlend_ab=138, seed=2)
    f = lese_tageszip(ordner / f"999_{tag}.zip").frequenzen_hz
    rng = np.random.default_rng(3)
    messungen = []
    for minute in range(0, 60, 10):
        rms = rng.normal(10, 1.5, f.size)
        rms[np.argmin(np.abs(f - 77.5e3))] = 60.0
        messungen.append({"station": 999, "messzeit_utc": dt.datetime.combine(tag, dt.time(23, minute), UTC), "f_rms": f,
                          "rms_dbuvm": rms, "f_peak": f[:3], "peak_dbuvm": np.zeros(3)})
    schreibe_tageszip(ordner / f"999_{tag}_ergaenzung.zip", 999, tag, messungen, dt.datetime(2026, 12, 5, tzinfo=UTC),
                      "ENAMS-Auswertung test", ergaenzt=f"999_{tag}.zip")
    wetter = ordner / "brightsky.json"
    wetter.write_bytes(brightsky_antwort(tag, 1))
    e = erzeuge(Auftrag(tageszips=ordner, von=tag, bis=tag, ausgabe=tmp_path / "berichte", cfg=cfg, baender=["80 m"],
                        rohdaten_zip=True, pdf=False, wetter_datei=wetter))
    assert e.kennzahlen.messungen == e.kennzahlen.erwartet == 144
    assert not {"KEINE_MESSDATEN", "SYSTEMATISCHE_LUECKE"} & {f.kategorie for f in e.merkmale}
    html = e.dateien["html"].read_text(encoding="utf-8")
    assert "6 Messungen, die in den Tagesdateien des Geräts fehlen, stammen aus der Gerätedatenbank" in html
    protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
    assert [(x["datei"], x["ergaenzung"], x["messungen"]) for x in protokoll["eingaben"]] == \
        [(f"999_{tag}.zip", False, 138), (f"999_{tag}_ergaenzung.zip", True, 6)]
    assert f'<td class="mono">999_{tag}.zip</td><td class="zahl">138</td>' in html and "Kennzahlen je Band" not in html
    with zipfile.ZipFile(e.dateien["rohdaten"]) as z:
        assert {f"tagesdateien/999_{tag}.zip", f"tagesdateien/999_{tag}_ergaenzung.zip"} <= set(z.namelist())


def test_kommandozeile_fehlermeldungen(tmp_path):
    from enams.bericht.__main__ import main
    assert main(["--day-zips", str(tmp_path / "fehlt"), "--from", "2026-11-23", "--to", "2026-11-23"]) == 2
    assert main(["--day-zips", str(tmp_path), "--from", "2026-11-23", "--to", "2026-11-23", "--version", "2"]) == 2
    assert main(["--day-zips", str(tmp_path), "--from", "2026-11-23", "--to", "2026-11-23", "--html-only"]) == 1
    with pytest.raises(SystemExit):                                           # argparse: nur webp oder png
        main(["--day-zips", str(tmp_path), "--from", "2026-11-23", "--to", "2026-11-23", "--image-format", "gif"])


# ---------- Änderungshistorie (wie git commit) ----------

def test_historie_bereinigen_und_editorvorlage():
    from enams.bericht import historie as h
    assert h.bereinige("\n# Kommentar\nZeile 1  \n\n\n\nZeile 2\n# noch einer\n") == "Zeile 1\n\nZeile 2"
    assert h.bereinige("# nur Kommentar\n\n") == ""
    vorlage = h.editor_vorlage("abc", 3, [{"version": 1, "erstellt_utc": "2026-12-04T10:00:00+00:00", "aenderung": "Ersterstellung"},
                                          {"version": 2, "erstellt_utc": "2026-12-05T08:30:00+00:00", "aenderung": "Kurz\n\nLang"}])
    assert "# Neue Version: 3" in vorlage and "#   v2  2026-12-05 08:30 UTC  Kurz" in vorlage and h.bereinige(vorlage) == ""
    alt = {"bericht_id": "x", "version": 2, "erzeugt_utc": "2026-12-05T08:00:00+00:00", "programm": "ENAMS-Auswertung 0.2.0"}
    assert h.aus_protokoll(alt)[0]["aenderung"] == h.NICHT_DOKUMENTIERT         # Protokoll vor Einführung der Historie
    assert h.aus_protokoll({**alt, "version": 1})[0]["aenderung"] == h.ERSTERSTELLUNG


def _editor(tmp_path, text):
    """Ersatz für den Texteditor: schreibt text vor die Vorlage (wie ein Mensch über die Kommentare)."""
    skript = tmp_path / "editor.py"
    skript.write_text("import sys, pathlib\np = pathlib.Path(sys.argv[1])\n"
                      f"p.write_text({text!r} + p.read_text(encoding='utf-8'), encoding='utf-8')\n", encoding="utf-8")
    import sys
    return f"{sys.executable} -I {skript}"


def test_historie_ueber_drei_versionen(tmp_path, monkeypatch, cfg, ohne_diagramme):
    """v1 ohne Text, v2 mit -m, v3 über den Editor; jede Version übernimmt die Historie ihrer Vorgängerin."""
    from enams.bericht import __main__ as cli
    from test_wetter import brightsky_antwort
    ordner, ausgabe = tmp_path / "zips", tmp_path / "berichte"
    ordner.mkdir()
    tag = dt.date(2026, 11, 23)
    _tages_zip(ordner, 999, tag, seed=1)
    wetter = ordner / "brightsky.json"
    wetter.write_bytes(brightsky_antwort(tag, 1))
    monkeypatch.setattr(cli, "lade", lambda *a, **k: cfg)                    # Testkonfiguration, kein Wetterabruf
    for var in ("ENAMS_EDITOR", "VISUAL", "EDITOR"):
        monkeypatch.delenv(var, raising=False)
    basis = ["--day-zips", str(ordner), "--output", str(ausgabe), "--html-only",                   # Rohdaten-ZIP: Default aus
             "--weather-file", str(wetter), "--intervention-log", str(tmp_path / "kein.sqlite")]
    assert cli.main([*basis, "--from", "2026-11-23", "--to", "2026-11-23", "--bands", "80 m"]) == 0
    assert not list(ausgabe.glob("*_Rohdaten.zip"))
    bericht_id = json.loads(next(ausgabe.glob("*_Protokoll.json")).read_text(encoding="utf-8"))["bericht_id"]
    neu = [*basis, "--report-id", bericht_id]                                # Zeitraum, Bänder und Version von v1

    assert cli.main([*neu, "-m", "Kurz", "-m", "Absatz <zwei>"]) == 0
    monkeypatch.setenv("ENAMS_EDITOR", _editor(tmp_path, "Per Editor\n"))
    assert cli.main(neu) == 0

    protokolle = sorted(ausgabe.glob("*_Protokoll.json"))
    p3 = json.loads(next(x for x in protokolle if "_v3_" in x.name).read_text(encoding="utf-8"))
    assert [e["version"] for e in p3["historie"]] == [1, 2, 3] and p3["zeitraum"] == ["2026-11-23", "2026-11-23"]
    assert [e["aenderung"] for e in p3["historie"]] == ["Ersterstellung", "Kurz\n\nAbsatz <zwei>", "Per Editor"]
    assert p3["baender"] == ["80 m"] and p3["historie"][2]["programm"].startswith("ENAMS-Auswertung ")
    html = next(ausgabe.glob("*_v3_Bericht.html")).read_text(encoding="utf-8")
    abschnitt8 = html.split('id="abschnitt-8"')[1].split('id="anhang"')[0]
    assert abschnitt8.count('<td class="aenderung" data-herkunft="formular">') == 3
    assert "Absatz &lt;zwei&gt;" in abschnitt8 and 'class="aktuell"><td class="zahl"><b>3</b>' in abschnitt8

    # Abbrüche vor dem Erzeugen: leere Beschreibung, Version vorhanden, Vorgängerin fehlt
    monkeypatch.setenv("ENAMS_EDITOR", _editor(tmp_path, ""))
    assert cli.main(neu) == 1 and not list(ausgabe.glob("*_v4_*"))
    assert cli.main([*neu, "-m", "   "]) == 1
    assert cli.main([*neu, "--version", "2", "-m", "x"]) == 1
    assert cli.main([*neu, "--version", "6", "-m", "x"]) == 1
    leer = [a if a != str(ausgabe) else str(tmp_path / "leer") for a in neu]
    assert cli.main([*leer, "-m", "x"]) == 1
    v3 = next(x for x in protokolle if "_v3_" in x.name)                     # Vorgängerin aus einem anderen Ordner
    assert cli.main([*leer, "--predecessor", str(v3), "-m", "Archiv"]) == 0
    p4 = json.loads(next((tmp_path / "leer").glob("*_v4_Protokoll.json")).read_text(encoding="utf-8"))
    assert [e["version"] for e in p4["historie"]] == [1, 2, 3, 4]


def test_zweiter_bericht_in_derselben_minute_ueberschreibt_nichts(tmp_path, cfg, ohne_diagramme):
    """Gleicher Zeitraum, gleiche Minute: Der zweite Bericht trägt in allen Dateinamen seine ID, seine Links zeigen auf den eigenen
    Anhang, und beide Berichte werden über das Protokoll gefunden."""
    from enams.bericht import historie
    from enams.bericht.erzeugen import Auftrag, erzeuge
    ordner, ausgabe = tmp_path / "zips", tmp_path / "berichte"
    ordner.mkdir()
    tag = dt.date(2026, 11, 23)
    _tages_zip(ordner, 999, tag, seed=1)
    auftrag = lambda: Auftrag(tageszips=ordner, von=tag, bis=tag, ausgabe=ausgabe, cfg=cfg, baender=["80 m"], pdf=False, ki=False,  # noqa: E731
                              erzeugt_utc=dt.datetime(2026, 12, 4, 10, 0, tzinfo=UTC))
    a = erzeuge(auftrag())
    vorher = {p.name: p.read_bytes() for p in a.dateien.values()}
    b = erzeuge(auftrag())
    assert a.bericht_id != b.bericht_id and vorher == {n: (ausgabe / n).read_bytes() for n in vorher}
    kurz, lang = "2026-12-04_10-00_ENAMS-999_2026-11-23_v1_", f"2026-12-04_10-00_ENAMS-999_2026-11-23_{b.bericht_id}_v1_"
    assert all(p.name.startswith(kurz) for p in a.dateien.values()) and all(p.name.startswith(lang) for p in b.dateien.values())
    assert f'href="{lang}Anhang.html' in b.dateien["html"].read_text(encoding="utf-8")
    summen = b.dateien["pruefsummen"].read_text(encoding="utf-8")
    assert f"{lang}Protokoll.json" in summen and kurz not in summen
    for e in (a, b):
        assert historie.versionen(ausgabe, e.bericht_id)[1][0] == e.dateien["protokoll"]


def test_historie_pflicht_ab_version_2(tmp_path, cfg):
    from enams.bericht.erzeugen import Auftrag, historie_dieser_version
    jetzt = dt.datetime(2026, 12, 5, tzinfo=UTC)
    a = Auftrag(tageszips=tmp_path, von=jetzt.date(), bis=jetzt.date(), ausgabe=tmp_path, cfg=cfg, version=2,
                historie=[{"version": 1, "erstellt_utc": "", "programm": "", "vorlage": "", "aenderung": "Ersterstellung"}])
    with pytest.raises(ValueError, match="Beschreibung der Änderung fehlt"):
        historie_dieser_version(a, jetzt)
    a.aenderung = "Neu"
    assert [e["version"] for e in historie_dieser_version(a, jetzt)] == [1, 2]
    a.version = 3
    with pytest.raises(ValueError, match="Version 2 fehlt"):
        historie_dieser_version(a, jetzt)


# ---------- Testdaten Station 332 ----------

@pytest.mark.testdaten
def test_bericht_kw48_pdf(tmp_path, cfg):
    """Regression KW 48: Merkmale wie im Architekturdokument (7f), DCF77-Kennzahlen (7e), PDF entsteht."""
    pytest.importorskip("weasyprint")
    from enams.bericht.erzeugen import Auftrag, erzeuge, standard_geraetebuch
    gb = standard_geraetebuch(TESTDATEN)                                      # Export der App, falls vorhanden
    a = Auftrag(tageszips=TESTDATEN, von=KW48[0], bis=KW48[-1], ausgabe=tmp_path, cfg=cfg, baender=["80 m"],
                geraetebuch=gb, rohdaten_zip=False)
    e = erzeuge(a)
    assert e.dateien["pdf"].read_bytes()[:5] == b"%PDF-"
    kz = e.kennzahlen
    assert kz.abdeckung == pytest.approx(893 / 1008)
    assert kz.dcf["1.52 kHz"]["median"] == pytest.approx(60.4, abs=0.1)
    assert kz.dcf_plausibel
    texte = {(f.kategorie, f.spans[0][0].strftime("%d.%m. %H:%M")) for f in e.merkmale}
    assert ("GERAETEFEHLER_PEGELEINBRUCH", "27.11. 07:10") in texte
    assert ("KEINE_MESSDATEN", "25.11. 07:50") in texte
    assert ("SYSTEMATISCHE_LUECKE", "23.11. 23:00") in texte
    assert kz.ungueltig == [{"grund": "Gerätefehler", "merkmale": [f.nr for f in e.merkmale if f.schwere == "fehler"], "messungen": 3,
                             "zeitbereiche": [(dt.datetime(2026, 11, 27, 7, 10, tzinfo=UTC), dt.datetime(2026, 11, 27, 7, 40, tzinfo=UTC))]}]
    if gb is not None:                                                        # Koordinaten laut Gerätebuch, gerundet
        assert "STANDORT_UNBEKANNT" not in {f.kategorie for f in e.merkmale}
        html = e.dateien["html"].read_text(encoding="utf-8")
        html = re.sub(r' data-erklaerung="[^"]*"', "", html)                    # nur sichtbarer Text, ohne Glossar-Hover
        assert "Bayreuth (49,9° N, 11,6° O)" in html and "Ersatzstandort" not in html
        assert "Bericht ohne Gerätedatenbank erzeugt (Option --from-database)" in html    # Gerätedaten nicht abgerufen
        teil51 = html.split('id="merkmale"')[1].split('id="verworfen"')[0]
        anhang = e.dateien["anhang_html"].read_text(encoding="utf-8")          # Anhänge A–E, eigenes Dokument
        anhang_b = anhang.split('id="merkmalsverzeichnis"')[1].split('id="tages-wasserfaelle"')[0]
        assert "Frequenzraster" not in teil51 and "Keine Messdaten" in teil51 and "Frequenzraster" in anhang_b
        protokoll = json.loads(e.dateien["protokoll"].read_text(encoding="utf-8"))
        im_bericht = [f["nr"] for f in protokoll["merkmale"] if f["im_bericht"]]
        assert [int(x) for x in re.findall(r'<tr id="merkmal-(\d+)">', anhang_b)] == im_bericht
        assert len(im_bericht) < len(e.merkmale) / 2                           # Schwelle für den Bericht
        assert (protokoll["standort"]["lat"], protokoll["standort"]["lon"]) == (49.9, 11.6)
        werte = protokoll["kennzahlen"]["abweichung"]["80 m"]                    # deviation from the usual level: log and table agree
        tabelle = html.split('<table class="abweichung"')[1].split("</table>")[0]
        assert list(werte) == [t.isoformat() for t in KW48] and tabelle.count("<td") == 28 and tabelle.count('class="leer"') == 2
        assert werte["2026-11-25"][:2] == [pytest.approx(2.2, abs=0.2), None]     # Wednesday: raised at night, then the outage
        assert '<td class="hoch-2" title="80 m, 25.11., 00–06 Uhr: +2,2 dB">2</td>' in tabelle
        # Störbilder (7k): jedes Störer-Merkmal in genau einem Störbild; der geschaltete Breitbandstörer in 80 m kehrt an
        # mehreren Tagen wieder (ein Störbild), das Breitband-Ereignis 29.11. tritt gleichzeitig mit ihm auf und ist wie das
        # abendliche Zeitfenster auf 80 m und die Linien mit 16 kHz eine Doppelmeldung
        sb = protokoll["stoerbilder"]["liste"]
        stoerer = [f["nr"] for f in protokoll["merkmale"] if f["stoerbild"]]
        assert len(stoerer) == kz.stoerer + kz.doppelmeldungen and sorted(n for x in sb for n in x["merkmale"]) == stoerer
        assert [x["kennung"] for x in sb][:3] == ["A", "B", "C"] and kz.stoerbilder == len(sb) < kz.stoerer
        nr = {f["nr"]: f for f in protokoll["merkmale"]}
        assert {nr[n]["kategorie"] for x in sb for n in x["doppelt_gemeldet"]} == {
            "BREITBAND_EREIGNIS", "WIEDERKEHRENDER_STOERER", "OBERWELLEN_TAKTFREQUENZ"} and kz.doppelmeldungen == 3
        schalter = [x for x in sb if any(w["kategorie"] == "GESCHALTETER_BREITBANDSTOERER" and w["tage"] >= 3
                                         for w in x["wiederkehrend"])]
        assert len(schalter) == 1 and "BREITBAND_EREIGNIS" in {nr[n]["kategorie"] for n in schalter[0]["merkmale"]}
        assert 'id="stoerbilder"' in html and "<th>Störbild</th>" in anhang_b
        assert 'id="stoerer-merkmale"' in anhang_b and 'class="sb-marke" style="background: #' in anhang_b
        zusammenfassung = html.split('id="zusammenfassung"')[1].split('id="inhalt"')[0]
        ohne_prioritaet = {x["hauptkategorie"] for x in sb if x["im_bericht"] and x["prioritaet_dbh"] is None}     # je Kategorie eine Zeile
        assert "<h3>Störbilder</h3>" in zusammenfassung
        assert zusammenfassung.count('class="sb-marke"') == 5 + len(ohne_prioritaet) == 8
        teil52 = html.split('id="verworfen"')[1].split("</table>")[0]
        assert "27.11. 07:10–07:40" in teil52                                   # Zeitbereich mit Datum
        schalter_zeile = next(x for x in sb if x in schalter)
        assert schalter_zeile["prioritaet_dbh"] > 0 and schalter_zeile["farbe"] == "#0667b8"
        marken = lambda teil: re.findall(r'class="sb-marke"[^>]*>([A-Z]+)<', teil)   # noqa: E731
        teil6 = html.split('class="klein stoerbilder"')[1].split("</table>")[0]   # Störbild-Tabelle, nicht die Übersicht
        gezeigt = [x["kennung"] for x in sb if x["im_bericht"]]                  # Schwelle für den Bericht: A bis P von 23
        assert marken(teil6) == gezeigt == [chr(65 + i) for i in range(kz.stoerbilder_im_bericht)] and len(gezeigt) < len(sb)
        beste = max((x for x in sb if x["prioritaet_dbh"] is not None), key=lambda x: x["prioritaet_dbh"])
        assert marken(zusammenfassung)[0] == beste["kennung"] == schalter_zeile["kennung"]    # Zusammenfassung nach Priorität
