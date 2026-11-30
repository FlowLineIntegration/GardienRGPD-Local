/* Garde réseau : titre de la carte selon l'état réel (barre latérale, accueil).
   Network guard: card headline from the actual state (sidebar, home). Never "nothing leaves" above a non-zero
   counter, a running download or an inactive guard. */

import type { ReactNode } from "react";
import { Download, ShieldAlert, ShieldCheck } from "lucide-react";
import type { NetworkStatus } from "../api/types";
import type { Dict } from "../i18n";
import { trustState, type TrustState } from "../lib/analysis";
import { useApp } from "../state/store";

/** Titre et icône de la carte réseau / network card headline and icon. */
export function trustHeadline(state: TrustState, t: Dict): { text: string; warn: boolean; icon: ReactNode } {
  switch (state) {
    case "guard_off":
      return { text: t.side.titleGuardOff, warn: true, icon: <ShieldAlert aria-hidden="true" /> };
    case "download":
      return { text: t.side.titleDownload, warn: false, icon: <Download aria-hidden="true" /> };
    case "outbound":
      return { text: t.side.titleOutbound, warn: true, icon: <ShieldAlert aria-hidden="true" /> };
    default:
      return { text: t.side.title, warn: false, icon: <ShieldCheck aria-hidden="true" /> };
  }
}

/** État de la garde réseau, téléchargement de l'IA locale compris / guard state, local AI download included. */
export function useTrust(): { state: TrustState; net: NetworkStatus | undefined } {
  const net = useApp((s) => s.status?.network);
  const downloading = useApp((s) => {
    const dl = s.status?.models.download;
    return Boolean(dl && (dl.state === "running" || dl.state === "verifying") && dl.kind !== "import");
  });
  return { state: trustState(net, downloading), net };
}

/** Claude Desktop est-il connecté (fichier de configuration lu au démarrage) ? / is Claude Desktop connected? */
export function useClaudeConnected(): boolean {
  return useApp((s) => s.claude?.desktop.configs.some((c) => c.connected) ?? false);
}
