# The operator console: its screens, and the server only they talk to. Never on the public proxy
FROM node:24-trixie-slim AS screens
RUN corepack enable pnpm
WORKDIR /repo
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml tsconfig.base.json ./
COPY packages ./packages
COPY apps/operator ./apps/operator
# Packages stay on the builder between builds
RUN --mount=type=cache,id=pnpm,target=/pnpm \
  pnpm install --frozen-lockfile --store-dir /pnpm/store --config.cache-dir=/pnpm/cache --filter operator... && pnpm --filter operator build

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
COPY --from=screens /repo/apps/operator/dist ./console
# Hosted unless told otherwise, so a forgotten setting cannot switch on the local keys
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 CORE_ENV=production CORE_CONSOLE_FILES=/app/console
USER 10001
EXPOSE 8002
CMD ["uvicorn", "--factory", "core.console.app:create_app", "--host", "0.0.0.0", "--port", "8002", "--no-access-log"]
