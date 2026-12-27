FROM node:24-trixie-slim AS build
RUN corepack enable pnpm
WORKDIR /repo
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY services/realtime ./services/realtime
# Packages stay on the builder between builds
RUN --mount=type=cache,id=pnpm,target=/pnpm \
  pnpm --store-dir /pnpm/store --config.cache-dir=/pnpm/cache --filter realtime deploy --prod --legacy /out

FROM node:24-trixie-slim
WORKDIR /app
COPY --from=build /out ./
ENV NODE_ENV=production REALTIME_ENV=production REALTIME_HOST=0.0.0.0 REALTIME_PORT=8000
USER node
EXPOSE 8000
CMD ["node", "src/main.ts"]
