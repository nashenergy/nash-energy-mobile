/* day.js - Production page, top: one production day (06:00 to next day 06:00, all customers), like the two
   6:10 AM daily mails. 1) Output so far, hour by hour: one line per stage adding up, the plan dashed, and under
   every hour the OK in the hour and the total so far. 2) Hour by hour: OK and minutes lost, loss codes on tap.
   Uses $, pad, esc, iso from app.js. */

const DAY = {sel: 'today', mode: 'h', lmode: 1, data: null, pick: null, sig: ''};
const NS = 'http://www.w3.org/2000/svg';
const COLW = 42, GH = 210, TOP = 10, BOT = 22;

function prodDay(off) {             /* the production day running now (before 6 AM it is still yesterday's) */
  const d = new Date(); d.setHours(d.getHours() - 6); d.setDate(d.getDate() - off); return iso(d);
}
function selDate() { return DAY.sel == 'today' ? prodDay(0) : DAY.sel == 'yesterday' ? prodDay(1) : DAY.pick }
const fmtDay = s => new Date(s + 'T12:00').toLocaleDateString('en-GB', {weekday: 'short', day: 'numeric', month: 'short', year: 'numeric'});
const hm = m => m >= 60 ? `${Math.floor(m / 60)} h ${pad(m % 60)}` : `${m}`;

/* ---------- loading ---------- */
/* A message in place of the graph and the table. The graph's own boxes are only hidden, never removed. */
function dayMsg(text) {
  $('#dmsg').hidden = !text; $('#dmsg').textContent = text || '';
  $('#dayg').hidden = !!text;
  if (text) { $('#dayl').innerHTML = ''; $('#lflag').innerHTML = '' }
}

async function loadDay(force) {
  const ds = selDate();
  if (!ds) return;
  let res, d;
  try {
    res = await fetch('/api/day?' + new URLSearchParams({date: ds}), {cache: 'no-store'});
  } catch (err) { dayMsg('Cannot reach the app. Check your internet connection.'); return }
  try { d = await res.json() } catch (err) { d = {} }
  if (res.status == 404) { dayMsg('The server on Render is still the old version. Upload the new main.py to GitHub (into the mobile folder).'); return }
  if (!res.ok) { dayMsg(`Could not load the day (${d.detail || 'HTTP ' + res.status}).`); return }
  if (!d.ready) { dayMsg('Nothing to show yet.'); return }
  $('#dpick').min = d.first_day; $('#dpick').max = d.last_day;
  const sig = JSON.stringify([d.ok, d.plan_day, d.now_i, d.loss, ds]);
  DAY.data = d;
  if (force || sig != DAY.sig || !$('#dmsg').hidden) {
    DAY.sig = sig;
    try { dayMsg(''); drawDay() } catch (err) { dayMsg(`Could not draw the day (${err.message}).`) }
  }
}

/* ---------- the graph and the numbers under it ---------- */
function drawDay() {
  const d = DAY.data, n = d.now_i, last = Math.min(23, n);       /* last hour that has numbers (n = running hour) */
  const st = d.stages, H = d.hours;
  $('#dperiod').textContent = `${fmtDay(d.date)}, 06:00 to next day 06:00` + (n >= 0 && n < 24 ? ' · running now' : '') + ' · all customers';
  document.querySelectorAll('#daychips [data-d]').forEach(b => b.classList.toggle('on', b.dataset.d == DAY.sel));
  document.querySelectorAll('#gmode [data-m]').forEach(b => b.classList.toggle('on', b.dataset.m == DAY.mode));
  if (n < 0) { dayMsg('This day has not started yet.'); return }
  const cum = {}, inh = {};
  for (const s of st) {
    let a = 0;
    inh[s.key] = d.ok[s.key].map((v, i) => i <= last ? v : null);
    cum[s.key] = d.ok[s.key].map((v, i) => i <= last ? (a += v) : null);
  }
  const plans = st.map(s => d.plan_day[s.key] || 0), same = plans.every(p => p == plans[0]);
  const pc = (k, i) => Math.round(d.plan_day[k] * (i + 1) / 24);
  const top = Math.max(1, ...st.map(s => Math.max(cum[s.key][last] || 0, d.plan_day[s.key] || 0)));
  const ticks = niceTicks(top), ymax = ticks[ticks.length - 1];

  const box = $('#gscroll'), avail = box.clientWidth || 300;
  const cw = DAY.mode == 'h' ? COLW : Math.max(10, Math.floor(avail / 24)), W = cw * 24;
  const y = v => TOP + (GH - TOP - BOT) * (1 - v / ymax), x = i => i * cw + cw / 2;

  /* left: fixed y labels and row names */
  let lab = `<svg width="44" height="${GH}" class="yax">` + ticks.map(t => `<text x="40" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join('') + '</svg>';
  /* right: the scrolling graph */
  let g = `<svg width="${W}" height="${GH}" class="gsvg">`;
  g += ticks.map(t => `<line x1="0" x2="${W}" y1="${y(t)}" y2="${y(t)}" class="grid"/>`).join('');
  if (n < 24) g += `<rect x="${n * cw}" y="${TOP}" width="${cw}" height="${GH - TOP - BOT}" class="nowcol"/>`;
  const pts = arr => arr.map((v, i) => `${x(i)},${y(v)}`).join(' ');
  if (same) g += `<polyline points="${pts(H.map((_, i) => pc(st[0].key, i)))}" class="plan"/>`;
  else for (const s of st) g += `<polyline points="${pts(H.map((_, i) => pc(s.key, i)))}" class="plan" style="stroke:${s.color};opacity:.55"/>`;
  for (const s of st) {
    const c = cum[s.key].slice(0, last + 1);
    g += `<polyline points="${pts(c)}" class="act" style="stroke:${s.color}"/>`;
    g += c.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="${DAY.mode == 'h' ? 3.2 : 2}" fill="${s.color}"${i == n ? ' class="pulse"' : ''}/>`).join('');
  }
  g += H.map((h, i) => (DAY.mode == 'h' || i % 2 == 0) ? `<text x="${x(i)}" y="${GH - 6}" text-anchor="middle" class="hx">${h}</text>` : '').join('');
  g += H.map((_, i) => `<rect x="${i * cw}" y="0" width="${cw}" height="${GH}" fill="transparent" data-i="${i}"/>`).join('');
  g += '</svg>';

  /* numbers under every hour (hour-by-hour mode only) */
  let nums = '';
  if (DAY.mode == 'h') {
    const row = (vals, color, grey) => `<div class="nrow">` + vals.map((v, i) =>
      `<div style="width:${cw}px;color:${i == n && grey ? 'var(--steel)' : color}">${v ?? ''}</div>`).join('') + '</div>';
    for (const [title, src] of [['In the hour', inh], ['Total so far', cum]]) {
      lab += `<div class="nsec">${title}</div>` + st.map(s => `<div class="nlab" style="color:${s.color}">${esc(short(d, s))}</div>`).join('');
      nums += `<div class="nsec"></div>` + st.map(s => row(src[s.key], s.color, true)).join('');
    }
    if (same) { lab += `<div class="nsec">Plan so far</div><div class="nlab">Plan</div>`; nums += `<div class="nsec"></div>` + row(H.map((_, i) => pc(st[0].key, i)), 'var(--steel)') }
    else { lab += `<div class="nsec">Plan so far</div>` + st.map(s => `<div class="nlab" style="color:${s.color}">${esc(short(d, s))}</div>`).join('');
           nums += `<div class="nsec"></div>` + st.map(s => row(H.map((_, i) => pc(s.key, i)), s.color)).join('') }
  }
  $('#glab').innerHTML = lab;
  $('#ginner').style.width = W + 'px';
  $('#ginner').innerHTML = g + nums;
  $('#dlegend').innerHTML = st.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('') +
    `<span><i class="dash"></i>Plan${same ? '' : ' (per stage)'}</span>`;
  const so = st.map(s => `${esc(short(d, s))} ${cum[s.key][last] ?? 0}`).join(' · ');
  $('#ginfo').innerHTML = `So far: ${so}` + (same ? ` · plan ${pc(st[0].key, last)}` : '') +
    `<br><span class="muted">${DAY.mode == 'h' ? 'Swipe sideways for every hour. Tap an hour for its numbers.' : 'Tap an hour for its numbers. Choose "Hour by hour" to see the numbers under each hour.'}</span>`;
  $('#ginner').querySelectorAll('rect[data-i]').forEach(r => r.addEventListener('click', () => {
    const i = +r.dataset.i;
    if (i > last) { $('#ginfo').textContent = `${H[i]}:00 – not reached yet.`; return }
    $('#ginfo').innerHTML = `<b>${H[i]}:00 – ${H[(i + 1) % 24]}:00</b>${i == n ? ' (running)' : ''}<br>` +
      st.map(s => `<span style="color:${s.color}">${esc(short(d, s))}</span> +${inh[s.key][i]} = ${cum[s.key][i]}`).join(' · ') +
      (same ? ` · plan ${pc(st[0].key, i)}` : '');
  }));
  if (DAY.mode == 'h' && DAY.scrollFor != d.date + DAY.mode) {     /* open at the hour running now */
    DAY.scrollFor = d.date + DAY.mode;
    box.scrollLeft = Math.max(0, (last - 4) * cw);
  }
  drawLoss(d, inh, last);
}
const short = (d, s) => d.loss?.rows?.[s.key]?.short || s.name;

function niceTicks(top) {
  const raw = top / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p, out = [];
  for (let v = 0; v <= top + step * 0.999; v += step) out.push(Math.round(v));
  return out.length < 2 ? [0, Math.ceil(top)] : out;
}

/* ---------- hour by hour: OK and minutes lost ---------- */
function drawLoss(d, inh, last) {
  const L = d.loss, st = d.stages, n = d.now_i, H = d.hours;
  document.querySelectorAll('#lmode [data-l]').forEach(b => b.classList.toggle('on', +b.dataset.l == DAY.lmode));
  if (!L) { $('#dayl').innerHTML = '<div class="note">Minutes lost need the new app.py on the master PC.</div>'; $('#lflag').innerHTML = ''; return }
  $('#lflag').innerHTML = L.incomplete ? '<span class="flag wait">Loss codes may not be filled in yet</span>' : '<span class="flag done">Complete</span>';
  const step = DAY.lmode, rows = [];
  for (let a = 0; a <= last; a += step) rows.push([a, Math.min(a + step, 24)]);
  let h = `<table class="lt"><tr><th class="hcol">Hour</th>` + st.map(s => `<th style="color:${s.color}">${esc(short(d, s))}</th>`).join('') + '</tr>';
  const tot = st.map(() => [0, 0]);
  for (const [a, b] of rows) {
    const run = b > n;                                   /* the block holds the hour running now */
    h += `<tr class="r" data-a="${a}" data-b="${b}"><td class="hcol">${H[a]}–${H[b % 24]}${run ? '<br><em>now</em>' : ''}</td>`;
    st.forEach((s, k) => {
      const R = L.rows[s.key], made = inh[s.key].slice(a, b).reduce((x, v) => x + (v || 0), 0);
      const full = Math.max(0, Math.min(b, n) - a);      /* finished hours in this row */
      const doneMade = inh[s.key].slice(a, a + full).reduce((x, v) => x + (v || 0), 0);
      /* the mail's rule for the row: hours x 60 - OK x 60 / Jobs per hour, never below 0 */
      const mins = (L.planned && R.jph > 0 && full) ? Math.max(0, Math.round(full * 60 - doneMade * 60 / R.jph)) : null;
      tot[k][0] += made; tot[k][1] += mins || 0;
      const cls = full == 0 ? 'run' : mins == null ? 'np' : mins > 0 ? 'bad' : 'good';
      const codes = new Set(); for (let i = a; i < b; i++) R.cells[i].codes.forEach(c => codes.add(c));
      h += `<td class="${cls}"><b>${made}</b><small>${full == 0 ? 'running' : mins == null ? '–' : hm(mins) + ' min'}${codes.size ? ' · ' + codes.size + '✎' : ''}</small></td>`;
    });
    h += '</tr>';
  }
  h += `<tr class="tot"><td class="hcol">Total</td>` + tot.map(([m, l]) => `<td><b>${m}</b><small>${L.planned ? hm(l) + ' min' : '–'}</small></td>`).join('') + '</tr></table>';
  let note = L.planned ? '' : '<div class="note">No plan for this day, so no loss is counted.</div>';
  $('#dayl').innerHTML = note + h + `<div class="linfo muted" id="linfo">Big number = OK made. Small = minutes lost (✎ = loss codes entered). Tap a row to see its loss codes.</div>`;
  $('#dayl').querySelectorAll('tr.r').forEach(tr => tr.addEventListener('click', () => {
    $('#dayl').querySelectorAll('tr.sel').forEach(x => x.classList.remove('sel')); tr.classList.add('sel');
    const a = +tr.dataset.a, b = +tr.dataset.b, parts = [];
    for (const s of st) {
      const set = new Set(); for (let i = a; i < b; i++) L.rows[s.key].cells[i].codes.forEach(c => set.add(c));
      if (set.size) parts.push(`<b style="color:${s.color}">${esc(short(d, s))}</b>: ` +
        [...set].map(c => `${esc(c)}${L.codes[c] ? ' ' + esc(L.codes[c].loss) + (L.codes[c].owner ? ' (' + esc(L.codes[c].owner) + ')' : '') : ''}`).join(', '));
    }
    $('#linfo').innerHTML = `<b>${H[a]}:00 – ${H[b % 24]}:00</b><br>` + (parts.length ? parts.join('<br>') : 'No loss codes entered for this time.');
  }));
}

/* ---------- controls ---------- */
$('#daychips').addEventListener('click', e => {
  const b = e.target.closest('[data-d]'); if (!b) return;
  DAY.sel = b.dataset.d; $('#dpick').value = ''; DAY.scrollFor = ''; loadDay(true);
});
$('#dpick').addEventListener('change', () => {
  if (!$('#dpick').value) return;
  DAY.sel = 'pick'; DAY.pick = $('#dpick').value; DAY.scrollFor = '';
  document.querySelectorAll('#daychips [data-d]').forEach(b => b.classList.remove('on'));
  loadDay(true);
});
$('#gmode').addEventListener('click', e => { const b = e.target.closest('[data-m]'); if (b && DAY.data) { DAY.mode = b.dataset.m; DAY.scrollFor = ''; drawDay() } });
$('#lmode').addEventListener('click', e => { const b = e.target.closest('[data-l]'); if (b && DAY.data) { DAY.lmode = +b.dataset.l; drawDay() } });
window.addEventListener('resize', () => { if (DAY.data && DAY.mode == 'f') drawDay() });
