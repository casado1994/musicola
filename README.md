# Musicola para Android 🎵

App de Android para escuchar música de YouTube **sin anuncios y sin servidor**: busca y saca el audio directamente desde el móvil, con el mismo extractor que usa [NewPipe](https://newpipe.net).

- Búsqueda de **canciones** (catálogo de YouTube Music) o de **vídeos**
- Solo audio, que sigue sonando **con la pantalla apagada o con la app cerrada**
- Controles en la notificación, en la pantalla de bloqueo, en los auriculares Bluetooth y en **Android Auto**
- Cola de reproducción, aleatorio, repetir (todo/una) y favoritos
- La cola y la posición se recuperan al volver a abrir la app
- **Compartir → Musicola** desde la app de YouTube para reproducir ese vídeo

## Versión web 🌐

La carpeta `web/` tiene Musicola como página web, para usarla desde cualquier navegador. Para desplegarla gratis en Render:

1. Entra en https://render.com/deploy?repo=https://github.com/casado1994/musicola, regístrate con GitHub y da acceso al repositorio `musicola`.
2. Render lee `render.yaml` y te pide dos valores:
   - **MUSICOLA_TOKEN**: la contraseña que pedirá la web. Pon una larga.
   - **YT_COOKIES**: déjala vacía por ahora.
3. Pulsa **Deploy**. En unos 5 minutos tendrás una dirección del tipo `https://musicola-xxxx.onrender.com`.

Lo que hay que saber:
- **Se duerme tras 15 minutos sin uso.** La primera visita después tarda alrededor de un minuto en arrancar.
- **YouTube a veces bloquea servidores en la nube** (*"Sign in to confirm you're not a bot"*). La web está montada para que eso no la pare, sin cookies:

### Cómo evita la web los bloqueos de YouTube

1. **Tres salidas a Internet.** La IP del servidor (`directa`) y dos túneles gratuitos de Cloudflare WARP (`warp6`, con IPv6, y `warp4`, con IPv4). YouTube las valora por separado: si bloquea una, la misma canción sale por otra sin que se note.
2. **La IP del servidor solo hace lo que tú pides.** Las precargas (preparar los primeros resultados y las siguientes de la cola) son lo que más hace desconfiar a YouTube: salen solo por los túneles, con ritmo y con un tope por hora. Al poner una canción precargada, el resto del audio baja por la ruta directa.
3. **Sin insistir.** Si YouTube bloquea una salida, se deja descansar (cada vez más tiempo) en vez de reintentar, y los túneles piden una identidad nueva.
4. **Lo ya escuchado no vuelve a pedirse.** El audio completo se guarda en el navegador (hasta 600 MB): al repetir una canción no hace falta ni el servidor ni YouTube, y sigue sonando aunque el servidor esté limitado o no haya cobertura.
5. **Se mantiene al día sola.** Cada noche un workflow mira si hay versión nueva de `yt-dlp`, la prueba y la sube; el servidor se reconstruye con ella (y con los datos de cliente de YouTube actualizados).

Para ver el estado: `/diag/rutas` (prueba cada salida de principio a fin), `/healthz` y `/debug`.

Variables opcionales: `WARP=0` (sin túneles), `SPEC_PER_HOUR` (tope de precargas por hora, 150), `SPEC_VIA_DIRECT=1` (precargas por la IP del servidor, como antes). Las cookies (`YT_COOKIES` o la página `/cookies`) siguen existiendo como último recurso, pero ya no hacen falta.

Ninguna de estas medidas puede *garantizar* que YouTube no bloquee un servidor de un centro de datos; lo único que YouTube no bloquea es una conexión doméstica.

## Android Auto 🚗

En el coche aparecen **Favoritos**, **Recientes** y un botón de **búsqueda**. También funciona por voz: *"Ok Google, pon Bohemian Rhapsody en Musicola"*.

Android Auto oculta las apps que no vienen de Google Play. Para activarla (solo una vez):
1. En el móvil, abre los **ajustes de Android Auto** (Ajustes → Dispositivos conectados → Android Auto).
2. Baja hasta **Versión** y tócala **10 veces** seguidas. Acepta el aviso para activar el modo desarrollador.
3. Menú ⋮ (arriba a la derecha) → **Ajustes de desarrollador** → activa **Fuentes desconocidas**.
4. Vuelve a los ajustes de Android Auto → **Personalizar menú de aplicaciones** (o "Launcher") y comprueba que Musicola está marcada.
5. Conecta el móvil al coche. Musicola aparece junto al resto de apps de música.

## Conseguir el APK con GitHub (sin instalar nada)

1. Crea una cuenta en GitHub, si no la tienes, y un repositorio nuevo **privado** (por ejemplo, `musicola`).
2. Sube el contenido de esta carpeta al repositorio. Puedes hacerlo de dos maneras:
   - **Desde la web:** "Add file" → "Upload files" y arrastra todos los archivos y carpetas. Incluye la carpeta `.github`: en Windows y Mac está oculta, así que actívalo para verla.
   - **Con git:**
     ```bash
     git init && git add . && git commit -m "Musicola"
     git branch -M main
     git remote add origin https://github.com/TU_USUARIO/musicola.git
     git push -u origin main
     ```
3. Ve a la pestaña **Actions** del repositorio. Verás "Compilar APK" en marcha; tarda unos 5–8 minutos.
4. Cuando termine con ✅, entra en la ejecución y descarga **musicola-apk** en el apartado *Artifacts*. Es un zip con `app-debug.apk` dentro.
5. Pasa el APK al móvil, ábrelo y permite "instalar apps de origen desconocido" cuando te lo pida.

Cada vez que subas cambios se genera un APK nuevo. Se instala **encima** del anterior y conservas los favoritos, porque el proyecto incluye una clave de firma fija (`app/musicola.keystore`).

## Compilar en tu PC (alternativa)

Abre la carpeta con Android Studio y usa *Build → Build APK(s)*. También puedes ejecutar `./gradlew assembleDebug`.

## Cuando deje de funcionar

YouTube cambia cosas cada pocas semanas y NewPipe lo arregla con nuevas versiones del extractor. Si las canciones dejan de sonar o falla la búsqueda:

1. Mira la última versión en https://github.com/TeamNewPipe/NewPipeExtractor/releases
2. Cambia el número en `app/build.gradle.kts`:
   ```kotlin
   implementation("com.github.TeamNewPipe:NewPipeExtractor:v0.27.1")
   ```
3. Sube el cambio. GitHub compila un APK nuevo.

## Cómo está hecho

| Archivo | Qué hace |
|---|---|
| `data/YouTube.kt` | Búsqueda y metadatos (NewPipeExtractor) |
| `playback/StreamResolver.kt` | ID de vídeo → URL del mejor audio (m4a), con caché de 4 h |
| `playback/YoutubeHttpDataSource.java` | Peticiones de audio al estilo NewPipe, para que YouTube no las corte |
| `playback/PlaybackService.kt` | ExoPlayer (Media3) y la sesión multimedia: segundo plano y notificación |
| `ui/` | Interfaz en Jetpack Compose |

## Licencia y aviso

Usa código de NewPipe y de NewPipeExtractor, ambos con licencia **GPL-3.0**, así que este proyecto también lo es. Es para uso personal: saltarse los anuncios va contra los Términos de Servicio de YouTube.
