// Every 1.5 s: fetch the jobs and redraw what depends on them, in this order.
import { api } from './api.js';
import { store, setJobs, loadScenes } from './store.js';
import { $ } from './ui.js';
import { isActive } from './jobs.js';
import { indexFrames, seedSeen, drawCollFilter, drawFeed } from './feed.js';
import { drawQueueButton, drawQueue } from './queue.js';
import { drawHint, checkEnhance, goLabel } from './composer.js';
import { drawViewer } from './viewer.js';
import { drawScenes, scenesOpen } from './scenes.js';

let comfyOn = null, tick = 0;

export async function refresh() {
  let data;
  try { data = await api('/api/jobs'); } catch { return; }
  if (comfyOn !== data.comfy) {
    comfyOn = data.comfy;
    $('comfyDot').className = 'dot ' + (data.comfy ? 'on' : 'off');
    $('comfyText').textContent = 'On this Mac';
    $('engine').title = data.comfy ? 'Everything runs on this Mac. The image engine is warm.' : 'Everything runs on this Mac. The image engine starts by itself with your first image.';
  }
  setJobs(data.jobs);
  indexFrames();
  seedSeen();
  const edits = {};   // an edit in progress shows on the image it changes
  store.jobs.forEach(j => { if (j.params.edit_of && isActive(j)) edits[j.params.edit_of] = j; });
  if (tick++ % 4 === 0 || scenesOpen()) await loadScenes();
  drawCollFilter(); drawFeed(edits); drawQueueButton(); drawQueue(); drawHint(); checkEnhance(); drawViewer(); drawScenes();
  const g = $('go'); if (g && !g.disabled) g.innerHTML = goLabel();
}
