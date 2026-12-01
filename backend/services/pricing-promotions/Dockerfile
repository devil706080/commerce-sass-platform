FROM ghcr.io/astral-sh/uv:0.13.8 AS uv
FROM python:3.14.8-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-cache --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-cache

FROM python:3.14.8-slim
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY src ./src
COPY migrations ./migrations
RUN useradd --system --uid 10006 appuser \
    && chown -R appuser:appuser /app/src /app/migrations
USER appuser
EXPOSE 8050
CMD ["/app/.venv/bin/uvicorn", "pricing_promotions.main:app", "--host", "0.0.0.0", "--port", "8050"]
