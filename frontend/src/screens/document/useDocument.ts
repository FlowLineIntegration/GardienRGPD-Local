/* Détail d'un document, tenu à jour par les événements du serveur / document detail, kept live by server events. */

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../../api/client";
import type { Decision, DocumentDetail, Section } from "../../api/types";
import { PREPARING_POLL_MS, isPreparing } from "../../lib/exports";
import { onServerEvent, toastError, upsertDoc } from "../../state/store";

/** Issue de « Appliquer les recommandations » : faite, refusée car l'analyse tourne (409, contrat C3), ou erreur.
 *  Outcome of "apply": done, refused because the analysis is running (409, contract C3), or error. */
export type ApplyOutcome = "ok" | "running" | "error";

export interface DocumentState {
  detail: DocumentDetail | null;
  loading: boolean;
  notFound: boolean;
  error: ApiError | null;
  reload: () => Promise<void>;
  decide: (sectionId: string, decision: Decision, note?: string | null) => Promise<boolean>;
  applyRecommendations: () => Promise<ApplyOutcome>;
  /** Contrat C1 : sans option, reprend (passages sans résultat valable) ; {all: true} réanalyse tout.
   *  Contract C1: without options, resumes (passages without a valid result); {all: true} re-analyses everything. */
  analyze: (opts?: { all?: boolean }) => Promise<boolean>;
  cancel: () => Promise<boolean>;
}

function summaryOf(d: DocumentDetail) {
  // Les champs du résumé suffisent à la liste / summary fields are enough for the list.
  const { settings: _s, entities: _e, explain: _x, warnings: _w, dropped: _d, tabular: _t, protected_markdown: _p, final_markdown: _f, final_counts: _c, sections: _sec, analysis: _a, file_export: _fe, export_title: _et, ...summary } = d;
  return summary;
}

export function useDocument(id: string): DocumentState {
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const statusRef = useRef<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const d = await api.document(id);
      statusRef.current = d.status;
      setDetail(d);
      setError(null);
      setNotFound(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setNotFound(true);
      else setError(err instanceof ApiError ? err : ApiError.network());
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    setLoading(true);
    setDetail(null);
    void reload();
  }, [reload]);

  // Fichier dans son format en préparation (après « ready », par un travailleur de fond) : le détail est relu toutes
  // les 2 s jusqu'à ce que l'état change ; arrêt quand l'écran se ferme. Une relecture à la fois.
  // Same-format file being prepared: the detail is read again every 2 s until the state changes; stops on unmount.
  // One read at a time.
  const preparing = isPreparing(detail);
  useEffect(() => {
    if (!preparing) return;
    let stopped = false;
    let timer: number | null = null;
    const tick = async () => {
      timer = null;
      await reload();
      if (!stopped) timer = window.setTimeout(() => void tick(), PREPARING_POLL_MS);
    };
    timer = window.setTimeout(() => void tick(), PREPARING_POLL_MS);
    return () => {
      stopped = true;
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [preparing, reload]);

  useEffect(
    () =>
      onServerEvent((e) => {
        if (e.type === "section.analyzed" && e.document_id === id) {
          setDetail((d) => {
            if (!d) return d;
            const has = d.sections.some((s) => s.id === e.section.id);
            const sections: Section[] = has
              ? d.sections.map((s) => (s.id === e.section.id ? e.section : s))
              : [...d.sections, e.section].sort((a, b) => a.index - b.index);
            return { ...d, sections };
          });
        } else if (e.type === "analysis.progress" && e.document_id === id) {
          setDetail((d) =>
            d ? { ...d, progress: { done: e.done, total: e.total }, analysis: { ...d.analysis, done: e.done, total: e.total, state: "running" } } : d,
          );
        } else if (e.type === "document.updated" && e.document.id === id) {
          const prev = statusRef.current;
          statusRef.current = e.document.status;
          // Le résumé porte l'état de l'analyse (C1) : le détail le suit / the summary carries the analysis state.
          setDetail((d) =>
            d
              ? {
                  ...d,
                  ...e.document,
                  analysis: e.document.analysis_state ? { ...d.analysis, state: e.document.analysis_state } : d.analysis,
                }
              : d,
          );
          // Fin d'une étape : on relit tout (entités, sections, version finale) / step finished: reload everything.
          if (prev !== e.document.status && ["ready", "analyzed", "error", "queued"].includes(e.document.status)) void reload();
        } else if (e.type === "document.deleted" && e.id === id) {
          setNotFound(true);
          setDetail(null);
        }
      }),
    [id, reload],
  );

  const decide = useCallback(
    async (sectionId: string, decision: Decision, note?: string | null) => {
      // Optimiste : la décision s'affiche tout de suite / optimistic: the decision shows at once.
      setDetail((d) =>
        d
          ? { ...d, sections: d.sections.map((s) => (s.id === sectionId ? { ...s, decision, note: note === undefined ? s.note : note } : s)) }
          : d,
      );
      try {
        const next = await api.decide(id, sectionId, decision, note);
        setDetail(next);
        upsertDoc(summaryOf(next));
        return true;
      } catch (err) {
        toastError(err);
        void reload();
        return false;
      }
    },
    [id, reload],
  );

  const applyRecommendations = useCallback(async (): Promise<ApplyOutcome> => {
    try {
      const next = await api.applyRecommendations(id);
      setDetail(next);
      upsertDoc(summaryOf(next));
      return "ok";
    } catch (err) {
      if (err instanceof ApiError && err.code === "analysis_running") {
        // L'analyse a démarré entre-temps : on relit l'état, l'appelant le dit / analysis started meanwhile: reload.
        void reload();
        return "running";
      }
      toastError(err);
      return "error";
    }
  }, [id, reload]);

  const analyze = useCallback(
    async (opts: { all?: boolean } = {}) => {
      try {
        const summary = await api.analyze(id, opts);
        statusRef.current = summary.status;
        // L'erreur de l'analyse précédente ne vaut plus pour celle qui part / the previous run's error no longer applies.
        setDetail((d) =>
          d
            ? { ...d, ...summary, analysis: { ...d.analysis, error: null, state: summary.status === "analyzing" ? "running" : "queued" } }
            : d,
        );
        upsertDoc(summary);
        return true;
      } catch (err) {
        toastError(err);
        return false;
      }
    },
    [id],
  );

  const cancel = useCallback(async () => {
    try {
      const summary = await api.cancel(id);
      statusRef.current = summary.status;
      upsertDoc(summary);
      await reload();
      return true;
    } catch (err) {
      toastError(err);
      return false;
    }
  }, [id, reload]);

  return { detail, loading, notFound, error, reload, decide, applyRecommendations, analyze, cancel };
}
