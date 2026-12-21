# 前端开发镜像：Node 22 + pnpm。源码挂载自宿主，node_modules 与 pnpm 存储放在 Docker 卷里。
FROM node:22-trixie-slim

RUN npm install -g --no-fund --no-audit pnpm@12.30.1 && npm cache clean --force

ENV PNPM_HOME=/pnpm \
    npm_config_store_dir=/cache/pnpm-store \
    npm_config_cache=/cache/npm \
    CI=true

COPY frontend-entrypoint.sh /usr/local/bin/ez-ai-frontend
WORKDIR /app/frontend
ENTRYPOINT ["/usr/local/bin/ez-ai-frontend"]
CMD ["serve"]
