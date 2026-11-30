/* Registre : qui a fait quoi, quand, sur quel document — jamais le contenu (RGPD art. 5.2).
   Log: who did what, when, on which document — never the content (GDPR Art. 5(2)). */

import { useEffect, useState } from "react";
import { Bot, Download, MonitorSmartphone, Scale } from "lucide-react";
import type { JournalEntry } from "../api/types";
import { api, saveBlob } from "../api/client";
import { useT, type Dict } from "../i18n";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Field";
import { TagText } from "../components/SafeMarkdown";
import { href, toast, toastError, useApp } from "../state/store";
import { formatBytes, formatDuration, formatNumber, formatStamp, kindKey, type Lang } from "../lib/format";
import { journalActionKey, journalDetails, type Formatters } from "../lib/journal";

const PAGE = 100;

function formatters(t: Dict, lang: Lang): Formatters {
  return {
    number: (n) => formatNumber(n, lang),
    duration: (ms) => formatDuration(ms, t),
    bytes: (n) => formatBytes(n, t, lang),
    kind: (k) => t.kinds[kindKey(k)],
  };
}

/** Détails traduits, sans clé ni valeur interne (lib/journal) / translated details, no internal key or value. */
function Details({ entry }: { entry: JournalEntry }) {
  const t = useT();
  const lang = useApp((s) => s.lang);
  const items = journalDetails(entry, t, formatters(t, lang));
  if (!items.length) return <span className="muted">—</span>;
  return (
    <span className="jr-details">
      {items.map((d) => (
        <span key={d.key} className="jr-detail">
          <span className="jr-key">{d.label}</span>
          <span className="jr-val">{d.value}</span>
        </span>
      ))}
    </span>
  );
}

export function JournalScreen() {
  const t = useT();
  const lang = useApp((s) => s.lang);
  const docs = useApp((s) => s.docs);
  const [items, setItems] = useState<JournalEntry[] | null>(null);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(false);

  const load = async (offset: number) => {
    setBusy(true);
    try {
      const res = await api.journal(PAGE, offset);
      setItems((prev) => (offset === 0 ? res.items : [...(prev ?? []), ...res.items]));
      setMore(res.items.length === PAGE);
    } catch (err) {
      toastError(err);
      setItems((prev) => prev ?? []);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    void load(0);
  }, []);

  const known = new Map(docs.map((d) => [d.id, d.title]));

  return (
    <div className="page page-journal">
      <header className="page-head page-head-row">
        <div>
          <h1 tabIndex={-1} data-screen-title>
            {t.journal.title}
          </h1>
          <p className="lead">{t.journal.lead}</p>
        </div>
        <Button
          variant="primary"
          icon={<Download aria-hidden="true" />}
          busy={exporting}
          disabled={!items?.length}
          onClick={async () => {
            setExporting(true);
            try {
              saveBlob(await api.journalCsv());
              toast("success", t.journal.exported);
            } catch (err) {
              toastError(err);
            } finally {
              setExporting(false);
            }
          }}
        >
          {t.journal.export}
        </Button>
      </header>

      <p className="callout">
        <Scale aria-hidden="true" />
        <span>{t.journal.why}</span>
      </p>

      {items === null ? (
        <div className="card card-pad-normal">
          <Skeleton lines={6} />
        </div>
      ) : items.length === 0 ? (
        <EmptyState illustration="journal" title={t.journal.emptyTitle} body={t.journal.emptyBody} />
      ) : (
        <>
          <div className="table-wrap" tabIndex={0} role="region" aria-label={t.journal.title}>
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">{t.journal.columns.date}</th>
                  <th scope="col">{t.journal.columns.action}</th>
                  <th scope="col">{t.journal.columns.document}</th>
                  <th scope="col">{t.journal.columns.source}</th>
                  <th scope="col">{t.journal.columns.details}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((e) => {
                  const title = e.doc_title ?? (e.doc_id ? known.get(e.doc_id) : undefined);
                  const exists = e.doc_id ? known.has(e.doc_id) : false;
                  const claude = e.source === "claude" || e.source === "mcp";
                  return (
                    <tr key={e.id}>
                      <td className="nw num">{formatStamp(e.at, lang)}</td>
                      <td className="jr-action">{t.journal.actions[journalActionKey(e)] ?? t.journal.actions[e.action] ?? e.action}</td>
                      <td className="jr-doc">
                        {e.doc_id ? (
                          exists ? (
                            <a href={href(`/document/${e.doc_id}`)}>
                              <TagText text={title ?? e.doc_id} />
                            </a>
                          ) : (
                            <span className="muted">{title ? <TagText text={title} /> : t.journal.deletedDoc}</span>
                          )
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td className="nw">
                        <span className={claude ? "src-pill src-claude" : "src-pill"}>
                          {claude ? <Bot aria-hidden="true" /> : <MonitorSmartphone aria-hidden="true" />}
                          {t.journal.sources[e.source] ?? e.source}
                        </span>
                      </td>
                      <td>
                        <Details entry={e} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {more ? (
            <div className="load-more">
              <Button variant="secondary" busy={busy} onClick={() => void load(items.length)}>
                {t.common.more}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
