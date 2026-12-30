# SPDX-License-Identifier: AGPL-3.0-or-later
"""API des NAS. Deux préfixes, pour que les droits soient ceux du socle, fermés par défaut :
  /api/v1/nas            déclarer, modifier, approuver, supprimer : administrateur, personne seulement (pas de jeton)
  /api/v1/inventory/{id} lister, choisir, inventorier, annuler : opérateur
La lecture (GET) est ouverte au rôle lecture ; le compte SMB n'est montré qu'à un administrateur, le mot de passe à
personne."""
from __future__ import annotations

import asyncio

from fastapi import Request
from ksocle.admin.messages import Refus, langue_requete

from .. import db
from .service import EXCLUSIONS_DEFAUT, ServiceNas

ECR = ("POST", "PUT", "PATCH", "DELETE")
CORPS_MAX = 256 << 10


def installer(app, socle, audit) -> ServiceNas:
    svc = ServiceNas(socle)
    socle.regles += [(ECR, "/api/v1/nas", "admin"), (ECR, "/api/v1/inventory/", "operator")]
    socle.humains.append((ECR, "/api/v1/nas", False))

    def langue(request: Request) -> str:
        return langue_requete(request.headers, socle.appli.langue_defaut)

    def admin(request: Request) -> bool:
        i = getattr(request.state, "identite", None)
        return bool(i and i.role == "admin")

    async def corps(request: Request) -> dict:
        import json
        b = b""
        async for x in request.stream():
            b += x
            if len(b) > CORPS_MAX:
                raise Refus(413, "nas.champ", champ="corps")
        try:
            c = json.loads(b or b"{}")
        except (ValueError, RecursionError):
            c = None
        if not isinstance(c, dict):
            raise Refus(400, "corps.json")
        return c

    def un(did: int, request: Request) -> dict:
        with db.ro() as con:
            return svc.vue(con, svc.ligne(con, did), langue(request), admin(request))

    def code(did: int) -> str:
        with db.ro() as con:
            return svc.ligne(con, did)["code"]

    @app.get("/api/v1/nas")
    def nas_liste(request: Request):
        with db.ro() as con:
            ids = [r[0] for r in con.execute("SELECT disk_id FROM nas n JOIN disks d ON d.id=n.disk_id ORDER BY d.code")]
            return {"nas": [svc.vue(con, svc.ligne(con, i), langue(request), admin(request)) for i in ids],
                    "exclusions_defaut": EXCLUSIONS_DEFAUT}

    @app.get("/api/v1/nas/{did}")
    def nas_un(did: int, request: Request):
        return un(did, request)

    @app.post("/api/v1/nas")
    async def nas_creer(request: Request):
        c = await corps(request)
        did = await asyncio.to_thread(svc.creer, c)
        v = await asyncio.to_thread(un, did, request)
        audit(request, "nas.create", v["code"], {"adresse": v["adresse"], "smb": v["smb"], "nfs": v["nfs"],
                                                 "compte": bool(v.get("utilisateur"))})
        return v

    @app.patch("/api/v1/nas/{did}")
    async def nas_modifier(did: int, request: Request):
        c = await corps(request)
        change = await asyncio.to_thread(svc.modifier, did, c)
        v = await asyncio.to_thread(un, did, request)
        if change:
            audit(request, "nas.update", v["code"], {"champs": change, "adresse": v["adresse"]})
        return v

    @app.post("/api/v1/nas/{did}/identity")
    async def nas_identite(did: int, request: Request):
        c = await corps(request)
        i = await asyncio.to_thread(svc.approuver, did, c.get("identite"))
        audit(request, "nas.identity", await asyncio.to_thread(code, did), {"identite": i})
        return await asyncio.to_thread(un, did, request)

    @app.post("/api/v1/inventory/{did}/list")
    async def nas_lister(did: int, request: Request):
        r = await asyncio.to_thread(svc.lister, did)
        detail = {"partages": r["partages"]} | {p: (r[p].get("cle") or "ok") for p in ("smb", "nfs") if r.get(p)}
        ok = all(r[p].get("ok") for p in ("smb", "nfs") if r.get(p))
        audit(request, "nas.list", await asyncio.to_thread(code, did), detail, "ok" if ok else "echec")
        return await asyncio.to_thread(un, did, request)

    @app.put("/api/v1/inventory/{did}/selection")
    async def nas_choisir(did: int, request: Request):
        c = await corps(request)
        n = await asyncio.to_thread(svc.choisir, did, c.get("partages"))
        audit(request, "nas.selection", await asyncio.to_thread(code, did), {"partages": n})
        return await asyncio.to_thread(un, did, request)

    @app.post("/api/v1/inventory/{did}/scan")
    async def nas_relever(did: int, request: Request):
        c = await corps(request)
        i = getattr(request.state, "identite", None)
        n = await asyncio.to_thread(svc.demander, did, c.get("partages"), "manuel", i.utilisateur if i else "?")
        audit(request, "nas.scan", await asyncio.to_thread(code, did), {"partages": n})
        return await asyncio.to_thread(un, did, request)

    @app.post("/api/v1/inventory/{did}/cancel")
    async def nas_annuler(did: int, request: Request):
        n = await asyncio.to_thread(svc.annuler, did)
        audit(request, "nas.cancel", await asyncio.to_thread(code, did), {"releves": n})
        return await asyncio.to_thread(un, did, request)

    return svc
