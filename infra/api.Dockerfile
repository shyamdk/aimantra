# API and worker image (same image; the worker runs a different command). linux/arm64.
FROM ghcr.io/astral-sh/uv:0.11.2 AS uv
FROM python:3.12.13-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
# FFmpeg: loudness, joining and music for the voice-over (F8). The Kokoro model files are not in the
# image: `make voice-models STUDIO=1` puts them in the media folder (/media/models/kokoro).
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app && mkdir -p /media && chown app /media
WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/api/ ./
RUN uv sync --frozen --no-dev && chmod -R a+rX /app
ENV PATH=/app/.venv/bin:$PATH MEDIA_ROOT=/media
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=6 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health/live')"
CMD ["uvicorn", "aimantra.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
