// Shared UI pieces: DOM shortcuts, icons, toasts, dialogs, drawers, popovers and time formatting.

export const $ = id => document.getElementById(id);
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const ic = (n, c = '') => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;

// ---------- toasts
export function toast(msg, kind = '', action = null, ms = 4200) {
  const t = document.createElement('div');
  t.className = 'toast ' + kind;
  t.innerHTML = (kind === 'bad' ? ic('alert') : kind === 'ok' ? ic('check') : '') + `<span>${esc(msg)}</span>` + (action ? `<button class="btn">${esc(action.label)}</button>` : '');
  if (action) t.querySelector('button').onclick = () => { action.run(); t.remove(); };
  $('toasts').appendChild(t);
  setTimeout(() => t.remove(), action ? ms * 2 : ms);
}
export const fail = e => toast(e.message || String(e), 'bad');

// ---------- dialogs: one builder, three uses
// body is the dialog's inner markup; buttons carry data-a="0" (cancel) or data-a="1" (confirm).
function dialog(body, role, onAnswer) {
  const d = document.createElement('div'); d.className = 'dialog';
  d.innerHTML = `<div class="box" role="${role}" aria-modal="true">${body}</div>`;
  const done = yes => { d.remove(); onAnswer(yes, d); };
  d.onclick = e => { if (e.target === d) done(false); const b = e.target.closest('[data-a]'); if (b) done(b.dataset.a === '1'); };
  document.body.appendChild(d);
  return { el: d, done };
}
const buttons = (okLabel, okClass) => `<div class="row"><button class="btn" data-a="0">Cancel</button><button class="btn ${okClass}" data-a="1">${esc(okLabel)}</button></div>`;

export function ask(title, text, okLabel = 'OK', danger = false) {
  return new Promise(res => {
    const key = e => { if (e.key === 'Escape') { e.stopPropagation(); dlg.done(false); } if (e.key === 'Enter') { e.stopPropagation(); dlg.done(true); } };
    const dlg = dialog(`<h3>${esc(title)}</h3><p>${esc(text)}</p>` + buttons(okLabel, danger ? 'danger' : 'primary'), 'alertdialog',
      yes => { document.removeEventListener('keydown', key, true); res(yes); });
    document.addEventListener('keydown', key, true);
    dlg.el.querySelector('[data-a="1"]').focus();
  });
}
export function askText(title, placeholder, okLabel = 'Save', multi = false, value = '') {
  return new Promise(res => {
    const field = multi ? `<textarea class="field" rows="9" placeholder="${esc(placeholder)}" style="font:12.5px/1.45 var(--mono)"></textarea>`
                        : `<input class="field" placeholder="${esc(placeholder)}">`;
    let inp;
    const dlg = dialog(`<h3>${esc(title)}</h3>${field}` + buttons(okLabel, 'primary'), 'dialog', yes => res(yes ? inp.value.trim() || null : null));
    inp = dlg.el.querySelector('input, textarea'); inp.value = value;
    inp.onkeydown = e => { if (e.key === 'Enter' && (!multi || e.metaKey || e.ctrlKey)) dlg.done(true); if (e.key === 'Escape') { e.stopPropagation(); dlg.done(false); } };
    inp.focus(); if (value && !multi) inp.select();   // a name being changed is selected, ready to type over
  });
}
// A confirm dialog with checkboxes: resolves to null (cancelled) or { id: checked } for each box.
export function askChoices(title, text, boxes, note, okLabel, danger = true) {
  return new Promise(res => {
    const html = `<h3>${esc(title)}</h3><p>${esc(text)}</p>` +
      boxes.map(b => `<label class="chk"><input type="checkbox" data-k="${b.id}" ${b.disabled ? 'disabled' : ''}><span>${esc(b.label)}</span></label>`).join('') +
      `<p class="muted" style="margin:10px 0 0;font-size:12px">${esc(note)}</p>` + buttons(okLabel, danger ? 'danger' : 'primary');
    const dlg = dialog(html, 'alertdialog', (yes, d) => {
      if (!yes) return res(null);
      const out = {}; d.querySelectorAll('input[data-k]').forEach(i => { out[i.dataset.k] = i.checked; }); res(out);
    });
    dlg.el.querySelector('[data-a="0"]').focus();
  });
}

// ---------- side drawers (Queue, Scenes): one builder
export function openDrawer(id, label, wide, onClose) {
  const s = document.createElement('div'); s.className = 'scrim'; s.id = id + '-scrim'; s.onclick = onClose;
  const d = document.createElement('aside'); d.className = 'drawer' + (wide ? ' wide' : ''); d.id = id; d.setAttribute('aria-label', label);
  document.body.append(s, d);
  return d;
}
export function closeDrawer(id) { $(id + '-scrim')?.remove(); $(id)?.remove(); }

// ---------- popovers: one open at a time, anchored to the control that opened it
let popEl = null, popAnchor = null;
export const pop = () => popEl;
export const popAnchorEl = () => popAnchor;
export function closePop() { if (popEl) { popEl.remove(); popEl = null; popAnchor = null; } }
document.addEventListener('mousedown', e => { if (popEl && !popEl.contains(e.target) && !(popAnchor && popAnchor.contains(e.target))) closePop(); });
export function openPop(anchor, html, above = null) {
  const again = popAnchor === anchor && !popEl?.dataset.mention;
  closePop();
  if (again) return null;                             // second click on the same control closes it
  popEl = document.createElement('div'); popEl.className = 'pop'; popEl.innerHTML = html; popAnchor = anchor;
  document.body.appendChild(popEl);
  const r = anchor.getBoundingClientRect(), h = popEl.offsetHeight, w = popEl.offsetWidth;
  const up = above ?? (r.bottom + h + 8 > innerHeight);
  popEl.style.top = Math.max(8, up ? r.top - h - 6 : r.bottom + 6) + 'px';
  popEl.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + 'px';
  return popEl;
}
// Option lists for popovers. Each item: { h } heading, { note }, or { label | html, on, icon, sub, active }.
// "on" is handler code run on click (it calls the app registry, see main.js).
export function optList(items) {
  return items.map(it => it.h ? `<h4>${esc(it.h)}</h4>` : it.note ? `<div class="note">${esc(it.note)}</div>` :
    `<button class="opt ${it.active ? 'active' : ''}" onclick="${it.on}">${it.icon ? ic(it.icon) : ''}${it.html || esc(it.label)}${it.sub ? `<small>${esc(it.sub)}</small>` : ''}${it.active ? `<small>${ic('check', 'sm')}</small>` : ''}</button>`).join('');
}

// ---------- small things
export function copyText(t) { navigator.clipboard.writeText(String(t)).then(() => toast('Copied.', 'ok')).catch(() => toast('Could not copy.', 'bad')); }
export function zoom(url) { const l = document.createElement('div'); l.className = 'lightbox'; l.innerHTML = `<img src="${url}" alt="">`; l.onclick = () => l.remove(); document.body.appendChild(l); }
export function fmtTime(s) {
  s = Math.max(0, Math.round(s));
  if (s < 60) return s + ' s';
  const m = Math.floor(s / 60);
  return m < 60 ? m + ' min' + (s % 60 && m < 10 ? ' ' + (s % 60) + ' s' : '') : Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}
export const approx = s => '~' + fmtTime(Math.max(1, s));
