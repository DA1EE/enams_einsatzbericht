"""Wetterdaten für den Einsatzort (Architektur 7d): stündliche Werte für den Berichtszeitraum.

Quelle nach dem Land des Einsatzes:
- DE: Bright Sky (api.brightsky.dev), aufbereitete Stationsmessungen des Deutschen Wetterdienstes; nächste Station
  höchstens weather.max_distance_km entfernt. Es gelten die Nutzungsbedingungen des DWD.
- sonst: Open-Meteo Historical Weather API (Reanalyse-Modell), Namensnennung „Weather data by Open-Meteo.com“ (CC BY 4.0).

Abgefragt wird mit den auf 0,1° gerundeten Koordinaten des Einsatzes (der genaue Standort verlässt den Rechner nicht).
Die unveränderte Antwort (roh) kommt ins Rohdaten-ZIP, ihre Prüfsumme ins Protokoll; mit lade_datei() lässt sich ein
Bericht später aus genau diesen Daten neu erzeugen, auch wenn der Dienst seine Werte inzwischen korrigiert hat.
Nur Python-Standardbibliothek (urllib), keine Zugangsdaten nötig.

Zeitbezug: Wetter.stunden nennt jede Stunde nach ihrem Beginn, wie die Stundenwerte der Pegel. Die Dienste geben Summen,
Mittel und Höchstwerte dagegen mit dem Ende der Stunde an (STUNDE_DAVOR); _stunden() ordnet sie beim Einlesen richtig zu.
Momentanwerte wie Luftfeuchte und Bewölkung bleiben bei ihrem Zeitpunkt.
"""
from __future__ import annotations
import datetime as dt, hashlib, json, urllib.error, urllib.parse, urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

UTC = dt.timezone.utc
STUNDE = dt.timedelta(hours=1)
STANDARD = {"enabled": True, "max_distance_km": 50, "timeout_s": 20,
            "brightsky_url": "https://api.brightsky.dev/weather",
            "open_meteo_url": "https://archive-api.open-meteo.com/v1/archive"}
DATEINAMEN = {"brightsky": "wetter/brightsky.json", "open-meteo": "wetter/open-meteo.json"}
GEWITTER_WMO = {95, 96, 99}                                   # WMO-Wettercodes Gewitter (Open-Meteo)
# Values for the hour before the time stamp; all others are momentary, with Open-Meteo also wind and gusts. Sources:
# https://api.brightsky.dev/openapi.json (WeatherRecord), https://open-meteo.com/en/docs/historical-weather-api (valid time)
STUNDE_DAVOR = {"brightsky": ("niederschlag", "sonnenschein", "wind", "boe"), "open-meteo": ("niederschlag", "sonnenschein")}


class WetterFehler(Exception):
    """Wetterdaten nicht verfügbar; der Text erscheint im Protokoll, der Bericht zeigt den Hinweistext."""


@dataclass
class Wetter:
    dienst: str                         # "brightsky" oder "open-meteo"
    quelle: str                         # lesbar, z. B. "Bright Sky (Deutscher Wetterdienst)"
    stunden: list[dict]                 # zeit (UTC, Beginn der Stunde), temperatur °C, niederschlag mm, wind km/h, boe km/h,
                                        # gewitter bool, bewoelkung %, feuchte %, sonnenschein min (None = nicht geliefert)
    stationen: list[dict] = field(default_factory=list)   # name, abstand_km, typ, anteil (Bright Sky)
    hinweise: list[str] = field(default_factory=list)     # z. B. vorläufige Daten, Namensnennung
    abruf: str = ""                     # Abrufzeit UTC oder Herkunft der Datei
    url: str = ""
    roh: bytes = b""
    datei: str = ""                     # Name im Rohdaten-ZIP

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.roh).hexdigest()


def parameter(cfg: dict) -> dict:
    return {**STANDARD, **cfg.get("weather", {})}


# ---------- Abruf ----------

def _hole(url: str, timeout: float, programm: str) -> bytes:
    anfrage = urllib.request.Request(url, headers={"User-Agent": f"ENAMS-Auswertung/{programm}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as antwort:
            return antwort.read()
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8", "replace")).get("detail", "")
        except (ValueError, AttributeError):
            detail = ""
        raise WetterFehler(f"Wetterdienst antwortet mit HTTP {e.code}{': ' + str(detail) if detail else ''}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise WetterFehler(f"Wetterdienst nicht erreichbar ({getattr(e, 'reason', e)})") from None


def url_brightsky(p: dict, lat: float, lon: float, von: dt.date, bis: dt.date) -> str:
    """Zeitraum [von 00:00, bis+1 00:00] UTC; der letzte Zeitstempel gehört zur letzten Stunde (STUNDE_DAVOR)."""
    q = {"lat": f"{lat:.1f}", "lon": f"{lon:.1f}", "date": f"{von.isoformat()}T00:00+00:00",
         "last_date": f"{(bis + dt.timedelta(days=1)).isoformat()}T00:00+00:00", "tz": "Etc/UTC",
         "max_dist": str(int(p["max_distance_km"] * 1000))}
    return f"{p['brightsky_url']}?{urllib.parse.urlencode(q)}"


def url_open_meteo(p: dict, lat: float, lon: float, von: dt.date, bis: dt.date) -> str:
    """Einen Tag mehr, für die letzte Stunde (STUNDE_DAVOR), aber höchstens bis heute: Spätere Tage lehnt der Dienst ab."""
    ende = min(bis + dt.timedelta(days=1), dt.datetime.now(UTC).date())
    q = {"latitude": f"{lat:.1f}", "longitude": f"{lon:.1f}", "start_date": von.isoformat(), "end_date": ende.isoformat(),
         "hourly": "temperature_2m,precipitation,wind_speed_10m,wind_gusts_10m,weather_code,cloud_cover,relative_humidity_2m,"
                   "sunshine_duration", "timezone": "GMT"}
    return f"{p['open_meteo_url']}?{urllib.parse.urlencode(q)}"


def abrufen(standort: dict, von: dt.date, bis: dt.date, cfg: dict, programm: str = "") -> Wetter:
    """Wetterdaten für [von, bis] (ganze Tage UTC) am Standort abrufen. Fehler -> WetterFehler."""
    p = parameter(cfg)
    if not p["enabled"]:
        raise WetterFehler("Wetterabruf in der Konfiguration abgeschaltet (weather.enabled)")
    lat, lon = round(float(standort["lat"]), 1), round(float(standort["lon"]), 1)
    jetzt = dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    if (standort.get("land") or "DE").upper() == "DE":
        url = url_brightsky(p, lat, lon, von, bis)
        w = parse_brightsky(_hole(url, p["timeout_s"], programm), von, bis)
    else:
        url = url_open_meteo(p, lat, lon, von, bis)
        w = parse_open_meteo(_hole(url, p["timeout_s"], programm), von, bis)
    w.abruf, w.url = f"abgerufen {jetzt}", url
    return w


def lade_datei(pfad: Path, von: dt.date, bis: dt.date) -> Wetter:
    """Gespeicherte Antwort statt eines neuen Abrufs: die JSON-Datei selbst oder das Rohdaten-ZIP eines früheren
    Berichts (darin wetter/brightsky.json bzw. wetter/open-meteo.json)."""
    import zipfile
    pfad = Path(pfad)
    if pfad.suffix.lower() == ".zip":
        with zipfile.ZipFile(pfad) as z:
            namen = [n for n in z.namelist() if n in DATEINAMEN.values()]
            if not namen:
                raise WetterFehler(f"{pfad.name} enthält keine Wetterdaten")
            name, roh = namen[0], z.read(namen[0])
    else:
        name, roh = pfad.name, pfad.read_bytes()
    w = parse_open_meteo(roh, von, bis) if "open-meteo" in name else parse_brightsky(roh, von, bis)
    w.abruf = f"aus gespeicherter Datei {pfad.name} (SHA-256 {w.sha256[:12]}…)"
    return w


# ---------- Auswertung der Antworten ----------

def _stunden(zeilen: list[dict], dienst: str, von: dt.date, bis: dt.date) -> list[dict]:
    """Hours of the period [von, bis] from the rows of the service, by their beginning: momentary values from the row at the
    beginning of the hour, the values of STUNDE_DAVOR from the row at its end (None if that row is missing)."""
    start, ende = (dt.datetime.combine(d, dt.time(), UTC) for d in (von, bis + dt.timedelta(days=1)))
    je_zeit = {z["zeit"]: z for z in zeilen}
    return [{**z, **{k: je_zeit.get(t + STUNDE, {}).get(k) for k in STUNDE_DAVOR[dienst]}}
            for t, z in sorted(je_zeit.items()) if start <= t < ende]


def parse_brightsky(roh: bytes, von: dt.date, bis: dt.date) -> Wetter:
    try:
        d = json.loads(roh)
    except ValueError:
        raise WetterFehler("Antwort von Bright Sky ist kein gültiges JSON") from None
    zeilen, station = [], {}
    for r in d.get("weather", []):
        t = dt.datetime.fromisoformat(r["timestamp"]).astimezone(UTC)
        station[t] = r.get("source_id")
        zeilen.append({"zeit": t, "temperatur": r.get("temperature"), "niederschlag": r.get("precipitation"),
                       "wind": r.get("wind_speed"), "boe": r.get("wind_gust_speed"),
                       "gewitter": r.get("condition") == "thunderstorm", "bewoelkung": r.get("cloud_cover"),
                       "feuchte": r.get("relative_humidity"), "sonnenschein": r.get("sunshine")})
    stunden = _stunden(zeilen, "brightsky", von, bis)
    if not stunden:
        raise WetterFehler("Bright Sky liefert für Zeitraum und Ort keine Wetterdaten")
    quellen = {s["id"]: s for s in d.get("sources", [])}
    stationen = []
    for sid, n in Counter(station[s["zeit"]] for s in stunden).most_common():
        s = quellen.get(sid, {})
        stationen.append({"name": s.get("station_name") or f"Quelle {sid}",
                          "abstand_km": round(s["distance"] / 1000, 1) if s.get("distance") is not None else None,
                          "typ": s.get("observation_type"), "anteil": n / len(stunden)})
    hinweise = ["Daten des Deutschen Wetterdienstes über Bright Sky; es gelten die Nutzungsbedingungen des DWD."]
    if any(s["typ"] != "historical" for s in stationen):
        hinweise.append("Teilweise vorläufige Daten (noch nicht abschließend qualitätsgeprüft).")
    return Wetter("brightsky", "Bright Sky (Deutscher Wetterdienst)", stunden, stationen, hinweise, roh=roh,
                  datei=DATEINAMEN["brightsky"])


def parse_open_meteo(roh: bytes, von: dt.date, bis: dt.date) -> Wetter:
    try:
        d = json.loads(roh)
        h = d["hourly"]
    except (ValueError, KeyError):
        raise WetterFehler("Antwort von Open-Meteo ist unvollständig") from None
    zeilen = []
    for i, z in enumerate(h.get("time", [])):
        wert = lambda k: (h.get(k) or [None] * (i + 1))[i]  # noqa: E731
        if wert("temperature_2m") is None and wert("precipitation") is None:
            continue                                            # Archiv hängt einige Tage hinterher
        zeilen.append({"zeit": dt.datetime.fromisoformat(z).replace(tzinfo=UTC), "temperatur": wert("temperature_2m"),
                       "niederschlag": wert("precipitation"), "wind": wert("wind_speed_10m"), "boe": wert("wind_gusts_10m"),
                       "gewitter": wert("weather_code") in GEWITTER_WMO, "bewoelkung": wert("cloud_cover"),
                       "feuchte": wert("relative_humidity_2m"),
                       "sonnenschein": None if wert("sunshine_duration") is None else wert("sunshine_duration") / 60})
    stunden = _stunden(zeilen, "open-meteo", von, bis)
    if not stunden:
        raise WetterFehler("Open-Meteo liefert für Zeitraum und Ort (noch) keine Wetterdaten")
    return Wetter("open-meteo", "Open-Meteo (Reanalyse-Modell)", stunden,
                  [{"name": f"Modellpunkt {d.get('latitude')}° / {d.get('longitude')}°", "abstand_km": None,
                    "typ": "Modell", "anteil": 1.0}],
                  ["Weather data by Open-Meteo.com (CC BY 4.0)."], roh=roh, datei=DATEINAMEN["open-meteo"])


def tageswerte(w: Wetter) -> list[dict]:
    """Je Tag: Temperatur min/max, Niederschlag Summe, Wind max, Böen max, Stunden mit Gewitter, Stunden mit Daten."""
    tage: dict[dt.date, list[dict]] = {}
    for s in w.stunden:
        tage.setdefault(s["zeit"].date(), []).append(s)
    out = []
    for tag, ss in sorted(tage.items()):
        werte = lambda k: [s[k] for s in ss if s[k] is not None]  # noqa: E731
        out.append({"tag": tag, "t_min": min(werte("temperatur"), default=None), "t_max": max(werte("temperatur"), default=None),
                    "niederschlag": round(sum(werte("niederschlag")), 1) if werte("niederschlag") else None,
                    "wind_max": max(werte("wind"), default=None), "boe_max": max(werte("boe"), default=None),
                    "gewitter_h": sum(s["gewitter"] for s in ss), "stunden": len(ss)})
    return out


def protokoll(w: Wetter | None, fehler: str | None) -> dict:
    """Eintrag für das Protokoll-JSON (ohne Rohdaten, mit Prüfsumme)."""
    if w is None:
        return {"verfuegbar": False, "grund": fehler}
    return {"verfuegbar": True, "dienst": w.dienst, "quelle": w.quelle, "abruf": w.abruf, "url": w.url,
            "datei": w.datei, "sha256": w.sha256, "stationen": w.stationen, "hinweise": w.hinweise, "stunden": len(w.stunden)}
