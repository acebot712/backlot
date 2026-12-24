// The viewer: one Generation large, with "What next?", Edits (the whole picture or a Region edit),
// versions, details and tools.
import { app, provide } from './app.js';
import { post } from './api.js';
import { store } from './store.js';
import { $, esc, ic, toast, fail, fmtTime, copyText } from './ui.js';
import { isActive, describe, took, canExtend, sceneOf } from './jobs.js';
import { frameNo, markSeen } from './marks.js';
import { refresh } from './poll.js';

let vid = null;          // the Generation on show
let editMode = null;     // null | 'region' | 'all'
let brush = false;       // painting a region
export const currentId = () => vid;

function openViewer(id) {
  vid = id; brush = false; editMode = null; document.body.classList.add('viewing'); markSeen(id);
  let v = $('viewer');
  if (!v) { v = document.createElement('div'); v.id = 'viewer'; v.className = 'viewer'; v.setAttribute('role', 'dialog'); v.setAttribute('aria-modal', 'true'); document.body.appendChild(v); }
  drawViewer(true);
}
function closeViewer() { $('viewer')?.remove(); vid = null; brush = false; editMode = null; document.body.classList.remove('viewing'); }
function stepViewer(d) {
  const list = app.visibleMedia(), n = list[list.findIndex(j => j.id === vid) + d];
  if (n) { vid = n.id; brush = false; editMode = null; markSeen(n.id); drawViewer(true); }
}
// After a deletion: show the next frame, or close.
function afterDelete(id) {
  if (vid !== id) return;
  const list = app.visibleMedia(), i = list.findIndex(x => x.id === id), nx = list[i + 1] || list[i - 1];
  if (nx) vid = nx.id; else closeViewer();
}
// Escape steps out of editing first, then closes. Returns false when the viewer is not open.
export function escape() { if (editMode) { closeEdit(); return true; } if (vid) { closeViewer(); return true; } return false; }
export function editWholePicture() { if (vid && store.byId[vid].type === 'image') openEdit(false); }

// ---------- drawing
let viewerKey = '';
const KIND_LABEL = { image: 'Image', video: 'Video', director: 'Director shot', extend: 'Longer video', assemble: 'Scene film' };
const nx = (icon, t, d, on, cls = '') => `<button class="nextstep ${cls}" onclick="${on}">${ic(icon)}<span><b>${t}</b><small>${d}</small></span></button>`;
const editingOverlay = ej => `<div class="editing">${ej.status === 'queued' ? 'Edit waiting in queue' : esc(ej.stage || 'Editing')}<div class="bar"><div style="width:${Math.round((ej.progress || 0) * 100)}%"></div></div></div>`;

// what next: every frame is a doorway to the next creative step
// The model that made a Generation, as /api/options describes it (a Director Shot's video is always LTX-2.5).
export function madeBy(job) {
  const image = job.type === 'image', list = (image ? store.opt.image_models : store.opt.video_models) || [];
  const id = image ? job.params.model || 'flux' : job.type === 'video' ? job.params.model || 'ltx' : 'ltx';
  return list.find(m => m.id === id) || { id, name: id, installed: false, can: {} };
}
// A step that cannot be taken says why, in place of a button that would only be refused.
const off = (icon, t, why) => nx(icon, t, why, '', 'off');
function nextSteps(job) {
  const id = job.id, isVideoLike = ['video', 'director'].includes(job.type);
  const m = madeBy(job), setup = store.opt.setup || {}, again = m.installed !== false;
  const more = again ? nx('shuffle', 'More like this', 'Same idea, a new take', `app.variationPop(this,'${id}')`)
                     : off('shuffle', 'More like this', `${m.name} is not installed`);
  if (job.type === 'image') {
    // every change to a picture is drawn by FLUX Klein, whatever made the picture
    const flux = setup.image !== false, by = m.id === 'flux' ? '' : ' (FLUX Klein draws it)';
    const others = m.can.looks ? m.can.looks.filter(v => v !== job.params.style).length : 1;
    return nx('play', 'Bring it to life', 'Turn this picture into a video', `app.closeViewer();app.animateJob('${id}')`) +
      (flux ? nx('brush', 'Change one part', 'Paint over it, say what to change' + by, `app.openEdit(true)`, editMode === 'region' ? 'on mark' : '')
            : off('brush', 'Change one part', 'Needs FLUX Klein, not installed yet')) +
      (flux ? nx('wand', 'Change the whole picture', 'Describe it, keep the rest' + by, `app.openEdit(false)`, editMode === 'all' ? 'on' : '')
            : off('wand', 'Change the whole picture', 'Needs FLUX Klein, not installed yet')) +
      (!again ? off('palette', 'Try another look', `${m.name} is not installed`)
        : others ? nx('palette', 'Try another look', m.can.looks ? `The looks ${m.name} draws` : 'Same idea in a new style', `app.restylePop(this,'${id}')`)
        : off('palette', 'Try another look', `${m.name} draws this look only`)) +
      more +
      nx('user', 'Make it a character', 'Reuse it anywhere with @', `app.makeElement('${id}')`);
  }
  const sc = job.type === 'director' && sceneOf(id);
  // more seconds are always made by LTX-2.5, whatever made the clip
  const ltx = setup.video !== false;
  return (isVideoLike ? more +
                        (again ? nx('palette', 'Try another look', 'Same idea in a new style', `app.restylePop(this,'${id}')`)
                               : off('palette', 'Try another look', `${m.name} is not installed`)) : '') +
    (!ltx ? off('clock', 'Make it longer', 'Needs LTX-2.5, not installed yet')
      : canExtend(job) ? nx('clock', 'Make it longer', m.id !== 'ltx' ? 'LTX-2.5 adds the seconds' : 'Keep it, add more seconds', `app.extendPop(this,'${id}')`)
                       : off('clock', 'Make it longer', 'Not at this size; Medium 16:9 works')) +
    (job.type === 'director' ? (sc ? nx('film', 'Open its scene', 'Add the next shot', `app.closeViewer();app.openScenes('${sc.id}')`)
                                   : nx('film', 'Make it a scene', 'Grow this shot into a story', `app.startScene('${id}')`)) : '') +
    (job.type === 'assemble' && job.params.scene_id ? nx('film', 'Open the scene', 'Change shots, make it again', `app.closeViewer();app.openScenes('${job.params.scene_id}')`) : '') +
    (isVideoLike ? nx('reuse', job.type === 'director' ? 'Plan a new take' : 'Start from this idea', 'Load it into the composer', `app.closeViewer();app.reuse('${id}')`) : '');
}
function editBox(ej, instr) {
  const m = madeBy(store.byId[vid]), editBy = m.id === 'flux' ? '' : ` The change is drawn by FLUX Klein, not ${esc(m.name)}, and is written as a plain sentence.`;
  return `<div class="psec editbox"><h3>${ic(brush ? 'brush' : 'wand', 'sm')}${brush ? 'Change one part' : 'Change the picture'}</h3>
    <textarea class="field" id="editIn" placeholder="${brush ? 'What goes in the painted area? e.g. a red umbrella' : 'What should change? e.g. make the sky stormy'}" ${ej ? 'disabled' : ''}>${esc(instr)}</textarea>
    ${brush ? `<div class="row"><span class="muted" style="font-size:12px">Brush size</span><input type="range" min="10" max="160" value="${brushSize}" oninput="app.setBrushSize(+this.value)" aria-label="Brush size"><button class="btn ghost" onclick="app.clearMask()">Clear</button></div>` : ''}
    <div class="row">${brush ? `<button class="btn" id="removeBtn" onclick="app.applyEdit(true)" ${ej || !painted ? 'disabled' : ''} title="Erase what you painted and fill in what belongs behind it">${ic('trash', 'sm')}Remove it</button>` : ''}
      <button class="btn ghost" style="margin-left:auto" onclick="app.closeEdit()">Cancel</button><button class="btn primary" onclick="app.applyEdit()" ${ej ? 'disabled' : ''}>Change it</button></div>
    <div class="tip">${ej ? 'A change is developing on this picture.' : brush ? 'Paint over something, then say what goes there, or press Remove it to erase it. Everything outside stays exactly as it is.' : 'Your change becomes a new version. You can always step back.'}${editBy}</div></div>`;
}
function panelHead(job) {
  const id = job.id, when = new Date(job.created * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
  return `<div class="phead"><span class="fno num">${frameNo(job)}</span><b>${KIND_LABEL[job.type]}</b><span class="muted">${esc(when)}</span>
    <button class="btn icon ghost pickbtn ${job.liked ? 'on' : ''}" onclick="app.likeJob('${id}')" title="${job.liked ? 'Liked. Click to unlike (L)' : 'Like this one (L)'}" aria-label="${job.liked ? 'Unlike' : 'Like'}">${ic(job.liked ? 'heartf' : 'heart')}</button>
    <button class="btn icon ghost" onclick="app.closeViewer()" aria-label="Close" style="margin-left:0">${ic('x')}</button></div>`;
}
function versionsSection(job) {
  if (!job.versions || job.versions.length < 2) return '';
  const id = job.id, vi = job.vidx, n = job.versions.length, ins = job.versions[vi].instruction;
  return `<div class="psec"><h3>Versions</h3><div class="vers"><button class="btn icon" ${vi === 0 ? 'disabled' : ''} onclick="app.stepVersion('${id}','undo')" title="Step back">${ic('undo')}</button>
    <span title="${esc(ins || 'original')}"><span class="num">${vi + 1} of ${n}</span> · ${ins ? esc(ins) : 'the original'}</span>
    <button class="btn icon" ${vi === n - 1 ? 'disabled' : ''} onclick="app.stepVersion('${id}','redo')" title="Step forward">${ic('redo')}</button></div></div>`;
}
function ideaSection(job) {
  return `<div class="psec"><h3>${job.params.instruction ? 'Last change' : job.type === 'director' ? 'The shot' : 'The idea'}<button class="btn ghost" onclick="app.copyPrompt('${job.id}')">${ic('copy', 'sm')}Copy</button></h3>
    <p class="prompt">${esc(job.params.instruction || job.params.prompt)}</p></div>`;
}
function stillSection(job) {   // a finished video whose picture stops moving: say so, since a thumbnail cannot show it
  const f = (job.result || {}).freeze;
  if (!f || !f.longest) return '';
  return `<div class="psec"><h3>Stands still</h3><p class="prompt">The picture does not move for <span class="num">${f.longest} s</span>${f.total > f.longest ? ` at its longest, <span class="num">${f.total} s</span> in all` : ''}. Try again, or describe more movement.</p></div>`;
}
function framesSection(job) {
  if (job.type !== 'director') return '';
  const r = job.result || {}, f = (x, l) => x ? `<figure><img src="${x.url}" alt="${l}" onclick="app.zoom('${x.url}')"><figcaption>${l}</figcaption></figure>` : '';
  return `<div class="psec"><h3>From and to</h3><div class="frames">${f(r.start, 'Start frame')}${f(r.final, 'Final frame')}</div>
    ${job.params.plan ? `<p class="prompt" style="margin-top:10px;font-size:12.5px;color:var(--text-2)">${esc(job.params.plan.motion)}</p>` : ''}</div>`;
}
function detailsSection(job) {
  return `<details class="psec"><summary>Details</summary><div class="specs" style="margin-top:10px">${describe(job).map(s => `<span>${esc(s)}</span>`).join('')}
    <button onclick="app.copyText('${job.seed}')" title="The seed repeats a result when reused with the same idea">seed <span class="num">${job.seed}</span></button>${took(job) ? `<span class="num">took ${fmtTime(took(job))}</span>` : ''}</div>
    <div class="setfull">${app.settingsHtml(job)}</div></details>`;
}
function toolsSection(job) {
  const id = job.id;
  return `<div class="psec"><div class="tools">
    <button class="btn" onclick="app.collectPop(this,'${id}')">${ic('book', 'sm')}${(job.collections || []).length ? esc(job.collections.join(', ')) : 'Add to collection'}</button>
    ${job.type === 'image' ? `<button class="btn" onclick="app.useResult('${id}',this)">${ic('image', 'sm')}Use in a new one</button>` : ''}
    ${['image', 'video', 'director'].includes(job.type) ? `<button class="btn" onclick="app.copyRecipe('${id}')" title="How this was made, as text you can keep or share, then paste back to make it again">${ic('copy', 'sm')}Copy recipe</button>` : ''}
    <button class="btn icon" onclick="app.downloadJob('${id}')" title="Download">${ic('down', 'sm')}</button>
    <button class="btn icon" onclick="app.reveal('${id}')" title="Show in Finder">${ic('folder', 'sm')}</button>
    <button class="btn icon danger" onclick="app.deleteJob('${id}')" title="Move to Trash">${ic('trash', 'sm')}</button></div></div>`;
}
function panel(job, ej, instr) {
  return panelHead(job) +
    `<div class="psec"><h3>What next?</h3><div class="nexts">${nextSteps(job)}</div></div>` +
    (job.type === 'image' && (editMode || ej) ? editBox(ej, instr) : '') +
    versionsSection(job) + ideaSection(job) + stillSection(job) + framesSection(job) + detailsSection(job) + toolsSection(job);
}
function stageHtml(job, ej, list, i) {
  const r = job.result || {};
  const media = job.type === 'image' ? `<img id="vimg" src="${r.url}" alt="">` : `<video src="${r.url}" controls autoplay loop playsinline></video>`;
  return `<div class="stage"><div class="vtop"><span class="num">${i >= 0 ? `${i + 1} of ${list.length}` : ''}</span><span class="faint">← → to browse · L to like · Esc to close</span></div>
    ${i > 0 ? `<button class="nav prev" onclick="app.stepViewer(-1)" aria-label="Previous">${ic('left')}</button>` : ''}
    <div class="wrap">${media}${brush ? '<canvas id="maskCv"></canvas><div class="brushcur hidden" id="bcur"></div>' : ''}${ej ? editingOverlay(ej) : ''}</div>
    ${i >= 0 && i < list.length - 1 ? `<button class="nav next" onclick="app.stepViewer(1)" aria-label="Next">${ic('right')}</button>` : ''}</div>`;
}
// Enter sends the Edit; whatever the Creator was typing survives a redraw.
function wireEditBox(v, instr) {
  const ta = v.querySelector('#editIn'); if (!ta) return;
  ta.onkeydown = e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey || !e.shiftKey)) { e.preventDefault(); applyEdit(); } };
  if (instr) { ta.focus(); ta.setSelectionRange(instr.length, instr.length); }
}
export function drawViewer(force = false) {
  const v = $('viewer'); if (!v || !vid) return;
  const job = store.byId[vid];
  if (!job) { closeViewer(); return; }
  const ej = Object.values(store.byId).find(j => j.params.edit_of === vid && isActive(j));
  const key = app.tileKey(job, ej) + (brush ? 'b' : '');
  if (!force && key === viewerKey) return;
  const instr = v.querySelector('#editIn') ? v.querySelector('#editIn').value : '';
  viewerKey = key;
  const ph = panel(job, ej, instr);
  if (job.type !== 'image' && v.querySelector('.stage video') && v.dataset.vid === vid) v.querySelector('.panel').innerHTML = ph;   // keep the video playing
  else {
    const list = app.visibleMedia();
    v.dataset.vid = vid;
    v.innerHTML = stageHtml(job, ej, list, list.findIndex(j => j.id === vid)) + `<aside class="panel">${ph}</aside>`;
    v.querySelector('.stage').addEventListener('click', e => { if (e.target.classList.contains('stage')) closeViewer(); });
    if (brush) setupBrush();
  }
  wireEditBox(v, instr);
}
function copyPrompt(id) { const p = store.byId[id].params; copyText(p.instruction || p.prompt); }

// ---------- Edits: the whole picture, or a Region edit painted with the brush
function openEdit(region) { editMode = region ? 'region' : 'all'; brush = region; painted = false; drawViewer(true); setTimeout(() => $('editIn')?.focus(), 30); }
function closeEdit() { editMode = null; brush = false; drawViewer(true); }
let brushSize = 48, maskCv = null, maskCtx = null, viewCtx = null, painted = false;
const setBrushSize = n => { brushSize = n; };
function setupBrush() {
  const img = $('vimg'), cv = $('maskCv');
  const init = () => {
    cv.width = img.naturalWidth; cv.height = img.naturalHeight;
    viewCtx = cv.getContext('2d');
    maskCv = document.createElement('canvas'); maskCv.width = cv.width; maskCv.height = cv.height;
    maskCtx = maskCv.getContext('2d'); maskCtx.fillStyle = '#000'; maskCtx.fillRect(0, 0, cv.width, cv.height);
  };
  if (img.complete) init(); else img.onload = init;
  let last = null;
  const pt = e => { const r = cv.getBoundingClientRect(), s = cv.width / r.width; return [(e.clientX - r.left) * s, (e.clientY - r.top) * s, s]; };
  const stroke = (a, b, s) => {
    for (const [ctx, col] of [[viewCtx, '#ea4b3c'], [maskCtx, '#fff']]) {   // the overlay canvas itself is faded in CSS
      ctx.strokeStyle = col; ctx.lineWidth = brushSize * s; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }
    if (!painted) { painted = true; const rb = $('removeBtn'); if (rb) rb.disabled = false; }
  };
  const cur = $('bcur');
  cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); const p = pt(e); last = p; stroke(p, p, p[2]); };
  cv.onpointermove = e => {
    const r = cv.getBoundingClientRect();
    cur.classList.remove('hidden'); cur.style.left = (e.clientX - r.left) + 'px'; cur.style.top = (e.clientY - r.top) + 'px';
    cur.style.width = cur.style.height = brushSize + 'px';
    if (!last) return; const p = pt(e); stroke(last, p, p[2]); last = p;
  };
  cv.onpointerup = cv.onpointercancel = () => { last = null; };
  cv.onpointerleave = () => cur.classList.add('hidden');
}
function clearMask() { if (!maskCv) return; viewCtx.clearRect(0, 0, maskCv.width, maskCv.height); maskCtx.fillStyle = '#000'; maskCtx.fillRect(0, 0, maskCv.width, maskCv.height); painted = false; }
function maskDataUrl() {
  const out = document.createElement('canvas'); out.width = maskCv.width; out.height = maskCv.height;
  const c = out.getContext('2d'); c.fillStyle = '#000'; c.fillRect(0, 0, out.width, out.height);
  c.filter = `blur(${Math.max(2, Math.round(out.width / 220))}px)`;   // soft edge so the patch blends in
  c.drawImage(maskCv, 0, 0);
  return out.toDataURL('image/png');
}
async function applyEdit(remove = false) {
  const ta = $('editIn'), instruction = remove ? '' : ta && ta.value.trim();
  if (!remove && !instruction) { ta && ta.focus(); toast(brush ? 'Say what goes in the painted area, or press Remove it.' : 'Describe the change first.'); return; }
  if (brush && !painted) { toast('Paint over the part first.'); return; }
  const body = { instruction, quality: store.byId[vid].params.quality || 'fast' };
  if (brush) body.mask = maskDataUrl();
  try {
    await post(`/api/jobs/${vid}/edit`, body);
    if (ta) ta.value = '';
    brush = false; editMode = null;
    toast(remove ? 'Removing it. The result becomes the next version.' : 'Developing your change. It becomes the next version.', 'ok');
    drawViewer(true); refresh();
  } catch (e) { fail(e); }
}

provide('viewer', { openViewer, closeViewer, stepViewer, afterDelete, openEdit, closeEdit, applyEdit, clearMask, setBrushSize, copyPrompt });
