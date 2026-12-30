# Léeme primero

La Tercera Cámara ([terceracamara.es](https://terceracamara.es/)) es una web estática de fiscalización ciudadana del BOE y de
las Cortes Generales. Publica una edición diaria y fichas que enlazan siempre al documento oficial. No es una web oficial del
Estado. Este documento es el punto de entrada para una IA o una persona nueva.

## Objetivo actual

Desde el 30-12-2026, la prioridad del proyecto es generar un tráfico significativo, con apuestas atrevidas y diferenciadoras dentro de las reglas. Estrategia de captación, por orden:

1. **Páginas temáticas** que respondan a lo que busca la gente, empezando por #149 «Pensiones 2027: cuánto suben, según el BOE».
2. **Una portada que reparta las visitas.**
3. **Empleo público por oposición.**
4. **Poda con `noindex`** de las páginas sin demanda.
5. **Picos de noticias:** proclamación de la JEC e investidura en directo.
6. **Un marcador público del Gobierno en funciones.**
7. **Imágenes para compartir.**
8. **Distribución automática en los canales propios de la web** (Telegram, Bluesky), con cuentas abiertas por el dueño, nunca por un agente.

## Si eres un agente que entra al proyecto, lee esto en este orden

1. `docs/LEEME-PRIMERO.md`: da la visión general, las reglas y el estado actual. **Obligatorio entero.**
2. `docs/REGLAS-EDITORIALES.md`: fija qué se puede publicar y cómo. **Obligatorio entero**: es corto y no se puede saltar.
3. `docs/DIARIO.md`: cuenta el trabajo reciente y sus motivos. **Obligatorias las entradas de las últimas 2–3 semanas.**
4. `docs/HOJA-DE-RUTA.md`: dice qué trabajo sigue y qué está aparcado. **Obligatorias las partes «En curso» y siguientes**
   (desde «En curso» hasta el final).
5. `docs/OPERACION.md`: explica cómo funciona la publicación. **Obligatorios los apartados sobre workflows, horarios,
   ventanas bloqueadas, «Cómo publicar» y la documentación de cada PR.**
6. `docs/DECISIONES.md`: guarda cada decisión y su motivo. **Solo consulta**: es muy largo; se busca por tema o número de PR y no se lee entero.
7. `README.md` y los documentos temáticos `docs/empleo-lenguaje-llano.md`, `docs/pruebas-titulos.md` y
   `docs/solicitud-acceso-senado.md`: **solo si la tarea toca ese tema.**

Tiempo de lectura estimado de los puntos obligatorios 1–5: **unos 31 minutos** (estimación: unas 6.261 palabras a unas 200 por minuto).

## Arquitectura

- `build.py` descarga el sumario del BOE y las publicaciones del Congreso, guarda la edición y genera todo el sitio HTML con
  las plantillas `template*.html`. Lo escrito a mano en `curated/` se aplica por encima.
- `main` solo lleva código. La rama `datos` guarda el estado: `data/` (ediciones), `state/` (datos acumulados) y `debug/`. Se
  lee y se escribe solo con `tools/datos.sh`; no se edita a mano ni se fusiona con `main`.
- GitHub Actions ejecuta todo. GitHub Pages sirve el sitio como artefacto (solo lo listado en `tools/publicables.txt`),
  detrás de Cloudflare. El HTML generado no se guarda en ninguna rama.
- Tras publicar, IndexNow avisa a los buscadores de las URLs nuevas o cambiadas.

### Workflows y horarios

Los cron están en **UTC fijo** y no cambian con el horario de verano. Horas de Europe/Madrid:

| Workflow | Qué hace | Invierno (UTC+1) | Verano (UTC+2) |
|---|---|---|---|
| Worker de `disparador/` | Lanza la edición diaria | 06:40, 07:40, 13:40, 20:40 | 07:40, 08:40, 14:40, 21:40 |
| `daily.yml` «Edición diaria» | Respaldo de la edición diaria; no hay respaldo nocturno | 06:37, 09:23, 14:07 | 07:37, 10:23, 15:07 |
| `vigilante.yml` «Vigilante de despliegues» | Cancela ejecuciones con más de 60 min en «waiting» | 08:40, 15:40, 22:40 | 09:40, 16:40, 23:40 |
| `observabilidad.yml` «Observabilidad de producción» | Comprueba que la edición está publicada | 10:50 | 11:50 |
| `lighthouse.yml` «Lighthouse» | Mide rendimiento y accesibilidad | Lunes 11:15 | Lunes 12:15 |
| `compactar-datos.yml` «Compactar datos» | Compacta la historia de `datos` si hace falta | Domingo 04:17 | Domingo 05:17 |

- `publicar.yml` «Publicar» se lanza con cada push a `main` (modo render, sin descargar nada) o desde `daily.yml` y
  `archivo.yml`. Es el único que publica la web y escribe en `datos`.
- `ci.yml` «Integración continua» se ejecuta en cada PR a `main`: compila, pasa las pruebas, regenera el sitio sin red y lo verifica.
- `archivo.yml` «Archivo histórico» se lanza solo a mano para rellenar o reprocesar ediciones pasadas. Todos admiten también
  lanzamiento manual desde Actions.

## Reglas innegociables

- **No inventar datos.** Solo datos reales de fuentes oficiales. Si falta un dato, se dice. Los sueldos solo salen de tablas oficiales.
- **El mismo tono para todo el arco político.** Seco y neutral con todos.
- **Coste cero y sin APIs de pago.**
- **100 % determinista y sin dependencias nuevas.** Nada de LLM en herramientas nuevas. La capa existente de Gemini
  (`redaccion.py`) se mantiene: propone titulares, entradillas y puntos clave en la edición diaria, solo publica lo que pasa
  la verificación contra la fuente y marca cada pieza como «Titular con IA». Si falla, queda la versión determinista; el
  render sin red solo usa lo guardado.
- **Nada corre en el ordenador del dueño.** El trabajo automático ocurre en GitHub Actions.
- **Privacidad.** El repositorio es público: no se publica el nombre del dueño ni su correo personal. El único correo público
  es contacto@terceracamara.es, también para los commits (`Tercera Cámara <contacto@terceracamara.es>`). Nunca se escriben
  cuentas ni secretos. Los nombres de personas solo salen del BOE y se refieren a su función pública.
- **Sin newsletter ni recogida de emails.** Para seguir la web hay RSS y Atom (`/seguir/`).
- **No se promociona la web desde las redes personales del dueño.**
- **No se calculan plazos ni fechas.** Se copian los que da la fuente oficial.
- **Ventanas bloqueadas** (Europe/Madrid): 7:10–8:10, 13:10–14:50, 16:57–17:57 y 20:10–21:10. Dentro de ellas no se empuja,
  no se fusiona y no se lanzan workflows.
- **Nunca empujar, fusionar ni lanzar workflows mientras haya ejecuciones de Actions** en `in_progress`, `queued`, `waiting`,
  `pending` o `requested`. En el entorno de trabajo compartido se usa el bloqueo `/tmp/boe-digest-push.lock` hasta que
  termina la CI.
- **`robots.txt` del BOE:** se respeta mediante `robots_boe.py`. `/diario_boe/xml.php?` está prohibido; se usan las páginas HTML oficiales permitidas.
- **No se esquivan bloqueos**, en particular el 403 de `congreso.es` (ni el del Senado): sin proxies, sin cabeceras falsas y sin relés.
- **Diseño:** sin subrayados en ningún sitio; los enlaces se distinguen por color, grosor o al pasar el ratón. Tablas de 4
  columnas como máximo, que quepan en 360 px. Listas (`fila_lista()`) antes que tarjetas.
- **Capturas** de los cambios visibles a 360, 375, 768 y 1280 px, en claro y en oscuro: sin desbordamiento horizontal y sin subrayados.
- No se tocan el extractor, los cron, el DNS, el tiempo de espera de Pages ni Cloudflare sin aprobación. Para hablar del
  envío por correo se dice «newsletter»: `tools/verificar.py` vigila que el sitio no lo prometa.

## Cómo se trabaja

1. Se trabaja en tandas de **2 PRs abiertas como máximo**, una PR por tarea, cada una en su rama. No hay commits directos en `main`.
2. Antes de abrir la PR: `python -m unittest discover tests`, `python build.py --render --sin-red --sitio-completo` y
   `python tools/verificar.py --modo ci` (0 hallazgos graves).
3. Lo visible pasa una **revisión externa de un «cliente misterioso»**, que da el veredicto **APTA** o **NO APTA**.
4. Desde el 29-12-2026, con un APTA del cliente misterioso y la autorización de Dirección se fusiona y publica sin preguntar
   al dueño. Antes de fusionar se comprueba esa autorización en la conversación de Dirección. La CI tiene que estar en verde.
5. Se fusiona con squash: `gh pr merge N --squash --match-head-commit <HEAD>`. Las ramas se actualizan con
   `git merge origin/main`; **sin rebase ni force-push**. La única excepción es la compactación automática de `datos`, que no
   cambia su contenido.
6. Tras la fusión, **«Publicar» tiene que salir en verde** y se comprueba producción con `curl` y `?v=` (por ejemplo,
   `?v=147`). Si «Publicar» agota el tiempo, **no se relanza**: se documenta y se avisa. Se informa a Dirección del SHA, la
   hora y la ejecución.
7. Cada PR actualiza `docs/DECISIONES.md`, `docs/HOJA-DE-RUTA.md` y **la entrada del día de `docs/DIARIO.md`**. Si cambia la
   operación, también `docs/OPERACION.md`. La CI avisa, sin bloquear, si una PR no toca el diario.
8. **Borrar ramas o datos solo con el sí del dueño.** También necesita su sí gastar dinero, tocar cuentas o promocionar la web.
9. Las PRs se citan siempre **con número y nombre corto**, por ejemplo #147 «Normas: títulos pobres y descripciones únicas».
   Código, commits, PRs y documentación van en español.

## Estado actual (30-12-2026)

- **Portada y archivo:** edición diaria del BOE y del Congreso (`/`, `/ediciones/`), resúmenes semanales (`/semana/`),
  buscador (`/buscar/`), mapa (`/mapa/`), RSS y páginas legales.
- **Normas:** fichas `/normas/BOE-A-….html` con títulos y descripciones basados en la materia oficial e historial de cambios,
  convalidaciones y derogaciones. También `/temas/` y `/plazos/`.
- **Empleo:** `/empleo/`, fichas propias de convocatorias, provincias, organismos, grupos A1–C2, ámbitos estatales y guía
  oficial de sueldos (`/empleo/sueldos-funcionarios.html`).
- **Diputados y provincias:** el archivo de la XV Legislatura: 350 fichas en `/diputados/` y 52 fichas
  `/diputados/provincia-*.html`. Las fichas de provincia incluyen preguntas, normas y votaciones.
- **Parlamento:** `/votaciones/`, `/tramitacion/`, `/seguimiento/`, `/preguntas/`, `/sesiones/`, `/rankings/`, y
  nombramientos en `/personas/` y `/nombramientos/`. El panel de decretos-ley está en la portada. El Senado está fuera de la
  automatización; `congreso.es` devuelve 403 desde el 27-11-2026.
- **Elecciones 2026:** `/elecciones/2026/` y sus 52 páginas por circunscripción, con las candidaturas del 29-N y los escaños de la XV y del 29-N.
- **Investidura:** `/investidura/` explica el procedimiento y recoge decretos y nombramientos publicados en el BOE.
- **Legislatura:** `legislatura.ESTADO_LEGISLATURA` está en `constituidas` (XVI Legislatura, constituida el 23-12-2026).

### A la espera de fuentes oficiales

- **Proclamación de la JEC:** faltan los resultados oficiales del 29-N y los electos. Al cargarlos en
  `curated/resultados_29n.json` y en `curated/senadores_29n.json` aparecerán los resultados, la comparativa XV–XVI y «Tus
  senadores» (ver [OPERACION.md](OPERACION.md)).
- **Investidura:** `legislatura.HITOS_INVESTIDURA` está vacío. Las rondas, propuestas y votaciones se añaden cuando las publique una fuente oficial.
- **Caducidad de las frases temporales: 31-01-2027.** Está definida en `FRASES_TEMPORALES` y `LIMITE_PROCLAMACION` de
  `legislatura.py` (campo `valido_hasta`, último día permitido). A partir del día siguiente, `tools/verificar.py` da un error
  grave si alguna sigue publicada. Es una fecha de revisión editorial, no un plazo legal.

## Próximos pasos

Por orden de la estrategia de captación:

1. **Páginas temáticas** que respondan a lo que busca la gente, empezando por #149 «Pensiones 2027: cuánto suben, según el BOE».
2. **Una portada que reparta las visitas.**
3. **Empleo público por oposición.**
4. **Poda con `noindex`** de las páginas sin demanda.
5. **Picos de noticias:** proclamación de la JEC e investidura en directo.
6. **Un marcador público del Gobierno en funciones.**
7. **Imágenes para compartir.**
8. **Distribución automática en los canales propios de la web** (Telegram, Bluesky), con cuentas abiertas por el dueño, nunca por un agente.

Otros pendientes, dentro de lo que permita la prioridad:

- **Diseño:** futura PR «Diseño: sistema común» (informe 89 del cliente misterioso).
- Revisar todas las frases temporales antes del 31-01-2027.
- **Prioridad media, títulos de normas:**
   - BOE-A-2026-10042: el título debe decir «tabaco» y el ámbito.
   - BOE-A-2026-11392: el recorte deja solo una fecha de la huelga.
   - BOE-A-2026-9793: el título debe conservar «transporte».
   - BOE-A-2026-10117: en el encabezado visible, «900.000 euros» sale sin contexto.
- Empleo: revisar en enero de 2027 las tablas salariales de 2027; tanda F (indexar fichas por organismo y añadir
   convocatorias de la comunidad a las provincias).
- Más adelante: enlazado interno (ediciones y normas por meses) y las tandas de «Qué cambia» y explicación de la jerga.
- Seguir la indexación y las visitas tras #145 «Normas: títulos y descripciones que dicen la materia»,
  #146 «Indexación: provincias, elecciones, investidura y empleo» y #147 «Normas: títulos pobres y descripciones únicas».
- **Aparcado o sin aprobar:** la XVI en las mismas URLs, el Senado en automático, la newsletter y el cobro,
  y el plan B de Cloudflare Pages.

## Mapa de documentos

| Documento | Contenido | Cuándo leerlo |
|---|---|---|
| [LEEME-PRIMERO.md](LEEME-PRIMERO.md) | Entrada al proyecto | Al empezar cualquier trabajo |
| [DIARIO.md](DIARIO.md) | Registro diario del trabajo | Para saber qué se ha hecho hace poco; se actualiza en cada PR |
| [DECISIONES.md](DECISIONES.md) | Decisiones fechadas y su motivo | Para consultar por qué algo es como es |
| [HOJA-DE-RUTA.md](HOJA-DE-RUTA.md) | Hecho, en curso y aparcado | Para elegir o cerrar una tarea |
| [OPERACION.md](OPERACION.md) | Horarios, publicación, incidencias y cargas manuales de datos | Antes de publicar o si algo falla |
| [REGLAS-EDITORIALES.md](REGLAS-EDITORIALES.md) | Reglas de contenido, lenguaje y diseño | Antes de cambiar cualquier contenido |
| [empleo-lenguaje-llano.md](empleo-lenguaje-llano.md) | Cómo se escriben lugares, organismos y plazos en empleo | Al tocar textos de empleo |
| [pruebas-titulos.md](pruebas-titulos.md) | Pruebas SEO de títulos y metadatos de provincias | Al tocar títulos o descripciones de provincias |
| [solicitud-acceso-senado.md](solicitud-acceso-senado.md) | Texto de la consulta de acceso al Senado | Si se retoma el acceso al Senado |
| [../README.md](../README.md) | Descripción general y contenido curado | Para añadir contenido a mano en `curated/` |
| [../AGENTS.md](../AGENTS.md) y [../CLAUDE.md](../CLAUDE.md) | Reglas técnicas para agentes | Antes de programar |
| [../ARQUITECTURA.md](../ARQUITECTURA.md) | Arquitectura detallada por módulos | Para entender o cambiar el código |
| [../tools/LEEME-datos.md](../tools/LEEME-datos.md), [../disparador/README.md](../disparador/README.md), [../geo/LEEME.md](../geo/LEEME.md) | Rama `datos`, disparador de Cloudflare y geometría del mapa | Al tocar esas piezas |
| Los `LEEME.md` de `tests/ficticios_resultados/` y `tests/ficticios_senadores/` | Datos ficticios de prueba, que nunca se publican | Al probar resultados o senadores |
