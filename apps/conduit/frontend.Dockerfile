FROM node:22-alpine AS build
WORKDIR /app
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY frontend/ ./
# Self-host ionicons (the sandbox has no internet); Google Fonts dropped in favour of system fonts.
RUN mkdir -p public/vendor/ionicons && cd /tmp && npm pack ionicons@2.0.1 >/dev/null && tar xzf ionicons-2.0.1.tgz \
    && cp -r package/css package/fonts /app/public/vendor/ionicons/
RUN sed -i -e 's#https://code.ionicframework.com/ionicons/2.0.1/css/ionicons.min.css#/vendor/ionicons/css/ionicons.min.css#' \
           -e '/fonts.googleapis.com/d' index.html
RUN VITE_API_HOST= pnpm build

FROM nginx:1.29-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
