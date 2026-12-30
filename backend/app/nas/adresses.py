# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adresse d'un NAS : même forme que les destinations de sauvegarde de ksocle (nom d'hôte ou IP, rien d'autre), puis
refus des adresses qui ne peuvent pas être un NAS et qui serviraient à viser le serveur kisk lui-même ou un service de
métadonnées (boucle locale, lien local, multidiffusion, non attribuée). Le nom est résolu UNE fois, toutes ses
adresses sont contrôlées, et la connexion va à l'IP retenue (pas de seconde résolution : rebond DNS sans effet)."""
from __future__ import annotations

import ipaddress
import os
import re
import socket

from .erreurs import ErreurNas

NOM_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,62})(?:\.[A-Za-z0-9_][A-Za-z0-9_-]{0,62})*\.?$")
NAT64 = ipaddress.ip_network("64:ff9b::/96")
NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")     # RFC 8215 : traduction locale, IPv4 à une place variable
# services de métadonnées des nuages hors lien local
METADONNEES = {ipaddress.ip_address(x) for x in ("fd00:ec2::254", "fd20:ce::254", "100.100.100.200", "168.63.129.16")}
SIX_VERS_4 = ipaddress.ip_network("2002::/16")


def locales_permises() -> bool:
    """KISK_NAS_ADRESSES_LOCALES=1 : développement et tests seulement (faux serveurs sur 127.0.0.1)."""
    return os.environ.get("KISK_NAS_ADRESSES_LOCALES", "") == "1"


def _reelle(ip):
    """Adresse IPv4 transportée dans une IPv6 (::ffff:a.b.c.d, ::a.b.c.d, NAT64, 6to4)."""
    if ip.version == 6:
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if ip in NAT64 or (int(ip) >> 32 == 0 and int(ip) > 1):
            return ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if ip in SIX_VERS_4:
            return ipaddress.ip_address((int(ip) >> 80) & 0xFFFFFFFF)
    return ip


def interdite(ip) -> bool:
    if locales_permises():
        return False
    r = _reelle(ip)
    if ip in METADONNEES or r in METADONNEES or (ip.version == 6 and ip in NAT64_LOCAL):
        return True
    return any(x.is_loopback or x.is_link_local or x.is_multicast or x.is_unspecified or x.is_reserved
               or x == ipaddress.ip_address("255.255.255.255") if x.version == 4 else
               x.is_loopback or x.is_link_local or x.is_multicast or x.is_unspecified for x in (ip, r))


def normaliser(texte) -> str:
    """Forme canonique d'une adresse saisie (sans connexion ni résolution) ; ErreurNas si elle est refusée."""
    if not isinstance(texte, str):
        raise ErreurNas("nas.adresse")
    h = texte.strip()
    nu = h[1:-1] if h.startswith("[") and h.endswith("]") else h
    try:
        ip = ipaddress.ip_address(nu)
    except ValueError:
        ip = None
    if ip is not None:
        if getattr(ip, "scope_id", None):
            raise ErreurNas("nas.adresse")
        if interdite(ip):
            raise ErreurNas("nas.adresse_interdite", ip=str(ip))
        return str(ip)
    # forme numérique que le résolveur du système lirait comme une IPv4 (« 2130706433 », « 0x7f.1 », « 127.1 »)
    if not NOM_RE.match(h) or re.fullmatch(r"(0[xX][0-9a-fA-F]*|[0-9]+)", h.rstrip(".").split(".")[-1]):
        raise ErreurNas("nas.adresse")
    h = h.rstrip(".").lower()
    if (h == "localhost" or h.endswith(".localhost")) and not locales_permises():
        raise ErreurNas("nas.adresse_interdite", ip=h)
    return h


def resoudre(adresse: str) -> str:
    """IP à laquelle se connecter. Une seule adresse interdite parmi les réponses du DNS suffit à refuser le nom."""
    h = normaliser(adresse)
    try:
        return str(ipaddress.ip_address(h))
    except ValueError:
        pass
    try:
        rep = socket.getaddrinfo(h, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ErreurNas("nas.dns", passagere=True, hote=h) from None
    ips = []
    for r in rep:
        ip = ipaddress.ip_address(r[4][0].split("%")[0])
        if interdite(ip):
            raise ErreurNas("nas.adresse_interdite", ip=str(ip))
        ips.append(ip)
    if not ips:
        raise ErreurNas("nas.dns", passagere=True, hote=h)
    return str(sorted(ips, key=lambda i: i.version)[0])        # IPv4 d'abord : la plupart des NAS
