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
let dbPromise;
function database() {
  return (dbPromise ??= new Promise((resolve, reject) => {
    const req = indexedDB.open('sihl-local', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('rides', { keyPath: 'id' });
    req.onerror = () => reject(req.error);
    req.onsuccess = () => resolve(req.result);
  }));
}
async function operation(method, value) {
  const db = await database();
  return await new Promise((resolve, reject) => {
    const tx = db.transaction('rides', method === 'getAll' ? 'readonly' : 'readwrite');
    const object = tx.objectStore('rides');
    const request = method === 'getAll' ? object.getAll() : object[method](value);
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = () => reject(tx.error || new Error('Browser storage unavailable'));
  });
}
export const localRides = () => operation('getAll');
export const dropLocal = (id) => operation('delete', id);
export function backup(ride, state = 'interrupted') {
  if (ride.source !== 'trainer' || !ride.samples.length) return Promise.resolve();
  return operation('put', { ...ride, state });
}
export async function upload(ride) {
  if (ride.source !== 'trainer') throw new Error('Preview rides are not sent to your coach.');
  await backup(ride, 'queued').catch(() => {});
  const result = await api('ride', ride, 30000);
  if ('note' in ride || ride.pain != null || ride.rpe != null)
    await api('feedback', { id: ride.id, note: ride.note || '', pain: ride.pain, rpe: ride.rpe });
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
