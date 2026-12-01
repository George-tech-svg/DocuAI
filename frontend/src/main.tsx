import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { HelpProvider } from "./HelpSystem";
import "./style.css";

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <HelpProvider>
      <App />
    </HelpProvider>
  </React.StrictMode>
);
