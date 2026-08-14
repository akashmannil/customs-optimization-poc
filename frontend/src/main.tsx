import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { ThemeProvider, primeTheme } from "./theme";
import "./styles.css";

// Apply the stored theme before the first paint, so a dark-mode user never sees
// a white flash on load.
primeTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>,
);
