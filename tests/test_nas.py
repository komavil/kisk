# SPDX-License-Identifier: AGPL-3.0-or-later
"""NAS et partages : adresses, protocoles face à des réponses hostiles, déclaration, droits, secret, relevés (collecteur
simulé), planification, recherche, scanner. Les vrais serveurs Samba / Ganesha : tests/nas-reel/lancer.sh."""
import importlib.util
import json
import re
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import H, client, rapport  # noqa: F401

from app import db
from app.nas import adresses, collecteur, nfs, smb
from app.nas.erreurs import ErreurNas
from app.nas.service import ServiceNas, lien

RACINE = Path(__file__).resolve().parents[1]
MDP = "S3cret-très-long"


# ---------------------------------------------------------------------------------------------- adresses
@pytest.mark.parametrize("a", [
    "127.0.0.1", "127.8.9.1", "::1", "[::1]", "0.0.0.0", "::", "169.254.169.254", "fe80::1", "224.0.0.1", "ff02::1",
    "255.255.255.255", "240.0.0.1", "::ffff:127.0.0.1", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "2002:7f00:1::",
    "::127.0.0.1", "64:ff9b:1::7f00:1", "fd00:ec2::254", "100.100.100.200", "::ffff:168.63.129.16", "localhost", "x.localhost", "LOCALHOST."])
def test_adresse_interdite(a):
    with pytest.raises(ErreurNas) as e:
        adresses.normaliser(a)
    assert e.value.cle == "nas.adresse_interdite"


@pytest.mark.parametrize("a", [
    "", " ", None, 5, "2130706433", "0x7f000001", "127.1", "0177.0.0.1", "a b", "nas/partage", "\\\\nas\\x", "http://nas",
    "nas:445", "nas@x", "fe80::1%eth0", "nas\n", "-nas", "x" * 254, "nas;id", "na\0s"])
def test_adresse_mal_formee(a):
    if a == "nas\n":
        assert adresses.normaliser(a) == "nas"      # espaces de fin retirés, comme dans tout champ
        return
    with pytest.raises(ErreurNas) as e:
        adresses.normaliser(a)
    assert e.value.cle == "nas.adresse"


def test_adresse_admise():
    assert [adresses.normaliser(x) for x in ("192.0.2.10", "NAS.Example.", "[2001:DB8::5]", "nas_1")] == \
        ["192.0.2.10", "nas.example", "2001:db8::5", "nas_1"]


def test_nom_qui_mene_a_une_adresse_interdite(monkeypatch):
    rep = [(2, 1, 6, "", ("192.0.2.1", 0)), (2, 1, 6, "", ("127.0.0.1", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: rep)
    with pytest.raises(ErreurNas) as e:
        adresses.resoudre("nas.example")
    assert e.value.cle == "nas.adresse_interdite"
    rep[1] = (10, 1, 6, "", ("2001:db8::1", 0, 0, 0))
    assert adresses.resoudre("nas.example") == "192.0.2.1"


# ---------------------------------------------------------------------------------------------- NFS : faux serveur RPC
def xdr(s: bytes) -> bytes:
    return struct.pack(">I", len(s)) + s + b"\0" * (-len(s) % 4)


@pytest.fixture()
def rpc(monkeypatch):
    """Faux portmapper + mountd sur un port local ; `r.reponse(prog, proc)` -> corps ou octets bruts."""
    class Faux:
        exports = [(b"/export/photos", [b"192.0.2.0/24"]), (b"/export/docs", [])]
        brut = None
        entete = 0

        def corps(self, prog, proc):
            if prog == nfs.PORTMAP:
                return struct.pack(">I", self.port)
            return b"".join(b"\0\0\0\1" + xdr(c) + b"".join(b"\0\0\0\1" + xdr(g) for g in gs) + b"\0" * 4
                            for c, gs in self.exports) + b"\0" * 4
    f, s = Faux(), socket.create_server(("127.0.0.1", 0))
    f.port = s.getsockname()[1]

    def servir():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            with c:
                try:
                    m = c.recv(65536)
                    xid, _, _, prog, _, proc = struct.unpack_from(">IIIIII", m, 4)
                    if f.brut is not None and prog == nfs.MOUNT:
                        c.sendall(f.brut)
                        continue
                    r = struct.pack(">IIIIII", xid, 1, 0, 0, 0, f.entete) + f.corps(prog, proc)
                    c.sendall(struct.pack(">I", 0x80000000 | len(r)) + r)
                except (OSError, struct.error):
                    pass
    threading.Thread(target=servir, daemon=True).start()
    monkeypatch.setenv("KISK_NAS_ADRESSES_LOCALES", "1")
    monkeypatch.setenv("KISK_NAS_PORTMAP", str(f.port))
    yield f
    s.close()


def exports(f):
    p = nfs.port_de("127.0.0.1", nfs.MOUNT, 3, 3)
    assert p == f.port
    return nfs.lire_exports(nfs.appel_rpc("127.0.0.1", p, nfs.MOUNT, 3, 5, b"", 3))


def test_nfs_exports(rpc):
    assert exports(rpc) == [{"nom": "/export/photos", "special": False, "commentaire": "192.0.2.0/24"},
                            {"nom": "/export/docs", "special": False, "commentaire": ""}]
    # chemins hostiles ignorés
    rpc.exports = [(b"/ok", []), (b"/../etc", []), (b"relatif", []), (b"/a\x1b[31m", []), ("/a\u202eb".encode(), []), (b"/ok/", [])]
    assert [e["nom"] for e in exports(rpc)] == ["/ok"]


@pytest.mark.parametrize("brut,cle", [
    (b"\xff\xff\xff\xff" + b"x" * 100, "nas.reponse"),               # 2 Gio annoncés
    (b"\x80\0\0\x10" + b"x" * 16, "nas.reponse"),                    # autre identifiant
    (b"\x80\0\0\0", "nas.reponse"), (b"\0\0\0\0" * 50, "nas.reponse"), (b"", "nas.reponse"), (b"\x80\0", "nas.reponse")])
def test_nfs_reponse_hostile(rpc, brut, cle):
    rpc.brut = brut
    with pytest.raises(ErreurNas) as e:
        exports(rpc)
    assert e.value.cle == cle


def test_nfs_listes_hostiles():
    for b in (b"\0\0\0\1", b"\0\0\0\1" + struct.pack(">I", 5000) + b"a" * 5000, b"\0\0\0\1" + struct.pack(">I", 900) + b"a"):
        with pytest.raises(ErreurNas):
            nfs.lire_exports(b)
    trop = b"".join(b"\0\0\0\1" + xdr(b"/%d" % i) + b"\0" * 4 for i in range(nfs.EXPORTS_MAX + 1))
    with pytest.raises(ErreurNas):
        nfs.lire_exports(trop + b"\0" * 4)


def test_nfs_service_absent(rpc):
    rpc.entete = 1                                                    # PROG_UNAVAIL
    with pytest.raises(ErreurNas) as e:
        exports(rpc)
    assert e.value.cle == "nas.nfs_service"


# ---------------------------------------------------------------------------------------------- SMB : srvsvc
def ndr(partages, code=0, n=None):
    def ch(t):
        s = (t + "\0").encode("utf-16-le")
        b = struct.pack("<III", len(s) // 2, 0, len(s) // 2) + s
        return b + b"\0" * (-len(b) % 4)
    n = len(partages) if n is None else n
    return struct.pack("<IIIIII", 1, 1, 0x20000, n, 0x20004, n) + \
        b"".join(struct.pack("<III", 1, t, 2) for _, t, _ in partages) + \
        b"".join(ch(a) + ch(c) for a, _, c in partages) + struct.pack("<III", n, 0, code)


def test_smb_share_enum():
    r = smb.lire_share_enum(ndr([("photos", 0, "Photos\x1b[2J"), ("C$", 0x80000000, ""), ("IPC$", 0x80000003, ""),
                                 ("hp", 1, "imprimante"), ("a\\..\\b", 0, ""), ("mal\u202e", 0, "")]))
    assert [(x["nom"], x["special"]) for x in r] == [("photos", False), ("C$", True)]
    assert "\x1b" not in r[0]["commentaire"]


@pytest.mark.parametrize("b", [ndr([], n=1 << 30), ndr([("a", 0, "")])[:40], b"", ndr([("a", 0, "")], n=3), b"\0" * 60])
def test_smb_share_enum_hostile(b):
    with pytest.raises((ErreurNas, struct.error)):
        smb.lire_share_enum(b)


def test_smb_noms_hostiles():
    assert smb.nom_sur("été 2024.jpg")
    assert not any(smb.nom_sur(x) for x in ("", ".", "..", "a\\b", "a/b", "a\0b"))


# ---------------------------------------------------------------------------------------------- parcours
def parcourir(monkeypatch, arbre, **d):
    sortie = []
    monkeypatch.setattr(collecteur, "emettre", sortie.append)
    p = collecteur.Parcours({"exclusions": [], "profondeur": 32, "max_entrees": 1000, "duree_s": 60} | d)

    def lire(c):
        x = arbre.get(c or "", [])
        if isinstance(x, Exception):
            raise x
        yield from x
    p.courir(lire)
    return p, sortie


def D(n, desc=True):
    return (n, n, "d", 0, 1, desc)


def F(n):
    return (n, n, "f", 5, 1, False)


def test_parcours_exclusions_limites(monkeypatch):
    a = {"": [D("a"), F("x.txt"), D("@Recycle"), D("lien", False), ("s", "s", "?", 0, 0, False)],
         "a": [D("b"), F("y.TMP")], "a/b": [F("z")], "@Recycle": [F("non")], "lien": [F("non")]}
    p, s = parcourir(monkeypatch, a, exclusions=["@recycle", "*.tmp"])
    assert {x[1] for x in s} == {"a", "x.txt", "lien", "a/b", "a/b/z"} and p.exclus == 2 and p.ignores == 2
    p, s = parcourir(monkeypatch, a, exclusions=["a/b"])
    assert "a/b" not in {x[1] for x in s} and p.exclus == 1
    p, s = parcourir(monkeypatch, a, profondeur=1)
    assert "a/b" not in {x[1] for x in s} and p.limites == {"profondeur"}
    p, s = parcourir(monkeypatch, a, max_entrees=2)
    assert len(s) == 2 and p.limites == {"nombre"}
    p, s = parcourir(monkeypatch, a, duree_s=-1)
    assert s == [] and p.limites == {"duree"}


def test_parcours_erreurs(monkeypatch):
    a = {"": [D("a"), F("x")], "a": ErreurNas("nas.refuse")}
    p, s = parcourir(monkeypatch, a)
    assert p.erreurs == 1 and len(s) == 2                             # dossier refusé : compté, on continue
    for e in (ErreurNas("nas.coupure", True), ErreurNas("nas.reponse")):
        with pytest.raises(ErreurNas):                                # connexion perdue : tout s'arrête
            parcourir(monkeypatch, a | {"a": e})
    with pytest.raises(ErreurNas):
        parcourir(monkeypatch, {"": ErreurNas("nas.refuse")})         # racine illisible
    # boucle de dossiers sans fin : arrêtée par la longueur du chemin et la profondeur
    class Infini(dict):
        def get(self, c, _=None):
            return [D("x" * 200)]
    p, _ = parcourir(monkeypatch, Infini(), profondeur=64)
    assert p.dossiers <= 64


def test_collecteur_reel_injoignable():
    """Vrai sous-processus : environnement sans secret, port fermé -> erreur traduite, aucune trace."""
    s = socket.socket()                                  # port réservé sans écoute : refusé, et personne ne le reprend
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    p = ServiceNas._lancer({"op": "lister", "nas": {"ip": "127.0.0.1", "adresse": "x", "smb": True, "smb_port": port}})
    try:
        lignes = [json.loads(x) for x in p.stdout.read().splitlines()]
    finally:
        p.wait(20)
        s.close()
    assert lignes[0]["cle"] == "nas.injoignable" and lignes[0]["params"]["port"] == str(port) and lignes[-1] == {"t": "fin"}


@pytest.mark.parametrize("op", ["lister", "relever"])
def test_collecteur_nas_muet(op):
    """Un NAS qui accepte la connexion puis se tait ne bloque pas le collecteur."""
    s = socket.create_server(("127.0.0.1", 0))
    code = ("import sys; from app.nas import collecteur as c, smb; c.SILENCE=4\n"
            "c.Garde.vie.__defaults__=(4,)\n"
            "import threading; smb.SessionSmb.ouvrir=lambda *a: threading.Event().wait()\n"
            "c.main()")
    d = {"op": op, "nas": {"ip": "127.0.0.1", "adresse": "x", "smb": True, "nfs": True}, "proto": "smb", "partage": "p",
         "profondeur": 3, "max_entrees": 10, "duree_s": 60}
    t0 = time.time()
    r = subprocess.run([sys.executable, "-c", code], input=json.dumps(d).encode(), capture_output=True, timeout=30,
                       env={"PYTHONPATH": str(RACINE / "backend")}, check=True)
    s.close()
    m = [json.loads(x) for x in r.stdout.splitlines()]
    assert time.time() - t0 < 10
    if op == "relever":
        assert m == [{"t": "erreur", "cle": "nas.coupure", "params": {}, "passagere": True}]
    else:
        assert [(x.get("proto"), x.get("cle")) for x in m] == [("smb", "nas.coupure"), ("nfs", "nas.coupure"), (None, None)]


def test_collecteur_environnement_reduit(monkeypatch):
    vu = {}

    def faux(*a, **k):
        vu.update(k["env"], args=a[0])
        raise OSError
    monkeypatch.setenv("KISK_TOKEN", "jeton")
    monkeypatch.setenv("KISK_CLE_PASSERELLE", "cle")
    monkeypatch.setattr(subprocess, "Popen", faux)
    with pytest.raises(OSError):
        ServiceNas._lancer({"nas": {"mot_de_passe": MDP}})
    assert not {"KISK_TOKEN", "KISK_CLE_PASSERELLE"} & set(vu) and MDP not in str(vu)


# ---------------------------------------------------------------------------------------------- API (collecteur simulé)
@pytest.fixture()
def faux(client, monkeypatch):  # noqa: F811
    """Collecteur simulé : `faux.lignes` (ou `faux.code`, du Python) ; la file tourne à la main (un_releve)."""
    svc = client.main.nas
    svc.arreter()
    svc._arret.clear()

    class Faux:
        lignes: list = []
        code = None
        demandes: list = []

        def __init__(self):
            self.svc, self.c = svc, client

        def nas(self, **k):
            r = client.post("/api/v1/nas", json={"nom": "NAS", "adresse": "nas.example", "smb": True, "nfs": True} | k)
            assert r.status_code == 200, r.text
            return r.json()

        def lister(self, did):
            r = client.post(f"/api/v1/inventory/{did}/list")
            assert r.status_code == 200, r.text
            return r.json()

        def relever(self, did, **k):
            r = client.post(f"/api/v1/inventory/{did}/scan", json=k)
            assert r.status_code == 200, r.text
            while svc.un_releve():
                pass
            return client.get(f"/api/v1/nas/{did}").json()
    f = Faux()
    f.demandes = []

    def lancer(demande):
        f.demandes.append(demande)
        code = f.code or "import sys; sys.stdout.write(sys.argv[1])"
        return subprocess.Popen([sys.executable, "-c", code, "".join(
            (x if isinstance(x, str) else json.dumps(x)) + "\n" for x in f.lignes)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE)
    monkeypatch.setattr(svc, "_lancer", lancer)
    monkeypatch.setattr("app.nas.service.resoudre", lambda a: "192.0.2.10")
    return f


GUID = "11111111-2222-3333-4444-555555555555"


def partage(nom, proto="smb", **k):
    return {"t": "partage", "proto": proto, "nom": nom, "commentaire": "c", "special": False, "acces": "ok",
            "total": 1000, "libre": 400} | k


LISTE = [{"t": "identite", "identite": GUID, "protection": "chiffree"}, partage("photos"),
         partage("prive", acces="refuse", cle="nas.refuse", params={"objet": "prive"}, total=0), {"t": "proto", "proto": "smb", "ok": True},
         partage("/export/docs", "nfs", version=3), {"t": "proto", "proto": "nfs", "ok": True, "version": 3}, {"t": "fin"}]
CONTENU = [["d", "2024", 1700000000], ["f", "2024/été.jpg", 100, 1700000000], ["d", "2024/sous", None],
           ["f", "2024/sous/film.mkv", 900, None], ["f", "lisez.txt", 1, 1],
           {"t": "fin", "total": 5000, "libre": 1000, "fichiers": 3, "dossiers": 2, "erreurs": 1, "ignores": 0,
            "exclus": 0, "limites": []}]


def prepare(faux, **k):
    v = faux.nas(**k)
    faux.lignes = LISTE
    v = faux.lister(v["id"])
    return v, {p["nom"]: p["id"] for p in v["partages"]}


def fichiers(did):
    with db.ro() as con:
        return [r[0] for r in con.execute("SELECT path FROM files WHERE disk_id=? ORDER BY path", (did,))]


def test_declarer_secret_et_audit(client, faux, caplog):  # noqa: F811
    v = faux.nas(utilisateur="kisk", mot_de_passe=MDP, emplacement="Baie 1")
    did = v["id"]
    assert v["code"] == "KD-0001" and v["mot_de_passe_defini"] and v["utilisateur"] == "kisk"
    faux.lignes = LISTE
    r = client.patch(f"/api/v1/nas/{did}", json={"notes": "x"})
    faux.lister(did)
    assert faux.demandes[-1]["nas"]["mot_de_passe"] == MDP
    textes = [r.text, client.get("/api/v1/nas").text, client.get(f"/api/v1/disks/{did}").text,
              client.get("/api/v1/audit?limit=100").text, caplog.text]
    assert all(MDP not in t and json.dumps(MDP)[1:-1] not in t for t in textes) and "nas.create" in textes[3]
    base = db.db_path()
    for f in base.parent.rglob("*"):
        if f.is_file():
            assert MDP.encode() not in f.read_bytes(), f
    # supprimer : le secret part avec le NAS
    with db.ro() as con:
        nom = con.execute("SELECT secret FROM nas").fetchone()[0]
    assert faux.svc.socle.acces.lire_secret(nom)
    assert client.delete(f"/api/v1/disks/{did}").status_code == 200
    assert not faux.svc.socle.acces.lire_secret(nom) and client.get(f"/api/v1/nas/{did}").status_code == 404
    with db.ro() as con:
        assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("nas", "partages", "releves")] == [0, 0, 0]


def test_mot_de_passe_jamais_envoye_ailleurs(client, faux):  # noqa: F811
    v = faux.nas(utilisateur="kisk", mot_de_passe=MDP)
    did = v["id"]
    with db.tx() as con:
        con.execute("UPDATE nas SET identite=?, identite_vue=?", (GUID, GUID))
    for c in ({"adresse": "autre.example"}, {"smb_port": 4450}, {"utilisateur": "x"}, {"domaine": "D"}):
        r = client.patch(f"/api/v1/nas/{did}", json=c)
        assert r.status_code == 422 and r.json()["key"] == "nas.mdp_ressaisir", c
    r = client.patch(f"/api/v1/nas/{did}", json={"adresse": "autre.example", "mot_de_passe": "neuf"})
    assert r.status_code == 200 and r.json()["identite"] is None
    r = client.patch(f"/api/v1/nas/{did}", json={"utilisateur": ""}).json()
    assert not r["mot_de_passe_defini"]


@pytest.mark.parametrize("c", [
    {"adresse": "127.0.0.1"}, {"adresse": "a b"}, {"smb": False, "nfs": False}, {"smb_port": 70000}, {"smb_port": True},
    {"utilisateur": "a\nb"}, {"domaine": "a b"}, {"exclusions": ["x"] * 51}, {"exclusions": ["a\nb"]}, {"exclusions": "x"},
    {"profondeur": 65}, {"max_entrees": 10**9}, {"duree_min": 0}, {"nom": "x" * 121}, {"nom": 5}, {"smb": "oui"},
    {"planif": {"actif": True, "heure": "25:00"}}, {"planif": {"actif": True, "jour": 9}}, {"planif": []},
    {"mot_de_passe": "x" * 257, "utilisateur": "u"}])
def test_champs_refuses(client, faux, c):  # noqa: F811
    r = client.post("/api/v1/nas", json={"adresse": "nas.example", "smb": True} | c)
    assert r.status_code == 422 and r.json()["key"].startswith("nas."), r.text
    with db.ro() as con:
        assert con.execute("SELECT COUNT(*) FROM disks").fetchone()[0] == 0


def test_messages_traduits(client, faux):  # noqa: F811
    j = {"adresse": "127.0.0.1"}
    en = client.post("/api/v1/nas", json=j, headers={"Accept-Language": "en"}).json()
    fr = client.post("/api/v1/nas", json=j, headers={"Accept-Language": "fr"}).json()
    assert en["detail"].startswith("Address refused") and fr["detail"].startswith("Adresse refusée")
    from app.nas.messages import MESSAGES
    for cle, (f, e) in MESSAGES.items():
        assert f and e and sorted(re.findall(r"{\w+}", f)) == sorted(re.findall(r"{\w+}", e)), cle
    src = "".join(p.read_text() for p in (RACINE / "backend/app/nas").glob("*.py"))
    assert set(re.findall(r'"(nas\.[a-z0-9_]+)"', src)) - set(MESSAGES) <= {
        "nas.create", "nas.update", "nas.list", "nas.scan", "nas.cancel", "nas.selection", "nas.identity", "nas.inventory"}


def test_droits(client, faux):  # noqa: F811
    r = client.main.socle.role_requis
    assert r("POST", "/api/v1/nas") == r("PATCH", "/api/v1/nas/1") == r("POST", "/api/v1/nas/1/identity") == "admin"
    assert r("DELETE", "/api/v1/disks/1") == "admin"
    assert r("POST", "/api/v1/inventory/1/scan") == r("PUT", "/api/v1/inventory/1/selection") == "operator"
    assert r("GET", "/api/v1/nas") == "reader"
    assert client.main.socle.humain_requis("POST", "/api/v1/nas") and client.main.socle.humain_requis("PATCH", "/api/v1/nas/3")
    assert not client.main.socle.humain_requis("POST", "/api/v1/inventory/1/scan")
    # le compte et les ports ne sont montrés qu'à un administrateur
    did = faux.nas(utilisateur="kisk", mot_de_passe=MDP)["id"]
    with db.ro() as con:
        v = faux.svc.vue(con, faux.svc.ligne(con, did), "fr", False)
    assert not {"utilisateur", "domaine", "smb_port", "mot_de_passe_defini"} & set(v)
    # sans connexion, ou avec le seul jeton d'import : rien
    for h in ({"X-Kisk-Cle": ""}, {"X-Kisk-Cle": ""} | H):
        assert client.get("/api/v1/nas", headers=h).status_code in (401, 403)
        assert client.post("/api/v1/nas", headers=h, json={}).status_code in (401, 403)


def test_liste_identite(client, faux):  # noqa: F811
    did = faux.nas(utilisateur="kisk", mot_de_passe=MDP)["id"]
    faux.lignes = [{"t": "proto", "proto": "smb", "ok": False, "cle": "nas.identite_inconnue", "params": {"identite": GUID}},
                   {"t": "proto", "proto": "nfs", "ok": False, "cle": "nas.injoignable", "params": {"port": 111}}, {"t": "fin"}]
    v = faux.lister(did)
    assert v["identite_a_approuver"] == GUID and v["identite"] is None
    assert v["liste"]["nfs"]["erreur"]["key"] == "nas.injoignable" and "111" in v["liste"]["nfs"]["erreur"]["detail"]
    assert client.post(f"/api/v1/nas/{did}/identity", json={"identite": "x"}).status_code == 409
    assert client.post(f"/api/v1/nas/{did}/identity", json={}).status_code == 409
    v = client.post(f"/api/v1/nas/{did}/identity", json={"identite": GUID}).json()
    assert v["identite"] == GUID and v["identite_a_approuver"] is None
    faux.lignes = LISTE
    faux.lister(did)
    assert faux.demandes[-1]["nas"]["identite"] == GUID


def test_liste_partages_disparus(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    p = {x["nom"]: x for x in v["partages"]}
    assert p["photos"]["libre"] == 400 and p["photos"]["lien"] == r"\\nas.example\photos"
    assert p["prive"]["acces"] == "refuse" and "prive" in p["prive"]["erreur"]["detail"]
    assert p["/export/docs"]["lien"] == "nfs://nas.example/export/docs" and v["protection"] == "chiffree"
    client.put(f"/api/v1/inventory/{v['id']}/selection", json={"partages": [ids["photos"]]})
    # liste SMB suivante sans photos ni prive ; NFS en erreur : ses partages restent
    faux.lignes = [{"t": "proto", "proto": "smb", "ok": True}, {"t": "proto", "proto": "nfs", "ok": False, "cle": "nas.coupure"}, {"t": "fin"}]
    p = {x["nom"]: x for x in faux.lister(v["id"])["partages"]}
    assert set(p) == {"photos", "/export/docs"} and not p["photos"]["present"] and p["/export/docs"]["present"]


@pytest.mark.parametrize("lignes", [[], ["pas du json"], ["[" * 50000], ["x" * 70000], [partage("a\nb"), partage(""), partage(5), 3, None]])
def test_liste_collecteur_defaillant(client, faux, lignes):  # noqa: F811
    did = faux.nas()["id"]
    faux.lignes = lignes
    v = faux.lister(did)
    assert v["partages"] == [] and v["liste"]["smb"]["erreur"]["key"] == "nas.interne"


def test_releve_recherche_et_stats(client, faux):  # noqa: F811
    client.post("/api/v1/ingest", json=rapport(), headers=H)
    v, ids = prepare(faux)
    did = v["id"]
    faux.lignes = CONTENU
    v = faux.relever(did, partages=[ids["photos"], ids["/export/docs"]])
    p = {x["nom"]: x for x in v["partages"]}["photos"]
    assert p["releve"]["etat"] == "ok" and p["fichiers"] == 3 and p["bilan"]["octets"] == 1001 and p["taille"] == 5000
    assert v["fichiers"] == 6
    t = client.get(f"/api/v1/disks/{did}/tree", params={"partition": ids["photos"]}).json()["entries"]
    assert [(e["name"], e["size"], e["child_count"]) for e in t] == [("2024", 1000, 2), ("lisez.txt", 1, None)]
    s = client.get("/api/v1/search", params={"q": "été.jpg"}).json()
    assert s["total"] == 2
    e = {x["share"]["proto"]: x for x in s["items"]}
    assert e["smb"]["link"] == "\\\\nas.example\\photos\\2024\\été.jpg"
    assert e["nfs"]["link"] == "nfs://nas.example/export/docs/2024/%C3%A9t%C3%A9.jpg" and e["nfs"]["kind"] == "nas"
    q = lambda **k: client.get("/api/v1/search", params={"q": "e", **k}).json()  # noqa: E731
    assert {x["disk_id"] for x in q(kind="nas")["items"]} == {did}
    assert did not in {x["disk_id"] for x in q(kind="disque")["items"]}
    assert client.get("/api/v1/search", params={"q": "film", "partition": ids["photos"]}).json()["total"] == 1
    st = client.get("/api/v1/stats").json()
    assert (st["nas"], st["shares"], st["shares_inventoried"]) == (1, 3, 2) and {k["kind"] for k in st["kinds"]} == {"hdd", "nas"}
    r = client.get(f"/api/v1/disks/{did}/qr.svg", params={"partition": ids["photos"]})
    assert r.status_code == 200 and client.get("/api/v1/disks/1/qr.svg", params={"partition": ids["photos"]}).status_code == 404
    assert '"nas.inventory"' in client.get("/api/v1/audit?limit=50").text
    # le relevé suivant remplace tout, y compris l'index plein texte
    faux.lignes = [["f", "neuf.txt", 7, 1], {"t": "fin", "fichiers": 1, "dossiers": 0, "limites": ["nombre"]}]
    v = faux.relever(did, partages=[ids["photos"]])
    p = {x["nom"]: x for x in v["partages"]}["photos"]
    assert p["bilan"]["limites"] == ["nombre"] and client.get("/api/v1/search", params={"q": "été.jpg"}).json()["total"] == 1
    with db.ro() as con:
        assert con.execute("SELECT COUNT(*) FROM files_fts").fetchone()[0] == con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    assert list(faux.svc.dossier.iterdir()) == []


def test_releve_echec_garde_le_precedent(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did, pid = v["id"], ids["photos"]
    faux.lignes = CONTENU
    faux.relever(did, partages=[pid])
    avant = fichiers(did)
    assert len(avant) == 5
    # coupure au milieu : nouvel essai programmé, puis échec après 3 ; l'index précédent reste
    faux.lignes = [["f", "perdu", 1, 1], {"t": "erreur", "cle": "nas.coupure", "params": {}, "passagere": True}]
    v = faux.relever(did, partages=[pid])
    r = next(p for p in v["partages"] if p["id"] == pid)["releve"]
    assert r["etat"] == "attente" and r["essais"] == 1 and r["reprise"] and r["erreur"]["key"] == "nas.coupure"
    for _ in range(3):
        with db.tx() as con:
            con.execute("UPDATE releves SET apres=0")
        assert faux.svc.un_releve()
    r = next(p for p in client.get(f"/api/v1/nas/{did}").json()["partages"] if p["id"] == pid)["releve"]
    assert r["etat"] == "echec" and fichiers(did) == avant
    assert [x["cle"] for x in faux.svc.problemes()] == ["nas_echec"]
    # collecteur tué, ligne invalide, chemin en trop : échec sans rien perdre
    for lignes in ([["f", "x", 1, 1]], [["f"]], [["f", "", 1, 1]], [["f", 5, 1, 1]], [{"t": "erreur", "cle": "inventee"}]):
        faux.lignes = lignes
        faux.relever(did, partages=[pid])
        assert fichiers(did) == avant
    assert list(faux.svc.dossier.iterdir()) == []


def attendre(cond, s=10):
    fin = time.time() + s
    while not cond():
        if time.time() > fin:
            with db.ro() as con:
                pytest.fail(f"trop long ; relevés : {[tuple(r) for r in con.execute('SELECT * FROM releves')]}")
        time.sleep(0.02)


BLOQUE = "import sys,time; print('[\"f\",\"x\",1,1]', flush=True); time.sleep(60)"


def test_releve_annulation_et_modification(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did, pid = v["id"], ids["photos"]
    faux.code = BLOQUE
    for geste in ("annuler", "adresse", "supprimer"):
        client.post(f"/api/v1/inventory/{did}/scan", json={"partages": [pid]})
        t = threading.Thread(target=faux.svc.un_releve)
        t.start()
        attendre(lambda: faux.svc.courant and faux.svc.courant["fichiers"] == 1)
        pr = next(p for p in client.get(f"/api/v1/nas/{did}").json()["partages"] if p["id"] == pid)["releve"]
        assert pr["etat"] == "en_cours" and pr["progression"]["fichiers"] == 1
        if geste == "annuler":
            assert client.post(f"/api/v1/inventory/{did}/cancel").status_code == 200
        elif geste == "adresse":
            client.patch(f"/api/v1/nas/{did}", json={"adresse": "autre.example"})
        else:
            client.delete(f"/api/v1/disks/{did}")
        t.join(10)
        assert not t.is_alive() and faux.svc.courant is None and fichiers(did) == []
        if geste != "supprimer":
            with db.ro() as con:
                e = con.execute("SELECT etat FROM releves ORDER BY id DESC").fetchone()[0]
            assert e == {"annuler": "annule", "adresse": "echec"}[geste]


def test_reprise_apres_arret(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did, pid = v["id"], ids["photos"]
    client.post(f"/api/v1/inventory/{did}/scan", json={"partages": [pid]})
    with db.tx() as con:                                              # arrêt brutal pendant le relevé
        con.execute("UPDATE releves SET etat='en_cours'")
    (faux.svc.dossier / "1.sqlite").write_bytes(b"reste")
    faux.lignes = CONTENU
    faux.svc.demarrer()
    try:
        attendre(lambda: len(fichiers(did)) == 5)
    finally:
        faux.svc.arreter()
    with db.ro() as con:
        assert tuple(con.execute("SELECT etat, essais FROM releves").fetchone()) == ("ok", 1)
    # qui fait tomber kisk à chaque fois n'est pas relancé sans fin
    with db.tx() as con:
        con.execute("UPDATE releves SET etat='en_cours', essais=3")
    faux.svc.demarrer()
    faux.svc.arreter()
    with db.ro() as con:
        assert con.execute("SELECT etat FROM releves").fetchone()[0] == "echec"


def test_arret_pendant_un_releve(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    faux.code = BLOQUE
    client.post(f"/api/v1/inventory/{v['id']}/scan", json={"partages": [ids["photos"]]})
    faux.svc.demarrer()
    attendre(lambda: faux.svc.courant and faux.svc.courant["fichiers"] == 1)
    t0 = time.time()
    faux.svc.arreter()
    assert time.time() - t0 < 5 and not faux.svc._fil.is_alive()
    with db.ro() as con:
        assert con.execute("SELECT etat FROM releves").fetchone()[0] == "en_cours"    # repris au démarrage suivant


def test_arret_du_service_demarre(tmp_path, monkeypatch):
    """L'appli arrête la file qu'elle a démarrée, même si le module a été rechargé entre-temps : sinon l'ancien fil
    survit et prend les relevés de la base suivante (deux files sur la même base, relevés « interrompus »)."""
    import importlib

    monkeypatch.setenv("KISK_DATA", str(tmp_path))
    from app import main
    importlib.reload(main)
    with TestClient(main.app):
        svc = main.nas
        assert svc._fil.is_alive()
        importlib.reload(main)
        assert main.nas is not svc
    assert not svc._fil.is_alive()


def test_demandes_refusees(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did = v["id"]
    p = lambda c: client.post(f"/api/v1/inventory/{did}/scan", json=c)  # noqa: E731
    assert p({}).json()["key"] == "nas.aucun_partage"
    assert p({"partages": [999]}).status_code == 404
    assert p({"partages": []}).status_code == p({"partages": "x"}).status_code == p({"partages": [True]}).status_code == 422
    assert client.post(f"/api/v1/inventory/{did}/scan", content=b"{" * 9).status_code == 400
    assert client.post(f"/api/v1/inventory/{did}/scan", content=b" " * (300 << 10)).status_code == 413
    # deux demandes : une seule ligne en file
    p({"partages": [ids["photos"]]})
    p({"partages": [ids["photos"]]})
    with db.ro() as con:
        assert con.execute("SELECT COUNT(*) FROM releves").fetchone()[0] == 1
    # partage d'un autre NAS
    autre = client.post("/api/v1/nas", json={"adresse": "b.example"}).json()["id"]
    assert client.post(f"/api/v1/inventory/{autre}/scan", json={"partages": [ids["photos"]]}).status_code == 404
    assert client.put(f"/api/v1/inventory/{autre}/selection", json={"partages": [ids["photos"]]}).status_code == 404
    assert client.post("/api/v1/nas", json={"adresse": "b.example"}).status_code == 409


# ---------------------------------------------------------------------------------------------- revue de sécurité
def test_fichiers_creux_statistiques(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    faux.lignes = [["f", f"creux{i}", (1 << 62) - 1, 1] for i in range(4)] + [["d", "d", 1], {"t": "fin", "fichiers": 4}]
    v = faux.relever(v["id"], partages=[ids["photos"]])
    assert v["partages"] and client.get("/api/v1/stats").status_code == 200
    assert client.get(f"/api/v1/disks/{v['id']}").status_code == 200


def test_dossier_pagine(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    faux.lignes = [["f", f"f{i:05d}", 1, 1] for i in range(2500)] + [["d", "z", 1], {"t": "fin"}]
    faux.relever(v["id"], partages=[ids["photos"]])
    u, p = f"/api/v1/disks/{v['id']}/tree", {"partition": ids["photos"]}
    a = client.get(u, params=p).json()
    assert a["total"] == 2501 and len(a["entries"]) == 2000 and a["entries"][0]["name"] == "z"
    b = client.get(u, params=p | {"offset": 2000}).json()["entries"]
    assert len({e["id"] for e in a["entries"] + b}) == 2501
    assert client.get(u, params=p | {"limit": 5001}).status_code == 422


def test_place_et_volume(client, faux, monkeypatch):  # noqa: F811
    import app.nas.service as sv
    v, ids = prepare(faux)
    did, pid = v["id"], ids["photos"]
    faux.lignes = CONTENU
    faux.relever(did, partages=[pid])
    avant = fichiers(did)
    for nom, val, cle in (("OCTETS_MAX", 1000, "nas.volume"), ("PLACE_MIN", 1 << 60, "nas.place")):
        with monkeypatch.context() as m:
            m.setattr(sv, nom, val)
            v = faux.relever(did, partages=[pid])
        r = next(p for p in v["partages"] if p["id"] == pid)["releve"]
        assert r["etat"] == "echec" and r["erreur"]["key"] == cle and fichiers(did) == avant


def test_compte_refuse_un_seul_essai(client, faux):  # noqa: F811
    v = faux.nas(utilisateur="kisk", mot_de_passe=MDP)
    did = v["id"]
    faux.lignes = LISTE
    ids = [p["id"] for p in faux.lister(did)["partages"]]
    client.put(f"/api/v1/inventory/{did}/selection", json={"partages": ids})
    client.patch(f"/api/v1/nas/{did}", json={"planif": {"actif": True, "frequence": "jour", "heure": "03:00"}})
    faux.lignes = [{"t": "erreur", "cle": "nas.smb_auth", "params": {}, "passagere": False}]
    n = len(faux.demandes)
    v = faux.relever(did)
    assert len(faux.demandes) == n + 1 and v["mdp_refuse"]             # 3 partages, une seule tentative
    assert {p["releve"]["etat"] for p in v["partages"]} == {"echec"}
    with db.tx() as con:
        con.execute("UPDATE nas SET planif_dernier='2026-01-01T00:00:00+01:00'")
    assert faux.svc.planifier() == 0
    assert not client.patch(f"/api/v1/nas/{did}", json={"mot_de_passe": "neuf"}).json()["mdp_refuse"]
    assert faux.svc.planifier() == 3


def test_jeton_ne_supprime_pas_un_nas(client, faux):  # noqa: F811
    did = faux.nas()["id"]
    d = client.post("/api/v1/ingest", json=rapport(), headers=H).json()["disk_id"]
    from ksocle.admin.acces import Identite
    jeton = client.main.socle.acces.creer_jeton(Identite("a", "admin", "local"), "t", "admin", 1)["valeur"]
    h = {"X-Kisk-Cle": "", "Authorization": f"Bearer {jeton}"}
    for base in ("/api/v1/disks", "/api/disks"):
        r = client.delete(f"{base}/{did}", headers=h)
        assert r.status_code == 403 and r.json()["key"] == "auth.humain_requis", r.text
    assert client.delete(f"/api/v1/disks/{d}", headers=h).status_code == 200
    assert client.delete(f"/api/v1/disks/{did}").status_code == 200


def test_connexion_changee_pendant_une_lecture(client, faux):  # noqa: F811
    """La lecture commencée avec l'ancienne adresse ne reçoit jamais le nouveau mot de passe."""
    did = faux.nas(utilisateur="kisk", mot_de_passe=MDP)["id"]
    with db.ro() as con:
        r = faux.svc.ligne(con, did)
    client.patch(f"/api/v1/nas/{did}", json={"adresse": "autre.example", "mot_de_passe": "neuf"})
    with pytest.raises(ErreurNas) as e:
        faux.svc._demande(r)
    assert e.value.cle == "nas.mdp_illisible"


def test_secret_illisible(client, faux):  # noqa: F811
    did = faux.nas(utilisateur="kisk", mot_de_passe=MDP)["id"]
    with db.ro() as con:
        nom = con.execute("SELECT secret FROM nas").fetchone()[0]
    faux.svc.socle.acces.ecrire_secret(nom, "abime")
    v = faux.lister(did)
    assert v["liste"]["smb"]["erreur"]["key"] == "nas.mdp_illisible" and faux.demandes == []


def test_partage_disparu_index_sain(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did = v["id"]
    faux.lignes = [["d", "licenciement", 1], {"t": "fin"}]
    faux.relever(did, partages=[ids["prive"]])
    faux.lignes = [{"t": "proto", "proto": "smb", "ok": True}, {"t": "proto", "proto": "nfs", "ok": True}, {"t": "fin"}]
    assert [p["nom"] for p in faux.lister(did)["partages"]] == ["prive"]       # inventorié : gardé
    with db.tx() as con:
        con.execute("UPDATE partages SET releve_le=NULL")
    faux.lister(did)
    client.post("/api/v1/ingest", json=rapport(), headers=H)
    assert client.get("/api/v1/search", params={"q": "licenciement"}).json()["total"] == 0
    with db.tx() as con:
        con.execute("INSERT INTO files_fts(files_fts, rank) VALUES ('integrity-check', 1)")


def test_releve_abandonne_repart(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did, pid = v["id"], ids["photos"]
    client.post(f"/api/v1/inventory/{did}/scan", json={"partages": [pid]})
    with db.tx() as con:
        con.execute("UPDATE releves SET etat='en_cours'")
    assert not faux.svc.un_releve()
    faux.lignes = CONTENU
    faux.relever(did, partages=[pid])
    assert len(fichiers(did)) == 5


def test_import_ne_remplace_pas_un_releve_du_serveur(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    faux.lignes = CONTENU
    faux.relever(v["id"], partages=[ids["photos"]])
    rep = {"version": 1, "host": "pc", "scanned_at": "2099-01-01T00:00:00+01:00", "duration_s": 1e300 * 1e10,
           "nas": {"adresse": "NAS.example", "nom": "faux"}, "partitions": [
               {"proto": "smb", "partage": "PHOTOS", "size": 1, "used": 1, "entries": [["faux.txt", 0, 1, 1]]}]}
    envoyer = lambda r: client.post("/api/v1/ingest", content=json.dumps(r), headers=H)  # noqa: E731
    assert envoyer(rep).status_code == 422 and len(fichiers(v["id"])) == 5
    # partage refusé au serveur : le scanner le complète, sans doublon de casse ni date dans l'avenir
    rep["partitions"][0]["partage"] = "PRIVE"
    assert envoyer(rep).status_code == 200
    p = {x["nom"]: x for x in client.get(f"/api/v1/nas/{v['id']}").json()["partages"]}
    assert set(p) == {"photos", "prive", "/export/docs"} and p["prive"]["releve_le"] < "2099"
    assert client.get("/api/v1/stats").status_code == 200
    rep["partitions"][0]["partage"] = "/"
    assert envoyer(rep).status_code == 422


def test_entrees_mal_formees(client, faux):  # noqa: F811
    did = faux.nas()["id"]
    assert client.get(f"/api/v1/nas/{1 << 70}").status_code == 404
    assert client.post("/api/v1/nas", content=b'{"a":' * 60000).status_code in (400, 413)
    for c in (b'{"adresse":"b.example","nom":"\\ud800"}', b'{"adresse":"b.example","utilisateur":"u","mot_de_passe":"\\ud800"}'):
        assert client.post("/api/v1/nas", content=c).status_code == 422
    # collecteur qui ment sur les paramètres d'un message
    faux.lignes = [{"t": "proto", "proto": "smb", "ok": False, "cle": "nas.dns", "params": {"langue": "x", "hote": ["a"]}}, {"t": "fin"}]
    faux.lister(did)
    assert client.get("/api/v1/nas").status_code == 200


# ---------------------------------------------------------------------------------------------- planification
def test_creneaux():
    from app.ingest import TZ
    j = {"actif": True, "frequence": "jour", "heure": "03:00", "jour": 0}
    s = j | {"frequence": "semaine", "jour": 6}
    t = datetime(2026, 12, 29, 2, 0, tzinfo=TZ)                       # un mardi
    assert ServiceNas._creneau(j, t, False).day == 28 and ServiceNas._creneau(j, t, True).day == 29
    t = t.replace(hour=4)
    assert ServiceNas._creneau(j, t, False).day == 29 and ServiceNas._creneau(j, t, True).day == 30
    assert ServiceNas._creneau(s, t, False).day == 27 and ServiceNas._creneau(s, t, True).strftime("%d/%m") == "03/01"


def test_planification(client, faux):  # noqa: F811
    v, ids = prepare(faux)
    did = v["id"]
    client.put(f"/api/v1/inventory/{did}/selection", json={"partages": [ids["photos"]]})
    v = client.patch(f"/api/v1/nas/{did}", json={"planif": {"actif": True, "frequence": "jour", "heure": "03:00"}}).json()
    assert v["prochain"] and faux.svc.planifier() == 0                # rien au moment où on l'active
    with db.tx() as con:                                              # créneau manqué pendant un arrêt : rattrapé une fois
        con.execute("UPDATE nas SET planif_dernier='2026-01-01T00:00:00+01:00'")
    assert faux.svc.planifier() == 1 and faux.svc.planifier() == 0
    with db.ro() as con:
        assert tuple(con.execute("SELECT origine, demandeur FROM releves").fetchone()) == ("planifie", "kisk")


# ---------------------------------------------------------------------------------------------- liens et noms hostiles
def test_liens():
    assert lien("smb", "192.0.2.1", "p", "/a/b c.txt") == r"\\192.0.2.1\p\a\b c.txt"
    assert lien("smb", "2001:db8::5", "p") == r"\\2001-db8--5.ipv6-literal.net\p"
    assert lien("nfs", "2001:db8::5", "/e", "/a#b?c%") == "nfs://[2001:db8::5]/e/a%23b%3Fc%25"
    assert lien("smb", "n", "p", "/a\u202egpj.exe") is None and lien("smb", "n", "p", "/a\nb") is None
    assert lien("nfs", "n", "/e", "/a\r\nb") == "nfs://n/e/a%0D%0Ab"


def test_type_nas_ne_se_change_pas(client, faux):  # noqa: F811
    did = faux.nas()["id"]
    assert client.patch(f"/api/v1/disks/{did}", json={"kind": "ssd"}).status_code == 422
    assert client.patch(f"/api/v1/disks/{did}", json={"kind": "nas", "name": "N"}).status_code == 200
    d = client.post("/api/v1/ingest", json=rapport(), headers=H).json()["disk_id"]
    assert client.patch(f"/api/v1/disks/{d}", json={"kind": "nas"}).status_code == 422


# ---------------------------------------------------------------------------------------------- scanner
@pytest.fixture(scope="module")
def scan():
    spec = importlib.util.spec_from_file_location("kisk_scan", RACINE / "scanner/kisk-scan.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_scanner_origine(scan):
    t = [("sysfs", "/", "ext4"), ("//nas.example/photos", "/mnt/p", "cifs"), ("nas.example:/export/docs", "/mnt/d", "nfs4"),
         ("[2001:db8::5]:/e", "/mnt/6", "nfs"), ("/dev/sdb1", "/mnt/p/usb", "ext4")]
    o = scan.share_origin
    assert o("/mnt/p", t) == ("smb", "nas.example", "photos") and o("/mnt/p/2024/x", t) == ("smb", "nas.example", "photos/2024/x")
    assert o("/mnt/d/a", t) == ("nfs", "nas.example", "/export/docs/a") and o("/mnt/6", t) == ("nfs", "2001:db8::5", "/e")
    assert o("/mnt/p/usb", t) is None and o("/home", t) is None and o("/mnt/pp", t) is None
    assert o("/run/user/1000/gvfs/smb-share:server=nas.example,share=photos/2024", t) == ("smb", "nas.example", "photos/2024")


def test_scanner_partage_vers_kisk(client, scan, tmp_path, monkeypatch):  # noqa: F811
    r = tmp_path / "montage"
    (r / "docs").mkdir(parents=True)
    (r / "docs/a.txt").write_text("abc")
    (r / "@eaDir").mkdir()
    (r / "lien").symlink_to("/etc")
    f = tmp_path / "rapport.json"
    monkeypatch.setattr(sys, "argv", ["kisk-scan.py", "--share", str(r), "--nas", "NAS.example", "--share-name", "photos",
                                      "--proto", "smb", "--nas-name", "Mon NAS", "--out", str(f)])
    scan.main()
    rep = json.loads(f.read_text())
    assert [e[0] for e in rep["partitions"][0]["entries"] if not e[1]] == ["docs/a.txt"]
    j = client.post("/api/v1/ingest", json=rep, headers=H)
    assert j.status_code == 200 and j.json()["created"], j.text
    did = j.json()["disk_id"]
    v = client.get(f"/api/v1/nas/{did}").json()
    assert v["nom"] == "Mon NAS" and v["adresse"] == "nas.example" and v["partages"][0]["origine"] == "scanner"
    assert client.get("/api/v1/search", params={"q": "a.txt"}).json()["items"][0]["link"] == r"\\nas.example\photos\docs\a.txt"
    # second envoi : même NAS, même partage, contenu remplacé
    j2 = client.post("/api/v1/ingest", json=rep, headers=H).json()
    assert not j2["created"] and j2["disk_id"] == did and len(client.get(f"/api/v1/nas/{did}").json()["partages"]) == 1
    # un partage connu par le scanner seulement ne se relève pas depuis le serveur
    r = client.post(f"/api/v1/inventory/{did}/scan", json={"partages": [v["partages"][0]["id"]]})
    assert r.json()["key"] == "nas.partage_scanner"
    for n in ({"adresse": "127.0.0.1"}, {"adresse": "a b"}, {}, "x"):
        assert client.post("/api/v1/ingest", json=rep | {"nas": n}, headers=H).status_code == 422
    for p in ({"partage": "../x"}, {"proto": "ftp"}, {"partage": "a\nb"}, {"entries": "x"}):
        assert client.post("/api/v1/ingest", json=rep | {"partitions": [rep["partitions"][0] | p]}, headers=H).status_code == 422


def test_base_1x_migree(tmp_path, monkeypatch):
    """Base d'une version sans NAS : les tables s'ajoutent, les disques restent."""
    monkeypatch.setenv("KISK_DATA", str(tmp_path))
    ancien = subprocess.run(["git", "show", "v1.7.0:backend/app/db.py"], cwd=RACINE, capture_output=True, text=True)
    if ancien.returncode:
        pytest.skip("étiquette v1.7.0 absente")
    m = re.search(r'SCHEMA = """(.*?)"""', ancien.stdout, re.S)
    con = sqlite3.connect(tmp_path / "kisk.sqlite")
    con.executescript(m[1])
    con.execute("INSERT INTO disks(code, uid, name, first_seen) VALUES ('KD-0001','u','A','2026-01-01')")
    con.commit()
    con.close()
    db.init()
    with db.ro() as c:
        assert c.execute("SELECT name FROM disks").fetchone()[0] == "A" and c.execute("SELECT COUNT(*) FROM nas").fetchone()[0] == 0


# ---------------------------------------------------------------------------------------------- revue système
def test_collecteur_isole(tmp_path):
    """Le collecteur borné ne lit ni les données de kisk, ni l'environnement de kisk, n'écrit rien, ne lance rien."""
    secret = tmp_path / "kisk.sqlite"
    secret.write_text("x")
    code = f"""if 1:
        import json, os, subprocess
        from app.nas import collecteur
        v = collecteur.isoler()
        def essai(f):
            try:
                f()
                return True
            except OSError:
                return False
        print(json.dumps([v, essai(lambda: open({str(secret)!r})), essai(lambda: open("/proc/%d/environ" % os.getppid())),
              essai(lambda: os.listdir({str(tmp_path)!r})), essai(lambda: open({str(tmp_path / "n")!r}, "w")),
              essai(lambda: subprocess.run(["/bin/true"])), essai(lambda: open(os.__file__))]))"""
    env = {"PATH": "/usr/bin", "PYTHONPATH": str(RACINE / "backend"), "JETON": "x"}
    r = json.loads(subprocess.run([sys.executable, "-P", "-c", code], env=env, capture_output=True, text=True, check=True).stdout)
    if not r[0]:
        pytest.skip("noyau sans Landlock")
    assert r[1:] == [False, False, False, False, False, True]


def test_collecteur_premier_tue():
    code = "from app.nas import collecteur; collecteur.borner(); print(open('/proc/self/oom_score_adj').read())"
    r = subprocess.run([sys.executable, "-P", "-c", code], env={"PYTHONPATH": str(RACINE / "backend")}, capture_output=True,
                       text=True, check=True)
    assert r.stdout.strip() == "1000"


def test_collecteur_complet_isole():
    """Vrai processus, isolé, sans chemin de libnfs imposé : il va jusqu'au réseau."""
    d = {"op": "lister", "nas": {"ip": "127.0.0.1", "adresse": "nas.example", "nfs": True, "smb": True, "smb_port": 1,
                                 "nfs_port": 1, "mountd_port": 1}}
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "PYTHONPATH": str(RACINE / "backend"), "HOME": "/nonexistent"}
    r = subprocess.run([sys.executable, "-P", "-s", "-m", "app.nas.collecteur"], input=json.dumps(d), env=env, cwd="/",
                       capture_output=True, text=True, timeout=60)
    m = [json.loads(x) for x in r.stdout.splitlines()]
    assert m and m[-1] == {"t": "fin"}, r.stderr[-800:]
    cles = {x["proto"]: x["cle"] for x in m if x["t"] == "proto"}
    if cles["nfs"] == "nas.libnfs":
        pytest.skip("libnfs absente")
    assert cles["smb"] == "nas.injoignable" and cles["nfs"] in ("nas.injoignable", "nas.coupure")


def test_temporaires_sqlite_sur_le_disque_de_donnees():
    r = subprocess.run([sys.executable, "-P", "-c", "import app, os; print(os.environ['SQLITE_TMPDIR'])"], text=True,
                       env={"PYTHONPATH": str(RACINE / "backend"), "KISK_DATA": "/donnees"}, capture_output=True, check=True)
    assert r.stdout.strip() == "/donnees/releves"


def test_ecriture_pendant_un_enregistrement(client, faux, monkeypatch):  # noqa: F811
    """Verrou tenu par un gros relevé : refus clair, jamais une page qui attend sans fin."""
    did = faux.nas()["id"]
    monkeypatch.setattr(db.tx.__wrapped__, "__defaults__", (None, 0.05))
    with db._lock:
        r = client.patch(f"/api/v1/disks/{did}", json={"notes": "x"})
        assert r.status_code == 503 and r.json()["key"] == "nas.enregistrement"
        assert client.get(f"/api/v1/nas/{did}").status_code == 200
    assert client.patch(f"/api/v1/disks/{did}", json={"notes": "x"}).status_code == 200


def test_base_de_travail_impossible(client, faux, monkeypatch):  # noqa: F811
    """Pas de collecteur lancé si la base de travail ne s'ouvre pas."""
    v, ids = prepare(faux)
    did, n = v["id"], len(faux.demandes)
    monkeypatch.setattr(faux.svc, "dossier", faux.svc.dossier / "absent")
    v = faux.relever(did, partages=[ids["photos"]])
    p = next(p for p in v["partages"] if p["nom"] == "photos")
    assert len(faux.demandes) == n and p["releve"]["erreur"]["key"] == "nas.stockage"


class ArbreV4:
    """libnfs simulée : {chemin: (fsid, entrées) ou erreur}."""

    def __init__(self, arbre):
        self.a = arbre

    def session(self, monkeypatch):
        s = nfs.SessionNfs.__new__(nfs.SessionNfs)
        monkeypatch.setattr(s, "monter", lambda c, v: c)
        monkeypatch.setattr(s, "demonter", lambda c: None)
        monkeypatch.setattr(s, "fsid", lambda c: self.lire(c)[0])
        monkeypatch.setattr(s, "dossier", lambda ctx, c: ((n.encode(), t, 0, 0, 0) for n, t in self.lire(c)[1]))
        return s

    def lire(self, c):
        x = self.a[c]
        if isinstance(x, Exception):
            raise x
        return x


def test_pseudo_racine_linux(monkeypatch):
    """Serveur Linux : chaque dossier intermédiaire a son propre fsid ; seuls les vrais exports sont rendus."""
    d, f, refus = nfs.DOSSIER, nfs.FICHIER, ErreurNas("nas.nfs_refuse", objet="x")
    s = ArbreV4({"": (0, [("srv", d)]), "srv": (1, [("data", d)]), "srv/data": (2, [("a", d), ("b", d), ("c", d)]),
                 "srv/data/a": (3, [("docs", d), ("prive", d)]), "srv/data/a/docs": (3, []), "srv/data/a/prive": (3, []),
                 "srv/data/b": refus, "srv/data/c": (4, [("x", f)])}).session(monkeypatch)
    assert [p["nom"] for p in s.pseudo_racine()] == ["/srv/data/a", "/srv/data/b", "/srv/data/c"]


def test_pseudo_racine_meme_fsid(monkeypatch):
    d = nfs.DOSSIER
    s = ArbreV4({"": (0, [("export", d)]), "export": (0, [("a", d), ("b", d)]), "export/a": (1, [("x", d)]),
                 "export/a/x": (1, []), "export/b": (2, [])}).session(monkeypatch)
    assert [p["nom"] for p in s.pseudo_racine()] == ["/export/a", "/export/b"]
