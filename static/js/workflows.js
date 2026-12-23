// Workflows: several jobs queued as one piece of work (the ten images of a character sheet).
// The card (above the feed and in the queue drawer) says which step a workflow is on, with a segment per
// step, each finished step's time and the time left. The live view (#workflow/<id>) is the whole run as it
// happens: every step as a frame that fills in when it finishes, nested under its group, and a timeline of
// when each step started, how long it took and when the waiting ones should start.
import { provide } from './app.js';
import { store } from './store.js';
import { $, esc, ic, fmtTime, approx } from './ui.js';
import { isActive, isMedia, promptOf, took, friendlyStage, workflowView } from './jobs.js';
import { refresh } from './poll.js';

const FEED_KEEP = 15 * 60;        // a finished workflow stays above the feed this long (seconds), unless hidden
const QUEUE_KEEP = 24 * 3600;     // and in the queue drawer this long,
const QUEUE_ENDED = 3;            // the latest few only

const flipped = new Set();        // "place:id" of cards toggled away from their default (open in the queue while active)
const hidden = new Set();         // finished workflows the Creator hid from above the feed
const isOpen = (v, place) => (place === 'queue' && v.active) !== flipped.has(`${place}:${v.id}`);
function toggleWorkflow(place, id) { const k = `${place}:${id}`; flipped.has(k) ? flipped.delete(k) : flipped.add(k); refresh(); }
function hideWorkflow(id) { hidden.add(id); refresh(); }

function views() {
  const now = Date.now() / 1000, all = store.workflows.map(workflowView);
  all.forEach(v => { if (v.active) hidden.delete(v.id); });
  // in progress: the one developing first, then in the order they were queued; finished: newest first
  return { now, active: all.filter(v => v.active).reverse().sort((a, b) => !!b.run - !!a.run), ended: all.filter(v => !v.active) };
}

// ---------- words and pictures for one step (s is { j, label, group, at, dur } from workflowView)
const no = i => String(i + 1).padStart(2, '0');
const stepName = (s, i) => s.label || (s.j && promptOf(s.j)) || `Step ${i + 1}`;
const pct = j => Math.round((j.progress || 0) * 100);
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit' });
const clockAbout = t => new Date(t * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
// One step's state in plain words: what took how long, what is happening, what it will take.
function stepStatus(s, v) {
  const j = s.j;
  if (!j) return v.active ? 'still to come' : 'never started';
  if (j.status === 'done') return took(j) ? fmtTime(took(j)) : 'done';
  if (j.status === 'running') return `${pct(j)}% · ${fmtTime(Date.now() / 1000 - j.started)} · ${approx(v.stepLeft(j))} left`;
  if (j.status === 'queued') return `takes ${approx(s.dur)}`;
  return j.status === 'failed' ? 'didn\'t finish' : 'cancelled';
}
const stateOf = s => s.j ? s.j.status : 'unqueued';
// The picture a finished step made: the image, a Director Shot's start frame, or the video's first moment.
function picture(j) {
  const r = j.result || {};
  if (j.type === 'image') return `<img src="${r.url}" alt="" loading="lazy" decoding="async">`;
  if (j.type === 'director' && r.start) return `<img src="${r.start.url}" alt="" loading="lazy" decoding="async">`;
  return `<video src="${r.url}#t=0.1" muted playsinline preload="metadata"></video>`;
}
function segment(s, i, v) {
  const j = s.j, title = esc(`${no(i)} ${stepName(s, i)}: ${j && j.status === 'done' && took(j) ? 'done in ' : ''}${stepStatus(s, v)}`);
  return `<span class="seg ${stateOf(s)}" title="${title}">${j && j.status === 'running' ? `<i style="width:${Math.max(8, pct(j))}%"></i>` : ''}</span>`;
}
function bar(v) {
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  const summary = [`${v.done} of ${plural(v.total, 'step')} done`, v.run && '1 developing', v.queued.length && `${v.queued.length} waiting`,
                   v.failed && `${v.failed} didn't finish`, v.cancelled && `${v.cancelled} cancelled`,
                   v.unqueued && `${v.unqueued} ${v.active ? 'still to come' : 'never started'}`].filter(Boolean).join(', ');
  return `<div class="wfbar ${v.total > 40 ? 'many' : ''}" role="img" aria-label="${esc(summary)}">${v.steps.map((s, i) => segment(s, i, v)).join('')}</div>`;
}
const countLine = v => v.active ? `Step ${v.step} of ${v.total}` : `${v.done} of ${v.total} done`;
const timeLine = v => (v.active ? [v.spent >= 1 && `${fmtTime(v.spent)} so far`, v.run || v.queued.length ? `${approx(v.left)} left` : 'waiting for its next step']
  : [v.spent >= 1 && `took ${fmtTime(v.spent)}`, v.failed && `${v.failed} didn't finish`, v.cancelled && `${v.cancelled} cancelled`,
     v.unqueued && `${v.unqueued} never started`]).filter(Boolean).join(' · ');

// ---------- the card
function stepRow(s, i, v) {
  const j = s.j, name = esc(stepName(s, i));
  if (!j) return `<li class="unqueued"><span class="n num">${no(i)}</span><span class="l">${name}</span><span class="s">${stepStatus(s, v)}</span></li>`;
  const label = isMedia(j) ? `<button class="l" onclick="app.closeQueue();app.openViewer('${j.id}')" title="Open"><span class="th">${picture(j)}</span>${name}</button>` : `<span class="l">${name}</span>`;
  const error = j.status === 'failed' && j.error ? ` title="${esc(j.error.split('\n')[0])}"` : '';
  return `<li class="${j.status}"><span class="n num">${no(i)}</span>${label}<span class="s num"${error}>${esc(stepStatus(s, v))}</span>
    ${isActive(j) ? `<button class="btn icon ghost" onclick="app.cancelJob('${j.id}')" title="Cancel this step" aria-label="Cancel step ${i + 1}">${ic('x', 'sm')}</button>` : ''}</li>`;
}
const groupRow = g => `<li class="grp"><span class="l">${esc(g.name || 'Other steps')}</span><span class="s num">${g.done} of ${g.total}${g.spent >= 1 ? ' · ' + fmtTime(g.spent) : ''}</span></li>`;
function stepRows(v) {
  let group = null;
  return v.steps.map((s, i) => {
    const head = v.grouped && s.group !== group ? groupRow(v.groups.find(g => g.name === s.group)) : '';
    group = s.group;
    return head + stepRow(s, i, v);
  }).join('');
}
function card(v, place) {
  const open = isOpen(v, place), key = esc(`${place}_${v.id}`), id = esc(v.id);
  return `<section class="wf ${v.active ? 'active' : 'ended'} ${open ? 'open' : ''}" aria-label="${esc(v.name)}">
    <div class="wftop"><button class="wfh" id="wfh_${key}" aria-expanded="${open}" onclick="app.toggleWorkflow('${place}','${id}')" title="${open ? 'Hide the steps' : 'Show every step'}">
      <span class="dot ${v.run ? 'on' : ''}"></span><span class="wfn">${esc(v.name)}</span><span class="wfc num">${countLine(v)}</span>${ic('right', 'sm')}
      <span class="wft num">${timeLine(v)}</span></button>
      <a class="btn icon ghost" id="wfl_${key}" href="#workflow/${encodeURIComponent(v.id)}" onclick="app.closeQueue()" title="Watch it live: every step as it finishes, and the timeline" aria-label="Watch ${esc(v.name)} live">${ic('eye', 'sm')}</a>
      ${place === 'feed' && !v.active ? `<button class="btn icon ghost" onclick="app.hideWorkflow('${id}')" title="Hide" aria-label="Hide ${esc(v.name)}">${ic('x', 'sm')}</button>` : ''}</div>
    ${bar(v)}${open ? `<ol class="wfsteps">${stepRows(v)}</ol>` : ''}</section>`;
}

// Above the feed: workflows in progress, and ones that just finished until the Creator hides them.
let drawn = '', loaded = false;
export function drawWorkflows() {
  loaded = true;
  drawRun();
  const { now, active, ended } = views();
  const html = [...active, ...ended.filter(v => now - v.last < FEED_KEEP && !hidden.has(v.id))].map(v => card(v, 'feed')).join('');
  if (html === drawn) return;
  const box = $('workflows'), focus = box.contains(document.activeElement) && document.activeElement.id;
  box.innerHTML = drawn = html;
  if (focus) $(focus)?.focus();
}
// For the queue drawer: the cards (in progress, recently finished) and the jobs they already show.
function queueWorkflows() {
  const { now, active, ended } = views(), recent = ended.filter(v => now - v.last < QUEUE_KEEP).slice(0, QUEUE_ENDED);
  return { active: active.map(v => card(v, 'queue')).join(''), ended: recent.map(v => card(v, 'queue')).join(''),
           ids: new Set([...active, ...recent].flatMap(v => v.steps.filter(s => s.j).map(s => s.j.id))) };
}

// ---------- the live view of one workflow, at #workflow/<id> (or its name, for the newest workflow called that)
const RUN = 'runview';
const slug = t => String(t).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
function routed() {
  const m = /^#workflow\/(.+)$/.exec(location.hash);
  if (!m) return null;
  try { return decodeURIComponent(m[1]); } catch { return m[1]; }
}
export const runOpen = () => !!$(RUN);
export function closeRun() {
  if (routed()) history.replaceState(null, '', location.pathname + location.search);
  $(RUN)?.remove();
}
function openRun() {
  if (!routed()) { $(RUN)?.remove(); return; }
  if (!$(RUN)) {
    const wrap = document.createElement('div'); wrap.className = 'sheet-wrap'; wrap.id = RUN;
    wrap.innerHTML = `<div class="sheet run" role="dialog" aria-modal="true" aria-label="Workflow, live">
      <div class="sheet-top"><div class="runhead" id="run_head"></div>
        <button class="btn icon ghost" id="run_close" onclick="app.closeRun()" aria-label="Close" title="Close (Esc)">${ic('x')}</button></div>
      <div class="runbody"><div id="run_bar"></div><div id="run_groups"></div><div id="run_time"></div></div></div>`;
    wrap.onclick = e => { if (e.target === wrap) closeRun(); };
    document.body.appendChild(wrap);
    $('run_close').focus();
  }
  drawRun();
}
addEventListener('hashchange', openRun);

// Redraw only what changed: a finished frame's picture is never rebuilt while the rest of the run moves on.
function set(el, html) { if (el._h !== html) { el.innerHTML = html; el._h = html; } }
function patch(box, htmls) {
  while (box.children.length > htmls.length) box.lastElementChild.remove();
  htmls.forEach((h, i) => {
    const el = box.children[i];
    if (el && el._h === h) return;
    const t = document.createElement('template'); t.innerHTML = h.trim();
    const fresh = t.content.firstElementChild; fresh._h = h;
    if (el) el.replaceWith(fresh); else box.appendChild(fresh);
  });
}
// One step as a frame on the sheet: its picture once it is done, the safelight while it develops, an empty well before.
function frame(s, i, v) {
  const j = s.j, now = Date.now() / 1000, state = stateOf(s);
  const foot = text => `<span class="rff"><span class="n num">${no(i)}</span><span class="l">${esc(stepName(s, i))}</span></span><span class="rft num">${esc(text)}</span>`;
  if (j && isMedia(j)) return `<button class="rf done" onclick="app.openViewer('${j.id}')" title="Open">
    <span class="rfw">${picture(j)}</span>${foot(took(j) ? fmtTime(took(j)) : 'done')}</button>`;
  let well = '', text = stepStatus(s, v);
  if (state === 'running') {
    well = `<span class="rfs"><span class="dot on"></span>Developing</span><small>${esc(friendlyStage(j.stage))}</small><span class="bar"><span style="width:${pct(j)}%"></span></span>`;
    text = `${fmtTime(now - j.started)} · ${approx(v.stepLeft(j))} left`;
  } else if (state === 'queued') { well = '<span class="rfs">Waiting</span>'; text = `starts in ${approx(s.at - now)}`; }
  else if (state === 'failed') well = `<span class="rfs">${ic('alert', 'sm')}Didn't finish</span>`;
  else if (state === 'cancelled') well = '<span class="rfs">Cancelled</span>';
  else if (state === 'done') well = '<span class="rfs">Done</span>';
  const error = state === 'failed' && j.error ? ` title="${esc(j.error.split('\n')[0])}"` : '';
  return `<div class="rf ${state}"${error}><span class="rfw">${well}</span>${foot(text)}</div>`;
}
// One step on the timeline: a bar from when it started (or should start) for as long as it took (or should take).
function timeRow(s, i, v, t0, span) {
  const j = s.j, now = Date.now() / 1000, state = stateOf(s);
  const at = pos => Math.max(0, Math.min(100, (pos - t0) / span * 100));
  const mark = s.at === null ? '' : `<i style="left:${at(s.at).toFixed(2)}%;width:${Math.max(.6, Math.min(100 - at(s.at), s.dur / span * 100)).toFixed(2)}%"></i>`;
  const text = state === 'done' ? `${clock(s.at)} · ${fmtTime(s.dur)}`
    : state === 'running' ? `${clock(s.at)} · ${fmtTime(now - s.at)} so far, ${approx(v.stepLeft(j))} left`
    : state === 'failed' ? (s.at ? `${clock(s.at)} · didn't finish after ${fmtTime(s.dur)}` : 'didn\'t finish')
    : state === 'cancelled' ? 'cancelled'
    : s.at === null ? 'never started' : `about ${clockAbout(s.at)} · takes ${approx(s.dur)}`;
  return `<div class="tl ${state}"><span class="n num">${no(i)}</span><span class="l">${esc(stepName(s, i))}</span>
    <span class="tk">${mark}${v.active ? `<b style="left:${at(now).toFixed(2)}%"></b>` : ''}</span><span class="s num">${esc(text)}</span></div>`;
}
function drawRun() {
  const box = $(RUN), want = routed(); if (!box || !want) return;
  const w = store.workflows.find(x => x.id === want) || store.workflows.find(x => slug(x.name) === slug(want));
  if (!w) {
    set($('run_head'), `<b class="runn">${loaded ? 'No workflow here yet' : 'Looking for this workflow'}</b>`);
    set($('run_bar'), loaded ? `<p class="runempty">Nothing has been queued under "${esc(want)}" yet. This page fills in by itself as soon as its first step is queued.</p>` : '');
    set($('run_groups'), ''); $('run_groups')._k = null; set($('run_time'), '');
    return;
  }
  const v = workflowView(w), index = new Map(v.steps.map((s, i) => [s, i]));
  set($('run_head'), `<span class="dot ${v.run ? 'on' : ''}"></span><b class="runn">${esc(v.name)}</b><span class="runc num">${countLine(v)}</span><span class="runt num">${timeLine(v)}</span>`);
  set($('run_bar'), bar(v));
  // groups: rebuilt only when the groups themselves change, then each frame patched in place
  const groups = $('run_groups'), key = v.groups.map(g => g.name).join('\n') + v.grouped;
  if (groups._k !== key) {
    groups._k = key; groups._h = null;
    groups.innerHTML = v.groups.map(() => '<section class="rung"><h3></h3><div class="strip"></div></section>').join('');
  }
  v.groups.forEach((g, gi) => {
    const sec = groups.children[gi];
    set(sec.firstElementChild, v.grouped ? `${esc(g.name || 'Other steps')}<span class="num">${g.done} of ${g.total}${g.spent >= 1 ? ' · ' + fmtTime(g.spent) : ''}</span>` : '');
    patch(sec.lastElementChild, g.steps.map(s => frame(s, index.get(s), v)));
  });
  // timeline: from the first step's start to when the last should finish
  const time = $('run_time');
  if (!time.firstElementChild) { time._h = null; time.innerHTML = '<h3></h3><div class="tls"></div>'; }
  const t0 = v.began ?? Date.now() / 1000, span = Math.max(1, v.ends - t0);
  set(time.firstElementChild, `Timeline<span class="num">${[v.began && `started ${clock(v.began)}`, v.spent >= 1 && `${fmtTime(v.spent)} ${v.active ? 'so far' : 'in all'}`,
    v.active && (v.run || v.queued.length) && `done about ${clockAbout(v.ends)}`].filter(Boolean).join(' · ')}</span>`);
  let group = null;
  patch(time.lastElementChild, v.steps.flatMap((s, i) => {
    const head = v.grouped && s.group !== group ? [`<div class="tlg">${esc(s.group || 'Other steps')}</div>`] : [];
    group = s.group;
    return [...head, timeRow(s, i, v, t0, span)];
  }));
}

provide('workflows', { toggleWorkflow, hideWorkflow, queueWorkflows, closeRun });
openRun();
