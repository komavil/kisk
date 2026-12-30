# SPDX-License-Identifier: AGPL-3.0-or-later
"""Erreur lisible d'un accès à un NAS : clé de message (nas/messages.py) et paramètres, jamais d'exception brute."""
from __future__ import annotations


def propre(v, n: int = 200) -> str:
    """Texte venu du réseau, sans caractère de contrôle, borné."""
    return "".join(c if c.isprintable() else "?" for c in str(v))[:n]


class ErreurNas(Exception):
    """`fatale` : connexion perdue ou refusée, le relevé en cours ne remplace rien. `passagere` : nouvel essai utile."""

    def __init__(self, cle: str, passagere: bool = False, **params):
        super().__init__(cle)
        self.cle = cle
        self.passagere = passagere
        self.params = {k: v if isinstance(v, int) else propre(v) for k, v in params.items()}
