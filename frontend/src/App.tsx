import { Route, Routes } from "react-router-dom";
import { Home } from "./pages/Home/Home";
import { SpaceSimulator } from "./pages/SpaceSimulator/SpaceSimulator";
import { StatusBadges } from "./components/StatusBadges";
import { MissionControls } from "./components/MissionControls";
import { EventFeed, StateReadout } from "./components/StateReadout";
import { GroundStationLayout, ModulePlaceholder } from "./pages/GroundStation/GroundStationLayout";
import { EmptyState, MissionOverview } from "./ground-station/Overview";
import { EventLogs } from "./ground-station/EventLogs";
import { CdmIntelligence } from "./ground-station/CdmIntelligence";
import { PredictionPage } from "./ground-station/Prediction";
import { Analytics } from "./ground-station/Analytics";
import { SystemSettings } from "./ground-station/SystemSettings";
import { DecisionCenter } from "./ground-station/DecisionCenter";
import { DigitalTwin } from "./ground-station/DigitalTwin";
import { PresentationMode } from "./ground-station/PresentationMode";
import { LiveMonitoring } from "./ground-station/LiveMonitoring";

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/simulator" element={<SpaceSimulator />} />
      <Route path="/ground-station" element={<GroundStationLayout />}>
        <Route index element={<MissionOverview />} />
        <Route path="cdm" element={<CdmIntelligence />} />
        <Route path="prediction" element={<PredictionPage />} />
        <Route path="decision" element={<DecisionCenter />} />
        <Route path="digital-twin" element={<DigitalTwin />} />
        <Route path="presentation" element={<PresentationMode />} />
        <Route path="live" element={<LiveMonitoring />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="logs" element={<EventLogs />} />
        <Route path="settings" element={<SystemSettings />} />
      </Route>
      <Route path="*" element={<ModulePlaceholder title="Not found" phase="—" />} />
    </Routes>
  );
}
