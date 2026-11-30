/* Réglages : protection, IA locale, confidentialité, affichage, Claude, à propos.
   Settings: protection, local AI, privacy, display, Claude, about. Each change is saved at once. */

import { useEffect, useId, useState, type ReactNode } from "react";
import {
  Bot,
  Check,
  Copy,
  Cpu,
  Download,
  FolderOpen,
  Info,
  Monitor,
  Moon,
  Play,
  Plug,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  Sun,
  TriangleExclamationPoint,
  Type,
  Unplug,
  X,
} from "lucide-react";
import type { ClaudeStatus, MaskRule, Mode, OriginalImpact, Settings } from "../api/types";
import { api, native } from "../api/client";
import { useT } from "../i18n";
import { Button } from "../components/Button";
import { Card, DetailRow } from "../components/Card";
import { Checkbox, Skeleton } from "../components/Field";
import { ProgressBar } from "../components/ProgressBar";
import { Segmented } from "../components/Segmented";
import { Switch } from "../components/Switch";
import { ConfirmDialog } from "../components/Dialog";
import { Illustration } from "../components/EmptyState";
import { SafeInline } from "../components/SafeMarkdown";
import { copyText, deleteAll, href, refreshStatus, saveSettings, setState, toast, toastError, useApp } from "../state/store";
import { formatBytes, formatDay, formatDuration, formatNumber, formatPercent, localized, mibToBytes, type Lang } from "../lib/format";
import { normalizeEvaluation } from "../lib/evaluation";
import { impactQuery, mayErase, needsEraseConfirm } from "../lib/retention";
import { claudeActions, claudeSummary, configState } from "../lib/claude";
import { haveFileHint, storageWarning } from "../lib/status";

const SECTIONS = ["protection", "ai", "privacy", "display", "claude", "about"] as const;
type SectionKey = (typeof SECTIONS)[number];

const SECTION_ICONS: Record<SectionKey, ReactNode> = {
  protection: <ShieldCheck aria-hidden="true" />,
  ai: <Cpu aria-hidden="true" />,
  privacy: <FolderOpen aria-hidden="true" />,
  display: <Type aria-hidden="true" />,
  claude: <Bot aria-hidden="true" />,
  about: <Info aria-hidden="true" />,
};

/** Indicateur « Enregistré » discret, annoncé poliment / quiet "Saved" flag, politely announced. */
function useSaver() {
  const t = useT();
  const [flag, setFlag] = useState(0);
  useEffect(() => {
    if (!flag) return;
    const id = window.setTimeout(() => setFlag(0), 2200);
    return () => window.clearTimeout(id);
  }, [flag]);
  const save = async (patch: Partial<Settings>) => {
    const ok = await saveSettings(patch, { quiet: true });
    if (ok) setFlag((n) => n + 1);
  };
  const element = (
    <span className="saved-flag" role="status" aria-live="polite">
      {flag ? (
        <>
          <Check aria-hidden="true" />
          {t.common.saved}
        </>
      ) : null}
    </span>
  );
  return { save, element };
}

function SectionHead({ title, lead, saver }: { title: string; lead: string; saver?: ReactNode }) {
  return (
    <header className="set-head">
      <div className="set-head-row">
        <h2 className="set-title">{title}</h2>
        {saver}
      </div>
      <p className="lead">{lead}</p>
    </header>
  );
}

function Fieldset({ legend, hint, children }: { legend: string; hint?: string; children: ReactNode }) {
  const id = useId();
  return (
    <div className="set-group" role="group" aria-labelledby={id}>
      <h3 id={id} className="set-legend">
        {legend}
      </h3>
      {hint ? <p className="hint">{hint}</p> : null}
      {children}
    </div>
  );
}

/* --- Protection ------------------------------------------------------------------------------------------------ */

function TermAdder({
  placeholder,
  addLabel,
  onAdd,
  labels,
  typeLabel,
}: {
  placeholder: string;
  addLabel: string;
  onAdd: (term: string, label?: string) => void;
  labels?: { value: string; text: string }[];
  typeLabel?: string;
}) {
  const [term, setTerm] = useState("");
  const [label, setLabel] = useState(labels?.[0]?.value ?? "");
  const id = useId();
  const submit = () => {
    const v = term.trim();
    if (!v) return;
    onAdd(v, labels ? label : undefined);
    setTerm("");
  };
  return (
    <div className="term-adder">
      <label className="vh" htmlFor={`${id}-t`}>
        {placeholder}
      </label>
      <input
        id={`${id}-t`}
        className="input"
        placeholder={placeholder}
        value={term}
        onChange={(e) => setTerm(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            submit();
          }
        }}
      />
      {labels ? (
        <>
          <label className="vh" htmlFor={`${id}-l`}>
            {typeLabel}
          </label>
          <select id={`${id}-l`} className="input select term-select" value={label} onChange={(e) => setLabel(e.target.value)}>
            {labels.map((l) => (
              <option key={l.value} value={l.value}>
                {l.text}
              </option>
            ))}
          </select>
        </>
      ) : null}
      <Button variant="secondary" onClick={submit} disabled={!term.trim()}>
        {addLabel}
      </Button>
    </div>
  );
}

function TermList({ items, empty, removeLabel, onRemove }: { items: { key: string; term: string; tag?: string }[]; empty: string; removeLabel: (t: string) => string; onRemove: (key: string) => void }) {
  if (!items.length) return <p className="meta">{empty}</p>;
  return (
    <ul className="term-list">
      {items.map((it) => (
        <li key={it.key} className="term">
          <span>{it.term}</span>
          {it.tag ? <span className="term-tag">{it.tag}</span> : null}
          <button type="button" className="term-x" aria-label={removeLabel(it.term)} title={removeLabel(it.term)} onClick={() => onRemove(it.key)}>
            <X aria-hidden="true" />
          </button>
        </li>
      ))}
    </ul>
  );
}

function ProtectionSection({ s }: { s: Settings }) {
  const t = useT();
  const lang = useApp((st) => st.lang);
  const taxonomy = useApp((st) => st.taxonomy);
  const { save, element } = useSaver();
  const p = t.settings.protection;
  const engineLabels = taxonomy?.engine_labels ?? [];
  const disableable = taxonomy?.disableable ?? [];
  const labelText = (l: string) => {
    const e = engineLabels.find((x) => x.label === l);
    return e ? `${l} · ${lang === "en" ? e.en : e.fr}` : l;
  };
  const maskLabels = (engineLabels.length ? engineLabels.map((e) => e.label) : ["PERSONNE", "ORGANISATION", "LIEU", "IDENTIFIANT"]).map((l) => ({
    value: l,
    text: labelText(l),
  }));
  const modes: Mode[] = ["fort", "essentiel", "personnalise"];

  const always = s.always_mask.flatMap((r) => r.terms.map((term) => ({ key: `${r.label}\u0000${term}`, term, tag: r.label })));
  const addAlways = (term: string, label = "PERSONNE") => {
    const rules: MaskRule[] = s.always_mask.map((r) => ({ ...r, terms: [...r.terms] }));
    const rule = rules.find((r) => r.label === label);
    if (rule) {
      if (!rule.terms.includes(term)) rule.terms.push(term);
    } else rules.push({ label, terms: [term] });
    void save({ always_mask: rules });
  };
  const removeAlways = (key: string) => {
    const [label, term] = key.split("\u0000");
    const rules = s.always_mask
      .map((r) => (r.label === label ? { ...r, terms: r.terms.filter((x) => x !== term) } : r))
      .filter((r) => r.terms.length);
    void save({ always_mask: rules });
  };

  return (
    <>
      <SectionHead title={t.settings.sections.protection} lead={p.lead} saver={element} />
      <Fieldset legend={p.modeLegend}>
        <div className="mode-cards" role="radiogroup" aria-label={p.modeLegend}>
          {modes.map((m) => {
            const on = s.mode === m;
            const info = p.modes[m];
            return (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={on}
                className={on ? "mode-card is-on" : "mode-card"}
                onClick={() => !on && void save({ mode: m })}
              >
                <span className="mode-radio" aria-hidden="true" />
                <span className="mode-text">
                  <span className="mode-title">
                    {info.title}
                    {info.tag ? <span className="tag tag-ink">{info.tag}</span> : null}
                  </span>
                  <span className="mode-body">{info.body}</span>
                </span>
              </button>
            );
          })}
        </div>
      </Fieldset>

      {s.mode === "personnalise" ? (
        <Fieldset legend={p.disableLegend} hint={p.disableHint}>
          {/* Valeurs de `disable` : les catégories du moteur (« personnes »…), pas les balises (« PERSONNE »).
              Values of `disable`: the engine's categories, not the tags. */}
          {disableable.length ? (
            <div className="check-grid">
              {disableable.map((c) => (
                <Checkbox
                  key={c.name}
                  checked={s.disable.includes(c.name)}
                  onChange={(v) =>
                    void save({ disable: v ? [...s.disable, c.name] : s.disable.filter((x) => x !== c.name) })
                  }
                  label={lang === "en" ? c.en : c.fr}
                />
              ))}
            </div>
          ) : (
            <p className="meta">{p.disableNone}</p>
          )}
        </Fieldset>
      ) : null}

      <Fieldset legend={p.countriesLegend} hint={p.countriesHint}>
        <div className="check-grid check-grid-countries">
          {Object.entries(p.countries).map(([code, name]) => (
            <Checkbox
              key={code}
              disabled={code === "FR"}
              checked={code === "FR" || s.countries.includes(code)}
              onChange={(v) => {
                const set = new Set(s.countries.filter((c) => c !== code));
                set.add("FR");
                if (v) set.add(code);
                void save({ countries: Array.from(set) });
              }}
              label={name}
            />
          ))}
        </div>
      </Fieldset>

      <Fieldset legend={p.alwaysLegend} hint={p.alwaysHint}>
        <TermAdder placeholder={p.alwaysPlaceholder} addLabel={p.add} onAdd={addAlways} labels={maskLabels} typeLabel={p.typeLabel} />
        <TermList items={always} empty={p.emptyList} removeLabel={p.remove} onRemove={removeAlways} />
      </Fieldset>

      <Fieldset legend={p.neverLegend} hint={p.neverHint}>
        <TermAdder
          placeholder={p.neverPlaceholder}
          addLabel={p.add}
          onAdd={(term) => !s.never_mask.includes(term) && void save({ never_mask: [...s.never_mask, term] })}
        />
        <TermList
          items={s.never_mask.map((term) => ({ key: term, term }))}
          empty={p.emptyList}
          removeLabel={p.remove}
          onRemove={(k) => void save({ never_mask: s.never_mask.filter((x) => x !== k) })}
        />
      </Fieldset>
    </>
  );
}

/* --- IA locale / local AI -------------------------------------------------------------------------------------- */

function AiSection({ s }: { s: Settings }) {
  const t = useT();
  const lang = useApp((st) => st.lang) as Lang;
  const status = useApp((st) => st.status);
  const { save, element } = useSaver();
  const [busy, setBusy] = useState<string | null>(null);
  const [showBrowserHint, setShowBrowserHint] = useState(false);
  const a = t.settings.ai;
  if (!status) return <Skeleton lines={6} />;
  const { llm, models } = status;
  const dl = models.download;
  const running = dl.state === "running" || dl.state === "verifying";
  const installed = models.installed.find((m) => m.key === models.selected) ?? models.installed[0];
  const catalog = models.catalog ?? [];
  const selected = catalog.find((m) => m.key === (s.model_key || models.selected));
  const size = selected?.size ?? installed?.size ?? dl.total;
  const stateWord = a.states[llm.state] ?? llm.state;
  const stateTone = llm.state === "ready" ? "ok" : llm.state === "error" || llm.state === "missing_binary" ? "err" : "idle";
  const ev = normalizeEvaluation(status.evaluation);
  const importing = dl.kind === "import";

  /** Rend true si l'appel a réussi (l'appelant peut alors le dire) / returns true when the call succeeded. */
  const run = async (key: string, fn: () => Promise<unknown>): Promise<boolean> => {
    setBusy(key);
    try {
      await fn();
      await refreshStatus();
      return true;
    } catch (err) {
      toastError(err);
      return false;
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <SectionHead title={t.settings.sections.ai} lead={a.lead} saver={element} />

      <Card as="div" className="model-card" pad="large">
        <div className="model-head">
          <Illustration name="ai" size={96} />
          <div className="model-id">
            <h3 className="model-name">{a.name}</h3>
            <p className="meta">{a.by}</p>
            <span className={`state-pill state-${stateTone}`}>
              <span className="dot-sq" aria-hidden="true" />
              {stateWord}
            </span>
          </div>
        </div>

        {installed ? (
          <dl className="details">
            <DetailRow label={a.file}>
              <span className="mono">{installed.file}</span>
            </DetailRow>
            <DetailRow label={a.size}>{formatBytes(installed.size, t, lang)}</DetailRow>
            <DetailRow label={a.sha}>
              {installed.verified === true ? (
                <span className="ok-line">
                  <Check aria-hidden="true" />
                  {a.verified}
                </span>
              ) : installed.verified === null ? (
                // Vérification en arrière-plan, pas un échec (UX-22) / background check, not a failure.
                <span className="meta">{a.checkingSha}</span>
              ) : (
                <span className="warn-line">{a.notVerified}</span>
              )}
            </DetailRow>
          </dl>
        ) : null}

        {!installed && catalog.length > 1 ? (
          <Fieldset legend={a.quantLegend}>
            <div className="quant-list" role="radiogroup" aria-label={a.quantLegend}>
              {catalog.map((m) => {
                const on = (s.model_key || models.selected) === m.key;
                return (
                  <button
                    key={m.key}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    className={on ? "quant is-on" : "quant"}
                    disabled={running}
                    onClick={() => !on && void save({ model_key: m.key })}
                  >
                    <span className="mode-radio" aria-hidden="true" />
                    <span>{lang === "en" ? m.label_en : m.label_fr}</span>
                  </button>
                );
              })}
            </div>
          </Fieldset>
        ) : null}

        {running ? (
          <div className="dl-box" aria-live="polite">
            <ProgressBar
              value={importing ? null : dl.received}
              max={dl.total || 1}
              label={importing ? a.verifyingImport : t.analyze.downloading}
            />
            <p className="dl-line num">
              <b>
                {importing
                  ? a.verifyingImport
                  : dl.state === "verifying"
                    ? a.verifying
                    : a.downloadOf(formatBytes(dl.received, t, lang), formatBytes(dl.total, t, lang))}
              </b>
              {dl.state === "running" && dl.speed_bps ? <span> · {a.speed(formatBytes(dl.speed_bps, t, lang))}</span> : null}
              {dl.state === "running" && dl.eta_s ? <span> · {a.eta(formatDuration(dl.eta_s * 1000, t))}</span> : null}
            </p>
            {!importing ? (
              <Button variant="secondary" icon={<X aria-hidden="true" />} busy={busy === "cancel"} onClick={() => void run("cancel", api.cancelDownload)}>
                {a.cancel}
              </Button>
            ) : null}
          </div>
        ) : !installed ? (
          <div className="dl-box">
            {dl.state === "cancelled" && !importing ? <p className="meta">{a.cancelled}</p> : null}
            {dl.state === "error" ? (
              <p className="warn-line">
                {importing ? a.importFailed : a.failed} {localized(dl.error, lang)}
              </p>
            ) : null}
            <div className="btn-row">
              <Button
                variant="primary"
                icon={<Download aria-hidden="true" />}
                busy={busy === "dl"}
                onClick={() => void run("dl", () => api.downloadModel(s.model_key || models.selected))}
              >
                {/* « Reprendre » seulement pour un téléchargement interrompu, jamais après un import raté (UX-11).
                    "Resume" only for an interrupted download, never after a failed import. */}
                {(dl.state === "cancelled" || dl.state === "error") && !importing ? a.resume : a.download(formatBytes(size, t, lang))}
              </Button>
              <Button
                variant="secondary"
                busy={busy === "import"}
                onClick={async () => {
                  await native.whenReady(300);
                  if (!native.available()) {
                    setShowBrowserHint(true);
                    return;
                  }
                  const paths = await native.pickFiles("model");
                  // Le serveur vérifie l'empreinte en arrière-plan et annonce lui-même la réussite ou l'échec.
                  // The server checks the fingerprint in the background and announces success or failure itself.
                  if (paths && paths[0] && (await run("import", () => api.importModel(paths[0])))) toast("info", a.importStarted);
                }}
              >
                {a.haveFile}
              </Button>
            </div>
            <p className="hint">{a.downloadOnce}</p>
            {showBrowserHint ? <p className="callout callout-plain">{haveFileHint(status, a)}</p> : null}
          </div>
        ) : null}
      </Card>

      <Fieldset legend={a.memoryLegend} hint={a.memoryHint}>
        <Segmented
          label={a.memoryLegend}
          value={s.low_memory}
          onChange={(v) => void save({ low_memory: v })}
          options={[
            { value: "auto", label: a.memory.auto },
            { value: "on", label: a.memory.on },
            { value: "off", label: a.memory.off },
          ]}
        />
      </Fieldset>

      <div className="set-group">
        <Switch checked={s.auto_analyze} onChange={(v) => void save({ auto_analyze: v })} label={a.autoLabel} hint={a.autoHint} />
      </div>

      {installed ? (
        <Fieldset legend={a.perfTitle}>
          <dl className="details details-grid">
            <DetailRow label={a.threads}>{formatNumber(llm.threads, lang)}</DetailRow>
            <DetailRow label={a.parallel}>{formatNumber(llm.parallel, lang)}</DetailRow>
            <DetailRow label={a.ctx}>{a.tokens(llm.ctx)}</DetailRow>
            <DetailRow label={a.rss}>{llm.rss_mb ? formatBytes(mibToBytes(llm.rss_mb), t, lang) : "—"}</DetailRow>
          </dl>
          {llm.error ? <p className="warn-line">{localized(llm.error_message ?? llm.error, lang)}</p> : null}
          <div className="btn-row">
            {llm.state === "ready" || llm.state === "starting" ? (
              <Button variant="secondary" icon={<Square aria-hidden="true" />} busy={busy === "stop"} onClick={() => void run("stop", api.llmStop)}>
                {a.stop}
              </Button>
            ) : (
              <Button variant="secondary" icon={<Play aria-hidden="true" />} busy={busy === "start"} onClick={() => void run("start", api.llmStart)}>
                {a.start}
              </Button>
            )}
          </div>
        </Fieldset>
      ) : null}

      <Fieldset legend={a.measureTitle}>
        {ev ? (
          <>
            <p className="hint">{a.measure(formatDay(ev.date, lang), ev.passages, ev.promptVersion)}</p>
            {/* Deux mesures distinctes, chacune nommée : repérer un passage, et lui donner la bonne catégorie (HON-8).
                Two distinct measurements, each named: spotting a passage, and giving it the right category. */}
            <section className="metric-group" aria-labelledby="ev-passage">
              <h4 id="ev-passage" className="metric-title">
                {a.passageTitle}
              </h4>
              <p className="hint">{a.passageHint}</p>
              <dl className="metrics metrics-auto">
                <div className="metric">
                  <dt>{a.recall}</dt>
                  <dd className="num">{formatPercent(ev.passage.recall, lang)}</dd>
                </div>
                <div className="metric">
                  <dt>{a.precision}</dt>
                  <dd className="num">{formatPercent(ev.passage.precision, lang)}</dd>
                </div>
                {ev.passage.f1 !== null ? (
                  <div className="metric">
                    <dt>{a.f1}</dt>
                    <dd className="num">{formatPercent(ev.passage.f1, lang)}</dd>
                  </div>
                ) : null}
                {ev.passage.fpRate !== null ? (
                  <div className="metric">
                    <dt>{a.fpr}</dt>
                    <dd className="num">{formatPercent(ev.passage.fpRate, lang)}</dd>
                  </div>
                ) : null}
              </dl>
            </section>
            <section className="metric-group" aria-labelledby="ev-category">
              <h4 id="ev-category" className="metric-title">
                {a.categoryTitle}
              </h4>
              <p className="hint">{a.categoryHint}</p>
              {ev.category ? (
                <dl className="metrics metrics-auto">
                  <div className="metric">
                    <dt>{a.microF1}</dt>
                    <dd className="num">{formatPercent(ev.category.microF1, lang)}</dd>
                  </div>
                  <div className="metric">
                    <dt>{a.macroF1}</dt>
                    <dd className="num">{formatPercent(ev.category.macroF1, lang)}</dd>
                  </div>
                </dl>
              ) : (
                <p className="meta">{a.categoryNone}</p>
              )}
            </section>
            {ev.negativesMaskRate !== null ? <p className="hint">{a.maskRate(formatPercent(ev.negativesMaskRate, lang))}</p> : null}
            <p className="notice">{a.measureNote}</p>
          </>
        ) : (
          <>
            <p className="hint">{a.measureNone}</p>
            <p className="meta">{a.measureHow}</p>
          </>
        )}
      </Fieldset>
    </>
  );
}

/* --- Confidentialité / privacy --------------------------------------------------------------------------------- */

/** Changement en attente de confirmation : rien n'est enregistré avant « Effacer maintenant ».
 *  Change waiting for confirmation: nothing is saved before "Erase now". */
interface PendingErase {
  patch: PrivacySettingsPatch;
  /** Mesure du serveur, ou null si elle n'a pas pu être lue / server measurement, or null if it could not be read. */
  impact: OriginalImpact | null;
}
type PrivacySettingsPatch = Partial<Pick<Settings, "keep_original" | "retention_days">>;

function PrivacySection({ s }: { s: Settings }) {
  const t = useT();
  const status = useApp((st) => st.status);
  const lang = useApp((st) => st.lang);
  const noAcl = storageWarning(status, lang);
  const { save, element } = useSaver();
  const [wipe, setWipe] = useState(false);
  const [canReveal, setCanReveal] = useState(false);
  // Contrat C6 : nombre exact d'originaux gardés, donné par le serveur (la liste chargée est plafonnée).
  // Contract C6: exact number of originals kept, from the server (the loaded list is capped).
  const [impact, setImpact] = useState<OriginalImpact | null>(null);
  const [checking, setChecking] = useState(false);
  const [pendingErase, setPendingErase] = useState<PendingErase | null>(null);
  const p = t.settings.privacy;
  // Relu quand des originaux apparaissent ou disparaissent de la liste / reread when originals come or go.
  const keptInList = useApp((st) => st.docs.filter((d) => d.original_available).length);
  useEffect(() => {
    void native.whenReady(800).then(setCanReveal);
  }, []);
  useEffect(() => {
    let alive = true;
    api
      .originalsImpact(s.keep_original, s.retention_days)
      .then((v) => alive && setImpact(v))
      .catch(() => alive && setImpact(null));
    return () => {
      alive = false;
    };
  }, [s.keep_original, s.retention_days, keptInList]);
  const days = [1, 7, 30, 90, 365];
  const current = days.includes(s.retention_days) ? s.retention_days : 30;

  /** Désactiver l'original ou raccourcir le délai : mesure d'abord, confirmation si des originaux seraient effacés.
   *  Turning the original off or shortening the period: measure first, confirm when originals would be erased. */
  const change = async (patch: PrivacySettingsPatch) => {
    if (checking || pendingErase) return;
    if (!mayErase(s, patch)) {
      await save(patch);
      return;
    }
    setChecking(true);
    let measured: OriginalImpact | null = null;
    try {
      const q = impactQuery(s, patch);
      measured = await api.originalsImpact(q.keep_original, q.retention_days);
    } catch {
      measured = null; // mesure indisponible : on confirme quand même / unknown: confirm anyway
    } finally {
      setChecking(false);
    }
    if (needsEraseConfirm(measured)) setPendingErase({ patch, impact: measured });
    else await save(patch);
  };
  const eraseLine = (pe: PendingErase) =>
    pe.impact
      ? p.erasedNow(pe.impact.erased_now)
      : pe.patch.keep_original === false
        ? p.eraseAllUnknown
        : p.eraseOlderUnknown(p.retention(pe.patch.retention_days ?? s.retention_days));

  return (
    <>
      <SectionHead title={t.settings.sections.privacy} lead={p.lead} saver={element} />
      {/* Contrat C11 : le support du dossier des données ne garde pas les droits d'accès de Windows (FAT, exFAT) ; le
          texte du serveur est montré tel quel, dans la langue de l'interface, avant tout réglage.
          Contract C11: the data folder's drive keeps no Windows access rights; the server's text, before any setting. */}
      {noAcl ? (
        <div className="callout callout-warn storage-warning" role="status">
          <TriangleExclamationPoint aria-hidden="true" />
          <p>{noAcl}</p>
        </div>
      ) : null}
      {/* Ces réglages valent aussi pour les originaux déjà gardés (contrat C6) : on le dit, avec leur nombre exact.
          These settings also apply to originals already kept: say so, with their exact number. */}
      <div className="callout" role="note">
        <Info aria-hidden="true" />
        <div>
          <p>{p.appliesKept}</p>
          {impact ? <p className="meta">{p.existing(impact.kept)}</p> : null}
        </div>
      </div>
      <div className="set-group">
        <Switch
          checked={s.keep_original}
          disabled={checking}
          onChange={(v) => void change({ keep_original: v })}
          label={p.keepLabel}
          hint={p.keepHint}
        />
      </div>
      {s.keep_original ? (
        <Fieldset legend={p.retentionLegend}>
          <Segmented
            label={p.retentionLegend}
            value={String(current)}
            onChange={(v) => void change({ retention_days: Number(v) })}
            options={days.map((d) => ({ value: String(d), label: p.retention(d) }))}
            wrap
          />
        </Fieldset>
      ) : null}
      <ConfirmDialog
        open={pendingErase !== null}
        danger
        title={p.confirmTitle}
        body={
          pendingErase ? (
            <>
              <p>
                <b>{eraseLine(pendingErase)}</b>
              </p>
              <p>{p.eraseAfter}</p>
            </>
          ) : null
        }
        confirmLabel={p.confirmErase}
        onClose={() => setPendingErase(null)}
        onConfirm={async () => {
          if (!pendingErase) return;
          await save(pendingErase.patch);
          setPendingErase(null);
        }}
      />
      <Fieldset legend={p.whereTitle}>
        <p className="path-box mono">{status?.data_dir ?? "—"}</p>
        {status?.portable ? <p className="hint">{p.portable}</p> : null}
        {canReveal && status ? (
          <div className="btn-row">
            <Button variant="secondary" icon={<FolderOpen aria-hidden="true" />} onClick={() => void native.revealInExplorer(status.data_dir)}>
              {p.openFolder}
            </Button>
          </div>
        ) : null}
      </Fieldset>
      <section className="danger-zone">
        <div>
          <h3 className="danger-title">{t.library.dangerTitle}</h3>
          <p className="hint">{t.library.dangerBody}</p>
        </div>
        <Button variant="danger" onClick={() => setWipe(true)}>
          {t.library.wipe}
        </Button>
      </section>
      <ConfirmDialog
        open={wipe}
        danger
        title={t.library.wipeTitle}
        body={<p>{t.library.wipeBody(status?.library.documents ?? 0)}</p>}
        typeWord={t.library.wipeWord}
        typeLabel={t.library.wipeType}
        confirmLabel={t.library.wipeConfirm}
        onClose={() => setWipe(false)}
        onConfirm={async () => {
          if (await deleteAll(t.library.wiped)) setWipe(false);
        }}
      />
    </>
  );
}

/* --- Affichage / display ------------------------------------------------------------------------------------------ */

function DisplaySection({ s }: { s: Settings }) {
  const t = useT();
  const { save, element } = useSaver();
  const d = t.settings.display;
  return (
    <>
      <SectionHead title={t.settings.sections.display} lead={d.lead} saver={element} />
      <Fieldset legend={d.themeLegend}>
        <Segmented
          label={d.themeLegend}
          value={s.theme}
          onChange={(v) => void save({ theme: v })}
          options={[
            { value: "system", label: d.theme.system, icon: <Monitor aria-hidden="true" /> },
            { value: "light", label: d.theme.light, icon: <Sun aria-hidden="true" /> },
            { value: "dark", label: d.theme.dark, icon: <Moon aria-hidden="true" /> },
          ]}
        />
      </Fieldset>
      <Fieldset legend={d.sizeLegend}>
        <Segmented
          label={d.sizeLegend}
          value={s.text_size}
          onChange={(v) => void save({ text_size: v })}
          options={[
            { value: "normal", label: d.size.normal, icon: <span className="aa aa-1">A</span> },
            { value: "large", label: d.size.large, icon: <span className="aa aa-2">A</span> },
            { value: "xlarge", label: d.size.xlarge, icon: <span className="aa aa-3">A</span> },
          ]}
        />
        <p className="preview-box">
          <SafeInline text={d.preview} />
        </p>
      </Fieldset>
      <Fieldset legend={d.languageLegend}>
        <Segmented
          label={d.languageLegend}
          value={s.language}
          onChange={(v) => void save({ language: v })}
          options={[
            { value: "fr", label: d.language.fr },
            { value: "en", label: d.language.en },
          ]}
        />
      </Fieldset>
    </>
  );
}

/* --- Claude ------------------------------------------------------------------------------------------------------- */

function ClaudeSection() {
  const t = useT();
  const c = t.settings.claude;
  const [info, setInfo] = useState<ClaudeStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [changed, setChanged] = useState(false);
  useEffect(() => {
    api
      .claude()
      .then((v) => {
        setInfo(v);
        setState({ claude: v });
      })
      .catch(() => setFailed(true));
  }, []);
  // « stale » : l'application a été déplacée ou son dossier de données a changé ; « Reconnecter » réécrit l'entrée.
  // "stale": the app was moved or its data folder changed; "Reconnect" rewrites the entry.
  const summary = claudeSummary(info);
  const connected = summary.state === "connected";
  const stale = summary.state === "stale";
  const actions = claudeActions(summary);
  const [busyAction, setBusyAction] = useState<"connect" | "disconnect" | null>(null);
  const act = async (what: "connect" | "disconnect") => {
    setBusy(true);
    setBusyAction(what);
    try {
      const next = what === "disconnect" ? await api.claudeDisconnect() : await api.claudeConnect();
      setInfo(next);
      setState({ claude: next });
      setChanged(true);
    } catch (err) {
      toastError(err);
    } finally {
      setBusy(false);
      setBusyAction(null);
    }
  };
  const pill = connected ? { tone: "ok", text: c.connected } : stale ? { tone: "warn", text: c.stale } : { tone: "idle", text: c.notConnected };
  return (
    <>
      <SectionHead title={t.settings.sections.claude} lead={c.lead} />
      {/* Ce qui part chez Anthropic, avant tout bouton « Connecter » (HON-1, W1).
          What goes to Anthropic, before any "Connect" button. */}
      <section className="callout callout-sig" aria-labelledby="claude-send">
        <TriangleExclamationPoint aria-hidden="true" />
        <div>
          <h3 id="claude-send" className="set-legend">
            {c.sendTitle}
          </h3>
          <p>{c.send}</p>
          <p className="meta">{c.personal}</p>
        </div>
      </section>
      {failed ? <p className="warn-line">{t.errors.loadFailed}</p> : null}
      {!info && !failed ? <Skeleton lines={4} /> : null}
      {info ? (
        <>
          <Card as="div" title={c.desktopTitle} pad="large" actions={
            info.desktop.found ? (
              <span className={`state-pill state-${pill.tone}`}>
                <span className="dot-sq" aria-hidden="true" />
                {pill.text}
              </span>
            ) : null
          }>
            {info.desktop.found ? (
              <>
                {stale ? (
                  <p className="callout callout-warn" role="note">
                    <TriangleExclamationPoint aria-hidden="true" />
                    <span>{c.staleBody}</span>
                  </p>
                ) : null}
                <dl className="details">
                  {info.desktop.configs.map((cfg) => (
                    <DetailRow key={cfg.path} label={c.config}>
                      <span className="mono path-inline">{cfg.path}</span>
                      {configState(cfg) === "stale" ? <span className="tag tag-warn">{c.staleTag}</span> : null}
                    </DetailRow>
                  ))}
                </dl>
                {/* « Reconnecter » dès qu'une configuration est périmée, même si une autre est connectée (lib/claude.ts).
                    "Reconnect" whenever a config is stale, even when another one is connected. */}
                <div className="btn-row">
                  {actions.includes("reconnect") ? (
                    <Button variant="primary" icon={<RefreshCw aria-hidden="true" />} busy={busyAction === "connect"} disabled={busy} onClick={() => void act("connect")}>
                      {c.reconnect}
                    </Button>
                  ) : null}
                  {actions.includes("connect") ? (
                    <Button variant="primary" icon={<Plug aria-hidden="true" />} busy={busyAction === "connect"} disabled={busy} onClick={() => void act("connect")}>
                      {c.connect}
                    </Button>
                  ) : null}
                  {actions.includes("disconnect") ? (
                    <Button variant="secondary" icon={<Unplug aria-hidden="true" />} busy={busyAction === "disconnect"} disabled={busy} onClick={() => void act("disconnect")}>
                      {c.disconnect}
                    </Button>
                  ) : null}
                </div>
                {changed ? (
                  <p className="callout" role="status">
                    <Info aria-hidden="true" />
                    <span>{c.restart}</span>
                  </p>
                ) : null}
              </>
            ) : (
              <p className="hint">{c.notFound}</p>
            )}
          </Card>
          <Card as="div" title={c.codeTitle} pad="large">
            <p className="hint">{c.codeHint}</p>
            <pre className="cmd-box">
              <code>{info.code.command}</code>
            </pre>
            <div className="btn-row">
              <Button
                variant="secondary"
                icon={<Copy aria-hidden="true" />}
                onClick={async () => {
                  if (await copyText(info.code.command)) toast("success", c.copiedCommand);
                  else toast("error", t.common.copyFailed);
                }}
              >
                {c.copyCommand}
              </Button>
            </div>
          </Card>
          <p className="notice">{c.honest}</p>
        </>
      ) : null}
    </>
  );
}

/* --- À propos / about ------------------------------------------------------------------------------------------- */

function AboutSection() {
  const t = useT();
  const status = useApp((st) => st.status);
  const taxonomy = useApp((st) => st.taxonomy);
  const ab = t.settings.about;
  const an = status?.analyzer;
  const sha = an?.model_sha256 ?? status?.llm.model?.sha256 ?? null;
  return (
    <>
      <SectionHead title={t.settings.sections.about} lead={ab.lead} />
      <Fieldset legend={ab.versionsTitle}>
        <dl className="details">
          <DetailRow label={ab.app}>
            {status?.app.name} {status?.app.version}
          </DetailRow>
          <DetailRow label={ab.engine}>{status?.engine.gdprguardian ?? "—"}</DetailRow>
          <DetailRow label={ab.native}>{status?.engine.native ? ab.nativeOn : ab.nativeOff}</DetailRow>
          <DetailRow label={ab.model}>
            <span className="mono">{an?.model ?? status?.llm.model?.file ?? "—"}</span>
          </DetailRow>
          {sha ? (
            <DetailRow label={ab.sha}>
              <span className="mono" title={sha}>
                {sha.slice(0, 16)}…
              </span>
            </DetailRow>
          ) : null}
          {an?.fork_commit ? (
            <DetailRow label={ab.fork}>
              <span className="mono" title={an.fork_commit}>
                {an.fork_commit.slice(0, 12)}
              </span>
            </DetailRow>
          ) : null}
          <DetailRow label={ab.prompt}>
            <span className="mono">{an?.prompt_version ?? "—"}</span>
          </DetailRow>
          <DetailRow label={ab.taxonomy}>
            <span className="mono">{an?.taxonomy_version ?? taxonomy?.version ?? "—"}</span>
          </DetailRow>
        </dl>
      </Fieldset>
      <Fieldset legend={ab.creditsTitle}>
        <ul className="credits">
          {ab.credits.map((c) => (
            <li key={c.name}>
              <span className="credit-name">{c.name}</span>
              <span className="credit-role">{c.role}</span>
              <span className="tag tag-neutral">{c.license}</span>
            </li>
          ))}
        </ul>
      </Fieldset>
      <section className="callout callout-sig" aria-label={ab.disclaimerTitle}>
        <div>
          <h3 className="set-legend">{ab.disclaimerTitle}</h3>
          <p>{ab.disclaimer}</p>
          <h3 className="set-legend">{ab.pseudoTitle}</h3>
          <p>{ab.pseudo}</p>
          <p className="meta">{ab.license}</p>
        </div>
      </section>
    </>
  );
}

export function SettingsScreen({ section }: { section: string }) {
  const t = useT();
  const s = useApp((st) => st.settings);
  const current: SectionKey = (SECTIONS as readonly string[]).includes(section) ? (section as SectionKey) : "protection";
  return (
    <div className="page page-settings">
      <header className="page-head">
        <h1 tabIndex={-1} data-screen-title>
          <SlidersHorizontal className="h-icon" aria-hidden="true" />
          {t.settings.title}
        </h1>
      </header>
      <div className="settings-layout">
        <nav className="subnav" aria-label={t.settings.sectionsLabel}>
          <ul>
            {SECTIONS.map((k) => (
              <li key={k}>
                <a className={k === current ? "subnav-item is-current" : "subnav-item"} href={href(`/settings/${k}`)} aria-current={k === current ? "page" : undefined}>
                  {SECTION_ICONS[k]}
                  <span>{t.settings.sections[k]}</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="settings-body">
          {!s ? (
            <Skeleton lines={6} />
          ) : current === "protection" ? (
            <ProtectionSection s={s} />
          ) : current === "ai" ? (
            <AiSection s={s} />
          ) : current === "privacy" ? (
            <PrivacySection s={s} />
          ) : current === "display" ? (
            <DisplaySection s={s} />
          ) : current === "claude" ? (
            <ClaudeSection />
          ) : (
            <AboutSection />
          )}
        </div>
      </div>
    </div>
  );
}
