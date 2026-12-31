/* qc.js - Pack 1 > Quality: In-process QC Analysis, like the PC's Pack-1 -> Quality -> Analysis.
   Cell analysis: Cell No. | K (mV/day) | ΔIR (mΩ), with K avg / min / max. Module analysis: Module ID | Vmax | Vmin |
   ΔV (mV) | ACIR − Σ cells IR (mΩ) | EOL − ACIR (mΩ). The last 7 days, whole hours, oldest first, 200 rows at a time.
   Uses $, pad, esc, iso, hkey, day0, addH, nextHour, ago, REFRESH_MS from app.js. */

const QC = {preset: 'today', kind: 'cells', q: '', rows: [], page: 1, pages: 1, seq: 0, base: '', sig: ''};
const QSIZE = 200;
for (const id of ['#qsh', '#qeh']) $(id).innerHTML = [...Array(24).keys()].map(h => `<option value="${h}">${pad(h)}:00</option>`).join('');

function qSet(s, e) { $('#qsd').value = iso(s); $('#qsh').value = s.getHours(); $('#qed').value = iso(e); $('#qeh').value = e.getHours() }
function qRange() {
  if (!$('#qsd').value || !$('#qed').value) return null;
  const s = new Date($('#qsd').value + 'T00:00'), e = new Date($('#qed').value + 'T00:00');
  s.setHours(+$('#qsh').value); e.setHours(+$('#qeh').value);
  return [s, e];
}
function qPreset(k) {
  QC.preset = k;
  const t = pday0(new Date());
  if (k == 'today') qSet(t, nextHour());
  else if (k == 'yesterday') qSet(addH(t, -24), t);
  else if (k == '7d') qSet(addH(t, -24 * 6), nextHour());
  document.querySelectorAll('#qchips [data-p]').forEach(b => b.classList.toggle('on', b.dataset.p == QC.preset));
}
const dt = s => { const m = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d:\d\d)/.exec(s || ''); return m ? `${m[3]}-${m[2]}-${m[1]}<small class="t">${m[4]}</small>` : '' };   /* 2026-12-22T14:05:09 -> 22-12-2026 / 14:05 */
const num = v => v == null || v === '' ? '' : esc(v);

async function loadQC(force, more) {
  if (page() != 'qc') return;
  if (!more && (QC.preset == 'today' || QC.preset == '7d')) qPreset(QC.preset);       /* the end follows the clock */
  const r = qRange(), w = $('#qwarn');
  if (!r || r[1] <= r[0]) { w.hidden = false; w.textContent = 'The To time must be after the From time.'; return }
  w.hidden = true;
  const p = new URLSearchParams({start: hkey(r[0]), end: hkey(r[1]), kind: QC.kind, q: QC.q, line: LINE, size: QSIZE});
  if (more && p.toString() != QC.base) more = false;                  /* the filter changed under the old rows */
  const base = p.toString(), my = ++QC.seq;
  p.set('page', more ? QC.page + 1 : 1);
  $('#reload').classList.add('spin');
  try {
    const res = await fetch('/api/qc?' + p, {cache: 'no-store'});
    let d = {}; try { d = await res.json() } catch (e) {}
    if (my != QC.seq) return;
    qFresh(d, res);
    if (res.status == 404) return qMsg('<div class="note">The server on Render is still the old version. Upload the new main.py to GitHub.</div>');
    if (!res.ok) return qMsg(`<div class="empty">Could not load (${esc(d.detail || 'HTTP ' + res.status)}).</div>`);
    if (!d.ready) return qMsg('<div class="empty">Nothing to show yet.</div>');
    if (d.old_pc) return qMsg('<div class="note">Quality data needs the new app.py on the master PC.</div>');
    if (d.error) return qMsg(`<div class="note">The master PC could not work out the QC analysis: ${esc(d.error)}</div>`);
    $('#qsd').min = $('#qed').min = d.from.slice(0, 10); $('#qsd').max = $('#qed').max = d.last_day;
    const sig = JSON.stringify([d.total, d.stats, d.missing, d.rows, p.toString()]);
    if (!more && !force && sig == QC.sig) return;                       /* nothing new: keep the scroll and rows shown */
    QC.sig = sig; QC.base = base;
    QC.rows = more ? QC.rows.concat(d.rows) : d.rows; QC.page = d.page; QC.pages = d.pages;
    qDraw(d, r);
    if (r[0] < new Date(d.from)) { w.hidden = false; w.textContent = `Only the last ${d.days} days are kept (from ${new Date(d.from).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'})}).` }
  } catch (err) {
    if (my != QC.seq) return;
    qMsg(`<div class="empty">Cannot reach the app. Check your internet connection. (${esc(err.message)})</div>`);
  } finally { if (my == QC.seq) $('#reload').classList.remove('spin') }
}
function qMsg(h) { QC.sig = ''; QC.rows = []; $('#qbody').innerHTML = h }
function qFresh(d, res) {
  const f = $('#qfresh');
  if (!res.ok || !d.ready) { f.className = 'fresh none'; f.innerHTML = noData(); return }
  if (d.manual) { f.className = 'fresh'; f.innerHTML = uploadedText(d); return }
  const t = new Date(d.made), at = t.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'});
  f.className = 'fresh' + (d.late ? ' late' : '');
  f.innerHTML = d.late ? `<b>Numbers may be old.</b> The master PC last sent data at ${esc(at)} (${ago(d.age_s)}).`
    : `Factory data from <b>${esc(at)}</b> (${ago(d.age_s)}). Updates every 5 minutes.` + (d.built ? ` QC files last read ${esc(d.built)}.` : '');
}

function qDraw(d, r) {
  const lab = x => x.toLocaleDateString('en-GB', {day: 'numeric', month: 'short'}) + ' ' + pad(x.getHours()) + ':00';
  $('#qwhen').textContent = `${lab(r[0])} – ${lab(r[1])}` + (QC.q ? ` · search "${QC.q}"` : '') + ` · ${d.plant || ''}`;
  let h = '';
  if (d.kind == 'cells') {
    const s = d.stats;
    h += `<div class="qstats"><div><small>Cells with K</small><b>${s.n}</b></div><div><small>K avg</small><b>${s.n ? s.avg : '-'}</b></div>` +
      `<div><small>K min</small><b>${s.n ? s.min : '-'}</b></div><div><small>K max</small><b>${s.n ? s.max : '-'}</b></div></div>` +
      `<div class="muted small">Cells sorted in this period that have Incoming QC data: <b>${d.total}</b>. K in mV/day = (Supplier OCV − Sorting OCV) ÷ days.` +
      (d.missing ? ` Sorted cells with no Incoming QC data (not listed): <b>${d.missing}</b>.` : '') + '</div>';
    if (!d.sorted) h += '<div class="note">' + (manual() ? 'No Cell Sorting rows have been uploaded yet.' : 'No Sorting files have been read on the master PC yet.') + '</div>';
    h += '<div class="qtw"><table class="qt"><thead><tr><th>Cell No.</th><th>Date <small>(sorted)</small></th><th class="n">K <small>(mV/day)</small></th><th class="n">ΔIR <small>(mΩ)</small></th></tr></thead><tbody>' +
      QC.rows.map(x => `<tr><td class="cell">${esc(x.cell)}</td><td>${dt(x.time)}</td>${x.k != null ? `<td class="n">${num(x.k)}</td>` : `<td class="why">${esc(x.note)}</td>`}` +
        `${x.dir != null ? `<td class="n">${num(x.dir)}</td>` : `<td class="why">${esc(x.dir_note)}</td>`}</tr>`).join('') + '</tbody></table></div>';
  } else {
    h += `<div class="muted small">Modules first seen in this period: <b>${d.total}</b>. ΔV = Vmax − Vmin of its cells (last Sorting OCV). Swipe the table sideways for all columns.</div>` +
      '<div class="qtw"><table class="qt"><thead><tr><th>Module ID</th><th>Date <small>(first seen)</small></th><th class="n">Vmax</th><th class="n">Vmin</th><th class="n">ΔV <small>(mV)</small></th>' +
      '<th class="n">ACIR − Σ Cells IR <small>(mΩ)</small></th><th class="n">EOL − ACIR <small>(mΩ)</small></th></tr></thead><tbody>' +
      QC.rows.map(x => `<tr><td>${esc(x.module)}</td><td>${dt(x.first)}</td><td class="n">${num(x.vmax)}</td><td class="n">${num(x.vmin)}</td>` +
        `${x.dv != null ? `<td class="n">${num(x.dv)}</td>` : '<td class="why">No Sorting OCV for its cells</td>'}` +
        `${x.d_acir != null ? `<td class="n">${num(x.d_acir)}</td>` : `<td class="why">${esc(x.d_acir_note)}</td>`}` +
        `${x.d_eol != null ? `<td class="n">${num(x.d_eol)}</td>` : `<td class="why">${esc(x.d_eol_note)}</td>`}</tr>`).join('') + '</tbody></table></div>';
  }
  if (!d.total) h += '<div class="empty">Nothing in this period.</div>';
  else h += `<div class="qpage">Showing 1–${QC.rows.length} of ${d.total}` +
    (QC.page < QC.pages ? ` <button id="qnext">Show next ${Math.min(QSIZE, d.total - QC.rows.length)}</button>` : '') + '</div>';
  $('#qbody').innerHTML = h;
  $('#qnext')?.addEventListener('click', () => loadQC(true, true));
}

document.addEventListener('plant', () => { QC.seq++; QC.q = ''; $('#qq').value = ''; qMsg(''); $('#qfresh').innerHTML = ''; $('#qfresh').className = 'fresh'; $('#qwhen').textContent = '' });

/* ---------- controls ---------- */
$('#qchips').addEventListener('click', e => { const b = e.target.closest('[data-p]'); if (b) { qPreset(b.dataset.p); loadQC(true) } });
for (const id of ['#qsd', '#qsh', '#qed', '#qeh']) $(id).addEventListener('change', () => {
  QC.preset = ''; document.querySelectorAll('#qchips [data-p]').forEach(b => b.classList.remove('on')); loadQC(true);
});
$('#qmore').addEventListener('click', () => { const o = $('#qmorebox').hidden; $('#qmorebox').hidden = !o; $('#qmore').setAttribute('aria-expanded', o) });
$('#qform').addEventListener('submit', e => { e.preventDefault(); QC.q = $('#qq').value.trim(); $('#qq').blur(); loadQC(true) });
$('#qq').addEventListener('search', () => { if (!$('#qq').value && QC.q) { QC.q = ''; loadQC(true) } });   /* the × in the box */
$('#qkind').addEventListener('click', e => {
  const b = e.target.closest('[data-k]'); if (!b || b.dataset.k == QC.kind) return;
  QC.kind = b.dataset.k; document.querySelectorAll('#qkind [data-k]').forEach(x => x.classList.toggle('on', x == b));
  $('#qq').placeholder = QC.kind == 'cells' ? 'Search Cell No.' : 'Search Module ID, PWO, model or a cell';
  loadQC(true);
});
setInterval(() => loadQC(false), REFRESH_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden) loadQC(false) });
qPreset('today');
