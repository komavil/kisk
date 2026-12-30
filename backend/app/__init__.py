"""kisk. Bibliothèque commune ksocle (administration, sauvegarde .kbak, destinations, TOTP / QR, composant Ports) :
copie figée par ksocle/tools/integrer.py dans _vendor/, prioritaire sur toute autre copie installée."""
import os as _os
import sys as _sys

_VENDOR = _os.path.join(_os.path.dirname(__file__), "_vendor")
if _os.path.isdir(_VENDOR) and _VENDOR not in _sys.path:
    _sys.path.insert(0, _VENDOR)
PROFIL_KSOCLE = "local"

# Fichiers temporaires de SQLite (jusqu'à plusieurs centaines de Mio quand un gros relevé en remplace un autre) sur le
# disque de données : le /tmp du conteneur ne fait que 64 Mio, celui de l'appliance est en mémoire. SQLite lit cette
# variable au chargement du module sqlite3 ; <données>/releves est créé par db.init et vidé au démarrage.
_os.environ.setdefault("SQLITE_TMPDIR", _os.path.join(_os.environ.get("KISK_DATA", "/data"), "releves"))
