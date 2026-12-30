export const readLocal = (key, fallback) => {
  try {
    return JSON.parse(localStorage.getItem('sihl-' + key)) ?? fallback;
  } catch {
    return fallback;
  }
};
export const writeLocal = (key, value) => {
  try {
    localStorage.setItem('sihl-' + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
};
// A phone that scanned the app's code sends that code's key with every request (remote-page.mjs).
export const access = { key: '' };
// last: the page is going away, and would take an ordinary request with it.
export async function api(path, body, timeout = 9000, last = false) {
  const controller = new AbortController(),
    timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch('/api/' + path, {
      cache: 'no-store',
      keepalive: last,
      signal: controller.signal,
      headers: {
        ...(access.key ? { 'X-Viro-Key': access.key } : {}),
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      ...(body === undefined ? {} : { method: 'POST', body: JSON.stringify(body) }),
    });
    if (!response.ok) {
      let message = 'Could not reach the ride server.';
      try {
        message = (await response.json()).error || message;
      } catch {}
      throw Object.assign(new Error(message), { status: response.status });
    }
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}
// Imported courses have a database of their own. Nothing about them can then hold up the copy of a ride.
const databases = { rides: ['sihl-local', 'id'], courses: ['viro-courses', 'key'] };
const opened = {};
function database(store) {
  const [name, keyPath] = databases[store];
  return (opened[store] ??= new Promise((resolve, reject) => {
    const req = indexedDB.open(name, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(store, { keyPath });
    req.onerror = () => reject(req.error);
    req.onsuccess = () => resolve(req.result);
  }));
}
async function operation(store, method, value) {
  const db = await database(store);
  return await new Promise((resolve, reject) => {
    const tx = db.transaction(store, method === 'getAll' ? 'readonly' : 'readwrite');
    const object = tx.objectStore(store);
    const request = method === 'getAll' ? object.getAll() : object[method](value);
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = () => reject(tx.error || new Error('Browser storage unavailable'));
  });
}
export const localRides = () => operation('rides', 'getAll');
export const dropLocal = (id) => operation('rides', 'delete', id);
export function backup(ride, state = 'interrupted') {
  if (ride.source !== 'trainer' || !ride.samples.length) return Promise.resolve();
  return operation('rides', 'put', { ...ride, state });
}
// The rider's own courses (parseGpx in routes.mjs), oldest first.
export const localCourses = async () => (await operation('courses', 'getAll')).sort((a, b) => a.added - b.added);
export const dropCourse = (key) => operation('courses', 'delete', key);
export function keepCourse({ key, name, flat, points }) {
  // Without this a browser may clear what it stores when the disk is nearly full.
  navigator.storage?.persist?.().catch(() => {});
  return operation('courses', 'put', { key, name, flat, points, added: Date.now() });
}
export async function upload(ride) {
  if (ride.source !== 'trainer') throw new Error('Preview rides are not sent to your coach.');
  await backup(ride, 'queued').catch(() => {});
  const result = await api('ride', ride, 30000);
  if ('note' in ride || ride.rpe != null)
    await api('feedback', { id: ride.id, note: ride.note || '', rpe: ride.rpe });
  await dropLocal(ride.id).catch(() => {});
  return result;
}
export async function retryPending() {
  let sent = 0;
  for (const ride of await localRides().catch(() => [])) {
    if (ride.state !== 'queued') continue;
    try {
      await upload(ride);
      sent++;
    } catch {}
  }
  return sent;
}
