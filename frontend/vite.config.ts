/* Construction de l'interface / UI build.
   Sortie : ../src/gardien/web (servie par l'application, chemins relatifs). En développement, /api est relayé vers le
   serveur local (`gardien serve --dev`, port 8765) ; `npm run dev:mock` sert à la place une API fictive (mock/),
   jamais incluse dans la construction de production.
   Output: ../src/gardien/web (served by the app, relative paths). In development /api is proxied to the local server;
   `npm run dev:mock` serves a fictitious API instead (mock/), never part of the production build. */

import { defineConfig, type Plugin, type PluginOption } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND = "http://127.0.0.1:8765";

/** En développement seulement : React Fast Refresh injecte un court script en ligne ; la CSP de production
 *  (index.html, identique à l'en-tête du serveur) le refuserait. / Dev only: Fast Refresh injects an inline script. */
function devCsp(): Plugin {
  return {
    name: "gardien-dev-csp",
    apply: "serve",
    transformIndexHtml(html) {
      return html.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'");
    },
  };
}

export default defineConfig(async ({ mode }) => {
  const plugins: PluginOption[] = [react(), devCsp()];
  if (mode === "mock") {
    // Import dynamique : le code fictif n'est même pas chargé hors de `dev:mock`. / Not even loaded otherwise.
    const { mockApi } = await import("./mock/plugin.ts");
    plugins.push(mockApi());
  }
  return {
    base: "./",
    plugins,
    build: {
      outDir: "../src/gardien/web",
      emptyOutDir: true,
      target: "es2022",
      sourcemap: false,
      assetsInlineLimit: 0,
      chunkSizeWarningLimit: 700,
    },
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      watch: { ignored: ["**/screenshots/**"] },
      proxy:
        mode === "mock"
          ? undefined
          : {
              "/api": {
                target: BACKEND,
                // Le serveur exige Host et Origin = 127.0.0.1:<port> (SPEC §6). / The server checks Host and Origin.
                changeOrigin: true,
                configure(proxy) {
                  proxy.on("proxyReq", (proxyReq) => {
                    if (proxyReq.getHeader("origin")) proxyReq.setHeader("origin", BACKEND);
                  });
                },
              },
            },
    },
  };
});
