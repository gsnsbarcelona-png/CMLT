# Tweet Automation

Aplicación web local para generar tweets a partir de datos reales de la LES/LEC (o manualmente), revisarlos, copiarlos y opcionalmente publicarlos en X (Twitter) con un click.

**App desplegada:** https://tweet-automation-lzai.onrender.com/ (pide la contraseña `APP_PASSWORD` configurada en Render; la primera carga tras un rato sin uso tarda ~30–60 s porque el plan gratuito duerme el servidor).

En Compose hay nueve modos visibles por defecto — **Calendario**, **Día de partido** (pack en un clic: calendario + H2H de cada partido de hoy), **Resultados** (marcadores de la última jornada), **Stats**, **H2H Hoy**, **Duelo 1v1**, **Top/Ranking**, **Efeméride** y **Cruce LEC**. Los modos de datos reales arman el texto con frases fijas a partir de los datos reales; la app no usa IA. Las preguntas de cierre tienen varias redacciones alternativas (`app/services/phrasing.py`) y se evita repetir las usadas hace poco, así regenerar da un texto distinto.

- **Calendario**: próximos partidos de **LES** y/o **LEC**, datos reales de la API pública de LoL Esports.
- **Stats**: "stats curiosas" (KDA, winrate, first blood, rivalidad/head-to-head entre equipos, y rango en ranked SoloQ vía lolpros.gg) con datos reales de **gol.gg** y **lolpros.gg**. **Split actual** o **Todo el año** (todos los torneos del año combinados), foco en un equipo/jugador, o rivalidad de un par puntual.
- **H2H Hoy**: preview del partido de LES de hoy (autodetectado) — historial directo, forma reciente de cada equipo, 2 variantes (historial / forma reciente). El selector de equipos incluye rivales de EMEA Masters (no solo LES), para cuando un equipo de LES se cruza ahí con alguien que nunca jugó en LES.
- **Duelo 1v1**: para el partido de hoy/mañana (autodetectado), compara el KDA de temporada del jugador con más partidos en cada carril compartido por ambos equipos (roster y rol vía lolesports.com, stats vía gol.gg) — una tarjeta por carril con datos, ninguna si no hay suficiente info (no inventa alineaciones ni cruces históricos entre esos jugadores, esos datos no están disponibles).
- **Top/Ranking**: top 3 real de una categoría de **gol.gg** para el split actual — KDA y farmeo (CS/min) por jugador; dragones/partida, torres/partida, primera sangre % y duración media (equipos que más rápido cierran) por equipo. Si hay menos de 3 con datos suficientes lo dice en vez de inventar posiciones. 2 variantes: foco en el líder y top 3 resumido. No incluye "partidas más rápidas" individuales (gol.gg no lo expone en listado, requeriría visitar cada partida una por una) ni el líder del split anterior como dato de contraste (la app no guarda histórico entre splits) — solo la media del split actual.
- **Efeméride**: "un día como hoy" de la historia de la LES/Superliga, con una base curada de hitos verificados (no es scraping en vivo — ver limitaciones). 2 versiones: completa y "dato rápido".
- **Cruce LEC**: conecta la LES con la LEC — comparativa de rendimiento en vivo (gol.gg de ambas ligas) o jugadores que pasaron por las dos ligas (base curada). 2 tonos: dato sorprendente y pregunta a debate.

Cada resultado (y cada borrador/tweet del historial) tiene un botón **Copiar** para pegarlo directamente donde publiques manualmente, sin depender de la API de X. Calendario/Stats/Manual usan el editor compartido de abajo, con **Guardar borrador**/**Publicar ahora**; los modos que muestran varias variantes en tarjetas (H2H Hoy, Duelo 1v1, Efeméride, Cruce LEC) tienen un botón **Guardar** por tarjeta — nada se guarda solo, eliges qué variante(s) quedan como borrador.

La pestaña **Stats** muestra cómo funcionan los tweets publicados desde la app: impresiones, likes, RTs, respuestas, citas y guardados, más el engagement medio por formato, por hora de publicación (hora de Madrid) y por día de la semana, y los 5 mejores tweets. Las métricas se piden a X (API v2, `public_metrics`, con las mismas credenciales de publicar) solo al pulsar **Actualizar desde X**, como mucho una vez por hora y tweet y solo de los tweets del periodo elegido: cada lectura cuenta para el límite o el coste de tu plan de X. Si el plan no permite leer, la pestaña lo dice y no rompe nada más. En las comparativas un hilo cuenta una vez, por su primera parte.

Alternativa gratis a la API: **Importar CSV de X** sube el CSV que exporta analytics.x.com (Analytics → Contenido → Exportar datos, por post). Actualiza las métricas de los tweets publicados desde la app y, con la casilla marcada, añade también los publicados a mano en X como «Fuera de la app (CSV)» para que cuenten en las estadísticas (no salen en el Historial). Reconoce las columnas del export antiguo y del nuevo, en inglés o en español; las respuestas a otras cuentas (texto que empieza por @) se omiten y, si el CSV trae solo la fecha, ese tweet no cuenta en el análisis por hora. Reimportar actualiza sin duplicar.

**Conoce al equipo** (grupo Contenido) genera un hilo de presentación de un equipo de la LES o la LEC: portada, un tweet por jugador (TOP, JUNGLA, MID, ADC, SUPPORT) con nombre real, país, edad, equipos anteriores y títulos, otro con el staff técnico y un cierre con las menciones. Marca como «(nuevo)» a los fichajes recientes. La plantilla oficial sale de LoL Esports y la ficha de cada jugador de [Leaguepedia](https://lol.fandom.com) (contenido CC BY-SA). Si la plantilla oficial aún no está actualizada, escribe los nicks en **Plantilla confirmada** (separados por comas). Lo que no está en esas fuentes no se inventa, se omite, así que revisa cada parte antes de publicarla.

Cuando Calendario o Resultados no caben en un tweet salen como **hilo**. Además de Guardar/Copiar cada parte, **Publicar hilo en X** publica todas las partes encadenadas: cada una responde a la anterior, así que en X se ve como un hilo. La imagen adjunta va en la primera parte. Si una parte falla (por ejemplo por el límite de publicaciones), las anteriores quedan publicadas y el botón pasa a **Continuar hilo**, que sigue desde la que falló sin repetir nada. Para revisarlo en X antes de publicar, ábrelo **parte por parte**: «Abrir en X» en la parte 1, publícala, copia su enlace y pégalo en la parte 2, cuyo botón la abre ya como respuesta (y así hasta la última). La imagen va en la primera parte.

### Imagen adjunta (opcional)

Cualquier tweet (el del editor compartido, cada tarjeta de los modos múltiples, o un borrador ya guardado en la pestaña Borradores) puede llevar una imagen adjunta al publicarse en X. Formas de elegirla:

- **Automática**: cuando el resultado tiene un equipo de LES como protagonista claro (ej. Stats de un equipo puntual, H2H, Duelo, Top/Ranking de categoría de equipo, Efeméride con equipos, Cruce LEC de un equipo), aparece un botón "🛡️ Nombre del equipo" que trae su escudo directo de la API de LoL Esports (`getTeams`, campo `image`) — no hay imágenes curadas a mano, ni en categorías de jugador (gol.gg no da el equipo de cada jugador, no se inventa).
- **Fusión de escudos ("VS")**: cuando hay exactamente 2 equipos sugeridos (H2H, Duelo), aparece además "⚔️ Fusionar escudos" — arma un composite con los dos escudos lado a lado y un círculo "VS" en el medio (Pillow, server-side). Si no se encuentra el escudo de alguno de los dos, el botón directamente no aparece en vez de armar un composite a medias.
- **Fondo de marca**: el botón "🎨 Fondo del programa" (siempre disponible, no depende de equipos) arma un composite con el fondo del programa (`app/data/branding/background.png`) y el logo (`app/data/branding/logo.png`, PNG con fondo transparente) pegado del lado derecho (Pillow, server-side, ver `image_service.compose_branded_image`). Para cambiar el fondo o el logo, reemplaza esos dos archivos (mismos nombres) — no hace falta tocar código.
- **Manual**: botón "🖼️ Imagen" para subir cualquier archivo (PNG/JPG/GIF/WEBP, máx. 5 MB) — reemplaza a la sugerencia automática si había una.

La subida de medios a X sigue el endpoint v1.1 (`media/upload`) aunque el tweet se publique con la API v2 — usa las mismas 4 credenciales de X ya configuradas, sin permisos extra.

## Requisitos previos

- Python 3.11 o superior.
- Una cuenta de X (Twitter) y acceso a [developer.x.com](https://developer.x.com).

## Instalación

Desde PowerShell, en la carpeta del proyecto:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
```

Después completa `.env` con tus credenciales (ver abajo).

## Conseguir las credenciales de X (Twitter)

Este es el paso más delicado, seguilo en orden:

1. Ve a [developer.x.com](https://developer.x.com) y aplica para una cuenta de developer (el plan **Free** alcanza, incluye ~500 posts/mes).
2. Crea un **Project** y una **App** dentro del portal.
3. En la configuración de la App → **"User authentication settings"** → habilita OAuth 1.0a, tipo de app "Web App" (o similar). Elige permisos **"Read and Write"** (por defecto viene en solo lectura). Vas a tener que completar un Callback URL (puedes poner `http://localhost:8000/callback`, no se usa realmente) y una Website URL (puede ser cualquiera, ej. tu perfil de X).
4. En la sección **"Keys and tokens"** de la App, copia:
   - **API Key** y **API Key Secret** → van en `X_API_KEY` / `X_API_SECRET`.
5. En la misma pantalla, genera (botón **"Generate"**) el **Access Token and Secret**.
   > Importante: si ya los habías generado *antes* de configurar los permisos "Read and Write", **regenéralos** — si no, la publicación va a fallar con error 403.
6. Copia esos valores en `X_ACCESS_TOKEN` / `X_ACCESS_TOKEN_SECRET`.

## Calendario LES/LEC/EMEA Masters

No requiere configuración: `LOLESPORTS_API_KEY` en `.env.example` ya trae un valor funcional (la key pública que usa el propio sitio lolesports.com). Solo tendrías que tocarla si Riot la rota en el futuro y el modo Calendario empieza a fallar con error 502.

Además de LES y LEC, el Calendario tiene una tercera liga: **EMEA Masters** (torneo semi-profesional que reúne a los mejores equipos de las ligas regionales europeas, incluida la LES — ej. el clasificatorio de Movistar KOI Fénix a EMEA Masters Summer 2026, que a su vez es la vía de la región EMEA para clasificar al WSCI). Mismo mecanismo que LES/LEC: `LEAGUE_HANDLE_EMEA_MASTERS` en `.env` controla la arroba de cierre (default `@EMEAmasters`, la cuenta oficial). Si Riot lanza otra liga/torneo nuevo y quieres sumarlo, hay que resolver su `leagueId` a mano contra `GET /persisted/gw/getLeagues` (mismo endpoint, ver comentario en `lolesports_service.py`) y agregarlo a `LEAGUE_IDS`/`LEAGUE_LABELS`/`LEAGUE_HASHTAGS`/`LEAGUE_ORDER`/`LEAGUE_HANDLE_SETTINGS`.

## Stats (gol.gg)

Tampoco requiere key (gol.gg es scraping de HTML público), pero **sí requiere mantenimiento manual en cada split nuevo**: los nombres de torneo cambian y hay que actualizarlos en `.env`.

- `GOLGG_TOURNAMENT`: el split actual (ej. `LES 2026 Summer`), usado cuando el scope es "Split actual".
- `GOLGG_YEAR_TOURNAMENTS`: lista separada por comas de todos los torneos del año (Kick-off + Spring + Spring Playoffs + Summer + Summer Playoffs), usada para el scope "Todo el año" y siempre para la rivalidad/head-to-head.
- `LEC_TOURNAMENT`: torneo de LEC usado en "Cruce LEC" (ej. `LEC 2026 Summer Season` — ojo que en gol.gg el nombre de la LEC lleva "Season" al final, a diferencia de LES).
- `EMEA_MASTERS_TOURNAMENTS`: lista separada por comas de los torneos de EMEA Masters en gol.gg (región `WR` ahí, no `ES`). H2H la combina con `GOLGG_YEAR_TOURNAMENTS` — un equipo de LES que juega EMEA Masters se cruza con rivales que nunca jugaron en LES, y sin esto el historial/forma reciente de ese cruce sale siempre vacío.
- `GOLGG_SEASON`: el código de temporada de gol.gg (ej. `S16`), generalmente se mantiene igual todo el año calendario.

**Para encontrar el nombre exacto de un torneo nuevo** (ej. al arrancar un split), no hace falta buscar a mano en la web: la app expone `GET /api/generate/stats/available-tournaments` (parámetros opcionales `season` y `region`, por defecto la temporada configurada y `ES` — pasar `region=WR` para EMEA Masters, o `region=` vacío/omitido en la URL para buscar en todas las regiones), que pega directo al endpoint real que usa `gol.gg/tournament/list/` y devuelve el nombre exacto (`trname`), cantidad de partidos y rango de fechas de cada torneo. Con el server corriendo: `curl http://localhost:8000/api/generate/stats/available-tournaments`.

### Ranked SoloQ (lolpros.gg)

La categoría **Ranked (SoloQ)** de Stats no usa gol.gg sino [lolpros.gg](https://lolpros.gg): consulta en vivo el rango actual y el pico histórico de cada jugador de la LES (tier, LP, W/L). No requiere key ni configuración.

- **Solo consulta en vivo al generar el tweet** — la app no guarda historial de rangos ni corre nada en segundo plano (coherente con que no hay scheduler/cron), así que dos generaciones separadas por horas pueden reflejar rangos distintos, eso es lo esperado.
- El listado de jugadores sale directo del roster actual de gol.gg (`fetch_player_stats`), no hay una lista curada a mano.
- El slug de lolpros.gg se deriva automáticamente como el nombre de gol.gg en minúsculas (`https://lolpros.gg/player/{slug}`). Si algún jugador puntual no resuelve (nombre distinto entre ambos sitios, cuenta no encontrada), se omite en silencio de esa generación — no rompe el tweet, simplemente no aparece como candidato esa vez.
- Se evaluó `op.gg` como fuente alternativa pero se descartó: sus páginas de invocador no exponen un bloque de datos explotable sin ejecutar JS (a diferencia de lolpros.gg, que es server-rendered).
- Mismo cacheo en memoria de 5 minutos que gol.gg (ver más abajo), para no repetir ~30 pedidos si se genera varias veces seguidas.

### Arrobas y hashtags

`LEAGUE_HANDLE_LES`, `LEAGUE_HANDLE_LEC`, `CUSTOM_HASHTAGS` y `TEAM_HANDLES` en `.env` controlan qué se agrega al final de cada tweet generado. `TEAM_HANDLES` es una lista `Nombre de equipo:@handle` separada por comas, cargada a mano — la app nunca adivina un handle de equipo, así que si agregas una liga/torneo con equipos nuevos hay que sumarlos ahí. **Ojo**: `UB Alma Mater` queda **sin handle a propósito** — se probaron `@UniBarcelona` (cuenta general de la universidad) y `@EsportsUB` (que resultó ser el Servei d'Esports general de la UB, no el equipo de LoL) y ninguno de los dos es correcto. Agregalo si consigues el handle real del equipo.

## Cruce LEC: base de jugadores

`app/data/les_lec_players.json` es una base curada (no scraping en vivo) de jugadores verificados que jugaron en LES/Superliga y en LEC. Para sumar uno nuevo, agrega una entrada con `player`, `fact` (el dato, con números/fechas concretas), `context` (matiz o dato secundario) y `source` (de dónde salió, no se muestra en el tweet) — verificando bien antes de cargarlo, la app no chequea esto por vos.

## Efeméride: base de hitos históricos

`app/data/les_anniversaries.json` es la misma idea que la anterior pero para "un día como hoy": una base curada de hitos de la historia de la LES/Superliga con fecha exacta (`month`, `day`, `year`, `headline`, `detail`, `era_name`, `teams`, `today_connection`, `source`). Liquipedia y Leaguepedia están protegidas con Cloudflare y no se pueden scrapear ni para investigar, así que expandir esta base es 100% manual: investigar con fuentes cruzadas y cargar a mano.

## Correr la app

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Abre [http://localhost:8000](http://localhost:8000) en el navegador.

Si te faltan credenciales, la app va a arrancar igual y te va a avisar con un cartel en la parte superior — puedes seguir usando lo que sí esté configurado (por ejemplo, generar y copiar tweets sin credenciales de X).

## Usarla desde el móvil (PWA / APK)

La app es instalable como PWA: desde Chrome en Android, abres la URL y eliges **"Instalar app"** (o "Agregar a pantalla principal"). Queda con ícono propio y abre a pantalla completa. La interfaz se adapta a pantallas chicas. Toda la lógica (gol.gg, lolesports, lolpros.gg, publicación en X) sigue corriendo en el servidor, así que el móvil necesita llegar a un servidor donde corra la app.

**Opción rápida, en casa:** corre la app en tu PC con `--host 0.0.0.0` y abre `http://IP-de-tu-PC:8000` desde el móvil en la misma Wi-Fi. Ojo: sin HTTPS Chrome no ofrece instalarla como app, pero se puede usar desde el navegador.

**Opción completa, desde cualquier lado:** sube la app a un servidor con HTTPS (Render, Fly.io, un VPS...). En ese caso:

1. **Activa el login, es obligatorio.** Carga `APP_PASSWORD` (la contraseña para entrar) y `SESSION_SECRET` (genéralo con `python -c "import secrets; print(secrets.token_hex(32))"`). Sin `APP_PASSWORD` cualquiera que encuentre la URL podría publicar en tu cuenta de X.
2. Arranca uvicorn detrás del proxy HTTPS con `--proxy-headers --forwarded-allow-ips="*"`, para que la cookie de sesión se marque como `Secure`:
   ```
   uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"
   ```
3. La base de datos tiene que persistir entre despliegues (`DATABASE_URL` apuntando a Postgres, o SQLite en un disco persistente). Ahí se guardan borradores, historial **e imágenes**.
4. Carga también en el servidor las credenciales de X y la config de gol.gg que tenías en `.env`.

**Render:** el repo incluye `render.yaml` (Blueprint). En render.com: New → Blueprint → elige este repo, y carga `APP_PASSWORD` y las 4 claves de X cuando lo pida. `SESSION_SECRET` se genera solo. Ojo: el plan gratuito tiene disco efímero y duerme tras ~15 min sin uso; para no perder nada configura `DATABASE_URL` (siguiente párrafo).

**Base de datos persistente (recomendado en Render gratis):** el disco del plan gratuito se borra en cada deploy/reinicio, y con él los borradores, el historial y las plantillas. Para evitarlo crea una base Postgres gratuita en [Neon](https://neon.tech) o [Supabase](https://supabase.com) (no uses el Postgres gratis de Render: caduca a los 30 días), copia su cadena de conexión y ponla en Render → Environment como `DATABASE_URL` (vale el formato `postgres://...` o `postgresql://...`). Las tablas se crean solas al arrancar. Las imágenes (subidas, tarjetas y composiciones) también se guardan en esa base, así que sobreviven a los despliegues; las que ningún tweet usa se borran solas a los 30 días para no llenar los 0,5 GB del plan gratuito. Sin `DATABASE_URL`, en Render la app avisa en el log de que todo se perderá. Como respaldo extra, abajo de la web hay botones **Descargar / Restaurar** que exportan e importan borradores e historial en JSON (restaurar dos veces no duplica nada; las imágenes no van en la copia).

**Torneos del split:** por defecto la temporada y los torneos de LES, LEC y EMEA Masters se descubren solos desde gol.gg (cache de 6 h; si gol.gg falla se usan los valores de `.env`). Para forzarlos a mano pon `GOLGG_AUTODISCOVER=false`.

**APK:** con la PWA ya publicada en HTTPS, [Bubblewrap](https://github.com/GoogleChromeLabs/bubblewrap) (`npx @bubblewrap/cli init --manifest https://TU-DOMINIO/static/manifest.webmanifest` y después `build`) genera un `.apk` que abre la app a pantalla completa. Para que no muestre la barra de URL hay que guardar el `assetlinks.json` que te genera Bubblewrap en `static/well-known/assetlinks.json`; la app lo sirve en `/.well-known/assetlinks.json`, y esa ruta queda abierta aunque el login esté activo.

Con `APP_PASSWORD` vacía (el valor por defecto) no se pide login, y la app funciona en local igual que siempre.

## Estructura del proyecto

```
app/
  main.py, config.py, db.py, models.py, auth.py (login opcional)
  data/         # les_anniversaries.json, les_lec_players.json (bases curadas)
  routers/      # tweets, images (subida de imágenes)
                # generate/ (paquete, un sub-router por dominio: calendar, stats, duel,
                #            anniversary, league_comparison, top_ranking, results)
  services/     # x_service, char_count,
                # lolesports_service (Calendario), golgg_service (Stats/H2H/Cruce LEC),
                # history_service (Efeméride), crossover_service (Cruce LEC: jugadores),
                # ranked_service (Stats: ranked SoloQ via lolpros.gg),
                # duel_service (Duelo 1v1: roster/rol de lolesports.com + stats de gol.gg),
                # image_service (composite "VS" de dos escudos y fondo de marca, con Pillow)
static/         # frontend (HTML/CSS/JS, sin build step) + PWA (manifest, sw.js, icons/)
tests/          # pytest, con mocks para X, LoL Esports y gol.gg

data/             # gitignored -- generado en runtime
  tweets.db       # SQLite (borradores, historial)
  images/         # imágenes subidas a mano o descargadas para adjuntar a un tweet
```

## Correr los tests

```powershell
pytest
```

Los tests corren sin necesidad de credenciales reales (mockean las llamadas a X y a las fuentes de datos).

## Limitaciones conocidas

- El conteo de caracteres es una aproximación: las URLs se cuentan siempre como 23 caracteres (igual que el acortador t.co de X) y el resto se cuenta por code point Unicode. Puede diferir levemente del conteo real de X en casos extremos (emojis raros, texto CJK).
- No hay scheduler/calendario: la publicación es siempre manual e inmediata.
- Pensada para un solo usuario: el login es una única contraseña (`APP_PASSWORD`), no hay cuentas.
- Stats "Todo el año" combina splits con **promedio ponderado por partidos jugados** — una aproximación razonable para stats curiosas, no matemáticamente exacta para ratios como K:D (no es lo mismo que recalcular desde los totales crudos de kills/deaths).
- gol.gg necesita mantenimiento manual cada split nuevo (ver sección Stats arriba, incluye cómo encontrar el nombre del torneo nuevo sin buscar a mano) — si Stats empieza a devolver "no hay datos" o 502, seguramente hay que actualizar `GOLGG_TOURNAMENT`/`GOLGG_YEAR_TOURNAMENTS`.
- Las respuestas de gol.gg y de lolpros.gg se cachean en memoria 5 minutos (por proceso, se pierde al reiniciar el server) para no repetir pedidos innecesarios — si el dato en vivo cambia, puede tardar hasta 5 minutos en reflejarse.
- Ranked (SoloQ) no guarda historial: cada generación consulta lolpros.gg en el momento, no hay tracking de evolución de rango a lo largo del tiempo (ver sección "Ranked SoloQ" arriba). Puede tardar hasta 20-30 segundos porque consulta ~30 páginas de lolpros.gg (en paralelo, pero es un sitio externo sin API).
- Efeméride y Cruce LEC (jugadores) usan bases curadas chicas, no scraping en vivo — la mayoría de los días no van a tener una efeméride exacta (muestra la más cercana y lo aclara) y la lista de cruces de jugadores es corta. Expandirlas es manual (ver secciones arriba).
- No hay handle verificado para UB Alma Mater (ver sección de arrobas arriba) — no se le arroba en los tweets hasta que se consiga el real.
- Duelo 1v1 depende de que lolesports.com tenga cargado el rol de cada jugador en `getTeams` — confirmado en vivo que algunos equipos lo tienen incompleto (la mayoría de los jugadores sin rol asignado), lo que da menos tarjetas de las esperadas para esos equipos. No hay forma de completarlo desde la app, es un dato de Riot. Tampoco confirma alineaciones oficiales del partido (Riot no las publica de antemano): si un equipo tiene más de un jugador en el mismo rol, se elige el que más partidos jugó esta temporada como proxy de titular.
- Top/Ranking en categorías de jugador no muestra el equipo de cada jugador — la tabla de jugadores de gol.gg no expone esa columna, no se cruza con otra fuente para no arriesgar un match incorrecto. El dato de contraste es siempre la media del split actual; no hay forma de comparar contra el líder del split anterior porque la app no guarda histórico de stats entre splits.
- No hay Alembic ni otro sistema de migraciones: `init_db()` solo crea tablas nuevas y aplica un `ALTER TABLE` idempotente para las pocas columnas que se fueron agregando después (ver `_add_column_if_missing` en `db.py`) — sirve para este proyecto chico, pero un cambio de esquema más grande necesitaría hacerse a mano.
- La imagen adjunta a un tweet no se valida contra los requisitos de X (dimensiones, relación de aspecto) — si X la rechaza, se muestra el error tal cual lo devuelve la API en vez de anticiparlo del lado de la app.

## Troubleshooting

| Error al publicar | Causa probable |
|---|---|
| "credenciales... inválidas o expiraron" (401) | Keys de X mal copiadas o revocadas. |
| "permisos insuficientes" (403) | La app no tiene permisos "Read and Write", o el Access Token se generó antes de cambiarlos (hay que regenerarlo). |
| "muy similar a uno reciente" (403 duplicado) | X no permite publicar el mismo texto dos veces seguidas. Modifica el tweet. |
| "Límite de publicaciones alcanzado" (429) | Se llegó al límite del plan Free (~500 posts/mes). |
