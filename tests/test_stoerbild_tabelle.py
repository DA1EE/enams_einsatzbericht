"""Störbild-Tabelle und Bewertung (Template-Version 0.25.0): Zeitbereiche je Zeile, Frequenzen gerundet, Gliederung der
Beschreibung, Merkmale ohne Amateurfunkband (grau) und Dauerträger außerhalb der Bänder ohne Störbild (dauertraeger 0.3.0)."""
import datetime as dt
import numpy as np
from conftest import WURZEL

UTC = dt.timezone.utc
BIN = 305.173


def _t(tag, h, m=0):
    return dt.datetime(2026, 11, tag, h, m, tzinfo=UTC)


# ---------- Zeitbereiche und Frequenzen der Tabelle ----------

def test_zeitbereiche_einzeln_datum_nur_beim_ersten_des_tages():
    from enams.bericht.erzeugen import _zeiten_tabelle
    spans = [(_t(23, 0), _t(23, 3, 30)), (_t(23, 5, 40), _t(23, 8, 40)),
             (_t(23, 22), _t(24, 0)),                                          # bis Mitternacht: 24:00 statt Datum
             (_t(24, 1), _t(24, 2)),                                           # neuer Tag: Datum wieder
             (_t(27, 18, 30), _t(28, 0, 50)),                                  # über Mitternacht: Ende mit Datum
             (_t(28, 10), _t(28, 11))]                                         # Beginn am 28.: nicht wiederholt
    z = _zeiten_tabelle(spans)
    assert [(x["datum"], x["wiederholt"], x["von"], x["bis"]) for x in z] == [
        ("23.11.", False, "00:00", "03:30"),
        ("23.11.", True, "05:40", "08:40"),
        ("23.11.", True, "22:00", "24:00"),
        ("24.11.", False, "01:00", "02:00"),
        ("27.11.", False, "18:30", "28.11. 00:50"),
        ("28.11.", False, "10:00", "11:00")]
    assert len(_zeiten_tabelle([(_t(23, h), _t(23, h, 30)) for h in range(12)])) == 12      # nicht zusammengefasst


def test_frequenzen_auf_zwei_stellen_je_bereich():
    from enams.bericht.erzeugen import _frequenzen_tabelle
    assert _frequenzen_tabelle([[0.472, 0.479], [1.81, 2.0], [14.0, 14.35]]) == ["0,47–0,48", "1,81–2", "14–14,35"]
    assert _frequenzen_tabelle([[7.170, 7.174]]) == ["7,17"]                   # Grenzen gerundet gleich: ein Wert
    assert _frequenzen_tabelle([[3.5, 3.8], [3.501, 3.799]]) == ["3,5–3,8"]    # gleiche Einträge entfallen
    assert _frequenzen_tabelle([]) == []                                       # ohne Frequenzbezug


# ---------- Bewertung: Merkmale ohne Amateurfunkband ----------

def test_amateurfunk_bezug_fuer_die_bewertung(cfg):
    from enams.bericht.erzeugen import amateurfunk
    from enams.merkmale import Merkmal
    b = cfg["bands_khz"]

    def m(**kz):
        return Merkmal("Test", "warnung", "", kennzahlen=kz)
    assert amateurfunk(m(von_mhz=3.6, bis_mhz=3.7), b) is True
    assert amateurfunk(m(von_mhz=3.79, bis_mhz=3.9), b) is True                # berührt 80 m
    assert amateurfunk(m(von_mhz=0.09, bis_mhz=0.12), b) is False              # Oberwellen unter 2200 m
    assert amateurfunk(m(von_mhz=0.073, bis_mhz=0.082), b) is False            # DCF77-Fenster
    assert amateurfunk(m(bereiche=[{"von_mhz": 5.0, "bis_mhz": 5.1}, {"von_mhz": 7.1, "bis_mhz": 7.15}]), b) is True
    assert amateurfunk(m(von_mhz=3.6, bis_mhz=3.7, relevant=False), b) is False  # Helfer: nicht relevant
    assert amateurfunk(m(), b) is None                                         # ohne Frequenzbezug (Lücke, Gerätefehler)


# ---------- Gliederung der Beschreibung ----------

def test_punkt_ohne_leere_unterpunkte():
    from enams.merkmale import punkt
    assert punkt("Oberwellen:", "3. 90,0 kHz", "", "4. 119,9 kHz") == {"text": "Oberwellen:", "unter": ["3. 90,0 kHz", "4. 119,9 kHz"]}
    assert punkt("nur Text") == {"text": "nur Text", "unter": []}


def test_raster_gliederung_ohne_zeitbereiche():
    from test_helfer import _kammspektrum
    from enams.helfer import raster
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    t0 = _t(23, 18)
    spalten = [_kammspektrum(20e3, 7e3, s) for s in range(3)]
    sp = Spektren(332, "RMS", spalten[0][0], [t0 + dt.timedelta(minutes=10 * i) for i in range(3)],
                  np.column_stack([v for _, v in spalten]), BIN, "test")
    f = raster.pruefe(Kontext(cfg={"raster": {}}, tage=[t0.date()], raster_min=10, spektren=[sp]))[0]
    texte = [g["text"] for g in f.gliederung]
    abstand = f"{f.kennzahlen['abstand_khz']:.3f}".replace(".", ",")         # geschätzt, etwa 20 kHz
    assert texte[0] == f"Linien im Abstand {abstand} kHz" and texte[3] == "3 Messungen an 1 Tag"
    assert all("UTC" not in g["text"] and not any("UTC" in u for u in g["unter"]) for g in f.gliederung)
    assert "UTC" in f.text                                                     # der Fließtext bleibt vollständig


# ---------- Dauerträger: außerhalb der Amateurfunkbänder nicht relevant ----------

def _dauertraeger(cfg, **parameter):
    from enams.helfer import dauertraeger
    from enams.tagesauszug import tageslinien
    from enams.modell import Spektren
    from enams.erkenner import Kontext
    rng = np.random.default_rng(11)
    f = 7.0e6 + BIN * np.arange(int(1.2e6 / BIN))                              # 7,0–8,2 MHz
    tage = []
    for d in range(2):
        zt = [_t(23 + d, h) for h in range(24)]
        w = rng.normal(0, 1, (f.size, len(zt)))
        # 40 m: drei Linien ohne gleichen Abstand (kein Kamm), nicht im FT8-Bereich; außerhalb: 7600 und 8012 kHz
        for fl, hub in [(7012.3e3, 16), (7123.4e3, 13), (7171.9e3, 11), (7600.4e3, 12), (8011.7e3, 14)]:
            w[np.argmin(np.abs(f - fl))] += hub
        tage.append(tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), cfg))
    k = Kontext(cfg=cfg, tage=[_t(23, 0).date(), _t(24, 0).date()], raster_min=60, traeger=tage)
    return dauertraeger.pruefe(k, **parameter)


def test_dauertraeger_ausserhalb_der_baender_nicht_relevant(cfg):
    from enams import stoerbilder as sb
    from enams.bericht.erzeugen import amateurfunk
    from enams.wissen import lade_katalog
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    m = _dauertraeger(cfg, max_per_band=1)
    einzeln = [x for x in m if "band" in x.kennzahlen]
    assert [(x.kennzahlen["band"], round(x.kennzahlen["frequenz_khz"])) for x in einzeln] == [("40 m", 7012)]   # stärkste
    weitere = [x for x in m if x.kennzahlen.get("relevant") is True]
    aussen = [x for x in m if x.kennzahlen.get("relevant") is False]
    assert len(weitere) == 1 and len(aussen) == 1 and len(m) == 3
    assert [round(x["frequenz_khz"]) for x in weitere[0].kennzahlen["linien"]] == [7123, 7172]
    assert weitere[0].kennzahlen["baender"] == ["40 m"]
    assert weitere[0].text.startswith("2 weitere Dauerträger in Amateurfunkbändern (40 m)")
    assert [round(x["frequenz_khz"]) for x in aussen[0].kennzahlen["linien"]] == [8012, 7600]   # stärkste zuerst
    assert aussen[0].text.startswith("2 Dauerträger außerhalb der Amateurfunk- und Rundfunkbänder")
    assert aussen[0].text.endswith("; nicht relevant") and aussen[0].schwere == "info"
    # kein Störer, also kein Störbild; in der Bewertung grau
    assert [sb.ist_stoerer(x, katalog) for x in (einzeln[0], weitere[0], aussen[0])] == [True, True, False]
    assert amateurfunk(aussen[0], cfg["bands_khz"]) is False and amateurfunk(einzeln[0], cfg["bands_khz"]) is True


def test_dauertraeger_gliederung(cfg):
    m = _dauertraeger(cfg, max_per_band=1)
    einzeln = next(x for x in m if "band" in x.kennzahlen)
    assert einzeln.gliederung[0]["text"].startswith("40 m: 7012,") and einzeln.gliederung[0]["text"].endswith(" kHz")
    assert "dB über dem Rauschboden, in" in einzeln.gliederung[1]["text"]
    assert len(einzeln.gliederung) == 3
    aussen = next(x for x in m if x.kennzahlen.get("relevant") is False)
    assert aussen.gliederung[0]["text"] == "2 Dauerträger außerhalb der Amateurfunk- und Rundfunkbänder, nicht relevant"
    staerkste = aussen.gliederung[1]
    assert staerkste["text"] == "die stärksten:" and len(staerkste["unter"]) == 2 and staerkste["unter"][0].startswith("8011,")
    assert aussen.gliederung[2]["text"] == "Frequenzliste:" and aussen.gliederung[2]["unter"]   # Liste konfiguriert


def test_dauertraeger_alle_linien_im_band_ohne_sammelmerkmal(cfg):
    m = _dauertraeger(cfg)                                                     # max_per_band 5: alle drei einzeln
    assert sum("band" in x.kennzahlen for x in m) == 3
    assert [x.kennzahlen.get("relevant") for x in m if "linien" in x.kennzahlen] == [False]   # nur die Linien außerhalb
