FROM node:22-alpine AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG VITE_API_BASE_URL=https://ask.takagihub.online/backend
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
ARG VITE_CATALOG_ENABLED=true
ENV VITE_CATALOG_ENABLED=$VITE_CATALOG_ENABLED
ARG VITE_CATALOG_COPILOT_ENABLED=false
ENV VITE_CATALOG_COPILOT_ENABLED=$VITE_CATALOG_COPILOT_ENABLED
RUN npm run build

FROM nginx:1.28-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint.d/40-zhanggui-gateway.sh /docker-entrypoint.d/40-zhanggui-gateway.sh
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-zhanggui-gateway.sh && chmod 755 /docker-entrypoint.d/40-zhanggui-gateway.sh
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

ARG APP_REVISION=unknown
LABEL org.opencontainers.image.revision=$APP_REVISION
