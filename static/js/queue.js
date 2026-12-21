// The queue: what is developing, what waits, what just finished. One job runs at a time.
import { store } from './store.js';
import { $, esc, ic, openDrawer, closeDrawer, fmtTime, approx } from './ui.js';
import { cap } from './catalog.js';
import { isActive, isMedia, promptOf, took, remaining, estimateFor, waitBefore, running } from './jobs.js';

const DRAWER = 'qdrawer';
export const queueOpen = () => !!$(DRAWER);
function openQueue() { closeQueue(); openDrawer(DRAWER, 'Queue', false, closeQueue); drawQueue(); }
export function closeQueue() { closeDrawer(DRAWER); }

function thumb(j) {
  if (j.status === 'done' && j.result && j.result.url && j.type === 'image') return `<img src="${j.result.url}" alt="">`;
  if (j.status === 'done' && j.type === 'director' && j.result.start) return `<img src="${j.result.start.url}" alt="">`;
  return ic(j.type === 'image' ? 'image' : j.type === 'plan' || j.type === 'director' ? 'clap' : j.type === 'enhance' ? 'spark' : 'video');
}
export function drawQueue() {
  const d = $(DRAWER); if (!d) return;
  const run = store.jobs.filter(j => j.status === 'running');
  const wait = store.jobs.filter(j => j.status === 'queued').sort((a, b) => a.created - b.created);
  const recent = store.jobs.filter(j => !isActive(j) && j.finished && j.type !== 'enhance').sort((a, b) => b.finished - a.finished).slice(0, 8);
  const name = j => esc(j.type === 'enhance' ? 'Enhance prompt' : promptOf(j) || 'Untitled');
  let h = `<div class="dh"><b>Queue</b><span class="muted">${run.length + wait.length ? `${run.length + wait.length} active` : 'idle'}</span>
    <button class="btn icon ghost" onclick="app.closeQueue()" aria-label="Close">${ic('x')}</button></div><div class="db">`;
  if (!run.length && !wait.length) h += `<div class="qempty">Nothing developing. Backlot makes one thing at a time so your Mac stays responsive; new ideas wait their turn here.</div>`;
  if (run.length) h += '<h4>Running</h4>' + run.map(j => `<div class="qi run"><div class="thumb">${thumb(j)}</div><div class="t"><p>${name(j)}</p>
      <small class="num">${esc(j.stage || 'Working')} · ${approx(remaining(j))} left</small><div class="bar"><div style="width:${Math.round((j.progress || 0) * 100)}%"></div></div></div>
      <button class="btn" onclick="app.cancelJob('${j.id}')">Cancel</button></div>`).join('');
  if (wait.length) h += '<h4>Waiting</h4>' + wait.map((j, i) => `<div class="qi"><div class="thumb">${thumb(j)}</div><div class="t"><p>${name(j)}</p>
      <small class="num">#${i + 1} · starts in ${approx(waitBefore(j))} · takes ${approx(estimateFor(j.type, j.params))}</small></div>
      <button class="btn icon ghost" onclick="app.cancelJob('${j.id}')" title="Cancel">${ic('x')}</button></div>`).join('');
  if (recent.length) h += '<h4>Recently finished</h4>' + recent.map(j => `<div class="qi" ${isMedia(j) ? `style="cursor:pointer" onclick="app.closeQueue();app.openViewer('${j.id}')"` : ''}>
      <div class="thumb">${thumb(j)}</div><div class="t"><p>${name(j)}</p><small class="num">${j.status === 'done' ? 'Done' : cap(j.status)}${took(j) ? ' in ' + fmtTime(took(j)) : ''}</small></div><span></span></div>`).join('');
  d.innerHTML = h + '</div>';
}
// The top-bar button shows how far the developing job has got.
export function drawQueueButton() {
  const run = running(), n = store.jobs.filter(isActive).length, pct = run ? Math.round((run.progress || 0) * 100) : 0;
  $('qcount').textContent = n; $('qcount').classList.toggle('hidden', !n);
  $('qfill').style.width = run ? pct + '%' : '0';
  $('qlabel').textContent = run ? `${pct}%` : 'Queue';
}

export const actions = { openQueue, closeQueue };
