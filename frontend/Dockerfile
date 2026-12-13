FROM node:22-alpine AS deps
RUN corepack enable
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

FROM deps AS build
COPY . .
# Rewrites are resolved at build time -> the API address must be known here.
ARG API_INTERNAL_URL=http://api:8000
ENV API_INTERNAL_URL=$API_INTERNAL_URL NEXT_OUTPUT=standalone NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:22-alpine AS run
WORKDIR /app
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0 NEXT_TELEMETRY_DISABLED=1
RUN addgroup -S dafter && adduser -S dafter -G dafter
COPY --from=build --chown=dafter /app/.next/standalone ./
COPY --from=build --chown=dafter /app/.next/static ./.next/static
COPY --from=build --chown=dafter /app/public ./public
USER dafter
EXPOSE 3000
CMD ["node", "server.js"]
