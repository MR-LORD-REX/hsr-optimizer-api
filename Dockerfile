FROM node:26-slim

WORKDIR /app

# Install root dependencies (express, vite, vite-node)
COPY package.json package-lock.json* ./
RUN npm install

# Copy submodule and install its dependencies (needed for aliases and assets)
COPY hsr-optimizer/ ./hsr-optimizer/
WORKDIR /app/hsr-optimizer
RUN npm install --include=dev

# Copy server files and config
WORKDIR /app
COPY server.ts utils.ts vite.server.config.ts ./

EXPOSE 3000

CMD ["node_modules/.bin/vite-node", "--config", "vite.server.config.ts", "server.ts"]
