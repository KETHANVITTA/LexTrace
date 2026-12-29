FROM python:3.12-slim

# Tesseract reads scanned PDFs (OCR)
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 clause
WORKDIR /srv
COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# docker build --build-arg INSTALL_ML=true ./backend   (semantic embeddings; required for ENVIRONMENT=production)
ARG INSTALL_ML=false
RUN if [ "$INSTALL_ML" = "true" ]; then pip install --no-cache-dir -r requirements-ml.txt; fi
COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app
RUN mkdir -p /data/files && chown -R clause /data /srv
USER clause

ENV WEB_CONCURRENCY=2 PYTHONUNBUFFERED=1
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/api/health', timeout=2)"

# Apply database migrations, then serve. --proxy-headers lets FORCE_HTTPS see the real scheme behind a load balancer;
# set FORWARDED_ALLOW_IPS to the proxy's address (never '*' on a publicly reachable port).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
