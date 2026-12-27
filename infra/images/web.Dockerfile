# The web app, and the one origin the browser talks to
FROM node:24-trixie-slim AS build
RUN corepack enable pnpm
WORKDIR /repo
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml tsconfig.base.json ./
COPY packages ./packages
COPY services/realtime ./services/realtime
COPY apps/web ./apps/web
# Packages stay on the builder between builds
RUN --mount=type=cache,id=pnpm,target=/pnpm \
  pnpm install --frozen-lockfile --store-dir /pnpm/store --config.cache-dir=/pnpm/cache --filter web... && pnpm --filter web build

FROM caddy:2-alpine
COPY infra/images/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /repo/apps/web/dist /srv
EXPOSE 8080
