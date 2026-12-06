/* EAGLE SERVICES — pages : tableau de bord, clients, véhicules, interventions */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;
  const go = (h) => { location.hash = h; };
  const del = async (url, what, after) => {
    if (!(await E.confirm({ title: 'Supprimer', message: `Supprimer ${what} ? Cette action est enregistrée dans le journal d'audit.`, confirmText: 'Supprimer', danger: true, icon: 'trash' }))) return;
    try { await E.api(url, { method: 'DELETE' }); E.toast('Élément supprimé'); after && after(); } catch (e) { E.error(e); }
  };
  E.del = del;

  /* ========================= Formulaires réutilisables ========================= */
  E.clientForm = (v = {}, after) => E.form({
    title: v.id ? 'Modifier le client' : 'Nouveau client', sub: v.code, values: v, after,
    fields: [
      { name: 'kind', label: 'Type', type: 'select', req: true, options: [['particulier', 'Particulier'], ['entreprise', 'Entreprise']], default: 'particulier' },
      { name: 'name', label: 'Nom / Raison sociale', req: true }, { name: 'phone', label: 'Téléphone', type: 'tel', placeholder: '+243…' },
      { name: 'whatsapp', label: 'WhatsApp', type: 'tel', hint: 'Laissez vide pour reprendre le téléphone' }, { name: 'email', label: 'E-mail', type: 'email' },
      { name: 'id_number', label: "Pièce d'identité / N° RCCM" }, { name: 'address', label: 'Adresse', wide: true }, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
    onSubmit: (d) => E.api(v.id ? `/api/clients/${v.id}` : '/api/clients', { method: v.id ? 'PUT' : 'POST', body: d }),
  });
  E.vehicleForm = (v = {}, after) => E.form({
    title: v.id ? 'Modifier le véhicule' : 'Nouveau véhicule', values: v, after, width: 760,
    fields: [
      { name: 'client_id', label: 'Propriétaire', type: 'lookup', lookup: 'clients', req: true, placeholder: 'Rechercher un client…', wide: true },
      { name: 'brand', label: 'Marque', req: true }, { name: 'model', label: 'Modèle' },
      { name: 'plate', label: 'Immatriculation', req: true, placeholder: '1234 AB 08' }, { name: 'vin', label: 'N° de châssis (VIN)' },
      { name: 'year', label: 'Année', type: 'number', min: 1950, max: 2100 }, { name: 'vtype', label: 'Type', placeholder: 'Berline, 4×4, camion…' },
      { name: 'fuel', label: 'Carburant', type: 'select', options: ['Essence', 'Diesel', 'Hybride', 'Électrique', 'GPL'] }, { name: 'color', label: 'Couleur' },
      { name: 'mileage', label: 'Kilométrage actuel', type: 'number', min: 0 }, { name: 'photo', label: 'Photo', type: 'photo' },
      { name: 'next_service_date', label: 'Prochain entretien (date)', type: 'date' }, { name: 'next_service_km', label: 'Prochain entretien (km)', type: 'number', min: 0 },
      { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
    onSubmit: (d) => E.api(v.id ? `/api/vehicles/${v.id}` : '/api/vehicles', { method: v.id ? 'PUT' : 'POST', body: d }),
  });
  E.visitForm = (vid, mileage, after) => E.form({
    title: 'Ajouter un passage au garage', sub: 'Enregistre la visite dans l’historique du véhicule', width: 520, after, submit: 'Enregistrer le passage',
    values: { visit_date: E.today(), mileage },
    fields: [{ name: 'visit_date', label: 'Date', type: 'date', req: true }, { name: 'mileage', label: 'Kilométrage', type: 'number', min: 0 },
      { name: 'reason', label: 'Motif de la visite', wide: true, placeholder: 'Contrôle, devis, retrait…' }, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
    onSubmit: (d) => E.api(`/api/vehicles/${vid}/visits`, { method: 'POST', body: d }),
  });
  /* complète automatiquement le client quand on choisit un véhicule */
  E.linkVehicleClient = (root) => root.addEventListener('pick', (e) => {
    const it = e.detail; if (!it || !it.client_id || it.sale_price !== undefined) return;
    const cl = $('[data-lookup=clients]', root); if (cl && !$('input[type=hidden]', cl).value) cl.setValue(it.client_id, it.sub);
  });

  E.woForm = (v = {}, after, preset = {}) => {
    let ed; const vals = { ...preset, ...v, received_at: v.received_at || E.today() };
    if (v.id) { vals.client_id_label = v.client_name; vals.vehicle_id_label = `${v.plate} · ${v.brand} ${v.model || ''}`; vals.mechanic_id_label = v.mechanic_name; }
    const m = E.form({
      title: v.id ? `Modifier ${v.number}` : 'Nouvel ordre de travail', sub: v.id ? '' : 'Réception du véhicule', width: 820, values: vals, after, submit: v.id ? 'Enregistrer' : 'Réceptionner le véhicule',
      fields: [
        { name: 'client_id', label: 'Client', type: 'lookup', lookup: 'clients', req: true },
        { name: 'vehicle_id', label: 'Véhicule', type: 'lookup', lookup: 'vehicles', dep: 'client_id', req: true, hint: 'Filtré sur le client choisi' },
        { name: 'mechanic_id', label: 'Mécanicien assigné', type: 'lookup', lookup: 'employees' },
        { name: 'priority', label: 'Priorité', type: 'select', req: true, options: [['basse', 'Basse'], ['normale', 'Normale'], ['haute', 'Haute'], ['urgente', 'Urgente']], default: 'normale' },
        { name: 'received_at', label: 'Date de réception', type: 'date' }, { name: 'due_date', label: 'Livraison prévue', type: 'date' },
        { name: 'mileage_in', label: 'Kilométrage à l’entrée', type: 'number', min: 0 }, { name: 'labor_cost', label: "Main-d'œuvre", type: 'number', step: 'any', min: 0, default: 0 },
        { name: 'reported_problem', label: 'Problème signalé par le client', type: 'textarea', wide: true }, { name: 'planned_work', label: 'Travaux prévus', type: 'textarea', wide: true }],
      bodyBottom: html`<div class="field" style="margin-top:14px"><label>Pièces & fournitures</label><div id="woItems"></div></div>`,
      onReady: (mm) => { E.linkVehicleClient(mm.body); ed = E.itemsEditor($('#woItems', mm.body), { items: (v.parts || []).map((p) => ({ kind: 'piece', description: p.description, qty: p.qty, unit_price: p.unit_price, stock_item_id: p.stock_item_id })), simple: true, kinds: false }); },
      onSubmit: (d) => { d.parts = ed.get().items; return E.api(v.id ? `/api/workorders/${v.id}` : '/api/workorders', { method: v.id ? 'PUT' : 'POST', body: d }); },
    });
    return m;
  };

  /* ========================= Tableau de bord ========================= */
  E.pages.dashboard = async (el) => {
    const u = E.state.user; const first = (u.full_name || '').split(' ')[0];
    el.innerHTML = html`${E.head(`Bonjour, ${first} 👋`, `${new Date().toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })} · ${E.state.settings.garage_name || ''}`,
      html`${E.can('workorders.write') ? html`<a class="btn primary" href="#/workorders?new=1">${icon('plus', 16)} Réceptionner un véhicule</a>` : ''}${E.can('invoices.write') ? html`<a class="btn" href="#/invoices?new=1">${icon('receipt', 16)} Nouvelle facture</a>` : ''}`)}<div class="grid g4" data-stagger>${[1, 2, 3, 4].map(() => html`<div class="card"><div class="skeleton" style="height:90px"></div></div>`)}</div>`.s;
    let d; try { d = await E.api('/api/dashboard'); } catch (e) { el.innerHTML += E.empty('warn', 'Chargement impossible', e.message).s; return; }
    const f = d.finance, c = d.counts, tiles = [];
    if (f) tiles.push(E.kpi('Facturé aujourd’hui', f.ca_day, 'receipt', { money: 2, sub: `Ce mois : ${E.money(f.ca_month, false)}` }), E.kpi('Encaissé ce mois', f.in_month, 'wallet', { money: 2, tint: 'ok', sub: `Aujourd’hui : ${E.money(f.in_day, false)}` }),
      E.kpi('Dépenses du mois', f.exp_month, 'trend', { money: 2, tint: 'orange', sub: `Bénéfice : ${E.money(f.profit_month, false)}` }), E.kpi('Impayés', f.unpaid_total, 'warn', { money: 2, tint: 'danger', sub: d.invoices ? `${d.invoices.unpaid} facture(s) à encaisser` : '' }));
    tiles.push(E.kpi('En réparation', c.in_repair, 'wrench', { sub: `${c.waiting} en attente` }), E.kpi('Prêts à livrer', c.ready, 'check', { tint: 'ok', sub: 'Véhicules terminés' }),
      E.kpi('Clients', c.clients, 'users', { sub: `${c.vehicles} véhicules` }), E.kpi(f ? 'Équipe' : 'Mécaniciens', c.mechanics, 'team', { sub: `${c.trainees} stagiaires` }));
    const act = d.activity.map((x) => x.n);
    el.innerHTML = html`${E.head(`Bonjour, ${first}`, `${new Date().toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}`,
      html`${E.can('workorders.write') ? html`<a class="btn primary" href="#/workorders?new=1">${icon('plus', 16)} Réceptionner un véhicule</a>` : ''}${E.can('invoices.write') ? html`<a class="btn" href="#/invoices?new=1">${icon('receipt', 16)} Nouvelle facture</a>` : ''}`)}
      <div class="grid g4" data-stagger>${tiles}</div>
      <div class="grid g-main" style="margin-top:16px">
        <div class="card"><div class="card-h"><div><h3>${f ? 'Recettes et dépenses' : 'Activité du garage'}</h3><small>${f ? '12 derniers mois' : 'Véhicules reçus — 14 derniers jours'}</small></div></div><div id="ch1"></div></div>
        <div class="card"><div class="card-h"><div><h3>Atelier en cours</h3><small>Répartition par statut</small></div></div><div id="ch2"></div></div>
      </div>
      <div class="grid g3" style="margin-top:16px">
        <div class="card"><div class="card-h"><h3>Activité récente</h3></div>${d.recent.length ? d.recent.map((r) => html`<a class="list-row" href="${r.link}" style="color:inherit;text-decoration:none"><span class="dotico ${r.kind === 'payment' ? 'ok' : r.kind === 'work' ? 'orange' : ''}">${icon(r.kind === 'payment' ? 'wallet' : r.kind === 'work' ? 'wrench' : 'receipt', 16)}</span><div class="grow"><div style="font-size:13px">${r.text}</div><small class="muted">${E.ago(r.at)}</small></div>${r.amount != null ? html`<b class="mono">${E.money(r.amount, false)}</b>` : ''}</a>`) : E.empty('history', 'Aucune activité')}</div>
        <div class="card"><div class="card-h"><h3>Entretiens à prévoir</h3><a class="btn sm ghost" href="#/maintenance-due">Tout voir</a></div><div id="due">${E.skel(3)}</div></div>
        <div class="card"><div class="card-h"><h3>${f ? 'Dépenses du mois' : 'Types d’entretien'}</h3></div><div id="ch3"></div></div>
      </div>`.s;
    E.stagger(el); E.countAll(el);
    const stl = { receptionne: 'var(--faint)', diagnostic: 'var(--orange)', reparation: 'var(--blue)', attente_pieces: '#c28a00', termine: 'var(--ok)' };
    if (f) E.lineChart($('#ch1', el), { labels: d.monthly.map((m) => m.label), series: [{ name: 'Recettes', values: d.monthly.map((m) => m.revenue), color: 'var(--blue)' }, { name: 'Dépenses', values: d.monthly.map((m) => m.expenses), color: 'var(--orange)' }] });
    else E.barChart($('#ch1', el), { labels: d.activity.map((x) => x.d), series: [{ name: 'Véhicules reçus', values: act, color: 'var(--blue)' }], labelFmt: (s) => s.slice(8) + '/' + s.slice(5, 7), fmt: (v) => v + ' véhicule(s)' });
    E.donut($('#ch2', el), { items: d.work_status.map((s) => ({ label: E.badgeLabel('wo', s.label), value: s.value, color: stl[s.label] })), center: { value: d.work_status.reduce((a, b) => a + b.value, 0), label: 'en cours' } });
    const mix = f ? d.expense_mix : d.service_mix;
    if (mix.length) { $('#ch3', el).innerHTML = E.hbars(mix, f ? (v) => E.money(v, false) : (v) => v).s; } else $('#ch3', el).innerHTML = E.empty('chart', 'Aucune donnée').s;
    if (E.can('maintenance.read')) { try { const r = await E.api('/api/maintenance-due'); $('#due', el).innerHTML = r.items.length ? r.items.slice(0, 5).map((x) => html`<a class="list-row" href="#/vehicles/${x.id}" style="color:inherit;text-decoration:none"><div class="grow"><b>${x.plate}</b><div class="small muted">${x.client_name}</div></div>${E.badge('due', x.due_status)}</a>`).join('') : E.empty('check', 'Tout est à jour').s; } catch { $('#due', el).innerHTML = ''; } } else $('#due', el).innerHTML = E.empty('lock', 'Accès restreint').s;
  };

  /* ========================= Clients ========================= */
  E.pages.clients = async (el, r) => {
    if (r.id) return clientProfile(el, +r.id);
    el.innerHTML = html`${E.head('Clients', 'Fichier clients, véhicules associés et soldes', E.can('clients.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouveau client</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/clients', export: E.can('exports.run') || true, searchPlaceholder: 'Nom, téléphone, code…', emptyIcon: 'users', emptyTitle: 'Aucun client',
      emptyText: 'Ajoutez votre premier client pour commencer.', sort: 'name',
      columns: [{ label: 'Client', sort: 'name', render: (c) => html`<div class="cell-main">${E.avatar(c.name)}<div><b>${c.name}</b><small>${c.code} · ${c.kind === 'entreprise' ? 'Entreprise' : 'Particulier'}</small></div></div>` },
        { label: 'Contact', render: (c) => html`${c.phone || '—'}<div class="small muted">${c.email || ''}</div>` }, { label: 'Véhicules', key: 'vehicles_count', class: 'r' },
        { label: 'Solde dû', sort: 'balance', class: 'r', render: (c) => (c.balance > 0.005 ? html`<b class="mono" style="color:var(--danger)">${E.money(c.balance)}</b>` : html`<span class="muted">—</span>`) }],
      onRow: (c) => go('#/clients/' + c.id),
      actions: (c) => html`${E.actBtn('wa', 'chat', 'WhatsApp')}${E.can('clients.write') ? E.actBtn('edit', 'edit', 'Modifier') : ''}${E.can('clients.delete') ? E.actBtn('del', 'trash', 'Supprimer') : ''}`,
      onAction: (a, c) => { if (a === 'edit') E.clientForm(c, () => T.reload()); if (a === 'del') del(`/api/clients/${c.id}`, `le client « ${c.name} »`, () => T.reload()); if (a === 'wa') { const l = E.waLink(c.whatsapp || c.phone, `Bonjour ${c.name}, `); l ? window.open(l, '_blank', 'noopener') : E.toast('Aucun numéro WhatsApp', { type: 'warn' }); } } });
    const add = $('#add', el); add && add.addEventListener('click', () => E.clientForm({}, () => T.reload()));
    if (r.query.new && add) add.click();
  };

  async function clientProfile(el, id) {
    el.innerHTML = E.skel(6, 40).s; let c;
    try { c = await E.api('/api/clients/' + id); } catch (e) { el.innerHTML = E.empty('warn', 'Client introuvable', e.message).s; return; }
    const sm = c.summary || {};
    el.innerHTML = html`<a class="btn ghost sm" href="#/clients" style="margin-bottom:10px">${icon('chevL', 14)} Clients</a>
      <div class="card" style="display:flex;gap:18px;align-items:center;flex-wrap:wrap"><span class="avatar" style="width:68px;height:68px;font-size:24px">${E.initials(c.name)}</span>
        <div style="flex:1;min-width:220px"><h1 style="font-size:24px">${c.name}</h1><div class="muted">${c.code} · ${c.kind === 'entreprise' ? 'Entreprise' : 'Particulier'}</div>
          <div style="display:flex;gap:16px;flex-wrap:wrap;margin-top:8px;font-size:13px">${c.phone ? html`<span>${icon('phone', 14)} ${c.phone}</span>` : ''}${c.email ? html`<span>${icon('mail', 14)} ${c.email}</span>` : ''}${c.address ? html`<span>${icon('building', 14)} ${c.address}</span>` : ''}</div></div>
        <div class="actions">${E.waLink(c.whatsapp || c.phone) ? html`<a class="btn accent" target="_blank" rel="noopener" href="${E.waLink(c.whatsapp || c.phone, 'Bonjour ' + c.name + ', ')}">${icon('chat', 16)} WhatsApp</a>` : ''}${E.can('clients.write') ? html`<button class="btn" id="ed">${icon('edit', 16)} Modifier</button>` : ''}${E.can('vehicles.write') ? html`<button class="btn primary" id="av">${icon('car', 16)} Ajouter un véhicule</button>` : ''}</div></div>
      <div class="grid g4" style="margin:16px 0" data-stagger>${E.kpi('Véhicules', c.vehicles.length, 'car')}${c.summary ? E.kpi('Total facturé', sm.invoiced, 'receipt', { money: 2 }) : ''}${c.summary ? E.kpi('Total payé', sm.paid, 'wallet', { money: 2, tint: 'ok' }) : ''}${c.summary ? E.kpi('Solde dû', Math.max(sm.invoiced - sm.paid, 0), 'warn', { money: 2, tint: 'danger' }) : ''}</div>
      <div id="tabs"></div>`.s;
    E.stagger(el); E.countAll(el);
    const vrow = (v) => html`<a class="list-row" href="#/vehicles/${v.id}" style="color:inherit;text-decoration:none"><span class="dotico">${icon('car', 16)}</span><div class="grow"><b>${v.plate}</b> · ${v.brand} ${v.model || ''}<div class="small muted">${v.year || ''} · ${E.km(v.mileage)}</div></div><span class="small muted">${v.next_service_date ? 'Entretien : ' + E.date(v.next_service_date) : ''}</span></a>`;
    const tabs = [{ id: 'veh', label: `Véhicules (${c.vehicles.length})`, render: (p) => { p.innerHTML = html`<div class="card">${c.vehicles.length ? c.vehicles.map(vrow) : E.empty('car', 'Aucun véhicule', 'Ajoutez le véhicule de ce client.')}</div>`.s; } }];
    if (c.invoices) tabs.push({ id: 'inv', label: `Factures (${c.invoices.length})`, render: (p) => { p.innerHTML = html`<div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>N°</th><th>Date</th><th class="r">Total</th><th class="r">Solde</th><th>Statut</th></tr></thead><tbody>${c.invoices.map((i) => html`<tr class="click" data-id="${i.id}"><td><b>${i.number}</b></td><td>${E.date(i.issue_date)}</td><td class="r mono">${E.money(i.total)}</td><td class="r mono">${E.money(i.balance)}</td><td>${E.badge('inv', i.status)}</td></tr>`)}</tbody></table></div>${c.invoices.length ? '' : E.empty('receipt', 'Aucune facture')}</div>`.s; p.addEventListener('click', (e) => { const t = e.target.closest('tr[data-id]'); t && go('#/invoices?open=' + t.dataset.id); }); } });
    if (c.workorders) tabs.push({ id: 'wo', label: `Interventions (${c.workorders.length})`, render: (p) => { p.innerHTML = html`<div class="card">${c.workorders.length ? c.workorders.map((w) => html`<a class="list-row" href="#/workorders/${w.id}" style="color:inherit;text-decoration:none"><span class="dotico orange">${icon('wrench', 16)}</span><div class="grow"><b>${w.number}</b> · ${w.plate}<div class="small muted">Reçu le ${E.date(w.received_at)}</div></div>${E.badge('wo', w.status)}</a>`) : E.empty('wrench', 'Aucune intervention')}</div>`.s; } });
    if (c.maintenance) tabs.push({ id: 'mnt', label: `Entretiens (${c.maintenance.length})`, render: (p) => { p.innerHTML = html`<div class="card">${c.maintenance.length ? c.maintenance.map((m) => html`<div class="list-row"><span class="dotico">${icon('clipboard', 16)}</span><div class="grow"><b>${m.service_type}</b> · ${m.plate}<div class="small muted">${E.date(m.service_date)} · ${E.km(m.mileage)}</div></div><button class="btn sm" data-pdf="${m.id}" data-n="${m.number}">${icon('eye', 14)} Fiche</button></div>`) : E.empty('clipboard', 'Aucun entretien')}</div>`.s; p.addEventListener('click', (e) => { const b = e.target.closest('[data-pdf]'); b && E.openDoc('maintenance', b.dataset.pdf, 'Fiche ' + b.dataset.n); }); } });
    E.tabs($('#tabs', el), tabs, { key: 'client' });
    const ed = $('#ed', el); ed && ed.addEventListener('click', () => E.clientForm(c, () => E.route(true)));
    const av = $('#av', el); av && av.addEventListener('click', () => E.vehicleForm({ client_id: c.id, client_id_label: c.name }, () => E.route(true)));
  }

  /* ========================= Véhicules ========================= */
  E.pages.vehicles = async (el, r) => {
    if (r.id) return vehicleProfile(el, +r.id);
    el.innerHTML = html`${E.head('Véhicules', 'Parc automobile, historique et alertes d’entretien', E.can('vehicles.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouveau véhicule</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/vehicles', export: true, searchPlaceholder: 'Plaque, marque, propriétaire, châssis…', emptyIcon: 'car', emptyTitle: 'Aucun véhicule',
      columns: [{ label: 'Véhicule', sort: 'plate', render: (v) => html`<div class="cell-main"><span class="dotico">${icon('car', 17)}</span><div><b>${v.plate}</b><small>${v.brand} ${v.model || ''} ${v.year || ''}</small></div></div>` },
        { label: 'Propriétaire', sort: 'client', render: (v) => v.client_name }, { label: 'Kilométrage', sort: 'mileage', class: 'r', render: (v) => E.km(v.mileage) },
        { label: 'Prochain entretien', render: (v) => (v.next_service_date || v.next_service_km ? html`${E.date(v.next_service_date)}<div class="small muted">${v.next_service_km ? E.km(v.next_service_km) : ''}</div>` : '—') },
        { label: 'État', render: (v) => (v.due_status ? E.badge('due', v.due_status) : html`<span class="muted">—</span>`) }],
      onRow: (v) => go('#/vehicles/' + v.id),
      actions: (v) => html`${E.can('vehicles.write') ? E.actBtn('visit', 'calendar', 'Ajouter un passage') : ''}${E.can('vehicles.write') ? E.actBtn('edit', 'edit', 'Modifier') : ''}${E.can('vehicles.delete') ? E.actBtn('del', 'trash', 'Supprimer') : ''}`,
      onAction: (a, v) => { if (a === 'edit') E.vehicleForm({ ...v, client_id_label: v.client_name }, () => T.reload()); if (a === 'visit') E.visitForm(v.id, v.mileage, () => T.reload()); if (a === 'del') del(`/api/vehicles/${v.id}`, `le véhicule ${v.plate}`, () => T.reload()); } });
    const add = $('#add', el); add && add.addEventListener('click', () => E.vehicleForm({}, () => T.reload()));
    if (r.query.new && add) add.click();
  };

  async function vehicleProfile(el, id) {
    el.innerHTML = E.skel(6, 40).s; let v;
    try { v = await E.api('/api/vehicles/' + id); } catch (e) { el.innerHTML = E.empty('warn', 'Véhicule introuvable', e.message).s; return; }
    const photo = v.photo_url || (v.photos[0] && v.photos[0].url);
    el.innerHTML = html`<a class="btn ghost sm" href="#/vehicles" style="margin-bottom:10px">${icon('chevL', 14)} Véhicules</a>
      <div class="card" style="display:flex;gap:20px;align-items:center;flex-wrap:wrap">
        <div style="width:150px;height:100px;border-radius:14px;overflow:hidden;background:var(--surface-2);display:grid;place-items:center;color:var(--faint)">${photo ? html`<img src="${photo}" alt="" style="width:100%;height:100%;object-fit:cover">` : icon('car', 44)}</div>
        <div style="flex:1;min-width:230px"><h1 style="font-size:26px;letter-spacing:.02em">${v.plate}</h1><div style="font-weight:600">${v.brand} ${v.model || ''} ${v.year || ''}</div>
          <div class="muted small" style="margin-top:4px">Propriétaire : <a href="#/clients/${v.client_id}"><b>${v.client_name}</b></a>${v.vin ? ' · VIN ' + v.vin : ''}${v.model_code ? ' · code ' + v.model_code : ''}${v.engine_code ? ' · moteur ' + v.engine_code : ''}</div><div style="margin-top:8px">${v.due_status ? E.badge('due', v.due_status) : ''}</div></div>
        <div class="actions">${E.can('vehicles.write') ? html`<button class="btn primary" id="visit">${icon('calendar', 16)} Ajouter un passage</button>` : ''}${E.can('workorders.write') ? html`<button class="btn" id="wo">${icon('wrench', 16)} Nouvelle intervention</button>` : ''}${E.can('maintenance.write') ? html`<a class="btn" href="#/maintenance?new=1&vehicle=${v.id}">${icon('clipboard', 16)} Fiche d’entretien</a>` : ''}${E.can('diagnostics.write') ? html`<a class="btn" href="#/diag-pro?vehicle=${v.id}">${icon('activity', 16)} Diagnostic avancé</a>` : ''}${E.can('parts.read') ? html`<a class="btn" href="#/parts?vehicle=${v.id}">${icon('scan', 16)} Pièces compatibles</a>` : ''}${E.can('vehicles.write') ? html`<button class="btn ghost icon" id="ed" title="Modifier">${icon('edit', 16)}</button>` : ''}</div></div>
      <div class="grid g4" style="margin:16px 0" data-stagger>${E.kpi('Kilométrage', v.mileage || 0, 'car', { sub: 'km' })}${E.kpi('Dernier entretien', E.date(v.last_service_date), 'history', { count: false, raw: true, sub: v.last_service_km ? E.km(v.last_service_km) : '' })}${E.kpi('Prochain entretien', E.date(v.next_service_date), 'calendar', { count: false, raw: true, tint: v.due_status === 'retard' ? 'danger' : v.due_status === 'bientot' ? 'orange' : '', sub: v.next_service_km ? E.km(v.next_service_km) : '' })}${E.kpi('Passages', v.visits.length, 'flag')}</div>
      <div id="tabs"></div>`.s;
    E.stagger(el); E.countAll(el);
    $('#visit', el) && $('#visit', el).addEventListener('click', () => E.visitForm(v.id, v.mileage, () => E.route(true)));
    $('#ed', el) && $('#ed', el).addEventListener('click', () => E.vehicleForm({ ...v, client_id_label: v.client_name }, () => E.route(true)));
    $('#wo', el) && $('#wo', el).addEventListener('click', () => E.woForm({}, (w) => go('#/workorders/' + w.id), { client_id: v.client_id, client_id_label: v.client_name, vehicle_id: v.id, vehicle_id_label: `${v.plate} · ${v.brand} ${v.model || ''}`, mileage_in: v.mileage }));
    const tabs = [{ id: 'visits', label: `Historique (${v.visits.length})`, render: (p) => { p.innerHTML = html`<div class="card"><div class="timeline">${v.visits.length ? v.visits.map((x) => html`<div class="tl"><b>${E.date(x.visit_date)}</b> · ${x.reason || 'Passage au garage'}<div class="small muted">${x.mileage ? E.km(x.mileage) : ''}${x.notes ? ' — ' + x.notes : ''}</div></div>`) : E.empty('flag', 'Aucun passage enregistré')}</div></div>`.s; } }];
    if (v.maintenance) tabs.push({ id: 'mnt', label: `Entretiens (${v.maintenance.length})`, render: (p) => { p.innerHTML = html`<div class="card">${v.maintenance.length ? v.maintenance.map((m) => html`<div class="list-row"><span class="dotico">${icon('clipboard', 16)}</span><div class="grow"><b>${m.service_type}</b> · ${E.date(m.service_date)} · ${E.km(m.mileage)}<div class="small muted">${m.work_done || ''}</div><div class="small">${m.parts_replaced ? 'Pièces : ' + m.parts_replaced : ''} ${m.oil_used ? '· Huile : ' + m.oil_used : ''}</div></div><button class="btn sm" data-pdf="${m.id}" data-n="${m.number}">${icon('eye', 14)} Fiche</button></div>`) : E.empty('clipboard', 'Aucune fiche d’entretien')}</div>`.s; p.addEventListener('click', (e) => { const b = e.target.closest('[data-pdf]'); b && E.openDoc('maintenance', b.dataset.pdf, 'Fiche ' + b.dataset.n); }); } });
    if (v.workorders) tabs.push({ id: 'wo', label: `Interventions (${v.workorders.length})`, render: (p) => { p.innerHTML = html`<div class="card">${v.workorders.length ? v.workorders.map((w) => html`<a class="list-row" href="#/workorders/${w.id}" style="color:inherit;text-decoration:none"><span class="dotico orange">${icon('wrench', 16)}</span><div class="grow"><b>${w.number}</b> · ${E.date(w.received_at)}<div class="small muted">${w.reported_problem || ''}</div></div>${E.badge('wo', w.status)}</a>`) : E.empty('wrench', 'Aucune intervention')}</div>`.s; } }, { id: 'parts', label: 'Pièces remplacées', render: (p) => { p.innerHTML = html`<div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>Date</th><th>Pièce</th><th>Qté</th><th>Ordre</th></tr></thead><tbody>${(v.parts || []).map((x) => html`<tr><td>${E.date(x.date)}</td><td>${x.description}</td><td>${E.num(x.qty)}</td><td>${x.number}</td></tr>`)}</tbody></table></div>${(v.parts || []).length ? '' : E.empty('package', 'Aucune pièce enregistrée')}</div>`.s; } });
    tabs.push({ id: 'photos', label: `Photos (${v.photos.length})`, render: (p) => {
      p.innerHTML = html`<div class="card"><div class="card-h"><h3>Photos du véhicule</h3>${E.can('vehicles.write') ? html`<label class="btn sm" style="cursor:pointer">${icon('upload', 14)} Ajouter<input type="file" accept="image/jpeg,image/png,image/webp" hidden id="ph"></label>` : ''}</div>
        <div class="grid g4">${v.photos.map((x) => html`<div style="position:relative"><img src="${x.url}" alt="" style="width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:12px">${E.can('vehicles.write') ? html`<button class="btn sm icon danger" data-dp="${x.id}" style="position:absolute;top:6px;right:6px">${icon('trash', 13)}</button>` : ''}</div>`)}</div>${v.photos.length ? '' : E.empty('image', 'Aucune photo')}</div>`.s;
      const ph = $('#ph', p); ph && ph.addEventListener('change', async () => { const fd = new FormData(); fd.append('file', ph.files[0]); try { await E.api(`/api/vehicles/${id}/photos`, { method: 'POST', form: fd }); E.toast('Photo ajoutée'); E.route(true); } catch (e) { E.error(e); } });
      p.addEventListener('click', async (e) => { const b = e.target.closest('[data-dp]'); if (b) { try { await E.api(`/api/vehicles/${id}/photos/${b.dataset.dp}`, { method: 'DELETE' }); E.route(true); } catch (er) { E.error(er); } } });
    } });
    if (v.labels && v.labels.length) tabs.push({ id: 'lab', label: 'Étiquettes', render: (p) => { p.innerHTML = html`<div class="card">${v.labels.map((l) => html`<div class="list-row"><span class="dotico orange">${icon('tag', 16)}</span><div class="grow"><b>${l.number}</b><div class="small muted">Prochain : ${E.date(l.next_service_date)} · ${E.km(l.next_service_km)}</div></div><button class="btn sm" data-l="${l.id}" data-n="${l.number}">${icon('eye', 14)} Voir</button></div>`)}</div>`.s; p.addEventListener('click', (e) => { const b = e.target.closest('[data-l]'); b && E.openDoc('label', b.dataset.l, 'Étiquette ' + b.dataset.n); }); } });
    E.tabs($('#tabs', el), tabs, { key: 'veh' });
  }

  /* ========================= Interventions (ordres de travail) ========================= */
  E.pages.workorders = async (el, r) => {
    if (r.id) return woDetail(el, +r.id);
    const mode = sessionStorage.getItem('wo_mode') || 'board';
    el.innerHTML = html`${E.head('Interventions', 'Suivi des véhicules à l’atelier, de la réception à la livraison', html`<div class="tabs" style="margin:0" id="mode"><button class="tab ${mode === 'board' ? 'active' : ''}" data-m="board">Tableau</button><button class="tab ${mode === 'list' ? 'active' : ''}" data-m="list">Liste</button></div>${E.can('workorders.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Réceptionner un véhicule</button>` : ''}`)}<div id="body"></div>`.s;
    $('#mode', el).addEventListener('click', (e) => { const b = e.target.closest('[data-m]'); if (b) { sessionStorage.setItem('wo_mode', b.dataset.m); E.route(true); } });
    const add = $('#add', el); add && add.addEventListener('click', () => E.woForm({}, (w) => go('#/workorders/' + w.id)));
    if (r.query.new && add) add.click();
    const body = $('#body', el);
    if (mode === 'list') {
      const T = E.table(body, { endpoint: '/api/workorders', export: true, searchPlaceholder: 'N°, plaque, client…', emptyIcon: 'wrench', emptyTitle: 'Aucune intervention', sort: 'number', dir: 'desc',
        filters: [{ name: 'status', label: 'Tous les statuts', options: E.WO_STATUS.map((s) => [s, E.badgeLabel('wo', s)]) }],
        columns: [{ label: 'N°', sort: 'number', render: (w) => html`<b>${w.number}</b><div class="small muted">${E.date(w.received_at)}</div>` }, { label: 'Véhicule', render: (w) => html`<b>${w.plate}</b><div class="small muted">${w.brand} ${w.model || ''}</div>` },
          { label: 'Client', render: (w) => w.client_name }, { label: 'Mécanicien', render: (w) => w.mechanic_name || html`<span class="muted">Non assigné</span>` },
          { label: 'Échéance', sort: 'due', render: (w) => E.date(w.due_date) }, { label: 'Statut', sort: 'status', render: (w) => E.badge('wo', w.status) }],
        onRow: (w) => go('#/workorders/' + w.id) });
      return;
    }
    body.innerHTML = E.skel(4, 60).s; let d;
    try { d = await E.api('/api/workorders-board'); } catch (e) { body.innerHTML = E.empty('warn', 'Chargement impossible', e.message).s; return; }
    const canMove = E.can('workorders.write') || E.can('workorders.progress');
    body.innerHTML = html`<div class="kanban">${d.statuses.map((s) => { const items = d.items.filter((w) => w.status === s.code); return html`<div class="kcol" data-col="${s.code}"><h4><span>${s.label}</span><span class="tag">${items.length}</span></h4>${items.map((w) => html`<div class="kcard" draggable="${canMove}" data-id="${w.id}" style="display:flex;gap:10px"><span class="prio ${w.priority}"></span><div style="flex:1;min-width:0"><div style="display:flex;justify-content:space-between;gap:8px"><b>${w.plate}</b><small class="muted">${w.number}</small></div><div class="small">${w.brand} ${w.model || ''}</div><div class="small muted" style="margin:4px 0">${w.client_name}</div><div style="display:flex;justify-content:space-between;align-items:center;gap:6px"><span class="small muted">${w.mechanic_name ? icon('user', 12) : ''} ${w.mechanic_name || 'Non assigné'}</span>${w.due_date ? html`<span class="tag">${E.date(w.due_date).slice(0, 5)}</span>` : ''}</div></div></div>`)}${items.length ? '' : html`<div class="small muted" style="text-align:center;padding:20px 0">Aucun véhicule</div>`}</div>`; })}</div>`.s;
    body.addEventListener('click', (e) => { const k = e.target.closest('.kcard'); if (k) go('#/workorders/' + k.dataset.id); });
    if (canMove) {
      let drag = null;
      body.addEventListener('dragstart', (e) => { const k = e.target.closest('.kcard'); if (k) { drag = k; k.style.opacity = .5; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', k.dataset.id); } });
      body.addEventListener('dragend', () => { if (drag) drag.style.opacity = ''; drag = null; $$('.kcol', body).forEach((c) => (c.style.outline = '')); });
      body.addEventListener('dragover', (e) => { const c = e.target.closest('.kcol'); if (c && drag) { e.preventDefault(); $$('.kcol', body).forEach((x) => (x.style.outline = x === c ? '2px dashed var(--blue)' : '')); } });
      body.addEventListener('drop', async (e) => {
        const c = e.target.closest('.kcol'); if (!c || !drag) return; e.preventDefault();
        const id = drag.dataset.id, to = c.dataset.col; if (drag.closest('.kcol') === c) return;
        try { await E.api(`/api/workorders/${id}/status`, { method: 'POST', body: { status: to } }); E.toast(`Statut : ${E.badgeLabel('wo', to)}`); E.route(true); } catch (er) { E.error(er); }
      });
    }
  };

  async function woDetail(el, id) {
    el.innerHTML = E.skel(6, 40).s; let w;
    try { w = await E.api('/api/workorders/' + id); } catch (e) { el.innerHTML = E.empty('warn', 'Intervention introuvable', e.message).s; return; }
    const canW = E.can('workorders.write'), canP = canW || E.can('workorders.progress');
    const total = (w.labor_cost || 0) + (w.parts_total || 0);
    const steps = E.WO_STATUS;
    el.innerHTML = html`<a class="btn ghost sm" href="#/workorders" style="margin-bottom:10px">${icon('chevL', 14)} Interventions</a>
      ${E.head(w.number, html`${w.plate} · ${w.brand} ${w.model || ''} — ${w.client_name}`, html`${E.badge('wo', w.status)}${E.badge('prio', w.priority)}<button class="btn" id="pdf">${icon('print', 16)} Ordre de travail</button>${canW ? html`<button class="btn" id="ed">${icon('edit', 16)} Modifier</button>` : ''}`)}
      ${canP ? html`<div class="card" style="margin-bottom:16px"><div class="card-h"><h3>Avancement</h3></div><div class="status-steps">${steps.map((s) => html`<button class="${w.status === s ? 'active' : ''}" data-s="${s}" ${s === 'livre' && !canW ? 'disabled' : ''}>${E.badgeLabel('wo', s)}</button>`)}</div></div>` : ''}
      <div class="grid g-main">
        <div style="display:grid;gap:16px;align-content:start">
          <div class="card"><div class="card-h"><h3>Détails</h3></div>${E.dl([['Client', html`<a href="#/clients/${w.client_id}">${w.client_name}</a>`], ['Véhicule', html`<a href="#/vehicles/${w.vehicle_id}">${w.plate}</a> · ${w.brand} ${w.model || ''}`], ['Mécanicien', w.mechanic_name], ['Reçu le', E.date(w.received_at)], ['Échéance', E.date(w.due_date)], ['Terminé le', E.date(w.finished_at)], ['Livré le', E.date(w.delivered_at)], ['Kilométrage entrée', w.mileage_in ? E.km(w.mileage_in) : null]])}
            <div style="margin-top:12px"><b class="small muted">PROBLÈME SIGNALÉ</b><p style="margin:4px 0 12px">${w.reported_problem || '—'}</p><b class="small muted">TRAVAUX PRÉVUS</b><p style="margin:4px 0 0">${w.planned_work || '—'}</p></div></div>
          <div class="card flush"><div class="card-h" style="padding:16px 18px 0"><h3>Pièces & fournitures</h3></div><div class="table-wrap"><table class="t"><thead><tr><th>Désignation</th><th class="r">Qté</th><th class="r">Prix</th><th class="r">Total</th></tr></thead><tbody>${w.parts.map((p) => html`<tr><td>${p.description}</td><td class="r">${E.num(p.qty)}</td><td class="r mono">${w.total != null ? E.money(p.unit_price) : '—'}</td><td class="r mono">${w.total != null ? E.money(p.total) : '—'}</td></tr>`)}</tbody>${w.total != null ? html`<tfoot><tr><td colspan="3" class="r">Main-d'œuvre</td><td class="r mono">${E.money(w.labor_cost)}</td></tr><tr><td colspan="3" class="r"><b>Total estimé</b></td><td class="r mono"><b>${E.money(total)}</b></td></tr></tfoot>` : ''}</table></div>${w.parts.length ? '' : E.empty('package', 'Aucune pièce')}</div>
          <div class="card"><div class="card-h"><h3>Photos avant / après</h3>${canP ? html`<span style="display:flex;gap:8px"><label class="btn sm" style="cursor:pointer">${icon('camera', 14)} Avant<input type="file" accept="image/*" hidden data-ph="avant"></label><label class="btn sm" style="cursor:pointer">${icon('camera', 14)} Après<input type="file" accept="image/*" hidden data-ph="apres"></label></span>` : ''}</div><div class="grid g4">${w.photos.map((x) => html`<div style="position:relative"><img src="${x.url}" alt="" style="width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:12px"><span class="badge ${x.kind === 'avant' ? 'b-warn' : 'b-ok'}" style="position:absolute;left:6px;top:6px">${x.kind === 'avant' ? 'Avant' : 'Après'}</span></div>`)}</div>${w.photos.length ? '' : E.empty('image', 'Aucune photo')}</div>
        </div>
        <div style="display:grid;gap:16px;align-content:start">
          <div class="card"><div class="card-h"><h3>Documents liés</h3></div>
            ${(w.diagnostics || []).map((d) => html`<a class="list-row" href="#/diagnostics" style="color:inherit;text-decoration:none"><span class="dotico">${icon('search', 15)}</span><div class="grow">Diagnostic ${d.number}</div></a>`)}
            ${(w.proformas || []).map((p) => html`<a class="list-row" href="#/proformas?open=${p.id}" style="color:inherit;text-decoration:none"><span class="dotico orange">${icon('file', 15)}</span><div class="grow">Pro forma ${p.number}</div>${E.badge('pro', p.status)}</a>`)}
            ${(w.invoices || []).map((i) => html`<a class="list-row" href="#/invoices?open=${i.id}" style="color:inherit;text-decoration:none"><span class="dotico ok">${icon('receipt', 15)}</span><div class="grow">Facture ${i.number}</div>${E.badge('inv', i.status)}</a>`)}
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">${E.can('proformas.write') ? html`<button class="btn sm" id="topro">${icon('file', 14)} Créer un pro forma</button>` : ''}${E.can('invoices.write') ? html`<button class="btn sm primary" id="toinv">${icon('receipt', 14)} Facturer</button>` : ''}${E.can('diagnostics.write') ? html`<a class="btn sm" href="#/diagnostics?new=1&wo=${w.id}">${icon('search', 14)} Diagnostic</a>` : ''}${E.can('causes.write') ? html`<a class="btn sm" href="#/causes?new=1&wo=${w.id}">${icon('flag', 14)} Bon de cause</a>` : ''}</div></div>
          <div class="card"><div class="card-h"><h3>Journal d’intervention</h3></div>${canP ? html`<div style="display:flex;gap:8px;margin-bottom:14px"><input class="input" id="note" placeholder="Ajouter une note d’avancement…"><button class="btn primary icon" id="addnote" aria-label="Ajouter">${icon('plus', 16)}</button></div>` : ''}
            <div class="timeline">${w.history.map((h) => html`<div class="tl"><div>${h.description}</div><div class="small muted">${E.dt(h.entry_date)} · ${h.user_name || ''}</div></div>`)}</div></div>
          ${canW ? html`<div class="card"><div class="card-h"><h3>Signature du client</h3></div>${(w.signatures || []).filter((s) => s.role === 'client').map((s) => html`<img src="${s.url}" alt="Signature" style="max-height:90px;display:block;margin-bottom:8px">`)}<button class="btn sm" id="sign">${icon('pen', 14)} Faire signer le client</button></div>` : ''}
          ${E.can('workorders.delete') ? html`<button class="btn danger" id="del">${icon('trash', 16)} Supprimer l’ordre</button>` : ''}
        </div></div>`.s;
    $('#pdf', el).addEventListener('click', () => E.openDoc('workorder', id, `Ordre de travail ${w.number}`));
    $('#ed', el) && $('#ed', el).addEventListener('click', () => E.woForm({ ...w }, () => E.route(true)));
    $('#del', el) && $('#del', el).addEventListener('click', () => del(`/api/workorders/${id}`, `l'ordre ${w.number}`, () => go('#/workorders')));
    $('#sign', el) && $('#sign', el).addEventListener('click', async () => { if (await E.signature({ docType: 'workorder', docId: id, role: 'client', signerName: w.client_name })) E.route(true); });
    el.addEventListener('click', async (e) => {
      const s = e.target.closest('[data-s]');
      if (s && s.dataset.s !== w.status) { try { await E.api(`/api/workorders/${id}/status`, { method: 'POST', body: { status: s.dataset.s } }); E.toast(`Statut : ${E.badgeLabel('wo', s.dataset.s)}`); E.route(true); } catch (er) { E.error(er); } }
      if (e.target.closest('#addnote')) { const n = $('#note', el); if (!n.value.trim()) return; try { await E.api(`/api/workorders/${id}/progress`, { method: 'POST', body: { description: n.value.trim() } }); E.route(true); } catch (er) { E.error(er); } }
      if (e.target.closest('#topro')) { try { const p = await E.api(`/api/workorders/${id}/to-proforma`, { method: 'POST' }); E.toast('Pro forma créé'); go('#/proformas?open=' + (p.id || '')); } catch (er) { E.error(er); } }
      if (e.target.closest('#toinv')) { try { const p = await E.api(`/api/workorders/${id}/to-invoice`, { method: 'POST' }); E.toast('Facture créée'); go('#/invoices?open=' + (p.id || '')); } catch (er) { E.error(er); } }
    });
    el.addEventListener('change', async (e) => {
      const f = e.target.closest('[data-ph]'); if (!f || !f.files[0]) return;
      const fd = new FormData(); fd.append('file', f.files[0]); fd.append('kind', f.dataset.ph);
      try { await E.api(`/api/workorders/${id}/photos`, { method: 'POST', form: fd }); E.toast('Photo ajoutée'); E.route(true); } catch (er) { E.error(er); }
    });
    const note = $('#note', el); note && note.addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#addnote', el).click(); });
  }
})();
