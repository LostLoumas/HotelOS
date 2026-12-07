FROM node:24-slim

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build && chown -R node:node .next

ENV NODE_ENV=production
USER node
CMD ["npm", "start"]
