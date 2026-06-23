# TDS Extractor - CPU-only, vendor-agnostic PE datasheet extractor.
# Serves the Streamlit review UI on port 8501.
FROM python:3.12-slim

# System libs pdfplumber/Pillow need at runtime (image handling in PDFs).
RUN apt-get update && apt-get install -y --no-install-recommends \
        libjpeg62-turbo \
        libfreetype6 \
        curl \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install deps first so the layer caches across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App code.
COPY tds_extractor ./tds_extractor
COPY app.py run.py README.md ./
COPY .streamlit ./.streamlit

# Folders the app reads from / writes to. Mount host dirs over these.
RUN mkdir -p /data/in /data/out

EXPOSE 8501

# Container health: Streamlit's built-in health endpoint.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8501/_stcore/health || exit 1

# Default: serve the review UI. To run the batch CLI instead, override the
# command, e.g.:
#   docker run --rm -v /host/pdfs:/data/in -v /host/out:/data/out \
#     tds-extractor python -m tds_extractor.cli --in /data/in --out /data/out/result.xlsx
CMD ["streamlit", "run", "app.py"]
