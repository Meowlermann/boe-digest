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


def fecha_corta_cabecera(iso: str) -> str:
    """Fecha breve para la cabecera móvil: «30 dic 2026»."""
    try:
        d = dt.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso or "")
    meses = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
    return f"{d.day} {meses[d.month-1]} {d.year}"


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
        titular = str(t.get("headline") or "").strip()
        etiq_tema = titular.split(":", 1)[0].strip() if ":" in titular else titular
        etiqueta = str(t.get("titulo_corto") or t.get("h1") or t.get("titulo")
                       or etiq_tema or t.get("miga") or "").strip()
        if not etiqueta:
            continue
        salida.append({"etiqueta": etiqueta, "href": href, "slug": str(t.get("slug") or "")})
    return salida


def _acceso(href: str, titulo: str, descripcion: str) -> str:
    return (
        f'<li><a class="pa-enlace" href="{_attr(href)}">'
        f'<span class="pa-k">{_esc(titulo)}</span>'
        '<span class="pa-flecha" aria-hidden="true">→</span>'
        f'<span class="pa-d">{_esc(descripcion)}</span></a></li>'
    )


def render_puerta_entrada(
    temas_lista: list[dict] | None = None,
) -> str:
    """Titular, buscador y accesos principales; cada acceso es un enlace completo."""
    lista_temas = temas_disponibles() if temas_lista is None else temas_lista
    accesos = [_acceso("/empleo/", "Empleo público", "Oposiciones, plazas y sueldos")]
    if lista_temas:
        primero = lista_temas[0]
        accesos.append(_acceso(primero["href"], primero["etiqueta"], "Lo que te cambia"))
    accesos.append(_acceso("/investidura/", "Cortes", "Investidura y Gobierno en funciones"))
    accesos.append(_acceso("#h-boe", "El BOE de hoy", "Las disposiciones que publica el Estado"))

    secundarios = [
        ("/empleo/sueldos-funcionarios.html", "Sueldos de funcionarios"),
        ("/elecciones/2026/", "Elecciones 29-N"),
        ("/diputados/", "Diputados por provincia"),
        ("/normas/", "Normas"),
        ("/ediciones/", "Archivo del BOE"),
    ]
    for t in lista_temas[1:]:
        secundarios.append((t["href"], t["etiqueta"]))

    return (
        '<div class="portada-presentacion">'
        '<h2 class="portada-intro">El BOE y las Cortes, explicados en claro</h2>'
        '<p class="portada-sub">Qué publica el Estado y qué hace el Parlamento, '
        'siempre con enlace al documento oficial.</p>'
        '<form class="portada-buscar" action="/buscar/" method="get" role="search">'
        '<label class="sr-only" for="portada-q">Buscar en La Tercera Cámara</label>'
        '<input id="portada-q" type="search" name="q" autocomplete="off" '
        'placeholder="Buscar normas u oposiciones…">'
        '<button type="submit">Buscar</button>'
        '</form>'
        '</div>'
        '<nav class="portada-accesos" aria-label="Secciones principales">'
        f'<ul class="pa-lista" data-n="{len(accesos)}">{"".join(accesos)}</ul>'
        '</nav>'
        '<nav class="portada-secundarios" aria-label="Más accesos">'
        + "".join(f'<a href="{_attr(h)}">{_esc(t)}</a>' for h, t in secundarios)
        + '</nav>'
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
        items.append(diaria(len(stories), "Piezas del BOE", "boe.stories"))

    cortes = (day0.get("cortes") or {}).get("feed") or []
    if empleo_hoy > 0:
        nota_emp = f"BOE del {fecha_corta}" if fecha_corta else ("Sumario del BOE" if otro_dia else "BOE de hoy")
        items.append(diaria(empleo_hoy, "Convocatorias",
                            "empleo.convocatorias_del_dia", nota_emp))
    elif nombramientos_hoy > 0:
        items.append(diaria(nombramientos_hoy, "Nombramientos y ceses", "nombramientos.del_dia"))
    elif cortes:
        item = diaria(len(cortes), "Piezas de Cortes", "cortes.feed", "Congreso de los Diputados")
        item.pop("url", None)
        items.append(item)

    if escanos > 0:
        items.append({
            "valor": str(escanos),
            "etiqueta": "Escaños del Congreso",
            "nota": "BOE-A-2026-20742",
            "url": URL_RD_CONVOCATORIA,
            "fuente": "BOE-A-2026-20742",
        })

    return items[:3]


ACCIONES_CIFRAS = {
    "boe.stories": ("Ver normas", "/normas/"),
    "empleo.convocatorias_del_dia": ("Ver convocatorias", "/empleo/"),
    "nombramientos.del_dia": ("Ver nombramientos", "/personas/"),
    "cortes.feed": ("Ver las Cortes", "#h-cortes"),
    "BOE-A-2026-20742": ("Ver diputados", "/diputados/"),
}


def render_cifras_portada(
    day0: dict,
    empleo_hoy: int = 0,
    fecha_corta: str = "",
    escanos: int = 350,
    nombramientos_hoy: int = 0,
) -> str:
    """Cifras de la portada con el componente compartido y enlaces internos propios."""
    items = items_cifras_portada(day0, empleo_hoy=empleo_hoy, fecha_corta=fecha_corta,
                                 escanos=escanos, nombramientos_hoy=nombramientos_hoy)
    if not items:
        return ""
    visibles = []
    fuentes = []
    vistos = set()
    for x in items:
        accion, destino = ACCIONES_CIFRAS[x["fuente"]]
        v = {k: x[k] for k in ("valor", "etiqueta", "fuente") if k in x}
        # El componente compartido abre sus enlaces en otra pestaña: la acción
        # interna se inserta después, solo en este envoltorio de la portada.
        v["nota"] = accion
        visibles.append(v)
        url = x.get("url") or ""
        nota = str(x.get("nota") or "")
        if x["fuente"] == "BOE-A-2026-20742":
            nota = "Real Decreto 806/2026"
        elif x["fuente"] == "cortes.feed":
            nota = "Congreso de los Diputados"
        else:
            boe = (day0.get("boe") or {})
            nota = f'BOE núm. {boe["numero"]}' if boe.get("numero") else "Sumario del BOE"
        clave = (nota, url)
        if clave not in vistos:
            vistos.add(clave)
            if url:
                fuentes.append(f'<a class="portada-ref" href="{_attr(url)}" target="_blank" rel="noopener">{_esc(nota)}</a>')
            else:
                fuentes.append(f'<span class="portada-ref">{_esc(nota)}</span>')
    html = cifras_clave(visibles, etiqueta_lista="Cifras del día")
    for x in items:
        accion, destino = ACCIONES_CIFRAS[x["fuente"]]
        viejo = f'<span class="cifra-nota">{_esc(accion)}</span>'
        nuevo = (f'<span class="cifra-nota"><a href="{_attr(destino)}">{_esc(accion)}'
                 '&nbsp;→</a></span>')
        html = html.replace(viejo, nuevo, 1)
    clase = "portada-cifras"
    if len(items) == 3 and items[1].get("fuente") == "nombramientos.del_dia":
        clase += " portada-cifras-nombramientos"
    return (f'<div class="{clase}">' + html
            + '<p class="portada-fuentes">Fuentes: ' + " · ".join(fuentes) + '</p></div>')


def _claves_noticia(s: dict) -> set[str]:
    """Identifica una pieza aunque sus bloques la enlacen por rutas distintas."""
    claves = set()
    ref = str(s.get("ref") or "").strip()
    tit = " ".join(str(s.get("headline") or "").split()).casefold()
    if ref:
        claves.add("ref:" + ref)
    if tit:
        claves.add("titular:" + tit)
    return claves


def repartir_noticias(day: dict) -> tuple[list[tuple[int, dict]], list[tuple[int, dict]]]:
    """Reparte las piezas sin repetir: hasta 3 en «Ahora en el BOE» (la principal
    primero) y hasta 2 distintas en «El BOE de hoy». Conserva el índice original."""
    stories = ((day.get("boe") or {}).get("stories") or []) if isinstance(day, dict) else []
    orden = list(enumerate(stories))
    lead = next(((i, s) for i, s in orden if s.get("size") == "lead"), None)
    if lead is not None:
        orden = [lead] + [(i, s) for i, s in orden if i != lead[0]]
    vistos: set[str] = set()
    unicas = []
    for i, s in orden:
        if not str(s.get("headline") or "").strip():
            continue
        claves = _claves_noticia(s)
        if claves & vistos:
            vistos.update(claves)
            continue
        vistos.update(claves)
        unicas.append((i, s))
    return unicas[:MAX_AHORA_BOE], unicas[MAX_AHORA_BOE:MAX_AHORA_BOE + 2]


def enlace_noticia(s: dict, i: int, permalink: str, ancla_fn=None) -> str:
    ref = str(s.get("ref") or "").strip()
    if ref:
        return f"/normas/{ref}.html"
    if ancla_fn is not None:
        return f"{permalink}#{ancla_fn(s, i)}"
    return permalink


def render_ahora_boe(
    day0: dict,
    permalink: str,
    ancla_fn=None,
    resumen_fn=None,
    marca_fn=None,
) -> str:
    """Lista estática «Ahora en el BOE»: un titular principal con su resumen ya
    existente y hasta 2 titulares más. No genera texto nuevo."""
    entrada, _ = repartir_noticias(day0)
    items = []
    for i, s in entrada:
        tit = str(s.get("headline") or "").strip()
        href = enlace_noticia(s, i, permalink, ancla_fn)
        extra = ""
        if not items and resumen_fn is not None:
            resumen = str(resumen_fn(s, 190) or s.get("standfirst") or "").strip()
            if resumen:
                extra += f'<p class="ahora-resumen">{_esc(resumen)}</p>'
        if marca_fn is not None and s.get("redaccion_ia"):
            marca = marca_fn(s)
            if marca:
                extra += f'<p class="ahora-ia">{marca}</p>'
        clase = "ahora-principal" if not items else "ahora-secundaria"
        items.append(f'<li class="{clase}"><a href="{_attr(href)}">{_esc(tit)}</a>{extra}</li>')
        if len(items) >= MAX_AHORA_BOE:
            break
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
    """Hasta 2 piezas de «El BOE de hoy» distintas de las de la entrada."""
    _, destacados = repartir_noticias(day)
    if not destacados:
        return ""
    lis = []
    for i, s in destacados:
        cat = s.get("cat") or "otros"
        et = cat_label.get(cat, "Varios")
        linea = una_linea_fn(s, 110)
        sub = f'<span class="blp-s">{_esc(linea)}</span>' if linea else ""
        href = enlace_noticia(s, i, permalink, ancla_fn)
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
