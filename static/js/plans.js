// Director shot plans: a compact card in the feed that opens into an editor, then renders.
import { provide } from './app.js';
import { post } from './api.js';
import { store } from './store.js';
import { esc, ic, toast, fail, approx } from './ui.js';
import { refresh } from './poll.js';

const PLAN_FIELDS = [['camera_move', 'Camera move', 'input'], ['start_frame', 'Start frame', 'ta'], ['final_frame', 'Final frame, the payoff', 'ta'], ['motion', 'Motion and sound', 'ta']];
const openPlans = new Set();
const isPlanOpen = id => openPlans.has(id);
function openPlan(id) { openPlans.add(id); }
// Opening a plan brings its Approve button into view: the editor is taller than the gap above the composer.
function togglePlan(id) {
  const opening = !openPlans.has(id);
  opening ? openPlans.add(id) : openPlans.delete(id);
  refresh().then(() => { if (opening) document.querySelector(`[data-plan="${id}"] .pacts`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); });
}

function sceneTag(p) {
  if (!p.scene) return '';
  const sc = store.scenesById[p.scene.id];
  return ` · ${esc(sc ? sc.name : 'Scene')}, ${p.scene.join === 'continue' ? 'carries on' : 'new angle'}`;
}
// A plan card: a summary, or the editor once the Creator opens it.
const planBox = job => openPlans.has(job.id) ? planEditor(job) : planSummary(job);
function planSummary(job) {
  const pl = job.result.plan, p = job.params, e = job.result.estimate || {};
  return `<div class="plan" data-plan-sum="${job.id}">
    <div class="ph">${ic(p.scene ? 'film' : 'clap', 'sm')}${job.rendered ? 'Shot plan · rendered' : 'Shot plan · ready for review'}${sceneTag(p)}</div>
    <div style="font-size:15px;font-weight:650">${esc(pl.title || 'Untitled shot')}</div>
    ${pl.camera_move ? `<div class="cm">${ic('camera', 'sm')}${esc(pl.camera_move)}</div>` : ''}
    <p class="sum"><b>From</b> ${esc(pl.start_frame)}</p><p class="sum" style="margin-top:6px"><b>To</b> ${esc(pl.final_frame)}</p>
    <div class="pacts"><button class="btn ${job.rendered ? '' : 'primary'}" onclick="app.togglePlan('${job.id}')">${ic('eye', 'sm')}Review${job.rendered ? '' : ' and render'}</button>
      <span class="est num" style="align-self:center">Render ${approx(e.total || 0)}</span>
      <button class="btn ghost" style="margin-left:auto" onclick="app.removeJob('${job.id}')">Remove</button></div></div>`;
}
function planEditor(job) {
  const pl = job.result.plan, p = job.params, e = job.result.estimate || {};
  const cont = p.scene && p.scene.join === 'continue' && p.previous && p.previous.final;
  const sel = (k, vals, cur) => `<select class="field" data-k="${k}" onchange="app.planEstimate('${job.id}')">${vals.map(([v, l]) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
  return `<div class="plan" data-plan="${job.id}">
    <div class="ph">${ic(p.scene ? 'film' : 'clap', 'sm')}Shot plan · review, edit, then render${sceneTag(p)}</div>
    <input type="text" class="field ptitle" data-f="title" value="${esc(pl.title)}" aria-label="Title">
    ${PLAN_FIELDS.map(([k, l, t]) => k === 'start_frame' && cont
      ? `<label>Start frame: where the last shot ended</label><img class="contimg" src="${p.previous.final.url}" alt="The last frame of the previous shot"><input type="hidden" data-f="start_frame" value="${esc(pl[k])}">`
      : `<label>${l}</label>` + (t === 'input' ? `<input type="text" class="field" data-f="${k}" value="${esc(pl[k])}">` : `<textarea class="field" data-f="${k}">${esc(pl[k])}</textarea>`)).join('')}
    ${pl.why ? `<div class="why">${esc(pl.why)}</div>` : ''}
    <div class="prow">${p.scene ? '<span class="est">Size and quality follow the scene.</span>' : sel('res', [['480p', 'Small'], ['720p', 'Medium'], ['1080p', 'Large']], p.res) + sel('quality', [['draft', 'Preview'], ['final', 'Final']], p.quality)}
      <span class="est num" data-est>Render ${approx(e.total || 0)}</span></div>
    ${job.rendered ? '<div class="why">Sent to render. Edit and render again for another take.</div>' : ''}
    <div class="pacts"><button class="btn primary" onclick="app.renderPlan('${job.id}')">${ic('play', 'sm')}Approve and render</button>
      <button class="btn" onclick="app.replan('${job.id}')">${ic('retry', 'sm')}New plan</button>
      <button class="btn ghost" onclick="app.reuse('${job.id}')">Edit brief</button>
      <button class="btn ghost" onclick="app.togglePlan('${job.id}')">Collapse</button></div>
  </div>`;
}
function planValues(id) {
  const box = document.querySelector(`[data-plan="${id}"]`), plan = {}, set = {};
  box.querySelectorAll('[data-f]').forEach(el => { plan[el.dataset.f] = el.value; });
  box.querySelectorAll('select[data-k]').forEach(el => { set[el.dataset.k] = el.value; });
  return { plan, set };
}
async function planEstimate(id) {
  const job = store.byId[id], { set } = planValues(id);
  try { const e = await post('/api/director/estimate', { ...job.params, ...set }); document.querySelector(`[data-plan="${id}"] [data-est]`).textContent = `Render ${approx(e.total)}`; } catch { /* keep the old estimate */ }
}
async function renderPlan(id) {
  const job = store.byId[id], { plan, set } = planValues(id), p = job.params;
  plan.why = job.result.plan.why || '';
  const body = { who: p.who, where: p.where, what: p.what, size: p.size, res: set.res || p.res, quality: set.quality || p.quality, seconds: p.seconds, fps: p.fps,
                 seed: job.seed, style: p.style, genre: p.genre, color: p.color, tempo: p.tempo, language: p.language, camera: p.camera || 'auto', plan_id: id, plan };
  try { await post('/api/director/render', body); toast('Rendering the shot: start frame, final frame, then video.', 'ok'); refresh(); } catch (e) { fail(e); }
}
async function replan(id) { try { await post('/api/director/plan', { ...store.byId[id].params, seed: -1 }); refresh(); } catch (e) { fail(e); } }

provide('plans', { planBox, isPlanOpen, openPlan, togglePlan, planEstimate, renderPlan, replan });
