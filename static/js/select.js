// Choosing several Generations in the feed to act on them together: add to a Collection, like, download, delete.
// "Select" above the feed starts it (so does Cmd-click or Ctrl-click on a frame); then a click on a frame picks it,
// Shift-click picks everything between, and a bar above the composer holds what can be done. Esc or Done ends it.
import { app, provide } from './app.js';
import { post, del } from './api.js';
import { store } from './store.js';
import { $, esc, ic, ask, askText, toast, fail, openPop, closePop, optList } from './ui.js';
import { isMedia } from './jobs.js';
import { refresh, onRefresh } from './poll.js';

const chosen = new Set();
let on = false, last = null, bar = null, button = null;

const tileOf = e => e.target.closest && e.target.closest('article.tile[id^="c_"]');
const ids = () => [...chosen].filter(id => store.byId[id] && isMedia(store.byId[id]));
const several = n => `${n} ${n === 1 ? 'item' : 'items'}`;

function build() {
  button = document.createElement('button'); button.className = 'btn ghost'; button.id = 'selToggle';
  button.onclick = () => (on ? stop() : start());
  $('count').before(button);
  bar = document.createElement('div'); bar.className = 'selbar hidden'; bar.id = 'selbar'; bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-label', 'Selected items');
  document.body.appendChild(bar);
  bar.onclick = e => { const b = e.target.closest('[data-do]'); if (b) actions[b.dataset.do](b); };
  // capture, so a pick never also opens the viewer or presses a button on the frame
  $('days').addEventListener('click', e => {
    const tile = tileOf(e), job = tile && store.byId[tile.id.slice(2)];
    if (!job || !isMedia(job) || !(on || e.metaKey || e.ctrlKey)) return;
    e.preventDefault(); e.stopPropagation();
    if (!on) start();
    pick(job.id, e.shiftKey);
  }, true);
  addEventListener('keydown', e => {
    if (!on || (e.target.closest && e.target.closest('input, textarea, select, .dialog, .pop'))) return;
    if (e.key === 'Escape') { e.stopPropagation(); stop(); }
    else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'a') { e.preventDefault(); actions.all(); }
  }, true);
}
function start() { on = true; draw(); }
function stop() { on = false; chosen.clear(); last = null; closePop(); draw(); }
function pick(id, range) {
  const shown = app.visibleMedia().map(j => j.id);
  if (range && last && shown.includes(last) && shown.includes(id)) {
    const [a, b] = [shown.indexOf(last), shown.indexOf(id)].sort((x, y) => x - y);
    shown.slice(a, b + 1).forEach(x => chosen.add(x));
  } else if (chosen.has(id)) chosen.delete(id); else chosen.add(id);
  last = id; draw();
}
// One request per item, in turn; returns how many went through and the first refusal, if any.
async function each(list, call) {
  let done = 0, first = null;
  for (const id of list) { try { await call(id, store.byId[id]); done++; } catch (e) { first = first || e; } }
  await refresh();
  if (first) fail(new Error(`${done} of ${list.length} done. ${first.message}`));
  return done;
}
const actions = {
  all() { app.visibleMedia().forEach(j => chosen.add(j.id)); draw(); },
  none() { chosen.clear(); last = null; draw(); },
  done() { stop(); },
  collect(el) {
    const names = app.collectionNames();
    openPop(el, '<h4>Add to a collection</h4>' + optList([
      ...names.map((n, i) => ({ label: n, icon: 'folder', on: `app.selectionInto(${i})` })),
      { label: 'New collection', icon: 'plus', on: 'app.selectionInto(-1)' }]));
  },
  async uncollect() {
    const name = app.currentCollection(), list = ids();
    const n = await each(list, (id, j) => post(`/api/jobs/${id}/collections`, { names: (j.collections || []).filter(c => c !== name) }));
    if (n) toast(`Took ${several(n)} out of ${name}.`, 'ok');
    chosen.clear(); draw();
  },
  async like() {
    const list = ids(), want = !list.every(id => store.byId[id].liked);   // like them all, or unlike when every one already is
    const n = await each(list.filter(id => !!store.byId[id].liked !== want), id => post(`/api/jobs/${id}/like`));
    toast(n ? `${want ? 'Liked' : 'Unliked'} ${several(n)}.` : 'Nothing to change.', 'ok'); draw();
  },
  download() { ids().forEach((id, i) => setTimeout(() => app.downloadJob(id), i * 250)); },   // spaced, so the browser keeps every file
  async trash() {
    const list = ids();
    if (!await ask(`Delete ${several(list.length)}?`, `${list.length === 1 ? 'It moves' : 'They move'} to the Trash, with every version, so you can still restore ${list.length === 1 ? 'it' : 'them'} from there.`, 'Move to Trash', true)) return;
    const n = await each(list, id => del(`/api/jobs/${id}?trash=true`));
    if (n) toast(`Moved ${several(n)} to the Trash.`);
    chosen.clear(); draw();
  },
};
async function selectionInto(i) {
  closePop();
  let name = i < 0 ? await askText('New collection', 'e.g. Fox short', 'Create') : app.collectionNames()[i];
  if (!name) return;
  name = name.trim().slice(0, 40);
  const list = ids();
  const n = await each(list.filter(id => !(store.byId[id].collections || []).includes(name)), (id, j) => post(`/api/jobs/${id}/collections`, { names: [...(j.collections || []), name] }));
  toast(n ? `Added ${several(n)} to ${name}.` : `Already in ${name}.`, 'ok'); draw();
}

// Each refresh: the marks follow the feed (frames are redrawn), and anything that left the Library leaves the choice.
export function draw() {
  if (!bar) build();
  [...chosen].forEach(id => { if (!store.byId[id] || !isMedia(store.byId[id])) chosen.delete(id); });
  const n = chosen.size, open = app.currentCollection();
  document.body.classList.toggle('selecting', on);
  button.innerHTML = on ? 'Done' : ic('check', 'sm') + 'Select';
  button.title = on ? 'Stop selecting (Esc)' : 'Choose several frames to act on together (or Cmd-click a frame)';
  document.querySelectorAll('article.tile.picked').forEach(t => { if (!chosen.has(t.id.slice(2))) { t.classList.remove('picked'); t.removeAttribute('aria-selected'); } });
  chosen.forEach(id => { const t = $('c_' + id); if (t) { t.classList.add('picked'); t.setAttribute('aria-selected', 'true'); } });
  bar.classList.toggle('hidden', !on);
  if (!on) return;
  const b = (what, icon, label, title = '') => `<button class="btn ${what === 'trash' ? 'danger' : ''}" data-do="${what}" ${n ? '' : 'disabled'} title="${esc(title)}">${ic(icon, 'sm')}${esc(label)}</button>`;
  const html = `<span class="num">${n ? several(n) + ' selected' : 'Click frames to select them'}</span>
    ${b('collect', 'folder', 'Add to collection')}${open ? b('uncollect', 'x', 'Take out of ' + open) : ''}${b('like', 'heart', 'Like')}${b('download', 'down', 'Download')}${b('trash', 'trash', 'Delete')}
    <span class="sep"></span><button class="btn ghost" data-do="all" title="Everything the feed is showing (Cmd-A)">Select all</button>${n ? '<button class="btn ghost" data-do="none">Clear</button>' : ''}
    <button class="btn ghost" data-do="done" title="Esc">Done</button>`;
  if (bar.dataset.html !== html) { bar.innerHTML = html; bar.dataset.html = html; }
}

provide('select', { selectionInto });
onRefresh(draw);
