// The Library sheet: Elements (@Name), Uploads, Generations, Liked and Templates.
import { app, provide } from './app.js';
import { api, post, patch, del } from './api.js';
import { store, loadElements } from './store.js';
import { cap } from './catalog.js';
import { $, esc, ic, toast, fail, ask, openPop, closePop, optList } from './ui.js';

let libTab = 'elements', libCat = 'all', libNew = null, libQuery = '', libFor = null;
export const libraryOpen = () => !!$('libWrap');

// forSlot: when set (ref, start, end, look), choosing an image attaches it there directly.
async function openLib(t, forSlot = null) {
  closePop(); libTab = t; libNew = null; libQuery = ''; libFor = forSlot;
  closeLib();
  const w = document.createElement('div'); w.className = 'sheet-wrap'; w.id = 'libWrap';
  w.onclick = e => { if (e.target === w) closeLib(); };
  w.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-label="Library"><div class="sheet-top">
    <nav class="views" id="ltabs">${[['elements', 'Elements'], ['uploads', 'Uploads'], ['generations', 'Generations'], ['liked', 'Liked'], ['templates', 'Templates']]
      .map(([k, l]) => `<button data-t="${k}">${l}</button>`).join('')}</nav>
    <label class="search"><svg class="i"><use href="#i-search"/></svg><span class="sr">Search</span><input class="field" id="libSearch" type="search" placeholder="Search"></label>
    <button class="btn icon ghost" onclick="app.closeLib()" aria-label="Close">${ic('x')}</button></div><div class="sheet-body" id="libBody"></div></div>`;
  document.body.appendChild(w);
  w.querySelectorAll('#ltabs button').forEach(b => b.onclick = () => { libTab = b.dataset.t; libNew = null; drawLib(); });
  $('libSearch').oninput = e => { libQuery = e.target.value.toLowerCase(); drawLib(); };
  await drawLib();
}
export function closeLib() { $('libWrap')?.remove(); }

async function drawLib() {
  const body = $('libBody'); if (!body) return;
  document.querySelectorAll('#ltabs button').forEach(b => b.classList.toggle('active', b.dataset.t === libTab));
  body.classList.toggle('nocats', libTab !== 'elements');
  if (libTab === 'templates') { body.innerHTML = templatesView(); return; }
  if (libTab === 'elements') { body.innerHTML = await elementsView(); return; }
  const items = await imageItems();
  body.innerHTML = `<div class="lib">${libTab === 'uploads' ? `<button class="ltile new" onclick="app.pickFile('libupload')"><span class="circ">${ic('upload')}</span>Upload images</button>` : ''}` +
    (items.length ? '' : `<div class="libhint">${libTab === 'liked' ? 'Like an image to keep it here.' : libTab === 'generations' ? 'No images yet.' : ''}</div>`) +
    items.map((it, i) => `<button class="ltile" data-i="${i}"><img src="${it.url}" alt="" loading="lazy"><div>${esc(it.title)}</div></button>`).join('') + '</div>';
  body.querySelectorAll('.ltile[data-i]').forEach(t => t.onclick = () => {
    const it = items[t.dataset.i];
    if (libFor) { app.attach(libFor, it.path, it.url); closeLib(); return; }
    usePop(t, it);
  });
}
async function imageItems() {
  let items;
  if (libTab === 'uploads') items = (await api('/api/uploads')).filter(u => !u.path.includes('/element_')).map(u => ({ path: u.path, url: u.url, title: 'Upload', upload: true }));
  else {
    const imgs = store.jobs.filter(j => j.type === 'image' && j.status === 'done' && (libTab === 'generations' || j.liked));
    items = await Promise.all(imgs.map(async j => ({ path: (await api('/api/image-path/' + j.id)).path, url: j.result.url, title: j.params.instruction || j.params.prompt })));
  }
  return libQuery ? items.filter(it => it.title.toLowerCase().includes(libQuery) || it.path.toLowerCase().includes(libQuery)) : items;
}

// ---------- using an image from the Library (or from a Generation)
let using = null;
function usePop(el, it) {
  using = it;
  const as = slot => `app.useImageAs('${slot}')`;
  openPop(el, optList([{ h: 'Use this image' },
    { label: 'As image reference', icon: 'image', on: as('ref') },
    { label: 'As video start frame', icon: 'start', on: as('start') },
    { label: 'As video end frame', icon: 'end', on: as('end') },
    { label: 'As video look reference', icon: 'eye', on: as('look') },
    { label: 'Save as element', icon: 'at', on: 'app.saveUsedAsElement()' },
    ...(it.upload ? [{ label: 'Delete upload', icon: 'trash', on: 'app.delUpload()' }] : [])]));
}
async function delUpload() {
  const it = using; closePop();
  if (!await ask('Delete this upload?', 'The file moves to the Trash, so you can still restore it from there. Images already made from it stay; making one of them again will ask for the picture.', 'Move to Trash', true)) return;
  try { await del('/api/uploads?path=' + encodeURIComponent(it.path)); toast('Moved to the Trash.'); drawLib(); } catch (e) { fail(e); }
}
function useImageAs(slot) { app.attach(slot, using.path, using.url); closePop(); closeLib(); app.closeViewer(); }
function saveUsedAsElement() { const it = using; closePop(); app.closeViewer(); openLib('elements').then(() => startNewElement(it)); }
const onLibraryUpload = () => drawLib();

// ---------- Elements
const CATS = [['all', 'All', 'at'], ['character', 'Characters', 'user'], ['location', 'Locations', 'pin'], ['prop', 'Props', 'cube']];
async function elementsView() {
  const elements = await loadElements();
  const shown = elements.filter(e => (libCat === 'all' || e.kind === libCat) && (!libQuery || e.name.toLowerCase().includes(libQuery)));
  return `<div class="cats">${CATS.map(([k, l, i]) => `<button class="${k === libCat ? 'active' : ''}" onclick="app.setLibCat('${k}')">${ic(i)}${l}</button>`).join('')}</div>` +
    (libNew ? newElementForm() :
    `<div class="lib"><button class="ltile new" onclick="app.startNewElement()"><span class="circ">${ic('plus')}</span>New element</button>` +
    shown.map(e => `<button class="ltile" onclick="app.elementPop(this,'${e.id}')"><img src="${e.url}" alt=""><div>@${esc(e.name)}<small>${cap(e.kind)}</small></div></button>`).join('') +
    (elements.length ? '' : `<div class="libhint">Save a character, location or prop once, then type @Name in any prompt. Director uses them to keep people and places consistent.</div>`) + '</div>');
}
function setLibCat(k) { libCat = k; libNew = null; drawLib(); }
function elementPop(el, id) {
  const e = store.elements.find(x => x.id === id);
  openPop(el, optList([{ h: '@' + e.name },
    { label: 'Insert @' + e.name + ' in the prompt', icon: 'at', on: `app.insertElement('${e.name}')` },
    { label: 'Edit: name, type or image', icon: 'wand', on: `app.startEditElement('${id}')` },
    { label: 'Delete element', icon: 'trash', on: `app.delElement('${id}')` }]));
}
function insertElement(name) { app.insertAtEnd('@' + name + ' '); closePop(); closeLib(); }
async function delElement(id) {
  const e = store.elements.find(x => x.id === id); closePop();
  if (!await ask(`Delete @${e.name}?`, `Prompts that use @${e.name} will no longer find it. Images already made are not affected.`, 'Delete', true)) return;
  try { await del('/api/elements/' + id); drawLib(); } catch (err) { fail(err); }
}
function startNewElement(img) {
  libTab = 'elements';
  libNew = { kind: libCat === 'all' ? 'character' : libCat, image: img ? { path: img.path, url: img.url } : null, name: '' };
  drawLib();
}
// The same form edits an Element: libNew.id says which, libNew.was what it was called.
function startEditElement(id) {
  const e = store.elements.find(x => x.id === id); closePop();
  libTab = 'elements';
  libNew = { id, was: e.name, kind: e.kind, name: e.name, image: { path: e.image, url: e.url } };
  drawLib();
}
function onElementImage(image) { libNew.image = image; drawLib(); }
function setNewElement(key, value) { libNew[key] = value; }
function cancelNewElement() { libNew = null; drawLib(); }
function newElementForm() {
  return `<div class="newform"><h3>${libNew.id ? 'Edit @' + esc(libNew.was) : 'New element'}</h3>
    <span class="muted">${libNew.id ? 'Change the name, the type or the picture. Images already made keep the look they have.' : 'Save a character, location or prop once, then type @Name in any prompt to bring it in.'}</span>
    ${libNew.image ? `<img src="${libNew.image.url}" alt="">` : ''}
    <div><button class="btn" onclick="app.pickFile('newelement')">${ic('upload', 'sm')}${libNew.image ? 'Change image' : 'Choose image'}</button></div>
    <label for="neName">Name: letters, numbers and _</label>
    <input class="field" id="neName" type="text" value="${esc(libNew.name)}" placeholder="Mika" oninput="app.setNewElement('name',this.value)">
    <label for="neKind">Type</label>
    <select class="field" id="neKind" onchange="app.setNewElement('kind',this.value)">${['character', 'location', 'prop'].map(k => `<option value="${k}" ${k === libNew.kind ? 'selected' : ''}>${cap(k)}</option>`).join('')}</select>
    <div style="display:flex;gap:8px;margin-top:6px"><button class="btn primary" onclick="app.saveElement()">${libNew.id ? 'Save changes' : 'Save element'}</button><button class="btn" onclick="app.cancelNewElement()">Cancel</button></div></div>`;
}
async function saveElement() {
  if (!libNew.image) { toast('Choose an image first.', 'bad'); return; }
  if (libNew.id) {
    const name = libNew.name.trim().replace(/^@/, ''), renamed = name.toLowerCase() !== libNew.was.toLowerCase();
    if (renamed && !await ask(`Rename @${libNew.was} to @${name}?`, `Prompts written with @${libNew.was} will no longer find it; write @${name} from now on. Images already made are not affected.`, 'Rename')) return;
    try { await patch('/api/elements/' + libNew.id, { name, kind: libNew.kind, image: libNew.image.path }); toast(`Saved @${name}.`, 'ok'); libNew = null; drawLib(); }
    catch (e) { fail(e); }
    return;
  }
  try { await post('/api/elements', { name: libNew.name, kind: libNew.kind, image: libNew.image.path }); toast(`Saved @${libNew.name}.`, 'ok'); libNew = null; drawLib(); }
  catch (e) { fail(e); }
}

// ---------- Templates: ready-made starting prompts
const TEMPLATES = [
  { t: 'Anime reaction', photo: true, a: '3:4', p: 'Redraw the person in <ref_image_0> as a modern TV anime character with an over-the-top joyful reaction: heart-shaped eyes, sparkles, blushing cheeks, hands pressed to the face, little floating hearts. Keep their hairstyle, hair colour, outfit and features recognizable. Clean cel shading, soft cream background.' },
  { t: 'Aerial view', photo: true, a: '3:4', p: 'Show the subject of <ref_image_0> from directly overhead: a top-down drone photo, the subject small in the centre of the frame on a natural ground texture such as grass or sand, soft daylight, crisp detail.' },
  { t: "Collector's tin", photo: true, a: '3:4', p: 'Turn <ref_image_0> into a collectible keepsake set inside an open vintage metal tin: a small chibi figurine of the subject, tiny printed photos, stamps, trinkets and art supplies arranged neatly in both halves of the tin. Top-down product photo, soft natural light.' },
  { t: 'Sticker sheet', photo: true, a: '1:1', p: 'Make a sheet of six die-cut vinyl stickers of the subject in <ref_image_0> in a cute cartoon style, each with a different expression or pose, thick white borders, soft drop shadows, on a plain light background.' },
  { t: 'Studio portrait', photo: true, a: '3:4', p: 'A professional studio headshot of the person in <ref_image_0>: same face and hair, smart casual outfit, soft key light with gentle rim light, neutral grey seamless background, 85 mm lens, shallow depth of field.' },
  { t: 'Coloring page', photo: true, a: '3:4', p: 'Convert <ref_image_0> into a clean black and white coloring book page: bold even outlines, no shading, no grey, pure white background, simple shapes suitable for coloring.' },
  { t: 'Product shot', photo: true, a: '1:1', p: 'Place the product from <ref_image_0> on a minimal stone pedestal in a clean studio scene, soft gradient background, gentle reflections, premium commercial product photography.' },
  { t: 'Poster', photo: false, a: '3:4', p: 'A bold typographic art poster with the title "BLOOM" in large condensed red serif letters across the top, a single red poppy illustrated below on a warm cream paper background, subtle print texture, mid-century style.' },
  { t: 'Interior design', photo: false, a: '1:1', p: 'An isometric 3D cutaway of a cozy modern living room: cream sofa, wooden coffee table, large window with sunlight, potted plants, framed art, soft pastel walls, clean miniature diorama style.' },
  { t: 'Logo', photo: false, a: '1:1', p: 'A flat vector emblem logo: a stylized fish inside a navy circular badge with a thin inner ring, minimal and symmetric, white background, no text.' },
  { t: 'Pet portrait', photo: true, a: '3:4', p: 'A regal Renaissance oil painting portrait of the pet in <ref_image_0>, wearing a velvet cape and a small crown, dark moody background, dramatic window light, visible brushstrokes.' },
  { t: 'Line doodle', photo: false, a: '1:1', p: 'A playful hand-drawn doodle of a smiling bee flying past a daisy, thick black marker lines with flat yellow and orange fills, white background, simple and charming.' },
];
function templatesView() {
  const list = TEMPLATES.filter(x => !libQuery || (x.t + ' ' + x.p).toLowerCase().includes(libQuery));
  return `<div class="lib">` + list.map(x => `<button class="ltile tpl" onclick="app.useTemplate(${TEMPLATES.indexOf(x)})"><b>${esc(x.t)}</b>
    <span>${x.photo ? 'Uses your photo' : 'Text only'} · ${x.a}</span></button>`).join('') + '</div>';
}
function useTemplate(i) { closeLib(); app.loadTemplate(TEMPLATES[i]); }

provide('library', {
  openLib, closeLib, usePop, useImageAs, saveUsedAsElement, onLibraryUpload, onElementImage, setLibCat, elementPop, insertElement,
  delElement, delUpload, startNewElement, startEditElement, setNewElement, cancelNewElement, saveElement, useTemplate,
});
