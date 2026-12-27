// What the server last told us. Modules read these properties; only the loaders below and the
// poller (poll.js) replace them.
import { api } from './api.js';

export const store = {
  opt: null,          // /api/options: styles, genres, colors, tempos, languages, aspects, video sizes
  jobs: [],           // every job, newest first
  byId: {},           // job id -> job
  others: [],         // other Apps' running and waiting Jobs, shaped like jobs: { id, app, what, status, expected, other: true }
  workflows: [],      // jobs queued as one piece of work: { id, name, total, done, remaining, jobs: [ids] }, newest first
  elements: [],       // saved Elements (@Name)
  scenes: [],         // Scenes, most recently changed first
  scenesById: {},
  comfy: null,       // whether the image engine is running
  place: null,       // where ComfyUI work runs: {place, set_up, machine, stays_here}
};

export async function loadOptions() {
  store.opt = await api('/api/options');
  store.opt.tempos = store.opt.tempos || ['slow', 'moderate', 'fast'];
}
export async function loadElements() { store.elements = await api('/api/elements'); return store.elements; }
export async function loadScenes() {
  try { store.scenes = (await api('/api/scenes')).scenes; } catch { return; }
  store.scenesById = {};
  store.scenes.forEach(sc => { store.scenesById[sc.id] = sc; });
}
export function setJobs(jobs) {
  store.jobs = jobs;
  for (const k in store.byId) delete store.byId[k];
  jobs.forEach(j => { store.byId[j.id] = j; });
}
