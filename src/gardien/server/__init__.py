"""Serveur HTTP local de l'interface (127.0.0.1 seulement) et mesures partagées / local HTTP server and shared probes.

`app.create_app(launch_key, port)` construit l'application FastAPI (SPEC §6) ; `app.bind_socket` et
`app.start_server` la servent sur un port de la boucle locale. Ce paquet ne charge rien de lourd : il ne contient que
les mesures partagées avec le serveur MCP (état du réseau, dernière évaluation publiée).
`app.create_app` builds the FastAPI app (SPEC §6); `app.bind_socket` and `app.start_server` serve it on a loopback
port. This package loads nothing heavy: it only holds the probes shared with the MCP server (network status, last
published evaluation).
"""

from __future__ import annotations

import contextlib
import copy
import ipaddress
import json
import logging
import math
import threading
import time
from pathlib import Path

from .. import netguard

__all__ = ["EVALUATION_FILE", "latest_evaluation", "network_status", "outbound_connections"]

log = logging.getLogger("gardien.server")

_net_lock = threading.Lock()
_net_cache: tuple[float, int] = (-1e9, 0)
# Contrat C4 : écrit par `evaluate.run` (corpus par défaut, sans --limit), embarqué dans l'exécutable (tout fichier
# non .py de src/gardien l'est). Contract C4: written by evaluate.run, bundled in the frozen build.
EVALUATION_FILE = Path(__file__).resolve().parent.parent / "evaluation.json"
_eval_cache: dict = {}


def _is_loopback(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(str(ip).split("%", 1)[0])
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    return addr.is_loopback


def outbound_connections() -> int:
    """Connexions vers une autre machine, de notre processus et de ses enfants (llama-server, bac à sable, WebView2) ;
    mémorisé 2 s / connections to another machine from our process and its children; cached 2 s.

    Les connexions de la boucle locale (interface ↔ serveur, llama-server) ne comptent pas. Un nombre non nul hors
    téléchargement du modèle est affiché tel quel : la garde ne couvre que les prises de Python, pas WebView2.
    Loopback connections do not count. A non-zero count outside the model download is shown as is: the guard covers
    Python sockets only, not WebView2.
    """
    global _net_cache
    with _net_lock:
        at, value = _net_cache
        if time.monotonic() - at < 2.0:
            return value
    count = 0
    try:
        import psutil

        me = psutil.Process()
        procs = [me]
        with contextlib.suppress(psutil.Error):
            procs.extend(me.children(recursive=True))
        for proc in procs:
            try:
                conns = proc.net_connections(kind="inet")
            except (psutil.Error, OSError):
                continue
            count += sum(1 for c in conns if c.raddr and not _is_loopback(c.raddr.ip))
    except Exception as exc:  # mesure de confort, jamais bloquante / comfort measure, never blocking
        log.warning("comptage réseau impossible / network count failed: %s", type(exc).__name__)
    with _net_lock:
        _net_cache = (time.monotonic(), count)
    return count


def network_status() -> dict:
    """§6 Status.network : garde active, tentatives bloquées, connexions sortantes, autorisations / network block."""
    g = netguard.status()
    return {"guard": bool(g.get("installed")), "blocked": int(g.get("blocked") or 0),
            "outbound": outbound_connections(), "allowed_sessions": int(g.get("allowed_sessions") or 0)}


def _fraction(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or \
            not 0.0 <= float(value) <= 1.0:
        raise ValueError("fraction 0..1 attendue / 0..1 fraction expected")
    return float(value)


def parse_evaluation(raw: object) -> dict:
    """Valide une mesure au format du contrat C4 et rend exactement ses champs (ValueError sinon) / validates a C4
    measurement and returns exactly its fields (ValueError otherwise).

    `passage` : un passage sensible compte comme trouvé s'il porte au moins un signalement, même de mauvaise catégorie ;
    `category` : la bonne catégorie RGPD (F1 micro et macro). Toutes les valeurs sont des fractions 0..1.
    passage = at least one flag on a sensitive passage; category = the right GDPR category.
    """
    if not isinstance(raw, dict):
        raise ValueError("objet attendu / object expected")
    passage, category = raw.get("passage"), raw.get("category")
    if not isinstance(passage, dict) or not isinstance(category, dict):
        raise ValueError("passage et category attendus / passage and category expected")
    date, prompt, count = raw.get("date"), raw.get("prompt_version"), raw.get("corpus_passages")
    if not isinstance(date, str) or not date or not isinstance(prompt, str) or not prompt:
        raise ValueError("date et prompt_version attendus / date and prompt_version expected")
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise ValueError("corpus_passages attendu / corpus_passages expected")
    return {
        "date": date[:32], "prompt_version": prompt[:64], "corpus_passages": count,
        "passage": {k: _fraction(passage.get(k)) for k in ("precision", "recall", "f1", "fp_rate_negatives")},
        "category": {k: _fraction(category.get(k)) for k in ("micro_f1", "macro_f1")},
        "negatives_mask_recommended_rate": _fraction(raw.get("negatives_mask_recommended_rate")),
    }


def latest_evaluation() -> dict | None:
    """§6 Status.evaluation (contrat C4) : la mesure publiée du second niveau lue dans `src/gardien/evaluation.json`,
    embarqué dans l'exécutable, ou None si le fichier manque ou n'a pas la forme attendue (rien n'est inventé) ;
    mémorisée pour la vie du processus. Status.evaluation (C4): the published second-level measurement from the bundled
    `evaluation.json`, or None when missing or malformed (nothing is made up); cached for the process lifetime."""
    if "value" in _eval_cache:
        return copy.deepcopy(_eval_cache["value"])
    value = None
    try:
        value = parse_evaluation(json.loads(EVALUATION_FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        value = None
    except (OSError, ValueError, TypeError) as exc:
        log.warning("evaluation.json ignoré / ignored: %s", type(exc).__name__)
        value = None
    _eval_cache["value"] = value
    return copy.deepcopy(value)
