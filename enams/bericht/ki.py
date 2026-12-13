"""KI-Interpretation des Berichts (Architektur 7d, 7g, 7h): Kernaussagen für die Zusammenfassung und Interpretation für
Abschnitt 7, formuliert von einem Sprachmodell (Claude in der Cloud oder ein lokales Modell über Ollama).

- Eingabe: nur Kennzahlen, Merkmale, Störbilder, Eingriffe (ohne Personen und Notizen) und das Wissen aus dem Katalog
  mit Historie (wissen.ki_eintraege); keine Rohdaten, keine Bericht-ID, keine Formularangaben.
- Prüfung: Jede Zahl im Text muss in der Eingabe stehen (gerundet erlaubt), jeder Verweis auf ein vorhandenes Merkmal,
  Störbild oder einen Abschnitt zeigen. Sonst wird der Text verworfen und neu erzeugt (sprachmodell.versuche).
- Ausfall: fehlt der Zugang, ist das Modell nicht erreichbar oder besteht kein Versuch die Prüfung, entsteht der Bericht
  ohne KI-Texte mit dem Hinweis „Interpretation nicht verfügbar“; der Grund steht im Protokoll.

Anbieter (Konfiguration im Abschnitt „sprachmodell“):
- anthropic: Claude über das offizielle Python-SDK; Zugang aus sprachmodell.api_schluessel (lokale Datei oder
  ENAMS_LLM_API_KEY), sonst aus ANTHROPIC_API_KEY bzw. `ant auth login`.
- ollama: lokales Modell über die Ollama-Schnittstelle /api/chat (sprachmodell.url), nur Python-Standardbibliothek;
  Antwort im selben JSON-Schema (Parameter format), Kontextlänge passend zur Eingabe (num_ctx).
"""
from __future__ import annotations
import datetime as dt, hashlib, http.client, json, math, re, time, urllib.error, urllib.request
from dataclasses import dataclass, field

KI_NICHT_VERFUEGBAR = "Interpretation nicht verfügbar"
STANDARD = {"aktiv": True, "anbieter": "anthropic", "modell": "claude-opus-5-5", "effort": "high", "fallbacks": "default",
            "versuche": 3, "timeout_s": 300, "max_tokens": 16000, "url": "http://127.0.0.1:11434", "denken": None,
            "num_ctx": None}
ANBIETER = {"anthropic": "Anthropic, Cloud", "ollama": "lokal, Ollama"}
ZEICHEN_JE_TOKEN = 2.5                                 # vorsichtige Schätzung für JSON mit deutschem Text (num_ctx)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
METHODE = ("Das ENAMS-Gerät misst die elektrische Feldstärke von ca. 66 kHz bis 31 MHz als Spektrum: RMS-Werte mit einer "
           "Bin-Breite von ca. 305 Hz und Peak-Werte mit ca. 9,8 kHz, jeweils in dB(µV/m). Die Auswertung vergleicht die "
           "Messwerte mit der Rauschkategorie Rural nach ITU-R P.372 bei gleicher Bandbreite (Angabe in dB über Rural). "
           "Die Antennenprüfung nutzt den Träger des Zeitzeichensenders DCF77 als Referenz. Die Bänder 160 m bis 10 m "
           "(1,8 bis 29,7 MHz) sind Amateurfunkbänder im Grenz- und Kurzwellenbereich.")

SYSTEM = """Du ordnest die automatische Auswertung einer ENAMS-Messstation ein. ENAMS misst den Rauschpegel im Lang-, Mittel- \
und Kurzwellenbereich, damit Funkamateure Störquellen an ihrem Standort erkennen und belegen können. Die Eingaben stammen \
aus versionierten, deterministischen Analyseprogrammen: Kennzahlen, nummerierte Merkmale, Störbilder (Großbuchstaben, \
Störer-Merkmale mit vermutlich gleicher Ursache), Eingriffe vor Ort (Kleinbuchstaben) und je vorkommender Kategorie die \
Beschreibung aus dem Wissenskatalog mit der Historie früherer Berichte und den Nummern ihrer Merkmale (vorkommen).

Deine Texte stehen im Einsatzbericht, blau markiert als KI-Interpretation, neben den Tabellen mit den Messwerten. Leser \
sind Funkamateure und Messtechniker. Schreibe auf Deutsch, sachlich und knapp, ohne Markdown.

Liefere zwei Teile:
1. kernaussagen: 3 bis 5 Sätze mit den wichtigsten Aussagen des Berichts, je ein Satz pro Eintrag.
2. interpretation: 2 bis 5 Absätze für Abschnitt 7 (Bewertung). Ordne ein, ob die Messung plausibel ist, was Rauschpegel \
und Störbilder über den Standort aussagen, welche Ursachen laut Wissenskatalog in Frage kommen und wie gut die Merkmale sie \
stützen, und welche Prüfungen oder Maßnahmen sich anbieten. Nenne Einschränkungen (fehlende oder ungültige Messungen, \
Ersatzstandort) und auch negative Ergebnisse. Die Zahlen stehen schon in den Tabellen; wiederhole nur die, die eine Aussage \
tragen.

Regeln:
- Verwende nur Zahlen, die in den Eingaben stehen; Runden ist erlaubt. Die Katalogtexte beschreiben typische Werte einer \
Kategorie; als Ergebnis dieser Messung nennst du nur Werte aus Kennzahlen, Merkmalen und Störbildern. Berechne keine neuen Werte (keine Differenzen, \
Summen, Anteile, Umrechnungen in Ortszeit) und schätze keine. Ein Programm prüft jede Zahl; ein Text mit einer anderen Zahl \
wird verworfen.
- Zahlen im deutschen Format: Komma als Dezimalzeichen, keine Tausendertrennzeichen. Zeiten in UTC wie in den Eingaben, \
Datum als TT.MM.
- Jeder Eintrag nennt in den Feldern merkmale, stoerbilder und abschnitte, worauf er sich stützt; jede Kernaussage hat \
mindestens einen Verweis. Erlaubt sind nur Merkmalsnummern, Störbild-Kennungen und Abschnitte aus den Eingaben. Das \
Programm setzt die Verweise selbst hinter den Text; schreibe sie nicht zusätzlich in den Text.
- Ursachen, die die Merkmale nicht eindeutig belegen, formulierst du als Hypothese („spricht für“, „möglicherweise“). \
Behaupte nichts, was nicht aus den Eingaben folgt."""

_EINTRAG = {"type": "object", "additionalProperties": False, "required": ["text", "merkmale", "stoerbilder", "abschnitte"],
            "properties": {"text": {"type": "string"}, "merkmale": {"type": "array", "items": {"type": "integer"}},
                           "stoerbilder": {"type": "array", "items": {"type": "string"}},
                           "abschnitte": {"type": "array", "items": {"type": "string"}}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["kernaussagen", "interpretation"],
          "properties": {"kernaussagen": {"type": "array", "items": _EINTRAG},
                         "interpretation": {"type": "array", "items": _EINTRAG}}}


class KIFehler(Exception):
    """Das Sprachmodell hat keine verwertbare Antwort geliefert. endgueltig: ein weiterer Versuch hilft nicht."""

    def __init__(self, text: str, endgueltig: bool = False):
        super().__init__(text)
        self.endgueltig = endgueltig


@dataclass
class Interpretation:
    verfuegbar: bool
    grund: str = ""                                    # warum nicht verfügbar
    kernaussagen: list[dict] = field(default_factory=list)
    interpretation: list[dict] = field(default_factory=list)
    protokoll: dict = field(default_factory=dict)


def parameter(cfg: dict) -> dict:
    return {**STANDARD, **{k: v for k, v in (cfg.get("sprachmodell") or {}).items() if v not in ("", None)}}


# ---------------------------------------------------------------- Eingabe

def abschnitte(stoerbilder_abschnitt: str) -> dict[str, tuple[str, str]]:
    """Abschnitte, auf die KI-Texte verweisen dürfen: Nummer -> (Titel, Sprungmarke im Bericht)."""
    return {"4": ("Messbedingungen und Durchführung", "abschnitt-4"), "4.1": ("Antennenprüfung mit DCF77", "dcf77"),
            "4.2": ("Eingriffe vor Ort", "eingriffe"), "5": ("Daten und Auswertung", "abschnitt-5"),
            "5.1": ("Merkmale der Plausibilitätsprüfung", "merkmale"), "5.2": ("Ungültige Messungen", "verworfen"),
            "6": ("Ergebnisse", "abschnitt-6"), "6.1": ("Kennzahlen je Band", "kennzahlen-baender"),
            stoerbilder_abschnitt: ("Störbilder", "stoerbilder"), "7": ("Bewertung", "abschnitt-7"),
            "Anhang B": ("Verzeichnis aller Merkmale", "merkmalsverzeichnis")}


def _prozent(x):
    return None if x is None else round(x * 100, 1)


def eingabe(*, zeitraum: dict, raster_min: int, baender: list[str], kz, merkmale: list[dict], stoerbilder: list[dict],
            eingriffe: list[dict], standort_ist_default: bool, einsatz: dict | None, dcf_cfg: dict, kategorien_rural: dict,
            wissen_eintraege: list[dict], abschnitte_liste: dict) -> dict:
    """Alles, was das Sprachmodell erhält. Bewusst ohne Rohdaten, Bericht-ID, Koordinaten, Personen und Notizen.
    merkmale: Zeilen der Merkmalstabelle (erzeugen._merkmal_zeilen). Je Kategorie nur das Katalogwissen, die Historie und
    die Nummern der Merkmale; deren Text und Zeit stehen einmal in „merkmale“ (hält die Eingabe für lokale Modelle klein)."""
    ref = dcf_cfg.get("referenz_bandbreite")
    dcf = None
    if kz.dcf:
        dcf = {"referenz_bandbreite": ref, "erwartung_dbuvm": dcf_cfg.get("erwartung_dbuvm"),
               "toleranz_db": dcf_cfg.get("toleranz_db"), "gueltig_von_dbuvm": kz.dcf.get("gueltig_von"),
               "gueltig_bis_dbuvm": kz.dcf.get("gueltig_bis"), "plausibel": kz.dcf_plausibel,
               "je_bandbreite": {bw: {"median_dbuvm": w.get("median"), "anteil_gueltig_prozent": _prozent(w.get("anteil_gueltig"))}
                                 for bw, w in kz.dcf.items() if isinstance(w, dict)}}
    solar = ((einsatz or {}).get("merkmale") or {}).get("solaranlage")
    return {
        "methode": METHODE,
        "bericht": {"zeitraum": zeitraum["lesbar"], "erster_tag": zeitraum["von"].isoformat(), "letzter_tag": zeitraum["bis"].isoformat(),
                    "tage": zeitraum["tage"], "tage_mit_daten": zeitraum["tage_mit_daten"], "raster_min": raster_min,
                    "baender": baender, "standort_unbekannt_ersatzstandort": standort_ist_default,
                    **({"solaranlage_laut_geraetebuch": solar} if solar else {})},
        "abschnitte": {nr: titel for nr, (titel, _) in abschnitte_liste.items()},
        "kennzahlen": {
            "datenabdeckung_prozent": _prozent(kz.abdeckung), "messungen": kz.messungen, "messungen_erwartet": kz.erwartet,
            "merkmale_je_schwere": kz.merkmale_je_schwere, "dcf77": dcf,
            "einordnung_laut_geraetebuch": kz.einordnung_geraetebuch, "kategorie_gemessen": kz.kategorie_gemessen,
            "median_aller_baender_db_ueber_rural": kz.kategorie_median,
            "rauschkategorien_db_ueber_rural": kategorien_rural,
            "baender_db_ueber_rural": [{"band": b.band, "median_tag": b.median_tag, "median_nacht": b.median_nacht,
                                         "median_gesamt": b.median_gesamt} for b in kz.baender],
            "stoerer_merkmale": kz.stoerer, "stoerbilder": kz.stoerbilder,
            "ungueltige_messungen": kz.ungueltig},
        "merkmale": [{"nr": f["nr"], "kategorie": f["kategorie"], "titel": f["kategorie_titel"], "schwere": f["schwere"],
                      "tage": f["tage"], "zeit_utc": f["zeit"], "text": f["text"], **({"stoerbild": f["stoerbild"]} if f["stoerbild"] else {})}
                     for f in merkmale],
        "stoerbilder": [{"kennung": s["kennung"], "kategorien": [k["titel"] for k in s["kategorien"]], "merkmale": s["merkmale"],
                         "zeitbereiche_utc": s["zeit"], "frequenz_mhz": s["frequenz"], "grundlage": s["grundlage"],
                         "dauer_h": s["dauer_h"], "erhoehung_db": s["erhoehung_db"], "prioritaet_dbh": s["prioritaet_dbh"]}
                        for s in stoerbilder],
        "eingriffe": [{"buchstabe": e["buchstabe"], "zeit_utc": e["beginn_utc"].astimezone(dt.timezone.utc).isoformat(),
                       "art": e["art"], "geraet": e["geraet"], "messbar": e["messbar"],
                       "wirkung": [{"band": w["band"], "differenz_db": w["differenz_db"], "merkmal": w["nr"]} for w in e["wirkung"]]}
                      for e in eingriffe],
        "kategorien": [{**{k: v for k, v in e.items() if k != "aktuell"}, "vorkommen": [a["merkmal"] for a in e["aktuell"]]}
                       for e in wissen_eintraege],
    }


# ---------------------------------------------------------------- Zahlenprüfung

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?")
_ZAHL = re.compile(r"(?<![A-Za-zÄÖÜäöüß_\d])(?<![A-Za-z]\.)\d+(?:[.,:]\d+)*")   # nicht in Bezeichnern wie DCF77, FT8, P.372


@dataclass
class Erlaubt:
    werte: set[float] = field(default_factory=set)
    formen: set[tuple] = field(default_factory=set)    # Datum/Uhrzeit: (Trenner, Teile als int)


def _iso_formen(m: re.Match, erlaubt: Erlaubt) -> None:
    j, mo, t = (int(x) for x in m.group(0)[:10].split("-"))
    erlaubt.formen |= {(".", (t, mo)), (".", (t, mo, j))}
    erlaubt.werte.add(float(j))
    if m.group(1):
        erlaubt.formen |= {(":", (int(m.group(1)), int(m.group(2))))}


def _token_eingabe(tok: str, erlaubt: Erlaubt) -> None:
    if "," in tok and tok.count(",") == 1 and not set(tok) & {".", ":"}:
        erlaubt.werte.add(float(tok.replace(",", ".")))
    elif ":" in tok:
        erlaubt.formen.add((":", tuple(int(x) for x in tok.split(":"))[:2]))
    elif "." in tok:
        teile = tuple(int(x) for x in tok.split("."))
        erlaubt.formen.add((".", teile))
        if len(teile) == 3:
            erlaubt.formen.add((".", teile[:2]))
        if len(teile) == 2:
            erlaubt.werte.add(float(tok))
    elif tok.isdigit():
        erlaubt.werte.add(float(tok))
    else:                                               # z. B. „1,5,3“: Einzelzahlen
        for x in re.split(r"[.,:]", tok):
            erlaubt.werte.add(float(x))


def erlaubte_zahlen(obj, erlaubt: Erlaubt | None = None) -> Erlaubt:
    """Alle Zahlen der Eingabe: Werte (für gerundete Angaben) und Datums-/Uhrzeitformen."""
    erlaubt = erlaubt or Erlaubt()
    if isinstance(obj, bool) or obj is None:
        pass
    elif isinstance(obj, (int, float)):
        erlaubt.werte.add(abs(float(obj)))
        if isinstance(obj, float) and 0 < abs(obj) <= 1:           # Anteile dürfen als Prozent erscheinen
            erlaubt.werte.add(abs(obj) * 100)
    elif isinstance(obj, str):
        for m in _ISO.finditer(obj):
            _iso_formen(m, erlaubt)
        for tok in _ZAHL.findall(_ISO.sub(" ", obj)):
            _token_eingabe(tok, erlaubt)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            erlaubte_zahlen(k, erlaubt)
            erlaubte_zahlen(v, erlaubt)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            erlaubte_zahlen(v, erlaubt)
    elif isinstance(obj, (dt.date, dt.datetime)):
        erlaubte_zahlen(obj.isoformat(), erlaubt)
    return erlaubt


def _passt(wert: float, stellen: int, erlaubt: Erlaubt) -> bool:
    toleranz = 0.5 * 10 ** -stellen + 1e-9
    return any(abs(x - wert) <= toleranz for x in erlaubt.werte)


def fremde_zahlen(text: str, erlaubt: Erlaubt) -> list[str]:
    """Zahlen im Text, die sich nicht (auch nicht gerundet) aus der Eingabe ergeben."""
    fremd = []
    for m in _ISO.finditer(text):
        e = Erlaubt()
        _iso_formen(m, e)
        if not e.formen <= erlaubt.formen:
            fremd.append(m.group(0))
    for tok in _ZAHL.findall(_ISO.sub(" ", text)):
        tok = tok.rstrip(".")
        if "," in tok and tok.count(",") == 1 and not set(tok) & {".", ":"}:
            ok = _passt(float(tok.replace(",", ".")), len(tok.split(",")[1]), erlaubt)
        elif ":" in tok:
            ok = (":", tuple(int(x) for x in tok.split(":"))[:2]) in erlaubt.formen
        elif "." in tok:
            teile = tuple(int(x) for x in tok.split("."))
            ok = (".", teile) in erlaubt.formen or (len(teile) == 2 and _passt(float(tok), len(tok.split(".")[1]), erlaubt))
        elif tok.isdigit():
            ok = _passt(float(tok), 0, erlaubt)
        else:
            ok = False
        if not ok:
            fremd.append(tok)
    return fremd


# ---------------------------------------------------------------- Prüfung der Antwort

def pruefe(antwort: dict, erlaubt: Erlaubt, merkmal_nrn: set[int], stoerbild_kennungen: set[str],
           abschnitt_nrn: set[str]) -> list[str]:
    """Fehlerliste (leer = Antwort verwendbar)."""
    fehler = []
    kern, interp = antwort.get("kernaussagen") or [], antwort.get("interpretation") or []
    if not 3 <= len(kern) <= 5:
        fehler.append(f"{len(kern)} Kernaussagen statt 3 bis 5")
    if not 1 <= len(interp) <= 6:
        fehler.append(f"{len(interp)} Absätze der Interpretation statt 2 bis 5")
    for teil, eintraege in (("Kernaussage", kern), ("Absatz", interp)):
        for i, e in enumerate(eintraege, 1):
            if not e.get("text", "").strip():
                fehler.append(f"{teil} {i} ist leer")
            fremd = fremde_zahlen(e.get("text", ""), erlaubt)
            if fremd:
                fehler.append(f"{teil} {i} enthält Zahlen, die nicht in den Eingaben stehen: {', '.join(fremd)}")
            falsch = ([f"Merkmal {n}" for n in e.get("merkmale", []) if n not in merkmal_nrn]
                      + [f"Störbild {k}" for k in e.get("stoerbilder", []) if k not in stoerbild_kennungen]
                      + [f"Abschnitt {a}" for a in e.get("abschnitte", []) if a not in abschnitt_nrn])
            if falsch:
                fehler.append(f"{teil} {i} verweist auf Unbekanntes: {', '.join(falsch)}")
            if teil == "Kernaussage" and not (e.get("merkmale") or e.get("stoerbilder") or e.get("abschnitte")):
                fehler.append(f"Kernaussage {i} hat keinen Verweis")
    return fehler


def verweise(e: dict, abschnitte_liste: dict) -> list[dict]:
    """Verweise eines Eintrags für die Vorlage: Text und Sprungmarke."""
    out = [{"text": f"Merkmal {n}", "href": f"#merkmal-{n}"} for n in sorted(set(e.get("merkmale", [])))]
    out += [{"text": f"Störbild {k}", "href": "#stoerbilder"} for k in sorted(set(e.get("stoerbilder", [])), key=lambda k: (len(k), k))]
    for a in dict.fromkeys(e.get("abschnitte", [])):
        out.append({"text": a if a.startswith("Anhang") else f"Abschnitt {a}", "href": "#" + abschnitte_liste[a][1]})
    return out


# ---------------------------------------------------------------- Anfrage

def anfrage(p: dict, system: str, nutzer: str) -> dict:
    """Eine Anfrage an das Sprachmodell; Rückgabe: Antwort (JSON) und Angaben fürs Protokoll. Fehler: KIFehler.
    Tests ersetzen diese Funktion, sie rufen nie das Internet ab."""
    if p["anbieter"] == "anthropic":
        return _anfrage_anthropic(p, system, nutzer)
    if p["anbieter"] == "ollama":
        return _anfrage_ollama(p, system, nutzer)
    raise KIFehler(f"Anbieter „{p['anbieter']}“ wird nicht unterstützt (möglich: {', '.join(ANBIETER)})", True)


def _json_antwort(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise KIFehler("Antwort ist kein gültiges JSON") from None


def num_ctx(p: dict, system: str, nutzer: str) -> int:
    """Kontextlänge für Ollama: Eingabe (vorsichtig geschätzt) plus Antwort, aufgerundet auf 4096. Ollama kürzt eine zu
    lange Eingabe sonst stillschweigend von vorn."""
    if p.get("num_ctx"):
        return int(p["num_ctx"])
    bedarf = (len(system) + len(nutzer)) / ZEICHEN_JE_TOKEN + int(p["max_tokens"]) + 512
    return max(8192, math.ceil(bedarf / 4096) * 4096)


def _anfrage_ollama(p: dict, system: str, nutzer: str) -> dict:
    url = str(p["url"]).rstrip("/") + "/api/chat"
    body = {"model": p["modell"], "stream": False, "format": SCHEMA,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": nutzer}],
            "options": {"num_ctx": num_ctx(p, system, nutzer), "num_predict": int(p["max_tokens"])}}
    if p.get("denken") is not None:
        body["think"] = p["denken"]
    anf = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(anf, timeout=float(p["timeout_s"])) as antwort:
            r = json.loads(antwort.read())
    except urllib.error.HTTPError as e:
        try:
            meldung = json.loads(e.read()).get("error") or e.reason
        except (ValueError, OSError):
            meldung = e.reason
        raise KIFehler(f"Ollama meldet Fehler {e.code}: {meldung}", e.code in (400, 404)) from None
    except http.client.RemoteDisconnected:
        raise KIFehler(f"Ollama hat die Verbindung nach {time.monotonic() - start:.0f} s ohne Antwort geschlossen (Server neu "
                       "gestartet oder Modell abgebrochen, z. B. zu wenig Speicher)", True) from None
    except TimeoutError:
        raise KIFehler(f"keine Antwort von Ollama innerhalb von {p['timeout_s']} s (sprachmodell.timeout_s)", True) from None
    except (urllib.error.URLError, OSError) as e:
        raise KIFehler(f"Ollama unter {p['url']} nicht erreichbar: {getattr(e, 'reason', e)}", True) from None
    info = {"modell": r.get("model", p["modell"]), "stop_reason": r.get("done_reason"),
            "tokens_ein": r.get("prompt_eval_count"), "tokens_aus": r.get("eval_count"),
            "num_ctx": body["options"]["num_ctx"], "dauer_s": round(time.monotonic() - start, 1)}
    if r.get("done_reason") == "length":
        raise KIFehler(f"Antwort abgeschnitten (sprachmodell.max_tokens = {p['max_tokens']})", True)
    return {"antwort": _json_antwort((r.get("message") or {}).get("content", "")), **info}


def _anfrage_anthropic(p: dict, system: str, nutzer: str) -> dict:
    try:
        import anthropic
    except ImportError:
        raise KIFehler("Python-Paket „anthropic“ nicht installiert (pip install -r requirements.txt)", True) from None
    try:
        client = anthropic.Anthropic(api_key=p.get("api_schluessel") or None, timeout=float(p["timeout_s"]))
        ausgabe = {"format": {"type": "json_schema", "schema": SCHEMA}, **({"effort": p["effort"]} if p.get("effort") else {})}
        extra = {"output_config": ausgabe}
        if p.get("fallbacks"):
            extra.update(betas=[FALLBACK_BETA], fallbacks=p["fallbacks"])
        r = client.beta.messages.create(model=p["modell"], max_tokens=int(p["max_tokens"]), system=system,
                                        messages=[{"role": "user", "content": nutzer}], **extra)
    except anthropic.AuthenticationError:
        raise KIFehler("Zugang abgelehnt – API-Schlüssel prüfen (sprachmodell.api_schluessel oder ENAMS_LLM_API_KEY)", True) from None
    except anthropic.PermissionDeniedError as e:
        raise KIFehler(f"keine Berechtigung für das Modell {p['modell']}: {e.message}", True) from None
    except anthropic.NotFoundError:
        raise KIFehler(f"Modell {p['modell']} nicht gefunden (sprachmodell.modell)", True) from None
    except anthropic.RateLimitError:
        raise KIFehler("Anfragelimit erreicht, auch nach Wiederholung") from None
    except anthropic.APIStatusError as e:
        raise KIFehler(f"Fehler des Dienstes ({e.status_code}): {e.message}") from None
    except anthropic.APIConnectionError:
        raise KIFehler("Sprachmodell nicht erreichbar (Netzwerk oder Zeitüberschreitung)") from None
    except anthropic.AnthropicError as e:                       # z. B. kein Zugang konfiguriert
        raise KIFehler(f"kein Zugang zum Sprachmodell: {e}", True) from None
    info = {"modell": r.model, "request_id": getattr(r, "_request_id", None), "stop_reason": r.stop_reason,
            "tokens_ein": r.usage.input_tokens, "tokens_aus": r.usage.output_tokens}
    if r.stop_reason == "refusal":
        kategorie = getattr(r.stop_details, "category", None) if r.stop_details else None
        raise KIFehler(f"Anfrage vom Modell abgelehnt (Kategorie {kategorie or 'unbekannt'})")
    if r.stop_reason == "max_tokens":
        raise KIFehler(f"Antwort abgeschnitten (sprachmodell.max_tokens = {p['max_tokens']})")
    letzte = max((i for i, b in enumerate(r.content) if b.type == "fallback"), default=-1)   # Text nach einem Modellwechsel
    text = "".join(b.text for b in r.content[letzte + 1:] if b.type == "text")
    return {"antwort": _json_antwort(text), **info}


def interpretiere(daten: dict, cfg: dict, abschnitte_liste: dict, fortschritt=lambda text: None) -> Interpretation:
    """Kernaussagen und Interpretation erzeugen und prüfen; höchstens sprachmodell.versuche Anfragen."""
    p = parameter(cfg)
    if not p["aktiv"]:
        return Interpretation(False, "Sprachmodell in der Konfiguration abgeschaltet (sprachmodell.aktiv)",
                              protokoll={"verfuegbar": False, "grund": "abgeschaltet"})
    eingabe_json = json.dumps(daten, ensure_ascii=False, separators=(",", ":"), default=str)   # kompakt: weniger Tokens
    erlaubt = erlaubte_zahlen(json.loads(eingabe_json))
    merkmal_nrn = {m["nr"] for m in daten["merkmale"]}
    kennungen = {s["kennung"] for s in daten["stoerbilder"]}
    cloud = p["anbieter"] == "anthropic"
    protokoll = {"anbieter": p["anbieter"], "modell_angefragt": p["modell"],
                 **({"effort": p.get("effort"), "fallbacks": p.get("fallbacks")} if cloud
                    else {"url": p.get("url"), "denken": p.get("denken")}),
                 "system_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
                 "eingabe_sha256": hashlib.sha256(eingabe_json.encode()).hexdigest(), "eingabe": daten, "versuche": []}
    hinweis, grund = "", ""
    for nr in range(1, int(p["versuche"]) + 1):
        fortschritt(f"KI-Interpretation mit {p['modell']}, Versuch {nr} …")
        nutzer = f"Eingaben (JSON):\n{eingabe_json}"
        if hinweis:
            nutzer += f"\n\nDein voriger Entwurf wurde verworfen:\n{hinweis}\nSchreibe ihn neu und halte die Regeln ein."
        try:
            r = anfrage(p, SYSTEM, nutzer)
        except KIFehler as e:
            grund = str(e)
            protokoll["versuche"].append({"versuch": nr, "fehler": grund})
            if e.endgueltig:
                break
            continue
        antwort = r.pop("antwort")
        fehler = pruefe(antwort, erlaubt, merkmal_nrn, kennungen, set(abschnitte_liste))
        protokoll["versuche"].append({"versuch": nr, **r, "ausgabe": antwort, "verworfen": fehler})
        if not fehler:
            protokoll.update(verfuegbar=True, modell=r["modell"], anbieter_text=ANBIETER[p["anbieter"]])
            umsetzen = lambda liste: [{"text": e["text"].strip(), "verweise": verweise(e, abschnitte_liste)} for e in liste]  # noqa: E731
            return Interpretation(True, kernaussagen=umsetzen(antwort["kernaussagen"]),
                                  interpretation=umsetzen(antwort["interpretation"]), protokoll=protokoll)
        grund = "Prüfung nicht bestanden: " + "; ".join(fehler)
        hinweis = "\n".join(f"- {f}" for f in fehler)
    protokoll.update(verfuegbar=False, grund=grund)
    return Interpretation(False, grund, protokoll=protokoll)
