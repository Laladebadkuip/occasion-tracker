/* Push notification handling for Occasion Tracker. */
self.addEventListener('push', (event) => {
  let payload = {};
  try {
    if (event.data) payload = event.data.json() || {};
  } catch (_) {
    // A malformed payload still gets a useful visible notification.
  }

  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) payload = {};
  const title = typeof payload.title === 'string' && payload.title.trim()
    ? payload.title.trim()
    : 'Occasion Tracker';
  const body = typeof payload.body === 'string' && payload.body.trim()
    ? payload.body.trim()
    : 'Open the tracker to see the latest listings.';
  const tag = typeof payload.tag === 'string' && payload.tag.trim()
    ? payload.tag.trim()
    : 'occasion-tracker';
  const url = safeTarget(payload.url, self.registration.scope);

  event.waitUntil(self.registration.showNotification(title, {
    body,
    tag,
    icon: 'icon.svg',
    data: { url },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const scope = self.registration.scope;
  const target = safeTarget(event.notification.data && event.notification.data.url, scope);
  const fallback = target === scope;

  event.waitUntil((async () => {
    if (!fallback) {
      await self.clients.openWindow(target);
      return;
    }
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const dashboard = windows.find((client) => {
      try { return new URL(client.url).href.startsWith(scope); } catch (_) { return false; }
    });
    if (dashboard) await dashboard.focus();
    else await self.clients.openWindow(scope);
  })());
});

function safeTarget(value, scope) {
  const fallback = new URL(scope).href;
  if (typeof value !== 'string' || !value.trim()) return fallback;
  const candidate = value.trim();
  if (candidate === './') return fallback;
  // Only explicit HTTPS URLs and the supported dashboard-relative form are accepted.
  if (!/^https:\/\//i.test(candidate) || /[\s\\]/u.test(candidate)) return fallback;
  try {
    const url = new URL(candidate, fallback);
    if (url.protocol !== 'https:' || url.username || url.password) return fallback;
    return url.href;
  } catch (_) {
    return fallback;
  }
}
