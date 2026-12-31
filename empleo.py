"""Empleo público (TC-013, v1): la sección II.B del BOE, «Oposiciones y concursos».

Determinista y sin red propia. Tres piezas:

  1. extraer(entradas, fecha): TODAS las disposiciones II.B del sumario (por
     identificador BOE, sin filtrar por tipo ni deduplicar por título: dos
     acuerdos del CGPJ con el mismo título son dos convocatorias), con un tipo
     deducido del título y del epígrafe, el organismo convocante y las
     provincias que el título nombra (provincias.menciones).
  2. El estado state/empleo.json, indexado por identificador: reprocesar un
     día lo sustituye, nunca duplica. Se poda a VENTANA_ESTADO días.
  3. generar_paginas(h): /empleo/ (últimos días), una ficha por organismo
     convocante (departamento del sumario) y una por provincia, cada una con su
     canal Atom (misma ruta, .xml). Cada disposición enlaza al BOE.

Fuera de v1: boletines autonómicos, una ficha por convocatoria (plazos,
plazas, temario) y el JSON-LD JobPosting: una oposición no es una oferta de
empleo al uso (no hay salario ni empleador únicos en el título) y Google
penaliza el JobPosting incompleto. Hasta que se decida, cada página declara
CollectionPage + ItemList con los enlaces al BOE.

Personas: el título de la II.B casi nunca nombra a nadie; si lo hace es el
BOE quien lo publica y por su función pública. No se lee el texto.
"""

from __future__ import annotations

import html
import datetime as dt
import json
import pathlib
import re
import time
import unicodedata

import empleo_campos
import empleo_sueldos
import empleo_grupos
import empleo_cuerpos
import empleo_rpt

ROOT = pathlib.Path(__file__).parent
ESTADO = ROOT / "state" / "empleo.json"
VERSION = 1
# Versión de la lectura del texto: sube cuando detalle() extrae algo nuevo,
# para que enriquecer() relea lo leído con una versión anterior (1 = antes de
# los campos de #45; 2 = antes de los puestos de provisión; 3 = antes del nombre sobre «Código de puesto», 22467). Lo que ya está
# al día no se relee.
LECTURA = 4
# Versión de lectura para convocatorias estatales/universitarias (PR-E2):
# permite releer solo estado y universidad sin tocar Local ni Provisión.
LECTURA_ESTADO = 5
SECCIONES = ("2B",)              # código de la II.B en la API de datos abiertos
VENTANA_ESTADO = 400             # días que guarda el estado (regla 7: nada crece sin límite)
VENTANA_PAGINAS = 90             # días que enseñan las fichas
DIAS_PORTADA = VENTANA_PAGINAS   # días que enseña /empleo/ (UX-3: los mismos que las fichas)
DIAS_FILTRO = 30                 # chip «Últimos N días» de /empleo/ (UX-3)
JS_FILTRO = "/assets/empleo.js"  # filtrado en cliente de /empleo/ (UX-3), <3 KB
MAX_FILAS = 300                  # tope de filas por página
PORTADA_ULTIMAS = 40             # PR-E1: últimas oposiciones que enseña /empleo/ (40–50)
PORTADA_ESTATALES = 28           # de ellas, como mucho estas estatales primero
PROVINCIAS_TOP = 12              # accesos visibles a las provincias con más convocatorias
# Se enseña la cita del plazo solo tras validarla a mano (TC-013, iteración 1).
# Las fichas por organismo de /empleo/ van en noindex (y fuera del sitemap):
# son listados del sumario sin valor propio.
ROBOTS = "noindex, follow"
# Indexables (van al sitemap): las fichas /empleo/provincia-*.html con al menos
# una convocatoria de proceso selectivo (tanda 1-A, 06-11-2026) y, desde la
# tanda E1 (13-11-2026), la página general /empleo/. Las fichas de provincia
# que solo tienen listas, tribunales o resultados siguen en noindex.
ROBOTS_PROVINCIA = "index, follow"
ROBOTS_INDEXABLE = ROBOTS_PROVINCIA

# Tipo de disposición, en orden de prioridad: la primera que encaja se queda.
# Se busca en título + epígrafe, sin tildes y en minúscula.
TIPOS = [
    ("admitidos", "Listas de admitidos y excluidos",
     r"admitid[oa]s|excluid[oa]s"),
    ("tribunal", "Tribunales y comisiones de selección",
     r"\btribunal(?:es)? (?:calificador|de selecci|que ha de)|comision de seleccion|"
     r"organo de seleccion|(?:nombra|designa|modifica)\w* (?:el|los|la) (?:tribunal|comision)|"
     # PR-E1: «se modifica la composición de Comisión evaluadora» (BOE-A-2026-26853).
     r"composicion (?:de(?:l| la| las| los)? )?(?:tribunal|comision)|comision(?:es)? evaluadora"),
    ("resultados", "Aprobados, resultados y adjudicaciones",
     r"aprobad[oa]s|han superado|superad[oa] el proceso|se resuelve|resuelve (?:el|la|parcialmente)|"
     r"adjudica|relacion definitiva de|nombra\w* funcionari"),
    ("provision", "Traslados y puestos para personal fijo",
     r"libre designacion|provision de puestos?|concurso (?:general|especifico|de traslados|de meritos)"),
    ("convocatoria", "Oposiciones y otras convocatorias de plazas",
     r"convoca|proceso selectivo|oposicion|concurso-oposicion|bolsa de (?:empleo|trabajo)|"
     r"plazas?\b"),
    ("otras", "Otros anuncios de empleo público", r""),
]
ETIQUETA_TIPO = {t: e for t, e, _r in TIPOS}
# Orden en que se enseñan los bloques en /empleo/ y sus fichas (UX-1).
ORDEN_ABIERTOS = ("convocatoria", "provision")
ORDEN_SEGUIMIENTO = ("admitidos", "tribunal", "resultados")
ORDEN_RESTO = ("otras",)
# A dónde lleva la nota de un listado recortado (rutas absolutas: sirven igual
# en el índice que en las fichas por organismo y provincia).
RSS_EMPLEO = "/empleo/index.xml"
ENLACE_ORGANISMOS = "/empleo/organismos.html"
ENLACE_PROVINCIAS = "/empleo/provincias.html"

DEPT_LOCAL = "ADMINISTRACIÓN LOCAL"
DEPT_UNIV = "UNIVERSIDADES"


def _plano(t: str) -> str:
    base = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return " ".join(base.split())


def slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _plano(t).lower()).strip("-")[:60] or "sin-nombre"


def tipo(titulo: str, epigrafe: str = "") -> str:
    t = (_plano(titulo) + " " + _plano(epigrafe)).lower()
    for clave, _et, rx in TIPOS:
        if not rx or re.search(rx, t):
            return clave
    return "otras"


# Regla de nombres de organismo (lenguaje llano, 31-10-2026). Determinista:
# - solo convierte si el nombre llega ENTERO en mayúsculas; si no, tal cual;
# - artículos, preposiciones y conjunciones en minúscula (salvo la primera);
# - siglas conocidas (SIGLAS), palabras con cifras («2030») y palabras sin
#   vocal («CSN») se dejan como están;
# - cada parte de «A-B» o «A/B» lleva su mayúscula;
# - ante cualquier carácter inesperado, el original (en la duda, lo del BOE).
MENORES = frozenset({"de", "del", "la", "las", "el", "los", "y", "e", "o", "u", "para", "con", "en",
                     "a", "al", "por", "sobre", "contra", "entre", "sin"})
SIGLAS = frozenset({"CNMC", "CSN", "CGPJ", "UNED", "CSIC", "AEAT", "SEPE", "INSS", "DGT", "BOE",
                    "UE", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI"})
RE_NOMBRE_OK = re.compile(r"^[A-ZÁÉÍÓÚÜÑÇÀÈÒÏ0-9 ,.\-/'·()]+$")


def _palabra(p: str, primera: bool) -> str:
    if not p:
        return p
    if not primera and p.lower().strip(",.()") in MENORES:
        return p.lower()
    if p.strip(",.()") in SIGLAS or any(ch.isdigit() for ch in p) or \
            not re.search(r"[AEIOUÁÉÍÓÚÜÀÈÒÏ]", p):
        return p
    for sep in ("-", "/"):
        if sep in p:
            return sep.join(_palabra(x, primera and i == 0) for i, x in enumerate(p.split(sep)))
    b = p.lower()
    nucleo = b.strip(",.()")
    if not primera and nucleo in MENORES:
        return b
    i = len(b) - len(b.lstrip("(")) if b else 0
    return b[:i] + b[i:i + 1].upper() + b[i + 1:]


def nombre_dept(dept: str) -> str:
    """«MINISTERIO DEL INTERIOR» -> «Ministerio del Interior»; «CONSEJO DE
    SEGURIDAD NUCLEAR» -> «Consejo de Seguridad Nuclear». Ver la regla arriba."""
    d = " ".join((dept or "").split())
    if not d or d != d.upper() or not RE_NOMBRE_OK.match(d):
        return d
    return " ".join(_palabra(p, i == 0) for i, p in enumerate(d.split(" ")))


RE_UNIV = re.compile(r"\bde la (Universi(?:dad|tat|dade)\b[^,(]*?)(?:,| \()")


def nombre_organismo(reg: dict) -> str:
    """Quién convoca, en llano. Local: el órgano del título (lugar():
    «Tamarite de Litera», «Consorcio Provincial…»), o «Administración Local».
    Universidades: la universidad del título, o «Universidades». Resto: el
    departamento con la regla de mayúsculas."""
    d = reg.get("dept") or ""
    if d.upper() == DEPT_LOCAL:
        lg = empleo_campos.lugar(reg)
        m = empleo_campos.RE_ORGANO_LOCAL.search(reg.get("titulo") or "")
        if lg and m and m.group(1) in ("Ayuntamiento", "Concello", "Ajuntament"):
            return f"{m.group(1)} de {lg}"   # como el título: «Ajuntament de Olot»
        return lg or "Administración Local"
    if d.upper() == DEPT_UNIV:
        m = RE_UNIV.search(reg.get("titulo") or "")
        return m.group(1).strip() if m else "Universidades"
    return nombre_dept(d)


# ------------------------------------------------------------------ extracción

def entradas_de_sumario(datos: dict, secciones=SECCIONES) -> list[dict]:
    """Las entradas de las secciones pedidas de un data.sumario de la API, sin
    filtro ni deduplicado. Mismo formato que reproceso.sumario_api()."""
    import reproceso
    return reproceso.entradas_de_sumario(datos, secciones)


def extraer(entradas: list[dict], fecha_boe, log=print) -> list[dict]:
    """Una fila por disposición II.B con identificador BOE."""
    import provincias as pv
    fecha = fecha_boe.isoformat() if hasattr(fecha_boe, "isoformat") else str(fecha_boe)
    salida, vistos, sin_id = [], set(), 0
    for e in entradas or []:
        if str(e.get("codigo") or "") not in SECCIONES:
            continue
        ident = e.get("ident") or ""
        if not re.fullmatch(r"BOE-A-\d{4}-\d+", ident):
            sin_id += 1
            continue
        if ident in vistos:
            continue
        vistos.add(ident)
        titulo = " ".join((e.get("titulo") or "").split())
        epigrafe = " ".join((e.get("epigrafe") or "").split())
        dept = " ".join((e.get("dept") or "").split())
        reg = {"id": ident, "fecha": fecha, "titulo": titulo, "dept": dept, "epi": epigrafe,
               "tipo": tipo(titulo, epigrafe), "prov": sorted(pv.menciones(titulo))}
        url = e.get("url") or ""
        if url and url != url_boe(ident):
            reg["url"] = url
        salida.append(reg)
    log(f"empleo {fecha}: {len(salida)} disposiciones II.B" + (f"; {sin_id} sin identificador" if sin_id else ""))
    extraer.ultimos_descartes = {"sin identificador BOE": sin_id} if sin_id else {}
    return salida


extraer.ultimos_descartes = {}


def url_boe(ident: str) -> str:
    return f"https://www.boe.es/diario_boe/txt.php?id={ident}"


_RE_BOE_ID = re.compile(r"^BOE-A-\d{4}-\d+$")


FAMILIAS_FICHA = ("estado", "universidad", "autonomica")


def _de_organismo(org: str) -> str:
    """Contracción natural: «del Ministerio…», «de la Universidad…», «de las Cortes…»."""
    o = (org or "").strip()
    if not o:
        return ""
    if o.startswith(("Ministerio ", "Consejo ", "Tribunal ", "Instituto ", "Banco ", "Defensor ", "Boletín ")):
        return f"del {o}"
    if o.startswith(("Universidad ", "Universitat ", "Comunidad ", "Comunitat ", "Comisión ", "Agencia ",
                     "Junta ", "Generalitat ", "Diputación ", "Ciudad ")):
        return f"de la {o}"
    if o.startswith("Cortes "):
        return f"de las {o}"
    return f"de {o}"


def tiene_ficha(reg: dict) -> bool:
    """True si la disposición tiene ficha propia /empleo/BOE-A-YYYY-NNNNN.html.
    Convocatorias estatales, universitarias y autonómicas que sean oferta real."""
    return (reg.get("tipo") == "convocatoria"
            and not reg.get("no_oferta")
            and not empleo_campos.no_oferta(reg.get("titulo") or "")
            and empleo_campos.familia(reg) in FAMILIAS_FICHA
            and bool(_RE_BOE_ID.match(reg.get("id") or "")))


def url_ficha(reg: dict, site: str = "") -> str:
    """URL propia /empleo/BOE-A-YYYY-NNNNN.html (absoluta con site, relativa sin él)."""
    return f"{site}empleo/{reg['id']}.html" if site else f"{reg['id']}.html"


# ------------------------------------------------------- plazo y tipo de proceso
#
# Iteración 1 (TC-013): para las convocatorias se lee el texto de la disposición
# (txt.php: el BOE excluye /diario_boe/xml.php? entero en su robots.txt) y se
# cita LITERAL la frase del plazo de solicitudes. Nunca se calcula una fecha de
# cierre: el cómputo depende de hábiles/naturales, festivos y, a menudo, de otro
# boletín. Si la frase no se reconoce, no se muestra nada. Validado a mano sobre
# una muestra (ver la PR #38).

_NUM = (r"(?:\d+|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|"
        r"quince|dieciséis|veinte|veinticinco|treinta|cuarenta(?:\s+y\s+cinco)?)")
RE_PLAZO_DUR = re.compile(r"(?:dentro\s+de\s+los\s+(?=\S+\s+d[ií]as)|plazo\s+)(?:de\s+(?:presentaci[oó]n|admisi[oó]n)\s+de\s+(?:las\s+)?(?:solicitudes|instancias)"
                          r"(?:\s+de\s+participaci[oó]n)?(?:\s+ser[aá])?,?\s+)?(?:de\s+)?(?:los\s+)?" + _NUM +
                          r"\s+(?:d[ií]as|mes(?:es)?)\b", re.I)
RE_SOLICITUD = re.compile(r"solicitud|instancia", re.I)
RE_EXCLUIR = re.compile(r"recurso|retirar|alegaci|subsana|documentaci[oó]n|toma de posesi[oó]n|"
                        r"plazo m[aá]ximo|reclamaci|inscripci[oó]n", re.I)
RE_CABECERA = re.compile(r"^.{0,60}?\b\d+(?:\.\d+)+\.?\s+(?=[A-ZÁÉÍÓÚ])")
ANTES, DESPUES = 60, 240


def frases(texto):
    out, prof, ini = [], 0, 0
    for i, c in enumerate(texto):
        if c == "«":
            prof += 1
        elif c == "»":
            prof = max(0, prof - 1)
        elif (c == "." and prof == 0 and i + 2 < len(texto) and texto[i + 1] == " "
              and (texto[i + 2].isupper()
                   or (texto[i + 2].isdigit() and bool(re.match(r"\d+(?:\.\d+)*\.?\s+[A-ZÁÉÍÓÚ]", texto[i + 2:i + 16]))))
              and not re.search(r"\b(?:Sr|Sra|Excmo|Excma|Ilmo|Ilma|núm|art|D|Dña|Avda|C)$", texto[max(0, i - 6):i])):
            out.append(texto[ini:i + 1].strip())
            ini = i + 1
    if texto[ini:].strip():
        out.append(texto[ini:].strip())
    return out


def plazo_literal(texto):
    for f in frases(texto):
        m = RE_PLAZO_DUR.search(f)
        if not m or not RE_SOLICITUD.search(f) or RE_EXCLUIR.search(f[max(0, m.start() - 120):m.end() + 120]):
            continue
        f2 = RE_CABECERA.sub("", f)
        f2 = re.sub(r"^(?:\d+(?:\.\d+)*\.?|[a-z]\)|[A-ZÁÉÍÓÚ][a-záéíóú]+\.)\s+", "", f2)
        f2 = re.sub(r"\s+\d+(?:\.\d+)*\.?$", "", f2)
        m = RE_PLAZO_DUR.search(f2)
        ini = 0 if m.start() <= ANTES else m.start()
        cierre = f2.find("»", m.end())
        # «…en el «DOGC» o en el «BOE»»: la alternativa forma parte del plazo.
        while cierre >= 0 and re.match(r"\s+o (?:en )?(?:el|la) «", f2[cierre + 1:cierre + 15]):
            cierre = f2.find("»", f2.find("«", cierre + 1))
        fin = cierre + 1 if 0 <= cierre <= m.end() + DESPUES else min(len(f2), m.end() + DESPUES)
        if fin < len(f2) and f2[fin - 1] != "»":
            fin = f2.rindex(" ", 0, fin)
        if fin >= len(f2) - 1:
            fin = len(f2)
        cola_canal = (fin == cierre + 1 and cierre >= 0
                      and bool(re.match(r"\s+(?:a trav[eé]s|mediante|por medio|en la sede|en el registro|de acuerdo|conforme|dirigid)",
                                        f2[fin:fin + 40], re.I))
                      and not re.search(r"bolet[ií]n|diari|ultim[ao]\s+publicaci", _plano(f2[fin:fin + 120]).lower()))
        return ("[…] " if ini else "") + f2[ini:fin].strip().rstrip(",;:") + (" […]" if (fin < len(f2) and not cola_canal) else "")
    return None


PROCESOS = {"concurso-oposicion": "Concurso-oposición", "oposicion": "Oposición",
            "concurso": "Concurso", "libre designacion": "Libre designación"}
RE_PROCESO = re.compile(r"\b(?:sistema|procedimiento|turno)(?: selectivo)? (?:general )?(?:de (?:acceso libre,? (?:por|mediante) (?:el sistema de )?)?)?"
                        r"(concurso-oposicion|oposicion libre|oposicion|concurso de meritos|concurso|libre designacion)\b"
                        r"|\bpor (?:el sistema de )?(concurso-oposicion|oposicion|libre designacion)\b"
                        r"|\b(?:convoca|convocan|convocatoria (?:de|del|para))\w* (?:el |un |la )?(concurso)\b"
                        r"|\b(concurso) (?:general|especifico|de acceso|de traslados|para la provision)")
RE_SISTEMA_BASES = re.compile(r"proceso selectivo se realizara mediante el sistema de "
                              r"(concurso-oposicion|oposicion|concurso)\b,?( (?:para|en) (?:las personas|el turno|los aspirantes))?")
# «por la que se publica la convocatoria…» (universidades, AGE) SÍ es una
# convocatoria: antes se descartaba con «se publica» y su texto no se leía.
RE_NO_CONVOCATORIA = re.compile(r"correccion de errores|desiert|se modifica|modifican?\b|"
                                r"se publica(?!n?\s+(?:la\s+)?convocatoria)|amplia|"
                                r"anula|deja sin efecto|suspende", re.I)


def es_convocatoria(reg: dict) -> bool:
    """Solo de las convocatorias de verdad se lee el texto: no de listas,
    tribunales, correcciones, desiertas, modificaciones ni cursos."""
    if reg.get("tipo") not in ("convocatoria", "provision"):
        return False
    t = _plano(reg.get("titulo", "")).lower()
    return not RE_NO_CONVOCATORIA.search(t) and not re.search(r"\bcursos?\b", _plano(reg.get("epi", "")).lower())


def _procesos(texto: str) -> set:
    vistos = set()
    for m in RE_PROCESO.finditer(_plano(texto).lower()):
        p = next(g for g in m.groups() if g)
        p = {"oposicion libre": "oposicion", "concurso de meritos": "concurso"}.get(p, p)
        vistos.add(p)
    return vistos


def proceso(titulo: str, epigrafe: str, texto: str = "") -> str:
    """Tipo de proceso según epígrafe, título y, si no, el arranque del texto.
    Si no consta o hay varios distintos, cadena vacía (sin etiqueta)."""
    if "libre designacion" in _plano(epigrafe + " " + titulo).lower():
        return PROCESOS["libre designacion"]
    for fuente in (titulo, texto[:6000]):
        ps = _procesos(fuente)
        if len(ps) == 1:
            return PROCESOS[ps.pop()]
        if len(ps) > 1:
            return ""
    # Convocatorias largas de la AGE: «6.1 El proceso selectivo se realizará
    # mediante el sistema de oposición». Si distingue turnos («para las
    # personas…»), no hay etiqueta única.
    ps = set()
    for m in RE_SISTEMA_BASES.finditer(_plano(texto).lower()):
        if m.group(2):
            return ""
        ps.add(m.group(1))
    return PROCESOS[ps.pop()] if len(ps) == 1 else ""


# Turno LITERAL del arranque del texto («por el turno de promoción interna»,
# «por el turno de acceso libre», «en turno libre»). Solo si el texto nombra
# UN único turno; si nombra varios o ninguno, nada. Sin número: el número de
# plazas por turno solo sale de empleo_campos (Administración Local).
RE_TURNO_LIT = re.compile(r"\b(?:por|en|mediante)\s+(?:el\s+)?turno\s+(?:de\s+)?"
                          r"(acceso\s+libre|libre|promocion\s+interna)\b")


def turno_literal(texto: str) -> str:
    vistos = {("libre" if "libre" in m.group(1) else "promocion interna")
              for m in RE_TURNO_LIT.finditer(_plano(texto[:3000]).lower())}
    otros = re.search(r"\bturno\s+(?:de\s+)?(?:reserva|discapacidad|movilidad)|personas con discapacidad|"
                      r"cupo\s+de\s+reserva|reserva\s+del\s+\d",
                      _plano(texto[:3000]).lower())
    return vistos.pop() if len(vistos) == 1 and not otros else ""


def detalle(html: str, reg: dict) -> dict:
    """{'plazo': cita literal o ausente, 'proc': etiqueta o ausente, y lo que
    dé empleo_campos: 'campos' (dict) o 'no_oferta' (etiqueta)}. Todo
    opcional: un registro sin estas claves se pinta como antes."""
    from bs4 import BeautifulSoup
    cuerpo = BeautifulSoup(html, "html.parser").find(id="textoxslt")
    texto = " ".join(cuerpo.get_text(" ", strip=True).split()) if cuerpo else ""
    out = {}
    if cuerpo:
        out.update(empleo_campos.extraer_campos(reg, cuerpo.get_text("\n", strip=True), str(cuerpo)))
    pl = plazo_literal(texto) if texto else None
    if pl:
        out["plazo"] = pl
    pr = proceso(reg.get("titulo", ""), reg.get("epi", ""), texto)
    if pr:
        out["proc"] = pr
    tu = turno_literal(texto) if texto else ""
    if tu:
        out["turno"] = tu
    # Fecha literal del boletín del que cuenta el plazo. Se guarda siempre la
    # clave (vacía si no hay cita clara) para no releer el texto.
    bol = empleo_campos.boletin_del_plazo(pl or "")
    if bol:
        out["diario"] = empleo_campos.diario_literal(texto, bol) or {}
    return out


def url_texto(ident: str) -> str:
    return f"https://www.boe.es/diario_boe/txt.php?id={ident}"


_get = None


def usar_get(get) -> None:
    """El recolector (build.get: robots.txt del BOE y pausa mínima) que usa
    enriquecer() en el reprocesado. Sin él no se lee ningún texto."""
    global _get
    _get = get


def al_dia(anterior: dict) -> bool:
    """¿Lectura guardada con la versión actual? `leido: 1` (o True) es previa."""
    v = anterior.get("leido")
    if not (isinstance(v, int) and not isinstance(v, bool) and v >= LECTURA):
        return False
    # Tanda 6: plazo contado desde otro boletín y aún sin la fecha de ese
    # boletín ⇒ releer solo esa convocatoria (no se sube LECTURA).
    if "diario" not in anterior and empleo_campos.boletin_del_plazo(anterior.get("plazo") or ""):
        return False
    # PR-E2: releer solo convocatorias estatales/universitarias para campos_estado(),
    # sin tocar Local ni Provisión.
    if (anterior.get("dept")
            and anterior.get("tipo") == "convocatoria"
            and not anterior.get("no_oferta")
            and empleo_campos.familia(anterior) in FAMILIAS_FICHA
            and v < LECTURA_ESTADO):
        return False
    return True


def _copiar(anterior: dict, r: dict) -> bool:
    if not anterior.get("leido"):
        return False
    for k in ("plazo", "proc", "leido", "campos", "no_oferta", "turno", "diario"):
        if k in anterior:
            r[k] = anterior[k]
    return True


def pendientes(regs: list[dict], previo: dict | None = None) -> int:
    """Peticiones que haría enriquecer() con red (sin hacer ninguna)."""
    previo = previo or {}
    return sum(1 for r in regs if es_convocatoria(r)
               and not al_dia(previo.get(r["id"]) or {}))


def enriquecer(regs: list[dict], get=None, log=print, previo: dict | None = None) -> dict:
    """Añade plazo literal y tipo de proceso a las convocatorias. Reutiliza lo
    ya leído en `previo` (estado). Una petición por convocatoria nueva, por
    build.get (respeta robots.txt y el ritmo del colector)."""
    get = get or _get
    cuenta = {"leidas": 0, "reutilizadas": 0, "fallos": 0, "con_plazo": 0}
    previo = previo or {}
    for r in regs:
        if not es_convocatoria(r):
            continue
        anterior = previo.get(r["id"]) or {}
        if al_dia(anterior):
            _copiar(anterior, r)
            cuenta["reutilizadas"] += 1
        elif get is not None:
            try:
                resp = get(url_texto(r["id"]))
            except Exception as exc:                          # noqa: BLE001  (p. ej. --sin-red)
                log(f"empleo: sin lectura de textos ({type(exc).__name__}); el resto va sin plazo")
                get, resp = None, None
            if resp is None:
                cuenta["fallos"] += 1
                if _copiar(anterior, r):      # lectura antigua: mejor que nada
                    cuenta["con_plazo"] += "plazo" in r
                    continue
                pr = proceso(r["titulo"], r.get("epi", ""))
                if pr:
                    r["proc"] = pr
                continue
            r.update(detalle(resp.text, r))
            r["leido"] = (LECTURA_ESTADO if (r.get("dept") and r.get("tipo") == "convocatoria" and empleo_campos.familia(r) in FAMILIAS_FICHA) else LECTURA)
            cuenta["leidas"] += 1
        elif _copiar(anterior, r):
            cuenta["reutilizadas"] += 1
        else:
            pr = proceso(r["titulo"], r.get("epi", ""))
            if pr:
                r["proc"] = pr
        cuenta["con_plazo"] += "plazo" in r
    log(f"empleo: textos {cuenta}")
    return cuenta


def releer_pendientes(get=None, log=print, ruta: pathlib.Path | None = None,
                      familias: tuple[str, ...] | None = None,
                      limite: int = 0, pausa: float = 0.5,
                      hoy: str | None = None) -> dict:
    """Relee de forma determinista las fichas guardadas en state/empleo.json con
    lectura antigua (p. ej. leido: 4 -> 5, LECTURA_ESTADO) sin descargar sumarios
    diarios ni tocar el extractor diario. Solo actúa si se invoca expresamente."""
    get = get or _get
    e = cargar(ruta)
    regs_dict = e.get("registros") or {}
    if not regs_dict:
        return {"pendientes": 0, "leidas": 0, "fallos": 0, "restantes": 0}
    ref = hoy or max((e.get("dias") or {}).keys(), default=max(
        (r.get("fecha", "") for r in regs_dict.values()), default=""))
    corte = ((dt.date.fromisoformat(ref) - dt.timedelta(days=VENTANA_PAGINAS)).isoformat()
             if ref else "")
    fams = set(familias) if familias is not None else set(FAMILIAS_FICHA)

    por_releer = []
    for ident, r in sorted(regs_dict.items(), key=lambda kv: (kv[1].get("fecha", ""), kv[0]), reverse=True):
        if corte and (r.get("fecha") or "") < corte:
            continue
        reg = r if "id" in r else {**r, "id": ident}
        if not es_convocatoria(reg):
            continue
        if empleo_campos.familia(reg) not in fams:
            continue
        if not al_dia(reg):
            por_releer.append((ident, reg))

    total_pend = len(por_releer)
    lote = por_releer[:limite] if limite and limite > 0 else por_releer
    cuenta = {"pendientes": total_pend, "leidas": 0, "fallos": 0, "restantes": total_pend}
    if not lote or get is None:
        return cuenta

    for i, (ident, reg) in enumerate(lote):
        try:
            resp = get(url_texto(ident))
        except Exception as exc:                                  # noqa: BLE001
            log(f"empleo: relectura detenida en {ident} ({type(exc).__name__})")
            cuenta["fallos"] += 1
            break
        if resp is None:
            cuenta["fallos"] += 1
            continue
        det = detalle(resp.text, reg)
        regs_dict[ident].update(det)
        regs_dict[ident]["leido"] = (
            LECTURA_ESTADO
            if (reg.get("dept") and reg.get("tipo") == "convocatoria"
                and empleo_campos.familia(reg) in FAMILIAS_FICHA)
            else LECTURA
        )
        cuenta["leidas"] += 1
        if pausa and i + 1 < len(lote):
            time.sleep(pausa)

    if cuenta["leidas"] > 0:
        guardar(e, ruta)
    cuenta["restantes"] = max(0, total_pend - cuenta["leidas"])
    log(f"empleo: relectura {cuenta}")
    return cuenta


# ---------------------------------------------------------------------- estado

def cargar(ruta: pathlib.Path | None = None) -> dict:
    ruta = ruta or ESTADO
    try:
        e = json.loads(ruta.read_text(encoding="utf-8"))
        if e.get("version") == VERSION:
            e.setdefault("registros", {})
            e.setdefault("dias", {})
            return e
    except Exception:                                         # noqa: BLE001
        pass
    return {"version": VERSION, "registros": {}, "dias": {}}


def guardar(e: dict, ruta: pathlib.Path | None = None) -> None:
    ruta = ruta or ESTADO
    ruta.parent.mkdir(exist_ok=True)
    texto = json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if not ruta.exists() or ruta.read_text(encoding="utf-8") != texto:
        ruta.write_text(texto, encoding="utf-8")


def incorporar(registros: list[dict], fecha, fuente: str = "", ruta: pathlib.Path | None = None,
               hoy: dt.date | None = None) -> dict:
    """Mete los registros de un día sustituyendo los de esa fecha y poda lo
    anterior a VENTANA_ESTADO días."""
    e = cargar(ruta)
    f = fecha.isoformat() if hasattr(fecha, "isoformat") else str(fecha)
    for k in [k for k, v in e["registros"].items() if v.get("fecha") == f]:
        del e["registros"][k]
    for r in registros:
        e["registros"][r["id"]] = {k: v for k, v in r.items() if k != "id"}
    e["dias"][f] = {"n": len(registros), "fuente": fuente}
    corte = ((hoy or dt.date.today()) - dt.timedelta(days=VENTANA_ESTADO)).isoformat()
    e["registros"] = {k: v for k, v in e["registros"].items() if v.get("fecha", "") >= corte}
    e["dias"] = {k: v for k, v in e["dias"].items() if k >= corte}
    guardar(e, ruta)
    return e


def resumen_reproceso() -> dict:
    e = cargar()
    por_tipo: dict = {}
    for v in e["registros"].values():
        por_tipo[v["tipo"]] = por_tipo.get(v["tipo"], 0) + 1
    tam = ESTADO.stat().st_size if ESTADO.exists() else 0
    return {"registros": len(e["registros"]), "por_tipo": por_tipo, "bytes": tam}


def procesar_dia(entradas: list[dict], fecha, fuente: str, log=print) -> tuple[int, dict]:
    """Lo que llama el reprocesado común (reproceso.py) con cada sumario."""
    regs = extraer(entradas, fecha, log)
    enriquecer(regs, None, log, cargar()["registros"])
    incorporar(regs, fecha, fuente)
    return len(regs), dict(extraer.ultimos_descartes)


# --------------------------------------------------------------------- páginas

def _regs(estado: dict, hoy: str, dias: int) -> list[dict]:
    corte = (dt.date.fromisoformat(hoy) - dt.timedelta(days=dias)).isoformat()
    regs = [{"id": k, **v} for k, v in estado["registros"].items() if v.get("fecha", "") >= corte]
    for r in regs:
        # PR-E1: el estado guarda el tipo del día de captura; las
        # modificaciones de «Comisión evaluadora» que entonces cayeron en
        # convocatorias pasan a tribunales al pintar (sin reescribir el estado).
        if r.get("tipo") == "convocatoria" and tipo(r.get("titulo", ""), r.get("epi", "")) == "tribunal":
            r["tipo"] = "tribunal"
        if r.get("tipo") in ORDEN_ABIERTOS and empleo_campos.fuera_de_abiertos(r):
            r["tipo"] = "otras"
    return sorted(regs, key=lambda r: (r["fecha"], r["id"]), reverse=True)


def agrupar(regs: list[dict]) -> tuple[dict, dict]:
    """({slug_dept: (nombre, [regs])}, {slug_prov: [regs]})."""
    por_dept: dict = {}
    por_prov: dict = {}
    for r in regs:
        s = slug(r["dept"])
        por_dept.setdefault(s, (nombre_dept(r["dept"]), []))[1].append(r)
        for p in r.get("prov") or []:
            por_prov.setdefault(p, []).append(r)
    return por_dept, por_prov


def canales(h: dict, estado: dict | None = None) -> dict:
    """Escribe los canales Atom de /empleo/ y devuelve {(carpeta, página):
    (fichero .xml, título)} para que build los anuncie en cada página."""
    import feeds as fd
    estado = estado or cargar()
    hoy = h.get("hoy") or dt.date.today().isoformat()
    carpeta, site = h["carpeta"], h["site_url"]
    regs = _regs(estado, hoy, VENTANA_PAGINAS)
    por_dept, por_prov = agrupar(regs)
    nombres_prov = {p["slug"]: p["nombre"] for p in h["ref_provincias"]}
    salida: dict = {}

    def escribir(base: str, titulo: str, subtitulo: str, filas: list) -> None:
        entradas = fd.ordenar([fd.entrada(f"{r['id']}:empleo", r["titulo"], r["fecha"],
                                          url_ficha(r, site) if tiene_ficha(r) else (r.get("url") or url_boe(r["id"])),
                                          ETIQUETA_TIPO.get(r["tipo"], "")) for r in filas])
        texto = fd.atom(titulo, subtitulo, f"{site}empleo/{base}.xml",
                        f"{site}empleo/{'' if base == 'index' else base + '.html'}", entradas)
        if texto:
            carpeta.mkdir(exist_ok=True)
            h["escribir"](carpeta / f"{base}.xml", texto)
            salida[(carpeta.name, f"{base}.html")] = (f"{base}.xml", titulo)

    escribir("index", "Empleo público en el BOE", "Oposiciones y concursos (sección II.B)", regs)
    for s, (nombre, filas) in por_dept.items():
        escribir(s, f"Empleo público · {nombre}", "Oposiciones y concursos en el BOE", filas)
    for p, filas in por_prov.items():
        if p in nombres_prov:
            escribir(f"provincia-{p}", f"Empleo público · {nombres_prov[p]}",
                     "Oposiciones y concursos del BOE que nombran la provincia", filas)
    return salida


def avisos(enlaces_prov: list, enlaces_dept: list) -> str:
    """UX-3: «Recibe avisos». Solo canales Atom (los que ya escribe canales()):
    el general y uno por provincia y por organismo. Sin correo ni registro."""
    def plegable(titulo: str, enlaces: list) -> str:
        if not enlaces:
            return ""
        return (f'<details class="em-sel"><summary>{titulo} <span class="ref">({len(enlaces)})</span>'
                f'</summary><ul class="em-sel-l">{"".join(enlaces)}</ul></details>')
    return ('<section id="avisos" class="em-avisos" aria-labelledby="avisos-t">'
            '<h2 id="avisos-t">Recibe avisos</h2>'
            '<p>Suscríbete a un canal RSS en tu lector de noticias y te avisará de cada disposición '
            'nueva.<br>Sin correo ni registro: elige el canal general o el de una provincia u organismo. '
            '<a href="/seguir/">Cómo usar un lector RSS</a>.</p>'
            f'<p><a class="em-btn" href="{RSS_EMPLEO}">Canal de todo el empleo público</a></p>'
            '<div class="em-filtros">' + plegable("Canal por provincia", enlaces_prov)
            + plegable("Canal por organismo convocante", enlaces_dept) + '</div></section>')


def selectores(enlaces_prov: list, enlaces_dept: list) -> str:
    """UX-2: dos listas plegables (<details>) con enlaces a las páginas por
    provincia y por organismo, antes del listado. Sin JS: son enlaces."""
    def plegable(clase: str, titulo: str, enlaces: list) -> str:
        if not enlaces:
            return ""
        return (f'<details class="em-sel em-sel-{clase}"><summary>{titulo} '
                f'<span class="ref">({len(enlaces)})</span></summary>'
                f'<ul class="em-sel-l">{"".join(enlaces)}</ul></details>')
    html = (plegable("prov", "Elegir provincia", enlaces_prov)
            + plegable("org", "Elegir organismo convocante", enlaces_dept))
    return f'<nav id="filtros" class="em-filtros" aria-label="Filtrar por provincia u organismo">{html}</nav>' if html else ""

# «Cargar más» con el nombre del grupo (E-2): «Cargar más concursos (24 de 26 restantes)».
PLURAL_GRUPO = {"oposicion": "oposiciones", "concurso": "concursos", "convocatoria": "convocatorias",
                "provision": "cambios de puesto", "admitidos": "listas de admitidos", "tribunal": "tribunales",
                "resultados": "resultados", "otras": "otras disposiciones"}


def _select(ident: str, titulo: str, todos: str, opciones: list, ayuda: str = "") -> str:
    """<select> de la barra de /empleo/: (valor, texto, n). Sin opciones, nada."""
    from html import escape as esc
    if not opciones:
        return ""
    ops = "".join(f'<option value="{esc(v)}">{esc(t)} ({n})</option>' for v, t, n in opciones)
    nota = f'<span class="ref em-ayuda" id="{ident}-ayuda">{ayuda}</span>' if ayuda else ""
    desc = f' aria-describedby="{ident}-ayuda"' if ayuda else ""
    return (f'<label class="em-campo" for="{ident}"><span>{titulo}</span>'
            f'<select id="{ident}"{desc}><option value="">{todos}</option>{ops}</select>{nota}</label>')


def chips_filtro(filas: list, ref: str, provincias: list | None = None, organismos: list | None = None,
                 alcance: tuple[int, int] | None = None) -> str:
    """Pestañas de /empleo/ (lenguaje llano, 31-10-2026; antes, los botones de
    UX-3). Un tablist con una pestaña por tipo presente (Convocatorias primero)
    y «Todas»; el botón «Últimos N días» sigue aparte (aria-pressed). Todo sale
    con hidden: solo JS_FILTRO lo enseña, y sin JS se ven todas las secciones
    (las cabeceras enlazan con #t-…). Estado compartido con ?tipo=…&dias=… o
    #tipo=… (los mismos valores de siempre)."""
    from html import escape as esc
    hay = {r["tipo"] for r in filas}
    tipos = [t for t in ORDEN_ABIERTOS + ORDEN_SEGUIMIENTO + ORDEN_RESTO if t in hay]
    if not tipos:
        return ""
    tab = ('<button type="button" role="tab" class="em-fb em-tab" id="tab-{v}" data-f="tipo" data-v="{v}" '
           'aria-controls="{c}" aria-selected="{p}" tabindex="{ti}">{e}</button>')
    bt = "".join(tab.format(v=t, c=f"p-{t}", p="true" if i == 0 else "false", ti="0" if i == 0 else "-1",
                            e=esc(PESTANAS.get(t, ETIQUETA_TIPO[t]))) for i, t in enumerate(tipos))
    bt += tab.format(v="todas", c=" ".join(f"p-{t}" for t in tipos), p="false", ti="-1", e="Todas")
    bd = (f'<button type="button" class="em-fb em-dias" data-f="dias" data-v="{DIAS_FILTRO}" '
          f'aria-pressed="false">Solo los últimos {DIAS_FILTRO} días</button>')
    # Barra única (E-2, 04-11-2026) + alcance honesto (E-2b, 05-11-2026):
    # búsqueda, tipo, proceso, provincia, organismo y «30 días». Los números
    # de los desplegables cuentan solo las disposiciones cargadas (no el total del
    # periodo). Alcance = (convocatorias cargadas, total en el periodo).
    clases: dict = {}
    for r in filas:
        if r["tipo"] == "convocatoria":
            et, cl = etiqueta_llana(r)
            clases.setdefault(cl, [et, 0])[1] += 1
    proc = [(cl, et, n) for cl, (et, n) in sorted(clases.items(), key=lambda x: -x[1][1])] if len(clases) > 1 else []
    n_carga, n_total = alcance or (sum(1 for r in filas if r["tipo"] == "convocatoria"), 0)
    alcance_txt = (f"las {n_carga} de {n_total} convocatorias cargadas (las más recientes)"
                   if n_total > n_carga else
                   f"las {n_carga} convocatorias de esta página")
    busca = ('<div class="em-fg em-busca" role="search"><label for="em-q">Buscar en empleo</label>'
             '<input type="search" id="em-q" autocomplete="off" spellcheck="false" '
             'placeholder="Municipio, cuerpo, organismo o BOE-A…" aria-describedby="em-q-ayuda">'
             f'<span id="em-q-ayuda" class="ref">Busca en {alcance_txt}; da igual tildes y mayúsculas. '
             f'Si no aparece un ayuntamiento, ábrelo en su '
             f'<a href="{ENLACE_PROVINCIAS}">página de provincia</a>.</span></div>')
    base_cuenta = "Cifras: disposiciones cargadas en esta página."
    sels = (_select("em-clase", "Proceso", "Todos", proc, base_cuenta)
            + _select("em-prov", "Provincia", "Todas", provincias or [],
                      base_cuenta + " Solo cuenta las que nombran la provincia en el título.")
            + _select("em-org", "Organismo convocante", "Todos", organismos or [], base_cuenta))
    return (f'<div id="filtro-tipo" class="em-filtro" data-ref="{esc(ref)}" data-defecto="{tipos[0]}" hidden>'
            f'{busca}'
            f'<div role="tablist" aria-label="Tipo de disposición" class="em-fg em-tabs">{bt}</div>'
            f'<div class="em-sels">{sels}'
            f'<div role="group" aria-label="Filtrar por fecha" class="em-fg em-campo-dias">{bd}</div></div>'
            '<div class="em-activos-w" hidden><span class="ref" id="em-act-t">Filtros activos:</span>'
            '<div class="em-activos" aria-labelledby="em-act-t"></div></div>'
            f'<p class="ref em-fn" role="status" aria-live="polite"></p>'
            f'<p class="aside-note em-recorte" hidden><span></span> Las anteriores están en las páginas '
            f'<a href="{ENLACE_PROVINCIAS}">por provincia</a> y <a href="{ENLACE_ORGANISMOS}">por organismo</a> '
            f'y en el <a href="{RSS_EMPLEO}">canal RSS</a>.</p></div>'
            f'<script src="{JS_FILTRO}" defer></script>')


TITULAR_MAX = 120


def titular_corto(r: dict, maximo: int = TITULAR_MAX) -> tuple[str, bool]:
    """(titular, recortado). El cuerpo si el extractor lo diera (hoy no lo da:
    no se toca el recolector); si no, el título cortado en un límite de
    palabra, con «…», sin pasar de `maximo` caracteres en total."""
    base = " ".join((r.get("cuerpo") or r.get("titulo") or "").split())
    if r.get("cuerpo"):
        return base, True
    if len(base) <= maximo:
        return base, False
    corte = base[:maximo - 1]
    if " " in corte:
        corte = corte[:corte.rindex(" ")]
    return corte.rstrip(" ,;:.-–(") + "…", True


def url_pdf(r: dict) -> str:
    """PDF oficial de la disposición en el BOE de su día (solo se enlaza)."""
    a, m, d = r["fecha"].split("-")
    return f"https://www.boe.es/boe/dias/{a}/{m}/{d}/pdfs/{r['id']}.pdf"


def fecha_referencia(estado: dict, hoy: str) -> str:
    """Fecha del BOE más reciente recogido (la de la edición del build). Así
    «hace N días» es determinista: no depende del reloj ni del navegador."""
    fechas = [v.get("fecha", "") for v in (estado.get("registros") or {}).values() if v.get("fecha")]
    return max(fechas, default=hoy)


def convocatorias_del_dia(estado: dict, fecha_boe: str) -> int:
    """UX-4 (8): cifra del módulo de empleo de la portada.

    «Del día» es la fecha del BOE de la edición que enseña la portada
    (data/<fecha>.json, boe.fechaISO). Solo cuenta si ese BOE es también el
    último recogido en state/empleo.json (fecha_referencia); si no coinciden
    (la captura de empleo de ese día falló o va por detrás) devuelve 0 y el
    módulo no se pinta: nunca una cifra de otro día bajo la fecha de hoy.

    Se cuentan los registros de esa fecha con tipo «convocatoria» (procesos
    selectivos), con la misma regla que /empleo/: las desiertas no son oferta
    abierta (empleo_campos.fuera_de_abiertos). Nada calculado: ni plazos ni
    fechas de cierre."""
    if not fecha_boe or fecha_referencia(estado, "") != fecha_boe:
        return 0
    return sum(1 for v in (estado.get("registros") or {}).values()
               if v.get("fecha") == fecha_boe and v.get("tipo") == "convocatoria"
               and not empleo_campos.fuera_de_abiertos(v))


def publicada(fecha: str, ref: str) -> str:
    """El mismo día del BOE de referencia: «Publicada en el último BOE»;
    después, «hace 1 día», «hace N días»."""
    n = (dt.date.fromisoformat(ref) - dt.date.fromisoformat(fecha)).days
    if n <= 0:
        return "Publicada en el último BOE"
    return "Publicada hace 1 día" if n == 1 else f"Publicada hace {n} días"


# ---------------------------------------------------- tarjeta en lenguaje llano

# Plazo en llano en la tarjeta: ENCENDIDO (ver empleo_campos.MOSTRAR_PLAZO_LLANO).
PERSONAL_LLANO = {"Personal funcionario": "Personal funcionario", "Personal laboral": "Personal laboral"}
EPI_GENERICOS = frozenset({"", "Personal funcionario y laboral", "Personal funcionario", "Personal laboral",
                           "Personal de administración y servicios", "Cuerpos docentes universitarios"})
ETIQUETA_LLANA = {"provision": ("Cambio de puesto", "provision"), "admitidos": ("Lista de admitidos", "admitidos"),
                  "tribunal": ("Tribunal", "tribunal"), "resultados": ("Resultado", "resultados"),
                  "otras": ("Otra disposición", "otras")}
# Pestañas (tablist) de /empleo/: mismo valor que ?tipo= / #tipo=.
PESTANAS = {"convocatoria": "Convocatorias", "provision": "Cambio de puesto", "admitidos": "Listas de admitidos",
            "tribunal": "Tribunales", "resultados": "Resultados", "otras": "Otras"}


def etiqueta_llana(r: dict) -> tuple[str, str]:
    """(texto, clase de color) de la etiqueta de la tarjeta."""
    if r.get("tipo") == "convocatoria":
        proc = r.get("proc") or ""
        if proc == "Oposición":
            return "Oposición", "oposicion"
        if proc in ("Concurso", "Concurso-oposición"):
            # Grupo y filtro: los dos procesos juntos (mismo color). La tarjeta
            # dice el proceso literal (ver fila()).
            return "Concurso y concurso-oposición", "concurso"
        return "Convocatoria", "convocatoria"
    return ETIQUETA_LLANA.get(r.get("tipo"), ("Otra disposición", "otras"))


def _epi_especifico(r: dict) -> str:
    e = " ".join((r.get("epi") or "").split())
    return "" if e in EPI_GENERICOS else e


RE_CONECTOR = re.compile(r",\s*(referente a (?:la |las |los |el )?|relativa a (?:la |las )?|"
                         r"relativo a (?:la |el )?|por (?:la|el) que se )", re.I)


def resumen_limpio(r: dict, maximo: int = TITULAR_MAX) -> str:
    """«Qué es» sin el encabezado administrativo del título («Resolución de
    <fecha>, del Ayuntamiento de X, referente a la convocatoria para proveer una
    plaza.» → «Convocatoria para proveer una plaza.»). Quién convoca ya va en
    «Quién y dónde». Solo recorta el título del BOE: no añade nada. Sin
    conector reconocible, el titular corto de siempre."""
    t = " ".join((r.get("titulo") or "").split())
    m = RE_CONECTOR.search(t)
    resto = t[m.end():].strip() if m else ""
    if not resto:
        return titular_corto(r, maximo)[0]
    resto = ("Se " + resto) if m.group(1).lower().startswith("por") else resto[:1].upper() + resto[1:]
    return titular_corto({"titulo": resto}, maximo)[0]


TIPOS_LOCAL = [  # (patrón en el título, nombre en plural); el primero que casa
    (re.compile(r"\b(?:Ayuntamiento|Concello|Ajuntament)\b"), "ayuntamientos"),
    (re.compile(r"\bDiputaci[oó]n\b"), "diputaciones"),
    (re.compile(r"\b(?:Cabildo|Consell Insular|Consejo Insular)\b"), "cabildos y consejos insulares"),
    (re.compile(r"\b(?:Comarca|Consell Comarcal|Consejo Comarcal)\b"), "comarcas"),
    (re.compile(r"\b(?:Mancomunidad|Mancomunitat)\b"), "mancomunidades"),
    (re.compile(r"\bConsorci[oa]?\b"), "consorcios"),
    (re.compile(r"\bEntidad Local Aut[oó]noma\b"), "entidades locales autónomas"),
]


def desglose_local(regs: list[dict]) -> list[tuple[str, int]]:
    """Administración Local por tipo de entidad, leído del título del BOE.
    Orden: más disposiciones primero; «otras entidades» siempre al final."""
    from collections import Counter
    c: Counter = Counter()
    for r in regs:
        if (r.get("dept") or "").upper() != DEPT_LOCAL:
            continue
        t = r.get("titulo") or ""
        c[next((n for rx, n in TIPOS_LOCAL if rx.search(t)), "otras entidades")] += 1
    otras = c.pop("otras entidades", 0)
    return sorted(c.items(), key=lambda x: (-x[1], x[0])) + ([("otras entidades", otras)] if otras else [])


def que_es(r: dict, ps: list | None = None) -> str:
    """«Qué es» de la tarjeta: solo con datos del BOE (título, epígrafe y
    campos activos), sin inventar nada; en la duda, el titular corto."""
    t, epi = r.get("tipo"), _epi_especifico(r)
    tit = _plano(r.get("titulo") or "").lower()
    corto = resumen_limpio(r)
    ps = ps if ps is not None else empleo_campos.puestos_activos(r)
    if t == "convocatoria":
        gen = empleo_campos.titular(r)
        if gen:
            return gen.rsplit(" · ", 1)[0]
        if r.get("dept") and empleo_campos.familia(r) in FAMILIAS_FICHA and not r.get("no_oferta"):
            c = empleo_campos.activos(r)
            if c.get("cuerpo"):
                if c.get("plazas"):
                    return f"{empleo_campos._plural(c['plazas'], 'plaza')} de {c['cuerpo']}"
                return c["cuerpo"]
        return epi or corto
    if t == "provision":
        if len(ps) == 1:
            p = ps[0]
            return p["puesto"] + (f" · nivel {p['nivel']}" if p.get("nivel") else "")
        if ps:
            return f"{len(ps)} puestos"
        return epi or corto
    if t == "admitidos":
        base = ("Lista provisional de admitidos y excluidos" if "provisional" in tit else
                "Lista definitiva de admitidos y excluidos" if "definitiva" in tit else
                "Lista de admitidos y excluidos")
        return f"{base}: {epi}" if epi else base
    if t == "tribunal":
        return f"Tribunal: {epi}" if epi else corto
    if t == "resultados":
        if "aprobados de la fase de oposicion" in tit or "aprobados en la fase de oposicion" in tit:
            base = "Aprobados de la fase de oposición"
        elif "aprobados" in tit:
            base = "Lista de aprobados"
        else:
            base = "Resultado del proceso"
        return f"{base}: {epi}" if epi else base
    return corto


# Texto fijo cuando el resumen no trae plazo literal (E-1, 04-11-2026).
SIN_PLAZO = "No figura en el resumen: consúltalo en el BOE"


def diario_html(r: dict, pl: str | None, tag: str, cls: str) -> str:
    """Fecha literal del boletín citado en el plazo mostrado, o ''. Sin enlace."""
    d = r.get("diario")
    if r.get("id") in empleo_campos.DIARIO_EXCLUIDO:
        return ""
    if not pl or not isinstance(d, dict) or f"«{d.get('bol')}»" not in pl:
        return ""
    t = empleo_campos.texto_diario(d)
    if not t:
        return ""
    ayuda = f'<{tag} class="{cls}-ayuda">{AYUDA_DIARIO}</{tag}>' if tag == "span" else ""
    return f'<{tag} class="{cls}">{html.escape(t, quote=False)}</{tag}>{ayuda}'


# Solo en las filas (una línea a 375 px); en la tarjeta, estrecha, serían dos.
AYUDA_DIARIO = "Búscalo por número y fecha en la web del diario."


def plazo_tarjeta(r: dict, mostrar: bool | None = None) -> str | None:
    """Plazo en llano o None (⇒ SIN_PLAZO). Con la flag
    apagada, siempre None. Nunca una fecha de cierre."""
    mostrar = empleo_campos.MOSTRAR_PLAZO_LLANO if mostrar is None else mostrar
    if not mostrar or r.get("no_oferta"):
        return None
    return empleo_campos.plazo_llano(r.get("plazo") or "")


# Ficha de provincia en lenguaje llano (tanda 2-A, 07-11-2026). La cifra es la
# misma de la description: convocatorias (tipo «convocatoria») en VENTANA_PAGINAS.
FUENTE_PROVINCIA = ("Fuente: oposiciones y concursos del Boletín Oficial del Estado (API de datos "
                    "abiertos). Cada disposición enlaza a su texto en el BOE, "
                    "que es el único que da fe: plazos y requisitos, allí.")


# Rótulos llanos solo en la ficha de provincia (tanda 2-A v3). «provision»
# agrupa concursos de traslados, concursos de méritos y libre designación:
# puestos que se cubren con personal que ya es fijo (funcionario o estatutario).
ETIQUETA_PROVINCIA = {**ETIQUETA_TIPO, "convocatoria": "Oposiciones y otras convocatorias de plazas",
                      "provision": "Traslados y puestos para personal fijo"}
TOTAL_PROVINCIA = "Total publicado"
PIE_GENERAL = "Cada pieza enlaza al documento oficial e indica su fecha de publicación; la fecha de la página va en la cabecera."
PIE_PROVINCIA = "Cada pieza enlaza al documento oficial e indica su fecha de publicación. Se actualiza cada día con el BOE."
ACLARA_PROVINCIA = {
    "Turno libre": "«Turno libre»: plazas abiertas a cualquiera que cumpla los requisitos.",
    "Libre designación": "«Libre designación»: puesto para personal que ya es funcionario; se elige entre quienes lo solicitan.",
}


PROC_LISTA = ("Oposición", "Concurso-oposición", "Concurso")
NOTA_TURNOS = {"Turno libre": "Turno libre: abierto a cualquiera que cumpla los requisitos.",
               "Promoción interna": "Promoción interna: solo para quien ya trabaja en esa administración."}


def texto_turnos(turnos: dict, campos: dict | None = None) -> str:
    """«Turno libre: 2 plazas». El número es la suma de las líneas «N plazas de
    … en turno X» del texto (empleo_campos.campos_local, que solo da turnos si
    TODAS las líneas casan). Si alguna línea es de «puestos», sin número."""
    lineas = (campos or {}).get("lineas") or []
    con_n = bool(lineas) and all(x.get("clase") == "plaza" for x in lineas)
    out = []
    for k, v in turnos.items():
        et = empleo_campos.TURNOS.get(k, k)
        out.append(f"{et}: {v} {'plaza' if v == 1 else 'plazas'}" if con_n and v else et)
    return " · ".join(out)


def texto_recuento_provincia(nc: int, n: str, otras: dict | None = None) -> str:
    """Entradilla. nc = tipo «convocatoria» (la cifra de la description);
    otras = {etiqueta: cuántas} del resto de bloques que se listan debajo,
    para que recuento y lista salgan de la misma fuente."""
    pl = "oposición u otra convocatoria de plazas publicada" if nc == 1 else "oposiciones y otras convocatorias de plazas publicadas"
    base = f"{nc} {pl} en el BOE en los últimos {VENTANA_PAGINAS} días"
    if nc:
        return f"{base} cuyo título nombra {n}."
    resto = "; ".join(f"{k}: {v}" for k, v in (otras or {}).items())
    return (f"{base} que nombren {n} en el título." +
            (f" Abajo, otras disposiciones que sí la nombran ({resto})." if resto else ""))


def texto_fecha_provincia(filas: list, fecha_es=lambda f: f) -> str:
    fechas = [r["fecha"] for r in filas if r["tipo"] == "convocatoria"]
    if not fechas:
        return f"Sin oposiciones en los últimos {VENTANA_PAGINAS} días"
    return f"Última convocatoria publicada el {fecha_es(max(fechas))}"


def anulada(r: dict, que: str) -> str:
    """PR-E1: el titular de una anulación lo dice de entrada («Anulada: …»)."""
    if que and empleo_campos.etiqueta_no_oferta(r) == empleo_campos.ETIQUETA_NO_OFERTA["anulacion"]:
        return "Anulada: " + que[:1].lower() + que[1:]
    return que


def es_estatal(r: dict) -> bool:
    """Convocatoria de la Administración del Estado: ni local ni universidad."""
    return (r.get("dept") or "") not in (DEPT_LOCAL, DEPT_UNIV)


def portada_ultimas(regs: list[dict], total: int = PORTADA_ULTIMAS,
                    estatales: int = PORTADA_ESTATALES) -> list[dict]:
    """PR-E1: las oposiciones que enseña /empleo/. Primero las estatales
    recientes (como mucho «estatales»); el resto, las más recientes de
    cualquier origen. Salen ordenadas por fecha descendente. Determinista."""
    conv = sorted((r for r in regs if r["tipo"] == "convocatoria" and not empleo_campos.fuera_de_abiertos(r)),
                  key=lambda r: (r["fecha"], r.get("id", ""), r["titulo"]), reverse=True)
    elegidas = [r for r in conv if es_estatal(r)][:estatales]
    vistas = {id(r) for r in elegidas}
    elegidas += [r for r in conv if id(r) not in vistas][:total - len(elegidas)]
    return sorted(elegidas, key=lambda r: (r["fecha"], r.get("id", ""), r["titulo"]), reverse=True)



def titulos_ficha_unicos(bases: dict, organismos: dict) -> dict:
    # {id: titulo} sin repetidos. bases es {id: titulo base} y organismos
    # {id: organismo convocante}. Si un titulo base lo comparten varias fichas,
    # se anade el organismo; si aun se repite, el identificador BOE-A.
    # Determinista: solo depende del contenido de los registros, no del orden.
    from collections import Counter
    cuenta = Counter(bases.values())
    paso = {}
    for ident, base in bases.items():
        org = (organismos.get(ident) or "").strip()
        if cuenta[base] > 1 and org and org.lower() not in base.lower():
            paso[ident] = f"{base} · {org}"
        else:
            paso[ident] = base
    cuenta2 = Counter(paso.values())
    return {ident: (f"{t} ({ident})" if cuenta2[t] > 1 else t) for ident, t in paso.items()}


def generar_paginas(h: dict, estado: dict | None = None) -> list:
    """/empleo/index.html, una ficha por departamento y una por provincia."""
    estado = estado or cargar()
    esc, attr, fecha_es = h["esc_html"], h["esc_attr"], h["fmt_date_es"]
    carpeta, site = h["carpeta"], h["site_url"]
    hoy = h.get("hoy") or dt.date.today().isoformat()
    regs = _regs(estado, hoy, VENTANA_PAGINAS)
    # Sin datos (estado aún vacío tras la fusión) se pinta igualmente el índice:
    # el pie de todas las páginas enlaza a /empleo/.
    carpeta.mkdir(exist_ok=True)
    por_dept, por_prov = agrupar(regs)
    nombres_prov = {p["slug"]: p["nombre"] for p in h["ref_provincias"]}
    por_prov = {p: v for p, v in por_prov.items() if p in nombres_prov}
    salidas: list = []

    ref = fecha_referencia(estado, hoy)

    def linea_puesto(p: dict) -> str:
        # Cada dato en su etiqueta de color (UX, 29-10-2026); el « · » sigue en
        # el texto (oculto a la vista) para que se lea y se copie igual.
        sep = '<span class="em-sep"> · </span>'
        partes = [f'<span class="em-p-puesto">{esc(p["puesto"])}</span>']
        if p.get("nivel"):
            partes.append(f'<span class="em-tag em-tag-nivel">Nivel {esc(p["nivel"])}</span>')
        if p.get("localidad"):
            partes.append(f'<span class="em-tag em-tag-loc">{esc(p["localidad"])}</span>')
        return f'<li>{sep.join(partes)}</li>'

    def bloque_puestos(ps: list) -> str:
        # Provisión (tarjeta v2): «Puesto · Nivel · Localidad». Con varios,
        # «N puestos», los 3 primeros y el resto plegado. Sin puestos activos
        # (flag apagado o documento que no pasó la comprobación) no pinta nada.
        if not ps:
            return ""
        if len(ps) == 1:
            return f'<ul class="em-puestos">{linea_puesto(ps[0])}</ul>'
        resto = (f'<details class="em-completo"><summary>Ver todos los puestos ({len(ps)})</summary>'
                 f'<ul class="em-puestos">{"".join(linea_puesto(p) for p in ps)}</ul></details>'
                 if len(ps) > 3 else "")
        # «N puestos» ya es el «Qué es» de la tarjeta: no se repite aquí.
        return (f'<ul class="em-puestos">{"".join(linea_puesto(p) for p in ps[:3])}</ul>{resto}')

    hub_llano = False

    def fila_lista(r: dict, con_dept: bool = True) -> str:
        """Fila tipográfica (piloto 3-B): el título llano es el enlace al BOE;
        debajo, organismo y plazo LITERAL. Lo que no consta no se pinta: ni
        «sin plazo», ni fechas de cierre ni estados calculados."""
        enlace = r.get("url") or url_boe(r["id"])
        ps = empleo_campos.puestos_activos(r)
        que = anulada(r, que_es(r, ps))
        # PR-E4: en los hubs, un título llano que no nombra nada («Por concurso,
        # por el sistema general…», «Resolución de …») se cambia por el texto
        # del título oficial sin el encabezado administrativo.
        if hub_llano and r.get("tipo") == "convocatoria" and re.match(
                r"^(?:Por (?:concurso|oposici)|Resoluci[oó]n |Acuerdo |Publica |Aprueban |Anuncia )", que):
            que = resumen_limpio(r)
        quien = [nombre_organismo(r)] if (con_dept or r.get("dept", "").upper() in (DEPT_LOCAL, DEPT_UNIV)) else []
        if len(ps) == 1 and ps[0].get("localidad"):
            quien.append(ps[0]["localidad"])
        quien = [q for q in quien if q]
        no = empleo_campos.etiqueta_no_oferta(r)
        pl = plazo_tarjeta(r) if (r["tipo"] in ORDEN_ABIERTOS and not no) else None
        meta = []
        if quien:
            meta.append(f'<span class="em-f-org">{esc(" · ".join(quien))}</span>')
        # Procedimiento LITERAL de r["proc"] (empleo.proceso, sacado del texto
        # del BOE) solo en convocatorias y si consta. Tanda 4: «Concurso-
        # oposición» ya no se resume en «Concurso», para no confundirlo con
        # los concursos de traslados de «Traslados y puestos para personal fijo».
        # La antigüedad «(hace N días)», igual que en la tarjeta (publicada()).
        proc = r.get("proc") if r["tipo"] == "convocatoria" else None
        if proc in PROC_LISTA:
            meta.insert(0, f'<span class="em-f-tipo">{esc(proc)}</span>')
        hace = esc(publicada(r["fecha"], ref).replace("Publicada ", ""))
        meta.append(f'<span class="em-f-fecha">Publicada el <time datetime="{attr(r["fecha"])}">'
                    f'{esc(fecha_es(r["fecha"]))}</time> <span class="em-hace">({hace})</span></span>')
        # Turnos (v2): el mismo campo que los chips de la tarjeta (literal del
        # BOE, regla estricta de empleo_campos); en texto pequeño, sin chip. Solo
        # «Turno libre» y «Promoción interna».
        turnos = {k: v for k, v in (empleo_campos.activos(r).get("turnos") or {}).items()
                  if k in ("libre", "promocion interna")}
        if not turnos and r.get("turno") in ("libre", "promocion interna"):
            turnos = {r["turno"]: None}      # literal del texto, sin número
        turno = ""
        nota = ""
        if turnos:
            partes = texto_turnos(turnos, empleo_campos.activos(r)).split(" · ")
            turno = ('<span class="em-f-turno">' + " · ".join(
                f'<span class="em-f-nw">{esc(x)}</span>' for x in partes) + '</span>')
            # Nota breve junto a la PRIMERA fila de la ficha que menciona el turno.
            nuevas = [v for k, v in NOTA_TURNOS.items() if any(x.startswith(k) for x in partes)
                      and k not in notas_vistas]
            notas_vistas.update(k for k in NOTA_TURNOS if any(x.startswith(k) for x in partes))
            nota = "".join(f'<span class="em-f-nota">{esc(v)}</span>' for v in nuevas)
        # Como la tarjeta (main): en convocatorias y traslados (ORDEN_ABIERTOS)
        # sin aviso de no-oferta, plazo LITERAL o, si no se extrajo, SIN_PLAZO.
        # La fila entera ya enlaza al BOE (misma URL que «Ver en el BOE»).
        plazo = ""
        if r["tipo"] in ORDEN_ABIERTOS and not no:
            plazo = (f'<span class="em-f-plazo"><b>Plazo:</b> {esc(pl)}</span>' if pl else
                     f'<span class="em-f-plazo em-f-sin">{SIN_PLAZO}</span>')
            plazo += diario_html(r, pl, "span", "em-f-diario")
        aviso = f'<span class="em-f-aviso">{esc(no)}</span>' if no else ""
        # data-o, data-p y em-c-* permiten los filtros de /empleo/ (el JS
        # los lee igual que en las tarjetas). En las fichas de provincia no estorban.
        _et, clase = etiqueta_llana(r)
        propia = tiene_ficha(r)
        href = url_ficha(r) if propia else enlace
        ext = "" if propia else ' target="_blank" rel="noopener"'
        pie_cta = "Ver ficha →" if propia else "Ver en el BOE →"
        return (f'<li class="em-fila em-c-{attr(clase)}" data-fecha="{attr(r["fecha"])}" '
                f'data-o="{attr(slug(r["dept"]))}" data-p="{attr(" ".join(r.get("prov") or []))}">'
                f'<a class="em-f-a" href="{attr(href)}"{ext}>'
                f'<span class="em-f-tit">{esc(que)}</span>'
                f'<span class="em-f-meta">{"".join(meta)}</span>{turno}{plazo}{aviso}'
                f'<span class="em-f-id">{esc(r["id"])} · {pie_cta}</span></a>{nota}</li>')

    modo = {"lista": False}
    notas_vistas: set = set()

    def fila(r: dict, con_dept: bool = True) -> str:
        if modo["lista"]:
            return fila_lista(r, con_dept)
        # Tarjeta en lenguaje llano. Nunca una fecha de cierre calculada: el
        # plazo, solo el literal con la regla estricta y si MOSTRAR_PLAZO_LLANO;
        # si no, SIN_PLAZO.
        enlace = r.get("url") or url_boe(r["id"])
        et, clase = etiqueta_llana(r)
        if r.get("tipo") == "convocatoria" and r.get("proc") in ("Concurso", "Concurso-oposición"):
            et = r["proc"]                # literal del proceso (mismo color)
        no = empleo_campos.etiqueta_no_oferta(r)
        no = f'<span class="em-aviso">{esc(no)}</span>' if no else ""
        chips = "".join(f'<span class="em-chip">{esc(c)}</span>' for c in empleo_campos.chips(r))
        chips = f'<span class="em-chips">{chips}</span>' if chips else ""
        ps = empleo_campos.puestos_activos(r)
        que = anulada(r, que_es(r, ps))
        lista = bloque_puestos(ps) if len(ps) > 1 else ""
        quien = [nombre_organismo(r)] if (con_dept or r.get("dept", "").upper() in (DEPT_LOCAL, DEPT_UNIV)) else []
        if r.get("epi") in PERSONAL_LLANO:
            quien.append(PERSONAL_LLANO[r["epi"]])
        if len(ps) == 1 and ps[0].get("localidad"):
            quien.append(ps[0]["localidad"])
        quien = [q for q in quien if q]
        # Tarjeta compacta (E-1, 04-11-2026): tipo y fecha arriba, título
        # llano, organismo, plazo LITERAL (nunca calculado) y, al pie, BOE-A y
        # «Ver en el BOE». Mismos datos que la tarjeta Qué/Quién/Cuándo.
        hace = esc(publicada(r["fecha"], ref).replace("Publicada ", ""))
        cuando = (f'<p class="em-c-fecha"><span class="em-sep">Publicada el </span>'
                  f'<time datetime="{attr(r["fecha"])}">{esc(fecha_es(r["fecha"]))}</time> '
                  f'<span class="em-hace">({hace})</span></p>')
        plazo = ""
        if r["tipo"] in ORDEN_ABIERTOS and not no:
            pl = plazo_tarjeta(r)
            plazo = (f'<p class="em-c-plazo"><b>Plazo:</b> {esc(pl)}</p>' if pl else
                     f'<p class="em-c-plazo em-c-sin">{SIN_PLAZO}</p>')
            plazo += diario_html(r, pl, "p", "em-c-diario")
        org = f'<p class="em-c-org">{esc(" · ".join(quien))}</p>' if quien else ""
        return (f'<li class="em-card em-c-{clase}" data-fecha="{attr(r["fecha"])}" data-o="{attr(slug(r["dept"]))}"'
                f' data-p="{attr(" ".join(r.get("prov") or []))}">'
                f'<div class="em-c-cab"><span class="em-etq em-etq-{clase}">{esc(et)}</span>{no}</div>'
                f'{cuando}<p class="em-c-tit">{esc(que)}</p>{lista}{org}{plazo}{chips}'
                f'<div class="em-c-pie"><span class="em-c-id">{esc(r["id"])}</span>'
                + (f'<a class="em-btn em-boe" href="{attr(url_ficha(r))}" '
                   f'aria-label="Ver ficha: {attr(titular_corto(r, 90)[0])} ({attr(r["id"])})">'
                   f'Ver ficha</a>'
                   if tiene_ficha(r) else
                   f'<a class="em-btn em-boe" href="{attr(enlace)}" target="_blank" rel="noopener" '
                   f'aria-label="Ver en el BOE: {attr(titular_corto(r, 90)[0])} ({attr(r["id"])})">'
                   f'Ver en el BOE</a>')
                + '</div></li>')

    def rejilla(t: str, xs: list, con_dept: bool, h: str) -> str:
        # Rejilla de tarjetas por clase (variante A, aprobada el 04-11-2026):
        # sustituye a los carriles deslizables. Un bloque por etiqueta
        # (Oposición, Concurso…) con su encabezado; el JS enseña 24 y añade
        # «Cargar más». Sin JS se ve todo.
        grupos: dict = {}
        for r in xs:
            grupos.setdefault(etiqueta_llana(r), []).append(r)
        sub = "h3" if h == "h2" else "h4"
        html = []
        if len(grupos) > 1:
            # Atajo por grupo (E-2): sin JS, salto al grupo; con JS, filtra.
            html.append('<p class="em-atajos">Ir a: ' + " ".join(
                f'<a href="#c-{t}-{cl}" data-clase="{attr(cl)}">{esc(et)} ({len(rs)})</a>'
                for (et, cl), rs in grupos.items()) + '</p>')
        for (et, clase), rs in grupos.items():
            cab = (f'<{sub} class="em-bloque-t" id="c-{t}-{clase}">{esc(et)} ({len(rs)})</{sub}>'
                   if len(grupos) > 1 else "")
            html.append(f'<div class="em-bloque" data-clase="{attr(clase)}" '
                        f'data-n="{attr(PLURAL_GRUPO.get(clase, "disposiciones"))}">{cab}'
                        f'<ul class="ix-lista em-rejilla">{"".join(fila(r, con_dept) for r in rs)}</ul></div>')
        return "".join(html)

    def bloque(t: str, filas: list, con_dept: bool, h: str = "h2", en_rejilla: bool = False,
               et: dict = ETIQUETA_TIPO) -> str:
        todas = [r for r in filas if r["tipo"] == t]
        xs = todas[:MAX_FILAS]
        if not xs:
            return ""
        # Tope visible (UX-1): si el listado se recorta, el encabezado dice
        # «N de M» y una nota lleva al resto (RSS y páginas por organismo y
        # provincia), para que contador y encabezado nunca se contradigan.
        recorte = len(todas) > len(xs)
        n = f"{len(xs)} de {len(todas)}" if recorte else f"{len(xs)}"
        nota = (f'<p class="aside-note">Se muestran {len(xs)} de {len(todas)}, las más recientes. '
                f'El resto, en el <a href="{RSS_EMPLEO}">canal RSS de empleo</a> y en las páginas '
                f'<a href="{ENLACE_ORGANISMOS}">por organismo</a> y '
                f'<a href="{ENLACE_PROVINCIAS}">por provincia</a>.</p>') if recorte else ""
        # Totales reales del periodo (E-2 ítem 2): el JS escribe «N de M» y avisa
        # si el filtro deja fuera disposiciones no cargadas.
        c30 = (dt.date.fromisoformat(ref) - dt.timedelta(days=DIAS_FILTRO)).isoformat()
        return (f'<section class="em-sec" id="p-{t}" data-tipo="{t}" data-m="{len(todas)}" '
                f'data-m30="{sum(1 for r in todas if r["fecha"] >= c30)}" '
                f'data-et="{attr(et[t])}" data-desde="{attr(fecha_es(xs[-1]["fecha"]))}">'
                f'<{h} id="t-{t}">{esc(et[t])} '
                f'({n})</{h}>' +
                (rejilla(t, xs, con_dept, h) if en_rejilla else
                 f'<ul class="ix-lista">{"".join(fila(r, con_dept) for r in xs)}</ul>') + f'{nota}</section>')

    def por_tipo(filas: list, con_dept: bool = True, en_rejilla: bool = False,
                 et: dict = ETIQUETA_TIPO) -> str:
        # Orden de lectura (UX-1), distinto del de clasificación de TIPOS:
        # primero lo que se puede solicitar; después, bajo «Seguimiento de
        # procesos», las listas, tribunales y resultados de procesos en marcha.
        html = "".join(bloque(t, filas, con_dept, en_rejilla=en_rejilla, et=et) for t in ORDEN_ABIERTOS)
        seg = "".join(bloque(t, filas, con_dept, "h3", en_rejilla, et) for t in ORDEN_SEGUIMIENTO)
        if seg:
            html += ('<section class="em-sec em-grupo"><h2 id="seguimiento">Seguimiento de procesos</h2>'
                     + seg + '</section>')
        return html + "".join(bloque(t, filas, con_dept, en_rejilla=en_rejilla, et=et) for t in ORDEN_RESTO)

    def recuento_llano(filas: list) -> str:
        # PR-E1: resumen de /empleo/ sin anclas a bloques que ya no se pintan.
        return "".join(f'<dt>{esc(ETIQUETA_PROVINCIA[t])}</dt><dd>{n}</dd>'
                       for t in ORDEN_ABIERTOS + ORDEN_SEGUIMIENTO + ORDEN_RESTO
                       if (n := sum(1 for r in filas if r["tipo"] == t)))

    def recuento(filas: list, et: dict = ETIQUETA_TIPO) -> str:
        # Cada contador enlaza a su sección (UX-1).
        return "".join(f'<dt>{esc(et[t])}</dt><dd><a href="#t-{t}">{n}</a></dd>' for t, _e, _ in TIPOS
                       if (n := sum(1 for r in filas if r["tipo"] == t)))

    def primero(filas: list) -> str:
        """Tipo del primer bloque que se ve en la página (destino del total)."""
        hay = {r["tipo"] for r in filas}
        return next(t for t in ORDEN_ABIERTOS + ORDEN_SEGUIMIENTO + ORDEN_RESTO if t in hay)

    def item_list(filas: list) -> dict:
        return {"@type": "ItemList", "numberOfItems": len(filas),
                "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": r["titulo"][:200],
                                     "url": url_ficha(r, site) if tiene_ficha(r) else (r.get("url") or url_boe(r["id"]))}
                                    for i, r in enumerate(filas[:50])]}

    def pagina(nombre: str, titulo: str, desc: str, h1: str, entradilla: str, filas: list,
               cuerpo: str, miga_final: str, ficha: str | None = None, indexable: bool = False,
               edicion: str | None = None, kicker: str | None = None, fuente: str | None = None) -> None:
        url = f"{site}empleo/{'' if nombre == 'index.html' else nombre}"
        lastmod = max((r["fecha"] for r in filas), default=hoy)
        miga = ('<a href="../">Portada</a> › '
                + ('<span aria-current="page">Empleo público</span>' if nombre == "index.html" else
                   f'<a href="./">Empleo público</a> › <span aria-current="page">{esc(miga_final)}</span>'))
        plantilla = h["plantilla"]
        if fuente == FUENTE_PROVINCIA:
            plantilla = plantilla.replace(PIE_GENERAL, PIE_PROVINCIA, 1)
        if indexable:
            plantilla = plantilla.replace(f'<meta name="robots" content="{ROBOTS}">',
                                          f'<meta name="robots" content="{ROBOTS_INDEXABLE}">', 1)
        h["pagina_suelta"](plantilla, carpeta, nombre, {
            "TITLE": esc(f"{titulo} | La Tercera Cámara"),
            "META_DESC": attr(desc),
            "CANONICAL": url,
            "JSONLD": h["jsonld_script"]([{"@type": "CollectionPage", "url": url, "name": titulo,
                                           "inLanguage": "es-ES", "dateModified": lastmod,
                                           "mainEntity": item_list(filas)}]),
            "EDITION_DATE": esc(edicion or f"Datos al {fecha_es(lastmod)}"),
            "MIGA": miga,
            "KICKER": esc(kicker) if kicker else "Empleo público · Oposiciones y concursos del BOE",
            "HEADLINE": esc(h1),
            "STANDFIRST": esc(entradilla),
            "FICHA": ficha if ficha is not None else (f'<dt>Disposiciones</dt><dd><a href="#t-{primero(filas)}">{len(filas)}</a></dd>'
                      if filas else "<dt>Disposiciones</dt><dd>0</dd>") + recuento(filas),
            "CUERPO": cuerpo,
            "FUENTE": fuente or ('Fuente: el índice diario del BOE, apartado «Oposiciones y concursos» (datos '
                       'abiertos). Cada anuncio enlaza a su texto en el BOE, que es el único que da fe: '
                       'plazos y requisitos, allí.'),
            "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
        })
        salidas.append({"url": url, "lastmod": lastmod, "indexable": indexable})

    def cuerpo_organismo(filas: list) -> str:
        # PR-E6: las fichas por organismo, en la misma lista ligera (fila_lista)
        # que /empleo/, las fichas de provincia y los hubs. Sin tarjetas.
        modo["lista"] = True
        notas_vistas.clear()
        try:
            html = por_tipo(filas, con_dept=False)
        finally:
            modo["lista"] = False
        return f'<div class="tr-ix-em-filas tr-ix-em-org">{html}</div>' if html else ""

    # Fichas por departamento.
    enlaces_dept, feeds_dept, feeds_prov = [], [], []
    for s, (nombre, filas) in sorted(por_dept.items(), key=lambda x: x[1][0]):
        pagina(f"{s}.html", f"Empleo público: {nombre}",
               f"Oposiciones, concursos y listas de {nombre} publicadas en el BOE en los últimos "
               f"{VENTANA_PAGINAS} días, con enlace a cada disposición.",
               nombre, f"Lo que {nombre} ha publicado en el BOE (oposiciones y "
               f"concursos) en los últimos {VENTANA_PAGINAS} días.",
               filas, cuerpo_organismo(filas), nombre,
               # M1 (informe 76): «Datos al…» es la fecha del último BOE recogido
               # en el catálogo de empleo, la misma que /empleo/ y los hubs, no la
               # del último anuncio propio del organismo.
               edicion=f"Datos al {fecha_es(ref)}")
        enlaces_dept.append(f'<li><a href="{attr(s)}.html">{esc(nombre)}</a>'
                            f'<span class="ref">{len(filas)}</span></li>')
        feeds_dept.append(f'<li><a href="{attr(s)}.xml">{esc(nombre)}</a></li>')
    def cuerpo_indice(filas: list) -> str:
        # Tanda 8.3: /empleo/ usa la misma lista compacta que las fichas de
        # provincia. Se mantiene la agrupación por clase y «Cargar más».
        modo["lista"] = True
        notas_vistas.clear()
        try:
            html = por_tipo(filas, en_rejilla=True)
        finally:
            modo["lista"] = False
        return f'<div class="tr-ix-em-filas">{html}</div>' if html else ""

    def cuerpo_provincia(filas: list, p: str, n: str) -> str:
        # Tanda 4: todas las fichas de provincia en filas (sin tarjetas). Desde
        # PR-E6, las fichas por organismo también van en filas.
        modo["lista"] = True
        notas_vistas.clear()
        try:
            html = por_tipo(filas, et=ETIQUETA_PROVINCIA)
        finally:
            modo["lista"] = False
        html = f'<div class="tr-ix-em-filas">{html}</div>'
        notas = " ".join(v for k, v in ACLARA_PROVINCIA.items() if k not in NOTA_TURNOS and k in html)
        return (html + (f'<p class="aside-note">{esc(notas)}</p>' if notas else "")
                + f'<p class="tr-ix-em-prov"><a href="/provincias/{attr(p)}.html">Todo lo de {esc(n)} '
                f'en La Tercera Cámara →</a></p>')

    # Fichas por provincia.
    enlaces_prov = []
    for p, filas in sorted(por_prov.items(), key=lambda x: nombres_prov[x[0]]):
        n = nombres_prov[p]
        nc = sum(1 for r in filas if r["tipo"] == "convocatoria")
        pl = "convocatoria" if nc == 1 else "convocatorias"
        # Title sin cifra (informe-05): la cifra va en la description, con su
        # alcance; no se calculan plazos abiertos.
        pagina(f"provincia-{p}.html",
               f"Oposiciones y empleo público en {n}" if nc else f"Empleo público en {n}",
               (f"{nc} {pl} {'publicada' if nc == 1 else 'publicadas'} en el BOE en los últimos {VENTANA_PAGINAS} días que "
                f"nombran {n} en el título: oposiciones y concursos, con enlace a cada una." if nc else
                f"Oposiciones y concursos del BOE que nombran {n} en el título, últimos "
                f"{VENTANA_PAGINAS} días."),
               f"Empleo público en {n}",
               texto_recuento_provincia(nc, n, {ETIQUETA_PROVINCIA[t]: k for t, _e, _ in TIPOS if t != "convocatoria"
                                                 and (k := sum(1 for r in filas if r["tipo"] == t))}),
               filas, cuerpo_provincia(filas, p, n), n, indexable=nc > 0,
               ficha=f'<dt>{TOTAL_PROVINCIA}</dt><dd><a href="#t-{primero(filas)}">{len(filas)}</a></dd>'
                     + recuento(filas, ETIQUETA_PROVINCIA),
               edicion=texto_fecha_provincia(filas, fecha_es),
               kicker="Empleo público · Oposiciones y concursos del BOE",
               fuente=FUENTE_PROVINCIA)
        enlaces_prov.append(f'<li><a href="provincia-{attr(p)}.html">{esc(n)}</a>'
                            f'<span class="ref">{len(filas)}</span></li>')
        feeds_prov.append(f'<li><a href="provincia-{attr(p)}.xml">{esc(n)}</a></li>')
    # Índice.
    corte = (dt.date.fromisoformat(hoy) - dt.timedelta(days=DIAS_PORTADA)).isoformat()
    recientes = [r for r in regs if r["fecha"] >= corte] or regs[:MAX_FILAS]
    # Índice con el lenguaje de /tramitacion/ y /seguimiento/ (.tr-ix): el
    # recuento por tipo pasa de la ficha a una caja de resumen y al lado van
    # las cifras reales de la ventana. La rejilla por clase (04-11-2026) no cambia.
    resumen = "" if not recientes else (f'<div class="tr-ix-resumen tr-ix-em-resumen"><dl class="tr-ix-cifras">'
               f'{recuento_llano(recientes)}</dl>'
               f'<p class="tr-ix-leyes"><span>Últimos {DIAS_PORTADA} días</span><b>{len(recientes)}</b>'
               f'<span>anuncios de empleo público</span></p></div>')
    convoc = sum(1 for r in recientes if r["tipo"] == "convocatoria")
    lado = ('<aside class="tr-ix-lado" aria-labelledby="em-cifras"><h2 id="em-cifras">En cifras</h2>'
            f'<p class="tr-ix-gr tr-ix-em-rep"><b>{convoc}</b><span>oposiciones y otras convocatorias de plazas en '
            f'{DIAS_PORTADA} días</span></p>'
            f'<p class="tr-ix-gr"><b>{sum(1 for r in regs if r["fecha"] == ref)}</b><span>anuncios '
            f'en el BOE del {esc(fecha_es(ref))}</span></p>'
            f'<p class="tr-ix-gr"><b>{len(por_dept)}</b><span>organismos convocantes</span></p>'
            f'<p class="tr-ix-gr"><b>{len(por_prov)}</b><span><a href="{ENLACE_PROVINCIAS}">provincias →</a></span></p>'
            '<h3 class="tr-ix-em-rep">Canales</h3>'
            f'<p class="tr-ix-em-rep"><a href="{RSS_EMPLEO}">Todo el empleo público (RSS) →</a></p>'
            '<p class="tr-ix-em-rep"><a href="#avisos">Canales por provincia y organismo →</a></p></aside>')
    local = desglose_local(regs)
    listas = ('<div class="tr-ix-em-dos">'
              f'<section aria-labelledby="organismos"><h2 id="organismos">Por organismo convocante</h2>'
              f'<ul class="ix-lista tr-ix-em-lista">{"".join(enlaces_dept)}</ul>'
              + (f'<p class="ref tr-ix-em-local"><b>Administración Local</b>, por tipo de entidad: '
                 + ", ".join(f"{n} {esc(t)}" for t, n in local) + '.</p>' if local else '')
              + '</section>'
              + (f'<section aria-labelledby="provincias"><h2 id="provincias">Por provincia</h2>'
                 f'<ul class="ix-lista tr-ix-em-lista">{"".join(enlaces_prov)}</ul></section>'
                 if enlaces_prov else "") + '</div>')
    # PR-E1 (hub ligero): en lugar del volcado de cientos de filas, las
    # últimas PORTADA_ULTIMAS oposiciones (primero las estatales recientes) y
    # accesos visibles a las provincias con más convocatorias. El resto vive
    # en las páginas por provincia y organismo y en el RSS. No se calcula
    # ningún plazo: cada fila lleva el literal del boletín.
    ultimas = portada_ultimas(recientes)
    modo["lista"] = True
    notas_vistas.clear()
    try:
        filas_html = "".join(fila(r, True) for r in ultimas)
    finally:
        modo["lista"] = False
    top = sorted(((p, sum(1 for r in fs if r["tipo"] == "convocatoria")) for p, fs in por_prov.items()),
                 key=lambda x: (-x[1], nombres_prov[x[0]]))
    resto = sorted((nombres_prov[p] for p in por_prov if p not in {q for q, _ in top[:PROVINCIAS_TOP]}))
    top = [(p, n) for p, n in top if n][:PROVINCIAS_TOP]
    otras = resto[:2]  # ejemplos de las que no salen arriba, por orden alfabético
    bloque_prov = ("" if not top else
                   '<section aria-labelledby="provincias"><h2 id="provincias">Oposiciones por provincia</h2>'
                   f'<p>Las {len(top)} provincias con más convocatorias en los últimos {DIAS_PORTADA} días:</p>'
                   '<ul class="ix-lista tr-ix-em-lista em-prov-top">'
                   + "".join(f'<li><a href="provincia-{attr(p)}.html">{esc(nombres_prov[p])} →</a>'
                             f'<span class="ref">{n}</span></li>' for p, n in top)
                   + '</ul><p class="em-prov-todas">'
                   f'<a href="{ENLACE_PROVINCIAS}">¿No ves la tuya'
                   + (f' ({esc(", ".join(otras))}…)' if otras else "")
                   + f'? Ver las {len(por_prov)} provincias →</a></p><p class="tr-ix-em-prov">'
                   f'<a href="{ENLACE_ORGANISMOS}">Por organismo convocante →</a> · '
                   f'<a href="{RSS_EMPLEO}">Canal RSS →</a></p>'
                   f'<p class="tr-ix-em-prov em-sueldos-acceso"><a href="{empleo_sueldos.RUTA[len("/empleo/"):]}">'
                   'Sueldos de funcionarios por grupo (A1–C2): cifras oficiales →</a></p></section>')
    lista_ultimas = ("" if not ultimas else
                     '<section class="em-sec" id="p-convocatoria"><h2 id="t-convocatoria">'
                     f'{esc(ETIQUETA_PROVINCIA["convocatoria"])}: las últimas</h2>'
                     '<p class="aside-note">Oposición: examen. Concurso: valoración de méritos. '
                     'Concurso-oposición: las dos cosas.</p>'
                     f'<p>Las {len(ultimas)} más recientes, con prioridad para las de la Administración del Estado. '
                     'El plazo de cada una es el que dice el BOE; consúltalo siempre en el texto oficial.</p>'
                     f'<div class="tr-ix-em-filas"><ul class="ix-lista">{filas_html}</ul></div>'
                     f'<p class="aside-note">¿Buscas más? Todas, en las páginas '
                     f'<a href="{ENLACE_PROVINCIAS}">por provincia</a> y '
                     f'<a href="{ENLACE_ORGANISMOS}">por organismo</a> y en el '
                     f'<a href="{RSS_EMPLEO}">canal RSS</a>.</p></section>')
    # PR-E3: la guía de sueldos se escribe antes de los hubs de PR-E4 para que
    # sueldos_existe sea True también desde un directorio de salida limpio.
    salidas.append(pagina_sueldos(h, carpeta, site, esc, attr))

    # PR-E4: hubs por grupo (A1–C2) y por ámbito. Se enlazan desde /empleo/
    # después de «las últimas» para no mover las provincias del primer pantallazo.
    modo["lista"] = True
    hub_llano = True
    notas_vistas.clear()
    try:
        hubs, accesos_hubs, rec_hubs = empleo_grupos.generar(
            h, regs, fila_lista, tiene_ficha, es_convocatoria, ref, fecha_es,
            sueldos_existe=(carpeta / "sueldos-funcionarios.html").exists())
    finally:
        modo["lista"] = False
        hub_llano = False
    salidas.extend(hubs)
    # La línea anual mira todo el estado guardado, no solo la ventana de 90 días:
    # una convocatoria publicada este año no deja de estar publicada al salir de ella.
    salidas.extend(empleo_cuerpos.generar(
        {**h, "hoy": hoy}, regs,
        [{"id": k, **v} for k, v in estado["registros"].items()]))

    organismos = (f'<section aria-labelledby="organismos"><h2 id="organismos">Por organismo convocante</h2>'
                  f'<p><a href="{ENLACE_ORGANISMOS}">Los {len(por_dept)} organismos que han publicado en '
                  f'{DIAS_PORTADA} días →</a></p>'
                  + (f'<p class="ref tr-ix-em-local"><b>Administración Local</b>, por tipo de entidad: '
                     + ", ".join(f"{n} {esc(t)}" for t, n in local) + '.</p>' if local else '')
                  + '</section>') if por_dept else ""
    # PR-E1 (informe 67): las provincias, lo primero tras la entradilla; las
    # cifras, después (en móvil, las del lado van al final: CSS).
    cuerpo = ('<div class="tr-ix tr-ix-em"><div class="tr-ix-main">'
              + bloque_prov
              + f'<p>Lo que el BOE publica cada día sobre empleo público, en lenguaje llano. '
              f'Datos hasta el BOE del {esc(fecha_es(ref))}, el último recogido.</p>'
              + (resumen if recientes else "")
              + (lista_ultimas or
                 '<p>Aún no hay disposiciones recogidas: la sección se llena con cada BOE nuevo.</p>')
              + accesos_hubs
              + empleo_cuerpos.bloque_hub(esc, attr)
              + organismos
              + (avisos(feeds_prov, feeds_dept) if regs else "")
              + '<p class="aside-note">Cómo se clasifica: el tipo sale de palabras del título y del '
              'apartado del BOE en que se publica («admitidos», «tribunal», «aprobados», «libre designación», '
              '«convoca»…), en ese orden de prioridad; la provincia, de que el título la nombre. '
              'Es una ayuda para encontrar, no un dato oficial.</p></div>' + lado + '</div>')
    pagina("index.html", "Empleo público: oposiciones y concursos del BOE",
           "Oposiciones, concursos, listas de admitidos y tribunales publicados en el BOE, "
           "por organismo y provincia, con enlace a cada disposición y canal RSS.",
           "Empleo público en el BOE",
           "Oposiciones, traslados, listas de admitidos, tribunales y resultados que publica el BOE, "
           "por provincia y por organismo.", ultimas or recientes, cuerpo, "", ficha="",
           indexable=True)  # Tanda E1: /empleo/ sin noindex y en el sitemap
    # Índices ligeros (E-2b): el aviso del buscador enlaza aquí, no a un ancla
    # de la misma página (con la búsqueda activa el salto no limpiaba el filtro).
    if enlaces_prov:
        pagina("provincias.html", "Empleo público por provincia",
               "Provincias nombradas en los títulos de oposiciones y concursos del BOE.",
               "Empleo público por provincia",
               f"Disposiciones de los últimos {DIAS_PORTADA} días cuyo título nombra la provincia. "
               "Cada enlace abre el listado completo de esa provincia (sin el tope de la portada).",
               recientes,
               f'<ul class="ix-lista tr-ix-em-lista">{"".join(enlaces_prov)}</ul>',
               "Por provincia", ficha="")
    if enlaces_dept:
        pagina("organismos.html", "Empleo público por organismo convocante",
               "Organismos convocantes de oposiciones y concursos del BOE.",
               "Empleo público por organismo convocante",
               f"Disposiciones de los últimos {DIAS_PORTADA} días por organismo. "
               "Cada enlace abre el listado completo de ese organismo.",
               recientes,
               f'<ul class="ix-lista tr-ix-em-lista">{"".join(enlaces_dept)}</ul>',
               "Por organismo", ficha="")
    # Fichas propias indexables para convocatorias estatales/universitarias (PR-E2).
    def _titulo_ficha(r: dict, c: dict) -> str:
        cu = c.get("cuerpo") or empleo_campos.cuerpo_estado(r.get("titulo") or "")
        pl = c.get("plazas")
        org_t = nombre_organismo(r)
        pref = f"{empleo_campos._plural(pl, 'plaza')}: " if pl else ""
        generico = bool(re.match(r"^concurso de acceso a plazas? (?:vinculadas? )?de cuerpos docentes", cu.lower()))
        if cu and not generico:
            cand = f"{pref}{cu}"
            if len(cand) <= 68:
                return cand
            prim = re.split(r"[,;(]", cu, maxsplit=1)[0].strip()
            if len(prim) >= 16 and len(f"{pref}{prim}") <= 68:
                return f"{pref}{prim}"
        if pl:
            return f"{empleo_campos._plural(pl, 'plaza')} · {r['id']}"
        cand_org = f"Convocatoria {_de_organismo(org_t)} ({r['id']})"
        if len(cand_org) <= 68:
            return cand_org
        return f"Convocatoria de empleo público ({r['id']})"

    def _desc_ficha(r: dict, c: dict) -> str:
        org_t = nombre_organismo(r)
        partes = [f"Convocatoria {_de_organismo(org_t)} ({r['id']}), publicada en el BOE el {fecha_es(r['fecha'])}."]
        if c.get("plazas"):
            partes.append(f"{empleo_campos._plural(c['plazas'], 'plaza')}.")
        if c.get("grupo"):
            partes.append(f"Grupo {c['grupo']}.")
        sis = c.get("sistema") or r.get("proc")
        if sis:
            partes.append(f"Sistema: {sis}.")
        return " ".join(partes)

    # PR B: títulos únicos de las fichas. Si el título base se repite, se añade
    # el organismo convocante; si sigue repetido, el identificador BOE-A.
    # Solo datos del propio registro.
    _base_tit = {}
    for r in regs:
        if tiene_ficha(r):
            _base_tit[r["id"]] = _titulo_ficha(r, empleo_campos.activos(r))
    _org_por_id = {r["id"]: nombre_organismo(r) for r in regs if r["id"] in _base_tit}
    titulos_unicos = titulos_ficha_unicos(_base_tit, _org_por_id)

    n_fichas = 0
    for r in regs:
        if not tiene_ficha(r):
            continue
        n_fichas += 1
        nombre_f = f"{r['id']}.html"
        url_f = f"{site}empleo/{nombre_f}"
        c = empleo_campos.activos(r)
        org = nombre_organismo(r)
        cu = c.get("cuerpo") or empleo_campos.cuerpo_estado(r.get("titulo") or "") or resumen_limpio(r)
        plazas = c.get("plazas")
        grupo = c.get("grupo")
        sistema = c.get("sistema") or r.get("proc") or ""
        turnos = dict(c.get("turnos") or {})
        if not turnos and r.get("turno") in ("libre", "promocion interna"):
            turnos = {r["turno"]: None}
        pl_txt = plazo_tarjeta(r)
        h1_txt = f"{empleo_campos._plural(plazas, 'plaza')} · {cu}" if plazas else cu
        tit_f = titulos_unicos.get(r["id"]) or _titulo_ficha(r, c)
        desc_f = _desc_ficha(r, c)
        boe_href = r.get("url") or url_boe(r["id"])
        pdf_href = url_pdf(r)

        dl = [f"<dt>Organismo</dt><dd>{esc(org)}</dd>"]
        if grupo:
            etq_g = "Grupo" if grupo == "B" else "Subgrupo"
            # PR-E3: con grupo/subgrupo verificado, enlace a la guía oficial de
            # sueldos, al ancla de ese grupo (si hay varios, uno por grupo).
            gs = empleo_sueldos.grupos_de_ficha(grupo)
            enl_g = ""
            if gs:
                enl_g = (' <span class="em-ficha-sueldo">('
                         + " · ".join(f'<a href="{attr(empleo_sueldos.url_sueldos_grupo(g)[len("/empleo/"):])}">'
                                      f'Sueldo oficial {esc(g)} →</a>' for g in gs)
                         + ')</span>')
            dl.append(f"<dt>{etq_g}</dt><dd>{esc(grupo)}{enl_g}</dd>")
        if plazas:
            dl.append(f"<dt>Plazas</dt><dd>{plazas}</dd>")
        if sistema:
            dl.append(f"<dt>Sistema</dt><dd>{esc(sistema)}</dd>")
        if turnos:
            dl.append(f"<dt>Turno</dt><dd>{esc(texto_turnos(turnos, c))}</dd>")
        if pl_txt:
            dl.append(f"<dt>Plazo de solicitud</dt><dd>{esc(pl_txt)}</dd>")
        dl.append(f"<dt>Referencia</dt><dd>{esc(r['id'])}</dd>")
        dl.append(f'<dt>Publicación</dt><dd><time datetime="{attr(r["fecha"])}">{esc(fecha_es(r["fecha"]))}</time></dd>')

        diario_p = diario_html(r, pl_txt, "p", "em-ficha-diario")
        enlaces_nav = [f'<a href="./">Empleo público</a>',
                       f'<a href="{attr(slug(r["dept"]))}.html">{esc(nombre_dept(r["dept"]))}</a>']
        for p_sl in (r.get("prov") or []):
            if p_sl in nombres_prov:
                enlaces_nav.append(f'<a href="provincia-{attr(p_sl)}.html">{esc(nombres_prov[p_sl])}</a>')
        pdf_a = (f'<a class="em-boe-pdf" href="{attr(pdf_href)}" target="_blank" rel="noopener">PDF oficial en boe.es →</a>'
                 if pdf_href else "")
        sueldo_bloque = empleo_rpt.bloque_sueldo_ficha(r, esc, attr)
        cuerpo_f = (
            f'<p class="em-ficha-tit-of"><b>Título oficial en el BOE:</b> {esc(r["titulo"])}</p>'
            + diario_p
            + sueldo_bloque
            + f'<p class="em-ficha-boe"><a class="em-boe-enlace" href="{attr(boe_href)}" target="_blank" rel="noopener">'
              f'Consultar texto oficial en boe.es ({esc(r["id"])}) →</a>{pdf_a}</p>'
            + ('<p class="aside-note">Las bases, el temario y los requisitos oficiales figuran exclusivamente en '
               'el Boletín Oficial del Estado. La Tercera Cámara nunca calcula fechas límite ni días restantes.</p>'
               if pl_txt else
               '<p class="aside-note">Consulta el plazo en el texto oficial del BOE. Las bases, el temario y los '
               'requisitos oficiales figuran en el Boletín Oficial del Estado. La Tercera Cámara nunca calcula '
               'fechas límite ni días restantes.</p>')
            + empleo_cuerpos.enlace_ficha(r, esc, attr)
            + f'<p class="em-ficha-nav">Ver más en: {" · ".join(enlaces_nav)}</p>'
        )
        miga_f = '<a href="../">Portada</a> › <a href="./">Empleo público</a> › <span aria-current="page">Convocatoria</span>'
        jsonld_f = h["jsonld_script"]([
            {
                "@type": "WebPage",
                "url": url_f,
                "name": h1_txt,
                "description": desc_f,
                "inLanguage": "es-ES",
                "datePublished": r["fecha"],
                "dateModified": r["fecha"],
                "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara", "url": site},
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Portada", "item": site},
                    {"@type": "ListItem", "position": 2, "name": "Empleo público", "item": f"{site}empleo/"},
                    {"@type": "ListItem", "position": 3, "name": "Convocatoria", "item": url_f},
                ],
            },
        ])
        pl_f = h["plantilla"].replace(f'<meta name="robots" content="{ROBOTS}">',
                                      f'<meta name="robots" content="{ROBOTS_INDEXABLE}">', 1)
        h["pagina_suelta"](pl_f, carpeta, nombre_f, {
            "TITLE": esc(f"{tit_f} | La Tercera Cámara"),
            "META_DESC": attr(desc_f),
            "CANONICAL": url_f,
            "JSONLD": jsonld_f,
            "EDITION_DATE": esc(f"BOE del {fecha_es(r['fecha'])}"),
            "MIGA": miga_f,
            "KICKER": {"estado": "Empleo público · Convocatoria estatal",
                       "universidad": "Empleo público · Convocatoria universitaria",
                       "autonomica": "Empleo público · Convocatoria autonómica"}.get(
                           empleo_campos.familia(r), "Empleo público · Convocatoria"),
            "HEADLINE": esc(h1_txt),
            "STANDFIRST": esc(f"Convocatoria {_de_organismo(org)}, publicada en el BOE el {fecha_es(r['fecha'])}."),
            "FICHA": "".join(dl),
            "CUERPO": cuerpo_f,
            "FUENTE": (f'Fuente: Boletín Oficial del Estado, sección II.B «Oposiciones y concursos» ({esc(r["id"])}). '
                       'El único texto oficial con valor jurídico es el publicado en boe.es.'),
            "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
        })
        salidas.append({"url": url_f, "lastmod": r["fecha"], "indexable": True})

    generar_paginas.resumen = {"departamentos": len(por_dept), "provincias": len(por_prov),
                               "disposiciones": len(regs), "fichas": n_fichas, "hubs": rec_hubs}
    return salidas


generar_paginas.resumen = {}


def pagina_sueldos(h: dict, carpeta: pathlib.Path, site: str, esc, attr) -> dict:
    """PR-E3: /empleo/sueldos-funcionarios.html, guía evergreen con las
    retribuciones oficiales del personal funcionario por grupo/subgrupo
    (empleo_sueldos). Datos estáticos: no depende del BOE del día ni calcula
    ninguna fecha."""
    es = empleo_sueldos
    nombre = es.RUTA.rsplit("/", 1)[1]
    url = f"{site}empleo/{nombre}"
    titulo = "Sueldos de funcionarios por grupo (A1–C2): cifras oficiales"
    h1 = "Sueldos de funcionarios por grupo (A1–C2)"
    desc = ("Sueldo base, pagas extra, trienios y complemento de destino de los funcionarios "
            "de los grupos A1, A2, B, C1 y C2 y de las agrupaciones profesionales, con las "
            "tablas oficiales de Hacienda de 2026.")
    f = es.FUENTE
    indice = " · ".join(
        f'<a href="#{es.ancla_grupo(c)}">{esc(es.GRUPOS[c]["nombre"])}</a>' for c in es.ORDEN)
    cuerpo = (
        '<div class="em-sueldos">'
        f'<p class="em-sueldos-vigencia"><b>{esc(f["vigencia"])}.</b> Son importes brutos del '
        'personal funcionario, antes de impuestos y cotizaciones.</p>'
        f'<p class="aside-note em-sueldos-indice">Ir a: {indice}</p>'
        '<section aria-labelledby="em-s-basicas"><h2 id="em-s-basicas">Sueldo base, pagas extra y trienios</h2>'
        '<p>El sueldo base depende solo del grupo. Se cobra en 12 pagas mensuales y 2 pagas extra '
        '(junio y diciembre); la <b>base anual</b> suma las 14. La <b>paga extra</b> es el sueldo base '
        'que se cobra en cada una de esas dos pagas. El <b>trienio</b> es lo que se añade por cada '
        'tres años de servicio.</p>'
        + es.tabla_basicas_html(esc) +
        '</section>'
        '<section aria-labelledby="em-s-destino"><h2 id="em-s-destino">Complemento de destino</h2>'
        '<p>Cada puesto tiene un nivel, del 1 al 30, y cada nivel, un complemento de destino. '
        'La ley marca qué niveles puede tener un puesto según el grupo. Los <b>niveles</b> de la tabla '
        'son los de la Administración del Estado (para las agrupaciones profesionales, los del '
        'antiguo grupo E). El <b>total sin específico</b> suma el sueldo base anual y el complemento '
        'de destino anual, sin trienios.</p>'
        + es.tabla_destino_html(esc) +
        '</section>'
        f'<p class="aside-note em-sueldos-aviso"><b>Qué no incluyen estas cifras.</b> {esc(es.AVISO)}</p>'
        '<section aria-labelledby="em-s-grupos"><h2 id="em-s-grupos">Detalle por grupo</h2>'
        + "".join(es.bloque_grupo_html(c, esc) for c in es.ORDEN) +
        '</section>'
        '<section aria-labelledby="em-s-2027"><h2 id="em-s-2027">Y en 2027</h2>'
        f'<p>El <a href="{attr(f["norma_2027_url"])}" target="_blank" rel="noopener">{esc(f["norma_2027"])}</a> '
        'aprueba una subida del 4,5 % respecto a los importes vigentes a 31 de diciembre de 2026, '
        'con efectos desde el 1 de enero de 2027. Además, el Real Decreto-ley 14/2025 prevé un '
        '0,5 % adicional de 2026, condicionado al IPC de ese año, que se aprobaría, en su caso, '
        'en 2027. Esta página recoge las tablas oficiales de 2026.</p>'
        '</section>'
        '<section aria-labelledby="em-s-fuentes"><h2 id="em-s-fuentes">Fuentes oficiales</h2>'
        '<ul class="em-sueldos-fuentes">'
        f'<li><a href="{attr(f["tabla_url"])}" target="_blank" rel="noopener">{esc(f["tabla"])}</a> '
        '(Dirección General de Costes de Personal, Ministerio de Hacienda).</li>'
        f'<li><a href="{attr(f["cuantias_url"])}" target="_blank" rel="noopener">{esc(f["cuantias"])}</a> '
        '(Ministerio de Hacienda).</li>'
        f'<li><a href="{attr(f["pagina_hacienda"])}" target="_blank" rel="noopener">Retribuciones del '
        'personal funcionario</a>, página de la Dirección General de Costes de Personal.</li>'
        f'<li><a href="{attr(f["norma_url"])}" target="_blank" rel="noopener">{esc(f["norma"])}</a> '
        f'({esc(f["norma_id"])}), en el BOE.</li>'
        f'<li>Niveles por grupo: <a href="{attr(f["niveles_url"])}" target="_blank" rel="noopener">'
        f'{esc(f["niveles"])}</a>; agrupaciones profesionales: '
        f'<a href="{attr(f["niveles_ap_url"])}" target="_blank" rel="noopener">{esc(f["niveles_ap"])}</a>. '
        'Grupos y titulación: <a href="' + attr(f["ebep_url"]) + '" target="_blank" rel="noopener">'
        'Estatuto Básico del Empleado Público, artículo 76</a>.</li>'
        '</ul>'
        '<p class="aside-note">Las comunidades autónomas y las entidades locales pueden tener '
        'sus propios niveles y complementos. Las cifras oficiales con valor son las de la norma '
        'y las tablas publicadas.</p>'
        '</section>'
        '<p class="em-ficha-nav">Ver más en: <a href="./">Empleo público</a> · '
        f'<a href="{ENLACE_PROVINCIAS}">Oposiciones por provincia</a></p>'
        '</div>')
    miga = ('<a href="../">Portada</a> › <a href="./">Empleo público</a> › '
            '<span aria-current="page">Sueldos de funcionarios</span>')
    jsonld = h["jsonld_script"]([
        {"@type": "WebPage", "url": url, "name": h1, "description": desc, "inLanguage": "es-ES",
         "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara", "url": site}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Portada", "item": site},
            {"@type": "ListItem", "position": 2, "name": "Empleo público", "item": f"{site}empleo/"},
            {"@type": "ListItem", "position": 3, "name": "Sueldos de funcionarios", "item": url},
        ]},
    ])
    pl = h["plantilla"].replace(f'<meta name="robots" content="{ROBOTS}">',
                                f'<meta name="robots" content="{ROBOTS_INDEXABLE}">', 1)
    h["pagina_suelta"](pl, carpeta, nombre, {
        "TITLE": esc(f"{titulo} | La Tercera Cámara"),
        "META_DESC": attr(desc),
        "CANONICAL": url,
        "JSONLD": jsonld,
        "EDITION_DATE": esc(f"Retribuciones oficiales de {f['anio']}"),
        "MIGA": miga,
        "KICKER": "Empleo público · Sueldos oficiales",
        "HEADLINE": esc(h1),
        "STANDFIRST": esc("Cuánto cobra un funcionario según su grupo, con las tablas oficiales de "
                          "Hacienda: sueldo base, pagas extra, trienios y complemento de destino. "
                          "El complemento específico y otros complementos dependen de cada puesto."),
        "FICHA": "",
        "CUERPO": cuerpo,
        "FUENTE": ("Fuente: tablas oficiales de retribuciones del personal funcionario de la Dirección "
                   "General de Costes de Personal (Ministerio de Hacienda) y normas publicadas en el BOE."),
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    return {"url": url, "lastmod": f"{f['anio']}-01-01", "indexable": True}
