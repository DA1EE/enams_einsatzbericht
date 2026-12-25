"""Gerätebuch aus der App „Eingriffsprotokoll und Gerätebuch“ (Schnittstellenspezifikation, Anhang G).

Gelesen werden der Export für die Auswertung (enams-logbook/1) und der Gesamtexport (enams-full/1); beide werden gegen
ihr JSON-Schema geprüft (app_export). Ergebnis ist ein einheitliches Gerätebuch:

  {"station": {"id", "name", "seriennummer"},            id = None: in der App keine Geräteangaben (wird geduldet)
   "quelle": {"datei", "format", "app_version", "erstellt_utc", "zeitraum"},
   "einsaetze": [{"uid", "station", "von", "bis", "standort", "lat", "lon", "land", "umfeld": {Schlüssel: Wert}}, …]}

- Einsätze sind nach Beginn sortiert; „bis“ ist das Ende, ausschließlich (None = laufend). Ein Ende als reines Datum
  steht in der App als …T23:59:59Z und bleibt unverändert (G.3): Die letzte Sekunde des Tags gehört zu keinem Einsatz.
- Das Umfeld des Standorts sind die festen Angaben am Einsatz (UMFELD, G.6.2), gültig für den ganzen Einsatz; ändert es
  sich, legt die App einen neuen Einsatz an. None = unbekannt. Angaben, die das Programm nicht kennt, werden ignoriert
  (G.12). Die alte Fassung mit Feldkatalog und Werten mit Gültigkeit (App 0.2.1) erfüllt das Schema nicht mehr.
- Koordinaten kommen auf 0,1° gerundet aus der App und werden zur Sicherheit noch einmal auf KOORDINATEN_NACHKOMMASTELLEN
  gerundet (0,1° ≈ 11 km bzw. 7 km): Für Sonnenstand und Wetter reicht das, der genaue Standort gelangt so weder in
  Bericht noch Protokoll."""
from __future__ import annotations
import datetime as dt
import math
from pathlib import Path
from . import app_export as ax
from .app_export import ExportFehler

FORMATE = ("enams-logbook/1", "enams-full/1")
DATEIMUSTER = ("enams-logbook_*.json", "enams-full_*.json")      # Suche im Ordner der Tagesdateien
KOORDINATEN_NACHKOMMASTELLEN = 1
TAGESENDE = dt.timedelta(seconds=1)       # Ende …T23:59:59Z: der Tag zählt bei der Aufteilung als ganz abgedeckt
JA_NEIN = {"yes": "ja", "no": "nein"}
UNBEKANNT = "unbekannt"
UMFELD = {  # Angaben zum Umfeld am Einsatz (G.6.2), in der Reihenfolge des Berichts: Schlüssel → (Anzeigename, Wert → Text)
    "classification": ("Einordnung", {"rural": "ländlich (rural)", "residential": "Wohngebiet (residential)",
                                      "city": "Stadt (city)"}),            # Rauschkategorie nach ITU-R P.372
    "solar_plant": ("Solaranlage", JA_NEIN),
    "wallbox": ("Wallbox", JA_NEIN),
    "heat_pump": ("Wärmepumpe", JA_NEIN),
    "battery_storage": ("Batteriespeicher", JA_NEIN),
    "powerline": ("Powerline-Adapter (dLAN)", JA_NEIN),
}


def koordinate(v, grenze: float, name: str) -> float | None:
    """Dezimalgrad (Zahl oder Text, Komma oder Punkt), gerundet; leer = None."""
    if v is None or (isinstance(v, float) and math.isnan(v)) or str(v).strip() == "":
        return None
    try:
        x = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except ValueError:
        raise ValueError(f"Gerätebuch: {name} „{v}“ ist keine Zahl (Dezimalgrad, z. B. 49,9)") from None
    if not -grenze <= x <= grenze:
        raise ValueError(f"Gerätebuch: {name} {x} liegt außerhalb von ±{grenze:g}°")
    return round(x, KOORDINATEN_NACHKOMMASTELLEN)


# ---------- Einlesen ----------

def lese_geraetebuch(pfad: str | Path) -> dict:
    """Export der App lesen (enams-logbook/1 oder enams-full/1). Ungültige Datei: ExportFehler (ein ValueError)."""
    daten = ax.lese(pfad, FORMATE)
    station = ax.station(daten)
    geraet = daten.get("device") or {}
    if daten["format"] == "enams-full/1":                 # Gesamtexport (G.10): stornierte Einsätze weglassen
        einsaetze_roh = [e for e in daten["deployments"] if e["cancelled_utc"] is None]
        zeitraum = None
    else:
        einsaetze_roh = daten["deployments"]
        zeitraum = (ax.zeit(daten["period"]["from"]), ax.zeit(daten["period"]["to"]))
    ax.doppelte_uids(einsaetze_roh, "Einsatz")
    einsaetze = sorted((_einsatz(e, station) for e in einsaetze_roh), key=lambda e: e["von"])
    _keine_ueberlappung(einsaetze)
    return {"station": {"id": station, "name": geraet.get("device_name"), "seriennummer": geraet.get("serial_number")},
            "quelle": {"datei": Path(pfad).name, "format": daten["format"], "app_version": daten["app_version"],
                       "erstellt_utc": ax.zeit(daten["created_utc"]), "zeitraum": zeitraum},
            "einsaetze": einsaetze}


def _einsatz(e: dict, station: int | None) -> dict:
    von, bis = ax.zeit(e["start_utc"]), ax.zeit(e["end_utc"])
    if bis is not None and bis <= von:
        raise ExportFehler(f"Einsatz {e['location_name']}: Ende {e['end_utc']} liegt nicht nach dem Beginn {e['start_utc']}")
    return {"uid": e["uid"], "station": station, "von": von, "bis": bis, "standort": e["location_name"],
            "lat": koordinate(e["latitude_deg"], 90, "Breitengrad"), "lon": koordinate(e["longitude_deg"], 180, "Längengrad"),
            "land": e["country"], "umfeld": {k: e[k] for k in UMFELD}}


def _keine_ueberlappung(einsaetze: list[dict]) -> None:
    """Einsätze eines Geräts überlappen sich nicht (Regel G2); sonst ist die Datei beschädigt."""
    for a, b in zip(einsaetze, einsaetze[1:]):
        if a["bis"] is None or a["bis"] > b["von"]:
            raise ExportFehler(f"Einsätze {a['standort']} und {b['standort']} überlappen sich")


def finde_geraetebuch(ordner: Path) -> Path | None:
    """Export im Ordner der Tagesdateien: der mit dem spätesten Exportzeitpunkt (created_utc), bei Gleichstand der
    Gerätebuch-Export vor dem Gesamtexport. Der Dateiname ist nicht verbindlich, aber die App benennt so."""
    import json
    kandidaten = []
    for rang, muster in enumerate(DATEIMUSTER):
        for p in ordner.glob(muster):
            try:
                erstellt = json.loads(p.read_text(encoding="utf-8")).get("created_utc") or ""
            except (OSError, ValueError, AttributeError):
                erstellt = ""                     # wird beim Einlesen mit klarer Meldung abgewiesen
            kandidaten.append((str(erstellt), -rang, p.name, p))
    return max(kandidaten)[3] if kandidaten else None


# ---------- Einsätze ----------

def einsatz_ende(einsatz: dict) -> dt.datetime | None:
    """Ende eines Einsatzes, ausschließlich; None = laufend."""
    return einsatz.get("bis")


def einsatz_grenzen(einsatz: dict | None, von: dt.datetime, bis: dt.datetime) -> tuple[dt.datetime | None, dt.datetime | None]:
    """Begin and end of the deployment where they limit the period [von, bis), otherwise None. An end at 23:59:59 UTC (pure
    date in the app) counts as the end of the day."""
    if not einsatz:
        return None, None
    beginn, ende = einsatz["von"], einsatz_ende(einsatz)
    if ende is not None and ende.time() == dt.time(23, 59, 59):
        ende += TAGESENDE
    return beginn if beginn > von else None, ende if ende is not None and ende < bis else None


def einsatz_fuer(geraetebuch: dict, zeitpunkt_utc: dt.datetime) -> dict | None:
    """Einsatz, zu dem ein Messzeitpunkt gehört (G.7); None = Messung außerhalb aller Einsätze (wird gemeldet)."""
    for e in geraetebuch["einsaetze"]:
        ende = einsatz_ende(e)
        if e["von"] <= zeitpunkt_utc and (ende is None or zeitpunkt_utc < ende):
            return e
    return None


def einsatz_abschnitte(geraetebuch: dict, tage: list[dt.date]) -> list[dict]:
    """Berichtszeitraum nach Einsätzen aufteilen (je Einsatz ein eigener Bericht).

    Ein Tag (UTC) gehört zu jedem Einsatz, der einen Teil von ihm abdeckt; am Tag eines Wechsels also zu beiden
    Berichten, die dort nur die Messungen ihres Einsatzes auswerten (einsatz_grenzen, bericht.daten.lade). Tage ohne
    Einsatz bilden Abschnitte mit einsatz = None. teiltage nennt die Tage, die der Einsatz nur teilweise abdeckt oder mit
    einem anderen Einsatz teilt (Auf- oder Abbau, Wechsel des Standorts); ein Ende um 23:59:59 UTC (reines Datum in der
    App) deckt den Tag ganz ab.
    Rückgabe: [{"einsatz": dict | None, "tage": [date, …], "teiltage": [date, …]}, …], sortiert nach dem ersten Tag."""
    einsaetze = geraetebuch.get("einsaetze", [])
    je_tag: dict[dt.date, list[tuple[int, dt.timedelta]]] = {}
    for tag in tage:
        a = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
        b = a + dt.timedelta(days=1)
        for i, e in enumerate(einsaetze):
            dauer = min(b, einsatz_ende(e) or b) - max(a, e["von"])
            if dauer > dt.timedelta(0):
                je_tag.setdefault(tag, []).append((i, dauer))
    out: list[dict] = []
    for i, e in enumerate(einsaetze):
        offen = None
        for tag in tage:
            treffer = [d for j, d in je_tag.get(tag, []) if j == i]
            if not treffer:
                offen = None
                continue
            if offen is None:
                offen = {"einsatz": e, "tage": [], "teiltage": []}
                out.append(offen)
            offen["tage"].append(tag)
            if treffer[0] < dt.timedelta(days=1) - TAGESENDE or len(je_tag[tag]) > 1:
                offen["teiltage"].append(tag)
    ohne: dict | None = None
    for tag in tage:
        if tag in je_tag:
            ohne = None
        elif ohne is None:
            ohne = {"einsatz": None, "tage": [tag], "teiltage": []}
            out.append(ohne)
        else:
            ohne["tage"].append(tag)
    anfang = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    return sorted(out, key=lambda x: (x["tage"][0], x["einsatz"]["von"] if x["einsatz"] else anfang))


def einsatz_tage(einsatz: dict, heute: dt.date) -> tuple[dt.date, dt.date]:
    """Erster und letzter Tag (UTC) eines Einsatzes; ein laufender (oder noch nicht beendeter) Einsatz reicht bis heute."""
    ende = einsatz_ende(einsatz)
    letzter = heute if ende is None else (ende - dt.timedelta(microseconds=1)).date()
    return einsatz["von"].date(), min(letzter, heute)


def einsatz_liste(geraetebuch: dict, heute: dt.date) -> str:
    """Einsätze mit Nummer für die Auswahl per --deployment, eine Zeile je Einsatz (nach Beginn sortiert)."""
    zeilen = []
    for i, e in enumerate(geraetebuch.get("einsaetze", []), 1):
        von = e["von"].date()
        bis = "laufend" if e.get("bis") is None else f"{einsatz_tage(e, max(heute, von))[1]:%d.%m.%Y}"
        zeilen.append(f"  {i:>2}  {von:%d.%m.%Y} – {bis:<10}  {e.get('standort') or '?'}")
    return "\n".join(zeilen) or "  (keine Einsätze eingetragen)"


def waehle_einsatz(geraetebuch: dict, auswahl: str, heute: dt.date) -> dict:
    """Einsatz nach Nummer (1 = frühester Beginn), „latest“ oder Standort (Groß-/Kleinschreibung egal, sonst genügt
    ein eindeutiger Teil des Namens). Nicht gefunden oder mehrdeutig: ValueError mit der Liste der Einsätze."""
    einsaetze = geraetebuch.get("einsaetze", [])
    text = auswahl.strip()
    liste = f"\nEinsätze im Gerätebuch (Nummer, Zeitraum, Standort):\n{einsatz_liste(geraetebuch, heute)}"
    if not einsaetze:
        raise ValueError("Im Gerätebuch ist kein Einsatz eingetragen")
    if text.isdigit():
        if not 1 <= int(text) <= len(einsaetze):
            raise ValueError(f"Einsatz Nummer {text} gibt es nicht (1 bis {len(einsaetze)}).{liste}")
        return einsaetze[int(text) - 1]
    if text.casefold() == "latest":
        return max(einsaetze, key=lambda e: e["von"])
    name = text.casefold()
    treffer = [e for e in einsaetze if (e.get("standort") or "").casefold() == name] or \
              [e for e in einsaetze if name and name in (e.get("standort") or "").casefold()]
    if not treffer:
        raise ValueError(f"Kein Einsatz mit Standort „{text}“ im Gerätebuch.{liste}")
    if len(treffer) > 1:
        raise ValueError(f"„{text}“ passt zu {len(treffer)} Einsätzen; bitte die Nummer angeben.{liste}")
    return treffer[0]


# ---------- Umfeld des Standorts ----------

def wert_text(schluessel: str, wert: str | None) -> str:
    """Anzeigetext einer Angabe zum Umfeld: ja/nein bzw. Einordnung; None = unbekannt."""
    if wert is None:
        return UNBEKANNT
    return UMFELD.get(schluessel, ("", {}))[1].get(wert, wert)


def umfeld(einsatz: dict | None) -> list[dict]:
    """Umfeld des Standorts laut Einsatz (G.6.2), gültig für den ganzen Einsatz, in der Reihenfolge von UMFELD:
    [{"schluessel", "label", "wert", "text"}, …]; wert None = unbekannt. Ohne Einsatz: []."""
    if not einsatz:
        return []
    werte = einsatz.get("umfeld") or {}
    return [{"schluessel": k, "label": label, "wert": werte.get(k), "text": wert_text(k, werte.get(k))}
            for k, (label, _) in UMFELD.items()]


def umfeld_wert(zeilen: list[dict], schluessel: str) -> str | None:
    """Wert einer Angabe aus umfeld(), z. B. classification → „residential“; None = fehlt oder unbekannt."""
    return next((z["wert"] for z in zeilen if z["schluessel"] == schluessel), None)


def protokoll(geraetebuch: dict | None) -> dict | None:
    """Herkunft des Gerätebuchs für das Protokoll des Berichts (ohne Koordinaten und Werte)."""
    if not geraetebuch:
        return None
    q = geraetebuch["quelle"]
    return {"datei": q["datei"], "format": q["format"], "app_version": q["app_version"],
            "erstellt_utc": q["erstellt_utc"].isoformat(),
            "zeitraum": [t.isoformat() for t in q["zeitraum"]] if q["zeitraum"] else None,
            "station": geraetebuch["station"]["id"]}
