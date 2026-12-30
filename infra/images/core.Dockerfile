# Core, Background and the AI worker share this image. Background: `python -m core.background`, the
# AI worker: `python -m core.ai_worker`
FROM ghcr.io/astral-sh/uv:0.14-python3.14-trixie-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY services/core/pyproject.toml services/core/uv.lock services/core/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY services/core/ ./
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.14-slim-trixie
RUN useradd --system --uid 10001 app
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY services/core/alembic.ini ./
COPY services/core/migrations ./migrations
# Hosted unless told otherwise, so a forgotten setting cannot switch on the local keys
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 CORE_ENV=production
USER 10001
EXPOSE 8000
CMD ["uvicorn", "--factory", "core.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
