"""Honnêteté des textes publics : Claude, pseudonymisation, réseau, construction, chemins de l'interface, annotation.
Honesty of the public texts: Claude, pseudonymisation, network, build, UI paths, labelling.

Chaque test vise une affirmation fausse relevée avant publication (HON-1, HON-2, HON-5/6, HON-7, HON-9, HON-14,
REL-1, REL-5, REL-8) ; il échoue si elle revient. D'autres vérifient que les textes décrivent ce que le code fait :
l'invite livrée, les décisions qui ne font que grandir, la conservation, les lecteurs réseau, le contrat de la SPEC.
Each test targets a false claim found before release; others check that the texts describe what the code does.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
DOCS = ["README.md", "SECURITY.md", "CHANGELOG.md", "CONTRIBUTING.md", "THIRD_PARTY.md", "docs/GOUVERNANCE.md",
        "docs/ARCHITECTURE.md", "docs/LOCAL-LLM.md", "eval/README.md", "packaging/LISEZMOI.txt", "licenses/README.md"]
FR_UI = ROOT / "frontend" / "src" / "i18n" / "fr.ts"
EN_UI = ROOT / "frontend" / "src" / "i18n" / "en.ts"
ONBOARDING_UI = ROOT / "frontend" / "src" / "screens" / "Onboarding.tsx"
SETTINGS_UI = ROOT / "frontend" / "src" / "screens" / "Settings.tsx"


def _text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Espaces et retours à la ligne réduits, apostrophes unifiées / whitespace collapsed, apostrophes unified."""
    return re.sub(r"\s+", " ", text.replace("’", "'"))


FALSE_CLAIMS = [
    # HON-1 : Claude et Anthropic / Claude and Anthropic
    r"ne lit jamais l'original", r"never reads the original", r"sans jamais lire l'original",
    r"without ever reading the original", r"c'est tout ce qu'il reçoit",
    r"aucun document n'est envoyé à Flow Line Intégration ni à un tiers",
    r"no document is sent to Flow Line Intégration or to any third party", r"pour qu'il reste sur l'ordinateur",
    r"to keep it on the computer", r"aucun document n'est envoyé sur Internet", r"no document is sent to the Internet",
    r"Ni nous ni un fournisseur d'IA ne voyons vos documents\.", r"Neither we nor any AI provider see your documents\.",
    # HON-1, variante reformulée (D4) : sans « Sans Claude », la phrase oublie ce qui part chez Anthropic ; « n'envoie
    # rien elle-même » (le navigateur ouvre GitHub) reste vrai. Reworded variant: without "Without Claude" it forgets
    # what goes to Anthropic; "sends nothing itself" (the browser opens GitHub) stays true.
    r"(?<!sans claude, )l'application n'envoie (aucun document|rien)(?! elle-même)",
    r"(?<!without claude, )the (application|app) sends (no document|nothing)(?! itself)",
    # W3 : « sans aucune connexion » oublie le téléchargement du modèle et Claude / forgets the download and Claude
    r"sans aucune connexion", r"with no connection at all",
    # D15 : « tout se passe ici », que l'interface n'affirme plus ; l'accueil dit « Le masquage et l'analyse se font
    # sur cet ordinateur, sans Internet. » / the absolute claim the UI dropped; the home lead says what runs here.
    r"tout se passe sur (cet|votre) ordinateur", r"everything happens on (this|your) computer",
    # HON-2 : pseudonymisation
    r"irréversib", r"irreversib", r"sans retour possible", r"texte (déjà )?anonymisé", r"(already-)?anonymised text",
    # HON-5/6 : garde réseau / network guard
    r"toute connexion qui ne vise pas l'ordinateur lui-même et toute résolution de nom",
    r"every connection that does not target the computer itself and every name lookup",
    # HON-7, REL-1 : code de téléchargement / download code
    r"LLAMA_CURL=OFF", r"sans code de téléchargement", r"without download code", r"cannot download anything",
    r"ne sait rien télécharger", r"compilé sans téléchargement",
    # REL-5 : reproductibilité / reproducibility
    r"(?<!pas de )construction reproductible", r"(?<!not a )reproducible build", r"même binaire", r"same binary",
    # HON-9 : annotateur / annotator (la règle 6 de l'invite, citée, dit « désignent une seule personne » / rule 6 of
    # the prompt, quoted, says "single out one person")
    r"(?<!désignent )une seule personne",
    # HON-14 : chemins de l'interface / UI paths
    r"Help > Contact us", r"0 pour ne jamais", r"0 to never keep", r"0 : jamais gardé", r"0: never kept",
]


@pytest.mark.parametrize("name", DOCS)
def test_no_false_claim_comes_back(name: str) -> None:
    text = _flat(_text(name))
    hits = [p for p in FALSE_CLAIMS if re.search(p, text, re.I)]
    assert not hits, f"{name} : {hits}"


def _claims(text: str) -> list[str]:
    return [p for p in FALSE_CLAIMS if re.search(p, _flat(text), re.I)]


def _spec() -> str:
    """SPEC aplatie, suites de commentaires des blocs de code réunies / flattened, code-comment continuations joined."""
    return _flat(re.sub(r"\n[ \t]*#(?!#) ?", " ", _text("docs/SPEC.md")))


def test_annotator_pattern_still_catches_the_old_claim() -> None:
    assert _claims("un corpus fictif de passages courts écrits et annotés par une seule personne")
    assert not _claims("« personne reconnaissable » seulement si plusieurs détails réunis désignent une seule "
                       "personne.")


def test_false_claim_patterns_catch_the_reworded_disclaimer() -> None:
    """Les formes relevées par la vérification (avertissement du README, LISEZMOI) sont prises ; les formes livrées
    passent. The forms the verifier found are caught; the shipped forms pass."""
    caught = [
        "Le traitement a lieu sur votre ordinateur : l'application n'envoie aucun document à Flow Line Intégration",
        "Tout se passe sur cet ordinateur : l’application n’envoie aucun document.",
        "Processing happens on your computer: the application sends no document to Flow Line Intégration",
        "Everything happens on this computer: the application sends no document.",
        "L'application n'envoie rien : ni nous ni un fournisseur d'IA ne voyons vos documents, sauf ceux",
        "The application sends nothing: neither we nor any AI provider see your documents, except those",
        "100 % sur son ordinateur, sans aucune connexion.", "100% on your computer, with no connection at all.",
        "Tout se passe sur cet ordinateur. Sans Claude, l’application n’envoie aucun\n  document.",
        "Everything happens on this computer. Without Claude, the application sends no\n  document.",
    ]
    allowed = [
        "Le traitement a lieu sur votre ordinateur. Sans Claude, l'application n'envoie aucun document à Flow Line.",
        "Le masquage et l’analyse se font sur cet ordinateur, sans Internet. Sans Claude,\n  l’application n’envoie "
        "aucun document.",
        "Masking and analysis run on this computer, without the Internet. Without\n  Claude, the application sends no "
        "document.",
        "Tout se passe dans `.build\\` (ignoré par git)",
        "Processing happens on your computer. Without Claude, the application sends no document to Flow Line.",
        "Sans Claude, l'application n'envoie rien : ni nous ni un fournisseur d'IA ne voyons vos documents",
        "Without Claude, the application sends nothing: neither we nor any AI provider see your documents",
        "préremplie : l'application n'envoie rien elle-même, c'est votre navigateur qui transmet le texte",
        "the prefilled GitHub page opens in your browser: the app sends nothing itself, your browser passes the text",
    ]
    assert not [s for s in caught if not _claims(s)]
    assert not [s for s in allowed if _claims(s)]


HOME_LEAD_FR = "Le masquage et l’analyse se font sur cet ordinateur, sans Internet."
HOME_LEAD_EN = "Masking and analysis run on this computer, without the Internet."


def test_readme_of_the_package_says_what_runs_here_like_the_home_screen() -> None:
    """D15 : le LISEZMOI reprend la phrase de l'accueil, plus « Tout se passe sur cet ordinateur » / the package
    readme uses the home lead, no longer "Everything happens on this computer"."""
    assert HOME_LEAD_FR in FR_UI.read_text(encoding="utf-8") and HOME_LEAD_EN in EN_UI.read_text(encoding="utf-8")
    lisezmoi = _flat(_text("packaging/LISEZMOI.txt"))
    assert _flat(HOME_LEAD_FR) in lisezmoi and _flat(HOME_LEAD_EN) in lisezmoi
    for old in ("Tout se passe sur cet ordinateur", "Everything happens on this computer"):
        assert old not in lisezmoi, old


W1_FR = ("Si vous connectez Claude, les documents que vous lui confiez partent chez Anthropic dans leur version "
         "protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas "
         "masqués.")
W1_EN = ("If you connect Claude, the documents you give it go to Anthropic in their protected version: identifiers "
         "masked, but sensitive passages in clear until you (or Claude) mask them.")


@pytest.mark.parametrize("name", ["README.md", "SECURITY.md", "docs/ARCHITECTURE.md", "packaging/LISEZMOI.txt"])
def test_claude_transfer_to_anthropic_is_disclosed(name: str) -> None:
    text = _flat(_text(name))
    assert W1_FR in text and "Sans Claude, rien ne quitte cet ordinateur" in text
    if name != "packaging/LISEZMOI.txt":
        assert W1_EN in text and "Without Claude, nothing leaves this computer" in text
    else:  # texte replié à 70 colonnes, puis aplati / wrapped text, flattened
        assert "go to Anthropic in their protected version" in text


def test_readme_tells_what_an_anthropic_transfer_means() -> None:
    text = _flat(_text("README.md"))
    for needle in ("transfert de données personnelles", "base légale", "accord de traitement des données",
                   "art. 9 et 10", "transfer of personal data", "data processing agreement",
                   "Claude est invité à ne pas lire l'original", "garde-fou du plugin `gdprguardian`"):
        assert needle in text, needle


W2_FR = ("Les identifiants directs sont remplacés par des balises ; le texte produit ne contient aucune table de "
         "correspondance.")


@pytest.mark.parametrize("name", ["README.md", "docs/GOUVERNANCE.md"])
def test_output_is_called_pseudonymisation(name: str) -> None:
    text = _flat(_text(name))
    assert W2_FR in text and "c'est une pseudonymisation, pas une anonymisation" in text
    assert "Traitez le résultat comme des données personnelles" in text
    assert "pseudonymisation, not anonymisation" in text
    assert re.search(r"considérant 26", text) and re.search(r"art\. 4", text, re.I)


def test_other_texts_say_pseudonymisation_too() -> None:
    for name in ("packaging/LISEZMOI.txt", "SECURITY.md", "CHANGELOG.md", "docs/ARCHITECTURE.md"):
        assert "pseudonymis" in _text(name), name


@pytest.mark.parametrize("name", ["README.md", "docs/ARCHITECTURE.md"])
def test_network_wording_matches_what_the_guard_does(name: str) -> None:
    text = _flat(_text(name))
    assert ("Une garde réseau, installée dans chaque processus Python de l'application, y compris ceux qui "
            "convertissent les documents, refuse les connexions et les résolutions de nom vers l'extérieur") in text
    assert "contient du code de téléchargement de llama.cpp" in text and "--offline" in text
    assert "n'écoute que 127.0.0.1" in text
    # Ce qui reste hors de la garde est dit / what stays outside the guard is stated.
    assert "ne couvre pas" in text and "natif" in text
    assert "does not cover" in text


def test_architecture_lists_each_covered_path() -> None:
    text = _text("docs/ARCHITECTURE.md")
    for needle in ("sendto", "sendmsg", "gethostbyname", "gethostbyaddr", "getnameinfo", "IocpProactor.connect",
                   "IocpProactor.sendto", "sys.addaudithook", "_socket", "multiprocessing.Process.start()",
                   "netguard_sandbox"):
        assert needle in text, needle


def test_readme_links_and_images_exist() -> None:
    """Chaque lien et image relatifs du README existent (l'image d'accueil manquait) / every relative link exists."""
    text = _text("README.md")
    targets = re.findall(r"!?\[[^\]]*\]\(([^)\s]+)\)", text)
    assert "docs/img/accueil.png" in targets
    missing = []
    for target in targets:
        if re.match(r"[a-z]+:", target) or target.startswith("#") or target.startswith("../../"):
            continue  # adresse web, ancre, page GitHub (Releases) / URL, anchor, GitHub page
        if not (ROOT / target.split("#", 1)[0]).exists():
            missing.append(target)
    assert not missing, missing
    assert (ROOT / "docs" / "img" / "accueil.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


# HON-14 : chaque libellé de l'interface cité par les textes existe / every UI label quoted by the docs exists.
FR_LABELS = ["J’ai déjà le fichier…", "Garder l’original, chiffré", "Nous écrire", "Confidentialité", "IA locale",
             "Connecter", "Tout effacer", "Mes documents", "Réglages", "Plus tard", "Claude Desktop", "Claude Code",
             "Effacer maintenant", "Annuler", "À reconnecter", "Reconnecter", "Choisir un document"]
EN_LABELS = ["I already have the file…", "Keep the original, encrypted", "Write to us", "Privacy", "Local AI",
             "Connect", "Erase everything", "Settings", "Erase now", "Cancel", "Needs reconnecting", "Reconnect",
             "Choose a document"]


def test_ui_labels_quoted_in_the_docs_exist_in_the_app() -> None:
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    assert not [label for label in FR_LABELS if f'"{label}"' not in fr]
    assert not [label for label in EN_LABELS if f'"{label}"' not in en]
    readme = _flat(_text("README.md"))
    for label in ("J’ai déjà le fichier…", "Garder l’original, chiffré", "Réglages › Confidentialité",
                  "Réglages › IA locale", "Aide › Nous écrire", "I already have the file…",
                  "Keep the original, encrypted", "Help > Write to us", "« Effacer maintenant »", "« Annuler »",
                  '"Erase now"', '"Cancel"', "« À reconnecter »", "« Reconnecter »", '"Needs reconnecting"',
                  '"Reconnect"'):
        assert _flat(label) in readme, label
    lisezmoi = _flat(_text("packaging/LISEZMOI.txt"))
    assert "« Choisir un document »" in lisezmoi and '"Choose a document"' in lisezmoi
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    assert "« Effacer maintenant »" in architecture and '"Erase now"' in architecture


def test_onboarding_does_not_offer_the_import_button_the_docs_no_longer_promise() -> None:
    """Le README ne promet plus « J’ai déjà le fichier… » au premier lancement : il envoie vers Réglages › IA locale.
    Ce test lit le premier lancement lui-même : s'il gagne l'import du modèle, le README doit suivre.
    The README no longer promises the import at first launch; this test reads the onboarding screen itself: if it
    gains the model import, update the README."""
    markers = ("haveFile", "importModel", 'pickFiles("model")')  # libellé, appel d'API, boîte de dialogue du modèle
    onboarding = ONBOARDING_UI.read_text(encoding="utf-8")
    offered = [m for m in markers if m in onboarding]
    assert not offered, f"Onboarding.tsx propose l'import ({offered}) : mettre à jour le README / update the README"
    settings = SETTINGS_UI.read_text(encoding="utf-8")
    assert all(m in settings for m in markers)  # là où le README envoie / where the README sends users
    assert 'haveFile: "J’ai déjà le fichier…"' in FR_UI.read_text(encoding="utf-8")
    assert 'haveFile: "I already have the file…"' in EN_UI.read_text(encoding="utf-8")
    readme = _flat(_text("README.md"))
    assert "depuis Réglages › IA locale, où « J'ai déjà le fichier… »" in readme
    assert "from Settings > Local AI, where \"I already have the file…\"" in readme


def test_local_llm_thread_setting_matches_the_runtime() -> None:
    text = _flat(_text("docs/LOCAL-LLM.md"))
    assert "cœurs performants sur un processeur hybride, sinon cœurs physiques ; 16 au plus" in text
    from gardien.llm import runtime

    assert runtime.MAX_THREADS == 16
    plan = runtime.make_plan("off", {"physical_cores": 16, "performance_cores": 8, "ram_total_mb": 32768})
    assert plan.threads == 8 and plan.threads_batch == 16


def test_annotator_is_named_as_an_ai_assistant() -> None:
    for name in ("README.md", "docs/GOUVERNANCE.md", "eval/README.md"):
        assert "l'assistant d'IA Claude" in _flat(_text(name)), name
    # Claude a écrit et annoté les textes : « qui » ne se rattache pas au responsable du projet / Claude wrote and
    # labelled the texts: "who" must not attach to the project owner.
    for name in ("README.md", "docs/GOUVERNANCE.md"):
        flat = _flat(_text(name))
        assert ("un seul annotateur, l'assistant d'IA Claude, qui a aussi écrit les textes, à la demande du "
                "responsable du projet") in flat, name
        assert ("a single annotator, the Claude AI assistant, which also wrote the texts, at the project owner's "
                "request") in flat, name
        for old in ("à la demande du responsable du projet, qui a aussi écrit", "at the project owner's request, who"):
            assert old not in flat, (name, old)
    assert "Un seul auteur a écrit et annoté le corpus : l'assistant d'IA Claude" in _flat(_text("eval/README.md"))


# --- L'invite livrée, telle que les textes la décrivent / the shipped prompt, as the texts describe it -------------

def _json_blocks(text: str) -> list:
    return [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", text, re.S)]


def _table_row(text: str, first_cell: str) -> str:
    rows = [line for line in text.splitlines() if line.strip().startswith(f"| {first_cell} |")]
    assert len(rows) == 1, first_cell
    return rows[0]


def test_governance_describes_the_shipped_prompt_exactly() -> None:
    """GOUVERNANCE § 5 suit `risk.py` : version, schéma, noms en clair, rôle, sept règles, neuf exemples et leurs
    réponses, ordre de génération, méthode de réglage. GOUVERNANCE § 5 follows risk.py exactly."""
    from gardien import risk

    gov = _text("docs/GOUVERNANCE.md")
    flat = _flat(gov)
    assert f"invite / prompt `{risk.PROMPT_VERSION}`" in gov
    assert risk.SCHEMA in _json_blocks(gov), "schéma publié ≠ schéma livré / published schema ≠ shipped schema"
    for code, label in risk.MODEL_LABELS.items():
        assert f"| `{code}` | {label} |" in gov, code
    role = risk.DEVELOPER.split("\n\n", 1)[0]
    assert _flat(role) in flat
    rules = re.findall(r"^\d\. (.+)$", risk.DEVELOPER, re.M)
    assert len(rules) == 7
    for number, rule in enumerate(rules, 1):
        assert _flat(f"({number}) « {rule} »") in flat, number
    assert len(risk.EXAMPLES) == 9
    for passage, answer in risk.EXAMPLES:
        row = _table_row(gov, passage)
        items = json.loads(answer)["signalements"]
        if not items:
            assert "aucun / none" in row, passage
        for item in items:
            assert f"{item['categorie']} : « {item['extrait']} »" in row, passage
    assert risk.ANSWER_ORDER == ("extrait", "raison", "categorie")
    assert "l'extrait, puis la raison, puis la catégorie" in flat and "excerpt → reason → category" in flat
    assert "category_code()" in gov and "MODEL_LABELS" in gov
    for needle in ("eval/mise_au_point.jsonl", "96 passages fictifs", "jamais sur le corpus d'évaluation",
                   "Scores mesurés", "Measured scores", "chiffres de réglage", "benchmarks/"):
        assert needle in flat, needle


def test_spec_local_llm_and_changelog_name_the_shipped_prompt() -> None:
    from gardien import risk

    spec = _text("docs/SPEC.md")
    assert f'PROMPT_VERSION = "{risk.PROMPT_VERSION}"' in spec
    assert risk.SCHEMA in _json_blocks(spec)
    llm = _flat(_text("docs/LOCAL-LLM.md"))
    assert f"`{risk.PROMPT_VERSION}`" in llm and "neuf exemples" in llm and "extrait, raison, catégorie" in llm
    assert "nine fictitious examples" in llm and "excerpt, reason, category" in llm
    changelog = _flat(_text("CHANGELOG.md"))
    assert f"invite `{risk.PROMPT_VERSION}`" in changelog and f"prompt `{risk.PROMPT_VERSION}`" in changelog
    assert "eval/mise_au_point.jsonl" in changelog


def test_level_names_are_the_ones_the_app_shows() -> None:
    """Le niveau faible s'appelle « Risque faible » partout (UX-5) / the low level is "Low risk" everywhere."""
    from gardien import taxonomy

    gov = _flat(_text("docs/GOUVERNANCE.md"))
    for level in ("faible", "moyen", "eleve"):
        assert f"« {taxonomy.LEVEL_LABELS[level]['fr']} »" in gov and f'"{taxonomy.LEVEL_LABELS[level]["en"]}"' in gov
    for name in [*DOCS, "docs/SPEC.md"]:
        text = _flat(_text(name))
        assert "« À vérifier »" not in text and '"To check"' not in text, name


# --- Comportements de cette version / behaviour of this release ------------------------------------------------

def test_decisions_that_only_grow_are_documented() -> None:
    """C2b : une décision « mask_excerpts » ne fait que grandir ; le registre le note / only grows, journalled."""
    spec = _spec()
    for needle in ("decision_extended: boolean", "decision_extended {section, level_before, level, added}",
                   "decision_reopened {section, decision: \"keep\", level_before, level}", "only grows",
                   "nothing is removed", "never \"pending\", which would unmask the cue"):
        assert needle in spec, needle
    gov = _flat(_text("docs/GOUVERNANCE.md"))
    assert "« Masquer l'extrait » ne fait que grandir" in gov and "decision_extended" in gov


def test_decisions_taken_during_an_analysis_and_their_residual_window_are_documented() -> None:
    """D17 / K1 : une décision prise pendant l'analyse, aussi par l'autre processus, est étendue aux passages déjà
    reçus dans les `DECISION_WATCH_S` ; la fraction de seconde qui reste est dite, dans GOUVERNANCE avec les risques
    résiduels. K1: a decision taken during the run is extended within DECISION_WATCH_S; the bounded residual window is
    stated, in GOUVERNANCE among the residual risks."""
    from gardien import pipeline

    assert pipeline.DECISION_WATCH_S == 0.5
    spec = _spec()
    for needle in ("K1: a mask_excerpts decision taken during the run, including by the other process",
                   "is extended the same way to the passages already received",
                   "re-reads the stored decisions at least every DECISION_WATCH_S = 0.5 s",
                   "can still show the model's excerpt in clear (0.3 s measured)"):
        assert needle in spec, needle
    gov = _text("docs/GOUVERNANCE.md")
    flat = _flat(gov)
    for needle in ("Une décision prise pendant l'analyse, y compris dans l'autre processus (la fenêtre ou le serveur "
                   "MCP), est étendue de même aux passages déjà lus, au plus une demi-seconde après "
                   "(`DECISION_WATCH_S`)",
                   "a decision taken during the analysis, including in the other process (the window or the MCP "
                   "server), is extended the same way to the passages already read, at most half a second later"):
        assert needle in flat, needle
    threats = gov[gov.index("## 11."):gov.index("## 12.")]
    row = _table_row(threats, "**Export pendant une analyse**, juste après une décision « Masquer l'extrait » / "
                              "**export during an analysis**, right after a \"Mask the excerpt\" decision")
    residual = _flat(row.split(" | ")[-1])
    assert "Une fraction de seconde reste (0,3 s mesurée)" in residual and "0.3 s measured" in residual
    assert "peut encore montrer en clair un extrait que le modèle vient de citer" in residual


def test_retention_of_kept_originals_is_documented_with_its_confirmation() -> None:
    """C6 : la conservation vaut pour les originaux déjà gardés, après confirmation / applies to kept originals."""
    readme = _flat(_text("README.md"))
    assert "Ces deux réglages valent aussi pour les originaux déjà gardés" in readme
    assert "Both settings also apply to originals already kept" in readme
    spec = _spec()
    for needle in ("GET /api/originals/impact", "{kept: number, erased_now: number}",
                   "Library.original_impact(retention_days if keep_original else 0)",
                   "def original_impact(self, retention_days: int, now: datetime | None = None) -> dict",
                   "the retention is applied at once to originals already kept"):
        assert needle in spec, needle
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    assert "GET /api/originals/impact" in architecture and "art. 5.1 e" in architecture


def test_network_drive_message_is_the_one_the_app_shows() -> None:
    """C9 : les textes citent le message exact de l'application et disent quoi faire / exact message, what to do."""
    from gardien import winutil

    for name in ("README.md", "docs/SPEC.md"):
        text = _flat(_text(name))
        assert _flat(winutil.NETWORK_PATH_FR) in text and _flat(winutil.NETWORK_PATH_EN) in text, name
    spec = _spec()
    for message in (winutil.NETWORK_MODEL_FR, winutil.NETWORK_MODEL_EN, winutil.NETWORK_FOLDER_FR,
                    winutil.NETWORK_FOLDER_EN):
        assert _flat(message) in spec, message
    readme = _flat(_text("README.md"))
    assert "Glisser le même fichier dans la fenêtre fonctionne" in readme and "Dragging the same file" in readme
    assert "lecteur mappé comme `H:`" in readme and "dossier de profil local" in readme
    assert "glissez-le dans la fenêtre" in _flat(_text("packaging/LISEZMOI.txt"))


def test_data_folder_rights_are_the_ones_the_code_sets() -> None:
    from gardien import config

    assert config.private_sddl("<SID>") == "D:P(A;OICI;FA;;;<SID>)(A;OICI;FA;;;SY)"
    assert "D:P(A;OICI;FA;;;<current user SID>)(A;OICI;FA;;;SY)" in _spec()
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    assert "D:P(A;OICI;FA;;;<SID de l'utilisateur>)(A;OICI;FA;;;SY)" in architecture
    for name in ("README.md", "packaging/LISEZMOI.txt"):
        assert "FAT ou exFAT" in _flat(_text(name)), name


def test_storage_warning_is_said_to_be_shown_in_settings_privacy() -> None:
    """C11 : l'avertissement Status.storage est affiché en haut de Réglages › Confidentialité, et journalisé ; plus
    aucun texte ne dit le contraire. C11: the storage warning is shown in Settings › Privacy and logged."""
    spec, architecture = _spec(), _flat(_text("docs/ARCHITECTURE.md"))
    readme, lisezmoi = _flat(_text("README.md")), _flat(_text("packaging/LISEZMOI.txt"))
    for old in ("the UI does not show it yet", "l'interface ne l'affiche pas encore", "not shown in the UI yet",
                "l'application le note dans son journal technique.", "the app notes it in its technical log."):
        assert not [name for name, text in (("SPEC", spec), ("ARCHITECTURE", architecture), ("README", readme))
                    if old in text], old
    assert ("the UI shows it (the server's `fr` or `en` text, in the UI language) as a warning notice at the top of "
            "Réglages › Confidentialité / Settings › Privacy (C11); it is also logged") in spec
    assert "l'interface affiche cet avertissement en haut de Réglages › Confidentialité" in architecture
    assert "shows that warning at the top of Settings > Privacy" in architecture
    assert ("l'application l'affiche en haut de Réglages › Confidentialité et le note dans son journal technique"
            in readme)
    assert "the app shows it at the top of Settings > Privacy and notes it in its technical log" in readme
    assert "Réglages, Confidentialité le signale" in lisezmoi and "Settings, Privacy says so" in lisezmoi
    assert "en haut de Réglages › Confidentialité et dans son journal" in _flat(_text("SECURITY.md"))


def _typo(text: str) -> str:
    """Texte d'un document mis à la typographie des messages livrés : espaces réduites, puis U+202F avant : ; ! ? et
    dans « » ; les apostrophes restent telles quelles. Les textes publics n'ont, par convention, que des espaces
    ordinaires : seul leur côté est normalisé, le message livré est comparé tel quel (sa typographie est vérifiée par
    les tests de la plateforme, jamais masquée ici).
    A doc's text in the shipped messages' typography: whitespace collapsed, then U+202F before : ; ! ? and inside « »;
    apostrophes untouched. By convention the public texts only use ordinary spaces: only their side is normalised, the
    shipped message is compared as it is (the platform tests check its typography; nothing masks it here)."""
    text = re.sub(r"\s+", " ", text)
    for mark in (":", ";", "!", "?", "»"):
        text = text.replace(f" {mark}", f"{NNBSP}{mark}")
    return text.replace("« ", f"«{NNBSP}")


def _spec_typo() -> str:
    """SPEC, suites de commentaires des blocs de code réunies, à la typographie des messages / SPEC, code-comment
    continuations joined, in the messages' typography."""
    return _typo(re.sub(r"\n[ \t]*#(?!#) ?", " ", _text("docs/SPEC.md")))


def test_docs_side_typography_only_adds_narrow_spaces() -> None:
    assert _typo("« donnees », ici :\n  oui ; non ?") == f"«{NNBSP}donnees{NNBSP}», ici{NNBSP}: oui{NNBSP}; non{NNBSP}?"
    english = "Spreadsheet: cell by cell; the \"Original\" view"
    assert _typo(english) == english  # l'anglais n'est pas touché / English untouched
    assert _typo("l’application") == "l’application"  # apostrophe gardée / apostrophe kept


def test_portable_edition_texts_follow_c12() -> None:
    """C12 : en mode portable, le modèle est dans `models` à côté de GardienRGPD.exe, hors de `donnees`, si bien qu'une
    copie de l'application l'emporte ; un autre compte reçoit le message `data_dir_denied`, cité mot pour mot. C12:
    model next to the exe, outside `donnees`, so a copy of the app takes it along; another account gets the
    data_dir_denied message, quoted word for word."""
    from gardien import config

    # Les textes citent les vrais messages de l'application (D19) : aucune copie retapée ici / the texts quote the
    # app's real messages; no retyped copy here.
    shipped = (config.DATA_DIR_DENIED_PORTABLE["fr"], config.DATA_DIR_DENIED_PORTABLE["en"],
               config.DATA_DIR_DENIED["fr"], config.DATA_DIR_DENIED["en"])
    assert config.DATA_DIR_DENIED_CODE == "data_dir_denied"
    spec_typo = _spec_typo()
    for message in shipped:
        assert message in spec_typo, message
    spec = _spec()
    for needle in ("C12 data_dir_denied", "exits with code 2", "never a traceback", "def models_dir() -> Path",
                   "def check_data_dir_access() -> None", "def portable_data() -> bool",
                   "<exe dir>\\models instead (C12), next to GardienRGPD.exe and outside the protected data folder, "
                   "so a copy of the application made by another Windows account takes the model along (no second "
                   "download)",
                   "That does not let another account use the key in place: on an NTFS key it is stopped at start "
                   "(data_dir_denied)",
                   "on FAT/exFAT (no ACLs, the no_acl warning) the application starts, but the documents saved under "
                   "another account cannot be decrypted",
                   "With GARDIEN_HOME: GARDIEN_HOME\\models", "a model already in donnees\\models is still found"):
        assert _flat(needle) in spec, needle
    for name in ("README.md", "docs/ARCHITECTURE.md", "packaging/LISEZMOI.txt", "packaging/portable.txt"):
        text = _typo(_text(name))
        assert shipped[0] in text and shipped[1] in text, name
        assert "accès refusé" not in text and "access denied" not in text, name  # plus de refus muet / no bare denial
    readme = _flat(_text("README.md"))
    assert "Le modèle est rangé dans le dossier `models` à côté de `GardienRGPD.exe`" in readme
    assert ("hors du dossier `donnees` : une copie de l'application faite par un autre compte Windows emporte le "
            "modèle, sans second téléchargement") in readme
    assert ("outside the `donnees` folder: a copy of the application made by another Windows account takes the model "
            "along, with no second download") in readme
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    assert "dans le dossier `models` à côté de `GardienRGPD.exe`" in architecture and "data_dir_denied" in architecture
    assert "Il est rangé hors du dossier « donnees »" in _flat(_text("packaging/LISEZMOI.txt"))
    llm = _flat(_text("docs/LOCAL-LLM.md"))
    assert "En mode portable, c'est aussi là que le modèle se télécharge ou s'importe" in llm


def test_portable_texts_say_how_another_account_keeps_the_model() -> None:
    """D14 a, D22 : un autre compte, arrêté au démarrage sur NTFS, copie l'application sans `donnees`, et `models`
    vient avec la copie, sans second téléchargement. Another account, stopped at start on NTFS, copies the app without
    `donnees`; `models` comes along."""
    needles = {
        "README.md": ("Cet autre compte copie alors l'application sans le dossier `donnees` : le dossier `models` "
                      "vient avec la copie, et le modèle ne se télécharge pas une deuxième fois",
                      "That other account then copies the application without the `donnees` folder: the `models` "
                      "folder comes along with the copy, so the model is not downloaded a second time"),
        "packaging/LISEZMOI.txt": ("Il est rangé hors du dossier « donnees » : un autre compte Windows qui copie "
                                   "l'application sans ce dossier (voir « À savoir ») emporte le modèle avec la copie, "
                                   "sans second téléchargement",
                                   "It is stored outside the \"donnees\" folder: another Windows account that copies "
                                   "the application without that folder (see \"Good to know\") takes the model along "
                                   "with the copy, with no second download"),
        "CHANGELOG.md": ("il copie l'application sans `donnees`, et `models` vient avec la copie, sans second "
                         "téléchargement",
                         "it copies the application without `donnees`, and `models` comes along with the copy, with no "
                         "second download"),
        "docs/ARCHITECTURE.md": ("il copie alors l'application sans le dossier `donnees`, et le dossier `models` vient "
                                 "avec la copie : pas de second téléchargement",
                                 "then copies the application without the `donnees` folder, and the `models` folder "
                                 "comes along with the copy, with no second download",
                                 "un modèle posé dans `models` à côté de l'exécutable reste trouvé, par exemple après "
                                 "la suppression de `portable.txt`, et rien n'est téléchargé de nouveau"),
        "docs/LOCAL-LLM.md": ("sur une clé NTFS, arrêté au démarrage, il copie l'application sans le dossier "
                              "`donnees`, et le dossier `models` vient avec la copie, sans second téléchargement",
                              "on an NTFS key it is stopped at start, then copies the application without the "
                              "`donnees` folder, and the `models` folder comes along with the copy, with no second "
                              "download",
                              "après la suppression de `portable.txt`, rien n'est retéléchargé"),
    }
    for name, texts in needles.items():
        flat = _flat(_text(name))
        assert not [t for t in texts if _flat(t) not in flat], name


def test_portable_notice_tells_what_portable_mode_really_does(tmp_path: Path, monkeypatch) -> None:
    """D14 b : la notice de l'édition hors ligne (packaging/portable.txt) dit où vont le modèle, les données, ce que
    voit un autre compte et comment repartir de zéro, et ce qui reste après la suppression du fichier ; plus de
    « fonctionne partout » ni de « modèle téléchargé une fois ». Les faits sont ceux du code (config).
    The offline edition's own notice tells where the model and data go, what another account sees and how to start
    afresh, and what stays once the file is deleted; the facts are the code's."""
    from gardien import config

    raw = _text("packaging/portable.txt")
    flat = _flat(raw)
    for needle in ("le modèle d'IA est lu dans le dossier « models », à côté de GardienRGPD.exe ; un modèle téléchargé "
                   "ou importé y est rangé aussi",
                   "the AI model is read from the \"models\" folder next to GardienRGPD.exe; a downloaded or imported "
                   "model is stored there too",
                   "Sur une clé NTFS, le dossier « donnees » est réservé au compte Windows qui l'a créé. Un autre "
                   "compte voit ce message au démarrage",
                   "On an NTFS key, the \"donnees\" folder is reserved to the Windows account that created it. "
                   "Another account sees this message at start",
                   "Pour repartir de zéro, copiez l'application sans le dossier « donnees » : le dossier « models » "
                   "vient avec la copie, sans second téléchargement",
                   "To start afresh, copy the application without the \"donnees\" folder: the \"models\" folder comes "
                   "along with the copy, with no second download",
                   "Sur une clé FAT ou exFAT, le dossier n'a pas de droits d'accès",
                   "On a FAT or exFAT key, the folder has no access rights",
                   "le modèle du dossier « models » reste utilisé, sans nouveau téléchargement",
                   "the model in the \"models\" folder is still used, with no new download"):
        assert needle in flat, needle
    for old in ("fonctionne partout", "works anywhere", "téléchargé une fois", "downloaded once"):
        assert old not in flat, old
    text = _typo(raw)
    assert config.DATA_DIR_DENIED_PORTABLE["fr"] in text and config.DATA_DIR_DENIED_PORTABLE["en"] in text
    # Les faits du code / the code's facts: portable, `models` next to the exe is the download target; without
    # portable.txt it is still searched.
    monkeypatch.delenv("GARDIEN_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    exe = tmp_path / "cle"
    exe.mkdir()
    monkeypatch.setattr(config, "exe_dir", lambda: exe)
    assert config.models_target() == tmp_path / "local" / config.APP_DIR_NAME / "models"
    assert exe / "models" in config.model_search_dirs()
    (exe / "portable.txt").write_text("portable", encoding="utf-8")
    assert config.portable_data() and config.models_target() == exe / "models"


def _load_build_helpers():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_helpers_docs", ROOT / "tools" / "build_helpers.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["packaging/LISEZMOI.txt", "packaging/portable.txt"])
def test_packaging_texts_keep_their_conventions(name: str) -> None:
    """Gabarits du paquet : UTF-8 sans BOM, fins de ligne LF (la construction écrit CRLF et le BOM), 72 colonnes au
    plus, espaces ordinaires (la construction pose les insécables : tools/build_helpers.py french_spaces), aucune ligne
    qui commence par : ; ! ? » ni ne finit par « une fois rendue, apostrophe ’ en français.
    Package templates: UTF-8 without BOM, LF, at most 72 columns, ordinary spaces (the build adds the no-break ones),
    no rendered line starting with : ; ! ? » or ending with «, typographic apostrophe in French."""
    raw = (ROOT / name).read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and raw.endswith(b"\n")
    text = raw.decode("utf-8")
    assert "\t" not in text and chr(0xA0) not in text and NNBSP not in text
    lines = text.split("\n")
    assert not [n for n, line in enumerate(lines, 1) if len(line) > 72]
    assert not [n for n, line in enumerate(lines, 1) if line != line.rstrip()]
    rendered = _load_build_helpers().french_spaces(text)
    breaks = [n for n, line in enumerate(rendered.split("\n"), 1)
              if line.strip()[:1] in (":", ";", "!", "?", "»") or line.rstrip().endswith("«")]
    assert not breaks
    french = text[:text.index("ENGLISH")] if "ENGLISH" in text else text[:text.index("GDPR Guardian Local")]
    assert "'" not in french


def test_what_stays_encrypted_without_folder_rights_is_said_exactly() -> None:
    """D13 : sur FAT ou exFAT, le contenu et le titre des documents et les listes de mots (`words.bin`) restent
    chiffrés, pas les réglages (`settings.json`) ni le registre, qui ne contient aucun texte ; les textes le disent
    comme l'avertissement de l'application (config.NO_ACL_WARNING). On FAT/exFAT, document contents and titles and
    the word lists stay encrypted, not the settings or the journal; the texts say so like the app's warning."""
    from gardien import config, settings

    assert settings.WORDS_FILE == "words.bin" and set(settings.WORD_KEYS) == {"always_mask", "never_mask"}
    warning_fr, warning_en = _flat(config.NO_ACL_WARNING["fr"]), _flat(config.NO_ACL_WARNING["en"])
    assert "Le contenu et le titre des documents, ainsi que vos listes de mots toujours ou jamais masqués" in warning_fr
    assert "Document contents and titles, and your lists of words always or never masked" in warning_en
    readme = _flat(_text("README.md"))
    assert ("où le contenu et le titre des documents ainsi que vos listes de mots toujours ou jamais masqués restent "
            "chiffrés, mais pas les réglages ni le registre des actions (qui ne contient aucun texte des documents)"
            in readme)
    assert ("where document contents and titles, and your lists of words always or never masked, stay encrypted, but "
            "not the settings or the action journal (which holds no document text)" in readme)
    architecture = _text("docs/ARCHITECTURE.md")
    flat = _flat(architecture)
    assert ("ainsi que vos listes de mots toujours ou jamais masqués (`words.bin`) restent chiffrés pour la session "
            "Windows, mais pas les réglages (`settings.json`) ni le registre des actions" in flat)
    assert "and the always-mask and never-mask word lists (`words.bin`) stay encrypted for the Windows session" in flat
    assert "DPAPI" in _table_row(architecture, "`words.bin`")
    assert "en clair" in _table_row(architecture, "`settings.json`")
    lisezmoi = _flat(_text("packaging/LISEZMOI.txt"))
    assert ("le contenu et le titre des documents, ainsi que vos listes de mots toujours ou jamais masqués, y restent "
            "chiffrés, mais pas les réglages ni le registre des actions (qui ne contient aucun texte des documents)"
            in lisezmoi)
    assert ("document contents and titles, and your lists of words always or never masked, stay encrypted there, but "
            "not the settings or the action journal (which holds no document text)" in lisezmoi)
    for name in ("README.md", "docs/ARCHITECTURE.md", "packaging/LISEZMOI.txt", "SECURITY.md", "docs/SPEC.md"):
        text = _flat(_text(name))
        for old in ("seul le contenu des documents", "only document contents", "Le contenu des documents reste chiffré",
                    "document contents stay encrypted for the Windows session, settings and register do not"):
            assert old not in text, (name, old)


def test_neutral_titles_for_claude_are_documented() -> None:
    """C10 : les titres de `list_documents`, des pages et des évaluations suivent la règle du rapport ; plus aucun
    texte ne dit que `list_documents` rend les titres gardés. C10: neutral titles everywhere, documented."""
    spec = _spec()
    gov = _flat(_text("docs/GOUVERNANCE.md"))
    for old in ("still returns the stored titles", "not yet neutralised", "rend encore les titres",
                "still returns stored titles"):
        assert old not in spec and old not in gov, old
    for needle in ("def public_title(self, doc_id: str, lang: str = \"en\") -> str",
                   "def public_titles(self, doc_ids, lang: str = \"en\") -> dict[str, str]",
                   "becomes the neutral title \"document\"", "up to 100 documents",
                   "Titles in `list_documents`, pages and assessments follow the same rule (C10)",
                   "`title` from `Pipeline.public_titles` (C10)", "unknown documents are left out",
                   "matches these public titles, never the stored ones"):
        assert _flat(needle) in spec, needle
    assert "les titres rendus à Claude (pages, évaluations, `list_documents`) suivent la même règle" in gov
    assert "titles (pages, assessments, `list_documents`): a title that repeats text masked" in gov
    readme = _flat(_text("README.md"))
    assert "un titre qui répète un texte masqué dans la version finale devient « document »" in readme


def test_import_errors_per_file_are_documented() -> None:
    """C13 : l'import de plusieurs fichiers, tous refusés, rend la liste des refus / per-file import errors."""
    spec = _spec()
    assert ("`ApiError` / `error_body` take an optional `errors` list, added to that object only by the import route "
            "(C13, below)") in spec
    assert ("when several files or paths were sent and none was added (C13): the first error's status and code, body "
            "`{\"error\": {\"code\", \"fr\", \"en\", \"errors\": [{index, code, fr, en}, …]}}` with one entry per "
            "refused file") in spec


def test_spec_states_this_rounds_contracts() -> None:
    """D16 : la SPEC décrit l'entrée de reprise, les listes de mots chiffrées (words.bin), `models.dir` (C16), les
    entrées `analyze_done` (C17), les refus par chemin (C18) et le titre de secours rendu à Claude (C19).
    The spec states the recovery entry, the encrypted word lists, models.dir, the analyze_done shapes, per-path
    refusals and the title fallback."""
    from gardien import settings
    from gardien.server import app

    assert settings.WORDS_FILE == "words.bin" and app.MAX_PATHS == 100
    spec = _spec()
    assert "{state: \"partial\", interrupted: true}" not in spec  # l'issue enregistrée, pas toujours / not always
    for needle in (
            # (a) reprise / recovery
            "`{state, interrupted: true}` on recovery of a dead process's run, `state` being the stored outcome (done, "
            "partial or error)",
            # (b) réglages / settings
            "data_dir()/settings.json (plain) and data_dir()/words.bin (DPAPI-encrypted like the library), which keeps "
            "always_mask and never_mask",
            "An older plain settings.json holding them is migrated on first read",
            "→ deny_list; in words.bin", "→ allow_list; in words.bin",
            # (c, d) état / status, C16
            "\"owned\": bool (this process started the server, else it reuses another's)",
            "\"self_test\": dict|None", "\"error_message\": {fr, en}|None",
            "C16: \"dir\" is the folder where a download or an import goes (the manager's target folder if one is set, "
            "else config.models_target(): the models_dir() folder, read without creating it); /api/status serves it "
            "as models.dir",
            "a hint to copy the .gguf into `Status.models.dir` (C16)",
            # (e) C17
            "plus `code: \"rerun_failed\"` exactly when that run is a C8 rerun_failed (every passage attempted in it "
            "failed while an older valid result is kept for each of them), whatever the final state, and no `code` "
            "otherwise (C17)",
            "`{state, code, kept}` when the whole job failed (`Pipeline._analysis_failed`; `kept` = how many of the "
            "document's passages have a valid stored result, an int ≥ 0)",
            "« Analyse en échec (résultats déjà obtenus gardés) » / \"Analysis failed (results already obtained "
            "kept)\" (`analyze_failed_kept`) for another failure code with `kept` > 0",
            "`kept` itself is never shown as a raw key",
            # (f) C18
            "With {paths} (C18), each path's own check (network, relative or invalid path) runs inside that path's "
            "job: a refused path is one entry of `errors` and does not stop the valid paths, which are imported; the "
            "request-level checks (`paths` not a list, empty, more than 100) still refuse the whole request",
            # C19
            "When no running pipeline is found for the document (`mcp_server._disclosed_title`) and it has a final "
            "version, the title is `report.neutral_title(\"en\")`, \"document\" (C19)"):
        assert _flat(needle) in spec, needle


def test_docs_quote_the_messages_changed_this_round() -> None:
    """D20 : l'avertissement des tableurs (C15) est cité tel que le moteur l'écrit ; plus aucun texte ne cite l'ancien
    (« anonymisé cellule par cellule ») ni l'ancienne aide du navigateur ; les intitulés du registre (C17) cités
    existent dans l'interface. The spreadsheet warning is quoted as the engine writes it; no text quotes the old one
    or the old browser hint; the journal labels quoted exist in the UI."""
    from gardien import engine

    french, english = engine.TABULAR_WARNING.split(" / ", 1)
    spec = _spec_typo()
    assert french in spec and english in spec
    for name in [*DOCS, "docs/SPEC.md", "packaging/portable.txt"]:
        text = _flat(_text(name))
        for old in ("anonymisé cellule par cellule", "anonymised cell by cell", "Tableur : anonymisé",
                    "dossier « models » de vos données", "\"models\" folder of your data"):
            assert old not in text, (name, old)
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    spec_flat = _spec()
    for key, label_fr, label_en in (
            ("analyze_failed_kept", "Analyse en échec (résultats déjà obtenus gardés)",
             "Analysis failed (results already obtained kept)"),
            ("analyze_rerun_failed", "Nouvelle analyse sans résultat (résultats précédents gardés)",
             "New analysis without result (previous results kept)"),
            ("analyze_error", "Analyse en échec", "Analysis failed")):
        assert f'{key}: "{label_fr}"' in fr and f'{key}: "{label_en}"' in en, key
        assert f"« {label_fr} »" in spec_flat, key


def test_spec_states_the_release_behaviour_and_real_signatures() -> None:
    """D7 : la SPEC ne prétend plus à un miroir complet des types, ne raconte plus l'histoire d'avant la version, et
    donne la vraie signature de `Pipeline.shutdown`. No full-mirror claim, no pre-release history, real signature."""
    import inspect

    from gardien.pipeline import Pipeline

    spec = _spec()
    for old in ("TypeScript names mirrored", "refused since this release", "before only UNC paths were",
                "def shutdown(self) -> None"):
        assert old not in spec, old
    assert ("of the `Status` fields the server serves, nested ones included, it does not declare `dev`, `app.name_en`"
            in spec)
    assert "`Evaluation` is `EvaluationSummary` there" in spec
    timeout = inspect.signature(Pipeline.shutdown).parameters["timeout"]
    assert f"def shutdown(self, timeout: float = {timeout.default}) -> None" in spec
    assert "each wait (running imports, the analysis worker, the maintenance loop) is bounded by `timeout`" in spec


def test_governance_grammar_principle_names_the_plain_categories() -> None:
    """D1 : le principe 3 dit ce que le schéma énumère vraiment (les 15 noms en clair, pas les codes) / principle 3
    says what the schema really enumerates."""
    from gardien import risk

    gov = _flat(_text("docs/GOUVERNANCE.md"))
    assert "codes énumérés" not in gov and "enumerated codes" not in gov
    assert "catégories énumérées (les 15 noms en clair, le modèle ne voit jamais les codes)" in gov
    assert "enumerated categories (the 15 plain names; the model never sees the codes)" in gov
    items = risk.SCHEMA["properties"]["signalements"]
    enum = items["items"]["properties"]["categorie"]["enum"]
    assert enum == list(risk.MODEL_LABELS.values()) and len(enum) == 15 and not set(enum) & set(risk.MODEL_LABELS)
    assert items["maxItems"] == 4 and "au plus 4 signalements" in gov and "at most 4 flags" in gov
    assert items["items"]["properties"]["extrait"]["maxLength"] == 200 and "extrait de 200 caractères au plus" in gov
    assert items["items"]["properties"]["raison"]["maxLength"] == 160 and "raison de 160 au plus" in gov
    assert "La colonne « Référence / reference » du tableau du § 4" in gov


def _github_slug(heading: str) -> str:
    """Ancre d'un titre telle que GitHub la calcule / a heading's anchor as GitHub computes it."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def test_local_and_offline_heading_and_its_links() -> None:
    """C14 : « 100 % local » devient « Local et hors ligne / Local and offline » ; chaque renvoi suit et chaque ancre
    vers le README existe. The heading is renamed; every quotation follows and every README anchor exists."""
    readme = _text("README.md")
    headings = re.findall(r"^#{1,6} (.+)$", readme, re.M)
    assert "Local et hors ligne / Local and offline" in headings
    slugs = {_github_slug(h) for h in headings}
    assert _github_slug("Local et hors ligne / Local and offline") == "local-et-hors-ligne--local-and-offline"
    for name in [*DOCS, "docs/SPEC.md"]:
        text = _text(name)
        assert "100 % local" not in _flat(text) and "#100--local" not in text, name
        anchors = re.findall(r"README\.md#([^)\s]+)\)", text) if name != "README.md" else \
            re.findall(r"\]\(#([^)\s]+)\)", text)
        assert not [a for a in anchors if a not in slugs], (name, anchors)
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    assert "(README, « Local et hors ligne »)" in architecture
    link = "[README](../README.md#local-et-hors-ligne--local-and-offline), section « Local et hors ligne"
    assert link in architecture


def test_contributing_writes_the_narrow_space_visibly() -> None:
    """D8 : la forme Python de U+202F s'écrit en échappement visible, jamais en caractère invisible / the Python form
    of U+202F is the visible escape, never the invisible character."""
    text = _text("CONTRIBUTING.md")
    assert '`"\\u202f"`' in text and NNBSP not in text


def test_changelog_lists_this_rounds_user_visible_changes() -> None:
    """D11 : le CHANGELOG 1.0.0 dit les changements visibles de C10 à C14, en français et en anglais / the 1.0.0
    changelog tells the user-visible changes of C10 to C14, in French and English."""
    changelog = _flat(_text("CHANGELOG.md"))
    for needle in ("le modèle est rangé dans `models`, à côté de `GardienRGPD.exe`", "`data_dir_denied`",
                   "the model is stored in `models`, next to `GardienRGPD.exe`",
                   "devient « document », dans `list_documents`", "becomes \"document\", in `list_documents`",
                   "Réglages › Confidentialité l'affiche", "shown in Settings > Privacy",
                   "donne la raison de chaque refus", "gives each refusal's reason",
                   "« Analyse en échec »", "\"Analysis failed\"", "« Exporter la version finale »",
                   "\"Export the final version\""):
        assert needle in changelog, needle


def test_changelog_lists_round_four_changes() -> None:
    """D18 : le CHANGELOG 1.0.0 dit, en français et en anglais, « Reconnecter » pour toute configuration périmée, la
    phrase de l'accueil, l'avertissement des tableurs (C15), les intitulés des analyses en échec (C17), les refus par
    chemin (C18) et le dossier des modèles dans le navigateur (C16) ; les intitulés cités existent dans l'interface.
    The 1.0.0 changelog tells this round's visible changes in both languages; quoted labels exist in the UI."""
    changelog = _flat(_text("CHANGELOG.md"))
    for needle in ("Réglages › Claude propose « Reconnecter » dès qu'une configuration de Claude Desktop est périmée",
                   "Settings > Claude offers \"Reconnect\" whenever a Claude Desktop configuration is stale",
                   f"« {_flat(HOME_LEAD_FR)} »", f"\"{HOME_LEAD_EN}\"",
                   "L'avertissement des tableurs dit « identifiants masqués cellule par cellule »",
                   "The spreadsheet warning says \"identifiers masked cell by cell\"",
                   "« Analyse en échec (résultats déjà obtenus gardés) »",
                   "\"Analysis failed (results already obtained kept)\"",
                   "un ajout de plusieurs fichiers donne la raison de chaque refus, et un chemin refusé (sur un "
                   "lecteur réseau, par exemple) n'empêche pas d'ajouter les autres",
                   "importing several files gives each refusal's reason, and a refused path (on a network drive, for "
                   "example) does not stop the others from being added",
                   "Dans un navigateur ordinaire, « J'ai déjà le fichier… » indique le dossier où copier le modèle",
                   "In a plain browser, \"I already have the file…\" names the folder to copy the model into"):
        assert needle in changelog, needle
    assert "tous refusés donne la raison" not in changelog and "all refused gives" not in changelog
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    assert '"Reconnecter"' in fr and '"Reconnect"' in en
    assert "Analyse en échec (résultats déjà obtenus gardés)" in fr
    assert "Analysis failed (results already obtained kept)" in en


SPEC_OLD_WORDING = ["Irreversible, explainable", "already-anonymised text", "without ever reading the original",
                    "No network, provably", "anonymise them", "Every process calls `netguard.install()` first** (GUI, "
                    "MCP, CLI). Only", "gardien_session=<random>", "Exporter une version sûre",
                    "Rien ne quitte cet ordinateur\" with"]


def test_spec_follows_the_release_wording_and_contract() -> None:
    """La SPEC (contrat) suit W1, W2, W3 et les contrats de cette version / the spec follows the wording and
    contracts of this release."""
    spec = _spec()
    assert not [w for w in SPEC_OLD_WORDING if _flat(w) in spec]
    for needle in ("Pseudonymisation, no correspondence table in the output", "reads **only the protected version**",
                   "Claude is asked not to read the original; the protected version goes to Anthropic (W1)",
                   "a network guard (`gardien.netguard`), installed in every Python process of the application, "
                   "including those that convert documents, refuses outbound connections and name lookups",
                   "Native code is not covered", "before `multiprocessing.freeze_support()`",
                   "`multiprocessing` children get it through the `Process.start` wrapper",
                   "cookie `gardien_session_<port>=<random>`", "403 `peer_refused`", "400 `network_path`",
                   "{section_ids?: string[], all?: boolean} — empty body = resume", "409 `analysis_running`",
                   "analysis_state: AnalysisState", "failed: number", "missing: number", "cancelled: boolean",
                   "\"code\": \"rerun_failed\"", "models.verified {key, verified}", "weaker_protection_refused",
                   "<<<GARDIEN_DATA {nonce}>>>", "\"stale\"", "configs: [{path, connected, state}]",
                   "storage: {acl: boolean|null; filesystem: string|null",
                   "\"protected\" is never served once a final version exists", "def public_passages",
                   "def sweep_orphans", "def lock(self, doc_id", "def cap_original_expiry", "def apply_retention",
                   "schema version 3", "Schema 3 adds title_state", "analysis_state", "owner_started",
                   "cancel_requested", "excerpt_withheld_why",
                   "excerpt_in_clear", "reason_withheld_why", "note_withheld_why", "def extend_snapshot",
                   "def excerpt_key", "check_publishable"):
        assert _flat(needle) in spec, needle
    for name in ("connect_ex", "sendto", "sendmsg", "getaddrinfo", "gethostbyname_ex", "gethostbyaddr", "getnameinfo",
                 "IocpProactor.connect", "IocpProactor.sendto", "sys.addaudithook", "_socket"):
        assert name in spec, name


# Consignes de la séance de construction et jargon des tours de revue, absents d'une SPEC publique / build-session
# instructions and review-round jargon, absent from a public spec.
REVIEW_JARGON = [r"\bround[- ][0-9]", r"\btour [0-9]", r"perf_integ", r"integrator", r"\bhunter", r"\bfixer\b",
                 r"\bpolish(ing)? (round|pass)"]
SPEC_SESSION_WORDING = [r"internal brief", r"at the end of your report", r"say so in your report", r"a short report",
                        r"grandmother", r"venv already synced", r"exists — read it", r"\(exists\)", r"deps installed",
                        r"you must rely on", r"verified upstream report", r"\(per owner\)", *REVIEW_JARGON]


def test_spec_reads_as_a_public_contributor_contract() -> None:
    """La SPEC s'adresse aux contributeurs : ni consignes de la séance de construction (rapport, fichiers « déjà là »,
    environnement déjà prêt), ni jargon des tours de revue, ni script de mesure absent du dépôt ; un écart se discute
    dans la pull request. The spec addresses contributors: no build-session instructions, no review-round jargon, no
    measurement script missing from the repository; a deviation is discussed in the pull request."""
    spec = _spec()
    assert not [p for p in SPEC_SESSION_WORDING if re.search(p, spec, re.I)]
    for needle in ("Implementation contract between the modules, for every contributor.",
                   "a change that departs from it is explained, with its reason, in its pull request, and this file is "
                   "updated in the same pull request, never silently",
                   "lets anyone (target: non-specialists)", "(`uv sync --frozen` creates .venv from uv.lock)",
                   "## 3. Engine facts (GDPRGuardian 1.0.2 API)",
                   "Measured after this change with an ad-hoc measurement script, not kept in the repository (real "
                   "Pipeline and sandbox, FakeAnalyzer, warm engine, one machine, 2026-11-29)",
                   "Re-measured later in the 1.0.0 development with the same method",
                   "## 13. Definition of done (pull request checklist)",
                   "the pull request description says what changed, how to run it, what was verified for real, any "
                   "deviation from this spec (with this file updated) and the open risks"):
        assert _flat(needle) in spec, needle
    assert "non-specialists" in _flat(_text("README.md"))  # le mot du README / the README's word
    for name in ("README.md", "CHANGELOG.md", "CONTRIBUTING.md", "docs/ARCHITECTURE.md", "docs/GOUVERNANCE.md",
                 "eval/README.md"):
        flat = _flat(_text(name))
        assert not [p for p in REVIEW_JARGON if re.search(p, flat, re.I)], name


def test_spec_lists_every_journal_action_the_code_writes() -> None:
    """Chaque action écrite par `journal("…")` dans src/gardien figure dans la SPEC § 7 / every journalled action."""
    spec = _text("docs/SPEC.md")
    section = spec[spec.index("## 7."):spec.index("## 8.")]
    actions: set[str] = set()
    for path in (ROOT / "src" / "gardien").rglob("*.py"):
        actions |= set(re.findall(r"journal\(\s*\"([a-z_]+)\"", path.read_text(encoding="utf-8")))
    assert len(actions) >= 20
    mcp = {a for a in actions if a in {"anonymize_file", "get_anonymized", "anonymize_text", "assess_gdpr_risk",
                                       "mask_sensitive", "list_documents", "guardian_status"}}
    assert "mcp_<tool>" in section and mcp  # journal(f"mcp_{tool}") pour chaque outil / for each tool
    # Nom exact : « `decision_reopened {…}` » ne vaut pas « `decision` » / exact name, not a prefix.
    missing = sorted(a for a in actions - mcp if not _names_action(section, a))
    assert not missing, missing


def _names_action(section: str, action: str) -> bool:
    """L'action est citée seule (« `x` ») ou avec ses détails (« `x {…}` ») / cited alone or with its details."""
    return f"`{action}`" in section or f"`{action} " in section


def test_journal_action_check_is_not_a_prefix_match() -> None:
    assert _names_action("`decision {section, decision, has_note}`", "decision")
    assert _names_action("· `delete` ·", "delete")
    assert not _names_action("`decision_reopened {section}` · `decision_extended {added}`", "decision")
    assert not _names_action("`import_error {code}`", "import")


# --- Contrats de cette version côté code / this release's contracts on the code side -------------------------------
# Les textes ci-dessus décrivent C10 à C13 ; ces tests vérifient que le code tient ce que les textes disent (ils
# échouent tant que le groupe qui porte le contrat ne l'a pas livré). The texts above describe C10 to C13; these
# tests check the code does what they say.

def _status_interface(types_ts: str) -> str:
    match = re.search(r"export interface Status \{\n(.*?)\n\}", types_ts, re.S)
    assert match, "interface Status introuvable / not found"
    return match.group(1)


def _ts_interface(types_ts: str, name: str) -> set[str]:
    """Champs déclarés d'une interface de types.ts, avec ceux de l'interface qu'elle étend / declared fields of an
    interface, inherited ones included."""
    match = re.search(r"export interface " + name + r"(?: extends (\w+))? \{\n(.*?)\n\}", types_ts, re.S)
    assert match, f"interface {name} introuvable / not found"
    fields = set(re.findall(r"^\s+(\w+)\??:", match.group(2), re.M))
    return fields | (_ts_interface(types_ts, match.group(1)) if match.group(1) else set())


def _ts_inline(body: str, field: str) -> set[str] | None:
    """Champs d'un objet déclaré en ligne (`app: { name: string; … }`) ; None s'il accepte toute clé
    (`[key: string]: unknown`) / fields of an inline object type; None when it accepts any key."""
    match = re.search(r"^\s+" + field + r"\??: \{([^}]*)\}", body, re.M)
    assert match, field
    return None if "[key: string]" in match.group(1) else set(re.findall(r"(\w+)\??:", match.group(1)))


# Champs de Status servis que types.ts ne déclare pas, sous-objets compris (SPEC § 6) / served Status fields types.ts
# does not declare, nested ones included.
STATUS_NOT_DECLARED = {"dev", "app.name_en", "llm.owned", "llm.self_test", "models.catalogue",
                       "models.catalog[].sha256", "analyzer.model_key", "analyzer.model_name", "analyzer.quant",
                       "analyzer.model_license", "analyzer.fork"}


def test_status_fields_the_spec_says_the_ui_does_not_declare(tmp_path: Path, monkeypatch) -> None:
    """D7, D16 : la SPEC dit quels champs de Status servis par le serveur types.ts ne déclare pas, sous-objets compris
    (llm, models et ses listes, network, storage, analyzer, evaluation) ; c'est vrai, et rien d'autre ne manque (C11 :
    `storage` y est déclaré ; C16 : `models.dir` aussi). Les clés servies sont lues dans le vrai code, qui ne démarre
    rien. The fields the SPEC says types.ts leaves out, nested included, are exactly the missing ones; the served keys
    come from the real code, which starts nothing."""
    from gardien import config, server
    from gardien.llm.models import ModelManager
    from gardien.llm.runtime import LlamaRuntime
    from gardien.risk import RiskAnalyzer

    monkeypatch.setenv("GARDIEN_HOME", str(tmp_path / "home"))
    app_py = (ROOT / "src" / "gardien" / "server" / "app.py").read_text(encoding="utf-8")
    body = app_py[app_py.index("def get_status"):]
    body = body[body.index("return {"):]
    body = body[:body.index("\n        }\n")]
    served = set(re.findall(r'^\s{12}"(\w+)":', body, re.M))
    assert {"app", "storage", "dev", "evaluation", "portable"} <= served, served
    types_ts = (ROOT / "frontend" / "src" / "api" / "types.ts").read_text(encoding="utf-8")
    status = _status_interface(types_ts)
    declared = set(re.findall(r"^\s+(\w+)\??:", status, re.M))
    assert '"name_en"' in body and "name_en" not in status

    def inline_served(key: str) -> set[str]:
        match = re.search(r'"' + key + r'": \{([^}]*)\}', body)
        assert match, key
        return set(re.findall(r'"(\w+)":', match.group(1)))

    folder = tmp_path / "models"
    folder.mkdir()
    (folder / config.MODELS[config.DEFAULT_MODEL].file).write_bytes(b"GGUF")  # mauvaise taille : aucun calcul / no hash
    manager = ModelManager(search_dirs=[folder], target_dir=folder)
    models = manager.status()
    assert 'status.setdefault("catalog", status.get("catalogue"))' in app_py  # /api/status ajoute / adds `catalog`
    runtime = LlamaRuntime(binary=tmp_path / "absent.exe", models=manager, state_dir=tmp_path, low_memory="off",
                           model_key=config.DEFAULT_MODEL, self_test=False)
    llm = runtime.status()
    sample = {"date": "2026-11-29", "prompt_version": "p", "corpus_passages": 1,
              "passage": {"precision": 1, "recall": 1, "f1": 1, "fp_rate_negatives": 0},
              "category": {"micro_f1": 1, "macro_f1": 1}, "negatives_mask_recommended_rate": 0}
    evaluation = server.parse_evaluation(sample)
    summary = re.search(r"export interface EvaluationSummary \{\n(.*?)\n\}", types_ts, re.S).group(1)
    pairs = [
        ("", served, declared),
        ("app.", inline_served("app"), _ts_inline(status, "app")),
        ("library.", inline_served("library"), _ts_inline(status, "library")),
        ("llm.", set(llm), _ts_interface(types_ts, "LlmStatus")),
        ("llm.model.", set(llm["model"]), _ts_interface(types_ts, "ModelRef")),
        ("models.", set(models) | {"catalog"}, _ts_interface(types_ts, "ModelsStatus")),
        ("models.installed[].", set(models["installed"][0]), _ts_interface(types_ts, "InstalledModel")),
        ("models.catalog[].", set(models["catalogue"][0]), _ts_interface(types_ts, "CatalogModel")),
        ("models.download.", set(models["download"]), _ts_interface(types_ts, "DownloadStatus")),
        ("network.", set(server.network_status()), _ts_interface(types_ts, "NetworkStatus")),
        ("storage.", set(config.storage_status()), _ts_interface(types_ts, "StorageStatus")),
        ("storage.warning.", set(config.NO_ACL_WARNING), _ts_interface(types_ts, "StorageWarning")),
        ("analyzer.", set(RiskAnalyzer(runtime=runtime).info()), _ts_interface(types_ts, "AnalyzerInfo")),
        ("evaluation.", set(evaluation), _ts_interface(types_ts, "EvaluationSummary")),
        ("evaluation.passage.", set(evaluation["passage"]), _ts_inline(summary, "passage")),
        ("evaluation.category.", set(evaluation["category"]), _ts_inline(summary, "category")),
    ]
    assert _ts_inline(status, "engine") is None  # `engine` accepte toute clé / accepts any key
    missing = {f"{prefix}{key}" for prefix, keys, known in pairs for key in keys - known}
    assert missing == STATUS_NOT_DECLARED, missing
    spec = _spec()
    sentence = spec[spec.index("it is not a full mirror"):spec.index("(any other key is accepted)")]
    named = set(re.findall(r"`([\w.\[\]]+)`", sentence)) - {"Status", "models.catalog", "engine"}
    assert named == STATUS_NOT_DECLARED, named ^ STATUS_NOT_DECLARED
    # SPEC § 5 : chaque clé servie par runtime.status() et ModelManager.status() y figure / every served key is listed.
    llm_doc = spec[spec.index("class LlamaRuntime:"):spec.index("def ensure_started")]
    assert not [key for key in llm if f'"{key}"' not in llm_doc]
    models_doc = spec[spec.index("class ModelManager:"):spec.index("def installed_path")]
    assert not [key for key in models if f'"{key}"' not in models_doc]
    for key in (*models["catalogue"][0], *models["download"]):
        assert re.search(r"\b" + key + r"\b", models_doc), key
    assert models["dir"] == str(folder)  # C16 : le dossier cible du gestionnaire / the manager's target folder


def test_c11_the_ui_reads_the_storage_warning() -> None:
    """C11 : types.ts déclare `Status.storage` et un écran le lit / types.ts declares it and a screen reads it."""
    status = _status_interface((ROOT / "frontend" / "src" / "api" / "types.ts").read_text(encoding="utf-8"))
    assert re.search(r"^\s+storage\??:", status, re.M)
    readers = [p.name for p in (ROOT / "frontend" / "src").rglob("*.tsx")
               if re.search(r"\bstorage\b", p.read_text(encoding="utf-8"))]
    assert readers, "aucun écran ne lit Status.storage / no screen reads Status.storage"


def test_c10_public_title_signatures_are_the_documented_ones() -> None:
    import inspect

    from gardien.pipeline import Pipeline

    assert hasattr(Pipeline, "public_title") and hasattr(Pipeline, "public_titles")
    single = inspect.signature(Pipeline.public_title).parameters
    batch = inspect.signature(Pipeline.public_titles).parameters
    assert list(single)[:2] == ["self", "doc_id"] and single["lang"].default == "en"
    assert list(batch)[:2] == ["self", "doc_ids"] and batch["lang"].default == "en"


def test_c12_and_c13_codes_exist_in_the_code() -> None:
    import inspect

    from gardien.server import app

    assert "errors" in inspect.signature(app.error_body).parameters  # C13
    sources = [p for p in (ROOT / "src" / "gardien").rglob("*.py")
               if "data_dir_denied" in p.read_text(encoding="utf-8")]
    assert sources, "code data_dir_denied absent du code / missing from the code"  # C12


def test_package_texts_say_pseudonymisation_and_name_the_exceptions() -> None:
    """D3 : la description du paquet et la docstring de `gardien` suivent W2 et W3 / package texts follow W2, W3."""
    import gardien

    description = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["description"]
    for text in (description, gardien.__doc__ or ""):
        flat = _flat(text)
        assert not re.search(r"anonymi[sz]", flat, re.I), flat
        assert not re.search(r"sans aucune connexion|with no connection at all|100 ?%", flat, re.I), flat
        for needle in ("masquer les identifiants (pseudonymisation)", "mask identifiers (pseudonymisation)",
                       "téléchargement unique du modèle", "model download", "Claude", "Anthropic"):
            assert needle.lower() in flat.lower(), needle
    assert f"{NNBSP}:" in description and f"{NNBSP};" in description  # typographie française / French typography


# --- Cinquième passe / round 5 (D21-D24) ---------------------------------------------------------------------------

OLD_EVERY_ACCOUNT = ("every Windows account using the key", "chaque compte Windows qui utilise la clé",
                     "tous les comptes Windows qui utilisent", "serves every Windows account",
                     "sert à tous les comptes")


def test_no_text_says_every_account_can_use_the_key_in_place() -> None:
    """D22 : `models` hors de `donnees` fait qu'une copie de l'application emporte le modèle ; il ne permet pas à un
    autre compte de se servir de la clé telle quelle (NTFS : data_dir_denied ; FAT/exFAT : l'application démarre, mais
    les documents d'un autre compte ne se déchiffrent pas). Plus aucun texte ne dit « chaque compte qui utilise la clé
    s'en sert ». `models` outside `donnees` means a copy of the app takes the model along; it does not let another
    account use the key in place. No text says "every account using the key" any more."""
    from gardien import config

    assert config.DATA_DIR_DENIED_CODE == "data_dir_denied" and config.NO_ACL_WARNING["fr"]
    for name in (*DOCS, "docs/SPEC.md", "packaging/portable.txt"):
        flat = _flat(_text(name))
        assert not [old for old in OLD_EVERY_ACCOUNT if _flat(old) in flat], name
    needles = {
        "README.md": ("ne peut donc pas se servir de la clé telle quelle",
                      "l'application y démarre pour n'importe quel compte, mais un autre compte ne déchiffre pas les "
                      "documents enregistrés sous le vôtre",
                      "cannot use the key as it is",
                      "the app starts for any account, but another account cannot decrypt the documents saved under "
                      "yours"),
        "docs/ARCHITECTURE.md": ("une copie de l'application emporte le modèle. Cela ne permet pas à un autre compte "
                                 "Windows de se servir de la clé telle quelle",
                                 "Sur FAT ou exFAT, sans droits d'accès, l'application démarre, mais les documents "
                                 "enregistrés sous un autre compte ne se déchiffrent pas",
                                 "so a copy of the application takes the model along. That does not let another "
                                 "Windows account use the key as it is",
                                 "On FAT/exFAT (no access rights) the app starts, but documents saved under another "
                                 "account cannot be decrypted"),
        "docs/LOCAL-LLM.md": ("une copie de l'application emporte le modèle. Un autre compte Windows ne peut pas pour "
                              "autant se servir de la clé telle quelle",
                              "sur une clé FAT ou exFAT, l'application démarre, mais les documents enregistrés sous un "
                              "autre compte ne se déchiffrent pas",
                              "so a copy of the application takes the model along. Another Windows account still "
                              "cannot use the key as it is",
                              "on a FAT or exFAT key the application starts, but documents saved under another "
                              "account cannot be decrypted"),
        "CHANGELOG.md": ("Sur un support NTFS, ce dossier reste réservé au compte qui l'a créé : un autre compte ne "
                         "peut pas se servir de la clé telle quelle",
                         "Sur FAT ou exFAT, l'application démarre, mais les documents enregistrés sous un autre compte "
                         "ne se déchiffrent pas",
                         "On an NTFS drive that folder stays reserved to the account that created it: another account "
                         "cannot use the key as it is",
                         "On FAT or exFAT the app starts, but documents saved under another account cannot be "
                         "decrypted"),
    }
    for name, texts in needles.items():
        flat = _flat(_text(name))
        assert not [t for t in texts if _flat(t) not in flat], name


def test_unreadable_word_file_is_said_to_be_moved_aside() -> None:
    """D24 : un `words.bin` illisible est mis de côté sous `words.unreadable.bin` avant que de nouvelles listes soient
    écrites, jamais écrasé (settings._write_words) ; la SPEC et l'architecture le disent. An unreadable words.bin is
    moved aside before new lists are written, never overwritten; the spec and the architecture say so."""
    import inspect

    from gardien import settings

    assert settings.UNREADABLE_WORDS_FILE == "words.unreadable.bin"
    writer = inspect.getsource(settings._write_words)
    assert writer.index("_set_aside(") < writer.index("atomic_write_bytes(")  # de côté d'abord / aside first
    assert "UNREADABLE_WORDS_FILE" in inspect.getsource(settings._aside_names)
    spec = _spec()
    assert ("An unreadable words.bin (another Windows account or computer) leaves the lists empty and is never "
            "overwritten: when the user edits the lists, _write_words first moves it aside to words.unreadable.bin "
            "(UNREADABLE_WORDS_FILE), then writes the new lists") in spec
    # Jamais par-dessus un fichier déjà mis de côté ; déplacement impossible : rien n'est écrit (settings tests).
    # Never over an earlier aside file; move impossible: nothing is written (see test_settings_events).
    assert "words.unreadable-2.bin" in spec and "ASIDE_FAILED" in spec
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    assert architecture.count("words.unreadable-2.bin") == 2  # français et anglais / French and English
    assert ("Un `words.bin` illisible laisse les listes de mots vides et n'est jamais écrasé : quand vous changez vos "
            "listes, il est d'abord mis de côté sous `words.unreadable.bin`, puis les nouvelles listes sont "
            "écrites") in architecture
    assert ("An unreadable `words.bin` leaves the word lists empty and is never overwritten: when you change the "
            "lists, it is first moved aside to `words.unreadable.bin`, then the new lists are written") in architecture
    for text in (spec, architecture):
        for old in ("is not overwritten unless", "sans être écrasé tant que"):
            assert old not in text, old


def test_spec_states_round_five_contracts() -> None:
    """D23 : la SPEC dit la priorité C17 des intitulés du registre (celle de l'interface), C20 (detail.tabular, pas de
    vue « Original » pour un tableur, avertissements « fr / en » dans une seule langue), C21 (sortie de console), C22
    (apostrophe ’ des messages du backend, hint_fr excepté) et C24 (aucun caractère invisible dans un .py).
    The spec states the C17 precedence (the UI's), C20, C21, C22 and C24."""
    from gardien import console, report

    spec = _spec()
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    for key, label_fr, label_en in (("analyze_cancel", "Analyse arrêtée", "Analysis stopped"),
                                    ("analyze_interrupted", "Analyse interrompue (application fermée)",
                                     "Analysis interrupted (application closed)")):
        assert f'{key}: "{label_fr}"' in fr and f'{key}: "{label_en}"' in en, key
        assert f"« {label_fr} » / \"{label_en}\" (`{key}`)" in spec, key
    # L'ordre que la SPEC décrit est celui de l'interface / the order the spec states is the UI's.
    journal = (ROOT / "frontend" / "src" / "lib" / "journal.ts").read_text(encoding="utf-8")
    order = [journal.index(f'return "{key}"') for key in ("analyze_cancel", "analyze_interrupted",
                                                          "analyze_rerun_failed")]
    assert order == sorted(order), order
    for needle in (
            # C17
            "an `analyze_done` is labelled by its outcome, the first rule that applies winning (`journalActionKey`, "
            "C17)",
            "C17 precedence (decision): a stopped or interrupted run keeps « Analyse arrêtée » or « Analyse "
            "interrompue (application fermée) » even when it also carries `code` \"rerun_failed\"; that reason is then "
            "shown in the details",
            # C20
            "tabular: boolean; // C20: the stored report's \"tabular\" (false when absent)",
            "`DocumentDetail.tabular` (C20, `Pipeline.detail()`)",
            "« La vue « Original » n’existe pas pour un tableur : les identifiants y sont masqués cellule par "
            "cellule. » / \"There is no \"Original\" view for a spreadsheet: identifiers are masked cell by cell.\"",
            "never « L’original n’est pas conservé », which blames a setting",
            "def warning_text(warning, lang: str) -> str",
            "a warning without \" / \" is shown whole",
            # C21
            "console.py console streams: \"gardien_console\" error handler, safe_streams() (C21)",
            "it calls `console.safe_streams()`",
            "U+202F, U+00A0, U+2007 and U+2009 become an ordinary space and anything else a backslash escape",
            "an interactive console and UTF-8 streams are unchanged",
            # C22
            "C22: user-visible French backend strings use the typographic apostrophe ’ (U+2019) too",
            "the taxonomy's `hint_fr`, part of the measured prompt, keeps its text",
            # C24
            "C24: no literal U+00A0, U+202F, U+2007, U+2009, U+200B or U+FEFF in any `.py` file under `src/gardien`, "
            "`tests`, `tools` and `packaging` (one test rejects them, with no allowlist",
            # P14 : l'état des modèles ne crée aucun dossier / the models status creates no folder
            "status() creates no folder: the target folder is created only to write there (a download, an import, or "
            "the verdict of the background SHA-256 check in its .verified.json)"):
        assert _flat(needle) in spec, needle
    # Les noms et les caractères cités sont ceux du code / the names and characters quoted are the code's.
    assert console.HANDLER == "gardien_console" and callable(console.safe_streams)
    assert {f"U+{cp:04X}" for cp in console.SPACES} == {"U+202F", "U+00A0", "U+2007", "U+2009"}
    assert callable(report.warning_text)


def test_changelog_lists_round_five_changes() -> None:
    """D22, D23 : le CHANGELOG 1.0.0 dit, en français et en anglais, l'édition portable sur NTFS et sur FAT/exFAT, la
    priorité de « Analyse arrêtée » et « Analyse interrompue », la vue « Original » des tableurs, les avertissements
    dans une seule langue, la sortie de la ligne de commande et l'apostrophe ’ des messages ; les intitulés cités
    existent dans l'interface. The 1.0.0 changelog tells round 5's visible changes in both languages."""
    changelog = _flat(_text("CHANGELOG.md"))
    for needle in ("Édition portable : le modèle est rangé dans `models`, à côté de `GardienRGPD.exe`, hors du dossier "
                   "`donnees`. Sur un support NTFS",
                   "Portable edition: the model is stored in `models`, next to `GardienRGPD.exe`, outside the "
                   "`donnees` folder. On an NTFS drive",
                   "Une analyse arrêtée ou interrompue garde son nom (« Analyse arrêtée », « Analyse interrompue "
                   "(application fermée) ») même quand sa nouvelle lecture n'a rien donné : la raison est dans les "
                   "détails",
                   "A stopped or interrupted analysis keeps its name (\"Analysis stopped\", \"Analysis interrupted "
                   "(application closed)\") even when its new reading gave nothing: the reason is in the details",
                   "Tableurs : l'écran Document n'offre plus la vue « Original », qui n'existe pas pour ce format, au "
                   "lieu d'y afficher « L’original n’est pas conservé », qui renvoyait à un réglage",
                   "Spreadsheets: the Document screen no longer offers the \"Original\" view, which does not exist for "
                   "this format, instead of showing \"The original is not kept\" there, which pointed to a setting",
                   "Notes de lecture en clair : les remarques du moteur sur un tableur, un PDF ou un courriel sont "
                   "réécrites en phrases simples",
                   "Reading notes in plain words: the engine's remarks on a spreadsheet, a PDF or an e-mail are "
                   "rewritten as simple sentences",
                   "Un avertissement écrit en deux langues (« fr / en ») s'affiche dans la langue de l'interface, et "
                   "dans la langue du rapport exporté",
                   "A warning written in two languages (\"fr / en\") is shown in the UI language, and in the exported "
                   "report's language",
                   "Ligne de commande : une sortie redirigée vers un fichier écrit l'espace fine des textes français "
                   "comme une espace ordinaire",
                   "Command line: output redirected to a file writes the narrow space of French text as an ordinary "
                   "space",
                   "prennent l'apostrophe typographique ’", "use the typographic apostrophe ’"):
        assert _flat(needle) in changelog, needle
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    assert '"Analyse arrêtée"' in fr and '"Analyse interrompue (application fermée)"' in fr
    assert '"Analysis stopped"' in en and '"Analysis interrupted (application closed)"' in en


# --- Export dans le format du document (contrat « même format », addendum A1 et A2) / same-format export -------------

# Textes de l'interface que les documents citent, en français (U+202F écrit par NNBSP) et en anglais / UI texts the
# docs quote, in French (U+202F written as NNBSP) and English.
SAMEFMT_UI = [
    ("Même mise en page que votre document", "Same layout as your document"),
    ("Même format que votre fichier", "Same format as your file"),
    (f"Valeurs des cellules seulement{NNBSP}: la mise en page n’est pas gardée",
     "Cell values only: the layout is not kept"),
    (f"Texte seul, à lire ou à imprimer{NNBSP}: la mise en page d’origine n’est pas gardée",
     "Text only, to read or print: the original layout is not kept"),
    # Contrat « preparing » et exports longs / "preparing" contract and long exports.
    ("Préparation du fichier…", "Preparing the file…"),
    ("Création du fichier…", "Creating the file…"),
    ("Word (.docx), texte seul", "Word (.docx), text only"),
    (f"Texte seul{NNBSP}: la mise en page d’origine n’est pas gardée", "Text only: the original layout is not kept"),
    ("Texte OpenDocument (.odt)", "OpenDocument text (.odt)"),
    ("Présentation OpenDocument (.odp)", "OpenDocument presentation (.odp)"),
    ("Classeur OpenDocument (.ods)", "OpenDocument spreadsheet (.ods)"),
    ("Tableur CSV (.csv)", "CSV spreadsheet (.csv)"),
    # Les polices remplacées (leur nom montrait une valeur masquée) comptent avec les propriétés / fonts replaced
    # because their name showed a masked value count with the properties.
    ("l’auteur, certaines polices et les autres propriétés du fichier",
     "the author, some fonts and the other file properties"),
    ("Même format que le document", "Same format as the document"),
    ("Word, texte seul (.docx)", "Word, text only (.docx)"),
    ("PDF, texte seul (.pdf)", "PDF, text only (.pdf)"),
]


def test_spec_states_same_format_export() -> None:
    """Contrat « même format » §6 : la SPEC nomme les blobs `protected_file` et `protected_file_map`, `final_plan`,
    `file_export`, les formats de la route (`file`, `docx`, `pdf`), les lignes du registre `export {format, final, ext}`
    et `anonymize {…, file, file_code}`, chaque code de refus du serveur, l'absence d'export par MCP, le menu Exporter
    (textes de l'interface cités tels quels) et la lecture d'après le contenu (A2). / The spec names the blobs,
    final_plan, file_export, the route formats, the journal rows, every refusal code, no MCP export, the Export menu
    (UI texts quoted as they are) and the content sniffing."""
    from gardien.samefmt import errors

    raw = _text("docs/SPEC.md")
    spec = _spec()
    assert "format: md\\|txt\\|html\\|json\\|file\\|docx\\|pdf" in raw
    for needle in (
            "protected_file (the protected same-format file, §4.1), protected_file_map (its anchor map: offsets only, "
            "never text)",
            "def final_plan(protected_md: str, sections: list[dict], decisions: dict[str, dict]) -> FinalPlan",
            "It is `final_plan(...)` returning `(plan.text, plan.counts)`, byte for byte.",
            "file_export: FileExport;", "export_title: string }", "text_pdf: boolean }",
            'type ExportFormat = "md" | "txt" | "html" | "json" | "file" | "docx" | "pdf";',
            'EXPORT_FORMATS = ("md", "txt", "html", "json", "file", "docx", "pdf")',
            "`export {format, final, ext}` for the same-format file",
            "duration_ms, file, file_code}`",
            "No same-format export through MCP in v1",
            "### 4.1 Same-format export (`gardien.samefmt`)",
            "gardien.samefmt.worker:protect / :finalize",
            "a \"ready\" state without the blob becomes \"unavailable\" with `file_internal`",
            "the state is \"unavailable\" with reason `older_document` if its format has a family, else \"none\"",
            "409 `not_ready`, `file_preparing`, `file_unavailable`, `file_final_failed`, `final_changed`, "
            "`docx_export_failed`, `pdf_export_failed`, `export_write_failed`",
            "The Save as default name is built from `export_title`, never from the stored title",
            "\"PDF\" only, never \"PDF/A\"",
            # A2
            "a real Word or PowerPoint 97-2003 file is refused with legacy_office",
            "or any other XML there is refused with xml_spreadsheet",
            ".ots is read as .ods, .otg as .odg"):
        assert _flat(needle) in spec, needle
    for code in (*errors.CODES, "file_unavailable", "file_final_failed", "final_changed", "docx_export_failed",
                 "pdf_export_failed"):
        assert f"`{code}`" in raw, code
    # Messages de l'addendum A2, cités en entier / A2 messages, quoted whole.
    for message in ("« Classeur enregistré au format XML (Excel 2003 ou OpenDocument « plat ») : ouvrez-le dans Excel "
                    "ou LibreOffice, enregistrez-le en .xlsx ou .ods, puis importez cette copie. »",
                    "\"Workbook saved as XML (Excel 2003 or flat OpenDocument): open it in Excel or LibreOffice, save "
                    "it as .xlsx or .ods, then import that copy.\"",
                    "« Ancien format Word 97-2003 (.doc) : ouvrez-le dans Word ou LibreOffice, enregistrez-le en .docx "
                    "ou .odt, puis importez cette copie. »",
                    "\"Old Word 97-2003 format (.doc): open it in Word or LibreOffice, save it as .docx or .odt, then "
                    "import that copy.\""):
        assert _flat(message) in spec, message
    # Le menu Exporter cité par la SPEC est celui de l'interface / the Export menu the spec quotes is the UI's.
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    spec_typo = _spec_typo()
    spec_words = re.sub(r"\s+", " ", raw)
    for label_fr, label_en in SAMEFMT_UI:
        assert f'"{label_fr}"' in fr, label_fr
        assert f'"{label_en}"' in en, label_en
        assert _typo(label_fr) in spec_typo, label_fr
        assert label_en in spec_words, label_en


def test_docs_state_the_same_format_storage_and_threats() -> None:
    """Contrat §6 : ARCHITECTURE dit où le fichier est lu (bac à sable) et gardé (coffre, avec le document, jamais
    effacé par la conservation) ; GOUVERNANCE § 11 et SECURITY disent les menaces nouvelles. / ARCHITECTURE says where
    the file is read and kept; GOUVERNANCE and SECURITY state the new threats."""
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    for needle in ("gardien.samefmt.worker:protect", "gardien.samefmt.worker:finalize",
                   "fichier protégé dans son format et sa carte d’ancrage (positions seulement)",
                   "protected same-format file and its anchor map (offsets only)",
                   "la conservation ne les efface jamais, la suppression du document les efface",
                   "retention never erases them, deleting the document does",
                   "Les octets du fichier d'origine ne sont jamais gardés", "The source file's bytes are never kept",
                   "jamais de repli dans le processus principal", "never an in-process fallback"):
        assert _flat(needle) in architecture, needle
    for name in ("docs/GOUVERNANCE.md", "SECURITY.md"):
        text = _flat(_text(name))
        for needle in ("Empreinte de la mise en page", "layout fingerprint", "Confiance dans un format familier",
                       "trust in a familiar file format", "what the converter did not read",
                       "Fichier Office ou OpenDocument piégé", "crafted Office or OpenDocument file", "xml_spreadsheet",
                       "legacy_office", "gardien.samefmt.worker"):
            assert needle.lower() in text.lower(), (name, needle)


README_EXPORT_FR = ("export : texte (.md, .txt), même format que le document (.docx, .xlsx, .pptx, .odt, .ods, "
                    ".odp, .csv), Word ou PDF en texte seul, rapport RGPD (.html), données (.json) ; jamais l'original "
                    "/ never the original")


def test_readme_lists_the_same_format_exports() -> None:
    """Contrat §6 : le README ne liste plus seulement .md, .txt, .html et .json ; il dit les formats, ce qui est retiré,
    le Word et le PDF en texte seul, et la lecture d'après le contenu (A2). / The README no longer lists only the text
    exports; it states the formats, what is removed, the text-only files and the content sniffing."""
    readme = _flat(_text("README.md"))
    assert _flat(README_EXPORT_FR) in readme
    assert "export : texte (.md, .txt), rapport RGPD imprimable (.html), données (.json) ;" not in readme
    for needle in ("un .docx redevient un .docx, un .xlsx un .xlsx, un .pptx un .pptx",
                   "a .docx becomes a .docx again, an .xlsx an .xlsx, a .pptx a .pptx",
                   "l'auteur et les autres propriétés du fichier", "the author and the other file properties",
                   "« Word (.docx) » en texte seul", "\"Word (.docx)\", text only", "« PDF (.pdf) », en texte seul",
                   "\"PDF (.pdf)\", text only", "pas un PDF/A d'archivage", "not an archival PDF/A",
                   "Un ancien Word ou PowerPoint 97-2003 (.doc, .ppt) est refusé",
                   "An old Word or PowerPoint 97-2003 file (.doc, .ppt) is refused",
                   "le classeur XML est refusé avec un message qui dit quoi faire",
                   "the XML workbook is refused with a message that says what to do"):
        assert _flat(needle) in readme, needle


def test_changelog_lists_the_same_format_export() -> None:
    """Contrat §6 et addendum : le CHANGELOG 1.0.0 dit, en français et en anglais, l'export dans le format du document,
    le PDF en texte seul et la lecture d'après le contenu. / The 1.0.0 changelog states the same-format export, the
    text-only PDF and the content sniffing, in both languages."""
    changelog = _text("CHANGELOG.md")
    top = _flat(changelog[changelog.index("## 1.0.0"):])
    for needle in (
            "Export dans le format du document : un .docx redevient un .docx, un .xlsx un .xlsx, un .pptx un .pptx "
            "(et .odt, .ods, .odp, .csv), avec la même mise en page ; images, commentaires, propriétés du fichier et "
            "tout ce que Gardien n'a pas lu sont retirés. PDF, RTF, HTML et courriels : « Word (.docx) » en texte "
            "seul.",
            "Export in the document's own format: a .docx becomes a .docx again, an .xlsx an .xlsx, a .pptx a .pptx "
            "(and .odt, .ods, .odp, .csv), with the same layout; images, comments, file properties and anything "
            "Gardien did not read are removed. PDF, RTF, HTML and e-mails: \"Word (.docx)\", text only.",
            "« PDF (.pdf) » pour tout document qui a du texte", "\"PDF (.pdf)\" for every document with text",
            "ce n'est pas un PDF/A", "it is not a PDF/A",
            "un vrai Word ou PowerPoint 97-2003 est refusé", "a real Word or PowerPoint 97-2003 file is refused",
            "Les modèles OpenDocument .ots et .otg sont acceptés",
            "The OpenDocument templates .ots and .otg are accepted",
            "« Fichier avec sa mise en page indisponible »", "\"File with its layout unavailable\""):
        assert _flat(needle) in top, needle
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    assert '"PDF (.pdf)"' in fr and '"PDF (.pdf)"' in en
    assert "Fichier avec sa mise en page indisponible" in fr and "File with its layout unavailable" in en


def test_docs_state_this_rounds_same_format_guarantees() -> None:
    """Même format, garanties telles que livrées : listes de ce qui est gardé (parties, éléments, attributs) dans chaque
    format, chaque valeur d'attribut restante comparée aux valeurs masquées (file_residual), titre comparé aussi ;
    fichier préparé après « ready » (preparing, file_preparing, file_interrupted, et pourquoi) ; Word en texte seul
    écrit par wordexport ; selftest des familles sans prétendre qu'une construction gelée a réussi ; plus de « prêt à
    partager » ni d'« éléments cachés » retirés. / Same format, guarantees as shipped: keep-lists in every family,
    every remaining attribute value swept, the title too; the deferred build and why; who writes the text-only Word
    file; the selftest without claiming a frozen run passed; no "ready to share", no "hidden items" removed."""
    spec = _spec()
    for needle in (
            "in every family (word, slides, odf_text, odf_slides, sheet) the writers rebuild the package from "
            "keep-lists of parts, elements and attributes",
            "Every attribute value that remains is then swept against the masked values",
            "a match refuses the file with `file_residual`",
            "every text node of the kept parts and every remaining attribute value",
            "the document title is rebuilt from the file name itself (`pipeline.protect_title`, never from the title "
            "the separate engine run already masked",
            "for a person (`PERSONNE` tag, a spreadsheet cell or cell piece replaced by one) and for any value whose "
            "tag is unknown, each word of that value with 3 letters or more that is not a civility, particle or "
            "function word",
            "Each hit takes the body's tag", "never the tag of another person of the body",
            "the title becomes the neutral title « document » plus its extension",
            # Revue finale : noms collés, morceaux de cellule à ponctuation, zone plus longue, repli unique / final
            # review: glued names, punctuation cell pieces, a longer span, a single fold.
            "over a copy with the glued joints of a file name opened",
            "a person word of 4 letters or more still glued inside another title word",
            "A cell piece gets its tag from the output's literal pieces, punctuation alone included",
            "a longer span (« Léa Vauquelinard » when the body only names « Julien Vauquelinard », a single shared "
            "word)", "hold two words of the name or more",
            "The protected text is folded once for this check",
            # Fin de session MCP : le client tue le processus ; l'issue est inscrite une fois / MCP session end.
            "That drain only helps a client that waits for the server to exit",
            "is written once, by whoever sees it first",
            # Polices, valeurs typées, thème, repli des tableurs (tour 3) / fonts, typed values, theme, sheet fallback.
            "**Font names** are swept in every family (owner decision)",
            "Calibri in docx, pptx and xlsx", "Liberation Sans in odt, odp and ods",
            "counted under `removed.properties` (1 plus the number of names replaced)",
            "a font name that shows no masked value stays",
            "every value is swept, numbers, lengths, GUIDs, hex fields, hex colours and language tags included",
            "a language tag has at most one variant", "« fr-Camille-Fictive » is dropped and counted as `unread_text`",
            "fewer than three digits in all, dots and spaces included",
            "a value holds at most two numbers without a unit",
            "so a masked surname « Page » no longer refuses a file holding `w:br w:type=\"page\"`",
            "become « Office » in docx, pptx and xlsx",
            "a group of Word text boxes (`wpg`) keeps its text boxes as text",
            "Word co-authoring conflict marks go with their content, as the converter reads them, and count as "
            "revisions",
            "a piece holding a symbol (✡, ♿, ☒, circled letters) is a unit",
            "is kept only where the converter reads it as a character",
            "and so does a Word drawing canvas (`wpc`)", "becomes `a:solidFill/a:schemeClr bg1`",
            "`sheetmap.build` compares the engine's rendering of the cell and the piece both stripped",
            "leaves out only the canonical package plumbing Gardien writes itself",
            "or made of common unit words with punctuation (`UNIT_WORDS`",
            "or `file_residual` (`VALUES_FALLBACK_CODES`",
            "a unit it touches only through an alternate anchor",
            "keeps its text when `final_md` still shows that text in clear",
            "its live page fields go with it",
            "a unit turned wholly into a tag holding nothing but tags and page numbers",
            "`older_document` and the user adds the document again",
            "**Deferred build** (state \"preparing\")", "One background worker (FIFO, one build at a time)",
            "it holds the original bytes in memory only until its build ends, and they never touch disk",
            "an export with format \"file\" is refused with 409 `file_preparing`",
            "reads as \"unavailable\" with `file_interrupted`",
            "20,000 rows × 8 columns took 14.4 s to import instead of 3.4 s without it",
            "accepted for any document with text whatever file_export says",
            "wordexport writes word/document.xml itself, python-docx's blank default template supplies the styles",
            "the sheet family (an .xlsx", "a tiny .odt", "the text-only PDF export (`pdfexport.build`",
            "until such a build has passed, they are proven from source only",
            "the screen reads the open document's detail again every 2 s (`PREPARING_POLL_MS`",
            "`file_final_failed` adds the one-click action « Word (.docx), texte seul »"):
        assert _flat(needle) in spec, needle
    for gone in ("so the frozen build is proven too", "python-docx writes only the text-only Word file",
                 "It is built at import and stored encrypted", "The menu has no disabled item",
                 "a title that repeats a value the body masks becomes the neutral title",
                 "So neither the text-only PDF (first line and /Title), nor the report, nor any exported file name, "
                 "nor MCP shows it", "in Word and PowerPoint only, font names",
                 "a short unit (signs and at most 3 letters: « € », « kg », « h ») and a section keeps at most 4 "
                 "literal letters",
                 "only a value whose attribute is typed and whose value has that type's shape, both together",
                 "a piece of text without a letter or a digit (the « . » after a footnote call) is never a unit",
                 "Word symbols (`w:sym`, the ☐ boxes and arrows of forms) and simple fields keep the text"):
        assert _flat(gone) not in spec, gone
    # Plus aucune exemption des polices de Word et PowerPoint, nulle part / no Word and PowerPoint font exemption left.
    for name in ("README.md", "CHANGELOG.md", "SECURITY.md", "docs/GOUVERNANCE.md", "docs/ARCHITECTURE.md"):
        text = _flat(_text(name))
        for gone in ("dans Word et PowerPoint, les noms de polices", "dans Word et PowerPoint, noms de polices",
                     "in Word and PowerPoint, font names", "valeurs de forme fixe", "fixed-shape values",
                     # Tour 4 : nombres, langues et couleurs balayés aussi / round 4: numbers, languages, colours swept.
                     "le type et la forme attendus", "the expected type and shape",
                     "the expected type and the expected shape"):
            assert gone not in text, (name, gone)
    for name in ("SECURITY.md", "docs/GOUVERNANCE.md", "docs/ARCHITECTURE.md"):
        text = _flat(_text(name))
        for needle in ("une police dont le nom montre une valeur masquée est remplacée par une police courante",
                       "a font whose name shows a masked value is replaced by a common font",
                       "Calibri", "Liberation Sans"):
            assert needle in text, (name, needle)
    # Les raisons citées sont celles du serveur, une fois les espaces fines remises / the server's reasons, quoted.
    from gardien.samefmt import errors

    spec_typo = _spec_typo()
    for code in ("file_preparing", "file_interrupted"):
        assert f"`{code}`" in _text("docs/SPEC.md"), code
        if code in errors.REASONS:
            fr, en = errors.REASONS[code]
            assert fr in spec_typo and _flat(en) in spec, code
    readme = _flat(_text("README.md"))
    for needle in ("le menu Exporter affiche « Préparation du fichier… »",
                   "the Export menu shows \"Preparing the file…\"",
                   "les lignes et les colonnes cachées d'un tableur restent cachées",
                   "hidden rows and columns of a spreadsheet stay hidden",
                   "à partir de listes de ce qui est gardé (parties, éléments et attributs)",
                   "rebuilt from lists of what is kept (parts, elements and attributes)",
                   "chaque valeur d'attribut qui reste (les réglages invisibles du fichier) est comparée aux valeurs "
                   "masquées", "every attribute value left (the file's invisible settings) is checked against the "
                   "masked values", "est recomposé depuis le nom du fichier et comparé aux valeurs masquées",
                   "is rebuilt from the file name and checked against the masked values",
                   "et, pour une personne, chacun des mots de son nom aussi",
                   "and, for a person, so is each word of the name",
                   "le message d'erreur propose d'un clic le Word en texte seul",
                   "the error message offers the text-only Word file in one click",
                   "sauf un mot que la norme du format écrit elle-même à cette place",
                   "except a word the format's standard itself writes there",
                   "les nombres, les codes de langue et les couleurs sont comparés eux aussi",
                   "numbers, language codes and colours are checked too",
                   "Les noms de polices sont comparés eux aussi, dans tous les formats",
                   "Font names are checked too, in every format",
                   "Calibri (Word, PowerPoint, Excel) ou Liberation Sans (OpenDocument)",
                   "Calibri (Word, PowerPoint, Excel) or Liberation Sans (OpenDocument)",
                   "les noms du thème deviennent « Office »", "theme names become \"Office\"",
                   "pour un tableur dont la mise en page garderait une valeur masquée, Gardien propose à la place le "
                   ".xlsx des seules valeurs des cellules",
                   "for a spreadsheet whose layout would keep a masked value, Gardien offers the .xlsx of the cell "
                   "values only instead",
                   "une police n'est remplacée que si son nom montre une valeur masquée, les autres restent",
                   "a font is replaced only when its name shows a masked value, the others stay"):
        assert _flat(needle) in readme, needle
    assert "les éléments cachés" not in readme and "hidden items" not in readme
    architecture = _flat(_text("docs/ARCHITECTURE.md"))
    for needle in ("ils ne lisent aucun fichier du document (seulement la police de Windows",
                   "they parse no document file (only the Windows font",
                   "juste après que le document est prêt : un seul travailleur de fond",
                   "right after the document is ready: one background worker", "14,4 s au lieu de 3,4 s",
                   "14.4 s instead of 3.4 s", "`file_interrupted`", "chaque valeur d'attribut qui reste est comparée "
                   "aux valeurs masquées", "every attribute value left is checked against the masked values"):
        assert _flat(needle) in architecture, needle
    assert "ils ne lisent aucun fichier." not in architecture and "they parse no file." not in architecture
    security = _flat(_text("SECURITY.md"))
    assert "chaque valeur d'attribut qui reste" in security and "every attribute value left" in security
    # Aucune promesse « prêt à partager » : des décisions peuvent manquer / no "ready to share" promise.
    for name in ("README.md", "CHANGELOG.md", "docs/SPEC.md", "frontend/src/i18n/fr.ts", "frontend/src/i18n/en.ts"):
        text = _text(name).lower()
        assert "prêt à partager" not in text and "ready to share" not in text, name


def test_changelog_lists_this_rounds_same_format_changes() -> None:
    """CHANGELOG 1.0.0, en français et en anglais : listes de ce qui est gardé et titre, préparation en arrière-plan,
    export en cours, champs et symboles de Word, tableaux des .odp, numéros de page, .pps/.pot, .xlsb ; les textes de
    l'interface cités existent. / The 1.0.0 changelog states this round's changes in both languages."""
    changelog = _text("CHANGELOG.md")
    top = _flat(changelog[changelog.index("## 1.0.0"):])
    for needle in (
            "Fichier dans son format, listes de ce qui est gardé", "Same-format file, keep-lists",
            "Chaque valeur d'attribut qui reste est comparée aux valeurs masquées",
            "Every attribute value left is checked against the masked values",
            "chaque valeur masquée qu'il répète y est remplacée par sa balise",
            "each masked value it repeats is replaced by its tag",
            "au moindre doute, le titre devient « document »", "at the slightest doubt, the title becomes \"document\"",
            "« Entretien Vauquelinard.pdf » devient « Entretien [PERSONNE_1].pdf »",
            "\"Entretien Vauquelinard.pdf\" becomes \"Entretien [PERSONNE_1].pdf\"",
            "Le fichier d'un document ajouté par une version de développement de Gardien n'est pas proposé",
            "The file of a document added by a development build of Gardien is not offered",
            "« Préparation du fichier… » : le fichier dans son format se prépare après la lecture du document",
            "\"Preparing the file…\": the same-format file is prepared after the document is read",
            "« La préparation du fichier a été interrompue (Gardien a été fermé). »",
            "\"Preparing the file was interrupted (Gardien was closed).\"",
            "« Création du fichier… » s'affiche ; un second clic ne relance rien",
            "\"Creating the file…\" is shown; a second click starts nothing",
            "propose d'un clic « Word (.docx), texte seul »", "offers \"Word (.docx), text only\" in one click",
            "Word : les symboles insérés", "Word: inserted symbols",
            "Présentations OpenDocument (.odp) : les tableaux sont gardés",
            "OpenDocument presentations (.odp): tables are kept",
            "Un pied de page qui ne contient qu'un numéro de page garde ce numéro automatique",
            "A footer holding only a page number keeps that automatic number",
            "Un .pps ou un .pot qui contient en réalité un diaporama ou un modèle récent",
            "A .pps or .pot that really holds a recent slideshow or template",
            "Classeur Excel binaire (.xlsb)", "Excel binary workbook (.xlsb)",
            # Tour 3 : polices, valeurs typées, repli des tableurs, Word, version finale / round 3.
            "Polices du fichier dans son format : les noms de polices sont désormais comparés aux valeurs masquées "
            "dans tous les formats, Word et PowerPoint compris",
            "Fonts of the same-format file: font names are now checked against the masked values in every format, "
            "Word and PowerPoint included",
            "Calibri pour Word, PowerPoint et Excel, Liberation Sans pour OpenDocument",
            "Calibri for Word, PowerPoint and Excel, Liberation Sans for OpenDocument",
            "« l'auteur, certaines polices et les autres propriétés du fichier »",
            "\"the author, some fonts and the other file properties\"",
            "un nom de famille « Page » ne fait plus refuser un Word qui contient un saut de page",
            "a surname \"Page\" no longer refuses a Word file holding a page break",
            "un classeur dont la mise en page garderait une valeur masquée donne le .xlsx des seules valeurs",
            "a workbook whose layout would keep a masked value gives the .xlsx of the cell values only",
            "Les mots d'unité des formats de nombre", "Unit words of number formats",
            "Word : un groupe de zones de texte garde ses zones", "Word: a group of text boxes keeps its boxes",
            "les marques de conflit de la coédition partent avec leur contenu",
            "co-authoring conflict marks go with their content",
            "une ponctuation seule (le « . » après un appel de note)",
            "punctuation alone (the \".\" after a footnote call)",
            "« Masquer le passage » ne s'étend plus à un texte court répété ailleurs",
            "\"Mask the passage\" no longer spreads to a short text repeated elsewhere",
            "ses numéros de page automatiques partent avec lui", "its automatic page numbers go with it",
            "Fichier dans son format, listes resserrées", "Same-format file, tighter keep-lists",
            # Tour 4 : symboles, réglages balayés, Word, tableurs, PowerPoint, version finale / round 4.
            "un symbole seul (✡, ♿, ☒) est un texte comme un autre",
            "a symbol alone (✡, ♿, ☒) is text like any other",
            "les nombres, les codes de langue et les couleurs sont comparés aux valeurs masquées dans tous les formats",
            "numbers, language codes and colours are checked against the masked values in every format",
            "un symbole dans une police ordinaire, ou dans un en-tête ou un pied de page, est retiré et compté comme "
            "texte non lu", "a symbol in an ordinary font, or in a header or footer, is removed and counted as text "
            "not read", "un arrière-plan en image devient la couleur d'arrière-plan du thème",
            "a picture background becomes the theme's background colour",
            "une étiquette de formulaire « Téléphone : » écrite avec une espace insécable",
            "a form label \"Téléphone :\" written with a no-break space",
            "un style dont le nom montre un extrait masqué est renommé",
            "a style whose name shows a masked excerpt is renamed"):
        assert _flat(needle) in top, needle
    # Aucune version n'a précédé la 1.0.0 : pas de « version précédente » / no release came before 1.0.0.
    for gone in ("version précédente de Gardien", "earlier version of Gardien"):
        assert gone not in top, gone
    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    for label_fr, label_en in (("Préparation du fichier…", "Preparing the file…"),
                               ("l’auteur, certaines polices et les autres propriétés du fichier",
                                "the author, some fonts and the other file properties"),
                               ("Masquer le passage", "Mask the passage"),
                               ("Création du fichier…", "Creating the file…"),
                               ("Word (.docx), texte seul", "Word (.docx), text only")):
        assert f'"{label_fr}"' in fr and f'"{label_en}"' in en, label_fr


def test_changelog_says_no_version_came_before_1_0_0() -> None:
    """Juste sous son titre, le CHANGELOG 1.0.0 dit qu'aucune version n'a été distribuée avant : ses entrées « avant »,
    « n'est plus », « au lieu de » comparent à des versions de développement. Right under its heading, the 1.0.0
    changelog says no version was distributed before; its before/after entries compare with development builds."""
    changelog = _text("CHANGELOG.md")
    head = _flat(changelog[changelog.index("## 1.0.0"):changelog.index("**FR.**")])
    for needle in ("Première version publique / first public release.",
                   "Aucune version n'a été distribuée avant celle-ci.",
                   "notent aussi des corrections faites pendant son développement, avant toute publication",
                   "elle compare à une version de développement, et aucune version publiée n'a eu ces défauts",
                   "No version was distributed before this one.",
                   "also record corrections made during its development, before any release",
                   "it compares with a development build, and no published version ever had these problems"):
        assert needle in head, needle


# Les quatre formulaires de Aide › Nous écrire, tels que l'interface les titre / the four in-app forms, as titled.
FEEDBACK_FORMS = (("evolution", "Proposer une idée", "Suggest an idea"),
                  ("performance", "Signaler une lenteur", "Report slowness"),
                  ("detection", "Un identifiant mal traité", "A mishandled identifier"),
                  ("autre", "Autre problème", "Another problem"))


def test_readme_names_the_feedback_forms_and_where_each_report_goes() -> None:
    """Le README nomme les formulaires de l'application par leurs titres ; ils ouvrent les issues de GDPRGuardian, dont
    le formulaire de détection ne vise que les identifiants. Un passage mal jugé par l'IA locale se signale dans les
    issues de ce dépôt, dont le modèle de détection a ces cas. The README names the in-app forms by their titles; they
    open GDPRGuardian's issues, whose detection form is identifier-only; a passage the local AI misjudged goes to this
    repository's issues, whose detection template has those cases."""
    from gardien import config, feedback

    fr, en = FR_UI.read_text(encoding="utf-8"), EN_UI.read_text(encoding="utf-8")
    readme = _flat(_text("README.md"))
    for key, title_fr, title_en in FEEDBACK_FORMS:
        assert f'{key}: {{ title: "{title_fr}"' in fr and f'{key}: {{ title: "{title_en}"' in en, key
        assert f"« {title_fr} »" in readme and f'"{title_en}"' in readme, key
    assert config.GITHUB_REPO == "FlowLineIntegration/GDPRGuardian"
    assert "(IA locale)" not in repr(feedback.BY_ID["detection"])  # identifiants seulement / identifiers only
    ours = _text(".github/ISSUE_TEMPLATE/3-detection.yml")
    assert "name: Identifiant ou passage mal traité / Mishandled identifier or passage" in ours
    assert "Passage sensible non signalé (IA locale)" in ours and "Passage signalé à tort (IA locale)" in ours
    for needle in ("Ces formulaires sont ceux du projet GDPRGuardian",
                   f"([ouvrir une issue](https://github.com/{config.GITHUB_REPO}/issues/new/choose))",
                   "Un passage que l'IA locale a mal jugé (passage sensible non signalé, ou signalé à tort) se signale "
                   "dans les issues de ce dépôt, avec le formulaire « Identifiant ou passage mal traité » "
                   "([ouvrir une issue](../../issues/new/choose))",
                   "These forms are the GDPRGuardian project's",
                   f"([open an issue](https://github.com/{config.GITHUB_REPO}/issues/new/choose))",
                   "A passage the local AI judged wrongly (a sensitive passage not flagged, or one flagged by mistake) "
                   "is reported in this repository's issues, with the \"Mishandled identifier or passage\" form "
                   "([open an issue](../../issues/new/choose))",
                   "**Ne collez jamais de données personnelles réelles**", "**Never paste real personal data**"):
        assert needle in readme, needle
    for gone in ("qui reçoit les signalements des deux niveaux", "which receives reports for both levels",
                 "un identifiant ou un passage mal traité"):
        assert gone not in readme, gone


def test_contributing_lists_the_ui_checks_ci_runs() -> None:
    """D21 : l'étape 3 de CONTRIBUTING donne pour l'interface les commandes que la CI lance : typage, tests et les deux
    contrôles de typographie, et `npm ci` avant les tests Python. Step 3 gives the UI commands CI runs: type check,
    tests and both typography checks, and `npm ci` before the Python tests."""
    contributing = _flat(_text("CONTRIBUTING.md"))
    workflow = _text(".github/workflows/tests.yml")
    for command in ("npm ci", "npm run typecheck", "npm test", "npm run check:typo", "npm run check:typo:backend"):
        assert f"`{command}`" in contributing, command
        assert re.search(rf"^\s+- run: {re.escape(command)}(\s|$)", workflow, re.M), command
    # Les tests Python lisent les licences de l'interface dans frontend/node_modules : `npm ci` avant pytest, ici
    # comme dans la CI. The Python tests read the UI licences from frontend/node_modules: `npm ci` before pytest, here
    # as in CI.
    assert "`uv sync --frozen`" in contributing and "`frontend/node_modules`" in contributing
    assert contributing.index("`npm ci`") < contributing.index('`uv run pytest -m "not llm"`')
    python_job = workflow[workflow.index("\n  python:"):workflow.index("\n  frontend:")]
    assert re.search(r"^\s+run: npm ci(\s|$)", python_job, re.M)
    assert python_job.index("run: npm ci") < python_job.index('pytest -m "not llm"')
