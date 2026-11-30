/* Aide : questions fréquentes en langage courant, et « Nous écrire » / help: plain FAQ and "Write to us". */

import { ChevronDown, ChevronRight, Gauge, Lightbulb, LockKeyhole, MessageSquareText, ScanSearch } from "lucide-react";
import type { ReactNode } from "react";
import { native } from "../api/client";
import { useT } from "../i18n";
import { Button } from "../components/Button";
import { SafeInline } from "../components/SafeMarkdown";
import { href } from "../state/store";

export const FEEDBACK_KINDS = ["evolution", "performance", "detection", "autre"] as const;
export const SECURITY_URL = "https://github.com/FlowLineIntegration/GDPRGuardian/security/advisories/new";

const ICONS: Record<string, ReactNode> = {
  evolution: <Lightbulb aria-hidden="true" />,
  performance: <Gauge aria-hidden="true" />,
  detection: <ScanSearch aria-hidden="true" />,
  autre: <MessageSquareText aria-hidden="true" />,
};

export function HelpScreen() {
  const t = useT();
  return (
    <div className="page page-help">
      <header className="page-head">
        <h1 tabIndex={-1} data-screen-title>
          {t.help.title}
        </h1>
        <p className="lead">{t.help.lead}</p>
      </header>

      <section className="help-section" aria-labelledby="faq-title">
        <h2 id="faq-title" className="section-title">
          {t.help.faqTitle}
        </h2>
        <div className="faq">
          {t.help.faq.map((f, i) => (
            <details key={i} className="faq-item" open={i === 0}>
              <summary>
                <span>
                  <SafeInline text={f.q} />
                </span>
                <ChevronDown className="faq-caret" aria-hidden="true" />
              </summary>
              <div className="faq-body">
                {f.a.map((p, j) => (
                  <p key={j}>
                    <SafeInline text={p} />
                  </p>
                ))}
              </div>
            </details>
          ))}
        </div>
      </section>

      <section className="help-section" aria-labelledby="write-title">
        <h2 id="write-title" className="section-title">
          {t.help.writeTitle}
        </h2>
        <p className="lead">{t.help.writeLead}</p>
        <ul className="write-grid">
          {FEEDBACK_KINDS.map((k) => (
            <li key={k}>
              <a className="write-card" href={href(`/help/write/${k}`)}>
                <span className="write-icon">{ICONS[k]}</span>
                <span className="write-text">
                  <span className="write-title">{t.help.cards[k].title}</span>
                  <span className="write-body">{t.help.cards[k].body}</span>
                </span>
                <ChevronRight className="write-go" aria-hidden="true" />
              </a>
            </li>
          ))}
        </ul>
        <div className="security-card">
          <LockKeyhole className="security-icon" aria-hidden="true" />
          <div>
            <h3>{t.help.securityTitle}</h3>
            <p className="hint">{t.help.securityBody}</p>
          </div>
          <Button variant="secondary" onClick={() => void native.openExternal(SECURITY_URL)}>
            {t.help.securityButton}
          </Button>
        </div>
      </section>
    </div>
  );
}
