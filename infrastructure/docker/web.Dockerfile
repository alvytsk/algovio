# Algovio web client.
#
# The image serves the built static bundle with nginx. For iterative frontend
# work run `pnpm dev` on the host instead — it is faster and gives you HMR;
# this image exists so that `docker compose up --build` brings up the whole
# platform with one command.

FROM node:22-bookworm-slim AS build

ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable

WORKDIR /app

# Dependency layer: manifests only.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
COPY packages/contracts/package.json packages/contracts/
RUN pnpm install --frozen-lockfile

COPY tsconfig.base.json biome.json ./
COPY packages/contracts/ packages/contracts/
COPY apps/web/ apps/web/

# Vite inlines this at build time, so it must be the origin the *browser*
# uses — the published host port, not the compose service name.
ARG VITE_API_BASE_URL=http://localhost:8000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN pnpm --filter @algovio/web build


FROM nginx:1.27-alpine AS runtime

COPY infrastructure/docker/web.nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/web/dist /usr/share/nginx/html

EXPOSE 3000
