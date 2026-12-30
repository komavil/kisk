// SPDX-License-Identifier: AGPL-3.0-or-later
/* ==========================================================================
   kisk — noyau commun attendu par l'administration commune (socle/socle.js, copié de kyslog) : fonctions globales
   $, $$, esc, t, tn, nf, api (erreurs ErreurApi {status, cle}), toast, copier, champJetons, htmlChargement,
   htmlErreur, fmtDateHeure, relatif, estAnnulation, octets, p2, MOI, aLeRole, LANGUE, et le dictionnaire I18N
   ({fr, en}) que socle/i18n.js complète. Chargé après i18n.js (window.KISK_I18N) et avant socle/i18n.js.

   Deux sortes de clés pour t() : les clés du socle (« wiz.titre_page », dans I18N) et, sinon, le texte français de
   kisk (dictionnaire de i18n.js). Les écrans de kisk (app.js, dans sa propre portée) gardent leur t().
   La langue vient du navigateur (socle/prefs.js : localStorage « kisk.lang ») et part dans l'en-tête X-Langue de
   chaque appel : le serveur rédige ses messages {detail, key} dans cette langue.
   ========================================================================== */
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const LANGUE = window.KISK_I18N.LANGUE;
const I18N = { fr: {}, en: {} };
let MOI = null;                                   // identité courante (/api/v1/me), posée par app.js
const NIVEAUX_ROLE = { reader: 1, operator: 2, admin: 3 };
function aLeRole(role) { return !!(MOI && (NIVEAUX_ROLE[MOI.role] || 0) >= (NIVEAUX_ROLE[role] || 9)); }

/* textes du noyau (les textes de l'administration sont dans socle/i18n.js) */
Object.assign(I18N.fr, {
  'apropos.desc': 'Inventaire des disques USB, cartes SD et partages de NAS, de leur contenu, et étiquettes à QR code. Logos de la page Ports : Simple Icons (CC0) ; les noms et logos cités sont des marques de leurs propriétaires respectifs.',
  'cnx.tagline': 'Retrouvez sur quel disque dort chaque fichier : inventaire des disques USB, cartes SD et partages de NAS, recherche, étiquettes.',
  'cnx.f_inventaire': 'Inventaire des disques et cartes SD',
  'cnx.f_recherche': 'Recherche de fichiers sur tous les disques et NAS',
  'cnx.f_etiquettes': 'Étiquettes à QR code (Niimbot, Brother)',
  'cnx.f_scanner': 'Scanners Linux et Windows en lecture seule',
  'api.session': 'Session expirée : reconnectez-vous.',
  'copie.ok': 'Copié dans le presse-papiers.',
  'copie.ko': 'Copie impossible : {e}',
  'unite.j': 'j',
  'unite.octet.0': 'o', 'unite.octet.1': 'Ko', 'unite.octet.2': 'Mo', 'unite.octet.3': 'Go', 'unite.octet.4': 'To',
  'rel.passe': 'il y a {d}',
  'rel.futur': 'dans {d}',
  'jetons.ajouter': 'Ajouter…',
  'jetons.retirer': 'Retirer {v}',
  'http.erreur': 'Erreur {s} : {lib}',
  'http.400': 'requête invalide', 'http.401': 'non authentifié', 'http.403': 'accès refusé', 'http.404': 'introuvable',
  'http.409': 'conflit', 'http.422': 'données refusées', 'http.429': 'trop d’essais', 'http.500': 'erreur du serveur',
  'http.502': 'passerelle en erreur', 'http.503': 'service indisponible', 'http.504': 'délai dépassé', 'http.autre': 'erreur',
  'reglages.titre': 'Réglages',
  'reglages.alertes': 'Règle d’alerte',
  'reglages.scan_jours': 'Alerter quand un disque ou un NAS n’a pas été relu depuis (jours, 0 = jamais)',
  'reglages.scan_note': 'Évaluée chaque minute. L’envoi des e-mails se règle dans Administration › Alertes ; l’import des scanners désactivé (KISK_TOKEN vide) est toujours signalé.',
  'reglages.err': 'Indiquez un nombre entier de jours entre 0 et 3 650.',
  'reglages.ok': 'Réglages enregistrés.',
  'reglages.instance': 'Instance',
  'reglages.url': 'Adresse publique (KISK_URL, QR codes des étiquettes)',
  'reglages.version': 'Version',
  'reglages.env': 'Réglée par la variable du conteneur, pas depuis l’interface.',
});
Object.assign(I18N.en, {
  'apropos.desc': 'Inventory of USB disks, SD cards and NAS shares, of their content, and QR-code labels. Ports page logos: Simple Icons (CC0); names and logos shown are trademarks of their respective owners.',
  'cnx.tagline': 'Find which disk holds each file: inventory of USB disks, SD cards and NAS shares, search, labels.',
  'cnx.f_inventaire': 'Inventory of disks and SD cards',
  'cnx.f_recherche': 'File search across every disk and NAS',
  'cnx.f_etiquettes': 'QR-code labels (Niimbot, Brother)',
  'cnx.f_scanner': 'Read-only Linux and Windows scanners',
  'api.session': 'Session expired: sign in again.',
  'copie.ok': 'Copied to clipboard.',
  'copie.ko': 'Copy failed: {e}',
  'unite.j': 'd',
  'unite.octet.0': 'B', 'unite.octet.1': 'KB', 'unite.octet.2': 'MB', 'unite.octet.3': 'GB', 'unite.octet.4': 'TB',
  'rel.passe': '{d} ago',
  'rel.futur': 'in {d}',
  'jetons.ajouter': 'Add…',
  'jetons.retirer': 'Remove {v}',
  'http.erreur': 'Error {s}: {lib}',
  'http.400': 'bad request', 'http.401': 'not authenticated', 'http.403': 'access denied', 'http.404': 'not found',
  'http.409': 'conflict', 'http.422': 'data rejected', 'http.429': 'too many attempts', 'http.500': 'server error',
  'http.502': 'bad gateway', 'http.503': 'service unavailable', 'http.504': 'timeout', 'http.autre': 'error',
  'reglages.titre': 'Settings',
  'reglages.alertes': 'Alert rule',
  'reglages.scan_jours': 'Alert when a disk or NAS has not been read again for (days, 0 = never)',
  'reglages.scan_note': 'Evaluated every minute. E-mail delivery is set in Administration › Alerts; a disabled scanner import (empty KISK_TOKEN) is always reported.',
  'reglages.err': 'Enter a whole number of days between 0 and 3,650.',
  'reglages.ok': 'Settings saved.',
  'reglages.instance': 'Instance',
  'reglages.url': 'Public address (KISK_URL, label QR codes)',
  'reglages.version': 'Version',
  'reglages.env': 'Set by the container variable, not from the interface.',
});

/* clé du socle (I18N) ou, à défaut, texte français de kisk traduit par i18n.js */
function t(cle, params) {
  const d = I18N[LANGUE] || I18N.en;
  if (Object.prototype.hasOwnProperty.call(d, cle) || Object.prototype.hasOwnProperty.call(I18N.en, cle)) {
    const s = d[cle] !== undefined ? d[cle] : I18N.en[cle];
    return params ? s.replace(/\{(\w+)\}/g, (m, k) => (params[k] !== undefined && params[k] !== null ? String(params[k]) : m)) : s;
  }
  return window.KISK_I18N.t(cle, params);
}
/* pluriel des clés du socle : clé.1 (fr : 0 et 1 ; en : 1) ou clé.n */
function tn(cle, n, params) {
  const un = LANGUE === 'fr' ? Math.abs(n) < 2 : n === 1;
  return t(`${cle}.${un ? '1' : 'n'}`, params);
}
function esc(v) {
  return String(v === null || v === undefined ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function nf(n) { return window.KISK_I18N.nfmt(n); }
function octets(n) {
  if (n === null || n === undefined) return '—';
  const u = [0, 1, 2, 3, 4].map(i => t(`unite.octet.${i}`));
  let i = 0, v = Number(n);
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toLocaleString(window.KISK_I18N.LOCALE, { maximumFractionDigits: i === 0 ? 0 : 1 })} ${u[i]}`;
}
const p2 = n => String(n).padStart(2, '0');
function _date(iso) { if (!iso) return null; const d = new Date(iso); return Number.isNaN(d.getTime()) ? null : d; }
function fmtDateHeure(iso) {
  const d = _date(iso);
  if (!d) return '—';
  return `${p2(d.getDate())}/${p2(d.getMonth() + 1)}/${d.getFullYear()} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
}
function relatif(iso) {
  const d = _date(iso);
  if (!d) return '—';
  const s = Math.round((Date.now() - d.getTime()) / 1000), a = Math.abs(s), j = t('unite.j');
  let txt;
  if (a < 60) txt = `${a} s`;
  else if (a < 3600) txt = `${Math.floor(a / 60)} min`;
  else if (a < 86400) { const h = Math.floor(a / 3600), m = Math.floor((a % 3600) / 60); txt = m ? `${h} h ${m} min` : `${h} h`; }
  else { const nj = Math.floor(a / 86400), h = Math.floor((a % 86400) / 3600); txt = h ? `${nj} ${j} ${h} h` : `${nj} ${j}`; }
  return t(s < 0 ? 'rel.futur' : 'rel.passe', { d: txt });
}

/* toast de kisk (app.js) : toast(msg) ou toast(msg, true) pour une erreur */
function toast(msg, erreur = false) {
  if (window.KISK) window.KISK.toast(msg, erreur === true ? 'error' : (erreur || 'info'));
}
async function copier(texte) {
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(texte);
    else {
      const ta = document.createElement('textarea');
      ta.value = texte; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    toast(t('copie.ok'));
  } catch (e) { toast(t('copie.ko', { e: e.message }), true); }
}
function htmlChargement(txt = t('Chargement…')) {
  return `<div class="loading"><svg class="ico spin" aria-hidden="true"><use href="#i-refresh"/></svg>${esc(txt)}</div>`;
}
function htmlErreur(e) {
  return `<div class="erreur-carte" role="alert"><svg class="ico" aria-hidden="true"><use href="#i-alert"/></svg><span>${esc(e && e.message ? e.message : String(e))}</span></div>`;
}
function estAnnulation(e) { return e && e.name === 'AbortError'; }

/* ------------------------------------------------------------------ API (écrans du socle) */
class ErreurApi extends Error {
  constructor(msg, status, cle = null, data = null) { super(msg); this.status = status; this.cle = cle; this.data = data; }
}
function texteDetail(data, status) {
  if (data && typeof data === 'object' && data.detail !== undefined) {
    const d = data.detail;
    if (typeof d === 'string') return window.KISK_I18N.trErr(d);
    if (Array.isArray(d)) return d.map(x => (x && x.msg) ? `${(x.loc || []).filter(p => p !== 'query' && p !== 'body').join('.')} : ${x.msg}` : String(x)).join(' ; ');
    return JSON.stringify(d);
  }
  const connus = [400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 504];
  return t('http.erreur', { s: status, lib: t(connus.includes(status) ? `http.${status}` : 'http.autre') });
}
/* Un 401 « auth.requis » (pas ou plus de session) renvoie à la connexion ; les autres 401 (code TOTP faux,
   ré-authentification « auth.reauth »…) sont des réponses à afficher. opts.publique : route de connexion ou
   d'assistant ; opts.brut : rend la Response (téléchargement d'un fichier). */
async function api(chemin, opts = {}) {
  const methode = (opts.method || 'GET').toUpperCase();
  const o = { method: methode, credentials: 'same-origin', headers: { Accept: 'application/json', 'X-Langue': LANGUE }, signal: opts.signal };
  if (methode !== 'GET') {
    o.headers['X-Requested-With'] = 'kisk';
    if (opts.body !== undefined) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(opts.body); }
  }
  let r;
  try { r = await fetch(chemin, o); }
  catch (e) {
    if (e.name === 'AbortError') throw e;
    throw new ErreurApi(t('api.injoignable'), 0);
  }
  if (opts.brut && r.ok) return r;
  const ct = r.headers.get('content-type') || '';
  let data = null;
  try { data = ct.includes('json') ? await r.json() : await r.text(); } catch (e) { if (e.name === 'AbortError') throw e; data = null; }
  const cle = data && typeof data === 'object' ? data.key || null : null;
  if (r.status === 401 && !opts.publique && (!cle || cle === 'auth.requis')) {
    if (window.KISK) window.KISK.sessionPerdue();
    throw new ErreurApi(t('api.session'), 401, cle);
  }
  if (!r.ok) throw new ErreurApi(texteDetail(data, r.status), r.status, cle, data);
  return data;
}

/* ------------------------------------------------------------------ champ à jetons (groupes Keycloak / AD) */
let _idListe = 0;
/* opts : { valeurs: [], suggestions: Promise<string[]> | null, choix: string[] | null, titre, id, placeholder, surChangement } */
function champJetons(opts) {
  const valeurs = [...opts.valeurs];
  const boite = document.createElement('div');
  boite.className = 'jetons';
  boite.title = opts.titre || '';
  let saisie;
  if (opts.choix) {
    saisie = document.createElement('select');
    const o0 = document.createElement('option');
    o0.value = ''; o0.textContent = opts.vide || t('jetons.ajouter');
    saisie.appendChild(o0);
    opts.choix.forEach(c => { const o = document.createElement('option'); o.value = c; o.textContent = c; saisie.appendChild(o); });
    saisie.addEventListener('change', () => { ajouter(saisie.value); saisie.value = ''; });
  } else {
    saisie = document.createElement('input');
    saisie.type = 'text';
    saisie.autocomplete = 'off';
    saisie.spellcheck = false;
    const idl = `liste-jetons-${++_idListe}`;
    saisie.setAttribute('list', idl);
    const dl = document.createElement('datalist');
    dl.id = idl;
    boite.appendChild(dl);
    if (opts.suggestions) opts.suggestions.then(liste => {
      liste.forEach(v => { const o = document.createElement('option'); o.value = v; dl.appendChild(o); });
    });
    saisie.addEventListener('keydown', e => {
      if ((e.key === 'Enter' || e.key === ',') && saisie.value.trim()) { e.preventDefault(); ajouter(saisie.value); saisie.value = ''; }
      else if (e.key === 'Backspace' && !saisie.value && valeurs.length) { valeurs.pop(); dessiner(); if (opts.surChangement) opts.surChangement(); }
    });
    saisie.addEventListener('change', () => { if (saisie.value.trim()) { ajouter(saisie.value); saisie.value = ''; } });
  }
  saisie.setAttribute('aria-label', opts.titre || '');
  if (opts.id) saisie.id = opts.id;
  if (opts.placeholder && saisie.tagName === 'INPUT') saisie.placeholder = opts.placeholder;
  boite.appendChild(saisie);
  boite.addEventListener('click', e => { if (e.target === boite) saisie.focus(); });

  function ajouter(v) {
    v = String(v || '').trim().replace(/,$/, '');
    if (v && !valeurs.includes(v)) { valeurs.push(v); dessiner(); if (opts.surChangement) opts.surChangement(); }
  }
  function dessiner() {
    $$('.jeton', boite).forEach(j => j.remove());
    valeurs.forEach((v, i) => {
      const j = document.createElement('span');
      j.className = 'jeton';
      const lib = document.createElement('span'); lib.textContent = v; lib.title = v;
      const x = document.createElement('button'); x.type = 'button'; x.textContent = '×'; x.title = t('jetons.retirer', { v });
      x.addEventListener('click', ev => { ev.stopPropagation(); valeurs.splice(i, 1); dessiner(); if (opts.surChangement) opts.surChangement(); });
      j.append(lib, x);
      boite.insertBefore(j, saisie);
    });
  }
  dessiner();
  return {
    el: boite,
    valeurs() { if (saisie.tagName === 'INPUT' && saisie.value.trim()) { ajouter(saisie.value); saisie.value = ''; } return [...valeurs]; },
  };
}
