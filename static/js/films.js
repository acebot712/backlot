// Films: a whole film from one prompt, in a side panel. The Creator reads the Outline, reviews the Storyboard
// (the first frame of every Shot, and a last frame where the ending must be exact), redraws what is wrong,
// approves it, and watches the video come in.
import { app, provide } from './app.js';
import { api, post, del } from './api.js';
import { $, esc, ic, toast, fail, ask, askText, openDrawer, closeDrawer } from './ui.js';

const DRAWER = 'fdrawer';
const STATUS = { planning: 'Writing the outline', script: 'Script ready for you to read', drawing: 'Drawing the storyboard', review: 'Storyboard ready for your review',
                 rendering: 'Rendering the video', done: 'Finished', stopped: 'Stopped', failed: 'Stopped on an error' };
const ACTIVE = ['planning', 'drawing', 'rendering'];
let films = [], openId = null, key = '', timer = null;
let editing = null;  // 'scene.shot' of the Shot whose action, camera and length are open for change
const FORM = ['fsAction', 'fsCamera', 'fsSeconds'];

export const filmsOpen = () => !!$(DRAWER);
async function load() { try { films = (await api('/api/films')).films; } catch { /* keep the last list */ } }
async function openFilms(id = null) {
  app.closeQueue(); app.closeLib(); if (app.closeScenes) app.closeScenes();
  openId = id;
  await load();
  if (!filmsOpen()) openDrawer(DRAWER, 'Films', true, closeFilms);
  draw(true);
  clearInterval(timer);
  timer = setInterval(async () => { await load(); draw(); }, 2500);
}
export function closeFilms() { closeDrawer(DRAWER); clearInterval(timer); timer = null; openId = null; editing = null; }
function showFilm(id) { openId = id; editing = null; draw(true); }

function draw(force = false) {
  const d = $(DRAWER); if (!d) return;
  const f = openId && films.find(x => x.id === openId);
  const k = JSON.stringify(f || films.map(x => [x.id, x.status, x.counts]));
  if (!force && (k === key || editing || (f && f.status === 'script' && d.querySelector('.fscript')))) return;  // never redraw under what the Creator is typing
  const top = d.querySelector('.db') ? d.querySelector('.db').scrollTop : 0;
  const typed = FORM.map(id => $(id) && $(id).value);  // what is in an open Shot form survives a redraw
  key = k;
  d.innerHTML = f ? detail(f) : list();
  if (d.querySelector('.db')) d.querySelector('.db').scrollTop = top;
  FORM.forEach((id, i) => { if ($(id) && typed[i] !== null && typed[i] !== undefined) $(id).value = typed[i]; });
}
const mins = s => s < 90 ? `${s} s` : `${Math.round(s / 6) / 10} min`;
// What Backlot read in the prompt, as short pieces; '' when the prompt stated nothing about how to make the film.
function briefLine(f) {
  const b = f.brief; if (!b) return '';
  const got = [b.seconds && mins(b.seconds), b.shape, b.medium, b.look, b.light, b.camera, b.pacing, b.one_moment && 'one moment'].filter(Boolean);
  return got.length ? `<p class="muted">From your prompt: ${got.map(esc).join(' · ')}</p>` : '';
}
function progress(f) {
  const c = f.counts;
  if (!c.shots) return STATUS[f.status];
  return `${STATUS[f.status]} · ${c.shots} ${c.shots === 1 ? 'shot' : 'shots'}, ${mins(c.seconds)} · frames ${c.frames[0]}/${c.frames[1]} · video ${c.videos[0]}/${c.videos[1]}`;
}
function list() {
  const body = films.length ? films.map(f => `<button class="scard" onclick="app.showFilm('${f.id}')">
      <div class="sstrip">${f.scenes.flatMap(sc => sc.shots).filter(s => s.start_url).slice(0, 5).map(s => `<img src="${s.start_url}" alt="">`).join('')}</div>
      <b>${esc(f.name || 'Untitled film')}</b><small>${esc(progress(f))}</small></button>`).join('')
    : `<div class="qempty">A Film is made from one prompt. Choose <b>Film</b> in the composer, describe the whole story and pick a length. Backlot writes it, draws the storyboard, and waits for your OK before rendering video.</div>`;
  return `<div class="dh"><b>Films</b><span class="muted">whole films from one prompt</span><button class="btn icon ghost" onclick="app.closeFilms()" aria-label="Close">${ic('x')}</button></div><div class="db">${body}</div>`;
}
function frame(url, state, label) {
  return url ? `<img src="${url}" alt="${label}" loading="lazy" onclick="app.zoom('${url}')">`
             : `<div class="fph">${state === 'running' ? 'Drawing' : state === 'failed' ? 'Failed' : 'Waiting'}</div>`;
}
// What a Shot still breaks of the planning rules: a hint, never a block. Change Shot is how to clear it.
function faultLines(faults) {
  return (faults || []).map(x => `<p class="fwarn">May not film well: ${esc(x)}</p>`).join('');
}
function shotCard(f, s, n, shot) {
  const busy = shot.video_state === 'running' || shot.video_state === 'queued';
  return `<div class="fshot">
    ${shot.video_url ? `<video src="${shot.video_url}" controls loop muted playsinline preload="none" poster="${shot.start_url || ''}"></video>` : frame(shot.start_url, shot.start_state, 'First frame')}
    ${shot.end ? `<div class="fend">${frame(shot.end_url, shot.end_state, 'Last frame')}<span>ends on</span></div>` : ''}
    <div class="fmeta num">Shot ${n + 1} · ${shot.seconds} s · ${esc(shot.size)} · ${esc(shot.camera)}${busy ? ' · rendering' : ''}</div>
    <p>${esc(shot.start)}</p>${faultLines(shot.faults)}${shot.check && shot.check.flag ? `<p class="fwarn">${esc(shot.check.flag)}${shot.check.retaken ? ' It was taken again once and came out the same.' : ''} Change the Shot or take it again.</p>` : ''}
    ${editing === `${s}.${n}` ? shotForm(f, s, n, shot) : `<p class="muted">${esc(shot.action)}</p>${(shot.then || []).map(x => `<p class="muted">Then, without a cut: ${esc(x)}</p>`).join('')}
    <div class="row"><button class="btn ghost" onclick="app.adjustShotFrame(this,'${f.id}',${s},${n},'start')" title="Change its words, how much it is redrawn, or keep its layout">${ic('sliders', 'sm')}Adjust frame</button>
      ${f.can_end === false ? '' : `<button class="btn ghost" onclick="app.adjustShotFrame(this,'${f.id}',${s},${n},'end')">${shot.end ? 'Adjust ending' : 'Set an ending'}</button>`}
      ${shot.end ? `<button class="btn ghost" onclick="app.removeFilmEnding('${f.id}',${s},${n})" title="Let the Shot end wherever the motion takes it">No ending</button>` : ''}
      <button class="btn ghost" onclick="app.editFilmShot(${s},${n})" title="Change what happens, the camera move or the length">Change Shot</button>
      ${shot.video_url && !busy ? `<button class="btn ghost" onclick="app.retakeFilmShot('${f.id}',${s},${n})" title="Render this Shot again from the same frames">Take again</button>` : ''}
      ${shot.video_url && !busy ? `<button class="btn ghost" onclick="app.extendFilmShot('${f.id}',${s},${n})" title="Add seconds after this Shot's last moment">Make longer</button>` : ''}</div>`}
  </div>`;
}
// What happens in a Shot, its camera move and its length, open for change. Saving remakes only this Shot's video.
function shotForm(f, s, n, shot) {
  const low = (f.shot_seconds || [2, 5])[0], high = Math.max((f.shot_seconds || [2, 5])[1], shot.seconds);
  return `<div class="fedit">
    <label>What happens<textarea class="field" id="fsAction" rows="3" maxlength="400">${esc(shot.action)}</textarea></label>
    <div class="row"><label>Camera<select class="field" id="fsCamera">${(f.cameras || [shot.camera]).map(c => `<option ${c === shot.camera ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select></label>
      <label>Seconds<input class="field num" id="fsSeconds" type="number" min="${low}" max="${high}" step="1" value="${shot.seconds}" style="width:70px"></label></div>
    <div class="row"><button class="btn primary" onclick="app.saveFilmShot('${f.id}',${s},${n})">Save</button><button class="btn ghost" onclick="app.editFilmShot(null)">Cancel</button>
      <small class="muted">${shot.video_url ? 'This Shot\'s video is made again, then the film is joined again.' : 'Nothing is rendered until you approve the storyboard.'}</small></div>
  </div>`;
}
function editFilmShot(s, n) {
  FORM.forEach(id => $(id)?.remove());  // a form left open for another Shot does not carry its text over
  editing = s === null ? null : `${s}.${n}`; draw(true); if (editing) $('fsAction')?.focus();
}
async function saveFilmShot(id, s, n) {
  const f = films.find(x => x.id === id), shot = f.scenes[s].shots[n], low = (f.shot_seconds || [2, 5])[0];
  const high = Math.max((f.shot_seconds || [2, 5])[1], shot.seconds);  // a Shot that was made longer may keep its length
  const action = $('fsAction').value.trim(), camera = $('fsCamera').value, seconds = Math.round(Number($('fsSeconds').value));
  if (!action) { $('fsAction').focus(); toast('Say what happens in the Shot.'); return; }
  if (!(seconds >= low && seconds <= high)) { $('fsSeconds').focus(); toast(`A Shot of this film is ${low} to ${high} seconds long.`); return; }
  const body = { scene: s, shot: n };
  if (action !== shot.action) body.action = action;
  if (camera !== shot.camera) body.camera = camera;
  if (seconds !== shot.seconds) body.seconds = seconds;
  if (Object.keys(body).length === 2) { editFilmShot(null); return; }  // nothing changed
  try {
    await post(`/api/films/${id}/shot`, body);
    toast(shot.video_url ? 'Making that Shot again.' : 'Shot changed.', 'ok');
    editFilmShot(null); await load(); draw(true);
  } catch (e) { fail(e); }  // the form stays open with what was typed
}

// The script of a Film that waits at it: every description and every Shot's words, open to change before anything is
// drawn. Only what was changed is sent. Fields are named by what they are (cast, place, or scene.shot and which line).
const scriptField = (id, label, text, rows = 2) => `<label>${label}<textarea class="field" id="${id}" rows="${rows}" maxlength="600">${esc(text || '')}</textarea></label>`;
function scriptForm(f) {
  const parts = [...f.cast.map((c, i) => ['Cast', c, `scCast${i}`]), ...f.places.map((p, i) => ['Place', p, `scPlace${i}`])];
  return `<div class="fscript">
    <div class="fsec"><p>${esc(f.outline.logline)}</p><p class="muted">${esc(f.outline.look)}</p>${briefLine(f)}
      <p class="muted">Nothing is drawn yet. Change any words below, then approve: the cast, the places and the storyboard are drawn from them.</p></div>
    <div class="fsec"><h4>Cast and places</h4><div class="fedit">${parts.map(([kind, x, id]) => x.given
      ? `<p><b>${esc(x.name)}</b> <span class="muted">${kind}, one of your Elements: its picture is used as it is.</span></p>`
      : scriptField(id, `${esc(x.name)} <small class="muted">${kind}</small>`, x.spec)).join('')}</div></div>
    ${f.scenes.map((sc, s) => `<div class="fsec"><h4>Scene ${s + 1}: ${esc(sc.title)} <small>${esc(sc.place)} · ${mins(sc.seconds)}</small></h4><p class="muted">${esc(sc.summary)}</p>
      ${sc.shots.map((shot, n) => `<div class="fedit"><p><b>Shot ${n + 1}</b> <span class="muted">${shot.seconds} s · ${esc(shot.camera)} · ${esc((shot.cast || []).join(', ') || 'no one')}</span></p>
        ${scriptField(`scStart${s}_${n}`, 'First frame shows', shot.start)}${scriptField(`scAction${s}_${n}`, 'What happens', shot.action, 3)}${(shot.then || []).map(x => `<p class="muted">Then, without a cut: ${esc(x)}</p>`).join('')}
        ${f.can_end ? scriptField(`scEnd${s}_${n}`, 'Last frame shows <small class="muted">leave empty for none</small>', shot.end) : ''}${faultLines(shot.faults)}</div>`).join('')}</div>`).join('')}
    <div class="fsec"><div class="row"><button class="btn primary" onclick="app.approveFilmScript('${f.id}')">${ic('play', 'sm')}Approve script and draw</button>
      <button class="btn" onclick="app.saveFilmScript('${f.id}')">Save changes</button></div></div>
  </div>`;
}
function scriptChanges(f) {
  const val = id => $(id) ? $(id).value.trim() : null, body = { cast: [], places: [], shots: [] };
  f.cast.forEach((c, i) => { const v = val(`scCast${i}`); if (v !== null && v !== (c.spec || '')) body.cast.push({ index: i, spec: v }); });
  f.places.forEach((p, i) => { const v = val(`scPlace${i}`); if (v !== null && v !== (p.spec || '')) body.places.push({ index: i, spec: v }); });
  f.scenes.forEach((sc, s) => sc.shots.forEach((shot, n) => {
    const item = { scene: s, shot: n };
    for (const [key, id] of [['start', `scStart${s}_${n}`], ['action', `scAction${s}_${n}`], ['end', `scEnd${s}_${n}`]]) {
      const v = val(id); if (v !== null && v !== (shot[key] || '')) item[key] = v;
    }
    if (Object.keys(item).length > 2) body.shots.push(item);
  }));
  return body;
}
async function saveFilmScript(id, then = null) {
  const body = scriptChanges(films.find(x => x.id === id)), changed = body.cast.length + body.places.length + body.shots.length;
  try {
    if (changed) await post(`/api/films/${id}/script`, body);
    if (then) await post(then, {});
    toast(then ? 'Approved. The cast, the places and the storyboard are being drawn.' : changed ? 'Script saved.' : 'Nothing was changed.', 'ok');
    await load(); draw(true);
  } catch (e) { fail(e); }  // the fields keep what was typed
}
const approveFilmScript = id => saveFilmScript(id, `/api/films/${id}/script/approve`);

function detail(f) {
  if (f.status === 'script') return scriptDetail(f);
  const act = f.status === 'review' ? `<button class="btn primary" onclick="app.approveFilm('${f.id}')">${ic('play', 'sm')}Approve and render video</button>`
    : ACTIVE.includes(f.status) ? `<button class="btn" onclick="app.stopFilm('${f.id}')">Stop</button>`
    : f.status === 'done' ? '' : `<button class="btn primary" onclick="app.resumeFilm('${f.id}')">${ic('retry', 'sm')}Resume</button>`;
  const o = f.outline;
  const thumb = (x, kind, i) => `<figure>${x.url ? `<img src="${x.url}" alt="" onclick="app.zoom('${x.url}')">` : `<div class="fph">${x.state === 'running' ? 'Drawing' : 'Waiting'}</div>`}<figcaption>${esc(x.name)}</figcaption>
    <button class="btn ghost" onclick="app.adjustFilmPart(this,'${f.id}','${kind}',${i})" title="Change how ${esc(x.name)} looks and draw it again">${ic('sliders', 'sm')}Adjust</button></figure>`;
  const thumbs = f.cast.map((x, i) => thumb(x, 'cast', i)).join('') + f.places.map((x, i) => thumb(x, 'place', i)).join('');
  return `<div class="dh"><button class="btn icon ghost" style="margin-left:0" onclick="app.showFilm(null)" aria-label="All films">${ic('left')}</button><b>${esc(f.name || 'Untitled film')}</b>
      <button class="btn icon ghost" onclick="app.closeFilms()" aria-label="Close">${ic('x')}</button></div>
    <div class="db">
      <div class="fsec"><div class="fstatus">${esc(progress(f))}</div>${f.error ? `<p class="ferr">${esc(f.error)}</p>` : ''}
        <div class="row">${act}<button class="btn ghost" style="margin-left:auto" onclick="app.deleteFilm('${f.id}')">${ic('trash', 'sm')}Delete film</button></div></div>
      ${f.video ? `<div class="fsec"><video class="ffilm" src="${f.video}" controls playsinline></video></div>` : ''}
      ${o ? `<div class="fsec"><p>${esc(o.logline)}</p><p class="muted">${esc(o.look)}</p>${briefLine(f)}</div><div class="fthumbs">${thumbs}</div>` : `<div class="qempty">${esc(f.prompt)}</div>`}
      ${f.scenes.map((sc, s) => `<div class="fsec"><h4>Scene ${s + 1}: ${esc(sc.title)} <small>${esc(sc.place)} · ${mins(sc.seconds)}</small></h4><p class="muted">${esc(sc.summary)}</p></div>
        <div class="fgrid">${sc.shots.map((shot, n) => shotCard(f, s, n, shot)).join('')}</div>`).join('')}
    </div>`;
}
function scriptDetail(f) {
  return `<div class="dh"><button class="btn icon ghost" style="margin-left:0" onclick="app.showFilm(null)" aria-label="All films">${ic('left')}</button><b>${esc(f.name || 'Untitled film')}</b>
      <button class="btn icon ghost" onclick="app.closeFilms()" aria-label="Close">${ic('x')}</button></div>
    <div class="db">
      <div class="fsec"><div class="fstatus">${esc(progress(f))}</div>${f.error ? `<p class="ferr">${esc(f.error)}</p>` : ''}
        <div class="row"><button class="btn" onclick="app.stopFilm('${f.id}')">Stop</button><button class="btn ghost" style="margin-left:auto" onclick="app.deleteFilm('${f.id}')">${ic('trash', 'sm')}Delete film</button></div></div>
      ${scriptForm(f)}
    </div>`;
}
async function act(path, body, okText) {
  try { await post(path, body || {}); if (okText) toast(okText, 'ok'); await load(); draw(true); } catch (e) { fail(e); }
}
const approveFilm = id => act(`/api/films/${id}/approve`, {}, 'Approved. The Shots render one after another, then the film is joined.');
const stopFilm = id => act(`/api/films/${id}/stop`, {}, 'Stopped. What is made so far is kept.');
const resumeFilm = id => act(`/api/films/${id}/resume`, {}, 'Carrying on from where it stopped.');
async function deleteFilm(id) {
  const f = films.find(x => x.id === id), busy = ACTIVE.includes(f.status);
  if (!await ask(`Delete ${f.name || 'this film'}?`, `${busy ? 'What is still rendering for it is cancelled. ' : ''}Its pictures and videos stay in your Library; only the film and its storyboard go.`, 'Delete', true)) return;
  try { await del(`/api/films/${id}`); openId = null; editing = null; await load(); draw(true); toast('Film deleted.'); } catch (e) { fail(e); }
}
const retakeFilmShot = (id, s, n) => act(`/api/films/${id}/take-again`, { scene: s, shot: n }, 'Taking that Shot again, then joining the film.');
async function extendFilmShot(id, s, n) {
  const can = films.find(x => x.id === id).scenes[s].shots[n].extend || { ok: true };
  if (!can.ok) { toast(can.why, '', null, 9000); return; }  // the studio's own reason, and what does work
  const said = await askText('Make this Shot longer', 'Whole seconds to add, 1 to 20', 'Make longer', false, '2');
  if (said === null || said === undefined) return;
  const seconds = Number(said);
  if (!(Number.isInteger(seconds) && seconds >= 1 && seconds <= 20)) { toast('Add a whole number of seconds, 1 to 20.'); return; }
  act(`/api/films/${id}/extend`, { scene: s, shot: n, seconds }, 'Making that Shot longer, then joining the film.');
}
// Take a Shot's last frame away: its video is then made from the first frame alone.
const removeFilmEnding = (id, s, n) => act(`/api/films/${id}/redraw`, { scene: s, shot: n, which: 'end', caption: '' }, 'Ending removed.');
async function redrawFilmFrame(id, s, n, which) {
  const f = films.find(x => x.id === id), shot = f.scenes[s].shots[n];
  const caption = await askText(which === 'start' ? 'Redraw the first frame' : 'The frame this Shot ends on',
    which === 'start' ? 'What the first frame shows' : 'The same view a few seconds later, with one change', 'Redraw', true, shot[which] || '');
  if (caption === null || caption === undefined || !String(caption).trim()) return;
  act(`/api/films/${id}/redraw`, { scene: s, shot: n, which, caption: String(caption) }, 'Drawing it again.');
}

const refreshFilms = async () => { await load(); draw(true); };
provide('films', { saveFilmScript, approveFilmScript, refreshFilms, openFilms, closeFilms, showFilm, approveFilm, stopFilm, resumeFilm, redrawFilmFrame, removeFilmEnding, deleteFilm, editFilmShot, saveFilmShot, retakeFilmShot, extendFilmShot });
