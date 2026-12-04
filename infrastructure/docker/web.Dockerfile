# Build from the repository root:  docker build -f infrastructure/docker/web.Dockerfile -t worldos-web .
# NOT BUILT in this repository's CI or on the development machine (Docker was unavailable).
# Serves the production build with nginx and proxies /api to the API container named `api`.
FROM node:22-slim AS build
WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
# Production build: no test hooks. VITE_API_BASE_URL defaults to /api/v1 (same origin via nginx).
RUN npm run build

FROM nginx:1.27-alpine
COPY infrastructure/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
