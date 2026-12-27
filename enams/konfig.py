"""Konfiguration in zwei Dateien.

- config.default.json: Default-Werte, liegt im Repository, enthält NIE Zugangsdaten.
- config.local.json:   wird beim ersten Start angelegt, bleibt dauerhaft erhalten, steht in .gitignore.
                       Enthält Zugangsdaten (Datenbank, Sprachmodell) und lokale Abweichungen.

Geladen wird: Default <- lokale Datei <- Umgebungsvariablen (für Docker-Secrets).

Quelle der Voreinstellungen ist STANDARD im jeweiligen Modul; abschnitt() mischt den Abschnitt der Konfiguration darüber.
config.default.json zeigt dieselben Werte vollständig, tests/test_konfig.py vergleicht beide. Abschnitte ohne STANDARD
(z. B. findings, dcf77, report) stehen nur in config.default.json. Frequenzen bekannter Sender: enams/frequenzliste.py.
"""
from __future__ import annotations
import copy, json, os, stat, sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
DEFAULT_PFAD = Path(os.environ.get("ENAMS_CONFIG_DEFAULT", WURZEL / "config.default.json"))
LOKAL_PFAD = Path(os.environ.get("ENAMS_CONFIG_LOCAL", WURZEL / "config.local.json"))

# Gerüst der lokalen Datei beim ersten Start; Werte trägt der Betreiber selbst ein.
LOKAL_VORLAGE = {
    "_note": "Lokale Konfiguration. Nicht veröffentlichen (steht in .gitignore). "
             "Werte hier überschreiben config.default.json.",
    "database": {"access": {"host": "", "port": 3306, "user": "", "password": ""}},
    "language_model": {"access": {"anthropic": {"api_key": ""}, "openai": {"api_key": ""}}},
}
# Schlüsselnamen, die in der Default-Datei leer bleiben müssen und nie in Bericht oder Protokoll gelangen (auch die früheren deutschen)
GEHEIM = {"passwort", "password", "api_schluessel", "api_key", "token", "secret"}
# Umgebungsvariablen haben Vorrang: Variable -> Pfad in der Konfiguration. Zu jeder gibt es <VARIABLE>_FILE mit dem Pfad
# einer Datei, die den Wert enthält (Docker-Secrets unter /run/secrets): Der Schlüssel bleibt dann in einer Datei auf
# dem Host und steht weder im Image noch in der Konfiguration oder den Umgebungsvariablen des Containers.
UMGEBUNG = {
    "ENAMS_DB_HOST": ("database", "access", "host"),
    "ENAMS_DB_USER": ("database", "access", "user"),
    "ENAMS_DB_PASSWORD": ("database", "access", "password"),
    "ENAMS_LLM_API_KEY": ("language_model", "access", "anthropic", "api_key"),
    "ENAMS_OPENAI_API_KEY": ("language_model", "access", "openai", "api_key"),
}


def _zusammenfuehren(basis: dict, ueber: dict) -> dict:
    out = copy.deepcopy(basis)
    for k, v in ueber.items():
        out[k] = _zusammenfuehren(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def geheimnisse_in(cfg, pfad: str = "") -> list[str]:
    """Pfade aller nicht-leeren Geheimnis-Felder (zum Schutz der Default-Datei)."""
    funde = []
    if isinstance(cfg, dict):
        for k, v in cfg.items():
            p = f"{pfad}.{k}" if pfad else k
            if k.lower() in GEHEIM and v not in ("", None):
                funde.append(p)
            funde += geheimnisse_in(v, p)
    return funde


def lege_lokal_an(pfad: Path = LOKAL_PFAD) -> bool:
    """Legt die lokale Datei beim ersten Start an (nur Besitzer darf lesen/schreiben). True = neu angelegt."""
    if pfad.exists():
        return False
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(LOKAL_VORLAGE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(pfad, stat.S_IRUSR | stat.S_IWUSR)
    return True


# Names below these paths are chosen freely (models, bands) or belong to a provider: not compared with the default file
FREIE_NAMEN = {"bands_khz", "ft8_khz", "language_model.models", "language_model.access"}


def unbekannte_schluessel(lokal: dict, default: dict, pfad: str = "") -> list[str]:
    """Paths in a local configuration that the default file does not have, e.g. misspelt or outdated names; they have no effect.
    Names starting with _ are comments."""
    out = []
    for k, v in lokal.items():
        if k.startswith("_"):
            continue
        hier = f"{pfad}.{k}" if pfad else k
        if k not in default:
            out.append(hier)
        elif isinstance(v, dict) and isinstance(default[k], dict) and hier not in FREIE_NAMEN:
            out += unbekannte_schluessel(v, default[k], hier)
    return out


def abschnitt(cfg: dict | None, name: str, standard: dict, **ueberschrieben) -> dict:
    """Parameters of one section: standard <- section of the configuration <- keyword arguments. Keys of the section that
    standard does not have are left out."""
    return {**standard, **{k: v for k, v in ((cfg or {}).get(name) or {}).items() if k in standard}, **ueberschrieben}


def lade(default_pfad: Path = DEFAULT_PFAD, lokal_pfad: Path | None = LOKAL_PFAD, umgebung: bool = True) -> dict:
    with open(default_pfad, encoding="utf-8") as fh:
        cfg = json.load(fh)
    funde = geheimnisse_in(cfg)
    if funde:
        raise ValueError(f"Zugangsdaten in {default_pfad} gefunden ({', '.join(funde)}) – gehören in die lokale Datei")
    if lokal_pfad is not None:
        if lege_lokal_an(lokal_pfad):
            print(f"Lokale Konfiguration angelegt: {lokal_pfad} – bitte Zugangsdaten eintragen.")
        with open(lokal_pfad, encoding="utf-8") as fh:
            lokal = json.load(fh)
        if unbekannt := unbekannte_schluessel(lokal, cfg):
            print(f"Hinweis: unbekannte Schlüssel in {lokal_pfad.name}, ohne Wirkung: {', '.join(unbekannt)}. Alle Namen stehen "
                  "in config.default.json, bekannte Sender in der Frequenzliste (knowledge.frequency_list).", file=sys.stderr)
        cfg = _zusammenfuehren(cfg, lokal)
    if umgebung:
        for var, pfad in UMGEBUNG.items():
            wert = os.environ.get(var) or _aus_datei(os.environ.get(f"{var}_FILE"), var)
            if wert:
                ziel = cfg
                for k in pfad[:-1]:
                    ziel = ziel.setdefault(k, {})
                ziel[pfad[-1]] = wert
    return cfg


def _aus_datei(pfad: str | None, var: str) -> str | None:
    """Wert aus der Datei von <VARIABLE>_FILE (Zeilenende entfernt); leere Datei (z. B. /dev/null als Platzhalter
    eines nicht eingerichteten Docker-Secrets) = nicht gesetzt. Fehlt die Datei: Fehler mit dem Namen der Variable."""
    if not pfad:
        return None
    try:
        return Path(pfad).read_text(encoding="utf-8").strip() or None
    except OSError as fehler:
        raise ValueError(f"{var}_FILE: Datei {pfad} nicht lesbar ({fehler.strerror})") from fehler


def standort(einsatz: dict | None, cfg: dict) -> tuple[dict, bool]:
    """Standort des Einsatzes laut Gerätebuch oder Default (Baunatal). Rückgabe: (standort, ist_default).
    Einsatzkoordinaten werden auf 0,1° gerundet verwendet (bewusst nicht der genaue Standort).
    ist_default=True muss der Bericht deutlich kennzeichnen (Architektur 7d, Standort-Default)."""
    from .quellen.geraetebuch import KOORDINATEN_NACHKOMMASTELLEN as n
    if einsatz and einsatz.get("lat") is not None and einsatz.get("lon") is not None:
        return {"name": einsatz.get("standort") or "Einsatzort", "lat": round(float(einsatz["lat"]), n),
                "lon": round(float(einsatz["lon"]), n), "land": einsatz.get("land") or "DE", "gerundet_grad": 10.0 ** -n}, False
    d = cfg["default_location"]                              # Konfiguration englisch, Standort intern wie im Gerätebuch
    return {"name": d["name"], "lat": d["lat"], "lon": d["lon"], "land": d.get("country") or "DE"}, True
