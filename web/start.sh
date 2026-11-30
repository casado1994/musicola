#!/bin/sh
# Arranca el generador de PO Tokens en segundo plano (solo accesible desde dentro) y luego la web.
if [ "${POT:-1}" != "0" ] && [ -x /usr/local/bin/bgutil-pot ]; then
  /usr/local/bin/bgutil-pot server --host 127.0.0.1 --port 4416 &
fi
# Dos salidas alternativas por Cloudflare WARP, una IPv6 y otra IPv4 (ver warp.sh). Se desactivan con WARP=0.
if [ "${WARP:-1}" != "0" ] && [ -x /usr/local/bin/wireproxy ] && [ -x /usr/local/bin/wgcf ]; then
  ./warp.sh warp6 40001 6 &
  # El segundo, después: Cloudflare limita los registros seguidos desde una misma IP
  # (si aun así lo rechaza, warp.sh reintenta solo hasta conseguirlo)
  (sleep 40; exec ./warp.sh warp4 40002 4) &
fi
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*' --workers 1
