"""Tages-ZIPs aus der Gerätedatenbank holen (lokaler Modus, Architektur 4a).

  python -m enams.abruf                                   # die letzten 7 Tage bis heute (UTC)
  python -m enams.abruf --from 2026-11-23 --to 2026-11-29
  python -m enams.abruf --from 2026-11-30 --to 2026-11-30 --refresh   # selbst erzeugte Datei neu holen

Zugangsdaten stehen in config.local.json (database.access) oder in ENAMS_DB_HOST, ENAMS_DB_USER, ENAMS_DB_PASSWORD.
Ziel ist der Ordner der Tages-ZIPs (--target, Default ENAMS_TESTDATEN). Tagesdateien des Geräts werden nie überschrieben;
fehlen ihnen Messzeiten (der Export des Geräts endet um 22:50), kommen die Messungen aus der Datenbank in
<Station>_<Datum>_ergaenzung.zip daneben. Selbst erzeugte Dateien gelten als vollständig, wenn sie nach Tagesende + database.trailing_min geholt wurden. Der Bericht
ruft denselben Abgleich mit der Option --from-database auf.
"""
from __future__ import annotations
import argparse, datetime as dt, os, sys
from pathlib import Path
from . import __version__
from .konfig import lade, LOKAL_PFAD, DEFAULT_PFAD
from .quellen import datenbank as db
from .quellen.csv_dateien import zeiten_aus_tageszip
from .quellen.geraetebuch import einsatz_grenzen
from .quellen.tagesdateien import abgleich, herkunft

UTC = dt.timezone.utc
STATUS = {"geraet": "Tagesdatei des Geräts, bleibt unverändert",
          "ergaenzt": "Tagesdatei des Geräts bleibt unverändert, fehlende Messungen aus der Datenbank ergänzt", "aktuell": "vorhanden und vollständig",
          "geschrieben": "neu geholt", "aktualisiert": "neu geholt (vorher unvollständig)", "leer": "keine Messungen in der Datenbank"}


class AbrufFehler(RuntimeError):
    pass


def abgleichen(cfg: dict, ordner: Path, tage: list[dt.date], station: int | None = None, neu: bool = False,
               ausgabe=print) -> int:
    """Tage aus der Datenbank in den Ordner holen; liefert die Station. Fehler als AbrufFehler (ohne Zugangsdaten); die
    bis dahin geholten Tage bleiben im Ordner."""
    conn = _verbinde(cfg)
    try:
        c = cfg["database"]
        fehlend = db.pruefe_schema(conn, c["database"], c["table_measurements"], db.SPALTEN_MESSUNG)
        if fehlend:
            raise AbrufFehler(f"Tabelle {c['table_measurements']} ohne erwartete Spalten: {', '.join(fehlend)}")
        if station is None:
            vorhanden = db.stationen(conn, cfg)
            if len(vorhanden) != 1:
                raise AbrufFehler(f"Stationen in der Datenbank: {', '.join(map(str, vorhanden)) or 'keine'} – bitte --station angeben")
            station = vorhanden[0]

        def hole(tag: dt.date, von: dt.datetime | None = None, bis: dt.datetime | None = None) -> list[dict]:
            anfang = dt.datetime.combine(tag, dt.time(), UTC)
            von, bis = von or anfang, bis or anfang + dt.timedelta(days=1)
            ausgabe(f"  {tag}: lese Datenbank {von:%H:%M}–{bis:%H:%M} UTC …" if (von, bis) != (anfang, anfang + dt.timedelta(days=1))
                    else f"  {tag}: lese Datenbank …")
            return db.lese_messungen(conn, cfg, station, von, bis)

        ergebnis = abgleich(Path(ordner), tage, station, hole, dt.datetime.now(UTC), f"ENAMS-Auswertung {__version__}",
                            c["trailing_min"], neu)
    except AbrufFehler:
        raise
    except Exception as e:                                   # pymysql: Verbindung abgebrochen, Abfrage
        raise AbrufFehler(f"Abgleich abgebrochen: {e}. Fertig geholte Tage bleiben gespeichert, ein neuer Aufruf holt den Rest.") from None
    finally:
        conn.close()
    for e in ergebnis:
        n = f", {e['messungen']} Messungen" if e.get("messungen") else ""
        if e["status"] == "geraet" and e.get("ergaenzt"):
            n = f", Ergänzung mit {e['ergaenzt']} Messungen vorhanden"
        elif e["status"] == "geraet" and e.get("fehlend"):
            n = f", {e['fehlend']} Messzeiten fehlen auch in der Datenbank"
        ausgabe(f"  {e['tag']}: {STATUS[e['status']]}{n}")
    return station


def _verbinde(cfg: dict):
    try:
        return db.verbinde(cfg)
    except RuntimeError as e:
        raise AbrufFehler(str(e)) from None
    except Exception as e:                                   # pymysql: Netz, Anmeldung
        raise AbrufFehler(f"Datenbank nicht erreichbar: {e}") from None


def _zeitraum(von: dt.date, bis: dt.date, einsatz: dict | None) -> tuple[dt.datetime, dt.datetime]:
    """Days von..bis (inclusive) as UTC times [begin, end), limited to the deployment."""
    anfang, ende = dt.datetime.combine(von, dt.time(), UTC), dt.datetime.combine(bis + dt.timedelta(days=1), dt.time(), UTC)
    beginn, schluss = einsatz_grenzen(einsatz, anfang, ende)
    return beginn or anfang, schluss or ende


def geraetedaten(cfg: dict, station: int, von: dt.date, bis: dt.date, einsatz: dict | None = None) -> dict:
    """Kalibrierdatum, Gerätesoftware und Umweltdaten für die Tage von..bis (einschließlich) aus der Gerätedatenbank,
    begrenzt auf den Einsatz und zusammengefasst für den Bericht (enams.geraetedaten). Fehler als AbrufFehler."""
    from .geraetedaten import zusammenfassen
    conn = _verbinde(cfg)
    try:
        c = cfg["database"]
        fehlend = db.pruefe_schema(conn, c["database"], c["table_measurements"], db.SPALTEN_GERAET)
        if fehlend:
            raise AbrufFehler(f"Tabelle {c['table_measurements']} ohne erwartete Spalten: {', '.join(fehlend)}")
        return zusammenfassen(db.lese_geraetedaten(conn, cfg, station, *_zeitraum(von, bis, einsatz)),
                              db.lese_kalibrierdatum(conn, cfg, station))
    except AbrufFehler:
        raise
    except Exception as e:                                   # pymysql: Abfrage
        raise AbrufFehler(f"Gerätedaten nicht lesbar: {e}") from None
    finally:
        conn.close()


def _verteilt(werte: list, anzahl: int) -> list:
    """Höchstens anzahl Werte, gleichmäßig über die Liste verteilt, mit erstem und letztem."""
    if anzahl <= 0 or not werte:
        return []
    if anzahl == 1:
        return [werte[len(werte) // 2]]
    n = min(anzahl, len(werte))
    return [werte[round(i * (len(werte) - 1) / max(n - 1, 1))] for i in range(n)]


def gegenprobe(cfg: dict, station: int, von: dt.date, bis: dt.date, ordner: Path, einsatz: dict | None = None) -> dict:
    """Angaben aus der Gerätedatenbank für die Helfer zeitversatz und kalibrierung, Tage von..bis (einschließlich),
    begrenzt auf den Einsatz: {"zeitversatz": [je Messung], "stichproben": {Tag: {Messzeit: RMS-Spektrum in dBµV/m}}}.

    Stichproben gibt es nur zu Tagesdateien des Geräts: Vom Programm erzeugte stammen selbst aus der Datenbank, der
    Vergleich ergäbe immer Übereinstimmung. Je Tag findings.calibration_samples_per_day Messungen, über den Tag
    verteilt; volle Spektren aller Messungen wären rund 60 MB je Tag. Fehler als AbrufFehler."""
    conn = _verbinde(cfg)
    try:
        c = cfg["database"]
        fehlend = db.pruefe_schema(conn, c["database"], c["table_measurements"], ["M_Start", "M_Times", "Bin_Count", "PowerSpectrum_RMS"])
        if fehlend:
            raise AbrufFehler(f"Tabelle {c['table_measurements']} ohne erwartete Spalten: {', '.join(fehlend)}")
        zeilen = db.lese_zeitversatz(conn, cfg, station, *_zeitraum(von, bis, einsatz))
        schluessel = {z["messzeit_utc"]: z["M_Start"] for z in zeilen}
        anzahl, stichproben = int(cfg["findings"]["calibration_samples_per_day"]), {}
        for i in range((bis - von).days + 1):
            tag = von + dt.timedelta(days=i)
            datei = Path(ordner) / f"{station}_{tag}.zip"
            if not datei.exists() or herkunft(datei) is not None:
                continue
            gemeinsam = [t for t in zeiten_aus_tageszip(datei, mit_ergaenzung=False) if t in schluessel]
            if werte := db.lese_rms(conn, cfg, station, [schluessel[t] for t in _verteilt(gemeinsam, anzahl)]):
                stichproben[tag] = werte
        return {"zeitversatz": zeilen, "stichproben": stichproben}
    except AbrufFehler:
        raise
    except Exception as e:                                   # pymysql: Abfrage
        raise AbrufFehler(f"Gegenprobe nicht möglich: {e}") from None
    finally:
        conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.abruf", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="von", metavar="DATE", type=dt.date.fromisoformat, help="erster Tag (UTC), Default: 6 Tage vor --to")
    ap.add_argument("--to", dest="bis", metavar="DATE", type=dt.date.fromisoformat, help="letzter Tag (UTC), Default: heute")
    ap.add_argument("--station", type=int, help="nur nötig, wenn die Datenbank mehrere Stationen enthält")
    ap.add_argument("--target", dest="ziel", metavar="DIR", type=Path, default=os.environ.get("ENAMS_TESTDATEN"),
                    help="Ordner der Tages-ZIPs (Default: ENAMS_TESTDATEN)")
    ap.add_argument("--refresh", dest="neu", action="store_true", help="selbst erzeugte Tagesdateien auch dann neu holen, wenn sie vollständig sind")
    a = ap.parse_args(argv)
    if not a.ziel:
        print("Bitte --target angeben (oder ENAMS_TESTDATEN setzen).", file=sys.stderr)
        return 2
    bis = a.bis or dt.datetime.now(UTC).date()
    von = a.von or bis - dt.timedelta(days=6)
    if bis < von:
        print("Ende des Zeitraums liegt vor dem Beginn.", file=sys.stderr)
        return 2
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    tage = [von + dt.timedelta(days=i) for i in range((bis - von).days + 1)]
    print(f"Abgleich {von} bis {bis} nach {a.ziel}")
    try:
        station = abgleichen(cfg, a.ziel, tage, a.station, a.neu)
    except AbrufFehler as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 1
    print(f"Station {station}: fertig")
    return 0


if __name__ == "__main__":
    sys.exit(main())
