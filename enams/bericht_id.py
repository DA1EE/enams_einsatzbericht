"""Bericht-ID (UUID Version 7 nach RFC 9562) und Dateinamen des Berichtspakets."""
from __future__ import annotations
import datetime as dt, hashlib, os, re, time, uuid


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


def dateiname(erzeugt_utc: dt.datetime, station: int, zeitraum: str, bericht_id: uuid.UUID,
              version: int, inhalt: str, endung: str) -> str:
    """YYYY-MM-DD_ENAMS-<Station>_<Zeitraum>_<ID>_v<Version>_<Inhalt>.<Endung>; Datum = Erzeugung in UTC."""
    teile = [erzeugt_utc.astimezone(dt.timezone.utc).strftime("%Y-%m-%d"), f"ENAMS-{station}",
             ERLAUBT.sub("-", zeitraum), str(bericht_id), f"v{version}", ERLAUBT.sub("-", inhalt)]
    return "_".join(teile) + "." + endung.lstrip(".")


def sha256(pfad: str) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
