// Facts about jobs and Generations: what kind they are, how to describe them, how long they take.
import { store } from './store.js';
import { cap, lab, camLabel, aspectName } from './catalog.js';

export const VIDEO_KINDS = ['video', 'director', 'extend', 'assemble'];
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

export function describe(job) {
  const p = job.params;
  const look = ['style', 'genre', 'color'].filter(k => p[k] && p[k] !== 'auto').map(k => lab(k, p[k]));
  const vlook = [p.camera && p.camera !== 'auto' && camLabel(p.camera), p.tempo && p.tempo !== 'auto' && lab('tempo', p.tempo), p.language && p.language !== 'auto' && p.language];
  if (job.type === 'image') {
    const n = (p.refs || []).length;
    return [p.quality === 'max' ? 'Base model' : 'Standard', p.size === 'ref' ? 'Match ref' : aspectName(p.size), n && `${n} ref${n > 1 ? 's' : ''}`, p.mask && 'Area edit', ...look].filter(Boolean);
  }
  if (job.type === 'plan' || job.type === 'director')
    return [cap(p.quality), p.res, p.size, p.seconds === 'auto' ? 'Auto length' : p.seconds + ' s', p.plan && p.plan.camera_move, ...look, ...vlook].filter(Boolean);
  const imgs = ['image', 'end_image', 'look_image'].filter(k => p[k]).length;
  return [cap(p.quality), p.res || '720p', aspectName(p.size), p.seconds === 'auto' ? 'Auto length' : p.seconds + ' s',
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
    const m = median(runs.filter(j => (j.params.quality || 'fast') === (p.quality || 'fast')).map(took));
    return m || (p.quality === 'max' ? 600 : 90);
  }
  if (type === 'video') {
    const unit = median(runs.filter(j => j.params.quality === p.quality).map(j => took(j) / vidWork(j.params)));
    return unit ? unit * vidWork(p) : 30 + (p.quality === 'final' ? 1260 : 192) * vidWork(p) / (1280 * 704 * 97);
  }
  if (type === 'enhance' || type === 'plan') return 25;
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
export function queuePos(job) { return store.jobs.filter(j => j.status === 'queued').sort((a, b) => a.created - b.created).findIndex(j => j.id === job.id); }
export function waitBefore(job) {
  const run = running();
  const ahead = store.jobs.filter(j => j.status === 'queued' && j.created < job.created);
  return (run ? remaining(run) : 0) + ahead.reduce((s, j) => s + estimateFor(j.type, j.params), 0);
}

// Make it longer (Extend): LTX extends only at sizes on its 64 px grid
export function canExtend(job) {
  if (!VIDEO_KINDS.includes(job.type)) return false;
  const dims = store.opt.video_sizes[job.params.res || '720p'], wh = dims && dims[aspectName(job.params.size)];
  return !!wh && wh[0] % 64 === 0 && wh[1] % 64 === 0;
}

// Collection names in use, on Generations and Scenes
export const allCollections = () => [...new Set([...store.jobs.flatMap(j => j.collections || []), ...store.scenes.flatMap(x => x.collections || [])])].sort((a, b) => a.localeCompare(b));
