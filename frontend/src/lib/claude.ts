/* Connexion de Claude Desktop (pur, testé) / Claude Desktop connection (pure, tested).
   GET /api/claude : chaque fichier de configuration a `connected` (vrai seulement si l'entrée lance ce serveur-ci) et
   `state` : connected | stale | disconnected. « stale » : l'entrée est la nôtre mais ne lance plus l'application
   (déplacée, ou dossier de données changé) ; « Reconnecter » (POST /api/claude/connect) la réécrit.
   Each config has `connected` and `state`; "stale": our entry no longer starts the app; Reconnect rewrites it. */

import type { ClaudeConfig, ClaudeConfigState, ClaudeStatus } from "../api/types";

/** État d'un fichier ; un serveur plus ancien ne donne que `connected` / state of one file (older server: derived). */
export function configState(c: ClaudeConfig): ClaudeConfigState {
  if (c.state === "connected" || c.state === "stale" || c.state === "disconnected") return c.state;
  return c.connected ? "connected" : "disconnected";
}

export interface ClaudeSummary {
  /** connected : au moins un fichier lance ce serveur ; stale : aucun, mais une entrée périmée existe.
   *  connected: at least one file starts this server; stale: none does, but an outdated entry exists. */
  state: ClaudeConfigState;
  /** Fichiers dont l'entrée est périmée / files whose entry is outdated. */
  stale: number;
}

export function claudeSummary(info: Pick<ClaudeStatus, "desktop"> | null | undefined): ClaudeSummary {
  const states = (info?.desktop.configs ?? []).map(configState);
  const stale = states.filter((s) => s === "stale").length;
  if (states.includes("connected")) return { state: "connected", stale };
  return { state: stale ? "stale" : "disconnected", stale };
}

export type ClaudeAction = "connect" | "reconnect" | "disconnect";

/** Boutons de la carte Claude Desktop, dans l'ordre. « Reconnecter » dès qu'une configuration est périmée, même si une
 *  autre est connectée : POST /api/claude/connect réécrit toutes les configurations.
 *  Buttons of the Claude Desktop card, in order. "Reconnect" whenever a config is stale, even when another one is
 *  connected: POST /api/claude/connect rewrites every config. */
export function claudeActions(summary: ClaudeSummary): ClaudeAction[] {
  if (summary.stale > 0) return ["reconnect", "disconnect"];
  if (summary.state === "connected") return ["disconnect"];
  return ["connect"];
}
