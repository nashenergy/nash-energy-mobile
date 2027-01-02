/* app.js - Nash Energy mobile app: icon pages, "Coming soon" pages, the chosen plant, and Production
   (Stage | OK | NG | Total / Planned | Efficiency | Reaction, like the dashboard's Home), refreshed every 5 minutes. */

const $ = s => document.querySelector(s);
const pad = n => String(n).padStart(2, '0');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const hkey = d => `${iso(d)}T${pad(d.getHours())}`;
const day0 = d => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x };
/* 6 AM of the production day d is in (a day runs 6 AM to the next 6 AM: before 6 AM it is still yesterday's day) */
const pday0 = d => { const x = day0(addH(d, -6)); x.setHours(6); return x };
const addH =(d, h) => { const x = new Date(d); x.setHours(x.getHours() + h); return x };
const nextHour = () => { const x = new Date(); x.setMinutes(0, 0, 0); return addH(x, 1) };
const REFRESH_MS = 5 * 60 * 1000;

/* ---------- plants: Pack 1 sends its own numbers; Pack 2 and Pack 3 Noida upload Excel files (upload.js) ---------- */
const PLANTS = {pack1: 'Pack 1', pack2: 'Pack 2', noida: 'Pack 3 Noida'};
let LINE = 'pack1';
const manual = () => LINE != 'pack1';
const lkey = k => manual() ? `${k}:${LINE}` : k;          /* what is remembered, per plant */
function uploadedText(d) {
  const t = new Date(d.uploaded);
  return `Last upload <b>${esc(t.toLocaleDateString('en-GB', {day: 'numeric', month: 'short'}))}, ${esc(t.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'}))}</b> (${ago(d.age_s)}).`;
}
const noData = () => manual() ? `<b>No data yet.</b> Nothing has been uploaded for ${PLANTS[LINE]}. Use Upload data.`
  : '<b>No data yet.</b> The master PC has not sent any numbers to this app yet.';

/* ---------- pages ---------- */
const ROUTES = {
  '':     {page: 'home', up: null, title: 'NASH ENERGY'},
  'cell': {page: 'soon', up: '',   title: 'Cell', name: 'Cell'},
  'aftersales': {page: 'tk', up: '', title: 'Aftersales'},
  'users': {page: 'users', up: '', title: 'Users and passwords'},
};
let ME = null;                          /* the signed-in ID and what it may do (auth.js, from the server) */
function allowed(k) {
  const r = ROUTES[k];
  if (!ME) return false;
  if (k == '' || k == 'cell') return true;        /* Cell (Coming soon) is shown to every ID */
  if (k == 'users') return ME.admin;
  if (k == 'aftersales') return !!ME.tickets;
  if (r.line) return (r.page == 'up' ? ME.upload : ME.view).includes(r.line);
  return ME.pages.includes(k);
}
for (const [k, n] of Object.entries(PLANTS)) {
  ROUTES[k] = {page: 'line', up: '', title: n, line: k};
  for (const [sub, page, label] of [['production', 'prod', 'Production'], ['wip', 'wip', 'WIP'], ['quality', 'qc', 'Quality'], ['upload', 'up', 'Upload data']])
    if (k != 'pack1' || page != 'up') ROUTES[`${k}/${sub}`] = {page, up: k, title: `${n} · ${label}`, line: k};
}
const here = () => { const k = location.hash.replace(/^#\/?/, ''); return k in ROUTES && allowed(k) ? k : '' };
const page = () => ME ? ROUTES[here()].page : 'login';

function route() {
  const r = ME ? ROUTES[here()] : {page: 'login', up: null, title: 'NASH ENERGY'};
  if (r.line && r.line != LINE) { LINE = r.line; document.dispatchEvent(new Event('plant')) }   /* each script clears its page */
  for (const p of ['home', 'line', 'soon', 'prod', 'qc', 'wip', 'up', 'users', 'tk', 'login']) $('#p-' + p).hidden = p != r.page;
  if (r.page == 'line') {
    $('#line-name').textContent = r.title;
    document.querySelectorAll('#p-line [data-sub]').forEach(a => a.href = `#/${LINE}/${a.dataset.sub}`);
    $('#uptile').hidden = !ME.upload.includes(LINE);
  }
  if (r.page == 'home') document.querySelectorAll('#p-home [data-go]').forEach(a => a.hidden = !allowed(a.dataset.go));
  $('#signout').hidden = !ME;
  if (r.page == 'soon') $('#soon-name').textContent = r.name;
  $('#title').textContent = r.title;
  document.title = r.up === null ? 'Nash Energy' : 'Nash Energy · ' + r.title;
  $('#back').hidden = r.up === null;
  $('#reload').hidden = !['prod', 'qc', 'wip', 'tk'].includes(r.page);
  document.body.classList.toggle('wide', r.page == 'tk');
  window.scrollTo(0, 0);
  if (r.page == 'prod') load(true);
  if (r.page == 'qc' && window.loadQC) loadQC(true);                 /* Pack 1 > Quality (qc.js) */
  if (r.page == 'wip' && window.loadWip) loadWip(true);              /* Pack 1 > WIP (wip.js) */
  if (r.page == 'up' && window.loadUp) loadUp();                     /* Upload data (upload.js) */
  if (r.page == 'users' && window.loadUsers) loadUsers();             /* Users and passwords (auth.js) */
  if (r.page == 'tk' && window.loadTickets) loadTickets();            /* Aftersales tickets (aftersales.js) */
}
$('#back').addEventListener('click', () => { const up = ROUTES[here()].up; location.hash = up ? '#/' + up : '#/' });
window.addEventListener('hashchange', route);

/* ---------- filter: whole hours, end not included ---------- */
let preset = 'today';                   /* today / yesterday / 7d / A / B / C, or '' once changed by hand */
const HOURS = [...Array(24).keys()];
for (const id of ['#sh', '#eh']) $(id).innerHTML = HOURS.map(h => `<option value="${h}">${pad(h)}:00</option>`).join('');
$('#cust').value = 'all';

function setRange(s, e) {
  $('#sd').value = iso(s); $('#sh').value = s.getHours();
  $('#ed').value = iso(e); $('#eh').value = e.getHours();
}
function readRange() {
  const sd = $('#sd').value, ed = $('#ed').value;
  if (!sd || !ed) return null;
  const s = new Date(sd + 'T00:00'), e = new Date(ed + 'T00:00');
  s.setHours(+$('#sh').value); e.setHours(+$('#eh').value);
  return [s, e];
}
function applyPreset(k) {
  preset = k;
  const t = pday0(new Date());
  if (k == 'today') setRange(t, nextHour());
  else if (k == 'yesterday') setRange(addH(t, -24), t);
  else if (k == '7d') setRange(addH(t, -24 * 6), nextHour());
  else {                                 /* a shift on the date in From */
    const d = day0(readRange()?.[0] || t), [a, b] = {A: [6, 14], B: [14, 22], C: [22, 30]}[k];
    setRange(addH(d, a), addH(d, b));
  }
  markPreset();
}
const markPreset = () => document.querySelectorAll('[data-q]').forEach(b => b.classList.toggle('on', b.dataset.q == preset));

document.querySelector('#p-prod .filter').addEventListener('click', e => {
  const b = e.target.closest('[data-q]'); if (!b) return;
  applyPreset(b.dataset.q); load(true);
});
for (const id of ['#sd', '#sh', '#ed', '#eh']) $(id).addEventListener('change', () => { preset = ''; markPreset(); load(true) });
$('#cust').addEventListener('change', () => { localStorage.setItem(lkey('cust'), $('#cust').value); load(true) });

/* ---------- loading and drawing ---------- */
let seq = 0, lastSig = '';              /* seq: only the answer to the newest request is shown */
document.addEventListener('plant', () => {
  seq++; lastSig = ''; $('#cust').innerHTML = '<option value="all">All customers</option>'; $('#cust').dataset.sig = '';
  $('#when').textContent = ''; $('#hcust').textContent = 'All customers';
  for (const id of ['#stages', '#notes', '#fresh']) $(id).innerHTML = '';
  $('#fresh').className = 'fresh'; $('#hmodel').textContent = '-';
});

function reaction(p) {
  if (p == null) return {e: '', t: 'No plan for these dates', c: ''};
  if (p >= 100) return {e: '🏆', t: 'Target met', c: 's100'};
  if (p >= 90) return {e: '😀', t: 'Very close', c: 's100'};
  if (p >= 75) return {e: '🙂', t: 'Good', c: 's75'};
  if (p >= 50) return {e: '😐', t: 'Behind plan', c: 's50'};
  return {e: '😟', t: 'Far behind plan', c: 's0'};
}
const DAYF = {weekday: 'short', day: 'numeric', month: 'short'};
function whenText(s, e) {
  const lab = d => d.toLocaleDateString('en-GB', DAYF), hh = d => `${pad(d.getHours())}:00`;
  const endH = e.getHours() == 0 ? '24:00' : hh(e), endD = e.getHours() == 0 ? addH(e, -24) : e;
  return iso(s) == iso(endD) ? `${lab(s)} · ${hh(s)} – ${endH}` : `${lab(s)} ${hh(s)} – ${lab(endD)} ${endH}`;
}
function ago(sec) {
  if (sec < 90) return 'just now';
  const m = Math.round(sec / 60); if (m < 90) return m + ' min ago';
  const h = Math.round(m / 60); return h < 48 ? h + ' h ago' : Math.round(h / 24) + ' days ago';
}
function fresh(d) {
  const f = $('#fresh');
  if (!d.ready) { f.className = 'fresh none'; f.innerHTML = noData(); return }
  if (d.manual) { f.className = 'fresh'; f.innerHTML = uploadedText(d); return }
  const t = new Date(d.made), at = t.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'}) + (iso(t) == iso(new Date()) ? '' : ' on ' + t.toLocaleDateString('en-GB', {day: 'numeric', month: 'short'}));
  f.className = 'fresh' + (d.late ? ' late' : '');
  f.innerHTML = d.late
    ? `<b>Numbers may be old.</b> The master PC last sent data at ${esc(at)} (${ago(d.age_s)}). Check that the dashboard is running and online.`
    : `Factory data from <b>${esc(at)}</b> (${ago(d.age_s)}). Updates every 5 minutes.`;
}
function fillCustomers(list) {
  const want = $('#cust').value != 'all' ? $('#cust').value : (localStorage.getItem(lkey('cust')) || 'all');
  const sig = list.join('\n');
  if ($('#cust').dataset.sig != sig) {
    $('#cust').dataset.sig = sig;
    $('#cust').innerHTML = '<option value="all">All customers</option>' + list.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  }
  $('#cust').value = list.includes(want) ? want : 'all';
  $('#custwrap').hidden = !list.length;
}
function draw(d, s, e) {
  $('#when').textContent = whenText(s, e);
  $('#hcust').textContent = $('#cust').value == 'all' ? 'All customers' : $('#cust').value;
  $('#hmodel').textContent = d.models.length ? d.models.join(' / ') : '-';
  $('#stages').innerHTML = d.rows.map(r => {
    const f = reaction(r.pct), pdi = r.key == 'pdi';
    return `<div class="stage ${f.c}">
      <div class="t"><div><b>${esc(r.name)}</b><small>${esc(r.basis)}</small></div><span class="react" title="${esc(f.t)}">${f.e}</span></div>
      <div class="nums">
        <div><small>OK</small><b class="ok">${r.OK}</b></div>
        <div><small>NG</small><b class="${pdi ? '' : 'ng'}">${pdi ? '-' : r.NG}</b></div>
        <div><small>Total / Plan</small><b>${r.OK}<span class="of">/${r.plan ?? '-'}</span></b></div>
      </div>
      <div class="eff"><span>Efficiency</span><div class="bar"><i style="width:${Math.min(100, r.pct || 0)}%"></i></div><b>${r.pct != null ? r.pct + '%' : '-'}</b></div>
      ${f.t && r.pct != null ? `<div class="muted" style="font-size:13px;margin-top:4px">${esc(f.t)}</div>` : ''}
      ${r.offline.length ? `<div class="off">Offline: ${esc(r.offline.join(', '))}</div>` : ''}
    </div>`;
  }).join('');
  const t = d.rows.find(r => r.key == 'testing');
  let n = '';
  if (d.no_projects) n += '<div class="note">No customers are set up yet, so every valid barcode is counted. ' + (manual() ? 'Upload the Production Tracker.' : "Add plans in the dashboard's Planner.") + '</div>';
  else n += `<div class="info">Only barcodes that belong to a customer are counted. Total counts OK only. Planned = the Planner's plan for ${d.days} day(s). Efficiency = OK / Planned.</div>`;
  if (d.left_out) n += `<div class="note">${d.left_out} result(s) in this period have a barcode that belongs to no customer, so they are not counted.</div>`;
  if (t && t.pending) n += `<div class="note">${t.pending} pack(s) are NG so far and still being retested. They are not counted until they pass or are rejected after the 5th test.</div>`;
  if (t && t.unset) n += `<div class="note">${t.unset} pack(s) cannot be classified until the ${manual() ? 'Ah limits are set on the Upload data page' : 'pack tester limits are set in the dashboard'}.</div>`;
  $('#notes').innerHTML = n;
}

async function load(force) {
  if (page() != 'prod') return;
  if (preset == 'today' || preset == '7d') applyPreset(preset);     /* the end follows the clock */
  const r = readRange(), w = $('#fwarn');
  if (!r || r[1] <= r[0]) { w.hidden = false; w.textContent = 'The To time must be after the From time.'; return }
  w.hidden = true;
  const [s, e] = r;
  const my = ++seq; $('#reload').classList.add('spin');
  if (window.loadDay) loadDay(force);                                /* the day graph (day.js) */
  if (window.loadLoss) loadLoss(force);                              /* the Daily Loss Report (lossreport.js) */
  try {
    const q = new URLSearchParams({start: hkey(s), end: hkey(e), customer: $('#cust').value, line: LINE});
    const res = await fetch('/api/summary?' + q, {cache: 'no-store'});
    const d = await res.json();
    if (my != seq) return;
    if (!res.ok) throw new Error(d.detail || 'HTTP ' + res.status);
    fresh(d);
    if (!d.ready) { $('#stages').innerHTML = '<div class="empty">Nothing to show yet.</div>'; $('#notes').innerHTML = ''; return }
    fillCustomers(d.customers);
    $('#sd').min = $('#ed').min = d.first_day; $('#sd').max = d.last_day;
    if (q.get('customer') != $('#cust').value) return load(true);   /* the remembered customer is gone */
    const sig = JSON.stringify([d.rows, d.models, d.left_out, hkey(s), hkey(e), q.get('customer')]);
    if (force || sig != lastSig) { lastSig = sig; draw(d, s, e) }
    if (iso(s) < d.first_day) { w.hidden = false; w.textContent = `Only the last 31 days are kept (from ${new Date(d.first_day).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'})}).` }
  } catch (err) {
    if (my != seq) return;
    const f = $('#fresh'); f.className = 'fresh none';
    f.innerHTML = `<b>Cannot reach the app.</b> Check your internet connection. (${esc(err.message)})`;
  } finally { if (my == seq) $('#reload').classList.remove('spin') }
}
$('#reload').addEventListener('click', () => {
  if (page() == 'qc') { if (window.loadQC) loadQC(true) }
  else if (page() == 'wip') { if (window.loadWip) loadWip(true) }
  else if (page() == 'tk') loadTickets();
  else load(true);
});
$('#more').addEventListener('click', () => { const o = $('#morebox').hidden; $('#morebox').hidden = !o; $('#more').setAttribute('aria-expanded', o) });
setInterval(() => load(false), REFRESH_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(false) });

applyPreset('today');
document.addEventListener('DOMContentLoaded', () => signedIn());   /* auth.js, after every script is loaded */
