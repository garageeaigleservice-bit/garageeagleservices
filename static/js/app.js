/* EAGLE SERVICES — application : routage, navigation, barre supérieure, recherche globale, thème, hors-ligne */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;

  /* ---------- navigation (filtrée par permissions) ---------- */
  const NAV = [
    { id: 'dashboard', label: 'Tableau de bord', icon: 'dashboard', perm: ['dashboard.view'] },
    { id: 'my-space', label: 'Mon espace', icon: 'grad', perm: ['trainee.self'], role: 'stagiaire' },
    { section: 'Garage' },
    { id: 'clients', label: 'Clients', icon: 'users', perm: ['clients.read'] },
    { id: 'vehicles', label: 'Véhicules', icon: 'car', perm: ['vehicles.read'] },
    { id: 'workorders', label: 'Interventions', icon: 'wrench', perm: ['workorders.read', 'workorders.read_own'] },
    { group: 'tech', label: 'Atelier technique', icon: 'activity', perm: ['diagnostics.write', 'diagnostics.read', 'parts.read'], items: [
      { id: 'diag-pro', label: 'Diagnostic avancé', perm: ['diagnostics.write'] }, { id: 'parts', label: 'Pièces & VIN', perm: ['parts.read'] },
      { id: 'dtc', label: 'Codes défaut OBD', perm: ['diagnostics.read', 'parts.read'] }] },
    { group: 'documents', label: 'Documents', icon: 'file', perm: ['invoices.read', 'proformas.read', 'diagnostics.read', 'causes.read', 'maintenance.read', 'labels.read', 'reports.read', 'evaluations.read'], items: [
      { id: 'documents', label: 'Centre de documents', perm: ['invoices.read', 'proformas.read', 'diagnostics.read', 'causes.read', 'maintenance.read', 'labels.read', 'reports.read', 'evaluations.read'] },
      { id: 'invoices', label: 'Factures', perm: ['invoices.read'] }, { id: 'proformas', label: 'Pro forma', perm: ['proformas.read'] },
      { id: 'diagnostics', label: 'Reçus de diagnostic', perm: ['diagnostics.read'] }, { id: 'causes', label: 'Bons de cause', perm: ['causes.read'] },
      { id: 'maintenance', label: 'Fiches d’entretien', perm: ['maintenance.read'] }, { id: 'labels', label: 'Étiquettes', perm: ['labels.read'] },
      { id: 'evaluations', label: 'Fiches de cotation', perm: ['evaluations.read'] }] },
    { id: 'maintenance-due', label: 'Entretiens à prévoir', icon: 'calendar', perm: ['maintenance.read'] },
    { section: 'Gestion' },
    { group: 'finance', label: 'Finance', icon: 'wallet', perm: ['payments.read', 'expenses.read', 'cash.read'], items: [
      { id: 'payments', label: 'Paiements', perm: ['payments.read'] }, { id: 'expenses', label: 'Dépenses', perm: ['expenses.read'] }, { id: 'cash', label: 'Caisse', perm: ['cash.read'] }] },
    { group: 'stockg', label: 'Stock & achats', icon: 'package', perm: ['stock.read', 'purchases.read'], items: [
      { id: 'stock', label: 'Articles & mouvements', perm: ['stock.read'] }, { id: 'suppliers', label: 'Fournisseurs', perm: ['purchases.read'] }, { id: 'purchases', label: 'Achats', perm: ['purchases.read'] }] },
    { group: 'team', label: 'Équipe', icon: 'team', perm: ['staff.read', 'trainees.read'], items: [
      { id: 'staff', label: 'Personnel', perm: ['staff.read'] }, { id: 'trainees', label: 'Stagiaires', perm: ['trainees.read'] }] },
    { id: 'reports', label: 'Rapports', icon: 'chart', perm: ['reports.read'] },
    { section: 'Administration' },
    { group: 'admin', label: 'Sécurité', icon: 'shield', perm: ['users.manage', 'roles.manage', 'audit.read', 'backup.manage'], items: [
      { id: 'users', label: 'Utilisateurs', perm: ['users.manage'] }, { id: 'roles', label: 'Rôles & permissions', perm: ['users.manage', 'roles.manage'] },
      { id: 'audit', label: 'Journal d’audit', perm: ['audit.read'] }, { id: 'logins', label: 'Connexions', perm: ['audit.read'] }, { id: 'backups', label: 'Sauvegardes', perm: ['backup.manage'] }] },
    { id: 'settings', label: 'Paramètres', icon: 'gear', perm: ['settings.manage'] },
  ];
  const ALL_ROUTES = { notifications: 'Notifications', profile: 'Mon profil' };
  NAV.forEach((n) => { if (n.id) ALL_ROUTES[n.id] = n.label; (n.items || []).forEach((i) => { ALL_ROUTES[i.id] = i.label; }); });
  const allowed = (n) => (!n.role || E.state.user.role === n.role) && (!n.perm || E.canAny(...n.perm));
  const flat = () => NAV.flatMap((n) => (n.items ? n.items.filter(allowed).map((i) => ({ ...i, icon: n.icon, group: n.label })) : n.id && allowed(n) ? [n] : []));

  const home = () => { const f = flat(); const pref = ['dashboard', 'my-space', 'workorders', 'clients', 'invoices'].find((id) => f.some((x) => x.id === id)); return pref || (f[0] && f[0].id) || 'profile'; };

  /* ---------- thème ---------- */
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* */ } } };
  const setTheme = (t) => { document.documentElement.dataset.theme = t; store.set('eagle_theme', t); const m = $('meta[name=theme-color]'); m && (m.content = t === 'dark' ? '#060e20' : '#0b1b3a'); };
  setTheme(store.get('eagle_theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  if (E.reduced) document.documentElement.classList.add('reduced');

  /* ---------- hors-ligne ---------- */
  E.updateOffline = () => {
    const b = $('#offline'); if (!b) return; const n = E.outboxCount(), off = !navigator.onLine;
    b.hidden = !off && !n;
    b.innerHTML = off ? `${html`${icon('warn', 16)} Mode hors ligne — les données consultées restent disponibles et vos saisies sont mises en file d’attente${n ? ` (${n} en attente)` : ''}.`.s}` : `${html`${icon('refresh', 16)} ${n} opération(s) en attente de synchronisation…`.s}`;
  };
  window.addEventListener('online', () => { E.updateOffline(); E.flushOutbox(); });
  window.addEventListener('offline', E.updateOffline);

  /* ---------- session ---------- */
  E.forceLogout = () => { E.state.token = null; E.state.user = null; clearInterval(E._bell); try { sessionStorage.clear(); } catch { /* */ } E.stopped = true; location.hash = '#/login'; E.showLogin('Votre session a expiré. Veuillez vous reconnecter.'); };
  E.logout = async () => { try { await E.api('/api/auth/logout', { method: 'POST', noQueue: true }); } catch { /* */ } E.state.token = null; E.state.user = null; clearInterval(E._bell); try { sessionStorage.clear(); } catch { /* */ } E.stopped = true; location.hash = '#/login'; E.showLogin(); };
  E.mustChangePassword = () => { E.state.user && (E.state.user.must_change_password = true); E.showForceChange(); };

  E.applySettings = () => {
    const s = E.state.settings; document.title = `${s.garage_name || 'EAGLE SERVICES'} — Gestion de garage`;
    const b = $('.sb-brand'); if (b) b.innerHTML = html`<img src="${s.logo_url || '/static/img/logo.png'}" alt="Logo"><div><b>${(s.garage_name || 'EAGLE SERVICES').toUpperCase()}</b><small>${(s.garage_tagline || '').toUpperCase()}</small></div>`.s;
  };

  E.onAuthed = async () => {
    E.stopped = false;
    try { E.state.settings = await E.api('/api/settings'); } catch { E.state.settings = E.state.settings || {}; }
    if (E.state.user.must_change_password) return E.showForceChange();
    buildShell(); E.flushOutbox(); E.refreshBell(); clearInterval(E._bell); E._bell = setInterval(E.refreshBell, 90000);
    const h = location.hash; if (!h || /^#\/(login|forgot|reset)/.test(h) || h === '#/') location.hash = '#/' + home(); else E.route();
  };

  /* ---------- coque ---------- */
  function buildShell() {
    $('#auth').hidden = true; $('#boot').hidden = true; $('#app').hidden = false; $('#auth').innerHTML = '';
    const u = E.state.user, nav = $('#sidebar');
    const leaf = (i, ic) => html`<a class="nav-item" href="#/${i.id}" data-route="${i.id}">${ic ? icon(ic, 19) : ''}<span>${i.label}</span></a>`;
    nav.innerHTML = html`<div class="sb-brand"></div><nav class="sb-nav" id="sbnav"><div class="sb-indicator" id="ind"></div>
      ${NAV.map((n, k) => {
        if (n.section) { const nxt = NAV.slice(k + 1).find((x) => x.section || allowed(x)); return nxt && !nxt.section ? html`<div class="sb-label">${n.section.toUpperCase()}</div>` : ''; }
        if (!allowed(n)) return '';
        if (n.items) { const its = n.items.filter(allowed); return its.length ? html`<button class="nav-item" data-group="${n.group}">${icon(n.icon, 19)}<span>${n.label}</span>${icon('chevR', 14, 'chev')}</button><div class="nav-sub" data-sub="${n.group}">${its.map((i) => leaf(i))}</div>` : ''; }
        return leaf(n, n.icon);
      })}</nav><div class="sb-foot">${icon('shield', 14)}<span>Session sécurisée</span></div>`.s;
    E.applySettings();
    $('#topbar').innerHTML = html`<button class="icon-btn" id="burger" aria-label="Menu">${icon('menu', 20)}</button><div class="tb-title" id="ttl"></div><div class="tb-spacer"></div>
      <button class="search-btn" id="sb" aria-label="Recherche globale">${icon('search', 16)}<span>Rechercher client, véhicule, facture…</span><kbd class="tag">Ctrl K</kbd></button>
      <button class="icon-btn" id="theme" aria-label="Changer de thème">${icon('moon', 19)}</button>
      <div class="rel"><button class="icon-btn" id="bell" aria-label="Notifications">${icon('bell', 19)}<span class="dot" id="bdot" hidden>0</span></button><div class="menu" id="bmenu" hidden style="min-width:340px"></div></div>
      <div class="rel"><button class="user-chip" id="uc" aria-haspopup="true">${E.avatar(u.full_name)}<div style="text-align:left"><b>${u.full_name}</b><small>${u.role_name}</small></div></button>
      <div class="menu" id="umenu" hidden><a href="#/profile">${icon('user', 16)} Mon profil</a><a href="#/notifications">${icon('bell', 16)} Notifications</a><hr><button id="lo">${icon('logout', 16)} Se déconnecter</button></div></div>`.s;
    $('#theme').innerHTML = icon(document.documentElement.dataset.theme === 'dark' ? 'sun' : 'moon', 19).s;
    wire();
  }
  function wire() {
    const app = $('#app'), nav = $('#sidebar');
    $('#burger').onclick = () => { if (innerWidth <= 900) app.classList.toggle('open'); else { app.classList.toggle('collapsed'); store.set('eagle_collapsed', app.classList.contains('collapsed') ? '1' : '0'); setTimeout(moveInd, 320); } };
    if (store.get('eagle_collapsed') === '1' && innerWidth > 900) app.classList.add('collapsed');
    $('#scrim').onclick = () => app.classList.remove('open');
    $('#theme').onclick = () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; setTheme(t); $('#theme').innerHTML = icon(t === 'dark' ? 'sun' : 'moon', 19).s; };
    $('#sb').onclick = openPalette;
    $('#lo').onclick = () => E.logout();
    const toggle = (btn, menu) => { btn.onclick = (e) => { e.stopPropagation(); const was = menu.hidden; $$('.menu', $('#topbar')).forEach((m) => { m.hidden = true; }); menu.hidden = !was; if (!menu.hidden && menu.id === 'bmenu') loadBellMenu(); }; };
    toggle($('#bell'), $('#bmenu')); toggle($('#uc'), $('#umenu'));
    document.addEventListener('click', () => $$('.menu', $('#topbar')).forEach((m) => { m.hidden = true; }));
    $('#umenu').addEventListener('click', () => { $('#umenu').hidden = true; });
    nav.addEventListener('click', (e) => {
      const g = e.target.closest('[data-group]'); if (g) { toggleGroup(g.dataset.group); return; }
      if (e.target.closest('a.nav-item')) app.classList.remove('open');
    });
    window.addEventListener('resize', E.debounce(moveInd, 150));
  }
  const toggleGroup = (id, force) => {
    const b = $(`[data-group="${id}"]`), s = $(`[data-sub="${id}"]`); if (!b || !s) return;
    const open = force != null ? force : !b.classList.contains('open'); b.classList.toggle('open', open);
    s.style.height = open ? s.scrollHeight + 'px' : '0px'; setTimeout(moveInd, E.reduced ? 0 : 380);
  };
  function moveInd() {
    const ind = $('#ind'), a = $('#sbnav a.nav-item.active'); if (!ind) return;
    if (!a || !a.offsetParent) { ind.style.opacity = 0; return; }
    ind.style.opacity = 1; ind.style.transform = `translateY(${a.offsetTop}px)`; ind.style.height = a.offsetHeight + 'px';
  }

  /* ---------- notifications (cloche) ---------- */
  E.refreshBell = async () => {
    if (!E.state.user || !E.can('notifications.read')) return;
    try { const d = await E.api('/api/notifications'); E._notifs = d; const dot = $('#bdot'); if (dot) { dot.hidden = !d.unread; dot.textContent = d.unread > 99 ? '99+' : d.unread; } } catch { /* */ }
  };
  async function loadBellMenu() {
    const m = $('#bmenu'); await E.refreshBell(); const d = E._notifs || { items: [], unread: 0 };
    m.innerHTML = html`<div style="padding:8px 12px;display:flex;justify-content:space-between;align-items:center"><b>Notifications</b><a href="#/notifications" style="width:auto;padding:4px 8px">Tout voir</a></div><hr>${d.items.slice(0, 6).map((n) => { const [t, ic] = E.notifIcon[n.level] || ['', 'bell']; return html`<a href="${n.link || '#/notifications'}" style="align-items:flex-start"><span class="dotico ${t}" style="width:30px;height:30px">${icon(ic, 14)}</span><span style="flex:1;min-width:0"><b style="display:block;font-size:12.5px;${n.read ? 'font-weight:500' : ''}">${n.title}</b><small class="muted">${n.body}</small></span></a>`; })}${d.items.length ? '' : html`<div class="empty" style="padding:24px">${icon('bell', 30)}<div>Aucune notification</div></div>`}`.s;
  }

  /* ---------- palette de recherche (Ctrl+K) ---------- */
  function openPalette() {
    if ($('.cmdk-bd')) return;
    const bd = document.createElement('div'); bd.className = 'cmdk-bd';
    bd.innerHTML = html`<div class="cmdk" role="dialog" aria-label="Recherche globale"><input id="cq" placeholder="Rechercher un client, un véhicule, une facture… ou aller à une page" autocomplete="off" aria-label="Rechercher"><div class="cmdk-list" id="cl"></div><div class="cmdk-hint"><span>↑↓ naviguer</span><span>↵ ouvrir</span><span>Échap fermer</span></div></div>`.s;
    document.body.appendChild(bd); const q = $('#cq', bd), list = $('#cl', bd); q.focus(); let items = [], on = 0, seq = 0;
    const draw = () => { list.innerHTML = items.length ? items.map((it, i) => `<a href="${esc(it.link)}" data-i="${i}" class="${i === on ? 'on' : ''}"><span class="dotico">${E.icon(it.icon || 'search', 15).s}</span><span style="flex:1;min-width:0"><b>${esc(it.title)}</b><small style="display:block;color:var(--muted)">${esc(it.sub || '')}</small></span><span class="tag">${esc(it.type)}</span></a>`).join('') : `<div class="empty" style="padding:24px"><div>Aucun résultat</div></div>`; };
    const pages = () => flat().map((p) => ({ type: 'Page', title: p.label, sub: p.group || '', link: '#/' + p.id, icon: p.icon || 'arrowR' }));
    const run = E.debounce(async () => {
      const t = q.value.trim().toLowerCase(), my = ++seq; const pg = pages().filter((p) => !t || p.title.toLowerCase().includes(t)).slice(0, t ? 4 : 8);
      let res = []; if (t.length >= 2) { try { res = (await E.api('/api/search?q=' + encodeURIComponent(t))).items.map((x) => ({ ...x, icon: { Client: 'users', 'Véhicule': 'car', Facture: 'receipt', 'Intervention': 'wrench' }[x.type] || 'file' })); } catch { /* */ } }
      if (my !== seq) return; items = [...res, ...pg]; on = 0; draw();
    }, 160);
    const close = () => { bd.remove(); document.removeEventListener('keydown', key, true); };
    const key = (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } else if (e.key === 'ArrowDown') { e.preventDefault(); on = Math.min(on + 1, items.length - 1); draw(); $('.on', list) && $('.on', list).scrollIntoView({ block: 'nearest' }); } else if (e.key === 'ArrowUp') { e.preventDefault(); on = Math.max(on - 1, 0); draw(); $('.on', list) && $('.on', list).scrollIntoView({ block: 'nearest' }); } else if (e.key === 'Enter' && items[on]) { e.preventDefault(); location.hash = items[on].link; close(); } };
    document.addEventListener('keydown', key, true); q.addEventListener('input', run);
    bd.addEventListener('mousedown', (e) => { if (e.target === bd) close(); }); list.addEventListener('click', (e) => { if (e.target.closest('a')) close(); });
    run();
  }
  document.addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && E.state.user) { e.preventDefault(); openPalette(); } });

  /* ---------- routeur ---------- */
  const parse = () => { const h = location.hash.replace(/^#\/?/, ''); const [path, qs] = h.split('?'); const seg = path.split('/').filter(Boolean); return { name: seg[0] || '', id: seg[1] || null, sub: seg[2] || null, query: Object.fromEntries(new URLSearchParams(qs || '')) }; };
  let lastKey = '';
  E.route = async (force) => {
    const r = parse();
    if (!E.state.user) { // routes publiques
      if (r.name === 'forgot') return E.showForgot();
      if (r.name === 'reset') return E.showReset(r.query.token || '');
      return E.showLogin();
    }
    if (E.state.user.must_change_password) return E.showForceChange();
    if (!r.name || r.name === 'login') { location.hash = '#/' + home(); return; }
    const key = location.hash; if (!force && key === lastKey) return; lastKey = key; $$('.modal-bd').forEach((m) => m.remove());
    $('#app').hidden = false; $('#auth').hidden = true;
    const view = $('#view'); const page = E.pages[r.name];
    const navItem = flat().find((x) => x.id === r.name);
    const public_ = ['notifications', 'profile'].includes(r.name);
    $('#ttl').innerHTML = html`${ALL_ROUTES[r.name] || ''}${r.id ? html`<span>/ détail</span>` : ''}`.s; document.title = `${ALL_ROUTES[r.name] || 'Gestion'} — ${E.state.settings.garage_name || 'EAGLE SERVICES'}`;
    $$('#sbnav a.nav-item').forEach((a) => a.classList.toggle('active', a.dataset.route === r.name));
    const act = $('#sbnav a.nav-item.active'); const sub = act && act.closest('.nav-sub'); if (sub) { const b = $(`[data-group="${sub.dataset.sub}"]`); if (b && !b.classList.contains('open')) toggleGroup(sub.dataset.sub, true); }
    setTimeout(moveInd, 30);
    if (!page && navItem) {   // page connue du menu mais script absent : ancienne version en cache → rechargement unique
      let tried = null; try { tried = sessionStorage.getItem('eagle-reload'); } catch { /* */ }
      if (tried !== location.hash) { try { sessionStorage.setItem('eagle-reload', location.hash); } catch { /* */ } view.innerHTML = E.empty('refresh', 'Mise à jour…', 'Chargement de la nouvelle version.').s; location.reload(); return; }
    }
    if (!page || (!navItem && !public_)) { view.innerHTML = E.empty(page ? 'lock' : 'search', page ? 'Accès non autorisé' : 'Page introuvable', page ? 'Votre rôle ne permet pas d’ouvrir cette page.' : 'Cette page n’existe pas.').s; return; }
    view.classList.remove('enter'); void view.offsetWidth; view.classList.add('enter'); window.scrollTo({ top: 0 });
    try { await page(view, r); } catch (e) { console.error(e); view.innerHTML = E.empty('warn', 'Une erreur est survenue', e.message || 'Erreur inattendue').s; }
    view.focus({ preventScroll: true });
  };
  window.addEventListener('hashchange', () => E.route());

  /* ---------- démarrage ---------- */
  (async function start() {
    if ('serviceWorker' in navigator && location.protocol.startsWith('http')) navigator.serviceWorker.register('/sw.js').catch(() => {});
    E.updateOffline && E.updateOffline();
    const r = parse(); const publicRoute = ['forgot', 'reset'].includes(r.name);
    try { await E.refresh(); await E.onAuthed(); }
    catch { E.state.user = null; $('#boot').hidden = true; if (r.name === 'forgot') E.showForgot(); else if (r.name === 'reset') E.showReset(r.query.token || ''); else E.showLogin(); }
    setTimeout(() => { const b = $('#boot'); b && (b.hidden = true); }, 50);
  })();
})();
