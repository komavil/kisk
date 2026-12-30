# SPDX-License-Identifier: AGPL-3.0-or-later
"""SMB 2/3 en lecture seule, sur les objets bas niveau de smbprotocol (Connection, Session, TreeConnect, Open).

`smbclient` (couche haute de la même bibliothèque) n'est pas utilisé : il suit les renvois DFS vers d'autres serveurs et
les liens symboliques, donc sort du partage. Ici, un lien, une jonction ou un dossier DFS (attribut REPARSE_POINT)
est compté puis ignoré, jamais ouvert.

SMB 1 n'est pas parlé par smbprotocol. Avec un compte : signature exigée, chiffrement SMB 3 dès que le serveur le
propose, session « invité » refusée. Sans compte : session invité, que le protocole ne sait ni signer ni chiffrer.
L'identité du serveur (ServerGuid, donnée AVANT l'authentification) est comparée à celle approuvée avant l'envoi du
moindre jeton NTLM. [MS-SMB2], [MS-FSCC], [MS-SRVS] NetrShareEnum (opnum 15), [MS-RPCE] (PDU connexion).
"""
from __future__ import annotations

import logging
import struct
import uuid

from .erreurs import ErreurNas, propre

LECTURE = 0x00000001 | 0x00000080 | 0x00100000        # FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES | SYNCHRONIZE
TUYAU = 0x00000001 | 0x00000002 | 0x00000080 | 0x00000100 | 0x00020000 | 0x00100000
A_DOSSIER, A_RENVOI = 0x10, 0x400
FILE_DIRECTORY_INFORMATION = 1
TAMPON = 65536
PARTAGES_MAX = 2000
REPONSE_RPC_MAX = 4 << 20
EPOQUE = 11644473600                                   # 1601-01-01 -> 1970-01-01, en secondes
SRVSVC = uuid.UUID("4b324fc8-1670-01d3-1278-5a47bf6ee188")
NDR = uuid.UUID("8a885d04-1ceb-11c9-9fe8-08002b104860")

REFUS_ACCES = {0xC0000022, 0xC0000061, 0xC00000CA, 0xC000006E}
REFUS_AUTH = {0xC000006D, 0xC000006A, 0xC0000064, 0xC0000071, 0xC0000072, 0xC0000234, 0xC0000193, 0xC0000224,
              0xC000015B, 0xC000006F, 0xC0000070, 0xC000018D}
PERDUE = {0xC00000C9, 0xC0000203, 0xC000020C, 0xC000013C, 0xC000035C, 0xC0000466}


def statut(e) -> int | None:
    s = getattr(e, "status", None)
    return s if isinstance(s, int) else None


def traduire(e: Exception, contexte: str = "") -> ErreurNas:
    if isinstance(e, ErreurNas):
        return e
    s = statut(e)
    if s in REFUS_AUTH or type(e).__name__ == "SMBAuthenticationError":
        return ErreurNas("nas.smb_auth")
    if s in REFUS_ACCES:
        return ErreurNas("nas.refuse", objet=contexte)
    if s in (0xC00000CC, 0xC0000034, 0xC000003A):
        return ErreurNas("nas.absent", objet=contexte)
    if s == 0xC0000103:                              # Samba montre un lien interne comme un dossier : lien non suivi
        return ErreurNas("nas.lien")
    if s in PERDUE or (s is None and type(e).__name__ in ("SMBConnectionClosed", "TimeoutError", "ConnectionError")):
        return ErreurNas("nas.coupure", passagere=True)
    if s is not None:
        return ErreurNas("nas.smb_statut", code=f"0x{s:08X}")
    m = str(e)
    if "Failed to connect" in m:
        return ErreurNas("nas.injoignable", passagere=True, port=contexte or "445")
    if "authenticated as a guest" in m:
        return ErreurNas("nas.smb_invite")
    if "Connection timeout" in m or "timed out" in m:
        return ErreurNas("nas.coupure", passagere=True)
    if "supported dialect" in m.lower() or "does not support" in m.lower():
        return ErreurNas("nas.smb_version")
    return ErreurNas("nas.coupure", passagere=True, detail=type(e).__name__)


def nom_sur(nom: str) -> bool:
    """Nom d'entrée acceptable : un seul composant de chemin."""
    return bool(nom) and nom not in (".", "..") and not any(c in nom for c in "/\\\0") and len(nom) <= 255


def lire_dossier(b: bytes):
    """FILE_DIRECTORY_INFORMATION ([MS-FSCC] 2.4.10) : (nom, dossier, renvoi, taille, date). Tampon non sûr : chaque
    longueur est contrôlée, un décalage qui n'avance pas arrête la lecture."""
    pos, n = 0, len(b)
    while pos + 64 <= n:
        suivant, _, _, _, ecrit, _, taille, _, attr, lg = struct.unpack_from("<IIQQQQQQII", b, pos)
        if lg % 2 or pos + 64 + lg > n:
            raise ErreurNas("nas.reponse")
        nom = b[pos + 64:pos + 64 + lg].decode("utf-16-le", "replace")
        date = ecrit // 10_000_000 - EPOQUE if ecrit else None
        yield nom, bool(attr & A_DOSSIER), bool(attr & A_RENVOI), min(taille, 1 << 62), \
            date if date is not None and -EPOQUE <= date < 1 << 36 else None
        if not suivant:
            return
        if suivant < 64 + lg:
            raise ErreurNas("nas.reponse")
        pos += suivant


class SessionSmb:
    def __init__(self, nas: dict, delai: int = 15):
        self.nas, self.delai = nas, delai
        self.connexion = self.session = None
        self.identite = ""
        self.invite = not nas.get("utilisateur")
        self.protection = "aucune"
        self.dialecte = ""

    # ------------------------------------------------------------------ connexion
    def ouvrir(self, approuvee: str | None) -> "SessionSmb":
        from smbprotocol.connection import Connection
        from smbprotocol.session import Session
        for n in ("smbprotocol", "spnego"):
            logging.getLogger(n).setLevel(logging.CRITICAL)
        n = self.nas
        port = int(n.get("smb_port") or 445)
        try:
            self.connexion = Connection(uuid.uuid4(), n["ip"], port, require_signing=not self.invite)
            self.connexion.connect(timeout=self.delai)
        except Exception as e:                       # noqa: BLE001 - traduite
            raise traduire(e, str(port)) from None
        g = self.connexion.server_guid
        self.identite = str(g if isinstance(g, uuid.UUID) else uuid.UUID(bytes_le=bytes(g)[:16].ljust(16, b"\0")))
        d = int(self.connexion.dialect)
        self.dialecte = {0x202: "2.0.2", 0x210: "2.1", 0x300: "3.0", 0x302: "3.0.2", 0x311: "3.1.1"}.get(d, hex(d))
        if approuvee is None and not self.invite:    # premier contact : montrer l'identité, ne rien envoyer
            raise ErreurNas("nas.identite_inconnue", identite=self.identite)
        if approuvee is not None and self.identite != approuvee:
            raise ErreurNas("nas.identite_differente", identite=self.identite, attendue=approuvee)
        chiffrer = not self.invite and bool(self.connexion.supports_encryption)
        u = n.get("utilisateur") or "guest"
        if n.get("domaine"):
            u = f"{n['domaine']}\\{u}"
        try:
            self.session = Session(self.connexion, u, n.get("mot_de_passe") or "", require_encryption=chiffrer,
                                   hostname_override=n.get("adresse") or n["ip"], auth_protocol="ntlm")
            self.session.connect()
        except Exception as e:                       # noqa: BLE001
            raise traduire(e) from None
        if not self.session.signing_key:
            self.invite = True
        self.protection = "chiffree" if self.session.encrypt_data else "aucune" if self.invite else "signee"
        return self

    def fermer(self) -> None:
        if self.connexion is not None:
            try:
                self.connexion.disconnect(close=False)
            except Exception:                        # noqa: BLE001 - la connexion est abandonnée
                pass

    # ------------------------------------------------------------------ échanges (délai sur chaque réponse)
    def _echange(self, arbre, message):
        r = self.connexion.send(message, self.session.session_id, arbre.tree_connect_id)
        # resolve_symlinks=False : jamais de seconde ouverture vers la cible d'un lien
        return self.connexion.receive(r, timeout=self.delai * 2, resolve_symlinks=False), r

    def arbre(self, partage: str):
        from smbprotocol.tree import TreeConnect
        a = TreeConnect(self.session, f"\\\\{self.nas.get('adresse') or self.nas['ip']}\\{partage}")
        a.connect(require_secure_negotiate=not self.invite, use_dfs=False)
        return a

    def ouvrir_objet(self, arbre, chemin: str, tuyau: bool = False):
        """Ouverture sans attente infinie ; FILE_OPEN_REPARSE_POINT : le lien lui-même, jamais sa cible."""
        from smbprotocol.open import Open
        o = Open(arbre, chemin)
        options = 0x00000040 if tuyau else 0x00000001 | 0x00200000 | 0x00004000
        m, _ = o.create(2, TUYAU if tuyau else LECTURE, 0, 0x7, 1, options, send=False)
        rep, _ = self._echange(arbre, m)
        from smbprotocol.open import SMB2CreateResponse
        c = SMB2CreateResponse()
        c.unpack(rep["data"].get_value())
        o.file_id = c["file_id"].get_value()
        o.file_attributes = c["file_attributes"].get_value()
        return o

    def fermer_objet(self, arbre, o) -> None:
        m, _ = o.close(send=False)
        try:
            self._echange(arbre, m)
        except Exception as e:                       # noqa: BLE001
            if statut(e) is None:
                raise

    # ------------------------------------------------------------------ partages (srvsvc)
    def _rpc(self, arbre, o, pdu: bytes) -> bytes:
        """Une requête DCE/RPC par le tuyau nommé : écriture, puis lecture des fragments jusqu'au dernier."""
        from smbprotocol.open import SMB2ReadRequest, SMB2ReadResponse
        m, _ = o.write(pdu, send=False)
        self._echange(arbre, m)
        corps = b""
        reste = b""
        while True:
            while len(reste) < 16 or len(reste) < struct.unpack_from("<H", reste, 8)[0]:
                r = SMB2ReadRequest()
                r["length"], r["offset"], r["file_id"], r["minimum_count"] = TAMPON // 2, 0, o.file_id, 0
                try:
                    rep, _ = self._echange(arbre, r)
                    donnees = rep["data"].get_value()
                except Exception as e:               # noqa: BLE001
                    if statut(e) != 0x80000005:      # STATUS_BUFFER_OVERFLOW : la suite vient à la lecture suivante
                        raise
                    donnees = e.header["data"].get_value()
                x = SMB2ReadResponse()
                x.unpack(donnees)
                b = x["buffer"].get_value()
                if not b:
                    raise ErreurNas("nas.reponse")
                reste += b
                if len(reste) + len(corps) > REPONSE_RPC_MAX:
                    raise ErreurNas("nas.reponse")
            type_, drapeaux = reste[2], reste[3]
            lg, auth = struct.unpack_from("<HH", reste, 8)
            if lg < 24 or auth:
                raise ErreurNas("nas.reponse")
            frag, reste = reste[:lg], reste[lg:]
            if type_ in (12, 2):                     # bind_ack, response
                corps += frag[24:] if type_ == 2 else frag
            elif type_ == 3:                         # fault
                code = struct.unpack_from("<I", frag, 24)[0] if lg >= 28 else 0
                raise ErreurNas("nas.refuse", objet="srvsvc") if code == 5 else ErreurNas("nas.smb_statut", code=f"0x{code:08X}")
            else:
                raise ErreurNas("nas.reponse")
            if drapeaux & 2:
                return corps

    def partages(self) -> list[dict]:
        try:
            a = self.arbre("IPC$")
            o = self.ouvrir_objet(a, "srvsvc", tuyau=True)
            try:
                syntaxe = SRVSVC.bytes_le + struct.pack("<HH", 3, 0) + NDR.bytes_le + struct.pack("<I", 2)
                corps = struct.pack("<HHI", 4280, 4280, 0) + struct.pack("<BBHHBB", 1, 0, 0, 0, 1, 0) + syntaxe
                ack = self._rpc(a, o, struct.pack("<BBBBIHHI", 5, 0, 11, 3, 0x10, 16 + len(corps), 0, 1) + corps)
                # résultat de négociation : après l'adresse secondaire (longueur 16 bits, alignée sur 4)
                p = (26 + struct.unpack_from("<H", ack, 24)[0] + 3) & ~3
                if len(ack) < p + 6 or struct.unpack_from("<H", ack, p + 4)[0] != 0:
                    raise ErreurNas("nas.reponse")
                req = requete_share_enum(self.nas.get("adresse") or self.nas["ip"])
                pdu = struct.pack("<BBBBIHHI", 5, 0, 0, 3, 0x10, 24 + len(req), 0, 2) + struct.pack("<IHH", len(req), 0, 15) + req
                return lire_share_enum(self._rpc(a, o, pdu))
            finally:
                self.fermer_objet(a, o)
        except struct.error:
            raise ErreurNas("nas.reponse") from None
        except Exception as e:                       # noqa: BLE001
            raise traduire(e, "IPC$") from None

    def place(self, arbre, o) -> tuple[int, int] | None:
        """(total, libre) du volume, FileFsFullSizeInformation ; None si le serveur ne le dit pas."""
        from smbprotocol.open import SMB2QueryInfoRequest, SMB2QueryInfoResponse
        q = SMB2QueryInfoRequest()
        q["info_type"], q["file_info_class"], q["output_buffer_length"], q["file_id"] = 2, 7, 32, o.file_id
        try:
            rep, _ = self._echange(arbre, q)
            r = SMB2QueryInfoResponse()
            r.unpack(rep["data"].get_value())
            tot, _, libre, spu, bps = struct.unpack_from("<qqqII", r["buffer"].get_value())
        except struct.error:
            return None
        except Exception as e:                       # noqa: BLE001
            if statut(e) is None:
                raise
            return None
        t, f = tot * spu * bps, libre * spu * bps
        return (t, max(0, min(f, t))) if 0 < t < 1 << 62 else None

    def examiner(self, partage: str) -> dict:
        """Partage lisible ou refusé, place totale / libre."""
        try:
            a = self.arbre(partage)
        except Exception as e:                       # noqa: BLE001
            return self._refus(e, partage)
        try:
            o = self.ouvrir_objet(a, "")
            try:
                p = self.place(a, o)
                self._page(a, o, premier=True)       # droit de lister, pas seulement d'ouvrir
            finally:
                self.fermer_objet(a, o)
            return {"acces": "ok", "total": p[0] if p else 0, "libre": p[1] if p else 0}
        except Exception as e:                       # noqa: BLE001
            return self._refus(e, partage)
        finally:
            try:
                a.disconnect()
            except Exception:                        # noqa: BLE001
                pass

    @staticmethod
    def _refus(e: Exception, partage: str) -> dict:
        x = traduire(e, partage)
        if x.passagere:
            raise x from None
        return {"acces": "refuse" if x.cle == "nas.refuse" else "erreur", "cle": x.cle, "params": x.params}

    # ------------------------------------------------------------------ parcours
    def _page(self, arbre, o, premier: bool) -> bytes | None:
        from smbprotocol.open import SMB2QueryDirectoryRequest, SMB2QueryDirectoryResponse
        q = SMB2QueryDirectoryRequest()
        q["file_information_class"], q["flags"], q["file_index"] = FILE_DIRECTORY_INFORMATION, 1 if premier else 0, 0
        q["file_id"], q["output_buffer_length"], q["buffer"] = o.file_id, TAMPON, "*".encode("utf-16-le")
        try:
            rep, _ = self._echange(arbre, q)
        except Exception as e:                       # noqa: BLE001
            if statut(e) in (0x80000006, 0xC000000F):       # plus de fichiers / aucun fichier
                return None
            raise
        r = SMB2QueryDirectoryResponse()
        r.unpack(rep["data"].get_value())
        return r["buffer"].get_value()

    def racine(self, partage: str):
        try:
            return self.arbre(partage)
        except Exception as e:                       # noqa: BLE001
            raise traduire(e, partage) from None

    def dossier(self, arbre, chemin: str):
        """Entrées d'un dossier, page par page : (nom, dossier, renvoi, taille, date). `chemin` : séparateur « / »."""
        try:
            o = self.ouvrir_objet(arbre, chemin.replace("/", "\\"))
            try:
                if (o.file_attributes or 0) & A_RENVOI and chemin:
                    raise ErreurNas("nas.lien")      # remplacé par un lien entre la liste et l'ouverture
                premier = True
                while (b := self._page(arbre, o, premier)) is not None:
                    premier = False
                    vide = True
                    for e in lire_dossier(b):
                        vide = False
                        if e[0] not in (".", ".."):
                            yield e
                    if vide:
                        return
            finally:
                self.fermer_objet(arbre, o)
        except ErreurNas:
            raise
        except struct.error:
            raise ErreurNas("nas.reponse") from None
        except Exception as e:                       # noqa: BLE001
            raise traduire(e, propre(chemin)) from None


# ---------------------------------------------------------------------------------------------- NDR NetrShareEnum
def requete_share_enum(serveur: str) -> bytes:
    """NetrShareEnum(ServerName, niveau 1, conteneur vide, PreferedMaximumLength sans limite, ResumeHandle 0)."""
    s = ("\\\\" + serveur + "\0").encode("utf-16-le")
    n = len(s) // 2
    b = struct.pack("<IIII", 0x20000, n, 0, n) + s
    b += b"\0" * (-len(b) % 4)
    return b + struct.pack("<IIIII", 1, 1, 0x20004, 0, 0) + struct.pack("<I", 0xFFFFFFFF) + struct.pack("<II", 0x20008, 0)


def lire_share_enum(b: bytes) -> list[dict]:
    """Réponse NetrShareEnum niveau 1. Données non sûres : longueurs et nombre d'éléments bornés."""
    code = struct.unpack_from("<I", b, len(b) - 4)[0] if len(b) >= 4 else 1
    if code == 5:
        raise ErreurNas("nas.refuse", objet="srvsvc")
    if code not in (0, 234):                         # NERR_Success, ERROR_MORE_DATA
        raise ErreurNas("nas.smb_statut", code=f"0x{code:08X}")
    niveau, _, ptr = struct.unpack_from("<III", b, 0)
    if niveau != 1 or not ptr:
        raise ErreurNas("nas.reponse")
    n, tab = struct.unpack_from("<II", b, 12)
    if not tab or not n:
        return []
    if n > PARTAGES_MAX or struct.unpack_from("<I", b, 20)[0] != n:
        raise ErreurNas("nas.reponse")
    pos, fixes = 24, []
    for _ in range(n):
        fixes.append(struct.unpack_from("<III", b, pos))
        pos += 12

    def chaine() -> str:
        nonlocal pos
        maxi, dec, lg = struct.unpack_from("<III", b, pos)
        pos += 12
        if dec or lg > maxi or lg > 4096 or pos + 2 * lg > len(b):
            raise ErreurNas("nas.reponse")
        t = b[pos:pos + 2 * lg].decode("utf-16-le", "replace").rstrip("\0")
        pos += 2 * lg
        pos += -pos % 4
        return t
    sortie = []
    for pn, type_, pr in fixes:
        nom = chaine() if pn else ""
        rem = chaine() if pr else ""
        genre = type_ & 0xFFFF
        if genre != 0 or not nom_sur(nom) or len(nom) > 80 or any(not c.isprintable() for c in nom):
            continue                                 # imprimante, IPC$, périphérique, nom inutilisable
        sortie.append({"nom": nom, "commentaire": propre(rem, 256),
                       "special": bool(type_ & 0x80000000) or nom.endswith("$")})
    return sortie
