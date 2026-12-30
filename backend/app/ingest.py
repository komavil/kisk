# SPDX-License-Identifier: AGPL-3.0-or-later
"""kisk — import d'un rapport de scan (produit par scanner/kisk-scan.py ou .ps1).

Format du rapport (version 1) :
{
  "version": 1, "host": "pc-bureau", "scanned_at": "2026-12-20T14:05:40+01:00", "duration_s": 42.1,
  "disk": {"device": "sdb", "vendor": "WD", "model": "My Passport", "serial": "5758…", "size": 2000398934016,
           "transport": "usb", "rotational": true, "removable": false},
  "partitions": [
    {"number": 1, "device": "sdb1", "fstype": "exfat", "fslabel": "PHOTOS", "fsuuid": "1A2B-3C4D",
     "size": 2000397795328, "used": 1532000000000, "errors": 0,
     "entries": [["DCIM", 1, 0, 1563092523], ["DCIM/IMG_0001.JPG", 0, 4823011, 1563092523], …]}
  ]
}
entries : [chemin relatif à la racine du FS (séparateur /), est_dossier 0|1, taille, mtime epoch|null].
Un nouveau scan d'un même disque REMPLACE tout son index (partitions, fichiers).
"""
from __future__ import annotations

import io
import json
import math
import os
import posixpath
import re
import zlib
from datetime import datetime
from zoneinfo import ZoneInfo

from . import db

TZ = ZoneInfo("Europe/Paris")
MAX_ENTRIES = 20_000_000

CATEGORIES = {
    "photo": "jpg jpeg png gif bmp tif tiff heic heif webp raw cr2 cr3 nef arw dng orf rw2 raf psd xcf svg ico",
    "video": "mp4 mkv avi mov wmv flv webm m4v mpg mpeg mts m2ts ts vob 3gp ogv",
    "audio": "mp3 flac wav aac ogg oga m4a wma opus aiff alac ape mid midi",
    "document": "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp epub mobi html htm xml json yaml yml log",
    "archive": "zip rar 7z tar gz tgz bz2 xz zst lz4 cab",
    "code": "py js ts c h cpp hpp rs go java cs php rb sh ps1 bat psm1 sql css",
    "image-disque": "iso img vmdk vhd vhdx qcow2 ova ovf dmg wim esd vdi",
    "executable": "exe msi dll so deb rpm apk appimage bin sys",
}
EXT2CAT = {e: c for c, exts in CATEGORIES.items() for e in exts.split()}


def category(name: str) -> str:
    _, _, ext = name.rpartition(".")
    return EXT2CAT.get(ext.lower(), "autre") if "." in name else "autre"


def _s(v, n=200) -> str:
    return ("" if v is None else str(v)).strip()[:n]


def _i(v) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def disk_uid(d: dict, parts: list[dict]) -> str:
    serial = _s(d.get("serial"))
    if serial and set(serial) != {"0"}:
        return f"{_s(d.get('transport')) or 'autre'}:{_s(d.get('vendor'))}:{_s(d.get('model'))}:{serial}"
    uuids = sorted(_s(p.get("fsuuid")) for p in parts if _s(p.get("fsuuid")))
    if uuids:
        return "fs:" + ",".join(uuids)
    raise ValueError("disque sans numéro de série ni UUID de système de fichiers : identification impossible")


def guess_kind(d: dict) -> str:
    tr = _s(d.get("transport")).lower()
    if tr == "mmc" or _s(d.get("device")).startswith("mmcblk"):
        return "sd"
    if d.get("rotational"):
        return "hdd"
    if d.get("removable"):
        return "cle"
    return "ssd"


def _norm(p: str) -> str:
    p = str(p).replace("\\", "/").strip("/")
    p = posixpath.normpath("/" + p)
    return p


def _now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _iso(s) -> str:
    try:
        return datetime.fromisoformat(str(s)).astimezone(TZ).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return _now()


def _duree(v) -> float:
    """Durée annoncée par le scanner, finie et bornée (« 1e999 » rendrait les statistiques illisibles)."""
    try:
        d = float(v or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return min(max(d, 0.0), 1e9) if math.isfinite(d) else 0.0


def inserer_entrees(con, disk_id: int, pid: int, entries: list) -> tuple[int, int, int]:
    """Insère les entrées d'une partition ou d'un partage (vide la liste) ; (fichiers, dossiers, octets)."""
    if len(entries) > MAX_ENTRIES:
        raise ValueError(f"trop d'entrées ({len(entries)})")
    # Dossiers : taille cumulée + nb d'enfants directs ; dossiers implicites ajoutés.
    dirs: dict[str, list[int]] = {"/": [0, 0, None]}
    files: list[tuple] = []
    for e in entries:
        if not isinstance(e, (list, tuple)) or len(e) < 3:
            continue
        path = _norm(e[0])
        if path == "/":
            continue
        is_dir = bool(e[1])
        size = _i(e[2])
        mtime = e[3] if len(e) > 3 and isinstance(e[3], (int, float)) else None
        if is_dir:
            dirs.setdefault(path, [0, 0, None])[2] = int(mtime) if mtime is not None else None
        else:
            files.append((path, size, int(mtime) if mtime is not None else None))
    # enregistrer les ancêtres manquants
    for path in list(dirs) + [f[0] for f in files]:
        par = posixpath.dirname(path)
        while par not in dirs:
            dirs[par] = [0, 0, None]
            par = posixpath.dirname(par)
    for path in dirs:
        if path != "/":
            dirs[posixpath.dirname(path)][1] += 1
    for path, size, _ in files:
        par = posixpath.dirname(path)
        dirs[par][1] += 1
        while True:
            dirs[par][0] += size
            if par == "/":
                break
            par = posixpath.dirname(par)
    def rows(dirs=dirs, files=files, pid=pid):  # générateur : pas de seconde copie de l'index en mémoire
        for path, v in dirs.items():
            if path != "/":
                yield (disk_id, pid, path, posixpath.dirname(path), posixpath.basename(path), 1, v[0], v[2],
                       None, v[1])
        for path, size, mt in files:
            name = posixpath.basename(path)
            yield (disk_id, pid, path, posixpath.dirname(path), name, 0, size, mt, category(name), None)
    entries.clear()  # libère le JSON brut de la partition
    con.executemany(
        "INSERT INTO files(disk_id, partition_id, path, parent, name, is_dir, size, mtime, category, child_count)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)", rows(),
    )
    return len(files), len(dirs) - 1, dirs["/"][0]


def code_libre(con) -> str:
    """Code immuable suivant (KD-0001…), commun aux disques et aux NAS."""
    nxt = con.execute("SELECT COALESCE(MAX(id),0)+1 FROM disks").fetchone()[0]
    while con.execute("SELECT 1 FROM disks WHERE code=?", (f"KD-{nxt:04d}",)).fetchone():
        nxt += 1
    return f"KD-{nxt:04d}"


def ingest(report: dict) -> dict:
    if not isinstance(report, dict) or report.get("version") != 1:
        raise ValueError("rapport invalide (version 1 attendue)")
    if report.get("nas") is not None:
        return ingest_nas(report)
    d = report.get("disk")
    parts = report.get("partitions")
    if not isinstance(d, dict) or not isinstance(parts, list):
        raise ValueError("rapport invalide : disk/partitions manquants")  # noqa: TRY004 (ValueError -> HTTP 422)
    uid = disk_uid(d, parts)
    host = _s(report.get("host"), 100)
    at = _iso(report.get("scanned_at"))
    transport = _s(d.get("transport")).lower() or "autre"
    if transport not in ("usb", "mmc"):
        transport = "autre"

    with db.tx(attente=db.ATTENTE_LONGUE) as con:
        row = con.execute("SELECT id, code FROM disks WHERE uid=?", (uid,)).fetchone()
        created = row is None
        if created:
            code = code_libre(con)
            name = _s(d.get("model")) or (parts[0].get("fslabel") if parts else "") or code
            cur = con.execute(
                "INSERT INTO disks(code, uid, name, vendor, model, serial, transport, kind, size, first_seen)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (code, uid, _s(name), _s(d.get("vendor")), _s(d.get("model")), _s(d.get("serial")),
                 transport, guess_kind(d), _i(d.get("size")), at),
            )
            disk_id = cur.lastrowid
        else:
            disk_id, code = row["id"], row["code"]
            db.purge_fts(con, disk_id)
            con.execute("DELETE FROM files WHERE disk_id=?", (disk_id,))
            con.execute("DELETE FROM partitions WHERE disk_id=?", (disk_id,))

        total_files = total_dirs = total_used = total_errors = total_bytes = 0
        for p in parts:
            if not isinstance(p, dict):
                continue
            cur = con.execute(
                "INSERT INTO partitions(disk_id, number, device, fstype, fslabel, fsuuid, size, used)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (disk_id, _i(p.get("number")), _s(p.get("device"), 50), _s(p.get("fstype"), 30),
                 _s(p.get("fslabel"), 100), _s(p.get("fsuuid"), 100), _i(p.get("size")), _i(p.get("used"))),
            )
            pid = cur.lastrowid
            total_used += _i(p.get("used"))
            total_errors += _i(p.get("errors"))
            entries = p.get("entries") or []
            if not isinstance(entries, list):
                raise ValueError("rapport invalide : entries")
            nf, nd, octets = inserer_entrees(con, disk_id, pid, entries)
            con.execute("UPDATE partitions SET file_count=? WHERE id=?", (nf, pid))
            total_files += nf
            total_dirs += nd
            total_bytes += octets

        db.fill_fts(con, disk_id)
        con.execute(
            "UPDATE disks SET vendor=?, model=?, serial=?, size=?, used=?, file_count=?, dir_count=?,"
            " last_scan=?, last_host=? WHERE id=?",
            (_s(d.get("vendor")), _s(d.get("model")), _s(d.get("serial")), _i(d.get("size")),
             min(total_used or total_bytes, _i(d.get("size")) or (total_used or total_bytes)), total_files, total_dirs, at, host, disk_id),
        )
        con.execute(
            "INSERT INTO scans(disk_id, at, host, file_count, bytes, duration_s, errors) VALUES (?,?,?,?,?,?,?)",
            (disk_id, at, host, total_files, total_bytes, _duree(report.get("duration_s")), total_errors),
        )
    return {"disk_id": disk_id, "code": code, "created": created, "files": total_files, "dirs": total_dirs}


def ingest_nas(report: dict) -> dict:
    """Partages inventoriés par un scanner (partage déjà monté, chemin UNC) :
      "nas": {"adresse": "nas.example", "nom": "NAS"},
      "partitions": [{"proto": "smb", "partage": "photos", "size", "used", "errors", "entries"}]
    Le NAS est reconnu à son adresse ; seuls les partages du rapport sont remplacés. Le rapport ne change jamais la
    connexion d'un NAS déclaré (adresse, protocoles, identifiants, identité), seulement le contenu de ses partages."""
    import secrets
    from .nas.adresses import normaliser
    from .nas.erreurs import ErreurNas, propre
    n, parts = report.get("nas"), report.get("partitions")
    if not isinstance(n, dict) or not isinstance(parts, list) or not parts:
        raise ValueError("rapport invalide : nas/partitions manquants")  # noqa: TRY004
    try:
        adresse = normaliser(n.get("adresse"))
    except ErreurNas:
        raise ValueError("rapport invalide : adresse du NAS") from None
    voulus = []
    for p in parts:
        nom = str((p or {}).get("partage") or "") if isinstance(p, dict) else ""
        proto = p.get("proto") if isinstance(p, dict) else None
        if proto not in ("smb", "nfs") or not 0 < len(nom) <= 1024 or not nom.isprintable() \
                or ".." in nom.replace("\\", "/").split("/") or not isinstance(p.get("entries") or [], list):
            raise ValueError("rapport invalide : partage du NAS")
        nom = "/" + nom.strip("/") if proto == "nfs" else nom.replace("\\", "/").strip("/")
        if not nom:
            raise ValueError("rapport invalide : partage du NAS")
        voulus.append((proto, nom, p))
    host, at = _s(report.get("host"), 100), _iso(report.get("scanned_at"))
    if datetime.fromisoformat(at).timestamp() > datetime.now(TZ).timestamp():
        at = datetime.now(TZ).isoformat(timespec="seconds")          # horloge du poste en avance
    f = dos = err = octets = 0
    with db.tx(attente=db.ATTENTE_LONGUE) as con:
        row = con.execute("SELECT d.id, d.code FROM nas n JOIN disks d ON d.id=n.disk_id WHERE n.adresse=?",
                          (adresse,)).fetchone()
        created = row is None
        if created:
            code = code_libre(con)
            disk_id = con.execute(
                "INSERT INTO disks(code, uid, name, transport, kind, first_seen) VALUES (?,?,?,?,?,?)",
                (code, "nas:" + secrets.token_hex(8), propre(n.get("nom") or adresse, 120), "nas", "nas", at)).lastrowid
            con.execute("INSERT INTO nas(disk_id, adresse, secret) VALUES (?,?,?)",
                        (disk_id, adresse, "nas-" + secrets.token_hex(8)))
        else:
            disk_id, code = row["id"], row["code"]
        for proto, nom, p in voulus:
            r = con.execute("SELECT partition_id, origine, acces, bilan FROM partages WHERE disk_id=? AND proto=?"
                            + (" AND nom=? COLLATE NOCASE" if proto == "smb" else " AND nom=?"),
                            (disk_id, proto, nom)).fetchone()
            if r and r["origine"] == "serveur" and r["acces"] == "ok" and json.loads(r["bilan"]).get("par") == "serveur":
                raise ValueError("partage déjà inventorié par kisk lui-même")
            pid = r[0] if r else creer_partage(con, disk_id, proto, nom, "scanner")
            db.purge_fts_partition(con, pid)
            con.execute("DELETE FROM files WHERE partition_id=?", (pid,))
            nf, nd, no = inserer_entrees(con, disk_id, pid, p.get("entries") or [])
            db.fill_fts_partition(con, pid)
            con.execute("UPDATE partitions SET size=?, used=?, file_count=? WHERE id=?",
                        (_i(p.get("size")), _i(p.get("used")), nf, pid))
            con.execute("UPDATE partages SET releve_le=?, bilan=? WHERE partition_id=?",
                        (at, json.dumps({"fichiers": nf, "dossiers": nd, "octets": no, "erreurs": _i(p.get("errors")),
                                         "source": host, "par": "scanner"}), pid))
            f, dos, err, octets = f + nf, dos + nd, err + _i(p.get("errors")), octets + no
        db.recalculer_nas(con, disk_id)
        con.execute("UPDATE disks SET last_scan=?, last_host=? WHERE id=?", (at, host, disk_id))
        con.execute("INSERT INTO scans(disk_id, at, host, file_count, bytes, duration_s, errors) VALUES (?,?,?,?,?,?,?)",
                    (disk_id, at, host, f, octets, _duree(report.get("duration_s")), err))
    return {"disk_id": disk_id, "code": code, "created": created, "files": f, "dirs": dos}


def creer_partage(con, disk_id: int, proto: str, nom: str, origine: str = "serveur") -> int:
    num = con.execute("SELECT COALESCE(MAX(number),0)+1 FROM partitions WHERE disk_id=?", (disk_id,)).fetchone()[0]
    pid = con.execute("INSERT INTO partitions(disk_id, number, device, fstype, fslabel) VALUES (?,?,?,?,?)",
                      (disk_id, num, proto, proto, nom)).lastrowid
    con.execute("INSERT INTO partages(partition_id, disk_id, proto, nom, origine) VALUES (?,?,?,?,?)",
                (pid, disk_id, proto, nom, origine))
    return pid


MIO = 1024**2
BLOC = MIO   # lecture et décompression par blocs de 1 Mio


class RapportTropGros(ValueError):
    """Rapport au-delà des bornes d'import (corps reçu ou JSON décompressé) : HTTP 413."""


def _borne_mio(nom: str, defaut: int) -> int:
    try:
        v = int(os.environ.get(nom, "").strip() or defaut)
    except ValueError:
        v = defaut
    return (v if v > 0 else defaut) * MIO


def max_corps() -> int:
    """Taille maximale du corps reçu (rapport compressé ou non) : KISK_IMPORT_MAX_CORPS_MIO, défaut 256 Mio."""
    return _borne_mio("KISK_IMPORT_MAX_CORPS_MIO", 256)


def max_json() -> int:
    """Taille maximale du JSON décompressé : KISK_IMPORT_MAX_JSON_MIO, défaut 512 Mio (bombe gzip)."""
    return _borne_mio("KISK_IMPORT_MAX_JSON_MIO", 512)


def parse_body(raw, limite: int | None = None) -> dict:
    """Rapport JSON (gzip accepté, reconnu à son en-tête 1f 8b) lu depuis des octets ou un fichier binaire.

    La décompression se fait en flux, bloc par bloc, avec une sortie bornée : elle s'arrête dès que le JSON dépasse
    `limite` (défaut max_json()) sans jamais produire plus de limite + 1 octet en mémoire."""
    limite = max_json() if limite is None else limite
    f = io.BytesIO(raw) if isinstance(raw, (bytes, bytearray, memoryview)) else raw
    tete = f.read(2)
    if tete == b"\x1f\x8b":
        d = zlib.decompressobj(wbits=31)
        out = bytearray()
        entree = tete
        while entree and not d.eof:
            morceau = entree
            while morceau and not d.eof:
                out += d.decompress(morceau, limite + 1 - len(out))
                if len(out) > limite:
                    raise RapportTropGros("rapport décompressé trop gros")
                morceau = d.unconsumed_tail
            entree = f.read(BLOC)
        if not d.eof:
            raise ValueError("rapport gzip tronqué")
    else:
        out = bytearray(tete)
        out += f.read(limite + 1 - len(out))
        if len(out) > limite:
            raise RapportTropGros("rapport trop gros")
    return json.loads(out)


TAG_RE = re.compile(r"^[\w .+-]{1,40}$", re.UNICODE)
