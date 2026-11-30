/* Panneau central : texte du document par passage (version protégée), original ou version finale.
   Centre pane: document text per passage (protected version), original or final version. */

import { memo, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { ChevronRight, CircleCheck, Lock } from "lucide-react";
import { ApiError, api } from "../../api/client";
import type { DocumentDetail, OriginalView, Section, TaxonomyCategory } from "../../api/types";
import { useT, type Dict } from "../../i18n";
import { RiskIcon } from "../../components/Badge";
import { SafeMarkdown, type Deco } from "../../components/SafeMarkdown";
import { EmptyState } from "../../components/EmptyState";
import { Skeleton } from "../../components/Field";
import { formatDay, type Lang } from "../../lib/format";
import { originalPaneState, type TextView } from "../../lib/analysis";
import { categoriesOf, excerptDecos, isDecided, isFlagged, sectionLevel } from "./model";

/** Vue du texte (lib/analysis.ts : textViews dit lesquelles sont offertes) / text view (textViews says which). */
export type TextTab = TextView;

/** Survol d'une balise : toutes ses mentions s'allument (délégation d'événements, sans nouveau rendu).
 *  Hovering a placeholder lights all its mentions (event delegation, no re-render). */
function useHotTags() {
  const root = useRef<HTMLDivElement>(null);
  const hot = useRef<string | null>(null);
  const set = (tag: string | null) => {
    const el = root.current;
    if (!el || hot.current === tag) return;
    if (hot.current) el.querySelectorAll(".ph.is-hot").forEach((n) => n.classList.remove("is-hot"));
    hot.current = tag;
    if (tag) el.querySelectorAll(`.ph[data-tag="${CSS.escape(tag)}"]`).forEach((n) => n.classList.add("is-hot"));
  };
  const onMouseOver = (e: MouseEvent) => {
    const ph = (e.target as HTMLElement).closest<HTMLElement>(".ph");
    set(ph?.dataset.tag ?? null);
  };
  const onMouseLeave = () => set(null);
  return { root, onMouseOver, onMouseLeave };
}

interface SectionBlockProps {
  section: Section;
  number: number;
  active: boolean;
  showPage: boolean;
  t: Dict;
  lang: Lang;
  cats: Map<string, TaxonomyCategory>;
  tagTitle: (label: string) => string | undefined;
  onSelect: (id: string) => void;
}

const SectionBlock = memo(function SectionBlock({ section: s, number, active, showPage, t, lang, cats, tagTitle, onSelect }: SectionBlockProps) {
  const flagged = isFlagged(s);
  const level = sectionLevel(s);
  const catLabel = (code: string) => {
    const c = cats.get(code);
    return c ? (lang === "fr" ? c.label_fr : c.label_en) : code;
  };
  // catLabel ne dépend que de lang et cats / catLabel only depends on lang and cats.
  const decos = useMemo(() => (flagged ? excerptDecos(s, catLabel) : []), [s, flagged, lang, cats]);
  const labels = categoriesOf(s).map(catLabel);
  const decided = isDecided(s.decision);
  const cls = [
    "sec",
    flagged && level ? `sec-flagged risk-${level}` : "",
    active ? "is-active" : "",
    !s.analyzed ? "is-waiting" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <>
      {showPage && s.page ? (
        <div className="md-page" role="separator" aria-label={t.doc.text.page(s.page)}>
          <span>{t.doc.text.page(s.page)}</span>
        </div>
      ) : null}
      <div
        id={`sec-${s.id}`}
        className={cls}
        data-section={s.id}
        onClick={flagged ? () => onSelect(s.id) : undefined}
      >
        {flagged && level ? (
          <div className="sec-label">
            <span className="sec-label-level">
              <RiskIcon level={level} />
              <b>{t.risk[level]}</b>
            </span>
            <span className="sec-label-cats">
              {t.card.passage(number)} · {labels.join(", ")}
            </span>
            {decided ? (
              <span className="sec-label-decided">
                <CircleCheck aria-hidden="true" />
                {t.card.decided[s.decision!]}
              </span>
            ) : null}
            <button
              type="button"
              className="sec-advice"
              onClick={(e) => {
                e.stopPropagation();
                onSelect(s.id);
              }}
            >
              {t.doc.text.seeAdvice}
              <ChevronRight aria-hidden="true" />
            </button>
          </div>
        ) : null}
        <SafeMarkdown text={s.text} decos={decos} tagTitle={tagTitle} headingBase={2} pageLabel={t.doc.text.page} />
      </div>
    </>
  );
});

export interface DocumentTextProps {
  detail: DocumentDetail;
  tab: TextTab;
  sections: Section[];
  activeId: string | null;
  onSelect: (id: string) => void;
  cats: Map<string, TaxonomyCategory>;
}

export function DocumentText({ detail, tab, sections, activeId, onSelect, cats }: DocumentTextProps) {
  const t = useT();
  const lang = detail && t.lang === "en" ? "en" : "fr";
  const hot = useHotTags();
  const entityTitle = useMemo(() => {
    const m = new Map(detail.entities.map((e) => [e.label, lang === "en" ? e.en : e.fr]));
    return (label: string) => m.get(label) ?? cats.get(label)?.label;
  }, [detail.entities, lang, cats]);

  const numbers = useMemo(() => new Map(detail.sections.map((s, i) => [s.id, i + 1])), [detail.sections]);

  if (tab === "original") return <OriginalPane detail={detail} tagTitle={entityTitle} hot={hot} />;

  if (tab === "final") {
    if (!detail.final_markdown) {
      return <EmptyState compact illustration="final" title={t.doc.text.finalEmptyTitle} body={t.doc.text.finalEmpty} />;
    }
    const added = Object.values(detail.final_counts ?? {}).reduce((a, b) => a + b, 0);
    return (
      <div ref={hot.root} onMouseOver={hot.onMouseOver} onMouseLeave={hot.onMouseLeave}>
        <p className="text-legend">{t.doc.text.finalLegend(added)}</p>
        <SafeMarkdown className="doc-md" text={detail.final_markdown} tagTitle={entityTitle} headingBase={2} pageLabel={t.doc.text.page} />
      </div>
    );
  }

  if (!detail.sections.length) {
    if (detail.protected_markdown) {
      return (
        <div ref={hot.root} onMouseOver={hot.onMouseOver} onMouseLeave={hot.onMouseLeave}>
          <SafeMarkdown className="doc-md" text={detail.protected_markdown} tagTitle={entityTitle} headingBase={2} pageLabel={t.doc.text.page} />
        </div>
      );
    }
    if (detail.status === "converting" || detail.status === "anonymizing") {
      return (
        <div className="text-loading" role="status">
          <p className="meta">{t.doc.text.loading}</p>
          <Skeleton lines={5} />
          <Skeleton lines={4} />
        </div>
      );
    }
    return <EmptyState compact illustration="nothing" title={t.doc.text.empty} />;
  }

  let lastPage: number | null = null;
  return (
    <div className="doc-md md" ref={hot.root} onMouseOver={hot.onMouseOver} onMouseLeave={hot.onMouseLeave}>
      {sections.map((s) => {
        const showPage = s.page !== null && s.page !== lastPage && !(lastPage === null && s.page === 1);
        lastPage = s.page;
        return (
          <SectionBlock
            key={s.id}
            section={s}
            number={numbers.get(s.id) ?? s.index + 1}
            active={s.id === activeId}
            showPage={showPage}
            t={t}
            lang={lang}
            cats={cats}
            tagTitle={entityTitle}
            onSelect={onSelect}
          />
        );
      })}
    </div>
  );
}

function OriginalPane({
  detail,
  tagTitle,
  hot,
}: {
  detail: DocumentDetail;
  tagTitle: (label: string) => string | undefined;
  hot: ReturnType<typeof useHotTags>;
}) {
  const t = useT();
  const lang: Lang = t.lang === "en" ? "en" : "fr";
  const [view, setView] = useState<OriginalView | null>(null);
  // « Pas gardé » ne vient que du serveur (drapeau ou 404) : jamais supposé pendant la lecture du document (UX-10).
  // "Not kept" only comes from the server (flag or 404): never assumed while the document is being read.
  const [notKept, setNotKept] = useState(false);
  const [failed, setFailed] = useState(false);
  const processing = detail.status === "converting" || detail.status === "anonymizing";
  const pane = originalPaneState(detail, { notKept, failed, loaded: view !== null });

  useEffect(() => {
    setNotKept(false);
    setFailed(false);
    if (processing || detail.tabular || !detail.original_available) return;
    let alive = true;
    api
      .original(detail.id)
      .then((v) => alive && setView(v))
      .catch((err) => {
        if (!alive) return;
        if (err instanceof ApiError && err.status === 404) setNotKept(true);
        else setFailed(true);
      });
    return () => {
      alive = false;
    };
  }, [detail.id, detail.original_available, detail.tabular, processing]);

  const decos: Deco[] = useMemo(
    () =>
      (view?.spans ?? []).map((sp, i) => ({
        s: sp.start,
        e: sp.end,
        cls: "orig-id",
        title: sp.tag ? `→ [${sp.tag}]${tagTitle(sp.label) ? ` · ${tagTitle(sp.label)}` : ""}` : sp.label,
        id: `o${i}`,
      })),
    [view, tagTitle],
  );

  if (pane === "processing") {
    return (
      <div className="text-loading" role="status">
        <p className="meta">{t.doc.text.loading}</p>
        <Skeleton lines={5} />
        <Skeleton lines={4} />
      </div>
    );
  }
  // Contrat C20 : l'écran n'offre pas cette vue pour un tableur ; si on y arrive quand même, l'état vide dit le format,
  // jamais « l'original n'est pas conservé ». / The screen does not offer it for a spreadsheet; if reached anyway, the
  // empty state names the format, never "the original is not kept".
  if (pane === "tabular") return <EmptyState compact illustration="original" title={t.doc.text.originalTabular} />;
  if (pane === "missing") {
    return <EmptyState compact illustration="original" title={t.doc.text.originalMissingTitle} body={t.doc.text.originalMissing} />;
  }
  if (pane === "failed") return <EmptyState compact illustration="error" title={t.errors.loadFailed} />;
  if (pane === "loading" || !view) {
    return (
      <div className="text-loading" role="status">
        <Skeleton lines={5} />
        <Skeleton lines={4} />
      </div>
    );
  }
  return (
    <div ref={hot.root} onMouseOver={hot.onMouseOver} onMouseLeave={hot.onMouseLeave}>
      <div className="original-banner" role="note">
        <Lock aria-hidden="true" />
        <div>
          <p>{t.doc.text.originalBanner(detail.original_expires_at ? formatDay(detail.original_expires_at, lang) : null)}</p>
          <p className="meta">{t.doc.text.originalLegend}</p>
        </div>
      </div>
      <SafeMarkdown className="doc-md" text={view.markdown} decos={decos} headingBase={2} pageLabel={t.doc.text.page} />
    </div>
  );
}
