"""Bericht zusammensetzen: Kennzahlen, Merkmale und Diagramme in die HTML-Vorlage, daraus PDF mit WeasyPrint.

Ausgabe je Bericht: Dateien <Stamm>_<Inhalt> mit dem Stamm <Datum>_<Uhrzeit>_ENAMS-<Station>_<Zeitraum>_v<Version>
(Architektur 7d; Erzeugung in UTC als YYYY-MM-DD und hh-mm; vor _v<Version> steht die Bericht-ID, wenn der
Name im Ausgabeordner schon vergeben ist):
  Bericht.pdf         (und/oder .html)
  Anhang.pdf          (und/oder .html; Anhänge A–E, ab Template-Version 0.19.0)
  Rohdaten.zip        (optional)
  Wetter-<Dienst>.json (unveränderte Antwort des Wetterdienstes, wenn Wetterdaten vorliegen; mit --weather-file wiederverwendbar)
  Kp-gfz.json         (Kp-Index und Ap des GFZ, beide Antworten unverändert; mit --kp-file wiederverwendbar)
  Gewitter-iem.json   (Flughäfen des Landes und ihre Wettermeldungen, daraus die Gewitter; mit --thunderstorm-file wiederverwendbar)
  Protokoll.json      (Merkmale, Kennzahlen, Eingaben mit SHA-256)
  Pruefsummen.sha256  (leer angelegt, sobald der Stamm feststeht, damit kein zweiter Lauf ihn benutzt; gefüllt am Ende)

Das Protokoll trägt die vollständige Änderungshistorie (historie.py); eine neue Version übernimmt die Einträge
ihrer Vorgängerin und ergänzt einen eigenen.

Bericht und Anhang verweisen mit relativen Links aufeinander (HTML auf HTML, PDF auf PDF; Dateien im selben Ordner).
Der Anhang entsteht zuerst, weil der Bericht seine Prüfsummen nennt.
"""
from __future__ import annotations
import base64, copy, dataclasses, datetime as dt, io, json, os, re, uuid, zipfile
from dataclasses import dataclass, field
from pathlib import Path
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, pass_context
from markupsafe import Markup, escape
from .. import GRUNDLAGEN_VERSION, __version__, frequenzliste, geraetedaten as geraet_mod, stoerbilder as sb_mod, texte
from ..bericht_id import PRUEFSUMMEN, belege_stamm, dateiname, sha256, uuid7
from ..erkenner import Kontext
from ..helfer import alle as alle_helfer, eingeschaltet, parameter as helfer_parameter
from ..referenz import KATEGORIEN_DB_UEBER_RURAL
from ..protokoll import schaltfenster
from ..konfig import geheimnisse_in, WURZEL
from ..linienhoehe import BREIT_KHZ, sichtbar_ab
from ..quellen import geraetebuch as gb_mod, gewitter as gewitter_mod, kp_index as kp_mod, wetter as wetter_mod
from ..helfer.eingriffe import Umkehr, umkehrtest, zeitbezug
from ..wissen import ki_eintraege, ki_nicht_geprueft, ki_ohne_befund, lade_katalog, oeffne_lesend
from ..zeitreihen import tagesbereiche, vereinigen, z, zeitbereiche
from . import VORLAGE_NAME, VORLAGE_OWNER, VORLAGE_VERSION, daten as daten_mod, diagramme, kennzahlen as kz_mod, ki as ki_mod, kontext as kontext_mod, parallel
from .glossar import lade as lade_glossar, verlinken as glossar_verlinken
from . import historie as historie_mod

# Sprungmarken, die im Anhang-Dokument liegen (KI-Verweise im Bericht bekommen davor dessen Dateinamen)
ANHANG_ANKER = ("#anhang", "#merkmalsverzeichnis", "#merkmal-", "#stoerer-merkmale", "#tages-wasserfaelle",
                "#wochen-spektren", "#spektren-", "#glossar", "#begriff-")

UTC = dt.timezone.utc
VORLAGE_ORDNER = Path(__file__).parent / "vorlage"
KI_NICHT_VERFUEGBAR = ki_mod.KI_NICHT_VERFUEGBAR
WETTER_NICHT_VERFUEGBAR = "Wetterdaten konnten nicht automatisch bestimmt werden."
KP_NICHT_VERFUEGBAR = "Der Kp-Index konnte nicht automatisch bestimmt werden."
GEWITTER_NICHT_VERFUEGBAR = "Ob es in der Umgebung Gewitter gab, konnte nicht automatisch geprüft werden."
SB_BESCHREIBUNG = ("Fasst Störer-Merkmale zu Störbildern zusammen: gleichzeitig (stark korrelierte Aktivität), "
                   "wiederkehrend (gleiche Kategorie, gleicher Frequenzbereich, bei Kämmen auch gleicher Abstand der Linien) und "
                   "doppelt gemeldet (von zwei Verfahren gefunden); Großbuchstaben A, B …, Hypothese gleicher Ursache. "
                   "Wählt nach Erhöhung und Dauer aus, welche im Bericht stehen")
GRUNDLAGEN_BESCHREIBUNG = ("Gemeinsamer Teil aller Analyse-Helfer: Messdaten, Wetter- und Gewitterdaten einlesen, Pegel und "
                           "Zeitbereiche berechnen, Regeln für DCF77 und Datenqualität, Texte der Merkmale")
FORMULAR_FELDER = ("titel", "messaufbau", "ablauf", "durchfuehrung", "abweichungen", "aenderungsnotiz")


@dataclass
class Auftrag:
    tageszips: Path
    von: dt.date
    bis: dt.date
    ausgabe: Path
    cfg: dict
    baender: list[str] | None = None
    station: int | None = None
    geraetebuch: Path | None = None
    protokoll: Path | None = None
    formular: dict = field(default_factory=dict)
    bericht_id: uuid.UUID | None = None
    version: int = 1
    rohdaten_zip: bool | None = None          # None = Konfiguration report.raw_data_zip_manual
    pdf: bool = True                          # Bericht und Anhang als PDF
    html: bool = True                         # … und als HTML (Kommandozeile: --output-format, dort Default nur PDF)
    erzeugt_utc: dt.datetime | None = None
    wetter_datei: Path | None = None          # gespeicherte Wetterdaten (JSON oder Rohdaten-ZIP) statt neuem Abruf
    kp_datei: Path | None = None              # gespeicherter Kp-Index (…_Kp-gfz.json oder Rohdaten-ZIP) statt neuem Abruf
    gewitter_datei: Path | None = None        # gespeicherte Flughafen-Meldungen (…_Gewitter-iem.json oder Rohdaten-ZIP)
    historie: list[dict] = field(default_factory=list)   # Änderungshistorie der Vorgängerversion (Version > 1)
    aenderung: str | None = None              # Beschreibung dieser Version; None = Formular, bei Version 1 „Ersterstellung“
    einsatz: dict | None = None               # Einsatz aus dem Gerätebuch (None = Einsatz zum ersten Messzeitpunkt)
    gegenprobe: dict | None = None            # Zeitversatz und Vergleichswerte (abruf.gegenprobe); None = ohne Datenbank
    geraetedaten: dict | None = None          # aus der Gerätedatenbank (enams.geraetedaten); None = ohne Datenbank
    ki: bool = True                           # KI-Interpretation anfordern (False: Hinweis „Interpretation nicht verfügbar“)
    ki_modell: str | None = None              # Name aus language_model.models (None = language_model.default)
    bildformat: str = "webp"                  # webp: Diagramme verlustfrei als WebP, im PDF Wochen-Spektren als SVG; png: wie bis 0.13.0


@dataclass
class Ergebnis:
    bericht_id: uuid.UUID
    version: int
    dateien: dict[str, Path]
    merkmale: list
    kennzahlen: kz_mod.Kennzahlen


def lade_formular(pfad: Path | None) -> dict:
    if not pfad:
        return {}
    d = yaml.safe_load(Path(pfad).read_text(encoding="utf-8")) or {}
    unbekannt = sorted(set(d) - set(FORMULAR_FELDER))
    if unbekannt:
        raise ValueError(f"{pfad}: unbekannte Formularfelder {', '.join(unbekannt)} (erlaubt: {', '.join(FORMULAR_FELDER)})")
    return d


def zeitraum_text(tage: list[dt.date]) -> tuple[str, str]:
    """(für Dateinamen, lesbar). Genau eine Kalenderwoche Mo–So -> KW48-2026 / KW 48/2026."""
    a, b = tage[0], tage[-1]
    j, kw, wt = a.isocalendar()
    if wt == 1 and (b - a).days == 6:
        return f"KW{kw:02d}-{j}", f"KW {kw:02d}/{j}"
    if a == b:
        return a.isoformat(), f"{a:%d.%m.%Y}"
    return f"{a.isoformat()}-bis-{b.isoformat()}", f"{a:%d.%m.%Y}–{b:%d.%m.%Y}"


def genauer_zeitraum(d: daten_mod.Berichtsdaten) -> tuple[str, str]:
    """(begin and end to the minute, what limits them). Example: deployment begins on the first day ->
    „12.12.2026 14:40 – 18.12.2026 24:00 UTC“, „ab Beginn des Einsatzes“; whole days -> second text empty."""
    von, bis = d.zeitraum_utc
    ende = f"{bis:%d.%m.%Y %H:%M}" if bis.time() != dt.time() else f"{bis - dt.timedelta(days=1):%d.%m.%Y} 24:00"
    grenze = ("von Beginn bis Ende des Einsatzes" if d.von_utc and d.bis_utc else "ab Beginn des Einsatzes" if d.von_utc
              else "bis Ende des Einsatzes" if d.bis_utc else "")
    return f"{von:%d.%m.%Y %H:%M} – {ende} UTC", grenze


def ohne_geheimnisse(cfg: dict) -> dict:
    """Konfiguration für Bericht und Rohdaten-ZIP: Zugangsdaten werden geleert, nie weitergegeben."""
    out = copy.deepcopy(cfg)
    for pfad in geheimnisse_in(out):
        ziel = out
        teile = pfad.split(".")
        for k in teile[:-1]:
            ziel = ziel[k]
        ziel[teile[-1]] = ""
    return out


BILDFORMATE = ("webp", "png")
WEBP_AUFWAND = 4          # Kompressionsaufwand 0–6 (Pillow „method“); KW 48: Stufe 4 8,8 MB in 13 s, Stufe 6 7,9 MB in 126 s


def _bild(png: bytes, bildformat: str = "webp") -> str:
    """Diagramm als data-URI für den Bericht. webp: verlustfrei (gleiche Pixel wie das PNG, ca. halbe Größe);
    png: unverändert, wie bis Programmversion 0.13.0. SVG (Wochen-Spektren) bleibt SVG."""
    if png.lstrip()[:5] in (b"<?xml", b"<svg "):
        return "data:image/svg+xml;base64," + base64.b64encode(png).decode("ascii")
    if bildformat == "png":
        return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    if bildformat != "webp":
        raise ValueError(f"Unbekanntes Bildformat {bildformat!r} (möglich: {', '.join(BILDFORMATE)})")
    from PIL import Image
    puffer = io.BytesIO()
    with Image.open(io.BytesIO(png)) as bild:
        bild.save(puffer, format="WEBP", lossless=True, method=WEBP_AUFWAND)
    return "data:image/webp;base64," + base64.b64encode(puffer.getvalue()).decode("ascii")


def _datei_uri(pfad: Path) -> str | None:
    if not pfad.exists():
        return None
    endung = pfad.suffix.lower().lstrip(".")
    mime = {"svg": "image/svg+xml", "jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(endung, f"image/{endung}")
    return f"data:{mime};base64," + base64.b64encode(pfad.read_bytes()).decode("ascii")


def schreibe_rohdaten_zip(ziel: Path, daten, cfg: dict, kalibrierung: Path | None, webdaten=()) -> None:
    """Tagesdateien unverändert (bereits gepackt, daher ohne erneute Kompression), Konfiguration ohne Zugangsdaten,
    Frequenzliste, – falls vorhanden – Kalibrierdatensatz und die Rohdaten der Webdienste (Wetter, Kp-Index, Gewitter)."""
    with zipfile.ZipFile(ziel, "w") as z:
        for w in webdaten:
            z.writestr(w.datei, w.roh, compress_type=zipfile.ZIP_DEFLATED)
        for tag, pfad in sorted(daten.zips.items()):
            z.write(pfad, f"tagesdateien/{pfad.name}", compress_type=zipfile.ZIP_STORED)
        for tag, pfad in sorted(daten.ergaenzungen.items()):                     # neben der Gerätedatei, wie im Ordner
            z.write(pfad, f"tagesdateien/{pfad.name}", compress_type=zipfile.ZIP_STORED)
        z.writestr("konfiguration.json", json.dumps(ohne_geheimnisse(cfg), ensure_ascii=False, indent=2),
                   compress_type=zipfile.ZIP_DEFLATED)
        if liste := frequenzliste.pfad_aus_konfig(cfg):
            z.write(liste, liste.name, compress_type=zipfile.ZIP_DEFLATED)
        if kalibrierung and kalibrierung.exists():
            z.write(kalibrierung, f"kalibrierung/{kalibrierung.name}", compress_type=zipfile.ZIP_DEFLATED)


def _span_text(spans, tage_mehrere: bool, max_bereiche: int = 4) -> str:
    """Zeitbereiche für die Merkmalstabelle; lange Listen (z. B. ein Raster über die ganze Woche) gekürzt."""
    if len(spans) > max_bereiche:
        return f"{len(spans)} Zeitbereiche, {spans[0][0]:%d.%m. %H:%M} bis {spans[-1][1]:%d.%m. %H:%M}"
    teile = []
    for a, b in spans:
        if b - a >= dt.timedelta(days=1):
            teile.append(f"{a:%d.%m. %H:%M}–{b:%d.%m. %H:%M}")
        else:
            teile.append(f"{a:%d.%m. }{a:%H:%M}–{b:%H:%M}" if tage_mehrere else f"{a:%H:%M}–{b:%H:%M}")
    return ", ".join(teile)


def _span_kurz(spans) -> str:
    """Zeitbereich in einer Zeile (Executive Summary): ein Bereich wie in den Tabellen, mehrere als Beginn des ersten bis
    Ende des letzten mit ihrer Anzahl, z. B. „12.12. 00:00–14.12. 23:00 (28×)“."""
    if len(spans) <= 1:
        return _span_text(spans, True) if spans else "–"
    return f"{spans[0][0]:%d.%m. %H:%M}–{spans[-1][1]:%d.%m. %H:%M} ({len(spans)}×)"


def _kategorie(katalog, schluessel: str) -> dict:
    """Kategorie für Tabellen: Titel und, bei Störern, ihre Farbe aus dem Wissenskatalog (7k)."""
    k = katalog.get(schluessel)
    farbe = getattr(k, "farbe", "") or ""
    return {"titel": k.titel if k else schluessel, "farbe": farbe}


def _tage(spans) -> list[dt.date]:
    """Alle UTC-Tage, die die Zeitbereiche [Beginn, Ende) berühren; ein Ende um Mitternacht zählt nicht als eigener Tag
    (14.12. 00:00–21.12. 00:00 sind 7 Tage)."""
    tage = set()
    for a, b in spans:
        t = a.date()
        letzter = (b - dt.timedelta(microseconds=1)).date() if b > a else t
        while t <= letzter:
            tage.add(t)
            t += dt.timedelta(days=1)
    return sorted(tage)


SCHALTFENSTER_MAX_BEREICH = dt.timedelta(hours=24)   # längere Zeitbereiche (Dauerzustand) sagen über ein Fenster nichts


def _im_schaltfenster(spans, fenster: list[dict], raster_min: int) -> list[dict]:
    """Schaltfenster (protokoll.schaltfenster), in die ein Merkmal oder Störbild fällt, für die KI-Eingabe. Gezählt wird
    eine Messung im Fenster: Ein Zeitbereich [Beginn, Ende) hat Messungen von Beginn bis Ende minus Raster. lage „ganz“:
    alle Messungen liegen im Fenster, sonst „teilweise“ mit der Zahl der Zeitbereiche, die es berühren. Zeitbereiche
    ab 24 Stunden (z. B. ein Raster über die ganze Woche) zählen nicht."""
    raster = dt.timedelta(minutes=raster_min)
    out = []
    for w in fenster:
        von, bis = (w[k].astimezone(dt.timezone.utc) for k in ("von", "bis"))
        drin = [(a, b) for a, b in spans if b - a < SCHALTFENSTER_MAX_BEREICH and a <= bis and b - raster >= von]
        if not drin:
            continue
        ganz = all(a >= von and b - raster <= bis for a, b in spans)
        zeit = (f"{von:%d.%m. %H:%M}–{bis:%H:%M}" if von.date() == bis.date()
                else f"{von:%d.%m. %H:%M}–{bis:%d.%m. %H:%M}")
        out.append({"eingriffe": w["buchstaben"], "geraet": w["geraet"], "zustand": w["zustand"], "fenster_utc": zeit,
                    "lage": "ganz" if ganz else "teilweise",
                    **({} if ganz else {"zeitbereiche_im_fenster": f"{len(drin)} von {len(spans)}"})})
    return out


def _merkmal_zeilen(merkmale, katalog, stoerbilder=(), fenster: list[dict] = (), raster_min: int = 10) -> list[dict]:
    """Zeilen der Merkmalstabellen (7.1, Anhang B) und der KI-Eingabe. fenster: Schaltfenster der Eingriffe
    (protokoll.schaltfenster); je Merkmal außer der Wirkung eines Eingriffs (Art eingriff) die Fenster, in die es fällt."""
    zu_sb = {f.nr: x for x in stoerbilder for f in x.merkmale}
    rang = {x.kennung: i for i, x in enumerate(stoerbilder)}
    zeilen = []
    for f in merkmale:
        tage = _tage(f.spans)
        k = katalog.get(f.kategorie)
        sb = zu_sb.get(f.nr)
        zeilen.append({"nr": f.nr, "typ": f.typ, "kategorie": f.kategorie, "kategorie_titel": k.titel if k else f.kategorie,
                       "kategorie_farbe": _kategorie(katalog, f.kategorie)["farbe"],
                       "schwere": f.schwere, "tage": ", ".join(f"{t:%d.%m.}" for t in tage) if len(tage) <= 3 else f"{len(tage)} Tage",
                       "zeit": _span_text(f.spans, len(tage) > 1), "text": f.text,
                       "helfer": f"{f.helfer} {f.helfer_version}".strip(), "art": k.art if k else "",
                       "stoerbild": sb.kennung if sb else "", "stoerbild_farbe": sb.farbe if sb else "",
                       "stoerbild_schrift": sb_mod.schriftfarbe(sb.farbe) if sb else "",
                       "stoerbild_rang": (rang[sb.kennung] if sb else len(rang), f.nr),
                       "schaltfenster": [] if k and k.art == "eingriff" else _im_schaltfenster(f.spans, fenster, raster_min)})
    return zeilen


def _nicht_geprueft_zeilen(katalog: dict, gruende: dict[str, str]) -> list[dict]:
    """Rows of the table of checks that were not possible (7.1): one per reason, with the titles of its categories."""
    je_grund: dict[str, list[str]] = {}
    for x in ki_nicht_geprueft(katalog, gruende):
        je_grund.setdefault(x["grund"], []).append(x["titel"])
    return [{"grund": grund, "titel": sorted(titel)} for grund, titel in sorted(je_grund.items(), key=lambda x: sorted(x[1]))]


ZONENKUERZEL = {"CET": "MEZ", "CEST": "MESZ"}


def _ortszeit(t: dt.datetime | None, zone: str) -> str:
    """Ortszeit zu einem UTC-Zeitpunkt, z. B. '10:48 MEZ'; das Datum nur, wenn es vom UTC-Datum abweicht."""
    if t is None:
        return ""
    from zoneinfo import ZoneInfo
    o = t.astimezone(ZoneInfo(zone))
    kuerzel = ZONENKUERZEL.get(o.tzname(), o.tzname())
    return f"{o:%d.%m.} {o:%H:%M} {kuerzel}" if o.date() != t.astimezone(UTC).date() else f"{o:%H:%M} {kuerzel}"


def _zeitgleich(eintraege: list[dict], stoerbilder) -> list[dict]:
    """Interferers that begin or end with an intervention (helfer.eingriffe.zeitbezug, strongest first), one entry per pattern and
    change. A pattern that is not in the report has no letter here: a switching pair points to the device all the same."""
    zu_sb = {f.nr: x for x in stoerbilder for f in x.merkmale if x.im_bericht}
    out: dict[tuple, dict] = {}
    for m in eintraege:
        sb = zu_sb.get(m["nr"])
        name = {"stoerbild": sb.kennung, "farbe": sb.farbe, "schrift": sb_mod.schriftfarbe(sb.farbe)} if sb else {"stoerbild": ""}
        out.setdefault((name["stoerbild"], m["typ"], m["wechsel"]), {**name, **{k: m[k] for k in ("typ", "wechsel", "paar")}})
    return list(out.values())


def _eingriff_zeilen(eingriffe: list, merkmale: list, umkehrungen: list[Umkehr], cfg: dict, zeitgleich: dict | None = None,
                     stoerbilder=(), geprueft: bool = True) -> list[dict]:
    """Zeilen der Tabelle „Eingriffe vor Ort“ (6.2): Zeitpunkt in UTC und Ortszeit, Notiz und Ergebnis des Umkehrtests
    (umkehrungen, helfer.eingriffe.umkehrtest). Ist die Wirkung nachgewiesen, stehen dabei der Gegenvorgang, die Nummer des
    Merkmals und unter wirkung die Änderung bei diesem Vorgang: im Frequenzbereich mit den meisten Blöcken und in den Bändern.
    zeitgleich: Störer-Merkmale, die mit dem Eingriff beginnen oder enden (helfer.eingriffe.zeitbezug), hier je Störbild.
    geprueft = False: Der Helfer eingriffe ist abgeschaltet, kein Eingriff ist bewertet."""
    zone = cfg["intervention_log"]["entry_timezone"]
    nummern = {f.kennzahlen["eingriff"]: f.nr for f in merkmale if f.kategorie == "EINGRIFF_WIRKUNG"}
    ergebnis = {}
    for r in umkehrungen:
        for i, e, gegen in ((1, r.b, r.a), (0, r.a, r.b)):                          # an entry with an end shows its beginning
            ergebnis[e.buchstabe] = {"umkehrtest": f"nicht prüfbar ({r.grund})" if r.grund else "keine Umkehr nachweisbar", "wirkung": []}
            if r.belegt:
                haupt = r.hauptbereich
                bereich = _frequenzen_tabelle([(haupt["von_mhz"], haupt["bis_mhz"])])[0] + " MHz"
                ergebnis[e.buchstabe] = {
                    "umkehrtest": "nachgewiesen", "nr": nummern.get(r.a.buchstabe), "gegenvorgang": "" if e is gegen else gegen.buchstabe,
                    "wirkung": [{"bereich": wo, "differenz_db": x["differenz_db"][i]}
                                for wo, x in [(bereich, haupt), *((x["band"], x) for x in r.baender)]]}
    return [{"buchstabe": e.buchstabe, "beginn_utc": e.beginn_utc, "beginn_ort": _ortszeit(e.beginn_utc, zone),
             "art": e.art, "geraet": e.geraet, "notiz": e.notiz, "funkbetrieb": e.funkbetrieb,
             "zeitgleich": _zeitgleich((zeitgleich or {}).get(e.buchstabe, []), stoerbilder),
             **ergebnis.get(e.buchstabe, {"umkehrtest": "nicht bewertet (Funkbetrieb)" if geprueft else "nicht geprüft (abgeschaltet)",
                                          "wirkung": []})} for e in eingriffe]


def _funkbetrieb_zeilen(sperren: list, vorhanden: set, cfg: dict) -> list[dict]:
    """Zeilen der Tabelle „Funkbetrieb“ (6.3): Sperrzeit (UTC, mit Rand und Zeitunsicherheit), Gerät, Eingriffe, Zahl
    der ausgeblendeten Messungen und Hinweis auf fehlende Gegenereignisse."""
    from ..protokoll import funkbetrieb_parameter
    p = funkbetrieb_parameter(cfg)
    return [{"von": s.von, "bis": s.bis, "geraet": s.geraet, "eingriffe": s.buchstaben, "art": s.art, "hinweis": s.hinweis,
             "messungen": sum(1 for t in vorhanden if s.von <= t < s.bis), "rand_min": p["margin_min"]} for s in sperren]


def _mhz(x: float, stellen: int = 3) -> str:
    return z(x, stellen).rstrip("0").rstrip(",")


def _frequenzen_tabelle(bereiche: list[tuple[float, float]]) -> list[str]:
    """Frequenzbereiche der Störbild-Tabelle in MHz, auf 2 Nachkommastellen gerundet, je Bereich ein Eintrag; fallen
    die Grenzen beim Runden zusammen, steht nur ein Wert; gleiche Einträge entfallen."""
    out: list[str] = []
    for a, b in bereiche:
        lo, hi = _mhz(a, 2), _mhz(b, 2)
        x = lo if lo == hi else f"{lo}–{hi}"
        if x not in out:
            out.append(x)
    return out


def _zeiten_tabelle(spans) -> list[dict]:
    """Zeitbereiche der Störbild-Tabelle, je Bereich ein Eintrag (alle einzeln, nicht zusammengefasst): Datum, Beginn
    und Ende in einer Zeile. Beim Ende steht das Datum nur, wenn es ein anderer Tag ist (Mitternacht als Ende desselben
    Tages 24:00). Folgt ein Bereich am selben Tag, entfällt sein Datum (wiederholt = True: die Vorlage hält dessen Platz
    frei, damit die Uhrzeiten untereinander stehen)."""
    out = []
    for a, b in spans:
        if b.date() == a.date():
            ende = f"{b:%H:%M}"
        elif b.date() == a.date() + dt.timedelta(days=1) and b.time() == dt.time():
            ende = "24:00"
        else:
            ende = f"{b:%d.%m. %H:%M}"
        out.append({"datum": f"{a:%d.%m.}", "wiederholt": bool(out) and out[-1]["datum"] == f"{a:%d.%m.}",
                    "von": f"{a:%H:%M}", "bis": ende})
    return out


def _stoerbild_zeilen(stoerbilder, katalog, fenster: list[dict] = (), raster_min: int = 10,
                      gesperrt: set[dt.datetime] = frozenset()) -> list[dict]:
    """Zeilen der Störbild-Tabelle (Abschnitt 3), nach Kennung sortiert: Kategorien mit Farbe und Beschreibung (Fließtext
    und, wo der Helfer sie liefert, Gliederung; Doppelmeldungen zuletzt), Merkmale mit Grundlage, Zeit- und Frequenzbereiche
    je einzeln, Dauer, Erhöhung. gesperrt: Messzeitpunkte mit eigenem Funkbetrieb; soweit sie in die Zeitbereiche fallen,
    stehen sie dort als nicht bewertet. Für die KI-Eingabe die Schaltfenster der Eingriffe (protokoll.schaltfenster), in die das
    Störbild fällt."""
    zeilen = []
    for x in stoerbilder:
        spans = x.spans
        bereiche = vereinigen(fb for f in x.merkmale for fb in (f.frequenzbereiche() or []))
        kategorien: dict[str, dict] = {}                           # je Kategorie: Beschreibung des ersten Merkmals
        for f in sorted(x.merkmale, key=sb_mod.ist_doppelmeldung):
            if f.kategorie not in kategorien:
                kategorien[f.kategorie] = {**_kategorie(katalog, f.kategorie), "text": f.text, "gliederung": f.gliederung,
                                           "weitere": 0}
            else:
                kategorien[f.kategorie]["weitere"] += 1
        if x.fern:                                                # one description for all bands, the most frequent first
            kategorien[sb_mod.FERN].update(texte.breitbandige_aussendung(
                sorted((f.kennzahlen for f in x.merkmale), key=lambda kz: -kz["anteil_prozent"])), weitere=0)
        zeilen.append({"kennung": x.kennung, "farbe": x.farbe, "schrift": sb_mod.schriftfarbe(x.farbe),
                       "merkmale": ", ".join(map(str, x.nummern)), "nummern": x.nummern, "anzahl": len(x.merkmale),
                       "kategorien": list(kategorien.values()),
                       "hauptkategorie": _kategorie(katalog, x.hauptkategorie)["titel"],
                       "zeit": _span_text(spans, True),              # Sprachmodell: immer mit Datum, lange Listen gekürzt
                       "frequenz": ", ".join(f"{_mhz(a)}–{_mhz(b)}" for a, b in bereiche) if bereiche else "ohne Frequenzbezug",
                       "zeiten": _zeiten_tabelle(spans),             # Tabelle: je Zeitbereich eine Zeile, alle einzeln
                       "nicht_bewertet": _zeiten_tabelle(zeitbereiche(
                           (t for t in gesperrt if any(a <= t < b for a, b in spans)), dt.timedelta(minutes=raster_min), 0)),
                       "frequenzen": _frequenzen_tabelle(bereiche),  # Tabelle: je Bereich eine Zeile, leer = ohne Frequenzbezug
                       "zeit_kurz": _span_kurz(spans),                # Executive Summary: eine Zeile
                       "frequenz_kurz": (f"{_mhz(bereiche[0][0])}–{_mhz(bereiche[-1][1])}"
                                         + (f" ({len(bereiche)}×)" if len(bereiche) > 1 else "")) if bereiche else "–",
                       "grundlage": sb_mod.begruendung(x, lambda kat: katalog[kat].titel if kat in katalog else kat),
                       "messungen": x.aktive_messungen, "dauer_h": x.dauer_h, "erhoehung_db": x.erhoehung_db,
                       "prioritaet_dbh": x.prioritaet_dbh, "aktiv_prozent": x.aktiv_prozent, "lange_aktiv": x.lange_aktiv,
                       "hoehe_db": x.hoehe_db, "ohne_messbare_erhoehung": x.ohne_messbare_erhoehung, "fern": x.fern,
                       "schaltfenster": _im_schaltfenster(spans, fenster, raster_min)})
    return sorted(zeilen, key=lambda z: (len(z["kennung"]), z["kennung"]))   # nach Störbild: A … Z, AA …


def _ohne_prioritaet(stoerbild_zeilen: list[dict]) -> list[dict]:
    """Patterns in the report without a priority, for the Executive Summary: one row per main category, of its other patterns only
    the letters (auch). A row for each pattern would mostly list single carriers and push the main comb far down. Patterns whose
    priority stays open come first, because their effect on the noise floor is unknown; then those that do not raise it measurably,
    last the distant emissions. Within each, the highest first."""
    je_kategorie: dict[str, list[dict]] = {}
    ohne = [z for z in stoerbild_zeilen if z["prioritaet_dbh"] is None]
    for z in sorted(ohne, key=lambda z: (z["fern"], not z["lange_aktiv"], -(z["hoehe_db"] or 0))):
        je_kategorie.setdefault(z["hauptkategorie"], []).append(z)
    return [{**erstes, "auch": [z["kennung"] for z in weitere]} for erstes, *weitere in je_kategorie.values()]


def _stoerbild_uebersicht(stoerbilder, katalog, baender: dict[str, tuple[float, float]]) -> dict:
    """Overview at the start of section 3.x: one row per interference category, one column per report band.
    Each cell counts the interference patterns with a feature of this category touching the band (band membership as in
    diagramme.betrifft, i.e. as in the timeline figure). Rows in the order of the category's first occurrence; categories
    that touch none of the report bands are left out."""
    erstes: dict[str, dt.datetime] = {}
    for sb in stoerbilder:
        for f in sb.merkmale:
            beginn = min((a for a, _ in f.spans), default=dt.datetime.max.replace(tzinfo=UTC))
            erstes[f.kategorie] = min(erstes.get(f.kategorie, beginn), beginn)
    zeilen = []
    for kat in sorted(erstes, key=lambda k: (erstes[k], k)):
        zellen = [sum(any(f.kategorie == kat and diagramme.betrifft(f, lo, hi) for f in sb.merkmale) for sb in stoerbilder)
                  for lo, hi in baender.values()]
        if any(zellen):
            zeilen.append({**_kategorie(katalog, kat), "zellen": zellen})
    return {"baender": list(baender), "zeilen": zeilen}


ABWEICHUNG_AB_DB, ABWEICHUNG_STUFEN, ABWEICHUNG_TAGE = 1.0, 3, 14      # shown from this value on, colour steps, days side by side


def _abweichung_tabellen(abweichung: dict, baender: list[str], tage: list[dt.date]) -> list[dict]:
    """Deviation from the usual level (kennzahlen.abweichung_vom_ueblichen) for the report: one table per 14 days, a row per band, four
    cells per day. Each cell has its value, the text (whole dB, empty below ABWEICHUNG_AB_DB) and the CSS class."""
    def zelle(band: str, tag: dt.date, viertel: int) -> dict:
        wert = abweichung.get(band, {}).get(tag.isoformat(), [None] * 4)[viertel]
        titel = f"{band}, {tag:%d.%m.}, {6 * viertel:02d}–{6 * viertel + 6:02d} Uhr: "
        if wert is None:
            return {"text": "", "klasse": "leer", "titel": titel + "zu wenige Messungen"}
        titel += ("+" if wert > 0 else "") + z(wert) + " dB"
        if abs(wert) < ABWEICHUNG_AB_DB:
            return {"text": "", "klasse": "", "titel": titel}
        return {"text": z(wert, 0), "titel": titel, "klasse": "tief" if wert < 0 else f"hoch-{min(round(wert), ABWEICHUNG_STUFEN)}"}
    return [] if not abweichung else [
        {"tage": [(diagramme.WOCHENTAGE[t.weekday()], f"{t:%d.%m.}") for t in block],
         "zeilen": [{"band": band, "zellen": [zelle(band, t, v) for t in block for v in range(4)]} for band in baender]}
        for block in (tage[i:i + ABWEICHUNG_TAGE] for i in range(0, len(tage), ABWEICHUNG_TAGE))]


def _umgebung() -> Environment:
    env = Environment(loader=FileSystemLoader(VORLAGE_ORDNER), autoescape=True, undefined=StrictUndefined,
                      trim_blocks=True, lstrip_blocks=True)

    def zahl(x, stellen=1, einheit=""):
        if x is None:
            return "–"
        s = z(x, stellen)
        return f"{s} {einheit}" if einheit else s
    env.filters["zahl"] = zahl

    def rural(x, stellen=1):
        """Abstand zu Rural für Fließtext: negative Werte als „… dB unter Rural“ (Tabellen behalten das Vorzeichen)."""
        if x is None:
            return "–"
        return f"{zahl(abs(x), stellen)} dB {'unter' if round(x, stellen) < 0 else 'über'} Rural"
    env.filters["rural"] = rural
    env.filters["koordinaten"] = koordinaten_text
    env.filters["prozent"] = lambda x, stellen=1: "–" if x is None else f"{z(x * 100, stellen)} %"
    env.filters["datum"] = lambda t: t.strftime("%d.%m.%Y")
    env.filters["einsatz_zeit"] = einsatz_zeit
    env.filters["utc"] = lambda t: t.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")
    env.filters["zeitbereiche"] = lambda spans: _span_text(spans, True) if spans else "–"      # immer mit Datum
    env.filters["skala_farbe"] = diagramme.skala_farbe              # Farbe auf der Skala der Wasserfalldiagramme
    env.filters["schriftfarbe"] = lambda farbe: sb_mod.schriftfarbe(farbe) if farbe else "inherit"

    @pass_context
    def merkmal_links(ctx, x) -> Markup:
        """Finding numbers as links to their description in appendix B: a list of numbers, or a text with „Merkmal 5“ or
        „Merkmale 5, 7“. A finding that is only in the protocol has no description there and gets no link."""
        ziel, beschrieben = ctx.get("anhang_href") or "", {f["nr"] for f in ctx["merkmale"]}

        def link(nr: int) -> Markup:
            return Markup('<a href="{}#merkmal-{}">{}</a>').format(ziel, nr, nr) if nr in beschrieben else Markup(nr)
        if not isinstance(x, str):
            return Markup(", ").join(link(nr) for nr in x)
        return Markup(re.sub(r"\bMerkmal \d+|\bMerkmale \d+(?:, \d+)*",
                             lambda m: re.sub(r"\d+", lambda n: link(int(n[0])), m[0]), str(escape(x))))
    env.filters["merkmal_links"] = merkmal_links
    return env


SUMMARY_DICHTE_MAX = 2


def summary_seiten(html: str) -> int:
    """Seiten der Executive Summary im PDF: nur ihr Abschnitt mit Kopf und Stil der Vorlage, gesetzt von WeasyPrint."""
    from weasyprint import HTML
    kopf, rest = html.split("<body>", 1)
    start = rest.index('<section class="kapitel summary')
    teil = rest[start:rest.index("</section>", start) + len("</section>")]
    return len(HTML(string=f"{kopf}<body>{teil}</body></html>", base_url=str(VORLAGE_ORDNER)).render().pages)


def historie_dieser_version(a: Auftrag, erzeugt: dt.datetime) -> list[dict]:
    """Historie der Vorgängerversion plus Eintrag dieser Version; prüft Reihenfolge und Beschreibung."""
    aenderung = historie_mod.bereinige(a.aenderung or a.formular.get("aenderungsnotiz") or "")
    if not aenderung:
        if a.version > 1:
            raise ValueError(f"Version {a.version}: Beschreibung der Änderung fehlt (Änderungshistorie)")
        aenderung = historie_mod.ERSTERSTELLUNG
    nummern = [int(e["version"]) for e in a.historie]
    if a.version > 1 and (not nummern or nummern[-1] != a.version - 1 or nummern != sorted(set(nummern))):
        raise ValueError(f"Version {a.version}: Änderungshistorie der Version {a.version - 1} fehlt oder ist unvollständig")
    if a.version == 1 and nummern:
        raise ValueError("Version 1 hat keine Vorgängerversion")
    return [*a.historie, historie_mod.eintrag(a.version, erzeugt, f"ENAMS-Auswertung {__version__}",
                                                f"{VORLAGE_NAME} {VORLAGE_VERSION}", aenderung)]


def abgeschaltet(cfg: dict) -> dict:
    """What does not take part in the report (configuration, analysis): names of the helpers, and whether findings are grouped into
    interference patterns."""
    return {"helfer": sorted(set(alle_helfer()) - eingeschaltet(cfg)),
            "stoerbilder": not (cfg.get("analysis") or {}).get("interference_patterns", "analysis" not in cfg)}


def _abgeschaltet_text(aus: dict, katalog: dict) -> dict:
    """What is switched off, for the template: also whether this leaves no check of data and device, or none for interferers."""
    arten = {n: {katalog[s].art for s in h.kategorien if s in katalog} for n, h in alle_helfer().items()}

    def alle_aus(passt) -> bool:
        return all(n in aus["helfer"] for n, a in arten.items() if passt(a))
    return {**aus, "alle": len(aus["helfer"]) == len(arten), "eingriffe": "eingriffe" in aus["helfer"],
            "dcf77": "dcf77" in aus["helfer"], "daten_geraet": alle_aus(lambda a: a - {"stoerer", "eingriff", "nutzsignal"}),
            "stoerer": aus["stoerbilder"] or alle_aus(lambda a: "stoerer" in a)}


@dataclass
class Analyse:
    katalog: dict
    merkmale: list
    kz: object                                   # kennzahlen.Kennzahlen
    stoerbilder: list                            # alle; im Bericht nur die mit im_bericht (stoerbilder, Schritt 9)
    im_bericht: list                             # Merkmale, die der Bericht zeigt (stoerbilder.fuer_bericht)
    kennzeichen: list                            # Merkmale und Störbilder für die Diagramme (stoerbilder.fuer_diagramme)
    nicht_geprueft: dict = field(default_factory=dict)   # Kategorie → Grund, von den Helfern gemeldet (helfer.NichtPruefbar)
    verworfen: dict = field(default_factory=dict)        # Kategorie → von den Helfern verworfene Änderungen mit Grund
    zeitbezug: dict = field(default_factory=dict)        # Eingriff → zeitgleiche Störer-Merkmale (eingriffe.zeitbezug)
    umkehrtest: list[Umkehr] = field(default_factory=list)   # Rauschpegel bei Eingriff und Gegenvorgang, auch ohne Befund
    abgeschaltet: dict = field(default_factory=lambda: {"helfer": [], "stoerbilder": False})    # siehe abgeschaltet()


def analysiere(k: Kontext) -> Analyse:
    """Merkmale, Kennzahlen und Störbilder eines Zeitraums wie im Bericht; auch für die Abbildungsskripte (docs/skripte).
    k: Kontext aus bericht.kontext, der auf die geladenen Daten verweist. Abgeschaltete Helfer und das abgeschaltete
    Störbild-Verfahren laufen nicht; Störer-Merkmale ohne Störbild stehen nur im Protokoll."""
    d, cfg, aus = k.daten, k.cfg, abgeschaltet(k.cfg)
    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    merkmale = kz_mod.ermittle_merkmale(katalog, k)
    kz = kz_mod.berechne(d, merkmale, katalog, cfg, k.standort)
    gemessen = d.vorhanden - d.gesperrt                                  # own radio operation: neither active nor quiet
    stoerbilder = [] if aus["stoerbilder"] else sb_mod.bilde(merkmale, katalog, gemessen, cfg)
    pegel_cache: dict[tuple[float, float], dict | None] = {}

    def pegel(lo_mhz: float, hi_mhz: float):
        if (lo_mhz, hi_mhz) not in pegel_cache:
            pegel_cache[lo_mhz, hi_mhz] = kz_mod.pegelreihe(d, lo_mhz * 1e6, hi_mhz * 1e6)
        return pegel_cache[lo_mhz, hi_mhz]
    ausgeschlossen, _ = kz_mod.ungueltige_messungen(merkmale, d.vorhanden, d.funkbetrieb)
    sb_mod.bewerte(stoerbilder, pegel, d.vorhanden - ausgeschlossen, d.raster_min)
    kz.abweichung = kz_mod.abweichung_vom_ueblichen(k.spektren, cfg, d.raster_min, ausgeschlossen)
    kz.stoerbilder, kz.stoerbilder_im_bericht = len(stoerbilder), sum(sb.im_bericht for sb in stoerbilder)
    im_bericht = sb_mod.fuer_bericht(merkmale, stoerbilder, katalog)
    mit_eingriffen = "eingriffe" not in aus["helfer"]
    zeitgleich = zeitbezug(d.eingriffe, merkmale, gemessen, d.raster_min, cfg,
                           lambda f: sb_mod.ist_stoerer(f, katalog)) if mit_eingriffen else {}
    return Analyse(katalog, merkmale, kz, stoerbilder, im_bericht, sb_mod.fuer_diagramme(im_bericht, stoerbilder),
                   *(dict(sorted(x.items())) for x in (k.nicht_geprueft, k.verworfen)), zeitgleich,
                   umkehrtest(k) if mit_eingriffen else [], aus)


def _zeichne_bilder(d, baender: list[str], tage: list, kennzeichen: list, katalog: dict, standort: dict, kp, cfg: dict,
                    a: Auftrag) -> tuple[dict, list[str]]:
    """Alle Diagramme als data-URI, auf report.diagram_workers Prozesse verteilt. Rückgabe: (Bilder für die Vorlage,
    Wochen-Spektren für das PDF als SVG; webp: im HTML Rasterbild, dort kleiner, ohne HTML gar nicht gezeichnet)."""
    aufgaben = {("dcf77",): lambda: diagramme.dcf77(d, kennzeichen, cfg)}
    wochen = [(band, woche) for band in baender for woche in diagramme.wochen(tage)]
    svg = a.pdf and a.bildformat == "webp"
    for i, (band, woche) in enumerate(wochen):
        aufgaben["wasserfall", i] = lambda b=band, w=woche: diagramme.wochenvergleich(d, b, w, kennzeichen, standort, kp)
        if a.html or not svg:
            aufgaben["spektren", i] = lambda b=band, w=woche: diagramme.wochen_spektren(d, b, w, kennzeichen, cfg, vektor=False)
        if svg:
            aufgaben["svg", i] = lambda b=band, w=woche: diagramme.wochen_spektren(d, b, w, kennzeichen, cfg, vektor=True)
    for t in tage:
        aufgaben["tag", t] = lambda t=t: diagramme.tages_wasserfall(d, t, standort, kp)
        aufgaben["tag_baender", t] = lambda t=t: diagramme.tages_baender(d, t, standort, kp)
    if kp is not None:
        aufgaben["kp_index",] = lambda: diagramme.kp_index(kp, tage)
    if stoerbilder := [e for e in kennzeichen if isinstance(e, sb_mod.Stoerbild)]:
        aufgaben["stoerbild_verlauf",] = lambda: diagramme.stoerbild_verlauf(d, stoerbilder, katalog, standort)

    prozesse = int(cfg["report"]["diagram_workers"])           # 9 Tage, 10 Bänder: 92 s nacheinander, 21 s mit 6 Prozessen
    fertig = dict(zip(aufgaben, parallel.ausfuehren([lambda f=f: _bild(f(), a.bildformat) for f in aufgaben.values()], prozesse)))
    bilder = {"dcf77": fertig["dcf77",],
              "baender": [{"band": band, "woche": diagramme.wochen_titel(woche), "wasserfall": fertig["wasserfall", i],
                           "spektren": fertig.get(("spektren", i))} for i, (band, woche) in enumerate(wochen)],
              "tage": [{"tag": t, "bild": fertig["tag", t], "baender": fertig["tag_baender", t]} for t in tage],
              "kp_index": fertig.get(("kp_index",)), "stoerbild_verlauf": fertig.get(("stoerbild_verlauf",))}
    return bilder, [fertig["svg", i] for i in range(len(wochen))] if svg else []


def erzeuge(a: Auftrag, fortschritt=lambda text: None) -> Ergebnis:
    cfg = a.cfg
    bc, sb_cfg = cfg["report"], sb_mod.parameter(cfg)
    erzeugt = (a.erzeugt_utc or dt.datetime.now(UTC)).astimezone(UTC)
    bericht_id = a.bericht_id or uuid7(int(erzeugt.timestamp() * 1000))
    historie = historie_dieser_version(a, erzeugt)
    tage = daten_mod.tage_im_zeitraum(a.von, a.bis)
    baender = a.baender or bc["bands"] or list(cfg["bands_khz"])

    k = kontext_mod.lade(a.tageszips, tage, cfg, baender, station=a.station, geraetebuch=a.geraetebuch, protokoll=a.protokoll,
                         einsatz=a.einsatz, gegenprobe=a.gegenprobe, wetter_datei=a.wetter_datei, gewitter_datei=a.gewitter_datei,
                         webdienste=True, fortschritt=fortschritt)
    d, standort, ist_default, wetter, gewitter = k.daten, k.standort, k.standort_ist_default, k.wetter, k.gewitter
    kp, kp_fehler = kp_holen(a, tage, fortschritt)

    fortschritt("Prüfe Merkmale …")
    an = analysiere(k)
    katalog, merkmale, kz, stoerbilder, kennzeichen = an.katalog, an.merkmale, an.kz, an.stoerbilder, an.kennzeichen
    kz.unvollstaendige_tage = kz_mod.unvollstaendige_tage(
        d, float(bc["complete_day_min_coverage"]), erzeugt)

    if a.bildformat not in BILDFORMATE:
        raise ValueError(f"Unbekanntes Bildformat {a.bildformat!r} (möglich: {', '.join(BILDFORMATE)})")
    if not (a.pdf or a.html):
        raise ValueError("Kein Ausgabeformat gewählt (PDF, HTML oder beide)")
    fortschritt("Zeichne Diagramme …")
    bilder, spektren_pdf = _zeichne_bilder(d, baender, tage, kennzeichen, katalog, standort, kp, cfg, a)

    zeitraum_datei, zeitraum_lesbar = zeitraum_text(tage)
    genau, grenze = genauer_zeitraum(d)
    zeitraum = {"von": tage[0], "bis": tage[-1], "lesbar": zeitraum_lesbar, "genau": genau, "grenze": grenze, "tage": len(tage),
                "tage_mit_daten": len(d.zips), "ausserhalb": len(d.ausserhalb)}
    a.ausgabe.mkdir(parents=True, exist_ok=True)
    stamm = belege_stamm(a.ausgabe, erzeugt, d.station, zeitraum_datei, a.version, bericht_id)
    name = lambda inhalt, endung: dateiname(stamm, inhalt, endung)  # noqa: E731
    dateien: dict[str, Path] = {}

    mit_zip = bc["raw_data_zip_manual"] if a.rohdaten_zip is None else a.rohdaten_zip
    rohdaten = None
    if mit_zip:
        fortschritt("Packe Rohdaten …")
        dateien["rohdaten"] = a.ausgabe / name("Rohdaten", "zip")
        kalibrierung = a.tageszips / "alignment.sql"
        schreibe_rohdaten_zip(dateien["rohdaten"], d, cfg, kalibrierung, [w for w in (wetter, kp, gewitter) if w is not None])
        rohdaten = {"datei": dateien["rohdaten"].name, "groesse_mb": dateien["rohdaten"].stat().st_size / 1e6,
                    "sha256": sha256(str(dateien["rohdaten"]))}

    if wetter is not None:                                       # immer, auch ohne Rohdaten-ZIP: Bericht nachvollziehbar
        dateien["wetter"] = a.ausgabe / name(f"Wetter-{wetter.dienst}", "json")
        dateien["wetter"].write_bytes(wetter.roh)
    if kp is not None:                                           # ebenso; die Datei steht unter der Lizenz des GFZ
        dateien["kp"] = a.ausgabe / name(f"Kp-{kp_mod.DIENST}", "json")
        dateien["kp"].write_bytes(kp.roh)
    if gewitter is not None:
        dateien["gewitter"] = a.ausgabe / name(f"Gewitter-{gewitter_mod.DIENST}", "json")
        dateien["gewitter"].write_bytes(gewitter.roh)

    messungen = _messungen_je_datei(d)
    eingaben = [{"datei": p.name, "sha256": sha256(str(p)), "groesse_mb": p.stat().st_size / 1e6, "messungen": messungen[p],
                 "ergaenzung": p in d.ergaenzungen.values()} for p in d.eingabedateien]
    station_info = (d.geraetebuch or {}).get("station", {})
    kurztitel = f"ENAMS {d.station} · {zeitraum_lesbar}"
    logo_pfad = bc["logo"] or ""
    helfer = alle_helfer()
    verwendete_helfer = sorted({(f.helfer, f.helfer_version) for f in merkmale if f.helfer} |
                               {(h.name, h.version) for h in helfer.values() if h.name not in an.abgeschaltet["helfer"]
                                and any(katalog.get(kat) and katalog[kat].status == "umgesetzt" for kat in h.kategorien)})

    eingriff_zeilen = _eingriff_zeilen(d.eingriffe, merkmale, an.umkehrtest, cfg, an.zeitbezug, stoerbilder,
                                       "eingriffe" not in an.abgeschaltet["helfer"])
    fenster = schaltfenster(d.eingriffe)
    gezeigt = [x for x in stoerbilder if x.im_bericht]            # die übrigen stehen nur im Protokoll
    stoerbild_zeilen = _stoerbild_zeilen(gezeigt, katalog, fenster, d.raster_min, d.gesperrt)
    merkmal_zeilen = _merkmal_zeilen(an.im_bericht, katalog, gezeigt, fenster, d.raster_min)
    ki = _ki_interpretation(a, d, an, merkmal_zeilen, stoerbild_zeilen, eingriff_zeilen, tage, zeitraum,
                            ist_default, f"3.{len(bilder['baender']) + 1}", fortschritt, kp)

    glossar = lade_glossar()
    kontext = {
        "kurztitel": kurztitel, "bericht_id": str(bericht_id), "version": a.version, "erzeugt": erzeugt,
        "skala": {"von": diagramme.SKALA[0], "bis": diagramme.SKALA[1], "verlauf": diagramme.skala_verlauf()},
        "striche": {"sichtbar_db": sichtbar_ab(0), "breit_db": sichtbar_ab(BREIT_KHZ), "breit_khz": BREIT_KHZ, "hoechstens": diagramme.STRICHE_MAX},
        "summary_dichte": 0,                                    # 0 normal; 1, 2 kompakter, damit sie auf eine Seite passt
        "programm_version": __version__, "vorlage": {"name": VORLAGE_NAME, "version": VORLAGE_VERSION, "owner": VORLAGE_OWNER},
        "logo": _datei_uri(WURZEL / logo_pfad) if logo_pfad else None,
        "formular": {f: a.formular.get(f) for f in FORMULAR_FELDER},
        "historie": [{**e, "erstellt": dt.datetime.fromisoformat(e["erstellt_utc"]) if e["erstellt_utc"] else None}
                     for e in historie],
        "station": {"id": d.station, "name": station_info.get("name"), "seriennummer": station_info.get("seriennummer")},
        "einsatz": d.einsatz, "umfeld": d.umfeld, "standort": standort, "standort_ist_default": ist_default,
        "zeitraum": zeitraum,
        "unvollstaendig": {"tage": {e["tag"]: e for e in kz.unvollstaendige_tage},
                           "messungen": sum(e["messungen"] for e in kz.unvollstaendige_tage),
                           "erwartet": sum(e["erwartet"] for e in kz.unvollstaendige_tage),
                           "laufend": any(e["laufend"] for e in kz.unvollstaendige_tage)},
        "raster_min": d.raster_min, "baender": baender,
        "kz": kz, "merkmale": merkmal_zeilen, "merkmale_nur_im_protokoll": len(merkmale) - len(merkmal_zeilen),
        "nicht_geprueft": _nicht_geprueft_zeilen(katalog, an.nicht_geprueft), "aus": _abgeschaltet_text(an.abgeschaltet, katalog), "bilder": bilder, "glossar": glossar,
        "stoerbilder": stoerbild_zeilen, "ohne_prioritaet": _ohne_prioritaet(stoerbild_zeilen),
        "stoerbild_uebersicht": _stoerbild_uebersicht(gezeigt, katalog, d.baender),
        "abweichung": {"tabellen": _abweichung_tabellen(kz.abweichung, list(d.baender), tage), "tage": kz_mod.UEBLICH_TAGE,
                       "stunden": kz_mod.UEBLICH_STUNDEN, "ab_db": ABWEICHUNG_AB_DB, "stufen": ABWEICHUNG_STUFEN},
        "dcf_cfg": cfg["dcf77"], "merkmale_cfg": cfg["findings"], "stoerbilder_cfg": sb_cfg, "bloecke_cfg": helfer_parameter(cfg, "bloecke"),
        "spektren_bandbreite": bc["spectra_bandwidth"],
        "uebersicht_block_khz": bc["overview_block_khz"],
        "helfer": [{"name": n, "version": v, "beschreibung": helfer[n].beschreibung if n in helfer else ""} for n, v in verwendete_helfer],
        "grundlagen": {"version": GRUNDLAGEN_VERSION, "beschreibung": GRUNDLAGEN_BESCHREIBUNG},
        "stoerbild_verfahren": {"version": sb_mod.VERSION, "beschreibung": SB_BESCHREIBUNG},
        "eingriffe": eingriff_zeilen, "eingriffe_cfg": helfer_parameter(cfg, "eingriffe"), "protokollstand": d.protokollstand,
        "funkbetrieb": _funkbetrieb_zeilen(d.funkbetrieb, d.vorhanden, cfg),
        "geraet": a.geraetedaten or geraet_mod.fehlt(geraet_mod.OHNE_DATENBANK),
        "rohdaten": rohdaten, "eingaben": eingaben, "ergaenzte_messungen": sum(e["messungen"] for e in eingaben if e["ergaenzung"]),
        "ki_text": KI_NICHT_VERFUEGBAR, "wetter_text": WETTER_NICHT_VERFUEGBAR, "kp_text": KP_NICHT_VERFUEGBAR,
        "gewitter_text": GEWITTER_NICHT_VERFUEGBAR,
        "ki": {"verfuegbar": ki.verfuegbar, "kernaussagen": ki.kernaussagen, "interpretation": ki.interpretation,
               "modell": ki.protokoll.get("modell"), "anbieter": ki.protokoll.get("anbieter_text")},
        "wetter": None if wetter is None else {**dataclasses.asdict(wetter), "roh": None, "sha256": wetter.sha256,
                                                "tage": wetter_mod.tageswerte(wetter)},
        "kp": None if kp is None else {"tage": kp_mod.tageswerte(kp, tage[0], tage[-1]), "vorlaeufig": kp.vorlaeufig,
                                       "abruf": kp.abruf, "quelle": kp_mod.QUELLE, "lizenz": kp_mod.LIZENZ,
                                       "zitate": kp_mod.ZITATE, "aufbereitung": kp_mod.AUFBEREITUNG,
                                       "sturm_ab": kp_mod.STURM_AB},
        "gewitter": None if gewitter is None else _gewitter_angaben(gewitter, tage),
        "kategorien_rural": KATEGORIEN_DB_UEBER_RURAL,
        "anhang_anker": ANHANG_ANKER,
        "dateien": {"pdf": name("Bericht", "pdf") if a.pdf else None, "html": name("Bericht", "html") if a.html else None,
                    "protokoll": name("Protokoll", "json"),
                    "anhang_html": name("Anhang", "html") if a.html else None, "anhang_pdf": name("Anhang", "pdf") if a.pdf else None,
                    "pruefsummen": name(*PRUEFSUMMEN),
                    "wetter": dateien["wetter"].name if "wetter" in dateien else None,
                    "kp": dateien["kp"].name if "kp" in dateien else None,
                    "gewitter": dateien["gewitter"].name if "gewitter" in dateien else None},
        "geraetebuch": d.geraetebuch and d.geraetebuch["quelle"],
    }

    umgebung = _umgebung()
    vorlage, vorlage_anhang = umgebung.get_template("bericht.html.j2"), umgebung.get_template("anhang.html.j2")
    namen = kontext["dateien"]

    fortschritt("Erzeuge Anhang …")                             # zuerst: der Bericht nennt die Prüfsummen des Anhangs
    kontext["anhang_sha256"] = {"html": None, "pdf": None}
    if a.html:
        dateien["anhang_html"] = a.ausgabe / namen["anhang_html"]
        dateien["anhang_html"].write_text(
            glossar_verlinken(vorlage_anhang.render(**kontext, bericht_href=namen["html"]), glossar), encoding="utf-8")
        kontext["anhang_sha256"]["html"] = sha256(str(dateien["anhang_html"]))
    if a.pdf:
        from weasyprint import HTML
        bilder_pdf = bilder                                      # Wochen-Spektren (Anhang D) im PDF als Vektorgrafik
        if spektren_pdf:
            bilder_pdf = {**bilder, "baender": [{**b, "spektren": svg} for b, svg in zip(bilder["baender"], spektren_pdf)]}
        anhang_pdf = glossar_verlinken(vorlage_anhang.render(**{**kontext, "bilder": bilder_pdf}, bericht_href=namen["pdf"]), glossar)
        dateien["anhang_pdf"] = a.ausgabe / namen["anhang_pdf"]
        HTML(string=anhang_pdf, base_url=None).write_pdf(dateien["anhang_pdf"])    # ohne base_url bleiben Links relativ
        kontext["anhang_sha256"]["pdf"] = sha256(str(dateien["anhang_pdf"]))

    bericht = lambda anhang, **mehr: glossar_verlinken(                        # noqa: E731
        vorlage.render(**{**kontext, **mehr, "anhang_href": anhang}), glossar, anhang)
    if a.html:
        fortschritt("Erzeuge HTML …")
        dateien["html"] = a.ausgabe / namen["html"]
        dateien["html"].write_text(bericht(namen["anhang_html"]), encoding="utf-8")

    if a.pdf:                                                    # vor dem Protokoll: ein Protokoll heißt „Version fertig“
        fortschritt("Erzeuge PDF …")
        html_pdf = bericht(namen["anhang_pdf"])
        for dichte in range(1, SUMMARY_DICHTE_MAX + 1):          # Executive Summary höchstens eine Seite
            if summary_seiten(html_pdf) <= 1:
                break
            html_pdf = bericht(namen["anhang_pdf"], summary_dichte=dichte)
        else:
            if summary_seiten(html_pdf) > 1:
                fortschritt("Hinweis: Die Executive Summary ist auch in der kompaktesten Darstellung länger als eine Seite.")
        dateien["pdf"] = a.ausgabe / namen["pdf"]
        HTML(string=html_pdf, base_url=None).write_pdf(dateien["pdf"])            # ohne base_url bleiben Links relativ

    zu_sb, im_bericht = sb_mod.zuordnung(stoerbilder), {f.nr for f in an.im_bericht}
    protokoll = {
        "programm": f"ENAMS-Auswertung {__version__}", "vorlage": f"{VORLAGE_NAME} {VORLAGE_VERSION}",
        "grundlagen": GRUNDLAGEN_VERSION,
        "bericht_id": str(bericht_id), "version": a.version, "erzeugt_utc": erzeugt.isoformat(),
        "station": d.station, "zeitraum": [tage[0].isoformat(), tage[-1].isoformat()],
        "zeitraum_utc": [t.isoformat() for t in d.zeitraum_utc], "messungen_ausserhalb_einsatz": len(d.ausserhalb), "baender": baender,
        "historie": historie, "bildformat": a.bildformat,
        "standort": standort, "standort_ist_default": ist_default, "eingaben": eingaben,
        "geraetebuch": gb_mod.protokoll(d.geraetebuch),
        "umfeld": {z["schluessel"]: z["wert"] for z in d.umfeld},
        "wetter": {**wetter_mod.protokoll(wetter, k.ausfall.get("wetter")),
                   **({"berichtsdatei": dateien["wetter"].name} if "wetter" in dateien else {})},
        "kp_index": {**kp_mod.protokoll(kp, kp_fehler), **({"berichtsdatei": dateien["kp"].name} if "kp" in dateien else {})},
        "gewitter": {**gewitter_mod.protokoll(gewitter, k.ausfall.get("gewitter")),
                     **({"berichtsdatei": dateien["gewitter"].name} if "gewitter" in dateien else {})},
        "geraetedaten": geraet_mod.protokoll(a.geraetedaten),
        "abgeschaltet": an.abgeschaltet, "nicht_geprueft": an.nicht_geprueft,
        "verworfen": {kat: {"anzahl": len(liste), "aenderungen": liste} for kat, liste in an.verworfen.items()},
        "eingriffe_zeitgleich": an.zeitbezug,
        "eingriffe_umkehrtest": [{"eingriff": r.a.buchstabe, "gegenvorgang": r.b.buchstabe, "belegt": r.belegt,
                                  **({"grund": r.grund} if r.grund else {"bloecke": r.bloecke, "andere_tage": r.andere_tage})}
                                 for r in an.umkehrtest],
        "ki": ki.protokoll,
        "konfiguration": ohne_geheimnisse(cfg),
        "frequenzliste": frequenzliste.herkunft(cfg),
        "kennzahlen": dataclasses.asdict(kz),
        "funkbetrieb": [{**dataclasses.asdict(x), "von": x.von.isoformat(), "bis": x.bis.isoformat()} for x in d.funkbetrieb],
        "merkmale": [{"nr": f.nr, "kategorie": f.kategorie, "typ": f.typ, "schwere": f.schwere, "text": f.text,
                      "zeitbereiche": [[x.isoformat(), y.isoformat()] for x, y in f.spans],
                      "helfer": f.helfer, "helfer_version": f.helfer_version, "kennzahlen": f.alle_kennzahlen(),
                      "stoerbild": zu_sb.get(f.nr), "im_bericht": f.nr in im_bericht} for f in merkmale],
        "stoerbilder": {"verfahren": f"stoerbilder {sb_mod.VERSION}", **sb_cfg,
                        "liste": [{"kennung": x.kennung, **x.kennzahlen,
                                   "zeitbereiche": [[a.isoformat(), b.isoformat()] for a, b in x.spans]} for x in stoerbilder]},
    }
    dateien["protokoll"] = a.ausgabe / kontext["dateien"]["protokoll"]
    dateien["protokoll"].write_text(json.dumps(protokoll, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    dateien["pruefsummen"] = a.ausgabe / kontext["dateien"]["pruefsummen"]
    dateien["pruefsummen"].write_text("".join(f"{sha256(str(p))}  {p.name}\n" for s, p in dateien.items() if s != "pruefsummen"),
                                      encoding="utf-8")
    return Ergebnis(bericht_id, a.version, dateien, merkmale, kz)


def kp_holen(a: Auftrag, tage: list[dt.date], fortschritt=lambda text: None):
    """Kp-Index für den Zeitraum: aus --kp-file oder vom GFZ; (KpIndex oder None, Grund des Ausfalls oder None)."""
    try:
        if a.kp_datei:
            return kp_mod.lade_datei(a.kp_datei, tage[0], tage[-1]), None
        if not kp_mod.parameter(a.cfg)["enabled"]:
            return None, "Abruf des Kp-Index in der Konfiguration abgeschaltet (kp_index.enabled)"
        fortschritt("Rufe Kp-Index ab (GFZ Potsdam) …")
        return kp_mod.abrufen(tage[0], tage[-1], a.cfg, __version__), None
    except (kp_mod.KpFehler, OSError) as e:
        fortschritt(f"Kp-Index nicht verfügbar: {e}")
        return None, str(e)


def _gewitter_angaben(g: gewitter_mod.Gewitter, tage: list[dt.date]) -> dict:
    """Thunderstorms for the template: hours and nearest airport reporting one, in the whole period and per day, the time ranges
    with the distance of that airport, and where the data come from."""
    zeiten = zeitbereiche([t for t, flughafen in g.stunden.items() if flughafen], gewitter_mod.STUNDE, 0)
    stunden, flughafen = g.im_zeitraum(*tagesbereiche(tage)[0])
    return {"stunden": stunden, "flughafen": flughafen,
            "stunden_je_tag": {t: g.im_zeitraum(*tagesbereiche([t])[0])[0] for t in tage},
            "zeiten": [(z, g.im_zeitraum(*z)[1]["abstand_km"]) for z in zeiten],
            "geprueft_h": len(g.stunden), "ungeprueft_h": 24 * len(tage) - len(g.stunden),
            "flughaefen": g.flughaefen, "umkreis_km": g.umkreis_km,
            "abruf": g.abruf, "quelle": gewitter_mod.QUELLE, "lizenz": gewitter_mod.LIZENZ}


def _ki_abgeschaltet(an: Analyse) -> dict:
    """Checks that did not run, for the language model; empty if all of them did."""
    helfer, aus = alle_helfer(), an.abgeschaltet
    titel = sorted(an.katalog[s].titel for n in aus["helfer"] for s in helfer[n].kategorien if s in an.katalog)
    return {**({"pruefungen": titel} if titel else {}), **({"stoerbilder": True} if aus["stoerbilder"] else {})}


def _ki_interpretation(a: Auftrag, d, an: Analyse, merkmal_zeilen, stoerbild_zeilen, eingriff_zeilen, tage, zeitraum,
                       ist_default, stoerbilder_abschnitt, fortschritt, kp=None) -> ki_mod.Interpretation:
    """Kernaussagen und Interpretation vom Sprachmodell (nur Kennzahlen, Störbilder und Merkmale des Berichts); bei Ausfall
    ohne KI-Texte. Eine Prüfung, deren Merkmale nur im Protokoll stehen, gilt nicht als ohne Befund."""
    if not a.ki:
        return ki_mod.Interpretation(False, "ohne KI-Interpretation erzeugt (--no-ai)",
                                     protokoll={"verfuegbar": False, "grund": "ohne KI-Interpretation erzeugt (--no-ai)"})
    cfg = a.cfg
    if not ki_mod.aktiv(cfg):
        return ki_mod.interpretiere({}, cfg, {})
    conn = None
    try:
        conn = oeffne_lesend(WURZEL / cfg["knowledge"]["database"]) if cfg.get("knowledge", {}).get("database") else None
        wissen = ki_eintraege(an.katalog, an.im_bericht, conn, d.station)
    except Exception as e:                                   # Historie ist eine Ergänzung, kein Grund zum Abbruch
        fortschritt(f"Historie der Wissensdatenbank nicht lesbar: {e}")
        wissen = ki_eintraege(an.katalog, an.im_bericht, None, d.station)
    finally:
        if conn is not None:
            conn.close()
    liste = ki_mod.abschnitte(stoerbilder_abschnitt)
    daten = ki_mod.eingabe(
        zeitraum=zeitraum, raster_min=d.raster_min, baender=[b.band for b in an.kz.baender], kz=an.kz, merkmale=merkmal_zeilen,
        stoerbilder=stoerbild_zeilen, eingriffe=eingriff_zeilen, standort_ist_default=ist_default,
        umfeld=d.umfeld, dcf_cfg=cfg["dcf77"], stoerbilder_cfg=sb_mod.parameter(cfg),
        kategorien_rural=KATEGORIEN_DB_UEBER_RURAL, wissen_eintraege=wissen,
        ohne_befund=ki_ohne_befund(an.katalog, an.merkmale, set(an.nicht_geprueft), an.abgeschaltet["helfer"]),
        abgeschaltet=_ki_abgeschaltet(an),
        nicht_geprueft=ki_nicht_geprueft(an.katalog, an.nicht_geprueft),
        abschnitte_liste=liste, kp_index=kp_mod.ki_eingabe(kp, tage[0], tage[-1]) if kp is not None else None)
    ki = ki_mod.interpretiere(daten, cfg, liste, fortschritt, a.ki_modell)
    if not ki.verfuegbar:
        fortschritt(f"KI-Interpretation nicht verfügbar: {ki.grund}")
    return ki


def _messungen_je_datei(d) -> dict[Path, int]:
    """Evaluated measurements per input file; they add up to Kennzahlen.messungen. A supplement (device database) counts only
    what the day file of the device lacks; measurements outside the deployment do not count."""
    from ..quellen.csv_dateien import zeiten_aus_tageszip
    out = {}
    for t, p in d.zips.items():
        geraet = set(zeiten_aus_tageszip(p, mit_ergaenzung=False))
        out[p] = len(geraet - d.ausserhalb)
        if t in d.ergaenzungen:
            out[d.ergaenzungen[t]] = len(set(zeiten_aus_tageszip(p)) - geraet - d.ausserhalb)
    return out


def koordinaten_text(st: dict) -> str:
    """„49,9° N, 11,6° O“; gerundete Einsatzkoordinaten mit 1, Ersatzstandort mit 2 Nachkommastellen."""
    n = 1 if st.get("gerundet_grad") else 2
    return f"{z(abs(st['lat']), n)}° {'N' if st['lat'] >= 0 else 'S'}, {z(abs(st['lon']), n)}° {'O' if st['lon'] >= 0 else 'W'}"


def einsatz_zeit(t: dt.datetime) -> str:
    """Beginn oder Ende eines Einsatzes: nur das Datum, wenn die App ein reines Datum gespeichert hat (00:00:00 bzw.
    23:59:59 UTC, G.3), sonst mit Uhrzeit."""
    return f"{t:%d.%m.%Y}" if t.time() in (dt.time(), dt.time(23, 59, 59)) else f"{t:%d.%m.%Y %H:%M} UTC"


def standard_geraetebuch(ordner: Path) -> Path | None:
    """Export der App (enams-logbook_*.json oder enams-full_*.json) im Ordner der Tagesdateien, der neueste zuerst."""
    from ..quellen.geraetebuch import finde_geraetebuch
    return finde_geraetebuch(ordner)


def standard_ausgabe() -> Path:
    return Path(os.environ.get("ENAMS_BERICHTE", WURZEL / "berichte"))
