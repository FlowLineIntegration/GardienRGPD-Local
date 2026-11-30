/* Document (le cœur) : en-tête, avancement, trois panneaux (plan · texte · bilan et fiches).
   Document (the heart): header, progress, three panes (outline · text · summary and cards).
   Sous ~64 em de large, le plan passe dans un tiroir / below ~64 em wide, the outline moves into a drawer. */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Copy, FileDown, ListTree, Trash, X } from "lucide-react";
import { useT } from "../i18n";
import { Button, IconButton } from "../components/Button";
import { IncompleteBadge, RiskBadge } from "../components/Badge";
import { ConfirmDialog } from "../components/Dialog";
import { EmptyState } from "../components/EmptyState";
import { Menu } from "../components/Menu";
import { ProgressBar } from "../components/ProgressBar";
import { Stepper, type StepItem } from "../components/Stepper";
import { Tabs } from "../components/Tabs";
import { TagText } from "../components/SafeMarkdown";
import { Skeleton } from "../components/Field";
import { copyText, deleteDocument, href, isExporting, navigate, pick, saveExport, setQuery, toast, useApp } from "../state/store";
import { formatWhen, kindKey, warningText, type Lang } from "../lib/format";
import { exportChoices, exportFileName, fileNotes } from "../lib/exports";
import { useDocument } from "./document/useDocument";
import { DocumentText, type TextTab } from "./document/DocumentText";
import { Outline } from "./document/Outline";
import { AnalyzePanel, Bilan, PassageCard, SideSkeleton } from "./document/Side";
import { PROCESSING_STATUSES, isFlagged } from "./document/model";
import { activeView, analysisOutcome, displayLevel, needsShareConfirm, shareWarning, textViews } from "../lib/analysis";

const WIDE_EM = 60;

function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/** Fait défiler un panneau jusqu'à un élément, sans toucher aux autres ascendants / scrolls one pane only. */
function scrollWithin(container: HTMLElement | null, el: HTMLElement | null, align: "start" | "center" = "start") {
  if (!container || !el) return;
  const c = container.getBoundingClientRect();
  const r = el.getBoundingClientRect();
  const offset = r.top - c.top + container.scrollTop;
  const top = align === "center" ? offset - Math.max(24, (c.height - r.height) / 2) : offset - 16;
  container.scrollTo({ top: Math.max(0, top), behavior: prefersReducedMotion() ? "auto" : "smooth" });
}

/** Largeur d'un élément, en em de sa propre police / element width in em of its own font. */
function useWidthEm(el: HTMLElement | null): number | null {
  const [em, setEm] = useState<number | null>(null);
  useEffect(() => {
    if (!el) return;
    const measure = () => {
      const fs = parseFloat(getComputedStyle(el).fontSize) || 18;
      setEm(el.clientWidth / fs);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return em;
}

export function DocumentScreen({ id }: { id: string }) {
  const t = useT();
  const lang = useApp((s) => s.lang) as Lang;
  const taxonomy = useApp((s) => s.taxonomy);
  const query = useApp((s) => s.route.query);
  // Un export de ce document tourne : l'Exporter est grisé jusqu'à sa fin / an export runs: Export greyed out.
  const exporting = useApp((s) => isExporting(s, id));
  const doc = useDocument(id);
  const { detail } = doc;
  const cats = useMemo(() => new Map((taxonomy?.categories ?? []).map((c) => [c.code, c])), [taxonomy]);

  // Contrat C20 : un tableur n'offre pas la vue « Original » ; « ?tab=original » y mène à la version protégée.
  // Contract C20: a spreadsheet offers no "Original" view; "?tab=original" leads to the protected version.
  const views = textViews(detail);
  const tab: TextTab = activeView(query.tab, views);
  const activeId = query.section ?? null;
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmCopy, setConfirmCopy] = useState(false);

  const [work, setWork] = useState<HTMLDivElement | null>(null);
  const textPane = useRef<HTMLDivElement>(null);
  const sidePane = useRef<HTMLDivElement>(null);
  const drawerRef = useRef<HTMLElement>(null);
  const drawerToggle = useRef<HTMLButtonElement>(null);
  const widthEm = useWidthEm(work);
  const narrow = widthEm !== null && widthEm < WIDE_EM;
  const viewLabels: Record<TextTab, string> = {
    protected: narrow ? t.doc.tabs.protectedShort : t.doc.tabs.protected,
    original: t.doc.tabs.original,
    final: narrow ? t.doc.tabs.finalShort : t.doc.tabs.final,
  };

  const sections = detail?.sections ?? [];
  const flagged = useMemo(() => sections.filter(isFlagged), [sections]);
  const numbers = useMemo(() => new Map(sections.map((s, i) => [s.id, i + 1])), [sections]);
  const shownSections = onlyFlagged ? flagged : sections;

  const showCard = useCallback((sid: string, focus: boolean) => {
    const card = document.getElementById(`card-${sid}`);
    scrollWithin(sidePane.current, card, "start");
    if (focus && card) card.focus({ preventScroll: true });
  }, []);

  const showInText = useCallback((sid: string) => {
    const el = document.getElementById(`sec-${sid}`);
    scrollWithin(textPane.current, el, "center");
  }, []);

  /** Passage choisi dans le texte : sa fiche vient à lui / passage picked in the text: its card comes to it. */
  const selectFromText = useCallback(
    (sid: string) => {
      setQuery({ section: sid });
      requestAnimationFrame(() => showCard(sid, true));
    },
    [showCard],
  );

  const selectFromOutline = (sid: string) => {
    setQuery({ section: sid, tab: tab === "protected" ? null : "protected" });
    setDrawer(false);
    requestAnimationFrame(() => {
      showInText(sid);
      if (flagged.some((s) => s.id === sid)) showCard(sid, false);
    });
  };

  const selectFromCard = (sid: string) => {
    setQuery({ section: sid, tab: null });
    requestAnimationFrame(() => showInText(sid));
  };

  // Passage indiqué dans l'adresse : on y va une fois le texte affiché / passage in the address: go there once shown.
  const jumped = useRef(false);
  useEffect(() => {
    if (jumped.current || !detail || !activeId || !sections.length) return;
    jumped.current = true;
    requestAnimationFrame(() => {
      showInText(activeId);
      showCard(activeId, false);
    });
  }, [detail, activeId, sections.length, showCard, showInText]);

  // Tiroir du plan : Échap ferme, focus rendu / outline drawer: Esc closes, focus returned.
  useEffect(() => {
    if (!drawer) return;
    drawerRef.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setDrawer(false);
        drawerToggle.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [drawer]);
  useEffect(() => {
    if (!narrow) setDrawer(false);
  }, [narrow]);

  if (doc.notFound) {
    return (
      <div className="page">
        <EmptyState
          illustration="search"
          title={t.doc.notFoundTitle}
          body={t.doc.notFound}
          action={
            <Button variant="primary" onClick={() => navigate("/library")}>
              {t.doc.back}
            </Button>
          }
        />
      </div>
    );
  }
  if (doc.error && !detail) {
    return (
      <div className="page">
        <EmptyState
          illustration="error"
          title={t.errors.loadFailed}
          body={pick(doc.error, lang)}
          action={
            <Button variant="primary" onClick={() => void doc.reload()}>
              {t.common.retry}
            </Button>
          }
        />
      </div>
    );
  }

  const status = detail?.status;
  const processing = status ? PROCESSING_STATUSES.has(status) : false;
  const outcome = detail ? analysisOutcome(detail) : "none";
  const analysedFully = outcome === "done";
  const levelView = detail ? displayLevel(detail) : { level: null, provisional: false };
  const share = detail ? shareWarning(detail) : { pending: 0, incomplete: false };
  const pending = share.pending;
  const kind = detail ? t.kinds[detail.source === "paste" ? "paste" : kindKey(detail.kind)] : "";
  const meta = detail
    ? [
        kind,
        detail.pages ? t.doc.pages(detail.pages) : null,
        detail.chars ? t.doc.chars(detail.chars) : null,
        t.doc.added(formatWhen(detail.created_at, t, lang)),
        detail.source === "claude" ? t.source.claude : null,
      ].filter(Boolean)
    : [];

  const steps: StepItem[] = detail
    ? [
        { label: t.doc.steps.reading, state: status === "converting" ? "current" : "done" },
        {
          label: t.doc.steps.masking,
          state: status === "converting" ? "waiting" : status === "anonymizing" ? "current" : "done",
        },
        {
          label: t.doc.steps.analysis,
          state: status === "queued" || status === "analyzing" ? "current" : status === "analyzed" ? "done" : "waiting",
          detail:
            status === "analyzing"
              ? t.doc.progress(detail.analysis.done, detail.analysis.total || sections.length)
              : status === "queued"
                ? t.status.queued
                : undefined,
        },
      ]
    : [];

  // Menu Exporter (SPEC §11) : le fichier dans le format du document d'abord (grisé, avec une roue, tant qu'il se
  // prépare), puis le PDF et le Word en texte seul, puis les exports en texte ; le nom proposé vient du titre public
  // (export_title), jamais du titre stocké. Si le fichier ne peut pas être recréé (file_final_failed), le message
  // d'erreur offre le Word en texte seul, d'un clic.
  // Export menu: the same-format file first (greyed out, with a spinner, while being prepared), then the text-only
  // PDF and Word files, then the text exports; the proposed name comes from the public title, never the stored one.
  // When the file cannot be rebuilt, the error toast offers the text-only Word file in one click.
  const exportTexts = {
    exported: t.doc.exported,
    downloaded: t.doc.downloaded,
    reveal: t.doc.reveal,
    exporting: t.doc.exporting,
    textDocx: t.doc.exportTextDocx,
  };
  const exportItems = exportChoices(detail, t).map((choice) => ({
    key: choice.key,
    label: choice.label,
    hint: choice.hint,
    disabled: choice.preparing,
    busy: choice.preparing,
    onSelect: () => {
      if (!detail || choice.preparing) return;
      const docxName = exportFileName(detail, { format: "docx", ext: "docx" }, t);
      void saveExport(detail.id, choice.format, choice.ext, exportFileName(detail, choice, t), exportTexts, docxName);
    },
  }));

  const outline = (
    <Outline
      sections={sections}
      activeId={activeId}
      onSelect={selectFromOutline}
      onlyFlagged={onlyFlagged}
      setOnlyFlagged={setOnlyFlagged}
      showGaps={outcome === "running" || outcome === "queued" || outcome === "partial"}
    />
  );

  // Avant l'analyse, en échec ou incomplète : l'appel à (re)lancer ou reprendre l'analyse vient en premier.
  // Before the analysis, failed or incomplete: the call to run or resume the analysis comes first.
  const showCta =
    detail &&
    !processing &&
    status !== "error" &&
    (outcome === "none" || outcome === "unavailable" || outcome === "error" || outcome === "partial");

  const copyNow = async () => {
    if (!detail) return;
    const text = detail.final_markdown ?? detail.protected_markdown;
    if (!(await copyText(text))) {
      toast("error", t.common.copyFailed);
      return;
    }
    const clean = analysedFully && flagged.length === 0;
    toast("success", detail.final_markdown ? t.doc.copiedFinal : clean ? t.doc.copiedProtected : t.doc.copiedProtectedRaw);
  };

  const shareNotes = [
    share.pending > 0 ? t.doc.exportMenu.pending(share.pending) : null,
    share.incomplete ? t.doc.shareIncomplete : null,
  ].filter((x): x is string => x !== null);
  // Après les décisions en attente : ce que le fichier dans son format ne reprend pas, ou pourquoi il manque.
  // After the pending decisions: what the same-format file leaves out, or why it is missing.
  const exportNotes = fileNotes(detail, t, lang);
  const copyNotes = [
    share.pending > 0 ? t.doc.copyPending(share.pending) : null,
    share.incomplete ? t.doc.shareIncomplete : null,
  ].filter((x): x is string => x !== null);

  return (
    <div className="doc">
      <header className="doc-head">
        <a className="back-link" href={href("/library")}>
          <ChevronLeft aria-hidden="true" />
          {t.doc.back}
        </a>
        <div className="doc-head-row">
          <div className="doc-head-title">
            <h1 className="doc-title" tabIndex={-1} data-screen-title title={detail?.title}>
              {detail ? <TagText text={detail.title} /> : <Skeleton lines={1} />}
            </h1>
            {detail ? <p className="doc-meta">{meta.join(" · ")}</p> : null}
          </div>
          {detail ? (
            <div className="doc-head-side">
              {levelView.level ? (
                <RiskBadge level={levelView.level} large provisional={levelView.provisional} />
              ) : levelView.provisional ? (
                <IncompleteBadge large />
              ) : null}
              <div className="doc-actions">
                {status !== "error" ? (
                  <>
                    <Button
                      icon={<Copy aria-hidden="true" />}
                      disabled={!detail.protected_markdown}
                      onClick={() => {
                        // Décisions en attente ou analyse inachevée : on le dit avant de copier (UX-13).
                        // Pending decisions or unfinished analysis: say so before copying.
                        if (needsShareConfirm(share)) setConfirmCopy(true);
                        else void copyNow();
                      }}
                    >
                      {t.doc.copy}
                    </Button>
                    <Menu
                      label={t.doc.export}
                      icon={<FileDown aria-hidden="true" />}
                      busy={exporting}
                      items={exportItems}
                      header={
                        <>
                          {shareNotes.map((n) => (
                            <span key={n} className="menu-warn">
                              {n}
                            </span>
                          ))}
                          {exportNotes.map((n, i) => (
                            <span key={n} className="menu-note" style={{ marginTop: shareNotes.length || i ? "var(--s2)" : undefined }}>
                              {n}
                            </span>
                          ))}
                          {pending === 0 ? (
                            <span style={exportNotes.length ? { display: "block", marginTop: "var(--s2)" } : undefined}>
                              {detail.final_markdown ? t.doc.exportMenu.final : t.doc.exportMenu.protected}
                            </span>
                          ) : null}
                        </>
                      }
                    />
                  </>
                ) : null}
                <IconButton variant="danger" label={t.doc.delete} icon={<Trash aria-hidden="true" />} onClick={() => setConfirmDelete(true)} />
              </div>
            </div>
          ) : null}
        </div>
        {detail && processing ? (
          <div className="doc-progress">
            <Stepper
              steps={steps}
              label={t.doc.steps.label}
              stateWords={{ done: t.doc.steps.done, current: t.doc.steps.current, waiting: t.doc.steps.waiting, error: t.status.error }}
            />
            {status === "analyzing" ? (
              <div className="doc-progress-bar">
                <ProgressBar
                  value={detail.analysis.done}
                  max={detail.analysis.total || sections.length || 1}
                  label={t.doc.steps.analysis}
                  valueText={t.doc.progress(detail.analysis.done, detail.analysis.total || sections.length)}
                />
                <Button small variant="ghost" icon={<X aria-hidden="true" />} onClick={() => void doc.cancel().then((ok) => ok && toast("info", t.doc.cancelled))}>
                  {t.doc.cancel}
                </Button>
              </div>
            ) : null}
          </div>
        ) : null}
      </header>

      {detail && status === "error" ? (
        <div className="page">
          <EmptyState
            illustration="error"
            title={t.doc.errorTitle}
            body={detail.error ? pick(detail.error, lang) : t.common.error}
            action={
              <Button variant="danger" icon={<Trash aria-hidden="true" />} onClick={() => setConfirmDelete(true)}>
                {t.doc.delete}
              </Button>
            }
          />
        </div>
      ) : (
        <div ref={setWork} className={`doc-work ${narrow ? "is-narrow" : "is-wide"}`}>
          {!narrow ? (
            <aside className="pane pane-outline" aria-label={t.doc.outline.title}>
              {detail && sections.length ? outline : <Skeleton lines={8} />}
            </aside>
          ) : null}
          {narrow && drawer ? (
            <div className="drawer-layer">
              <div className="drawer-scrim" onClick={() => setDrawer(false)} aria-hidden="true" />
              <aside ref={drawerRef} className="drawer" role="dialog" aria-modal="true" aria-label={t.doc.outline.title}>
                <div className="drawer-close">
                  <IconButton
                    label={t.doc.outline.close}
                    icon={<X aria-hidden="true" />}
                    onClick={() => {
                      setDrawer(false);
                      drawerToggle.current?.focus();
                    }}
                  />
                </div>
                {outline}
              </aside>
            </div>
          ) : null}

          <section ref={textPane} className="pane pane-text" aria-label={t.doc.text.label}>
            <div className="pane-toolbar">
              {narrow ? (
                <Button
                  ref={drawerToggle}
                  small
                  variant="secondary"
                  icon={<ListTree aria-hidden="true" />}
                  aria-expanded={drawer}
                  onClick={() => setDrawer(true)}
                >
                  {t.doc.outline.open}
                </Button>
              ) : null}
              <Tabs<TextTab>
                idBase="doc"
                label={t.doc.tabs.label}
                value={tab}
                onChange={(k) => setQuery({ tab: k === "protected" ? null : k })}
                items={views.map((key) => ({ key, label: viewLabels[key] }))}
              />
            </div>
            <div id="doc-panel" role="tabpanel" aria-labelledby={`doc-tab-${tab}`} className="text-body">
              {detail ? (
                <DocumentText detail={detail} tab={tab} sections={shownSections} activeId={activeId} onSelect={selectFromText} cats={cats} />
              ) : (
                <div className="text-loading">
                  <Skeleton lines={5} />
                  <Skeleton lines={4} />
                </div>
              )}
            </div>
          </section>

          <aside ref={sidePane} className="pane pane-side" aria-label={t.bilan.title}>
            {detail && (status === "converting" || status === "anonymizing") ? (
              <SideSkeleton />
            ) : detail ? (
              <>
                {/* Avant l'analyse, l'action principale vient en premier / before analysis, the main action comes first */}
                {showCta || status === "queued" ? <AnalyzePanel detail={detail} onAnalyze={doc.analyze} /> : null}
                <Bilan
                  detail={detail}
                  onApply={doc.applyRecommendations}
                  onSeeFinal={() => setQuery({ tab: "final" })}
                  onAnalyze={doc.analyze}
                />
                {flagged.length ? (
                  <section className="cards" aria-labelledby="cards-title">
                    <h2 id="cards-title" className="pane-title">
                      {t.card.listTitle} <span className="pane-count num">{flagged.length}</span>
                    </h2>
                    {flagged
                      .slice()
                      .sort((a, b) => a.index - b.index)
                      .map((s) => (
                        <PassageCard
                          key={s.id}
                          section={s}
                          number={numbers.get(s.id) ?? s.index + 1}
                          active={s.id === activeId}
                          cats={cats}
                          onDecide={doc.decide}
                          onShowInText={selectFromCard}
                          onActivate={(sid) => setQuery({ section: sid })}
                        />
                      ))}
                  </section>
                ) : analysedFully ? (
                  <EmptyState compact illustration="nothing" title={t.card.noneTitle} body={t.card.noneBody} />
                ) : status === "analyzing" || outcome === "partial" ? (
                  <p className="meta cards-wait">{t.card.filteredNone}</p>
                ) : null}
                {detail.warnings.length ? (
                  <section className="panel panel-quiet">
                    <h3 className="panel-title">{t.doc.warnings}</h3>
                    <ul className="warn-list">
                      {/* « fr / en » du serveur : la langue de l'interface seulement (C20) / UI language only */}
                      {detail.warnings.map((w, i) => (
                        <li key={i}>{warningText(w, lang)}</li>
                      ))}
                    </ul>
                  </section>
                ) : null}
              </>
            ) : (
              <SideSkeleton />
            )}
          </aside>
        </div>
      )}

      <ConfirmDialog
        open={confirmCopy}
        title={t.doc.copyConfirmTitle}
        body={
          <>
            {copyNotes.map((n) => (
              <p key={n}>{n}</p>
            ))}
          </>
        }
        confirmLabel={t.doc.copyConfirm}
        onClose={() => setConfirmCopy(false)}
        onConfirm={async () => {
          setConfirmCopy(false);
          await copyNow();
        }}
      />
      <ConfirmDialog
        open={confirmDelete}
        danger
        title={t.doc.deleteTitle}
        body={<p>{t.doc.deleteBody}</p>}
        confirmLabel={t.doc.deleteConfirm}
        onClose={() => setConfirmDelete(false)}
        onConfirm={async () => {
          if (await deleteDocument(id, t.doc.deleted)) {
            setConfirmDelete(false);
            navigate("/library");
          }
        }}
      />
    </div>
  );
}
