/* day.js - Production page, top: one production day (06:00 to next day 06:00, all customers), like the two
   6:10 AM daily mails. 1) Output so far, hour by hour: one line per stage adding up, the plan dashed, and under
   every hour the OK in the hour and the total so far. (The Daily Loss Report is in lossreport.js.)
   Uses $, pad, esc, iso from app.js. */

const DAY = {sel: 'today', mode: 'h', data: null, pick: null, sig: '', seq: 0};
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
}

document.addEventListener('plant', () => { DAY.seq++; DAY.sig = ''; DAY.data = null; DAY.scrollFor = ''; $('#dlegend').innerHTML = ''; dayMsg('Loading…') });

async function loadDay(force) {
  const ds = selDate();
  if (!ds) return;
  $('#dperiod').textContent = `${fmtDay(ds)}, 06:00 to next day 06:00 · all customers`;    /* the chosen day, even before data comes */
  document.querySelectorAll('#daychips [data-d]').forEach(b => b.classList.toggle('on', b.dataset.d == DAY.sel));
  const my = ++DAY.seq;
  let res, d;
  try {
    res = await fetch('/api/day?' + new URLSearchParams({date: ds, line: LINE}), {cache: 'no-store'});
  } catch (err) { if (my == DAY.seq) dayMsg('Cannot reach the app. Check your internet connection.'); return }
  try { d = await res.json() } catch (err) { d = {} }
  if (my != DAY.seq) return;
  if (res.status == 404) { dayMsg('The server on Render is still the old version. Upload the new main.py to GitHub (into the mobile folder).'); return }
  if (!res.ok) { dayMsg(`Could not load the day (${d.detail || 'HTTP ' + res.status}).`); return }
  if (!d.ready) { dayMsg('Nothing to show yet.'); return }
  $('#dpick').min = d.first_day; $('#dpick').max = d.last_day;
  const sig = JSON.stringify([d.ok, d.plan_day, d.now_i, ds]);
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
}
const short = (d, s) => s.short || s.name;

function niceTicks(top) {
  const raw = top / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p, out = [];
  for (let v = 0; v <= top + step * 0.999; v += step) out.push(Math.round(v));
  return out.length < 2 ? [0, Math.ceil(top)] : out;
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
window.addEventListener('resize', () => { if (DAY.data && DAY.mode == 'f') drawDay() });
