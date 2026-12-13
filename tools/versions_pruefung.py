#!/usr/bin/env python3
"""Prüft die Versionsnummern (Semantic Versioning) gegen den Stand des letzten Commits.

Regeln (Architektur 7i):
1. Je Commit steigt jede Versionsnummer höchstens einmal: MAJOR (x+1.0.0), MINOR (x.y+1.0) oder PATCH (x.y.z+1).
   Sinkt eine Nummer oder springt sie weiter, bricht die Prüfung ab.
2. Neue Komponenten beginnen mit 0.1.0.
3. Ändern sich Dateien einer Komponente, muss ihre Version steigen
   (Berichtsvorlage: enams/bericht/vorlage/; Helfer: seine Datei in enams/helfer/; Störbild-Verfahren: enams/stoerbilder.py).
   Für die Programmversion gilt diese Regel nicht, sie steigt bei Releases.
4. Ausnahme: die in RUECKSETZUNGEN eingetragenen, einmaligen Rücksetzungen (genau dieser Schritt alt -> neu).

Geprüfte Nummern: Programm (enams/__init__.py, __version__), Berichtsvorlage (enams/bericht/__init__.py,
VORLAGE_VERSION), Störbild-Verfahren (enams/stoerbilder.py, VERSION) und jeder Analyse-Helfer
(@helfer("name", "x.y.z") in enams/helfer/*.py).

  --staged          vorgemerkte Änderungen gegen HEAD (pre-commit-Hook)
  --range A..B    jeden Commit des Bereichs gegen seinen Vorgänger (manuell oder CI)

Bewusst ohne neue Version committen (z. B. nur Kommentare geändert): Umgebungsvariable
ENAMS_VERSION_UNVERAENDERT=1 setzen; das hebt nur Regel 3 auf.
Ohne Abhängigkeiten (nur Python-Standardbibliothek und git). Rückgabe: 0 = in Ordnung, 1 = Verstöße, 2 = Bedienfehler.
"""
from __future__ import annotations
import argparse, os, re, subprocess, sys

SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
PROGRAMM = ("Programm", "enams/__init__.py", re.compile(r'^__version__\s*=\s*"([^"]+)"', re.M), None)
VORLAGE = ("Berichtsvorlage", "enams/bericht/__init__.py", re.compile(r'^VORLAGE_VERSION\s*=\s*"([^"]+)"', re.M),
           "enams/bericht/vorlage/")
STOERBILDER = ("Störbild-Verfahren", "enams/stoerbilder.py", re.compile(r'^VERSION\s*=\s*"([^"]+)"', re.M),
               "enams/stoerbilder.py")
HELFER_ORDNER = "enams/helfer/"
HELFER = re.compile(r'@helfer\(\s*"([^"]+)"\s*,\s*"([^"]+)"')
OHNE_ERHOEHUNG = "ENAMS_VERSION_UNVERAENDERT"
# Einmalige, bewusste Rücksetzungen (Architektur 7i): (Komponente, alte Version) -> neue Version.
# 05.12.2026: Helfer der ersten Stunde von 1.0.x auf 0.x, weil sie noch in Erprobung sind (vor 1.0.0).
RUECKSETZUNGEN = {(f"Helfer {h}", "1.0.1"): "0.1.1" for h in ("luecken", "dcf77", "zeitversatz", "kalibrierung", "standort")}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, errors="replace").stdout


def _inhalt(rev: str | None, pfad: str) -> str | None:
    """Dateiinhalt in einem Commit (rev) oder im Index (rev = ""); None = gibt es dort nicht."""
    if rev is None:
        return None
    try:
        return _git("show", f"{rev}:{pfad}")
    except subprocess.CalledProcessError:
        return None


def versionen(rev: str | None) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Komponente -> (Version, zugehörige Dateien bzw. Ordner) in einem Stand."""
    out = {}
    for name, pfad, muster, besitz in (PROGRAMM, VORLAGE, STOERBILDER):
        text = _inhalt(rev, pfad)
        m = muster.search(text) if text else None
        if m:
            out[name] = (m.group(1), (besitz,) if besitz else ())
    if rev is None:
        return out
    liste = _git("ls-tree", "--name-only", rev, HELFER_ORDNER) if rev else _git("ls-files", HELFER_ORDNER)
    for pfad in liste.split():
        if not pfad.endswith(".py"):
            continue
        for m in HELFER.finditer(_inhalt(rev, pfad) or ""):
            out[f"Helfer {m.group(1)}"] = (m.group(2), (pfad,))
    return out


def erlaubte_schritte(alt: str) -> list[str]:
    m = SEMVER.match(alt)
    if not m:
        return []
    a, b, c = map(int, m.groups())
    return [f"{a + 1}.0.0", f"{a}.{b + 1}.0", f"{a}.{b}.{c + 1}"]


def pruefe_schritt(name: str, alt: str | None, neu: str | None) -> str | None:
    """Regeln 1 und 2 für eine Komponente; None = in Ordnung."""
    if neu is None or alt == neu:
        return None
    if not SEMVER.match(neu):
        return f"{name}: „{neu}“ ist keine Versionsnummer der Form x.y.z"
    if RUECKSETZUNGEN.get((name, alt)) == neu:
        return None
    if alt is None:
        return None if neu == "0.1.0" else f"{name}: neue Komponente beginnt mit 0.1.0, nicht {neu}"
    if neu not in erlaubte_schritte(alt):
        return (f"{name}: {alt} → {neu} – je Commit steigt eine Version höchstens um eine Stufe; "
                f"erlaubt: {', '.join(erlaubte_schritte(alt))} (oder unverändert)")
    return None


def pruefe(alt: dict, neu: dict, geaendert: list[str], ohne_erhoehung: bool = False) -> list[str]:
    """Alle Regeln für einen Übergang alt -> neu mit den geänderten Dateien."""
    funde = []
    for name in sorted(set(alt) | set(neu)):
        va = alt.get(name, (None, ()))[0]
        vn, besitz = neu.get(name, (None, ()))
        fehler = pruefe_schritt(name, va, vn)
        if fehler:
            funde.append(fehler)
        elif va is not None and va == vn and not ohne_erhoehung:
            betroffen = [d for d in geaendert for b in besitz if d == b or (b.endswith("/") and d.startswith(b))]
            if betroffen:
                funde.append(f"{name}: {', '.join(sorted(betroffen))} geändert, Version bleibt {va} – "
                             f"bitte erhöhen ({', '.join(erlaubte_schritte(va))})")
    return funde


def uebergaenge(args) -> list[tuple[str, dict, dict, list[str]]]:
    """(Bezeichnung, Versionen vorher, Versionen nachher, geänderte Dateien) je zu prüfendem Schritt."""
    if args.staged:
        try:
            _git("rev-parse", "--verify", "-q", "HEAD")
        except subprocess.CalledProcessError:
            return []                                           # erster Commit: nichts zu vergleichen
        geaendert = _git("diff", "--cached", "--name-only").split()
        return [("Index", versionen("HEAD"), versionen(""), geaendert)]
    out = []
    for c in reversed(_git("rev-list", args.bereich).split()):
        eltern = _git("rev-list", "--parents", "-n", "1", c).split()[1:]
        vorher = eltern[0] if eltern else None
        geaendert = _git("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", c).split()
        out.append((c[:8], versionen(vorher), versionen(c), geaendert))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true")
    g.add_argument("--range", dest="bereich", metavar="RANGE")
    args = ap.parse_args(argv)
    ohne = os.environ.get(OHNE_ERHOEHUNG) == "1"
    try:
        schritte = uebergaenge(args)
    except subprocess.CalledProcessError as e:
        print(f"versions_pruefung: git-Fehler: {e.stderr.strip()}", file=sys.stderr)
        return 2
    funde = [f"  {bez}: {f}" for bez, alt, neu, geaendert in schritte for f in pruefe(alt, neu, geaendert, ohne)]
    if funde:
        print("Versions-Prüfung: Abbruch – Versionsnummern passen nicht zu den Änderungen:", file=sys.stderr)
        print("\n".join(funde), file=sys.stderr)
        print("Regel: je Commit steigt jede Version höchstens einmal, gemessen am letzten Commit (Architektur 7i).\n"
              f"Bewusst ohne neue Version (nur Kommentare o. Ä.): {OHNE_ERHOEHUNG}=1 git commit …", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
