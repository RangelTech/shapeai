// Service worker mínimo: deixa o app instalável (PWA e Play Store via TWA) e mostra uma tela offline.
// Não guarda dados da API em cache: tudo de conta e diário vem sempre do servidor.
const CACHE = 'shape-v1'
const OFFLINE = '/s/app/offline.html'
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll([OFFLINE, '/s/app/icone-192.png']))); self.skipWaiting() })
self.addEventListener('activate', (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))); self.clients.claim() })
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate') return
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)))
})
