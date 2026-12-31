/* auth.js - sign in and out, and the admin's "Users and passwords" page. The server decides what each ID may do; this
   only shows the right pages. Signing in or out reloads the app, so nothing of another ID stays on screen.
   Uses $, esc, ME, route from app.js. */

const realFetch = window.fetch.bind(window);
window.fetch = async (url, opt) => {                 /* signed out meanwhile (new password, 30 days): back to sign in */
  const res = await realFetch(url, opt);
  if (res.status == 401 && ME) { ME = null; route() }
  return res;
};
const note = (box, text, cls = 'note') => { box.innerHTML = text ? `<div class="${cls}">${esc(text)}</div>` : '' };

async function send(url, body) {
  const res = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
  let d = {}; try { d = await res.json() } catch (e) {}
  if (!res.ok) throw new Error(typeof d.detail == 'string' ? d.detail : 'HTTP ' + res.status);
  return d;
}

async function signedIn() {
  let problem = '';
  try {
    const res = await realFetch('/api/me', {cache: 'no-store'});
    if (res.ok) ME = await res.json();
    else if (res.status != 401) problem = (await res.json()).detail || 'HTTP ' + res.status;
  } catch (err) { problem = 'Cannot reach the app. Check your internet connection.' }
  route();
  note($('#lmsg'), problem);
}

$('#lform').addEventListener('submit', async e => {
  e.preventDefault();
  note($('#lmsg'), 'Signing in…', 'info');
  try {
    await send('/api/login', {id: $('#lid').value, password: $('#lpw').value});
    location.reload();
  } catch (err) { $('#lpw').value = ''; note($('#lmsg'), err.message) }
});

$('#signout').addEventListener('click', async () => {
  try { await send('/api/logout') } catch (err) { alert('Could not sign out: ' + err.message); return }
  history.replaceState(null, '', '/');
  location.reload();
});

async function loadUsers() {
  const box = $('#ulist');
  try {
    const res = await fetch('/api/users', {cache: 'no-store'});
    if (!res.ok) throw new Error('HTTP ' + res.status);
    box.innerHTML = (await res.json()).map(u => `<form class="pwrow" data-id="${u.id}"><div><b>${esc(u.label)}</b> · ID <b>${u.id}</b> <span class="muted small">${u.set ? 'password set' : 'no password yet'}</span></div>
      <label>New password<input type="password" autocomplete="new-password" minlength="8" required></label><button class="go">Set</button><div class="upres" aria-live="polite"></div></form>`).join('');
  } catch (err) { box.textContent = 'Could not load the list. ' + err.message }
}

$('#ulist').addEventListener('submit', async e => {
  e.preventDefault();
  const row = e.target, input = row.querySelector('input'), out = row.querySelector('.upres');
  try {
    await send(`/api/users/${row.dataset.id}/password`, {password: input.value});
    input.value = ''; row.querySelector('span').textContent = 'password set'; note(out, 'Saved.', 'info');
  } catch (err) { note(out, err.message) }
});
