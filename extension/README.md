# Musicola para Chrome

La misma Musicola de la web (Inicio, búsqueda con sugerencias y por voz, playlists de YouTube,
mixes de artistas, radio, favoritos, listas, reproductor a pantalla completa…), con una ventaja:
**el audio se pide a YouTube desde tu navegador**, con tu conexión. Así no le afectan los
bloqueos que YouTube pone a veces al servidor. Si desde tu navegador fallase, usa el del servidor.

Las búsquedas, el Inicio, las playlists y las sugerencias se piden al servidor de Musicola, como
en la web. Tus favoritos, listas y cola se guardan en la extensión (no se comparten con la web).

## Instalar
1. Descarga `musicola-chrome.zip` y descomprímelo en una carpeta que no vayas a borrar.
2. En Chrome abre `chrome://extensions`.
3. Activa **Modo de desarrollador** (arriba a la derecha).
4. Pulsa **Cargar descomprimida** y elige la carpeta `musicola` (la que contiene `manifest.json`).
5. Fija el icono: pieza de puzle (barra de Chrome) → chincheta junto a *Musicola*.
6. Pulsa el icono: se abre Musicola en una pestaña.

Chrome puede avisar al arrancar de que hay extensiones en modo desarrollador: es normal.

## Actualizar
Sustituye los archivos de la carpeta por los nuevos y pulsa ↻ en la tarjeta de Musicola en
`chrome://extensions`. Los favoritos, las listas y la cola se conservan.

## Para desarrolladores
La interfaz se copia de la web: `python3 extension/build.py` actualiza `extension/` y crea
`dist/musicola-chrome.zip`. Lo propio de la extensión: `ext.js`, `yt.js`, `background.js`,
`manifest.json` e `icons/`.
