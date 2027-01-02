// Garde la coquille de l'application pour l'ouvrir hors ligne. Les données de conso ne sont jamais mises en cache.
const CACHE='conso-13',FICHIERS=['./','style.css','theme.js','langue.js','pictos.js','app.js','guide.js','foyer.js','chasse.js','reperes.js','capteurs.js','gains.js','manifest.webmanifest','icone.svg','icone-192.png'];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(FICHIERS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==CACHE).map(x=>caches.delete(x)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
 if(e.request.method!=='GET'||u.origin!==location.origin||/\/(api|mcp)(\/|$)/.test(u.pathname))return;
 e.respondWith(fetch(e.request).then(r=>{if(r.ok){const x=r.clone();caches.open(CACHE).then(c=>c.put(e.request,x))}return r}).catch(()=>caches.match(e.request)))});
// Un gros appareil démarre : le message arrive chiffré du serveur, puis s'affiche même si l'application est fermée.
self.addEventListener('push',e=>{let m={};try{m=e.data.json()}catch(x){}
 e.waitUntil(self.registration.showNotification(m.titre||'Ma conso',{body:m.corps||'',icon:'icone-192.png',badge:'icone-192.png'}))});
self.addEventListener('notificationclick',e=>{e.notification.close();const u=new URL('./#A',self.registration.scope).href;
 e.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(L=>L[0]?L[0].focus():self.clients.openWindow(u)))});
