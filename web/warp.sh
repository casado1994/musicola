#!/bin/sh
# Salida alternativa a Internet por Cloudflare WARP (gratis, sin cuenta ni cookies).
# YouTube bloquea a menudo las IP de centros de datos ("confirma que no eres un bot");
# por WARP las peticiones salen con una IP de Cloudflare, que YouTube trata como un usuario normal.
#   wgcf      -> registra un dispositivo WARP y genera su perfil WireGuard
#   wireproxy -> abre ese túnel sin permisos especiales y lo ofrece como proxy local (HTTP)
# Este script vigila el túnel: si se cae lo relanza y, si main.py crea el archivo "rotate",
# registra un dispositivo nuevo (identidad nueva).
D="${WARP_DIR:-/tmp/warp}"
PORT="${WARP_PORT:-40001}"
mkdir -p "$D" && cd "$D" || exit 1

register() {
  rm -f wgcf-account.toml wgcf-profile.conf wireproxy.conf
  wgcf register --accept-tos >/dev/null 2>&1 || return 1
  wgcf generate >/dev/null 2>&1 || return 1
  { cat wgcf-profile.conf; printf '\n[http]\nBindAddress = 127.0.0.1:%s\n' "$PORT"; } > wireproxy.conf
  echo "[warp] dispositivo WARP registrado"
}

wait_s=20
while true; do
  if [ ! -s wireproxy.conf ] || [ -e rotate ]; then
    rm -f rotate
    if ! register; then
      echo "[warp] no se pudo registrar en WARP; reintento en ${wait_s}s"
      sleep "$wait_s"; [ "$wait_s" -lt 600 ] && wait_s=$((wait_s * 2))
      continue
    fi
    wait_s=20
  fi
  wireproxy -s -c wireproxy.conf &
  echo $! > pid
  wait $!
  echo "[warp] el túnel se ha cerrado; se relanza"
  sleep 3
done
