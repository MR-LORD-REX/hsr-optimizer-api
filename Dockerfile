FROM node:26-slim

WORKDIR /app

# Copy root package files
COPY package.json package-lock.json* ./

# Install root dependencies (express, vite-node, etc.)
RUN npm install --include=dev

# Copy submodule
COPY hsr-optimizer/ ./hsr-optimizer/

# Install hsr-optimizer dependencies (includes vite, vitest which bundles vite-node)
WORKDIR /app/hsr-optimizer
RUN npm install --include=dev

# Copy server files
WORKDIR /app
COPY server.ts utils.ts ./

EXPOSE 3000

# Run from inside hsr-optimizer so vite resolves aliases correctly
CMD ["sh", "-c", "cd hsr-optimizer && ./node_modules/.bin/vite-node --config vite.config.ts ../server.ts"]
