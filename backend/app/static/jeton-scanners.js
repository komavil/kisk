// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/* Carte « Jeton des scanners » de la page Système immuable (appliance) ; la page elle-même est commune
   (/ksocle/appliance/immuable.js, chargée avant). Lecture et renouvellement confirmés par le mot de passe de l'appliance. */
Object.assign(I18N.fr, {
  'im.jeton': 'Jeton des scanners', 'im.jeton_aide': 'Jeton Bearer de l\'import des scanners (POST /api/v1/ingest), créé et gardé par le système de l\'appliance. Le renouveler invalide l\'ancien : les scanners déjà configurés devront recevoir le nouveau.',
  'im.jeton_voir': 'Afficher', 'im.jeton_nouveau': 'Renouveler', 'im.jeton_copier': 'Copier',
});
Object.assign(I18N.en, {
  'im.jeton': 'Scanner token', 'im.jeton_aide': 'Bearer token of the scanner import (POST /api/v1/ingest), created and kept by the appliance system. Renewing it invalidates the old one: scanners already set up must get the new one.',
  'im.jeton_voir': 'Show', 'im.jeton_nouveau': 'Renew', 'im.jeton_copier': 'Copy',
});

IMMUABLE_CARTES.push({
  si: e => (e.propres || []).includes('jeton_lire'),
  html: () => imCarte('cle', t('im.jeton'), `${imNote(t('im.jeton_aide'))}<div class="mono" id="im-jeton"></div>
        <div class="btn-ligne"><button type="button" class="btn" id="im-jv">${esc(t('im.jeton_voir'))}</button><button type="button" class="btn btn-ghost" id="im-jn">${esc(t('im.jeton_nouveau'))}</button></div>`),
  brancher(z) {
    const montrer = r => {
      const j = $('#im-jeton', z);
      if (!r || !r.jeton || !j) return;
      j.textContent = r.jeton;
      const bc = document.createElement('button');
      bc.type = 'button'; bc.className = 'btn btn-ghost'; bc.textContent = t('im.jeton_copier');
      bc.addEventListener('click', () => copier(r.jeton));
      j.append(' ', bc);
    };
    $('#im-jv', z).addEventListener('click', async () => montrer(await actionConfirmee(t('im.jeton'), '/api/v1/immuable/propre/jeton_lire')));
    $('#im-jn', z).addEventListener('click', async () => montrer(await actionConfirmee(t('im.jeton_nouveau'), '/api/v1/immuable/propre/jeton_renouveler')));
  },
});
