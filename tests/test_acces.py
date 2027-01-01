# SPDX-License-Identifier: AGPL-3.0-or-later
"""Accès (socle commun, repris de kyslog) : assistant de premier démarrage (code -> compte -> TOTP -> accès
centralisé -> fin), TOTP facultatif, connexion en deux temps, mon compte, rôles reader / operator / admin (fiche d'un
disque : opérateur ; suppression : admin), jetons d'API, Keycloak (fournisseur simulé), passerelle SSO, alias 1.x,
scanners et import toujours joignables sans session, reprise d'une base kisk 1.4."""
import gzip
import json
import os
import re
import sqlite3
import time
import urllib.parse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

os.environ["KISK_CLE_PASSERELLE"] = "cle-test"
os.environ["KISK_DEPOT_MAJ"] = ""
os.environ["KISK_LANGUE"] = "fr"
os.environ["KISK_TOKEN"] = "t0k"
XRW = {"X-Requested-With": "kisk"}
MDP = "un-long-mot-de-passe"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    d = tmp_path_factory.mktemp("acces")
    os.environ["KISK_DATA"] = str(d)
    import importlib

    from app import main
    importlib.reload(main)
    from fastapi.testclient import TestClient
    with TestClient(main.app, base_url="https://kisk.test") as c:
        yield c, main, d


@pytest.fixture(autouse=True)
def compteur_echecs(env):
    """Chaque test repart sans échec compté (5 échecs / 5 min / adresse = 429, vérifié par test_trop_essais)."""
    env[1].socle.acces._frein._essais.clear()


def totp(secret, decalage=0):
    from ksocle.admin.acces import totp_a
    return totp_a(secret, int(time.time()) + decalage)


def test_premier_demarrage(env):
    c, main, d = env
    assert c.get("/api/v1/disks").status_code == 401
    assert c.get("/").status_code == 200                                      # l'interface reste publique
    st = c.get("/api/v1/setup/status").json()
    assert st["needs_enrollment"] is True and st["admin_user"] == "kisk-admin" and st["totp_default"] is True
    assert st["steps"] == ["code", "account", "totp", "access", "backup", "done"] and st["restore"] is True
    f = d / "secrets" / "enroll-code"
    code = f.read_text()
    assert re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){3}", code) and oct(f.stat().st_mode)[-3:] == "600"
    r = c.post("/api/v1/setup/start", json={"code": "0000-0000-0000-0000"}, headers=XRW)
    assert r.status_code == 401 and r.json()["key"] == "enrol.code_faux"
    assert c.post("/api/v1/setup/start", json={"code": code}).status_code == 403    # sans X-Requested-With
    s = c.post("/api/v1/setup/start", json={"code": code.lower().replace("-", "")}, headers=XRW).json()["session"]
    r = c.post("/api/v1/setup/account", json={"session": s, "username": "kisk.admin", "password": MDP,
                                              "confirmation": MDP, "totp": True}, headers=XRW)
    assert r.status_code == 422 and r.json()["key"] == "compte.identifiant"            # le point n'est plus admis
    r = c.post("/api/v1/setup/account", json={"session": s, "username": "kisk-admin", "password": "court",
                                              "totp": True}, headers=XRW)
    assert r.json()["key"] == "compte.mdp_court"
    r = c.post("/api/v1/setup/account", json={"session": s, "username": "kisk-admin", "password": MDP,
                                              "confirmation": MDP + "x", "totp": True}, headers=XRW)
    assert r.json()["key"] == "compte.mdp_differents"
    r = c.post("/api/v1/setup/account", json={"session": s, "username": "kisk-admin", "password": MDP,
                                              "confirmation": MDP, "totp": True}, headers=XRW).json()
    assert r["qr_svg"].startswith("<svg") and r["otpauth"].startswith("otpauth://totp/kisk%20%28")
    assert "issuer=kisk" in r["otpauth"] and len(r["totp_secret"]) == 32
    assert not f.exists()                                                  # code effacé à la création du compte
    assert c.post("/api/v1/setup/finish", json={"session": s}, headers=XRW).json()["key"] == "auth.totp_requis"
    assert c.post("/api/v1/setup/totp", json={"session": s, "code": "000000"}, headers=XRW).status_code == 401
    assert c.post("/api/v1/setup/totp", json={"session": s, "code": totp(r["totp_secret"])}, headers=XRW).json()["ok"]
    a = c.put("/api/v1/setup/access", json={"session": s, "ad": {"serveurs": ["ldaps://dc01.exemple.lan:636"]}},
              headers=XRW)
    assert a.status_code == 200 and a.json()["access"]["ad"]["serveurs"] == ["ldaps://dc01.exemple.lan:636"]
    fin = c.post("/api/v1/setup/finish", json={"session": s}, headers=XRW)
    assert fin.status_code == 200 and fin.json()["role"] == "admin" and "kisk_session=" in fin.headers["set-cookie"]
    me = c.get("/api/v1/me").json()
    assert me["utilisateur"] == "kisk-admin" and me["methode"] == "local" and me["totp"] is True
    assert c.get("/api/v1/setup/status").json()["needs_enrollment"] is False
    assert c.post("/api/v1/setup/start", json={"code": code}, headers=XRW).json()["key"] == "enrol.deja_fait"
    d.joinpath("totp").write_text(r["totp_secret"])
    actions = [e["action"] for e in c.get("/api/v1/audit").json()["entrees"]]
    assert {"account.create", "account.totp_enable", "access.ad", "auth.login"} <= set(actions)


def test_connexion_deux_temps(env):
    c, main, d = env
    sec = d.joinpath("totp").read_text()
    c.post("/api/v1/auth/logout", headers=XRW)
    c.cookies.clear()
    assert c.get("/api/v1/disks").status_code == 401
    r = c.post("/api/v1/auth/login", json={"username": "kisk-admin", "password": "mauvais-mot-de-passe"}, headers=XRW)
    assert r.status_code == 401 and r.json()["key"] == "auth.refus"
    assert r.json()["detail"] == "Identifiant, mot de passe ou code refusé."
    en = c.post("/api/v1/auth/login", json={"username": "x", "password": "y"}, headers={**XRW, "X-Langue": "en"})
    assert en.json()["detail"] == "Invalid user name, password or code."
    r = c.post("/api/v1/auth/login", json={"username": "kisk-admin", "password": MDP}, headers=XRW).json()
    assert r["etape"] == "totp" and r["ticket"]
    assert c.post("/api/v1/auth/totp", json={"ticket": r["ticket"], "code": "000000"}, headers=XRW).json()["key"] == "auth.totp_faux"
    r2 = c.post("/api/v1/auth/totp", json={"ticket": r["ticket"], "code": totp(sec, 30)}, headers=XRW)
    assert r2.status_code == 200, r2.text
    assert "httponly" in r2.headers["set-cookie"].lower() and "samesite=strict" in r2.headers["set-cookie"].lower()
    assert c.get("/api/v1/disks").status_code == 200


def test_trop_essais(env):
    c, main, d = env
    from fastapi.testclient import TestClient
    t = TestClient(main.app, base_url="https://kisk.test")
    for _ in range(5):
        t.post("/api/v1/auth/login", json={"username": "kisk-admin", "password": "faux"}, headers=XRW)
    r = t.post("/api/v1/auth/login", json={"username": "kisk-admin", "password": MDP}, headers=XRW)
    assert r.status_code == 429 and r.json()["key"] == "auth.trop_essais"
    assert sum(e["action"] == "auth.refus" for e in c.get("/api/v1/audit", params={"filtre": "echec"}).json()["entrees"]) >= 5


def test_mon_compte_totp_facultatif(env):
    c, main, d = env
    sec = d.joinpath("totp").read_text()
    # compte opérateur sans TOTP : connexion par mot de passe seul
    r = c.post("/api/v1/access/local", json={"username": "ops-1", "password": MDP, "reauth_password": MDP, "confirmation": MDP,
                                             "role": "operator", "totp": False}, headers=XRW)
    assert r.status_code == 200, r.text
    from fastapi.testclient import TestClient
    t = TestClient(main.app, base_url="https://kisk.test")
    r = t.post("/api/v1/auth/login", json={"username": "ops-1", "password": MDP}, headers=XRW).json()
    assert r["role"] == "operator" and t.get("/api/v1/me").json()["totp"] is False
    assert t.get("/api/v1/disks").status_code == 200
    assert t.post("/api/v1/updates/check", headers=XRW).status_code == 200          # opérateur
    assert t.put("/api/v1/settings", json={"alerte_scan_jours": 5}, headers=XRW).status_code == 403
    assert t.get("/api/v1/access").status_code == 403
    # activation depuis Mon compte, puis désactivation par un code valide
    assert t.post("/api/v1/me/totp/start", json={}, headers=XRW).status_code == 401      # une session ouverte ne suffit pas
    b = t.post("/api/v1/me/totp/start", json={"password": MDP}, headers=XRW).json()
    assert b["qr_svg"].startswith("<svg")
    assert t.post("/api/v1/me/totp/enable", json={"code": totp(b["totp_secret"]), "password": MDP},
                  headers=XRW).json()["key"] == "totp.active"
    assert t.get("/api/v1/me").json()["totp"] is True
    r = t.post("/api/v1/me/totp/disable", json={"code": "000000", "password": MDP}, headers=XRW)
    assert r.status_code == 401
    assert t.post("/api/v1/me/totp/disable", json={"code": totp(b["totp_secret"], 30), "password": MDP},
                  headers=XRW).status_code == 200
    # changement de mot de passe
    assert t.post("/api/v1/me/password", json={"current": "faux", "password": MDP + "2", "confirmation": MDP + "2"},
                  headers=XRW).json()["key"] == "compte.mdp_actuel"
    assert t.post("/api/v1/me/password", json={"current": MDP, "password": MDP + "2", "confirmation": MDP + "2"},
                  headers=XRW).json()["key"] == "compte.mdp_change"
    # compte créé avec TOTP par l'admin : QR code à la première connexion
    c.post("/api/v1/access/local", json={"username": "lect-1", "password": MDP, "reauth_password": MDP, "role": "reader", "totp": True},
           headers=XRW)
    t2 = TestClient(main.app, base_url="https://kisk.test")
    r = t2.post("/api/v1/auth/login", json={"username": "lect-1", "password": MDP}, headers=XRW).json()
    assert r["etape"] == "totp_enrolement" and r["qr_svg"].startswith("<svg")
    assert t2.get("/api/v1/me").status_code == 401
    r = t2.post("/api/v1/auth/totp", json={"ticket": r["ticket"], "code": totp(r["totp_secret"])}, headers=XRW).json()
    assert r["role"] == "reader"
    assert t2.post("/api/v1/updates/check", headers=XRW).status_code == 403
    # dernier administrateur : ni rétrogradé ni supprimé ; suppression = ré-authentification
    assert c.patch("/api/v1/access/local/kisk-admin", json={"role": "reader"}, headers=XRW).json()["key"] == \
        "compte.dernier_admin"
    assert c.request("DELETE", "/api/v1/access/local/lect-1", json={}, headers=XRW).json()["key"] == "auth.reauth"
    r = c.request("DELETE", "/api/v1/access/local/lect-1", json={"confirmation": MDP}, headers=XRW)
    assert r.status_code == 200 and "lect-1" not in [x["utilisateur"] for x in r.json()]
    del sec


def test_jetons(env):
    c, main, d = env
    j = c.post("/api/v1/access/tokens", json={"name": "supervision", "role": "reader", "days": 30}, headers=XRW).json()
    assert j["valeur"].startswith("kisk_") and j["valeur"] not in c.get("/api/v1/access/tokens").text
    from fastapi.testclient import TestClient
    t = TestClient(main.app, base_url="https://kisk.test")
    h = {"Authorization": "Bearer " + j["valeur"]}
    assert t.get("/api/v1/disks", headers=h).status_code == 200
    assert t.get("/api/v1/me", headers=h).json()["methode"] == "jeton"
    assert t.put("/api/v1/settings", json={"alerte_scan_jours": 5}, headers=h).status_code == 403   # pas de CSRF, rôle
    assert t.get("/api/v1/disks", headers={"Authorization": "Bearer kisk_faux"}).status_code == 401
    assert c.delete(f"/api/v1/access/tokens/{j['id']}", headers=XRW).status_code == 200
    assert t.get("/api/v1/disks", headers=h).status_code == 401
    assert c.post("/api/v1/access/tokens", json={"name": "x", "reauth_password": MDP, "role": "admin", "days": 0}, headers=XRW).json()["expire"] is None


def test_cookie_falsifie(env):
    c, main, d = env
    from fastapi.testclient import TestClient
    t = TestClient(main.app, base_url="https://kisk.test")
    t.cookies.set("kisk_session", "eyJ1IjoiYWRtaW4iLCJzIjoibG9jYWwifQ.00")
    assert t.get("/api/v1/disks").status_code == 401


def test_validation_config(env):
    c, main, d = env
    r = c.put("/api/v1/access/oidc", json={"actif": True, "reauth_password": MDP, "emetteur": "pas-une-url"}, headers=XRW)
    assert r.status_code == 422 and r.json()["key"] == "champ.url"
    assert c.put("/api/v1/access/ad", json={"reauth_password": MDP, "serveurs": ["http://x"]}, headers=XRW).status_code == 422
    r = c.put("/api/v1/access/ad", json={"reauth_password": MDP, "serveurs": ["ldaps://dc01.exemple.lan:636"], "base_dn": "DC=exemple,DC=lan",
                                         "compte_liaison": "svc@exemple.lan", "mot_de_passe": "secret-liaison",
                                         "groupes_admin": ["gg-admins"], "groupes_operateur": ["gg-ops"],
                                         "groupes_lecture": ["gg-lecteurs"]}, headers=XRW)
    assert r.status_code == 200 and r.json()["ad"]["mot_de_passe_defini"] is True
    assert "secret-liaison" not in r.text
    assert "secret-liaison" not in c.get("/api/v1/audit").text


@pytest.fixture()
def idp(env, monkeypatch):
    """Keycloak simulé (transport httpx du socle, ksocle 0.5.0) : découverte, JWKS, jeton signé RS256 par une clé de
    test ; le code d'autorisation porte le nonce de la demande (vérifié par le socle)."""
    c, main, d = env
    cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    em = "https://idp.test/realms/r"
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cle.public_key()))
    jwk.update(kid="k1", use="sig", alg="RS256")
    meta = {"issuer": em, "authorization_endpoint": em + "/auth", "token_endpoint": em + "/token",
            "jwks_uri": em + "/certs", "end_session_endpoint": em + "/logout",
            "id_token_signing_alg_values_supported": ["RS256"], "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"]}
    groupes = {"v": ["/dl-kisk-fc"], "codes": {}}

    def fournisseur(req: httpx.Request):
        url = str(req.url).split("?")[0]
        if url == em + "/.well-known/openid-configuration":
            return httpx.Response(200, json=meta)
        if url == em + "/certs":
            return httpx.Response(200, json={"keys": [jwk]})
        if url == em + "/token":
            corps = urllib.parse.parse_qs(req.content.decode())
            assert corps["client_secret"] == ["s3cret"] and corps["code_verifier"][0]
            q = groupes["codes"].pop(corps["code"][0], None)
            if not q:
                return httpx.Response(400, json={"error": "invalid_grant"})
            idt = jwt.encode({"iss": em, "aud": "kisk", "sub": "u1", "preferred_username": "alice", "nonce": q["nonce"],
                              "groups": groupes["v"], "exp": time.time() + 60, "iat": time.time()}, cle, "RS256",
                             headers={"kid": "k1"})
            return httpx.Response(200, json={"id_token": idt})
        return httpx.Response(404)

    def autoriser(location):
        """L'utilisateur se connecte chez le fournisseur : -> (paramètres de la demande, code)."""
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(location).query).items()}
        code = "code-" + q["state"][:8]
        groupes["codes"][code] = q
        return q, code

    groupes["autoriser"] = autoriser
    monkeypatch.setattr(main.socle.acces, "transport_oidc", httpx.MockTransport(fournisseur))
    r = c.put("/api/v1/access/oidc", json={"actif": True, "reauth_password": MDP, "emetteur": em, "client_id": "kisk", "secret": "s3cret",
                                           "url_publique": "https://kisk.test",
                                           "groupes_admin": ["dl-kisk-fc"], "groupes_operateur": ["dl-kisk-rw"],
                                           "groupes_lecture": ["dl-kisk-ro"]}, headers=XRW)
    assert r.status_code == 200, r.text
    return groupes


def _oidc(main, idp):
    from fastapi.testclient import TestClient
    t = TestClient(main.app, base_url="https://kisk.test", follow_redirects=False)
    q, code = idp["autoriser"](t.get("/auth/oidc").headers["location"])
    return t, t.get("/auth/callback", params={"code": code, "state": q["state"]})


def test_keycloak(env, idp):
    c, main, d = env
    from fastapi.testclient import TestClient
    t = TestClient(main.app, base_url="https://kisk.test", follow_redirects=False)
    assert t.get("/api/v1/auth/methods").json()["oidc"] is True
    r = t.get("/auth/oidc", params={"suivant": "/#/journaux"})
    q, code = idp["autoriser"](r.headers["location"])
    assert q["redirect_uri"] == "https://kisk.test/auth/callback" and q["code_challenge_method"] == "S256"
    r = t.get("/auth/callback", params={"code": code, "state": q["state"]})
    assert r.status_code == 302 and r.headers["location"] == "/#/journaux"
    assert t.get("/api/v1/me").json()["methode"] == "oidc" and t.get("/api/v1/me").json()["role"] == "admin"
    r = t.get("/auth/callback", params={"code": code, "state": q["state"]})       # état rejoué
    assert r.headers["location"].startswith("/?erreur=")
    idp["v"] = ["/dl-kisk-rw"]
    t2, _ = _oidc(main, idp)
    assert t2.get("/api/v1/me").json()["role"] == "operator"
    idp["v"] = ["/dl-kisk-ro"]
    t3, _ = _oidc(main, idp)
    assert t3.get("/api/v1/me").json()["role"] == "reader" and t3.get("/api/v1/disks").status_code == 200
    assert t3.put("/api/v1/settings", json={"alerte_scan_jours": 5}, headers=XRW).status_code == 403
    assert t3.get("/api/v1/access").status_code == 403
    idp["v"] = ["/autre"]
    t4, r = _oidc(main, idp)
    assert "erreur=" in r.headers["location"] and t4.get("/api/v1/disks").status_code == 401


def test_passerelle_toujours_admin(env):
    c, main, d = env
    from fastapi.testclient import TestClient
    t = TestClient(main.app, headers={"X-Kisk-Cle": "cle-test", "Remote-User": "alice"})
    m = t.get("/api/v1/me").json()
    assert m["utilisateur"] == "alice" and m["role"] == "admin" and m["methode"] == "passerelle"


def test_alias_1x(env):
    """Chemins 1.x servis une version, avec l'en-tête Deprecation."""
    c, main, d = env
    r = c.get("/api/moi")
    assert r.status_code == 200 and r.headers["deprecation"] == "true"
    e = c.get("/api/acces/etat").json()
    assert e["installe"] is True and e["connecte"]["utilisateur"] == "kisk-admin"
    assert c.get("/api/acces/config").json()["locaux"]
    assert c.get("/api/disks").headers["deprecation"] == "true"
    assert c.get("/api/a-propos").json()["nom"] == "kisk"
    # ancien assistant d'ajout (admin connecté) : clé TOTP puis compte
    r = c.post("/api/acces/installation/debut", json={"reauth_password": MDP}, headers=XRW).json()
    f = c.post("/api/acces/installation/fin", json={"reauth_password": MDP, "jeton": r["jeton"], "utilisateur": "ancien-1", "mot_de_passe": MDP,
                                                    "totp": totp(r["totp_secret"])}, headers=XRW)
    assert f.status_code == 200, f.text
    comptes = {x["utilisateur"]: x for x in c.get("/api/v1/access/local").json()}
    assert comptes["ancien-1"]["totp"] is True and comptes["ancien-1"]["role"] == "admin"


def test_role_des_groupes():
    from ksocle.admin.acces import role_des_groupes
    cfg = {"groupes_admin": ["DL-Kisk-FC"], "groupes_operateur": ["dl-kisk-rw"], "groupes_lecture": ["lecteurs"]}
    assert role_des_groupes(["/equipe/dl-kisk-fc"], cfg) == "admin"
    assert role_des_groupes(["dl-kisk-rw", "lecteurs"], cfg) == "operator"
    assert role_des_groupes(["Lecteurs"], cfg) == "reader"
    assert role_des_groupes(["x"], cfg) is None


def rapport(serial="S1"):
    return {"version": 1, "host": "pc", "scanned_at": "2026-12-20T10:00:00+01:00", "duration_s": 1,
            "disk": {"device": "sdb", "vendor": "WD", "model": "P", "serial": serial, "size": 1000, "transport": "usb",
                     "rotational": True, "removable": False},
            "partitions": [{"number": 1, "device": "sdb1", "fstype": "exfat", "fslabel": "X", "fsuuid": "1-2",
                            "size": 1000, "used": 10, "errors": 0, "entries": [["a.txt", 0, 10, 1]]}]}


def test_scanners_et_import_sans_session(env):
    """Téléchargement des scanners et import (jeton KISK_TOKEN) : jamais de session, jamais de CSRF ; audit."""
    c, main, d = env
    from fastapi.testclient import TestClient
    nu = TestClient(main.app, base_url="https://kisk.test")
    for p in ("/api/v1/scanner/kisk-scan.py", "/api/v1/scanner/kisk-scan.ps1", "/api/scanner/kisk-scan.py"):
        assert nu.get(p).status_code == 200, p
    assert nu.get("/api/v1/scanner/autre.sh").status_code == 401           # pas public : non authentifié
    assert nu.get("/api/v1/health").json()["version"] == main.VERSION
    assert nu.post("/api/v1/ingest", json=rapport()).status_code == 403                    # ni jeton ni en-tête CSRF
    assert nu.post("/api/v1/ingest", json=rapport(), headers={"Authorization": "Bearer faux"}).status_code == 401
    r = nu.post("/api/v1/ingest", content=gzip.compress(json.dumps(rapport()).encode()),
                headers={"Authorization": "Bearer t0k"})
    assert r.status_code == 200 and r.json()["code"] == "KD-0001"
    r = nu.post("/api/ingest", json=rapport("S2"), headers={"Authorization": "Bearer t0k"})   # alias 1.x
    assert r.status_code == 200 and r.headers["deprecation"] == "true"
    e = c.get("/api/v1/audit").json()["entrees"]
    assert e[0]["action"] == "disk.ingest" and e[0]["acteur"] == "scanner" and e[0]["objet"] == "KD-0002"


def test_roles_sur_les_disques(env):
    c, main, d = env
    from fastapi.testclient import TestClient
    did = c.get("/api/v1/disks").json()[0]["id"]
    for u, role in (("op-disques", "operator"), ("lect-disques", "reader")):
        assert c.post("/api/v1/access/local", json={"username": u, "password": MDP, "reauth_password": MDP, "role": role, "totp": False},
                      headers=XRW).status_code == 200
    op = TestClient(main.app, base_url="https://kisk.test")
    op.post("/api/v1/auth/login", json={"username": "op-disques", "password": MDP}, headers=XRW)
    r = op.patch(f"/api/v1/disks/{did}", json={"name": "Archives"}, headers=XRW)
    assert r.status_code == 200 and r.json()["name"] == "Archives"
    assert op.delete(f"/api/v1/disks/{did}", headers=XRW).status_code == 403        # suppression : admin
    assert op.get("/api/v1/settings").status_code == 200
    assert op.put("/api/v1/settings", json={"alerte_scan_jours": 3}, headers=XRW).status_code == 403
    lect = TestClient(main.app, base_url="https://kisk.test")
    lect.post("/api/v1/auth/login", json={"username": "lect-disques", "password": MDP}, headers=XRW)
    assert lect.get(f"/api/v1/disks/{did}/tree").status_code == 200
    assert lect.patch(f"/api/v1/disks/{did}", json={"name": "X"}, headers=XRW).status_code == 403
    assert lect.patch(f"/api/disks/{did}", json={"name": "X"}, headers=XRW).status_code == 403   # alias 1.x
    e = c.get("/api/v1/audit", params={"filtre": "changements"}).json()["entrees"]
    assert any(x["action"] == "disk.update" and x["acteur"] == "op-disques" for x in e)


def test_reprise_kisk_14(tmp_path, monkeypatch):
    """Base kisk 1.4 (comptes_locaux à TOTP obligatoire, réglages acces_oidc / acces_ad dans kisk.sqlite) : reprise
    une seule fois dans socle.sqlite au démarrage, disques intacts, ancien code d'installation effacé."""
    con = sqlite3.connect(tmp_path / "kisk.sqlite")
    con.executescript("CREATE TABLE reglages (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);"
                      "CREATE TABLE comptes_locaux (utilisateur TEXT PRIMARY KEY, hash TEXT NOT NULL, totp TEXT NOT NULL,"
                      " cree REAL NOT NULL, derniere REAL);")
    from ksocle.admin.acces import hacher
    con.execute("INSERT INTO comptes_locaux VALUES ('ancien.admin', ?, 'JBSWY3DPEHPK3PXP', 1, NULL)", (hacher(MDP),))
    con.execute("INSERT INTO reglages VALUES ('acces_ad', ?)", (json.dumps({"actif": False, "serveurs": ["ldaps://dc.exemple.lan:636"],
                                                                         "groupes_lecture": ["g"]}),))
    con.commit()
    con.close()
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "code-installation").write_text("ABCDEFGHJK")
    monkeypatch.setenv("KISK_DATA", str(tmp_path))
    import importlib

    from app import main
    importlib.reload(main)
    assert main.MIGRATION == ["1 compte(s) local(aux)", "réglages ad"]
    from fastapi.testclient import TestClient
    with TestClient(main.app, base_url="https://kisk.test") as t:
        assert t.get("/api/v1/setup/status").json()["needs_enrollment"] is False
        r = t.post("/api/v1/auth/login", json={"username": "ancien.admin", "password": MDP}, headers=XRW).json()
        assert r["etape"] == "totp"                                         # TOTP 1.x conservé
        r = t.post("/api/v1/auth/totp", json={"ticket": r["ticket"], "code": totp("JBSWY3DPEHPK3PXP")}, headers=XRW)
        assert r.status_code == 200 and r.json()["role"] == "admin"
        assert t.get("/api/v1/access").json()["ad"]["serveurs"] == ["ldaps://dc.exemple.lan:636"]
    assert not (tmp_path / "secrets" / "code-installation").exists()
    assert main.migrer_1x(main.socle.stock) == []                           # une seule fois
