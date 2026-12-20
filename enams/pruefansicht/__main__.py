"""Prüfansicht von der Kommandozeile: Messdaten an den Stellen ansehen, an denen die Helfer Störer erkannt haben,
und Urteile in der Wissensdatenbank festhalten (Architektur 7n). Nicht regelmäßig, sondern von Zeit zu Zeit.

  python -m enams.pruefansicht list --protocol <…_Protokoll.json>
  python -m enams.pruefansicht show --protocol <…_Protokoll.json> --day-zips <Ordner> --pattern B
  python -m enams.pruefansicht show --protocol <…> --day-zips <Ordner> --helper aenderung --sample 5 --unrated
  python -m enams.pruefansicht show --protocol <…> --day-zips <Ordner> --finding 3,17
  python -m enams.pruefansicht rate --protocol <…> --finding 17 --rating rejected --note "Bandöffnung, kein Störer"
  python -m enams.pruefansicht rate --protocol <…> --finding 10 --rating confirmed --issue time-too-short --note "ab 14:40"

Ohne --finding wählt show/list nur Merkmale der Art stoerer (Wissenskatalog); --all-kinds nimmt alle. Filter wirken
zusammen. --sample zieht eine Stichprobe; ohne --seed wird ein Seed gezogen und ausgegeben (für Wiederholungen).
Ohne --day-zips gilt ENAMS_TESTDATEN. Ausgabe von show: HTML-Seite und JSON nach --output, Default
<Berichtsordner>/pruefansicht/<Protokollname>_Pruefansicht_<Zeitpunkt>.html.
Urteile (rate): confirmed = bestätigt, rejected = verworfen (Fehlalarm), open = offen (unklar, Grund in --note).
Mit --issue (mehrfach möglich, nicht mit rejected) ist der Störer echt, aber schlecht abgegrenzt: time-too-short,
time-too-long, freq-too-narrow, freq-too-wide, wrong-category.
Sie stehen als Vorkommen in der Wissensdatenbank (knowledge.database) und fließen in die Historie späterer Berichte ein.
"""
from __future__ import annotations
import argparse, datetime as dt, os, random, sys
from pathlib import Path
from ..konfig import lade, LOKAL_PFAD, DEFAULT_PFAD, WURZEL
from ..wissen import lade_katalog, oeffne, oeffne_lesend
from . import Messdaten, auswaehlen, lade_protokoll, nummern, parameter
from .urteile import ABWEICHUNG, BEWERTUNG, bewertete_nummern, bisherige, urteilen


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m enams.pruefansicht", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    basis = argparse.ArgumentParser(add_help=False)
    basis.add_argument("--protocol", dest="protokoll", metavar="FILE", type=Path, required=True,
                       help="Protokoll eines Berichts (…_Protokoll.json)")
    basis.add_argument("--knowledge-db", dest="wissen", metavar="FILE", type=Path,
                       help="Wissensdatenbank (SQLite), Default: knowledge.database aus der Konfiguration")
    wahl = argparse.ArgumentParser(add_help=False)
    wahl.add_argument("--finding", dest="merkmale", action="append", metavar="NR[,NR]", help="Merkmalsnummer(n) des Berichts")
    wahl.add_argument("--pattern", dest="stoerbilder", action="append", metavar="ID", help="Störbild, z. B. B (mehrfach möglich)")
    wahl.add_argument("--helper", dest="helfer", action="append", metavar="NAME", help="Analyse-Helfer, z. B. aenderung (mehrfach möglich)")
    wahl.add_argument("--category", dest="kategorien", action="append", metavar="KEY", help="Kategorie, z. B. RASTERSTOERER (mehrfach möglich)")
    wahl.add_argument("--all-kinds", dest="alle_arten", action="store_true", help="auch Merkmale, die keine Störer sind (Lücken, DCF77 …)")
    wahl.add_argument("--unrated", dest="unbewertet", action="store_true", help="nur Merkmale ohne Urteil in der Wissensdatenbank")
    wahl.add_argument("--sample", dest="stichprobe", type=int, metavar="N", help="Stichprobe von N Merkmalen aus der Auswahl")
    wahl.add_argument("--seed", type=int, metavar="S", help="Seed der Stichprobe (Default: zufällig, wird ausgegeben)")
    sub = ap.add_subparsers(dest="befehl", required=True, metavar="{show,list,rate}")
    show = sub.add_parser("show", parents=[basis, wahl], help="Prüfansicht als HTML-Seite erzeugen")
    show.add_argument("--day-zips", dest="tageszips", metavar="DIR", type=Path, default=os.environ.get("ENAMS_TESTDATEN"),
                      help="Ordner mit Tages-ZIPs <Station>_<Datum>.zip (Default: ENAMS_TESTDATEN)")
    show.add_argument("--output", dest="ausgabe", metavar="FILE", type=Path, help="HTML-Datei (daneben das JSON des Prüflaufs)")
    show.add_argument("--time-margin", dest="time_margin_h", type=float, metavar="H", help="Rand um einen Zeitbereich in Stunden (review.time_margin_h)")
    show.add_argument("--max-windows", dest="max_windows", type=int, metavar="N", help="höchstens N Zeitausschnitte je Merkmal (review.max_windows)")
    show.add_argument("--freq-margin", dest="freq_margin", type=float, metavar="X", help="Rand um einen Frequenzbereich als Anteil seiner Breite (review.freq_margin)")
    show.add_argument("--no-peak", dest="peak", action="store_false", help="Peak-Werte nicht lesen und nicht zeichnen")
    show.add_argument("--quiet", dest="still", action="store_true", help="keine Fortschrittsmeldungen")
    sub.add_parser("list", parents=[basis, wahl], help="ausgewählte Merkmale mit bisherigem Urteil auflisten")
    rate = sub.add_parser("rate", parents=[basis], help="Urteil zu Merkmalen in der Wissensdatenbank festhalten")
    rate.add_argument("--finding", dest="merkmale", action="append", required=True, metavar="NR[,NR]", help="Merkmalsnummer(n) des Berichts")
    rate.add_argument("--rating", dest="bewertung", required=True, choices=sorted(BEWERTUNG),
                      help="confirmed = bestätigt, rejected = verworfen (Fehlalarm), open = offen")
    rate.add_argument("--issue", dest="abweichungen", action="append", default=[], choices=list(ABWEICHUNG),
                      help="Störer echt, aber schlecht abgegrenzt: time-too-short (auch davor/danach zu sehen), "
                           "time-too-long, freq-too-narrow, freq-too-wide, wrong-category; mehrfach möglich, nicht mit rejected")
    rate.add_argument("--note", dest="notiz", default="", metavar="TEXT", help="Begründung, z. B. was in den Messdaten zu sehen ist")
    return ap


def _auswahl_text(a, seed) -> str:
    teile = []
    if a.merkmale:
        teile.append("Merkmale " + ", ".join(map(str, nummern(a.merkmale))))
    else:
        teile.append("alle Merkmale" if a.alle_arten else "Störer-Merkmale")
    for name, werte in (("Störbild", [s.upper() for s in a.stoerbilder or []]), ("Helfer", a.helfer), ("Kategorie", a.kategorien)):
        if werte:
            teile.append(f"{name} {', '.join(werte)}")
    if a.unbewertet:
        teile.append("ohne Urteil")
    if a.stichprobe is not None:
        teile.append(f"Stichprobe {a.stichprobe} (Seed {seed})")
    return ", ".join(teile)


def main(argv=None) -> int:
    a = _parser().parse_args(argv)
    cfg = lade(DEFAULT_PFAD, LOKAL_PFAD if LOKAL_PFAD.exists() else None)
    wissen_pfad = a.wissen or WURZEL / cfg.get("knowledge", {}).get("database", "daten/wissen.sqlite")
    try:
        prot = lade_protokoll(a.protokoll)
    except ValueError as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 2

    if a.befehl == "rate":
        try:
            wahl = [prot.merkmal(n) for n in nummern(a.merkmale)]
            if any(f is None for f in wahl):
                raise ValueError("Merkmal nicht im Protokoll: " + ", ".join(str(n) for n, f in zip(nummern(a.merkmale), wahl) if f is None))
            conn = oeffne(wissen_pfad)
            n = urteilen(conn, prot.station, prot.bericht_id, wahl, a.bewertung, a.notiz, a.abweichungen)
        except ValueError as fehler:
            print(f"Fehler: {fehler}", file=sys.stderr)
            return 2
        for f in wahl:
            zusatz = f", {', '.join(a.abweichungen)}" if a.abweichungen else ""
            print(f"Merkmal {f.nr} ({f.kategorie}, {f.helfer} {f.helfer_version}): {BEWERTUNG[a.bewertung]}{zusatz}")
        print(f"{n} Vorkommen bewertet in {wissen_pfad}")
        return 0

    katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
    conn = oeffne_lesend(wissen_pfad)
    seed = a.seed
    if a.stichprobe is not None and seed is None:
        seed = random.SystemRandom().randrange(10 ** 6)
    try:
        ausser = bewertete_nummern(conn, prot.station, prot.merkmale) if a.unbewertet else None
        wahl = auswaehlen(prot, katalog, nummern_=nummern(a.merkmale), stoerbilder=a.stoerbilder, helfer=a.helfer,
                          kategorien=a.kategorien, alle_arten=a.alle_arten, ausser=ausser, stichprobe=a.stichprobe, seed=seed)
    except ValueError as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 2
    text = _auswahl_text(a, seed)
    if not wahl:
        print(f"Keine Merkmale ausgewählt ({text}).", file=sys.stderr)
        return 1

    if a.befehl == "list":
        print(f"{text}: {len(wahl)} Merkmal(e)")
        for f in wahl:
            urteil = bisherige(conn, prot.station, f)["urteil"] or {}
            u = ", ".join(x for x in (urteil.get("text", "–"), urteil.get("abweichungen")) if x)
            print(f"{f.nr:>4}  {prot.stoerbild_von.get(f.nr, ''):<3} {f.kategorie:<30} {f.helfer + ' ' + f.helfer_version:<20} "
                  f"{len(f.spans):>3} Zeitber.  {u}")
        return 0

    if not a.tageszips or not Path(a.tageszips).is_dir():
        print("Bitte --day-zips mit einem vorhandenen Ordner angeben (oder ENAMS_TESTDATEN setzen).", file=sys.stderr)
        return 2
    from ..bericht.erzeugen import standard_ausgabe
    from .seite import erzeuge
    p = parameter(cfg, time_margin_h=a.time_margin_h, max_windows=a.max_windows, freq_margin=a.freq_margin)
    if a.stichprobe is not None:
        print(f"Stichprobe mit Seed {seed}", file=sys.stderr)
    stamm = prot.pfad.name.removesuffix("_Protokoll.json").removesuffix(".json")
    ziel = a.ausgabe or standard_ausgabe() / "pruefansicht" / f"{stamm}_Pruefansicht_{dt.datetime.now():%Y-%m-%d_%H%M%S}.html"
    daten = Messdaten(Path(a.tageszips), prot.station, int(p["cached_days"]))
    wissen_text = f"{wissen_pfad}" if conn is not None else f"{wissen_pfad} (noch nicht vorhanden, keine Urteile)"
    erzeuge(prot, wahl, katalog, daten, p, ziel, conn=conn, auswahl_text=text, wissen_text=wissen_text, peak=a.peak,
            still=a.still)
    print(ziel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
