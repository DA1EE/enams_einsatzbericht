"""Gewitter in der Umgebung des Einsatzorts (Architektur 7d): je Stunde aus den Wettermeldungen (METAR) der Flughäfen.

Quelle: Archiv des Iowa Environmental Mesonet der Iowa State University (IEM, mesonet.agron.iastate.edu). Zwei Abfragen: die
Flughäfen im Land des Einsatzes mit ihren Koordinaten und deren Meldungen im Zeitraum (nur das Feld wxcodes). Übertragen
werden Land und Zeitraum, keine Koordinaten; die Abstände berechnet das Programm. Nur Python-Standardbibliothek, keine
Zugangsdaten nötig. Die Daten sind gemeinfrei, das IEM bittet um Nennung (QUELLE, LIZENZ).

Eine Stunde zählt, wenn darin mindestens ein Flughafen im Umkreis thunderstorm.max_distance_km ein Gewitter meldet: TS am
Flughafen, VCTS in 8 bis 16 km Abstand von ihm. Grenzen: Ein Gewitter zwischen den Flughäfen kann fehlen, ebenso eines, das
nur Flughäfen jenseits der Landesgrenze melden.

Beide Antworten kommen in eine gemeinsame JSON-Datei {"network": <Flughäfen>, "reports": [<Zeilen der Meldungen>]} (roh); sie
liegt dem Bericht bei (…_Gewitter-iem.json) und im Rohdaten-ZIP (gewitter/iem.json). Mit lade_datei() entsteht eine neue
Berichtsversion aus genau diesen Daten.
"""
from __future__ import annotations
import csv, datetime as dt, hashlib, json, math, urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from ..konfig import abschnitt
from . import webdienst

UTC = dt.timezone.utc
STUNDE = dt.timedelta(hours=1)
STANDARD = {"enabled": True, "max_distance_km": 100, "timeout_s": 60,
            "airports_url": "https://mesonet.agron.iastate.edu/geojson/network/",
            "reports_url": "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"}
DIENST = "iem"
DATEINAME = "gewitter/iem.json"                 # Name im Rohdaten-ZIP
QUELLE = "Iowa Environmental Mesonet, Iowa State University"
LIZENZ = {"name": "gemeinfrei", "url": "https://mesonet.agron.iastate.edu/disclaimer.php"}
ERDRADIUS_KM = 6371


class GewitterFehler(Exception):
    """Flughafen-Meldungen nicht verfügbar; der Text erscheint im Protokoll, der Bericht zeigt den Hinweistext."""


@dataclass
class Gewitter:
    # every hour with reports, by its beginning (UTC) -> nearest airport reporting a thunderstorm, None = none did
    stunden: dict[dt.datetime, dict | None]
    flughaefen: list[dict]              # Flughäfen mit Meldungen im Umkreis, nächster zuerst: kennung, name, abstand_km, anteil
    umkreis_km: float
    abruf: str = ""                     # Abrufzeit UTC oder Herkunft der Datei
    urls: list[str] = field(default_factory=list)
    roh: bytes = b""
    datei: str = DATEINAME

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.roh).hexdigest()

    def im_zeitraum(self, von: dt.datetime, bis: dt.datetime) -> tuple[int | None, dict | None]:
        """Of the hours that [von, bis) touches: number with a thunderstorm (None = no reports at all) and the nearest airport
        reporting one."""
        geprueft = [f for t, f in self.stunden.items() if von - STUNDE < t < bis]
        gemeldet = [f for f in geprueft if f]
        return len(gemeldet) if geprueft else None, min(gemeldet, key=lambda f: f["abstand_km"], default=None)


def parameter(cfg: dict) -> dict:
    return abschnitt(cfg, "thunderstorm", STANDARD)


def abstand_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance on the globe between two points (latitude, longitude in degrees)."""
    (lat1, lon1), (lat2, lon2) = ([math.radians(x) for x in p] for p in (a, b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * ERDRADIUS_KM * math.asin(math.sqrt(h))


# ---------- Abruf ----------

def adressen(p: dict, land: str | None, von: dt.date, bis: dt.date) -> list[str]:
    """Addresses of the airports of a country and of their reports from the first to the last day (UTC); no coordinates."""
    netz = urllib.parse.quote(f"{(land or 'DE').upper()}__ASOS", safe="")
    q = {"network": netz, "data": "wxcodes", "tz": "Etc/UTC", "format": "onlycomma", "missing": "empty",
         "sts": f"{von.isoformat()}T00:00Z", "ets": f"{(bis + dt.timedelta(days=1)).isoformat()}T00:00Z"}
    return [f"{p['airports_url']}{netz}.geojson", f"{p['reports_url']}?{urllib.parse.urlencode(q)}"]


def _hole(url: str, timeout: float, programm: str) -> bytes:
    return webdienst.hole(url, timeout, programm, "Archiv der Flughafen-Meldungen", GewitterFehler)


def verbinde(flughaefen: bytes, meldungen: bytes) -> bytes:
    """Both answers in one JSON file: the airports unchanged, the reports (CSV) as a list of their lines."""
    try:
        json.loads(flughaefen)
    except ValueError:
        raise GewitterFehler("Liste der Flughäfen ist kein gültiges JSON") from None
    zeilen = json.dumps(meldungen.decode("utf-8", "replace").splitlines(), ensure_ascii=False, indent=0)
    return b'{"network": ' + flughaefen.strip() + b', "reports": ' + zeilen.encode() + b"}\n"


def abrufen(standort: dict, von: dt.date, bis: dt.date, cfg: dict, programm: str = "") -> Gewitter:
    """Gewitter in [von, bis] (ganze Tage UTC) im Umkreis des Standorts abrufen. Fehler -> GewitterFehler."""
    p = parameter(cfg)
    if not p["enabled"]:
        raise GewitterFehler("Abruf der Flughafen-Meldungen in der Konfiguration abgeschaltet (thunderstorm.enabled)")
    jetzt = dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    urls = adressen(p, standort.get("land"), von, bis)
    g = parse(verbinde(*(_hole(u, p["timeout_s"], programm) for u in urls)), standort, von, bis, p["max_distance_km"])
    g.abruf, g.urls = f"abgerufen {jetzt}", urls
    return g


def lade_datei(pfad: Path, standort: dict, von: dt.date, bis: dt.date, cfg: dict) -> Gewitter:
    """Gespeicherte Daten statt eines neuen Abrufs: die Gewitterdatei eines früheren Berichts (…_Gewitter-iem.json) oder
    dessen Rohdaten-ZIP (darin gewitter/iem.json)."""
    _, roh, herkunft = webdienst.lies_rohdaten(pfad, (DATEINAME,), "keine Flughafen-Meldungen", GewitterFehler)
    g = parse(roh, standort, von, bis, parameter(cfg)["max_distance_km"])
    g.abruf = herkunft
    return g


# ---------- Auswertung ----------

def parse(roh: bytes, standort: dict, von: dt.date, bis: dt.date, umkreis_km: float) -> Gewitter:
    start, ende = (dt.datetime.combine(d, dt.time(), UTC) for d in (von, bis + dt.timedelta(days=1)))
    try:
        d = json.loads(roh)
        flughaefen = {}
        for f in d["network"]["features"]:
            lon, lat = f["geometry"]["coordinates"][:2]
            km = round(abstand_km((standort["lat"], standort["lon"]), (lat, lon)))
            if km <= umkreis_km:
                flughaefen[f["properties"]["sid"]] = {"kennung": f["properties"]["sid"], "name": f["properties"]["sname"],
                                                      "abstand_km": km}
        meldungen = [(z["station"], dt.datetime.fromisoformat(z["valid"]).replace(minute=0, tzinfo=UTC), "TS" in z["wxcodes"])
                     for z in csv.DictReader(d["reports"]) if z["station"] in flughaefen]
    except (ValueError, KeyError, TypeError, csv.Error):
        raise GewitterFehler("Datei enthält keine Flughafen-Meldungen (erwartet: {\"network\": …, \"reports\": […]})") from None

    gemeldet: dict[dt.datetime, list[dict]] = {}                    # je Stunde die Flughäfen mit Gewitter
    stunden_je_flughafen: dict[str, set[dt.datetime]] = {}
    for kennung, t, gewitter in meldungen:
        if start <= t < ende:
            stunden_je_flughafen.setdefault(kennung, set()).add(t)
            gemeldet.setdefault(t, []).extend([flughaefen[kennung]] if gewitter else [])
    if not gemeldet:
        raise GewitterFehler(f"Kein Flughafen im Umkreis von {umkreis_km:g} km mit Wettermeldungen für den Zeitraum")
    return Gewitter({t: min(fs, key=lambda f: f["abstand_km"], default=None) for t, fs in sorted(gemeldet.items())},
                    sorted(({**flughaefen[k], "anteil": len(s) / len(gemeldet)} for k, s in stunden_je_flughafen.items()),
                           key=lambda f: f["abstand_km"]), umkreis_km, roh=roh)


def protokoll(g: Gewitter | None, fehler: str | None) -> dict:
    """Eintrag für das Protokoll-JSON (ohne Rohdaten, mit Prüfsumme, Quelle und Lizenz)."""
    if g is None:
        return {"verfuegbar": False, "grund": fehler}
    return {"verfuegbar": True, "dienst": DIENST, "quelle": QUELLE, "lizenz": LIZENZ, "abruf": g.abruf, "urls": g.urls,
            "datei": g.datei, "sha256": g.sha256, "umkreis_km": g.umkreis_km, "flughaefen": g.flughaefen,
            "stunden_geprueft": len(g.stunden),
            "gewitterstunden": [{"beginn": t.isoformat(), "flughafen": f["kennung"], "abstand_km": f["abstand_km"]}
                                for t, f in g.stunden.items() if f]}
