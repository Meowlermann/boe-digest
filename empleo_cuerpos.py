"""Páginas por oposición: un cuerpo, una página en /empleo/<cuerpo>/.

Determinista, sin red y sin LLM. Los textos, requisitos y plazas salen de
curated/empleo_cuerpos.json, con la disposición del BOE y la base o el artículo.
La lista de publicaciones se completa con state/empleo.json. No se calculan
fechas ni plazos: si una publicación trae fecha, es la que ya guarda el estado.
"""

from __future__ import annotations

import json
import pathlib
import unicodedata
import re

import empleo_sueldos

RUTA_CURATED = pathlib.Path(__file__).resolve().parent / "curated" / "empleo_cuerpos.json"
RE_BOE = re.compile(r"^BOE-A-\d{4}-\d+$")

ETIQUETA_TIPO = {
    "oferta": "Oferta de empleo público",
    "convocatoria": "Convocatoria",
    "admitidos": "Listas de admitidos y excluidos",
    "tribunal": "Tribunales y comisiones de selección",
    "resultados": "Aprobados, resultados y adjudicaciones",
    "provision": "Traslados y puestos para personal fijo",
    "otras": "Otros anuncios de empleo público",
}


def cargar(ruta: pathlib.Path | None = None) -> dict:
    return json.loads((ruta or RUTA_CURATED).read_text(encoding="utf-8"))


def ruta_pagina(slug: str) -> str:
    return f"/empleo/{slug}/"


def _boe(ident: str) -> str:
    return f"https://www.boe.es/diario_boe/txt.php?id={ident}"


def cuerpo_de_texto(texto: str, datos: dict | None = None) -> dict | None:
    datos = datos or cargar()
    plano = texto or ""
    hallados = []
    for c in datos["cuerpos"]:
        if any(re.search(p, plano, re.I) for p in c["patrones"]):
            if any(re.search(p, plano, re.I) for p in c.get("excluir") or []):
                continue
            hallados.append(c)
    if len(hallados) != 1:
        return None
    return hallados[0]


def publicaciones(cuerpo: dict, regs: list[dict]) -> list[dict]:
    """Publicaciones del cuerpo: las curadas anteriores al estado, más las del estado."""
    por_id: dict[str, dict] = {}
    for p in cuerpo.get("publicaciones_curadas") or []:
        por_id[p["id"]] = {
            "id": p["id"],
            "titulo": p["titulo"],
            "tipo": p.get("tipo") or "convocatoria",
            "fecha": p.get("fecha") or "",
        }
    for r in regs:
        titulo = r.get("titulo") or ""
        if cuerpo_de_texto(titulo) is None:
            continue
        if cuerpo_de_texto(titulo)["slug"] != cuerpo["slug"]:
            continue
        ident = r.get("id") or ""
        if not RE_BOE.match(ident):
            continue
        por_id[ident] = {
            "id": ident,
            "titulo": titulo,
            "tipo": r.get("tipo") or "otras",
            "fecha": r.get("fecha") or "",
        }
    return sorted(por_id.values(), key=lambda p: (p["fecha"], p["id"]), reverse=True)


RE_ANUNCIO_CONVOCATORIA = re.compile(
    r"\bse convocan?\b|\bconvoca(?:n)?\b|\bpublica la convocatoria\b")
RE_NO_ES_CONVOCATORIA = re.compile(
    r"correccion de errores|desiert|\bmodifica|\bmodifican|\banula|deja sin efecto|"
    r"\bsuspende|\bamplia|\brelacion de\b|\blistas? de\b|\badmitidos\b|\btribunal|"
    r"\bnombra|libre designacion|provision de puestos|concurso especifico|"
    r"concurso de traslados|\btraslados\b|concurso de meritos")
RE_FECHA_TITULO = re.compile(
    r"\b\d{1,2} de (?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|"
    r"setiembre|octubre|noviembre|diciembre) de (\d{4})\b", re.I)


def _plano(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()


def anio_convocatoria(p: dict) -> str:
    """Año literal de la fecha de publicación o, si no consta, de la fecha del título oficial."""
    fecha = str(p.get("fecha") or "")
    m = re.match(r"^(\d{4})-\d{2}-\d{2}", fecha)
    if m:
        return m.group(1)
    m = RE_FECHA_TITULO.search(p.get("titulo") or "")
    if m:
        return m.group(1)
    # «Resolución 160/38243/2026, de 5 de mayo, ...»: el año va en el número.
    m = re.match(r"\s*(?:Resoluci[oó]n|Orden)\s+(?:[A-Z]+/)?\d+(?:/\d+)*/(\d{4})\b", p.get("titulo") or "")
    return m.group(1) if m else ""


def es_convocatoria_ingreso(p: dict) -> bool:
    """Convocatorias que anuncian un proceso de ingreso; no ofertas, listas ni correcciones."""
    if p.get("tipo") != "convocatoria":
        return False
    t = _plano(p.get("titulo") or "")
    return bool(RE_ANUNCIO_CONVOCATORIA.search(t)) and not RE_NO_ES_CONVOCATORIA.search(t)


def _clave_convocatoria(p: dict) -> tuple:
    m = re.fullmatch(r"BOE-A-(\d{4})-(\d+)", p["id"])
    return (p["anio"], int(m.group(1)) if m else 0, int(m.group(2)) if m else 0)


def convocatorias(cuerpo: dict, regs: list[dict]) -> list[dict]:
    salida = []
    for p in publicaciones(cuerpo, regs):
        if not es_convocatoria_ingreso(p):
            continue
        anio = anio_convocatoria(p)
        if anio:
            salida.append({**p, "anio": anio})
    return sorted(salida, key=_clave_convocatoria, reverse=True)


def anio_build(h: dict) -> str:
    m = re.match(r"^(\d{4})-\d{2}-\d{2}", str(h.get("hoy") or ""))
    if not m:
        raise ValueError("Falta la fecha de generación para las páginas por oposición")
    return m.group(1)


def estado_anual(cuerpo: dict, regs: list[dict], anio: str) -> dict:
    lista = [c for c in convocatorias(cuerpo, regs) if c["anio"] <= anio]
    actuales = [c for c in lista if c["anio"] == anio]
    if actuales:
        return {"actual": True, "convocatoria": actuales[0]}
    if lista:
        return {"actual": False, "convocatoria": lista[0]}
    return {"actual": False, "convocatoria": None}


def linea_anual(cuerpo: dict, regs: list[dict], anio: str, esc, attr) -> str:
    e = estado_anual(cuerpo, regs, anio)
    c = e["convocatoria"]
    if not c:
        return ""
    enlace = f'<a href="{attr(_boe(c["id"]))}">{esc(c["id"])}</a>'
    if e["actual"]:
        texto = f'<b>Convocatoria {esc(anio)}:</b> publicada en el BOE ({enlace}).'
    else:
        texto = (f'<b>Convocatoria {esc(anio)}:</b> aún no publicada en el BOE. '
                 f'La última es la de {esc(c["anio"])} ({enlace}).')
    return f'<p class="em-cuerpo-anual">{texto}</p>'


def _fuente(esc, attr, ident: str, donde: str) -> str:
    return (f'<span class="em-cuerpo-fuente">Fuente: <a href="{attr(_boe(ident))}" '
            f'target="_blank" rel="noopener">{esc(ident)}</a>, {esc(donde)}.</span>')


def _cifra(esc, attr, valor: str, ident: str) -> str:
    return (f'<span class="em-cifra" data-fuente="{attr(ident)}">{esc(valor)}</span>')


def bloque_sueldo(cuerpo: dict, esc, attr) -> str:
    s = cuerpo["sueldo"]
    if not s.get("mostrar"):
        return (
            '<section class="em-cuerpo-sec" aria-labelledby="em-c-sueldo">'
            '<h2 id="em-c-sueldo">Sueldo</h2>'
            f'<p>{esc(s["motivo"])}</p>'
            '<p><a href="../sueldos-funcionarios.html">Sueldos oficiales de funcionarios por grupo</a></p>'
            '</section>'
        )
    g = s["grupo"]
    r = empleo_sueldos.resumen_grupo(g)
    nombre = r["nombre"]
    fuente = empleo_sueldos.FUENTE["norma_id"]
    filas = [
        ("Sueldo base anual", f'{r["anual_txt"]} (14 pagas)'),
        ("Sueldo base mensual", r["mensual_txt"]),
        ("Paga extra", f'{r["extra_txt"]} de sueldo base en cada una de las 2 pagas extra'),
        ("Complemento de destino anual",
         f'{r["destino_min_txt"]} – {r["destino_max_txt"]} (niveles {r["nivel_min"]} a {r["nivel_max"]})'),
    ]
    dl = []
    for etq, val in filas:
        # Marca cada cifra visible con la norma de las tablas de 2026.
        marcado = re.sub(
            r"\d[\d.]*(?:,\d+)?",
            lambda m: _cifra(esc, attr, m.group(0), fuente),
            esc(val),
        )
        dl.append(f"<dt>{esc(etq)}</dt><dd>{marcado}</dd>")
    return (
        '<section class="em-cuerpo-sec" aria-labelledby="em-c-sueldo">'
        f'<h2 id="em-c-sueldo">Sueldo oficial del {esc(nombre)} en {r["anio"]}</h2>'
        f'<p>{esc(s["motivo"])} {esc(empleo_sueldos.FUENTE["vigencia"])}. '
        'Son importes brutos de las tablas oficiales de Hacienda.</p>'
        f'<dl class="em-sueldos-dl">{"".join(dl)}</dl>'
        f'<p class="aside-note">{esc(empleo_sueldos.AVISO)} '
        f'<a href="../sueldos-funcionarios.html#grupo-{attr(g.lower())}">Ver el detalle del sueldo del {esc(nombre)}</a>. '
        f'{_fuente(esc, attr, fuente, "Real Decreto-ley 14/2025, tablas oficiales de 2026")}</p>'
        '</section>'
    )


def pagina(h: dict, cuerpo: dict, regs: list[dict], regs_anuales: list[dict] | None = None) -> dict:
    esc, attr = h["esc_html"], h["esc_attr"]
    site = h["site_url"]
    slug = cuerpo["slug"]
    carpeta = pathlib.Path(h["carpeta"]) / slug
    url = f"{site}empleo/{slug}/"
    req = cuerpo["convocatoria_requisitos"]
    anio = anio_build(h)
    historico = regs if regs_anuales is None else regs_anuales
    estado = estado_anual(cuerpo, historico, anio)
    meta = cuerpo["meta"].replace("{anio}", anio)
    partes = ['<div class="em-cuerpo">', linea_anual(cuerpo, historico, anio, esc, attr)]
    partes.append('<section class="em-cuerpo-sec" aria-labelledby="em-c-que"><h2 id="em-c-que">Qué es y qué hace</h2>')
    for p in cuerpo["que_es"]:
        partes.append(f'<p>{esc(p["texto"])} {_fuente(esc, attr, p["fuente"], p["donde"])}</p>')
    partes.append("</section>")

    partes.append('<section class="em-cuerpo-sec" aria-labelledby="em-c-req"><h2 id="em-c-req">Requisitos</h2>')
    partes.append(
        f'<p>{"Requisitos que recoge la última convocatoria publicada en el BOE," if not estado["convocatoria"] or estado["convocatoria"]["id"] == req["id"] else "Requisitos que recoge la convocatoria"} '
        f'<a href="{attr(_boe(req["id"]))}">{esc(req["id"])}</a> ({esc(req["base"])}). '
        f'El texto oficial es el de esa convocatoria.</p>'
    )
    partes.append('<ul class="em-cuerpo-lista">')
    for item in cuerpo["requisitos"]:
        texto_req = re.sub(
                r"\d[\d.]*(?:,\d+)?",
                lambda m: _cifra(esc, attr, m.group(0), item["fuente"]),
                esc(item["texto"]),
            )
        partes.append(
            f'<li>{texto_req} {_fuente(esc, attr, item["fuente"], item["donde"])}</li>'
        )
    partes.append("</ul></section>")

    partes.append('<section class="em-cuerpo-sec" aria-labelledby="em-c-plazas"><h2 id="em-c-plazas">Plazas</h2>')
    partes.append('<dl class="em-cuerpo-dl">')
    for p in cuerpo["plazas"]:
        detalle = ""
        if p.get("detalle"):
            detalle = " " + re.sub(
                r"\d[\d.]*(?:,\d+)?",
                lambda m: _cifra(esc, attr, m.group(0), p["fuente"]),
                esc(p["detalle"]),
            )
        partes.append(
            f'<dt>{esc(p["etiqueta"])}</dt>'
            f'<dd>{_cifra(esc, attr, p["valor"], p["fuente"])}.{detalle} '
            f'{_fuente(esc, attr, p["fuente"], p["donde"])}</dd>'
        )
    partes.append("</dl></section>")

    partes.append(bloque_sueldo(cuerpo, esc, attr))

    pubs = publicaciones(cuerpo, regs)
    partes.append('<section class="em-cuerpo-sec" aria-labelledby="em-c-pub">'
                  '<h2 id="em-c-pub">Publicaciones en el BOE</h2>')
    if pubs:
        partes.append('<ul class="em-cuerpo-lista em-cuerpo-pubs">')
        for p in pubs:
            tipo = ETIQUETA_TIPO.get(p["tipo"], p["tipo"])
            if re.search(r"relaci[oó]n de aspirantes propuestos", p["titulo"], re.I):
                tipo = "Relación de aspirantes propuestos"
            fecha = ""
            if p["fecha"]:
                fecha = f' · <time datetime="{attr(p["fecha"])}">{esc(h["fmt_date_es"](p["fecha"]))}</time>'
            partes.append(
                f'<li><a href="{attr(_boe(p["id"]))}">{esc(p["titulo"])}</a>'
                f'<span class="em-cuerpo-meta">{esc(tipo)} · {esc(p["id"])}{fecha}</span></li>'
            )
        partes.append("</ul>")
    else:
        partes.append("<p>No hay publicaciones de este cuerpo en los datos recogidos.</p>")
    partes.append('<p class="aside-note">La lista sale de los datos de empleo del sitio y de las disposiciones curadas anteriores a ese archivo. El plazo de cada convocatoria es el que dice el BOE.</p>')
    partes.append("</section>")
    partes.append('<p><a href="../">Empleo público</a></p></div>')

    plantilla = h["plantilla"].replace(
        '<meta name="robots" content="noindex, follow">',
        '<meta name="robots" content="index, follow">', 1)
    # La página vive en /empleo/<cuerpo>/, un nivel más abajo que /empleo/.
    plantilla = plantilla.replace('href="../', 'href="../../').replace('src="../', 'src="../../')
    jsonld = h["jsonld_script"]([
        {"@type": "WebPage", "url": url, "name": cuerpo["h1"], "description": meta,
         "inLanguage": "es-ES",
         "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara", "url": site}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Portada", "item": site},
            {"@type": "ListItem", "position": 2, "name": "Empleo público", "item": f"{site}empleo/"},
            {"@type": "ListItem", "position": 3, "name": cuerpo["nombre"], "item": url},
        ]},
    ])
    h["pagina_suelta"](plantilla, carpeta, "index.html", {
        "TITLE": esc(f'{cuerpo["title"]} | La Tercera Cámara'),
        "META_DESC": attr(meta),
        "CANONICAL": url,
        "JSONLD": jsonld,
        "EDITION_DATE": esc("Empleo público"),
        "MIGA": '<a href="../../">Portada</a> › <a href="../">Empleo público</a> › '
                f'<span aria-current="page">{esc(cuerpo["nombre"])}</span>',
        "KICKER": "Empleo público · Oposiciones",
        "HEADLINE": esc(cuerpo["h1"]),
        "STANDFIRST": esc(cuerpo["entradilla"]),
        "FICHA": "",
        "CUERPO": "".join(partes),
        "FUENTE": "Fuente: disposiciones publicadas en el BOE y, para el sueldo, las tablas oficiales de Hacienda de 2026. El texto oficial es el publicado en boe.es.",
        "RELACIONADAS": "",
        "RELACIONADAS_HIDDEN": "hidden",
    })
    return {"url": url, "lastmod": cargar()["comprobado"], "indexable": True}


def generar(h: dict, regs: list[dict], regs_anuales: list[dict] | None = None) -> list[dict]:
    datos = cargar()
    return [pagina(h, c, regs, regs_anuales) for c in datos["cuerpos"]]


def bloque_hub(esc, attr) -> str:
    datos = cargar()
    lis = "".join(
        f'<li><a href="{attr(c["slug"])}/">{esc(c["nombre"])}</a></li>'
        for c in datos["cuerpos"]
    )
    return (
        '<section class="em-cuerpos-acceso" aria-labelledby="em-cuerpos-t">'
        '<h2 id="em-cuerpos-t">Oposiciones por cuerpo</h2>'
        f'<ul class="em-cuerpo-lista">{lis}</ul></section>'
    )


def enlace_ficha(reg: dict, esc, attr) -> str:
    c = cuerpo_de_texto(reg.get("titulo") or "")
    if not c:
        return ""
    return (f'<p class="em-cuerpo-desde-ficha"><a href="{attr(c["slug"])}/">'
            f'Oposiciones: {esc(c["nombre"])}</a></p>')


def rutas() -> tuple[str, ...]:
    return tuple(ruta_pagina(c["slug"]).lstrip("/") for c in cargar()["cuerpos"])
