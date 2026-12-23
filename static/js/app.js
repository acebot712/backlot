// The page's one registry of handlers. Each feature module provides its own here; inline markup
// calls them as app.name(...), and features reach each other the same way, so no feature imports
// another and the core modules never import a feature. A name provided twice, or one nobody
// provided, throws at once instead of failing silently.
const handlers = Object.create(null);

export function provide(owner, fns) {
  for (const [name, fn] of Object.entries(fns)) {
    if (name in handlers) throw new Error(`app.${name} is provided twice (again by ${owner})`);
    handlers[name] = fn;
  }
}

export const app = new Proxy(handlers, {
  get(target, name) {
    if (typeof name !== 'string') return undefined;
    if (!(name in target)) throw new Error(`app.${name} is not provided by any module`);
    return target[name];
  },
});
window.app = app;
