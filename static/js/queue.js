// The queue drawer (what is developing, what waits, what just finished; one job runs at a time)
// and the top bar's status: the queue button and the engine light.
import { app, provide } from './app.js';
import { store } from './store.js';
import { $, esc, ic, openDrawer, closeDrawer, fmtTime, approx } from './ui.js';
import { cap } from './catalog.js';
import { isActive, isMedia, promptOf, took, remaining, expectedOf, waitBefore, running, workflowOf, workflowView, waitingInOrder } from './jobs.js';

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
  const wf = app.queueWorkflows(), loose = j => !wf.ids.has(j.id);   // a workflow's jobs show as steps on its card instead
  const others = store.others || [];   // other Apps' Jobs: a line each, in the order they run
  const active = store.jobs.filter(isActive).length + others.length;
  const run = [...store.jobs, ...others].filter(j => j.status === 'running' && loose(j));
  const wait = waitingInOrder().map((j, i) => ({ j, place: i + 1 })).filter(x => loose(x.j));
  const recent = store.jobs.filter(j => !isActive(j) && j.finished && j.type !== 'enhance' && j.type !== 'outline' && loose(j)).sort((a, b) => b.finished - a.finished).slice(0, 8);
  const name = j => esc(j.other ? `${cap(j.app)}: ${j.what}` : j.type === 'enhance' ? 'Enhance prompt' : promptOf(j) || 'Untitled');
  let h = `<div class="dh"><b>Queue</b><span class="muted">${active ? `${active} active` : 'idle'}</span>
    <button class="btn icon ghost" onclick="app.closeQueue()" aria-label="Close">${ic('x')}</button></div><div class="db">`;
  if (!active) h += `<div class="qempty">Nothing developing. Backlot makes one thing at a time so your Mac stays responsive; new ideas wait their turn here.</div>`;
  h += wf.active;
  if (run.length) h += '<h4>Running</h4>' + run.map(j => `<div class="qi run"><div class="thumb">${thumb(j)}</div><div class="t"><p>${name(j)}</p>
      <small class="num">${esc(j.stage || 'Working')} · ${approx(remaining(j))} left</small><div class="bar"><div style="width:${Math.round((j.progress || 0) * 100)}%"></div></div></div>
      ${j.other ? '<span></span>' : `<button class="btn" onclick="app.cancelJob('${j.id}')">Cancel</button>`}</div>`).join('');
  if (wait.length) h += '<h4>Waiting, shortest first</h4>' + (wait.length > 1 ? '<div class="qnote">The quickest waiting job runs next, so short ones are not stuck behind long ones. A long job is never passed more than 6 times.</div>' : '') + wait.map(({ j, place }) => `<div class="qi"><div class="thumb">${thumb(j)}</div><div class="t"><p>${name(j)}</p>
      <small class="num">#${place} · starts in ${approx(waitBefore(j))} · takes ${approx(expectedOf(j))}</small></div>
      <button class="btn icon ghost" onclick="app.cancelJob('${j.id}')" title="Cancel">${ic('x')}</button></div>`).join('');
  if (recent.length || wf.ended) h += '<h4>Recently finished</h4>' + wf.ended + recent.map(j => `<div class="qi" ${isMedia(j) ? `style="cursor:pointer" onclick="app.closeQueue();app.openViewer('${j.id}')"` : ''}>
      <div class="thumb">${thumb(j)}</div><div class="t"><p>${name(j)}</p><small class="num">${j.status === 'done' ? 'Done' : cap(j.status)}${took(j) ? ' in ' + fmtTime(took(j)) : ''}</small></div><span></span></div>`).join('');
  // redrawn whole on every refresh: keep the scroll position and the focused control
  const top = d.querySelector('.db')?.scrollTop || 0, focus = d.contains(document.activeElement) && document.activeElement.id;
  d.innerHTML = h + '</div>';
  d.querySelector('.db').scrollTop = top;
  if (focus) $(focus)?.focus();
}
// The top-bar button shows how far the developing job has got, or which step its workflow is on.
export function drawQueueButton() {
  const run = running(), n = store.jobs.filter(isActive).length, pct = run ? Math.round((run.progress || 0) * 100) : 0;
  $('qcount').textContent = n; $('qcount').classList.toggle('hidden', !n);
  $('qfill').style.width = run ? pct + '%' : '0';
  const w = workflowOf(run), v = w && workflowView(w);
  $('qlabel').textContent = v ? `${v.step} of ${v.total}` : run ? `${pct}%` : 'Queue';
  $('qbtn').title = v ? `Queue: ${v.name}, step ${v.step} of ${v.total}, ${approx(v.left)} left` : 'Queue';
}

// The engine light: whether the image engine is warm.
let comfyShown = null;
export function drawEngine() {
  if (comfyShown === store.comfy) return;
  comfyShown = store.comfy;
  $('comfyDot').className = 'dot ' + (store.comfy ? 'on' : 'off');
  $('comfyText').textContent = 'On this Mac';
  $('engine').title = store.comfy ? 'Everything runs on this Mac. The image engine is warm.' : 'Everything runs on this Mac. The image engine starts by itself with your first image.';
}

provide('queue', { openQueue, closeQueue });
