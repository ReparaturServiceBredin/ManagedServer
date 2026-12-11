# Verwaltungsplattform (Weboberfläche, Agent-Schnittstelle, Wächter) – gestartet über docker-compose.yml
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Berlin \
    PLATTFORM_DATEN=/daten

RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY plattform ./plattform
COPY agent ./agent

# Ohne Root-Rechte laufen; Daten im Volume /daten
RUN useradd --system --uid 1000 --create-home plattform && mkdir -p /daten && chown plattform:plattform /daten
USER plattform
VOLUME ["/daten"]
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/gesund', timeout=4)"

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "8", "--timeout", "60", \
     "--access-logfile", "-", "plattform:create_app()"]
