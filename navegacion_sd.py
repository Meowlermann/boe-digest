"""Cabecera, navegación superior, barra inferior móvil y pie «Sala y diario».

Módulo determinista (fase 2 del rediseño, pulido en fase 3):
- HTML inicial completo sin JavaScript, con enlaces <a> reales.
- Estado activo marcado con aria-current="page" en cabecera y barra inferior.
- Símbolo SVG optimizado del prototipo (assets/marca-sd.svg) e iconos de menú,
  lupa e «i».
- Sin dependencias externas, sin target="_blank" y sin subrayados en navegación.
"""

from __future__ import annotations

import html as html_mod

SECCIONES_CABECERA: tuple[tuple[str, str, str, str | None], ...] = (
    ("portada", "/", "Portada", None),
    ("hemiciclo", "/diputados/", "Hemiciclo", "sd-plano"),
    ("votaciones", "/votaciones/", "Votaciones", "sd-voto"),
    ("boe", "/ediciones/", "BOE", "sd-libro"),
    ("empleo", "/empleo/", "Empleo", "sd-maletin"),
)

SECCIONES_TABBAR: tuple[tuple[str, str, str, str], ...] = (
    ("portada", "Hoy", "/", "sd-libro"),
    ("empleo", "Empleo", "/empleo/", "sd-maletin"),
    ("hemiciclo", "Hemiciclo", "/diputados/", "sd-plano"),
    ("buscar", "Buscar", "/buscar/", "sd-lupa"),
    ("mas", "Más", "/mapa/", "sd-mas"),
)

ENLACES_PIE_PRINCIPALES: tuple[tuple[str, str], ...] = (
    ("Buscador", "/buscar/"),
    ("Archivo de ediciones", "/ediciones/"),
    ("Normas", "/normas/"),
    ("Materias", "/temas/"),
    ("Plazos", "/plazos/"),
    ("Empleo público", "/empleo/"),
    ("Diputados", "/diputados/"),
    ("Votaciones", "/votaciones/"),
    ("Mapa del sitio", "/mapa/"),
    ("Sitemaps", "/sitemap.xml"),
)

ENLACES_PIE_SECCIONES: tuple[tuple[str, str], ...] = tuple(
    (href, etiqueta) for etiqueta, href in ENLACES_PIE_PRINCIPALES
)

ENLACES_PIE_LEGALES: tuple[tuple[str, str], ...] = (
    ("/privacidad.html", "Privacidad"),
    ("/aviso-legal.html", "Aviso legal"),
    ("/correcciones/", "Correcciones"),
    ("/seguir/", "Seguir con RSS"),
)

SIMBOLO_MARCA_SVG = (
    '<svg class="sd-logo-ico" viewBox="0 0 46 42" width="34" height="31" aria-hidden="true">'
    '<use href="#sd-marca"/>'
    "</svg>"
)

SPRITE_ICONOS_SVG = (
    '<svg class="sd-iconos" aria-hidden="true" width="0" height="0" focusable="false">'
    '<symbol id="sd-marca" viewBox="0 0 46 42">'
    '<path fill="currentColor" d="M23 2C14 2 6.5 6 2 12L23 22L44 12C39.5 6 32 2 23 2Z"/>'
    '<path fill="currentColor" d="M2 18L23 28L44 18V23L23 33L2 23Z"/>'
    '<path fill="currentColor" d="M2 27L23 37L44 27V32L23 42L2 32Z"/>'
    "</symbol>"
    '<symbol id="sd-plano" viewBox="0 0 24 24">'
    '<path d="M3 18a9 9 0 0 1 18 0Z"/>'
    '<path d="M7 18a5 5 0 0 1 10 0"/>'
    '<path d="M12 9v4M6.5 11.5l2.5 2.5M17.5 11.5L15 14"/>'
    "</symbol>"
    '<symbol id="sd-voto" viewBox="0 0 24 24">'
    '<path d="M4 13h16v6H4z"/>'
    '<path d="M7 13l4-8 6 3-2.5 5"/>'
    '<path d="M8 16h8"/>'
    "</symbol>"
    '<symbol id="sd-libro" viewBox="0 0 24 24">'
    '<path d="M5 4h14v16H5z"/>'
    '<path d="M9 8h6M9 12h6M9 16h4"/>'
    "</symbol>"
    '<symbol id="sd-maletin" viewBox="0 0 24 24">'
    '<rect x="3" y="7" width="18" height="13" rx="1"/>'
    '<path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 12h18"/>'
    "</symbol>"
    '<symbol id="sd-lupa" viewBox="0 0 24 24">'
    '<circle cx="11" cy="11" r="6.5"/>'
    '<path d="M16 16l4.5 4.5"/>'
    "</symbol>"
    '<symbol id="sd-info" viewBox="0 0 24 24">'
    '<circle cx="12" cy="12" r="9"/>'
    '<path d="M12 10.5v5.5M12 7.5h.01"/>'
    "</symbol>"
    '<symbol id="sd-mas" viewBox="0 0 24 24">'
    '<path d="M4 7h16M4 12h16M4 17h16"/>'
    "</symbol>"
    "</svg>"
)


def _esc(texto: str) -> str:
    return html_mod.escape(str(texto or ""), quote=False)


def _attr(texto: str) -> str:
    return html_mod.escape(str(texto or ""), quote=True)


def seccion_activa_de(ruta: str) -> str:
    """Devuelve la clave de sección activa a partir de una ruta interna."""
    r = "/" + str(ruta or "").strip().lstrip("/")
    if r in ("", "/", "/index.html"):
        return "portada"
    if r.startswith("/diputados"):
        return "hemiciclo"
    if r.startswith("/votaciones") or r.startswith("/sesiones"):
        return "votaciones"
    if r.startswith("/ediciones") or r.startswith("/normas") or r.startswith("/plazos"):
        return "boe"
    if r.startswith("/empleo"):
        return "empleo"
    if r.startswith("/buscar"):
        return "buscar"
    return "mas"


def _icono(simbolo_id: str) -> str:
    return (
        f'<svg class="sd-ico" width="19" height="19" aria-hidden="true">'
        f'<use href="#{_attr(simbolo_id)}"/></svg>'
    )


def render_cabecera_sd(activa: str = "portada", *, incluir_sprite: bool = True) -> str:
    """Cabecera «Sala y diario» fiel al prototipo, utilizable sin JavaScript."""
    enlaces = []
    for clave, href, etiqueta, ico in SECCIONES_CABECERA:
        cur = ' aria-current="page"' if clave == activa else ""
        icono_html = _icono(ico) if ico else ""
        enlaces.append(
            f'<a href="{_attr(href)}"{cur}>{icono_html}<span>{_esc(etiqueta)}</span></a>'
        )

    buscar_cur = ' aria-current="page"' if activa == "buscar" else ""
    sprite = SPRITE_ICONOS_SVG if incluir_sprite else ""
    return (
        f'{sprite}'
        '<a class="sd-saltar" href="#contenido">Ir al contenido</a>'
        '<header class="sd-cabecera">'
        '<div class="sd-cab-in">'
        '<div class="sd-cab-fila">'
        f'<a class="sd-logo" href="/" aria-label="La Tercera Cámara, portada">'
        f'{SIMBOLO_MARCA_SVG}<span>La Tercera Cámara</span></a>'
        '<div class="sd-utilidad">'
        f'<a class="sd-util-buscar" href="/buscar/" aria-label="Buscar en el sitio"{buscar_cur}>'
        f'{_icono("sd-lupa")}<span class="sd-util-txt">Buscar</span>'
        '<kbd class="sd-kbd" aria-hidden="true">/</kbd></a>'
        f'<a class="sd-util-info" href="/aviso-legal.html" aria-label="Acerca de La Tercera Cámara y aviso legal">'
        f'{_icono("sd-info")}</a>'
        '</div>'
        '</div>'
        '<div class="sd-nav-wrap">'
        f'<nav class="sd-nav" aria-label="Secciones principales">{"".join(enlaces)}</nav>'
        '</div>'
        '</div>'
        '</header>'
    )


def render_barra_movil_sd(activa: str = "portada") -> str:
    """Barra inferior fija en móvil (< 768 px) con estado activo sin JavaScript."""
    destino = activa if activa in {"portada", "empleo", "hemiciclo", "buscar", "mas"} else "mas"
    if activa in {"votaciones", "boe"}:
        destino = "mas"
    enlaces = []
    for clave, etiqueta, href, ico in SECCIONES_TABBAR:
        cur = ' aria-current="page"' if clave == destino else ""
        enlaces.append(
            f'<a href="{_attr(href)}"{cur}>{_icono(ico)}<span>{_esc(etiqueta)}</span></a>'
        )
    return f'<nav class="sd-tabbar" aria-label="Accesos rápidos">{"".join(enlaces)}</nav>'


def render_pie_sd(pie_materias_html: str = "") -> str:
    """Pie editorial «Sala y diario» sin separadores al final de fila en móvil."""
    principales = "".join(
        f'<a href="{_attr(href)}">{_esc(etiqueta)}</a>'
        for etiqueta, href in ENLACES_PIE_PRINCIPALES
    )
    legales = "".join(
        f'<a href="{_attr(href)}">{_esc(etiqueta)}</a>'
        for href, etiqueta in ENLACES_PIE_LEGALES
    )
    materias = (
        f'<div class="sd-pie-materias">{pie_materias_html}</div>'
        if pie_materias_html
        else ""
    )
    return (
        '<footer class="sd-pie">'
        '<div class="sd-pie-in">'
        '<p class="sd-pie-marca">La Tercera Cámara — el BOE y el Congreso bajo control ciudadano.</p>'
        '<p class="sd-pie-ia">Titulares y entradillas redactados con IA a partir del BOE; el texto oficial está enlazado.</p>'
        '<p class="sd-pie-fuentes sd-prosa">'
        'Basado en datos de la <a href="https://www.boe.es" rel="noopener">Agencia Estatal Boletín Oficial del Estado</a> '
        'y del <a href="https://www.congreso.es" rel="noopener">Congreso de los Diputados</a>. '
        'Medio no oficial; condiciones de reutilización en el <a href="/aviso-legal.html">aviso legal</a>.'
        '</p>'
        f'<nav class="sd-pie-nav" aria-label="Secciones del sitio">{principales}</nav>'
        f'{materias}'
        f'<nav class="sd-pie-legal" aria-label="Información legal">{legales}</nav>'
        '</div>'
        '</footer>'
    )
