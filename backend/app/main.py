# SPDX-License-Identifier: AGPL-3.0-or-later
"""kisk — API FastAPI + SPA : inventaire des disques USB / cartes SD et de leur contenu, étiquettes imprimables.

Administration commune (package `socle`, copié de kyslog 1.5 ; mode d'emploi docs/socle.md de kyslog) : premier
démarrage (code de premier accès, compte administrateur, TOTP facultatif, accès centralisé), Accès & sécurité (Keycloak,
Active Directory, comptes locaux, jetons d'API, passerelle SSO), Système, Mises à jour, Configuration, Alertes,
Journal d'audit, Ports, À propos. Tables du socle dans <données>/socle.sqlite (à part de kisk.sqlite : un import de
scanner tient une longue transaction d'écriture), comptes et réglages d'accès 1.x repris au premier démarrage.

API : /api/v1/* ; les chemins 1.x (/api/disks, /api/search, /api/ingest, /api/acces/*…) restent servis en alias
pendant la version 1.5 (en-tête Deprecation). Sans identité : 401 sur l'API (les fichiers de l'interface,
/api/v1/health, les scanners et les routes de connexion restent publics ; /api/v1/ingest a son propre jeton Bearer
KISK_TOKEN). Rôles : reader (consultation) / operator (+ modifier la fiche d'un disque) / admin (tout).
"""
from __future__ import annotations

import asyncio
import ctypes
import hmac
import io
import json
import logging
import os
import posixpath
import sqlite3
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import segno
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from ksocle.appliance import sante as sante_service
from ksocle.appliance import travaux
from .ingest import TAG_RE, TZ, RapportTropGros, ingest, max_corps, max_json, parse_body
import ksocle
from ksocle.admin import Appli, Socle, restauration_au_demarrage, assainir_au_demarrage
from ksocle.admin.messages import Refus
from ksocle.admin.routes import lire_ports_js

VERSION = "0.0.1-alpha"
HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
SCANNER = Path(os.environ.get("KISK_SCANNER_DIR", HERE.parent.parent / "scanner"))
RECEPTION_MAX = 3600                  # secondes pour recevoir un rapport : au-delà, l'import retiendrait les mises à jour
SCANNERS = ("kisk-scan.py", "kisk-scan.ps1")
KINDS = ("hdd", "ssd", "cle", "sd", "autre")
# import des scanners : un seul à la fois (mémoire de l'appliance), les suivants attendent leur tour au plus
# KISK_IMPORT_ATTENTE_S secondes (défaut 300) puis reçoivent 429 ; bornes de taille dans ingest.max_corps/max_json
IMPORT_EN_COURS = threading.Lock()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("kisk")

TITRES_ALERTES = {
    "import_off": ("Import des scanners désactivé : variable KISK_TOKEN non définie",
                   "Scanner import disabled: KISK_TOKEN variable not set"),
    "sans_scan": ("{n} disque(s) sans nouveau scan depuis plus de {j} jours : {codes}",
                  "{n} disk(s) not scanned for more than {j} days: {codes}"),
    "nas_echec": ("Dernier relevé en échec pour {n} partage(s) de NAS : {liste}",
                  "Last inventory failed for {n} NAS share(s): {liste}"),
}
REGLAGES_DEFAUT = {"alerte_scan_jours": 0}



def secrets_en_fichiers(noms: tuple[str, ...], env=os.environ) -> list[str]:
    """Secrets Docker : <NOM>_FILE (ex. /run/secrets/...) lu au démarrage quand <NOM> est vide ; le secret ne passe
    alors ni par .env ni par l'environnement visible du conteneur (docker inspect). 4 Kio au plus, fichier absent ou
    illisible = erreur au démarrage (jamais un secret vide en silence)."""
    lus = []
    for nom in noms:
        chemin = env.get(f"{nom}_FILE", "").strip()
        if not chemin or env.get(nom, "").strip():
            continue
        with open(chemin, "rb") as f:
            valeur = f.read(4097)
        if len(valeur) > 4096:
            raise RuntimeError(f"{nom}_FILE : fichier de plus de 4 Kio")
        env[nom] = valeur.decode().strip()
        lus.append(nom)
    return lus


secrets_en_fichiers(("KISK_TOKEN", "KISK_CLE_PASSERELLE"))


def cfg(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _appli() -> Appli:
    donnees = db.db_path().parent
    # variable commune du socle <APPLI>_DONNEES = toujours le dossier de KISK_DATA (secrets/ 1.x compris)
    os.environ["KISK_DONNEES"] = str(donnees)
    os.environ.setdefault("KISK_DEPOT_MAJ", "komavil/kisk")
    if not os.environ.get("KISK_ADRESSE_ANNONCEE") and cfg("KISK_URL"):
        os.environ["KISK_ADRESSE_ANNONCEE"] = cfg("KISK_URL")
    a = Appli.depuis_env("kisk", VERSION, base=donnees / "socle.sqlite")
    a.confirmer_acces = True             # identité redemandée pour ouvrir un accès, changer ou lire une sauvegarde
    return a


def migrer_1x(stock) -> list[str]:
    """kisk 1.x -> socle : comptes locaux (table comptes_locaux de kisk.sqlite, TOTP obligatoire en 1.x : état « on »,
    rôle admin) et réglages Keycloak / AD (table reglages, clés acces_oidc / acces_ad). Une seule fois : rien si le
    socle a déjà des comptes / réglages. Les tables 1.x restent dans kisk.sqlite (retour à 1.4 possible)."""
    faits = []
    with db.ro() as con:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        comptes = con.execute("SELECT utilisateur, hash, totp, cree, derniere FROM comptes_locaux").fetchall() \
            if "comptes_locaux" in tables else []
        reglages = dict(con.execute("SELECT cle, valeur FROM reglages WHERE cle IN ('acces_oidc','acces_ad')").fetchall()) \
            if "reglages" in tables else {}
    if comptes and not stock.lire("SELECT 1 FROM socle_comptes LIMIT 1"):
        for r in comptes:
            stock.ecrire("INSERT OR IGNORE INTO socle_comptes (utilisateur, hash, role, totp_secret, totp_etat, cree,"
                         " derniere, origine) VALUES (?,?,?,?,?,?,?,?)",
                         (r["utilisateur"], r["hash"], "admin", r["totp"] or None, "on" if r["totp"] else "off",
                          r["cree"], r["derniere"], "v1"))
        faits.append(f"{len(comptes)} compte(s) local(aux)")
    for ancien, nouveau in (("acces_oidc", "oidc"), ("acces_ad", "ad")):
        if ancien in reglages and stock.reglage(nouveau) is None:
            try:
                c = json.loads(reglages[ancien])
            except ValueError:
                continue
            c.setdefault("groupes_operateur", [])
            stock.poser(nouveau, c)
            faits.append(f"réglages {nouveau}")
    return faits


def preparer() -> tuple[Appli, list[str]]:
    """Base de kisk créée, puis reprise 1.x dans les tables du socle (avant Socle(), qui lit les comptes)."""
    db.init()
    appli = _appli()
    from ksocle.admin.stockage import Stockage
    stock = Stockage(appli.base)
    try:
        faits = migrer_1x(stock)
    finally:
        stock.fermer()
    return appli, faits


@asynccontextmanager
async def lifespan(_app):
    db.init()
    socle.demarre = time.time()
    if MIGRATION:
        log.info("migration 1.x -> socle : %s", ", ".join(MIGRATION))
    travaux.demarrer(db.db_path().parent, "kisk")
    app.state.taches = taches = [asyncio.create_task(sante_service.relancee(socle.maj.boucle)), asyncio.create_task(socle.alertes.boucle()),
                                 asyncio.create_task(socle.sauvegarde.boucle()),
              asyncio.create_task(sante_service.relancee(socle.securite.boucle)), asyncio.create_task(sante_service.relancee(socle.coupure.boucle))]
    # /proc/<kisk>/environ et mem illisibles aux autres processus du même utilisateur (collecteur des NAS)
    ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)                # PR_SET_DUMPABLE
    file_nas = nas                                        # celle qu'on démarre est celle qu'on arrête (module rechargé)
    file_nas.demarrer()
    app.state.fils = [file_nas.fil]
    yield
    await asyncio.to_thread(file_nas.arreter)
    for t in taches:
        t.cancel()


app = FastAPI(title="kisk", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
db.db_path().parent.mkdir(parents=True, exist_ok=True)
restauration_au_demarrage(db.db_path().parent)       # restauration posée en attente : avant d'ouvrir les bases
assainir_au_demarrage("kisk", db.db_path().parent / "socle.sqlite")     # appliance : base écrite machine éteinte, avant de l'ouvrir
_appli_kisk, MIGRATION = preparer()
socle = Socle(_appli_kisk, TITRES_ALERTES)
travaux.suivre_sauvegarde(socle.sauvegarde)


def _decrire(racine: Path) -> list:
    """Aperçu d'une sauvegarde (.kbak) : inventaire de kisk.sqlite (disques, partitions, fichiers, scans)."""
    f = racine / "kisk.sqlite"
    if not f.is_file():
        return []
    c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    try:
        return [(fr, en, c.execute(f"SELECT count(*) FROM {t}").fetchone()[0])
                for t, fr, en in (("disks", "Disques et cartes", "Disks and cards"), ("partitions", "Partitions", "Partitions"),
                                  ("files", "Fichiers inventoriés", "Inventoried files"), ("scans", "Scans", "Scans"))]
    except sqlite3.Error:
        return []
    finally:
        c.close()


# sauvegarde de l'application (.kbak) : tout <données> (inventaire kisk.sqlite, étiquettes, socle.sqlite : comptes,
# jetons, audit ; secrets/)
socle.sauvegarde.decrire = _decrire
# publiques : santé, téléchargement des scanners, import (jeton Bearer KISK_TOKEN vérifié par la route)
# rapport d'un scanner : lu en flux et borné par la route (KISK_IMPORT_MAX_CORPS_MIO)
socle.envois |= dict.fromkeys(("/api/v1/ingest", "/api/ingest"))
socle.publiques |= {"/api/v1/health", "/api/health", "/api/v1/ingest", "/api/ingest"} | \
    {f"{p}/scanner/{n}" for p in ("/api/v1", "/api") for n in SCANNERS}
# modifier la fiche d'un disque (nom, lieu, notes, étiquettes, couleur, type) : opérateur ; supprimer : admin (défaut)
socle.regles += [(("PATCH",), "/api/v1/disks/", "operator"), (("PATCH",), "/api/disks/", "operator")]


@app.middleware("http")
async def depreciation(request: Request, call_next):
    """Chemins 1.x de kisk (/api/… hors /api/v1/) : servis pendant la 1.5, signalés par l'en-tête Deprecation."""
    rep = await call_next(request)
    p = request.url.path
    if p.startswith("/api/") and not p.startswith("/api/v1/"):
        rep.headers["Deprecation"] = "true"
    return rep


socle.installer(app)

# appliance immuable (.iso / .ova) : page Système immuable, relais du moteur root (absent dans le conteneur)
from ksocle.appliance.page import installer as installer_immuable  # noqa: E402

immuable = installer_immuable(app, socle, "kisk")


def route(methode: str, *chemins: str):
    def deco(f):
        for c in chemins:
            app.add_api_route(c, f, methods=[methode])
        return f
    return deco


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _audit(request: Request, action: str, objet: str, detail=None, resultat: str = "ok") -> None:
    i = getattr(request.state, "identite", None)
    socle.audit.ecrire(i.utilisateur if i else "?", i.methode if i else "", action, objet, detail, resultat, _ip(request))


# NAS et partages SMB / NFS : /api/v1/nas (administrateur), /api/v1/inventory (opérateur)
from .nas.routes import installer as installer_nas  # noqa: E402
from .nas.service import lien  # noqa: E402

nas = installer_nas(app, socle, _audit)


@app.exception_handler(OverflowError)
async def nombre_trop_grand(request: Request, exc: OverflowError):
    """Identifiant au-delà de 64 bits : SQLite le refuse, ce n'est pas une panne."""
    return JSONResponse({"detail": "inconnu"}, 404)


# --- réglages propres à kisk (page Réglages) : règle d'alerte sur l'âge des scans --------------------------------
def reglages_kisk() -> dict:
    r = dict(REGLAGES_DEFAUT)
    r.update(socle.stock.reglage("kisk", {}) or {})
    return r


def poser_reglages_kisk(corps: dict) -> dict:
    r = reglages_kisk()
    if "alerte_scan_jours" in corps:
        v = corps["alerte_scan_jours"]
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 3650:
            raise HTTPException(422, "alerte_scan_jours : entier de 0 à 3650")
        r["alerte_scan_jours"] = v
    socle.stock.poser("kisk", r)
    return r


socle.config.section("settings", reglages_kisk, poser_reglages_kisk, {"alerte_scan_jours": "0 (jamais) à 3650"})
socle.ports = lambda: lire_ports_js(STATIC / "ports-data.js")


# --- alertes : import désactivé, disques non rescannés ; rapport du jour -----------------------------------------
def _problemes() -> list[dict]:
    sortie = []
    if not cfg("KISK_TOKEN"):
        sortie.append({"cle": "import_off", "niveau": "warn", "code": "import_off", "params": {}})
    j = reglages_kisk()["alerte_scan_jours"]
    if j > 0:
        limite = datetime.fromtimestamp(time.time() - j * 86400, TZ).isoformat(timespec="seconds")
        with db.ro() as con:
            vieux = [r[0] for r in con.execute(
                "SELECT code FROM disks WHERE last_scan IS NOT NULL AND last_scan < ? ORDER BY code", (limite,))]
        if vieux:
            sortie.append({"cle": "sans_scan", "niveau": "warn", "code": "sans_scan",
                           "params": {"n": len(vieux), "j": j,
                                      "codes": ", ".join(vieux[:10]) + (" …" if len(vieux) > 10 else "")}})
    return sortie + nas.problemes()


def _rapport(lang: str) -> tuple[str, str]:
    en = lang == "en"
    jour = datetime.fromtimestamp(time.time() - 86400, TZ).isoformat(timespec="seconds")
    with db.ro() as con:
        a = con.execute(f"SELECT COUNT(*), {db.somme('file_count')}, {db.somme('used')}, MAX(last_scan)"
                        " FROM disks").fetchone()
        scans = con.execute("SELECT d.code, s.at, s.file_count FROM scans s JOIN disks d ON d.id=s.disk_id"
                            " WHERE s.at >= ? ORDER BY s.at DESC", (jour,)).fetchall()
    li = [("Disks" if en else "Disques") + f" : {a[0]}", ("Indexed files" if en else "Fichiers indexés") + f" : {a[1]}",
          ("Data used" if en else "Données occupées") + f" : {a[2]} " + ("bytes" if en else "octets"),
          ("Last scan" if en else "Dernier scan") + f" : {a[3] or '—'}", "",
          ("Scans in the last 24 h" if en else "Scans des dernières 24 h") + f" : {len(scans)}"]
    li += [f"  {c} · {at} · {n}" for c, at, n in scans[:20]]
    probs = socle.alertes.problemes()
    li += ["", ("Open problems" if en else "Problèmes en cours") + f" : {len(probs)}"]
    li += [f"  - {p['titre_en' if en else 'titre_fr']}" for p in probs]
    return ("Daily report" if en else "Rapport du jour"), "\n".join(li) + "\n"


socle.alertes.verifier = _problemes
socle.alertes.rapport_texte = _rapport


@route("GET", "/api/v1/settings")
def settings():
    return reglages_kisk()


@route("PUT", "/api/v1/settings")
async def poser_settings(request: Request):
    try:
        corps = await request.json()
    except ValueError:
        corps = None
    if not isinstance(corps, dict) or "alerte_scan_jours" not in corps:
        raise HTTPException(400, "corps JSON {alerte_scan_jours : entier} attendu")
    avant = reglages_kisk()
    apres = await asyncio.to_thread(poser_reglages_kisk, corps)
    changes = {k: [avant[k], apres[k]] for k in apres if avant.get(k) != apres[k]}
    if changes:
        _audit(request, "config.settings", "settings", changes)
    return apres


# --- Helpers ------------------------------------------------------------------------------------------------

def _iso(epoch) -> str | None:
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(int(epoch), TZ).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def disk_dict(r) -> dict:
    d = dict(r)
    d["tags"] = json.loads(d.get("tags") or "[]")
    return d


def entry_dict(r) -> dict:
    d = {
        "id": r["id"], "disk_id": r["disk_id"], "disk_code": r["code"], "disk_name": r["dname"],
        "partition_id": r["partition_id"], "path": r["path"], "name": r["name"], "is_dir": bool(r["is_dir"]),
        "size": r["size"], "mtime": _iso(r["mtime"]), "category": None if r["is_dir"] else r["category"],
        "child_count": r["child_count"] if r["is_dir"] else None, "kind": r["kind"],
    }
    if r["proto"]:
        d["share"] = {"proto": r["proto"], "name": r["partage"], "address": r["adresse"]}
        d["link"] = lien(r["proto"], r["adresse"], r["partage"], r["path"])
    return d


ENTRY_SQL = ("SELECT f.*, d.code, d.name AS dname, d.kind, s.proto, s.nom AS partage, n.adresse FROM files f"
             " JOIN disks d ON d.id=f.disk_id LEFT JOIN partages s ON s.partition_id=f.partition_id"
             " LEFT JOIN nas n ON n.disk_id=f.disk_id ")


def get_disk_or_404(con, disk_id: int):
    r = con.execute("SELECT * FROM disks WHERE id=?", (disk_id,)).fetchone()
    if not r:
        raise HTTPException(404, "disque inconnu")
    return r


# --- Routes -------------------------------------------------------------------------------------------------

def _lire_base() -> None:
    with db.ro() as con:
        con.execute("SELECT count(*) FROM disks").fetchone()


@route("GET", "/api/v1/health", "/api/health")
def health():
    return sante_service.reponse({"version": VERSION}, [_lire_base, lambda: socle.stock.reglage("oidc")],
                                 getattr(app.state, "taches", ()), getattr(app.state, "fils", ()), socle.garde)


@route("GET", "/api/v1/instance", "/api/config")
def config():
    return {"url": cfg("KISK_URL", "http://127.0.0.1:8099"), "version": VERSION}


@route("GET", "/api/v1/stats", "/api/stats")
def stats():
    with db.ro() as con:
        a = con.execute(
            f"SELECT COUNT(*) n, {db.somme('file_count')} f, {db.somme('used')} u, {db.somme('size')} s,"
            " MAX(last_scan) l, COALESCE(SUM(kind='nas'),0) nas FROM disks").fetchone()
        partages = con.execute("SELECT COUNT(*), COALESCE(SUM(releve_le IS NOT NULL),0) FROM partages").fetchone()
        par_type = con.execute(f"SELECT kind, COUNT(*) count, {db.somme('file_count')} files,"
                               f" {db.somme('used')} bytes FROM disks GROUP BY kind ORDER BY kind").fetchall()
        cats = con.execute(
            f"SELECT category, COUNT(*) count, {db.somme('size')} bytes FROM files WHERE is_dir=0"
            " GROUP BY category ORDER BY bytes DESC").fetchall()
        recent = con.execute(
            "SELECT s.*, d.code disk_code, d.name disk_name FROM scans s JOIN disks d ON d.id=s.disk_id"
            " ORDER BY s.at DESC, s.id DESC LIMIT 10").fetchall()
    return {"disks": a["n"], "files": a["f"], "bytes": a["u"], "capacity": a["s"], "last_scan": a["l"],
            "nas": a["nas"], "shares": partages[0], "shares_inventoried": partages[1],
            "kinds": [dict(k) for k in par_type], "categories": [dict(c) for c in cats], "recent_scans": [dict(r) for r in recent]}


@route("GET", "/api/v1/disks", "/api/disks")
def disks(q: str = "", tag: str = "", kind: str = ""):
    sql, args = "SELECT * FROM disks WHERE 1=1", []
    if q:
        like = f"%{q.lower()}%"
        sql += (" AND (lower(code) LIKE ? OR lower(name) LIKE ? OR lower(model) LIKE ? OR lower(vendor) LIKE ?"
                " OR lower(serial) LIKE ? OR lower(location) LIKE ? OR lower(notes) LIKE ? OR lower(tags) LIKE ?)")
        args += [like] * 8
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    sql += " ORDER BY code"
    with db.ro() as con:
        rows = [disk_dict(r) for r in con.execute(sql, args)]
    if tag:
        rows = [r for r in rows if tag in r["tags"]]
    return rows


@route("GET", "/api/v1/tags", "/api/tags")
def tags():
    with db.ro() as con:
        s = set()
        for r in con.execute("SELECT tags FROM disks"):
            s.update(json.loads(r[0] or "[]"))
    return sorted(s, key=str.lower)


@route("GET", "/api/v1/disks/{disk_id}", "/api/disks/{disk_id}")
def disk(disk_id: int):
    with db.ro() as con:
        d = disk_dict(get_disk_or_404(con, disk_id))
        d["partitions"] = [dict(p) for p in con.execute(
            "SELECT id, number, device, fstype, fslabel, fsuuid, size, used, file_count FROM partitions"
            " WHERE disk_id=? ORDER BY number, id", (disk_id,))]
        d["categories"] = [dict(c) for c in con.execute(
            f"SELECT category, COUNT(*) count, {db.somme('size')} bytes FROM files WHERE disk_id=? AND is_dir=0"
            " GROUP BY category ORDER BY bytes DESC", (disk_id,))]
        d["scans"] = [dict(s) for s in con.execute(
            "SELECT id, at, host, file_count, bytes, duration_s, errors FROM scans WHERE disk_id=?"
            " ORDER BY at DESC, id DESC LIMIT 20", (disk_id,))]
    return d


class DiskPatch(BaseModel):
    name: str | None = Field(None, max_length=120)
    location: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=5000)
    tags: list[str] | None = Field(None, max_length=30)
    color: str | None = Field(None, max_length=7)
    kind: str | None = None


@route("PATCH", "/api/v1/disks/{disk_id}", "/api/disks/{disk_id}")
def patch_disk(disk_id: int, body: DiskPatch, request: Request):
    data = body.model_dump(exclude_unset=True)
    if "kind" in data and data["kind"] not in (*KINDS, "nas"):
        raise HTTPException(422, f"type invalide (attendu : {', '.join(KINDS)})")
    if "color" in data and data["color"] not in (None, "") and not (
            len(data["color"]) == 7 and data["color"][0] == "#"
            and all(c in "0123456789abcdefABCDEF" for c in data["color"][1:])):
        raise HTTPException(422, "couleur invalide (#rrggbb)")
    if data.get("color") == "":
        data["color"] = None
    if "tags" in data:
        tg = []
        for t in data["tags"] or []:
            t = t.strip()
            if not TAG_RE.match(t):
                raise HTTPException(422, f"étiquette invalide : {t!r}")
            if t not in tg:
                tg.append(t)
        data["tags"] = json.dumps(tg, ensure_ascii=False)
    if "name" in data:
        data["name"] = (data["name"] or "").strip()
        if not data["name"]:
            raise HTTPException(422, "nom vide")
    for k in ("location", "notes"):
        if k in data:
            data[k] = (data[k] or "").strip()
    cols = {"name", "location", "notes", "tags", "color", "kind"}
    with db.tx() as con:
        est_nas = get_disk_or_404(con, disk_id)["kind"] == "nas"
        if "kind" in data and est_nas != (data["kind"] == "nas"):
            raise HTTPException(422, "le type NAS ne se choisit pas et ne se change pas")
        for k, v in data.items():
            if k in cols:  # nom de colonne pris dans une liste fermée, valeur paramétrée
                con.execute(f"UPDATE disks SET {k}=? WHERE id=?", (v, disk_id))
    d = disk(disk_id)
    _audit(request, "disk.update", d["code"], {k: v for k, v in data.items() if k != "notes"} |
           ({"notes": "…"} if "notes" in data else {}))
    return d


@route("DELETE", "/api/v1/disks/{disk_id}", "/api/disks/{disk_id}")
def delete_disk(disk_id: int, request: Request):
    with db.tx() as con:
        code = get_disk_or_404(con, disk_id)["code"]
        secret_nas = nas.avant_suppression(con, disk_id)
        if secret_nas and getattr(getattr(request.state, "identite", None), "methode", "") == "jeton":
            raise Refus(403, "auth.humain_requis")       # comme toute écriture sur un NAS déclaré
        db.purge_fts(con, disk_id)
        con.execute("DELETE FROM files WHERE disk_id=?", (disk_id,))
        con.execute("DELETE FROM disks WHERE id=?", (disk_id,))
    nas.apres_suppression(disk_id, secret_nas)
    _audit(request, "nas.delete" if secret_nas else "disk.delete", code)
    return {"ok": True}


def _norm(path: str) -> str:
    return posixpath.normpath("/" + (path or "").strip("/"))


@route("GET", "/api/v1/disks/{disk_id}/tree", "/api/disks/{disk_id}/tree")
def tree(disk_id: int, partition: int | None = None, path: str = "/", limit: int = Query(2000, ge=1, le=5000),
         offset: int = Query(0, ge=0)):
    path = _norm(path)
    with db.ro() as con:
        get_disk_or_404(con, disk_id)
        if partition is None:
            r = con.execute("SELECT id FROM partitions WHERE disk_id=? ORDER BY file_count DESC, number LIMIT 1",
                            (disk_id,)).fetchone()
            if not r:
                return {"path": "/", "parent": None, "partition_id": None, "total": 0, "entries": []}
            partition = r["id"]
        elif not con.execute("SELECT 1 FROM partitions WHERE id=? AND disk_id=?", (partition, disk_id)).fetchone():
            raise HTTPException(404, "partition inconnue")
        if path != "/" and not con.execute(
                "SELECT 1 FROM files WHERE partition_id=? AND path=? AND is_dir=1", (partition, path)).fetchone():
            raise HTTPException(404, "dossier introuvable")
        rows = con.execute(ENTRY_SQL + "WHERE f.partition_id=? AND f.parent=? ORDER BY f.is_dir DESC, lower(f.name), f.id"
                           " LIMIT ? OFFSET ?", (partition, path, limit, offset)).fetchall()
        total = con.execute("SELECT COUNT(*) FROM files WHERE partition_id=? AND parent=?", (partition, path)).fetchone()[0]
    return {"path": path, "parent": None if path == "/" else posixpath.dirname(path),
            "partition_id": partition, "total": total, "entries": [entry_dict(r) for r in rows]}


@route("GET", "/api/v1/disks/{disk_id}/top", "/api/disks/{disk_id}/top")
def top(disk_id: int, n: int = Query(10, ge=1, le=100)):
    with db.ro() as con:
        get_disk_or_404(con, disk_id)
        rows = con.execute(ENTRY_SQL + "WHERE f.disk_id=? AND f.parent='/' ORDER BY f.size DESC LIMIT ?",
                           (disk_id, n)).fetchall()
    return [entry_dict(r) for r in rows]


@route("GET", "/api/v1/search", "/api/search")
def search(q: str = Query(..., min_length=1, max_length=200), disk: int | None = None,
           category: str | None = None, kind: str | None = None, partition: int | None = None,
           limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    q = q.strip()
    where, args = [], []
    if len(q) >= 3:
        where.append("f.id IN (SELECT rowid FROM files_fts WHERE files_fts MATCH ?)")
        args.append('"' + q.replace('"', '""') + '"')
    else:
        where.append("lower(f.name) LIKE ? ESCAPE '\\'")
        args.append("%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    if disk is not None:
        where.append("f.disk_id=?")
        args.append(disk)
    if category:
        where.append("f.category=?")
        args.append(category)
    if partition is not None:
        where.append("f.partition_id=?")
        args.append(partition)
    if kind:       # type de support : hdd, ssd, cle, sd, nas, autre, ou « disque » = tout sauf les NAS
        where.append("f.disk_id IN (SELECT id FROM disks WHERE kind<>'nas')" if kind == "disque"
                     else "f.disk_id IN (SELECT id FROM disks WHERE kind=?)")
        args += [] if kind == "disque" else [kind]
    w = " WHERE " + " AND ".join(where)
    with db.ro() as con:
        total = con.execute("SELECT COUNT(*) FROM files f" + w, args).fetchone()[0]
        rows = con.execute(ENTRY_SQL + w + " ORDER BY f.is_dir DESC, d.code, f.path LIMIT ? OFFSET ?",
                           args + [limit, offset]).fetchall()
    return {"total": total, "items": [entry_dict(r) for r in rows]}


@route("GET", "/api/v1/disks/{disk_id}/qr.svg", "/api/disks/{disk_id}/qr.svg")
def qr(disk_id: int, size: int = Query(4, ge=1, le=20), partition: int | None = None):
    with db.ro() as con:
        get_disk_or_404(con, disk_id)
        if partition is not None and not con.execute("SELECT 1 FROM partitions WHERE id=? AND disk_id=?",
                                                     (partition, disk_id)).fetchone():
            raise HTTPException(404, "partition inconnue")
    url = f"{cfg('KISK_URL', 'http://127.0.0.1:8099').rstrip('/')}/#/disques/{disk_id}?tab=contenu"
    if partition is not None:
        url += f"&partition={partition}"
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=size, border=0, dark="#000", light=None,
                                    xmldecl=False, svgns=True, omitsize=True)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "max-age=86400"})


def _importer(corps, limite: int, fermer):
    try:
        with corps:
            rep = parse_body(corps, limite)
        return rep, ingest(rep)
    finally:
        fermer()
        IMPORT_EN_COURS.release()


@route("POST", "/api/v1/ingest", "/api/ingest")
async def ingest_route(request: Request):
    token = cfg("KISK_TOKEN")
    if not token:
        raise HTTPException(503, "import désactivé : KISK_TOKEN non défini")
    auth = request.headers.get("authorization", "")
    if not hmac.compare_digest(auth.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "jeton invalide")
    borne = max_corps()
    try:
        annonce = int(request.headers.get("content-length") or 0)
    except ValueError:
        raise HTTPException(400, "Content-Length invalide")
    if annonce > borne:
        raise HTTPException(413, "rapport trop gros")
    try:
        attente = max(0.0, float(cfg("KISK_IMPORT_ATTENTE_S", "300") or 300))
    except ValueError:
        attente = 300.0
    fin = time.monotonic() + attente
    while not IMPORT_EN_COURS.acquire(blocking=False):
        if time.monotonic() >= fin:
            raise HTTPException(429, "un autre import est en cours, réessayer plus tard", headers={"Retry-After": "60"})
        await asyncio.sleep(0.5)
    try:
        fermer = travaux.ouvrir("import")
    except Refus:
        # mise à jour en train d'être mise en service : refusé avant de recevoir le rapport, le scanner le renvoie
        IMPORT_EN_COURS.release()
        raise HTTPException(503, travaux.MESSAGE[0], headers={"Retry-After": "60"})
    except BaseException:
        IMPORT_EN_COURS.release()
        raise
    remis = False   # une fois le corps reçu, le fil d'import possède le verrou et le fichier (déconnexion du client comprise)
    try:
        # corps écrit sur le disque de données au-delà de 8 Mio (pas de copie complète en mémoire ni dans /tmp)
        corps = tempfile.SpooledTemporaryFile(max_size=8 * 1024**2, dir=db.db_path().parent)
        try:
            recu = 0
            async with asyncio.timeout(RECEPTION_MAX):
                async for chunk in request.stream():
                    recu += len(chunk)
                    if recu > borne:
                        raise HTTPException(413, "rapport trop gros")
                    corps.write(chunk)
            corps.seek(0)
        except TimeoutError:
            corps.close()
            raise HTTPException(408, "rapport reçu trop lentement")
        except BaseException:
            corps.close()
            raise
        remis = True
        try:
            # hors de la boucle : l'interface reste servie pendant l'import ; shield : le fil démarre et relâche le
            # verrou même si la requête est annulée
            rep, r = await asyncio.shield(asyncio.to_thread(_importer, corps, max_json(), fermer))
        except RapportTropGros as e:
            raise HTTPException(413, str(e))
        except (ValueError, json.JSONDecodeError) as e:
            raise HTTPException(422, str(e))
    finally:
        if not remis:
            fermer()
            IMPORT_EN_COURS.release()
    socle.audit.ecrire("scanner", "jeton", "disk.ingest", r["code"],
                       {"fichiers": r["files"], "dossiers": r["dirs"], "nouveau": r["created"],
                        "hote": str(rep.get("host") or "")[:100]}, "ok", _ip(request))
    return r


@route("GET", "/api/v1/scanner/{name}", "/api/scanner/{name}")
def scanner(name: str):
    if name not in SCANNERS:
        raise HTTPException(404, "inconnu")
    f = SCANNER / name
    if not f.is_file():
        raise HTTPException(404, "scanner absent de l'image")
    return FileResponse(f, media_type="text/plain; charset=utf-8", filename=name)


@app.get("/api/{rest:path}")
def api_404(rest: str):
    raise HTTPException(404, "route inconnue")


# interface commune (socle d'administration, composant Ports) servie depuis ksocle (copie figée app/_vendor), avant
# le dossier statique de l'appli
app.mount("/socle", StaticFiles(directory=Path(ksocle.chemin_web()) / "socle"), name="ksocle-socle")


@app.get("/ports-view.js", include_in_schema=False)
def ports_view():
    return FileResponse(Path(ksocle.chemin_web()) / "ports-view.js", media_type="text/javascript")


app.mount("/", StaticFiles(directory=STATIC, html=True, check_dir=False), name="static")
