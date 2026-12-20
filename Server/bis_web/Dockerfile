FROM node:22-bookworm-slim AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Next.js resolves its same-origin /api rewrite destination at build time.
ARG BIS_API_URL=http://api:8000
ENV BIS_API_URL=$BIS_API_URL \
    NEXT_TELEMETRY_DISABLED=1
# The existing Caveat import builds reliably on Webpack.
RUN npm run build -- --webpack && npm prune --omit=dev

FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /app ./
USER node
EXPOSE 3000
CMD ["npm", "run", "start", "--", "--hostname", "0.0.0.0"]
