"""Páginas por oposición: un cuerpo, una página en /empleo/<cuerpo>/.

Determinista, sin red y sin LLM. Los textos, requisitos y plazas salen de
curated/empleo_cuerpos.json, con la disposición del BOE y la base o el artículo.
La lista de publicaciones se completa con state/empleo.json. No se calculan
fechas ni plazos: si una publicación trae fecha, es la que ya guarda el estado.
"""

from __future__ import annotations

import json
import pathlib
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


def pagina(h: dict, cuerpo: dict, regs: list[dict]) -> dict:
    esc, attr = h["esc_html"], h["esc_attr"]
    site = h["site_url"]
    slug = cuerpo["slug"]
    carpeta = pathlib.Path(h["carpeta"]) / slug
    url = f"{site}empleo/{slug}/"
    req = cuerpo["convocatoria_requisitos"]
    partes = ['<div class="em-cuerpo">']
    partes.append('<section class="em-cuerpo-sec" aria-labelledby="em-c-que"><h2 id="em-c-que">Qué es y qué hace</h2>')
    for p in cuerpo["que_es"]:
        partes.append(f'<p>{esc(p["texto"])} {_fuente(esc, attr, p["fuente"], p["donde"])}</p>')
    partes.append("</section>")

    partes.append('<section class="em-cuerpo-sec" aria-labelledby="em-c-req"><h2 id="em-c-req">Requisitos</h2>')
    partes.append(
        f'<p>Requisitos que recoge la última convocatoria publicada en el BOE, '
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
        {"@type": "WebPage", "url": url, "name": cuerpo["h1"], "description": cuerpo["meta"],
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
        "META_DESC": attr(cuerpo["meta"]),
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


def generar(h: dict, regs: list[dict]) -> list[dict]:
    datos = cargar()
    return [pagina(h, c, regs) for c in datos["cuerpos"]]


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
