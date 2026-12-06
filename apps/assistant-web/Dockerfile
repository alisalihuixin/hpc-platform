# ---- deps ----
FROM node:20-alpine AS deps
WORKDIR /app
ARG NPM_REGISTRY=https://registry.npmjs.org
COPY package.json package-lock.json* ./
RUN npm config set registry "$NPM_REGISTRY" && (npm ci || npm install)

# ---- build ----
FROM node:20-alpine AS builder
WORKDIR /app
ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

# ---- runtime: nginx serves SPA + /api reverse-proxy ----
FROM nginx:1.27-alpine AS runner

# Replace the default config with a minimal SPA + proxy config.
COPY <<'NGINX_CONF' /etc/nginx/conf.d/default.conf
server {
    listen 80;
    server_name _;
    root /usr/share/nginx/html;
    index index.html;

    # SPA: every unknown route falls back to index.html so Vue Router
    # (history mode) can handle it client-side.
    location / {
        try_files $uri $uri/ /index.html;
    }

    # Reverse-proxy assistant API calls to the FastAPI service.
    # VITE_API_BASE_URL in the frontend is empty in compose (relative
    # paths), so all /api/v1/assistant/* requests hit this container first.
    location /api/ {
        proxy_pass http://api:8000/api/;
        proxy_http_version 1.1;
        proxy_set_header Host               $host;
        proxy_set_header X-Real-IP          $remote_addr;
        proxy_set_header X-Forwarded-For    $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto  $scheme;
        # SSE needs this — nginx buffers by default and breaks streaming.
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 600s;
        chunked_transfer_encoding on;
    }
}
NGINX_CONF

COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
