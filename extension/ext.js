// Musicola (extensión de Chrome): la interfaz es la misma que la de la web (app.js, copiada
// tal cual por build.py). La diferencia:
//  - el AUDIO se pide a YouTube desde tu navegador, con tu conexión (yt.js): así no le afectan
//    los bloqueos que YouTube pone a veces al servidor. Si falla, se usa el del servidor;
//  - lo demás (búsquedas, Inicio, playlists, sugerencias, radio, mixes) se pide al servidor
//    de Musicola, igual que la web.
"use strict";
(() => {
  const SERVER = "https://p01--musicola--bxwqmgr26l5m.code.run";
  window.MUSICOLA_EXT = {
    server: SERVER,
    audioUrl: (id) => YT.streamUrl(id),
    invalidate: (id) => YT.invalidate(id),
  };

  // app.js llama a /api/...: se manda al servidor, salvo las precargas de audio, que se hacen
  // aquí (pidiendo a YouTube la dirección del audio con antelación, desde el navegador).
  window.fetch = ((realFetch) => async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    if (!url.startsWith("/")) return realFetch(input, init);
    const u = new URL(url, SERVER);
    const ok = () => new Response('{"ok":true}', { status: 200, headers: { "Content-Type": "application/json" } });
    let m;
    if ((m = u.pathname.match(/^\/api\/prefetch\/([\w-]{11})$/))) { YT.streamUrl(m[1]).catch(() => {}); return ok(); }
    if (u.pathname === "/api/prefetch_many") {
      (u.searchParams.get("ids") || "").split(",").filter((id) => /^[\w-]{11}$/.test(id)).slice(0, 3)
        .forEach((id) => YT.streamUrl(id).catch(() => {}));
      return ok();
    }
    if (u.pathname === "/api/debug/client") return ok();
    return realFetch(SERVER + url, init);
  })(window.fetch.bind(window));
})();
