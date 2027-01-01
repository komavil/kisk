// SPDX-License-Identifier: AGPL-3.0-or-later
/* ==========================================================================
   kisk — SPA vanilla-JS (aucun framework, aucune dépendance externe).
   Routage par hash : #/  #/disques  #/disques/{id}?tab=&partition=&path=&sel=  #/recherche?q=
                      #/etiquettes?ids=1,2,5-12 (5-12 : partage 12 du NAS 5)  #/scanner ; #/nas #/nas/{id} (nas.js) ; Administration (socle § 3.2) : #/access #/settings #/system
                      #/updates #/config #/alerts #/audit #/ports #/about (ancres 1.x #/reglages -> #/access).
   Accès (socle/socle.js) : au démarrage GET /api/v1/auth/methods → assistant de premier démarrage, écran de
   connexion ou appli ; un 401 en cours de route ramène à la connexion puis à la même ancre (QR des étiquettes
   compris). Rôles : lecture (consultation seule), opérateur (+ fiche d'un disque), administrateur (+ suppression,
   administration).
   Contrat d'API : kisk/docs/api.md. Tout texte venant de l'API passe par des nœuds texte
   (h() → textContent) : jamais d'innerHTML avec des données.
   ========================================================================== */
'use strict';
(() => {

/* ------------------------------------------------------------------ administration commune (socle/socle.js) */
window.SOCLE = {
  appli: 'kisk',
  accueil: '#/',
  marque: (grand) => `<span class="brand marque${grand ? ' marque-lg' : ''}"><img class="logo-s" src="/logo.svg" alt="" width="30" height="30"><img class="logo-c" src="/logo-clair.svg" alt="" width="30" height="30"><span class="word">k<b>isk</b></span></span>`,
  get fonctions() {
    const ic = (n) => `<svg class="ico" aria-hidden="true"><use href="#i-${n}"/></svg>`;
    return [['disks', 'cnx.f_inventaire'], ['search', 'cnx.f_recherche'], ['printer', 'cnx.f_etiquettes'], ['scan', 'cnx.f_scanner']]
      .map(([i, k]) => `${ic(i)}${esc(window.t(k))}`);
  },
};

/* ------------------------------------------------------------------ état global */
const K = {
  disks: null,          // liste /api/v1/disks (cache, rafraîchie à la demande)
  tags: [],
  config: null,
  moi: null,            // identité connectée (/api/v1/auth/methods → connecte) : utilisateur, role, methode
  view: null, viewKey: '', seq: 0,
  sel: new Set(readLS('kisk.sel', []).map(Number).filter(Boolean)),
};

/* ------------------------------------------------------------------ utilitaires DOM */
const SVGNS = 'http://www.w3.org/2000/svg';
const PROPS = new Set(['value', 'checked', 'selected', 'disabled', 'indeterminate', 'hidden', 'type', 'name', 'min', 'max', 'step', 'placeholder', 'title', 'rows', 'htmlFor']);
/* Texte venu d'un tiers (noms de fichiers, de partages, commentaires, messages) : caractères de contrôle, invisibles et
   d'inversion bidirectionnelle montrés par leur code (« photo[U+202E]gpj.exe ») au lieu de changer ce qu'on lit.
   Appliqué par h() à tout nœud texte et aux attributs lus par l'utilisateur ; nomSur() : une seule ligne en plus. */
// eslint-disable-next-line no-control-regex
const INVISIBLES = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u061c\u200b\u200e\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g;
const codeCar = (c) => '[U+' + c.charCodeAt(0).toString(16).toUpperCase().padStart(4, '0') + ']';
function lisible(v) { return String(v).replace(INVISIBLES, codeCar); }
function nomSur(v) { return lisible(v == null ? '' : v).replace(/[\t\n\r]/g, codeCar); }
const bdi = (v) => h('bdi', null, nomSur(v));
const LUS = new Set(['title', 'aria-label', 'placeholder', 'alt']);
function setAttrs(el, attrs) {
  if (!attrs) return;
  for (let [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (LUS.has(k)) v = lisible(v);
    if (k === 'style' && typeof v === 'object') { for (const [p, sv] of Object.entries(v)) { if (sv != null) el.style.setProperty(p, sv); } }
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (PROPS.has(k) && !(el instanceof SVGElement)) el[k] = v;
    else el.setAttribute(k, v === true ? '' : String(v));
  }
}
function append(el, kids) {
  for (const k of kids) {
    if (k == null || k === false || k === true) continue;
    if (Array.isArray(k)) append(el, k);
    else if (k instanceof Node) el.appendChild(k);
    else el.appendChild(document.createTextNode(lisible(k)));
  }
}
function put(el, ...kids) { el.textContent = ''; append(el, kids); return el; }
function h(tag, attrs, ...kids) { const el = document.createElement(tag); setAttrs(el, attrs); append(el, kids); return el; }
function s(tag, attrs, ...kids) { const el = document.createElementNS(SVGNS, tag); setAttrs(el, attrs); append(el, kids); return el; }
function icon(name, cls) { return s('svg', { class: 'ico' + (cls ? ' ' + cls : ''), 'aria-hidden': 'true' }, s('use', { href: '#i-' + name })); }
const $ = (sel, root = document) => root.querySelector(sel);

function readLS(k, def) { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? def : v; } catch { return def; } }
function writeLS(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* stockage plein ou interdit : sans effet */ } }

/* ------------------------------------------------------------------ langue et formats (i18n.js, chargé avant) */
const { LOCALE, t, tp, plural, trErr, nfmt, fmtNum, fmtBytes, fmtCap, fmtDate, fmtDay, fmtAgo, fmtDur, fmtPct } = window.KISK_I18N;
function pct(used, size) { if (!size || used == null) return null; return Math.max(0, Math.min(100, used / size * 100)); }
function bar(p, cls) {
  const lvl = p == null ? '' : p >= 90 ? ' danger' : p >= 80 ? ' warn' : '';
  return h('span', { class: 'bar' + (cls ? ' ' + cls : '') }, h('span', { class: 'bar-fill' + lvl, style: { width: (p || 0) + '%' } }));
}
function safeColor(c) { return typeof c === 'string' && /^#[0-9a-fA-F]{3,8}$/.test(c) ? c : null; }

/* ------------------------------------------------------------------ référentiels */
/* libellés traduits à la définition : la langue est fixe pour la vie de la page (changement = rechargement) */
const KINDS = {
  hdd: { l: t('Disque dur'), i: 'hdd' }, ssd: { l: 'SSD', i: 'ssd' }, cle: { l: t('Clé USB'), i: 'usb' },
  sd: { l: t('Carte SD'), i: 'sd' }, autre: { l: t('Autre'), i: 'drive' }, nas: { l: 'NAS', i: 'nas' },
};
const kindOf = (k) => KINDS[k] || KINDS.autre;
const estNas = (d) => !!d && d.kind === 'nas';
/* fiche d'un support : un NAS a la sienne (nas.js), avec ses partages */
const hrefSupport = (d) => (estNas(d) ? '#/nas/' : '#/disques/') + d.id;
const disquesSeuls = () => (K.disks || []).filter((d) => !estNas(d));
const TRANSPORTS = { nas: t('Réseau'), usb: 'USB', mmc: t('Carte SD (MMC)'), autre: t('Autre') };
const CATS = {
  photo: { l: t('Photos'), i: 'photo', c: 'var(--cat-photo)' }, video: { l: t('Vidéos'), i: 'video', c: 'var(--cat-video)' },
  audio: { l: 'Audio', i: 'audio', c: 'var(--cat-audio)' }, document: { l: t('Documents'), i: 'document', c: 'var(--cat-document)' },
  archive: { l: t('Archives'), i: 'archive', c: 'var(--cat-archive)' }, code: { l: 'Code', i: 'code', c: 'var(--cat-code)' },
  'image-disque': { l: t('Images disque'), i: 'disc', c: 'var(--cat-image)' }, executable: { l: t('Exécutables'), i: 'exe', c: 'var(--cat-exe)' },
  autre: { l: t('Autres'), i: 'file', c: 'var(--cat-autre)' },
};
const catOf = (c) => CATS[c] || CATS.autre;
const COLORS = ['#e5463a', '#f0a03c', '#e5c24f', '#7cc142', '#2fb79d', '#3d9bd6', '#3b5bdb', '#8e6bd9', '#e85aa8', '#7a5a43', '#6b7a85', '#111111'];

/* ------------------------------------------------------------------ API */
/* detail : message du serveur dans la langue de l'interface ; brut : message d'origine (français) du serveur */
class ApiError extends Error { constructor(msg, status, detail, brut) { super(msg); this.status = status; this.detail = detail == null ? msg : detail; this.brut = brut == null ? this.detail : brut; } }
function estAdmin() { return aLeRole('admin'); }          // noyau.js : reader ⊂ operator ⊂ admin
function peutModifier() { return aLeRole('operator'); }   // fiche d'un disque : opérateur et plus
let inflight = 0;
function busy(d) { inflight = Math.max(0, inflight + d); $('#busy').hidden = inflight === 0; }
async function api(path, opts = {}) {
  if (!opts.silencieux) busy(+1);                       // suivi périodique : pas de barre d'activité
  try {
    // X-Langue : le serveur rédige les messages du socle ({detail, key}) dans la langue de l'interface
    const init = { method: opts.method || 'GET', headers: { Accept: 'application/json', 'X-Langue': window.KISK_I18N.LANGUE }, credentials: 'same-origin' };
    // anti-CSRF : le serveur refuse toute écriture sans cet en-tête (un formulaire tiers ne peut pas le poser)
    if (init.method !== 'GET') init.headers['X-Requested-With'] = 'kisk';
    if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    let r;
    try { r = await fetch(path, init); }
    catch (e) { throw new ApiError(t('Serveur kisk injoignable ({e})', { e: e.message }), 0); }
    const txt = await r.text();
    let data = null;
    if (txt) { try { data = JSON.parse(txt); } catch { data = txt; } }
    const cle = data && typeof data === 'object' ? data.key || null : null;
    if (r.status === 401 && !opts.publique && (!cle || cle === 'auth.requis')) {
      sessionPerdue();   // retour à l'écran de connexion, l'ancre courante est conservée
      throw new ApiError(t('Session expirée : reconnectez-vous.'), 401);
    }
    if (!r.ok) {
      let brut = r.status + ' ' + (r.statusText || t('Erreur'));
      // validation pydantic : liste de {loc, msg} (messages en anglais) ; sinon texte du serveur, en français
      if (data && data.detail) brut = Array.isArray(data.detail) ? data.detail.map((d) => (d.loc ? d.loc.slice(-1)[0] + t(' : ') : '') + d.msg).join(' ; ') : String(data.detail);
      const msg = trErr(brut);
      throw Object.assign(new ApiError(msg + ' — ' + init.method + ' ' + path.split('?')[0], r.status, msg, brut), { cle });
    }
    return data;
  } finally { if (!opts.silencieux) busy(-1); }
}
async function loadDisks(force) {
  if (!K.disks || force) {
    K.disks = await api('/api/v1/disks');
    renderNavDisks();
  }
  return K.disks;
}
function diskById(id) { return (K.disks || []).find((d) => d.id === Number(id)); }

/* QR : le SVG du serveur peut arriver sans viewBox (taille fixe en px) et ne se redimensionnerait pas
   dans un <img>. On le récupère, on lui ajoute le viewBox si besoin et on le sert en data: (image inerte). */
const qrCache = new Map();
/* cle : « 5 » (support) ou « 5-12 » (partage 12 du NAS 5) */
function qrSrc(cle) { const [id, p] = String(cle).split('-'); return '/api/v1/disks/' + id + '/qr.svg' + (p ? '?partition=' + p : ''); }
function qrUrl(id) {
  if (!qrCache.has(id)) {
    qrCache.set(id, (async () => {
      const src = qrSrc(id);
      try {
        const r = await fetch(src);
        if (!r.ok) throw new Error(r.status);
        const txt = await r.text();
        const doc = new DOMParser().parseFromString(txt, 'image/svg+xml');
        const root = doc.documentElement;
        if (!root || root.nodeName !== 'svg') throw new Error('svg invalide');
        if (!root.getAttribute('viewBox')) {
          const w = parseFloat(root.getAttribute('width')), hh = parseFloat(root.getAttribute('height'));
          if (w && hh) root.setAttribute('viewBox', '0 0 ' + w + ' ' + hh);
        }
        root.setAttribute('width', '100%'); root.setAttribute('height', '100%');
        root.setAttribute('shape-rendering', 'crispEdges');
        // data: (et non blob:) : la CSP du serveur autorise img-src 'self' data:
        return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(root));
      } catch { return src; }
    })());
  }
  return qrCache.get(id);
}

/* ------------------------------------------------------------------ toasts, modale, blocs d'état */
function toast(msg, type = 'info', title) {
  const box = $('#toasts');
  const ico = type === 'ok' ? 'check' : type === 'error' ? 'alert' : 'info';
  const el = h('div', { class: 'toast toast-' + type, role: type === 'error' ? 'alert' : 'status' },
    icon(ico), h('div', { class: 't-body' }, title ? h('div', { class: 't-title' }, title) : null, msg),
    h('button', { class: 't-x', type: 'button', title: t('Fermer'), 'aria-label': t('Fermer'), onclick: () => close() }, icon('x', 'ico-sm')));
  box.appendChild(el);
  let done = false;
  function close() { if (done) return; done = true; el.classList.add('out'); setTimeout(() => el.remove(), 260); }
  setTimeout(close, type === 'error' ? 10000 : 4500);
}
function toastErr(e, title) { if (e && e.status === 401 && sessionExpiree) return; /* la connexion s'affiche déjà */ toast(e && e.message ? e.message : String(e), 'error', title || t('Erreur')); }

function confirmBox({ title, body, ok = t('Confirmer'), danger = false, ico = 'trash' }) {
  return new Promise((resolve) => {
    const root = $('#modal-root'), avant = document.activeElement;
    const done = (v) => { document.removeEventListener('keydown', onKey); put(root, ); if (avant && avant.isConnected) avant.focus(); resolve(v); };
    const onKey = (e) => {
      if (e.key === 'Escape') { done(false); return; }
      if (e.key !== 'Tab') return;                       // le focus reste dans la fenêtre
      const b = [...root.querySelectorAll('button')], i = b.indexOf(document.activeElement);
      e.preventDefault(); b[(i + (e.shiftKey ? b.length - 1 : 1)) % b.length].focus();
    };
    const okBtn = h('button', { class: 'btn ' + (danger ? 'btn-danger-fill' : 'btn-primary'), type: 'button', onclick: () => done(true) }, danger ? icon(ico) : null, ok);
    const bg = h('div', { class: 'modal-bg', onclick: (e) => { if (e.target === bg) done(false); } },
      h('div', { class: 'modal' + (danger ? ' danger' : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
        h('div', { class: 'modal-head' }, danger ? icon('alert') : null, h('h3', null, title)),
        h('div', { class: 'modal-body' }, body),
        h('div', { class: 'modal-foot' }, h('button', { class: 'btn btn-ghost', type: 'button', onclick: () => done(false) }, t('Annuler')), okBtn)));
    put(root, bg);
    document.addEventListener('keydown', onKey);
    okBtn.focus();
  });
}
function loadingBlock(txt) { return h('div', { class: 'loading' }, icon('refresh', 'spin'), txt || t('Chargement…')); }
function emptyBlock({ ico = 'info', title, text, actions, small, err }) {
  return h('div', { class: 'empty' + (small ? ' empty-sm' : '') + (err ? ' empty-err' : '') },
    h('div', { class: 'empty-ico' }, icon(ico)), h('h3', null, title), text ? h('p', null, text) : null,
    actions ? h('div', { class: 'btn-row' }, actions) : null);
}
function noDiskBlock() {
  return emptyBlock({ ico: 'disks', title: t('Aucun disque'),
    text: t('Branchez un disque USB ou une carte SD et lancez le scanner : le disque apparaîtra ici avec son code KD-xxxx et tout son contenu.'),
    actions: [h('a', { class: 'btn btn-primary', href: '#/scanner' }, icon('scan'), t('Lancer le scanner'))] });
}
function errorBlock(e, retry) {
  return h('div', { class: 'page' }, h('div', { class: 'card' }, emptyBlock({ ico: 'alert', err: true, title: t('Impossible de charger la page'),
    text: e && e.message ? e.message : String(e),
    actions: [h('button', { class: 'btn', type: 'button', onclick: retry || (() => route(true)) }, icon('refresh'), t('Réessayer'))] })));
}
function card(title, ico, body, opts = {}) {
  return h('section', { class: 'card' + (opts.cls ? ' ' + opts.cls : '') },
    h('div', { class: 'card-head' }, ico ? icon(ico) : null, h('h2', { class: 'card-title' }, title, opts.small ? h('small', null, opts.small) : null), opts.actions || null),
    h('div', { class: 'card-body' + (opts.flush ? ' flush' : '') }, body));
}
function pageHead(title, sub, actions, crumbs) {
  return h('div', { class: 'ph' },
    h('div', { class: 'ph-txt' }, crumbs ? h('div', { class: 'crumbs' }, crumbs) : null, h('h1', null, title), sub ? h('div', { class: 'sub' }, sub) : null),
    actions ? h('div', { class: 'ph-actions' }, actions) : null);
}
function codeChip(d, href) {
  const c = safeColor(d.color);
  return h(href ? 'a' : 'span', { class: 'code-chip', href, style: c ? { '--dc': c } : null, title: d.name || '' }, d.code || d.disk_code);
}

/* ------------------------------------------------------------------ sélection de disques (étiquettes) */
function saveSel() {
  writeLS('kisk.sel', [...K.sel]);
  const n = K.sel.size, b = $('#tb-sel');
  b.hidden = n === 0; b.textContent = String(n);
  const href = '#/etiquettes' + (n ? '?ids=' + [...K.sel].join(',') : '');
  $('#tb-labels').setAttribute('href', href); $('#nav-labels').setAttribute('href', href);
}
function labelsHref(ids) { return '#/etiquettes?ids=' + ids.join(','); }

/* ------------------------------------------------------------------ navigation latérale */
function setNav(nav, diskId) {
  document.querySelectorAll('.nav-item').forEach((a) => a.classList.toggle('active', (a.dataset.nav || a.dataset.route) === nav && !diskId));
  document.querySelectorAll('.nav-disk').forEach((a) => a.classList.toggle('active', Number(a.dataset.id) === diskId));
  document.body.classList.remove('nav-open'); $('#nav-scrim').hidden = true;
}
function renderNavDisks() {
  const box = $('#nav-disks');
  const list = disquesSeuls(), nas = (K.disks || []).filter(estNas);
  $('#nav-count').textContent = list.length ? String(list.length) : '';
  $('#nav-nas-count').textContent = nas.length ? String(nas.length) : '';
  $('#nav-nas-groupe').hidden = !nas.length;
  const lien = (d) => {
    const c = safeColor(d.color);
    return h('a', { class: 'nav-disk', href: hrefSupport(d), dataset: { id: d.id }, title: d.code + ' — ' + (d.name || '') },
      h('span', { class: 'nd-dot', style: c ? { background: c } : null }), h('span', { class: 'nd-code' }, d.code), h('span', { class: 'nd-name' }, d.name || d.model || ''));
  };
  put($('#nav-nas'), ...nas.map(lien));
  put(box, ...(list.length ? list.map(lien) : [h('div', { class: 'nav-empty' }, t('Aucun disque pour l’instant.'))]));
  const cur = parseHash(); const m = cur.path.match(/^\/(?:disques|nas)\/(\d+)/);
  if (m) setNav('disques', Number(m[1]));
}

/* ------------------------------------------------------------------ routeur */
function parseHash() {
  const raw = location.hash.replace(/^#/, '') || '/';
  const qi = raw.indexOf('?');
  return { path: qi < 0 ? raw : raw.slice(0, qi), qs: new URLSearchParams(qi < 0 ? '' : raw.slice(qi + 1)) };
}
function buildHash(path, params) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) if (v != null && v !== '' && v !== false) qs.set(k, v);
  const q = qs.toString();
  return '#' + path + (q ? '?' + q : '');
}
function replaceHash(hash) { history.replaceState(null, '', hash); }
const ROUTES = [
  [/^\/?$/, viewDashboard, 'dash'],
  [/^\/disques\/?$/, viewDisks, 'disques'],
  [/^\/disques\/(\d+)\/?$/, viewDisk, 'disques'],
  [/^\/recherche\/?$/, viewSearch, 'recherche'],
  [/^\/etiquettes\/?$/, viewLabels, 'etiquettes'],
  [/^\/scanner\/?$/, viewScanner, 'scanner'],
  [/^\/settings\/?$/, viewSettings, 'settings'],
  [/^\/ports\/?$/, viewPorts, 'ports'],
  ...Object.keys(SOCLE_ECRANS).map((k) => [new RegExp('^\\/' + k + '\\/?$'), vueSocle(k), k]),
];
const ANCIENNES = { '/reglages': '#/access', '/a-propos': '#/about' };   // ancres 1.x
/* ------------------------------------------------------------------ Administration › Ports (#/ports)
   Composant commun Ports v2 (ports-view.js, PortsView.render) sur les données générées par tools/docs/schema-ports.py
   (ports-data.js, window.PORTS_DATA) : un schéma par façon de déployer (onglets), tableau 3 colonnes, bouton Copier.
   Langue = celle de l'interface ; thème = data-theme de <html> (suivi en direct, sélecteur Auto / Clair / Sombre). */
async function viewPorts() {
  if (!window.PORTS_DATA || !window.PortsView) throw new Error(t('Données des ports absentes (ports-data.js).'));
  const lang = window.KISK_I18N.LANGUE === 'en' ? 'en' : 'fr';
  const zone = h('div', { class: 'card ports-vue' });
  const page = h('div', { class: 'page ports-page' }, pageHead(t('Ports')), zone);
  const theme = () => (document.documentElement.getAttribute('data-theme') === 'clair' ? 'light' : 'dark');
  let courant = theme();
  window.PortsView.render(zone, window.PORTS_DATA, lang, courant, { appliance: surAppliance() });
  const obs = new MutationObserver(() => {
    if (theme() !== courant) { courant = theme(); window.PortsView.render(zone, window.PORTS_DATA, lang, courant, { appliance: surAppliance() }); }
  });
  obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  return { node: page, title: t('Ports'), destroy: () => obs.disconnect() };
}
async function route(force) {
  if (document.body.classList.contains('mode-plein')) return;   // connexion ou assistant affiché
  const { path, qs } = parseHash();
  if (ANCIENNES[path.replace(/\/$/, '')]) { replaceHash(ANCIENNES[path.replace(/\/$/, '')]); return route(true); }
  if (path === '/settings' && !estAdmin()) { replaceHash('#/'); return route(true); }
  const main = $('#main');
  for (const [re, fn, nav] of ROUTES) {
    const m = path.match(re);
    if (!m) continue;
    const key = nav + ':' + fn.name + ':' + (m[1] || '');
    setNav(nav, m[1] ? Number(m[1]) : null);
    if (!force && K.view && K.viewKey === key && K.view.update) { K.view.update(qs); return; }
    if (K.view && K.view.destroy) K.view.destroy();
    K.view = null; K.viewKey = key;
    const token = ++K.seq;
    put(main, loadingBlock());
    try {
      const v = await fn(m, qs);
      if (token !== K.seq) return;
      K.view = v;
      put(main, v.node);
      document.title = (v.title ? nomSur(v.title) + ' — ' : '') + 'kisk';
      if (v.mounted) v.mounted();
      window.scrollTo(0, 0);
    } catch (e) {
      if (token !== K.seq || e.status === 401) return;
      put(main, errorBlock(e)); toastErr(e, t('Chargement impossible'));
    }
    return;
  }
  K.view = null; K.viewKey = '';
  put(main, h('div', { class: 'page' }, h('div', { class: 'card' }, emptyBlock({ ico: 'alert', title: t('Page introuvable'),
    text: t('L’adresse « #{p} » ne correspond à aucun écran.', { p: path }), actions: [h('a', { class: 'btn', href: '#/' }, t('Tableau de bord'))] }))));
}

/* ------------------------------------------------------------------ graphique en barres horizontales (SVG maison) */
function catBars(categories, opts = {}) {
  const rows = (categories || []).filter((c) => c.bytes > 0 || c.count > 0).sort((a, b) => b.bytes - a.bytes);
  if (!rows.length) return emptyBlock({ ico: 'pie', title: t('Aucune donnée'), text: t('Pas encore de fichier indexé.'), small: true });
  const total = rows.reduce((acc, c) => acc + (c.bytes || 0), 0) || 1;
  const max = Math.max(...rows.map((c) => c.bytes || 0)) || 1;
  const RH = 42;
  const svg = s('svg', { class: 'hbars', height: rows.length * RH, role: 'img', 'aria-label': t('Répartition par catégorie') });
  rows.forEach((c, i) => {
    const y = i * RH, cat = catOf(c.category), w = Math.max(0.4, (c.bytes || 0) / max * 100);
    const p = (c.bytes || 0) / total * 100;
    svg.append(
      s('use', { href: '#i-' + cat.i, x: 0, y: y + 2, width: 16, height: 16, style: { color: cat.c, fill: 'none', stroke: cat.c, 'stroke-width': 1.6 } }),
      s('text', { x: 24, y: y + 15 }, cat.l, s('tspan', { class: 'hb-sub', dx: 8 }, plural(c.count || 0, 'fichier', 'fichiers'))),
      s('text', { x: '100%', y: y + 15, 'text-anchor': 'end' }, fmtBytes(c.bytes), s('tspan', { class: 'hb-sub', dx: 6 }, fmtPct(p))),
      s('rect', { class: 'hb-track', x: 0, y: y + 23, width: '100%', height: 8 }),
      s('rect', { x: 0, y: y + 23, width: w + '%', height: 8, style: { fill: cat.c } }, s('title', null, cat.l + t(' : ') + fmtBytes(c.bytes))));
  });
  return h('div', null, svg, opts.foot ? h('div', { class: 'legend-foot' }, opts.foot) : null);
}

/* ================================================================== 1. TABLEAU DE BORD */
async function viewDashboard() {
  const [st, disks] = await Promise.all([api('/api/v1/stats'), loadDisks(true)]);
  const page = h('div', { class: 'page' });
  page.append(pageHead(t('Tableau de bord'), t('Inventaire des disques USB, SSD, clés, cartes SD et partages de NAS, et de leur contenu.'),
    [h('a', { class: 'btn', href: '#/scanner' }, icon('scan'), t('Scanner un disque')), h('a', { class: 'btn btn-primary', href: '#/disques' }, icon('disks'), t('Voir les disques'))]));
  if (!st.disks && !disks.length) { page.append(h('div', { class: 'card' }, noDiskBlock())); return { node: page, title: t('Tableau de bord') }; }

  const kindTxt = (st.kinds || []).filter((k) => k.kind !== 'nas').sort((a, b) => b.count - a.count).map((k) => kindOf(k.kind).l + t(' : ') + k.count).join(' · ');
  const used = pct(st.bytes, st.capacity);
  page.append(h('div', { class: 'kpis' },
    kpi('disks', 'var(--acc)', t('Disques répertoriés'), nfmt(st.disks - (st.nas || 0)), kindTxt),
    st.nas ? kpi('nas', 'var(--cat-video)', t('NAS et partages'), [nfmt(st.nas), h('small', null, ' NAS')],
      h('a', { href: '#/nas' }, plural(st.shares, 'partage', 'partages') + ' · ' + plural(st.shares_inventoried, 'inventorié', 'inventoriés'))) : null,
    kpi('file', 'var(--cat-photo)', t('Fichiers indexés'), nfmt(st.files), plural(disks.reduce((acc, d) => acc + (d.dir_count || 0), 0), 'dossier', 'dossiers')),
    kpi('pie', 'var(--cyan)', t('Volume indexé / capacité'), [fmtBytes(st.bytes), h('small', null, ' / ' + fmtCap(st.capacity))], [bar(used, 'bar-lg'), h('div', null, t('{p} de la capacité totale', { p: fmtPct(used) }))]),
    kpi('clock', 'var(--cat-audio)', t('Dernier scan'), fmtAgo(st.last_scan), st.last_scan ? fmtDate(st.last_scan) : t('aucun scan'))));

  const top = disks.filter((d) => d.size).map((d) => ({ d, p: pct(d.used, d.size) })).sort((a, b) => b.p - a.p).slice(0, 7);
  const fillList = top.length ? h('div', null, top.map(({ d, p }) => h('div', { class: 'fill-row' },
    codeChip(d, hrefSupport(d)),
    h('div', { style: { 'min-width': 0 } }, h('a', { class: 'fr-name', href: hrefSupport(d), style: { display: 'block' } }, d.name || d.model), bar(p)),
    h('div', { class: 'fr-val' }, h('b', null, fmtPct(p)), h('div', null, fmtBytes(d.used) + ' / ' + fmtCap(d.size)))))) : emptyBlock({ title: t('Aucun disque'), small: true });

  const scans = st.recent_scans || [];
  const codeToDisk = new Map(disks.map((d) => [d.code, d]));
  const scanTbl = scans.length ? h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
    h('thead', null, h('tr', null, h('th', null, t('Date')), h('th', null, t('Support')), h('th', null, t('Hôte')), h('th', { class: 'r' }, t('Fichiers')), h('th', { class: 'r' }, t('Volume')), h('th', { class: 'r' }, t('Durée')))),
    h('tbody', null, scans.map((sc) => {
      const d = codeToDisk.get(sc.disk_code) || { code: sc.disk_code, name: sc.disk_name, id: sc.disk_id };
      const id = sc.disk_id || d.id;
      return h('tr', null, h('td', { class: 'nowrap', title: fmtDate(sc.at) }, fmtDate(sc.at), h('div', { class: 'muted' }, fmtAgo(sc.at))),
        h('td', null, h('div', { class: 'cell-name' }, codeChip(d, id ? hrefSupport({ id, kind: d.kind }) : null), h('span', { class: 'nm' }, sc.disk_name || d.name || ''))),
        h('td', null, icon('host', 'ico-sm'), ' ', sc.host || '—'),
        h('td', { class: 'r' }, nfmt(sc.file_count)), h('td', { class: 'r' }, fmtBytes(sc.bytes)), h('td', { class: 'r' }, fmtDur(sc.duration_s)));
    })))) : emptyBlock({ title: t('Aucun scan'), small: true });

  page.append(h('div', { class: 'grid' },
    card(t('Répartition par catégorie'), 'pie', catBars(st.categories, { foot: t('Volume des fichiers indexés, tous supports confondus.') })),
    card(t('Supports les plus remplis'), 'disks', fillList, { actions: h('a', { class: 'btn btn-sm btn-ghost', href: '#/disques' }, t('Tous les disques'), icon('chev-r')) })));
  page.append(card(t('Derniers scans'), 'history', scanTbl, { flush: true }));
  const tuile = h('div');
  tuile.innerHTML = htmlTuileSauvegarde();                 /* sauvegarde de l'application (socle) */
  page.append(tuile);
  remplirTuileSauvegarde(tuile.firstElementChild);
  return { node: page, title: t('Tableau de bord') };
}
function kpi(ico, color, label, value, sub) {
  return h('div', { class: 'kpi', style: { '--kc': color } }, icon(ico),
    h('div', { class: 'k-main' }, h('div', { class: 'k-lbl' }, label), h('div', { class: 'k-val' }, value), sub ? h('div', { class: 'k-sub' }, sub) : null));
}

/* ================================================================== 2. LISTE DES DISQUES */
async function viewDisks(m, qs) {
  const [tous, tags] = await Promise.all([loadDisks(true), api('/api/v1/tags').catch(() => [])]);
  const disks = tous.filter((d) => !estNas(d));          // les NAS ont leur page (#/nas)
  K.tags = tags || [];
  const st = { q: qs.get('q') || '', kind: qs.get('kind') || '', tag: qs.get('tag') || '', mode: readLS('kisk.view', 'cards') };
  const page = h('div', { class: 'page' });
  const totalCap = disks.reduce((t, d) => t + (d.size || 0), 0), totalUsed = disks.reduce((t, d) => t + (d.used || 0), 0);
  const printBtn = h('a', { class: 'btn btn-primary' }, icon('printer'), h('span'));
  page.append(pageHead(t('Disques'), disks.length ? plural(disks.length, 'disque', 'disques') + ' · ' + t('{cap} de capacité · {used} utilisés', { cap: fmtCap(totalCap), used: fmtBytes(totalUsed) }) : null,
    [h('a', { class: 'btn', href: '#/scanner' }, icon('scan'), t('Scanner un disque')), printBtn]));
  if (!disks.length) { page.append(h('div', { class: 'card' }, noDiskBlock())); return { node: page, title: t('Disques') }; }

  const qIn = h('input', { class: 'input', type: 'search', placeholder: t('Code, nom, modèle, série, emplacement…'), 'aria-label': t('Filtrer les disques'), value: st.q,
    oninput: () => { st.q = qIn.value; sync(); } });
  const kindChips = h('div', { class: 'chips', role: 'group', 'aria-label': t('Type') });
  const tagSel = h('select', { class: 'input', style: { width: '190px' }, onchange: () => { st.tag = tagSel.value; sync(); } },
    h('option', { value: '' }, t('Toutes les étiquettes (tags)')), K.tags.map((tg) => h('option', { value: tg, selected: tg === st.tag }, tg)));
  const modeChips = h('div', { class: 'chips' },
    h('button', { class: 'chip', type: 'button', title: t('Cartes'), 'aria-label': t('Cartes'), dataset: { m: 'cards' }, onclick: () => setMode('cards') }, icon('grid')),
    h('button', { class: 'chip', type: 'button', title: t('Tableau'), 'aria-label': t('Tableau'), dataset: { m: 'table' }, onclick: () => setMode('table') }, icon('list')));
  const selBar = h('div', { class: 'selbar' });
  const body = h('div');
  page.append(h('div', { class: 'toolbar' }, h('div', { class: 'search' }, icon('search'), qIn), kindChips, K.tags.length ? tagSel : null, h('div', { class: 'tb-spacer' }), modeChips), selBar, body);

  function setMode(mo) { st.mode = mo; writeLS('kisk.view', mo); render(); }
  function filtered() {
    const q = st.q.trim().toLowerCase();
    return disks.filter((d) => (!st.kind || d.kind === st.kind) && (!st.tag || (d.tags || []).includes(st.tag)) &&
      (!q || [d.code, d.name, d.vendor, d.model, d.serial, d.location, d.notes, d.last_host, ...(d.tags || [])].some((v) => v && String(v).toLowerCase().includes(q))));
  }
  function sync() { replaceHash(buildHash('/disques', { q: st.q, kind: st.kind, tag: st.tag })); render(); }
  function toggle(id, on) { if (on) K.sel.add(id); else K.sel.delete(id); saveSel(); render(); }
  function render() {
    const counts = {}; disks.forEach((d) => { counts[d.kind] = (counts[d.kind] || 0) + 1; });
    put(kindChips, 
      h('button', { class: 'chip' + (!st.kind ? ' on' : ''), type: 'button', onclick: () => { st.kind = ''; sync(); } }, t('Tous'), h('span', { class: 'n' }, disks.length)),
      ...Object.keys(KINDS).filter((k) => counts[k]).map((k) => h('button', { class: 'chip' + (st.kind === k ? ' on' : ''), type: 'button', onclick: () => { st.kind = st.kind === k ? '' : k; sync(); } },
        icon(kindOf(k).i), kindOf(k).l, h('span', { class: 'n' }, counts[k]))));
    modeChips.querySelectorAll('.chip').forEach((c) => c.classList.toggle('on', c.dataset.m === st.mode));
    const list = filtered();
    const selIds = [...K.sel].filter((id) => diskById(id));
    printBtn.lastChild.textContent = t('Imprimer les étiquettes') + (selIds.length ? ' (' + selIds.length + ')' : '');
    if (selIds.length) { printBtn.setAttribute('href', labelsHref(selIds)); printBtn.removeAttribute('aria-disabled'); printBtn.style.opacity = ''; printBtn.style.pointerEvents = ''; }
    else { printBtn.removeAttribute('href'); printBtn.setAttribute('aria-disabled', 'true'); printBtn.style.opacity = '.45'; printBtn.style.pointerEvents = 'none'; printBtn.title = t('Cochez des disques pour imprimer leurs étiquettes'); }
    const allOn = list.length > 0 && list.every((d) => K.sel.has(d.id));
    put(selBar, icon('select'),
      selIds.length ? h('span', null, h('b', null, plural(selIds.length, 'support sélectionné', 'supports sélectionnés')), t(' pour les étiquettes')) : h('span', null, t('Cochez des disques pour imprimer leurs étiquettes en une fois.')),
      h('button', { class: 'btn-link', type: 'button', onclick: () => { list.forEach((d) => allOn ? K.sel.delete(d.id) : K.sel.add(d.id)); saveSel(); render(); } }, allOn ? t('Tout désélectionner') : t('Tout sélectionner ({n})', { n: list.length })),
      selIds.length ? h('button', { class: 'btn-link', type: 'button', onclick: () => { K.sel.clear(); saveSel(); render(); } }, t('Vider la sélection')) : null,
      h('div', { class: 'tb-spacer' }),
      selIds.length ? h('a', { class: 'btn btn-sm btn-primary', href: labelsHref(selIds) }, icon('printer'), t('Imprimer les étiquettes')) : null);
    if (!list.length) { put(body, h('div', { class: 'card' }, emptyBlock({ ico: 'search', title: t('Aucun disque ne correspond'), text: t('Modifiez la recherche ou les filtres.'), small: true,
      actions: [h('button', { class: 'btn btn-sm', type: 'button', onclick: () => { st.q = ''; st.kind = ''; st.tag = ''; qIn.value = ''; tagSel.value = ''; sync(); } }, t('Effacer les filtres'))] }))); return; }
    put(body, st.mode === 'table' ? diskTable(list, toggle) : h('div', { class: 'dcards' }, list.map((d) => diskCard(d, toggle))));
  }
  render();
  return { node: page, title: t('Disques'), mounted: () => { if (st.q) qIn.focus(); } };
}
function diskCard(d, toggle) {
  const k = kindOf(d.kind), p = pct(d.used, d.size), c = safeColor(d.color), on = K.sel.has(d.id);
  const open = () => { location.hash = '#/disques/' + d.id; };
  return h('article', { class: 'dcard' + (on ? ' sel' : ''), style: c ? { '--dc': c } : null, onclick: (e) => { if (!e.target.closest('a,button,label,input')) open(); } },
    h('div', { class: 'dc-band' }),
    h('div', { class: 'dc-body' },
      h('div', { class: 'dc-top' }, s('svg', { class: 'ico dc-ico' }, s('use', { href: '#i-' + k.i })),
        h('div', null, h('div', { class: 'dc-code' }, d.code), h('span', { class: 'muted' }, k.l + ' · ' + fmtCap(d.size))),
        h('label', { class: 'check', title: t('Sélectionner pour les étiquettes') }, h('input', { type: 'checkbox', checked: on, 'aria-label': t('Sélectionner pour les étiquettes'), onchange: (e) => toggle(d.id, e.target.checked) }))),
      h('a', { class: 'dc-name', href: '#/disques/' + d.id, title: d.name || '' }, d.name || d.model || d.code),
      h('div', { class: 'dc-model' }, [d.vendor, d.model].filter(Boolean).join(' ') || '—', d.serial ? ' · S/N ' + d.serial : ''),
      h('div', { class: 'dc-fill' }, bar(p), h('div', { class: 'dc-fl' }, h('span', null, h('b', null, fmtBytes(d.used)), t(' utilisés sur {cap}', { cap: fmtCap(d.size) })), h('b', null, fmtPct(p)))),
      h('div', { class: 'dc-meta' },
        h('span', null, icon('file'), plural(d.file_count || 0, 'fichier', 'fichiers')),
        h('span', { title: fmtDate(d.last_scan) }, icon('clock'), t('Scan {quand}', { quand: fmtAgo(d.last_scan) })),
        d.location ? h('span', null, icon('pin'), d.location) : null),
      (d.tags || []).length ? h('div', { class: 'tags' }, d.tags.map((tg) => h('span', { class: 'tag' }, icon('tag'), tg))) : null),
    h('div', { class: 'dc-foot' },
      h('a', { class: 'btn btn-sm btn-ghost', href: '#/disques/' + d.id + '?tab=contenu' }, icon('folder'), t('Contenu')),
      h('a', { class: 'btn btn-sm btn-ghost', href: labelsHref([d.id]) }, icon('label'), t('Étiquette'))));
}
function diskTable(list, toggle) {
  const allOn = list.every((d) => K.sel.has(d.id));
  return h('div', { class: 'card' }, h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
    h('thead', null, h('tr', null,
      h('th', { class: 'chk' }, h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: allOn, title: t('Tout sélectionner'), 'aria-label': t('Tout sélectionner'), onchange: (e) => { list.forEach((d) => e.target.checked ? K.sel.add(d.id) : K.sel.delete(d.id)); toggle(list[0].id, e.target.checked); } }))),
      h('th', null, 'Code'), h('th', null, t('Nom')), h('th', null, t('Type')), h('th', { class: 'r' }, t('Capacité')), h('th', null, t('Remplissage')),
      h('th', { class: 'r' }, t('Fichiers')), h('th', null, t('Emplacement')), h('th', null, 'Tags'), h('th', null, t('Dernier scan')))),
    h('tbody', null, list.map((d) => {
      const p = pct(d.used, d.size), on = K.sel.has(d.id);
      return h('tr', { class: 'click' + (on ? ' sel' : ''), onclick: (e) => { if (!e.target.closest('a,label,input')) location.hash = '#/disques/' + d.id; } },
        h('td', { class: 'chk' }, h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: on, 'aria-label': t('Sélectionner pour les étiquettes'), onchange: (e) => toggle(d.id, e.target.checked) }))),
        h('td', null, codeChip(d, '#/disques/' + d.id)),
        h('td', null, h('a', { href: '#/disques/' + d.id }, d.name || d.model), h('div', { class: 'muted' }, [d.vendor, d.model].filter(Boolean).join(' '))),
        h('td', { class: 'nowrap' }, icon(kindOf(d.kind).i, 'ico-sm'), ' ', kindOf(d.kind).l),
        h('td', { class: 'r nowrap' }, fmtCap(d.size)),
        h('td', { class: 'nowrap' }, bar(p), fmtPct(p)),
        h('td', { class: 'r' }, nfmt(d.file_count)),
        h('td', null, d.location || h('span', { class: 'muted' }, '—')),
        h('td', null, h('div', { class: 'tags' }, (d.tags || []).map((tg) => h('span', { class: 'tag' }, tg)))),
        h('td', { class: 'nowrap', title: fmtDate(d.last_scan) }, fmtAgo(d.last_scan)));
    })))));
}

/* ================================================================== 3. FICHE DISQUE */
async function viewDisk(m, qs) {
  const id = Number(m[1]);
  let d = await api('/api/v1/disks/' + id);
  const nas = estNas(d) ? await api('/api/v1/nas/' + id) : null;
  const versPartages = (q) => nas && !q.get('tab') && !q.get('partition') && !q.get('path');
  if (versPartages(qs)) { replaceHash('#/nas/' + id); setTimeout(() => route(true)); return { node: loadingBlock(), title: d.code }; }
  loadDisks().catch(() => {});
  api('/api/v1/tags').then((t) => { K.tags = t || []; }).catch(() => {});
  const page = h('div', { class: 'page' });
  const headBox = h('div'), tabsBox = h('div', { class: 'tabs', role: 'tablist' }), panel = h('div');
  page.append(h('div', { class: 'crumbs', style: { 'margin-bottom': '8px' } }, nas ? h('a', { href: '#/nas' }, t('NAS et partages')) : h('a', { href: '#/disques' }, t('Disques')), icon('chev-r'), h('span', { class: 'here' }, d.code)), headBox, tabsBox, panel);
  let st = parse(qs), explorer = null;

  function parse(q) {
    const partition = q.get('partition'), path = q.get('path');
    let tab = q.get('tab') || ((partition || path) ? 'contenu' : 'apercu');
    if (!['apercu', 'contenu', 'scans'].includes(tab)) tab = 'apercu';
    return { tab, partition: partition ? Number(partition) : null, path: path || '/', sel: q.get('sel') || '' };
  }
  function renderHead() {
    if (nas) { put(headBox, KISK_NAS.entete(nas)); return; }
    const k = kindOf(d.kind), p = pct(d.used, d.size), c = safeColor(d.color), on = K.sel.has(d.id);
    put(headBox, 
      h('div', { class: 'dhead', style: c ? { '--dc': c } : null },
        h('div', { class: 'dh-band' }),
        h('div', { class: 'dh-code' }, icon(k.i), h('span', { class: 'code' }, d.code)),
        h('div', { class: 'dh-main' },
          h('h1', null, d.name || d.model || d.code),
          h('div', { class: 'dh-sub' }, [d.vendor, d.model].filter(Boolean).join(' ') || t('Modèle inconnu'), d.serial ? ' · S/N ' + d.serial : ''),
          h('div', { class: 'tags' }, h('span', { class: 'pill pill-acc' }, icon(k.i), k.l), h('span', { class: 'pill pill-info' }, TRANSPORTS[d.transport] || d.transport || '—'),
            d.location ? h('span', { class: 'pill' }, icon('pin'), d.location) : null, (d.tags || []).map((tg) => h('span', { class: 'tag' }, icon('tag'), tg)))),
        h('div', { class: 'dh-actions' },
          h('button', { class: 'btn', type: 'button', title: t('Ajouter / retirer de la sélection d’étiquettes'), onclick: () => { if (on) K.sel.delete(d.id); else K.sel.add(d.id); saveSel(); renderHead(); } },
            icon(on ? 'check' : 'plus'), on ? t('Sélectionné') : t('Sélectionner')),
          h('a', { class: 'btn btn-primary', href: labelsHref([d.id]) }, icon('label'), t('Étiquette')))),
      h('div', { class: 'stats' },
        stat(t('Capacité'), fmtCap(d.size), plural(d.size, 'octet', 'octets')),
        stat(t('Utilisé'), fmtBytes(d.used), [bar(p), ' ', fmtPct(p)]),
        stat(t('Fichiers'), nfmt(d.file_count), plural(d.dir_count || 0, 'dossier', 'dossiers')),
        stat(t('Partitions'), nfmt((d.partitions || []).length), (d.partitions || []).map((x) => x.fstype).filter(Boolean).join(', ') || '—'),
        stat(t('Dernier scan'), fmtAgo(d.last_scan), fmtDate(d.last_scan)),
        stat(t('Hôte du scan'), d.last_host || '—', t('vu la 1re fois le {date}', { date: fmtDay(d.first_seen) }))));
  }
  function renderTabs() {
    if (nas) { put(tabsBox, KISK_NAS.onglets(nas, st.tab, (d.scans || []).length)); return; }
    const T = [['apercu', 'info', t('Aperçu')], ['contenu', 'folder', t('Contenu')], ['scans', 'history', t('Historique des scans'), (d.scans || []).length]];
    put(tabsBox, ...T.map(([k, ico, l, n]) => h('a', { class: 'tab' + (st.tab === k ? ' on' : ''), role: 'tab', href: buildHash('/disques/' + id, k === 'apercu' ? {} : { tab: k }) },
      icon(ico), l, n != null ? h('span', { class: 'n' }, '(' + n + ')') : null)));
  }
  function renderPanel() {
    if (st.tab === 'contenu') {
      if (!explorer) explorer = makeExplorer(d, nas);
      put(panel, explorer.node);
      explorer.go(st.partition, st.path, st.sel);
    } else if (st.tab === 'scans') put(panel, scansCard(d));
    else put(panel, overview());
  }
  function overview() {
    const parts = d.partitions || [];
    const partTbl = parts.length ? h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
      h('thead', null, h('tr', null, h('th', null, t('N°')), h('th', null, t('Périphérique')), h('th', null, t('Système')), h('th', null, t('Libellé')), h('th', null, 'UUID'),
        h('th', { class: 'r' }, t('Taille')), h('th', null, t('Utilisé')), h('th', { class: 'r' }, t('Fichiers')), h('th'))),
      h('tbody', null, parts.map((pt) => { const p = pct(pt.used, pt.size); return h('tr', null,
        h('td', null, pt.number ?? '—'), h('td', { class: 'mono' }, pt.device || '—'), h('td', null, pt.fstype || '—'), h('td', null, pt.fslabel || h('span', { class: 'muted' }, '—')),
        h('td', { class: 'mono' }, pt.fsuuid || '—'), h('td', { class: 'r nowrap' }, fmtCap(pt.size)), h('td', { class: 'nowrap' }, bar(p), fmtBytes(pt.used) + ' · ' + fmtPct(p)),
        h('td', { class: 'r' }, nfmt(pt.file_count)),
        h('td', { class: 'r' }, h('a', { class: 'btn btn-sm btn-ghost', href: buildHash('/disques/' + id, { tab: 'contenu', partition: pt.id }) }, icon('folder'), t('Parcourir')))); })))) :
      emptyBlock({ ico: 'layers', title: t('Aucune partition'), text: t('Le dernier scan n’a remonté aucune partition lisible.'), small: true });
    if (nas) return h('div', { class: 'grid' }, peutModifier() ? card(t('Propriétés'), 'edit', editForm()) :
      card(t('Propriétés'), 'info', readOnlyProps(), { small: t('consultation seule') }), card(t('Répartition par catégorie'), 'pie', catBars(d.categories)));
    if (!peutModifier()) {   // rôle lecture : fiche en consultation seule, sans zone de danger
      return h('div', null,
        h('div', { class: 'grid' }, card(t('Propriétés'), 'info', readOnlyProps(), { small: t('consultation seule') }), card(t('Répartition par catégorie'), 'pie', catBars(d.categories))),
        h('div', { class: 'grid' }, h('div', { class: 'span-all' }, card(t('Partitions'), 'layers', partTbl, { flush: true }))));
    }
    return h('div', null,
      h('div', { class: 'grid' }, card(t('Propriétés'), 'edit', editForm()), card(t('Répartition par catégorie'), 'pie', catBars(d.categories))),
      h('div', { class: 'grid' }, h('div', { class: 'span-all' }, card(t('Partitions'), 'layers', partTbl, { flush: true }))),
      !estAdmin() ? null : h('div', { class: 'grid' }, h('div', { class: 'span-all' }, card(t('Zone de danger'), 'alert', h('div', { class: 'btn-row' },
        h('div', { style: { flex: '1 1 320px' } }, h('div', { class: 'txt' }, t('Supprimer ce disque de l’inventaire')),
          h('div', { class: 'muted' }, t('Efface la fiche, ses partitions et l’index de ses {fichiers}. Le contenu du disque lui-même n’est pas touché ; un nouveau scan le répertoriera à nouveau.', { fichiers: plural(d.file_count || 0, 'fichier', 'fichiers') }))),
        h('button', { class: 'btn btn-danger', type: 'button', onclick: del }, icon('trash'), t('Supprimer')))))));
  }
  function readOnlyProps() {
    const c = safeColor(d.color), vide = h('span', { class: 'muted' }, '—');
    return h('dl', { class: 'kv' },
      h('dt', null, t('Nom')), h('dd', null, d.name || vide),
      h('dt', null, t('Type')), h('dd', null, kindOf(d.kind).l),
      h('dt', null, t('Emplacement')), h('dd', null, d.location || vide.cloneNode(true)),
      h('dt', null, 'Tags'), h('dd', null, (d.tags || []).length ? h('div', { class: 'tags' }, d.tags.map((x) => h('span', { class: 'tag' }, icon('tag'), x))) : vide.cloneNode(true)),
      h('dt', null, t('Couleur')), h('dd', null, c ? h('span', { class: 'code-chip', style: { '--dc': c } }, c) : vide.cloneNode(true)),
      h('dt', null, t('Notes')), h('dd', { style: { 'white-space': 'pre-wrap' } }, d.notes || vide.cloneNode(true)));
  }
  function editForm() {
    const f = { name: d.name || '', kind: d.kind || 'autre', location: d.location || '', notes: d.notes || '', tags: [...(d.tags || [])], color: safeColor(d.color) };
    const saveBtn = h('button', { class: 'btn btn-primary', type: 'submit', disabled: true }, icon('save'), t('Enregistrer'));
    const resetBtn = h('button', { class: 'btn btn-ghost', type: 'button', disabled: true, onclick: () => { put(panel, overview()); } }, t('Annuler'));
    const dirtyMark = h('span', { class: 'muted', hidden: true }, h('span', { class: 'dirty-dot' }), t(' modifications non enregistrées'));
    function changes() {
      const ch = {};
      if (f.name.trim() !== (d.name || '')) ch.name = f.name.trim();
      if (f.kind !== (d.kind || 'autre')) ch.kind = f.kind;
      if (f.location.trim() !== (d.location || '')) ch.location = f.location.trim();
      if (f.notes !== (d.notes || '')) ch.notes = f.notes;
      if (JSON.stringify(f.tags) !== JSON.stringify(d.tags || [])) ch.tags = f.tags;
      if ((f.color || null) !== (safeColor(d.color) || null)) ch.color = f.color || null;
      return ch;
    }
    function dirty() { const n = Object.keys(changes()).length; saveBtn.disabled = !n; resetBtn.disabled = !n; dirtyMark.hidden = !n; }
    const locs = [...new Set((K.disks || []).map((x) => x.location).filter(Boolean))];
    const dlId = 'dl-loc-' + id, dlTags = 'dl-tags-' + id;
    // tags
    const tagBox = h('div', { class: 'tag-editor' });
    const tagIn = h('input', { type: 'text', placeholder: t('Ajouter un tag + Entrée'), 'aria-label': t('Ajouter un tag'), list: dlTags,
      onkeydown: (e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); addTag(tagIn.value); } else if (e.key === 'Backspace' && !tagIn.value && f.tags.length) { f.tags.pop(); drawTags(); dirty(); } },
      onblur: () => { if (tagIn.value.trim()) addTag(tagIn.value); } });
    function addTag(v) { v = v.trim().replace(/,+$/, '').trim(); if (v && !f.tags.includes(v)) f.tags.push(v); tagIn.value = ''; drawTags(); dirty(); }
    function drawTags() { put(tagBox, ...f.tags.map((tg, i) => h('span', { class: 'tag' }, tg, h('button', { type: 'button', title: t('Retirer'), 'aria-label': t('Retirer {x}', { x: tg }), onclick: () => { f.tags.splice(i, 1); drawTags(); dirty(); } }, icon('x')))), tagIn); }
    drawTags();
    // couleur
    const sw = h('div', { class: 'swatches' });
    const custom = h('input', { type: 'color', value: f.color && f.color.length === 7 ? f.color : '#3d9bd6', title: t('Autre couleur'), 'aria-label': t('Autre couleur'), oninput: (e) => { f.color = e.target.value; drawSw(); dirty(); } });
    function drawSw() {
      put(sw, 
        h('button', { class: 'swatch none' + (!f.color ? ' on' : ''), type: 'button', title: t('Aucune couleur'), 'aria-label': t('Aucune couleur'), onclick: () => { f.color = null; drawSw(); dirty(); } }, icon('x')),
        ...COLORS.map((c) => h('button', { class: 'swatch' + (f.color && f.color.toLowerCase() === c ? ' on' : ''), type: 'button', title: c, style: { '--sw': c }, onclick: () => { f.color = c; drawSw(); dirty(); } })),
        h('label', { class: 'swatch-custom', title: t('Autre couleur…') }, custom),
        f.color && !COLORS.includes(f.color.toLowerCase()) ? h('span', { class: 'swatch on', style: { '--sw': f.color }, title: f.color }) : null,
        h('span', { class: 'muted mono' }, f.color || t('aucune')));
    }
    drawSw();
    const form = h('form', { class: 'form', onsubmit: async (e) => {
      e.preventDefault();
      const ch = changes(); if (!Object.keys(ch).length) return;
      saveBtn.disabled = true;
      try {
        const nd = await api('/api/v1/disks/' + id, { method: 'PATCH', body: ch });
        d = Object.assign({}, d, nd, { partitions: nd.partitions || d.partitions, categories: nd.categories || d.categories, scans: nd.scans || d.scans });
        toast(t('Fiche {code} enregistrée.', { code: d.code }), 'ok');
        if (nas) Object.assign(nas, { nom: d.name, emplacement: d.location, notes: d.notes, etiquettes: d.tags, couleur: d.color });
        renderHead(); put(panel, overview());
        loadDisks(true).catch(() => {});
        document.title = d.code + ' — kisk';
      } catch (err) { toastErr(err, t('Enregistrement impossible')); dirty(); }
    } },
      h('div', { class: 'form-row' },
        field(t('Nom'), h('input', { class: 'input', value: f.name, maxlength: 120, oninput: (e) => { f.name = e.target.value; dirty(); } }), t('Imprimé sur l’étiquette.')),
        nas ? null : field(t('Type'), h('select', { class: 'input', onchange: (e) => { f.kind = e.target.value; dirty(); } },
          Object.entries(KINDS).filter(([k]) => k !== 'nas').map(([k, v]) => h('option', { value: k, selected: k === f.kind }, v.l))))),
      h('div', { class: 'form-row' },
        field(t('Emplacement'), [h('input', { class: 'input', value: f.location, list: dlId, placeholder: t('Ex. tiroir du bureau, boîte 2…'), oninput: (e) => { f.location = e.target.value; dirty(); } }),
          h('datalist', { id: dlId }, locs.map((l) => h('option', { value: l })))])),
      field('Tags', [tagBox, h('datalist', { id: dlTags }, (K.tags || []).map((t) => h('option', { value: t })))]),
      field(t('Couleur d’étiquette'), sw, t('Bande de couleur imprimée sur l’étiquette, pour repérer le support d’un coup d’œil.')),
      field(t('Notes'), h('textarea', { class: 'input', rows: 4, value: f.notes, placeholder: t('Contenu, provenance, état…'), oninput: (e) => { f.notes = e.target.value; dirty(); } })),
      h('div', { class: 'btn-row' }, saveBtn, resetBtn, dirtyMark));
    return form;
  }
  async function del() {
    const ok = await confirmBox({ danger: true, title: t('Supprimer {code} ?', { code: d.code }), ok: t('Supprimer définitivement'),
      body: [h('p', null, t('Le disque '), h('b', null, t('« {nom} »', { nom: d.name || d.code })), t(' et l’index de ses {fichiers} seront effacés de kisk.', { fichiers: plural(d.file_count || 0, 'fichier', 'fichiers') })),
        h('p', { class: 'muted' }, t('Les données présentes sur le disque ne sont pas touchées.'))] });
    if (!ok) return;
    try {
      await api('/api/v1/disks/' + id, { method: 'DELETE' });
      K.sel.delete(id); saveSel();
      toast(t('{code} supprimé de l’inventaire.', { code: d.code }), 'ok');
      await loadDisks(true).catch(() => {});
      location.hash = '#/disques';
    } catch (e) { toastErr(e, t('Suppression impossible')); }
  }
  renderHead(); renderTabs(); renderPanel();
  return {
    node: page, title: d.code + ' ' + (d.name || ''),
    update(q) { if (versPartages(q)) { location.replace('#/nas/' + id); return; } const ns = parse(q); const tabChanged = ns.tab !== st.tab; st = ns; if (tabChanged) { renderTabs(); renderPanel(); window.scrollTo(0, 0); } else if (st.tab === 'contenu' && explorer) explorer.go(st.partition, st.path, st.sel); },
  };
}
function stat(label, value, sub) { return h('div', { class: 'stat' }, h('span', { class: 's-lbl' }, label), h('b', null, value), sub != null ? h('span', { class: 's-sub' }, sub) : null); }
function field(label, input, hint) { return h('label', { class: 'field' }, h('span', { class: 'field-label' }, label), input, hint ? h('span', { class: 'field-hint' }, hint) : null); }
function scansCard(d) {
  const sc = d.scans || [];
  if (!sc.length) return h('div', { class: 'card' }, emptyBlock({ ico: 'history', title: t('Aucun scan'), small: true }));
  return card(t('Historique des scans'), 'history', h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
    h('thead', null, h('tr', null, h('th', null, t('Date')), h('th', null, t('Hôte')), h('th', { class: 'r' }, t('Fichiers')), h('th', { class: 'r' }, t('Volume')), h('th', { class: 'r' }, t('Durée')), h('th', { class: 'r' }, t('Erreurs')))),
    h('tbody', null, sc.map((x, i) => h('tr', null,
      h('td', { class: 'nowrap' }, fmtDate(x.at), i === 0 ? h('span', { class: 'pill pill-ok', style: { 'margin-left': '8px' } }, t('dernier')) : null),
      h('td', null, x.host || '—'), h('td', { class: 'r' }, nfmt(x.file_count)), h('td', { class: 'r' }, fmtBytes(x.bytes)), h('td', { class: 'r' }, fmtDur(x.duration_s)),
      h('td', { class: 'r' }, x.errors ? h('span', { class: 'warn-txt' }, nfmt(x.errors)) : (x.errors === 0 ? '0' : '—'))))))), { flush: true, small: t('20 derniers') });
}

/* ------------------------------------------------------------------ explorateur d'arborescence */
const SORT_KEYS = { name: (e) => e.name.toLowerCase(), size: (e) => e.size || 0, child: (e) => e.child_count ?? -1, mtime: (e) => e.mtime || '', category: (e) => e.is_dir ? '' : catOf(e.category).l };
function makeExplorer(d, nas) {
  const parts = d.partitions || [];
  const sort = readLS('kisk.sort', { key: 'name', dir: 1 });
  let data = null, cur = { partition: null, path: '/' }, filter = '', limit = 500, sel = '', reqSeq = 0, suite = false;
  const PAGE = 2000;                                     // éléments demandés à la fois (serveur : 5000 au plus)
  const total = () => Math.max(data.total || 0, data.entries.length);
  const partSel = parts.length > 1 ? h('select', { class: 'input', style: { width: 'auto', 'min-width': '240px' }, onchange: (e) => { location.hash = buildHash('/disques/' + d.id, { tab: 'contenu', partition: e.target.value }); } },
    parts.map((p) => h('option', { value: p.id }, nas ? (p.device || '').toUpperCase() + ' · ' + nomSur(p.fslabel) + (p.size ? ' · ' + fmtCap(p.size) : '') : (p.device || t('partition {n}', { n: p.number })) + (p.fslabel ? ' · ' + p.fslabel : '') + ' · ' + (p.fstype || '?') + ' · ' + fmtCap(p.size)))) : null;
  const bc = h('div', { class: 'bc' });
  const fIn = h('input', { class: 'input', type: 'search', placeholder: t('Filtrer ce dossier…'), 'aria-label': t('Filtrer ce dossier…'), oninput: () => { filter = fIn.value.trim().toLowerCase(); limit = 500; draw(); } });
  const sum = h('div', { class: 'explorer-sum' });
  const tblBox = h('div');
  const node = h('div', { class: 'card' },
    h('div', { class: 'explorer-bar' }, partSel ? field(nas ? t('Partage') : t('Partition'), partSel) : null, bc, h('div', { class: 'search', style: { flex: '0 1 260px' } }, icon('search'), fIn)), sum, tblBox);
  function href(path, extra) { return buildHash('/disques/' + d.id, Object.assign({ tab: 'contenu', partition: cur.partition, path: path === '/' ? null : path }, extra || {})); }
  const lirePage = (pid, path, offset, n) => {
    const qs = new URLSearchParams({ path: path || '/', limit: n || PAGE, offset });
    if (pid) qs.set('partition', pid);
    return api('/api/v1/disks/' + d.id + '/tree?' + qs);
  };
  /* page suivante du dossier, ajoutée à celles déjà lues ; false : rien de plus */
  async function lireSuite(n) {
    const my = reqSeq, r = await lirePage(cur.partition, cur.path, data.entries.length, n);
    if (my !== reqSeq) return false;
    const vus = new Set(data.entries.map((e) => e.path)), neufs = r.entries.filter((e) => !vus.has(e.path));
    data.entries = data.entries.concat(neufs);
    data.total = neufs.length ? r.total : data.entries.length;   // dossier réindexé entre-temps : on s'arrête là
    return neufs.length > 0;
  }
  async function afficherSuite(reste) {
    if (suite) return;
    if (!reste) { limit += 1000; draw(); return; }
    suite = true;
    const de = data.entries.length;
    try { await lireSuite(); limit = Math.max(limit, de) + PAGE; } catch (e) { toastErr(e); } finally { suite = false; }
    draw();
  }
  async function go(partition, path, selName) {
    if (!parts.length && nas) { put(tblBox, emptyBlock({ ico: 'share', title: t('Aucun partage connu'), text: t('Listez les partages de ce NAS, puis inventoriez ceux qui vous intéressent.'), small: true, actions: [h('a', { class: 'btn btn-sm', href: '#/nas/' + d.id }, icon('share'), t('Voir les partages'))] })); sum.hidden = true; return; }
    if (!parts.length) { put(tblBox, emptyBlock({ ico: 'layers', title: t('Aucune partition indexée'), text: t('Relancez le scanner sur ce disque.'), small: true })); sum.hidden = true; return; }
    const pid = partition || cur.partition || null;
    if (data && pid === cur.partition && path === cur.path) { sel = selName; draw(); return; }
    const my = ++reqSeq;
    put(tblBox, loadingBlock(t('Lecture du dossier…')));
    try {
      const r = await lirePage(pid, path, 0);
      if (my !== reqSeq) return;
      data = r; cur = { partition: r.partition_id || pid || (parts[0] && parts[0].id), path: r.path || path || '/' };
      if (partSel) partSel.value = String(cur.partition);
      filter = ''; fIn.value = ''; limit = 500; sel = selName || '';
      // fichier trouvé par la recherche au-delà de la première page : lire jusqu'à lui (50 000 éléments au plus)
      for (let i = 0; sel && i < 10 && data.entries.length < total() && !data.entries.some((e) => e.name === sel); i++) if (!(await lireSuite(5000))) break;
      if (my !== reqSeq) return;
      draw();
      if (sel) { const row = tblBox.querySelector('tr.hl'); if (row) row.scrollIntoView({ block: 'center' }); }
    } catch (e) {
      if (my !== reqSeq) return;
      put(tblBox, emptyBlock({ ico: 'alert', err: true, title: t('Dossier illisible'), text: e.message, small: true,
        actions: [nas ? h('a', { class: 'btn btn-sm', href: '#/nas/' + d.id }, icon('share'), t('Voir les partages')) : h('a', { class: 'btn btn-sm', href: href('/') }, icon('home'), t('Racine de la partition'))] }));
      sum.hidden = true;
      toastErr(e);
    }
  }
  function drawCrumbs() {
    const pt = parts.find((p) => p.id === cur.partition) || parts[0];
    const segs = (cur.path || '/').split('/').filter(Boolean);
    const items = [h('a', { class: 'bc-root', href: href('/'), title: t('Racine') }, icon(kindOf(d.kind).i), d.code + (pt ? ' · ' + nomSur(pt.fslabel || pt.device || t('partition {n}', { n: pt.number })) : ''))];
    let acc = '';
    segs.forEach((sg, i) => {
      acc += '/' + sg; items.push(icon('chev-r'));
      items.push(i === segs.length - 1 ? h('span', { class: 'here' }, nomSur(sg)) : h('a', { href: href(acc) }, nomSur(sg)));
    });
    const courant = nas && data ? lienDossier() : null;
    if (courant) items.push(boutonLien(courant, true));
    put(bc, ...items);
  }
  /* lien réseau du dossier affiché : celui du partage à la racine, sinon celui d'un de ses éléments moins son nom */
  function lienDossier() {
    if (cur.path === '/') { const p = nas.partages.find((x) => x.id === cur.partition); return p ? p.lien : null; }
    const e = (data.entries || []).find((x) => x.link);
    return e ? e.link.replace(/[\\/][^\\/]*$/, '') : null;
  }
  function draw() {
    drawCrumbs();
    const all = (data && data.entries) || [];
    const ents = filter ? all.filter((e) => e.name.toLowerCase().includes(filter)) : all.slice();
    const kf = SORT_KEYS[sort.key] || SORT_KEYS.name;
    ents.sort((a, b) => (b.is_dir - a.is_dir) || (kf(a) < kf(b) ? -sort.dir : kf(a) > kf(b) ? sort.dir : a.name.localeCompare(b.name, LOCALE)));
    const nd = all.filter((e) => e.is_dir).length, nf = all.length - nd, tot = all.reduce((acc, e) => acc + (e.size || 0), 0);
    const maxSize = Math.max(1, ...all.map((e) => e.size || 0));
    sum.hidden = false;
    const reste = data ? total() - all.length : 0;
    put(sum, reste ? [h('b', null, tp(all.length, '{n} élément lu sur {tout}', '{n} éléments lus sur {tout}', { tout: nfmt(total()) })), t(' : le tri et le filtre portent sur ceux-ci'),
      filter ? ' — ' + plural(ents.length, 'élément affiché', 'éléments affichés') : ''] : [h('b', null, plural(nd, 'dossier', 'dossiers')), ' · ', h('b', null, plural(nf, 'fichier', 'fichiers')), ' · ', h('b', null, fmtBytes(tot)),
      filter ? ' — ' + plural(ents.length, 'élément affiché', 'éléments affichés') : '']);
    const th = (k, l, cls) => h('th', { class: 'sortable' + (cls ? ' ' + cls : ''), onclick: () => { sort.dir = sort.key === k ? -sort.dir : (k === 'size' || k === 'mtime' || k === 'child' ? -1 : 1); sort.key = k; writeLS('kisk.sort', sort); draw(); } },
      l, sort.key === k ? icon(sort.dir > 0 ? 'chev-u' : 'chev-d') : null);
    const rows = [];
    if (cur.path && cur.path !== '/') {
      const parent = data.parent || cur.path.replace(/\/[^/]+\/?$/, '') || '/';
      rows.push(h('tr', { class: 'click', onclick: () => { location.hash = href(parent); } }, h('td', null, h('div', { class: 'cell-name' }, icon('up'), h('a', { href: href(parent) }, t('Dossier parent')))), h('td'), h('td'), h('td'), h('td')));
    }
    // fichier visé (recherche) trop loin pour être affiché à sa place : montré en tête, sans dessiner des milliers de lignes
    const vise = sel ? ents.findIndex((e) => e.name === sel) : -1;
    (vise >= limit ? [ents[vise]] : []).concat(ents.slice(0, limit)).forEach((e) => {
      const cat = catOf(e.category);
      const ico = e.is_dir ? 'folder' : cat.i, col = e.is_dir ? 'var(--folder)' : cat.c;
      rows.push(h('tr', { class: (e.is_dir ? 'click' : '') + (sel && e.name === sel ? ' hl' : ''), onclick: e.is_dir ? (ev) => { if (!ev.target.closest('a')) location.hash = href(e.path); } : null },
        h('td', null, h('div', { class: 'cell-name', style: { '--fc': col } }, icon(ico), e.is_dir ? h('a', { class: 'nm', href: href(e.path) }, nomSur(e.name)) : h('span', { class: 'nm', title: e.path }, nomSur(e.name)), e.link ? boutonLien(e.link) : null)),
        h('td', { class: 'r' }, h('span', { class: 'sizebar' }, fmtBytes(e.size), h('span', { class: 'bar' }, h('span', { class: 'bar-fill', style: { width: ((e.size || 0) / maxSize * 100) + '%' } })))),
        h('td', { class: 'r' }, e.is_dir ? nfmt(e.child_count) : h('span', { class: 'muted' }, '—')),
        h('td', { class: 'nowrap' }, fmtDate(e.mtime)),
        h('td', { class: 'nowrap sub' }, e.is_dir ? t('Dossier') : cat.l)));
    });
    const partage = nas && nas.partages.find((x) => x.id === cur.partition);
    if (!all.length && cur.path === '/' && partage && !partage.releve_le) {
      put(tblBox, emptyBlock({ ico: 'share', title: t('Partage pas encore inventorié'), text: t('Son contenu apparaîtra ici après son premier relevé.'), small: true,
        actions: [h('a', { class: 'btn btn-sm', href: '#/nas/' + d.id }, icon('share'), t('Voir les partages'))] }));
      return;
    }
    if (!ents.length) rows.push(h('tr', null, h('td', { colspan: 5 }, emptyBlock({ ico: 'folder', title: filter ? t('Aucun élément ne correspond au filtre') : t('Dossier vide'), small: true }))));
    put(tblBox, h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
      h('thead', null, h('tr', null, th('name', t('Nom')), th('size', t('Taille'), 'r'), th('child', t('Éléments'), 'r'), th('mtime', t('Modifié le')), th('category', t('Catégorie')))),
      h('tbody', null, rows))),
      ents.length > limit || reste ? h('div', { class: 'more' }, h('button', { class: 'btn btn-sm', type: 'button', onclick: (e) => { e.currentTarget.disabled = true; afficherSuite(ents.length <= limit); } },
        ((n) => tp(n, 'Afficher la suite ({n} restant)', 'Afficher la suite ({n} restants)'))(Math.max(0, ents.length - limit) + reste))) : null);
  }
  return { node, go };
}

/* ================================================================== 4. RECHERCHE GLOBALE */
const PAGE = 100;
async function viewSearch(m, qs) {
  const disks = await loadDisks().catch(() => []);
  const GENRES = [['', t('Tous les types de support')], ['disque', t('Disques et cartes (sans les NAS)')], ['nas', 'NAS'],
    ...['hdd', 'ssd', 'cle', 'sd', 'autre'].map((k) => [k, k === 'autre' ? t('Autre type de disque') : KINDS[k].l])];
  let st = parse(qs), seq = 0, timer = null;
  function parse(q) { return { q: q.get('q') || '', kind: GENRES.some(([k]) => k === q.get('kind')) ? q.get('kind') : '', disk: q.get('disk') || '', category: q.get('category') || '', page: Math.max(1, Number(q.get('page')) || 1) }; }
  const qIn = h('input', { type: 'search', placeholder: t('Nom ou chemin de fichier : vacances, .iso, DCIM/2019…'), 'aria-label': t('Rechercher un fichier'), value: st.q, autocomplete: 'off',
    oninput: () => { clearTimeout(timer); timer = setTimeout(() => go({ q: qIn.value, page: 1 }, false), 350); } });
  const diskSel = h('select', { class: 'input', 'aria-label': t('Support') }, []);
  diskSel.addEventListener('change', () => go({ disk: diskSel.value, page: 1 }, false));
  const kindSel = h('select', { class: 'input', 'aria-label': t('Type de support'), onchange: () => go({ kind: kindSel.value, disk: '', page: 1 }, false) },
    GENRES.map(([k, l]) => h('option', { value: k }, l)));
  // le support proposé suit le type choisi
  const dansGenre = (d) => !st.kind || (st.kind === 'disque' ? !estNas(d) : d.kind === st.kind);
  const drawDisks = () => put(diskSel, h('option', { value: '' }, t('Tous les supports')), disks.filter((d) => dansGenre(d) || String(d.id) === st.disk).map((d) => h('option', { value: d.id }, d.code + ' — ' + nomSur(d.name || d.model || ''))));
  const catSel = h('select', { class: 'input', 'aria-label': t('Catégorie'), onchange: () => go({ category: catSel.value, page: 1 }, false) },
    h('option', { value: '' }, t('Toutes les catégories')), Object.entries(CATS).map(([k, v]) => h('option', { value: k }, v.l)));
  const results = h('div');
  const page = h('div', { class: 'page' },
    h('div', { class: 'hero' }, h('div', { class: 'watermark' }, 'kisk'), h('h1', null, t('Recherche de fichiers')),
      h('form', { class: 'hero-form', onsubmit: (e) => { e.preventDefault(); clearTimeout(timer); go({ q: qIn.value, page: 1 }, true); } },
        h('div', { class: 'hero-q' }, icon('search'), qIn), kindSel, diskSel, catSel, h('button', { class: 'btn btn-primary btn-big', type: 'submit' }, t('Rechercher'))),
      h('div', { class: 'hint' }, t('Recherche sur le nom et le chemin, insensible à la casse, dans l’index de tous les disques (même débranchés) et partages de NAS (même éteints).'))),
    results);
  function go(patch, push) {
    st = Object.assign({}, st, patch);
    const hash = buildHash('/recherche', { q: st.q.trim(), kind: st.kind, disk: st.disk, category: st.category, page: st.page > 1 ? st.page : null });
    if (push) location.hash = hash; else { replaceHash(hash); run(); }
  }
  function syncInputs() { if (document.activeElement !== qIn) qIn.value = st.q; kindSel.value = st.kind; drawDisks(); diskSel.value = st.disk; catSel.value = st.category; $('#tb-q').value = st.q; }
  async function run() {
    syncInputs();
    const q = st.q.trim();
    if (q.length < 2) {
      put(results, h('div', { class: 'card' }, emptyBlock({ ico: 'search', title: q ? t('Encore un caractère…') : t('Que cherchez-vous ?'),
        text: t('Tapez au moins 2 caractères. Exemples : « .mkv », « facture 2023 », « DCIM ». Chaque résultat indique le disque ou le partage de NAS (code KD-xxxx) qui contient le fichier.') })));
      return;
    }
    const my = ++seq;
    put(results, loadingBlock(t('Recherche…')));
    const p = new URLSearchParams({ q, limit: PAGE, offset: (st.page - 1) * PAGE });
    if (st.disk) p.set('disk', st.disk);
    if (st.kind) p.set('kind', st.kind);
    if (st.category) p.set('category', st.category);
    try {
      const r = await api('/api/v1/search?' + p);
      if (my !== seq) return;
      put(results, resultsCard(r, q));
    } catch (e) {
      if (my !== seq) return;
      put(results, h('div', { class: 'card' }, emptyBlock({ ico: 'alert', err: true, title: t('Recherche impossible'), text: e.message, small: true })));
      toastErr(e);
    }
  }
  function resultsCard(r, q) {
    const items = r.items || [], total = r.total || 0;
    if (!items.length) return h('div', { class: 'card' }, emptyBlock({ ico: 'search', title: t('Aucun résultat pour « {q} »', { q }), text: t('Vérifiez l’orthographe ou retirez les filtres type, support et catégorie.'), small: true }));
    const from = (st.page - 1) * PAGE + 1, to = from + items.length - 1, pages = Math.ceil(total / PAGE);
    const byId = new Map((K.disks || []).map((d) => [d.id, d]));
    const tbl = h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
      h('thead', null, h('tr', null, h('th', null, t('Nom')), h('th', null, t('Support')), h('th', { class: 'r' }, t('Taille')), h('th', null, t('Modifié le')), h('th', null, t('Catégorie')))),
      h('tbody', null, items.map((e) => {
        const cat = catOf(e.category);
        const parent = e.path.replace(/\/[^/]*$/, '') || '/';
        const target = buildHash('/disques/' + e.disk_id, { tab: 'contenu', partition: e.partition_id, path: e.is_dir ? (e.path || '/') : parent, sel: e.is_dir ? null : e.name });
        const dk = byId.get(e.disk_id) || { code: e.disk_code, name: e.disk_name };
        return h('tr', null,
          h('td', null, h('div', { class: 'cell-name', style: { '--fc': e.is_dir ? 'var(--folder)' : cat.c } }, icon(e.is_dir ? 'folder' : cat.i),
            h('div', { style: { 'min-width': 0 } }, h('a', { class: 'nm', href: target }, highlight(e.name, q)), h('span', { class: 'path' }, highlight(parent, q)), e.link ? boutonLien(e.link) : null))),
          h('td', null, h('div', { class: 'cell-name' }, codeChip(Object.assign({}, dk, { code: e.disk_code }), target), h('div', { style: { 'min-width': 0 } }, h('span', { class: 'nm muted' }, nomSur(e.disk_name)),
            e.share ? h('div', { class: 'res-partage' }, h('span', { class: 'pill pill-info' }, e.share.proto.toUpperCase()), h('span', { class: 'nm' }, nomSur(e.share.name))) : null))),
          h('td', { class: 'r nowrap' }, fmtBytes(e.size)), h('td', { class: 'nowrap' }, fmtDate(e.mtime)), h('td', { class: 'nowrap sub' }, e.is_dir ? t('Dossier') : cat.l));
      }))));
    const pager = h('div', { class: 'pager' }, h('span', null, t('{de}–{a} sur {total}', { de: nfmt(from), a: nfmt(to), total: nfmt(total) })),
      h('button', { class: 'btn btn-sm', type: 'button', disabled: st.page <= 1, onclick: () => go({ page: st.page - 1 }, true) }, icon('chev-l'), t('Précédent')),
      h('span', null, t('Page {p} / {n}', { p: st.page, n: Math.max(1, pages) })),
      h('button', { class: 'btn btn-sm', type: 'button', disabled: st.page >= pages, onclick: () => go({ page: st.page + 1 }, true) }, t('Suivant'), icon('chev-r')));
    return card(t('Résultats'), 'search', [tbl, pager], { flush: true, small: plural(total, 'élément trouvé', 'éléments trouvés') });
  }
  run();
  return { node: page, title: t('Recherche'), mounted: () => qIn.focus(), update(q) { st = parse(q); run(); }, destroy() { clearTimeout(timer); } };
}
/* « Copier le lien » d'un fichier de NAS : texte seulement, un lien smb / nfs n'est jamais mis dans un href */
function boutonLien(lien, texte) {
  const b = h('button', { class: texte ? 'btn btn-sm' : 'btn btn-sm btn-ghost btn-lien', type: 'button', title: lien, onclick: async (e) => {
    e.stopPropagation();
    if (await copyText(lien)) { put(b, icon('check'), t('Copié')); setTimeout(() => put(b, icon('copy'), t('Copier le lien')), 1800); }
    else toast(t('Copie impossible : {lien}', { lien }), 'error');
  } }, icon('copy'), t('Copier le lien'));
  return b;
}
function highlight(text, q) {
  // lettre par lettre : « İ » s'allonge en minuscules, les positions doivent rester celles du texte d'origine
  const t = String(text || ''), ql = q.toLowerCase(), tl = Array.from({ length: t.length }, (x, i) => { const c = t[i].toLowerCase(); return c.length === 1 ? c : t[i]; }).join('');
  if (!ql) return t;
  const out = []; let i = 0;
  while (i < t.length) {
    const j = tl.indexOf(ql, i);
    if (j < 0) { out.push(t.slice(i)); break; }
    if (j > i) out.push(t.slice(i, j));
    out.push(h('mark', null, t.slice(j, j + ql.length)));
    i = j + ql.length;
  }
  return out;
}

/* ================================================================== 5. ÉTIQUETTES */
/* Géométries exactes (mm). Rouleaux : une étiquette par page, @page à la taille de l'étiquette, marges 0.
   Planches Avery : A4, marges et pas de grille du fabricant. */
const dimMm = (w, hh) => fmtNum(w, 2) + ' × ' + fmtNum(hh, 2) + ' mm';
const NIIM_D = 'D110 · D11 · D101', NIIM_B = t('Gamme B (B1, B21, B3S…)');
const FORMATS = {
  dk29:   { g: 'roll',  n: 'Brother DK ' + dimMm(62, 29), d: t('DK-11209 · rouleau QL, étiquette adresse'), w: 62, h: 29, lay: 'wide' },
  dk100:  { g: 'roll',  n: 'Brother DK ' + dimMm(62, 100), d: t('DK-11202 · rouleau QL, étiquette expédition'), w: 62, h: 100, lay: 'tall' },
  dy99012:{ g: 'roll',  n: 'Dymo 99012 · ' + dimMm(89, 36), d: t('LabelWriter, grande adresse'), w: 89, h: 36, lay: 'wide' },
  dy11354:{ g: 'roll',  n: 'Dymo 11354 · ' + dimMm(57, 32), d: t('LabelWriter, multi-usage'), w: 57, h: 32, lay: 'wide' },
  usb:    { g: 'roll',  n: t('Clé USB') + ' · ' + dimMm(40, 15), d: t('Petite étiquette : code + QR seulement'), w: 40, h: 15, lay: 'mini' },
  l7160:  { g: 'sheet', n: 'Avery L7160 · ' + dimMm(63.5, 38.1), d: t('Planche A4, 3 × 7 = 21 étiquettes'), w: 63.5, h: 38.1, cols: 3, rows: 7, top: 15.15, left: 7.21, px: 66.04, py: 38.1, lay: 'wide' },
  // Niimbot (impression directe) : w = longueur (sens de lecture), h = largeur du rouleau ; rendu canvas à 8 px/mm (203 dpi)
  'nb-d12x40': { g: 'niim', fam: 'D', n: dimMm(12, 40), d: NIIM_D + t(' (rouleau standard)'), w: 40, h: 12 },
  'nb-d12x30': { g: 'niim', fam: 'D', n: dimMm(12, 30), d: NIIM_D, w: 30, h: 12 },
  'nb-d12x22': { g: 'niim', fam: 'D', n: dimMm(12, 22), d: NIIM_D, w: 22, h: 12 },
  'nb-d14x40': { g: 'niim', fam: 'D', n: dimMm(14, 40), d: NIIM_D, w: 40, h: 14 },
  'nb-d15x30': { g: 'niim', fam: 'D', n: dimMm(15, 30), d: NIIM_D, w: 30, h: 15 },
  'nb-d15x50': { g: 'niim', fam: 'D', n: dimMm(15, 50), d: NIIM_D, w: 50, h: 15 },
  'nb-b50x30': { g: 'niim', fam: 'B', n: dimMm(50, 30), d: NIIM_B, w: 50, h: 30 },
  'nb-b40x30': { g: 'niim', fam: 'B', n: dimMm(40, 30), d: NIIM_B, w: 40, h: 30 },
  'nb-b50x20': { g: 'niim', fam: 'B', n: dimMm(50, 20), d: NIIM_B, w: 50, h: 20 },
  'nb-b40x20': { g: 'niim', fam: 'B', n: dimMm(40, 20), d: NIIM_B, w: 40, h: 20 },
  'nb-b30x15': { g: 'niim', fam: 'B', n: dimMm(30, 15), d: NIIM_B, w: 30, h: 15 },
  l7163:  { g: 'sheet', n: 'Avery L7163 · ' + dimMm(99.1, 38.1), d: t('Planche A4, 2 × 7 = 14 étiquettes'), w: 99.1, h: 38.1, cols: 2, rows: 7, top: 15.15, left: 4.65, px: 101.6, py: 38.1, lay: 'wide' },
};
const FIELDS = [
  ['name', t('Nom')], ['cap', t('Capacité + type')], ['qr', t('QR code (ouvre la fiche)')], ['scan', t('Date du dernier scan')],
  ['loc', t('Emplacement')], ['model', t('Modèle et n° de série, adresse d’un NAS')], ['top', t('Contenu principal')], ['color', t('Bande de couleur')],
];
const LBL_DEF = { fmt: 'nb-d12x40', fields: { name: true, cap: true, qr: true, scan: true, loc: false, model: false, top: false, color: true }, start: 1, copies: 1, zoom: {} };
const topCache = new Map();
function topOf(id) {
  const [did, part] = String(id).split('-');
  const lire = () => (part ? api('/api/v1/disks/' + did + '/tree?limit=5000&partition=' + part).then((r) => topSorted(r.entries).slice(0, 10)) : api('/api/v1/disks/' + did + '/top?n=10'));
  if (!topCache.has(id)) topCache.set(id, lire().catch((e) => { topCache.delete(id); toastErr(e, t('Contenu principal indisponible')); return []; }));
  return topCache.get(id);
}

/* Supports étiquetables : disques, NAS et, sous chaque NAS, ses partages cochés ou inventoriés (clé « NAS-partage ») */
function supportsEtiquettes(disks, demandes) {
  const liste = [];
  liste.pret = (async () => {
    const nas = new Map(disks.some(estNas) ? (await api('/api/v1/nas')).nas.map((n) => [n.id, n]) : []);
    const voulus = new Set(demandes.split(','));
    for (const d of disks) {
      const n = nas.get(d.id);
      liste.push(Object.assign({}, d, { cle: String(d.id) }, n ? { model: n.adresse } : null));
      for (const p of n ? n.partages : []) {
        const cle = d.id + '-' + p.id;
        if (!p.releve_le && !p.choisi && !voulus.has(cle)) continue;
        liste.push({ id: d.id, cle, code: d.code, name: p.nom, kind: 'nas', size: p.taille, used: p.utilise, file_count: p.fichiers, vendor: '',
          model: p.lien || n.adresse, serial: '', location: d.location, color: d.color, last_scan: p.releve_le, partage: { proto: p.proto, nas: d.name } });
      }
    }
  })();
  return liste;
}
/* ligne « capacité + type » d'une étiquette ; un partage dit son protocole et son NAS */
function capTexte(d) {
  return [d.size || !estNas(d) ? fmtCap(d.size) : null, ...(d.partage ? [d.partage.proto.toUpperCase(), nomSur(d.partage.nas)] : [kindOf(d.kind).l])].filter(Boolean).join(' · ');
}
async function viewLabels(m, qs) {
  const disks = supportsEtiquettes(await loadDisks(true), qs.get('ids') || '');
  await disks.pret;
  const parCle = (cle) => disks.find((d) => d.cle === cle);
  const cfg = Object.assign({}, LBL_DEF, readLS('kisk.labels', {}));
  cfg.fields = Object.assign({}, LBL_DEF.fields, cfg.fields || {});
  cfg.zoom = Object.assign({}, cfg.zoom || {});
  if (!FORMATS[cfg.fmt]) cfg.fmt = LBL_DEF.fmt;
  let ids = parseIds(qs);
  let renderSeq = 0;
  function parseIds(q) {
    const raw = q.get('ids');
    const list = raw != null ? raw.split(',') : [...K.sel].map(String);
    return [...new Set(list.filter(parCle))];
  }
  function save() { writeLS('kisk.labels', cfg); }

  const page = h('div', { class: 'page' });
  const printBtn = h('button', { class: 'btn btn-primary btn-big', type: 'button', onclick: () => (FORMATS[cfg.fmt].g === 'niim' ? niimPrint() : doPrint()) }, icon('printer'), h('span', null, t('Imprimer')));
  cfg.niim = Object.assign({ density: {} }, cfg.niim || {});
  let niimLabels = [];
  page.append(pageHead(t('Étiquettes'), t('Étiquettes à coller sur les disques et les NAS : code KD-xxxx, QR code vers le contenu. Aperçu à l’échelle, impression à la taille exacte.'),
    [printBtn]));
  if (!disks.length) { page.append(h('div', { class: 'card' }, noDiskBlock())); return { node: page, title: t('Étiquettes') }; }

  const fmtBox = h('div'), fieldBox = h('div', { class: 'fields' }), sheetBox = h('div'), pickBox = h('div');
  const pvHead = h('h2', { class: 'card-title' }), zoomBox = h('div', { class: 'chips' });
  const preview = h('div', { class: 'preview' });
  const note = h('div');
  const niimBox = h('div');
  const niimCard = card(t('Imprimante Niimbot — impression directe'), 'printer', niimBox, { cls: 'niim-card' });
  page.append(h('div', { class: 'lbl-layout' },
    h('div', { class: 'lbl-side' },
      card(t('Format'), 'label', fmtBox),
      card(t('Contenu de l’étiquette'), 'edit', fieldBox),
      card(t('Exemplaires et planche'), 'grid', sheetBox),
      card(t('Disques, NAS et partages'), 'disks', pickBox)),
    h('div', { class: 'lbl-main' }, niimCard,
      h('section', { class: 'card preview-card' },
        h('div', { class: 'card-head' }, icon('printer'), pvHead, zoomBox),
        preview, h('div', { class: 'card-body' }, note)))));

  function drawFormats() {
    const group = (g, title) => [h('div', { class: 'fmt-group' }, title), h('div', { class: 'fmts' }, Object.entries(FORMATS).filter(([, f]) => f.g === g).map(([k, f]) => {
      const sc = 30 / Math.max(f.w, f.h);
      return h('button', { class: 'fmt' + (cfg.fmt === k ? ' on' : ''), type: 'button', onclick: () => { cfg.fmt = k; save(); drawAll(); } },
        h('span', { class: 'fmt-shape' }, h('i', { style: { width: (f.w * sc) + 'px', height: (f.h * sc) + 'px' } })),
        h('span', null, h('b', null, f.n), h('span', null, f.d)));
    }))];
    put(fmtBox, ...group('roll', t('Rouleaux (une étiquette par page)')), ...group('sheet', t('Planches A4')),
      ...niimGroup('D', t('Niimbot D110 / D11 / D101 (impression directe Bluetooth)')), ...niimGroup('B', t('Niimbot gamme B (impression directe Bluetooth)')));
  }
  function niimGroup(fam, title) {
    return [h('div', { class: 'fmt-group' }, title), h('div', { class: 'fmts fmts-niim' }, Object.entries(FORMATS).filter(([, f]) => f.g === 'niim' && f.fam === fam).map(([k, f]) => {
      const sc = 30 / Math.max(f.w, f.h);
      return h('button', { class: 'fmt' + (cfg.fmt === k ? ' on' : ''), type: 'button', title: f.d, onclick: () => { cfg.fmt = k; save(); drawAll(); } },
        h('span', { class: 'fmt-shape' }, h('i', { style: { width: (f.w * sc) + 'px', height: (f.h * sc) + 'px' } })),
        h('span', null, h('b', null, f.n), h('span', null, f.w * 8 + ' × ' + f.h * 8 + ' px')));
    }))];
  }
  function drawFields() {
    const f = FORMATS[cfg.fmt];
    put(fieldBox, 
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: true, disabled: true }), t('Code KD-xxxx')),
      ...FIELDS.map(([k, l]) => {
        const dis = (f.lay === 'mini' && k !== 'qr' && k !== 'color') || (f.g === 'niim' && k === 'color');
        return h('label', { class: 'check', title: dis ? (f.g === 'niim' ? t('Impression thermique noir et blanc : pas de couleur') : t('Non disponible sur la petite étiquette 40 × 15 mm')) : null, style: dis ? { opacity: '.5' } : null },
          h('input', { type: 'checkbox', checked: !!cfg.fields[k] && !dis, disabled: dis, onchange: (e) => { cfg.fields[k] = e.target.checked; save(); drawPreview(); } }), l);
      }));
  }
  function drawSheet() {
    const f = FORMATS[cfg.fmt];
    const copies = h('input', { class: 'input', type: 'number', min: 1, max: 50, value: cfg.copies,
      onchange: (e) => { cfg.copies = Math.max(1, Math.min(50, Math.round(Number(e.target.value)) || 1)); e.target.value = cfg.copies; save(); drawPreview(); } });
    const kids = [field(t('Exemplaires par support'), copies, t('Ex. 2 : une étiquette sur le disque, une sur sa boîte.'))];
    if (f.g === 'sheet') {
      const n = f.cols * f.rows;
      if (cfg.start > n) cfg.start = 1;
      const grid = h('div', { class: 'startgrid' + (f.cols === 2 ? ' wide' : ''), style: { 'grid-template-columns': 'repeat(' + f.cols + ', auto)' } });
      for (let i = 1; i <= n; i++) {
        grid.append(h('button', { type: 'button', class: i < cfg.start ? 'used' : i === cfg.start ? 'start' : '', title: i < cfg.start ? t('Case déjà utilisée') : t('Commencer à la case {n}', { n: i }),
          onclick: () => { cfg.start = i; save(); drawSheet(); drawPreview(); } }, i === cfg.start ? String(i) : ''));
      }
      kids.push(h('div', { class: 'field', style: { 'margin-top': '12px' } }, h('span', { class: 'field-label' }, t('Planche entamée : case de départ {n} / {total}', { n: cfg.start, total: n })),
        h('span', { class: 'field-hint' }, t('Cliquez la première case libre de la planche ; les cases hachurées sont déjà utilisées.')), grid,
        cfg.start > 1 ? h('button', { class: 'btn-link', type: 'button', onclick: () => { cfg.start = 1; save(); drawSheet(); drawPreview(); } }, t('Planche neuve (case 1)')) : null));
    }
    put(sheetBox, ...kids);
  }
  function drawPick() {
    const list = h('div', { class: 'pick-list' }, disks.map((d) => h('label', { class: 'pick' + (d.partage ? ' pick-partage' : '') },
      h('input', { type: 'checkbox', checked: ids.includes(d.cle), onchange: (e) => { if (e.target.checked) ids.push(d.cle); else ids = ids.filter((x) => x !== d.cle); syncIds(d.cle); }, dataset: { cle: d.cle } }),
      h('span', { class: 'code' }, d.partage ? d.partage.proto.toUpperCase() : d.code), h('span', { class: 'pk-name', title: d.name || '' }, d.name || d.model || ''))));
    put(pickBox, 
      h('div', { class: 'btn-row', style: { 'margin-bottom': '8px' } },
        h('span', { class: 'muted', style: { flex: 1 } }, plural(ids.length, 'étiquette choisie', 'étiquettes choisies')),
        h('button', { class: 'btn-link', type: 'button', onclick: () => { ids = disks.map((d) => d.cle); syncIds(); } }, t('Tous')),
        h('button', { class: 'btn-link', type: 'button', onclick: () => { ids = []; syncIds(); } }, t('Aucun'))),
      list);
  }
  function syncIds(focus) {
    ids = disks.filter((d) => ids.includes(d.cle)).map((d) => d.cle); // ordre des codes
    replaceHash(labelsHref(ids));
    const y = $('.pick-list', pickBox) ? $('.pick-list', pickBox).scrollTop : 0;
    drawPick(); drawPreview();
    $('.pick-list', pickBox).scrollTop = y;
    const c = focus && [...pickBox.querySelectorAll('input')].find((x) => x.dataset.cle === focus);
    if (c) c.focus({ preventScroll: true });
  }
  function zoomLevels(f) { if (f.g === 'niim') return [1, 1.5, 2, 3]; return f.g === 'sheet' ? [0.5, 0.75, 1] : f.lay === 'tall' ? [1, 1.5, 2] : [1, 1.5, 2, 3]; }
  function drawZoom() {
    const f = FORMATS[cfg.fmt], z = currentZoom();
    put(zoomBox, ...zoomLevels(f).map((v) => h('button', { class: 'chip' + (v === z ? ' on' : ''), type: 'button', title: f.g === 'niim' ? t('Pixels réels de l’imprimante agrandis ×{z}', { z: fmtNum(v) }) : v === 1 ? t('Taille réelle (écran 96 ppp)') : null,
      onclick: () => { cfg.zoom[cfg.fmt] = v; save(); drawZoom(); drawPreview(); } }, f.g === 'niim' ? '×' + fmtNum(v) : fmtPct(v * 100))));
  }
  function currentZoom() { const f = FORMATS[cfg.fmt]; const lv = zoomLevels(f); const z = cfg.zoom[cfg.fmt]; return lv.includes(z) ? z : f.g === 'niim' ? (f.w * 8 > 360 ? 1.5 : 2) : (f.g === 'sheet' ? 0.75 : f.lay === 'tall' ? 1.5 : 2); }

  async function drawPreview() {
    const my = ++renderSeq;
    const f = FORMATS[cfg.fmt], z = currentZoom();
    niimCard.hidden = f.g !== 'niim';
    printBtn.lastChild.textContent = f.g === 'niim' ? t('Imprimer sur la Niimbot') : t('Imprimer');
    if (f.g === 'niim') { drawNiim(); return drawNiimPreview(my, f, z); }
    const chosen = ids.map(parCle).filter(Boolean);
    const total = chosen.length * cfg.copies;
    const sheets = f.g === 'sheet' ? Math.ceil((cfg.start - 1 + total) / (f.cols * f.rows)) : 0;
    put(pvHead, t('Aperçu à l’échelle'), h('small', null, total ? plural(total, 'étiquette', 'étiquettes') + (f.g === 'sheet' ? ' · ' + plural(sheets, 'planche', 'planches') : ' · ' + plural(total, 'page', 'pages')) : t('aucune étiquette')));
    printBtn.disabled = !total;
    put(note, printNote(f));
    if (!total) {
      put(preview, h('div', { class: 'card', style: { width: '100%' } }, emptyBlock({ ico: 'label', title: t('Aucune étiquette choisie'),
        text: t('Cochez les supports dans la liste « Disques, NAS et partages », ou sélectionnez-les depuis leur page.'), small: true,
        actions: [h('a', { class: 'btn btn-sm', href: '#/disques' }, icon('disks'), t('Écran Disques'))] })));
      return;
    }
    put(preview, loadingBlock(t('Préparation des étiquettes…')));
    const tops = cfg.fields.top && f.lay !== 'mini' ? await Promise.all(chosen.map((d) => topOf(d.cle))) : chosen.map(() => []);
    const qrs = cfg.fields.qr ? await Promise.all(chosen.map((d) => qrUrl(d.cle))) : chosen.map(() => null);
    if (my !== renderSeq) return;
    const items = [];
    chosen.forEach((d, i) => { for (let c = 0; c < cfg.copies; c++) items.push({ d, top: tops[i] || [], qr: qrs[i] }); });
    const pages = buildPages(f, items, true);
    put(preview, ...pages.map((pg, i) => {
      const w = (f.g === 'sheet' ? 210 : f.w) * z, hh = (f.g === 'sheet' ? 297 : f.h) * z;
      pg.style.transform = 'scale(' + z + ')';
      const cell = h('div', { class: 'pv-cell', style: { width: w + 'mm', height: hh + 'mm', 'margin-bottom': '20px' } }, pg,
        h('div', { class: 'pv-cap' }, f.g === 'sheet' ? t('Planche {n} / {total}', { n: i + 1, total: pages.length }) : items[i].d.code + (cfg.copies > 1 ? t(' · ex. {n}', { n: (i % cfg.copies) + 1 }) : '')));
      return cell;
    }));
    requestAnimationFrame(() => fitLabels(preview));
  }
  function buildPages(f, items, screen) {
    if (f.g === 'roll') return items.map((it) => labelEl(f, it, cfg.fields));
    const per = f.cols * f.rows, pages = [];
    const slots = cfg.start - 1 + items.length;
    for (let p = 0; p * per < slots; p++) {
      const sheet = h('div', { class: 'sheet', style: { width: '210mm', height: '297mm' } });
      for (let c = 0; c < per; c++) {
        const slot = p * per + c, it = slot >= cfg.start - 1 ? items[slot - (cfg.start - 1)] : null;
        const col = c % f.cols, row = Math.floor(c / f.cols);
        const cls = it ? 'cell cell-guide' : (slot < cfg.start - 1 ? 'cell cell-used' : 'cell cell-empty');
        if (!it && !screen) continue;
        const cell = h('div', { class: cls, style: { left: (f.left + col * f.px) + 'mm', top: (f.top + row * f.py) + 'mm', width: f.w + 'mm', height: f.h + 'mm' } });
        if (it) cell.append(labelEl(f, it, cfg.fields));
        sheet.append(cell);
      }
      pages.push(sheet);
    }
    return pages;
  }
  async function doPrint() {
    const f = FORMATS[cfg.fmt];
    if (!preview.querySelector('.lbl')) { toast(t('Aucune étiquette à imprimer.'), 'info'); return; }
    // on reprend les étiquettes de l'aperçu (déjà mises en page et ajustées), sans zoom
    const root = $('#print-root');
    const pw = f.g === 'sheet' ? 210 : f.w, ph = f.g === 'sheet' ? 297 : f.h;
    put(root, ...[...preview.querySelectorAll('.pv-cell')].map((cell) => {
      const pg = cell.firstChild.cloneNode(true);
      pg.style.transform = '';
      pg.querySelectorAll('.cell-empty, .cell-used').forEach((x) => x.remove());
      // hauteur de page légèrement inférieure à @page : évite une page blanche intercalée par arrondi
      return h('div', { class: 'pr-page', style: { width: pw + 'mm', height: (ph - 0.3) + 'mm' } }, pg);
    }));
    $('#page-size').textContent = '@page { size: ' + (f.g === 'sheet' ? 'A4 portrait' : pw + 'mm ' + ph + 'mm') + '; margin: 0; }';
    await Promise.all([...root.querySelectorAll('img')].map((im) => im.complete ? null : new Promise((r) => { im.onload = im.onerror = r; })));
    window.print();
  }
  /* ---------------- Niimbot : aperçu canvas (pixels réels), connexion, impression, PNG */
  async function drawNiimPreview(my, f, z) {
    const chosen = ids.map(parCle).filter(Boolean);
    const total = chosen.length * cfg.copies;
    put(pvHead, t('Aperçu Niimbot (pixels réels)'), h('small', null, total ? plural(total, 'étiquette', 'étiquettes') + ' · ' + t('{w} × {h} px à 203 dpi', { w: f.w * 8, h: f.h * 8 }) : t('aucune étiquette')));
    printBtn.disabled = !total;
    put(note, niimHelp());
    niimLabels = [];
    if (!total) {
      put(preview, h('div', { class: 'card', style: { width: '100%' } }, emptyBlock({ ico: 'label', title: t('Aucune étiquette choisie'),
        text: t('Cochez les supports dans la liste « Disques, NAS et partages ».'), small: true })));
      drawNiim(); return;
    }
    put(preview, loadingBlock(t('Préparation des étiquettes…')));
    const needQr = !!cfg.fields.qr;
    const tops = cfg.fields.top ? await Promise.all(chosen.map((d) => topOf(d.cle))) : chosen.map(() => []);
    const qrs = await Promise.all(chosen.map((d) => needQr ? qrMatrix(d.cle).catch((e) => { toastErr(e, 'QR ' + d.code); return null; }) : null));
    if (my !== renderSeq) return;
    niimLabels = chosen.map((d, i) => ({ d, canvas: niimCanvas(f, { d, top: tops[i] || [], qr: qrs[i] }, cfg.fields) }));
    put(preview, ...niimLabels.map(({ d, canvas }) => {
      canvas.className = 'niim-cv';
      canvas.style.width = (canvas.width * z) + 'px'; canvas.style.height = (canvas.height * z) + 'px';
      return h('figure', { class: 'niim-fig' }, canvas, h('figcaption', null, d.code + (cfg.copies > 1 ? ' × ' + cfg.copies : '') + ' · ' + canvas.width + ' × ' + canvas.height + ' px'));
    }));
    drawNiim();
  }
  function drawNiim() {
    const f = FORMATS[cfg.fmt]; if (!f || f.g !== 'niim') return;
    const fam = NIIM_FAM[f.fam], N = K.niim, c = N.client, L = window.niimbluelib;
    const meta = c && c.getModelMetadata ? c.getModelMetadata() : null;
    const dmin = meta ? meta.densityMin : fam.dmin, dmax = meta ? meta.densityMax : fam.dmax, ddef = meta ? meta.densityDefault : fam.ddef;
    let dens = Number(cfg.niim.density[f.fam]); if (!dens) dens = ddef; dens = Math.max(dmin, Math.min(dmax, dens));
    const bleOk = !!(L && L.NiimbotBluetoothClient.isAvailable()), usbOk = !!(L && 'serial' in navigator);
    const connected = !!(c && c.isConnected());
    const info = connected && c.getPrinterInfo ? c.getPrinterInfo() : {};
    const task = connected && c.getPrintTaskType ? c.getPrintTaskType() : null;
    const densIn = h('input', { type: 'range', min: dmin, max: dmax, step: 1, value: dens, class: 'range',
      oninput: (e) => { cfg.niim.density[f.fam] = Number(e.target.value); densVal.textContent = e.target.value; save(); } });
    const densVal = h('b', null, String(dens));
    const famMismatch = meta && meta.printDirection && meta.printDirection !== fam.dir;
    put(niimBox,
      !L ? h('div', { class: 'note note-danger' }, icon('alert'), h('div', null, t('Bibliothèque Niimbot non chargée (vendor/niimbluelib). Rechargez la page.'))) : null,
      L && !bleOk ? h('div', { class: 'note note-warn' }, icon('alert'), h('div', null, h('b', null, t('Bluetooth indisponible dans ce navigateur. ')),
        t('Utilisez Chrome ou Edge sur PC/Android'), window.isSecureContext ? '' : t(' (et une adresse en https://)'), t('. Firefox, Safari et iPhone/iPad ne gèrent pas Web Bluetooth : utilisez alors « Télécharger PNG » et l’appli Niimbot du téléphone.'))) : null,
      h('div', { class: 'niim-row' },
        h('button', { class: 'btn' + (connected ? '' : ' btn-primary'), type: 'button', disabled: !bleOk || N.busy, onclick: () => niimConnect('ble') }, icon('scan'), t('Connecter (Bluetooth)')),
        h('button', { class: 'btn', type: 'button', disabled: !usbOk || N.busy, title: usbOk ? t('Câble USB (Web Serial)') : t('Web Serial indisponible : Chrome ou Edge sur PC'), onclick: () => niimConnect('usb') }, icon('download'), t('Connecter (USB)')),
        connected ? h('button', { class: 'btn btn-ghost', type: 'button', disabled: N.busy, onclick: niimDisconnect }, icon('x'), t('Déconnecter')) : null,
        h('span', { class: 'niim-state' + (connected ? ' on' : '') }, h('span', { class: 'dot' }), connected
          ? [h('b', null, (meta ? meta.model : t('Modèle inconnu'))), ' · ' + (N.kind === 'usb' ? 'USB' : 'Bluetooth') + (task ? t(' · tâche {x}', { x: task }) : '') + (meta ? ' · ' + meta.dpi + ' dpi' : '') + (info.printheadWidth ? t(' · tête {n} px', { n: info.printheadWidth }) : '')]
          : t('Non connectée'))),
      famMismatch ? h('div', { class: 'note note-warn' }, icon('alert'), h('div', null, t('L’imprimante connectée ({modele}) n’est pas de la famille de ce format ({famille}). Choisissez un format de sa gamme.', { modele: meta.model, famille: fam.l }))) : null,
      h('div', { class: 'niim-row' },
        h('label', { class: 'field', style: { flex: '1 1 220px' } }, h('span', { class: 'field-label' }, t('Densité (noirceur) : '), densVal, h('span', { class: 'muted' }, t('  ({min} à {max}, défaut {def})', { min: dmin, max: dmax, def: ddef }))), densIn),
        h('div', { class: 'btn-row' },
          h('button', { class: 'btn btn-primary btn-big', type: 'button', disabled: !connected || N.busy || !niimLabels.length, onclick: niimPrint }, icon('printer'), t('Imprimer sur la Niimbot')),
          h('button', { class: 'btn btn-big', type: 'button', disabled: !niimLabels.length, onclick: niimPng, title: t('Un PNG par étiquette, à la résolution de l’imprimante (8 px/mm), pour l’appli Niimbot du téléphone') }, icon('download'), t('Télécharger PNG')))),
      h('div', { class: 'niim-prog', hidden: !N.busy && !N.progressTxt },
        h('div', { class: 'bar bar-lg' }, h('span', { class: 'bar-fill', style: { width: (N.progress || 0) + '%' } })), h('div', { class: 'muted' }, N.progressTxt || '')));
  }
  K.niim.ui = () => drawNiim();
  async function niimConnect(kind) {
    const L = window.niimbluelib;
    if (!L) { toast(t('Bibliothèque Niimbot non chargée.'), 'error'); return; }
    if (kind === 'ble' && !L.NiimbotBluetoothClient.isAvailable()) { toast(t('Bluetooth indisponible : utilisez Chrome ou Edge sur PC/Android.'), 'error', 'Niimbot'); return; }
    if (kind === 'usb' && !('serial' in navigator)) { toast(t('USB (Web Serial) indisponible : utilisez Chrome ou Edge sur PC.'), 'error', 'Niimbot'); return; }
    const N = K.niim;
    N.busy = true; N.progressTxt = t('Connexion…'); N.progress = 0; drawNiim();
    try {
      if (N.client) { try { await N.client.disconnect(); } catch { /* déjà déconnectée */ } }
      const c = kind === 'ble' ? new L.NiimbotBluetoothClient() : new L.NiimbotSerialClient();
      c.on('disconnect', () => { if (K.niim.client === c) { K.niim.client = null; K.niim.progressTxt = ''; if (K.niim.ui) K.niim.ui(); } });
      c.on('printprogress', (e) => {
        const tot = e.pagesTotal || 1;
        K.niim.progress = Math.min(100, Math.round(((Math.max(0, e.page - 1)) + (e.pagePrintProgress || 0) / 100) / tot * 100));
        K.niim.progressTxt = t('Étiquette {n} / {total} · impression {p} · avance {a}', { n: e.page, total: tot, p: fmtPct(e.pagePrintProgress || 0), a: fmtPct(e.pageFeedProgress || 0) });
        if (K.niim.ui) K.niim.ui();
      });
      await c.connect();
      N.client = c; N.kind = kind; N.progressTxt = '';
      const meta = c.getModelMetadata ? c.getModelMetadata() : null;
      toast(meta ? t('Imprimante connectée : {modele}.', { modele: meta.model }) : t('Imprimante connectée (modèle non reconnu).'), 'ok', 'Niimbot');
    } catch (e) { N.progressTxt = ''; toast(niimErr(e), 'error', t('Connexion Niimbot impossible')); }
    finally { N.busy = false; drawNiim(); }
  }
  async function niimDisconnect() {
    const c = K.niim.client; K.niim.client = null;
    if (c) { try { await c.disconnect(); } catch (e) { toast(niimErr(e), 'error', 'Niimbot'); } }
    drawNiim();
  }
  async function niimPrint() {
    const L = window.niimbluelib, N = K.niim, c = N.client, f = FORMATS[cfg.fmt];
    if (!c || !c.isConnected()) { toast(t('Connectez d’abord l’imprimante : « Connecter (Bluetooth) » ou « Connecter (USB) ».'), 'error', 'Niimbot'); return; }
    if (!niimLabels.length) { toast(t('Aucune étiquette à imprimer.'), 'info'); return; }
    if (N.busy) return;
    const fam = NIIM_FAM[f.fam], meta = c.getModelMetadata ? c.getModelMetadata() : null;
    const dir = (meta && meta.printDirection) || fam.dir;
    const taskType = (c.getPrintTaskType && c.getPrintTaskType()) || fam.task;
    const dmin = meta ? meta.densityMin : fam.dmin, dmax = meta ? meta.densityMax : fam.dmax;
    const density = Math.max(dmin, Math.min(dmax, Number(cfg.niim.density[f.fam]) || (meta ? meta.densityDefault : fam.ddef)));
    const head = (c.getPrinterInfo && c.getPrinterInfo().printheadWidth) || 0;
    const cross = dir === 'left' ? f.h * 8 : f.w * 8;
    if (head && cross > head * 1.1) toast(t('La tête de l’imprimante fait {tete} px ({mm} mm) pour une étiquette de {cross} px : le bord hors tête ne sera pas imprimé.', { tete: head, mm: fmtNum(head / 8, 2), cross }), 'info', 'Niimbot');
    const copies = cfg.copies, total = niimLabels.length * copies;
    let pages;
    try { pages = niimLabels.map((l) => L.ImageEncoder.encodeCanvas(l.canvas, L.PageColorType.SingleColor, dir)); }
    catch (e) { toast(niimErr(e), 'error', t('Préparation de l’image impossible')); return; }
    N.busy = true; N.progress = 0; N.progressTxt = t('Envoi à l’imprimante…'); drawNiim();
    const task = c.protocol.newPrintTask(taskType, { totalPages: total, density, statusPollIntervalMs: 100, statusTimeoutMs: 8000 });
    let ok = false;
    try {
      await task.printInit();
      for (let i = 0; i < pages.length; i++) {
        N.progressTxt = t('Étiquette {n} / {total} ({code})…', { n: i + 1, total: pages.length, code: niimLabels[i].d.code + (copies > 1 ? ' × ' + copies : '') }); drawNiim();
        await task.printPage(pages[i], copies);
        await task.waitForPageFinished();
      }
      await task.waitForFinished();
      ok = true;
    } catch (e) { toast(niimErr(e), 'error', t('Impression Niimbot interrompue')); }
    finally {
      try { await task.printEnd(); } catch (e) { if (ok) toast(niimErr(e), 'error', t('Fin d’impression Niimbot')); }
      N.busy = false; N.progress = ok ? 100 : N.progress; N.progressTxt = ok ? t('Terminé : {n}.', { n: plural(total, 'étiquette imprimée', 'étiquettes imprimées') }) : '';
      drawNiim();
      if (ok) toast(t('{n} sur {imprimante}.', { n: plural(total, 'étiquette imprimée', 'étiquettes imprimées'), imprimante: meta ? meta.model : t('la Niimbot') }), 'ok', 'Niimbot');
    }
  }
  async function niimPng() {
    const f = FORMATS[cfg.fmt];
    for (const { d, canvas } of niimLabels) {
      const blob = await new Promise((r) => canvas.toBlob(r, 'image/png'));
      if (!blob) { toast(t('Export PNG impossible pour {code}.', { code: d.code }), 'error'); continue; }
      const url = URL.createObjectURL(blob);
      const a = h('a', { href: url, download: d.code + (d.partage ? '_' + d.cle.split('-')[1] : '') + '_niimbot_' + f.h + 'x' + f.w + 'mm.png' });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      await new Promise((r) => setTimeout(r, 300));
    }
  }
  function drawAll() { drawFormats(); drawFields(); drawSheet(); drawZoom(); drawPreview(); }
  drawFormats(); drawFields(); drawSheet(); drawPick(); drawZoom(); drawPreview();
  replaceHash(labelsHref(ids));
  const onAfter = () => { put($('#print-root'), ); };
  window.addEventListener('afterprint', onAfter);
  return { node: page, title: t('Étiquettes'), update(q) { ids = parseIds(q); drawPick(); drawPreview(); }, destroy() { window.removeEventListener('afterprint', onAfter); renderSeq++; K.niim.ui = null; } };
}
/* ------------------------------------------------------------------ Niimbot (bibliothèque niimbluelib, MIT, vendor/) */
const NIIM_FAM = {
  D: { l: 'D110 / D11 / D101', dir: 'left', task: 'D110', dmin: 1, dmax: 3, ddef: 2 },
  B: { l: t('gamme B'), dir: 'top', task: 'B1', dmin: 1, dmax: 5, ddef: 3 },
};
K.niim = { client: null, kind: '', busy: false, progress: 0, progressTxt: '', ui: null };
function niimErr(e) {
  const msg = String((e && (e.message || e.name)) || e || t('erreur inconnue'));
  const name = e && e.name;
  if (name === 'NotFoundError' || /cancel/i.test(msg) || /No port selected/i.test(msg)) return t('Aucune imprimante choisie (sélection annulée).');
  if (/adapter not available|Bluetooth adapter/i.test(msg)) return t('Bluetooth désactivé ou absent sur cet appareil.');
  if (name === 'SecurityError') return t('Accès refusé par le navigateur (la page doit être en https://).');
  if (name === 'NetworkError' || /GATT|disconnected/i.test(msg)) return t('Liaison perdue avec l’imprimante (éteinte, trop loin ou déjà connectée ailleurs). ') + msg;
  if (/timeout/i.test(msg)) return t('L’imprimante ne répond pas (délai dépassé). Vérifiez rouleau et couvercle. ') + msg;
  if (/Port is not|serial/i.test(msg)) return t('Port USB inaccessible (déjà utilisé par une autre appli ?). ') + msg;
  return msg;
}
function niimHelp() {
  return h('div', { class: 'note' }, icon('info'), h('div', null,
    h('b', null, t('Appairage : ')), t('ne passez pas par les réglages Bluetooth de Windows ou d’Android. Allumez l’imprimante, cliquez « Connecter (Bluetooth) » : '),
    t('c’est le navigateur qui affiche les imprimantes Niimbot proches (ex. D110-xxxx), choisissez la vôtre. En câble : « Connecter (USB) » puis le port série. '),
    t('Chrome ou Edge sur PC ou Android requis. Sinon : « Télécharger PNG » et impression depuis l’appli Niimbot.')));
}
/* QR du serveur → matrice de modules (lecture du SVG rendu), pour le redessiner net à l'échelle entière en pixels thermiques. */
const qrMatCache = new Map();
function qrMatrix(id) {
  if (!qrMatCache.has(id)) {
    const p = (async () => {
      const r = await fetch(qrSrc(id));
      if (!r.ok) throw new ApiError(t('QR indisponible ({s})', { s: r.status }), r.status);
      const doc = new DOMParser().parseFromString(await r.text(), 'image/svg+xml');
      const root = doc.documentElement;
      if (!root || root.nodeName !== 'svg') throw new Error(t('QR : SVG invalide'));
      let vb = (root.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
      if (vb.length !== 4 || !vb[2]) { vb = [0, 0, parseFloat(root.getAttribute('width')), parseFloat(root.getAttribute('height'))]; root.setAttribute('viewBox', vb.join(' ')); }
      const S = 4, cw = Math.round(vb[2] * S), ch = Math.round(vb[3] * S);
      root.setAttribute('width', cw); root.setAttribute('height', ch);
      const img = new Image();
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(root));
      await img.decode();
      const cv = document.createElement('canvas'); cv.width = cw; cv.height = ch;
      const cx = cv.getContext('2d'); cx.fillStyle = '#fff'; cx.fillRect(0, 0, cw, ch); cx.drawImage(img, 0, 0, cw, ch);
      const px = cx.getImageData(0, 0, cw, ch).data;
      const dark = (x, y) => { const i = (Math.floor(y) * cw + Math.floor(x)) * 4; return px[i] + px[i + 1] + px[i + 2] < 384; };
      let minx = cw, miny = ch, maxx = -1, maxy = -1;
      for (let y = 0; y < ch; y++) for (let x = 0; x < cw; x++) if (dark(x, y)) { if (x < minx) minx = x; if (x > maxx) maxx = x; if (y < miny) miny = y; if (y > maxy) maxy = y; }
      if (maxx < 0) throw new Error(t('QR vide'));
      const yr = miny + 2; let run = 0;
      while (minx + run <= maxx && dark(minx + run, yr)) run++;
      const mod = run / 7, n = Math.round((maxx - minx + 1) / mod);
      if (!(n >= 21 && n <= 177 && n % 4 === 1)) throw new Error(t('QR illisible (taille {n})', { n }));
      const m = [];
      for (let rr = 0; rr < n; rr++) { const row = []; for (let c = 0; c < n; c++) row.push(dark(minx + (c + 0.5) * mod, miny + (rr + 0.5) * mod)); m.push(row); }
      return { n, m };
    })();
    p.catch(() => qrMatCache.delete(id));
    qrMatCache.set(id, p);
  }
  return qrMatCache.get(id);
}
/* Étiquette Niimbot sur canvas, 8 px/mm, dessinée dans le sens de lecture (largeur = longueur de l'étiquette),
   puis seuillée en noir et blanc pur (aucun gris). La bibliothèque fait la rotation selon la tête. */
function niimCanvas(f, it, F) {
  const W = Math.round(f.w * 8), H = Math.round(f.h * 8), d = it.d;
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const cx = cv.getContext('2d');
  cx.fillStyle = '#fff'; cx.fillRect(0, 0, W, H); cx.fillStyle = '#000';
  const m = Math.max(4, Math.round(H * 0.05));
  let x0 = m;
  if (F.qr && it.qr) {
    // marge du QR réduite à 2 px : le blanc de l'étiquette sert de zone de silence ; modules entiers (pas de flou)
    const q = it.qr, s = Math.max(1, Math.floor(Math.min(H - 4, W * 0.42) / q.n)), size = s * q.n, qy = Math.floor((H - size) / 2), qx = Math.min(m, qy);
    for (let r = 0; r < q.n; r++) for (let c = 0; c < q.n; c++) if (q.m[r][c]) cx.fillRect(qx + c * s, qy + r * s, s, s);
    x0 = qx + size + Math.max(6, Math.round(H * 0.08));
  }
  const tw = W - x0 - m, avail = H - 2 * m;
  const FONT = '"DejaVu Sans", "Segoe UI", Arial, Helvetica, sans-serif';
  const font = (px, bold) => (bold ? 'bold ' : '') + px + 'px ' + FONT;
  const fit = (txt, px, bold) => { cx.font = font(px, bold); if (cx.measureText(txt).width <= tw) return txt;
    let lo = 0, hi = txt.length; while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (cx.measureText(txt.slice(0, mid) + '…').width <= tw) lo = mid; else hi = mid - 1; }
    return lo ? txt.slice(0, lo).trimEnd() + '…' : ''; };
  const big = H >= 160;
  // code : le plus gros possible dans la largeur
  let cs = Math.floor(big ? H * 0.24 : H * 0.42);
  cx.font = font(cs, true);
  while (cs > 10 && cx.measureText(d.code).width > tw) { cs--; cx.font = font(cs, true); }
  const opt = [];
  if (F.name) opt.push({ t: d.name || d.model || '', b: true });
  if (F.cap) opt.push({ t: capTexte(d), short: d.size ? fmtCap(d.size) : null });
  if (F.loc && d.location) opt.push({ t: d.location });
  if (F.scan && (d.last_scan || !estNas(d))) opt.push({ t: t('Scan {date}', { date: fmtDay(d.last_scan) }) });
  if (F.model && (d.model || d.serial)) opt.push({ t: [d.model].filter(Boolean).join(' ') + (d.serial ? ' · ' + d.serial : '') });
  if (F.top && it.top && it.top.length) opt.push({ t: t('Contenu : ') + topSorted(it.top).map((e) => e.name).join(' · '), top: true });
  const lines = opt.filter((o) => o.t);
  lines.forEach((o) => { o.t = nomSur(o.t); });
  const LH = 1.14, MIN = 14, MAXF = big ? 30 : 26, gap = Math.round(cs * 0.12);
  let k = lines.length, fs = 0;
  for (; k > 0; k--) { fs = Math.min(MAXF, Math.floor((avail - cs - gap) / k / LH)); if (fs >= MIN) break; }
  if (k === 0 && cs < avail * 0.8) { // rien d'autre ne tient : le code prend la hauteur disponible
    let c2 = Math.floor(avail * 0.8); cx.font = font(c2, true);
    while (c2 > cs && cx.measureText(d.code).width > tw) { c2--; cx.font = font(c2, true); }
    cs = c2;
  }
  const used = lines.slice(0, k);
  // place restante : le contenu principal peut s'étaler sur plusieurs lignes (grands formats)
  const out = [];
  used.forEach((o, i) => {
    if (o.top) {
      const left = avail - cs - gap - out.length * fs * LH - (used.length - 1 - i) * fs * LH;
      const nl = Math.max(1, Math.floor(left / (fs * LH)));
      wrapText(cx, o.t, tw, nl, font(fs, false)).forEach((t) => out.push({ t, fs, b: false }));
    } else {
      let t = fit(o.t, fs, o.b);
      if (t !== o.t && o.short) t = fit(o.short, fs, o.b);
      out.push({ t, fs, b: o.b });
    }
  });
  const hTot = cs + (out.length ? gap : 0) + out.reduce((t, o) => t + o.fs * LH, 0);
  let y = Math.max(m, Math.round((H - hTot) / 2));
  cx.textBaseline = 'top';
  cx.font = font(cs, true); cx.fillText(d.code, x0, y + Math.round(cs * 0.04)); y += cs + gap;
  out.forEach((o) => { cx.font = font(o.fs, o.b); cx.fillText(o.t, x0, y); y += o.fs * LH; });
  // seuillage : noir et blanc pur
  const id = cx.getImageData(0, 0, W, H), px = id.data;
  for (let i = 0; i < px.length; i += 4) { const v = (px[i] * 299 + px[i + 1] * 587 + px[i + 2] * 114) / 1000 < 150 ? 0 : 255; px[i] = px[i + 1] = px[i + 2] = v; px[i + 3] = 255; }
  cx.putImageData(id, 0, 0);
  return cv;
}
function wrapText(cx, text, width, maxLines, fontStr) {
  cx.font = fontStr;
  const words = text.split(/(\s+)/), lines = [];
  let cur = '';
  for (const w of words) {
    const t = cur + w;
    if (cx.measureText(t).width <= width || !cur.trim()) { cur = t; continue; }
    lines.push(cur.trim()); cur = w.trimStart();
    if (lines.length === maxLines) break;
  }
  if (lines.length < maxLines && cur.trim()) lines.push(cur.trim());
  const truncated = lines.length === maxLines && lines.join(' ').length < text.trim().length;
  return lines.slice(0, maxLines).map((l, i, a) => {
    let s2 = l;
    const last = i === a.length - 1 && truncated;
    if (cx.measureText(s2).width <= width && !last) return s2;
    while (s2 && cx.measureText(s2 + '…').width > width) s2 = s2.slice(0, -1);
    return s2.trimEnd() + '…';
  });
}

function printNote(f) {
  const size = f.g === 'sheet' ? 'A4 (' + dimMm(210, 297) + ')' : dimMm(f.w, f.h);
  return h('div', { class: 'note' }, icon('info'), h('div', null,
    h('b', null, t('Réglages d’impression : ')), t('papier {taille}, marges « Aucune », échelle 100 % (pas « Ajuster à la page »), sans en-têtes ni pieds de page. ', { taille: size }),
    f.g === 'roll' ? t('Dans le pilote de l’imprimante d’étiquettes, choisissez le même format de rouleau ; chaque étiquette sort sur sa propre page.') :
      t('Imprimez d’abord une page test sur papier ordinaire et superposez-la à la planche pour vérifier l’alignement.')));
}

/* Une étiquette. Tailles en mm, calculées depuis le format ; noir sur blanc ; bande de couleur facultative. */
function labelEl(f, it, F) {
  const d = it.d, color = F.color ? safeColor(d.color) : null, lay = f.lay;
  const W = f.w, H = f.h;
  const el = h('div', { class: 'lbl lay-' + lay, style: { width: W + 'mm', height: H + 'mm' } });
  const pad = lay === 'mini' ? 1 : Math.max(1.6, Math.min(3, H * 0.07));
  const band = color ? (lay === 'mini' ? 1.6 : lay === 'tall' ? 3.5 : 2.8) : 0;
  const showQr = !!(F.qr && it.qr);
  const capTxt = capTexte(d);
  const mm = (v) => v + 'mm';
  if (color) el.append(h('div', { class: 'l-band', style: lay === 'tall' ? { '--lc': color, left: 0, right: 0, top: 0, height: mm(band) } : { '--lc': color, left: 0, top: 0, bottom: 0, width: mm(band) } }));

  if (lay === 'tall') {
    const top0 = band + pad;
    const qrS = showQr ? Math.min(W - 2 * pad - 14, 36) : 0;
    if (showQr) el.append(h('img', { class: 'l-qr', src: it.qr, alt: '', style: { width: mm(qrS), height: mm(qrS), left: mm((W - qrS) / 2), top: mm(top0) } }));
    const txt = h('div', { class: 'l-txt', style: { left: mm(pad), right: mm(pad), top: mm(top0 + (showQr ? qrS + 1.5 : 0)), bottom: mm(pad), 'font-size': '3.3mm' } });
    el.append(txt);
    const codeSize = Math.min(11, (W - 2 * pad) / (d.code.length * 0.62));
    txt.append(h('div', { class: 'l-code', style: { 'font-size': mm(codeSize), margin: '0 0 1.4mm' } }, d.code));
    if (F.name) txt.append(h('div', { class: 'l-name two', style: { 'font-size': '4.2mm', 'margin-bottom': '1mm' } }, d.name || d.model || ''));
    if (F.cap) txt.append(h('div', { class: 'l-line' }, capTxt));
    if (F.model && (d.model || d.serial)) txt.append(h('div', { class: 'l-line', style: { 'font-size': '2.8mm' } }, [d.vendor, d.model].filter(Boolean).join(' ') + (d.serial ? ' · S/N ' + d.serial : '')));
    if (F.loc && d.location) txt.append(h('div', { class: 'l-line' }, t('Emplacement : ') + d.location));
    if (F.scan && (d.last_scan || !estNas(d))) txt.append(h('div', { class: 'l-line', style: { 'font-size': '2.8mm' } }, t('Scanné le {date}', { date: fmtDay(d.last_scan) })));
    if (F.top && it.top.length) {
      txt.append(h('div', { class: 'l-top', style: { 'font-size': '2.9mm', 'line-height': '1.25' } },
        h('div', { class: 'l-sep' }),
        h('div', { style: { 'font-weight': '700', 'margin-bottom': '.5mm' } }, t('Contenu principal')),
        h('ul', { class: 'l-toplist' }, topSorted(it.top).map((e) => h('li', null, h('span', null, e.name), h('span', null, fmtBytes(e.size)))))));
    }
    return el;
  }

  // wide / mini : texte à gauche, QR à droite (carré de la hauteur utile)
  const qrS = showQr ? (lay === 'mini' ? H - 2 * pad : Math.min(H - 2 * pad, W * 0.38)) : 0;
  if (showQr) el.append(h('img', { class: 'l-qr', src: it.qr, alt: '', style: { width: mm(qrS), height: mm(qrS), right: mm(pad), top: mm((H - qrS) / 2) } }));
  const left = band + pad + (band ? 0.4 : 0);
  const textW = W - left - pad - (showQr ? qrS + pad * 0.8 : 0);
  const txt = h('div', { class: 'l-txt', style: { left: mm(left), top: mm(pad), bottom: mm(pad), width: mm(textW) } });
  el.append(txt);
  const codeSize = Math.max(2.5, Math.min(lay === 'mini' ? H * 0.55 : H * 0.25, textW / (d.code.length * 0.63)));
  if (lay === 'mini') {
    txt.style.justifyContent = 'center';
    txt.append(h('div', { class: 'l-code', style: { 'font-size': mm(codeSize) } }, d.code));
    return el;
  }
  const base = Math.max(2.4, Math.min(3.2, H * 0.092));
  txt.style.fontSize = mm(base);
  txt.append(h('div', { class: 'l-code', style: { 'font-size': mm(codeSize), 'margin-bottom': mm(Math.min(1.4, H * 0.035)) } }, d.code));
  if (F.name) txt.append(h('div', { class: 'l-name ' + (H >= 36 && !F.top ? 'two' : 'one'), style: { 'font-size': mm(base * 1.18) } }, d.name || d.model || ''));
  if (F.cap) txt.append(h('div', { class: 'l-line' }, capTxt));
  if (F.model && (d.model || d.serial)) txt.append(h('div', { class: 'l-line' }, [d.model].filter(Boolean).join(' ') + (d.serial ? ' · ' + d.serial : '')));
  if (F.loc && d.location) txt.append(h('div', { class: 'l-line' }, '⌂ ' + d.location));
  if (F.scan && (d.last_scan || !estNas(d))) txt.append(h('div', { class: 'l-line' }, t('Scan {date}', { date: fmtDay(d.last_scan) })));
  if (F.top && it.top.length) txt.append(h('div', { class: 'l-top', style: { 'margin-top': '.4mm' } }, h('b', null, t('Contenu : ')), topSorted(it.top).map((e) => e.name).join(' · ')));
  return el;
}
function topSorted(top) { return [...top].sort((a, b) => (b.size || 0) - (a.size || 0)); }
/* Ajuste chaque étiquette : si le texte déborde, on retire d'abord le « contenu principal » puis les lignes
   facultatives en partant du bas (jamais le code ni le nom) ; puis le contenu principal est limité au nombre
   de lignes entières qui tiennent (pas de ligne coupée à l'impression). */
function fitLabels(root) {
  root.querySelectorAll('.lbl .l-txt').forEach((txt) => {
    const over = () => txt.scrollHeight > txt.clientHeight + 0.5;
    const top = txt.querySelector('.l-top');
    if (top) { top.hidden = false; top.style.display = ''; top.style.webkitLineClamp = ''; top.style.flex = ''; top.style.maxHeight = ''; }
    if (top && over()) top.hidden = true;
    const lines = [...txt.querySelectorAll('.l-line')];
    while (over() && lines.length) lines.pop().hidden = true;
    if (!top || top.hidden) return;
    const list = top.querySelector('.l-toplist');
    if (list) {
      const items = [...list.children];
      while (items.length && top.scrollHeight > top.clientHeight + 0.5) items.pop().remove();
      if (!items.length) top.hidden = true;
      return;
    }
    const lh = parseFloat(getComputedStyle(top).lineHeight) || 10;
    const n = Math.floor((top.clientHeight + 0.5) / lh);
    if (n < 1) { top.hidden = true; return; }
    top.style.display = '-webkit-box'; top.style.webkitBoxOrient = 'vertical'; top.style.webkitLineClamp = String(n);
    top.style.flex = 'none'; top.style.maxHeight = (n * lh) + 'px';
  });
}

/* ================================================================== 6. SCANNER */
async function viewScanner(m, qs) {
  const cfg = K.config || await api('/api/v1/instance').catch(() => ({ url: location.origin }));
  K.config = cfg;
  const url = cfg.url || location.origin;
  let token = '';
  const page = h('div', { class: 'page' });
  page.append(pageHead(t('Scanner un disque ou un partage'), t('Le scanner tourne sur le PC où le disque est branché ou le partage monté, lit l’arborescence (sans rien modifier) et envoie l’index à kisk.')));
  page.append(h('div', { class: 'steps' },
    step(1, t('Brancher'), t('le disque USB, la clé ou la carte SD sur le PC.')),
    step(2, t('Télécharger'), t('le scanner (Linux ou Windows) ci-dessous.')),
    step(3, t('Lancer'), t('la commande avec l’adresse du serveur et le jeton.')),
    step(4, t('Étiqueter'), t('le disque apparaît avec son code KD-xxxx : imprimez son étiquette.'))));
  const tokIn = h('input', { class: 'input', type: 'password', placeholder: t('Collez le jeton pour l’insérer dans les commandes'), autocomplete: 'off',
    oninput: () => { token = tokIn.value.trim(); draw(); } });
  const tokCard = card(t('Serveur et jeton'), 'info', [
    h('div', { class: 'form-row' },
      field(t('Adresse du serveur kisk'), h('input', { class: 'input mono', value: url, readonly: true })),
      field(t('Jeton d’ingestion (KISK_TOKEN)'), tokIn, t('Facultatif : il reste dans cette page, rien n’est enregistré. Sinon, remplacez <JETON> à la main.')))]);
  const box = h('div', { class: 'grid' }), partages = h('div', { class: 'bloc-partages' });
  page.append(tokCard, box, partages);
  function draw() {
    const T = token || t('<JETON>');
    put(box, 
      card('Linux', 'terminal', [
        h('div', { class: 'btn-row' }, h('a', { class: 'btn btn-primary', href: '/api/v1/scanner/kisk-scan.py', download: 'kisk-scan.py' }, icon('download'), t('Télécharger {f}', { f: 'kisk-scan.py' })),
          h('span', { class: 'muted' }, t('Python 3, bibliothèque standard uniquement'))),
        h('div', { class: 'field-label', style: { 'margin-top': '14px' } }, t('Scanner tous les disques USB / SD branchés')),
        cmdBlock('python3 kisk-scan.py --server ' + url + ' --token ' + T),
        h('ul', { class: 'opt-list' },
          h('li', null, h('code', null, '--list'), h('span', null, t('liste les disques USB / SD détectés, sans rien envoyer'))),
          h('li', null, h('code', null, '--device sdb'), h('span', null, t('ne scanne que ce disque (nom du périphérique, voir --list)')))),
        h('div', { class: 'field-label', style: { 'margin-top': '14px' } }, t('Exemples')),
        cmdBlock('python3 kisk-scan.py --list'),
        cmdBlock('python3 kisk-scan.py --server ' + url + ' --token ' + T + ' --device sdb')]),
      card('Windows', 'windows', [
        h('div', { class: 'btn-row' }, h('a', { class: 'btn btn-primary', href: '/api/v1/scanner/kisk-scan.ps1', download: 'kisk-scan.ps1' }, icon('download'), t('Télécharger {f}', { f: 'kisk-scan.ps1' })),
          h('span', { class: 'muted' }, t('PowerShell 5 ou plus'))),
        h('div', { class: 'field-label', style: { 'margin-top': '14px' } }, t('Dans PowerShell, depuis le dossier du fichier téléchargé')),
        cmdBlock('powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server ' + url + ' -Token ' + T, 'PS>'),
        h('div', { class: 'note' }, icon('info'), h('div', null, t('« -ExecutionPolicy Bypass » ne s’applique qu’à cette exécution : la stratégie du poste n’est pas modifiée.')))]));
    put(partages, card(t('Partage de NAS déjà monté'), 'share', [
      h('p', { class: 'txt' }, t('Le plus simple est de déclarer le NAS dans « NAS et partages » : kisk lit alors ses partages tout seul. Le scanner sert quand ce n’est pas possible :')),
      h('ul', { class: 'puces' },
        h('li', null, t('le serveur kisk ne joint pas le NAS (autre réseau, pare-feu) ;')),
        h('li', null, t('l’export NFS exige un port source inférieur à 1024 et ne peut pas être réglé autrement.'))),
      h('div', { class: 'grid' },
        h('div', null, h('h3', { class: 'sous-titre' }, icon('terminal'), 'Linux'),
          h('div', { class: 'field-label' }, t('Dossier où le partage SMB ou NFS est monté')),
          cmdBlock('python3 kisk-scan.py --server ' + url + ' --token ' + T + ' --share /mnt/photos'),
          h('ul', { class: 'opt-list' },
            h('li', null, h('code', null, '--nas nas.example'), h('span', null, t('adresse du NAS telle que déclarée dans kisk, si le montage en utilise une autre'))),
            h('li', null, h('code', null, '--exclude ' + t('NOM')), h('span', null, t('dossier ou fichier à ignorer, répétable ; remplace la liste par défaut'))))),
        h('div', null, h('h3', { class: 'sous-titre' }, icon('windows'), 'Windows'),
          h('div', { class: 'field-label' }, t('Chemin UNC ou lecteur réseau, lu avec les droits de la session Windows')),
          cmdBlock('powershell -ExecutionPolicy Bypass -File kisk-scan.ps1 -Server ' + url + ' -Token ' + T + ' -Share \\\\nas.example\\photos', 'PS>'),
          h('ul', { class: 'opt-list' },
            h('li', null, h('code', null, '-Share Z:\\'), h('span', null, t('lecteur réseau déjà connecté'))),
            h('li', null, h('code', null, '-Nas nas.example'), h('span', null, t('adresse du NAS telle que déclarée dans kisk, si le montage en utilise une autre')))))),
      h('div', { class: 'note' }, icon('info'), h('div', null, t('Le NAS est reconnu à son adresse, ou créé s’il est inconnu. Seul le partage envoyé est remplacé ; le réglage de la connexion ne change jamais.')))]));
  }
  draw();
  if (qs && qs.get('partage')) return { node: page, title: t('Scanner'), mounted: () => setTimeout(() => partages.scrollIntoView({ block: 'start' })) };
  return { node: page, title: t('Scanner') };
}
function step(n, titre, txt) { return h('div', { class: 'step' }, h('span', { class: 'n' }, n), h('div', null, h('b', null, titre), h('span', null, txt))); }
function cmdBlock(cmd, prompt = '$') {
  const btn = h('button', { class: 'btn btn-sm', type: 'button', title: t('Copier la commande'), onclick: async () => {
    const ok = await copyText(cmd);
    if (ok) { put(btn, icon('check'), t('Copié')); setTimeout(() => put(btn, icon('copy'), t('Copier')), 1800); }
    else toast(t('Copie impossible : sélectionnez la commande et copiez-la à la main.'), 'error');
  } }, icon('copy'), t('Copier'));
  return h('div', { class: 'cmd' }, h('pre', null, h('span', { class: 'prompt' }, prompt + ' '), cmd), btn);
}
async function copyText(txt) {
  try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(txt); return true; } } catch { /* repli ci-dessous */ }
  const ta = h('textarea', { style: { position: 'fixed', left: '-9999px', top: '0' } }); ta.value = txt;
  document.body.appendChild(ta); ta.select();
  let ok = false; try { ok = document.execCommand('copy'); } catch { ok = false; }
  ta.remove(); return ok;
}

/* ------------------------------------------------------------------ utilisateur : barre du haut, menus (socle § 3.2) */
function majUtilisateur(moi) {
  K.moi = moi;
  MOI = moi;                                            // noyau.js : rôle lu par aLeRole() et par le socle
  const nom = (moi && moi.utilisateur) || t('utilisateur');
  const role = moi ? libRole(moi.role) : '';
  $('#tb-nom').textContent = nom;
  $('#tb-role').textContent = role;
  $('#tb-avatar').textContent = nom.replace(/^.*\\/, '').replace(/@.*/, '').slice(0, 1).toUpperCase() || '?';
  $('#tb-user').dataset.titre = $('#tb-user').title = t('Connecté : {u}', { u: nom + (role ? ' · ' + role : '') });
  document.body.classList.toggle('role-lecture', !peutModifier());
  const adm = $('#nav-admin');
  adm.innerHTML = socleNavAdmin();                      // HTML du socle (libellés échappés par esc())
  adm.hidden = false;
  remplirMenuUtilisateur($('#menu-user'), moi);
  signalMaj();
}
function basculerMenu(ouvrir) {
  const menu = $('#menu-user'), bt = $('#tb-user');
  const ouvert = ouvrir === undefined ? menu.hidden : ouvrir;
  menu.hidden = !ouvert;
  bt.setAttribute('aria-expanded', String(ouvert));
  if (ouvert) { const p = $('[role="menuitem"]', menu); if (p) p.focus(); }
}

/* ------------------------------------------------------------------ Administration › Réglages (#/settings)
   Réglages propres à kisk (GET/PUT /api/v1/settings) : règle d'alerte sur l'âge des scans ; adresse et version en
   lecture (variables du conteneur). Le reste de l'administration vient du socle (Accès & sécurité, Système…). */
async function viewSettings() {
  const T = window.t;   // clés reglages.* : dictionnaire du noyau (noyau.js)
  const [r, inst] = await Promise.all([api('/api/v1/settings'), api('/api/v1/instance').catch(() => ({}))]);
  const page = h('div', { class: 'page' }, pageHead(T('reglages.titre')));
  const champ = h('input', { class: 'input', type: 'number', min: 0, max: 3650, step: 1, id: 'rg-scan', value: String(r.alerte_scan_jours ?? 0) });
  const err = h('div', { class: 'form-erreur', role: 'alert' });
  const bt = h('button', { class: 'btn btn-primary', type: 'submit' }, icon('save'), t('Enregistrer'));
  const form = h('form', { class: 'form', novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    err.textContent = '';
    const v = Number(champ.value);
    if (!Number.isInteger(v) || v < 0 || v > 3650) { err.textContent = T('reglages.err'); return; }
    bt.disabled = true;
    try { await api('/api/v1/settings', { method: 'PUT', body: { alerte_scan_jours: v } }); toast(T('reglages.ok'), 'ok'); }
    catch (ex) { err.textContent = ex.message; }
    finally { bt.disabled = false; }
  } },
    field(T('reglages.scan_jours'), champ, T('reglages.scan_note')), err, h('div', { class: 'btn-row' }, bt));
  page.append(card(T('reglages.alertes'), 'clock', form),
    card(T('reglages.instance'), 'info', h('dl', { class: 'kv' },
      h('dt', null, T('reglages.url')), h('dd', null, h('span', { class: 'mono' }, inst.url || location.origin), h('div', { class: 'muted' }, T('reglages.env'))),
      h('dt', null, T('reglages.version')), h('dd', null, inst.version || '—'))));
  return { node: page, title: T('reglages.titre') };
}

/* écrans du socle (Accès & sécurité, Système, Mises à jour, Configuration, Alertes, Journal d'audit, À propos) :
   fonctions (conteneur, ctx) qui écrivent du HTML dans le conteneur ; ctx arrêté quand on quitte l'écran */
function vueSocle(nom) {
  return async () => {
    const e = SOCLE_ECRANS[nom];
    if (!aLeRole(e.role)) { replaceHash('#/'); setTimeout(() => route(true)); return { node: h('div'), title: '' }; }
    const node = h('div', { class: 'page socle-page' });
    const ctrl = new AbortController();
    const nettoyages = [];
    let actif = true;
    const ctx = {
      params: parseHash().qs,
      signal: ctrl.signal,
      actif: () => actif,
      surNettoyage: (fn) => nettoyages.push(fn),
      intervalle: (fn, ms) => { const id = setInterval(() => { if (actif && !document.hidden) fn(); }, ms); nettoyages.push(() => clearInterval(id)); },
    };
    return {
      node, title: t(e.titre),
      mounted() { e.fn(node, ctx); },
      destroy() { actif = false; ctrl.abort(); nettoyages.forEach((fn) => { try { fn(); } catch (x) { console.error(x); } }); },
    };
  };
}

/* ------------------------------------------------------------------ entrée dans l'appli / retour à la connexion */
let appliLancee = false, sessionExpiree = false, ancreRetour = '';
function entrerAppli(moi, ancre) {
  if (!moi) { afficherAcces(false, true); return; }    // « Aller à la connexion » depuis l'assistant
  sessionExpiree = false;
  majUtilisateur(moi);
  put($('#plein'));
  $('#plein').hidden = true;
  document.body.classList.remove('mode-plein');
  // replaceState ne déclenche pas hashchange : un seul rendu, par route() ci-dessous
  if (ancre && ancre !== '#' && ancre !== '#/' && location.hash !== ancre) history.replaceState(null, '', location.pathname + ancre);
  if (!appliLancee) {
    appliLancee = true;
    window.addEventListener('hashchange', () => { basculerMenu(false); route(); });
    // mises à jour : lues au démarrage puis toutes les heures (le serveur contrôle la source toutes les 6 h)
    setInterval(() => { if (!sessionExpiree && estAdmin()) chargerMaj(); }, 3600000);
    saveSel();
  }
  if (estAdmin()) chargerMaj();
  api('/api/v1/instance').then((c) => { K.config = c; $('#tb-ver').textContent = 'v' + (c.version || '?'); put($('#nav-foot'), t('Serveur '), h('b', null, c.url || location.origin)); }).catch(() => {});
  loadDisks(true).catch((e) => { if (e.status !== 401) { renderNavDisks(); toastErr(e, t('Liste des disques indisponible')); } });
  route(true);
}
// 401 sur un appel : l'écran courant s'arrête et la connexion s'affiche ; après connexion on revient à l'ancre
function sessionPerdue() {
  if (sessionExpiree || document.body.classList.contains('mode-plein')) return;
  sessionExpiree = true;
  ancreRetour = location.hash;
  if (K.view && K.view.destroy) K.view.destroy();
  K.view = null; K.viewKey = ''; K.seq++;
  basculerMenu(false);
  put($('#modal-root'));
  document.querySelectorAll('.voile-dlg, .dlg').forEach((x) => x.remove());   // fenêtres du socle
  afficherAcces(true);
}
// écran plein (socle/socle.js) : assistant de premier démarrage (aucun administrateur local) ou connexion
async function afficherAcces(expiree = false, forcerConnexion = false) {
  document.body.classList.add('mode-plein');
  const plein = $('#plein');
  plein.hidden = false;
  let etat, statut = null;
  try {
    etat = await api('/api/v1/auth/methods', { publique: true });
    if (etat.needs_enrollment && !etat.connecte && !forcerConnexion) statut = await api('/api/v1/setup/status', { publique: true });
  } catch (e) {
    put(plein, h('div', { class: 'plein-erreur' }, emptyBlock({ ico: 'alert', err: true, title: t('kisk injoignable'), text: e.message,
      actions: [h('button', { class: 'btn btn-primary', type: 'button', onclick: () => afficherAcces(expiree) }, icon('refresh'), t('Réessayer'))] })));
    return;
  }
  const ancre = ancreRetour || location.hash;
  ancreRetour = '';
  if (etat.connecte) { entrerAppli(etat.connecte, ancre); return; }
  document.title = (statut ? t('wiz.titre_page') : t('cnx.titre')) + ' — kisk';
  if (statut) ecranAssistant(plein, statut, { methodes: etat, surFin: (moi, vers) => entrerAppli(moi, vers || ancre) });
  else ecranConnexion(plein, etat, { ancre, expiree, surConnecte: (moi) => entrerAppli(moi, ancre) });
}

/* ------------------------------------------------------------------ démarrage */
function boot() {
  $('#tb-search').addEventListener('submit', (e) => {
    e.preventDefault();
    const q = $('#tb-q').value.trim();
    location.hash = buildHash('/recherche', { q });
  });
  $('#nav-toggle').addEventListener('click', () => { const on = !document.body.classList.contains('nav-open'); document.body.classList.toggle('nav-open', on); $('#nav-scrim').hidden = !on; });
  $('#nav-scrim').addEventListener('click', () => { document.body.classList.remove('nav-open'); $('#nav-scrim').hidden = true; });
  $('#nav-maj').addEventListener('click', () => { location.hash = '#/updates'; });
  $('#tb-user').addEventListener('click', (e) => { e.stopPropagation(); basculerMenu(); });
  $('#menu-user').addEventListener('click', (e) => {
    e.stopPropagation();
    const a = e.target.closest('[data-act]');
    if (!a) return;
    basculerMenu(false);
    if (a.dataset.act === 'deconnexion') deconnecterSocle();
    else if (a.dataset.act === 'compte') ouvrirMonCompte();
    else if (a.dataset.act === 'apropos') location.hash = '#/about';
  });
  document.addEventListener('click', () => { if (!$('#menu-user').hidden) basculerMenu(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#menu-user').hidden) { basculerMenu(false); $('#tb-user').focus(); } });
  // le thème suit aussi la balise color-scheme (contrôles natifs du navigateur)
  const meta = () => { const m = document.querySelector('meta[name="color-scheme"]'); if (m) m.setAttribute('content', kyTheme.actuel() === 'clair' ? 'light' : 'dark'); };
  kyTheme.surChangement(meta); meta();
  // motif d'un refus Keycloak (?erreur=…) : lu une fois, puis retiré de l'URL
  const erreur = new URLSearchParams(location.search).get('erreur');
  if (erreur !== null) { ERREUR_RETOUR = erreur; history.replaceState(null, '', location.pathname + location.hash); }
  afficherAcces();
}

/* outils partagés avec noyau.js (toast, perte de session) */
window.KISK = { ROUTES, parseHash, buildHash, replaceHash, route, labelsHref, saveSel, loadDisks, codeChip, bar, pct, safeColor, kindOf, stat, noDiskBlock,
  peutModifier, nomSur, bdi, boutonLien, K, h, s, put, icon, $, api, ApiError, estAdmin, toast, toastErr, confirmBox, loadingBlock, emptyBlock, card, field, pageHead, copyText, fmtDate, fmtAgo, nfmt, t, tp, trErr, sessionPerdue };
document.addEventListener('DOMContentLoaded', boot);
})();
