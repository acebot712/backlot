// Backlot's page: wires the modules together, exposes the handlers the markup calls, and starts polling.
import { post } from './api.js';
import { store, loadOptions, loadElements } from './store.js';
import { $, ask, closePop, pop, copyText, zoom } from './ui.js';
import { isActive } from './jobs.js';
import { refresh } from './poll.js';
import * as composer from './composer.js';
import * as feed from './feed.js';
import * as plans from './plans.js';
import * as viewer from './viewer.js';
import * as actions from './actions.js';
import * as scenes from './scenes.js';
import * as queue from './queue.js';
import * as library from './library.js';
import * as recipes from './recipes.js';

async function quitStudio() {
  const busy = store.jobs.some(isActive);
  if (!await ask('Quit Backlot?', busy ? 'Anything still developing or waiting will be cancelled, and the memory it used is freed.' : 'Backlot stops and frees its memory. Start it again any time.', 'Quit', busy)) return;
  try { await post('/api/quit'); } catch { /* it is already stopping */ }
  document.body.innerHTML = '<div class="stopped"><img src="/static/icon.png" alt=""><b style="color:var(--text)">Backlot has stopped.</b><span>Run <code>backlot</code> in Terminal to start it again.</span></div>';
}

// The handlers inline markup calls, as app.name(...). Each module lists its own.
window.app = {
  ...composer.actions, ...feed.actions, ...plans.actions, ...viewer.actions, ...actions.actions,
  ...scenes.actions, ...queue.actions, ...library.actions, ...recipes.actions,
  openViewer: viewer.openViewer, closePop, copyText, zoom, quitStudio,
};

// ---------- keyboard
addEventListener('keydown', e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if (e.key === 'Escape') {
    if (pop()) closePop();
    else if (library.libraryOpen()) library.closeLib();
    else if (queue.queueOpen()) queue.closeQueue();
    else if (scenes.scenesOpen()) scenes.closeScenes();
    else viewer.escape();
    return;
  }
  const vid = viewer.currentId();
  if (vid && !typing) {
    if (e.key === 'ArrowRight') viewer.stepViewer(1);
    else if (e.key === 'ArrowLeft') viewer.stepViewer(-1);
    else if (e.key.toLowerCase() === 'l') actions.likeJob(vid);
    else if (e.key.toLowerCase() === 'e' && store.byId[vid].type === 'image') { e.preventDefault(); viewer.editWholePicture(); }
    return;
  }
  if (!typing && e.key === '/') { e.preventDefault(); $('q').focus(); }
  else if (!typing && (e.key === 'n' || e.key === 'N')) { e.preventDefault(); composer.focusPrompt(); }
});

// ---------- start
await loadOptions();
await loadElements();
composer.setMode('image');
await refresh();
setInterval(refresh, 1500);
