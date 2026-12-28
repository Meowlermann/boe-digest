"""Página /investidura/: camino a la investidura y Gobierno en funciones.

Fuentes legales: textos consolidados del BOE del art. 99 y el art. 101 de la
Constitución Española (BOE-A-1978-31229) y del art. 21 de la Ley 50/1997, del
Gobierno (BOE-A-1997-25336), comprobados el 28-12-2026.

Listado: solo lectura de los datos ya guardados (ediciones de data/, resúmenes
de data/semanas/ y state/nombramientos.json, provincias.json y empleo.json).
No es el sumario completo del BOE: la web no guarda todas las disposiciones.
Sin red, sin LLM y sin calcular plazos ni fechas.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import pathlib
import re

import legislatura as leg

DESDE = dt.date(2026, 11, 29)
REVISION = "2026-12-28"
URL_99 = "https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229#a99"
URL_101 = "https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229#a101"
URL_21 = "https://www.boe.es/buscar/act.php?id=BOE-A-1997-25336#a21"
URL_CONSTITUTIVA = ("https://app.congreso.es/AudiovisualCongreso/audiovisualEmisionSemiDirecto"
                    "?codOrgano=400&codSesion=1&idLegislaturaElegida=16&fechaSesion=23/12/2026")
URL_BOE = "https://www.boe.es/diario_boe/txt.php?id="

RDL = "Real Decreto-ley"
RD = "Real Decreto"
RE_ID = re.compile(r"BOE-A-(\d{4})-(\d+)")
RE_RDL = re.compile(r"Real\s+Decreto\s*[-‐‑–]\s*ley\s+(?:\d+/\d{4}\b|de\s+\d)", re.I)
RE_RD = re.compile(r"Real\s+Decreto\s+(?:\d+/\d{4}\b|de\s+\d)", re.I)

ART_99 = (
    '1. Después de cada renovación del Congreso de los Diputados, y en los demás supuestos constitucionales en que así proceda, el Rey, previa consulta con los representantes designados por los Grupos políticos con representación parlamentaria, y a través del Presidente del Congreso, propondrá un candidato a la Presidencia del Gobierno.',
    '2. El candidato propuesto conforme a lo previsto en el apartado anterior expondrá ante el Congreso de los Diputados el programa político del Gobierno que pretenda formar y solicitará la confianza de la Cámara.',
    '3. Si el Congreso de los Diputados, por el voto de la mayoría absoluta de sus miembros, otorgare su confianza a dicho candidato, el Rey le nombrará Presidente. De no alcanzarse dicha mayoría, se someterá la misma propuesta a nueva votación cuarenta y ocho horas después de la anterior, y la confianza se entenderá otorgada si obtuviere la mayoría simple.',
    '4. Si efectuadas las citadas votaciones no se otorgase la confianza para la investidura, se tramitarán sucesivas propuestas en la forma prevista en los apartados anteriores.',
    '5. Si transcurrido el plazo de dos meses, a partir de la primera votación de investidura, ningún candidato hubiere obtenido la confianza del Congreso, el Rey disolverá ambas Cámaras y convocará nuevas elecciones con el refrendo del Presidente del Congreso.',
)
ART_21 = (
    '2. El Gobierno cesante continúa en funciones hasta la toma de posesión del nuevo Gobierno, con las limitaciones establecidas en esta Ley.',
    '3. El Gobierno en funciones facilitará el normal desarrollo del proceso de formación del nuevo Gobierno y el traspaso de poderes al mismo y limitará su gestión al despacho ordinario de los asuntos públicos, absteniéndose de adoptar, salvo casos de urgencia debidamente acreditados o por razones de interés general cuya acreditación expresa así lo justifique, cualesquiera otras medidas.',
    '4. El Presidente del Gobierno en funciones no podrá ejercer las siguientes facultades:',
    'a) Proponer al Rey la disolución de alguna de las Cámaras, o de las Cortes Generales.',
    'b) Plantear la cuestión de confianza.',
    'c) Proponer al Rey la convocatoria de un referéndum consultivo.',
    '5. El Gobierno en funciones no podrá ejercer las siguientes facultades:',
    'a) Aprobar el Proyecto de Ley de Presupuestos Generales del Estado.',
    'b) Presentar proyectos de ley al Congreso de los Diputados o, en su caso, al Senado.',
    '6. Las delegaciones legislativas otorgadas por las Cortes Generales quedarán en suspenso durante todo el tiempo que el Gobierno esté en funciones como consecuencia de la celebración de elecciones generales.',
)


def _esc(t) -> str:
    return html.escape(str(t if t is not None else ""), quote=True)


def _oficial(url: str, texto: str) -> str:
    return f'<a href="{_esc(url)}" rel="noopener" target="_blank">{_esc(texto)}</a>'


def clasificar(titulo: str, rango: str | None = None) -> str | None:
    """Rango de la disposición por el comienzo de su título oficial. Una orden,
    una resolución o una corrección que solo cita un real decreto no cuenta."""
    t = " ".join(str(titulo or "").split())
    if RE_RDL.match(t):
        tipo = RDL
    elif RE_RD.match(t):
        tipo = RD
    else:
        return None
    if rango:
        r = " ".join(str(rango).split()).casefold()
        if r != tipo.casefold():
            return None
    return tipo


def _fecha(valor) -> dt.date | None:
    if not isinstance(valor, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valor):
        return None
    try:
        return dt.date.fromisoformat(valor)
    except ValueError:
        return None


def _leer(path: pathlib.Path, log) -> dict:
    if not path.exists():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("no es un objeto JSON")
        return d
    except (OSError, ValueError) as exc:
        log(f"investidura/: {path.name} ilegible ({exc})")
        return {}


def cargar_complementarios(raiz: pathlib.Path, data_dir: pathlib.Path | None = None,
                           log=print) -> list[dict]:
    """Registros complementarios con fecha de publicación, identificador y
    título oficial. Orden fijo de fuentes y de ficheros."""
    data_dir = data_dir or raiz / "data"
    salida = []
    for nombre in ("nombramientos", "provincias", "empleo"):
        d = _leer(raiz / "state" / f"{nombre}.json", log)
        registros = d.get("registros") or {}
        if not isinstance(registros, dict):
            log(f"investidura/: registros no válidos en {nombre}.json")
            continue
        for ident, r in sorted(registros.items()):
            if isinstance(r, dict):
                salida.append({"id": ident, "fecha": r.get("fecha"),
                               "titulo": r.get("titulo") or r.get("titulo_oficial") or "",
                               "rango": r.get("rango")})
    for f in sorted((data_dir / "semanas").glob("*.json")):
        d = _leer(f, log)
        secciones = d.get("secciones") or {}
        normas = secciones.get("normas") or [] if isinstance(secciones, dict) else []
        for r in normas:
            if isinstance(r, dict):
                salida.append({"id": r.get("ref"), "fecha": r.get("fecha"),
                               "titulo": r.get("titulo") or "", "rango": r.get("rango")})
    return salida


def seleccionar(dias: list[dict] | None, complementarios: list[dict] | None = None) -> list[dict]:
    """Reales decretos y reales decretos-leyes publicados desde el 29-11-2026
    (incluido), sin duplicados, del más reciente al más antiguo."""
    registros = []
    for day in sorted((d for d in (dias or []) if isinstance(d, dict)),
                      key=lambda d: str(d.get("id") or "")):
        boe = day.get("boe") or {}
        if not isinstance(boe, dict):
            continue
        fecha = boe.get("fechaISO") or day.get("id")
        for s in boe.get("stories") or []:
            if isinstance(s, dict):
                registros.append({"id": s.get("ref"), "fecha": fecha,
                                  "titulo": s.get("titulo_oficial") or s.get("standfirst") or "",
                                  "rango": s.get("rango")})
    registros.extend(complementarios or [])
    vistos = {}
    for r in registros:
        if not isinstance(r, dict):
            continue
        ident = str(r.get("id") or "").strip()
        fecha = _fecha(r.get("fecha"))
        titulo = " ".join(str(r.get("titulo") or "").split())
        if not RE_ID.fullmatch(ident) or fecha is None or fecha < DESDE:
            continue
        tipo = clasificar(titulo, r.get("rango"))
        if not tipo or ident in vistos:
            continue
        vistos[ident] = {"id": ident, "fecha": fecha.isoformat(), "titulo": titulo, "tipo": tipo}

    def clave(r):
        m = RE_ID.fullmatch(r["id"])
        return (r["fecha"], int(m.group(1)), int(m.group(2)))

    return sorted(vistos.values(), key=clave, reverse=True)


def _cita(parrafos: tuple, url: str, fuente: str, ident: str) -> str:
    cuerpo = "".join(f"<p>{_esc(p)}</p>" for p in parrafos)
    return (f'<blockquote class="inv-cita" id="{ident}" cite="{_esc(url)}">{cuerpo}</blockquote>'
            f'<p class="inv-fuente">Fuente: {_oficial(url, fuente)}.</p>')


def cronologia(valor: str | None = None) -> str:
    e = leg.estado(valor)
    rd = _oficial(leg.RD_DISOLUCION_URL, "Real Decreto 806/2026 en el BOE")
    hitos = [
        ("2026-11-29", "29 de noviembre de 2026",
         f"Elecciones generales, convocadas por el artículo 2 del {rd}."),
    ]
    if e != leg.DISUELTAS:
        hitos.append(("2026-12-23", leg.FECHA_CONSTITUCION,
                      f"Se constituyeron las Cortes de la {leg.NUEVA}. "
                      f"{_oficial(URL_CONSTITUTIVA, 'Sesión constitutiva en el archivo audiovisual del Congreso')}. "
                      f"La fecha la fijó el artículo 5 del {rd}."))
    for fecha, texto, url, rotulo in leg.HITOS_INVESTIDURA:
        f = dt.date.fromisoformat(fecha)
        meses = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                 "agosto", "septiembre", "octubre", "noviembre", "diciembre")
        hitos.append((fecha, f"{f.day} de {meses[f.month - 1]} de {f.year}",
                      f"{_esc(texto)} {_oficial(url, rotulo)}."))
    hitos.sort(key=lambda h: h[0])
    items = "".join(f'<li><time datetime="{_esc(f)}"><b>{_esc(t)}</b></time>. {c}</li>'
                    for f, t, c in hitos)
    frases = leg.estado_investidura(e)
    actual = "".join(f"<p>{'<b>' + _esc(t) + '</b>' if i == 0 else _esc(t)}</p>"
                     for i, t in enumerate(frases))
    return (f'<ol class="inv-hitos">{items}</ol>'
            f'<div class="inv-estado">{actual}</div>')


def _tabla(registros: list[dict], normas_dir: pathlib.Path, caption: str) -> str:
    filas = []
    for r in registros:
        ident = r["id"]
        f = dt.date.fromisoformat(r["fecha"])
        ficha = (normas_dir / f"{ident}.html").is_file()
        oficial = URL_BOE + ident
        if ficha:
            titulo_html = f'<a href="/normas/{_esc(ident)}.html">{_esc(r["titulo"])}</a>'
            enlaces = (f'<a href="/normas/{_esc(ident)}.html">Ficha de la norma</a>'
                       f' · {_oficial(oficial, "BOE oficial")}')
        else:
            titulo_html = _oficial(oficial, r["titulo"])
            enlaces = _oficial(oficial, "BOE oficial")
        filas.append(
            f'<tr data-id="{_esc(ident)}">'
            f'<td class="inv-fecha"><time datetime="{r["fecha"]}">{f:%d/%m/%Y}</time></td>'
            f'<td class="inv-disp"><span class="inv-titulo">{titulo_html}</span>'
            f'<span class="inv-meta"><span class="inv-id">{_esc(ident)}</span> · {enlaces}</span></td>'
            "</tr>")
    return (f'<table class="inv-tabla"><caption>{_esc(caption)}</caption>'
            '<thead><tr><th scope="col">Publicación</th><th scope="col">Disposición</th></tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table>')


def listado(registros: list[dict], normas_dir: pathlib.Path) -> str:
    if not registros:
        return ('<p class="inv-vacio">No hay reales decretos ni reales decretos-leyes publicados '
                'desde el 29 de noviembre de 2026 en los datos guardados por La Tercera Cámara.</p>')
    partes = []
    for tipo, ancla, plural in ((RDL, "reales-decretos-leyes", "Reales decretos-leyes"),
                                (RD, "reales-decretos", "Reales decretos")):
        xs = [r for r in registros if r["tipo"] == tipo]
        partes.append(f'<h4 id="{ancla}">{plural} ({len(xs)})</h4>')
        if xs:
            partes.append(_tabla(xs, normas_dir, f"{plural}, del más reciente al más antiguo"))
        else:
            partes.append(f'<p class="inv-vacio">No hay {plural.lower()} publicados desde el '
                          '29 de noviembre de 2026 en los datos guardados por La Tercera Cámara.</p>')
    return "".join(partes)


def cuerpo(registros: list[dict], normas_dir: pathlib.Path, valor: str | None = None) -> str:
    gobierno = leg.estado_gobierno(valor)
    return (
        '<nav class="inv-indice" aria-label="En esta página"><ul>'
        '<li><a href="#camino-investidura">Camino a la investidura</a></li>'
        '<li><a href="#gobierno-funciones">Gobierno en funciones</a></li>'
        '<li><a href="#decretos">Reales decretos y reales decretos-leyes</a></li>'
        '</ul></nav>'
        '<section id="camino-investidura" aria-labelledby="camino-h">'
        '<h2 class="rotulo" id="camino-h">Camino a la investidura</h2>'
        '<p>La investidura es la votación en la que el Congreso decide si da su confianza a la '
        'persona propuesta para presidir el Gobierno. El Rey propone; los diputados votan. '
        'Sin esa confianza no hay nombramiento, por mucho que cada partido cuente los escaños a su manera.</p>'
        '<ol>'
        '<li>En la primera votación hace falta la mayoría absoluta del Congreso.</li>'
        '<li>Si no se alcanza, la misma propuesta se vuelve a votar cuarenta y ocho horas después '
        'de la anterior. Entonces basta la mayoría simple.</li>'
        '<li>Si tampoco así se otorga la confianza, se tramitan sucesivas propuestas con el mismo procedimiento.</li>'
        '<li>Según el artículo 99.5, si transcurren dos meses a partir de la primera votación de '
        'investidura sin que ningún candidato obtenga la confianza del Congreso, el Rey disuelve '
        'ambas Cámaras y convoca nuevas elecciones con el refrendo del Presidente del Congreso.</li>'
        '</ol>'
        '<h3>Artículo 99 de la Constitución Española</h3>'
        + _cita(ART_99, URL_99, "Artículo 99 de la Constitución Española, texto consolidado en el BOE", "cita-99")
        + '<h3>Hitos de la XVI Legislatura</h3>'
        + cronologia(valor)
        + '</section>'
        '<section id="gobierno-funciones" aria-labelledby="funciones-h">'
        '<h2 class="rotulo" id="funciones-h">Gobierno en funciones</h2>'
        + (f"<p>{_esc(gobierno)}</p>" if gobierno else "")
        + '<p>El Gobierno cesa tras las elecciones generales, pero sigue despachando hasta que toma '
        'posesión el nuevo, según el '
        + _oficial(URL_101, "artículo 101 de la Constitución Española")
        + '. Mientras tanto se limita al despacho ordinario de los asuntos públicos. Solo puede '
        'adoptar otras medidas en casos de urgencia debidamente acreditados o por razones de interés '
        'general cuya acreditación expresa lo justifique. No puede aprobar el Proyecto de Ley de '
        'Presupuestos Generales del Estado ni presentar proyectos de ley al Congreso o al Senado. '
        'Estos límites se aplican a todo Gobierno en funciones, sea del partido que sea.</p>'
        '<h3>Artículo 21 de la Ley 50/1997, del Gobierno</h3>'
        + _cita(ART_21, URL_21, "Artículo 21 de la Ley 50/1997, del Gobierno, texto consolidado en el BOE", "cita-21")
        + '<h3 id="decretos">Reales decretos y reales decretos-leyes publicados desde el 29 de noviembre de 2026</h3>'
        '<p>La fecha es la de publicación en el BOE. Algunos reales decretos publicados desde ese día '
        'se aprobaron antes de las elecciones: la fecha de aprobación figura en su título oficial.</p>'
        '<p class="inv-nota">La lista reúne las disposiciones guardadas por La Tercera Cámara en sus '
        'ediciones diarias, resúmenes semanales, nombramientos y ceses, y disposiciones por provincia. '
        'No incluye todo lo publicado en el BOE.</p>'
        + listado(registros, normas_dir)
        + '</section>'
        '<p class="inv-volver"><a href="/">Portada</a> · <a href="/diputados/">Diputados</a> · '
        '<a href="/elecciones/2026/">Elecciones del 29-N</a> · <a href="/normas/">Normas</a></p>'
    )


def generar_paginas(h: dict, dias: list[dict] | None = None,
                    complementarios: list[dict] | None = None,
                    valor: str | None = None) -> list[dict]:
    raiz = pathlib.Path(h["raiz"])
    normas_dir = pathlib.Path(h.get("normas_dir") or raiz / "normas")
    registros = seleccionar(dias, complementarios)
    url = h["site_url"] + "investidura/"
    lastmod = max([REVISION] + [r["fecha"] for r in registros])
    titulo = "Investidura y Gobierno en funciones"
    h["pagina_suelta"](h["plantilla"], raiz / "investidura", "index.html", {
        "TITLE": _esc(titulo + " | La Tercera Cámara"),
        "META_DESC": _esc("Cómo se elige a la Presidencia del Gobierno según el artículo 99 de la "
                          "Constitución, qué puede hacer el Gobierno en funciones y qué reales "
                          "decretos se han publicado desde las elecciones del 29-N."),
        "CANONICAL": url,
        "JSONLD": h["jsonld_script"]([{"@type": "WebPage", "url": url, "name": titulo,
                                       "inLanguage": "es-ES", "dateModified": lastmod}]),
        "EDITION_DATE": _esc(f"Actualizado el {h['fmt_date_es'](lastmod)}"),
        "MIGA": '<a href="/">Portada</a> › <a href="/diputados/">Diputados</a> › '
                '<span aria-current="page">Investidura</span>',
        "KICKER": _esc("Cortes Generales · " + leg.NUEVA),
        "HEADLINE": _esc(titulo),
        "STANDFIRST": _esc("Cómo vota el Congreso a la Presidencia del Gobierno y qué límites tiene "
                           "el Gobierno que sigue en su puesto mientras llega el nuevo."),
        "FICHA": "",
        "CUERPO": '<div class="inv-pagina">' + cuerpo(registros, normas_dir, valor) + "</div>",
        "FUENTE": "Fuentes: " + _oficial(URL_99, "Constitución Española") + " y "
                  + _oficial(URL_21, "Ley 50/1997, del Gobierno")
                  + ", en el BOE; disposiciones del BOE guardadas por La Tercera Cámara.",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    return [{"url": url, "lastmod": lastmod}]
