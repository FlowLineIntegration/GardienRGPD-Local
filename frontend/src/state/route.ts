/* Routage par l'adresse (#/…), pur et testé / hash routing, pure and tested.
   Seules les adresses « #/… » sont des écrans : un fragment ordinaire (« #main » d'un lien d'évitement) n'en est pas un
   et ne doit jamais renvoyer à l'accueil. / Only "#/…" addresses are screens: a plain fragment ("#main" of a skip link)
   is not one and must never send the user back home. */

export type RouteName = "home" | "document" | "library" | "journal" | "settings" | "help" | "feedback" | "onboarding";

export interface Route {
  name: RouteName;
  id?: string;
  sub?: string;
  query: Record<string, string>;
}

/** Vrai pour une adresse d'écran (#/… ou vide) / true for a screen address ("#/…" or empty). */
export function isRouteHash(hash: string): boolean {
  return hash === "" || hash === "#" || hash.startsWith("#/");
}

export function parseHash(hash: string): Route {
  const h = hash.replace(/^#\/?/, "");
  const [path, qs] = h.split("?");
  const parts = (path ?? "")
    .split("/")
    .filter(Boolean)
    .map((p) => {
      try {
        return decodeURIComponent(p);
      } catch {
        return p;
      }
    });
  const query = Object.fromEntries(new URLSearchParams(qs ?? ""));
  switch (parts[0]) {
    case "document":
      return parts[1] ? { name: "document", id: parts[1], query } : { name: "library", query };
    case "library":
      return { name: "library", query };
    case "journal":
      return { name: "journal", query };
    case "settings":
      return { name: "settings", sub: parts[1] ?? "protection", query };
    case "help":
      if (parts[1] === "write" && parts[2]) return { name: "feedback", sub: parts[2], query };
      return { name: "help", query };
    case "onboarding":
      return { name: "onboarding", query };
    default:
      return { name: "home", query };
  }
}

/** Adresse interne « #/… » / internal address. */
export function href(to: string): string {
  return `#${to.startsWith("/") ? to : `/${to}`}`;
}

/** Clé qui déclenche le focus sur le titre de l'écran : l'étape du premier lancement en fait partie.
 *  Key that moves focus to the screen title: the first-launch step is part of it. */
export function focusKey(route: Route): string {
  const step = route.name === "onboarding" ? (route.query.step ?? "1") : "";
  return `${route.name}/${route.id ?? ""}/${route.sub ?? ""}/${step}`;
}
