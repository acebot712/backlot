// Facts about jobs and Generations: what kind they are, how to describe them, how long they take.
import { store } from './store.js';
import { cap, lab, camLabel, aspectName } from './catalog.js';

const VIDEO_KINDS = ['video', 'director', 'extend', 'sound', 'assemble', 'animate'];  // animate: a motion transfer, asked of the Kernel
const ACTIVE = ['queued', 'running'];
export const isActive = j => ACTIVE.includes(j.status);
// A Film's layout picture: a step towards a cast picture or a Shot frame, which another pass then draws over or adds to.
// It is kept for that step (and for Keep the layout), but it is not a picture the Creator made, so the feed leaves it out.
export const isLayout = j => /^(cast|end)?layout:/.test(((j.params || {}).film || {}).key || '') || !!((j.params || {}).film || {}).silent;
// A silent clip asked for with sound: once its copy with sound exists (or is being made), the copy is the one to show.
export const soundedIds = jobs => new Set(jobs.filter(j => j.type === 'sound' && !['failed', 'cancelled'].includes(j.status)).map(j => j.params.sound_of));
export const isMedia = j => j.status === 'done' && ['image', ...VIDEO_KINDS].includes(j.type);
export const took = j => j.finished && j.started ? j.finished - j.started : 0;
export const running = () => store.jobs.find(j => j.status === 'running') || (store.others || []).find(j => j.status === 'running');
export const waitingCount = () => store.jobs.filter(j => j.status === 'queued').length;

export const promptOf = j => j.other ? `${j.app}: ${j.what}`   // another App's Job: which App and what kind, nothing more
  : j.type === 'sound' ? 'Sound added' + (j.params.description ? ': ' + j.params.description : '')
  : j.type === 'extend' ? 'Longer by ' + j.params.extend_seconds + ' s' + (j.params.description ? ': ' + j.params.description : '')
  : j.params.instruction ? 'Edit: ' + j.params.instruction : j.params.prompt || '';
export const searchText = j => [j.params.prompt, j.params.instruction, j.params.who, j.params.where, j.params.what,
  j.params.plan && j.params.plan.title, (j.collections || []).join(' ')].filter(Boolean).join(' ').toLowerCase();
export const shotThumb = j => j && j.result ? (j.result.final || j.result.start || {}).url : '';

// The name of the Model that made a Job when it is not the default one for its kind (the server says both:
// made_by on the Job, default in /api/options).
function modelLabel(job, type) {
  const m = job.made_by, usual = ((store.opt || {}).default || {})[type];
  return m && m.id && m.id !== usual && m.name;
}
export function describe(job) {
  const p = job.params;
  const look = ['style', 'genre', 'color'].filter(k => p[k] && p[k] !== 'auto').map(k => lab(k, p[k]));
  const vlook = [p.camera && p.camera !== 'auto' && camLabel(p.camera), p.tempo && p.tempo !== 'auto' && lab('tempo', p.tempo), p.language && p.language !== 'auto' && p.language];
  if (job.type === 'image') {
    const n = (p.refs || []).length;
    const model = modelLabel(job, 'image');
    return [model, p.quality === 'max' ? 'Base model' : p.quality === 'draft' ? 'Draft' : 'Standard', p.size === 'ref' ? 'Match ref' : aspectName(p.size), n && `${n} ref${n > 1 ? 's' : ''}`, p.mask && 'Region edit', ...look].filter(Boolean);
  }
  if (job.type === 'plan' || job.type === 'director')
    return [cap(p.quality), p.res, p.size, p.seconds === 'auto' ? 'Auto length' : p.seconds + ' s', p.plan && p.plan.camera_move, ...look, ...vlook].filter(Boolean);
  const imgs = ['image', 'end_image', 'look_image'].filter(k => p[k]).length;
  return [modelLabel(job, 'video'), cap(p.quality), p.res || '720p', aspectName(p.size), p.seconds === 'auto' ? 'Auto length' : p.seconds + ' s',
          p.fps && p.fps !== 24 ? p.fps + ' fps' : '', imgs && `${imgs} frame${imgs > 1 ? 's' : ''}`, ...look, ...vlook].filter(Boolean);
}

// plain words for the engine's stage names
export function friendlyStage(s) {
  s = s || 'Starting';
  return s.replace(/^Generating, step (\d+)\/(\d+)/, 'step $1 of $2').replace('Loading models', 'warming up').replace(/Stage 1 \(half resolution\)/, 'first pass')
          .replace(/Stage 2 \(full resolution\)/, 'final pass').replace(/, step (\d+)\/(\d+)/, ', step $1 of $2').replace('Starting Comfy Desktop', 'starting the image engine');
}

// ---------- time estimates (seconds). The server works every one out (studio/estimates.py): a waiting or running Job
// carries its own as "expected", and settings not queued yet are asked about (POST /api/estimate, see the composer).
export const expectedOf = j => j.expected || 60;
export function remaining(j) {
  const est = expectedOf(j);
  if (j.status !== 'running' || !j.started) return est;
  const el = Date.now() / 1000 - j.started, pr = j.progress || 0;
  return Math.max(5, pr > .08 ? el / pr - el : est - el);
}
// The waiting Jobs in the order they will run: the server's (shortest first), or the order asked for with an older server.
export function waitingInOrder() {
  const waiting = [...store.jobs, ...(store.others || [])].filter(j => j.status === 'queued'), order = store.queueOrder;
  const place = j => { const i = order ? order.indexOf(j.id) : -1; return i < 0 ? Infinity : i; };
  return waiting.sort((a, b) => (place(a) - place(b)) || (a.created - b.created));
}
export function queuePos(job) { return waitingInOrder().findIndex(j => j.id === job.id); }
export function waitBefore(job) {
  const run = running();
  const all = waitingInOrder(), at = all.findIndex(j => j.id === job.id), ahead = at < 0 ? [] : all.slice(0, at);
  return (run ? remaining(run) : 0) + ahead.reduce((s, j) => s + expectedOf(j), 0);
}

// ---------- workflows: several jobs queued as one piece of work (store.workflows, from the server)
const QUIET = 120;   // a workflow with steps still to be queued counts as stopped after this many seconds of nothing
// Everything a workflow's card and live view show. steps are its steps in order, each { j, label, group, at, dur }:
// j is the job (null until that step is queued), at when it started or should start and dur how long it took or
// should take (seconds; at is null for a step that never ran). groups are the steps by group, each with its done
// count and the time spent in it. step is the one it is on (1-based), spent the seconds since its first step
// started, left the seconds until its last step should finish: the developing job, everything waiting ahead of its
// steps, and the steps still to come.
export function workflowView(w) {
  const now = Date.now() / 1000;
  const steps = (w.steps || w.jobs.map(id => ({ job: id }))).map(s => ({ j: (s.job && store.byId[s.job]) || null, label: s.step || '', group: s.group || '' }));
  while (steps.length < w.total) steps.push({ j: null, label: '', group: '' });
  const jobs = steps.map(s => s.j).filter(Boolean), total = steps.length, unqueued = total - jobs.length;
  const count = st => jobs.filter(j => j.status === st).length;
  const done = count('done'), failed = count('failed'), cancelled = count('cancelled');
  const run = jobs.find(j => j.status === 'running'), queued = jobs.filter(j => j.status === 'queued');
  const last = Math.max(0, ...jobs.map(j => j.finished || j.started || j.created));
  const active = !!run || queued.length > 0 || (unqueued > 0 && now - last < QUIET);
  const first = Math.min(...jobs.filter(j => j.started).map(j => j.started));
  const est = expectedOf;   // what the server expects each waiting or running step to take
  const stepLeft = j => { const el = now - j.started, pr = j.progress || 0; return Math.max(5, pr > .08 ? el / pr - el : est(j) - el); };
  const typical = jobs.length ? jobs.reduce((sum, j) => sum + est(j), 0) / jobs.length : 90;
  // when each waiting step should start: one job at a time, in queue order, after the one developing now
  const mine = new Set(jobs.map(j => j.id)), dev = running(), startAt = {};
  let cursor = now + (dev ? (mine.has(dev.id) ? stepLeft(dev) : remaining(dev)) : 0), end = run ? cursor : now;
  store.jobs.filter(j => j.status === 'queued').sort((x, y) => x.created - y.created).forEach(j => {
    if (mine.has(j.id)) startAt[j.id] = cursor;
    cursor += est(j);
    if (mine.has(j.id)) end = cursor;
  });
  if (!run && !queued.length) end = cursor;   // only steps still to come: they follow whatever is developing
  for (const s of steps) {
    const j = s.j;
    if (!j) { s.at = active ? end : null; s.dur = active ? typical : 0; if (active) end += typical; }
    else if (j.status === 'queued') { s.at = startAt[j.id]; s.dur = est(j); }
    else if (j.status === 'running') { s.at = j.started; s.dur = now - j.started + stepLeft(j); }
    else { s.at = j.started || null; s.dur = took(j); }
  }
  const names = [...new Set(steps.map(s => s.group))];
  const groups = names.map(name => {
    const mineSteps = steps.filter(s => s.group === name);
    return { name, steps: mineSteps, total: mineSteps.length, done: mineSteps.filter(s => s.j && s.j.status === 'done').length,
             spent: mineSteps.reduce((sum, s) => sum + (!s.j || !s.j.started ? 0 : s.j.status === 'running' ? now - s.j.started : took(s.j)), 0) };
  });
  return { id: w.id, name: w.name || 'Untitled', total, steps, groups, grouped: names.some(Boolean), run, queued, done, failed, cancelled,
           unqueued, active, last, step: Math.min(total, done + failed + cancelled + 1), left: active ? Math.max(0, end - now) : 0, stepLeft, est,
           began: isFinite(first) ? first : null, ends: active ? end : last, spent: isFinite(first) ? (active ? now : last) - first : 0 };
}
export const workflowOf = job => job && job.workflow ? store.workflows.find(w => w.id === job.workflow.id) : null;

// Make it longer (Extend): LTX extends only at sizes on its 64 px grid


// Collection names in use, on Generations and Scenes
export const allCollections = () => [...new Set([...store.jobs.flatMap(j => j.collections || []), ...store.scenes.flatMap(x => x.collections || [])])].sort((a, b) => a.localeCompare(b));

// Scenes a shot belongs to, and Scene search
// Every word of the query appears in the Scene's name, collections or one of its shots.
export function sceneMatches(x, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = [x.name, ...(x.collections || []), ...x.entries.flatMap(e => [e.title, e.what, e.prompt])].filter(Boolean).join(' ').toLowerCase();
  return words.every(w => hay.includes(w));
}
