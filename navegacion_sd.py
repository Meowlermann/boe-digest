"""Cabecera, navegación, barra inferior móvil y pie del rediseño «Sala y diario» (Fase 2).

Genera HTML inicial completo y determinista, sin JavaScript obligatorio y con
enlaces <a> reales a todas las rutas del sitio:

- Cabecera fiel al prototipo aprobado: símbolo naranja de tres láminas, cinco
  accesos con sus iconos (Portada, Hemiciclo, Votaciones, BOE, Empleo), acceso
  directo a Buscar (con <kbd>/</kbd> en escritorio y lupa en móvil) e «i» de
  información del proyecto.
- Sección activa marcada en el HTML inicial con aria-current="page", visible
  también sin JavaScript.
- En móvil, navegación superior en una sola fila desplazable sin desborde de
  página, más la barra inferior fija rediseñada con los cinco destinos clave.
- Pie editorial completo con aviso de IA, fuentes oficiales, secciones y enlaces
  legales.

100 % determinista, sin red, sin LLM y sin dependencias externas.
"""

from __future__ import annotations

import html as _html

# Símbolo oficial del prototipo (tres láminas en #F3501D vía currentColor) e iconos.
_SIMBOLOS_SVG = (
    '<svg aria-hidden="true" class="sd-iconos" xmlns="http://www.w3.org/2000/svg"><defs>'
    '<symbol id="sd-marca" viewBox="0 0 46 42"><g fill="currentColor" stroke="none">'
    '<path d="M1 12Q23 -9 45 12L23 22Z"/>'
    '<path d="M1 17 23 27 45 17v6L23 33 1 23z"/>'
    '<path d="M1 27 23 37 45 27v5l-22 10L1 32z"/>'
    '</g></symbol>'
    '<symbol id="sd-lupa" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 6 6"/></symbol>'
    '<symbol id="sd-info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v.7"/></symbol>'
    '<symbol id="sd-plano" viewBox="0 0 24 24"><path d="M2 18a10 10 0 0 1 20 0H2zm4 0a6 6 0 0 1 12 0M12 8v4m-7-1 3 3m11-3-3 3"/></symbol>'
    '<symbol id="sd-voto" viewBox="0 0 24 24"><path d="m7 6 6-4 5 7-6 4zM6 10H4l-2 5v6h20v-6l-2-5h-1M2 15h20"/></symbol>'
    '<symbol id="sd-libro" viewBox="0 0 24 24"><path d="M4 3h16v18H4zM8 7h8M8 11h8M8 15h4"/></symbol>'
    '<symbol id="sd-maletin" viewBox="0 0 24 24"><path d="M2 7h20v14H2zm6 0V3h8v4M2 12q10 5 20 0m-10 2v3"/></symbol>'
    '<symbol id="sd-lista" viewBox="0 0 24 24"><path d="M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2"/></symbol>'
    '</defs></svg>'
)

# Cinco accesos de la cabecera (enlaces reales, nunca botones ni fragmentos)
SECCIONES_CABECERA: tuple[tuple[str, str, str, str | None], ...] = (
    ("portada", "/", "Portada", None),
    ("hemiciclo", "/diputados/", "Hemiciclo", "sd-plano"),
    ("votaciones", "/votaciones/", "Votaciones", "sd-voto"),
    ("boe", "/ediciones/", "BOE", "sd-libro"),
    ("empleo", "/empleo/", "Empleo", "sd-maletin"),
)

# Cinco accesos de la barra inferior móvil (decisión del responsable, 01-01-2027)
SECCIONES_BARRA_MOVIL: tuple[tuple[str, str, str, str], ...] = (
    ("portada", "/", "Hoy", "sd-libro"),
    ("empleo", "/empleo/", "Empleo", "sd-maletin"),
    ("hemiciclo", "/diputados/", "Hemiciclo", "sd-plano"),
    ("buscar", "/buscar/", "Buscar", "sd-lupa"),
    ("mas", "/mapa/", "Más", "sd-lista"),
)

ENLACES_PIE_SECCIONES: tuple[tuple[str, str], ...] = (
    ("/buscar/", "Buscador"),
    ("/ediciones/", "Archivo de ediciones"),
    ("/normas/", "Normas"),
    ("/temas/", "Materias"),
    ("/plazos/", "Plazos"),
    ("/empleo/", "Empleo público"),
    ("/diputados/", "Diputados"),
    ("/votaciones/", "Votaciones"),
    ("/mapa/", "Mapa del sitio"),
    ("/sitemap.xml", "Sitemaps"),
)

ENLACES_PIE_LEGALES: tuple[tuple[str, str], ...] = (
    ("/privacidad.html", "Privacidad"),
    ("/aviso-legal.html", "Aviso legal"),
    ("/correcciones/", "Correcciones"),
    ("/seguir/", "Seguir con RSS"),
)


def _ico(ident: str, clase: str = "sd-ico") -> str:
    return f'<svg class="{clase}" aria-hidden="true"><use href="#{ident}"/></svg>'


def seccion_activa_de(ruta: str) -> str:
    """Devuelve la clave de sección activa para una ruta pública."""
    r = (ruta or "/").strip()
    if r in ("", "/", "/index.html"):
        return "portada"
    if r.startswith(("/diputados", "/provincias", "/elecciones", "/investidura", "/rankings", "/preguntas", "/sesiones")):
        return "hemiciclo"
    if r.startswith("/votaciones"):
        return "votaciones"
    if r.startswith(("/ediciones", "/normas", "/temas", "/plazos", "/pensiones", "/semana", "/nombramientos", "/personas")):
        return "boe"
    if r.startswith("/empleo"):
        return "empleo"
    if r.startswith("/buscar"):
        return "buscar"
    if r.startswith("/mapa"):
        return "mas"
    return ""


def render_cabecera_sd(activa: str = "portada", incluir_simbolos: bool = True) -> str:
    """Cabecera editorial «Sala y diario» con marca, navegación en una fila y utilidades."""
    enlaces = []
    for clave, href, texto, icono in SECCIONES_CABECERA:
        actual = ' aria-current="page"' if clave == activa else ""
        ico_html = _ico(icono) if icono else ""
        enlaces.append(f'<a href="{href}"{actual}>{ico_html}<span>{_html.escape(texto)}</span></a>')
    buscar_actual = ' aria-current="page"' if activa == "buscar" else ""
    prefijo = _SIMBOLOS_SVG if incluir_simbolos else ""
    return (
        f'{prefijo}'
        '<a class="sd-saltar" href="#contenido">Saltar al contenido</a>'
        '<header class="sd-cabecera">'
        '<div class="sd-cab-in">'
        '<div class="sd-cab-fila">'
        f'<a href="/" class="sd-logo" aria-label="La Tercera Cámara, portada">{_ico("sd-marca", "sd-logo-ico")}<span>La Tercera Cámara</span></a>'
        '<div class="sd-utilidad">'
        f'<a class="sd-util-buscar" href="/buscar/"{buscar_actual} aria-label="Buscar en todo el archivo">'
        f'{_ico("sd-lupa")}<span class="sd-util-txt">Buscar</span><kbd class="sd-kbd" aria-hidden="true">/</kbd></a>'
        f'<a class="sd-util-info" href="/aviso-legal.html" aria-label="Información del proyecto">{_ico("sd-info")}</a>'
        '</div>'
        '</div>'
        f'<nav class="sd-nav" aria-label="Secciones">{"".join(enlaces)}</nav>'
        '</div>'
        '</header>'
    )


def render_barra_movil_sd(activa: str = "portada") -> str:
    """Barra inferior fija para móvil (<= 767 px), con sección activa en el HTML inicial."""
    clave_barra = activa
    if activa in ("votaciones", "boe"):
        clave_barra = "portada"
    enlaces = []
    for clave, href, texto, icono in SECCIONES_BARRA_MOVIL:
        actual = ' aria-current="page"' if clave == clave_barra else ""
        enlaces.append(f'<a href="{href}"{actual}>{_ico(icono)}<span>{_html.escape(texto)}</span></a>')
    return f'<nav class="sd-tabbar" aria-label="Navegación principal">{"".join(enlaces)}</nav>'


def render_pie_sd(enlaces_materias: tuple[tuple[str, str], ...] = ()) -> str:
    """Pie completo con atribución, aviso de IA, secciones y enlaces legales."""
    sep = ' <span class="sd-separador" aria-hidden="true">/</span> '
    secciones = sep.join(f'<a href="{href}">{_html.escape(txt)}</a>' for href, txt in ENLACES_PIE_SECCIONES)
    legales = sep.join(f'<a href="{href}">{_html.escape(txt)}</a>' for href, txt in ENLACES_PIE_LEGALES)
    bloque_mat = ""
    if enlaces_materias:
        mats = sep.join(f'<a href="{href}">{_html.escape(txt)}</a>' for href, txt in enlaces_materias)
        bloque_mat = f'<nav class="sd-pie-enlaces" aria-label="Materias">{mats}</nav>'
    return (
        '<footer class="sd-pie">'
        '<div class="sd-contenedor sd-pie-in">'
        '<div class="sd-pie-colofon">'
        '<p class="sd-pie-marca">La Tercera Cámara <span class="sd-separador" aria-hidden="true">—</span> el BOE y el Congreso bajo control ciudadano.</p>'
        '<p class="sd-pie-ia">Titulares y entradillas redactados con IA a partir del BOE; el texto oficial está enlazado.</p>'
        '<p class="sd-pie-fuentes sd-prosa">Basado en datos de la '
        '<a href="https://www.boe.es" rel="noopener">Agencia Estatal Boletín Oficial del Estado</a> '
        'y del <a href="https://www.congreso.es" rel="noopener">Congreso de los Diputados</a>. '
        'Medio no oficial; condiciones de reutilización en el <a href="/aviso-legal.html">aviso legal</a>.</p>'
        '</div>'
        f'<nav class="sd-pie-enlaces" aria-label="Secciones del sitio">{secciones}</nav>'
        f'{bloque_mat}'
        f'<nav class="sd-pie-enlaces sd-pie-legal" aria-label="Información legal">{legales}</nav>'
        '</div>'
        '</footer>'
    )
