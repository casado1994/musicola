"""Pruebas de la lógica de rutas del servidor (sin red: YouTube simulado)."""
import asyncio, os, sys, time
os.environ.update(WARP_PROXIES="warp6=http://127.0.0.1:1,warp4=http://127.0.0.1:2", SPEC_GAP="0.15", SPEC_PER_HOUR="12",
                  AUDIO_CACHE_DIR="/tmp/musicola-test-audio", WARP_DIR="/tmp/warp-test")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import httpx, yt_dlp
import main
from fastapi import HTTPException

BOT = "Inicia sesión para confirmar que no eres un bot"
calls = []            # (ruta, vid)
behaviour = {}        # ruta -> función(vid) que devuelve dict o lanza
ytdlp_calls = []

def url(vid, clen="1000", ip="1.1.1.1"):
    return f"https://rr1.googlevideo.com/videoplayback?itag=140&clen={clen}&lmt=5&ip={ip}&id={vid}"

async def fake_player(vid, c, route):
    calls.append((route.name, vid))
    await asyncio.sleep(0.02)
    out = behaviour.get(route.name, lambda v: {"url": url(v)})(vid)
    return {"via": route.name, "cliente": c["key"], "headers": {}, "mime": "audio/mp4", **out}

ytdlp_error = [None]
def fake_extract(vid, use_cookies, clients, route=None):
    ytdlp_calls.append((clients, route.name if route else "directa"))
    if ytdlp_error[0]:
        raise yt_dlp.utils.DownloadError(f"ERROR: [youtube] {vid}: {ytdlp_error[0]}")
    raise yt_dlp.utils.DownloadError(f"ERROR: [youtube] {vid}: Sign in to confirm you’re not a bot. This helps protect our community.")

def bot(v): raise RuntimeError(BOT)

def reset():
    calls.clear(); ytdlp_calls.clear(); behaviour.clear()
    main._url_cache.clear(); main._inflight.clear(); main._upgrading.clear(); main._spec_times.clear()
    main._spec_last = 0.0
    for st in main._all_strategies():
        st.paused_until = 0.0; st.failures = st.blocks = 0; st.last_error = ""; st.last_ok = 0.0
    for r in main.ROUTES.values():
        r.up = True; r.api = object(); r.last_rotate = 0.0

main._direct_player = fake_player
main._extract_audio = fake_extract
ok = lambda cond, what: print(("  ✔ " if cond else "  ✘ FALLO: ") + what) or (cond or failures.append(what))
failures = []

async def expect_http(coro, code):
    try:
        await coro
    except HTTPException as e:
        return e.status_code == code, e.detail
    return False, "no lanzó"

async def run():
    print("rutas:", list(main.ROUTES), "| clientes:", [c["key"] for c in main.DIRECT_CLIENTS])
    ok(list(main.ROUTES) == ["directa", "warp6", "warp4"], "tres rutas en orden")
    ok(bool(main.DIRECT_CLIENTS) and all(c.get("ua") and c.get("name") and c.get("version") and isinstance(c.get("id"), int) for c in main.DIRECT_CLIENTS), "hay clientes para la vía rápida y están completos")
    ok(main._is_bot_block("Sign in to confirm you’re not a bot") and main._is_bot_block(BOT), "detecta el bloqueo de bot (en/es)")
    ok(not main._is_bot_block("Sign in to confirm your age") and not main._is_bot_block("[youtube] aBoTxyz1234: Video unavailable"), "no confunde edad ni IDs con 'bot'")

    print("1) reproducción real -> ruta directa")
    reset(); d = await main.resolve("AAAAAAAAAAA")
    ok(d["via"] == "directa" and calls == [("directa", "AAAAAAAAAAA")], "sale por la directa, una sola petición")

    print("2) precargas -> WARP, con ritmo")
    reset(); t0 = time.time()
    a, b = await asyncio.gather(main.resolve("BBBBBBBBBBB", low=True), main.resolve("CCCCCCCCCCC", low=True))
    ok(a["via"] == "warp6" and b["via"] == "warp6" and a["spec"], "salen por warp6 y quedan marcadas")
    ok(all(c[0] != "directa" for c in calls), "la IP del servidor no se toca")
    ok(time.time() - t0 >= 0.15, f"respetan el ritmo ({time.time() - t0:.2f}s para 2)")

    print("3) al reproducir una precargada -> una petición por la directa y se cambia si es el mismo archivo")
    calls.clear(); d = await main.resolve("BBBBBBBBBBB")
    ok(d["via"] == "directa" and not d.get("spec") and calls == [("directa", "BBBBBBBBBBB")], "pasa a la directa")
    calls.clear(); d = await main.resolve("BBBBBBBBBBB")
    ok(calls == [] and d["via"] == "directa", "y ya no se vuelve a pedir")
    behaviour["directa"] = lambda v: {"url": url(v, clen="2222")}
    calls.clear(); d = await main.resolve("CCCCCCCCCCC")
    ok(d["via"] == "warp6" and d["spec"] is False, "si el archivo no coincide, sigue con la del túnel")
    calls.clear(); d = await main.resolve("CCCCCCCCCCC"); ok(calls == [], "sin más intentos")

    print("4) YouTube bloquea warp6 en una precarga -> pausa y sigue por warp4")
    reset(); behaviour["warp6"] = bot
    d = await main.resolve("DDDDDDDDDDD", low=True)
    ok(d["via"] == "warp4", "sale por warp4")
    ok(not main.ROUTES["warp6"].fast.available(), "warp6 queda en pausa")
    ok(sum(1 for c in calls if c[0] == "warp6") == 2, "solo 2 intentos en la ruta bloqueada (tope de clientes)")

    calls.clear(); main.ROUTES["warp6"].fast.paused_until = 0  # termina la pausa: toca sondear
    d = await main.resolve("DDDDDDDDDD2", low=True)
    ok(calls.count(("warp6", "DDDDDDDDDD2")) == 1 and d["via"] == "warp4", "al volver de la pausa se sondea con UNA sola petición")

    print("5) todos los túneles bloqueados -> no se precarga y la directa ni se toca")
    reset(); behaviour["warp6"] = bot; behaviour["warp4"] = bot
    good, detail = await expect_http(main.resolve("EEEEEEEEEEE", low=True), 503)
    ok(good, f"503 ({detail})"); calls.clear()
    good, detail = await expect_http(main.resolve("FFFFFFFFFFF", low=True), 503)
    ok(good and calls == [], "la siguiente precarga se rechaza sin ninguna petición a YouTube")
    d = await main.resolve("EEEEEEEEEEE")
    ok(d["via"] == "directa", "las reproducciones reales siguen funcionando por la directa")

    print("6) YouTube bloquea la directa -> en la misma petición sale por warp6")
    reset(); behaviour["directa"] = bot
    d = await main.resolve("GGGGGGGGGGG")
    ok(d["via"] == "warp6", "el usuario no nota nada")
    calls.clear(); d = await main.resolve("HHHHHHHHHHH")
    ok(calls == [("warp6", "HHHHHHHHHHH")], "y la directa descansa (no se insiste)")
    ok(main._spec_budget() == 4, "con la directa bloqueada, menos precargas (se cuidan los túneles)")

    print("7) todo bloqueado -> yt-dlp una vez por estrategia y luego respuesta inmediata")
    reset(); [behaviour.__setitem__(n, bot) for n in main.ROUTES]
    good, detail = await expect_http(main.resolve("IIIIIIIIIII"), 502)
    n1 = len(ytdlp_calls)
    ok(good and n1 == len([s for s in main.STRATEGIES if s.enabled and s.clients != ["visionos"]]) + 1, f"probó una vez cada estrategia distinta de la vía rápida ({n1})")
    calls.clear(); ytdlp_calls.clear(); t0 = time.time()
    good, detail = await expect_http(main.resolve("JJJJJJJJJJJ"), 502)
    ok(good and not calls and not ytdlp_calls and time.time() - t0 < 0.2, "la siguiente falla al instante y sin peticiones")
    ok("limitando" in str(detail), f"mensaje claro: {detail}")
    ok(main._youtube_blocking(), "el servidor sabe que está bloqueado")

    print("8) tope de precargas por hora")
    reset(); main._spec_times.extend([time.time()] * 12)
    good, detail = await expect_http(main.resolve("KKKKKKKKKKK", low=True), 503)
    ok(good and not calls, f"rechazada por tope ({detail})")

    print("9) petición real mientras una precarga de esa canción falla")
    reset(); behaviour["warp6"] = bot; behaviour["warp4"] = bot
    low_task = asyncio.ensure_future(main.resolve("LLLLLLLLLLL", low=True))
    await asyncio.sleep(0.01)
    d = await main.resolve("LLLLLLLLLLL")
    ok(d["via"] == "directa", "la reproducción se resuelve aparte por la directa")
    await asyncio.gather(low_task, return_exceptions=True)

    print("10) petición real mientras una precarga de esa canción va bien -> se aprovecha y se pasa a la directa")
    reset()
    low_task = asyncio.ensure_future(main.resolve("MMMMMMMMMMM", low=True))
    await asyncio.sleep(0.01)
    d = await main.resolve("MMMMMMMMMMM"); await low_task
    ok(d["via"] == "directa" and ("warp6", "MMMMMMMMMMM") in calls and calls.count(("directa", "MMMMMMMMMMM")) == 1, "una por el túnel + una por la directa")

    print("11) túnel sin conexión -> se salta sin contar como bloqueo")
    reset()
    def caido(v): raise httpx.ConnectError("x")
    behaviour["warp6"] = caido
    d = await main.resolve("NNNNNNNNNNN", low=True)
    ok(d["via"] == "warp4" and main.ROUTES["warp6"].up is False and main.ROUTES["warp6"].fast.available(), "warp6 marcado como caído, no como bloqueado")

    print("12) sin túneles conectados -> algo de precarga por la directa, con tope menor")
    reset()
    for n in ("warp6", "warp4"): main.ROUTES[n].up = False
    d = await main.resolve("OOOOOOOOOOO", low=True)
    ok(d["via"] == "directa" and not d["spec"], "sale por la directa")
    main._spec_times.extend([time.time()] * 2)
    ok(main._spec_routes() == [], "y se corta pronto (tope reducido)")

    print("13) vídeo con restricción de edad -> no pausa ninguna vía")
    reset()
    def edad(v): raise RuntimeError("Inicia sesión para confirmar tu edad")
    behaviour["directa"] = edad
    good, detail = await expect_http(main.resolve("PPPPPPPPPPP"), 502)
    ok(main.ROUTES["directa"].fast.available(), "la directa sigue activa")

    print("13b) vídeo retirado -> una sola segunda opinión con yt-dlp, no toda la cadena")
    reset(); ytdlp_error[0] = "Video unavailable. This video is not available"
    def retirado(v): raise RuntimeError("Este vídeo no está disponible")
    behaviour["directa"] = retirado
    good, detail = await expect_http(main.resolve("PPPPPPPPPP2"), 502)
    ok(good and len(ytdlp_calls) == 1 and ytdlp_calls[0][0] != ["visionos"], f"1 intento con otro cliente ({ytdlp_calls})")
    ok(all(st.paused_until == 0 for st in main._all_strategies()), "y ninguna vía queda en pausa por ello")
    ok(all(c[0] == "directa" for c in calls), "sin repetir la pregunta por los túneles")
    ytdlp_error[0] = None

    print("14) vigilante: IP nueva en un túnel -> se levantan sus pausas")
    reset(); r6 = main.ROUTES["warp6"]; r6.ip = "2a09::1"; r6.fast.paused_until = time.time() + 999; r6.fast.blocks = 2
    class FakeApi:
        async def get(self, *a, **k):
            class R: status_code = 200; text = "ip=2a09::2\nwarp=on\n"
            return R()
    r6.api = FakeApi()
    real_sleep = asyncio.sleep
    async def fast_sleep(s): await real_sleep(0)
    main.asyncio.sleep = fast_sleep
    t = asyncio.ensure_future(main._warp_monitor(r6)); await real_sleep(0.05); t.cancel()
    main.asyncio.sleep = real_sleep
    ok(r6.fast.available() and r6.ip == "2a09::2" and r6.fast.blocks == 0, "pausa levantada con la IP nueva")

    print("15) YouTube rechaza la descarga (403) por un túnel -> URL nueva por otra ruta; si se repite, el túnel se aparta")
    reset(); behaviour["directa"] = bot
    class Resp:
        def __init__(self, code): self.status_code = code; self.headers = {"content-range": "bytes 0-9/1000"}
        async def aclose(self): pass
    class Dl:
        def __init__(self, code): self.code = code; self.n = 0
        def build_request(self, *a, **k): return None
        async def send(self, *a, **k): self.n += 1; return Resp(self.code)
    main.ROUTES["directa"].dl = Dl(206); main.ROUTES["warp6"].dl = Dl(403); main.ROUTES["warp4"].dl = Dl(206)
    up, info, total = await main._open_upstream(None, "QQQQQQQQQQQ", 0, 9)
    ok(info["via"] == "warp4" and main.ROUTES["warp6"].dl.n == 1, "tras el 403 de warp6 se descarga por warp4")
    for v in ("RRRRRRRRRRR", "SSSSSSSSSSS"):
        await main._open_upstream(None, v, 0, 9)
    ok(not main.ROUTES["warp6"].fast.available(), "al tercer rechazo seguido, warp6 se aparta 30 min")
    calls.clear(); up, info, total = await main._open_upstream(None, "TTTTTTTTTTT", 0, 9)
    ok(info["via"] == "warp4" and all(c[0] != "warp6" for c in calls), "y ya ni se intenta por ahí")

    print("16) YouTube da el principio por la directa y rechaza el resto -> se sigue por un túnel")
    reset()
    class Dl2:
        def __init__(self): self.n = 0
        def build_request(self, *a, **k): return k.get("headers", {}).get("Range")
        async def send(self, rng, **k):
            self.n += 1
            return Resp(206 if rng.startswith("bytes=0-") else 403)
    main.ROUTES["directa"].dl = Dl2(); main.ROUTES["warp6"].dl = Dl(206); main.ROUTES["warp4"].dl = Dl(206)
    up, info, total = await main._open_upstream(None, "UUUUUUUUUUU", 0, 9)
    ok(info["via"] == "directa", "el principio sale por la directa")
    up, info, total = await main._open_upstream(None, "UUUUUUUUUUU", 524288, None)
    ok(info["via"].startswith("warp") and main.ROUTES["directa"].dl.n == 2, f"el resto sigue por {info['via']} tras un solo rechazo")

    print("\nRESULTADO:", "TODO BIEN" if not failures else f"{len(failures)} FALLOS: {failures}")

asyncio.run(run())
sys.exit(1 if failures else 0)
