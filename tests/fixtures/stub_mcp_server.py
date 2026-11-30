"""Serveur MCP de substitution pour tester `tools/smoke_mcp.py` / stand-in MCP server to test the smoke helper.

Mêmes noms d'outils que la SPEC § 8 ; `anonymize_text` passe par le vrai moteur GDPRGuardian, les autres outils
répondent des valeurs fixes. Ce n'est pas le serveur de l'application (src/gardien/mcp_server.py).
Same tool names as SPEC § 8; `anonymize_text` goes through the real GDPRGuardian engine, the other tools return fixed
values. This is not the application's server.
"""

from __future__ import annotations

import multiprocessing

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, openWorldHint=False)


def build() -> MCPServer:
    server = MCPServer("gardien-rgpd-local", version="0.0.0-stub", instructions="Stub server for tests.")

    @server.tool(annotations=WRITE)
    def anonymize_file(path: str) -> dict:
        """Stub."""
        return {"document_id": "d_stub", "status": "ready"}

    @server.tool(annotations=READ_ONLY)
    def get_anonymized(document_id: str, page: int = 1) -> dict:
        """Stub."""
        return {"document_id": document_id, "page": page}

    @server.tool(annotations=READ_ONLY)
    def anonymize_text(text: str) -> dict:
        """Anonymise with the real engine."""
        from gdprguardian import Anonymizer

        result = Anonymizer(mode="fort").anonymize(text)
        return {"text": result.text, "identifiers": result.report.get("entities", {})}

    @server.tool(annotations=WRITE)
    def assess_gdpr_risk(document_id: str, wait_s: int = 60) -> dict:
        """Stub."""
        return {"status": "unavailable"}

    @server.tool(annotations=WRITE)
    def mask_sensitive(document_id: str, policy: str = "recommended") -> dict:
        """Stub."""
        return {"counts": {}}

    @server.tool(annotations=READ_ONLY)
    def list_documents(query: str = "", limit: int = 20) -> list[dict]:
        """Stub."""
        return []

    @server.tool(annotations=READ_ONLY)
    def guardian_status() -> dict:
        """Stub."""
        from gardien import netguard

        return {"network": netguard.status(), "app": "stub"}

    return server


def main() -> None:
    from gardien import netguard

    netguard.install()
    build().run()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
