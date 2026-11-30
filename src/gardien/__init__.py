"""Gardien RGPD Local / GDPR Guardian Local.

Masquer les identifiants (pseudonymisation) et évaluer le risque RGPD de ses documents, sur son ordinateur : premier
niveau déterministe (GDPRGuardian), second niveau « de sens » par un modèle local (Olala mini, OVHcloud). Une garde
réseau, installée dans chaque processus Python de l'application, refuse les connexions et les résolutions de nom vers
l'extérieur ; seule exception : le téléchargement unique du modèle, à la demande de l'utilisateur. Elle ne couvre pas
le code natif : llama-server, lancé hors ligne et à l'écoute de 127.0.0.1 seulement, et WebView2, composant de Windows
qui a son propre trafic, sans accès aux documents (la page de l'interface ne joint que 127.0.0.1). Claude, s'il est
connecté, n'est pas une exception de la garde : c'est Claude Desktop, un autre programme, qui envoie chez Anthropic
la version protégée qu'il lit.
Mask identifiers (pseudonymisation) and assess the GDPR risk of your documents, on your computer: deterministic first
level (GDPRGuardian), meaning-based second level by a local model (Olala mini, OVHcloud). A network guard, installed
in every Python process of the application, refuses outbound connections and name lookups; the only exception is the
one-time, user-requested model download. It does not cover native code: llama-server, started offline and listening
on 127.0.0.1 only, and WebView2, a Windows component with its own traffic and no access to the documents (the
interface page can only reach 127.0.0.1). Claude, when connected, is not an exception of the guard: Claude Desktop,
another program, sends the protected version it reads to Anthropic.
"""

__version__ = "1.0.0"
APP_NAME = "Gardien RGPD Local"
APP_NAME_EN = "GDPR Guardian Local"
