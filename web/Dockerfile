FROM python:3.12-slim

# Deno: el runtime de JavaScript que yt-dlp necesita para YouTube
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Generador de PO Tokens (bgutil-pot, en Rust: <50 MB de RAM) + su plugin para yt-dlp.
# Ayuda a saltarse "Sign in to confirm you're not a bot" sin cookies.
ARG TARGETARCH
ARG POT_VERSION=v0.8.1
RUN set -e; \
    case "${TARGETARCH:-amd64}" in arm64) a=aarch64 ;; *) a=x86_64 ;; esac; \
    base="https://github.com/jim60105/bgutil-ytdlp-pot-provider-rs/releases/download/${POT_VERSION}"; \
    python -c "import sys, urllib.request as u; u.urlretrieve(sys.argv[1], '/usr/local/bin/bgutil-pot'); u.urlretrieve(sys.argv[2], '/tmp/pot.zip')" \
        "$base/bgutil-pot-linux-$a" "$base/bgutil-ytdlp-pot-provider-rs.zip"; \
    chmod +x /usr/local/bin/bgutil-pot; \
    python -m zipfile -e /tmp/pot.zip "$(python -c 'import site; print(site.getsitepackages()[0])')"; \
    rm /tmp/pot.zip; \
    python -c "import yt_dlp_plugins.extractor.getpot_bgutil_http"

# Cloudflare WARP sin permisos especiales: wgcf (registro) + wireproxy (túnel -> proxy local).
# Da al servidor una salida a Internet que YouTube no trata como centro de datos: sin cookies.
ARG WGCF_VERSION=2.2.30
ARG WIREPROXY_VERSION=v1.1.3
RUN set -e; a="${TARGETARCH:-amd64}"; \
    python -c "import sys, urllib.request as u; u.urlretrieve(sys.argv[1], '/usr/local/bin/wgcf'); u.urlretrieve(sys.argv[2], '/tmp/wp.tgz')" \
        "https://github.com/ViRb3/wgcf/releases/download/v${WGCF_VERSION}/wgcf_${WGCF_VERSION}_linux_$a" \
        "https://github.com/windtf/wireproxy/releases/download/${WIREPROXY_VERSION}/wireproxy_linux_$a.tar.gz"; \
    tar -xzf /tmp/wp.tgz -C /usr/local/bin wireproxy; rm /tmp/wp.tgz; \
    chmod +x /usr/local/bin/wgcf /usr/local/bin/wireproxy; \
    wgcf --help >/dev/null; wireproxy --version

# Tailscale (salida por tu casa, ver ts.sh): binarios oficiales, la última versión estable
RUN set -e; a="${TARGETARCH:-amd64}"; \
    v=$(python -c "import json, urllib.request as u; print(json.load(u.urlopen('https://pkgs.tailscale.com/stable/?mode=json'))['TarballsVersion'])"); \
    python -c "import sys, urllib.request as u; u.urlretrieve(sys.argv[1], '/tmp/ts.tgz')" \
        "https://pkgs.tailscale.com/stable/tailscale_${v}_$a.tgz"; \
    tar -xzf /tmp/ts.tgz -C /tmp; cp /tmp/tailscale_${v}_$a/tailscale /tmp/tailscale_${v}_$a/tailscaled /usr/local/bin/; \
    rm -rf /tmp/ts.tgz /tmp/tailscale_*; tailscale version

COPY . .
RUN chmod +x start.sh warp.sh ts.sh

# Menos memoria: limita el montón de JavaScript de Deno y la fragmentación de Python
ENV DENO_V8_FLAGS=--max-old-space-size=192 \
    MALLOC_ARENA_MAX=2 \
    PYTHONUNBUFFERED=1

# Render (y otros) indican el puerto en la variable PORT
ENV PORT=8000
EXPOSE 8000
CMD ["./start.sh"]
