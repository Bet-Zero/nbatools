import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { VITE_API_PROXY } from "./config/httpProxy";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    fs: {
      allow: [fileURLToPath(new URL("..", import.meta.url))],
    },
    port: 5173,
    // Public routes come from the cross-transport contract. The feedback console stays local.
    proxy: VITE_API_PROXY,
  },
  build: {
    // Keep the display styled before its script runs, including after retry.
    cssCodeSplit: false,
    // Resolve the hashed URL from this build if a module download needs a retry.
    manifest: "assets/manifest.json",
    // Output built assets to src/nbatools/ui/dist for FastAPI to serve
    outDir: "../src/nbatools/ui/dist",
    emptyOutDir: true,
    // Keep the React runtime independently cacheable across search revisions.
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: "react",
              test: /[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/,
            },
            // Only the display itself should need a download on first search.
            { name: "shared", minShareCount: 2 },
          ],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    testTimeout: 15000,
  },
});
