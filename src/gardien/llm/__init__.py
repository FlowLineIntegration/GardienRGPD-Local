"""Second niveau « de sens » : modèle local Olala mini / meaning-based second level: local Olala mini model.

- `runtime` : processus llama-server (fork d'OVHai), un seul par poste, partagé entre l'interface et le MCP.
  llama-server process (OVHai fork), one per computer, shared by the UI and the MCP.
- `olala` : invite brute exacte du modèle et client `/completion` contraint par schéma JSON.
  exact raw prompt of the model and `/completion` client constrained by a JSON schema.
- `models` : fichiers du modèle (état, téléchargement reprenable et vérifié, import).
  model files (status, resumable verified download, import).

Aucun import lourd ici : chaque sous-module se charge à la demande.
No heavy import here: each submodule loads on demand.
"""

from __future__ import annotations

__all__ = ["models", "olala", "runtime"]
