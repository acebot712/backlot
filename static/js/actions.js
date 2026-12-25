// What the Creator can do to a Generation, from the feed or the viewer.
import { app, provide } from './app.js';
import { api, post, del } from './api.js';
import { store, loadScenes } from './store.js';
import { STYLE_DESC, lab, aspectName } from './catalog.js';
import { $, esc, toast, fail, ask, askText, openPop, closePop, optList, approx, popAnchorEl } from './ui.js';
import { allCollections } from './jobs.js';
import { flashPick, markSeen } from './marks.js';
import { refresh } from './poll.js';

async function likeJob(id) {
  try { const r = await post(`/api/jobs/${id}/like`); if (r.liked) flashPick(id); markSeen(id); refresh(); }
  catch (e) { fail(e); }
}
async function stepVersion(id, dir) { try { await post(`/api/jobs/${id}/${dir}`); } catch (e) { fail(e); } refresh(); }
const imagePath = async id => (await api('/api/image-path/' + id)).path;
async function animateJob(id) {
  try { app.loadAsStartFrame(store.byId[id], await imagePath(id)); } catch (e) { fail(e); }
}
function reuse(id) { app.closeViewer(); app.loadFromJob(store.byId[id]); }

// The same request again with a new seed: a variation, or a restyle with another Look.
async function remake(job, changes) {
  const body = { ...job.params, seed: -1, count: 1, ...changes };
  if (job.type === 'director') return post('/api/director/render', { ...body, plan_id: null });
  delete body.edit_of; delete body.instruction; delete body.mask;
  return post('/api/' + job.type, body);
}
// What the Model that made a Generation can do (made_by on the Job, each Model's "can" in /api/options).
const canOf = job => ((store.opt[job.type === 'image' ? 'image_models' : 'video_models'].find(m => m.id === (job.made_by || {}).id) || {}).can || {});
// The sizes the Model that made a video can make.
const sizesOf = job => canOf(job).sizes || [job.params.res || '720p'];
function variationPop(el, id) {
  const job = store.byId[id], cur = aspectName(job.params.size);
  const opts = [...store.opt.aspects, ...(job.type === 'image' && (job.params.refs || []).length ? ['ref'] : [])];
  const p = openPop(el, `<h4>Variation</h4><div class="note">Same prompt and settings, new seed.</div><div class="row">
    <select class="field" id="vAsp" style="width:auto">${opts.map(a => `<option value="${a}" ${a === cur ? 'selected' : ''}>${a === 'ref' ? 'Match ref' : a}${a === cur ? ' (same)' : ''}</option>`).join('')}</select>
    ${job.type !== 'image' ? `<select class="field" id="vRes" style="width:auto">${sizesOf(job).map(r => `<option ${r === (job.params.res || '720p') ? 'selected' : ''}>${r}</option>`).join('')}</select>` : ''}
    <button class="btn primary" id="vGo">Make it</button></div>`);
  if (!p) return;
  p.querySelector('#vGo').onclick = async () => {
    const changes = { size: p.querySelector('#vAsp').value };
    if (job.type !== 'image') changes.res = p.querySelector('#vRes').value;
    closePop();
    try { await remake(job, changes); toast('Variation queued.', 'ok'); refresh(); } catch (e) { fail(e); }
  };
}
function restylePop(el, id) {
  const job = store.byId[id];
  // an image made by a model that draws only some Looks is offered only those
  const mine = job.type === 'image' ? canOf(job).looks : null;
  openPop(el, '<h4>Try another look</h4>' + optList(store.opt.styles.filter(v => v !== job.params.style && (!mine || mine.includes(v)))
    .map(v => ({ html: `${esc(lab('style', v))}<small>${esc(STYLE_DESC[v] || '')}</small>`, on: `app.restyle('${id}','${v}')` }))));
}
async function restyle(id, v) {
  closePop();
  try { await remake(store.byId[id], { style: v }); toast(`Making it again as ${lab('style', v)}.`, 'ok'); refresh(); } catch (e) { fail(e); }
}
async function retryJob(id) {
  const job = store.byId[id], p = { ...job.params, count: 1, ...(job.workflow && { workflow: job.workflow }) };   // a retried step stays in its workflow
  try {
    if (job.type === 'plan') await post('/api/director/plan', p);
    else if (job.type === 'director') await post('/api/director/render', { ...p, retry_of: id });
    else if (p.edit_of) await post(`/api/jobs/${p.edit_of}/edit`, { instruction: p.instruction, quality: p.quality });
    else await post('/api/' + job.type, p);
    await del(`/api/jobs/${id}`); refresh();
  } catch (e) { fail(e); }
}
async function useResult(id, el) {
  try { app.usePop(el || $('c_' + id), { path: await imagePath(id), url: store.byId[id].result.url }); } catch (e) { fail(e); }
}
async function makeElement(id) {
  try { const path = await imagePath(id); app.closeViewer(); await app.openLib('elements'); app.startNewElement({ path, url: store.byId[id].result.url }); }
  catch (e) { fail(e); }
}
async function cancelJob(id) { try { await post(`/api/jobs/${id}/cancel`); refresh(); } catch (e) { fail(e); } }
function downloadJob(id) {
  const r = store.byId[id].result, a = document.createElement('a'); a.href = r.url + '?download=true'; a.download = r.file;
  document.body.appendChild(a); a.click(); a.remove();
}
async function deleteJob(id) {
  const j = store.byId[id], n = (j.versions || []).length;
  const ok = await ask(`Delete this ${j.type === 'image' ? 'image' : 'video'}?`,
    `${n > 1 ? `All ${n} versions move` : 'The file moves'} to the Trash, so you can still restore ${n > 1 ? 'them' : 'it'} from there.`, 'Move to Trash', true);
  if (!ok) return;
  app.afterDelete(id);
  try { await del(`/api/jobs/${id}?trash=true`); toast('Moved to the Trash.'); } catch (e) { fail(e); }
  refresh();
}
async function removeJob(id) { try { await del(`/api/jobs/${id}`); refresh(); } catch (e) { fail(e); } }
async function reveal(id) { try { await post(`/api/reveal/${id}`); } catch (e) { fail(e); } }

// ---------- Make it longer (Extend), for one video or for a Scene's last shot
function extendPop(el, id, sceneId = null) {
  const src = store.byId[id], other = src && src.type === 'video' && (src.made_by || {}).id !== store.opt.default.video;   // LTX-2.5, the default, adds the seconds
  const p = openPop(el, `<h4>Make it longer</h4><div class="note">The video you have stays as it is. Backlot adds seconds after its last moment and saves a new, longer video.${other ? ' The added seconds are made by LTX-2.5, not the model that made this clip.' : ''}</div>
    <div class="row"><select class="field" id="xSec" style="width:auto">${[2, 3, 4, 5, 6, 8, 10].map(n => `<option value="${n}" ${n === 4 ? 'selected' : ''}>${n} more seconds</option>`).join('')}</select></div>
    <div class="row"><textarea class="field" id="xWhat" rows="2" placeholder="What happens next? Optional. Leave empty to carry on as it is."></textarea></div>
    <div class="row"><span class="muted num" id="xEst" style="font-size:12px"></span><button class="btn primary" id="xGo" style="margin-left:auto">Make it longer</button></div>`);
  if (!p) return;
  const body = () => ({ seconds: Number(p.querySelector('#xSec').value), prompt: p.querySelector('#xWhat').value.trim(), seed: -1 });
  const est = async () => { try { const e = await post(`/api/jobs/${id}/extend/estimate`, body()); p.querySelector('#xEst').textContent = 'Takes ' + approx(e.total); } catch (e) { p.querySelector('#xEst').textContent = e.message; } };
  p.querySelector('#xSec').onchange = est; est();
  p.querySelector('#xGo').onclick = async () => {
    try {
      if (sceneId) { await post(`/api/scenes/${sceneId}/extend`, body()); closePop(); toast('Making the last shot longer. It takes its place in the scene when done.', 'ok'); await loadScenes(); app.drawScenes(true); }
      else { await post(`/api/jobs/${id}/extend`, body()); closePop(); toast('Making it longer. The longer video appears as a new frame.', 'ok'); }
      refresh();
    } catch (e) { fail(e); }
  };
}

// ---------- Add sound: a soundtrack made from the picture, for a clip whose Model makes none
function soundPop(el, id) {
  const p = openPop(el, `<h4>Add sound</h4><div class="note">The video you have stays as it is. Backlot listens to the picture, makes sound that fits it and saves a new video with that sound. It makes effects and ambience, not speech you can understand.</div>
    <div class="row"><textarea class="field" id="sWhat" rows="2" placeholder="What should be heard? Optional. For example: rain on a tin roof, distant thunder."></textarea></div>
    <div class="row"><span class="muted num" id="sEst" style="font-size:12px"></span><button class="btn primary" id="sGo" style="margin-left:auto">Add sound</button></div>`);
  if (!p) return;
  const src = store.byId[id], seconds = src && Number(src.params.seconds) || 5;
  post('/api/estimate', { requests: [{ kind: 'sound', settings: { seconds } }] }).then(e => { p.querySelector('#sEst').textContent = 'Takes ' + approx(e.seconds[0]); }).catch(() => {});
  p.querySelector('#sGo').onclick = async () => {
    try { await post(`/api/jobs/${id}/sound`, { prompt: p.querySelector('#sWhat').value.trim(), seed: -1 }); closePop(); toast('Making the sound. The video with sound appears as a new frame.', 'ok'); refresh(); } catch (e) { fail(e); }
  };
}

// ---------- collections: one picker for Generations and Scenes
let coll = null;   // { names, current, save(names) } for the open picker
function collectionsPop(anchor, current, save) {
  coll = { names: allCollections(), current, save };
  closePop();
  openPop(anchor, '<h4>Collections</h4>' + optList([
    ...coll.names.map((n, i) => ({ label: n, on: `app.toggleCollection(${i})`, active: current.includes(n) })),
    { label: 'New collection', icon: 'plus', on: 'app.newCollection()' }]));
}
function toggleCollection(i) { const n = coll.names[i]; closePop(); coll.save(coll.current.includes(n) ? coll.current.filter(x => x !== n) : [...coll.current, n]); }
async function newCollection() { closePop(); const n = await askText('New collection', 'e.g. Foxy shorts', 'Create'); if (n) coll.save([...coll.current, n]); }
function collectPop(el, id) {
  const anchor = el || popAnchorEl() || $('c_' + id);
  collectionsPop(anchor, store.byId[id].collections || [], async names => {
    try { await post(`/api/jobs/${id}/collections`, { names }); refresh(); } catch (e) { fail(e); }
  });
}

provide('actions', {
  likeJob, stepVersion, animateJob, reuse, variationPop, restylePop, restyle, retryJob, useResult, makeElement,
  cancelJob, downloadJob, deleteJob, removeJob, reveal, extendPop, soundPop, collectionsPop, collectPop, toggleCollection, newCollection,
});
