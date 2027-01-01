# Hoja de ruta

Qué está hecho, qué está en curso y qué está aparcado, con el motivo.
Se actualiza en la misma PR que cambie el estado de un frente.
El detalle de lo ya publicado está en [DECISIONES.md](DECISIONES.md) y [DIARIO.md](DIARIO.md).

## Hecho

- **Base y operación:** edición diaria del BOE y del Congreso con archivo histórico determinista; publicación por artefacto de GitHub Pages y rama `datos`, con `main` solo para código (#19 «Publicación por artefacto de Pages y rama datos (PR 1 de 2)», #20 «main solo código: fuera el HTML generado y los datos de main (PR 2 de 2)»); salud, observabilidad, vigilante, correcciones, páginas legales, analítica sin cookies y etiqueta de titulares con IA (#16 «Fase A: robustez (CI, salud diaria y Senado fuera de la automatización)», #23 «Audiencia (1/3): analítica sin cookies, canales RSS por entidad y páginas legales», #25 «Vigilante de despliegues atascados», #33 «TC-009: observabilidad de producción y días sin edición», #36 «TC-017: página /correcciones/ y aviso en cada pieza corregida», #68 «Legal: titulares IA, analítica sin cookies y fuentes Congreso/Senado con fecha», #97 «Edición diaria: etiqueta de titulares con IA», #99 «Ediciones: quitar la frase antigua de IA del índice», #103 «Salud: no abrir incidencias en modo reproceso»). El Senado está fuera de la automatización.
- **Normas y ediciones:** historial de cambios y convalidaciones y backfill de referencias del BOE (#143 «Normas: historial de cambios y convalidaciones desde el BOE»); títulos con la materia oficial y descripciones sin importes (#145 «Normas: títulos y descripciones que dicen la materia»); títulos completos y descripciones únicas (#147 «Normas: títulos pobres y descripciones únicas»); descripciones de portada y feed (#131 «Sitio: descripción de portada y del feed»); votaciones con títulos únicos (#132 «Votaciones: títulos únicos»); índices, canonicales, sitemaps y datos estructurados.
- **Empleo público:** hub ligero e indexable, fichas propias, provincias y organismos en listas sin tarjetas, guía oficial de sueldos y páginas por grupo y ámbito (#108 «Empleo: quitar el noindex de /empleo/», #133 «Empleo: hub en lenguaje llano, ligero e indexable», #134 «Empleo: fichas propias para convocatorias estatales (AGE)», #135 «Empleo: guía oficial de sueldos de funcionarios (A1–C2)», #136 «Empleo: páginas por grupo (A1–C2) y grandes ámbitos estatales», #137 «Empleo: sueldo oficial inline en fichas (Hacienda 2026 + RPT)», #138 «Empleo: organismos sin tarjetas y enlaces desde /normas/»).
- **Legislatura, elecciones y diseño:** XV Legislatura archivada, estado único de la XVI, comparativa XV–XVI preparada para la JEC, investidura y fin de la campaña del 29-N (#128 «Legislatura: la XV, archivada», #129 «Fichas: frase de constitución», #139 «Legislatura: estado único XVI constituida y fin de textos 29-N», #141 «Cortes: investidura y Gobierno en funciones», #142 «Elecciones: comparativa XV vs XVI y puente JEC listo»); mejoras de indexación de provincias, elecciones, investidura y empleo (#146 «Indexación: provincias, elecciones, investidura y empleo»); resúmenes por provincia, imágenes para compartir, página 404 y diseño sin subrayados (#111 «Elecciones: fichas de provincia completas», #115 «Elecciones: imagen para redes por provincia», #118 «Diputados: ¿quién votó qué en tu provincia?», #123 «Fichas: ruta sin subrayar y resúmenes a 360 px», #124 «Sitio: página 404 propia», #127 «Fichas de provincia: qué se pregunta y qué publica el BOE», #144 «UX: contraste en /investidura/ y grupos archivados en /diputados/»).
- **Documentación de traspaso:** documentos en `docs/` (#107 «Docs: traspaso»), completados con `docs/LEEME-PRIMERO.md` y `docs/DIARIO.md` en #148 «Docs: LEEME-PRIMERO y diario del proyecto». Cada PR actualiza la entrada del día del diario.
- La prueba de títulos, description y canonical de #75 «SEO 1b: prueba de títulos en /diputados/provincia-X.html» se cerró el 22-12-2026 como inconcluyente; se levantó la congelación de esas etiquetas.

## En curso

- **#151 «Empleo: páginas por oposición»** (PR en curso, rama `empleo/paginas-por-oposicion`): una página por cuerpo en `/empleo/policia-nacional/`, `/empleo/guardia-civil/` y `/empleo/agentes-hacienda-publica/`, con requisitos, plazas y publicaciones del BOE. Las tres páginas muestran sueldo: Policía Nacional y Guardia Civil, sueldo base de C1 y complemento de destino del nivel 17 con las tablas de Hacienda de 2027; Agentes de la Hacienda Pública, los totales publicados por Hacienda para los niveles 16 y 22 del mismo año. El resumen de las tres avisa de los pagos que no incluye esa cifra. Títulos sin año y línea automática que indica si ya se ha publicado la convocatoria del año de generación.

- **#150 «Portada: puerta de entrada a lo que la gente busca»** (fusionada, `6301523a`): entrada sobre fondo diferenciado (`.portada-hero`) en dos columnas en escritorio y compacta en móvil (primer titular de «Ahora en el BOE» visible sobre la barra fija a 360×800), buscador único por ancho, accesos directos sin tarjetas ni subrayados con flecha, tres cifras clave honestas (`cifras_clave.py` sincronizado con #149 `810a1ae8`) con llamadas a la acción internas, «Lo más consultado» bajo «El BOE de hoy» con caducidad (`curated/portada_destacados.json`), banda fina de legislatura y contrastes ≥4,5:1 (informes 89, 92 y 94); incluye noticias sin repetir entre la entrada y «El BOE de hoy», acceso «Pensiones 2027» legible en móvil y separación entre «350» y «ESCAÑOS» en el hemiciclo.

- **«CI: rama de rediseño y pensiones en .gitignore»** (PR en curso, rama `ci/rama-rediseno`): ejecuta la CI en las PR y los push de `rediseno/sala-y-diario` e ignora el HTML generado de `/pensiones/`. Necesita la aprobación de Dirección antes de fusionarse en `main`.

- **«Publicar: desplegar solo desde main y vista previa sin coste»** (PR en curso, rama `publicar/solo-main`): protege el despliegue para que solo ocurra desde `main` y añade la vista previa como artefacto de Actions de 7 días. Necesita la aprobación de Dirección antes de fusionarse. Es el primer paso de la fase 0 del rediseño «Sala y diario»; las fases del rediseño irán a `rediseno/sala-y-diario` y no a `main` hasta que el dueño lo revise.

### Rediseño integral «Sala y diario» (desde el 31-12-2026)

Rama de integración `rediseno/sala-y-diario`. Nada del rediseño llega a `main` ni se publica sin revisión del responsable. Detalle en [DECISIONES.md](DECISIONES.md).

- **Fase 0 · Base e inventario:** rama de integración creada; inventario de partida y comparación en `docs/rediseno/` y `tools/comparar_inventario.py` (PR «Rediseño fase 0: inventario de partida», contra la rama de integración). El blindaje de `publicar.yml` está en `main` desde #152 «Publicar: desplegar solo desde main y vista previa sin coste». Línea base regenerada con los datos de `5feae584`.
- **Fase 1 · Tokens, tipografía y base (hecha):** fusionada en `rediseno/sala-y-diario` (#155, `dc0a761e`).
- **Fase 2 · Cabecera, pie, navegación y barra móvil (en curso):** `navegacion_sd.py`, `assets/marca-sd.svg`, estilos en `assets/sala-y-diario.css`, documentación de combinaciones prohibidas en `docs/rediseno/paleta.md` y pruebas de contraste y navegación (PR «Rediseño fase 2: cabecera, pie, navegación y barra móvil», contra `rediseno/sala-y-diario`).
- **Fases 2 a 9:** cabecera, pie y navegación (conservando la barra inferior móvil rediseñada); portada «sala + lector + edición» con integración orgánica de los bloques actuales; maqueta 3D del hemiciclo (con versión oscura específica, sin filtro CSS); interacciones; estados límite; páginas de sección; resto de páginas; calidad final y entrega al responsable.

### Estrategia de tráfico (desde el 30-12-2026)

1. **Páginas temáticas** que respondan a lo que busca la gente, empezando por **#149 «Pensiones 2027: cuánto suben, según el BOE»** (rama `temas/pensiones`): guía en `/pensiones/` sobre la plantilla reutilizable `temas.py` + `curated/temas/pensiones.json`. Tras los informes 90 y 91 (NO APTA por presentación), incorpora las correcciones de tablas, fechas, cifras clave y orden de normas relacionadas; pendiente de nueva revisión y de fusión.
2. **Portada que reparta las visitas.** La PR de la portada incluirá, del informe 89 del cliente misterioso, A1 (noticia o accesos como protagonistas, aviso de legislatura en una banda fina, lista estática «Ahora en el BOE» en lugar de la cinta y menos franjas antes del contenido), A3 (contrastes de la portada), M5 (cinta que corta palabras) y las tres cifras clave con números grandes.
3. **Empleo público por oposición.**
4. **Poda con `noindex`** de las páginas sin demanda.
5. **Picos de noticias:** proclamación de la JEC e investidura en directo.
6. **Marcador público del Gobierno en funciones.**
7. **Imágenes para compartir.**
8. **Distribución automática en los canales propios de la web** (Telegram, Bluesky). Las cuentas las abre el dueño, nunca un agente.

### Otros pendientes

- **Rediseño: titular corto e informativo para las normas.** Las reglas de recorte de #158 «Normas: titulares generados sin frases rotas» se abandonaron porque el informe 107 encontró 16 de 30 fichas cortadas antes de decir de qué trataban, aunque el sentido ya era correcto. Mientras tanto, los titulares fragmento se sustituyen por el título oficial completo del BOE, con tamaño según su longitud, y la entradilla indica el organismo y la fecha de publicación. Queda pendiente en el rediseño crear un titular corto que informe de la materia sin alterar el sentido.
- **Futura PR «Diseño: sistema común»** (informe 89 del cliente misterioso):
  - **A2:** contenedor de 1100 px también en `/empleo/` y líneas de 68 caracteres como máximo.
  - **M2:** tipografía con 3 papeles (titulares, texto, datos y etiquetas) y sin `system-ui`.
  - **M1:** estados hover y focus comunes.
  - **Modo oscuro:** contraste de al menos 4,5:1.
  - **M4:** áreas táctiles de 44 px.
  - **Espaciado:** escala de 4/8 px.
  - **M3:** `/empleo/` más corta en móvil.
  - **Informe 94, baja gravedad — titular técnico:** priorizar en la entrada de la portada una noticia que afecte a más gente o explicar en lenguaje llano las siglas del titular técnico.
  - **Informe 94, baja gravedad — tarjetas de la zona inferior:** unificar los estilos de las tarjetas y paneles de la zona inferior de la portada (recuadro «+N», Cortes y diputados) y sus espaciados.
  - **Informe 94, baja gravedad — ajuste fino de textos:** revisar las etiquetas y fuentes de las cifras, la repetición de «Titular con IA», los separadores dobles y los enlaces de «Lo más consultado».
  - **Informe 95, baja gravedad — hueco a 768 px:** a 768 px quedan 212 px vacíos debajo de las cifras de la entrada de la portada.
  - **Informe 95, baja gravedad — «El BOE de hoy»:** la lista «El BOE de hoy» ha perdido peso visual al desaparecer la tarjeta destacada.
  - **Informe 98 (#151 «Empleo: páginas por oposición»), baja gravedad:** recuperar el tamaño de las cifras móviles (ahora 26–31 px, antes 32 px); explicar «BOE» la primera vez que aparece; aumentar el texto secundario pequeño en móvil («Convocatoria de 2026», «Bruto, 2027»); precisar en el aviso del sueldo lo que se cobra durante la academia («una vez en activo»); pulir frases como la redundancia «La Policía Nacional es el Cuerpo Nacional de Policía» y la explicación del subgrupo C1 en Guardia Civil.
- **Prioridad media: pendientes de títulos y encabezados de normas** (revisión del cliente misterioso de #147 «Normas: títulos pobres y descripciones únicas», 30-12-2026; todavía sin abrir):
  - BOE-A-2026-10042: el title debe decir «tabaco» y el ámbito.
  - BOE-A-2026-11392: el recorte deja solo una fecha de la huelga.
  - BOE-A-2026-9793: el title debe conservar «transporte».
  - BOE-A-2026-10117: en el encabezado visible, «900.000 euros» sale sin contexto.
  - Siguen abiertos tras «Normas: titulares generados sin frases rotas»: ese arreglo solo sustituye titulares que son fragmentos, y estos cuatro no lo son. 10042 y 9793 ya dicen «tabaco» y «transporte» en el titular guardado; el pendiente es el title. 11392 pierde la segunda fecha de la huelga. 10117 añade «900.000 euros» a un encabezado que sí tiene materia.
- **A la espera de fuentes oficiales:** cargar los datos de la proclamación de la JEC (resultados, comparativa XV–XVI y «Tus senadores»; ver [OPERACION.md](OPERACION.md)) y de la investidura. Revisar las frases temporales antes de que caduquen el 31-01-2027 (`legislatura.py`). No hay un feed público en directo de Interior para la noche electoral.
- **Empleo, enero de 2027:** revisar las tablas salariales de 2027 (Real Decreto-ley 37/2026) y el posible 0,5 % adicional de 2026.
- **Tanda 9 (Fable):** clasificador de interés público y extractor de valor añadido, todavía en la rama `seo/interes-publico-y-valor-anadido`, sin conectar a `build.py`. Pendiente revisarla, el `noindex` previsto, guardar sección y epígrafe en `data/`, priorizar las páginas indexables en el tope diario y una tercera muestra de unas 60 normas.
- **Enlazado interno, siguientes pasos** (tras #102 «SEO: enlazado interno»): ediciones por mes y `/normas/` por meses, con menos prioridad que la tanda E. `/personas/` de la A a la Z queda fuera porque choca con la poda prevista.
- **Tanda 4 (normas)** y **tanda 5 (jerga):** «Qué cambia» primero en las fichas de norma (solo puntos verificados, sin LLM) y, después, explicar la jerga junto al dato con `<details>` nativo, más un resumen visible de los filtros de empleo.
- **Decisiones menores:** si se amplía el límite de 220 caracteres de las preguntas guardadas (exige releer fichas); si el panel de decretos-ley se regenera solo (exige tocar los cron o la extracción). Sin backfill de materias en las fichas antiguas. Comprobar el estado de la revisión de errores 4xx y canonicales prevista en la tanda E (sin confirmar).

## Tanda F (empleo)

Aprobada por Dirección el 22 de noviembre de 2026.

- **Empleo por organismo:** pasar las 48 fichas a `index, follow` y
  añadirlas al sitemap, empezando por las de ministerios y comunidades.
  Motivo: hoy hay 96 convocatorias de 90 días que solo aparecen en esas
  fichas, por el tope de 300 del listado general.
- **Convocatorias de la comunidad en las fichas de provincia:** cada ficha
  de provincia muestra también las convocatorias de su comunidad
  autónoma, con la etiqueta «de tu comunidad» y sin cálculos.


## Aparcado

- **Senado en automático.** El WAF de Akamai devuelve 403 desde la box
  y desde los runners de GitHub, también a los datos abiertos.
  `SENADO_ACTIVO = False`. La PR #8 (diagnóstico) se cerró sin fusionar.
  La PR #105 «Senado: prueba de descarga» se cerró el 12 de noviembre de
  2026 sin fusionar: 13 de 13 URLs devolvieron 403. Se repetirá la prueba
  cuando se constituya el Senado nuevo. No se esquiva el bloqueo.
- **Boletín por correo y cobro.** Aplazados. Faltan el titular de las
  páginas legales, el dominio de envío y otras decisiones. `/seguir/`
  se quedó en RSS (#32).
- **Plan B de Cloudflare Pages.** Documentado el 10 de noviembre de
  2026, no activado: no hay proyecto, ni secretos, ni cambio de DNS.
- **Transición a la XVI legislatura** (TC-015) y el seguimiento
  parlamentario que depende de ella (TC-016): la PR-1 deja la XV
  archivada; la PR-2 (la XVI en las mismas URLs) espera aprobación y una
  fuente (ver DECISIONES, 2026-12-11). Sesión constitutiva: 23-12-2026 a
  las 10:00 (Real Decreto 806/2026, art. 5).
- Del debate de UX del 7 de noviembre de 2026, aparcados de forma
  expresa: Pagefind (pesa y ya existe `/buscar/`), speculation rules,
  view transitions, gráficos SVG salvo que respondan a una pregunta
  concreta, código postal a diputados (no hay una tabla pública
  versionada) y personalización con `localStorage`.
- **#126 «Fichas de provincia: quiénes son, arriba».** Cerrada sin fusionar el 10-12-2026: la sustituyó el trabajo de la nueva cámara. La rama `fichas/quienes-son-arriba` se conserva.

- **Rediseño «Sala y diario» — Fase 3 (portada):** completada en rama `rediseno/fase-3-portada` contra `rediseno/sala-y-diario`. Incluye arrastres del informe 100 (atribución por elemento en `medidas.json`, capturas de foco completo con margen, indicio de scroll a 360 px, `outline-offset` en prosa, pie móvil en rejilla sin separadores colgantes y cabecera a 768 px sin línea extra), hemiciclo SVG provisional con modo oscuro dedicado sin `filter`, y vista previa descargada sin desplegar.

- **Rediseño fase 3, correcciones previas a la revisión:** La leyenda y la barra del hemiciclo de la portada muestran todos los grupos en el orden de orden_hemiciclo(), con el color de los escaños dibujados. Los titulares de la portada se muestran en caja de oración, recuperando la redacción original guardada o ajustando solo la presentación; el generador de titulares no cambia.

- **Decretos-ley desde el BOE (1-1-2027).** `decretos_ley.py` incorpora automáticamente los nuevos reales decretos-ley publicados en `data/*.json` y lee las convalidaciones/derogaciones desde las resoluciones y referencias posteriores del BOE (corrigiendo RDL 42–44/2026 y añadiendo 46–49/2026). `tools/generar_decretos_ley.py` usa `/diario_boe/txt.php?id=` con `robots_boe.py`.

- **Rediseño fase 3, informe 106 (2027-01-01):** títulos cortos de decretos-ley escritos a mano en `curated/decretos_ley.json`, sin recorte automático en la portada del rediseño; nota del hemiciclo corregida; leyenda alineada a 768 px; capturas completas de la misma versión en `capturas-fase-3/v4/`. Pendiente: la versión de producción de los títulos cortos irá en otra PR.

- **Rediseño fase 3, informe 109 (2027-01-01):** se incorpora main con #158 «Normas: titulares generados sin frases rotas» en rediseno/fase-3-portada; se ajustan los títulos de los RDL 47 y 48, se añade la relación documentada entre los RDL 27 y 28 y se distingue el estado «Derogado». Capturas completas, incluida la lista desplegada de decretos-ley, en capturas-fase-3/v5/. El titular principal erróneo del 1 de enero se corrige en otro proceso.
