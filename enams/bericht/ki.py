"""KI-Interpretation des Berichts (Architektur 7d, 7g, 7h): Kernaussagen für die Executive Summary und Interpretation für
Abschnitt 4 (Bewertung), formuliert von einem Sprachmodell (Claude in der Cloud oder ein lokales Modell über Ollama).

- Eingabe: nur Kennzahlen, Merkmale, Störbilder (je mit den Schaltfenstern der Eingriffe, in die sie fallen), Eingriffe
  (ohne Personen und Notizen), der planetare Kp-Index (falls abgerufen) und das Wissen aus dem Katalog mit Historie
  (wissen.ki_eintraege); keine Rohdaten, keine Bericht-ID, keine Formularangaben.
- Prüfung: Jede Zahl im Text muss in der Eingabe stehen (gerundet erlaubt), jeder Verweis auf ein vorhandenes Merkmal,
  Störbild oder einen Abschnitt zeigen. Sonst wird der Text verworfen und neu erzeugt (language_model.attempts).
- Ausfall: fehlt der Zugang, ist das Modell nicht erreichbar oder besteht kein Versuch die Prüfung, entsteht der Bericht
  ohne KI-Texte mit dem Hinweis „Interpretation nicht verfügbar“; der Grund steht im Protokoll.

Konfiguration (Abschnitt „sprachmodell“): benannte Modelle unter „modelle“, je Modell Anbieter, Modellname und eigene
Einstellungen; „auswahl“ nennt das Standardmodell, `--model NAME` wählt ein anderes. Zugang (Adresse, API-Schlüssel)
einmal je Anbieter unter „zugang“; Werte eines Modells haben Vorrang. Die alte, flache Form (anbieter/modell direkt im
Abschnitt) gilt weiter als einzelnes Modell „standard“.

Anbieter:
- anthropic: Claude über das offizielle Python-SDK; Zugang aus access.anthropic.api_key (lokale Datei oder
  ENAMS_LLM_API_KEY), sonst aus ANTHROPIC_API_KEY bzw. `ant auth login`.
- openai: ChatGPT-Modelle über die Chat-Completions-Schnittstelle (nur Python-Standardbibliothek), Antwort im selben
  JSON-Schema (response_format, strict); Zugang aus access.openai.api_key (ENAMS_OPENAI_API_KEY), sonst OPENAI_API_KEY.
- ollama: lokales Modell über die Ollama-Schnittstelle /api/chat (access.ollama.url), nur Python-Standardbibliothek;
  Antwort im selben JSON-Schema (Parameter format), Kontextlänge passend zur Eingabe (num_ctx).
"""
from __future__ import annotations
import datetime as dt, hashlib, http.client, json, math, os, re, time, urllib.error, urllib.request
from dataclasses import dataclass, field

KI_NICHT_VERFUEGBAR = "Interpretation nicht verfügbar"
STANDARD = {"enabled": True, "attempts": 3}
STANDARD_AUSWAHL = "claude"
# Voreinstellungen je Anbieter; überschrieben von language_model.access.<anbieter> und dann vom gewählten Modell
ANBIETER_STANDARD = {
    "anthropic": {"model": "claude-opus-5-5", "effort": "high", "fallbacks": "default", "timeout_s": 300, "max_tokens": 16000},
    "openai": {"url": "https://api.openai.com/v1", "effort": None, "timeout_s": 300, "max_tokens": 16000},
    "ollama": {"url": "http://127.0.0.1:11434", "timeout_s": 3600, "max_tokens": 4096, "think": None, "num_ctx": None},
}
ANBIETER = {"anthropic": "Anthropic, Cloud", "openai": "OpenAI, Cloud", "ollama": "lokal, Ollama"}
_ALLGEMEIN = {"enabled", "default", "attempts", "access", "models"}   # Schlüssel des Abschnitts, die kein Modell beschreiben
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
Störer-Merkmale mit vermutlich gleicher Ursache), Eingriffe vor Ort (Kleinbuchstaben; mehrere Eingriffe am selben Gerät mit \
tiefgestellter Nummer, z. B. a₁, a₂), bei Merkmalen und Störbildern unter im_schaltfenster die Zeit zwischen zwei \
Schaltvorgängen eines Geräts, in die sie fallen, je vorkommender Kategorie die \
Beschreibung aus dem Wissenskatalog mit der Historie früherer Berichte und den Nummern ihrer Merkmale (vorkommen), \
unter ohne_befund die Prüfungen, die gelaufen sind und in diesem Zeitraum kein Merkmal gefunden haben, unter \
nicht_geprueft die Prüfungen, die mangels Daten oder wegen eines zu kurzen Zeitraums nicht möglich waren, mit dem Grund, sowie unter \
kp_index, falls vorhanden, der planetare Kp-Index des GFZ Potsdam je 3 Stunden.

Deine Texte stehen im Einsatzbericht, blau markiert als KI-Interpretation, neben den Tabellen mit den Messwerten. Leser \
sind Funkamateure und Messtechniker. Schreibe auf Deutsch, sachlich und knapp, ohne Markdown und ohne englische Wörter \
(Kategorie statt category, Katalog statt Catalog); Fachbegriffe und Einheiten wie in den Eingaben, z. B. dB(µV/m).

Liefere zwei Teile:
1. kernaussagen: 3 bis 5 Einträge mit den wichtigsten Aussagen des Berichts, jeder Eintrag genau ein kurzer Satz.
2. interpretation: 2 bis 5 Absätze für Abschnitt 4 (Bewertung). Ordne ein, ob die Messung plausibel ist, was Rauschpegel \
und Störbilder über den Standort aussagen, welche Ursachen laut Wissenskatalog in Frage kommen und wie gut die Merkmale sie \
stützen, und welche Prüfungen oder Maßnahmen sich anbieten. Nenne Einschränkungen (fehlende oder ungültige Messungen, \
Ersatzstandort) und auch negative Ergebnisse aus ohne_befund, soweit sie für den Standort aussagekräftig sind. Die \
Zahlen stehen schon in den Tabellen; wiederhole nur die, die eine Aussage tragen.

Regeln:
- Verwende nur Zahlen, die in den Eingaben stehen; Runden ist erlaubt. Die Katalogtexte beschreiben typische Werte einer \
Kategorie und die Schwellen eines Verfahrens; als Ergebnis dieser Messung nennst du nur Werte aus Kennzahlen, Merkmalen und \
Störbildern. Berechne keine neuen Werte (keine Differenzen, Summen, Anteile, Umrechnungen in Ortszeit) und schätze keine. \
Ein Programm prüft jede Zahl; ein Text mit einer anderen Zahl wird verworfen.
- Zahlen im deutschen Format: Komma als Dezimalzeichen, keine Tausendertrennzeichen. Zeiten in UTC wie in den Eingaben, \
Datum als TT.MM.
- Werte in dB über Rural: einen negativen Wert schreibst du ohne Vorzeichen als „… dB unter Rural“ (also „0,4 dB unter \
Rural“, nicht „−0,4 dB über Rural“); positive Werte bleiben „… dB über Rural“.
- Jeder Eintrag nennt in den Feldern merkmale, stoerbilder und abschnitte, worauf er sich stützt; jede Kernaussage hat \
mindestens einen Verweis. Erlaubt sind nur Merkmalsnummern, Störbild-Kennungen und Abschnitte aus den Eingaben. Das \
Programm setzt die Verweise selbst hinter den Text; schreibe sie nicht zusätzlich in den Text. Eine Kategorie mit \
anzahl_merkmale statt vorkommen hat ihre Merkmale nur in Anhang B; nenne sie höchstens zusammenfassend mit Verweis auf \
Anhang B.
- Gewichte Störbilder nach prioritaet_dbh (Dauer mal Erhöhung): Unter denen mit Priorität ist das mit der höchsten das \
wichtigste. Viele Merkmale machen ein Störbild nicht bedeutend.
- Doppelmeldung (im Text eines Merkmals): Ein zweites Verfahren hat vermutlich denselben Störer gefunden wie das genannte Merkmal. \
Beschreibe ihn nur einmal, nicht als zwei Störer. kennzahlen.stoerer_merkmale zählt Doppelmeldungen nicht mit; ihre Anzahl steht \
in kennzahlen.doppelmeldungen.
- ohne_messbare_erhoehung = true: Das Störbild hebt den Rauschboden nicht messbar an und hat deshalb keine Priorität. Zähle es \
nicht zu den wichtigsten. Nenne es höchstens wegen einer großen hoehe_db: Hohe Linien können einzelne Frequenzen stören.
- Kämme (Linien in regelmäßigem Abstand) ohne messbare Erhöhung fasst der Bericht zusammen; ihre Anzahl steht in \
kennzahlen.kaemme_ohne_messbare_erhoehung. Behandle sie ebenso zusammen, höchstens den mit der größten hoehe_db einzeln. \
Bei gleichem, doppeltem oder halbem Abstand wie ein anderes Störbild (hinweise, grundlage) kann es dieselbe Quelle sein; belegt ist das nicht.
- lange_aktiv = true: Das Störbild ist dauernd oder viele Stunden am Stück aktiv (aktiv_prozent = Anteil der Messungen). Für \
den größten Teil dieser Zeit fehlen vergleichbare Messungen ohne das Störbild, deshalb bleiben erhoehung_db und prioritaet_dbh \
leer. Es steht damit außerhalb der Rangfolge und ist nicht unwichtig: Nenne die auffälligsten davon in den Kernaussagen neben \
dem Störbild mit der höchsten Priorität, und schreibe nie, ihre Priorität sei niedrig. hoehe_db ist die mittlere Höhe ihrer \
Linien über dem Rauschboden, bei Kanten die Stufe im Rauschboden. Das ist keine Erhöhung des Bandpegels; vergleiche es nicht mit \
erhoehung_db.
- Übernimm Bänder, Frequenzen, Tage und Uhrzeiten eines Störbilds oder Merkmals genau aus dessen Eintrag; ordne nichts \
einem anderen Band zu.
- Eine Prüfung aus ohne_befund hat in diesem Zeitraum nichts gefunden; die Ursache ist damit nicht ausgeschlossen (sie kann \
unter der Erkennungsschwelle liegen oder zu anderen Zeiten auftreten). Formuliere „wurde nicht erkannt“ oder „kein Hinweis \
auf“, nie „scheidet aus“.
- Zu einer Prüfung aus nicht_geprueft gibt es kein Ergebnis, auch kein negatives. Schreibe nie, dabei sei nichts gefunden \
worden; nenne sie höchstens als Einschränkung der Auswertung mit ihrem Grund.
- Der Kp-Index beschreibt die geomagnetische Aktivität weltweit, nicht am Standort. Er kann Ausbreitung und \
Rauschpegel auf allen Bändern beeinflussen, erklärt aber keinen örtlichen Störer mit eigener Frequenz oder Schaltzeit. \
Nenne ihn nur, wenn er eine Aussage trägt, z. B. bei Kp ab 5 (geomagnetischer Sturm) zur selben Zeit wie eine \
Pegeländerung über viele Bänder. Schreibe Kp-Werte wie in der Eingabe (z. B. 3-, 4o).
- im_schaltfenster: Das Merkmal oder Störbild fällt in die Zeit zwischen zwei Schaltvorgängen desselben Geräts vor Ort \
(eingriffe, z. B. c₁–c₂; zustand = Zustand des Geräts in dieser Zeit; lage ganz oder teilweise). Liegt es ganz in einem \
Fenster, in dem ein Gerät eingeschaltet war, ist dieses Gerät die naheliegende Ursache; nenne das vor anderen \
Hypothesen. Ist das Gerät ein eigener Sender (Funkbetrieb), ist eine Pegelerhöhung in dieser Zeit das eigene Signal und \
kein fremder Störer. Liegt es nur teilweise im Fenster, ist ein Zusammenhang möglich, aber nicht belegt. Ein Gerätefehler \
im selben Fenster kann die gemessene Wirkung eines Eingriffs verfälschen.
- wirkung (bei einem Eingriff): Bänder, deren Rauschpegel sich mit dem Schalten stärker ändert als ohne Eingriff üblich. \
Bei vielen Eingriffen und Bändern kommen einzelne solche Änderungen auch zufällig vor. Eine einzelne Änderung nennst du \
höchstens als Hinweis; ein starker Hinweis auf das Gerät ist sie erst, wenn sie sich beim Gegenvorgang desselben Geräts im \
selben Band umkehrt oder bei einem weiteren Versuch wiederholt. Ist wirkung leer und messbar = true, schreibst du „keine \
auffällige Änderung des Rauschpegels“, nicht „keine Wirkung“; bei messbar = false gibt es kein Ergebnis.
- zeitgleiche_merkmale (bei einem Eingriff): Störer-Merkmale, die mit dem Schaltvorgang beginnen oder enden. Mit \
schaltpaar wechselt das Merkmal beim Aus- und beim Einschalten und dazwischen nicht: ein starker Hinweis, dass das \
geschaltete Gerät samt Kabel und Versorgung die Quelle ist, auch wenn wirkung leer ist (wirkung misst nur den \
Rauschpegel des ganzen Bandes, nicht einzelne Linien). Ohne schaltpaar ist es nur ein zeitliches Zusammentreffen.
- Eingriffe mit funkbetrieb = true sind eigener Sendebetrieb am Standort, keine Störquelle. Die Zeit zwischen Ein- und \
Ausschalten steht unter kennzahlen.ungueltige_messungen mit dem Grund Funkbetrieb. Dort hat die Auswertung keine Merkmale \
gesucht und keine Kennzahlen gebildet, weil das eigene Signal die Messung überdeckt. Leite aus diesen Zeiten nichts über \
Störquellen ab; nenne sie höchstens als Einschränkung der Auswertung.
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


def _gesetzt(d: dict) -> dict:
    return {k: v for k, v in (d or {}).items() if v not in ("", None) and not str(k).startswith("_")}


def aktiv(cfg: dict) -> bool:
    """KI-Interpretation insgesamt eingeschaltet (language_model.enabled)?"""
    return bool({**STANDARD, **_gesetzt(cfg.get("language_model") or {})}["enabled"])


def modelle(cfg: dict) -> dict[str, dict]:
    """Die konfigurierten Modelle: Name -> Einstellungen (Einträge, die mit _ beginnen, sind Kommentare).
    Alte, flache Form: ein Modell „standard“ aus den Schlüsseln des Abschnitts."""
    sm = cfg.get("language_model") or {}
    if isinstance(sm.get("model"), str) or isinstance(sm.get("provider"), str):
        return {"standard": {k: v for k, v in sm.items() if k not in _ALLGEMEIN}}
    liste = {n: m for n, m in (sm.get("models") or {}).items() if not n.startswith("_") and isinstance(m, dict)}
    return liste or {STANDARD_AUSWAHL: {"provider": "anthropic"}}       # nichts konfiguriert: Claude mit Voreinstellungen


def auswahl(cfg: dict, name: str | None = None) -> str:
    """Name des zu verwendenden Modells: Aufrufparameter, sonst language_model.default, sonst der Standard."""
    sm = cfg.get("language_model") or {}
    if isinstance(sm.get("model"), str) or isinstance(sm.get("provider"), str):
        return name or "standard"
    return name or sm.get("default") or STANDARD_AUSWAHL


def modell_liste(cfg: dict) -> str:
    """Konfigurierte Modelle als Text für die Kommandozeile; * = Standard (language_model.default)."""
    sm, standard = cfg.get("language_model") or {}, auswahl(cfg)
    zeilen, liste = [], modelle(cfg)
    ausgeschlossen = (sm.get("models") or {}).get("_excluded") or {}
    breite = max(map(len, [*liste, *ausgeschlossen]), default=0) + 2
    for name, m in sorted(liste.items()):
        anbieter = m.get("provider") or "anthropic"
        modell = m.get("model") or ANBIETER_STANDARD.get(anbieter, {}).get("model", "?")
        aus = "" if m.get("enabled", True) else "  (abgeschaltet)"
        zeilen.append(f"{'*' if name == standard else ' '} {name:<{breite}}{anbieter:<11}{modell}{aus}")
    if ausgeschlossen:
        zeilen.append("Nicht verwendbar (language_model.models._excluded):")
        zeilen += [f"  {n:<{breite}}{grund}" for n, grund in ausgeschlossen.items()]
    return "Sprachmodelle (* = Standard, Auswahl mit --model NAME):\n" + "\n".join(zeilen)


def parameter(cfg: dict, name: str | None = None) -> dict:
    """Alle Einstellungen des gewählten Modells in einer flachen Liste (Anbieter-Voreinstellung <- Zugang <- Modell).
    Unbekanntes Modell oder unbekannter Anbieter: KIFehler (endgültig)."""
    sm = cfg.get("language_model") or {}
    allgemein = {**STANDARD, **_gesetzt({k: sm.get(k) for k in ("enabled", "attempts")})}
    gewaehlt, liste = auswahl(cfg, name), modelle(cfg)
    if gewaehlt not in liste:
        raise KIFehler(f"Sprachmodell „{gewaehlt}“ ist nicht konfiguriert (language_model.models: "
                       f"{', '.join(sorted(liste)) or 'keine'})", True)
    modell = liste[gewaehlt]
    anbieter = modell.get("provider") or "anthropic"
    if anbieter not in ANBIETER_STANDARD:
        raise KIFehler(f"Anbieter „{anbieter}“ des Modells „{gewaehlt}“ wird nicht unterstützt (möglich: "
                       f"{', '.join(ANBIETER)})", True)
    zugang = _gesetzt((sm.get("access") or {}).get(anbieter))
    if anbieter == "anthropic" and sm.get("api_key"):          # alte Form: Schlüssel direkt im Abschnitt
        zugang.setdefault("api_key", sm["api_key"])
    return {**allgemein, **ANBIETER_STANDARD[anbieter], **zugang, **_gesetzt(modell), "name": gewaehlt, "provider": anbieter}


# ---------------------------------------------------------------- Eingabe

def abschnitte(stoerbilder_abschnitt: str) -> dict[str, tuple[str, str]]:
    """Abschnitte, auf die KI-Texte verweisen dürfen: Nummer -> (Titel, Sprungmarke im Bericht)."""
    return {"3": ("Ergebnisse", "abschnitt-3"), "3.1": ("Kennzahlen je Band", "kennzahlen-baender"),
            stoerbilder_abschnitt: ("Störbilder", "stoerbilder"), "4": ("Bewertung", "abschnitt-4"),
            "6": ("Messbedingungen und Durchführung", "abschnitt-6"), "6.1": ("Antennenprüfung mit DCF77", "dcf77"),
            "6.2": ("Eingriffe vor Ort", "eingriffe"), "7": ("Daten und Auswertung", "abschnitt-7"),
            "7.1": ("Merkmale der Plausibilitätsprüfung", "merkmale"), "7.2": ("Ungültige Messungen", "verworfen"),
            "Anhang B": ("Verzeichnis aller Merkmale", "merkmalsverzeichnis")}


def _prozent(x):
    return None if x is None else round(x * 100, 1)


def _stoerbild(s: dict) -> dict:
    """Row of the pattern table for the language model; combs of the collective row only with duration, height and hints."""
    if s["sammelzeile"]:
        return {"kennung": s["kennung"], "merkmale": s["merkmale"], "ohne_messbare_erhoehung": True, "dauer_h": s["dauer_h"],
                "hoehe_db": s["hoehe_db"], **({"hinweise": s["kamm"]["hinweise"]} if s["kamm"]["hinweise"] else {})}
    return {"kennung": s["kennung"], "kategorien": [k["titel"] for k in s["kategorien"]], "merkmale": s["merkmale"],
            "zeitbereiche_utc": s["zeit"], "frequenz_mhz": s["frequenz"], "grundlage": s["grundlage"],
            "dauer_h": s["dauer_h"], "erhoehung_db": s["erhoehung_db"], "prioritaet_dbh": s["prioritaet_dbh"],
            **({"lange_aktiv": True, "aktiv_prozent": s["aktiv_prozent"], "hoehe_db": s["hoehe_db"]} if s["lange_aktiv"] else {}),
            **({"ohne_messbare_erhoehung": True, "hoehe_db": s["hoehe_db"]} if s["ohne_messbare_erhoehung"] else {}),
            **({"im_schaltfenster": s["schaltfenster"]} if s["schaltfenster"] else {})}


def eingabe(*, zeitraum: dict, raster_min: int, baender: list[str], kz, merkmale: list[dict], stoerbilder: list[dict],
            eingriffe: list[dict], standort_ist_default: bool, umfeld: list[dict], dcf_cfg: dict, kategorien_rural: dict,
            wissen_eintraege: list[dict], abschnitte_liste: dict, ohne_befund: list[dict] | None = None,
            kp_index: dict | None = None, nicht_geprueft: list[dict] | None = None) -> dict:
    """Alles, was das Sprachmodell erhält. Bewusst ohne Rohdaten, Bericht-ID, Koordinaten, Personen und Notizen.
    merkmale: Zeilen der Merkmalstabelle (erzeugen._merkmal_zeilen). Je Kategorie nur das Katalogwissen, die Historie und
    die Nummern der Merkmale; deren Text und Zeit stehen einmal in „merkmale“ (hält die Eingabe für lokale Modelle klein).
    ohne_befund: umgesetzte Prüfungen ohne Merkmal (wissen.ki_ohne_befund), damit negative Ergebnisse benannt werden können.
    nicht_geprueft: Prüfungen, denen Daten fehlten oder der Zeitraum zu kurz war, mit Grund (wissen.ki_nicht_geprueft); kein negatives Ergebnis.
    Merkmale mit nur_anhang (z. B. Funkdienst im Kanalraster) fehlen in „merkmale“; ihre Kategorie nennt nur die Anzahl und
    Anhang B, Verweise auf ihre Nummern sind daher nicht möglich.
    stoerbilder: Zeilen der Störbild-Tabelle (erzeugen._stoerbild_zeilen).
    kp_index: alle 3-Stunden-Werte des Kp und Ap je Tag (quellen.kp_index.ki_eingabe); None = nicht abgerufen, fehlt dann."""
    ref = dcf_cfg.get("reference_bandwidth")
    dcf = None
    if kz.dcf:
        dcf = {"referenz_bandbreite": ref, "erwartung_dbuvm": dcf_cfg.get("expected_dbuvm"),
               "toleranz_db": dcf_cfg.get("tolerance_db"), "gueltig_von_dbuvm": kz.dcf.get("gueltig_von"),
               "gueltig_bis_dbuvm": kz.dcf.get("gueltig_bis"), "plausibel": kz.dcf_plausibel,
               "je_bandbreite": {bw: {"median_dbuvm": w.get("median"), "anteil_gueltig_prozent": _prozent(w.get("anteil_gueltig"))}
                                 for bw, w in kz.dcf.items() if isinstance(w, dict)}}
    umfeld_text = {z["label"]: z["text"] for z in umfeld if z["schluessel"] != "classification"}   # Einordnung: kennzahlen
    nur_anhang = {f["kategorie"] for f in merkmale if f.get("nur_anhang")}    # Merkmale nur in Anhang B (erzeugen.NUR_IM_ANHANG)
    return {
        "methode": METHODE,
        "bericht": {"zeitraum": zeitraum["lesbar"], "erster_tag": zeitraum["von"].isoformat(), "letzter_tag": zeitraum["bis"].isoformat(),
                    **({"ausgewertet": f"{zeitraum['genau']}, {zeitraum['grenze']}"} if zeitraum.get("grenze") else {}),
                    "tage": zeitraum["tage"], "tage_mit_daten": zeitraum["tage_mit_daten"], "raster_min": raster_min,
                    "baender": baender, "standort_unbekannt_ersatzstandort": standort_ist_default,
                    **({"umfeld_laut_geraetebuch": umfeld_text} if umfeld_text else {})},
        "abschnitte": {nr: titel for nr, (titel, _) in abschnitte_liste.items()},
        "kennzahlen": {
            "datenabdeckung_prozent": _prozent(kz.abdeckung), "messungen": kz.messungen, "messungen_erwartet": kz.erwartet,
            "merkmale_je_schwere": kz.merkmale_je_schwere, "dcf77": dcf,
            "einordnung_laut_geraetebuch": kz.einordnung_geraetebuch, "kategorie_gemessen": kz.kategorie_gemessen,
            "median_aller_baender_db_ueber_rural": kz.kategorie_median,
            "rauschkategorien_db_ueber_rural": kategorien_rural,
            "baender_db_ueber_rural": [{"band": b.band, "median_tag": b.median_tag, "median_nacht": b.median_nacht,
                                         "median_gesamt": b.median_gesamt} for b in kz.baender],
            "stoerer_merkmale": kz.stoerer, "doppelmeldungen": kz.doppelmeldungen, "stoerbilder": kz.stoerbilder,
            "kaemme_ohne_messbare_erhoehung": sum(s["sammelzeile"] for s in stoerbilder),
            "ungueltige_messungen": kz.ungueltig},
        "merkmale": [{"nr": f["nr"], "kategorie": f["kategorie"], "titel": f["kategorie_titel"], "schwere": f["schwere"],
                      "tage": f["tage"], "zeit_utc": f["zeit"], "text": f["text"], **({"stoerbild": f["stoerbild"]} if f["stoerbild"] else {}),
                      **({"im_schaltfenster": f["schaltfenster"]} if f.get("schaltfenster") else {})}
                     for f in merkmale if not f.get("nur_anhang")],
        "stoerbilder": [_stoerbild(s) for s in stoerbilder],
        "eingriffe": [{"buchstabe": e["buchstabe"], "zeit_utc": e["beginn_utc"].astimezone(dt.timezone.utc).isoformat(),
                       "art": e["art"], "geraet": e["geraet"], "messbar": e["messbar"],
                       **({"funkbetrieb": True} if e.get("funkbetrieb") else {}),
                       "wirkung": [{"band": w["band"], "differenz_db": w["differenz_db"], "merkmal": w["nr"]} for w in e["wirkung"]],
                       **({"zeitgleiche_merkmale": [{"merkmal": m["nr"], "wechsel": m["wechsel"],
                                                     **({"schaltpaar": m["paar"]} if m["paar"] else {})} for m in e["zeitgleich"]]}
                          if e.get("zeitgleich") else {})}
                      for e in eingriffe],
        "kategorien": [{**{k: v for k, v in e.items() if k != "aktuell"},
                        **({"anzahl_merkmale": len(e["aktuell"]), "einzeln_in": "Anhang B"} if e["kategorie"] in nur_anhang
                           else {"vorkommen": [a["merkmal"] for a in e["aktuell"]]})}
                       for e in wissen_eintraege],
        "ohne_befund": ohne_befund or [], "nicht_geprueft": nicht_geprueft or [],
        **({"kp_index": kp_index} if kp_index else {}),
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

# Absätze der Interpretation: verlangt sind 2 bis 5 (SYSTEM, Fehlermeldung an das Sprachmodell). Einer weniger oder mehr
# wird bewusst hingenommen; ein sonst fehlerfreier Text soll daran nicht scheitern.
ABSAETZE_SOLL, ABSAETZE_ZULAESSIG = (2, 5), (1, 6)


def pruefe(antwort: dict, erlaubt: Erlaubt, merkmal_nrn: set[int], stoerbild_kennungen: set[str],
           abschnitt_nrn: set[str]) -> list[str]:
    """Fehlerliste (leer = Antwort verwendbar)."""
    fehler = []
    kern, interp = antwort.get("kernaussagen") or [], antwort.get("interpretation") or []
    if not 3 <= len(kern) <= 5:
        fehler.append(f"{len(kern)} Kernaussagen statt 3 bis 5")
    if not ABSAETZE_ZULAESSIG[0] <= len(interp) <= ABSAETZE_ZULAESSIG[1]:
        fehler.append(f"{len(interp)} Absätze der Interpretation statt {ABSAETZE_SOLL[0]} bis {ABSAETZE_SOLL[1]}")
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
    if p["provider"] == "anthropic":
        return _anfrage_anthropic(p, system, nutzer)
    if p["provider"] == "ollama":
        return _anfrage_ollama(p, system, nutzer)
    if p["provider"] == "openai":
        return _anfrage_openai(p, system, nutzer)
    raise KIFehler(f"Anbieter „{p['provider']}“ wird nicht unterstützt (möglich: {', '.join(ANBIETER)})", True)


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
    body = {"model": p["model"], "stream": False, "format": SCHEMA,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": nutzer}],
            "options": {"num_ctx": num_ctx(p, system, nutzer), "num_predict": int(p["max_tokens"])}}
    if p.get("think") is not None:
        body["think"] = p["think"]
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
        raise KIFehler(f"keine Antwort von Ollama innerhalb von {p['timeout_s']} s (timeout_s)", True) from None
    except (urllib.error.URLError, OSError) as e:
        raise KIFehler(f"Ollama unter {p['url']} nicht erreichbar: {getattr(e, 'reason', e)}", True) from None
    info = {"modell": r.get("model", p["model"]), "stop_reason": r.get("done_reason"),
            "tokens_ein": r.get("prompt_eval_count"), "tokens_aus": r.get("eval_count"),
            "num_ctx": body["options"]["num_ctx"], "dauer_s": round(time.monotonic() - start, 1),
            **({"denken_zeichen": len(r["message"]["thinking"])} if (r.get("message") or {}).get("thinking") else {}),
            # Zeitanteile laut Ollama (ns): Modell laden, Eingabe einlesen, Antwort erzeugen
            **{name: round(r[schluessel] / 1e9, 1) for name, schluessel in
               (("laden_s", "load_duration"), ("eingabe_s", "prompt_eval_duration"), ("ausgabe_s", "eval_duration"))
               if isinstance(r.get(schluessel), (int, float))}}
    if r.get("done_reason") == "length":
        raise KIFehler(f"Antwort abgeschnitten (max_tokens = {p['max_tokens']})", True)
    return {"antwort": _json_antwort((r.get("message") or {}).get("content", "")), **info}


def _anfrage_anthropic(p: dict, system: str, nutzer: str) -> dict:
    try:
        import anthropic
    except ImportError:
        raise KIFehler("Python-Paket „anthropic“ nicht installiert (pip install -r requirements.txt)", True) from None
    try:
        client = anthropic.Anthropic(api_key=p.get("api_key") or None, timeout=float(p["timeout_s"]))
        ausgabe = {"format": {"type": "json_schema", "schema": SCHEMA}, **({"effort": p["effort"]} if p.get("effort") else {})}
        extra = {"output_config": ausgabe}
        if p.get("fallbacks"):
            extra.update(betas=[FALLBACK_BETA], fallbacks=p["fallbacks"])
        r = client.beta.messages.create(model=p["model"], max_tokens=int(p["max_tokens"]), system=system,
                                        messages=[{"role": "user", "content": nutzer}], **extra)
    except anthropic.AuthenticationError:
        raise KIFehler("Zugang abgelehnt – API-Schlüssel prüfen (language_model.access.anthropic.api_key oder "
                       "ENAMS_LLM_API_KEY)", True) from None
    except anthropic.PermissionDeniedError as e:
        raise KIFehler(f"keine Berechtigung für das Modell {p['model']}: {e.message}", True) from None
    except anthropic.NotFoundError:
        raise KIFehler(f"Modell {p['model']} nicht gefunden", True) from None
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
        raise KIFehler(f"Antwort abgeschnitten (max_tokens = {p['max_tokens']})")
    letzte = max((i for i, b in enumerate(r.content) if b.type == "fallback"), default=-1)   # Text nach einem Modellwechsel
    text = "".join(b.text for b in r.content[letzte + 1:] if b.type == "text")
    return {"antwort": _json_antwort(text), **info}


def _anfrage_openai(p: dict, system: str, nutzer: str) -> dict:
    """ChatGPT über die Chat-Completions-Schnittstelle mit strukturierter Ausgabe (json_schema, strict)."""
    schluessel = p.get("api_key") or os.environ.get("OPENAI_API_KEY")
    if not schluessel:
        raise KIFehler("kein API-Schlüssel für OpenAI (language_model.access.openai.api_key, ENAMS_OPENAI_API_KEY "
                       "oder OPENAI_API_KEY)", True)
    body = {"model": p["model"], "max_completion_tokens": int(p["max_tokens"]),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": nutzer}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "enams_interpretation", "strict": True, "schema": SCHEMA}}}
    if p.get("effort"):
        body["reasoning_effort"] = p["effort"]
    anf = urllib.request.Request(str(p["url"]).rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {schluessel}"})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(anf, timeout=float(p["timeout_s"])) as antwort:
            request_id = antwort.headers.get("x-request-id")
            r = json.loads(antwort.read())
    except urllib.error.HTTPError as e:
        try:
            fehler = json.loads(e.read()).get("error") or {}
        except (ValueError, OSError):
            fehler = {}
        meldung = fehler.get("message") or e.reason
        if e.code == 401:
            raise KIFehler("Zugang abgelehnt – API-Schlüssel für OpenAI prüfen", True) from None
        if e.code == 429 and fehler.get("code") == "insufficient_quota":
            raise KIFehler(f"OpenAI: Guthaben bzw. Kontingent erschöpft ({meldung})", True) from None
        raise KIFehler(f"OpenAI meldet Fehler {e.code}: {meldung}", e.code in (400, 403, 404)) from None
    except TimeoutError:
        raise KIFehler(f"keine Antwort von OpenAI innerhalb von {p['timeout_s']} s (timeout_s)") from None
    except (urllib.error.URLError, OSError) as e:
        raise KIFehler(f"OpenAI unter {p['url']} nicht erreichbar: {getattr(e, 'reason', e)}") from None
    wahl = (r.get("choices") or [{}])[0]
    nachricht = wahl.get("message") or {}
    nutzung = r.get("usage") or {}
    info = {"modell": r.get("model", p["model"]), "request_id": request_id, "stop_reason": wahl.get("finish_reason"),
            "tokens_ein": nutzung.get("prompt_tokens"), "tokens_aus": nutzung.get("completion_tokens"),
            "dauer_s": round(time.monotonic() - start, 1)}
    if nachricht.get("refusal"):
        raise KIFehler(f"Anfrage vom Modell abgelehnt: {nachricht['refusal']}")
    if wahl.get("finish_reason") == "length":
        raise KIFehler(f"Antwort abgeschnitten (max_tokens = {p['max_tokens']})")
    if wahl.get("finish_reason") == "content_filter":
        raise KIFehler("Antwort vom Inhaltsfilter des Anbieters zurückgehalten")
    return {"antwort": _json_antwort(nachricht.get("content") or ""), **info}


def interpretiere(daten: dict, cfg: dict, abschnitte_liste: dict, fortschritt=lambda text: None,
                  modell: str | None = None) -> Interpretation:
    """Kernaussagen und Interpretation erzeugen und prüfen; höchstens versuche Anfragen. modell: Name aus
    language_model.models (Default: language_model.default)."""
    if not aktiv(cfg):
        return Interpretation(False, "Sprachmodell in der Konfiguration abgeschaltet (language_model.enabled)",
                              protokoll={"verfuegbar": False, "grund": "abgeschaltet"})
    try:
        p = parameter(cfg, modell)
    except KIFehler as e:
        return Interpretation(False, str(e), protokoll={"verfuegbar": False, "grund": str(e)})
    if not p["enabled"]:
        grund = f"Sprachmodell „{p['name']}“ in der Konfiguration abgeschaltet (enabled)"
        return Interpretation(False, grund, protokoll={"verfuegbar": False, "grund": grund})
    eingabe_json = json.dumps(daten, ensure_ascii=False, separators=(",", ":"), default=str)   # kompakt: weniger Tokens
    erlaubt = erlaubte_zahlen(json.loads(eingabe_json))
    merkmal_nrn = {m["nr"] for m in daten["merkmale"]}
    kennungen = {s["kennung"] for s in daten["stoerbilder"]}
    einstellungen = {"anthropic": ("effort", "fallbacks"), "openai": ("url", "effort"), "ollama": ("url", "think")}
    protokoll = {"auswahl": p["name"], "anbieter": p["provider"], "modell_angefragt": p["model"],
                 **{k: p.get(k) for k in einstellungen[p["provider"]]},
                 "system_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
                 "eingabe_sha256": hashlib.sha256(eingabe_json.encode()).hexdigest(), "eingabe": daten, "versuche": []}
    hinweis, grund = "", ""
    for nr in range(1, int(p["attempts"]) + 1):
        fortschritt(f"KI-Interpretation mit {p['model']}, Versuch {nr} …")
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
            protokoll.update(verfuegbar=True, modell=r["modell"], anbieter_text=ANBIETER[p["provider"]])
            umsetzen = lambda liste: [{"text": e["text"].strip(), "verweise": verweise(e, abschnitte_liste)} for e in liste]  # noqa: E731
            return Interpretation(True, kernaussagen=umsetzen(antwort["kernaussagen"]),
                                  interpretation=umsetzen(antwort["interpretation"]), protokoll=protokoll)
        grund = "Prüfung nicht bestanden: " + "; ".join(fehler)
        hinweis = "\n".join(f"- {f}" for f in fehler)
    protokoll.update(verfuegbar=False, grund=grund)
    return Interpretation(False, grund, protokoll=protokoll)
