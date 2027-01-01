"""Flux réseau de kisk (source unique de la page Ports v2 : schémas, tableau, docs, écran Administration › Ports).

Relevé dans le code (2026-12-25, revu le 2026-12-26) : Dockerfile (uvicorn 8080), deploiement/docker-compose.yml et
.env.exemple (KISK_PORT_HTTP=8099 → 8080, KISK_ECOUTE_HTTP), backend/app/main.py (/api/v1/ingest, /api/v1/scanner/*,
/api/v1/health), backend/app/socle/acces.py (OIDC par httpx, AD ldap:// 389 ou ldaps:// 636),
backend/app/socle/maj.py (api.github.com par défaut, ou GitLab / serveur HTTP, toutes les 6 h),
backend/app/socle/alertes.py (SMTP 25 / 587 / 465 ; Microsoft 365 OAuth 2.0 : login.microsoftonline.com),
backend/app/nas/ (NAS inventoriés : SMB 445, NFS v4 2049, NFS v3 111 + mountd + 2049 ; ports modifiables),
scanner/kisk-scan.py et .ps1 (POST <serveur>/api/v1/ingest, jeton Bearer), backend/app/static/app.js (niimbluelib :
Web Bluetooth ou Web Serial USB vers l'imprimante Niimbot). Adresses : exemples RFC 5737 uniquement.
"""

NAV = {'fr': 'Navigateur', 'en': 'Browser'}
CONT = {'fr': 'Conteneur kisk', 'en': 'kisk container'}
PROXY = {'fr': 'Reverse proxy', 'en': 'Reverse proxy'}
AD = {'fr': 'Contrôleurs AD', 'en': 'AD domain controllers'}
IDP = {'fr': 'Fournisseur OIDC', 'en': 'OIDC provider'}
POSTE = {'fr': 'Poste qui scanne', 'en': 'Scanning computer'}
NIIM = {'fr': 'Imprimante Niimbot', 'en': 'Niimbot printer'}
KISK_SRV = {'fr': 'kisk (conteneur ou appliance)', 'en': 'kisk (container or appliance)'}
NAS_INV = {'fr': 'NAS inventorié', 'en': 'Inventoried NAS'}
SMTP = {'fr': 'Serveur SMTP', 'en': 'SMTP server'}
# Logo kisk (direction A, static/logo.svg) ramené en trait 24×24 : le disque, la bande de l'étiquette et le coin coupé.
ICONE_KISK = 'M2 12a10 10 0 1 0 20 0a10 10 0 1 0 -20 0 M2.3 14.5L21.7 14.5 M12.5 2.0L22.0 11.5'

DONNEES = {
    'id': 'kisk',
    'name': 'kisk',
    'icon_app': ICONE_KISK,
    'intro': {
        'fr': "Interface et API en HTTP sur 8080 dans le conteneur (8099 sur l'hôte) : mettez un reverse proxy TLS "
              "devant. L'imprimante Niimbot est pilotée par le navigateur (Bluetooth LE ou USB).",
        'en': 'UI and API over HTTP on 8080 in the container (8099 on the host): put a TLS reverse proxy in front. '
              'The Niimbot printer is driven by the browser (Bluetooth LE or USB).',
    },
    'intro_appliance': {
        'fr': "L'appliance sert l'interface et l'API en HTTPS sur 443. L'imprimante Niimbot est pilotée par le navigateur "
              '(Bluetooth LE ou USB).',
        'en': 'The appliance serves the UI and API over HTTPS on 443. The Niimbot printer is driven by the browser '
              '(Bluetooth LE or USB).',
    },
    'flows': [
        {'id': 'acces-ssh', 'src': {'fr': "Poste de l'administrateur", 'en': "Administrator's computer"}, 'dst': {'fr': 'kisk', 'en': 'kisk'},
         'port': '22', 'proto': 'TCP', 'required': False,
         'note': {'fr': "appliance : accès système, fermé d'usine, ouvert pour une durée",
                  'en': 'appliance: system access, closed by default, opened for a set time'}},
        {'id': 'ui-https', 'src': NAV, 'dst': PROXY, 'port': '443', 'proto': 'TCP', 'required': True},
        {'id': 'scan', 'src': POSTE, 'dst': PROXY, 'port': '443', 'proto': 'TCP', 'required': True,
         'note': {'fr': 'scanner : POST /api/v1/ingest, jeton Bearer', 'en': 'scanner: POST /api/v1/ingest, Bearer token'}},
        {'id': 'ui-http', 'src': {'fr': 'Reverse proxy (ou navigateurs et scanners du LAN)',
                                  'en': 'Reverse proxy (or LAN browsers and scanners)'},
         'dst': CONT, 'port': '8099 → 8080', 'proto': 'TCP', 'required': True},
        {'id': 'niimbot-ble', 'src': NAV, 'dst': NIIM, 'port': '—', 'proto': 'Bluetooth LE', 'required': False,
         'note': {'fr': 'Web Bluetooth, page en https://', 'en': 'Web Bluetooth, https:// page'}},
        {'id': 'niimbot-usb', 'src': NAV, 'dst': {'fr': 'Imprimante Niimbot (câble USB)', 'en': 'Niimbot printer (USB cable)'},
         'port': '—', 'proto': 'USB', 'required': False, 'note': 'Web Serial'},
        {'id': 'oidc-nav', 'src': NAV, 'dst': IDP, 'port': '443', 'proto': 'TCP', 'required': False},
        {'id': 'oidc-srv', 'src': CONT, 'dst': IDP, 'port': '443', 'proto': 'TCP', 'required': False},
        {'id': 'ldaps', 'src': CONT, 'dst': AD, 'port': '636', 'proto': 'TCP', 'required': False, 'note': 'LDAPS'},
        {'id': 'ldap', 'src': CONT, 'dst': AD, 'port': '389', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'LDAP, StartTLS en option', 'en': 'LDAP, optional StartTLS'}},
        {'id': 'github', 'src': CONT, 'dst': 'api.github.com', 'port': '443', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'mises à jour (ou GitLab / serveur HTTP choisi)', 'en': 'updates (or chosen GitLab / HTTP server)'}},
        {'id': 'cve', 'src': CONT, 'dst': {'fr': 'Bases de failles (Debian, OSV)', 'en': 'Vulnerability databases (Debian, OSV)'},
         'port': '443', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'security-tracker.debian.org, api.osv.dev ; après accord, rien si import par fichier',
                  'en': 'security-tracker.debian.org, api.osv.dev; once allowed, none with file import'}},
        {'id': 'smtp', 'src': CONT, 'dst': SMTP, 'port': '587 / 465 / 25', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'alertes par e-mail', 'en': 'e-mail alerts'}},
        {'id': 'm365', 'src': CONT, 'dst': 'login.microsoftonline.com', 'port': '443', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'alertes Microsoft 365 / Outlook.com (OAuth 2.0)', 'en': 'Microsoft 365 / Outlook.com alerts (OAuth 2.0)'}},
        {'id': 'image', 'src': {'fr': 'Hôte Docker', 'en': 'Docker host'}, 'dst': 'ghcr.io', 'port': '443', 'proto': 'TCP',
         'required': True, 'note': {'fr': 'installation / mise à jour de l\'image', 'en': 'image install / update'}},
        # NAS et partages : kisk ouvre les connexions vers chaque NAS déclaré ; rien n'entre depuis un NAS
        {'id': 'nas-smb', 'src': KISK_SRV, 'dst': NAS_INV, 'port': '445', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'NAS et partages : liste et inventaire SMB 2/3, lecture seule',
                  'en': 'NAS and shares: SMB 2/3 listing and inventory, read-only'}},
        {'id': 'nas-nfs4', 'src': KISK_SRV, 'dst': NAS_INV, 'port': '2049', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'NAS et partages : NFS v4 (ce port suffit) et NFS v3', 'en': 'NAS and shares: NFS v4 (this port is enough) and NFS v3'}},
        {'id': 'nas-nfs3', 'src': KISK_SRV, 'dst': NAS_INV, 'port': '111 + mountd', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'NFS v3, en plus de 2049 : portmapper et mountd (port variable, à fixer sur le NAS)',
                  'en': 'NFS v3, on top of 2049: portmapper and mountd (variable port, pin it on the NAS)'}},
        {'id': 'nas-scan', 'src': POSTE, 'dst': NAS_INV, 'port': '445 / 2049', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'scanner --share : partage monté par le poste quand kisk ne joint pas le NAS',
                  'en': 'scanner --share: share mounted by the computer when kisk cannot reach the NAS'}},
        # sauvegarde de l'application (.kbak, 1.6) : une seule destination choisie dans Administration › Sauvegarde
        {'id': 'appbackup-smb', 'src': {'fr': 'Conteneur kisk', 'en': 'kisk container'}, 'dst': {'fr': 'NAS / serveur de sauvegarde', 'en': 'NAS / backup server'},
         'port': '445', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'sauvegarde de l\'application vers un partage SMB 2/3', 'en': 'application backup to an SMB 2/3 share'}},
        {'id': 'appbackup-nfs', 'src': {'fr': 'Conteneur kisk', 'en': 'kisk container'}, 'dst': {'fr': 'NAS / serveur de sauvegarde', 'en': 'NAS / backup server'},
         'port': '111 / 2049 + mountd', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'sauvegarde vers un export NFS v3 (portmapper, mountd, nfs ; export « insecure »)',
                  'en': 'backup to an NFS v3 export (portmapper, mountd, nfs; "insecure" export)'}},
        {'id': 'appbackup-sftp', 'src': {'fr': 'Conteneur kisk', 'en': 'kisk container'}, 'dst': {'fr': 'NAS / serveur de sauvegarde', 'en': 'NAS / backup server'},
         'port': '22', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'sauvegarde vers un serveur SFTP (clé d\'hôte épinglée)', 'en': 'backup to an SFTP server (pinned host key)'}},
        {'id': 'appbackup-syslog', 'src': {'fr': 'Conteneur kisk', 'en': 'kisk container'}, 'dst': {'fr': 'Serveur syslog', 'en': 'Syslog server'},
         'port': '514', 'proto': 'UDP', 'required': False,
         'note': {'fr': 'message à chaque sauvegarde (option)', 'en': 'message on each backup (option)'}},
        # appliance immuable (.iso / .ova) : interface, API, import et téléchargement des scanners en HTTPS sur 443
        # (redirigé par le pare-feu de l'appliance vers 8443), mises à jour par image depuis GitHub
        {'id': 'app-https', 'src': NAV, 'dst': {'fr': 'Appliance kisk', 'en': 'kisk appliance'},
         'port': '443', 'proto': 'TCP', 'required': True,
         'note': {'fr': 'appliance : interface et API en HTTPS', 'en': 'appliance: UI and API over HTTPS'}},
        {'id': 'app-scan', 'src': POSTE, 'dst': {'fr': 'Appliance kisk', 'en': 'kisk appliance'},
         'port': '443', 'proto': 'TCP', 'required': True,
         'note': {'fr': 'appliance : import des scanners (jeton gardé par le système)',
                  'en': 'appliance: scanner import (token kept by the system)'}},
        {'id': 'app-dns', 'src': {'fr': 'Appliance kisk', 'en': 'kisk appliance'}, 'dst': {'fr': 'Serveurs DNS', 'en': 'DNS servers'},
         'port': '53', 'proto': 'UDP', 'required': True, 'note': {'fr': 'appliance (et 53/TCP)', 'en': 'appliance (and 53/TCP)'}},
        {'id': 'app-ntp', 'src': {'fr': 'Appliance kisk', 'en': 'kisk appliance'}, 'dst': {'fr': 'Serveurs NTP', 'en': 'NTP servers'},
         'port': '123', 'proto': 'UDP', 'required': False, 'note': {'fr': 'appliance', 'en': 'appliance'}},
        {'id': 'app-maj', 'src': {'fr': 'Appliance kisk', 'en': 'kisk appliance'}, 'dst': 'github.com',
         'port': '443', 'proto': 'TCP', 'required': False,
         'note': {'fr': 'appliance : images signées des mises à jour (ou miroir https, ou envoi)',
                  'en': 'appliance: signed update images (or https mirror, or upload)'}},
        {'id': 'app-syslog', 'src': {'fr': 'Appliance kisk', 'en': 'kisk appliance'}, 'dst': {'fr': 'Serveur syslog', 'en': 'Syslog server'},
         'port': '514', 'proto': 'UDP', 'required': False,
         'note': {'fr': 'appliance : renvoi des journaux du système', 'en': 'appliance: system log forwarding'}},
    ],
    'notes': [
        {'fr': "Derrière un portail SSO, laissez passer sans SSO /api/v1/ingest (jeton KISK_TOKEN), /api/v1/scanner/* "
               "et /api/v1/health (et leurs alias 1.x /api/…).",
         'en': 'Behind an SSO portal, let /api/v1/ingest (KISK_TOKEN token), /api/v1/scanner/* and /api/v1/health '
               '(and their 1.x aliases /api/…) through without SSO.'},
        {'fr': "NAS et partages : flux sortants de kisk, aucun port à ouvrir vers kisk. En NFS v4, 2049/TCP suffit. En "
               "NFS v3, ouvrez aussi 111/TCP et le port de mountd, à fixer sur le NAS (puis « Port mountd » dans les "
               "options avancées du NAS). kisk se connecte depuis un port source supérieur à 1024 : autorisez-le sur "
               "l'export, ou utilisez le scanner.",
         'en': 'NAS and shares: outgoing flows from kisk, no port to open towards kisk. With NFS v4, 2049/TCP is '
               'enough. With NFS v3, also open 111/TCP and the mountd port, pinned on the NAS (then “mountd port” in '
               'the advanced options of the NAS). kisk connects from a source port above 1024: allow it on the '
               'export, or use the scanner.'},
        {'fr': "Web Bluetooth et Web Serial : Chrome ou Edge, page en https:// (ou http://localhost).",
         'en': 'Web Bluetooth and Web Serial: Chrome or Edge, https:// page (or http://localhost).'},
        {'fr': "Appliance immuable : seul 443/TCP est ouvert (ping et réponse DHCP en plus) ; SSH fermé d'usine (accès système). Le service écoute sur 8443, joignable seulement au "
               "travers de la redirection du pare-feu.",
         'en': 'Immutable appliance: only 443/TCP is open (plus ping and DHCP replies); SSH closed by default (system access). The service listens on 8443, reachable only through the firewall '
               'redirection.'},
    ],
    'deployments': [
        {'id': 'proxy-sso', 'title': {'fr': 'Derrière un reverse proxy TLS', 'en': 'Behind a TLS reverse proxy'},
         'desc': {'fr': 'Recommandé : interface et scanners par le proxy (SSO) ; services externes optionnels.',
                  'en': 'Recommended: UI and scanners through the proxy (SSO); optional external services.'},
         'nodes': [
             {'id': 'nav', 'col': 0, 'row': 0, 'rows': 4, 'icon': 'navigateur', 'label': NAV},
             {'id': 'poste', 'col': 0, 'row': 5, 'rows': 3, 'icon': 'poste', 'label': 'kisk-scan',
              'sub': ['.py / .ps1']},
             {'id': 'idp', 'col': 1, 'row': 0, 'rows': 2, 'icon': 'keycloak', 'label': 'OIDC', 'sub': ['Keycloak…']},
             {'id': 'proxy', 'col': 1, 'row': 3, 'rows': 5, 'icon': 'reseau', 'label': 'Proxy',
              'sub': ['TLS, SSO']},
             {'id': 'kisk', 'col': 2, 'row': 0, 'rows': 15, 'icon': 'self', 'label': 'kisk',
              'sub': ['8080/TCP', {'fr': 'hôte : 8099', 'en': 'host: 8099'}]},
             {'id': 'cve', 'col': 3, 'row': 13, 'rows': 2, 'icon': 'internet',
              'label': {'fr': 'Bases de failles', 'en': 'Vulnerability data'}, 'sub': ['Debian, OSV']},
             {'id': 'ad', 'col': 3, 'row': 0, 'rows': 2, 'icon': 'annuaire', 'label': 'AD', 'sub': ['LDAP(S)']},
             {'id': 'gh', 'col': 3, 'row': 2, 'rows': 2, 'icon': 'github', 'label': 'GitHub', 'sub': [{'fr': 'mises à jour', 'en': 'updates'}]},
             {'id': 'ms', 'col': 3, 'row': 4, 'rows': 2, 'icon': 'internet', 'label': 'M365', 'sub': ['OAuth 2.0']},
             {'id': 'smtp', 'col': 3, 'row': 6, 'rows': 2, 'icon': 'mail', 'label': 'SMTP', 'sub': [{'fr': 'alertes', 'en': 'alerts'}]},
             {'id': 'nas', 'col': 3, 'row': 8, 'rows': 3, 'icon': 'stockage',
              'label': {'fr': 'NAS de sauvegarde', 'en': 'Backup NAS'}, 'sub': [{'fr': 'SMB, NFS ou SFTP', 'en': 'SMB, NFS or SFTP'}]},
             {'id': 'slog', 'col': 3, 'row': 11, 'rows': 2, 'icon': 'journal',
              'label': {'fr': 'Serveur syslog', 'en': 'Syslog server'}, 'sub': [{'fr': 'option', 'en': 'optional'}]},
         ],
         'zones': [{'label': {'fr': 'Hôte Docker', 'en': 'Docker host'}, 'nodes': ['kisk']}],
         'links': [
             {'from': 'nav', 'to': 'idp', 'port': '443', 'proto': 'tcp', 'flow': 'oidc-nav'},
             {'from': 'nav', 'to': 'proxy', 'port': '443', 'proto': 'tcp', 'flow': 'ui-https'},
             {'from': 'poste', 'to': 'proxy', 'port': '443', 'proto': 'tcp', 'flow': 'scan'},
             {'from': 'proxy', 'to': 'kisk', 'port': '8099', 'proto': 'tcp', 'flow': 'ui-http'},
             {'from': 'kisk', 'to': 'idp', 'port': '443', 'proto': 'tcp', 'flow': 'oidc-srv'},
             {'from': 'kisk', 'to': 'ad', 'port': '636', 'proto': 'tcp', 'flow': 'ldaps'},
             {'from': 'kisk', 'to': 'ad', 'port': '389', 'proto': 'tcp', 'flow': 'ldap'},
             {'from': 'kisk', 'to': 'gh', 'port': '443', 'proto': 'tcp', 'flow': 'github'},
             {'from': 'kisk', 'to': 'ms', 'port': '443', 'proto': 'tcp', 'flow': 'm365'},
             {'from': 'kisk', 'to': 'smtp', 'port': '587', 'proto': 'tcp', 'flow': 'smtp'},
             {'from': 'kisk', 'to': 'nas', 'port': '445', 'proto': 'tcp', 'flow': 'appbackup-smb'},
             {'from': 'kisk', 'to': 'nas', 'port': '2049', 'proto': 'tcp', 'flow': 'appbackup-nfs'},
             {'from': 'kisk', 'to': 'nas', 'port': '22', 'proto': 'tcp', 'flow': 'appbackup-sftp'},
             {'from': 'kisk', 'to': 'slog', 'port': '514', 'proto': 'udp', 'flow': 'appbackup-syslog'},
             {'from': 'kisk', 'to': 'cve', 'port': '443', 'proto': 'tcp', 'flow': 'cve'},
         ]},
        {'id': 'nas', 'title': {'fr': 'NAS et partages', 'en': 'NAS and shares'},
         'desc': {'fr': 'kisk contacte lui-même chaque NAS, en lecture seule. NAS hors de portée : un poste qui a monté '
                        'le partage lance le scanner.',
                  'en': 'kisk contacts each NAS itself, read-only. NAS out of reach: a computer that mounted the share '
                        'runs the scanner.'},
         'nodes': [
             {'id': 'kisk', 'col': 0, 'row': 0, 'rows': 7, 'icon': 'self', 'label': 'kisk',
              'sub': [{'fr': 'conteneur ou appliance', 'en': 'container or appliance'}, '198.51.100.20']},
             {'id': 'smb', 'col': 1, 'row': 0, 'rows': 2, 'icon': 'stockage', 'label': 'NAS SMB', 'sub': ['192.0.2.10']},
             {'id': 'nfs4', 'col': 1, 'row': 2, 'rows': 2, 'icon': 'stockage', 'label': 'NAS NFS v4', 'sub': ['192.0.2.11']},
             {'id': 'nfs3', 'col': 1, 'row': 4, 'rows': 3, 'icon': 'stockage', 'label': 'NAS NFS v3', 'sub': ['192.0.2.12']},
             {'id': 'poste', 'col': 0, 'row': 8, 'rows': 2, 'icon': 'poste', 'label': POSTE, 'sub': ['kisk-scan --share']},
             {'id': 'loin', 'col': 1, 'row': 8, 'rows': 2, 'icon': 'stockage',
              'label': {'fr': 'NAS hors de portée', 'en': 'NAS out of reach'}, 'sub': [{'fr': 'monté par le poste', 'en': 'mounted by the computer'}]},
         ],
         'links': [
             {'from': 'kisk', 'to': 'smb', 'port': '445', 'proto': 'tcp', 'flow': 'nas-smb'},
             {'from': 'kisk', 'to': 'nfs4', 'port': '2049', 'proto': 'tcp', 'flow': 'nas-nfs4'},
             {'from': 'kisk', 'to': 'nfs3', 'port': '2049', 'proto': 'tcp', 'flow': 'nas-nfs4'},
             {'from': 'kisk', 'to': 'nfs3', 'port': '111', 'proto': 'tcp', 'flow': 'nas-nfs3'},
             {'from': 'kisk', 'to': 'nfs3', 'port': 'mountd', 'proto': 'tcp', 'flow': 'nas-nfs3'},
             {'from': 'poste', 'to': 'loin', 'port': '445 / 2049', 'proto': 'tcp', 'flow': 'nas-scan'},
         ]},
        {'id': 'imprimante', 'title': {'fr': 'Imprimante Niimbot', 'en': 'Niimbot printer'},
         'desc': {'fr': 'Le navigateur pilote l\'imprimante (Web Bluetooth ou Web Serial) : aucun port réseau.',
                  'en': 'The browser drives the printer (Web Bluetooth or Web Serial): no network port.'},
         'nodes': [
             {'id': 'kisk', 'col': 0, 'row': 0, 'rows': 2, 'icon': 'self', 'label': 'kisk', 'sub': ['https://']},
             {'id': 'nav', 'col': 1, 'row': 0, 'rows': 2, 'icon': 'googlechrome', 'label': NAV, 'sub': ['Chrome / Edge']},
             {'id': 'niim', 'col': 2, 'row': 0, 'rows': 2, 'icon': 'imprimante', 'label': 'Niimbot', 'sub': ['D110 / D11 / B21…']},
         ],
         'links': [
             {'from': 'nav', 'to': 'kisk', 'port': '443', 'proto': 'tcp', 'flow': 'ui-https'},
             {'from': 'nav', 'to': 'niim', 'proto': 'autre', 'autre': 'Bluetooth LE', 'flow': 'niimbot-ble'},
             {'from': 'nav', 'to': 'niim', 'proto': 'autre', 'autre': 'USB', 'flow': 'niimbot-usb'},
         ]},
        {'id': 'lan', 'title': {'fr': 'Seul sur le réseau local', 'en': 'Standalone on the local network'},
         'desc': {'fr': 'Sans proxy : HTTP sur 8099, comptes locaux + TOTP, étiquettes en PNG (pas de Web Bluetooth hors '
                        'https://). LAN seulement.',
                  'en': 'No proxy: HTTP on 8099, local accounts + TOTP, labels as PNG (no Web Bluetooth without '
                        'https://). LAN only.'},
         'nodes': [
             {'id': 'nav', 'col': 0, 'row': 0, 'rows': 2, 'icon': 'navigateur', 'label': {'fr': 'Navigateur du LAN', 'en': 'LAN browser'},
              'sub': ['192.0.2.50']},
             {'id': 'poste', 'col': 0, 'row': 3, 'rows': 2, 'icon': 'poste', 'label': POSTE,
              'sub': ['192.0.2.60', 'kisk-scan.py / .ps1']},
             {'id': 'kisk', 'col': 1, 'row': 0, 'rows': 5, 'icon': 'self', 'label': {'fr': 'Hôte kisk (Docker)', 'en': 'kisk host (Docker)'},
              'sub': ['198.51.100.20', '8099 → 8080']},
             {'id': 'ghcr', 'col': 2, 'row': 0, 'rows': 2, 'icon': 'github', 'label': 'ghcr.io', 'sub': [{'fr': 'image', 'en': 'image'}]},
             {'id': 'gh', 'col': 2, 'row': 3, 'rows': 2, 'icon': 'github', 'label': 'api.github.com',
              'sub': [{'fr': 'mises à jour', 'en': 'updates'}]},
         ],
         'links': [
             {'from': 'nav', 'to': 'kisk', 'port': '8099', 'proto': 'tcp', 'flow': 'ui-http'},
             {'from': 'poste', 'to': 'kisk', 'port': '8099', 'proto': 'tcp', 'flow': 'ui-http'},
             {'from': 'kisk', 'to': 'ghcr', 'port': '443', 'proto': 'tcp', 'flow': 'image'},
             {'from': 'kisk', 'to': 'gh', 'port': '443', 'proto': 'tcp', 'flow': 'github'},
         ]},
        {'id': 'appliance', 'title': {'fr': 'Appliance immuable (.ova ou .iso)', 'en': 'Immutable appliance (.ova or .iso)'},
         'desc': {'fr': 'VM ou serveur physique : interface et import des scanners en HTTPS sur 443, mises à jour par '
                        'image signée ; l\'imprimante reste pilotée par le navigateur.',
                  'en': 'VM or physical server: UI and scanner import over HTTPS on 443, signed image updates; the '
                        'printer is still driven by the browser.'},
         'nodes': [
             {'id': 'nav', 'col': 0, 'row': 0, 'rows': 2, 'icon': 'navigateur', 'label': NAV, 'sub': ['Chrome / Edge']},
             {'id': 'poste', 'col': 0, 'row': 3, 'rows': 2, 'icon': 'poste', 'label': 'kisk-scan', 'sub': ['.py / .ps1']},
             {'id': 'kisk', 'col': 1, 'row': 0, 'rows': 11, 'icon': 'self', 'label': 'kisk',
              'sub': [{'fr': 'appliance immuable', 'en': 'immutable appliance'}, '198.51.100.30']},
             {'id': 'dns', 'col': 2, 'row': 0, 'rows': 2, 'icon': 'dns', 'label': 'DNS', 'sub': ['192.0.2.53']},
             {'id': 'ntp', 'col': 2, 'row': 2, 'rows': 2, 'icon': 'horloge', 'label': 'NTP', 'sub': ['ntp.example.com']},
             {'id': 'gh', 'col': 2, 'row': 4, 'rows': 2, 'icon': 'github', 'label': 'GitHub',
              'sub': [{'fr': 'images signées', 'en': 'signed images'}]},
             {'id': 'nas', 'col': 2, 'row': 6, 'rows': 3, 'icon': 'stockage',
              'label': {'fr': 'NAS de sauvegarde', 'en': 'Backup NAS'}, 'sub': [{'fr': 'SMB, NFS ou SFTP', 'en': 'SMB, NFS or SFTP'}]},
             {'id': 'slog', 'col': 2, 'row': 9, 'rows': 2, 'icon': 'journal',
              'label': {'fr': 'Serveur syslog', 'en': 'Syslog server'}, 'sub': [{'fr': 'option', 'en': 'optional'}]},
         ],
         'links': [
             {'from': 'nav', 'to': 'kisk', 'port': '443', 'proto': 'tcp', 'flow': 'app-https'},
             {'from': 'nav', 'to': 'kisk', 'port': '22', 'proto': 'tcp', 'flow': 'acces-ssh'},
             {'from': 'poste', 'to': 'kisk', 'port': '443', 'proto': 'tcp', 'flow': 'app-scan'},
             {'from': 'kisk', 'to': 'dns', 'port': '53', 'proto': 'udp', 'flow': 'app-dns'},
             {'from': 'kisk', 'to': 'ntp', 'port': '123', 'proto': 'udp', 'flow': 'app-ntp'},
             {'from': 'kisk', 'to': 'gh', 'port': '443', 'proto': 'tcp', 'flow': 'app-maj'},
             {'from': 'kisk', 'to': 'nas', 'port': '445', 'proto': 'tcp', 'flow': 'appbackup-smb'},
             {'from': 'kisk', 'to': 'slog', 'port': '514', 'proto': 'udp', 'flow': 'app-syslog'},
         ]},
    ],
}
