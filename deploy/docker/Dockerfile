# Multi-stage, runtime non-root, tanpa access log berisi payload.
FROM python:3.12-slim AS builder
WORKDIR /build
COPY pyproject.toml ./
COPY apps ./apps
COPY packages ./packages
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir . \
    && /opt/venv/bin/pip uninstall -y pip

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
# pip tidak dipakai saat berjalan dan membawa setuptools lama (CVE-2025-47273).
RUN python -m pip uninstall -y pip --root-user-action=ignore
RUN groupadd --system app && useradd --system --gid app --home /app app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY apps ./apps
COPY packages ./packages
COPY migrations ./migrations
COPY alembic.ini ./alembic.ini
COPY scripts ./scripts
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"
CMD ["uvicorn", "apps.gateway.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
