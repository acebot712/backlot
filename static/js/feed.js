// The Library feed: Generations as a contact sheet of numbered frames, grouped by day, with filters,
// failure slips and the per-frame quick actions.
import { app, provide } from './app.js';
import { store, loadScenes } from './store.js';
import { post, del } from './api.js';
import { aspectName, SURPRISE } from './catalog.js';
import { $, esc, ic, openPop, closePop, optList, fmtTime, approx, ask, askText, toast, fail } from './ui.js';
import { isActive, isLayout, soundedIds, isMedia, promptOf, searchText, took, remaining, queuePos, waitBefore, friendlyStage, allCollections, sceneMatches } from './jobs.js';
import { frameNo, isJustPicked, isSeen } from './marks.js';
import { refresh } from './poll.js';

// ---------- filters
let view = 'all', query = '', sortBy = 'new', collFilter = '';
const filtersActive = () => query || collFilter || view !== 'all';
function setView(v) { view = v; document.querySelectorAll('#views button').forEach(b => b.classList.toggle('active', b.dataset.f === v)); refresh(); }
function clearFilters() { query = ''; $('q').value = ''; collFilter = ''; $('collFilter').value = ''; setView('all'); }
document.querySelectorAll('#views button').forEach(b => b.onclick = () => setView(b.dataset.f));
$('q').addEventListener('input', e => { query = e.target.value.toLowerCase().trim(); refresh(); });
$('sortSel').onchange = e => { sortBy = e.target.value; $('days').innerHTML = ''; refresh(); };
$('collFilter').onchange = e => { collFilter = e.target.value; refresh(); };
// A Collection exists on the server only while something is in it. One the Creator has just made is remembered here
// (in this browser) until its first Generation arrives, so it can be opened and worked in while still empty.
const EMPTY_KEY = 'backlot.emptyCollections';
const emptyOnes = new Set((() => { try { return JSON.parse(localStorage.getItem(EMPTY_KEY)) || []; } catch { return []; } })());
const saveEmpty = () => { try { localStorage.setItem(EMPTY_KEY, JSON.stringify([...emptyOnes])); } catch { /* private window */ } };
const same = (a, b) => a.toLowerCase() === b.toLowerCase();
export function collectionNames() {
  const used = allCollections();
  let changed = false;
  emptyOnes.forEach(n => { if (used.some(u => same(u, n))) { emptyOnes.delete(n); changed = true; } });   // it has its first Generation
  if (changed) saveEmpty();
  return [...used, ...emptyOnes].sort((a, b) => a.localeCompare(b));
}
export const currentCollection = () => collFilter;
export function openCollection(name) { collFilter = name || ''; $('collFilter').dataset.key = ''; refresh(); }
export function addCollection(name) {
  name = name.trim().slice(0, 40);
  if (!name) return '';
  const have = collectionNames().find(n => same(n, name));
  if (!have) { emptyOnes.add(name); saveEmpty(); }
  openCollection(have || name);
  return have || name;
}
// Rename or remove the Collection the feed is filtered to (the button sits beside the filter while one is chosen).
let popFor = '';   // the Collection the open menu is about
export function collectionPop(el, name = collFilter) {
  popFor = name;
  openPop(el, optList([{ h: name },
    { label: 'Rename', icon: 'wand', on: 'app.renameCollection()' },
    { label: 'Remove collection', icon: 'trash', on: 'app.removeCollection()' }]));
}
// After a rename or a removal: the feed follows only when it was showing that Collection.
async function collectionsChanged(from, to) {
  if (same(collFilter, from)) collFilter = to;
  $('collFilter').dataset.key = ''; await loadScenes(); await refresh(); $('collFilter').value = collFilter;
}
async function renameCollection() {
  const from = popFor || collFilter; closePop();
  const to = await askText('Rename collection', from, 'Rename', false, from);
  if (!to || to === from) return;
  try {
    let name = to.trim().slice(0, 40);
    if (emptyOnes.has(from)) { emptyOnes.delete(from); if (!allCollections().some(u => same(u, name))) emptyOnes.add(name); saveEmpty(); }
    else name = (await post('/api/collections/rename', { name: from, to })).name;
    await collectionsChanged(from, name); toast(`Renamed to ${name}.`, 'ok');
  } catch (e) { fail(e); }
}
async function removeCollection() {
  const name = popFor || collFilter; closePop();
  if (!await ask(`Remove the collection ${name}?`, 'Everything in it stays in your Library; only the collection goes.', 'Remove', true)) return;
  try {
    if (emptyOnes.has(name)) { emptyOnes.delete(name); saveEmpty(); }
    else await del('/api/collections?name=' + encodeURIComponent(name));
    await collectionsChanged(name, ''); toast('Collection removed.');
  } catch (e) { fail(e); }
}
export function drawCollFilter() {
  const names = collectionNames(), sel = $('collFilter'), key = names.join('|') + '>' + collFilter;
  sel.classList.toggle('hidden', !names.length);
  let more = $('collMore');
  if (!more) {
    more = document.createElement('button'); more.id = 'collMore'; more.className = 'btn icon ghost'; more.innerHTML = ic('more', 'sm');
    more.title = 'Rename or remove this collection'; more.setAttribute('aria-label', more.title); more.onclick = () => collectionPop(more);
    sel.after(more);
  }
  more.classList.toggle('hidden', !collFilter || !names.includes(collFilter));
  if (sel.dataset.key === key) return;
  sel.dataset.key = key;
  if (collFilter && !names.includes(collFilter)) collFilter = '';
  sel.innerHTML = '<option value="">All collections</option>' + names.map(n => `<option ${n === collFilter ? 'selected' : ''}>${esc(n)}</option>`).join('');
}

// ---------- frame shape: photo-shaped frames learn their aspect when the image loads
const arSeen = {};
function aspectOf(job) {
  if (arSeen[job.id]) return arSeen[job.id].join(' / ');
  const a = aspectName(job.params.size);
  if (!a || a === 'ref' || !/^\d+:\d+$/.test(a)) return null;
  const [w, h] = a.split(':'); return `${w} / ${h}`;
}
function arWeight(job) { const a = aspectOf(job); if (!a) return 1; const [w, h] = a.split(' / ').map(Number); return +(w / h).toFixed(3); }
function fitFrame(img) {
  const t = img.closest('.tile'); if (!t || !img.naturalWidth || arSeen[t.id.slice(2)]) return;
  arSeen[t.id.slice(2)] = [img.naturalWidth, img.naturalHeight];
  t.style.setProperty('--g', (img.naturalWidth / img.naturalHeight).toFixed(3)); img.parentNode.style.setProperty('--ar', `${img.naturalWidth} / ${img.naturalHeight}`);
}

// ---------- the grease-pencil loop drawn round a liked frame
function greaseLoop(id) {
  return `<svg class="grease ${isJustPicked(id) ? 'draw' : ''}" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <path d="M52 3C78 2 97 14 97 47c0 33-21 50-50 50C18 97 3 79 3 50 3 22 20 4 49 4c9 0 17 2 24 6" pathLength="1"/></svg>`;
}

// ---------- tiles
const KIND_TAG = { director: 'SHOT', assemble: 'SCENE', extend: 'LONGER', sound: 'SOUND', animate: 'MOTION' };
function tile(job, ej) {
  const ar = aspectOf(job), style = ar ? `style="--ar:${ar}"` : '', weight = `style="--g:${job.type === 'plan' ? 1.6 : arWeight(job)}"`;
  if (isMedia(job)) return frameTile(job, ej, style, weight);
  if (job.type === 'plan' && job.status === 'done') return `<article class="tile plan" id="c_${job.id}" ${weight}>${app.planBox(job)}</article>`;
  if (isActive(job)) return developingTile(job, style, weight);
  return slipTile(job);
}
// a finished Generation: a numbered frame with its quick actions
function frameTile(job, ej, style, weight) {
  const id = job.id;
  const media = job.result.kind === 'image' || job.type === 'image'
    ? `<img src="${job.result.url}" alt="${esc(promptOf(job).slice(0, 120))}" loading="lazy" decoding="async" onload="app.fitFrame(this)">`
    : `<video src="${job.result.url}#t=0.1" muted loop playsinline preload="metadata"></video>`;
  const tags = [];
  if (job.type !== 'image') tags.push(`<span class="tag">${ic(job.type === 'director' ? 'clap' : 'video', 'sm')}${job.params.seconds && job.params.seconds !== 'auto' ? job.params.seconds + ' s' : ''}</span>`);
  else if (job.versions && job.versions.length > 1) tags.push(`<span class="tag">${ic('layers', 'sm')}${job.vidx + 1}/${job.versions.length}</span>`);
  const edit = ej ? `<div class="editing">${ej.status === 'queued' ? 'Edit waiting in line' : esc(ej.stage || 'Editing')}<div class="bar" style="width:70%"><div style="width:${Math.round((ej.progress || 0) * 100)}%"></div></div></div>` : '';
  const kindTag = job.type === 'image' ? (job.params.quality === 'max' ? 'BEST' : 'IMAGE') : KIND_TAG[job.type] || 'VIDEO';
  return `<article class="tile done media-tile ${job.liked ? 'picked' : ''}" id="c_${id}" ${weight} data-open="${id}" tabindex="0" aria-label="Frame ${frameNo(job)}: ${esc(promptOf(job).slice(0, 80))}">
    <div class="tmedia" ${style}>${media}${tags.join('')}
      <button class="like ${job.liked ? 'on' : ''}" data-like="${id}" aria-label="${job.liked ? 'Unlike' : 'Like this one'}" title="${job.liked ? 'Liked. Click to unlike' : 'Like this one (L)'}">${ic(job.liked ? 'heartf' : 'heart')}</button>
      <div class="tover"><p>${esc(promptOf(job))}</p><div class="tacts">
        ${job.type === 'image' ? `<button data-act="animate" title="Turn into a video">${ic('play')}</button>` : ''}
        <button data-act="vary" title="More like this">${ic('shuffle')}</button>
        <button data-act="more" title="More">${ic('more')}</button></div></div>${edit}</div>
    <div class="rebate num"><span class="fno">${frameNo(job)}</span>${!isSeen(id) ? '<span class="new">NEW</span>' : ''}<span class="rk">${kindTag}</span></div>
    ${job.liked ? greaseLoop(id) : ''}</article>`;
}
// queued or running: the safelight card with progress and time left
function developingTile(job, style, weight) {
  const id = job.id;
  const pct = Math.round((job.progress || 0) * 100);
  const label = job.status === 'queued' ? `Waiting · #${queuePos(job) + 1} in line` : `Developing · ${esc(friendlyStage(job.stage))}`;
  const t = job.status === 'running' && job.started ? `${fmtTime(Date.now() / 1000 - job.started)} · ${approx(remaining(job))} left` : `starts after ${approx(waitBefore(job))}`;
  return `<article class="tile active ${job.status}" id="c_${id}" ${weight}><div class="skel" ${style}>
    <div class="stage"><span class="pulse"></span>${label}</div>
    <div class="p">${esc(promptOf(job))}</div>
    ${job.status === 'running' ? `<div class="bar"><div style="width:${pct}%"></div></div>` : ''}
    <div class="row num">${ic(job.type === 'image' ? 'image' : job.type === 'plan' ? 'clap' : 'video', 'sm')} ${t}<button class="btn" data-act="cancel">Cancel</button></div></div></article>`;
}
function slipTile(job) {
  const id = job.id, failed = job.status === 'failed';
  // a slip, not a frame: small, so failures never crowd out the work
  return `<article class="tile slip ${job.status}" id="c_${id}" title="${esc(failed && job.error ? job.error.split('\n')[0] : '')}">
    ${ic(failed ? 'alert' : 'x', 'sm')}<span class="st">${failed ? 'Didn\'t finish' : 'Cancelled'}</span><span class="fp">${esc(promptOf(job))}</span>
    <button class="btn icon ghost" data-act="retry" title="Try again">${ic('retry', 'sm')}</button>
    <button class="btn icon ghost" data-act="reuse" title="Change the idea first">${ic('wand', 'sm')}</button>
    <button class="btn icon ghost" data-act="dismiss" title="Dismiss">${ic('x', 'sm')}</button></article>`;
}
// A tile is redrawn only when something it shows has changed.
function tileKey(job, ej) {
  return [job.status, job.status === 'running' ? (job.stage || '') + Math.round((job.progress || 0) * 50) + Math.round((Date.now() / 1000 - (job.started || 0)) / 5) : '',
          job.status === 'queued' ? queuePos(job) : '', job.vidx ?? '', job.versions ? job.versions.length : 0, job.liked ? 1 : 0,
          ej ? ej.status + ej.stage + Math.round((ej.progress || 0) * 50) : '', job.rendered || '', job.result && job.result.url || '',
          app.isPlanOpen(job.id) ? 'open' : '', isSeen(job.id) ? 's' : '', frameNo(job), isJustPicked(job.id) ? 'j' : ''].join('|');
}
const rendered = {};   // tile id -> the key it was last drawn with

// ---------- the feed
function dayLabel(ts) {
  const d = new Date(ts * 1000), now = new Date(), a = new Date(d.getFullYear(), d.getMonth(), d.getDate()), b = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = Math.round((b - a) / 864e5);
  if (days === 0) return ['today', 'Today'];
  if (days === 1) return ['yesterday', 'Yesterday'];
  return [a.toISOString().slice(0, 10), d.toLocaleDateString(undefined, { weekday: days < 7 ? 'long' : undefined, month: 'long', day: 'numeric', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' })];
}
let shownList = [];
const visibleMedia = () => shownList;
const openSlips = new Set();
function toggleSlips(k) { openSlips.has(k) ? openSlips.delete(k) : openSlips.add(k); refresh(); }

// Generations the filters let through, in the chosen order (edits in progress show on their image instead).
function visibleJobs() {
  const sounded = soundedIds(store.jobs);
  return store.jobs.filter(j => j.type !== 'enhance' && j.type !== 'outline' && !isLayout(j) && !(j.params.sound && j.type === 'video' && sounded.has(j.id)) && !(j.params.edit_of && isActive(j)) && !(j.type === 'plan' && j.rendered && !app.isPlanOpen(j.id)))
    .filter(j => view === 'all' || (view === 'liked' ? j.liked : view === 'video' ? j.type !== 'image' : j.type === 'image'))
    .filter(j => !collFilter || (j.collections || []).includes(collFilter))
    .filter(j => !query || searchText(j).includes(query))
    .sort((a, b) => sortBy === 'old' ? a.created - b.created : sortBy === 'liked' ? (b.liked ? 1 : 0) - (a.liked ? 1 : 0) || b.created - a.created
                  : sortBy === 'slow' ? took(b) - took(a) : b.created - a.created);
}
const editsInProgress = () => Object.fromEntries(store.jobs.filter(j => j.params.edit_of && isActive(j)).map(j => [j.params.edit_of, j]));
// Scenes show up in search and collection filters too.
function drawSceneHits() {
  const sh = (query || collFilter) ? store.scenes.filter(x => (!collFilter || (x.collections || []).includes(collFilter)) && (!query || sceneMatches(x, query))) : [];
  const box = $('scenehits'), key = sh.map(x => x.id + x.name).join();
  if (box.dataset.k !== key) {
    box.dataset.k = key;
    box.innerHTML = sh.length ? `<div class="scenehits">${ic('film', 'sm')}<span>Scenes:</span>${sh.map(x => `<button class="spark" onclick="app.openScenes('${x.id}')">${esc(x.name)}</button>`).join('')}</div>` : '';
  }
  return sh.length;
}
// Day groups for date sorts, one group otherwise; failed and cancelled jobs become slips.
function groupJobs(vis) {
  const groups = [];
  for (const j of vis) {
    const [k, l] = sortBy === 'new' || sortBy === 'old' ? dayLabel(j.created) : ['all', sortBy === 'liked' ? 'Liked first' : 'Longest render first'];
    let g = groups[groups.length - 1];
    if (!g || g.k !== k) groups.push(g = { k, l, items: [], slips: [] });
    (j.status === 'failed' || j.status === 'cancelled' ? g.slips : g.items).push(j);
  }
  return groups;
}
function daySection(g, gi) {
  const root = $('days');
  let sec = $('d_' + g.k);
  if (!sec) { sec = document.createElement('section'); sec.className = 'day'; sec.id = 'd_' + g.k; sec.innerHTML = '<h2></h2><div class="grid"></div><div class="slips"></div>'; }
  if (root.children[gi] !== sec) root.insertBefore(sec, root.children[gi] || null);
  return sec;
}
export function drawFeed() {
  const vis = visibleJobs(), edits = editsInProgress();
  shownList = vis.filter(isMedia);
  $('count').textContent = vis.length ? `${vis.length} ${vis.length === 1 ? 'item' : 'items'}` : '';
  const sceneHits = drawSceneHits();
  drawEmpty(vis.length === 0 && !sceneHits);
  const groups = groupJobs(vis), want = new Set(groups.map(g => 'd_' + g.k));
  [...$('days').children].forEach(c => { if (!want.has(c.id)) c.remove(); });
  groups.forEach((g, gi) => {
    const sec = daySection(g, gi), n = g.items.filter(isMedia).length;
    sec.querySelector('h2').innerHTML = `${esc(g.l)}<span class="num">${n} ${n === 1 ? 'frame' : 'frames'}</span>`;
    drawSlips(sec.querySelector('.slips'), g);
    drawGrid(sec.querySelector('.grid'), g.items, edits);
  });
}
function drawSlips(sl, g) {
  const nf = g.slips.filter(j => j.status === 'failed').length, nc = g.slips.length - nf;
  const sk = g.slips.map(j => j.id).join() + openSlips.has(g.k);
  if (sl.dataset.k === sk) return;
  sl.dataset.k = sk;
  sl.innerHTML = !g.slips.length ? '' : `<button class="slipline" onclick="app.toggleSlips('${g.k}')">${ic(nf ? 'alert' : 'x', 'sm')}
    ${[nf && `${nf} didn't finish`, nc && `${nc} cancelled`].filter(Boolean).join(', ')}<span>${openSlips.has(g.k) ? 'Hide' : 'Show'}</span></button>` +
    (openSlips.has(g.k) ? g.slips.map(j => tile(j)).join('') : '');
}
function drawGrid(grid, items, edits) {
  const ids = new Set(items.map(j => 'c_' + j.id));
  [...grid.children].forEach(c => { if (!ids.has(c.id)) c.remove(); });
  items.forEach((job, i) => {
    let el = $('c_' + job.id); const ej = edits[job.id], key = tileKey(job, ej);
    if (el && el.parentNode !== grid) el = null;
    if (!el || rendered[job.id] !== key) {
      // never clobber a plan being edited: a field has focus (a clicked button also has focus, and must still redraw)
      if (el && job.type === 'plan' && el.contains(document.activeElement) && document.activeElement.matches('input, textarea, select')) { rendered[job.id] = key; }
      else {
        const tmp = document.createElement('div'); tmp.innerHTML = tile(job, ej).trim();
        const fresh = tmp.firstElementChild;
        if (el) el.replaceWith(fresh); else grid.appendChild(fresh);
        el = fresh; rendered[job.id] = key;
      }
    }
    if (grid.children[i] !== el) grid.insertBefore(el, grid.children[i] || null);
  });
}
function drawEmpty(on) {
  const e = $('empty'); e.classList.toggle('hidden', !on);
  if (!on) return;
  e.innerHTML = collFilter && !query && view === 'all'
    ? `${ic('folder', 'lg')}<h3>${esc(collFilter)} is empty</h3><p>Whatever you make while this collection is open goes into it. You can also drag a frame onto it from Everything.</p>`
    : filtersActive()
    ? `${ic('search', 'lg')}<h3>Nothing matches</h3><p>No results for these filters. Clear the search or pick another view.</p>
       <div class="sugg"><button class="btn" onclick="app.clearFilters()">Clear filters</button></div>`
    : ((store.opt || {}).setup || {}).image === false
    ? `<img src="/static/icon.png" alt="" width="56" height="56"><h3>One step left: the models</h3>
       <p>Backlot is installed, but its image model is not on this Mac yet, so nothing can be made. ${esc(store.opt.setup.messages.image)}</p>
       <p>Setup carries on from where it stopped. When it finishes, reload this page.</p>`
    : `<img src="/static/icon.png" alt="" width="56" height="56"><h3>Your first frame starts with an idea</h3>
       <p>Describe anything you can imagine, or start from one of these. Backlot makes it right here on your Mac, then you can bring it to life, change any part of it, or turn it into a short film.</p>
       <div class="sugg">${SURPRISE.image.slice(0, 3).map(s => `<button class="btn" onclick="app.usePrompt(this.textContent)">${esc(s)}</button>`).join('')}
         <button class="btn" onclick="app.setMode('image');app.surprise()">${ic('dice', 'sm')}Surprise me</button>
         <button class="btn" onclick="app.openLib('templates')">${ic('book', 'sm')}Templates</button></div>`;
}

// ---------- tile interactions (one delegated handler)
const TILE_ACTIONS = { animate: 'animateJob', cancel: 'cancelJob', retry: 'retryJob', reuse: 'reuse', dismiss: 'removeJob' };
$('days').addEventListener('click', e => {
  const t = e.target.closest('.tile'); if (!t) return;
  const id = t.id.slice(2);
  if (e.target.closest('[data-like]')) { e.stopPropagation(); app.likeJob(id); return; }
  const a = e.target.closest('[data-act]');
  if (a) {
    e.stopPropagation();
    if (a.dataset.act === 'vary') app.variationPop(a, id);
    else if (a.dataset.act === 'more') morePop(a, id);
    else app[TILE_ACTIONS[a.dataset.act]](id);
    return;
  }
  if (t.dataset.open) app.openViewer(id);
});
$('days').addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.dataset && e.target.dataset.open) app.openViewer(e.target.dataset.open); });
$('days').addEventListener('mouseover', e => { const v = e.target.closest('.tile video'); if (v && v.paused) v.play().catch(() => {}); });
$('days').addEventListener('mouseout', e => { const v = e.target.closest('.tile video'); if (v && !e.relatedTarget?.closest?.('#' + CSS.escape(v.closest('.tile').id))) v.pause(); });

function morePop(el, id) {
  const j = store.byId[id];
  openPop(el, optList([
    { label: 'Open', icon: 'eye', on: `app.closePop();app.openViewer('${id}')` },
    { label: 'Reuse prompt and settings', icon: 'reuse', on: `app.closePop();app.reuse('${id}')` },
    j.type === 'image' && { label: 'Use as reference or frame', icon: 'image', on: `app.useResult('${id}')` },
    { label: 'Add to collection', icon: 'book', on: `app.collectPop(null,'${id}')` },
    { label: 'Download', icon: 'down', on: `app.closePop();app.downloadJob('${id}')` },
    { label: 'Show in Finder', icon: 'folder', on: `app.closePop();app.reveal('${id}')` },
    { label: 'Delete', icon: 'trash', on: `app.closePop();app.deleteJob('${id}')` }].filter(Boolean)));
}

provide('feed', { fitFrame, toggleSlips, clearFilters, tileKey, visibleMedia, renameCollection, removeCollection,
  collectionNames, currentCollection, openCollection, addCollection, collectionPop });
