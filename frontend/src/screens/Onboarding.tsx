/* Premier lancement : trois étapes calmes — ce que fait l'outil, tout reste ici, l'IA locale (ou plus tard).
   First launch: three calm steps — what it does, everything stays here, the local AI (or later). */

import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, Download } from "lucide-react";
import { api } from "../api/client";
import { useT } from "../i18n";
import { Button } from "../components/Button";
import { Illustration } from "../components/EmptyState";
import { Logo } from "../components/Logo";
import { StepDots } from "../components/Stepper";
import { SafeInline } from "../components/SafeMarkdown";
import { navigate, refreshStatus, saveSettings, setQuery, toastError, useApp } from "../state/store";
import { formatBytes, formatNumber, type Lang } from "../lib/format";

const TOTAL = 3;

export function OnboardingScreen() {
  const t = useT();
  const lang = useApp((s) => s.lang) as Lang;
  const status = useApp((s) => s.status);
  const query = useApp((s) => s.route.query);
  const step = Math.min(TOTAL, Math.max(1, parseInt(query.step ?? "1", 10) || 1));
  const [busy, setBusy] = useState(false);
  const o = t.onboarding;
  const go = (n: number) => setQuery({ step: n === 1 ? null : String(n) });
  const net = status?.network;
  const models = status?.models;
  const installed = (models?.installed.length ?? 0) > 0;
  const dl = models?.download;
  const downloading = dl && (dl.state === "running" || dl.state === "verifying");
  const size = models?.catalog?.find((m) => m.key === models.selected)?.size ?? 5_990_551_040;

  const finish = async () => {
    setBusy(true);
    await saveSettings({ onboarding_done: true }, { quiet: true });
    setBusy(false);
    navigate("/");
  };

  const install = async () => {
    if (!models) return;
    setBusy(true);
    try {
      await api.downloadModel(models.selected);
      await refreshStatus();
      await saveSettings({ onboarding_done: true }, { quiet: true });
      navigate("/");
    } catch (err) {
      toastError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="onb">
      <main className="onb-card" aria-label={o.label}>
        <div className="onb-top">
          <Logo brand={t.app.brand} local={t.app.local} />
          <div className="onb-progress">
            <StepDots total={TOTAL} current={step - 1} label={o.step(step, TOTAL)} />
            <span className="meta">{o.step(step, TOTAL)}</span>
          </div>
        </div>

        {step === 1 ? (
          <section className="onb-step" aria-labelledby="onb-t">
            <Illustration name="welcome" size={150} />
            <h1 id="onb-t" tabIndex={-1} data-screen-title>
              {o.s1Title}
            </h1>
            <p className="lead">{o.s1Lead}</p>
            <ol className="onb-points">
              {o.s1Points.map((p, i) => (
                <li key={i}>
                  <span className="how-num" aria-hidden="true">
                    {i + 1}
                  </span>
                  <span>
                    <SafeInline text={p} />
                  </span>
                </li>
              ))}
            </ol>
          </section>
        ) : step === 2 ? (
          <section className="onb-step" aria-labelledby="onb-t">
            <Illustration name="offline" size={150} />
            <h1 id="onb-t" tabIndex={-1} data-screen-title>
              {o.s2Title}
            </h1>
            <p className="lead">{o.s2Lead}</p>
            <dl className="onb-counters">
              <div>
                <dt>{t.home.trustOutbound(net?.outbound ?? 0)}</dt>
                <dd className="num">{formatNumber(net?.outbound ?? 0, lang)}</dd>
              </div>
              <div>
                <dt>{t.home.trustBlocked(net?.blocked ?? 0)}</dt>
                <dd className="num">{formatNumber(net?.blocked ?? 0, lang)}</dd>
              </div>
              <div>
                <dt>{net?.guard === false ? t.side.guardOff : t.side.guardOn}</dt>
                <dd>
                  <span className={net?.guard === false ? "dot-sq is-err" : "dot-sq is-on"} aria-hidden="true" />
                </dd>
              </div>
            </dl>
            <p className="hint">{o.s2Note}</p>
            <p className="hint">{o.s2Claude}</p>
          </section>
        ) : (
          <section className="onb-step" aria-labelledby="onb-t">
            <Illustration name="ai" size={150} />
            <h1 id="onb-t" tabIndex={-1} data-screen-title>
              {o.s3Title}
            </h1>
            <p className="lead">{o.s3Lead}</p>
            {installed ? (
              <p className="ok-line">
                <Check aria-hidden="true" />
                {o.s3Installed}
              </p>
            ) : (
              <>
                <p className="onb-size">{o.s3Size(formatBytes(size, t, lang))}</p>
                <p className="hint">{t.settings.ai.downloadOnce}</p>
                <p className="hint">{o.laterNote}</p>
              </>
            )}
          </section>
        )}

        <footer className="onb-foot">
          {step > 1 ? (
            <Button variant="ghost" icon={<ArrowLeft aria-hidden="true" />} onClick={() => go(step - 1)}>
              {o.back}
            </Button>
          ) : (
            <span />
          )}
          <div className="btn-row">
            {step < TOTAL ? (
              <Button variant="primary" iconEnd={<ArrowRight aria-hidden="true" />} onClick={() => go(step + 1)} data-autofocus>
                {o.next}
              </Button>
            ) : installed || downloading ? (
              <Button variant="primary" busy={busy} onClick={() => void finish()}>
                {o.finish}
              </Button>
            ) : (
              <>
                <Button variant="secondary" disabled={busy} onClick={() => void finish()}>
                  {o.later}
                </Button>
                <Button variant="primary" icon={<Download aria-hidden="true" />} busy={busy} onClick={() => void install()}>
                  {o.install}
                </Button>
              </>
            )}
          </div>
        </footer>
      </main>
    </div>
  );
}
