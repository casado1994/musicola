#!/bin/sh
# Arranca el generador de PO Tokens en segundo plano (solo accesible desde dentro) y luego la web.
if [ "${POT:-1}" != "0" ] && [ -x /usr/local/bin/bgutil-pot ]; then
  /usr/local/bin/bgutil-pot server --host 127.0.0.1 --port 4416 &
fi
# Salida alternativa por Cloudflare WARP (ver warp.sh). Se desactiva con WARP=0.
if [ "${WARP:-1}" != "0" ] && [ -x /usr/local/bin/wireproxy ] && [ -x /usr/local/bin/wgcf ]; then
  ./warp.sh &
fi
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*' --workers 1
