# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screenshots of a local demo instance: light and dark themes, English and French (example data only).

1. KISK_DATA=/tmp/kisk-demo KISK_URL=https://kisk.example.com KISK_TOKEN=demo KISK_DEPOT_MAJ=komavil/kisk \
   uvicorn --app-dir backend app.main:app --port 18099
2. KISK_DATA=/tmp/kisk-demo python tests/demo.py http://127.0.0.1:18099 demo
   (demo disks: local folders fed to the real scanner; two made-up NAS: tests/demo_nas.py, no NAS is contacted)
3. KISK_DATA=/tmp/kisk-demo python tools/demo/screenshots.py http://127.0.0.1:18099 [all-screens folder]
   KISK_CAPTURES=nas,nas-detail limits the README images written to the screens named.
   (needs playwright + chromium; PLAYWRIGHT_CHROMIUM=<path> to use an already installed browser)

For each language/theme pair the tool resets the administrator account (`python -m app.ctl reset-admin`, same data
folder), runs the first-start wizard (first access code, administrator account with TOTP, central access, done), sets
demo names, locations and tags on the four disks, visits every page, then signs out and signs in again (password,
then TOTP code).
README images (docs/screenshots/<screen>-<en|fr>-<light|dark>.png): dashboard, disks, content, nas, nas-detail,
search, labels, scanner, access, first-start, ports, about. Every screen also goes to the optional "all screens" folder.
The interface language is the browser's choice (localStorage "kisk.lang"), set before each page load.
Every image is then checked by eye before publication.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "backend"))
import app  # noqa: E402,F401  (ksocle figé dans backend/app/_vendor)
from ksocle.admin.acces import totp_a  # noqa: E402

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18099"
TOUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None
OUT = RACINE / "docs" / "screenshots"
DONNEES = Path(os.environ["KISK_DATA"])
README = {"nas", "nas-detail", "dashboard", "disks", "content", "search", "labels", "scanner", "access", "first-start", "ports", "about"}
if os.environ.get("KISK_CAPTURES"):
    README &= set(os.environ["KISK_CAPTURES"].split(","))
COMBOS = [("en", "light"), ("en", "dark"), ("fr", "light"), ("fr", "dark")]
MDP = "demo-password-2026"
XRW = {"X-Requested-With": "kisk"}
DISQUES = {  # disk id -> demo metadata (neutral)
    1: {"name": "Archive 2 TB", "location": "Office — shelf B", "tags": ["archive", "documents"], "color": "#2f7fd8"},
    2: {"name": "Python USB key", "location": "Desk drawer", "tags": ["dev"], "color": "#3aa76d"},
    3: {"name": "Camera SD card", "location": "Camera bag", "tags": ["photos"], "color": "#d8892f"},
    4: {"name": "Work SSD", "location": "Laptop bag", "tags": ["work", "fonts"], "color": "#8a5cd8"},
}


def a_jour(route):
    """Vérification des mises à jour sans réseau : dernière version = celle de l'instance."""
    r = route.fetch()
    j = r.json()
    m = j.get("maj", j)
    if m and m.get("erreur"):
        m.update(erreur=None, derniere=m["actuelle"], maj_disponible=False)
    route.fulfill(response=r, json=j)


def prendre(page, nom, lang, theme, attente=1200, plein=False):
    page.wait_for_timeout(attente)
    fichier = f"{nom}-{lang}-{theme}.png"
    if nom in README:
        page.screenshot(path=str(OUT / fichier), full_page=plein)
    if TOUT:
        page.screenshot(path=str(TOUT / fichier), full_page=plein)


def progression(route):
    """Live counters of the running demo inventory (kept in the memory of the server during a real one)."""
    rep = route.fetch()
    nas = rep.json()
    for p in nas.get("partages", []):
        if p["releve"] and p["releve"]["etat"] == "en_cours":
            p["releve"]["progression"] = {"fichiers": 48210, "dossiers": 3127, "octets": 1_840_000_000_000,
                                          "chemin": "/workstation-02/2026-11/Documents", "etape": "lecture"}
    route.fulfill(response=rep, json=nas)


def reinitialiser():
    subprocess.run([sys.executable, "-m", "app.ctl", "reset-admin"], cwd=RACINE / "backend", check=True,
                   env={**os.environ, "KISK_DATA": str(DONNEES)}, stdout=subprocess.DEVNULL)
    return (DONNEES / "secrets" / "enroll-code").read_text().strip()


def assistant(page, lang, theme):
    code = reinitialiser()
    page.goto(URL + "/")
    page.wait_for_selector("#w-code")
    page.fill("#w-code", code)
    prendre(page, "first-start", lang, theme, 400)
    page.click("button[type=submit]")
    page.wait_for_selector("#w-p")
    page.fill("#w-p", MDP)
    page.fill("#w-p2", MDP)
    prendre(page, "wizard-account", lang, theme, 400)
    page.click("button[type=submit]")
    page.wait_for_selector("[data-secret]")
    cle_totp = page.locator("[data-secret]").inner_text().replace(" ", "")
    prendre(page, "wizard-totp", lang, theme, 400)
    page.fill("#w-t", totp_a(cle_totp, int(time.time())))
    page.click("button[type=submit]")
    page.wait_for_selector("#w-suite")
    page.evaluate("() => window.scrollTo(0, 0)")
    prendre(page, "wizard-access", lang, theme, 400)
    page.click("#w-suite")
    page.wait_for_selector("#w-ouvrir, #w-st")
    if page.locator("#w-st").count():           # étape « sauvegarde de l'application » (1.6+) : passée ici
        prendre(page, "wizard-backup", lang, theme, 400)
        page.click("#w-passer")
        page.wait_for_selector("#w-ouvrir")
    prendre(page, "wizard-done", lang, theme, 400)
    page.click("#w-ouvrir")
    page.wait_for_selector("#nav-admin a")
    return cle_totp


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if TOUT:
        TOUT.mkdir(parents=True, exist_ok=True)
    chrome = os.environ.get("PLAYWRIGHT_CHROMIUM") or None
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=chrome)
        for lang, theme in COMBOS:
            ctx = nav.new_context(viewport={"width": 1440, "height": 900}, color_scheme=theme,
                                  locale="fr-FR" if lang == "fr" else "en-US")
            ctx.add_init_script(f"localStorage.setItem('kisk.lang', '{lang}')")
            page = ctx.new_page()
            page.route(re.compile(r"/api/v1/(about|updates(/check)?)$"), a_jour)
            erreurs = []
            page.on("pageerror", lambda e, liste=erreurs: liste.append(str(e)))
            page.route(re.compile(r"/api/v1/nas/\d+$"), progression)
            cle_totp = assistant(page, lang, theme)
            for i, d in DISQUES.items():
                assert page.request.patch(f"{URL}/api/v1/disks/{i}", data=d, headers=XRW).ok
            for route, nom, attente in (("", "dashboard", 1500), ("disques", "disks", 1200), ("disques/1", "disk", 1200),
                                        ("disques/1?tab=contenu", "content", 1200), ("nas", "nas", 1200),
                                        ("nas/5", "nas-detail", 1200), ("nas/5/modifier", "nas-form", 1200),
                                        ("disques/5?tab=contenu", "nas-content", 1200), ("recherche?q=readme", "search", 1200),
                                        ("etiquettes?ids=1,2,3,4,5,5-5", "labels", 2500), ("scanner", "scanner", 1200),
                                        ("settings", "settings", 1200), ("access", "access", 1500),
                                        ("system", "system", 1500), ("updates", "updates", 1500),
                                        ("config", "config", 1500), ("alerts", "alerts", 1500),
                                        ("audit", "audit", 1500), ("ports", "ports", 1200), ("about", "about", 2000),
                                        ("appbackup", "appbackup", 1500)):
                page.goto(URL + f"/#/{route}")
                page.evaluate("() => document.querySelectorAll('#toasts > *').forEach((x) => x.remove())")
                prendre(page, nom, lang, theme, attente)
            page.goto(URL + "/#/")
            page.wait_for_timeout(800)
            page.click("#tb-user")
            prendre(page, "user-menu", lang, theme, 400)
            page.click("[data-act=compte]")
            prendre(page, "my-account", lang, theme, 800)
            page.keyboard.press("Escape")
            page.click("#tb-user")
            page.click("[data-act=deconnexion]")
            page.wait_for_selector("#cx-u")
            page.fill("#cx-u", "kisk-admin")
            page.fill("#cx-p", MDP)
            prendre(page, "login", lang, theme, 400)
            page.click("button[type=submit]")
            page.wait_for_selector("#cx-t")
            prendre(page, "login-totp", lang, theme, 400)
            page.fill("#cx-t", totp_a(cle_totp, int(time.time()) + 30))
            page.click("button[type=submit]")
            page.wait_for_selector("#nav-admin a")
            assert not erreurs, erreurs
            page.unroute_all(behavior="ignoreErrors")
            ctx.close()
        nav.close()


if __name__ == "__main__":
    main()
