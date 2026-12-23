"""Mindestdauer der Prüfungen über mehrere Tage: Reicht der Zeitraum in keinem Band, ist das Ergebnis weder Befund noch
„kein Befund“ (erkenner.nicht_pruefbar). Schwellen und Kennwerte stammen aus den Helfern selbst (STANDARD, Konfiguration);
die Helfer brechen unter denselben Bedingungen ohne Merkmal ab."""
from __future__ import annotations
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
from .helfer import sprung, streuung, tagesgang, wetterbezug, wochengang
from .zeitreihen import bandpegel, basislinie


def _parameter(k, name: str, helfer) -> dict:
    return {**helfer.STANDARD, **{x: y for x, y in k.cfg.get(name, {}).items() if x in helfer.STANDARD}}


def _tage(n: int, noetig: int) -> str | None:
    return None if n >= noetig else f"zu kurzer Zeitraum: Tage mit genug Messwerten {n}, nötig {noetig}"


def _tagesgang(k, reihen: list) -> str | None:
    p = _parameter(k, "tagesgang", tagesgang)
    return _tage(max((len(tagesgang._tage(r.zeiten, r.pegel, k.raster_min)) for r in reihen), default=0), p["min_days"])


def _streuung(k, reihen: list) -> str | None:
    p, schritt = _parameter(k, "streuung", streuung), dt.timedelta(minutes=k.raster_min)
    return _tage(max((len(streuung.kurzzeit(r.zeiten, r.pegel, schritt, p["min_pairs"])) for r in reihen), default=0), p["min_days"])


def _sprung(k, reihen: list) -> str | None:
    p = _parameter(k, "sprung", sprung)
    n = max((int((~np.isnan(r.pegel)).sum()) for r in reihen), default=0)
    if n >= 2 * int(p["min_hours"] * 60 / k.raster_min):
        return None
    return f"zu kurzer Zeitraum: Messwerte für {n * k.raster_min // 60} h, nötig {2 * p['min_hours']} h"


def _wochengang(k, reihen: list) -> str | None:
    p, bester = _parameter(k, "wochengang", wochengang), 0
    tz = ZoneInfo(p["timezone"])
    for r in reihen:
        lokal = [t.astimezone(tz) for t, v in zip(r.zeiten, r.pegel) if not np.isnan(v)]
        tage = {t.date() for t in lokal}
        werktage = sum(d.weekday() < 5 for d in tage)
        je_woche: dict[tuple, list[int]] = {}                      # Messungen im Stundenfenster [werktags, am Wochenende]
        for t in lokal:
            if p["hours"][0] <= t.hour < p["hours"][1]:
                je_woche.setdefault(t.isocalendar()[:2], [0, 0])[t.weekday() >= 5] += 1
        wochen = sum(min(n) >= 6 for n in je_woche.values())
        if wochen >= p["min_weekends"] and werktage >= p["min_workdays"] and len(tage) - werktage >= p["min_weekend_days"]:
            return None
        bester = max(bester, wochen)
    return f"zu kurzer Zeitraum: Wochen mit Werktagen und Wochenende {bester}, nötig {p['min_weekends']}"


def _wetterbezug(k, reihen: list) -> str | None:
    p = _parameter(k, "wetterbezug", wetterbezug)
    for r in reihen:
        ok = ~np.isnan(r.pegel)
        if ok.sum() < p["min_hours"]:
            continue
        zs = [t for t, o in zip(r.zeiten, ok) if o]
        pegel = wetterbezug.stundenwerte(zs, r.pegel[ok] - basislinie(zs, r.pegel[ok], k.raster_min))
        if wetterbezug.bezug(pegel, k.wetter.stunden, p):          # mindestens ein Test war rechenbar
            return None
    return f"zu kurzer Zeitraum: weniger als {p['min_hours']} h mit Messwerten und Wetterdaten"


def zu_kurz(k) -> dict[str, str]:
    """Kategorie → Grund für alle Prüfungen, deren Mindestdauer in keinem Band erreicht ist."""
    reihen = bandpegel(k.spektren, k.cfg)
    gruende = {"SOLAR_WECHSELRICHTER": _tagesgang(k, reihen), "WOCHENMUSTER": _wochengang(k, reihen),
               "ERHOEHTE_STREUUNG": _streuung(k, reihen), "PEGELSPRUNG_DAUERHAFT": _sprung(k, reihen)}
    gruende["DAEMMERUNGSSTOERER"] = gruende["WIEDERKEHRENDER_STOERER"] = gruende["SOLAR_WECHSELRICHTER"]
    if k.wetter is not None and k.wetter.stunden:
        gruende["WETTERBEZUG"] = _wetterbezug(k, reihen)
    noetig = k.cfg["findings"]["systematic_min_days"]
    if len(k.tage) < noetig:
        gruende["SYSTEMATISCHE_LUECKE"] = f"zu kurzer Zeitraum: Tage {len(k.tage)}, nötig {noetig}"
    return {s: g for s, g in gruende.items() if g}
