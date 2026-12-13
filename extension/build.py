#!/usr/bin/env python3
"""Genera la extensión de Chrome a partir de la web (web/static) y la empaqueta.

  python3 extension/build.py            -> actualiza extension/ y crea dist/musicola-chrome.zip

La interfaz (app.js, style.css, la página) es la de la web, copiada tal cual: así la extensión
tiene siempre lo mismo que la web. Lo propio de la extensión: ext.js, yt.js, background.js,
manifest.json e icons/.
"""
import json, os, re, shutil, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "..", "web", "static")
DIST = os.path.join(HERE, "..", "dist")

shutil.copy(os.path.join(WEB, "app.js"), os.path.join(HERE, "app.js"))
shutil.copy(os.path.join(WEB, "style.css"), os.path.join(HERE, "style.css"))

html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
html = re.sub(r'\s*<link rel="manifest"[^>]*>', "", html)
html = re.sub(r'\s*<link rel="apple-touch-icon"[^>]*>', "", html)
html = re.sub(r'<link rel="icon"[^>]*>', '<link rel="icon" href="icons/32.png" type="image/png">', html)
html = re.sub(r'href="/style\.css[^"]*"', 'href="style.css"', html)
html = re.sub(r'<script src="/app\.js[^"]*"></script>',
              '<script src="yt.js"></script>\n  <script src="ext.js"></script>\n  <script src="app.js"></script>', html)
assert 'src="/' not in html and 'href="/' not in html, "queda alguna ruta absoluta en la página"
open(os.path.join(HERE, "player.html"), "w", encoding="utf-8").write(html)

manifest = json.load(open(os.path.join(HERE, "manifest.json"), encoding="utf-8"))
files = ["manifest.json", "background.js", "player.html", "app.js", "style.css", "yt.js", "ext.js", "README.md"]
files += ["icons/" + f for f in sorted(os.listdir(os.path.join(HERE, "icons")))]
os.makedirs(DIST, exist_ok=True)
out = os.path.join(DIST, "musicola-chrome.zip")
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(os.path.join(HERE, f), "musicola/" + f)
print(f"{out}  (versión {manifest['version']}, {len(files)} archivos)")
