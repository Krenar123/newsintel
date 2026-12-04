FROM python:3.12-slim

# A shared corpus path, so the unprivileged runtime user can read it.
ENV NLTK_DATA=/usr/local/share/nltk_data \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# pg_dump and pg_restore, pinned to the server's major version.
#
# Two separate failures led here, both found on 4 December 2026 by
# actually restoring a backup instead of taking one.
#
# First, the image had no client at all, and
# CLOUD_DEPLOYMENT_RUNBOOK.md tells you to run
#   exec api python scripts/backup_database.py --label before-change
# before anything risky. That printed the command it would have run
# and exited 1. The backup you were told to take never happened.
#
# Second, Debian 13 ships client 17 and this compose file runs server
# 16. pg_dump 17 writes `SET transaction_timeout = 0` into the dump
# prologue and PostgreSQL 16 rejects it, so the backup succeeds and
# the restore fails -- the worst possible order to find out. The
# version therefore comes from PGDG and is pinned, and
# tests/test_deployment_config.py fails if it ever stops matching the
# db image in docker-compose.production.yml.
ARG PG_MAJOR=16
RUN install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
         -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc]" \
            "https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
         > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-client-${PG_MAJOR}" \
    && rm -rf /var/lib/apt/lists/*

# Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Download spaCy models
RUN python -m spacy download en_core_web_sm && \
    python -m spacy download xx_ent_wiki_sm

# Download NLTK data for sumy and sentiment
RUN python -c "import nltk; [nltk.download(p, download_dir='$NLTK_DATA') for p in ('punkt', 'punkt_tab', 'vader_lexicon')]"

# Copy application
COPY . .

# Run as an unprivileged user. The writable paths are chowned before the
# named volumes are created from them, so the volumes inherit the ownership.
RUN mkdir -p reports ml_models data \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin newsintel \
    && chown -R newsintel:newsintel /app

USER newsintel

EXPOSE 8000

# --no-access-log: the application logs requests without the query
# string, which would otherwise record who was searched for.
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
