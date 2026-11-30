/* Mes documents : recherche, filtres, lignes, suppression confirmée, « Tout effacer » (confirmation tapée).
   My documents: search, filters, rows, confirmed deletion, "Erase everything" (typed confirmation). */

import { useEffect, useMemo, useState } from "react";
import { FileUp, Search, Trash, TriangleExclamationPoint } from "lucide-react";
import type { DocumentSummary } from "../api/types";
import { api } from "../api/client";
import { useT } from "../i18n";
import { Button, IconButton } from "../components/Button";
import { IncompleteBadge, RiskBadge, StatusMark } from "../components/Badge";
import { ConfirmDialog } from "../components/Dialog";
import { EmptyState } from "../components/EmptyState";
import { Segmented } from "../components/Segmented";
import { DocKindIcon } from "../components/icons";
import { TagText } from "../components/SafeMarkdown";
import { Skeleton } from "../components/Field";
import { ProgressBar } from "../components/ProgressBar";
import { deleteAll, deleteDocument, href, pick, setQuery, useApp } from "../state/store";
import { formatBytes, formatWhen, kindKey } from "../lib/format";
import { libraryMatches as matches, summaryAnalysisState, type LibraryFilter as Filter } from "../lib/analysis";
import { useFilePicker } from "../components/FilePicker";

const FILTERS: Filter[] = ["all", "review", "todo", "done", "errors"];

const PROCESSING = new Set(["converting", "anonymizing", "queued", "analyzing"]);

function fold(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

export function DocRow({ doc, compact, onDelete }: { doc: DocumentSummary; compact?: boolean; onDelete?: (d: DocumentSummary) => void }) {
  const t = useT();
  const lang = useApp((s) => s.lang);
  const processing = PROCESSING.has(doc.status);
  const incomplete = summaryAnalysisState(doc) === "partial";
  const kind = t.kinds[doc.source === "paste" ? "paste" : kindKey(doc.kind)];
  const meta = [
    formatWhen(doc.created_at, t, lang),
    kind,
    doc.pages ? t.doc.pages(doc.pages) : null,
    doc.source === "claude" ? t.source.claude : null,
  ].filter(Boolean);
  return (
    <li className={`doc-row${compact ? " doc-row-compact" : ""}${doc.status === "error" ? " is-error" : ""}`}>
      <a className="doc-row-main" href={href(`/document/${doc.id}`)}>
        <span className="doc-row-icon">
          <DocKindIcon kind={doc.kind} source={doc.source} />
        </span>
        <span className="doc-row-text">
          <span className="doc-row-title">
            <TagText text={doc.title} />
          </span>
          <span className="doc-row-meta">{meta.join(" · ")}</span>
          {doc.status === "error" && doc.error ? <span className="doc-row-error">{pick(doc.error, lang)}</span> : null}
        </span>
        <span className="doc-row-side">
          {processing ? (
            <span className="doc-row-progress">
              <StatusMark status={doc.status} />
              {doc.status === "analyzing" && doc.progress ? (
                <ProgressBar value={doc.progress.done} max={doc.progress.total} label={t.status.analyzing} size="thin" />
              ) : null}
            </span>
          ) : doc.status === "error" ? (
            <StatusMark status="error" />
          ) : (
            <>
              {/* Analyse incomplète : jamais « Rien repéré » ; un niveau trouvé reste montré, comme minimum.
                  Incomplete analysis: never "Nothing found"; a level found is still shown, as a lower bound. */}
              {incomplete ? (
                doc.risk && doc.risk !== "aucun" ? (
                  <RiskBadge level={doc.risk} short provisional />
                ) : (
                  <IncompleteBadge short />
                )
              ) : (
                <RiskBadge level={doc.risk} short pendingLabel={doc.status === "ready" ? t.risk.none : undefined} />
              )}
              {doc.pending_decisions > 0 ? (
                <span className="doc-row-pending">{t.library.pending(doc.pending_decisions)}</span>
              ) : incomplete ? (
                <span className="doc-row-pending">{t.library.incomplete}</span>
              ) : (
                <span className="doc-row-pending is-quiet">{t.library.identifiers(doc.identifiers_masked)}</span>
              )}
            </>
          )}
        </span>
      </a>
      {onDelete ? (
        <IconButton
          className="doc-row-delete"
          label={t.library.deleteLabel(doc.title)}
          icon={<Trash aria-hidden="true" />}
          onClick={() => onDelete(doc)}
        />
      ) : null}
    </li>
  );
}

export function LibraryScreen() {
  const t = useT();
  const lang = useApp((s) => s.lang);
  const docs = useApp((s) => s.docs);
  const loaded = useApp((s) => s.docsLoaded);
  const status = useApp((s) => s.status);
  const query = useApp((s) => s.route.query);
  const filter = (FILTERS as string[]).includes(query.filter ?? "") ? (query.filter as Filter) : "all";
  const [q, setQ] = useState(query.q ?? "");
  const [serverHits, setServerHits] = useState<DocumentSummary[] | null>(null);
  const [toDelete, setToDelete] = useState<DocumentSummary | null>(null);
  const [wipeOpen, setWipeOpen] = useState(false);
  const picker = useFilePicker();

  // Recherche : d'abord dans la liste chargée, puis par le serveur au-delà de 200 documents.
  // Search: first in the loaded list, then on the server beyond 200 documents.
  useEffect(() => {
    if (!q.trim() || docs.length < 200) {
      setServerHits(null);
      return;
    }
    const id = window.setTimeout(() => {
      api
        .documents({ q: q.trim(), limit: 200 })
        .then((r) => setServerHits(r.items))
        .catch(() => setServerHits(null));
    }, 250);
    return () => window.clearTimeout(id);
  }, [q, docs.length]);

  const base = serverHits ?? docs;
  const searched = useMemo(() => {
    const needle = fold(q.trim());
    return needle ? base.filter((d) => fold(d.title).includes(needle)) : base;
  }, [base, q]);
  const counts = useMemo(
    () => Object.fromEntries(FILTERS.map((f) => [f, searched.filter((d) => matches(d, f)).length])) as Record<Filter, number>,
    [searched],
  );
  const shown = searched.filter((d) => matches(d, filter));
  const total = status?.library.documents ?? docs.length;

  return (
    <div className="page page-library">
      <header className="page-head page-head-row">
        <div>
          <h1 tabIndex={-1} data-screen-title>
            {t.library.title}
          </h1>
          {loaded && docs.length ? <p className="lead">{t.library.lead(total, formatBytes(status?.library.bytes ?? 0, t, lang))}</p> : null}
        </div>
        {loaded && docs.length ? (
          <Button variant="primary" icon={<FileUp aria-hidden="true" />} onClick={() => void picker.open()}>
            {t.library.add}
          </Button>
        ) : null}
        {picker.element}
      </header>

      {!loaded ? (
        <div className="doc-list-skeleton">
          <Skeleton lines={2} />
          <Skeleton lines={2} />
          <Skeleton lines={2} />
        </div>
      ) : docs.length === 0 ? (
        <EmptyState
          illustration="documents"
          title={t.library.emptyTitle}
          body={t.library.emptyBody}
          action={
            <Button variant="primary" icon={<FileUp aria-hidden="true" />} onClick={() => void picker.open()}>
              {t.library.add}
            </Button>
          }
        />
      ) : (
        <>
          <div className="toolbar">
            <label className="search">
              <Search className="search-icon" aria-hidden="true" />
              <span className="vh">{t.library.searchLabel}</span>
              <input
                type="search"
                className="input search-input"
                placeholder={t.library.searchPlaceholder}
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setQuery({ q: e.target.value || null });
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape" && q) {
                    e.preventDefault();
                    setQ("");
                    setQuery({ q: null });
                  }
                }}
              />
            </label>
            <Segmented<Filter>
              label={t.library.filterLabel}
              value={filter}
              onChange={(v) => setQuery({ filter: v === "all" ? null : v })}
              options={FILTERS.map((f) => ({ value: f, label: t.library.filters[f], count: counts[f] }))}
              wrap
            />
          </div>

          {shown.length === 0 ? (
            <EmptyState
              compact
              illustration="search"
              title={t.library.noResultsTitle}
              body={t.library.noResultsBody}
              action={
                <Button
                  variant="secondary"
                  onClick={() => {
                    setQ("");
                    setQuery({ q: null, filter: null });
                  }}
                >
                  {t.library.showAll}
                </Button>
              }
            />
          ) : (
            <ul className="doc-list">
              {shown.map((d) => (
                <DocRow key={d.id} doc={d} onDelete={setToDelete} />
              ))}
            </ul>
          )}

          <section className="danger-zone" aria-labelledby="wipe-title">
            <div>
              <h2 id="wipe-title" className="danger-title">
                <TriangleExclamationPoint aria-hidden="true" />
                {t.library.dangerTitle}
              </h2>
              <p className="hint">{t.library.dangerBody}</p>
            </div>
            <Button variant="danger" onClick={() => setWipeOpen(true)}>
              {t.library.wipe}
            </Button>
          </section>
        </>
      )}

      <ConfirmDialog
        open={toDelete !== null}
        danger
        title={t.doc.deleteTitle}
        body={
          <>
            <p className="dialog-doc-title">
              <TagText text={toDelete?.title ?? ""} />
            </p>
            <p>{t.doc.deleteBody}</p>
          </>
        }
        confirmLabel={t.doc.deleteConfirm}
        onClose={() => setToDelete(null)}
        onConfirm={async () => {
          if (toDelete && (await deleteDocument(toDelete.id, t.doc.deleted))) setToDelete(null);
        }}
      />
      <ConfirmDialog
        open={wipeOpen}
        danger
        title={t.library.wipeTitle}
        body={<p>{t.library.wipeBody(total)}</p>}
        typeWord={t.library.wipeWord}
        typeLabel={t.library.wipeType}
        confirmLabel={t.library.wipeConfirm}
        onClose={() => setWipeOpen(false)}
        onConfirm={async () => {
          if (await deleteAll(t.library.wiped)) setWipeOpen(false);
        }}
      />
    </div>
  );
}
