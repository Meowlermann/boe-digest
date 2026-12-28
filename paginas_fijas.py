"""Páginas de texto fijo: /seguir/ (canales RSS), /privacidad.html,
/aviso-legal.html y /404.html (la página de «no existe», E6).

Son texto redactado a mano, sin datos que cambien. Siguen el contrato de los
módulos de páginas (ARQUITECTURA.md §4): reciben `h` y devuelven las URL para
el sitemap. La fecha de modificación es la de la última revisión del texto
(REVISION), no la del pase: así no cambian ni un byte si nadie las toca.

Titular (TC-002, versión mínima, octubre de 2026): no se publican nombre, NIF
ni domicilio. Las páginas legales describen el proyecto de forma neutra, con un
único contacto (contacto@terceracamara.es), y declaran que se actualizarán
antes de cualquier cambio en los datos que se tratan. tools/verificar.py falla (grave)
si el HTML publicado contiene una dirección @gmail.com o el nombre del
mantenedor. La descripción de Cloudflare Web Analytics se ciñe a lo que dice
su documentación oficial (developers.cloudflare.com/web-analytics/about/ y
/web-analytics/data-metrics/data-origin-and-collection/, revisadas el
27-10-2026); no se afirma nada que no esté ahí.

/seguir/ (TC-024) ofrece solo RSS: el canal de la edición (/feed.xml) y los
canales por entidad. No promete boletín, newsletter ni suscripción por correo;
solo dice, neutro, que por ahora no hay boletín por correo. tools/verificar.py
(m) falla si el HTML publicado dice «boletín» fuera de «Boletín Oficial…»,
«Boletín de las Cortes…» y ese aviso. Lectores citados: comprobados en octubre
de 2026 en sus propias webs; solo los que tienen uso gratuito.
"""

from __future__ import annotations

import re

REVISION = "2026-11-02"
# El aviso legal cambió su texto sobre la IA el 12-11-2026; las otras dos no.
REVISION_AVISO = "2026-12-28"
CONTACTO = "contacto@terceracamara.es"


SEGUIR = f"""
<p class="destacado">La forma de seguir esta web es <b>RSS</b>. El canal de la edición diaria
es <a href="/feed.xml">terceracamara.es/feed.xml</a>: pégalo en tu lector y verás cada edición
nueva en cuanto se publique.</p>

<h2 class="rotulo">Qué es RSS</h2>
<p>RSS (y su primo Atom, que es el formato que usamos) es una forma abierta y gratuita de
seguir una web sin depender de una red social ni de un algoritmo. Cada página que se puede
seguir publica al lado un fichero, el <b>canal</b>, con sus últimas novedades. Un programa
lector de canales lo consulta por ti cada cierto tiempo y te enseña lo nuevo. No hace falta
darnos el correo ni crear una cuenta en esta web: nosotros no sabemos quién sigue qué.</p>

<h2 class="rotulo">Qué se puede seguir aquí</h2>
<ul class="indice">
<li><a href="/diputados/">Cada diputado</a><span class="ref">sus preguntas al Gobierno, sus intervenciones y las votaciones en las que se apartó de su grupo</span></li>
<li><a href="/provincias/">Cada provincia</a><span class="ref">lo que el BOE publica nombrándola y las preguntas escritas que la citan</span></li>
<li><a href="/temas/">Cada materia</a><span class="ref">lo que publica el BOE en subvenciones, fiscal, laboral y el resto de materias</span></li>
<li><a href="/tramitacion/">Cada iniciativa en tramitación</a><span class="ref">sus cambios de estado y las ampliaciones del plazo de enmiendas</span></li>
<li><a href="/preguntas/#ministerios">Cada ministerio</a><span class="ref">las preguntas orales de la sesión de control que contesta</span></li>
<li><a href="/empleo/index.xml">Empleo público</a><span class="ref">las convocatorias de oposiciones y concursos de la sección II.B del BOE (canal Atom)</span></li>
<li><a href="/empleo/#avisos">Empleo público por provincia u organismo</a><span class="ref">un canal Atom por cada provincia y cada organismo convocante, para recibir avisos solo de lo que te interesa</span></li>
<li><a href="/feed.xml">La edición diaria</a><span class="ref">una entrada por edición</span></li>
</ul>
<p>En cada una de esas páginas verás el enlace <b>Seguir con RSS</b> debajo de la entradilla.
Cada canal guarda las 50 novedades más recientes, con la fecha real del hecho (la de su
publicación oficial, la de la sesión o la del registro), no la del día en que lo recogimos.</p>

<h2 class="rotulo">Cómo usarlo, en tres pasos</h2>
<ol>
<li>Instala o abre un lector de canales (abajo hay varios gratuitos).</li>
<li>En la página que quieras seguir, pulsa <b>Seguir con RSS</b> con el botón derecho y copia
la dirección del enlace. También vale pegar en el lector la dirección de la página: casi todos
encuentran el canal solos.</li>
<li>Pega esa dirección en el lector, en la opción «Añadir», «Suscribirse» o «+».</li>
</ol>

<h2 class="rotulo">Lectores recomendados</h2>
<p>Todos tienen uso gratuito. Algunos ofrecen además planes de pago que no hacen falta para
seguir esta web.</p>
<ul class="indice">
<li><a href="https://netnewswire.com/" rel="noopener" target="_blank">NetNewsWire</a><span class="ref">Mac, iPhone y iPad · gratuito y de código abierto</span></li>
<li><a href="https://github.com/spacecowboy/Feeder" rel="noopener" target="_blank">Feeder</a><span class="ref">Android · gratuito y de código abierto, también en F-Droid</span></li>
<li><a href="https://www.thunderbird.net/" rel="noopener" target="_blank">Thunderbird</a><span class="ref">Windows, Mac y Linux · el cliente de correo de Mozilla lee canales: Archivo › Nuevo › Cuenta de canales</span></li>
<li><a href="https://feedly.com/" rel="noopener" target="_blank">Feedly</a> e <a href="https://www.inoreader.com/" rel="noopener" target="_blank">Inoreader</a><span class="ref">en el navegador y en el móvil · con plan gratuito</span></li>
</ul>

<h2 class="rotulo">¿Y por correo?</h2>
<p>Por ahora no hay boletín por correo. Para seguir la web basta un lector RSS; no hace falta
darnos ningún dato. El <a href="/semana/">resumen de la semana</a> se puede leer en la web.</p>
"""


PRIVACIDAD = f"""
<h2 class="rotulo">Quién responde</h2>
<p>La Tercera Cámara es un proyecto editorial independiente de fiscalización ciudadana basado
en datos públicos del BOE y de las Cortes Generales. Contacto único para cualquier cuestión
sobre datos personales: <a href="mailto:{CONTACTO}">{CONTACTO}</a>.</p>

<h2 class="rotulo">Datos que recoge esta web</h2>
<p>Esta web no recoge datos personales de quien la visita: no tiene formularios, cuentas de
usuario, comentarios, envíos por correo, publicidad ni cobros.</p>

<h2 class="rotulo">Medición de visitas</h2>
<p>Contamos visitas con <b>Cloudflare Web Analytics</b>. Según su documentación oficial, es una
analítica «privacy-first» que no recoge ni usa datos personales de los visitantes, recoge la
cantidad mínima de información (métricas de tiempos de carga) y Cloudflare no sigue a usuarios
individuales entre las webs de sus clientes. Funciona con un pequeño script que se carga desde
<i>static.cloudflareinsights.com</i> y usa la Performance API del navegador para medir páginas
vistas y rendimiento de carga. Con eso vemos cifras agregadas. Documentación:
<a href="https://developers.cloudflare.com/web-analytics/about/" rel="noopener" target="_blank">About</a> y
<a href="https://developers.cloudflare.com/web-analytics/data-metrics/data-origin-and-collection/" rel="noopener" target="_blank">Data origin and collection</a>.
Política de privacidad de Cloudflare:
<a href="https://www.cloudflare.com/privacypolicy/" rel="noopener" target="_blank">cloudflare.com/privacypolicy</a>.</p>

<h2 class="rotulo">Otros servicios que intervienen al cargar la página</h2>
<ul>
<li><b>Alojamiento y entrega</b>: la web la aloja GitHub Pages (GitHub, Inc.) y se entrega a
través de la red de Cloudflare. Como cualquier servidor, reciben tu dirección IP para
entregarte la página. <a href="https://docs.github.com/es/site-policy/privacy-policies/github-general-privacy-statement" rel="noopener" target="_blank">Declaración de privacidad de GitHub</a>.</li>
<li><b>Tipografías</b>: las fuentes de letra se cargan desde Google Fonts, que recibe tu IP al
descargarlas. <a href="https://policies.google.com/privacy?hl=es" rel="noopener" target="_blank">Política de privacidad de Google</a>.</li>
</ul>

<h2 class="rotulo">Datos de cargos públicos</h2>
<p>La web publica nombres y actividad de diputados, miembros del Gobierno y personas
nombradas o cesadas en el BOE, tal como aparecen en las publicaciones oficiales del BOE y de las
Cortes, para informar sobre la actividad pública. El criterio es el mismo para todos los grupos
y partidos.</p>

<h2 class="rotulo">Correcciones y derechos</h2>
<p>Para pedir una corrección o ejercer los derechos que te reconozca la normativa de protección
de datos (por ejemplo, acceso, rectificación o supresión), escribe a
<a href="mailto:{CONTACTO}">{CONTACTO}</a> indicando qué pides. También puedes dirigirte a la
Agencia Española de Protección de Datos (<a href="https://www.aepd.es/" rel="noopener" target="_blank">aepd.es</a>).</p>

<h2 class="rotulo">Cambios en este texto</h2>
<p>Este texto describe la web tal como funciona hoy y se actualizará antes de cualquier cambio en
los datos que se tratan.</p>
"""


AVISO_LEGAL = f"""
<h2 class="rotulo">Quién está detrás</h2>
<p>terceracamara.es es un proyecto editorial independiente de fiscalización ciudadana basado en
datos públicos del BOE y de las Cortes Generales. Contacto único:
<a href="mailto:{CONTACTO}">{CONTACTO}</a>.</p>

<h2 class="rotulo">Qué es este proyecto</h2>
<p>La Tercera Cámara resume y ordena lo que publican el Boletín Oficial del Estado y el Congreso
de los Diputados, con el mismo criterio para todo el arco político. No tiene actividad
económica: no cobra suscripciones, no vende nada, no lleva publicidad y no hace envíos por
correo. No está vinculado a ninguna administración, partido ni grupo parlamentario.</p>
<h2 class="rotulo">No es una fuente oficial</h2>
<p>Lo que publicamos es un resumen. <b>Solo tiene validez oficial el texto publicado por cada
institución</b>: el BOE en <a href="https://www.boe.es/" rel="noopener" target="_blank">boe.es</a>
y el Congreso en <a href="https://www.congreso.es/" rel="noopener" target="_blank">congreso.es</a>.
Cada pieza enlaza al documento oficial del que sale. Lo que va entre comillas es literal de la
fuente; el resto son plantillas sobre datos oficiales y, en la edición diaria, titulares y
entradillas, que van marcados como editoriales. <b>Titulares y entradillas redactados con IA a partir del BOE; el texto oficial está enlazado.</b>
Así se indica en cada pieza con titular o entradilla de IA. Puede haber errores: si encuentras uno, escríbenos. Nada de lo publicado es
asesoramiento jurídico, fiscal ni de ningún otro tipo.</p>

<h2 class="rotulo">Uso de inteligencia artificial</h2>
<p>En la edición diaria, un modelo de lenguaje (Gemini) redacta el <b>titular</b> y la
<b>entradilla</b> de cada disposición del BOE a partir de su texto oficial. Antes de
publicarse se verifican de forma automática cifras, fechas y nombres contra la fuente;
si no pasan, se publica un resumen automático sin IA. El texto con valor oficial es siempre
el del BOE, enlazado en cada pieza. Lo que no redacta la IA es la sección Parlamento
(preguntas, votaciones, diputados); las disposiciones del BOE emitidas por las Cortes
Generales sí pueden llevar titular de IA y lo marcan. Contacto: <a href="mailto:{CONTACTO}">{CONTACTO}</a>.</p>

<h2 class="rotulo">Fuentes y condiciones de reutilización</h2>
<ul>
<li><b>Boletín Oficial del Estado</b>: documentos de la sede electrónica de la Agencia Estatal
Boletín Oficial del Estado, reutilizados conforme a sus
<a href="https://www.boe.es/informacion/aviso_legal/index.php" rel="noopener" target="_blank">condiciones de reutilización</a>
(licencia tipo aprobada por Resolución de la Agencia de 27 de junio de 2024): se cita la fuente con
enlace a <a href="https://www.boe.es" rel="noopener" target="_blank">www.boe.es</a> («Basado en datos de la
Agencia Estatal Boletín Oficial del Estado»; «Fuente de los datos: Agencia Estatal Boletín Oficial del
Estado» en las citas literales), no se desnaturaliza el sentido de la información, se indica la fecha de
publicación de cada documento y lo que es elaboración propia se distingue de lo literal, que va entre
comillas. Solo tienen carácter oficial y auténtico los textos publicados en la edición electrónica del
BOE; los textos de legislación consolidada que se citen tienen carácter meramente informativo. No se
insertan páginas del BOE dentro de esta web.</li>
<li><b>Congreso de los Diputados</b>: datos abiertos, buscador de iniciativas, Diario de
Sesiones y Boletín Oficial de las Cortes Generales de congreso.es, reutilizados con las mismas
<a href="https://www.congreso.es/cem/aviso-legal" rel="noopener" target="_blank">condiciones</a>: sin alterar
el contenido ni desnaturalizar el sentido de la información, citando la fuente y con la fecha de la
última actualización, que figura en la línea de fuente de cada página.</li>
<li><b>Senado</b>: algunas ediciones diarias citan y enlazan publicaciones oficiales del Senado
(Boletín Oficial de las Cortes Generales, sección Senado). Se reutilizan conforme a su
<a href="https://www.senado.es/web/avisojuridico/index.html" rel="noopener" target="_blank">aviso jurídico</a> y a sus
<a href="https://www.senado.es/web/relacionesciudadanos/datosabiertos/reutilizacion/index.html" rel="noopener" target="_blank">condiciones de reutilización</a>:
se cita la fuente con enlace al documento, no se altera su contenido ni sus metadatos ni se
desnaturaliza su sentido, y se indica la fecha del documento.</li>
</ul>
<p>Este es un medio no oficial, sin relación con la Agencia Estatal Boletín Oficial del Estado ni con
las Cortes Generales. Ninguna de estas instituciones participa en este proyecto, lo patrocina ni lo respalda.</p>
<p>Elaboración propia: resúmenes, titulares, clasificaciones, cifras agregadas y rankings. Cada pieza
enlaza al documento oficial e indica su fecha de publicación; la fecha de la página va en la cabecera.
En las citas literales, entre comillas, la fuente de los datos es la Agencia Estatal Boletín Oficial del
Estado. Solo es oficial lo publicado en boe.es; los textos consolidados de legislación tienen carácter
meramente informativo. No es asesoramiento legal ni fiscal.</p>

<h2 class="rotulo">Responsabilidad y enlaces</h2>
<p>Ponemos cuidado en que la información sea fiel a la fuente y se corrige en cuanto se detecta
un error, pero no se garantiza que esté libre de ellos ni actualizada al minuto. Los enlaces a
webs de terceros se ofrecen para consultar la fuente o un servicio útil; no somos responsables
de su contenido.</p>

<h2 class="rotulo">Correcciones</h2>
<p>Si encuentras un error o quieres pedir una rectificación, escribe a
<a href="mailto:{CONTACTO}">{CONTACTO}</a>.</p>

<h2 class="rotulo">Privacidad</h2>
<p>Para contar visitas se usa Cloudflare Web Analytics, que, según la documentación de Cloudflare,
no usa cookies ni otro almacenamiento en el navegador para medir las visitas. Qué se mide y qué
datos se tratan está en la <a href="/privacidad.html">política de privacidad</a>.</p>

<h2 class="rotulo">Cambios en este aviso</h2>
<p>Este aviso describe la web tal como funciona hoy y se actualizará antes de cualquier cambio
en su naturaleza o en los datos que se tratan.</p>
"""


def seguir_con_empleo(html: str, hay_canal: bool) -> str:
    """El canal de empleo (TC-013) solo se enlaza si existe: una ventana sin
    II.B no lo genera y el enlace quedaría roto. Sin canal, a /empleo/."""
    if hay_canal:
        return html
    return (html.replace('<a href="/empleo/index.xml">', '<a href="/empleo/">')
            .replace('<a href="/empleo/#avisos">', '<a href="/empleo/">'))


def generar_paginas(h: dict) -> list:
    """/seguir/index.html, /privacidad.html y /aviso-legal.html."""
    esc, attr = h["esc_html"], h["esc_attr"]
    site, raiz, plantilla = h["site_url"], h["raiz"], h["plantilla"]
    salidas = []

    def pagina(carpeta, nombre, ruta_url, titulo, desc, kicker, h1, entradilla, cuerpo, tipo,
               revision=REVISION):
        fecha = h["fmt_date_es"](revision)
        url = site + ruta_url
        h["pagina_suelta"](plantilla, carpeta, nombre, {
            "TITLE": esc(f"{titulo} | La Tercera Cámara"),
            "META_DESC": attr(desc),
            "CANONICAL": url,
            "JSONLD": h["jsonld_script"]([{"@type": tipo, "url": url, "name": titulo,
                                           "inLanguage": "es-ES", "dateModified": revision}]),
            "EDITION_DATE": esc(f"Revisado el {fecha}"),
            "MIGA": f'<a href="/">Portada</a> › <span aria-current="page">{esc(h1)}</span>',
            "KICKER": esc(kicker),
            "HEADLINE": esc(h1),
            "STANDFIRST": esc(entradilla),
            "FICHA": "",
            "CUERPO": cuerpo,
            "FUENTE": f'Contacto: <a class="srclink" href="mailto:{CONTACTO}">{CONTACTO}</a>.',
            "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
        })
        salidas.append({"url": url, "lastmod": revision})

    pagina(raiz / "seguir", "index.html", "seguir/", "Seguir La Tercera Cámara con RSS",
           "Cómo seguir a cada diputado, provincia, materia, iniciativa o ministerio con RSS, "
           "qué lectores usar y cuál es el canal de la edición diaria (/feed.xml).",
           "Alertas gratuitas", "Síguelo con RSS",
           "Solo RSS: sin cuentas, sin correo y sin algoritmo. Elige qué seguir y tu lector te avisa.",
           seguir_con_empleo(SEGUIR, (raiz / "empleo" / "index.xml").exists()), "WebPage")
    pagina(raiz, "privacidad.html", "privacidad.html", "Política de privacidad",
           "Qué mide La Tercera Cámara (Cloudflare Web Analytics), qué servicios intervienen "
           "y cómo pedir correcciones o ejercer tus derechos.",
           "Información legal", "Política de privacidad",
           "Esta web no recoge datos personales. Esto es lo que se mide y quién interviene.",
           PRIVACIDAD, "WebPage")
    pagina(raiz, "aviso-legal.html", "aviso-legal.html", "Aviso legal",
           "Naturaleza del proyecto La Tercera Cámara, fuentes oficiales y condiciones de "
           "reutilización. No es una fuente oficial.",
           "Información legal", "Aviso legal",
           "Quién está detrás, de dónde salen los datos y qué valor tienen.",
           AVISO_LEGAL, "WebPage", revision=REVISION_AVISO)
    return salidas


# --- /404.html (E6) -----------------------------------------------------------
# GitHub Pages sirve /404.html, con código 404, para cualquier ruta que no
# exista. Puede pedirse desde /a/b/c/, así que todo va con rutas absolutas
# («/assets/…», «/normas/»). Lleva noindex y no entra en ningún sitemap
# (generar_404 no devuelve URL). El canonical apunta a sí misma
# (https://terceracamara.es/404.html), como en el resto de páginas completas:
# tools/verificar.py lo exige y, con noindex, la deja fuera del sitemap.
TITULO_404 = "Página no encontrada"
# Secciones principales; todas están en tools/publicables.txt (lo comprueba un test).
SECCIONES_404 = (
    ("/", "Portada", "la edición de hoy"),
    ("/ediciones/", "Ediciones", "el archivo de ediciones diarias"),
    ("/normas/", "Normas", "las disposiciones del BOE, una a una"),
    ("/diputados/", "Diputados", "los 350, con su actividad y sus votos"),
    ("/elecciones/2026/", "Elecciones 2026", "candidaturas y resultados por circunscripción"),
    ("/empleo/", "Empleo público", "oposiciones y concursos de la sección II.B del BOE"),
    ("/tramitacion/", "Tramitación", "las iniciativas en el Congreso y su estado"),
    ("/seguimiento/", "Seguimiento", "qué ha pasado con lo que se anunció"),
    ("/temas/", "Temas", "lo que publica el BOE por materia"),
    ("/mapa/", "Mapa de la web", "todas las secciones"),
)

CUERPO_404 = (
    '<form class="e404-buscar" action="/buscar/" method="get" role="search">'
    '<label for="e404-q">Buscar en la web</label>'
    '<span class="e404-campo"><input id="e404-q" type="search" name="q" autocomplete="off" '
    'placeholder="Normas, diputados, materias…">'
    '<button type="submit">Buscar</button></span></form>'
    '<h2 class="rotulo">O empieza por una sección</h2>'
    '<ul class="e404-secciones">'
    + "".join(f'<li><a href="{u}">{n}</a> <span class="ref">{d}</span></li>' for u, n, d in SECCIONES_404)
    + "</ul>"
)


def plantilla_404(plantilla: str) -> str:
    """La plantilla de ficha con rutas absolutas y noindex."""
    p = plantilla.replace('href="../', 'href="/').replace('src="../', 'src="/')
    return re.sub(r'<meta name="robots" content="[^"]*">', '<meta name="robots" content="noindex">', p, count=1)


def generar_404(h: dict) -> None:
    """/404.html. No devuelve URL: no va a ningún sitemap."""
    esc = h["esc_html"]
    h["pagina_suelta"](plantilla_404(h["plantilla"]), h["raiz"], "404.html", {
        "TITLE": esc(f"{TITULO_404} | La Tercera Cámara"),
        "META_DESC": h["esc_attr"]("La dirección que has abierto no existe en La Tercera Cámara."),
        "CANONICAL": h["site_url"] + "404.html",
        "JSONLD": "",
        "EDITION_DATE": "",
        "MIGA": f'<a href="/">Portada</a> › <span aria-current="page">{esc(TITULO_404)}</span>',
        "KICKER": "Error 404",
        "HEADLINE": esc(TITULO_404),
        "STANDFIRST": "Esta dirección no existe en La Tercera Cámara. Puede que se haya escrito mal "
                      "o que la página haya cambiado de sitio.",
        "FICHA": "",
        "CUERPO": CUERPO_404,
        "FUENTE": "",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
