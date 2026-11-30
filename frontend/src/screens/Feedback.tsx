/* Formulaire guidé « Nous écrire » : écrire → vérifier sur cet ordinateur (moteur) → ouvrir sur GitHub.
   L'application ne se connecte pas à GitHub, mais le texte voyage dans l'adresse de la page : le navigateur l'envoie à
   github.com dès qu'elle s'ouvre. On le dit avant le bouton « Ouvrir sur GitHub » (HON-15, feedback.GITHUB_NOTICE).
   Guided "Write to us" form. The app does not connect to GitHub, but the text travels in the page address: the
   browser sends it to github.com as soon as the page opens. This is said before the "Open on GitHub" button. */

import { useEffect, useId, useMemo, useState } from "react";
import { ChevronLeft, CircleCheck, Copy, ExternalLink, ShieldCheck, TriangleExclamationPoint } from "lucide-react";
import type { FeedbackCheck, FeedbackField, FeedbackTemplate, FeedbackUrl } from "../api/types";
import { api, native } from "../api/client";
import { useT } from "../i18n";
import { Button } from "../components/Button";
import { Checkbox, Skeleton, TextArea, TextField } from "../components/Field";
import { EmptyState } from "../components/EmptyState";
import { SafeInline } from "../components/SafeMarkdown";
import { Stepper } from "../components/Stepper";
import { copyText, href, toast, toastError, useApp } from "../state/store";
import { splitBilingual, type Lang } from "../lib/format";
import { cachedFor, feedbackPayload, payloadKey, type Cached } from "../lib/feedback";

const optLabel = (o: string | { label: string }) => (typeof o === "string" ? o : o.label);

function suggestedPick(f: FeedbackField): string | null {
  if (f.pick) return f.pick;
  const opts = (f.options ?? []).map(optLabel);
  return opts.find((o) => /^Autre/i.test(o)) ?? opts.find((o) => /MCP local/i.test(o)) ?? null;
}

export function FeedbackScreen({ templateId }: { templateId: string }) {
  const t = useT();
  const lang = useApp((s) => s.lang) as Lang;
  const status = useApp((s) => s.status);
  const [tpl, setTpl] = useState<FeedbackTemplate | null>(null);
  const [failed, setFailed] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [ticks, setTicks] = useState<Record<string, boolean[]>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [check, setCheck] = useState<{ res: FeedbackCheck; snapshot: string } | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  // Adresse GitHub et texte à copier, gardés avec l'empreinte du contenu qui les a produits (UX-3).
  // GitHub URL and text to copy, kept with the fingerprint of the content that produced them.
  const [urlCache, setUrlCache] = useState<Cached<FeedbackUrl> | null>(null);
  // Avertissement du serveur, déjà traduit / the server's notice, already localised.
  const [serverNotice, setServerNotice] = useState<string | null>(null);
  const noticeId = useId();

  useEffect(() => {
    let alive = true;
    api
      .feedbackTemplates(lang)
      .then((r) => {
        if (!alive) return;
        setServerNotice(typeof r.github_notice === "string" && r.github_notice.trim() ? r.github_notice : null);
        const found = r.templates.find((x) => x.id === templateId || x.file.includes(templateId)) ?? null;
        setTpl(found);
        if (!found) setFailed(true);
        else {
          const init: Record<string, string> = {};
          for (const f of found.fields) {
            if (f.id === "version" && status) init[f.id] = `${status.app.name} ${status.app.version}`;
            if (f.type === "dropdown") init[f.id] = suggestedPick(f) ?? "";
          }
          setValues(init);
        }
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
    // Le modèle se charge une fois par formulaire (la version de l'application ne change pas en route).
    // The template loads once per form (the app version does not change meanwhile).
  }, [templateId, lang]);

  const textFields = useMemo(() => (tpl?.fields ?? []).filter((f) => f.type === "input" || f.type === "textarea"), [tpl]);
  const payload = useMemo(() => feedbackPayload(tpl?.fields ?? [], values), [tpl, values]);
  const snapshot = payloadKey(payload);
  const urlInfo = cachedFor(urlCache, snapshot);
  const stale = check !== null && check.snapshot !== snapshot;
  const findings = check && !stale ? check.res.findings.filter((f) => f.count > 0) : [];
  const clean = check !== null && !stale && findings.length === 0;
  const ready = check !== null && !stale && (clean || acknowledged);
  const githubNotice = urlInfo?.notice?.trim() || serverNotice || t.feedback.githubNotice;

  if (failed) {
    return (
      <div className="page">
        <EmptyState
          illustration="error"
          title={t.feedback.loadFailed}
          action={
            <a className="btn btn-secondary" href={href("/help")}>
              <span className="btn-label">{t.feedback.back}</span>
            </a>
          }
        />
      </div>
    );
  }

  const card = t.help.cards[templateId] ?? { title: tpl?.name ?? "", body: "" };
  const labelOf = (f: FeedbackField) => splitBilingual(f.label, lang);

  const validate = (): boolean => {
    const errs: Record<string, string> = {};
    for (const f of tpl?.fields ?? []) {
      if (!f.required) continue;
      if ((f.type === "input" || f.type === "textarea" || f.type === "dropdown") && !values[f.id]?.trim()) errs[f.id] = t.feedback.missing(labelOf(f));
      if (f.type === "checkboxes") {
        const req = (f.options ?? []).map((o, i) => (typeof o === "object" && o.required ? i : -1)).filter((i) => i >= 0);
        if (req.some((i) => !ticks[f.id]?.[i])) errs[f.id] = t.feedback.missing(labelOf(f));
      }
    }
    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const runCheck = async () => {
    if (!tpl || !validate()) return;
    setBusy("check");
    setAcknowledged(false);
    setUrlCache(null);
    try {
      const res = await api.feedbackCheck(tpl.id, payload);
      setCheck({ res, snapshot });
    } catch (err) {
      toastError(err);
    } finally {
      setBusy(null);
    }
  };

  const replace = () => {
    if (!check) return;
    const next = { ...values, ...check.res.cleaned };
    setValues(next);
    // L'adresse déjà préparée contenait les valeurs d'avant : elle est oubliée / the prepared URL held the old values.
    setUrlCache(null);
    setCheck({ res: { findings: [], cleaned: {} }, snapshot: payloadKey(feedbackPayload(tpl?.fields ?? [], next)) });
    toast("success", t.feedback.replaced);
  };

  const getUrl = async (): Promise<FeedbackUrl | null> => {
    if (!tpl) return null;
    if (urlInfo) return urlInfo;
    const key = snapshot;
    const res = await api.feedbackUrl(tpl.id, payload);
    setUrlCache({ key, value: res });
    return res;
  };

  const open = async () => {
    setBusy("open");
    try {
      const res = await getUrl();
      if (res && (await native.openExternal(res.url))) toast("info", t.feedback.opened);
    } catch (err) {
      toastError(err);
    } finally {
      setBusy(null);
    }
  };

  const copy = async () => {
    setBusy("copy");
    try {
      const res = await getUrl();
      if (res && (await copyText(res.body_text))) toast("success", t.feedback.copied);
      else toast("error", t.common.copyFailed);
    } catch (err) {
      toastError(err);
    } finally {
      setBusy(null);
    }
  };

  const fieldLabelById = (id: string) => {
    const f = tpl?.fields.find((x) => x.id === id);
    return f ? labelOf(f) : id;
  };

  return (
    <div className="page page-feedback">
      <a className="back-link" href={href("/help")}>
        <ChevronLeft aria-hidden="true" />
        {t.feedback.back}
      </a>
      <header className="page-head">
        <h1 tabIndex={-1} data-screen-title>
          {card.title}
        </h1>
        <p className="lead">{card.body}</p>
      </header>

      <Stepper
        label={t.doc.steps.label}
        stateWords={{ done: t.doc.steps.done, current: t.doc.steps.current, waiting: t.doc.steps.waiting, error: t.status.error }}
        steps={[
          { label: t.feedback.stepWrite, state: check && !stale ? "done" : "current" },
          { label: t.feedback.stepCheck, state: ready ? "done" : check && !stale ? "current" : "waiting" },
          { label: t.feedback.stepSend, state: ready ? "current" : "waiting" },
        ]}
      />

      <div className="callout callout-sig" role="note">
        <ShieldCheck aria-hidden="true" />
        <div>
          <p>
            <b>{t.feedback.noticeTitle}.</b> {t.feedback.notice}
          </p>
        </div>
      </div>

      {!tpl ? (
        <Skeleton lines={6} />
      ) : (
        <form
          className="fb-form"
          onSubmit={(e) => {
            e.preventDefault();
            void runCheck();
          }}
        >
          {tpl.fields.map((f) => {
            const label = labelOf(f);
            const hint = f.description ? splitBilingual(f.description, lang) : undefined;
            if (f.type === "markdown") return null;
            if (f.type === "input" || f.type === "textarea") {
              const common = {
                label,
                hint,
                placeholder: f.placeholder ?? undefined,
                requiredText: f.required ? t.common.required : undefined,
                optionalText: f.required ? undefined : t.common.optional,
                error: errors[f.id],
                value: values[f.id] ?? "",
              };
              return f.type === "input" ? (
                <TextField key={f.id} {...common} onChange={(e) => setValues((v) => ({ ...v, [f.id]: e.target.value }))} />
              ) : (
                <TextArea
                  key={f.id}
                  {...common}
                  rows={f.render ? 6 : 5}
                  className={f.render ? "field-mono" : undefined}
                  onChange={(e) => setValues((v) => ({ ...v, [f.id]: e.target.value }))}
                />
              );
            }
            if (f.type === "dropdown") {
              const opts = (f.options ?? []).map(optLabel);
              const pickHint = f.pick ? t.feedback.pickOnGithub(label, f.pick) : values[f.id] ? t.feedback.pickOnGithub(label, values[f.id]) : t.feedback.pickYours(label);
              return (
                <fieldset key={f.id} className="field fb-choice">
                  <legend className="field-label">
                    {label}
                    {f.required ? <span className="field-flag">{t.common.required}</span> : null}
                  </legend>
                  <div className="choice-list">
                    {opts.map((o) => (
                      <label key={o} className={values[f.id] === o ? "choice is-on" : "choice"}>
                        <input type="radio" name={f.id} checked={values[f.id] === o} onChange={() => setValues((v) => ({ ...v, [f.id]: o }))} />
                        <span>{splitBilingual(o, lang)}</span>
                      </label>
                    ))}
                  </div>
                  <p className="hint hint-sig">{pickHint}</p>
                  {errors[f.id] ? <p className="field-error">{errors[f.id]}</p> : null}
                </fieldset>
              );
            }
            if (f.type === "checkboxes") {
              return (
                <fieldset key={f.id} className="field fb-choice">
                  <legend className="field-label">{label}</legend>
                  {(f.options ?? []).map((o, i) => (
                    <Checkbox
                      key={i}
                      checked={!!ticks[f.id]?.[i]}
                      onChange={(v) => setTicks((s) => ({ ...s, [f.id]: Object.assign([...(s[f.id] ?? [])], { [i]: v }) }))}
                      label={splitBilingual(optLabel(o), lang)}
                    />
                  ))}
                  <p className="hint hint-sig">{t.feedback.tickOnGithub}</p>
                  {errors[f.id] ? <p className="field-error">{errors[f.id]}</p> : null}
                </fieldset>
              );
            }
            return null;
          })}

          {stale ? (
            <p className="callout callout-plain" role="status">
              {t.feedback.edited}
            </p>
          ) : null}

          {check && !stale ? (
            findings.length ? (
              <section className="fb-result fb-found" aria-live="polite">
                <h2 className="fb-result-title">
                  <TriangleExclamationPoint aria-hidden="true" />
                  {t.feedback.foundTitle(findings.reduce((a, f) => a + f.count, 0))}
                </h2>
                <ul className="fb-findings">
                  {findings.map((f) => (
                    <li key={f.field}>
                      {t.feedback.foundField(fieldLabelById(f.field), f.count)}
                      {f.labels.map((l) => (
                        <span key={l} className="ent-tag">
                          {l}
                        </span>
                      ))}
                    </li>
                  ))}
                </ul>
                <p>{t.feedback.foundBody}</p>
                <h3 className="set-legend">{t.feedback.preview}</h3>
                {Object.entries(check.res.cleaned)
                  .filter(([k, v]) => v !== values[k])
                  .map(([k, v]) => (
                    <div key={k} className="fb-preview">
                      <p className="meta">{fieldLabelById(k)}</p>
                      <p className="fb-preview-text">
                        <SafeInline text={v} />
                      </p>
                    </div>
                  ))}
                <div className="btn-row">
                  <Button variant="primary" onClick={replace}>
                    {t.feedback.replace}
                  </Button>
                  {!acknowledged ? (
                    <Button variant="secondary" onClick={() => setAcknowledged(true)}>
                      {t.feedback.invented}
                    </Button>
                  ) : null}
                </div>
              </section>
            ) : (
              <section className="fb-result fb-clean" aria-live="polite">
                <h2 className="fb-result-title">
                  <CircleCheck aria-hidden="true" />
                  {t.feedback.cleanTitle}
                </h2>
                <p>{t.feedback.cleanBody}</p>
              </section>
            )
          ) : null}

          {urlInfo?.truncated ? <p className="callout callout-plain">{t.feedback.truncated}</p> : null}

          {ready ? (
            // Avant le bouton : le navigateur enverra le texte à github.com dès l'ouverture (HON-15).
            // Before the button: the browser will send the text to github.com as soon as the page opens.
            <section className="callout callout-sig fb-github-notice" aria-labelledby={`${noticeId}-t`}>
              <ExternalLink aria-hidden="true" />
              <div>
                <h2 id={`${noticeId}-t`} className="set-legend">
                  {t.feedback.githubNoticeTitle}
                </h2>
                <p id={noticeId}>{githubNotice}</p>
              </div>
            </section>
          ) : null}

          <div className="fb-actions">
            {ready ? (
              <>
                <Button
                  variant="primary"
                  icon={<ExternalLink aria-hidden="true" />}
                  busy={busy === "open"}
                  aria-describedby={noticeId}
                  onClick={() => void open()}
                >
                  {t.feedback.open}
                </Button>
                <Button variant="secondary" icon={<Copy aria-hidden="true" />} busy={busy === "copy"} onClick={() => void copy()}>
                  {t.feedback.copy}
                </Button>
                <Button variant="ghost" type="submit" busy={busy === "check"}>
                  {t.feedback.check}
                </Button>
              </>
            ) : (
              <Button variant="primary" type="submit" icon={<ShieldCheck aria-hidden="true" />} busy={busy === "check"} disabled={!textFields.length}>
                {busy === "check" ? t.feedback.checking : t.feedback.check}
              </Button>
            )}
          </div>
          <p className="hint">{t.feedback.account}</p>
        </form>
      )}
    </div>
  );
}
