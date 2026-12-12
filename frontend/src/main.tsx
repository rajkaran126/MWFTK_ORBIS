import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { MissionProvider } from "./providers/MissionProvider";
import { Guard } from "./components/ErrorBoundary";
import "./styles/global.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <MissionProvider>
        <Guard name="ORBIS">
          <App />
        </Guard>
      </MissionProvider>
    </BrowserRouter>
  </StrictMode>,
);
