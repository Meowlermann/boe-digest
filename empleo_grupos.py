"""PR-E4: páginas por grupo (A1–C2) y grandes ámbitos de empleo público.

Hubs evergreen en /empleo/:
  /empleo/grupo-a1.html, grupo-a2.html, grupo-c1.html, grupo-c2.html
  (grupo-b.html solo si tiene contenido real: MIN_B convocatorias o más)
  /empleo/ambito-<slug>.html para los ámbitos de AMBITOS.

Todo es determinista y sale de lo que ya guarda el estado (departamento,
título y campos verificados): sin red, sin LLM, sin calcular fechas ni plazos.

Grupos: solo el grupo/subgrupo EBEP que la propia convocatoria dice en su
título (empleo_campos.activos → «grupo», la misma regla estricta de PR-E2).
Salvo una lista cerrada de cuerpos estatales comprobados uno a uno, no se deduce del nombre de la escala: «Escala Auxiliar de
Archivos» puede ser C1 y el personal laboral o estatutario tiene grupos
propios. Lo que no consta, no se clasifica.

Ámbitos: por departamento convocante y, en Justicia, por el cuerpo o la
materia del título (Carrera Judicial, Fiscal, Letrados de la Administración
de Justicia, notarios, registradores), siempre dentro de la familia «estado».
"""

from __future__ import annotations

import re

import empleo_campos
import empleo_sueldos

MIN_B = 3          # grupo B: página propia solo con al menos estas convocatorias
MAX_FILAS = 60     # tope de filas por hub (lo más reciente primero)

GRUPOS_SIEMPRE = ("A1", "A2", "C1", "C2")

# Qué titulación pide cada grupo, en lenguaje llano (EBEP, art. 76).
NIVEL_GRUPO = {
    "A1": "Para entrar se pide, como regla general, un título universitario de Grado; es el nivel con el sueldo base más alto.",
    "A2": "Para entrar se pide, como regla general, un título universitario de Grado.",
    "B": "Para entrar se pide el título de Técnico Superior de Formación Profesional.",
    "C1": "Para entrar se pide, como regla general, el título de Bachiller o de Técnico de Formación Profesional.",
    "C2": "Para entrar se pide, como regla general, el título de Graduado en Educación Secundaria Obligatoria.",
}

EJEMPLOS_GRUPO = {
    "A1": "Por ejemplo, cuerpos superiores de la Administración y escalas técnicas superiores de las universidades.",
    "A2": "Por ejemplo, cuerpos de gestión, ingenierías técnicas y escalas de gestión de las universidades.",
    "B": "Por ejemplo, técnicos superiores de Formación Profesional.",
    "C1": "Por ejemplo, cuerpos administrativos y escalas administrativas de las universidades.",
    "C2": "Por ejemplo, cuerpos auxiliares y escalas auxiliares de las universidades.",
}


def nombre_grupo(c: str) -> str:
    return "Grupo B" if c == "B" else f"Grupo {c}"


def archivo_grupo(c: str) -> str:
    return f"grupo-{c.lower()}.html"


# Cuerpos y escalas estatales cuyo grupo está comprobado en el texto oficial
# de sus convocatorias del BOE (24-12-2026): el texto dice el subgrupo o, en
# las bases comunes de la AGE, pide la titulación del grupo según la
# equivalencia de la disposición transitoria tercera del EBEP (antiguo grupo
# A = A1, B = A2, C = C1, D = C2). Solo se aplica a la familia «estado» y
# solo si casa UN cuerpo. No se incluyen cuerpos de varios grupos (p. ej.
# «Cuerpos de la Administración General del Estado»), personal laboral ni
# categorías estatutarias con varios subgrupos.
CUERPOS_ESTADO = (
    ("A1", r"cuerpo superior de inspectores de hacienda del estado"),
    ("A1", r"escala de cientificos superiores de la defensa"),
    ("A1", r"escala de medicos inspectores del cuerpo de inspeccion sanitaria"),
    ("A1", r"\bcarrera diplomatica\b"),
    ("A1", r"cuerpo de medicos titulares\b"),
    ("A1", r"cuerpo de farmaceuticos titulares\b"),
    ("A1", r"escala de titulados superiores del instituto nacional de seguridad"),
    ("A1", r"cuerpo de astronomos\b"),
    ("A1", r"escala superior de especialistas en transporte"),
    ("A1", r"cuerpo de ingenieros geografos\b"),
    ("A1", r"cuerpo superior de tecnicos de instituciones penitenciarias"),
    ("A1", r"cuerpo facultativo de sanidad penitenciaria"),
    ("A2", r"cuerpo de ingenieros tecnicos de obras publicas"),
    ("A2", r"cuerpo de ingenieros tecnicos de arsenales"),
    ("A2", r"cuerpo de ingenieros tecnicos en especialidades agricolas"),
    ("A2", r"cuerpo de ingenieros tecnicos en topografia"),
    ("A2", r"escala de titulados de escuelas tecnicas de grado medio"),
    ("A2", r"escala de gestion de organismos autonomos"),
    ("A2", r"cuerpo especial de instituciones penitenciarias"),
    ("A2", r"cuerpo de enfermeros de instituciones penitenciarias"),
    ("C1", r"cuerpo administrativo de la administracion de la seguridad social"),
    ("C1", r"cuerpo general administrativo de la administracion del estado"),
    ("C1", r"cuerpo de maestros de arsenales"),
    ("C1", r"escala auxiliar de archivos, bibliotecas y museos"),
    ("C2", r"cuerpo de oficiales de arsenales"),
    ("A2", r"cuerpo tecnico de hacienda\b"),
    ("C1", r"cuerpo de ayudantes de instituciones penitenciarias"),
    ("A1", r"cuerpo de abogados del estado"),
    ("A1", r"cuerpo superior de inspectores de trabajo y seguridad social"),
    ("A1", r"cuerpo superior de interventores y auditores del estado"),
)

# «Subgrupos A2, C1 y C2» (plural) en el título: varios grupos a la vez.
RE_SUBGRUPOS = re.compile(r"\bsubgrupos\s+((?:[abc][12]|b)(?:\s*(?:,|y|e)\s*(?:[abc][12]|b)\b)+)", re.I)


def grupos_de(reg: dict) -> list[str]:
    """Grupos/subgrupos EBEP verificados de la convocatoria, o [].

    1. El grupo que dice el título (empleo_campos.activos, regla de PR-E2).
    2. «Subgrupos X, Y y Z» en el título.
    3. Cuerpo estatal de CUERPOS_ESTADO, solo en la familia «estado».
    Si el título nombra un grupo y el cuerpo dice otro, no se clasifica."""
    titulo = reg.get("titulo") or ""
    gs = empleo_sueldos.grupos_de_ficha(empleo_campos.activos(reg).get("grupo"))
    if not gs:
        m = RE_SUBGRUPOS.search(empleo_campos.plano(titulo))
        if m:
            gs = [g for g in empleo_sueldos.ORDEN
                  if g in {x.upper() for x in re.findall(r"\b([abc][12]|b)\b", m.group(1), re.I)}]
    cuerpo: list[str] = []
    if empleo_campos.familia(reg) == "estado":
        p = empleo_campos.plano(titulo)
        cuerpo = sorted({g for g, pat in CUERPOS_ESTADO if re.search(pat, p)},
                        key=empleo_sueldos.ORDEN.index)
        if len(cuerpo) > 1:
            return []          # dos cuerpos de grupos distintos: ambiguo
    if gs and cuerpo and gs != cuerpo:
        return []
    return gs or cuerpo


# ------------------------------------------------------------------ ámbitos

def _p(r: dict) -> str:
    return empleo_campos.plano(f"{r.get('epi') or ''} {r.get('titulo') or ''}")


RE_JUSTICIA = re.compile(
    r"carrera judicial|carrera fiscal|ministerio fiscal|letrados? de la administracion de justicia|"
    r"\bnotari[oa]s?\b|\bnotarias\b|registrador|abogados? del estado|medicos? forenses?|"
    r"gestion procesal|tramitacion procesal|auxilio judicial")


def _justicia(r: dict) -> bool:
    d = (r.get("dept") or "").upper()
    if d == "CONSEJO GENERAL DEL PODER JUDICIAL":
        return True
    if d.startswith("MINISTERIO") and "JUSTICIA" in d:
        return bool(RE_JUSTICIA.search(_p(r)))
    return False


def _dept(nombre: str):
    return lambda r: (r.get("dept") or "").upper() == nombre


def _seguridad(r: dict) -> bool:
    return (r.get("dept") or "").upper() in ("MINISTERIO DE DEFENSA", "MINISTERIO DEL INTERIOR")


AMBITOS = (
    {"slug": "justicia", "nombre": "Justicia", "titulo": "Oposiciones de Justicia",
     "regla": _justicia,
     "explica": "Convocatorias de la carrera judicial y fiscal, de letrados del Tribunal Supremo, "
                "de notarías y de registros de la propiedad, mercantiles y de bienes muebles.",
     "ojo": "Algunas de estas convocatorias son concursos entre quienes ya pertenecen al cuerpo "
            "(jueces, magistrados, notarios o registradores), no oposiciones de ingreso."},
    {"slug": "hacienda", "nombre": "Hacienda", "titulo": "Oposiciones de Hacienda y Agencia Tributaria",
     "regla": _dept("MINISTERIO DE HACIENDA"),
     "explica": "Convocatorias del Ministerio de Hacienda y de la Agencia Tributaria: inspectores y "
                "técnicos de Hacienda, agentes de la Hacienda Pública y personal laboral.",
     "ojo": ""},
    {"slug": "sanidad", "nombre": "Sanidad", "titulo": "Oposiciones de Sanidad",
     "regla": _dept("MINISTERIO DE SANIDAD"),
     "explica": "Convocatorias del Ministerio de Sanidad y del Instituto Nacional de Gestión Sanitaria: "
                "personal estatutario de los servicios de salud, médicos y farmacéuticos titulares.",
     "ojo": "El personal estatutario tiene su propia clasificación por categorías, distinta de los "
            "grupos de funcionarios."},
    {"slug": "seguridad-defensa", "nombre": "Seguridad y Defensa", "titulo": "Oposiciones de Seguridad y Defensa",
     "regla": _seguridad,
     "explica": "Convocatorias de los Ministerios de Defensa y del Interior: Fuerzas Armadas, Guardia "
                "Civil, Instituciones Penitenciarias y personal civil y sanitario de Defensa.",
     "ojo": ""},
    {"slug": "universidades", "nombre": "Universidades", "titulo": "Oposiciones y concursos de universidades",
     "regla": lambda r: empleo_campos.familia(r) == "universidad",
     "explica": "Convocatorias de las universidades públicas: concursos de acceso a plazas de "
                "profesorado (cuerpos docentes universitarios) y plazas de personal de "
                "administración y servicios.",
     "ojo": ""},
)


def archivo_ambito(slug: str) -> str:
    return f"ambito-{slug}.html"


def ambitos_de(reg: dict) -> list[str]:
    """Slugs de los ámbitos a los que pertenece la convocatoria (0 o 1)."""
    if empleo_campos.familia(reg) == "autonomica":
        return []
    return [a["slug"] for a in AMBITOS if a["regla"](reg)]


# Anuncios que no abren una convocatoria nueva: fecha de examen, normas de
# concursos posteriores.
RE_NO_ABIERTA = re.compile(r"\banuncia la fecha|\bestablecen las normas", re.I)
# Provisión de puestos entre personal que ya es funcionario o militar, no oposiciones
# abiertas: «vacante en los órganos judiciales de la jurisdicción militar» (solo pueden
# pedirla auditores militares en servicio activo) y cualquier plaza de «nombramiento
# discrecional». Regla por texto, sin identificadores del BOE.
RE_PROVISION_INTERNA = re.compile(
    r"\bvacantes?\b[^.]{0,80}\bjurisdiccion militar\b|\bnombramiento discrecional\b")


def es_provision_interna(r: dict) -> bool:
    """True si la disposición cubre un puesto entre personal en activo (no es acceso abierto)."""
    texto = " ".join(empleo_campos.plano(r.get(k) or "") for k in ("titulo", "epi"))
    return bool(RE_PROVISION_INTERNA.search(texto))


def base(regs: list[dict], tiene_ficha, es_convocatoria) -> list[dict]:
    """Convocatorias con ficha propia que son oferta real y abierta: sin
    anulaciones ni desiertas (fuera_de_abiertos) y sin listas, rectificaciones
    ni relaciones de aprobados (es_convocatoria). Más recientes primero."""
    out = [r for r in regs
           if r.get("tipo") == "convocatoria"
           and tiene_ficha(r)
           and not empleo_campos.fuera_de_abiertos(r)
           and es_convocatoria(r)
           and not RE_NO_ABIERTA.search(empleo_campos.plano(r.get("titulo") or ""))
           and not es_provision_interna(r)]
    return sorted(out, key=lambda r: (r["fecha"], r.get("id", "")), reverse=True)


def reparto(bs: list[dict]) -> tuple[dict, dict, list[str]]:
    """({grupo: [regs]}, {slug_ambito: [regs]}, grupos con página)."""
    por_grupo: dict = {c: [] for c in empleo_sueldos.ORDEN if c != "AP"}
    por_ambito: dict = {a["slug"]: [] for a in AMBITOS}
    for r in bs:
        for g in grupos_de(r):
            if g in por_grupo:
                por_grupo[g].append(r)
        for s in ambitos_de(r):
            por_ambito[s].append(r)
    grupos = list(GRUPOS_SIEMPRE)
    if len(por_grupo["B"]) >= MIN_B:
        grupos.insert(2, "B")
    orden = ("A1", "A2", "B", "C1", "C2")
    return por_grupo, por_ambito, [g for g in orden if g in grupos]


# ------------------------------------------------------------------ páginas

def _euros_rango(a: str, b: str) -> str:
    return a if a == b else f"{a} – {b}"


def resumen_salarial_grupo(c: str, esc, sueldos_existe: bool = True) -> str:
    """Resumen salarial oficial del grupo con las cifras de empleo_sueldos
    (PR-E3). Enlace a la guía solo si la guía existe en esta versión."""
    r = empleo_sueldos.resumen_grupo(c)
    nombre = nombre_grupo(c)
    nota_brutos = "Son importes brutos de las tablas oficiales de Hacienda."
    enlace = (f'{nota_brutos} <a href="{empleo_sueldos.url_sueldos_grupo(c)[len("/empleo/"):]}">'
              f'Ver el detalle del sueldo del {esc(nombre)} →</a>' if sueldos_existe else
              nota_brutos)
    return (
        f'<section class="em-hub-sueldo" aria-labelledby="em-hub-sueldo-t">'
        f'<h2 id="em-hub-sueldo-t">Sueldo oficial del {esc(nombre)} en {r["anio"]}</h2>'
        '<dl class="em-hub-dl">'
        f'<dt>Sueldo base anual</dt><dd>{r["anual_txt"]} (14 pagas)</dd>'
        f'<dt>Sueldo base mensual</dt><dd>{r["mensual_txt"]}</dd>'
        f'<dt>Paga extra</dt><dd>{r["extra_txt"]} de sueldo base en cada una de las 2 pagas extra</dd>'
        f'<dt>Complemento de destino anual</dt><dd>{_euros_rango(r["destino_min_txt"], r["destino_max_txt"])} '
        f'(niveles {r["nivel_min"]} a {r["nivel_max"]})</dd>'
        '</dl>'
        f'<p class="aside-note">{esc(empleo_sueldos.AVISO)} {enlace}</p>'
        '</section>')


def resumen_salarial_ambito(grupos: list[str], esc, sueldos_existe: bool = True) -> str:
    if sueldos_existe:
        enl = (f'<a href="{empleo_sueldos.RUTA[len("/empleo/"):]}">'
               'Sueldos de funcionarios por grupo: cifras oficiales →</a>')
    else:
        enl = ""
    if grupos:
        cuales = (" Entre las convocatorias de esta página que indican su grupo hay de "
                  + ", ".join(nombre_grupo(g) for g in grupos[:-1])
                  + (" y " if len(grupos) > 1 else "") + nombre_grupo(grupos[-1]) + ".")
    else:
        cuales = ""
    return (
        '<section class="em-hub-sueldo" aria-labelledby="em-hub-sueldo-t">'
        '<h2 id="em-hub-sueldo-t">Sueldo</h2>'
        '<p>El sueldo de un funcionario depende sobre todo de su grupo y de su puesto. '
        f'Cada grupo tiene un sueldo base oficial.{esc(cuales)} '
        'El complemento específico, la productividad y otros complementos dependen de cada puesto.</p>'
        + (f'<p>{enl}</p>' if enl else "")
        + '</section>')


def _lista(filas: list[dict], fila_lista, vacio: str) -> str:
    if not filas:
        return f'<p>{vacio}</p>'
    aviso = ""
    if len(filas) > MAX_FILAS:
        aviso = (f'<p class="aside-note em-hub-tope">Mostrando las {MAX_FILAS} más recientes '
                 f'de {len(filas)}.</p>')
    return aviso + ('<div class="tr-ix-em-filas"><ul class="ix-lista">'
            + "".join(fila_lista(r, True) for r in filas[:MAX_FILAS]) + '</ul></div>')


def _otros_hubs(actual: str, grupos: list[str], esc) -> str:
    items = []
    for g in grupos:
        a = archivo_grupo(g)
        if a != actual:
            items.append(f'<li><a href="{a}">{esc(nombre_grupo(g))} →</a></li>')
    for am in AMBITOS:
        a = archivo_ambito(am["slug"])
        if a != actual:
            items.append(f'<li><a href="{a}">{esc(am["nombre"])} →</a></li>')
    return ('<nav class="em-hub-otros" aria-labelledby="em-hub-otros-t">'
            '<h2 id="em-hub-otros-t">Otras páginas de empleo público</h2>'
            f'<ul class="ix-lista tr-ix-em-lista em-hub-accesos">{"".join(items)}</ul>'
            '<p><a href="sueldos-funcionarios.html">Sueldos de funcionarios por grupo (A1–C2): '
            'cifras oficiales →</a></p>'
            '<p><a href="./">Todas las oposiciones y concursos del BOE →</a></p></nav>')


def accesos_portada(grupos: list[str], esc) -> str:
    """Bloque compacto de /empleo/: grupos y ámbitos en lista ligera con flecha."""
    gs = "".join(f'<li><a href="{archivo_grupo(g)}">{esc(nombre_grupo(g))} →</a></li>' for g in grupos)
    ams = "".join(f'<li><a href="{archivo_ambito(a["slug"])}">{esc(a["nombre"])} →</a></li>' for a in AMBITOS)
    return ('<section class="em-hub-accesos-sec" aria-labelledby="em-grupos-ambitos">'
            '<h2 id="em-grupos-ambitos">Por grupo y por ámbito</h2>'
            '<p>Oposiciones según el grupo de funcionarios (la titulación que se pide) o según el ámbito.</p>'
            '<div class="em-hub-dos">'
            f'<div><h3>Por grupo</h3><ul class="ix-lista tr-ix-em-lista em-hub-accesos">{gs}</ul></div>'
            f'<div><h3>Por ámbito</h3><ul class="ix-lista tr-ix-em-lista em-hub-accesos">{ams}</ul></div>'
            '</div></section>')


def generar(h: dict, regs: list[dict], fila_lista, tiene_ficha, es_convocatoria,
            ref: str, fecha_es, sueldos_existe: bool = False) -> tuple[list, str, dict]:
    """Pinta los hubs y devuelve (salidas, html de accesos para /empleo/, recuentos)."""
    esc, attr = h["esc_html"], h["esc_attr"]
    carpeta, site = h["carpeta"], h["site_url"]
    bs = base(regs, tiene_ficha, es_convocatoria)
    por_grupo, por_ambito, grupos = reparto(bs)
    salidas = []
    plantilla_idx = h["plantilla"].replace(f'<meta name="robots" content="noindex, follow">',
                                           '<meta name="robots" content="index, follow">', 1)

    def pintar(nombre, titulo, desc, h1, entradilla, miga_final, cuerpo, filas):
        url = f"{site}empleo/{nombre}"
        lastmod = max((r["fecha"] for r in filas), default=ref)
        miga = (f'<a href="../">Portada</a> › <a href="./">Empleo público</a> › '
                f'<span aria-current="page">{esc(miga_final)}</span>')
        jsonld = h["jsonld_script"]([
            {"@type": "WebPage", "url": url, "name": h1, "description": desc, "inLanguage": "es-ES",
             "dateModified": lastmod,
             "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara", "url": site}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Portada", "item": site},
                {"@type": "ListItem", "position": 2, "name": "Empleo público", "item": f"{site}empleo/"},
                {"@type": "ListItem", "position": 3, "name": miga_final, "item": url},
            ]},
        ])
        h["pagina_suelta"](plantilla_idx, carpeta, nombre, {
            "TITLE": esc(f"{titulo} | La Tercera Cámara"),
            "META_DESC": attr(desc),
            "CANONICAL": url,
            "JSONLD": jsonld,
            # Cabecera: la fecha de actualización del catálogo, la misma que en /empleo/ (no la
            # de la última convocatoria de este grupo o ámbito).
            "EDITION_DATE": esc(f"Datos al {fecha_es(ref)}"),
            "MIGA": miga,
            "KICKER": "Empleo público · Oposiciones del BOE",
            "HEADLINE": esc(h1),
            "STANDFIRST": esc(entradilla),
            "FICHA": "",
            "CUERPO": cuerpo,
            "FUENTE": ("Fuente: las convocatorias de oposiciones y concursos publicadas en el BOE y las "
                       "tablas oficiales de retribuciones de la Dirección General de Costes de Personal "
                       "(Ministerio de Hacienda). El texto oficial es el publicado en boe.es."),
            "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
        })
        salidas.append({"url": url, "lastmod": lastmod, "indexable": True})

    for g in grupos:
        filas = por_grupo[g]
        ng = nombre_grupo(g)
        etiqueta = "grupo B" if g == "B" else f"grupo {g}"
        h1 = f"Oposiciones del {etiqueta}"
        entradilla = (f"{NIVEL_GRUPO[g]} "
                      "Aquí, las convocatorias recientes que indican ese grupo y su sueldo oficial.")
        n = len(filas)
        cuenta = (f"{n} convocatoria{'s' if n != 1 else ''} reciente{'s' if n != 1 else ''}"
                  if n else "ninguna convocatoria reciente")
        cuerpo = (
            '<div class="em-hub">'
            f'<p>{esc(EJEMPLOS_GRUPO[g])} Los grupos y subgrupos son los del Estatuto Básico del '
            'Empleado Público.</p>'
            + resumen_salarial_grupo(g, esc, sueldos_existe)
            + f'<section aria-labelledby="em-hub-lista-t"><h2 id="em-hub-lista-t">Convocatorias recientes del {esc(etiqueta)}</h2>'
            f'<p>Solo aparecen las convocatorias en las que consta el {esc(etiqueta)}: {cuenta}. '
            'Muchas convocatorias no dicen su grupo en el título; esas siguen en '
            '<a href="./">Empleo público</a> y en las páginas por provincia.</p>'
            + _lista(filas, fila_lista, f'Ahora mismo no hay convocatorias recientes que indiquen el {esc(etiqueta)}.')
            + '<p class="aside-note">El plazo de cada convocatoria es el que dice el BOE; '
            'consúltalo siempre en el texto oficial. Aquí nunca se calculan fechas límite.</p>'
            '</section>'
            + _otros_hubs(archivo_grupo(g), grupos, esc)
            + '</div>')
        pintar(archivo_grupo(g), f"{h1}: convocatorias y sueldo",
               f"Oposiciones del {etiqueta}: qué titulación se pide, sueldo oficial de {empleo_sueldos.FUENTE['anio']} "
               "y convocatorias recientes publicadas en el BOE.",
               h1, entradilla, ng, cuerpo, filas)

    for am in AMBITOS:
        filas = por_ambito[am["slug"]]
        presentes = [g for g in empleo_sueldos.ORDEN if any(g in grupos_de(r) for r in filas)]
        n = len(filas)
        cuerpo = (
            '<div class="em-hub">'
            + (f'<p class="aside-note">{esc(am["ojo"])}</p>' if am["ojo"] else "")
            + resumen_salarial_ambito(presentes, esc, sueldos_existe)
            + f'<section aria-labelledby="em-hub-lista-t"><h2 id="em-hub-lista-t">Convocatorias recientes de {esc(am["nombre"])}</h2>'
            f'<p>{n} convocatoria{"s" if n != 1 else ""} reciente{"s" if n != 1 else ""}, de la más nueva a la más antigua.</p>'
            + _lista(filas, fila_lista, "Ahora mismo no hay convocatorias recientes de este ámbito.")
            + '<p class="aside-note">El plazo de cada convocatoria es el que dice el BOE; '
            'consúltalo siempre en el texto oficial. Aquí nunca se calculan fechas límite.</p>'
            '</section>'
            + _otros_hubs(archivo_ambito(am["slug"]), grupos, esc)
            + '</div>')
        pintar(archivo_ambito(am["slug"]), f"{am['titulo']}: convocatorias recientes",
               f"{am['titulo']} publicadas en el BOE: convocatorias recientes con su ficha y el "
               "sueldo oficial de los funcionarios por grupo.",
               am["titulo"], am["explica"], am["nombre"], cuerpo, filas)

    recuentos = {"grupos": {g: len(por_grupo[g]) for g in grupos},
                 "ambitos": {s: len(v) for s, v in por_ambito.items()}, "base": len(bs)}
    return salidas, accesos_portada(grupos, esc), recuentos
