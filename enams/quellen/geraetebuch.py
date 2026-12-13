"""Import des Gerätebuchs (ODS, Entwurf). Die Zellpositionen stehen hier zentral;
ändert sich der Entwurf, wird nur diese Zuordnung angepasst.

Koordinaten (Spalten Breitengrad, Längengrad; Dezimalgrad, Süd und West negativ) werden schon beim Einlesen
auf KOORDINATEN_NACHKOMMASTELLEN gerundet (0,1° ≈ 11 km bzw. 7 km): Für Sonnenstand und Wetter reicht das,
und der genaue Standort gelangt so weder in Bericht noch Protokoll."""
from __future__ import annotations
import datetime as dt
import pandas as pd

KOPF_ZEILE_EINSAETZE = "Von"  # Zeile, in der die Einsatztabelle beginnt
KOORDINATEN_NACHKOMMASTELLEN = 1


def _text(v):
    return None if pd.isna(v) else str(v).strip()


def koordinate(v, grenze: float, name: str) -> float | None:
    """Zelle als Dezimalgrad (Zahl oder Text, Komma oder Punkt), gerundet; leer = None."""
    if v is None or (not isinstance(v, str) and pd.isna(v)) or str(v).strip() == "":
        return None
    try:
        x = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except ValueError:
        raise ValueError(f"Gerätebuch: {name} „{v}“ ist keine Zahl (Dezimalgrad, z. B. 49,9)") from None
    if not -grenze <= x <= grenze:
        raise ValueError(f"Gerätebuch: {name} {x} liegt außerhalb von ±{grenze:g}°")
    return round(x, KOORDINATEN_NACHKOMMASTELLEN)


def lese_geraetebuch(pfad: str) -> dict:
    df = pd.read_excel(pfad, engine="odf", header=None)
    station = {}
    for _, z in df.iterrows():
        werte = [_text(v) for v in z.tolist()]
        for i, w in enumerate(werte[:-1]):
            if w == "ENAMS-ID": station["id"] = int(float(werte[i + 1]))
            elif w == "Gerätename": station["name"] = werte[i + 1]
            elif w == "Geräte S/N": station["seriennummer"] = werte[i + 1].split(".")[0] if werte[i + 1] else None
    kopf_idx = df.index[df.iloc[:, 0].astype(str).str.strip() == KOPF_ZEILE_EINSAETZE][0]
    kopf = [_text(v) for v in df.loc[kopf_idx].tolist()]
    einsaetze = []
    for _, z in df.loc[kopf_idx + 1:].iterrows():
        r = dict(zip(kopf, z.tolist()))
        if pd.isna(r.get("Von")):
            continue
        bis = r.get("Bis")
        einsaetze.append({
            "station": station.get("id"),
            "von": pd.Timestamp(r["Von"]).to_pydatetime().replace(tzinfo=dt.timezone.utc),
            "bis": None if pd.isna(bis) else pd.Timestamp(bis).to_pydatetime().replace(tzinfo=dt.timezone.utc),
            "verantwortlicher": _text(r.get("Verantwortlicher")),
            "standort": _text(r.get("Standort")),
            "einordnung": _text(r.get("Einordnung (rural/residential/city)")),
            "merkmale": {"solaranlage": _text(r.get("Solaranlage"))},
            "lat": koordinate(r.get("Breitengrad"), 90, "Breitengrad"),
            "lon": koordinate(r.get("Längengrad"), 180, "Längengrad"),
            "land": (_text(r.get("Land")) or "").upper() or None,
        })
    return {"station": station, "einsaetze": einsaetze}


def einsatz_ende(einsatz: dict) -> dt.datetime | None:
    """Ende eines Einsatzes (ausschließlich). Bis ohne Uhrzeit ist ein Datum und zählt einschließlich: „Bis 30.11.“
    endet am 01.12. 00:00 UTC. Mit Uhrzeit endet der Einsatz genau dann. None = laufend."""
    bis = einsatz.get("bis")
    if bis is None:
        return None
    return bis + dt.timedelta(days=1) if bis.time() == dt.time() else bis


def einsatz_fuer(geraetebuch: dict, zeitpunkt_utc: dt.datetime) -> dict | None:
    """Einsatz, zu dem ein Messzeitpunkt gehört (bei einem Wechsel am selben Tag der zuerst eingetragene);
    None = Messung außerhalb aller Einsätze (wird gemeldet)."""
    for e in geraetebuch["einsaetze"]:
        ende = einsatz_ende(e)
        if e["von"] <= zeitpunkt_utc and (ende is None or zeitpunkt_utc < ende):
            return e
    return None


def einsatz_abschnitte(geraetebuch: dict, tage: list[dt.date]) -> list[dict]:
    """Berichtszeitraum nach Einsätzen aufteilen (je Einsatz ein eigener Bericht).

    Ein Tag (UTC) gehört zu jedem Einsatz, der einen Teil von ihm abdeckt; am Tag eines Wechsels also zu beiden
    Berichten. Tage ohne Einsatz bilden Abschnitte mit einsatz = None. teiltage nennt die Tage, die der Einsatz nur
    teilweise abdeckt oder mit einem anderen Einsatz teilt (Auf- oder Abbau, Wechsel des Standorts).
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
            if treffer[0] < dt.timedelta(days=1) or len(je_tag[tag]) > 1:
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
    """Einsätze mit Nummer für die Auswahl per --deployment, eine Zeile je Einsatz."""
    zeilen = []
    for i, e in enumerate(geraetebuch.get("einsaetze", []), 1):
        von = e["von"].date()
        bis = "laufend" if e.get("bis") is None else f"{einsatz_tage(e, max(heute, von))[1]:%d.%m.%Y}"
        zeilen.append(f"  {i:>2}  {von:%d.%m.%Y} – {bis:<10}  {e.get('standort') or '?'}")
    return "\n".join(zeilen) or "  (keine Einsätze eingetragen)"


def waehle_einsatz(geraetebuch: dict, auswahl: str, heute: dt.date) -> dict:
    """Einsatz nach Nummer (1 = erster Eintrag im Gerätebuch), „latest“ oder Standort (Groß-/Kleinschreibung egal,
    sonst genügt ein eindeutiger Teil des Namens). Nicht gefunden oder mehrdeutig: ValueError mit der Liste der Einsätze."""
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

