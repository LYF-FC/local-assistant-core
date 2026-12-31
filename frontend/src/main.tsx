import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { takeFromAddress } from "./spoken";
import "./styles.css";

takeFromAddress();
window.addEventListener("hashchange", () => takeFromAddress());

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
