#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Dans l'espace de noms privé créé par lancer.sh : serveurs sur 127.0.0.1, puis les essais avec un compte ordinaire.
set -euo pipefail
travail=$1 py=$2 ici=$3
umask 022
ip link set lo up
mount -t overlay overlay -o "lowerdir=$travail/racine/usr:/usr" /usr
for d in /run /var/lib /var/cache /var/log /srv; do mount -t tmpfs -o mode=755 t "$d"; done
mkdir -p /run/samba /run/rpcbind /run/ganesha /var/lib/samba/private /var/lib/nfs/ganesha /var/cache/samba \
  /var/log/samba /var/log/ganesha /srv/smb/docs/sous /srv/smb/@Recycle /srv/smb/ferme /srv/smb/gros
echo bonjour > /srv/smb/docs/a.txt
echo x > "/srv/smb/docs/sous/été.pdf"
echo x > /srv/smb/@Recycle/vieux.txt
head -c 5000 /dev/zero > /srv/smb/film.mkv
touch -d @1600000000 /srv/smb/film.mkv
ln -s /etc /srv/smb/lien-dehors
ln -s docs /srv/smb/lien-dedans
(cd /srv/smb/gros && seq -f 'f%05g.bin' 3000 | xargs touch)
chmod 700 /srv/smb/ferme
id=$(id -un 65534 2>/dev/null || echo nobody)
cat > /run/smb.conf <<F
[global]
 workgroup = TEST
 netbios name = NASTEST
 log file = /var/log/samba/log
 map to guest = Bad User
 guest account = $id
 server min protocol = SMB2
[commun]
 path = /srv/smb
 comment = Dossier commun
 guest ok = yes
 read only = yes
 msdfs root = yes
[prive]
 path = /srv/smb
 comment = Réservé
 valid users = daemon
[interdit]
 path = /srv/smb
 valid users = root
[cache$]
 path = /srv/smb
 valid users = daemon
F
ln -s 'msdfs:127.0.0.1\prive' /srv/smb/renvoi-dfs
cat > /run/ganesha.conf <<F
NFS_CORE_PARAM { Protocols = 3,4; mount_path_pseudo = false; Enable_NLM = false; Enable_RQUOTA = false;
  Enable_UDP = false; allow_set_io_flusher_fail = true; }
NFSv4 { Graceless = true; RecoveryBackend = fs; }
EXPORT { Export_Id = 1; Path = /srv/partage; Pseudo = /export/partage; Access_Type = RW; Squash = None; FSAL { Name = MEM; } }
EXPORT { Export_Id = 2; Path = /srv/reserve; Pseudo = /reserve; Access_Type = RW; Squash = None; PrivilegedPort = true;
  FSAL { Name = MEM; } }
F
export LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu/samba
printf 'motdepasse\nmotdepasse\n' | smbpasswd -c /run/smb.conf -s -a daemon >/dev/null
smbd -s /run/smb.conf -D
rpcbind
ganesha.nfsd -f /run/ganesha.conf -L /var/log/ganesha/log -p /run/ganesha.pid
unset LD_LIBRARY_PATH
for _ in $(seq 60); do rpcinfo -p 127.0.0.1 2>/dev/null | grep -q mountd && break; sleep 0.5; done
export KISK_NAS_ADRESSES_LOCALES=1 KISK_NAS_REEL=1 PYTHONDONTWRITEBYTECODE=1
# compte ordinaire : port source > 1023, comme le conteneur (seul droit gardé : lire le dépôt d'un dossier privé)
# SCRIPT=fichier.py : lancer ce script au lieu des tests (mise au point)
# shellcheck disable=SC2086
exec setpriv --reuid 1 --regid 1 --clear-groups --inh-caps=-all,+dac_read_search --ambient-caps=-all,+dac_read_search \
  env HOME=/tmp TMPDIR=/dev/shm "$py" ${SCRIPT:--m pytest -q -p no:cacheprovider -rs $ici/../test_nas_reel.py}
