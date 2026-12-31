/* wip.js - Pack 1 > WIP: packs between stages (MA -> ACIR -> EOL -> Testing -> PDI), like the PC's WIP page.
   Total WIP, the stages with how many packs reached them, and the WIP gaps between them; tap a gap for its packs,
   longest waiting first, marked red when waiting longer than the limit. Packs are picked by the time they STARTED.
   Uses $, pad, esc, iso, hkey, day0, addH, nextHour, ago, REFRESH_MS from app.js. */

const WP = {preset: '30d', gap: '', packs: [], page: 1, pages: 1, total: 0, seq: 0, base: '', sig: '',
            lim: +(localStorage.getItem('wipLimit') || 24)};
$('#wlim2').value = WP.lim;
$('#wcust').value = 'all';

function wRange() {                    /* a quick period, or the chosen From - To dates (whole days, To included) */
  if (!WP.preset) {
    if (!$('#wsd').value || !$('#wed').value) return null;
    return [new Date($('#wsd').value + 'T00:00'), addH(new Date($('#wed').value + 'T00:00'), 24)];
  }
  const t = pday0(new Date()), e = nextHour();
  return [WP.preset == 'today' ? t : addH(t, WP.preset == '7d' ? -24 * 6 : -24 * 29), e];
}
function wShowDates(s, e) { $('#wsd').value = iso(s); $('#wed').value = iso(addH(e, -1)) }   /* the chips' period, shown in the dates */
const wAge = h => h == null ? '' : h < 1 ? Math.round(h * 60) + ' min' : h < 48 ? h.toFixed(1) + ' h' : (h / 24).toFixed(1) + ' days';
const wRes = s => s ? `<b class="${s == 'OK' ? 'ok' : s == 'PENDING' ? 'pdg' : s == 'NG' ? 'ng' : ''}">${s == 'PENDING' ? 'NG (retest)' : esc(s)}</b>` : '<span class="muted">-</span>';

async function loadWip(force, more) {
  if (page() != 'wip') return;
  const r = wRange(), w = $('#wwarn');
  if (!r || r[1] <= r[0]) { w.hidden = false; w.textContent = 'The To date must be on or after the From date.'; return }
  w.hidden = true;
  const [s, e] = r;
  if (WP.preset) wShowDates(s, e);
  const p = new URLSearchParams({start: hkey(s), end: hkey(e), customer: $('#wcust').value, gap: WP.gap, line: LINE, size: 50});
  if (more && p.toString() != WP.base) more = false;                  /* the filter changed under the old list */
  const base = p.toString(), my = ++WP.seq;
  p.set('page', more ? WP.page + 1 : 1);
  $('#reload').classList.add('spin');
  try {
    const res = await fetch('/api/wip?' + p, {cache: 'no-store'});
    let d = {}; try { d = await res.json() } catch (x) {}
    if (my != WP.seq) return;
    wFresh(d, res);
    if (res.status == 404) return wMsg('<div class="note">The server on Render is still the old version. Upload the new main.py to GitHub.</div>');
    if (!res.ok) return wMsg(`<div class="empty">Could not load (${esc(d.detail || 'HTTP ' + res.status)}).</div>`);
    if (!d.ready) return wMsg('<div class="empty">Nothing to show yet.</div>');
    if (d.old_pc) return wMsg('<div class="note">WIP needs the new app.py (from the WIP update) on the master PC.</div>');
    if (d.error) return wMsg(`<div class="note">The master PC could not work out the WIP: ${esc(d.error)}</div>`);
    wCustomers(d.customers);
    $('#wsd').min = $('#wed').min = d.from.slice(0, 10); $('#wsd').max = $('#wed').max = d.last_day;
    if (s < new Date(d.from)) { w.hidden = false; w.textContent = `Only packs that started in the last 31 days are kept (from ${new Date(d.from).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'})}).` }
    if (p.get('customer') != $('#wcust').value) return loadWip(true);     /* the remembered customer is gone */
    const sig = JSON.stringify([d.reached, d.gaps, d.packs, d.total, p.toString()]);
    if (!more && !force && sig == WP.sig) return;                       /* nothing new: keep what is shown */
    WP.sig = sig; WP.base = base;
    if (d.gap) { WP.packs = more ? WP.packs.concat(d.packs) : d.packs; WP.page = d.page; WP.pages = d.pages; WP.total = d.total }
    else { WP.packs = []; WP.total = 0 }
    WP.last = d; wDraw(d);
  } catch (err) {
    if (my != WP.seq) return;
    wMsg(`<div class="empty">Cannot reach the app. Check your internet connection. (${esc(err.message)})</div>`);
  } finally { if (my == WP.seq) $('#reload').classList.remove('spin') }
}
function wMsg(h) { WP.sig = ''; $('#wbody').innerHTML = h }
function wFresh(d, res) {
  const f = $('#wfresh');
  if (!res.ok || !d.ready) { f.className = 'fresh none'; f.innerHTML = noData(); return }
  if (d.manual) { f.className = 'fresh'; f.innerHTML = uploadedText(d); return }
  const t = new Date(d.made), at = t.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'});
  f.className = 'fresh' + (d.late ? ' late' : '');
  f.innerHTML = d.late ? `<b>Numbers may be old.</b> The master PC last sent data at ${esc(at)} (${ago(d.age_s)}).`
    : `Factory data from <b>${esc(at)}</b> (${ago(d.age_s)}). Updates every 5 minutes.`;
}
function wCustomers(list) {
  const want = $('#wcust').value != 'all' ? $('#wcust').value : (localStorage.getItem(lkey('wcust')) || 'all');
  const sig = list.join('\n');
  if ($('#wcust').dataset.sig != sig) {
    $('#wcust').dataset.sig = sig;
    $('#wcust').innerHTML = '<option value="all">All customers</option>' + list.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  }
  $('#wcust').value = list.includes(want) ? want : 'all';
  $('#wcustwrap').hidden = list.length < 2;
}

function wDraw(d) {
  const N = Object.fromEntries(d.stages.map(s => [s.key, s.name]));
  let h = `<div class="wtot"><span class="num">${d.wip}</span> packs in WIP` + (d.hold ? ` <span class="muted">· <b class="ng">${d.hold}</b> NG / Hold</span>` : '') + '</div>';
  if (d.offline.length) h += `<div class="note">Offline now: ${esc(d.offline.join(', '))}. Packs there may look like they are waiting.</div>`;
  d.stages.forEach((s, i) => {
    h += `<div class="wst2"><span>${esc(s.name)}<small>reached</small></span><b>${d.reached[s.key]}</b></div>`;
    const g = d.gaps[i];
    if (!g) return;
    h += `<button class="wgap2 ${g.wip ? '' : 'zero'} ${WP.gap == g.from ? 'sel' : ''}" data-g="${g.from}">
      <span>WIP → ${esc(N[g.to])}${g.hold ? `<small class="ng">${g.hold} NG / Hold</small>` : ''}</span><b>${g.wip}</b></button>`;
    if (WP.gap == g.from && d.gap == g.from) h += wList(d, N);
  });
  if (!WP.gap) h += '<div class="muted small" style="margin-top:10px">Tap a yellow box to see its packs, longest waiting first.</div>';
  $('#wbody').innerHTML = h;
  $('#wmore')?.addEventListener('click', () => loadWip(true, true));
}
function wList(d, N) {
  const lim = WP.lim, ps = WP.packs, late = lim > 0 ? ps.filter(p => p.hours > lim).length : 0;
  let h = `<div class="wlist"><div class="wlh">${esc(N[d.gap])} → ${esc(N[d.gaps.find(g => g.from == d.gap).to])}: <b>${WP.total}</b> pack(s)` +
    (lim > 0 && late ? ` <span class="ng">· ${late}${WP.page < WP.pages ? '+' : ''} over ${lim} h</span>` : '') + '</div>';
  if (!ps.length) return h + '<div class="muted small">No packs waiting here.</div></div>';
  h += ps.map(p => `<div class="wpk ${lim > 0 && p.hours > lim ? 'late' : ''}">
      <div class="r1"><b>${esc(p.id)}</b><span class="${lim > 0 && p.hours > lim ? 'ng' : 'muted'}">${wAge(p.hours)}</span></div>
      <div class="r2">${p.hold ? '<b class="ng">NG / Hold</b> · ' : ''}ACIR ${wRes(p.acir)} · EOL ${wRes(p.eol)} · Test ${wRes(p.test)}${p.ah != null ? ` (${p.ah} Ah)` : ''}</div>
      ${p.missed && p.missed.length ? `<div class="r3">No record at: ${esc(p.missed.map(k => N[k]).join(', '))}</div>` : ''}
    </div>`).join('');
  h += `<div class="qpage">Showing ${ps.length} of ${WP.total}` + (WP.page < WP.pages ? ` <button id="wmore">Show more</button>` : '') + '</div></div>';
  return h;
}

document.addEventListener('plant', () => {
  WP.seq++; WP.gap = ''; WP.packs = []; WP.last = null; $('#wcust').innerHTML = '<option value="all">All customers</option>'; $('#wcust').dataset.sig = '';
  wMsg(''); $('#wfresh').innerHTML = ''; $('#wfresh').className = 'fresh';
});

/* ---------- controls ---------- */
$('#wchips2').addEventListener('click', e => {
  const b = e.target.closest('[data-p]'); if (!b) return;
  WP.preset = b.dataset.p; document.querySelectorAll('#wchips2 [data-p]').forEach(x => x.classList.toggle('on', x == b)); loadWip(true);
});
$('#wmore2').addEventListener('click', () => { const o = $('#wdates').hidden; $('#wdates').hidden = !o; $('#wmore2').setAttribute('aria-expanded', o) });
for (const id of ['#wsd', '#wed']) $(id).addEventListener('change', () => {
  WP.preset = ''; document.querySelectorAll('#wchips2 [data-p]').forEach(x => x.classList.remove('on')); loadWip(true);
});
$('#wcust').addEventListener('change', () => { localStorage.setItem(lkey('wcust'), $('#wcust').value); loadWip(true) });
$('#wlim2').addEventListener('input', () => {
  WP.lim = Math.max(0, +$('#wlim2').value || 0); localStorage.setItem('wipLimit', WP.lim);
  if (WP.last) wDraw(WP.last);                                       /* only the red marks change */
});
$('#wbody').addEventListener('click', e => {
  const b = e.target.closest('[data-g]'); if (!b) return;
  WP.gap = WP.gap == b.dataset.g ? '' : b.dataset.g;                  /* tap again to close */
  loadWip(true);
});
setInterval(() => loadWip(false), REFRESH_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden) loadWip(false) });
