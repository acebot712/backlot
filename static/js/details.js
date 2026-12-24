// The exact settings of any Job, finished or not: what was asked for, what was sent to the model, and with which
// pictures. The viewer shows it under Details; a frame that is still waiting, developing, failed or cancelled shows it
// when clicked. "Raw settings" is the request itself, word for word.
import { app, provide } from './app.js';
import { fileUrl } from './api.js';
import { store } from './store.js';
import { $, esc, ic, openPop, fmtTime, approx, copyText } from './ui.js';
import { aspectName, lab, SIZE_NAME } from './catalog.js';
import { took, remaining, queuePos, friendlyStage, isActive } from './jobs.js';
import { onRefresh } from './poll.js';

const KIND = { image: 'Image', video: 'Video', director: 'Director shot', plan: 'Shot plan', extend: 'Longer video', assemble: 'Scene film', enhance: 'Improve' };
const IMG_QUALITY = { draft: 'Draft', fast: 'Quick', max: 'Best detail' };
const nameOf = (list, id) => ((store.opt[list] || []).find(m => m.id === id) || { name: id }).name;
const when = t => t ? new Date(t * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' }) : '';
const pics = paths => `<span class="spics">${paths.map(p => `<img src="${esc(fileUrl(p))}" alt="" loading="lazy" onclick="app.zoom('${esc(fileUrl(p))}')">`).join('')}</span>`;

function modelOf(job) {
  const p = job.params;
  if (job.type === 'image') return p.edit_of ? 'FLUX Klein (every change to a picture is drawn by it)' : nameOf('image_models', p.model || 'flux');
  if (job.type === 'video') return nameOf('video_models', p.model || 'ltx');
  if (job.type === 'director') return 'FLUX Klein for the two frames, LTX-2.5 for the video';
  if (job.type === 'extend') return 'LTX-2.5';
  if (job.type === 'plan' || job.type === 'enhance') return 'The planner (a local language model)';
  return '';
}
function statusOf(job) {
  if (job.status === 'queued') return `Waiting, number ${queuePos(job) + 1} in the queue`;
  if (job.status === 'running') return `${friendlyStage(job.stage) || 'Working'}, ${Math.round((job.progress || 0) * 100)}%, about ${approx(remaining(job))} left`;
  if (job.status === 'failed') return 'Did not finish: ' + (job.error || 'no reason given').split('\n')[0];
  if (job.status === 'cancelled') return 'Cancelled';
  return 'Finished';
}
// [label, text] or [label, html, true]; empty values are left out
export function settingsRows(job) {
  const p = job.params, run = job.run || {}, video = job.type !== 'image' && job.type !== 'assemble' && job.type !== 'enhance';
  const size = p.size && aspectName(p.size), dims = job.type === 'image' ? (store.opt.image_sizes || {})[size] : video && p.res ? ((store.opt.video_sizes || {})[p.res] || {})[size] : null;
  const auto = v => v && v !== 'auto';
  const asked = p.edit_of ? p.instruction : job.type === 'extend' ? p.description : p.prompt;
  const refs = (run.refs && run.refs.length ? run.refs : p.refs) || [], guides = run.guides || [];
  const plan = p.plan || (job.result && job.result.plan);
  return [
    ['Kind', (KIND[job.type] || job.type) + (p.edit_of ? ', a change to an existing picture' : '')],
    ['Status', statusOf(job)],
    ['Model', modelOf(job)],
    ['Quality', job.type === 'image' ? `${IMG_QUALITY[p.quality] || p.quality || ''}` : p.quality ? (p.quality === 'final' ? 'Final' : 'Preview') : ''],
    ['Shape', p.size === 'ref' ? 'Same as the first reference image' : size ? size + (dims ? `, ${dims[0]} x ${dims[1]} pixels${job.type === 'image' && p.quality === 'draft' ? ' (Draft renders at two thirds of that)' : ''}` : '') : ''],
    ['Size', video && p.res ? `${SIZE_NAME[p.res] || p.res} (${p.res})` : ''],
    ['Length', job.type === 'extend' ? `${p.extend_seconds} s added` : video && p.seconds ? (p.seconds === 'auto' ? 'Left to the model' : p.seconds + ' s') : ''],
    ['Frame rate', job.type === 'video' && (p.model || 'ltx') !== 'ltx' ? 'Fixed by the model' : video && p.fps ? p.fps + ' frames a second' : ''],
    ['Seed', job.seed, false, true],
    ['Look', auto(p.style) ? lab('style', p.style) : ''], ['Mood', auto(p.genre) ? lab('genre', p.genre) : ''], ['Colors', auto(p.color) ? lab('color', p.color) : ''],
    ['Camera', auto(p.camera) ? lab('camera', p.camera) : ''], ['Pacing', auto(p.tempo) ? lab('tempo', p.tempo) : ''], ['Dialogue', auto(p.language) ? p.language : ''],
    ['Who', p.who], ['Where', p.where], ['What happens', p.what],
    [p.edit_of ? 'The change you asked for' : 'Your idea', asked],
    ['Sent to the model', run.prompt && run.prompt !== asked ? run.prompt : ''],
    ['Plan: camera', plan && plan.camera_move], ['Plan: start frame', plan && plan.start_frame], ['Plan: final frame', plan && plan.final_frame], ['Plan: motion and sound', plan && plan.motion],
    ['Reference images', refs.length ? pics(refs) : '', true],
    ['Start frame', p.image ? pics([p.image]) : '', true], ['End frame', p.end_image ? pics([p.end_image]) : '', true],
    ['Look reference', p.look_image ? pics([p.look_image]) : '', true], ['Element pictures', guides.filter(g => g !== p.look_image).length ? pics(guides.filter(g => g !== p.look_image)) : '', true],
    ['Painted area', p.mask ? 'Only the painted part was changed' : ''],
    ['Changed for you', (job.changes || []).join(' ')],
    ['Collections', (job.collections || []).join(', ')],
    ['Asked', when(job.created)], ['Started', when(job.started)], ['Finished', job.finished && !isActive(job) ? when(job.finished) : ''], ['Took', took(job) ? fmtTime(took(job)) : ''],
    ['Job id', job.id, false, true],
  ].filter(r => r[1] !== undefined && r[1] !== null && String(r[1]).trim() !== '');
}
const hasRecipe = job => job.status === 'done' && ['image', 'video', 'director'].includes(job.type);   // what /api/jobs/{id}/recipe gives
const canReuse = job => ['image', 'video', 'director', 'plan'].includes(job.type);
const rawOf = job => JSON.stringify({ type: job.type, seed: job.seed, ...job.params }, null, 1);
function asText(job) {
  const strip = h => h.replace(/<[^>]*>/g, '').trim();
  return settingsRows(job).map(r => `${r[0]}: ${r[2] ? '(pictures)' : strip(String(r[1]))}`).join('\n');
}
export function settingsHtml(job) {
  return `<dl class="settings">${settingsRows(job).map(([k, v, html, copy]) =>
      `<dt>${esc(k)}</dt><dd>${html ? v : esc(v)}${copy ? ` <button class="btn icon ghost" onclick="app.copyText('${esc(v)}')" aria-label="Copy ${esc(k)}" title="Copy">${ic('copy', 'sm')}</button>` : ''}</dd>`).join('')}</dl>
    <div class="row setacts">${canReuse(job) ? `<button class="btn" onclick="app.closePop();app.closeViewer();app.reuse('${job.id}')" title="Puts the idea and every setting into the composer, ready to change or make again">${ic('reuse', 'sm')}Use these settings</button>` : ''}
      ${hasRecipe(job) ? `<button class="btn" onclick="app.copyRecipe('${job.id}')" title="Copies a Recipe. Paste it into the idea box, here or on another Mac, and the composer takes on every setting">${ic('copy', 'sm')}Copy recipe</button>` : ''}
      <button class="btn ghost" onclick="app.copySettings('${job.id}')" title="Copies this list as plain text, to read or keep. Pasting it into the idea box does not load the settings: use Copy recipe for that">${ic('copy', 'sm')}Copy as text</button></div>
    <details class="rawset"><summary>Raw settings</summary><pre>${esc(rawOf(job))}</pre>
      <button class="btn ghost" onclick="app.copySettings('${job.id}',true)">${ic('copy', 'sm')}Copy raw</button></details>`;
}
function copySettings(id, raw = false) { const j = store.byId[id]; if (j) copyText(raw ? rawOf(j) : asText(j)); }
function jobSettings(id, anchor) {
  const j = store.byId[id];
  if (j) openPop(anchor || $('c_' + id), `<h4>The settings of this ${esc((KIND[j.type] || 'job').toLowerCase())}</h4><div class="setpop">${settingsHtml(j)}</div>`);
}
// A frame that is not a finished picture yet (waiting, developing, failed, cancelled) shows its settings when clicked.
$('days').addEventListener('click', e => {
  const t = e.target.closest('article.tile.active, article.tile.slip');
  if (!t || e.target.closest('button, a, input, textarea, select') || !t.id.startsWith('c_')) return;
  jobSettings(t.id.slice(2), t);
});
onRefresh(() => document.querySelectorAll('article.tile.active:not([data-tip]), article.tile.slip:not([data-tip])').forEach(t => { if (!t.getAttribute('title')) t.dataset.tip = 'Click to see the settings it was asked with'; t.style.cursor = 'pointer'; }));

provide('details', { settingsHtml, jobSettings, copySettings });
