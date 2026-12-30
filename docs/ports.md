# kisk — Ports et flux réseau

Interface et API en HTTP sur 8080 dans le conteneur (8099 sur l'hôte) : mettez un reverse proxy TLS devant. L'imprimante Niimbot est pilotée par le navigateur (Bluetooth LE ou USB).

### Derrière un reverse proxy TLS

Recommandé : interface et scanners par le proxy (SSO) ; services externes optionnels.

![Derrière un reverse proxy TLS](images/ports-proxy-sso-fr.svg)

### NAS et partages

kisk contacte lui-même chaque NAS, en lecture seule. NAS hors de portée : un poste qui a monté le partage lance le scanner.

![NAS et partages](images/ports-nas-fr.svg)

### Imprimante Niimbot

Le navigateur pilote l'imprimante (Web Bluetooth ou Web Serial) : aucun port réseau.

![Imprimante Niimbot](images/ports-imprimante-fr.svg)

### Seul sur le réseau local

Sans proxy : HTTP sur 8099, comptes locaux + TOTP, étiquettes en PNG (pas de Web Bluetooth hors https://). LAN seulement.

![Seul sur le réseau local](images/ports-lan-fr.svg)

### Appliance immuable (.ova ou .iso)

VM ou serveur physique : interface et import des scanners en HTTPS sur 443, mises à jour par image signée ; l'imprimante reste pilotée par le navigateur.

![Appliance immuable (.ova ou .iso)](images/ports-appliance-fr.svg)

_TCP ━━ · UDP ╍╍ · Autre (série, Bluetooth, local…) ┈┈ — la flèche part de qui ouvre la connexion ; pastille en tirets : optionnel._

## Flux

| Source → Destination | Port | Protocole |
|---|---|---|
| Poste de l'administrateur → kisk _(optionnel)_ — appliance : accès système, fermé d'usine, ouvert pour une durée | 22 | TCP |
| Navigateur → Reverse proxy | 443 | TCP |
| Poste qui scanne → Reverse proxy — scanner : POST /api/v1/ingest, jeton Bearer | 443 | TCP |
| Reverse proxy (ou navigateurs et scanners du LAN) → Conteneur kisk | 8099 → 8080 | TCP |
| Navigateur → Imprimante Niimbot _(optionnel)_ — Web Bluetooth, page en https:// | — | Bluetooth LE |
| Navigateur → Imprimante Niimbot (câble USB) _(optionnel)_ — Web Serial | — | USB |
| Navigateur → Fournisseur OIDC _(optionnel)_ | 443 | TCP |
| Conteneur kisk → Fournisseur OIDC _(optionnel)_ | 443 | TCP |
| Conteneur kisk → Contrôleurs AD _(optionnel)_ — LDAPS | 636 | TCP |
| Conteneur kisk → Contrôleurs AD _(optionnel)_ — LDAP, StartTLS en option | 389 | TCP |
| Conteneur kisk → api.github.com _(optionnel)_ — mises à jour (ou GitLab / serveur HTTP choisi) | 443 | TCP |
| Conteneur kisk → Bases de failles (Debian, OSV) _(optionnel)_ — security-tracker.debian.org, api.osv.dev ; après accord, rien si import par fichier | 443 | TCP |
| Conteneur kisk → Serveur SMTP _(optionnel)_ — alertes par e-mail | 587 / 465 / 25 | TCP |
| Conteneur kisk → login.microsoftonline.com _(optionnel)_ — alertes Microsoft 365 / Outlook.com (OAuth 2.0) | 443 | TCP |
| Hôte Docker → ghcr.io — installation / mise à jour de l'image | 443 | TCP |
| kisk (conteneur ou appliance) → NAS inventorié _(optionnel)_ — NAS et partages : liste et inventaire SMB 2/3, lecture seule | 445 | TCP |
| kisk (conteneur ou appliance) → NAS inventorié _(optionnel)_ — NAS et partages : NFS v4 (ce port suffit) et NFS v3 | 2049 | TCP |
| kisk (conteneur ou appliance) → NAS inventorié _(optionnel)_ — NFS v3, en plus de 2049 : portmapper et mountd (port variable, à fixer sur le NAS) | 111 + mountd | TCP |
| Poste qui scanne → NAS inventorié _(optionnel)_ — scanner --share : partage monté par le poste quand kisk ne joint pas le NAS | 445 / 2049 | TCP |
| Conteneur kisk → NAS / serveur de sauvegarde _(optionnel)_ — sauvegarde de l'application vers un partage SMB 2/3 | 445 | TCP |
| Conteneur kisk → NAS / serveur de sauvegarde _(optionnel)_ — sauvegarde vers un export NFS v3 (portmapper, mountd, nfs ; export « insecure ») | 111 / 2049 + mountd | TCP |
| Conteneur kisk → NAS / serveur de sauvegarde _(optionnel)_ — sauvegarde vers un serveur SFTP (clé d'hôte épinglée) | 22 | TCP |
| Conteneur kisk → Serveur syslog _(optionnel)_ — message à chaque sauvegarde (option) | 514 | UDP |
| Navigateur → Appliance kisk — appliance : interface et API en HTTPS | 443 | TCP |
| Poste qui scanne → Appliance kisk — appliance : import des scanners (jeton gardé par le système) | 443 | TCP |
| Appliance kisk → Serveurs DNS — appliance (et 53/TCP) | 53 | UDP |
| Appliance kisk → Serveurs NTP _(optionnel)_ — appliance | 123 | UDP |
| Appliance kisk → github.com _(optionnel)_ — appliance : images signées des mises à jour (ou miroir https, ou envoi) | 443 | TCP |
| Appliance kisk → Serveur syslog _(optionnel)_ — appliance : renvoi des journaux du système | 514 | UDP |

**À savoir**

- Derrière un portail SSO, laissez passer sans SSO /api/v1/ingest (jeton KISK_TOKEN), /api/v1/scanner/* et /api/v1/health (et leurs alias 1.x /api/…).
- NAS et partages : flux sortants de kisk, aucun port à ouvrir vers kisk. En NFS v4, 2049/TCP suffit. En NFS v3, ouvrez aussi 111/TCP et le port de mountd, à fixer sur le NAS (puis « Port mountd » dans les options avancées du NAS). kisk se connecte depuis un port source supérieur à 1024 : autorisez-le sur l'export, ou utilisez le scanner.
- Web Bluetooth et Web Serial : Chrome ou Edge, page en https:// (ou http://localhost).
- Appliance immuable : seul 443/TCP est ouvert (ping et réponse DHCP en plus) ; SSH fermé d'usine (accès système). Le service écoute sur 8443, joignable seulement au travers de la redirection du pare-feu.

_Logos : Simple Icons (CC0). Les noms et logos cités sont des marques de leurs propriétaires respectifs, utilisés pour désigner les produits._

_Généré par tools/docs/schema-ports.py à partir de tools/docs/ports_data.py._
