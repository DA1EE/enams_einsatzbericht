#!/usr/bin/env python3
"""Prüft, ob Passwörter, Schlüssel oder private Dateien ins Repository gelangen würden.

Ohne Abhängigkeiten (nur Python-Standardbibliothek und git). Geprüft werden nur HINZUGEFÜGTE Zeilen
und hinzugefügte Dateien, damit alte, bereits geprüfte Inhalte nicht erneut stören.

  --staged          was gerade committet wird (pre-commit-Hook)
  --range A..B    alle Commits, die gepusht werden (pre-push-Hook)
  --all            alle versionierten Dateien (GitHub Actions)

Fehlalarm: Zeile mit dem Kommentar "geheimnis-pruefung: ignorieren" markieren.
Notfalls ganz überspringen: git commit --no-verify bzw. git push --no-verify (bewusst entscheiden!).
Rückgabe: 0 = sauber, 1 = Funde, 2 = Bedienfehler.
"""
from __future__ import annotations
import argparse, re, subprocess, sys

IGNORIEREN = "geheimnis-pruefung: ignorieren"

# Dateien, die nie ins Repository gehören (Pfad-Regex)
VERBOTENE_DATEIEN = [
    (r"(^|/)config\.local\.json$", "lokale Konfiguration mit Zugangsdaten"),
    (r"(^|/)[^/]*\.local\.json$", "lokale Konfiguration"),
    (r"(^|/)\.env(\..*)?$", "Umgebungsdatei mit Zugangsdaten"),
    (r"(^|/)secrets/", "Ordner secrets/"),
    (r"\.(pem|key|p12|pfx|jks|keystore|asc|gpg)$", "Schlüssel- oder Zertifikatsdatei"),
    (r"(^|/)id_(rsa|dsa|ecdsa|ed25519)$", "privater SSH-Schlüssel"),
    (r"(^|/)testdaten/", "Messdaten/Testdaten (personen- und standortbezogen)"),
    (r"\.sql$", "Datenbank-Dump"),
]

# Inhaltsmuster (Zeilen-Regex)
MUSTER = [
    (r"-----BEGIN ((RSA|DSA|EC|OPENSSH|ENCRYPTED|PGP) )?PRIVATE KEY( BLOCK)?-----", "privater Schlüssel"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS-Zugangsschlüssel"),
    (r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b", "GitHub-Token"),
    (r"\bsk-ant-[A-Za-z0-9_\-]{20,}", "Anthropic-API-Schlüssel"),
    (r"\bsk-(proj-)?[A-Za-z0-9_\-]{32,}", "API-Schlüssel (sk-...)"),
    (r"\bxox[baprs]-[A-Za-z0-9\-]{10,}", "Slack-Token"),
    (r"\b(mysql|mariadb|postgres(ql)?|mongodb(\+srv)?)://[^\s:/@]+:[^\s@/]{3,}@", "Datenbank-URL mit Passwort"),
    (r"\bmysql(dump)?\b[^\n]*\s-p[^\s-][^\s]*", "Passwort direkt im mysql-Aufruf (-pPASSWORT)"),
    # Zuweisung eines Geheimnisses mit nicht-leerem String-Wert, z. B. "passwort": "abc" oder api_key = 'abc'
    (r"""(?i)["']?\b(pass(wort|word|wd)?|pwd|secret|token|api[_-]?(key|schluessel)|private[_-]?key)\b["']?\s*[:=]\s*["'](?!(\s*|<[^>]*>|\$\{[^}]*\}|changeme|xxx+|\*+)["'])[^"']{4,}["']""",
     "Zuweisung eines Passworts/Schlüssels"),
]
VERBOTENE_DATEIEN = [(re.compile(r), t) for r, t in VERBOTENE_DATEIEN]
MUSTER = [(re.compile(r), t) for r, t in MUSTER]


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, errors="replace").stdout


def _diff_zeilen(diff: str, quelle: str):
    """Liefert (quelle, datei, zeilennr, text) für jede hinzugefügte Zeile eines unified diff."""
    datei, nr = None, 0
    for z in diff.splitlines():
        if z.startswith("+++ "):
            datei = None if z.endswith("/dev/null") else z[6:] if z.startswith("+++ b/") else z[4:]
        elif z.startswith("@@"):
            m = re.search(r"\+(\d+)", z); nr = int(m.group(1)) if m else 0
        elif z.startswith("+") and datei:
            yield quelle, datei, nr, z[1:]; nr += 1
        elif not z.startswith("-"):
            nr += 1


def pruefe_zeile(text: str) -> list[str]:
    if IGNORIEREN in text:
        return []
    return [t for r, t in MUSTER if r.search(text)]


def pruefe_datei(pfad: str) -> list[str]:
    return [t for r, t in VERBOTENE_DATEIEN if r.search(pfad)]


def sammle(args) -> tuple[list[str], list[tuple[str, str, int, str]]]:
    """Rückgabe: (betroffene Dateien, hinzugefügte Zeilen)."""
    if args.staged:
        dateien = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").split()
        return dateien, list(_diff_zeilen(_git("diff", "--cached", "--unified=0", "--no-color", "--text"), "Index"))
    if args.bereich:
        commits = _git("rev-list", args.bereich).split()
        dateien, zeilen = set(), []
        for c in commits:
            dateien |= set(_git("diff-tree", "--no-commit-id", "--name-only", "-r", "--diff-filter=ACMR", "--root", c).split())
            zeilen += _diff_zeilen(_git("show", "--format=", "--unified=0", "--no-color", "--text", c), c[:8])
        return sorted(dateien), zeilen
    dateien = _git("ls-files").split()
    zeilen = []
    for d in dateien:
        try:
            for i, t in enumerate(open(d, encoding="utf-8", errors="replace"), 1):
                zeilen.append(("Arbeitskopie", d, i, t.rstrip("\n")))
        except (IsADirectoryError, FileNotFoundError):
            pass
    return dateien, zeilen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true")
    g.add_argument("--range", dest="bereich", metavar="RANGE")
    g.add_argument("--all", dest="alle", action="store_true")
    args = ap.parse_args()
    try:
        dateien, zeilen = sammle(args)
    except subprocess.CalledProcessError as e:
        print(f"geheimnis_pruefung: git-Fehler: {e.stderr.strip()}", file=sys.stderr)
        return 2
    funde = [f"  {d}: {t}" for d in dateien for t in pruefe_datei(d)]
    for quelle, d, nr, text in zeilen:
        for t in pruefe_zeile(text):
            funde.append(f"  {d}:{nr} ({quelle}): {t}")
    if funde:
        print("Geheimnis-Prüfung: Abbruch – möglicherweise vertrauliche Inhalte gefunden:", file=sys.stderr)
        print("\n".join(sorted(set(funde))), file=sys.stderr)
        print(f"Bitte entfernen. Fehlalarm? Zeile mit '{IGNORIEREN}' markieren.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
