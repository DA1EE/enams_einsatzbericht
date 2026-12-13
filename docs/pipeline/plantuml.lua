-- Pandoc-Filter: rendert ```plantuml-Blöcke zu SVG und ersetzt sie durch eine Abbildung.
-- Der Dateiname kommt aus "@startuml <name>" (auch @startmindmap usw.), die Bildunterschrift aus "title ...".
-- Aufruf: pandoc --lua-filter=docs/pipeline/plantuml.lua ...
local ausgabe = os.getenv("DIAGRAMM_VERZEICHNIS") or "build/diagramme"
local plantuml = os.getenv("PLANTUML") or "plantuml"

function CodeBlock(el)
  if not el.classes:includes("plantuml") then
    return nil
  end
  os.execute("mkdir -p " .. ausgabe)
  local name = el.text:match("@start%a+%s+([%w_%-]+)") or pandoc.utils.sha1(el.text):sub(1, 12)
  local datei = ausgabe .. "/" .. name .. ".svg"
  local svg = pandoc.pipe(plantuml, {"-tsvg", "-pipe", "-charset", "UTF-8"}, el.text)
  local f = assert(io.open(datei, "w"))
  f:write(svg)
  f:close()
  local titel = el.text:match("\ntitle%s+([^\n]+)") or name
  return pandoc.Para({pandoc.Image({pandoc.Str(titel)}, datei, titel)})
end
