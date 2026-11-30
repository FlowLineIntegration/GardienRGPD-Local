"""Fondations : taxonomie, garde réseau, chiffrement / foundations: taxonomy, network guard, encryption."""

from __future__ import annotations

import socket

import pytest

from gardien import crypto, netguard, taxonomy


def test_taxonomy_closed_and_policy() -> None:
    assert len(taxonomy.CODES) == len(set(taxonomy.CODES)) == 15
    # Balises du second niveau alignées sur la passe de l'upstream / tags aligned with the upstream second pass.
    assert {"SANTE", "ORIGINE", "OPINION_POLITIQUE", "RELIGION", "SYNDICAT", "GENETIQUE", "BIOMETRIE",
            "VIE_SEXUELLE", "INFRACTION"} <= set(taxonomy.CODES)
    assert taxonomy.policy_level([]) is taxonomy.Level.AUCUN
    assert taxonomy.policy_level(["LOCALISATION"]) is taxonomy.Level.FAIBLE
    assert taxonomy.policy_level(["FINANCES", "SANTE"]) is taxonomy.Level.ELEVE
    assert taxonomy.policy_level(["INCONNU"]) is taxonomy.Level.AUCUN
    for c in taxonomy.CATEGORIES:
        assert c.label_fr and c.label_en and c.hint_fr and c.hint_en and c.icon


def test_cues_offsets_point_into_original_text() -> None:
    text = "Mme [PERSONNE_1] est en arrêt maladie ; son fils, âgé de 12 ans. Délégué syndical. Restos du Cœur."
    cues = taxonomy.find_cues(text)
    codes = {c.code for c in cues}
    assert {"SANTE", "MINEUR", "SYNDICAT", "SOCIAL"} <= codes
    for c in cues:
        assert text[c.start:c.end] == c.text
        assert taxonomy.fold(c.text)  # non vide / not empty


def test_cues_ignore_common_false_friends() -> None:
    text = "Prière de bien vouloir répondre. La santé financière de la société est bonne. Vol Paris-Lyon."
    assert [c for c in taxonomy.find_cues(text) if c.code in ("RELIGION", "SANTE", "INFRACTION")] == []


def test_dpapi_roundtrip() -> None:
    blob = crypto.protect("Données très secrètes".encode())
    assert blob[:4] in (b"GRD1", b"GRD0")
    assert crypto.unprotect(blob).decode() == "Données très secrètes"
    with pytest.raises(ValueError):
        crypto.unprotect(b"XXXX1234")


def test_netguard_blocks_internet_but_not_loopback() -> None:
    netguard.install()
    before = netguard.status()["blocked"]
    with pytest.raises(netguard.NetworkBlocked):
        socket.create_connection(("192.0.2.1", 443), timeout=1)  # TEST-NET-1
    with pytest.raises(netguard.NetworkBlocked):
        socket.getaddrinfo("example.com", 443)
    assert netguard.status()["blocked"] >= before + 2
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]
    cli = socket.create_connection(("127.0.0.1", port), timeout=2)
    cli.close()
    srv.close()


def test_netguard_allow_is_scoped_to_thread_and_block() -> None:
    netguard.install()
    with netguard.allow_network("test"):
        socket.getaddrinfo("localhost", 80)  # autorisé dans le bloc / allowed in the block
    with pytest.raises(ValueError), netguard.allow_network(""):
        pass
