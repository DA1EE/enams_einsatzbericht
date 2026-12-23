"""Lesender Zugriff auf die Gerätedatenbank ENAMSpublic (MariaDB auf dem ENAMS-Gerät).

Befunde aus Station 332 (04.12.2026), die hier umgesetzt sind:
- Spektren sind 32-Bit-Float, Little Endian, bereits kalibriert in dBm an 50 Ohm je Bin.
  Feldstärke in dBµV/m = Wert + 90 + 10*log10(50) = Wert + 106,99 dB.
- M_Start liegt in UTC-Sicht 1 h vor der echten Messzeit. Die echte Messzeit kommt aus M_Times
  (Unix-Zeit); M_Start dient nur als Schlüssel. Der Versatz wird je Datensatz berechnet.
- CAL_DATE = 2019-10-01 10:00:00 ist der Standardwert und bedeutet "unbekannt".
- Frequenzachse: gleichmäßig von F_Lower bis F_Upper (Bin_Count Werte), genau wie in der CSV des Geräts. BIN_Width ist
  gerundet (305,176 statt 305,1727 Hz); F_Lower + n·BIN_Width läge am oberen Ende um 1 Bin daneben, bei Peak
  (Peak_Bin_Width 9.765,62 Hz, Abstand tatsächlich 9.801,5 Hz) um rund 113 kHz.
"""
from __future__ import annotations
import datetime as dt, math, re
import numpy as np
from ..modell import Spektren

DBM_ZU_DBUV = 90.0 + 10 * math.log10(50.0)  # 106,99 dB, physikalische Umrechnung dBm (50 Ohm) -> dBµV
CAL_DATE_DEFAULT = dt.datetime(2019, 10, 1, 10, 0, 0)

SPALTEN_MESSUNG = [
    "DEV_ID", "LOC_ID", "LOC_GEO", "M_Start", "M_Times", "M_Duration", "R_VERS", "P_VERS", "DAT_TYP",
    "BIN_Width", "Bin_Count", "F_Lower", "F_Upper", "F_Switch", "B_Switch", "Segment_Duplicates",
    "FFT_Window", "Noise_Bandwidth", "Eval_Type", "Sample_Rate", "STFFT_Length", "Overlap", "Samples_Per_FFT",
    "Peak_Bin_Width", "Peak_Bin_Count", "Peak_F_Lower", "Peak_F_Upper", "Peak_Type", "Peak_Window",
    "CPU_Temp", "V_Antenna", "Temp_Outside", "Humidity", "Air_Pressure", "Free_MB_SHM", "Free_Memory", "CRC",
    "PowerSpectrum_RMS", "PowerSpectrum_Peak",
]
# Für den Bericht (Abschnitte 5 und 6) ohne die großen Spektren; LOC_GEO bewusst nicht (genauer Standort).
SPALTEN_GERAET = ["M_Start", "M_Times", "R_VERS", "P_VERS", "CPU_Temp", "V_Antenna", "Temp_Outside", "Humidity", "Air_Pressure"]
UMWELT_FELDER = ["Temp_Outside", "Humidity", "Air_Pressure", "V_Antenna", "CPU_Temp"]
META_FELDER = ["R_VERS", "P_VERS", "DAT_TYP", "FFT_Window", "Noise_Bandwidth", "Eval_Type", "Sample_Rate",
               "STFFT_Length", "Overlap", "Samples_Per_FFT", "Peak_Type", "Peak_Window", "CPU_Temp", "V_Antenna",
               "Temp_Outside", "Humidity", "Air_Pressure", "Free_MB_SHM", "Free_Memory", "LOC_ID", "LOC_GEO", "CRC"]


# ---------- Verbindung und Schema ----------

def verbinde(cfg: dict):
    """Schreibgeschützte Verbindung. Zugangsdaten stehen nie im Repository."""
    import pymysql  # erst hier, damit der CSV-Weg ohne Datenbanktreiber läuft
    c = cfg["database"]; z = c["access"]  # Zugangsdaten aus config.local.json oder Umgebungsvariablen
    if not (z.get("host") and z.get("user")):
        raise RuntimeError("Datenbankzugang fehlt – in config.local.json eintragen")
    conn = pymysql.connect(host=z["host"], port=int(z.get("port", 3306)), user=z["user"],
                           password=z.get("password", ""), database=c["database"], autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        # Bewusst KEIN 'SET time_zone': M_Start wird nur als Schlüssel genutzt, die Messzeit kommt aus M_Times.
    return conn


def pruefe_schema(conn, datenbank: str, tabelle: str, erwartet: list[str]) -> list[str]:
    """Liefert fehlende Spalten (leer = Schema passt). Wird beim Start und vor jedem Import ausgeführt."""
    with conn.cursor() as cur:
        cur.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                    (datenbank, tabelle))
        vorhanden = {r[0] for r in cur.fetchall()}
    return [s for s in erwartet if s not in vorhanden]


# ---------- Dekodierung (rein, ohne Datenbankverbindung testbar) ----------

def blob_zu_float32(b: bytes, anzahl: int | None = None) -> np.ndarray:
    if len(b) % 4:
        raise ValueError(f"Blob-Länge {len(b)} ist kein Vielfaches von 4")
    a = np.frombuffer(b, "<f4").astype(np.float64)
    if anzahl is not None and len(a) != anzahl:
        raise ValueError(f"Blob hat {len(a)} Werte, erwartet {anzahl}")
    return a


def messzeit_aus_mtimes(m_times) -> dt.datetime:
    """Erste Unix-Zeit aus M_Times (gespeichert als Text einer Python-Liste) = tatsächlicher Messbeginn in UTC."""
    text = m_times.decode("utf-8", "replace") if isinstance(m_times, (bytes, bytearray)) else str(m_times)
    zahl = re.search(r"\d{9,}\.?\d*", text)
    if not zahl:
        raise ValueError("M_Times enthält keine Unix-Zeit")
    t = dt.datetime.fromtimestamp(float(zahl.group()), dt.timezone.utc)
    return t.replace(second=0, microsecond=0)  # auf Rasterminute


def _m_start(wert) -> dt.datetime:
    return wert if isinstance(wert, dt.datetime) else dt.datetime.fromisoformat(str(wert))


def dekodiere_zeitversatz(rec: dict) -> dict:
    """Echte Messzeit (M_Times), Schlüssel M_Start und deren Abstand in Minuten."""
    messzeit, m_start = messzeit_aus_mtimes(rec["M_Times"]), _m_start(rec["M_Start"])
    return {"messzeit_utc": messzeit, "M_Start": m_start,
            "versatz_mstart_min": round((messzeit.replace(tzinfo=None) - m_start).total_seconds() / 60)}


def _zahl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return x


def dekodiere_messung(rec: dict) -> dict:
    """Eine Zeile aus aligneddata in Frequenzachsen, Feldstärken (dBµV/m) und Metadaten umwandeln."""
    n_rms, n_pk = int(rec["Bin_Count"]), int(rec["Peak_Bin_Count"])
    rms = blob_zu_float32(rec["PowerSpectrum_RMS"], n_rms) + DBM_ZU_DBUV
    pk = blob_zu_float32(rec["PowerSpectrum_Peak"], n_pk) + DBM_ZU_DBUV
    f_rms = np.linspace(float(rec["F_Lower"]), float(rec["F_Upper"]), n_rms)          # wie die CSV des Geräts
    f_pk = np.linspace(float(rec["Peak_F_Lower"]), float(rec["Peak_F_Upper"]), n_pk)
    zeit = dekodiere_zeitversatz(rec)
    messzeit = zeit["messzeit_utc"]
    meta = {k: _zahl(rec.get(k)) for k in META_FELDER}
    meta.update(zeit)
    return {"station": int(rec["DEV_ID"]), "messzeit_utc": messzeit, "f_rms": f_rms, "rms_dbuvm": rms,
            "bin_breite": float(rec["BIN_Width"]), "f_peak": f_pk, "peak_dbuvm": pk,
            "peak_bin_breite": float(rec["Peak_Bin_Width"]), "meta": meta}


def _messwert(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _version(x) -> str | None:
    if x is None or str(x).strip() == "":
        return None
    return x.isoformat() if isinstance(x, (dt.date, dt.datetime)) else str(x).strip()


def dekodiere_geraetedaten(rec: dict) -> dict:
    """Software-Versionen und Umweltdaten einer Messung (Zeile aus aligneddata, nur SPALTEN_GERAET)."""
    return {"messzeit_utc": messzeit_aus_mtimes(rec["M_Times"]), "R_VERS": _version(rec.get("R_VERS")),
            "P_VERS": _version(rec.get("P_VERS")), **{k: _messwert(rec.get(k)) for k in UMWELT_FELDER}}


def zu_spektren(dekodiert: list[dict], art: str = "RMS") -> Spektren:
    """Mehrere dekodierte Messungen zu einer Spektren-Matrix zusammenfassen (zeitlich sortiert)."""
    d = sorted(dekodiert, key=lambda x: x["messzeit_utc"])
    key_f, key_v, key_b = ("f_rms", "rms_dbuvm", "bin_breite") if art == "RMS" else ("f_peak", "peak_dbuvm", "peak_bin_breite")
    return Spektren(station=d[0]["station"], art=art, frequenzen_hz=d[0][key_f],
                    zeiten_utc=[x["messzeit_utc"] for x in d], werte_dbuvm=np.column_stack([x[key_v] for x in d]),
                    bin_breite_hz=d[0][key_b], quelle="datenbank", meta=[x["meta"] for x in d])


# ---------- Abfragen ----------

def stationen(conn, cfg: dict) -> list[int]:
    """Stationen (DEV_ID) in der Tabelle der Messungen; auf einem Gerät genau eine."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT DEV_ID FROM {cfg['database']['table_measurements']}")
        return sorted(int(r[0]) for r in cur.fetchall())


def lese_messungen(conn, cfg: dict, station: int, von_utc: dt.datetime, bis_utc: dt.datetime) -> list[dict]:
    """Messungen eines Zeitraums. Weil M_Start versetzt sein kann, wird großzügig abgefragt
    und anschließend nach der echten Messzeit (M_Times) gefiltert."""
    t = cfg["database"]["table_measurements"]
    puffer = dt.timedelta(hours=3)
    sql = f"SELECT {', '.join(SPALTEN_MESSUNG)} FROM {t} WHERE DEV_ID=%s AND M_Start >= %s AND M_Start < %s ORDER BY M_Start"
    with conn.cursor() as cur:
        cur.execute(sql, (station, (von_utc - puffer).replace(tzinfo=None), (bis_utc + puffer).replace(tzinfo=None)))
        zeilen = [dict(zip(SPALTEN_MESSUNG, r)) for r in cur.fetchall()]
    out = [dekodiere_messung(z) for z in zeilen]
    return [m for m in out if von_utc <= m["messzeit_utc"] < bis_utc]


def lese_zeitversatz(conn, cfg: dict, station: int, von_utc: dt.datetime, bis_utc: dt.datetime) -> list[dict]:
    """Versatz zwischen M_Start und echter Messzeit je Messung, ohne Spektren; Filter wie bei lese_messungen."""
    t, puffer = cfg["database"]["table_measurements"], dt.timedelta(hours=3)
    with conn.cursor() as cur:
        cur.execute(f"SELECT M_Start, M_Times FROM {t} WHERE DEV_ID=%s AND M_Start >= %s AND M_Start < %s ORDER BY M_Start",
                    (station, (von_utc - puffer).replace(tzinfo=None), (bis_utc + puffer).replace(tzinfo=None)))
        zeilen = [dekodiere_zeitversatz(dict(zip(("M_Start", "M_Times"), r))) for r in cur.fetchall()]
    return sorted((z for z in zeilen if von_utc <= z["messzeit_utc"] < bis_utc), key=lambda z: z["messzeit_utc"])


def lese_rms(conn, cfg: dict, station: int, m_start: list[dt.datetime]) -> dict[dt.datetime, np.ndarray]:
    """RMS-Spektren (dBµV/m je Bin) einzelner Messungen nach ihrem Schlüssel M_Start: Messzeit -> Werte."""
    if not m_start:
        return {}
    felder = ("M_Times", "Bin_Count", "PowerSpectrum_RMS")
    platz = ", ".join(["%s"] * len(m_start))
    with conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(felder)} FROM {cfg['database']['table_measurements']} "
                    f"WHERE DEV_ID=%s AND M_Start IN ({platz})", (station, *m_start))
        return {messzeit_aus_mtimes(z): blob_zu_float32(b, int(n)) + DBM_ZU_DBUV for z, n, b in cur.fetchall()}


def kalibrierdatum(wert) -> dt.datetime | None:
    """CAL_DATE als Datum; der Standardwert 2019-10-01 10:00:00 bedeutet „unbekannt“ (None)."""
    cal = wert if isinstance(wert, dt.datetime) else dt.datetime.fromisoformat(str(wert))
    return None if cal == CAL_DATE_DEFAULT else cal


def dekodiere_kalibrierung(rec: dict) -> dict:
    k = {"station": int(rec["DEV_ID"]), "kalibrierdatum_utc": kalibrierdatum(rec["CAL_DATE"]),
         "band_trennung_hz": float(rec["F_12"]), "bin_breite_hz": float(rec["BIN_WID"])}
    for band in ("1", "2"):
        n = int(rec[f"BIN_ANZ_{band}"])
        k[f"f_{band}"] = float(rec[f"F_UG_{band}"]) + k["bin_breite_hz"] * np.arange(n)
        k[f"CAL_{band}"] = blob_zu_float32(rec[f"CAL_{band}"], n)
        k[f"AKF_{band}"] = blob_zu_float32(rec[f"AKF_{band}"], n)
    return k


def lese_kalibrierung(conn, cfg: dict, station: int) -> dict | None:
    """Neuester Kalibrierdatensatz einer Station; dient im Bericht der Nachweisführung
    (die Korrekturen sind in den Spektren bereits angewendet)."""
    t = cfg["database"]["table_calibration"]
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {t} WHERE DEV_ID=%s ORDER BY CAL_DATE DESC LIMIT 1", (station,))
        r = cur.fetchone()
        if not r:
            return None
        return dekodiere_kalibrierung(dict(zip([d[0] for d in cur.description], r)))


def lese_kalibrierdatum(conn, cfg: dict, station: int) -> dict:
    """Nur CAL_DATE des neuesten Kalibrierdatensatzes: {"vorhanden": bool, "datum": datetime | None (unbekannt)}."""
    t = cfg["database"]["table_calibration"]
    with conn.cursor() as cur:
        cur.execute(f"SELECT CAL_DATE FROM {t} WHERE DEV_ID=%s ORDER BY CAL_DATE DESC LIMIT 1", (station,))
        r = cur.fetchone()
    return {"vorhanden": False, "datum": None} if not r else {"vorhanden": True, "datum": kalibrierdatum(r[0])}


def lese_geraetedaten(conn, cfg: dict, station: int, von_utc: dt.datetime, bis_utc: dt.datetime) -> list[dict]:
    """Software-Versionen und Umweltdaten eines Zeitraums ohne Spektren (wenige Bytes je Messung);
    Filter nach der echten Messzeit wie bei lese_messungen."""
    t = cfg["database"]["table_measurements"]
    puffer = dt.timedelta(hours=3)
    sql = f"SELECT {', '.join(SPALTEN_GERAET)} FROM {t} WHERE DEV_ID=%s AND M_Start >= %s AND M_Start < %s ORDER BY M_Start"
    with conn.cursor() as cur:
        cur.execute(sql, (station, (von_utc - puffer).replace(tzinfo=None), (bis_utc + puffer).replace(tzinfo=None)))
        zeilen = [dekodiere_geraetedaten(dict(zip(SPALTEN_GERAET, r))) for r in cur.fetchall()]
    return [z for z in zeilen if von_utc <= z["messzeit_utc"] < bis_utc]
