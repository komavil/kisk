# SPDX-License-Identifier: AGPL-3.0-or-later
"""Socle commun : journal d'audit chaîné, configuration (export / aperçu / application / défaire, secrets chiffrés),
alertes e-mail (serveur SMTP simulé, problèmes, rapport), système, ports, source des mises à jour, console
(reset-admin, enroll-code), compte créé depuis <APPLI>_ADMIN_PASSWORD_FILE, migration 1.x."""
import os
import sqlite3

import pytest

XRW = {"X-Requested-With": "kisk"}
MDP = "un-long-mot-de-passe"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    d = tmp_path_factory.mktemp("socle")
    f = d / "admin-password"
    f.write_text(MDP + "\n")
    os.environ.update({"KISK_DATA": str(d), "KISK_CLE_PASSERELLE": "cle-test", "KISK_DEPOT_MAJ": "", "KISK_TOKEN": "t0k",
                       "KISK_ADMIN_PASSWORD_FILE": str(f), "KISK_ADMIN_TOTP": "false"})
    import importlib

    from app import main
    importlib.reload(main)
    from fastapi.testclient import TestClient
    try:
        with TestClient(main.app, base_url="https://kisk.test") as c:
            yield c, main, d
    finally:
        for k in ("KISK_ADMIN_PASSWORD_FILE", "KISK_ADMIN_TOTP"):
            os.environ.pop(k, None)


def test_compte_depuis_fichier(env):
    c, main, d = env
    assert c.get("/api/v1/setup/status").json()["needs_enrollment"] is False
    assert not (d / "secrets" / "enroll-code").exists()
    r = c.post("/api/v1/auth/login", json={"username": "kisk-admin", "password": MDP}, headers=XRW)
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert c.get("/api/v1/me").json()["doit_changer_mdp"] is True          # mot de passe venu d'un fichier


def test_audit_chaine(env):
    c, main, d = env
    c.put("/api/v1/settings", json={"alerte_scan_jours": 12}, headers=XRW)
    v = c.get("/api/v1/audit/verify").json()
    assert v["ok"] is True and v["entrees"] >= 2
    e = c.get("/api/v1/audit", params={"filtre": "changements"}).json()["entrees"]
    assert e[0]["action"] == "config.settings" and e[0]["detail"] == {"alerte_scan_jours": [0, 12]}
    con = sqlite3.connect(d / "socle.sqlite")
    con.execute("UPDATE socle_audit SET acteur='intrus' WHERE id=(SELECT MIN(id) FROM socle_audit)")
    con.commit()
    con.close()
    v = c.get("/api/v1/audit/verify").json()
    assert v["ok"] is False and v["rupture"] == 1


def test_configuration(env):
    c, main, d = env
    c.put("/api/v1/access/ad", json={"reauth_password": MDP, "serveurs": ["ldaps://dc01.exemple.lan:636"], "base_dn": "DC=exemple,DC=lan",
                                     "compte_liaison": "svc@exemple.lan", "mot_de_passe": "secret-liaison"}, headers=XRW)
    sch = c.get("/api/v1/config/schema").json()
    assert set(sch["sections"]) == {"access", "alerts", "updates", "security", "settings"} and "ad-liaison" in sch["secrets"]
    simple = c.get("/api/v1/config/export")
    assert simple.headers["content-disposition"].startswith('attachment; filename="kisk-config-')
    assert "secret-liaison" not in simple.text and "secrets:" not in simple.text
    assert c.post("/api/v1/config/export", json={"reauth_password": MDP, "passphrase": "court"}, headers=XRW).json()["key"] == "config.phrase"
    y = c.post("/api/v1/config/export", json={"reauth_password": MDP, "passphrase": "phrase-de-passe-longue"}, headers=XRW).text
    assert "kisk_config: 1" in y and "secret-liaison" not in y and "scrypt-aes256gcm" in y
    # import : rétention 45 j + mot de passe de liaison remplacé par celui du fichier (déchiffré)
    (d / "secrets" / "ad-liaison").write_text("autre")
    modif = y.replace("alerte_scan_jours: 12", "alerte_scan_jours: 45")
    assert c.post("/api/v1/config/preview", json={"yaml": modif}, headers=XRW).json()["key"] == "config.phrase"
    assert c.post("/api/v1/config/preview", json={"yaml": modif, "passphrase": "mauvaise-phrase-x"},
                  headers=XRW).json()["key"] == "config.phrase_fausse"
    assert c.post("/api/v1/config/preview", json={"yaml": "a: [1"}, headers=XRW).json()["key"] == "config.yaml"
    assert c.post("/api/v1/config/preview", json={"yaml": "x: 1"}, headers=XRW).json()["key"] == "config.format"
    a = c.post("/api/v1/config/preview", json={"yaml": modif, "passphrase": "phrase-de-passe-longue"}, headers=XRW).json()
    assert a["differences"] == [{"section": "settings", "champ": "alerte_scan_jours", "avant": 12, "apres": 45}]
    assert "ad-liaison" in a["secrets"]
    assert c.post("/api/v1/config/apply", json={"id": a["id"]}, headers=XRW).json()["key"] == "auth.reauth"
    a = c.post("/api/v1/config/preview", json={"yaml": modif, "passphrase": "phrase-de-passe-longue"}, headers=XRW).json()
    r = c.post("/api/v1/config/apply", json={"id": a["id"], "confirmation": MDP}, headers=XRW)
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/settings").json()["alerte_scan_jours"] == 45
    assert (d / "secrets" / "ad-liaison").read_text() == "secret-liaison"
    rev = c.get("/api/v1/config/revisions").json()
    assert rev[0]["etat"] == "appliquee" and rev[0]["auteur"] == "kisk-admin"
    r = c.post(f"/api/v1/config/revisions/{rev[0]['id']}/revert", json={"confirmation": MDP}, headers=XRW)
    assert r.status_code == 200 and c.get("/api/v1/settings").json()["alerte_scan_jours"] == 12
    assert c.get("/api/v1/config/revisions").json()[0]["etat"] == "defaite"
    # import invalide : rien n'est écrit (retour à l'état d'avant)
    bad = y.replace("alerte_scan_jours: 12", "alerte_scan_jours: 9999")
    a = c.post("/api/v1/config/preview", json={"yaml": bad, "passphrase": "phrase-de-passe-longue"}, headers=XRW).json()
    assert c.post("/api/v1/config/apply", json={"id": a["id"], "confirmation": MDP}, headers=XRW).status_code == 422
    assert c.get("/api/v1/settings").json()["alerte_scan_jours"] == 12


class FauxSMTP:
    envoyes: list = []

    def __init__(self, hote, port, timeout=None, **k):
        self.hote, self.port = hote, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        pass

    def starttls(self, context=None):
        self.tls = True

    def login(self, u, p):
        if p != "mdp-smtp":
            import smtplib
            raise smtplib.SMTPAuthenticationError(535, b"refus")

    def send_message(self, m):
        FauxSMTP.envoyes.append(m)


def test_alertes(env, monkeypatch):
    c, main, d = env
    from ksocle.admin import alertes
    monkeypatch.setattr(alertes.smtplib, "SMTP", FauxSMTP)
    assert c.put("/api/v1/alerts", json={"actif": True, "fournisseur": "gmail"}, headers=XRW).json()["key"] in \
        ("alertes.dest", "alertes.serveur")
    r = c.put("/api/v1/alerts", json={"actif": True, "fournisseur": "gmail", "utilisateur": "alertes@example.com",
                                      "destinataires": ["admin@example.com"], "langue": "en"}, headers=XRW).json()
    assert r["serveur"] == "smtp.gmail.com" and r["port"] == 587 and r["auth"] == "login"
    assert c.put("/api/v1/alerts", json={"destinataires": ["pas une adresse"]}, headers=XRW).json()["key"] == "champ.email"
    e = c.post("/api/v1/alerts/test", headers=XRW)
    assert e.status_code == 502 and e.json()["key"] == "alertes.envoi"            # mot de passe SMTP absent
    c.put("/api/v1/alerts/secret", json={"password": "mdp-smtp"}, headers=XRW)
    assert "mdp-smtp" not in c.get("/api/v1/alerts").text
    assert c.post("/api/v1/alerts/test", headers=XRW).status_code == 200
    m = FauxSMTP.envoyes[-1]
    assert m["Subject"] == "[kisk] Test e-mail" and m["To"] == "admin@example.com"
    # problème : disque non rescanné depuis plus de N jours -> un e-mail à l'apparition, pas de rappel
    rep = {"version": 1, "host": "pc", "scanned_at": "2020-01-01T10:00:00+01:00", "duration_s": 1,
           "disk": {"serial": "VIEUX", "size": 1000, "transport": "usb"},
           "partitions": [{"number": 1, "fsuuid": "u", "entries": [["a.txt", 0, 10, 1]]}]}
    assert c.post("/api/v1/ingest", json=rep, headers={"Authorization": "Bearer t0k"}).status_code == 200
    c.put("/api/v1/settings", json={"alerte_scan_jours": 30}, headers=XRW)
    n = len(FauxSMTP.envoyes)
    main.socle.alertes.tour()
    main.socle.alertes.tour()
    assert len(FauxSMTP.envoyes) == n + 1 and "KD-0001" in FauxSMTP.envoyes[-1]["Subject"]
    p = c.get("/api/v1/alerts").json()["problemes"]
    assert p[0]["code"] == "sans_scan" and p[0]["titre_fr"].startswith("1 disque(s) sans nouveau scan depuis plus de 30 jours")
    assert c.post("/api/v1/alerts/problems/sans_scan/ack", headers=XRW).json()[0]["acquitte"] == "kisk-admin"
    # rapport du jour : envoyé une fois après l'heure dite
    c.put("/api/v1/alerts", json={"rapport": {"actif": True, "heure": "00:00"}}, headers=XRW)
    main.socle.alertes.tour()
    main.socle.alertes.tour()
    rapports = [x for x in FauxSMTP.envoyes if "Daily report" in x["Subject"]]
    assert len(rapports) == 1 and "Indexed files : 1" in rapports[0].get_content()
    # OAuth 2.0 : réglages exigés avant le code d'appareil
    c.put("/api/v1/alerts", json={"fournisseur": "microsoft365"}, headers=XRW)
    assert c.post("/api/v1/alerts/oauth/start", headers=XRW).json()["key"] == "alertes.oauth_cfg"


def test_oauth_appareil(env, monkeypatch):
    c, main, d = env
    import httpx

    def faux(req):
        corps = req.content.decode()
        if req.url.path.endswith("/devicecode"):
            return httpx.Response(200, json={"device_code": "dc", "user_code": "ABCD-EFGH", "expires_in": 900,
                                             "verification_uri": "https://microsoft.com/devicelogin"})
        if "device_code=dc" in corps and not faux.ok:
            return httpx.Response(400, json={"error": "authorization_pending"})
        return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "expires_in": 3600})
    faux.ok = False
    # ksocle 0.5.0 : Microsoft simulé par le transport httpx des alertes (réponses lues en flux bornées)
    monkeypatch.setattr(main.socle.alertes, "transport_oauth", httpx.MockTransport(faux))
    c.put("/api/v1/alerts", json={"fournisseur": "microsoft365", "oauth_client_id": "00000000-0000-0000-0000-000000000000"},
          headers=XRW)
    r = c.post("/api/v1/alerts/oauth/start", headers=XRW).json()
    assert r["user_code"] == "ABCD-EFGH"
    assert c.post("/api/v1/alerts/oauth/finish", headers=XRW).json()["key"] == "alertes.oauth_attente"
    faux.ok = True
    assert c.post("/api/v1/alerts/oauth/finish", headers=XRW).json()["ok"] is True
    assert c.get("/api/v1/alerts").json()["oauth_connecte"] is True
    assert (d / "secrets" / "oauth-refresh-token").read_text() == "rt"


def test_systeme_ports_maj(env):
    c, main, d = env
    s = c.get("/api/v1/system").json()
    assert s["machine"]["appli"] == "kisk" and s["machine"]["version"] == main.VERSION
    assert s["certificat"]["mode"] == "proxy"                              # requête https
    p = c.get("/api/v1/ports").json()
    assert set(p) >= {"fr", "en"} and p["en"]["lignes"]
    assert c.put("/api/v1/updates/source", json={"type": "github", "depot": "pas un dépôt"}, headers=XRW).status_code == 422
    r = c.put("/api/v1/updates/source", json={"type": "gitlab", "url": "https://gitlab.example.com", "projet": "g/kisk"},
              headers=XRW).json()
    assert r["source"]["type"] == "gitlab" and r["active"] is True
    # même source réenregistrée (import de configuration) : le résultat de la dernière vérification est gardé
    main.socle.maj.etat.update(derniere="9.9.9", verifie="2026-12-26T04:00:00+0100")
    c.put("/api/v1/updates/source", json={"type": "gitlab", "url": "https://gitlab.example.com", "projet": "g/kisk"},
          headers=XRW)
    assert c.get("/api/v1/updates").json()["derniere"] == "9.9.9"
    c.put("/api/v1/updates/source", json={"type": "aucune"}, headers=XRW)
    assert main.socle.maj.etat["verifie"] is None                            # nouvelle source : état remis à zéro
    assert c.get("/api/v1/updates").json()["active"] is False


def test_console_reset_admin(env, capsys):
    c, main, d = env
    from ksocle.admin.ctl import main as ctl
    assert ctl(main._appli(), ["enroll-code"]) == 3                         # compte déjà là
    assert ctl(main._appli(), ["reset-admin"]) == 0
    sortie = capsys.readouterr().out
    assert "Compte administrateur réinitialisé ; nouveau code de premier accès :" in sortie
    code = (d / "secrets" / "enroll-code").read_text()
    assert code in sortie
    assert c.get("/api/v1/me").status_code == 401                          # sessions fermées
    assert c.get("/api/v1/setup/status").json()["needs_enrollment"] is True
    assert ctl(main._appli(), ["enroll-code"]) == 0 and code in capsys.readouterr().out
    assert ctl(main._appli(), ["enroll-code", "--new"]) == 0 and code not in capsys.readouterr().out
    assert c.get("/api/v1/audit", headers={"X-Kisk-Cle": "cle-test"}).json()["entrees"][0]["action"] == "admin.reset"
    assert ctl(main._appli(), ["version"]) == 0 and main.VERSION in capsys.readouterr().out
