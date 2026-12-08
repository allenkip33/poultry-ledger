// API client with an offline queue (spec section 7). Framework-free: React
// components subscribe through hooks.js.
// Writes made offline are stored on the phone and sent in order on reconnect.
// Every write carries a client_uuid, so a retried send is never counted twice.

const TOKEN = "pl.token", USER = "pl.user", QUEUE = "pl.queue", CACHE = "pl.cache:";
const listeners = new Set();

export const uuid = () => (crypto.randomUUID ? crypto.randomUUID() :
  "10000000-1000-4000-8000-100000000000".replace(/[018]/g, c =>
    (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16)));

export class ApiError extends Error {
  constructor(status, data) {
    super(data?.error || `Request failed (${status})`);
    this.status = status; this.data = data || {}; this.code = this.data.code;
  }
}

export const session = {
  get token() { return localStorage.getItem(TOKEN); },
  get user() { try { return JSON.parse(localStorage.getItem(USER)); } catch { return null; } },
  set(token, user) {
    localStorage.setItem(TOKEN, token); localStorage.setItem(USER, JSON.stringify(user));
    window.dispatchEvent(new Event("pl:session"));
  },
  clear() {
    localStorage.removeItem(TOKEN); localStorage.removeItem(USER);
    Object.keys(localStorage).filter(k => k.startsWith(CACHE)).forEach(k => localStorage.removeItem(k));
    window.dispatchEvent(new Event("pl:session"));
  },
};

async function raw(method, url, body) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  const res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const isJson = (res.headers.get("content-type") || "").includes("json");
  const data = isJson ? await res.json() : await res.text();
  if (res.status === 401 && session.token) session.clear();   // the app shows the sign-in screen
  if (!res.ok) throw new ApiError(res.status, isJson ? data : { error: data });
  return data;
}

/** GET with a local copy, so screens still open with no signal. */
export async function get(url) {
  try {
    const data = await raw("GET", url);
    try { localStorage.setItem(CACHE + url, JSON.stringify(data)); } catch { /* storage full */ }
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    const cached = localStorage.getItem(CACHE + url);
    if (cached) {
      const data = JSON.parse(cached);
      if (!Array.isArray(data)) data._stale = true;
      return data;
    }
    throw new ApiError(0, { error: "You are offline and this screen has not been opened before." });
  }
}

/** Online-only write (matching, reversals, admin). */
export const send = (method, url, body) => raw(method, url, body ?? {});

// ---------------------------------------------------------------- queue

export const queue = {
  all() { try { return JSON.parse(localStorage.getItem(QUEUE)) || []; } catch { return []; } },
  save(items) { localStorage.setItem(QUEUE, JSON.stringify(items)); notify(); },
  waiting() { return this.all().filter(i => i.state === "waiting"); },
  failed() { return this.all().filter(i => i.state === "failed"); },
  remove(id) { this.save(this.all().filter(i => i.id !== id)); },
};

let syncing = false;
function computeSync() {
  if (syncing) return { state: "saving", count: queue.all().length };
  const q = queue.all();
  if (q.some(i => i.state === "failed")) return { state: "conflict", count: q.length };
  if (!navigator.onLine || q.length) return { state: "offline", count: q.length };
  return { state: "synced", count: 0 };
}
let lastSync = null;
/** Stable snapshot (same object until something changes), for useSyncExternalStore. */
export const syncState = () => {
  const next = computeSync();
  if (!lastSync || lastSync.state !== next.state || lastSync.count !== next.count) lastSync = next;
  return lastSync;
};
export const onSync = fn => { listeners.add(fn); return () => listeners.delete(fn); };
function notify() { listeners.forEach(fn => fn(syncState())); }

/**
 * Save an entry. Online: sent now, the server answer is returned.
 * Offline or no network: stored as "Waiting to sync" and { queued: true } returned.
 * Validation errors (4xx) are thrown so the form can show them.
 */
export async function record(url, body, label) {
  body = { client_uuid: uuid(), ...body };
  if (navigator.onLine && !queue.all().length) {
    try { return await raw("POST", url, body); }
    catch (err) { if (err instanceof ApiError) throw err; }
  }
  if (url.includes("/stock")) body.offline = true;   // server keeps conflicts instead of rejecting
  queue.save([...queue.all(), { id: body.client_uuid, url, body, label, state: "waiting", at: new Date().toISOString() }]);
  flush();
  return { queued: true, entry: body };
}

export async function flush() {
  if (syncing || !navigator.onLine || !session.token) return;
  syncing = true; notify();
  try {
    for (const item of queue.all()) {       // in the order they were made
      if (item.state !== "waiting") continue;
      try {
        await raw("POST", item.url, item.body);
        queue.save(queue.all().filter(i => i.id !== item.id));
      } catch (err) {
        if (!(err instanceof ApiError)) break;          // network gone again: stop, keep order
        if (err.status === 401) break;
        const items = queue.all();
        const it = items.find(i => i.id === item.id);
        if (it) { it.state = "failed"; it.error = err.message; it.code = err.code; queue.save(items); }
      }
    }
  } finally { syncing = false; notify(); }
}

export function retry(id, patch = {}) {
  const items = queue.all();
  const it = items.find(i => i.id === id);
  if (!it) return;
  Object.assign(it.body, patch); it.state = "waiting"; delete it.error;
  queue.save(items); flush();
}

window.addEventListener("online", () => { notify(); flush(); });
window.addEventListener("offline", notify);
setInterval(flush, 30000);

export async function login(phone, password) {
  const data = await raw("POST", "/api/auth/login", { phone, password });
  session.set(data.access_token, data.user);
  return data.user;
}

export function signOut() {
  if (queue.all().length && !window.confirm("Entries are still waiting to sync. Signing out keeps them on this phone. Continue?")) return;
  session.clear();
}
