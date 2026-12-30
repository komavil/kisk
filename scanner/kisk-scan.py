#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""kisk-scan — scanner Linux de kisk (Python 3.9+, bibliothèque standard uniquement).

Détecte les disques USB et cartes SD/MMC branchés, monte en LECTURE SEULE les partitions non montées
(udisksctl, sans root ; sinon mount -o ro si lancé en root), liste tout leur contenu, puis envoie le rapport
au serveur kisk (ou l'écrit dans un fichier). Rien n'est jamais écrit sur les disques scannés.
Avec --share, inventorie un partage de NAS déjà monté : utile quand le serveur kisk ne joint pas ce NAS.

  python3 kisk-scan.py --list                                   # lister les disques USB/SD détectés
  python3 kisk-scan.py --server https://kisk.example.com --token JETON          # scanner tous les disques USB/SD
  python3 kisk-scan.py --server URL --token JETON --device sdb                 # un seul disque
  python3 kisk-scan.py --device sdb --out rapport.json.gz                      # sans réseau : rapport dans un fichier
  python3 kisk-scan.py --server URL --token JETON --send rapport.json.gz       # envoyer un rapport existant
  python3 kisk-scan.py --server URL --token JETON --share /mnt/photos          # un partage NAS déjà monté (SMB ou NFS)
  python3 kisk-scan.py --server URL --token JETON --share /mnt/x --nas nas.example --share-name photos --proto smb
Le jeton peut aussi venir de la variable d'environnement KISK_TOKEN.
"""
from __future__ import annotations

import argparse
import gzip
import http.client
import json
import os
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime

VERSION = "1.1.0"
SKIP_FS = {"swap", "LVM2_member", "linux_raid_member", "crypto_LUKS", "zfs_member", "BitLocker", ""}


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def lsblk() -> list[dict]:
    cols = "NAME,KNAME,PATH,TYPE,TRAN,RM,HOTPLUG,ROTA,SIZE,MODEL,VENDOR,SERIAL,FSTYPE,LABEL,UUID,MOUNTPOINT,PARTN"
    for c in (cols, cols.replace(",PARTN", "")):
        r = subprocess.run(["lsblk", "-J", "-b", "-o", c], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout).get("blockdevices", [])
    raise SystemExit(f"lsblk a échoué : {r.stderr.strip()}")


def _b(v) -> bool:
    return v in (True, 1, "1", "true")


def is_usb_or_sd(dev: dict) -> bool:
    if dev.get("type") != "disk":
        return False
    tran = (dev.get("tran") or "").lower()
    return tran in ("usb", "mmc") or dev.get("name", "").startswith("mmcblk")


def clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def volumes(dev: dict) -> list[dict]:
    """Partitions porteuses d'un FS ; le disque lui-même s'il est formaté sans table de partitions."""
    kids = dev.get("children") or []
    if not kids:
        return [dev] if dev.get("fstype") else []
    out = []
    for k in kids:
        out.append(k)
        out.extend(c for c in (k.get("children") or []) if c.get("fstype"))  # ex. LUKS ouvert
    return out


def partn(v: dict) -> int:
    if v.get("partn"):
        return int(v["partn"])
    m = re.search(r"(\d+)$", v.get("name", ""))
    return int(m.group(1)) if m and v.get("type") == "part" else 0


def mount_ro(v: dict) -> tuple[str | None, str | None]:
    """Retourne (point de montage, méthode de démontage) ; (None, None) si impossible."""
    dev = v.get("path") or "/dev/" + v["name"]
    if shutil.which("udisksctl"):
        r = subprocess.run(["udisksctl", "mount", "--no-user-interaction", "-b", dev, "-o", "ro"],
                           capture_output=True, text=True)
        m = re.search(r" at (.+?)\.?$", r.stdout.strip())
        if r.returncode == 0 and m:
            return m.group(1), "udisks"
        log(f"  udisksctl : {(r.stderr or r.stdout).strip()}")
    if os.geteuid() == 0:
        d = tempfile.mkdtemp(prefix="kisk-")
        r = subprocess.run(["mount", "-o", "ro,nodev,nosuid,noexec", dev, d], capture_output=True, text=True)
        if r.returncode == 0:
            return d, "root"
        os.rmdir(d)
        log(f"  mount : {r.stderr.strip()}")
    return None, None


def umount(v: dict, mp: str, how: str) -> None:
    dev = v.get("path") or "/dev/" + v["name"]
    if how == "udisks":
        subprocess.run(["udisksctl", "unmount", "--no-user-interaction", "-b", dev], capture_output=True)
    elif how == "root":
        subprocess.run(["umount", mp], capture_output=True)
        try:
            os.rmdir(mp)
        except OSError:
            pass


# dossiers de service des NAS, comme les exclusions par défaut du serveur
SHARE_EXCLUDE = ("@Recycle", "#recycle", "$RECYCLE.BIN", "System Volume Information", "@eaDir", ".snapshot",
                 ".snapshots", "~snapshot", ".zfs", "@Recently-Snapshot", "lost+found")


def mounts() -> list[tuple[str, str, str]]:
    """(source, point de montage, type) de /proc/self/mounts, échappements octaux décodés."""
    def dec(v: str) -> str:
        return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), v)
    out = []
    with open("/proc/self/mounts", encoding="utf-8", errors="surrogateescape") as f:
        for ln in f:
            c = ln.split(" ")
            if len(c) >= 3:
                out.append((dec(c[0]), dec(c[1]), c[2]))
    return out


def share_origin(path: str, table: list[tuple[str, str, str]]) -> tuple[str, str, str] | None:
    """(protocole, NAS, partage) d'un dossier d'après son montage cifs / nfs ou son chemin gvfs ; None si inconnu."""
    m = re.search(r"/gvfs/smb-share:([^/]*)(/.*)?$", path)
    if m:
        kv = dict(x.split("=", 1) for x in m[1].split(",") if "=" in x)
        if kv.get("server") and kv.get("share"):
            return "smb", kv["server"], (kv["share"] + (m[2] or "")).strip("/")
    best = None
    for src, mp, fs in table:
        if (path == mp or path.startswith(mp.rstrip("/") + "/")) and (best is None or len(mp) >= len(best[1])):
            best = (src, mp, fs)
    if best is None:
        return None
    src, mp, fs = best
    sub = path[len(mp.rstrip("/")):].strip("/")
    if fs in ("cifs", "smb3", "smbfs"):
        parts = [x for x in src.replace("\\", "/").split("/") if x]
        if len(parts) >= 2:
            return "smb", parts[0], "/".join(parts[1:] + ([sub] if sub else []))
    if fs in ("nfs", "nfs4"):
        m = re.match(r"^(\[[0-9A-Fa-f:.%]+\]|[^:]+):(/.*)$", src)
        if m:
            return "nfs", m[1].strip("[]"), "/" + "/".join(x for x in (m[2].strip("/"), sub) if x)
    return None


def scan_share(path: str, nas: str | None, name: str | None, proto: str | None, label: str | None,
               exclude: list[str]) -> dict:
    t0 = time.time()
    path = os.path.realpath(path)
    if not os.path.isdir(path):
        raise SystemExit(f"dossier introuvable : {path}")
    o = share_origin(path, mounts())
    proto, nas, name = proto or (o[0] if o else None), nas or (o[1] if o else None), name or (o[2] if o else None)
    if not (proto and nas and name):
        raise SystemExit(f"{path} n'est pas un partage SMB / NFS monté : préciser --nas, --share-name et --proto")
    log(f"  {proto} {nas} {name} ({path}) : parcours…")
    entries, errors = walk(path, tuple(exclude))
    log(f"  {len(entries)} éléments, {errors} erreur(s) de lecture")
    try:
        sv = os.statvfs(path)
        size, used = sv.f_blocks * sv.f_frsize, (sv.f_blocks - sv.f_bfree) * sv.f_frsize
    except OSError:
        size = used = 0
    return {
        "version": 1, "scanner": f"kisk-scan.py {VERSION}", "host": socket.gethostname(),
        "scanned_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "nas": {"adresse": nas, "nom": label or nas},
        "partitions": [{"proto": proto, "partage": name, "size": size, "used": used, "errors": errors,
                        "entries": entries}],
        "duration_s": round(time.time() - t0, 1),
    }


def walk(root: str, exclude: tuple = ()) -> tuple[list, int]:
    """Parcours sans suivre les liens ni changer de FS. entries = [chemin, dossier, taille, mtime]."""
    skip = {x.casefold() for x in exclude}
    entries, errors = [], 0
    root_dev = os.lstat(root).st_dev
    stack = [""]
    while stack:
        rel = stack.pop()
        try:
            it = os.scandir(os.path.join(root, rel) if rel else root)
        except OSError:
            errors += 1
            continue
        with it:
            for e in it:
                if skip and e.name.casefold() in skip:
                    continue
                p = f"{rel}/{e.name}" if rel else e.name
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    errors += 1
                    continue
                try:
                    p.encode("utf-8")
                except UnicodeEncodeError:  # nom non UTF-8 : conservé lisible
                    p = p.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
                if stat.S_ISDIR(st.st_mode):
                    entries.append([p, 1, 0, int(st.st_mtime)])
                    if st.st_dev == root_dev:
                        stack.append(f"{rel}/{e.name}" if rel else e.name)
                elif stat.S_ISREG(st.st_mode):
                    entries.append([p, 0, st.st_size, int(st.st_mtime)])
    return entries, errors


def scan_disk(dev: dict) -> dict:
    t0 = time.time()
    rep = {
        "version": 1, "scanner": f"kisk-scan.py {VERSION}", "host": socket.gethostname(),
        "scanned_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "disk": {
            "device": dev["name"], "vendor": clean(dev.get("vendor")), "model": clean(dev.get("model")),
            "serial": clean(dev.get("serial")), "size": int(dev.get("size") or 0),
            "transport": (dev.get("tran") or ("mmc" if dev["name"].startswith("mmcblk") else "")).lower(),
            "rotational": _b(dev.get("rota")), "removable": _b(dev.get("rm")),
        },
        "partitions": [],
    }
    for v in volumes(dev):
        part = {"number": partn(v), "device": v["name"], "fstype": v.get("fstype") or "",
                "fslabel": clean(v.get("label")), "fsuuid": v.get("uuid") or "",
                "size": int(v.get("size") or 0), "used": 0, "errors": 0, "entries": []}
        rep["partitions"].append(part)
        if part["fstype"] in SKIP_FS:
            log(f"  {v['name']} : {part['fstype'] or 'sans FS'}, contenu non lisible, ignoré")
            continue
        mp, how = v.get("mountpoint"), None
        if not mp:
            mp, how = mount_ro(v)
            if not mp:
                log(f"  {v['name']} : montage impossible, contenu non indexé")
                part["errors"] = 1
                continue
        try:
            log(f"  {v['name']} ({part['fstype']}) monté sur {mp} : parcours…")
            sv = os.statvfs(mp)
            part["used"] = (sv.f_blocks - sv.f_bfree) * sv.f_frsize
            part["entries"], part["errors"] = walk(mp)
            log(f"  {v['name']} : {len(part['entries'])} éléments, {part['errors']} erreur(s) de lecture")
        finally:
            if how:
                umount(v, mp, how)
    rep["duration_s"] = round(time.time() - t0, 1)
    return rep


ESSAIS = 10                           # nouveaux envois du même rapport, espacés de 15 à 60 s


class SansRedirection(urllib.request.HTTPRedirectHandler):
    """Une redirection est une erreur : urllib renverrait le jeton à l'adresse indiquée."""

    def redirect_request(self, *a, **k):
        return None


def send(server: str, token: str, data: bytes, cafile: str | None) -> dict:
    req = urllib.request.Request(server.rstrip("/") + "/api/v1/ingest", data=data, method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        "User-Agent": f"kisk-scan/{VERSION}"})
    ouvrir = urllib.request.build_opener(SansRedirection, urllib.request.HTTPSHandler(
        context=ssl.create_default_context(cafile=cafile) if cafile else None)).open
    # kisk redémarre pendant sa mise à jour, ou reçoit un autre rapport : l'inventaire déjà lu n'est pas perdu. Renvoyer le
    # même rapport est sans effet de plus (il remplace le contenu du disque)
    for essai in range(ESSAIS + 1):
        attente = 15
        try:
            with ouvrir(req, timeout=600) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            erreur = f"envoi refusé : HTTP {e.code} {e.read().decode(errors='replace')}"
            repasser = (e.headers.get("Retry-After") or "").strip()
            if not (e.code in (429, 503) and re.fullmatch("[0-9]{1,6}", repasser)) and e.code not in (502, 504):
                raise SystemExit(erreur)
            attente = min(max(int(repasser), 1), 60) if e.code in (429, 503) else 15
        except (urllib.error.URLError, ConnectionError, http.client.HTTPException) as e:
            raison = getattr(e, "reason", e)
            erreur = f"serveur injoignable : {raison}"
            if not isinstance(raison, (ConnectionError, http.client.HTTPException)):      # nom inconnu, certificat refusé, délai
                raise SystemExit(erreur)
        if essai < ESSAIS:
            log(f"  {erreur} ; nouvel essai dans {attente} s ({essai + 1}/{ESSAIS})")
            time.sleep(attente)
    raise SystemExit(erreur)


def human(n: int) -> str:
    for u in ("o", "Ko", "Mo", "Go", "To"):
        if n < 1000 or u == "To":
            return f"{n:.0f} {u}" if u == "o" else f"{n:.1f} {u}"
        n /= 1000
    return str(n)


def deliver(a, rep: dict, label: str, single: bool) -> None:
    """Rapport écrit dans un fichier (--out) ou envoyé au serveur."""
    data = gzip.compress(json.dumps(rep, ensure_ascii=False, separators=(",", ":")).encode(), 6)
    if a.out:
        out = a.out if single else re.sub(r"(\.json(\.gz)?)?$", f"-{label}\\1", a.out, count=1)
        with open(out, "wb") if out.endswith(".gz") else open(out, "w", encoding="utf-8") as f:
            f.write(data if out.endswith(".gz") else json.dumps(rep, ensure_ascii=False))
        log(f"  rapport écrit : {out}")
        return
    r = send(a.server, a.token, data, a.cafile)
    log(f"  envoyé : {r.get('code')} ({'nouveau' if r.get('created') else 'mis à jour'}), "
        f"{r.get('files')} fichiers, {r.get('dirs')} dossiers")
    print(json.dumps(r, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser(description="Scanner kisk : disques USB et cartes SD → serveur kisk")
    ap.add_argument("--server", help="URL du serveur kisk (ex. https://kisk.example.com)")
    ap.add_argument("--token", default=os.environ.get("KISK_TOKEN"), help="jeton d'import (ou $KISK_TOKEN)")
    ap.add_argument("--device", action="append", help="disque à scanner (sdb, mmcblk0…) ; répétable")
    ap.add_argument("--share", action="append", metavar="DOSSIER",
                    help="partage de NAS déjà monté à inventorier (cifs, nfs, gvfs) ; répétable")
    ap.add_argument("--nas", help="avec --share : adresse du NAS, telle que déclarée dans kisk (défaut : celle du montage)")
    ap.add_argument("--share-name", help="avec --share : nom du partage ou chemin de l'export (défaut : celui du montage)")
    ap.add_argument("--proto", choices=("smb", "nfs"), help="avec --share : protocole (défaut : celui du montage)")
    ap.add_argument("--nas-name", help="avec --share : nom donné au NAS s'il est nouveau dans kisk")
    ap.add_argument("--exclude", action="append", metavar="NOM",
                    help="avec --share : dossier ou fichier à ignorer, à tout niveau ; remplace la liste par défaut")
    ap.add_argument("--list", action="store_true", help="lister les disques USB/SD détectés, sans scanner")
    ap.add_argument("--out", help="écrire le rapport dans ce fichier (.json ou .json.gz) au lieu de l'envoyer")
    ap.add_argument("--send", help="envoyer un rapport déjà écrit (--out) au serveur")
    ap.add_argument("--cafile", help="certificat d'AC à faire confiance (HTTPS interne)")
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args()

    if a.send:
        if not (a.server and a.token):
            ap.error("--send exige --server et --token")
        with open(a.send, "rb") as f:
            data = f.read()
        print(json.dumps(send(a.server, a.token, data, a.cafile), ensure_ascii=False))
        return

    if a.share:
        if not a.out and not (a.server and a.token):
            ap.error("--server et --token requis (ou --out FICHIER)")
        if a.share_name and len(a.share) > 1:
            ap.error("--share-name : un seul --share à la fois")
        for i, d in enumerate(a.share, 1):
            log(f"Partage {d}")
            deliver(a, scan_share(d, a.nas, a.share_name, a.proto, a.nas_name, a.exclude or list(SHARE_EXCLUDE)),
                    f"partage{i}", len(a.share) == 1)
        return

    devs = lsblk()
    if a.device:
        want = {d.removeprefix("/dev/") for d in a.device}
        sel = [d for d in devs if d.get("name") in want]
        missing = want - {d["name"] for d in sel}
        if missing:
            raise SystemExit(f"disque introuvable : {', '.join(sorted(missing))}")
    else:
        sel = [d for d in devs if is_usb_or_sd(d)]

    if a.list or not sel:
        if not sel:
            log("Aucun disque USB ni carte SD détecté.")
        for d in sel:
            vols = ", ".join(f"{v['name']}:{v.get('fstype') or '?'}:{clean(v.get('label')) or '-'}"
                             for v in volumes(d)) or "aucune partition lisible"
            print(f"{d['name']:10} {(d.get('tran') or '-'):5} {human(int(d.get('size') or 0)):>9}  "
                  f"{clean(d.get('vendor'))} {clean(d.get('model'))}  série={clean(d.get('serial')) or '-'}  [{vols}]")
        return

    if not a.out and not (a.server and a.token):
        ap.error("--server et --token requis (ou --out FICHIER)")

    for d in sel:
        log(f"Scan de {d['name']} — {clean(d.get('vendor'))} {clean(d.get('model'))} ({human(int(d.get('size') or 0))})")
        rep = scan_disk(d)
        deliver(a, rep, d["name"], len(sel) == 1)


if __name__ == "__main__":
    main()
