// Talks to office/server.py.

export class ServerError extends Error {
  /** status 0 means that no answer came back at all. */
  constructor(status, message) { super(message); this.status = status; }
}

async function call(path, options) {
  let answer;
  try { answer = await fetch(path, options); } catch { throw new ServerError(0, 'InsightHub can’t be reached.'); }
  const body = await answer.json().catch(() => null); // a hosting service may answer with a page of its own
  if (answer.ok && body) return body;
  throw new ServerError(answer.status, typeof body?.detail === 'string' ? body.detail : 'InsightHub did not answer as expected.');
}

export const get = (path) => call(path);
export const send = (path, body = {}, method = 'POST') => call(path, {
  method, body: JSON.stringify(body), headers: { 'Content-Type': 'application/json', 'X-InsightHub': '1' },
});
