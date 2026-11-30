"""Diagnóstico: ¿cada túnel sale siempre con la misma IP, y YouTube acepta la descarga?
Se ejecuta DENTRO del contenedor (lo lanza el workflow "Prueba de rutas"). No forma parte de la web."""
import asyncio, os, sys, time
os.environ["AUDIO_CACHE_DIR"] = "/tmp/prueba-audio"  # no tocar el almacén del servidor en marcha
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import httpx
import main
from urllib.parse import parse_qs, urlsplit

VIDS = ["jNQXAC9IVRw", "dQw4w9WgXcQ", "kJQP7kiw5Fk", "9bZkp7q19f0", "JGwWNGJdvx8"]


async def tunnel(name: str, proxy: str):
    print(f"== {name}")
    ips = []
    for url in ("https://checkip.amazonaws.com", "https://ifconfig.me/ip", "https://api.ipify.org",
                "https://checkip.amazonaws.com", "https://ifconfig.me/ip"):
        try:
            async with httpx.AsyncClient(proxy=proxy, timeout=15) as c:  # conexión nueva cada vez
                ips.append((await c.get(url, headers={"User-Agent": "curl/8"})).text.strip()[:45])
        except Exception as e:
            ips.append(f"({type(e).__name__})")
    print("  IP vista desde fuera, en 5 conexiones distintas:", ips)
    good = 0
    for vid in VIDS:
        route = main.Route(name, proxy)  # clientes nuevos = conexiones nuevas
        route.api = httpx.AsyncClient(http2=False, follow_redirects=True, proxy=proxy)
        route.dl = httpx.AsyncClient(timeout=30, follow_redirects=True, proxy=proxy)
        try:
            info = await main._direct_player(vid, main.DIRECT_CLIENTS[0], route)
            seen = (parse_qs(urlsplit(info["url"]).query).get("ip") or ["?"])[0]
            codes = []
            for _ in range(2):  # dos descargas, cada una con su conexión
                async with httpx.AsyncClient(timeout=30, follow_redirects=True, proxy=proxy) as dl:
                    t0 = time.time()
                    r = await dl.get(info["url"], headers={**info["headers"], "Range": "bytes=0-131071"})
                    codes.append(f"{r.status_code} ({len(r.content) // 1024} KB, {time.time() - t0:.2f}s)")
                    good += r.status_code in (200, 206)
            print(f"  {vid}: YouTube nos ve como {seen} -> audio {codes}")
        except Exception as e:
            print(f"  {vid}: falló: {str(e)[:100] or type(e).__name__}")
        await route.api.aclose()
        await route.dl.aclose()
        await asyncio.sleep(1.5)
    print(f"  descargas correctas: {good} de {len(VIDS) * 2}")


async def run():
    for name, proxy in main.WARP_ROUTES.items():
        await tunnel(name, proxy)

asyncio.run(run())
