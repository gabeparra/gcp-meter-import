FROM ghcr.io/astral-sh/uv:0.11.2 AS uv
FROM docker.io/library/python:3.13.18-slim-trixie
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-cache
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY meter meter
COPY tests tests
USER 65532:65532
ENV PORT=8080
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:$PORT --threads 4 'meter.worker:create_app()'"]
