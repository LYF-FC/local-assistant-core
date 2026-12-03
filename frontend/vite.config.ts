import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const codecPaths = [
  "openjpeg_nowasm_fallback.js",
  "jbig2_nowasm_fallback.js",
  "LICENSE_OPENJPEG",
  "LICENSE_PDFJS_OPENJPEG",
  "LICENSE_JBIG2",
  "LICENSE_PDFJS_JBIG2",
];
const codecDir = join(dirname(createRequire(import.meta.url).resolve("pdfjs-dist/package.json")), "wasm");

function pdfCodecs(): Plugin {
  const sources = new Map(codecPaths.map(name => [`/pdf-codecs/${name}`, readFileSync(join(codecDir, name))]));
  return {
    name: "butler-pdf-codecs",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const path = (request.url ?? "").split("?", 1)[0];
        const file = sources.get(path);
        if (!file) return next();
        response.setHeader("Content-Type", path.endsWith(".js") ? "text/javascript" : "text/plain");
        response.end(file);
      });
    },
    generateBundle() {
      for (const [path, source] of sources)
        this.emitFile({ type: "asset", fileName: path.slice(1), source });
    },
  };
}

export default defineConfig({
  plugins: [react(), pdfCodecs()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000"
    }
  }
});
