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
    assert f[0].helfer == "tagesgang" and f[0].helfer_version == "0.3.4"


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


def _uhr(zeiten, von, bis, hub=6):
    """Level of a source that runs every day from von to bis (hours of local time, also across midnight)."""
    ort = [t.astimezone(BERLIN) for t in zeiten]
    return [10 + hub * ((o.hour + o.minute / 60 - von) % 24 < (bis - von) % 24) for o in ort]


def _taeglich(cfg, zeiten, pegel):
    """Findings of tagesgang with fixed times of day."""
    from enams.helfer import tagesgang
    return [f for f in tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel))) if f.kategorie == "WIEDERKEHRENDER_STOERER"]


@pytest.mark.parametrize("von, bis", [(21, 0), (0, 3), (22, 2), (23, 6), (8, 20), (6, 19), (17.5, 7), (8, 7)])
def test_tagesgang_fenster_zu_jeder_uhrzeit(cfg, von, bis):
    """The day is a ring: up to 0.2.0 windows that touch midnight and windows from 12 h on remained unnoticed."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)                                       # 01:00 local time on the first day
    f, = _taeglich(cfg, zeiten, _uhr(zeiten, von, bis))
    kz, uhr = f.kennzahlen, lambda h: f"{int(h):02d}:{round(h % 1 * 60):02d}"          # noqa: E731
    assert (kz["von"], kz["bis"], kz["tage_aktiv"], kz["tage"], len(f.spans)) == (uhr(von), uhr(bis), 5, 5, 5)
    assert kz["anstieg_db"] == pytest.approx(6, abs=0.3) and all(ja == n >= 4 for ja, n in (kz["beginn_scharf"], kz["ende_scharf"]))
    assert (f"(Absenkung {uhr(bis)}–{uhr(von)} Uhr)" in f.text) == ((bis - von) % 24 > 12)
    assert all(zeiten[0] <= a < b <= zeiten[-1] + dt.timedelta(minutes=10) for a, b in f.spans)   # only measured time


def test_tagesgang_fenster_an_einer_taeglichen_messluecke(cfg):
    """The day files of the device lack the last hour (23:00 UTC). A window across the gap is found; one that ends there is
    proven by its beginning alone."""
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 5) if t.hour != 23]
    ueber, = _taeglich(cfg, zeiten, _uhr(zeiten, 22, 6))
    assert (ueber.kennzahlen["von"], ueber.kennzahlen["bis"]) == ("22:00", "06:00")
    assert ueber.text.endswith("mit scharfen Kanten (Beginn 4 von 4, Ende 5 von 5)")    # first beginning before, last end after the data
    am_rand, = _taeglich(cfg, zeiten, _uhr(zeiten, 20.5, 0))
    assert (am_rand.kennzahlen["von"], am_rand.kennzahlen["bis"], am_rand.kennzahlen["ende_scharf"]) == ("20:30", "00:00", [0, 0])
    assert am_rand.text.endswith("mit scharfen Kanten (Beginn 5 von 5, Ende wegen einer Messlücke nicht prüfbar)")


def test_tagesgang_wechselnde_zeiten_und_untaetige_tage(cfg):
    """A source that people switch: times vary by 80 minutes, off on two of seven days. In the mean profile the edges are blurred
    (up to 0.2.0 no finding); the time ranges cover only the days on which it ran. Each day is compared with the pauses before
    and after, so it does not matter that the whole band is 5 dB higher from noon of the fourth day on."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 7)
    an = {23: (19.5, 22.5), 24: (20.5, 23.5), 25: (19.33, 23.0), 27: (20.0, 22.33), 29: (20.67, 23.67)}
    ort = [t.astimezone(BERLIN) for t in zeiten]
    pegel = [10 + 5 * ((o.day, o.hour) >= (26, 12)) + 6 * (o.day in an and an[o.day][0] <= o.hour + o.minute / 60 < an[o.day][1]) for o in ort]
    f, = _taeglich(cfg, zeiten, pegel)
    assert (f.kennzahlen["tage_aktiv"], f.kennzahlen["tage"]) == (5, 7) and "an 5 von 7 Tagen" in f.text
    assert [a.astimezone(BERLIN).day for a, _ in f.spans] == sorted(an) and not f.nicht_ausgewertet


@pytest.mark.parametrize("paare", [((6, 12), (18, 0)), ((6, 14), (16, 1)), ((6, 8), (10, 12), (14, 16))])
def test_tagesgang_mehrere_fenster_am_tag(cfg, paare):
    """The windows are separate even if the pause between them is shorter than they are, and each one is compared with the
    pauses alone, not with the other windows."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    funde = _taeglich(cfg, zeiten, np.max([_uhr(zeiten, *paar) for paar in paare], axis=0))
    assert [(f.kennzahlen["von"], f.kennzahlen["bis"], f.kennzahlen["tage_aktiv"]) for f in funde] == [
        (f"{a:02d}:00", f"{b:02d}:00", 5) for a, b in paare]


@pytest.mark.parametrize("teile, von, bis", [
    (((18, 22, 12), (22, 0, 4)), "18:00", "22:00"),                      # a weaker source right after it
    (((12, 12.3, 20), (14.3, 19.3, 6)), "14:20", "19:20"),               # a short burst two hours before it
    (((20, 0, 12), (0, 4, 8), (4, 12, 12)), "20:00", "12:00"),           # less strong for some time, but not off
], ids=["schulter", "kurzer_stoss", "schwankung"])
def test_tagesgang_grenzen_des_fensters(cfg, teile, von, bis):
    """What is not part of the window, and what is no pause: there the level drops by at least half of the height."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    f, = _taeglich(cfg, zeiten, np.max([_uhr(zeiten, *teil) for teil in teile], axis=0))
    assert (f.kennzahlen["von"], f.kennzahlen["bis"]) == (von, bis)


@pytest.mark.parametrize("tage, hub", [
    (7, lambda o, h: 6 * (o.day in (23, 25, 27, 29) and 18 <= h < 20)),                              # on four of seven days
    (3, lambda o, h: 6 * (o.day != 24 and 18 <= h < 20)),                                            # on two days
    (5, lambda o, h: 6 * (18 <= h < 18.3)),                                                          # for 20 minutes
    (5, lambda o, h: 8 * float(np.interp((h - 12) % 24, (5, 5.8, 18, 18.8), (0, 1, 1, 0)))),         # rises within 50 minutes
    (5, lambda o, h: 6 * (17 <= h < 21) if o.day == 23 or min(abs(h - 17), abs(h - 21)) > 0.6 else None),   # edges in gaps
], ids=["selten", "zwei_tage", "kurz", "allmaehlich", "kanten_in_luecken"])
def test_tagesgang_kein_taegliches_fenster(cfg, tage, hub):
    ort = [t.astimezone(BERLIN) for t in _zeiten(dt.date(2026, 11, 23), tage)]
    pegel = {o.astimezone(UTC): hub(o, o.hour + o.minute / 60) for o in ort}
    pegel = {t: 10 + x for t, x in pegel.items() if x is not None}
    assert _taeglich(cfg, list(pegel), list(pegel.values())) == []


def test_tagesgang_angebrochene_tage_verzerren_das_profil_nicht(cfg):
    """Three whole days and three of which only the hours around the window are measured: their median lies between both
    levels, in the mean profile the window would be 4.5 dB high instead of 6 dB."""
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 6) if (o := t.astimezone(BERLIN)).day < 26 or 17 <= o.hour < 21]
    f, = _taeglich(cfg, zeiten, _uhr(zeiten, 18, 20))
    assert f.kennzahlen["anstieg_db"] == pytest.approx(6, abs=0.3)


def test_tagesgang_kanten_nur_in_der_richtigen_richtung():
    """A window that begins where the source switches off and ends where it switches on has no sharp edges."""
    from enams.helfer import tagesgang
    from enams.zeitreihen import Bandreihe
    zeiten = _zeiten(dt.date(2026, 11, 23), 3)
    r = Bandreihe("80 m", 3.5e6, 3.8e6, zeiten, np.array(_uhr(zeiten, 20, 6), float))
    for von, dauer, scharf in ((20, 10, True), (6, 14, False)):
        tage = tagesgang.vorkommen(r, dt.time(von), dt.timedelta(hours=dauer), 6.0, np.ones(len(zeiten), bool), BERLIN,
                                   dt.timedelta(minutes=10), tagesgang.STANDARD)
        assert {v[kante] for v in tage for kante in ("beginn", "ende")} - {None} == {scharf}


def test_tagesgang_nur_der_beginn_ist_puenktlich(cfg):
    """As on 80 m in week 48: on every evening at the same time, off when people go to bed. Beginning and end count together."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 7)
    ende, ort = (22, 24.5, 22.33, 25, 23.33, 23.5, 21.5), [t.astimezone(BERLIN) for t in zeiten]
    pegel = [10 + 6 * (19.33 <= o.hour + o.minute / 60 < ende[min(o.day - 23, 6)] or o.hour + 24 + o.minute / 60 < ende[max(o.day - 24, 0)] and o.day > 23)
             for o in ort]
    f, = _taeglich(cfg, zeiten, pegel)
    beginn, ende = f.kennzahlen["beginn_scharf"], f.kennzahlen["ende_scharf"]
    assert f.kennzahlen["von"] == "19:20" and beginn == [7, 7] and ende[0] / ende[1] < 0.6 and f.kennzahlen["tage_aktiv"] == 7


def test_tagesgang_fenster_ueber_die_zeitumstellung(cfg):
    """The timer follows the clock: in the night of 2026-10-25 the window from 23:00 to 06:00 lasts eight hours."""
    zeiten = _zeiten(dt.date(2026, 10, 23), 5)
    f, = _taeglich(cfg, zeiten, _uhr(zeiten, 23, 6))
    assert (f.kennzahlen["von"], f.kennzahlen["bis"]) == ("23:00", "06:00")
    assert [(a.hour, b.hour) for a, b in f.spans] == [(0, 4), (21, 4), (21, 5), (22, 5), (22, 5)]


def test_tagesgang_beleuchtung_nur_einmal(cfg):
    """Lighting from sunset on: until a fixed time of the morning it is a finding of the dusk alone, not a window as well; a
    source around noon in the same band is one of its own. Until 23:00 the light is mostly off at night: no dusk-to-dawn
    source, but a window."""
    from enams.helfer import tagesgang
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)                                       # sunset 16:22 local time
    for paare, kategorien in ((((16.5, 6),), ["DAEMMERUNGSSTOERER"]), (((16.5, 23),), ["WIEDERKEHRENDER_STOERER"]),
                              (((16.5, 6), (10, 12)), ["DAEMMERUNGSSTOERER", "WIEDERKEHRENDER_STOERER"])):
        pegel = np.max([_uhr(zeiten, *paar) for paar in paare], axis=0)
        funde = tagesgang.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
        assert [f.kategorie for f in funde] == kategorien
    assert (funde[1].kennzahlen["von"], funde[1].kennzahlen["bis"]) == ("10:00", "12:00")


@pytest.mark.parametrize("sonne, hub, schwere, text", [
    ((5, 3, 4, 2, 1), (8, 12, 10, 6, 4), "info", "nicht nachweisbar stärker (r = 0,60 mit der Sonnenscheindauer an 5 Tagen, p = 0,175)"),
    ((1, 2, 3, 4), (4, 6, 8, 10), "warnung", "stärker (r = 1,00 mit der Sonnenscheindauer an 4 Tagen, p = 0,042)"),
    ((8, 8, 7, 6, 4, 2, 1, 0, 0, 2), (11, 12, 12, 11, 10, 8, 6, 5, 4, 4), "info", "nicht nachweisbar stärker (r = 0,88 mit"),
], ids=["zufall", "belegt", "ein_wetterwechsel"])
def test_tagesgang_photovoltaik_nicht_aus_zufall(cfg, sonne, hub, schwere, text):
    """Hours of sunshine and height of the daily rise. Five days in nearly the same order: one of six random orders fits as well
    (up to 0.2.0 r ≥ 0.4 was enough). Four days in the same order are significant. A single change of the weather within ten
    days counts like a single comparison, however well both match."""
    from enams.helfer import tagesgang
    from enams.referenz import sonnenhoehe
    zeiten = _zeiten(dt.date(2026, 11, 20), len(hub))
    pegel = [10 + hub[t.day - 20] * max(np.sin(np.radians(sonnenhoehe(t, 49.9, 11.6))), 0) / 0.33 for t in zeiten]
    wetter = _wetter([{"zeit": t, "sonnenschein": 60 * (8 <= t.hour < 8 + sonne[t.day - 20])} for t in zeiten[::6]])
    k = _kontext(cfg, zeiten, _band(zeiten, pegel), wetter=wetter)
    f, = tagesgang.pruefe(k)
    assert (f.kategorie, f.schwere) == ("SOLAR_WECHSELRICHTER", schwere) and text in f.text
    assert ("Photovoltaik" in f.text) == (schwere == "warnung")
    assert tagesgang.pruefe(k, min_r_irradiance=1.01)[0].schwere == "info"               # the strength counts as well


def test_rangtest_exakt_und_genaehert():
    """Few values: share of all orders (table values of Spearman's rank correlation). More values: like scipy, but with fewer
    independent values if both series change slowly."""
    from scipy.stats import spearmanr
    from enams.zeitreihen import rangtest
    tag, tage = dt.timedelta(days=1), _zeiten(dt.date(2026, 11, 1), 60)[::144]
    eins = lambda x, y: rangtest(tage[:len(x)], np.array(x), np.array(y), 3, tag, nur_gleichsinnig=True)   # noqa: E731
    assert [round(eins(range(len(y)), y)["p"], 4) for y in ([1, 2, 3, 4], [1, 2, 3, 5, 4], [1, 3, 2, 5, 4], [4, 3, 2, 1])] == [
        0.0417, 0.0417, 0.0667, 1.0]                                                     # r = 1, 0.9, 0.8, −1
    assert eins([0, 0, 0, 5], [1, 2, 3, 4])["p"] == 0.25                                   # sunshine only on the best of four days
    assert rangtest(tage[:4], np.arange(4), np.arange(4), 3, tag)["p"] == pytest.approx(2 / 24)    # both directions
    assert eins([3, 3, 3, 3], [1, 2, 3, 4]) is None
    rng = np.random.default_rng(1)
    x = rng.normal(size=60)
    y = x + rng.normal(0, 3, 60)
    ohne = rangtest(tage, x, y, 0, tag)
    assert ohne["n_eff"] == 60 and ohne["p"] == pytest.approx(spearmanr(x, y).pvalue)
    for richtung in ("greater", "less"):                                                 # one-sided
        e = rangtest(tage, x, y if richtung == "greater" else -y, 0, tag, nur_gleichsinnig=True)
        assert e["p"] == pytest.approx(spearmanr(x, y, alternative=richtung).pvalue)
    x, y = _glatt(rng, 60, 8), _glatt(rng, 60, 8)
    e = rangtest(tage, x, y, 7, tag)
    assert e["n_eff"] < 30 and e["p"] > spearmanr(x, y).pvalue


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


def _unruhig(zeiten, rng, stunden, db, sonst=0.2):
    """Level that scatters by db at the given hours (UTC) of every day and by sonst during the rest of the day."""
    return 10 + np.array([rng.normal(0, db if t.hour in stunden else sonst) for t in zeiten])


def test_streuung_vergleicht_dieselben_uhrzeiten(cfg):
    """A day measured from 14:50 on is compared with the evenings of the other days, not with whole days (from 0.3.0)."""
    from enams.helfer import streuung
    start = dt.datetime(2026, 12, 12, 14, 50, tzinfo=UTC)
    zeiten = [t for t in _zeiten(start.date(), 6) if t >= start]
    pegel = _unruhig(zeiten, np.random.default_rng(3), range(15, 24), 1.2)            # every evening is restless
    erster, *ganze = streuung.tageswerte(zeiten, pegel, 10, 36)
    assert erster.tag == start.date() and erster.vergleichstage == 6
    assert erster.streuung >= 2.5 * np.median([w.streuung for w in ganze])            # against whole days it would stand out
    assert streuung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel))) == []

    abend = np.array([t.date() == start.date() for t in zeiten])
    pegel[abend] = 10 + np.random.default_rng(4).normal(0, 4, abend.sum())            # clearly worse than the other evenings
    k = _kontext(cfg, zeiten, _band(zeiten, pegel))
    f = streuung.pruefe(k)
    assert streuung.pruefe(k, min_days=7) == []                                       # only six evenings to compare
    assert [x.spans for x in f] == [[(start, dt.datetime(2026, 12, 13, tzinfo=UTC))]]
    band = f[0].bereiche[0]
    assert band["streuung_db"] > 3 and 0.9 < band["typisch_db"] < 1.6                 # typical evening, whole days are at 0.3 dB
    assert "(Messungen 14:50–24:00 UTC)" in f[0].text and "denselben Uhrzeiten anderer Tage" in f[0].text
    assert "zu denselben Uhrzeiten" in f[0].gliederung[0]["text"]


def test_streuung_in_ruhiger_tageszeit(cfg):
    """The last day ends at 09:00: more scatter than in the other nights counts, even if every day is that restless later."""
    from enams.helfer import streuung
    ende = dt.datetime(2026, 12, 17, 9, tzinfo=UTC)
    zeiten = [t for t in _zeiten(dt.date(2026, 12, 12), 6) if t < ende]
    pegel = _unruhig(zeiten, np.random.default_rng(3), range(9, 24), 1.5)
    nacht = np.array([t.date() == ende.date() for t in zeiten])
    pegel[nacht] = 10 + np.random.default_rng(4).normal(0, 1.4, nacht.sum())
    *ganze, letzter = streuung.tageswerte(zeiten, pegel, 10, 36)
    assert letzter.streuung < 2.5 * np.median([w.streuung for w in ganze])            # against whole days it would be missed
    f = streuung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert [x.spans for x in f] == [[(dt.datetime(2026, 12, 17, tzinfo=UTC), ende)]] and "(Messungen 00:00–09:00 UTC)" in f[0].text


def test_streuung_bezug_nachgerechnet():
    """Reference recalculated without the matrix: partial first and last day, gap during a day, one day with few values."""
    from enams.helfer import streuung

    def tag(n, stunde=0, minute=0):
        return dt.datetime(2026, 11, 22 + n, stunde, minute, tzinfo=UTC)

    fehlt = [(tag(1), tag(1, 14, 50)), (tag(3, 8), tag(3, 12)), (tag(4, 5), tag(4, 23)), (tag(6, 7), tag(7))]
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 6) if not any(a <= t < b for a, b in fehlt)]
    pegel = np.random.default_rng(5).normal(10, 1, len(zeiten))
    pegel[200] = np.nan
    diffs = {}
    for i in range(1, len(zeiten)):
        if zeiten[i] - zeiten[i - 1] == dt.timedelta(minutes=10) and not np.isnan(pegel[i] - pegel[i - 1]):
            diffs.setdefault(zeiten[i].date(), {})[zeiten[i].time()] = pegel[i] - pegel[i - 1]

    def streuung_von(werte):
        return 1.4826 * np.median(np.abs(np.array(werte) - np.median(werte))) / np.sqrt(2)

    ergebnis = streuung.tageswerte(zeiten, pegel, 10, 36)
    assert [w.tag for w in ergebnis] == [d for d, x in diffs.items() if len(x) >= 36] and len(ergebnis) == 5
    for w in ergebnis:
        gleiche = [[x for uhr, x in tageszeiten.items() if uhr in diffs[w.tag]] for tageszeiten in diffs.values()]
        gleiche = [x for x in gleiche if len(x) >= 36]
        assert w.vergleichstage == len(gleiche)
        assert w.streuung == pytest.approx(streuung_von(list(diffs[w.tag].values())))
        assert w.typisch == pytest.approx(np.median([streuung_von(x) for x in gleiche]))
    assert (ergebnis[0].beginn, ergebnis[0].ende) == (tag(1, 14, 50), tag(2))
    assert (ergebnis[1].beginn, ergebnis[1].ende) == (tag(2), tag(3))
    assert (ergebnis[-1].beginn, ergebnis[-1].ende) == (tag(6), tag(6, 7))


def test_streuung_mit_anderem_messraster():
    """A step that does not divide the day (7 min) and a grid that does not start at 00:00: exact measuring times."""
    from enams.helfer import streuung
    rng = np.random.default_rng(5)
    zeiten = _zeiten(dt.date(2026, 11, 23), 3, raster_min=7)                          # last measurements 23:55, 23:57, 23:52
    w = streuung.tageswerte(zeiten, rng.normal(10, 1, len(zeiten)), 7, 36)
    assert [x.vergleichstage for x in w] == [3, 3, 3]
    assert [f"{x.ende:%d. %H:%M}" for x in w] == ["24. 00:00", "25. 00:00", "25. 23:59"]
    versetzt = [t + dt.timedelta(minutes=5) for t in _zeiten(dt.date(2026, 11, 23), 3)[89:]]                # from 14:55 on
    w = streuung.tageswerte(versetzt, rng.normal(10, 1, len(versetzt)), 10, 36)
    assert [f"{x.beginn:%d. %H:%M}" for x in w] == ["23. 14:55", "24. 00:05", "25. 00:05"] and w[0].vergleichstage == 3


def test_streuung_ohne_vergleichbare_tage(cfg):
    """Three days without common times of day: neither a finding nor "no finding", the period counts as too short."""
    from enams.helfer import streuung
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 3) if (t.hour >= 14) == (t.day == 23)]                # evening, morning, morning
    pegel = np.full(len(zeiten), 10.0)
    abend = np.array([t.day == 23 for t in zeiten])
    pegel[abend] += np.random.default_rng(3).normal(0, 5, abend.sum())
    k = _kontext(cfg, zeiten, _band(zeiten, pegel))
    assert streuung.pruefe(k) == []
    assert k.nicht_geprueft["ERHOEHTE_STREUUNG"] == "zu kurzer Zeitraum: Tage mit genug Messwerten zu denselben Uhrzeiten 2, nötig 3"
    ganz = _zeiten(dt.date(2026, 11, 23), 3)
    k = _kontext(cfg, ganz, _band(ganz, np.full(len(ganz), 10.0)))
    assert streuung.pruefe(k) == [] and not k.nicht_geprueft


def _springend(zeiten, *stufen, sonst=0.0):
    """Quiet level (scatter sonst) that jumps up and down with every measurement in the given parts (from, to, height in dB)."""
    pegel = 10 + np.random.default_rng(3).normal(0, sonst, len(zeiten))
    for von, bis, hub in stufen:
        for i, t in enumerate(zeiten):
            if von <= t < bis:
                pegel[i] = 10 + hub * (-1) ** i
    return pegel


def _utc(tag, stunde=0, minute=0):
    return dt.datetime(2026, 11, tag, stunde, minute, tzinfo=UTC)


def test_streuung_unruhe_weniger_stunden(cfg):
    """Six restless hours hardly change the value of the day; the check of sections finds them with begin and end (from 0.3.0)."""
    from enams.helfer import streuung
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    pegel = _springend(zeiten, (_utc(25, 12), _utc(25, 18), 4))
    assert max(w.streuung for w in streuung.tageswerte(zeiten, pegel, 10, 36)) < 0.1
    k = _kontext(cfg, zeiten, _band(zeiten, pegel))
    f = streuung.pruefe(k)
    assert [(x.kategorie, x.spans) for x in f] == [("ERHOEHTE_STREUUNG", [(_utc(25, 12), _utc(25, 18))])]
    band = f[0].bereiche[0]
    assert band["streuung_db"] == pytest.approx(1.4826 * 8 / np.sqrt(2), abs=0.2) and band["typisch_db"] < 0.2    # jumps of 8 dB
    assert "am 25.11. etwa von 12:00 bis 18:00 UTC" in f[0].text and "denselben Uhrzeiten anderer Tage" in f[0].text
    assert "Gewitter" not in f[0].text                                                # 80 m, but most of it in daylight
    for aus in ({"section_hours": 0}, {"section_factor": 999}, {"min_days": 6}, {"min_db": 9}):
        assert streuung.pruefe(k, **aus) == []
    assert [x.spans for x in streuung.pruefe(k, section_hours=0.3, min_pairs=1)] == [f[0].spans]      # sections of two measurements


def test_streuung_unruhe_ueber_mitternacht(cfg):
    """One finding across midnight; on low bands natural causes are possible at night, so it is not rated as a source."""
    from enams.helfer import streuung
    from enams.stoerbilder import ist_stoerer
    from enams.wissen import lade_katalog
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    pegel = _springend(zeiten, (_utc(25, 21), _utc(26, 3), 4))
    gegenueber = {**STANDORT, "lon": STANDORT["lon"] - 180}                           # there it is daytime
    for lo_hz, standort, nachts in ((3.5e6, STANDORT, True), (7.0e6, STANDORT, True), (10.1e6, STANDORT, False),
                                    (18.1e6, STANDORT, False), (3.5e6, gegenueber, False), (3.5e6, None, False)):
        f = streuung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel, lo_hz=lo_hz), standort=standort))
        assert [x.spans for x in f] == [[(_utc(25, 21), _utc(26, 3))]]
        assert "etwa vom 25.11. 21:00 bis 26.11. 03:00 UTC" in f[0].text
        assert ("auf diesem Band auch natürliche Ursachen möglich, etwa ferne Gewitter; deshalb nicht als Störer gewertet"
                in f[0].text) == nachts and len(f[0].gliederung) == 2 + nachts
        assert f[0].relevant is (False if nachts else None) and ist_stoerer(f[0], katalog) != nachts


def test_streuung_nur_nachts(cfg):
    """Restless almost only in the dark: at most a quarter of the time by daylight (sun up from about 06:40 to 15:20 UTC), or
    hardly restless there. The second rule is for whole days, which can stand out just because of their two nights."""
    from enams.helfer import streuung
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)

    def funde(*stufen, baender=(3.5e6,), zeiten=zeiten):
        pegel = _springend(zeiten, *stufen, sonst=0.2)
        f = streuung.pruefe(_kontext(cfg, zeiten, [s for lo in baender for s in _band(zeiten, pegel, lo_hz=lo)]))
        return [(x.relevant is not False, x.spans[0], x.text) for x in f]

    for von, bis, stoerer in ((14, 22, False), (12, 20, True), (25, 32, False), (26, 34, True)):          # until 08:00 and 10:00
        (relevant, bereich, _), = funde(tuple(_utc(25) + dt.timedelta(hours=h) for h in (von, bis)) + (4,))
        assert relevant is stoerer and bereich[1] - bereich[0] >= dt.timedelta(hours=bis - von, minutes=-10)

    naechte, tag = ((_utc(25), _utc(25, 7), 4), (_utc(25, 16), _utc(26), 4)), (_utc(25), _utc(26))
    (relevant, bereich, text), = funde(*naechte)
    assert (relevant, bereich) == (False, tag) and "schwankt am 25.11. nachts stark" in text
    for hub, stoerer in ((0.3, False), (1.5, True)):                                                      # and by day in between
        (relevant, bereich, text), = funde(*naechte, (_utc(25, 7), _utc(25, 16), hub))
        assert (relevant, bereich) == (stoerer, tag) and ("nachts" in text.lower()) is not stoerer

    unten, oben = sorted(funde(*naechte, baender=(3.5e6, 7.0e6, 18.1e6)))                                 # one finding each
    assert unten[:2] == (False, tag) and "(3,50–3,51 MHz" in unten[2] and ", 7,00–7,01 MHz" in unten[2] and "auf diesen Bändern" in unten[2]
    assert oben[:2] == (True, tag) and "(18,10–18,11 MHz" in oben[2]

    ab = [t for t in zeiten if t >= _utc(23, 14, 50)]                                                     # an evening is no whole day
    (relevant, bereich, text), = funde((_utc(23, 14, 50), _utc(24), 4), zeiten=ab)
    assert (relevant, bereich) == (False, (_utc(23, 14, 50), _utc(24))) and "(Messungen 14:50–24:00 UTC) nachts" in text


def test_streuung_tag_und_abschnitt(cfg):
    """A day that stands out as a whole is not reported again; other days of the band and other bands are still checked. Each
    part of a band that is restless on its own is one finding."""
    from enams.helfer import streuung
    zeiten = _zeiten(dt.date(2026, 11, 23), 6)
    pegel = _springend(zeiten, (_utc(27, 16), _utc(27, 22), 4))
    tag = np.array([t.date() == dt.date(2026, 11, 25) for t in zeiten])
    pegel[tag] = 10 + np.random.default_rng(3).normal(0, 3, tag.sum())
    zweimal = _springend(zeiten, (_utc(25, 16), _utc(25, 22), 4), (_utc(27, 2), _utc(27, 8), 4))
    k = _kontext(cfg, zeiten, _band(zeiten, pegel) + _band(zeiten, zweimal, lo_hz=18.1e6))
    assert sorted((x.von_mhz, x.spans[0]) for x in streuung.pruefe(k)) == [
        (3.5, (_utc(25), _utc(26))), (3.5, (_utc(27, 16), _utc(27, 22))),
        (18.1, (_utc(25, 16), _utc(25, 22))), (18.1, (_utc(27, 2), _utc(27, 8)))]
    assert [x.spans for x in streuung.pruefe(k, section_factor=999)] == [[(_utc(25), _utc(26))]]      # whole days have their own factor


def test_streuung_beginn_und_ende(cfg):
    """What counts as a large jump lies between the typical and the measured scatter: a weak prelude does not belong to the
    range, a weaker end does. Next to a gap the range reaches to the last measurement."""
    from enams.helfer import streuung
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    pegel = _springend(zeiten, (_utc(25, 12), _utc(25, 14), 0.5), (_utc(25, 14), _utc(25, 19), 4), (_utc(25, 19), _utc(25, 20), 1), sonst=0.3)
    f = streuung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    assert [x.spans for x in f] == [[(_utc(25, 14), _utc(25, 19, 50))]]              # the last jump back is only 1 dB
    for luecke in ((_utc(25, 8), _utc(25, 12)), (_utc(25, 18), _utc(25, 22))):
        rest = [t for t in zeiten if not luecke[0] <= t < luecke[1]]
        pegel = _springend(rest, (_utc(25, 12), _utc(25, 18), 4))
        f = streuung.pruefe(_kontext(cfg, rest, _band(rest, pegel)))
        assert [x.spans for x in f] == [[(_utc(25, 12), _utc(25, 18))]]


def test_streuung_nur_nachts_gemessen(cfg):
    """Three nights measured from 20:00 to 04:00: no day has enough values, but the nights can be compared with each other."""
    from enams.helfer import streuung
    naechte = [t for t in _zeiten(dt.date(2026, 11, 23), 6) if any(_utc(d, 20) <= t < _utc(d + 1, 4) for d in (23, 25, 27))]
    pegel = np.full(len(naechte), 10.0)
    dritte = np.array([t >= _utc(27) for t in naechte])
    pegel[dritte] += np.random.default_rng(3).normal(0, 4, dritte.sum())
    assert streuung.tageswerte(naechte, pegel, 10, 36) == []
    k = _kontext(cfg, naechte, _band(naechte, pegel))
    f = streuung.pruefe(k)
    assert len(f) == 1 and f[0].spans[0][0] >= _utc(27, 20) and f[0].spans[0][1] <= _utc(28, 4)
    assert not k.nicht_geprueft
    nur_tage, ganz = {**cfg, "streuung": {**cfg["streuung"], "section_hours": 0}}, _zeiten(dt.date(2026, 11, 23), 3)
    k = _kontext(nur_tage, naechte, _band(naechte, pegel))
    assert streuung.pruefe(k) == [] and "Uhrzeiten 0, nötig 3" in k.nicht_geprueft["ERHOEHTE_STREUUNG"]
    k = _kontext(nur_tage, ganz, _band(ganz, np.full(len(ganz), 10.0)))
    assert streuung.pruefe(k) == [] and not k.nicht_geprueft
    zwei = [t for t in naechte if t < _utc(27)]
    k = _kontext(cfg, zwei, _band(zwei, pegel[:len(zwei)]))
    assert streuung.pruefe(k) == [] and "Uhrzeiten 2, nötig 3" in k.nicht_geprueft["ERHOEHTE_STREUUNG"]


def test_streuung_abschnitte_nachgerechnet():
    """Sections recalculated without the matrix, with gaps and a step of 20 min: values, comparable days and places."""
    from enams.helfer import streuung
    fehlt = [(_utc(23), _utc(23, 14, 40)), (_utc(24, 22), _utc(25, 1)), (_utc(26, 7), _utc(26, 11)),
             (_utc(24, 7), _utc(24, 8, 20)), (_utc(28, 9), _utc(28, 10, 20))]             # equally long, at different times
    zeiten = [t for t in _zeiten(dt.date(2026, 11, 23), 6, raster_min=20) if not any(a <= t < b for a, b in fehlt)]
    pegel = np.random.default_rng(5).normal(10, 1, len(zeiten))
    schritt = dt.timedelta(minutes=20)
    diffs = {t: pegel[i] - pegel[i - 1] for i, t in enumerate(zeiten) if i and t - zeiten[i - 1] == schritt}

    def streuung_von(werte):
        return 1.4826 * np.median(np.abs(np.array(werte) - np.median(werte))) / np.sqrt(2)

    erwartet = {}
    for n in range(6 * 24 // 2):                                                      # every 2 h
        beginn = _utc(23) + dt.timedelta(hours=2 * n)
        da = [i for i in range(24) if beginn + i * schritt in diffs]
        je_tag = [[diffs[t] for t in (beginn + dt.timedelta(days=d) + i * schritt for i in da) if t in diffs] for d in range(-6, 7)]
        werte = [streuung_von(x) for x in je_tag if len(x) >= 18]
        if len(da) >= 18:
            erwartet[6 * n] = (streuung_von(je_tag[6]), np.median(werte), len(werte))
    ergebnis = streuung.abschnitte(streuung.differenzen(zeiten, pegel, 20)[0], 24, 6, 18)
    assert [a.von for a in ergebnis] == list(erwartet) and len(erwartet) > 50
    for a in ergebnis:
        assert (a.streuung, a.typisch, a.vergleichstage) == pytest.approx(erwartet[a.von])
    pegel = _springend(zeiten, (_utc(27, 10), _utc(27, 16), 4), sonst=0.2)
    f = streuung.unruhige_zeiten(zeiten, pegel, 20, {**streuung.STANDARD, "min_pairs": 18}, set())
    assert [(w.beginn, w.ende) for w in f] == [(_utc(27, 10), _utc(27, 16))]


def test_streuung_kern():
    """Part in which the large values outnumber the others the most, compared with all possible parts."""
    from enams.helfer import streuung
    rng = np.random.default_rng(1)
    for _ in range(300):
        x = rng.choice([0.0, 2.0, np.nan], rng.integers(1, 12), p=[0.45, 0.45, 0.1])
        x[rng.integers(0, len(x))] = 2.0
        punkte = np.where(np.isnan(x), 0, np.where(x > 1, 1, -1))
        i, j = streuung.kern(x, 1)
        assert x[i] == x[j] == 2.0
        assert punkte[i:j + 1].sum() == max(punkte[a:b].sum() for a in range(len(x)) for b in range(a + 1, len(x) + 1))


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


def _stufen(cfg, zeiten, hub):
    """Findings of the helper for a level with a daily course of ±2 dB plus hub(t) dB, and their rated pictures."""
    from enams.helfer import sprung
    from enams.stoerbilder import bewerte, bilde
    from enams.wissen import lade_katalog
    pegel = [10 + 2 * np.sin(2 * np.pi * (t.hour * 60 + t.minute) / 1440) + hub(t) for t in zeiten]
    merkmale = sprung.pruefe(_kontext(cfg, zeiten, _band(zeiten, pegel)))
    for nr, f in enumerate(merkmale, 1):
        f.nr = nr
    bilder = bilde(merkmale, lade_katalog(WURZEL / cfg["knowledge"]["catalog"]), zeiten, cfg)
    bewerte(bilder, lambda lo, hi: dict(zip(zeiten, pegel)), zeiten, 10)
    return merkmale, bilder


def test_sprung_zeitbereich_ist_die_zeit_mit_dem_hoeheren_pegel(cfg):
    """That time counts for the priority: after a rise, but before a fall (decision of 2026-12-25) and again from the return
    on. Until 0.2.2 only the measurement at the step counted, and the priority was 0."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 6)
    a, e = zeiten[0], zeiten[-1] + dt.timedelta(minutes=10)
    t0, t1 = dt.datetime(2026, 11, 25, 12, tzinfo=UTC), dt.datetime(2026, 11, 28, 6, tzinfo=UTC)
    aus = "Abschaltung, Reparatur oder Änderung am Messaufbau?"
    for hoch, verlauf, folgerung in (
            ([(t0, e)], "steigt ab 25.11. 12:00 UTC um 6,0 dB und bleibt so bis zum Ende des Zeitraums",
             ["neues Gerät, Defekt oder Änderung am Messaufbau?"]),
            ([(a, t0)], "sinkt ab 25.11. 12:00 UTC um 6,0 dB und bleibt so bis zum Ende des Zeitraums",
             ["Störer vermutlich davor (seit Beginn des Zeitraums) aktiv", aus]),
            ([(a, t0), (t1, e)],                                                                   # return 18 h before the end
             "sinkt ab 25.11. 12:00 UTC um 6,0 dB und bleibt so bis 28.11. 05:50 UTC, danach wieder auf dem Pegel davor",
             ["Störer vermutlich davor (seit Beginn des Zeitraums) und ab der Rückkehr aktiv", aus])):
        (f,), (bild,) = _stufen(cfg, zeiten, lambda t: 6 * any(v <= t < w for v, w in hoch))        # noqa: B023
        assert f.spans == hoch and f"Pegel {verlauf} (an 100 % der " in f.text
        assert f.text.endswith(" – ".join(folgerung)) and [p["text"] for p in f.gliederung][3:] == folgerung
        stunden = sum((w - v).total_seconds() for v, w in hoch) / 3600
        assert (bild.dauer_h, bild.prioritaet_dbh) == (stunden, pytest.approx(6 * stunden, rel=0.05))


def test_sprung_an_und_wieder_aus(cfg):
    """Rise and fall are both lasting steps and name the same time; the picture counts it once."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 9)
    t0, t1 = dt.datetime(2026, 11, 25, 9, tzinfo=UTC), dt.datetime(2026, 11, 29, 15, tzinfo=UTC)
    merkmale, (bild,) = _stufen(cfg, zeiten, lambda t: 6 * (t0 <= t < t1))
    assert [(f.kennzahlen["stufe_db"] > 0, f.spans) for f in merkmale] == [(True, [(t0, t1)]), (False, [(t0, t1)])]
    assert "Störer vermutlich davor (seit 25.11. 09:00 UTC) aktiv" in merkmale[1].text
    assert (bild.dauer_h, bild.prioritaet_dbh) == (102.0, pytest.approx(612, rel=0.05))


def test_sprung_zwei_stufen_nacheinander(cfg):
    """Two rises or two falls in a row: each step names the section with its higher level, up to the next (previous) step."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 9)
    a, e = zeiten[0], zeiten[-1] + dt.timedelta(minutes=10)
    t0, t1 = dt.datetime(2026, 11, 26, 9, tzinfo=UTC), dt.datetime(2026, 11, 28, 15, tzinfo=UTC)
    for vorzeichen, spans in ((1, [[(t0, t1)], [(t1, e)]]), (-1, [[(a, t0)], [(t0, t1)]])):
        merkmale, bilder = _stufen(cfg, zeiten, lambda t: 6 * vorzeichen * ((t >= t0) + (t >= t1)))   # noqa: B023
        assert [f.spans for f in merkmale] == spans and [len(b.merkmale) for b in bilder] == [2]


@pytest.mark.parametrize("beginn", [False, True])
def test_sprung_hoher_pegel_unter_24_h_ist_ereignis(cfg, beginn):
    """Like 160 m on 6 and 7 December 2026: high for 20 h, for the most part of a section of 24 h. Until 0.2.2 the end (or the
    beginning) of such an event was reported as a lasting step; it belongs to the helper aenderung."""
    zeiten = _zeiten(dt.date(2026, 11, 23), 7)
    t0 = dt.datetime(2026, 11, 26, 6, tzinfo=UTC)
    t1 = t0 + dt.timedelta(hours=20)
    rand = t1 + dt.timedelta(hours=4) if beginn else t0 - dt.timedelta(hours=4)                      # small step 24 h apart
    assert _stufen(cfg, zeiten, lambda t: 12 * (t0 <= t < t1) + 2 * ((t >= rand) == beginn)) == ([], [])


def test_sprung_ende_nach_mehrheit():
    """A fall that is no confirmed step ends the time after a rise nevertheless, also shortly before the end of the data;
    single outliers change nothing, and a level goes on after a gap of less than 24 h."""
    from enams.helfer.sprung import anhaltend, zeitbereich
    zeiten = _zeiten(dt.date(2026, 11, 23), 7)
    res = np.zeros(len(zeiten))
    res[200:500], res[[250, 251, 252]], res[[600, 601]] = 5, 0, 5
    s = {"stufe_db": 5.0, "index": 200, "mitte": 2.5, "davor": 200}
    for grenze, ende in ((len(zeiten), 500), (512, 500), (511, 511)):                 # back for 2 h or more: that is the end
        x = zeitbereich(res, zeiten, s, grenze, 12, 144)
        assert (x["aktiv"], x["bis"], x["zurueck"]) == ([(zeiten[200], zeiten[ende - 1])], zeiten[ende - 1], ende < grenze)
        assert not x["bis_ende"]
    x = zeitbereich(-res, zeiten, {**s, "stufe_db": -5.0, "mitte": -2.5}, len(zeiten), 12, 144)
    assert x["aktiv"] == [(zeiten[0], zeiten[199]), (zeiten[500], zeiten[-1])] and x["seit_beginn"] and x["zurueck"]
    res[800:] = 5                                                                  # after the return the high level ends again
    x = zeitbereich(-res, zeiten, {**s, "stufe_db": -5.0, "mitte": -2.5}, len(zeiten), 12, 144)
    assert x["aktiv"] == [(zeiten[0], zeiten[199]), (zeiten[500], zeiten[799])]
    assert anhaltend(np.array([], bool), 144) == 0 == anhaltend(np.array([False, True, False]), 144)
    hoch = np.repeat([True, False, True], [150, 143, 400])
    assert (anhaltend(hoch, 143), anhaltend(hoch, 144)) == (150, 693)                               # 24 h low end the time


def test_sprung_in_diagrammen_an_stufe_und_rueckkehr(cfg):
    """The weekly comparison marks where the level changes; ranges of a day or more would get no mark there."""
    from enams.bericht.diagramme import _marken
    zeiten = _zeiten(dt.date(2026, 11, 23), 6)
    t0, t1 = dt.datetime(2026, 11, 26, 12, tzinfo=UTC), dt.datetime(2026, 11, 28, 18, tzinfo=UTC)
    (f,), (bild,) = _stufen(cfg, zeiten, lambda t: 6 * (t0 <= t < t1))
    m = dt.timedelta(minutes=10)
    wechsel = [(t0, t0 + m), (t1 - m, t1)]
    assert f.spans == [(t0, t1)]
    assert [x[:2] for x in _marken([f, bild], 3.4e6, 3.6e6)] == [("1", wechsel), ("A", wechsel)]
    del f.kennzahlen["zeitpunkt"]
    assert _marken([f], 3.4e6, 3.6e6)[0][1] == f.spans


def _neben_dem_band(spektren, unter, ueber=None):
    """Noise beside the band of _band per day, as nachbarpegel delivers it: one level per measurement below and above."""
    beide = np.array([unter, unter if ueber is None else ueber], float)
    grenzen = np.cumsum([0, *(len(sp.zeiten_utc) for sp in spektren)])
    return [{"zeiten": sp.zeiten_utc, "bereiche": {(round(sp.frequenzen_hz[0]), round(sp.frequenzen_hz[-1])): beide[:, a:e]}}
            for sp, a, e in zip(spektren, grenzen, grenzen[1:])]


TAGE_9 = _zeiten(dt.date(2026, 12, 14), 9)
CONTEST = np.array([dt.datetime(2026, 12, 19, 5, tzinfo=UTC) <= t < dt.datetime(2026, 12, 20, 14, tzinfo=UTC) for t in TAGE_9])
QUELLE = np.array([t >= dt.datetime(2026, 12, 17, 9, tzinfo=UTC) for t in TAGE_9])
TAGESGANG = 10 + 2 * np.sin(2 * np.pi * np.array([t.hour * 60 + t.minute for t in TAGE_9]) / 1440)


def _sprung_mit_nachbarn(cfg, im_band, unter, ueber=None, **parameter):
    from enams.helfer import sprung
    spektren = _band(TAGE_9, TAGESGANG + im_band)
    ueber = None if ueber is None else TAGESGANG[::-1] + ueber
    return sprung.pruefe(_kontext(cfg, TAGE_9, spektren, nachbarn=_neben_dem_band(spektren, TAGESGANG + unter, ueber)), **parameter)


def test_sprung_funkbetrieb_im_band_ist_kein_stoerer(cfg):
    """Like 40 m at DR4W during the 9A DX Contest on 19 and 20 December 2026: the level in the band is higher for 33 h, the
    noise beside it is not. The same course with the noise beside it is a source; without data beside it stays unchecked."""
    from enams.helfer import sprung
    assert _sprung_mit_nachbarn(cfg, 6 * CONTEST, 0 * CONTEST) == []
    an, aus = _sprung_mit_nachbarn(cfg, 6 * CONTEST, 5 * CONTEST, 3 * CONTEST)
    assert [f.kennzahlen["stufe_db"] for f in (an, aus)] == pytest.approx([6, -6], abs=0.3)
    assert [f.kennzahlen["daneben_db"] for f in (an, aus)] == pytest.approx([4, -4], abs=0.3)                 # mean of both sides
    ohne = sprung.pruefe(_kontext(cfg, TAGE_9, _band(TAGE_9, TAGESGANG + 6 * CONTEST)))
    assert [(f.text, f.spans) for f in ohne] == [(f.text, f.spans) for f in (an, aus)]
    assert not any("daneben_db" in f.kennzahlen for f in ohne)


@pytest.mark.parametrize("richtung", [1, -1])
def test_sprung_nachbarvergleich_schwelle_und_richtung(cfg, richtung):
    """At least 40 % of the step in the same direction, also for a fall."""
    stufe = richtung * 6 * QUELLE
    assert [len(_sprung_mit_nachbarn(cfg, stufe, anteil * stufe)) for anteil in (0.45, 0.35, -1.0)] == [1, 0, 0]
    assert len(_sprung_mit_nachbarn(cfg, stufe, 0.45 * stufe, beside_min_fraction=0.5)) == 0


def test_sprung_nachbarvergleich_mit_fehlenden_daten(cfg):
    """One side without data (edge of the measuring range): the other side decides. Neither side: no comparison."""
    stufe, leer = 6 * QUELLE, np.full(len(TAGE_9), np.nan)
    assert len(_sprung_mit_nachbarn(cfg, stufe, leer, stufe)) == 1 and _sprung_mit_nachbarn(cfg, stufe, leer, 0 * stufe) == []
    f, = _sprung_mit_nachbarn(cfg, stufe, leer, leer)
    assert "daneben_db" not in f.kennzahlen
    luecke = np.where(np.arange(len(TAGE_9)) % 5 == 1, np.nan, 0.0)                               # masked measurements
    f, = _sprung_mit_nachbarn(cfg, stufe + luecke, stufe + luecke)
    assert f.kennzahlen["daneben_db"] == pytest.approx(6, abs=0.3) and f.spans[0][1] == TAGE_9[-1] + dt.timedelta(minutes=10)


def test_sprung_contest_begrenzt_keine_echte_quelle(cfg):
    """A source from 17 December on and a contest two days later: the source lasts until the end of the data, not until the
    contest, and the larger steps of the contest take none of the places per band."""
    ende = TAGE_9[-1] + dt.timedelta(minutes=10)
    for parameter in ({}, {"max_jumps": 1}):
        f, = _sprung_mit_nachbarn(cfg, 5 * QUELLE + 8 * CONTEST, 5 * QUELLE, **parameter)
        assert f.spans == [(dt.datetime(2026, 12, 17, 9, tzinfo=UTC), ende)] and "bis zum Ende des Zeitraums" in f.text


@pytest.mark.testdaten
def test_sprung_kommandozeile_liest_das_rauschen_daneben(cfg):
    """The noise beside a range given on the command line is read as well, and its entry fits the first and last bin of the band."""
    from conftest import TESTDATEN
    from enams.bericht.kontext import lade as lade_kontext
    from enams.tagesauszug import nachbarreihe
    from enams.zeitreihen import bandpegel
    k = lade_kontext(TESTDATEN, [dt.date(2026, 11, 28)], cfg, {"7–7.2 MHz": (7.0e6, 7.2e6)})
    r, = bandpegel(k.spektren, cfg)
    assert r.name == "40 m" and np.isfinite(nachbarreihe(k.nachbarn, r.lo_hz, r.hi_hz, r.zeiten)).all()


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


def test_wetterbezug_findet_schauer_von_einer_stunde(cfg):
    """From the answer of Bright Sky, which gives the rain of an hour with the time stamp at its end, to the finding."""
    import json
    from enams.helfer import wetterbezug
    from enams.quellen.wetter import parse_brightsky
    zeiten = _zeiten(dt.date(2026, 11, 23), 5)
    regen = np.arange(-1, 120) % 11 == 4                             # hour before the first one, then hour by hour: 11 showers
    antwort = {"weather": [{"timestamp": (zeiten[0] + dt.timedelta(hours=i)).isoformat(), "precipitation": float(r)}
                           for i, r in enumerate(regen)]}
    w = parse_brightsky(json.dumps(antwort).encode(), zeiten[0].date(), zeiten[-1].date())
    f, = wetterbezug.pruefe(_kontext(cfg, zeiten, _band(zeiten, [10 + 5 * regen[1 + i // 6] for i in range(len(zeiten))]), wetter=w))
    b, = f.kennzahlen["befunde"]
    assert (b["groesse"], b["stunden"]) == ("Niederschlag", 11) and b["differenz_db"] == pytest.approx(5, abs=0.2)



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
    assert [x.von_mhz for x in f] == [pytest.approx(3.5, abs=0.01)]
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

def test_dauertraeger_ohne_rundfunk_und_ft8(cfg):
    from enams.helfer import dauertraeger
    from enams.tagesauszug import tageslinien
    from enams.modell import Spektren
    rng = np.random.default_rng(7)
    f = 7.0e6 + BIN * np.arange(int(1.2e6 / BIN))                                    # 7,0–8,2 MHz
    tage = []
    for d in range(3):
        zt = [dt.datetime(2026, 11, 23 + d, h, tzinfo=UTC) for h in range(24)]
        w = rng.normal(0, 1, (f.size, len(zt)))
        for fl in [7123.4e3, 7075.5e3, 7300e3, 8011.7e3] + [7500e3 + 20e3 * n for n in range(6)]:
            w[np.argmin(np.abs(f - fl))] += 12                                           # Linien (Einzellinien neben dem Kammraster)
        tage.append(tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), cfg))
    kamm = {"abstand_khz": 20.0, "von_mhz": 7.5, "bis_mhz": 7.6, "beginn_utc": "2026-11-23T00:00:00+00:00", "messungen": 72,
            "linien_hz": 7500e3 + 20e3 * np.arange(6)}
    k = _kontext(cfg, [dt.datetime(2026, 11, 23, tzinfo=UTC)], traeger=tage, raster_kaemme=[kamm])
    k.raster_min = 60
    m = dauertraeger.pruefe(k)
    einzeln = [x for x in m if "band" in x.kennzahlen]
    assert [(x.kennzahlen["band"], round(x.kennzahlen["frequenz_khz"])) for x in einzeln] == [("40 m", 7123)]
    rest = [x for x in m if "linien" in x.kennzahlen]
    assert len(rest) == 1 and sorted(round(x["frequenz_khz"]) for x in rest[0].kennzahlen["linien"]) == \
        [7500, 7520, 7540, 7560, 7580, 7600, 8012]                                       # Rundfunk und FT8 nicht
    assert "6 davon auf dem Kamm mit 20,000 kHz Abstand" in rest[0].text
    assert len(einzeln[0].spans) == 3
    assert "nicht in der Frequenzliste, Störer-Kandidat" in einzeln[0].text and einzeln[0].kennzahlen["frequenzliste"] == []
    assert rest[0].kennzahlen["linien"][0]["frequenzliste"][0]["bezeichnung"] == "Fester Funkdienst"     # 7450–8100 kHz
    assert "8011,6 kHz (+12,0 dB, Fester Funkdienst)" in rest[0].text
    assert rest[0].kennzahlen["frequenzliste"] == {"geprueft": True, "zulaessig": 7, "auffaellig": 0, "ohne_eintrag": 0}
    assert "nach Frequenzliste Nutzsignale" in rest[0].text


def test_dauertraeger_frequenzliste_auffaellig_und_ohne_eintrag(cfg, tmp_path):
    import copy
    from enams.helfer import dauertraeger
    from enams.tagesauszug import tageslinien
    from enams.modell import Spektren
    liste = tmp_path / "frequenzliste.yaml"
    liste.write_text("broadcast_bands: []\ntransmitters: []\nentries:\n"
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
    k = _kontext(c, [zt[0]], traeger=[tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), c)])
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
    from enams.tagesauszug import tageslinien
    from enams.modell import Spektren
    from enams.stoerbilder import ist_stoerer
    liste = tmp_path / "frequenzliste.yaml"
    liste.write_text("broadcast_bands: []\ntransmitters: []\nentries:\n"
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
    k = _kontext(c, [zt[0]], traeger=[tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), c)])
    k.raster_min = 60
    m = dauertraeger.pruefe(k, max_per_band=1)
    katalog = {"SCHMALBANDIGER_DAUERTRAEGER": types.SimpleNamespace(art="stoerer")}
    nutz = [x for x in m if int(x.kennzahlen.get("frequenz_khz", 0)) == 7048]
    assert len(nutz) == 1 and nutz[0].relevant is False and not ist_stoerer(nutz[0], katalog)
    assert nutz[0].text.endswith("laut Frequenzliste Datenstationen (Amateurfunk), zulässig; Nutzsignal, nicht relevant")
    einzeln = [x for x in m if "band" in x.kennzahlen and x.relevant is not False]
    assert [round(x.kennzahlen["frequenz_khz"]) for x in einzeln] == [7123]          # der eine Platz: stärkster Kandidat
    rest = [x for x in m if "linien" in x.kennzahlen]
    assert len(rest) == 1 and [round(x["frequenz_khz"]) for x in rest[0].kennzahlen["linien"]] == [7180]
    assert rest[0].relevant is True and ist_stoerer(rest[0], katalog)  # auffällig: Störer-Kandidat


def test_dauertraeger_breites_signal_ist_kein_traeger(cfg):
    """Ab 0.4.0: Ein breites Signal, von dem nur die Spitze min_fraction erreicht (wie 1859 kHz, 10 Bins, 68-81 %), ist kein
    Träger; ein einzelner Träger und eng benachbarte Träger (4 Bins, wie 14335 kHz) bleiben erhalten."""
    from enams.helfer import dauertraeger
    from enams.tagesauszug import tageslinien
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
    k = _kontext(cfg, [zt[0]], traeger=[tageslinien(Spektren(999, "RMS", f, zt, w, BIN, "test"), cfg)])
    k.raster_min = 30

    def frequenzen(**p):
        return sorted(int(x.kennzahlen["frequenz_khz"]) for x in dauertraeger.pruefe(k, **p) if "band" in x.kennzahlen)
    assert frequenzen() == [int(f[einzel] / 1e3), int(f[gruppe] / 1e3)]
    assert int(f[breit] / 1e3) in frequenzen(max_signal_width_bins=99)               # ohne die Prüfung: Fehlalarm wie bis 0.3.0


def test_frequenzliste_zuordnung():
    from enams.frequenzliste import lade, zuordnen
    from enams.konfig import WURZEL
    liste = lade(WURZEL / "wissen" / "frequenzliste.yaml").eintraege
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
    liste = lade(WURZEL / "wissen" / "frequenzliste.yaml").eintraege
    assert [e.bezeichnung for e in zuordnen(3594.63, liste, 0.5)] == ["Datenstationen"]      # Digitalsignal, auch in Twente
    assert zuordnen(14100.0, liste)[0].bezeichnung == zuordnen(28210.0, liste)[0].bezeichnung == "Baken"
    for oertlich in (1874.98, 14335.18, 24960.38, 24961.29, 28288.29, 14091.0, 28123.2):     # örtliche Kandidaten aus V03
        assert zuordnen(oertlich, liste, 0.5) == []
    assert zuordnen(3610.0, liste) == [] and zuordnen(28260.0, liste) == []                  # alle Betriebsarten: kein Eintrag

def test_frequenzliste_fehlerhafter_eintrag(tmp_path):
    from enams.frequenzliste import lade
    andere = "broadcast_bands: []\ntransmitters: []\n"
    p = tmp_path / "f.yaml"
    p.write_text(andere + "entries:\n  - {from_khz: 10, to_khz: 5, label: x, service: y, assessment: allowed}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="liegt über"):
        lade(p)
    p.write_text(andere + "entries:\n  - {from_khz: 1, to_khz: 5, label: x, service: y, assessment: gut}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="assessment"):
        lade(p)
    p.write_text("transmitters: []\nentries: []\n", encoding="utf-8")                  # broadcasting would count as noise
    with pytest.raises(ValueError, match="Abschnitte fehlen: broadcast_bands"):
        lade(p)
    p.write_text("broadcast_bands: [{from_khz: 1, to_khz: 5, label: x, spacing_khz: 1}]\ntransmitters: []\nentries: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="offset_khz"):
        lade(p)
