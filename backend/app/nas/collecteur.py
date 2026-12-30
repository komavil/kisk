# SPDX-License-Identifier: AGPL-3.0-or-later
"""Processus séparé qui parle à un NAS : `python -m app.nas.collecteur`, demande JSON sur l'entrée standard (jamais en
argument : elle peut contenir un mot de passe), résultat en lignes JSON sur la sortie standard.

Pourquoi un processus à part : libnfs charge un dossier entier en mémoire et bloque dans du code C ; un NAS hostile ou en
panne ne doit ni remplir la mémoire de kisk, ni l'arrêter, ni empêcher l'annulation. Mémoire bornée (RLIMIT_DATA), pas
de fichier core, arrêt avec le processus parent, environnement réduit (aucun secret de kisk), fichiers de kisk hors de
portée (Landlock). Rien n'est jamais écrit
sur le NAS.

Demandes :
  {"op": "lister", "nas": {...}}
      -> {"t":"identite",…} {"t":"partage",…}* {"t":"proto",…}* {"t":"fin"}
  {"op": "relever", "nas": {...}, "proto", "partage", "version", "exclusions", "profondeur", "max_entrees", "duree_s"}
      -> ["d", chemin, date] / ["f", chemin, taille, date] …, {"t":"fin", compteurs}
  erreur qui arrête tout : {"t":"erreur","cle":…,"params":…,"passagere":…}
"""
from __future__ import annotations

import ctypes
import fnmatch
import json
import os
import resource
import signal
import struct
import sys
import threading
import time
from collections import deque

from . import nfs, smb
from .erreurs import ErreurNas

MEMOIRE = 320 << 20                                    # place des tas et piles du collecteur (conteneur : 768 Mio)
CHEMIN_MAX = 4096
SILENCE = 60                                           # secondes sans réponse utile du NAS (session, partage)
SILENCE_DOSSIER = 300                                  # NFS : libnfs rend un dossier entier d'un coup
PILE_MAX = 200_000                                     # dossiers en attente (nom compris : bornés aussi par MEMOIRE)


def isoler() -> int:
    """Landlock (noyau >= 5.13) : le collecteur ne lit que Python et les bibliothèques du système. Une faille de libnfs
    (elle lit hors limites sur une réponse NFS v4 hostile) n'ouvre ni les données de kisk, ni /proc de son parent (jeton),
    ni l'exécution d'un programme, ni un signal. Rend la version de Landlock appliquée, 0 si le noyau n'en a pas."""
    c = ctypes.CDLL(None, use_errno=True)
    creer, ajouter, appliquer = 444, 445, 446            # mêmes numéros sur toutes les architectures
    v = c.syscall(creer, None, ctypes.c_size_t(0), 1)
    if v < 1:
        return 0
    fichiers = (1 << (13 if v < 2 else 14 if v < 3 else 15 if v < 5 else 16)) - 1
    regles = (ctypes.c_uint64 * 3)(fichiers, 0, 3 if v >= 6 else 0)      # portée : prises abstraites, signaux
    fd = c.syscall(creer, regles, ctypes.c_size_t(24 if v >= 6 else 16 if v >= 4 else 8), 0)
    if fd < 0:
        return 0
    lus = {"/usr", "/lib", "/lib64", "/etc/ld.so.cache", "/etc/localtime", "/etc/ssl", "/etc/gss", "/etc/krb5.conf",
           "/dev/null", "/dev/urandom", sys.prefix, sys.base_prefix, *sys.path}
    for chemin in {os.path.realpath(x) for x in lus if x} - {"/"}:
        try:
            d = os.open(chemin, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            continue
        droits = 0b1100 if os.path.isdir(chemin) else 0b100               # READ_DIR | READ_FILE
        c.syscall(ajouter, fd, 1, struct.pack("=Qi", droits, d), 0)
        os.close(d)
    c.prctl(38, 1, 0, 0, 0)                              # PR_SET_NO_NEW_PRIVS
    r = c.syscall(appliquer, fd, 0)
    os.close(fd)
    return v if r == 0 else 0


def borner() -> None:
    try:                                                 # mémoire du conteneur épuisée : lui d'abord, jamais kisk
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_DATA, (MEMOIRE, MEMOIRE))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # aucun fichier écrit
    parent = os.getppid()
    ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0)     # PR_SET_PDEATHSIG
    if os.getppid() != parent:
        os._exit(1)


def emettre(o) -> None:
    sys.stdout.write(json.dumps(o, ensure_ascii=True, separators=(",", ":")) + "\n")


class Garde:
    """Arrêt du processus si le NAS ne fait plus avancer le travail : les délais des bibliothèques ne couvrent pas tout
    (ouverture de session de smbprotocol, réponse NFS au compte-gouttes), et la file des relevés est unique."""

    def __init__(self):
        self.limite = float("inf")
        self.fin = lambda: emettre({"t": "erreur", "cle": "nas.coupure", "params": {}, "passagere": True})
        self.fini = threading.Lock()

    def demarrer(self) -> None:
        threading.Thread(target=self._veiller, daemon=True).start()

    def vie(self, delai: int = SILENCE) -> None:
        self.limite = time.monotonic() + delai

    def _veiller(self) -> None:
        while True:
            time.sleep(1)
            if time.monotonic() > self.limite and self.fini.acquire(blocking=False):
                self.fin()
                sys.stdout.flush()
                os._exit(0)


garde = Garde()


def en_texte(nom: bytes) -> str:
    """Nom NFS (octets) : UTF-8, sinon conservé lisible comme le fait kisk-scan.py."""
    return nom.decode("utf-8", "replace")


# ---------------------------------------------------------------------------------------------- lister
def lister(d: dict) -> None:
    n = d["nas"]
    reste = [p for p in ("smb", "nfs") if n.get(p)]

    def muet() -> None:
        for p in reste:
            emettre({"t": "proto", "proto": p, "ok": False, "cle": "nas.coupure", "params": {}})
        emettre({"t": "fin"})
    garde.fin = muet
    garde.vie(SILENCE // 2)
    if n.get("smb"):
        try:
            s = smb.SessionSmb(n)
            try:
                s.ouvrir(n.get("identite"))
                emettre({"t": "identite", "identite": s.identite, "dialecte": s.dialecte, "protection": s.protection})
                for p in s.partages():
                    if p["special"] and n.get("masquer_admin", True):
                        continue
                    emettre({"t": "partage", "proto": "smb", **p, **s.examiner(p["nom"])})
                    sys.stdout.flush()
                    garde.vie(SILENCE // 2)
                emettre({"t": "proto", "proto": "smb", "ok": True})
            finally:
                s.fermer()
        except ErreurNas as e:
            emettre({"t": "proto", "proto": "smb", "ok": False, "cle": e.cle, "params": e.params})
        reste.remove("smb")
    garde.vie(SILENCE // 2)
    if n.get("nfs"):
        try:
            x = nfs.SessionNfs(n)
            exports, version = x.partages()
            for p in exports:
                emettre({"t": "partage", "proto": "nfs", "version": version, **p, **x.examiner(p["nom"], version)})
                sys.stdout.flush()
                garde.vie(SILENCE // 2)
            emettre({"t": "proto", "proto": "nfs", "ok": True, "version": version})
        except ErreurNas as e:
            emettre({"t": "proto", "proto": "nfs", "ok": False, "cle": e.cle, "params": e.params})
    emettre({"t": "fin"})


# ---------------------------------------------------------------------------------------------- relever
class Parcours:
    def __init__(self, d: dict):
        self.excl = [str(x).casefold() for x in d.get("exclusions") or []]
        self.prof = int(d["profondeur"])
        self.maxi = int(d["max_entrees"])
        self.fin = time.monotonic() + float(d["duree_s"])
        self.fichiers = self.dossiers = self.erreurs = self.ignores = self.exclus = 0
        self.limites: set[str] = set()
        self.dernier = time.monotonic()

    def exclu(self, chemin: str, nom: str) -> bool:
        """Motif sans « / » : comparé au nom ; avec « / » : au chemin complet depuis la racine du partage."""
        for m in self.excl:
            cible = ("/" + chemin if m.startswith("/") else chemin) if "/" in m else nom
            if fnmatch.fnmatchcase(cible.casefold(), m):
                return True
        return False

    def plein(self) -> bool:
        if self.fichiers + self.dossiers >= self.maxi:
            self.limites.add("nombre")
        elif time.monotonic() > self.fin:
            self.limites.add("duree")
        else:
            return False
        return True

    def courir(self, lire) -> None:
        """`lire(chemin réel)` -> (nom affiché, nom réel, « d » | « f » | autre, taille, date, descendre)."""
        pile: deque = deque([("", None, 0)])           # (chemin affiché, chemin réel, profondeur)
        while pile:
            aff, reel, prof = pile.pop()
            garde.vie(SILENCE_DOSSIER)
            try:
                for nom, brut, genre, taille, date, descendre in lire(reel):
                    garde.vie(SILENCE_DOSSIER)
                    if self.plein():
                        return
                    c = f"{aff}/{nom}" if aff else nom
                    if len(c) > CHEMIN_MAX:
                        self.erreurs += 1
                        continue
                    if self.exclu(c, nom):
                        self.exclus += 1
                        continue
                    if genre == "d":
                        self.dossiers += 1
                        emettre(["d", c, date])
                        if not descendre:
                            self.ignores += 1
                        elif prof + 1 >= self.prof:
                            self.limites.add("profondeur")
                        elif len(pile) >= PILE_MAX:
                            self.limites.add("nombre")
                        else:
                            sep = b"/" if isinstance(brut, bytes) else "/"
                            pile.append((c, brut if reel is None else reel + sep + brut, prof + 1))
                    elif genre == "f":
                        self.fichiers += 1
                        emettre(["f", c, taille, date])
                    else:
                        self.ignores += 1
            except ErreurNas as e:
                # racine illisible, connexion perdue ou réponse invalide : le relevé précédent doit rester en place
                if reel is None or e.passagere or e.cle == "nas.reponse":
                    raise
                if e.cle == "nas.lien":
                    self.ignores += 1
                else:
                    self.erreurs += 1
            if time.monotonic() - self.dernier > 1:
                self.dernier = time.monotonic()
                sys.stdout.flush()


def relever(d: dict) -> None:
    n, p = d["nas"], Parcours(d)
    garde.vie()
    if d["proto"] == "smb":
        s = smb.SessionSmb(n)
        try:
            s.ouvrir(n.get("identite"))
            a = s.racine(d["partage"])
            o = s.ouvrir_objet(a, "")
            place = s.place(a, o)
            s.fermer_objet(a, o)

            def lire(chemin):
                for nom, dossier, renvoi, taille, date in s.dossier(a, chemin or ""):
                    if not smb.nom_sur(nom):
                        p.erreurs += 1
                    elif renvoi and not dossier and taille:
                        yield nom, nom, "f", taille, date, False    # fichier dédupliqué ou hors ligne : pas un lien
                    else:
                        yield nom, nom, "?" if renvoi and not dossier else "d" if dossier else "f", taille, date, not renvoi
            p.courir(lire)
        except ErreurNas:
            raise
        except Exception as e:                       # noqa: BLE001
            raise smb.traduire(e, d["partage"]) from None
        finally:
            s.fermer()
    else:
        s = nfs.SessionNfs(n)
        version = int(d.get("version") or 3)
        ctx = s.monter(d["partage"], version)
        place = s.place(ctx)
        # v3 : un dossier d'un autre système de fichiers (fsid) est noté sans y descendre ; v4 : libnfs ne le dit pas
        base = s.dev(ctx) if version == 3 else None

        def lire(chemin):
            c = os.fsdecode(chemin or b"")
            for nom, type_, taille, date, dev in s.dossier(ctx, c):
                if b"/" in nom or not nom:
                    p.erreurs += 1
                    continue
                autre = base is not None and dev != base
                yield en_texte(nom), nom, {nfs.DOSSIER: "d", nfs.FICHIER: "f"}.get(type_, "?"), taille, date, not autre
        p.courir(lire)
    garde.limite = float("inf")
    emettre({"t": "fin", "total": place[0] if place else 0, "libre": place[1] if place else 0,
             "fichiers": p.fichiers, "dossiers": p.dossiers, "erreurs": p.erreurs, "ignores": p.ignores,
             "exclus": p.exclus, "limites": sorted(p.limites)})


def main() -> int:
    borner()
    d = json.loads(sys.stdin.buffer.read(1 << 20))
    if d["nas"].get("nfs"):
        try:
            nfs.bibliotheque()                           # avant l'isolement : la recherche de libnfs lance ldconfig
        except ErreurNas:
            pass                                         # redit à la première session
    isoler()
    garde.demarrer()
    try:
        {"lister": lister, "relever": relever}[d["op"]](d)
    except ErreurNas as e:
        emettre({"t": "erreur", "cle": e.cle, "params": e.params, "passagere": e.passagere})
    except MemoryError:
        emettre({"t": "erreur", "cle": "nas.memoire", "params": {}, "passagere": False})
    garde.fini.acquire()                             # la garde n'écrit plus rien
    sys.stdout.flush()
    # sans attendre le fil de smbprotocol ni les destructeurs de libnfs
    os._exit(0)


if __name__ == "__main__":
    main()
