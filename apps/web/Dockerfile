# Interface TAXONOMIA AI (Next.js, sortie standalone). Contexte : apps/web.
# API_INTERNAL_URL est intégrée à la construction (réécriture /api/* vers l'API).
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG API_INTERNAL_URL=http://api:8000
ARG NEXT_PUBLIC_DEMO=""
ENV API_INTERNAL_URL=${API_INTERNAL_URL} NEXT_PUBLIC_DEMO=${NEXT_PUBLIC_DEMO} NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
