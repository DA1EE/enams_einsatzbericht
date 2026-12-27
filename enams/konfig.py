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
import copy, json, os, stat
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
# Schlüsselnamen, die in der Default-Datei leer bleiben müssen (auch die alten deutschen)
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


# Umbenannte Schlüssel: alter Name -> neuer Name; lokale Dateien mit alten Namen bleiben gültig.
# Alle Schlüssel sind englisch; die Abschnitte der Analyse-Helfer heißen wie der Helfer (z. B. tagesgang).
# Der Abschnitt findings hieß von 0.2.0 an merkmale und heißt jetzt wieder findings.
UMBENANNT = {
    # Abschnitte
    "standort_default": "default_location", "datenbank": "database", "sprachmodell": "language_model",
    "bericht": "report", "wetter": "weather", "wissen": "knowledge", "protokoll": "intervention_log",
    "merkmale": "findings", "stoerbilder": "interference_patterns", "rundfunk_khz": "broadcast_khz",
    "baender_khz": "bands_khz",
    # Schlüssel
    "_hinweis": "_note", "_ausgeschlossen": "_excluded", "ab_khz": "start_khz", "abstand_khz": "spacing_khz",
    "aktiv": "enabled", "anbieter": "provider", "auswahl": "default", "baender": "bands",
    "bandbreiten_schwelle_db": "bandwidth_threshold_db", "bekannte": "known", "bekannte_khz": "known_khz",
    "benutzer": "user", "bis_khz": "to_khz", "boden_khz": "floor_khz",
    "daemmerung_toleranz_min": "twilight_tolerance_min", "denken": "think",
    "ereignis_min_messungen": "event_min_measurements", "erwartung_dbuvm": "expected_dbuvm", "faktor": "factor",
    "faktor_mad": "factor_mad", "fenster": "window", "fenster_bloecke": "window_blocks", "fenster_min": "window_min",
    "frequenz_ueberdeckung_min": "frequency_overlap_min", "geraetefehler_abfall_db": "device_fault_drop_db",
    "glatt_khz": "smoothing_khz", "gleichlauf_db": "sync_db", "gleichlauf_schritte": "sync_steps",
    "hochpass_h": "highpass_h", "impuls_max_messungen": "impulse_max_measurements",
    "kalibrier_toleranz_db": "calibration_tolerance_db", "kamm_min_linien": "comb_min_lines", "kante_db": "edge_db",
    "katalog": "catalog", "korrelation_min": "correlation_min", "land": "country", "max_abstand_km": "max_distance_km",
    "max_anteil": "max_fraction", "max_breite_bins": "max_width_bins", "max_dauer_h": "max_duration_h",
    "max_je_band": "max_per_band", "max_spruenge": "max_jumps", "max_tiefe": "max_depth",
    "min_anteil": "min_fraction", "min_anteil_gueltig": "min_fraction_valid", "min_anteil_tage": "min_fraction_days",
    "min_breite_mhz": "min_width_mhz", "min_dauer_min": "min_duration_min", "min_gleichlauf": "min_sync",
    "min_hub_db": "min_swing_db", "min_kohaerenz": "min_coherence", "min_messungen": "min_measurements",
    "min_paare": "min_pairs", "min_periode_r": "min_period_r", "min_r_einstrahlung": "min_r_irradiance",
    "min_r_sonne": "min_r_sun", "min_regenstunden": "min_rain_hours", "min_rueckkehr_stunden": "min_return_hours",
    "min_steilheit": "min_steepness", "min_stunden": "min_hours", "min_tage": "min_days",
    "min_werktage": "min_workdays", "min_wochenenden": "min_weekends",
    "min_zaehne": "min_teeth", "modell": "model", "modelle": "models", "nachbarn": "neighbors",
    "nachlauf_min": "trailing_min", "neigung_min_niveau_db": "slope_min_level_db",
    "neigung_schwelle_db": "slope_threshold_db", "notch_umgebung_khz": "notch_neighborhood_khz",
    "offen_boden_quantil": "open_floor_quantile", "ref_toleranz_db": "ref_tolerance_db",
    "referenz_bandbreite": "reference_bandwidth", "regen_schwelle_db": "rain_threshold_db",
    "rohdaten_zip_automatisch": "raw_data_zip_automatic", "rohdaten_zip_manuell": "raw_data_zip_manual",
    "rueckkehr_anteil": "return_fraction", "rueckkehr_db": "return_db", "schwelle_breit_db": "threshold_wide_db",
    "schwelle_db": "threshold_db", "sender_aus_toleranz_db": "transmitter_off_tolerance_db",
    "spektren_bandbreite": "spectra_bandwidth", "spektren_zeitpunkte_utc": "spectra_times_utc",
    "standort": "location", "stunden": "hours", "systematisch_min_tage": "systematic_min_days",
    "tabelle_kalibrierung": "table_calibration", "tabelle_messungen": "table_measurements",
    "toleranz_abstand": "tolerance_spacing", "toleranz_db": "tolerance_db",
    "toleranz_schritte": "tolerance_steps", "uebersicht_block_khz": "overview_block_khz", "versatz_khz": "offset_khz",
    "versuche": "attempts", "von_khz": "from_khz", "wiederkehr": "recurrence", "zeitzone": "timezone",
    "zeitzone_erfassung": "entry_timezone", "zugang": "access",
    "zusammenfassen_max_abstand_min": "merge_max_gap_min",
    "api_schluessel": "api_key", "passwort": "password",   # nur Schlüsselnamen; geheimnis-pruefung: ignorieren
    # nur in den Voreinstellungen der Helfer (STANDARD), in der Konfiguration überschreibbar
    "max_ordnung": "max_order", "bekannte_toleranz_khz": "known_tolerance_khz", "periode_min_khz": "period_min_khz",
    "periode_max_khz": "period_max_khz",
}
# Unter diesen Pfaden stehen frei gewählte Namen (Bänder, Modelle, Anbieter): sie bleiben, wie sie sind.
FREIE_NAMEN = {"bands_khz", "ft8_khz", "language_model.models", "language_model.access", "language_model.models._excluded"}


def _umbenennen(d: dict, alt: list[str], pfad: str = "", alter_pfad: str = "") -> dict:
    """Schlüssel mit altem Namen rekursiv umbenennen (pfad: neuer Pfad von d); alte Pfade in alt sammeln."""
    out: dict = {}
    for k, v in d.items():
        neu = k if pfad in FREIE_NAMEN and not k.startswith("_") else UMBENANNT.get(k, k)
        bisher = f"{alter_pfad}.{k}" if alter_pfad else k
        if neu != k:
            alt.append(bisher)
        unter = f"{pfad}.{neu}" if pfad else neu
        if isinstance(v, dict):
            v = _umbenennen(v, alt, unter, bisher)
        elif isinstance(v, list):
            v = [_umbenennen(x, alt, unter, bisher) if isinstance(x, dict) else x for x in v]
        out[neu] = {**v, **out[neu]} if isinstance(out.get(neu), dict) and isinstance(v, dict) else v
    return out


# Settings that moved to the frequency list. A value in a local file has no effect any more, so loading says so.
IN_DER_FREQUENZLISTE = (("raster", "known"), ("linien", "known_khz"), ("broadcast_khz",))


def _in_die_frequenzliste(lokal: dict) -> None:
    """Removes the settings of IN_DER_FREQUENZLISTE from a local configuration, with a note."""
    funde = []
    for *abschnitte, name in IN_DER_FREQUENZLISTE:
        d = lokal
        for a in abschnitte:
            d = d.get(a) or {}
        if name in d:
            del d[name]
            funde.append(".".join([*abschnitte, name]))
    if funde:
        print(f"Hinweis: {', '.join(funde)} in der lokalen Konfiguration ohne Wirkung. Rundfunkbänder und bekannte Sender stehen "
              "jetzt in der Frequenzliste; eine eigene Liste nennt knowledge.frequency_list.")


def abschnitt(cfg: dict | None, name: str, standard: dict, **ueberschrieben) -> dict:
    """Parameters of one section: standard <- section of the configuration <- keyword arguments. Keys of the section that
    standard does not have are left out."""
    return {**standard, **{k: v for k, v in ((cfg or {}).get(name) or {}).items() if k in standard}, **ueberschrieben}


def _alte_schluessel(lokal: dict) -> dict:
    """Schlüssel mit altem (deutschem) Namen aus einer lokalen Konfiguration unter dem neuen Namen übernehmen."""
    alt: list[str] = []
    lokal = _umbenennen(lokal, alt)
    if alt:
        print(f"Hinweis: Die lokale Konfiguration verwendet alte Schlüsselnamen ({', '.join(alt[:5])}"
              f"{', …' if len(alt) > 5 else ''}); sie gelten weiter, heißen jetzt aber englisch – bitte umbenennen.")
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
            lokal = _alte_schluessel(json.load(fh))
        _in_die_frequenzliste(lokal)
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
