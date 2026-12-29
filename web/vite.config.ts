import { defineConfig } from "vite";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "./",
  plugins: [react(), {
    name: "research-documents",
    generateBundle() {
      const reports = ["PATTERN_METHOD.md", "RESULTS.md", "OUTCOMES.csv", "CROSS.csv", "KS_CLASSIFICATION.csv", "ADJUSTED.csv", "SENSITIVITY.csv", "CONDITIONS.csv"];
      for (const period of ["REG","KS"]) for (const name of ["SCORES","MONTH","CALIBRATION","PITCHER","TYPE"])
        reports.push("PATTERN_"+period+"_"+name+".csv");
      for (const name of reports) {
        const path=resolve(__dirname,"../docs/triad",name);
        this.emitFile({type:"asset",fileName:"research/"+name,source:readFileSync(path)});
      }
    }
  }],
  server: {
    port: 5175,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8070",
        changeOrigin: true,
      },
    },
  },
});
