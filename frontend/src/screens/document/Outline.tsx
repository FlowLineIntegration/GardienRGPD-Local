/* Plan du document : passages avec leur marque de risque, filtre « signalés » / outline with risk marks.
   Pendant l'analyse, ou quand elle est incomplète, les passages pas encore lus (ou en échec) le disent.
   While analysing, or when the analysis is incomplete, passages not read yet (or failed) say so. */

import type { Section } from "../../api/types";
import { useT } from "../../i18n";
import { RiskIcon } from "../../components/Badge";
import { Switch } from "../../components/Switch";
import { TagText } from "../../components/SafeMarkdown";
import { hasModelResult } from "../../lib/analysis";
import { isDecided, isFlagged, sectionLevel, sectionTitle } from "./model";

export interface OutlineProps {
  sections: Section[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onlyFlagged: boolean;
  setOnlyFlagged: (v: boolean) => void;
  /** Montrer les passages sans résultat de l'IA (analyse en cours ou incomplète) / show passages without AI result. */
  showGaps: boolean;
}

export function Outline({ sections, activeId, onSelect, onlyFlagged, setOnlyFlagged, showGaps }: OutlineProps) {
  const t = useT();
  const shown = onlyFlagged ? sections.filter(isFlagged) : sections;
  return (
    <div className="outline">
      <div className="outline-head">
        <h2 className="pane-title">{t.doc.outline.title}</h2>
        <Switch compact checked={onlyFlagged} onChange={setOnlyFlagged} label={t.doc.outline.filter} />
      </div>
      {shown.length === 0 ? (
        <p className="outline-empty">{t.doc.outline.empty}</p>
      ) : (
        <ol className="outline-list">
          {shown.map((s) => {
            const flagged = isFlagged(s);
            const level = sectionLevel(s);
            const failed = !s.ok;
            const waiting = showGaps && !hasModelResult(s) && !failed;
            return (
              <li key={s.id}>
                <button
                  type="button"
                  className={[
                    "outline-item",
                    flagged && level ? `is-flagged risk-${level}` : "",
                    s.id === activeId ? "is-active" : "",
                    waiting ? "is-waiting" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  aria-current={s.id === activeId ? "true" : undefined}
                  onClick={() => onSelect(s.id)}
                >
                  <span className="outline-num num">{s.index + 1}</span>
                  <span className="outline-text">
                    <span className={s.heading ? "outline-title is-heading" : "outline-title"}>
                      <TagText text={sectionTitle(s)} />
                    </span>
                    <span className="outline-meta">
                      {flagged && level ? (
                        <span className="outline-level">
                          <RiskIcon level={level} />
                          {t.risk.short[level]}
                          {isDecided(s.decision) ? ` · ${t.card.decided[s.decision!]}` : ""}
                        </span>
                      ) : null}
                      {failed ? (
                        <span className="outline-wait">
                          <span className="dot-sq is-err" aria-hidden="true" />
                          {t.doc.outline.failed}
                        </span>
                      ) : waiting ? (
                        <span className="outline-wait">
                          <span className="dot-sq is-dashed" aria-hidden="true" />
                          {t.doc.outline.waiting}
                        </span>
                      ) : null}
                      {s.page ? <span className="outline-page">{t.doc.outline.page(s.page)}</span> : null}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
