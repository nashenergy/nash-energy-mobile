/* lossreport.js - Production page: the Daily Loss Report, the same as the 6:10 AM mail. The two production days
   (6 AM to 6 AM) before the last 6 AM, oldest first. Each day: a chart of all stages adding up (solid) against the
   plan at Jobs / hour (dashed), and a table of minutes lost by stage every 4 hours with the loss codes in brackets.
   Then the loss code list. Uses $, pad, esc from app.js. */

const LR = {sig: '', seq: 0};
document.addEventListener('plant', () => { LR.seq++; LR.sig = ''; $('#lrep').innerHTML = ''; $('#lrspan').textContent = '' });
const ampm = h => `${h % 12 || 12}${h < 12 ? 'a' : 'p'}`;
const hmShort = m => m >= 60 ? `${Math.floor(m / 60)}h${pad(m % 60)}` : `${m}m`;

async function loadLoss(force) {
  const my = ++LR.seq;
  let res, d;
  try { res = await fetch('/api/lossreport?line=' + LINE, {cache: 'no-store'}) }
  catch (err) { if (my == LR.seq) $('#lrep').innerHTML = '<div class="empty">Cannot reach the app.</div>'; return }
  try { d = await res.json() } catch (err) { d = {} }
  if (my != LR.seq) return;
  if (res.status == 404) { $('#lrep').innerHTML = '<div class="note">The server on Render is still the old version. Upload the new main.py to GitHub.</div>'; return }
  if (!res.ok) { $('#lrep').innerHTML = `<div class="empty">Could not load the loss report (${esc(d.detail || 'HTTP ' + res.status)}).</div>`; return }
  if (!d.ready) { $('#lrep').innerHTML = '<div class="empty">Nothing to show yet.</div>'; $('#lrspan').textContent = ''; return }
  if (d.old_pc) { $('#lrep').innerHTML = '<div class="note">' + (d.manual ? 'Upload the Production Tracker to see the loss report.' : 'The loss report needs the new app.py on the master PC.') + '</div>'; return }
  const sig = JSON.stringify([d.days, d.codes]);
  if (!force && sig == LR.sig) return;
  LR.sig = sig;
  try { drawLossReport(d) } catch (err) { $('#lrep').innerHTML = `<div class="empty">Could not draw the loss report (${esc(err.message)}).</div>` }
}

function drawLossReport(d) {
  const st = d.stages, dt = s => new Date(s);
  const f = x => x.toLocaleDateString('en-GB', {day: 'numeric', month: 'short'});
  const s0 = dt(d.days[0].start), e1 = new Date(dt(d.days[1].start).getTime() + 24 * 3600e3);
  $('#lrspan').textContent = `${f(s0)} 06:00 to ${f(e1)} 06:00` + (manual() ? '' : ' · the same as the 6:10 AM mail');
  let html = '';
  for (const day of d.days) {
    const start = dt(day.start);
    const title = start.toLocaleDateString('en-GB', {weekday: 'long', day: '2-digit', month: 'short', year: 'numeric'});
    const flag = day.incomplete ? '<span class="flag wait">Loss codes may not be filled in yet</span>' : '<span class="flag done">Complete</span>';
    html += `<div class="lday"><div class="ldh"><b>${esc(title)}</b>${flag}</div>
      <div class="muted small">06:00 to next day 06:00 · solid = actual (OK), dashed = plan at Jobs per hour</div>
      ${day.planned ? '' : '<div class="note">No plan for this day, so no loss is counted.</div>'}
      <div class="dlegend">${st.map(s => `<span><i style="background:${s.color}"></i>${esc(s.short)}${s.name != s.short ? ' · ' + esc(s.name) : ''}</span>`).join('')}</div>
      ${chart(day, st)}
      <div class="lsub">Minutes lost by stage, every 4 hours <span class="muted">(loss codes in brackets)</span></div>
      ${table(day, st, start)}</div>`;
  }
  html += `<div class="lday"><div class="ldh"><b>Loss codes</b></div><div class="muted small">Tap a code to see its reasons.</div>` +
    d.codes.map(c => `<details class="lcode"><summary><b>${esc(c.code)}</b> ${esc(c.loss)} <span class="muted">· ${esc(c.owner)}</span></summary>` +
      `<div class="lreas">${c.reasons ? esc(c.reasons).replace(/\n/g, '<br>') : '<span class="muted">No reasons written for this code.</span>'}</div></details>`).join('') +
    `<div class="muted small" style="margin-top:8px">Actual = OK counted at each stage. Plan = Jobs / hour from the Planner settings, only on days that have plan rows.
      Minutes lost = jobs short in the 4 hours × (60 ÷ Jobs per hour). Loss codes = the Loss code entry rows of that stage whose From time falls in the 4 hours.</div></div>`;
  $('#lrep').innerHTML = html;
}

function chart(day, st) {
  const W = 340, H = 170, L = 30, R = 8, T = 8, B = 20;
  const plans = st.map(s => day.planned ? (day.rows[s.key].jph || 0) : 0), same = plans.every(p => p == plans[0]);
  const cum = st.map(s => { let a = 0; return [0, ...day.ok[s.key].map(v => a += v)] });
  const top = Math.max(1, ...cum.map(c => c[24]), ...plans.map(p => p * 24));
  const ticks = niceTicks(top), ymax = ticks[ticks.length - 1];
  const x = i => L + i * (W - L - R) / 24, y = v => T + (H - T - B) * (1 - v / ymax);
  const line = arr => arr.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const hrs = [...Array(25).keys()], h0 = new Date(day.start).getHours();
  let g = `<svg class="lchart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Output against plan, all stages">`;
  g += ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" class="grid"/><text x="${L - 4}" y="${y(t) + 3}" text-anchor="end" class="yt">${t}</text>`).join('');
  if (same) { if (plans[0]) g += `<polyline points="${line(hrs.map(h => plans[0] * h))}" class="plan"/>` }
  else st.forEach((s, k) => g += `<polyline points="${line(hrs.map(h => plans[k] * h))}" class="plan" style="stroke:${s.color};opacity:.6"/>`);
  st.forEach((s, k) => g += `<polyline points="${line(cum[k])}" class="act" style="stroke:${s.color}"/>`);
  for (let i = 0; i <= 24; i += 4) g += `<text x="${x(i)}" y="${H - 5}" text-anchor="middle" class="yt">${ampm((h0 + i) % 24)}</text>`;
  return g + '</svg>';
}

function table(day, st, start) {
  const nb = 6, h0 = start.getHours();
  let h = '<table class="lrt"><tr><th class="sc">Stage</th>' +
    [...Array(nb).keys()].map(b => `<th>${ampm((h0 + b * 4) % 24)}–${ampm((h0 + b * 4 + 4) % 24)}</th>`).join('') + '<th class="tc">Total</th></tr>';
  const col = Array(nb).fill(0);
  for (const s of st) {
    const bl = day.rows[s.key].blocks;
    let rt = 0;
    h += `<tr><td class="sc" style="color:${s.color}">${esc(s.short)}</td>`;
    bl.forEach((c, b) => {
      col[b] += c.min; rt += c.min;
      h += `<td class="${c.min ? 'bad' : 'good'}"><b>${hmShort(c.min)}</b>${c.codes.length ? `<i>(${esc(c.codes.map(x => x == '(no code)' ? 'no code' : x).join(', '))})</i>` : ''}</td>`;
    });
    h += `<td class="tc"><b>${hmShort(rt)}</b></td></tr>`;
  }
  h += '<tr class="tot"><td class="sc">Total</td>' + col.map(m => `<td><b>${hmShort(m)}</b></td>`).join('') +
    `<td class="tc"><b>${hmShort(col.reduce((a, b) => a + b, 0))}</b></td></tr></table>`;
  return h;
}
