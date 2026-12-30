#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Essais des NAS contre de VRAIS serveurs Samba, rpcbind et NFS-Ganesha, sans rien installer ni toucher au réseau : les
# paquets Debian sont extraits dans un dossier de travail, les serveurs tournent dans un espace de noms privé
# (utilisateur, montages, processus, réseau : boucle locale seulement) et meurent avec le script.
#   tests/nas-reel/lancer.sh [dossier de travail]          (Debian 13 ; unshare, subuid/subgid, libnfs14)
set -euo pipefail
ici=$(cd "$(dirname "$0")" && pwd)
travail=${1:-${TMPDIR:-/tmp}/kisk-nas-reel}
py=${PYTHON:-$ici/../../.venv/bin/python}
export PATH=$PATH:/usr/sbin:/sbin
mkdir -p "$travail/debs" "$travail/racine"
if [ ! -e "$travail/racine/usr/sbin/smbd" ]; then
  mapfile -t paquets < <(apt-get -s install --no-install-recommends samba nfs-ganesha nfs-ganesha-mem rpcbind 2>/dev/null \
    | awk '/^Inst/{print $2}')
  (cd "$travail/debs" && apt-get download "${paquets[@]}")
  for d in "$travail"/debs/*.deb; do dpkg -x "$d" "$travail/racine"; done
fi
exec timeout "${DELAI:-600}" unshare -r --map-auto -mnp --kill-child --fork --mount-proc \
  "$ici/serveurs.sh" "$travail" "$py" "$ici"
