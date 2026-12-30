# SPDX-License-Identifier: AGPL-3.0-or-later
"""NAS : déclaration, liste des partages, file des relevés et planification.

Un relevé s'écrit d'abord dans une base à part (<données>/releves/<n>.sqlite) : kisk.sqlite reste libre pendant les
heures que peut durer le parcours. À la fin seulement, UNE transaction remplace les fichiers du partage et son index plein
texte. Coupure, annulation ou arrêt de kisk : la base à part est jetée, l'inventaire précédent est intact. Un relevé
interrompu repart du début (3 essais, espacés). Un seul relevé à la fois (mémoire et charge du NAS bornées)."""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from ksocle.admin.messages import MESSAGES as MESSAGES_SOCLE
from ksocle.admin.messages import Refus, texte

from .. import db
from ksocle.appliance import travaux
from ..ingest import TZ, category, code_libre, creer_partage
from .adresses import normaliser, resoudre
from .erreurs import ErreurNas, propre
from .messages import MESSAGES

MESSAGES_SOCLE.update(MESSAGES)
log = logging.getLogger("kisk.nas")

EXCLUSIONS_DEFAUT = ["@Recycle", "#recycle", "$RECYCLE.BIN", "System Volume Information", "@eaDir", ".snapshot",
                     ".snapshots", "~snapshot", ".zfs", "@Recently-Snapshot", "lost+found"]
DELAI_LISTE = 120
ESSAIS = (60, 300, 900)                                 # attente avant chaque nouvel essai, en secondes
LIGNE_MAX = 64 << 10
GARDER_RELEVES = 20
ARRET_NAS = ("nas.smb_auth", "nas.delai", "nas.identite_inconnue", "nas.identite_differente", "nas.mdp_illisible")
OCTETS_MAX = 4 << 30                                    # base de travail d'un relevé
PLACE_MIN = 512 << 20                                   # place toujours laissée sur le disque de données
CONNEXION = ("adresse", "smb_port", "utilisateur", "domaine")
UTIL_RE = re.compile(r"^[^\x00-\x1f:/\\@\s]{1,104}$|^[^\x00-\x1f:/\\\s]{1,200}$")
DOMAINE_RE = re.compile(r"^[A-Za-z0-9._-]{0,64}$")


def maintenant() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def refus(e: ErreurNas, code: int = 422) -> Refus:
    return Refus(code, e.cle, **e.params)


def lien(proto: str, adresse: str, partage: str, chemin: str = "/") -> str | None:
    """Adresse copiable d'un fichier du NAS. Un nom avec un caractère de contrôle ou d'inversion d'écriture n'a pas de
    lien SMB : collé dans une fenêtre, il ne désignerait pas ce qu'on lit."""
    v6 = ":" in adresse
    if proto == "nfs":
        c = partage.rstrip("/") + ("" if chemin == "/" else chemin)
        return f"nfs://{f'[{adresse}]' if v6 else adresse}{quote(c or '/')}"
    c = "\\".join(x for x in (partage.strip("/") + chemin).split("/") if x)
    if not c.isprintable():
        return None
    return f"\\\\{adresse.replace(':', '-') + '.ipv6-literal.net' if v6 else adresse}\\{c}"


class ServiceNas:
    def __init__(self, socle):
        self.socle = socle
        self.dossier = db.db_path().parent / "releves"
        self._processus: set[subprocess.Popen] = set()
        self._listes: set[int] = set()
        self._verrou = threading.Lock()
        self._reveil = threading.Event()
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None
        self.courant: dict | None = None                # relevé en cours : progression, processus
        socle.sauvegarde.exclure.append("releves/*")

    # ------------------------------------------------------------------ secrets (scellés par le socle, AES-256-GCM)
    def _mdp(self, r) -> str:
        """Mot de passe du compte ; un secret présent mais illisible n'est jamais remplacé par un mot de passe vide."""
        m = self.socle.sauvegarde._desceller(r["secret"])
        if not m and (r["mdp_requis"] or self.socle.acces.lire_secret(r["secret"])):
            raise ErreurNas("nas.mdp_illisible")
        return m

    def _poser_mdp(self, nom: str, valeur: str) -> None:
        if valeur:
            self.socle.sauvegarde._sceller(nom, valeur)
        else:
            self.socle.acces.effacer_secret(nom)

    # ------------------------------------------------------------------ lecture
    def ligne(self, con, disk_id: int):
        r = con.execute("SELECT n.*, d.code, d.name, d.location, d.notes, d.tags, d.color, d.size, d.used, d.file_count,"
                        " d.dir_count, d.last_scan FROM nas n JOIN disks d ON d.id=n.disk_id WHERE n.disk_id=?",
                        (disk_id,)).fetchone()
        if not r:
            raise Refus(404, "nas.inconnu")
        return r

    @staticmethod
    def _erreur(d: dict | None, langue: str) -> dict | None:
        if not d or not d.get("cle"):
            return None
        return {"key": d["cle"], "detail": texte(d["cle"], langue, **(d.get("params") or {}))}

    def vue(self, con, r, langue: str, admin: bool) -> dict:
        etat = json.loads(r["liste_etat"])
        planif = json.loads(r["planif"])
        v = {"id": r["disk_id"], "code": r["code"], "nom": r["name"], "adresse": r["adresse"], "smb": bool(r["smb"]),
             "nfs": bool(r["nfs"]), "emplacement": r["location"], "notes": r["notes"], "etiquettes": json.loads(r["tags"]),
             "couleur": r["color"], "taille": r["size"], "utilise": r["used"], "fichiers": r["file_count"],
             "dossiers": r["dir_count"], "dernier_releve": r["last_scan"], "liste_le": r["liste_le"],
             "protection": r["protection"], "identite": r["identite"],
             "identite_a_approuver": r["identite_vue"] if r["identite_vue"] != r["identite"] else None,
             "liste": {p: {"ok": bool(e.get("ok")), "version": e.get("version"), "erreur": self._erreur(e, langue)}
                       for p, e in etat.items() if p in ("smb", "nfs")},
             "masquer_admin": bool(r["masquer_admin"]), "exclusions": json.loads(r["exclusions"]),
             "profondeur": r["profondeur"], "max_entrees": r["max_entrees"], "duree_min": r["duree_min"],
             "mdp_refuse": bool(r["mdp_refuse"]), "planif": planif, "prochain": self.prochain(planif), "partages": []}
        if admin:
            v |= {"utilisateur": r["utilisateur"], "domaine": r["domaine"], "smb_port": r["smb_port"],
                  "nfs_port": r["nfs_port"], "mountd_port": r["mountd_port"],
                  "mot_de_passe_defini": bool(self.socle.acces.lire_secret(r["secret"]))}
        derniers = {x["partition_id"]: x for x in con.execute(
            "SELECT * FROM releves WHERE id IN (SELECT MAX(id) FROM releves WHERE disk_id=? GROUP BY partition_id)",
            (r["disk_id"],))}
        for p in con.execute("SELECT s.*, t.size, t.used, t.file_count FROM partages s JOIN partitions t"
                             " ON t.id=s.partition_id WHERE s.disk_id=? ORDER BY s.proto DESC, lower(s.nom)",
                             (r["disk_id"],)):
            v["partages"].append({
                "id": p["partition_id"], "proto": p["proto"], "nom": p["nom"], "commentaire": p["commentaire"],
                "special": bool(p["special"]), "acces": p["acces"], "version": p["version"] or None,
                "erreur": self._erreur(json.loads(p["acces_detail"] or "{}"), langue), "present": bool(p["present"]),
                "choisi": bool(p["choisi"]), "origine": p["origine"], "taille": p["size"], "utilise": p["used"],
                "libre": max(0, p["size"] - p["used"]) if p["size"] else None, "fichiers": p["file_count"],
                "releve_le": p["releve_le"], "bilan": json.loads(p["bilan"]),
                "lien": lien(p["proto"], r["adresse"], p["nom"]),
                "releve": self._vue_releve(derniers.get(p["partition_id"]), langue)})
        return v

    def _vue_releve(self, x, langue: str) -> dict | None:
        if x is None:
            return None
        d = json.loads(x["detail"])
        v = {"id": x["id"], "etat": x["etat"], "origine": x["origine"], "demandeur": x["demandeur"], "cree": x["cree"],
             "debut": x["debut"], "fin": x["fin"], "essais": x["essais"], "erreur": self._erreur(d, langue),
             "reprise": datetime.fromtimestamp(x["apres"], TZ).isoformat(timespec="seconds")
             if x["etat"] == "attente" and x["apres"] > time.time() else None}
        c = self.courant
        if c and c["id"] == x["id"]:
            v["progression"] = {k: c[k] for k in ("fichiers", "dossiers", "octets", "chemin", "etape")}
        return v

    # ------------------------------------------------------------------ déclaration
    def _controler(self, c: dict, avant: dict) -> dict:
        """Champs d'un NAS venus de l'interface ; ce qui manque garde la valeur d'avant."""
        if not isinstance(c, dict):
            raise Refus(400, "corps.json")
        s = dict(avant)

        def txt(cle: str, maxi: int, lignes: bool = False) -> None:
            if cle in c:
                v = c[cle] if c[cle] is not None else ""
                if not isinstance(v, str) or len(v) > maxi or any((ord(x) < 32 and not (lignes and x in "\r\n\t")) or 0xD800 <= ord(x) < 0xE000 for x in v):
                    raise Refus(422, "nas.champ", champ=cle)
                s[cle] = v.strip()

        def ent(cle: str, mini: int, maxi: int) -> None:
            if cle in c:
                v = c[cle]
                if not isinstance(v, int) or isinstance(v, bool) or not mini <= v <= maxi:
                    raise Refus(422, "nas.champ", champ=f"{cle} ({mini} – {maxi})")
                s[cle] = v
        for k, n in (("nom", 120), ("emplacement", 200), ("utilisateur", 200), ("domaine", 64)):
            txt(k, n)
        txt("notes", 5000, True)
        for k in ("smb_port", "nfs_port", "mountd_port"):
            ent(k, 0, 65535)
        ent("profondeur", 1, 64)
        ent("max_entrees", 1000, 5_000_000)
        ent("duree_min", 1, 1440)
        for k in ("smb", "nfs", "masquer_admin"):
            if k in c:
                if not isinstance(c[k], bool):
                    raise Refus(422, "nas.champ", champ=k)
                s[k] = c[k]
        if "adresse" in c:
            try:
                s["adresse"] = normaliser(c["adresse"])
            except ErreurNas as e:
                raise refus(e) from None
        if not s.get("adresse"):
            raise Refus(422, "nas.adresse")
        if not s["smb"] and not s["nfs"]:
            raise Refus(422, "nas.proto")
        s["nom"] = s["nom"] or s["adresse"]
        if s["utilisateur"] and not UTIL_RE.match(s["utilisateur"]):
            raise Refus(422, "nas.champ", champ="utilisateur")
        if not DOMAINE_RE.match(s["domaine"]):
            raise Refus(422, "nas.champ", champ="domaine")
        if "exclusions" in c:
            x = c["exclusions"]
            if not isinstance(x, list) or len(x) > 50 or any(
                    not isinstance(m, str) or not 0 < len(m.strip()) <= 200 or not m.isprintable() for m in x):
                raise Refus(422, "nas.champ", champ="exclusions")
            s["exclusions"] = list(dict.fromkeys(m.strip() for m in x))
        if "planif" in c:
            s["planif"] = self._planif(c["planif"])
        return s

    @staticmethod
    def _planif(p) -> dict:
        if not isinstance(p, dict) or not isinstance(p.get("actif"), bool):
            raise Refus(422, "nas.champ", champ="planif")
        freq, heure, jour = p.get("frequence", "semaine"), p.get("heure", "03:00"), p.get("jour", 6)
        if freq not in ("jour", "semaine") or not isinstance(heure, str) \
                or not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", heure) \
                or not isinstance(jour, int) or isinstance(jour, bool) or not 0 <= jour <= 6:
            raise Refus(422, "nas.champ", champ="planif")
        return {"actif": p["actif"], "frequence": freq, "heure": heure, "jour": jour}

    @staticmethod
    def _mot_de_passe(c: dict) -> str | None:
        m = c.get("mot_de_passe")
        if m is None or m == "":
            return None
        if not isinstance(m, str) or len(m) > 256 or any(ord(x) < 32 or 0xD800 <= ord(x) < 0xE000 for x in m):
            raise Refus(422, "nas.champ", champ="mot_de_passe")
        return m

    def creer(self, c: dict) -> int:
        s = self._controler(c, {"nom": "", "adresse": "", "emplacement": "", "notes": "", "smb": True, "nfs": False,
                                "utilisateur": "", "domaine": "", "smb_port": 0, "nfs_port": 0, "mountd_port": 0,
                                "masquer_admin": True, "exclusions": EXCLUSIONS_DEFAUT, "profondeur": 32,
                                "max_entrees": 1_000_000, "duree_min": 360,
                                "planif": {"actif": False, "frequence": "semaine", "heure": "03:00", "jour": 6}})
        mdp, secret = self._mot_de_passe(c), "nas-" + secrets.token_hex(8)
        with db.tx() as con:
            self._adresse_libre(con, s["adresse"], 0)
            did = con.execute("INSERT INTO disks(code, uid, name, transport, kind, location, notes, first_seen)"
                              " VALUES (?,?,?,?,?,?,?,?)",
                              (code_libre(con), "nas:" + secrets.token_hex(8), s["nom"], "nas", "nas", s["emplacement"],
                               s["notes"], maintenant())).lastrowid
            con.execute("INSERT INTO nas(disk_id, adresse, secret, planif_dernier) VALUES (?,?,?,?)",
                        (did, s["adresse"], secret, maintenant()))
            self._ecrire(con, did, s)
            if mdp and s["utilisateur"]:
                self._poser_mdp(secret, mdp)
                con.execute("UPDATE nas SET mdp_requis=1 WHERE disk_id=?", (did,))
        return did

    @staticmethod
    def _adresse_libre(con, adresse: str, sauf: int) -> None:
        r = con.execute("SELECT d.code FROM nas n JOIN disks d ON d.id=n.disk_id WHERE n.adresse=? AND n.disk_id<>?",
                        (adresse, sauf)).fetchone()
        if r:
            raise Refus(409, "nas.adresse_prise", support=r[0])

    @staticmethod
    def _ecrire(con, did: int, s: dict) -> None:
        con.execute("UPDATE disks SET name=?, location=?, notes=? WHERE id=?",
                    (s["nom"], s["emplacement"], s["notes"], did))
        con.execute("UPDATE nas SET adresse=?, smb=?, nfs=?, smb_port=?, nfs_port=?, mountd_port=?, utilisateur=?,"
                    " domaine=?, masquer_admin=?, exclusions=?, profondeur=?, max_entrees=?, duree_min=?, planif=?"
                    " WHERE disk_id=?",
                    (s["adresse"], s["smb"], s["nfs"], s["smb_port"], s["nfs_port"], s["mountd_port"],
                     s["utilisateur"], s["domaine"], s["masquer_admin"], json.dumps(s["exclusions"], ensure_ascii=False),
                     s["profondeur"], s["max_entrees"], s["duree_min"], json.dumps(s["planif"]), did))

    def modifier(self, did: int, c: dict) -> list[str]:
        """Rend les champs changés (jamais leurs valeurs secrètes)."""
        with db.tx() as con:
            r = self.ligne(con, did)
            avant = {"nom": r["name"], "adresse": r["adresse"], "emplacement": r["location"], "notes": r["notes"],
                     "smb": bool(r["smb"]), "nfs": bool(r["nfs"]), "utilisateur": r["utilisateur"],
                     "domaine": r["domaine"], "smb_port": r["smb_port"], "nfs_port": r["nfs_port"],
                     "mountd_port": r["mountd_port"], "masquer_admin": bool(r["masquer_admin"]),
                     "exclusions": json.loads(r["exclusions"]), "profondeur": r["profondeur"],
                     "max_entrees": r["max_entrees"], "duree_min": r["duree_min"],
                     "planif": json.loads(r["planif"]) or self._planif({"actif": False})}
            s = self._controler(c, avant)
            mdp = self._mot_de_passe(c)
            change = [k for k in s if s[k] != avant.get(k)]
            self._adresse_libre(con, s["adresse"], did)
            deja = bool(self.socle.acces.lire_secret(r["secret"]))
            cible = any(s[k] != avant[k] for k in CONNEXION)
            if cible and deja and s["utilisateur"] and mdp is None:
                raise Refus(422, "nas.mdp_ressaisir")
            secret, ancien = r["secret"], None
            if cible:
                # secret sous un nouveau nom : une lecture déjà lancée vers l'ancien serveur ne trouve plus rien
                ancien, secret = secret, "nas-" + secrets.token_hex(8)
                con.execute("UPDATE nas SET identite=NULL, identite_vue=NULL, protection='', secret=? WHERE disk_id=?",
                            (secret, did))
            if cible or mdp is not None:
                con.execute("UPDATE nas SET mdp_refuse=0 WHERE disk_id=?", (did,))
            if "planif" in change:
                con.execute("UPDATE nas SET planif_dernier=? WHERE disk_id=?", (maintenant(), did))
            self._ecrire(con, did, s)
            if not s["utilisateur"]:
                self._poser_mdp(secret, "")
            elif mdp is not None:
                self._poser_mdp(secret, mdp)
                change.append("mot_de_passe")
            con.execute("UPDATE nas SET mdp_requis=? WHERE disk_id=?",
                        (bool(s["utilisateur"] and (mdp is not None or (deja and not cible))), did))
        if ancien:
            self.socle.acces.effacer_secret(ancien)
        if cible:
            self._tuer(did)                              # un relevé en cours vise encore l'ancienne connexion
        return change

    def approuver(self, did: int, identite) -> str:
        with db.tx() as con:
            r = self.ligne(con, did)
            if not identite or identite != r["identite_vue"]:
                raise Refus(409, "nas.identite_perimee")
            con.execute("UPDATE nas SET identite=? WHERE disk_id=?", (identite, did))
        return identite

    def avant_suppression(self, con, did: int) -> str | None:
        """Appelé dans la transaction qui supprime le support ; rend le nom du secret à effacer ensuite."""
        r = con.execute("SELECT secret FROM nas WHERE disk_id=?", (did,)).fetchone()
        return r[0] if r else None

    def apres_suppression(self, did: int, secret: str | None) -> None:
        if secret:
            self.socle.acces.effacer_secret(secret)
            self._tuer(did)

    # ------------------------------------------------------------------ collecteur
    def _demande(self, r) -> dict:
        try:
            ip = resoudre(r["adresse"])
        except ErreurNas as e:
            raise e from None
        u = r["utilisateur"]
        return {"ip": ip, "adresse": r["adresse"], "smb": bool(r["smb"]), "nfs": bool(r["nfs"]),
                "smb_port": r["smb_port"], "nfs_port": r["nfs_port"], "mountd_port": r["mountd_port"],
                "utilisateur": u, "domaine": r["domaine"], "mot_de_passe": self._mdp(r) if u else "",
                "identite": r["identite"], "masquer_admin": bool(r["masquer_admin"])}

    @staticmethod
    def _lancer(demande: dict) -> subprocess.Popen:
        racine = str(Path(__file__).resolve().parents[2])
        env = {k: v for k, v in os.environ.items()
               if k in ("PATH", "LANG", "LC_ALL", "TZ", "LD_LIBRARY_PATH", "KBAK_LIBNFS", "LIBNFS", "PYTHONNOUSERSITE",
                        "KISK_NAS_ADRESSES_LOCALES", "KISK_NAS_PORTMAP")}
        env |= {"PYTHONPATH": os.pathsep.join(x for x in (racine, os.environ.get("PYTHONPATH", "")) if x),
                "PYTHONDONTWRITEBYTECODE": "1", "HOME": "/nonexistent", "MALLOC_ARENA_MAX": "2"}
        p = subprocess.Popen([sys.executable, "-P", "-s", "-m", "app.nas.collecteur"], cwd="/", env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, close_fds=True)
        try:
            p.stdin.write(json.dumps(demande).encode())
            p.stdin.close()
        except OSError:
            pass                                         # déjà arrêté : vu à la lecture de la sortie
        return p

    @staticmethod
    def _lignes(p: subprocess.Popen):
        """Lignes JSON du collecteur, bornées ; le collecteur a lu des données d'un tiers : rien n'est tenu pour sûr."""
        while b := p.stdout.readline(LIGNE_MAX):
            if not b.endswith(b"\n"):
                raise ErreurNas("nas.interne")
            try:
                yield json.loads(b)
            except (ValueError, RecursionError):
                raise ErreurNas("nas.interne") from None

    @staticmethod
    def _params(p) -> dict:
        """Paramètres de message venus du collecteur : noms connus et textes courts seulement."""
        p = p if isinstance(p, dict) else {}
        return {k: propre(str(p[k]), 300) for k in ("ip", "hote", "identite", "attendue", "code", "objet", "port", "prog",
                                                   "version", "detail") if k in p}

    # ------------------------------------------------------------------ liste des partages
    def lister(self, did: int) -> dict:
        with db.ro() as con:
            r = self.ligne(con, did)
        if not r["smb"] and not r["nfs"]:
            raise Refus(422, "nas.proto")
        with self._verrou:
            if did in self._listes or len(self._listes) >= 3:
                raise Refus(409, "nas.occupe")
            self._listes.add(did)
        try:
            return self._lister(did, r)
        finally:
            with self._verrou:
                self._listes.discard(did)

    def _lister(self, did: int, r) -> dict:
        partages, protos, session, identite_vue = [], {}, {}, None
        try:
            p = self._lancer({"op": "lister", "nas": self._demande(r)})
        except ErreurNas as e:
            protos = {x: {"ok": False, "cle": e.cle, "params": e.params} for x in ("smb", "nfs") if r[x]}
            p = None
        if p is not None:
            hors_delai = threading.Event()
            garde = threading.Timer(DELAI_LISTE, lambda: (hors_delai.set(), p.kill()))
            garde.daemon = True
            garde.start()
            with self._verrou:
                self._processus.add(p)
            if self._arret.is_set():
                p.kill()
            fini = False
            try:
                for m in self._lignes(p):
                    t = m.get("t") if isinstance(m, dict) else None
                    if t == "partage" and len(partages) < 4000 and m.get("proto") in ("smb", "nfs") \
                            and isinstance(m.get("nom"), str) and 0 < len(m["nom"]) <= 1024 and m["nom"].isprintable():
                        partages.append(m)
                    elif t == "identite":
                        session = m
                    elif t == "proto" and m.get("proto") in ("smb", "nfs"):
                        protos[m["proto"]] = {k: m.get(k) for k in ("ok", "cle", "version")} | {
                            "params": self._params(m.get("params"))}
                    elif t == "fin":
                        fini = True
            except ErreurNas:
                pass
            finally:
                garde.cancel()
                p.kill()
                p.wait()
                with self._verrou:
                    self._processus.discard(p)
            if not fini:
                e = {"ok": False, "cle": "nas.delai" if hors_delai.is_set() else "nas.interne", "params": {}}
                for x in ("smb", "nfs"):
                    if r[x]:
                        protos.setdefault(x, e)
        e = protos.get("smb") or {}
        if e.get("cle") in ("nas.identite_inconnue", "nas.identite_differente"):
            identite_vue = str((e.get("params") or {}).get("identite") or "")[:64]
        elif isinstance(session.get("identite"), str):
            identite_vue = session["identite"][:64]
        with db.tx() as con:
            r2 = self.ligne(con, did)
            if any(r2[k] != r[k] for k in (*CONNEXION, "nfs_port", "mountd_port", "smb", "nfs")):
                raise Refus(409, "nas.occupe")           # NAS modifié pendant la lecture : résultat jeté
            self._ranger(con, did, partages, protos)
            con.execute("UPDATE nas SET mdp_refuse=CASE WHEN ?='nas.smb_auth' THEN 1 WHEN ? THEN 0 ELSE mdp_refuse END"
                        " WHERE disk_id=?", (e.get("cle"), bool(e.get("ok")), did))
            con.execute("UPDATE nas SET liste_le=?, liste_etat=?, protection=? WHERE disk_id=?",
                        (maintenant(), json.dumps(protos), str(session.get("protection") or r["protection"])[:20], did))
            if identite_vue:
                con.execute("UPDATE nas SET identite_vue=? WHERE disk_id=?", (identite_vue, did))
                if session and r["identite"] is None and not r["utilisateur"]:
                    con.execute("UPDATE nas SET identite=? WHERE disk_id=?", (identite_vue, did))    # accès invité
            db.recalculer_nas(con, did)
        return {"smb": protos.get("smb"), "nfs": protos.get("nfs"), "partages": len(partages)}

    @staticmethod
    def _entier(v) -> int:
        return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 1 << 62 else 0

    def _ranger(self, con, did: int, partages: list[dict], protos: dict) -> None:
        vus = set()
        for p in partages:
            r = con.execute("SELECT partition_id FROM partages WHERE disk_id=? AND proto=? AND nom=?",
                            (did, p["proto"], p["nom"])).fetchone()
            pid = r[0] if r else creer_partage(con, did, p["proto"], p["nom"])
            vus.add(pid)
            ok = p.get("acces") == "ok"
            con.execute("UPDATE partages SET commentaire=?, special=?, acces=?, acces_detail=?, version=?, present=1,"
                        " origine='serveur' WHERE partition_id=?",
                        (propre(p.get("commentaire") or "", 256), bool(p.get("special")),
                         p["acces"] if p.get("acces") in ("ok", "refuse", "erreur") else "erreur",
                         json.dumps({"cle": p.get("cle"), "params": self._params(p.get("params"))}) if not ok else "",
                         self._entier(p.get("version")), pid))
            t = self._entier(p.get("total"))
            if ok and t:
                con.execute("UPDATE partitions SET size=?, used=? WHERE id=?",
                            (t, max(0, t - self._entier(p.get("libre"))), pid))
        for proto, e in protos.items():
            if not e.get("ok"):
                continue
            for x in con.execute("SELECT s.partition_id, s.choisi, s.releve_le FROM partages s JOIN partitions t"
                                 " ON t.id=s.partition_id WHERE s.disk_id=? AND s.proto=? AND s.origine='serveur'",
                                 (did, proto)).fetchall():
                if x[0] in vus:
                    continue
                if x[1] or x[2]:                         # disparu mais utile : gardé et signalé
                    con.execute("UPDATE partages SET present=0 WHERE partition_id=?", (x[0],))
                else:
                    db.purge_fts_partition(con, x[0])
                    con.execute("DELETE FROM partitions WHERE id=?", (x[0],))

    # ------------------------------------------------------------------ relevés : demande, annulation
    def choisir(self, did: int, ids) -> int:
        if not isinstance(ids, list) or len(ids) > 4000 or any(not isinstance(i, int) or isinstance(i, bool) for i in ids):
            raise Refus(422, "nas.champ", champ="partages")
        with db.tx() as con:
            self.ligne(con, did)
            connus = {x[0] for x in con.execute("SELECT partition_id FROM partages WHERE disk_id=?", (did,))}
            if set(ids) - connus:
                raise Refus(404, "nas.partage_inconnu")
            con.execute("UPDATE partages SET choisi=0 WHERE disk_id=?", (did,))
            con.executemany("UPDATE partages SET choisi=1 WHERE partition_id=?", [(i,) for i in set(ids)])
        return len(set(ids))

    def demander(self, did: int, ids=None, origine: str = "manuel", demandeur: str = "") -> int:
        if ids is not None and (not isinstance(ids, list) or not 0 < len(ids) <= 4000
                                or any(not isinstance(i, int) or isinstance(i, bool) for i in ids)):
            raise Refus(422, "nas.champ", champ="partages")
        with db.tx() as con:
            self.ligne(con, did)
            lignes = con.execute("SELECT partition_id, origine, choisi, present FROM partages WHERE disk_id=?",
                                 (did,)).fetchall()
            if ids is not None:
                connus = {x["partition_id"]: x for x in lignes}
                if set(ids) - set(connus):
                    raise Refus(404, "nas.partage_inconnu")
                voulus = [connus[i] for i in dict.fromkeys(ids)]
            else:
                voulus = [x for x in lignes if x["choisi"] and x["present"]]
            serveur = [x["partition_id"] for x in voulus if x["origine"] == "serveur"]
            if not serveur:
                raise Refus(422, "nas.partage_scanner" if voulus else "nas.aucun_partage")
            n = 0
            for pid in serveur:
                if con.execute("SELECT 1 FROM releves WHERE partition_id=? AND etat IN ('attente','en_cours')",
                               (pid,)).fetchone():
                    con.execute("UPDATE releves SET apres=0 WHERE partition_id=? AND etat='attente'", (pid,))
                    continue
                con.execute("INSERT INTO releves(partition_id, disk_id, etat, origine, demandeur, cree)"
                            " VALUES (?,?,'attente',?,?,?)", (pid, did, origine, demandeur[:200], maintenant()))
                n += 1
        self._reveil.set()
        return n

    def annuler(self, did: int) -> int:
        with db.tx() as con:
            self.ligne(con, did)
            n = con.execute("UPDATE releves SET etat='annule', fin=? WHERE disk_id=? AND etat IN ('attente','en_cours')",
                            (maintenant(), did)).rowcount
        self._tuer(did)
        return n

    def _tuer(self, did: int) -> None:
        c = self.courant
        if c and c["disk_id"] == did:
            c["annule"] = True
            if c.get("processus"):
                c["processus"].kill()

    # ------------------------------------------------------------------ planification
    @staticmethod
    def _creneau(p: dict, t: datetime, suivant: bool) -> datetime:
        """Dernier créneau passé (ou premier à venir), à l'heure de l'horloge locale."""
        h, m = map(int, p["heure"].split(":"))
        c = t.replace(hour=h, minute=m, second=0, microsecond=0, fold=0)
        pas = 1 if p["frequence"] == "jour" else 7
        if pas == 7:
            c += timedelta(days=(p["jour"] - c.weekday()) % 7 - 7)
        else:
            c -= timedelta(days=1)
        while c + timedelta(days=pas) <= t:
            c += timedelta(days=pas)
        return c + timedelta(days=pas) if suivant else c

    def prochain(self, p: dict) -> str | None:
        return self._creneau(p, datetime.now(TZ), True).isoformat(timespec="seconds") if p.get("actif") else None

    def planifier(self) -> int:
        """Un passage : met en file les NAS dont un créneau est échu (rattrapé au démarrage après un arrêt)."""
        n, t = 0, datetime.now(TZ)
        with db.ro() as con:
            lignes = con.execute("SELECT disk_id, planif, planif_dernier FROM nas WHERE mdp_refuse=0").fetchall()
        for r in lignes:
            p = json.loads(r["planif"])
            if not p.get("actif"):
                continue
            c = self._creneau(p, t, False)
            if r["planif_dernier"] and datetime.fromisoformat(r["planif_dernier"]) >= c:
                continue
            with db.tx() as con:
                con.execute("UPDATE nas SET planif_dernier=? WHERE disk_id=?", (maintenant(), r["disk_id"]))
            try:
                n += self.demander(r["disk_id"], None, "planifie", "kisk")
            except Refus as e:
                log.info("relevé planifié du NAS %s sans objet : %s", r["disk_id"], e.cle)
        return n

    # ------------------------------------------------------------------ exécution
    def demarrer(self) -> None:
        self.dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
        for f in self.dossier.iterdir():
            f.unlink(missing_ok=True)
        with db.tx(attente=db.ATTENTE_LONGUE) as con:                             # arrêt pendant un relevé : il repart, 3 fois au plus
            for x in con.execute("SELECT id, essais FROM releves WHERE etat='en_cours'").fetchall():
                if x["essais"] >= len(ESSAIS):
                    con.execute("UPDATE releves SET etat='echec', fin=?, detail=? WHERE id=?",
                                (maintenant(), json.dumps({"cle": "nas.interrompu"}), x["id"]))
                else:
                    con.execute("UPDATE releves SET etat='attente', essais=essais+1 WHERE id=?", (x["id"],))
        self._arret.clear()
        self._fil = threading.Thread(target=self._boucle, name="releves-nas", daemon=True)
        self._fil.start()

    @property
    def fil(self) -> threading.Thread | None:
        return self._fil

    def arreter(self) -> None:
        self._arret.set()
        self._reveil.set()
        c = self.courant
        if c and c.get("processus"):
            c["processus"].kill()
        with self._verrou:
            listes = list(self._processus)
        for p in listes:                                 # listes de partages en cours
            p.kill()
        if self._fil:
            self._fil.join(10)

    def _boucle(self) -> None:
        planif = 0.0
        while not self._arret.is_set():
            try:
                if time.monotonic() - planif > 20:
                    planif = time.monotonic()
                    self.planifier()
                # mise à jour en train d'être mise en service : la file attend, rien n'est perdu
                if not travaux.en_pause() and self.un_releve():
                    continue
            except Exception:                            # noqa: BLE001 - la file ne s'arrête jamais
                log.exception("file des relevés")
                self._arret.wait(10)
            self._reveil.wait(5)
            self._reveil.clear()

    def un_releve(self) -> bool:
        """Exécute le prochain relevé en attente ; False s'il n'y en a pas."""
        with db.ro() as con:
            if not con.execute("SELECT 1 FROM releves WHERE etat='en_cours' OR (etat='attente' AND apres<=?) LIMIT 1",
                               (time.time(),)).fetchone():
                return False
        with travaux.en_cours("releve"):
            return self._un_releve()

    def _un_releve(self) -> bool:
        with db.tx(attente=db.ATTENTE_LONGUE) as con:
            # reste d'un relevé dont la fin n'a pas pu être écrite (disque plein) : un seul s'exécute à la fois
            con.execute("UPDATE releves SET etat='echec', fin=?, detail=? WHERE etat='en_cours'",
                        (maintenant(), json.dumps({"cle": "nas.stockage"})))
            x = con.execute("SELECT * FROM releves WHERE etat='attente' AND apres<=? ORDER BY id LIMIT 1",
                            (time.time(),)).fetchone()
            if not x:
                return False
            con.execute("UPDATE releves SET etat='en_cours', debut=?, detail='{}' WHERE id=?", (maintenant(), x["id"]))
            self.courant = {"id": x["id"], "disk_id": x["disk_id"], "fichiers": 0, "dossiers": 0, "octets": 0,
                            "chemin": "", "etape": "lecture", "annule": False, "processus": None}
        tmp = self.dossier / f"{x['id']}.sqlite"
        c, t0, erreur, bilan = self.courant, time.monotonic(), None, None
        try:
            bilan = self._relever(x, c, tmp, t0)
        except ErreurNas as e:
            erreur = e
        except (sqlite3.Error, OSError) as e:
            log.error("relevé %s : %s", x["id"], type(e).__name__)
            erreur = ErreurNas("nas.stockage")
        except Exception:                                # noqa: BLE001
            log.exception("relevé %s", x["id"])
            erreur = ErreurNas("nas.interne")
        finally:
            for s in ("", "-journal", "-wal", "-shm"):
                Path(str(tmp) + s).unlink(missing_ok=True)
        try:
            self._conclure(x, c, bilan, erreur)
        finally:
            self.courant = None
        return True

    def _conclure(self, x, c: dict, bilan: dict | None, erreur: ErreurNas | None) -> None:
        etat, essais, apres, detail = "ok", x["essais"], 0.0, dict(bilan or {})
        if erreur is not None:
            detail = {"cle": erreur.cle, "params": erreur.params}
            log.warning("relevé %s non abouti : %s", x["id"], erreur.cle)
            if self._arret.is_set() and not c["annule"]:
                return                                   # reste « en_cours » : demarrer() le remet en file
            if erreur.passagere and essais < len(ESSAIS):
                etat, apres, essais = "attente", time.time() + ESSAIS[essais], essais + 1
            else:
                etat = "echec"
        with db.tx(attente=db.ATTENTE_LONGUE) as con:
            fait = con.execute(
                "UPDATE releves SET etat=?, essais=?, apres=?, detail=?, fin=? WHERE id=? AND etat='en_cours'",
                (etat, essais, apres, json.dumps(detail), None if etat == "attente" else maintenant(), x["id"])).rowcount
            if erreur is not None and erreur.cle in ARRET_NAS:
                # même compte ou même serveur pour les autres partages : pas d'essai de plus (verrouillage du compte)
                con.execute("UPDATE releves SET etat='echec', fin=?, detail=? WHERE disk_id=? AND etat='attente'",
                            (maintenant(), json.dumps(detail), x["disk_id"]))
            if erreur is not None and erreur.cle == "nas.smb_auth":
                con.execute("UPDATE nas SET mdp_refuse=1 WHERE disk_id=?", (x["disk_id"],))
            con.execute("DELETE FROM releves WHERE partition_id=? AND etat NOT IN ('attente','en_cours') AND id NOT IN"
                        " (SELECT id FROM releves WHERE partition_id=? ORDER BY id DESC LIMIT ?)",
                        (x["partition_id"], x["partition_id"], GARDER_RELEVES))
            r = con.execute("SELECT d.code, s.proto, s.nom FROM partages s JOIN disks d ON d.id=s.disk_id"
                            " WHERE s.partition_id=?", (x["partition_id"],)).fetchone()
        if r and fait and etat != "attente":
            self.socle.audit.ecrire(x["demandeur"] or "kisk", "systeme", "nas.inventory", f"{r['code']} {r['proto']}:{r['nom']}",
                                    detail | {"origine": x["origine"]}, "ok" if etat == "ok" else "echec", "")

    def _relever(self, x, c: dict, tmp: Path, t0: float) -> dict:
        with db.ro() as con:
            r = self.ligne(con, x["disk_id"])
            s = con.execute("SELECT * FROM partages WHERE partition_id=?", (x["partition_id"],)).fetchone()
        if not r[s["proto"]]:
            raise ErreurNas("nas.partage_inconnu")
        duree = r["duree_min"] * 60
        demande = {"op": "relever", "nas": self._demande(r), "proto": s["proto"], "partage": s["nom"],
                          "version": s["version"], "exclusions": json.loads(r["exclusions"]),
                          "profondeur": r["profondeur"], "max_entrees": r["max_entrees"], "duree_s": duree}
        t = sqlite3.connect(tmp, isolation_level=None)   # avant le collecteur : rien à arrêter si elle ne s'ouvre pas
        try:
            os.chmod(tmp, 0o600)
            p = c["processus"] = self._lancer(demande)
        except BaseException:
            t.close()
            raise
        hors_delai = threading.Event()
        garde = threading.Timer(duree + 120, lambda: (hors_delai.set(), p.kill()))
        garde.daemon = True
        garde.start()
        try:
            if c["annule"] or self._arret.is_set():
                raise ErreurNas("nas.interrompu")
            fin = self._recevoir(p, c, t, r["max_entrees"])
            if fin is None:
                if c["annule"] or self._arret.is_set():
                    raise ErreurNas("nas.interrompu")
                if hors_delai.is_set():
                    raise ErreurNas("nas.delai")
                code = p.wait()                          # segfault : libnfs sur une réponse invalide
                log.warning("relevé %s : collecteur arrêté, code %s", x["id"], code)
                raise ErreurNas({-6: "nas.memoire", -11: "nas.reponse"}.get(code, "nas.interne"))
            c["etape"] = "enregistrement"
            octets = self._agreger(t)
            self._place(t)
        finally:
            garde.cancel()
            p.kill()
            p.wait()
            t.close()
        limites = [y for y in fin.get("limites") or [] if y in ("nombre", "duree", "profondeur")]
        bilan = {k: self._entier(fin.get(k)) for k in ("fichiers", "dossiers", "erreurs", "ignores", "exclus")}
        bilan |= {"octets": octets, "limites": limites, "duree_s": round(time.monotonic() - t0, 1)}
        self._remplacer(x, r, s, c, tmp, bilan, self._entier(fin.get("total")), self._entier(fin.get("libre")))
        return bilan

    def _place(self, t: sqlite3.Connection) -> None:
        """La base de travail reste bornée, et le remplacement (kisk.sqlite, son journal, temporaires) aura la place :
        mesuré à 4,5 fois la base de travail et ses index, 6 fois exigées."""
        pris = t.execute("PRAGMA page_count").fetchone()[0] * t.execute("PRAGMA page_size").fetchone()[0]
        if pris > OCTETS_MAX:
            raise ErreurNas("nas.volume")
        if shutil.disk_usage(self.dossier).free < PLACE_MIN + 6 * pris:
            raise ErreurNas("nas.place")

    def _recevoir(self, p, c: dict, t: sqlite3.Connection, maxi: int) -> dict | None:
        t.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-32000;"
                        "CREATE TABLE f (parent TEXT NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL, mtime INTEGER,"
                        " category TEXT);"
                        "CREATE TABLE d (path TEXT PRIMARY KEY, parent TEXT NOT NULL, name TEXT NOT NULL, prof INTEGER"
                        " NOT NULL, mtime INTEGER, total INTEGER NOT NULL DEFAULT 0, n INTEGER NOT NULL DEFAULT 0)"
                        " WITHOUT ROWID;"
                        "INSERT INTO d(path, parent, name, prof) VALUES ('/', '', '', 0);")
        lot_f, lot_d, recus = [], [], 0

        def vider() -> None:
            t.execute("BEGIN")
            t.executemany("INSERT OR IGNORE INTO d(path, parent, name, prof, mtime) VALUES (?,?,?,?,?)", lot_d)
            t.executemany("INSERT INTO f(parent, name, size, mtime, category) VALUES (?,?,?,?,?)", lot_f)
            t.execute("COMMIT")
            self._place(t)
            lot_f.clear()
            lot_d.clear()
        for m in self._lignes(p):
            if isinstance(m, dict):
                if m.get("t") == "fin":
                    vider()
                    return m
                if m.get("t") == "erreur" and str(m.get("cle")) in MESSAGES:
                    raise ErreurNas(m["cle"], bool(m.get("passagere")), **self._params(m.get("params")))
                continue
            recus += 1
            if recus > maxi + 1 or not isinstance(m, list) or len(m) < 3 or not isinstance(m[1], str) or not m[1]:
                raise ErreurNas("nas.interne")
            chemin = "/" + m[1].replace("\0", "?").encode("utf-8", "replace").decode()
            parent, _, nom = chemin.rpartition("/")
            date = m[-1] if isinstance(m[-1], int) and abs(m[-1]) < 1 << 40 else None
            if m[0] == "d":
                lot_d.append((chemin, parent or "/", nom, chemin.count("/"), date))
                c["dossiers"] += 1
                c["chemin"] = chemin[:300]
            else:
                taille = self._entier(m[2])
                lot_f.append((parent or "/", nom, taille, date, category(nom)))
                c["fichiers"] += 1
                c["octets"] += taille
            if len(lot_f) + len(lot_d) >= 2000:
                vider()
        return None

    @staticmethod
    def _agreger(t: sqlite3.Connection) -> int:
        """Taille cumulée et nombre d'éléments directs de chaque dossier, du plus profond à la racine, dans SQLite (pas
        en mémoire)."""
        t.executescript("BEGIN; CREATE INDEX f_parent ON f(parent, size); CREATE INDEX d_parent ON d(parent, total);"
                        "CREATE INDEX d_prof ON d(prof); COMMIT;")
        maxi = t.execute("SELECT MAX(prof) FROM d").fetchone()[0]
        t.execute("BEGIN")
        for prof in range(maxi, -1, -1):
            t.execute("UPDATE d SET total=MIN(4611686018427387903, (SELECT TOTAL(size) FROM f WHERE f.parent=d.path)"
                      " + (SELECT TOTAL(x.total) FROM d x WHERE x.parent=d.path)),"
                      " n=(SELECT COUNT(*) FROM f WHERE f.parent=d.path) + (SELECT COUNT(*) FROM d x WHERE x.parent=d.path)"
                      " WHERE prof=?", (prof,))
        t.execute("UPDATE d SET total=CAST(total AS INTEGER)")
        t.execute("COMMIT")
        return t.execute("SELECT total FROM d WHERE path='/'").fetchone()[0]

    def _remplacer(self, x, r, s, c: dict, tmp: Path, bilan: dict, total: int, libre: int) -> None:
        did, pid, quand = x["disk_id"], x["partition_id"], maintenant()
        with db.tx(tmp, db.ATTENTE_LONGUE) as con:
            e = con.execute("SELECT etat FROM releves WHERE id=?", (x["id"],)).fetchone()
            if not e or e[0] != "en_cours" or c["annule"]:
                raise ErreurNas("nas.interrompu")        # annulé ou supprimé entre-temps
            db.purge_fts_partition(con, pid)
            con.execute("DELETE FROM files WHERE partition_id=?", (pid,))
            con.execute("INSERT INTO files(disk_id, partition_id, path, parent, name, is_dir, size, mtime, category,"
                        " child_count) SELECT ?, ?, path, parent, name, 1, total, mtime, NULL, n FROM rel.d"
                        " WHERE path<>'/'", (did, pid))
            con.execute("INSERT INTO files(disk_id, partition_id, path, parent, name, is_dir, size, mtime, category,"
                        " child_count) SELECT ?, ?, CASE WHEN parent='/' THEN '/' || name ELSE parent || '/' || name END,"
                        " parent, name, 0, size, mtime, category, NULL FROM rel.f", (did, pid))
            db.fill_fts_partition(con, pid)
            con.execute("UPDATE partitions SET file_count=(SELECT COUNT(*) FROM rel.f) WHERE id=?", (pid,))
            if total:
                con.execute("UPDATE partitions SET size=?, used=? WHERE id=?", (total, max(0, total - libre), pid))
            else:
                con.execute("UPDATE partitions SET used=? WHERE id=? AND size=0", (bilan["octets"], pid))
            con.execute("UPDATE partages SET releve_le=?, bilan=?, acces='ok', acces_detail='' WHERE partition_id=?",
                        (quand, json.dumps(bilan | {"source": "kisk", "par": "serveur"}), pid))
            db.recalculer_nas(con, did)
            con.execute("UPDATE disks SET last_scan=?, last_host='kisk' WHERE id=?", (quand, did))
            con.execute("INSERT INTO scans(disk_id, at, host, file_count, bytes, duration_s, errors)"
                        " VALUES (?,?,?,?,?,?,?)",
                        (did, quand, f"kisk · {s['proto']}:{s['nom']}"[:100], bilan["fichiers"], bilan["octets"],
                         bilan["duree_s"], bilan["erreurs"]))

    # ------------------------------------------------------------------ alertes
    def problemes(self) -> list[dict]:
        with db.ro() as con:
            x = [f"{r[0]} {r[1]}" for r in con.execute(
                "SELECT d.code, s.nom FROM releves v JOIN disks d ON d.id=v.disk_id JOIN partages s"
                " ON s.partition_id=v.partition_id WHERE v.etat='echec' AND v.id IN"
                " (SELECT MAX(id) FROM releves GROUP BY partition_id) ORDER BY d.code, s.nom")]
        return [{"cle": "nas_echec", "niveau": "warn", "code": "nas_echec",
                 "params": {"n": len(x), "liste": ", ".join(x[:10]) + (" …" if len(x) > 10 else "")}}] if x else []
