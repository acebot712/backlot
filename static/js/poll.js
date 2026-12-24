// The data refresh: every 1.5 s fetch the jobs, then let each view redraw what depends on them.
// Views are handed in by main.js (onRefresh), so this module never imports a view.
import { api } from './api.js';
import { store, setJobs, loadScenes } from './store.js';
import { indexFrames, seedSeen } from './marks.js';

const renderers = [];
export const onRefresh = (...fns) => { renderers.push(...fns); };

let tick = 0, scenesLive = false;
// Scenes reload every 4th tick, or every tick while the Scenes panel is open.
export const keepScenesFresh = on => { scenesLive = on; };

export async function refresh() {
  let data;
  try { data = await api('/api/jobs'); } catch { return; }
  store.comfy = data.comfy;
  store.queueOrder = data.queue || null;   // the waiting Jobs in the order they will run (shortest first)
  store.memory = data.memory || null;
  setJobs(data.jobs);
  store.workflows = data.workflows || [];
  indexFrames();
  seedSeen();
  if (tick++ % 4 === 0 || scenesLive) await loadScenes();
  renderers.forEach(draw => draw());
}
