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


def einsatz_fuer(geraetebuch: dict, zeitpunkt_utc: dt.datetime) -> dict | None:
    """Einsatz, zu dem ein Messzeitpunkt gehört; None = Messung außerhalb aller Einsätze (wird gemeldet)."""
    for e in geraetebuch["einsaetze"]:
        if e["von"] <= zeitpunkt_utc and (e["bis"] is None or zeitpunkt_utc < e["bis"]):
            return e
    return None
