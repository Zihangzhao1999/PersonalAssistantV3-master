FROM node:18-alpine AS build

WORKDIR /app/output_layer/frontend

ARG VITE_API_BASE_URL=http://output-backend:8002
ARG VITE_WS_URL=ws://output-backend:8002/ws
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
ENV VITE_WS_URL=$VITE_WS_URL

COPY output_layer/frontend/package.json ./package.json
RUN npm install

COPY output_layer/frontend/ ./
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/output_layer/frontend/dist /usr/share/nginx/html
