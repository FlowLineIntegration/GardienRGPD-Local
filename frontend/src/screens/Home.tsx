/* Accueil : déposer ou choisir un document, coller un texte ; comment ça marche ; documents récents ; confiance.
   Home: drop or choose a document, paste text; how it works; recent documents; trust strip. */

import { useState } from "react";
import { ArrowRight, ClipboardPaste, FileUp, ShieldCheck } from "lucide-react";
import { useT } from "../i18n";
import { Button } from "../components/Button";
import { Dialog } from "../components/Dialog";
import { TextArea, TextField } from "../components/Field";
import { Illustration } from "../components/EmptyState";
import { Placeholder } from "../components/Chip";
import { RiskBadge } from "../components/Badge";
import { useFilePicker } from "../components/FilePicker";
import { trustHeadline, useClaudeConnected, useTrust } from "../components/Trust";
import { DocRow } from "./Library";
import { href, importText, useApp } from "../state/store";
import { formatNumber } from "../lib/format";

export function PasteDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const t = useT();
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!text.trim()) {
      setError(t.paste.empty);
      return;
    }
    setBusy(true);
    const ok = await importText(text, title.trim() || undefined, t.importing);
    setBusy(false);
    if (ok) {
      setText("");
      setTitle("");
      onClose();
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.paste.title}
      wide
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button variant="primary" onClick={submit} busy={busy} icon={<ShieldCheck aria-hidden="true" />}>
            {t.paste.submit}
          </Button>
        </>
      }
    >
      <p className="dialog-text">{t.paste.lead}</p>
      <TextArea
        label={t.paste.label}
        placeholder={t.paste.placeholder}
        value={text}
        rows={10}
        error={error}
        onChange={(e) => {
          setText(e.target.value);
          setError(null);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && e.ctrlKey) void submit();
        }}
      />
      <TextField
        label={t.paste.titleLabel}
        optionalText={t.common.optional}
        hint={t.paste.titleHint}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
    </Dialog>
  );
}

export function HomeScreen() {
  const t = useT();
  const lang = useApp((s) => s.lang);
  const docs = useApp((s) => s.docs);
  const docsLoaded = useApp((s) => s.docsLoaded);
  const trust = useTrust();
  const net = trust.net;
  const head = trustHeadline(trust.state, t);
  const claudeOn = useClaudeConnected();
  const picker = useFilePicker();
  const [pasteOpen, setPasteOpen] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const recent = docs.slice(0, 4);
  const hasDocs = docsLoaded && docs.length > 0;

  return (
    <div className="page page-home">
      <header className="page-head">
        <h1 tabIndex={-1} data-screen-title>
          {t.home.title}
        </h1>
        <p className="lead">{t.home.lead}</p>
      </header>

      <section
        className={dragOver ? "dropzone is-over" : "dropzone"}
        aria-label={t.home.dropTitle}
        onDragEnter={(e) => {
          if (Array.from(e.dataTransfer.types).includes("Files")) setDragOver(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragOver(false);
        }}
        onDrop={() => setDragOver(false)}
      >
        <Illustration name="welcome" size={132} />
        <div className="dropzone-text">
          <h2 className="dropzone-title">{dragOver ? t.home.dropActive : t.home.dropTitle}</h2>
          <div className="dropzone-actions">
            <Button variant="primary" icon={<FileUp aria-hidden="true" />} onClick={() => void picker.open()}>
              {t.home.choose}
            </Button>
            <span className="dropzone-or">{t.home.or}</span>
            <Button variant="secondary" icon={<ClipboardPaste aria-hidden="true" />} onClick={() => setPasteOpen(true)}>
              {t.home.paste}
            </Button>
          </div>
          <p className="dropzone-formats">{t.home.formats}</p>
        </div>
        {picker.element}
      </section>

      <a className={head.warn ? "trust is-warn" : "trust"} href={href("/help")}>
        <span className="trust-icon">{head.icon}</span>
        <span className="trust-text">
          <span className="trust-title">{head.text}</span>
          {net ? (
            <span className="trust-counters">
              <span>
                <b className="num">{formatNumber(net.outbound, lang)}</b> {t.home.trustOutbound(net.outbound)}
              </span>
              <span aria-hidden="true">·</span>
              <span>
                <b className="num">{formatNumber(net.blocked, lang)}</b> {t.home.trustBlocked(net.blocked)}
              </span>
              {net.guard ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{t.home.trustGuard}</span>
                </>
              ) : null}
            </span>
          ) : null}
          {claudeOn ? <span className="trust-note">{t.home.trustClaude}</span> : null}
        </span>
        <span className="trust-more">
          {t.home.trustHow}
          <ArrowRight aria-hidden="true" />
        </span>
      </a>

      <div className={hasDocs ? "home-grid" : "home-grid home-grid-first"}>
        {hasDocs ? (
          <section className="home-recent" aria-labelledby="recent-title">
            <div className="section-head">
              <h2 id="recent-title">{t.home.recentTitle}</h2>
              <a className="link-more" href={href("/library")}>
                {t.home.recentAll}
                <ArrowRight aria-hidden="true" />
              </a>
            </div>
            <ul className="doc-list">
              {recent.map((d) => (
                <DocRow key={d.id} doc={d} compact />
              ))}
            </ul>
          </section>
        ) : null}

        <section className="home-how" aria-labelledby="how-title">
          <h2 id="how-title" className="section-title">
            {t.home.howTitle}
          </h2>
          <ol className={hasDocs ? "how how-stacked" : "how"}>
            {t.home.steps.map((s, i) => (
              <li key={i} className="how-step">
                <span className="how-num" aria-hidden="true">
                  {i + 1}
                </span>
                <div className="how-text">
                  <h3>{s.title}</h3>
                  <p>{s.body}</p>
                  <div className="how-example" aria-hidden="true">
                    {i === 0 ? (
                      <>
                        <span className="how-before">{t.home.exampleName}</span>
                        <ArrowRight className="how-arrow" />
                        <Placeholder tag="PERSONNE_1" n={1} />
                      </>
                    ) : i === 1 ? (
                      <>
                        <span className="how-before">{t.home.exampleSensitive}</span>
                        <RiskBadge level="eleve" />
                      </>
                    ) : (
                      <span className="how-decide">{t.home.exampleDecide}</span>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </section>
      </div>

      <p className="disclaimer">{t.app.disclaimer}</p>
      <PasteDialog open={pasteOpen} onClose={() => setPasteOpen(false)} />
    </div>
  );
}
