"""Gerätebuch aus der App „Eingriffsprotokoll und Gerätebuch“ (Schnittstellenspezifikation, Anhang G).

Gelesen werden der Export für die Auswertung (enams-logbook/1) und der Gesamtexport (enams-full/1); beide werden gegen
ihr JSON-Schema geprüft (app_export). Ergebnis ist ein einheitliches Gerätebuch:

  {"station": {"id", "name", "seriennummer"},            id = None: in der App keine Geräteangaben (wird geduldet)
   "quelle": {"datei", "format", "app_version", "erstellt_utc", "zeitraum"},
   "felder": {field_key: {"label", "typ", "einheit", "optionen"}},    Katalog der Einsatzfelder (Umfeld)
   "einsaetze": [{"uid", "station", "von", "bis", "standort", "lat", "lon", "land", "werte": [...]}, …],
   "hinweise": [Text, …]}

- Einsätze sind nach Beginn sortiert; „bis“ ist das Ende, ausschließlich (None = laufend). Ein Ende als reines Datum
  steht in der App als …T23:59:59Z und bleibt unverändert (G.3): Die letzte Sekunde des Tags gehört zu keinem Einsatz.
- Werte der Einsatzfelder haben eine Gültigkeit {"feld", "wert", "von", "bis"} (bis ausschließlich, None = bis auf
  Weiteres). Werte zu Feldern, die nicht im Katalog stehen, werden übersprungen (Hinweis).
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
    if daten["format"] == "enams-full/1":
        felder_roh = sorted(daten["site_fields"], key=lambda f: f.get("sort_order", 0))
        einsaetze_roh = _einsaetze_aus_gesamtexport(daten)
        zeitraum = None
    else:
        felder_roh = daten["site_fields"]
        einsaetze_roh = daten["deployments"]
        zeitraum = (ax.zeit(daten["period"]["from"]), ax.zeit(daten["period"]["to"]))
    felder = {f["field_key"]: {"label": f["label"], "typ": f["value_type"], "einheit": f.get("unit"),
                               "optionen": {o["value"]: o["label"] for o in f.get("options") or []}} for f in felder_roh}
    hinweise: list[str] = []
    ax.doppelte_uids(einsaetze_roh, "Einsatz")
    einsaetze = sorted((_einsatz(e, station, felder, hinweise) for e in einsaetze_roh), key=lambda e: e["von"])
    _keine_ueberlappung(einsaetze)
    return {"station": {"id": station, "name": geraet.get("device_name"), "seriennummer": geraet.get("serial_number")},
            "quelle": {"datei": Path(pfad).name, "format": daten["format"], "app_version": daten["app_version"],
                       "erstellt_utc": ax.zeit(daten["created_utc"]), "zeitraum": zeitraum},
            "felder": felder, "einsaetze": einsaetze, "hinweise": hinweise}


def _einsaetze_aus_gesamtexport(daten: dict) -> list[dict]:
    """Gesamtexport in die Form des Gerätebuch-Exports bringen (G.10): Stornierte weglassen, Werte dem Einsatz zuordnen,
    valid_to_utc = Beginn des nächsten Werts desselben Felds, sonst Ende des Einsatzes."""
    einsaetze = {e["uid"]: {**e, "values": []} for e in daten["deployments"] if e["cancelled_utc"] is None}
    ax.doppelte_uids(daten["site_values"], "Wert")
    je_feld: dict[tuple[str, str], list[dict]] = {}
    for w in daten["site_values"]:
        if w["cancelled_utc"] is None and w["deployment_uid"] in einsaetze:
            je_feld.setdefault((w["deployment_uid"], w["field_key"]), []).append(w)
    for (uid, feld), werte in je_feld.items():
        werte.sort(key=lambda w: w["valid_from_utc"])
        for w, naechster in zip(werte, werte[1:] + [None]):
            einsaetze[uid]["values"].append({"uid": w["uid"], "field_key": feld, "value": w["field_value"],
                                             "valid_from_utc": w["valid_from_utc"],
                                             "valid_to_utc": naechster["valid_from_utc"] if naechster else einsaetze[uid]["end_utc"]})
    return list(einsaetze.values())


def _einsatz(e: dict, station: int | None, felder: dict, hinweise: list[str]) -> dict:
    von, bis = ax.zeit(e["start_utc"]), ax.zeit(e["end_utc"])
    if bis is not None and bis <= von:
        raise ExportFehler(f"Einsatz {e['location_name']}: Ende {e['end_utc']} liegt nicht nach dem Beginn {e['start_utc']}")
    ax.doppelte_uids(e["values"], "Wert")
    werte = []
    for w in e["values"]:
        if w["field_key"] not in felder:
            hinweise.append(f"Einsatz {e['location_name']}: Wert für unbekanntes Feld „{w['field_key']}“ übersprungen")
            continue
        w_von, w_bis = ax.zeit(w["valid_from_utc"]), ax.zeit(w["valid_to_utc"])
        if w_bis is not None and w_bis <= w_von:
            raise ExportFehler(f"Einsatz {e['location_name']}, Feld {w['field_key']}: gültig bis {w['valid_to_utc']} "
                               f"liegt nicht nach gültig ab {w['valid_from_utc']}")
        if w_von < von or (bis is not None and w_von >= bis):
            raise ExportFehler(f"Einsatz {e['location_name']}, Feld {w['field_key']}: Wert ab {w['valid_from_utc']} "
                               "liegt außerhalb des Einsatzes")
        werte.append({"uid": w["uid"], "feld": w["field_key"], "wert": w["value"], "von": w_von, "bis": w_bis})
    werte.sort(key=lambda w: (w["feld"], w["von"]))
    return {"uid": e["uid"], "station": station, "von": von, "bis": bis, "standort": e["location_name"],
            "lat": koordinate(e["latitude_deg"], 90, "Breitengrad"), "lon": koordinate(e["longitude_deg"], 180, "Längengrad"),
            "land": e["country"], "werte": werte}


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
    Berichten. Tage ohne Einsatz bilden Abschnitte mit einsatz = None. teiltage nennt die Tage, die der Einsatz nur
    teilweise abdeckt oder mit einem anderen Einsatz teilt (Auf- oder Abbau, Wechsel des Standorts); ein Ende um
    23:59:59 UTC (reines Datum in der App) deckt den Tag ganz ab.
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


# ---------- Umfeld des Standorts (Werte der Einsatzfelder) ----------

def wert_text(feld: dict | None, wert: str | None) -> str:
    """Anzeigetext eines Werts nach seinem Typ (G.6.2): ja/nein, Anzeigetext der Auswahl, Zahl mit Einheit, Freitext."""
    if wert is None:
        return UNBEKANNT
    typ = (feld or {}).get("typ")
    if typ == "yes_no":
        return JA_NEIN.get(wert, wert)
    if typ == "choice":
        return (feld.get("optionen") or {}).get(wert, wert)
    if typ == "number":
        return f"{wert.replace('.', ',')} {feld.get('einheit') or ''}".strip()
    return wert


def _zeitpunkt_text(t: dt.datetime) -> str:
    return f"{t:%d.%m.%Y}" if t.time() == dt.time() else f"{t:%d.%m.%Y %H:%M} UTC"


def umfeld(geraetebuch: dict | None, einsatz: dict | None, von: dt.datetime, bis: dt.datetime) -> list[dict]:
    """Umfeld des Standorts im Zeitraum [von, bis), geschnitten mit dem Einsatz, je Feld in der Reihenfolge des Katalogs:
    [{"schluessel", "label", "werte": [{"wert", "text", "von", "bis"}, …], "haupt", "text"}, …].
    haupt = Wert, der den größten Teil des Zeitraums gilt (z. B. für den Vergleich der Einordnung); text = alle Werte,
    bei einem Wechsel „nein, ab 01.12.2026 ja“. Felder ohne Wert im Zeitraum fehlen; Lücken gelten als unbekannt."""
    if not geraetebuch or not einsatz:
        return []
    von = max(von, einsatz["von"])
    bis = min(bis, einsatz["bis"] or bis)
    out = []
    for schluessel, feld in geraetebuch.get("felder", {}).items():
        werte = [w for w in einsatz.get("werte", []) if w["feld"] == schluessel
                 and w["von"] < bis and (w["bis"] is None or w["bis"] > von)]
        if not werte:
            continue
        werte.sort(key=lambda w: w["von"])
        anteil = lambda w: min(bis, w["bis"] or bis) - max(von, w["von"])  # noqa: E731
        haupt = max(reversed(werte), key=anteil)["wert"]
        teile = []
        for w in werte:
            t = wert_text(feld, w["wert"])
            teile.append(t if w["von"] <= von else f"ab {_zeitpunkt_text(w['von'])} {t}")
        out.append({"schluessel": schluessel, "label": feld["label"], "haupt": haupt, "text": ", ".join(teile),
                    "werte": [{"wert": w["wert"], "text": wert_text(feld, w["wert"]), "von": max(von, w["von"]),
                               "bis": min(bis, w["bis"] or bis)} for w in werte]})
    return out


def umfeld_wert(zeilen: list[dict], schluessel: str) -> str | None:
    """Hauptwert eines Felds aus umfeld(), z. B. classification → „residential“; None = fehlt oder unbekannt."""
    return next((z["haupt"] for z in zeilen if z["schluessel"] == schluessel), None)


def protokoll(geraetebuch: dict | None) -> dict | None:
    """Herkunft des Gerätebuchs für das Protokoll des Berichts (ohne Koordinaten und Werte)."""
    if not geraetebuch:
        return None
    q = geraetebuch["quelle"]
    return {"datei": q["datei"], "format": q["format"], "app_version": q["app_version"],
            "erstellt_utc": q["erstellt_utc"].isoformat(),
            "zeitraum": [t.isoformat() for t in q["zeitraum"]] if q["zeitraum"] else None,
            "station": geraetebuch["station"]["id"], "hinweise": geraetebuch["hinweise"]}
