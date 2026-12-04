"""Nach dem Export aus Claude Docs: Bilder auf die Dateien in docs/bilder umstellen.

Der Dateiname steht im Alternativtext, z. B. "Abbildung 4 – ... (wochenvergleich_80m_kw48.png)".
Behandelt beide Formen:
- Markdown-Bild:            ![... (datei.png)](blob/...)
- Platzhalter beim Export:  &#91;image: ... (datei\\_name.png)\\]
Aufruf: python docs/pipeline/bilder_verknuepfen.py docs/architektur.md
"""
import re, sys
from pathlib import Path

DATEI = r"\(([\w.\\-]+\.(?:png|svg|jpg))\)"
BILD = re.compile(r"!\[([^\]]*?" + DATEI + r"[^\]]*)\]\(([^)]*)\)")
PLATZHALTER = re.compile(r"&#91;image: (.*?" + DATEI + r".*?)\\\]")


def _name(s: str) -> str:
    return s.replace("\\_", "_").replace("\\-", "-")


def verknuepfen(text: str) -> str:
    text = BILD.sub(lambda m: f"![{_name(m.group(1))}](bilder/{_name(m.group(2))})", text)
    return PLATZHALTER.sub(lambda m: f"![{_name(m.group(1))}](bilder/{_name(m.group(2))})", text)


if __name__ == "__main__":
    p = Path(sys.argv[1])
    p.write_text(verknuepfen(p.read_text(encoding="utf-8")), encoding="utf-8")
