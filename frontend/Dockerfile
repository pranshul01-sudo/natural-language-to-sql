# Node is needed only to build. The final image has nginx and the finished files.
FROM node:24-alpine AS build
WORKDIR /code
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# This variant of nginx runs without root, on port 8080.
FROM nginxinc/nginx-unprivileged:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /code/dist /usr/share/nginx/html
EXPOSE 8080
