import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import ResistorScanner from "./ResistorScanner.jsx";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ResistorScanner />
  </StrictMode>
);
