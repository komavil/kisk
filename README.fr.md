<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/kisk-logo-sombre.svg">
    <img alt="kisk" src="docs/logo/kisk-logo-clair.svg" height="64">
  </picture>
</h1>

**by [Komavil](https://komavil.eu)** · [GitHub](https://github.com/komavil) · [YouTube](https://www.youtube.com/@komavil)

**Retrouvez un fichier sur vos disques USB, cartes SD et NAS**, même débranchés.
Version 0.0.1-alpha. *[English](README.md)*

| Disques | Étiquettes |
|---|---|
| ![Disques](docs/screenshots/disks-fr-dark.png) | ![Étiquettes](docs/screenshots/labels-fr-dark.png) |

## Installation

[Dernière version](https://github.com/komavil/kisk/releases)

| Système | Fichier |
|---|---|
| VMware | `kisk-<version>.ova` |
| Proxmox VE, Hyper-V, XCP-ng, KVM, serveur | `kisk-<version>-amd64.iso` |
| Clé USB, sans installation | `kisk-<version>-usb-amd64.img.xz` |
| Docker | `ghcr.io/komavil/kisk` |

```sh
git clone https://github.com/komavil/kisk && cd kisk/deploiement && ./installer.sh
```

## Fonctions

- **Inventaire** des disques et des partages
- **Recherche** sur tous les disques
- **Étiquettes** avec QR code
- **Alertes** par e-mail
- **Connexion** : comptes locaux, double authentification, Active Directory, Keycloak
- **Sauvegarde** chiffrée, à la main ou planifiée
- **Mises à jour** depuis l'interface
- **Thème** : clair ou sombre
- **Langues** : français, anglais

## Compatible avec

Disques lus depuis Linux ou Windows ; partages SMB et NFS ; imprimantes Niimbot, Brother, Dymo ou feuilles A4.

## Documentation

[Ports réseau](docs/ports.md) · [API](docs/api.md) · [Construction](docs/building.md) · [Versions](CHANGELOG.md)

## Licence

[AGPL-3.0-or-later](LICENSE) — Gregory Roche et Claude Code.

> **L'intelligence artificielle est formidable, ne lui faites pas confiance.** Écrit avec l'aide d'une IA : vérifiez vos sauvegardes 😊
