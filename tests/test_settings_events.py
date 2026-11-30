"""Réglages et bus d'événements / settings and event bus."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from _core_support import use_tmp_home
from gardien import settings as settings_mod
from gardien.events import EventBus
from gardien.settings import MaskRule, Settings, SettingsError, describe_error, load_settings, save_settings


@pytest.fixture
def gardien_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return use_tmp_home(tmp_path, monkeypatch)


def test_defaults_without_file(gardien_home: Path) -> None:
    s = load_settings()
    assert s.mode == "fort" and s.countries == ["FR"] and s.auto_analyze and s.keep_original
    assert s.retention_days == 30 and s.language == "fr" and not s.onboarding_done
    assert not (gardien_home / "settings.json").exists()


def test_save_merges_validates_and_writes_atomically(gardien_home: Path) -> None:
    s = save_settings({"mode": "personnalise", "disable": ["Codes", "nombres-longs"], "countries": ["fr", "BE"]})
    assert s.disable == ["codes", "nombres_longs"] and s.countries == ["FR", "BE"]
    # La France est toujours incluse, comme le disent les Réglages / France is always included, as Settings says.
    assert save_settings({"countries": ["BE"]}).countries == ["FR", "BE"]
    on_disk = json.loads((gardien_home / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["mode"] == "personnalise"
    s2 = save_settings({"theme": "dark"})
    assert s2.mode == "personnalise" and s2.theme == "dark"  # fusion / merge
    assert not list(gardien_home.glob(".settings.json.*.tmp"))  # pas de reste / no leftover
    assert load_settings() == s2


@pytest.mark.parametrize("patch", [
    {"mode": "turbo"}, {"retention_days": 400}, {"retention_days": -1}, {"countries": ["XX"]}, {"countries": []},
    {"disable": ["secrets"]}, {"disable": ["inconnue"]}, {"model_key": "nope"}, {"theme": "pink"},
    {"always_mask": [{"label": "!!", "terms": ["x"]}]}, {"never_mask": ["x" * 65]},
])
def test_invalid_patch_is_refused_and_nothing_written(gardien_home: Path, patch: dict) -> None:
    save_settings({"theme": "light"})
    before = (gardien_home / "settings.json").read_bytes()
    with pytest.raises(ValueError):
        save_settings(patch)
    assert (gardien_home / "settings.json").read_bytes() == before


def test_unknown_key_refused(gardien_home: Path) -> None:
    with pytest.raises(SettingsError):
        save_settings({"modee": "fort"})


def test_mask_rules_are_folded_and_cleaned(gardien_home: Path) -> None:
    s = save_settings({"always_mask": [{"label": "Projet secret", "terms": ["  Opération   Héron ", "opération héron",
                                                                            ""]},
                                       {"label": "PROJET_SECRET", "terms": ["Phénix"]}],
                       "never_mask": ["Rennes", "rennes", " "]})
    assert s.always_mask == [MaskRule(label="PROJET_SECRET", terms=["Opération Héron", "Phénix"])]
    assert s.deny_list() == {"PROJET_SECRET": ["Opération Héron", "Phénix"]}
    assert s.never_mask == ["Rennes"]
    snap = s.snapshot()
    assert snap["always_mask_terms"] == 2 and snap["never_mask_terms"] == 1
    assert "Héron" not in json.dumps(snap, ensure_ascii=False)  # jamais les mots / never the words


def test_word_lists_are_encrypted_never_in_settings_json(gardien_home: Path) -> None:
    """SEC-11 : les mots « toujours » / « jamais masquer » (noms de clients…) ne sont jamais écrits en clair / the
    always- and never-mask words are never written in clear."""
    from gardien import crypto

    save_settings({"always_mask": [{"label": "CLIENT", "terms": ["Zorglub Fictif"]}], "never_mask": ["Rennes"],
                   "theme": "dark"})
    plain = (gardien_home / "settings.json").read_text(encoding="utf-8")
    assert "Zorglub" not in plain and "Rennes" not in plain and "always_mask" not in plain and '"dark"' in plain
    blob = (gardien_home / settings_mod.WORDS_FILE).read_bytes()
    assert b"Zorglub" not in blob and "Zorglub".encode("utf-16-le") not in blob
    if crypto.available():
        assert blob[:4] == b"GRD1"  # DPAPI
    s = load_settings()
    assert s.deny_list() == {"CLIENT": ["Zorglub Fictif"]} and s.never_mask == ["Rennes"] and s.theme == "dark"
    save_settings({"text_size": "large"})  # une autre modification garde les mots / another change keeps the words
    assert load_settings().deny_list() == {"CLIENT": ["Zorglub Fictif"]}


def test_old_plain_settings_are_migrated(gardien_home: Path) -> None:
    (gardien_home / "settings.json").write_text(json.dumps({
        "theme": "dark", "always_mask": [{"label": "PROJET", "terms": ["Opération Héron"]}],
        "never_mask": ["Rennes"]}, ensure_ascii=False), encoding="utf-8")
    s = load_settings()
    assert s.deny_list() == {"PROJET": ["Opération Héron"]} and s.never_mask == ["Rennes"] and s.theme == "dark"
    plain = (gardien_home / "settings.json").read_text(encoding="utf-8")
    assert "Héron" not in plain and "Rennes" not in plain and json.loads(plain)["theme"] == "dark"
    assert (gardien_home / settings_mod.WORDS_FILE).is_file()
    settings_mod._cache.clear()
    assert load_settings().deny_list() == {"PROJET": ["Opération Héron"]}  # relu depuis words.bin / re-read


def test_unreadable_word_file_is_kept_aside_not_destroyed(gardien_home: Path) -> None:
    """Autre compte ou autre ordinateur : listes vides, fichier gardé tant que l'utilisateur ne les change pas /
    another account or computer: empty lists, file kept until the user edits them."""
    save_settings({"always_mask": [{"label": "CLIENT", "terms": ["Zorglub"]}]})
    words = gardien_home / settings_mod.WORDS_FILE
    alien = b"GRD1" + b"\x01\x02 blob d'un autre compte / another account's blob"
    words.write_bytes(alien)
    time.sleep(0.02)
    s = load_settings()
    assert s.always_mask == [] and s.never_mask == []
    save_settings({"theme": "light"})
    assert words.read_bytes() == alien  # pas écrasé / not overwritten
    save_settings({"never_mask": ["Rennes"]})  # l'utilisateur change ses listes / the user edits the lists
    assert (gardien_home / settings_mod.UNREADABLE_WORDS_FILE).read_bytes() == alien
    assert load_settings().never_mask == ["Rennes"]


def test_a_second_unreadable_word_file_never_replaces_the_first(gardien_home: Path) -> None:
    """Clé FAT : le compte A, puis B, puis A. Chaque fichier mis de côté reste ; aucune liste n'est perdue.
    FAT key: account A, then B, then A. Each aside file stays; no list is lost."""
    words = gardien_home / settings_mod.WORDS_FILE
    blobs = [b"GRD1" + f" blob d'un autre compte n{i} / another account's blob {i}".encode() for i in (1, 2, 3)]
    for blob in blobs:
        words.write_bytes(blob)
        time.sleep(0.02)
        assert load_settings().never_mask == []  # illisible ici / unreadable here
        save_settings({"never_mask": ["Rennes"]})
    first = gardien_home / settings_mod.UNREADABLE_WORDS_FILE
    second = first.with_name("words.unreadable-2.bin")
    third = first.with_name("words.unreadable-3.bin")
    assert [first.read_bytes(), second.read_bytes(), third.read_bytes()] == blobs
    assert load_settings().never_mask == ["Rennes"]


def test_own_lists_kept_aside_are_read_back(gardien_home: Path) -> None:
    """Clé FAT : le compte A retrouve ses listes, gardées à part pendant que B s'en servait ; à son prochain
    enregistrement, le fichier de B est gardé à part et celui de A, repris dans words.bin, n'est plus en double.
    FAT key: account A gets back its lists kept aside while B used the key; on A's next save, B's file is kept aside
    and A's aside copy, now back in words.bin, is not kept twice."""
    from gardien import crypto

    words = gardien_home / settings_mod.WORDS_FILE
    mine = gardien_home / settings_mod.UNREADABLE_WORDS_FILE
    mine.write_bytes(crypto.protect(json.dumps({"always_mask": [], "never_mask": ["Rennes"]}).encode("utf-8")))
    alien = b"GRD1 listes du compte B / account B's lists"
    words.write_bytes(alien)
    time.sleep(0.02)
    assert load_settings().never_mask == ["Rennes"]  # relues depuis la copie gardée à part / read back
    save_settings({"theme": "dark"})  # sans toucher aux listes : rien ne bouge / lists untouched: nothing moves
    assert words.read_bytes() == alien and mine.is_file()
    save_settings({"never_mask": ["Rennes", "Brest"]})
    assert (gardien_home / "words.unreadable-2.bin").read_bytes() == alien  # B gardé à part / B kept aside
    assert not mine.exists()  # A est de nouveau dans words.bin / A is back in words.bin
    settings_mod._cache.clear()
    assert load_settings().never_mask == ["Rennes", "Brest"]


def test_a_failed_write_does_not_keep_the_same_file_aside_twice(
        gardien_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Écriture refusée après la mise de côté (fichier verrouillé) : le nouvel essai ne crée pas de second exemplaire.
    Write refused after the set-aside: the retry does not keep a second copy."""
    words = gardien_home / settings_mod.WORDS_FILE
    alien = b"GRD1 blob d'un autre compte / another account's blob"
    words.write_bytes(alien)
    time.sleep(0.02)
    assert load_settings().never_mask == []
    real = settings_mod.atomic_write_bytes
    calls = {"n": 0}

    def flaky(path: Path, data: bytes) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError("verrouillé / locked")
        real(path, data)

    monkeypatch.setattr(settings_mod, "atomic_write_bytes", flaky)
    with pytest.raises(PermissionError):
        save_settings({"never_mask": ["Rennes"]})
    save_settings({"never_mask": ["Rennes"]})
    asides = sorted(p.name for p in gardien_home.glob("words.unreadable*.bin"))
    assert asides == [settings_mod.UNREADABLE_WORDS_FILE]
    assert (gardien_home / settings_mod.UNREADABLE_WORDS_FILE).read_bytes() == alien


def test_unreadable_word_file_that_cannot_be_set_aside_is_not_overwritten(
        gardien_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Déplacement impossible : erreur claire, words.bin intact, réglages inchangés / move impossible: clear error,
    words.bin untouched, settings unchanged."""
    words = gardien_home / settings_mod.WORDS_FILE
    alien = b"GRD1 blob d'un autre compte / another account's blob"
    words.write_bytes(alien)
    time.sleep(0.02)
    assert load_settings().never_mask == []

    def refuse(*_a: object, **_k: object) -> None:
        raise PermissionError("refusé / denied")

    monkeypatch.setattr(settings_mod.os, "link", refuse)
    monkeypatch.setattr(settings_mod.os, "rename", refuse)
    with pytest.raises(settings_mod.SettingsError) as info:
        save_settings({"never_mask": ["Rennes"], "theme": "dark"})
    assert str(info.value) == settings_mod.ASIDE_FAILED and " / " in str(info.value)
    assert words.read_bytes() == alien
    assert not (gardien_home / settings_mod.UNREADABLE_WORDS_FILE).exists()
    assert load_settings().theme != "dark"  # rien n'a été enregistré / nothing was saved


def test_plain_word_blob_refused_under_dpapi(gardien_home: Path) -> None:
    from gardien import crypto

    if not crypto.available():
        pytest.skip("DPAPI absent")
    (gardien_home / settings_mod.WORDS_FILE).write_bytes(b"GRD0" + json.dumps({"never_mask": ["Paris"]}).encode())
    assert load_settings().never_mask == []


def test_another_process_writing_words_invalidates_the_cache(gardien_home: Path) -> None:
    from gardien import crypto

    save_settings({"never_mask": ["Rennes"]})
    assert load_settings().never_mask == ["Rennes"]
    time.sleep(0.02)
    (gardien_home / settings_mod.WORDS_FILE).write_bytes(crypto.protect(json.dumps(
        {"always_mask": [], "never_mask": ["Brest"]}).encode("utf-8")))
    assert load_settings().never_mask == ["Brest"]


def test_disable_only_effective_in_custom_mode() -> None:
    s = Settings(mode="fort", disable=["codes"])
    assert s.effective_disable() == []
    assert Settings(mode="personnalise", disable=["codes"]).effective_disable() == ["codes"]
    assert not Settings(keep_original=True, retention_days=0).keeps_original()


def test_tolerant_load_keeps_good_values(gardien_home: Path) -> None:
    (gardien_home / "settings.json").write_text(json.dumps({"theme": "dark", "mode": "turbo", "futur": 1,
                                                            "retention_days": 7}), encoding="utf-8")
    s = load_settings()
    assert s.theme == "dark" and s.mode == "fort" and s.retention_days == 7
    (gardien_home / "settings.json").write_text("{pas du json", encoding="utf-8")
    time.sleep(0.01)
    assert load_settings() == Settings()


def test_reload_when_another_process_writes(gardien_home: Path) -> None:
    save_settings({"text_size": "large"})
    assert load_settings().text_size == "large"
    path = gardien_home / "settings.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["text_size"] = "xlarge"
    time.sleep(0.02)
    path.write_text(json.dumps(data), encoding="utf-8")  # écrit « par l'autre processus » / "by the other process"
    assert load_settings().text_size == "xlarge"


def test_describe_error_is_bilingual() -> None:
    with pytest.raises(ValidationError) as info:
        Settings.model_validate({"countries": ["XX"]})
    err = describe_error(info.value)
    assert err["code"] == "invalid_settings" and err["fr"] and err["en"] and err["fr"] != err["en"]
    # Chaque côté a sa liste ; aucun mot français côté anglais / each side has its list; no French on the English side.
    assert err["fr"].startswith("pays non pris en charge, choisissez parmi") and "FR, BE" in err["fr"]
    assert err["en"].startswith("unsupported country, choose among: FR, BE") and "choisissez" not in err["en"]
    assert settings_mod.fold_label("Santé mentale") == "SANTE_MENTALE"


# --- Bus ----------------------------------------------------------------------------------------------------------

def test_bus_publish_subscribe_and_close() -> None:
    bus = EventBus()
    sub = bus.subscribe()
    bus.publish("document.created", document={"id": "d_0000000000"})
    event = sub.get(timeout=1)
    assert event == {"type": "document.created", "document": {"id": "d_0000000000"}}
    assert sub.get(timeout=0.01) is None
    sub.close()
    bus.publish("toast", level="info", fr="a", en="b")
    assert bus.subscribers == 0 and sub.get(timeout=0.01) is None


def test_bus_never_blocks_and_drops_oldest() -> None:
    bus = EventBus(maxsize=5)
    sub = bus.subscribe()
    t0 = time.perf_counter()
    for i in range(1000):
        bus.publish("x", i=i)
    assert time.perf_counter() - t0 < 1.0
    items = sub.drain()
    assert [e["i"] for e in items] == [995, 996, 997, 998, 999]
    assert sub.dropped == 995


def test_bus_thread_safety() -> None:
    bus = EventBus(maxsize=100000)
    sub = bus.subscribe()

    def pump(k: int) -> None:
        for i in range(500):
            bus.publish("x", k=k, i=i)

    threads = [threading.Thread(target=pump, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(sub.drain()) == 4000


def test_bus_async_stream_with_heartbeat() -> None:
    bus = EventBus()

    async def main() -> list[dict]:
        out: list[dict] = []
        gen = bus.stream(heartbeat=0.05)
        first = await anext(gen)  # rien publié : un battement / nothing published: a ping
        out.append(first)
        threading.Thread(target=lambda: bus.publish("document.updated", document={"id": "d_1"})).start()
        while len(out) < 4:
            event = await anext(gen)
            out.append(event)
            if event["type"] == "document.updated":
                break
        await gen.aclose()
        return out

    events = asyncio.run(main())
    assert events[0] == {"type": "ping"}
    assert events[-1]["type"] == "document.updated"
    assert bus.subscribers == 0
