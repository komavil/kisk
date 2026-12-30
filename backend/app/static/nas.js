// SPDX-License-Identifier: AGPL-3.0-or-later
/* ==========================================================================
   kisk — NAS et partages SMB / NFS : #/nas (liste), #/nas/{id} (partages, relevés), #/nas/nouveau et #/nas/{id}/modifier
   (administrateur). Chargé après app.js, dont il reprend les composants (window.KISK) ; le contenu d'un partage s'ouvre
   dans l'explorateur commun (#/disques/{id}?tab=contenu&partition=…, aussi la cible des QR codes).
   Rôles : lecture = voir ; opérateur = lister, cocher, inventorier, annuler ; administrateur = déclarer, modifier,
   approuver l'identité, supprimer. Le serveur contrôle de nouveau chaque droit.
   Tout ce qui vient d'un NAS (noms, commentaires, chemins, identité, erreurs) est un texte de tiers : nœuds texte
   seulement, caractères invisibles ou d'inversion montrés (nomSur), jamais de lien smb:// ni nfs://.
   Le mot de passe est écrit dans la requête puis effacé du champ, que l'enregistrement réussisse ou non.
   Contrat : docs/api.md § « NAS et partages ».
   ========================================================================== */
'use strict';
(() => {
const { K, h, s, put, icon, $, api, estAdmin, peutModifier, toast, toastErr, confirmBox, loadingBlock, emptyBlock, card, pageHead, stat,
  codeChip, bar, pct, safeColor, nomSur, bdi, buildHash, replaceHash, route, labelsHref, saveSel, loadDisks, ROUTES, t, tp } = window.KISK;
const { plural, nfmt, fmtBytes, fmtCap, fmtDate, fmtAgo, fmtDur, fmtPct } = window.KISK_I18N;

const JOURS = [t('lundi'), t('mardi'), t('mercredi'), t('jeudi'), t('vendredi'), t('samedi'), t('dimanche')];
const PROTO = { smb: 'SMB', nfs: 'NFS' };
const LIMITES = { nombre: t('nombre maximal de fichiers'), duree: t('durée maximale'), profondeur: t('profondeur maximale') };
const actif = (p) => !!p.releve && (p.releve.etat === 'attente' || p.releve.etat === 'en_cours');
const url = (v, suite) => '/api/v1/' + suite.replace('{id}', v.id);
const pilule = (cls, ico, txt, titre) => h('span', { class: 'pill ' + cls, title: titre }, ico ? icon(ico) : null, txt);

/* ------------------------------------------------------------------ état d'un NAS en une pastille */
function etatNas(v) {
  const erreurs = Object.values(v.liste || {}).filter((x) => x.erreur && !/^nas\.identite_/.test(x.erreur.key));
  const enCours = v.partages.filter((p) => p.releve && p.releve.etat === 'en_cours').length, attente = v.partages.filter(actif).length, echecs = v.partages.filter((p) => p.releve && p.releve.etat === 'echec').length;
  if (!v.smb && !v.nfs) return ['pill-warn', 'scan', t('Ajouté par un scanner, à déclarer')];
  if (v.mdp_refuse) return ['pill-danger', 'key', t('Compte SMB refusé')];
  if (v.identite_a_approuver) return v.identite ? ['pill-danger', 'alert', t('Identité changée')] : ['pill-warn', 'shield', t('Identité à approuver')];
  if (enCours) return ['pill-info', 'refresh', tp(enCours, '{n} relevé en cours', '{n} relevés en cours')];
  if (attente) return ['pill-info', 'clock', tp(attente, '{n} relevé en attente', '{n} relevés en attente')];
  if (erreurs.length) return ['pill-danger', 'alert', erreurs.length < Object.keys(v.liste).length ? t('Lecture partielle') : t('En erreur')];
  if (echecs) return ['pill-warn', 'alert', tp(echecs, '{n} relevé en échec', '{n} relevés en échec')];
  if (!v.liste_le) return ['', 'info', t('Partages pas encore lus')];
  return ['pill-ok', 'check', t('En ordre')];
}
const pastille = (v) => pilule(...etatNas(v));
function protocoles(v) {
  const connus = ['smb', 'nfs'].filter((p) => v[p] || v.partages.some((x) => x.proto === p));
  return connus.map((p) => pilule('pill-info', null, PROTO[p]));
}
const inventories = (v) => v.partages.filter((p) => p.releve_le).length;
function planTexte(p) {
  if (!p || !p.actif) return t('Pas de relevé planifié');
  return p.frequence === 'jour' ? t('Chaque jour à {h}', { h: p.heure }) : t('Chaque {j} à {h}', { j: JOURS[p.jour], h: p.heure });
}

/* ------------------------------------------------------------------ en-tête et onglets d'un NAS (aussi pour app.js) */
function entete(v, { actions = [] } = {}) {
  const boite = h('div');
  const dessiner = () => {
    const c = safeColor(v.couleur), on = K.sel.has(v.id), p = pct(v.utilise, v.taille);
    put(boite, h('div', { class: 'dhead', style: c ? { '--dc': c } : null },
      h('div', { class: 'dh-band' }),
      h('div', { class: 'dh-code' }, icon('nas'), h('span', { class: 'code' }, v.code)),
      h('div', { class: 'dh-main' },
        h('h1', null, bdi(v.nom || v.adresse)),
        h('div', { class: 'dh-sub mono' }, nomSur(v.adresse)),
        h('div', { class: 'tags' }, pastille(v), protocoles(v), protection(v),
          v.emplacement ? h('span', { class: 'pill' }, icon('pin'), nomSur(v.emplacement)) : null, (v.etiquettes || []).map((x) => h('span', { class: 'tag' }, icon('tag'), x)))),
      h('div', { class: 'dh-actions' },
        h('button', { class: 'btn', type: 'button', title: t('Ajouter / retirer de la sélection d’étiquettes'), 'aria-pressed': String(on),
          onclick: () => { if (on) K.sel.delete(v.id); else K.sel.add(v.id); saveSel(); dessiner(); $('.dh-actions button', boite).focus(); } }, icon(on ? 'check' : 'plus'), on ? t('Sélectionné') : t('Sélectionner')),
        h('a', { class: 'btn', href: labelsHref([v.id]) }, icon('label'), t('Étiquette')), actions)),
    h('div', { class: 'stats' },
      stat(t('Capacité'), fmtCap(v.taille), t('volumes des partages, sans doublon')),
      stat(t('Utilisé'), v.taille ? fmtBytes(v.utilise) : '—', v.taille ? [bar(p), ' ', fmtPct(p)] : null),
      stat(t('Fichiers'), nfmt(v.fichiers), plural(v.dossiers || 0, 'dossier', 'dossiers')),
      stat(t('Partages'), nfmt(v.partages.length), plural(inventories(v), 'inventorié', 'inventoriés')),
      stat(t('Dernier relevé'), fmtAgo(v.dernier_releve), fmtDate(v.dernier_releve)),
      stat(t('Prochain relevé'), v.prochain ? fmtDate(v.prochain) : '—', planTexte(v.planif))));
  };
  dessiner();
  return boite;
}
function protection(v) {
  if (v.protection === 'chiffree') return pilule('pill-ok', 'shield', t('SMB chiffré'));
  if (v.protection === 'signee') return pilule('', 'shield', t('SMB signé, non chiffré'), t('Les échanges ne peuvent pas être modifiés en route, mais ils peuvent être lus.'));
  if (v.protection === 'aucune') return pilule('pill-warn', 'alert', t('SMB sans protection'), t('Accès invité : ni signature ni chiffrement.'));
  return null;
}
function onglets(v, courant, nScans) {
  return [['partages', 'share', t('Partages'), '#/nas/' + v.id, v.partages.length], ['contenu', 'folder', t('Contenu'), buildHash('/disques/' + v.id, { tab: 'contenu' })],
    ['scans', 'history', t('Historique des relevés'), buildHash('/disques/' + v.id, { tab: 'scans' }), nScans], ['apercu', 'edit', t('Propriétés'), buildHash('/disques/' + v.id, { tab: 'apercu' })]]
    .map(([k, ico, l, href, n]) => h('a', { class: 'tab' + (courant === k ? ' on' : ''), role: 'tab', 'aria-selected': String(courant === k), href }, icon(ico), l, n != null ? h('span', { class: 'n' }, '(' + n + ')') : null));
}
window.KISK_NAS = { entete, onglets };

/* ================================================================== LISTE DES NAS */
async function vueNasListe() {
  let r = await api('/api/v1/nas'), minuteur = null, fini = false;
  const zone = h('div'), sous = h('span');
  const page = h('div', { class: 'page' }, pageHead(t('NAS et partages'), sous,
    estAdmin() ? h('a', { class: 'btn btn-primary', href: '#/nas/nouveau' }, icon('plus'), t('Ajouter un NAS')) : null), zone);
  function carte(v) {
    const p = pct(v.utilise, v.taille), c = safeColor(v.couleur), on = K.sel.has(v.id);
    return h('article', { class: 'dcard' + (on ? ' sel' : ''), style: c ? { '--dc': c } : null, onclick: (e) => { if (!e.target.closest('a,button,label,input')) location.hash = '#/nas/' + v.id; } },
      h('div', { class: 'dc-band' }),
      h('div', { class: 'dc-body' },
        h('div', { class: 'dc-top' }, s('svg', { class: 'ico dc-ico', 'aria-hidden': 'true' }, s('use', { href: '#i-nas' })),
          h('div', { class: 'dc-ident' }, h('div', { class: 'dc-code' }, v.code), h('span', { class: 'muted mono' }, nomSur(v.adresse))),
          h('label', { class: 'check', title: t('Sélectionner pour les étiquettes') }, h('input', { type: 'checkbox', checked: on, 'aria-label': t('Sélectionner {x} pour les étiquettes', { x: v.code }), dataset: { sel: v.id },
            onchange: (e) => { if (e.target.checked) K.sel.add(v.id); else K.sel.delete(v.id); saveSel(); dessiner(); const x = $('[data-sel="' + v.id + '"]', zone); if (x) x.focus(); } }))),
        h('a', { class: 'dc-name', href: '#/nas/' + v.id, title: nomSur(v.nom) }, nomSur(v.nom)),
        h('div', { class: 'tags' }, pastille(v), protocoles(v)),
        v.taille ? h('div', { class: 'dc-fill' }, bar(p), h('div', { class: 'dc-fl' }, h('span', null, h('b', null, fmtBytes(v.utilise)), t(' utilisés sur {cap}', { cap: fmtCap(v.taille) })), h('b', null, fmtPct(p)))) :
          h('div', { class: 'muted' }, t('Espace inconnu')),
        h('div', { class: 'dc-meta' },
          h('span', null, icon('share'), plural(v.partages.length, 'partage', 'partages') + ' · ' + plural(inventories(v), 'inventorié', 'inventoriés')),
          h('span', null, icon('file'), plural(v.fichiers || 0, 'fichier', 'fichiers')),
          h('span', { title: fmtDate(v.dernier_releve) }, icon('clock'), t('Relevé {quand}', { quand: fmtAgo(v.dernier_releve) })),
          v.emplacement ? h('span', null, icon('pin'), nomSur(v.emplacement)) : null)),
      h('div', { class: 'dc-foot' },
        h('a', { class: 'btn btn-sm btn-ghost', href: '#/nas/' + v.id }, icon('share'), t('Partages')),
        h('a', { class: 'btn btn-sm btn-ghost', href: buildHash('/disques/' + v.id, { tab: 'contenu' }) }, icon('folder'), t('Contenu')),
        h('a', { class: 'btn btn-sm btn-ghost', href: labelsHref([v.id]) }, icon('label'), t('Étiquette'))));
  }
  function dessiner() {
    const n = r.nas.length, np = r.nas.reduce((a, v) => a + v.partages.length, 0);
    put(sous, n ? n + ' NAS · ' + plural(np, 'partage', 'partages') : t('Partages SMB et NFS lus par le serveur kisk, en lecture seule.'));
    if (!n) {
      put(zone, h('div', { class: 'card' }, emptyBlock({ ico: 'nas', title: t('Aucun NAS'),
        text: estAdmin() ? t('Ajoutez un NAS : kisk liste ses partages SMB et NFS, puis inventorie ceux que vous cochez. Rien n’est jamais écrit sur le NAS.')
          : t('Un administrateur peut déclarer un NAS ici ; ses partages et leur contenu apparaîtront ensuite.'),
        actions: estAdmin() ? [h('a', { class: 'btn btn-primary', href: '#/nas/nouveau' }, icon('plus'), t('Ajouter un NAS'))] : null })));
      return;
    }
    put(zone, h('div', { class: 'dcards' }, r.nas.map(carte)));
  }
  function suivre() {                                      // pastilles à jour tant qu'un relevé tourne
    clearTimeout(minuteur);
    if (fini || !r.nas.some((v) => v.partages.some(actif))) return;
    minuteur = setTimeout(async () => {
      if (!document.hidden) {
        try { const x = await api('/api/v1/nas', { silencieux: true }); if (fini) return; if (!zone.contains(document.activeElement)) { r = x; dessiner(); } } catch { /* prochain passage */ }
      }
      suivre();
    }, 5000);
  }
  dessiner(); suivre();
  return { node: page, title: t('NAS et partages'), destroy() { fini = true; clearTimeout(minuteur); }, update() { /* même page */ } };
}

/* ================================================================== FICHE D'UN NAS */
let aLister = 0;                                           // NAS tout juste déclaré : ses partages sont lus à l'ouverture
async function vueNasFiche(m) {
  const id = Number(m[1]);
  let v = await api('/api/v1/nas/' + id);
  let fini = false, minuteur = null, lecture = false, filtre = '', limite = 100;
  let choix = new Set(v.partages.filter((p) => p.choisi).map((p) => p.id)), envoi = null, retard = null;
  const op = peutModifier(), admin = estAdmin();
  const tete = h('div'), tabs = h('div', { class: 'tabs', role: 'tablist' }), avis = h('div'), barre = h('div', { class: 'card-actions' }), corps = h('div');
  const annonce = h('div', { class: 'sr-seul', role: 'status', 'aria-live': 'polite' });
  const recherche = h('input', { class: 'input', type: 'search', placeholder: t('Filtrer les partages…'), 'aria-label': t('Filtrer les partages…'), oninput: () => { filtre = recherche.value.trim().toLowerCase(); limite = 100; dessinerTable(); } });
  const boiteFiltre = h('div', { class: 'search' }, icon('search'), recherche);
  const listeLe = h('small');
  const page = h('div', { class: 'page' },
    h('div', { class: 'crumbs', style: { 'margin-bottom': '8px' } }, h('a', { href: '#/nas' }, t('NAS et partages')), icon('chev-r'), h('span', { class: 'here' }, v.code)),
    tete, tabs, avis,
    h('section', { class: 'card carte-partages' }, h('div', { class: 'card-head' }, icon('share'), h('h2', { class: 'card-title' }, t('Partages'), listeLe), boiteFiltre, barre), corps), annonce);

  /* ---------------------------------------------------------------- lecture et suivi */
  function recevoir(nv, { gardeChoix = false } = {}) {
    if (fini) return;
    const avant = new Map(v.partages.map((p) => [p.id, p]));
    const dits = [];
    for (const p of nv.partages) {
      const a = avant.get(p.id);
      if (a && actif(a) && !actif(p) && p.releve) dits.push({ ok: t('Relevé de {x} terminé.', { x: nomSur(p.nom) }), echec: t('Relevé de {x} en échec.', { x: nomSur(p.nom) }), annule: t('Relevé de {x} annulé.', { x: nomSur(p.nom) }) }[p.releve.etat] || '');
    }
    v = nv;
    if (!gardeChoix && !retard && !envoi) choix = new Set(v.partages.filter((p) => p.choisi).map((p) => p.id));
    if (dits.length) { annonce.textContent = dits.slice(0, 3).join(' '); loadDisks(true).catch(() => {}); }
    dessiner(); suivre();
  }
  function suivre() {
    clearTimeout(minuteur); minuteur = null;
    const vivants = v.partages.filter(actif);
    if (fini || document.hidden || !vivants.length) return;
    const patient = vivants.every((p) => p.releve.reprise);     // rien ne tourne avant l'heure du nouvel essai
    minuteur = setTimeout(async () => {
      try { recevoir(await api('/api/v1/nas/' + id, { silencieux: true })); }
      catch (e) { if (!fini && e.status !== 401 && e.status !== 404) suivre(); }
    }, patient ? 10000 : 2000);
  }
  const auReveil = () => { if (!document.hidden) suivre(); };
  document.addEventListener('visibilitychange', auReveil);

  /* ---------------------------------------------------------------- actions */
  async function lister() {
    if (lecture) return;
    lecture = true; annonce.textContent = t('Lecture des partages en cours…'); dessiner();
    try {
      const nv = await api(url(v, 'inventory/{id}/list'), { method: 'POST' });
      lecture = false;
      if (fini) return;
      recevoir(nv, { gardeChoix: true });
      annonce.textContent = v.identite_a_approuver ? t('Identité du serveur à approuver.') : tp(v.partages.length, '{n} partage connu.', '{n} partages connus.');
      loadDisks(true).catch(() => {});
    } catch (e) { lecture = false; if (!fini) { dessiner(); toastErr(e, t('Lecture des partages impossible')); } }
  }
  /* une seule écriture à la fois ; la dernière sélection gagne */
  function noterChoix() {
    clearTimeout(retard);
    retard = setTimeout(() => { retard = null; garderChoix(); }, 500);
  }
  async function garderChoix() {
    clearTimeout(retard); retard = null;
    while (envoi) await envoi;
    const connus = new Set(v.partages.map((p) => p.id)), ids = [...choix].filter((x) => connus.has(x));
    const memes = v.partages.every((p) => p.choisi === choix.has(p.id));
    if (memes) return true;
    let ok = true;
    envoi = api(url(v, 'inventory/{id}/selection'), { method: 'PUT', body: { partages: ids } }).then((nv) => { envoi = null; if (!fini) recevoir(nv, { gardeChoix: !!retard }); },
      (e) => { envoi = null; ok = false; if (!fini) { choix = new Set(v.partages.filter((p) => p.choisi).map((p) => p.id)); dessiner(); toastErr(e, t('Sélection non enregistrée')); } });
    await envoi;
    return ok;
  }
  async function inventorier(ids) {
    try {
      if (!ids && !(await garderChoix())) return;
      const nv = await api(url(v, 'inventory/{id}/scan'), { method: 'POST', body: ids ? { partages: ids } : {} });
      recevoir(nv);
      if (!fini) annonce.textContent = tp(nv.partages.filter(actif).length, '{n} relevé en file.', '{n} relevés en file.');
    } catch (e) { if (!fini) toastErr(e, t('Inventaire impossible')); }
  }
  async function annuler() {
    try { recevoir(await api(url(v, 'inventory/{id}/cancel'), { method: 'POST' })); toast(t('Relevés annulés : l’inventaire précédent est gardé.'), 'ok'); }
    catch (e) { if (!fini) toastErr(e, t('Annulation impossible')); }
  }
  async function approuver() {
    const vue = v.identite_a_approuver;
    if (v.identite) {
      const ok = await confirmBox({ danger: true, ico: 'shield', title: t('Approuver une identité différente ?'), ok: t('Approuver la nouvelle identité'),
        body: [h('p', null, h('b', null, t('Un autre appareil répond peut-être à la place de votre NAS.')), ' ', t('Dans ce cas il recevra une preuve dérivée du mot de passe (NTLMv2), qu’il pourra essayer de casser.')),
          h('p', null, t('Continuez seulement si {x} vient d’être remplacé ou réinstallé.', { x: nomSur(v.adresse) }))] });
      if (!ok) return;
    }
    try {
      recevoir(await api(url(v, 'nas/{id}/identity'), { method: 'POST', body: { identite: vue } }), { gardeChoix: true });
      toast(t('Identité approuvée.'), 'ok');
      lister();
    } catch (e) { if (!fini) toastErr(e, t('Approbation impossible')); }
  }
  async function supprimer() {
    const ok = await confirmBox({ danger: true, title: t('Supprimer {code} ?', { code: v.code }), ok: t('Supprimer définitivement'),
      body: [h('p', null, t('Le NAS '), h('b', null, bdi(v.nom)), ' (' + nomSur(v.adresse) + ')', t(', ses {partages}, l’index de ses {fichiers} et son mot de passe seront effacés de kisk.', { partages: plural(v.partages.length, 'partage', 'partages'), fichiers: plural(v.fichiers || 0, 'fichier', 'fichiers') })),
        h('p', null, t('Rien n’est supprimé sur le NAS lui-même.'))] });
    if (!ok) return;
    try {
      await api('/api/v1/disks/' + id, { method: 'DELETE' });
      K.sel.delete(id); saveSel();
      toast(t('{code} supprimé de l’inventaire.', { code: v.code }), 'ok');
      await loadDisks(true).catch(() => {});
      location.hash = '#/nas';
    } catch (e) { toastErr(e, t('Suppression impossible')); }
  }

  /* ---------------------------------------------------------------- dessin */
  function dessiner() {
    const f = memoFocus();
    put(tete, entete(v, { actions: admin ? [h('a', { class: 'btn', href: '#/nas/' + id + '/modifier', dataset: { f: 'modifier' } }, icon('edit'), t('Modifier')),
      h('button', { class: 'btn btn-danger', type: 'button', onclick: supprimer, dataset: { f: 'supprimer' } }, icon('trash'), t('Supprimer'))] : [] }));
    put(tabs, onglets(v, 'partages'));
    put(avis, blocIdentite(), blocErreurs());
    dessinerBarre(); dessinerTable();
    rendreFocus(f);
  }
  /* le tableau est redessiné pendant un relevé : le focus clavier revient sur le même bouton */
  function memoFocus() { const a = document.activeElement; return a && page.contains(a) && a.dataset ? a.dataset.f : null; }
  function rendreFocus(f) {
    if (!f || (document.activeElement && document.activeElement !== document.body)) return;
    const x = [...page.querySelectorAll('[data-f]')].find((e) => e.dataset.f === f);
    if (x) x.focus({ preventScroll: true });
  }
  function blocIdentite() {
    if (!v.identite_a_approuver) return null;
    const change = !!v.identite;
    return h('section', { class: 'card identite' + (change ? ' identite-change' : ''), 'aria-label': t('Identité du serveur') },
      h('div', { class: 'card-head' }, icon(change ? 'alert' : 'shield'), h('h2', { class: 'card-title' }, change ? t('Attention : l’identité du serveur a changé') : t('Est-ce bien votre NAS ?'))),
      h('div', { class: 'card-body' },
        change ? h('p', null, h('b', null, t('Le serveur qui répond à {x} n’est plus celui que vous aviez approuvé.', { x: nomSur(v.adresse) })), ' ', t('Un NAS remplacé ou réinstallé l’explique ; sinon, un autre appareil se fait peut-être passer pour lui. Rien n’a encore été envoyé du compte SMB.'))
          : h('p', null, t('kisk contacte {x} pour la première fois. Voici l’identifiant que ce serveur annonce : kisk le retient et s’arrête s’il change. Rien n’a encore été envoyé du compte SMB.', { x: nomSur(v.adresse) })),
        h('dl', { class: 'kv' },
          change ? [h('dt', null, t('Identité approuvée')), h('dd', null, h('span', { class: 'mono' }, nomSur(v.identite)))] : null,
          h('dt', null, change ? t('Identité reçue maintenant') : t('Identité du serveur')), h('dd', null, h('b', { class: 'mono' }, nomSur(v.identite_a_approuver)))),
        h('p', null, t('Ce contrôle repère un serveur remplacé ou une erreur d’adresse. Ce n’est pas une authentification : cet identifiant est public, et un faux serveur qui le recopie peut recevoir une preuve dérivée du mot de passe (NTLMv2), jamais le mot de passe en clair.')),
        h('p', null, t('Vérifiez l’adresse, et utilisez un compte réservé à kisk, en lecture seule, avec un mot de passe long et unique.')),
        admin ? h('div', { class: 'btn-row' }, h('button', { class: 'btn ' + (change ? 'btn-danger' : 'btn-primary'), type: 'button', onclick: approuver, disabled: lecture, dataset: { f: 'approuver' } }, icon('shield'), change ? t('Approuver la nouvelle identité…') : t('Approuver et lister les partages')))
          : h('div', { class: 'note' }, icon('info'), h('div', null, t('Un administrateur doit approuver cette identité.')))));
  }
  function blocErreurs() {
    const liste = ['smb', 'nfs'].filter((p) => v.liste[p] && v.liste[p].erreur && !/^nas\.identite_/.test(v.liste[p].erreur.key));
    const sansProto = !v.smb && !v.nfs;
    return [...liste.map((p) => h('div', { class: 'note note-danger' }, icon('alert'), h('div', null, h('b', null, PROTO[p] + t(' : ')), nomSur(v.liste[p].erreur.detail), lienScanner(v.liste[p].erreur)))),
      v.mdp_refuse ? h('div', { class: 'note note-warn' }, icon('key'), h('div', null, h('b', null, t('Le NAS a refusé le compte SMB.')), ' ', t('Les relevés planifiés sont suspendus, pour ne pas verrouiller le compte, jusqu’à une nouvelle saisie du mot de passe. '),
        admin ? h('a', { href: '#/nas/' + id + '/modifier' }, t('Ressaisir le mot de passe')) : t('Un administrateur doit le ressaisir.'))) : null,
      sansProto ? h('div', { class: 'note note-warn' }, icon('alert'), h('div', null, h('b', null, t('Ajouté par un scanner, à déclarer.')), ' ', t('Son adresse vient du scanner : personne ne l’a vérifiée. Pour que kisk lise lui-même ses partages, vérifiez-la puis '), admin ? h('a', { href: '#/nas/' + id + '/modifier' }, t('choisissez SMB ou NFS dans ses réglages')) : t('demandez à un administrateur de choisir SMB ou NFS dans ses réglages'), '.')) : null];
  }
  const lienScanner = (e) => (e && ['nas.nfs_refuse', 'nas.memoire', 'nas.partage_scanner', 'nas.injoignable'].includes(e.key) ? [' ', h('a', { href: '#/scanner?partage=1' }, t('Utiliser le scanner'))] : null);

  const cochable = (p) => p.origine === 'serveur' && (p.present || choix.has(p.id));
  function dessinerBarre() {
    const n = v.partages.filter((p) => choix.has(p.id) && p.present && p.origine === 'serveur').length, enCours = v.partages.some(actif), premier = !v.partages.length;
    put(listeLe, v.liste_le ? t('liste lue {quand}', { quand: fmtAgo(v.liste_le) }) : t('liste jamais lue'));
    listeLe.title = v.liste_le ? fmtDate(v.liste_le) : '';
    boiteFiltre.hidden = v.partages.length <= 8;
    const et = v.partages.filter((p) => choix.has(p.id));
    put(barre, !op ? h('span', { class: 'muted' }, t('consultation seule')) : [
      enCours ? h('button', { class: 'btn btn-danger', type: 'button', onclick: annuler, dataset: { f: 'annuler' } }, icon('stop'), t('Annuler les relevés')) : null,
      h('button', { class: 'btn' + (premier ? ' btn-primary' : ''), type: 'button', disabled: lecture || (!v.smb && !v.nfs), onclick: lister, dataset: { f: 'lister' } }, icon('refresh', lecture ? 'spin' : ''), lecture ? t('Lecture…') : t('Lister les partages')),
      premier ? null : h('button', { class: 'btn btn-primary', type: 'button', disabled: !n, title: n ? null : t('Cochez au moins un partage'), onclick: () => inventorier(), dataset: { f: 'inventorier' } }, icon('scan'), t('Inventorier les partages cochés') + (n ? ' (' + n + ')' : ''))],
      et.length ? h('a', { class: 'btn btn-ghost', href: labelsHref(et.map((p) => id + '-' + p.id)), dataset: { f: 'etiquettes' } }, icon('label'), t('Étiquettes')) : null);
  }
  function dessinerTable() {
    const f = memoFocus();
    if (!v.partages.length) {
      put(corps, lecture ? loadingBlock(t('Lecture des partages… (2 minutes au plus)')) : emptyBlock({ ico: 'share', small: true, title: v.liste_le ? t('Aucun partage trouvé') : t('Partages pas encore lus'),
        text: v.identite_a_approuver ? t('La liste sera lue après l’approbation de l’identité.') : v.liste_le ? t('Vérifiez les protocoles choisis et les droits du compte sur le NAS.') : op ? t('« Lister les partages » demande au NAS ce qu’il propose, sans rien lire de leur contenu.') : t('Un opérateur doit d’abord lister les partages.') }));
      return;
    }
    const vus = v.partages.filter((p) => !filtre || [p.nom, p.commentaire, p.proto].some((x) => String(x || '').toLowerCase().includes(filtre)));
    const possibles = vus.filter((p) => cochable(p) && p.acces !== 'refuse'), tous = possibles.length > 0 && possibles.every((p) => choix.has(p.id));
    const tout = h('input', { type: 'checkbox', checked: tous, disabled: !op || !possibles.length, 'aria-label': t('Tout cocher'), dataset: { f: 'tout' },
      onchange: (e) => { possibles.forEach((p) => { if (e.target.checked) choix.add(p.id); else choix.delete(p.id); }); noterChoix(); redessinerChoix('tout'); } });
    tout.indeterminate = !tous && possibles.some((p) => choix.has(p.id));
    put(corps, h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl tbl-partages' },
      h('thead', null, h('tr', null, h('th', { class: 'chk' }, h('label', { class: 'check', title: t('Tout cocher') }, tout)), h('th', null, t('Partage')), h('th', null, t('Accès')),
        h('th', null, t('Espace')), h('th', null, t('Dernier relevé')), h('th', null, h('span', { class: 'sr-seul' }, t('Actions'))))),
      h('tbody', null, vus.slice(0, limite).map(ligne)))),
      vus.length ? null : emptyBlock({ ico: 'search', small: true, title: t('Aucun partage ne correspond') }),
      vus.length > limite ? h('div', { class: 'more' }, h('button', { class: 'btn btn-sm', type: 'button', onclick: () => { limite += 200; dessinerTable(); } }, tp(vus.length - limite, 'Afficher plus ({n} restant)', 'Afficher plus ({n} restants)'))) : null,
      h('div', { class: 'legende-partages' }, icon('clock', 'ico-sm'), h('span', null, planTexte(v.planif), v.planif && v.planif.actif ? t(' : les partages cochés sont relus à cette heure.') : t('. Cochez les partages à inventorier.'))));
    rendreFocus(f);
  }
  function redessinerChoix(f) { dessinerBarre(); dessinerTable(); rendreFocus(f); }
  function ligne(p) {
    const nom = nomSur(p.nom), oqp = actif(p);
    const cle = 'c' + p.id;
    return h('tr', { class: choix.has(p.id) ? 'sel' : '', dataset: { partage: p.id } },
      h('td', { class: 'chk' }, h('label', { class: 'check', title: p.origine === 'scanner' ? t('Partage envoyé par le scanner : c’est lui qui l’inventorie.') : null },
        h('input', { type: 'checkbox', checked: choix.has(p.id), disabled: !op || !cochable(p), 'aria-label': t('Choisir le partage {x}', { x: nom }), dataset: { f: cle },
          onchange: (e) => { if (e.target.checked) choix.add(p.id); else choix.delete(p.id); noterChoix(); redessinerChoix(cle); } }))),
      h('td', { class: 'p-nom' }, h('div', { class: 'cell-name' }, icon('share'), h('div', { style: { 'min-width': 0 } },
        h('a', { class: 'nm', href: buildHash('/disques/' + id, { tab: 'contenu', partition: p.id }) }, nom),
        p.commentaire ? h('div', { class: 'p-com' }, nomSur(p.commentaire)) : null,
        h('div', { class: 'tags' }, pilule('pill-info', null, PROTO[p.proto] + (p.version ? ' v' + p.version : '')),
          p.special ? pilule('', null, t('administratif'), t('Partage réservé à l’administration du NAS (nom en $).')) : null,
          p.origine === 'scanner' ? pilule('', 'scan', t('scanner'), t('Inventorié par le scanner, pas par le serveur kisk.')) : null,
          p.present ? null : pilule('pill-warn', 'alert', t('absent de la dernière liste'), t('Le NAS ne l’annonce plus ; son inventaire est gardé.')))))),
      h('td', { class: 'p-acces', dataset: { th: t('Accès') } }, h('div', null, p.acces === 'ok' ? pilule('pill-ok', 'check', t('accessible')) : p.acces === 'refuse' ? pilule('pill-danger', 'x', t('refusé')) : p.acces === 'erreur' ? pilule('pill-danger', 'alert', t('erreur')) : h('span', { class: 'muted' }, t('pas examiné')),
        p.erreur ? h('div', { class: 'p-motif' }, nomSur(p.erreur.detail), lienScanner(p.erreur)) : null)),
      h('td', { class: 'p-place', dataset: { th: t('Espace') } }, p.taille ? h('div', null, bar(pct(p.utilise, p.taille)), h('div', null, t('{libre} libres sur {total}', { libre: fmtBytes(p.libre), total: fmtCap(p.taille) }))) : h('span', { class: 'muted' }, '—')),
      h('td', { class: 'p-releve', dataset: { th: t('Dernier relevé') } }, h('div', null, releve(p))),
      h('td', { class: 'p-actions' }, h('div', { class: 'btn-row' },
        op && p.origine === 'serveur' ? h('button', { class: 'btn btn-sm btn-ghost', type: 'button', disabled: oqp && !p.releve.reprise, 'aria-label': t('Inventorier {x}', { x: nom }), onclick: () => inventorier([p.id]), dataset: { f: 'i' + p.id } }, icon('scan'), oqp && p.releve.reprise ? t('Réessayer') : t('Inventorier')) : null,
        h('a', { class: 'btn btn-sm btn-ghost', href: buildHash('/disques/' + id, { tab: 'contenu', partition: p.id }), 'aria-label': t('Contenu de {x}', { x: nom }), dataset: { f: 'o' + p.id } }, icon('folder'), t('Contenu')),
        h('a', { class: 'btn btn-sm btn-ghost', href: labelsHref([id + '-' + p.id]), 'aria-label': t('Étiquette de {x}', { x: nom }), dataset: { f: 'e' + p.id } }, icon('label'), t('Étiquette')))));
  }
  function releve(p) {
    const r = p.releve, out = [];
    if (r && r.etat === 'en_cours') {
      const g = r.progression;
      out.push(pilule('pill-info', 'refresh', t('en cours')), h('div', { class: 'progres', 'aria-hidden': 'true' }, h('span')));
      if (g) out.push(h('div', { class: 'p-chiffres' }, g.etape === 'enregistrement' ? t('Enregistrement de l’inventaire…') : [plural(g.fichiers, 'fichier', 'fichiers'), ' · ', plural(g.dossiers, 'dossier', 'dossiers'), ' · ', fmtBytes(g.octets)]),
        g.chemin && g.etape !== 'enregistrement' ? h('div', { class: 'p-chemin', title: g.chemin }, nomSur(g.chemin)) : null);
    } else if (r && r.etat === 'attente') {
      out.push(pilule(r.reprise ? 'pill-warn' : 'pill-info', 'clock', r.reprise ? t('nouvel essai le {d}', { d: fmtDate(r.reprise) }) : t('en attente')));
      if (r.erreur) out.push(h('div', { class: 'p-motif' }, nomSur(r.erreur.detail), lienScanner(r.erreur)));
    } else if (r && r.etat === 'echec') {
      out.push(pilule('pill-danger', 'alert', t('échec le {d}', { d: fmtDate(r.fin) })), h('div', { class: 'p-motif' }, nomSur(r.erreur ? r.erreur.detail : ''), lienScanner(r.erreur)));
    } else if (r && r.etat === 'annule') out.push(pilule('', 'x', t('annulé le {d}', { d: fmtDate(r.fin) })));
    const b = p.bilan || {};
    if (p.releve_le) {
      out.push(h('div', null, out.length ? t('Inventaire gardé : {d}', { d: fmtDate(p.releve_le) }) : fmtDate(p.releve_le)),
        h('div', { class: 'p-chiffres' }, [plural(p.fichiers || 0, 'fichier', 'fichiers'), b.octets != null ? fmtBytes(b.octets) : null, b.duree_s ? fmtDur(b.duree_s) : null, b.source && b.source !== 'kisk' ? t('scanner sur {h}', { h: nomSur(b.source) }) : null].filter(Boolean).join(' · ')));
      if ((b.limites || []).length) out.push(h('div', { class: 'p-limite' }, icon('alert', 'ico-sm'), h('span', null, h('b', null, t('Inventaire incomplet')), t(' : limite atteinte ({l}).', { l: b.limites.map((x) => LIMITES[x] || nomSur(x)).join(', ') }))));
      const ecarts = [b.erreurs ? plural(b.erreurs, 'élément illisible', 'éléments illisibles') : null, b.ignores ? plural(b.ignores, 'lien ou élément spécial ignoré', 'liens ou éléments spéciaux ignorés') : null, b.exclus ? plural(b.exclus, 'élément exclu', 'éléments exclus') : null].filter(Boolean);
      if (ecarts.length) out.push(h('div', { class: 'p-ecarts' }, ecarts.join(' · ')));
    } else if (!r) out.push(h('span', { class: 'muted' }, t('jamais inventorié')));
    return out;
  }
  dessiner(); suivre();
  return { node: page, title: v.code + ' ' + v.nom, update() { /* même NAS : rien à recharger */ },
    mounted() { if (aLister === id && op) { aLister = 0; lister(); } },
    destroy() { if (retard) garderChoix(); fini = true; clearTimeout(minuteur); document.removeEventListener('visibilitychange', auReveil); } };
}

/* ================================================================== DÉCLARER / MODIFIER */
let nChamp = 0;
/* champ de formulaire : libellé, aide et erreur reliés au contrôle (aria-describedby, aria-invalid) */
function champ(libelle, el, aide) {
  const id = 'nas-c' + (++nChamp);
  el.id = id;
  const err = h('span', { class: 'champ-err', id: id + '-e' }), hint = aide ? h('span', { class: 'field-hint', id: id + '-a' }, aide) : null;
  el.setAttribute('aria-describedby', (hint ? id + '-a ' : '') + id + '-e');
  const boite = h('div', { class: 'field' }, h('label', { class: 'field-label', htmlFor: id }, libelle), el, hint, err);
  boite.erreur = (msg) => { err.textContent = msg || ''; if (msg) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid'); };
  boite.el = el;
  el.addEventListener('input', () => boite.erreur(''));
  return boite;
}
function caseACocher(libelle, coche, aide, change) {
  const el = h('input', { type: 'checkbox', checked: coche, onchange: () => change && change() });
  return { el, node: h('label', { class: 'check' }, el, h('span', null, libelle, aide ? h('span', { class: 'hint' }, aide) : null)) };
}
function refuse(vers) { replaceHash(vers); setTimeout(() => route(true)); return { node: loadingBlock(), title: '' }; }
const vueNasNouveau = async () => (estAdmin() ? formulaire(null, (await api('/api/v1/nas')).exclusions_defaut) : refuse('#/nas'));
async function vueNasModifier(m) {
  if (!estAdmin()) return refuse('#/nas/' + m[1]);
  const [v, l] = await Promise.all([api('/api/v1/nas/' + m[1]), api('/api/v1/nas')]);
  return formulaire(v, l.exclusions_defaut);
}
function formulaire(v, exclusionsDefaut) {
  const neuf = !v, plan = Object.assign({ actif: false, frequence: 'semaine', jour: 6, heure: '03:00' }, v ? v.planif : null);
  const texte = (valeur, extra) => h('input', Object.assign({ class: 'input', type: 'text', value: valeur == null ? '' : String(valeur), autocomplete: 'off', spellcheck: 'false' }, extra));
  const nombre = (valeur, min, max, extra) => texte(valeur, Object.assign({ type: 'number', min, max, step: 1, inputmode: 'numeric' }, extra));
  const c = {
    nom: champ(t('Nom'), texte(v && v.nom, { maxlength: 120, placeholder: t('Ex. NAS du bureau') }), t('Imprimé sur l’étiquette. Vide : l’adresse.')),
    adresse: champ(t('Adresse'), texte(v && v.adresse, { maxlength: 255, required: true, placeholder: 'nas.example' }), t('Nom DNS ou adresse IP, sans « http:// » ni chemin.')),
    emplacement: champ(t('Emplacement'), texte(v && v.emplacement, { maxlength: 200, placeholder: t('Ex. baie du bureau') })),
    notes: champ(t('Notes'), h('textarea', { class: 'input', rows: 3, maxlength: 5000, value: v ? v.notes || '' : '' })),
    utilisateur: champ(t('Compte'), texte(v && v.utilisateur, { maxlength: 200, autocapitalize: 'none' }), t('Facultatif. Vide : accès invité.')),
    domaine: champ(t('Domaine'), texte(v && v.domaine, { maxlength: 64, autocapitalize: 'none' }), t('Seulement pour un compte Active Directory.')),
    mot_de_passe: champ(t('Mot de passe'), h('input', { class: 'input', type: 'password', maxlength: 256, autocomplete: 'new-password' }),
      v && v.mot_de_passe_defini ? t('Enregistré et chiffré. Laisser vide pour le garder.') : t('Chiffré dans kisk, jamais affiché ensuite.')),
    smb_port: champ(t('Port SMB'), nombre(v && v.smb_port ? v.smb_port : '', 1, 65535, { placeholder: '445' })),
    nfs_port: champ(t('Port NFS'), nombre(v && v.nfs_port ? v.nfs_port : '', 1, 65535, { placeholder: '2049' })),
    mountd_port: champ(t('Port mountd (NFS v3)'), nombre(v && v.mountd_port ? v.mountd_port : '', 1, 65535, { placeholder: t('automatique') }), t('À fixer si un pare-feu sépare kisk du NAS.')),
    profondeur: champ(t('Profondeur (dossiers)'), nombre(v ? v.profondeur : 32, 1, 64), t('De 1 à 64.')),
    max_entrees: champ(t('Fichiers et dossiers par partage'), nombre(v ? v.max_entrees : 1000000, 1000, 5000000), t('De 1 000 à 5 000 000. Au-delà, le relevé s’arrête et est marqué incomplet.')),
    duree_min: champ(t('Durée par partage (minutes)'), nombre(v ? v.duree_min : 360, 1, 1440), t('De 1 à 1 440.')),
    exclusions: champ(t('Dossiers et fichiers ignorés'), h('textarea', { class: 'input mono', rows: 6, spellcheck: 'false', value: (v ? v.exclusions : exclusionsDefaut).join('\n') }), t('Un par ligne, 50 au plus. « * » et « ? » acceptés ; avec un « / », le motif porte sur le chemin entier.')),
    frequence: champ(t('Fréquence'), h('select', { class: 'input' }, [['jour', t('Chaque jour')], ['semaine', t('Chaque semaine')]].map(([k, l]) => h('option', { value: k, selected: plan.frequence === k }, l)))),
    jour: champ(t('Jour'), h('select', { class: 'input' }, JOURS.map((j, i) => h('option', { value: i, selected: plan.jour === i }, j)))),
    heure: champ(t('Heure'), h('input', { class: 'input', type: 'time', value: plan.heure, required: true }), t('Heure de Paris.')),
  };
  const smb = caseACocher('SMB', v ? v.smb : true, t('partages Windows, Samba, NAS (SMB 2 et 3)'), montrer);
  const nfs = caseACocher('NFS', v ? v.nfs : false, t('exports NFS v3 et v4 ; kisk doit être autorisé sur chaque export'), montrer);
  const masquer = caseACocher(t('Masquer les partages administratifs (noms en $)'), v ? v.masquer_admin : true);
  const planifier = caseACocher(t('Relire automatiquement les partages cochés'), plan.actif, null, montrer);
  const errProto = h('div', { class: 'champ-err', role: 'alert' }), erreur = h('div', { class: 'form-erreur', role: 'alert' });
  const avisCible = h('div', { class: 'note note-warn', hidden: true }, icon('alert'), h('div', null, t('L’adresse, le port ou le compte change : ressaisissez le mot de passe. L’identité du serveur sera à approuver de nouveau.')));
  const conseil = h('div', { class: 'note' }, icon('shield'), h('div', null, t('Créez sur le NAS un compte réservé à kisk, en lecture seule, avec un mot de passe long et unique : un faux serveur placé à cette adresse pourrait recevoir une preuve dérivée de ce mot de passe (NTLMv2), jamais le mot de passe en clair.')));
  const refus = v && v.mdp_refuse ? h('div', { class: 'note note-warn' }, icon('key'), h('div', null, h('b', null, t('Le NAS a refusé le compte SMB.')), ' ', t('Ressaisissez le mot de passe pour reprendre les relevés planifiés.'))) : null;
  const blocSmb = h('div', { class: 'form' }, refus, h('div', { class: 'form-row' }, c.utilisateur, c.domaine, c.mot_de_passe), avisCible, conseil);
  const blocPlan = h('div', { class: 'form-row' }, c.frequence, c.jour, c.heure);
  const avance = h('details', { class: 'avance' }, h('summary', null, t('Options avancées')),
    h('div', { class: 'form' }, h('div', { class: 'form-row' }, c.smb_port, c.nfs_port, c.mountd_port), masquer.node,
      h('div', { class: 'form-row' }, c.max_entrees, c.duree_min, c.profondeur), c.exclusions,
      h('div', null, h('button', { class: 'btn-link', type: 'button', onclick: () => { c.exclusions.el.value = exclusionsDefaut.join('\n'); c.exclusions.erreur(''); } }, t('Rétablir la liste par défaut')))));
  const bouton = h('button', { class: 'btn btn-primary', type: 'submit' }, icon('save'), neuf ? t('Enregistrer et lister les partages') : t('Enregistrer'));
  const val = (k) => c[k].el.value.trim();
  const port = (k) => (val(k) === '' ? 0 : Number(val(k)));
  const cibleChange = () => !!v && (val('adresse').toLowerCase() !== v.adresse || port('smb_port') !== v.smb_port || val('utilisateur') !== v.utilisateur || val('domaine') !== v.domaine);
  function montrer() {
    blocSmb.hidden = !smb.el.checked; blocPlan.hidden = !planifier.el.checked; c.jour.hidden = c.frequence.el.value === 'jour';
    avisCible.hidden = !(cibleChange() && v.mot_de_passe_defini && val('utilisateur'));
    if (smb.el.checked || nfs.el.checked) errProto.textContent = '';
  }
  // « DOMAINE\compte » : séparé en deux champs, comme le NAS l'attend
  c.utilisateur.el.addEventListener('change', () => {
    const m = /^([^\\]+)\\([^\\]+)$/.exec(val('utilisateur'));
    if (m) { c.domaine.el.value = m[1]; c.utilisateur.el.value = m[2]; montrer(); }
  });
  function controler() {
    const fautes = [];
    const faute = (k, msg) => { c[k].erreur(msg); fautes.push(c[k].el); };
    Object.values(c).forEach((x) => x.erreur(''));
    if (!val('adresse') || /[\s/\\@?#]/.test(val('adresse'))) faute('adresse', t('Indiquez un nom DNS ou une adresse IP, sans « http:// » ni chemin.'));
    if (!smb.el.checked && !nfs.el.checked) { errProto.textContent = t('Choisissez au moins un protocole.'); fautes.push(smb.el); }
    if (smb.el.checked) {
      if (/[:/\\\s]/.test(val('utilisateur'))) faute('utilisateur', t('Sans espace, « : », « / » ni « \\ ».'));
      if (!/^[A-Za-z0-9._-]*$/.test(val('domaine'))) faute('domaine', t('Lettres, chiffres, point, tiret et souligné seulement.'));
      if (v && v.mot_de_passe_defini && cibleChange() && val('utilisateur') && !c.mot_de_passe.el.value) faute('mot_de_passe', t('À ressaisir : l’ancien n’est jamais envoyé à un autre serveur.'));
      if (c.mot_de_passe.el.value && !val('utilisateur')) faute('utilisateur', t('Un mot de passe est saisi : indiquez le compte.'));
    }
    for (const [k, min, max] of [['smb_port', 1, 65535], ['nfs_port', 1, 65535], ['mountd_port', 1, 65535], ['profondeur', 1, 64], ['max_entrees', 1000, 5000000], ['duree_min', 1, 1440]]) {
      const vide = val(k) === '' && k.endsWith('_port') && !c[k].el.validity.badInput, n = Number(val(k));
      if (!vide && (val(k) === '' || !Number.isInteger(n) || n < min || n > max)) faute(k, t('Nombre entier de {min} à {max}.', { min: nfmt(min), max: nfmt(max) }));
    }
    if (lignes().length > 50 || lignes().some((x) => x.length > 200)) faute('exclusions', t('50 lignes de 200 caractères au plus.'));
    if (planifier.el.checked && !/^\d\d:\d\d$/.test(val('heure'))) faute('heure', t('Heure attendue, par exemple 03:00.'));
    if (fautes.length) { if (avance.contains(fautes[0])) avance.open = true; fautes[0].focus(); }
    return !fautes.length;
  }
  const lignes = () => [...new Set(c.exclusions.el.value.split('\n').map((x) => x.trim()).filter(Boolean))];
  function valeurs() {
    const o = { nom: val('nom'), adresse: val('adresse'), emplacement: val('emplacement'), notes: c.notes.el.value.trim(), smb: smb.el.checked, nfs: nfs.el.checked,
      utilisateur: val('utilisateur'), domaine: val('domaine'), smb_port: port('smb_port'), nfs_port: port('nfs_port'), mountd_port: port('mountd_port'),
      masquer_admin: masquer.el.checked, exclusions: lignes(), profondeur: Number(val('profondeur')), max_entrees: Number(val('max_entrees')), duree_min: Number(val('duree_min')),
      planif: { actif: planifier.el.checked, frequence: c.frequence.el.value, jour: Number(c.jour.el.value), heure: /^\d\d:\d\d$/.test(val('heure')) ? val('heure') : plan.heure } };
    if (!v) return o;
    // modification : seulement ce qui change (planif {} = NAS créé par le scanner, jamais réglé)
    const avant = Object.assign({}, v, { planif: plan });
    const meme = (a, b, k) => (k === 'planif' ? ['actif', 'frequence', 'jour', 'heure'].every((x) => a[x] === b[x]) : JSON.stringify(a) === JSON.stringify(b));
    return Object.fromEntries(Object.entries(o).filter(([k, x]) => !meme(x, avant[k], k)));
  }
  const retour = neuf ? '#/nas' : '#/nas/' + v.id;
  const form = h('form', { class: 'form form-nas', novalidate: true, autocomplete: 'off', oninput: montrer, onsubmit: async (e) => {
    e.preventDefault();
    erreur.textContent = '';
    if (bouton.disabled || !controler()) return;
    const corps = valeurs();
    if (smb.el.checked && c.mot_de_passe.el.value) corps.mot_de_passe = c.mot_de_passe.el.value;
    if (!neuf && !Object.keys(corps).length) { location.hash = retour; return; }
    bouton.disabled = true;
    const envoi = api(neuf ? '/api/v1/nas' : '/api/v1/nas/' + v.id, { method: neuf ? 'POST' : 'PATCH', body: corps });
    const mdpSaisi = 'mot_de_passe' in corps;
    delete corps.mot_de_passe; c.mot_de_passe.el.value = '';     // parti dans la requête : plus rien dans la page
    try {
      const nv = await envoi;
      toast(neuf ? t('{code} ajouté.', { code: nv.code }) : t('Réglages de {code} enregistrés.', { code: nv.code }), 'ok');
      loadDisks(true).catch(() => {});
      if (neuf || nv.liste_le == null || (cibleChange() && v.liste_le)) aLister = nv.id;
      location.hash = '#/nas/' + nv.id;
    } catch (x) {
      bouton.disabled = false;
      if (x.status === 401) return;
      erreur.textContent = nomSur(x.detail || x.message) + (mdpSaisi ? ' ' + t('Le mot de passe est à ressaisir.') : '');
      if (/^nas\.adresse/.test(x.cle || '')) c.adresse.el.focus(); else if (x.cle === 'nas.mdp_ressaisir') c.mot_de_passe.el.focus();
    }
  } },
    card(t('Identification'), 'nas', h('div', { class: 'form' }, v && !v.smb && !v.nfs ? h('div', { class: 'note note-warn' }, icon('alert'), h('div', null, t('NAS ajouté par un scanner : son adresse n’a été vérifiée par personne. Contrôlez-la avant de choisir un protocole et d’indiquer un compte.'))) : null, h('div', { class: 'form-row' }, c.nom, c.adresse, c.emplacement), c.notes)),
    card(t('Protocoles et compte'), 'key', h('div', { class: 'form' }, h('div', { class: 'cases-ligne', role: 'group', 'aria-label': t('Protocoles') }, smb.node, nfs.node), errProto, blocSmb)),
    card(t('Relevés planifiés'), 'clock', h('div', { class: 'form' }, planifier.node, blocPlan)),
    h('section', { class: 'card' }, h('div', { class: 'card-body' }, avance)),
    erreur, h('div', { class: 'btn-row' }, bouton, h('a', { class: 'btn btn-ghost', href: retour }, t('Annuler'))));
  montrer();
  const titre = neuf ? t('Ajouter un NAS') : t('Modifier {code}', { code: v.code });
  return { title: titre, node: h('div', { class: 'page' },
    pageHead(titre, t('kisk lit les partages en lecture seule : il n’écrit rien sur le NAS.'), null, [h('a', { href: '#/nas' }, t('NAS et partages')), icon('chev-r'), v ? [h('a', { href: retour }, v.code), icon('chev-r'), h('span', null, t('Modifier'))] : h('span', null, t('Ajouter'))]), form),
  mounted: () => (neuf ? c.adresse : v.mdp_refuse ? c.mot_de_passe : c.nom).el.focus(), destroy() { c.mot_de_passe.el.value = ''; } };
}

ROUTES.push([/^\/nas\/?$/, vueNasListe, 'nas'], [/^\/nas\/nouveau\/?$/, vueNasNouveau, 'nas'],
  [/^\/nas\/(\d+)\/modifier\/?$/, vueNasModifier, 'nas'], [/^\/nas\/(\d+)\/?$/, vueNasFiche, 'nas']);
})();
