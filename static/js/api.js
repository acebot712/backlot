// The one place that talks to the Backlot server. Errors become Error objects whose message is the
// server's plain-language "detail", so every caller can show it to the Creator as it is.

function messageOf(detail, fallback) {
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail.warning === 'string') return detail.warning;
  return detail ? JSON.stringify(detail) : fallback;
}

// Low-level call: returns the Response so a caller can handle a status (such as 409) itself.
export function raw(path, opts = {}) { return fetch(path, opts); }

export async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(messageOf(detail, r.statusText || 'Something went wrong.'));
  }
  return r.json();
}

// One hook on every JSON request the page sends: before(method, path, body) may return a changed body. The Collections
// sidebar uses it to file whatever is made into the open Collection, wherever in the page it was started.
export const outgoing = { before: null };
// And one on every answer: a Job that was changed to make it runnable (a quality this Mac cannot make becomes Quick)
// carries the sentences in "changes". said(sentence) shows each once per request, wherever in the page it was started.
export const incoming = { said: null };
function tell(answer) {
  const jobs = Array.isArray(answer) ? answer : [answer];
  if (incoming.said) new Set(jobs.flatMap(j => (j && j.changes) || [])).forEach(s => incoming.said(s));
  return answer;
}
const send = method => async (path, body) => {
  body = body || {};
  if (outgoing.before) body = outgoing.before(method, path, body) || body;
  return tell(await api(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }));
};
export const post = send('POST');
export const patch = send('PATCH');
export const del = path => api(path, { method: 'DELETE' });

// A file path on this Mac as a URL the server will hand back (uploads and generated images only).
export const fileUrl = path => '/api/local-file?path=' + encodeURIComponent(path);
