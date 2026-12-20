# Spec 117 disposable browser image: Node 26 (the repository's engines range) plus the exact locked Playwright and its
# Chromium. It holds no application code and no credentials: run.sh mounts the spec, the public synthetic CA, the
# synthetic PDF and the recording folder at run time. Build context: the repository's frontend/ folder.
FROM node:26-bookworm-slim
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright CI=1 npm_config_update_notifier=false
WORKDIR /work/frontend
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts \
 && npx --no-install playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*
# The spec and config are mounted read-only by run.sh; node_modules stays in the image.
