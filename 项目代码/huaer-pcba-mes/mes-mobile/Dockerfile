# 华尔 PCBA MES · 移动端（企业微信 H5）
# Vite 6 要求 Node ^20.19 || >=22.12（依赖 crypto.hash() API）
FROM node:22-alpine AS builder

# npm 镜像源（国内服务器默认 npmmirror，海外可用 --build-arg NPM_REGISTRY=https://registry.npmjs.org 覆盖）
ARG NPM_REGISTRY=https://registry.npmmirror.com

WORKDIR /app

# Copy package files
COPY package*.json ./

# Install dependencies（npm ci 按 lock 精确安装，--no-audit --no-fund 跳过审计/赞助请求）
RUN npm config set registry ${NPM_REGISTRY} && npm ci --no-audit --no-fund

# Copy source code
COPY . ./

# Build production（vue-tsc 类型检查 + vite build）
RUN npm run build

# Production nginx image
FROM nginx:alpine

# Copy build output to nginx
COPY --from=builder /app/dist /usr/share/nginx/html

# Copy nginx config
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 3001

CMD ["nginx", "-g", "daemon off;"]
