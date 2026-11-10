# Multi-stage build — keeps final image small by not shipping build tools
FROM node:20-slim AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
# NEXT_PUBLIC_* values are inlined at build time, so the API URL must be supplied here.
ARG NEXT_PUBLIC_API_BASE
ENV NEXT_PUBLIC_API_BASE=$NEXT_PUBLIC_API_BASE
RUN test -n "$NEXT_PUBLIC_API_BASE" || (echo 'ERROR: pass --build-arg NEXT_PUBLIC_API_BASE=<api url>' && exit 1)
ARG NEXT_PUBLIC_BASE_DOMAIN
ENV NEXT_PUBLIC_BASE_DOMAIN=$NEXT_PUBLIC_BASE_DOMAIN
RUN test -n "$NEXT_PUBLIC_BASE_DOMAIN" || (echo 'ERROR: pass --build-arg NEXT_PUBLIC_BASE_DOMAIN=<domain>' && exit 1)
RUN npm run build
# The runner stage copies /app/public, but git does not track empty directories,
# so a fresh clone has none. Create it so the COPY cannot fail.
RUN mkdir -p /app/public

FROM node:20-slim AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder /app/public ./public
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static

RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 3000
CMD ["node", "server.js"]
