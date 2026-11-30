"""Chiffrement au repos par DPAPI (Windows) / encryption at rest with DPAPI (Windows).

Les documents de la bibliothèque sont chiffrés avec la clé de la session Windows de l'utilisateur
(CryptProtectData, portée utilisateur) : un autre compte de l'ordinateur, ou le disque branché ailleurs, ne peut
pas les lire. Aucun mot de passe à retenir. RGPD art. 32 (sécurité du traitement).
Library documents are encrypted with the user's Windows session key (CryptProtectData, user scope): another
account on the computer, or the disk plugged in elsewhere, cannot read them. No password to remember. GDPR Art. 32.

Hors Windows (tests, développement), un repli explicite garde les octets tels quels et `available()` le dit.
Outside Windows (tests, development), an explicit fallback keeps bytes as they are and `available()` says so.
"""

from __future__ import annotations

import ctypes
import sys

_ENTROPY = b"GardienRGPD-Local/1"  # sel d'application, pas un secret / application salt, not a secret
_MAGIC = b"GRD1"  # en-tête de nos blobs / header of our blobs
_PLAIN = b"GRD0"  # repli sans DPAPI / fallback without DPAPI


if sys.platform == "win32":
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CRYPTPROTECT_UI_FORBIDDEN = 0x1

    _crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob),
                                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                                            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                            ctypes.POINTER(_Blob)]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _to_blob(data: bytes) -> tuple[_Blob, ctypes.Array]:
        buf = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _from_blob(blob: _Blob) -> bytes:
        try:
            return ctypes.string_at(blob.pbData, blob.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))

    def _protect(data: bytes) -> bytes:
        src, _keep = _to_blob(data)
        ent, _keep2 = _to_blob(_ENTROPY)
        out = _Blob()
        if not _crypt32.CryptProtectData(ctypes.byref(src), "GardienRGPD", ctypes.byref(ent), None, None,
                                         _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise OSError(ctypes.get_last_error(), "CryptProtectData")
        return _from_blob(out)

    def _unprotect(data: bytes) -> bytes:
        src, _keep = _to_blob(data)
        ent, _keep2 = _to_blob(_ENTROPY)
        out = _Blob()
        if not _crypt32.CryptUnprotectData(ctypes.byref(src), None, ctypes.byref(ent), None, None,
                                           _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise OSError(ctypes.get_last_error(), "CryptUnprotectData")
        return _from_blob(out)


def available() -> bool:
    return sys.platform == "win32"


def protect(data: bytes) -> bytes:
    """Chiffre pour l'utilisateur courant / encrypt for the current user."""
    if available():
        return _MAGIC + _protect(data)
    return _PLAIN + data


def unprotect(blob: bytes) -> bytes:
    """Déchiffre un blob produit par `protect` / decrypt a blob made by `protect`.

    Un blob en clair (`GRD0`) n'est accepté que là où DPAPI manque (tests, développement) : sous Windows, `protect`
    n'en écrit jamais, donc un tel fichier a été posé par quelqu'un d'autre (contenu substitué) et il est refusé
    (ValueError). A plain `GRD0` blob is only accepted where DPAPI is missing: under Windows `protect` never writes
    one, so such a file was planted by someone else and is refused (ValueError).
    """
    head, body = blob[:4], blob[4:]
    if head == _MAGIC:
        if not available():
            raise OSError("blob DPAPI illisible hors Windows / DPAPI blob unreadable outside Windows")
        return _unprotect(body)
    if head == _PLAIN:
        if available():
            raise ValueError("blob non chiffré refusé sous DPAPI / unencrypted blob refused under DPAPI")
        return body
    raise ValueError("blob inconnu / unknown blob")
