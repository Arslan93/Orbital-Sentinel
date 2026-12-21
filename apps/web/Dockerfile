FROM node:22-alpine AS build
WORKDIR /srv/web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ARG NEXT_PUBLIC_EVALUATION_MODE=false
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL NEXT_PUBLIC_EVALUATION_MODE=$NEXT_PUBLIC_EVALUATION_MODE
RUN npm run build

FROM node:22-alpine
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /srv/web
RUN addgroup -S app && adduser -S app -G app
COPY --chown=app:app --from=build /srv/web/.next/standalone ./
COPY --chown=app:app --from=build /srv/web/.next/static ./.next/static
COPY --chown=app:app --from=build /srv/web/public ./public
USER app
EXPOSE 3000
CMD ["node", "server.js"]
