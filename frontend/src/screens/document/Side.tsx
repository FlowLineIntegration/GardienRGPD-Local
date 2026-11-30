/* Panneau de droite : bilan, appel à l'analyse ou installation de l'IA, une fiche par passage signalé.
   Right pane: summary, analysis call-to-action or AI install, one card per flagged passage.
   Contrat C1-C3 : une analyse incomplète le dit et se reprend ; « Appliquer les recommandations » attend la fin de
   l'analyse et ne vaut que pour les passages analysés par l'IA. / An incomplete analysis says so and can be resumed;
   "Apply the recommendations" waits for the analysis to end and only covers AI-analysed passages. */

import { forwardRef, useEffect, useId, useState } from "react";
import { BrainCircuit, Check, Download, Eye, RefreshCw, RotateCcw, Sparkles, TriangleExclamationPoint, Undo2 } from "lucide-react";
import type { Decision, DocumentDetail, Section, TaxonomyCategory } from "../../api/types";
import { api } from "../../api/client";
import { useT } from "../../i18n";
import { Button } from "../../components/Button";
import { IncompleteBadge, RiskBadge, RiskGauge, RiskIcon } from "../../components/Badge";
import { CategoryChip } from "../../components/Chip";
import { ProgressBar } from "../../components/ProgressBar";
import { SafeInline } from "../../components/SafeMarkdown";
import { Skeleton } from "../../components/Field";
import { Illustration } from "../../components/EmptyState";
import { href, refreshStatus, toast, toastError, useApp } from "../../state/store";
import { formatBytes, formatDuration, formatNumber, localized, type Lang } from "../../lib/format";
import { analysisGaps, analysisNotice, analysisOutcome, applyState, displayLevel, excerptNotes } from "../../lib/analysis";
import {
  categoriesOf,
  cueFindings,
  excerptContext,
  isDecided,
  isFlagged,
  levelCounts,
  modelFindings,
  plainSentence,
  sectionLevel,
} from "./model";
import type { ApplyOutcome } from "./useDocument";

/** L'IA locale peut-elle tourner (moteur et modèle présents) ? / can the local AI run (engine and model present)? */
function useAiInstalled(): boolean {
  return useApp((s) => {
    const st = s.status;
    if (!st) return false;
    return st.llm.state !== "missing_binary" && st.llm.state !== "missing_model" && st.models.installed.length > 0;
  });
}

/* --- Bilan / summary ------------------------------------------------------------------------------------------ */

export function Bilan({
  detail,
  onApply,
  onSeeFinal,
  onAnalyze,
}: {
  detail: DocumentDetail;
  onApply: () => Promise<ApplyOutcome>;
  onSeeFinal: () => void;
  onAnalyze: (opts?: { all?: boolean }) => Promise<boolean>;
}) {
  const t = useT();
  const lang: Lang = t.lang === "en" ? "en" : "fr";
  const aiInstalled = useAiInstalled();
  const [busy, setBusy] = useState(false);
  const [reBusy, setReBusy] = useState(false);
  const [allIds, setAllIds] = useState(false);
  const applyNoteId = useId();
  const sections = detail.sections;
  const counts = levelCounts(sections);
  const flagged = sections.filter(isFlagged).length;
  const outcome = analysisOutcome(detail);
  const finished = outcome === "done" || outcome === "partial";
  const running = outcome === "running" || outcome === "queued";
  // Pas de niveau avant la fin de l'analyse ; incomplète : niveau provisoire, jamais « aucun risque ».
  // No level before the analysis ends; partial: provisional level, never "no risk".
  const view = displayLevel(detail);
  const apply = applyState(detail);
  const notice = analysisNotice(detail);
  const entities = [...detail.entities].sort((a, b) => b.count - a.count);
  const totalIds = entities.reduce((a, e) => a + e.count, 0) || detail.identifiers_masked;
  const visibleEntities = allIds ? entities : entities.slice(0, 5);
  const applyNote = !apply.enabled && apply.block ? t.bilan.applyBlocked[apply.block] : apply.applicable < apply.pending ? t.bilan.applyScope(apply.applicable) : null;

  return (
    <section className={`bilan risk-${view.level ?? "none"}`} aria-labelledby="bilan-title">
      <h2 id="bilan-title" className="pane-title">
        {t.bilan.title}
      </h2>
      <div className="bilan-level">
        <RiskGauge level={view.level} label={t.risk.level} />
        {view.level ? (
          <RiskBadge level={view.level} large provisional={view.provisional} />
        ) : view.provisional ? (
          <IncompleteBadge large />
        ) : (
          <span className="risk-badge risk-none risk-badge-lg">{running ? t.risk.running : t.risk.none}</span>
        )}
      </div>
      {sections.length && (finished || running) ? (
        <p className="bilan-summary">
          {t.bilan.summary(flagged, sections.length)} {finished ? t.bilan.pending(apply.pending) : ""}
        </p>
      ) : sections.length ? (
        <p className="bilan-summary muted">{t.bilan.notAnalyzed}</p>
      ) : null}
      {notice ? (
        // Contrat C8 : montrée quel que soit l'état (« rerun_failed » arrive avec l'état « done »).
        // Contract C8: shown whatever the state (rerun_failed comes with state "done").
        <p className="bilan-note bilan-error" role="status">
          <TriangleExclamationPoint aria-hidden="true" />
          <span>{localized(notice, lang)}</span>
        </p>
      ) : null}
      {view.provisional ? <p className="bilan-note">{t.bilan.provisional}</p> : null}
      {running ? (
        <div className="bilan-progress" aria-live="polite">
          <ProgressBar value={detail.analysis.done} max={detail.analysis.total || sections.length || 1} label={t.doc.steps.analysis} />
          <p className="meta">
            {t.doc.progress(detail.analysis.done, detail.analysis.total || sections.length)} · {t.bilan.runningLevel}
          </p>
        </div>
      ) : null}

      {apply.show ? (
        <div className="bilan-apply">
          <Button
            variant="primary"
            wide
            icon={<Sparkles aria-hidden="true" />}
            busy={busy}
            disabled={!apply.enabled}
            aria-describedby={applyNote ? applyNoteId : undefined}
            onClick={async () => {
              setBusy(true);
              const res = await onApply();
              setBusy(false);
              if (res === "ok") toast("success", t.bilan.applied, { label: t.bilan.seeFinal, run: onSeeFinal });
              else if (res === "running") toast("warning", t.bilan.analysisRunning);
            }}
          >
            {t.bilan.apply}
          </Button>
          {applyNote ? (
            <p id={applyNoteId} className="hint">
              {applyNote}
            </p>
          ) : null}
        </div>
      ) : finished && flagged > 0 && detail.final_markdown ? (
        <Button variant="secondary" wide icon={<Eye aria-hidden="true" />} onClick={onSeeFinal}>
          {t.bilan.seeFinal}
        </Button>
      ) : null}

      <div className="bilan-block">
        <h3 className="bilan-h">
          <span>{t.bilan.identifiers}</span>
          <span className="bilan-count num">{formatNumber(totalIds, lang)}</span>
        </h3>
        {entities.length === 0 ? (
          <p className="meta">{t.bilan.identifiersNone}</p>
        ) : (
          <ul className="ent-list">
            {visibleEntities.map((e) => (
              <li key={e.label} className="ent">
                <span className="ent-tag">{e.label}</span>
                <span className="ent-desc">{lang === "en" ? e.en : e.fr}</span>
                <span className="ent-n num">{formatNumber(e.count, lang)}</span>
              </li>
            ))}
          </ul>
        )}
        {entities.length > 5 ? (
          <button type="button" className="link-btn" onClick={() => setAllIds((v) => !v)} aria-expanded={allIds}>
            {allIds ? t.common.less : `${t.common.more} (${entities.length - 5})`}
          </button>
        ) : null}
      </div>

      {sections.length && (finished || running) ? (
        <div className="bilan-block">
          <h3 className="bilan-h">{t.bilan.passages}</h3>
          <ul className="lvl-list">
            {(["eleve", "moyen", "faible", "aucun"] as const).map((l) => (
              <li key={l} className={`lvl risk-${l}${counts[l] ? "" : " is-zero"}`}>
                <RiskIcon level={l} />
                <span className="lvl-word">{t.risk[l]}</span>
                <span className="lvl-n num">{formatNumber(counts[l], lang)}</span>
              </li>
            ))}
            {counts.waiting ? (
              <li className="lvl risk-none">
                <span className="dot-sq is-dashed" aria-hidden="true" />
                <span className="lvl-word">{t.doc.outline.waiting}</span>
                <span className="lvl-n num">{formatNumber(counts.waiting, lang)}</span>
              </li>
            ) : null}
            {counts.failed ? (
              <li className="lvl risk-none is-failed">
                <span className="dot-sq is-err" aria-hidden="true" />
                <span className="lvl-word">{t.doc.outline.failed}</span>
                <span className="lvl-n num">{formatNumber(counts.failed, lang)}</span>
              </li>
            ) : null}
          </ul>
        </div>
      ) : null}

      {detail.analysis.model && finished ? (
        <p className="bilan-model meta">
          {t.bilan.model(detail.analysis.model)}
          {detail.analysis.duration_ms ? ` · ${t.bilan.duration(formatDuration(detail.analysis.duration_ms, t))}` : ""}
        </p>
      ) : null}
      {outcome === "done" && aiInstalled ? (
        <button
          type="button"
          className="link-btn bilan-reanalyze"
          disabled={reBusy}
          onClick={async () => {
            setReBusy(true);
            if (await onAnalyze({ all: true })) toast("info", t.analyze.started);
            setReBusy(false);
          }}
        >
          <RefreshCw aria-hidden="true" />
          {t.bilan.reanalyze}
        </button>
      ) : null}
      <p className="notice">{t.bilan.notice}</p>
    </section>
  );
}

/* --- Appel à l'analyse / analysis call-to-action ---------------------------------------------------------------- */

export function AnalyzePanel({ detail, onAnalyze }: { detail: DocumentDetail; onAnalyze: (opts?: { all?: boolean }) => Promise<boolean> }) {
  const t = useT();
  const lang: Lang = t.lang === "en" ? "en" : "fr";
  const status = useApp((s) => s.status);
  const [busy, setBusy] = useState<string | null>(null);
  const titleId = useId();
  const llm = status?.llm;
  const models = status?.models;
  const dl = models?.download;
  const downloading = dl && (dl.state === "running" || dl.state === "verifying");
  const cues = detail.sections.reduce((a, s) => a + cueFindings(s).length, 0);
  const selected = models?.catalog?.find((m) => m.key === models.selected);
  const size = selected?.size ?? dl?.total ?? 5_990_551_040;
  const outcome = analysisOutcome(detail);
  const gaps = analysisGaps(detail);

  const run = async (key: string, opts: { all?: boolean }, done: string) => {
    setBusy(key);
    if (await onAnalyze(opts)) toast("info", done);
    setBusy(null);
  };

  if (outcome === "queued") {
    return (
      <div className="panel panel-quiet" role="status">
        <p>{t.doc.queued}</p>
      </div>
    );
  }

  const partialNote = outcome === "partial" ? <p className="panel-lead">{t.analyze.partialBody(gaps.missing, gaps.failed)}</p> : null;

  if (llm?.state === "missing_binary") {
    return (
      <div className="panel panel-warn" role="note">
        <h3 className="panel-title">{outcome === "partial" ? t.analyze.partialTitle : t.analyze.title}</h3>
        {partialNote}
        <p>{t.analyze.runtimeMissing}</p>
      </div>
    );
  }

  if (llm?.state === "missing_model" || (models && models.installed.length === 0)) {
    return (
      <div className="panel panel-install">
        <Illustration name="ai" size={112} />
        <h3 className="panel-title">{t.analyze.installTitle}</h3>
        {partialNote}
        <p>{t.analyze.installBody}</p>
        {downloading && dl ? (
          <div className="dl-inline" aria-live="polite">
            <ProgressBar value={dl.received} max={dl.total || 1} label={t.analyze.downloading} />
            <p className="meta num">
              {t.settings.ai.downloadOf(formatBytes(dl.received, t, lang), formatBytes(dl.total, t, lang))}
              {dl.eta_s ? ` · ${t.settings.ai.eta(formatDuration(dl.eta_s * 1000, t))}` : ""}
            </p>
          </div>
        ) : (
          <Button
            variant="primary"
            wide
            icon={<Download aria-hidden="true" />}
            busy={busy === "dl"}
            onClick={async () => {
              if (!models) return;
              setBusy("dl");
              try {
                await api.downloadModel(models.selected);
                await refreshStatus();
              } catch (err) {
                toastError(err);
              } finally {
                setBusy(null);
              }
            }}
          >
            {t.settings.ai.download(formatBytes(size, t, lang))}
          </Button>
        )}
        <p className="meta">
          {t.settings.ai.downloadOnce} <a href={href("/settings/ai")}>{t.common.learnMore}</a>
        </p>
        {cues ? <p className="meta">{t.analyze.cues(cues)}</p> : null}
      </div>
    );
  }

  if (outcome === "partial") {
    return (
      <section className="panel panel-warn panel-partial" aria-labelledby={titleId}>
        <h3 id={titleId} className="panel-title">
          {t.analyze.partialTitle}
        </h3>
        {partialNote}
        <Button
          variant="primary"
          wide
          icon={<RotateCcw aria-hidden="true" />}
          busy={busy === "resume"}
          disabled={busy !== null && busy !== "resume"}
          onClick={() => void run("resume", {}, t.analyze.resumed)}
        >
          {t.analyze.resume}
        </Button>
        <p className="meta">{t.analyze.resumeHint}</p>
        <Button
          variant="secondary"
          small
          icon={<RefreshCw aria-hidden="true" />}
          busy={busy === "all"}
          disabled={busy !== null && busy !== "all"}
          onClick={() => void run("all", { all: true }, t.analyze.started)}
        >
          {t.analyze.reanalyze}
        </Button>
      </section>
    );
  }

  const failed = outcome === "error";
  return (
    <div className="panel panel-cta">
      <h3 className="panel-title">{failed ? t.analyze.failedTitle : t.analyze.title}</h3>
      <p>{t.analyze.body}</p>
      <Button
        variant="primary"
        wide
        icon={<BrainCircuit aria-hidden="true" />}
        busy={busy === "start"}
        onClick={() => void run("start", {}, t.analyze.started)}
      >
        {failed ? t.analyze.retry : t.analyze.button}
      </Button>
      <p className="meta">{t.analyze.duration}</p>
      {cues ? <p className="meta">{t.analyze.cues(cues)}</p> : null}
    </div>
  );
}

/* --- Fiche d'un passage / passage card -------------------------------------------------------------------------- */

export interface PassageCardProps {
  section: Section;
  number: number;
  active: boolean;
  cats: Map<string, TaxonomyCategory>;
  onDecide: (sectionId: string, decision: Decision, note?: string | null) => Promise<boolean>;
  onShowInText: (id: string) => void;
  onActivate: (id: string) => void;
}

const DECISIONS: Exclude<Decision, "pending">[] = ["mask_excerpts", "mask_section", "keep"];

export const PassageCard = forwardRef<HTMLElement, PassageCardProps>(function PassageCard(
  { section: s, number, active, cats, onDecide, onShowInText, onActivate },
  ref,
) {
  const t = useT();
  const lang: Lang = t.lang === "en" ? "en" : "fr";
  const titleId = useId();
  const noteId = useId();
  const level = sectionLevel(s) ?? "faible";
  const [note, setNote] = useState(s.note ?? "");
  const [savingNote, setSavingNote] = useState(false);
  useEffect(() => setNote(s.note ?? ""), [s.note]);

  const sentence = plainSentence(s, t, lang, cats);
  const recommend = s.recommended ? t.card.recommend[s.recommended] : "";
  const model = modelFindings(s);
  const cues = cueFindings(s);
  // Aucun extrait citable : seul le masquage du passage est possible. Sinon, chaque extrait non cité le dit lui-même.
  // No quotable excerpt: only whole-passage masking. Otherwise each unquoted excerpt says so itself.
  const { canExcerpt, wholeOnly: noExcerpt } = excerptNotes(s.findings);
  const decided = isDecided(s.decision);
  const shownFindings = model.length ? model : cues;

  return (
    <article
      ref={ref}
      id={`card-${s.id}`}
      tabIndex={-1}
      className={`pcard risk-${level}${active ? " is-active" : ""}${decided ? " is-decided" : ""}`}
      aria-labelledby={titleId}
      onClick={() => onActivate(s.id)}
    >
      <header className="pcard-head">
        <h3 id={titleId} className="pcard-title">
          {t.card.passage(number)}
          {s.page ? <span className="pcard-page"> · {t.card.page(s.page)}</span> : null}
        </h3>
        <RiskBadge level={level} />
      </header>

      <div className="pcard-cats">
        {categoriesOf(s).map((c) => (
          <CategoryChip key={c} code={c} cat={cats.get(c)} lang={lang} />
        ))}
      </div>

      <p className="pcard-sentence">
        {sentence} {recommend ? <b>{recommend}</b> : null}
      </p>

      {shownFindings.map((f, i) => {
        const ctx = f.excerpt ? excerptContext(s.text, f.excerpt) : null;
        return (
          <div key={i} className="pcard-finding">
            {ctx ? (
              <blockquote className="pcard-excerpt">
                <SafeInline text={ctx.text} decos={[{ s: ctx.s, e: ctx.e, cls: `ex ex-strong risk-${f.level}` }]} />
              </blockquote>
            ) : f.excerpt ? (
              <blockquote className="pcard-excerpt">
                <SafeInline text={t.card.quote(f.excerpt)} />
              </blockquote>
            ) : null}
            {f.source === "modele" && f.reason ? (
              <p className="pcard-reason">
                <span className="pcard-why">{t.card.why}</span>
                {/* Les raisons viennent de l'IA, en français / reasons come from the AI, in French. */}
                <span lang="fr">{f.reason}</span>
              </p>
            ) : null}
            {f.source === "modele" && !f.verified && canExcerpt ? <p className="pcard-warn pcard-warn-sm">{t.card.unverifiedOne}</p> : null}
            <p className="pcard-source">
              <span className={f.source === "modele" ? "src-tag src-model" : "src-tag src-cue"}>
                {f.source === "modele" ? t.card.sourceModel : t.card.sourceCue}
              </span>
            </p>
          </div>
        );
      })}

      {noExcerpt ? <p className="pcard-warn">{t.card.unverified}</p> : null}
      {!s.ok ? <p className="pcard-warn">{t.card.failed}</p> : null}

      <div className="pcard-decide">
        <p className="pcard-decide-label" id={`${titleId}-d`}>
          {t.card.decisionLabel}
        </p>
        <div className="decide-group" role="group" aria-labelledby={`${titleId}-d`}>
          {DECISIONS.map((d) => {
            const on = s.decision === d;
            const disabled = d === "mask_excerpts" && !canExcerpt;
            return (
              <button
                key={d}
                type="button"
                className={`decide decide-${d}${on ? " is-on" : ""}`}
                aria-pressed={on}
                disabled={disabled}
                onClick={(e) => {
                  e.stopPropagation();
                  if (!on) void onDecide(s.id, d, d === "keep" ? note || null : undefined);
                }}
              >
                <span className="decide-mark" aria-hidden="true">
                  {on ? <Check className="decide-check" strokeWidth={3} /> : null}
                </span>
                <span className="decide-label">{t.card.actions[d]}</span>
                {s.recommended === d ? <span className="decide-rec">{t.card.recommended}</span> : null}
              </button>
            );
          })}
        </div>
        {/* Contrat C2b : l'IA a trouvé d'autres extraits après la décision et les a masqués aussi (jamais retirés).
            Contract C2b: the AI found more excerpts after the decision and masked them too (never removed). */}
        {s.decision_extended ? (
          <p className="pcard-extended" role="note">
            <Sparkles aria-hidden="true" />
            <span>{t.card.extended}</span>
          </p>
        ) : null}
      </div>

      {s.decision === "keep" ? (
        <div className="pcard-note" onClick={(e) => e.stopPropagation()}>
          <label htmlFor={noteId} className="field-label">
            {t.card.noteLabel}
          </label>
          <p className="hint">{t.card.noteHint}</p>
          <textarea id={noteId} className="input textarea" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          {note !== (s.note ?? "") ? (
            <Button
              small
              variant="secondary"
              busy={savingNote}
              onClick={async () => {
                setSavingNote(true);
                if (await onDecide(s.id, "keep", note || null)) toast("success", t.card.noteSaved);
                setSavingNote(false);
              }}
            >
              {t.card.noteSave}
            </Button>
          ) : null}
        </div>
      ) : null}

      <footer className="pcard-foot">
        <button
          type="button"
          className="link-btn"
          onClick={(e) => {
            e.stopPropagation();
            onShowInText(s.id);
          }}
        >
          <Eye aria-hidden="true" />
          {t.card.showInText}
        </button>
        {decided ? (
          <button
            type="button"
            className="link-btn"
            onClick={(e) => {
              e.stopPropagation();
              void onDecide(s.id, "pending", null);
            }}
          >
            <Undo2 aria-hidden="true" />
            {t.card.undo}
          </button>
        ) : null}
      </footer>
    </article>
  );
});

export function SideSkeleton() {
  return (
    <div className="bilan">
      <Skeleton lines={2} />
      <Skeleton lines={4} />
    </div>
  );
}
