import { defineConfig } from "vite";

// `dist/chart.js`: the chart module on its own, for the embed page (keelchat/api/embed_assets/chat.html), which loads
// it from the API host when a reply carries a table with a chart. Built after the console, into the same dist.
export default defineConfig({
  build: { outDir: "dist", emptyOutDir: false, lib: { entry: "src/chart.ts", name: "keelchatChart", formats: ["iife"], fileName: () => "chart.js" } },
});
