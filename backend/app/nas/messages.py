# SPDX-License-Identifier: AGPL-3.0-or-later
"""Messages des NAS (clé -> français, anglais), même forme que ceux du socle : {"detail", "key"}."""

MESSAGES: dict[str, tuple[str, str]] = {
    "nas.inconnu": ("NAS inconnu.", "Unknown NAS."),
    "nas.adresse": ("Adresse du NAS : nom DNS ou adresse IP, sans « http:// » ni chemin.",
                    "NAS address: DNS name or IP address, without \"http://\" or a path."),
    "nas.adresse_interdite": ("Adresse refusée ({ip}) : boucle locale, lien local, multidiffusion ou réservée.",
                              "Address refused ({ip}): loopback, link-local, multicast or reserved."),
    "nas.adresse_prise": ("Un NAS a déjà cette adresse ({support}).", "A NAS already has this address ({support})."),
    "nas.dns": ("Nom introuvable dans le DNS : {hote}.", "Name not found in DNS: {hote}."),
    "nas.proto": ("Choisir au moins un protocole : SMB ou NFS.", "Choose at least one protocol: SMB or NFS."),
    "nas.champ": ("Valeur refusée : {champ}.", "Value refused: {champ}."),
    "nas.mdp_ressaisir": ("L'adresse, le port ou le compte change : ressaisir le mot de passe SMB (l'ancien n'est "
                          "jamais envoyé à un autre serveur).",
                          "The address, port or account changes: enter the SMB password again (the old one is never "
                          "sent to another server)."),
    "nas.injoignable": ("NAS injoignable sur le port {port}/TCP : vérifier l'adresse, le pare-feu et le service.",
                        "NAS unreachable on port {port}/TCP: check the address, the firewall and the service."),
    "nas.coupure": ("Connexion au NAS perdue ou sans réponse.", "Connection to the NAS lost or not answering."),
    "nas.reponse": ("Réponse invalide du NAS : lecture arrêtée.", "Invalid answer from the NAS: reading stopped."),
    "nas.identite_inconnue": ("Premier contact avec ce serveur : comparer puis approuver son identité ({identite}). Le "
                              "mot de passe n'a pas été envoyé.",
                              "First contact with this server: check then approve its identity ({identite}). The "
                              "password has not been sent."),
    "nas.identite_differente": ("L'identité du serveur a changé ({identite} au lieu de {attendue}) : rien n'a été "
                                "envoyé. L'approuver seulement si le NAS a été remplacé ou réinstallé.",
                                "The server identity has changed ({identite} instead of {attendue}): nothing was "
                                "sent. Approve it only if the NAS was replaced or reinstalled."),
    "nas.identite_perimee": ("Cette identité n'est pas la dernière vue : relancer la liste des partages.",
                             "This identity is not the last one seen: list the shares again."),
    "nas.smb_auth": ("Compte ou mot de passe SMB refusé par le NAS.", "SMB account or password rejected by the NAS."),
    "nas.smb_invite": ("Le NAS n'a ouvert qu'une session invité (ni signée ni chiffrée) : vérifier le compte, ou "
                       "l'effacer pour un accès invité.",
                       "The NAS only opened a guest session (neither signed nor encrypted): check the account, or "
                       "clear it for guest access."),
    "nas.smb_version": ("Le NAS ne propose pas SMB 2 ou 3 (SMB 1 est refusé).",
                        "The NAS does not offer SMB 2 or 3 (SMB 1 is refused)."),
    "nas.smb_statut": ("Le NAS a répondu par l'erreur SMB {code}.", "The NAS answered with SMB error {code}."),
    "nas.refuse": ("Accès refusé : {objet}.", "Access denied: {objet}."),
    "nas.absent": ("Introuvable sur le NAS : {objet}.", "Not found on the NAS: {objet}."),
    "nas.lien": ("Lien : jamais suivi.", "Link: never followed."),
    "nas.nfs_refuse": ("Accès NFS refusé à {objet}. kisk utilise un port source au-dessus de 1023 : autoriser son "
                       "adresse et poser l'option « insecure » sur l'export (Linux, TrueNAS : « Allow non-root "
                       "mount »), ou inventorier ce partage avec le scanner.",
                       "NFS access denied to {objet}. kisk uses a source port above 1023: allow its address and set "
                       "the \"insecure\" option on the export (Linux; TrueNAS: \"Allow non-root mount\"), or inventory "
                       "this share with the scanner."),
    "nas.nfs_service": ("Le NAS n'annonce pas ce service NFS (programme {prog}, version {version}).",
                        "The NAS does not announce this NFS service (program {prog}, version {version})."),
    "nas.nfs_refus_rpc": ("Le NAS refuse les appels RPC de kisk.", "The NAS rejects RPC calls from kisk."),
    "nas.nfs_erreur": ("Erreur NFS : {detail}", "NFS error: {detail}"),
    "nas.libnfs": ("Bibliothèque libnfs absente ou inutilisable sur le serveur kisk.",
                   "libnfs library missing or unusable on the kisk server."),
    "nas.memoire": ("Dossier trop gros pour la mémoire réservée au relevé : l'exclure ou utiliser le scanner.",
                    "Folder too large for the memory reserved for the inventory: exclude it or use the scanner."),
    "nas.mdp_illisible": ("Le mot de passe SMB enregistré n'est plus lisible (clé de la machine changée ?) : le "
                          "ressaisir. Rien n'a été envoyé.",
                          "The stored SMB password can no longer be read (machine key changed?): enter it again. "
                          "Nothing was sent."),
    "nas.place": ("Pas assez de place libre sur le disque de données de kisk pour ce relevé.",
                  "Not enough free space on the kisk data disk for this inventory."),
    "nas.volume": ("Index trop volumineux pour ce partage : exclure des dossiers, ou réduire la profondeur ou le nombre "
                   "d'éléments.",
                   "Index too large for this share: exclude folders, or reduce the depth or the number of entries."),
    "nas.interne": ("Le relevé s'est arrêté de façon inattendue.", "The inventory stopped unexpectedly."),
    "nas.stockage": ("Écriture impossible sur le disque de données de kisk (place ?).",
                     "Cannot write to the kisk data disk (space?)."),
    "nas.delai": ("Le NAS n'a pas fini de répondre dans le temps prévu.", "The NAS did not finish answering in time."),
    "nas.enregistrement": ("Un relevé est en cours d'enregistrement : réessayer dans une minute.",
                           "An inventory is being saved: try again in a minute."),
    "nas.occupe": ("Une lecture de ce NAS est déjà en cours.", "This NAS is already being read."),
    "nas.interrompu": ("Relevé interrompu : arrêt de kisk ou connexion du NAS modifiée.", "Inventory interrupted: kisk stopped or the NAS connection was changed."),
    "nas.aucun_partage": ("Aucun partage à inventorier : en cocher au moins un.",
                          "No share to inventory: tick at least one."),
    "nas.partage_inconnu": ("Partage inconnu sur ce NAS.", "Unknown share on this NAS."),
    "nas.partage_scanner": ("Partage connu seulement par le scanner : relancer le scanner, ou déclarer le protocole "
                            "du NAS et lister ses partages.",
                            "Share only known through the scanner: run the scanner again, or declare the NAS protocol "
                            "and list its shares."),
}
