/* Point d'entrée de l'interface / UI entry point. */

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/screens.css";
import { App } from "./App";
import { applyRememberedDisplay, boot, startRouting } from "./state/store";

applyRememberedDisplay();
startRouting();
void boot();

if (import.meta.env.DEV) {
  // Captures d'écran : `?focus=<sélecteur>` met le focus clavier sur un élément, `?click=<sélecteur>` clique dessus
  // (une boîte de dialogue ouverte, par exemple) / screenshot helpers (dev only): focus or click an element.
  const q = new URLSearchParams(window.location.search);
  const act = (sel: string, run: (el: HTMLElement) => void) => {
    const attempt = (n: number) => {
      const el = document.querySelector<HTMLElement>(sel);
      if (el) run(el);
      else if (n > 0) window.setTimeout(() => attempt(n - 1), 150);
    };
    window.setTimeout(() => attempt(20), 400);
  };
  const focusSel = q.get("focus");
  if (focusSel) act(focusSel, (el) => el.focus());
  const clickSel = q.get("click");
  if (clickSel) act(clickSel, (el) => el.click());
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
