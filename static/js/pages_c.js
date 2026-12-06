/* EAGLE SERVICES — pages : rapports, stagiaires & cotations, finance, stock, achats, personnel */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;
  const go = (h) => { location.hash = h; };
  const KINDS = { mecanicien: 'Mécanicien', chef_mecanicien: 'Chef mécanicien', secretaire: 'Secrétaire', comptable: 'Comptable', encadreur: 'Encadreur', direction: 'Direction', autre: 'Autre' };
  const dayFmt = (s) => (s.length === 7 ? E.monthLabel(s) : s.slice(8) + '/' + s.slice(5, 7));

  /* ========================= Rapports ========================= */
  E.pages.reports = async (el) => {
    el.innerHTML = html`${E.head('Rapports du garage', 'Activité, recettes, dépenses et performance — exportables en PDF signé')}
      <div class="card"><div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr));align-items:end">
        <div class="field"><label>Période</label><select class="select" id="pt"><option value="jour">Jour</option><option value="semaine">Semaine</option><option value="mois" selected>Mois</option><option value="annee">Année</option><option value="perso">Personnalisée</option></select></div>
        <div class="field" id="refw"><label>Date de référence</label><input class="input" type="date" id="ref" value="${E.today()}"></div>
        <div class="field" id="fw" hidden><label>Du</label><input class="input" type="date" id="df" value="${E.today().slice(0, 8)}01"></div><div class="field" id="tw" hidden><label>Au</label><input class="input" type="date" id="dt" value="${E.today()}"></div>
        <div style="display:flex;gap:8px"><button class="btn" id="prev">${icon('eye', 16)} Aperçu</button>${E.can('reports.generate') ? html`<button class="btn primary" id="gen">${icon('file', 16)} Générer le PDF</button>` : ''}</div></div></div>
      <div id="out" style="margin-top:16px"></div><div class="card" style="margin-top:16px"><div class="card-h"><h3>Rapports générés</h3></div><div id="hist">${E.skel(3)}</div></div>`.s;
    const pt = $('#pt', el), q = () => (pt.value === 'perso' ? { from: $('#df', el).value, to: $('#dt', el).value } : { type: pt.value, ref: $('#ref', el).value });
    pt.addEventListener('change', () => { const c = pt.value === 'perso'; $('#refw', el).hidden = c; $('#fw', el).hidden = !c; $('#tw', el).hidden = !c; });
    const preview = async () => {
      const out = $('#out', el); out.innerHTML = E.skel(4, 40).s;
      try {
        const d = await E.api('/api/reports/preview?' + E.qs(q()));
        out.innerHTML = html`<div class="small muted" style="margin-bottom:8px">Période : <b>${E.date(d.from)}</b> au <b>${E.date(d.to)}</b></div>
          <div class="grid g4" data-stagger>${E.kpi('Recettes encaissées', d.revenue, 'wallet', { money: 2, tint: 'ok' })}${E.kpi('Dépenses', d.expenses, 'trend', { money: 2, tint: 'orange' })}${E.kpi('Bénéfice net', d.profit, 'dollar', { money: 2, tint: d.profit < 0 ? 'danger' : '' })}${E.kpi('Facturé', d.invoiced, 'receipt', { money: 2, sub: `${d.invoices_count} facture(s)` })}</div>
          <div class="grid g4" style="margin-top:16px" data-stagger>${E.kpi('Véhicules reçus', d.received, 'car')}${E.kpi('Interventions terminées', d.finished, 'check', { tint: 'ok' })}${E.kpi('Entretiens', d.maintenance, 'clipboard')}${E.kpi('Impayés (global)', d.unpaid, 'warn', { money: 2, tint: 'danger' })}</div>
          <div class="grid g-main" style="margin-top:16px"><div class="card"><div class="card-h"><h3>Recettes et dépenses</h3><small>par ${d.granularity}</small></div><div id="c1"></div></div><div class="card"><div class="card-h"><h3>Modes de paiement</h3></div><div id="c2"></div></div></div>
          <div class="grid g3" style="margin-top:16px"><div class="card"><div class="card-h"><h3>Dépenses par catégorie</h3></div>${d.by_category.length ? E.hbars(d.by_category) : E.empty('chart', 'Aucune dépense')}</div>
            <div class="card"><div class="card-h"><h3>Meilleurs clients</h3></div>${d.top_clients.length ? E.hbars(d.top_clients) : E.empty('users', 'Aucune donnée')}</div>
            <div class="card"><div class="card-h"><h3>Performance des mécaniciens</h3></div>${d.mechanics.map((m) => html`<div class="list-row"><div class="grow"><b>${m.name}</b><div class="small muted">${m.assigned} assignée(s)</div></div><span class="badge b-ok">${m.completed} terminée(s)</span></div>`)}</div></div>`.s;
        E.stagger(out); E.countAll(out);
        if (d.series.length) E.lineChart($('#c1', out), { labels: d.series.map((s) => s.label), series: [{ name: 'Recettes', values: d.series.map((s) => s.revenue), color: 'var(--blue)' }, { name: 'Dépenses', values: d.series.map((s) => s.expenses), color: 'var(--orange)' }], labelFmt: dayFmt });
        else $('#c1', out).innerHTML = E.empty('chart', 'Aucune opération sur la période').s;
        E.donut($('#c2', out), { items: d.by_method.map((m) => ({ label: m.label, value: m.value })), fmt: (v) => E.money(v, false) });
      } catch (e) { out.innerHTML = ''; E.error(e); }
    };
    $('#prev', el).addEventListener('click', preview);
    const hist = async () => { try { const r = await E.api('/api/reports'); $('#hist', el).innerHTML = r.items.length ? html`<div class="table-wrap"><table class="t"><tbody>${r.items.map((x) => html`<tr class="click" data-id="${x.id}" data-n="${x.number}"><td><b>${x.number}</b></td><td>${x.title}</td><td>${E.date(x.date_from)} → ${E.date(x.date_to)}</td><td class="small muted">${x.generated_by_name || ''}</td><td class="r"><button class="btn sm">${icon('eye', 14)} Ouvrir</button></td></tr>`)}</tbody></table></div>`.s : E.empty('chart', 'Aucun rapport généré').s; } catch { /* */ } };
    $('#hist', el).addEventListener('click', (e) => { const t = e.target.closest('tr[data-id]'); t && E.openDoc('report', t.dataset.id, `Rapport ${t.dataset.n}`); });
    const gen = $('#gen', el);
    gen && gen.addEventListener('click', (e) => E.busy(gen, async () => { try { const b = pt.value === 'perso' ? { period_type: 'perso', date_from: $('#df', el).value, date_to: $('#dt', el).value } : { period_type: pt.value, ref: $('#ref', el).value }; const r = await E.api('/api/reports', { method: 'POST', body: b }); hist(); E.openDoc('report', r.id, 'Rapport du garage'); } catch (er) { E.error(er); } }));
    hist(); preview();
  };

  /* ========================= Stagiaires & cotations ========================= */
  const MAX = { theory: 20, practical: 20, discipline: 20, punctuality: 10, safety: 15, teamwork: 15 };
  const CRIT = { theory: 'Connaissances théoriques', practical: 'Compétences pratiques', discipline: 'Discipline', punctuality: 'Ponctualité', safety: 'Respect des consignes de sécurité', teamwork: 'Travail en équipe' };
  const apprec = (t) => (t >= 90 ? 'Excellent' : t >= 80 ? 'Très bien' : t >= 70 ? 'Bien' : t >= 60 ? 'Assez bien' : t >= 50 ? 'Passable' : 'Insuffisant');
  E.traineeForm = (v = {}, after) => E.form({ title: v.id ? 'Modifier le stagiaire' : 'Nouveau stagiaire', sub: v.matricule, width: 760, values: { ...v, supervisor_id_label: v.supervisor_name }, after,
    fields: [{ name: 'full_name', label: 'Nom complet', req: true }, { name: 'phone', label: 'Téléphone', type: 'tel' }, { name: 'email', label: 'E-mail', type: 'email' }, { name: 'school', label: 'Établissement' }, { name: 'field', label: 'Filière' },
      { name: 'supervisor_id', label: 'Encadreur', type: 'lookup', lookup: 'employees' }, { name: 'start_date', label: 'Début du stage', type: 'date' }, { name: 'end_date', label: 'Fin du stage', type: 'date' },
      { name: 'status', label: 'Statut', type: 'select', req: true, options: [['actif', 'Actif'], ['terminé', 'Terminé'], ['abandonné', 'Abandonné']], default: 'actif' }, { name: 'photo', label: 'Photo', type: 'photo' }, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
    onSubmit: (d) => E.api(v.id ? `/api/trainees/${v.id}` : '/api/trainees', { method: v.id ? 'PUT' : 'POST', body: d }) });
  E.evalForm = (v = {}, after, preset = {}) => {
    const vals = { eval_date: E.today(), ...preset, ...v }; if (v.id) vals.trainee_id_label = v.trainee_name;
    const m = E.form({ title: v.id ? `Modifier ${v.number}` : 'Nouvelle cotation', sub: 'Notation sur 100 points', width: 780, values: vals, after, submit: 'Enregistrer la cotation',
      fields: [{ name: 'trainee_id', label: 'Stagiaire', type: 'lookup', lookup: 'trainees', req: true }, { name: 'eval_date', label: 'Date', type: 'date', req: true }, { name: 'period_label', label: 'Période évaluée', placeholder: 'Semaine 4, Mois de novembre…' },
        { name: 'tools_mastery', label: 'Maîtrise des outils', type: 'select', options: ['Excellente', 'Bonne', 'Moyenne', 'Insuffisante'] },
        ...Object.keys(MAX).map((k) => ({ name: k, label: `${CRIT[k]} (/${MAX[k]})`, type: 'number', step: '0.5', min: 0, max: MAX[k], default: 0, req: true })), { name: 'comments', label: 'Commentaires', type: 'textarea', wide: true }],
      bodyBottom: html`<div class="alert" style="margin-top:14px;justify-content:space-between;align-items:center"><div><b>Total : <span id="tot">0</span> / 100</b> · Note : <span id="n20">0</span> / 20</div><span class="badge b-info" id="apr">—</span></div>`,
      onSubmit: (d) => E.api(v.id ? `/api/evaluations/${v.id}` : '/api/evaluations', { method: v.id ? 'PUT' : 'POST', body: d }) });
    const upd = () => { const t = Object.keys(MAX).reduce((a, k) => a + (parseFloat($(`[name="${k}"]`, m.body).value) || 0), 0); $('#tot', m.body).textContent = t.toFixed(1).replace('.0', ''); $('#n20', m.body).textContent = (t / 5).toFixed(1).replace('.0', ''); $('#apr', m.body).textContent = apprec(t); };
    m.body.addEventListener('input', upd); upd(); return m;
  };
  E.pages.trainees = async (el, r) => {
    if (r.id) return traineeProfile(el, +r.id);
    el.innerHTML = html`${E.head('Stagiaires', 'Suivi des stagiaires, encadrement et cotations', html`${E.can('evaluations.write') ? html`<button class="btn" id="ev">${icon('grad', 16)} Nouvelle cotation</button>` : ''}${E.can('trainees.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouveau stagiaire</button>` : ''}`)}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/trainees', export: true, searchPlaceholder: 'Nom, école, filière…', emptyIcon: 'grad', emptyTitle: 'Aucun stagiaire',
      filters: [{ name: 'status', label: 'Tous les statuts', options: [['actif', 'Actif'], ['terminé', 'Terminé'], ['abandonné', 'Abandonné']] }],
      columns: [{ label: 'Stagiaire', render: (t) => html`<div class="cell-main">${E.avatar(t.full_name, t.photo_url)}<div><b>${t.full_name}</b><small>${t.matricule}</small></div></div>` }, { label: 'École / filière', render: (t) => html`${t.school || '—'}<div class="small muted">${t.field || ''}</div>` },
        { label: 'Encadreur', render: (t) => t.supervisor_name || '—' }, { label: 'Stage', render: (t) => html`<span class="small">${E.date(t.start_date)} → ${E.date(t.end_date)}</span>` },
        { label: 'Moyenne', class: 'r', render: (t) => (t.avg_total != null ? html`<b>${t.avg_total}</b><span class="muted"> /100</span>` : '—') }, { label: 'Statut', render: (t) => E.badge('gen', t.status) }],
      onRow: (t) => go('#/trainees/' + t.id), actions: () => (E.can('trainees.write') ? E.actBtn('edit', 'edit', 'Modifier') : ''), onAction: (a, t) => E.traineeForm(t, () => T.reload()) });
    const add = $('#add', el); add && add.addEventListener('click', () => E.traineeForm({}, () => T.reload()));
    const ev = $('#ev', el); ev && ev.addEventListener('click', () => E.evalForm({}, (e) => { E.openDoc('evaluation', e.id, `Cotation ${e.number}`); }));
    if (r.query.new && add) add.click();
  };
  async function traineeProfile(el, id) {
    el.innerHTML = E.skel(5, 40).s; let t;
    try { t = await E.api('/api/trainees/' + id); } catch (e) { el.innerHTML = E.empty('warn', 'Stagiaire introuvable', e.message).s; return; }
    const ev = t.evaluations.slice().reverse();
    el.innerHTML = html`<a class="btn ghost sm" href="#/trainees" style="margin-bottom:10px">${icon('chevL', 14)} Stagiaires</a>
      <div class="card" style="display:flex;gap:18px;align-items:center;flex-wrap:wrap"><span class="avatar" style="width:72px;height:72px;font-size:24px">${t.photo_url ? html`<img src="${t.photo_url}" alt="">` : E.initials(t.full_name)}</span>
        <div style="flex:1;min-width:220px"><h1 style="font-size:24px">${t.full_name}</h1><div class="muted">${t.matricule} · ${t.school || ''} ${t.field ? '— ' + t.field : ''}</div><div class="small" style="margin-top:6px">Encadreur : <b>${t.supervisor_name || '—'}</b> · Stage du ${E.date(t.start_date)} au ${E.date(t.end_date)}</div></div>
        <div class="actions">${E.badge('gen', t.status)}${E.can('evaluations.write') ? html`<button class="btn primary" id="ev">${icon('grad', 16)} Nouvelle cotation</button>` : ''}${E.can('trainees.write') ? html`<button class="btn" id="ed">${icon('edit', 16)}</button>` : ''}</div></div>
      <div class="grid g-main" style="margin-top:16px"><div class="card"><div class="card-h"><h3>Progression</h3><small>Total /100 par cotation</small></div><div id="ch"></div></div>
        <div class="card"><div class="card-h"><h3>Cotations (${t.evaluations.length})</h3></div>${t.evaluations.length ? t.evaluations.map((e) => html`<div class="list-row"><div class="grow"><b>${e.number}</b><div class="small muted">${E.date(e.eval_date)} · ${e.period_label || ''}</div></div><span class="badge b-info">${e.total}/100</span><button class="btn sm icon ghost" data-ev="${e.id}" data-n="${e.number}" title="Voir">${icon('eye', 14)}</button></div>`) : E.empty('grad', 'Aucune cotation')}</div></div>`.s;
    if (ev.length) E.lineChart($('#ch', el), { labels: ev.map((e) => E.date(e.eval_date).slice(0, 5)), series: [{ name: 'Total /100', values: ev.map((e) => e.total), color: 'var(--blue)' }], fmt: (v) => v + ' / 100', labelFmt: (s) => s, height: 240 }); else $('#ch', el).innerHTML = E.empty('chart', 'Pas encore de données').s;
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-ev]'); b && E.openDoc('evaluation', b.dataset.ev, `Cotation ${b.dataset.n}`); });
    $('#ev', el) && $('#ev', el).addEventListener('click', () => E.evalForm({}, () => E.route(true), { trainee_id: id, trainee_id_label: t.full_name }));
    $('#ed', el) && $('#ed', el).addEventListener('click', () => E.traineeForm(t, () => E.route(true)));
  }
  E.pages.evaluations = async (el) => {
    el.innerHTML = html`${E.head('Fiches de cotation', 'Évaluations des stagiaires — notation sur 100', E.can('evaluations.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvelle cotation</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/evaluations', per: 300, searchPlaceholder: 'Stagiaire ou N°…', emptyIcon: 'grad', emptyTitle: 'Aucune cotation',
      columns: [{ label: 'Cotation', render: (e) => html`<b>${e.number}</b><div class="small muted">${E.date(e.eval_date)}</div>` }, { label: 'Stagiaire', render: (e) => html`<b>${e.trainee_name}</b><div class="small muted">${e.school || ''}</div>` }, { label: 'Période', key: 'period_label' },
        { label: 'Total /100', class: 'r', render: (e) => html`<b>${e.total}</b>` }, { label: 'Note /20', class: 'r', render: (e) => e.note20 }, { label: 'Appréciation', render: (e) => html`<span class="badge ${e.total >= 70 ? 'b-ok' : e.total >= 50 ? 'b-warn' : 'b-danger'}">${e.appreciation}</span>` }],
      onRow: (e) => E.openDoc('evaluation', e.id, `Cotation ${e.number}`), actions: () => (E.can('evaluations.write') ? html`${E.actBtn('edit', 'edit', 'Modifier')}${E.actBtn('del', 'trash', 'Supprimer')}` : ''),
      onAction: async (a, e) => { if (a === 'edit') E.evalForm(await E.api('/api/evaluations/' + e.id), () => T.reload()); if (a === 'del') E.del(`/api/evaluations/${e.id}`, `la cotation ${e.number}`, () => T.reload()); } });
    const add = $('#add', el); add && add.addEventListener('click', () => E.evalForm({}, (e) => { T.reload(); E.openDoc('evaluation', e.id, `Cotation ${e.number}`); }));
  };
  E.pages['my-space'] = async (el) => {
    el.innerHTML = E.skel(5, 40).s; let t;
    try { t = await E.api('/api/me/trainee'); } catch (e) { el.innerHTML = E.head('Mon espace stagiaire') .s + E.empty('grad', 'Dossier introuvable', e.message).s; return; }
    const ev = t.evaluations.slice().reverse();
    el.innerHTML = html`${E.head('Mon espace stagiaire', `${t.full_name} — ${t.school || ''}`)}
      <div class="grid g4" data-stagger>${E.kpi('Moyenne générale', t.average ?? 0, 'trend', { count: t.average != null, raw: t.average == null, sub: 'sur 100' })}${E.kpi('Cotations', t.evaluations.length, 'grad')}${E.kpi('Encadreur', t.supervisor_name || '—', 'user', { count: false, raw: true })}${E.kpi('Fin du stage', E.date(t.end_date), 'calendar', { count: false, raw: true })}</div>
      <div class="grid g-main" style="margin-top:16px"><div class="card"><div class="card-h"><h3>Ma progression</h3></div><div id="ch"></div></div>
        <div class="card"><div class="card-h"><h3>Mes cotations</h3></div>${t.evaluations.length ? t.evaluations.map((e) => html`<div class="list-row"><div class="grow"><b>${e.number}</b><div class="small muted">${E.date(e.eval_date)} · ${e.appreciation}</div></div><span class="badge b-info">${e.total}/100</span><button class="btn sm icon ghost" data-ev="${e.id}" data-n="${e.number}">${icon('eye', 14)}</button></div>`) : E.empty('grad', 'Aucune cotation pour le moment')}</div></div>`.s;
    E.stagger(el); E.countAll(el);
    if (ev.length) E.lineChart($('#ch', el), { labels: ev.map((e) => E.date(e.eval_date).slice(0, 5)), series: [{ name: 'Total /100', values: ev.map((e) => e.total), color: 'var(--blue)' }], fmt: (v) => v + ' / 100', labelFmt: (s) => s, height: 240 }); else $('#ch', el).innerHTML = E.empty('chart', 'Pas encore de données').s;
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-ev]'); b && E.openDoc('evaluation', b.dataset.ev, `Cotation ${b.dataset.n}`, { shareable: false }); });
  };

  /* ========================= Finance : paiements, dépenses, caisse ========================= */
  E.pages.payments = async (el) => {
    const meta = await E.financeMeta();
    el.innerHTML = html`${E.head('Paiements', 'Encaissements enregistrés — jamais modifiés, seulement annulés avec motif')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/payments', export: true, searchPlaceholder: 'Facture, client, référence…', emptyIcon: 'wallet', emptyTitle: 'Aucun paiement',
      filters: [{ name: 'method', label: 'Tous les modes', options: meta.methods.map((m) => [m, m]) }, { name: 'from', label: 'Du', type: 'date' }, { name: 'to', label: 'Au', type: 'date' }, { name: 'voided', label: 'Valides', options: [['1', 'Annulés'], ['0', 'Valides']] }],
      columns: [{ label: 'Date', render: (p) => E.date(p.paid_at) }, { label: 'Facture', render: (p) => html`<a href="#/invoices?open=${p.invoice_id}"><b>${p.invoice_number}</b></a>` }, { label: 'Client', key: 'client_name' },
        { label: 'Mode', render: (p) => html`${p.method}<div class="small muted">${p.reference || ''}</div>` }, { label: 'Montant', class: 'r', render: (p) => html`<b class="mono" style="${p.voided_at ? 'text-decoration:line-through;opacity:.55' : ''}">${E.money(p.amount)}</b>` },
        { label: 'Reçu par', render: (p) => p.received_by_name || '—' }, { label: 'État', render: (p) => (p.voided_at ? html`<span class="badge b-danger" title="${p.void_reason}">Annulé</span>` : html`<span class="badge b-ok">Valide</span>`) }],
      actions: (p) => (!p.voided_at && E.can('payments.void') ? E.actBtn('void', 'x', 'Annuler le paiement') : ''),
      onAction: async (a, p) => { const r = await E.prompt({ title: 'Annuler le paiement', label: 'Motif', confirmText: 'Annuler le paiement' }); if (r) try { await E.api(`/api/payments/${p.id}/void`, { method: 'POST', body: { reason: r } }); E.toast('Paiement annulé'); T.reload(); } catch (e) { E.error(e); } } });
  };
  E.pages.expenses = async (el) => {
    const meta = await E.financeMeta();
    el.innerHTML = html`${E.head('Dépenses', 'Charges du garage, justificatifs et fournisseurs', E.can('expenses.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvelle dépense</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/expenses', export: true, sort: '', searchPlaceholder: 'Description, fournisseur…', emptyIcon: 'trend', emptyTitle: 'Aucune dépense',
      filters: [{ name: 'category', label: 'Toutes les catégories', options: meta.expense_categories.map((c) => [c, c]) }, { name: 'from', label: 'Du', type: 'date' }, { name: 'to', label: 'Au', type: 'date' }],
      columns: [{ label: 'Date', render: (x) => E.date(x.expense_date) }, { label: 'Dépense', render: (x) => html`<b>${x.description}</b><div class="small muted">${x.category}${x.supplier_name ? ' · ' + x.supplier_name : ''}</div>` }, { label: 'Mode', key: 'method' },
        { label: 'Montant', class: 'r', render: (x) => html`<b class="mono" style="${x.voided_at ? 'text-decoration:line-through;opacity:.55' : ''}">${E.money(x.amount)}</b>` }, { label: 'Justificatif', render: (x) => (x.proof_file_url ? html`<a href="${x.proof_file_url}" target="_blank" rel="noopener">${icon('image', 14)} Voir</a>` : '—') },
        { label: 'Saisi par', render: (x) => x.created_by_name || '—' }, { label: 'État', render: (x) => (x.voided_at ? html`<span class="badge b-danger" title="${x.void_reason}">Annulée</span>` : '') }],
      actions: (x) => (!x.voided_at && E.can('expenses.void') ? E.actBtn('void', 'x', 'Annuler') : ''),
      onAction: async (a, x) => { const r = await E.prompt({ title: 'Annuler la dépense', label: 'Motif', confirmText: 'Annuler la dépense' }); if (r) try { await E.api(`/api/expenses/${x.id}/void`, { method: 'POST', body: { reason: r } }); E.toast('Dépense annulée'); T.reload(); } catch (e) { E.error(e); } } });
    const add = $('#add', el); add && add.addEventListener('click', () => E.form({ title: 'Nouvelle dépense', width: 640, values: { expense_date: E.today(), method: 'Espèces' }, after: () => T.reload(),
      fields: [{ name: 'category', label: 'Catégorie', type: 'select', req: true, options: meta.expense_categories }, { name: 'amount', label: 'Montant', type: 'number', step: '0.01', min: 0, req: true }, { name: 'description', label: 'Description', req: true, wide: true },
        { name: 'method', label: 'Mode de paiement', type: 'select', req: true, options: meta.methods }, { name: 'expense_date', label: 'Date', type: 'date', req: true }, { name: 'supplier_id', label: 'Fournisseur', type: 'lookup', lookup: 'suppliers' }, { name: 'reference', label: 'Référence / N° pièce' }, { name: 'proof_file', label: 'Justificatif (image)', type: 'photo', wide: true }],
      onSubmit: (d) => E.api('/api/expenses', { method: 'POST', body: d }) }));
  };
  E.pages.cash = async (el, r) => {
    let day = r.query.date || E.today();
    const draw = async () => {
      el.innerHTML = E.skel(5, 50).s; let c;
      try { c = await E.api('/api/cash?date=' + day); } catch (e) { el.innerHTML = E.empty('warn', 'Caisse indisponible', e.message).s; return; }
      const canClose = E.can('cash.close') && !c.closed;
      el.innerHTML = html`${E.head('Caisse', 'Journal de caisse en espèces et clôture journalière', html`<input class="input" type="date" id="d" value="${day}" max="${E.today()}" style="width:auto">${canClose ? html`<button class="btn primary" id="close">${icon('lock', 16)} Clôturer la journée</button>` : ''}${c.closed && E.can('cash.reopen') ? html`<button class="btn" id="reopen">Rouvrir</button>` : ''}`)}
        ${c.closed ? html`<div class="alert warn" style="margin-bottom:16px">${icon('lock', 18)}<div><b>Journée clôturée</b> par ${c.register.closed_by_name} le ${E.dt(c.register.closed_at)} — solde compté ${E.money(c.register.counted_balance)}${Math.abs(c.register.difference) > 0.005 ? html` · <b style="color:var(--danger)">écart ${E.money(c.register.difference)}</b>` : ' · aucun écart'}${c.register.notes ? html`<div class="small">${c.register.notes}</div>` : ''}</div></div>` : ''}
        <div class="grid g4" data-stagger>${E.kpi('Solde d’ouverture', c.opening, 'wallet', { money: 2 })}${E.kpi('Entrées espèces', c.cash_in, 'trend', { money: 2, tint: 'ok' })}${E.kpi('Sorties espèces', c.cash_out, 'trend', { money: 2, tint: 'orange' })}${E.kpi('Solde attendu', c.expected, 'dollar', { money: 2 })}</div>
        <div class="grid g-main" style="margin-top:16px"><div class="card"><div class="card-h"><h3>Mouvements du ${E.date(day)}</h3></div>${c.movements.length ? c.movements.map((m) => html`<div class="list-row"><span class="dotico ${m.kind === 'entree' ? 'ok' : 'orange'}">${icon(m.kind === 'entree' ? 'download' : 'upload', 15)}</span><div class="grow">${m.label}<div class="small muted">${m.reference || ''}</div></div><b class="mono" style="color:${m.kind === 'entree' ? 'var(--ok)' : 'var(--danger)'}">${m.kind === 'entree' ? '+' : '−'} ${E.money(m.amount)}</b></div>`) : E.empty('wallet', 'Aucun mouvement en espèces')}</div>
          <div style="display:grid;gap:16px;align-content:start"><div class="card"><div class="card-h"><h3>Soldes par mode</h3><small>cumul</small></div>${Object.entries(c.balances).map(([k, b]) => html`<div class="list-row"><div class="grow"><b>${k}</b><div class="small muted">+ ${E.money(b.in, false)} / − ${E.money(b.out, false)}</div></div><b class="mono">${E.money(b.balance)}</b></div>`)}</div></div></div>
        <div class="card" style="margin-top:16px"><div class="card-h"><h3>Historique des clôtures</h3></div>${c.history.length ? html`<div class="table-wrap"><table class="t"><thead><tr><th>Date</th><th class="r">Ouverture</th><th class="r">Attendu</th><th class="r">Compté</th><th class="r">Écart</th><th>Clôturé par</th></tr></thead><tbody>${c.history.map((h) => html`<tr class="click" data-day="${h.reg_date}"><td>${E.date(h.reg_date)}</td><td class="r mono">${E.money(h.opening_balance)}</td><td class="r mono">${E.money(h.expected_balance)}</td><td class="r mono">${E.money(h.counted_balance)}</td><td class="r mono" style="color:${Math.abs(h.difference) > 0.005 ? 'var(--danger)' : 'var(--ok)'}">${E.money(h.difference)}</td><td>${h.closed_by_name || ''}</td></tr>`)}</tbody></table></div>` : E.empty('lock', 'Aucune clôture')}</div>`.s;
      E.stagger(el); E.countAll(el);
      $('#d', el).addEventListener('change', (e) => { day = e.target.value || E.today(); draw(); });
      $('tbody', el) && $('.card:last-child', el).addEventListener('click', (e) => { const t = e.target.closest('tr[data-day]'); if (t) { day = t.dataset.day; draw(); } });
      $('#close', el) && $('#close', el).addEventListener('click', () => E.form({ title: `Clôturer la caisse du ${E.date(day)}`, sub: `Solde attendu : ${E.money(c.expected)}`, width: 480, submit: 'Clôturer', values: { counted_balance: c.expected }, after: () => { E.toast('Journée clôturée'); draw(); },
        fields: [{ name: 'counted_balance', label: 'Espèces comptées en caisse', type: 'number', step: '0.01', min: 0, req: true }, { name: 'notes', label: 'Notes (obligatoire en cas d’écart)', type: 'textarea' }],
        onSubmit: (d) => E.api('/api/cash/close', { method: 'POST', body: { ...d, date: day } }) }));
      $('#reopen', el) && $('#reopen', el).addEventListener('click', async () => { if (await E.confirm({ title: 'Rouvrir la caisse', message: `Rouvrir la journée du ${E.date(day)} ? L'action est tracée.`, confirmText: 'Rouvrir' })) try { await E.api(`/api/cash/${day}/reopen`, { method: 'POST' }); draw(); } catch (e) { E.error(e); } });
    };
    draw();
  };

  /* ========================= Stock, fournisseurs, achats ========================= */
  E.pages.stock = async (el) => {
    el.innerHTML = html`${E.head('Stock', 'Pièces, huiles et consommables — alertes de seuil et traçabilité des mouvements')}<div id="tabs"></div>`.s;
    E.tabs($('#tabs', el), [
      { id: 'items', label: 'Articles', render: (p) => {
        p.innerHTML = html`<div style="display:flex;justify-content:flex-end;margin-bottom:12px">${E.can('stock.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvel article</button>` : ''}</div><div id="tb"></div>`.s;
        const T = E.table($('#tb', p), { endpoint: '/api/stock', export: true, sort: 'name', searchPlaceholder: 'Désignation, référence, catégorie…', emptyIcon: 'package', emptyTitle: 'Aucun article',
          columns: [{ label: 'Article', sort: 'name', render: (s) => html`<div class="cell-main"><span class="dotico ${s.low ? 'danger' : ''}">${icon('package', 16)}</span><div><b>${s.name}</b><small>${s.sku || ''} ${s.category ? '· ' + s.category : ''}</small></div></div>` },
            { label: 'Quantité', sort: 'qty', class: 'r', render: (s) => html`<b class="${s.low ? '' : ''}" style="${s.low ? 'color:var(--danger)' : ''}">${E.num(s.qty)}</b> <span class="muted">${s.unit}</span>${s.low ? html` <span class="badge b-danger">Stock faible</span>` : ''}` },
            { label: 'Seuil', class: 'r', render: (s) => E.num(s.min_qty) }, ...(E.can('purchases.read') || E.can('finance.view') ? [{ label: 'Coût', class: 'r', render: (s) => E.money(s.cost_price) }] : []), { label: 'Prix de vente', sort: 'price', class: 'r', render: (s) => E.money(s.sale_price) }, { label: 'Fournisseur', render: (s) => s.supplier_name || '—' }],
          actions: () => (E.can('stock.write') ? html`${E.actBtn('mv', 'refresh', 'Mouvement de stock')}${E.actBtn('edit', 'edit', 'Modifier')}${E.actBtn('del', 'trash', 'Supprimer')}` : ''),
          onAction: (a, s) => { if (a === 'edit') stockForm(s, () => T.reload()); if (a === 'del') E.del(`/api/stock/${s.id}`, `l'article « ${s.name} »`, () => T.reload()); if (a === 'mv') moveForm(s, () => T.reload()); } });
        $('#add', p) && $('#add', p).addEventListener('click', () => stockForm({}, () => T.reload()));
      } },
      { id: 'moves', label: 'Mouvements', render: async (p) => { p.innerHTML = E.skel(5).s; try { const r = await E.api('/api/stock-movements'); p.innerHTML = html`<div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>Date</th><th>Article</th><th>Type</th><th class="r">Quantité</th><th>Motif</th><th>Par</th></tr></thead><tbody>${r.items.map((m) => html`<tr><td>${E.dt(m.created_at)}</td><td><b>${m.item_name}</b></td><td><span class="badge ${m.kind === 'entree' ? 'b-ok' : m.kind === 'sortie' ? 'b-orange' : 'b-info'}">${{ entree: 'Entrée', sortie: 'Sortie', ajustement: 'Ajustement' }[m.kind]}</span></td><td class="r mono" style="color:${m.qty >= 0 ? 'var(--ok)' : 'var(--danger)'}">${m.qty > 0 ? '+' : ''}${E.num(m.qty)} ${m.unit}</td><td>${m.reason || ''}</td><td class="small muted">${m.user_name || ''}</td></tr>`)}</tbody></table></div>${r.items.length ? '' : E.empty('refresh', 'Aucun mouvement')}</div>`.s; } catch (e) { p.innerHTML = E.empty('warn', 'Erreur', e.message).s; } } }], { key: 'stock' });
  };
  const stockForm = (v, after) => E.form({ title: v.id ? 'Modifier l’article' : 'Nouvel article', width: 700, values: { ...v, supplier_id_label: v.supplier_name }, after,
    fields: [{ name: 'name', label: 'Désignation', req: true, wide: true }, { name: 'sku', label: 'Référence' }, { name: 'category', label: 'Catégorie', placeholder: 'Huiles, Filtres, Freinage…' }, { name: 'unit', label: 'Unité', default: 'pièce' }, { name: 'location', label: 'Emplacement' },
      ...(v.id ? [] : [{ name: 'qty', label: 'Quantité initiale', type: 'number', step: 'any', min: 0, default: 0 }]), { name: 'min_qty', label: 'Seuil d’alerte', type: 'number', step: 'any', min: 0, default: 0 },
      { name: 'cost_price', label: 'Prix d’achat', type: 'number', step: '0.01', min: 0, default: 0 }, { name: 'sale_price', label: 'Prix de vente', type: 'number', step: '0.01', min: 0, default: 0 }, { name: 'supplier_id', label: 'Fournisseur', type: 'lookup', lookup: 'suppliers' }],
    onSubmit: (d) => E.api(v.id ? `/api/stock/${v.id}` : '/api/stock', { method: v.id ? 'PUT' : 'POST', body: d }) });
  const moveForm = (s, after) => E.form({ title: `Mouvement — ${s.name}`, sub: `Stock actuel : ${E.num(s.qty)} ${s.unit}`, width: 480, values: { kind: 'entree' }, after: () => { E.toast('Mouvement enregistré'); after(); },
    fields: [{ name: 'kind', label: 'Type', type: 'select', req: true, options: [['entree', 'Entrée'], ['sortie', 'Sortie'], ['ajustement', 'Ajustement (nouvelle quantité)']] }, { name: 'qty', label: 'Quantité', type: 'number', step: 'any', min: 0, req: true }, { name: 'reason', label: 'Motif', wide: true }],
    onSubmit: (d) => E.api(`/api/stock/${s.id}/movements`, { method: 'POST', body: d }) });

  E.pages.suppliers = async (el) => {
    el.innerHTML = html`${E.head('Fournisseurs', 'Annuaire des fournisseurs de pièces', E.can('purchases.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouveau fournisseur</button>` : '')}<div id="tb"></div>`.s;
    const form = (v) => E.form({ title: v.id ? 'Modifier le fournisseur' : 'Nouveau fournisseur', width: 600, values: v, after: () => T.reload(),
      fields: [{ name: 'name', label: 'Nom', req: true }, { name: 'contact', label: 'Contact' }, { name: 'phone', label: 'Téléphone', type: 'tel' }, { name: 'email', label: 'E-mail', type: 'email' }, { name: 'address', label: 'Adresse', wide: true }, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
      onSubmit: (d) => E.api(v.id ? `/api/suppliers/${v.id}` : '/api/suppliers', { method: v.id ? 'PUT' : 'POST', body: d }) });
    const T = E.table($('#tb', el), { endpoint: '/api/suppliers', export: true, emptyIcon: 'building', emptyTitle: 'Aucun fournisseur',
      columns: [{ label: 'Fournisseur', render: (s) => html`<div class="cell-main"><span class="dotico">${icon('building', 16)}</span><div><b>${s.name}</b><small>${s.contact || ''}</small></div></div>` }, { label: 'Téléphone', key: 'phone' }, { label: 'E-mail', key: 'email' }, { label: 'Adresse', key: 'address' }],
      actions: () => (E.can('purchases.write') ? html`${E.actBtn('edit', 'edit', 'Modifier')}${E.actBtn('del', 'trash', 'Supprimer')}` : ''), onAction: (a, s) => (a === 'edit' ? form(s) : E.del(`/api/suppliers/${s.id}`, `le fournisseur « ${s.name} »`, () => T.reload())) });
    $('#add', el) && $('#add', el).addEventListener('click', () => form({}));
  };

  E.pages.purchases = async (el) => {
    el.innerHTML = html`${E.head('Achats fournisseurs', 'Commandes de pièces et réception en stock', E.can('purchases.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvelle commande</button>` : '')}<div id="tb"></div>`.s;
    const st = { commande: ['b-warn', 'Commandé'], recu: ['b-ok', 'Reçu'], annule: ['b-danger', 'Annulé'] };
    const form = (v = {}) => { let ed; return E.form({ title: v.id ? `Modifier ${v.number}` : 'Nouvelle commande', width: 860, values: { order_date: E.today(), ...v, supplier_id_label: v.supplier_name }, after: () => T.reload(),
      fields: [{ name: 'supplier_id', label: 'Fournisseur', type: 'lookup', lookup: 'suppliers', req: true }, { name: 'order_date', label: 'Date de commande', type: 'date', req: true }, { name: 'notes', label: 'Notes', wide: true }],
      bodyBottom: html`<div class="field" style="margin-top:14px"><label>Articles commandés</label><div id="pi"></div></div>`,
      onReady: (m) => { ed = E.itemsEditor($('#pi', m.body), { items: (v.items || []).map((i) => ({ description: i.description, qty: i.qty, unit_cost: i.unit_cost, stock_item_id: i.stock_item_id })), costMode: true, kinds: false }); },
      onSubmit: (d) => { d.items = ed.get().items; return E.api(v.id ? `/api/purchases/${v.id}` : '/api/purchases', { method: v.id ? 'PUT' : 'POST', body: d }); } }); };
    const view = async (id) => {
      const p = await E.api('/api/purchases/' + id);
      const m = E.modal({ title: `Commande ${p.number}`, width: 760, body: html`<div style="display:flex;gap:8px;margin-bottom:12px"><span class="badge ${st[p.status][0]}">${st[p.status][1]}</span><span class="tag">${p.supplier_name}</span></div>${E.dl([['Date', E.date(p.order_date)], ['Reçue le', E.date(p.received_at)]])}<div class="card flush" style="margin-top:12px"><div class="table-wrap"><table class="t"><thead><tr><th>Article</th><th class="r">Qté</th><th class="r">Coût unit.</th><th class="r">Total</th></tr></thead><tbody>${p.items.map((i) => html`<tr><td>${i.description}</td><td class="r">${E.num(i.qty)}</td><td class="r mono">${E.money(i.unit_cost)}</td><td class="r mono">${E.money(i.total)}</td></tr>`)}</tbody><tfoot><tr><td colspan="3" class="r"><b>Total</b></td><td class="r mono"><b>${E.money(p.total)}</b></td></tr></tfoot></table></div></div>${p.notes ? html`<p class="muted">${p.notes}</p>` : ''}`,
        footer: html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>${p.status === 'commande' && E.can('purchases.write') ? html`<button class="btn ghost" data-a="cancel" style="color:var(--danger)">Annuler</button><button class="btn ghost" data-a="edit">${icon('edit', 15)} Modifier</button><button class="btn accent" data-a="recv">${icon('check', 15)} Réceptionner</button>` : ''}` });
      m.el.addEventListener('click', async (e) => {
        const a = e.target.closest('[data-a]'); if (!a) return;
        try {
          if (a.dataset.a === 'edit') { m.close(); form(p); }
          if (a.dataset.a === 'cancel') { if (await E.confirm({ title: 'Annuler la commande', message: `Annuler ${p.number} ?`, danger: true, confirmText: 'Annuler la commande' })) { await E.api(`/api/purchases/${id}/cancel`, { method: 'POST' }); m.close(); T.reload(); } }
          if (a.dataset.a === 'recv') { const meta = await E.financeMeta(); E.form({ title: 'Réceptionner la commande', sub: 'Le stock sera mis à jour automatiquement', width: 480, submit: 'Réceptionner', values: { method: 'Espèces', record_expense: E.can('expenses.write') },
            fields: [{ name: 'record_expense', label: 'Dépense', type: 'checkbox', checkLabel: 'Enregistrer aussi la dépense correspondante', hidden: !E.can('expenses.write') }, { name: 'method', label: 'Mode de paiement', type: 'select', options: meta.methods, req: true }],
            onSubmit: (d) => E.api(`/api/purchases/${id}/receive`, { method: 'POST', body: d }), after: () => { E.toast('Commande réceptionnée — stock mis à jour'); m.close(); T.reload(); } }); }
        } catch (er) { E.error(er); }
      });
    };
    const T = E.table($('#tb', el), { endpoint: '/api/purchases', export: true, searchPlaceholder: 'N° ou fournisseur…', emptyIcon: 'package', emptyTitle: 'Aucune commande',
      filters: [{ name: 'status', label: 'Tous les statuts', options: [['commande', 'Commandé'], ['recu', 'Reçu'], ['annule', 'Annulé']] }],
      columns: [{ label: 'Commande', render: (p) => html`<b>${p.number}</b><div class="small muted">${E.date(p.order_date)}</div>` }, { label: 'Fournisseur', key: 'supplier_name' }, { label: 'Total', class: 'r', render: (p) => html`<b class="mono">${E.money(p.total)}</b>` }, { label: 'Statut', render: (p) => html`<span class="badge ${st[p.status][0]}">${st[p.status][1]}</span>` }],
      onRow: (p) => view(p.id) });
    $('#add', el) && $('#add', el).addEventListener('click', () => form());
  };

  /* ========================= Personnel ========================= */
  E.pages.staff = async (el) => {
    el.innerHTML = html`${E.head('Personnel', 'Équipe du garage : mécaniciens, administration, encadreurs', E.can('staff.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvel employé</button>` : '')}<div id="tb"></div>`.s;
    const form = (v = {}) => E.form({ title: v.id ? 'Modifier l’employé' : 'Nouvel employé', sub: v.matricule, width: 720, values: v, after: () => T.reload(),
      fields: [{ name: 'full_name', label: 'Nom complet', req: true }, { name: 'phone', label: 'Téléphone', type: 'tel' }, { name: 'email', label: 'E-mail', type: 'email' }, { name: 'position', label: 'Poste' },
        { name: 'kind', label: 'Fonction', type: 'select', req: true, options: Object.entries(KINDS), default: 'mecanicien' }, { name: 'specialty', label: 'Spécialité' }, { name: 'hire_date', label: 'Date d’embauche', type: 'date' },
        ...(E.can('finance.view') ? [{ name: 'salary', label: 'Salaire mensuel', type: 'number', step: '0.01', min: 0 }] : []), { name: 'status', label: 'Statut', type: 'select', req: true, options: [['actif', 'Actif'], ['congé', 'Congé'], ['parti', 'Parti']], default: 'actif' }, { name: 'photo', label: 'Photo', type: 'photo' }, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
      onSubmit: (d) => E.api(v.id ? `/api/staff/${v.id}` : '/api/staff', { method: v.id ? 'PUT' : 'POST', body: d }) });
    const T = E.table($('#tb', el), { endpoint: '/api/staff', export: true, searchPlaceholder: 'Nom, poste, matricule…', emptyIcon: 'team', emptyTitle: 'Aucun employé',
      filters: [{ name: 'kind', label: 'Toutes les fonctions', options: Object.entries(KINDS) }, { name: 'status', label: 'Tous les statuts', options: [['actif', 'Actif'], ['congé', 'Congé'], ['parti', 'Parti']] }],
      columns: [{ label: 'Employé', render: (s) => html`<div class="cell-main">${E.avatar(s.full_name, s.photo_url)}<div><b>${s.full_name}</b><small>${s.matricule}</small></div></div>` }, { label: 'Fonction', render: (s) => html`${KINDS[s.kind] || s.kind}<div class="small muted">${s.position || ''}</div>` },
        { label: 'Contact', render: (s) => s.phone || '—' }, { label: 'Interventions', class: 'r', render: (s) => (['mecanicien', 'chef_mecanicien'].includes(s.kind) ? s.open_orders : '—') }, { label: 'Statut', render: (s) => E.badge('gen', s.status) }],
      actions: () => (E.can('staff.write') ? E.actBtn('edit', 'edit', 'Modifier') : ''), onAction: (a, s) => form(s), onRow: (s) => E.can('staff.write') && form(s) });
    $('#add', el) && $('#add', el).addEventListener('click', () => form());
  };
})();
