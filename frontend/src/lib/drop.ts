/* Glisser-déposer dans la fenêtre (pur, testé) / drag and drop into the window (pure, tested).
   Défense en profondeur : un lien ou un texte lâché sur la fenêtre ne doit jamais la faire naviguer (la fenêtre de
   bureau annule déjà ces navigations, desktop.WindowGuard). Seul un champ de saisie reçoit un texte lâché.
   Defence in depth: a link or text dropped on the window must never navigate it (the desktop window already cancels
   such navigations). Only a text field receives dropped text. */

export interface DropPolicy {
  /** Appeler preventDefault sur dragover et drop / call preventDefault on dragover and drop. */
  prevent: boolean;
  /** Des fichiers à ajouter / files to import. */
  files: boolean;
}

/** Que faire d'un glisser selon ses types (DataTransfer.types) et sa cible ? Des fichiers : toujours pris ici (ajout).
 *  Autre chose (lien, texte, image d'une page) : bloqué, sauf au-dessus d'un champ de saisie.
 *  What to do with a drag given its types and target: files are always taken here; anything else is blocked, except
 *  over a text field. */
export function dropPolicy(types: readonly string[] | null | undefined, editableTarget: boolean): DropPolicy {
  const files = (types ?? []).includes("Files");
  return { files, prevent: files || !editableTarget };
}

/** Élément visé par un glisser, réduit à ce que la règle lit (HTMLElement, HTMLInputElement, HTMLTextAreaElement).
 *  The drag target, reduced to what the rule reads. */
export interface DropTargetLike {
  tagName: string;
  /** HTMLInputElement.type : le navigateur rend « text » pour un type absent ou inconnu / "text" when missing. */
  type?: string | null;
  isContentEditable?: boolean;
  readOnly?: boolean;
  disabled?: boolean;
}

/** Types de champ qui reçoivent du texte tapé ou lâché / input types that take typed or dropped text. */
const TEXT_INPUT_TYPES = new Set(["", "text", "search", "email", "url", "tel", "password", "number"]);

/** La cible reçoit-elle un texte lâché ? Seuls les champs de texte (input de type texte, recherche, e-mail, adresse,
 *  téléphone, mot de passe, nombre, ou sans type), les zones de texte et le contenu modifiable comptent ; une case à
 *  cocher, un bouton radio, une liste, un bouton ou un champ en lecture seule ou désactivé ne comptent pas.
 *  Does the target take dropped text? Only text-like inputs, textareas and contenteditable content do; a checkbox,
 *  radio, select, button, or a read-only or disabled field does not. */
export function isTextField(el: DropTargetLike | null | undefined): boolean {
  if (!el) return false;
  if (el.isContentEditable === true) return true;
  const tag = el.tagName.toLowerCase();
  if (tag !== "input" && tag !== "textarea") return false;
  if (el.readOnly === true || el.disabled === true) return false;
  if (tag === "textarea") return true;
  return TEXT_INPUT_TYPES.has((el.type ?? "").toLowerCase());
}
