"""Gerätedaten aus der Gerätedatenbank für den Bericht: Kalibrierdatum, Gerätesoftware und Umweltdaten (Architektur 4e).

Die Tages-ZIPs enthalten nur Spektren. Mit Zugriff auf die Gerätedatenbank (Bericht mit --aus-datenbank) holt der
Bericht diese Angaben zusätzlich; ohne Zugriff nennt er den Grund. Die Umweltdaten sind nicht kalibriert.
"""
from __future__ import annotations
import datetime as dt
import numpy as np

# Feld der Datenbank → Bezeichnung, Einheit, Nachkommastellen
UMWELT = {
    "Temp_Outside": ("Temperatur (Sensor „außen“)", "°C", 1),
    "Humidity": ("Relative Luftfeuchte", "%", 1),
    "Air_Pressure": ("Luftdruck", "hPa", 1),
    "V_Antenna": ("Antennenspannung", "V", 2),
    "CPU_Temp": ("CPU-Temperatur", "°C", 1),
}
OHNE_DATENBANK = "ohne_datenbank"   # Bericht ohne --aus-datenbank
NICHT_ERREICHBAR = "nicht_erreichbar"
GRUND = {OHNE_DATENBANK: "nicht abgerufen – Bericht ohne Gerätedatenbank erzeugt (Option --aus-datenbank)",
         NICHT_ERREICHBAR: "nicht abgerufen – Gerätedatenbank beim Erzeugen nicht erreichbar"}


def fehlt(status: str) -> dict:
    """Gerätedaten nicht verfügbar; der Text (GRUND) enthält bewusst keine Fehlermeldung mit Host oder Zugangsdaten."""
    return {"status": status, "grund": GRUND[status]}


def zusammenfassen(zeilen: list[dict], kalibrierung: dict) -> dict:
    """zeilen aus datenbank.lese_geraetedaten, kalibrierung aus datenbank.lese_kalibrierdatum."""
    zeilen = sorted(zeilen, key=lambda z: z["messzeit_utc"])
    software: list[dict] = []
    for z in zeilen:                                         # zusammenhängende Abschnitte gleicher Versionen
        if software and (software[-1]["r_vers"], software[-1]["p_vers"]) == (z["R_VERS"], z["P_VERS"]):
            software[-1].update(bis=z["messzeit_utc"], messungen=software[-1]["messungen"] + 1)
        else:
            software.append({"r_vers": z["R_VERS"], "p_vers": z["P_VERS"], "von": z["messzeit_utc"],
                             "bis": z["messzeit_utc"], "messungen": 1})
    umwelt = []
    for feld, (name, einheit, stellen) in UMWELT.items():
        werte = np.array([z[feld] for z in zeilen if z.get(feld) is not None], dtype=float)
        if len(werte):
            umwelt.append({"feld": feld, "name": name, "einheit": einheit, "stellen": stellen, "messungen": len(werte),
                           "min": float(werte.min()), "median": float(np.median(werte)), "max": float(werte.max())})
    return {"status": "ok", "kalibrierung": kalibrierung, "messungen": len(zeilen),
            "von": zeilen[0]["messzeit_utc"] if zeilen else None, "bis": zeilen[-1]["messzeit_utc"] if zeilen else None,
            "software": software, "umwelt": umwelt}


def protokoll(g: dict | None) -> dict:
    """Für das Protokoll (JSON): Zeitpunkte als ISO-Text."""
    g = g or fehlt(OHNE_DATENBANK)

    def iso(x):
        return x.isoformat() if isinstance(x, (dt.date, dt.datetime)) else x
    if g["status"] != "ok":
        return dict(g)
    return {**g, "von": iso(g["von"]), "bis": iso(g["bis"]),
            "kalibrierung": {**g["kalibrierung"], "datum": iso(g["kalibrierung"]["datum"])},
            "software": [{**s, "von": iso(s["von"]), "bis": iso(s["bis"])} for s in g["software"]]}
