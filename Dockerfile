# Sentra API in a container: trains the message model at build time, runs as a non-root user.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code edits don't reinstall them.
COPY pyproject.toml README.md ./
COPY sentra ./sentra
RUN pip install -e .

COPY scripts ./scripts
COPY data ./data
RUN python scripts/train_message_model.py \
    && useradd --create-home --uid 10001 sentra \
    && chown -R sentra /app

USER sentra
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "sentra.api:app", "--host", "0.0.0.0", "--port", "8000"]
