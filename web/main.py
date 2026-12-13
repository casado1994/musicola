# reinicio: 2026-12-13 03:45 (cambio de IP)
"""
Musicola - reproductor personal de música de YouTube sin anuncios.

Backend FastAPI:
  GET /api/search?q=...      -> busca en YouTube (vía yt-dlp, sin API key)
  GET /api/stream/{video_id} -> proxy del audio con soporte de Range (permite avanzar/retroceder)
  GET /                      -> sirve la PWA (carpeta static/)
"""
import asyncio
import json
import os
import re
from urllib.parse import parse_qs, urlsplit
import time
from contextlib import asynccontextmanager

import httpx
import yt_dlp
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

# m4a (AAC) primero: funciona en todos los navegadores, incluido Safari/iOS.
AUDIO_FORMAT = "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio"
URL_TTL = 60 * 60 * 3  # las URLs de googlevideo caducan a las ~6 h

# Protección opcional: si defines MUSICOLA_TOKEN, todas las peticiones a /api lo necesitan.
TOKEN = os.environ.get("MUSICOLA_TOKEN")

# ---- Cookies de YouTube (formato Netscape / cookies.txt) ----
# Ayudan cuando YouTube bloquea la IP del servidor ("Sign in to confirm you're not a bot").
# yt-dlp reescribe el archivo con las cookies que YouTube va renovando, así que debe ser
# un archivo escribible. Si existe la carpeta /data (disco permanente, p. ej. un volumen en
# Northflank), se guarda ahí y las renovaciones sobreviven a los reinicios.
# Formas de darlas (de más a menos prioritaria):
#   1. Página /cookies de la propia web (las guarda en el archivo de trabajo).
#   2. Archivo ya guardado en /data/cookies.txt de una vez anterior.
#   3. Secret File "cookies.txt" (Render: /etc/secrets/cookies.txt) o variable YT_COOKIES.
DATA_DIR = os.environ.get("DATA_DIR", "/data")
PERSISTENT = os.path.isdir(DATA_DIR) and os.access(DATA_DIR, os.W_OK)
WORK_COOKIES = os.path.join(DATA_DIR, "cookies.txt") if PERSISTENT else "/tmp/yt_cookies.txt"
_SECRET = "/etc/secrets/cookies.txt"
COOKIE_FILE = None


def _looks_like_cookies(text: str) -> bool:
    return "youtube.com" in text and "\t" in text


def _set_cookies(text: str):
    """Guarda unas cookies nuevas como archivo de trabajo y las activa."""
    global COOKIE_FILE
    text = text.replace("\r\n", "\n")
    if not text.startswith("# Netscape HTTP Cookie File"):
        text = "# Netscape HTTP Cookie File\n" + text
    with open(WORK_COOKIES, "w") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    COOKIE_FILE = WORK_COOKIES


def _init_cookies():
    global COOKIE_FILE
    # 2. Ya hay cookies guardadas (y quizá renovadas) en el disco permanente: se usan tal cual
    if PERSISTENT and os.path.exists(WORK_COOKIES) and os.path.getsize(WORK_COOKIES) > 0:
        COOKIE_FILE = WORK_COOKIES
        return
    # 3. Secret File o variable de entorno: se copian al archivo de trabajo
    data = ""
    if os.path.exists(_SECRET) and os.path.getsize(_SECRET) > 0:
        with open(_SECRET) as src:
            data = src.read()
    elif os.environ.get("YT_COOKIES"):
        data = os.environ["YT_COOKIES"].replace("\\n", "\n")
    if data.strip():
        _set_cookies(data)


_init_cookies()


def _ydl_opts(**extra) -> dict:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, **extra}
    if COOKIE_FILE:
        opts["cookiefile"] = COOKIE_FILE
    return opts

_url_cache: dict[str, tuple[float, dict]] = {}
_search_cache: dict[str, tuple[float, list]] = {}


# ---------- yt-dlp (bloqueante, se ejecuta en hilos) ----------

def _search_sync(q: str, n: int) -> list[dict]:
    with yt_dlp.YoutubeDL(_ydl_opts(extract_flat=True)) as ydl:
        res = ydl.extract_info(f"ytsearch{n}:{q}", download=False)
    out = []
    for e in res.get("entries") or []:
        vid = (e or {}).get("id")
        if not vid or not ID_RE.match(vid):
            continue
        out.append({
            "id": vid,
            "title": e.get("title") or "Sin título",
            "channel": e.get("channel") or e.get("uploader") or "",
            "duration": e.get("duration"),
            "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
        })
    return out


def _radio_sync(vid: str, n: int) -> list[dict]:
    """Canciones parecidas: el "Mix" de YouTube Music para ese tema (o el Mix normal como reserva)."""
    for list_id in (f"RDAMVM{vid}", f"RD{vid}"):
        url = f"https://www.youtube.com/watch?v={vid}&list={list_id}"
        try:
            with yt_dlp.YoutubeDL(_ydl_opts(extract_flat=True, noplaylist=False, playlistend=n + 1)) as ydl:
                res = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError:
            continue
        out = []
        for e in res.get("entries") or []:
            eid = (e or {}).get("id")
            if not eid or eid == vid or not ID_RE.match(eid):
                continue
            out.append({
                "id": eid,
                "title": e.get("title") or "Sin título",
                "channel": e.get("channel") or e.get("uploader") or "",
                "duration": e.get("duration"),
                "thumb": f"https://i.ytimg.com/vi/{eid}/mqdefault.jpg",
            })
        if out:
            return out[:n]
    return []


# ---- Estrategias para obtener el audio ----
# Se prueban en orden; la primera que funciona gana. Si una falla 3 veces seguidas,
# se salta durante 30 minutos para no hacer esperar en balde.
#
#  1. "token": cliente mweb + PO Token generado por bgutil-pot (servidor local en Rust,
#     arrancado por start.sh). Pensado para saltarse "Sign in to confirm you're not a bot"
#     SIN cookies. Se desactiva con POT=0.
#  2. "atajo": cliente visionos, sin reto JavaScript ni cookies (rápido, pero YouTube suele
#     bloquearlo desde centros de datos). Por defecto solo si no hay cookies. FAST_CLIENT=0/1.
#  3. "cookies": clientes por defecto de yt-dlp con las cookies (si las hay). Siempre al final.
POT_URL = "http://127.0.0.1:4416"
POT_ENABLED = os.environ.get("POT", "1") != "0" and os.path.exists("/usr/local/bin/bgutil-pot")
FAST_CLIENT = os.environ.get("FAST_CLIENT", "0" if COOKIE_FILE else "1") != "0"


# ---- Rutas de salida a Internet ----
# "directa": la IP del servidor. Es la más rápida, pero YouTube bloquea de vez en cuando las IP
#            de centros de datos ("confirma que no eres un bot").
# "warp":    túnel Cloudflare WARP (warp.sh), ofrecido como proxy local. Sale con una IP de
#            Cloudflare, que YouTube trata como un usuario normal. Gratis, sin cuenta y SIN COOKIES.
# Cada canción recuerda por qué ruta se resolvió: las URLs de audio de YouTube solo valen
# para la IP que las pidió, así que el audio se descarga por esa misma ruta.
WARP_PROXY = os.environ.get("WARP_PROXY", "http://127.0.0.1:" + os.environ.get("WARP_PORT", "40001"))
WARP_DIR = os.environ.get("WARP_DIR", "/tmp/warp")
WARP_ENABLED = os.environ.get("WARP", "1") != "0" and (
    os.path.exists("/usr/local/bin/wireproxy") or bool(os.environ.get("WARP_PROXY")))


# "casa":    salida por tu casa a través de Tailscale (ts.sh): un aparato de tu casa (p. ej. un
#            Chromecast con Google TV) hace de «exit node». YouTube ve la IP de tu casa, que no
#            trata como un robot. Se activa poniendo TS_AUTHKEY en las variables del servidor.
#            Es la salida preferida mientras responde; si no, se usan la directa y WARP.
CASA_PROXY = os.environ.get("CASA_PROXY") or (
    "http://127.0.0.1:" + os.environ.get("TS_HTTP_PORT", "1056") if os.environ.get("TS_AUTHKEY") else None)


def _route_name(proxy: str | None) -> str:
    """Nombre de la salida por la que va un proxy."""
    if not proxy:
        return "directa"
    return "casa" if proxy == CASA_PROXY else "warp"


class Strategy:
    def __init__(self, name: str, use_cookies: bool, clients: list[str] | None, enabled: bool,
                 proxy: str | None = None):
        self.name, self.use_cookies, self.clients, self.enabled = name, use_cookies, clients, enabled
        self.proxy = proxy  # None = ruta directa
        self.failures = 0
        self.paused_until = 0.0
        self.ok = 0
        self.total_s = 0.0
        self.last_error = ""
        self.last_ok = 0.0  # última vez que funcionó: la más reciente se prueba primero

    def available(self) -> bool:
        return self.enabled and time.time() >= self.paused_until


STRATEGIES = [
    # Por tu casa (si está configurada): las primeras
    *([Strategy("atajo-casa", use_cookies=False, clients=["visionos"], enabled=True, proxy=CASA_PROXY),
       Strategy("token-casa", use_cookies=False, clients=["mweb"], enabled=POT_ENABLED, proxy=CASA_PROXY),
       Strategy("normal-casa", use_cookies=False, clients=None, enabled=True, proxy=CASA_PROXY)]
      if CASA_PROXY else []),
    Strategy("token", use_cookies=False, clients=["mweb"], enabled=POT_ENABLED),
    Strategy("atajo", use_cookies=False, clients=["visionos"], enabled=FAST_CLIENT),
]
if WARP_ENABLED:  # las mismas, saliendo por WARP
    STRATEGIES += [
        Strategy("atajo-warp", use_cookies=False, clients=["visionos"], enabled=True, proxy=WARP_PROXY),
        Strategy("token-warp", use_cookies=False, clients=["mweb"], enabled=POT_ENABLED, proxy=WARP_PROXY),
        Strategy("normal-warp", use_cookies=False, clients=None, enabled=True, proxy=WARP_PROXY),
    ]
# Último recurso: clientes por defecto de yt-dlp por la ruta directa (con cookies solo si alguien las subió)
FALLBACK = Strategy("cookies", use_cookies=True, clients=None, enabled=True)


def _extract_audio(vid: str, use_cookies: bool, clients: list[str] | None, proxy: str | None = None) -> dict:
    yt_args = {"skip": ["hls", "dash", "translated_subs"]}
    if clients:
        yt_args["player_client"] = clients
    extractor_args = {"youtube": yt_args}
    if POT_ENABLED:
        extractor_args["youtubepot-bgutilhttp"] = {"base_url": [POT_URL]}
    opts = _ydl_opts(format=AUDIO_FORMAT, extractor_args=extractor_args)
    if not use_cookies:
        opts.pop("cookiefile", None)
    if proxy:
        opts["proxy"] = proxy
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    return {
        "via": _route_name(proxy),
        "url": info["url"],
        "headers": info.get("http_headers") or {},
        "mime": "audio/mp4" if info.get("ext") == "m4a" else f"audio/{info.get('ext', 'webm')}",
    }


def _resolve_sync(vid: str) -> dict:
    # Primero la vía que funcionó más recientemente (sin perder tiempo en las que fallan).
    # Si la ruta directa está bloqueada por YouTube, se empieza por las que salen por WARP.
    blocked = not ROUTES["directa"].fast.available()
    def up(st):
        r = ROUTES.get(_route_name(st.proxy))
        return r is not None and (r.up or not st.proxy)
    # La de casa siempre primero (si responde); luego como antes
    for st in sorted(STRATEGIES, key=lambda x: (_route_name(x.proxy) != "casa",
                                                bool(x.proxy) != blocked, -x.last_ok)):
        if not st.available() or not up(st):
            continue
        t0 = time.time()
        try:
            data = _extract_audio(vid, st.use_cookies, st.clients, st.proxy)
            st.failures = 0
            st.ok += 1
            st.total_s += time.time() - t0
            st.last_ok = time.time()
            print(f"[musicola] {vid}: '{st.name}' OK en {time.time() - t0:.1f}s", flush=True)
            return data
        except Exception as e:
            st.failures += 1
            st.last_error = str(e).splitlines()[0][:160]
            msg = str(e).splitlines()[0][:150]
            print(f"[musicola] {vid}: '{st.name}' falló en {time.time() - t0:.1f}s ({msg})", flush=True)
            if st.failures >= 3:
                st.paused_until = time.time() + 30 * 60
                st.failures = 0
                print(f"[musicola] '{st.name}' en pausa 30 min tras 3 fallos seguidos", flush=True)
    t0 = time.time()
    data = _extract_audio(vid, FALLBACK.use_cookies, FALLBACK.clients)
    FALLBACK.ok += 1
    FALLBACK.total_s += time.time() - t0
    print(f"[musicola] {vid}: 'cookies' OK en {time.time() - t0:.1f}s", flush=True)
    return data


_inflight: dict[str, asyncio.Future] = {}


# ---- Vía rápida (la misma que la extensión de Chrome) ----
# UNA petición directa al reproductor de YouTube con un cliente que no necesita JavaScript,
# sin pasar por yt-dlp (que además descarga la página del vídeo). Muy ligera en CPU.
# Si falla (p. ej. YouTube pide cuenta), se usa la cadena de yt-dlp de siempre.
# Datos de los clientes copiados de yt-dlp (yt_dlp/extractor/youtube/_base.py).
FAST_DIRECT = os.environ.get("FAST_DIRECT", "1") != "0"
DIRECT_CLIENTS = [
    {
        "key": "visionos", "name": "VISIONOS", "id": 101, "version": "1.02",
        "ua": "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15",
        "ctx": {"deviceMake": "Apple", "deviceModel": "RealityDevice17,1", "osName": "visionOS", "osVersion": "26.5.23O471"},
    },
    {
        "key": "android_vr", "name": "ANDROID_VR", "id": 28, "version": "1.65.10",
        "ua": "com.google.android.apps.youtube.vr.oculus/1.65.10 (Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) gzip",
        "ctx": {"deviceMake": "Oculus", "deviceModel": "Quest 3", "androidSdkVersion": 32, "osName": "Android", "osVersion": "12L"},
    },
]
class Route:
    def __init__(self, name: str, proxy: str | None):
        self.name, self.proxy = name, proxy
        self.api: httpx.AsyncClient | None = None  # peticiones a YouTube (innertube)
        self.dl: httpx.AsyncClient | None = None   # descarga del audio
        self.visitor = {"data": None, "exp": 0.0}  # cada ruta tiene su identificador de visitante
        self.fast = Strategy("rapida" if not proxy else f"rapida-{name}", False, None, FAST_DIRECT, proxy)
        self.up = proxy is None  # WARP: lo confirma _warp_monitor
        self.ip = ""
        self.blocks = 0          # bloqueos "no eres un bot" seguidos (alarga la pausa)
        self.last_rotate = 0.0
        self.rejected: list[float] = []  # descargas a mitad de canción que YouTube rechazó por esta ruta


ROUTES: dict[str, Route] = {}
if CASA_PROXY:  # la primera: es la preferida mientras responde
    ROUTES["casa"] = Route("casa", CASA_PROXY)
ROUTES["directa"] = Route("directa", None)
if WARP_ENABLED:
    ROUTES["warp"] = Route("warp", WARP_PROXY)
DIRECT = ROUTES["directa"].fast
_direct_http: httpx.AsyncClient | None = None  # = ROUTES["directa"].api
_warp_check = asyncio.Event()


def _is_bot_block(msg: str) -> bool:
    m = msg.lower()
    return "bot" in m or "sign in to confirm" in m or "inicia sesión para confirmar" in m


async def _visitor_data(route: Route, refresh: bool = False) -> str | None:
    """Identificador de visitante de YouTube (como hace yt-dlp al visitar la página antes de pedir el audio)."""
    v = route.visitor
    if not refresh and v["data"] and v["exp"] > time.time():
        return v["data"]
    try:
        r = await route.api.get("https://www.youtube.com/", timeout=10,
                                headers={"User-Agent": DESKTOP_UA, "Accept-Language": "es-ES,es;q=0.9"})
        m = re.search(r'"VISITOR_DATA":"([^"]+)"', r.text) or re.search(r'"visitorData":"([^"]+)"', r.text)
        if m:
            v.update(data=m.group(1), exp=time.time() + 6 * 3600)
            return m.group(1)
    except Exception as e:
        print(f"[musicola] no se pudo obtener visitorData ({route.name}): {e}", flush=True)
    return v["data"]


async def _direct_player(vid: str, c: dict, route: Route) -> dict:
    visitor = await _visitor_data(route)
    client_ctx = {"clientName": c["name"], "clientVersion": c["version"], "hl": "es", "gl": "ES", **c["ctx"]}
    if visitor:
        client_ctx["visitorData"] = visitor
    body = {
        "context": {"client": client_ctx},
        "videoId": vid, "contentCheckOk": True, "racyCheckOk": True,
        "playbackContext": {"contentPlaybackContext": {"html5Preference": "HTML5_PREF_WANTS"}},
    }
    headers = {
        "User-Agent": c["ua"], "X-YouTube-Client-Name": str(c["id"]),
        "X-YouTube-Client-Version": c["version"], "Origin": "https://www.youtube.com",
    }
    if visitor:
        headers["X-Goog-Visitor-Id"] = visitor
    r = await route.api.post("https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
                             json=body, headers=headers, timeout=15)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube respondió {r.status_code}")
    j = r.json()
    st = j.get("playabilityStatus") or {}
    if st.get("status") != "OK":
        raise RuntimeError(st.get("reason") or st.get("status") or "vídeo no reproducible")
    fmts = [f for f in (j.get("streamingData") or {}).get("adaptiveFormats") or []
            if str(f.get("mimeType", "")).startswith("audio/") and f.get("url")]
    if not fmts:
        raise RuntimeError("sin audio disponible")
    pool = [f for f in fmts if not f.get("audioTrack") or f["audioTrack"].get("audioIsDefault")] or fmts
    mp4 = [f for f in pool if f["mimeType"].startswith("audio/mp4")]
    best = max(mp4 or pool, key=lambda f: f.get("bitrate") or 0)
    return {"via": route.name, "url": best["url"], "headers": {"User-Agent": c["ua"]},
            "mime": best["mimeType"].split(";")[0]}


async def _resolve_direct(vid: str, route: Route | None = None) -> dict:
    route = route or ROUTES["directa"]
    last = None
    for c in list(DIRECT_CLIENTS):
        try:
            data = await _direct_player(vid, c, route)
            if DIRECT_CLIENTS[0] is not c and not route.proxy:  # el que funcionó pasa a ser el primero
                DIRECT_CLIENTS.remove(c)
                DIRECT_CLIENTS.insert(0, c)
            return data
        except httpx.TransportError:
            raise  # fallo de conexión (p. ej. túnel caído): no es cosa del cliente de YouTube
        except Exception as e:
            last = e
    raise RuntimeError(str(last))


# ---- Búsqueda y radio directas (igual que la extensión: extension/yt.js) ----
WEB_CLIENT = {"name": "WEB", "id": 1, "version": "2.20260708.00.00"}
MUSIC_CLIENT = {"name": "WEB_REMIX", "id": 67, "version": "1.20260707.12.00"}
DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"


async def _innertube(host: str, endpoint: str, client: dict, body: dict) -> dict:
    payload = {"context": {"client": {"clientName": client["name"], "clientVersion": client["version"],
                                      "hl": "es", "gl": "ES"}}, **body}
    origin = f"https://{host}"
    last = None
    # Búsquedas, sugerencias, Inicio, listas…: primero por WARP (si está conectado) y, si falla, por
    # la ruta directa. Así la IP directa del servidor hace muchas menos peticiones y YouTube tarda
    # más en tomarla por un robot (lo que más importa de ella es el audio).
    routes = list(ROUTES.values())
    if endpoint != "player":
        routes.sort(key=lambda r: {"casa": 0, "warp": 1}.get(r.name, 2))
    for route in routes:
        if not route.up or route.api is None:
            continue
        try:
            r = await route.api.post(
                f"https://{host}/youtubei/v1/{endpoint}?prettyPrint=false", json=payload, timeout=15,
                headers={"User-Agent": DESKTOP_UA, "X-YouTube-Client-Name": str(client["id"]),
                         "X-YouTube-Client-Version": client["version"], "Origin": origin, "Referer": origin + "/"})
            if r.status_code != 200:
                raise RuntimeError(f"YouTube respondió {r.status_code}")
            return r.json()
        except Exception as e:
            last = e
    raise RuntimeError(str(last or "sin ruta disponible"))


def _walk(o, fn):
    if isinstance(o, list):
        for x in o:
            _walk(x, fn)
    elif isinstance(o, dict):
        fn(o)
        for v in o.values():
            _walk(v, fn)


def _text(x) -> str:
    if not x:
        return ""
    if isinstance(x, str):
        return x
    return x.get("simpleText") or x.get("content") or "".join(r.get("text", "") for r in x.get("runs") or [])


def _secs(s):
    if not s or not re.fullmatch(r"\d+(:\d{2}){1,2}", s):
        return None
    t = 0
    for p in s.split(":"):
        t = t * 60 + int(p)
    return t


def _track(vid, title, channel, duration):
    return {"id": vid, "title": title or "Sin título", "channel": channel or "", "duration": duration,
            "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"}


def _dedupe(items):
    seen, out = set(), []
    for t in items:
        if t["id"] not in seen and ID_RE.match(t["id"]):
            seen.add(t["id"])
            out.append(t)
    return out


async def _direct_search(q: str, songs: bool = True) -> list[dict]:
    out = []
    # 1) Filtro "Canciones" de YouTube Music (solo en modo Canciones)
    try:
        if not songs:
            raise LookupError("modo vídeos")
        j = await _innertube("music.youtube.com", "search", MUSIC_CLIENT,
                             {"query": q, "params": "EgWKAQIIAWoMEA4QChADEAQQCRAF"})

        def song(o):
            r = o.get("musicResponsiveListItemRenderer")
            if not r:
                return
            vid = (r.get("playlistItemData") or {}).get("videoId")
            if not vid:
                found = []
                _walk(r, lambda x: found.append(x["watchEndpoint"]["videoId"])
                      if isinstance(x.get("watchEndpoint"), dict) and x["watchEndpoint"].get("videoId") else None)
                vid = found[0] if found else None
            if not vid:
                return
            cols = [[run.get("text", "") for run in
                     ((c.get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text") or {}).get("runs") or []]
                    for c in r.get("flexColumns") or []]
            title = "".join(cols[0]) if cols else ""
            sub = [x for x in (cols[1] if len(cols) > 1 else []) if x.strip() and x.strip() != "•"]
            dur = next((x for x in reversed(sub) if _secs(x) is not None), None)
            artist = (sub[1] if len(sub) > 1 else "") if sub and sub[0] in ("Canción", "Song", "Vídeo", "Video") \
                else (sub[0] if sub else "")
            out.append(_track(vid, title, artist, _secs(dur)))

        _walk(j, song)
    except LookupError:
        pass
    except Exception as e:
        print(f"[musicola] búsqueda de canciones falló: {e}", flush=True)
    # 2) Vídeos de YouTube normal (modo Vídeos, o reserva si no hubo canciones)
    if not out:
        j = await _innertube("www.youtube.com", "search", WEB_CLIENT, {"query": q, "params": "EgIQAQ=="})

        def video(o):
            v = o.get("videoRenderer")
            if v and v.get("videoId"):
                out.append(_track(v["videoId"], _text(v.get("title")),
                                  _text(v.get("ownerText") or v.get("longBylineText")), _secs(_text(v.get("lengthText")))))

        _walk(j, video)
    return _dedupe(out)


def _panel(j: dict, seed: str) -> list[dict]:
    out = []

    def item(o):
        v = o.get("playlistPanelVideoRenderer")
        if v and v.get("videoId") and v["videoId"] != seed:
            by = (v.get("shortBylineText") or v.get("longBylineText") or {}).get("runs") or [{}]
            out.append(_track(v["videoId"], _text(v.get("title")), by[0].get("text", ""), _secs(_text(v.get("lengthText")))))

    _walk(j, item)
    return _dedupe(out)


async def _direct_radio(vid: str) -> list[dict]:
    try:
        j = await _innertube("music.youtube.com", "next", MUSIC_CLIENT,
                             {"videoId": vid, "playlistId": "RDAMVM" + vid, "isAudioOnly": True})
        res = _panel(j, vid)
        if res:
            return res
    except Exception as e:
        print(f"[musicola] radio (Music) falló: {e}", flush=True)
    j = await _innertube("www.youtube.com", "next", WEB_CLIENT, {"videoId": vid, "playlistId": "RD" + vid})
    return _panel(j, vid)


# ---- Mix de un artista ----
# Al buscar, se mira si la búsqueda es un artista (YouTube Music, filtro «Artistas»). Si lo es,
# su mix son sus canciones: la lista «Canciones» de su página de artista (o el botón «Aleatorio»),
# mezcladas. Si no se puede, se hace con la búsqueda de canciones filtrada por ese artista.
ARTISTS_FILTER = "EgWKAQIgAWoMEA4QChADEAQQCRAF"


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _same_artist(query: str, name: str) -> bool:
    """¿La búsqueda es (casi) el nombre del artista? «bad bunny» ~ «Bad Bunny», «rosalia» ~ «ROSALÍA»."""
    q, n = _norm(query), _norm(name)
    if not q or not n:
        return False
    if q == n or q.replace(" ", "") == n.replace(" ", ""):
        return True
    qt, nt = set(q.split()), set(n.split())
    # Todas las palabras del artista están en la búsqueda y la búsqueda no añade mucho más
    return nt <= qt and len(qt - nt) <= 1 and len(n) >= 3


async def _find_artist(q: str) -> dict | None:
    j = await _innertube("music.youtube.com", "search", MUSIC_CLIENT, {"query": q, "params": ARTISTS_FILTER})
    found = []

    def item(o):
        r = o.get("musicResponsiveListItemRenderer")
        if not r or found:
            return
        be = (r.get("navigationEndpoint") or {}).get("browseEndpoint") or {}
        bid = be.get("browseId") or ""
        if not bid.startswith("UC"):
            return
        cols = r.get("flexColumns") or []
        name = _text(((cols[0] if cols else {}).get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text"))
        thumbs = (((r.get("thumbnail") or {}).get("musicThumbnailRenderer") or {}).get("thumbnail") or {}).get("thumbnails") or []
        found.append({"id": bid, "name": name, "thumb": thumbs[-1]["url"] if thumbs else ""})

    _walk(j, item)
    return found[0] if found and _same_artist(q, found[0]["name"]) else None


async def _playlist_tracks(pid: str) -> list[dict]:
    j = await _innertube("music.youtube.com", "next", MUSIC_CLIENT, {"playlistId": pid, "isAudioOnly": True})
    return _panel(j, "")


async def _artist_songs(artist: dict) -> tuple[list[dict], str]:
    """Canciones del artista y de dónde salen (para diagnóstico)."""
    j = await _innertube("music.youtube.com", "browse", MUSIC_CLIENT, {"browseId": artist["id"]})
    songs_list, shuffle, shelf = [], [], []

    def look(o):
        sh = o.get("musicShelfRenderer")
        if sh:
            # La estantería «Canciones»: su «Ver todo» lleva a la lista completa (VL…)
            bid = ((((sh.get("bottomEndpoint") or {}).get("browseEndpoint")) or {}).get("browseId")
                   or ((((sh.get("title") or {}).get("runs") or [{}])[0].get("navigationEndpoint") or {})
                       .get("browseEndpoint") or {}).get("browseId") or "")
            if bid.startswith("VL"):
                songs_list.append(bid[2:])
            def song(x):
                r = x.get("musicResponsiveListItemRenderer")
                if r:
                    vid = (r.get("playlistItemData") or {}).get("videoId")
                    cols = r.get("flexColumns") or []
                    title = _text(((cols[0] if cols else {}).get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text"))
                    if vid:
                        shelf.append(_track(vid, title, artist["name"], None))
            _walk(sh.get("contents") or [], song)
        wp = o.get("watchPlaylistEndpoint")
        if isinstance(wp, dict) and wp.get("playlistId") and not wp["playlistId"].startswith("RDEM"):
            shuffle.append(wp["playlistId"])

    _walk(j, look)
    for pid, origin in [*((p, "lista de canciones") for p in songs_list[:1]), *((p, "botón aleatorio") for p in shuffle[:1])]:
        try:
            tracks = await _playlist_tracks(pid)
            if len(tracks) >= 5:
                return tracks, origin
        except Exception as e:
            print(f"[musicola] mix de {artist['name']}: {origin} falló: {e}", flush=True)
    return shelf, "estantería del artista"


def _by_artist(tracks: list[dict], name: str) -> list[dict]:
    n = _norm(name)
    mine = [t for t in tracks if n and n in _norm(t.get("channel", ""))]
    return mine if len(mine) >= 5 else tracks


# ---- Listas de YouTube ----
# Buscar listas (filtro «Listas de reproducción» de YouTube) y leer todas sus canciones
# (página de la lista y sus continuaciones). Reserva: yt-dlp.
PLAYLISTS_FILTER = "EgIQAw=="
PL_RE = re.compile(r"^[A-Za-z0-9_-]{10,64}$")


def _thumb_url(sources) -> str:
    good = [x for x in sources or [] if isinstance(x, dict) and x.get("url")]
    if not good:
        return ""
    u = max(good, key=lambda x: x.get("width") or 0)["url"]
    return ("https:" + u) if u.startswith("//") else u


def _count_of(txt: str) -> int | None:
    m = re.search(r"(\d[\d.,\s]*)", txt or "")
    if not m:
        return None
    try:
        return int(re.sub(r"\D", "", m.group(1)))
    except ValueError:
        return None


def _parse_playlists(j: dict) -> list[dict]:
    out = []

    def item(o):
        lv = o.get("lockupViewModel")
        if isinstance(lv, dict) and lv.get("contentId") and "PLAYLIST" in (lv.get("contentType") or "") \
                and "PODCAST" not in (lv.get("contentType") or ""):
            meta = ((lv.get("metadata") or {}).get("lockupMetadataViewModel") or {})
            title = _text(meta.get("title"))
            rows = (((meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows")) or []
            author = ""
            for r in rows:
                for part in r.get("metadataParts") or []:
                    t = _text(part.get("text"))
                    if t and not author:
                        author = t
                if author:
                    break
            img = lv.get("contentImage") or {}
            srcs, badges = [], []

            def look(x):
                im = x.get("image")
                if isinstance(im, dict) and im.get("sources") and not srcs:
                    srcs.extend(im["sources"])
                b = x.get("thumbnailBadgeViewModel")
                if isinstance(b, dict) and b.get("text"):
                    badges.append(b["text"])
            _walk(img, look)
            count = next((c for c in (_count_of(b) for b in badges) if c), None)
            out.append({"id": lv["contentId"], "title": title or "Lista", "author": author,
                        "count": count, "thumb": _thumb_url(srcs)})
            return
        pr = o.get("playlistRenderer")
        if isinstance(pr, dict) and pr.get("playlistId"):
            thumbs = []
            for t in pr.get("thumbnails") or []:
                thumbs.extend((t or {}).get("thumbnails") or [])
            out.append({"id": pr["playlistId"], "title": _text(pr.get("title")) or "Lista",
                        "author": _text(pr.get("shortBylineText") or pr.get("longBylineText")),
                        "count": _count_of(str(pr.get("videoCount") or _text(pr.get("videoCountText")))),
                        "thumb": _thumb_url(thumbs)})

    _walk(j, item)
    seen, res = set(), []
    for p in out:
        if p["id"] not in seen and PL_RE.match(p["id"]):
            seen.add(p["id"])
            res.append(p)
    return res


def _parse_pl_videos(j: dict) -> tuple[list[dict], str | None]:
    tracks, token = [], []

    def item(o):
        v = o.get("playlistVideoRenderer")
        if isinstance(v, dict) and v.get("videoId"):
            if v.get("isPlayable") is False:
                return
            secs = v.get("lengthSeconds")
            tracks.append(_track(v["videoId"], _text(v.get("title")),
                                 _text(v.get("shortBylineText")),
                                 int(secs) if str(secs or "").isdigit() else _secs(_text(v.get("lengthText")))))
            return
        lv = o.get("lockupViewModel")
        if isinstance(lv, dict) and lv.get("contentId") and (lv.get("contentType") or "").endswith("VIDEO"):
            meta = ((lv.get("metadata") or {}).get("lockupMetadataViewModel") or {})
            rows = (((meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows")) or []
            parts = [_text(p.get("text")) for r in rows for p in r.get("metadataParts") or []]
            badges = []
            _walk(lv.get("contentImage") or {}, lambda x: badges.append(x["thumbnailBadgeViewModel"].get("text", ""))
                  if isinstance(x.get("thumbnailBadgeViewModel"), dict) else None)
            dur = next((d for d in (_secs(b.strip()) for b in badges) if d), None)
            if _text(meta.get("title")).strip():  # sin título: vídeo eliminado o privado
                tracks.append(_track(lv["contentId"], _text(meta.get("title")), parts[0] if parts else "", dur))
            return
        # La página siguiente: un continuationCommand en cualquier parte (YouTube cambia dónde lo pone)
        cc = o.get("continuationCommand")
        if isinstance(cc, dict) and cc.get("token"):
            token.append(cc["token"])
        nc = o.get("nextContinuationData")
        if isinstance(nc, dict) and nc.get("continuation"):
            token.append(nc["continuation"])

    _walk(j, item)
    return tracks, (token[-1] if token else None)


def _pl_header(j: dict) -> dict:
    md = ((j.get("metadata") or {}).get("playlistMetadataRenderer")) or {}
    title = md.get("title") or ""
    author = ""
    def look(o):
        nonlocal title, author
        h = o.get("pageHeaderViewModel")
        if isinstance(h, dict):
            title = title or _text(h.get("title", {}).get("dynamicTextViewModel", {}).get("text") if isinstance(h.get("title"), dict) else h.get("title"))
        po = o.get("playlistHeaderRenderer")
        if isinstance(po, dict):
            title = title or _text(po.get("title"))
            author = author or _text(po.get("ownerText"))
    _walk(j.get("header") or {}, look)
    if not author:
        stack = []
        _walk(j.get("header") or {}, lambda o: stack.append(_text(o["avatarStackViewModel"].get("text")))
              if isinstance(o.get("avatarStackViewModel"), dict) else None)
        author = next((t for t in stack if t), "")
        for pre in ("de ", "by ", "De ", "By "):
            author = author.removeprefix(pre)
    if not author:
        found = []
        def own(o):
            if found:
                return
            r = o.get("contentMetadataViewModel")
            if isinstance(r, dict):
                for row in r.get("metadataRows") or []:
                    for p in row.get("metadataParts") or []:
                        t = _text(p.get("text"))
                        if t and t.lower() not in ("lista de reproducción", "playlist", "lista"):
                            found.append(t)
                            return
        _walk(j.get("header") or {}, own)
        author = found[0].removeprefix("de ").removeprefix("by ") if found else ""
    return {"title": title, "author": author}


async def _direct_search_playlists(q: str) -> list[dict]:
    j = await _innertube("www.youtube.com", "search", WEB_CLIENT, {"query": q, "params": PLAYLISTS_FILTER})
    return _parse_playlists(j)


async def _direct_playlist(pid: str, limit: int = 500) -> dict:
    j = await _innertube("www.youtube.com", "browse", WEB_CLIENT, {"browseId": "VL" + pid})
    head = _pl_header(j)
    tracks, token = _parse_pl_videos(j)
    pages = 0
    while token and len(tracks) < limit and pages < 10:
        pages += 1
        c = await _innertube("www.youtube.com", "browse", WEB_CLIENT, {"continuation": token})
        more, token = _parse_pl_videos(c)
        if not more:
            break
        tracks += more
    tracks = _dedupe(tracks)
    if len(tracks) >= 100 and len(tracks) % 100 == 0 and len(tracks) < limit and not token:
        # Se quedó justo en una página entera sin «siguiente»: yt-dlp sí sabe seguir
        try:
            full = await asyncio.to_thread(_playlist_sync, pid, limit)
            if len(full["tracks"]) > len(tracks):
                tracks = full["tracks"]
        except Exception as e:
            print(f"[musicola] lista {pid}: yt-dlp para completarla falló: {e}", flush=True)
    return {**head, "tracks": tracks[:limit]}


def _playlists_sync(q: str) -> list[dict]:
    from urllib.parse import quote
    url = f"https://www.youtube.com/results?search_query={quote(q)}&sp={quote(PLAYLISTS_FILTER)}"
    with yt_dlp.YoutubeDL(_ydl_opts(extract_flat=True, playlistend=20)) as ydl:
        res = ydl.extract_info(url, download=False)
    out = []
    for e in res.get("entries") or []:
        pid = (e or {}).get("id") or ""
        if PL_RE.match(pid) and not ID_RE.match(pid):
            th = (e.get("thumbnails") or [{}])[-1].get("url", "")
            out.append({"id": pid, "title": e.get("title") or "Lista",
                        "author": e.get("channel") or e.get("uploader") or "",
                        "count": e.get("playlist_count"), "thumb": th})
    return out


def _playlist_sync(pid: str, limit: int) -> dict:
    url = f"https://www.youtube.com/playlist?list={pid}"
    with yt_dlp.YoutubeDL(_ydl_opts(extract_flat=True, noplaylist=False, playlistend=limit)) as ydl:
        res = ydl.extract_info(url, download=False)
    tracks = []
    for e in res.get("entries") or []:
        vid = (e or {}).get("id")
        if vid and ID_RE.match(vid):
            tracks.append(_track(vid, e.get("title"), e.get("channel") or e.get("uploader") or "", e.get("duration")))
    return {"title": res.get("title") or "", "author": res.get("channel") or res.get("uploader") or "",
            "tracks": _dedupe(tracks)}


# ---- Inicio: éxitos y novedades de YouTube Music ----
# Estanterías de YouTube Music (listas de éxitos de España, novedades, listas destacadas…):
# solo las que son listas reproducibles (VL…/RDCLAK…/OLAK…).
def _shelf_items(sh: dict) -> list[dict]:
    items = []
    for c in sh.get("contents") or sh.get("items") or []:
        r = (c or {}).get("musicTwoRowItemRenderer") or (c or {}).get("musicResponsiveListItemRenderer")
        if not isinstance(r, dict):
            continue
        pid = ""
        be = ((r.get("navigationEndpoint") or {}).get("browseEndpoint")) or {}
        if (be.get("browseId") or "").startswith("VL"):
            pid = be["browseId"][2:]
        if not pid:
            found = []
            _walk(r, lambda x: found.append(x["watchPlaylistEndpoint"]["playlistId"])
                  if isinstance(x.get("watchPlaylistEndpoint"), dict) and x["watchPlaylistEndpoint"].get("playlistId") else None)
            _walk(r, lambda x: found.append(x["watchEndpoint"]["playlistId"])
                  if isinstance(x.get("watchEndpoint"), dict) and x["watchEndpoint"].get("playlistId")
                  and not x["watchEndpoint"].get("videoId") else None)
            pid = found[0] if found else ""
        if not pid or not PL_RE.match(pid):
            continue
        title = _text(r.get("title"))
        if not title and r.get("flexColumns"):
            title = _text(((r["flexColumns"][0] or {}).get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text"))
        sub = _text(r.get("subtitle"))
        if not sub and len(r.get("flexColumns") or []) > 1:
            sub = _text(((r["flexColumns"][1] or {}).get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text"))
            sub = sub.removeprefix("Lista · ").removeprefix("Playlist · ")
        thumbs = []
        _walk(r.get("thumbnailRenderer") or r.get("thumbnail") or {},
              lambda x: thumbs.extend(x["thumbnails"]) if isinstance(x.get("thumbnails"), list) else None)
        items.append({"id": pid, "title": title or "Lista", "sub": sub, "thumb": _thumb_url(thumbs)})
    seen, out = set(), []
    for it in items:
        if it["id"] not in seen:
            seen.add(it["id"])
            out.append(it)
    return out


def _shelves(j: dict) -> list[dict]:
    out = []

    def look(o):
        sh = o.get("musicCarouselShelfRenderer") or o.get("gridRenderer")
        if not isinstance(sh, dict):
            return
        head = sh.get("header") or {}
        title = ""
        for k in ("musicCarouselShelfBasicHeaderRenderer", "gridHeaderRenderer"):
            if isinstance(head.get(k), dict):
                title = _text(head[k].get("title"))
        items = _shelf_items(sh)
        if len(items) >= 3:
            out.append({"title": title, "items": items[:15]})

    _walk(j, look)
    return out


_home_cache: dict[str, tuple[float, dict]] = {}


# Secciones del Inicio que no dependen del país del servidor: listas de YouTube Music encontradas
# buscando temas en español (FEmusic_home da las del país de la IP: con WARP salían rusas).
HOME_TOPICS = (
    ("Éxitos en España", "éxitos españa"),
    ("Pop en español", "pop en español"),
    ("Reggaetón y urbano", "reggaeton éxitos"),
    ("Rock en español", "rock en español"),
    ("Para la fiesta", "fiesta latina éxitos"),
)


FEATURED_PL_FILTER = "EgeKAQQoADgBagwQDhAKEAMQBBAJEAU="   # listas destacadas de YouTube Music
COMMUNITY_PL_FILTER = "EgeKAQQoAEABagwQDhAKEAMQBBAJEAU="  # listas de la comunidad


async def _music_playlists_for(q: str) -> list[dict]:
    """Listas de YouTube Music para una búsqueda: primero las destacadas (oficiales), si no
    bastan, también las de la comunidad."""
    items = []
    for params in (FEATURED_PL_FILTER, COMMUNITY_PL_FILTER):
        j = await _innertube("music.youtube.com", "search", MUSIC_CLIENT, {"query": q, "params": params})
        def look(o):
            sh = o.get("musicShelfRenderer") or o.get("musicCardShelfRenderer")
            if isinstance(sh, dict):
                items.extend(_shelf_items(sh))
        _walk(j, look)
        if len(items) >= 8:
            break
    seen, out = set(), []
    for it in items:
        if it["id"] not in seen and not it["id"].startswith(_RADIO_PREFIXES):
            seen.add(it["id"])
            out.append(it)
    return out[:12]


async def _music_home() -> dict:
    hit = _home_cache.get("home")
    if hit and hit[0] > time.time():
        return hit[1]
    shelves = []
    # Solo las listas de éxitos (se piden de España); el resto, por temas en español (abajo)
    for bid in ("FEmusic_charts",):
        try:
            body = {"browseId": bid}
            if bid == "FEmusic_charts":  # los de España (si no, YouTube usa el país del servidor)
                body["formData"] = {"selectedValues": ["ES"]}
            j = await _innertube("music.youtube.com", "browse", MUSIC_CLIENT, body)
            got = _shelves(j)
            for sh in got:
                sh["from"] = bid
            shelves += got
        except Exception as e:
            print(f"[musicola] inicio {bid} falló: {e}", flush=True)
    async def topic(title, q):
        try:
            return {"title": title, "from": "tema", "items": await _music_playlists_for(q)}
        except Exception as e:
            print(f"[musicola] inicio «{title}» falló: {e}", flush=True)
            return None
    for sh in await asyncio.gather(*(topic(t, q) for t, q in HOME_TOPICS)):
        if sh and len(sh["items"]) >= 3:
            shelves.append(sh)
    seen, final = set(), []
    for sh in shelves:
        items = [i for i in sh["items"] if i["id"] not in seen]
        if len(items) < 3:
            continue
        seen.update(i["id"] for i in items)
        final.append({**sh, "items": items})
    if not final:  # reserva: búsquedas de listas
        for q, t in (("éxitos españa", "Éxitos en España"), ("novedades música", "Novedades")):
            try:
                pls = await _direct_search_playlists(q)
                if pls:
                    final.append({"title": t, "from": "busqueda", "items": [
                        {"id": p["id"], "title": p["title"], "sub": p["author"], "thumb": p["thumb"]} for p in pls[:12]]})
            except Exception as e:
                print(f"[musicola] inicio (búsqueda) falló: {e}", flush=True)
    data = {"shelves": final[:7]}
    if final:
        _home_cache["home"] = (time.time() + 3600, data)
        # (Sin preparar todas las listas de golpe: tantas peticiones seguidas hacen que YouTube
        # tome al servidor por un robot y lo bloquee. Se cargan al tocarlas.)
    return data


async def _suggest(q: str) -> list[str]:
    j = await _innertube("music.youtube.com", "music/get_search_suggestions", MUSIC_CLIENT, {"input": q})
    out = []

    def look(o):
        r = o.get("searchSuggestionRenderer")
        if isinstance(r, dict):
            t = (((r.get("navigationEndpoint") or {}).get("searchEndpoint")) or {}).get("query") or _text(r.get("suggestion"))
            if t:
                out.append(t)

    _walk(j, look)
    seen, res = set(), []
    for t in out:
        k = t.strip().lower()
        if k and k not in seen:
            seen.add(k)
            res.append(t.strip())
    return res[:8]


_VIDEO_ERRORS = ("edad", "age", "privad", "private", "no está disponible", "unavailable",
                 "not available", "eliminado", "removed", "copyright", "miembros", "members", "en directo", "live")


def _video_specific(msg: str) -> bool:
    m = msg.lower()
    return any(k in m for k in _VIDEO_ERRORS)


def _warp_rotate(route: Route):
    """Pide a warp.sh una identidad WARP nueva (como mucho cada 30 min)."""
    if time.time() - route.last_rotate < 30 * 60:
        return
    route.last_rotate = time.time()
    try:
        open(os.path.join(WARP_DIR, "rotate"), "w").close()
        with open(os.path.join(WARP_DIR, "pid")) as f:
            os.kill(int(f.read().strip()), 15)
        route.up = False
        route.visitor["exp"] = 0
        _warp_check.set()
        print("[musicola] WARP: se pide una identidad nueva", flush=True)
    except Exception as e:
        print(f"[musicola] WARP: no se pudo renovar la identidad ({e})", flush=True)


async def _resolve_any(vid: str, avoid: str | None = None) -> dict:
    """avoid: ruta cuya vía rápida acaba de dar una URL que YouTube rechazó al descargar el resto
    de la canción; se usa otra (otro túnel o yt-dlp con token)."""
    # Vía rápida: primero por la ruta directa y, si YouTube la bloquea, por WARP en la misma petición
    for route in list(ROUTES.values()):
        st = route.fast
        if route.name == avoid or not (route.up and route.api is not None and st.available()):
            continue
        t0 = time.time()
        try:
            data = await _resolve_direct(vid, route)
            st.failures = 0
            route.blocks = 0
            st.ok += 1
            st.total_s += time.time() - t0
            st.last_ok = time.time()
            print(f"[musicola] {vid}: '{st.name}' OK en {time.time() - t0:.1f}s", flush=True)
            return data
        except httpx.TransportError as e:
            st.last_error = f"sin conexión: {type(e).__name__}"
            print(f"[musicola] {vid}: '{st.name}' sin conexión ({type(e).__name__})", flush=True)
            if route.proxy:  # túnel caído: lo revisa el vigilante
                route.up = False
                _warp_check.set()
            continue
        except Exception as e:
            msg = str(e)
            st.last_error = msg[:160]
            if _video_specific(msg):
                # Problema de ESE vídeo (edad, privado...): no dice nada de la vía rápida
                print(f"[musicola] {vid}: '{st.name}' no sirve para este vídeo ({msg[:100]})", flush=True)
                break
            st.failures += 1
            print(f"[musicola] {vid}: '{st.name}' falló en {time.time() - t0:.1f}s ({msg[:150]})", flush=True)
            route.visitor["exp"] = 0  # la próxima vez, identificador de visitante nuevo
            if _is_bot_block(msg):
                # YouTube ha marcado esta salida: no se insiste (insistir alarga el bloqueo).
                # Mientras tanto se usa la otra ruta; la pausa crece si al volver sigue bloqueada.
                route.blocks += 1
                st.paused_until = time.time() + min(30 * 60 * route.blocks, 4 * 3600)
                st.failures = 0
                print(f"[musicola] '{st.name}' bloqueada por YouTube: en pausa "
                      f"{int((st.paused_until - time.time()) / 60)} min", flush=True)
                if route.name == "warp":
                    _warp_rotate(route)
            elif st.failures >= 3:
                st.paused_until = time.time() + 30 * 60
                st.failures = 0
                print(f"[musicola] '{st.name}' en pausa 30 min tras 3 fallos seguidos", flush=True)
    return await _resolve_timed(vid)  # reserva: yt-dlp (directo y por WARP)


async def resolve(vid: str, force: bool = False, avoid: str | None = None) -> dict:
    now = time.time()
    hit = _url_cache.get(vid)
    if hit and not force and hit[0] > now:
        return hit[1]
    # Si ya se está resolviendo (p. ej. por la precarga), se espera a esa misma tarea
    # en vez de lanzar otra: en el plan gratuito la CPU es muy escasa.
    fut = _inflight.get(vid)
    if fut is None or force:
        fut = asyncio.ensure_future(_resolve_any(vid, avoid))
        _inflight[vid] = fut
        fut.add_done_callback(lambda f, v=vid: _inflight.pop(v) if _inflight.get(v) is f else None)
    try:
        data = await asyncio.shield(fut)
    except yt_dlp.utils.DownloadError as e:
        raise HTTPException(502, f"No se pudo obtener el audio: {e}") from e
    _url_cache[vid] = (time.time() + URL_TTL, data)
    _trim(_url_cache, 300)
    return data


def _trim(cache: dict, max_items: int):
    """Evita que las cachés crezcan sin límite (borra las entradas más antiguas)."""
    while len(cache) > max_items:
        cache.pop(next(iter(cache)))


# Solo una extracción a la vez: cada una puede arrancar Deno (JavaScript), que consume
# mucha memoria, y el plan gratuito de Render solo tiene 512 MB.
def _mem_limit_mb() -> int | None:
    try:
        with open("/sys/fs/cgroup/memory.max") as f:
            v = f.read().strip()
        return None if v == "max" else int(v) // 1048576
    except Exception:
        return None


# Con 1 GB o más se preparan 2 canciones a la vez (se puede fijar con EXTRACT_PARALLEL)
_lim = _mem_limit_mb()
EXTRACT_PARALLEL = int(os.environ.get("EXTRACT_PARALLEL", "2" if (_lim or 0) >= 900 else "1"))
_extract_lock = asyncio.Semaphore(EXTRACT_PARALLEL)


async def _resolve_timed(vid: str) -> dict:
    async with _extract_lock:
        t0 = time.time()
        try:
            return await asyncio.to_thread(_resolve_sync, vid)
        finally:
            print(f"[musicola] {vid} resuelto en {time.time() - t0:.1f}s", flush=True)


# ---------- App ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _direct_http
    for route in ROUTES.values():
        route.api = httpx.AsyncClient(http2=False, follow_redirects=True, proxy=route.proxy)
        route.dl = httpx.AsyncClient(timeout=httpx.Timeout(30, read=60), follow_redirects=True, proxy=route.proxy)
    app.state.http = ROUTES["directa"].dl
    _direct_http = ROUTES["directa"].api
    tasks = [asyncio.create_task(_warm_up()), asyncio.create_task(_prefetch_worker())]
    if "warp" in ROUTES:
        tasks.append(asyncio.create_task(_warp_monitor()))
    if "casa" in ROUTES:
        tasks.append(asyncio.create_task(_casa_monitor()))
    if KEEP_ALIVE_URL:
        tasks.append(asyncio.create_task(_keep_alive(app.state.http)))
    yield
    for t in tasks:
        t.cancel()
    for route in ROUTES.values():
        await route.api.aclose()
        await route.dl.aclose()


async def _casa_monitor():
    """Comprueba la salida por tu casa (cada minuto; cada 15 s mientras no responda)."""
    route = ROUTES["casa"]
    await asyncio.sleep(5)
    while True:
        ok, ip = False, ""
        try:
            resp = await route.api.get("https://www.cloudflare.com/cdn-cgi/trace", timeout=10)
            ok = resp.status_code == 200
            m = re.search(r"^ip=(\S+)", resp.text, re.M)
            ip = m.group(1) if m else ""
        except Exception:
            pass
        if ok != route.up or (ok and ip != route.ip):
            print(f"[musicola] CASA: {'conectada, IP ' + ip if ok else 'sin conexión (¿aparato apagado?)'}", flush=True)
        route.up, route.ip = ok, ip if ok else route.ip
        await asyncio.sleep(60 if ok else 15)


async def _warp_monitor():
    """Comprueba que el túnel WARP funciona (cada 5 min, o cada 15 s mientras no haya conexión)."""
    route = ROUTES["warp"]
    await asyncio.sleep(3)
    while True:
        ok, ip = False, ""
        try:
            resp = await route.api.get("https://www.cloudflare.com/cdn-cgi/trace", timeout=8)
            ok = resp.status_code == 200 and bool(re.search(r"^warp=(on|plus)", resp.text, re.M))
            m = re.search(r"^ip=(\S+)", resp.text, re.M)
            ip = m.group(1) if m else ""
        except Exception:
            pass
        if ok != route.up or (ok and ip != route.ip):
            print(f"[musicola] WARP: {'conectado, IP ' + ip if ok else 'sin conexión'}", flush=True)
        route.up, route.ip = ok, ip if ok else route.ip
        _warp_check.clear()
        try:
            await asyncio.wait_for(_warp_check.wait(), timeout=300 if ok else 15)
            await asyncio.sleep(5)  # aviso de túnel caído: se da un momento a que vuelva
        except asyncio.TimeoutError:
            pass


# En Render, el servicio gratuito se duerme tras 15 min sin visitas y tarda ~1 min en despertar.
# Si KEEP_ALIVE no es "0", el propio servidor se visita cada 10 min para no dormirse.
# (Un solo servicio despierto todo el mes cabe en las 750 h gratuitas de Render.)
KEEP_ALIVE_URL = None
if os.environ.get("KEEP_ALIVE", "1") != "0" and os.environ.get("RENDER_EXTERNAL_URL"):
    KEEP_ALIVE_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/") + "/healthz"


async def _keep_alive(client: httpx.AsyncClient):
    while True:
        await asyncio.sleep(600)
        try:
            await client.get(KEEP_ALIVE_URL, timeout=20)
        except Exception:
            pass


async def _warm_up():
    """Al arrancar, resuelve un vídeo cualquiera para que yt-dlp descargue y deje en caché
    el reproductor de YouTube y su reto JavaScript: así la primera canción real va más rápida."""
    await asyncio.sleep(2)
    if DIRECT.available():
        try:
            await _resolve_direct("jNQXAC9IVRw")
            print("[musicola] vía rápida disponible: no hace falta calentar yt-dlp", flush=True)
            return
        except Exception as e:
            print(f"[musicola] vía rápida no disponible al arrancar ({str(e)[:100]})", flush=True)
    try:
        await asyncio.to_thread(_resolve_sync, "jNQXAC9IVRw")
    except Exception as e:
        print(f"[musicola] calentamiento fallido: {e}", flush=True)


app = FastAPI(title="Musicola", lifespan=lifespan)


@app.middleware("http")
async def token_guard(request: Request, call_next):
    if TOKEN and request.url.path.startswith("/api/"):
        given = request.query_params.get("t") or request.headers.get("x-token")
        if given != TOKEN:
            return JSONResponse({"detail": "Token incorrecto"}, status_code=401)
    return await call_next(request)


@app.get("/api/search")
async def search(q: str = Query(..., min_length=1, max_length=200), n: int = Query(20, ge=1, le=40),
                 mode: str = Query("songs", pattern="^(songs|videos)$")):
    key = f"{mode}:{n}:{q.strip().lower()}"
    hit = _search_cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    results = []
    if FAST_DIRECT and _direct_http is not None:
        try:
            results = (await _direct_search(q, songs=mode == "songs"))[:n]  # directo a YouTube (Music)
        except Exception as e:
            print(f"[musicola] búsqueda directa falló, uso yt-dlp: {e}", flush=True)
    if not results:
        try:
            results = await asyncio.to_thread(_search_sync, q, n)
        except yt_dlp.utils.DownloadError as e:
            raise HTTPException(502, f"Error buscando: {e}") from e
    _search_cache[key] = (time.time() + 600, results)
    _trim(_search_cache, 100)
    return results


@app.get("/api/track/{vid}")
async def track_info(vid: str):
    """Título, artista y duración de un vídeo (para enlaces compartidos)."""
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    try:
        j = await _innertube("www.youtube.com", "player", WEB_CLIENT, {"videoId": vid})
        d = j.get("videoDetails") or {}
        if d.get("title"):
            dur = int(d["lengthSeconds"]) if str(d.get("lengthSeconds", "")).isdigit() else None
            return _track(vid, d["title"], d.get("author", ""), dur)
    except Exception as e:
        print(f"[musicola] datos de {vid} (directo) fallaron: {e}", flush=True)

    def via_ytdlp():
        with yt_dlp.YoutubeDL(_ydl_opts(skip_download=True)) as ydl:
            return ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False, process=False)
    try:
        info = await asyncio.to_thread(via_ytdlp)
        return _track(vid, info.get("title"), info.get("channel") or info.get("uploader"), info.get("duration"))
    except Exception as e:
        raise HTTPException(502, f"No se pudo obtener la canción: {e}") from e


_artist_cache: dict[str, tuple[float, dict | None]] = {}   # búsqueda -> artista (o None)
_mix_tasks: dict[str, tuple[float, asyncio.Task]] = {}       # id del artista -> canciones


async def _mix_tracks(artist: dict) -> list[dict]:
    tracks, origin = await _artist_songs(artist)
    if len(tracks) < 10:  # poco: se completa con la búsqueda de canciones
        extra = _by_artist(await _direct_search(artist["name"], songs=True), artist["name"])
        tracks = _dedupe(tracks + extra)
    tracks = _by_artist(_dedupe(tracks), artist["name"])
    print(f"[musicola] mix de {artist['name']}: {len(tracks)} canciones ({origin})", flush=True)
    return tracks


def _mix_task(artist: dict) -> asyncio.Task:
    """Las canciones del artista se preparan por detrás nada más encontrarlo (una vez por hora)."""
    hit = _mix_tasks.get(artist["id"])
    if hit and hit[0] > time.time() and not (hit[1].done() and (hit[1].exception() or not hit[1].result())):
        return hit[1]
    task = asyncio.ensure_future(_mix_tracks(artist))
    task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
    _mix_tasks[artist["id"]] = (time.time() + 3600, task)
    _trim(_mix_tasks, 60)
    return task


@app.get("/api/artist")
async def artist_lookup(q: str = Query(..., min_length=2, max_length=200)):
    """¿La búsqueda es un artista? Rápido (una petición): {id, artist, thumb}, o {} si no.
    Sus canciones empiezan a prepararse ya, para /api/artist/mix."""
    key = q.strip().lower()
    hit = _artist_cache.get(key)
    if hit and hit[0] > time.time():
        artist = hit[1]
    else:
        artist = None
        try:
            artist = await _find_artist(q)
        except Exception as e:
            print(f"[musicola] búsqueda de artista «{q}» falló: {e}", flush=True)
        _artist_cache[key] = (time.time() + (6 * 3600 if artist else 1800), artist)
        _trim(_artist_cache, 300)
    if not artist:
        return {}
    task = _mix_task(artist)
    out = {"id": artist["id"], "artist": artist["name"], "thumb": artist["thumb"]}
    if task.done() and not task.exception():
        out["count"] = len(task.result())
    return out


@app.get("/api/artist/mix")
async def artist_mix(id: str = Query(..., pattern=r"^UC[\w-]{10,40}$"), name: str = Query("", max_length=200),
                     n: int = Query(60, ge=5, le=100)):
    """Las canciones del artista, en el orden de su lista."""
    hit = _mix_tasks.get(id)
    task = hit[1] if hit else _mix_task({"id": id, "name": name, "thumb": ""})
    try:
        tracks = list(await asyncio.shield(task))
    except Exception as e:
        _mix_tasks.pop(id, None)
        raise HTTPException(502, f"No se pudo preparar el mix: {e}") from e
    return {"tracks": tracks[:n]}


_pl_search_cache: dict[str, tuple[float, list]] = {}
_pl_cache: dict[str, tuple[float, dict]] = {}


@app.get("/api/playlists")
async def search_playlists(q: str = Query(..., min_length=1, max_length=200)):
    """Listas de reproducción de YouTube que coinciden con la búsqueda."""
    key = q.strip().lower()
    hit = _pl_search_cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    res = []
    try:
        res = await _direct_search_playlists(q)
    except Exception as e:
        print(f"[musicola] búsqueda de listas directa falló: {e}", flush=True)
    if not res:
        try:
            res = await asyncio.to_thread(_playlists_sync, q)
        except Exception as e:
            raise HTTPException(502, f"Error buscando listas: {e}") from e
    _pl_search_cache[key] = (time.time() + 600, res)
    _trim(_pl_search_cache, 100)
    return res


@app.get("/api/playlist/{pid}")
async def yt_playlist(pid: str, n: int = Query(500, ge=1, le=1000)):
    """Las canciones de una lista de YouTube (todas, hasta n)."""
    if not PL_RE.match(pid):
        raise HTTPException(400, "Lista no válida")
    hit = _pl_cache.get(pid)
    if hit and hit[0] > time.time():
        return {**hit[1], "tracks": hit[1]["tracks"][:n]}
    # Si ya se está cargando (p. ej. la preparación del Inicio), se espera a esa misma carga
    job = _pl_loading.get(pid)
    if job is None:
        job = asyncio.ensure_future(_load_playlist(pid, n))
        _pl_loading[pid] = job
        job.add_done_callback(lambda f, p=pid: _pl_loading.pop(p, None))
    data = await asyncio.shield(job)
    return {**data, "tracks": data["tracks"][:n]}


_pl_loading: dict[str, asyncio.Future] = {}
# Mezclas automáticas de YouTube Music (radio de artista, «mi mix»…): no tienen página de lista
_RADIO_PREFIXES = ("RDAO", "RDEM", "RDAMVM", "RDMM", "RDAT", "RDGM")


async def _load_playlist(pid: str, n: int = 500) -> dict:
    data = None
    if pid.startswith(_RADIO_PREFIXES):
        try:
            t = await _playlist_tracks(pid)
            if t:
                data = {"title": "", "author": "", "tracks": t}
        except Exception as e:
            print(f"[musicola] mezcla {pid} falló: {e}", flush=True)
    try:
        if not data:
            data = await _direct_playlist(pid, n)
    except Exception as e:
        print(f"[musicola] lista {pid} directa falló: {e}", flush=True)
    if not data or not data["tracks"]:
        # Mixes y listas automáticas (RD…): la cola de «siguiente» de YouTube Music
        try:
            t = await _playlist_tracks(pid)
            if t:
                data = {"title": (data or {}).get("title", ""), "author": (data or {}).get("author", ""), "tracks": t}
        except Exception as e:
            print(f"[musicola] lista {pid} (Music) falló: {e}", flush=True)
    if not data or not data["tracks"]:
        try:
            data = await asyncio.to_thread(_playlist_sync, pid, n)
        except Exception as e:
            raise HTTPException(502, f"No se pudo abrir la lista: {e}") from e
    if not data["tracks"]:
        raise HTTPException(404, "La lista está vacía o es privada")
    data = {"id": pid, **data}
    _pl_cache[pid] = (time.time() + 3600, data)
    _trim(_pl_cache, 200)
    return data


async def _warm_home_lists(ids: list[str]):
    """Prepara por detrás las canciones de las listas del Inicio: al pulsarlas, ya están."""
    sem = asyncio.Semaphore(3)

    async def one(pid):
        hit = _pl_cache.get(pid)
        if hit and hit[0] > time.time() + 600:
            return
        async with sem:
            try:
                await yt_playlist(pid, 500)
            except Exception:
                pass
    t0 = time.time()
    await asyncio.gather(*(one(p) for p in ids))
    print(f"[musicola] inicio: {len(ids)} listas preparadas en {time.time() - t0:.1f}s", flush=True)


@app.get("/api/home")
async def home():
    """Éxitos, novedades y listas destacadas de YouTube Music (para la pantalla de Inicio)."""
    return await _music_home()


_suggest_cache: dict[str, tuple[float, list]] = {}


@app.get("/api/suggest")
async def suggest(q: str = Query(..., min_length=1, max_length=100)):
    """Sugerencias mientras escribes (las de YouTube Music)."""
    key = q.strip().lower()
    hit = _suggest_cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    try:
        res = await _suggest(q)
    except Exception as e:
        print(f"[musicola] sugerencias fallaron: {e}", flush=True)
        return []
    _suggest_cache[key] = (time.time() + 600, res)
    _trim(_suggest_cache, 500)
    return res


@app.get("/diag/vista")
async def diag_vista(request: Request, list_: str = Query("", alias="list")):
    d = _decode_shared_list(list_) if list_ else None
    return {"recibido": list_[:40], "largo": len(list_), "query": str(request.url.query)[:80],
            "valido": bool(re.match(r"^[zj][\w-]{10,}$", list_)), "lista": d and {"name": d["name"], "n": len(d["tracks"])}}


@app.get("/diag/inicio")
async def diag_inicio():
    _home_cache.clear()
    prueba = {}
    for params in (FEATURED_PL_FILTER, COMMUNITY_PL_FILTER, None):
        try:
            body = {"query": "pop en español"}
            if params:
                body["params"] = params
            j = await _innertube("music.youtube.com", "search", MUSIC_CLIENT, body)
            from collections import Counter
            keys = Counter()
            _walk(j, lambda o: keys.update(k for k in o if k.endswith("Renderer")))
            got = []
            _walk(j, lambda o: got.extend(_shelf_items(o["musicShelfRenderer"])) if isinstance(o.get("musicShelfRenderer"), dict) else None)
            prueba[params or "sin filtro"] = {"listas": len(got), "primeras": [g["title"] + " | " + g["id"] + " | " + g["sub"] for g in got[:3]],
                                              "tipos": dict(keys.most_common(12))}
        except Exception as e:
            prueba[params or "sin filtro"] = str(e)
    d = await _music_home()
    sug = []
    try:
        sug = await _suggest("estop")
    except Exception as e:
        sug = [f"error: {e}"]
    return {"estanterias": [{"titulo": s["title"], "de": s.get("from"), "n": len(s["items"]),
                             "primeras": [i["title"] + " | " + i["id"] for i in s["items"][:3]]} for s in d["shelves"]],
            "sugerencias_estop": sug, "prueba_temas": prueba}


_radio_cache: dict[str, tuple[float, list]] = {}


@app.get("/api/radio/{vid}")
async def radio(vid: str, n: int = Query(25, ge=1, le=50)):
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    hit = _radio_cache.get(vid)
    if hit and hit[0] > time.time():
        return hit[1][:n]
    results = []
    if FAST_DIRECT and _direct_http is not None:
        try:
            results = (await _direct_radio(vid))[:n]
        except Exception as e:
            print(f"[musicola] radio directa falló, uso yt-dlp: {e}", flush=True)
    if not results:
        results = await asyncio.to_thread(_radio_sync, vid, n)
    if results:
        _radio_cache[vid] = (time.time() + 1800, results)
        _trim(_radio_cache, 100)
    return results


PASS_HEADERS = ("content-length", "content-range", "accept-ranges", "last-modified", "etag")
CHUNK = 64 * 1024


# ---- Almacén de audio en el servidor (como Spotify) ----
# Cada canción se guarda como un archivo con sus primeros N bytes seguidos (de 0 en adelante).
#  - La precarga guarda los primeros ~512 KB (~30 s): al pulsar, el servidor los envía al
#    instante y pide el resto a YouTube mientras tanto.
#  - Al escuchar una canción entera, queda guardada completa: la próxima vez no se pide a YouTube.
# Límite: AUDIO_CACHE_MB (300 por defecto); al llenarse se borra lo escuchado hace más tiempo.
class AudioStore:
    def __init__(self, folder: str, max_bytes: int):
        self.dir = folder
        self.max = max_bytes
        self.meta: dict[str, dict] = {}   # id -> {"total": int, "mime": str, "used": float}
        self.writing: set[str] = set()    # ids con una escritura en curso (solo una a la vez)
        try:
            os.makedirs(folder, exist_ok=True)
            for f in os.listdir(folder):  # empieza limpio: sin metadatos no sabemos qué hay
                os.remove(os.path.join(folder, f))
            self.enabled = True
        except OSError:
            self.enabled = False

    def path(self, vid: str) -> str:
        return os.path.join(self.dir, vid)

    def have(self, vid: str) -> int:
        """Bytes seguidos guardados desde el principio."""
        try:
            return os.path.getsize(self.path(vid)) if vid in self.meta else 0
        except OSError:
            return 0

    def info(self, vid: str):
        m = self.meta.get(vid)
        if m:
            m["used"] = time.time()
        return m

    def remember(self, vid: str, total: int | None, mime: str):
        if total:
            m = self.meta.setdefault(vid, {"total": total, "mime": mime, "used": time.time()})
            m["total"], m["mime"] = total, mime

    def forget(self, vid: str):
        self.meta.pop(vid, None)
        try:
            os.remove(self.path(vid))
        except OSError:
            pass

    def size(self) -> int:
        return sum(self.have(v) for v in list(self.meta))

    def evict(self):
        total = self.size()
        for vid in sorted(self.meta, key=lambda v: self.meta[v]["used"]):
            if total <= self.max:
                break
            if vid in self.writing:
                continue
            total -= self.have(vid)
            self.forget(vid)


AUDIO = AudioStore(os.environ.get("AUDIO_CACHE_DIR", "/tmp/musicola-audio"),
                   int(os.environ.get("AUDIO_CACHE_MB", "300")) * 1024 * 1024)
PREFETCH_BYTES = 512 * 1024  # ~3 fragmentos de 10 s: lo que Safari (HLS) descarga antes de empezar


def _parse_range(h: str | None):
    m = re.fullmatch(r"bytes=(\d+)-(\d*)", (h or "").strip())
    if not m:
        return 0, None
    return int(m.group(1)), (int(m.group(2)) if m.group(2) else None)


_last_via: dict[str, str] = {}


def _reject(route: Route):
    """YouTube rechaza el resto de una canción por la vía rápida de esta ruta (da el principio y
    corta: lo hace con las IP que tiene marcadas). Si pasa a menudo, se aparta 30 min y las
    canciones se piden por otra vía desde el principio."""
    now = time.time()
    route.rejected = [t for t in route.rejected if t > now - 600] + [now]
    if len(route.rejected) >= 3:
        route.rejected = []
        route.fast.paused_until = now + 30 * 60
        route.fast.last_error = "YouTube corta las canciones a mitad por esta vía"
        print(f"[musicola] '{route.fast.name}' en pausa 30 min: YouTube corta las canciones a mitad", flush=True)


def _block_route_audio(route: Route):
    """YouTube no deja bajar el audio por esta salida (403 aunque la URL es nueva): se aparta la
    salida entera 30 min (vía rápida y yt-dlp), si queda otra que funcione."""
    proxy = route.proxy
    others = [st for st in STRATEGIES if st.proxy != proxy and st.available()] + \
             [r.fast for r in ROUTES.values() if r is not route and r.up and r.fast.available()]
    if not others:
        return  # es la única salida: mejor seguir intentándolo que quedarse sin música
    until = time.time() + 30 * 60
    msg = "YouTube no deja bajar el audio por esta salida (403)"
    for st in [route.fast] + [st for st in STRATEGIES if st.proxy == proxy]:
        st.paused_until = max(st.paused_until, until)
        st.last_error = msg
    # Las URLs guardadas de esta salida tampoco sirven
    for v, (exp, d) in list(_url_cache.items()):
        if (d.get("via") or "directa") == route.name or d.get("route") == route.name:
            _url_cache.pop(v, None)
    print(f"[musicola] salida '{route.name}' apartada 30 min: {msg}", flush=True)


async def _open_upstream(client: httpx.AsyncClient, vid: str, start: int, end: int | None):
    """Abre la descarga desde YouTube a partir de 'start'. Si YouTube la rechaza (URL caducada, o
    IP marcada que solo deja bajar el principio), se pide una URL nueva por OTRA vía."""
    avoid = None
    for attempt in range(3):
        info = await resolve(vid, force=attempt > 0, avoid=avoid)
        headers = dict(info["headers"])
        headers["Range"] = f"bytes={start}-{'' if end is None else end}"
        # Las URLs de YouTube solo valen para la IP que las pidió: se descarga por la misma ruta
        route = ROUTES.get(info.get("via") or "directa") or ROUTES["directa"]
        client = route.dl
        try:
            up = await client.send(client.build_request("GET", info["url"], headers=headers), stream=True)
        except httpx.TransportError:
            if route.proxy:
                route.up = False
                _warp_check.set()
            avoid = route.name if info.get("via") else avoid
            if attempt < 2:
                continue
            raise HTTPException(502, "No se pudo conectar con YouTube")
        if up.status_code in (403, 410) and attempt < 2:
            await up.aclose()
            # La primera vez al principio puede ser solo una URL caducada (misma vía); a mitad de
            # canción, o si se repite, es la vía la que no sirve: se cambia.
            if (start > 0 or attempt > 0) and info.get("via"):
                avoid = info["via"]
                if up.status_code == 403:
                    _reject(route)
            if attempt > 0 and up.status_code == 403:
                # Dos URLs seguidas rechazadas por la misma salida: es la salida, no la URL
                _block_route_audio(route)
            print(f"[musicola] {vid}: YouTube rechazó la descarga desde {start} ({up.status_code}, "
                  f"vía {info.get('via') or 'yt-dlp'}); se reintenta" + (f" sin '{avoid}'" if avoid else ""), flush=True)
            continue
        if up.status_code >= 400:
            await up.aclose()
            raise HTTPException(502, f"YouTube respondió {up.status_code} (intento {attempt + 1})")
        total = None
        cr = up.headers.get("content-range", "")
        if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
            total = int(cr.rsplit("/", 1)[1])
        elif up.status_code == 200 and up.headers.get("content-length", "").isdigit():
            total = int(up.headers["content-length"])
        old = AUDIO.meta.get(vid)
        if start > 0 and total and old and old["total"] != total and attempt < 2:
            # La otra vía ha dado otra versión del archivo: no se puede empalmar con lo ya enviado
            await up.aclose()
            continue
        AUDIO.remember(vid, total, info["mime"])
        _last_via[vid] = (info.get("via") or "yt-dlp") + (f" (intento {attempt + 1})" if attempt else "")
        return up, info, total
    raise HTTPException(502, "No se pudo abrir el audio")


async def _relay(up: httpx.Response, vid: str, offset: int, limit: int | None):
    """Reenvía bytes de YouTube y, si continúan justo donde acaba lo guardado, los guarda también."""
    write = (AUDIO.enabled and vid in AUDIO.meta and vid not in AUDIO.writing
             and offset == AUDIO.have(vid))
    f = None
    if write:
        AUDIO.writing.add(vid)
        f = open(AUDIO.path(vid), "ab")
    sent = 0
    try:
        async for chunk in up.aiter_bytes(CHUNK):
            if limit is not None and sent + len(chunk) > limit:
                chunk = chunk[: limit - sent]
            if f:
                f.write(chunk)
                f.flush()  # visible al momento para quien esté leyendo el archivo a la vez
            sent += len(chunk)
            yield chunk
            if limit is not None and sent >= limit:
                break
    finally:
        if f:
            f.close()
            AUDIO.writing.discard(vid)
            AUDIO.evict()
        await up.aclose()


def _read_file(vid: str, start: int, end_excl: int):
    with open(AUDIO.path(vid), "rb") as f:
        f.seek(start)
        left = end_excl - start
        while left > 0:
            data = f.read(min(CHUNK, left))
            if not data:
                break
            left -= len(data)
            yield data


# ---- HLS para Safari ----
# El audio de YouTube viene troceado en fragmentos (MP4 fragmentado). Chrome lo reproduce
# directamente, pero Safari recorre TODOS los fragmentos antes de empezar (unos 6 s).
# Solución: dar a Safari una lista HLS (su formato nativo) que dice dónde está cada fragmento,
# sacada del índice "sidx" que YouTube pone al principio del archivo. Así Safari pide el
# primer fragmento y empieza a sonar, sin recorrer nada.
import struct
import mp4split


def _mp4_index(head: bytes):
    """Devuelve (fin_de_cabecera, [(offset, tamaño, segundos), ...]) a partir del índice sidx."""
    i, init_end = 0, None
    while i + 8 <= len(head):
        size, typ = struct.unpack(">I4s", head[i:i + 8])
        if size == 1 and i + 16 <= len(head):
            size = struct.unpack(">Q", head[i + 8:i + 16])[0]
        if size < 8:
            return None
        if typ == b"sidx":
            if i + size > len(head):
                return None
            init_end = init_end or i
            b = head[i + 8:i + size]
            version = b[0]
            timescale = struct.unpack(">I", b[8:12])[0]
            if version == 0:
                first_offset = struct.unpack(">I", b[16:20])[0]
                p = 20
            else:
                first_offset = struct.unpack(">Q", b[20:28])[0]
                p = 28
            count = struct.unpack(">H", b[p + 2:p + 4])[0]
            p += 4
            offset = i + size + first_offset
            segs = []
            for _ in range(count):
                ref, dur = struct.unpack(">II", b[p:p + 8])
                p += 12
                if ref >> 31:  # referencia a otro índice: no soportado
                    return None
                length = ref & 0x7FFFFFFF
                segs.append((offset, length, dur / timescale))
                offset += length
            return init_end, segs
        if typ == b"moof":
            return None  # fragmentos sin índice previo
        if typ in (b"ftyp", b"moov", b"free", b"styp"):
            pass
        i += size
    return None


_hls_cache: dict[str, list] = {}


def _hls_parts(vid: str, init_end: int, segs: list):
    """Trozos de ~2 s del primer fragmento (o None si no se puede: se usa el fragmento entero)."""
    if vid in _hls_cache:
        return _hls_cache[vid]
    parts = None
    off, length, _ = segs[0]
    if AUDIO.have(vid) >= off + length:
        try:
            with open(AUDIO.path(vid), "rb") as f:
                buf = f.read(off + length)
            res = mp4split.split_first_fragment(buf, init_end, off, length, 2.0)
            parts = res[0] if res else None
        except Exception as e:
            print(f"[musicola] no se pudo trocear {vid}: {e}", flush=True)
    _hls_cache[vid] = parts
    _trim(_hls_cache, 60)
    return parts


@app.get("/api/hls/{vid}/p{n}.m4s")
async def hls_part(vid: str, n: int):
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    parts = _hls_cache.get(vid)
    if not parts or not (0 <= n < len(parts)):
        raise HTTPException(404, "Trozo no disponible")
    return Response(parts[n][0], media_type="audio/mp4", headers={"cache-control": "no-store"})


@app.get("/api/hls/{vid}.m3u8")
async def hls_playlist(vid: str, request: Request):
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    if AUDIO.have(vid) < 16384:
        await _prefetch_audio(vid)  # la cabecera y el índice están en los primeros KB
        for _ in range(200):  # por si otra precarga lo está escribiendo
            if AUDIO.have(vid) >= 16384 or vid not in AUDIO.writing:
                break
            await asyncio.sleep(0.02)
    have = AUDIO.have(vid)
    if have < 1024:
        raise HTTPException(502, "No se pudo obtener el audio")
    with open(AUDIO.path(vid), "rb") as f:
        head = f.read(min(have, PREFETCH_BYTES))
    idx = _mp4_index(head)
    if not idx:
        raise HTTPException(415, "Este audio no tiene índice: se usa la reproducción normal")
    init_end, segs = idx
    tok = request.query_params.get("t")
    q = f"?t={tok}" if tok else ""
    uri = f"/api/stream/{vid}" + q
    # El primer fragmento (~10 s) se trocea en partes de ~2 s: Safari arranca bajando menos datos
    parts = _hls_parts(vid, init_end, segs)
    lines = [
        "#EXTM3U", "#EXT-X-VERSION:7",
        f"#EXT-X-TARGETDURATION:{max(1, int(max(d for _, _, d in segs) + 0.999))}",
        "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS",
        f'#EXT-X-MAP:URI="{uri}",BYTERANGE="{init_end}@0"',
    ]
    rest = segs
    if parts:
        for n, (_, dur) in enumerate(parts):
            lines += [f"#EXTINF:{dur:.3f},", f"/api/hls/{vid}/p{n}.m4s{q}"]
        rest = segs[1:]
    for off, length, dur in rest:
        lines += [f"#EXTINF:{dur:.3f},", f"#EXT-X-BYTERANGE:{length}@{off}", uri]
    lines.append("#EXT-X-ENDLIST")
    return Response("\n".join(lines) + "\n", media_type="application/vnd.apple.mpegurl",
                    headers={"cache-control": "no-store"})


# ---- Diagnóstico: qué piden los navegadores y cuánto tarda (página /debug) ----
import collections
_debug_server = collections.deque(maxlen=80)
_debug_client = collections.deque(maxlen=40)


def _browser_name(ua: str) -> str:
    if "iPhone" in ua or "iPad" in ua:
        return "Chrome iPhone" if "CriOS" in ua else "Safari iPhone"
    if "Android" in ua:
        return "Android"
    if "Edg/" in ua:
        return "Edge"
    if "Chrome/" in ua:
        return "Chrome"
    if "Safari/" in ua:
        return "Safari Mac"
    return ua[:30]


def _traced(gen, entry: dict, t0: float):
    async def wrapped():
        n = 0
        try:
            async for chunk in gen:
                if n == 0:
                    entry["primer_byte_ms"] = round((time.time() - t0) * 1000)
                n += len(chunk)
                yield chunk
        except BaseException as e:
            entry["error"] = (getattr(e, "detail", None) or str(e) or type(e).__name__)[:160]
            raise
        finally:
            entry["ruta"] = _last_via.get(entry.get("video"), "")
            entry["kb_enviados"] = n // 1024
            entry["total_ms"] = round((time.time() - t0) * 1000)
    return wrapped()


@app.get("/api/stream/{vid}")
async def stream(vid: str, request: Request):
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    try:
        return await _stream(vid, request)
    except HTTPException as e:
        if _debug_server and _debug_server[0].get("video") == vid and "origen" not in _debug_server[0]:
            _debug_server[0]["error"] = str(e.detail)[:160]
        raise


async def _stream(vid: str, request: Request):
    client: httpx.AsyncClient = request.app.state.http
    start, end = _parse_range(request.headers.get("range"))
    t0 = time.time()
    entry = {"hora": time.strftime("%H:%M:%S"), "video": vid,
             "navegador": _browser_name(request.headers.get("user-agent", "")),
             "rango": request.headers.get("range", "(todo)"), "guardado_kb": AUDIO.have(vid) // 1024}
    _debug_server.appendleft(entry)
    # Si piden el principio de una canción no guardada, se guardan primero sus primeros segundos
    # y se contesta desde ahí. Safari (iPhone) y otros navegadores móviles piden el audio en
    # varias peticiones seguidas (primero 2 bytes, luego el resto): así solo la primera va a
    # YouTube y las demás salen al instante del almacén.
    if AUDIO.enabled and start < PREFETCH_BYTES and AUDIO.have(vid) <= start:
        # Se lanza la precarga (si no estaba en marcha) y se responde en cuanto llega el
        # primer trozo, sin esperar a los 256 KB enteros: el resto se envía según llega.
        task = None
        if vid not in AUDIO.writing:
            task = asyncio.create_task(_prefetch_audio(vid))
        for _ in range(300):  # hasta 15 s
            if AUDIO.have(vid) > start or (task and task.done()):
                break
            if not task and vid not in AUDIO.writing:
                break
            await asyncio.sleep(0.02)

    meta = AUDIO.info(vid)
    have = AUDIO.have(vid)

    # 1) Lo pedido empieza dentro de lo guardado: se envía al instante y el resto, de YouTube
    if meta and start < have:
        total = meta["total"]
        last = total - 1 if end is None else min(end, total - 1)
        headers = {"content-range": f"bytes {start}-{last}/{total}", "accept-ranges": "bytes",
                   "content-length": str(last - start + 1), "cache-control": "no-store"}

        async def body():
            pos = start
            # Lo guardado, siguiendo el archivo mientras la precarga lo va llenando
            while pos <= last:
                avail = min(AUDIO.have(vid), last + 1)
                if avail > pos:
                    for chunk in _read_file(vid, pos, avail):
                        yield chunk
                    pos = avail
                    continue
                if vid not in AUDIO.writing:
                    break
                await asyncio.sleep(0.02)
            from_file_end = pos
            if from_file_end <= last:  # falta el resto: se pide a YouTube desde donde acaba lo guardado
                up, _, _ = await _open_upstream(client, vid, from_file_end, last)
                async for chunk in _relay(up, vid, from_file_end, last - from_file_end + 1):
                    yield chunk

        entry["origen"] = "almacén" + (" + YouTube" if have <= last else "")
        entry["espera_ms"] = round((time.time() - t0) * 1000)
        return StreamingResponse(_traced(body(), entry, t0), status_code=206, media_type=meta["mime"], headers=headers)

    # 2) Nada guardado en ese punto: directo de YouTube (guardando si continúa lo que ya hay)
    up, info, total = await _open_upstream(client, vid, start, end)
    out_headers = {k: up.headers[k] for k in PASS_HEADERS if k in up.headers}
    out_headers.setdefault("accept-ranges", "bytes")
    out_headers["cache-control"] = "no-store"
    entry["origen"] = "YouTube"
    entry["espera_ms"] = round((time.time() - t0) * 1000)
    return StreamingResponse(_traced(_relay(up, vid, start, None), entry, t0), status_code=up.status_code,
                             media_type=info["mime"], headers=out_headers)


async def _prefetch_audio(vid: str):
    """Guarda en el servidor los primeros segundos de audio de una canción."""
    if not AUDIO.enabled or AUDIO.have(vid) >= PREFETCH_BYTES or vid in AUDIO.writing:
        return
    try:
        have = AUDIO.have(vid)
        up, _, _ = await _open_upstream(app.state.http, vid, have, PREFETCH_BYTES - 1)
        async for _ in _relay(up, vid, have, PREFETCH_BYTES - have):
            pass
    except Exception as e:
        print(f"[musicola] precarga de audio de {vid} falló: {str(e)[:120]}", flush=True)


@app.get("/api/prefetch/{vid}")
async def prefetch(vid: str, audio: int = 0):
    """Resuelve la URL del audio por adelantado (para que la siguiente canción empiece al instante)."""
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    # La precarga nunca compite con lo que el usuario está escuchando:
    # si ya hay una extracción en marcha (o ya está en caché), no hace nada.
    busy = _extract_lock.locked() and not DIRECT.available()  # la vía rápida apenas consume
    if busy:
        return {"ok": True, "skipped": True}
    if audio:  # además de la URL, los primeros segundos de audio
        asyncio.create_task(_prefetch_audio(vid))
        return {"ok": True, "audio": True}
    hit = _url_cache.get(vid)
    if (hit and hit[0] > time.time()) or vid in _inflight:
        return {"ok": True, "skipped": True}
    asyncio.create_task(_safe_resolve(vid))
    return {"ok": True}


# ---- Cola de precarga (como Spotify: prepara todo lo que tienes a la vista) ----
# Se procesa de una en una, así lo que el usuario pulsa nunca espera detrás de muchas
# precargas (como mucho, detrás de la que está en curso). Lo último pedido va primero.
_pending: list[str] = []
_pending_event = asyncio.Event()
MAX_PENDING = 12


def _enqueue_prefetch(ids: list[str]):
    ids = [v for v in ids if ID_RE.match(v) and AUDIO.have(v) < PREFETCH_BYTES]
    rest = [v for v in _pending if v not in ids]
    _pending[:] = (ids + rest)[:MAX_PENDING]
    if _pending:
        _pending_event.set()


def _youtube_blocking() -> bool:
    """¿YouTube nos está pidiendo "demostrar que no somos un bot"? Entonces no hay que insistir."""
    fast = [r.fast for r in ROUTES.values()]
    errs = [st.last_error.lower() for st in [*fast, *STRATEGIES] if st.last_error]
    vias_ok = any(r.up and r.fast.available() for r in ROUTES.values()) or any(st.available() for st in STRATEGIES)
    return (not vias_ok) and any("bot" in e for e in errs)


async def _prefetch_worker():
    while True:
        await _pending_event.wait()
        while _pending:
            if _youtube_blocking():
                # YouTube nos ha bloqueado: se descartan las precargas para no empeorarlo
                _pending.clear()
                break
            vid = _pending.pop(0)
            if AUDIO.have(vid) >= PREFETCH_BYTES or vid in AUDIO.writing:
                continue
            await _prefetch_audio(vid)
            # Ritmo prudente: muchas peticiones seguidas desde una IP hacen que YouTube nos tome por bot
            await asyncio.sleep(1.0)
        _pending_event.clear()


@app.get("/api/prefetch_many")
async def prefetch_many(ids: str = Query(..., max_length=2000)):
    """Precarga los primeros segundos de varias canciones, en el orden recibido."""
    _enqueue_prefetch([v for v in ids.split(",") if v][:MAX_PENDING])
    return {"ok": True, "pendientes": len(_pending)}


async def _safe_resolve(vid: str):
    try:
        await resolve(vid)
    except Exception:
        pass


COOKIES_PAGE = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Musicola · Cookies</title>
<style>body{font:15px system-ui,sans-serif;background:#0f0f12;color:#ececf1;max-width:720px;margin:0 auto;padding:20px}
textarea,input{width:100%;box-sizing:border-box;background:#18181d;color:#ececf1;border:1px solid #2a2a31;border-radius:8px;padding:10px;font:12px monospace}
textarea{height:300px}button{margin-top:12px;background:#ff4d6d;color:#fff;border:0;border-radius:8px;padding:10px 18px;font-size:15px}
p{color:#8b8b96}#r{margin-top:12px}a{color:#ff4d6d}</style></head><body>
<h2>Actualizar cookies de YouTube</h2>
<p>Exporta las cookies en una ventana de incógnito (extensión «Get cookies.txt LOCALLY»), ciérrala y pega aquí el contenido del archivo.</p>
<p>Estado actual: <b>__ESTADO__</b></p>
<input id="t" type="password" placeholder="Contraseña de Musicola"><br><br>
<textarea id="c" placeholder="# Netscape HTTP Cookie File ..."></textarea>
<button onclick="enviar()">Guardar cookies</button><div id="r"></div>
<p><a href="/">← Volver a Musicola</a></p>
<script>
document.getElementById("t").value = localStorage.getItem("token") || "";
async function enviar(){
  const t=document.getElementById("t").value.trim(), r=document.getElementById("r");
  const res=await fetch("/api/cookies?t="+encodeURIComponent(t),{method:"POST",headers:{"Content-Type":"text/plain"},body:document.getElementById("c").value});
  const j=await res.json().catch(()=>({}));
  r.textContent = res.ok ? "✔ Cookies guardadas. Ya puedes volver a la música." : "Error: "+(j.detail||res.status);
  if(res.ok){localStorage.setItem("token",t);document.getElementById("c").value="";}
}
</script></body></html>"""


@app.get("/cookies")
async def cookies_page():
    estado = "sin cookies"
    if COOKIE_FILE:
        estado = "cookies cargadas" + (" (guardadas en disco permanente)" if PERSISTENT else " (se pierden al reiniciar)")
    return HTMLResponse(COOKIES_PAGE.replace("__ESTADO__", estado))


@app.post("/api/cookies")
async def upload_cookies(request: Request):
    if not TOKEN:
        raise HTTPException(403, "Define MUSICOLA_TOKEN en el servidor para poder subir cookies")
    text = (await request.body()).decode("utf-8", "replace")
    if len(text) > 500_000 or not _looks_like_cookies(text):
        raise HTTPException(400, "Eso no parece un cookies.txt de YouTube")
    _set_cookies(text)
    _url_cache.clear()
    for st in [DIRECT, *STRATEGIES, FALLBACK]:
        st.failures, st.paused_until = 0, 0.0
    return {"ok": True, "persistente": PERSISTENT}


@app.post("/api/debug/client")
async def debug_client(request: Request):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(400, "JSON no válido")
    data["navegador"] = _browser_name(request.headers.get("user-agent", ""))
    data["hora"] = time.strftime("%H:%M:%S")
    _debug_client.appendleft({k: data[k] for k in list(data)[:20]})
    return {"ok": True}


@app.get("/api/debug")
async def debug_data():
    return {"reproductor": list(_debug_client), "servidor": list(_debug_server)}


@app.get("/debug")
async def debug_page():
    return FileResponse(os.path.join(STATIC_DIR, "debug.html"))


@app.get("/healthz")
async def healthz(request: Request):
    pot = None
    if POT_ENABLED:
        try:
            r = await request.app.state.http.get(POT_URL + "/ping", timeout=3)
            pot = r.status_code == 200
        except Exception:
            pot = False
    return {
        "generador_tokens": pot,
        "ok": True,
        "cookies": bool(COOKIE_FILE),
        "disco_permanente": PERSISTENT,
        "estrategias": {
            st.name: ("activa" if st.available() else "en pausa" if st.enabled else "desactivada")
            + f" ({st.ok} OK" + (f", media {st.total_s / st.ok:.1f}s" if st.ok else "") + ")"
            for st in [*(r.fast for r in ROUTES.values()), *STRATEGIES, FALLBACK]
        },
        "ultimos_errores": {st.name: st.last_error
                            for st in [*(r.fast for r in ROUTES.values()), *STRATEGIES, FALLBACK] if st.last_error},
        "casa": ("no configurada" if "casa" not in ROUTES else
                 f"conectada (IP {ROUTES['casa'].ip})" if ROUTES["casa"].up else "sin conexión"),
        "warp": ("desactivado" if "warp" not in ROUTES else
                 f"conectado (IP {ROUTES['warp'].ip})" if ROUTES["warp"].up else "sin conexión"),
        "precargas_pendientes": len(_pending),
        "memoria_mb": _mem_mb(),
        "audio_guardado": f"{len(AUDIO.meta)} canciones, {AUDIO.size() // 1048576} MB de {AUDIO.max // 1048576} MB"
        if AUDIO.enabled else "desactivado",
        "memoria_limite_mb": _lim,
        "en_paralelo": EXTRACT_PARALLEL,
    }


def _mem_mb():
    try:
        with open("/sys/fs/cgroup/memory.current") as f:  # memoria total del contenedor
            return round(int(f.read()) / 1048576)
    except Exception:
        return None


# Digital Asset Links: permite que Android abra los enlaces de Musicola directamente en el APK
ASSET_LINKS = [{
    "relation": ["delegate_permission/common.handle_all_urls"],
    "target": {"namespace": "android_app", "package_name": "com.musicola.app",
               "sha256_cert_fingerprints": ["97:D5:D4:26:74:88:7D:2E:49:F4:4B:1E:83:15:D1:3D:22:55:96:75:57:5B:67:F8:56:E9:21:1F:D2:65:89:EA"]},
}]


_diag_cache = {"t": 0.0, "data": None}


@app.get("/diag/rutas")
async def diag_rutas(v: str = "jNQXAC9IVRw"):
    """Prueba cada ruta de salida de principio a fin: pedir una canción a YouTube y bajar su primer KB."""
    if not ID_RE.match(v):
        raise HTTPException(400, "ID no válido")
    if _diag_cache["data"] and time.time() - _diag_cache["t"] < 60:
        return _diag_cache["data"]
    out = {}
    for route in ROUTES.values():
        res = {"conectada": route.up, "ip": route.ip or None}
        if route.up and route.api is not None:
            t0 = time.time()
            try:
                info = await _resolve_direct(v, route)
                res["youtube"] = f"OK en {time.time() - t0:.1f}s"
                t1 = time.time()
                r = await route.dl.get(info["url"], headers={**info["headers"], "Range": "bytes=0-1023"})
                res["audio"] = (f"OK en {time.time() - t1:.1f}s" if r.status_code in (200, 206) and r.content
                                else f"error {r.status_code}")
            except Exception as e:
                res["youtube"] = f"falló: {str(e)[:140] or type(e).__name__}"
        out[route.name] = res
    _diag_cache.update(t=time.time(), data=out)
    return out


@app.get("/diag/listas")
async def diag_listas(q: str = "rock en español", pid: str = ""):
    """Para comprobar la lectura de listas: qué devuelve YouTube y qué se entiende."""
    from collections import Counter
    out = {}
    try:
        j = await _innertube("www.youtube.com", "search", WEB_CLIENT, {"query": q, "params": PLAYLISTS_FILTER})
        keys = Counter()
        _walk(j, lambda o: keys.update(k for k in o if k.endswith(("Renderer", "ViewModel"))))
        pls = _parse_playlists(j)
        out["busqueda"] = {"listas": len(pls), "primeras": pls[:3], "tipos": dict(keys.most_common(25))}
        pid = pid or (pls[0]["id"] if pls else "")
    except Exception as e:
        out["busqueda"] = {"error": str(e)}
    if pid:
        try:
            j = await _innertube("www.youtube.com", "browse", WEB_CLIENT, {"browseId": "VL" + pid})
            keys = Counter()
            _walk(j, lambda o: keys.update(k for k in o if k.endswith(("Renderer", "ViewModel"))))
            t, tok = _parse_pl_videos(j)
            paths = []
            def find(o, path=""):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if "ontinuation" in k or k == "token":
                            paths.append(path + "/" + k)
                        find(v, path + "/" + k)
                elif isinstance(o, list):
                    for i, v in enumerate(o[:3] + o[-2:] if len(o) > 5 else o):
                        find(v, path + "[]")
            find(j)
            full = await _direct_playlist(pid, 300)
            out["lista"] = {"id": pid, "cabecera": _pl_header(j), "primera_pagina": len(t), "continuacion": bool(tok),
                            "total": len(full["tracks"]), "primeras": full["tracks"][:3], "rutas_continuacion": sorted(set(paths))[:40], "tipos": dict(keys.most_common(25))}
        except Exception as e:
            out["lista"] = {"error": str(e)}
    return out


@app.get("/diag/continuar")
async def diag_continuar(v: str = "kJQP7kiw5Fk", extra: bool = False):
    """Lo mismo que hace el navegador al empezar una canción: pedir la URL, bajar el principio y
    luego seguir desde el medio MB. Dice por qué vía y qué responde YouTube."""
    if not ID_RE.match(v):
        raise HTTPException(400, "ID no válido")
    try:
        info = await resolve(v, force=True)
    except HTTPException as e:
        return {"resolver": f"falló: {e.detail}"}
    q = parse_qs(urlsplit(info["url"]).query)
    out = {"resolver": {"via": info.get("via") or "yt-dlp", "itag": (q.get("itag") or [None])[0],
                        "clen": (q.get("clen") or [None])[0], "ip_en_url": (q.get("ip") or [None])[0],
                        "token": "sí" if q.get("pot") else "no"}}
    route = ROUTES.get(info.get("via") or "directa") or ROUTES["directa"]
    clen = int((q.get("clen") or ["0"])[0] or 0)
    pruebas = [("principio", "bytes=0-262143"), ("continuacion", "bytes=524288-786431"), ("hasta_el_final", "bytes=524288-")]
    if extra:
        pruebas += [("desde_0_sin_fin", "bytes=0-"), ("repite_continuacion", "bytes=524288-786431"),
                    ("hasta_el_final_con_fin", f"bytes=524288-{clen - 1}" if clen else "bytes=524288-"),
                    ("trozo_grande", "bytes=1048576-3145727")]
    for name, rng in pruebas:
        t0 = time.time()
        try:
            async with route.dl.stream("GET", info["url"], headers={**info["headers"], "Range": rng}) as r:
                got = 0
                async for chunk in r.aiter_bytes():
                    got += len(chunk)
                    if got >= 262144:
                        break
                out[name] = f"{r.status_code} · {got // 1024} KB en {time.time() - t0:.2f}s"
        except Exception as e:
            out[name] = f"falló: {type(e).__name__}: {str(e)[:120]}"
    return out


@app.get("/.well-known/assetlinks.json")
async def assetlinks():
    return JSONResponse(ASSET_LINKS)


def _decode_shared_list(code: str) -> dict | None:
    """Enlace de lista de Musicola (?list=z…/j…): nombre y canciones, para la vista previa."""
    import base64
    import zlib
    try:
        raw = base64.urlsafe_b64decode(code[1:] + "=" * (-len(code[1:]) % 4))
        if code[0] == "z":
            raw = zlib.decompress(raw, -15)
        d = json.loads(raw.decode())
        tracks = [t for t in d.get("t") or [] if isinstance(t, list) and t and ID_RE.match(str(t[0]))]
        return {"name": str(d.get("n") or "Lista compartida")[:80], "tracks": tracks}
    except Exception:
        return None


def _og(title: str, desc: str, image: str, url: str) -> str:
    from html import escape as e
    return (f'<meta property="og:type" content="music.song">\n'
            f'  <meta property="og:site_name" content="Musicola">\n'
            f'  <meta property="og:title" content="{e(title)}">\n'
            f'  <meta property="og:description" content="{e(desc)}">\n'
            f'  <meta property="og:image" content="{e(image)}">\n'
            f'  <meta property="og:image:width" content="480">\n  <meta property="og:image:height" content="360">\n'
            f'  <meta property="og:url" content="{e(url)}">\n'
            f'  <meta name="twitter:card" content="summary_large_image">\n'
            f'  <meta name="description" content="{e(desc)}">\n')


@app.get("/")
async def index(request: Request, v: str = "", list_: str = Query("", alias="list")):
    """La web. Con ?v= (canción) o ?list= (lista) lleva la vista previa para WhatsApp, Telegram…"""
    path = os.path.join(STATIC_DIR, "index.html")
    og = ""
    base = str(request.base_url).rstrip("/").replace("http://", "https://")
    try:
        if v and ID_RE.match(v):
            title, channel = "", ""
            try:
                t = await asyncio.wait_for(track_info(v), 3)
                title, channel = t.get("title", ""), t.get("channel", "")
            except Exception:
                pass
            og = _og(title or "Escuchar en Musicola", (f"{channel} · " if channel else "") + "Escúchala en Musicola",
                     f"https://i.ytimg.com/vi/{v}/hqdefault.jpg", f"{base}/?v={v}")
        elif list_ and re.match(r"^[zj][\w-]{10,}$", list_):
            d = _decode_shared_list(list_)
            if d and d["tracks"]:
                n = len(d["tracks"])
                firsts = ", ".join(str(t[1]) for t in d["tracks"][:3] if len(t) > 1)
                og = _og(f"{d['name']} · {n} {'canción' if n == 1 else 'canciones'}",
                         (firsts + ("…" if n > 3 else "")) or "Lista de Musicola",
                         f"https://i.ytimg.com/vi/{d['tracks'][0][0]}/hqdefault.jpg", f"{base}/?list={list_}")
    except Exception as e:
        print(f"[musicola] vista previa falló: {e}", flush=True)
    if not og:
        return FileResponse(path)
    html = open(path, encoding="utf-8").read().replace("<title>Musicola</title>", og + "  <title>Musicola</title>", 1)
    return HTMLResponse(html)


@app.get("/sw.js")
async def service_worker():
    # El service worker debe servirse desde la raíz para controlar toda la app.
    return FileResponse(os.path.join(STATIC_DIR, "sw.js"), media_type="application/javascript")


app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")
