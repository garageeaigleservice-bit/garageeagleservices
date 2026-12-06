/* EAGLE SERVICES — graphiques SVG animés (sans dépendance) */
(function () {
  'use strict';
  const { html, raw, esc } = E;
  const PAL = ['var(--blue)', 'var(--orange)', 'var(--ok)', '#7c5cf0', 'var(--navy-3)', 'var(--faint)'];
  E.PAL = PAL;
  let tip;
  const showTip = (e, h) => { tip = tip || Object.assign(document.body.appendChild(document.createElement('div')), { className: 'tip' }); tip.innerHTML = h; tip.classList.add('on'); const w = tip.offsetWidth; tip.style.left = Math.min(e.clientX + 14, innerWidth - w - 10) + 'px'; tip.style.top = e.clientY + 16 + 'px'; };
  const hideTip = () => tip && tip.classList.remove('on');
  const niceMax = (m) => { if (m <= 0) return 10; const p = Math.pow(10, Math.floor(Math.log10(m))); const f = m / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p; };
  const short = (v) => (v >= 1e6 ? (v / 1e6).toFixed(1).replace('.0', '') + ' M' : v >= 1e3 ? (v / 1e3).toFixed(1).replace('.0', '') + ' k' : String(Math.round(v)));
  const monthLabel = (s) => { const m = /^(\d{4})-(\d{2})$/.exec(s); return m ? ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'][+m[2] - 1] : s; };
  E.monthLabel = monthLabel;

  function frame(el, h, pad) {
    const w = Math.max(el.clientWidth || 600, 260);
    return { w, h, pad, iw: w - pad.l - pad.r, ih: h - pad.t - pad.b };
  }
  function bind(el, tipFn, n, F) {
    el.querySelectorAll('[data-i]').forEach((r) => {
      r.addEventListener('mousemove', (e) => showTip(e, tipFn(+r.dataset.i)));
      r.addEventListener('mouseleave', hideTip);
    });
  }

  /* courbe / aire */
  E.lineChart = (el, { labels, series, height = 260, fmt = (v) => E.money(v, false), area = true, labelFmt = monthLabel }) => {
    const F = frame(el, height, { l: 44, r: 12, t: 12, b: 28 }), uid = 'c' + Math.random().toString(36).slice(2, 7);
    const all = series.flatMap((s) => s.values), max = niceMax(Math.max(...all, 1));
    const x = (i) => F.pad.l + (labels.length < 2 ? F.iw / 2 : (F.iw * i) / (labels.length - 1));
    const y = (v) => F.pad.t + F.ih - (F.ih * v) / max;
    const grid = [0, 1, 2, 3, 4].map((k) => { const v = (max * k) / 4; return `<line class="grid-l" x1="${F.pad.l}" x2="${F.w - F.pad.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${F.pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${short(v)}</text>`; }).join('');
    const step = Math.ceil(labels.length / Math.max(Math.floor(F.iw / 56), 1));
    const xl = labels.map((l, i) => (i % step === 0 ? `<text x="${x(i)}" y="${F.h - 8}" text-anchor="middle">${esc(labelFmt(l))}</text>` : '')).join('');
    const smooth = (pts) => pts.map((p, i) => { if (!i) return `M${p[0]},${p[1]}`; const q = pts[i - 1], cx = (q[0] + p[0]) / 2; return `C${cx},${q[1]} ${cx},${p[1]} ${p[0]},${p[1]}`; }).join(' ');
    const paths = series.map((s, k) => {
      const pts = s.values.map((v, i) => [x(i), y(v)]), d = smooth(pts), col = s.color || PAL[k];
      const ar = area ? `<path d="${d} L${x(labels.length - 1)},${y(0)} L${x(0)},${y(0)} Z" fill="url(#g${k}${uid})" class="fade" opacity=".9"/>` : '';
      const len = Math.ceil(pts.reduce((a, p, i) => a + (i ? Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) * 1.15 : 0), 0)) + 20;
      return `<defs><linearGradient id="g${k}${uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".28"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>${ar}<path d="${d}" fill="none" stroke="${col}" stroke-width="2.6" stroke-linecap="round" class="draw" style="--len:${len}"/>`;
    }).join('');
    const hits = labels.map((l, i) => `<rect data-i="${i}" x="${x(i) - F.iw / labels.length / 2}" y="${F.pad.t}" width="${F.iw / labels.length}" height="${F.ih}" fill="transparent"/>`).join('');
    el.innerHTML = `<svg class="chart" viewBox="0 0 ${F.w} ${F.h}" role="img">${grid}${xl}${paths}${hits}</svg><div class="legend" style="margin-top:6px">${series.map((s, k) => `<span><i style="background:${s.color || PAL[k]}"></i>${esc(s.name)}</span>`).join('')}</div>`;
    bind(el, (i) => `<b>${esc(labelFmt(labels[i]))}</b><br>` + series.map((s, k) => `<span style="color:${s.color || PAL[k]}">●</span> ${esc(s.name)} : ${esc(fmt(s.values[i]))}`).join('<br>'), labels.length);
  };

  /* barres groupées */
  E.barChart = (el, { labels, series, height = 260, fmt = (v) => E.money(v, false), labelFmt = monthLabel }) => {
    const F = frame(el, height, { l: 44, r: 8, t: 12, b: 28 });
    const max = niceMax(Math.max(...series.flatMap((s) => s.values), 1));
    const y = (v) => F.pad.t + F.ih - (F.ih * v) / max;
    const gw = F.iw / labels.length, bw = Math.min(26, (gw * 0.7) / series.length);
    const grid = [0, 1, 2, 3, 4].map((k) => { const v = (max * k) / 4; return `<line class="grid-l" x1="${F.pad.l}" x2="${F.w - F.pad.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${F.pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${short(v)}</text>`; }).join('');
    const step = Math.ceil(labels.length / Math.max(Math.floor(F.iw / 50), 1));
    const bars = labels.map((l, i) => series.map((s, k) => { const v = s.values[i], bx = F.pad.l + gw * i + gw / 2 - (bw * series.length) / 2 + bw * k, hh = Math.max(F.ih - (y(v) - F.pad.t), v > 0 ? 2 : 0); return `<rect class="bar" style="--i:${i}" x="${bx + 1}" y="${F.pad.t + F.ih - hh}" width="${bw - 2}" height="${hh}" rx="4" fill="${s.color || PAL[k]}"/>`; }).join('') + (i % step === 0 ? `<text x="${F.pad.l + gw * i + gw / 2}" y="${F.h - 8}" text-anchor="middle">${esc(labelFmt(l))}</text>` : '') + `<rect data-i="${i}" x="${F.pad.l + gw * i}" y="${F.pad.t}" width="${gw}" height="${F.ih}" fill="transparent"/>`).join('');
    el.innerHTML = `<svg class="chart" viewBox="0 0 ${F.w} ${F.h}" role="img">${grid}${bars}</svg><div class="legend" style="margin-top:6px">${series.map((s, k) => `<span><i style="background:${s.color || PAL[k]}"></i>${esc(s.name)}</span>`).join('')}</div>`;
    bind(el, (i) => `<b>${esc(labelFmt(labels[i]))}</b><br>` + series.map((s, k) => `<span style="color:${s.color || PAL[k]}">●</span> ${esc(s.name)} : ${esc(fmt(s.values[i]))}`).join('<br>'), labels.length);
  };

  /* anneau */
  E.donut = (el, { items, center, size = 170, fmt = (v) => E.int(v) }) => {
    const tot = items.reduce((a, b) => a + b.value, 0);
    if (!tot) { el.innerHTML = '<div class="empty" style="padding:30px">Aucune donnée sur la période</div>'; return; }
    const R = size / 2 - 14, C = 2 * Math.PI * R; let acc = 0;
    const seg = items.map((it, i) => { const len = (it.value / tot) * C, o = -acc; acc += len; return `<circle class="seg" data-i="${i}" style="--len:${Math.max(len - 3, 0.1)};--i:${i}" cx="${size / 2}" cy="${size / 2}" r="${R}" fill="none" stroke="${it.color || PAL[i % PAL.length]}" stroke-width="22" stroke-dashoffset="${o}" transform="rotate(-90 ${size / 2} ${size / 2})"/>`; }).join('');
    el.innerHTML = `<div style="display:flex;gap:20px;align-items:center;flex-wrap:wrap;justify-content:center"><svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" class="chart"><circle cx="${size / 2}" cy="${size / 2}" r="${R}" fill="none" stroke="var(--surface-2)" stroke-width="22"/>${seg}${center ? `<text x="50%" y="48%" text-anchor="middle" style="font-size:22px;font-weight:800;fill:var(--text)">${esc(center.value)}</text><text x="50%" y="61%" text-anchor="middle" style="font-size:11px">${esc(center.label)}</text>` : ''}</svg>
    <div class="legend" style="flex-direction:column;gap:7px;min-width:150px">${items.map((it, i) => `<span data-i="${i}" style="display:flex;align-items:center;gap:6px"><i style="background:${it.color || PAL[i % PAL.length]}"></i><span style="color:var(--text)">${esc(it.label)}</span><b style="margin-left:auto;color:var(--text);padding-left:10px">${esc(fmt(it.value))}</b></span>`).join('')}</div></div>`;
    bind(el, (i) => `<b>${esc(items[i].label)}</b><br>${esc(fmt(items[i].value))} (${Math.round((items[i].value / tot) * 100)} %)`, items.length);
  };

  /* mini-courbe */
  E.spark = (el, values, color = 'var(--blue)') => {
    const w = 120, h = 34, max = Math.max(...values, 1), pts = values.map((v, i) => [(w * i) / Math.max(values.length - 1, 1), h - 3 - ((h - 6) * v) / max]);
    el.innerHTML = `<svg width="${w}" height="${h}" class="chart"><path d="${pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ')}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" class="draw" style="--len:260"/></svg>`;
  };

  /* barres horizontales (classements) */
  E.hbars = (items, fmt = (v) => E.money(v, false)) => {
    const max = Math.max(...items.map((i) => i.value), 1);
    return html`${items.map((it, i) => html`<div style="margin:10px 0"><div style="display:flex;justify-content:space-between;gap:10px"><span>${it.label}</span><b class="mono">${fmt(it.value)}</b></div><div class="progress" style="margin-top:5px"><i style="width:${(it.value / max) * 100}%;background:${it.color || PAL[i % PAL.length]};animation-delay:${i * 90}ms"></i></div></div>`)}`;
  };
})();
