/* EAGLE SERVICES — composants : tableaux, formulaires, sélecteurs, éditeur de lignes, visionneuse de documents, signature */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;

  E.head = (title, sub, actions = '') => html`<div class="page-head"><div><h1>${title}</h1>${sub ? html`<div class="sub">${sub}</div>` : ''}</div><div class="actions">${actions}</div></div>`;
  E.empty = (ic, title, text = '') => html`<div class="empty">${icon(ic, 44)}<h4>${title}</h4><div>${text}</div></div>`;
  E.skel = (n = 4, h = 18) => html`${Array.from({ length: n }, (_, i) => html`<div class="skeleton" style="height:${h}px;margin:12px 0;width:${100 - (i % 3) * 14}%"></div>`)}`;
  E.avatar = (name, url) => html`<span class="avatar">${url ? html`<img src="${url}" alt="">` : E.initials(name)}</span>`;
  E.qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== '' && v != null)).toString();
  E.stagger = (root) => $$('[data-stagger]', root).forEach((p) => Array.from(p.children).forEach((c, i) => c.style.setProperty('--i', i)));

  /* ======================= Tableau de données ======================= */
  E.table = (host, cfg) => {
    const st = { q: '', page: 1, sort: cfg.sort || '', dir: cfg.dir || 'asc', f: { ...(cfg.params || {}) } };
    let rows = [], total = 0, pages = 1, seq = 0;
    const filters = cfg.filters || [];
    host.innerHTML = html`<div class="toolbar" data-tb>
        ${cfg.search !== false ? html`<div class="search">${icon('search', 16)}<input class="input" data-q placeholder="${cfg.searchPlaceholder || 'Rechercher…'}" aria-label="Rechercher"></div>` : ''}
        ${filters.map((f) => f.type === 'date' ? html`<input class="input" style="width:auto" type="date" data-f="${f.name}" title="${f.label}" aria-label="${f.label}">` : html`<select class="select" style="width:auto;max-width:200px" data-f="${f.name}" aria-label="${f.label}"><option value="">${f.label}</option>${f.options.map(([v, l]) => html`<option value="${v}">${l}</option>`)}</select>`)}
        <span style="flex:1"></span>${cfg.toolbar || ''}
        ${cfg.export ? html`<button class="btn" data-export>${icon('download', 16)}<span>Excel</span></button>` : ''}
      </div><div class="card flush"><div class="table-wrap"><table class="t"><thead><tr>${cfg.columns.map((c, i) => html`<th class="${c.sort ? 'sortable' : ''} ${c.class || ''}" data-sort="${c.sort || ''}" ${c.w ? raw(`style="width:${c.w}"`) : ''}>${c.label}${c.sort ? html`<span class="arr"></span>` : ''}</th>`)}${cfg.actions ? html`<th></th>` : ''}</tr></thead><tbody></tbody></table></div><div class="pager" data-pager hidden></div></div>`.s;
    const tb = $('tbody', host), pager = $('[data-pager]', host);
    const colspan = cfg.columns.length + (cfg.actions ? 1 : 0);
    const query = () => E.qs({ ...st.f, q: st.q, page: st.page, per: cfg.per || 25, sort: st.sort, dir: st.dir });

    async function load() {
      const my = ++seq;
      tb.innerHTML = Array.from({ length: 5 }, () => `<tr><td colspan="${colspan}"><div class="skeleton" style="height:20px"></div></td></tr>`).join('');
      try {
        const r = await E.api(`${cfg.endpoint}?${query()}`);
        if (my !== seq) return;
        rows = r.items; total = r.total ?? r.items.length; pages = r.pages ?? 1;
        cfg.onLoad && cfg.onLoad(r);
        if (!rows.length) { tb.innerHTML = html`<tr><td colspan="${colspan}">${E.empty(cfg.emptyIcon || 'search', cfg.emptyTitle || 'Aucun résultat', cfg.emptyText || (st.q ? 'Essayez un autre terme de recherche.' : 'Rien à afficher pour le moment.'))}</td></tr>`.s; }
        else tb.innerHTML = rows.map((r, i) => `<tr data-i="${i}" style="--i:${Math.min(i, 14)}" class="${cfg.onRow ? 'click' : ''}">${cfg.columns.map((c) => `<td class="${c.class || ''}">${E.toHtml(c.render ? c.render(r) : r[c.key])}</td>`).join('')}${cfg.actions ? `<td class="r nowrap"><div class="row-actions">${E.toHtml(cfg.actions(r))}</div></td>` : ''}</tr>`).join('');
        pager.hidden = total <= (cfg.per || 25);
        pager.innerHTML = html`<span>${total} résultat${total > 1 ? 's' : ''}</span><span style="display:flex;gap:8px;align-items:center"><button class="btn sm icon" data-pg="-1" ${st.page <= 1 ? 'disabled' : ''} aria-label="Précédent">${icon('chevL', 14)}</button>Page ${st.page} / ${pages}<button class="btn sm icon" data-pg="1" ${st.page >= pages ? 'disabled' : ''} aria-label="Suivant">${icon('chevR', 14)}</button></span>`.s;
        $$('th.sortable', host).forEach((th) => { const a = $('.arr', th); a.textContent = th.dataset.sort === st.sort ? (st.dir === 'asc' ? '▲' : '▼') : ''; });
      } catch (e) { if (my === seq) tb.innerHTML = html`<tr><td colspan="${colspan}">${E.empty('warn', 'Chargement impossible', e.message)}</td></tr>`.s; }
    }
    const reset = E.debounce(() => { st.page = 1; load(); }, 280);
    const q = $('[data-q]', host); q && q.addEventListener('input', () => { st.q = q.value.trim(); reset(); });
    $$('[data-f]', host).forEach((el) => el.addEventListener('change', () => { st.f[el.dataset.f] = el.value; st.page = 1; load(); }));
    host.addEventListener('click', (e) => {
      const th = e.target.closest('th.sortable'); if (th) { const k = th.dataset.sort; st.dir = st.sort === k && st.dir === 'asc' ? 'desc' : 'asc'; st.sort = k; load(); return; }
      const pg = e.target.closest('[data-pg]'); if (pg) { st.page = Math.min(Math.max(st.page + +pg.dataset.pg, 1), pages); load(); return; }
      const ex = e.target.closest('[data-export]');
      if (ex) { E.busy(ex, async () => { try { const b = await E.api(`${cfg.endpoint}/export.xlsx?${E.qs({ ...st.f, q: st.q })}`, { blob: true }); E.download(b, `eagle-${cfg.endpoint.split('/').pop()}-${E.today()}.xlsx`); } catch (er) { E.error(er); } }); return; }
      const act = e.target.closest('[data-act]'); const tr = e.target.closest('tbody tr[data-i]');
      if (act && tr) { e.stopPropagation(); cfg.onAction && cfg.onAction(act.dataset.act, rows[+tr.dataset.i], act); return; }
      if (tr && cfg.onRow && !e.target.closest('a,button,input,select')) cfg.onRow(rows[+tr.dataset.i]);
    });
    load();
    return { reload: load, get rows() { return rows; }, setParams(p) { Object.assign(st.f, p); st.page = 1; load(); }, state: st };
  };
  E.actBtn = (act, ic, title, cls = '') => html`<button class="btn ghost sm icon ${cls}" data-act="${act}" title="${title}" aria-label="${title}">${icon(ic, 15)}</button>`;

  /* ======================= Sélecteur à recherche (lookup) ======================= */
  function lookupInit(root) {
    $$('.lookup', root).forEach((lk) => {
      if (lk._ready) return; lk._ready = true;
      const inp = $('.input', lk), hid = $('input[type=hidden]', lk), list = document.createElement('div'); list.className = 'lookup-list'; list.hidden = true; lk.appendChild(list);
      const name = lk.dataset.lookup, dep = lk.dataset.dep; let items = [], on = -1;
      const fetchItems = E.debounce(async () => {
        const form = lk.closest('[data-form]') || root; const p = { q: inp.value.trim() };
        if (dep) { const d = $(`[name="${dep}"]`, form); if (d && d.value) p[dep] = d.value; }
        try { items = (await E.api(`/api/lookup/${name}?${E.qs(p)}`)).items; } catch { items = []; }
        list.innerHTML = items.length ? items.map((it, i) => `<button type="button" data-k="${i}">${esc(it.label)}${it.sub ? `<small>${esc(it.sub)}</small>` : ''}</button>`).join('') : '<div class="hint" style="padding:10px">Aucun résultat</div>';
        list.hidden = false; on = -1;
      }, 180);
      const pick = (it) => { hid.value = it.id; inp.value = it.label; list.hidden = true; lk.classList.add('has'); lk.dispatchEvent(new CustomEvent('pick', { detail: it, bubbles: true })); inp.classList.remove('invalid'); };
      inp.addEventListener('focus', fetchItems);
      inp.addEventListener('input', () => { hid.value = ''; fetchItems(); });
      inp.addEventListener('keydown', (e) => { const bs = $$('button', list); if (e.key === 'ArrowDown') { on = Math.min(on + 1, bs.length - 1); } else if (e.key === 'ArrowUp') { on = Math.max(on - 1, 0); } else if (e.key === 'Enter' && on >= 0) { e.preventDefault(); pick(items[on]); return; } else if (e.key === 'Escape') { list.hidden = true; return; } else return; e.preventDefault(); bs.forEach((b, i) => b.classList.toggle('on', i === on)); });
      list.addEventListener('mousedown', (e) => { const b = e.target.closest('button'); if (b) { e.preventDefault(); pick(items[+b.dataset.k]); } });
      document.addEventListener('click', (e) => { if (!lk.contains(e.target)) list.hidden = true; });
      lk.setValue = (id, label) => { hid.value = id || ''; inp.value = label || ''; };
    });
  }
  E.lookupInit = lookupInit;

  /* ======================= Formulaires ======================= */
  const fieldHtml = (f, v) => {
    const val = v[f.name] ?? f.default ?? '';
    const id = 'f_' + f.name;
    let ctl;
    switch (f.type) {
      case 'textarea': ctl = html`<textarea class="textarea" id="${id}" name="${f.name}" placeholder="${f.placeholder || ''}" ${f.rows ? raw(`rows="${f.rows}"`) : ''}>${val}</textarea>`; break;
      case 'select': ctl = html`<select class="select" id="${id}" name="${f.name}">${f.req ? '' : html`<option value="">${f.empty || '—'}</option>`}${(f.options || []).map((o) => { const [ov, ol] = Array.isArray(o) ? o : [o, o]; return html`<option value="${ov}" ${String(ov) === String(val) ? 'selected' : ''}>${ol}</option>`; })}</select>`; break;
      case 'lookup': ctl = html`<div class="lookup" data-lookup="${f.lookup}" data-dep="${f.dep || ''}"><input type="hidden" name="${f.name}" value="${v[f.name] ?? ''}"><input class="input" id="${id}" autocomplete="off" placeholder="${f.placeholder || 'Rechercher…'}" value="${v[f.name + '_label'] || ''}"></div>`; break;
      case 'checkbox': ctl = html`<label class="check"><input type="checkbox" name="${f.name}" ${val ? 'checked' : ''}> ${f.checkLabel || f.label}</label>`; break;
      case 'photo': ctl = html`<div class="photo-pick" data-photo="${f.name}"><div class="pv">${v[f.name + '_url'] ? html`<img src="${v[f.name + '_url']}" alt="">` : icon('camera', 22)}</div><div><input type="hidden" name="${f.name}" value="${v[f.name] ?? ''}"><label class="btn sm" style="cursor:pointer">${icon('upload', 14)} Choisir une image<input type="file" accept="image/jpeg,image/png,image/webp" hidden></label><div class="hint" style="margin-top:6px">JPG, PNG ou WEBP — 6 Mo max</div></div></div>`; break;
      case 'custom': ctl = f.render(v); break;
      default: ctl = html`<input class="input" id="${id}" name="${f.name}" type="${f.type || 'text'}" value="${val}" placeholder="${f.placeholder || ''}" ${f.step ? raw(`step="${f.step}"`) : ''} ${f.min != null ? raw(`min="${f.min}"`) : ''} ${f.max != null ? raw(`max="${f.max}"`) : ''} ${f.type === 'password' ? raw('autocomplete="new-password"') : ''} ${f.readonly ? 'readonly' : ''}>`;
    }
    return html`<div class="field ${f.wide ? 'span2' : ''}" data-field="${f.name}">${f.type === 'checkbox' ? '' : html`<label for="${id}">${f.label}${f.req ? html`<span class="req">*</span>` : ''}</label>`}${ctl}${f.hint ? html`<div class="hint">${f.hint}</div>` : ''}<div class="err" hidden></div></div>`;
  };
  E.formHtml = (fields, values = {}) => html`<div class="form-grid" data-form>${fields.filter((f) => !f.hidden).map((f) => fieldHtml(f, values))}</div>`;
  E.collect = (root, fields) => {
    const out = {};
    for (const f of fields) {
      if (f.type === 'custom') { out[f.name] = f.collect ? f.collect(root) : undefined; continue; }
      const el = $(`[name="${f.name}"]`, root); if (!el) continue;
      out[f.name] = f.type === 'checkbox' ? el.checked : el.value.trim();
      if (['number'].includes(f.type) && out[f.name] !== '') out[f.name] = Number(out[f.name]);
    }
    return out;
  };
  E.showErrors = (root, fields, err) => {
    $$('.err', root).forEach((e) => { e.hidden = true; }); $$('.invalid', root).forEach((e) => e.classList.remove('invalid'));
    let first;
    Object.entries(err.fields || {}).forEach(([k, m]) => { const w = $(`[data-field="${k}"]`, root); if (!w) return; const e = $('.err', w); e.textContent = m; e.hidden = false; const i = $('.input,.select,.textarea', w); i && i.classList.add('invalid'); first = first || i; });
    first && first.focus();
  };
  function photoInit(root) {
    $$('[data-photo]', root).forEach((p) => {
      const file = $('input[type=file]', p); if (!file || file._r) return; file._r = true;
      file.addEventListener('change', async () => {
        const fd = new FormData(); fd.append('file', file.files[0]);
        try { const r = await E.api('/api/upload', { method: 'POST', form: fd }); $('input[type=hidden]', p).value = r.file; $('.pv', p).innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { E.error(e); }
      });
    });
  }
  E.bindForm = (root) => { lookupInit(root); photoInit(root); };

  /* modale-formulaire générique */
  E.form = ({ title, sub, fields, values = {}, width = 680, submit = 'Enregistrer', onSubmit, after, bodyTop = '', bodyBottom = '', onReady }) => {
    const m = E.modal({ title, sub, width, body: html`${bodyTop}${E.formHtml(fields, values)}${bodyBottom}`, footer: html`<button class="btn" data-close>Annuler</button><button class="btn primary" data-submit>${submit}</button>` });
    E.bindForm(m.body); onReady && onReady(m);
    const go = async () => {
      const data = E.collect(m.body, fields);
      const miss = fields.filter((f) => f.req && !f.hidden && (data[f.name] === '' || data[f.name] == null || data[f.name] === false));
      if (miss.length) { E.showErrors(m.body, fields, { fields: Object.fromEntries(miss.map((f) => [f.name, 'Champ obligatoire'])) }); return; }
      const btn = $('[data-submit]', m.el); btn.disabled = true; const old = btn.innerHTML; btn.innerHTML = '<span class="spin"></span>';
      try { const r = await onSubmit(data, m); m.close(true); after && after(r); } catch (e) { btn.disabled = false; btn.innerHTML = old; if (e.fields && Object.keys(e.fields).length) E.showErrors(m.body, fields, e); else E.error(e); }
    };
    $('[data-submit]', m.el).addEventListener('click', go);
    m.body.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT' && e.target.type !== 'file' && !e.target.closest('.lookup')) { e.preventDefault(); go(); } });
    return m;
  };

  /* ======================= Éditeur de lignes (facture / pro forma / achat) ======================= */
  const KINDS = [['service', 'Service'], ['piece', 'Pièce'], ['main_oeuvre', "Main-d'œuvre"]];
  E.itemsEditor = (host, { items = [], tva = 0, dtype = 'percent', dvalue = 0, costMode = false, kinds = true, simple = false } = {}) => {
    const flat = costMode || simple;
    let rows = items.length ? items.map((i) => ({ ...i })) : [{ kind: 'service', description: '', qty: 1, unit_price: 0 }];
    const priceKey = costMode ? 'unit_cost' : 'unit_price';
    const draw = () => {
      host.innerHTML = html`<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin-bottom:8px">
        <div class="field" style="flex:1;min-width:230px"><label>Ajouter depuis le stock</label><div class="lookup" data-lookup="stock"><input type="hidden" data-stockpick><input class="input" placeholder="Rechercher une pièce, une huile…" autocomplete="off"></div></div>
        <button type="button" class="btn" data-add>${icon('plus', 15)} Ligne libre</button></div>
        <div class="table-wrap"><table class="items"><thead><tr>${kinds ? html`<th style="width:130px">Type</th>` : ''}<th>Désignation</th><th style="width:78px">Qté</th><th style="width:118px">${costMode ? 'Coût unit.' : 'Prix unit.'}</th><th style="width:110px" class="r">Total</th><th style="width:34px"></th></tr></thead><tbody>
        ${rows.map((r, i) => html`<tr data-r="${i}">${kinds ? html`<td><select class="select" data-k="kind">${KINDS.map(([v, l]) => html`<option value="${v}" ${r.kind === v ? 'selected' : ''}>${l}</option>`)}</select></td>` : ''}<td><input class="input" data-k="description" value="${r.description}" placeholder="Désignation"></td><td><input class="input" type="number" min="0" step="any" data-k="qty" value="${r.qty}"></td><td><input class="input" type="number" min="0" step="any" data-k="${priceKey}" value="${r[priceKey] ?? r.unit_price ?? 0}"></td><td class="r mono strong" style="padding-top:9px" data-t>${E.money((r.qty || 0) * (r[priceKey] ?? r.unit_price ?? 0))}</td><td><button type="button" class="btn ghost sm icon" data-del title="Supprimer">${icon('trash', 14)}</button></td></tr>`)}</tbody></table></div>
        ${flat ? '' : html`<div style="display:flex;gap:12px;flex-wrap:wrap;margin:10px 0"><div class="field" style="width:160px"><label>Remise</label><div style="display:flex;gap:6px"><input class="input" type="number" min="0" step="any" data-d="v" value="${dvalue}"><select class="select" data-d="t" style="width:74px"><option value="percent" ${dtype === 'percent' ? 'selected' : ''}>%</option><option value="amount" ${dtype === 'amount' ? 'selected' : ''}>${E.sym()}</option></select></div></div><div class="field" style="width:110px"><label>TVA (%)</label><input class="input" type="number" min="0" step="any" data-d="tva" value="${tva}"></div></div>`}
        <div class="tot-box" data-tot></div>`.s;
      E.bindForm(host); totals();
    };
    const calc = () => {
      const sub = rows.reduce((a, r) => a + Math.round((r.qty || 0) * (r[priceKey] ?? r.unit_price ?? 0) * 100) / 100, 0);
      const dt = $('[data-d=t]', host)?.value || dtype, dv = +($('[data-d=v]', host)?.value || 0), tv = +($('[data-d=tva]', host)?.value || 0);
      let disc = dt === 'percent' ? sub * dv / 100 : dv; disc = Math.min(disc, sub); const net = sub - disc, tax = net * tv / 100;
      return { sub, disc, tax, total: net + tax, dt, dv, tv };
    };
    const totals = () => {
      const c = calc(), t = $('[data-tot]', host); if (!t) return;
      t.innerHTML = flat ? html`<div class="big"><span>TOTAL</span><b>${E.money(c.sub)}</b></div>`.s : html`<div><span class="muted">Sous-total</span><span class="mono">${E.money(c.sub)}</span></div>${c.disc ? html`<div><span class="muted">Remise${c.dt === 'percent' ? ` (${c.dv} %)` : ''}</span><span class="mono">− ${E.money(c.disc)}</span></div>` : ''}${c.tv ? html`<div><span class="muted">TVA (${c.tv} %)</span><span class="mono">${E.money(c.tax)}</span></div>` : ''}<div class="big"><span>TOTAL</span><b>${E.money(c.total)}</b></div>`.s;
      return c;
    };
    host.addEventListener('input', (e) => {
      const k = e.target.dataset.k, tr = e.target.closest('tr[data-r]');
      if (k && tr) { const r = rows[+tr.dataset.r]; r[k] = ['qty', 'unit_price', 'unit_cost'].includes(k) ? parseFloat(e.target.value) || 0 : e.target.value; $('[data-t]', tr).textContent = E.money((r.qty || 0) * (r[priceKey] ?? r.unit_price ?? 0)); }
      if (e.target.dataset.d || k) totals();
    });
    host.addEventListener('change', (e) => { if (e.target.dataset.k === 'kind') rows[+e.target.closest('tr').dataset.r].kind = e.target.value; });
    host.addEventListener('click', (e) => {
      if (e.target.closest('[data-add]')) { rows.push({ kind: 'service', description: '', qty: 1, unit_price: 0 }); const keep = [$('[data-d=v]', host)?.value, $('[data-d=t]', host)?.value, $('[data-d=tva]', host)?.value]; dvalue = keep[0] ?? dvalue; dtype = keep[1] || dtype; tva = keep[2] ?? tva; draw(); const ins = $$('tbody tr:last-child input', host)[0]; ins && ins.focus(); }
      const del = e.target.closest('[data-del]'); if (del) { rows.splice(+del.closest('tr').dataset.r, 1); if (!rows.length) rows.push({ kind: 'service', description: '', qty: 1, unit_price: 0 }); const keep = [$('[data-d=v]', host)?.value, $('[data-d=t]', host)?.value, $('[data-d=tva]', host)?.value]; dvalue = keep[0] ?? dvalue; dtype = keep[1] || dtype; tva = keep[2] ?? tva; draw(); }
    });
    host.addEventListener('pick', (e) => {
      const it = e.detail; if (!it || it.sale_price === undefined) return;
      const row = costMode ? { stock_item_id: it.id, description: it.label, qty: 1, unit_cost: it.cost_price } : { kind: 'piece', stock_item_id: it.id, description: it.label, qty: 1, unit_price: it.sale_price };
      if (rows.length === 1 && !rows[0].description && !rows[0].unit_price) rows = [row]; else rows.push(row);
      const keep = [$('[data-d=v]', host)?.value, $('[data-d=t]', host)?.value, $('[data-d=tva]', host)?.value]; dvalue = keep[0] ?? dvalue; dtype = keep[1] || dtype; tva = keep[2] ?? tva; draw();
    });
    draw();
    return { get: () => { const c = calc(); return { items: rows.filter((r) => (r.description || '').trim()).map((r) => ({ kind: r.kind || 'service', description: r.description, stock_item_id: r.stock_item_id || null, qty: r.qty, [priceKey]: r[priceKey] ?? r.unit_price })), discount_type: c.dt, discount_value: c.dv, tva_rate: c.tv }; }, calc };
  };

  /* ======================= Visionneuse de documents PDF ======================= */
  E.openDoc = async (type, id, title, { shareable = true, onPrinted } = {}) => {
    const m = E.modal({ title, sub: 'Aperçu du document', width: 980, cls: 'doc', body: html`<div class="doc-loading"><div class="page"></div><div class="ring"></div><div><b>Génération du PDF…</b><div class="small">Mise en page, QR code et signatures</div></div></div>`,
      footer: html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>${shareable ? html`<button class="btn" data-share>${icon('share', 16)} Partager</button>` : ''}<button class="btn" data-open>${icon('eye', 16)} Ouvrir</button><button class="btn" data-dl>${icon('download', 16)} Télécharger</button><button class="btn primary" data-print>${icon('print', 16)} Imprimer</button>` });
    let url;
    m.el.addEventListener('click', async (e) => {
      if (e.target.closest('[data-dl]') && url) { const a = document.createElement('a'); a.href = url; a.download = `${title.replace(/[^\w-]+/g, '_')}.pdf`; a.click(); }
      if (e.target.closest('[data-print]') && url) { const f = $('iframe', m.body); try { f.contentWindow.focus(); f.contentWindow.print(); } catch { window.open(url, '_blank'); } onPrinted && onPrinted(); }
      if (e.target.closest('[data-open]') && url) window.open(url, '_blank', 'noopener');
      if (e.target.closest('[data-share]')) E.shareDoc(type, id, title);
    });
    try {
      const blob = await E.api(`/api/documents/${type}/${id}/pdf`, { blob: true }); url = URL.createObjectURL(blob);
      await E.sleep(E.reduced ? 0 : 350);
      m.body.innerHTML = `<div class="doc-stage"><div class="doc-flip"><iframe class="doc-frame" title="${esc(title)}" src="${url}"></iframe></div></div>`;
      const old = m.close; m.close = (v) => { URL.revokeObjectURL(url); old(v); };
    } catch (e) { m.body.innerHTML = html`${E.empty('warn', 'Impossible de générer le document', e.message)}`.s; }
    return m;
  };
  E.shareDoc = async (type, id, title) => {
    try {
      const s = await E.api(`/api/documents/${type}/${id}/share`, { method: 'POST' });
      const m = E.modal({ title: 'Partager le document', sub: title, width: 520, body: html`<p class="muted" style="margin-top:0">Lien sécurisé, valable ${s.expires_days} jours. Le destinataire n'a pas besoin de compte.</p>
        <div class="field"><label>Lien</label><div style="display:flex;gap:8px"><input class="input" readonly value="${s.url}" id="shl"><button class="btn" data-cp>${icon('copy', 16)}</button></div></div>
        <div style="display:flex;gap:10px;margin-top:16px;flex-wrap:wrap"><a class="btn accent" target="_blank" rel="noopener" href="${s.whatsapp}">${icon('chat', 16)} WhatsApp</a><a class="btn primary" href="${s.mailto}">${icon('mail', 16)} E-mail</a></div>
        <p class="hint" style="margin-bottom:0">Le lien n'est accessible depuis Internet que si le serveur est publié (renseignez l'adresse publique dans Paramètres).</p>` });
      $('[data-cp]', m.el).addEventListener('click', () => E.copy(s.url));
    } catch (e) { E.error(e); }
  };

  /* ======================= Signature manuscrite ======================= */
  E.signature = ({ docType, docId, role = 'client', signerName = '' }) => new Promise((res) => {
    const m = E.modal({ title: role === 'client' ? 'Signature du client' : 'Signature du responsable', sub: 'Signez dans le cadre avec le doigt ou la souris', width: 560,
      body: html`<canvas class="sig-pad" width="1000" height="360"></canvas><div class="field" style="margin-top:12px"><label>Nom du signataire</label><input class="input" id="sgn" value="${signerName}"></div>`,
      footer: html`<button class="btn" data-clear>Effacer</button><span style="flex:1"></span><button class="btn" data-close>Annuler</button><button class="btn primary" data-ok>Enregistrer la signature</button>`, onClose: (v) => res(v === true) });
    const cv = $('canvas', m.el), ctx = cv.getContext('2d'); ctx.lineWidth = 5; ctx.lineCap = ctx.lineJoin = 'round'; ctx.strokeStyle = '#0b1b3a'; let draw = false, dirty = false;
    const pos = (e) => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * (cv.width / r.width), (e.clientY - r.top) * (cv.height / r.height)]; };
    cv.addEventListener('pointerdown', (e) => { draw = true; dirty = true; cv.setPointerCapture(e.pointerId); const [x, y] = pos(e); ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + .1, y + .1); ctx.stroke(); });
    cv.addEventListener('pointermove', (e) => { if (!draw) return; const [x, y] = pos(e); ctx.lineTo(x, y); ctx.stroke(); });
    ['pointerup', 'pointercancel'].forEach((ev) => cv.addEventListener(ev, () => { draw = false; }));
    $('[data-clear]', m.el).addEventListener('click', () => { ctx.clearRect(0, 0, cv.width, cv.height); dirty = false; });
    $('[data-ok]', m.el).addEventListener('click', async (e) => {
      if (!dirty) return E.toast('Veuillez signer dans le cadre', { type: 'warn' });
      await E.busy(e.currentTarget, async () => { try { await E.api('/api/signatures', { method: 'POST', body: { doc_type: docType, doc_id: docId, role, signer_name: $('#sgn', m.el).value, data_url: cv.toDataURL('image/png') } }); E.toast('Signature enregistrée'); m.close(true); } catch (er) { E.error(er); } });
    });
  });

  /* ======================= Onglets ======================= */
  E.tabs = (host, tabs, { active, key } = {}) => {
    const cur = { id: active || (key && sessionStorage.getItem('tab_' + key)) || tabs[0].id };
    if (!tabs.find((t) => t.id === cur.id)) cur.id = tabs[0].id;
    host.innerHTML = html`<div class="tabs" role="tablist">${tabs.map((t) => html`<button class="tab" role="tab" data-tab="${t.id}">${t.label}</button>`)}</div><div data-panel></div>`.s;
    const panel = $('[data-panel]', host);
    const show = async (id) => {
      cur.id = id; key && sessionStorage.setItem('tab_' + key, id);
      $$('.tab', host).forEach((b) => b.classList.toggle('active', b.dataset.tab === id)); panel.innerHTML = ''; panel.classList.remove('enter'); void panel.offsetWidth;
      const t = tabs.find((x) => x.id === id); panel.style.animation = E.reduced ? '' : 'viewIn .35s var(--ease) both'; await t.render(panel);
    };
    host.addEventListener('click', (e) => { const b = e.target.closest('.tab'); if (b && b.dataset.tab !== cur.id) show(b.dataset.tab); });
    show(cur.id); return { show };
  };

  /* ======================= Utilitaires de pages ======================= */
  E.kpi = (label, value, ic, { tint = '', sub = '', money = false, count = true, raw: isRaw } = {}) => html`<div class="card kpi ${tint}"><div class="ico">${icon(ic, 20)}</div><div class="lab">${label}</div><div class="val" ${count && !isRaw ? raw(`data-count="${Number(value) || 0}" ${money ? 'data-money="' + (money === 2 ? 2 : 0) + '"' : ''}`) : ''}>${count && !isRaw ? '0' : value}</div>${sub ? html`<div class="sub">${sub}</div>` : ''}</div>`;
  E.dl = (pairs) => html`<dl class="kv">${pairs.filter((p) => p).map(([k, v]) => html`<div><dt>${k}</dt><dd>${v == null || v === '' ? '—' : v}</dd></div>`)}</dl>`;
  E.phoneLink = (p) => (p ? html`<a href="tel:${p}">${p}</a>` : '—');
  E.waLink = (phone, text = '') => { const d = String(phone || '').replace(/\D/g, ''); return d ? `https://wa.me/${d}?text=${encodeURIComponent(text)}` : null; };
})();
