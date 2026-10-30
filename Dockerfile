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
