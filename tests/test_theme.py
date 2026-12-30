# SPDX-License-Identifier: AGPL-3.0-or-later
"""Thème clair / sombre de l'interface : socle/prefs.js chargé en tête avant la feuille de style (pas de flash, sans
script en ligne : CSP script-src 'self'), mêmes variables dans les deux palettes, préférences Auto / Clair / Sombre."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "backend" / "app" / "static"
# écrans communs (socle/) : ceux de ksocle, copie figée app/_vendor, servis sous /socle/
import ksocle  # noqa: E402
SOCLE = Path(ksocle.chemin_web()) / "socle"


def test_prefs_avant_la_feuille_de_style():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tete = html[:html.index("</head>")]
    assert '<script src="/socle/prefs.js"></script>' in tete and 'data-appli="kisk"' in html
    assert tete.index("/socle/prefs.js") < tete.index("/app.css")
    assert "<script>" not in tete   # aucun script en ligne (CSP)


def test_prefs_suit_le_systeme():
    js = (SOCLE / "prefs.js").read_text(encoding="utf-8")
    assert "prefers-color-scheme: dark" in js and "'change'" in js and "appli + '.theme'" in js and "appli + '.lang'" in js
    for p in ("'auto'", "'clair'", "'sombre'"):
        assert p in js


def _vars(bloc: str) -> set[str]:
    return set(re.findall(r"(--[a-z0-9-]+)\s*:", bloc))


def test_palettes_completes():
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    sombre = re.search(r':root, :root\[data-theme="clair"\] \.topbar[^{]*\{(.*?)\}', css, re.S).group(1)
    clair = re.search(r':root\[data-theme="clair"\], :root\[data-theme="clair"\] \.menu-user[^{]*\{(.*?)\}', css, re.S).group(1)
    manque = _vars(sombre) - _vars(clair) - {"--topbar"}
    assert not manque, f"variables sans valeur claire : {sorted(manque)}"
    assert "color-scheme: light" in clair and "color-scheme: dark" in sombre


def test_libelles_traduits():
    i18n = (SOCLE / "i18n.js").read_text(encoding="utf-8")
    for cle in ("theme.titre", "theme.auto", "theme.clair", "theme.sombre"):
        assert i18n.count(f'"{cle}":') == 2          # français et anglais
