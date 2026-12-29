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
      function publish(file:string, target:string){
        return {type:"asset" as const,fileName:target,source:readFileSync(resolve(__dirname,"../docs",file))};
      }
      for (const name of ["OPTIMIZATION_EXPERIMENT","PATTERN_EXPERIMENT","DATA_VS_INTUITION","CROSS_MODEL_ANALYSIS",
          "PLAYER_ANALYSIS","STATISTICAL_TESTS","SENSITIVITY","CONTEXT","PITCH_TYPES","KS_PITCHES"]){
        const file="V72_"+name+".csv";
        this.emitFile(publish(file,"research/"+file));
      }
      const extras=["V72_RESEARCH_SUMMARY.md","overlap/README.md","concentration/README.md"];
      for(const file of extras)
        this.emitFile(publish(file,file.includes("/")?file:"research/"+file));
      for(const folder of ["concentration","overlap"]){
        const names=folder==="overlap"?["ADJUSTED","BOOTSTRAP","CONDITIONS","CROSS","KS_PITCHES","OUTCOMES","PITCH_TYPES","SENSITIVITY"]:
          ["FEATURES","FOLDS","PERSISTENCE","RESIDUALS",...["REG","KS"].flatMap(scope=>["DENOMINATORS","FLOW","KO","KO_CONTEXT","LEAGUE","OVERLAP","PITCHERS","SHAPLEY","STEPS","SUPPORT","TYPES"].map(k=>scope+"_"+k))];
        for(const name of names){
          const f=folder+"/"+name+".csv";
          this.emitFile(publish(f,f));
        }
      }
      this.emitFile(publish("concentration/index.html","concentration/index.html"));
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
