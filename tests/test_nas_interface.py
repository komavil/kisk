# SPDX-License-Identifier: AGPL-3.0-or-later
"""Écrans « NAS et partages » dans un vrai navigateur (chromium sans écran), contre une vraie instance locale de kisk.
Données hostiles (balises, inversions bidirectionnelles, caractères de contrôle), liens réseau, mot de passe, droits par
rôle, suivi d'un relevé, identité SMB, QR code et étiquette d'un partage, pagination, largeur de téléphone.
Aucun NAS n'est contacté : les appels qui en joindraient un (liste, relevé) sont simulés dans le navigateur.
Sauté si playwright ou chromium manque."""
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
RACINE = Path(__file__).resolve().parents[1]
XSS = '<img src=x onerror="window.__xss=1">'
RLO, LRI, LRM = "\u202e", "\u2066", "\u200e"
FICHIER = f"facture{RLO}gpj.exe"
MDP = "Mot-de-passe-de-test-2026"
GUID = "7d1f0c52-9a3b-4e44-8c1e-2b6f0a9d3e71"
CLE = {"X-Kisk-Cle": "secret", "X-Requested-With": "kisk"}


class Instance:
    def __init__(self, dossier: Path):
        self.base = dossier / "kisk.sqlite"
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        env = {**os.environ, "KISK_DATA": str(dossier), "KISK_TOKEN": "t0k", "KISK_URL": self.url, "KISK_DEPOT_MAJ": "",
               "KISK_ADRESSE_ANNONCEE": self.url, "KISK_CLE_PASSERELLE": "secret", "KISK_REAUTH_PASSERELLE": "1"}
        self.journal = open(dossier / "serveur.log", "wb")
        self.p = subprocess.Popen([sys.executable, "-m", "uvicorn", "--app-dir", "backend", "app.main:app", "--port", str(port)],
                                  cwd=RACINE, env=env, stdout=self.journal, stderr=subprocess.STDOUT)
        for _ in range(150):
            try:
                self.api("GET", "/api/v1/health")
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError((dossier / "serveur.log").read_text())

    def api(self, methode, chemin, corps=None, entetes=None):
        r = urllib.request.Request(self.url + chemin, method=methode, headers={**(entetes or CLE), "Content-Type": "application/json"},
                                   data=None if corps is None else json.dumps(corps).encode())
        with urllib.request.urlopen(r, timeout=20) as x:
            return json.loads(x.read() or b"null")

    def sql(self, requete, *args):
        con = sqlite3.connect(self.base, timeout=20)
        with con:
            r = con.execute(requete, args).fetchall()
        con.close()
        return r

    def importer(self, adresse, nom, parts):
        return self.api("POST", "/api/v1/ingest", {"version": 1, "host": "poste", "scanned_at": "2026-12-20T10:00:00+01:00", "duration_s": 1,
            "nas": {"adresse": adresse, "nom": nom}, "partitions": [
                {"proto": p, "partage": n, "size": 1000, "used": 400, "errors": 0, "entries": e} for p, n, e in parts]},
            {"Authorization": "Bearer t0k"})["disk_id"]

    def fermer(self):
        self.p.terminate()
        self.p.wait(15)
        self.journal.close()


@pytest.fixture(scope="module")
def navigateur():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM") or None)
        except sync_api.Error as e:
            pytest.skip(f"chromium indisponible : {str(e).splitlines()[0]}")
        yield b
        b.close()


@pytest.fixture()
def k(tmp_path):
    i = Instance(tmp_path)
    i.api("POST", "/api/v1/ingest", {"version": 1, "host": "pc", "scanned_at": "2026-12-20T10:00:00+01:00", "duration_s": 1,
        "disk": {"device": "sdb", "vendor": "WD", "model": "Passport", "serial": "S1", "size": 2000, "transport": "usb", "rotational": True, "removable": False},
        "partitions": [{"number": 1, "device": "sdb1", "fstype": "exfat", "fslabel": "PH", "fsuuid": "1-2", "size": 1900, "used": 10, "errors": 0,
                        "entries": [["disque-seul.txt", 0, 10, 1]]}]}, {"Authorization": "Bearer t0k"})
    i.nas = i.importer("nas.example", XSS, [("smb", "photos", [["a/photo-partage.jpg", 0, 10, 1], [FICHIER, 0, 20, 1], [XSS.replace("/", "") + ".txt", 0, 5, 1]]),
                                            ("nfs", "/export/docs", [["docs-partage.pdf", 0, 30, 1]])])
    i.part = dict(i.sql("SELECT nom, partition_id FROM partages"))
    i.sql("UPDATE nas SET smb=1, nfs=1, liste_le='2026-12-20T11:00:00+01:00', liste_etat=?", json.dumps({"smb": {"ok": True}, "nfs": {"ok": True}}))
    i.sql("UPDATE partages SET origine='serveur', acces='ok', commentaire=?", f"{XSS} {RLO}cod{LRI}\x07")
    # la file du serveur referme un relevé « en cours » qu'elle n'exécute pas : ceux que les essais écrivent restent
    i.sql("CREATE TRIGGER essais BEFORE UPDATE ON releves WHEN OLD.etat='en_cours' AND NEW.etat='echec' BEGIN SELECT RAISE(IGNORE); END")
    yield i
    i.fermer()


def ouvrir(nav, k, route="", langue="fr", entetes=CLE, **o):
    ctx = nav.new_context(extra_http_headers=entetes, **{"viewport": {"width": 1440, "height": 900}, **o})
    ctx.set_default_timeout(8000)
    ctx.add_init_script(f"localStorage.setItem('kisk.lang', '{langue}')")
    p = ctx.new_page()
    p.erreurs = []
    p.on("pageerror", lambda e: p.erreurs.append(str(e)))
    p.on("console", lambda m: p.erreurs.append(m.text) if "Content Security Policy" in m.text else None)
    p.goto(k.url + "/#/" + route)
    p.wait_for_selector("h1")
    return p


def saine(p):
    """Ni balise hostile, ni lien réseau dans un href, ni caractère invisible affiché, ni erreur de script."""
    r = p.evaluate("""() => ({ xss: window.__xss, img: document.querySelectorAll('img[src="x"]').length,
        liens: [...document.querySelectorAll('[href]')].map((a) => a.getAttribute('href')).filter((x) => /^(nfs|smb|file|\\\\\\\\)/i.test(x || '')),
        invisibles: /[\\u0000-\\u0008\\u200e\\u200f\\u202a-\\u202e\\u2066-\\u2069]/.test(document.body.innerText + document.title
          + [...document.querySelectorAll('[title],[aria-label]')].map((e) => (e.title || '') + (e.getAttribute('aria-label') || '')).join('')) })""")
    assert r == {"img": 0, "liens": [], "invisibles": False} or r == {"xss": None, "img": 0, "liens": [], "invisibles": False}, r
    assert not p.erreurs, p.erreurs


def releve(k, part, etat, **o):
    k.sql("INSERT INTO releves(partition_id, disk_id, etat, origine, demandeur, cree, apres, detail, fin) VALUES (?,?,?,?,?,?,?,?,?)",
          k.part[part], k.nas, etat, "manuel", "x", "2026-12-20T10:00:00+01:00", o.get("apres", 0), json.dumps(o.get("detail", {})), o.get("fin"))


def test_donnees_hostiles_partout(navigateur, k):
    p = ouvrir(navigateur, k)
    for route in ("", "nas", f"nas/{k.nas}", f"nas/{k.nas}/modifier", f"disques/{k.nas}?tab=contenu&partition={k.part['photos']}",
                  f"disques/{k.nas}?tab=scans", f"disques/{k.nas}?tab=apercu", "recherche?q=facture", "recherche?q=onerror",
                  f"etiquettes?ids={k.nas},{k.nas}-{k.part['photos']}", "disques"):
        p.goto(k.url + "/#/" + route)
        p.wait_for_timeout(500)
        saine(p)
    p.goto(k.url + f"/#/disques/{k.nas}?tab=contenu&partition={k.part['photos']}")
    assert p.locator("td .nm", has_text="facture").inner_text() == "facture[U+202E]gpj.exe"
    p.goto(k.url + f"/#/nas/{k.nas}")
    com = p.locator(".p-com").first.inner_text()
    assert XSS in com and "[U+202E]" in com and "[U+0007]" in com and "[U+2066]" in com


def test_qr_dun_partage_ouvre_la_bonne_partition(navigateur, k):
    """Le chemin codé par le serveur est relu par le lien du QR code (même construction que /qr.svg?partition=)."""
    p = ouvrir(navigateur, k)
    for nom, fichier in (("/export/docs", "docs-partage.pdf"), ("photos", "a")):
        svg = p.request.get(f"{k.url}/api/v1/disks/{k.nas}/qr.svg?partition={k.part[nom]}")
        assert svg.ok and "svg" in svg.text()
        p.goto("about:blank")
        p.goto(f"{k.url}/#/disques/{k.nas}?tab=contenu&partition={k.part[nom]}")
        p.wait_for_selector(f"td .nm:text-is('{fichier}')")
        assert p.locator(".explorer-bar select").input_value() == str(k.part[nom])
    # sans onglet : la fiche du NAS ; un disque garde la sienne
    p.goto(f"{k.url}/#/disques/{k.nas}")
    p.wait_for_selector(".tbl-partages")
    assert p.url.endswith(f"#/nas/{k.nas}")


def test_recherche_type_et_lien(navigateur, k):
    p = ouvrir(navigateur, k, "recherche?q=partage")
    p.context.grant_permissions(["clipboard-read", "clipboard-write"])
    p.wait_for_selector("tbody tr")
    assert p.locator("tbody tr").count() == 2
    assert "photos" in p.locator("tbody").inner_text() and "SMB" in p.locator("tbody").inner_text()
    ligne = p.locator("tbody tr", has_text="photo-partage.jpg")
    ligne.get_by_role("button", name="Copier le lien").click()
    ligne.get_by_role("button", name="Copié").wait_for()
    assert p.evaluate("navigator.clipboard.readText()") == "\\\\nas.example\\photos\\a\\photo-partage.jpg"
    # un nom non imprimable n'a pas de lien (link null)
    p.goto(k.url + "/#/recherche?q=facture")
    p.wait_for_selector("tbody tr")
    assert p.get_by_role("button", name="Copier le lien").count() == 0
    # filtre par type de support, repris dans l'adresse
    p.goto(k.url + "/#/recherche?q=.txt")
    p.wait_for_selector("tbody tr")
    p.get_by_label("Type de support").select_option("disque")
    p.wait_for_function("() => document.querySelectorAll('tbody tr').length === 1")
    assert "disque-seul.txt" in p.locator("tbody").inner_text() and "kind=disque" in p.url


def test_declarer_un_nas_et_mot_de_passe(navigateur, k):
    p = ouvrir(navigateur, k, "nas/nouveau")
    vus = []
    p.route("**/inventory/*/list", lambda r: r.fulfill(json=k.api("GET", "/api/v1/nas/" + r.request.url.split("/")[-2])))
    p.on("request", lambda r: vus.append(r) if r.method in ("POST", "PATCH") and "/api/v1/nas" in r.url else None)
    bouton = p.get_by_role("button", name="Enregistrer et lister les partages")
    bouton.click()
    assert p.get_by_label("Adresse").get_attribute("aria-invalid") == "true" and not vus
    # refus du serveur : message affiché, mot de passe effacé
    p.get_by_label("Adresse").fill("127.0.0.1")
    p.get_by_label("Compte", exact=True).fill("LABO\\lecteur")
    p.get_by_label("Mot de passe").fill(MDP)
    bouton.click()
    p.wait_for_function("() => document.querySelector('.form-erreur').textContent")
    assert "127.0.0.1" in p.locator(".form-erreur").inner_text() and p.get_by_label("Mot de passe").input_value() == ""
    assert p.get_by_label("Domaine").input_value() == "LABO" and p.get_by_label("Compte", exact=True).input_value() == "lecteur"
    p.get_by_label("Adresse").fill("192.0.2.77")
    p.get_by_label("Mot de passe").fill(MDP)
    bouton.click()
    p.wait_for_url(re.compile(r"#/nas/\d+$"))
    assert vus[-1].post_data_json["mot_de_passe"] == MDP
    assert MDP not in p.content() and MDP not in p.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}, location.href])")
    nid = int(p.url.rsplit("/", 1)[1])
    assert k.api("GET", f"/api/v1/nas/{nid}")["mot_de_passe_defini"] is True
    # modification : le mot de passe n'est pas relu, seuls les champs changés partent
    p.goto(k.url + f"/#/nas/{nid}/modifier")
    p.wait_for_selector("form.form-nas")
    assert p.get_by_label("Mot de passe").input_value() == ""
    p.get_by_label("Emplacement").fill("Baie 2")
    p.get_by_role("button", name="Enregistrer", exact=True).click()
    p.wait_for_url(re.compile(rf"#/nas/{nid}$"))
    assert vus[-1].post_data_json == {"emplacement": "Baie 2"}
    # changer l'adresse exige de ressaisir le mot de passe
    p.goto(k.url + f"/#/nas/{nid}/modifier")
    p.get_by_label("Adresse").fill("192.0.2.78")
    n = len(vus)
    p.get_by_role("button", name="Enregistrer", exact=True).click()
    assert p.get_by_label("Mot de passe").get_attribute("aria-invalid") == "true" and len(vus) == n
    saine(p)


@pytest.mark.parametrize("role", ["reader", "operator"])
def test_droits(navigateur, k, role):
    k.api("POST", "/api/v1/access/local", {"username": "essai-1", "password": MDP, "confirmation": MDP, "role": role, "totp": False})
    ctx = navigateur.new_context(viewport={"width": 1440, "height": 900})
    r = ctx.request.post(k.url + "/api/v1/auth/login", data={"username": "essai-1", "password": MDP}, headers={"X-Requested-With": "kisk"})
    assert r.ok, r.text()
    p = ctx.new_page()
    p.add_init_script("localStorage.setItem('kisk.lang', 'fr')")
    p.goto(f"{k.url}/#/nas/{k.nas}")
    p.wait_for_selector(".tbl-partages")
    def n(nom):
        return p.get_by_role("button", name=nom).count() + p.get_by_role("link", name=nom).count()
    op = role == "operator"
    assert (n("Lister les partages") > 0) == op and (n("Inventorier les partages cochés") > 0) == op
    assert p.locator("tbody input[type=checkbox]:not([disabled])").count() == (2 if op else 0)
    assert n("Modifier") == n("Supprimer") == 0
    p.goto(k.url + "/#/nas")
    p.wait_for_selector(".dcard")
    assert n("Ajouter un NAS") == 0
    for interdit, vers in (("nas/nouveau", "#/nas"), (f"nas/{k.nas}/modifier", f"#/nas/{k.nas}")):
        p.goto(k.url + "/#/" + interdit)
        p.wait_for_url(k.url + "/" + vers)
        assert p.locator("form.form-nas").count() == 0
    k.sql("UPDATE nas SET identite_vue=?", GUID)
    p.goto("about:blank")
    p.goto(f"{k.url}/#/nas/{k.nas}")
    p.wait_for_selector(".identite")
    assert n("Approuver") == 0 and "Un administrateur doit approuver" in p.locator(".identite").inner_text()
    ctx.close()


def test_cocher_inventorier_suivre_annuler(navigateur, k):
    p = ouvrir(navigateur, k, f"nas/{k.nas}")
    lectures = []
    p.on("request", lambda r: lectures.append(time.time()) if r.method == "GET" and r.url.endswith(f"/api/v1/nas/{k.nas}") else None)
    p.get_by_label("Choisir le partage photos").check()
    p.wait_for_timeout(1200)
    assert k.sql("SELECT nom FROM partages WHERE choisi=1") == [("photos",)] and p.evaluate("document.activeElement.type") == "checkbox"
    # rien ne tourne : aucune relecture
    p.wait_for_timeout(2600)
    assert not lectures

    def lancer(r):
        assert not r.request.post_data_json                # les partages cochés, sans liste
        releve(k, "photos", "en_cours")
        r.fulfill(json=k.api("GET", f"/api/v1/nas/{k.nas}"))
    p.route("**/scan", lancer)
    p.get_by_role("button", name="Inventorier les partages cochés").click()
    p.wait_for_selector(".progres")
    p.wait_for_timeout(4600)
    assert 2 <= len(lectures) <= 3
    # page quittée : le suivi s'arrête ; de retour : il reprend
    p.goto(k.url + "/#/scanner")
    p.wait_for_timeout(300)
    n = len(lectures)
    p.wait_for_timeout(2600)
    assert len(lectures) == n
    p.goto(f"{k.url}/#/nas/{k.nas}")
    p.wait_for_selector(".progres")
    p.get_by_role("button", name="Annuler les relevés").click()
    p.wait_for_selector("text=annulé le")
    assert k.sql("SELECT etat FROM releves") == [("annule",)] and p.locator(".progres").count() == 0
    n = len(lectures)
    p.wait_for_timeout(2600)
    assert len(lectures) == n
    # échec avec nouvel essai
    releve(k, "/export/docs", "attente", apres=time.time() + 3600, detail={"cle": "nas.injoignable", "params": {"port": 445}})
    p.reload()
    p.wait_for_selector("text=nouvel essai le")
    assert "445" in p.locator(".p-motif").inner_text() and p.get_by_role("button", name="Inventorier /export/docs").inner_text().strip().lower() == "réessayer"
    saine(p)


def test_identite(navigateur, k):
    k.sql("UPDATE nas SET identite_vue=?", GUID)
    p = ouvrir(navigateur, k, f"nas/{k.nas}")
    p.route("**/inventory/*/list", lambda r: r.fulfill(json=k.api("GET", f"/api/v1/nas/{k.nas}")))
    bloc = p.locator(".identite")
    assert GUID in bloc.inner_text() and "Ce n’est pas une authentification" in bloc.inner_text() and "NTLMv2" in bloc.inner_text()
    p.get_by_role("button", name="Approuver et lister les partages").click()
    bloc.wait_for(state="detached")
    assert k.sql("SELECT identite FROM nas") == [(GUID,)]
    # changée : ancienne et nouvelle valeurs, confirmation ; Échap n'approuve pas et rend le focus
    autre = "00000000-0000-4000-8000-000000000bad"
    k.sql("UPDATE nas SET identite_vue=?", autre)
    p.reload()
    p.wait_for_selector(".identite-change")
    assert GUID in bloc.inner_text() and autre in bloc.inner_text()
    b = p.get_by_role("button", name="Approuver la nouvelle identité…")
    b.click()
    p.wait_for_selector("[role=dialog]")
    p.keyboard.press("Escape")
    assert k.sql("SELECT identite FROM nas") == [(GUID,)] and "nouvelle identité" in p.evaluate("document.activeElement.textContent")
    b.click()
    p.locator("[role=dialog]").get_by_role("button", name="Approuver la nouvelle identité").click()
    bloc.wait_for(state="detached")
    assert k.sql("SELECT identite FROM nas") == [(autre,)]
    saine(p)


def test_nas_du_scanner_et_compte_refuse(navigateur, k):
    k.sql("UPDATE nas SET smb=0, nfs=0")
    p = ouvrir(navigateur, k, f"nas/{k.nas}")
    assert "Ajouté par un scanner, à déclarer" in p.locator(".dhead").inner_text()
    assert "personne ne l’a vérifiée" in p.locator(".note-warn").inner_text()
    assert p.get_by_role("button", name="Lister les partages").is_disabled()
    k.sql("UPDATE nas SET smb=1, mdp_refuse=1")
    p.reload()
    p.wait_for_selector("text=Le NAS a refusé le compte SMB.")
    p.get_by_role("link", name="Ressaisir le mot de passe").click()
    p.wait_for_selector("form.form-nas")
    p.wait_for_function("() => document.activeElement.type === 'password'")


def test_etiquettes_nas_et_partage(navigateur, k):
    pid = k.part["photos"]
    p = ouvrir(navigateur, k, f"etiquettes?ids={k.nas}-{pid},{k.nas},1")
    qr = []
    p.on("response", lambda r: qr.append(r.url.split("/disks/")[1]) if "qr.svg" in r.url else None)
    p.reload()
    p.wait_for_timeout(1500)
    assert f"{k.nas}/qr.svg?partition={pid}" in qr and f"{k.nas}/qr.svg" in qr and "1/qr.svg" in qr
    assert p.locator(".pick-list input:checked").count() == 3
    p.wait_for_selector("text=photos")
    # Niimbot : aperçus dessinés (canvas non vides), nom de fichier propre au partage
    p.get_by_role("button", name=re.compile("Niimbot")).first.click()
    p.wait_for_timeout(1500)
    assert p.evaluate("""() => { const c = [...document.querySelectorAll('canvas')]; return c.length >= 3 && c.every((x) => {
        const d = x.getContext('2d').getImageData(0, 0, x.width, x.height).data; let noir = 0; for (let i = 0; i < d.length; i += 4) if (d[i] < 80) noir++; return noir > 200; }); }""")
    saine(p)


def test_disques_restent_justes(navigateur, k):
    p = ouvrir(navigateur, k, "disques")
    p.wait_for_selector(".dcard")
    assert p.locator(".dcard").count() == 1 and p.locator("#nav-count").inner_text() == "1" and p.locator("#nav-nas-count").inner_text() == "1"
    p.goto(k.url + f"/#/disques/{k.nas}?tab=apercu")
    p.wait_for_selector("text=Propriétés")
    p.wait_for_selector("form, .form")
    assert p.locator("label.field, .field", has_text="Type").locator("select").count() == 0 and "N° de série" not in p.locator("#view, main").first.inner_text()


def test_dossier_pagine(navigateur, k):
    n = k.importer("gros.example", "Gros", [("smb", "vrac", [[f"f{i:05d}.txt", 0, 1, 1] for i in range(2600)])])
    p = ouvrir(navigateur, k, f"disques/{n}?tab=contenu")
    b = p.locator(".more button", has_text="Afficher la suite")   # par rôle : 10 s de calcul sur 45 000 éléments
    b.wait_for()
    assert "sur 2" in p.locator(".explorer-sum").inner_text()
    for _ in range(12):
        if not b.count():
            break
        b.click()
        p.wait_for_timeout(400)
    assert p.locator("tbody tr").count() == 2600 and p.locator("td .nm").last.inner_text() == "f02599.txt"
    # la recherche mène à un fichier au-delà de la première page
    p.goto(k.url + "/#/recherche?q=f02321")
    p.locator("tbody a.nm").first.click()
    p.wait_for_selector("tr.hl")
    assert "f02321.txt" in p.locator("tr.hl").inner_text() and p.locator("tbody tr").count() == 501


@pytest.mark.parametrize("langue,theme", [("fr", "light"), ("en", "dark")])
def test_telephone_sans_debordement(navigateur, k, langue, theme):
    k.sql("UPDATE nas SET identite_vue=?", GUID)
    releve(k, "photos", "echec", detail={"cle": "nas.nfs_refuse", "params": {"objet": "x" * 200}}, fin="2026-12-20T10:00:00+01:00")
    p = ouvrir(navigateur, k, "nas", langue, viewport={"width": 390, "height": 844}, color_scheme=theme)
    for route in ("", "nas", f"nas/{k.nas}", "nas/nouveau", f"nas/{k.nas}/modifier", "recherche?q=partage", "scanner",
                  f"disques/{k.nas}?tab=contenu&partition={k.part['photos']}"):
        p.goto(k.url + "/#/" + route)
        p.wait_for_timeout(500)
        d = p.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        assert d[0] <= d[1], (route, d)
        petits = p.evaluate("""() => [...document.querySelectorAll('main *')].filter((e) => e.offsetParent && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())
            && parseFloat(getComputedStyle(e).fontSize) < 12).map((e) => e.className + ':' + e.textContent.slice(0, 30))""")
        assert not petits, (route, petits)
    saine(p)
