/* EAGLE SERVICES — pages : authentification, sécurité, paramètres, profil, notifications */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;

  /* ========================= Écrans d'authentification ========================= */
  const shell = (inner) => `${html`<div class="auth-brand"><div><img class="auth-logo" src="/static/img/logo.png" alt="Logo ${E.state.settings.garage_name || 'EAGLE SERVICES'}"><h1>${E.state.settings.garage_name || 'EAGLE SERVICES'}<br><span>Gestion de garage</span></h1><p>Plateforme intelligente pour piloter votre garage : clients, interventions, facturation, stock et équipe — en toute sécurité.</p></div>
    <div class="auth-points">${[['shield', 'Accès sécurisé : double authentification et traçabilité complète'], ['receipt', 'Factures, pro forma et rapports professionnels en PDF'], ['bell', 'Alertes d’entretien et de stock en temps réel']].map(([ic, t], i) => html`<div style="--i:${i}">${icon(ic, 20)}<span>${t}</span></div>`)}</div>
    <div class="small" style="color:#6f82ad">© ${new Date().getFullYear()} ${E.state.settings.garage_name || 'EAGLE SERVICES'} — ${E.state.settings.city || ''}</div></div>
    <div class="auth-form-wrap"><div class="auth-card">${inner}<div class="auth-foot">Connexion chiffrée · Session protégée</div></div></div>`.s}`;
  const showAuth = (inner) => { $('#boot').hidden = true; $('#app').hidden = true; const a = $('#auth'); a.hidden = false; a.innerHTML = shell(inner); const f = $('input:not([type=hidden])', a); f && f.focus(); return a; };
  const pwField = (id, label, auto = 'current-password') => html`<div class="field"><label for="${id}">${label}</label><div style="position:relative"><input class="input" id="${id}" type="password" autocomplete="${auto}" required style="padding-right:44px"><button type="button" class="btn ghost icon sm" data-eye="${id}" style="position:absolute;right:4px;top:4px" aria-label="Afficher le mot de passe">${icon('eye', 16)}</button></div></div>`;
  const eyes = (root) => root.addEventListener('click', (e) => { const b = e.target.closest('[data-eye]'); if (b) { const i = $('#' + b.dataset.eye, root); i.type = i.type === 'password' ? 'text' : 'password'; } });
  const strength = (pw) => { let s = 0; if (pw.length >= 10) s++; if (pw.length >= 14) s++; if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) s++; if (/\d/.test(pw)) s++; if (/[^A-Za-z0-9]/.test(pw)) s++; return Math.min(s, 4); };
  const meter = (root, input) => { const m = document.createElement('div'); m.className = 'progress'; m.style.margin = '6px 0 0'; m.innerHTML = '<i style="width:0"></i>'; input.parentElement.parentElement.appendChild(m); input.addEventListener('input', () => { const s = strength(input.value); const i = $('i', m); i.style.width = s * 25 + '%'; i.style.background = ['var(--danger)', 'var(--danger)', 'var(--warn)', 'var(--ok)', 'var(--ok)'][s]; }); };
  const err = (root, msg) => { const e = $('.alert.danger', root); if (e) { e.hidden = false; $('span', e).textContent = msg; } };

  E.showLogin = (msg) => {
    const a = showAuth(html`<h2>Connexion</h2><div class="sub">Accédez à votre espace de gestion</div>
      ${msg ? html`<div class="alert warn" style="margin-bottom:14px">${icon('info', 18)}<span>${msg}</span></div>` : ''}
      <form id="lf" novalidate><div class="alert danger" hidden style="margin-bottom:14px">${icon('warn', 18)}<span></span></div>
      <div id="s1"><div class="field"><label for="u">Identifiant ou e-mail</label><input class="input" id="u" autocomplete="username" required autofocus></div>${pwField('p', 'Mot de passe')}</div>
      <div id="s2" hidden><div class="alert" style="margin-bottom:12px">${icon('shield', 18)}<span>Saisissez le code à 6 chiffres de votre application d’authentification.</span></div><div class="field"><label for="c">Code de vérification</label><input class="input pin" id="c" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="······"></div></div>
      <button class="btn primary lg" style="width:100%;margin-top:6px" type="submit" id="go">Se connecter</button></form>
      <div style="text-align:center;margin-top:16px"><a href="#/forgot" class="small">Mot de passe oublié ?</a></div>`);
    eyes(a); let need2 = false;
    $('#lf', a).addEventListener('submit', async (e) => {
      e.preventDefault(); const btn = $('#go', a); $('.alert.danger', a).hidden = true;
      const body = { identifier: $('#u', a).value, password: $('#p', a).value }; if (need2) body.code = $('#c', a).value.trim();
      await E.busy(btn, async () => {
        try {
          const r = await E.api('/api/auth/login', { method: 'POST', body, noQueue: true });
          if (r.need_2fa) { need2 = true; $('#s1', a).hidden = true; $('#s2', a).hidden = false; $('#c', a).focus(); return; }
          E.state.token = r.access_token; E.state.user = r.user; E.onAuthed();
        } catch (er) { err(a, er.message); }
      });
    });
  };
  E.showForgot = () => {
    const a = showAuth(html`<h2>Mot de passe oublié</h2><div class="sub">Un lien de réinitialisation vous sera envoyé s'il existe un compte correspondant.</div>
      <form id="ff"><div class="alert danger" hidden style="margin-bottom:14px">${icon('warn', 18)}<span></span></div><div class="field"><label for="u">Identifiant ou e-mail</label><input class="input" id="u" required></div><button class="btn primary lg" style="width:100%" type="submit" id="go">Envoyer le lien</button></form>
      <div style="text-align:center;margin-top:16px"><a href="#/login" class="small">${icon('chevL', 12)} Retour à la connexion</a></div>`);
    $('#ff', a).addEventListener('submit', async (e) => { e.preventDefault(); await E.busy($('#go', a), async () => { try { const r = await E.api('/api/auth/forgot', { method: 'POST', body: { identifier: $('#u', a).value }, noQueue: true }); $('#ff', a).innerHTML = html`<div class="alert">${icon('check', 18)}<span>${r.message}</span></div>`.s; } catch (er) { err(a, er.message); } }); });
  };
  E.showReset = (token) => {
    const a = showAuth(html`<h2>Nouveau mot de passe</h2><div class="sub">Choisissez un mot de passe robuste (10 caractères minimum, 3 types de caractères).</div>
      <form id="rf"><div class="alert danger" hidden style="margin-bottom:14px">${icon('warn', 18)}<span></span></div>${pwField('p1', 'Nouveau mot de passe', 'new-password')}${pwField('p2', 'Confirmer', 'new-password')}<button class="btn primary lg" style="width:100%;margin-top:6px" type="submit" id="go">Enregistrer</button></form>`);
    eyes(a); meter(a, $('#p1', a));
    $('#rf', a).addEventListener('submit', async (e) => { e.preventDefault(); if ($('#p1', a).value !== $('#p2', a).value) return err(a, 'Les mots de passe ne correspondent pas'); await E.busy($('#go', a), async () => { try { await E.api('/api/auth/reset', { method: 'POST', body: { token, password: $('#p1', a).value }, noQueue: true }); location.hash = '#/login'; E.toast('Mot de passe modifié — connectez-vous'); } catch (er) { err(a, er.message); } }); });
  };
  E.showForceChange = () => {
    const a = showAuth(html`<h2>Changez votre mot de passe</h2><div class="sub">Pour votre sécurité, vous devez définir un nouveau mot de passe avant de continuer.</div>
      <form id="cf"><div class="alert danger" hidden style="margin-bottom:14px">${icon('warn', 18)}<span></span></div>${pwField('p0', 'Mot de passe actuel')}${pwField('p1', 'Nouveau mot de passe', 'new-password')}${pwField('p2', 'Confirmer', 'new-password')}<button class="btn primary lg" style="width:100%;margin-top:6px" type="submit" id="go">Valider</button></form>
      <div style="text-align:center;margin-top:16px"><button class="btn ghost sm" id="lo">Se déconnecter</button></div>`);
    eyes(a); meter(a, $('#p1', a));
    $('#lo', a).addEventListener('click', () => E.logout());
    $('#cf', a).addEventListener('submit', async (e) => { e.preventDefault(); if ($('#p1', a).value !== $('#p2', a).value) return err(a, 'Les mots de passe ne correspondent pas'); await E.busy($('#go', a), async () => { try { await E.api('/api/auth/change-password', { method: 'POST', body: { current: $('#p0', a).value, new: $('#p1', a).value }, noQueue: true }); E.state.user.must_change_password = false; E.toast('Mot de passe mis à jour'); E.onAuthed(); } catch (er) { err(a, er.message); } }); });
  };

  /* ========================= Utilisateurs ========================= */
  const showTemp = (u, pw) => E.modal({ title: 'Compte créé', width: 480, body: html`<p style="margin-top:0">Communiquez ce mot de passe provisoire à <b>${u}</b>. Il devra le changer à la première connexion.</p><div class="field"><label>Mot de passe provisoire</label><div style="display:flex;gap:8px"><input class="input mono" readonly value="${pw}"><button class="btn" id="cp">${icon('copy', 16)}</button></div></div><div class="alert warn" style="margin-top:12px">${icon('warn', 18)}<span>Ce mot de passe ne sera plus affiché.</span></div>`, footer: html`<button class="btn primary" data-close>J'ai noté le mot de passe</button>` }).el.addEventListener('click', (e) => e.target.closest('#cp') && E.copy(pw));
  E.pages.users = async (el) => {
    const roles = (await E.api('/api/roles/options')).items;
    el.innerHTML = html`${E.head('Utilisateurs', 'Comptes, rôles et sécurité d’accès', html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvel utilisateur</button>`)}<div id="tb"></div>`.s;
    const form = (v = {}) => E.form({ title: v.id ? 'Modifier l’utilisateur' : 'Nouvel utilisateur', width: 640, values: { is_active: 1, ...v, employee_id_label: '', trainee_id_label: '' }, after: (r) => { T.reload(); if (r && r.temp_password) showTemp(r.username || 'l’utilisateur', r.temp_password); },
      fields: [...(v.id ? [] : [{ name: 'username', label: 'Identifiant', req: true, hint: 'Lettres, chiffres, . _ -' }]), { name: 'full_name', label: 'Nom complet', req: true }, { name: 'email', label: 'E-mail', type: 'email' },
        { name: 'role_id', label: 'Rôle', type: 'select', req: true, options: roles.map((r) => [r.id, r.name]) }, { name: 'employee_id', label: 'Fiche employé liée', type: 'lookup', lookup: 'employees', hint: 'Nécessaire pour un mécanicien ou un encadreur' }, { name: 'trainee_id', label: 'Fiche stagiaire liée', type: 'lookup', lookup: 'trainees', hint: 'Pour un compte stagiaire' },
        { name: 'is_active', label: 'Compte', type: 'checkbox', checkLabel: 'Compte actif' }],
      onSubmit: async (d) => { const r = await E.api(v.id ? `/api/users/${v.id}` : '/api/users', { method: v.id ? 'PUT' : 'POST', body: d }); if (r) r.username = d.username; return r; } });
    const actions = (u) => { const m = E.modal({ title: u.full_name, sub: `@${u.username} — ${u.role_name}`, width: 460, footer: false, body: html`<div style="display:grid;gap:8px">
      <button class="btn" data-a="reset-link">${icon('key', 16)} Générer un lien de réinitialisation</button><button class="btn" data-a="unlock">${icon('lock', 16)} Déverrouiller le compte</button>
      <button class="btn" data-a="revoke-sessions">${icon('logout', 16)} Déconnecter toutes ses sessions</button>${u.totp_enabled ? html`<button class="btn" data-a="disable-2fa">${icon('shield', 16)} Désactiver sa double authentification</button>` : ''}</div><div id="res"></div>` });
      m.el.addEventListener('click', async (e) => { const b = e.target.closest('[data-a]'); if (!b) return; try { const r = await E.api(`/api/users/${u.id}/${b.dataset.a}`, { method: 'POST' }); if (r.link) $('#res', m.el).innerHTML = html`<div class="field" style="margin-top:14px"><label>Lien (valable 60 min)</label><div style="display:flex;gap:8px"><input class="input" readonly value="${r.link}"><button class="btn" id="cl">${icon('copy', 16)}</button></div></div>`.s; else { E.toast('Action effectuée'); T.reload(); } $('#cl', m.el) && $('#cl', m.el).addEventListener('click', () => E.copy(r.link)); } catch (er) { E.error(er); } }); };
    const T = E.table($('#tb', el), { endpoint: '/api/users', search: false, per: 300, emptyIcon: 'users', emptyTitle: 'Aucun utilisateur',
      columns: [{ label: 'Utilisateur', render: (u) => html`<div class="cell-main">${E.avatar(u.full_name)}<div><b>${u.full_name}</b><small>@${u.username}${u.email ? ' · ' + u.email : ''}</small></div></div>` }, { label: 'Rôle', render: (u) => html`<span class="badge b-info">${u.role_name}</span>` },
        { label: '2FA', render: (u) => (u.totp_enabled ? html`<span class="badge b-ok">${icon('shield', 11)} Activée</span>` : html`<span class="muted">—</span>`) }, { label: 'Dernière connexion', render: (u) => (u.last_login ? E.ago(u.last_login) : 'Jamais') },
        { label: 'État', render: (u) => (!u.is_active ? html`<span class="badge b-muted">Désactivé</span>` : u.locked_until && u.locked_until > new Date().toISOString().replace('T', ' ') ? html`<span class="badge b-danger">Verrouillé</span>` : html`<span class="badge b-ok">Actif</span>`) }],
      actions: () => html`${E.actBtn('more', 'key', 'Sécurité du compte')}${E.actBtn('edit', 'edit', 'Modifier')}`, onAction: (a, u) => (a === 'edit' ? form(u) : actions(u)), onRow: (u) => form(u) });
    $('#add', el).addEventListener('click', () => form());
  };

  /* ========================= Rôles & permissions ========================= */
  E.pages.roles = async (el) => {
    el.innerHTML = E.skel(6, 30).s; let d;
    try { d = await E.api('/api/roles'); } catch (e) { el.innerHTML = E.empty('warn', 'Accès refusé', e.message).s; return; }
    const sets = Object.fromEntries(d.roles.map((r) => [r.id, new Set(r.perms)])), dirty = new Set(); const canEdit = E.can('roles.manage');
    const mods = [...new Set(d.permissions.map((p) => p.module))];
    el.innerHTML = html`${E.head('Rôles & permissions', 'Matrice des droits — appliquée côté serveur à chaque requête', canEdit ? html`<button class="btn primary" id="save" disabled>${icon('check', 16)} Enregistrer</button>` : '')}
      <div class="card flush"><div class="matrix"><table><thead><tr><th>Permission</th>${d.roles.map((r) => html`<th style="text-align:center">${r.name}<div class="small muted" style="font-weight:500">${r.users} utilisateur(s)</div></th>`)}</tr></thead><tbody>
      ${mods.map((m) => html`<tr class="grp"><td colspan="${d.roles.length + 1}"><b style="text-transform:uppercase;font-size:11px;letter-spacing:.08em;color:var(--muted)">${m}</b></td></tr>${d.permissions.filter((p) => p.module === m).map((p) => html`<tr><td>${p.label}<div class="small muted mono">${p.code}</div></td>${d.roles.map((r) => html`<td style="text-align:center"><label class="switch"><input type="checkbox" data-r="${r.id}" data-p="${p.code}" ${sets[r.id].has(p.code) ? 'checked' : ''} ${!canEdit || r.code === 'super_admin' ? 'disabled' : ''}><i></i></label></td>`)}</tr>`)}`)}</tbody></table></div></div>`.s;
    el.addEventListener('change', (e) => { const c = e.target.closest('[data-r]'); if (!c) return; const s = sets[c.dataset.r]; c.checked ? s.add(c.dataset.p) : s.delete(c.dataset.p); dirty.add(c.dataset.r); $('#save', el).disabled = false; });
    $('#save', el) && $('#save', el).addEventListener('click', (e) => E.busy(e.currentTarget, async () => { try { for (const id of dirty) await E.api(`/api/roles/${id}/permissions`, { method: 'PUT', body: { perms: [...sets[id]] } }); dirty.clear(); E.toast('Permissions enregistrées'); $('#save', el).disabled = true; } catch (er) { E.error(er); } }));
  };

  /* ========================= Audit & connexions ========================= */
  E.pages.audit = async (el) => {
    el.innerHTML = html`${E.head('Journal d’audit', 'Historique infalsifiable de toutes les actions sensibles')}<div id="tb"></div>`.s;
    E.table($('#tb', el), { endpoint: '/api/audit', per: 40, search: true, searchPlaceholder: 'Utilisateur, détail, identifiant…', emptyIcon: 'history', emptyTitle: 'Aucune entrée',
      filters: [{ name: 'action', label: 'Action', options: ['login', 'logout', 'create', 'update', 'delete', 'invoice_created', 'invoice_cancelled', 'payment_added', 'payment_voided', 'discount_approved', 'cash_closed', 'access_denied', 'export', 'pdf_generated'].map((a) => [a, a]) }, { name: 'from', label: 'Du', type: 'date' }, { name: 'to', label: 'Au', type: 'date' }],
      columns: [{ label: 'Date', render: (a) => E.dt(a.created_at) }, { label: 'Utilisateur', render: (a) => a.username || html`<span class="muted">système</span>` }, { label: 'Action', render: (a) => html`<span class="tag ${/denied|cancel|void|delete/.test(a.action) ? '' : ''}">${a.action}</span>` },
        { label: 'Objet', render: (a) => (a.entity ? `${a.entity}${a.entity_id ? ' #' + a.entity_id : ''}` : '—') }, { label: 'Détails', render: (a) => html`<span class="small muted" title="${a.details || ''}">${(a.details || '').slice(0, 90)}</span>` }, { label: 'IP', render: (a) => html`<span class="small mono">${a.ip || ''}</span>` }] });
  };
  E.pages.logins = async (el) => {
    el.innerHTML = html`${E.head('Historique des connexions', 'Tentatives réussies et échouées — 100 dernières')}<div id="tb"></div>`.s;
    E.table($('#tb', el), { endpoint: '/api/audit/logins', search: false, per: 300, emptyIcon: 'lock', emptyTitle: 'Aucune connexion',
      columns: [{ label: 'Date', render: (l) => E.dt(l.created_at) }, { label: 'Identifiant', render: (l) => l.identifier }, { label: 'Résultat', render: (l) => (l.success ? html`<span class="badge b-ok">Réussie</span>` : html`<span class="badge b-danger">Échec${l.reason ? ' — ' + l.reason : ''}</span>`) },
        { label: 'IP', render: (l) => html`<span class="mono small">${l.ip}</span>` }, { label: 'Appareil', render: (l) => html`<span class="small muted">${(l.user_agent || '').slice(0, 70)}</span>` }] });
  };

  /* ========================= Sauvegardes ========================= */
  E.pages.backups = async (el) => {
    const draw = async () => {
      let d; try { d = await E.api('/api/backups'); } catch (e) { el.innerHTML = E.empty('warn', 'Accès refusé', e.message).s; return; }
      el.innerHTML = html`${E.head('Sauvegardes', 'Archives chiffrées (AES-256-GCM) de la base et des fichiers', html`<button class="btn primary" id="mk">${icon('db', 16)} Créer une sauvegarde</button>`)}
        <div class="alert" style="margin-bottom:16px">${icon('info', 18)}<div>Une sauvegarde automatique est créée chaque jour. <b>Restauration</b> (en ligne de commande, serveur arrêté) : <code class="mono">python -m server.backup restore &lt;fichier&gt;</code> — la base précédente est conservée.</div></div>
        <div class="card flush">${d.items.length ? html`<div class="table-wrap"><table class="t"><thead><tr><th>Fichier</th><th>Date</th><th class="r">Taille</th><th></th></tr></thead><tbody>${d.items.map((b) => html`<tr><td class="mono small">${b.name}</td><td>${E.dt(b.created_at.replace(' ', 'T'))}</td><td class="r">${(b.size / 1048576).toFixed(2)} Mo</td><td class="r nowrap"><button class="btn sm" data-v="${b.name}">${icon('shield', 14)} Vérifier</button> <button class="btn sm" data-d="${b.name}">${icon('download', 14)} Télécharger</button></td></tr>`)}</tbody></table></div>` : E.empty('db', 'Aucune sauvegarde', 'Créez la première sauvegarde.')}</div>`.s;
      $('#mk', el).addEventListener('click', (e) => E.busy(e.currentTarget, async () => { try { await E.api('/api/backups', { method: 'POST' }); E.toast('Sauvegarde créée'); draw(); } catch (er) { E.error(er); } }));
      el.addEventListener('click', async (e) => {
        const v = e.target.closest('[data-v]'), dl = e.target.closest('[data-d]');
        if (v) E.busy(v, async () => { try { const r = await E.api(`/api/backups/${v.dataset.v}/verify`, { method: 'POST' }); E.toast(r.ok === false ? 'Sauvegarde invalide' : 'Sauvegarde intègre et déchiffrable', { type: r.ok === false ? 'error' : 'success' }); } catch (er) { E.error(er); } });
        if (dl) E.busy(dl, async () => { try { E.download(await E.api(`/api/backups/${dl.dataset.d}/download`, { blob: true }), dl.dataset.d); } catch (er) { E.error(er); } });
      }, { once: false });
    };
    draw();
  };

  /* ========================= Paramètres ========================= */
  E.pages.settings = async (el) => {
    let s = await E.api('/api/settings');
    el.innerHTML = html`${E.head('Paramètres', 'Identité du garage, facturation et règles d’entretien')}<div id="tabs"></div>`.s;
    const save = async (patch) => { s = await E.api('/api/settings', { method: 'PUT', body: patch }); E.state.settings = s; E.applySettings && E.applySettings(); E.toast('Paramètres enregistrés'); };
    const formTab = (fields) => (p) => {
      p.innerHTML = html`<div class="card">${E.formHtml(fields, s)}<div style="margin-top:16px;display:flex;justify-content:flex-end"><button class="btn primary" id="sv">${icon('check', 16)} Enregistrer</button></div></div>`.s;
      $('#sv', p).addEventListener('click', (e) => E.busy(e.currentTarget, async () => { try { await save(E.collect(p, fields)); } catch (er) { E.showErrors(p, fields, er); E.error(er); } }));
    };
    const up = (which, label, hint) => html`<div class="card" style="display:flex;gap:18px;align-items:center;flex-wrap:wrap"><div style="width:140px;height:100px;border-radius:12px;background:repeating-conic-gradient(var(--surface-2) 0 25%, var(--surface) 0 50%) 0 0/16px 16px;display:grid;place-items:center;overflow:hidden">${s[which + '_url'] ? html`<img src="${s[which + '_url']}" alt="" style="max-width:100%;max-height:100%">` : icon('image', 30)}</div><div style="flex:1;min-width:200px"><b>${label}</b><div class="small muted">${hint}</div></div><label class="btn" style="cursor:pointer">${icon('upload', 15)} Téléverser<input type="file" accept="image/png,image/jpeg,image/webp" hidden data-up="${which}"></label></div>`;
    E.tabs($('#tabs', el), [
      { id: 'co', label: 'Entreprise', render: formTab([{ name: 'garage_name', label: 'Nom du garage', req: true }, { name: 'garage_tagline', label: 'Slogan / activité' }, { name: 'address', label: 'Adresse' }, { name: 'city', label: 'Ville / province' }, { name: 'phones', label: 'Téléphones' }, { name: 'whatsapp', label: 'WhatsApp (international)' }, { name: 'email', label: 'E-mail', type: 'email' },
        { name: 'legal_line', label: 'Mentions légales (RCCM, ID. national, impôt)', wide: true, hint: 'Imprimées en en-tête de chaque facture' }, { name: 'public_url', label: 'Adresse publique du site', placeholder: 'https://garage.example.com', hint: 'Utilisée dans les liens de partage et les QR codes', wide: true }]) },
      { id: 'fa', label: 'Facturation', render: formTab([{ name: 'currency', label: 'Devise (code)' }, { name: 'currency_symbol', label: 'Symbole' }, { name: 'tva_rate', label: 'TVA par défaut (%)', type: 'number', step: '0.01' }, { name: 'discount_threshold', label: 'Seuil de remise sans autorisation (%)', type: 'number', step: '0.1' }, { name: 'proforma_validity_days', label: 'Validité d’un pro forma (jours)', type: 'number' },
        { name: 'responsible_name', label: 'Responsable signataire' }, { name: 'responsible_title', label: 'Titre du signataire' }, { name: 'payment_terms', label: 'Conditions de paiement par défaut', type: 'textarea', wide: true }, { name: 'invoice_footer', label: 'Pied de page des documents', type: 'textarea', wide: true }, { name: 'bank_info', label: 'Coordonnées bancaires / Mobile money', type: 'textarea', wide: true }]) },
      { id: 'id', label: 'Identité visuelle', render: (p) => { p.innerHTML = html`<div style="display:grid;gap:14px">${up('logo', 'Logo', 'PNG/JPG — affiché sur les documents et la barre latérale')}${up('stamp', 'Cachet', 'PNG transparent recommandé — apposé sur les factures')}${up('signature', 'Signature du responsable', 'PNG transparent recommandé')}</div>`.s;
        p.addEventListener('change', async (e) => { const f = e.target.closest('[data-up]'); if (!f || !f.files[0]) return; const fd = new FormData(); fd.append('file', f.files[0]); try { s = await E.api(`/api/settings/upload/${f.dataset.up}`, { method: 'POST', form: fd }); E.state.settings = s; E.applySettings && E.applySettings(); E.toast('Image enregistrée'); E.route(true); } catch (er) { E.error(er); } }); } },
      { id: 'en', label: 'Règles d’entretien', render: (p) => {
        const rules = JSON.parse(s.maintenance_rules || '{}'); let sizes = JSON.parse(s.label_sizes || '[]'); const rows = Object.entries(rules).map(([k, v]) => ({ k, months: v.months, km: v.km }));
        const draw = () => { p.innerHTML = html`<div class="card"><div class="card-h"><div><h3>Intervalle avant le prochain entretien</h3><small>Utilisé pour calculer automatiquement la prochaine échéance</small></div></div>
          <table class="items"><thead><tr><th>Type d’entretien</th><th style="width:130px">Mois</th><th style="width:150px">Kilomètres</th><th style="width:40px"></th></tr></thead><tbody>${rows.map((r, i) => html`<tr data-i="${i}"><td><input class="input" data-k="k" value="${r.k}"></td><td><input class="input" type="number" data-k="months" value="${r.months}"></td><td><input class="input" type="number" data-k="km" value="${r.km}"></td><td><button class="btn ghost sm icon" data-del>${icon('trash', 14)}</button></td></tr>`)}</tbody></table>
          <button class="btn sm" id="ar" style="margin-top:8px">${icon('plus', 14)} Ajouter un type</button></div>
          <div class="card" style="margin-top:16px"><div class="card-h"><div><h3>Dimensions des étiquettes</h3><small>Largeur × hauteur en millimètres</small></div></div><table class="items"><thead><tr><th>Nom</th><th style="width:110px">Largeur</th><th style="width:110px">Hauteur</th><th style="width:40px"></th></tr></thead><tbody>${sizes.map((z, i) => html`<tr data-s="${i}"><td><input class="input" data-z="name" value="${z.name}"></td><td><input class="input" type="number" data-z="w" value="${z.w}"></td><td><input class="input" type="number" data-z="h" value="${z.h}"></td><td><button class="btn ghost sm icon" data-zdel>${icon('trash', 14)}</button></td></tr>`)}</tbody></table><button class="btn sm" id="az" style="margin-top:8px">${icon('plus', 14)} Ajouter une dimension</button></div>
          <div style="display:flex;justify-content:flex-end;margin-top:16px"><button class="btn primary" id="sv">${icon('check', 16)} Enregistrer</button></div>`.s; };
        draw();
        p.addEventListener('input', (e) => { const r = e.target.closest('[data-i]'), z = e.target.closest('[data-s]'); if (r && e.target.dataset.k) rows[+r.dataset.i][e.target.dataset.k] = e.target.dataset.k === 'k' ? e.target.value : +e.target.value; if (z && e.target.dataset.z) sizes[+z.dataset.s][e.target.dataset.z] = e.target.dataset.z === 'name' ? e.target.value : +e.target.value; });
        p.addEventListener('click', (e) => { if (e.target.closest('#ar')) { rows.push({ k: 'Nouveau type', months: 6, km: 5000 }); draw(); } if (e.target.closest('#az')) { sizes.push({ name: 'Nouvelle', w: 80, h: 50 }); draw(); } const d = e.target.closest('[data-del]'); if (d) { rows.splice(+d.closest('[data-i]').dataset.i, 1); draw(); } const zd = e.target.closest('[data-zdel]'); if (zd) { sizes.splice(+zd.closest('[data-s]').dataset.s, 1); draw(); }
          if (e.target.closest('#sv')) E.busy($('#sv', p), async () => { try { const o = {}; rows.filter((r) => r.k.trim()).forEach((r) => { o[r.k.trim()] = { months: r.months, km: r.km }; }); if (!o.Autre) o.Autre = { months: 6, km: 5000 }; await save({ maintenance_rules: JSON.stringify(o), label_sizes: JSON.stringify(sizes) }); } catch (er) { E.error(er); } }); }); } }], { key: 'settings' });
  };

  /* ========================= Profil ========================= */
  E.pages.profile = async (el) => {
    const u = E.state.user;
    el.innerHTML = html`${E.head('Mon profil', `${u.full_name} — ${u.role_name}`)}<div id="tabs"></div>`.s;
    E.tabs($('#tabs', el), [
      { id: 'pw', label: 'Mot de passe', render: (p) => { p.innerHTML = html`<div class="card" style="max-width:520px"><form id="pf"><div class="alert danger" hidden style="margin-bottom:14px">${icon('warn', 18)}<span></span></div>${pwField('p0', 'Mot de passe actuel')}${pwField('p1', 'Nouveau mot de passe', 'new-password')}${pwField('p2', 'Confirmer', 'new-password')}<button class="btn primary" type="submit" id="go">Changer le mot de passe</button></form></div>`.s; eyes(p); meter(p, $('#p1', p));
        $('#pf', p).addEventListener('submit', async (e) => { e.preventDefault(); if ($('#p1', p).value !== $('#p2', p).value) return err(p, 'Les mots de passe ne correspondent pas'); await E.busy($('#go', p), async () => { try { await E.api('/api/auth/change-password', { method: 'POST', body: { current: $('#p0', p).value, new: $('#p1', p).value } }); E.toast('Mot de passe modifié — les autres sessions ont été déconnectées'); $('#pf', p).reset(); } catch (er) { err(p, er.message); } }); }); } },
      { id: '2fa', label: 'Double authentification', render: (p) => {
        const draw = () => {
          if (E.state.user.totp_enabled) { p.innerHTML = html`<div class="card" style="max-width:560px"><div class="alert">${icon('shield', 18)}<span><b>La double authentification est activée.</b> Un code à 6 chiffres est demandé à chaque connexion.</span></div><h4 style="margin:18px 0 8px">Désactiver</h4><div class="form-grid"><div class="field"><label>Mot de passe</label><input class="input" type="password" id="dp" autocomplete="current-password"></div><div class="field"><label>Code actuel</label><input class="input" id="dc" inputmode="numeric" maxlength="6"></div></div><button class="btn danger" id="dis" style="margin-top:12px">Désactiver la 2FA</button></div>`.s;
            $('#dis', p).addEventListener('click', (e) => E.busy(e.currentTarget, async () => { try { await E.api('/api/auth/2fa/disable', { method: 'POST', body: { password: $('#dp', p).value, code: $('#dc', p).value } }); E.state.user.totp_enabled = false; E.toast('2FA désactivée'); draw(); } catch (er) { E.error(er); } })); }
          else { p.innerHTML = html`<div class="card" style="max-width:560px"><p style="margin-top:0">Ajoutez une couche de sécurité avec une application d’authentification (Google Authenticator, Microsoft Authenticator, Authy…).</p><button class="btn primary" id="st">${icon('shield', 16)} Activer la double authentification</button><div id="setup"></div></div>`.s;
            $('#st', p).addEventListener('click', (e) => E.busy(e.currentTarget, async () => { try { const r = await E.api('/api/auth/2fa/setup', { method: 'POST' }); $('#setup', p).innerHTML = html`<div style="margin-top:18px"><div class="qr-box"><img src="${r.qr}" alt="QR code 2FA" width="200" height="200"></div><p class="small muted" style="text-align:center">Scannez le QR code, ou saisissez la clé :<br><b class="mono">${r.secret}</b></p><div class="field" style="max-width:260px;margin:0 auto"><label>Code à 6 chiffres</label><input class="input pin" id="cc" inputmode="numeric" maxlength="6"></div><div style="text-align:center;margin-top:12px"><button class="btn primary" id="en">Confirmer et activer</button></div></div>`.s;
              $('#en', p).addEventListener('click', (ev) => E.busy(ev.currentTarget, async () => { try { await E.api('/api/auth/2fa/enable', { method: 'POST', body: { code: $('#cc', p).value } }); E.state.user.totp_enabled = true; E.toast('Double authentification activée'); draw(); } catch (er) { E.error(er); } })); } catch (er) { E.error(er); } })); }
        }; draw(); } },
      { id: 'ses', label: 'Sessions & appareils', render: async (p) => { const load = async () => { try { const r = await E.api('/api/auth/sessions'); p.innerHTML = html`<div class="card"><div class="card-h"><h3>Appareils connectés</h3><button class="btn sm" id="all">${icon('logout', 14)} Tout déconnecter</button></div>${r.items.map((x) => html`<div class="list-row"><span class="dotico ${x.current ? 'ok' : ''}">${icon('phoneS', 16)}</span><div class="grow"><b>${(x.user_agent || 'Appareil inconnu').slice(0, 70)}</b>${x.current ? html` <span class="badge b-ok">Cet appareil</span>` : ''}<div class="small muted">${x.ip} · active ${E.ago(x.last_used)} · expire le ${E.date(x.expires_at)}</div></div>${x.current ? '' : html`<button class="btn sm" data-rev="${x.id}">Déconnecter</button>`}</div>`)}</div>`.s;
        $('#all', p).addEventListener('click', async () => { if (await E.confirm({ title: 'Tout déconnecter', message: 'Toutes vos sessions seront fermées, y compris celle-ci.', confirmText: 'Déconnecter' })) { try { await E.api('/api/auth/logout-all', { method: 'POST' }); } catch { /* */ } E.forceLogout(); } });
        p.onclick = async (e) => { const b = e.target.closest('[data-rev]'); if (b) try { await E.api('/api/auth/sessions/' + b.dataset.rev, { method: 'DELETE' }); E.toast('Session fermée'); load(); } catch (er) { E.error(er); } }; } catch (er) { p.innerHTML = E.empty('warn', 'Erreur', er.message).s; } }; load(); } },
      { id: 'his', label: 'Historique', render: async (p) => { try { const r = await E.api('/api/auth/history'); p.innerHTML = html`<div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>Date</th><th>Résultat</th><th>IP</th><th>Appareil</th></tr></thead><tbody>${r.items.map((l) => html`<tr><td>${E.dt(l.created_at)}</td><td>${l.success ? html`<span class="badge b-ok">Réussie</span>` : html`<span class="badge b-danger">Échec ${l.reason || ''}</span>`}</td><td class="mono small">${l.ip}</td><td class="small muted">${(l.user_agent || '').slice(0, 70)}</td></tr>`)}</tbody></table></div></div>`.s; } catch (er) { p.innerHTML = E.empty('warn', 'Erreur', er.message).s; } } }], { key: 'profile' });
  };

  /* ========================= Notifications ========================= */
  E.notifIcon = { danger: ['danger', 'warn'], warning: ['orange', 'bell'], info: ['', 'info'], success: ['ok', 'check'] };
  E.pages.notifications = async (el) => {
    const draw = async () => {
      let d; try { d = await E.api('/api/notifications'); } catch (e) { el.innerHTML = E.empty('warn', 'Erreur', e.message).s; return; }
      el.innerHTML = html`${E.head('Notifications', `${d.unread} non lue(s) — alertes d’entretien, de stock, d’impayés et de livraison`, d.unread ? html`<button class="btn" id="all">${icon('check', 16)} Tout marquer comme lu</button>` : '')}
        <div class="card">${d.items.length ? d.items.map((n) => { const [t, ic] = E.notifIcon[n.level] || ['', 'bell']; return html`<a class="list-row" href="${n.link || '#/notifications'}" data-n="${n.id}" style="color:inherit;text-decoration:none;${n.read ? 'opacity:.6' : ''}"><span class="dotico ${t}">${icon(ic, 16)}</span><div class="grow"><b>${n.title}</b><div class="small muted">${n.body}</div></div><span class="small muted">${E.ago(n.created_at)}</span>${n.read ? '' : html`<span class="badge b-info">Nouveau</span>`}</a>`; }) : E.empty('bell', 'Aucune notification', 'Tout est sous contrôle.')}</div>`.s;
      $('#all', el) && $('#all', el).addEventListener('click', async () => { await E.api('/api/notifications/read', { method: 'POST', body: {} }); E.refreshBell && E.refreshBell(); draw(); });
      el.onclick = async (e) => { const a = e.target.closest('[data-n]'); if (a) { try { await E.api('/api/notifications/read', { method: 'POST', body: { ids: [+a.dataset.n] } }); E.refreshBell && E.refreshBell(); } catch { /* */ } } };
    };
    draw();
  };
})();
