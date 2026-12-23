// The Collections sidebar: every Collection beside the feed, with what is in it. Opening one shows only its
// Generations and Scenes, and files whatever is made while it is open. A frame dragged onto a Collection joins it.
import { app } from './app.js';
import { outgoing, post } from './api.js';
import { store } from './store.js';
import { $, esc, ic, askText, toast, fail } from './ui.js';
import { isMedia } from './jobs.js';
import { refresh, onRefresh } from './poll.js';

const WIDE = matchMedia('(min-width: 981px)');   // narrower windows keep the Collection menu above the feed
const SHUT_KEY = 'backlot.sidebarShut', DRAG = 'text/x-backlot-job';
let shut = (() => { try { return localStorage.getItem(SHUT_KEY) === '1'; } catch { return false; } })();
let side = null, toggle = null, drawn = '';

// Whatever is made while a Collection is open goes into it, wherever in the page it was started.
const MAKES = /^\/api\/(image|video|director\/render)$/;
outgoing.before = (method, path, body) => {
  const open = app.currentCollection();
  return method === 'POST' && open && MAKES.test(path) && !(body.collections || []).length ? { ...body, collections: [open] } : body;
};

function build() {
  side = document.createElement('aside'); side.className = 'side'; side.id = 'side'; side.setAttribute('aria-label', 'Collections');
  document.querySelector('main.feed').before(side);
  toggle = document.createElement('button'); toggle.className = 'btn ghost'; toggle.id = 'sideToggle';
  toggle.innerHTML = ic('folder', 'sm') + 'Collections'; toggle.title = 'Show your collections beside the feed'; toggle.onclick = () => setShut(false);
  document.querySelector('.feedbar').prepend(toggle);
  side.onclick = e => {
    const more = e.target.closest('[data-more]'), row = e.target.closest('[data-c]');
    if (more) { e.stopPropagation(); app.collectionPop(more, more.dataset.more); }
    else if (e.target.closest('[data-new]')) newCollection();
    else if (e.target.closest('[data-shut]')) setShut(true);
    else if (row) app.openCollection(row.dataset.c);
  };
  side.onkeydown = e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.srow')) { e.preventDefault(); e.target.click(); } };
  // drag a frame from the feed onto a Collection
  document.addEventListener('dragstart', e => {
    const tile = e.target.closest && e.target.closest('article.tile[id^="c_"]'), job = tile && store.byId[tile.id.slice(2)];
    if (job && isMedia(job)) { e.dataTransfer.setData(DRAG, job.id); e.dataTransfer.effectAllowed = 'copy'; }
  });
  const target = e => [...e.dataTransfer.types].includes(DRAG) ? e.target.closest('.srow[data-c]:not([data-c=""])') : null;
  side.ondragover = e => { const row = target(e); side.querySelectorAll('.srow.over').forEach(r => r !== row && r.classList.remove('over')); if (row) { e.preventDefault(); row.classList.add('over'); } };
  side.ondragleave = e => { if (!side.contains(e.relatedTarget)) side.querySelectorAll('.srow.over').forEach(r => r.classList.remove('over')); };
  side.ondrop = async e => {
    const row = target(e); side.querySelectorAll('.srow.over').forEach(r => r.classList.remove('over'));
    if (!row) return;
    e.preventDefault();
    const id = e.dataTransfer.getData(DRAG), name = row.dataset.c, have = (store.byId[id] || {}).collections || [];
    if (have.includes(name)) { toast(`Already in ${name}.`); return; }
    try { await post(`/api/jobs/${id}/collections`, { names: [...have, name] }); toast(`Added to ${name}.`, 'ok'); refresh(); } catch (err) { fail(err); }
  };
  WIDE.addEventListener('change', () => { drawn = ''; draw(); });
}
function setShut(v) { shut = v; try { localStorage.setItem(SHUT_KEY, v ? '1' : '0'); } catch { /* private window */ } drawn = ''; draw(); }
async function newCollection() {
  const name = await askText('New collection', 'e.g. Fox short', 'Create');
  if (name) { const made = app.addCollection(name); toast(`${made} is open. What you make now goes into it.`, 'ok'); }
}
const inside = name => store.jobs.filter(j => isMedia(j) && (j.collections || []).includes(name)).length + store.scenes.filter(s => (s.collections || []).includes(name)).length;

// Each refresh: the list follows the Library. Frames are made draggable as they appear.
export function draw() {
  if (!side) build();
  const on = WIDE.matches && !shut, open = app.currentCollection(), names = app.collectionNames();
  document.body.classList.toggle('has-side', on);
  toggle.classList.toggle('hidden', on || !WIDE.matches);
  if (on) document.querySelectorAll('article.tile[id^="c_"]:not([draggable])').forEach(t => { t.draggable = true; });
  if (!on) return;
  const row = (name, label, count) => `<div class="srow ${name === open ? 'active' : ''}" data-c="${esc(name)}" role="button" tabindex="0" ${name === open ? 'aria-current="true"' : ''}>
      ${ic(name ? 'folder' : 'grid', 'sm')}<span class="sn">${esc(label)}</span><span class="num">${count}</span>
      ${name ? `<button class="btn icon ghost" data-more="${esc(name)}" aria-label="Rename or remove ${esc(name)}" title="Rename or remove">${ic('more', 'sm')}</button>` : ''}</div>`;
  const html = `<div class="sh"><b>Collections</b><button class="btn icon ghost" data-shut aria-label="Hide collections" title="Hide">${ic('left', 'sm')}</button></div>
    ${row('', 'Everything', store.jobs.filter(isMedia).length)}
    ${names.map(n => row(n, n, inside(n))).join('')}
    <button class="srow new" data-new>${ic('plus', 'sm')}<span class="sn">New collection</span></button>
    <p class="sidenote">${open ? `What you make now goes into <b>${esc(open)}</b>. Choose Everything to stop filing.` : 'Open a collection and what you make goes into it. Drag a frame here to add it to one.'}</p>`;
  if (html !== drawn) { side.innerHTML = html; drawn = html; }
}

onRefresh(draw);
