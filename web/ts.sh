#!/bin/sh
# Salida por tu casa (Tailscale), sin permisos especiales:
#   tailscaled en modo «userspace" -> no toca la red del contenedor; ofrece un proxy local
#   (HTTP en 127.0.0.1:1056) por el que main.py manda la ruta "casa".
#   Todo lo que va por ese proxy sale a Internet por el «exit node» de tu red de Tailscale
#   (el aparato de tu casa): YouTube ve la IP de tu casa.
# Variables: TS_AUTHKEY (obligatoria, clave de autenticación de Tailscale, mejor «Reusable» y
# «Ephemeral»), TS_EXIT_NODE (opcional: nombre o IP del aparato; si no, el primero que haga de
# salida), TS_HOSTNAME (opcional, por defecto musicola-servidor).
D=/tmp/ts
SOCK=$D/tailscaled.sock
mkdir -p "$D"
tailscaled --tun=userspace-networking --statedir="$D" --socket="$SOCK" \
  --outbound-http-proxy-listen=127.0.0.1:"${TS_HTTP_PORT:-1056}" \
  --socks5-server=127.0.0.1:"${TS_SOCKS_PORT:-1055}" >"$D/log" 2>&1 &

ts() { tailscale --socket="$SOCK" "$@"; }

until ts up --authkey="$TS_AUTHKEY" --hostname="${TS_HOSTNAME:-musicola-servidor}" --accept-dns=false; do
  echo "[ts] no se pudo conectar a Tailscale; se reintenta en 20 s"; sleep 20
done
echo "[ts] conectado a Tailscale"

# Elige la salida (el aparato de casa) y la vuelve a poner si desaparece y vuelve
while true; do
  cur=$(ts status --json 2>/dev/null | python3 -c 'import json,sys
d=json.load(sys.stdin); print(next((p.get("HostName","") for p in (d.get("Peer") or {}).values() if p.get("ExitNode")), ""))' 2>/dev/null)
  if [ -z "$cur" ]; then
    want="$TS_EXIT_NODE"
    if [ -z "$want" ]; then
      want=$(ts status --json 2>/dev/null | python3 -c 'import json,sys
d=json.load(sys.stdin)
ps=[p for p in (d.get("Peer") or {}).values() if p.get("ExitNodeOption")]
ps.sort(key=lambda p: not p.get("Online"))
print((ps[0].get("TailscaleIPs") or [""])[0] if ps else "")' 2>/dev/null)
    fi
    if [ -n "$want" ] && ts set --exit-node="$want" 2>/dev/null; then
      echo "[ts] saliendo a Internet por $want"
    fi
  fi
  sleep 30
done
