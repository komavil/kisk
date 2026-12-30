# SPDX-License-Identifier: AGPL-3.0-or-later
"""NFS v3 et v4 en lecture seule, sans montage ni droit root.

- liste des exports : RPC portmapper v2 (GETPORT) puis MOUNT v3 (EXPORT), l'équivalent de « showmount -e » (RFC 1833,
  RFC 1813 annexe I). libnfs sait le faire (mount_getexports) mais rend NULL sans dire pourquoi et n'accepte pas de
  port : ces deux appels sont écrits ici ;
- NFS v4 sans MOUNT : dossiers de la pseudo-racine (RFC 7530 § 7.3) par libnfs ;
- parcours : libnfs (celle des sauvegardes de ksocle), une session par relevé.

Un client non-root utilise un port source > 1023 : l'export doit l'accepter (« insecure » sous Linux), sinon le serveur
répond « accès refusé » ; le message le dit."""
from __future__ import annotations

import ctypes
import os
import re
import secrets
import socket
import struct

from .adresses import locales_permises
from .erreurs import ErreurNas, propre

PORTMAP, NFS, MOUNT = 100000, 100003, 100005
EXPORTS_MAX = 2000
REPONSE_MAX = 4 << 20
DOSSIER, FICHIER, LIEN = 2, 1, 5                       # ftype3 (RFC 1813)
PSEUDO_PROFONDEUR = 6
PSEUDO_TEST = 50                                       # sous-dossiers essayés pour reconnaître un dossier intermédiaire


class _Heure(ctypes.Structure):
    _fields_ = [("s", ctypes.c_long), ("us", ctypes.c_long)]


class _Entree(ctypes.Structure):
    pass


_Entree._fields_ = [("next", ctypes.POINTER(_Entree)), ("name", ctypes.c_char_p), ("inode", ctypes.c_uint64),
                    ("type", ctypes.c_uint32), ("mode", ctypes.c_uint32), ("size", ctypes.c_uint64),
                    ("atime", _Heure), ("mtime", _Heure), ("ctime", _Heure), ("uid", ctypes.c_uint32),
                    ("gid", ctypes.c_uint32), ("nlink", ctypes.c_uint32), ("dev", ctypes.c_uint64)]


class _Place(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("bsize", "frsize", "blocks", "bfree", "bavail", "files", "ffree",
                                               "favail", "fsid", "flag", "namemax")]


class _Stat(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("dev", "ino", "mode", "nlink", "uid", "gid", "rdev", "size", "blksize",
                                               "blocks", "atime", "mtime", "ctime", "ans", "mns", "cns", "used")]


# ---------------------------------------------------------------------------------------------- RPC (portmapper, MOUNT)
def _recevoir(s: socket.socket, n: int) -> bytes:
    b = bytearray()
    while len(b) < n:
        x = s.recv(min(n - len(b), 65536))
        if not x:
            raise ErreurNas("nas.reponse")
        b += x
    return bytes(b)


def appel_rpc(ip: str, port: int, prog: int, vers: int, proc: int, args: bytes, delai: float) -> bytes:
    """Un appel ONC RPC v2 sur TCP (RFC 5531), AUTH_NONE ; rend le résultat après l'en-tête de réponse."""
    xid = secrets.randbits(32)
    m = struct.pack(">IIIIII", xid, 0, 2, prog, vers, proc) + b"\0" * 16 + args
    try:
        with socket.create_connection((ip, port), timeout=delai) as s:
            s.sendall(struct.pack(">I", 0x80000000 | len(m)) + m)
            corps, dernier = b"", False
            while not dernier:
                t = struct.unpack(">I", _recevoir(s, 4))[0]
                dernier, lg = bool(t & 0x80000000), t & 0x7FFFFFFF
                if lg + len(corps) > REPONSE_MAX or (not lg and not dernier):
                    raise ErreurNas("nas.reponse")
                corps += _recevoir(s, lg)
    except OSError:
        raise ErreurNas("nas.injoignable", passagere=True, port=port) from None
    try:
        x, type_, etat = struct.unpack_from(">III", corps, 0)
        if x != xid or type_ != 1:
            raise ErreurNas("nas.reponse")
        if etat != 0:                                # MSG_DENIED (version RPC ou authentification)
            raise ErreurNas("nas.nfs_refus_rpc")
        lg = struct.unpack_from(">I", corps, 16)[0]
        pos = 20 + ((lg + 3) & ~3)
        etat = struct.unpack_from(">I", corps, pos)[0]
    except struct.error:
        raise ErreurNas("nas.reponse") from None
    if etat != 0:
        raise ErreurNas("nas.nfs_service", prog=prog, version=vers)
    return corps[pos + 4:]


def port_de(ip: str, prog: int, vers: int, delai: float) -> int:
    # port 111 imposé par le protocole ; KISK_NAS_PORTMAP : faux serveur des tests seulement
    pm = int(os.environ.get("KISK_NAS_PORTMAP", "111")) if locales_permises() else 111
    r = appel_rpc(ip, pm, PORTMAP, 2, 3, struct.pack(">IIII", prog, vers, 6, 0), delai)
    p = struct.unpack_from(">I", r)[0] if len(r) >= 4 else 0
    return p if 0 < p < 65536 else 0


def chemin_sur(c: str) -> bool:
    return c.startswith("/") and len(c) <= 1024 and "\0" not in c and ".." not in c.split("/") \
        and all(x.isprintable() for x in c)


def lire_exports(b: bytes) -> list[dict]:
    """Réponse de MOUNTPROC3_EXPORT : liste chaînée XDR (chemin, liste de groupes)."""
    pos, sortie = 0, []

    def u32() -> int:
        nonlocal pos
        v = struct.unpack_from(">I", b, pos)[0]
        pos += 4
        return v

    def texte(maxi: int) -> str:
        nonlocal pos
        n = u32()
        if n > maxi or pos + n > len(b):
            raise ErreurNas("nas.reponse")
        t = b[pos:pos + n].decode("utf-8", "replace")
        pos += (n + 3) & ~3
        return t
    try:
        while u32():
            c, groupes, n = texte(1024), [], 0
            while u32():
                g = texte(255)
                n += 1
                if len(groupes) < 8:
                    groupes.append(propre(g, 60))
            if len(sortie) >= EXPORTS_MAX:
                raise ErreurNas("nas.reponse")
            if chemin_sur(c):
                c = "/" + c.strip("/")
                if all(x["nom"] != c for x in sortie):
                    sortie.append({"nom": c, "special": False,
                                   "commentaire": ", ".join(groupes) + (" …" if n > len(groupes) else "")})
    except struct.error:
        raise ErreurNas("nas.reponse") from None
    return sortie


# ---------------------------------------------------------------------------------------------- libnfs
def bibliotheque():
    from ksocle.destinations import libnfs
    from ksocle.erreurs import ErreurSauvegarde
    try:
        lib = libnfs()
    except ErreurSauvegarde:
        raise ErreurNas("nas.libnfs") from None
    vp, cp, i = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    for nom, res, args in (("nfs_parse_url_incomplete", vp, [vp, cp]), ("nfs_destroy_url", None, [vp]),
                           ("nfs_statvfs64", i, [vp, cp, ctypes.POINTER(_Place)]),
                           ("nfs_lstat64", i, [vp, cp, ctypes.POINTER(_Stat)])):
        f = getattr(lib, nom)
        f.restype, f.argtypes = res, args
    return lib


class SessionNfs:
    def __init__(self, nas: dict, delai: int = 15):
        self.nas, self.delai = nas, delai
        self.lib = bibliotheque()
        self._ports: dict[int, int] = {}

    def fermer(self) -> None:
        pass

    # ------------------------------------------------------------------ version et ports
    def _port_nfs(self) -> int:
        return int(self.nas.get("nfs_port") or 2049)

    def _port_mount(self) -> int:
        fixe = int(self.nas.get("mountd_port") or 0)
        if fixe:
            return fixe
        if MOUNT not in self._ports:
            self._ports[MOUNT] = port_de(self.nas["ip"], MOUNT, 3, self.delai)
        return self._ports[MOUNT]

    def _v3(self) -> bool:
        if int(self.nas.get("mountd_port") or 0):
            return True
        if NFS not in self._ports:
            self._ports[NFS] = port_de(self.nas["ip"], NFS, 3, self.delai)
        return bool(self._ports[NFS])

    def partages(self) -> tuple[list[dict], int]:
        """(partages, version). MOUNT d'abord ; injoignable ou absent : pseudo-racine NFS v4."""
        try:
            p = self._port_mount()
            if p:
                v = 3 if self._v3() else 4
                return lire_exports(appel_rpc(self.nas["ip"], p, MOUNT, 3, 5, b"", self.delai)), v
            cause = ErreurNas("nas.nfs_service", prog=MOUNT, version=3)
        except ErreurNas as e:
            cause = e
        try:
            return self.pseudo_racine(), 4
        except ErreurNas as e:
            # les deux voies échouent : si la v4 répond mais refuse, c'est elle qui renseigne le mieux
            raise (e if e.cle not in ("nas.injoignable", "nas.nfs_erreur") else cause) from None

    # ------------------------------------------------------------------ contexte libnfs
    def monter(self, export: str, version: int):
        lib = self.lib
        ctx = lib.nfs_init_context()
        if not ctx:
            raise ErreurNas("nas.libnfs")
        args = f"version={version}&auto-traverse-mounts=0&dircache=0&autoreconnect=0&nfsport={self._port_nfs()}"
        try:
            if version == 3:
                p = self._port_mount()
                if not p:
                    raise ErreurNas("nas.nfs_service", prog=MOUNT, version=3)
                args += f"&mountport={p}"
            u = lib.nfs_parse_url_incomplete(ctx, f"nfs://x/?{args}".encode())
            if not u:
                raise ErreurNas("nas.libnfs")
            lib.nfs_destroy_url(u)
            lib.nfs_set_timeout(ctx, self.delai * 1000)
            r = lib.nfs_mount(ctx, self.nas["ip"].encode(), export.encode())
            if r != 0:
                e = self._erreur(ctx, r, export)
                # libnfs ne dit pas toujours pourquoi MOUNT échoue : la question est reposée en direct
                raise (self._refus_mount(export) or e if version == 3 and not e.passagere else e)
            return ctx
        except BaseException:
            lib.nfs_destroy_context(ctx)
            raise

    def _refus_mount(self, export: str) -> ErreurNas | None:
        """Motif de refus donné par MOUNTPROC3_MNT (mountstat3, RFC 1813 § 5.1.5)."""
        c = export.encode()
        args = struct.pack(">I", len(c)) + c + b"\0" * (-len(c) % 4)
        try:
            r = appel_rpc(self.nas["ip"], self._port_mount(), MOUNT, 3, 1, args, self.delai)
            etat = struct.unpack_from(">I", r)[0]
        except ErreurNas as e:
            return ErreurNas("nas.nfs_refuse", objet=export) if e.cle == "nas.nfs_refus_rpc" else None
        except struct.error:
            return None
        # 0 : MOUNT accepte mais le service NFS refuse ensuite (port source > 1023, export sans « insecure »)
        return ErreurNas("nas.nfs_refuse", objet=export) if etat in (0, 1, 13) else \
            ErreurNas("nas.absent", objet=export) if etat in (2, 20) else None

    def demonter(self, ctx) -> None:
        self.lib.nfs_destroy_context(ctx)

    def _erreur(self, ctx, code: int, objet: str) -> ErreurNas:
        d = (self.lib.nfs_get_error(ctx) or b"").decode("utf-8", "replace")
        n = -code
        if n in (1, 13) or re.search(r"ACCES|NFS[34]?ERR_PERM|WRONGSEC|TOOWEAK|denied", d):
            return ErreurNas("nas.nfs_refuse", objet=objet)
        if n in (2, 20) or "NOENT" in d:
            return ErreurNas("nas.absent", objet=objet)
        if n in (110, 111, 113, 104, 32, 101) or re.search(r"timed? ?out|connect|reset|closed|nfs_service failed", d, re.I):
            return ErreurNas("nas.coupure", passagere=True)
        return ErreurNas("nas.nfs_erreur", passagere=n == 5, detail=d[:160])

    # ------------------------------------------------------------------ lecture
    def dossier(self, ctx, chemin: str):
        """Entrées d'un dossier : (nom brut, type ftype3, taille, date, système de fichiers)."""
        lib, dh = self.lib, ctypes.c_void_p()
        r = lib.nfs_opendir(ctx, os.fsencode("/" + chemin), ctypes.byref(dh))
        if r != 0:
            raise self._erreur(ctx, r, propre(chemin or "/"))
        try:
            while True:
                p = lib.nfs_readdir(ctx, dh)
                if not p:
                    return
                e = ctypes.cast(p, ctypes.POINTER(_Entree)).contents
                nom = e.name or b""
                if nom in (b".", b".."):
                    continue
                yield nom, e.type, min(e.size, 1 << 62), e.mtime.s if -(1 << 34) < e.mtime.s < 1 << 36 else None, e.dev
        finally:
            lib.nfs_closedir(ctx, dh)

    def place(self, ctx) -> tuple[int, int, int] | None:
        """(total, libre, identifiant du système de fichiers)."""
        p = _Place()
        if self.lib.nfs_statvfs64(ctx, b"/", ctypes.byref(p)) != 0:
            return None
        u = p.frsize or p.bsize
        t, f = p.blocks * u, p.bfree * u
        return (t, min(f, t), p.fsid) if 0 < t < 1 << 62 else (0, 0, p.fsid)

    def dev(self, ctx, chemin: str = "/") -> int | None:
        s = _Stat()
        return s.dev if self.lib.nfs_lstat64(ctx, os.fsencode(chemin), ctypes.byref(s)) == 0 else None

    def examiner(self, export: str, version: int) -> dict:
        try:
            ctx = self.monter(export, version)
            try:
                p = self.place(ctx)
                for _ in self.dossier(ctx, ""):      # droit de lister
                    break
                return {"acces": "ok", "total": p[0] if p else 0, "libre": p[1] if p else 0}
            finally:
                self.demonter(ctx)
        except ErreurNas as e:
            return {"acces": "refuse" if e.cle in ("nas.nfs_refuse", "nas.refuse") else "erreur", "cle": e.cle,
                    "params": e.params}

    def fsid(self, chemin: str) -> int | None:
        """Identifiant du système de fichiers d'un dossier v4 : libnfs ne le donne que pour la racine d'une session."""
        ctx = self.monter("/" + chemin, 4)
        try:
            p = self.place(ctx)
            return p[2] if p else None
        finally:
            self.demonter(ctx)

    def _mene_ailleurs(self, sous: list[str], ici: int | None) -> bool:
        """Un des sous-dossiers est-il un autre système de fichiers, ou un export refusé à kisk (NFS4ERR_PERM) ?"""
        for x in sous[:PSEUDO_TEST]:
            try:
                if self.fsid(x) != ici:
                    return True
            except ErreurNas as e:
                if e.passagere:
                    raise
                if e.cle == "nas.nfs_refuse":
                    return True
        return False

    def pseudo_racine(self) -> list[dict]:
        """NFS v4 sans MOUNT : la pseudo-racine ne montre que les dossiers qui mènent à un export (RFC 7530 § 7.3). Un
        export est un dossier qui contient des fichiers, qui est vide, ou dont le système de fichiers (fsid) diffère de la
        racine sans qu'un autre commence juste dessous : Linux donne un fsid propre aussi aux dossiers intermédiaires
        (/srv, /srv/data, puis l'export /srv/data/nfs)."""
        ctx = self.monter("/", 4)
        try:
            base, sortie, pile = self.fsid(""), [], [("", 0)]
            while pile and len(sortie) < 200:
                c, prof = pile.pop()
                sous, fichiers = [], False
                try:
                    ici = self.fsid(c) if c else base
                    for nom, type_, *_ in self.dossier(ctx, c):
                        t = os.fsdecode(nom)
                        if type_ == DOSSIER and len(sous) < 200 and chemin_sur("/" + t) and "/" not in t:
                            sous.append(f"{c}/{t}" if c else t)
                        elif type_ == FICHIER:
                            fichiers = True
                except ErreurNas as e:
                    if e.passagere:
                        raise
                    sortie.append(c)                 # export visible mais refusé : montré comme tel
                    continue
                if fichiers or not sous or prof >= PSEUDO_PROFONDEUR or ici != base and not self._mene_ailleurs(sous, ici):
                    if c or fichiers:
                        sortie.append(c)
                    continue
                pile += [(x, prof + 1) for x in sous]
            return [{"nom": "/" + c, "commentaire": "", "special": False} for c in sorted(set(sortie))]
        finally:
            self.demonter(ctx)
