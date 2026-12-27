const CACHE_NAME = '35-in-1-v15';
const APP_URL = './35%20in%201.html';
const ASSETS_TO_CACHE = [
    APP_URL,
    './yapyzeka.html',
    './uyg%20a%20etiketi.html',
    './tanitm.html',
    './manifest.webmanifest',
    './icon.svg',
    './icon-192.png',
    './icon-512.png'
];

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            .then((cache) => cache.addAll(ASSETS_TO_CACHE))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(
                keys
                    .filter((key) => key.startsWith('coklu-uygulama-') || key.startsWith('35-in-1-'))
                    .filter((key) => key !== CACHE_NAME)
                    .map((key) => caches.delete(key))
            )
        ).then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', (event) => {
    const request = event.request;
    if (request.method !== 'GET' || new URL(request.url).origin !== self.location.origin) {
        return;
    }

    if (request.mode === 'navigate') {
        event.respondWith(
            fetch(request)
                .then((response) => {
                    if (response.ok) {
                        return caches.open(CACHE_NAME).then((cache) => {
                            return cache.put(request, response.clone()).then(() => response);
                        });
                    }
                    return response;
                })
                .catch(async () => {
                    const appUrl = new URL(APP_URL, self.registration.scope).href;
                    return (await caches.match(request)) || (await caches.match(appUrl));
                })
        );
        return;
    }

    event.respondWith(
        caches.match(request).then((cachedResponse) => {
            if (cachedResponse) return cachedResponse;
            return fetch(request).then((response) => {
                if (response.ok && response.type === 'basic') {
                    return caches.open(CACHE_NAME).then((cache) => {
                        return cache.put(request, response.clone()).then(() => response);
                    });
                }
                return response;
            });
        })
    );
});
