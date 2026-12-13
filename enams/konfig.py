"""Konfiguration in zwei Dateien.

- config.default.json: Default-Werte, liegt im Repository, enthält NIE Zugangsdaten.
- config.local.json:   wird beim ersten Start angelegt, bleibt dauerhaft erhalten, steht in .gitignore.
                       Enthält Zugangsdaten (Datenbank, Sprachmodell) und lokale Abweichungen.

Geladen wird: Default <- lokale Datei <- Umgebungsvariablen (für Docker-Secrets).
"""
from __future__ import annotations
import copy, json, os, stat
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
DEFAULT_PFAD = Path(os.environ.get("ENAMS_CONFIG_DEFAULT", WURZEL / "config.default.json"))
LOKAL_PFAD = Path(os.environ.get("ENAMS_CONFIG_LOCAL", WURZEL / "config.local.json"))

# Gerüst der lokalen Datei beim ersten Start; Werte trägt der Betreiber selbst ein.
LOKAL_VORLAGE = {
    "_hinweis": "Lokale Konfiguration. Nicht veröffentlichen (steht in .gitignore). "
                "Werte hier überschreiben config.default.json.",
    "datenbank": {"zugang": {"host": "", "port": 3306, "benutzer": "", "passwort": ""}},
    "sprachmodell": {"zugang": {"anthropic": {"api_schluessel": ""}, "openai": {"api_schluessel": ""}}},
}
# Schlüsselnamen, die in der Default-Datei leer bleiben müssen
GEHEIM = {"passwort", "password", "api_schluessel", "api_key", "token", "secret"}
# Umgebungsvariablen haben Vorrang (z. B. Docker-Secrets): Variable -> Pfad in der Konfiguration
UMGEBUNG = {
    "ENAMS_DB_HOST": ("datenbank", "zugang", "host"),
    "ENAMS_DB_USER": ("datenbank", "zugang", "benutzer"),
    "ENAMS_DB_PASSWORD": ("datenbank", "zugang", "passwort"),
    "ENAMS_LLM_API_KEY": ("sprachmodell", "zugang", "anthropic", "api_schluessel"),
    "ENAMS_OPENAI_API_KEY": ("sprachmodell", "zugang", "openai", "api_schluessel"),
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


# Umbenannte Abschnitte (Programmversion 0.2.0): alter Name -> neuer Name; lokale Dateien bleiben gültig.
UMBENANNT = {"findings": "merkmale"}


def _alte_schluessel(lokal: dict) -> dict:
    """Abschnitte mit altem Namen aus einer lokalen Konfiguration unter dem neuen Namen übernehmen."""
    for alt, neu in UMBENANNT.items():
        if alt in lokal:
            lokal[neu] = {**lokal.pop(alt), **lokal.get(neu, {})}
            print(f"Hinweis: Abschnitt „{alt}“ der lokalen Konfiguration heißt jetzt „{neu}“ – bitte umbenennen.")
    return lokal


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
            cfg = _zusammenfuehren(cfg, _alte_schluessel(json.load(fh)))
    if umgebung:
        for var, pfad in UMGEBUNG.items():
            if os.environ.get(var):
                ziel = cfg
                for k in pfad[:-1]:
                    ziel = ziel.setdefault(k, {})
                ziel[pfad[-1]] = os.environ[var]
    return cfg


def standort(einsatz: dict | None, cfg: dict) -> tuple[dict, bool]:
    """Standort des Einsatzes laut Gerätebuch oder Default (Baunatal). Rückgabe: (standort, ist_default).
    Einsatzkoordinaten werden auf 0,1° gerundet verwendet (bewusst nicht der genaue Standort).
    ist_default=True muss der Bericht deutlich kennzeichnen (Architektur 7d, Standort-Default)."""
    from .quellen.geraetebuch import KOORDINATEN_NACHKOMMASTELLEN as n
    if einsatz and einsatz.get("lat") is not None and einsatz.get("lon") is not None:
        return {"name": einsatz.get("standort") or "Einsatzort", "lat": round(float(einsatz["lat"]), n),
                "lon": round(float(einsatz["lon"]), n), "land": einsatz.get("land") or "DE", "gerundet_grad": 10.0 ** -n}, False
    return dict(cfg["standort_default"]), True
