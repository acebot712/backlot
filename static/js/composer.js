// The composer docked at the bottom: mode, prompt, settings, idea sparks, attachments, @mentions,
// Enhance and Create. It owns the form's state; other modules fill it through the load* functions.
import { app, provide } from './app.js';
import { api, post, del, fileUrl } from './api.js';
import { store } from './store.js';
import { CAMS, COLOR_SW, DESC, TEMPO_DESC, SIZE_NAME, PRESET_KEYS, SURPRISE, cap, lab, camLabel, shapeName, aspectName } from './catalog.js';
import { $, esc, ic, toast, fail, openPop, closePop, optList, pop, approx, askText } from './ui.js';
import { remaining, running, waitingCount } from './jobs.js';
import { refresh } from './poll.js';

// ---------- form state
let mode = 'image';                       // image | video | film; director only for a new take of an old Director Shot
const kind = () => mode === 'image' ? 'image' : 'video';
const director = () => mode === 'director';
const film = () => mode === 'film';   // a whole Film from one prompt; it uses the video settings
const IMG_QUALITY = { draft: 'Draft', fast: 'Quick', max: 'Best detail' };
// image models this Mac has installed; the chip shows only when there is a choice
const models = () => ((mode === 'image' ? store.opt.image_models : store.opt.video_models) || []).filter(m => m.installed);
const modelName = id => (models().find(m => m.id === id) || models()[0] || {}).name || '';
// What the chosen model can take and make (each model's "can" in /api/options; the Director always renders with LTX-2.5).
// The composer shows only the controls that apply, and fit() drops a setting the model cannot honour, saying so.
const NO_LIMITS = { image: { refs: 10, elements: true }, video: { start: 'optional', end: true, look: true, sound: true, sizes: ['480p', '720p', '1080p'], max_seconds: 20, fps: [24, 25, 30] } };
// The Model a request gets when it names none: the server says which ("default" in /api/options).
const dflt = k => store.opt.default[k];
// A limit a request must keep (how many at once, a Film's length in seconds): the server says each ("limits" in /api/options).
const limit = k => store.opt.limits[k];
function can(k = kind()) {
  const list = (k === 'image' ? store.opt.image_models : store.opt.video_models) || [], id = k === 'video' && director() ? dflt('video') : S[k].model;
  return (list.find(m => m.id === id) || {}).can || NO_LIMITS[k];
}
const picked = k => ((k === 'image' ? store.opt.image_models : store.opt.video_models) || []).find(m => m.id === S[k].model) || { name: 'This model' };
function fit() {
  const dropped = [], v = S.video, c = can('video'), ci = can('image');
  if (!c.sizes.includes(v.res)) v.res = c.sizes.includes('480p') ? '480p' : c.sizes[0];
  if (v.seconds !== 'auto' && Number(v.seconds) > c.max_seconds) { v.seconds = String(c.max_seconds); dropped.push(`length set to ${c.max_seconds} s, its longest`); }
  if (mode === 'video') {   // the frame slots belong to Video mode only
    if (slots.end && !c.end) { slots.end = null; dropped.push('end frame taken off, it does not use one'); }
    if (slots.look && !c.look) { slots.look = null; dropped.push('look reference taken off, it does not use one'); }
    if (slots.start && !c.start) { slots.start = null; dropped.push('start frame taken off, it does not use one'); }
    if (!c.sound && S.preset.language !== 'auto') S.preset.language = 'auto';
  }
  if (mode === 'image' && refs.length > ci.refs) { refs = refs.slice(0, ci.refs); dropped.push(ci.refs ? `kept the first ${ci.refs} reference images` : 'reference images taken off, it reads text only'); }
  if (mode === 'image' && (!ci.refs || ci.reads) && S.image.aspect === 'ref') S.image.aspect = '1:1';
  if (mode === 'image' && ci.qualities && !ci.qualities.includes(S.image.quality)) {
    dropped.push(`quality set to Quick, ${IMG_QUALITY[S.image.quality] || 'that quality'} is not available for it on this Mac`); S.image.quality = 'fast';
  }
  if (mode === 'image' && ci.looks && S.preset.style !== 'auto' && !ci.looks.includes(S.preset.style)) {
    dropped.push(`Look set back to Auto, it draws ${ci.draws || 'its own look'} only`); S.preset.style = 'auto';
  }
  return dropped;
}
const S = {
  image: { aspect: '1:1', quality: 'fast', model: '', count: 1 },   // model: the default of its kind, set once the options are here (setMode)
  video: { aspect: '16:9', res: '720p', quality: 'draft', model: '', seconds: '4', fps: 24, count: 1, sound: true },  // sound: a silent Model's clip is given a soundtrack
  film: { seconds: null, aspect: null, auto: false, script: false, sound: true, imageModel: null, redraw: 0.5 },  // imageModel: draws the cast and places (null: FLUX Klein) and redraws each Shot by redraw  // null: read it from the prompt, or let Backlot decide
  preset: { style: 'auto', genre: 'auto', color: 'auto', tempo: 'auto', language: 'auto', camera: 'auto' },
  seed: -1,
};
let refs = [];
const slots = { start: null, end: null, look: null };
let enhanceJob = null, enhanceUndo = null;

export function setMode(m) {
  S.image.model ||= dflt('image'); S.video.model ||= dflt('video');
  mode = m;
  document.querySelectorAll('#modes button').forEach(b => b.classList.toggle('active', b.dataset.m === m));
  $('prompt').classList.toggle('hidden', director());
  $('dfields').classList.toggle('hidden', !director());
  drawComposer();
  (director() ? $('dWho') : $('prompt')).focus({ preventScroll: true });
}
document.querySelectorAll('#modes button').forEach(b => b.onclick = () => setMode(b.dataset.m));

function placeholder() {
  if (mode === 'film') return 'Describe the film in your own words. Say as much or as little as you like: the story, the look, how long, the light, the camera. Backlot works out the rest. @Name uses a saved character, place or prop.';
  if (mode === 'image') return can().refs ? 'What do you want to see? Describe it in your own words, or tap an idea below.'
                                          : 'What do you want to see? This model reads text only: describe it, or list tags.';
  return can().sound ? 'What happens in the clip? Say what moves, and what we hear.' : 'What happens in the clip? Say what moves. This model makes silent clips.';
}
function drawComposer() {
  const dropped = store.opt ? fit() : [];
  if (dropped.length) toast(`${picked(kind()).name}: ${dropped.join(', ')}.`);
  $('prompt').placeholder = placeholder();
  drawSlots(); drawSparks(); drawBar(); drawHint(); autoGrow(); refreshDirectorEstimate();
}
function setPrompt(t) { $('prompt').value = t; autoGrow(); }

// ---------- idea sparks: tap a phrase to add it; Surprise me fills a whole idea
const SPARKS = {
  image: ['at golden hour', 'on a rainy neon night', 'in soft morning mist', 'as a close-up portrait', 'as a wide, epic view', 'seen from above',
          'shot on 35 mm film', 'as a dreamy watercolor', 'made of paper cutouts', 'as a tiny diorama', 'in a snow globe', 'underwater',
          'with floating lanterns', 'in a bustling night market', 'cozy and warm', 'eerie and quiet', 'with dramatic shadows', 'in pastel colors'],
  video: ['the camera slowly pushes in', 'wind moves through the scene', 'rain starts to fall', 'they turn and smile at the camera', 'a light flickers on',
          'snow drifts down', 'soft footsteps and birdsong', 'a door creaks open', 'leaves swirl past', 'they laugh, then look up', 'distant thunder rolls',
          'everything slows to slow motion'],
};
let sparkSeed = Math.floor(Math.random() * 100);
function drawSparks() {
  const el = $('sparks');
  if (director()) { el.innerHTML = `<button class="spark dice" onclick="app.surprise()">${ic('dice', 'sm')}Surprise me</button>`; return; }
  const heard = /footsteps|birdsong|thunder|creaks|laugh/, pick = [];
  const pool = kind() === 'video' && !can().sound ? SPARKS.video.filter(t => !heard.test(t)) : SPARKS[kind()];
  for (let i = 0; i < 6; i++) pick.push(pool[(sparkSeed + i * 7) % pool.length]);
  el.innerHTML = `<button class="spark dice" onclick="app.surprise()" title="Surprise me: fills in a whole idea that suits the chosen model">${ic('dice', 'sm')}Surprise me</button>` +
    `<button class="spark more" onclick="app.moreSparks()" title="Show other phrases to add" aria-label="Other ideas">${ic('retry', 'sm')}</button>` +
    [...new Set(pick)].map(t => `<button class="spark" onclick="app.addSpark(this.dataset.t)" data-t="${esc(t)}">${ic('plus', 'sm')}${esc(t)}</button>`).join('');
}
function moreSparks() { sparkSeed += 6; drawSparks(); }
function addSpark(t) {
  const ta = $('prompt'), v = ta.value.trim();
  ta.value = v ? v.replace(/[.\s]*$/, '') + ', ' + t : cap(t);
  autoGrow(); ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
}
function surprise() {
  if (director()) {
    const [w, h, x] = SURPRISE.director[Math.floor(Math.random() * SURPRISE.director.length)];
    $('dWho').value = store.elements.some(e => w.startsWith('@' + e.name)) || !w.startsWith('@') ? w : w.replace(/^@/, '');
    $('dWhere').value = h; $('dWhat').value = x; return;
  }
  // an idea written the way the chosen model reads: tags for a tag model, a photo for a photo model, no sound for a silent one
  const own = (picked(kind()).guide || {}).examples || [], plain = S[kind()].model === dflt(kind());
  const pool = own.length ? (plain ? [...SURPRISE[kind()], ...own] : own) : SURPRISE[kind()];
  let t; do { t = pool[Math.floor(Math.random() * pool.length)]; } while (pool.length > 1 && t === $('prompt').value);
  setPrompt(t); $('prompt').focus();
}

// ---------- slots (references and video frames) and the settings bar
function drawSlots() {
  let h = '';
  if (mode === 'image') {
    const reads = can().reads;  // a Model that keeps what a reference shows: there is nothing to name in the prompt
    h = refs.map((r, i) => `<div class="slot filled" title="${reads ? `Reference ${i}: the person or thing it shows is kept in the picture` : `Reference ${i}: name it &lt;ref_image_${i}&gt; in the prompt`}"><img src="${r.url}" alt=""><span class="lbl">ref ${i}</span>
          <button class="x" onclick="app.detach('ref',${i})" aria-label="Remove reference ${i}">${ic('x', 'sm')}</button></div>`).join('');
    if (refs.length < can().refs) h += `<button class="slot" onclick="app.addPop(this,'ref')" title="Add reference images (or drop or paste them)">${ic('plus')}<span>Ref</span></button>`;
  } else if (mode === 'video') {
    const c = can(), need = c.start === 'required' && !slots.start;
    h = [['start', 'Start', 'start'], ['end', 'End', 'end'], ['look', 'Look', 'eye']].filter(([k]) => c[k]).map(([k, l, i]) => slots[k]
      ? `<div class="slot filled" title="${l} frame"><img src="${slots[k].url}" alt=""><span class="lbl">${l}</span><button class="x" onclick="app.detach('${k}')" aria-label="Remove ${l}">${ic('x', 'sm')}</button></div>`
      : `<button class="slot ${k === 'start' && need ? 'need' : ''}" onclick="app.addPop(this,'${k}')" title="${k === 'look' ? 'Look reference: guides identity and style without appearing' : k === 'start' && need ? 'Start frame: this model needs one' : l + ' frame'}">${ic(i)}<span>${l}</span></button>`).join('');
  }
  $('slots').innerHTML = h;
  $('slots').classList.toggle('hidden', !h);
}
function chip(on, iconName, text, set = false, title = '') {
  return `<button class="chip ${set ? 'set' : ''}" onclick="app.${on}" title="${esc(title)}">${iconName ? ic(iconName) : ''}<span class="lbl">${text}</span></button>`;
}
const arIcon = a => { if (a === 'ref') a = '1:1'; const [w, h] = a.split(':').map(Number); const s = 12 / Math.max(w, h); return `<i class="ar" style="width:${Math.round(w * s)}px;height:${Math.round(h * s)}px"></i>`; };
const FILM_LENGTHS = [[10, '10 s'], [20, '20 s'], [30, '30 s'], [60, '1 min'], [120, '2 min'], [300, '5 min'], [600, '10 min'], [1320, '22 min']];
const filmLength = n => (FILM_LENGTHS.find(([v]) => v === n) || [n, n < 90 ? n + ' s' : Math.round(n / 6) / 10 + ' min'])[1];
function filmLengthPop(el) {
  const p = openPop(el, `<h4>Film length</h4>` + optList([{ label: 'Auto', sub: 'what your prompt says, else about 20 s', on: 'app.setFilmLength(null)', active: S.film.seconds === null }]) +
    `<div class="grid2">${FILM_LENGTHS.map(([n, l]) =>
      `<button class="opt ${S.film.seconds === n ? 'active' : ''}" onclick="app.setFilmLength(${n})">${l}<small>about ${Math.max(1, Math.round(n / 4))} shots</small></button>`).join('')}</div>` +
    `<div class="row"><input class="field num" id="filmIn" type="number" min="${limit('film_seconds')[0]}" max="${limit('film_seconds')[1]}" step="1" placeholder="Other, in seconds" style="width:170px"></div>`);
  if (!p) return;
  const inp = p.querySelector('#filmIn');
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') { const n = Math.round(Number(inp.value)); if (n >= limit('film_seconds')[0] && n <= limit('film_seconds')[1]) setFilmLength(n); } });
}
function setFilmLength(n) { S.film.seconds = n; drawComposer(); closePop(); }
function toggleFilmAuto() { S.film.auto = !S.film.auto; drawBar(); }
function toggleFilmScript() { S.film.script = !S.film.script; drawBar(); }
function toggleFilmSound() { S.film.sound = !S.film.sound; drawBar(); }
const videoSound = () => S.video.sound !== false;  // settings saved before this chip existed have no value: on
function toggleVideoSound() { S.video.sound = !videoSound(); drawBar(); }
function filmShapePop(el) {
  openPop(el, '<h4>Shape</h4>' + optList([{ label: 'Auto', sub: 'what your prompt says, else wide', on: 'app.setFilmShape(null)', active: S.film.aspect === null }]) +
    '<div class="grid2">' + store.opt.aspects.map(a =>
      `<button class="opt ${a === S.film.aspect ? 'active' : ''}" onclick="app.setFilmShape('${a}')">${arIcon(a)} ${shapeName(a)}<small>${a}</small></button>`).join('') + '</div>');
}
function setFilmShape(a) { S.film.aspect = a; drawComposer(); closePop(); }
const imageModels = () => (store.opt.image_models || []).filter(m => m.installed);
const filmImageModel = () => imageModels().find(m => m.id === S.film.imageModel) || imageModels().find(m => m.id === 'flux') || { id: 'flux', name: 'FLUX Klein' };
// A Film's style is chosen by what the pictures look like, not by a Model's name: each image Model says what it draws.
const filmStyle = m => ({ anime: 'Anime', photos: 'Photoreal' })[(m.can || {}).draws] || 'Standard';
function filmImageModelPop(el) {
  openPop(el, '<h4>Style of the pictures</h4>' + optList(imageModels().map(m =>
    ({ label: filmStyle(m), sub: `${m.name}: ${m.about || ''}`, on: `app.setFilmImageModel('${m.id}')`, active: filmImageModel().id === m.id }))) +
    '<p class="note">The chosen model draws each character and each place once. FLUX Klein then lays out every Shot from those pictures, which keeps them the same from Shot to Shot.</p>' +
    (filmImageModel().id === 'flux' ? '' : filmReads() ? `<p class="note">Every Shot is drawn straight from those pictures, one character at a time, so people and places stay the same. A Shot with two characters takes two passes.</p>` : '<h4>Shots redrawn by ' + esc(filmImageModel().name) + '</h4>' + optList(REDRAWS.map(([v, label, sub]) =>
      ({ label, sub, on: `app.setFilmRedraw(${v})`, active: S.film.redraw === v }))) +
      '<p class="note">More redraw: more of what this model draws, less likeness to the cast pictures.</p>'));
}
const REDRAWS = [[0, 'Off', 'FLUX Klein draws every Shot'], [0.35, 'Light', 'keeps faces and layout closely'], [0.5, 'Medium', 'a balance'], [0.65, 'Strong', 'most of the picture is redrawn']];
// A style that reads the place and cast pictures itself draws each Shot from them: there is no layout to redraw.
const filmReads = () => (store.opt.film_reads || []).includes(filmImageModel().id);
const filmRedraw = () => filmImageModel().id === 'flux' || filmReads() ? 0 : S.film.redraw;
function setFilmRedraw(v) { S.film.redraw = v; drawComposer(); closePop(); }
function setFilmImageModel(id) { S.film.imageModel = id === 'flux' ? null : id; drawComposer(); closePop(); }
function drawFilmBar() {
  const s = S.video;
  let h = `<button class="chip ic" title="Saved characters, places and props (type @)" onclick="app.openLib('elements')">${ic('at')}</button><span class="sep"></span>`;
  const a = S.film.aspect;
  h += `<button class="chip ${a ? 'set' : ''}" onclick="app.filmShapePop(this)" title="The film's shape. Auto follows your prompt.">${arIcon(a || '16:9')}<span class="lbl">${a ? shapeName(a) : 'Auto shape'}</span></button>`;
  h += chip('filmLengthPop(this)', 'clock', S.film.seconds ? filmLength(S.film.seconds) : 'Auto length', !!S.film.seconds, 'How long the film is. Auto follows your prompt.');
  h += chip('qualityPop(this)', 'gauge', `${SIZE_NAME[s.res]} · ${s.quality === 'final' ? 'Final' : 'Preview'}`, s.quality === 'final' || s.res !== '720p', 'Size and quality of every Shot');
  if (models().length > 1) h += chip('modelPop(this)', 'layers', modelName(s.model), s.model !== dflt('video'), 'Video model');
  if (imageModels().length > 1) h += chip('filmImageModelPop(this)', 'image', filmStyle(filmImageModel()) + (filmReads() ? ' · from references' : filmRedraw() ? ` · ${REDRAWS.find(r => r[0] === S.film.redraw)[1].toLowerCase()} redraw` : filmImageModel().id === 'flux' ? '' : ' cast'), filmImageModel().id !== 'flux', 'The style of the film\'s pictures: which image model draws the cast and places, and how much it redraws each Shot');
  if (!can('video').sound) h += chip('toggleFilmSound()', 'sound', S.film.sound ? 'Sound added' : 'Silent', S.film.sound, 'This video model makes silent clips. The film is given sound in layers, mixed when it is joined: effects for each Shot, from what happens in it, over a background for each scene (needs Add sound installed)');
  h += chip('toggleFilmScript()', 'book', S.film.script ? 'Pause at script' : 'No script pause', !!S.film.script, 'Stop once the script is written, so you can read and change every scene and Shot before anything is drawn');
  h += chip('toggleFilmAuto()', 'eye', S.film.auto ? 'No pause' : 'Pause at storyboard', S.film.auto, 'Pause for your review once the storyboard is drawn, or render straight through');
  h += chip('openFilms()', 'film', 'Films', false, 'Your films');
  const enh = `<button class="chip ${enhanceJob ? 'set' : ''} enh ${enhanceJob ? 'busy' : ''}" id="enh" onclick="app.enhance()" title="Improve: tells your idea more fully for a film of this length, keeping everything you wrote. Read it and change it before you create. You can undo it.">${ic('spark')}<span class="lbl">${enhanceJob ? 'Improving' : 'Improve'}</span></button>`;
  $('dbar').innerHTML = `<div class="chips">${h}</div><div class="end">${enh}<button class="go" id="go" onclick="app.submitJob()">${goLabel()}</button></div>`;
}
function drawBar() {
  if (film()) { drawFilmBar(); return; }
  const p = S.preset, s = S[kind()], c = can();
  const look = [p.style, p.genre, p.color].filter(v => v !== 'auto');
  let h = `<button class="chip ic" title="Elements: your saved characters, places and props. Type @ and a name to use one" onclick="app.openLib('elements')">${ic('at')}</button><span class="sep"></span>`;
  h += `<button class="chip" onclick="app.aspectPop(this)" title="Shape: ${s.aspect}. Wide, tall or square">${arIcon(s.aspect)}<span class="lbl">${shapeName(s.aspect)}</span></button>`;
  if (mode === 'image') h += chip('qualityPop(this)', 'gauge', IMG_QUALITY[S.image.quality] || 'Quick', S.image.quality !== 'fast', 'Quality: Draft is rough and fast, Quick suits most ideas, Best detail is the slowest');
  else {
    h += chip('qualityPop(this)', 'gauge', `${SIZE_NAME[s.res]} · ${s.quality === 'final' ? 'Final' : 'Preview'}`, s.quality === 'final' || s.res !== '720p', 'Size and quality: bigger and Final look better and take much longer. Try Preview first');
    h += chip('durationPop(this)', 'clock', s.seconds === 'auto' ? (c.max_seconds < 20 ? `Auto, up to ${c.max_seconds} s` : 'Auto length') : s.seconds + ' s', false, `Length, up to ${c.max_seconds} s`);
  }
  if (mode === 'video' && !director() && !c.sound) h += chip('toggleVideoSound()', 'sound', videoSound() ? 'Sound added' : 'Silent', videoSound(), 'This video model makes silent clips. A clip up to 30 seconds is given a soundtrack made from its picture once it is done (needs Add sound installed)');
  if (!director() && models().length > 1) h += chip('modelPop(this)', 'layers', modelName(s.model), s.model !== dflt(kind()), 'Model: which one makes it. Each is good at different things');
  if (!director() && ((picked(kind()).guide || {}).how || []).length) h += chip('tipsPop(this)', 'book', 'Tips', false, `How to get the best from ${picked(kind()).name}, with an example`);
  if (mode !== 'image') h += chip('cameraPop(this)', 'camera', p.camera === 'auto' ? 'Camera' : camLabel(p.camera), p.camera !== 'auto', 'Camera move: adds one move to your idea, such as a push in or a pan');
  h += chip('stylePop(this)', 'palette', look.length ? look.map(v => lab(['style', 'genre', 'color'][[p.style, p.genre, p.color].indexOf(v)], v)).join(' · ') : 'Look', look.length > 0, 'Look, mood and colors: the style of the picture, added to your idea');
  if (mode !== 'image') {
    h += chip('tempoPop(this)', 'speed', p.tempo === 'auto' ? 'Pacing' : lab('tempo', p.tempo), p.tempo !== 'auto', 'Pacing: slow and calm, fast, slow motion or timelapse');
    if (c.sound) h += chip('languagePop(this)', 'globe', p.language === 'auto' ? 'Dialogue' : p.language, p.language !== 'auto', 'Dialogue: the language any spoken words are in');
  }
  if (mode === 'image') h += chip(`openLib('templates')`, 'book', 'Templates', false, 'Templates: ready-made ideas to start from, some using your own photo');
  if (!director()) h += `<span class="stepper" title="How many to make at once, each a little different (up to ${limit('count')[1]})"><button onclick="app.setCount(-1)" aria-label="Fewer">${ic('minus', 'sm')}</button><span class="num">${s.count}×</span><button onclick="app.setCount(1)" aria-label="More">${ic('plus', 'sm')}</button></span>`;
  const rates = kind() === 'video' && c.fps.length > 1;
  h += `<button class="chip ${S.seed >= 0 || (rates && S.video.fps !== 24) ? 'set' : ''}" onclick="app.advPop(this)" title="Fine-tuning: seed${rates ? ' and frame rate' : ''}">${ic('sliders')}<span class="lbl">More</span></button>`;
  h = `<div class="chips">${h}</div><div class="end">`;
  if (!director()) h += `<button class="chip ${enhanceJob ? 'set' : ''} enh ${enhanceJob ? 'busy' : ''}" id="enh" onclick="app.enhance()" title="Improve: rewrites your idea with richer detail, the way ${esc(picked(kind()).name)} reads it. You can undo it.">${ic('spark')}<span class="lbl">${enhanceJob ? 'Improving' : 'Improve'}</span></button>`;
  h += `<button class="go" id="go" onclick="app.submitJob()">${goLabel()}</button></div>`;
  $('dbar').innerHTML = h;
}
// How long settings not queued yet would take, as text ("~2 min"), or nothing until the server has answered. The server
// works it out (POST /api/estimate); answers are kept until another Job finishes, since those are what it learns from.
const SETTINGS = ['model', 'quality', 'res', 'seconds', 'fps', 'size'];
let guesses = new Map(), wanted = [], asking = false, learnedFrom = -1;
function timeFor(kind, p, times = 1) {
  const done = store.jobs.filter(j => j.status === 'done').length;
  if (done !== learnedFrom) { guesses = new Map(); learnedFrom = done; }
  const settings = Object.fromEntries(SETTINGS.filter(k => p[k] != null).map(k => [k, p[k]])), key = kind + JSON.stringify(settings);
  if (guesses.has(key)) return guesses.get(key) ? approx(guesses.get(key) * times) : '';
  if (!wanted.some(w => w.key === key)) wanted.push({ key, kind, settings });
  if (!asking) { asking = true; queueMicrotask(askTimes); }
  return '';
}
async function askTimes() {
  const batch = wanted; wanted = [];
  try {
    const r = await api('/api/estimate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ requests: batch.map(({ kind, settings }) => ({ kind, settings })) }) });
    batch.forEach((w, i) => guesses.set(w.key, r.seconds[i]));
  } catch { batch.forEach(w => guesses.set(w.key, 0)); }   // no answer: show no time rather than a wrong one
  asking = false;
  if (wanted.length) { asking = true; queueMicrotask(askTimes); }
  drawBar();
}
// The times the quality and size pickers show, asked for ahead so they are there when a picker opens.
function warmTimes() {
  if (mode === 'image') (can().qualities || []).forEach(q => timeFor('image', { quality: q, model: S.image.model }));
  else if (mode === 'video') can().sizes.forEach(r => timeFor('video', { ...S.video, res: r }));
}
function goLabel() {
  if (film()) return `Make the film <small>${S.film.seconds ? `about ${Math.max(1, Math.round(S.film.seconds / 4))} shots` : 'from your prompt'}</small>`;
  if (director()) return `Plan the shot${dirEst ? ` <small>then ${approx(dirEst)}</small>` : ''}`;
  const n = S[kind()].count;
  warmTimes();
  return `Create${n > 1 ? ' ' + n : ''} <small>${timeFor(kind(), currentParams(), n)}</small>`;
}
// Each refresh: the hint line and the Create button's time follow the queue.
export function drawStatus() {
  drawHint();
  const g = $('go'); if (g && !g.disabled) g.innerHTML = goLabel();
}
// The sentence that says a mode's model is not installed and how to get it (from /api/options), or '' when it is there.
const notInstalled = () => ((store.opt && store.opt.setup && store.opt.setup.messages) || {})[mode] || '';
function drawHint() {
  const run = running(), waiting = waitingCount(), gap = notInstalled();
  $('dhint').classList.toggle('warn', !!gap);
  if (gap) { $('dhint').innerHTML = ic('alert', 'sm') + ' ' + esc(gap); return; }
  if (mode !== 'image' && store.memory && !run) {  // a video model loaded into a full Mac runs many times slower
    $('dhint').innerHTML = ic('alert', 'sm') + ' ' + esc(`This Mac is short of memory (${store.memory.swap_gb} GB in swap), so video will be slow. Quitting other apps first helps.`);
    return;
  }
  const t = run ? `Developing now, ready in ${approx(remaining(run))}${waiting ? ` · ${waiting} waiting` : ''}. Keep creating, new ideas wait in line.`
    : mode === 'film' ? 'One prompt becomes a whole film. Backlot reads what you ask for, decides the rest, draws the storyboard, and waits for your OK before rendering video.'
    : mode === 'director' ? 'A new take of a Director shot: say who, where and what happens, and approve the plan before it renders. For new work, choose Film.'
    : mode === 'video' ? videoHint() : can().reads ? `${picked('image').name} keeps up to ${can().refs} Elements or reference images: a place and the people in it.${can().reads_by ? ` ${can().reads_by} places them, then ${picked('image').name} repaints the picture in its own look.` : ''} Each one adds a few minutes.`
    : can().refs ? 'Everything is made on this Mac. Nothing is uploaded.'
    : `${picked('image').name} draws ${can().draws ? can().draws + ', ' : ''}from text only: no reference images, and an @Name adds only the name.`;
  $('dhint').innerHTML = (run ? ic('clock', 'sm') + ' ' : '') + esc(t);
}
// One line on what the chosen video model takes and makes, so nothing on screen promises more.
function videoHint() {
  const c = can(), name = picked('video').name;
  if (c.start === 'optional' && c.end && c.sound) return 'Add a start frame to animate a picture, or just describe the clip.';
  const from = c.start === 'required' ? 'needs a start frame' : c.start ? 'from text or a start frame' : 'from text';
  return `${name}: ${from}${c.end ? ', can end on a frame' : ''}, up to ${c.max_seconds} s, ${c.sound ? 'with sound' : 'no sound'}.`;
}
function currentParams() {
  const s = S[kind()], p = S.preset;
  return kind() === 'image' ? { quality: s.quality, size: s.aspect, model: s.model } : { quality: s.quality, model: director() ? dflt('video') : s.model, res: s.res, size: s.aspect, seconds: s.seconds, fps: s.fps, ...p };
}
function setCount(d) { const s = S[kind()]; s.count = Math.min(limit('count')[1], Math.max(limit('count')[0], s.count + d)); drawBar(); }
// One setter for every picker choice: group is image, video or kind (the current one).
function setSetting(group, key, value) { S[group === 'kind' ? kind() : group][key] = value; drawComposer(); closePop(); }
function randomSeed() { S.seed = -1; $('seedIn').value = -1; drawBar(); }
function autoGrow() {
  const ta = $('prompt'); ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, innerHeight * .3) + 'px';
  requestAnimationFrame(() => document.documentElement.style.setProperty('--dock-h', $('dock').offsetHeight + 'px'));
}
$('prompt').addEventListener('input', autoGrow);
addEventListener('resize', autoGrow);

// ---------- pickers
const set = (group, key, v) => `app.setSetting('${group}','${key}','${v}')`;
function aspectPop(el) {
  const cur = S[kind()].aspect;
  let html = '<h4>Shape</h4><div class="grid2">' + store.opt.aspects.map(a =>
    `<button class="opt ${a === cur ? 'active' : ''}" onclick="${set('kind', 'aspect', a)}">${arIcon(a)} ${shapeName(a)}<small>${a}</small></button>`).join('') + '</div>';
  if (mode === 'image' && can().refs && !can().reads) html += optList([{ label: 'Same shape as my first photo', on: set('image', 'aspect', 'ref'), active: cur === 'ref' }]);
  openPop(el, html);
}
// How to get the best from the chosen model, with an example to try (each model's "guide" in /api/options).
function tipsPop(el) {
  const m = picked(kind()), g = m.guide || { how: [], examples: [] }, eg = g.examples[0];
  openPop(el, `<h4>Getting the best from ${esc(m.name)}</h4><ul class="tips">${g.how.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` +
    (eg ? `<h4>An example</h4><p class="eg">${esc(eg)}</p>` + optList([{ label: 'Try this example', icon: 'wand', on: 'app.useTipExample()' },
      { label: 'Another idea like it', icon: 'dice', on: 'app.closePop();app.surprise()' }]) : ''));
}
function useTipExample() { const g = picked(kind()).guide; closePop(); if (g && g.examples[0]) { setPrompt(g.examples[0]); $('prompt').focus(); } }
function modelPop(el) {
  openPop(el, '<h4>Model</h4>' + optList(models().map(m =>
    ({ label: m.name, sub: m.about || '', on: set('kind', 'model', m.id), active: S[kind()].model === m.id }))));
}
function qualityPop(el) {
  if (mode === 'image') {
    openPop(el, '<h4>Quality</h4>' + optList([
      { label: 'Draft', sub: `rough and small, for storyboards, ${timeFor('image', { quality: 'draft', model: S.image.model })}`, on: set('image', 'quality', 'draft'), active: S.image.quality === 'draft' },
      { label: 'Quick', sub: `great for trying ideas, ${timeFor('image', { quality: 'fast', model: S.image.model })}`, on: set('image', 'quality', 'fast'), active: S.image.quality === 'fast' },
      { label: 'Best detail', sub: `slower, finer detail, ${timeFor('image', { quality: 'max', model: S.image.model })}`, on: set('image', 'quality', 'max'), active: S.image.quality === 'max' }]
      // only the qualities the chosen model offers here (FLUX Klein's Best detail needs its base model, which setup leaves out)
      .filter((o, i) => (can().qualities || ['draft', 'fast', 'max']).includes(['draft', 'fast', 'max'][i]))));
    return;
  }
  const v = S.video, e = (res, q) => timeFor('video', { ...v, res, quality: q });
  openPop(el, '<h4>Size</h4>' + optList(can().sizes.map(r =>
      ({ label: SIZE_NAME[r], sub: `${r}, ${e(r, v.quality)}`, on: set('video', 'res', r), active: v.res === r }))) +
    '<h4>Quality</h4>' + optList([
      { label: 'Preview', sub: 'fast, to try the idea', on: set('video', 'quality', 'draft'), active: v.quality === 'draft' },
      { label: 'Final', sub: 'cleaner motion, about 6× longer', on: set('video', 'quality', 'final'), active: v.quality === 'final' }]));
}
function durationPop(el) {
  const max = can().max_seconds, short = max < 20;
  const p = openPop(el, `<h4>Length</h4><div class="grid2">${[1, 2, 3, 4, 5, 6, 8, 10, 15, 20].filter(n => n <= max && (short || n > 1)).map(n =>
      `<button class="opt ${S.video.seconds === String(n) ? 'active' : ''}" onclick="${set('video', 'seconds', n)}">${n} s</button>`).join('')}</div>` +
    (short ? `<div class="note">${esc(picked('video').name)} makes clips of up to ${max} seconds.</div>`
           : `<div class="row"><input class="field num" id="durIn" type="number" min="1" max="${max}" step="1" placeholder="Other, 1 to ${max}" style="width:140px"></div>`) +
    optList([{ label: short ? `The longest it makes, ${max} s` : 'Let the model choose', on: set('video', 'seconds', 'auto'), active: S.video.seconds === 'auto' }]));
  if (!p) return;
  const inp = p.querySelector('#durIn');
  if (inp) inp.addEventListener('keydown', e => { if (e.key === 'Enter') { const n = Math.round(Number(inp.value)); if (n >= 1 && n <= max) setSetting('video', 'seconds', String(n)); } });
}
function cameraPop(el) {
  const cur = S.preset.camera;
  openPop(el, '<h4>Camera move</h4><div class="cams">' + CAMS.map(([k, l, a]) =>
    `<button class="cam ${k === cur ? 'active' : ''}" data-k="${k}" style="--anim:${a || 'none'}" onclick="app.setPreset('camera','${k}')">
      <div class="viz">${k === 'auto' ? `<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--text-3)">${ic('spark')}</div>` :
        `<div class="scene"><i></i><i></i><b></b></div><div class="frame"></div>`}</div>${l}</button>`).join('') +
    '</div><div class="note">Adds the move to your prompt. Auto leaves the camera to your words.</div>');
}
const twoLine = (name, desc) => `<span class="two"><span>${esc(name)}</span><span class="desc">${esc(desc)}</span></span>`;
function stylePop(el) {
  const p = S.preset, on = (k, v) => `app.setPreset('${k}','${v}',true)`;
  const col = (key, title, vals, sw) => `<div><h4>${title}</h4>` + optList([{ label: 'Auto', on: on(key, 'auto'), active: p[key] === 'auto' },
    ...vals.map(v => ({ html: (sw ? `<span class="swatch" style="background:${COLOR_SW[v] || '#555'}"></span>` : '') + (DESC[key] && DESC[key][v] ? twoLine(lab(key, v), DESC[key][v]) : esc(lab(key, v))), on: on(key, v), active: p[key] === v }))]) + '</div>';
  // an image model that draws only some Looks is offered only those, and says why
  const mine = mode === 'image' ? can().looks : null, looks = mine ? store.opt.styles.filter(v => mine.includes(v)) : store.opt.styles;
  const why = mine ? `<div class="note">${esc(picked('image').name)} draws ${esc(can().draws || 'its own look')} only. FLUX Klein draws every Look.</div>` : '';
  openPop(el, `<div class="styles">${col('style', 'Look', looks)}${col('genre', 'Mood', store.opt.genres)}${col('color', 'Colors', store.opt.colors, true)}</div>${why}`);
}
function tempoPop(el) {
  openPop(el, '<h4>Pacing and speed</h4>' + optList([{ label: 'Auto', on: "app.setPreset('tempo','auto')", active: S.preset.tempo === 'auto' },
    ...store.opt.tempos.map(v => ({ html: twoLine(lab('tempo', v), TEMPO_DESC[v] || ''), on: `app.setPreset('tempo','${v}')`, active: S.preset.tempo === v }))]));
}
function languagePop(el) {
  openPop(el, '<h4>Spoken dialogue</h4>' + optList([{ label: 'Auto', sub: 'match the prompt', on: "app.setPreset('language','auto')", active: S.preset.language === 'auto' },
    ...store.opt.languages.map(v => ({ label: v, on: `app.setPreset('language','${v}')`, active: S.preset.language === v }))]));
}
function setPreset(k, v, keepOpen = false) {
  S.preset[k] = v; drawBar();
  closePop();
  if (keepOpen) { const a = [...$('dbar').querySelectorAll('.chip')].find(c => c.getAttribute('onclick') === 'app.stylePop(this)'); if (a) stylePop(a); }
  refreshDirectorEstimate();
}
function advPop(el) {
  const p = openPop(el, `<h4>Seed</h4><div class="row"><input class="field num" id="seedIn" type="number" min="-1" value="${S.seed}" style="width:150px">
      <button class="btn icon" title="Random every time" onclick="app.randomSeed()">${ic('dice')}</button></div>
    <div class="note">-1 picks a new seed each time. Reuse a seed with the same prompt to repeat a result.</div>` +
    (kind() !== 'video' ? '' : can().fps.length > 1 ? '<h4>Frame rate</h4>' + optList(can().fps.map(f => ({ label: f + ' fps', sub: f === 24 ? 'film' : f === 30 ? 'smooth' : 'PAL',
      on: `app.setSetting('video','fps',${f})`, active: S.video.fps === f })))
      : `<h4>Frame rate</h4><div class="note">${esc(picked('video').name)} always makes ${can().fps[0]} frames a second.</div>`) +
    '<h4>Recipes</h4>' + optList([{ label: 'Paste a recipe', icon: 'copy', sub: 'or paste it into the prompt', on: 'app.pasteRecipeDialog()' }]));
  if (!p) return;
  p.querySelector('#seedIn').addEventListener('input', e => { const n = parseInt(e.target.value, 10); S.seed = isNaN(n) ? -1 : n; drawBar(); });
}

// ---------- attachments: upload, drop, paste
let pendingPick = null;
function pickFile(which) { closePop(); pendingPick = which; $('picker').multiple = which === 'ref' || which === 'libupload'; $('picker').click(); }
$('picker').onchange = async e => { const files = [...e.target.files]; e.target.value = ''; for (const f of files) await uploadFile(f, pendingPick); };
async function uploadFile(f, which) {
  if (!/^image\/(png|jpeg|webp)$/.test(f.type)) { toast('Use a PNG, JPG or WebP image.', 'bad'); return; }
  const fd = new FormData(); fd.append('file', f);
  try { const r = await api('/api/upload', { method: 'POST', body: fd }); attach(which, r.path, URL.createObjectURL(f)); } catch (err) { fail(err); }
}
// which: ref | start | end | look (the composer), libupload | newelement (the Library)
function attach(which, path, url) {
  if (which === 'libupload') { app.onLibraryUpload(); return; }
  if (which === 'newelement') { app.onElementImage({ path, url }); return; }
  if (which === 'ref') {
    if (refs.some(r => r.path === path)) return;
    if (!can('image').refs) { toast(`${picked('image').name} draws from text only. Choose FLUX Klein to use reference images.`, 'bad'); return; }
    if (refs.length >= can('image').refs) { toast(`Use at most ${can('image').refs} reference images.`, 'bad'); return; }
    refs.push({ path, url });
    if (mode !== 'image') setMode('image');
  } else {
    if (mode === 'video' && !can('video')[which]) { toast(`${picked('video').name} does not take ${which === 'look' ? 'a look reference' : `${which === 'end' ? 'an' : 'a'} ${which} frame`}.`, 'bad'); return; }
    slots[which] = { path, url };
    if (mode !== 'video') setMode('video');
  }
  drawSlots(); autoGrow();
}
function detach(which, i) { if (which === 'ref') refs.splice(i, 1); else slots[which] = null; drawSlots(); autoGrow(); }
function addPop(el, which) {
  const what = which === 'ref' ? 'reference images' : which === 'look' ? 'a look reference' : `the ${which} frame`;
  openPop(el, `<h4>Add ${what}</h4>` + optList([
    { label: 'Upload from this Mac', icon: 'upload', on: `app.pickFile('${which}')` },
    { label: 'From your Generations', icon: 'image', on: `app.openLib('generations','${which}')` },
    { label: 'From uploads', icon: 'folder', on: `app.openLib('uploads','${which}')` },
    { note: 'You can also drop images on this box or paste them.' }]), true);
}
// A dropped picture goes to the first free slot the model takes.
const dropTarget = () => mode === 'image' ? 'ref' : mode === 'video' ? (['start', 'end', 'look'].filter(k => can()[k]).find(k => !slots[k]) || 'start') : null;
let dragDepth = 0;
addEventListener('dragenter', e => { if ([...e.dataTransfer.types].includes('Files')) { dragDepth++; $('dock').classList.add('drop'); } });
addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; $('dock').classList.remove('drop'); } });
addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
addEventListener('drop', async e => {
  if (!e.dataTransfer.files.length) return;
  e.preventDefault(); dragDepth = 0; $('dock').classList.remove('drop');
  if (director()) { toast('Director takes people and places as @elements. Save the image as an element first.'); return; }
  for (const f of e.dataTransfer.files) await uploadFile(f, dropTarget());
});
addEventListener('paste', async e => {
  const text = e.clipboardData?.getData('text/plain');
  if (app.isRecipe(text) && !e.target.closest?.('.dialog')) { e.preventDefault(); app.pasteRecipe(text); return; }
  const files = [...(e.clipboardData?.files || [])].filter(f => f.type.startsWith('image/'));
  if (!files.length || director()) return;
  e.preventDefault();
  for (const f of files) await uploadFile(f, dropTarget());
});

// ---------- @ mentions in any prompt field
let mentionTa = $('prompt');
document.querySelectorAll('textarea.mentionable').forEach(ta => {
  ta.addEventListener('input', () => { mentionTa = ta; mentionSuggest(); });
  ta.addEventListener('focus', () => { mentionTa = ta; });
  ta.addEventListener('keydown', e => {
    const p = pop();
    if (p && p.dataset.mention) {
      const opts = [...p.querySelectorAll('.opt')]; let i = opts.findIndex(o => o.classList.contains('hl'));
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (i >= 0) opts[i].classList.remove('hl'); i = (i + (e.key === 'ArrowDown' ? 1 : opts.length - 1)) % opts.length; opts[i].classList.add('hl'); return; }
      if ((e.key === 'Enter' || e.key === 'Tab') && i >= 0) { e.preventDefault(); opts[i].click(); return; }
      if (e.key === 'Escape') { e.stopPropagation(); closePop(); return; }
    }
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); submitJob(); }
  });
});
function mentionSuggest() {
  const ta = mentionTa, m = ta.value.slice(0, ta.selectionStart).match(/@([A-Za-z0-9_]*)$/);
  if (!m) { if (pop() && pop().dataset.mention) closePop(); return; }
  const q = m[1].toLowerCase(), hits = store.elements.filter(e => e.name.toLowerCase().startsWith(q));
  const items = hits.map(e => `<button class="opt" onclick="app.insertMention('${e.name}')"><img src="${e.url}" alt="">@${esc(e.name)}<small>${e.kind}</small></button>`).join('');
  closePop();
  const p = openPop(ta, (items || `<div class="note">No element named @${esc(m[1])}.</div>`) +
    `<button class="opt" onclick="app.openLib('elements');app.startNewElement()">${ic('plus')}New element</button>`, true);
  if (!p) return;
  p.dataset.mention = '1';
  const first = p.querySelector('.opt'); if (first && hits.length) first.classList.add('hl');
}
function insertMention(name) {
  const ta = mentionTa, pos = ta.selectionStart;
  const before = ta.value.slice(0, pos).replace(/@([A-Za-z0-9_]*)$/, '@' + name + ' ');
  ta.value = before + ta.value.slice(pos); ta.focus(); ta.selectionStart = ta.selectionEnd = before.length; closePop(); autoGrow();
}
function insertAtEnd(s) {
  const ta = director() ? (mentionTa.closest('#dfields') ? mentionTa : $('dWho')) : $('prompt');
  ta.value = (ta.value && !ta.value.endsWith(' ') ? ta.value + ' ' : ta.value) + s; ta.focus(); autoGrow();
}
export const focusPrompt = () => (director() ? $('dWho') : $('prompt')).focus();

// ---------- create
async function submitFilm() {
  const prompt = $('prompt').value.trim();
  if (!prompt) { $('prompt').focus(); toast('Describe the film first.'); return; }
  const s = S.video;
  $('go').disabled = true;
  try {
    const f = await post('/api/films', { prompt, seconds: S.film.seconds, size: S.film.aspect, res: s.res, fps: s.fps, quality: s.quality, video_model: s.model, image_model: filmImageModel().id, redraw: filmRedraw(), auto: S.film.auto, sound: S.film.sound, script: !!S.film.script });
    toast('Writing the film. Its storyboard appears under Films as it is drawn.', 'ok'); $('prompt').value = ''; autoGrow(); refresh(); app.openFilms(f.id);
  } catch (e) { fail(e); }
  finally { const g = $('go'); if (g) g.disabled = false; }
}
async function submitJob() {
  if (film()) return submitFilm();
  if (director()) return submitPlan();
  const prompt = $('prompt').value.trim();
  if (!prompt) { $('prompt').focus(); toast('Write a prompt first.'); return; }
  const s = S[kind()], p = S.preset;
  if (kind() === 'video' && can().start === 'required' && !slots.start) { toast(`${picked('video').name} animates a picture: add a start frame first.`, 'bad'); return; }
  const body = kind() === 'image'
    ? { prompt, size: s.aspect, quality: s.quality, model: s.model, count: s.count, seed: S.seed, refs: refs.map(r => r.path), style: p.style, genre: p.genre, color: p.color }
    : { prompt, size: s.aspect, res: s.res, quality: s.quality, model: s.model, seconds: s.seconds, fps: s.fps, count: s.count, seed: S.seed, ...p,
        image: slots.start && slots.start.path, end_image: slots.end && slots.end.path, look_image: slots.look && slots.look.path, sound: videoSound() };
  $('go').disabled = true;
  try {
    await post('/api/' + kind(), body);
    toast(`Queued ${s.count > 1 ? s.count + ' ' + kind() + 's' : 'the ' + kind()}`, 'ok');
    scrollTo({ top: 0, behavior: 'smooth' }); refresh();
  } catch (e) { fail(e); } finally { const g = $('go'); if (g) g.disabled = false; }
}
async function submitPlan() {
  const who = $('dWho').value.trim(), where = $('dWhere').value.trim(), what = $('dWhat').value.trim();
  const miss = [[who, 'dWho'], [where, 'dWhere'], [what, 'dWhat']].find(([v]) => !v);
  if (miss) { $(miss[1]).focus(); toast('Fill in who, where and what happens.'); return; }
  const s = S.video;
  try {
    await post('/api/director/plan', { who, where, what, size: s.aspect, res: s.res, quality: s.quality, seconds: s.seconds, fps: s.fps, seed: S.seed, ...S.preset });
    toast('Planning the shot. The plan appears in your Library for review.', 'ok'); scrollTo({ top: 0, behavior: 'smooth' }); refresh();
  } catch (e) { fail(e); }
}
let dirEst = 0, dirKey = '';
async function refreshDirectorEstimate() {
  if (!director()) return;
  const s = S.video, body = { who: 'x', where: 'x', what: 'x', size: s.aspect, res: s.res, quality: s.quality, seconds: s.seconds, fps: s.fps, ...S.preset }, key = JSON.stringify(body);
  if (key === dirKey) return; dirKey = key;
  try { dirEst = (await post('/api/director/estimate', body)).total; } catch { dirEst = 0; }
  if (director()) drawBar();
}

// ---------- Improve (Enhance): the local planner model rewrites the prompt through the queue
async function enhance() {
  if (enhanceJob) return;
  const prompt = $('prompt').value.trim();
  if (!prompt) { $('prompt').focus(); toast('Write a short idea first, then enhance it.'); return; }
  try {
    const j = await post('/api/enhance', film() ? { prompt, kind: 'film', model: S.video.model, seconds: S.film.seconds || null }
      : { prompt, kind: kind(), model: director() ? '' : S[kind()].model });
    enhanceJob = j.id; enhanceUndo = prompt; drawBar();
    const ahead = running();
    toast(ahead ? `Enhancing after the current job (${approx(remaining(ahead))}).` : 'Enhancing your prompt.');
  } catch (e) { fail(e); }
}
export function checkEnhance() {
  if (!enhanceJob) return;
  const j = store.byId[enhanceJob]; if (!j) return;
  if (j.status === 'done') {
    const text = (j.result && j.result.text || '').trim();
    if (text) {
      const before = enhanceUndo; setPrompt(text);
      toast('Prompt enhanced.', 'ok', { label: 'Undo', run: () => setPrompt(before) });
    }
    del(`/api/jobs/${j.id}`).catch(() => {});
  } else if (j.status === 'failed' || j.status === 'cancelled') toast(j.status === 'failed' ? 'Enhance failed: ' + (j.error || '').split('\n')[0] : 'Enhance cancelled.', 'bad');
  else return;
  enhanceJob = null; drawBar();
}

// ---------- loading the composer from elsewhere
function usePrompt(t) { setMode('image'); setPrompt(t); $('prompt').focus(); }
// Reuse a Generation's prompt, settings and seed.
function loadFromJob(job) {
  const p = job.params;
  S.seed = job.seed;
  for (const k of PRESET_KEYS) S.preset[k] = p[k] || 'auto';
  if (job.type === 'plan' || job.type === 'director') {
    $('dWho').value = p.who; $('dWhere').value = p.where; $('dWhat').value = p.what;
    Object.assign(S.video, { aspect: p.size, res: p.res, quality: p.quality, seconds: p.seconds, fps: p.fps || 24 });
    setMode('director'); toast('Loaded for a new take of this Director shot. For new work, choose Film.'); return;
  }
  $('prompt').value = p.edit_of ? p.instruction : p.prompt;
  if (job.type === 'image') {
    const a = aspectName(p.size);
    S.image.aspect = a === 'ref' || store.opt.aspects.includes(a) ? a : '1:1'; S.image.quality = p.quality || 'fast'; S.image.model = p.model || dflt('image');
    refs = (p.refs || []).filter(() => !p.edit_of).map(x => ({ path: x, url: fileUrl(x) }));
  } else {
    Object.assign(S.video, { aspect: aspectName(p.size), res: p.res || '720p', quality: p.quality, model: p.model || dflt('video'), seconds: p.seconds, fps: p.fps || 24 });
    for (const [slot, key] of [['start', 'image'], ['end', 'end_image'], ['look', 'look_image']]) slots[slot] = p[key] ? { path: p[key], url: fileUrl(p[key]) } : null;
  }
  setMode(job.type);
  toast('Prompt, settings and seed loaded into the composer.');
}
// An image becomes the start frame of a new video.
function loadAsStartFrame(job, path) {
  slots.start = { path, url: job.result.url };
  if (!$('prompt').value.trim()) $('prompt').value = job.params.instruction || job.params.prompt;
  const a = aspectName(job.params.size);
  S.video.aspect = store.opt.aspects.includes(a) ? a : '16:9';
  setMode('video'); toast('Set as the start frame. Describe the motion and generate.');
}
function loadTemplate(x) {
  setMode('image');
  $('prompt').value = x.p; S.image.aspect = x.a;
  if (x.photo) { refs = []; toast('This template uses your photo as reference 0. Pick one.'); pickFile('ref'); }
  drawComposer(); $('prompt').focus();
}
// A parsed Recipe request fills the composer for its kind.
function loadRecipe(kindName, q) {
  for (const k of PRESET_KEYS) if (q[k] !== undefined) S.preset[k] = q[k] || 'auto';
  if (q.seed !== undefined) S.seed = q.seed;
  if (kindName === 'image') {
    Object.assign(S.image, { aspect: q.size || '1:1', quality: q.quality || 'fast', model: q.model || dflt('image'), count: 1 }); refs = [];
    $('prompt').value = q.prompt; setMode('image');
  } else if (kindName === 'video') {
    Object.assign(S.video, { aspect: q.size, res: q.res, quality: q.quality, model: q.model || dflt('video'), seconds: String(q.seconds), fps: q.fps, count: 1 });
    slots.start = slots.end = slots.look = null; $('prompt').value = q.prompt; setMode('video');
  } else {
    Object.assign(S.video, { aspect: q.size, res: q.res, quality: q.quality, seconds: String(q.seconds), fps: q.fps });
    $('dWho').value = q.who; $('dWhere').value = q.where; $('dWhat').value = q.what; setMode('director');
  }
}

provide('composer', {
  setMode, surprise, moreSparks, addSpark, detach, addPop, pickFile, insertMention, setCount, setSetting, setPreset, randomSeed,
  aspectPop, qualityPop, modelPop, tipsPop, useTipExample, durationPop, filmLengthPop, setFilmLength, filmShapePop, setFilmShape, filmImageModelPop, setFilmImageModel, setFilmRedraw, toggleFilmScript, toggleFilmSound, toggleVideoSound, toggleFilmAuto, cameraPop, stylePop, tempoPop, languagePop, advPop, enhance, submitJob, usePrompt,
  attach, insertAtEnd, loadFromJob, loadAsStartFrame, loadTemplate, loadRecipe,
});
