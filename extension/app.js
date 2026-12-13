// Musicola - frontend
const $ = (s) => document.querySelector(s);
const audio = $("#audio");

// Token opcional: abre la app una vez como /?t=TU_TOKEN y se recuerda.
const SHARED_ID = new URLSearchParams(location.search).get("v"); // enlace compartido (?v=ID)
const urlToken = new URLSearchParams(location.search).get("t");
if (urlToken) { localStorage.setItem("token", urlToken); history.replaceState(null, "", "/"); }
const TOKEN = localStorage.getItem("token") || "";
// Extensión de Chrome: la misma interfaz, pero el audio se pide a YouTube desde el navegador
// (con tu conexión: sin bloqueos del servidor). ext.js define MUSICOLA_EXT antes de cargar esto.
const EXT = window.MUSICOLA_EXT || null;
const SITE = EXT ? EXT.server : location.origin; // dirección de los enlaces que se comparten
const withToken = (u) => TOKEN ? u + (u.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(TOKEN) : u;

// ---------- Iconos (SVG propios: se ven igual en todos los dispositivos) ----------
const ICON = {
  play: "M8 5v14l11-7z",
  pause: "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
  prev: "M6 6h2v12H6zm3.5 6l8.5 6V6z",
  next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  shuffle: "M10.59 9.17L5.41 4 4 5.41l5.17 5.17 1.42-1.41zM14.5 4l2.04 2.04L4 18.59 5.41 20 17.96 7.46 20 9.5V4h-5.5zm.33 9.41l-1.41 1.41 3.13 3.13L14.5 20H20v-5.5l-2.04 2.04-3.13-3.13z",
  repeat: "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z",
  repeatOne: "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4zm-4-2V9h-1l-2 1v1h1.5v4H13z",
  radio: "M3.24 6.15C2.51 6.43 2 7.17 2 8v12c0 1.1.89 2 2 2h16c1.11 0 2-.9 2-2V8c0-1.11-.89-2-2-2H8.3l8.26-3.34L15.88 1 3.24 6.15zM7 20c-1.66 0-3-1.34-3-3s1.34-3 3-3 3 1.34 3 3-1.34 3-3 3zm13-8h-2v-2h-2v2H4V8h16v4z",
  fav: "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z",
  favOff: "M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z",
  add: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z",
  more: "M12 8c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm0 2c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0 6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z",
  listAdd: "M14 10H2v2h12v-2zm0-4H2v2h12V6zm4 8v-4h-2v4h-4v2h4v4h2v-4h4v-2h-4zM2 16h8v-2H2v2z",
  mic: "M12 14c1.66 0 2.99-1.34 2.99-3L15 5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.3-3c0 3-2.54 5.1-5.3 5.1S6.7 14 6.7 11H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c3.28-.48 6-3.3 6-6.72h-1.7z",
  home: "M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z",
  search: "M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z",
  queue: "M3 10h11v2H3zm0-4h11v2H3zm0 8h7v2H3zm13-1v8l6-4z",
  library: "M20 2H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-2 5h-3v5.5a2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1 2.5-2.5c.57 0 1.08.19 1.5.51V5h4v2zM4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6z",
  list: "M15 6H3v2h12V6zm0 4H3v2h12v-2zM3 16h8v-2H3v2zM17 6v8.18c-.31-.11-.65-.18-1-.18-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3V8h3V6h-5z",
  back: "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
  edit: "M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04c.39-.39.39-1.02 0-1.41l-2.34-2.34a.996.996 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z",
  trash: "M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
  check: "M9 16.17L4.83 12l-1.42 1.42L9 19 21 7l-1.41-1.41z",
  share: "M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92 1.61 0 2.92-1.31 2.92-2.92s-1.31-2.92-2.92-2.92z",
  playNext: "M21 3H3c-1.11 0-2 .89-2 2v12c0 1.1.89 2 2 2h5v2h8v-2h2v-2H3V5h18v8h2V5c0-1.11-.9-2-2-2zm-8 7V7h-2v3H8v2h3v3h2v-3h3v-2h-3zm11 8l-4.5 4.5L18 21l3-3-3-3 1.5-1.5L24 18z",
  close: "M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
  up: "M7.41 15.41L12 10.83l4.59 4.58L18 14l-6-6-6 6z",
  volUp: "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
  volDown: "M18.5 12c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM5 9v6h4l5 5V4L9 9H5z",
  volOff: "M16.5 12c0-1.77-1.02-3.29-2.5-4.03v2.21l2.45 2.45c.03-.2.05-.41.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51C20.63 14.91 21 13.5 21 12c0-4.28-2.99-7.86-7-8.77v2.06c2.89.86 5 3.54 5 6.71zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06c1.38-.31 2.63-.95 3.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z",
};
const icon = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[n]}"/></svg>`;

// ---------- Estado persistente ----------
const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };

const state = {
  queue: load("queue", []),
  index: load("index", -1),
  favs: load("favs", []),
  playlists: load("playlists", []), // [{id, name, tracks:[…]}]
  shuffle: load("shuffle", false),
  repeat: load("repeat", "off"), // off | all | one
  radio: load("radio", false),
  mode: load("mode", "songs"), // "songs" (YouTube Music), "videos" (YouTube) o "playlists" (listas de YouTube)
  played: load("played", []), // ids escuchados recientemente (para que la radio no repita)
  results: [],
  history: load("history", []), // últimas canciones escuchadas (sin repetir), para el Inicio
  artistStats: load("artistStats", {}), // artista → {name, n, last, thumb}: tus artistas más escuchados
  searches: load("searches", []), // búsquedas recientes
};
const persist = () => {
  save("queue", state.queue); save("index", state.index); save("favs", state.favs); save("playlists", state.playlists);
  save("shuffle", state.shuffle); save("repeat", state.repeat);
  save("radio", state.radio); save("mode", state.mode); save("played", state.played.slice(-300));
  save("history", state.history.slice(0, 100)); save("artistStats", state.artistStats); save("searches", state.searches.slice(0, 15));
};

// ---------- Utilidades ----------
const fmt = (s) => {
  if (!isFinite(s) || s == null) return "0:00";
  s = Math.floor(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
};
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isFav = (id) => state.favs.some((t) => t.id === id);
const current = () => state.queue[state.index];
const setStatus = (t) => { $("#status").textContent = t || ""; };

// ---------- Render ----------
function renderList(el, tracks, mode) {
  const cur = current();
  el.innerHTML = tracks.map((t, i) => `
    <li class="item ${cur && cur.id === t.id && (mode !== "queue" || i === state.index) ? "playing" : ""}" data-i="${i}">
      <img src="${esc(t.thumb)}" alt="" loading="lazy" data-act="play">
      <div class="meta" data-act="play">
        <div class="title">${esc(t.title)}</div>
        <div class="sub">${esc(t.channel)}${t.duration ? " · " + fmt(t.duration) : ""}${t.fromRadio ? `<span class="radio-tag">${icon("radio")} radio</span>` : ""}</div>
      </div>
      <div class="actions">
        ${mode === "queue" || mode === "pl"
          ? `<button data-act="up" title="Subir">${icon("up")}</button><button data-act="remove" title="${mode === "pl" ? "Quitar de la lista" : "Quitar"}">${icon("close")}</button>`
          : `<button data-act="fav" class="${isFav(t.id) ? "on" : ""}" title="Favorito">${icon(isFav(t.id) ? "fav" : "favOff")}</button>`}
        <button data-act="more" title="Más opciones">${icon("more")}</button>
      </div>
    </li>`).join("");
}
function renderAll() {
  renderList($("#results"), state.results, "results");
  renderYt();
  if (currentTab === "home" && window.homeReady) renderHome();
  renderList($("#queue"), state.queue, "queue");
  renderList($("#favs"), state.favs, "favs");
  renderPlaylists();
  $("#lists-count").textContent = state.playlists.length ? String(state.playlists.length) : "";
  $("#queue-count").textContent = state.queue.length ? String(state.queue.length) : "";
  updateQueueBar();
  const t = current();
  $("#np-title").textContent = t ? t.title : "Nada sonando";
  $("#np-channel").textContent = t ? t.channel : "";
  if (t) $("#np-thumb").src = t.thumb; else $("#np-thumb").removeAttribute("src");
  $("#btn-fav").innerHTML = icon(t && isFav(t.id) ? "fav" : "favOff");
  $("#btn-fav").classList.toggle("on", !!(t && isFav(t.id)));
  // Mini reproductor
  $("#mini").classList.toggle("hidden", !t);
  if (t) {
    if ($("#mini-thumb").getAttribute("src") !== t.thumb) $("#mini-thumb").src = t.thumb;
    $("#mini-title").textContent = t.title;
    $("#mini-channel").textContent = t.channel;
    $("#mini-fav").innerHTML = icon(isFav(t.id) ? "fav" : "favOff");
    $("#mini-fav").classList.toggle("on", isFav(t.id));
  }
  $("#btn-shuffle").classList.toggle("on", state.shuffle);
  $("#btn-repeat").classList.toggle("on", state.repeat !== "off");
  $("#btn-repeat").innerHTML = icon(state.repeat === "one" ? "repeatOne" : "repeat");
  $("#btn-radio").classList.toggle("on", state.radio);
}

// ---------- Reproducción ----------
// ---------- Diagnóstico: tiempos desde que pulsas hasta que suena (página /debug) ----------
let diag = null;
function diagStart(t) {
  diag = { cancion: t.title.slice(0, 40), t0: performance.now(), ms: {},
           motor: document.visibilityState === "hidden" ? "segundo plano" :
             mseWanted(t) ? (heads.has(t.id) ? (headsDone.has(t.id) ? "instantáneo (precargada)" : "instantáneo (precarga a medias)") : "instantáneo")
             : USE_HLS && !hlsFailed.has(t.id) ? "hls" : "normal" };
}
function diagMark(ev) {
  if (!diag || diag.ms[ev] != null) return;
  diag.ms[ev] = Math.round(performance.now() - diag.t0);
  if (ev === "playing" || ev === "error") {
    const body = JSON.stringify({ cancion: diag.cancion, motor: diag.motor, ...diag.ms });
    diag = null;
    fetch(withToken("/api/debug/client"), { method: "POST", headers: { "Content-Type": "application/json" }, body }).catch(() => {});
  }
}
for (const ev of ["loadstart", "progress", "loadedmetadata", "loadeddata", "canplay", "canplaythrough", "playing", "waiting", "error"]) {
  audio.addEventListener(ev, () => diagMark(ev));
}

// Safari (y cualquier navegador del iPhone/iPad) recorre todo el audio de YouTube antes de
// reproducirlo. Con HLS, su formato nativo, empieza en cuanto tiene el primer fragmento.
const IS_APPLE_WEBKIT = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (navigator.vendor === "Apple Computer, Inc." && !/Chrome|CriOS|FxiOS|Edg/.test(navigator.userAgent));
const USE_HLS = IS_APPLE_WEBKIT && audio.canPlayType("application/vnd.apple.mpegurl") !== "";
const hlsFailed = new Set(); // canciones sin índice: se reproducen de la forma normal
function audioUrl(id) {
  return withToken(USE_HLS && !hlsFailed.has(id) ? `/api/hls/${id}.m3u8` : `/api/stream/${id}`);
}

// ---------- Motor «instantáneo» para Safari ----------
// Con HLS, Safari no pide nada hasta que pulsas y luego hace varias peticiones seguidas
// (lista, cabecera, primer fragmento): ~1 s aunque el servidor lo tenga todo listo.
// Aquí la propia web descarga el audio y se lo entrega a Safari (Media Source):
//  - el principio de las canciones que probablemente vas a poner (resultados, siguientes de
//    la cola, la que estás tocando) se guarda en memoria ANTES de que pulses;
//  - al pulsar se entrega al reproductor lo ya descargado: empieza a sonar casi al instante;
//  - el resto de la canción se va bajando a trozos mientras suena.
// Necesita iOS 17.1 o posterior (ManagedMediaSource) o Safari de Mac. Si algo falla, esa
// canción vuelve sola al método anterior (HLS). Chrome y demás no usan nada de esto.
//   ?motor=hls  -> desactivarlo en este dispositivo      ?motor=auto -> volver a lo normal
const MSE_MIME = 'audio/mp4; codecs="mp4a.40.2"';
// Principio que se guarda por adelantado: ~32 s de música. Safari no empieza a sonar hasta
// tener 20-30 s en el buffer; con menos esperaba al siguiente trozo (~1 s al pasar de canción).
// El servidor guarda justo estos 512 KB de cada canción, así que salen al instante.
const MSE_HEAD = 512 * 1024;
const MSE_CHUNK = 1024 * 1024;   // trozos con los que se baja el resto
const MSE_MAX_SECS = 20 * 60;    // canciones más largas: método anterior (no caben en memoria)
const MSE_MAX_BYTES = 30 * 1024 * 1024;
const MseSource = window.ManagedMediaSource || window.MediaSource;
{
  const m = new URLSearchParams(location.search).get("motor");
  if (m === "auto") localStorage.removeItem("motor");
  else if (m) localStorage.setItem("motor", m);
}
const motorPref = localStorage.getItem("motor");
let mseOff = false;              // se apaga solo tras varios fallos seguidos
let mseFails = 0;
const mseFailed = new Set();     // canciones que no han funcionado con este motor
const USE_MSE = motorPref !== "hls" && !!MseSource && (IS_APPLE_WEBKIT || motorPref === "mse") &&
  (() => { try { return MseSource.isTypeSupported(MSE_MIME); } catch { return false; } })();

// --- Principios de canción guardados en memoria ---
const heads = new Map(); // id -> Promise<{buf, total, mime}>
const headsDone = new Set(); // principios ya descargados del todo
function getHead(id) {
  let p = heads.get(id);
  if (p) { heads.delete(id); heads.set(id, p); return p; } // se marca como usado hace poco
  p = (async () => {
    const r = await fetch(withToken(`/api/stream/${id}`), { headers: { Range: `bytes=0-${MSE_HEAD - 1}` } });
    if (!r.ok) throw new Error(`error ${r.status}`);
    const cr = r.headers.get("content-range") || "";
    const buf = await r.arrayBuffer();
    const total = cr.includes("/") && /^\d+$/.test(cr.split("/")[1]) ? +cr.split("/")[1]
      : (r.status === 200 ? buf.byteLength : 0);
    return { buf, total, mime: (r.headers.get("content-type") || "").split(";")[0].trim() };
  })();
  p.then(() => headsDone.add(id), () => { if (heads.get(id) === p) heads.delete(id); headsDone.delete(id); });
  heads.set(id, p);
  while (heads.size > 14) { const old = heads.keys().next().value; heads.delete(old); headsDone.delete(old); }
  return p;
}
// Cola de precarga: de una en una, para no saturar ni al móvil ni al servidor
const headQueue = [];
let headBusy = false;
function queueHeads(ids, urgent = false) {
  if (!USE_MSE || mseOff) return;
  for (const id of urgent ? [...ids].reverse() : ids) {
    if (!id || heads.has(id) || mseFailed.has(id)) continue;
    const i = headQueue.indexOf(id);
    if (i >= 0) headQueue.splice(i, 1);
    if (urgent) headQueue.unshift(id); else headQueue.push(id);
  }
  headQueue.splice(8);
  pumpHeads();
}
async function pumpHeads() {
  if (headBusy) return;
  headBusy = true;
  while (headQueue.length) {
    const id = headQueue.shift();
    if (heads.has(id)) continue;
    try { await getHead(id); } catch {}
    await new Promise((res) => setTimeout(res, 150));
  }
  headBusy = false;
}

// --- Reproducción ---
let mse = null; // sesión de la canción que suena con este motor
function mseWanted(t) {
  return USE_MSE && !mseOff && !mseFailed.has(t.id) && !(t.duration > MSE_MAX_SECS);
}
function mseStop() {
  if (!mse) return;
  const s = mse; mse = null;
  s.dead = true;
  s.ctrl.abort();
  clearTimeout(s.watchdog);
  setTimeout(() => URL.revokeObjectURL(s.url), 1000);
}
function mseAppend(s, sb, buf) {
  return new Promise((res, rej) => {
    const done = () => { sb.removeEventListener("updateend", done); sb.removeEventListener("error", bad); res(); };
    const bad = () => { sb.removeEventListener("updateend", done); sb.removeEventListener("error", bad); rej(new Error("append")); };
    sb.addEventListener("updateend", done); sb.addEventListener("error", bad);
    try { sb.appendBuffer(buf); } catch (e) { sb.removeEventListener("updateend", done); sb.removeEventListener("error", bad); rej(e); }
  });
}
async function mseAppendSafe(s, sb, buf) {
  for (let tries = 0; ; tries++) {
    try { return await mseAppend(s, sb, buf); }
    catch (e) {
      // Memoria llena: se libera lo ya escuchado y se espera a que avance la canción
      if (e.name !== "QuotaExceededError" || tries > 60 || s.dead) throw e;
      const cut = audio.currentTime - 20;
      if (cut > 1 && !sb.updating) {
        await new Promise((res) => { sb.addEventListener("updateend", res, { once: true }); try { sb.remove(0, cut); } catch { res(); } });
      }
      await new Promise((res) => setTimeout(res, 4000));
    }
  }
}
async function mseRun(s, t) {
  const sb = s.ms.addSourceBuffer(MSE_MIME);
  if (t.duration > 0) { try { s.ms.duration = t.duration; } catch {} }
  diagMark("fuente_abierta");
  const head = await getHead(t.id);
  diagMark("principio_listo");
  if (s.dead) return;
  if (head.mime !== "audio/mp4" || !head.total) throw new Error("formato no compatible");
  if (head.total > MSE_MAX_BYTES) throw new Error("demasiado larga");
  await mseAppendSafe(s, sb, head.buf);
  diagMark("principio_entregado");
  s.started = true;
  // Con el principio ya entregado, Safari debería poder sonar enseguida; si no, método anterior
  s.watchdog = setTimeout(() => { if (audio.readyState < 2) mseFail(s, "no arrancó con los datos entregados"); }, 5000);
  let pos = head.buf.byteLength, errors = 0;
  while (pos < head.total && !s.dead) {
    const end = Math.min(pos + MSE_CHUNK, head.total) - 1;
    let buf;
    try {
      const r = await fetch(withToken(`/api/stream/${t.id}`), { headers: { Range: `bytes=${pos}-${end}` }, signal: s.ctrl.signal });
      if (!r.ok) throw new Error(`error ${r.status}`);
      buf = await r.arrayBuffer();
      if (!buf.byteLength) throw new Error("vacío");
      errors = 0;
    } catch (e) {
      if (s.dead) return;
      if (++errors > 6) throw e; // sin red un buen rato
      await new Promise((res) => setTimeout(res, 1500 * errors));
      continue;
    }
    if (s.dead) return;
    await mseAppendSafe(s, sb, buf);
    pos += buf.byteLength;
  }
  if (!s.dead && s.ms.readyState === "open") { try { s.ms.endOfStream(); } catch {} }
}
function mseFail(s, why) {
  if (s.dead || mse !== s) return;
  console.warn("[musicola] motor instantáneo:", why);
  mseFailed.add(s.id);
  if (++mseFails >= 3) mseOff = true;
  const pos = s.started ? audio.currentTime : 0;
  mseStop();
  // Esta canción sigue con el método anterior, desde donde iba
  if (current() && current().id === s.id) {
    playIndex(state.index);
    if (pos > 2) audio.addEventListener("loadedmetadata", () => { try { audio.currentTime = pos; } catch {} }, { once: true });
  }
}
function mseStart(t) {
  mseStop();
  const s = mse = { id: t.id, ms: new MseSource(), ctrl: new AbortController(), dead: false, started: false };
  audio.disableRemotePlayback = true; // requisito de Safari para este modo
  s.url = URL.createObjectURL(s.ms);
  s.ms.addEventListener("sourceopen", () => {
    clearTimeout(s.watchdog);
    mseRun(s, t).catch((e) => mseFail(s, e && e.message || e));
  }, { once: true });
  // Si Safari no abre la fuente (versión sin soporte real), se vuelve al método anterior
  s.watchdog = setTimeout(() => mseFail(s, "la fuente no se abrió"), 2500);
  audio.src = s.url;
}

function playIndex(i, autoplay = true) {
  if (i < 0 || i >= state.queue.length) return;
  state.index = i;
  const t = current();
  if (EXT) return extPlay(t, autoplay);
  if (autoplay) diagStart(t);
  // Al restaurar la última canción no se descarga nada hasta pulsar play
  audio.preload = autoplay ? "auto" : "none";
  // Pantalla bloqueada / CarPlay / otra app delante: iOS duerme la página en cuanto deja de
  // sonar algo, así que aquí no se para la canción actual (cutCleanly) ni se usa el motor
  // instantáneo (necesita que la página siga despierta para ir entregando el audio): se usa el
  // reproductor nativo de Safari, que iOS sí deja cambiar de canción en segundo plano.
  const background = document.visibilityState === "hidden";
  if (autoplay && !background) cutCleanly();
  if (autoplay && !background && mseWanted(t)) mseStart(t);
  else { mseStop(); audio.disableRemotePlayback = false; audio.src = audioUrl(t.id); }
  if (autoplay) { setLoading(true); audio.play().catch((e) => { if (e && e.name === "NotAllowedError") setLoading(false); }); }
  updateMediaSession(t);
  persist(); renderAll();
}
// Safari (Mac, iPhone, iPad): si se cambia de canción mientras suena otra, deja escapar un
// trocito de la anterior al arrancar la nueva y se oye como un corte. Se silencia y se para la
// actual antes de cambiar, y el sonido vuelve cuando la nueva ya está sonando.
// En Chrome y demás no hace falta y no se toca nada.
let cutSeq = 0;
function cutCleanly() {
  if (!IS_APPLE_WEBKIT || audio.paused || !audio.getAttribute("src")) return;
  const seq = ++cutSeq;
  audio.muted = true;
  audio.pause();
  const restore = () => {
    if (seq !== cutSeq) return;
    cutSeq++;
    audio.muted = IS_TOUCH ? false : (volume.muted || volume.level === 0);
  };
  audio.addEventListener("playing", () => setTimeout(restore, 60), { once: true });
  audio.addEventListener("error", restore, { once: true });
  setTimeout(restore, 8000); // por si la canción nueva tarda mucho o no llega a cargar
}
function playNow(track) {
  // Si ya está en la cola, salta a ella; si no, la inserta después de la actual.
  const existing = state.queue.findIndex((t) => t.id === track.id);
  if (existing >= 0) return playIndex(existing);
  state.queue.splice(state.index + 1, 0, track);
  playIndex(state.index + 1);
}
// Aleatorio: la siguiente se elige POR ADELANTADO (al empezar cada canción) y se prepara como
// la siguiente de la cola en modo normal. Si se eligiera al pasar, no estaría cargada y, con el
// iPhone bloqueado, iOS no da tiempo a cargarla desde cero: la música se quedaba parada.
let shuffleNext = null; // id de la próxima canción aleatoria
function shuffleIndex() {
  const q = state.queue;
  if (q.length < 2) return -1;
  const cur = current() && current().id;
  let i = shuffleNext ? q.findIndex((t) => t.id === shuffleNext) : -1;
  if (i < 0 || q[i].id === cur) {
    // Mejor una que no haya sonado hace poco
    const recent = new Set((state.played || []).slice(-Math.min(q.length - 1, 15)));
    let pool = q.map((t, k) => k).filter((k) => q[k].id !== cur && !recent.has(q[k].id));
    if (!pool.length) pool = q.map((t, k) => k).filter((k) => q[k].id !== cur);
    if (!pool.length) return -1;
    i = pool[Math.floor(Math.random() * pool.length)];
    shuffleNext = q[i].id;
  }
  return i;
}
function next(auto = false) {
  if (!state.queue.length) return;
  if (auto && state.repeat === "one") { audio.currentTime = 0; audio.play(); return; }
  let i;
  if (state.shuffle && state.queue.length > 1) {
    i = shuffleIndex();
    shuffleNext = null;
  } else {
    i = state.index + 1;
    if (i >= state.queue.length) {
      if (state.radio && current()) {
        extendRadio(true).then((added) => { if (added) playIndex(state.index + 1); });
        return;
      }
      if (state.repeat === "all") i = 0;
      else { if (auto) { audio.pause(); } return; }
    }
  }
  playIndex(i);
}
function prev() {
  if (audio.currentTime > 3 || state.index <= 0) { audio.currentTime = 0; return; }
  playIndex(state.index - 1);
}
function togglePlay() {
  if (!audio.src && state.queue.length) return playIndex(Math.max(0, state.index));
  // Canción restaurada al abrir la web y aún sin cargar: se arranca con el motor instantáneo
  if (USE_MSE && !mse && audio.paused && audio.readyState === 0 && audio.preload === "none" && current() && mseWanted(current()))
    return playIndex(state.index);
  // Si la carga anterior falló, se vuelve a intentar desde cero
  if (audio.error && state.queue.length) return playIndex(Math.max(0, state.index));
  if (audio.paused) {
    if (audio.readyState < 3) setLoading(true); // aún no hay audio cargado: mostrar "cargando"
    audio.play().catch(() => {});
  } else audio.pause();
}

// ---------- Media Session (pantalla de bloqueo, auriculares, teclas multimedia) ----------
function updateMediaSession(t) {
  if (!("mediaSession" in navigator) || !t) return;
  setupMediaButtons();
  navigator.mediaSession.metadata = new MediaMetadata({
    title: t.title, artist: t.channel,
    artwork: [
      { src: t.thumb, sizes: "320x180", type: "image/jpeg" },
      { src: `https://i.ytimg.com/vi/${t.id}/hqdefault.jpg`, sizes: "480x360", type: "image/jpeg" },
    ],
  });
}
// Botones de la pantalla de bloqueo / CarPlay. Safari en iOS los olvida a veces al cambiar de
// canción y vuelve a poner «−10 s / +10 s», así que se registran de nuevo con cada canción.
function setupMediaButtons() {
  if (!("mediaSession" in navigator)) return;
  const ms = navigator.mediaSession;
  const set = (action, fn) => { try { ms.setActionHandler(action, fn); } catch {} };
  set("play", () => audio.play());
  set("pause", () => audio.pause());
  set("previoustrack", () => prev());
  set("nexttrack", () => next());
  set("seekto", (d) => { audio.currentTime = d.seekTime; });
  // En móvil (iPhone, CarPlay, Android) los botones de ±10 s sustituyen a «anterior / siguiente»:
  // solo se dejan en escritorio, donde no molestan.
  const mobile = IS_APPLE_WEBKIT || matchMedia("(hover: none) and (pointer: coarse)").matches;
  set("seekbackward", mobile ? null : (d) => { audio.currentTime -= d.seekOffset || 10; });
  set("seekforward", mobile ? null : (d) => { audio.currentTime += d.seekOffset || 10; });
}
setupMediaButtons();


// ---------- Eventos del audio ----------
let seeking = false;
let loading = false;
function setLoading(on) {
  loading = on;
  $("#btn-play").innerHTML = on ? '<span class="spinner"></span>' : icon(audio.paused ? "play" : "pause");
  $("#btn-play").classList.toggle("loading", on);
  const t = current();
  if (on && t) setStatus(`Cargando «${t.title}»… (la primera vez puede tardar unos segundos)`);
}
audio.addEventListener("play", () => { if (!loading) $("#btn-play").innerHTML = icon("pause"); });
audio.addEventListener("pause", () => { if (!loading) $("#btn-play").innerHTML = icon("play"); });
audio.addEventListener("loadstart", () => { if (audio.getAttribute("src")) setLoading(!audio.paused || audio.autoplay); });
audio.addEventListener("waiting", () => setLoading(true));
audio.addEventListener("playing", () => {
  setLoading(false);
  setupMediaButtons(); // iOS: asegura ⏮ ⏭ en la pantalla de bloqueo una vez que suena
  const t = current();
  if (t && state.played[state.played.length - 1] !== t.id) { state.played.push(t.id); noteListen(t); persist(); }
  if (state.radio) extendRadio();
  prefetchNext();
});
audio.addEventListener("ended", () => next(true));
audio.addEventListener("loadedmetadata", () => {
  $("#seek").max = Math.floor(audio.duration || 0);
  $("#t-dur").textContent = fmt(audio.duration);
});
audio.addEventListener("timeupdate", () => {
  if (!seeking) $("#seek").value = Math.floor(audio.currentTime);
  $("#t-cur").textContent = fmt(audio.currentTime);
  $("#mini-bar").style.width = audio.duration ? `${Math.min(100, audio.currentTime / audio.duration * 100)}%` : "0";
  if ("mediaSession" in navigator && audio.duration && navigator.mediaSession.setPositionState) {
    try { navigator.mediaSession.setPositionState({ duration: audio.duration, position: audio.currentTime, playbackRate: audio.playbackRate }); } catch {}
  }
});
let errorStreak = 0;
audio.addEventListener("playing", () => { errorStreak = 0; setStatus(""); if (mse) mseFails = 0; });
audio.addEventListener("durationchange", () => {
  if (!isFinite(audio.duration)) return;
  $("#seek").max = Math.floor(audio.duration || 0);
  $("#t-dur").textContent = fmt(audio.duration);
});
const resumed = new Map(); // id -> veces que se ha reanudado tras un corte
let lastPos = 0;
audio.addEventListener("timeupdate", () => { if (audio.currentTime > 0) lastPos = audio.currentTime; });
audio.addEventListener("loadstart", () => { lastPos = 0; });
audio.addEventListener("error", async () => {
  // Extensión: si falla el audio pedido desde el navegador, se pide uno nuevo y, si vuelve a
  // fallar, se usa el del servidor
  if (EXT && extOnError()) return;
  if (mse) { mseFail(mse, "error del reproductor"); return; } // reintenta con el método anterior
  setLoading(false);
  const t = current();
  if (!t) return;
  // Si falló con HLS, se reintenta al momento de la forma normal
  if (USE_HLS && !hlsFailed.has(t.id)) { hlsFailed.add(t.id); playIndex(state.index); return; }
  // Corte a mitad (o al poco de empezar): se reanuda la misma canción desde donde iba, en vez de
  // saltarla. El servidor, mientras tanto, pide el resto por otra vía si YouTube le cortó la suya.
  const at = audio.currentTime || lastPos;
  if ((resumed.get(t.id) || 0) < 2) {
    resumed.set(t.id, (resumed.get(t.id) || 0) + 1);
    setTimeout(() => {
      if (!current() || current().id !== t.id) return;
      playIndex(state.index);
      if (at > 1) audio.addEventListener("loadedmetadata", () => { try { audio.currentTime = at; } catch {} }, { once: true });
    }, 600);
    return;
  }
  // Pregunta al servidor el motivo exacto del fallo
  let why = "";
  try {
    const r = await fetch(withToken(`/api/stream/${t.id}`), { headers: { Range: "bytes=0-1" } });
    if (r.status === 401) why = "contraseña incorrecta";
    else if (!r.ok) why = (await r.json().catch(() => ({}))).detail || `error ${r.status}`;
    else why = "el navegador no pudo leer el audio";
  } catch (e) { why = "sin conexión con el servidor"; }
  setStatus(`No se pudo reproducir «${t.title}»: ${why}`);
  if (/not a bot|Sign in|no eres un bot/i.test(why)) {
    // YouTube ha limitado al servidor: cambia de salida él solo, no hay que hacer nada
    setStatus(`YouTube está limitando el servidor ahora mismo. Se reintenta solo en unos segundos…`);
  }
  if (++errorStreak < 3 && state.index < state.queue.length - 1) setTimeout(() => next(true), 2500);
});
// ---------- Modo radio ----------
let radioBusy = false;
// Si quedan pocas canciones en la cola, añade canciones parecidas a la que suena
async function extendRadio(force = false) {
  const seed = current();
  const remaining = state.queue.length - state.index - 1;
  if (!seed || radioBusy || (!force && remaining >= 3)) return 0;
  radioBusy = true;
  try {
    const r = await fetch(withToken(`/api/radio/${seed.id}?n=25`));
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const inQueue = new Set(state.queue.map((t) => t.id));
    const recent = new Set(state.played.slice(-40));
    const similar = (await r.json()).filter((t) => !inQueue.has(t.id));
    // Prioriza lo no escuchado últimamente; si no hay nada nuevo, acepta repetir
    let fresh = similar.filter((t) => !recent.has(t.id));
    if (!fresh.length) fresh = similar;
    fresh = fresh.slice(0, 10);
    fresh.forEach((t) => { t.fromRadio = true; });
    state.queue.push(...fresh);
    persist(); renderAll();
    return fresh.length;
  } catch (e) {
    setStatus("Radio: no se pudieron cargar canciones parecidas (" + e.message + ")");
    return 0;
  } finally { radioBusy = false; }
}
function startRadio(track) {
  state.radio = true;
  state.queue = [track];
  playIndex(0);
  setStatus(`Radio de «${track.title}»`);
  extendRadio(true);
}
$("#btn-radio").onclick = () => {
  state.radio = !state.radio; persist(); renderAll();
  setStatus(state.radio ? "Modo radio activado: al acabar la cola sonarán canciones parecidas" : "Modo radio desactivado");
  if (state.radio && !audio.paused) extendRadio();
};

// Prepara la siguiente canción en el servidor mientras suena la actual
function prefetchNext() {
  // Las dos siguientes de la cola (en aleatorio, la ya elegida): el servidor guarda sus
  // primeros segundos de audio
  const si = state.shuffle ? shuffleIndex() : -1;
  const ids = si >= 0 ? [state.queue[si].id] : state.queue.slice(state.index + 1, state.index + 3).map((t) => t.id);
  prefetchMany(ids);
  // Safari: la siguiente (la de ⏭) se guarda ya en el dispositivo, antes que nada
  if (ids[0] && document.visibilityState !== "hidden") queueHeads([ids[0]], true);
}
const prefetched = new Set();
// Pide al servidor que prepare varias canciones (en ese orden; lo último pedido va primero)
let lastMany = "";
function prefetchMany(ids) {
  const list = ids.filter(Boolean).slice(0, 40).join(",");
  if (!list || list === lastMany) return;
  lastMany = list;
  fetch(withToken(`/api/prefetch_many?ids=${list}`)).catch(() => {});
  // Safari: además, el principio de las primeras se guarda ya en este dispositivo
  clearTimeout(prefetchMany.t);
  prefetchMany.t = setTimeout(() => queueHeads(ids.filter(Boolean).slice(0, 4)), 400);
}

function prefetch(id, audio = false) {
  const key = id + (audio ? ":a" : "");
  if (audio) queueHeads([id], true); // Safari: la que estás tocando, la primera
  if (prefetched.has(key)) return;
  prefetched.add(key);
  setTimeout(() => prefetched.delete(key), 3 * 3600 * 1000); // las URLs caducan a las ~4 h en el servidor
  fetch(withToken(`/api/prefetch/${id}${audio ? "?audio=1" : ""}`)).catch(() => {});
}
$("#seek").addEventListener("input", () => { seeking = true; $("#t-cur").textContent = fmt(+$("#seek").value); });
$("#seek").addEventListener("change", () => { audio.currentTime = +$("#seek").value; seeking = false; });

// ---------- Controles ----------
$("#btn-play").onclick = togglePlay;
$("#btn-next").onclick = () => next();
$("#btn-prev").onclick = prev;
$("#btn-shuffle").onclick = () => { state.shuffle = !state.shuffle; shuffleNext = null; persist(); renderAll(); prefetchNext(); };
$("#btn-repeat").onclick = () => {
  state.repeat = { off: "all", all: "one", one: "off" }[state.repeat]; persist(); renderAll();
};
$("#btn-fav").onclick = () => { const t = current(); if (t) toggleFav(t); };

function toggleFav(t) {
  state.favs = isFav(t.id) ? state.favs.filter((f) => f.id !== t.id) : [t, ...state.favs];
  persist(); renderAll();
}

// Clicks en listas (delegación)
const listFor = (mode) => mode === "results" ? state.results : mode === "queue" ? state.queue
  : mode === "favs" ? state.favs : (openPlaylist()?.tracks || []);
for (const [id, mode] of [["#results", "results"], ["#queue", "queue"], ["#favs", "favs"], ["#pl-tracks", "pl"]]) {
  $(id).addEventListener("click", (e) => {
    const btn = e.target.closest("[data-act]"); const li = e.target.closest(".item");
    if (!btn || !li) return;
    const i = +li.dataset.i;
    const list = listFor(mode);
    const t = list[i];
    if (mode === "pl" && btn.dataset.act !== "play" && btn.dataset.act !== "more") {
      const pl = openPlaylist();
      if (btn.dataset.act === "remove") pl.tracks.splice(i, 1);
      if (btn.dataset.act === "up" && i > 0) [pl.tracks[i - 1], pl.tracks[i]] = [pl.tracks[i], pl.tracks[i - 1]];
      persist(); renderAll(); return;
    }
    switch (btn.dataset.act) {
      case "more": openTrackMenu(btn, t, mode); return;
      case "play":
        if (mode === "queue") playIndex(i);
        else if (mode === "favs") { state.queue = [...state.favs]; playIndex(i); } // reproduce la lista de favoritos
        else if (mode === "pl") { playPlaylist(openPlaylist(), i); return; }
        else if (yt && yt.open && state.results === yt.open.tracks) { playPlaylist(yt.open, i); return; } // playlist de YouTube: desde esa canción
        else playNow(t);
        break;
      case "radio": startRadio(t); return;
      case "add": state.queue.push(t); break;
      case "next": state.queue.splice(state.index + 1, 0, t); break;
      case "fav": toggleFav(t); return;
      case "remove":
        state.queue.splice(i, 1);
        if (i < state.index) state.index--;
        else if (i === state.index) { audio.pause(); audio.removeAttribute("src"); state.index = Math.min(i, state.queue.length) - 1; }
        break;
      case "up":
        if (i > 0) {
          [state.queue[i - 1], state.queue[i]] = [state.queue[i], state.queue[i - 1]];
          if (state.index === i) state.index--; else if (state.index === i - 1) state.index++;
        }
        break;
    }
    persist(); renderAll();
  });
}

// Barra "Vaciar cola" (solo en la pestaña Cola y si hay canciones)
var currentTab = "home"; // var: se usa desde renderAll antes de esta línea
function updateQueueBar() {
  $("#queue-bar").classList.toggle("hidden", currentTab !== "queue" || !state.queue.length);
}
function clearQueue() {
  if (!state.queue.length) return;
  if (!confirm(`¿Eliminar las ${state.queue.length} canciones de la cola?`)) return;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  state.queue = [];
  state.index = -1;
  $("#seek").value = 0; $("#seek").max = 0;
  $("#t-cur").textContent = "0:00"; $("#t-dur").textContent = "0:00";
  setLoading(false);
  persist(); renderAll();
  setStatus("Cola vacía");
}
$("#btn-clear-queue").onclick = clearQueue;

// Al tocar una canción se empieza a preparar ya (antes de levantar el dedo)
for (const [id, mode] of [["#results", "results"], ["#queue", "queue"], ["#favs", "favs"], ["#pl-tracks", "pl"]]) {
  $(id).addEventListener("pointerdown", (e) => {
    if (e.target.closest(".actions")) return;
    const li = e.target.closest(".item");
    if (!li) return;
    const list = listFor(mode);
    const t = list[+li.dataset.i];
    if (t) prefetch(t.id, true);
  }, { passive: true });
}

// Pestañas
document.querySelectorAll(".tabs button").forEach((b) => b.onclick = (ev) => {
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  for (const id of ["home", "results", "queue", "favs", "lists"]) $("#" + id).classList.toggle("hidden", id !== b.dataset.tab);
  if (b.dataset.tab === "home") { renderHome(); loadHome(); }
  currentTab = b.dataset.tab; updateQueueBar(); renderArtistCard(); renderYt();
  document.body.dataset.tab = currentTab;
  $("main").scrollTop = 0;
  // «Buscar» sin nada buscado: el cursor va directo al buscador
  if (ev && ev.isTrusted && currentTab === "results" && !$("#q").value.trim() && !state.results.length && !yt.lists.length && !yt.open) setTimeout(() => $("#q").focus(), 0);
  // Al mirar la cola o los favoritos, se preparan sus canciones
  if (b.dataset.tab === "queue") prefetchMany(state.queue.slice(Math.max(0, state.index), state.index + 6).map((t) => t.id));
  if (b.dataset.tab === "favs") prefetchMany(state.favs.slice(0, 6).map((t) => t.id));
  if (b.dataset.tab === "lists") { const pl = openPlaylist(); if (pl) prefetchMany(pl.tracks.slice(0, 6).map((t) => t.id)); }
  setStatus(b.dataset.tab === "favs" && !state.favs.length ? "Aún no tienes favoritos." : "");
});

// Búsqueda
// ---------- Canciones / Vídeos ----------
function renderModes() {
  document.querySelectorAll(".modes .chip").forEach((c) => {
    const on = c.dataset.mode === state.mode;
    c.classList.toggle("on", on);
    c.setAttribute("aria-checked", on);
  });
}
document.querySelectorAll(".modes .chip").forEach((c) => c.onclick = () => {
  if (state.mode === c.dataset.mode) return;
  state.mode = c.dataset.mode; persist(); renderModes();
  yt.open = null; yt.lists = []; state.results = []; renderAll();
  if ($("#q").value.trim()) runSearch($("#q").value);
  else setStatus(state.mode === "playlists" ? "Busca playlists de YouTube por nombre, artista o estilo." : "");
});
renderModes();

// ---------- Compartir ----------
function youtubeId(text) {
  const m = text.match(/(?:youtu\.be\/|[?&]v=|\/shorts\/|\/embed\/|\/live\/)([A-Za-z0-9_-]{11})/);
  return m ? m[1] : null;
}
async function shareTrack(t) {
  if (!t) return;
  const url = `${SITE}/?v=${t.id}`;
  const text = `${t.title}${t.channel ? " – " + t.channel : ""}`;
  return shareLink({ title: t.title, text, url, label: "Compartir canción" });
}

// En móvil se usa el menú de compartir del sistema (WhatsApp, Mensajes…).
// En escritorio (Windows, Mac, Linux) ese menú falla o no sirve de mucho: se copia el enlace
// y se muestra en una ventana con botón «Copiar» por si el navegador no deja copiar solo.
async function shareLink({ title, text, url, label }) {
  if (IS_TOUCH && navigator.share) {
    try { await navigator.share({ title, text, url }); return; }
    catch (e) { if (e.name === "AbortError") return; } // cancelado por el usuario
  }
  let copied = false;
  try { await navigator.clipboard.writeText(url); copied = true; } catch {}
  openSheet(`
    <h2>${esc(label)}</h2>
    <div class="sheet-sub">${esc(text)}</div>
    <input id="share-url" class="share-url" type="text" readonly value="${esc(url)}">
    <div class="sheet-actions">
      <button class="text-btn" data-close>Cerrar</button>
      <button id="share-copy" class="text-btn accent">${copied ? "¡Copiado!" : "Copiar enlace"}</button>
    </div>`);
  const input = $("#share-url");
  input.onclick = () => input.select();
  setTimeout(() => input.select(), 30);
  $("#share-copy").onclick = async () => {
    input.select();
    let ok = false;
    try { await navigator.clipboard.writeText(url); ok = true; } catch { ok = document.execCommand && document.execCommand("copy"); }
    $("#share-copy").textContent = ok ? "¡Copiado!" : "Pulsa Ctrl+C";
  };
  if (copied) toast("Enlace copiado");
}
$("#btn-share").onclick = () => shareTrack(current());
$("#btn-addlist").onclick = () => { const t = current(); if (t) openAddToList(t); };

// Abre una canción compartida (enlace de Musicola con ?v=, o enlace de YouTube pegado)
async function openShared(id, autoplay) {
  setStatus("Cargando canción…");
  try {
    const r = await fetch(withToken(`/api/track/${id}`));
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const t = await r.json();
    let idx = state.queue.findIndex((x) => x.id === t.id);
    if (idx < 0) { idx = Math.max(0, state.index + 1); state.queue.splice(idx, 0, t); }
    if (autoplay) { playIndex(idx); setStatus(""); }
    else {
      // Sin un toque previo el navegador no deja reproducir: se deja preparada
      playIndex(idx, false); prefetch(t.id, true); renderAll();
      setStatus(`Pulsa ▶ para escuchar «${t.title}»`);
    }
  } catch (e) { setStatus("No se pudo abrir la canción: " + e.message); }
}

// Búsqueda: al pulsar Enter y también mientras escribes (como Spotify)
let searchSeq = 0;
async function runSearch(q, { typing = false } = {}) {
  q = q.trim(); if (!q) return;
  // ¿Han pegado un enlace de YouTube? Se abre esa canción directamente
  // ¿Un enlace de lista de Musicola? Se abre la lista
  if (MUSICOLA_LIST_RE.test(q)) { if (!typing) { $("#q").value = ""; $("#q").blur(); openSharedPlaylistCode(q); } return; }
  const linkId = youtubeId(q);
  const listId = ytListId(q);
  if (listId && !linkId) { if (!typing) { $("#q").value = ""; $("#q").blur(); openYtList({ id: listId }); } return; }
  if (linkId) { if (!typing) { $("#q").value = ""; openShared(linkId, true); } return; }
  if (!typing) { hideSuggest(); rememberSearch(q); }
  if (state.mode === "playlists") return searchYtLists(q, { typing });
  if (yt.open) { yt.open = null; state.results = []; }
  const seq = ++searchSeq; // si llega una búsqueda más nueva, esta se descarta
  if (!typing) { $("#q").blur(); state.results = []; renderAll(); }
  if (artistMix && artistMix.q !== q) { artistMix = null; renderArtistCard(); }
  if (currentTab !== "results") document.querySelector('.tabs button[data-tab="results"]').click();
  if (!state.results.length) setStatus("Buscando…");
  // ¿Es un artista? Se pregunta a la vez que la búsqueda (una petición rápida)
  const artistP = artistMix && artistMix.q === q ? Promise.resolve(artistMix) : findArtist(q);
  try {
    const r = await fetch(withToken(`/api/search?q=${encodeURIComponent(q)}&mode=${state.mode}`));
    if (seq !== searchSeq) return;
    if (r.status === 401) {
      // Servidor protegido: pide la contraseña una vez y la recuerda en este navegador
      const t = prompt("Contraseña de Musicola:");
      if (t) { localStorage.setItem("token", t.trim()); location.reload(); }
      setStatus("Hace falta la contraseña."); return;
    }
    if (!r.ok) throw new Error((await r.json()).detail || r.status);
    const results = await r.json();
    if (seq !== searchSeq) return;
    // El mix del artista sale como primer resultado, a la vez que los demás (sin que nada salte
    // de sitio después): se espera a la respuesta del artista como mucho 1,2 s más.
    const artist = await Promise.race([artistP, new Promise((res) => setTimeout(() => res(undefined), 1200))]);
    if (seq !== searchSeq) return;
    state.results = results;
    if (artist === undefined) artistP.then((a) => { if (seq === searchSeq && !state.results.length) setArtistMix(a); });
    else setArtistMix(artist);
    // Como Spotify: el servidor prepara los primeros segundos de TODOS los resultados, de arriba abajo
    // Los 6 primeros (con más, YouTube nos toma por bot). Si se está escribiendo, solo cuando
    // los resultados llevan 1,5 s sin cambiar, para no precargar cada letra.
    const ids = state.results.slice(0, 6).map((t) => t.id);
    if (typing) setTimeout(() => { if (seq === searchSeq) prefetchMany(ids); }, 1500);
    else prefetchMany(ids);
    setStatus(state.results.length ? "" : "Sin resultados.");
  } catch (err) { if (seq === searchSeq) setStatus("Error: " + err.message); }
  renderAll();
}
$("#search-form").addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(typingTimer); runSearch($("#q").value); });
let typingTimer = null;
$("#q").addEventListener("input", () => {
  clearTimeout(typingTimer);
  const q = $("#q").value.trim();
  // Buscador vacío (o casi): el mix del artista buscado antes deja de mostrarse
  if (q.length < 3 && artistMix) { artistMix = null; renderArtistCard(); }
  if (q.length < 3) return;
  typingTimer = setTimeout(() => runSearch(q, { typing: true }), 450);
});

// ---------- Volumen ----------
const volume = { level: load("volume", 1), muted: load("muted", false) };
// En móvil (pantalla táctil) no hay barra de volumen: manda el volumen del teléfono
const IS_TOUCH = matchMedia("(hover: none) and (pointer: coarse)").matches;
function applyVolume() {
  if (IS_TOUCH) { audio.volume = 1; audio.muted = false; return; }
  audio.volume = volume.level;
  audio.muted = volume.muted || volume.level === 0;
  const shown = audio.muted ? 0 : volume.level;
  const slider = $("#volume");
  slider.value = Math.round(shown * 100);
  slider.style.setProperty("--fill", `${shown * 100}%`);
  $("#btn-mute").innerHTML = icon(audio.muted ? "volOff" : volume.level < 0.5 ? "volDown" : "volUp");
  $("#btn-mute").title = audio.muted ? "Activar sonido (M)" : "Silenciar (M)";
  save("volume", volume.level); save("muted", volume.muted);
}
function setVolume(v) {
  volume.level = Math.min(1, Math.max(0, v));
  volume.muted = false;
  applyVolume();
}
$("#volume").addEventListener("input", (e) => setVolume(e.target.value / 100));
$("#volume").addEventListener("wheel", (e) => { e.preventDefault(); setVolume(volume.level + (e.deltaY < 0 ? 0.05 : -0.05)); }, { passive: false });
$("#btn-mute").onclick = () => {
  if (volume.level === 0) { volume.level = 0.5; volume.muted = false; }
  else volume.muted = !volume.muted;
  applyVolume();
};
applyVolume();

// Atajos de teclado
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return;
  if (e.code === "Space") { e.preventDefault(); togglePlay(); }
  else if (e.key === "ArrowRight") audio.currentTime += 10;
  else if (e.key === "ArrowLeft") audio.currentTime -= 10;
  else if (e.key === "ArrowUp") { e.preventDefault(); setVolume(volume.level + 0.05); }
  else if (e.key === "ArrowDown") { e.preventDefault(); setVolume(volume.level - 0.05); }
  else if (e.key === "m" || e.key === "M") $("#btn-mute").click();
  else if (e.key === "n") next();
  else if (e.key === "p") prev();
  else if (e.key === "/") { e.preventDefault(); $("#q").focus(); }
});

// Prepara en el servidor la canción actual y las siguientes (al abrir la web y al volver a
// ella: iOS pausa las páginas en segundo plano). Así, al pulsar ▶ empieza al instante.
function warmCurrent() {
  const t = current();
  if (t) prefetch(t.id, true);
  prefetchNext();
  if (state.results.length) setTimeout(() => prefetchMany(state.results.slice(0, 6).map((r) => r.id)), 1500);
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && audio.paused) warmCurrent();
});

// ---------- Seguir donde ibas ----------
// En el iPhone, al tocar el reproductor de la pantalla de bloqueo, iOS a veces abre la web desde
// cero. Se guarda la canción, el segundo y si estaba sonando, y al abrir se sigue desde ahí.
let pendingResume = null; // {id, t}
function savePosition() {
  const t = current();
  if (!t || pendingResume) return; // aún no se ha recuperado la posición guardada
  save("pos", { id: t.id, t: Math.floor(audio.currentTime || 0), playing: !audio.paused, at: Date.now() });
}
let lastPosSave = 0;
audio.addEventListener("timeupdate", () => {
  if (Date.now() - lastPosSave > 3000) { lastPosSave = Date.now(); savePosition(); }
});
for (const ev of ["pause", "playing"]) audio.addEventListener(ev, savePosition);
addEventListener("pagehide", savePosition);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") savePosition(); });
audio.addEventListener("loadedmetadata", () => {
  const p = pendingResume;
  if (!p || !current() || current().id !== p.id) return;
  pendingResume = null;
  if (p.t > 2 && p.t < (audio.duration || Infinity) - 3) { try { audio.currentTime = p.t; } catch {} }
});
// ¿Sigue abierta otra copia de la web y sonando? (para no poner la música dos veces)
const IS_STANDALONE_APP = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
const peers = "BroadcastChannel" in window ? new BroadcastChannel("musicola") : null;
if (peers) peers.onmessage = (e) => { if (e.data === "¿suena?" && !audio.paused) peers.postMessage("suena"); };
function otherCopyPlaying() {
  return new Promise((res) => {
    if (!peers) return res(false);
    const on = (e) => { if (e.data === "suena") { peers.removeEventListener("message", on); res(true); } };
    peers.addEventListener("message", on);
    peers.postMessage("¿suena?");
    setTimeout(() => { peers.removeEventListener("message", on); res(false); }, 300);
  });
}

// Diagnóstico (/debug): ¿iOS abre una copia nueva de la web o vuelve a la que estaba sonando?
const INSTANCE = Math.random().toString(36).slice(2, 7);
function logEvent(evento, extra = {}) {
  const body = JSON.stringify({ cancion: current() ? current().title.slice(0, 40) : "", motor: `copia ${INSTANCE}`, evento, ...extra });
  fetch(withToken("/api/debug/client"), { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => {});
}
otherCopyPlaying().then((busy) => logEvent("web abierta", {
  otra_copia_sonando: busy ? "sí" : "no", modo: IS_STANDALONE_APP ? "app de inicio" : "navegador",
  segundos_desde_ultimo_guardado: (() => { const p = load("pos", null); return p ? Math.round((Date.now() - p.at) / 1000) : ""; })(),
}));
document.addEventListener("visibilitychange", () => {
  logEvent(document.visibilityState === "visible" ? "vuelve a primer plano" : "pasa a segundo plano", { sonando: audio.paused ? "no" : "sí" });
});

// Arranque: restaura la última canción donde iba
if (current()) {
  const pos = load("pos", null);
  const same = pos && pos.id === current().id;
  if (same && pos.t > 2) {
    pendingResume = { id: pos.id, t: pos.t };
    $("#t-cur").textContent = fmt(pos.t);
  }
  playIndex(state.index, false);
  warmCurrent();
  // Estaba sonando hace poco: se reanuda sola (si iOS lo permite; si no, basta con tocar ▶)
  if (same && pos.playing && Date.now() - pos.at < 15 * 60 * 1000) {
    otherCopyPlaying().then((busy) => {
      if (busy || !audio.paused || !current() || current().id !== pos.id) return;
      playIndex(state.index);
      audio.play().catch(() => { setLoading(false); setStatus("Toca ▶ para seguir donde lo dejaste"); });
    });
  }
}
{
  const sharedId = SHARED_ID;
  if (sharedId && /^[\w-]{11}$/.test(sharedId)) {
    history.replaceState(null, "", "/");
    openShared(sharedId, false);
  }
}
renderAll();
setStatus("");
// Lista compartida (#list=…): se abre al cargar (se define al final del archivo)
setTimeout(() => openSharedPlaylistFromHash(), 0);

if ("serviceWorker" in navigator && !EXT) navigator.serviceWorker.register("/sw.js").catch(() => {});

// ---------- Listas de reproducción ----------
// Se guardan en este navegador (localStorage), como los favoritos.
var openListId = null; // lista abierta en la pestaña «Listas» (null = índice)
function openPlaylist() { return state.playlists.find((p) => p.id === openListId) || null; }
function plById(id) { return state.playlists.find((p) => p.id === id); }
function nCanciones(n) { return `${n} ${n === 1 ? "canción" : "canciones"}`; }

function toast(text) {
  const el = $("#toast");
  el.textContent = text; el.classList.add("show");
  clearTimeout(toast.t); toast.t = setTimeout(() => el.classList.remove("show"), 2200);
}

function createPlaylist(name, first) {
  const pl = { id: "p" + Date.now().toString(36), name: name.trim(), tracks: first ? [first] : [] };
  state.playlists.unshift(pl);
  persist(); renderAll();
  toast(first ? `Añadida a «${pl.name}»` : `Lista «${pl.name}» creada`);
  return pl;
}
function addToPlaylist(id, t) {
  const pl = plById(id); if (!pl) return;
  if (pl.tracks.some((x) => x.id === t.id)) return toast(`Ya está en «${pl.name}»`);
  const { fromRadio, ...clean } = t;
  pl.tracks.push(clean);
  persist(); renderAll(); toast(`Añadida a «${pl.name}»`);
}
function playPlaylist(pl, start = 0, shuffled = false) {
  if (!pl || !pl.tracks.length) return;
  let list = [...pl.tracks];
  if (shuffled) { for (let i = list.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; } start = 0; }
  state.queue = list; playIndex(start);
}

function renderPlaylists() {
  const pl = openPlaylist();
  $("#pl-index").classList.toggle("hidden", !!pl);
  $("#pl-detail").classList.toggle("hidden", !pl);
  if (pl) {
    $("#pl-name").textContent = pl.name;
    $("#pl-count").textContent = nCanciones(pl.tracks.length);
    renderList($("#pl-tracks"), pl.tracks, "pl");
    $("#pl-empty").classList.toggle("hidden", pl.tracks.length > 0);
    return;
  }
  $("#pl-list").innerHTML = state.playlists.map((p) => `
    <li class="item pl-item" data-id="${esc(p.id)}">
      <div class="pl-cover" data-act="open">${p.tracks[0] ? `<img src="${esc(p.tracks[0].thumb)}" alt="" loading="lazy">` : icon("list")}</div>
      <div class="meta" data-act="open"><div class="title">${esc(p.name)}</div><div class="sub">${nCanciones(p.tracks.length)}</div></div>
      <div class="actions"><button data-act="playlist" title="Reproducir">${icon("play")}</button></div>
    </li>`).join("");
  $("#pl-none").classList.toggle("hidden", state.playlists.length > 0);
}

$("#pl-list").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-act]"); const li = e.target.closest(".pl-item");
  if (!btn || !li) return;
  const pl = plById(li.dataset.id);
  if (btn.dataset.act === "playlist") return playPlaylist(pl);
  openListId = pl.id; renderAll();
  prefetchMany(pl.tracks.slice(0, 6).map((t) => t.id));
  $("main").scrollTop = 0;
});
$("#pl-back").onclick = () => { openListId = null; renderAll(); };
$("#pl-play").onclick = () => playPlaylist(openPlaylist());
$("#pl-shuffle").onclick = () => playPlaylist(openPlaylist(), 0, true);
$("#pl-new").onclick = () => askName("Nueva lista", "", "Crear", (name) => { openListId = createPlaylist(name).id; renderAll(); });
$("#pl-rename").onclick = () => {
  const pl = openPlaylist();
  askName("Renombrar lista", pl.name, "Guardar", (name) => { pl.name = name.trim(); persist(); renderAll(); });
};
$("#pl-share").onclick = () => sharePlaylist(openPlaylist());
$("#pl-delete").onclick = () => {
  const pl = openPlaylist();
  if (!confirm(`¿Eliminar la lista «${pl.name}»?`)) return;
  state.playlists = state.playlists.filter((p) => p.id !== pl.id);
  openListId = null; persist(); renderAll(); toast("Lista eliminada");
};

// ---------- Menú ⋮ de cada canción ----------
function closeMenu() { $("#menu").classList.add("hidden"); }
function openTrackMenu(anchor, t, mode) {
  const m = $("#menu");
  const items = [["radio", "Iniciar radio", "radio"]];
  if (mode !== "queue") items.push(["next", "Reproducir después", "playNext"], ["add", "Añadir a la cola", "add"]);
  if (mode === "queue" || mode === "pl") items.push(["fav", isFav(t.id) ? "Quitar de favoritos" : "Añadir a favoritos", isFav(t.id) ? "fav" : "favOff"]);
  items.push(["list", "Añadir a una lista…", "listAdd"], ["share", "Compartir", "share"]);
  m.innerHTML = items.map(([a, label, ic]) => `<button data-m="${a}">${icon(ic)}<span>${label}</span></button>`).join("");
  m.onclick = (e) => {
    const b = e.target.closest("[data-m]"); if (!b) return;
    closeMenu();
    switch (b.dataset.m) {
      case "radio": return startRadio(t);
      case "next": state.queue.splice(state.index + 1, 0, t); toast("Sonará después"); break;
      case "add": state.queue.push(t); toast("Añadida a la cola"); break;
      case "fav": return toggleFav(t);
      case "list": return openAddToList(t);
      case "share": return shareTrack(t);
    }
    persist(); renderAll();
  };
  m.classList.remove("hidden");
  const r = anchor.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(r.right - w, innerWidth - w - 8)) + "px";
  m.style.top = (r.bottom + h + 8 < innerHeight ? r.bottom + 4 : Math.max(8, r.top - h - 4)) + "px";
}
document.addEventListener("pointerdown", (e) => {
  if (!$("#menu").classList.contains("hidden") && !e.target.closest("#menu") && !e.target.closest('[data-act="more"]')) closeMenu();
});
$("main").addEventListener("scroll", closeMenu, { passive: true });
addEventListener("resize", closeMenu);

// ---------- Ventanas: elegir lista / escribir nombre ----------
function openSheet(html) {
  $("#sheet-body").innerHTML = html;
  $("#sheet").classList.remove("hidden");
}
function closeSheet() { $("#sheet").classList.add("hidden"); $("#sheet-body").innerHTML = ""; }
$("#sheet").addEventListener("click", (e) => { if (e.target.id === "sheet" || e.target.closest("[data-close]")) closeSheet(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeSheet(); closeMenu(); } });

function askName(title, initial, confirmLabel, onOk) {
  openSheet(`
    <h2>${esc(title)}</h2>
    <form id="name-form" autocomplete="off">
      <input id="name-input" type="text" maxlength="80" placeholder="Nombre de la lista" value="${esc(initial)}" enterkeyhint="done">
      <div class="sheet-actions">
        <button type="button" class="text-btn" data-close>Cancelar</button>
        <button type="submit" class="text-btn accent">${esc(confirmLabel)}</button>
      </div>
    </form>`);
  const input = $("#name-input");
  setTimeout(() => { input.focus(); input.select(); }, 30);
  $("#name-form").onsubmit = (e) => {
    e.preventDefault();
    const v = input.value.trim(); if (!v) return input.focus();
    closeSheet(); onOk(v);
  };
}

function openAddToList(t) {
  if (!state.playlists.length) return askName("Nueva lista", "", "Crear y añadir", (name) => createPlaylist(name, t));
  openSheet(`
    <h2>Añadir a una lista</h2>
    <div class="sheet-sub">${esc(t.title)}</div>
    <ul class="sheet-list">
      <li><button data-new>${icon("add")}<span class="accent">Nueva lista…</span></button></li>
      ${state.playlists.map((p) => `
        <li><button data-pl="${esc(p.id)}">${icon("list")}
          <span class="grow"><span class="title">${esc(p.name)}</span><span class="sub">${nCanciones(p.tracks.length)}</span></span>
          ${p.tracks.some((x) => x.id === t.id) ? `<span class="accent" title="Ya está">${icon("check")}</span>` : ""}
        </button></li>`).join("")}
    </ul>
    <div class="sheet-actions"><button class="text-btn" data-close>Cerrar</button></div>`);
  $("#sheet-body").onclick = (e) => {
    if (e.target.closest("[data-new]")) return askName("Nueva lista", "", "Crear y añadir", (name) => createPlaylist(name, t));
    const b = e.target.closest("[data-pl]");
    if (b) { closeSheet(); addToPlaylist(b.dataset.pl, t); }
  };
}
renderAll();

// ---------- Compartir listas ----------
// La lista viaja dentro del propio enlace (#list=…), comprimida: no se guarda nada en el servidor
// y el enlace funciona aunque el servidor se reinicie.
const b64url = (bytes) => { let s = ""; for (const b of bytes) s += String.fromCharCode(b); return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); };
const unb64url = (str) => Uint8Array.from(atob(str.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
async function pipeBytes(bytes, stream) {
  return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer());
}
async function encodePlaylist(pl) {
  const data = JSON.stringify({ n: pl.name, t: pl.tracks.map((t) => [t.id, t.title, t.channel || "", Math.round(t.duration || 0)]) });
  const bytes = new TextEncoder().encode(data);
  if (typeof CompressionStream === "function") {
    try { return "z" + b64url(await pipeBytes(bytes, new CompressionStream("deflate-raw"))); } catch {}
  }
  return "j" + b64url(bytes);
}
async function decodePlaylist(code) {
  let bytes = unb64url(code.slice(1));
  if (code[0] === "z") bytes = await pipeBytes(bytes, new DecompressionStream("deflate-raw"));
  const d = JSON.parse(new TextDecoder().decode(bytes));
  const tracks = (d.t || []).filter((x) => Array.isArray(x) && /^[\w-]{11}$/.test(x[0])).map(([id, title, channel, duration]) =>
    ({ id, title: String(title || ""), channel: String(channel || ""), duration: +duration || 0, thumb: `https://i.ytimg.com/vi/${id}/mqdefault.jpg` }));
  return { name: String(d.n || "Lista compartida").slice(0, 80), tracks };
}

async function sharePlaylist(pl) {
  if (!pl) return;
  if (!pl.tracks.length) return toast("La lista está vacía");
  // ?list= (no #list=): así WhatsApp, Telegram… ven la lista y muestran portada y nombre
  const url = `${SITE}/?list=${await encodePlaylist(pl)}`;
  const text = `Lista «${pl.name}» · ${nCanciones(pl.tracks.length)}`;
  return shareLink({ title: pl.name, text, url, label: "Compartir lista" });
}

// iPhone/iPad: Safari y la app de la pantalla de inicio guardan los datos por separado,
// y iOS siempre abre los enlaces en Safari. Ahí se ofrece copiar el enlace para pegarlo en la app.
const IS_STANDALONE = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
const IOS_BROWSER = /iPhone|iPad|iPod/.test(navigator.userAgent) && !IS_STANDALONE;

async function openSharedPlaylistFromHash() {
  const fromQuery = new URLSearchParams(location.search).get("list");
  if (fromQuery && /^[zj][\w-]+$/.test(fromQuery)) {
    history.replaceState(null, "", location.pathname);
    return openSharedPlaylistCode("#list=" + fromQuery);
  }
  const m = location.hash.match(/^#list=([zj][\w-]+)$/);
  if (!m) return;
  history.replaceState(null, "", location.pathname + location.search);
  return openSharedPlaylistCode(m[0]);
}

async function openSharedPlaylistCode(text) {
  const m = String(text).match(/[#?&]list=([zj][\w-]{20,})/);
  if (!m) return toast("Ese enlace no es de una lista de Musicola");
  let shared;
  try { shared = await decodePlaylist(m[1]); } catch { return toast("El enlace de la lista no es válido"); }
  if (!shared.tracks.length) return toast("La lista compartida está vacía");
  const preview = shared.tracks.slice(0, 5).map((t) => `<li><span class="title">${esc(t.title)}</span><span class="sub">${esc(t.channel)}</span></li>`).join("");
  openSheet(`
    <h2>Lista compartida</h2>
    <div class="sheet-sub">«${esc(shared.name)}» · ${nCanciones(shared.tracks.length)}</div>
    <ul class="shared-preview">${preview}${shared.tracks.length > 5 ? `<li class="sub">y ${shared.tracks.length - 5} más…</li>` : ""}</ul>
    ${IOS_BROWSER ? `<div class="ios-hint">
      <b>¿Usas Musicola desde la pantalla de inicio?</b> El iPhone abre los enlaces en Safari, que no comparte las listas con la app.
      Copia el enlace, abre Musicola y en <b>Listas</b> pulsa <b>Pegar lista</b>.
      <button class="text-btn accent" data-copylink>Copiar enlace para la app</button>
    </div>` : ""}
    <div class="sheet-actions">
      <button class="text-btn" data-close>Cerrar</button>
      <button class="text-btn" data-sh="play">Reproducir</button>
      <button class="text-btn accent" data-sh="save">Guardar lista</button>
    </div>`);
  prefetchMany(shared.tracks.slice(0, 3).map((t) => t.id));
  const link = `${SITE}/?list=${m[1]}`;
  $("#sheet-body").onclick = async (e) => {
    const c = e.target.closest("[data-copylink]");
    if (c) {
      try { await navigator.clipboard.writeText(link); c.textContent = "¡Copiado! Ahora abre Musicola"; }
      catch { prompt("Copia este enlace:", link); }
      return;
    }
    const b = e.target.closest("[data-sh]"); if (!b) return;
    closeSheet();
    if (b.dataset.sh === "play") return playPlaylist(shared);
    const exists = state.playlists.some((p) => p.name === shared.name);
    const pl = { id: "p" + Date.now().toString(36), name: exists ? `${shared.name} (compartida)` : shared.name, tracks: shared.tracks };
    state.playlists.unshift(pl);
    openListId = pl.id; persist(); renderAll();
    document.querySelector('.tabs button[data-tab="lists"]').click();
    toast(`Lista «${pl.name}» guardada`);
  };
}
addEventListener("hashchange", openSharedPlaylistFromHash);

// «Pegar lista»: lee el enlace del portapapeles (iOS muestra el botón «Pegar» para permitirlo)
async function pastePlaylist() {
  let text = "";
  try { text = await navigator.clipboard.readText(); } catch {}
  if (MUSICOLA_LIST_RE.test(text)) return openSharedPlaylistCode(text);
  askName("Pegar lista", "", "Abrir", (v) => openSharedPlaylistCode(v));
  const input = $("#name-input");
  if (input) { input.removeAttribute("maxlength"); input.placeholder = "Pega aquí el enlace de la lista"; input.value = ""; }
}
$("#pl-paste").onclick = pastePlaylist;

// ---------- Mix de un artista ----------
// Si lo buscado es un artista, el primer resultado es «Mix de <artista>»: sus canciones en
// el orden de su lista. El servidor las va preparando nada más encontrar al artista; la web las pide
// en cuanto se ve la tarjeta, así al tocarla ya están.
let artistMix = null; // {q, id, artist, thumb, count, tracksP}
async function findArtist(q) {
  try {
    const r = await fetch(withToken(`/api/artist?q=${encodeURIComponent(q)}`));
    const d = r.ok ? await r.json() : null;
    return d && d.id ? { q, ...d } : null;
  } catch { return null; }
}
function mixTracks(m) {
  return fetch(withToken(`/api/artist/mix?id=${encodeURIComponent(m.id)}&name=${encodeURIComponent(m.artist)}`))
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`error ${r.status}`))))
    .then((d) => (d.tracks || []));
}
function setArtistMix(a) {
  artistMix = a || null;
  if (artistMix && !artistMix.tracksP) {
    const m = artistMix;
    m.tracksP = mixTracks(m);
    m.tracksP.then((t) => { if (artistMix === m) { m.count = t.length; renderArtistCard(); } }, () => { m.tracksP = null; });
  }
  renderArtistCard();
}
function renderArtistCard() {
  const el = $("#artist-card");
  const show = !!artistMix && currentTab === "results";
  el.classList.toggle("hidden", !show);
  if (!show) return;
  const m = artistMix;
  el.innerHTML = `
    <div class="artist-photo">${m.thumb ? `<img src="${esc(m.thumb)}" alt="" referrerpolicy="no-referrer">` : icon("radio")}</div>
    <div class="meta"><div class="title">Mix de ${esc(m.artist)}</div><div class="sub">${m.count ? `${m.count} canciones` : "Sus canciones"}</div></div>
    <button class="artist-play" title="Reproducir el mix">${m.loading ? '<span class="spinner"></span>' : icon("play")}</button>`;
  el.onclick = () => playArtistMix();
}
async function playArtistMix() {
  const m = artistMix;
  if (!m || m.loading) return;
  m.loading = true; renderArtistCard();
  let tracks = [];
  try {
    if (!m.tracksP) m.tracksP = mixTracks(m);
    tracks = await m.tracksP;
  } catch {}
  m.loading = false; renderArtistCard();
  if (!tracks.length) return toast(`No se pudo preparar el mix de ${m.artist}`);
  if (!tracks.length) m.tracksP = null;
  state.radio = false;
  state.shuffle = false; // el mix suena en orden
  shuffleNext = null;
  persist(); renderAll();
  state.queue = tracks.map((t) => ({ ...t }));
  playIndex(0);
  toast(`Mix de ${m.artist}: ${tracks.length} canciones`);
}

// ---------- Playlists de YouTube ----------
// Modo «Playlists»: se buscan listas de YouTube; al tocar una se ven sus canciones y se puede
// reproducir entera, en aleatorio o guardarla en «Listas». También vale pegar el enlace de una.
var yt = { lists: [], open: null, q: "" }; // open = {id, title, author, tracks}  (var: renderAll la usa antes de esta línea)
function ytListId(text) {
  const m = String(text).match(/[?&]list=([A-Za-z0-9_-]{10,64})/);
  return m ? m[1] : null;
}
function ytSub(p) {
  const bits = [p.author, p.count ? `${p.count} ${p.count === 1 ? "vídeo" : "vídeos"}` : ""].filter(Boolean);
  return bits.join(" · ");
}
function renderYt() {
  if (!yt) return;
  const onResults = currentTab === "results";
  const showLists = onResults && state.mode === "playlists" && !yt.open;
  $("#ytlists").classList.toggle("hidden", !showLists);
  $("#ytpl-head").classList.toggle("hidden", !(onResults && yt.open));
  $("#results").classList.toggle("hidden", !onResults || showLists);
  if (showLists) {
    $("#ytlists").innerHTML = yt.lists.map((p, i) => `
      <li class="item pl-item" data-i="${i}">
        <div class="pl-cover" data-act="open">${p.thumb ? `<img src="${esc(p.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : icon("list")}</div>
        <div class="meta" data-act="open"><div class="title">${esc(p.title)}</div><div class="sub">${esc(ytSub(p))}</div></div>
        <div class="actions"><button data-act="play" title="Reproducir">${p.loading ? '<span class="spinner"></span>' : icon("play")}</button></div>
      </li>`).join("");
  }
  if (yt.open) {
    $("#ytpl-name").textContent = yt.open.title || "Playlist de YouTube";
    $("#ytpl-count").textContent = [yt.open.author, nCanciones(yt.open.tracks.length)].filter(Boolean).join(" · ");
  }
}
$("#ytpl-back").innerHTML = icon("back");
$("#ytpl-shuffle").innerHTML = icon("shuffle");
$("#ytpl-play").innerHTML = icon("play");
$("#ytpl-save").innerHTML = icon("listAdd");

let ytSeq = 0;
async function searchYtLists(q, { typing = false } = {}) {
  const seq = ++ytSeq;
  if (artistMix) { artistMix = null; renderArtistCard(); }
  if (currentTab !== "results") document.querySelector('.tabs button[data-tab="results"]').click();
  if (!typing) $("#q").blur();
  yt.open = null; state.results = [];
  if (!yt.lists.length || !typing) { yt.lists = []; setStatus("Buscando playlists…"); }
  renderAll();
  try {
    const r = await fetch(withToken(`/api/playlists?q=${encodeURIComponent(q)}`));
    if (seq !== ytSeq) return;
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const lists = await r.json();
    if (seq !== ytSeq || state.mode !== "playlists") return;
    yt.lists = lists; yt.q = q;
    setStatus(lists.length ? "" : "No se encontraron playlists.");
  } catch (e) { if (seq === ytSeq) setStatus("Error: " + e.message); }
  renderAll();
}

const ytCache = new Map(); // id → lista ya cargada
function loadYtList(p) {
  // Se guarda la promesa: si se toca (pointerdown) y luego se suelta (click), una sola petición
  if (ytCache.has(p.id)) return Promise.resolve(ytCache.get(p.id));
  const go = (async () => {
    const r = await fetch(withToken(`/api/playlist/${encodeURIComponent(p.id)}`));
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `error ${r.status}`);
    const d = await r.json();
    return { id: p.id, title: d.title || p.title || "", author: d.author || p.author || "", tracks: d.tracks || [] };
  })();
  ytCache.set(p.id, go);
  go.then((list) => ytCache.set(p.id, list), () => ytCache.delete(p.id));
  return go;
}
async function openYtList(p, { play = false, from = null } = {}) {
  if (!play) yt.from = from;
  if (!play && currentTab !== "results") document.querySelector('.tabs button[data-tab="results"]').click();
  p.loading = true; renderYt();
  if (!play) setStatus("Abriendo playlist…");
  try {
    const list = await loadYtList(p);
    if (!list.tracks.length) throw new Error("la lista está vacía");
    if (play) { playPlaylist(list); toast(`${list.title || "Playlist"}: ${nCanciones(list.tracks.length)}`); }
    else {
      yt.open = list; state.results = list.tracks;
      prefetchMany(list.tracks.slice(0, 6).map((t) => t.id));
      $("main").scrollTop = 0;
    }
    setStatus("");
  } catch (e) { setStatus("No se pudo abrir la playlist: " + e.message); }
  p.loading = false; renderAll();
}
$("#ytlists").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-act]"); const li = e.target.closest(".pl-item");
  if (!btn || !li) return;
  const p = yt.lists[+li.dataset.i]; if (!p || p.loading) return;
  openYtList(p, { play: btn.dataset.act === "play" });
});
// Al tocar una playlist se empieza a cargar ya (antes de levantar el dedo)
$("#ytlists").addEventListener("pointerdown", (e) => {
  const li = e.target.closest(".pl-item"); const p = li && yt.lists[+li.dataset.i];
  if (p && !ytCache.has(p.id)) loadYtList(p).catch(() => {});
}, { passive: true });
$("#ytpl-back").onclick = () => {
  const fromHome = yt.from === "home";
  yt.open = null; yt.from = null; state.results = []; renderAll();
  if (fromHome) return document.querySelector('.tabs button[data-tab="home"]').click();
  if (state.mode !== "playlists") setStatus("");
};
$("#ytpl-play").onclick = () => playPlaylist(yt.open);
$("#ytpl-shuffle").onclick = () => playPlaylist(yt.open, 0, true);
$("#ytpl-save").onclick = () => {
  const l = yt.open; if (!l) return;
  const name = (l.title || "Playlist de YouTube").slice(0, 80);
  askName("Guardar en mis listas", name, "Guardar", (n) => {
    const pl = { id: "p" + Date.now().toString(36), name: n.trim(), tracks: l.tracks.map((t) => ({ ...t })) };
    state.playlists.unshift(pl);
    persist(); renderAll(); toast(`Lista «${pl.name}» guardada`);
  });
};

// ---------- Búsqueda por voz ----------
// Reconocimiento de voz del navegador (Chrome, Edge, Safari…). Si no lo tiene, el botón no sale.
(function setupVoice() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = $("#btn-voice");
  if (!SR || !btn) return;
  btn.innerHTML = icon("mic");
  btn.classList.remove("hidden");
  $("#search-form").classList.add("has-voice");
  let rec = null, finalText = "";
  const stop = () => { btn.classList.remove("listening"); $("#q").placeholder = "Buscar canción, artista…"; };
  btn.onclick = () => {
    if (rec) { rec.stop(); return; } // segundo toque: deja de escuchar
    try { rec = new SR(); } catch { return toast("Este navegador no permite buscar con la voz"); }
    rec.lang = "es-ES";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;
    finalText = "";
    clearTimeout(typingTimer);
    rec.onstart = () => { btn.classList.add("listening"); $("#q").value = ""; $("#q").placeholder = "Te escucho…"; };
    rec.onresult = (e) => {
      let text = "";
      for (let i = 0; i < e.results.length; i++) text += e.results[i][0].transcript;
      $("#q").value = text;
      if (e.results[e.results.length - 1].isFinal) finalText = text.trim();
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") toast("Permite el micrófono para buscar con la voz");
      else if (e.error === "no-speech") toast("No te he oído. Prueba otra vez");
      else if (e.error !== "aborted") toast("No se pudo usar el micrófono");
    };
    rec.onend = () => {
      rec = null; stop();
      const q = (finalText || $("#q").value).trim();
      if (q) { $("#q").value = q; runSearch(q); }
    };
    try { rec.start(); } catch { rec = null; stop(); toast("No se pudo usar el micrófono"); }
  };
})();

// ---------- Inicio ----------
// Lo primero que se ve: seguir escuchando, mixes de tus artistas, radio de tus favoritas,
// éxitos y novedades de YouTube Music y tus listas.
var MUSICOLA_LIST_RE = /[#?&]list=[zj][\w-]{20,}/;
function mainArtist(ch) {
  let s = String(ch || "").replace(/\s*-\s*Topic$/i, "").replace(/VEVO$/i, "").replace(/\s+(Official|Oficial)$/i, "").trim();
  s = s.split(/\s*(?:,|&|\sfeat\.?\s|\sft\.?\s|\sx\s)\s*/i)[0].trim();
  return s.length >= 2 ? s : "";
}
function noteListen(t) {
  const { fromRadio, ...clean } = t;
  state.history = [clean, ...state.history.filter((x) => x.id !== t.id)].slice(0, 100);
  const name = mainArtist(t.channel);
  if (name) {
    const k = name.toLowerCase();
    const a = state.artistStats[k] || { name, n: 0 };
    state.artistStats[k] = { ...a, name, n: a.n + 1, last: Date.now(), thumb: t.thumb };
    const keys = Object.keys(state.artistStats);
    if (keys.length > 300) { // se olvidan los menos escuchados
      keys.sort((x, y) => state.artistStats[x].n - state.artistStats[y].n).slice(0, keys.length - 300).forEach((x) => delete state.artistStats[x]);
    }
  }
  if (currentTab === "home") renderHome();
}
function topArtists(n = 8) {
  const score = {};
  const now = Date.now();
  for (const [k, a] of Object.entries(state.artistStats)) {
    const days = (now - (a.last || 0)) / 864e5;
    score[k] = { name: a.name, thumb: a.thumb, v: a.n * Math.pow(0.5, days / 30) }; // pesa más lo reciente
  }
  for (const f of state.favs) {
    const name = mainArtist(f.channel); if (!name) continue;
    const k = name.toLowerCase();
    score[k] = score[k] || { name, thumb: f.thumb, v: 0 };
    score[k].v += 2;
  }
  return Object.values(score).filter((a) => a.v > 0).sort((a, b) => b.v - a.v).slice(0, n);
}
const artistInfo = load("artistInfo", {}); // nombre → {id, artist, thumb} (o {none:1})
async function infoFor(name) {
  const k = name.toLowerCase();
  if (artistInfo[k]) return artistInfo[k].none ? null : artistInfo[k];
  const a = await findArtist(name);
  artistInfo[k] = a ? { id: a.id, artist: a.artist, thumb: a.thumb } : { none: 1, at: Date.now() };
  save("artistInfo", artistInfo);
  return a;
}
let homeData = null, homeAt = 0, homeLoading = false;
async function loadHome(force = false) {
  if (homeLoading || (!force && homeData && Date.now() - homeAt < 3600e3)) return;
  homeLoading = true;
  try {
    const r = await fetch(withToken("/api/home"));
    if (r.ok) { homeData = await r.json(); homeAt = Date.now(); }
  } catch {}
  homeLoading = false;
  if (currentTab === "home") renderHome();
  // Fotos de tus artistas (una vez; se recuerdan)
  const missing = topArtists(8).filter((a) => !artistInfo[a.name.toLowerCase()]);
  if (missing.length) {
    await Promise.all(missing.map((a) => infoFor(a.name).catch(() => null)));
    if (currentTab === "home") renderHome();
  }
}
function hcard({ cls = "", img = "", ico = "list", t, s = "", attrs = "" }) {
  return `<button class="hcard ${cls}" ${attrs}><div class="cover">${img ? `<img src="${esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : icon(ico)}</div>
    <div class="t">${esc(t)}</div>${s ? `<div class="s">${esc(s)}</div>` : ""}</button>`;
}
function renderHome() {
  const el = $("#home"); if (!el) return;
  let html = "";
  const t = current();
  if (t) {
    html += `<div class="home-label">Seguir escuchando</div>
      <div class="home-card" data-h="queue"><img src="${esc(t.thumb)}" alt="" referrerpolicy="no-referrer">
        <div class="meta"><div class="title">${esc(t.title)}</div><div class="sub">${esc(t.channel)}${state.queue.length > 1 ? ` · ${state.index + 1} de ${state.queue.length} en la cola` : ""}</div></div>
        <button class="go" data-h="toggle" title="${audio.paused ? "Reproducir" : "Pausar"}">${icon(audio.paused ? "play" : "pause")}</button></div>`;
  }
  if (state.favs.length) {
    html += `<div class="home-card grad" data-h="favradio"><div class="ico">${icon("radio")}</div>
      <div class="meta"><div class="title">Radio de tus favoritas</div><div class="sub">Canciones parecidas a las que te gustan</div></div>
      <button class="go" data-h="favradio" title="Reproducir">${icon("play")}</button></div>`;
  }
  const seenArt = new Set();
  const arts = topArtists(10).filter((a) => { // sin repetir el mismo artista con dos nombres
    const info = artistInfo[a.name.toLowerCase()];
    const k = (info && info.id) || a.name.toLowerCase();
    if (seenArt.has(k)) return false;
    seenArt.add(k); return true;
  }).slice(0, 8);
  if (arts.length) {
    html += `<h3>Tus mixes</h3><div class="hrow">` + arts.map((a) => {
      const info = artistInfo[a.name.toLowerCase()];
      return hcard({ cls: "round", img: (info && info.thumb) || a.thumb, ico: "radio", t: `Mix de ${info && info.artist || a.name}`, s: "Sus canciones",
        attrs: `data-h="mix" data-name="${esc(a.name)}"` });
    }).join("") + `</div>`;
  }
  for (const [si, sh] of (homeData?.shelves || []).entries()) {
    html += `<h3>${esc(sh.title || "Para ti")}</h3><div class="hrow">` + sh.items.map((p, i) =>
      hcard({ img: p.thumb, t: p.title, s: p.sub, attrs: `data-h="yt" data-s="${si}" data-i="${i}"` })).join("") + `</div>`;
  }
  if (state.playlists.length) {
    html += `<h3>Tus listas</h3><div class="hrow">` + state.playlists.map((p) =>
      hcard({ img: p.tracks[0]?.thumb, t: p.name, s: nCanciones(p.tracks.length), attrs: `data-h="pl" data-id="${esc(p.id)}"` })).join("") + `</div>`;
  }
  if (!html) html = `<div class="home-empty">${homeLoading ? "Cargando…" : "Busca una canción o un artista para empezar 🎵<br>Lo que escuches irá llenando esta pantalla."}</div>`;
  else if (!homeData && homeLoading) html += `<div class="home-empty">Cargando éxitos y novedades…</div>`;
  el.innerHTML = html;
}
async function playMixFor(name) {
  toast(`Preparando el mix de ${name}…`);
  try {
    const a = await infoFor(name);
    if (!a) return toast(`No encuentro a ${name} en YouTube Music`);
    const tracks = await mixTracks({ id: a.id, artist: a.artist });
    if (!tracks.length) throw new Error("vacío");
    state.radio = false; state.shuffle = false; shuffleNext = null;
    state.queue = tracks.map((x) => ({ ...x }));
    playIndex(0); persist(); renderAll();
    toast(`Mix de ${a.artist}: ${tracks.length} canciones`);
  } catch { toast(`No se pudo preparar el mix de ${name}`); }
}
$("#home").addEventListener("click", (e) => {
  const b = e.target.closest("[data-h]"); if (!b) return;
  const h = b.dataset.h;
  if (h === "toggle") { e.stopPropagation(); return togglePlay(); }
  if (h === "queue") return document.querySelector('.tabs button[data-tab="queue"]').click();
  if (h === "favradio") { e.stopPropagation(); const f = state.favs[Math.floor(Math.random() * state.favs.length)]; return startRadio({ ...f }); }
  if (h === "mix") return playMixFor(b.dataset.name);
  if (h === "yt") { const p = homeData.shelves[+b.dataset.s].items[+b.dataset.i]; return openYtList({ id: p.id, title: p.title, author: p.sub }, { from: "home" }); }
  if (h === "pl") { openListId = b.dataset.id; renderAll(); return document.querySelector('.tabs button[data-tab="lists"]').click(); }
});
// Al tocar una lista del Inicio se empieza a cargar ya (antes de levantar el dedo)
$("#home").addEventListener("pointerdown", (e) => {
  const c = e.target.closest('[data-h="yt"]'); if (!c || !homeData) return;
  const p = homeData.shelves[+c.dataset.s]?.items[+c.dataset.i];
  if (p && !ytCache.has(p.id)) loadYtList({ id: p.id, title: p.title, author: p.sub }).catch(() => {});
}, { passive: true });
audio.addEventListener("play", () => { if (currentTab === "home") renderHome(); });
audio.addEventListener("pause", () => { if (currentTab === "home") renderHome(); });
$("#results").classList.add("hidden");
window.homeReady = true;
renderHome(); loadHome();

// ---------- Sugerencias del buscador ----------
// Al tocar el buscador: tus búsquedas recientes. Al escribir: sugerencias de YouTube Music.
function rememberSearch(q) {
  q = q.trim(); if (q.length < 2 || MUSICOLA_LIST_RE.test(q) || /^https?:/i.test(q)) return;
  state.searches = [q, ...state.searches.filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, 15);
  persist();
}
let suggestSeq = 0, suggestTimer = null, suggestItems = [], suggestSel = -1;
const suggestCache = new Map();
function hideSuggest() { $("#suggest").classList.add("hidden"); suggestSel = -1; }
function renderSuggest(q, remote) {
  const el = $("#suggest");
  const ql = q.trim().toLowerCase();
  const recents = state.searches.filter((s) => !ql || s.toLowerCase().includes(ql)).slice(0, ql ? 3 : 8);
  const rest = (remote || []).filter((s) => !recents.some((r) => r.toLowerCase() === s.toLowerCase())).slice(0, 8 - recents.length);
  suggestItems = [...recents.map((t) => ({ t, recent: true })), ...rest.map((t) => ({ t }))];
  if (!suggestItems.length || document.activeElement !== $("#q")) return hideSuggest();
  const bold = (t) => { const i = ql ? t.toLowerCase().indexOf(ql) : -1; return i < 0 ? esc(t) : esc(t.slice(0, i)) + "<b>" + esc(t.slice(i, i + ql.length)) + "</b>" + esc(t.slice(i + ql.length)); };
  const CLOCK = '<svg viewBox="0 0 24 24"><path d="M13 3a9 9 0 0 0-9 9H1l3.89 3.89.07.14L9 12H6c0-3.87 3.13-7 7-7s7 3.13 7 7-3.13 7-7 7c-1.93 0-3.68-.79-4.94-2.06l-1.42 1.42A8.954 8.954 0 0 0 13 21a9 9 0 0 0 0-18zm-1 5v5l4.28 2.54.72-1.21-3.5-2.08V8H12z"/></svg>';
  const LENS = '<svg viewBox="0 0 24 24"><path d="M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/></svg>';
  el.innerHTML = (!ql ? `<li class="sg-head">Búsquedas recientes</li>` : "") + suggestItems.map((s, i) => `
    <li data-i="${i}" class="${i === suggestSel ? "sel" : ""}" role="option">${s.recent ? CLOCK : LENS}<span class="txt">${bold(s.t)}</span>
      ${s.recent ? `<button class="del" data-del="${i}" title="Quitar de recientes">${icon("close")}</button>` : ""}</li>`).join("");
  el.classList.remove("hidden");
}
function updateSuggest() {
  const q = $("#q").value;
  const ql = q.trim().toLowerCase();
  clearTimeout(suggestTimer);
  if (!ql || ql.length < 2 || youtubeId(q) || MUSICOLA_LIST_RE.test(q) || /^https?:/i.test(q)) return renderSuggest(ql.length < 2 ? q : "", []);
  if (suggestCache.has(ql)) return renderSuggest(q, suggestCache.get(ql));
  renderSuggest(q, []);
  const seq = ++suggestSeq;
  suggestTimer = setTimeout(async () => {
    try {
      const r = await fetch(withToken(`/api/suggest?q=${encodeURIComponent(q.trim())}`));
      const list = r.ok ? await r.json() : [];
      suggestCache.set(ql, list);
      if (seq === suggestSeq && $("#q").value.trim().toLowerCase() === ql) renderSuggest($("#q").value, list);
    } catch {}
  }, 250);
}
function chooseSuggest(t) {
  $("#q").value = t; hideSuggest(); clearTimeout(typingTimer);
  if (currentTab !== "results") document.querySelector('.tabs button[data-tab="results"]').click();
  runSearch(t);
}
$("#q").addEventListener("focus", updateSuggest);
$("#q").addEventListener("input", updateSuggest);
$("#q").addEventListener("blur", () => setTimeout(hideSuggest, 120));
$("#q").addEventListener("keydown", (e) => {
  if ($("#suggest").classList.contains("hidden")) return;
  if (e.key === "Escape") return hideSuggest();
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    suggestSel = e.key === "ArrowDown" ? Math.min(suggestSel + 1, suggestItems.length - 1) : Math.max(suggestSel - 1, -1);
    renderSuggest($("#q").value, suggestItems.filter((s) => !s.recent).map((s) => s.t));
  }
  if (e.key === "Enter" && suggestSel >= 0 && suggestItems[suggestSel]) { e.preventDefault(); chooseSuggest(suggestItems[suggestSel].t); }
});
// pointerdown (no click): se elige antes de que el buscador pierda el foco
$("#suggest").addEventListener("pointerdown", (e) => {
  e.preventDefault();
  const del = e.target.closest("[data-del]");
  if (del) {
    const s = suggestItems[+del.dataset.del];
    state.searches = state.searches.filter((x) => x !== s.t); persist();
    return renderSuggest($("#q").value, suggestItems.filter((x) => !x.recent).map((x) => x.t));
  }
  const li = e.target.closest("li[data-i]"); if (!li) return;
  chooseSuggest(suggestItems[+li.dataset.i].t);
});

// Iconos de la barra de menú
document.querySelectorAll(".bottomnav [data-icon]").forEach((el) => { el.innerHTML = icon(el.dataset.icon); });

// ---------- Mini reproductor y reproductor completo (como Spotify) ----------
// El botón de play del mini copia siempre al del reproductor completo (icono, cargando…)
const syncMiniPlay = () => { $("#mini-play").innerHTML = $("#btn-play").innerHTML; };
new MutationObserver(syncMiniPlay).observe($("#btn-play"), { childList: true, subtree: true });
syncMiniPlay();
$("#full-queue").innerHTML = icon("queue");

function openFull() {
  if (!current() || $("#full").classList.contains("open")) return;
  $("#full").classList.add("open");
  $("#full").setAttribute("aria-hidden", "false");
  try { history.pushState({ full: 1 }, ""); } catch {}
}
function closeFull(fromHistory = false) {
  if (!$("#full").classList.contains("open")) return;
  $("#full").classList.remove("open");
  $("#full").style.transform = "";
  $("#full").setAttribute("aria-hidden", "true");
  if (!fromHistory && history.state && history.state.full) { try { history.back(); } catch {} }
}
// Botón «atrás» del móvil: cierra el reproductor en vez de salir de la web
window.addEventListener("popstate", () => closeFull(true));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeFull(); });

$("#mini").addEventListener("click", (e) => { if (!e.target.closest("button")) openFull(); });
$("#mini").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === $("#mini")) openFull(); });
$("#mini-play").onclick = (e) => { e.stopPropagation(); togglePlay(); };
$("#mini-fav").onclick = (e) => { e.stopPropagation(); const t = current(); if (t) toggleFav(t); };
$("#full-close").onclick = () => closeFull();
$("#full-queue").onclick = () => { closeFull(); document.querySelector('.tabs button[data-tab="queue"]').click(); };

// Gestos: deslizar el mini a los lados cambia de canción; deslizar hacia abajo el reproductor lo cierra
(function gestures() {
  let x0 = null, y0 = null;
  $("#mini").addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
  $("#mini").addEventListener("touchend", (e) => {
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0;
    x0 = null;
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) { dx < 0 ? $("#btn-next").click() : $("#btn-prev").click(); }
    else if (dy < -40 && Math.abs(dy) > Math.abs(dx)) openFull();
  }, { passive: true });

  const full = $("#full");
  let sy = null, dy = 0;
  full.addEventListener("touchstart", (e) => {
    // Solo desde arriba o la portada (no desde la barra de progreso ni los botones)
    if (!e.target.closest(".full-top, .full-art") || full.scrollTop > 0) return;
    sy = e.touches[0].clientY; dy = 0; full.classList.add("dragging");
  }, { passive: true });
  full.addEventListener("touchmove", (e) => {
    if (sy === null) return;
    dy = Math.max(0, e.touches[0].clientY - sy);
    full.style.transform = `translateY(${dy}px)`;
  }, { passive: true });
  full.addEventListener("touchend", () => {
    if (sy === null) return;
    sy = null; full.classList.remove("dragging");
    if (dy > 120) closeFull(); else full.style.transform = "";
  });
})();

// ---------- Extensión de Chrome: reproducción desde el navegador ----------
const extTries = new Map(); // id → intentos (0: desde el navegador, 1: otra vez, 2: servidor)
function extServerUrl(id) { return EXT.server + withToken(`/api/stream/${id}`); }
function extPlay(t, autoplay, at = 0, retry = false) {
  audio.preload = autoplay ? "auto" : "none";
  audio.pause();
  audio.removeAttribute("src");
  if (autoplay) {
    if (!retry) extTries.set(t.id, 0);
    setLoading(true);
    const myId = t.id;
    const start = (url) => {
      if (!current() || current().id !== myId) return; // ya se cambió de canción
      audio.src = url;
      if (at > 1) audio.addEventListener("loadedmetadata", () => { try { audio.currentTime = at; } catch {} }, { once: true });
      audio.play().catch((e) => { if (e && e.name === "NotAllowedError") setLoading(false); });
    };
    (extTries.get(myId) >= 2 ? Promise.reject(new Error("servidor")) : EXT.audioUrl(myId))
      .then(start)
      .catch((e) => { console.warn("[musicola] audio desde el navegador falló, uso el servidor:", e && e.message); extTries.set(myId, 2); start(extServerUrl(myId)); });
  }
  updateMediaSession(t);
  persist(); renderAll();
}
function extOnError() {
  const t = current();
  if (!t || !audio.getAttribute("src")) return false;
  const n = extTries.get(t.id) || 0;
  if (n >= 2) return false; // ya era el servidor: el aviso normal
  const at = audio.currentTime || 0;
  extTries.set(t.id, n + 1);
  EXT.invalidate(t.id);
  setTimeout(() => { if (current() && current().id === t.id) extPlay(t, true, at, true); }, 300);
  return true;
}
