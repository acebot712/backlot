// Facts about jobs and Generations: what kind they are, how to describe them, how long they take.
import { store } from './store.js';
import { cap, lab, camLabel, aspectName } from './catalog.js';

const VIDEO_KINDS = ['video', 'director', 'extend', 'assemble'];
const ACTIVE = ['queued', 'running'];
export const isActive = j => ACTIVE.includes(j.status);
export const isMedia = j => j.status === 'done' && ['image', ...VIDEO_KINDS].includes(j.type);
export const took = j => j.finished && j.started ? j.finished - j.started : 0;
export const running = () => store.jobs.find(j => j.status === 'running');
export const waitingCount = () => store.jobs.filter(j => j.status === 'queued').length;

export const promptOf = j => j.type === 'extend' ? 'Longer by ' + j.params.extend_seconds + ' s' + (j.params.description ? ': ' + j.params.description : '')
  : j.params.instruction ? 'Edit: ' + j.params.instruction : j.params.prompt || '';
export const searchText = j => [j.params.prompt, j.params.instruction, j.params.who, j.params.where, j.params.what,
  j.params.plan && j.params.plan.title, (j.collections || []).join(' ')].filter(Boolean).join(' ').toLowerCase();
export const shotThumb = j => j && j.result ? (j.result.final || j.result.start || {}).url : '';

// The name of a Job's model when it is not the default one for its kind.
function modelLabel(p, type) {
  const list = ((store.opt || {})[type + '_models'] || []), m = list.find(x => x.id === p.model);
  return m && m !== list[0] && m.name;
}
export function describe(job) {
  const p = job.params;
  const look = ['style', 'genre', 'color'].filter(k => p[k] && p[k] !== 'auto').map(k => lab(k, p[k]));
  const vlook = [p.camera && p.camera !== 'auto' && camLabel(p.camera), p.tempo && p.tempo !== 'auto' && lab('tempo', p.tempo), p.language && p.language !== 'auto' && p.language];
  if (job.type === 'image') {
    const n = (p.refs || []).length;
    const model = modelLabel(p, 'image');
    return [model, p.quality === 'max' ? 'Base model' : p.quality === 'draft' ? 'Draft' : 'Standard', p.size === 'ref' ? 'Match ref' : aspectName(p.size), n && `${n} ref${n > 1 ? 's' : ''}`, p.mask && 'Region edit', ...look].filter(Boolean);
  }
  if (job.type === 'plan' || job.type === 'director')
    return [cap(p.quality), p.res, p.size, p.seconds === 'auto' ? 'Auto length' : p.seconds + ' s', p.plan && p.plan.camera_move, ...look, ...vlook].filter(Boolean);
  const imgs = ['image', 'end_image', 'look_image'].filter(k => p[k]).length;
  return [modelLabel(p, 'video'), cap(p.quality), p.res || '720p', aspectName(p.size), p.seconds === 'auto' ? 'Auto length' : p.seconds + ' s',
          p.fps && p.fps !== 24 ? p.fps + ' fps' : '', imgs && `${imgs} frame${imgs > 1 ? 's' : ''}`, ...look, ...vlook].filter(Boolean);
}

// plain words for the engine's stage names
export function friendlyStage(s) {
  s = s || 'Starting';
  return s.replace(/^Generating, step (\d+)\/(\d+)/, 'step $1 of $2').replace('Loading models', 'warming up').replace(/Stage 1 \(half resolution\)/, 'first pass')
          .replace(/Stage 2 \(full resolution\)/, 'final pass').replace(/, step (\d+)\/(\d+)/, ', step $1 of $2').replace('Starting Comfy Desktop', 'starting the image engine');
}

// ---------- time estimates (seconds), from the Creator's own past runs
const median = a => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };
function vidWork(p) {
  const aspect = aspectName(p.size), res = p.res || '720p', opt = store.opt;
  const [W, H] = (opt && opt.video_sizes[res] && opt.video_sizes[res][aspect]) || [1280, 704];
  const fps = Number(p.fps) || 24, secs = p.seconds === 'auto' ? 5 : Number(p.seconds) || 4;
  return W * H * (Math.max(1, Math.round(secs * fps / 8)) * 8 + 1);
}
export function estimateFor(type, p) {
  const runs = store.jobs.filter(j => j.status === 'done' && j.type === type && j.started && j.finished);
  if (type === 'image') {
    const m = median(runs.filter(j => (j.params.quality || 'fast') === (p.quality || 'fast') && (j.params.model || 'flux') === (p.model || 'flux')).map(took));
    return m || (['noobai', 'realvis', 'wai'].includes(p.model) ? 60 : ['obsession', 'fineporn'].includes(p.model) ? 150 : p.quality === 'max' ? 600 : p.quality === 'draft' ? 40 : 90);
  }
  if (type === 'video') {
    const unit = median(runs.filter(j => j.params.quality === p.quality && (j.params.model || 'ltx') === (p.model || 'ltx')).map(j => took(j) / vidWork(j.params)));
    if (!unit && p.model === 'h3') return 280 + (p.quality === 'final' ? 1000 : 500) * vidWork(p) / (576 * 320 * 121);  // as estimates.py
    return unit ? unit * vidWork(p) : 30 + (p.quality === 'final' ? 1260 : 192) * vidWork(p) / (1280 * 704 * 97);
  }
  if (type === 'enhance' || type === 'plan') return 25;
  if (type === 'outline') return 180;
  if (type === 'assemble') return 30;
  if (type === 'extend') return median(runs.map(took)) || 60 + 50 * (Number(p.extend_seconds) || 4);
  if (type === 'director') return median(runs.map(took)) || 400;
  return 60;
}
export function remaining(j) {
  const est = estimateFor(j.type, j.params);
  if (j.status !== 'running' || !j.started) return est;
  const el = Date.now() / 1000 - j.started, pr = j.progress || 0;
  return Math.max(5, pr > .08 ? el / pr - el : est - el);
}
// The waiting Jobs in the order they will run: the server's (shortest first), or the order asked for with an older server.
export function waitingInOrder() {
  const waiting = store.jobs.filter(j => j.status === 'queued'), order = store.queueOrder;
  const place = j => { const i = order ? order.indexOf(j.id) : -1; return i < 0 ? Infinity : i; };
  return waiting.sort((a, b) => (place(a) - place(b)) || (a.created - b.created));
}
export function queuePos(job) { return waitingInOrder().findIndex(j => j.id === job.id); }
export function waitBefore(job) {
  const run = running();
  const all = waitingInOrder(), at = all.findIndex(j => j.id === job.id), ahead = at < 0 ? [] : all.slice(0, at);
  return (run ? remaining(run) : 0) + ahead.reduce((s, j) => s + estimateFor(j.type, j.params), 0);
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
  // a step usually takes what this workflow's finished steps of its kind took; before any has finished, the usual estimate
  const est = j => median(jobs.filter(x => x.status === 'done' && x.type === j.type && took(x)).map(took)) || estimateFor(j.type, j.params);
  const stepLeft = j => { const el = now - j.started, pr = j.progress || 0; return Math.max(5, pr > .08 ? el / pr - el : est(j) - el); };
  const typical = jobs.length ? jobs.reduce((sum, j) => sum + est(j), 0) / jobs.length : 90;
  // when each waiting step should start: one job at a time, in queue order, after the one developing now
  const mine = new Set(jobs.map(j => j.id)), dev = running(), startAt = {};
  let cursor = now + (dev ? (mine.has(dev.id) ? stepLeft(dev) : remaining(dev)) : 0), end = run ? cursor : now;
  store.jobs.filter(j => j.status === 'queued').sort((x, y) => x.created - y.created).forEach(j => {
    if (mine.has(j.id)) startAt[j.id] = cursor;
    cursor += mine.has(j.id) ? est(j) : estimateFor(j.type, j.params);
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
export function canExtend(job) {
  if (!VIDEO_KINDS.includes(job.type)) return false;
  const dims = store.opt.video_sizes[job.params.res || '720p'], wh = dims && dims[aspectName(job.params.size)];
  return !!wh && wh[0] % 64 === 0 && wh[1] % 64 === 0;
}

// Collection names in use, on Generations and Scenes
export const allCollections = () => [...new Set([...store.jobs.flatMap(j => j.collections || []), ...store.scenes.flatMap(x => x.collections || [])])].sort((a, b) => a.localeCompare(b));

// Scenes a shot belongs to, and Scene search
export const sceneOf = shotId => store.scenes.find(sc => sc.entries.some(e => e.shot === shotId));
// Every word of the query appears in the Scene's name, collections or one of its shots.
export function sceneMatches(x, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = [x.name, ...(x.collections || []), ...x.entries.flatMap(e => [e.title, e.what, e.prompt])].filter(Boolean).join(' ').toLowerCase();
  return words.every(w => hay.includes(w));
}
