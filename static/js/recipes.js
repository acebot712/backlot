// Recipes: how a Generation was made, as plain text to keep, share and paste back.
import { app, provide } from './app.js';
import { api, post } from './api.js';
import { toast, fail, closePop, askText } from './ui.js';
import { refresh } from './poll.js';

// Where each kind of Recipe is sent to be made again.
const ENDPOINT = { image: '/api/image', video: '/api/video', director: '/api/director/render' };
const isRecipe = t => /^\s*Backlot Recipe v/i.test(t || '');

async function copyRecipe(id) {
  try { const r = await api(`/api/jobs/${id}/recipe`); await navigator.clipboard.writeText(r.recipe); toast('Recipe copied. Paste it into Backlot any time to make it again.', 'ok'); }
  catch (e) { fail(e); }
}
async function pasteRecipe(text) {
  let r;
  try { r = await post('/api/recipe/parse', { text }); } catch (e) { fail(e); return; }
  app.loadRecipe(r.kind, r.request);
  const notes = [...(r.reattach || []).map(x => `This recipe used ${x.count > 1 ? x.count + ' of your images' : 'your image'} as ${x.label}. Add ${x.count > 1 ? 'them' : 'it'} again.`),
                 ...(r.warnings || [])];
  if (r.kind === 'director' && r.request.plan) {
    toast('Recipe loaded. It includes a planned shot.', 'ok', { label: 'Render that plan', run: async () => {
      try { await post(ENDPOINT[r.kind], r.request); toast('Rendering the planned shot.', 'ok'); refresh(); } catch (e) { fail(e); } } });
  } else toast('Recipe loaded into the composer. Press Create when you are ready.', 'ok');
  notes.forEach(n => toast(n, '', null, 9000));
}
async function pasteRecipeDialog() {
  closePop();
  const t = await askText('Paste a recipe', 'Backlot Recipe v1 ...', 'Load it', true);
  if (t) pasteRecipe(t);
}

provide('recipes', { isRecipe, pasteRecipe, copyRecipe, pasteRecipeDialog });
