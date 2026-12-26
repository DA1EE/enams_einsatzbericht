"""Einsatzbericht von der Kommandozeile erzeugen.

  python -m enams.bericht --day-zips <Ordner> --from 2026-11-23 --to 2026-11-29
  python -m enams.bericht --day-zips <Ordner> --from 2026-11-23 --to 2026-11-29 --bands "80 m" "40 m" --raw-data   (mit Rohdaten-ZIP)
  python -m enams.bericht --day-zips <Ordner> --report-id 019aeb2c-... -m "Bänder 40 m und 20 m ergänzt"   (neue Version)
  python -m enams.bericht --day-zips <Ordner> --deployment Kassel           (ganzer Einsatz laut Gerätebuch)
  python -m enams.bericht --day-zips <Ordner> --weeks                       (laufende Woche, Montag bis heute)
  python -m enams.bericht --day-zips <Ordner> --weeks 2                     (laufende und vorige Woche)
  python -m enams.bericht --day-zips <Ordner> --weeks --model qwen4         (KI-Interpretation mit einem anderen Modell)
  python -m enams.bericht --models                                          (konfigurierte Sprachmodelle auflisten)
  python -m enams.bericht --day-zips <Ordner> --weeks --image-format png    (alle Diagramme als PNG)
  python -m enams.bericht --day-zips <Ordner> --weeks --output-format both  (Bericht und Anhang als PDF und als HTML)

Zeitraum: --from/--to oder --weeks; mit --deployment ohne Zeitraum der ganze Einsatz (laufend: bis heute), mit Zeitraum
dessen Tage im Einsatz. --deployment nimmt Nummer, Standort (oder eindeutigen Teil davon) oder „latest“; --deployments
listet die Einsätze im Gerätebuch. Alle Tage in UTC.

Neue Version eines Berichts (Änderungshistorie wie bei git commit): --report-id genügt. Die Vorgängerversion wird über
ihr Protokoll im Ausgabeordner gefunden (oder --predecessor); Version, Zeitraum und Bänder werden von ihr übernommen,
wenn sie nicht angegeben sind. Die Beschreibung der Änderung kommt aus -m (mehrfach = Absätze), -F oder dem Formular
(aenderungsnotiz); fehlt sie, öffnet sich vor dem Erzeugen ein Texteditor (ENAMS_EDITOR, VISUAL, EDITOR, sonst nano).

Ohne --day-zips gilt ENAMS_TESTDATEN. Mit --from-database holt der Bericht fehlende Tage vorher aus der
Gerätedatenbank (Zugangsdaten in config.local.json) und schreibt sie als Tages-ZIPs in diesen Ordner; außerdem liest
er Kalibrierdatum, Gerätesoftware und Umweltdaten für den Bericht (nicht in den Tages-ZIPs enthalten).
Ausgabe nach --output, Default berichte/ (oder ENAMS_BERICHTE).
Gerätebuch ist der Export der App „Eingriffsprotokoll und Gerätebuch“ (enams-logbook/1 oder Gesamtexport
enams-full/1, JSON). Fehlt --equipment-log, gilt der neueste enams-logbook_*.json bzw. enams-full_*.json im Ordner der
Tagesdateien. Umfasst der Zeitraum mehrere Einsätze, entsteht je Einsatz ein eigener Bericht mit Standort und Umfeld
aus dem Gerätebuch; ein Tag mit Wechsel des Einsatzes gehört zu beiden Berichten. Jeder Bericht wertet nur die Messungen
von Beginn bis Ende seines Einsatzes aus. Tage ohne Einsatz werden nicht ausgewertet (Hinweis in der Ausgabe). Ohne
Gerätebuch entsteht ein Bericht mit Ersatzstandort.
"""
from __future__ import annotations
import argparse, datetime as dt, os, sys, time, uuid
from pathlib import Path
from ..konfig import lade, LOKAL_PFAD, DEFAULT_PFAD, WURZEL
from .erzeugen import Auftrag, erzeuge, lade_formular, standard_ausgabe, standard_geraetebuch
from .daten import tage_im_zeitraum, wochen_zeitraum
from . import historie as hist


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.bericht", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day-zips", dest="tageszips", metavar="DIR", type=Path, default=os.environ.get("ENAMS_TESTDATEN"),
                    help="Ordner mit Tages-ZIPs <Station>_<Datum>.zip (Default: ENAMS_TESTDATEN)")
    ap.add_argument("--from", dest="von", metavar="DATE", type=dt.date.fromisoformat, help="erster Tag (UTC), JJJJ-MM-TT (neue Version: wie Vorgängerin)")
    ap.add_argument("--to", dest="bis", metavar="DATE", type=dt.date.fromisoformat, help="letzter Tag (UTC), JJJJ-MM-TT (neue Version: wie Vorgängerin)")
    ap.add_argument("--weeks", dest="wochen", type=int, nargs="?", const=1, metavar="N",
                    help="statt --from/--to: laufende Kalenderwoche (ohne N) bzw. die letzten N Wochen, Montag bis heute (UTC)")
    ap.add_argument("--deployment", dest="einsatz", metavar="DEPLOYMENT",
                    help="Bericht für einen Einsatz aus dem Gerätebuch: Nummer, Standort oder „latest“; "
                         "Zeitraum aus dem Gerätebuch, sofern nicht angegeben")
    ap.add_argument("--deployments", dest="einsaetze", action="store_true", help="Einsätze im Gerätebuch mit Nummer auflisten und beenden")
    ap.add_argument("--station", type=int, help="nur nötig, wenn der Ordner Tagesdateien mehrerer Stationen enthält")
    ap.add_argument("--from-database", dest="aus_datenbank", action="store_true",
                    help="vorher fehlende Tage aus der Gerätedatenbank in den Ordner der Tages-ZIPs holen (wie python -m enams.abruf) "
                         "und Kalibrierdatum, Gerätesoftware und Umweltdaten lesen")
    ap.add_argument("--bands", dest="baender", nargs="+", metavar="BAND", help='Bänder, z. B. "80 m" "40 m" (Default: report.bands)')
    ap.add_argument("--output", dest="ausgabe", metavar="DIR", type=Path, default=standard_ausgabe(), help="Ausgabeordner (Default: %(default)s)")
    ap.add_argument("--equipment-log", dest="geraetebuch", metavar="FILE", type=Path, help="Gerätebuch: Export der App (enams-logbook/1 oder enams-full/1, .json); "
                         "Default: der neueste im Ordner der Tagesdateien")
    ap.add_argument("--intervention-log", dest="protokoll", metavar="FILE", type=Path, help="Eingriffsprotokoll (SQLite), Default aus der Konfiguration")
    ap.add_argument("--interventions", dest="eingriffe", metavar="FILE", type=Path,
                    help="vor dem Bericht die Eingriffe aus diesem Export der App (enams-interventions/1 oder enams-full/1, "
                         ".json) ins Eingriffsprotokoll übernehmen, wie python -m enams.protokoll import")
    ap.add_argument("--form", dest="formular", metavar="FILE", type=Path, help="Formularangaben als YAML (Vorlage: vorlagen/bericht_formular.yaml)")
    ap.add_argument("--report-id", dest="bericht_id", metavar="ID", type=uuid.UUID, help="bestehende Bericht-ID für eine neue Version")
    ap.add_argument("--version", type=int, help="Versionsnummer (Default: 1, mit --report-id die nächste freie)")
    ap.add_argument("-m", "--message", dest="nachricht", action="append", metavar="TEXT",
                    help="Beschreibung der Änderung für die Änderungshistorie; mehrfach = Absätze (wie git commit -m)")
    ap.add_argument("-F", "--message-file", dest="nachricht_datei", type=Path, metavar="FILE", help="Beschreibung der Änderung aus einer Textdatei")
    ap.add_argument("--predecessor", dest="vorgaenger", type=Path, metavar="LOG",
                    help="Protokoll (JSON) der Vorgängerversion, falls nicht im Ausgabeordner")
    z = ap.add_mutually_exclusive_group()
    z.add_argument("--raw-data", dest="rohdaten", action="store_true", default=None, help="Rohdaten-ZIP anlegen (Default: report.raw_data_zip_manual, aus)")
    z.add_argument("--no-raw-data", dest="rohdaten", action="store_false", help="kein Rohdaten-ZIP, auch wenn report.raw_data_zip_manual es vorsieht")
    f = ap.add_mutually_exclusive_group()
    f.add_argument("--output-format", dest="ausgabeformat", choices=("pdf", "html", "both"), default="pdf",
                   help="Dateiformat von Bericht und Anhang: pdf, html oder both (beide); Default: %(default)s")
    f.add_argument("--html-only", dest="ausgabeformat", action="store_const", const="html", help="wie --output-format html")
    ap.add_argument("--image-format", dest="bildformat", choices=("webp", "png"), default="webp",
                    help="Format der Diagramme im Bericht: webp (verlustfrei als WebP, im PDF die Wochen-Spektren als "
                         "Vektorgrafik SVG; kleiner) oder png (alle als PNG wie bis Version 0.13.0); Default: %(default)s")
    ap.add_argument("--no-ai", dest="ohne_ki", action="store_true",
                    help="keine KI-Interpretation anfordern (Bericht mit dem Hinweis „Interpretation nicht verfügbar“)")
    ap.add_argument("--model", dest="modell", metavar="NAME",
                    help="Sprachmodell für die KI-Interpretation: Name aus language_model.models (Default: language_model.default)")
    ap.add_argument("--models", dest="modelle", action="store_true", help="konfigurierte Sprachmodelle auflisten und beenden")
    ap.add_argument("--weather-file", dest="wetter_datei", metavar="FILE", type=Path, help="gespeicherte Wetterdaten statt neuem Abruf: Rohdaten-ZIP eines früheren "
                                                       "Berichts oder dessen wetter/*.json (für eine neue Version mit gleichen Daten)")
    ap.add_argument("--kp-file", dest="kp_datei", metavar="FILE", type=Path, help="gespeicherter Kp-Index statt neuem Abruf beim GFZ: "
                                                       "…_Kp-gfz.json oder Rohdaten-ZIP eines früheren Berichts (für eine neue Version mit gleichen Daten)")
    ap.add_argument("--thunderstorm-file", dest="gewitter_datei", metavar="FILE", type=Path,
                    help="gespeicherte Flughafen-Meldungen zu Gewittern statt neuem Abruf: …_Gewitter-iem.json oder Rohdaten-ZIP "
                         "eines früheren Berichts (für eine neue Version mit gleichen Daten)")
    a = ap.parse_args(argv)

    if a.modelle or a.modell:
        from . import ki as ki_mod
        cfg_ki = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
        if a.modelle:
            print(ki_mod.modell_liste(cfg_ki))
            return 0
        try:
            ki_mod.parameter(cfg_ki, a.modell)
        except ki_mod.KIFehler as e:
            print(f"Fehler: {e}", file=sys.stderr)
            return 2

    if not a.tageszips or not (Path(a.tageszips).is_dir() or a.aus_datenbank):
        print("Bitte --day-zips mit einem vorhandenen Ordner angeben (oder ENAMS_TESTDATEN setzen).", file=sys.stderr)
        return 2
    if a.wochen is not None and (a.von or a.bis):
        print("--weeks und --from/--to schließen sich aus.", file=sys.stderr)
        return 2
    tageszips = Path(a.tageszips)
    geraetebuch = a.geraetebuch or standard_geraetebuch(tageszips)
    heute = _heute()
    try:
        buch = _lese_geraetebuch(geraetebuch)
    except (ValueError, OSError) as fehler:
        print(f"Fehler im Gerätebuch: {fehler}", file=sys.stderr)
        return 1
    if buch is not None and not a.geraetebuch:
        print(f"Gerätebuch: {geraetebuch}", file=sys.stderr)
    if a.einsaetze or a.einsatz:
        from ..quellen.geraetebuch import einsatz_liste, einsatz_tage, waehle_einsatz
        if buch is None:
            print(f"Fehler: Kein Gerätebuch gefunden ({geraetebuch or f'kein enams-logbook_*.json oder enams-full_*.json in {tageszips}'}); "
                  "bitte --equipment-log angeben.", file=sys.stderr)
            return 1
        if a.einsaetze:
            print(f"Einsätze im Gerätebuch {geraetebuch} (Nummer, Zeitraum, Standort):\n{einsatz_liste(buch, heute)}")
            return 0
    if a.version is not None and (a.version < 1 or (a.version > 1 and a.bericht_id is None)):
        print("Eine Version > 1 braucht die Bericht-ID der ersten Version (--report-id).", file=sys.stderr)
        return 2
    formular = lade_formular(a.formular)
    try:
        version, historie, vorgaenger = _vorgaenger(a)
        gewaehlt = waehle_einsatz(buch, a.einsatz, heute) if a.einsatz else None
        if a.wochen is not None:
            von, bis = wochen_zeitraum(a.wochen, heute)
        elif gewaehlt:
            von, bis = (x or y for x, y in zip((a.von, a.bis), einsatz_tage(gewaehlt, heute)))
        else:
            von, bis = a.von or _tag(vorgaenger, 0), a.bis or _tag(vorgaenger, 1)
        if not von or not bis:
            print("Bitte --from und --to, --weeks oder --deployment angeben "
                  "(bei einer neuen Version übernommen von der Vorgängerin).", file=sys.stderr)
            return 2
        if gewaehlt:
            e_von, e_bis = einsatz_tage(gewaehlt, heute)
            if e_von > heute:
                raise ValueError(f"Der Einsatz {gewaehlt.get('standort') or '?'} beginnt erst am {e_von:%d.%m.%Y}")
            if bis < e_von or von > e_bis:
                raise ValueError(f"Der Zeitraum {von:%d.%m.%Y} bis {bis:%d.%m.%Y} liegt außerhalb des Einsatzes "
                                 f"{gewaehlt.get('standort') or '?'} ({e_von:%d.%m.%Y} bis {e_bis:%d.%m.%Y})")
            von, bis = max(von, e_von), min(bis, e_bis)
            print(f"Einsatz {gewaehlt.get('standort') or '?'}: Bericht für {von:%d.%m.%Y} bis {bis:%d.%m.%Y}")
        elif a.wochen is not None:
            print(f"Zeitraum {von:%d.%m.%Y} bis {bis:%d.%m.%Y} (KW {von.isocalendar().week}"
                  + (f"–{bis.isocalendar().week}" if a.wochen > 1 else "") + ")")
        _zeitraum_des_exports(buch, von, bis)
        if vorgaenger and [von.isoformat(), bis.isoformat()] != vorgaenger.get("zeitraum"):
            print(f"Hinweis: Zeitraum {von} bis {bis} weicht von Version {version - 1} ab "
                  f"({' bis '.join(vorgaenger.get('zeitraum') or [])}).", file=sys.stderr)
        aenderung = _nachricht(a, formular, a.bericht_id, version, historie)
    except (ValueError, OSError) as fehler:              # HistorieFehler, kaputtes Protokoll, Datei fehlt
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    abschnitte = _abschnitte(buch, tage_im_zeitraum(von, bis))
    if gewaehlt:                                         # nur dieser Einsatz, nicht der andere am Tag eines Wechsels
        abschnitte = [x for x in abschnitte if x["einsatz"] is gewaehlt]
    mit_einsatz = [x for x in abschnitte if x["einsatz"] is not None or buch is None]
    if not mit_einsatz:
        print(f"Fehler: Kein Einsatz im Gerätebuch für {von} bis {bis} – Einsatz im Gerätebuch eintragen.", file=sys.stderr)
        return 1
    if a.bericht_id and len(mit_einsatz) > 1:
        print("Fehler: Der Zeitraum umfasst mehrere Einsätze; eine neue Version gilt für genau einen Bericht. "
              "Bitte den Einsatz mit --deployment und den Zeitraum mit --from/--to angeben.", file=sys.stderr)
        return 1

    station = a.station
    if a.aus_datenbank:
        from ..abruf import abgleichen, AbrufFehler
        tage_db = sorted({t for x in mit_einsatz for t in x["tage"]})
        print(f"Abgleich mit der Gerätedatenbank {tage_db[0]} bis {tage_db[-1]} …")
        try:
            station = abgleichen(cfg, tageszips, tage_db, station)
        except AbrufFehler as e:
            print(f"Fehler: {e}", file=sys.stderr)
            return 1
    protokoll = a.protokoll or WURZEL / cfg["intervention_log"]["database"]
    if a.eingriffe:
        if (fehler := _importiere_eingriffe(a.eingriffe, protokoll, station)):
            print(f"Fehler beim Import der Eingriffe: {fehler}", file=sys.stderr)
            return 1
    baender = a.baender or (vorgaenger or {}).get("baender")
    if len(abschnitte) > 1:
        print(f"Zeitraum {von} bis {bis} nach dem Gerätebuch:")
        for x in abschnitte:
            print(f"  {_tage_text(x['tage'])}: " + (f"Einsatz {x['einsatz'].get('standort') or '?'} – eigener Bericht" if x["einsatz"]
                                                     else "kein Einsatz im Gerätebuch – nicht ausgewertet"))
    for tag in sorted({t for x in mit_einsatz for t in x["teiltage"]}):
        print(f"Hinweis: {_teiltag_text(tag, [x['einsatz'] for x in mit_einsatz if tag in x['teiltage']])}", file=sys.stderr)
    rc = 0
    for x in mit_einsatz:
        probe = None                                             # Zeitversatz und Kalibrier-Gegenprobe (nur mit Datenbank)
        geraet = None                                            # None = ohne Gerätedatenbank (Bericht nennt den Grund)
        if a.aus_datenbank:
            from ..abruf import geraetedaten, gegenprobe, AbrufFehler
            from ..geraetedaten import fehlt, NICHT_ERREICHBAR
            try:
                geraet = geraetedaten(cfg, station, x["tage"][0], x["tage"][-1], x["einsatz"])
            except AbrufFehler as e:
                print(f"Hinweis: Gerätedaten (Kalibrierdatum, Software, Umweltdaten) nicht abgerufen: {e}", file=sys.stderr)
                geraet = fehlt(NICHT_ERREICHBAR)
            try:
                probe = gegenprobe(cfg, station, x["tage"][0], x["tage"][-1], tageszips, x["einsatz"])
            except AbrufFehler as e:
                print(f"Hinweis: Zeitversatz und Kalibrierung nicht gegen die Gerätedatenbank geprüft: {e}", file=sys.stderr)
        auftrag = Auftrag(tageszips=tageszips, von=x["tage"][0], bis=x["tage"][-1], ausgabe=a.ausgabe, cfg=cfg, baender=baender,
                          station=station, geraetebuch=geraetebuch, protokoll=protokoll, einsatz=x["einsatz"],
                          formular=formular, bericht_id=a.bericht_id, version=version,
                          rohdaten_zip=a.rohdaten, pdf=a.ausgabeformat != "html", html=a.ausgabeformat != "pdf",
                          wetter_datei=a.wetter_datei, kp_datei=a.kp_datei, gewitter_datei=a.gewitter_datei,
                          ki=not a.ohne_ki, ki_modell=a.modell, bildformat=a.bildformat,
                          historie=historie, aenderung=aenderung, geraetedaten=geraet, gegenprobe=probe)
        start = time.time()
        try:
            e = erzeuge(auftrag, fortschritt=lambda t: print(t, file=sys.stderr, flush=True))
        except (FileNotFoundError, ValueError) as fehler:
            print(f"Fehler ({_tage_text(x['tage'])}): {fehler}", file=sys.stderr)
            rc = 1
            continue
        s = e.kennzahlen.merkmale_je_schwere
        print(f"Bericht {e.bericht_id} v{e.version} ({_tage_text(x['tage'])}): {len(e.merkmale)} Merkmale ({s['fehler']} Fehler, "
              f"{s['warnung']} Warnungen, {s['info']} Hinweise), Datenabdeckung {e.kennzahlen.abdeckung * 100:.1f} %, "
              f"{time.time() - start:.0f} s")
        for art, pfad in e.dateien.items():
            print(f"  {art:<12} {pfad}")
    return rc


def _importiere_eingriffe(datei: Path, protokoll: Path, station: int | None) -> str | None:
    """Import the interventions of an app export into the intervention log (as python -m enams.protokoll import).
    Returns an error text, or None on success; nothing is written if format, schema or station do not fit."""
    from .. import protokoll as protokoll_mod
    if datei.suffix.lower() != ".json":
        return f"{datei.name}: erwartet wird ein Export der App (.json)"
    if not datei.is_file():
        return f"Datei nicht gefunden: {datei}"
    import sqlite3
    try:
        conn = protokoll_mod.oeffne(protokoll)
    except (sqlite3.Error, OSError) as fehler:
        return f"Eingriffsprotokoll {protokoll} nicht beschreibbar: {fehler}"
    try:
        z = protokoll_mod.importiere_json(conn, datei, station)
    except (ValueError, OSError, sqlite3.Error) as fehler:
        return str(fehler)
    finally:
        conn.close()
    print(f"Eingriffe aus {datei.name} übernommen: " + ", ".join(f"{k} {v}" for k, v in z.items() if v or k == "neu"))
    return None


def _heute() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def _lese_geraetebuch(geraetebuch: Path | None) -> dict | None:
    if not geraetebuch or not Path(geraetebuch).exists():
        return None
    from ..quellen.geraetebuch import lese_geraetebuch
    return lese_geraetebuch(str(geraetebuch))


def _zeitraum_des_exports(buch: dict | None, von: dt.date, bis: dt.date) -> None:
    """Warnung, wenn der Export des Gerätebuchs auf einen Zeitraum beschränkt ist, der den Bericht nicht abdeckt
    (G.13 Nr. 5): Einsätze und Werte außerhalb fehlen dann."""
    zeitraum = ((buch or {}).get("quelle") or {}).get("zeitraum")
    if not zeitraum:
        return
    anfang = dt.datetime.combine(von, dt.time(), dt.timezone.utc)
    ende = dt.datetime.combine(bis, dt.time(23, 59, 59), dt.timezone.utc)
    if zeitraum[0] > anfang or zeitraum[1] < ende:
        print(f"Warnung: Das Gerätebuch ({buch['quelle']['datei']}) umfasst nur {zeitraum[0]:%d.%m.%Y %H:%M} bis "
              f"{zeitraum[1]:%d.%m.%Y %H:%M} UTC, der Bericht {von:%d.%m.%Y} bis {bis:%d.%m.%Y}; Einsätze und Werte "
              "außerhalb fehlen. Gerätebuch ohne Zeitraum exportieren.", file=sys.stderr)


def _abschnitte(buch: dict | None, tage: list[dt.date]) -> list[dict]:
    """Zeitraum nach den Einsätzen im Gerätebuch aufteilen; ohne Gerätebuch ein Abschnitt ohne Einsatz (Ersatzstandort)."""
    if buch is None:
        return [{"einsatz": None, "tage": tage, "teiltage": []}]
    from ..quellen.geraetebuch import einsatz_abschnitte
    return einsatz_abschnitte(buch, tage)


def _teiltag_text(tag: dt.date, einsaetze: list[dict]) -> str:
    """Hint for a day that a deployment covers only in part: which measurements of the day its report contains. Deployments
    never overlap (geraetebuch), so on the day of a change each of them has a begin or an end with a time."""
    from ..quellen.geraetebuch import einsatz_grenzen
    anfang = dt.datetime.combine(tag, dt.time(), dt.timezone.utc)
    zeiten = []
    for e in einsaetze:
        beginn, ende = einsatz_grenzen(e, anfang, anfang + dt.timedelta(days=1))
        teile = ([f"ab {beginn:%H:%M}"] if beginn else []) + ([f"bis {ende:%H:%M}"] if ende else [])
        zeiten.append((e.get("standort") or "?", " ".join(teile) + " UTC"))
    if len(zeiten) > 1:
        return (f"Der {tag:%d.%m.%Y} gehört zu den Berichten {' und '.join(ort for ort, _ in zeiten)} (Wechsel des Einsatzes); "
                f"ausgewertet wird {', '.join(f'{ort} {zeit}' for ort, zeit in zeiten)}.")
    ort, zeit = zeiten[0]
    return (f"Am {tag:%d.%m.%Y} deckt der Einsatz {ort} nur einen Teil des Tages ab (Auf- oder Abbau); "
            f"der Bericht enthält nur Messungen {zeit}.")


def _tage_text(tage: list[dt.date]) -> str:
    return f"{tage[0]:%d.%m.%Y}" if len(tage) == 1 else f"{tage[0]:%d.%m.}–{tage[-1]:%d.%m.%Y}"


def _tag(protokoll: dict | None, i: int) -> dt.date | None:
    return dt.date.fromisoformat(protokoll["zeitraum"][i]) if protokoll and protokoll.get("zeitraum") else None


def _vorgaenger(a) -> tuple[int, list[dict], dict | None]:
    """(Version dieser Erzeugung, Historie der Vorgängerin, Protokoll der Vorgängerin) – wie git: Version n baut auf n − 1."""
    if a.bericht_id is None:
        if a.vorgaenger:
            raise hist.HistorieFehler("--predecessor nur zusammen mit --report-id")
        return 1, [], None
    vorhanden = hist.versionen(a.ausgabe, a.bericht_id)
    version = a.version or (max(vorhanden) + 1 if vorhanden else (None if not a.vorgaenger else
                                                                   hist.lade_vorgaenger(a.vorgaenger, a.bericht_id)["version"] + 1))
    if version is None:
        raise hist.HistorieFehler(f"Keine Version von Bericht {a.bericht_id} in {a.ausgabe} gefunden; "
                                  "bitte --predecessor <Protokoll.json> oder --output angeben")
    if version in vorhanden:
        raise hist.HistorieFehler(f"Version {version} von Bericht {a.bericht_id} gibt es bereits ({vorhanden[version][0].name}); "
                                  f"nächste freie Version: {max(vorhanden) + 1}")
    if version == 1:
        return 1, [], None
    if a.vorgaenger:
        vorgaenger = hist.lade_vorgaenger(a.vorgaenger, a.bericht_id)
    elif version - 1 in vorhanden:
        vorgaenger = vorhanden[version - 1][1]
    else:
        raise hist.HistorieFehler(f"Version {version - 1} von Bericht {a.bericht_id} nicht in {a.ausgabe} gefunden; "
                                  "bitte --predecessor <Protokoll.json> angeben")
    if int(vorgaenger["version"]) != version - 1:
        raise hist.HistorieFehler(f"Vorgängerin ist Version {vorgaenger['version']}, erwartet {version - 1}")
    return version, hist.aus_protokoll(vorgaenger), vorgaenger


def _nachricht(a, formular: dict, bericht_id, version: int, historie: list[dict]) -> str | None:
    """Beschreibung der Änderung: -m, -F, Formular; bei Version > 1 sonst Texteditor (vor dem Erzeugen)."""
    text = None
    if a.nachricht:
        text = hist.bereinige("\n\n".join(a.nachricht))
    elif a.nachricht_datei:
        text = hist.bereinige(Path(a.nachricht_datei).read_text(encoding="utf-8"))
    if text is not None:
        if not text and version > 1:
            raise hist.HistorieFehler("Abbruch: leere Beschreibung der Änderung, Bericht nicht erzeugt")
        return text or None
    if formular.get("aenderungsnotiz") or version == 1:
        return None                                              # Formular bzw. „Ersterstellung“ (erzeugen.py)
    befehl = hist.editor_befehl()
    if befehl is None:
        raise hist.HistorieFehler("Kein Texteditor gefunden; bitte -m \"Beschreibung\" angeben oder ENAMS_EDITOR setzen")
    if not any(os.environ.get(v) for v in ("ENAMS_EDITOR", "VISUAL", "EDITOR")) and not sys.stdin.isatty():
        raise hist.HistorieFehler("Beschreibung der Änderung fehlt und kein Terminal für den Editor; bitte -m angeben")
    print(f"Beschreibung der Änderung für Version {version} im Editor eingeben ({' '.join(befehl)}) …", file=sys.stderr)
    text = hist.per_editor(hist.editor_vorlage(bericht_id, version, historie), befehl)
    if not text:
        raise hist.HistorieFehler("Abbruch: leere Beschreibung der Änderung, Bericht nicht erzeugt")
    return text


if __name__ == "__main__":
    sys.exit(main())
