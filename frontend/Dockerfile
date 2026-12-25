FROM node:24-alpine AS build
WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
ARG VITE_LOCAL_DEMO=false
RUN npm run build

FROM nginxinc/nginx-unprivileged:stable-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
USER root
# The default configuration loads none of these modules. Their exact version
# constraints would keep the older nginx package installed.
RUN apk del --no-network nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt \
    && apk add --no-cache --upgrade nginx brotli-libs libcrypto3 libssl3
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY frontend/nginx/ /etc/nginx/snippets/
COPY --from=build /app/frontend/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
