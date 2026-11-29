# MenuXpert API image.
#   docker build -t menuxpert-api .
#   docker run -p 8000:8000 -e SECRET_KEY=change-me -v menuxpert-data:/data menuxpert-api
#
# The frontend is built and hosted separately (static files); this image is the API only.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first: this layer is cached until requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app.py config.py ./
COPY migrations ./migrations
COPY models ./models
COPY routes ./routes
COPY utils ./utils
COPY docker-entrypoint.sh ./
RUN chmod +x docker-entrypoint.sh

# Run as a normal user, never root. /data holds everything worth keeping:
# photos (UPLOAD_DIR) and, only if no PostgreSQL DATABASE_URL is given, the SQLite file.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data/uploads /app/instance \
    && chown -R app:app /data /app/instance
USER app

# APP_ENV=production: refuse to start without a real SECRET_KEY.
# DATABASE_URL defaults to a SQLite file on the /data volume, so a plain `docker run`
# keeps its data; set DATABASE_URL (PostgreSQL) for a real deployment.
ENV APP_ENV=production \
    UPLOAD_DIR=/data/uploads \
    DATABASE_URL=sqlite:////data/menu.db \
    PORT=8000
VOLUME ["/data"]
EXPOSE 8000

# Healthy when the API answers (does not need curl in the image). The start period covers
# the database upgrade that the entrypoint runs first.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ.get('PORT','8000'), timeout=3)"

# The entrypoint first brings the database schema up to date (`flask db upgrade`, safe on
# every start and when several containers start together on PostgreSQL), then runs
# gunicorn: 2 workers x 4 threads, on $PORT. Set RUN_MIGRATIONS=0 to skip the upgrade.
# Rate limits and visit buffers live per worker today (see backlog M1-11).
ENTRYPOINT ["./docker-entrypoint.sh"]
