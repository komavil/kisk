# SPDX-License-Identifier: AGPL-3.0-or-later
"""NAS contre de vrais serveurs Samba, rpcbind et NFS-Ganesha locaux (tests/nas-reel/lancer.sh). Sauté ailleurs."""
import ctypes
import os
import time

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("KISK_NAS_REEL") != "1", reason="serveurs réels : tests/nas-reel/lancer.sh")

from test_api import client  # noqa: E402,F401


def attendre(c, did, s=60):
    fin = time.time() + s
    while time.time() < fin:
        v = c.get(f"/api/v1/nas/{did}").json()
        if all((p["releve"] or {}).get("etat") not in ("attente", "en_cours") for p in v["partages"]):
            return v
        time.sleep(0.1)
    raise AssertionError(v)


def noms(c, did, pid, chemin="/"):
    return {e["name"]: e for e in c.get(f"/api/v1/disks/{did}/tree", params={"partition": pid, "path": chemin}).json()["entries"]}


def test_smb_compte(client):  # noqa: F811
    r = client.post("/api/v1/nas", json={"nom": "NAS", "adresse": "127.0.0.1", "smb": True, "nfs": False,
                                         "utilisateur": "daemon", "mot_de_passe": "motdepasse"})
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    # premier contact : identité montrée, rien d'authentifié
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    assert v["liste"]["smb"]["erreur"]["key"] == "nas.identite_inconnue" and v["partages"] == []
    assert client.post(f"/api/v1/nas/{did}/identity", json={"identite": "autre"}).status_code == 409
    assert client.post(f"/api/v1/nas/{did}/identity", json={"identite": v["identite_a_approuver"]}).status_code == 200
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    p = {x["nom"]: x for x in v["partages"]}
    assert v["liste"]["smb"]["ok"] and v["protection"] == "chiffree" and set(p) == {"commun", "prive", "interdit"}
    assert p["prive"]["commentaire"] == "Réservé" and p["prive"]["acces"] == "ok" and p["prive"]["taille"] > 0
    assert p["interdit"]["acces"] == "refuse"
    client.patch(f"/api/v1/nas/{did}", json={"masquer_admin": False})
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    assert "cache$" in {x["nom"] for x in v["partages"]}
    # inventaire de deux partages
    ids = [p["prive"]["id"], p["commun"]["id"]]
    assert client.put(f"/api/v1/inventory/{did}/selection", json={"partages": ids}).status_code == 200
    assert client.post(f"/api/v1/inventory/{did}/scan").status_code == 200
    v = attendre(client, did)
    b = {x["nom"]: x for x in v["partages"]}
    assert b["prive"]["releve"]["etat"] == "ok", b["prive"]["releve"]
    assert b["prive"]["bilan"]["fichiers"] == 3003 and b["prive"]["bilan"]["exclus"] == 1
    assert b["prive"]["bilan"]["erreurs"] == 1                     # dossier « ferme » illisible
    n = noms(client, did, ids[0])
    assert n["docs"]["is_dir"] and n["docs"]["size"] == 10 and n["docs"]["child_count"] == 2
    assert n["film.mkv"]["size"] == 5000 and n["film.mkv"]["mtime"].startswith("2020-09-13")
    assert "@Recycle" not in n and n["docs"]["link"] == r"\\127.0.0.1\prive\docs"
    # liens et renvoi DFS : jamais suivis (ni /etc, ni l'autre partage)
    assert b["prive"]["bilan"]["ignores"] == 1 and not {"lien-dehors", "renvoi-dfs"} & set(n)
    assert noms(client, did, ids[0], "/lien-dedans") == {}
    s = client.get("/api/v1/search", params={"q": "été.pdf", "kind": "nas"}).json()
    assert s["total"] >= 2 and s["items"][0]["share"]["proto"] == "smb"
    assert client.get("/api/v1/search", params={"q": "passwd"}).json()["total"] == 0


def test_smb_invite_et_mauvais_compte(client):  # noqa: F811
    did = client.post("/api/v1/nas", json={"adresse": "127.0.0.1", "smb": True}).json()["id"]
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    p = {x["nom"]: x for x in v["partages"]}
    assert v["protection"] == "aucune" and p["commun"]["acces"] == "ok" and p["prive"]["acces"] == "refuse"
    client.patch(f"/api/v1/nas/{did}", json={"utilisateur": "daemon", "mot_de_passe": "faux"})
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    client.post(f"/api/v1/nas/{did}/identity", json={"identite": v["identite_a_approuver"]})
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    assert v["liste"]["smb"]["erreur"]["key"] == "nas.smb_auth"
    # compte inconnu : Samba ouvre une session invité ; refusée puisque la signature est exigée
    client.patch(f"/api/v1/nas/{did}", json={"utilisateur": "inconnu", "mot_de_passe": "x"})
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    client.post(f"/api/v1/nas/{did}/identity", json={"identite": v["identite_a_approuver"]})
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    assert v["liste"]["smb"]["erreur"]["key"] == "nas.smb_invite"


@pytest.fixture(scope="module")
def export_rempli():
    from app.nas.nfs import SessionNfs
    s = SessionNfs({"ip": "127.0.0.1"})
    lib, vp, cp = s.lib, ctypes.c_void_p, ctypes.c_char_p
    lib.nfs_symlink.argtypes = [vp, cp, cp]
    c = s.monter("/srv/partage", 3)
    for d in (b"/docs", b"/docs/sous", b"/.snapshot"):
        assert lib.nfs_mkdir(c, d) == 0, lib.nfs_get_error(c)
    for f, t in ((b"/docs/a.txt", b"bonjour"), ("/docs/sous/été.pdf".encode(), b"x"), (b"/docs/anti\\slash", b""),
                 (b"/docs/\xff.bin", b""), (b"/.snapshot/v", b"")):
        fh = vp()
        assert lib.nfs_creat(c, f, 0o644, ctypes.byref(fh)) == 0, lib.nfs_get_error(c)
        if t:
            lib.nfs_write(c, fh, len(t), t)
        lib.nfs_close(c, fh)
    assert lib.nfs_symlink(c, b"/etc", b"/lien") == 0
    s.demonter(c)


@pytest.mark.parametrize("v4", [False, True])
def test_nfs(client, export_rempli, monkeypatch, v4):  # noqa: F811
    if v4:                              # serveur sans portmapper : pseudo-racine NFS v4
        monkeypatch.setenv("KISK_NAS_PORTMAP", "1")
    did = client.post("/api/v1/nas", json={"adresse": "127.0.0.1", "smb": False, "nfs": True}).json()["id"]
    v = client.post(f"/api/v1/inventory/{did}/list").json()
    p = {x["nom"]: x for x in v["partages"]}
    partage, reserve = ("/export/partage", "/reserve") if v4 else ("/srv/partage", "/srv/reserve")
    # v4 : Ganesha cache dans la pseudo-racine l'export que ce client n'a pas le droit de voir
    assert set(p) == ({partage} if v4 else {partage, reserve}), list(p)
    assert v["liste"]["nfs"]["version"] == (4 if v4 else 3)
    assert p[partage]["acces"] == "ok", p
    assert v4 or p[reserve]["acces"] == "refuse" and "insecure" in p[reserve]["erreur"]["detail"], p
    client.post(f"/api/v1/inventory/{did}/scan", json={"partages": [p[partage]["id"]]})
    v = attendre(client, did)
    x = next(q for q in v["partages"] if q["nom"] == partage)
    assert x["releve"]["etat"] == "ok", x["releve"]
    assert x["bilan"]["fichiers"] == 4 and x["bilan"]["ignores"] == 1 and x["bilan"]["exclus"] == 1
    n = noms(client, did, x["id"], "/docs")
    assert set(n) == {"a.txt", "sous", "anti\\slash", "\ufffd.bin"} and n["a.txt"]["size"] == 7
    assert noms(client, did, x["id"], "/docs/sous")["été.pdf"]["link"] == f"nfs://127.0.0.1{partage}/docs/sous/%C3%A9t%C3%A9.pdf"
