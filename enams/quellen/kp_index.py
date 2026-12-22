"""Geomagnetische Aktivität im Berichtszeitraum: planetarer Kp-Index (3-Stunden-Werte) und Tageswert Ap (Architektur 7d).

Quelle: GFZ Helmholtz-Zentrum für Geowissenschaften, Potsdam, Webservice kp.gfz.de/app/json (je Abfrage ein Index,
deshalb zwei Abfragen: Kp und Ap). Abgefragt wird nur der Zeitraum; der Kp-Index ist planetar, Koordinaten werden nicht
übertragen. Nur Python-Standardbibliothek (urllib), keine Zugangsdaten nötig.

Lizenz CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Bedingungen laut GFZ: GFZ als Datenquelle nennen und
Matzka et al. (2021) zitieren; die Daten sind zusätzlich als Datensatz mit DOI veröffentlicht. Der Bericht nennt deshalb
Quelle, Lizenz mit Link, beide Zitate (QUELLE, LIZENZ, ZITATE) und die Aufbereitung (AUFBEREITUNG). Das Protokoll trägt
dieselben Angaben, weil die Rohdatei mit dem Bericht weitergegeben wird.

Die beiden Antworten kommen byte-genau in eine gemeinsame JSON-Datei {"Kp": <Antwort>, "Ap": <Antwort>} (roh); sie liegt
dem Bericht bei (…_Kp-gfz.json) und im Rohdaten-ZIP (kp/gfz.json). Mit lade_datei() entsteht eine neue Berichtsversion
aus genau diesen Daten, auch wenn das GFZ vorläufige Werte inzwischen durch endgültige ersetzt hat.
"""
from __future__ import annotations
import datetime as dt, hashlib, json, urllib.error, urllib.parse, urllib.request
from dataclasses import dataclass, field
from pathlib import Path

UTC = dt.timezone.utc
STANDARD = {"enabled": True, "timeout_s": 20, "url": "https://kp.gfz.de/app/json/"}
DIENST = "gfz"
DATEINAME = "kp/gfz.json"                       # Name im Rohdaten-ZIP
INTERVALL_H = 3
STURM_AB = 5.0                                  # ab Kp 5 geomagnetischer Sturm (NOAA-Skala G1)
UNRUHIG_AB = 4.0                                # Kp 4: aktiv/unruhig
QUELLE = "GFZ Helmholtz-Zentrum für Geowissenschaften, Potsdam"
LIZENZ = {"name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"}
ZITATE = [
    {"text": "Matzka, J., Stolle, C., Yamazaki, Y., Bronkalla, O., Morschhauser, A. (2021): The geomagnetic Kp index and "
             "derived indices of geomagnetic activity. Space Weather, 19, e2020SW002641.",
     "url": "https://doi.org/10.1029/2020SW002641"},
    {"text": "Matzka, J., Bronkalla, O., Tornow, K., Elger, K., Stolle, C. (2021): Geomagnetic Kp index. V. 1.0. "
             "GFZ Data Services.",
     "url": "https://doi.org/10.5880/Kp.0001"},
]
AUFBEREITUNG = ("Werte unverändert übernommen; für diesen Bericht in Drittelschreibweise dargestellt (z. B. 2+ für 2,333), "
                "Tagesmaximum des Kp berechnet, als Tabelle und Diagramm aufbereitet.")
STATUS = {"def": "endgültig", "pre": "vorläufig", "now": "vorläufig (Nowcast)"}


class KpFehler(Exception):
    """Kp-Index nicht verfügbar; der Text erscheint im Protokoll, der Bericht zeigt den Hinweistext."""


@dataclass
class KpIndex:
    werte: list[dict]                   # je 3-Stunden-Intervall: beginn (UTC), kp (0–9 in Dritteln), status (def/pre/now)
    tage: list[dict]                    # je Tag: tag, ap, status
    abruf: str = ""                     # Abrufzeit UTC oder Herkunft der Datei
    urls: list[str] = field(default_factory=list)
    roh: bytes = b""
    datei: str = DATEINAME

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.roh).hexdigest()

    @property
    def vorlaeufig(self) -> bool:
        return any(w["status"] != "def" for w in self.werte) or any(t["status"] != "def" for t in self.tage)


def parameter(cfg: dict) -> dict:
    return {**STANDARD, **cfg.get("kp_index", {})}


def kp_text(kp: float | None) -> str:
    """Drittelschreibweise der Kp-Skala: 2,0 -> „2o“, 2,333 -> „2+“, 2,667 -> „3-“; ohne Wert „–“."""
    if kp is None:
        return "–"
    ganz, rest = divmod(round(kp * 3), 3)
    return f"{ganz}o" if rest == 0 else f"{ganz}+" if rest == 1 else f"{ganz + 1}-"


# ---------- Abruf ----------

def url(p: dict, index: str, von: dt.date, bis: dt.date) -> str:
    q = {"start": f"{von.isoformat()}T00:00:00Z", "end": f"{bis.isoformat()}T23:59:59Z", "index": index}
    return f"{p['url']}?{urllib.parse.urlencode(q)}"


def _hole(adresse: str, timeout: float, programm: str) -> bytes:
    anfrage = urllib.request.Request(adresse, headers={"User-Agent": f"ENAMS-Auswertung/{programm}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as antwort:
            return antwort.read()
    except urllib.error.HTTPError as e:
        raise KpFehler(f"GFZ antwortet mit HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise KpFehler(f"GFZ nicht erreichbar ({getattr(e, 'reason', e)})") from None


def verbinde(roh_kp: bytes, roh_ap: bytes) -> bytes:
    """Beide Antworten byte-genau in einer JSON-Datei; vorher prüfen, dass jede für sich gültiges JSON ist."""
    for name, roh in (("Kp", roh_kp), ("Ap", roh_ap)):
        try:
            json.loads(roh)
        except ValueError:
            raise KpFehler(f"Antwort des GFZ ({name}) ist kein gültiges JSON") from None
    return b'{"Kp": ' + roh_kp.strip() + b', "Ap": ' + roh_ap.strip() + b"}\n"


def abrufen(von: dt.date, bis: dt.date, cfg: dict, programm: str = "") -> KpIndex:
    """Kp und Ap für [von, bis] (ganze Tage UTC) abrufen. Fehler -> KpFehler."""
    p = parameter(cfg)
    if not p["enabled"]:
        raise KpFehler("Abruf des Kp-Index in der Konfiguration abgeschaltet (kp_index.enabled)")
    jetzt = dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    urls = [url(p, "Kp", von, bis), url(p, "Ap", von, bis)]
    k = parse(verbinde(*(_hole(u, p["timeout_s"], programm) for u in urls)), von, bis)
    k.abruf, k.urls = f"abgerufen {jetzt}", urls
    return k


def lade_datei(pfad: Path, von: dt.date, bis: dt.date) -> KpIndex:
    """Gespeicherte Daten statt eines neuen Abrufs: die Kp-Datei eines früheren Berichts (…_Kp-gfz.json) oder dessen
    Rohdaten-ZIP (darin kp/gfz.json)."""
    import zipfile
    pfad = Path(pfad)
    if pfad.suffix.lower() == ".zip":
        with zipfile.ZipFile(pfad) as z:
            if DATEINAME not in z.namelist():
                raise KpFehler(f"{pfad.name} enthält keinen Kp-Index")
            roh = z.read(DATEINAME)
    else:
        roh = pfad.read_bytes()
    k = parse(roh, von, bis)
    k.abruf = f"aus gespeicherter Datei {pfad.name} (SHA-256 {k.sha256[:12]}…)"
    return k


# ---------- Auswertung ----------

def _zeit(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _reihe(d: dict, index: str) -> list[tuple[dt.datetime, float | None, str]]:
    werte, zeiten = d.get(index) or [], d.get("datetime") or []
    status = d.get("status") or d.get(f"{index}status") or ["?"] * len(zeiten)     # Ap: Schlüssel „Apstatus“
    if len(werte) != len(zeiten):
        raise KpFehler(f"Antwort des GFZ ({index}) ist unvollständig")
    return [(_zeit(z), None if w is None or w < 0 else float(w), s) for z, w, s in zip(zeiten, werte, status)]


def parse(roh: bytes, von: dt.date, bis: dt.date) -> KpIndex:
    try:
        d = json.loads(roh)
        kp, ap = d["Kp"], d["Ap"]
    except (ValueError, KeyError, TypeError):
        raise KpFehler("Datei enthält keinen Kp-Index des GFZ (erwartet: {\"Kp\": …, \"Ap\": …})") from None
    anfang = dt.datetime.combine(von, dt.time(), UTC)
    ende = dt.datetime.combine(bis + dt.timedelta(days=1), dt.time(), UTC)
    werte = [{"beginn": t, "kp": w, "status": s} for t, w, s in _reihe(kp, "Kp") if anfang <= t < ende and w is not None]
    tage = [{"tag": t.date(), "ap": w, "status": s} for t, w, s in _reihe(ap, "Ap") if anfang <= t < ende and w is not None]
    if not werte:
        raise KpFehler("GFZ liefert für den Zeitraum (noch) keinen Kp-Index")
    return KpIndex(sorted(werte, key=lambda w: w["beginn"]), sorted(tage, key=lambda t: t["tag"]), roh=roh)


def tageswerte(k: KpIndex, von: dt.date, bis: dt.date) -> list[dict]:
    """Je Tag des Zeitraums: acht Kp-Werte ab 00 UTC (None = noch kein Wert), Maximum, Ap und ob ein Wert vorläufig ist."""
    je_zeit = {w["beginn"]: w for w in k.werte}
    ap = {t["tag"]: t for t in k.tage}
    out, tag = [], von
    while tag <= bis:
        start = dt.datetime.combine(tag, dt.time(), UTC)
        slots = [je_zeit.get(start + dt.timedelta(hours=INTERVALL_H * i)) for i in range(24 // INTERVALL_H)]
        kps = [s["kp"] if s else None for s in slots]
        vorhanden = [x for x in kps if x is not None]
        out.append({"tag": tag, "kp": kps, "kp_text": [kp_text(x) for x in kps],
                    "kp_max": max(vorhanden, default=None), "kp_max_text": kp_text(max(vorhanden, default=None)),
                    "sturm": any(x >= STURM_AB for x in vorhanden),
                    "ap": ap[tag]["ap"] if tag in ap else None,
                    "vorlaeufig": any(s and s["status"] != "def" for s in slots) or (tag in ap and ap[tag]["status"] != "def"),
                    "vollstaendig": len(vorhanden) == len(slots)})
        tag += dt.timedelta(days=1)
    return out


def ki_eingabe(k: KpIndex, von: dt.date, bis: dt.date) -> dict:
    """Für das Sprachmodell: alle 3-Stunden-Werte in Drittelschreibweise, Tagesmaximum und Ap."""
    return {"quelle": "GFZ Potsdam, planetarer Kp-Index",
            "erklaerung": "geomagnetische Aktivität weltweit, nicht am Standort gemessen; Skala 0 bis 9 in Dritteln "
                          "(2+ = 2 1/3, 3- = 2 2/3); 3-Stunden-Intervalle ab 00 UTC; ab Kp 5 geomagnetischer Sturm; "
                          "Ap = Tageswert der Aktivität",
            "vorlaeufig": k.vorlaeufig,
            "tage": [{"tag": t["tag"].isoformat(), "kp_je_3h_ab_00_utc": t["kp_text"], "kp_max": t["kp_max_text"],
                      "ap": None if t["ap"] is None else round(t["ap"])} for t in tageswerte(k, von, bis)]}


def protokoll(k: KpIndex | None, fehler: str | None) -> dict:
    """Eintrag für das Protokoll-JSON (ohne Rohdaten, mit Prüfsumme, Quelle und Lizenz)."""
    if k is None:
        return {"verfuegbar": False, "grund": fehler}
    return {"verfuegbar": True, "dienst": DIENST, "quelle": QUELLE, "lizenz": LIZENZ, "zitate": ZITATE,
            "aufbereitung": AUFBEREITUNG, "abruf": k.abruf, "urls": k.urls, "datei": k.datei, "sha256": k.sha256,
            "werte": len(k.werte), "vorlaeufig": k.vorlaeufig}
