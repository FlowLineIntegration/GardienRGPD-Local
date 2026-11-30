"""Centre de retours : modèles identiques à l'amont, contrôle par le moteur, lien ≤ 6 000 caractères / feedback.

Exemples fictifs seulement / fictitious examples only.
"""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

import pytest

from gardien import feedback

UPSTREAM = Path(__file__).resolve().parents[1] / "docs" / "upstream-issue-templates"


def _yaml_text(file: str) -> str:
    return (UPSTREAM / file).read_text(encoding="utf-8")


@pytest.mark.parametrize("template", feedback.TEMPLATES, ids=lambda t: t.id)
def test_templates_mirror_upstream_files(template: feedback.Template) -> None:
    """Identifiants, libellés, options et champs obligatoires identiques à l'amont ; seule l'apostrophe diffère
    (typographique chez nous, droite sur GitHub : `github_text`) / same ids, labels, options and required flags as
    upstream; only the apostrophe differs."""
    gh = feedback.github_text
    text = _yaml_text(template.file)
    assert f"name: {gh(template.name)}" in text
    assert f"description: {gh(template.description)}" in text
    assert f'labels: ["{template.labels[0]}"]' in text
    ids = [line.split("id:", 1)[1].strip() for line in text.splitlines() if line.strip().startswith("id:")]
    assert ids == [f.id for f in template.fields if f.id]
    for f in template.fields:
        if f.type == "markdown":
            for line in (f.value or "").splitlines():
                assert gh(line.strip()) in text, line
            continue
        block = text.split(f"id: {f.id}", 1)[1].split("  - type:", 1)[0]
        assert text.split(f"id: {f.id}", 1)[0].rsplit("- type:", 1)[1].strip() == f.type
        assert f"label: {gh(f.label)}" in block
        assert ("required: true" in block) == f.required
        if f.placeholder:
            assert f'placeholder: "{gh(f.placeholder)}"' in block
        if f.description:
            assert f"description: {gh(f.description)}" in block
        if f.render:
            assert f"render: {f.render}" in block
        for option in f.options:
            label = option[0] if isinstance(option, tuple) else option
            assert gh(label) in block
        if f.pick:
            assert f.pick in f.options


def _french_texts() -> list[str]:
    out: list[str] = []
    for t in feedback.TEMPLATES:
        out += [t.name, t.description]
        for f in t.fields:
            out += [x for x in (f.label, f.description, f.placeholder, f.value) if x]
            out += [o[0] if isinstance(o, tuple) else o for o in f.options]
    return out


def test_french_form_texts_use_the_typographic_apostrophe_c22() -> None:
    """C22 : « Demande d’évolution », « Type d’identifiant », « N’y mettez jamais »… ; GitHub garde son apostrophe
    droite (libellé exact, texte copié) / French form texts use ’; GitHub keeps its straight apostrophe."""
    elision = re.compile(r"(?<![A-Za-z])(?:[lLdDnNsScCjJmMtT]|[qQ]u)'(?=[A-Za-zÀ-ÿ])")
    texts = _french_texts()
    assert any("N’y mettez" in t for t in texts)  # le bloc d'avertissement est bien lu / the warning block is read
    for text in texts:  # une élision française seulement : « don't », « it's » n'en sont pas / French elisions only
        assert not elision.search(text), text
    data = feedback.templates("fr")
    evolution = next(t for t in data["templates"] if t["id"] == "evolution")
    assert evolution["name"] == "Demande d’évolution"
    assert evolution["github_name"] == "Demande d'évolution / Feature request"
    proposal = next(f for f in evolution["fields"] if f["id"] == "proposal")
    assert proposal["description"] == "Comment vous l’imaginez (facultatif)"
    detection = next(t for t in data["templates"] if t["id"] == "detection")
    kind = next(f for f in detection["fields"] if f["id"] == "type")
    assert kind["label"] == "Type d’identifiant" and kind["github_label"] == "Type d'identifiant / Identifier type"
    warning = next(f for f in detection["fields"] if f["type"] == "markdown")
    assert "N’y mettez **jamais**" in warning["value"]
    body = feedback.build_url("detection", {"title": "IBAN resté visible", "type": "IBAN"})["body_text"]
    assert "### Type d'identifiant / Identifier type" in body  # titre de section de GitHub / GitHub's heading


def test_public_templates_for_the_ui() -> None:
    data = feedback.templates("fr")
    assert data["security_url"] == "https://github.com/FlowLineIntegration/GDPRGuardian/security/advisories/new"
    detection = next(t for t in data["templates"] if t["id"] == "detection")
    assert detection["file"] == "3-detection.yml" and detection["name"] == "Identifiant mal traité"
    fields = {f["id"]: f for f in detection["fields"] if f["id"]}
    assert next(iter(fields)) == "title" and fields["title"]["required"]
    assert fields["kind"]["type"] == "dropdown" and "GitHub" in fields["kind"]["pick_hint"]
    assert fields["consent"]["options"][0]["required"] is True
    assert fields["input"]["label"] == "Exemple FICTIF en entrée"
    assert fields["input"]["github_label"] == "Exemple FICTIF en entrée / FICTITIOUS input example"
    en = feedback.templates("en")["templates"][0]
    assert en["name"] == "Feature request"
    channel = next(f for f in en["fields"] if f["id"] == "channel")
    assert channel["pick"] == "Autre / Other" and channel["options"][-1] == "Autre / Other"


class _FakeEngine:
    """Masque « Jeanne Fictive » seulement : le vrai moteur est testé dans test_server / masks one fictitious name."""

    def anonymize(self, text: str, settings: object) -> object:
        class R:
            pass

        r = R()
        count = text.count("Jeanne Fictive")
        r.text = text.replace("Jeanne Fictive", "[PERSONNE_1]")
        r.report = {"total_replaced": count, "entities": {"PERSONNE": count} if count else {}}
        return r


def test_check_reports_findings_and_cleaned_text() -> None:
    out = feedback.check("autre", {"title": "Erreur", "what": "Mme Jeanne Fictive voit une erreur.",
                                   "steps": "", "inconnu": "ignoré"}, engine=_FakeEngine())
    assert out["findings"] == [{"field": "what", "count": 1, "labels": ["PERSONNE"]}]
    assert out["cleaned"]["what"] == "Mme [PERSONNE_1] voit une erreur." and "inconnu" not in out["cleaned"]
    with pytest.raises(feedback.FeedbackError):
        feedback.check("inexistant", {})
    with pytest.raises(feedback.FeedbackError):
        feedback.check("autre", {"what": 3})


def test_check_with_the_real_engine() -> None:
    out = feedback.check("detection", {"title": "IBAN visible", "input": "Contactez Jean Dupont au 06 12 34 56 78."})
    finding = next(f for f in out["findings"] if f["field"] == "input")
    assert {"PERSONNE", "TEL"} <= set(finding["labels"])
    assert "Jean Dupont" not in out["cleaned"]["input"] and "[PERSONNE_1]" in out["cleaned"]["input"]


def test_check_covers_every_country_and_the_users_always_mask_words(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC-9 : un numéro belge ou suisse, ou un mot de « Toujours masquer », est signalé avant la page publique ;
    la liste « Ne jamais masquer » ne s'applique pas / BE or CH numbers and always-mask words are flagged; the
    never-mask list does not apply. Valeurs fictives / fictitious values."""
    from gardien.settings import save_settings

    monkeypatch.setenv("GARDIEN_HOME", str(tmp_path / "home"))
    save_settings({"countries": ["FR"], "always_mask": [{"label": "CLIENT", "terms": ["Zorglub"]}],
                   "never_mask": ["Martin Fictif"]})
    settings = feedback.check_settings()
    assert settings.mode == "fort" and set(settings.countries) == set(feedback_countries())
    assert settings.never_mask == [] and settings.effective_disable() == []
    fields = {"title": "Numéro non masqué", "input": "Mon NISS belge est 85.07.30-033.28 et mon AHV 756.1234.5678.97.",
              "output": "Le client Zorglub a appelé M. Martin Fictif."}
    out = feedback.check("detection", fields)
    by_field = {f["field"]: f for f in out["findings"]}
    assert "85.07.30-033.28" not in out["cleaned"]["input"] and "756.1234.5678.97" not in out["cleaned"]["input"]
    assert by_field["input"]["count"] >= 2
    assert "Zorglub" not in out["cleaned"]["output"] and "CLIENT" in by_field["output"]["labels"]


def feedback_countries() -> tuple[str, ...]:
    from gardien.settings import COUNTRIES

    return COUNTRIES


def test_github_notice_says_the_text_leaves_when_the_page_opens() -> None:
    """HON-15 : l'adresse préremplie porte le texte jusqu'à github.com dès l'ouverture / the URL carries the text."""
    for lang in ("fr", "en"):
        notice = feedback.templates(lang)["github_notice"]
        assert notice == feedback.GITHUB_NOTICE[lang] and "github.com" in notice
        out = feedback.build_url("autre", {"title": "Erreur", "what": "Le bouton ne répond pas."}, lang=lang)
        assert out["notice"] == notice
    assert "dès que la page s’ouvre" in feedback.GITHUB_NOTICE["fr"]
    assert "as soon as the page opens" in feedback.GITHUB_NOTICE["en"]


def test_url_prefills_text_fields_only() -> None:
    out = feedback.build_url("detection", {"title": "IBAN resté visible", "type": "IBAN",
                                           "input": "FR76 3000 6000 0112 3456 7890 189", "output": "inchangé"})
    url = out["url"]
    assert url.startswith("https://github.com/FlowLineIntegration/GDPRGuardian/issues/new?template=3-detection.yml")
    params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert params["title"] == "[Gardien RGPD Local] IBAN resté visible"
    assert params["type"] == "IBAN" and params["output"] == "inchangé"
    assert params["options"].startswith("countries=FR, mode=fort (Gardien RGPD Local")
    assert "labels" not in params and "kind" not in params and "consent" not in params
    assert out["truncated"] is False and len(url) <= feedback.MAX_URL
    assert "### Cas / Case" in out["body_text"] and "- [ ] Mon exemple ne contient" in out["body_text"]
    perf = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(feedback.build_url(
        "performance", {"title": "Lent", "document": "PDF, 8 Mo", "observed": "3 min"})["url"]).query))
    assert perf["version"].startswith("Gardien RGPD Local 1.0.0")
    with pytest.raises(feedback.FeedbackError):
        feedback.build_url("autre", {"title": "  "})


def test_long_accented_fields_are_truncated_under_6000() -> None:
    long_text = "Élève à l’école, déjà évalué : " * 400  # ≈ 12 000 caractères, très gonflés à l'encodage
    out = feedback.build_url("autre", {"title": "Très long", "what": long_text, "expected": "court",
                                       "steps": "é" * 3000})
    assert len(out["url"]) <= feedback.MAX_URL and out["truncated"] is True
    params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(out["url"]).query))
    assert params["template"] == "4-autre.yml" and params["expected"] == "court"
    assert "[…]" in params.get("what", "[…]")
    assert long_text.strip() in out["body_text"]  # texte complet pour le presse-papiers / full text for clipboard
    with pytest.raises(feedback.FeedbackError):
        feedback.build_url("autre", {"title": "x", "what": "a" * (feedback.MAX_FIELD_CHARS + 1)})
