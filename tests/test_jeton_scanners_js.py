# SPDX-License-Identifier: AGPL-3.0-or-later
"""Carte « Jeton des scanners » ajoutée à la page Système immuable commune (static/jeton-scanners.js)."""
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "backend" / "app"
JS = r"""
const fs = require('fs'), appels = [];
global.I18N = { fr: {}, en: {} };
const page = fs.readFileSync(process.argv[1], 'utf8').replace("'use strict';", '');
const debut = page.slice(page.indexOf('const IMMUABLE_CARTES'), page.indexOf('/* réglages en service'));
let langue = 'fr';
const els = {}, $ = s => els[s] = els[s] || { addEventListener(_, f) { this.clic = f; }, append(...x) { this.ajouts = x; } };
const t = k => I18N[langue][k] || '??' + k, esc = x => x, imCarte = (i, titre, h) => titre + h, imNote = x => x, copier = () => {};
const document = { createElement: () => ({ addEventListener() {} }) };
const actionConfirmee = async (titre, chemin) => { appels.push([titre, chemin]); return { jeton: 'J' + appels.length }; };
eval(debut + '\n' + fs.readFileSync(process.argv[2], 'utf8') + `
;(async () => {
  const c = IMMUABLE_CARTES[0], html = [c.html()];
  langue = 'en'; html.push(c.html()); langue = 'fr';
  c.brancher({});
  await els['#im-jv'].clic();
  const lu = els['#im-jeton'].textContent;
  await els['#im-jn'].clic();
  process.stdout.write(JSON.stringify({ n: IMMUABLE_CARTES.length, si: [c.si({}), c.si({ propres: ['jeton_lire'] })], html, lu, neuf: els['#im-jeton'].textContent, appels }));
})()`);
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_carte_du_jeton():
    import json
    r = subprocess.run(["node", "-e", JS, str(APP / "_vendor/ksocle/web/appliance/immuable.js"), str(APP / "static/jeton-scanners.js")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-1500:]
    d = json.loads(r.stdout)
    assert d["n"] == 1 and d["si"] == [False, True] and "??" not in "".join(d["html"])
    assert "Jeton des scanners" in d["html"][0] and "Scanner token" in d["html"][1]
    assert (d["lu"], d["neuf"]) == ("J1", "J2")
    assert [a[1] for a in d["appels"]] == ["/api/v1/immuable/propre/jeton_lire", "/api/v1/immuable/propre/jeton_renouveler"]


def test_chargee_apres_la_page_commune():
    h = (APP / "static/index.html").read_text()
    assert 0 < h.index("/ksocle/appliance/immuable.js") < h.index("/jeton-scanners.js") < h.index('"/app.js"')
