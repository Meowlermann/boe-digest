# Hoja de ruta

Qué está hecho, qué está en curso y qué está aparcado, con el motivo.
Se actualiza en la misma PR que cambie el estado de un frente.

## Hecho

- **#145 «Normas: títulos y descripciones que dicen la materia»**, **#146 «Indexación: provincias, elecciones, investidura y empleo»** y **#147 «Normas: títulos pobres y descripciones únicas»**, fusionadas el 30-12-2026. Antes, el 29-12-2026, se fusionaron **#143 «Normas: historial de cambios y convalidaciones desde el BOE»** y **#144 «UX: contraste en /investidura/ y grupos archivados en /diputados/»**, y se completó el backfill de referencias del BOE (terminado de guardar el 30-12-2026 a las 00:11). El detalle de cada una sigue anotado más abajo.

- Edición diaria del BOE y de la actividad del Congreso, tres pases al
  día, con archivo histórico determinista.
- Publicación por artefacto de GitHub Pages y rama `datos`; `main` solo
  lleva código (#19, #20).
- Preguntas, respuestas, votaciones, tramitación, nombramientos,
  provincias, rankings y resumen semanal.
- Empleo público a partir de la sección II.B: extractor, fichas de
  provincia, lenguaje llano, plazo literal, cita del diario autonómico
  cuando consta, y listas sin tarjetas en las fichas de provincia y en la
  página general (#38, #65, #67, #92, #93, #94, #96, #106).
- SEO de base: canonicales, migas, JSON-LD, alias del feed, sitemap por
  secciones con `lastmod` real (#101), comprobación de huérfanas, prueba
  de títulos en una muestra (#70, #75), y enlazado interno con el listado
  de los 350 diputados en `/diputados/todos/` (#102).
- Salud de la edición, observabilidad de producción, vigilante de
  despliegues y correcciones públicas (#16, #25, #33, #36, #103).
- Páginas legales, analítica sin cookies y etiqueta de titulares con IA
  (#23, #68, #97, #99).
- El Senado, fuera de la automatización, con la nota de cobertura a la
  vista (#16), y limpieza del residuo: sin páginas de estado vacías y sin
  mención al Senado en el pie (#104).
- Documentos de traspaso en `docs/` y la regla de mantenerlos al día en
  cada PR (#107).
- **#137 «Empleo: sueldo oficial inline en fichas (Hacienda 2026 + RPT)»** (PR-E5, Tanda 3
  de Empleo Público, rama `empleo/sueldo-inline-fichas-rpt`, fusionada el 26-12-2026 (11:15 CET)):
  horquilla bruta anual oficial de Hacienda 2026 inline en fichas estatales con
  subgrupo verificado (30 en `datos`), complemento específico oficial de la RPT AGE
  (`01-10-2026`, `curated/rpt_cuerpos_age.json`) solo en la lista cerrada de 9
  cuerpos exclusivos (6 fichas en `datos`, Carrera Diplomática solo puestos en
  España), retribución básica oficial 2026 para IV Convenio Único con grupo
  verificable (1 ficha en `datos`: `BOE-A-2026-26428`), arreglo del enlace a
  `/empleo/sueldos-funcionarios.html` y «brutos» en los 9 hubs desde directorio
  limpio, y soporte opt-in `build.py --releer-empleo` para releer fichas antiguas
  (`leido: 4 -> 5`).


## En curso

- **Prioridad media: pendientes de títulos y encabezados de normas** (revisión del cliente misterioso de #147 «Normas: títulos pobres y descripciones únicas», 30-12-2026; todavía sin abrir):
  - BOE-A-2026-10042: el title debe decir «tabaco» y el ámbito.
  - BOE-A-2026-11392: el recorte deja solo una fecha de la huelga.
  - BOE-A-2026-9793: el title debe conservar «transporte».
  - BOE-A-2026-10117: en el encabezado visible, «900.000 euros» sale sin contexto.
- **A la espera de fuentes oficiales:** cargar los datos de la proclamación de la JEC y de la investidura. Revisar las frases temporales antes de que caduquen el 31-01-2027 (`legislatura.py`).
- **Documentación de traspaso (30-12-2026):** `docs/LEEME-PRIMERO.md` y `docs/DIARIO.md`. Cada PR añade o actualiza la entrada del día del diario.


- **PR B «Indexación: provincias, elecciones, investidura y empleo»** (rama `seo/indexacion-provincias-elecciones`, pendiente de fusión y de revisión de Cliente misterioso): bloque propio arriba de las 52 fichas de provincia con nombre escrito, escaños de la XV y del 29-N, diputados del archivo y enlaces a su página de elecciones y a `/investidura/`; aviso común breve; enlace descriptivo al hub de elecciones en `/diputados/`; enlace a sueldos en los hubs de grupo de empleo; títulos únicos en las fichas de empleo; IndexNow también en los repintados. Revisión del 30-12-2026: títulos y descripciones de archivo de la XV con los escaños del 29-N, nombres naturales y lista de diputados plegada tras el resumen por partidos. Sale del diagnóstico de visitas en Search Console del 29-12-2026.

- **Normas: títulos y descripciones que dicen la materia** (rama `normas/titulos-con-materia`, pendiente de fusión):
  `<title>` (60 caracteres como máximo) y meta description (155 como máximo) de las fichas `/normas/` con la materia literal del título oficial del BOE.
  El `<title>` empieza por la materia y termina con el tipo abreviado y el número, según la tabla de `docs/DECISIONES.md`.
  Recorte en límites de segmento, corrección de encabezados visibles cortados y excepción manual opcional en
  `curated/titulos_seo.json` (solo BOE-A-2026-24700). Desempate con el
  identificador BOE-A y línea «Materias de la norma» cuando la norma tiene guardadas las materias oficiales del análisis.
  La meta description solo recoge la materia oficial: sin «Datos clave», importes ni cifras sueltas; las descripciones repetidas llevan el identificador BOE-A si cabe. Los «Datos clave» se mantienen en la ficha.
  Próxima tanda (pendiente): regla determinista para títulos pobres, como «Concesión» (BOE-A-2026-14470) o la Ley 2/2026 sin «La Rioja», tomando el segmento con contenido y la comunidad autónoma emisora; y mantener «PsdeG-PSOE» y su cifra en la misma línea.
  Sin backfill de materias: solo las ediciones nuevas (o una descarga posterior de referencias) las guardan.
  Sale del diagnóstico de visitas en Search Console del 29-12-2026.

- **Normas: títulos pobres y descripciones únicas** (rama normas/titulos-pobres-descripciones-unicas, pendiente de revisión de Cliente misterioso):
  los títulos de /normas/ que quedaban en dos palabras o menos (sin contar « | La Tercera Cámara») toman el siguiente tramo con contenido del título oficial del BOE: «Concesión» (BOE-A-2026-14470) pasa a «Premio Nacional de Sociología y Ciencia Política 2026». De 106 fichas a 0, sobre 4839.
  Las normas autonómicas añaden la comunidad emisora, tomada del departamento oficial del BOE, cuando cabe en 60 caracteres: «Simplificación administrativa (Ley 2/2026, La Rioja)».
  Las descripciones repetidas se desempatan con «Corrección de errores:» si la disposición lo es, con la fecha de la disposición si distingue el grupo, o con el identificador BOE-A, recortando la materia en un límite de segmento si no cabe. De 175 descripciones repetidas a 0. Siguen sin «Datos clave» ni importes añadidos, con 155 caracteres como máximo y frase cerrada.
  En el resumen por partidos de las fichas de provincia de /diputados/, cada partido y su cifra van en un span «partido-cifra» sin saltos de línea, con espacio duro y guion duro: «PsdeG-PSOE» y su cifra no se separan.
  Solo palabras de campos oficiales. Tests en tests/test_titulos_pobres.py.

- **Normas: historial de cambios y convalidaciones desde el BOE** (rama `normas/historial-referencias-boe`, pendiente de fusión):
  bloque «Historial y relaciones en el BOE» en `/normas/BOE-A-….html`, con referencias anteriores, posteriores y cruce inverso.
  Las ediciones nuevas guardan sus referencias. El backfill de las normas anteriores (`tools/backfill_referencias_boe.py`)
  está preparado y no se ha ejecutado: requiere el OK de Xavi tras la fusión.

- **#142 «Elecciones: comparativa XV vs XVI y puente JEC listo»** (rama elecciones/comparativa-xv-xvi-y-jec,
  fusionada el 28-12-2026 (15:38 CET), `80ea85ad`): comparativa determinista de escaños XV vs XVI por partido en /elecciones/2026/,
  sus 52 páginas por circunscripción y las 52 fichas /diputados/provincia-*.html, solo cuando exista
  curated/resultados_29n.json; avisos de legislatura.py coherentes con la proclamación cargada.

- **#134 «Empleo: fichas propias para convocatorias estatales (AGE)»** (PR-E2,
  Tanda 1 de Empleo Público): fichas propias indexables
  `/empleo/BOE-A-YYYY-NNNNN.html` para convocatorias estatales, autonómicas y
  universitarias, enlazadas desde el hub ligero `/empleo/`, provincias,
  organismos y RSS, e incluidas en `sitemap-empleo.xml`. Aprobada por el
  cliente misterioso (informe 70, APTA).

- **#133 «Empleo: hub en lenguaje llano, ligero e indexable»** (PR-E1, Tanda 1 de
  Empleo Público, aprobada el 22 de diciembre de 2026), fusionada el 24 de
  diciembre de 2026 (`51fd6c4b`): `/empleo/`
  en lenguaje llano y por debajo de 75 KB (las 40 últimas oposiciones, primero
  las estatales, y accesos visibles a las 12 provincias con más convocatorias),
  tribunales con «Comisión evaluadora» bien clasificados y `sitemap-empleo.xml`
  propio. Tras publicar: pedir la indexación de `/empleo/` y
  `/empleo/provincia-madrid.html` en Search Console. Siguiente: PR-E2, fichas
  propias para convocatorias estatales.
- **#108 «Empleo: quitar el noindex de /empleo/»** (tanda E1), fusionada
  el 13 de noviembre de 2026. La página general `/empleo/` pasa a
  `index, follow` y entra en el sitemap; las fichas por organismo siguen en
  `noindex`. Pendiente: pedir la indexación en Search Console.
- **Enlazado interno, siguientes pasos** (tras #102): ediciones por mes y
  `/normas/` por meses, con menos prioridad que la tanda E. `/personas/`
  de la A a la Z sale de este frente porque choca con la poda prevista.
- **Tanda 9 (Fable):** clasificador de interés público y extractor de
  valor añadido, todavía en la rama `seo/interes-publico-y-valor-anadido`,
  sin conectar a `build.py` y sin tocar robots, sitemap ni metas. Pendiente
  subir y revisar esa rama, el noindex previsto, guardar sección y
  epígrafe en las fichas de `data/`, que el clasificador priorice las
  index en el tope diario de disposiciones, y una tercera muestra de unas
  60 normas (fuera de las 100 ya revisadas).
- **Tanda 4 (normas)** y **tanda 5 (jerga)**, en ese orden aprobado
  tras el enlazado interno y la página general de empleo: «Qué cambia»
  primero en las fichas de norma (solo puntos verificados, sin LLM) y,
  después, explicar la jerga junto al dato con `<details>` nativo, más un
  resumen visible de los filtros de empleo.
- La prueba de títulos, description y canonical de #75 se cerró el 22 de
  diciembre de 2026 como inconcluyente (0 clics en prueba y control del
  25-11 al 20-12). Queda levantada la congelación de esas etiquetas.
- **#131 «Sitio: descripción de portada y del feed»** (PR E), fusionada el
  22 de diciembre de 2026 (`403b49d3`): en ediciones y `/feed.xml`, la
  disposición principal entera o un resumen determinista de la edición
  (nunca un recorte parcial con punto o «…»); en portada y `WebSite`, qué
  es el sitio más las cifras de la edición. Corregida tras el informe 63.
- **#112 «SEO: datos estructurados de provincias y elecciones»** (tanda
  E4), fusionada el 16 de noviembre de 2026: `ItemList` en las fichas de provincia y `Event` en el
  hub y en las páginas por circunscripción.
- **#111 «Elecciones: fichas de provincia completas»** (tanda E3),
  fusionada el 16 de noviembre de 2026: reparto de escaños por formación y preguntas frecuentes. La
  comparación por partido con 2019, la asistencia y las rebeldías quedan
  fuera porque no salen limpias (ver DECISIONES). Retoques del informe 34
  en la misma PR: en «¿Qué diputados… se presentan de nuevo?» van aparte
  los que eran diputados por otra provincia (Madrid: 22 de los 37, y 2 de
  Málaga y Pontevedra; Sevilla: 1 de Córdoba), el Mixto en la pregunta del
  reparto, preguntas sin versales, pie que dice que se cruzan BOE y
  Congreso, grupos sin partirse a 375 y enlace al reparto desde cada
  página `/elecciones/2026/<provincia>.html`.
- **#110 «Elecciones: enlaces al hub»**, fusionada el 16 de noviembre de 2026 (también corrige el orden de render: votaciones antes que diputados, para que `/diputados/` no incruste el bloque de votaciones de la pasada anterior):
  redirección de `/elecciones/`, enlace en el panel «Parlamento», línea en
  la portada y enlace desde `/diputados/`.
- **#113 «Portada: sin subrayados»**, fusionada el 16 de noviembre de 2026 (tras #110):
  ningún enlace de la portada subrayado, en ningún estado (pistas por color,
  peso, fondo tenue con hover y contorno con el teclado),
  filetes de la línea de elecciones con contraste y flechas que no se quedan
  solas en una línea.
- **Tras el escrutinio del 29-N:** poner `CAMPANA_29N = False` en `build.py`
  y regenerar. Así se quitan la línea de la portada y el enlace del panel
  «Parlamento», donde vuelve «Los 350 diputados».
- **#109 «Elecciones: bloque 29-N y hub /elecciones/2026/»** (tanda E2),
  fusionada el 13 de noviembre de 2026. Siguientes de la tanda E, en PR aparte: reparto por partido
  y FAQ en las fichas (E3), `ItemList` y `Event` (E4), imagen OG y «¿Quién
  votó qué en tu provincia?» (E5), H1 de normas y 404 propia (E6), prueba de
  descarga de resultados del Ministerio del Interior (E7), sitemaps
  prioritario y de noticias (E8) y revisión de 4xx y canonicales (E9). El
  Senado sigue fuera.

- **#128 «Legislatura: la XV, archivada»** (PR-1, TC-015), fusionada el 11 de
  diciembre de 2026 (squash `a0866a4e`; Publicar 48846165643). Sin cambios visibles: `_site` idéntico
  byte a byte con `main`. Una sola constante de legislatura
  (`congreso_datos.LEG_NUMERO`, `LEG_ROMANO`, `LEG_NOMBRE`, `LEG_RUTA`,
  `INICIO_LEG`, `FIN_LEG`) en lugar de los literales «XV», «15» y
  «/Leg15/» de `build.py`, `elecciones.py`, `votos_rdl.py`,
  `decretos_ley.py` y `preguntas.py`. La XV queda congelada en
  `state/congreso.json`: lo que llegue de otra legislatura (votaciones fuera
  de `/Leg15/`, un censo con altas posteriores al 6-10-2026, un volcado de
  intervenciones que empieza después) va a `state/congreso_xvi.json` y no se
  publica; el detalle nominal de la XV ya no se poda a 400. El histórico ya no
  da por mirado un día que no respondió (403). `elecciones.ANCLAS_FICHA`
  con `prov-preguntas` y `prov-boe`, sin pintar: la línea de anclas iba con
  la lista de #126. La frase del aviso de legislatura
  «las nuevas Cortes se constituirán el 23 de diciembre»
  (`build.FRASE_CONSTITUCION`) se cambia en «Fichas: frase de constitución»
  (ver más abajo). La PR-2 (la XVI en las mismas URLs) no está aprobada.

- **#132 «Votaciones: títulos únicos»** (PR C, rama `votaciones/titulos-unicos`,
  fusionada el 22-12-2026 (21:57 CET)): títulos únicos y
  deterministas (sin LLM) en `/votaciones/` con tope de 65 caracteres
  (`build.titulos_votaciones`), explicitando «Enm.» / «Enm. Senado» en
  enmiendas y «Voto part.» en votos particulares, saltando palabras huecas para priorizar el tema real, sin
  siglas ambiguas («PL»/«LO»), con fecha corta `DD/MM/AA`, resultado de
  `_resultado_votacion` y desempate `v<n>`, manteniendo intactas las URL actuales.

- **#129 «Fichas: frase de constitución»**, fusionada el 19 de diciembre de 2026
  (`fbeabe36`). En el aviso
  de legislatura disuelta de las fichas de diputado, de grupo, de provincia
  y del índice `/diputados/`, el texto tras la etiqueta «Legislatura
  disuelta.» pasa a ser «Estos datos son de los diputados de la XV
  Legislatura. La sesión constitutiva de las Cortes de la XVI
  Legislatura está fijada para el 23 de diciembre de 2026.»
  (`build.FRASE_CONSTITUCION`, que ahora recoge todo ese texto). Sustituye
  la redacción anterior, «El Real Decreto 806/2026 disolvió las Cortes de la
  XV Legislatura y convocó elecciones generales para el 29 de noviembre de
  2026. Estos datos son de los diputados de la legislatura disuelta; las
  Cortes de la XVI Legislatura se constituyen el 23 de diciembre de 2026.».
  Motivo: «está fijada» vale antes y después del 23-12, a diferencia del
  presente «se constituyen». Ajuste del 18-12-2026: se quita «, ya
  disuelta», que repetía la etiqueta «Legislatura disuelta.», y la frase
  del 29-N sigue fuera. El enlace que va justo después, «Real Decreto
  806/2026 en el BOE», ya apunta a BOE-A-2026-20742 (art. 5: reunión
  constitutiva el 23 de diciembre) y se mantiene tal cual, sin añadir otro
  enlace al mismo documento. No cambian title, description, canonical,
  robots, H1 ni `ItemList` de ninguna página (prueba #75 incluida).

- **#126 «Fichas de provincia: quiénes son, arriba»** (PR A, B1), cerrada sin
  fusionar el 10 de diciembre de 2026: la nueva cámara deja sin sentido el
  cruce con las listas del 29-N. La rama `fichas/quienes-son-arriba` se
  conserva.

- **#127 «Fichas de provincia: qué se pregunta y qué publica el BOE»**,
  fusionada el 10 de diciembre de 2026 (squash `4d373233`). Era la PR B (B2
  del plan de fichas de provincia), sin apilar sobre la PR A (#126). En las 52
  `/diputados/provincia-*.html`, tras «Reparto de escaños» y antes de
  «Preguntas frecuentes», dos secciones con las cifras de `/provincias/X.html`
  (`provincias.resumen_fichas`, mismas reglas): cuántas preguntas al Gobierno
  nombran X y cuántas firman sus diputados, con su periodo, el reparto por
  grupo firmante y las 5 más recientes con su enlace al Congreso; y cuántas
  disposiciones del BOE (secciones I y III) la nombran, por tipo, con las 5
  más recientes y su BOE-A. Sin días ni estados calculados. `/provincias/` no
  cambia, salvo la entidad «&#039;» mal escapada, que se corrige en las dos.
  Títulos de preguntas cortados a 220 caracteres por `preguntas.py` (se
  muestran cortados por palabra con «…»; pendiente decidir si se amplía el
  límite al guardar, lo que exige releer fichas). Las anclas `prov-preguntas` y
  `prov-boe` están en `elecciones.ANCLAS_FICHA` desde la PR-1.

- **#124 «Sitio: página 404 propia»** (E6), fusionada el 8 de diciembre de 2026:
  `/404.html` generada por `paginas_fijas.generar_404`, con la cabecera, el
  pie y el estilo de la web, el buscador de `/buscar/` y enlaces a las
  secciones principales; `noindex`, fuera de los sitemaps y con rutas
  absolutas. GitHub Pages la sirve sola, con código 404. Tras fusionar,
  comprobar con `curl -I https://terceracamara.es/no-existe/` que da 404 y
  la página propia (la caché de Cloudflare guarda la 404 actual hasta 10
  minutos). El H1 de normas (la otra mitad de E6) sigue congelado por la
  prueba de #75.

- **E7, descarga de resultados de Interior: no hay feed público.** El
  repositorio de la noche electoral es solo para medios acreditados (plazo
  cerrado) y Infoelectoral responde con un desafío de Cloudflare a la box y
  a los runners (run 45029633641). Los xlsx de resultados definitivos de
  `descargas.interior.gob.es` sí se descargan (llegan hasta 2023).
- **#116 «Elecciones: aviso para la noche del 29-N»**, fusionada y
  publicada el 22 de noviembre de 2026 (`54d5dad9`). Aviso fijo en el
  hub y en las 52 páginas por circunscripción, con Infoelectoral y la
  aplicación oficial de Interior, sin nombrarla (hay apps no oficiales con
  nombres parecidos). Si Interior publica una página de descarga, se puede
  enlazar. Tras el escrutinio hay que quitarlo (`elecciones.AVISO_29N`),
  a la vez que se pone `CAMPANA_29N = False`.
- **Siguiente, aprobado: bloque «Resultados oficiales» por provincia.**
  Copiado tal cual de la proclamación de la Junta Electoral Central en el
  BOE (o del xlsx de Interior cuando incluya 2026), sin porcentajes ni
  proyecciones, en los pases diarios que ya existen. Si la descarga falla,
  el bloque no se muestra y se mantiene la última versión buena. Tiene que
  estar listo antes de que se publique la proclamación.
  Código preparado en la rama `elecciones/resultados-oficiales` (sin datos):
  `resultados_29n.py` pinta el bloque en `/elecciones/2026/<slug>.html` solo
  si existe `curated/resultados_29n.json`, que genera a mano
  `tools/generar_resultados_29n.py --id BOE-A-…` cuando el BOE publique la
  resolución de la JEC. La copia fija es la «última versión buena»: si una
  regeneración falla, no se escribe. Las circunscripciones que el generador
  deje fuera se curan a mano en `curated/resultados_29n_manual.json`.
  Tabla ordenada por escaños y votos, con el reparto encima y bajo el
  enlace de arriba (informe 48).
  Falta la proclamación real.
- **«Tus senadores» en cada ficha de provincia.** Código preparado en la rama
  `provincias/tus-senadores` (sin datos): `senadores.py` pinta el bloque en
  `/diputados/provincia-*.html` solo si existe `curated/senadores_29n.json`,
  que genera a mano `tools/generar_senadores.py --id BOE-A-…` con la
  relación de senadores electos de la misma resolución de la JEC. Nunca desde
  senado.es. Las dudosas se curan a mano en `curated/senadores_29n_manual.json`;
  la que siga sin estar clara no se publica. Falta la proclamación real.
- **#123 «Fichas: ruta sin subrayar y resúmenes a 360 px»**, fusionada el 8 de diciembre de 2026 (`74b9a278`): la ruta de
  navegación («Portada › Parlamentarios › …») sin subrayado en ningún estado,
  con peso y color; el aviso «Legislatura disuelta» de las fichas de
  `/diputados/`, sin recuadro; el resumen «Escaños: …» de «Resultados
  oficiales» legible a 360 px; y la regla de siglas literales del BOE en
  `REGLAS-EDITORIALES.md`.
- **#115 «Elecciones: imagen para redes por provincia»** (tanda E5, parte
  OG), fusionada y publicada el 22 de noviembre de 2026 (`4eb4d5d6`): un PNG por circunscripción en `og:image` y
  `twitter:image` de `/elecciones/2026/<slug>.html` y de
  `/diputados/provincia-*.html`. Si cambia `curated/elecciones_2026.json`,
  hay que volver a ejecutar `python tools/generar_og.py --elecciones` y
  commitear los PNG; el test avisa. «¿Quién votó qué en tu provincia?»
  (el resto de E5) queda para después de E8, si da tiempo.
- **#117 «SEO: sitemap prioritario y de noticias»** (tanda E8), fusionada
  y publicada el 22 de noviembre de 2026 (`618bee6e`): `sitemap-prioritario.xml` y `sitemap-noticias.xml` (Google
  News, 48 horas) en el índice `/sitemap.xml`. Tras fusionar: enviar de nuevo
  el índice en Search Console y mirar que lea los dos ficheros nuevos.
- **#118 «Diputados: ¿quién votó qué en tu provincia?»** (E5), fusionada
  y publicada el 22 de noviembre de 2026 (`5c499acb`). En las 52 fichas `/diputados/provincia-*`, el voto de cada
  diputado en las 10 últimas convalidaciones o derogaciones de reales
  decretos-leyes, con enlace al JSON oficial, al PDF y al expediente. La copia
  fija `curated/votos_rdl.json` solo cambia al regenerarla con
  `tools/generar_votos_rdl.py` (ver OPERACION).
- **#119 «Parlamento: fuera el Senado, panel de decretos-ley»**, fusionada
  el 26-11-2026 (15:55 CET). Sin Senado en el lema, la ficha de cámara y la nota de
  cobertura; desde el BOE del RD 806/2026, un párrafo sobre la disolución
  y la Diputación Permanente en vez de la ficha de la XV Legislatura; y en
  la portada, la lista de decretos-leyes de 2026 desde el 14/2026 con su
  estado en llano (de la ficha del Congreso o, si aún no la hay, de la
  resolución del BOE) y el texto oficial debajo. La copia fija
  `curated/decretos_ley.json` solo cambia al regenerarla con
  `tools/generar_decretos_ley.py` (ver OPERACION). Pendiente de decidir:
  si se regenera sola, lo que exigiría tocar los crons o la extracción.

- **«Cortes: investidura y Gobierno en funciones»** (rama `cortes/investidura-y-funciones`, pendiente de revisión y fusión): nueva página `/investidura/` con el artículo 99 de la Constitución, la cronología de la XVI Legislatura, los límites del Gobierno en funciones (artículo 21 de la Ley 50/1997) y los reales decretos y reales decretos-leyes guardados desde el 29-11-2026. Debe estar lista antes del 11–12 de enero de 2027.

- **«UX: contraste en /investidura/ y grupos archivados en /diputados/»** (rama `ux/contraste-investidura-y-grupos-archivo`, pendiente de revisión y fusión): ruta con contraste WCAG AA en claro y oscuro en todo el sitio; en `/diputados/`, recuento de grupos rotulado como archivo de la XV Legislatura y único enlace a `/investidura/` junto al aviso de transición, bajo la entradilla (informe 81).

## Tanda F (empleo)

Aprobada por Dirección el 22 de noviembre de 2026.

- **Empleo por organismo:** pasar las 48 fichas a `index, follow` y
  añadirlas al sitemap, empezando por las de ministerios y comunidades.
  Motivo: hoy hay 96 convocatorias de 90 días que solo aparecen en esas
  fichas, por el tope de 300 del listado general.
- **Convocatorias de la comunidad en las fichas de provincia:** cada ficha
  de provincia muestra también las convocatorias de su comunidad
  autónoma, con la etiqueta «de tu comunidad» y sin cálculos.


## Tanda 1 de Empleo Público (diciembre de 2026)

Aprobada el 22 de diciembre de 2026 (reglas innegociables: lenguaje llano,
nunca calcular fechas ni plazos, 100 % determinista sin nuevo LLM, coste cero):

- **PR-E2 «Empleo: fichas propias para convocatorias estatales (AGE)»:**
  `campos_estado()` determinista en `empleo_campos.py` (validado en 27
  convocatorias reales con 100 % acierto y 0 erróneos), fichas propias
  indexables `/empleo/BOE-A-YYYY-NNNNN.html`, enlazado interno desde hub,
  provincias, organismos y RSS, y `sitemap-empleo.xml` dedicado en `sitemap.xml`.

## Tanda 2 de Empleo Público (diciembre de 2026)

Aprobada el 24 de diciembre de 2026 («vamos con la tanda 2»):

- **PR-E3 «Empleo: guía oficial de sueldos de funcionarios (A1–C2)»:** página evergreen
  `/empleo/sueldos-funcionarios.html` con las tablas oficiales de 2026 de la D.G. de
  Costes de Personal (Hacienda) por grupo, módulo reutilizable `empleo_sueldos.py`,
  enlaces desde `/empleo/` y desde las fichas con grupo verificado, y alta en
  `sitemap-empleo.xml`. Pendiente: revisar en enero de 2027 las tablas de 2027
  (Real Decreto-ley 37/2026) y el posible 0,5 % adicional de 2026.
- **PR-E4 «Empleo: páginas por grupo (A1–C2) y grandes ámbitos estatales»:** hubs `/empleo/grupo-a1.html`, `grupo-a2.html`, `grupo-c1.html`, `grupo-c2.html` y ámbitos `ambito-justicia.html`, `ambito-hacienda.html`, `ambito-sanidad.html`, `ambito-seguridad-defensa.html` y `ambito-universidades.html`, con resumen salarial de `empleo_sueldos.py`, convocatorias recientes enlazadas a sus fichas y accesos desde `/empleo/`. Usa el módulo `empleo_sueldos.py` de PR-E3 (#135, ya fusionada).

## Tanda 3 de Empleo Público (diciembre de 2026)

Aprobada el 24 de diciembre de 2026 («si, vamos con la tanda 3»):

- **#137 «Empleo: sueldo oficial inline en fichas (Hacienda 2026 + RPT)»** (PR-E5, fusionada el 26-12-2026 (11:15 CET)): sueldo oficial en las fichas estatales.
- **PR-E6 «Empleo: organismos sin tarjetas y enlaces desde /normas/»** (rama `empleo/organismos-lista-y-enlaces-normas`, #138, fusionada el 26-12-2026 (11:39 CET)):
  las 48 fichas `/empleo/<organismo>.html` en lista ligera (`fila_lista()`), sin tarjetas, y un bloque discreto al final del texto
  de las fichas `/normas/` de materia laboral o que citan el EBEP hacia `/empleo/` y `/empleo/sueldos-funcionarios.html`
  (365 normas en `datos`, entre ellas `BOE-A-2026-24700`). Ajuste M1 del informe 76: «Datos al…» de las fichas por organismo con la fecha del catálogo de empleo. #137 (PR-E5) se fusionó primero (`8e5789bb`, 26-12-2026, 11:15 CET).

## Tanda urgente (diciembre de 2026)

Aprobada el 28 de diciembre de 2026 («Sí, dale el OK a la tanda urgente…»):

- **PR-U1 «Legislatura: estado único XVI constituida y fin de textos 29-N»** (rama `legislatura/estado-unico-xvi-constituida`, #139, fusionada el 28-12-2026 (02:41 CET)): estado único en `legislatura.py` (`constituidas`), textos en pasado de la constitución del 23-12-2026, las 350 fichas como archivo de la XV, bloque de transición en la portada en lugar del escaparate del 30 de septiembre, campaña del 29-N apagada, «Resultados oficiales: pendientes de la JEC en el BOE», Pleno del Congreso en el panel de decretos-ley, tarjeta de Cortes que distingue «sin publicaciones oficiales hoy» de «fallo al leer la fuente» y chequeo determinista de `valido_hasta` en `tools/verificar.py`. Arreglos del informe 77: `/elecciones/2026/` menciona la XVI constituida y el archivo de la XV, y los textos de campaña del hub, de las circunscripciones y de las 52 fichas de provincia van en pasado; enlace del decreto sin repetir «en el BOE» y «Cobertura del Congreso». Cuando se publique la proclamación de electos, hay que actualizar esas frases antes del 31-01-2027 o el verificador dará un grave; con la proclamación cargada, esas frases de espera dejan de publicarse (ver «Elecciones: comparativa XV vs XVI y puente JEC listo»).
- **PR-U2 «Sitio: pie limpio y README al día»** (rama `sitio/pie-limpio-y-readme`, #140, fusionada el 28-12-2026 (02:54 CET)): atribución del pie común en dos líneas, con una sola mención de la Agencia Estatal Boletín Oficial del Estado, y el detalle de fuentes y licencia en `/aviso-legal.html`; `README.md` al día (Search Console `sc-domain:terceracamara.es`, Pages por artefacto, horarios reales de los workflows e IndexNow). Inventario de ramas remotas solo como lista: no se borra ninguna rama sin el sí explícito de Xavi.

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
