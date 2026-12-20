"""Glossar des Berichts (Anhang E, Architektur 7g): laden und Begriffe im Berichtstext verlinken.

Die Begriffe stehen in vorlage/glossar.yaml (Teil der Vorlage). verlinken() setzt im fertigen HTML um das erste
Vorkommen eines Begriffs je Abschnitt (<section>) eine Sprungmarke zur Erklärung im Glossar; im Bericht zeigt sie in
das Anhang-Dokument (ziel = dessen Datei), dort auf das eigene Glossar. Die Erklärung steht
zusätzlich im Attribut data-erklaerung; die HTML-Fassung zeigt sie beim Darüberfahren mit der Maus an (CSS, nur
Bildschirm), im PDF bleibt die Sprungmarke.

Nicht verlinkt wird in Überschriften, Tabellenköpfen, Inhaltsverzeichnis, vorhandenen Links, Dateinamen und
Prüfsummen (.mono, code) und im Glossar selbst. Gesucht wird der Begriff und seine Formen (Feld formen,
z. B. Plural), groß-/kleinschreibungsgenau und nur als ganzes Wort.
"""
from __future__ import annotations
import html as html_mod
import re
from html.parser import HTMLParser
from pathlib import Path
import yaml

PFAD = Path(__file__).parent / "vorlage" / "glossar.yaml"
FELDER = {"begriff", "erklaerung", "formen"}
OHNE_VERLINKUNG = {"a", "h1", "h2", "h3", "h4", "h5", "h6", "th", "nav", "code", "pre", "title", "style", "script", "dt"}
OHNE_VERLINKUNG_KLASSEN = {"mono"}
LEERE_ELEMENTE = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_UMLAUTE = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "Ä": "a", "Ö": "o", "Ü": "u"})
_ANKER_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "µ": "mu"})


def anker(begriff: str) -> str:
    """Sprungmarke eines Begriffs, z. B. „dB über Rural“ -> begriff-db-ueber-rural."""
    return "begriff-" + re.sub(r"[^a-z0-9]+", "-", begriff.lower().translate(_ANKER_UMLAUTE)).strip("-")


def lade(pfad: Path = PFAD) -> list[dict]:
    """Einträge alphabetisch nach Begriff (Umlaute wie ihr Grundbuchstabe), je mit anker und formen."""
    eintraege = yaml.safe_load(Path(pfad).read_text(encoding="utf-8")) or []
    for e in eintraege:
        texte = [e.get("begriff"), e.get("erklaerung")]
        formen = e.get("formen", [])
        if (not {"begriff", "erklaerung"} <= set(e) <= FELDER or not all(isinstance(t, str) and t.strip() for t in texte)
                or not isinstance(formen, list) or not all(isinstance(f, str) and f.strip() for f in formen)):
            raise ValueError(f"{pfad}: Eintrag braucht begriff und erklaerung als Text, formen optional als Liste: {e}")
    out = [{**e, "formen": [e["begriff"], *e.get("formen", [])], "anker": anker(e["begriff"])} for e in eintraege]
    doppelt = {a for a in (e["anker"] for e in out) if [x["anker"] for x in out].count(a) > 1}
    if doppelt:
        raise ValueError(f"{pfad}: Begriffe ergeben dieselbe Sprungmarke: {', '.join(sorted(doppelt))}")
    return sorted(out, key=lambda e: e["begriff"].lower().translate(_UMLAUTE))


class _Verlinker(HTMLParser):
    def __init__(self, glossar: list[dict], ziel: str = ""):
        super().__init__(convert_charrefs=False)
        self.ziel = html_mod.escape(ziel, quote=True)
        self.form_zu = {html_mod.escape(f, quote=False): e for e in glossar for f in e["formen"]}
        formen = sorted(self.form_zu, key=len, reverse=True)                   # längste Form zuerst
        self.muster = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, formen)) + r")(?![\w-])") if formen else None
        self.out: list[str] = []
        self.stapel: list[tuple[str, bool]] = []                               # (Tag, sperrt Verlinkung)
        self.im_body = False
        self.verlinkt: set[str] = set()                                        # Anker, die im Abschnitt schon verlinkt sind

    def _gesperrt(self) -> bool:
        return not self.im_body or any(s for _, s in self.stapel)

    def handle_starttag(self, tag, attrs):
        self.out.append(self.get_starttag_text())
        a = dict(attrs)
        if tag == "body":
            self.im_body = True
        if tag == "section":
            self.verlinkt = set()
        if tag in LEERE_ELEMENTE:
            return
        sperrt = (tag in OHNE_VERLINKUNG or bool(OHNE_VERLINKUNG_KLASSEN & set((a.get("class") or "").split()))
                  or a.get("id") == "glossar")
        self.stapel.append((tag, sperrt))

    def handle_startendtag(self, tag, attrs):
        self.out.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        self.out.append(f"</{tag}>")
        if tag == "body":
            self.im_body = False
        for i in range(len(self.stapel) - 1, -1, -1):                          # nicht geschlossene Elemente mit schließen
            if self.stapel[i][0] == tag:
                del self.stapel[i:]
                break

    def handle_data(self, data):
        if self.muster is None or self._gesperrt():
            self.out.append(data)
            return
        self.out.append(self.muster.sub(self._link, data))

    def _link(self, m: re.Match) -> str:
        e = self.form_zu[m.group(1)]
        if e["anker"] in self.verlinkt:
            return m.group(0)
        self.verlinkt.add(e["anker"])
        erklaerung = html_mod.escape(e["erklaerung"], quote=True)
        return f'<a class="begriff" href="{self.ziel}#{e["anker"]}" data-erklaerung="{erklaerung}">{m.group(1)}</a>'

    def handle_entityref(self, name): self.out.append(f"&{name};")
    def handle_charref(self, name): self.out.append(f"&#{name};")
    def handle_comment(self, data): self.out.append(f"<!--{data}-->")
    def handle_decl(self, decl): self.out.append(f"<!{decl}>")
    def handle_pi(self, data): self.out.append(f"<?{data}>")
    def unknown_decl(self, data): self.out.append(f"<![{data}]>")


def verlinken(html: str, glossar: list[dict], ziel: str = "") -> str:
    """Erstes Vorkommen jedes Glossarbegriffs je Abschnitt als Sprungmarke mit Erklärung (data-erklaerung).
    ziel: Datei mit dem Glossar (Bericht: das Anhang-Dokument); leer = Glossar im selben Dokument."""
    v = _Verlinker(glossar, ziel)
    v.feed(html)
    v.close()
    return "".join(v.out)
