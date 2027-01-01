"""Descriptions of the findings: the only place with their wording (Architektur 7i).

A helper detects and supplies values; a function of this module, one per kind of finding, puts them into words. It lists the
points of the description once (Punkt). beschreibung() builds both forms of it from this list: the outline for the table of
patterns (Merkmal.gliederung) and the running text for all other places (Merkmal.text). The two may differ in wording: the
running text also names the time ranges, which have their own column in the table.

A changed sentence therefore changes neither a helper nor its version, and the stored results of the comb search stay valid.
"""
from __future__ import annotations
import datetime as dt
from dataclasses import dataclass
from .frequenzliste import BEWERTUNGEN, Eintrag
from .zeitreihen import z

UTC = dt.timezone.utc
GRUND = {"datenende": "Ende der Daten", "datenbeginn": "Beginn der Daten", "funkbetrieb": "Funkbetrieb", "datenluecke": "Datenlücke"}


@dataclass(frozen=True)
class Punkt:
    """One point of a description. unter: sub-points of the outline, empty ones are left out.
    satz: wording in the running text if it differs ("" = not mentioned there); mit: what connects it with the text before."""
    text: str                                  # point of the outline; "" = only in the running text
    unter: tuple[str, ...] = ()
    satz: str | None = None
    mit: str = "; "


def beschreibung(*punkte: Punkt | None) -> dict:
    """Fields text and gliederung of a finding from its points; None = point left out."""
    text = ""
    for p in filter(None, punkte):
        satz = p.text if p.satz is None else p.satz
        text += (p.mit if text and satz else "") + satz
    return {"text": text, "gliederung": [{"text": p.text, "unter": [u for u in p.unter if u]} for p in filter(None, punkte) if p.text]}


def nur_satz(text: str) -> dict:
    """Description without an outline."""
    return beschreibung(Punkt("", satz=text))


# ---------- parts of several descriptions ----------

def _uhrzeiten(spans: list[tuple[dt.datetime, dt.datetime]]) -> str:
    return ", ".join(f"{a:%H:%M}–{b:%H:%M}" for a, b in spans)


def _bis(von: dt.datetime, bis: dt.datetime) -> str:
    """End of a time range whose beginning is named with its date."""
    return f"{bis:%H:%M}" if bis.date() == von.date() else f"{bis:%d.%m. %H:%M}"


def _viele_zeiten(spans: list[tuple[dt.datetime, dt.datetime]]) -> str:
    return f"{len(spans)} Zeitbereiche zwischen {spans[0][0]:%d.%m. %H:%M} und {spans[-1][1]:%d.%m. %H:%M} UTC"


def _p(p: float) -> str:
    """Probability with its relation sign."""
    return "< 0,001" if p < 0.001 else f"= {z(p, 3)}"


def _differenz(db: float) -> str:
    """Change of a level with its sign."""
    return ("+" if db > 0 else "") + z(db)


def _mhz(bereich: dict, n: int = 2) -> str:
    return f"{z(bereich['von_mhz'], n)}–{z(bereich['bis_mhz'], n)} MHz"


def kamm_abstand(kamm: dict) -> str:
    """Wording for a reference to a comb; merkmale.verweise_einsetzen appends the number of its finding."""
    return z(kamm["abstand_khz"], 3) + " kHz Abstand"


def merkmal_nummern(nummern: list[int]) -> str:
    return f"{'Merkmal' if len(nummern) == 1 else 'Merkmale'} {', '.join(map(str, nummern))}"


def doppelmeldung(nummern: list[int], was: str) -> Punkt:
    """Point added to a second report of the same source (stoerbilder.verknuepfe_doppelmeldungen)."""
    return Punkt(f"Doppelmeldung: vermutlich derselbe Störer wie {merkmal_nummern(nummern)} ({was})")


# ---------- plausibility checks ----------

def systematische_luecke(spans: list, tage: int) -> dict:
    return nur_satz(f"Systematische Lücke {_uhrzeiten(spans[:1])} UTC an {len(spans)} von {tage} Tagen")


def luecke(span: tuple) -> dict:
    return nur_satz(f"Keine Messungen {_uhrzeiten([span])} UTC (Ausfall)")


def nicht_abgerufen(span: tuple, abgerufen) -> dict:
    return nur_satz(f"Messungen {_uhrzeiten([span])} UTC noch nicht abgerufen (Tagesdatei von {abgerufen:%H:%M} UTC)")


def geraetefehler(spans: list) -> dict:
    return nur_satz(f"DCF77-Träger und Rauschen gemeinsam eingebrochen → Antenne/Empfänger gestört, ungültig ({_uhrzeiten(spans)} UTC)")


def referenzsender_aus(spans: list) -> dict:
    return nur_satz(f"DCF77-Träger fehlt bei normalem Rauschen → Sender vermutlich abgeschaltet ({_uhrzeiten(spans)} UTC)")


def bandbreitenabweichung(spans: list, schwelle_db: float) -> dict:
    return nur_satz(f"DCF77 bei 9,15 kHz > {schwelle_db:.0f} dB über 1,52 kHz → Breitbandstörer oder moduliertes Signal im Fenster "
                    f"({_uhrzeiten(spans)} UTC)")


def zeitversatz(minuten: float) -> dict:
    return nur_satz(f"Versatz M_Start springt auf {int(minuten)} min")


def kalibrierung(abweichung_db: float) -> dict:
    return nur_satz(f"CSV und Datenbank weichen um bis zu {abweichung_db:.2f} dB ab")


def standort_unbekannt(ersatz: str) -> dict:
    return nur_satz(f"Keine Standortdaten – Sonnenstand und Wetter für Ersatzstandort {ersatz}")


# ---------- raster ----------

def _kammabstand(w: dict) -> str:
    abstand = z(w["abstand_khz"], 3) + " kHz"
    if w["abstand_max_khz"] - w["abstand_min_khz"] >= 0.001:
        abstand += f" ({z(w['abstand_min_khz'], 3)}–{z(w['abstand_max_khz'], 3)})"
    return abstand


def _kammzeiten(spans: list) -> str:
    if len(spans) > 3:
        return _viele_zeiten(spans)
    return ", ".join(f"{a:%d.%m. %H:%M}–" + (f"{b:%H:%M}" if a.date() == (b - dt.timedelta(seconds=1)).date() else f"{b:%d.%m. %H:%M}")
                     for a, b in spans) + " UTC"


def _messungen_an_tagen(w: dict) -> str:
    return f"{w['messungen']} Messungen an {w['tage']} {'Tag' if w['tage'] == 1 else 'Tagen'}"


def bekanntes_raster(name: str, w: dict, spans: list) -> dict:
    return nur_satz(f"{name}: Raster {_kammabstand(w)}, {w['zaehne_median']} Linien, {_mhz(w, 3)} "
                    f"({_messungen_an_tagen(w)}; {_kammzeiten(spans)})")


def _drift(w: dict, p: dict) -> str:
    """A clock without a quartz drifts, outdoors with the temperature. Empty for a comb with a fixed spacing."""
    if w.get("drift_prozent", 0) < p["drift_min_percent"]:
        return ""
    rho = w.get("temperatur_korrelation") or 0
    folgt = f" und folgt der Außentemperatur (Rangkorrelation {z(rho, 2)})" if abs(rho) >= p["temperature_min_correlation"] else ""
    return f"Abstand wandert um bis zu {z(w['drift_prozent'])} %{folgt}, vermutlich freilaufender Schaltregler{' im Freien' if folgt else ''}"


def kamm(w: dict, spans: list, p: dict) -> dict:
    """w: key figures and fixed fields of the finding, p: parameters of the helper raster."""
    messungen = _messungen_an_tagen(w)
    n = w.get("messungen_nicht_erkannt")
    zusatz = (f"in {n} weiteren {'Messung' if n == 1 else 'Messungen'} nicht erkannt, Linien aber sichtbar",) if n else ()
    wo = "außerhalb der Amateurfunkbänder, nicht relevant" if w.get("relevant") is False else \
        f"Amateurfunkbänder {', '.join(b['band'] for b in w['bereiche'])}" if w.get("bereiche") else ""
    q = w.get("quelle")
    return beschreibung(
        Punkt(f"Linien im Abstand {_kammabstand(w)}"),
        Punkt(f"{w['zaehne_median']} Linien, je {z(w['breite_khz'])} kHz breit, {_mhz(w, 3)}", mit=", "),
        Punkt(f"{z(w['anhebung_db'], 1)} dB über Rauschboden", mit=", "),
        Punkt(messungen, zusatz, f"({'; '.join(x for x in (messungen, _kammzeiten(spans), *zusatz) if x)})", " "),
        Punkt(wo) if wo else None,
        Punkt(drift) if (drift := _drift(w, p)) else None,
        Punkt(f"passt zu {q['name']} ({q['linien_passend']} von {q['linien']} Linien)") if q else None)


# ---------- dauertraeger ----------
# A line x: frequency f_hz, elevation hub_db, share of the measurements anteil, amateur band im_band, all its entries of the
# frequency list (liste) and the one that counts (eintrag, None = not in the list).

def _traeger(x: dict) -> str:
    return f"{z(x['f_hz'] / 1e3, 1)} kHz (+{z(x['hub_db'])} dB{', ' + x['eintrag'].bezeichnung if x['eintrag'] else ''})"


def _einordnung(e: Eintrag | None, geprueft: bool) -> str:
    """Result of the frequency list for a line in an amateur band; geprueft: there is a frequency list."""
    if not geprueft:
        return "Störer-Kandidat, Frequenz gegen Listen prüfen"
    if e is None:
        return "nicht in der Frequenzliste, Störer-Kandidat"
    return f"laut Frequenzliste {e.bezeichnung} ({e.dienst}), {BEWERTUNGEN[e.bewertung]}" + (", Störer-Kandidat" if e.auffaellig else "")


def dauertraeger(band: str, x: dict, geprueft: bool, relevant: bool) -> dict:
    f = f"{z(x['f_hz'] / 1e3, 2)} kHz"
    return beschreibung(
        Punkt(f"{band}: {f}", satz=f"{band}: Dauerträger auf {f}"),
        Punkt(f"{z(x['hub_db'])} dB über dem Rauschboden, in {round(x['anteil'] * 100)} % der Messungen", mit=", "),
        Punkt(_einordnung(x["eintrag"], geprueft) + ("" if relevant else "; Nutzsignal, nicht relevant"), mit=" – "))


def dauertraeger_auf_kamm(linien: list[dict], baender: list[str], kamm: dict) -> dict:
    mehrere = len(linien) > 1
    satz = (f"{f'{len(linien)} ' if mehrere else ''}Dauerträger in Amateurfunkbändern ({', '.join(baender)}) "
            f"{'sind Linien' if mehrere else 'ist eine Linie'} des Kamms mit {kamm_abstand(kamm)}")
    je_band = [(f"{b}: " if len(baender) > 1 else "") + ", ".join(_traeger(x) for x in linien if x["im_band"] == b) for b in baender]
    return beschreibung(Punkt(satz + ":", tuple(je_band), f"{satz}: {'; '.join(je_band)}"), Punkt("kein eigener Störer", mit=" – "))


def weitere_dauertraeger(linien: list[dict], baender: list[str] | None, kaemme: list[dict], geprueft: bool, zulaessig: int,
                         auffaellig: list[dict], ohne_eintrag: list[dict]) -> dict:
    """Lines (strongest first) summarised in one finding: further ones in the amateur bands baender, or None = outside of them."""
    def frequenzen(ys):
        return ", ".join(z(y["f_hz"] / 1e3, 1) for y in ys[:10]) + (" …" if len(ys) > 10 else "")
    wo = (f"{len(linien)} Dauerträger außerhalb der Amateurfunk- und Rundfunkbänder" if baender is None else
          f"{len(linien)} weitere Dauerträger in Amateurfunkbändern ({', '.join(baender)})")
    staerkste = [_traeger(x) for x in linien[:10]]
    if geprueft:
        teile = ([f"{zulaessig} zulässiger Nutzung zugeordnet"] if zulaessig else []) \
            + ([f"{len(auffaellig)} auffällig ({frequenzen(auffaellig)} kHz)"] if auffaellig else []) \
            + ([f"{len(ohne_eintrag)} ohne Eintrag ({frequenzen(ohne_eintrag)} kHz)"] if ohne_eintrag else [])
        fazit = "Nutzsignal oder Störer" if auffaellig or ohne_eintrag else "nach Frequenzliste Nutzsignale"
        liste = Punkt("Frequenzliste:", tuple(teile), f"Frequenzliste: {', '.join(teile)} – {fazit}", " – ")
    else:
        liste = Punkt("Nutzsignal oder Störer, Gegenprobe mit Frequenzlisten", mit=" – ")
    mehr = len(linien) > 10
    return beschreibung(
        Punkt(wo + (", nicht relevant" if baender is None else ""), satz=wo),
        Punkt("die stärksten:", (*staerkste, "…" if mehr else ""), f"die stärksten: {', '.join(staerkste)}{' …' if mehr else ''}", ", "),
        liste, *(Punkt(f"{c['linien']} davon auf dem Kamm mit {kamm_abstand(c)}") for c in kaemme),
        Punkt("", satz="nicht relevant") if baender is None else None)


# ---------- aenderung ----------

def geschalteter_stoerer(w: dict, von: dt.datetime, bis: dt.datetime) -> dict:
    bereiche = w["bereiche"]
    einzeln = [f"{_mhz(b)} +{z(b['anstieg_db'])} dB" for b in bereiche[:6]]
    weitere = f"und {len(bereiche) - 6} weitere Bereiche" if len(bereiche) > 6 else ""
    anzahl = f"{len(bereiche)} {'Bereich' if len(bereiche) == 1 else 'Bereiche'}:"
    umfang = f"{anzahl} {', '.join(einzeln)}{' ' + weitere if weitere else ''}"
    db, beginn, ende = f"schlagartig um bis zu {z(w['anstieg_max_db'])} dB", f"{w['wochentag']} {von:%d.%m. %H:%M}", _bis(von, bis)
    if w.get("ende_offen"):
        danach = ("" if w["ende_grund"] == "datenende" else "danach ") + GRUND[w["ende_grund"]]
        offen = "ein Abfall ist nicht beobachtet"
        verlauf = [Punkt(f"Pegel steigt {db}"), Punkt(f"{offen} ({danach})", satz=offen, mit=", ")]
        zeit = f"{beginn} UTC bis mindestens {ende} UTC, {danach}; "
    elif w.get("beginn_offen"):
        davor = ("" if w["beginn_grund"] == "datenbeginn" else "davor ") + GRUND[w["beginn_grund"]]
        offen = "ein Anstieg davor ist nicht beobachtet"
        verlauf = [Punkt(f"Pegel fällt {db}"), Punkt(f"{offen} ({davor})", satz=offen, mit=", ")]
        zeit = f"{beginn} UTC, {davor}, bis {ende} UTC; "
    else:
        verlauf = [Punkt(f"Pegel steigt {db} und geht danach allmählich zurück" if w.get("ende_allmaehlich") else
                         f"Pegel steigt allmählich an und fällt danach {db}" if w.get("beginn_allmaehlich") else
                         f"Pegel steigt {db} und fällt wieder ab")]
        zeit = f"{beginn}–{ende} UTC, "
    perioden = [b for b in bereiche if "periode_khz" in b]
    return beschreibung(
        *verlauf, Punkt(anzahl, (*einzeln, weitere), f"({zeit}{umfang})", " "),
        Punkt(f"Differenzspektrum periodisch mit {z(max(perioden, key=lambda b: b['periode_r'])['periode_khz'], 2)} kHz (Kammspektrum)")
        if perioden else None)


# ---------- linien ----------

def _grundfrequenz(status: str, f0s: list[float], zufall: float, sicher: bool, kamm: bool) -> str:
    """What can be said about the base frequency. f0s: base frequency of each group (Hz), the first one is that of the source;
    sicher, kamm: what proves it, the position of the lines and a comb in a band."""
    if status == "unklar":
        return "keine gemeinsame Grundfrequenz erkennbar"
    prozent = "unter 0,1" if zufall < 0.001 else z(100 * zufall, 1 if zufall < 0.1 else 0)
    chance = f"Zufallswahrscheinlichkeit {prozent} %"
    takt = z(f0s[0] / 1e3, 2) + " kHz"
    if max(f0s) - min(f0s) >= 10:
        takt += f" ({z(min(f0s) / 1e3, 2)}–{z(max(f0s) / 1e3, 2)})"
    if status == "möglich":
        return f"mögliche Grundfrequenz {takt} oder ein ganzzahliger Bruchteil davon ({chance})"
    belege = ([f"die Lage der Linien ({chance})"] if sicher else []) + (["den Kamm im Band"] if kamm else [])
    return f"Grundfrequenz {takt}, gesichert durch {' und '.join(belege)}"


def _linie(l: dict) -> str:
    """Order if known, frequency (its range if the source drifts) and elevation of a line."""
    lo, hi = min(l["f"]) / 1e3, max(l["f"]) / 1e3
    text = f"{z(lo) if hi - lo < 0.05 else f'{z(lo)}–{z(hi)}'} kHz +{z(l['anhebung_db'], 0)} dB"
    return text if l["ordnung"] is None else f"{l['ordnung']}. {text}"


def schaltende_linien(linien: list[dict], spans: list, nachweis: list[dict], status: str, f0s: list[float], zufall: float,
                      sicher: bool) -> dict:
    """nachweis: bands in which the source shows (linien.band_nachweis); the others as in _grundfrequenz."""
    zeit = _viele_zeiten(spans) if len(spans) > 4 else ", ".join(f"{a:%d.%m. %H:%M}–{e:%H:%M}" for a, e in spans) + " UTC"
    deutung = _grundfrequenz(status, f0s, zufall, sicher, any(n["zeitbereiche"] for n in nachweis))
    je_linie = tuple(_linie(l) for l in linien)
    in_baendern = {
        "Kamm nachweisbar in": [f"{_mhz(n)} ({', '.join(n['zeitbereiche'])})" for n in nachweis if n["zeitbereiche"]],
        "Rauschboden schaltet mit in": [f"{_mhz(n)} (+{z(n['gleichlauf_anhebung_db'])} dB; {', '.join(n['gleichlauf_zeitbereiche'])})"
                                        for n in nachweis if n["gleichlauf_zeitbereiche"]]}
    kopf = "Linien im Langwellenbereich schalten gemeinsam"
    felder = "Ordnung, Frequenz, Anhebung" if any(l["ordnung"] for l in linien) else "Frequenz, Anhebung"
    return beschreibung(
        Punkt(kopf, satz=f"{kopf} ({', '.join(je_linie)}; {zeit})"),
        Punkt(deutung[0].upper() + deutung[1:], satz=deutung),
        Punkt(f"Linien ({felder}):", je_linie, ""),
        *(Punkt(f"{x}:", tuple(y), f"{x} {', '.join(y)}") for x, y in in_baendern.items() if y))


# ---------- breitband ----------

def breitbandimpulse(tag: dt.date, impulse: list[dict], hoechstens: int) -> dict:
    """hoechstens: longest duration of an impulse in measurements."""
    was = f"für höchstens {hoechstens} Messungen breitbandig angehoben"
    zeiten = ", ".join(f"{i['von']:%H:%M} (+{z(i['hub_db'])} dB, {round(i['anteil'] * 100)} %)" for i in impulse)
    return beschreibung(
        Punkt(f"Spektrum {was}", satz=f"Spektrum am {tag:%d.%m.} {was}"),
        Punkt("Impulse (UTC, Anhebung, Anteil der Frequenzblöcke):",
              tuple(f"{i['von']:%d.%m. %H:%M} +{z(i['hub_db'])} dB, {round(i['anteil'] * 100)} %" for i in impulse),
              f"{zeiten} UTC (Anteil der Frequenzblöcke)", ": "))


def breitband_ereignis(w: dict, von: dt.datetime, bis: dt.datetime) -> dict:
    umfang = f"über bis zu {round(w['anteil_max'] * 100)} % des Messbereichs angehoben"
    hub = f"Median +{z(w['hub_db'])} dB, {z(w['breite_mhz'])} MHz breit"
    return beschreibung(
        Punkt(f"Rauschboden {umfang}", satz=f"Rauschboden {von:%d.%m. %H:%M}–{_bis(von, bis)} UTC {umfang}"),
        Punkt(hub, satz=f"({hub})", mit=" "),
        Punkt(f"Ereignisform {w['ereignisform']}" + (" – Schaltvorgang?" if w["ereignisform"] == "scharf" else ""), mit=", "),
        None if w["neigung_db_dekade"] is None else Punkt(f"Neigung {z(w['neigung_db_dekade'])} dB/Dekade", mit=", "),
        None if w["gewitter_abstand_km"] is None else
        Punkt(f"Gewitter laut Flughafen-Meldungen ({w['gewitterstunden']} h, nächster meldender Flughafen "
              f"{w['gewitter_abstand_km']} km entfernt)"))


def breitband_neigung(tage: list[dt.date], neigung_db: float, niveau_db: float) -> dict:
    zeitraum = f"{tage[0]:%d.%m.}" + ("" if len(tage) == 1 else f"–{tage[-1]:%d.%m.}")
    return beschreibung(
        Punkt(f"Rauschboden {z(niveau_db)} dB über Rural", satz=f"Rauschboden {zeitraum} {z(niveau_db)} dB über Rural"),
        Punkt(f"fällt zu hohen Frequenzen um {z(abs(neigung_db))} dB je Dekade stärker ab als die Rural-Kurve", mit=" und "),
        Punkt("mögliche Quellen: Schaltnetzteile, LED, Stromleitung", satz="(Schaltnetzteile, LED, Stromleitung?)", mit=" "))


# ---------- bloecke ----------

def breitbandige_aussendung(baender: list[dict]) -> dict:
    """baender: key figures of the findings of this category, one per band. The helper passes one of them, the report all of a
    pattern: one description for all bands."""
    je_band = tuple(f"{b['band']}: in {z(b['anteil_prozent'])} % der Messungen, etwa {b['breite_khz']} kHz breit, "
                    f"{z(b['hub_db'])} dB über dem üblichen Pegel" for b in baender)
    return beschreibung(Punkt("Breite, gleichmäßige Blöcke:", je_band, f"Breite, gleichmäßige Blöcke ({'; '.join(je_band)})"),
                        Punkt("vermutlich ein weit entferntes Überhorizontradar, kein Störer vor Ort", mit=" – "))


def rauschbuckel(w: dict) -> dict:
    von, bis = z(w["von_mhz"], 3), z(w["bis_mhz"], 3)
    return beschreibung(
        Punkt(f"{w['band']}: Rauschboden zwischen {von} und {bis} MHz dauerhaft um {z(w['hub_db'])} dB höher als daneben"),
        Punkt(f"in {w['verdeckt_prozent']} % der Messungen von stärkerem Rauschen verdeckt") if w["verdeckt_prozent"] else None,
        Punkt("vermutlich eine örtliche Quelle", mit=" – "))


# ---------- kanten ----------

def rauschboden_kanten(kanten: list[dict], plateaus: list[dict], notches: list[dict], viele_notches: bool) -> dict:
    """kanten: frequency f_hz and step db."""
    gruppen = {"Plateau": [f"{_mhz(x)} (+{z(x['hub_db'])} dB)" for x in plateaus],
               "Kanten bei": [f"{z(e['f_hz'] / 1e6, 2)} MHz ({'+' if e['db'] > 0 else '−'}{z(abs(e['db']))} dB)" for e in kanten],
               "Notches in": [f"{n['band']} (−{z(n['tiefe_db'])} dB)" for n in notches]}
    gruppen = {x: tuple(y) for x, y in gruppen.items() if y}
    return beschreibung(Punkt("Rauschboden mit scharfen Strukturen"),
                        *(Punkt(f"{x}:" if y[1:] else f"{x} {y[0]}", y if y[1:] else (), f"{x} {', '.join(y)}", "; " if i else ": ")
                          for i, (x, y) in enumerate(gruppen.items())),
                        Punkt("Muster von Powerline (PLC) oder VDSL" if viele_notches else "technische Quelle?", mit=" – "))


# ---------- level of a band: tagesgang, streuung, sprung, eingriffe ----------

def tagesgang_sonne(band: str, w: dict, belegt: bool) -> dict:
    """belegt: the daily pattern is stronger on sunny days, which only photovoltaics explain."""
    zusammenhang = "" if w["r_sonnenschein"] is None else \
        (f"(r = {z(w['r_sonnenschein'], 2)} mit der Sonnenscheindauer an {w['tage_sonnenschein']} Tagen, p {_p(w['p_sonnenschein'])})")
    if belegt:
        staerker, hinweis = f"an sonnigen Tagen stärker {zusammenhang}", "Hinweis auf Photovoltaik"
        folge = Punkt(staerker, (hinweis,), f"{staerker} – {hinweis}")
    else:
        nicht = f"an sonnigen Tagen nicht nachweisbar stärker {zusammenhang}" if zusammenhang else ""
        ausbreitung = "Ausbreitung über die Ionosphäre als Erklärung nicht ausgeschlossen"
        folge = Punkt(ausbreitung, (nicht,), "; ".join(x for x in (nicht, ausbreitung) if x))
    return beschreibung(Punkt(f"{band}: Pegel tagsüber {z(w['tag_minus_nacht_db'])} dB über nachts"),
                        Punkt(f"folgt dem Sonnenstand (r = {z(w['r_sonne'], 2)})", mit=" und "), folge)


def tagesgang_daemmerung(band: str, w: dict) -> dict:
    kante = f"Anstieg als scharfe Kante etwa {w['beginn_nach_sonnenuntergang_min']:+d} min nach Sonnenuntergang"
    an_tagen = f"an {w['tage_mit_kante']} von {w['tage']} Tagen"
    frage = "Beleuchtung mit Dämmerungsschalter?"
    return beschreibung(Punkt(f"{band}: Pegel nachts {z(w['nacht_minus_tag_db'])} dB über tagsüber"),
                        Punkt(kante, (an_tagen,), f"{kante} {an_tagen}"), Punkt(frage, satz=f"({frage})", mit=" "))


def feste_uhrzeiten(band: str, w: dict, absenkung: bool) -> dict:
    """absenkung: active more than half of the day, so the other hours stand out."""
    hoeher = f"{z(w['anstieg_db'])} dB höher als in der übrigen Zeit" + (f" (Absenkung {w['bis']}–{w['von']} Uhr)" if absenkung else "")
    an_tagen = f"an {w['tage_aktiv']} von {w['tage']} Tagen"
    scharf = "mit scharfen Kanten (" + ", ".join(
        f"{name} {ja} von {n}" if n else f"{name} wegen einer Messlücke nicht prüfbar"
        for name, (ja, n) in (("Beginn", w["beginn_scharf"]), ("Ende", w["ende_scharf"]))) + ")"
    return beschreibung(Punkt(f"{band}: täglich {w['von']}–{w['bis']} Uhr Ortszeit"),
                        Punkt(f"{hoeher}, {scharf}", satz=f"{hoeher}, {an_tagen}, {scharf}", mit=" um "), Punkt(an_tagen, satz=""))


def streuung(beginn: dt.datetime, ende: dt.datetime, baender: list[dict], nachts: bool, tag: dt.date | None = None) -> dict:
    """tag: day judged as a whole, None = part of a day. nachts: restless almost only in the dark, not rated as a source."""
    teil = tag is None
    if tag:
        mitternacht = dt.datetime.combine(tag, dt.time(), UTC)
        teil = (beginn, ende) != (mitternacht, mitternacht + dt.timedelta(days=1))
        bis = "24:00" if ende == mitternacht + dt.timedelta(days=1) else f"{ende:%H:%M}"
        wann = f"am {tag:%d.%m.}{f' (Messungen {beginn:%H:%M}–{bis} UTC)' if teil else ''}{' nachts' if nachts else ''}"
    elif beginn.date() == ende.date():
        wann = f"am {beginn:%d.%m.} etwa von {beginn:%H:%M} bis {ende:%H:%M} UTC"
    else:
        wann = f"etwa vom {beginn:%d.%m. %H:%M} bis {ende:%d.%m. %H:%M} UTC"
    liste = tuple(f"{b['band']} {z(b['streuung_db'])} dB statt {z(b['typisch_db'])} dB" for b in baender)
    bezug, zu = ("; Vergleich mit denselben Uhrzeiten anderer Tage", " zu denselben Uhrzeiten") if teil else ("", "")
    return beschreibung(
        Punkt(f"Pegel schwankt stark von Messung zu Messung (Streuung statt typisch{zu}):", liste,
              f"Pegel schwankt {wann} stark von Messung zu Messung ({', '.join(liste)}{bezug})"),
        Punkt("Impuls- oder Lastquelle?", mit=" – "),
        Punkt(f"Nachts sind auf {'diesem Band' if len(baender) == 1 else 'diesen Bändern'} auch natürliche Ursachen möglich, etwa ferne "
              "Gewitter; deshalb nicht als Störer gewertet", mit=" ") if nachts else None)


def pegelsprung(band: str, s: dict) -> dict:
    """s: confirmed step (sprung.stufen)."""
    steigt = s["stufe_db"] > 0
    richtung, db, ab = "steigt" if steigt else "sinkt", f"um {z(abs(s['stufe_db']))} dB", f"ab {s['zeitpunkt']:%d.%m. %H:%M} UTC"
    bis = "bis zum Ende des Zeitraums" if s["bis_ende"] else f"bis {s['bis']:%d.%m. %H:%M} UTC" + (
        ", danach wieder auf dem Pegel davor" if s["zurueck"] else "")
    tage = f"an {round(s['anteil_tage'] * 100)} % der {s['tage_danach']} Tage"
    seit = "Beginn des Zeitraums" if s["seit_beginn"] else f"{s['aktiv'][0][0]:%d.%m. %H:%M} UTC"
    return beschreibung(
        Punkt(f"{band}: Pegel {richtung} {db}", satz=f"{band}: Pegel {richtung} {ab} {db}"),
        Punkt(f"{ab}, bleibt so {bis}", satz=f"bleibt so {bis}", mit=" und "),
        Punkt(tage, satz=f"({tage})", mit=" "),
        None if steigt else
        Punkt(f"Störer vermutlich davor (seit {seit}){' und ab der Rückkehr' if len(s['aktiv']) > 1 else ''} aktiv"),
        Punkt("neues Gerät, Defekt oder Änderung am Messaufbau?" if steigt else "Abschaltung, Reparatur oder Änderung am Messaufbau?",
              mit=" – "))


def eingriff_wirkung(r) -> dict:
    """r: proven reversal (eingriffe.Umkehr)."""
    a, b = r.a, r.b
    if a is b:
        wer = f"Eingriff {a.buchstabe} ({a.geraet} {a.art})"
    elif a.geraet == b.geraet:
        wer = f"Eingriffe {a.buchstabe} und {b.buchstabe} ({a.geraet} {a.art} und wieder {b.art})"
    else:
        wer = f"Eingriffe {a.buchstabe} und {b.buchstabe} ({a.geraet} {a.art}, {b.geraet} {b.art})"
    haupt = r.hauptbereich
    wo = [(_mhz(haupt), haupt["differenz_db"])] + [(x["band"], x["differenz_db"]) for x in r.baender]
    return nur_satz(f"{wer}: Rauschpegel {'sinkt und steigt' if haupt['differenz_db'][0] < 0 else 'steigt und sinkt'} danach wieder, "
                    f"vor allem {', '.join(f'{x} ({_differenz(d1)} und {_differenz(d2)} dB)' for x, (d1, d2) in wo)}; "
                    f"{r.bloecke} Blöcke zu {z(r.block_khz, 0)} kHz mit Umkehr, an {len(r.andere_tage)} anderen Tagen zur selben Uhrzeit "
                    f"höchstens {max(r.andere_tage)}")
