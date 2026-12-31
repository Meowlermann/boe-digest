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


def _ref(esc, attr, ident: str) -> str:
    return (f'<a class="em-ref em-cuerpo-fuente-enlace" href="{attr(_boe(ident))}" target="_blank" rel="noopener">'
            f'{esc(ident)}</a>')


def linea_anual(cuerpo: dict, regs: list[dict], anio: str, esc, attr) -> str:
    e = estado_anual(cuerpo, regs, anio)
    c = e["convocatoria"]
    if not c:
        return ""
    enlace = _ref(esc, attr, c["id"])
    if e["actual"]:
        texto = f'<b>Convocatoria {esc(anio)}:</b> publicada en el BOE ({enlace}).'
    else:
        texto = (f'<b>Convocatoria {esc(anio)}:</b> aún no publicada en el BOE. '
                 f'La última es la de {esc(c["anio"])} ({enlace}).')
    return f'<p class="em-cuerpo-anual">{texto}</p>'


def _cifra(esc, valor: str, ident: str) -> str:
    return f'<span class="em-cifra" data-fuente="{ident}">{esc(valor)}</span>'


def _marcar(esc, texto: str, ident: str) -> str:
    """Marca cada cifra visible con su fuente, sin tocar las que ya van dentro de un enlace."""
    partes = re.split(r"(<a\b.*?</a>)", esc(texto), flags=re.S)
    salida = []
    for parte in partes:
        if parte.startswith("<a"):
            salida.append(parte)
        else:
            salida.append(re.sub(
                r"(?<![A-Za-z])\d[\d.]*(?:,\d+)?",
                lambda m: _cifra(esc, m.group(0), ident),
                parte,
            ))
    return "".join(salida)


def _fecha_corta(h: dict, iso: str) -> str:
    texto = h["fmt_date_es"](iso) if iso else ""
    return re.sub(r"^[^,]+,\s*", "", texto)


def _fuentes_seccion(esc, attr, fuentes: list[tuple[str, str]]) -> str:
    orden = []
    por_id: dict[str, list[str]] = {}
    for ident, donde in fuentes:
        if ident not in por_id:
            orden.append(ident)
            por_id[ident] = []
        if donde and donde not in por_id[ident]:
            por_id[ident].append(donde)
    if not orden:
        return ""
    trozos = []
    for ident in orden:
        donde = "; ".join(por_id[ident])
        trozos.append(f'{_ref(esc, attr, ident)}, {esc(donde)}' if donde else _ref(esc, attr, ident))
    return f'<p class="em-cuerpo-fuente">Fuente: {"; ".join(trozos)}.</p>'


def _sueldo() -> dict:
    return cargar()["sueldo_oficial"]


def _enlace_tabla(esc, attr) -> str:
    s = _sueldo()
    return (f'<a class="em-cuerpo-enlace" href="{attr(s["tabla_url"])}" target="_blank" rel="noopener">'
            f'Tabla oficial de Hacienda de {esc(s["anio"])} →</a>')


def _euros(esc, valor: str, ident: str) -> str:
    return f'<span class="em-importe">{_cifra(esc, valor, ident)}&nbsp;€</span>'


def _importe_resumen(esc, cuerpo: dict) -> str:
    """Importes copiados de la tabla oficial de Hacienda; nunca se suman."""
    s = _sueldo()
    norma = s["norma_id"]
    if cuerpo["sueldo"]["tipo"] == "nivel17":
        return _euros(esc, s["total_anual"], norma)
    return (f'{_euros(esc, s["total_min_anual"], norma)} '
            f'<span class="em-rango-a">a&nbsp;{_euros(esc, s["total_max_anual"], norma)}</span>')


def _aviso_corto(cuerpo: dict) -> str:
    if cuerpo["sueldo"]["tipo"] == "nivel17":
        return "Sin complementos específicos, productividad ni trienios: el sueldo real es mayor"
    return "Sin complementos específicos, productividad ni trienios: el sueldo total incluye más conceptos"


def bloque_resumen(h: dict, cuerpo: dict, historico: list[dict], anio: str, esc, attr) -> str:
    r = cuerpo["resumen"]
    estado = estado_anual(cuerpo, historico, anio)
    conv = estado["convocatoria"]
    s = _sueldo()
    plazas = next(p for p in cuerpo["plazas"] if p.get("grupo") == "convocadas")
    cifras = [
        '<li class="cifra">'
        f'<span class="cifra-valor">{_cifra(esc, plazas["valor"], plazas["fuente"])}</span>'
        f'<span class="cifra-etiqueta">{esc(r["plazas_etiqueta"])}</span>'
        f'<span class="cifra-nota">Convocatoria de {esc(conv["anio"]) if conv else ""}</span>'
        '</li>'
    ]
    if cuerpo["sueldo"]["tipo"] == "nivel17":
        nota = f'Bruto, {esc(s["anio"])}.'
    else:
        nota = f'Bruto, {esc(s["anio"])}. Varía porque el nivel depende del puesto.'
    cifras.append(
        '<li class="cifra cifra-sueldo">'
        f'<span class="cifra-valor">{_importe_resumen(esc, cuerpo)}</span>'
        '<span class="cifra-etiqueta">al año: sueldo base y complemento de destino</span>'
        f'<span class="cifra-nota">{nota}</span>'
        '</li>'
    )
    cifras.append(f'<li class="cifra-aviso">{esc(_aviso_corto(cuerpo))}.</li>')
    partes = [
        '<section class="em-cuerpo-resumen" aria-labelledby="em-c-resumen">',
        '<h2 id="em-c-resumen" class="em-cuerpo-resumen-t">En 10 segundos</h2>',
        f'<p class="em-cuerpo-trabajo">{esc(r["trabajo"])}</p>',
        f'<ul class="cifras-clave em-cuerpo-cifras em-cuerpo-cifras-{esc(cuerpo["sueldo"]["tipo"])}" data-n="2">{"".join(cifras)}</ul>',
        '<dl class="em-cuerpo-datos">',
        f'<div><dt>Edad</dt><dd>{_marcar(esc, r["edad"], r["edad_fuente"])}</dd></div>',
        f'<div><dt>Estudios</dt><dd>{_marcar(esc, r["estudios"], r["estudios_fuente"])}</dd></div>',
    ]
    anual = linea_anual(cuerpo, historico, anio, esc, attr)
    if conv:
        fecha = _fecha_corta(h, conv.get("fecha") or "")
        cuando = f' Publicada el {esc(fecha)}.' if fecha else ""
        partes.append(
            f'<div><dt>Convocatoria</dt><dd>{anual}{cuando} '
            f'<a class="em-cuerpo-enlace em-cuerpo-ver" href="{attr(_boe(conv["id"]))}" target="_blank" rel="noopener">'
            'Ver la convocatoria en el BOE →</a></dd></div>'
        )
    elif anual:
        partes.append(anual)
    partes.append("</dl>")
    saltos = [
        ("#em-c-plazas", "Plazas"),
        ("#em-c-req", "Requisitos"),
        ("#em-c-sueldo", "Sueldo"),
        ("#em-c-pub", "Publicaciones"),
    ]
    partes.append("</section>")
    partes.append('<nav class="em-cuerpo-saltos" aria-label="Ir a una sección"><ul>'
                  + "".join(f'<li><a href="{href}">{esc(txt)}</a></li>' for href, txt in saltos)
                  + "</ul></nav>")
    return "".join(partes)


def _fila_plaza(esc, p: dict) -> str:
    detalle = ""
    if p.get("detalle"):
        detalle = " " + _marcar(esc, p["detalle"], p["fuente"])
    reserva = ""
    if p.get("donde_reserva"):
        reserva = f' <span class="em-cuerpo-donde">Reserva por discapacidad: {esc(p["donde_reserva"])}.</span>'
    return (
        f'<li><span class="em-cuerpo-plaza-valor">{_cifra(esc, p["valor"], p["fuente"])}</span> '
        f'<span class="em-cuerpo-plaza-etq">{esc(p["etiqueta"])}.</span>{detalle}{reserva}</li>'
    )


def bloque_plazas(cuerpo: dict, esc, attr) -> str:
    convocadas = [p for p in cuerpo["plazas"] if p.get("grupo") == "convocadas"]
    oferta = [p for p in cuerpo["plazas"] if p.get("grupo") == "oferta"]
    partes = ['<section class="em-cuerpo-sec" id="em-c-plazas" aria-labelledby="em-c-plazas-t">',
              '<h2 id="em-c-plazas-t">Plazas</h2>']
    partes.append('<h3>Plazas convocadas</h3>')
    partes.append('<p>Son las plazas que abre la última convocatoria publicada en el BOE.</p>')
    partes.append('<ul class="em-cuerpo-plazas">')
    partes.extend(_fila_plaza(esc, p) for p in convocadas)
    partes.append("</ul>")
    fuentes = [(p["fuente"], p["donde"]) for p in convocadas]
    if oferta:
        partes.append('<h3>Plazas autorizadas en la oferta de empleo público</h3>')
        partes.append('<p>La oferta de empleo público es la norma que autoriza cuántas plazas puede haber ese año. No abre por sí sola el proceso: eso lo hace la convocatoria. Son independientes de las plazas convocadas.</p>')
        partes.append('<ul class="em-cuerpo-plazas">')
        partes.extend(_fila_plaza(esc, p) for p in oferta)
        partes.append("</ul>")
        fuentes.extend((p["fuente"], p["donde"]) for p in oferta)
    partes.append(_fuentes_seccion(esc, attr, fuentes))
    partes.append("</section>")
    return "".join(partes)


def bloque_requisitos(cuerpo: dict, estado: dict, esc, attr) -> str:
    req = cuerpo["convocatoria_requisitos"]
    partes = ['<section class="em-cuerpo-sec" id="em-c-req" aria-labelledby="em-c-req-t">',
              '<h2 id="em-c-req-t">Requisitos</h2>']
    conv = estado.get("convocatoria")
    ref = _ref(esc, attr, req["id"])
    if conv and conv["id"] != req["id"]:
        intro = f"Estos requisitos corresponden a la convocatoria {ref}."
    else:
        intro = f"La última convocatoria publicada en el BOE ({ref}) establece estos requisitos."
    partes.append(f"<p>{intro} Prevalece siempre el texto oficial.</p>")
    partes.append('<ul class="em-cuerpo-lista">')
    partes.append('<ul class="em-cuerpo-lista">')
    for item in cuerpo["requisitos"]:
        partes.append(f'<li>{_marcar(esc, item["texto"], item["fuente"])}</li>')
        for codigo in ("C2", "I1"):
            marca = f'<span class="em-cifra" data-fuente="{attr(item["fuente"])}">{codigo}</span>'
            partes[-1] = partes[-1].replace(f" {codigo}", " " + marca)
    partes.append("</ul>")
    partes.append(_fuentes_seccion(esc, attr, [(i["fuente"], i["donde"]) for i in cuerpo["requisitos"]]))
    partes.append("</section>")
    return "".join(partes)


def bloque_sueldo(cuerpo: dict, esc, attr) -> str:
    s = _sueldo()
    tipo = cuerpo["sueldo"]["tipo"]
    norma = s["norma_id"]
    partes = ['<section class="em-cuerpo-sec" id="em-c-sueldo" aria-labelledby="em-c-sueldo-t">',
              '<h2 id="em-c-sueldo-t">Sueldo</h2>']
    if tipo == "nivel17":
        if cuerpo["slug"] == "policia-nacional":
            clasif = ("El sueldo de partida de la Policía Nacional, en la categoría de Policía (Escala Básica), "
                      "corresponde al subgrupo C1, para el que normalmente se pide Bachiller o Técnico.")
            clasif_fuente = ("BOE-A-2015-8468", "Ley Orgánica 9/2015, artículo 17, apartado 3, letra c")
        else:
            clasif = ("El sueldo desde Guardia Civil hasta Cabo Mayor corresponde al subgrupo C1, "
                      "para el que normalmente se pide Bachiller o Técnico.")
            clasif_fuente = ("BOE-A-2014-12408", "Ley 29/2014, artículo 105, apartado 2")
        partes.append(
            f'<p>{esc(clasif)} La categoría de entrada tiene asignado el nivel '
            f'{_marcar(esc, s["nivel"], "BOE-A-2005-13122")}.</p>'
        )
        explicacion = (
            f'Es el importe bruto anual de {esc(s["anio"])} que publica Hacienda para el nivel '
            f'{_marcar(esc, s["nivel"], "BOE-A-2005-13122")}, es decir, antes de impuestos y otros descuentos.'
        )
        filas = [
            ("Sueldo base mensual", f'{s["base_mes"]} €'),
            ("Sueldo base anual, en 14 pagas", f'{s["base_anual"]} €'),
            (f'Complemento de destino del nivel {s["nivel"]}, mensual', f'{s["destino_mes"]} €'),
            (f'Complemento de destino del nivel {s["nivel"]}, anual, en 14 pagas', f'{s["destino_anual"]} €'),
        ]
        fuentes = [
            (norma, f'{s["norma"]}, {s["norma_donde"]}'),
            (clasif_fuente[0], clasif_fuente[1]),
            ("BOE-A-2005-13122", "Real Decreto 950/2005, artículo 4, artículo 5 y anexo II"),
        ]
        detalle = (
            '<p class="em-cuerpo-aviso"><b>Otros pagos no incluidos.</b> '
            'En activo, policías y guardias civiles cobran además un complemento específico por el riesgo '
            'y la dedicación de su trabajo. Una parte depende de su categoría y, en algunos puestos, hay otra '
            'por sus condiciones particulares. También pueden cobrar por un rendimiento especial (productividad), '
            'por antigüedad (trienios) o por vivir en determinados lugares. Durante la formación en la academia, '
            'se aplica el sueldo que se explica a continuación.</p>'
        )
    else:
        niveles = s["niveles_norma"]
        partes.append(
            '<p>Los Agentes de la Hacienda Pública pertenecen al subgrupo C1, para el que normalmente se pide '
            'Bachiller o Técnico. Se muestra un intervalo porque el nivel depende del puesto: en este subgrupo '
            f'va del {_cifra(esc, s["nivel_min"], niveles)} al {_cifra(esc, s["nivel_max"], niveles)}.</p>'
        )
        explicacion = (
            f'Son los importes brutos anuales de {esc(s["anio"])} que publica Hacienda para los niveles '
            f'{_cifra(esc, s["nivel_min"], niveles)} y {_cifra(esc, s["nivel_max"], niveles)}, '
            'es decir, antes de impuestos y otros descuentos.'
        )
        filas = [
            ("Sueldo base mensual", f'{s["base_mes"]} €'),
            ("Sueldo base anual, en 14 pagas", f'{s["base_anual"]} €'),
            (f'Complemento de destino anual del nivel {s["nivel_min"]}', f'{s["destino_min_anual"]} €'),
            (f'Complemento de destino anual del nivel {s["nivel_max"]}', f'{s["destino_max_anual"]} €'),
        ]
        fuentes = [
            (norma, f'{s["norma"]}, {s["norma_donde"]}'),
            (niveles, "Real Decreto-ley 6/2023, disposición transitoria sexta"),
        ]
        detalle = (
            '<p class="em-cuerpo-aviso"><b>Otros pagos no incluidos.</b> '
            'El sueldo total incluye más conceptos. Según el puesto, puede cobrarse una cantidad adicional '
            'por sus condiciones particulares (complemento específico). También puede haber pagos por un '
            'rendimiento especial (productividad), por antigüedad (trienios) o por vivir en determinados lugares.</p>'
        )

    partes.append(
        '<p class="em-cuerpo-sueldo-principal">'
        f'<span class="em-cuerpo-sueldo-cifra {"em-cuerpo-rango" if tipo != "nivel17" else ""}">{_importe_resumen(esc, cuerpo)}</span> '
        f'{explicacion}</p>'
    )
    partes.append(f'<p class="em-cuerpo-aviso em-cuerpo-aviso-corto"><b>{esc(_aviso_corto(cuerpo))}.</b></p>')
    partes.append(
        '<p>Incluye el sueldo base y el complemento de destino. El sueldo base es el mismo para todo el subgrupo; '
        'el complemento de destino es una cantidad adicional que depende del nivel del puesto. '
        'Los importes anuales comprenden los doce meses y las dos pagas extraordinarias.</p>'
    )
    partes.append('<dl class="em-sueldos-dl em-cuerpo-sueldos">')
    for n, (etq, val) in enumerate(filas):
        fuente_etq = norma
        if tipo != "nivel17" and n >= 2:
            fuente_etq = s["niveles_norma"]
        elif tipo == "nivel17" and n >= 2 and "nivel" in etq:
            fuente_etq = "BOE-A-2005-13122"
        valor = _marcar(esc, val, norma).replace(" €", "&nbsp;€")
        partes.append(f'<dt>{_marcar(esc, etq, fuente_etq)}</dt><dd>{valor}</dd>')
    partes.append("</dl>")
    partes.append(
        f'<p>Importes de las tablas oficiales de Hacienda de {esc(s["anio"])}, '
        f'aplicables desde el {esc(s["desde"])}. {_enlace_tabla(esc, attr)}</p>'
    )
    partes.append(detalle)
    if tipo == "nivel17":
        if cuerpo["slug"] == "policia-nacional":
            academia = ("Durante el curso en la escuela, quien está en prácticas cobra, por lo general, "
                        "el sueldo y las pagas extraordinarias del grupo de la categoría a la que aspira.")
            academia_fuente = ("BOE-A-2013-10494", "Real Decreto 741/2013, artículo 2")
        else:
            academia = ("Durante el curso en el centro de formación, quienes acceden directamente a la "
                        "Escala de Cabos y Guardias cobran el sueldo y las pagas extraordinarias de un guardia civil.")
            academia_fuente = ("BOE-A-2018-3764", "Real Decreto 131/2018, reglamento, artículo 81, apartado 2")
        partes.append(f'<p><b>En la academia.</b> {esc(academia)}</p>')
        fuentes.append(academia_fuente)
    partes.append(_fuentes_seccion(esc, attr, fuentes))
    partes.append(
        '<p><a class="em-cuerpo-enlace" href="../sueldos-funcionarios.html">Sueldos oficiales de funcionarios por grupo →</a></p>'
    )
    partes.append("</section>")
    return "".join(partes)


def _es_del_proceso(cuerpo: dict, p: dict) -> bool:
    proc = cuerpo.get("proceso")
    if not proc:
        return True
    t = _plano(p.get("titulo") or "")
    if p.get("tipo") == "oferta":
        return True
    if any(_plano(x) in t for x in proc.get("excluye") or []):
        return False
    return any(_plano(x) in t for x in proc.get("incluye") or [])


def _item_pub(h: dict, p: dict, esc, attr) -> str:
    tipo = ETIQUETA_TIPO.get(p["tipo"], p["tipo"])
    if re.search(r"relaci[oó]n de aspirantes propuestos", p["titulo"], re.I):
        tipo = "Relación de aspirantes propuestos"
    fecha = ""
    if p["fecha"]:
        fecha = f' · <time datetime="{attr(p["fecha"])}">{esc(h["fmt_date_es"](p["fecha"]))}</time>'
    return (
        f'<li><a href="{attr(_boe(p["id"]))}">{esc(p["titulo"])}</a>'
        f'<span class="em-cuerpo-meta">{esc(tipo)} · <span class="em-ref">{esc(p["id"])}</span>{fecha}</span></li>'
    )


def bloque_publicaciones(h: dict, cuerpo: dict, regs: list[dict], esc, attr) -> str:
    pubs = publicaciones(cuerpo, regs)
    partes = ['<section class="em-cuerpo-sec" id="em-c-pub" aria-labelledby="em-c-pub-t">',
              '<h2 id="em-c-pub-t">Publicaciones en el BOE</h2>']
    if not pubs:
        partes.append("<p>No hay publicaciones de este cuerpo.</p></section>")
        return "".join(partes)
    propias = [p for p in pubs if _es_del_proceso(cuerpo, p)]
    otras = [p for p in pubs if not _es_del_proceso(cuerpo, p)]
    if otras:
        partes.append("<h3>De este proceso</h3>")
    partes.append('<ul class="em-cuerpo-lista em-cuerpo-pubs">')
    partes.extend(_item_pub(h, p, esc, attr) for p in propias)
    partes.append("</ul>")
    if otras:
        partes.append("<h3>De otros procesos de la Policía Nacional</h3>")
        partes.append('<ul class="em-cuerpo-lista em-cuerpo-pubs">')
        partes.extend(_item_pub(h, p, esc, attr) for p in otras)
        partes.append("</ul>")
    partes.append('<p class="aside-note">El plazo de cada convocatoria es el que dice el BOE.</p>')
    partes.append("</section>")
    return "".join(partes)


def pagina(h: dict, cuerpo: dict, regs: list[dict], regs_anuales: list[dict] | None = None) -> dict:
    esc, attr = h["esc_html"], h["esc_attr"]
    site = h["site_url"]
    slug = cuerpo["slug"]
    carpeta = pathlib.Path(h["carpeta"]) / slug
    url = f"{site}empleo/{slug}/"
    anio = anio_build(h)
    historico = regs if regs_anuales is None else regs_anuales
    estado = estado_anual(cuerpo, historico, anio)
    meta = cuerpo["meta"].replace("{anio}", anio)
    partes = ['<div class="em-cuerpo">', bloque_resumen(h, cuerpo, historico, anio, esc, attr)]
    partes.append(bloque_plazas(cuerpo, esc, attr))
    partes.append(bloque_requisitos(cuerpo, estado, esc, attr))
    partes.append(bloque_sueldo(cuerpo, esc, attr))

    partes.append('<section class="em-cuerpo-sec" id="em-c-que" aria-labelledby="em-c-que-t"><h2 id="em-c-que-t">Qué es y qué hace</h2>')
    for p in cuerpo["que_es"]:
        articulo = ""
        if p.get("articulo"):
            articulo = f' <span class="em-cuerpo-articulo">(Ley Orgánica 2/1986, artículo {esc(p["articulo"])})</span>'
        partes.append(f'<p>{esc(p["texto"])}{articulo}</p>')
    partes.append(_fuentes_seccion(esc, attr, [(p["fuente"], p["donde"]) for p in cuerpo["que_es"]]))
    partes.append("</section>")

    partes.append(bloque_publicaciones(h, cuerpo, regs, esc, attr))
    partes.append('<p><a class="em-cuerpo-enlace" href="../">Empleo público →</a></p></div>')

    plantilla = h["plantilla"].replace(
        '<meta name="robots" content="noindex, follow">',
        '<meta name="robots" content="index, follow">', 1)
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
        "STANDFIRST": "",
        "FICHA": "",
        "CUERPO": "".join(partes),
        "FUENTE": f'Fuente: disposiciones publicadas en el BOE y, para el sueldo, las tablas oficiales de Hacienda de {_sueldo()["anio"]}. El texto oficial es el publicado en boe.es.',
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
