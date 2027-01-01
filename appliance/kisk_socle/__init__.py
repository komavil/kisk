# SPDX-License-Identifier: AGPL-3.0-or-later
"""Appliance immuable kisk : ce qui lui est propre. Le moteur root (configuration signée, premier démarrage, socket de la page
« Système immuable », mises en service, console) est commun : ksocle.appliance, jamais recopié ici.

Le jeton Bearer de l'import des scanners (KISK_TOKEN, POST /api/v1/ingest) est créé et gardé par root
(/etc/kisk/secret-jeton-import, 0600), passé au service par son environnement ; l'administrateur le lit ou le renouvelle
depuis la page Système immuable (confirmation nom + mot de passe de l'appliance) ou, dans le shell de root, par
`kisk-ctl jeton-import [--nouveau]`. Pendant une coupure sur faille, l'import des scanners continue."""
import sys

from ksocle.appliance import Travail, declarer

JETON = 'jeton-import'
SCANNERS = '/usr/lib/kisk/scanner'


def env(adresse: str, langue: str, secret) -> dict:
    """Adresse publiée dans les scanners téléchargés, jeton de l'import, dossier des scanners de l'image."""
    return {'KISK_URL': f'https://{adresse}' if adresse else '', 'KISK_TOKEN': secret(JETON), 'KISK_SCANNER_DIR': SCANNERS}


def banniere(adresse: str | None) -> dict:
    return {'fr': [['Jeton des scanners', 'page Système immuable']], 'en': [['Scanner token', 'Immutable system page']]}


def _renouveler() -> str:
    from ksocle.appliance import cycle
    from ksocle.appliance import moteur as m
    m.secret_renouveler(JETON)
    m.ecrire_services(cycle.courante())
    # sans attendre : le service, arrêté proprement, a le temps de rendre la réponse qui porte le nouveau jeton
    m._run(['systemctl', '--no-block', 'try-restart', m.SERVICE], 60)
    m.journal('jeton des scanners renouvelé', 'auth.notice')
    return m.secret(JETON)


def op(action: str, a: dict, confirmer):
    """Actions du jeton (sous le verrou du moteur, confirmées)."""
    from ksocle.appliance import moteur as m
    confirmer(a, 'jeton des scanners')
    if action == 'jeton_renouveler':
        return {'jeton': _renouveler()}
    m.journal(f'jeton des scanners lu par {m._auteur(a.get("auteur"))}', 'auth.notice')
    return {'jeton': m.secret(JETON)}


def ctl(cmd: str, a: list[str]) -> int | None:
    """`kisk-ctl jeton-import [--nouveau]` (shell de root)."""
    if cmd != 'jeton-import':
        return None
    from ksocle.appliance import moteur as m
    if '--nouveau' in a:
        with m.verrou():
            print(_renouveler())
    else:
        print(m.secret(JETON))
    sys.stdout.flush()
    return 0


declarer(
    nom='kisk', uid=972, depot='komavil/kisk', var_donnees='KISK_DATA', env=env, banniere=banniere,
    tables_reglages=('kisk.sqlite:reglages', 'kisk.sqlite:comptes_locaux'),          # réglages et comptes 1.x : sans eux, une réinitialisation les reprendrait
    actions=('jeton_lire', 'jeton_renouveler'), actions_page=('jeton_lire', 'jeton_renouveler'), op=op, ctl=ctl, coupure_garder=('/api/v1/ingest', '/api/ingest'),
    # relevé d'un partage : 24 h au plus (réglage du NAS) ; interrompu, il garde l'inventaire précédent et repart du début
    travaux={'releve': Travail("relevé d'un NAS en cours", 'NAS inventory in progress', 25 * 3600),
             'import': Travail("import d'un scanner en cours", 'scanner import in progress', 2 * 3600),
             'sauvegarde': Travail('sauvegarde en cours', 'backup in progress', 6 * 3600)})
