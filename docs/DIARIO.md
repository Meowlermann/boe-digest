# Diario del proyecto

Qué se ha hecho cada día de trabajo, con lo más reciente arriba. Horas de Europe/Madrid. Cada PR añade o actualiza la entrada del día (5–10 líneas: qué se hizo, PRs, decisiones y su motivo, incidentes y pendientes).

Las entradas anteriores al 30-12-2026 se reconstruyeron ese día a partir de [DECISIONES.md](DECISIONES.md), el historial de PRs y los commits. Cada PR figura en el día en que se fusionó o se cerró. Los días sin entrada no tienen trabajo registrado en esas fuentes (las ediciones automáticas no cuentan). Antes del 22-11-2026 el resumen es semanal.

## 2027-01-01

- **Fase 3 portada v5 (informe 109, 2027-01-01):** en rediseno/fase-3-portada se incorpora main (f2bf08a6, #158 «Normas: titulares generados sin frases rotas») con merge, se corrigen los títulos cortos de los RDL 47 y 48, se añade al RDL 28 la línea documentada sobre la derogación del RDL 27 y se distingue visualmente el estado «Derogado». Se regeneran todas las capturas en v5, con la lista de decretos-ley desplegada.

- **Fase 3 portada v4 (informe 106, 2027-01-01):** en rediseno/fase-3-portada se sustituye el recorte automático de títulos de decretos-ley por títulos cortos escritos a mano, se corrige la nota del hemiciclo, se alinea la leyenda a 768 px y se comprueba que a 360 px el inicio de la entradilla queda por encima de la barra fija. Se regeneran todas las capturas de la fase en v4 desde el mismo HEAD.

- **Integración del rediseño (incorporación de #159):** se incorpora `main` (`c7309b79`, #159 «Decretos-ley: convalidaciones y nuevos RDL desde el BOE») en `rediseno/sala-y-diario` con `git merge` (`05203b82`). Los conflictos eran solo de documentación y se conservan ambos lados. Se regenera la línea base con los datos de `18d86eedcb0482e6f6889453ae2caa39111ea4d1`: 9476 rutas, 9421 URL en 22 sitemaps y 567769 enlaces internos (567765 antes). La única diferencia es la portada, que pasa de 115 a 119 enlaces internos por los cuatro nuevos decretos-ley (46 a 49/2026).

- **Normas: titulares generados sin frases rotas:** al pintar se detectan los titulares de norma que son fragmentos y se sustituyen, solo en memoria, por el título oficial del BOE o un recorte suyo que conserva el tipo y la materia. No se reescribe datos ni el generador. En origin/datos (5feae584) hay 212 titulares afectados de 4.871. Los pendientes medios 10042, 11392, 9793 y 10117 no se cierran: no son fragmentos.
- **Ajuste de #158 «Normas: titulares generados sin frases rotas»:** el recorte a 180 caracteres del título oficial cae en un límite natural y, si queda incompleto, termina en «…». BOE-A-2026-27598 queda «ORDEN PJC/1413/2026, DE 29 DE DICIEMBRE, POR LA QUE SE DETERMINA LA APLICACIÓN DEL REAL DECRETO 1617/2007, DE 7 DE DICIEMBRE…». Las mayúsculas no cambian. En las fichas de norma, la miga puede partir la referencia BOE-A, y a 360 y 375 px el desbordamiento queda en 0.
- **Lista cerrada del informe 103 sobre #158 «Normas: titulares generados sin frases rotas»:** el recorte del respaldo ya no quita el asunto. BOE-A-2026-2621 conserva «modelo 587» y los gases fluorados. Si el título queda a 20 caracteres o menos por encima de 180, no se corta, como en BOE-A-2026-1034. La referencia BOE-A de la miga permanece en una sola línea y la ruta salta entre elementos. Las mayúsculas no cambian.
- **Informe 105 sobre #158 «Normas: titulares generados sin frases rotas»:** la cadena de modificaciones se conserva en orden y solo se quitan las fechas, para que una modificación no parezca una aprobación. BOE-A-2026-2621 queda «ORDEN HAC/56/2026, POR LA QUE SE MODIFICA LA ORDEN HFP/826/2022, POR LA QUE SE APRUEBA EL MODELO 587…». El recorte pasa a unos 120 caracteres, y hasta unos 140 no se corta. En móvil, el H1 de la ficha no pasa de 5 líneas; la entradilla muestra el título completo. BOE-A-2026-1034 sigue entero. Invariante de modificación sobre las 195 sustituciones del pintado: 0 violaciones. La vigencia de BOE-A-2026-2144 queda para otro PR.
- **Tope real de #158 «Normas: titulares generados sin frases rotas»:** si el detector no encuentra el asunto en los primeros 120 caracteres, el respaldo se corta en el último límite natural dentro de 120 y termina en «…», conservando el tipo de norma, su número y la primera cláusula. Se amplía con una lista cerrada de verbos jurídicos, entre ellos «suspende», «deja sin efecto» y «deroga». BOE-A-2026-4159 pasa de 645 a 96 caracteres. En las 195 sustituciones, la invariante de modificación sigue con 0 violaciones. Quedan por encima de 141 caracteres BOE-A-2026-1034, por la excepción de la cola corta, y 26658, 7124 y 4276, porque la palabra de modificación aparece después del carácter 140; se conserva esa palabra para no cambiar el sentido.
- **Reducción por pasos en #158 «Normas: titulares generados sin frases rotas»:** el respaldo quita primero las fechas tras números de norma, después la fecha inicial de resoluciones, acuerdos e instrucciones y, solo si aún no cabe, el órgano emisor. Prioridad: conservar el sentido, conservar el asunto y, por último, la longitud. BOE-A-2026-4159 vuelve a incluir «suspende la inscripción». En las 195 sustituciones hay 0 violaciones de modificación y 6 excepciones documentadas de longitud.
- **Cambio de estrategia en #158 «Normas: titulares generados sin frases rotas»:** el informe 107 declaró NO APTA la PR porque, aunque el sentido ya era correcto, 16 de 30 fichas se cortaban antes de explicar la materia. Se elimina toda la lógica de recorte y el límite de cinco líneas en móvil. Los fragmentos se sustituyen por el título oficial completo del BOE, con mayúscula y minúscula; el tamaño depende de su longitud (hasta 140 caracteres, hasta 300 y más de 300) y la entradilla indica el organismo y la fecha de publicación. Se conservan el detector, la miga de pan y las 17 reescrituras buenas. Pendiente para el rediseño: crear un titular corto e informativo.
- **«Decretos-ley: convalidaciones y nuevos RDL desde el BOE»** (rama `fix/decretos-ley-boe`, PR a `main`): se corrige en origen el fallo de datos detectado en producción y en el rediseño, donde los RDL 42/2026, 43/2026 y 44/2026 figuraban como «Aún sin votación publicada» pese a haberse publicado sus convalidaciones el 24-12-2026 (`BOE-A-2026-27039`, `27040` y `27041`), y faltaban los RDL 46/2026 (convalidado por `BOE-A-2026-27038`), 47/2026, 48/2026 y 49/2026. `decretos_ley.completar_con_ediciones()` incorpora automáticamente nuevos RDL desde `data/*.json` y cruza resoluciones del BOE por texto, título oficial y `referencias.posteriores` sin red ni LLM. `tools/generar_decretos_ley.py` pasa de `xml.php` a `/diario_boe/txt.php?id=` respetando `robots_boe.py`, se actualiza `curated/decretos_ley.json` hasta el 49/2026 y se añaden pruebas con los casos reales 43/2026, 44/2026 y 46/2026 (`tests/test_decretos_ley_boe.py`).

- **Rediseño fase 2 (PR «Rediseño fase 2: cabecera, pie, navegación y barra móvil», contra `rediseno/sala-y-diario`):** módulo determinista `navegacion_sd.py` con cabecera fiel al prototipo (símbolo SVG de tres láminas en `assets/marca-sd.svg`, iconos de sección, Buscar con `/` y lupa móvil, e «i» de información), navegación móvil en una sola fila desplazable sin desborde, sección activa con `aria-current="page"` en el HTML inicial (visible sin JS), barra inferior móvil rediseñada, pie completo y titulares de sección en Fraunces. Se documentan en `docs/rediseno/paleta.md` las combinaciones que no alcanzan 4,5:1 y se prohíben con una prueba determinista.

- **Integración del rediseño (#155 fusionada e incorporación de `main`):** se fusiona #155 «Rediseño fase 1: tokens, tipografía y base» en `rediseno/sala-y-diario` (`dc0a761e`, 03:57 CET), se incorpora `main` (`cf124d04`, #151 «Empleo: páginas por oposición») con `git merge` (`697f8a92`) y se regenera la línea base con los datos de `5feae584513edd482e64692322fa8a0a943fea64`: 9476 rutas (+3 de empleo por oposición), 9421 URL en 22 sitemaps y 567765 enlaces internos.

- **Decisiones visuales cerradas para el rediseño «Sala y diario» (03:32):** el responsable aprueba las seis decisiones pendientes: modo oscuro propio en antracita cálida manteniendo el naranja y tratamiento oscuro específico del hemiciclo (sin filtro CSS); integración orgánica de los bloques actuales de portada (sin apilarlos al final); conservación de la barra inferior móvil rediseñada; sistema de diseño común para todo el sitio por fases; categorías existentes en los datos para los filtros; y texto activo pequeño en `#AD3510`, sin subrayado en titulares ni navegación (con respuesta visual clara) y enlaces inconfundibles dentro de texto corrido con foco de teclado siempre visible.
- **Rediseño fase 1 (PR «Rediseño fase 1: tokens, tipografía y base», contra `rediseno/sala-y-diario`):** se añaden las fuentes WOFF2 autoalojadas (Manrope 400/700, Fraunces 400, DM Mono 400; 114 KB en total) con sus licencias SIL OFL 1.1 en `assets/fuentes/`, su nota de procedencia en `docs/rediseno/recursos.md` y la hoja `assets/sala-y-diario.css` acotada a `.sd` (tokens claro/oscuro, contraste >= 4,5:1, botones, formularios, tablas <= 4 columnas, objetivos táctiles de 44 px y movimiento reducido). Las páginas todavía no migradas no cambian.
- **Reglas editoriales y hoja de ruta:** se matiza en `docs/REGLAS-EDITORIALES.md` el criterio de enlaces en texto corrido frente a titulares y navegación, y se añaden en `docs/HOJA-DE-RUTA.md` los pendientes de gravedad baja de los informes 95 y 98.

- **Fase 3 portada v2 (informe 101, 2027-01-01):** resuelta la lista cerrada de 7 puntos y 4 notas bajas en rediseno/fase-3-portada: primera pantalla móvil con sala compacta y titular completo visible a 360×800 y 375×812; columnas equilibradas a 1280 px (179 px de diferencia); móvil intercalado y reducido a 8.269 px a 360 px; contraste de la nota ilustrativa > 4,5:1 en claro; banda XVI sin duplicado; rango de fechas de decretos-ley en llano y 3 visibles con título corto determinista; flechas pegadas con .sd-no-partir; sin punto suelto en votaciones; degradado en navegación móvil y franja en una línea a 768 px.

- **Fase 3 portada v3 (informe 102, 2027-01-01):** corregidos en rediseno/fase-3-portada los espacios perdidos en los enlaces de votaciones, la leyenda separada del hemiciclo en móvil y tableta, los títulos cortos de decretos-ley cortados con puntos suspensivos y las flechas desalineadas de «Lo que te cambia», además de los detalles bajos de separadores y navegación móvil.
- **Fase 3 portada v3: ajuste de títulos cortos de decretos-ley (2027-01-01):** en rediseno/fase-3-portada, el título corto quita «de», «del» o «sobre» solo al inicio del asunto. Si el asunto supera unos 120 caracteres, se corta en la primera coma cuando lo anterior es una frase completa; el título oficial entero sigue en «Título oficial y fuente». Revisados los 32 reales decretos-ley de 2026 que muestra la portada.
- **Fase 3 portada v3: verbos en singular en los títulos cortos (2027-01-01):** en rediseno/fase-3-portada, el verbo inicial de los títulos cortos de decretos-ley pasa a singular activo con una tabla cerrada, como si el RDL fuera el sujeto («RDL 42/2026: modifica…»). El RDL 32/2026 conserva solo el primer asunto, antes de «y por el que se». Una prueba comprueba en la portada los 32 títulos y que ninguno empiece por un conector o una preposición sobrante.

## 2026-12-31

- **Sueldo más claro en #151 «Empleo: páginas por oposición» (informe 97):** las tres páginas destacan el sueldo base y el complemento de destino con importes copiados de la tabla oficial de Hacienda de 2027. Agentes de la Hacienda Pública muestra el intervalo oficial de los niveles 16 y 22, de 19.324,84 € a 22.250,84 €, y explica sus tareas según la convocatoria. El resumen avisa junto a la cifra de los pagos que faltan, las cifras caben en móvil y Policía Nacional y Guardia Civil tienen descripciones distintas según la Ley Orgánica 2/1986.

- **Rediseño de #151 «Empleo: páginas por oposición» (informe 96):** cada página abre con un resumen «En 10 segundos» con el trabajo, las plazas convocadas, la edad, los estudios, la convocatoria con su fecha de publicación y el enlace al BOE, y el sueldo. Las plazas van justo después, separando las convocadas de las autorizadas en la oferta. Los requisitos están en lenguaje llano y cada sección cita su fuente una vez. Policía Nacional y Guardia Civil muestran el sueldo base de C1 y el complemento de destino del nivel 17 con las tablas de Hacienda de 2027, y el total de Hacienda de sueldo base y complemento de destino, con lo que queda fuera y lo que se cobra en la academia. Agentes de la Hacienda Pública usa el mismo año y enlaza la tabla de Hacienda; la reserva por discapacidad se cita en la base 2.3. Los H1 quedan con el mismo estilo, hay saltos a cada sección y las áreas táctiles medidas llegan a 44 px.

- **Ajuste de #151 «Empleo: páginas por oposición»:** los títulos y los H1 dejan de llevar año y responden a la búsqueda («Oposiciones a Policía Nacional: requisitos, plazas y última convocatoria»); al principio de cada página, una línea indica si ya hay en los datos una convocatoria del año de la fecha de generación o enlaza la última; la meta description menciona el sueldo solo en Agentes de la Hacienda Pública. Se guardan los títulos oficiales y las fechas de publicación de las convocatorias anteriores, y Policía Nacional reconoce también «Cuerpo Nacional de Policía».

- **Empleo: páginas por oposición:** tres páginas, `/empleo/policia-nacional/`, `/empleo/guardia-civil/` y `/empleo/agentes-hacienda-publica/`, con qué es el cuerpo, requisitos y plazas de la última convocatoria del BOE, y las publicaciones recogidas en los datos de empleo más las disposiciones curadas anteriores a ese archivo (`curated/empleo_cuerpos.json`). El sueldo solo se muestra para Agentes de la Hacienda Pública, con las cifras oficiales del subgrupo C1 de la guía de sueldos; en Policía Nacional y Guardia Civil se omite porque no hay subgrupo verificado. No se calculan fechas ni plazos. Las páginas entran en `sitemap-prioritario.xml` y en IndexNow, y se enlazan desde `/empleo/` y desde las fichas de convocatoria de Guardia Civil y de Agentes de la Hacienda Pública que el sitio genera.

- **«CI: rama de rediseño y pensiones en .gitignore»** (rama `ci/rama-rediseno`, PR a `main`): `ci.yml` se ejecuta también en las PR hacia `rediseno/sala-y-diario` y en los push a esa rama; en `main` sigue comprobando solo las PR. `.gitignore` ignora la carpeta generada `/pensiones/`, que faltaba. Pendiente de aprobación de Dirección.

- **Decisión (#153 «Rediseño fase 0: inventario de partida»):** tras incorporar `main` (`b0508ad1`, #152 «Publicar: desplegar solo desde main y vista previa sin coste»), se regenera la línea base con un render completo de `c06c62f8` y la rama `datos` en `5feae584513edd482e64692322fa8a0a943fea64`. El resultado es idéntico al anterior: 9473 rutas, 9418 URL en 22 sitemaps y 567608 enlaces internos. El commit de datos queda en el resumen JSON y en el README.
- **Decisiones de Dirección para el rediseño (#153 «Rediseño fase 0: inventario de partida»):** comparar con el mismo commit de datos y regenerar la base solo al incorporar `main`, con una entrada en el diario cada vez; usar las categorías existentes (pendiente de confirmación del responsable); mostrar territorio solo si `provincias.py` lo determina sin ambigüedad; butacas deterministas con `orden_hemiciclo()` y aviso de colocación ilustrativa; prototipo fuera del repositorio. La fase 1 espera las decisiones visuales del responsable.

- **Rediseño integral «Sala y diario», fase 0 (PR «Rediseño fase 0: inventario de partida»):** a partir de un prototipo de portada aprobado por el responsable, se crea la rama de integración de larga vida `rediseno/sala-y-diario` desde `main` (`6301523a`). Las PR de cada fase van contra esa rama, nunca contra `main`.
- **Regla especial del rediseño:** nada del rediseño se fusiona en `main` ni se publica sin revisión del responsable. No se aplica aquí la regla de fusionar con el APTA del cliente misterioso.
- **Inventario de partida:** `docs/rediseno/` guarda todas las rutas HTML publicadas (9473) con familia, title, canonical, meta description, tipos JSON-LD, `noindex`, sitemaps y enlaces internos; 22 sitemaps con 9418 URL y 567608 enlaces internos. Sale de un render completo sin red con los datos de `5feae584`.
- **Comparación determinista:** `tools/comparar_inventario.py` compara cualquier versión montada con la base y falla si se pierde una ruta o cambian un title o un canonical, si una ruta sale de los sitemaps o pasa a `noindex`, salvo que esté justificado con motivo en `docs/rediseno/cambios-justificados.json`. Tiene 20 pruebas sin red.
- **Reglas fijas del rediseño:** todo el contenido en el HTML inicial con enlaces `<a>` reales a las fichas (ningún titular como botón); el prototipo se ve vacío sin JavaScript y la web no puede verse así; ningún dato del prototipo se copia sin comprobarlo; fuentes Manrope, Fraunces y DM Mono (OFL) servidas desde nuestro dominio; imagen del hemiciclo en WebP o AVIF optimizado con versiones según el ancho.
- **Publicación:** el blindaje de `publicar.yml` (desplegar solo desde `main` y vista previa sin desplegar) va en otra PR.

- **«Publicar: desplegar solo desde main y vista previa sin coste»** (rama `publicar/solo-main`): se bloquea el despliegue fuera de `main` aunque `desplegar=true`, con aviso en el registro y en el resumen. La vista previa (`modo=render`, `desplegar=false`) sube `vista-previa` durante 7 días y lee los datos actuales de `datos`, porque `datos-pruebas` es de octubre. Los render de otras ramas dejan de compartir cola con los de `main`. Pendiente de aprobación de Dirección.

- **Rediseño de #150 «Portada: puerta de entrada a lo que la gente busca» (informe 92):** entrada sobre fondo diferenciado (`.portada-hero`) con titular grande (46 px escritorio, 30 px móvil) y una línea secundaria; en escritorio, dos columnas (presentación, buscador y cifras a la izquierda; «Ahora en el BOE» con titular principal y resumen ya existente a la derecha) y accesos directos en toda su área con flecha; en móvil, cabecera compacta con fecha y lema en una línea, aviso de legislatura en 2 líneas y primer titular de «Ahora en el BOE» visible entero por encima de la barra fija a 360×800.
- **Cifras y buscador (#150):** `cifras_clave.py` y su bloque CSS se sincronizan byte a byte con #149 (`810a1ae8`); los tamaños mayores de portada (60 px escritorio, 38 px móvil), las acciones internas («Ver normas →», «Ver convocatorias →», «Ver diputados →») y la línea de fuentes oficiales se resuelven en `.portada` y `portada.py`. Se mantienen las dos reglas de rigor: etiquetas exactas según origen (sin acumulados bajo «hoy») y un solo buscador visible en cada ancho (en la portada se deja el de la entrada y se oculta `.nav-buscar` desde 721 px).
- **Accesibilidad y limpieza (#150):** placeholder corto «Buscar normas u oposiciones…» que cabe entero a 360 px con borde ≥3:1; contrastes ≥4,5:1 incluidos el placeholder del buscador del menú en oscuro y «ESCAÑOS» del hemiciclo en claro; «Lo que te cambia» se oculta mientras no haya guías temáticas (nunca «en preparación») y «Lo más consultado» baja debajo de «El BOE de hoy».

- **Ajuste de «Normas relacionadas» en `/pensiones/` (informe 93, en #150):** se retira la propia norma fuente (`BOE-A-2026-26373`) de la lista de relacionadas, se añade la convalidación (`BOE-A-2026-27038`) en primer lugar y se pasa el RD de deportistas profesionales (RD 739/2026, `BOE-A-2026-19849`) al desplegable `<details>` mediante `plegar_refs`. Tras fusionar #149 en `main`, la portada muestra automáticamente «Lo que te cambia · Pensiones 2027» → `/pensiones/`.
- **Correcciones de #150 «Portada: puerta de entrada a lo que la gente busca» (informe 94):** «Ahora en el BOE» muestra las tres primeras noticias y «El BOE de hoy» lista las dos siguientes, sin repetir ninguna; el acceso temático se llama «Pensiones 2027» en todos los anchos, también en móvil; en el hemiciclo, «ESCAÑOS» queda separado de «350»; a 768 px las cifras suben junto al buscador. Los detalles de baja gravedad pendientes pasan a la futura PR «Diseño: sistema común».

## 2026-12-30

- **Respuesta a la caída de visitas:** se fusionaron #145 «Normas: títulos y descripciones que dicen la materia» (`28e53898`, 00:53), #146 «Indexación: provincias, elecciones, investidura y empleo» (`fab4bda5`, 01:05) y #147 «Normas: títulos pobres y descripciones únicas» (`49095f15`, 01:48).
- **Decisión (#145 «Normas: títulos y descripciones que dicen la materia»):** se quitaron los importes de las meta descriptions, que ahora solo recogen la materia oficial, porque el importe de BOE-A-2026-26373 podía confundirse con la subida de las pensiones. Los «Datos clave» siguen en la página.
- **Decisión (#146 «Indexación: provincias, elecciones, investidura y empleo»):** IndexNow avisa también en modo render; envió 546 URLs y recibió una respuesta 200.
- **Medición (#147 «Normas: títulos pobres y descripciones únicas»):** los títulos de dos palabras o menos pasaron de 106 a 0 y las descripciones repetidas, de 175 a 0.
- **Backfill:** a las 00:11 se guardó en `datos` la segunda pasada del backfill de referencias del BOE (4329 normas), empezado el 29-12.
- **Buscadores:** el dueño pidió la indexación de 6 URLs en Search Console. Según el dueño, Cloudflare marca unas 700 personas reales al mes; el sitio se dio de alta en Bing Webmaster Tools importándolo desde Search Console y lee `sitemap.xml` sin errores.
- **Incidente (según el dueño):** hacia las 16:38–16:40 se probó en Cloudflare el SSL **Full (strict)**; la web dio el error 526 «Invalid SSL certificate» durante 1–2 minutos y se volvió a **Full**, que es el modo que se mantiene.
- **Decisión:** se inicia este diario y [LEEME-PRIMERO.md](LEEME-PRIMERO.md) con la PR «Docs: LEEME-PRIMERO y diario del proyecto», para que otra IA o una persona nueva se sitúe rápido. Cada PR actualiza el diario.
- **Nuevo objetivo (#148 «Docs: LEEME-PRIMERO y diario del proyecto»):** desde hoy la prioridad es generar tráfico significativo, con una estrategia de captación de ocho pasos que empieza por #149 «Pensiones 2027: cuánto suben, según el BOE». Se resumió lo ya fusionado en la hoja de ruta, se anotó la futura PR «Diseño: sistema común» y se retiró el apodo del dueño de los documentos.
- **Portada (PR «Portada: puerta de entrada a lo que la gente busca»):** nueva primera pantalla con frase de entrada, buscador, accesos directos sin tarjetas, tres cifras clave (`cifras_clave.py`), lista estática «Ahora en el BOE» (sin cinta animada), bloque curado «Lo más consultado» con caducidad, banda fina de legislatura, «El BOE de hoy» más compacto (109 KB → 102 KB) y contrastes ≥4,5:1 en claro y oscuro (A1, A3 y M5 del informe 89). Se retiró también el apodo del dueño de dos comentarios de código. Medición de reparto documentada vía referente en Cloudflare Web Analytics sin parámetros en las URLs.
- **Correcciones de #150 «Portada: puerta de entrada a lo que la gente busca»:** se fijó la regla de que cada cifra lleve una etiqueta acorde con su origen; sin convocatorias del día se muestran los nombramientos y ceses de esa edición, y la primera cifra pasa a llamarse «Disposiciones desarrolladas hoy». Desde 721 px solo se ve el buscador del menú.
- **Pendiente:** los cuatro títulos de prioridad media anotados en [HOJA-DE-RUTA.md](HOJA-DE-RUTA.md) (10042, 11392, 9793 y 10117), la proclamación de la JEC y la investidura.
- **#149 «Pensiones 2027: cuánto suben, según el BOE»** (rama `temas/pensiones`): abierta la primera guía temática evergreen en `/pensiones/`, sobre la plantilla reutilizable `temas.py` + `curated/temas/pensiones.json`, con cifras literales del RDL 46/2026 (`BOE-A-2026-26373`, convalidado el 22-12-2026 por `BOE-A-2026-27038`). Se omiten el IMV, el día de cobro y los prorrateos mensuales porque la norma no los fija.
- **Revisión de #149 (informe 90, NO APTA solo por presentación; todas las cifras verificadas):** en el Anexo II, viudedad, pensión familiar y orfandad por violencia contra la mujer pasan a una celda con `colspan="3"`, como en el BOE, y «13.906,20/N» no se parte. La cabecera muestra la fecha del pase y «Actualización», el último dato recogido (24-12-2026, publicación de la convalidación). Bajo el h1 van tres cifras clave con el componente reutilizable `cifras_clave.py`, y la ficha de la norma queda en una línea bajo la tabla resumen.
- **Decisión (#149):** la fecha de cabecera usa `--ink` en todo el sitio (unas 9.400 páginas con `.edition-date`), porque el trazo fino de 12 px daba 3,63:1 en los píxeles suavizados en claro. No se explica «sin cónyuge» frente a «cónyuge no a cargo»: ni el RDL 46/2026 ni el texto consolidado de la Ley General de la Seguridad Social lo definen; solo se usan los rótulos literales del BOE.
- **Revisión de #149 «Pensiones 2027: cuánto suben, según el BOE» (informe 91, NO APTA):** Clases Pasivas separa los importes únicos en una minitabla de dos columnas; las cabeceras ya no parten «unipersonal» a 360 px; las tres cifras clave tienen el mismo tamaño; la línea de la norma ocupa una línea en escritorio; se quitan los párrafos repetidos y «Normas relacionadas» muestra primero las cinco más relevantes (orden documentado en DECISIONES.md y temas.py).

## 2026-12-29

- **Hecho:** se fusionaron #143 «Normas: historial de cambios y convalidaciones desde el BOE», que muestra cambios, convalidaciones y derogaciones, y #144 «UX: contraste en /investidura/ y grupos archivados en /diputados/».
- **Backfill:** se completaron las referencias del BOE de 4839 normas en total: 1488 con referencias (846 relevantes) y 3351 sin análisis. La primera pasada (494 normas) se guardó este día y la segunda, de madrugada del 30-12.
- **Decisión:** las referencias se leen por las páginas HTML permitidas del BOE, porque su `robots.txt` excluye `/diario_boe/xml.php?`.
- **Diagnóstico de visitas (Search Console, según Dirección):** en 28 días hubo 119 clics frente a 403 antes (−70,5 %). La causa fueron las fichas de provincia que Google rastreó pero no indexó. Como respuesta se abrieron #145 «Normas: títulos y descripciones que dicen la materia» y #146 «Indexación: provincias, elecciones, investidura y empleo»; al día siguiente se añadió #147 «Normas: títulos pobres y descripciones únicas».
- **Decisión:** el dueño fijó como regla permanente que, con un APTA del cliente misterioso y la autorización de Dirección, se puede fusionar y publicar sin preguntarle cada vez.
- **Decisión:** siguen necesitando el sí del dueño borrar ramas o datos, gastar dinero, tocar cuentas y promocionar la web.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** terminar y publicar los cambios de indexación.

## 2026-12-28

- **Hecho:** se fusionaron #139 «Legislatura: estado único XVI constituida y fin de textos 29-N», #140 «Sitio: pie limpio y README al día», #141 «Cortes: investidura y Gobierno en funciones» y #142 «Elecciones: comparativa XV vs XVI y puente JEC listo».
- **Decisión:** un solo estado en `legislatura.py` controla los textos de la transición, para que todas las páginas digan lo mismo tras la constitución de las nuevas Cortes del 23-12-2026. Las frases temporales caducan el 31-01-2027.
- **Decisión:** la comparativa XV–XVI solo se muestra cuando exista la copia de la proclamación oficial de la JEC, para no inventar datos. El pie se simplificó porque repetía la atribución.
- **Ramas:** se borraron 78 ramas ya fusionadas con el sí del dueño; 17 ramas quedaron sin tocar.
- **Otras PRs:** se abrieron #143 «Normas: historial de cambios y convalidaciones desde el BOE» y #144 «UX: contraste en /investidura/ y grupos archivados en /diputados/».
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** revisar esas dos PRs y esperar la proclamación de la JEC y la investidura.

## 2026-12-26

- **Hecho:** se fusionaron #137 «Empleo: sueldo oficial inline en fichas (Hacienda 2026 + RPT)» y #138 «Empleo: organismos sin tarjetas y enlaces desde /normas/».
- **Decisión:** solo se muestran sueldos de tablas oficiales, sin estimaciones.
- **Decisión:** las 48 fichas de organismos pasaron a listas ligeras, con el mismo formato que el resto de `/empleo/`, y las normas laborales enlazan a empleo.
- **Datos:** se releyeron fichas antiguas de empleo (`leido` 4 → 5), guardado en `datos`.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** adaptar la web a la XVI Legislatura; revisar en enero de 2027 las tablas salariales de 2027.

## 2026-12-24

- **Hecho:** se fusionaron #133 «Empleo: hub en lenguaje llano, ligero e indexable» y #134 «Empleo: fichas propias para convocatorias estatales (AGE)», abiertas el 22-12.
- **Hecho:** se fusionaron también #135 «Empleo: guía oficial de sueldos de funcionarios (A1–C2)» y #136 «Empleo: páginas por grupo (A1–C2) y grandes ámbitos estatales».
- **Decisión:** `/empleo/` se hizo ligera y en lenguaje llano porque estaba excluida de la indexación y pesaba demasiado. Las convocatorias estatales y universitarias tienen fichas propias para que quienes las buscan entren en el sitio.
- **Decisiones:** el dueño aprobó la segunda y la tercera tanda de Empleo Público. Los sueldos salen solo de tablas oficiales de Hacienda.
- **Otras PRs:** se abrieron #137 «Empleo: sueldo oficial inline en fichas (Hacienda 2026 + RPT)» y #138 «Empleo: organismos sin tarjetas y enlaces desde /normas/».
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** revisar esas dos PRs y pedir la indexación de las páginas de empleo.

## 2026-12-22

- **Hecho:** se fusionaron #131 «Sitio: descripción de portada y del feed» y #132 «Votaciones: títulos únicos».
- **Decisión:** las descripciones llevan el objeto oficial entero o un resumen de la edición, nunca un recorte parcial que cambie el sentido; lo pidió el cliente misterioso en su informe 63.
- **Decisión:** se cerró como inconcluyente la prueba de títulos de #75 «SEO 1b: prueba de títulos en /diputados/provincia-X.html» (0 clics en prueba y control del 25-11 al 20-12). Se levantó la congelación de títulos, descripciones y canonicales porque sin señal solo bloqueaba mejoras.
- **Decisión:** el dueño aprobó la primera tanda de Empleo Público de diciembre, determinista, sin coste y sin calcular fechas.
- **Otras PRs:** se abrieron #133 «Empleo: hub en lenguaje llano, ligero e indexable» y #134 «Empleo: fichas propias para convocatorias estatales (AGE)».
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** revisar las PRs de empleo.

## 2026-12-19

- **Hecho:** se fusionó #129 «Fichas: frase de constitución».
- **Decisión:** el aviso dice que la sesión constitutiva de la XVI Legislatura «está fijada» para el 23 de diciembre de 2026, porque esa redacción vale antes y después de ese día.
- **Fuente:** la fecha procede del Real Decreto 806/2026, art. 5.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** actualizar los textos cuando se constituyan las Cortes.

## 2026-12-12 a 2026-12-14

- **Hecho:** se abrió el 12-12 la PR #129 «Fichas: frase de constitución». DECISIONES fecha el 14-12 una decisión sobre este cambio.
- **Decisión:** cambiar el aviso de legislatura disuelta por una frase válida antes y después de la constitución de las Cortes.
- **Fecha:** las fechas exactas de cada revisión de la PR están sin confirmar.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** fusionar #129 «Fichas: frase de constitución».

## 2026-12-11

- **Hecho:** se fusionó #128 «Legislatura: la XV, archivada», sin cambios visibles.
- **Decisión:** congelar la XV Legislatura y guardar aparte lo que llegue de la XVI, para que la nueva legislatura no borre ni mezcle las fichas y votaciones anteriores.
- **Decisión:** mientras `congreso.es` devuelva 403, la fuente de la XVI será la proclamación de electos de la JEC en el BOE, copiada en `curated/`. El BOE sí responde a GitHub Actions.
- **Incidentes:** seguía el bloqueo de `congreso.es` desde el 27-11-2026; no se esquivó.
- **Pendiente:** la PR que llevará la XVI a las mismas URLs, que espera aprobación y fuente.

## 2026-12-10

- **Hecho:** se fusionó #127 «Fichas de provincia: qué se pregunta y qué publica el BOE» (sus decisiones están fechadas el 08-12 en DECISIONES).
- **Decisión:** añadir ese resumen a las fichas de provincia porque esas fichas reciben visitas y el resumen aporta un dato distinto.
- **Cierre:** #126 «Fichas de provincia: quiénes son, arriba» se cerró sin fusionar, porque la sustituía el trabajo de la nueva cámara. Su rama se conservó.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** archivar la XV Legislatura.

## 2026-12-08

- **Hecho:** se fusionaron #123 «Fichas: ruta sin subrayar y resúmenes a 360 px» y #124 «Sitio: página 404 propia», abiertas el 27-11.
- **Decisión:** ningún subrayado y sin tarjetas innecesarias, para que las páginas se lean bien en móviles de 360 px.
- **Decisión:** la página 404 lleva `noindex` y ofrece salidas a otras secciones.
- **Otras PRs:** se abrieron #126 «Fichas de provincia: quiénes son, arriba» y #127 «Fichas de provincia: qué se pregunta y qué publica el BOE».
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** revisar esas dos PRs.

## 2026-11-27

- **Hecho:** se fusionó #122 «Provincias: tus senadores del 29-N», que prepara la lista de senadores por provincia a partir de la proclamación de la JEC en el BOE.
- **Decisión:** los nombres de senadores salen solo de esa proclamación, nunca de senado.es. Si una revisión contradice la ley, manda la ley.
- **Incidente:** desde el pase de las 06:40 UTC, `congreso.es` devuelve 403 a GitHub Actions. Tras el primer 403, la ejecución deja de pedir páginas a ese host y la web conserva los datos guardados. No se esquiva el bloqueo.
- **Otras PRs:** se abrieron #123 «Fichas: ruta sin subrayar y resúmenes a 360 px» y #124 «Sitio: página 404 propia».
- **Pendiente:** noche electoral del 29-N y proclamación oficial.

## 2026-11-26

- **Hecho:** se fusionaron #119 «Parlamento: fuera el Senado, panel de decretos-ley», #120 «Decretos-ley: copia al 26-11 (RDL 37-45)» y #121 «Elecciones: resultados oficiales del 29-N».
- **Decisión:** retirar el Senado de la portada porque está fuera de la automatización y la XV Legislatura ya no estaba en curso.
- **Decisión:** los resultados oficiales se copian de una sola fuente oficial, sin calcular porcentajes, diferencias ni fechas.
- **Otras PRs:** se abrió #122 «Provincias: tus senadores del 29-N».
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** cargar la proclamación de la JEC cuando se publique.

## 2026-11-22

- **Hecho:** se fusionaron #115 «Elecciones: imagen para redes por provincia», #116 «Elecciones: aviso para la noche del 29-N», #117 «SEO: sitemap prioritario y de noticias» y #118 «Diputados: ¿quién votó qué en tu provincia?».
- **Decisión:** avisar de que la web no publica el recuento la noche del 29-N, porque no había una fuente oficial y gratuita para esa noche.
- **Decisión:** las votaciones por provincia se eligen con un criterio mecánico e igual para todas, sin selección manual.
- **Decisión:** se aprobó la tanda F de empleo (indexar fichas por organismo y mostrar convocatorias de la comunidad).
- **Datos:** se compactó la rama `datos` con su workflow automático.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** resultados oficiales del 29-N; se abrió la PR que sería #119 «Parlamento: fuera el Senado, panel de decretos-ley».

# Resúmenes semanales anteriores al 22-11-2026

## Semana del 16-11-2026 al 21-11-2026

- **Hecho:** el 16-11 se fusionaron #110 «Elecciones: enlaces al hub», #111 «Elecciones: fichas de provincia completas», #112 «SEO: datos estructurados de provincias y elecciones», #113 «Portada: sin subrayados» y #114 «Docs: decisiones de #102, #104 y #106, y estado de #109».
- **Decisión:** `/elecciones/` redirige a `/elecciones/2026/` con una redirección en la propia página, porque GitHub Pages no hace redirecciones en el servidor.
- **Decisión:** quedaron fuera la comparación con 2019, la asistencia y las rebeldías, porque no salían datos limpios.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** preparar la noche electoral del 29-N.

## Semana del 09-11-2026 al 15-11-2026

- **Hecho:** IA y empleo: #96 «Empleo: fecha y enlace del diario autonómico», #97 «Edición diaria: etiqueta de titulares con IA», #99 «Ediciones: quitar la frase antigua de IA del índice», #106 «Empleo: página general sin tarjetas» y #108 «Empleo: quitar el noindex de /empleo/».
- **Hecho:** SEO, salud y documentación: #101 «SEO: sitemap por secciones con fecha real», #102 «SEO: enlazado interno», #103 «Salud: no abrir incidencias en modo reproceso», #107 «Docs: traspaso» y #109 «Elecciones: bloque 29-N y hub /elecciones/2026/».
- **Incidente:** el 10-11 varios despliegues de Pages agotaron el tiempo. Se documentó un plan B con Cloudflare Pages, sin activarlo. El 12-11, la incidencia de salud #100 fue una falsa alarma, corregida en #103 «Salud: no abrir incidencias en modo reproceso».
- **Decisión:** el Senado siguió fuera: #104 «Senado: limpieza del residuo» limpió sus restos y #105 «Senado: prueba de descarga» se cerró sin fusionar porque todas las URLs probadas devolvieron 403.
- **Decisión:** cada PR que cambie el comportamiento, la operación o una decisión actualiza la documentación, para que el traspaso esté siempre al día.
- **Pendiente:** completar las fichas de elecciones y el enlazado interno.

## Semana del 02-11-2026 al 08-11-2026

- **Hecho:** rediseño sin subrayados y con listas: #71 «Rediseño de /tramitacion/ sin subrayados», #72 «Rediseño de /seguimiento/ con el lenguaje de /tramitacion/» y #74 «Rediseño de /empleo/ con el lenguaje de /tramitacion/: resumen, en cifras y sin subrayados».
- **Hecho:** SEO y legal: #68 «Legal: titulares IA, analítica sin cookies y fuentes Congreso/Senado con fecha», #69 «SEO: fichas de diputado enlazan a votaciones sin ?d= (fragmento #d=)», #70 «SEO: prueba de títulos y H1 (7 provincias + 9 grupos)», #73 «Assets versionados con ?v=<hash> en todas las páginas» y #75 «SEO 1b: prueba de títulos en /diputados/provincia-X.html».
- **Hecho:** empleo: #67 «Empleo: activa el plazo en lenguaje llano (MOSTRAR_PLAZO_LLANO = True)», arreglos de uso (#77 «Empleo: arreglos UX S de la auditoría (regresiones de #74, botón al pie, filtro de días, details)», #78 «Empleo UX-2: carriles con “Cargar más” y posición; “Qué es” más limpio», #79 «Empleo: etiqueta del filtro de días y texto de Cargar más», #81 «Empleo: rejilla en lugar de carriles», #82 «Empleo: tarjeta compacta», #83 «Empleo: barra de filtros única y búsqueda», #84 «Empleo: contador coherente y aviso de recorte», #85 «Empleo: mensaje visible de sin resultados», #87 «Empleo: alcance honesto de la búsqueda y contadores»), #88 «Empleo: fichas de provincia indexables», #90 «Empleo: ficha de provincia más clara», #92 «Empleo: lista sin tarjetas (piloto en Zaragoza)», #93 «Empleo: lista sin tarjetas en todas las provincias» y #94 «Empleo: extractor recoge plazo y turno literales».
- **Hecho:** diputados y provincias: #76 «Provincias: sin desborde horizontal a 375 px (tabla de diputados con scroll propio)», #89 «Diputados: listas para el 29-N» y #91 «Diputados: buscador arriba (circunscripción y nombre)».
- **Decisión:** se congelaron los títulos de las páginas de la prueba SEO para no invalidar la medición. El plazo de empleo se muestra solo si es literal y pasa una regla estricta.
- **Incidente:** el rediseño de #74 «Rediseño de /empleo/ con el lenguaje de /tramitacion/: resumen, en cifras y sin subrayados» tuvo regresiones. Se cerraron sin fusionar #80 «Empleo: más tarjetas visibles en los carriles» y #86 «Empleo: alcance honesto de la búsqueda y contadores» (esta última sustituida por #87 «Empleo: alcance honesto de la búsqueda y contadores»).
- **Pendiente:** retirar las tarjetas del resto de empleo y marcar los titulares con IA.

## Semana del 26-10-2026 al 01-11-2026

- **Hecho:** SEO y legal: tarjetas para compartir, JSON-LD, canonicales, feeds, migas y páginas huérfanas (#26 «SEO: tarjetas para compartir y JSON-LD por tipo de página», #27 «SEO: fechas JSON-LD ISO 8601 con zona Europe/Madrid y comprobación (j)», #28 «TC-007: auditoría de canonicales y comprobación (k) en el CI», #29 «TC-004: alias /rss.xml e /index.xml de feed.xml y comprobación en el CI», #30 «TC-002 mínima + TC-021: páginas legales neutras, atribución del BOE y comprobaciones en CI», #31 «TC-023: sumario del BOE por la API de datos abiertos y respeto al robots.txt», #34 «TC-005: migas con BreadcrumbList en todas las fichas», #35 «TC-006: enlazado interno — comprobación (o) de huérfanas y fichas con pocos enlaces»); #36 «TC-017: página /correcciones/ y aviso en cada pieza corregida».
- **Hecho:** operación: #33 «TC-009: observabilidad de producción y días sin edición», #37 «TC-025: documentar horario de la edición diaria (UTC fijo, verano/invierno)», #39 «TC-008: Lighthouse CI semanal» y #50 «Pausa mínima entre peticiones al BOE: 1 s».
- **Hecho:** nació el empleo público con #38 «TC-013: empleo público v1 (BOE II.B)» y se mejoró en numerosas PRs (#41 «UX-1 (1/2): Empleo en el menú y reordenación de /empleo/», #42 «UX-1 (2/2): contadores de /empleo/ enlazados y tope visible «N de M»», #43 «UX-2 (3): selectores de provincia y organismo en /empleo/ + sin scroll horizontal a 760 px», #44 «UX-2 (4): tarjeta de convocatoria en /empleo/», #45 «Empleo: extractor de campos para Administración Local y titular generado», #46 «Empleo: rótulo de no-oferta en universidades y provisión; desiertas fuera de abiertos», #48 «Empleo: versión de lectura para releer lo leído antes de #45», #51 «Empleo: puestos de provisión (puesto · nivel · localidad), apagados tras CAMPOS_ACTIVOS», #52 «Empleo: encender puesto · nivel · localidad en provisión», #53 «Empleo: tarjeta de provisión más colorida (nivel y localidad en etiquetas)», #55 «Empleo: apagar puesto/nivel/localidad en provisión (dato erróneo)», #57 «empleo: nombre del puesto sobre «Código de puesto» (22467) y regla de descarte», #58 «Empleo: reactivar puesto/nivel/localidad en provisión — NO FUSIONAR sin OK», #60 «UX-3 (5): filtro de /empleo/ por tipo y «Últimos 30 días»», #61 «UX-3 (6): «Recibe avisos» en /empleo/ (solo RSS/Atom) y enlace desde /seguir/», #63 «UX-4 (8): módulo de empleo en la portada», #64 «Materias: enlaces contextuales desde las normas y el pie de la portada», #65 «Empleo: lenguaje llano (pestañas, tarjeta nueva, organismos; plazo apagado)», #66 «empleo: carriles deslizables por clase en /empleo/ (maqueta 2)»). También se fusionó #56 «Menú: “Sesiones de control” determinista (estado, no HTML generado)» y se cerró la semana con #62 «UX-4 (7): menú de cinco entradas (Hoy, Empleo, Parlamento, Buscar, Más)».
- **Decisión:** el sumario del BOE se lee por la API de datos abiertos, respetando `robots.txt` (#31 «TC-023: sumario del BOE por la API de datos abiertos y respeto al robots.txt»). `/seguir/` ofrece solo RSS (#32 «TC-024: /seguir/ solo RSS»); la newsletter quedó aplazada.
- **Incidente:** el extractor de empleo publicó un dato incorrecto de puesto, nivel o localidad. Se apagaron esos campos con #55 «Empleo: apagar puesto/nivel/localidad en provisión (dato erróneo)» y se reactivaron después con #58 «Empleo: reactivar puesto/nivel/localidad en provisión — NO FUSIONAR sin OK».
- **Pendiente:** activar el plazo en lenguaje llano y unificar el diseño.

## Semana del 12-10-2026 al 25-10-2026

- **Incidente:** el 13-10-2026, una Edición diaria quedó atascada en «Waiting» durante 1 día y 20 horas y bloqueó la cola de publicación.
- **Hecho:** el 15-10 se fusionó #25 «Vigilante de despliegues atascados», que cancela las ejecuciones que llevan más de 60 minutos esperando.
- **Decisión:** las ejecuciones en cola detrás de otra no se tocan.
- **Otros días:** no hay más cambios registrados en `main` hasta el 26-10.
- **Pendiente:** no consta en las fuentes consultadas.

## Semana del 05-10-2026 al 11-10-2026

- **Hecho:** #19 «Publicación por artefacto de Pages y rama datos (PR 1 de 2)» y #20 «main solo código: fuera el HTML generado y los datos de main (PR 2 de 2)» separaron código, datos y web publicada.
- **Decisión:** `main` solo lleva código, la rama `datos` guarda el estado y GitHub Pages publica un artefacto, de modo que la automatización deja de escribir en `main`.
- **Hecho:** #22 «Censo y hemiciclo con las Cortes disueltas: Diputación Permanente»: con las Cortes disueltas se conserva el censo de la XV, porque el censo oficial de activos bajaba de 300.
- **Hecho:** #23 «Audiencia (1/3): analítica sin cookies, canales RSS por entidad y páginas legales» y #24 «Audiencia (2/3): resumen semanal en la web».
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** ampliar las secciones y la visibilidad en buscadores.

## Semana del 28-09-2026 al 04-10-2026

- **Hecho:** archivo y secciones nuevas: #2 «Archivo histórico: ediciones pasadas del BOE, deterministas», #3 «Nombramientos y ceses del BOE: fichas por persona y por órgano, bloque diario», #5 «Seguimiento: tramitación de leyes, portada de seguimiento y buscador por tipos», #6 «Provincias: tu provincia en las Cortes y en el BOE», #10 «Provincias: mapa interactivo en el índice», #11 «Índices con vida: Normas, Plazos y Materias» y #14 «Respuestas del Gobierno (orales y escritas) y documentación de arquitectura».
- **Hecho:** ajustes: #4 «Preguntas: no enlazar /preguntas/ mientras no hay páginas», #7 «Titulares cortos y nombres populares en el buscador», #9 «Tres pases al día: 07:40, 14:40 y 21:40», #12 «Domingos sin el BOE repetido del sábado», #13 «Enlaces: fichas oficiales, votaciones del día y sin /preguntas/ rotas» y #15 «Tramitacion pr».
- **Decisión:** el archivo histórico es determinista y sin LLM, para no reescribir el pasado con un modelo.
- **Decisión:** #16 «Fase A: robustez (CI, salud diaria y Senado fuera de la automatización)» añadió la integración continua y sacó el Senado de la automatización.
- **Incidente:** el Senado bloqueaba las peticiones desde centros de datos. #8 «Senado: diagnóstico de acceso desde servidores (sin vía viable)» se cerró sin fusionar. Se decidió no esquivar bloqueos.
- **Pendiente:** separar el código de los datos y de la web generada.

## Semana del 21-09-2026 al 27-09-2026

- **Hecho:** se añadieron el buscador, el mapa, la analítica sin cookies y el disparador de Cloudflare (23-09), porque los cron de GitHub llegaban con horas de retraso.
- **Hecho:** el 24-09 se añadió la redacción con Gemini, con una petición por pase, caché y verificación contra la fuente.
- **Hecho:** se añadieron votaciones, el hemiciclo y los rankings del Congreso (25 y 26-09).
- **Primera PR:** #1 «Las Cortes hoy: preguntas orales de control y preguntas escritas al Gobierno», fusionada el 27-09, para cubrir también la actividad de las Cortes.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** el archivo histórico y los nombramientos, preparados ese mismo 27-09.

## Semana del 14-09-2026 al 20-09-2026

- **Hecho:** el primer commit de `main` es del 17-09-2026. Empezó la publicación diaria del BOE.
- **PRs:** todavía no había PRs; los cambios anteriores al 27-09 se hicieron como commits.
- **Decisión:** la fecha de inicio se toma del primer commit; si hubo trabajo anterior fuera del repositorio, está sin confirmar.
- **Incidentes:** no consta ninguno en las fuentes consultadas.
- **Pendiente:** ampliar la cobertura a las Cortes.

## 2027-01-01 — Rediseño fase 3: portada «Sala y diario»
- Fusionada #156 («Rediseño fase 2: cabecera, pie, navegación y barra móvil») en `rediseno/sala-y-diario` (squash `7535ae44`, CI verde run `53082029958`).
- Implementada la portada «Sala y diario» en `portada_sd.py`, `template.html`, `build.py`, `navegacion_sd.py` y `assets/sala-y-diario.css`, con `tools/verificar.py` adaptado a `.sd-nav` / `.sd-tabbar` y pruebas en `tests/test_portada_sd.py`.
- Resueltos los 7 puntos del informe 100 (medios y bajos) y generadas 16 vistas (360/375/768/1280 px, claro/oscuro/sin JS) + 30 estados interactivos con contorno completo en `/workspace/rediseno/capturas-fase-3/`.

## 2027-01-01 — Fase 3: leyenda completa y titulares en caja de oración
- La leyenda y la barra del hemiciclo de la portada muestran todos los grupos en el orden de orden_hemiciclo(), con el color de los escaños dibujados. Los titulares de la portada se muestran en caja de oración, recuperando la redacción original guardada o ajustando solo la presentación; el generador de titulares no cambia.
