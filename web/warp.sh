#!/bin/sh
# Salida alternativa a Internet por Cloudflare WARP (gratis, sin cuenta ni cookies).
# YouTube bloquea a menudo las IP de centros de datos ("confirma que no eres un bot");
# por WARP las peticiones salen con una IP de Cloudflare, que YouTube trata como un usuario normal.
#   wgcf      -> registra un dispositivo WARP y genera su perfil WireGuard
#   wireproxy -> abre ese túnel sin permisos especiales y lo ofrece como proxy local (HTTP)
#
# Uso: warp.sh <nombre> <puerto> <familia: 6 o 4>
# Cada túnel es un dispositivo WARP distinto y sale siempre con la misma familia de IP, para que
# la petición a YouTube y la descarga del audio lleven la misma IP (YouTube lo exige):
#   6 -> perfil completo: wireproxy prefiere IPv6 siempre que el destino lo tenga (YouTube lo tiene).
#        (Un perfil solo-IPv6 no funciona: el DNS de dentro del túnel deja de responder.)
#   4 -> perfil recortado a IPv4: sale con la IP IPv4 compartida de WARP.
# Este script vigila el túnel: si se cae lo relanza y, si main.py crea el archivo "rotate",
# registra un dispositivo nuevo (identidad nueva).
NAME="${1:-warp6}"
PORT="${2:-40001}"
FAMILY="${3:-6}"
D="${WARP_DIR:-/tmp/warp}/$NAME"
mkdir -p "$D" && cd "$D" || exit 1

# Prepara el perfil para wireproxy (recortado a IPv4 si toca) y añade el proxy local
make_conf() {
  python3 - "$FAMILY" "$PORT" <<'PY'
import re, sys
family, port = sys.argv[1], sys.argv[2]
keep = lambda a: ":" not in a
out = []
for line in open("wgcf-profile.conf"):
    m = re.match(r"\s*(Address|DNS|AllowedIPs)\s*=\s*(.*)", line)
    if m and family == "4":
        vals = [v.strip() for v in m.group(2).split(",") if v.strip() and keep(v.strip())]
        if not vals:
            continue
        line = f"{m.group(1)} = {', '.join(vals)}\n"
    out.append(line)
out.append(f"\n[http]\nBindAddress = 127.0.0.1:{port}\n")
open("wireproxy.conf", "w").write("".join(out))
PY
}

register() {
  rm -f wgcf-account.toml wgcf-profile.conf wireproxy.conf
  wgcf register --accept-tos >/dev/null 2>&1 || return 1
  wgcf generate >/dev/null 2>&1 || return 1
  make_conf || return 1
  echo "[$NAME] dispositivo WARP registrado (IPv$FAMILY)"
}

wait_s=20
while true; do
  if [ ! -s wireproxy.conf ] || [ -e rotate ]; then
    rm -f rotate
    if ! register; then
      echo "[$NAME] no se pudo registrar en WARP; reintento en ${wait_s}s"
      sleep "$wait_s"; [ "$wait_s" -lt 600 ] && wait_s=$((wait_s * 2))
      continue
    fi
    wait_s=20
  fi
  wireproxy -s -c wireproxy.conf &
  echo $! > pid
  wait $!
  echo "[$NAME] el túnel se ha cerrado; se relanza"
  sleep 3
done
