// Backlot's page: the one module that knows every feature. It loads them (each provides its
// handlers to the app registry), sets the order views redraw in after each refresh, handles the
// keyboard and starts polling.
//
// Layers: core modules (app, api, store, catalog, ui, jobs, marks, poll) import only each other and
// never a feature; feature modules import only core and reach each other through app.
import { app, provide } from './app.js';
import { incoming, post } from './api.js';
import { store, loadOptions, loadElements } from './store.js';
import { $, ask, closePop, pop, copyText, toast, zoom } from './ui.js';
import { isActive } from './jobs.js';
import { refresh, onRefresh } from './poll.js';
import * as composer from './composer.js';
import * as feed from './feed.js';
import './plans.js';
import * as viewer from './viewer.js';
import './actions.js';
import * as scenes from './scenes.js';
import * as films from './films.js';
import './adjust.js';
import * as queue from './queue.js';
import * as workflows from './workflows.js';
import * as library from './library.js';
import './recipes.js';
import './sidebar.js';
import './select.js';
import './tips.js';
import './details.js';

incoming.said = s => toast(s);   // what the server changed to make a request runnable, said where the Creator is

async function quitStudio() {
  const busy = store.jobs.some(isActive);
  if (!await ask('Quit Backlot?', busy ? 'Anything still developing or waiting will be cancelled, and the memory it used is freed.' : 'Backlot stops and frees its memory. Start it again any time.', 'Quit', busy)) return;
  try { await post('/api/quit'); } catch { /* it is already stopping */ }
  document.body.innerHTML = '<div class="stopped"><img src="/static/icon.png" alt=""><b style="color:var(--text)">Backlot has stopped.</b><span>Run <code>backlot</code> in Terminal to start it again.</span></div>';
}
provide('main', { closePop, copyText, zoom, quitStudio });

// After each refresh, in this order: the feed first, since the viewer steps through what it shows.
onRefresh(queue.drawEngine, feed.drawCollFilter, feed.drawFeed, workflows.drawWorkflows, queue.drawQueueButton, queue.drawQueue,
          composer.checkEnhance, composer.drawStatus, viewer.drawViewer, scenes.drawScenes);

// ---------- keyboard
addEventListener('keydown', e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if (e.key === 'Escape') {
    if (pop()) closePop();
    else if (library.libraryOpen()) library.closeLib();
    else if (queue.queueOpen()) queue.closeQueue();
    else if (films.filmsOpen()) films.closeFilms();
    else if (scenes.scenesOpen()) scenes.closeScenes();
    else if (workflows.runOpen() && !viewer.currentId()) workflows.closeRun();
    else viewer.escape();
    return;
  }
  const vid = viewer.currentId();
  if (vid && !typing) {
    if (e.key === 'ArrowRight') app.stepViewer(1);
    else if (e.key === 'ArrowLeft') app.stepViewer(-1);
    else if (e.key.toLowerCase() === 'l') app.likeJob(vid);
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
