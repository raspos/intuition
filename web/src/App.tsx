import React from "react";
import { LabProvider, useLab } from "./context/FilterContext";
import { Sidebar } from "./components/Sidebar";
import { OverviewPage } from "./pages/OverviewPage";
import { GamePage } from "./pages/GamePage";
import { SequencePage } from "./pages/SequencePage";
import { PitcherPage } from "./pages/PitcherPage";
import { BatterPage } from "./pages/BatterPage";
import { CatcherPage } from "./pages/CatcherPage";
import { ModelPage } from "./pages/ModelPage";
import { DataPage } from "./pages/DataPage";
import { PerspectivePage } from "./pages/PerspectivePage";
import { ExperimentPage } from "./pages/ExperimentPage";
import { CasebookPage } from "./pages/CasebookPage";
import { StrategyPage } from "./pages/StrategyPage";
import { DecisionPage } from "./pages/DecisionPage";
import { DuelPage } from "./pages/DuelPage";
import { SummaryBoard } from "./pages/SummaryBoard";

const LabShell: React.FC = () => {
  const { menu } = useLab();
  const [collapsed, setCollapsed] = React.useState(false);
  React.useEffect(() => { window.scrollTo(0, 0); }, [menu]);

  return (
    <div className="min-h-screen bg-[#f4f6f9] dark:bg-[#101725] text-[#142442] dark:text-slate-100 flex flex-col lg:flex-row">
      <Sidebar collapsed={collapsed} onCollapse={() => setCollapsed(value => !value)} />
      <main className="flex-1 min-w-0">
        <div className="max-w-[1640px] mx-auto px-4 py-5 md:px-6 md:py-7 lg:px-8 xl:px-10 xl:py-8">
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
        </div>
      </main>
    </div>
  );
};

export const App: React.FC = () => (
  <LabProvider>
    <LabShell />
  </LabProvider>
);

export default App;
