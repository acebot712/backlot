// Scenes: several Director shots joined into one short film, in a side panel.
import { raw, api, post, patch, del } from './api.js';
import { store, loadScenes } from './store.js';
import { CAMS, cap } from './catalog.js';
import { $, esc, ic, toast, fail, ask, askText, askChoices, openPop, closePop, optList, openDrawer, closeDrawer, approx } from './ui.js';
import { isActive, isMedia, remaining, shotThumb, canExtend } from './jobs.js';
import { refresh } from './poll.js';
import { openPlan } from './plans.js';
import { closeViewer } from './viewer.js';
import { closeQueue } from './queue.js';
import { closeLib } from './library.js';
import { collectionsPop } from './actions.js';

const DRAWER = 'sdrawer';
export const sceneOf = shotId => store.scenes.find(sc => sc.entries.some(e => e.shot === shotId));
// Every word of the query appears in the Scene's name, collections or one of its shots.
export function sceneMatches(x, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = [x.name, ...(x.collections || []), ...x.entries.flatMap(e => [e.title, e.what, e.prompt])].filter(Boolean).join(' ').toLowerCase();
  return words.every(w => hay.includes(w));
}

let openSceneId = null, sceneQuery = '', sceneKey = '';
export const scenesOpen = () => !!$(DRAWER);
async function startScene(id) {
  try { const sc = await post('/api/scenes', { from_job: id }); await loadScenes(); closeViewer(); openScenes(sc.id); toast('Scene started with this shot. Add what happens next.', 'ok'); }
  catch (e) { fail(e); }
}
export async function openScenes(id = null) {
  closeQueue(); closeLib(); openSceneId = id;
  await loadScenes();
  openDrawer(DRAWER, 'Scenes', true, closeScenes);
  drawScenes(true);
}
export function closeScenes() { closeDrawer(DRAWER); openSceneId = null; }
function showScene(id) { openSceneId = id; drawScenes(true); }
function setSceneQuery(q) {
  sceneQuery = q; drawScenes(true);
  setTimeout(() => { const el = $('sQ'); el.focus(); el.setSelectionRange(el.value.length, el.value.length); });
}

export function drawScenes(force = false) {
  const d = $(DRAWER); if (!d) return;
  const sc = openSceneId && store.scenesById[openSceneId];
  const key = JSON.stringify(sc || store.scenes.map(x => [x.id, x.name, x.entries.length, x.pending.length, x.collections])) + store.jobs.filter(isActive).length + sceneQuery;
  if (!force && key === sceneKey) return;
  if (!force && d.contains(document.activeElement) && document.activeElement.matches('textarea, input, select')) return;   // never clobber typing
  sceneKey = key;
  d.innerHTML = sc ? sceneDetail(sc) : sceneList();
}
function sceneList() {
  const list = store.scenes.filter(x => sceneMatches(x, sceneQuery));
  return `<div class="dh"><b>Scenes</b><span class="muted">short films from Director shots</span><button class="btn icon ghost" onclick="app.closeScenes()" aria-label="Close">${ic('x')}</button></div><div class="db">` +
    (store.scenes.length > 2 || sceneQuery ? `<div class="row" style="padding:10px 12px 0"><label class="search" style="flex:1"><svg class="i"><use href="#i-search"/></svg><span class="sr">Search scenes</span>
      <input class="field" id="sQ" type="search" placeholder="Search scenes and their shots" value="${esc(sceneQuery)}" oninput="app.setSceneQuery(this.value)"></label></div>` : '') +
    (list.length ? list.map(x => `<button class="scard" onclick="app.showScene('${x.id}')"><div class="sstrip">${x.entries.slice(0, 5).map(e => `<img src="${e.final || shotThumb(store.byId[e.shot]) || ''}" alt="">`).join('')}</div>
        <b>${esc(x.name)}</b><small>${x.entries.length} ${x.entries.length === 1 ? 'shot' : 'shots'}${x.pending.length ? ` · ${x.pending.length} in progress` : ''}${x.assemblies.length ? ' · film made' : ''}${x.entries.some(e => e.broken) ? ' · needs a fix' : ''}${(x.collections || []).length ? ' · ' + esc(x.collections.join(', ')) : ''}</small></button>`).join('')
      : store.scenes.length ? `<div class="qempty">No scene matches "${esc(sceneQuery)}".</div>`
      : `<div class="qempty">A Scene is a short film: several Director shots, one after another. Open any Director shot and choose <b>Make it a scene</b> to start one.</div>`) + '</div>';
}
function shotStrip(sc) {
  const n = sc.entries.length;
  const btn = (on, icon, title, label, disabled = false) => `<button class="btn icon ghost" ${disabled ? 'disabled' : ''} onclick="${on}" title="${title}" aria-label="${label}">${ic(icon, 'sm')}</button>`;
  return `<div class="shots">${sc.entries.map((e, i) => `${i ? `<span class="join ${e.join} ${e.broken ? 'broken' : ''}" title="${e.broken ? 'This shot no longer follows on from the one before' : e.join === 'continue' ? 'Carries on from the frame before' : 'Cuts to a new angle'}">${e.broken ? 'broken' : e.join === 'continue' ? 'carries on' : 'cut'}</span>` : ''}
    <div class="shotwrap ${e.broken ? 'broken' : ''}">
      <button class="shot" onclick="${e.status === 'missing' ? '' : `app.closeScenes();app.openViewer('${e.shot}')`}" title="${esc(e.title || e.what || '')}">${e.final ? `<img src="${e.final}" alt="">` : e.status === 'missing' ? ic('alert') : ic('clap')}<span class="num">${i + 1}</span></button>
      <div class="shotacts">
        ${btn(`app.moveShot('${sc.id}',${i},-1)`, 'left', 'Move earlier', `Move shot ${i + 1} earlier`, i === 0)}
        ${btn(`app.replacePop(this,'${sc.id}','${e.shot}')`, 'retry', 'Swap in another take', `Swap shot ${i + 1}`)}
        ${btn(`app.removeShot('${sc.id}','${e.shot}',${i})`, 'x', 'Take out of the scene', `Take shot ${i + 1} out`, n === 1)}
        ${btn(`app.moveShot('${sc.id}',${i},1)`, 'right', 'Move later', `Move shot ${i + 1} later`, i === n - 1)}
      </div></div>`).join('')}</div>`;
}
function pendingList(sc) {
  if (!sc.pending.length) return '';
  return `<h4>In progress</h4>` + sc.pending.map(p => { const j = store.byId[p.job]; return `<div class="qi"><div class="thumb">${ic(p.type === 'plan' ? 'clap' : p.type === 'extend' ? 'clock' : 'film')}</div><div class="t">
      <p>${p.type === 'extend' ? 'Making the last shot longer' : p.type === 'plan' && p.status === 'done' ? 'A plan is ready for your review' : p.type === 'plan' ? 'Planning the next shot' : 'Rendering the next shot'}</p>
      <small>${p.type === 'extend' ? 'It replaces the last shot when done' : p.join === 'continue' ? 'Carries on from the last frame' : 'New angle'}${j && isActive(j) ? ' · ' + approx(remaining(j)) + ' left' : ''}</small></div>
      ${p.type === 'plan' && p.status === 'done' ? `<button class="btn primary" onclick="app.reviewScenePlan('${p.job}')">Review</button>` : '<span></span>'}</div>`; }).join('');
}
function sceneDetail(sc) {
  const films = sc.assemblies.map(id => store.byId[id]).filter(Boolean);
  const allDone = sc.entries.every(e => e.status === 'done');
  const last = sc.entries[sc.entries.length - 1], lastJob = store.byId[last.shot];
  const lastDone = last.status === 'done' && last.final;
  const extending = sc.pending.some(p => p.type === 'extend');
  const broken = sc.entries.filter(e => e.broken).length;
  return `<div class="dh"><button class="btn icon ghost" onclick="app.showScene(null)" aria-label="All scenes">${ic('left')}</button>
      <b class="sname" title="Rename">${esc(sc.name)}</b><button class="btn icon ghost" onclick="app.renameScene('${sc.id}')" title="Rename this scene" aria-label="Rename">${ic('wand', 'sm')}</button>
      <button class="btn icon ghost" style="margin-left:auto" onclick="app.closeScenes()" aria-label="Close">${ic('x')}</button></div><div class="db">
    <h4>Shots, in order</h4>
    ${broken ? `<div class="snote">${ic('alert', 'sm')}${broken === 1 ? 'One shot no longer follows on' : broken + ' shots no longer follow on'} from the one before it. Move it back, or swap in a new take.</div>` : ''}
    ${shotStrip(sc)}
    ${pendingList(sc)}
    <h4>What happens next?</h4>
    <div class="nextshot">
      <textarea class="field" id="sWhat" rows="3" placeholder="e.g. Foxy hears a bell and runs toward the village lights"></textarea>
      <div class="seg" role="radiogroup" aria-label="How the next shot joins">
        <label><input type="radio" name="sjoin" value="continue" ${lastDone ? 'checked' : 'disabled'}><span><b>Carry on</b><small>starts exactly where the last shot ended</small></span></label>
        <label><input type="radio" name="sjoin" value="cut" ${lastDone ? '' : 'checked'}><span><b>New angle</b><small>same characters and look, a fresh view</small></span></label>
      </div>
      <div class="row"><select class="field" id="sCam" style="width:auto"><option value="auto">Camera: let Backlot choose</option>${CAMS.slice(1).map(([k, l]) => `<option value="${k}">Camera: ${l}</option>`).join('')}</select>
        <button class="btn primary" style="margin-left:auto" onclick="app.addSceneShot('${sc.id}')">${ic('clap', 'sm')}Plan the next shot</button></div>
      ${lastJob && lastDone && !extending ? `<button class="btn ghost" style="align-self:flex-start" onclick="app.extendPop(this,'${last.shot}','${sc.id}')" ${canExtend(lastJob) ? '' : 'disabled title="Not at this size; Medium 16:9 works"'}>${ic('clock', 'sm')}Or make the last shot longer</button>` : ''}
    </div>
    <h4>The film</h4>
    <div class="row" style="padding:0 16px">${allDone ? `<button class="btn primary" onclick="app.assembleScene('${sc.id}')">${ic('film', 'sm')}${films.length ? 'Make the film again' : 'Make the film'}</button>` : '<span class="muted" style="font-size:12.5px">Finish every shot, then make the film.</span>'}</div>
    ${films.map(f => `<div class="qi" ${isMedia(f) ? `style="cursor:pointer" onclick="app.closeScenes();app.openViewer('${f.id}')"` : ''}><div class="thumb">${ic('film')}</div><div class="t"><p>${isMedia(f) ? 'The film' : isActive(f) ? 'Making the film' : cap(f.status)}</p>
      <small class="num">${f.result && f.result.seconds ? Math.round(f.result.seconds) + ' s' : isActive(f) ? approx(remaining(f)) + ' left' : ''}</small></div><span></span></div>`).join('')}
    <div class="row sfoot"><button class="btn" onclick="app.sceneCollectPop(this,'${sc.id}')">${ic('book', 'sm')}${(sc.collections || []).length ? esc(sc.collections.join(', ')) : 'Add to collection'}</button>
      <button class="btn danger" style="margin-left:auto" onclick="app.deleteScene('${sc.id}')">${ic('trash', 'sm')}Delete scene</button></div>
  </div>`;
}

// ---------- building and editing a Scene
async function changed() { await loadScenes(); drawScenes(true); refresh(); }
async function addSceneShot(id) {
  const what = $('sWhat').value.trim();
  if (!what) { $('sWhat').focus(); toast('Say what happens next.'); return; }
  const join = document.querySelector('input[name="sjoin"]:checked')?.value || 'cut';
  try { await post(`/api/scenes/${id}/shots`, { what, join, camera: $('sCam').value }); toast('Planning the next shot. Review it when it is ready.', 'ok'); await changed(); }
  catch (e) { fail(e); }
}
function reviewScenePlan(jobId) { closeScenes(); openPlan(jobId); refresh().then(() => $('c_' + jobId)?.scrollIntoView({ block: 'center', behavior: 'smooth' })); }
async function assembleScene(id) {
  try { await post(`/api/scenes/${id}/assemble`); toast('Making the film from your shots. It appears as a new frame.', 'ok'); await changed(); }
  catch (e) { fail(e); }
}
async function renameScene(id) {
  const name = await askText('Rename scene', 'Scene name', 'Rename', false, store.scenesById[id].name);
  if (name) try { await patch(`/api/scenes/${id}`, { name }); await changed(); } catch (e) { fail(e); }
}
async function moveShot(id, i, d) {
  const ids = store.scenesById[id].entries.map(e => e.shot), j = i + d;
  if (j < 0 || j >= ids.length) return;
  [ids[i], ids[j]] = [ids[j], ids[i]];
  try {
    const sc = await post(`/api/scenes/${id}/order`, { shots: ids }); await changed();
    if ((sc.entries || []).some(e => e.broken)) toast('Moved. A shot that carried on no longer follows the one before; move it back or swap in a new take.');
  } catch (e) { fail(e); }
}
async function removeShot(id, shot, i) {
  if (!await ask(`Take shot ${i + 1} out of the scene?`, 'It stays in your Library as a Generation. You can add it back by swapping it in for another shot.', 'Take it out')) return;
  try { await del(`/api/scenes/${id}/shots/${shot}`); await changed(); toast('Taken out of the scene. It is still in your Library.'); } catch (e) { fail(e); }
}
let swap = null;   // { id, shot } while the swap picker is open
function replacePop(el, id, shot) {
  const inScene = new Set(store.scenesById[id].entries.map(e => e.shot));
  const takes = store.jobs.filter(j => j.type === 'director' && j.status === 'done' && !inScene.has(j.id)).slice(0, 12);
  swap = { id, shot };
  openPop(el, '<h4>Swap in another take</h4>' + (takes.length
    ? optList(takes.map(j => ({ html: `<img src="${shotThumb(j)}" alt="">${esc((j.params.plan && j.params.plan.title) || j.params.prompt || 'Shot')}`, on: `app.swapShot('${j.id}')` })))
    : '<div class="note">There is no other finished Director shot yet. Open this shot and choose Plan a new take, render it, then swap it in here.</div>') +
    optList([{ label: 'Plan a new take of this shot', icon: 'clap', on: `app.closePop();app.closeScenes();app.reuse('${shot}')` }]));
}
// A swap that would break a Continue answers 409 with a warning; the Creator confirms, then it is sent again.
async function swapShot(take, confirm = false) {
  closePop();
  const { id, shot } = swap;
  const r = await raw(`/api/scenes/${id}/shots/${shot}/replace`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ take, confirm }) });
  if (r.status === 409) {
    const d = (await r.json()).detail || {};
    if (await ask('Swap this take?', (d.warning || 'The next shot carries on from this one, so it will no longer follow on.') + ' You can swap in a new take of the next shot afterwards.', 'Swap anyway')) return swapShot(take, true);
    return;
  }
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch { /* not JSON */ } fail(new Error(typeof m === 'string' ? m : 'The swap did not work.')); return; }
  toast('Swapped. The old take is still in your Library.', 'ok'); await changed();
}
function sceneCollectPop(el, id) {
  collectionsPop(el, store.scenesById[id].collections || [], async names => {
    try { await post(`/api/scenes/${id}/collections`, { names }); await changed(); } catch (e) { fail(e); }
  });
}
async function deleteScene(id) {
  const sc = store.scenesById[id], shots = sc.entries.length, films = sc.assemblies.length;
  const answer = await askChoices(`Delete "${sc.name}"?`, 'The scene goes away. Choose what happens to what it was made of:', [
    { id: 'shots', label: `Also move its ${shots} ${shots === 1 ? 'shot' : 'shots'} to the Trash` },
    { id: 'films', label: `Also move its ${films ? films + ' ' : ''}${films === 1 ? 'film' : 'films'} to the Trash`, disabled: !films }],
    'Left unticked, they stay in your Library. Shots another scene uses are always kept.', 'Delete scene');
  if (!answer) return;
  try {
    const r = await del(`/api/scenes/${id}?trash_shots=${answer.shots}&trash_assemblies=${answer.films}`);
    openSceneId = null; await changed();
    toast(`Scene deleted.${r.trashed.length ? ` ${r.trashed.length} moved to the Trash.` : ''}${r.kept.length ? ` ${r.kept.length} kept because another scene uses them or they are still developing.` : ''}`, 'ok');
  } catch (e) { fail(e); }
}

export const actions = {
  openScenes, closeScenes, showScene, setSceneQuery, startScene, addSceneShot, reviewScenePlan, assembleScene, renameScene,
  moveShot, removeShot, replacePop, swapShot, sceneCollectPop, deleteScene,
};
