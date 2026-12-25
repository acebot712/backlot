// Adjust: the one panel for changing something that is already made. A picture, a video, a Film's character, place or
// Shot frame all open the same panel, with the same three questions in the same order: what to change (words), in
// which style, and how much. Finer controls sit under More. Each caller describes its subject with a spec; the panel
// draws it and hands the answers back. A control the subject cannot use is shown with the reason, never hidden.
import { app, provide } from './app.js';
import { api, post } from './api.js';
import { store } from './store.js';
import { esc, ic, toast, fail, openPop, closePop, pop } from './ui.js';
import { refresh } from './poll.js';

export const AMOUNTS = [[0.35, 'Light', 'Keeps faces and layout closely'], [0.5, 'Medium', 'A balance of the two'], [0.65, 'Strong', 'Most of it is redrawn']];
const nearest = v => AMOUNTS.reduce((a, b) => Math.abs(b[0] - v) < Math.abs(a[0] - v) ? b : a)[0];
// A style is named by what its pictures look like; the Model's own name is the small print.
export const styleOf = m => ({ anime: 'Anime', photos: 'Photoreal' })[(m.can || {}).draws] || 'Standard';
const imageModels = () => (store.opt.image_models || []).filter(m => m.installed);
const videoModels = () => (store.opt.video_models || []).filter(m => m.installed);

// spec: { title, words: { label, value, placeholder, required }, styles: [{ id, label, sub }], style, fixed (a sentence
//   shown where the style choice would be), amount (a number, or null for none), amountFor(style) -> bool,
//   more: [{ id, label, sub, value, off (a reason it cannot be used) } | { info }], selects: [{ id, label, options:
//   [[value, text]], value }], go, after(values) -> sentence under the button, run(values) -> Promise }
let A = null;
function panel() {
  const s = A.spec, v = A.v, parts = [`<h4>${esc(s.title)}</h4>`];
  if (s.words) parts.push(`<label class="adj-l">${esc(s.words.label)}<textarea class="field" id="adjWords" rows="${s.words.rows || 3}" maxlength="600" placeholder="${esc(s.words.placeholder || '')}">${esc(v.words)}</textarea></label>`);
  if (s.styles) parts.push(`<div class="adj-l">Style</div><div class="adj-opts">${s.styles.map(o =>
    `<button class="opt ${o.id === v.style ? 'active' : ''}" data-style="${esc(o.id)}"><span>${esc(o.label)}<small>${esc(o.sub || '')}</small></span>${o.id === v.style ? ic('check', 'sm') : ''}</button>`).join('')}</div>`);
  else if (s.fixed) parts.push(`<p class="note">${esc(s.fixed)}</p>`);
  const amount = v.amount !== null && v.amount !== undefined && (!s.amountFor || s.amountFor(v.style));
  if (amount) parts.push(`<div class="adj-l">How much to redraw</div><div class="adj-seg" role="group" aria-label="How much to redraw">${AMOUNTS.map(([n, label, sub]) =>
    `<button class="${n === v.amount ? 'on' : ''}" data-amount="${n}" title="${esc(sub)}" aria-pressed="${n === v.amount}">${label}</button>`).join('')}</div>
    <p class="note">${esc(AMOUNTS.find(a => a[0] === v.amount)[2])}. More redraw: more of what this style draws, less likeness.</p>`);
  (s.selects || []).forEach(sel => parts.push(`<label class="adj-l">${esc(sel.label)}<select class="field" data-select="${sel.id}">${sel.options.map(([val, text]) =>
    `<option value="${esc(val)}" ${String(val) === String(v[sel.id]) ? 'selected' : ''}>${esc(text)}</option>`).join('')}</select></label>`));
  const more = (s.more || []).filter(m => !m.when || m.when(v));
  if (more.length) parts.push(`<button class="adj-more" aria-expanded="${v.open}" data-more>${ic(v.open ? 'minus' : 'plus', 'sm')}More</button>` + (v.open ? `<div class="adj-fine">${more.map(m =>
    m.info ? `<p class="note">${esc(m.info)}</p>`
    : `<label class="chk ${m.off ? 'off' : ''}"><input type="checkbox" data-check="${m.id}" ${v[m.id] && !m.off ? 'checked' : ''} ${m.off ? 'disabled' : ''}><span>${esc(m.label)}<small>${esc(m.off || m.sub || '')}</small></span></label>`).join('')}</div>` : ''));
  parts.push(`<div class="adj-go"><button class="btn primary" data-go>${esc(s.go || 'Make it')}</button>${s.after ? `<small>${esc(s.after(v))}</small>` : ''}</div>`);
  return parts.join('');
}
function redraw() {
  const p = pop(); if (!p || !A) return;
  const at = document.activeElement && document.activeElement.id === 'adjWords' ? document.activeElement.selectionStart : null;
  p.innerHTML = panel();
  if (at !== null) { const w = p.querySelector('#adjWords'); w.focus(); w.setSelectionRange(at, at); }
  place(p);
}
// Beside its subject, never over it: a panel opened from a side drawer or the viewer's side column sits just outside it, level with the
// control that opened it; anywhere else it stays where the popover put it. All of it stays on screen as it grows.
let anchor = null;
function place(p) {
  const drawer = anchor && anchor.closest('.drawer, .viewer > .panel'), r = p.getBoundingClientRect();
  if (drawer && drawer.getBoundingClientRect().left > r.width + 16) {
    p.style.left = drawer.getBoundingClientRect().left - r.width - 8 + 'px';
    p.style.top = Math.max(8, Math.min(anchor.getBoundingClientRect().top - 40, innerHeight - r.height - 8)) + 'px';
  } else if (r.bottom > innerHeight - 8) p.style.top = Math.max(8, innerHeight - r.height - 8) + 'px';
}
async function go() {
  const s = A.spec, v = A.v;
  if (s.words && s.words.required && (!s.words.requiredFor || s.words.requiredFor(v)) && !v.words.trim()) {
    pop().querySelector('#adjWords').focus(); toast(s.words.required); return;
  }
  const b = pop().querySelector('[data-go]'); b.disabled = true;
  try { const said = await s.run(v); closePop(); A = null; if (said) toast(said, 'ok'); }
  catch (e) { fail(e); const again = pop() && pop().querySelector('[data-go]'); if (again) again.disabled = false; }   // the panel stays open with what was typed
}
export function openAdjust(el, spec) {
  const p = openPop(el, '');
  if (!p) { A = null; return; }
  A = { spec, v: { words: spec.words ? spec.words.value || '' : '', style: spec.style, amount: spec.amount ?? null, open: false,
                   ...Object.fromEntries((spec.more || []).filter(m => m.id).map(m => [m.id, !!m.value])),
                   ...Object.fromEntries((spec.selects || []).map(x => [x.id, x.value])) } };
  p.classList.add('adjust'); anchor = el;
  p.addEventListener('input', e => { if (e.target.id === 'adjWords') A.v.words = e.target.value; });
  p.addEventListener('change', e => {
    if (e.target.dataset.check) { A.v[e.target.dataset.check] = e.target.checked; redraw(); }
    if (e.target.dataset.select) { A.v[e.target.dataset.select] = e.target.value; redraw(); }
  });
  p.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.style !== undefined) { A.v.style = b.dataset.style; redraw(); }
    else if (b.dataset.amount) { A.v.amount = Number(b.dataset.amount); redraw(); }
    else if (b.dataset.more !== undefined) { A.v.open = !A.v.open; redraw(); }
    else if (b.dataset.go !== undefined) go();
  });
  p.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) go(); if (e.key === 'Escape') { e.stopPropagation(); closePop(); } });
  redraw();
  const first = p.querySelector('#adjWords, button'); if (first) first.focus();
}

// ---------- a picture: change the whole of it. FLUX Klein changes what is asked and keeps the rest; another style
// redraws the picture over itself.
function adjustPicture(el, id) {
  const job = store.byId[id], list = imageModels();
  const styles = list.map(m => m.id === 'flux'
    ? { id: m.id, label: 'Change it, keep the rest', sub: `${m.name} changes what you describe and leaves everything else` }
    : { id: m.id, label: `Redraw as ${styleOf(m)}`, sub: `${m.name} draws the whole picture again over this one` });
  const made = (job.made_by || {}).id;
  openAdjust(el, {
    title: 'Change the whole picture',
    words: { label: 'What should change', value: '', placeholder: 'make it night, with rain on the window', required: 'Say what should change.', requiredFor: v => v.style === 'flux' },
    styles, style: styles.find(s => s.id === made && made !== 'flux') ? made : 'flux',
    amount: 0.5, amountFor: st => st !== 'flux',
    more: [{ id: 'best', label: 'Best detail', sub: 'slower, finer detail', value: false, when: v => v.style === 'flux' },
           { info: 'A redraw keeps the picture\'s layout and repaints it in that style, so small things outside your words can change. For one exact change, use Change it, keep the rest.', when: v => v.style !== 'flux' }],
    go: 'Make the change',
    after: () => 'It becomes the newest version of this picture. Undo brings the old one back.',
    run: async v => {
      await post(`/api/jobs/${id}/edit`, { instruction: v.words.trim(), quality: v.best && v.style === 'flux' ? 'max' : 'fast', model: v.style, strength: v.amount || 0.5 });
      refresh(); return 'Change queued.';
    },
  });
}

// ---------- a video: take it again with other words, another Model or another size.
function adjustVideo(el, id) {
  const job = store.byId[id], list = videoModels(), p = job.params;
  const sizes = m => ((m || {}).can || {}).sizes || [p.res || '720p'];
  openAdjust(el, {
    title: 'Take it again',
    words: { label: 'What happens', value: p.prompt || '', placeholder: 'what moves, and how the camera moves', required: 'Say what happens.' },
    selects: [{ id: 'model', label: 'Made by', value: p.model || (list[0] || {}).id, options: list.map(m => [m.id, `${m.name}: ${m.about || ''}`]) },
              { id: 'res', label: 'Size', value: p.res || '720p', options: [...new Set([...(sizes(list.find(m => m.id === p.model))), p.res || '720p'])].map(r => [r, r]) }],
    more: [{ info: 'Same start frame and settings, a new take. If the Model you pick cannot make this size or needs something this video does not have, Backlot says so and nothing is queued.' }],
    go: 'Take it again',
    after: () => 'A new video appears beside this one. This one is kept.',
    run: async v => {
      const body = { ...p, seed: -1, count: 1, prompt: v.words.trim(), model: v.model, res: v.res };
      delete body.edit_of; delete body.instruction; delete body.mask;
      await post('/api/video', body); refresh(); return 'New take queued.';
    },
  });
}

// ---------- a Film's Shot frame: its words, how much the Film's style redraws it, and whether its layout is kept.
async function adjustShotFrame(el, filmId, s, n, which) {
  let f; try { f = await api('/api/films/' + filmId); } catch (e) { fail(e); return; }
  const shot = f.scenes[s].shots[n], st = f.style || { model: 'flux', redraw: 0 }, redraws = st.redraw > 0, has = which === 'start' ? shot.start_url : shot.end_url;
  const styleName = st.draws === 'anime' ? 'Anime' : st.draws === 'photos' ? 'Photoreal' : 'Standard';
  const was = shot[which] || '';
  openAdjust(el, {
    title: which === 'start' ? `Shot ${n + 1}, first frame` : (shot.end ? `Shot ${n + 1}, last frame` : `Shot ${n + 1}: set an ending`),
    words: { label: which === 'start' ? 'What the first frame shows' : 'The same view a few seconds later, with one change', value: was, rows: 4,
             required: which === 'start' ? 'The first frame needs words.' : 'Say what the last frame shows.' },
    fixed: st.reads ? `Style: ${styleName} (${st.name}). It draws this Shot straight from the place and cast pictures, so they stay the same.`
         : redraws ? `Style: ${styleName} (${st.name}). A Film keeps one style so its characters match.`
                   : `Style: ${styleName} (${st.name} draws every picture of this Film). Choose a style when you make a Film to have another Model redraw its Shots.`,
    amount: redraws ? nearest(shot.redraw || st.redraw) : null,
    more: redraws ? [{ id: 'keep', label: 'Keep the layout', sub: 'only the redraw is made again, over the same poses and framing', value: false,
                       off: !has ? 'There is no layout yet to keep.' : null },
                     { info: 'The layout is drawn from the cast and place pictures. The redraw then follows it.' }] : [],
    go: has ? 'Redraw' : 'Draw it',
    after: v => v.keep && v.words.trim() !== was ? 'New words need a new layout, so Keep the layout will be refused.' : shot.video_url ? 'This Shot\'s video is made again, then the film is joined again.' : 'Only this Shot is drawn again.',
    run: async v => {
      const body = { scene: s, shot: n, which, caption: v.words.trim(), keep_layout: !!v.keep };
      if (redraws) body.strength = v.amount;
      await post(`/api/films/${filmId}/redraw`, body); if (app.refreshFilms) app.refreshFilms(); return 'Drawing it again.';
    },
  });
}

// ---------- a Film's character or place: its description, and whether the Shots that show it follow.
async function adjustFilmPart(el, filmId, kind, i) {
  let f; try { f = await api('/api/films/' + filmId); } catch (e) { fail(e); return; }
  const part = (kind === 'cast' ? f.cast : f.places)[i];
  const uses = f.scenes.flatMap(sc => sc.shots.filter(sh => kind === 'cast' ? (sh.cast || []).includes(part.name) : sc.place === part.name)).length;
  openAdjust(el, {
    title: part.name,
    words: { label: kind === 'cast' ? 'How this character looks' : 'How this place looks', value: part.spec || '', rows: 5, required: 'Describe it.' },
    fixed: part.given ? `${part.name} is one of your saved Elements, so its picture is yours. Change it under Elements.` : `Drawn by ${(f.style || {}).name || 'FLUX Klein'}, this Film's style.`,
    more: [{ id: 'shots', label: uses === 1 ? 'Redraw the 1 Shot that shows it' : `Redraw the ${uses} Shots that show it`, sub: 'they were drawn from the old picture', value: true,
             off: uses ? null : 'No Shot shows it.' }],
    go: 'Redraw',
    after: v => part.given ? 'Nothing is redrawn for a saved Element.' : v.shots && uses ? 'Its picture, then those Shots, then the film is joined again.' : 'Only its picture is drawn again. Shots keep the old look until you redraw them.',
    run: async v => { await post(`/api/films/${filmId}/part`, { kind, index: i, spec: v.words.trim(), shots: !!v.shots && uses > 0 }); if (app.refreshFilms) app.refreshFilms(); return 'Drawing it again.'; },
  });
}

provide('adjust', { adjustPicture, adjustVideo, adjustShotFrame, adjustFilmPart });
