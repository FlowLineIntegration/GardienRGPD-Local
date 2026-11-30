/* Choix de documents : boîte native dans la fenêtre de bureau, sinon <input type=file> + envoi multipart.
   Document picking: native dialog in the desktop window, else <input type=file> + multipart upload. */

import { useRef } from "react";
import { useT } from "../i18n";
import { importFiles, pickAndImport } from "../state/store";

/** Extensions acceptées (SPEC §3, engine.SUPPORTED_EXTENSIONS) ; .doc, .dot, .ppt, .pps et .pot sont lus par leur
 *  contenu (un RTF ou une page web enregistrés ainsi passent, un vrai fichier 97-2003 est refusé avec un message qui
 *  dit quoi faire), .ots et .otg sont des modèles OpenDocument (addendum A2). / Accepted extensions; the old Office
 *  ones are read by their content, .ots and .otg are OpenDocument templates. */
export const ACCEPT =
  ".pdf,.docx,.docm,.dotx,.dotm,.doc,.dot,.pptx,.pptm,.ppsx,.potx,.ppt,.pps,.pot,.odt,.ott,.fodt,.odp,.otp,.fodp,.odg,.otg,.rtf,.html,.htm,.xhtml,.eml,.mht,.mhtml,.msg,.txt,.text,.md,.markdown,.xlsx,.xlsm,.xls,.xlsb,.ods,.ots,.csv,.tsv";

export function useFilePicker() {
  const t = useT();
  const input = useRef<HTMLInputElement>(null);
  const open = async () => {
    const handled = await pickAndImport(t.importing);
    if (!handled) input.current?.click();
  };
  const element = (
    <input
      ref={input}
      type="file"
      multiple
      hidden
      accept={ACCEPT}
      onChange={(e) => {
        const files = Array.from(e.target.files ?? []);
        e.target.value = "";
        if (files.length) void importFiles(files, t.importing);
      }}
    />
  );
  return { open, element };
}
