"""Portada: puerta de entrada a lo que la gente busca.

Módulo determinista que genera los bloques principales de la portada:
- Puerta de entrada (frase corta, buscador interno y accesos directos).
- Tres cifras clave (reutilizando cifras_clave.py).
- Lista estática «Ahora en el BOE» (sustituye a la cinta animada).
- Bloque curado «Lo más consultado» con filtrado por fecha de caducidad.
- Navegación compacta de ediciones (Hoy · Ayer · Archivo).
- Bloques compactos de «El BOE de hoy» para la portada.

Reglas:
- 100 % determinista, sin LLM, sin red en build y sin cálculos inventados.
- Sin tarjetas ni subrayados.
- «Lo que te cambia» se construye a partir de temas.py cuando el módulo está
  presente (interacción directa con #149): nunca pinta enlaces rotos.
"""

from __future__ import annotations

import datetime as dt
import html as html_mod
import json
import pathlib

from cifras_clave import cifras_clave

RAIZ = pathlib.Path(__file__).resolve().parent
CURATED_DESTACADOS = RAIZ / "curated" / "portada_destacados.json"
URL_RD_CONVOCATORIA = "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-20742"
MAX_DESTACADOS = 6
MAX_AHORA_BOE = 3


def _esc(s) -> str:
    return html_mod.escape(str(s or ""), quote=False)


def _attr(s) -> str:
    return html_mod.escape(str(s or ""), quote=True)


def _fecha_iso(hoy: str | dt.date | None = None) -> str:
    if isinstance(hoy, dt.date):
        return hoy.isoformat()
    if isinstance(hoy, str) and len(hoy.strip()) >= 10:
        return hoy.strip()[:10]
    return dt.date.today().isoformat()


def cargar_destacados(
    hoy: str | dt.date | None = None,
    ruta: pathlib.Path | None = None,
) -> list[dict]:
    """Devuelve las entradas vigentes (caduca >= hoy) de portada_destacados.json."""
    fichero = ruta or CURATED_DESTACADOS
    if not fichero.exists():
        return []
    try:
        datos = json.loads(fichero.read_text(encoding="utf-8"))
    except Exception:                                         # noqa: BLE001
        return []
    entradas = datos.get("entradas") if isinstance(datos, dict) else []
    if not isinstance(entradas, list):
        return []
    ref = _fecha_iso(hoy)
    vigentes = []
    for e in entradas:
        if not isinstance(e, dict):
            continue
        titulo = str(e.get("titulo") or "").strip()
        href = str(e.get("href") or "").strip()
        caduca = str(e.get("caduca") or "").strip()[:10]
        if not (titulo and href and len(caduca) == 10):
            continue
        if caduca < ref:
            continue
        vigentes.append({
            "titulo": titulo,
            "href": href,
            "descripcion": str(e.get("descripcion") or "").strip(),
            "caduca": caduca,
        })
        if len(vigentes) >= MAX_DESTACADOS:
            break
    return vigentes


def temas_disponibles(
    raiz: pathlib.Path | None = None,
    carpeta_temas: pathlib.Path | None = None,
    comprobar_fichero: bool = False,
) -> list[dict]:
    """Guías temáticas disponibles para el bloque «Lo que te cambia».

    Consulta temas.cargar_temas() si el módulo existe (#149). Si comprobar_fichero
    es True, exige además que exista el index.html generado en raiz.
    """
    try:
        import temas as _temas
    except ImportError:
        return []
    try:
        lista = _temas.cargar_temas(carpeta_temas)
    except Exception:                                         # noqa: BLE001
        return []
    base = raiz or RAIZ
    salida = []
    for t in lista or []:
        if not isinstance(t, dict):
            continue
        ruta = str(t.get("ruta") or "").strip()
        if not ruta:
            continue
        href = "/" + ruta.lstrip("/")
        if not href.endswith("/") and not href.endswith(".html"):
            href += "/"
        if comprobar_fichero:
            rel = href.lstrip("/")
            destino = base / (rel + "index.html" if rel.endswith("/") else rel)
            if not destino.exists():
                continue
        etiqueta = str(t.get("titulo_corto") or t.get("h1") or t.get("titulo") or "").strip()
        if not etiqueta:
            continue
        salida.append({"etiqueta": etiqueta, "href": href, "slug": str(t.get("slug") or "")})
    return salida


def render_puerta_entrada(
    temas_lista: list[dict] | None = None,
) -> str:
    """Bloque superior de la portada: qué es la web, buscador y accesos directos."""
    lista_temas = temas_disponibles() if temas_lista is None else temas_lista
    if lista_temas:
        enlaces_temas = " · ".join(
            f'<a href="{_attr(t["href"])}">{_esc(t["etiqueta"])}</a>'
            for t in lista_temas
        )
        bloque_temas = (
            '<li><span class="pa-k">Lo que te cambia</span>'
            f'<span class="pa-v">{enlaces_temas}</span></li>'
        )
    else:
        bloque_temas = (
            '<li><span class="pa-k">Lo que te cambia</span>'
            '<span class="pa-v pa-prox">Guías por tema en preparación</span></li>'
        )

    return (
        '<section class="portada-entrada" aria-label="Accesos principales">'
        '<p class="portada-intro">Qué publica el BOE y qué hacen las Cortes, '
        'en lenguaje claro y con enlace al documento oficial.</p>'
        '<form class="portada-buscar" action="/buscar/" method="get" role="search">'
        '<label class="sr-only" for="portada-q">Buscar en La Tercera Cámara</label>'
        '<input id="portada-q" type="search" name="q" autocomplete="off" '
        'placeholder="Buscar normas, oposiciones…">'
        '<button type="submit">Buscar</button>'
        '</form>'
        '<nav class="portada-accesos" aria-label="Secciones principales">'
        '<ul class="pa-lista">'
        '<li><span class="pa-k"><a href="/empleo/">Empleo público</a></span>'
        '<span class="pa-v"><a href="/empleo/">Convocatorias</a> · '
        '<a href="/empleo/grupo-a1.html">Oposiciones</a> · '
        '<a href="/empleo/sueldos-funcionarios.html">Sueldos</a></span></li>'
        + bloque_temas
        + '<li><span class="pa-k"><a href="/investidura/">Cortes</a></span>'
        '<span class="pa-v"><a href="/investidura/">Investidura y Gobierno en funciones</a> · '
        '<a href="/elecciones/2026/">Elecciones 29-N</a> · '
        '<a href="/diputados/">Diputados por provincia</a></span></li>'
        '<li><span class="pa-k"><a href="#h-boe">El BOE de hoy</a></span>'
        '<span class="pa-v"><a href="#h-boe">Resumen diario</a> · '
        '<a href="/normas/">Normas</a> · '
        '<a href="/ediciones/">Archivo</a></span></li>'
        '</ul>'
        '</nav>'
        '</section>'
    )


# Fuentes que cuentan únicamente datos de una sola edición diaria del BOE.
FUENTES_CIFRAS_DIARIAS = frozenset({
    "boe.stories",
    "empleo.convocatorias_del_dia",
    "nombramientos.del_dia",
    "cortes.feed",
})


def items_cifras_portada(
    day0: dict,
    empleo_hoy: int = 0,
    fecha_corta: str = "",
    escanos: int = 350,
    nombramientos_hoy: int = 0,
) -> list[dict]:
    """Cifras clave con su origen («fuente»). Cada etiqueta corresponde a ese origen.

    Si el día no tiene convocatorias de empleo, se omite esa cifra y se muestra
    otra de la misma edición: nombramientos y ceses o, si no hay, piezas de las
    Cortes. Nunca se usa un total acumulado.
    """
    day0 = day0 if isinstance(day0, dict) else {}
    boe = day0.get("boe") or {}
    stories = boe.get("stories") or []
    num_boe = str(boe.get("numero") or "").strip()
    url_boe = str(boe.get("sourceUrl") or "").strip()
    nota_boe = f"BOE núm. {num_boe}" if num_boe else "Sumario del BOE"
    fecha_boe = str(boe.get("fechaISO") or "")[:10]
    fecha_edicion = str(day0.get("id") or "")[:10]
    # Si el sumario leído es de un BOE anterior al de la edición, no se dice «hoy».
    otro_dia = bool(fecha_boe and fecha_edicion and fecha_boe != fecha_edicion)

    def diaria(valor: int, base: str, fuente: str, nota: str = nota_boe) -> dict:
        item = {
            "valor": str(valor),
            "etiqueta": base if otro_dia else f"{base} hoy",
            "nota": nota,
            "fuente": fuente,
        }
        if url_boe:
            item["url"] = url_boe
        return item

    items: list[dict] = []
    if stories:
        items.append(diaria(len(stories), "Disposiciones desarrolladas", "boe.stories"))

    cortes = (day0.get("cortes") or {}).get("feed") or []
    if empleo_hoy > 0:
        nota_emp = f"BOE del {fecha_corta}" if fecha_corta else ("Sumario del BOE" if otro_dia else "BOE de hoy")
        items.append(diaria(empleo_hoy, "Convocatorias de empleo",
                            "empleo.convocatorias_del_dia", nota_emp))
    elif nombramientos_hoy > 0:
        items.append(diaria(nombramientos_hoy, "Nombramientos y ceses", "nombramientos.del_dia"))
    elif cortes:
        item = diaria(len(cortes), "Piezas de las Cortes", "cortes.feed", "Congreso de los Diputados")
        item.pop("url", None)
        items.append(item)

    if escanos > 0:
        items.append({
            "valor": str(escanos),
            "etiqueta": "Escaños en el Congreso",
            "nota": "BOE-A-2026-20742",
            "url": URL_RD_CONVOCATORIA,
            "fuente": "BOE-A-2026-20742",
        })

    return items[:3]


def render_cifras_portada(
    day0: dict,
    empleo_hoy: int = 0,
    fecha_corta: str = "",
    escanos: int = 350,
    nombramientos_hoy: int = 0,
) -> str:
    """Hasta tres cifras clave reales y deterministas usando cifras_clave.py."""
    items = items_cifras_portada(day0, empleo_hoy=empleo_hoy, fecha_corta=fecha_corta,
                                 escanos=escanos, nombramientos_hoy=nombramientos_hoy)
    return cifras_clave(items, etiqueta_lista="Cifras del día")


def render_ahora_boe(
    day0: dict,
    permalink: str,
    ancla_fn=None,
) -> str:
    """Lista estática «Ahora en el BOE» con hasta 3 titulares completos.

    Sustituye a la cinta animada (.ticker) para evitar cortes de texto,
    movimiento continuo y problemas de contraste en modo oscuro.
    """
    stories = ((day0.get("boe") or {}).get("stories") or []) if isinstance(day0, dict) else []
    items = []
    for i, s in enumerate(stories[:MAX_AHORA_BOE]):
        tit = str(s.get("headline") or "").strip()
        if not tit:
            continue
        ref = str(s.get("ref") or "").strip()
        if ref:
            href = f"/normas/{ref}.html"
        elif ancla_fn is not None:
            href = f"{permalink}#{ancla_fn(s, i)}"
        else:
            href = permalink
        items.append(f'<li><a href="{_attr(href)}">{_esc(tit)}</a></li>')
    if not items:
        return ""
    return (
        '<section class="ahora-boe" aria-labelledby="h-ahora">'
        '<h2 id="h-ahora" class="ahora-t">Ahora en el BOE</h2>'
        f'<ul class="ahora-l">{"".join(items)}</ul>'
        '</section>'
    )


def render_destacados(
    hoy: str | dt.date | None = None,
    ruta: pathlib.Path | None = None,
) -> str:
    """Bloque «Lo más consultado» a partir de curated/portada_destacados.json."""
    vigentes = cargar_destacados(hoy=hoy, ruta=ruta)
    if not vigentes:
        return ""
    lis = []
    for e in vigentes:
        desc = f'<span class="pd-d">{_esc(e["descripcion"])}</span>' if e["descripcion"] else ""
        lis.append(
            f'<li><a href="{_attr(e["href"])}">'
            f'<span class="pd-t">{_esc(e["titulo"])}</span>{desc}</a></li>'
        )
    return (
        '<section class="portada-destacados" aria-labelledby="h-destacados">'
        '<h2 id="h-destacados" class="pd-h">Lo más consultado</h2>'
        f'<ul class="pd-l">{"".join(lis)}</ul>'
        '</section>'
    )


def render_daystrip_compacto(dias: list[dict], current_id: str) -> str:
    """Navegación compacta de ediciones: Hoy · Ayer · Archivo."""
    out = ['<a class="daypill" href="./" aria-current="page">Hoy</a>']
    ayer = next((d for d in dias if d.get("id") and d["id"] != current_id), None)
    if ayer:
        et = str(ayer.get("label") or "Ayer").strip()
        out.append(f'<a class="daypill" href="ediciones/{_attr(ayer["id"])}.html">Ayer ({_esc(et)})</a>')
    out.append('<a class="daypill archivo" href="ediciones/">Archivo</a>')
    return "".join(out)


def render_boe_destacados_portada(
    day: dict,
    permalink: str,
    *,
    cat_label: dict,
    una_linea_fn,
    ancla_fn,
) -> str:
    """Lista compacta de las 3 piezas secundarias del BOE en portada (sin tarjetas)."""
    stories = (day.get("boe", {}) or {}).get("stories") or []
    lead = next((x for x in stories if x.get("size") == "lead"), stories[0] if stories else None)
    resto = [(i, x) for i, x in enumerate(stories) if x is not lead]
    destacados = [(i, x) for i, x in resto if x.get("size") == "md"][:3]
    if not destacados:
        destacados = resto[:3]
    if not destacados:
        return ""
    lis = []
    for i, s in destacados:
        cat = s.get("cat") or "otros"
        et = cat_label.get(cat, "Varios")
        linea = una_linea_fn(s, 110)
        sub = f'<span class="blp-s">{_esc(linea)}</span>' if linea else ""
        ref = str(s.get("ref") or "").strip()
        href = f"/normas/{ref}.html" if ref else f"{permalink}#{ancla_fn(s, i)}"
        lis.append(
            f'<li><a href="{_attr(href)}">'
            f'<span class="blp-k">{_esc(et)}</span>'
            f'<span class="blp-t">{_esc(s.get("headline"))}</span>'
            f'{sub}</a></li>'
        )
    return f'<ul class="boe-lista-portada">{"".join(lis)}</ul>'


def render_nombramientos_portada(day: dict, permalink: str, regs: list) -> str:
    """Resumen en una línea de nombramientos del día, enlazando a la edición completa."""
    n = len(regs or [])
    if n <= 0:
        return ""
    etiqueta = "1 nombramiento o cese" if n == 1 else f"{n} nombramientos y ceses"
    return (
        f'<p class="nomb-portada"><b>{etiqueta}</b> en el BOE de hoy. '
        f'<a href="{_attr(permalink)}#nombramientos">Ver lista en la edición completa</a></p>'
    )
