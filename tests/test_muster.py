"""Muster-Helfer (Architektur 7i, „Muster in den Messdaten“): synthetische Messreihen mit bekanntem Muster.

Jeder Test baut ein Muster ein, das der Helfer finden muss, und eine Gegenprobe, die er nicht melden darf.
"""
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
import pytest
from conftest import WURZEL

UTC = dt.timezone.utc
BIN = 305.173
STANDORT = {"name": "Test", "lat": 49.9, "lon": 11.6, "land": "DE", "gerundet_grad": 0.1}
BERLIN = ZoneInfo("Europe/Berlin")


@pytest.fixture(scope="module")
def cfg():
    from enams.konfig import lade
    return lade(WURZEL / "config.default.json", lokal_pfad=None, umgebung=False)


def _zeiten(tag0: dt.date, tage: int, raster_min: int = 10) -> list[dt.datetime]:
    start = dt.datetime.combine(tag0, dt.time(), UTC)
    return [start + dt.timedelta(minutes=raster_min * i) for i in range(tage * 24 * 60 // raster_min)]


def _band(zeiten, pegel, seed=0, lo_hz=3.5e6, n=30, rauschen=0.3):
    """Spektren je Tag eines schmalen Bereichs, dessen Median je Messung dem vorgegebenen Pegel folgt."""
    from enams.modell import Spektren
    rng = np.random.default_rng(seed)
    f = lo_hz + BIN * np.arange(n)
    werte = np.asarray(pegel)[None, :] + rng.normal(0, rauschen, (n, len(zeiten)))
    out = []
    for tag in sorted({t.date() for t in zeiten}):
        ix = [i for i, t in enumerate(zeiten) if t.date() == tag]
        out.append(Spektren(999, "RMS", f, [zeiten[i] for i in ix], werte[:, ix], BIN, "test"))
    return out


def _kontext(cfg, zeiten, spektren=(), **weiteres):
    from enams.erkenner import Kontext
    k = Kontext(cfg=cfg, tage=sorted({t.date() for t in zeiten}), raster_min=10, vorhanden=set(zeiten),
                standort=STANDORT, spektren=list(spektren))
    for name, wert in weiteres.items():
        setattr(k, name, wert)
    return k


def _wetter(stunden):
    from enams.quellen.wetter import Wetter
    return Wetter("brightsky", "Test", stunden)


# ---------- tagesgang (M5, F6, F7) ----------

def test_tagesgang_folgt_der_sonne(cfg):
    from enams.helfer import tagesgang
    from enams.referenz import sonnenhoehe
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    sonnig = {dt.date(2026, 11, 23): 1.0, dt.date(2026, 11, 24): 0.3, dt.date(2026, 11, 25): 1.0,
              dt.date(2026, 11, 26): 0.2, dt.date(2026, 11, 27): 0.8}
    pegel = [10 + 10 * sonnig[t.date()] * max(np.sin(np.radians(sonnenhoehe(t, 49.9, 11.6))), 0) / 0.33 for t in zeiten]
    k = _kontext(cfg, zeiten, _band(zeiten, pegel))
    f = tagesgang.pruefe(k)
    assert [x.kategorie for x in f] == ["SOLAR_WECHSELRICHTER"] and f[0].schwere == "info"      # ohne Wetter: Ausbreitung möglich
    assert f[0].kennzahlen["tag_minus_nacht_db"] >= 3 and f[0].kennzahlen["r_sonne"] >= 0.7
    stunden = [{"zeit": dt.datetime.combine(d, dt.time(h), UTC), "sonnenschein": 60 * s if 7 <= h < 15 else 0}
               for d, s in sonnig.items() for h in range(24)]
    k.wetter = _wetter(stunden)
    f = tagesgang.pruefe(k)
    assert f[0].schwere == "warnung" and f[0].kennzahlen["r_sonnenschein"] >= 0.4 and "Photovoltaik" in f[0].text
    assert f[0].helfer == "tagesgang" and f[0].helfer_version == "0.1.2"


def test_tagesgang_daemmerung_und_raumwelle(cfg):
    from enams.helfer import tagesgang
    from enams.referenz import sonnenzeiten_utc
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)

    def nacht(t, rand_min):
        auf, unter = sonnenzeiten_utc(t.date(), 49.9, 11.6)
        return t >= unter + dt.timedelta(minutes=rand_min) or t < auf

    pegel = [16 if nacht(t, 10) else 10 for t in zeiten]                            # Kante 10 min nach Sonnenuntergang
    f = tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert [x.kategorie for x in f] == ["DAEMMERUNGSSTOERER"]
    assert 0 <= f[0].kennzahlen["beginn_nach_sonnenuntergang_min"] <= 20 and f[0].kennzahlen["tage_mit_kante"] >= 4
    # Raumwelle: nachts ebenso hoch, aber allmählicher Anstieg über zwei Stunden -> kein Merkmal
    from enams.referenz import sonnenhoehe
    weich = [10 + 6 * np.clip((-sonnenhoehe(t, 49.9, 11.6)) / 12, 0, 1) for t in zeiten]
    assert tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, weich))) == []


def test_tagesgang_feste_uhrzeit(cfg):
    from enams.helfer import tagesgang
    zeiten = _zeiten(dt.date(2026, 11, 23), 4)
    pegel = [16 if 18 <= t.astimezone(BERLIN).hour < 20 else 10 for t in zeiten]   # 18–20 Uhr Ortszeit
    f = tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert [x.kategorie for x in f] == ["WIEDERKEHRENDER_STOERER"]
    assert (f[0].kennzahlen["von"], f[0].kennzahlen["bis"]) == ("18:00", "20:00") and len(f[0].spans) == 4
    assert tagesgang.pruefe(_kontext(cfg, zeiten[:144 * 2], _band(zeiten[:144 * 2], pegel[:144 * 2]))) == []   # zu wenige Tage


# ---------- wochengang (M6, F8) ----------

def test_wochengang_werktags_hoeher(cfg):
    from enams.helfer import wochengang
    zeiten = _zeiten(dt.date(2026, 11, 16), 21)                                       # drei Wochen Mo–So
    pegel = [15 if t.astimezone(BERLIN).weekday() < 5 and 7 <= t.astimezone(BERLIN).hour < 17 else 10 for t in zeiten]
    f = wochengang.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert len(f) == 1 and f[0].kategorie == "WOCHENMUSTER" and "werktags" in f[0].text and "Gewerbe" in f[0].text
    assert f[0].kennzahlen["werktag_minus_wochenende_db"] >= 3 and len(f[0].kennzahlen["je_woche_db"]) == 3
    woche = zeiten[:144 * 7]                                                           # nur ein Wochenende: nicht trennbar
    assert wochengang.pruefe(_kontext(cfg, woche, _band(woche, pegel[:144 * 7]))) == []


# ---------- streuung (M8, F9) ----------

def test_streuung_einzelner_tag(cfg):
    from enams.helfer import streuung
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    rng = np.random.default_rng(3)
    pegel = np.array([10.0] * len(zeiten))
    tag3 = np.array([t.date() == dt.date(2026, 11, 25) for t in zeiten])
    pegel[tag3] += rng.normal(0, 3, tag3.sum())                                       # Lastquelle am 25.11.
    tag4 = np.array([t.date() == dt.date(2026, 11, 26) and 12 <= t.hour < 15 for t in zeiten])
    pegel[tag4] += 8                                                                   # ein Schaltvorgang zählt nicht
    f = streuung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert len(f) == 1 and f[0].spans[0][0].date() == dt.date(2026, 11, 25) and f[0].kategorie == "ERHOEHTE_STREUUNG"
    assert f[0].spans == [(dt.datetime(2026, 11, 25, tzinfo=UTC), dt.datetime(2026, 11, 26, tzinfo=UTC))]   # voller Tag
    assert "Messungen" not in f[0].text


def test_streuung_zeitbereich_nur_mit_messungen(cfg):
    """Beginnen die Messungen erst am Nachmittag, reicht der Zeitbereich von der ersten bis zur letzten Messung (ab 0.2.0)."""
    from enams.helfer import streuung
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 5) if t >= dt.datetime(2026, 11, 23, 14, 10, tzinfo=UTC)]
    rng = np.random.default_rng(3)
    pegel = np.array([10.0] * len(zeiten))
    tag1 = np.array([t.date() == dt.date(2026, 11, 23) for t in zeiten])
    pegel[tag1] += rng.normal(0, 3, tag1.sum())                                       # Lastquelle am ersten, kurzen Tag
    f = streuung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert len(f) == 1
    assert f[0].spans == [(dt.datetime(2026, 11, 23, 14, 10, tzinfo=UTC), dt.datetime(2026, 11, 24, tzinfo=UTC))]
    assert "(Messungen 14:10–24:00 UTC)" in f[0].text


# ---------- sprung (M11, F10) ----------

def test_sprung_dauerhaft_aber_nicht_ereignis(cfg):
    from enams.helfer import sprung
    zeiten = _zeiten(dt.date(2026, 11, 23), 6)
    t0 = dt.datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    tagesgang = lambda t: 2 * np.sin(2 * np.pi * (t.hour * 60 + t.minute) / 1440)  # noqa: E731
    pegel = [10 + tagesgang(t) + (5 if t >= t0 else 0) for t in zeiten]
    f = sprung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert len(f) == 1 and f[0].kategorie == "PEGELSPRUNG_DAUERHAFT"
    assert abs(f[0].spans[0][0] - t0) <= dt.timedelta(minutes=30) and f[0].kennzahlen["stufe_db"] == pytest.approx(5, abs=0.5)
    assert "bis zum Ende des Zeitraums" in f[0].text
    ereignis = [10 + tagesgang(t) + (5 if t0 <= t < t0 + dt.timedelta(hours=6) else 0) for t in zeiten]
    assert sprung.pruefe(_kontext(cfg, zeiten, _band(zeiten, ereignis))) == []


def test_sprung_ereignis_vor_datenluecke_am_ende(cfg):
    """Wie am 06./07.12.2026: Anstieg 20 h vor dem Ende der Daten, Rückkehr in einer Datenlücke. Die Segmentierung legt
    die Stufe wegen min_stunden früher; die Kante liegt aber im letzten Tag und der Pegel kehrt zurück: kein Merkmal."""
    from enams.helfer import sprung
    t0, aus = dt.datetime(2026, 11, 27, 15, 10, tzinfo=UTC), dt.datetime(2026, 11, 28, 11, 10, tzinfo=UTC)
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 6) if not aus <= t < aus.replace(hour=21)]
    tagesgang = lambda t: 2 * np.sin(2 * np.pi * (t.hour * 60 + t.minute) / 1440)  # noqa: E731
    pegel = [10 + tagesgang(t) + (16 if t0 <= t < aus else 0) for t in zeiten]
    assert sprung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel))) == []


def test_sprung_rueckkehr_kurz_vor_dem_ende(cfg):
    """Stufe über 36 h, danach 6 h wieder auf dem alten Pegel: gemeldet bis zur Rückkehr, nicht bis zum Ende."""
    from enams.helfer import sprung
    zeiten = _zeiten(dt.date(2026, 11, 23), 6)
    t0, t1 = dt.datetime(2026, 11, 27, 6, 0, tzinfo=UTC), dt.datetime(2026, 11, 28, 18, 0, tzinfo=UTC)
    tagesgang = lambda t: 2 * np.sin(2 * np.pi * (t.hour * 60 + t.minute) / 1440)  # noqa: E731
    pegel = [10 + tagesgang(t) + (6 if t0 <= t < t1 else 0) for t in zeiten]
    f, = sprung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert f.spans[0][0] == t0 and f.kennzahlen["rueckkehr"] and f.kennzahlen["bis"] == "2026-11-28T17:50:00+00:00"
    assert "bis 28.11. 17:50 UTC, danach wieder auf dem Pegel davor" in f.text


# ---------- wetterbezug (M9) ----------

def test_wetterbezug_feuchte_und_regen(cfg):
    from enams.helfer import wetterbezug
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    rng = np.random.default_rng(5)
    stunden_t = sorted({t.replace(minute=0) for t in zeiten})
    feuchte = 80 + 10 * np.convolve(rng.normal(0, 1, len(stunden_t) + 4), np.ones(5) / 5, "valid")
    f_je_h = dict(zip(stunden_t, feuchte))
    regen = {t: 1.0 if 30 <= i % 48 < 36 else 0.0 for i, t in enumerate(stunden_t)}
    stunden = [{"zeit": t, "feuchte": float(f_je_h[t]), "niederschlag": regen[t], "bewoelkung": 50.0, "wind": 10.0} for t in stunden_t]
    pegel = [10 + 0.5 * (f_je_h[t.replace(minute=0)] - 80) for t in zeiten]
    f = wetterbezug.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel), wetter=_wetter(stunden)))
    assert len(f) == 1 and [b["groesse"] for b in f[0].kennzahlen["befunde"]] == ["Luftfeuchte"]
    assert f[0].kennzahlen["befunde"][0]["r"] >= 0.5
    pegel = [10 + (5 if regen[t.replace(minute=0)] else 0) for t in zeiten]
    f = wetterbezug.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel), wetter=_wetter(stunden)))
    assert [b["groesse"] for b in f[0].kennzahlen["befunde"]] == ["Niederschlag"] and f[0].kennzahlen["befunde"][0]["differenz_db"] > 3
    assert wetterbezug.pruefe(_kontext(cfg, zeiten, _band(zeiten, [10.0] * len(zeiten)), wetter=_wetter(stunden))) == []
    assert wetterbezug.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel))) == []                # ohne Wetterdaten



BAND_LO_HZ = [1.81e6, 3.5e6, 5.351e6, 7.0e6, 10.1e6, 14.0e6, 18.068e6, 21.0e6, 24.89e6, 28.0e6]   # 160 m … 10 m


def _glatt(rng, n, breite):
    """Zufallsreihe, über breite Werte geglättet: autokorreliert wie Wetter und Pegel."""
    return np.convolve(rng.normal(0, 1, n + breite - 1), np.ones(breite) / breite, "valid")


def _wetterfall(cfg, seed, tage, kopplung=0.0, stationen=()):
    """Zehn Bänder und Wetter (Feuchte, Wind, Bewölkung) als unabhängige, glatte Zufallsreihen; kopplung > 0 lässt den
    Pegel des 80-m-Bandes der Luftfeuchte folgen."""
    from enams.quellen.wetter import Wetter
    rng = np.random.default_rng(seed)
    zeiten = _zeiten(dt.date(2026, 12, 12), tage)
    stunden_t = sorted({t.replace(minute=0) for t in zeiten})
    w = {g: 50 + 20 * _glatt(rng, len(stunden_t), 8) for g in ("feuchte", "wind", "bewoelkung")}
    stunden = [{"zeit": t, "feuchte": float(w["feuchte"][i]), "wind": float(w["wind"][i]), "bewoelkung": float(w["bewoelkung"][i]),
                "niederschlag": 0.0} for i, t in enumerate(stunden_t)]
    spektren = []
    for i, lo in enumerate(BAND_LO_HZ):
        pegel = 3 * _glatt(rng, len(stunden_t), 6)
        if kopplung and lo == 3.5e6:
            pegel = pegel + kopplung * (w["feuchte"] - 50) / 20 * 3
        spektren += _band(zeiten, 10 + np.repeat(pegel, 6), seed=seed * 100 + i, lo_hz=lo)
    return _kontext(cfg, zeiten, spektren, wetter=Wetter("brightsky", "Test", stunden, stationen=list(stationen)))


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_wetterbezug_kein_befund_bei_zufall(cfg, seed):
    """Wie am 12./13.12.2026: zwei Tage, zehn Bänder, drei Wettergrößen – unabhängig, aber glatt. Nur nach |r| ≥ min_r
    (bis 0.1.1) entstehen Scheinbefunde; mit effektiver Stichprobe und Benjamini-Hochberg keine."""
    from enams.helfer import wetterbezug
    k = _wetterfall(cfg, seed, 2)
    assert wetterbezug.pruefe(k, max_q=1.0), "Gegenprobe: ohne q-Schwelle muss der Zufall hier Befunde liefern"
    assert wetterbezug.pruefe(k) == []


def test_wetterbezug_echter_zusammenhang_ueber_zwei_wochen(cfg):
    from enams.helfer import wetterbezug
    f = wetterbezug.pruefe(_wetterfall(cfg, 7, 14, kopplung=2.0))
    assert [x.kennzahlen["von_mhz"] for x in f] == [pytest.approx(3.5, abs=0.01)]
    b, = f[0].kennzahlen["befunde"]
    assert b["groesse"] == "Luftfeuchte" and b["r"] >= 0.5 and b["q"] <= 0.05 and b["n_eff"] < b["stunden"]
    assert f[0].kennzahlen["tests"] == 30 and "Vorsicht" not in f[0].text


def test_wetterbezug_warnt_bei_gemischten_wetterstationen(cfg):
    from enams.helfer import wetterbezug
    stationen = [{"name": "Creußen-Bühl", "abstand_km": 6.2, "typ": "historical", "anteil": 0.75},
                 {"name": "Heinersreuth-Vollhof", "abstand_km": 9.7, "typ": "current", "anteil": 0.25}]
    f, = wetterbezug.pruefe(_wetterfall(cfg, 7, 14, kopplung=2.0, stationen=stationen))
    assert "Vorsicht: Wetterdaten aus Creußen-Bühl (75 %), Heinersreuth-Vollhof (25 %) zusammengesetzt" in f.text
    assert [s["name"] for s in f.kennzahlen["wetter_gemischt"]] == ["Creußen-Bühl", "Heinersreuth-Vollhof"]

# ---------- Übersicht über den gesamten Messbereich ----------

def _uebersicht(zeiten, extra=lambda f, t: 0.0, seed=0):
    """Verdichtete Tagesspektren 0,07–31 MHz (30-kHz-Blöcke), Rauschboden 5 dB über Rural plus extra(f_hz, t) in dB."""
    from enams.modell import Spektren
    from enams.referenz import e_rural_dbuvm
    rng = np.random.default_rng(seed)
    f = np.arange(70e3, 31e6, 30e3)
    basis = e_rural_dbuvm(f, BIN) + 5
    out = []
    for tag in sorted({t.date() for t in zeiten}):
        zt = [t for t in zeiten if t.date() == tag]
        w = np.column_stack([basis + rng.normal(0, 0.4, f.size) + extra(f, t) for t in zt])
        out.append(Spektren(999, "RMS", f, zt, w, BIN, "test"))
    return out


def test_breitband_impuls_ereignis_und_neigung(cfg):
    from enams.helfer import breitband
    zeiten = _zeiten(dt.date(2026, 11, 23), 3)
    impuls = dt.datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
    e0, e1 = dt.datetime(2026, 11, 24, 18, 0, tzinfo=UTC), dt.datetime(2026, 11, 24, 19, 0, tzinfo=UTC)

    def extra(f, t):
        x = np.zeros(f.size)
        if t == impuls:
            x += 8
        if e0 <= t < e1:
            x += 8 - 6 * np.log10(f / 1.5e6)                                         # fällt zu hohen Frequenzen ab
        return x
    f = breitband.pruefe(_kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten, extra)))
    kat = {x.kategorie: x for x in f}
    assert set(kat) == {"KURZER_BREITBANDIMPULS", "BREITBAND_EREIGNIS"}
    assert kat["KURZER_BREITBANDIMPULS"].spans == [(impuls, impuls + dt.timedelta(minutes=10))]
    e = kat["BREITBAND_EREIGNIS"]
    assert e.spans == [(e0, e1)] and e.kennzahlen["ereignisform"] == "scharf" and e.kennzahlen["neigung_db_dekade"] < -3

    # dauerhaft steil abfallender, hoher Rauschboden
    steil = lambda f, t: 18 - 10 * np.log10(f / 1.5e6)  # noqa: E731
    f = breitband.pruefe(_kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten, steil)))
    n = [x for x in f if x.kategorie == "BREITBAND_NEIGUNG"]
    assert len(n) == 1 and n[0].kennzahlen["tage"] == 3 and n[0].kennzahlen["neigung_db_dekade"] == pytest.approx(-10, abs=1)
    assert not [x for x in breitband.pruefe(_kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten))) if x.kategorie == "BREITBAND_NEIGUNG"]


@pytest.mark.parametrize("tage", [2, 3, 10])
def test_breitband_langes_ereignis_blendet_sich_nicht_selbst_aus(cfg, tage):
    """The same 12-hour event is reported in every period, whether it takes 25, 17 or 5 % of it. Up to 0.1.2 the overview
    dropped all blocks that changed during more than a tenth of the period, and the event with them."""
    from enams.helfer import breitband
    zeiten = _zeiten(dt.date(2026, 11, 23), tage)
    e0, e1 = dt.datetime(2026, 11, 23, 18, 0, tzinfo=UTC), dt.datetime(2026, 11, 24, 6, 0, tzinfo=UTC)

    def extra(f, t):
        x = np.where((f >= 12.2e6) & (f < 13.4e6), 25.0, 0.0)                         # permanently occupied blocks
        if t.hour % 2:
            x[(f >= 18.1e6) & (f < 18.7e6)] += 25                                     # transmitter on every other hour
        return x + (8 if e0 <= t < e1 else 0)
    f = breitband.pruefe(_kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten, extra)))
    assert [x.kategorie for x in f] == ["BREITBAND_EREIGNIS"]
    assert f[0].spans == [(e0, e1)] and f[0].kennzahlen["messungen"] == 72 and f[0].kennzahlen["ereignisform"] == "scharf"
    assert f[0].kennzahlen["hub_db"] == pytest.approx(8, abs=0.5)                     # the event raises the median a little
    assert "Rauschboden 23.11. 18:00–24.11. 06:00 UTC" in f[0].text                   # end with its date after midnight


def test_kanten_plateau_und_notches(cfg):
    from enams.helfer import kanten
    zeiten = _zeiten(dt.date(2026, 11, 23), 3, raster_min=60)
    amateur = [(14.0e6, 14.35e6), (18.068e6, 18.168e6), (28.0e6, 29.7e6)]

    def plc(f, t):
        x = np.where((f >= 8.0e6) & (f < 9.2e6), 8.0, 0.0)
        for lo, hi in amateur:
            x[(f >= lo) & (f <= hi)] -= 6
        return x
    k = _kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten, plc))
    k.raster_min = 60
    f = kanten.pruefe(k)
    assert len(f) == 1 and f[0].kategorie == "PLATEAU_KANTEN" and "Powerline" in f[0].text
    pl = f[0].kennzahlen["plateaus"]
    assert len(pl) == 1 and pl[0]["von_mhz"] == pytest.approx(8.0, abs=0.05) and pl[0]["bis_mhz"] == pytest.approx(9.2, abs=0.05)
    assert {n["band"] for n in f[0].kennzahlen["notches"]} == {"20 m", "17 m", "10 m"}
    glatt = _kontext(cfg, zeiten, uebersicht=_uebersicht(zeiten))
    glatt.raster_min = 60
    assert kanten.pruefe(glatt) == []


# ---------- dauertraeger (M2, F3) ----------

def test_dauertraeger_ohne_kamm_rundfunk_und_ft8(cfg):
    from enams.helfer import dauertraeger
    from enams.modell import Spektren
    rng = np.random.default_rng(7)
    f = 7.0e6 + BIN * np.arange(int(1.2e6 / BIN))                                    # 7,0–8,2 MHz
    tage = []
    for d in range(3):
        zt = [dt.datetime(2026, 11, 23 + d, h, tzinfo=UTC) for h in range(24)]
        w = rng.normal(0, 1, (f.size, len(zt)))
        for fl in [7123.4e3, 7075.5e3, 7300e3, 8011.7e3] + [7500e3 + 20e3 * n for n in range(6)]:
            w[np.argmin(np.abs(f - fl))] += 12                                           # Linien (Einzellinien neben dem Kammraster)
        tage.append(dauertraeger.tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), cfg))
    k = _kontext(cfg, [dt.datetime(2026, 11, 23, tzinfo=UTC)], traeger=tage)
    k.raster_min = 60
    m = dauertraeger.pruefe(k)
    einzeln = [x for x in m if "band" in x.kennzahlen]
    assert [(x.kennzahlen["band"], round(x.kennzahlen["frequenz_khz"])) for x in einzeln] == [("40 m", 7123)]
    rest = [x for x in m if "linien" in x.kennzahlen]
    assert len(rest) == 1 and [round(x["frequenz_khz"]) for x in rest[0].kennzahlen["linien"]] == [8012]   # Kamm, Rundfunk, FT8 nicht
    assert len(einzeln[0].spans) == 3
    assert "nicht in der Frequenzliste, Störer-Kandidat" in einzeln[0].text and einzeln[0].kennzahlen["frequenzliste"] == []
    assert rest[0].kennzahlen["linien"][0]["frequenzliste"][0]["bezeichnung"] == "Fester Funkdienst"     # 7450–8100 kHz
    assert "8011,6 kHz (+12,0 dB, Fester Funkdienst)" in rest[0].text
    assert rest[0].kennzahlen["frequenzliste"] == {"geprueft": True, "zulaessig": 1, "auffaellig": 0, "ohne_eintrag": 0}
    assert "nach Frequenzliste Nutzsignale" in rest[0].text


def test_dauertraeger_frequenzliste_auffaellig_und_ohne_eintrag(cfg, tmp_path):
    import copy
    from enams.helfer import dauertraeger
    from enams.modell import Spektren
    liste = tmp_path / "frequenzliste.yaml"
    liste.write_text("entries:\n"
                     "  - {from_khz: 7500, to_khz: 8200, label: Fest, service: Fester Funkdienst, assessment: allowed}\n"
                     "  - {from_khz: 7900, to_khz: 7950, label: Pirat, service: Piratensender, assessment: suspicious}\n"
                     "  - {from_khz: 7120, to_khz: 7124, label: Bake, service: Bake, assessment: allowed}\n", encoding="utf-8")
    c = copy.deepcopy(cfg)
    c["knowledge"]["frequency_list"] = str(liste)
    rng = np.random.default_rng(3)
    f = 7.0e6 + BIN * np.arange(int(1.2e6 / BIN))
    zt = [dt.datetime(2026, 11, 23, h, tzinfo=UTC) for h in range(24)]
    w = rng.normal(0, 1, (f.size, len(zt)))
    for fl in [7124.3e3, 7930e3, 8011.7e3, 7600.4e3, 7470e3]:
        w[np.argmin(np.abs(f - fl))] += 12
    k = _kontext(c, [zt[0]], traeger=[dauertraeger.tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), c)])
    k.raster_min = 60
    m = dauertraeger.pruefe(k)
    band = [x for x in m if "band" in x.kennzahlen]
    assert len(band) == 1 and "laut Frequenzliste Bake (Bake), zulässig" in band[0].text   # 0,3 kHz über dem Bereich: Toleranz
    rest = [x for x in m if "linien" in x.kennzahlen][0]
    assert rest.kennzahlen["frequenzliste"] == {"geprueft": True, "zulaessig": 2, "auffaellig": 1, "ohne_eintrag": 1}
    pirat = [x for x in rest.kennzahlen["linien"] if round(x["frequenz_khz"]) == 7930][0]
    assert [e["bezeichnung"] for e in pirat["frequenzliste"]] == ["Pirat", "Fest"]                    # schmalster zuerst
    assert "1 auffällig (7929,9 kHz), 1 ohne Eintrag (7470,0 kHz) – Nutzsignal oder Störer" in rest.text



def test_dauertraeger_nutzsignal_im_amateurfunkband_ohne_stoerbild(cfg, tmp_path):
    """Ab 0.4.0: zulässige Nutzung laut Frequenzliste (z. B. Datenstation) im Amateurfunkband ist kein Störer (relevant =
    False, kein Störbild) und belegt keinen Platz je Band; ein auffälliger Eintrag bleibt Störer-Kandidat."""
    import copy, types
    from enams.helfer import dauertraeger
    from enams.modell import Spektren
    from enams.stoerbilder import ist_stoerer
    liste = tmp_path / "frequenzliste.yaml"
    liste.write_text("entries:\n"
                     "  - {from_khz: 7047, to_khz: 7050, label: Datenstationen, service: Amateurfunk, assessment: allowed}\n"
                     "  - {from_khz: 7170, to_khz: 7190, label: Pirat, service: Piratensender, assessment: suspicious}\n",
                     encoding="utf-8")
    c = copy.deepcopy(cfg)
    c["knowledge"]["frequency_list"] = str(liste)
    rng = np.random.default_rng(5)
    f = 7.0e6 + BIN * np.arange(int(0.2e6 / BIN))                                    # 40 m
    zt = [dt.datetime(2026, 11, 23, h, tzinfo=UTC) for h in range(24)]
    w = rng.normal(0, 1, (f.size, len(zt)))
    for fl, hub in ((7048.5e3, 20), (7123.4e3, 12), (7180.2e3, 10)):                  # Nutzsignal am stärksten
        w[np.argmin(np.abs(f - fl))] += hub
    k = _kontext(c, [zt[0]], traeger=[dauertraeger.tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), c)])
    k.raster_min = 60
    m = dauertraeger.pruefe(k, max_per_band=1)
    katalog = {"SCHMALBANDIGER_DAUERTRAEGER": types.SimpleNamespace(art="stoerer")}
    nutz = [x for x in m if int(x.kennzahlen.get("frequenz_khz", 0)) == 7048]
    assert len(nutz) == 1 and nutz[0].kennzahlen["relevant"] is False and not ist_stoerer(nutz[0], katalog)
    assert nutz[0].text.endswith("laut Frequenzliste Datenstationen (Amateurfunk), zulässig; Nutzsignal, nicht relevant")
    einzeln = [x for x in m if "band" in x.kennzahlen and x.kennzahlen.get("relevant") is not False]
    assert [round(x.kennzahlen["frequenz_khz"]) for x in einzeln] == [7123]          # der eine Platz: stärkster Kandidat
    rest = [x for x in m if "linien" in x.kennzahlen]
    assert len(rest) == 1 and [round(x["frequenz_khz"]) for x in rest[0].kennzahlen["linien"]] == [7180]
    assert rest[0].kennzahlen["relevant"] is True and ist_stoerer(rest[0], katalog)  # auffällig: Störer-Kandidat


def test_dauertraeger_breites_signal_ist_kein_traeger(cfg):
    """Ab 0.4.0: Ein breites Signal, von dem nur die Spitze min_fraction erreicht (wie 1859 kHz, 10 Bins, 68-81 %), ist kein
    Träger; ein einzelner Träger und eng benachbarte Träger (4 Bins, wie 14335 kHz) bleiben erhalten."""
    from enams.helfer import dauertraeger
    from enams.modell import Spektren
    rng = np.random.default_rng(11)
    f = 1.8e6 + BIN * np.arange(int(0.2e6 / BIN))                                    # 160 m
    zt = [dt.datetime(2026, 11, 23, tzinfo=UTC) + dt.timedelta(minutes=30 * i) for i in range(48)]
    w = rng.normal(0, 1, (f.size, len(zt)))
    breit, einzel, gruppe = (int(np.argmin(np.abs(f - x))) for x in (1859.7e3, 1875e3, 1935.2e3))
    w[breit - 4:breit + 6, :36] += 22                                                # 10 Bins, 75 % der Messungen
    w[breit - 1:breit + 1, 36:40] += 22                                              # nur die Spitze: 83 %
    w[einzel] += 12
    w[gruppe:gruppe + 2] += 14                                                       # Spitze, 2 Bins über 80 %
    w[gruppe + 2:gruppe + 4, :34] += 12                                              # Nachbarn, 71 %
    k = _kontext(cfg, [zt[0]], traeger=[dauertraeger.tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), cfg)])
    k.raster_min = 30

    def frequenzen(**p):
        return sorted(int(x.kennzahlen["frequenz_khz"]) for x in dauertraeger.pruefe(k, **p) if "band" in x.kennzahlen)
    assert frequenzen() == [int(f[einzel] / 1e3), int(f[gruppe] / 1e3)]
    assert int(f[breit] / 1e3) in frequenzen(max_signal_width_bins=99)               # ohne die Prüfung: Fehlalarm wie bis 0.3.0


def test_frequenzliste_zuordnung():
    from enams.frequenzliste import lade, zuordnen
    from enams.konfig import WURZEL
    liste = lade(WURZEL / "wissen" / "frequenzliste.yaml")
    erwartet = {4279.4: "Seefunk", 6455.0: "Seefunk", 6215.8: "Seefunk Notfrequenz", 5498.6: "Flugfunk",
                7889.6: "Fester Funkdienst", 8128.6: "Fester Funkdienst/Seefunk", 13560.3: "ISM 13,56 MHz",
                27158.8: "ISM 27,12 MHz", 24998.8: "Zeitzeichen", 6933.2: "Piratensender"}
    assert {f: zuordnen(f, liste, 0.5)[0].bezeichnung for f in erwartet} == erwartet
    assert zuordnen(27158.8, liste)[1].bezeichnung == "CB-Funk"
    assert zuordnen(6933.2, liste)[0].auffaellig and zuordnen(3807.3, liste) == []



def test_frequenzliste_bandplan_nur_dauersendungen():
    """Bandplan IARU R1: Baken und der Abschnitt mit der nachgewiesenen Datenstation (80 m) sind zulässig; die übrigen
    Abschnitte für Datenstationen und für alle Betriebsarten nicht, damit örtliche Störer Kandidaten bleiben (Prüfung V03, Station 332, 14.–23.12.2026)."""
    from enams.frequenzliste import lade, zuordnen
    from enams.konfig import WURZEL
    liste = lade(WURZEL / "wissen" / "frequenzliste.yaml")
    assert [e.bezeichnung for e in zuordnen(3594.63, liste, 0.5)] == ["Datenstationen"]      # Digitalsignal, auch in Twente
    assert zuordnen(14100.0, liste)[0].bezeichnung == zuordnen(28210.0, liste)[0].bezeichnung == "Baken"
    for oertlich in (1874.98, 14335.18, 24960.38, 24961.29, 28288.29, 14091.0, 28123.2):     # örtliche Kandidaten aus V03
        assert zuordnen(oertlich, liste, 0.5) == []
    assert zuordnen(3610.0, liste) == [] and zuordnen(28260.0, liste) == []                  # alle Betriebsarten: kein Eintrag

def test_frequenzliste_fehlerhafter_eintrag(tmp_path):
    from enams.frequenzliste import lade
    p = tmp_path / "f.yaml"
    p.write_text("entries:\n  - {from_khz: 10, to_khz: 5, label: x, service: y, assessment: allowed}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="liegt über"):
        lade(p)
    p.write_text("entries:\n  - {from_khz: 1, to_khz: 5, label: x, service: y, assessment: gut}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="assessment"):
        lade(p)


def test_kammlinien_mit_luecken():
    from enams.helfer.dauertraeger import kammlinien
    f = np.array([1000e3, 1061e3, 1122e3, 1183e3, 1427e3, 1500e3])                     # 1427 = 7 · 61 kHz nach 1000
    assert kammlinien(f, 460.0, 3) == {0, 1, 2, 3, 4}

