/* upload.js - Pack 2 / Pack 3 Noida > Upload data: the three Excel files, the Ah limits and the upload history.
   Only the plant's own ID may use it (the server checks). Uses $, esc, LINE, PLANTS, page from app.js. */

const UKINDS = {data: 'Shift data', tracker: 'Plan and loss codes', iqc: 'Incoming QC'};
const say = (box, cls, html) => { box.innerHTML = html ? `<div class="${cls}">${html}</div>` : '' };

async function uCall(line, path, opt = {}) {
  const res = await fetch(`/api/lines/${line}/${path}`, {...opt, cache: 'no-store'});
  let d = {}; try { d = await res.json() } catch (e) {}
  if (!res.ok) throw new Error(typeof d.detail == 'string' ? d.detail : 'HTTP ' + res.status);
  return d;
}

async function loadUp() {
  if (page() != 'up') return;
  const line = LINE, hist = $('#uhist');
  try {
    const d = await uCall(line, 'uploads');
    if (line != LINE) return;
    $('#ulo').value = d.limits.min ?? ''; $('#uhi').value = d.limits.max ?? '';
    hist.innerHTML = d.uploads.length ? d.uploads.map(u => `<div class="urow"><span><b>${esc(u.name)}</b><small>${esc(UKINDS[u.kind] || u.kind)} · ${esc(u.at.replace('T', ' ').slice(0, 16))}</small></span>` +
      `<button data-id="${u.id}" data-name="${esc(u.name)}">Delete</button></div>`).join('') : 'Nothing uploaded yet.';
  } catch (err) { if (line == LINE) hist.textContent = err.message }
}

document.querySelectorAll('#p-up .upbox').forEach(box => box.querySelector('.go').addEventListener('click', async e => {
  const out = box.querySelector('.upres'), file = box.querySelector('input').files[0], btn = e.currentTarget, line = LINE;
  if (!file) return say(out, 'note', 'Choose an Excel file first.');
  btn.disabled = true; say(out, 'info', 'Checking the file…');
  try {
    const d = await uCall(line, 'upload?' + new URLSearchParams({kind: box.dataset.kind, name: file.name}), {method: 'POST', body: file});
    if (line != LINE) return;
    if (d.ok) {
      box.querySelector('input').value = '';
      say(out, 'info', `<b>Saved to ${PLANTS[line]}.</b> ` + Object.entries(d.count).map(([k, n]) => `${esc(k)}: ${n}`).join(', '));
      loadUp();
    } else say(out, 'note', '<b>Nothing was saved.</b> Fix these and upload again:<ul>' +
      d.errors.map(x => `<li>${esc([x.sheet, x.row ? 'row ' + x.row : ''].filter(Boolean).join(', '))}${x.sheet || x.row ? ': ' : ''}${esc(x.problem)}</li>`).join('') +
      '</ul>' + (d.more ? 'Only the first problems are listed.' : ''));
  } catch (err) { if (line == LINE) say(out, 'note', esc(err.message || 'Cannot reach the app.')) }
  finally { btn.disabled = false }
}));

$('#usave').addEventListener('click', async () => {
  const out = $('#ulim');
  try {
    await uCall(LINE, 'limits?' + new URLSearchParams({min: $('#ulo').value, max: $('#uhi').value}), {method: 'POST'});
    say(out, 'info', 'Saved.');
  } catch (err) { say(out, 'note', esc(err.message)) }
});

$('#uhist').addEventListener('click', async e => {
  const b = e.target.closest('[data-id]'); if (!b) return;
  if (!confirm(`Delete "${b.dataset.name}"? Its numbers are removed from ${PLANTS[LINE]}.`)) return;
  try { await uCall(LINE, `uploads/${b.dataset.id}/delete`, {method: 'POST'}) } catch (err) { alert(err.message) }
  loadUp();
});

document.addEventListener('plant', () => {
  $('#ulo').value = $('#uhi').value = '';
  $('#uhist').textContent = ''; document.querySelectorAll('#p-up .upres').forEach(x => x.innerHTML = '');
  document.querySelectorAll('#p-up input[type=file]').forEach(x => x.value = '');
});
