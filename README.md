<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/kisk-logo-sombre.svg">
    <img alt="kisk" src="docs/logo/kisk-logo-clair.svg" height="64">
  </picture>
</h1>

**by [Komavil](https://komavil.eu)** · [GitHub](https://github.com/komavil) · [YouTube](https://www.youtube.com/@komavil)

**Find a file on your USB drives, SD cards and NAS**, even unplugged.
Version 0.0.1-alpha. *[Français](README.fr.md)*

| Disks | Labels |
|---|---|
| ![Disks](docs/screenshots/disks-en-dark.png) | ![Labels](docs/screenshots/labels-en-dark.png) |

## Install

[Latest release](https://github.com/komavil/kisk/releases)

| System | File |
|---|---|
| VMware | `kisk-<version>.ova` |
| Proxmox VE, Hyper-V, XCP-ng, KVM, server | `kisk-<version>-amd64.iso` |
| USB drive, no installation | `kisk-<version>-usb-amd64.img.xz` |
| Docker | `ghcr.io/komavil/kisk` |

```sh
git clone https://github.com/komavil/kisk && cd kisk/deploiement && ./installer.sh
```

## Features

- **Inventory** of drives and shares
- **Search** across all drives
- **Labels** with a QR code
- **Alerts** by e-mail
- **Sign-in**: local accounts, two-factor codes, Active Directory, Keycloak
- **Backup**, encrypted, by hand or scheduled
- **Updates** from the interface
- **Theme**: light or dark
- **Languages**: English, French

## Works with

Drives read from Linux or Windows; SMB and NFS shares; Niimbot, Brother, Dymo printers or A4 sheets.

## Documentation

[Network ports](docs/ports.en.md) · [API](docs/api.md) · [Build](docs/building.md) · [Changelog](CHANGELOG.md)

## License

[AGPL-3.0-or-later](LICENSE) — Gregory Roche and Claude Code.

> **Artificial intelligence is amazing — don't trust it.** Written with the help of an AI: check your backups 😊
