// Shows the ping, tells the laptop it arrived, and opens the app when it is tapped. Nothing is cached.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(clients.claim()));
const tell = what => fetch('/api/seen?w=' + what, {method: 'POST'}).catch(() => {});
self.addEventListener('push', e => {
  let d = {title: 'FixmyLife', body: 'Your one thing'};
  try { d = e.data.json(); } catch (x) {}
  // no "tag": a ping with the same tag can replace the old one without buzzing
  e.waitUntil(self.registration.showNotification(d.title, {body: d.body})
    .then(() => tell('shown'), () => tell('failed')));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true})
    .then(all => all.length ? all[0].focus() : clients.openWindow('/')));
});
