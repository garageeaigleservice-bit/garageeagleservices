/* EAGLE SERVICES — atelier technique : diagnostic avancé, bibliothèque des codes défaut, pièces exactes par VIN */
(function () {
  'use strict';
  const { html, raw, esc, $, $$, icon } = E;
  const go = (h) => { location.hash = h; };

  Object.assign(E.icons, {
    activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 8v8M10 8v8M13.5 8v8M17 8v8"/>',
    gauge: '<path d="M12 14l4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
    cpu: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    ext: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14 21 3"/>',
    layers: '<path d="m12 2 10 5-10 5L2 7l10-5z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',
  });

  const LEVEL = { exacte: ['b-ok', 'Exacte'], compatible: ['b-info', 'Compatible'], probable: ['b-warn', 'Probable'], universelle: ['b-muted', 'Universelle'] };
  const lvl = (l) => html`<span class="badge ${(LEVEL[l] || LEVEL.probable)[0]}">${(LEVEL[l] || [0, l])[1]}</span>`;
  const sevBadge = (s) => html`<span class="badge ${s === 'élevée' ? 'b-danger' : s === 'moyenne' ? 'b-warn' : 'b-muted'}">${s}</span>`;
  const hColor = (v) => (v >= 85 ? 'var(--ok)' : v >= 60 ? 'var(--warn)' : 'var(--danger)');
  const URG = { immobiliser: 'b-danger', rapide: 'b-warn', surveiller: 'b-orange', ok: 'b-ok', vide: 'b-muted' };
  const ring = (v, size = 132) => {
    const r = size / 2 - 10, c = 2 * Math.PI * r, val = v == null ? 0 : v;
    return html`<svg class="hring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Santé ${v == null ? 'non évaluée' : v + ' sur 100'}">
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--border)" stroke-width="10"/>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${v == null ? 'var(--border)' : hColor(val)}" stroke-width="10" stroke-linecap="round"
        stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - val / 100)}" transform="rotate(-90 ${size / 2} ${size / 2})" style="transition:stroke-dashoffset .8s var(--ease),stroke .4s"/>
      <text x="50%" y="48%" text-anchor="middle" dominant-baseline="middle" class="hring-v">${v == null ? '—' : v}</text>
      <text x="50%" y="66%" text-anchor="middle" class="hring-l">/ 100</text></svg>`;
  };
  let CAT = null;
  const catalog = async () => (CAT = CAT || await E.api('/api/diag/catalog'));
  const dtcCache = {};
  const dtcInfo = async (code) => { if (!dtcCache[code]) { try { dtcCache[code] = await E.api('/api/dtc/' + encodeURIComponent(code)); } catch { dtcCache[code] = null; } } return dtcCache[code]; };

  /* statut d'une mesure (mêmes repères que le serveur) */
  const band = (v, ok, warn) => { const inside = (b) => b && (b[0] == null || v >= b[0]) && (b[1] == null || v <= b[1]); return inside(ok) ? 'ok' : warn && inside(warn) ? 'warn' : 'fail'; };
  const measureStatus = (m, raw) => {
    if (raw == null || String(raw).trim() === '') return null;
    if (m.kind === 'list') {
      const vals = String(raw).split(/[;\s/]+/).filter(Boolean).map((x) => Number(x.replace(',', '.'))); if (vals.length < 2 || vals.some(isNaN)) return null;
      const hi = Math.max(...vals), lo = Math.min(...vals), sp = hi ? ((hi - lo) / hi) * 100 : 0; return { st: sp <= 10 ? 'ok' : sp <= 15 ? 'warn' : 'fail', txt: `écart ${sp.toFixed(0)} %` };
    }
    const v = Number(String(raw).replace(',', '.')); if (isNaN(v)) return null; return { st: band(v, m.ok, m.warn) };
  };
  const refText = (m) => { if (m.kind === 'list') return 'écart ≤ 10 % entre cylindres'; const [lo, hi] = m.ok; return (lo != null && hi != null ? `${lo} – ${hi}` : lo != null ? `≥ ${lo}` : `≤ ${hi}`) + ' ' + m.unit; };
  const ST_LABEL = { ok: ['b-ok', 'Conforme'], warn: ['b-warn', 'À surveiller'], fail: ['b-danger', 'Hors limite'] };

  /* ===================================================================== */
  /*  Diagnostic avancé : assistant + analyse en direct                     */
  /* ===================================================================== */
  E.pages['diag-pro'] = async (el, r) => {
    if (!E.can('diagnostics.write')) { el.innerHTML = E.empty('lock', 'Accès refusé', 'Vous n’avez pas l’autorisation de réaliser des diagnostics.').s; return; }
    el.innerHTML = E.skel(6, 36).s;
    const cat = await catalog();
    const S = { symptoms: new Set(), codes: [], measures: {}, checks: {}, parts: new Map(), vehicle: null, analysis: null, editId: null, base: {} };
    if (r.query.edit) {
      try {
        const d = await E.api('/api/diagnostics/' + r.query.edit);
        S.editId = d.id; S.base = d;
        const inp = (d.advanced && d.advanced.inputs) || {};
        (inp.symptoms || []).forEach((s) => S.symptoms.add(s)); S.codes = (inp.codes || []).slice(); S.measures = { ...(inp.measures || {}) }; S.checks = JSON.parse(JSON.stringify(inp.checks || {}));
        ((d.advanced && d.advanced.parts) || []).forEach((p) => S.parts.set(String(p.part_id || p.description), p));
        S.vehicle = { id: d.vehicle_id, label: `${d.plate} · ${d.brand} ${d.model || ''}`, sub: d.client_name, client_id: d.client_id };
      } catch (e) { E.error(e); }
    }
    const steps = [['veh', 'Véhicule', 'car'], ['sym', 'Symptômes', 'chat'], ['dtc', 'Codes défaut', 'cpu'], ['mes', 'Mesures', 'gauge'], ['chk', 'Contrôles', 'clipboard'], ['fin', 'Finaliser', 'check']];
    el.innerHTML = html`${E.head(S.editId ? `Diagnostic avancé — ${S.base.number}` : 'Diagnostic avancé', 'Symptômes, codes défaut, mesures et contrôles croisés pour classer les causes probables',
      html`<a class="btn" href="#/dtc">${icon('cpu', 16)} Codes défaut</a>${E.can('parts.read') ? html`<a class="btn" href="#/parts">${icon('scan', 16)} Pièces & VIN</a>` : ''}`)}
      <div class="dx">
        <div class="dx-main">
          <div class="wiz" role="tablist">${steps.map(([id, l, ic], i) => html`<button class="wiz-s" role="tab" data-step="${id}"><span class="n">${i + 1}</span>${icon(ic, 15)}<span class="l">${l}</span><span class="c" data-count="${id}"></span></button>`)}</div>
          <div class="card" data-panel="veh"><div class="card-h"><h3>Véhicule diagnostiqué</h3></div>
            <div class="form-grid" data-form id="vf">
              <div class="field"><label>Client <span class="req">*</span></label><div class="lookup" data-lookup="clients"><input type="hidden" name="client_id" value="${S.vehicle ? S.vehicle.client_id : ''}"><input class="input" autocomplete="off" placeholder="Rechercher un client…" value="${S.vehicle ? S.vehicle.sub : ''}"></div></div>
              <div class="field"><label>Véhicule <span class="req">*</span></label><div class="lookup" data-lookup="vehicles" data-dep="client_id"><input type="hidden" name="vehicle_id" value="${S.vehicle ? S.vehicle.id : ''}"><input class="input" autocomplete="off" placeholder="Plaque, marque, VIN…" value="${S.vehicle ? S.vehicle.label : ''}"></div></div>
            </div>
            <div id="vcard" style="margin-top:14px"></div>
          </div>
          <div class="card" data-panel="sym" hidden><div class="card-h"><h3>Symptômes constatés</h3><span class="small muted">Touchez pour sélectionner</span></div>
            ${Object.entries(cat.systems).map(([sid, sl]) => { const items = Object.entries(cat.symptoms).filter(([, s]) => s.system === sid); return items.length ? html`<div class="sym-g"><div class="sb-label" style="padding:0;margin:12px 0 8px">${sl}</div><div class="chips">${items.map(([id, s]) => html`<button type="button" class="chip-t ${s.critical ? 'crit' : ''}" data-sym="${id}">${icon('check', 13)}${s.label}</button>`)}</div></div>` : ''; })}
          </div>
          <div class="card" data-panel="dtc" hidden><div class="card-h"><h3>Codes défaut (scanner OBD)</h3><span class="small muted">Collez plusieurs codes d’un coup : « P0299 P0101 »</span></div>
            <div style="position:relative"><div style="display:flex;gap:8px"><input class="input mono" id="dtcIn" placeholder="P0300, U0100, C0035…" autocomplete="off" style="text-transform:uppercase;letter-spacing:.06em"><button class="btn primary" id="dtcAdd">${icon('plus', 15)} Ajouter</button></div><div class="lookup-list" id="dtcSug" hidden></div></div>
            <div id="dtcList" style="margin-top:14px"></div>
          </div>
          <div class="card" data-panel="mes" hidden><div class="card-h"><h3>Mesures</h3><span class="small muted">Repères d’atelier indicatifs — les valeurs constructeur priment</span></div>
            ${Object.entries(cat.systems).map(([sid, sl]) => { const ms = Object.entries(cat.measures).filter(([, m]) => m.system === sid); return ms.length ? html`<div class="sb-label" style="padding:0;margin:14px 0 6px">${sl}</div>${ms.map(([k, m]) => html`<div class="meas" data-m="${k}"><div><b>${m.label}</b><div class="small muted">Repère : ${refText(m)}</div></div><div class="meas-in"><input class="input mono" data-mi="${k}" inputmode="decimal" placeholder="${m.kind === 'list' ? '28 ; 27 ; 28 ; 26' : '—'}" value="${S.measures[k] || ''}"><span class="u">${m.unit}</span></div><span data-ms="${k}"></span></div>`)}` : ''; })}
          </div>
          <div class="card" data-panel="chk" hidden><div class="card-h"><h3>Points de contrôle</h3><span class="small muted">OK · À surveiller · Défaillant (toucher à nouveau pour effacer)</span></div>
            <div class="grid g2">${Object.entries(cat.checks).map(([sid, items]) => html`<div class="chk-g"><div class="sb-label" style="padding:0;margin:4px 0 8px">${cat.systems[sid]}</div>${items.map((c) => html`<div class="chk"><span>${c.label}</span><span class="seg3" data-cs="${sid}" data-ci="${c.id}"><button type="button" data-v="ok" title="Conforme">OK</button><button type="button" data-v="warn" title="À surveiller">!</button><button type="button" data-v="fail" title="Défaillant">✕</button></span></div>`)}</div>`)}</div>
          </div>
          <div class="card" data-panel="fin" hidden><div class="card-h"><h3>Finaliser le diagnostic</h3></div>
            <div class="form-grid" data-form id="ff">
              <div class="field"><label>Date</label><input class="input" type="date" name="diag_date" value="${(S.base.diag_date || E.today())}"></div>
              <div class="field"><label>Kilométrage</label><input class="input" type="number" min="0" name="mileage" value="${S.base.mileage || ''}"></div>
              <div class="field"><label>Technicien</label><div class="lookup" data-lookup="employees"><input type="hidden" name="technician_id" value="${S.base.technician_id || ''}"><input class="input" autocomplete="off" placeholder="Rechercher…" value="${S.base.technician_name || ''}"></div></div>
              <div class="field"><label>Frais de diagnostic</label><input class="input" type="number" step="0.01" min="0" name="fee" value="${S.base.fee != null ? S.base.fee : 0}"></div>
              <div class="field span2"><label>Remarques du client (facultatif)</label><textarea class="textarea" name="reported_problems" rows="2" placeholder="Laissé vide : rempli automatiquement avec les symptômes">${S.editId ? '' : ''}</textarea></div>
            </div>
            <div class="alert" style="margin-top:12px">${icon('info', 16)}<div>Les constats, résultats OBD et recommandations du reçu sont rédigés automatiquement à partir de l’analyse. Un reçu de diagnostic est généré, et le rapport PDF complet est disponible ensuite.</div></div>
            <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px;flex-wrap:wrap"><button class="btn" data-prev>${icon('chevL', 15)} Retour</button><button class="btn primary" id="save">${icon('check', 16)} ${S.editId ? 'Mettre à jour le diagnostic' : 'Enregistrer le diagnostic'}</button></div>
          </div>
          <div class="wiz-nav"><button class="btn" data-prev>${icon('chevL', 15)} Précédent</button><span style="flex:1"></span><button class="btn primary" data-next>Suivant ${icon('chevR', 15)}</button></div>
        </div>
        <aside class="dx-side"><div class="card" id="ana"></div></aside>
      </div>`.s;

    const vf = $('#vf', el), ff = $('#ff', el);
    E.bindForm(vf); E.bindForm(ff); E.linkVehicleClient(vf);
    let cur = 'veh';
    const show = (id) => {
      cur = id; $$('[data-panel]', el).forEach((p) => { p.hidden = p.dataset.panel !== id; });
      $$('.wiz-s', el).forEach((b) => b.classList.toggle('on', b.dataset.step === id));
      const i = steps.findIndex((s) => s[0] === id); $('.wiz-nav', el).hidden = id === 'fin';
      $$('[data-prev]', el).forEach((b) => { b.disabled = i === 0; }); const nx = $('[data-next]', el); nx.textContent = ''; nx.insertAdjacentHTML('beforeend', `${i === steps.length - 2 ? 'Finaliser' : 'Suivant'} ${E.icon('chevR', 15).s}`);
      if (innerWidth < 1100) el.querySelector('.wiz').scrollIntoView({ behavior: E.reduced ? 'auto' : 'smooth', block: 'start' });
    };
    const stepBy = (d) => { const i = steps.findIndex((s) => s[0] === cur); const n = steps[Math.min(Math.max(i + d, 0), steps.length - 1)][0]; if (n !== 'veh' && !S.vehicle) { E.toast('Choisissez d’abord le véhicule', { type: 'error' }); return; } show(n); };
    el.addEventListener('click', (e) => {
      const s = e.target.closest('.wiz-s'); if (s) { if (s.dataset.step !== 'veh' && !S.vehicle) { E.toast('Choisissez d’abord le véhicule', { type: 'error' }); return; } show(s.dataset.step); return; }
      if (e.target.closest('[data-next]')) stepBy(1); if (e.target.closest('[data-prev]')) stepBy(-1);
    });

    /* --- véhicule --- */
    const drawVehicle = async () => {
      const box = $('#vcard', el);
      if (!S.vehicle) { box.innerHTML = html`<div class="empty" style="padding:18px">${icon('car', 36)}<div>Sélectionnez le client puis le véhicule. Le VIN, le code modèle et l’historique de ses diagnostics seront pris en compte.</div></div>`.s; return; }
      let v; try { v = await E.api('/api/vehicles/' + S.vehicle.id); } catch { return; }
      S.vinfo = v; if (!$('[name=mileage]', ff).value && v.mileage) $('[name=mileage]', ff).value = v.mileage;
      box.innerHTML = html`<div class="veh-card"><div class="dotico orange" style="width:46px;height:46px">${icon('car', 22)}</div><div class="grow"><b style="font-size:16px">${v.plate}</b> · ${v.brand} ${v.model || ''} ${v.year || ''}
        <div class="small muted">${v.vin ? html`VIN / châssis <span class="mono">${v.vin}</span>` : 'VIN non renseigné'}${v.model_code ? html` · code <b>${v.model_code}</b>` : ''}${v.engine_code ? html` · moteur <b>${v.engine_code}</b>` : ''} · ${E.km(v.mileage)}</div></div>
        ${E.can('parts.read') ? html`<a class="btn sm" href="#/parts?vehicle=${v.id}">${icon('scan', 14)} Pièces compatibles</a>` : ''}</div>
        ${!v.model_code && !v.engine_code && E.can('parts.read') ? html`<div class="small muted" style="margin-top:8px">${icon('info', 13)} Renseignez le code modèle et le code moteur (fiche véhicule ou « Pièces & VIN ») pour obtenir des pièces exactes.</div>` : ''}`.s;
    };
    vf.addEventListener('pick', (e) => { const it = e.detail; if (it && it.client_id !== undefined && it.mileage !== undefined) { S.vehicle = { id: it.id, label: it.label, sub: it.sub, client_id: it.client_id }; drawVehicle(); analyze(); setTimeout(() => show('sym'), 250); } });

    /* --- symptômes --- */
    const paintSym = () => { $$('[data-sym]', el).forEach((b) => b.classList.toggle('on', S.symptoms.has(b.dataset.sym))); };
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-sym]'); if (!b) return; const id = b.dataset.sym; S.symptoms.has(id) ? S.symptoms.delete(id) : S.symptoms.add(id); paintSym(); counts(); analyze(); });

    /* --- codes --- */
    const dtcIn = $('#dtcIn', el), sug = $('#dtcSug', el);
    const drawCodes = async () => {
      const host = $('#dtcList', el);
      if (!S.codes.length) { host.innerHTML = html`<div class="small muted">Aucun code saisi. Lisez la mémoire défauts du calculateur avec le scanner puis saisissez les codes ici.</div>`.s; return; }
      const infos = await Promise.all(S.codes.map(dtcInfo));
      host.innerHTML = html`<div class="dtc-list">${S.codes.map((c, i) => { const d = infos[i]; return html`<div class="dtc-row"><b class="mono dtc-code">${c}</b><div class="grow">${d ? d.description : 'Format invalide'}${d && !d.known ? html`<div class="small muted">${d.note}</div>` : ''}${d && d.cause_details && d.cause_details.length ? html`<div class="small muted">Causes fréquentes : ${d.cause_details.slice(0, 3).map((x) => x.label).join(' · ')}</div>` : ''}</div>${d ? sevBadge(d.severity) : ''}<button class="btn ghost sm icon" data-rmc="${c}" aria-label="Retirer ${c}">${icon('x', 14)}</button></div>`; })}</div>`.s;
    };
    const addCodes = (txt) => {
      const found = String(txt || '').toUpperCase().match(/[PBCU][0-3][0-9A-F]{3}/g) || [];
      if (!found.length) { E.toast('Format attendu : une lettre (P, B, C, U) suivie de 4 caractères, ex. P0301', { type: 'error' }); return; }
      found.forEach((c) => { if (!S.codes.includes(c)) S.codes.push(c); }); dtcIn.value = ''; sug.hidden = true; drawCodes(); counts(); analyze();
    };
    $('#dtcAdd', el).addEventListener('click', () => addCodes(dtcIn.value));
    dtcIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); addCodes(dtcIn.value); } });
    dtcIn.addEventListener('paste', () => setTimeout(() => { if ((dtcIn.value.match(/[PBCU][0-3][0-9A-F]{3}/gi) || []).length > 1) addCodes(dtcIn.value); }, 0));
    dtcIn.addEventListener('input', E.debounce(async () => {
      const q = dtcIn.value.trim(); if (q.length < 2) { sug.hidden = true; return; }
      try { const rr = await E.api('/api/dtc?q=' + encodeURIComponent(q)); sug.innerHTML = rr.items.slice(0, 6).map((d) => `<button type="button" data-sg="${esc(d.code)}"><b class="mono">${esc(d.code)}</b> ${esc(d.description)}</button>`).join('') || '<div class="hint" style="padding:10px">Aucune correspondance dans la base — le code sera interprété selon la norme SAE.</div>'; sug.hidden = false; } catch { sug.hidden = true; }
    }, 200));
    sug.addEventListener('mousedown', (e) => { const b = e.target.closest('[data-sg]'); if (b) { e.preventDefault(); addCodes(b.dataset.sg); } });
    dtcIn.addEventListener('blur', () => setTimeout(() => { sug.hidden = true; }, 150));
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-rmc]'); if (b) { S.codes = S.codes.filter((c) => c !== b.dataset.rmc); drawCodes(); counts(); analyze(); } });

    /* --- mesures --- */
    const paintMeasure = (k) => { const m = cat.measures[k], st = measureStatus(m, S.measures[k]); const h = $(`[data-ms="${k}"]`, el); h.innerHTML = st ? html`<span class="badge ${ST_LABEL[st.st][0]}">${ST_LABEL[st.st][1]}${st.txt ? ' · ' + st.txt : ''}</span>`.s : ''; $(`[data-m="${k}"]`, el).dataset.st = st ? st.st : ''; };
    el.addEventListener('input', (e) => { const i = e.target.closest('[data-mi]'); if (!i) return; const k = i.dataset.mi; if (i.value.trim()) S.measures[k] = i.value.trim(); else delete S.measures[k]; paintMeasure(k); counts(); analyze(); });

    /* --- contrôles --- */
    const paintChecks = () => $$('[data-cs]', el).forEach((s) => { const v = (S.checks[s.dataset.cs] || {})[s.dataset.ci]; $$('button', s).forEach((b) => b.classList.toggle('on', b.dataset.v === v)); s.dataset.v = v || ''; });
    el.addEventListener('click', (e) => { const b = e.target.closest('.seg3 button'); if (!b) return; const s = b.parentElement, sys = s.dataset.cs, id = s.dataset.ci; S.checks[sys] = S.checks[sys] || {}; if (S.checks[sys][id] === b.dataset.v) delete S.checks[sys][id]; else S.checks[sys][id] = b.dataset.v; paintChecks(); counts(); analyze(); });

    const counts = () => {
      const n = { sym: S.symptoms.size, dtc: S.codes.length, mes: Object.keys(S.measures).length, chk: Object.values(S.checks).reduce((a, o) => a + Object.keys(o).length, 0), veh: S.vehicle ? '✓' : '' };
      $$('[data-count]', el).forEach((c) => { const v = n[c.dataset.count]; c.textContent = v || ''; c.hidden = !v; });
    };

    /* --- analyse en direct --- */
    const ana = $('#ana', el);
    let seq = 0;
    const payload = () => ({ vehicle_id: S.vehicle && S.vehicle.id, symptoms: [...S.symptoms], codes: S.codes, measures: S.measures, checks: S.checks });
    const analyze = E.debounce(async () => {
      const my = ++seq; ana.classList.add('busy');
      try { const a = await E.api('/api/diag/analyze', { method: 'POST', body: payload(), noQueue: true }); if (my === seq) { S.analysis = a; drawAnalysis(); } } catch (er) { if (my === seq) ana.innerHTML = E.empty('warn', 'Analyse indisponible', er.message).s; }
      ana.classList.remove('busy');
    }, 320);
    const drawAnalysis = () => {
      const a = S.analysis;
      if (!a || a.urgency === 'vide') {
        ana.innerHTML = html`<div class="ana-h">${ring(null, 112)}<div><div class="small muted strong" style="letter-spacing:.08em">ANALYSE EN DIRECT</div><h3 style="margin:4px 0 6px">En attente de données</h3><div class="small muted">Sélectionnez des symptômes, saisissez les codes défaut, des mesures ou des contrôles : les causes probables se classent automatiquement.</div></div></div>
          ${a && a.previous && a.previous.length ? prevBlock(a.previous) : ''}`.s; return;
      }
      ana.innerHTML = html`<div class="ana-h">${ring(a.health, 112)}<div><div class="small muted strong" style="letter-spacing:.08em">ÉTAT GÉNÉRAL</div><span class="badge ${URG[a.urgency]}" style="margin:6px 0">${a.urgency_label}</span>
          <div class="small muted">${a.codes.length} code(s) · ${a.symptoms.length} symptôme(s) · ${a.measures.length} mesure(s) · ${a.checks.length} contrôle(s)</div></div></div>
        ${a.critical.length ? html`<div class="crit-box">${icon('warn', 16)}<div><b>Points critiques</b><div class="small">${a.critical.join(' · ')}</div></div></div>` : ''}
        ${a.codes.some((c) => c.recurrent) ? html`<div class="alert warn" style="margin-top:10px">${icon('history', 16)}<div class="small"><b>Codes récurrents</b> : ${a.codes.filter((c) => c.recurrent).map((c) => `${c.code} (déjà relevé : ${(c.seen || []).join(', ')})`).join(' ; ')}. La réparation précédente n’a peut-être pas traité la cause.</div></div>` : ''}
        <h4 class="ana-t">Santé par système</h4>${a.systems.map((s) => html`<div class="sysrow"><span>${s.label}</span><div class="progress"><i style="width:${s.score}%;background:${hColor(s.score)}"></i></div><b class="mono" style="color:${hColor(s.score)}">${s.score}</b></div>`)}
        <h4 class="ana-t">Causes probables</h4>
        ${a.causes.length ? html`<ol class="causes">${a.causes.map((c, i) => html`<li class="${i === 0 ? 'top' : ''}"><div class="cz-h"><b>${c.label}</b><span class="mono strong">${c.confidence} %</span></div><div class="progress thin"><i style="width:${c.confidence}%"></i></div>
          <div class="cz-ev">${c.evidence.slice(0, 3).map((x) => html`<span class="tag">${x}</span>`)}</div>${i < 3 ? html`<div class="small muted" style="margin-top:4px">${icon('chevR', 12)} ${c.checks[0]}</div>` : ''}</li>`)}</ol>` : html`<div class="small muted">Aucune cause identifiée avec ces éléments.</div>`}
        ${a.parts && a.parts.length ? html`<h4 class="ana-t">Pièces compatibles suggérées <span class="small muted">(${S.parts.size} retenue${S.parts.size > 1 ? 's' : ''})</span></h4>${a.parts.map((p) => html`<label class="part-sug"><input type="checkbox" data-pp="${p.id}" ${S.parts.has(String(p.id)) ? 'checked' : ''}><div class="grow"><b>${p.name}</b><div class="small muted mono">${p.oem_ref}</div></div>${lvl(p.level)}<span class="small ${p.in_stock ? '' : 'muted'}" style="min-width:70px;text-align:right">${p.in_stock ? `${p.stock_qty} en stock` : 'à commander'}${p.sale_price ? html`<br><b>${E.money(p.sale_price)}</b>` : ''}</span></label>`)}<div class="small muted" style="margin-top:6px">Les pièces cochées seront reprises dans le pro forma.</div>` : ''}
        ${a.previous && a.previous.length ? prevBlock(a.previous) : ''}`.s;
    };
    const prevBlock = (prev) => html`<h4 class="ana-t">Diagnostics précédents</h4>${prev.map((p) => html`<div class="list-row" style="padding:8px 0"><span class="dotico">${icon('activity', 15)}</span><div class="grow"><b>${p.number}</b><div class="small muted">${E.date(p.diag_date)}</div></div>${p.health_score != null ? html`<b class="mono" style="color:${hColor(p.health_score)}">${p.health_score}/100</b>` : html`<span class="small muted">simple</span>`}</div>`)}`;
    ana.addEventListener('change', (e) => {
      const cb = e.target.closest('[data-pp]'); if (!cb) return; const p = (S.analysis.parts || []).find((x) => String(x.id) === cb.dataset.pp); if (!p) return;
      if (cb.checked) S.parts.set(String(p.id), { part_id: p.id, stock_item_id: p.stock_item_id, description: p.name, qty: 1, unit_price: p.sale_price || 0 }); else S.parts.delete(String(p.id));
      drawAnalysis();
    });

    /* --- enregistrement --- */
    $('#save', el).addEventListener('click', (e) => E.busy(e.target.closest('button'), async () => {
      if (!S.vehicle) { show('veh'); E.toast('Choisissez le véhicule', { type: 'error' }); return; }
      const f = E.collect(ff, [{ name: 'diag_date' }, { name: 'mileage', type: 'number' }, { name: 'technician_id' }, { name: 'fee', type: 'number' }, { name: 'reported_problems' }]);
      const body = { ...payload(), ...f, client_id: Number($('[name=client_id]', vf).value) || S.vehicle.client_id, vehicle_id: S.vehicle.id, selected_parts: [...S.parts.values()] };
      if (!body.reported_problems) delete body.reported_problems;
      if (body.mileage === '') delete body.mileage;
      try {
        const d = S.editId ? await E.api(`/api/diagnostics/${S.editId}/advanced`, { method: 'PUT', body: { ...body, regenerate: true } }) : await E.api('/api/diagnostics/advanced', { method: 'POST', body });
        E.toast(S.editId ? 'Diagnostic mis à jour' : `Diagnostic ${d.number} enregistré — reçu ${d.receipt_number}`);
        go('#/diagnostics?open=' + d.id);
      } catch (er) { E.error(er); }
    }));

    paintSym(); paintChecks(); Object.keys(cat.measures).forEach(paintMeasure); counts(); drawCodes(); drawVehicle(); drawAnalysis();
    if (!S.vehicle && r.query.vehicle) {
      try { const it = (await E.api(`/api/lookup/vehicles?id=${r.query.vehicle}`)).items[0]; if (it) { S.vehicle = { id: it.id, label: it.label, sub: it.sub, client_id: it.client_id }; $('[data-lookup=vehicles]', vf).setValue(it.id, it.label); $('[data-lookup=clients]', vf).setValue(it.client_id, it.sub); drawVehicle(); counts(); } } catch { /* */ }
    }
    if (S.vehicle) analyze();
    show(S.vehicle ? (S.editId ? 'sym' : 'sym') : 'veh');
  };

  /* ===================================================================== */
  /*  Bibliothèque des codes défaut                                         */
  /* ===================================================================== */
  E.dtcView = async (code) => {
    const m = E.modal({ title: code, width: 640, body: E.skel(4, 22) });
    try {
      const d = await E.api('/api/dtc/' + encodeURIComponent(code));
      m.set(html`<div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:10px">${sevBadge(d.severity)}<span class="tag">${(CAT || (await catalog())).systems[d.system] || d.system}</span>${d.known ? '' : html`<span class="badge b-muted">Interprétation SAE</span>`}</div>
        <h3 style="margin:0 0 6px">${d.description}</h3>${d.note ? html`<p class="small muted">${d.note}</p>` : ''}
        ${d.cause_details.length ? html`<h4 style="margin:16px 0 8px">Causes fréquentes et contrôles</h4>${d.cause_details.map((c, i) => html`<div class="list-row" style="align-items:flex-start"><span class="dotico ${i === 0 ? 'orange' : ''}">${i + 1}</span><div class="grow"><b>${c.label}</b><ul class="small muted" style="margin:4px 0 0;padding-left:18px">${c.checks.map((x) => html`<li>${x}</li>`)}</ul></div><span class="tag">${c.category}</span></div>`)}` : ''}`);
    } catch (e) { m.set(E.empty('warn', 'Code invalide', e.message)); }
  };
  E.pages.dtc = async (el) => {
    const cat = await catalog();
    el.innerHTML = html`${E.head('Codes défaut OBD', 'Bibliothèque embarquée (fonctionne hors connexion) — codes génériques SAE et interprétation des codes constructeur', E.can('diagnostics.write') ? html`<a class="btn primary" href="#/diag-pro">${icon('activity', 16)} Diagnostic avancé</a>` : '')}
      <div class="card" style="margin-bottom:14px"><div style="display:flex;gap:10px;flex-wrap:wrap"><div class="search" style="flex:1;max-width:none">${icon('search', 16)}<input class="input mono" id="q" placeholder="Code (P0301) ou mot-clé (turbo, injecteur…)" autocomplete="off"></div>
        <select class="select" id="sys" style="width:auto"><option value="">Tous les systèmes</option>${Object.entries(cat.systems).map(([k, v]) => html`<option value="${k}">${v}</option>`)}</select></div><div id="dec" style="margin-top:10px"></div></div>
      <div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th style="width:90px">Code</th><th>Description</th><th>Système</th><th>Gravité</th></tr></thead><tbody id="tb"></tbody></table></div></div>`.s;
    const load = async () => {
      const q = $('#q', el).value.trim(), sys = $('#sys', el).value;
      const r = await E.api('/api/dtc?' + E.qs({ q, system: sys }));
      $('#dec', el).innerHTML = r.decoded ? html`<div class="list-row click" data-code="${r.decoded.code}"><span class="dotico warn">${icon('cpu', 16)}</span><div class="grow"><b class="mono">${r.decoded.code}</b> — ${r.decoded.description}<div class="small muted">${r.decoded.note}</div></div></div>`.s : '';
      $('#tb', el).innerHTML = r.items.length ? r.items.map((d, i) => html`<tr class="click" data-code="${d.code}" style="--i:${Math.min(i, 14)}"><td><b class="mono">${d.code}</b></td><td>${d.description}<div class="small muted">${d.causes.slice(0, 3).join(' · ')}</div></td><td class="small">${cat.systems[d.system]}</td><td>${sevBadge(d.severity)}</td></tr>`).map((x) => x.s).join('') : html`<tr><td colspan="4">${E.empty('cpu', 'Aucun code trouvé', 'Saisissez un code complet (ex. P1299) pour obtenir son interprétation.')}</td></tr>`.s;
    };
    $('#q', el).addEventListener('input', E.debounce(load, 200)); $('#sys', el).addEventListener('change', load);
    el.addEventListener('click', (e) => { const t = e.target.closest('[data-code]'); if (t) E.dtcView(t.dataset.code); });
    load();
  };

  /* ===================================================================== */
  /*  Pièces & VIN                                                          */
  /* ===================================================================== */
  let META = null;
  const partsMeta = async () => (META = await E.api('/api/parts/meta'));

  E.partForm = (v = {}, after) => { const vals = { ...v }; if (v.stock_item_id) vals.stock_item_id_label = v.stock_name; return E.form({ title: v.id ? `Modifier ${v.oem_ref}` : 'Nouvelle pièce au catalogue', width: 720, values: vals, after,
    fields: [{ name: 'oem_ref', label: 'Référence constructeur (OEM)', req: true, placeholder: 'ex. 90915-YZZD2' }, { name: 'name', label: 'Désignation', req: true },
      { name: 'category', label: 'Catégorie', type: 'select', options: (META && META.categories) || [] }, { name: 'part_brand', label: 'Marque de la pièce', placeholder: 'Toyota, Denso, Bosch…' },
      { name: 'stock_item_id', label: 'Article de stock lié', type: 'lookup', lookup: 'stock', wide: true, hint: 'Permet d’afficher la disponibilité et le prix de vente dans les recherches.' }, ...photoFields, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
    onSubmit: async (d) => { const link = (d.photo_link || '').trim(); delete d.photo_link;
      const r = await E.api(v.id ? `/api/parts/${v.id}` : '/api/parts', { method: v.id ? 'PUT' : 'POST', body: d });
      if (link) await E.api(`/api/parts/${r.id || v.id}/photo-url`, { method: 'POST', body: { url: link } });
      return r; } }); };

  E.partView = (id, { vehicle, onChange } = {}) => {
    const m = E.modal({ title: 'Pièce', width: 820, body: E.skel(5, 24) }); let p;
    const canW = E.can('parts.write');
    const render = async () => {
      try { p = await E.api('/api/parts/' + id); } catch (e) { m.set(E.empty('warn', 'Introuvable', e.message)); return; }
      $('h3', m.el).textContent = p.name;
      m.set(html`${p.photo_url ? html`<a class="pv-photo" href="${p.photo_url}" target="_blank" rel="noopener"><img src="${p.photo_url}" alt="${p.name}"></a>` : ''}<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px"><span class="tag mono">${p.oem_ref}</span>${p.category ? html`<span class="tag">${p.category}</span>` : ''}${p.part_brand ? html`<span class="tag">${p.part_brand}</span>` : ''}
          ${p.stock_item_id ? html`<span class="badge ${p.stock_qty > 0 ? 'b-ok' : 'b-danger'}">${p.stock_qty > 0 ? `${p.stock_qty} ${p.unit || ''} en stock` : 'Rupture de stock'}</span>${p.sale_price ? html`<span class="badge b-info">${E.money(p.sale_price)}</span>` : ''}` : html`<span class="badge b-muted">Non stockée</span>`}</div>
        ${p.notes ? html`<p class="small muted">${p.notes}</p>` : ''}
        <h4 style="margin:14px 0 8px">Compatibilités (${p.fitments.length})</h4>
        <div class="card flush"><div class="table-wrap"><table class="t"><thead><tr><th>Véhicule</th><th>Code modèle</th><th>Moteur</th><th>Années</th><th>Origine</th>${canW ? html`<th></th>` : ''}</tr></thead><tbody>
        ${p.fitments.length ? p.fitments.map((f) => html`<tr><td>${[f.brand, f.model].filter(Boolean).join(' ') || html`<i class="muted">Universelle</i>`}${f.vin_prefix ? html`<div class="small mono muted">VIN ${f.vin_prefix}…</div>` : ''}${f.position ? html`<div class="small muted">${f.position}</div>` : ''}</td><td class="mono">${f.model_code || '—'}</td><td class="mono">${f.engine_code || '—'}</td><td class="small">${f.year_from || f.year_to ? `${f.year_from || '…'} – ${f.year_to || '…'}` : '—'}</td>
          <td class="small">${f.source === 'atelier' ? html`<span class="badge b-ok">Atelier ×${f.confirmed_count}</span>` : f.source === 'import' ? 'Import' : 'Catalogue'}</td>${canW ? html`<td class="r"><button class="btn ghost sm icon" data-df="${f.id}" aria-label="Supprimer">${icon('trash', 14)}</button></td>` : ''}</tr>`) : html`<tr><td colspan="6" class="small muted">Aucune compatibilité : la pièce n’apparaîtra pas dans les recherches par VIN.</td></tr>`}</tbody></table></div></div>
        ${canW ? html`<details class="addfit"><summary class="btn sm" style="margin-top:10px">${icon('plus', 14)} Ajouter une compatibilité</summary><div class="form-grid" data-form id="fitf" style="margin-top:10px">
          <div class="field"><label>Marque</label><input class="input" name="brand" placeholder="Toyota"></div><div class="field"><label>Modèle</label><input class="input" name="model" placeholder="Hilux"></div>
          <div class="field"><label>Code modèle (préfixe)</label><input class="input mono" name="model_code" placeholder="GUN12"></div><div class="field"><label>Code moteur</label><input class="input mono" name="engine_code" placeholder="1GD-FTV"></div>
          <div class="field"><label>Année début</label><input class="input" type="number" name="year_from"></div><div class="field"><label>Année fin</label><input class="input" type="number" name="year_to"></div>
          <div class="field"><label>Préfixe VIN (compatibilité exacte)</label><input class="input mono" name="vin_prefix" placeholder="MR0HA3CD"></div><div class="field"><label>Position / quantité</label><input class="input" name="position" placeholder="Essieu avant"></div>
          <div class="span2" style="display:flex;justify-content:flex-end"><button class="btn primary" data-af>${icon('plus', 14)} Ajouter</button></div></div></details>` : ''}
        <h4 style="margin:18px 0 8px">Références équivalentes</h4>
        <div style="display:flex;gap:6px;flex-wrap:wrap">${p.crossrefs.length ? p.crossrefs.map((x) => html`<span class="tag">${x.maker} · <b class="mono">${x.ref}</b>${canW ? html` <button class="linkbtn" data-dx="${x.id}" aria-label="Retirer">×</button>` : ''}</span>`) : html`<span class="small muted">Aucune</span>`}</div>
        ${canW ? html`<div style="display:flex;gap:8px;margin-top:8px;max-width:520px"><input class="input" id="xm" placeholder="Fabricant (Denso…)"><input class="input mono" id="xr" placeholder="Référence"><button class="btn" data-ax>${icon('plus', 14)}</button></div>` : ''}`);
      const foot = [html`<button class="btn" data-close>Fermer</button><span style="flex:1"></span>`];
      if (canW) foot.push(html`<button class="btn ghost" data-a="del" style="color:var(--danger)">${icon('trash', 15)}</button><button class="btn" data-a="edit">${icon('edit', 15)} Modifier</button>`);
      if (vehicle && (E.can('parts.write') || E.can('workorders.progress') || E.can('diagnostics.write'))) foot.push(html`<button class="btn primary" data-a="confirm">${icon('check', 15)} Montée sur ${vehicle.plate}</button>`);
      m.setFooter(foot);
    };
    m.el.addEventListener('click', async (e) => {
      const t = e.target.closest('[data-a],[data-df],[data-af],[data-dx],[data-ax]'); if (!t) return;
      try {
        if (t.dataset.a === 'edit') { await partsMeta(); E.partForm(p, () => { render(); onChange && onChange(); }); }
        if (t.dataset.a === 'del' && await E.confirm({ title: 'Retirer du catalogue', message: `Retirer ${p.oem_ref} du catalogue ?`, danger: true, confirmText: 'Retirer' })) { await E.api('/api/parts/' + id, { method: 'DELETE' }); m.close(); onChange && onChange(); }
        if (t.dataset.a === 'confirm') { const exact = await E.confirm({ title: 'Confirmer le montage', message: html`Enregistrer que <b>${p.name}</b> a été montée sur <b>${vehicle.plate}</b> ? La compatibilité sera renforcée pour les véhicules identiques (même code modèle et moteur).`, confirmText: 'Confirmer', icon: 'check' }); if (exact) { await E.api(`/api/parts/${id}/confirm`, { method: 'POST', body: { vehicle_id: vehicle.id } }); E.toast('Montage confirmé — compatibilité renforcée'); render(); onChange && onChange(); } }
        if (t.dataset.df !== undefined) { await E.api(`/api/parts/${id}/fitments/${t.dataset.df}`, { method: 'DELETE' }); render(); onChange && onChange(); }
        if (t.dataset.af !== undefined) { e.preventDefault(); const f = E.collect($('#fitf', m.el), ['brand', 'model', 'model_code', 'engine_code', 'year_from', 'year_to', 'vin_prefix', 'position'].map((n) => ({ name: n, type: n.startsWith('year') ? 'number' : 'text' }))); Object.keys(f).forEach((k) => { if (f[k] === '') delete f[k]; }); await E.api(`/api/parts/${id}/fitments`, { method: 'POST', body: f }); E.toast('Compatibilité ajoutée'); render(); onChange && onChange(); }
        if (t.dataset.dx !== undefined) { await E.api(`/api/parts/${id}/crossrefs/${t.dataset.dx}`, { method: 'DELETE' }); render(); }
        if (t.dataset.ax !== undefined) { await E.api(`/api/parts/${id}/crossrefs`, { method: 'POST', body: { maker: $('#xm', m.el).value, ref: $('#xr', m.el).value } }); render(); }
      } catch (er) { E.error(er); }
    });
    render(); return m;
  };

  const importDialog = (after) => {
    const cols = 'reference;designation;categorie;marque_piece;marque_vehicule;modele;code_modele;code_moteur;annee_debut;annee_fin;prefixe_vin;position;equivalences;sku_stock;image_url';
    const sample = cols + '\nREF-123;Filtre à huile;Filtres;Toyota;Toyota;Hilux;GUN12;1GD-FTV;2015;;;;Denso:ABC-1|Sakura:XYZ-2;FLT-HUI;https://exemple.com/photo-filtre.jpg';
    const m = E.modal({ title: 'Importer un catalogue (CSV)', width: 720, body: html`<p class="small muted">Une ligne = une pièce et une compatibilité (répétez la référence pour plusieurs véhicules). Séparateur « ; » ou « , ». Les équivalences : <span class="mono">Fabricant:Référence|Fabricant:Référence</span>. Fichier exporté d’Excel en « CSV UTF-8 ».</p>
      <div class="field"><label>Colonnes attendues</label><pre class="mono small" style="white-space:pre-wrap;background:var(--surface-2);padding:10px;border-radius:10px;margin:0">${cols}</pre></div>
      <div style="display:flex;gap:8px;margin:12px 0"><label class="btn" style="cursor:pointer">${icon('upload', 15)} Choisir un fichier CSV<input type="file" accept=".csv,text/csv,text/plain" hidden id="cf"></label><button class="btn ghost" id="smp">${icon('download', 15)} Modèle</button></div>
      <textarea class="textarea mono" id="ct" rows="8" placeholder="…ou collez le contenu CSV ici"></textarea><div id="cr" style="margin-top:10px"></div>`,
    footer: html`<button class="btn" data-close>Fermer</button><button class="btn primary" id="ci">${icon('upload', 15)} Importer</button>` });
    $('#cf', m.el).addEventListener('change', async (e) => { const f = e.target.files[0]; if (f) $('#ct', m.el).value = await f.text(); });
    $('#smp', m.el).addEventListener('click', () => E.download(new Blob(['﻿' + sample], { type: 'text/csv' }), 'modele-catalogue-pieces.csv'));
    $('#ci', m.el).addEventListener('click', (e) => E.busy(e.target.closest('button'), async () => {
      try { const r = await E.api('/api/parts/import', { method: 'POST', body: { csv: $('#ct', m.el).value } }); $('#cr', m.el).innerHTML = html`<div class="alert ${r.errors.length ? 'warn' : ''}">${icon(r.errors.length ? 'warn' : 'check', 16)}<div><b>${r.created} pièce(s) créée(s), ${r.updated} mise(s) à jour, ${r.fitments} compatibilité(s) ajoutée(s).</b>${r.errors.length ? html`<div class="small">${r.errors.join(' · ')}</div>` : ''}</div></div>`.s; after && after(); } catch (er) { E.error(er); }
    }));
  };

  E.vmodelForm = (v = {}, after) => E.form({ title: v.id ? 'Modifier le modèle' : 'Nouveau modèle / code', width: 720, values: v, after,
    fields: [{ name: 'brand', label: 'Marque', req: true }, { name: 'model', label: 'Modèle', req: true }, { name: 'code_prefix', label: 'Code modèle (châssis)', placeholder: 'KUN25, GDJ15…', hint: 'Début du numéro de châssis japonais.' },
      { name: 'vin_prefix', label: 'Préfixe VIN (8 premiers caractères)', placeholder: 'MR0HA3CD' }, { name: 'generation', label: 'Génération' }, { name: 'engine_code', label: 'Code moteur', placeholder: '1GD-FTV' },
      { name: 'year_from', label: 'Année début', type: 'number' }, { name: 'year_to', label: 'Année fin', type: 'number' }, { name: 'fuel', label: 'Carburant', type: 'select', options: ['Essence', 'Diesel', 'Hybride', 'Électrique', 'GPL'] }, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
    onSubmit: (d) => E.api(v.id ? `/api/vmodels/${v.id}` : '/api/vmodels', { method: v.id ? 'PUT' : 'POST', body: d }) });

  /* catalogue constructeur dans une fenêtre placée à droite de l'écran (les sites EPC refusent l'affichage intégré) */
  E.openBeside = (url) => {
    const sw = window.screen.availWidth || 1280, sh = window.screen.availHeight || 800;
    if (sw < 900) { window.open(url, '_blank', 'noopener'); return; }
    const w = Math.round(sw / 2), left = (window.screen.availLeft || 0) + sw - w, top = window.screen.availTop || 0;
    const win = window.open(url, 'eagle-epc', `popup=yes,width=${w},height=${sh},left=${left},top=${top}`);
    if (win) { try { win.opener = null; } catch { /* */ } win.focus(); } else window.open(url, '_blank', 'noopener');
  };
  const CAT_ICON = { Filtres: 'filter', Lubrifiants: 'activity', Allumage: 'bolt', Injection: 'gauge', Capteurs: 'cpu', Freinage: 'shield', Suspension: 'car',
    Direction: 'car', Distribution: 'cog', Refroidissement: 'activity', 'Électricité': 'bolt', Embrayage: 'gear', Transmission: 'gear', 'Échappement': 'layers',
    Climatisation: 'activity', Pneumatiques: 'car', Entretien: 'wrench', Carrosserie: 'car' };
  const photoFields = [{ name: 'photo', label: 'Photo de la pièce', type: 'photo' },
    { name: 'photo_link', label: '…ou lien d’une image (copié d’un catalogue en ligne)', placeholder: 'https://…/image.jpg', hint: 'Clic droit sur l’image du catalogue → « Copier l’adresse de l’image ».' }];

  /* référence relevée dans un catalogue constructeur → catalogue de l'atelier, compatible avec ce véhicule */
  const quickAdd = (pf, after) => {
    const vin17 = pf.vin && pf.vin.length === 17;
    const veh = [pf.brand, pf.model, pf.model_code, pf.engine_code].filter(Boolean).join(' · ') || 'ce véhicule';
    const scopes = [vin17 && ['vin', `Exacte : VIN commençant par ${pf.vin.slice(0, 8)}…`], pf.model_code && ['code', `Même code modèle ${pf.model_code}${pf.engine_code ? ' + moteur ' + pf.engine_code : ''}`], pf.model && ['model', `Tout ${pf.brand || ''} ${pf.model}`]].filter(Boolean);
    E.form({ title: 'Ajouter une référence constructeur', width: 720, values: { scope: scopes.length ? scopes[0][0] : 'model', part_brand: pf.brand || '' },
      bodyTop: html`<div class="small muted" style="margin-bottom:10px">${icon('car', 13)} Compatibilité enregistrée pour <b>${veh}</b>. Si la référence existe déjà au catalogue, seule la compatibilité est ajoutée.</div>`,
      fields: [{ name: 'oem_ref', label: 'Référence constructeur (OEM)', req: true, placeholder: 'ex. 04465-0K290' }, { name: 'name', label: 'Désignation', req: true, placeholder: 'Plaquettes de frein avant' },
        { name: 'category', label: 'Catégorie', type: 'select', options: (META && META.categories) || [] }, { name: 'part_brand', label: 'Marque de la pièce' },
        { name: 'scope', label: 'Compatibilité', type: 'select', req: true, options: scopes.length ? scopes : [['model', 'Ce modèle']], wide: true },
        { name: 'position', label: 'Position', placeholder: 'Avant, arrière gauche…' }, { name: 'qty', label: 'Quantité par véhicule', type: 'number', min: 0 },
        { name: 'stock_item_id', label: 'Article de stock lié (facultatif)', type: 'lookup', lookup: 'stock', wide: true }, ...photoFields, { name: 'notes', label: 'Notes', type: 'textarea', wide: true }],
      onSubmit: (d) => E.api('/api/parts/quick', { method: 'POST', body: { ...d, brand: pf.brand, model: pf.model, model_code: pf.model_code, engine_code: pf.engine_code, vin: pf.vin, year_from: pf.year || undefined, year_to: pf.year || undefined } }),
      after: (r) => { E.toast(r.created ? 'Référence ajoutée au catalogue' : 'Compatibilité ajoutée à la référence existante'); META = null; (after || (() => {}))(r); } });
  };

  E.pages.parts = async (el, r) => {
    await partsMeta();
    const canW = E.can('parts.write');
    el.innerHTML = html`${E.head('Pièces & VIN', 'Trouvez la pièce exacte à partir du numéro de châssis — catalogue, compatibilités et historique de l’atelier',
      canW ? html`<button class="btn" id="imp">${icon('upload', 16)} Importer CSV</button><button class="btn primary" id="np">${icon('plus', 16)} Nouvelle pièce</button>` : '')}
      <div class="grid g4" style="margin-bottom:16px" data-stagger>${E.kpi('Pièces au catalogue', META.counts.parts, 'package')}${E.kpi('Compatibilités', META.counts.fitments, 'link')}${E.kpi('Modèles connus', META.counts.models, 'car')}${E.kpi('Appris par l’atelier', META.counts.learned, 'sparkle', { tint: 'orange' })}</div>
      <div id="tabs"></div>`.s;
    E.stagger(el); E.countAll(el);
    $('#imp', el) && $('#imp', el).addEventListener('click', () => importDialog(() => E.route(true)));
    $('#np', el) && $('#np', el).addEventListener('click', () => E.partForm({}, (p) => { E.partView(p.id, { onChange: () => E.route(true) }); }));
    const tabs = [{ id: 'search', label: 'Recherche par VIN', render: (p) => searchTab(p, r) }, { id: 'cat', label: 'Catalogue', render: catalogTab }];
    tabs.push({ id: 'models', label: 'Modèles & codes', render: modelsTab });
    E.tabs($('#tabs', el), tabs, { key: 'parts', active: r.query.vehicle || r.query.vin ? 'search' : undefined });
  };

  async function searchTab(p, r) {
    const canW = E.can('parts.write');
    p.innerHTML = html`<div class="card vin-hero">
        <div class="vin-row"><div class="vin-box">${icon('scan', 22)}<input class="input mono" id="vin" placeholder="VIN (17 caractères) ou n° de châssis : KUN25-0123456" autocomplete="off" spellcheck="false" maxlength="24"></div>
          <button class="btn primary lg" id="go">${icon('search', 17)} Rechercher</button></div>
        <div class="vin-alt"><span class="small muted">ou un véhicule du parc :</span><div class="lookup" data-lookup="vehicles" id="vl" style="flex:1;max-width:420px"><input type="hidden" name="vehicle_id"><input class="input" autocomplete="off" placeholder="Plaque, marque, propriétaire…"></div></div>
        <details class="vin-adv"><summary class="small">Préciser manuellement (code modèle, moteur, année)</summary><div class="form-grid" style="margin-top:10px"><div class="field"><label>Code modèle</label><input class="input mono" id="mc" placeholder="GUN126"></div><div class="field"><label>Code moteur</label><input class="input mono" id="ec" placeholder="1GD-FTV"></div><div class="field"><label>Année</label><input class="input" id="yr" type="number" min="1950" max="2100"></div><div class="field"><label>Modèle</label><input class="input" id="md" placeholder="Hilux"></div></div></details>
      </div>
      <div id="res" style="margin-top:16px"></div>`.s;
    E.bindForm(p);
    const vin = $('#vin', p), res = $('#res', p), vl = $('#vl', p);
    let vehicle = null, cat = '', q = '', last = null;
    const params = () => E.qs({ vin: vin.value.trim(), vehicle_id: vehicle ? vehicle.id : '', model_code: $('#mc', p).value.trim(), engine_code: $('#ec', p).value.trim(), year: $('#yr', p).value, model: $('#md', p).value.trim(), category: cat, q });
    const run = async () => {
      if (!vin.value.trim() && !vehicle && !$('#mc', p).value.trim() && !$('#ec', p).value.trim()) { E.toast('Saisissez un VIN / numéro de châssis ou choisissez un véhicule', { type: 'error' }); vin.focus(); return; }
      res.innerHTML = E.skel(4, 60).s;
      try { last = await E.api('/api/parts/search?' + params()); draw(); } catch (e) { res.innerHTML = E.empty('warn', 'Recherche impossible', e.message).s; }
    };
    const draw = () => {
      const { profile: pf, decoded: dc, results, counts, history, external } = last;
      const cats = [...new Set(results.map((x) => x.category).filter(Boolean))];
      const groups = ['exacte', 'compatible', 'probable', 'universelle'].map((l) => [l, results.filter((x) => x.level === l)]).filter(([, a]) => a.length);
      const veh = pf.vehicle_id ? { id: pf.vehicle_id, plate: pf.plate } : null;
      res.innerHTML = html`<div class="parts-grid">
        <div class="card dec-card"><div class="card-h"><h3>${icon('car', 17)} Véhicule identifié</h3>${dc ? html`<span class="badge ${dc.valid ? 'b-ok' : 'b-danger'}">${dc.kind === 'frame' ? 'N° de châssis' : dc.kind === 'vin' ? 'VIN' : 'Format inconnu'}${dc.valid ? ' valide' : ''}</span>` : ''}</div>
          <div class="dec-big">${pf.brand || '—'} <b>${pf.model || ''}</b></div>
          ${E.dl([['Code modèle', pf.model_code ? html`<b class="mono">${pf.model_code}</b>` : null], ['Code moteur', pf.engine_code ? html`<b class="mono">${pf.engine_code}</b>` : null], ['Année', pf.year], ['Carburant', pf.fuel],
            dc ? ['Origine', dc.country] : null, dc && dc.generation ? ['Génération', dc.generation] : null, dc && dc.check_digit ? ['Chiffre de contrôle', dc.check_digit.ok ? 'Conforme' : `Non conforme (attendu ${dc.check_digit.expected})`] : null,
            dc && dc.online && dc.online.series ? ['Série / version', dc.online.series + (dc.online.trim ? ` · ${dc.online.trim}` : '')] : null,
            dc && dc.online && (dc.online.displacement || dc.online.cylinders) ? ['Moteur', [dc.online.engine_code, dc.online.displacement, dc.online.cylinders && `${dc.online.cylinders} cyl.`, dc.online.power && `${dc.online.power} ch`].filter(Boolean).join(' · ') + (dc.online.reliable ? '' : ' (à confirmer)')] : null,
            dc && dc.online && dc.online.body ? ['Carrosserie', dc.online.body.replace(/\s*\[.*?\]/g, '')] : null,
            dc && dc.online && (dc.online.drive || dc.online.transmission) ? ['Transmission', [dc.online.drive, dc.online.transmission].filter(Boolean).join(' · ')] : null,
            dc && dc.online && dc.online.plant ? ['Usine', dc.online.plant] : null,
            dc && dc.match ? ['Identifié par', dc.match.by === 'vin_prefix' ? `préfixe VIN ${dc.match.prefix}${dc.match.source === 'atelier' ? ' (appris)' : ''}` : `code modèle ${dc.match.prefix}`] : dc && dc.online ? ['Identifié par', 'décodage en ligne (base NHTSA)'] : null])}
          ${dc && dc.warnings.length ? html`<div class="small muted" style="margin-top:10px">${dc.warnings.map((w) => html`<div>${icon('info', 12)} ${w}</div>`)}</div>` : ''}
          ${dc && dc.kind === 'vin' && dc.valid && !dc.match && pf.brand && pf.model && E.can('parts.write') ? html`<button class="btn sm" id="learnv" style="margin-top:10px">${icon('plus', 14)} Mémoriser ce modèle pour les VIN ${dc.normalized.slice(0, 8)}…</button>` : ''}
          ${pf.vehicle_id ? html`<div class="small" style="margin-top:10px">${icon('link', 13)} Véhicule du parc : <a href="#/vehicles/${pf.vehicle_id}"><b>${pf.plate}</b></a></div>` : ''}
          ${pf.vehicle_id && pf.vehicle_has && E.can('vehicles.write') && dc && ((dc.model_code && !pf.vehicle_has.model_code) || (dc.engine_code && !pf.vehicle_has.engine_code)) ? html`<button class="btn sm" id="savev" style="margin-top:10px">${icon('check', 14)} Enregistrer code modèle / moteur sur ${pf.plate}</button>` : ''}
          ${external.length ? html`<div class="sb-label" style="padding:0;margin:14px 0 6px">Catalogues constructeur — références exactes</div>${external.map((x) => html`<a class="list-row" href="${x.url}" target="_blank" rel="noopener noreferrer" ${x.kind === 'epc' ? html`data-epc="${x.url}"` : ''} style="padding:7px 0;color:inherit;text-decoration:none">${icon(x.kind === 'epc' ? 'layers' : x.kind === 'info' ? 'info' : 'ext', 15)}<span class="small grow"><b>${x.label}</b>${x.source ? html`<span class="muted"> · ${x.source}</span>` : ''}</span>${icon('ext', 13)}</a>`)}
            <div class="small muted">Ouvre le catalogue d'origine du constructeur dans un nouvel onglet : choisissez le groupe (freinage, filtration…), relevez la référence, puis ajoutez-la ici.</div>
            ${E.can('parts.write') ? html`<button class="btn sm primary" id="qadd" style="margin-top:10px;width:100%">${icon('plus', 14)} Ajouter une référence trouvée</button>` : ''}` : ''}
        </div>
        <div>
          <div class="card" style="margin-bottom:12px"><div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center"><div class="search" style="flex:1;min-width:200px">${icon('search', 16)}<input class="input" id="pq" placeholder="Filtrer : filtre, plaquette, référence…" value="${q}"></div>
            <div class="chips" style="flex:2">${html`<button class="chip-t ${!cat ? 'on' : ''}" data-cat="">Toutes</button>`}${(META.categories.filter((c) => cats.includes(c) || c === cat)).map((c) => html`<button class="chip-t ${cat === c ? 'on' : ''}" data-cat="${c}">${c}</button>`)}</div></div>
            <div class="small muted" style="margin-top:8px">${results.length} pièce(s) : ${Object.entries(counts).filter(([, n]) => n).map(([l, n]) => `${n} ${LEVEL[l][1].toLowerCase()}${n > 1 ? 's' : ''}`).join(' · ') || 'aucune'}</div></div>
          ${(() => { const epc = external.filter((x) => x.kind === 'epc' && x.url.includes('partsouq'));
            if (!epc.length) return '';
            const main = epc.find((x) => /\/catalog\/(toyota|lexus)\//.test(x.url)) || epc[0];
            return html`<div class="card epc-card"><div class="epc-ic">${icon('layers', 22)}</div><div class="grow"><b>Catalogue d'origine ${pf.brand || ''} pour ce VIN</b>
              <div class="small muted">Schémas éclatés et références exactes du constructeur. Le site du catalogue interdit l'affichage à l'intérieur d'une autre application : il s'ouvre dans une fenêtre à côté. Relevez la référence puis cliquez sur « Ajouter ».</div></div>
              <div class="epc-act"><button class="btn primary" data-epc="${main.url}">${icon('ext', 15)} Ouvrir à côté</button>${E.can('parts.write') ? html`<button class="btn" data-qadd>${icon('plus', 15)} Ajouter une référence</button>` : ''}</div></div>`; })()}
          ${groups.length ? groups.map(([l, items]) => html`<div class="lvl-h">${lvl(l)}<span class="small muted">${{ exacte: 'Correspondance par préfixe VIN ou code modèle (+ moteur)', compatible: 'Même moteur ou même modèle — vérifier les détails', probable: 'Indices partiels — à confirmer avant commande', universelle: 'Pièces sans restriction de véhicule' }[l]}</span></div>
            <div class="pgal">${items.map((x) => html`<div class="pg-card" data-part="${x.id}" tabindex="0">
              <div class="pg-img ${x.photo_url ? '' : 'ph'}">${x.photo_url ? html`<img src="${x.photo_url}" alt="${x.name}" loading="lazy">` : html`${icon(CAT_ICON[x.category] || 'package', 34)}<span>${x.category || 'Pièce'}</span>`}
                ${x.stock_item_id ? html`<span class="pg-st badge ${x.in_stock ? 'b-ok' : 'b-danger'}">${x.in_stock ? `${x.stock_qty} en stock` : 'Rupture'}</span>` : html`<span class="pg-st badge b-muted">À commander</span>`}</div>
              <div class="pg-b"><b class="pg-t">${x.name}</b><div class="small"><span class="mono strong">${x.oem_ref}</span>${x.part_brand ? html`<span class="muted"> · ${x.part_brand}</span>` : ''}</div>
                ${x.fit_position || x.fit_qty ? html`<div class="small muted">${[x.fit_position, x.fit_qty && `× ${x.fit_qty}`].filter(Boolean).join(' · ')}</div>` : ''}
                ${x.crossrefs_text ? html`<div class="small muted pg-x">Équiv. ${x.crossrefs_text}</div>` : ''}
                <div class="small muted pg-r">${icon('check', 12)} ${x.reasons.join(' · ')}</div>
                ${x.sale_price ? html`<b class="mono pg-p">${E.money(x.sale_price)}</b>` : ''}</div></div>`)}</div>`) : E.empty('package', 'Aucune pièce compatible au catalogue', canW ? 'Ajoutez des pièces et leurs compatibilités (ou importez un CSV) : elles apparaîtront ici. Les sources externes restent disponibles à gauche.' : 'Demandez au chef d’atelier d’enrichir le catalogue.')}
          ${history.length ? html`<div class="card" style="margin-top:14px"><div class="card-h"><h3>${icon('history', 17)} Déjà monté sur des véhicules identiques</h3><span class="small muted">Factures et interventions de l’atelier</span></div>
            ${history.map((h) => html`<div class="list-row"><span class="dotico ok">${icon('check', 15)}</span><div class="grow"><b>${h.name}</b><div class="small muted">${h.sku || ''} · ${h.uses} utilisation(s) sur ${h.vehicles} véhicule(s) · dernière le ${E.date(h.last_used)}</div></div>${h.in_catalog ? html`<span class="tag">au catalogue</span>` : ''}<span class="small ${h.stock_qty > 0 ? '' : 'muted'}">${h.stock_qty > 0 ? `${h.stock_qty} en stock` : 'rupture'}</span></div>`)}</div>` : ''}
        </div></div>`.s;
      if (dc && dc.corrected) vin.value = dc.normalized;
      const qa = $('#qadd', res); qa && qa.addEventListener('click', () => quickAdd(pf, run));
      const lv = $('#learnv', res); lv && lv.addEventListener('click', () => E.vmodelForm({ brand: pf.brand, model: pf.model, vin_prefix: dc.normalized.slice(0, 8), code_prefix: pf.model_code || '', engine_code: pf.engine_code || '', fuel: pf.fuel || '', year_from: pf.year || '', year_to: pf.year || '' }, () => { E.toast('Modèle mémorisé : les prochains VIN identiques seront reconnus'); run(); }));
      const pq = $('#pq', res); pq && pq.addEventListener('input', E.debounce(() => { q = pq.value.trim(); run(); }, 350));
      const sv = $('#savev', res); sv && sv.addEventListener('click', () => E.busy(sv, async () => { try { await E.api(`/api/vehicles/${pf.vehicle_id}`, { method: 'PUT', body: { model_code: (!pf.vehicle_has.model_code && dc.model_code) || undefined, engine_code: (!pf.vehicle_has.engine_code && dc.engine_code) || undefined } }); E.toast('Véhicule mis à jour'); run(); } catch (e) { E.error(e); } }));
      res.onclick = (e) => { const ep = e.target.closest('[data-epc]'); if (ep) { e.preventDefault(); E.openBeside(ep.dataset.epc); return; } if (e.target.closest('[data-qadd]')) { quickAdd(pf, run); return; } const c = e.target.closest('[data-cat]'); if (c) { cat = c.dataset.cat; run(); return; } const pc = e.target.closest('[data-part]'); if (pc) E.partView(+pc.dataset.part, { vehicle: veh, onChange: run }); };
    };
    $('#go', p).addEventListener('click', () => { vehicle = vin.value.trim() && vehicle && vehicle.vin !== vin.value.trim() ? null : vehicle; run(); });
    vin.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); vehicle = vehicle && vehicle.vin === vin.value.trim() ? vehicle : null; if (!vehicle) vl.setValue('', ''); run(); } });
    vl.addEventListener('pick', (e) => { vehicle = e.detail; vin.value = vehicle.vin || ''; run(); });
    if (r.query.vehicle) { try { const it = (await E.api(`/api/lookup/vehicles?id=${r.query.vehicle}`)).items[0]; if (it) { vehicle = it; vl.setValue(it.id, it.label); vin.value = it.vin || ''; run(); } } catch { /* */ } }
    else if (r.query.vin) { vin.value = r.query.vin; run(); }
    else setTimeout(() => vin.focus(), 80);
  }

  function catalogTab(p) {
    p.innerHTML = '<div id="ct"></div>';
    const T = E.table($('#ct', p), { endpoint: '/api/parts', export: true, searchPlaceholder: 'Référence, désignation, équivalence, SKU…', emptyIcon: 'package', emptyTitle: 'Catalogue vide', emptyText: 'Ajoutez vos pièces ou importez un fichier CSV fournisseur.',
      filters: [{ name: 'category', label: 'Toutes catégories', options: META.categories }],
      columns: [{ label: 'Pièce', render: (x) => html`<div class="cell-main"><span class="dotico">${icon('package', 16)}</span><div><b>${x.name}</b><small class="mono">${x.oem_ref}${x.part_brand ? ' · ' + x.part_brand : ''}</small></div></div>` },
        { label: 'Catégorie', render: (x) => x.category || '—' }, { label: 'Compatibilités', class: 'r', render: (x) => html`<b class="mono">${x.fitments_count}</b>` },
        { label: 'Équivalences', render: (x) => html`<span class="small muted">${x.crossrefs_text || '—'}</span>` },
        { label: 'Stock', class: 'r', render: (x) => (x.stock_item_id ? html`<span class="badge ${x.stock_qty > 0 ? 'b-ok' : 'b-danger'}">${x.stock_qty}</span>` : html`<span class="small muted">—</span>`) },
        { label: 'Prix', class: 'r', render: (x) => (x.sale_price ? E.money(x.sale_price) : '—') }],
      onRow: (x) => E.partView(x.id, { onChange: () => T.reload() }) });
  }

  function modelsTab(p) {
    const canW = E.can('parts.write');
    p.innerHTML = html`<div class="alert" style="margin-bottom:12px">${icon('info', 16)}<div class="small">Le décodeur reconnaît le constructeur et l’année des VIN (norme ISO 3779) et les codes modèle des numéros de châssis japonais. Chaque véhicule enregistré avec un VIN, un code modèle et un code moteur <b>apprend</b> son préfixe VIN au décodeur. Les entrées « base » sont des repères usuels : confirmez toujours sur la plaque constructeur.</div></div>
      ${canW ? html`<div style="display:flex;justify-content:flex-end;margin-bottom:10px"><button class="btn primary" id="nm">${icon('plus', 15)} Ajouter un modèle</button></div>` : ''}<div id="mt"></div>`.s;
    const T = E.table($('#mt', p), { endpoint: '/api/vmodels', export: true, per: 50, searchPlaceholder: 'Code, marque, modèle, moteur…', filters: [{ name: 'source', label: 'Toutes origines', options: [['base', 'Base intégrée'], ['atelier', 'Appris / atelier']] }],
      columns: [{ label: 'Code / préfixe', render: (x) => html`<b class="mono">${x.code_prefix || ''}</b>${x.vin_prefix ? html`<div class="small mono muted">VIN ${x.vin_prefix}…</div>` : ''}` }, { label: 'Véhicule', render: (x) => html`<b>${x.brand} ${x.model}</b><div class="small muted">${x.generation || ''}</div>` },
        { label: 'Moteur', render: (x) => html`<span class="mono">${x.engine_code || '—'}</span>` }, { label: 'Années', render: (x) => (x.year_from || x.year_to ? `${x.year_from || '…'} – ${x.year_to || '…'}` : '—') }, { label: 'Carburant', render: (x) => x.fuel || '—' },
        { label: 'Origine', render: (x) => html`<span class="badge ${x.source === 'atelier' ? 'b-orange' : 'b-muted'}">${x.source === 'atelier' ? 'Atelier' : 'Base'}</span>` }],
      onRow: canW ? (x) => E.vmodelForm(x, () => T.reload()) : null });
    const nm = $('#nm', p); nm && nm.addEventListener('click', () => E.vmodelForm({}, () => T.reload()));
  }

  /* ===================================================================== */
  /*  Intégrations : fiche véhicule (décodage VIN), détail du diagnostic   */
  /* ===================================================================== */
  E.vehicleForm = (v = {}, after) => {
    const m = E.form({
      title: v.id ? 'Modifier le véhicule' : 'Nouveau véhicule', values: v, after, width: 780,
      fields: [
        { name: 'client_id', label: 'Propriétaire', type: 'lookup', lookup: 'clients', req: true, placeholder: 'Rechercher un client…', wide: true },
        { name: 'vin', label: 'N° de châssis (VIN)', wide: true, placeholder: 'VIN 17 caractères ou KUN25-0123456', hint: 'Le décodage remplit automatiquement marque, année, code modèle et moteur quand ils sont connus.' },
        { name: 'brand', label: 'Marque', req: true }, { name: 'model', label: 'Modèle' },
        { name: 'plate', label: 'Immatriculation', req: true, placeholder: '1234 AB 08' }, { name: 'year', label: 'Année', type: 'number', min: 1950, max: 2100 },
        { name: 'model_code', label: 'Code modèle', placeholder: 'GUN126, KDJ150…' }, { name: 'engine_code', label: 'Code moteur', placeholder: '1GD-FTV, 2KD-FTV…' },
        { name: 'vtype', label: 'Type', placeholder: 'Berline, 4×4, camion…' }, { name: 'fuel', label: 'Carburant', type: 'select', options: ['Essence', 'Diesel', 'Hybride', 'Électrique', 'GPL'] },
        { name: 'color', label: 'Couleur' }, { name: 'mileage', label: 'Kilométrage actuel', type: 'number', min: 0 },
        { name: 'next_service_date', label: 'Prochain entretien (date)', type: 'date' }, { name: 'next_service_km', label: 'Prochain entretien (km)', type: 'number', min: 0 },
        { name: 'photo', label: 'Photo', type: 'photo' }, { name: 'notes', label: 'Notes', type: 'textarea' }],
      onSubmit: (d) => E.api(v.id ? `/api/vehicles/${v.id}` : '/api/vehicles', { method: v.id ? 'PUT' : 'POST', body: d }),
    });
    const vin = $('[name=vin]', m.body), wrap = vin.closest('.field');
    const out = document.createElement('div'); out.className = 'vin-dec small'; wrap.appendChild(out);
    const dec = E.debounce(async () => {
      const s = vin.value.trim(); if (s.length < 8) { out.innerHTML = ''; return; }
      try {
        const d = await E.api('/api/vin/decode?vin=' + encodeURIComponent(s));
        const set = (n, val) => { const i = $(`[name=${n}]`, m.body); if (i && val && !i.value) { i.value = val; i.classList.add('flash'); setTimeout(() => i.classList.remove('flash'), 1200); return true; } return false; };
        if (d.corrected) vin.value = d.normalized;
        const filled = [set('brand', d.brand && d.brand.replace(/\s*\(.*\)$/, '')) && 'marque', set('model', d.model) && 'modèle', set('year', d.year) && 'année', set('model_code', d.model_code) && 'code modèle', set('engine_code', d.engine_code) && 'moteur'].filter(Boolean);
        const fuel = $('[name=fuel]', m.body); if (d.fuel && fuel && !fuel.value) { fuel.value = d.fuel; filled.push('carburant'); }
        out.innerHTML = html`<span class="badge ${d.valid ? 'b-ok' : 'b-warn'}">${d.valid ? (d.kind === 'frame' ? 'N° de châssis reconnu' : 'VIN valide') : 'À vérifier'}</span> ${[d.brand, d.model, d.year, d.model_code, d.engine_code, d.online && d.online.displacement].filter(Boolean).join(' · ')}${d.online ? html` <span class="tag">en ligne</span>` : ''}${filled.length ? html` — <b>rempli : ${filled.join(', ')}</b>` : ''}${d.fleet && d.fleet.filter((x) => x.id !== v.id).length ? html`<div style="color:var(--danger)">${icon('warn', 12)} Ce numéro est déjà enregistré : ${d.fleet.filter((x) => x.id !== v.id).map((x) => x.plate).join(', ')}</div>` : ''}${d.warnings.length ? html`<div class="muted">${d.warnings[0]}</div>` : ''}`.s;
      } catch { out.innerHTML = ''; }
    }, 400);
    vin.addEventListener('input', dec); if (vin.value) dec();
    return m;
  };

  /* bloc « diagnostic avancé » dans le détail d'un diagnostic */
  E.advSummary = (d) => {
    const a = d.advanced && d.advanced.analysis; if (!a) return '';
    return html`<div class="adv-sum"><div class="ana-h">${ring(a.health, 96)}<div><div class="small muted strong" style="letter-spacing:.08em">DIAGNOSTIC AVANCÉ</div><span class="badge ${URG[a.urgency] || 'b-muted'}" style="margin:6px 0">${a.urgency_label}</span>
      <div class="small muted">${(a.systems || []).map((s) => `${s.label} ${s.score}`).join(' · ')}</div></div></div>
      ${a.causes && a.causes.length ? html`<div class="small" style="margin-top:8px"><b>Causes probables :</b> ${a.causes.slice(0, 3).map((c) => `${c.label} (${c.confidence} %)`).join(' · ')}</div>` : ''}
      ${d.advanced.parts && d.advanced.parts.length ? html`<div class="small" style="margin-top:4px"><b>Pièces proposées :</b> ${d.advanced.parts.map((p) => p.description).join(' · ')}</div>` : ''}</div>`;
  };
})();
