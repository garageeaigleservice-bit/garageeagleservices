/* EAGLE SERVICES — pages : factures, pro forma, documents, diagnostics, bons de cause, entretiens, étiquettes */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;
  const go = (h) => { location.hash = h; };
  let META;
  E.financeMeta = async () => META || (META = await E.api('/api/finance/meta'));

  /* ========================= Formulaire facture / pro forma ========================= */
  E.docForm = (kind, v = {}, after, preset = {}) => {
    const isInv = kind === 'invoice', base = isInv ? '/api/invoices' : '/api/proformas'; let ed;
    const frozen = isInv && v.id && v.paid_amount > 0;
    const vals = { payment_terms: v.id ? '' : (E.state.settings.payment_terms || ''), ...preset, ...v, issue_date: v.issue_date || E.today() };
    if (v.id) { vals.client_id_label = v.client_name; vals.vehicle_id_label = v.plate ? `${v.plate} · ${v.brand} ${v.model || ''}` : ''; }
    const fields = [
      { name: 'client_id', label: 'Client', type: 'lookup', lookup: 'clients', req: true, hidden: frozen },
      { name: 'vehicle_id', label: 'Véhicule', type: 'lookup', lookup: 'vehicles', dep: 'client_id', hidden: frozen },
      { name: 'issue_date', label: 'Date d’émission', type: 'date', hidden: frozen },
      isInv ? { name: 'due_date', label: 'Échéance de paiement', type: 'date' } : { name: 'valid_until', label: 'Valable jusqu’au', type: 'date', hint: `Par défaut : ${E.state.settings.proforma_validity_days || 15} jours` },
      { name: 'payment_terms', label: 'Conditions de paiement', type: 'textarea', rows: 2, wide: true }, { name: 'notes', label: 'Notes / observations', type: 'textarea', rows: 2, wide: true }];
    return E.form({
      title: v.id ? `Modifier ${v.number}` : isInv ? 'Nouvelle facture' : 'Nouveau pro forma', sub: frozen ? 'Facture encaissée : seules les conditions et notes sont modifiables' : '', width: 900, values: vals, fields,
      submit: v.id ? 'Enregistrer' : isInv ? 'Émettre la facture' : 'Créer le pro forma',
      after: (r) => { E.toast(v.id ? 'Document mis à jour' : isInv ? 'Facture émise' : 'Pro forma créé'); after && after(r); },
      bodyBottom: frozen ? '' : html`<div class="field" style="margin-top:14px"><label>Lignes du document</label><div id="docItems"></div></div>`,
      onReady: (m) => { E.linkVehicleClient(m.body); if (!frozen) ed = E.itemsEditor($('#docItems', m.body), { items: (v.items || []).map((i) => ({ ...i })), tva: v.id ? v.tva_rate : (E.state.settings.tva_rate ?? 16), dtype: v.discount_type || 'percent', dvalue: v.discount_value || 0 }); },
      onSubmit: (d) => {
        if (!frozen) { const g = ed.get(); if (!g.items.length) throw Object.assign(new Error('Ajoutez au moins une ligne au document'), { fields: {} }); Object.assign(d, g); }
        if (frozen) { delete d.client_id; delete d.vehicle_id; delete d.issue_date; }
        return E.api(v.id ? `${base}/${v.id}` : base, { method: v.id ? 'PUT' : 'POST', body: d });
      },
    });
  };

  E.paymentForm = async (inv, after) => {
    const meta = await E.financeMeta();
    return E.form({ title: 'Enregistrer un paiement', sub: `${inv.number} — solde ${E.money(inv.balance)}`, width: 500, after, submit: 'Encaisser',
      values: { amount: inv.balance, method: 'Espèces', paid_at: E.today() },
      fields: [{ name: 'amount', label: 'Montant', type: 'number', step: '0.01', min: 0, req: true }, { name: 'method', label: 'Mode de paiement', type: 'select', req: true, options: meta.methods },
        { name: 'paid_at', label: 'Date', type: 'date' }, { name: 'reference', label: 'Référence (transaction, chèque…)' }],
      onSubmit: (d) => E.api(`/api/invoices/${inv.id}/payments`, { method: 'POST', body: d }) });
  };

  /* ========================= Vue détaillée d'une facture ========================= */
  E.invoiceView = (id, onChange) => {
    const m = E.modal({ title: 'Facture', width: 940, body: E.skel(6, 26) });
    const changed = () => { onChange && onChange(); render(); };
    async function render() {
      let i; try { i = await E.api('/api/invoices/' + id); } catch (e) { m.set(E.empty('warn', 'Facture introuvable', e.message)); return; }
      $('h3', m.el).textContent = `${i.kind === 'avoir' ? 'Avoir' : 'Facture'} ${i.number}`;
      const pend = i.discount_status === 'pending', open = i.kind === 'facture' && ['emise', 'partielle'].includes(i.status);
      m.set(html`<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px">${E.badge('inv', i.status)}${i.overdue ? html`<span class="badge b-danger">Échue</span>` : ''}${pend ? html`<span class="badge b-warn">Remise à autoriser</span>` : ''}${i.origin_number ? html`<span class="tag">Sur facture ${i.origin_number}</span>` : ''}</div>
        <div class="grid g3" style="margin-bottom:16px"><div class="card tight"><div class="small muted">Client</div><b><a href="#/clients/${i.client_id}">${i.client_name}</a></b><div class="small">${i.client_phone || ''}</div></div>
          <div class="card tight"><div class="small muted">Véhicule</div><b>${i.plate || '—'}</b><div class="small">${i.brand || ''} ${i.model || ''}</div></div>
          <div class="card tight"><div class="small muted">Dates</div><b>${E.date(i.issue_date)}</b><div class="small">Échéance : ${E.date(i.due_date)}</div></div></div>
        <div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>Désignation</th><th class="r">Qté</th><th class="r">Prix unit.</th><th class="r">Total</th></tr></thead><tbody>${i.items.map((x) => html`<tr><td>${x.description}<div class="small muted">${{ piece: 'Pièce', service: 'Service', main_oeuvre: "Main-d'œuvre" }[x.kind] || ''}</div></td><td class="r">${E.num(x.qty)}</td><td class="r mono">${E.money(x.unit_price)}</td><td class="r mono">${E.money(x.total)}</td></tr>`)}</tbody></table></div></div>
        <div style="display:flex;justify-content:flex-end;margin-top:14px"><div class="tot-box" style="min-width:300px"><div><span class="muted">Sous-total</span><span class="mono">${E.money(i.subtotal)}</span></div>${i.discount_amount ? html`<div><span class="muted">Remise${i.discount_type === 'percent' ? ` (${i.discount_value} %)` : ''}</span><span class="mono">− ${E.money(i.discount_amount)}</span></div>` : ''}${i.tva_amount ? html`<div><span class="muted">TVA (${i.tva_rate} %)</span><span class="mono">${E.money(i.tva_amount)}</span></div>` : ''}<div class="big"><span>TOTAL</span><b>${E.money(i.total)}</b></div>${i.kind === 'facture' ? html`<div><span class="muted">Payé</span><span class="mono" style="color:var(--ok)">${E.money(i.paid_amount)}</span></div><div><span class="muted">Solde</span><b class="mono" style="color:${i.balance > 0 ? 'var(--danger)' : 'var(--ok)'}">${E.money(i.balance)}</b></div>` : ''}</div></div>
        ${i.payments.length ? html`<h4 style="margin:18px 0 6px">Paiements</h4><div class="card flush"><div class="table-wrap"><table class="t"><tbody>${i.payments.map((p) => html`<tr style="${p.voided_at ? 'opacity:.55;text-decoration:line-through' : ''}"><td>${E.date(p.paid_at)}</td><td>${p.method}${p.reference ? html`<div class="small muted">${p.reference}</div>` : ''}</td><td class="r mono"><b>${E.money(p.amount)}</b></td><td class="small muted">${p.received_by_name || ''}</td><td class="r">${p.voided_at ? html`<span class="badge b-danger">Annulé</span>` : E.can('payments.void') ? html`<button class="btn sm ghost" data-void="${p.id}">Annuler</button>` : ''}</td></tr>`)}</tbody></table></div></div>` : ''}
        ${(i.credit_note_list || []).length ? html`<div class="alert warn" style="margin-top:14px">${icon('info', 18)}<div>Avoir(s) émis : ${i.credit_note_list.map((c) => html`<a href="#/invoices?open=${c.id}"><b>${c.number}</b></a> (${E.money(c.total)}) `)}</div></div>` : ''}
        ${i.cancel_reason ? html`<div class="alert danger" style="margin-top:14px">${icon('warn', 18)}<div><b>Facture annulée</b> — ${i.cancel_reason}</div></div>` : ''}
        ${i.notes ? html`<p class="muted" style="margin-top:14px">${i.notes}</p>` : ''}`);
      const b = [html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>`];
      if (E.can('invoices.write') && i.kind === 'facture' && !['annulee'].includes(i.status)) b.push(html`<button class="btn ghost" data-a="sign">${icon('pen', 15)} Signature</button>`);
      if (i.can_edit && E.can('invoices.write')) b.push(html`<button class="btn ghost" data-a="edit">${icon('edit', 15)} Modifier</button>`);
      if (pend && E.can('discounts.approve')) b.push(html`<button class="btn accent" data-a="disc">${icon('shield', 15)} Autoriser la remise</button>`);
      if (i.kind === 'facture' && i.status !== 'annulee' && E.can('invoices.credit')) b.push(html`<button class="btn ghost" data-a="credit">Avoir</button>`);
      if (i.kind === 'facture' && !['annulee', 'avoir'].includes(i.status) && i.paid_amount <= 0 && E.can('invoices.cancel')) b.push(html`<button class="btn ghost" data-a="cancel" style="color:var(--danger)">Annuler</button>`);
      if (E.can('invoices.delete') && !i.payments.some((p) => !p.voided_at)) b.push(html`<button class="btn ghost" data-a="del" style="color:var(--danger)">${icon('trash', 15)}</button>`);
      if (open && E.can('payments.write') && !pend) b.push(html`<button class="btn primary" data-a="pay">${icon('wallet', 15)} Encaisser</button>`);
      b.push(html`<button class="btn ${open && !pend ? '' : 'primary'}" data-a="pdf">${icon('print', 15)} Document</button>`);
      m.setFooter(b);
      i._h = true; render.cur = i;
    }
    m.el.addEventListener('click', async (e) => {
      const i = render.cur; if (!i) return;
      const v = e.target.closest('[data-void]');
      if (v) { const r = await E.prompt({ title: 'Annuler le paiement', label: 'Motif de l’annulation', confirmText: 'Annuler le paiement' }); if (r) try { await E.api(`/api/payments/${v.dataset.void}/void`, { method: 'POST', body: { reason: r } }); E.toast('Paiement annulé'); changed(); } catch (er) { E.error(er); } return; }
      const a = e.target.closest('[data-a]'); if (!a) return;
      try {
        switch (a.dataset.a) {
          case 'pdf': E.openDoc('invoice', id, `${i.kind === 'avoir' ? 'Avoir' : 'Facture'} ${i.number}`); break;
          case 'pay': E.paymentForm(i, changed); break;
          case 'edit': { const full = await E.api('/api/invoices/' + id); E.docForm('invoice', full, changed); break; }
          case 'sign': if (await E.signature({ docType: 'invoice', docId: id, role: 'client', signerName: i.client_name })) changed(); break;
          case 'disc': if (await E.confirm({ title: 'Autoriser la remise', message: `Autoriser la remise de ${E.money(i.discount_amount)} sur ${i.number} ?`, confirmText: 'Autoriser' })) { await E.api(`/api/invoices/${id}/approve-discount`, { method: 'POST' }); E.toast('Remise autorisée'); changed(); } break;
          case 'credit': { const r = await E.prompt({ title: `Émettre un avoir sur ${i.number}`, label: 'Motif de l’avoir', confirmText: 'Émettre l’avoir' }); if (r) { const c = await E.api(`/api/invoices/${id}/credit-note`, { method: 'POST', body: { reason: r } }); E.toast(`Avoir ${c.number} émis`); onChange && onChange(); m.close(); E.invoiceView(c.id, onChange); } break; }
          case 'cancel': { const r = await E.prompt({ title: `Annuler ${i.number}`, label: 'Motif de l’annulation (conservé dans l’historique)', confirmText: 'Annuler la facture' }); if (r) { await E.api(`/api/invoices/${id}/cancel`, { method: 'POST', body: { reason: r } }); E.toast('Facture annulée'); changed(); } break; }
          case 'del': { const r = await E.prompt({ title: `Supprimer ${i.number}`, label: 'Motif de suppression', confirmText: 'Supprimer' }); if (r) { await E.api(`/api/invoices/${id}?reason=${encodeURIComponent(r)}`, { method: 'DELETE', body: { reason: r } }); E.toast('Facture supprimée'); onChange && onChange(); m.close(); } break; }
        }
      } catch (er) { E.error(er); }
    });
    render();
    return m;
  };

  /* ========================= Factures ========================= */
  E.pages.invoices = async (el, r) => {
    el.innerHTML = html`${E.head('Factures', 'Émission, encaissement, avoirs et suivi des impayés', E.can('invoices.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvelle facture</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/invoices', export: true, sort: 'number', dir: 'desc', searchPlaceholder: 'N°, client, plaque…', emptyIcon: 'receipt', emptyTitle: 'Aucune facture',
      filters: [{ name: 'status', label: 'Tous les statuts', options: [['emise', 'Émise'], ['partielle', 'Partiellement payée'], ['payee', 'Payée'], ['annulee', 'Annulée'], ['avoir', 'Avoir']] }, { name: 'from', label: 'Du', type: 'date' }, { name: 'to', label: 'Au', type: 'date' }],
      columns: [{ label: 'Facture', sort: 'number', render: (i) => html`<div class="cell-main"><span class="dotico ${i.kind === 'avoir' ? 'orange' : ''}">${icon('receipt', 16)}</span><div><b>${i.number}</b><small>${E.date(i.issue_date)}</small></div></div>` },
        { label: 'Client', sort: 'client', render: (i) => html`${i.client_name}<div class="small muted">${i.plate || ''}</div>` }, { label: 'Total', sort: 'total', class: 'r', render: (i) => html`<b class="mono">${E.money(i.total)}</b>` },
        { label: 'Solde', sort: 'balance', class: 'r', render: (i) => (i.balance > 0.005 ? html`<span class="mono" style="color:var(--danger)">${E.money(i.balance)}</span>` : html`<span class="muted">—</span>`) },
        { label: 'Statut', render: (i) => html`${E.badge('inv', i.status)}${i.overdue ? html` <span class="badge b-danger">Échue</span>` : ''}${i.discount_status === 'pending' ? html` <span class="badge b-warn">Remise</span>` : ''}` }],
      onRow: (i) => E.invoiceView(i.id, () => T.reload()),
      actions: (i) => html`${E.actBtn('pdf', 'print', 'Imprimer / PDF')}${i.kind === 'facture' && ['emise', 'partielle'].includes(i.status) && E.can('payments.write') && i.discount_status !== 'pending' ? E.actBtn('pay', 'wallet', 'Encaisser') : ''}`,
      onAction: (a, i) => { if (a === 'pdf') E.openDoc('invoice', i.id, `Facture ${i.number}`); if (a === 'pay') E.paymentForm(i, () => T.reload()); } });
    const add = $('#add', el); add && add.addEventListener('click', () => E.docForm('invoice', {}, (i) => { T.reload(); E.invoiceView(i.id, () => T.reload()); }));
    if (r.query.open) E.invoiceView(+r.query.open, () => T.reload());
    else if (r.query.new && add) add.click();
  };

  /* ========================= Pro forma ========================= */
  E.proformaView = (id, onChange) => {
    const m = E.modal({ title: 'Pro forma', width: 900, body: E.skel(6, 26) }); let cur;
    const changed = () => { onChange && onChange(); render(); };
    async function render() {
      let p; try { p = cur = await E.api('/api/proformas/' + id); } catch (e) { m.set(E.empty('warn', 'Introuvable', e.message)); return; }
      $('h3', m.el).textContent = `Pro forma ${p.number}`;
      const locked = p.status === 'converti';
      m.set(html`<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px">${E.badge('pro', p.status)}${p.expired ? html`<span class="badge b-danger">Expiré</span>` : ''}${p.invoice_number ? html`<span class="tag">Facture ${p.invoice_number}</span>` : ''}</div>
        <div class="grid g3" style="margin-bottom:16px"><div class="card tight"><div class="small muted">Client</div><b>${p.client_name}</b></div><div class="card tight"><div class="small muted">Véhicule</div><b>${p.plate || '—'}</b></div><div class="card tight"><div class="small muted">Validité</div><b>${E.date(p.valid_until)}</b></div></div>
        ${!locked && E.can('proformas.write') ? html`<div class="status-steps" style="margin-bottom:16px">${[['brouillon', 'Brouillon'], ['envoye', 'Envoyé au client'], ['valide', 'Validé par le client'], ['refuse', 'Refusé']].map(([s, l]) => html`<button class="${p.status === s ? 'active' : ''}" data-st="${s}">${l}</button>`)}</div>` : ''}
        <div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>Désignation</th><th class="r">Qté</th><th class="r">Prix unit.</th><th class="r">Total</th></tr></thead><tbody>${p.items.map((x) => html`<tr><td>${x.description}</td><td class="r">${E.num(x.qty)}</td><td class="r mono">${E.money(x.unit_price)}</td><td class="r mono">${E.money(x.total)}</td></tr>`)}</tbody></table></div></div>
        <div style="display:flex;justify-content:flex-end;margin-top:14px"><div class="tot-box" style="min-width:290px"><div><span class="muted">Sous-total</span><span class="mono">${E.money(p.subtotal)}</span></div>${p.discount_amount ? html`<div><span class="muted">Remise</span><span class="mono">− ${E.money(p.discount_amount)}</span></div>` : ''}${p.tva_amount ? html`<div><span class="muted">TVA (${p.tva_rate} %)</span><span class="mono">${E.money(p.tva_amount)}</span></div>` : ''}<div class="big"><span>TOTAL</span><b>${E.money(p.total)}</b></div></div></div>`);
      const b = [html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>`];
      if (!locked && E.can('proformas.write')) b.push(html`<button class="btn ghost" data-a="del" style="color:var(--danger)">${icon('trash', 15)}</button><button class="btn ghost" data-a="edit">${icon('edit', 15)} Modifier</button>`);
      if (!locked && E.can('invoices.write')) b.push(html`<button class="btn accent" data-a="conv" ${p.status === 'valide' ? '' : 'disabled title="Le pro forma doit d\'abord être validé"'}>${icon('receipt', 15)} Convertir en facture</button>`);
      if (p.invoice_id) b.push(html`<button class="btn" data-a="inv">Voir la facture</button>`);
      b.push(html`<button class="btn primary" data-a="pdf">${icon('print', 15)} Document</button>`);
      m.setFooter(b);
    }
    m.el.addEventListener('click', async (e) => {
      const p = cur; if (!p) return;
      const s = e.target.closest('[data-st]'); if (s && s.dataset.st !== p.status) { try { await E.api(`/api/proformas/${id}/status`, { method: 'POST', body: { status: s.dataset.st } }); changed(); } catch (er) { E.error(er); } return; }
      const a = e.target.closest('[data-a]'); if (!a) return;
      try {
        if (a.dataset.a === 'pdf') E.openDoc('proforma', id, `Pro forma ${p.number}`);
        if (a.dataset.a === 'edit') E.docForm('proforma', p, changed);
        if (a.dataset.a === 'inv') { m.close(); E.invoiceView(p.invoice_id); }
        if (a.dataset.a === 'del') { if (await E.confirm({ title: 'Supprimer', message: `Supprimer le pro forma ${p.number} ?`, danger: true, confirmText: 'Supprimer' })) { await E.api(`/api/proformas/${id}`, { method: 'DELETE' }); onChange && onChange(); m.close(); } }
        if (a.dataset.a === 'conv') { if (await E.confirm({ title: 'Convertir en facture', message: `Créer la facture correspondant au pro forma ${p.number} ?`, confirmText: 'Convertir' })) { const r = await E.api(`/api/proformas/${id}/convert`, { method: 'POST' }); E.toast('Facture créée'); onChange && onChange(); m.close(); E.invoiceView(r.invoice_id); } }
      } catch (er) { E.error(er); }
    });
    render(); return m;
  };
  E.pages.proformas = async (el, r) => {
    el.innerHTML = html`${E.head('Factures pro forma', 'Devis chiffrés, validation client et conversion en facture', E.can('proformas.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouveau pro forma</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/proformas', export: true, searchPlaceholder: 'N°, client, plaque…', emptyIcon: 'file', emptyTitle: 'Aucun pro forma',
      filters: [{ name: 'status', label: 'Tous les statuts', options: [['brouillon', 'Brouillon'], ['envoye', 'Envoyé'], ['valide', 'Validé'], ['refuse', 'Refusé'], ['converti', 'Converti']] }],
      columns: [{ label: 'Pro forma', render: (p) => html`<div class="cell-main"><span class="dotico orange">${icon('file', 16)}</span><div><b>${p.number}</b><small>${E.date(p.issue_date)}</small></div></div>` }, { label: 'Client', render: (p) => html`${p.client_name}<div class="small muted">${p.plate || ''}</div>` },
        { label: 'Validité', render: (p) => html`${E.date(p.valid_until)}${p.expired ? html` <span class="badge b-danger">Expiré</span>` : ''}` }, { label: 'Total', class: 'r', render: (p) => html`<b class="mono">${E.money(p.total)}</b>` }, { label: 'Statut', render: (p) => E.badge('pro', p.status) }],
      onRow: (p) => E.proformaView(p.id, () => T.reload()), actions: () => E.actBtn('pdf', 'print', 'Document'),
      onAction: (a, p) => E.openDoc('proforma', p.id, `Pro forma ${p.number}`) });
    const add = $('#add', el); add && add.addEventListener('click', () => E.docForm('proforma', {}, (p) => { T.reload(); E.proformaView(p.id, () => T.reload()); }));
    if (r.query.open) E.proformaView(+r.query.open, () => T.reload()); else if (r.query.new && add) add.click();
  };

  /* ========================= Centre de documents ========================= */
  E.pages.documents = async (el) => {
    const D = [['receipt', 'Facture', 'Facture professionnelle avec TVA, remise, PDF A4, partage WhatsApp / e-mail.', '#/invoices', 'invoices.read'],
      ['file', 'Facture pro forma', 'Devis chiffré valable 15 jours, convertible en facture.', '#/proformas', 'proformas.read'],
      ['chart', 'Rapport du garage', 'Rapport journalier, hebdomadaire, mensuel ou annuel avec graphiques.', '#/reports', 'reports.read'],
      ['clipboard', 'Fiche d’entretien', 'Historique d’entretien, prochaine échéance calculée automatiquement.', '#/maintenance', 'maintenance.read'],
      ['grad', 'Fiche de cotation stagiaire', 'Évaluation sur 100 avec appréciation automatique.', '#/evaluations', 'evaluations.read'],
      ['search', 'Reçu de diagnostic', 'Diagnostic OBD, codes défaut, encaissement et conversion en pro forma.', '#/diagnostics', 'diagnostics.read'],
      ['flag', 'Bon de cause', 'Cause de panne validée par le chef mécanicien.', '#/causes', 'causes.read'],
      ['tag', 'Étiquette d’entretien', 'Étiquette adhésive aux dimensions personnalisables (80×50, 90×60…).', '#/labels', 'labels.read']].filter((d) => E.can(d[4]));
    el.innerHTML = html`${E.head('Documents', 'Les huit documents officiels de la plateforme — chacun avec son historique et son modèle d’impression')}<div class="grid g3" data-stagger>${D.map(([ic, t, d, h]) => html`<a class="hub-card" href="${h}"><div class="ico">${icon(ic, 22)}</div><div><b>${t}</b><div class="small muted" style="margin-top:4px">${d}</div></div></a>`)}</div>`.s;
    E.stagger(el);
  };

  /* ========================= Diagnostics / reçus ========================= */
  const codesEditor = (host, codes = []) => {
    let rows = codes.length ? codes.map((c) => ({ ...c })) : [{ code: '', description: '', severity: 'moyenne' }];
    const draw = () => { host.innerHTML = html`<div style="display:grid;gap:8px">${rows.map((c, i) => html`<div style="display:grid;grid-template-columns:110px 1fr 120px 34px;gap:8px" data-r="${i}"><input class="input" data-k="code" placeholder="P0299" value="${c.code}"><input class="input" data-k="description" placeholder="Description" value="${c.description || ''}"><select class="select" data-k="severity">${['faible', 'moyenne', 'élevée'].map((s) => html`<option ${c.severity === s ? 'selected' : ''}>${s}</option>`)}</select><button type="button" class="btn ghost sm icon" data-del>${icon('trash', 14)}</button></div>`)}</div><button type="button" class="btn sm" data-add style="margin-top:8px">${icon('plus', 14)} Ajouter un code</button>`.s; };
    host.addEventListener('input', (e) => { const r = e.target.closest('[data-r]'); if (r && e.target.dataset.k) rows[+r.dataset.r][e.target.dataset.k] = e.target.value; });
    host.addEventListener('click', (e) => { if (e.target.closest('[data-add]')) { rows.push({ code: '', description: '', severity: 'moyenne' }); draw(); } const d = e.target.closest('[data-del]'); if (d) { rows.splice(+d.closest('[data-r]').dataset.r, 1); if (!rows.length) rows.push({ code: '', description: '', severity: 'moyenne' }); draw(); } });
    draw(); return { get: () => rows.filter((r) => r.code.trim()) };
  };
  E.diagForm = (v = {}, after, preset = {}) => {
    let ce; const vals = { ...preset, ...v, diag_date: v.diag_date || E.today() };
    if (v.id) { vals.client_id_label = v.client_name; vals.vehicle_id_label = `${v.plate} · ${v.brand} ${v.model || ''}`; vals.technician_id_label = v.technician_name; }
    return E.form({ title: v.id ? `Modifier ${v.number}` : 'Nouveau diagnostic', sub: 'Le reçu de diagnostic est généré automatiquement', width: 820, values: vals, after, submit: v.id ? 'Enregistrer' : 'Créer le diagnostic',
      fields: [{ name: 'client_id', label: 'Client', type: 'lookup', lookup: 'clients', req: true }, { name: 'vehicle_id', label: 'Véhicule', type: 'lookup', lookup: 'vehicles', dep: 'client_id', req: true },
        { name: 'diag_date', label: 'Date', type: 'date', req: true }, { name: 'mileage', label: 'Kilométrage', type: 'number', min: 0 }, { name: 'technician_id', label: 'Technicien', type: 'lookup', lookup: 'employees' },
        { name: 'fee', label: 'Frais de diagnostic', type: 'number', step: '0.01', min: 0, default: 0 }, { name: 'reported_problems', label: 'Problèmes signalés', type: 'textarea', wide: true, rows: 2 },
        { name: 'obd_results', label: 'Résultats du scan OBD', type: 'textarea', wide: true, rows: 2 }, { name: 'anomalies', label: 'Anomalies constatées', type: 'textarea', wide: true, rows: 2 }, { name: 'recommended_solutions', label: 'Solutions recommandées', type: 'textarea', wide: true, rows: 2 }],
      bodyBottom: html`<div class="field" style="margin-top:14px"><label>Codes défaut (DTC)</label><div id="codes"></div></div>`,
      onReady: (m) => { E.linkVehicleClient(m.body); ce = codesEditor($('#codes', m.body), v.codes || []); },
      onSubmit: (d) => { d.codes = ce.get(); return E.api(v.id ? `/api/diagnostics/${v.id}` : '/api/diagnostics', { method: v.id ? 'PUT' : 'POST', body: d }); } });
  };
  E.diagView = (id, onChange) => {
    const m = E.modal({ title: 'Diagnostic', width: 860, body: E.skel(5, 28) }); let cur;
    async function render() {
      let d; try { d = cur = await E.api('/api/diagnostics/' + id); } catch (e) { m.set(E.empty('warn', 'Introuvable', e.message)); return; }
      $('h3', m.el).textContent = `Diagnostic ${d.number}`;
      m.set(html`<div style="display:flex;gap:8px;margin-bottom:14px;flex-wrap:wrap"><span class="badge ${d.receipt_paid ? 'b-ok' : 'b-warn'}">Reçu ${d.receipt_number} — ${d.receipt_paid ? 'encaissé (' + (d.receipt_method || '') + ')' : 'à encaisser'}</span><span class="tag">${E.money(d.fee)}</span></div>
        ${E.dl([['Client', d.client_name], ['Véhicule', `${d.plate} · ${d.brand} ${d.model || ''}`], ['Date', E.date(d.diag_date)], ['Kilométrage', d.mileage ? E.km(d.mileage) : null], ['Technicien', d.technician_name]])}
        ${[['Problèmes signalés', d.reported_problems], ['Résultats OBD', d.obd_results], ['Anomalies', d.anomalies], ['Solutions recommandées', d.recommended_solutions]].map(([k, v]) => html`<div style="margin-top:12px"><b class="small muted">${k.toUpperCase()}</b><p style="margin:3px 0;white-space:pre-line">${v || '—'}</p></div>`)}
        ${E.advSummary ? E.advSummary(d) : ''}
        ${d.codes.length ? html`<h4 style="margin:16px 0 6px">Codes défaut</h4><div class="card flush"><div class="table-wrap"><table class="t"><tbody>${d.codes.map((c) => html`<tr><td><b class="mono">${c.code}</b></td><td>${c.description || ''}</td><td><span class="badge ${c.severity === 'élevée' ? 'b-danger' : c.severity === 'moyenne' ? 'b-warn' : 'b-muted'}">${c.severity}</span></td></tr>`)}</tbody></table></div></div>` : ''}`);
      const b = [html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>`];
      if (E.can('diagnostics.write')) b.push(html`${d.receipt_paid ? '' : html`<button class="btn ghost" data-a="del" style="color:var(--danger)">${icon('trash', 15)}</button>`}${d.advanced ? html`<button class="btn ghost" data-a="adv">${icon('activity', 15)} Reprendre l’analyse</button>` : html`<button class="btn ghost" data-a="edit">${icon('edit', 15)} Modifier</button>`}`);
      if (d.advanced) b.push(html`<button class="btn" data-a="rep">${icon('activity', 15)} Rapport complet</button>`);
      if (E.can('proformas.write')) b.push(html`<button class="btn" data-a="pro">${icon('file', 15)} Pro forma</button>`);
      if (!d.receipt_paid && d.fee > 0 && E.can('payments.write')) b.push(html`<button class="btn accent" data-a="collect">${icon('wallet', 15)} Encaisser le reçu</button>`);
      b.push(html`<button class="btn primary" data-a="pdf">${icon('print', 15)} Reçu</button>`);
      m.setFooter(b);
    }
    m.el.addEventListener('click', async (e) => {
      const a = e.target.closest('[data-a]'), d = cur; if (!a || !d) return;
      const ch = () => { onChange && onChange(); render(); };
      try {
        if (a.dataset.a === 'pdf') E.openDoc('receipt', d.receipt_id, `Reçu ${d.receipt_number}`);
        if (a.dataset.a === 'edit') E.diagForm(d, ch);
        if (a.dataset.a === 'adv') { m.close(); go('#/diag-pro?edit=' + d.id); }
        if (a.dataset.a === 'rep') E.openDoc('diagreport', d.id, `Rapport de diagnostic ${d.number}`);
        if (a.dataset.a === 'del') { if (await E.confirm({ title: 'Supprimer', message: `Supprimer le diagnostic ${d.number} ?`, danger: true, confirmText: 'Supprimer' })) { await E.api(`/api/diagnostics/${id}`, { method: 'DELETE' }); onChange && onChange(); m.close(); } }
        if (a.dataset.a === 'pro') { const r = await E.api(`/api/diagnostics/${id}/to-proforma`, { method: 'POST' }); E.toast('Pro forma créé'); m.close(); go('#/proformas?open=' + r.id); }
        if (a.dataset.a === 'collect') { const meta = await E.financeMeta(); E.form({ title: 'Encaisser le reçu', sub: `${d.receipt_number} — ${E.money(d.fee)}`, width: 460, submit: 'Encaisser', values: { method: 'Espèces' }, fields: [{ name: 'method', label: 'Mode de paiement', type: 'select', req: true, options: meta.methods }, { name: 'reference', label: 'Référence' }], onSubmit: (x) => E.api(`/api/receipts/${d.receipt_id}/collect`, { method: 'POST', body: x }), after: () => { E.toast('Reçu encaissé — facture générée'); ch(); } }); }
      } catch (er) { E.error(er); }
    });
    render(); return m;
  };
  E.pages.diagnostics = async (el, r) => {
    el.innerHTML = html`${E.head('Reçus de diagnostic', 'Diagnostics OBD, codes défaut et encaissement', E.can('diagnostics.write') ? html`<button class="btn" id="add">${icon('plus', 16)} Diagnostic simple</button><a class="btn primary" href="#/diag-pro">${icon('activity', 16)} Diagnostic avancé</a>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/diagnostics', export: true, searchPlaceholder: 'N°, plaque, client…', emptyIcon: 'search', emptyTitle: 'Aucun diagnostic',
      columns: [{ label: 'Diagnostic', render: (d) => html`<div class="cell-main"><span class="dotico">${icon('search', 16)}</span><div><b>${d.number}</b><small>${E.date(d.diag_date)}</small></div></div>` }, { label: 'Véhicule', render: (d) => html`<b>${d.plate}</b><div class="small muted">${d.client_name}</div>` },
        { label: 'Anomalies', render: (d) => html`<span class="small">${(d.anomalies || '—').slice(0, 70)}</span>` },
        { label: 'Santé', class: 'r', render: (d) => (d.health_score != null ? html`<b class="mono" style="color:${d.health_score >= 85 ? 'var(--ok)' : d.health_score >= 60 ? 'var(--warn)' : 'var(--danger)'}">${d.health_score}/100</b>` : html`<span class="small muted">—</span>`) },
        { label: 'Frais', class: 'r', render: (d) => E.money(d.fee) },
        { label: 'Reçu', render: (d) => html`<span class="badge ${d.receipt_paid ? 'b-ok' : 'b-warn'}">${d.receipt_paid ? 'Encaissé' : 'À encaisser'}</span>` }],
      onRow: (d) => E.diagView(d.id, () => T.reload()), actions: () => E.actBtn('pdf', 'print', 'Reçu'), onAction: (a, d) => E.openDoc('receipt', d.receipt_id, `Reçu ${d.receipt_number}`) });
    const open = async () => { const pre = {}; if (r.query.wo) { try { const l = (await E.api(`/api/lookup/workorders?id=${r.query.wo}`)).items[0]; if (l) Object.assign(pre, { work_order_id: l.id, client_id: l.client_id, vehicle_id: l.vehicle_id, client_id_label: l.sub, vehicle_id_label: l.label }); } catch { /* */ } } E.diagForm({}, (d) => { T.reload(); E.diagView(d.id, () => T.reload()); }, pre); };
    const add = $('#add', el); add && add.addEventListener('click', open); if (r.query.new && add) open();
    if (r.query.open) E.diagView(+r.query.open, () => T.reload());
  };

  /* ========================= Bons de cause ========================= */
  E.causeForm = (v = {}, after, preset = {}) => E.form({ title: v.id ? `Modifier ${v.number}` : 'Nouveau bon de cause', width: 800, after, submit: v.id ? 'Enregistrer' : 'Créer le bon',
    values: { ...preset, ...v, ...(v.id ? { vehicle_id_label: `${v.plate} · ${v.brand} ${v.model || ''}`, mechanic_id_label: v.mechanic_name } : {}) },
    fields: [{ name: 'vehicle_id', label: 'Véhicule', type: 'lookup', lookup: 'vehicles', req: true }, { name: 'mechanic_id', label: 'Mécanicien', type: 'lookup', lookup: 'employees' },
      { name: 'failure_description', label: 'Description de la panne', type: 'textarea', req: true, wide: true, rows: 2 }, { name: 'probable_cause', label: 'Cause probable', type: 'textarea', wide: true, rows: 2 },
      { name: 'technical_diagnosis', label: 'Diagnostic technique', type: 'textarea', wide: true, rows: 2 }, { name: 'confirmed_cause', label: 'Cause confirmée', type: 'textarea', wide: true, rows: 2 },
      { name: 'corrective_work', label: 'Travaux correctifs', type: 'textarea', wide: true, rows: 2 }, { name: 'parts_needed', label: 'Pièces nécessaires', type: 'textarea', wide: true, rows: 2 }],
    onSubmit: (d) => E.api(v.id ? `/api/causes/${v.id}` : '/api/causes', { method: v.id ? 'PUT' : 'POST', body: d }) });
  E.pages.causes = async (el, r) => {
    el.innerHTML = html`${E.head('Bons de cause', 'Analyse de panne, validée par le chef mécanicien', E.can('causes.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouveau bon</button>` : '')}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/causes', export: true, searchPlaceholder: 'N°, plaque, panne…', emptyIcon: 'flag', emptyTitle: 'Aucun bon de cause',
      filters: [{ name: 'status', label: 'Tous les statuts', options: [['ouvert', 'Ouvert'], ['confirme', 'Confirmé'], ['clos', 'Clos']] }],
      columns: [{ label: 'Bon', render: (c) => html`<div class="cell-main"><span class="dotico orange">${icon('flag', 16)}</span><div><b>${c.number}</b><small>${E.date(c.opened_at)}</small></div></div>` }, { label: 'Véhicule', render: (c) => html`<b>${c.plate}</b><div class="small muted">${c.client_name}</div>` },
        { label: 'Panne', render: (c) => html`<span class="small">${(c.failure_description || '').slice(0, 80)}</span>` }, { label: 'Mécanicien', render: (c) => c.mechanic_name || '—' },
        { label: 'Statut', render: (c) => html`${E.badge('cause', c.status)}${c.validated_at ? html` <span class="badge b-ok">${icon('check', 11)} Validé</span>` : ''}` }],
      onRow: (c) => E.causeView(c, () => T.reload()), actions: () => E.actBtn('pdf', 'print', 'Document'), onAction: (a, c) => E.openDoc('cause', c.id, `Bon de cause ${c.number}`) });
    const open = async () => { const pre = {}; if (r.query.wo) { try { const l = (await E.api(`/api/lookup/workorders?id=${r.query.wo}`)).items[0]; if (l) Object.assign(pre, { work_order_id: l.id, vehicle_id: l.vehicle_id, vehicle_id_label: l.label }); } catch { /* */ } } E.causeForm({}, () => T.reload(), pre); };
    const add = $('#add', el); add && add.addEventListener('click', open); if (r.query.new && add) open();
    if (r.query.open) E.diagView(+r.query.open, () => T.reload());
  };
  E.causeView = (c, onChange) => {
    const m = E.modal({ title: `Bon de cause ${c.number}`, width: 780, body: html`<div style="display:flex;gap:8px;margin-bottom:12px">${E.badge('cause', c.status)}${c.validated_at ? html`<span class="badge b-ok">Validé par ${c.validated_by_name} le ${E.dt(c.validated_at)}</span>` : html`<span class="badge b-warn">En attente de validation</span>`}</div>
      ${E.dl([['Véhicule', `${c.plate} · ${c.brand} ${c.model || ''}`], ['Client', c.client_name], ['Mécanicien', c.mechanic_name], ['Ordre de travail', c.work_order_number], ['Diagnostic', c.diagnostic_number]])}
      ${[['Description de la panne', c.failure_description], ['Cause probable', c.probable_cause], ['Diagnostic technique', c.technical_diagnosis], ['Cause confirmée', c.confirmed_cause], ['Travaux correctifs', c.corrective_work], ['Pièces nécessaires', c.parts_needed]].map(([k, v]) => html`<div style="margin-top:12px"><b class="small muted">${k.toUpperCase()}</b><p style="margin:3px 0">${v || '—'}</p></div>`)}`,
      footer: html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>${!c.validated_at && E.can('causes.write') ? html`<button class="btn ghost" data-a="edit">${icon('edit', 15)} Modifier</button>` : ''}${!c.validated_at && E.can('causes.validate') ? html`<button class="btn accent" data-a="val">${icon('shield', 15)} Valider (chef mécanicien)</button>` : ''}${c.validated_at && E.can('causes.validate') ? html`<button class="btn ghost" data-a="reopen">Rouvrir</button>` : ''}<button class="btn primary" data-a="pdf">${icon('print', 15)} Document</button>` });
    m.el.addEventListener('click', async (e) => {
      const a = e.target.closest('[data-a]'); if (!a) return;
      try {
        if (a.dataset.a === 'pdf') E.openDoc('cause', c.id, `Bon de cause ${c.number}`);
        if (a.dataset.a === 'edit') { m.close(); E.causeForm(c, onChange); }
        if (a.dataset.a === 'val') { if (await E.confirm({ title: 'Valider le bon', message: 'Une fois validé, le bon ne peut plus être modifié.', confirmText: 'Valider' })) { await E.api(`/api/causes/${c.id}/validate`, { method: 'POST' }); E.toast('Bon validé'); onChange && onChange(); m.close(); } }
        if (a.dataset.a === 'reopen') { await E.api(`/api/causes/${c.id}/reopen`, { method: 'POST' }); E.toast('Bon rouvert'); onChange && onChange(); m.close(); }
      } catch (er) { E.error(er); }
    });
  };

  /* ========================= Fiches d'entretien ========================= */
  E.maintForm = async (v = {}, after, preset = {}) => {
    const rules = (await E.api('/api/maintenance-rules')).rules; const types = Object.keys(rules);
    const vals = { service_date: E.today(), service_type: 'Vidange', ...preset, ...v };
    if (v.id) { vals.vehicle_id_label = `${v.plate} · ${v.brand} ${v.model || ''}`; vals.mechanic_id_label = v.mechanic_name; }
    const m = E.form({ title: v.id ? `Modifier ${v.number}` : 'Nouvelle fiche d’entretien', sub: 'La prochaine échéance est calculée automatiquement selon le type', width: 820, values: vals, after, submit: v.id ? 'Enregistrer' : 'Enregistrer la fiche',
      fields: [{ name: 'vehicle_id', label: 'Véhicule', type: 'lookup', lookup: 'vehicles', req: true }, { name: 'mechanic_id', label: 'Mécanicien', type: 'lookup', lookup: 'employees' },
        { name: 'service_type', label: 'Type d’entretien', type: 'select', req: true, options: types }, { name: 'service_date', label: 'Date', type: 'date', req: true }, { name: 'mileage', label: 'Kilométrage', type: 'number', min: 0, req: true },
        { name: 'oil_used', label: 'Huile utilisée', placeholder: '5W-30 synthétique' }, { name: 'oil_quantity', label: 'Quantité d’huile (L)', type: 'number', step: '0.1', min: 0 },
        { name: 'next_service_date', label: 'Prochain entretien (date)', type: 'date', hint: 'Calculé automatiquement — modifiable' }, { name: 'next_service_km', label: 'Prochain entretien (km)', type: 'number', min: 0 },
        { name: 'work_done', label: 'Travaux effectués', type: 'textarea', wide: true, rows: 2 }, { name: 'parts_replaced', label: 'Pièces remplacées', type: 'textarea', wide: true, rows: 2 }, { name: 'observations', label: 'Observations', type: 'textarea', wide: true, rows: 2 }],
      onSubmit: (d) => E.api(v.id ? `/api/maintenance/${v.id}` : '/api/maintenance', { method: v.id ? 'PUT' : 'POST', body: d }) });
    const f = (n) => $(`[name="${n}"]`, m.body);
    const calc = E.debounce(async () => { try { const r = await E.api(`/api/maintenance-compute?${E.qs({ type: f('service_type').value, date: f('service_date').value, km: f('mileage').value })}`); f('next_service_date').value = r.next_service_date || ''; if (r.next_service_km) f('next_service_km').value = r.next_service_km; } catch { /* */ } }, 250);
    ['service_type', 'service_date', 'mileage'].forEach((n) => { f(n).addEventListener('input', calc); f(n).addEventListener('change', calc); });
    m.body.addEventListener('pick', async (e) => { const it = e.detail; if (it && it.mileage != null && it.sale_price === undefined && !f('mileage').value) { f('mileage').value = it.mileage; calc(); } });
    if (!v.id) calc();
    return m;
  };
  E.pages.maintenance = async (el, r) => {
    el.innerHTML = html`${E.head('Fiches d’entretien', 'Historique technique et prochaines échéances', html`${E.can('maintenance.read') ? html`<a class="btn" href="#/maintenance-due">${icon('bell', 16)} Entretiens à prévoir</a>` : ''}${E.can('maintenance.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvelle fiche</button>` : ''}`)}<div id="tb"></div>`.s;
    const T = E.table($('#tb', el), { endpoint: '/api/maintenance', export: true, searchPlaceholder: 'N°, plaque, client, type…', emptyIcon: 'clipboard', emptyTitle: 'Aucune fiche d’entretien', sort: 'date', dir: 'desc',
      columns: [{ label: 'Fiche', render: (m) => html`<div class="cell-main"><span class="dotico">${icon('clipboard', 16)}</span><div><b>${m.number}</b><small>${E.date(m.service_date)}</small></div></div>` }, { label: 'Véhicule', sort: 'plate', render: (m) => html`<b>${m.plate}</b><div class="small muted">${m.client_name}</div>` },
        { label: 'Type', render: (m) => m.service_type }, { label: 'Kilométrage', class: 'r', render: (m) => E.km(m.mileage) }, { label: 'Prochain', render: (m) => html`${E.date(m.next_service_date)}<div class="small muted">${m.next_service_km ? E.km(m.next_service_km) : ''}</div>` }],
      onRow: (m) => E.openDoc('maintenance', m.id, `Fiche ${m.number}`),
      actions: () => html`${E.actBtn('tag', 'tag', 'Créer une étiquette')}${E.can('maintenance.write') ? E.actBtn('edit', 'edit', 'Modifier') : ''}${E.can('maintenance.write') ? E.actBtn('del', 'trash', 'Supprimer') : ''}`,
      onAction: (a, m) => { if (a === 'edit') E.maintForm(m, () => T.reload()); if (a === 'del') E.del(`/api/maintenance/${m.id}`, `la fiche ${m.number}`, () => T.reload()); if (a === 'tag') go(`#/labels?new=1&record=${m.id}`); } });
    const open = async () => { const pre = {}; if (r.query.vehicle) { try { const l = (await E.api(`/api/lookup/vehicles?id=${r.query.vehicle}`)).items[0]; if (l) Object.assign(pre, { vehicle_id: l.id, vehicle_id_label: l.label, mileage: l.mileage }); } catch { /* */ } } E.maintForm({}, (rec) => { T.reload(); E.openDoc('maintenance', rec.id, `Fiche ${rec.number}`); }, pre); };
    const add = $('#add', el); add && add.addEventListener('click', open); if (r.query.new && add) open();
    if (r.query.open) E.diagView(+r.query.open, () => T.reload());
  };
  E.pages['maintenance-due'] = async (el) => {
    el.innerHTML = html`${E.head('Entretiens à prévoir', 'Véhicules en retard ou à échéance proche — relance WhatsApp en un clic', html`<a class="btn" href="#/maintenance">${icon('chevL', 16)} Fiches d’entretien</a>`)}<div class="card flush"><div id="body" style="padding:12px">${E.skel(5, 30)}</div></div>`.s;
    const load = async () => {
      let d; try { d = await E.api('/api/maintenance-due'); } catch (e) { $('#body', el).innerHTML = E.empty('warn', 'Erreur', e.message).s; return; }
      $('#body', el).innerHTML = d.items.length ? html`<div class="table-wrap"><table class="t"><thead><tr><th>Véhicule</th><th>Client</th><th>Échéance</th><th>État</th><th>Dernière relance</th><th></th></tr></thead><tbody>${d.items.map((x) => html`<tr><td><a href="#/vehicles/${x.id}"><b>${x.plate}</b></a><div class="small muted">${x.brand} ${x.model || ''}</div></td><td>${x.client_name}<div class="small muted">${x.client_phone || ''}</div></td><td>${E.date(x.next_service_date)}<div class="small muted">${x.next_service_km ? E.km(x.next_service_km) + ' (actuel ' + E.km(x.mileage) + ')' : ''}</div></td><td>${E.badge('due', x.due_status)}</td><td class="small muted">${x.last_sent ? E.ago(x.last_sent) : '—'}</td><td class="r nowrap">${x.wa_url ? html`<a class="btn sm accent" target="_blank" rel="noopener" href="${x.wa_url}" data-sent="${x.id}">${icon('chat', 14)} Relancer</a>` : html`<span class="small muted">Pas de numéro</span>`}</td></tr>`)}</tbody></table></div>`.s : E.empty('check', 'Aucun entretien à prévoir', 'Tous les véhicules sont à jour.').s;
    };
    el.addEventListener('click', async (e) => { const a = e.target.closest('[data-sent]'); if (a && E.can('maintenance.write')) { try { await E.api(`/api/maintenance-due/${a.dataset.sent}/sent`, { method: 'POST' }); setTimeout(load, 600); } catch { /* */ } } });
    load();
  };

  /* ========================= Étiquettes d'entretien ========================= */
  E.labelForm = async (v = {}, after, preset = {}) => {
    const sizes = (await E.api('/api/label-sizes')).items; const vals = { width_mm: 80, height_mm: 50, ...preset, ...v };
    if (v.id) vals.vehicle_id_label = `${v.plate} · ${v.brand} ${v.model || ''}`;
    const sel = sizes.map((s) => [`${s.w}x${s.h}`, s.name]).concat([['custom', 'Personnalisé…']]);
    const m = E.form({ title: v.id ? `Modifier ${v.number}` : 'Nouvelle étiquette d’entretien', width: 860, values: vals, after, submit: 'Enregistrer l’étiquette',
      fields: [{ name: 'vehicle_id', label: 'Véhicule', type: 'lookup', lookup: 'vehicles', req: true, wide: true }, { name: 'size', label: 'Dimensions', type: 'select', req: true, options: sel, default: `${vals.width_mm}x${vals.height_mm}` },
        { name: 'width_mm', label: 'Largeur (mm)', type: 'number', min: 30, step: '1' }, { name: 'height_mm', label: 'Hauteur (mm)', type: 'number', min: 20, step: '1' },
        { name: 'last_service_date', label: 'Dernier entretien', type: 'date' }, { name: 'mileage', label: 'Kilométrage', type: 'number', min: 0 }, { name: 'oil_type', label: 'Type d’huile' },
        { name: 'next_service_date', label: 'Prochaine vidange (date)', type: 'date' }, { name: 'next_service_km', label: 'Prochaine vidange (km)', type: 'number', min: 0 }],
      bodyBottom: html`<div class="label-preview" style="margin-top:14px" id="lp"></div>`,
      onSubmit: (d) => { delete d.size; return E.api(v.id ? `/api/labels/${v.id}` : '/api/labels', { method: v.id ? 'PUT' : 'POST', body: d }); } });
    const f = (n) => $(`[name="${n}"]`, m.body); let plate = v.plate || preset.plate || '', veh = v.id ? `${v.brand} ${v.model || ''}` : (preset.brand ? `${preset.brand} ${preset.model || ''}` : '');
    const prev = () => { const w = +f('width_mm').value || 80, h = +f('height_mm').value || 50, k = Math.min(340 / w, 3.4);
      $('#lp', m.body).innerHTML = html`<div style="width:${w * k}px;height:${h * k}px;background:#fff;color:#0b1b3a;border:2px solid #0b1b3a;border-radius:8px;padding:${h * k * 0.07}px;display:flex;flex-direction:column;justify-content:space-between;font-size:${Math.max(h * k * 0.085, 9)}px;line-height:1.25;box-shadow:0 6px 20px rgba(0,0,0,.15)"><div style="background:#0b1b3a;color:#fff;margin:-${h * k * 0.07}px -${h * k * 0.07}px 0;padding:4px 8px;font-weight:800;letter-spacing:.05em;border-radius:5px 5px 0 0">${E.state.settings.garage_name} — ENTRETIEN</div><div><b>${plate || 'Véhicule'}</b> ${veh}</div><div>Dernier : ${E.date(f('last_service_date').value)} · ${E.km(f('mileage').value || null)}</div><div>Huile : ${f('oil_type').value || '—'}</div><div style="background:#e8782a;color:#fff;font-weight:800;padding:3px 6px;border-radius:4px">PROCHAINE : ${E.date(f('next_service_date').value)} / ${f('next_service_km').value ? E.km(f('next_service_km').value) : '—'}</div></div>`.s; };
    f('size').addEventListener('change', () => { const [w, h] = f('size').value.split('x'); if (w && h && f('size').value !== 'custom') { f('width_mm').value = w; f('height_mm').value = h; } prev(); });
    m.body.addEventListener('input', prev);
    m.body.addEventListener('pick', async (e) => { const it = e.detail; if (!it || it.sale_price !== undefined) return; plate = it.label.split(' · ')[0]; veh = (it.label.split(' · ')[1] || ''); try { const x = await E.api('/api/vehicles/' + it.id); [['last_service_date', x.last_service_date], ['mileage', x.mileage], ['next_service_date', x.next_service_date], ['next_service_km', x.next_service_km]].forEach(([n, val]) => { if (!f(n).value && val != null) f(n).value = val; }); prev(); } catch { /* */ } });
    prev(); return m;
  };
  E.pages.labels = async (el, r) => {
    el.innerHTML = html`${E.head('Étiquettes d’entretien', 'Étiquettes adhésives aux dimensions personnalisées', E.can('labels.write') ? html`<button class="btn primary" id="add">${icon('plus', 16)} Nouvelle étiquette</button>` : '')}<div id="tb"></div>`.s;
    const view = (l) => E.openDoc('label', l.id, `Étiquette ${l.number}`, { onPrinted: () => E.can('labels.write') && E.api(`/api/labels/${l.id}/printed`, { method: 'POST' }).then(() => T.reload()).catch(() => {}) });
    const T = E.table($('#tb', el), { endpoint: '/api/labels', searchPlaceholder: 'N°, plaque, client…', emptyIcon: 'tag', emptyTitle: 'Aucune étiquette',
      columns: [{ label: 'Étiquette', render: (l) => html`<div class="cell-main"><span class="dotico orange">${icon('tag', 16)}</span><div><b>${l.number}</b><small>${l.width_mm} × ${l.height_mm} mm</small></div></div>` }, { label: 'Véhicule', render: (l) => html`<b>${l.plate}</b><div class="small muted">${l.client_name}</div>` },
        { label: 'Prochain entretien', render: (l) => html`${E.date(l.next_service_date)}<div class="small muted">${l.next_service_km ? E.km(l.next_service_km) : ''}</div>` }, { label: 'Impressions', class: 'r', key: 'printed_count' }],
      onRow: view, actions: () => html`${E.actBtn('pdf', 'print', 'Imprimer')}${E.can('labels.write') ? E.actBtn('del', 'trash', 'Supprimer') : ''}`, onAction: (a, l) => (a === 'del' ? E.del(`/api/labels/${l.id}`, `l'étiquette ${l.number}`, () => T.reload()) : view(l)) });
    const open = async () => { const pre = {}; if (r.query.record) { try { const rec = await E.api('/api/maintenance/' + r.query.record); Object.assign(pre, { record_id: rec.id, vehicle_id: rec.vehicle_id, vehicle_id_label: `${rec.plate} · ${rec.brand} ${rec.model || ''}`, last_service_date: rec.service_date, mileage: rec.mileage, oil_type: rec.oil_used, next_service_date: rec.next_service_date, next_service_km: rec.next_service_km, plate: rec.plate, brand: rec.brand, model: rec.model }); } catch { /* */ } } (await E.labelForm({}, (l) => { T.reload(); view(l); }, pre)); };
    const add = $('#add', el); add && add.addEventListener('click', open); if (r.query.new && add) open();
    if (r.query.open) E.diagView(+r.query.open, () => T.reload());
  };
})();
