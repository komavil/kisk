# SPDX-License-Identifier: AGPL-3.0-or-later
"""NAS et partages SMB / NFS comme supports de l'inventaire.

  adresses.py   contrôle et résolution de l'adresse d'un NAS (une fois, puis connexion à l'IP retenue)
  smb.py        SMB 2/3 en lecture seule (smbprotocol, bas niveau) : partages (srvsvc), place, parcours
  nfs.py        exports (RPC portmapper + MOUNT) et parcours NFS v3 / v4 (libnfs), sans montage
  collecteur.py processus séparé et borné (mémoire, durée) qui parle au NAS et rend des lignes JSON
  service.py    base, file des relevés, planification, relevé intermédiaire puis remplacement en une transaction
  routes.py     API /api/v1/nas
"""
