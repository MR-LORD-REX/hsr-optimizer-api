FROM node:26-slim

RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*

WORKDIR /app


COPY package.json package-lock.json* ./
RUN npm install

RUN git clone https://github.com/fribbels/hsr-optimizer.git hsr-optimizer

WORKDIR /app/hsr-optimizer
RUN npm install --include=dev

WORKDIR /app
COPY server.ts utils.ts vite.server.config.ts ./

EXPOSE 3000

CMD ["node_modules/.bin/vite-node", "--config", "vite.server.config.ts", "server.ts"]
