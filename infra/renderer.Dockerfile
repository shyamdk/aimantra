# Renderer image: Remotion + headless Chrome for linux/arm64, serving server.mjs on the private compose network.
FROM node:22.24.0-bookworm-slim
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 NODE_ENV=production REMOTION_DISABLE_TELEMETRY=1
# shared libraries Chrome Headless Shell needs (Remotion docs: Linux dependencies)
RUN apt-get update && apt-get install -y --no-install-recommends \
      libnss3 libdbus-1-3 libatk1.0-0 libgbm-dev libasound2 libxrandr2 libxkbcommon-dev libxfixes3 \
      libxcomposite1 libxdamage1 libatk-bridge2.0-0 libpango-1.0-0 libcairo2 libcups2 fonts-dejavu-core ca-certificates \
    && rm -rf /var/lib/apt/lists/* && corepack enable
WORKDIR /repo
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/renderer/package.json apps/renderer/
RUN pnpm install --frozen-lockfile --prod=false --filter @aimantra/renderer...
COPY apps/renderer/ apps/renderer/
RUN chmod -R a+rX /repo/apps/renderer
WORKDIR /repo/apps/renderer
RUN node -e "require('@remotion/renderer').ensureBrowser().then(()=>console.log('browser ready'))" && \
    mkdir -p /media /repo/apps/renderer/node_modules/.cache && \
    chown -R node /media /repo/apps/renderer/node_modules/.remotion /repo/apps/renderer/node_modules/.cache
USER node
ENV HOST=0.0.0.0 PORT=3200 MEDIA_ROOT=/media RENDER_CONCURRENCY=4
EXPOSE 3200
HEALTHCHECK --interval=10s --timeout=3s --retries=6 CMD node -e "fetch('http://127.0.0.1:3200/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.mjs"]
