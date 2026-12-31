/* aftersales.js - Aftersales tickets. On a computer: a sheet like Excel, one row per ticket, the empty row at the bottom
   is the new one. On a phone: cards and a form. Saved details are locked; only status, progress and attachments change.
   The server decides what each ID may do. Uses $, esc, ME, page from app.js and send, note from auth.js. */

const TSTAT = ['Open', 'In progress', 'Solved'];
const TF = {customer: 'Customer', email: 'Customer mail ID', pack: 'Pack no.', age: 'Age (years)', cycles: 'Cycles',
  problem: 'Problem', details: 'Details', warranty: 'Warranty'};
const TK = {list: null, show: 'All', draft: {}, files: [], notes: {}, open: {}, fix: null, form: false, busy: false, autoMail: '', again: 0};
const wide = matchMedia('(min-width: 900px)');
const canEdit = () => ME.tickets == 'edit', canFix = () => ME.tickets == 'fix';
const when = at => `${+at.slice(8, 10)} ${'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[at.slice(5, 7) - 1]} ${at.slice(11, 16)}`;

async function loadTickets() {
  if (page() != 'tk') return;
  try {
    const res = await fetch('/api/tickets', {cache: 'no-store'});
    const d = await res.json();
    if (!res.ok) throw new Error(d.detail || 'HTTP ' + res.status);
    TK.list = d.tickets;
    drawTickets();
  } catch (err) { note($('#tkmsg'), 'Could not load the tickets. ' + err.message) }
}

/* one input for a detail; data-d = the new ticket, data-x = a correction by the admin */
function input(key, value, attr) {
  const a = `${attr}="${key}" aria-label="${TF[key]}"`;
  if (key == 'warranty') return `<select ${a}><option value="">Choose…</option>${['In warranty', 'Out of warranty'].map(v => `<option${v == value ? ' selected' : ''}>${v}</option>`).join('')}</select>`;
  if (key == 'details') return `<textarea ${a} rows="2" maxlength="4000">${esc(value)}</textarea>`;
  const more = {customer: 'list="tk-customers" maxlength="120" autocomplete="off"', email: 'type="email" maxlength="200"', pack: 'maxlength="80"',
    age: 'inputmode="decimal" maxlength="4" placeholder="Years"', cycles: 'inputmode="numeric" maxlength="9" placeholder="Cycles"', problem: 'maxlength="200"'}[key];
  return `<input ${a} ${more} value="${esc(value)}">`;
}

/* a saved, locked detail */
function locked(t, key, suffix = '') {
  if (TK.fix && TK.fix.id == t.id && TK.fix.key == key)
    return `<span class="fixbox">${input(key, t[key], 'data-x')}<button data-act="fixsave">Save</button><button data-act="fixno">Cancel</button></span>`;
  const text = t[key] ? esc(t[key]) + suffix : '<span class="muted">-</span>';
  return `<span class="val">${text}</span>` + (canFix() ? `<button class="fix" data-act="fix" data-key="${key}" aria-label="Correct ${TF[key]}">✎</button>` : '');
}

const statusCell = t => canEdit()
  ? `<select class="st" data-status aria-label="Status of ${t.no}">${TSTAT.map(s => `<option${s == t.status ? ' selected' : ''}>${s}</option>`).join('')}</select>`
  : esc(t.status);

const filesCell = t => t.files.map(f => `<a class="file" href="/api/tickets/files/${f.id}" target="_blank" rel="noopener">${esc(f.name)}</a>`).join('') +
  (canEdit() ? '<label class="addfile">+ Add file<input type="file" multiple data-files></label>' : t.files.length ? '' : '<span class="muted">-</span>');

function progressCell(t) {
  const log = TK.open[t.id] ? t.log : t.log.slice(-1);
  return log.map(l => `<div class="logline"><small>${when(l.at)} · ${esc(l.who)}</small>${esc(l.text)}</div>`).join('') +
    (t.log.length > 1 ? `<button class="link" data-act="all">${TK.open[t.id] ? 'Show less' : `Show all (${t.log.length})`}</button>` : '') +
    (canEdit() ? `<div class="addnote"><textarea rows="1" maxlength="4000" data-note placeholder="Add an update" aria-label="Update for ${t.no}">${esc(TK.notes[t.id] || '')}</textarea><button data-act="note">Add</button></div>` : '');
}

/* true while the two mails of a new ticket are still on their way */
const sending = t => !Object.keys(t.mail_state).length && Date.now() - Date.parse(t.created + '+05:30') < 3 * 60 * 1000;
function mailCell(t) {
  if (sending(t)) return '<span class="muted">Sending…</span>';
  let failed = false;
  const lines = [['customer', 'Customer'], ['team', 'Company']].map(([k, n]) => {
    const m = t.mail_state[k];
    if (m && m.ok) return `<div class="sent">✓ ${n}</div>`;
    failed = true;
    return `<div class="unsent">✗ ${n}<small>${esc(m ? m.why : 'Not sent.')}</small></div>`;
  }).join('');
  return lines + (failed && canEdit() ? '<button class="link" data-act="mail">Send again</button>' : '');
}

const newFiles = () => `<label class="addfile">+ Choose files<input type="file" multiple data-newfiles></label>` +
  TK.files.map(f => `<span class="file">${esc(f.name)}</span>`).join('');
const saveButton = () => `<button class="go" data-act="save"${TK.busy ? ' disabled' : ''}>${TK.busy ? 'Saving…' : 'Save'}</button>`;
const d = k => input(k, TK.draft[k] || '', 'data-d');

function sheet(list) {
  const rows = list.map(t => `<tr data-id="${t.id}"><th scope="row">${t.no}<small>${when(t.created)}</small></th>
    <td>${locked(t, 'customer')}</td><td>${locked(t, 'email')}</td><td>${locked(t, 'pack')}</td>
    <td><div>${locked(t, 'age', ' yr')}</div><div>${locked(t, 'cycles', ' cycles')}</div></td>
    <td>${locked(t, 'problem')}</td><td class="long">${locked(t, 'details')}</td><td>${locked(t, 'warranty')}</td>
    <td>${statusCell(t)}</td><td>${filesCell(t)}</td><td class="prog">${progressCell(t)}</td><td>${mailCell(t)}</td></tr>`).join('');
  const blank = canEdit() ? `<tr class="new"><th scope="row">New<small>number on save</small></th>
    <td>${d('customer')}</td><td>${d('email')}</td><td>${d('pack')}</td><td>${d('age')}${d('cycles')}</td>
    <td>${d('problem')}</td><td>${d('details')}</td><td>${d('warranty')}</td>
    <td>Open</td><td>${newFiles()}</td><td class="muted">-</td><td>${saveButton()}</td></tr>` : '';
  return `<div class="tkwrap"><table class="tk"><thead><tr>${['Ticket no.', 'Customer', 'Customer mail ID', 'Pack no.', 'Year / cycle', 'Problem', 'Details',
    'Warranty', 'Status', 'Attachment', 'Progress', 'Mail'].map(h => `<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${rows}${blank}</tbody></table></div>`;
}

function cards(list) {
  const row = (label, html) => `<div class="kv"><small>${label}</small><div>${html}</div></div>`;
  const add = !canEdit() ? '' : TK.form
    ? `<div class="card filter new"><div class="ctitle">New ticket</div>${Object.keys(TF).map(k => `<label>${TF[k]}${d(k)}</label>`).join('')}
        ${row('Attachment', newFiles())}${saveButton()}<button class="more" data-act="form">Cancel</button></div>`
    : '<button class="go tknew" data-act="form">+ New ticket</button>';
  return add + list.map(t => `<div class="card tkcard" data-id="${t.id}"><div class="tkhead"><b>${t.no}</b><small>${when(t.created)}</small></div>
    ${['customer', 'email', 'pack'].map(k => row(TF[k], locked(t, k))).join('')}
    ${row('Year / cycle', `<div>${locked(t, 'age', ' yr')}</div><div>${locked(t, 'cycles', ' cycles')}</div>`)}
    ${['problem', 'details', 'warranty'].map(k => row(TF[k], locked(t, k))).join('')}
    ${row('Status', statusCell(t))}${row('Attachment', filesCell(t))}${row('Progress', progressCell(t))}${row('Mail', mailCell(t))}</div>`).join('');
}

function drawTickets() {
  if (page() != 'tk' || !TK.list) return;
  const old = $('#tkbody .tkwrap'), at = old && [old.scrollLeft, old.scrollTop];
  $('#tktabs').innerHTML = ['All', ...TSTAT].map(s => `<button data-show="${s}" class="${s == TK.show ? 'on' : ''}">${s} (${TK.list.filter(t => s == 'All' || t.status == s).length})</button>`).join('');
  const list = TK.list.filter(t => TK.show == 'All' || t.status == TK.show).reverse();      /* oldest first, like a sheet */
  if (!wide.matches) list.reverse();
  const names = {};
  TK.list.forEach(t => names[t.customer] ??= t.email);
  TK.names = names;
  $('#tk-customers').innerHTML = Object.keys(names).map(n => `<option value="${esc(n)}">`).join('');
  $('#tkbody').innerHTML = (wide.matches ? sheet(list) : cards(list)) + (list.length ? '' : '<div class="empty">No tickets here yet.</div>');
  const now = $('#tkbody .tkwrap');
  if (now && at) [now.scrollLeft, now.scrollTop] = at;
  clearTimeout(TK.again);
  if (TK.list.some(sending)) TK.again = setTimeout(loadTickets, 5000);
}

/* photos from a phone are large: shrink them before they are stored */
async function shrink(file) {
  if (!/^image\/(jpeg|png)$/.test(file.type) || file.size < 500 * 1024) return file;
  try {
    const img = await createImageBitmap(file, {imageOrientation: 'from-image'}), k = Math.min(1, 1600 / Math.max(img.width, img.height));
    const c = Object.assign(document.createElement('canvas'), {width: Math.round(img.width * k), height: Math.round(img.height * k)});
    const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', .82));
    return blob && blob.size < file.size ? new File([blob], file.name.replace(/\.\w+$/, '') + '.jpg', {type: 'image/jpeg'}) : file;
  } catch (e) { return file }
}

async function attach(id, files) {
  const failed = [];
  for (const f of files) {
    try {
      const file = await shrink(f);
      const res = await fetch(`/api/tickets/${id}/files?` + new URLSearchParams({name: file.name}), {method: 'POST', body: file});
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'HTTP ' + res.status);
    } catch (err) { failed.push(`${f.name}: ${err.message}`) }
  }
  return failed.length ? 'Not attached: ' + failed.join(' ') : '';
}

async function saveTicket() {
  if (TK.busy) return;
  const mail = (TK.draft.email || '').trim();
  const missing = ['customer', 'email', 'pack', 'problem', 'warranty'].filter(k => !(TK.draft[k] || '').trim());
  if (missing.length) return note($('#tkmsg'), 'Fill in: ' + missing.map(k => TF[k]).join(', ') + '.');
  if (!confirm(`Save this ticket?\n\nThe details are locked after saving, and a mail goes to ${mail}.`)) return;
  TK.busy = true; drawTickets();
  try {
    const made = await send('/api/tickets', TK.draft);
    const files = TK.files;
    TK.draft = {}; TK.files = []; TK.form = false; TK.autoMail = '';
    if (TK.show != 'All') TK.show = 'Open';
    const problem = await attach(made.id, files);
    note($('#tkmsg'), `Saved as ${made.no}. ${problem}`, problem ? 'note' : 'info');
  } catch (err) { note($('#tkmsg'), 'Not saved. ' + err.message) }
  TK.busy = false;
  await loadTickets();
  drawTickets();
}

/* send one change to a saved ticket, then show what the server has now */
async function change(id, path, body) {
  try { await send(`/api/tickets/${id}/${path}`, body); note($('#tkmsg'), ''); return true }
  catch (err) { note($('#tkmsg'), err.message); return false }
  finally { await loadTickets() }
}

const tk = $('#p-tk');
tk.addEventListener('input', e => {
  const el = e.target, key = el.dataset.d;
  if (key) {
    TK.draft[key] = el.value;
    if (key == 'customer') {                       /* a name used before: fill in its mail ID */
      const known = TK.names?.[el.value.trim()] || '', box = tk.querySelector('[data-d="email"]');
      if (box && (!box.value || box.value == TK.autoMail)) { box.value = TK.draft.email = TK.autoMail = known }
    }
  } else if ('note' in el.dataset) TK.notes[el.closest('[data-id]').dataset.id] = el.value;
});
tk.addEventListener('change', async e => {
  const el = e.target, id = el.closest('[data-id]')?.dataset.id;
  if ('status' in el.dataset) change(id, 'status', {status: el.value});
  else if ('files' in el.dataset) {
    const files = [...el.files];
    note($('#tkmsg'), 'Attaching…', 'info');
    const problem = await attach(id, files);
    note($('#tkmsg'), problem);
    loadTickets();
  } else if ('newfiles' in el.dataset) { TK.files = [...el.files]; drawTickets() }
  else if (el.dataset.d) TK.draft[el.dataset.d] = el.value;
});
tk.addEventListener('click', async e => {
  const tab = e.target.closest('[data-show]');
  if (tab) { TK.show = tab.dataset.show; return drawTickets() }
  const b = e.target.closest('[data-act]'); if (!b) return;
  const id = b.closest('[data-id]')?.dataset.id, act = b.dataset.act;
  if (act == 'save') saveTicket();
  else if (act == 'form') { TK.form = !TK.form; drawTickets() }
  else if (act == 'all') { TK.open[id] = !TK.open[id]; drawTickets() }
  else if (act == 'fix') { TK.fix = {id, key: b.dataset.key}; drawTickets() }
  else if (act == 'fixno') { TK.fix = null; drawTickets() }
  else if (act == 'fixsave') {
    const {key} = TK.fix, value = tk.querySelector('[data-x]').value;
    TK.fix = null;
    change(id, 'correct', {field: key, value});
  } else if (act == 'note') {
    const text = (TK.notes[id] || '').trim(); if (!text) return;
    b.disabled = true;
    delete TK.notes[id];
    if (!await change(id, 'progress', {text})) { TK.notes[id] = text; drawTickets() }
  } else if (act == 'mail') {
    b.disabled = true; b.textContent = 'Sending…';
    try { await send(`/api/tickets/${id}/mail`); setTimeout(loadTickets, 4000) }
    catch (err) { note($('#tkmsg'), err.message) }
  }
});
wide.addEventListener('change', drawTickets);
