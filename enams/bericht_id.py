"""Bericht-ID (UUID Version 7 nach RFC 9562) und Dateinamen des Berichtspakets."""
from __future__ import annotations
import datetime as dt, hashlib, os, re, time, uuid
from pathlib import Path


def uuid7(zeit_ms: int | None = None) -> uuid.UUID:
    """UUID v7: 48 Bit Unix-Zeit in ms + Zufall. Lokal erzeugt, ohne zentrale Zählstelle eindeutig, zeitlich sortierbar."""
    ms = int(time.time() * 1000) if zeit_ms is None else zeit_ms
    zufall = int.from_bytes(os.urandom(10), "big")
    wert = (ms & ((1 << 48) - 1)) << 80
    wert |= 0x7 << 76                                  # Version 7
    wert |= ((zufall >> 62) & 0xFFF) << 64             # rand_a (12 Bit)
    wert |= 0b10 << 62                                 # Variante RFC 9562
    wert |= zufall & ((1 << 62) - 1)                   # rand_b (62 Bit)
    return uuid.UUID(int=wert)


ERLAUBT = re.compile(r"[^A-Za-z0-9._-]")
PRUEFSUMMEN = ("Pruefsummen", "sha256")              # content and extension of the checksum file


def dateistamm(erzeugt_utc: dt.datetime, station: int, zeitraum: str, version: int, bericht_id: uuid.UUID | None = None) -> str:
    """<Datum>_<Uhrzeit>_ENAMS-<Station>_<Zeitraum>[_<ID>]_v<Version>; Erzeugung in UTC als YYYY-MM-DD und hh-mm."""
    teile = [erzeugt_utc.astimezone(dt.timezone.utc).strftime("%Y-%m-%d_%H-%M"), f"ENAMS-{station}", ERLAUBT.sub("-", zeitraum)]
    return "_".join([*teile, *([str(bericht_id)] if bericht_id else []), f"v{version}"])


def dateiname(stamm: str, inhalt: str, endung: str) -> str:
    """<Stamm>_<Inhalt>.<Endung>"""
    return f"{stamm}_{ERLAUBT.sub('-', inhalt)}.{endung.lstrip('.')}"


def belege_stamm(ordner: Path, erzeugt_utc: dt.datetime, station: int, zeitraum: str, version: int, bericht_id: uuid.UUID) -> str:
    """File stem for all files of a report. It contains the report ID only if the folder already has files with the short stem.
    The empty checksum file, which is written last, claims the stem: a second run started in the same minute then takes the
    one with the ID, although the first may not have written anything else yet."""
    kurz = dateistamm(erzeugt_utc, station, zeitraum, version)
    if not any(ordner.glob(f"{kurz}_*")):
        try:
            (ordner / dateiname(kurz, *PRUEFSUMMEN)).touch(exist_ok=False)
            return kurz
        except FileExistsError:                                  # another run was faster
            pass
    return dateistamm(erzeugt_utc, station, zeitraum, version, bericht_id)


def sha256(pfad: str) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
