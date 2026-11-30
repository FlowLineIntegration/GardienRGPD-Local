/* Cadre de l'application : barre latérale (logo, 5 rubriques, carte d'état), contenu, messages.
   Application frame: sidebar (logo, 5 sections, status card), content, toasts. */

import { useEffect, useRef, useState, type ReactNode } from "react";
import { CircleQuestionMark, Cpu, FolderOpen, House, ScrollText, Settings as SettingsIcon, WifiOff } from "lucide-react";
import { useT } from "./i18n";
import { Logo } from "./components/Logo";
import { Toasts } from "./components/Toasts";
import { Button } from "./components/Button";
import { EmptyState } from "./components/EmptyState";
import { ProgressBar } from "./components/ProgressBar";
import { trustHeadline, useClaudeConnected, useTrust } from "./components/Trust";
import { boot, href, importFiles, pick, useApp, type RouteName } from "./state/store";
import { focusKey } from "./state/route";
import { formatNumber } from "./lib/format";
import { dropPolicy, isTextField } from "./lib/drop";
import { HomeScreen } from "./screens/Home";
import { DocumentScreen } from "./screens/Document";
import { LibraryScreen } from "./screens/Library";
import { JournalScreen } from "./screens/Journal";
import { SettingsScreen } from "./screens/Settings";
import { HelpScreen } from "./screens/Help";
import { FeedbackScreen } from "./screens/Feedback";
import { OnboardingScreen } from "./screens/Onboarding";

type NavKey = "home" | "library" | "journal" | "settings" | "help";

function navKeyOf(name: RouteName): NavKey | null {
  if (name === "home") return "home";
  if (name === "document" || name === "library") return "library";
  if (name === "journal") return "journal";
  if (name === "settings") return "settings";
  if (name === "help" || name === "feedback") return "help";
  return null;
}

function Sidebar() {
  const t = useT();
  const lang = useApp((s) => s.lang);
  const route = useApp((s) => s.route);
  const status = useApp((s) => s.status);
  const docs = useApp((s) => s.docs);
  const claudeOn = useClaudeConnected();
  const trust = useTrust();
  const current = navKeyOf(route.name);
  const toReview = docs.filter((d) => d.pending_decisions > 0).length;

  const items: { key: NavKey; to: string; label: string; icon: ReactNode; badge?: number }[] = [
    { key: "home", to: "/", label: t.nav.home, icon: <House aria-hidden="true" /> },
    { key: "library", to: "/library", label: t.nav.library, icon: <FolderOpen aria-hidden="true" />, badge: toReview || undefined },
    { key: "journal", to: "/journal", label: t.nav.journal, icon: <ScrollText aria-hidden="true" /> },
    { key: "settings", to: "/settings", label: t.nav.settings, icon: <SettingsIcon aria-hidden="true" /> },
    { key: "help", to: "/help", label: t.nav.help, icon: <CircleQuestionMark aria-hidden="true" /> },
  ];

  const net = trust.net;
  const head = trustHeadline(trust.state, t);
  const llm = status?.llm;
  const dl = status?.models.download;
  const downloading = dl && (dl.state === "running" || dl.state === "verifying");
  const aiState = downloading ? null : llm ? t.settings.ai.states[llm.state] ?? llm.state : "—";
  const aiTone = llm?.state === "ready" ? "ok" : llm?.state === "error" || llm?.state === "missing_binary" ? "err" : "idle";

  return (
    <aside className="sidebar">
      <a className="sidebar-logo" href={href("/")} aria-label={t.app.name}>
        <Logo brand={t.app.brand} local={t.app.local} />
      </a>
      <nav aria-label={t.nav.label}>
        <ul className="nav">
          {items.map((it) => (
            <li key={it.key}>
              <a className={current === it.key ? "nav-item is-current" : "nav-item"} href={href(it.to)} aria-current={current === it.key ? "page" : undefined}>
                <span className="nav-icon">{it.icon}</span>
                <span className="nav-label">{it.label}</span>
                {it.badge ? (
                  <span className="nav-badge" aria-label={t.nav.pendingBadge(it.badge)} title={t.nav.pendingBadge(it.badge)}>
                    {it.badge}
                  </span>
                ) : null}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <div className="side-status">
        <a className={head.warn ? "side-card is-warn" : "side-card"} href={href("/help")} title={t.home.trustHow}>
          <span className="side-card-head">
            {head.icon}
            <span>{head.text}</span>
          </span>
          {net ? (
            <span className="side-lines">
              <span className={net.guard ? "side-line" : "side-line is-warn"}>
                <span className={net.guard ? "dot-sq is-on" : "dot-sq is-err"} aria-hidden="true" />
                {net.guard ? t.side.guardOn : t.side.guardOff}
              </span>
              <span className={trust.state === "outbound" ? "side-line num is-warn" : "side-line num"}>{t.side.outbound(net.outbound)}</span>
              <span className="side-line num">{t.side.blocked(net.blocked)}</span>
              {net.allowed_sessions > 0 ? <span className="side-line num">{t.side.allowed(net.allowed_sessions)}</span> : null}
              {claudeOn ? (
                <span className="side-line">
                  <span className="dot-sq is-sig" aria-hidden="true" />
                  {t.side.claude}
                </span>
              ) : null}
            </span>
          ) : (
            <span className="side-lines">
              <span className="side-line">{t.common.loading}</span>
            </span>
          )}
        </a>
        <a className="side-card side-card-ai" href={href("/settings/ai")} title={t.side.details}>
          <span className="side-card-head">
            <Cpu aria-hidden="true" />
            <span>{t.side.ai}</span>
            {aiState ? <span className={`side-state side-state-${aiTone}`}>{aiState}</span> : null}
          </span>
          {downloading && dl ? (
            <span className="side-dl">
              <ProgressBar value={dl.received} max={dl.total || 1} label={t.analyze.downloading} size="thin" />
              <span className="side-line num">
                {formatNumber(dl.total ? (dl.received / dl.total) * 100 : 0, lang)}
                {" %"}
              </span>
            </span>
          ) : null}
        </a>
      </div>
    </aside>
  );
}

function ConnectionBanner() {
  const t = useT();
  const stream = useApp((s) => s.stream);
  const [seconds, setSeconds] = useState<number | null>(null);
  useEffect(() => {
    if (stream.state !== "lost" || stream.retryIn === null) {
      setSeconds(null);
      return;
    }
    const until = Date.now() + stream.retryIn;
    const tick = () => setSeconds(Math.max(0, Math.ceil((until - Date.now()) / 1000)));
    tick();
    const id = window.setInterval(tick, 500);
    return () => window.clearInterval(id);
  }, [stream]);
  if (stream.state !== "lost") return null;
  // Seul le texte fixe est annoncé ; le décompte change chaque seconde et reste hors de la zone annoncée.
  // Only the fixed text is announced; the countdown changes every second and stays out of the live region.
  return (
    <div className="conn-banner">
      <WifiOff aria-hidden="true" />
      <span role="status">{t.conn.lost}</span>
      <span aria-hidden="true">{t.conn.retry(seconds ?? 0)}</span>
    </div>
  );
}

/** La cible d'un glisser est-elle un champ de texte ? Case à cocher, bouton radio et liste n'en sont pas (lib/drop.ts).
 *  Is the drag target a text field? A checkbox, radio or select is not. */
function isEditable(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && isTextField(target);
}

/** Dépôt de fichiers partout dans la fenêtre ; tout autre glisser (lien, texte) est bloqué hors des champs de saisie,
 *  pour qu'il ne fasse jamais naviguer la fenêtre (lib/drop.ts). / Drop files anywhere in the window; any other drag
 *  is blocked outside text fields so it never navigates the window. `accept` false (premier lancement) : rien n'est
 *  ajouté, tout est bloqué. / `accept` false (first launch): nothing is imported, everything is blocked. */
function GlobalDrop({ accept = true }: { accept?: boolean }) {
  const t = useT();
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  useEffect(() => {
    const policy = (e: DragEvent) => {
      const p = dropPolicy(Array.from(e.dataTransfer?.types ?? []), isEditable(e.target));
      return accept ? p : { prevent: p.prevent, files: false };
    };
    const enter = (e: DragEvent) => {
      const p = policy(e);
      if (p.prevent) e.preventDefault();
      if (!p.files) return;
      depth.current++;
      setOver(true);
    };
    const leave = (e: DragEvent) => {
      if (!policy(e).files) return;
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setOver(false);
    };
    const overFn = (e: DragEvent) => {
      if (policy(e).prevent) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      const p = policy(e);
      if (p.prevent) e.preventDefault();
      if (!p.files) return;
      depth.current = 0;
      setOver(false);
      const files = Array.from(e.dataTransfer?.files ?? []);
      if (files.length) void importFiles(files, t.importing);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", overFn);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", overFn);
      window.removeEventListener("drop", drop);
    };
  }, [t, accept]);
  if (!over) return null;
  return (
    <div className="drop-overlay" aria-hidden="true">
      <p>{t.home.dropActive}</p>
    </div>
  );
}

function Screen() {
  const route = useApp((s) => s.route);
  switch (route.name) {
    case "home":
      return <HomeScreen />;
    case "document":
      return <DocumentScreen id={route.id!} key={route.id} />;
    case "library":
      return <LibraryScreen />;
    case "journal":
      return <JournalScreen />;
    case "settings":
      return <SettingsScreen section={route.sub ?? "protection"} />;
    case "help":
      return <HelpScreen />;
    case "feedback":
      return <FeedbackScreen templateId={route.sub!} key={route.sub} />;
    case "onboarding":
      return <OnboardingScreen />;
  }
}

/** Met le focus sur le titre de l'écran après une navigation / moves focus to the screen title after navigating. */
function useFocusOnNavigate() {
  const route = useApp((s) => s.route);
  const first = useRef(true);
  // Changer d'étape du premier lancement compte comme une navigation / a first-launch step change counts too.
  const key = focusKey(route);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const id = window.requestAnimationFrame(() => {
      const h = document.querySelector<HTMLElement>("[data-screen-title]");
      h?.focus({ preventScroll: true });
      document.getElementById("main")?.scrollTo({ top: 0 });
    });
    return () => window.cancelAnimationFrame(id);
  }, [key]);
}

export function App() {
  const t = useT();
  const bootState = useApp((s) => s.boot);
  const bootError = useApp((s) => s.bootError);
  const lang = useApp((s) => s.lang);
  const routeName = useApp((s) => s.route.name);
  useFocusOnNavigate();

  useEffect(() => {
    document.title = t.app.name;
  }, [t]);

  if (bootState === "loading") {
    return (
      <div className="splash" role="status">
        <Logo brand={t.app.brand} local={t.app.local} />
        <ProgressBar label={t.common.loading} size="thin" />
      </div>
    );
  }
  if (bootState === "error") {
    return (
      <div className="splash">
        <EmptyState
          illustration="error"
          title={t.boot.title}
          body={bootError ? `${pick(bootError, lang)} ${t.boot.body}` : t.boot.body}
          action={
            <Button variant="primary" onClick={() => void boot()}>
              {t.boot.retry}
            </Button>
          }
        />
      </div>
    );
  }
  if (routeName === "onboarding") {
    return (
      <>
        <OnboardingScreen />
        <Toasts />
        <GlobalDrop accept={false} />
      </>
    );
  }
  return (
    <div className={`app app-${routeName}`}>
      {/* Le routage lit l'adresse (#/…) : le lien d'évitement déplace le focus sans changer l'adresse.
          Hash routing: the skip link moves focus without changing the address. */}
      <a
        className="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          const main = document.getElementById("main");
          main?.focus();
          main?.scrollTo({ top: 0 });
        }}
      >
        {t.app.skip}
      </a>
      <Sidebar />
      <main id="main" className="main" tabIndex={-1}>
        <ConnectionBanner />
        <Screen />
      </main>
      <Toasts />
      <GlobalDrop />
    </div>
  );
}
