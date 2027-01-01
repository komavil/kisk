# kisk — contrat d'API (2026-12-26)

Backend FastAPI (`backend/app/`), SPA statique servie par le même processus depuis `backend/app/static/`. JSON UTF-8,
tailles en octets, dates ISO 8601 (heure locale). L'API est versionnée sous **`/api/v1/`** ; les chemins
1.x (`/api/disks`, `/api/search`, `/api/ingest`, `/api/config`, `/api/acces/*`, `/api/maj`…) restent servis **pendant
la version 1.5** avec l'en-tête `Deprecation: true`, puis disparaîtront. Le module d'administration commun (accès,
audit, configuration, alertes, mises à jour, système), vient de la bibliothèque commune ksocle
(`ksocle.admin`, copie figée `backend/app/_vendor/`, écrans servis sous `/socle/`) ; ses comptes, réglages et journal sont dans `<données>/socle.sqlite` (l'inventaire
reste dans `<données>/kisk.sqlite`).

## Identités et rôles
Sans identité : 401 sur `/api/*` sauf les routes publiques : `/api/v1/health`, `/api/v1/ingest` (jeton Bearer
`KISK_TOKEN` propre, sans en-tête CSRF), `/api/v1/scanner/kisk-scan.py` et `.ps1`, `/api/v1/auth/*`,
`/api/v1/setup/*`, `/api/v1/about` (et leurs alias 1.x). L'interface (`/`, fichiers statiques) est publique.
Rôles emboîtés **reader ⊂ operator ⊂ admin** :
- `reader` : toute lecture (GET) hors `access`, `config` et `alerts` : disques, arborescence, recherche, étiquettes,
  réglages, système, mises à jour, audit, ports ;
- `operator` : en plus, modifier la fiche d'un disque (`PATCH /api/v1/disks/{id}`), lister et inventorier les partages
  d'un NAS déclaré (`/api/v1/inventory/*`), lancer une vérification des
  mises à jour, acquitter un problème d'alerte ;
- `admin` : tout, dont supprimer un disque, déclarer un NAS et ses identifiants (`/api/v1/nas`), `/api/v1/access/*`, `/api/v1/config/*`, `/api/v1/alerts`, les écritures
  de réglages.

Identités :
- **passerelle** : en-tête secret `X-Kisk-Cle` posé par un reverse-proxy SSO -> `admin`, nom = `Remote-User` ;
- **local** : comptes locaux (toujours actifs, secours), rôle par compte, TOTP **facultatif** par compte ;
- **oidc** (Keycloak) et **ad** (Active Directory, LDAPS/StartTLS) : rôle déduit des groupes
  (`groupes_admin`, `groupes_operateur`, `groupes_lecture`). Groupe AD : nom de compte (`sAMAccountName`) ou DN,
  relu toutes les 15 min ; session OIDC de 4 h au plus ;
- **jeton d'API** : `Authorization: Bearer kisk_<…>` (rôle et expiration fixés à la création ; pas d'en-tête CSRF).

Session = cookie `kisk_session` (HttpOnly, SameSite=Strict, Secure en https). Toute requête qui modifie
(PUT/POST/PATCH/DELETE) avec cookie exige `X-Requested-With: kisk` (anti-CSRF).
Corps d'une requête : 1 Mio au plus (413 `corps.trop_grand`), sauf les envois de fichiers et les rapports des scanners.
Langue des réponses : en-tête `X-Langue` (fr|en) envoyé par l'interface (langue du navigateur), sinon
`Accept-Language`, sinon `KISK_LANGUE` (défaut anglais). Erreurs du socle : `{"detail": "texte traduit", "key":
"clé.stable"}` ; une action destructive sans réauthentification récente répond 401 `auth.reauth`. Erreurs de
l'inventaire : `{"detail": "message en français"}`, traduit par l'interface (`static/i18n.js`, couverture vérifiée par
`tests/test_i18n.py`).

## Reprise d'une base 1.4
Au premier démarrage de la 1.5, une seule fois : comptes locaux de `kisk.sqlite` (`comptes_locaux`, TOTP conservé,
rôle admin) et réglages `acces_oidc` / `acces_ad` (avec `groupes_operateur` vide) copiés dans `socle.sqlite` ; le
code d'installation 1.x (`secrets/code-installation`) est effacé. Les secrets (`session.key`, `oidc-client-secret`,
`ad-liaison`) restent dans `<données>/secrets/`. Les tables 1.x restent en place (retour arrière possible) ;
disques, partitions, fichiers et scans ne sont pas touchés.

## Inventaire (kisk)
| Méthode | Route v1 | Alias 1.x | Rôle |
|---|---|---|---|
| GET | `/api/v1/health` | `/api/health` | public : `{"ok":true,"version":"0.0.1-alpha"}` |
| GET | `/api/v1/instance` | `/api/config` | reader : `{"url":"https://kisk.example.com","version":"0.0.1-alpha"}` |
| GET | `/api/v1/stats` | `/api/stats` | reader : `{"disks":12,"files":1234567,"bytes":…,"capacity":…,"last_scan":"…","nas":2,"shares":9,"shares_inventoried":4,"kinds":[{"kind":"hdd","count":8,"files":…,"bytes":…}],"categories":[…],"recent_scans":[{scan + disk_code, disk_name}]}` |
| GET | `/api/v1/disks?q=&tag=&kind=` | `/api/disks` | reader : liste de Disk (sans partitions/scans), tri par code |
| GET | `/api/v1/disks/{id}` | `/api/disks/{id}` | reader : Disk complet |
| PATCH | `/api/v1/disks/{id}` | `/api/disks/{id}` | operator ; corps partiel : `name, location, notes, tags, color, kind` -> Disk ; audit `disk.update` (notes masquées) |
| DELETE | `/api/v1/disks/{id}` | `/api/disks/{id}` | admin ; supprime le disque et son index -> `{"ok":true}` ; audit `disk.delete` |
| GET | `/api/v1/disks/{id}/tree?partition={pid}&path=/&limit=2000&offset=0` | `/api/disks/{id}/tree` | reader : `{"path":"/","parent":null,"partition_id":5,"entries":[Entrée…],"total":120}` dossiers d'abord, puis nom ; par pages, `limit` de 5000 au plus |
| GET | `/api/v1/disks/{id}/top?n=10` | `/api/disks/{id}/top` | reader : plus gros dossiers de 1er niveau par partition |
| GET | `/api/v1/disks/{id}/qr.svg?size=4&partition=` | `/api/disks/{id}/qr.svg` | reader : QR code SVG (viewBox, noir sur transparent) de `{KISK_URL}/#/disques/{id}?tab=contenu` (`&partition={pid}` pour un partage) |
| GET | `/api/v1/search?q=&disk=&partition=&category=&kind=&limit=200&offset=0` | `/api/search` | reader : `{"total":N,"items":[Entrée…]}` (sous-chaîne du nom, insensible à la casse) ; `kind` = type de support (`hdd`, `ssd`, `cle`, `sd`, `nas`, `autre`) ou `disque` (tout sauf les NAS) |
| GET | `/api/v1/tags` | `/api/tags` | reader : `["photos","archive",…]` |
| POST | `/api/v1/ingest` | `/api/ingest` | public, `Authorization: Bearer <KISK_TOKEN>` ; corps = rapport de scan JSON (gzip accepté) -> `{"disk_id":3,"code":"KD-0003","created":true,…}` ; 401 jeton faux, 503 si `KISK_TOKEN` est vide ; 413 si le corps dépasse `KISK_IMPORT_MAX_CORPS_MIO` (défaut 256 Mio) ou si le JSON décompressé dépasse `KISK_IMPORT_MAX_JSON_MIO` (défaut 512 Mio, décompression en flux arrêtée à la borne) ; un seul import à la fois : les suivants attendent au plus `KISK_IMPORT_ATTENTE_S` s (défaut 300) puis 429 (`Retry-After: 60`) ; audit `disk.ingest` (acteur `scanner`) |
| GET | `/api/v1/scanner/kisk-scan.py`, `/api/v1/scanner/kisk-scan.ps1` | `/api/scanner/…` | public : scanners Linux (Python 3 stdlib) et Windows (PowerShell 5+) |
| GET/PUT | `/api/v1/settings` | — | reader / admin : `{"alerte_scan_jours": 0..3650}` (0 = jamais) ; audit `config.settings` |

Problèmes d'alerte détectés chaque minute par kisk : import des scanners désactivé (`KISK_TOKEN` vide), disques sans
nouveau scan depuis plus de `alerte_scan_jours` jours. Rapport du jour : disques, fichiers indexés, volume, scans des
dernières 24 h.

## NAS et partages
Un NAS est une ligne de l'inventaire comme un disque (code `KD-xxxx`, `kind` = `nas`, même identifiant dans
`/api/v1/disks/{id}`) et chaque partage en est une partition : arborescence, recherche, QR code et étiquettes sont les
mêmes routes. Supprimer un NAS : `DELETE /api/v1/disks/{id}`. Erreurs : `{"detail": "texte traduit", "key": "nas.…"}`.

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/v1/nas` | reader : `{"nas":[NAS…],"exclusions_defaut":[…]}` |
| GET | `/api/v1/nas/{id}` | reader : NAS (à relire pour suivre un relevé) |
| POST | `/api/v1/nas` | admin, personne seulement (jeton d'API refusé) : `{nom, adresse, smb, nfs, utilisateur, domaine, mot_de_passe, emplacement, notes, smb_port, nfs_port, mountd_port, masquer_admin, exclusions[], profondeur, max_entrees, duree_min, planif}` -> NAS ; seule `adresse` est obligatoire ; port 0 = port normal (445, 2049, mountd par le portmapper) ; 409 `nas.adresse_prise` ; audit `nas.create` |
| PATCH | `/api/v1/nas/{id}` | admin, personne seulement : mêmes champs, partiels ; `mot_de_passe` absent = inchangé. Adresse, port SMB, compte ou domaine modifiés : `mot_de_passe` obligatoire (422 `nas.mdp_ressaisir`) et identité à approuver de nouveau ; `utilisateur` vide = accès invité, mot de passe effacé ; audit `nas.update` |
| POST | `/api/v1/nas/{id}/identity` | admin, personne seulement : `{"identite": "<identite_a_approuver>"}` approuve l'identité affichée (409 `nas.identite_perimee` si ce n'est plus la dernière vue) ; audit `nas.identity` |
| POST | `/api/v1/inventory/{id}/list` | operator : lit la liste des partages maintenant (120 s au plus) -> NAS ; les erreurs du NAS sont dans `liste` ; 409 `nas.occupe` ; audit `nas.list` |
| PUT | `/api/v1/inventory/{id}/selection` | operator : `{"partages":[id…]}` = partages cochés, ceux des relevés planifiés ; audit `nas.selection` |
| POST | `/api/v1/inventory/{id}/scan` | operator : inventorie `{"partages":[id…]}` ou, sans ce champ, les partages cochés ; mis en file, un à la fois ; audit `nas.scan`, puis `nas.inventory` à la fin de chacun |
| POST | `/api/v1/inventory/{id}/cancel` | operator : arrête et retire de la file les relevés de ce NAS ; audit `nas.cancel` |

```json
{"id": 7, "code": "KD-0007", "nom": "NAS du bureau", "adresse": "nas.example", "smb": true, "nfs": true,
 "emplacement": "Baie 1", "notes": "", "etiquettes": [], "couleur": null,
 "taille": 8000000000000, "utilise": 5200000000000, "fichiers": 154233, "dossiers": 8123, "dernier_releve": "…",
 "liste_le": "2026-12-29T10:00:00+01:00",
 "liste": {"smb": {"ok": true, "version": null, "erreur": null},
           "nfs": {"ok": false, "version": null, "erreur": {"key": "nas.injoignable", "detail": "…"}}},
 "mdp_refuse": false,                 // mot de passe refusé : relevés planifiés suspendus jusqu'à un nouveau
 "protection": "chiffree",            // chiffree | signee | aucune (accès invité) | "" (jamais ouvert en SMB)
 "identite": null, "identite_a_approuver": "<ServerGuid>",   // à montrer et à approuver avant tout envoi du mot de passe
 "masquer_admin": true, "exclusions": ["@Recycle"], "profondeur": 32, "max_entrees": 1000000, "duree_min": 360,
 "planif": {"actif": true, "frequence": "semaine", "jour": 6, "heure": "03:00"},   // jour : 0 = lundi
 "prochain": "2027-01-03T03:00:00+01:00",
 "utilisateur": "kisk", "domaine": "", "smb_port": 0, "nfs_port": 0, "mountd_port": 0, "mot_de_passe_defini": true,  // admin seulement
 "partages": [{
   "id": 12, "proto": "smb", "nom": "photos", "commentaire": "", "special": false,
   "acces": "ok",                     // ok | refuse | erreur | "" (jamais examiné) ; motif dans "erreur"
   "erreur": null, "version": null,   // NFS : 3 ou 4
   "present": true,                   // false : absent de la dernière liste, gardé car coché ou inventorié
   "choisi": true, "origine": "serveur",   // ou "scanner" : connu seulement par kisk-scan
   "taille": 4000000000000, "utilise": 2600000000000, "libre": 1400000000000, "fichiers": 98000,
   "releve_le": "…", "lien": "\\\\nas.example\\photos",
   "bilan": {"fichiers": 98000, "dossiers": 4100, "octets": …, "erreurs": 2, "ignores": 1, "exclus": 3,
             "limites": [], "duree_s": 312.4, "source": "kisk"},   // limites atteintes : nombre | duree | profondeur
   "releve": {"id": 31, "etat": "en_cours",   // attente | en_cours | ok | echec | annule
              "origine": "manuel", "demandeur": "admin", "cree": "…", "debut": "…", "fin": null, "essais": 0,
              "reprise": null, "erreur": null,     // reprise : heure du prochain essai après une coupure
              "progression": {"fichiers": 1200, "dossiers": 80, "octets": …, "chemin": "/2024", "etape": "lecture"}}}]}
```
Un relevé remplace le précédent en une seule transaction ; coupure, échec ou annulation : le précédent reste. Problème
d'alerte `nas_echec` tant que le dernier relevé d'un partage est en échec.

Rapport d'un scanner pour un partage (`POST /api/v1/ingest`) : `{"version":1,"host","scanned_at","duration_s",
"nas":{"adresse","nom"},"partitions":[{"proto":"smb|nfs","partage","size","used","errors","entries":[…]}]}`. Le NAS est
reconnu à son adresse (créé s'il manque), seuls les partages du rapport sont remplacés, sa connexion n'est jamais modifiée.

## Objets

### Disk
```json
{
  "id": 3,
  "code": "KD-0003",              // identifiant court imprimé sur l'étiquette (attribué à la 1re vue, immuable)
  "uid": "usb:WD:My Passport 25E2:575833314141",   // clé technique (transport:vendeur:modèle:série, ou uuid FS)
  "name": "Sauvegarde photos 2019", // nom libre (défaut = modèle)
  "vendor": "WD", "model": "My Passport 25E2", "serial": "575833314141",
  "transport": "usb",             // usb | mmc (carte SD) | nas | autre
  "kind": "hdd",                  // hdd | ssd | cle | sd | autre (déduit, modifiable) | nas (fixe)
  "size": 2000398934016,
  "used": 1532000000000,          // somme des FS utilisés au dernier scan
  "file_count": 154233, "dir_count": 8123,
  "location": "Tiroir bureau 2",  // libre
  "notes": "…",                    // libre
  "tags": ["photos", "archive"],
  "color": "#3d9bd6",             // couleur d'étiquette (libre, défaut null)
  "first_seen": "2026-12-20T14:02:11+01:00",
  "last_scan": "2026-12-20T14:05:40+01:00",
  "last_host": "pc-bureau",
  "partitions": [ Partition, ... ],   // seulement dans GET /api/v1/disks/{id}
  "categories": [ {"category":"photo","count":120000,"bytes":900000000000}, ... ],  // seulement dans le détail
  "scans": [ {"id":7,"at":"…","host":"pc-bureau","file_count":154233,"bytes":1532000000000,"duration_s":42.1}, ... ] // détail, 20 derniers
}
```

### Partition
```json
{"id": 5, "number": 1, "device": "sdb1", "fstype": "exfat", "fslabel": "PHOTOS",
 "fsuuid": "1A2B-3C4D", "size": 2000397795328, "used": 1532000000000, "file_count": 154233}
```

### Entrée de fichier (arbo / recherche)
```json
{"id": 991, "disk_id": 3, "disk_code": "KD-0003", "disk_name": "…", "partition_id": 5,
 "path": "/DCIM/2019/IMG_0001.JPG", "name": "IMG_0001.JPG", "is_dir": false,
 "size": 4823011, "mtime": "2019-07-14T10:22:03+02:00", "category": "photo",
 "child_count": null,            // pour un dossier : nb d'éléments directs ; size = taille cumulée
 "kind": "nas",                  // type du support
 "share": {"proto": "smb", "name": "photos", "address": "nas.example"},   // seulement pour un NAS
 "link": "\\\\nas.example\\photos\\DCIM\\2019\\IMG_0001.JPG"}   // ou nfs://… ; null si le nom contient un caractère de contrôle
```
Catégories : `photo`, `video`, `audio`, `document`, `archive`, `code`, `image-disque`, `executable`, `autre`.

## Connexion et compte
| Méthode | Route v1 | Alias 1.x | Rôle |
|---|---|---|---|
| GET | `/api/v1/auth/methods` | `/api/acces/etat` (forme 1.x) | public : `{local, oidc, ad, passerelle, needs_enrollment, nom, hote, version, connecte}` |
| POST | `/api/v1/auth/login` | `/api/acces/connexion` (TOTP dans le même appel) | public : `{username, password}` -> objet moi (session ouverte) ou `{etape: "totp"\|"totp_enrolement", ticket, qr_svg?, totp_secret?, otpauth?}` (deuxième écran). 401, 403 aucun groupe, 429 après 5 échecs en 5 min, 503 annuaire injoignable |
| POST | `/api/v1/auth/totp` | — | public : `{ticket, code}` -> objet moi |
| POST | `/api/v1/auth/logout` | `/api/acces/deconnexion` | `{ok, redirection}` (fin de session Keycloak si besoin) |
| GET | `/auth/oidc?suivant=/#/…`, `/auth/callback` | — | redirections Keycloak (PKCE) |
| GET | `/api/v1/me` | `/api/moi` | `{utilisateur, role, source, totp?, …}` |
| POST | `/api/v1/me/password` | — | compte local : `{current, password, confirmation}` |
| POST | `/api/v1/me/totp/start`, `/enable`, `/disable` | — | compte local : activer (QR code + clé, puis code) ou désactiver (code courant) la double authentification ; `password` exigé à chaque appel |

## Premier démarrage (assistant)
| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/v1/setup/status` | public : étape courante, compte par défaut (`KISK_ADMIN_USER`, défaut `kisk-admin`) |
| POST | `/api/v1/setup/start` | `{code}` : code de premier accès `XXXX-XXXX-XXXX-XXXX` (journaux du conteneur, fichier `secrets/enroll-code`) -> session d'assistant |
| POST | `/api/v1/setup/account` | `{session, username, password, confirmation, totp: bool}` (mot de passe ≥ 12) -> `{qr_svg, totp_secret, otpauth}` si TOTP coché |
| POST | `/api/v1/setup/totp` | `{session, code}` : active le TOTP |
| PUT | `/api/v1/setup/access`, POST `/api/v1/setup/access/test` | Keycloak / AD facultatifs (mêmes champs que `/api/v1/access/*`) |
| POST | `/api/v1/setup/finish` | ouvre la session administrateur, invalide le code |
Alias 1.x : `/api/acces/installation/debut` et `/fin` (création en un temps, TOTP obligatoire comme en 1.x).

Étape « Sauvegarde » et restauration au premier démarrage (session d'assistant obligatoire) : PUT `/api/v1/setup/appbackup`
`{session, phrase, phrase_confirmation, planif, retention, destination, mot_de_passe}` (après création du compte), POST
`/api/v1/setup/appbackup/test` ; « Restaurer une sauvegarde » au lieu de créer le compte : POST `/api/v1/setup/restore/upload`
(corps brut, en-tête `X-Setup-Session`), `/list` et `/fetch` (`{session, destination, mot_de_passe[, nom]}`), `/preview`
(`{session, id, passphrase}`), `/apply` (`{session, id}`) — mêmes contrôles que l'administration ci-dessous.

## Accès & sécurité (admin)
| Méthode | Route v1 | Alias 1.x | Rôle |
|---|---|---|---|
| GET | `/api/v1/access` | `/api/acces/config` | `{oidc:{…, groupes_admin[], groupes_operateur[], groupes_lecture[], secret_defini}, ad:{…, mot_de_passe_defini}, locaux:[…], passerelle}` |
| PUT | `/api/v1/access/oidc` | `/api/acces/oidc` | champs partiels + `secret` (absent = inchangé, "" = effacé) |
| PUT | `/api/v1/access/ad` | `/api/acces/ad` | champs partiels + `mot_de_passe` du compte de liaison |
| POST | `/api/v1/access/oidc/test`, `/api/v1/access/ad/test` | `/api/acces/oidc/tester`, `/api/acces/ad/tester` | test de la configuration enregistrée |
| GET/POST | `/api/v1/access/local` | — | liste / création `{username, password, confirmation, role, totp: bool}` (TOTP coché = QR code à la première connexion) |
| PATCH | `/api/v1/access/local/{u}` | — | `{role}` |
| POST | `/api/v1/access/local/{u}/totp/reset` | — | QR code redemandé à la prochaine connexion (réauthentification) |
| DELETE | `/api/v1/access/local/{u}` | `/api/acces/locaux/{u}` | réauthentification ; 409 si c'est le dernier administrateur |
| GET/POST | `/api/v1/access/tokens` | — | jetons d'API `{name, role, days}` -> le jeton n'est montré qu'une fois |
| DELETE | `/api/v1/access/tokens/{id}` | — | révocation |

## Administration
| Méthode | Route v1 | Alias 1.x | Rôle |
|---|---|---|---|
| GET | `/api/v1/system` | — | reader : machine (nom, adresse annoncée, OS, noyau, charge, mémoire, heure, fuseau, NTP), certificat HTTPS (reverse-proxy) |
| GET | `/api/v1/updates` | `/api/maj` | reader : `{actuelle, active, source, derniere, maj_disponible, url, notes, publiee, verifie, erreur}` |
| POST | `/api/v1/updates/check` | `/api/maj/verifier` | operator : contrôle immédiat |
| PUT | `/api/v1/updates/source` | — | admin : `{type: github\|gitlab\|http\|aucune, depot, url, projet}` |
| GET | `/api/v1/about` | `/api/a-propos` | public : `{nom, version, auteurs, licence, depot, url_depot, url_releases, commande_maj, image, maj}` |
| GET | `/api/v1/ports` | — | reader : données de la page Ports |
| GET | `/api/v1/audit` | — | reader : journal d'audit chaîné (SHA-256) : `filtre`, `q`, `avant_id`, `limite` (1..1000) |
| GET | `/api/v1/audit/verify` | — | vérifie la chaîne  |
| GET | `/api/v1/config/schema` | — | admin (toute la configuration) : sections exportables (`access`, `alerts`, `updates`, `settings`) |
| GET/POST | `/api/v1/config/export` | — | YAML sans secrets (GET) ou avec secrets chiffrés par une phrase de passe ≥ 12 (POST, scrypt + AES-GCM, réauthentification) |
| POST | `/api/v1/config/preview` | — | différences champ par champ d'un fichier importé |
| POST | `/api/v1/config/apply` | — | applique (réauthentification), crée une révision ; retour arrière si une section échoue |
| GET | `/api/v1/config/revisions`, POST `/api/v1/config/revisions/{id}/revert` | — | historique et annulation |
| GET/PUT | `/api/v1/alerts` | — | admin (toutes les alertes) : problèmes en cours + serveur d'envoi (relais SMTP, Gmail, Microsoft 365, Outlook.com), destinataires, langue, rapport du jour |
| PUT | `/api/v1/alerts/secret` | — | mot de passe SMTP (jamais relu) |
| POST | `/api/v1/alerts/test` | — | e-mail de test |
| POST | `/api/v1/alerts/oauth/start`, `/finish`, DELETE `/api/v1/alerts/oauth` | — | OAuth 2.0 Microsoft (code d'appareil, XOAUTH2) |
| POST | `/api/v1/alerts/problems/{cle}/ack` | — | operator : acquitter un problème |

## Sauvegarde de l'application (.kbak)
Fichier qui contient **tout l'état** (`kisk.sqlite` : disques, partitions, fichiers, étiquettes, scans ; `socle.sqlite` :
comptes, jetons, audit, révisions ; dossier `secrets/`), distinct du fichier de configuration (`/api/v1/config/export`). Format `.kbak` v1
commun aux applis : `KBAK1\n`, en-tête JSON lisible, archive tar + zstd chiffrée AES-256-GCM (clé scrypt N=2^15 r=8
p=1, en-tête = données authentifiées), `manifest.json` (sha256 de chaque élément). Nom :
`kisk-<hôte>-<AAAAMMJJ-HHMMSS>-v<version>.kbak`.
| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/v1/appbackup/status` | reader : dernière réussite, dernière exécution, planification (tuile du tableau de bord) |
| GET | `/api/v1/appbackup` | admin : réglages (sans secret : `phrase_definie`, `mot_de_passe_defini`), état, copies locales, prochaine exécution |
| PUT | `/api/v1/appbackup` | `{planif:{actif, heure}, retention, hote, destination:{type: local\|smb\|nfs\|sftp, chemin, serveur, port, partage, export, utilisateur, domaine, empreinte}, mot_de_passe, effacer_mot_de_passe, phrase, phrase_confirmation, syslog:{actif, serveur, port}}` |
| POST | `/api/v1/appbackup/destination/test` | essai d'écriture / effacement (`{destination, mot_de_passe}` facultatifs = brouillon) ; SFTP sans empreinte : 409 `appbackup.empreinte_inconnue` + `empreinte` |
| POST | `/api/v1/appbackup/destination/files` | fichiers .kbak présents sur la destination |
| POST | `/api/v1/appbackup/run` | sauvegarde complète maintenant (création, envoi, rétention) |
| POST | `/api/v1/appbackup/create` | `{passphrase?}` : crée une copie locale à télécharger |
| GET / DELETE | `/api/v1/appbackup/files/{nom}` | télécharger / supprimer une copie locale |
| POST | `/api/v1/appbackup/restore/upload` | corps brut `application/octet-stream` (8 Gio max) -> `{id, entete, compatible}` |
| POST | `/api/v1/appbackup/restore/fetch` | `{nom, source: destination\|local}` |
| POST | `/api/v1/appbackup/restore/preview` | `{id, passphrase}` : déchiffrement, sha256, aperçu (lignes par table, sauvegarde / actuel) |
| POST | `/api/v1/appbackup/restore/apply` | `{id}` + réauthentification : sauvegarde automatique de l'état courant, puis redémarrage du conteneur sur l'état restauré |
Journal d'audit : `appbackup.settings`, `appbackup.run`, `appbackup.create`, `appbackup.download`, `appbackup.restore`,
`appbackup.restored`. Problèmes d'alerte : `appbackup.echec`, `appbackup.retard` (aucune réussite depuis 26 h).

## Console du conteneur
`docker exec kisk kisk-ctl enroll-code [--new]` (affiche / régénère le code de premier accès),
`kisk-ctl reset-admin` (secours : supprime les comptes locaux administrateurs, invalide les sessions et affiche un
nouveau code de premier accès ; l'assistant revient), `kisk-ctl version`.

## Étiquettes
Rendu côté SPA (route `#/etiquettes?ids=1,2,3`), aucun PDF serveur : impression navigateur (`@page`) pour Brother/Dymo/Avery,
impression directe Niimbot (D110 par défaut, 12×40 mm, 320×96 px) par Web Bluetooth / Web Serial avec `static/vendor/niimbluelib-0.50.0.min.js`.
Données : `GET /api/v1/disks/{id}` + `GET /api/v1/disks/{id}/top` + `qr.svg`.
