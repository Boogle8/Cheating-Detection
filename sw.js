// Never store camera frames, events or answers in a browser cache.
self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(
    fetch(event.request).catch(
      () =>
        new Response(
          '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font:18px system-ui;padding:8%;color:#173638"><h1>Вижу класс</h1><p>Нет связи с компьютером. Проверьте сеть и запуск сервера.</p><a href="/">Повторить</a>',
          { headers: { "Content-Type": "text/html; charset=utf-8" } },
        ),
    ),
  );
});
