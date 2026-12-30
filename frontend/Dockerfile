FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json /app/
RUN npm ci --ignore-scripts
COPY tsconfig.json tsconfig.app.json tsconfig.node.json vite.config.ts index.html /app/
COPY src /app/src
COPY public /app/public
# Off unless a disposable synthetic build asks for the spec 081 one-screen invoice prototype ("1").
ARG VITE_BUTLER_INVOICE_PROTOTYPE=""
ENV VITE_BUTLER_INVOICE_PROTOTYPE=$VITE_BUTLER_INVOICE_PROTOTYPE
# Off unless that prototype build also asks for spec 082 local drafting ("1"); the API stays disabled by default.
ARG VITE_BUTLER_INVOICE_LOCAL_DRAFT=""
ENV VITE_BUTLER_INVOICE_LOCAL_DRAFT=$VITE_BUTLER_INVOICE_LOCAL_DRAFT
# Spec 113: set to the server's BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS (12 to 45) so the browser waits that long plus 8 seconds; blank keeps 20 seconds.
ARG VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS=""
ENV VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS=$VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS
RUN npm run build
FROM nginx:1.31-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/nginx.conf
USER 101:101
EXPOSE 8080
ENTRYPOINT ["nginx", "-g", "daemon off;"]
