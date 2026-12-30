# kisk — Ports and network flows

UI and API over HTTP on 8080 in the container (8099 on the host): put a TLS reverse proxy in front. The Niimbot printer is driven by the browser (Bluetooth LE or USB).

### Behind a TLS reverse proxy

Recommended: UI and scanners through the proxy (SSO); optional external services.

![Behind a TLS reverse proxy](images/ports-proxy-sso-en.svg)

### NAS and shares

kisk contacts each NAS itself, read-only. NAS out of reach: a computer that mounted the share runs the scanner.

![NAS and shares](images/ports-nas-en.svg)

### Niimbot printer

The browser drives the printer (Web Bluetooth or Web Serial): no network port.

![Niimbot printer](images/ports-imprimante-en.svg)

### Standalone on the local network

No proxy: HTTP on 8099, local accounts + TOTP, labels as PNG (no Web Bluetooth without https://). LAN only.

![Standalone on the local network](images/ports-lan-en.svg)

### Immutable appliance (.ova or .iso)

VM or physical server: UI and scanner import over HTTPS on 443, signed image updates; the printer is still driven by the browser.

![Immutable appliance (.ova or .iso)](images/ports-appliance-en.svg)

_TCP ━━ · UDP ╍╍ · Other (serial, Bluetooth, local…) ┈┈ — the arrow starts from who opens the connection ; dashed badge: optional._

## Flows

| Source → Destination | Port | Protocol |
|---|---|---|
| Administrator's computer → kisk _(optional)_ — appliance: system access, closed by default, opened for a set time | 22 | TCP |
| Browser → Reverse proxy | 443 | TCP |
| Scanning computer → Reverse proxy — scanner: POST /api/v1/ingest, Bearer token | 443 | TCP |
| Reverse proxy (or LAN browsers and scanners) → kisk container | 8099 → 8080 | TCP |
| Browser → Niimbot printer _(optional)_ — Web Bluetooth, https:// page | — | Bluetooth LE |
| Browser → Niimbot printer (USB cable) _(optional)_ — Web Serial | — | USB |
| Browser → OIDC provider _(optional)_ | 443 | TCP |
| kisk container → OIDC provider _(optional)_ | 443 | TCP |
| kisk container → AD domain controllers _(optional)_ — LDAPS | 636 | TCP |
| kisk container → AD domain controllers _(optional)_ — LDAP, optional StartTLS | 389 | TCP |
| kisk container → api.github.com _(optional)_ — updates (or chosen GitLab / HTTP server) | 443 | TCP |
| kisk container → Vulnerability databases (Debian, OSV) _(optional)_ — security-tracker.debian.org, api.osv.dev; once allowed, none with file import | 443 | TCP |
| kisk container → SMTP server _(optional)_ — e-mail alerts | 587 / 465 / 25 | TCP |
| kisk container → login.microsoftonline.com _(optional)_ — Microsoft 365 / Outlook.com alerts (OAuth 2.0) | 443 | TCP |
| Docker host → ghcr.io — image install / update | 443 | TCP |
| kisk (container or appliance) → Inventoried NAS _(optional)_ — NAS and shares: SMB 2/3 listing and inventory, read-only | 445 | TCP |
| kisk (container or appliance) → Inventoried NAS _(optional)_ — NAS and shares: NFS v4 (this port is enough) and NFS v3 | 2049 | TCP |
| kisk (container or appliance) → Inventoried NAS _(optional)_ — NFS v3, on top of 2049: portmapper and mountd (variable port, pin it on the NAS) | 111 + mountd | TCP |
| Scanning computer → Inventoried NAS _(optional)_ — scanner --share: share mounted by the computer when kisk cannot reach the NAS | 445 / 2049 | TCP |
| kisk container → NAS / backup server _(optional)_ — application backup to an SMB 2/3 share | 445 | TCP |
| kisk container → NAS / backup server _(optional)_ — backup to an NFS v3 export (portmapper, mountd, nfs; "insecure" export) | 111 / 2049 + mountd | TCP |
| kisk container → NAS / backup server _(optional)_ — backup to an SFTP server (pinned host key) | 22 | TCP |
| kisk container → Syslog server _(optional)_ — message on each backup (option) | 514 | UDP |
| Browser → kisk appliance — appliance: UI and API over HTTPS | 443 | TCP |
| Scanning computer → kisk appliance — appliance: scanner import (token kept by the system) | 443 | TCP |
| kisk appliance → DNS servers — appliance (and 53/TCP) | 53 | UDP |
| kisk appliance → NTP servers _(optional)_ — appliance | 123 | UDP |
| kisk appliance → github.com _(optional)_ — appliance: signed update images (or https mirror, or upload) | 443 | TCP |
| kisk appliance → Syslog server _(optional)_ — appliance: system log forwarding | 514 | UDP |

**Good to know**

- Behind an SSO portal, let /api/v1/ingest (KISK_TOKEN token), /api/v1/scanner/* and /api/v1/health (and their 1.x aliases /api/…) through without SSO.
- NAS and shares: outgoing flows from kisk, no port to open towards kisk. With NFS v4, 2049/TCP is enough. With NFS v3, also open 111/TCP and the mountd port, pinned on the NAS (then “mountd port” in the advanced options of the NAS). kisk connects from a source port above 1024: allow it on the export, or use the scanner.
- Web Bluetooth and Web Serial: Chrome or Edge, https:// page (or http://localhost).
- Immutable appliance: only 443/TCP is open (plus ping and DHCP replies); SSH closed by default (system access). The service listens on 8443, reachable only through the firewall redirection.

_Logos: Simple Icons (CC0). Names and logos shown are trademarks of their respective owners, used to identify the products._

_Generated by tools/docs/schema-ports.py from tools/docs/ports_data.py._
