// Films: a whole film from one prompt, in a side panel. The Creator reads the Outline, reviews the Storyboard
// (the first frame of every Shot, and a last frame where the ending must be exact), redraws what is wrong,
// approves it, and watches the video come in.
import { app, provide } from './app.js';
import { api, post, del } from './api.js';
import { $, esc, ic, toast, fail, ask, askText, openDrawer, closeDrawer } from './ui.js';

const DRAWER = 'fdrawer';
const STATUS = { planning: 'Writing the outline', drawing: 'Drawing the storyboard', review: 'Storyboard ready for your review',
                 rendering: 'Rendering the video', done: 'Finished', stopped: 'Stopped', failed: 'Stopped on an error' };
const ACTIVE = ['planning', 'drawing', 'rendering'];
let films = [], openId = null, key = '', timer = null;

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
export function closeFilms() { closeDrawer(DRAWER); clearInterval(timer); timer = null; openId = null; }
function showFilm(id) { openId = id; draw(true); }

function draw(force = false) {
  const d = $(DRAWER); if (!d) return;
  const f = openId && films.find(x => x.id === openId);
  const k = JSON.stringify(f || films.map(x => [x.id, x.status, x.counts]));
  if (!force && k === key) return;
  const top = d.querySelector('.db') ? d.querySelector('.db').scrollTop : 0;
  key = k;
  d.innerHTML = f ? detail(f) : list();
  if (d.querySelector('.db')) d.querySelector('.db').scrollTop = top;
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
function shotCard(f, s, n, shot) {
  const busy = shot.video_state === 'running' || shot.video_state === 'queued';
  return `<div class="fshot">
    ${shot.video_url ? `<video src="${shot.video_url}" controls loop muted playsinline preload="none" poster="${shot.start_url || ''}"></video>` : frame(shot.start_url, shot.start_state, 'First frame')}
    ${shot.end ? `<div class="fend">${frame(shot.end_url, shot.end_state, 'Last frame')}<span>ends on</span></div>` : ''}
    <div class="fmeta num">Shot ${n + 1} · ${shot.seconds} s · ${esc(shot.size)} · ${esc(shot.camera)}${busy ? ' · rendering' : ''}</div>
    <p>${esc(shot.start)}</p><p class="muted">${esc(shot.action)}</p>
    <div class="row"><button class="btn ghost" onclick="app.redrawFilmFrame('${f.id}',${s},${n},'start')">${ic('retry', 'sm')}Redraw</button>
      <button class="btn ghost" onclick="app.redrawFilmFrame('${f.id}',${s},${n},'end')">${shot.end ? 'Redraw ending' : 'Set an ending'}</button></div>
  </div>`;
}
function detail(f) {
  const act = f.status === 'review' ? `<button class="btn primary" onclick="app.approveFilm('${f.id}')">${ic('play', 'sm')}Approve and render video</button>`
    : ACTIVE.includes(f.status) ? `<button class="btn" onclick="app.stopFilm('${f.id}')">Stop</button>`
    : f.status === 'done' ? '' : `<button class="btn primary" onclick="app.resumeFilm('${f.id}')">${ic('retry', 'sm')}Resume</button>`;
  const o = f.outline;
  const thumbs = [...f.cast, ...f.places].map(x => `<figure>${x.url ? `<img src="${x.url}" alt="" onclick="app.zoom('${x.url}')">` : '<div class="fph">Waiting</div>'}<figcaption>${esc(x.name)}</figcaption></figure>`).join('');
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
async function act(path, body, okText) {
  try { await post(path, body || {}); if (okText) toast(okText, 'ok'); await load(); draw(true); } catch (e) { fail(e); }
}
const approveFilm = id => act(`/api/films/${id}/approve`, {}, 'Approved. The Shots render one after another, then the film is joined.');
const stopFilm = id => act(`/api/films/${id}/stop`, {}, 'Stopped. What is made so far is kept.');
const resumeFilm = id => act(`/api/films/${id}/resume`, {}, 'Carrying on from where it stopped.');
async function deleteFilm(id) {
  const f = films.find(x => x.id === id), busy = ACTIVE.includes(f.status);
  if (!await ask(`Delete ${f.name || 'this film'}?`, `${busy ? 'What is still rendering for it is cancelled. ' : ''}Its pictures and videos stay in your Library; only the film and its storyboard go.`, 'Delete', true)) return;
  try { await del(`/api/films/${id}`); openId = null; await load(); draw(true); toast('Film deleted.'); } catch (e) { fail(e); }
}
async function redrawFilmFrame(id, s, n, which) {
  const f = films.find(x => x.id === id), shot = f.scenes[s].shots[n];
  const caption = await askText(which === 'start' ? 'Redraw the first frame' : 'The frame this Shot ends on',
    which === 'start' ? 'What the first frame shows' : 'The same view a few seconds later, with one change', 'Redraw', true, shot[which] || '');
  if (caption === null || caption === undefined || !String(caption).trim()) return;
  act(`/api/films/${id}/redraw`, { scene: s, shot: n, which, caption: String(caption) }, 'Drawing it again.');
}

provide('films', { openFilms, closeFilms, showFilm, approveFilm, stopFilm, resumeFilm, redrawFilmFrame, deleteFilm });
