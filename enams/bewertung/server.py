"""Server der Bewertungsseite: nur auf diesem Rechner. Liefert Übersicht, Fälle und Messdaten-Ausschnitte als JSON, den Wasserfall
als PNG (ein Bildpunkt je Messung und Frequenzblock, Achsen zeichnet die Seite) und speichert die Eingaben."""
from __future__ import annotations
import datetime as dt, io, threading, warnings
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import numpy as np
from ..helfer import alle
from ..merkmale import Merkmal, anzeigebereiche
from ..pruefansicht import MESSBEREICH_HZ, Frequenzfenster, Messdaten, aktiv, parameter, zeitfenster
from ..pruefansicht.ansichten import MAX_MARKEN, ansicht, zeitparameter
from ..pruefansicht.diagramm import pegelreihen, verdichten
from ..referenz import db_ueber_rural
from ..webserver import Anfrage, Webserver
from ..wissen import lade_katalog
from ..konfig import WURZEL
from . import ABGRENZUNG, BLOCK, GESAMTURTEILE, URTEILE, reihenfolge, stand
from .speicher import Speicher, merkmal_aus
from .vorbereiten import uebereinstimmung, verschwunden

SEITE = Path(__file__).with_name("seite.html")
STANDARD_PORT = 8767
ZEILEN, PUNKTE = 500, 1000                      # rows of the waterfall, points of the spectrum
MAX_TAGE = 7                                    # longest section, so that a request stays within seconds
DCF_HZ, DCF_FENSTER_HZ = 77.5e3, (66e3, 100e3)  # findings on DCF77 have no frequency range of their own
DCF_KATEGORIEN = ("REFERENZSENDER_AUS", "GERAETEFEHLER_PEGELEINBRUCH")
UTC = dt.timezone.utc


class Eingabefehler(ValueError):
    """Invalid request; the text is for the page."""


def _zeit(text) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(str(text))
    except ValueError:
        raise Eingabefehler(f"Ungültiger Zeitpunkt „{text}“") from None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _zahl(x) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), 2)


def _reihe(x) -> list | None:
    return None if x is None else [_zahl(v) for v in x]


def _je_block(x: np.ndarray, lesen=np.max) -> np.ndarray:
    """Spectrum in at most PUNKTE blocks of bins, by default the maximum of each: a narrow line must not vanish."""
    n = max(1, int(np.ceil(x.size / PUNKTE)))
    return lesen(x[:x.size // n * n].reshape(-1, n), axis=1)


def fenster(f: Merkmal, p: dict, grenzen: tuple[dt.datetime, dt.datetime]) -> dict:
    """Time and frequency windows in which a case is shown. Without a frequency range (gaps) the whole measuring range."""
    if f.kategorie in DCF_KATEGORIEN:
        frequenzen = [Frequenzfenster(*DCF_FENSTER_HZ, [(DCF_HZ - 760, DCF_HZ + 760)], [DCF_HZ], "DCF77 77,5 kHz")]
    else:
        frequenzen = ansicht(f, {**p, "max_freq_groups": 12})[0] or [Frequenzfenster(*MESSBEREICH_HZ, [])]
    zeiten = zeitfenster(anzeigebereiche(f), {**zeitparameter(f, p), "max_windows": 12}, grenzen)
    return {"zeiten": [[a.isoformat(), b.isoformat()] for a, b in zeiten],
            "frequenzen": [{"lo": w.lo_hz, "hi": w.hi_hz, "markiert": w.markiert, "marken": w.marken_hz, "marken_text": w.marken_text}
                           for w in frequenzen]}


def kammlinien(f: Merkmal, tag: dt.date) -> list[float]:
    """Observed lines of a comb in Hz; for a drifting one those of this day."""
    kz = f.kennzahlen
    if f.kategorie != "RASTERSTOERER":
        return []
    je_tag = (kz.get("je_tag") or {}).get(tag.isoformat()) or {}
    return [x * 1e6 for x in je_tag.get("linien_mhz") or kz.get("linien_mhz") or []]


def linienpegel(d: np.ndarray, f_hz: np.ndarray, linien: list[float]) -> np.ndarray | None:
    """Median over the lines of their highest bin within ±2 bins, per measurement."""
    stellen = [i for i in np.searchsorted(f_hz, linien) if 2 <= i < f_hz.size - 2]
    if not stellen:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)       # columns without any measurement
        return np.nanmedian(np.stack([np.nanmax(d[i - 2:i + 3], axis=0) for i in stellen]), axis=0)


class Bewertung(Webserver):
    def __init__(self, ordner: Path, cfg: dict, speicher: Speicher, port: int = STANDARD_PORT):
        super().__init__(Handler, port)
        self.cfg, self.speicher, self.ordner = cfg, speicher, Path(ordner)
        self.katalog = lade_katalog(WURZEL / cfg["knowledge"]["catalog"])
        self.p = parameter(cfg)
        self.messdaten: dict[int, Messdaten] = {}
        self.sperre = threading.Lock()                         # one day file at a time: several would only slow each other down
        self.ausschnitt = lru_cache(maxsize=24)(self._ausschnitt)

    # --- measured data ---
    def _ausschnitt(self, station: int, von: dt.datetime, bis: dt.datetime, lo: float, hi: float):
        daten = self.messdaten.setdefault(station, Messdaten(self.ordner, station, 2))
        return daten.ausschnitt(von, bis, lo, hi, peak=False)

    def lies(self, q: dict):
        try:
            station, lo, hi = int(q["station"]), float(q["lo"]), float(q["hi"])
            von, bis = _zeit(q["von"]), _zeit(q["bis"])
        except (KeyError, ValueError) as fehler:
            raise Eingabefehler(f"Ausschnitt unvollständig oder ungültig: {fehler}") from None
        if not von < bis <= von + dt.timedelta(days=MAX_TAGE) or not lo < hi:
            raise Eingabefehler(f"Ausschnitt ungültig (höchstens {MAX_TAGE} Tage)")
        with self.sperre:
            return self.ausschnitt(station, von, bis, max(lo, MESSBEREICH_HZ[0]), min(hi, MESSBEREICH_HZ[1]))

    def _skala(self, a, angepasst: bool) -> tuple[float, float]:
        """Colour scale in dB above Rural: as in the report, or adapted to the section, to see weak features and the LF range."""
        from ..bericht.diagramme import SKALA
        d = db_ueber_rural(a.rms.astype(float), a.f_hz, a.bin_breite_hz) if angepasst and a.f_hz.size > 1 else np.zeros(0)
        if not np.isfinite(d).any():
            return SKALA
        lo, hi = np.nanpercentile(d, (1, 99.5))
        return float(np.floor(lo)), float(max(np.ceil(hi), np.floor(lo) + 6))

    def wasserfall(self, q: dict) -> bytes:
        """Level above Rural as an image, highest frequency on top, missing measurements transparent."""
        from matplotlib import colormaps
        from matplotlib.image import imsave
        a = self.lies(q)
        if a.f_hz.size < 2:
            bild = np.zeros((1, max(1, len(a.zeiten)), 4))
        else:
            unten, oben = self._skala(a, q.get("skala") == "angepasst")
            d = verdichten(a.f_hz, db_ueber_rural(a.rms.astype(float), a.f_hz, a.bin_breite_hz), ZEILEN)[1]
            bild = colormaps["turbo"](np.clip((d - unten) / (oben - unten), 0, 1))
            bild[~np.isfinite(d)] = 0
        puffer = io.BytesIO()
        imsave(puffer, np.ascontiguousarray(bild[::-1]), format="png")
        return puffer.getvalue()

    def kurven(self, q: dict) -> dict:
        """Level over time and median spectrum of a section. With a case: inside its ranges against the rest of the section; for a comb on
        its lines against the middle between them, because the median of a band does not show thin lines."""
        a = self.lies(q)
        zeiten = [t.isoformat() for t in a.zeiten]
        if a.f_hz.size < 2:
            return {"zeiten": zeiten, "raster_min": a.raster_min, "leer": True}
        fall = self.speicher.fall(int(q["fall"])) if q.get("fall") else None
        d = db_ueber_rural(a.rms.astype(float), a.f_hz, a.bin_breite_hz)
        bereich = umgebung = None
        namen, marken = ["Median des Ausschnitts", ""], []
        an = np.zeros(len(a.zeiten), bool)
        if fall:
            f = merkmal_aus(fall["merkmal"])
            an = aktiv(a.zeiten, f.spans)
            frequenzen = fenster(f, self.p, (a.zeiten[0], a.zeiten[-1] + dt.timedelta(days=1)))["frequenzen"]
            marken = [x for w in frequenzen for x in w["marken"] if a.f_hz[0] <= x <= a.f_hz[-1]]
            linien = [x for x in kammlinien(f, a.zeiten[len(a.zeiten) // 2].date()) if a.f_hz[0] < x < a.f_hz[-1]]
            if linien:
                marken, namen = linien, ["an den Kammlinien", "dazwischen"]
                bereich = linienpegel(d, a.f_hz, linien)
                umgebung = linienpegel(d, a.f_hz, [x + f.kennzahlen["abstand_khz"] * 500 for x in linien])
            elif markiert := [x for w in frequenzen for x in w["markiert"]]:
                reihen = pegelreihen(a, Frequenzfenster(a.f_hz[0], a.f_hz[-1], markiert))
                if reihen["bereich"] is not None:
                    namen, bereich, umgebung = ["im erkannten Bereich", "Umgebung"], reihen["bereich"], reihen["umgebung"]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)   # columns without any measurement
            if bereich is None:
                bereich = np.nanmedian(d, axis=0)

            def spektrum(spalten):
                return _je_block(np.nanmedian(d[:, spalten], axis=1)) if spalten.any() else None
            an_spektrum, ruhe = spektrum(an & a.vorhanden), spektrum(~an & a.vorhanden)
        return {"zeiten": zeiten, "raster_min": a.raster_min, "leer": not a.vorhanden.any(), "fehlend": (~a.vorhanden).tolist(),
                "f": [round(float(x)) for x in _je_block(a.f_hz, np.mean)], "bereich": _reihe(bereich),
                "umgebung": _reihe(umgebung), "namen": namen, "marken": marken if len(marken) <= MAX_MARKEN else [],
                "skala": self._skala(a, q.get("skala") == "angepasst"), "aktiv": _reihe(an_spektrum), "ruhe": _reihe(ruhe)}

    def spektrum(self, q: dict) -> dict:
        """Spectrum of the measurement at a point in time, in the blocks of kurven (f); without values if nothing was measured."""
        a, zeit = self.lies(q), _zeit(q.get("zeit"))
        i = int((zeit - a.zeiten[0]) / dt.timedelta(minutes=a.raster_min)) if zeit >= a.zeiten[0] else -1
        if not 0 <= i < len(a.zeiten):
            raise Eingabefehler("Der Zeitpunkt liegt nicht im Ausschnitt")
        werte = None
        if a.f_hz.size > 1 and a.vorhanden[i]:
            werte = _je_block(db_ueber_rural(a.rms[:, [i]].astype(float), a.f_hz, a.bin_breite_hz)[:, 0])
        return {"zeit": a.zeiten[i].isoformat(), "werte": _reihe(werte)}

    # --- rounds, cases, verdicts ---
    def _runde(self, name: str) -> tuple[list[dict], list[dict]]:
        runden = self.speicher.runden(name)
        return runden, self.speicher.faelle(runden[0]["id"]) if runden else []

    def _stand(self, name: str) -> dict:
        runden, faelle = self._runde(name)
        gesamt = self.speicher.gesamturteile(name)
        uebersehen = [u for u in self.speicher.uebersehen(name) if not self._jetzt_erkannt(u, faelle)]
        return {**stand(name, runden[0] if runden else None, faelle, gesamt[0] if gesamt else None, self.cfg),
                "uebersehen": len(uebersehen)}

    def uebersicht(self) -> dict:
        return {"helfer": [self._stand(n) for n in reihenfolge()],
                "stoerbilder": bool((self.cfg.get("analysis") or {}).get("interference_patterns"))}

    @staticmethod
    def _jetzt_erkannt(u: dict, faelle: list[dict]) -> list[int]:
        """Ranks of the cases that overlap a missed interferer in time and frequency."""
        von, bis = _zeit(u["von_utc"]), _zeit(u["bis_utc"])
        out = []
        for f in faelle:
            m = merkmal_aus(f["merkmal"])
            fs = m.frequenzbereiche_hz()
            if f["station"] == u["station"] and any(a < bis and von < b for a, b in m.spans) and (
                    fs is None or u["lo_hz"] is None or any(lo < u["hi_hz"] and u["lo_hz"] < hi for lo, hi in fs)):
                out.append(f["rang"])
        return out

    def _fall(self, f: dict, runde: dict) -> dict:
        m, kat, q = merkmal_aus(f["merkmal"]), self.katalog.get(f["kategorie"]), runde["quellen"][f["quelle"]]
        anfang, ende = _zeit(q["von"]), _zeit(q["bis"]) + dt.timedelta(days=1)
        return {"id": f["id"], "rang": f["rang"], "station": f["station"], "standort": q["standort"], "quelle": f["quelle"],
                "kategorie": f["kategorie"], "titel": kat.titel if kat else f["kategorie"], "art": kat.art if kat else "",
                "text": m.text, "schwere": m.schwere, "spans": f["merkmal"]["spans"], "bereiche_hz": m.frequenzbereiche_hz(),
                "kennzahlen": f["merkmal"]["kennzahlen"], "fenster": fenster(m, self.p, (anfang, ende)),
                **{s: f[s] for s in ("vergleich", "urteil", "abgrenzung", "fehlende_daten", "notiz", "uebernommen")},
                "vorher": self._vorher(f)}

    def _vorher(self, f: dict) -> dict | None:
        alt = self.speicher.fall(f["vorgaenger"]) if f["vergleich"] == "geaendert" else None
        return {"urteil": alt["urteil"], "notiz": alt["notiz"], "text": alt["merkmal"]["text"]} if alt and alt["urteil"] else None

    def helfer(self, name: str) -> dict:
        if name not in alle():
            raise Eingabefehler(f"Unbekannter Helfer „{name}“")
        runden, faelle = self._runde(name)
        kategorien = [{"schluessel": s, "titel": k.titel, "art": k.art, "beschreibung": k.beschreibung, "merkmale": k.merkmale,
                       "abgrenzung": [f"{self.katalog[x['kategorie']].titel if x['kategorie'] in self.katalog else x['kategorie']}: "
                                      f"{x['unterschied']}" for x in k.abgrenzung]}
                      for s in alle()[name].kategorien if (k := self.katalog.get(s))]
        weg = [{"text": f["merkmal"]["text"], "kategorie": f["kategorie"], "urteil": f["urteil"],
                "standort": runden[1]["quellen"][f["quelle"]]["standort"], "spans": f["merkmal"]["spans"]}
               for f in verschwunden(self.speicher, runden)]
        return {"stand": self._stand(name), "kategorien": kategorien, "verschwunden": weg,
                "runde": {x: runden[0][x] for x in ("id", "nummer", "version", "erzeugt_utc", "quellen")} if runden else None,
                "faelle": [self._fall(f, runden[0]) for f in faelle],
                "uebersehen": [{**u, "erkannt": self._jetzt_erkannt(u, faelle)} for u in self.speicher.uebersehen(name)],
                "gesamturteile": self.speicher.gesamturteile(name)}

    def optionen(self) -> dict:
        from ..bericht.diagramme import skala_verlauf
        return {"block": BLOCK, "urteile": URTEILE, "abgrenzung": ABGRENZUNG, "gesamturteile": GESAMTURTEILE,
                "messbereich": MESSBEREICH_HZ, "baender": {n: [lo * 1e3, hi * 1e3] for n, (lo, hi) in self.cfg["bands_khz"].items()},
                "verlauf": skala_verlauf(20)}

    # --- input ---
    def speichere(self, art: str, d: dict) -> dict:
        text = lambda s: str(d.get(s) or "").strip()[:5000]  # noqa: E731
        if art == "urteil":
            fall = self.speicher.fall(int(d.get("fall") or 0))
            if fall is None or d.get("urteil") not in (None, *URTEILE) or set(d.get("abgrenzung") or []) - set(ABGRENZUNG):
                raise Eingabefehler("Urteil ungültig")
            self.speicher.urteile(fall["id"], d.get("urteil"), list(d.get("abgrenzung") or []), text("fehlende_daten"), text("notiz"))
            return {"ok": True}
        name = d.get("helfer")
        if name not in alle():
            raise Eingabefehler("Unbekannter Helfer")
        runden = self.speicher.runden(name)
        if art == "uebersehen":
            von, bis = _zeit(d.get("von")), _zeit(d.get("bis"))
            lo, hi = (None if d.get(s) is None else float(d[s]) for s in ("lo", "hi"))
            if von >= bis or (lo is None) != (hi is None) or (lo is not None and lo >= hi):
                raise Eingabefehler("Zeit- oder Frequenzbereich ungültig: Das Ende muss nach dem Anfang liegen")
            return {"id": self.speicher.melde_uebersehen(name, runden[0]["id"] if runden else None, int(d.get("station") or 0), von, bis, lo,
                                                         hi, text("notiz"))}
        if art == "uebersehen/loeschen":
            self.speicher.loesche_uebersehen(int(d.get("id") or 0))
            return {"ok": True}
        if art == "gesamturteil":
            if d.get("urteil") not in GESAMTURTEILE or not runden:
                raise Eingabefehler("Gesamturteil ungültig oder noch keine Runde vorhanden")
            self.speicher.gesamt(name, runden[0]["id"], runden[0]["version"], d["urteil"], text("begruendung"))
            return {"ok": True}
        raise Eingabefehler("Nicht gefunden")


class Handler(Anfrage):
    server: Bewertung
    server_version = "ENAMS-Bewertung"

    def do_GET(self):
        if fehler := self._zugriff():
            return self._fehler(fehler, 403)
        url = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                return self._seite(SEITE.read_bytes())
            if url.path == "/wasserfall.png":
                return self._senden(200, self.server.wasserfall(q), "image/png")
            if url.path.startswith("/api/helfer/"):
                return self._json(self.server.helfer(url.path.removeprefix("/api/helfer/")))
            if url.path in ("/api/kurven", "/api/spektrum"):
                return self._json(getattr(self.server, url.path.removeprefix("/api/"))(q))
            if url.path in ("/api/uebersicht", "/api/optionen"):
                return self._json(getattr(self.server, url.path.removeprefix("/api/"))())
            return self._fehler("Nicht gefunden", 404)
        except (ValueError, OSError) as fehler:
            return self._fehler(str(fehler))

    def do_POST(self):
        if (daten := self._post_daten()) is None:
            return None
        try:
            return self._json(self.server.speichere(urlparse(self.path).path.removeprefix("/api/"), daten))
        except (TypeError, ValueError) as fehler:
            return self._fehler(str(fehler))
