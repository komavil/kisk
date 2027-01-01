#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Réglages de l'image de l'appli kisk, exécutés dans la racine de construction (chroot, socle dessous) par
# build-appli.sh. Usage : configurer-systeme.sh <version>
# Tout ce qui est écrit ici part dans l'image de l'appli : seulement des fichiers à elle. Les fichiers du socle qu'elle
# remplace sont ceux de socle/repris ; nom, fuseau, réseau et /etc/hosts viennent de la configuration signée, appliquée
# à chaque démarrage (kisk-socle-config). Comptes : sysusers.d/kisk.conf (service kisk, uid/gid 972, sans shell ni
# mot de passe).
set -e
V="$1"
chown -R root:root /usr/lib/kisk /usr/lib/kisk-socle /etc/nftables.conf
chmod -R u=rwX,go=rX /usr/lib/kisk /usr/lib/kisk-socle
chmod 644 /etc/nftables.conf
systemd-sysusers /usr/lib/sysusers.d/kisk.conf
# état de l'appli (persistant : disque de données, SOCLE_PERSISTE) ; droits remis à chaque démarrage par kisk-premier
mkdir -p /etc/kisk /var/lib/kisk /var/lib/kisk-coupure
chmod 700 /etc/kisk /var/lib/kisk-coupure
chmod 755 /var/lib/kisk
# unités communes (service, moteur root, configuration, coupure sur faille) fabriquées par ksocle : la commande rend celles à activer
UNITES="$(kisk-ctl unites /etc/systemd/system)"
systemctl enable $UNITES nftables.service
chown root:root /etc/systemd/system/kisk*
chmod 644 /etc/systemd/system/kisk*.service /etc/systemd/system/kisk*.path /etc/systemd/system/kisk*.timer
# bannière : /etc/issue minimal, le détail (adresse, empreinte, compte, code de premier accès, secours) est écrit par
# kisk-premier dans /etc/issue.d/kisk.issue
# sans numéro de version : /etc n'est pas remplacé par la voie « services », un fichier changé ici l'écarterait à chaque version
printf '\nkisk \\l\n' > /etc/issue
mkdir -p /etc/issue.d
printf '\nInterface : https://\\4/\n\n' > /etc/issue.d/kisk.issue
echo "$V" > /usr/lib/kisk/VERSION
