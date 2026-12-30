# BOE Digest & Cortes en Directo

> **¿Eres nuevo en el proyecto (IA o persona)? Empieza por [docs/LEEME-PRIMERO.md](docs/LEEME-PRIMERO.md).** El registro diario del trabajo está en [docs/DIARIO.md](docs/DIARIO.md).

Publicación diaria y automática sobre lo que publica el BOE y lo que hacen diputados y
senadores. Se actualiza sola: nadie tiene que tocar nada cada día.

**Web:** https://terceracamara.es/

> ¿Vas a tocar el código? Empieza por [ARQUITECTURA.md](ARQUITECTURA.md) (cómo está hecho)
> y [AGENTS.md](AGENTS.md) (reglas de trabajo).

## Cómo funciona

Todo ocurre dentro de GitHub, sin servidores:

1. Cuatro veces al día (07:40, 08:40, 14:40 y 21:40 en verano; 06:40, 07:40, 13:40 y 20:40 en invierno: cron en UTC fijo, ver ARQUITECTURA.md §3), un Worker de Cloudflare
   (`disparador/`) lanza el workflow `.github/workflows/daily.yml`, que ejecuta
   `build.py`. El workflow conserva tres cron propios como respaldo (05:37, 08:23 y
   13:07 UTC: 06:37, 09:23 y 14:07 en invierno; 07:37, 10:23 y 15:07 en verano). El
   pase de la noche no tiene respaldo a propósito, para no abrir la edición del día
   siguiente pasada la medianoche UTC. Cada pase rehace
   la edición del día: por la mañana entra el BOE; a mediodía y por la noche, lo que
   haya publicado el Congreso (preguntas, tramitación, votaciones).
2. `build.py` descarga el sumario del BOE del día y las últimas publicaciones oficiales del
   Congreso (BOCG y Diarios de Sesiones). El Senado está fuera de la automatización (ver
   más abajo).
3. Redacta los artículos y guarda la edición en `data/AAAA-MM-DD.json`.
4. Fusiona por encima lo que haya en `curated/` (ver más abajo) y regenera el sitio
   a partir de las plantillas. Los datos (`data/`, `state/`, `debug/`) se guardan en la
   rama `datos` y la web se publica como artefacto de GitHub Pages (`publicar.yml`):
   el HTML generado no se guarda en ninguna rama y el bot no escribe en `main`.

## Redacción: con modelo o sin él

El pipeline funciona en los dos modos y nunca se queda a medias.

**Sin modelo (por defecto).** Redacción determinista: limpia los títulos oficiales, deduplica,
extrae el identificador `BOE-A-…`, detecta qué hace cada norma y construye el titular a partir
de su objeto, no de su número. Explica además qué es el instrumento jurídico (real decreto,
orden, resolución…). No inventa nada porque no puede.

**Con modelo (opcional).** Sirve cualquier proveedor compatible con la API de OpenAI. Se
configura sin tocar código, en Settings del repositorio:

- `Secrets and variables → Actions → Variables`: `LLM_BASE_URL` (por ejemplo
  `https://api.groq.com/openai/v1`) y `LLM_MODEL`.
- `Secrets and variables → Actions → Secrets`: `LLM_API_KEY`.

Si falta cualquiera de los tres, se usa el modo determinista sin fallar.

> GitHub Models se retiró el 30 de julio de 2026, así que esa vía ya no existe.

## Contenido curado: `curated/`

El regenerador sobrescribe `data/AAAA-MM-DD.json` cada vez que corre. Para que el trabajo
escrito a mano no se pierda, existe `curated/`: cualquier fichero `curated/AAAA-MM-DD.json`
se fusiona **por encima** de lo generado ese día.

Solo hay que incluir las claves que se quieran fijar. Por ejemplo, para quedarse con una
sección de Cortes escrita a mano y dejar que el BOE se regenere solo:

```json
{ "cortes": { "feed": [ ... ], "scoreboard": { ... } } }
```

Para **añadir** artículos sin reemplazar los que se hayan recolectado solos, se usa
`feed_append` (o `stories_append` en la sección del BOE):

```json
{ "cortes": { "feed_append": [ { "headline": "…" } ] } }
```

La edición fusionada queda marcada con `"curated": true`.

## El Senado, fuera de la automatización

El Senado sirve su web detrás de Akamai y deniega en el borde las peticiones que llegan
desde rangos de centro de datos: GitHub Actions recibe siempre un `403 Access Denied`.
Se le preguntó por la vía formal (`docs/solicitud-acceso-senado.md`) y respondió que no
tiene API ni conexión para la reutilización automatizada de sus datos.

Consecuencias prácticas:

- `build.py` tiene `SENADO_ACTIVO = False`: no se llama a `fetch_senado()` y no se gastan
  peticiones condenadas al 403. La función se conserva para cuando cambie la situación.
- La nota de cobertura lo dice cada día: «El Senado no ofrece por ahora acceso
  automatizado a sus datos, así que esta sección cubre solo el Congreso».
- El antiguo recolector local (`senado_local.py`) se retiró: estaba roto y exigía
  ejecutar en el equipo del mantenedor. Una pieza suelta del Senado se puede añadir a
  mano con `feed_append` en `curated/AAAA-MM-DD.json`.

Deliberadamente **no** se usa un runner self-hosted de GitHub Actions: en un
repositorio público, cualquiera que abra un pull request podría lograr ejecución de
código en la máquina que lo aloja.

## SEO e indexación por buscadores e IA

Cada ejecución, además de `index.html`, genera:

- `ediciones/AAAA-MM-DD.html`: una página estática por edición, con URL propia,
  enlace a la anterior/siguiente y su propio `<title>`, descripción y JSON-LD.
  Es lo que hace que cada día pueda encontrarse por separado en un buscador, no
  solo "la portada de hoy".
- `ediciones/index.html`: el índice del archivo. GitHub Pages **no sirve
  listados de directorio**, así que sin esta página `/ediciones/` sería un 404 y
  las ediciones que salen de la ventana de render se quedarían sin ningún enlace
  que las alcance.
- `sitemap.xml`: portada, archivo y **todas** las ediciones publicadas —no solo
  las de la ventana de `MAX_DAYS`— cada una con su fecha de modificación real.
- `feed.xml`: RSS 2.0 con las últimas ediciones.

La portada lleva además el contenido de la edición de hoy ya escrito en el HTML
que se sirve —el JS lo vuelve a pintar igual al cargar, así que para un humano no
cambia nada— porque los rastreadores de los modelos de lenguaje (GPTBot,
ClaudeBot, CCBot, PerplexityBot…) normalmente no ejecutan JavaScript: si el
contenido solo viviera dentro del `<script>` con los datos, verían una página
casi vacía.

`robots.txt` no restringe ningún rastreador y `llms.txt` explica en texto plano,
para agentes automatizados, qué es el sitio, cómo está organizado y cómo citarlo.

### La regla del titular en los datos estructurados

En el JSON-LD de cada norma, `name` es **siempre el título oficial** tal cual lo
publica el BOE, y el titular de la casa va aparte en `alternativeHeadline`.
Publicar el titular —que es editorial, va en mayúsculas y está afilado a
propósito— como nombre de la norma, junto a su identificador `BOE-A-…`, sería
afirmarle a una máquina que la norma se llama así. Es exactamente lo que las
reglas editoriales de más abajo prohíben, y el formato pensado para que las
máquinas ingieran hechos es el peor sitio para saltárselas.

Por lo mismo, `datePublished` usa la fecha del sumario que se leyó de verdad
(`boe.fechaISO`), no la de la edición: `fetch_boe` retrocede hasta tres días si
el BOE del día todavía no está publicado.

### Fechas de modificación

No se usa el mtime del fichero —`actions/checkout` deja todo con la hora del
checkout— ni la fecha de la edición, porque cuando `curated/` añade o corrige
algo en un día ya publicado, esa página cambia y hay que decírselo al buscador. `build.py` compara el HTML recién generado con el que hay
en disco y lleva el registro en `state/ediciones.json`.

### IndexNow

Tras desplegar, el workflow «Publicar» (`publicar.yml`) avisa por
[IndexNow](https://www.indexnow.org/) a Bing, Yandex, Seznam, Naver, Yep e
Internet Archive de las URLs que han cambiado. `build.py` deja la lista en
`indexnow.json` (host `terceracamara.es`, clave servida en
`https://terceracamara.es/<clave>.txt`, hasta 1.000 URLs: portada, archivo,
páginas cambiadas y fichas del día). El aviso solo sale en los modos `diario` y
`archivo`, después de un despliegue correcto; un repintado (`render`, por
ejemplo tras fusionar código en `main`) no avisa. No hace falta cuenta en
ningún buscador, y si uno no responde, el paso no tumba la publicación
(`continue-on-error`).

Google no participa en IndexNow y retiró el ping de sitemaps en 2023, así que
ahí hace falta Search Console. El sitio está dado de alta como propiedad de
**dominio** (`sc-domain:terceracamara.es`), que cubre todo el dominio, y la
verificación sigue apoyada en dos vías a la vez, a propósito:

- la etiqueta `<meta name="google-site-verification">` en `template.html`, y
- el fichero `googlec4619d97b763e0b5.html` en la raíz.

**Ninguna de las dos se puede borrar.** Si se cae la que esté activa, Google
desverifica la propiedad y deja de reportar; con dos, hace falta perder ambas.

## Diagnóstico: `debug/last-run.json`

Cada ejecución deja ahí el detalle de qué URL se pidió, con qué código de respuesta y cuánto
se descargó. Es el primer sitio donde mirar cuando una fuente deja de responder.

## Reglas editoriales

Están en el `SYSTEM_PROMPT` de `build.py` y son innegociables:

- No se inventa ningún dato, cifra, nombre ni cita. Solo se usa lo que aparece en la
  publicación oficial.
- No se atribuye a nadie una frase que no figure literalmente en el documento.
- La mordacidad se reparte por igual entre todos los grupos políticos. Ningún día puede
  quedar como un ataque desproporcionado a un solo partido.
- Cada pieza de la sección Cortes enlaza al PDF oficial del que sale.
- La sátira va en el titular y en el ángulo, nunca en los hechos.

## Puesta en marcha

1. **Settings → Pages**: origen **GitHub Actions** (despliegue por artefacto). El
   workflow «Publicar» (`publicar.yml`) monta `_site/` con `tools/montar_sitio.py`
   según `tools/publicables.txt`, lo sube con `actions/upload-pages-artifact` y lo
   despliega con `actions/deploy-pages`. No se usa «Deploy from a branch»: el HTML
   generado no está en ninguna rama. «Publicar» se lanza con un push a `main`
   (modo `render`), desde «Edición diaria» y «Archivo histórico», o a mano.
2. **Settings → Actions → General → Workflow permissions**: `Read and write permissions`.
3. (Opcional) Configurar `LLM_BASE_URL`, `LLM_MODEL` y `LLM_API_KEY` como se indica arriba.
4. **Actions → Edición diaria → Run workflow** para la primera ejecución.

## Otros workflows

Todos los cron están en UTC fijo y no siguen el cambio de hora.

| Workflow | Cuándo | Qué hace |
|---|---|---|
| Integración continua (`ci.yml`) | cada pull request hacia `main`, y a mano | renderiza sin red y pasa `tools/verificar.py` |
| Compactar datos (`compactar-datos.yml`) | domingos 03:17 UTC (04:17 en invierno, 05:17 en verano) | mide la rama `datos` y la compacta si pasa de los umbrales |
| Observabilidad de producción (`observabilidad.yml`) | cada día 09:50 UTC (10:50 en invierno, 11:50 en verano) | comprueba que la edición del día está publicada |
| Vigilante de despliegues (`vigilante.yml`) | cada día 07:40, 14:40 y 21:40 UTC (08:40, 15:40 y 22:40 en invierno) | cancela ejecuciones atascadas más de 60 minutos en «waiting» |
| Lighthouse (`lighthouse.yml`) | lunes 10:15 UTC (11:15 en invierno, 12:15 en verano), y en PR que toquen su configuración | mide rendimiento y accesibilidad de producción |
| Archivo histórico (`archivo.yml`) | solo a mano | rellena ediciones pasadas por tramos |

## Ejecutar en local

```bash
pip install -r requirements.txt
python build.py            # recolecta el día de hoy y regenera index.html
python build.py --render   # solo regenera el HTML desde data/
python build.py --date 2026-09-17
python build.py --render --sin-red   # sin ninguna petición HTTP, como en la integración continua
python tools/verificar.py --modo ci  # comprobaciones de calidad sobre el resultado
```

## Estructura

```
build.py                    pipeline: recolección, redacción, renderizado y SEO
tools/verificar.py          comprobaciones de calidad (integración continua y salud diaria)
tools/publicables.txt       lo que se publica en la web (único sitio donde se declara)
tools/datos.sh              trae y guarda los datos en la rama datos
template.html               plantilla de la portada (marcadores __DIGEST_DATA__, __SSR_*__)
template_edicion.html       plantilla de cada página de archivo (ediciones/AAAA-MM-DD.html)
template_archivo.html       plantilla del índice del archivo (ediciones/index.html)
assets/style.css            hoja de estilos compartida por portada y ediciones
data/AAAA-MM-DD.json        una edición por día (en la rama datos)
curated/AAAA-MM-DD.json     contenido escrito a mano, se fusiona por encima
debug/last-run.json         diagnóstico de la última ejecución
state/senado.json           último boletín del Senado leído (sin uso mientras SENADO_ACTIVO = False)
state/ediciones.json        fecha de última modificación real de cada edición
docs/                       notas del proyecto
geo/provincias.json         contornos de las provincias para el mapa de /provincias/ (estático, IGN)
index.html                  generado por build.py — no editar a mano
ediciones/AAAA-MM-DD.html   generado por build.py — página propia por edición
ediciones/index.html        generado por build.py — índice del archivo
sitemap.xml                 generado por build.py
feed.xml                    generado por build.py — RSS de las últimas ediciones
llms.txt                    descripción del sitio para agentes/IA (estático, no se regenera)
<clave>.txt                 clave de IndexNow (estático, no tocar ni renombrar)
robots.txt                  sin restricciones para ningún rastreador (estático)
.github/workflows/daily.yml automatización diaria
.github/workflows/publicar.yml  construye y despliega el artefacto de GitHub Pages
.github/workflows/ci.yml    integración continua de cada pull request
disparador/                 Worker de Cloudflare que lanza los pases diarios
```
