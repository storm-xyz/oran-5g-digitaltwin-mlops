# Build stage
FROM node:18-alpine AS builder

WORKDIR /app

# Copy package files
COPY package.json package-lock.json* yarn.lock* pnpm-lock.yaml* ./

# Install dependencies
RUN npm ci || npm install

# Copy source
COPY . .

# Vite inlines VITE_* variables into the bundle at BUILD time, so these have to
# be build args — setting them on the running container has no effect at all.
# Both default to empty, which makes the client use same-origin relative paths
# (/api, /ws). That is what you want behind either the edge nginx or the proxy
# in this image's own runtime stage, and it avoids CORS entirely. Only set them
# when the API lives on a different origin than the UI.
ARG VITE_API_URL=""
ARG VITE_WS_URL=""
ENV VITE_API_URL=$VITE_API_URL
ENV VITE_WS_URL=$VITE_WS_URL

# Build
RUN npm run build

# Production stage
# nginx rather than `serve`: `serve` only hands out static files, so a standalone
# container had no route for /api or /ws and every REST call 404'd. nginx serves
# the SPA *and* proxies the API, so this image works on its own.
FROM nginx:alpine

# Copy build from builder (vite.config.js sets build.outDir = "build")
COPY --from=builder /app/build /usr/share/nginx/html

# Rendered into /etc/nginx/conf.d/default.conf on startup, replacing the stock
# default server. BACKEND_ORIGIN/DNS_RESOLVER are RUNTIME env vars.
COPY nginx.conf.template /etc/nginx/templates/default.conf.template

ENV BACKEND_ORIGIN=http://fastapi-app:8000 \
    DNS_RESOLVER=127.0.0.11

# Health check (wget without --spider for busybox compatibility)
HEALTHCHECK --interval=10s --timeout=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:3000/ui-health > /dev/null 2>&1 || exit 1

# Expose port — 3000 keeps the edge nginx `ui_server` upstream (ui:3000) valid
EXPOSE 3000

# Run app (master as root so it can drop workers to the nginx user, matching
# the edge nginx image; the port is >1024 either way)
CMD ["nginx", "-g", "daemon off;"]
