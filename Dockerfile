# ENAMS-Auswertung im Container: Analyse-Helfer und Berichtserzeugung über die Kommandozeile.
# Bauen:   docker build -t enams-auswertung .        (oder: docker compose build)
# Aufruf:  docker compose run --rm enams enams.bericht --von 2026-11-23 --bis 2026-11-29
# Zugangsdaten kommen nie ins Image: config.local.json liegt im Ordner /konfig (Volume), siehe README.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    XDG_CACHE_HOME=/tmp/cache \
    ENAMS_CONFIG_LOCAL=/konfig/config.local.json \
    ENAMS_TESTDATEN=/tageszips \
    ENAMS_BERICHTE=/app/berichte \
    ENAMS_EDITOR=nano

# Pango und HarfBuzz für WeasyPrint (PDF), DejaVu-Schriften, Zeitzonen, Editor für die Änderungshistorie
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core tzdata nano \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY config.default.json ./
COPY wissen ./wissen
COPY vorlagen ./vorlagen
COPY enams ./enams

# Einhängepunkte; beschreibbar für jede Benutzerkennung (user: in compose.yaml), auch als benanntes Volume
RUN mkdir -p /app/daten /app/berichte /konfig /tageszips \
 && chmod 0777 /app/daten /app/berichte /konfig

USER 1000:1000
ENTRYPOINT ["python", "-m"]
CMD ["enams.bericht", "--help"]
