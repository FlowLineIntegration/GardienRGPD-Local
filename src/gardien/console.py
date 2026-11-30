"""Sortie de console lisible sur toute console Windows / console output readable on any Windows console (C21).

Une sortie standard redirigée vers un fichier ou un tube s'écrit dans l'encodage de la console (cp1252 ici), qui
ignore l'espace fine insécable des textes français (U+202F). Sans précaution, écrire un tel caractère lève une
exception ; avec l'échappement de Python (« backslashreplace »), la personne lit `\\u202f` au milieu d'une phrase.
Le gestionnaire « gardien_console » ne sert qu'aux caractères que l'encodage ne sait pas écrire : une espace
typographique (U+202F, U+00A0, U+2007, U+2009 ; cp1252 garde U+00A0) devient une espace ordinaire, tout autre
caractère un échappement, comme avant. Une console interactive et un flux UTF-8 savent tout écrire : le gestionnaire
n'y sert jamais, leur sortie ne change pas.
A standard stream redirected to a file or a pipe is written in the console encoding (cp1252 here), which lacks the
narrow no-break space of French text (U+202F). Without care, writing it raises; with Python's "backslashreplace",
the reader sees `\\u202f` in the middle of a sentence. The "gardien_console" handler only runs for characters the
encoding cannot write: a typographic space becomes an ordinary space (cp1252 keeps U+00A0), anything else a backslash
escape, as before. An interactive console and a UTF-8 stream can write everything: the handler never runs there,
their output is unchanged.

Aucun effet de bord à l'import : le gestionnaire est enregistré par `register()` (appelé par `safe_streams()`).
No import-time side effect: the handler is registered by `register()` (called by `safe_streams()`).
"""

from __future__ import annotations

import codecs
import contextlib
import os
import sys

HANDLER = "gardien_console"
# Espaces typographiques écrites comme une espace ordinaire / typographic spaces written as an ordinary space.
SPACES = frozenset({0x202F, 0x00A0, 0x2007, 0x2009})


def console_errors(exc: UnicodeError) -> tuple[str, int]:
    """Gestionnaire d'erreurs d'encodage : espace typographique → espace, autre caractère → échappement.

    Encoding error handler: typographic space → space, any other character → backslash escape (as
    "backslashreplace"). Decoding errors are not ours: raised again.
    """
    if not isinstance(exc, UnicodeEncodeError):
        raise exc
    out = []
    for ch in exc.object[exc.start:exc.end]:
        out.append(" " if ord(ch) in SPACES else ch.encode("ascii", "backslashreplace").decode("ascii"))
    return "".join(out), exc.end


def register() -> str:
    """Enregistre le gestionnaire (idempotent), rend son nom / registers the handler (idempotent), returns its name."""
    codecs.register_error(HANDLER, console_errors)
    return HANDLER


def safe_streams() -> None:
    """Sorties standard et d'erreur : jamais d'exception à l'écriture, espaces lisibles / never crash on output.

    Un flux absent (exécutable fenêtré) devient le périphérique nul ; un flux présent garde son encodage et prend le
    gestionnaire « gardien_console ».
    A missing stream (windowed executable) becomes the null device; a present stream keeps its encoding and gets the
    "gardien_console" handler.
    """
    name = register()
    for attr in ("stdout", "stderr"):
        stream = getattr(sys, attr)
        if stream is None:
            setattr(sys, attr, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115 - vit tout le processus
        elif hasattr(stream, "reconfigure"):
            with contextlib.suppress(Exception):
                stream.reconfigure(errors=name)
