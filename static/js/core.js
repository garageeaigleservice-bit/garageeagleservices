/* EAGLE SERVICES — noyau : templating sûr, API, formatage, icônes, toasts, modales */
(function () {
  'use strict';
  const E = (window.E = { pages: {}, state: { user: null, settings: {}, token: null } });

  /* ---------- HTML auto-échappé : toute valeur interpolée est échappée sauf E.raw() ---------- */
  class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
  const raw = (s) => new Raw(String(s ?? ''));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const toHtml = (v) => (v == null || v === false ? '' : v instanceof Raw ? v.s : Array.isArray(v) ? v.map(toHtml).join('') : esc(v));
  const html = (strs, ...vals) => new Raw(strs.reduce((a, s, i) => a + s + (i < vals.length ? toHtml(vals[i]) : ''), ''));
  Object.assign(E, { Raw, raw, esc, html, toHtml });
  E.mount = (el, r) => { el.innerHTML = toHtml(r); return el; };
  E.$ = (s, r = document) => r.querySelector(s);
  E.$$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  E.on = (root, ev, sel, fn) => root.addEventListener(ev, (e) => { const t = e.target.closest(sel); if (t && root.contains(t)) fn(e, t); });
  E.debounce = (fn, ms = 250) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  E.reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  E.sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  /* ---------- icônes (traits 24×24) ---------- */
  const I = {
    dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1"/>',
    car: '<path d="M5 17H3a1 1 0 0 1-1-1v-4l2.2-4.4A2 2 0 0 1 6 6.5h12a2 2 0 0 1 1.8 1.1L22 12v4a1 1 0 0 1-1 1h-2"/><circle cx="7.5" cy="17" r="2"/><circle cx="16.5" cy="17" r="2"/><path d="M9.5 17h5M2 12h20"/>',
    wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    file: '<path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
    receipt: '<path d="M5 2v20l2.5-1.5L10 22l2-1.5L14 22l2.5-1.5L19 22V2l-2.5 1.5L14 2l-2 1.5L10 2 7.5 3.5z"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    clipboard: '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2M9 12l2 2 4-4"/>',
    grad: '<path d="M22 10 12 5 2 10l10 5z"/><path d="M6 12v5c3 2.5 9 2.5 12 0v-5M22 10v6"/>',
    wallet: '<path d="M20 12V8a2 2 0 0 0-2-2H5a2 2 0 0 1 0-4h12v4"/><path d="M3 5v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4"/><path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>',
    package: '<path d="m7.5 4.3 9 5.2M21 8v8a2 2 0 0 1-1 1.7l-7 4a2 2 0 0 1-2 0l-7-4A2 2 0 0 1 3 16V8a2 2 0 0 1 1-1.7l7-4a2 2 0 0 1 2 0l7 4A2 2 0 0 1 21 8z"/><path d="M3.3 7 12 12l8.7-5M12 22V12"/>',
    chart: '<path d="M3 3v18h18"/><path d="M7 15v3M12 9v9M17 5v13"/>',
    team: '<circle cx="9" cy="7" r="3.5"/><path d="M2 21v-1.5a5.5 5.5 0 0 1 5.5-5.5h3A5.5 5.5 0 0 1 16 19.500V21"/><path d="M19 8v6M16 11h6"/>',
    bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', check: '<path d="M20 6 9 17l-5-5"/>',
    chevR: '<path d="m9 18 6-6-6-6"/>', chevD: '<path d="m6 9 6 6 6-6"/>', chevL: '<path d="m15 18-6-6 6-6"/>',
    trash: '<path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    print: '<path d="M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
    share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/>',
    eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>', menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    phone: '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.500 19.500 0 0 1-6-6A19.800 19.800 0 0 1 2.100 4.200 2 2 0 0 1 4.100 2h3a2 2 0 0 1 2 1.700c.1 1 .4 1.900.7 2.800a2 2 0 0 1-.5 2.100L8.100 9.900a16 16 0 0 0 6 6l1.300-1.300a2 2 0 0 1 2.100-.4c.9.300 1.800.6 2.800.7a2 2 0 0 1 1.700 2z"/>',
    mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
    warn: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.700 3.900a2 2 0 0 0-3.400 0zM12 9v4M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    filter: '<path d="M22 3H2l8 9.500V19l4 2v-8.500z"/>', refresh: '<path d="M21 12a9 9 0 0 0-15-6.700L3 8M3 3v5h5M3 12a9 9 0 0 0 15 6.700L21 16M21 21v-5h-5"/>',
    tag: '<path d="M20.600 13.400 13.400 20.600a2 2 0 0 1-2.800 0L2 12V2h10l8.600 8.600a2 2 0 0 1 0 2.800z"/><circle cx="7" cy="7" r="1.500"/>',
    qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3M21 14v.01M14 21h3M21 17v4"/>',
    lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>', key: '<circle cx="8" cy="15" r="4"/><path d="m10.800 12.200 9.700-9.700M18 5l3 3M15 8l2 2"/>',
    phoneS: '<rect x="6" y="2" width="12" height="20" rx="2.500"/><path d="M11 18h2"/>', clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    trend: '<path d="m22 7-8.500 8.500-5-5L2 17"/><path d="M16 7h6v6"/>', dollar: '<path d="M12 2v20M17 5H9.500a3.500 3.500 0 0 0 0 7h5a3.500 3.500 0 0 1 0 7H6"/>',
    card: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/>', flag: '<path d="M4 22V4M4 4h13l-2 4 2 4H4"/>',
    chat: '<path d="M21 11.500a8.400 8.400 0 0 1-9 8.400 8.500 8.500 0 0 1-3.700-.8L3 21l1.900-5.300A8.400 8.400 0 0 1 12 3a8.500 8.500 0 0 1 9 8.500z"/>',
    copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.500" cy="8.500" r="1.500"/><path d="m21 15-5-5L5 21"/>',
    pen: '<path d="M12 20h9M16.500 3.500a2.100 2.100 0 0 1 3 3L7 19l-4 1 1-4z"/><path d="m3 20 3-3"/>', arrowR: '<path d="M5 12h14M12 5l7 7-7 7"/>',
    box: '<path d="M21 8v13H3V8M1 3h22v5H1zM10 12h4"/>', building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M16 6h.01M12 6h.01M8 10h.01M16 10h.01M12 10h.01M8 14h.01M16 14h.01M12 14h.01"/>',
    history: '<path d="M3 3v5h5"/><path d="M3.050 13A9 9 0 1 0 6 5.300L3 8"/><path d="M12 7v5l4 2"/>', link: '<path d="M10 13a5 5 0 0 0 7.500.5l3-3a5 5 0 0 0-7-7l-1.700 1.700"/><path d="M14 11a5 5 0 0 0-7.500-.5l-3 3a5 5 0 0 0 7 7l1.700-1.700"/>',
    panel: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>', stamp: '<path d="M5 22h14M19 18H5v-2a3 3 0 0 1 3-3h1a2 2 0 0 0 2-2V9a3 3 0 1 1 2 0v2a2 2 0 0 0 2 2h1a3 3 0 0 1 3 3z"/>',
    camera: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    cog: '<circle cx="12" cy="12" r="2.500"/><path d="M12 2v3M12 19v3M4.900 4.900 7 7M17 17l2.100 2.100M2 12h3M19 12h3M4.900 19.100 7 17M17 7l2.100-2.100"/>',
    sparkle: '<path d="M12 3l1.900 5.800L20 11l-6.100 2.200L12 19l-1.900-5.800L4 11l6.100-2.200z"/>', db: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.700 4 3 9 3s9-1.300 9-3V5M3 12c0 1.700 4 3 9 3s9-1.300 9-3"/>',
    bolt: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>', fuel: '<path d="M3 22V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v17M3 22h12M15 10h2a2 2 0 0 1 2 2v4a1.500 1.500 0 0 0 3 0V8l-3-3M6 8h6"/>',
  };
  E.icons = I;
  E.icon = (n, s = 18, cls = '') => raw(`<svg class="ico ${cls}" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[n] || I.info}</svg>`);

  /* ---------- formatage ---------- */
  const nf2 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const nf0 = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 });
  const nf = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 });
  E.sym = () => E.state.settings.currency_symbol || '$';
  E.money = (x, dec = true) => (x == null || x === '' ? '—' : (dec ? nf2 : nf0).format(Number(x)) + ' ' + E.sym());
  E.num = (x) => (x == null || x === '' ? '—' : nf.format(Number(x)));
  E.int = (x) => (x == null || x === '' ? '—' : nf0.format(Number(x)));
  E.date = (s) => (s ? s.slice(0, 10).split('-').reverse().join('/') : '—');
  const utc = (s) => new Date(String(s).replace(' ', 'T') + (String(s).includes('Z') || /[+-]\d\d:?\d\d$/.test(s) ? '' : 'Z'));
  E.dt = (s) => (s ? utc(s).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—');
  E.ago = (s) => { if (!s) return '—'; const d = (Date.now() - utc(s)) / 1000; if (d < 60) return 'à l’instant'; if (d < 3600) return `il y a ${Math.floor(d / 60)} min`; if (d < 86400) return `il y a ${Math.floor(d / 3600)} h`; if (d < 604800) return `il y a ${Math.floor(d / 86400)} j`; return E.date(s); };
  E.today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
  E.addDays = (iso, n) => { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
  E.initials = (n) => (n || '?').split(/\s+/).slice(0, 2).map((x) => x[0]).join('').toUpperCase();
  E.km = (x) => (x == null || x === '' ? '—' : nf0.format(x) + ' km');
  E.can = (p) => !!E.state.user && E.state.user.perms.includes(p);
  E.canAny = (...p) => p.some(E.can);

  const BADGES = {
    wo: { receptionne: ['b-info', 'Réceptionné'], diagnostic: ['b-orange', 'En diagnostic'], reparation: ['b-info', 'En réparation'], attente_pieces: ['b-warn', 'Attente de pièces'], termine: ['b-ok', 'Terminé'], livre: ['b-muted', 'Livré'] },
    inv: { emise: ['b-info', 'Émise'], partielle: ['b-warn', 'Partiellement payée'], payee: ['b-ok', 'Payée'], annulee: ['b-danger', 'Annulée'], avoir: ['b-orange', 'Avoir'] },
    pro: { brouillon: ['b-muted', 'Brouillon'], envoye: ['b-info', 'Envoyé'], valide: ['b-ok', 'Validé'], refuse: ['b-danger', 'Refusé'], converti: ['b-orange', 'Converti'] },
    cause: { ouvert: ['b-warn', 'Ouvert'], confirme: ['b-info', 'Confirmé'], clos: ['b-ok', 'Clos'] },
    due: { retard: ['b-danger', 'En retard'], bientot: ['b-warn', 'Bientôt'], ok: ['b-ok', 'À jour'] },
    prio: { basse: ['b-muted', 'Basse'], normale: ['b-info', 'Normale'], haute: ['b-orange', 'Haute'], urgente: ['b-danger', 'Urgente'] },
    gen: { actif: ['b-ok', 'Actif'], 'congé': ['b-warn', 'Congé'], parti: ['b-muted', 'Parti'], 'terminé': ['b-muted', 'Terminé'], 'abandonné': ['b-danger', 'Abandonné'] },
  };
  E.badge = (kind, v) => { const b = (BADGES[kind] || {})[v] || ['b-muted', v || '—']; return html`<span class="badge ${b[0]}">${b[1]}</span>`; };
  E.badgeLabel = (kind, v) => ((BADGES[kind] || {})[v] || [0, v])[1];
  E.WO_STATUS = Object.keys(BADGES.wo);

  /* ---------- API ---------- */
  class ApiErr extends Error { constructor(m, status, code, fields) { super(m); this.status = status; this.code = code; this.fields = fields || {}; } }
  E.ApiErr = ApiErr;
  let refreshing = null;
  E.refresh = () => {
    if (!refreshing) {
      refreshing = fetch('/api/auth/refresh', { method: 'POST', headers: { 'X-Requested-With': 'EagleApp' } })
        .then(async (r) => { if (!r.ok) throw new ApiErr('Session expirée', 401); const j = await r.json(); E.state.token = j.access_token; E.state.user = j.user; return j; })
        .finally(() => { refreshing = null; });
    }
    return refreshing;
  };
  const CACHE = 'eagle_cache_';
  const outbox = () => { try { return JSON.parse(localStorage.getItem('eagle_outbox') || '[]'); } catch { return []; } };
  const setOutbox = (a) => { try { localStorage.setItem('eagle_outbox', JSON.stringify(a)); } catch { /* quota */ } E.updateOffline && E.updateOffline(); };
  E.outboxCount = () => outbox().length;

  E.api = async (path, o = {}) => {
    const method = (o.method || 'GET').toUpperCase();
    const headers = { Accept: 'application/json' };
    if (E.state.token) headers.Authorization = 'Bearer ' + E.state.token;
    let body;
    if (o.form) body = o.form;
    else if (o.body !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(o.body); }
    let res;
    try { res = await fetch(path, { method, headers, body }); }
    catch (e) {
      if (method === 'GET') { try { const c = sessionStorage.getItem(CACHE + path); if (c) return Object.assign(JSON.parse(c), { _offline: true }); } catch { /* */ } throw new ApiErr('Hors ligne : données indisponibles', 0, 'offline'); }
      if (!o.form && !o.noQueue) { const q = outbox(); q.push({ method, path, body: o.body, at: Date.now() }); setOutbox(q); E.toast('Enregistré hors ligne — synchronisation automatique au retour du réseau', { type: 'warn', title: 'Mode hors ligne' }); return { queued: true }; }
      throw new ApiErr('Réseau indisponible', 0, 'offline');
    }
    if (res.status === 401 && !o._retried && path !== '/api/auth/login') {
      try { await E.refresh(); return E.api(path, { ...o, _retried: true }); } catch { E.forceLogout && E.forceLogout(); throw new ApiErr('Session expirée', 401, 'token_expired'); }
    }
    if (o.blob) { if (!res.ok) throw new ApiErr('Erreur ' + res.status, res.status); return res.blob(); }
    let data = null;
    try { data = await res.json(); } catch { /* corps vide */ }
    if (!res.ok) {
      if (res.status === 403 && data && data.code === 'must_change_password') E.mustChangePassword && E.mustChangePassword();
      throw new ApiErr((data && data.error) || 'Erreur ' + res.status, res.status, data && data.code, data && data.fields);
    }
    if (method === 'GET') { try { const s = JSON.stringify(data); if (s.length < 250000) sessionStorage.setItem(CACHE + path, s); } catch { /* quota */ } }
    return data;
  };
  E.flushOutbox = async () => {
    const q = outbox(); if (!q.length || !navigator.onLine || !E.state.token) return;
    setOutbox([]); let ok = 0; const failed = [];
    for (const it of q) { try { await E.api(it.path, { method: it.method, body: it.body, noQueue: true }); ok++; } catch (e) { if (e.status === 0) failed.push(it); } }
    if (failed.length) setOutbox(failed);
    if (ok) { E.toast(`${ok} opération(s) synchronisée(s)`, { type: 'success', title: 'Synchronisation terminée' }); E.route && E.route(true); }
  };

  /* ---------- toasts ---------- */
  E.toast = (msg, { type = 'success', title, ttl = 4200 } = {}) => {
    const box = E.$('#toasts'); const t = document.createElement('div');
    t.className = 'toast ' + (type === 'success' ? '' : type); t.style.setProperty('--life', ttl + 'ms'); t.setAttribute('role', 'status');
    const ic = { success: 'check', error: 'x', warn: 'warn', info: 'info' }[type] || 'check';
    t.innerHTML = html`<div class="ti">${E.icon(ic, 16)}</div><div><b>${title || { success: 'Succès', error: 'Erreur', warn: 'Attention', info: 'Information' }[type]}</b><span>${msg}</span></div>`.s;
    box.appendChild(t); while (box.children.length > 4) box.firstChild.remove();
    const kill = () => { t.classList.add('out'); setTimeout(() => t.remove(), 300); };
    t.addEventListener('click', kill); setTimeout(kill, ttl);
  };
  E.error = (e) => E.toast(e && e.message ? e.message : String(e), { type: 'error', ttl: 6500 });

  /* ---------- modales ---------- */
  E.modal = ({ title, sub, body, footer, width = 640, cls = '', onClose, dismiss = true } = {}) => {
    const bd = document.createElement('div'); bd.className = 'modal-bd';
    bd.innerHTML = html`<div class="modal ${cls}" style="--w:${width}px" role="dialog" aria-modal="true" aria-label="${title}">
      <div class="modal-h"><div><h3>${title}</h3>${sub ? html`<small>${sub}</small>` : ''}</div><button class="btn ghost icon sm" data-close aria-label="Fermer">${E.icon('x')}</button></div>
      <div class="modal-b"></div>${footer === false ? '' : raw('<div class="modal-f"></div>')}</div>`.s;
    E.$('#modals').appendChild(bd);
    const m = E.$('.modal', bd), b = E.$('.modal-b', m), f = E.$('.modal-f', m);
    const set = (el, c) => { if (!el || c == null) return; if (c instanceof Node) { el.innerHTML = ''; el.appendChild(c); } else el.innerHTML = toHtml(c); };
    set(b, body); set(f, footer);
    let closed = false;
    const close = (val) => { if (closed) return; closed = true; bd.classList.add('closing'); m.classList.add('closing'); document.removeEventListener('keydown', key); setTimeout(() => { bd.remove(); onClose && onClose(val); }, E.reduced ? 0 : 190); };
    const key = (e) => { if (e.key === 'Escape' && dismiss && bd === E.$$('.modal-bd').pop()) close(); };
    document.addEventListener('keydown', key);
    bd.addEventListener('mousedown', (e) => { if (e.target === bd && dismiss) close(); });
    bd.addEventListener('click', (e) => { if (e.target.closest('[data-close]')) close(); });
    setTimeout(() => { const f1 = E.$('input:not([type=hidden]):not([type=checkbox]),select,textarea', b); f1 && f1.focus({ preventScroll: true }); }, 60);
    return { el: bd, modal: m, body: b, foot: f, close, set: (c) => set(b, c), setFooter: (c) => set(f, c) };
  };
  E.confirm = ({ title = 'Confirmation', message, confirmText = 'Confirmer', danger = false, icon = 'warn' } = {}) => new Promise((res) => {
    const m = E.modal({ title, width: 440, body: html`<div style="display:flex;gap:14px"><div class="dotico ${danger ? 'danger' : 'warn'}">${E.icon(icon)}</div><div style="padding-top:4px">${message}</div></div>`,
      footer: html`<button class="btn" data-close>Annuler</button><button class="btn ${danger ? 'danger' : 'primary'}" data-ok>${confirmText}</button>`, onClose: (v) => res(v === true) });
    E.$('[data-ok]', m.el).addEventListener('click', () => m.close(true));
  });
  E.prompt = ({ title, label, required = true, multiline = true, confirmText = 'Valider', placeholder = '', value = '' } = {}) => new Promise((res) => {
    const m = E.modal({ title, width: 480, body: html`<div class="field"><label>${label}${required ? html` <span class="req">*</span>` : ''}</label>${multiline ? html`<textarea class="textarea" id="pv" placeholder="${placeholder}">${value}</textarea>` : html`<input class="input" id="pv" value="${value}" placeholder="${placeholder}">`}<div class="err" id="pe" hidden></div></div>`,
      footer: html`<button class="btn" data-close>Annuler</button><button class="btn primary" data-ok>${confirmText}</button>`, onClose: (v) => res(typeof v === 'string' ? v : null) });
    E.$('[data-ok]', m.el).addEventListener('click', () => { const v = E.$('#pv', m.el).value.trim(); if (required && !v) { const e = E.$('#pe', m.el); e.textContent = 'Ce champ est obligatoire'; e.hidden = false; return; } m.close(v); });
  });
  E.busy = async (btn, fn) => { if (!btn) return fn(); const old = btn.innerHTML; btn.disabled = true; btn.innerHTML = '<span class="spin"></span>'; try { return await fn(); } finally { btn.disabled = false; btn.innerHTML = old; } };

  /* ---------- compteurs animés & ondulations ---------- */
  E.count = (el, to, fmt = E.int, dur = 1000) => {
    to = Number(to) || 0; if (E.reduced || to === 0) { el.textContent = fmt(to); return; }
    const t0 = performance.now(); const step = (t) => { const p = Math.min((t - t0) / dur, 1); el.textContent = fmt(to * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(step); }; requestAnimationFrame(step);
  };
  E.countAll = (root = document) => E.$$('[data-count]', root).forEach((el) => E.count(el, el.dataset.count, el.dataset.money ? (v) => E.money(v, el.dataset.money === '2') : E.int));
  document.addEventListener('pointerdown', (e) => {
    const b = e.target.closest('.btn.primary,.btn.accent'); if (!b || E.reduced) return;
    const r = b.getBoundingClientRect(), s = Math.max(r.width, r.height), sp = document.createElement('span'); sp.className = 'ripple';
    sp.style.cssText = `width:${s}px;height:${s}px;left:${e.clientX - r.left - s / 2}px;top:${e.clientY - r.top - s / 2}px`; b.appendChild(sp); setTimeout(() => sp.remove(), 600);
  });
  E.download = (blob, name) => { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500); };
  E.copy = async (t) => { try { await navigator.clipboard.writeText(t); E.toast('Copié dans le presse-papiers', { ttl: 2000 }); } catch { E.toast(t, { type: 'info', title: 'Copiez ce lien' }); } };
})();
