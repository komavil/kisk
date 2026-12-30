# SPDX-License-Identifier: AGPL-3.0-or-later
"""Appliance kisk, partie propre (appliance/kisk_socle/__init__.py) : port 443 seul ; jeton de l'import des scanners créé et gardé par root. Le moteur commun est essayé par appliance/tests/commun.

Lancer : python3 -m pytest appliance/tests -q (depuis la racine du dépôt)."""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / 'commun'))
from test_appliance import APPLIANCE, D, IDENTITE, NOM, app_conf, env, module, signer, texte_unite, unite  # noqa: E402,F401  (fixture env)

MDP = 'un-mot-de-passe-long'            # valeur d'essai, jamais un vrai mot de passe
CONF = {'machine': f'{NOM}-01a', 'utilisateur': 'adm', 'secret': MDP}


def test_declaration():
    assert (D.nom, D.uid, D.var_donnees, app_conf()['SOCLE_LABEL']) == ('kisk', 972, 'KISK_DATA', 'KISK')


def test_cle_de_publication_figee(tmp_path):
    r = subprocess.run(['gpg', '--homedir', str(tmp_path), '--batch', '--show-keys', '--with-colons',
                        str(APPLIANCE / 'socle/kisk-publication.gpg')], capture_output=True, text=True)
    assert 'ECE7C255A332A1E46EA6308215025BBF4220CC81' in r.stdout


def test_jeton_dans_l_environnement_du_service(env):  # noqa: F811
    m, _, _ = env
    m.ecrire_json(m.ETAT, {'adresse': '192.0.2.30'})
    e = m.env_service(m.FORMAT.valider({}))
    assert e['KISK_URL'] == 'https://192.0.2.30' and e['KISK_SCANNER_DIR'] == '/usr/lib/kisk/scanner'
    j = e['KISK_TOKEN']
    assert len(j) >= 40 and m.env_service(m.FORMAT.valider({}))['KISK_TOKEN'] == j          # stable
    f = os.path.join(m.ETC, 'secret-jeton-import')
    assert oct(os.stat(f).st_mode & 0o777) == '0o600'
    assert e[D.var_donnees] == m.DONNEES_APP and D.var_donnees == 'KISK_DATA'
    # le jeton ne sert pas aux commandes ksocle (enroll-code, reset-admin)
    assert 'KISK_TOKEN' not in m.env_ctl()


def test_jeton_lire_et_renouveler_confirmes(env):  # noqa: F811
    m, s, _ = env
    signer(m, {'identite': IDENTITE})
    m.confirmation_definir(MDP, 'test')
    s.VERIFICATEUR = m.verificateur
    assert set(D.actions) <= m.ACTIONS_VERROU and m.permis(m.UID, 'jeton_lire')
    with pytest.raises(s.SocleErreur):
        m.op('jeton_lire')
    with pytest.raises(s.SocleErreur):
        m.op('jeton_lire', confirmation=dict(CONF, secret=MDP[::-1]))
    j = m.op('jeton_lire', confirmation=CONF, auteur='adm')['jeton']
    assert j == m.secret('jeton-import') and any('jeton des scanners lu' in x for x in m.journaux)
    n = m.op('jeton_renouveler', confirmation=CONF, auteur='adm')['jeton']
    assert n != j and m.env_service(module('cycle').courante())['KISK_TOKEN'] == n
    assert f'KISK_TOKEN="{n}"' in open(m.ENV_APP).read()


def test_console_jeton_import(env, monkeypatch):  # noqa: F811
    m, _, _ = env
    c = module('ctl')
    assert c.main(['jeton-import']) == 1                                  # root seulement
    monkeypatch.setattr(c.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(m, 'verrou', contextlib.nullcontext)
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        assert c.main(['jeton-import']) == 0
    j = sortie.getvalue().strip()
    assert j == m.secret('jeton-import')
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        assert c.main(['jeton-import', '--nouveau']) == 0
    assert sortie.getvalue().strip() not in ('', j)


def test_port_443_seul():
    assert D.redirections == {('tcp', 443): 8443}
    t = (APPLIANCE / 'nftables.conf').read_text()
    assert '514' not in t and 'udp dport' not in t.replace('udp sport 67 udp dport 68', '')


def test_scanners_dans_l_image():
    b = (APPLIANCE / 'build-appli.sh').read_text()
    assert 'cp -r "$W/src/scanner" "$S/scanner"' in b and 'HEAD backend/app scanner' in b and '/usr/lib/kisk/scanner/kisk-scan.py' in b
    assert 'python3-segno' in b and 'libnfs14' in b and 'KISK_DATA=$d' in b and 'backend/app/main.py' in b


def test_releves_nas_sans_montage_ni_outil_du_socle():
    """SMB et NFS lus par des bibliothèques dans le service sans privilège : aucun montage, aucun client noyau."""
    s = ''.join(p.read_text() for p in sorted((APPLIANCE.parent / 'backend/app/nas').glob('*.py')))
    assert 'mount.cifs' not in s and 'mount.nfs' not in s and "'mount'" not in s and '"mount"' not in s
    b = (APPLIANCE / 'build-appli.sh').read_text()
    assert 'cifs-utils ' not in b.split('PAQUETS="')[1] and 'smbprotocol-' in b


def test_arret_d_un_releve_dans_le_delai_du_service():
    """Arrêt : le service tue le lecteur du NAS et rend la main bien avant TimeoutStopSec (SIGKILL de systemd)."""
    s = unite('kisk.service')['Service']
    assert s['KillMode'] == 'mixed' and s['TimeoutStopSec'] == '30'


def test_landlock_du_collecteur_permis():
    assert 'SystemCallFilter=@sandbox' in texte_unite('kisk.service').splitlines()


def test_import_des_scanners_pendant_une_coupure():
    src = (APPLIANCE.parent / 'backend/app/main.py').read_text()
    assert D.coupure_garder == ('/api/v1/ingest', '/api/ingest') and '@route("POST", "/api/v1/ingest", "/api/ingest")' in src
