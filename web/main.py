"""
Musicola - reproductor personal de música de YouTube sin anuncios.

Backend FastAPI:
  GET /api/search?q=...      -> busca en YouTube (vía yt-dlp, sin API key)
  GET /api/stream/{video_id} -> proxy del audio con soporte de Range (permite avanzar/retroceder)
  GET /                      -> sirve la PWA (carpeta static/)
"""
import asyncio
import os
import re
import time
from collections import deque
from contextlib import asynccontextmanager

import httpx
import yt_dlp
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from urllib.parse import parse_qs, urlsplit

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
# "directa": la IP del servidor. La más rápida. Se reserva para lo que el usuario pide de verdad
#            (poner una canción): cuantas menos peticiones salgan de ella, menos motivos tiene
#            YouTube para marcarla ("confirma que no eres un bot").
# "warp6" y "warp4": dos túneles Cloudflare WARP independientes (warp.sh), uno con salida IPv6 y
#            otro IPv4: dos IP más, gratis, sin cuenta y SIN COOKIES. Por ellos sale el trabajo
#            especulativo (precargas) y son la reserva inmediata si YouTube bloquea la directa.
#            YouTube las valora por separado: en las pruebas, con la directa y la IPv6 bloqueadas
#            la IPv4 seguía funcionando, y al revés.
# Cada túnel sale siempre con la misma familia de IP a propósito: las URLs de audio de YouTube
# solo valen para la IP que las pidió. Por lo mismo, cada canción recuerda su ruta y el audio
# se baja por ella.
WARP_DIR = os.environ.get("WARP_DIR", "/tmp/warp")
WARP_ROUTES: dict[str, str] = {}
if os.environ.get("WARP", "1") != "0":
    if os.environ.get("WARP_PROXIES"):  # para pruebas: "warp6=http://127.0.0.1:40001,warp4=..."
        WARP_ROUTES = dict(x.split("=", 1) for x in os.environ["WARP_PROXIES"].split(",") if "=" in x)
    elif os.path.exists("/usr/local/bin/wireproxy"):
        WARP_ROUTES = {"warp6": "http://127.0.0.1:40001", "warp4": "http://127.0.0.1:40002"}
WARP_ENABLED = bool(WARP_ROUTES)


def _is_bot_block(msg: str) -> bool:
    """¿El error es el "confirma que no eres un bot" de YouTube (IP marcada)?"""
    return bool(re.search(r"not a bot|no eres un bot|no eres un robot", msg.lower().replace("’", "'")))


class Strategy:
    def __init__(self, name: str, use_cookies: bool, clients: list[str] | None, enabled: bool,
                 warp: bool = False):
        self.name, self.use_cookies, self.clients, self.enabled = name, use_cookies, clients, enabled
        self.warp = warp  # False = ruta directa; True = por un túnel WARP
        self.failures = 0
        self.blocks = 0   # bloqueos "no eres un bot" seguidos (alarga la pausa)
        self.paused_until = 0.0
        self.ok = 0
        self.total_s = 0.0
        self.last_error = ""
        self.last_ok = 0.0  # última vez que funcionó: la más reciente se prueba primero

    def available(self) -> bool:
        return self.enabled and time.time() >= self.paused_until

    def succeeded(self, t0: float):
        self.failures = self.blocks = 0
        self.ok += 1
        self.total_s += time.time() - t0
        self.last_ok = time.time()

    def failed(self, msg: str) -> str:
        """Anota un fallo y decide la pausa. Con "no eres un bot" NO se insiste: cada intento
        mientras YouTube desconfía alarga el bloqueo, así que se pausa al primero y cada vez más."""
        self.last_error = msg[:160]
        if _is_bot_block(msg):
            self.blocks += 1
            self.failures = 0
            self.paused_until = time.time() + min(20 * 60 * self.blocks, 3 * 3600)
            return f"bloqueada por YouTube: en pausa {int((self.paused_until - time.time()) / 60)} min"
        self.failures += 1
        if self.failures >= 3:
            self.failures = 0
            self.paused_until = time.time() + 30 * 60
            return "en pausa 30 min tras 3 fallos seguidos"
        return ""


STRATEGIES = [
    Strategy("token", use_cookies=False, clients=["mweb"], enabled=POT_ENABLED),
    Strategy("atajo", use_cookies=False, clients=["visionos"], enabled=FAST_CLIENT),
]
if WARP_ENABLED:  # las mismas, saliendo por WARP
    STRATEGIES += [
        Strategy("atajo-warp", use_cookies=False, clients=["visionos"], enabled=True, warp=True),
        Strategy("token-warp", use_cookies=False, clients=["mweb"], enabled=POT_ENABLED, warp=True),
        Strategy("normal-warp", use_cookies=False, clients=None, enabled=True, warp=True),
    ]
# Último recurso: clientes por defecto de yt-dlp por la ruta directa (con cookies solo si alguien las subió)
FALLBACK = Strategy("cookies", use_cookies=True, clients=None, enabled=True)


def _extract_audio(vid: str, use_cookies: bool, clients: list[str] | None, route: "Route | None" = None) -> dict:
    yt_args = {"skip": ["hls", "dash", "translated_subs"]}
    if clients:
        yt_args["player_client"] = clients
    extractor_args = {"youtube": yt_args}
    if POT_ENABLED:
        extractor_args["youtubepot-bgutilhttp"] = {"base_url": [POT_URL]}
    opts = _ydl_opts(format=AUDIO_FORMAT, extractor_args=extractor_args)
    if not use_cookies:
        opts.pop("cookiefile", None)
    if route is not None and route.proxy:
        opts["proxy"] = route.proxy
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    return {
        "via": route.name if route is not None else "directa",
        "url": info["url"],
        "headers": info.get("http_headers") or {},
        "mime": "audio/mp4" if info.get("ext") == "m4a" else f"audio/{info.get('ext', 'webm')}",
    }


def _warp_for_ytdlp() -> "Route | None":
    """Túnel WARP para yt-dlp: uno conectado y, si puede ser, que YouTube no tenga bloqueado."""
    ups = [x for x in ROUTES.values() if x.proxy and x.up]
    ups.sort(key=lambda x: not x.fast.available())
    return ups[0] if ups else None


def _retry_minutes() -> int:
    """Minutos hasta que vuelva a probarse alguna vía (para el mensaje al usuario)."""
    waits = [st.paused_until - time.time() for st in [*(x.fast for x in ROUTES.values()), *STRATEGIES, FALLBACK]
             if st.enabled and st.paused_until > time.time()]
    return max(1, int(min(waits) / 60) + 1) if waits else 1


def _resolve_sync(vid: str, video_problem: bool = False) -> dict:
    """Reserva con yt-dlp. video_problem=True: la vía rápida ya ha dicho que ESE vídeo no se puede
    (retirado, privado, edad...); se pide una segunda opinión a un cliente distinto y, si coincide,
    se deja ahí (antes se probaban todas las estrategias: lento y muchas peticiones para nada)."""
    # Primero la vía que funcionó más recientemente (sin perder tiempo en las que fallan).
    # Si la ruta directa está bloqueada por YouTube, se empieza por las que salen por WARP.
    blocked = not ROUTES["directa"].fast.available()
    last: Exception | None = None
    started = time.time()
    votes = 1 if video_problem else 0
    for st in sorted(STRATEGIES, key=lambda x: (x.warp != blocked, -x.last_ok)) + [FALLBACK]:
        if not st.available():
            continue
        route = _warp_for_ytdlp() if st.warp else None
        if st.warp and route is None:
            continue
        if st.clients == ["visionos"] and (video_problem or not (route.fast.available() if route else not blocked)):
            continue  # mismo cliente que la vía rápida, que ya ha contestado (o YouTube lo bloquea por esa ruta)
        if last is not None and time.time() - started > 15:
            break  # no hacer esperar más: lo que falta se probará en la siguiente petición
        t0 = time.time()
        try:
            data = _extract_audio(vid, st.use_cookies, st.clients, route)
            st.succeeded(t0)
            print(f"[musicola] {vid}: '{st.name}' OK en {time.time() - t0:.1f}s", flush=True)
            return data
        except Exception as e:
            last = e
            msg = (str(e).splitlines() or [type(e).__name__])[0]
            if _video_specific(msg) and not _is_bot_block(msg):
                # Problema de ESE vídeo (edad, privado...): no dice nada de la estrategia
                st.last_error = msg[:160]
                print(f"[musicola] {vid}: '{st.name}' no sirve para este vídeo ({msg[:120]})", flush=True)
                votes += 1
                if votes >= 2:
                    break  # dos clientes distintos coinciden: el vídeo no se puede reproducir
                continue
            note = st.failed(msg)
            print(f"[musicola] {vid}: '{st.name}' falló en {time.time() - t0:.1f}s ({msg[:150]})"
                  + (f" -> {note}" if note else ""), flush=True)
    if last is None:
        # Todo está en pausa porque YouTube desconfía del servidor: se contesta al momento,
        # sin gastar más peticiones (insistir es justo lo que alarga los bloqueos).
        raise yt_dlp.utils.DownloadError(
            f"YouTube está limitando el servidor; se reintenta solo en unos {_retry_minutes()} min")
    if isinstance(last, yt_dlp.utils.DownloadError):
        raise last
    raise yt_dlp.utils.DownloadError(str(last))


_inflight: dict[str, asyncio.Future] = {}


# ---- Vía rápida (la misma que la extensión de Chrome) ----
# UNA petición directa al reproductor de YouTube con un cliente que no necesita JavaScript,
# sin pasar por yt-dlp (que además descarga la página del vídeo). Muy ligera en CPU.
# Si falla (p. ej. YouTube pide cuenta), se usa la cadena de yt-dlp de siempre.
# Datos de los clientes copiados de yt-dlp (yt_dlp/extractor/youtube/_base.py).
FAST_DIRECT = os.environ.get("FAST_DIRECT", "1") != "0"
_BUILTIN_CLIENTS = [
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


def _ytdlp_clients() -> dict[str, dict]:
    """Definiciones de cliente del yt-dlp instalado, en nuestro formato.
    YouTube va retirando versiones antiguas de sus aplicaciones; yt-dlp las mantiene al día,
    y como yt-dlp se actualiza solo (workflow diario), la vía rápida también."""
    from yt_dlp.extractor.youtube import _base
    out = {}
    for key, c in _base.INNERTUBE_CLIENTS.items():
        try:
            ctx = dict(c["INNERTUBE_CONTEXT"]["client"])
            name, version = ctx.pop("clientName"), ctx.pop("clientVersion")
            ua = ctx.pop("userAgent", None)
            ctx.pop("hl", None)
            gvs = c.get("GVS_PO_TOKEN_POLICY") or {}
            https = next((v for k, v in gvs.items() if getattr(k, "value", k) == "https"), None)
            out[key] = {
                "key": key, "name": name, "id": int(c["INNERTUBE_CONTEXT_CLIENT_NAME"]), "version": version,
                "ua": ua, "ctx": ctx, "prio": c.get("priority") or 0,
                # ¿sirve para una petición suelta, sin JavaScript, sin cuenta y sin tokens?
                "simple": bool(ua) and not c.get("REQUIRE_JS_PLAYER") and not c.get("REQUIRE_AUTH")
                and not getattr(c.get("PLAYER_PO_TOKEN_POLICY"), "required", False),
                "token": bool(getattr(https, "required", False)),  # el audio pide token: peor candidato
            }
        except Exception:
            continue
    return out


def _load_clients() -> list[dict]:
    """Clientes para la vía rápida. Se usan los ya probados aquí (visionos y, de reserva,
    android_vr) con los datos al día de yt-dlp. Solo si yt-dlp retira el que no necesita token
    (señal de que YouTube lo ha cerrado) se cogen en su lugar los que yt-dlp ofrezca del mismo tipo."""
    try:
        found = _ytdlp_clients()
        simple = {k: c for k, c in found.items() if c["simple"]}
        chosen = [simple[k] for k in ("visionos",) if k in simple and not simple[k]["token"]]
        if not chosen:
            chosen = sorted((c for k, c in simple.items() if not c["token"] and k != "android_vr"),
                            key=lambda c: -c["prio"])[:2]
        if "android_vr" in simple:
            chosen.append(simple["android_vr"])
        if chosen:
            return chosen
    except Exception as e:
        print(f"[musicola] no se pudieron leer los clientes de yt-dlp ({e}); uso los incluidos", flush=True)
    return [dict(c) for c in _BUILTIN_CLIENTS]


DIRECT_CLIENTS = _load_clients()
print("[musicola] clientes de la vía rápida: " + ", ".join(f"{c['key']} {c['version']}" for c in DIRECT_CLIENTS), flush=True)


class Route:
    def __init__(self, name: str, proxy: str | None):
        self.name, self.proxy = name, proxy
        self.api: httpx.AsyncClient | None = None  # peticiones a YouTube (innertube)
        self.dl: httpx.AsyncClient | None = None   # descarga del audio
        self.visitor = {"data": None, "exp": 0.0}  # cada ruta tiene su identificador de visitante
        self.fast = Strategy("rapida" if not proxy else f"rapida-{name}", False, None, FAST_DIRECT, bool(proxy))
        self.up = proxy is None  # WARP: lo confirma _warp_monitor
        self.ip = ""
        self.last_rotate = 0.0
        self.rejected: deque[float] = deque(maxlen=3)  # descargas que YouTube rechazó (403) por esta ruta
        self.check = asyncio.Event()  # despierta al vigilante del túnel


ROUTES: dict[str, Route] = {"directa": Route("directa", None)}
for _name, _proxy in WARP_ROUTES.items():
    ROUTES[_name] = Route(_name, _proxy)
DIRECT = ROUTES["directa"].fast
_direct_http: httpx.AsyncClient | None = None  # = ROUTES["directa"].api


def _all_strategies() -> list[Strategy]:
    return [*(x.fast for x in ROUTES.values()), *STRATEGIES, FALLBACK]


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
    aac = [f for f in mp4 if "mp4a.40.2" in f["mimeType"]]  # AAC-LC: lo entienden todos los navegadores
    best = max(aac or mp4 or pool, key=lambda f: f.get("bitrate") or 0)
    return {"via": route.name, "cliente": c["key"], "url": best["url"], "headers": {"User-Agent": c["ua"]},
            "mime": best["mimeType"].split(";")[0]}


async def _resolve_direct(vid: str, route: Route | None = None) -> dict:
    route = route or ROUTES["directa"]
    last = None
    bots = 0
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
            if _is_bot_block(str(e)):
                bots += 1
                # La IP está marcada: probar más clientes solo lo empeora. Si ya venía
                # bloqueada (esto es un sondeo tras la pausa), basta con una petición.
                if bots >= (1 if route.fast.blocks else 2):
                    break
    raise RuntimeError(str(last))


# ---- Búsqueda y radio directas (igual que la extensión: extension/yt.js) ----
WEB_CLIENT = {"name": "WEB", "id": 1, "version": "2.20260708.00.00"}
MUSIC_CLIENT = {"name": "WEB_REMIX", "id": 67, "version": "1.20260707.12.00"}
try:  # las versiones al día, del yt-dlp instalado
    _yc = _ytdlp_clients()
    for _mine, _key in ((WEB_CLIENT, "web"), (MUSIC_CLIENT, "web_music")):
        if _yc.get(_key, {}).get("name") == _mine["name"]:
            _mine["version"] = _yc[_key]["version"]
except Exception:
    pass
DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"


async def _innertube(host: str, endpoint: str, client: dict, body: dict) -> dict:
    payload = {"context": {"client": {"clientName": client["name"], "clientVersion": client["version"],
                                      "hl": "es", "gl": "ES"}}, **body}
    origin = f"https://{host}"
    last = None
    for route in ROUTES.values():  # búsqueda y radio: ruta directa y, si falla, WARP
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


# Errores que son de ESE vídeo (edad, privado, retirado...) y no de la vía usada.
# Con palabras completas: "age" no debe casar con "API page", ni "live" con "deliver".
_VIDEO_ERRORS = re.compile(
    r"\b(edad|age|privad[oa]|private|unavailable|eliminad[oa]|removed|copyright|miembros|members|live)\b"
    r"|no está disponible|not available|isn.t available|en directo")


def _video_specific(msg: str) -> bool:
    return bool(_VIDEO_ERRORS.search(msg.lower()))


def _warp_rotate(route: Route):
    """Pide a warp.sh una identidad WARP nueva para ese túnel (como mucho una vez por hora)."""
    if time.time() - route.last_rotate < 60 * 60:
        return
    route.last_rotate = time.time()
    folder = os.path.join(WARP_DIR, route.name)
    try:
        open(os.path.join(folder, "rotate"), "w").close()
        with open(os.path.join(folder, "pid")) as f:
            os.kill(int(f.read().strip()), 15)
        route.up = False
        route.visitor["exp"] = 0
        route.check.set()
        print(f"[musicola] {route.name}: se pide una identidad WARP nueva", flush=True)
    except Exception as e:
        print(f"[musicola] {route.name}: no se pudo renovar la identidad ({e})", flush=True)


class Deferred(Exception):
    """Trabajo especulativo que ahora no conviene hacer (no es un error)."""


class VideoProblem(Exception):
    """El fallo es de ESE vídeo (edad, privado...), no de la vía."""


async def _try_fast(route: Route, vid: str) -> dict | None:
    """Un intento por la vía rápida de una ruta. Devuelve los datos, None si esa ruta no ha
    servido (ya queda anotado y, si toca, en pausa) o lanza VideoProblem."""
    st = route.fast
    t0 = time.time()
    try:
        data = await _resolve_direct(vid, route)
    except httpx.TransportError as e:
        st.last_error = f"sin conexión: {type(e).__name__}"
        print(f"[musicola] {vid}: '{st.name}' sin conexión ({type(e).__name__})", flush=True)
        if route.proxy:  # túnel caído: lo revisa su vigilante
            route.up = False
            route.check.set()
        return None
    except Exception as e:
        msg = str(e)
        if _video_specific(msg) and not _is_bot_block(msg):
            st.last_error = msg[:160]
            print(f"[musicola] {vid}: '{st.name}' no sirve para este vídeo ({msg[:100]})", flush=True)
            raise VideoProblem(msg) from e
        note = st.failed(msg)
        route.visitor["exp"] = 0  # la próxima vez, identificador de visitante nuevo
        print(f"[musicola] {vid}: '{st.name}' falló en {time.time() - t0:.1f}s ({msg[:150]})"
              + (f" -> {note}" if note else ""), flush=True)
        if route.proxy and _is_bot_block(msg):
            _warp_rotate(route)
        return None
    st.succeeded(t0)
    print(f"[musicola] {vid}: '{st.name}' OK en {time.time() - t0:.1f}s", flush=True)
    return data


# ---- Trabajo especulativo (precargas) ----
# Lo que el usuario no ha pedido todavía (preparar los primeros resultados, las siguientes de la
# cola...) es lo que antes hizo que YouTube bloqueara al servidor: muchas peticiones seguidas que
# ninguna persona haría. Ahora:
#   - sale SOLO por los túneles WARP, nunca por la IP del servidor (salvo que no haya WARP);
#   - con ritmo (una cada SPEC_GAP segundos) y con un tope por hora;
#   - si YouTube bloquea los túneles, se deja de precargar en vez de insistir;
#   - no usa yt-dlp (caro en CPU y en peticiones) ni cuenta como "fallo" si no se puede.
# Cuando el usuario pone de verdad una canción precargada, se pide otra vez por la ruta directa
# (una sola petición, como cualquier persona que abre un vídeo) y el resto del audio baja por ahí.
SPEC_GAP = float(os.environ.get("SPEC_GAP", "1.2"))
SPEC_PER_HOUR = int(os.environ.get("SPEC_PER_HOUR", "150"))
SPEC_VIA_DIRECT = os.environ.get("SPEC_VIA_DIRECT", "0") == "1"  # volver al comportamiento antiguo
_spec_times: deque[float] = deque()
_spec_lock = asyncio.Lock()
_spec_last = 0.0


def _spec_count() -> int:
    now = time.time()
    while _spec_times and _spec_times[0] < now - 3600:
        _spec_times.popleft()
    return len(_spec_times)


def _spec_routes() -> list[Route]:
    """Rutas por las que puede salir ahora una precarga (vacío = mejor no precargar)."""
    direct = ROUTES["directa"]
    warps = [x for x in ROUTES.values() if x.proxy]
    if SPEC_VIA_DIRECT or not warps:
        return [direct] if direct.fast.available() else []
    ready = [x for x in warps if x.up and x.fast.available()]
    if ready:
        return ready
    if any(x.up for x in warps):
        return []  # hay túnel pero YouTube lo tiene bloqueado: es momento de no llamar la atención
    # Ningún túnel conectado (p. ej. recién arrancado): algo de precarga por la directa, con mucho menos tope
    return [direct] if direct.fast.available() and _spec_count() < SPEC_PER_HOUR // 5 else []


def _spec_budget() -> int:
    # Con la ruta directa bloqueada, los túneles son lo único que queda: se cuidan más
    return SPEC_PER_HOUR if ROUTES["directa"].fast.available() else SPEC_PER_HOUR // 3


async def _spec_gate():
    """Turno para una resolución especulativa: ritmo y tope por hora."""
    global _spec_last
    async with _spec_lock:
        if _spec_count() >= _spec_budget():
            raise Deferred("tope de precargas por hora alcanzado")
        wait = _spec_last + SPEC_GAP - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        _spec_last = time.time()
        _spec_times.append(_spec_last)


async def _resolve_any(vid: str, low: bool = False, avoid: str | None = None) -> dict:
    """avoid: ruta que acaba de dar una URL que YouTube rechazó al descargar; se deja para el final."""
    if low:
        for route in sorted(_spec_routes(), key=lambda x: x.name == avoid):
            if route.api is None:
                continue
            try:
                data = await _try_fast(route, vid)
            except VideoProblem as e:
                raise Deferred(str(e)) from e
            if data:
                data["spec"] = bool(route.proxy)  # precargada por un túnel: al reproducirla se pasa a la directa
                return data
        raise Deferred("precarga no disponible ahora")
    # Petición real del usuario: primero la ruta directa y, si YouTube la bloquea, los túneles
    # en la misma petición (el usuario no nota nada).
    video_problem = False
    for route in sorted(ROUTES.values(), key=lambda x: x.name == avoid):
        if not (route.up and route.api is not None and route.fast.available()):
            continue
        try:
            data = await _try_fast(route, vid)
        except VideoProblem:
            video_problem = True
            break
        if data:
            return data
    return await _resolve_timed(vid, video_problem)  # reserva: yt-dlp (directo y por WARP)


def _file_id(url: str) -> tuple | None:
    """Identifica el archivo de audio de una URL de YouTube (formato, tamaño y versión)."""
    q = parse_qs(urlsplit(url).query)
    key = tuple((q.get(k) or [""])[0] for k in ("itag", "clen", "lmt"))
    return key if all(key) else None


_upgrading: dict[str, asyncio.Future] = {}


async def _upgrade(vid: str, spec: dict) -> dict:
    """Una canción precargada por WARP empieza a sonar de verdad: se pide por la ruta directa
    (una petición, como cualquiera que abre un vídeo) y, si es exactamente el mismo archivo, el
    resto del audio baja por ahí, que es más rápido. Si no se puede, se sigue con la URL del
    túnel, que funciona igual."""
    settled, expires = dict(spec, spec=False), None
    direct = ROUTES["directa"]
    if direct.api is not None and direct.up and direct.fast.available():
        try:
            fresh = await _try_fast(direct, vid)
        except VideoProblem:
            fresh = None
        if fresh and _file_id(fresh["url"]) and _file_id(fresh["url"]) == _file_id(spec["url"]):
            settled, expires = fresh, time.time() + URL_TTL
    hit = _url_cache.get(vid)
    if hit and hit[1] is spec:  # nadie la ha renovado mientras tanto
        _url_cache[vid] = (expires or hit[0], settled)
    return settled


async def _upgraded(vid: str, spec: dict) -> dict:
    fut = _upgrading.get(vid)
    if fut is None:
        fut = _upgrading[vid] = asyncio.ensure_future(_upgrade(vid, spec))

        def done(f, v=vid):
            if _upgrading.get(v) is f:
                _upgrading.pop(v, None)
            if not f.cancelled():
                f.exception()
        fut.add_done_callback(done)
    try:
        return await asyncio.shield(fut)
    except Exception:
        return spec


async def _await_resolution(fut: asyncio.Future) -> dict:
    try:
        return await asyncio.shield(fut)
    except Deferred as e:
        raise HTTPException(503, f"Precarga aplazada: {e}") from e
    except yt_dlp.utils.DownloadError as e:
        raise HTTPException(502, f"No se pudo obtener el audio: {e}") from e


async def resolve(vid: str, force: bool = False, low: bool = False, avoid: str | None = None) -> dict:
    """URL del audio de un vídeo. low=True: trabajo especulativo (precarga), ver arriba.
    force=True: la URL guardada no ha servido; avoid: la ruta que la dio."""
    hit = _url_cache.get(vid)
    if hit and not force and hit[0] > time.time():
        return hit[1] if (low or not hit[1].get("spec")) else await _upgraded(vid, hit[1])

    # Si ya se está resolviendo (p. ej. por una precarga), se espera a esa misma tarea
    # en vez de lanzar otra: en el plan gratuito la CPU es muy escasa.
    fut = _inflight.get(vid)
    if fut is not None and not force:
        if low or not getattr(fut, "low", False):
            data = await _await_resolution(fut)
            return data if (low or not data.get("spec")) else await _upgraded(vid, data)
        # Petición real mientras hay una precarga en curso: se aprovecha si sale bien
        try:
            data = await asyncio.shield(fut)
            return data if not data.get("spec") else await _upgraded(vid, data)
        except Exception:
            other = _inflight.get(vid)  # la precarga falló: se resuelve como petición real
            if other is not None and other is not fut:
                return await resolve(vid)

    if low:
        if not _spec_routes():
            raise HTTPException(503, "Precarga aplazada: YouTube pide calma")
        try:
            await _spec_gate()
        except Deferred as e:
            raise HTTPException(503, f"Precarga aplazada: {e}") from e
        hit = _url_cache.get(vid)  # mientras esperaba turno pudo resolverse por otro lado
        if hit and hit[0] > time.time():
            return hit[1]
        if _inflight.get(vid) is not None:
            return await _await_resolution(_inflight[vid])

    fut = asyncio.ensure_future(_resolve_any(vid, low, avoid))
    fut.low = low
    _inflight[vid] = fut

    def done(f, v=vid):
        current = _inflight.get(v) is f
        if current:
            _inflight.pop(v, None)
        if f.cancelled():
            return
        if f.exception() is None and current:
            # Se guarda aquí (y no en quien espera) para que valga aunque el cliente se desconecte
            _url_cache[v] = (time.time() + URL_TTL, f.result())
            _trim(_url_cache, 300)
    fut.add_done_callback(done)
    return await _await_resolution(fut)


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


async def _resolve_timed(vid: str, video_problem: bool = False) -> dict:
    async with _extract_lock:
        t0 = time.time()
        try:
            return await asyncio.to_thread(_resolve_sync, vid, video_problem)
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
    tasks += [asyncio.create_task(_warp_monitor(x)) for x in ROUTES.values() if x.proxy]
    if KEEP_ALIVE_URL:
        tasks.append(asyncio.create_task(_keep_alive(app.state.http)))
    yield
    for t in tasks:
        t.cancel()
    for route in ROUTES.values():
        await route.api.aclose()
        await route.dl.aclose()


async def _warp_monitor(route: Route):
    """Comprueba que un túnel WARP funciona (cada 5 min, o cada 15 s mientras no haya conexión)."""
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
            print(f"[musicola] {route.name}: {'conectado, IP ' + ip if ok else 'sin conexión'}", flush=True)
        if ok and route.ip and ip != route.ip:
            # IP nueva (identidad renovada): para YouTube es otro visitante, se levantan las pausas
            route.fast.paused_until = 0.0
            route.fast.blocks = route.fast.failures = 0
            route.visitor["exp"] = 0
            if not any(x.fast.available() for x in ROUTES.values() if x.proxy and x is not route):
                for st in STRATEGIES:  # las de yt-dlp por WARP solo estaban bloqueadas por la IP vieja
                    if st.warp:
                        st.paused_until, st.blocks, st.failures = 0.0, 0, 0
        route.up, route.ip = ok, ip if ok else route.ip
        route.check.clear()
        try:
            await asyncio.wait_for(route.check.wait(), timeout=300 if ok else 15)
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
    """Al arrancar solo se prepara el identificador de visitante de la ruta directa (una visita
    normal a la portada de YouTube), para que la primera canción no tenga que esperarlo.
    No se pide ningún vídeo que el usuario no haya pedido."""
    await asyncio.sleep(2)
    direct = ROUTES["directa"]
    if direct.api is not None:
        await _visitor_data(direct)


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


async def _open_upstream(client: httpx.AsyncClient, vid: str, start: int, end: int | None, low: bool = False):
    """Abre la descarga desde YouTube a partir de 'start'. Si YouTube la rechaza (URL caducada, o
    pedida con una IP y descargada con otra), se pide una URL nueva, a ser posible por otra ruta."""
    avoid = None
    for attempt in range(3):
        info = await resolve(vid, force=attempt > 0, low=low, avoid=avoid)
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
                route.check.set()
            avoid = route.name
            if attempt < 2:
                continue
            raise HTTPException(502, "No se pudo conectar con YouTube")
        if up.status_code in (403, 410) and attempt < 2:
            await up.aclose()
            # La primera vez puede ser solo una URL caducada (se pide otra por la misma ruta).
            # Si vuelve a pasar, o si YouTube corta a mitad de canción (da el principio y rechaza
            # el resto: lo hace con las IP que tiene marcadas), se sigue por OTRA ruta.
            if attempt > 0 or start > 0 or route.proxy:
                avoid = route.name
            if up.status_code == 403:
                route.rejected.append(time.time())
                if len(route.rejected) == 3 and route.rejected[0] > time.time() - 600:
                    route.rejected.clear()
                    route.fast.paused_until = time.time() + 30 * 60
                    route.fast.last_error = "YouTube rechaza las descargas por esta ruta"
                    print(f"[musicola] '{route.fast.name}' en pausa 30 min: YouTube rechaza sus descargas", flush=True)
            continue
        if up.status_code >= 400:
            await up.aclose()
            raise HTTPException(502, f"YouTube respondió {up.status_code} (ruta {route.name}, intento {attempt + 1})")
        total = None
        cr = up.headers.get("content-range", "")
        if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
            total = int(cr.rsplit("/", 1)[1])
        elif up.status_code == 200 and up.headers.get("content-length", "").isdigit():
            total = int(up.headers["content-length"])
        old = AUDIO.meta.get(vid)
        if start > 0 and total and old and old["total"] != total and attempt < 2:
            # La otra ruta ha dado otra versión del archivo: no se puede empalmar con lo ya enviado
            await up.aclose()
            avoid = route.name
            continue
        if total and old and old["total"] != total and vid not in AUDIO.writing:
            # YouTube ha servido otro archivo (otro formato o versión): lo guardado ya no encaja
            AUDIO.forget(vid)
        AUDIO.remember(vid, total, info["mime"])
        _last_via[vid] = f"{route.name}{' (2º intento)' if attempt else ''}"
        return up, info, total
    raise HTTPException(502, f"No se pudo abrir el audio (último intento por {avoid or 'directa'})")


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
            entry["kb_enviados"] = n // 1024
            entry["total_ms"] = round((time.time() - t0) * 1000)
    return wrapped()


@app.get("/api/stream/{vid}")
async def stream(vid: str, request: Request, pre: int = 0):
    """pre=1: el navegador se adelanta y pide el principio de una canción que aún no suena."""
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    try:
        return await _stream(vid, request, pre)
    except HTTPException as e:
        if _debug_server and _debug_server[0].get("video") == vid and "origen" not in _debug_server[0]:
            _debug_server[0]["error"] = str(e.detail)[:160]
        raise


async def _stream(vid: str, request: Request, pre: int = 0):
    low = bool(pre)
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
            task = asyncio.create_task(_prefetch_audio(vid, low))
        for _ in range(300):  # hasta 15 s
            if AUDIO.have(vid) > start or (task and task.done()):
                break
            if not task and vid not in AUDIO.writing:
                break
            await asyncio.sleep(0.02)
        if low and AUDIO.have(vid) <= start:
            # Era solo una precarga y ahora no conviene (o no se ha podido): sin insistir
            raise HTTPException(503, "Precarga aplazada")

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
                up, _, _ = await _open_upstream(client, vid, from_file_end, last, low)
                async for chunk in _relay(up, vid, from_file_end, last - from_file_end + 1):
                    yield chunk

        entry["origen"] = "almacén" + (" + YouTube" if have <= last else "")
        entry["ruta"] = _last_via.get(vid, "")
        entry["espera_ms"] = round((time.time() - t0) * 1000)
        return StreamingResponse(_traced(body(), entry, t0), status_code=206, media_type=meta["mime"], headers=headers)

    # 2) Nada guardado en ese punto: directo de YouTube (guardando si continúa lo que ya hay)
    up, info, total = await _open_upstream(client, vid, start, end, low)
    out_headers = {k: up.headers[k] for k in PASS_HEADERS if k in up.headers}
    out_headers.setdefault("accept-ranges", "bytes")
    out_headers["cache-control"] = "no-store"
    entry["origen"] = "YouTube"
    entry["ruta"] = _last_via.get(vid, "")
    entry["espera_ms"] = round((time.time() - t0) * 1000)
    return StreamingResponse(_traced(_relay(up, vid, start, None), entry, t0), status_code=up.status_code,
                             media_type=info["mime"], headers=out_headers)


async def _prefetch_audio(vid: str, low: bool = False):
    """Guarda en el servidor los primeros segundos de audio de una canción."""
    if not AUDIO.enabled or AUDIO.have(vid) >= PREFETCH_BYTES or vid in AUDIO.writing:
        return
    try:
        have = AUDIO.have(vid)
        up, _, _ = await _open_upstream(app.state.http, vid, have, PREFETCH_BYTES - 1, low)
        async for _ in _relay(up, vid, have, PREFETCH_BYTES - have):
            pass
    except HTTPException as e:
        if e.status_code != 503:  # 503 = precarga aplazada a propósito, no es un fallo
            print(f"[musicola] precarga de audio de {vid} falló: {str(e.detail)[:120]}", flush=True)
    except Exception as e:
        print(f"[musicola] precarga de audio de {vid} falló: {str(e)[:120]}", flush=True)


@app.get("/api/prefetch/{vid}")
async def prefetch(vid: str, audio: int = 0, pre: int = 0):
    """Prepara una canción por adelantado. Sin pre: el usuario la está tocando (petición real).
    Con pre=1: "por si acaso" (la que quedó puesta al abrir la web): trabajo especulativo."""
    if not ID_RE.match(vid):
        raise HTTPException(400, "ID no válido")
    low = bool(pre) or not audio
    if audio:  # además de la URL, los primeros segundos de audio
        if low and not _spec_routes():
            return {"ok": True, "skipped": True}
        if not any(x.up and x.fast.available() for x in ROUTES.values()):
            # Sin vía rápida solo queda yt-dlp, que es caro: se deja para cuando se pulse de verdad
            return {"ok": True, "skipped": True}
        asyncio.create_task(_prefetch_audio(vid, low))
        return {"ok": True, "audio": True}
    hit = _url_cache.get(vid)
    if (hit and hit[0] > time.time()) or vid in _inflight:
        return {"ok": True, "skipped": True}
    asyncio.create_task(_safe_resolve(vid, low=True))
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
    """¿YouTube nos está pidiendo "demostrar que no somos un bot" por todas las salidas?"""
    fasts = [x.fast for x in ROUTES.values() if x.up]
    return (bool(fasts) and not any(st.available() for st in fasts)
            and any(_is_bot_block(st.last_error) for st in fasts))


async def _prefetch_worker():
    while True:
        await _pending_event.wait()
        while _pending:
            if not _spec_routes() or _spec_count() >= _spec_budget():
                # No es momento de precargar (YouTube desconfía o ya se ha precargado mucho
                # esta hora): se descarta la cola en vez de insistir
                _pending.clear()
                break
            vid = _pending.pop(0)
            if AUDIO.have(vid) >= PREFETCH_BYTES or vid in AUDIO.writing:
                continue
            await _prefetch_audio(vid, low=True)  # el ritmo lo marca _spec_gate
            await asyncio.sleep(0.1)
        _pending_event.clear()


@app.get("/api/prefetch_many")
async def prefetch_many(ids: str = Query(..., max_length=2000)):
    """Precarga los primeros segundos de varias canciones, en el orden recibido."""
    _enqueue_prefetch([v for v in ids.split(",") if v][:MAX_PENDING])
    return {"ok": True, "pendientes": len(_pending)}


async def _safe_resolve(vid: str, low: bool = False):
    try:
        await resolve(vid, low=low)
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
    for st in _all_strategies():
        st.failures, st.blocks, st.paused_until = 0, 0, 0.0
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
        "estado": (f"YouTube limita todas las salidas; se reintenta solo en unos {_retry_minutes()} min"
                   if _youtube_blocking() else "normal"),
        "cookies": bool(COOKIE_FILE),
        "disco_permanente": PERSISTENT,
        "estrategias": {
            st.name: ("activa" if st.available() else "en pausa" if st.enabled else "desactivada")
            + f" ({st.ok} OK" + (f", media {st.total_s / st.ok:.1f}s" if st.ok else "") + ")"
            for st in _all_strategies()
        },
        "ultimos_errores": {st.name: st.last_error for st in _all_strategies() if st.last_error},
        "warp": {x.name: (f"conectado (IP {x.ip})" if x.up else "sin conexión")
                 for x in ROUTES.values() if x.proxy} or "desactivado",
        "precargas_ultima_hora": f"{_spec_count()} de {_spec_budget()}",
        "clientes": [f"{c['key']} {c['version']}" for c in DIRECT_CLIENTS],
        "yt_dlp": yt_dlp.version.__version__,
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
    """Prueba cada ruta de salida de principio a fin: pedir una canción a YouTube y bajar
    medio MB de su audio (con la velocidad a la que llega)."""
    if not ID_RE.match(v):
        raise HTTPException(400, "ID no válido")
    if _diag_cache["data"] and time.time() - _diag_cache["t"] < 60:
        return _diag_cache["data"]
    out = {}
    for route in ROUTES.values():
        st = route.fast
        if not route.proxy and route.api is not None:
            try:  # la IP pública del servidor (no es una petición a YouTube)
                tr = await route.api.get("https://www.cloudflare.com/cdn-cgi/trace", timeout=8)
                m = re.search(r"^ip=(\S+)", tr.text, re.M)
                route.ip = m.group(1) if m else route.ip
            except Exception:
                pass
        res = {"conectada": route.up, "ip": route.ip or None,
               "estado": "activa" if st.available() else
               f"en pausa {int((st.paused_until - time.time()) / 60) + 1} min (YouTube la bloqueó)"}
        if route.up and route.api is not None:
            t0 = time.time()
            try:
                info = await _resolve_direct(v, route)
                res["youtube"] = f"OK en {time.time() - t0:.1f}s"
                res["cliente"] = info.get("cliente")
                # La IP con la que YouTube nos ha visto: el audio debe salir con esa misma
                res["ip_que_ve_youtube"] = (parse_qs(urlsplit(info["url"]).query).get("ip") or [None])[0]
                t1 = time.time()
                resp = await route.dl.get(info["url"], headers={**info["headers"], "Range": "bytes=0-524287"})
                secs = max(time.time() - t1, 0.001)
                res["audio"] = (f"OK: {len(resp.content) // 1024} KB en {secs:.2f}s ({len(resp.content) / 1024 / secs:.0f} KB/s)"
                                if resp.status_code in (200, 206) and resp.content else f"error {resp.status_code}")
            except Exception as e:
                res["youtube"] = f"falló: {str(e)[:140] or type(e).__name__}"
        out[route.name] = res
    out["precargas"] = {"ultima_hora": _spec_count(), "tope": _spec_budget(),
                        "salen_por": [x.name for x in _spec_routes()] or "ninguna (en espera)"}
    _diag_cache.update(t=time.time(), data=out)
    return out


@app.get("/diag/continuar")
async def diag_continuar(v: str = "kJQP7kiw5Fk"):
    """Hace lo mismo que el navegador al empezar una canción: pedir la URL como reproducción real,
    bajar el principio y luego seguir desde el medio MB. Dice qué ruta y qué responde YouTube."""
    if not ID_RE.match(v):
        raise HTTPException(400, "ID no válido")
    out = {}
    try:
        info = await resolve(v)
    except HTTPException as e:
        return {"resolver": f"falló: {e.detail}"}
    q = parse_qs(urlsplit(info["url"]).query)
    out["resolver"] = {"via": info.get("via"), "cliente": info.get("cliente"), "spec": info.get("spec"),
                       "itag": (q.get("itag") or [None])[0], "clen": (q.get("clen") or [None])[0],
                       "ip_en_url": (q.get("ip") or [None])[0], "mime": info.get("mime"),
                       "cabeceras": list((info.get("headers") or {}).keys())}
    route = ROUTES.get(info.get("via") or "directa") or ROUTES["directa"]
    for name, rng in (("principio", "bytes=0-262143"), ("continuacion", "bytes=524288-786431"),
                      ("hasta_el_final", "bytes=524288-")):
        t0 = time.time()
        try:
            async with route.dl.stream("GET", info["url"], headers={**info["headers"], "Range": rng}) as r:
                got = 0
                async for chunk in r.aiter_bytes():
                    got += len(chunk)
                    if got >= 262144:
                        break
                out[name] = f"{r.status_code} · {got // 1024} KB en {time.time() - t0:.2f}s · {r.headers.get('content-range', '')}"
        except Exception as e:
            out[name] = f"falló: {type(e).__name__}: {str(e)[:120]}"
    # y por la API de la web, como lo pide Chrome
    store = AUDIO.have(v)
    out["almacen_kb"] = store // 1024
    return out


@app.get("/.well-known/assetlinks.json")
async def assetlinks():
    return JSONResponse(ASSET_LINKS)


@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/sw.js")
async def service_worker():
    # El service worker debe servirse desde la raíz para controlar toda la app.
    return FileResponse(os.path.join(STATIC_DIR, "sw.js"), media_type="application/javascript")


app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")
