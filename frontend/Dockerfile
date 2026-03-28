# ── Stage 1: Build React app ─────────────────────────
FROM node:20-alpine AS builder

WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci --prefer-offline

COPY frontend/ .
RUN npm run build

# ── Stage 2: Serve with nginx ─────────────────────────
FROM nginx:alpine

# Copy built assets
COPY --from=builder /app/dist /usr/share/nginx/html

# Copy nginx config template (BACKEND_HOST replaced at container start)
COPY frontend/nginx.conf /etc/nginx/templates/default.conf.template

# envsubst replaces BACKEND_HOST at runtime before nginx starts
ENV BACKEND_HOST=backend:8000

EXPOSE 80
CMD ["/bin/sh", "-c", "envsubst '${BACKEND_HOST}' < /etc/nginx/templates/default.conf.template > /etc/nginx/conf.d/default.conf && nginx -g 'daemon off;'"]
