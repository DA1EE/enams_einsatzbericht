"""Liest Tabellen aus einer mysqldump-Datei (mit --hex-blob) ohne Datenbankverbindung.
Nutzen: Offline-Import und Testdaten (gleiches Zeilenformat wie eine Datenbankabfrage)."""
from __future__ import annotations
import re


def _spalten(text: str, tabelle: str) -> list[str]:
    block = text.split(f"CREATE TABLE `{tabelle}`", 1)[1].split("PRIMARY KEY", 1)[0]
    return re.findall(r"^\s+`(\w+)`", block, re.M)


def _werte(teil: str) -> list[str]:
    vals, cur, in_str, esc = [], [], False, False
    for ch in teil:
        if in_str:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == "'": in_str = False
            cur.append(ch); continue
        if ch == "'": in_str = True; cur.append(ch); continue
        if ch == ",": vals.append("".join(cur)); cur = []; continue
        cur.append(ch)
    vals.append("".join(cur))
    return vals


def _wert(x: str):
    if x == "NULL": return None
    if x.startswith("0x"): return bytes.fromhex(x[2:])
    if x.startswith("'"): return x[1:-1].replace("\\'", "'")
    return x


def lese_tabelle(pfad: str, tabelle: str) -> list[dict]:
    with open(pfad, encoding="utf-8") as fh:
        kopf = fh.read(50000)
    spalten = _spalten(kopf, tabelle)
    zeilen, aktiv = [], False
    with open(pfad, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(f"INSERT INTO `{tabelle}`"):
                aktiv = True; continue
            if aktiv and line.startswith("("):
                body = line.strip().rstrip(";").rstrip(",")
                for teil in body[1:-1].split("),("):
                    zeilen.append(dict(zip(spalten, (_wert(v) for v in _werte(teil)))))
                if line.rstrip().endswith(";"): aktiv = False
    return zeilen
