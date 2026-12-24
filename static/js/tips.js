// Hover tips: what a control does, shown beside it. Any element with a title gets one: the title is read once, kept as
// the tip (and as the accessible name when the control has no words of its own), and no longer shown by the browser,
// which waits a second and cannot be styled. A tip shows after a short pause, on hover or keyboard focus.
const WAIT = 350;
let tip = null, timer = null, shownFor = null;

function textOf(el) {
  if (el.hasAttribute('title')) {
    const t = el.getAttribute('title');
    el.removeAttribute('title');
    if (t) { el.dataset.tip = t; if (!el.getAttribute('aria-label') && !el.textContent.trim()) el.setAttribute('aria-label', t); }
  }
  return el.dataset.tip || '';
}
function hide() { clearTimeout(timer); timer = null; shownFor = null; if (tip) tip.classList.remove('on'); }
function show(el) {
  const text = textOf(el);
  if (!text || !el.isConnected) return;
  if (!tip) { tip = document.createElement('div'); tip.className = 'hovertip'; tip.setAttribute('role', 'tooltip'); document.body.appendChild(tip); }
  tip.textContent = text;
  tip.classList.add('on');
  const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight, gap = 8;
  const below = r.bottom + gap + h <= innerHeight || r.top - gap - h < 0;
  tip.style.left = Math.round(Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2))) + 'px';
  tip.style.top = Math.round(below ? r.bottom + gap : r.top - gap - h) + 'px';
  shownFor = el;
}
function over(e, now = false) {
  const el = e.target.closest && e.target.closest('[title], [data-tip]');
  if (el === shownFor) return;
  hide();
  if (el && textOf(el)) timer = setTimeout(() => show(el), now ? 0 : WAIT);
}
addEventListener('mouseover', over);
addEventListener('mouseout', e => { if (shownFor && !shownFor.contains(e.relatedTarget)) hide(); else if (!shownFor) hide(); });
addEventListener('focusin', e => { if (e.target.matches && e.target.matches(':focus-visible')) over(e, true); });
addEventListener('focusout', hide);
for (const ev of ['mousedown', 'keydown', 'wheel']) addEventListener(ev, hide, { capture: true, passive: true });
addEventListener('scroll', hide, { capture: true, passive: true });
