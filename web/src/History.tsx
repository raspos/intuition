import React from "react";
import { LabProvider, useLab } from "./context/FilterContext";
import type { MenuId } from "./context/FilterContext";
const OverviewPage = React.lazy(() => import("./pages/OverviewPage").then(m => ({ default: m.OverviewPage })));
const GamePage = React.lazy(() => import("./pages/GamePage").then(m => ({ default: m.GamePage })));
const SequencePage = React.lazy(() => import("./pages/SequencePage").then(m => ({ default: m.SequencePage })));
const PitcherPage = React.lazy(() => import("./pages/PitcherPage").then(m => ({ default: m.PitcherPage })));
const BatterPage = React.lazy(() => import("./pages/BatterPage").then(m => ({ default: m.BatterPage })));
const CatcherPage = React.lazy(() => import("./pages/CatcherPage").then(m => ({ default: m.CatcherPage })));
const ModelPage = React.lazy(() => import("./pages/ModelPage").then(m => ({ default: m.ModelPage })));
const DataPage = React.lazy(() => import("./pages/DataPage").then(m => ({ default: m.DataPage })));
const PerspectivePage = React.lazy(() => import("./pages/PerspectivePage").then(m => ({ default: m.PerspectivePage })));
const ExperimentPage = React.lazy(() => import("./pages/ExperimentPage").then(m => ({ default: m.ExperimentPage })));
const CasebookPage = React.lazy(() => import("./pages/CasebookPage").then(m => ({ default: m.CasebookPage })));
const StrategyPage = React.lazy(() => import("./pages/StrategyPage").then(m => ({ default: m.StrategyPage })));
const DecisionPage = React.lazy(() => import("./pages/DecisionPage").then(m => ({ default: m.DecisionPage })));
const DuelPage = React.lazy(() => import("./pages/DuelPage").then(m => ({ default: m.DuelPage })));
const SummaryBoard = React.lazy(() => import("./pages/SummaryBoard").then(m => ({ default: m.SummaryBoard })));

const LabShell = () => {
  const { menu } = useLab();
  return <div className="min-w-0 py-4">
          {menu === "strategy" && <StrategyPage />}
          {menu === "decision" && <DecisionPage />}
          {menu === "overview" && <OverviewPage />}
          {menu === "duel" && <DuelPage />}
          {menu === "game" && <GamePage />}
          {menu === "sequence" && <SequencePage />}
          {menu === "pitcher" && <PitcherPage />}
          {menu === "batter" && <BatterPage />}
          {menu === "catcher" && <CatcherPage />}
          {menu === "model" && <ModelPage />}
          {menu === "data" && <DataPage />}
          {menu === "perspective" && <PerspectivePage />}
          {menu === "experiment" && <ExperimentPage />}
          {menu === "casebook" && <CasebookPage />}
          {menu === "summary" && <SummaryBoard />}
  </div>;
};

export default function History({view}:{view:MenuId}) {
  return <LabProvider archiveMenu={view}><LabShell/></LabProvider>;
}
