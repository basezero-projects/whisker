import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      html2canvas: path.resolve(__dirname, "./src/lib/emptyStub.ts"),
      canvg: path.resolve(__dirname, "./src/lib/emptyStub.ts"),
      dompurify: path.resolve(__dirname, "./src/lib/emptyStub.ts"),
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8770",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
