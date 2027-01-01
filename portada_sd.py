"""Portada «Sala y diario» (fase 3 del rediseño).

Módulo determinista que ensambla la composición de la portada real:
- Primera pantalla dividida: La Sala (hemiciclo SVG provisional con orden_hemiciclo()
  y nota ilustrativa) + El Lector (fecha, edición, noticia principal y 2 secundarias).
- Franja de edición y cifras clave reales del día + acceso directo a guías activas
  («Pensiones 2027») + tira compacta de ediciones.
- Cuerpo editorial en dos columnas:
  · Izquierda: «El BOE en detalle» con filtros de las categorías reales presentes
    en la edición (sin inventar categorías), listado sin duplicar las piezas del
    lector, dossier editorial «Lo que te cambia» («Pensiones 2027» y empleo) y
    nombramientos y ceses del día.
  · Derecha: «Las Cortes» (banda de legislatura, últimas votaciones, decretos-ley,
    diputados destacados), «Lo más consultado» y buscador rápido.

Reglas:
- 100 % determinista, sin LLM, sin red en build, sin dependencias nuevas.
- Todo el contenido en el HTML inicial con enlaces <a> reales.
- Sin tarjetas genéricas, sin subrayados en titulares ni navegación, sin la palabra
  «boletín».
"""

from __future__ import annotations

import html as html_mod
import json
import pathlib
import re

from html.parser import HTMLParser

import congreso_datos as cd
import legislatura
import portada as _portada

RAIZ = pathlib.Path(__file__).resolve().parent



def _esc(s) -> str:
    return html_mod.escape(str(s or ""), quote=False)


def _attr(s) -> str:
    return html_mod.escape(str(s or ""), quote=True)

def _enlazar_flecha(texto: str, flecha: str = "→") -> str:
    """Une la última palabra con la flecha mediante espacio irrompible y nowrap."""
    partes = str(texto or "").rsplit(" ", 1)
    if len(partes) == 2:
        return (
            f'<span>{_esc(partes[0])} '
            f'<span class="sd-no-partir">{_esc(partes[1])}&nbsp;<span aria-hidden="true">{flecha}</span></span></span>'
        )
    return f'<span class="sd-no-partir">{_esc(texto)}&nbsp;<span aria-hidden="true">{flecha}</span></span>'


_MESES_ES = (
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)
_RE_FECHA_BOE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_RE_RDL_PREFIJO_FECHA = re.compile(
    r"^Real Decreto-ley\s+\d+/\d{4},\s*de\s+\d{1,2}\s+de\s+[a-záéíóúñ]+(?:\s+de\s+\d{4})?,\s*",
    re.I,
)
_RE_RDL_CONECTOR = re.compile(r"^(?:por el que|por la que)\s+se\s+", re.I)
_RE_RDL_PREF = re.compile(
    r"^Real Decreto-ley\s+\d+/\d{4}(?:,\s*de\s+\d+\s+de\s+[a-záéíóúñ]+(?:\s+de\s+\d{4})?)?,?\s*",
    re.I,
)
_RE_RDL_APROB = re.compile(
    r",?\s*aprobad[oa]s?\s+por\s+(?:el\s+)?Real Decreto Legislativo\s+\d+/\d{4}"
    r"(?:,\s*de\s+\d+\s+de\s+[a-záéíóúñ]+)?,?",
    re.I,
)
_RE_RDL_TREF = re.compile(r"\bel texto refundido de la Ley del\s+", re.I)
_RE_RDL_BOILER = re.compile(
    r"^(?:"
    r"por el que se (?:modifican?|aprueban?|adoptan?|establecen?|prorrogan?|regulan?|actualizan?|crean?|declaran?)\s+"
    r"(?:para \d{4}\s+)?(?:la aplicación del?\s+|el |la |los |las )?"
    r"|de medidas (?:urgentes )?(?:en materia de |para (?:el |la |los |las )?|de )?"
    r"|para (?:el |la |los |las )?"
    r"|de "
    r")",
    re.I,
)
_PREPOS_FINAL = {"de", "del", "en", "el", "la", "los", "las", "y", "e", "o", "u", "a", "al", "por", "para", "con", "sin", "sobre", "entre"}


def _fecha_boe(texto: str) -> tuple[int, int, int] | None:
    m = _RE_FECHA_BOE.search(str(texto or ""))
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return (y, mo, d)


def rango_fechas_decretos(decretos: list[dict]) -> str:
    """Rango de fechas en lenguaje llano a partir del campo BOE real, o '' si no hay datos."""
    fechas = [f for f in (_fecha_boe(r.get("boe") or "") for r in (decretos or [])) if f]
    if not fechas:
        return ""
    a, b = min(fechas), max(fechas)
    if a == b:
        return f"Publicado en el BOE el {a[2]} de {_MESES_ES[a[1]]} de {a[0]}."
    if a[0] == b[0] and a[1] == b[1]:
        return f"Publicados en el BOE del {a[2]} al {b[2]} de {_MESES_ES[a[1]]} de {a[0]}."
    if a[0] == b[0]:
        return f"Publicados en el BOE del {a[2]} de {_MESES_ES[a[1]]} al {b[2]} de {_MESES_ES[b[1]]} de {a[0]}."
    return (
        f"Publicados en el BOE del {a[2]} de {_MESES_ES[a[1]]} de {a[0]} "
        f"al {b[2]} de {_MESES_ES[b[1]]} de {b[0]}."
    )


_LIMITE_TITULO_CORTO = 170
_RE_FECHA_TRAS_COMA = re.compile(r"^\s*de\s+\d{1,2}\s+de\s+[a-záéíóúñ]+", re.I)


def _limites_naturales(t: str) -> list[int]:
    """Posiciones de corte que dejan una frase entera: coma (no la de una fecha),
    punto y coma, « y », « e » o « para »."""
    cortes = set()
    for m in re.finditer(r"[,;]", t):
        if m.group(0) == "," and _RE_FECHA_TRAS_COMA.match(t[m.end():]):
            continue
        cortes.add(m.start())
    for m in re.finditer(r"\s(?:y|e)\s", t):
        # «entre el 28 de octubre y el 4 de noviembre»: la «y» une fechas, no frases.
        if re.match(r"(?:el|la|los|las)?\s*\d", t[m.end():]):
            continue
        # Solo separa frases si lo que sigue empieza otra cláusula o complemento.
        if not re.match(r"(?:el|la|los|las|de|del|se|por|para|otras|otros|medidas)\b", t[m.end():], re.I):
            continue
        cortes.add(m.start())
    for m in re.finditer(r"\spara\s", t):
        cortes.add(m.start())
    return sorted(c for c in cortes if c > 0)


_LIMITE_PRIMERA_COMA = 120
_RE_RDL_PREPOSICION_INICIAL = re.compile(r"^(?:de|del|sobre)\s+", re.I)
_FINAL_INCOMPLETO = _PREPOS_FINAL | {
    "ni", "que", "se", "según", "mediante", "contra", "desde", "hasta",
    "durante", "tras", "como", "así", "un", "una", "unos", "unas", "su", "sus",
}
_FORMA_SOCIETARIA = re.compile(r"^\s*(?:S\.\s?A\.|S\.\s?L\.|S\.\s?M\.\s?E\.|S\.\s?Coop\.)", re.I)


def _primer_tramo_completo(t: str) -> str:
    """Lo anterior a la primera coma, si forma por sí solo una frase completa."""
    m = re.search(r",(?!\d)", t)  # no parte números decimales
    if not m:
        return ""
    izq, der = t[:m.start()].strip(), t[m.end():].strip()
    palabras = izq.split()
    if len(palabras) < 4 or not der:
        return ""
    if palabras[-1].lower() in _FINAL_INCOMPLETO:
        return ""
    # La fecha de una ley o la forma de una sociedad pertenecen al nombre anterior.
    if _RE_FECHA_TRAS_COMA.match(der) or _FORMA_SOCIETARIA.match(der):
        return ""
    if izq.count("(") != izq.count(")") or izq.count("«") != izq.count("»"):
        return ""
    return izq


_VERBOS_RDL_SINGULAR = {
    "modifican": "modifica",
    "adoptan": "adopta",
    "aprueban": "aprueba",
    "establecen": "establece",
    "prorrogan": "prorroga",
    "regulan": "regula",
}
_RE_RDL_SEGUNDO_ASUNTO = re.compile(r"[\s,]+y\s+por\s+(?:el|la)\s+que\s+se\s+", re.I)


def _verbo_activo_singular(t: str) -> str:
    """Lee el verbo inicial (y los coordinados con él) en singular: el RDL actúa."""
    formas = set(_VERBOS_RDL_SINGULAR) | set(_VERBOS_RDL_SINGULAR.values())
    m = re.match(r"^([^\W\d_]+)(?=\s|$)", t)
    if not m or m.group(1).lower() not in formas:
        return t
    inicial = m.group(1)
    salida = _VERBOS_RDL_SINGULAR.get(inicial.lower(), inicial)
    resto = t[m.end():]
    while True:
        c = re.match(r"^(\s+y\s+)(?:se\s+)?([^\W\d_]+)(?=\s|$)", resto, re.I)
        if not c or c.group(2).lower() not in formas:
            break
        segundo = c.group(2)
        salida += c.group(1) + _VERBOS_RDL_SINGULAR.get(segundo.lower(), segundo)
        resto = resto[c.end():]
    return salida + resto


def _titulo_corto_rdl_original(numero: str, titulo: str, max_len: int = _LIMITE_TITULO_CORTO) -> str:
    """Título breve determinista: «RDL N/AAAA: » + el asunto del título oficial,
    sin el prefijo «Real Decreto-ley N/AAAA, de …,» ni «por el que se», y sin la
    preposición inicial «de», «del» o «sobre».

    Si el asunto supera unos 120 caracteres, se corta en la primera coma cuando lo
    anterior es una frase completa. Si no, y supera max_len, se corta solo en otro
    límite natural (coma, «y», «para»), sin puntos suspensivos. Nunca añade palabras."""
    m = re.search(r"(\d+/\d{4})", str(numero or ""))
    pref = f"RDL {m.group(1)}" if m else str(numero or "RDL").strip()
    t = " ".join(str(titulo or "").split()).rstrip(".")
    t = _RE_RDL_PREFIJO_FECHA.sub("", t, count=1).strip()
    t = t[:_RE_RDL_SEGUNDO_ASUNTO.search(t).start()].strip() if _RE_RDL_SEGUNDO_ASUNTO.search(t) else t
    t = _RE_RDL_CONECTOR.sub("", t, count=1).strip()
    t = re.sub(r"\s+,", ",", t).strip(" ,;.")
    t = _RE_RDL_PREPOSICION_INICIAL.sub("", t, count=1).strip()
    if not t:
        return pref
    if len(t) > _LIMITE_PRIMERA_COMA:
        primero = _primer_tramo_completo(t)
        if primero:
            return f"{pref}: {primero}"
    if len(t) > max_len:
        cortes = [c for c in _limites_naturales(t) if c <= max_len]
        # No dejar la frase colgando en una conjunción o preposición.
        cortes = [c for c in cortes
                  if t[:c].rstrip(" ,;:").split()[-1].lower() not in _PREPOS_FINAL]
        if cortes:
            corte = cortes[-1]
            # Si el último tramo empieza por «y»/«e», es un complemento que
            # necesita lo que sigue: se corta antes de esa conjunción.
            previos = [c for c in _limites_naturales(t) if c < corte]
            inicio = (previos[-1] + 1) if previos else 0
            tramo = t[inicio:corte].lstrip(" ,;: ")
            if tramo.lower().startswith(("y ", "e ")):
                corte = previos[-1] if previos else corte
            t = t[:corte].rstrip(" ,;:")
    return f"{pref}: {t}"


def titulo_corto_rdl(numero: str, titulo: str, max_len: int = _LIMITE_TITULO_CORTO) -> str:
    """Título breve: se queda con el primer asunto y, si el título oficial dice
    «por el que se …», pone el verbo inicial en singular activo mediante una tabla cerrada."""
    corto = _titulo_corto_rdl_original(numero, titulo, max_len)
    oficial = _RE_RDL_PREFIJO_FECHA.sub("", " ".join(str(titulo or "").split()), count=1).strip()
    if ": " in corto and _RE_RDL_CONECTOR.match(oficial):
        pref, asunto = corto.split(": ", 1)
        return f"{pref}: {_verbo_activo_singular(asunto)}"
    return corto


def render_decretos_sd(datos: dict | None, votos: dict | None, votacion_url, norma_url, visibles_n: int = 3) -> str:
    """Bloque compacto de decretos-ley para la portada Sala y diario (3 visibles, títulos cortos deterministas)."""
    if not datos or not datos.get("decretos"):
        return ""
    import decretos_ley as dl

    por_num = {}
    for v in (votos or {}).get("votaciones") or []:
        m = dl.RE_NUM.match(v.get("texto") or "")
        if m:
            por_num[m.group(0)] = v

    ordenados = sorted(datos["decretos"], key=lambda r: dl.clave(r["numero"]), reverse=True)
    rango = rango_fechas_decretos(ordenados)
    organo = (
        "el Congreso (con las Cortes disueltas, su Diputación Permanente)"
        if legislatura.disuelta()
        else "el Pleno del Congreso"
    )
    nota_partes = [
        f"Qué ha pasado con cada decreto-ley: {organo} tiene que convalidarlo o derogarlo."
    ]
    if rango:
        nota_partes.append(rango)
    nota_txt = " ".join(nota_partes)

    def _fila_sd(r: dict) -> str:
        texto, fuente = dl.etiqueta(r)
        v = por_num.get(r["numero"])
        vot = votacion_url(v["json"]) if v else ""
        norma = norma_url(r.get("id_boe") or "")
        if vot:
            destino = vot
        elif fuente == "expediente":
            destino = dl.EXPTE_URL.format(expte=r["expediente"])
        elif fuente == "resolucion":
            destino = dl.BOE_URL.format(id=r["resolucion"]["id"])
        else:
            destino = ""
        estado = (
            f'<a class="dl-estado" href="{_attr(destino)}">{_esc(texto)}</a>'
            if destino
            else f'<span class="dl-estado dl-sin">{_esc(texto)}</span>'
        )
        corto = titulo_corto_rdl(r.get("numero") or "", r.get("titulo") or "")
        tit_html = f'<a class="sd-dl-a" href="{_attr(norma)}">{_esc(corto)}</a>' if norma else _esc(corto)
        boe_txt = f'<span class="dl-boe">{_esc(r["boe"])}</span>' if r.get("boe") else ""
        detalle_lit = dl._detalle(r, fuente)
        return (
            '<li class="dl-fila sd-dl-fila">'
            f'<p class="dl-tit sd-dl-tit">{tit_html}</p>'
            f'<p class="dl-est sd-dl-est">{estado}' + (f' {boe_txt}' if boe_txt else '') + '</p>'
            '<details class="sd-dl-det">'
            '<summary>Título oficial y fuente</summary>'
            f'<p class="sd-dl-oficial">{_esc(r.get("titulo") or "")}</p>'
            f'<p class="dl-lit">{detalle_lit}</p>'
            '</details>'
            '</li>'
        )

    filas = [_fila_sd(r) for r in ordenados]
    visibles, resto = filas[:visibles_n], filas[visibles_n:]
    return (
        '<div class="dl-panel sd-dl-panel" id="decretos-ley">'
        '<h3 class="sd-rail-h">Decretos-ley: qué ha pasado con cada uno</h3>'
        f'<p class="dl-nota">{_esc(nota_txt)} '
        f'<a class="sd-inline-a" href="/diputados/#circunscripciones">{_enlazar_flecha("¿Quién votó qué en tu provincia?")}</a></p>'
        f'<ul class="dl-lista">{"".join(visibles)}</ul>'
        + (
            f'<details class="dl-mas"><summary>Los {len(resto)} anteriores</summary>'
            f'<ul class="dl-lista">{"".join(resto)}</ul></details>'
            if resto
            else ""
        )
        + '</div>'
    )


def _clave_pieza(st: dict, idx: int) -> str:
    boe_id = str(st.get("boe_id") or st.get("boeId") or st.get("id") or "").strip()
    if boe_id.startswith("BOE-"):
        return boe_id
    hl = str(st.get("headline") or st.get("title") or "").strip().lower()
    return hl or f"idx-{idx}"


def _href_pieza(st: dict, idx: int, permalink: str, ancla_fn=None) -> str:
    boe_id = str(st.get("boe_id") or st.get("boeId") or "").strip()
    if not boe_id:
        for url in (st.get("sourceUrl") or "", st.get("url") or ""):
            m = re.search(r"BOE-A-d{4}-d+", str(url))
            if m:
                boe_id = m.group(0)
                break
    if boe_id.startswith("BOE-A-"):
        return f"/normas/{boe_id}.html"
    if ancla_fn:
        return f"{permalink}#{ancla_fn(st, idx)}"
    return f"{permalink}#pieza-{idx + 1}"


def _boe_id_de(st: dict) -> str:
    for campo in ("boe_id", "boeId", "id"):
        v = str(st.get(campo) or "").strip()
        if v.startswith("BOE-"):
            return v
    for url in (st.get("sourceUrl") or "", st.get("url") or ""):
        m = re.search(r"BOE-A-d{4}-d+", str(url))
        if m:
            return m.group(0)
    return ""


def _resumen_pieza(st: dict, una_linea_fn=None) -> str:
    if una_linea_fn:
        txt = una_linea_fn(st)
        if txt:
            return str(txt).strip()
    for campo in ("what", "summary", "resumen", "lead", "body"):
        v = str(st.get(campo) or "").strip()
        if v:
            return v.split("\n")[0][:200]
    return ""


_PALABRA = re.compile(r"[\w]+(?:-[\w]+)*", re.UNICODE)
_SIGLAS = {
    "BOE", "BOCG", "SEPE", "UE", "IVA", "IRPF", "PIB", "ONU", "OTAN",
    "CCAA", "ESO", "MIR", "ERT", "ERTE", "ERE", "DNI", "NIE", "TIC",
    "AEMET", "AESAN", "CNMC", "DGT", "SNS", "IMV", "SMI", "IPC",
    "PSOE", "PP", "PNV", "ERC", "EH", "ONG", "UCO", "UME", "CSIC",
    "MUFACE", "MUGEJU", "ISFAS", "INSS", "TGSS", "ICO", "IDF",
}
_PROPIOS = {
    "españa": "España", "europa": "Europa", "gobierno": "Gobierno",
    "congreso": "Congreso", "senado": "Senado", "cortes": "Cortes",
}
for _n in (
    "Andalucía", "Aragón", "Canarias", "Cantabria", "Castilla-La Mancha",
    "Cataluña", "Extremadura", "Galicia", "Murcia", "Rioja", "Balears",
    "País Vasco", "Madrid", "Navarra", "Ceuta", "Melilla",
):
    _PROPIOS[_n.lower()] = _n


def _titular_limpio(st: dict) -> str:
    """Titular en caja de oración para la portada. Solo cambia la presentación."""
    hl = str(st.get("headline") or st.get("title") or "").strip()
    if not hl:
        return "Disposición del BOE"
    original = str(st.get("headline_caja") or "").strip()
    if original and original.upper() == hl.upper():
        return original
    if not hl.isupper():
        return hl

    # Recuperar nombres propios y siglas de los textos de la misma pieza.
    formas: dict[str, str] = {}
    for campo in ("standfirst", "titulo_oficial"):
        fuente = str(st.get(campo) or "")
        if not fuente or fuente.isupper():
            continue
        for m in _PALABRA.finditer(fuente):
            w = m.group(0)
            anterior = fuente[:m.start()].rstrip()
            inicio = not anterior or anterior[-1] in ".!?:¿¡«“\"" 
            clave = w.lower()
            if w.islower():
                formas[clave] = w
            elif not inicio and clave not in formas:
                formas[clave] = w

    # Copiar la caja de tramos completos evita trasladar la de una palabra
    # suelta desde otro contexto («seguridad» / «Seguridad»).
    palabras = list(_PALABRA.finditer(hl))
    resultado = [m.group(0).lower() for m in palabras]
    for campo in ("standfirst", "titulo_oficial"):
        fuente = str(st.get(campo) or "")
        if not fuente or fuente.isupper():
            continue
        src = list(_PALABRA.finditer(fuente))
        bajos = [m.group(0).lower() for m in src]
        i = 0
        while i < len(palabras):
            mejor, pos = 0, -1
            for j, w in enumerate(bajos):
                if w != palabras[i].group(0).lower():
                    continue
                n = 0
                while (i + n < len(palabras) and j + n < len(src)
                       and palabras[i + n].group(0).lower() == bajos[j + n]):
                    n += 1
                if n > mejor:
                    mejor, pos = n, j
            if mejor >= 2:
                for n in range(mejor):
                    m = src[pos + n]
                    anterior = fuente[:m.start()].rstrip()
                    if not anterior or anterior[-1] in ".!?:¿¡":
                        if not m.group(0).isupper():
                            resultado[i + n] = m.group(0).lower()
                            continue
                    resultado[i + n] = m.group(0)
                i += mejor
            else:
                i += 1

    partes = []
    final = 0
    for m, valor in zip(palabras, resultado):
        w = m.group(0)
        clave = w.lower()
        if w in _SIGLAS or any(c.isdigit() for c in w):
            valor = w
        elif clave in _PROPIOS:
            valor = _PROPIOS[clave]
        elif valor == clave:
            forma = formas.get(clave, clave)
            # Una palabra aislada solo recupera la sigla; el resto depende del contexto.
            if forma.isupper():
                valor = forma
        partes.extend((hl[final:m.start()], valor))
        final = m.end()
    partes.append(hl[final:])
    texto = "".join(partes)
    texto = texto.replace("de la Rioja", "de La Rioja")
    for i, c in enumerate(texto):
        if c.isalpha():
            return texto[:i] + c.upper() + texto[i + 1:]
    return texto


def _etiqueta_cat(cat: str, cat_label: dict | None = None) -> str:
    c = str(cat or "otros").strip().lower()
    if cat_label and c in cat_label:
        return str(cat_label[c])
    nombres = {
        "laboral": "Empleo y laboral",
        "fiscal": "Fiscalidad",
        "mercantil": "Economía y empresa",
        "vivienda": "Vivienda",
        "sanidad": "Sanidad",
        "educacion": "Educación",
        "justicia": "Justicia",
        "transporte": "Transportes",
        "energia": "Energía",
        "otros": "General",
    }
    return nombres.get(c, c.capitalize())


def _piezas_unicas(stories: list[dict]) -> list[tuple[int, dict]]:
    """Dedup determinista manteniendo orden editorial (prioriza la segunda si es la principal)."""
    vistas: set[str] = set()
    salida: list[tuple[int, dict]] = []
    for i, st in enumerate(stories or []):
        if not isinstance(st, dict):
            continue
        k = _clave_pieza(st, i)
        if k in vistas:
            continue
        vistas.add(k)
        salida.append((i, st))
    return salida


def render_sala_sd(datos_dir: pathlib.Path, congreso_estado=None) -> str:
    """Panel izquierdo de la portada: El hemiciclo (SVG provisional en fase 3)."""
    try:
        datos = json.loads((datos_dir / "parlamento.json").read_text(encoding="utf-8"))
        hemi = (datos_dir / "hemiciclo.svg").read_text(encoding="utf-8")
    except Exception:                                         # noqa: BLE001
        return ""

    dip = datos.get("diputados") or []
    if not dip:
        return ""

    hemi = re.sub(r"<title>.*?</title>", "", hemi, flags=re.S)
    hemi = hemi.replace('class="hemiciclo"', 'class="hemiciclo sd-hemi-svg"', 1)

    # La leyenda y la barra salen de los mismos escaños que dibuja el SVG.
    # El color se toma del propio escaño para que no puedan diferir.
    class _Escanos(HTMLParser):
        def __init__(self):
            super().__init__()
            self.escanos = []

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "circle" and "escano" in (a.get("class") or "").split():
                self.escanos.append(a)

    lector = _Escanos()
    lector.feed(hemi)

    grupo_por_slug = {slug: largo for largo, _c, slug, _col in cd.GRUPOS}
    grupo_por_corto = {corto: largo for largo, corto, _s, _col in cd.GRUPOS}
    por_diputado = {d.get("s"): d for d in dip}
    grupos: dict[str, dict] = {}
    fichas = []
    for escano in lector.escanos:
        d = por_diputado.get(escano.get("data-d"))
        if d is None:
            raise ValueError(f"Escaño sin diputado correspondiente: {escano.get('data-d')!r}")
        corto = str(d.get("g") or "").strip()
        largo = grupo_por_slug.get(d.get("gs")) or grupo_por_corto.get(corto)
        if not largo:
            if not corto:
                raise ValueError(f"Escaño sin grupo parlamentario: {escano.get('data-d')!r}")
            largo = corto
        color = str(escano.get("fill") or "")
        if not color:
            raise ValueError(f"Escaño sin color: {escano.get('data-d')!r}")
        if largo not in grupos:
            grupos[largo] = {"nombre": corto or largo, "n": 0, "color": color}
            fichas.append({"grupo": largo, "natural": ""})
        elif grupos[largo]["color"].lower() != color.lower():
            raise ValueError(f"El grupo {corto or largo} tiene escaños de colores distintos")
        grupos[largo]["n"] += 1

    orden = [f["grupo"] for f in cd.orden_hemiciclo(fichas)]
    total = sum(grupos[g]["n"] for g in orden)
    if total != len(lector.escanos):
        raise ValueError("La leyenda no suma los escaños dibujados")

    barra = "".join(
        f'<span class="sd-g-seg" style="flex:{grupos[g]["n"]};background:{_attr(grupos[g]["color"])}" '
        f'title="{_attr(grupos[g]["nombre"])}: {grupos[g]["n"]} escaños"></span>'
        for g in orden
    )
    leyenda = "".join(
        f'<li><span class="sd-g-dot" style="background:{_attr(grupos[g]["color"])}" aria-hidden="true"></span>'
        f'<span class="sd-g-nom">{_esc(grupos[g]["nombre"])}</span>'
        f'<span class="sd-g-num">{grupos[g]["n"]}</span></li>'
        for g in orden
    )

    try:
        dp = cd.diputacion_permanente(congreso_estado) if congreso_estado else None
        pie_leg = legislatura.pie_hemiciclo_portada(bool(dp))
    except Exception:                                         # noqa: BLE001
        pie_leg = None

    nota_ilustrativa = (
        pie_leg
        or f"XV legislatura · Colocación ilustrativa por grupo parlamentario ({total} escaños según composición oficial)."
    )

    return (
        '<section class="sd-sala-panel" aria-labelledby="h-sala">'
        '<div class="sd-sala-top">'
        '<div class="sd-sala-cab-lin">'
        '<p class="sd-eyebrow sd-eyebrow-marca"><span class="sd-punto" aria-hidden="true"></span>Archivo / XV<span class="sd-sala-leg-larga"> legislatura</span></p>'
        '<h1 id="h-sala" class="sd-sala-h">El hemiciclo</h1>'
        '</div>'
        f'<a class="sd-btn sd-sala-btn" href="/diputados/">{_enlazar_flecha("Explorar grupos", "›")}</a>'
        '</div>'
        '<div class="sd-sala-escena">'
        f'<div class="sd-hemi-marco">{hemi}'
        '<div id="hemiciclo-app" data-src="datos/parlamento.json" data-base="diputados/" data-compacto></div>'
        '</div>'
        '</div>'
        '<div class="sd-sala-barra-wrap">'
        f'<div class="sd-g-barra" role="img" aria-label="Reparto de los {total} escaños por grupo parlamentario">{barra}</div>'
        '</div>'
        '</section>'
        '<div class="sd-sala-leyenda-bloque" aria-label="Leyenda del hemiciclo">'
        f'<ul class="sd-g-leyenda" aria-label="Todos los grupos parlamentarios">{leyenda}</ul>'
        '<div class="sd-sala-acciones">'
        f'<p class="sd-sala-nota">{_esc(nota_ilustrativa)}</p>'
        f'<a class="sd-enlace-dir" href="/diputados/">{_enlazar_flecha("Los 350 diputados, uno a uno")}</a>'
        '</div>'
        '<script src="assets/parlamento.js" defer></script>'
        '</div>'
    )


def render_lector_sd(
    day0: dict,
    permalink: str,
    fecha_larga: str,
    *,
    cat_label: dict | None = None,
    una_linea_fn=None,
    ancla_fn=None,
) -> tuple[str, set[str]]:
    """Panel derecho de la primera pantalla: El Lector (lead + 2 secundarias)."""
    boe = day0.get("boe") or {}
    unicas = _piezas_unicas(boe.get("stories") or [])
    mostradas: set[str] = set()

    if not unicas:
        vacio = (
            '<section class="sd-lector-panel" aria-labelledby="h-lector">'
            '<div class="sd-lector-top">'
            f'<span class="sd-eyebrow">{_esc(fecha_larga)}</span>'
            f'<a class="sd-lector-ed" href="{_attr(permalink)}">{_enlazar_flecha("Edición", "↗")}</a>'
            '</div>'
            '<hr class="sd-lector-regla">'
            '<h2 id="h-lector" class="sd-lead-h">Sin disposiciones destacadas hoy</h2>'
            '<p class="sd-prosa">Puedes consultar el <a href="/ediciones/">archivo de ediciones</a> o el <a href="/empleo/">empleo público</a>.</p>'
            '</section>'
        )
        return vacio, mostradas

    lead_idx, lead = unicas[0]
    mostradas.add(_clave_pieza(lead, lead_idx))
    lead_href = _href_pieza(lead, lead_idx, permalink, ancla_fn)
    lead_cat = _etiqueta_cat(lead.get("cat") or "otros", cat_label)
    lead_scope = str(lead.get("scope") or "").strip()
    lead_kicker = f"{lead_cat} / {lead_scope}" if lead_scope else lead_cat
    lead_res = _resumen_pieza(lead, una_linea_fn)

    secundarias_html = []
    for idx, st in unicas[1:3]:
        mostradas.add(_clave_pieza(st, idx))
        href = _href_pieza(st, idx, permalink, ancla_fn)
        cat = _etiqueta_cat(st.get("cat") or "otros", cat_label)
        scope = str(st.get("scope") or "").strip()
        kicker = f"{cat} / {scope}" if scope else cat
        secundarias_html.append(
            '<article class="sd-sec-pieza">'
            f'<a class="sd-sec-enlace" href="{_attr(href)}">'
            f'<span class="sd-kicker">{_esc(kicker)}</span>'
            f'<span class="sd-sec-fila"><span class="sd-sec-t">{_esc(_titular_limpio(st))}</span>'
            '<span class="sd-sec-flecha" aria-hidden="true">›</span></span>'
            '</a>'
            '</article>'
        )

    html = (
        '<section class="sd-lector-panel" aria-labelledby="h-lector">'
        '<div class="sd-lector-top">'
        f'<span class="sd-eyebrow">{_esc(fecha_larga)}</span>'
        f'<a class="sd-lector-ed" href="{_attr(permalink)}">{_enlazar_flecha("Edición", "↗")}</a>'
        '</div>'
        '<hr class="sd-lector-regla">'
        '<article class="sd-lead">'
        f'<p class="sd-kicker">{_esc(lead_kicker)}</p>'
        f'<h2 id="h-lector" class="sd-lead-h"><a href="{_attr(lead_href)}">{_esc(_titular_limpio(lead))}</a></h2>'
        + (f'<p class="sd-lead-res">{_esc(lead_res)}</p>' if lead_res else "")
        + f'<a class="sd-lead-mas" href="{_attr(lead_href)}">{_enlazar_flecha("Leer noticia")}</a>'
        '</article>'
        + "".join(secundarias_html)
        + '<div class="sd-lector-pie">'
        '<a class="sd-lector-todas" href="#h-boe"><span>Todas las disposiciones del BOE</span><span aria-hidden="true">↓</span></a>'
        '</div>'
        '</section>'
    )
    return html, mostradas


def render_franja_edicion_sd(
    day0: dict,
    dias: list[dict],
    permalink: str,
    *,
    emp_hoy: int = 0,
    nombramientos_hoy: int = 0,
    temas: list[dict] | None = None,
) -> str:
    """Franja horizontal bajo la primera pantalla: La edición + cifras clave + Pensiones 2027 + archivo."""
    boe = day0.get("boe") or {}
    n_boe = len(_piezas_unicas(boe.get("stories") or []))
    n_empleo = emp_hoy if emp_hoy > 0 else None

    items = [
        '<span class="sd-franja-tit">'
        '<svg class="sd-ico" width="17" height="17" aria-hidden="true"><use href="#sd-libro"/></svg>'
        '<span>La edición</span></span>',
        f'<a class="sd-franja-item" href="#h-boe"><span>BOE</span><b class="sd-franja-num">{n_boe}</b></a>',
        '<a class="sd-franja-item" href="#h-cortes"><span>Las Cortes</span></a>',
        (
            f'<a class="sd-franja-item" href="/empleo/"><span>Empleo</span><b class="sd-franja-num">{n_empleo}</b></a>'
            if n_empleo is not None
            else '<a class="sd-franja-item" href="/empleo/"><span>Empleo público</span></a>'
        ),
    ]
    if nombramientos_hoy > 0:
        items.append(
            f'<a class="sd-franja-item" href="#nombramientos"><span>Nombramientos y ceses</span>'
            f'<b class="sd-franja-num">{nombramientos_hoy}</b></a>'
        )
    else:
        items.append('<a class="sd-franja-item" href="/diputados/"><span>Escaños</span><b class="sd-franja-num">350</b></a>')

    # Acceso directo integrado a Pensiones 2027 si existe en temas
    for t in (temas or []):
        if "pensiones" in str(t.get("href") or ""):
            items.append(
                f'<a class="sd-franja-item sd-franja-guia" href="{_attr(t["href"])}">'
                f'<span>{_esc(t.get("etiqueta") or "Pensiones 2027")}</span></a>'
            )
            break

    ayer = ""
    if len(dias) > 1:
        ayer_id = dias[1].get("id") or ""
        if ayer_id:
            ayer = f'<a class="sd-franja-item" href="ediciones/{_attr(ayer_id)}.html"><span>Ayer</span></a>'

    items.append(
        '<span class="sd-franja-fin">'
        + ayer
        + f'<a class="sd-franja-item sd-franja-arch" href="/ediciones/">{_enlazar_flecha("Archivo", "↗")}</a>'
        + '</span>'
    )
    return (
        '<nav class="sd-franja-edicion" aria-label="Resumen de la edición y cifras del día">'
        '<div class="sd-franja-in">'
        + "".join(items)
        + '</div></nav>'
    )


def render_boe_detalle_sd(
    day0: dict,
    permalink: str,
    fecha_larga: str,
    mostradas: set[str],
    *,
    cat_label: dict | None = None,
    una_linea_fn=None,
    ancla_fn=None,
    nomb_html: str = "",
    temas: list[dict] | None = None,
    decretos_html: str = "",
    destacados: list[dict] | None = None,
) -> str:
    """Columna izquierda (escritorio) y bloques intercalados (móvil): BOE, dossier, decretos-ley y Lo más consultado."""
    boe = day0.get("boe") or {}
    numero = str(boe.get("numero") or "").strip()
    num_txt = f"N.º {numero}" if numero else "Edición completa"

    unicas = _piezas_unicas(boe.get("stories") or [])
    restantes = [(i, st) for i, st in unicas if _clave_pieza(st, i) not in mostradas]

    conteo_cat: dict[str, int] = {}
    for _, st in unicas:
        c = str(st.get("cat") or "otros").strip().lower()
        conteo_cat[c] = conteo_cat.get(c, 0) + 1

    filtros = [
        f'<a class="sd-cat-pill" href="#h-boe" aria-current="true">Todas <span class="sd-cat-n">{len(unicas)}</span></a>'
    ]
    for c, n in sorted(conteo_cat.items(), key=lambda kv: (-kv[1], kv[0])):
        et = _etiqueta_cat(c, cat_label)
        filtros.append(
            f'<a class="sd-cat-pill" href="{_attr(permalink)}#cat-{_attr(c)}">'
            f'{_esc(et)} <span class="sd-cat-n">{n}</span></a>'
        )

    def _articulo(idx: int, st: dict) -> str:
        href = _href_pieza(st, idx, permalink, ancla_fn)
        cat = _etiqueta_cat(st.get("cat") or "otros", cat_label)
        scope = str(st.get("scope") or "").strip()
        kicker = f"{cat} / {scope}" if scope else cat
        boe_id = _boe_id_de(st)
        res = _resumen_pieza(st, una_linea_fn)
        return (
            f'<article class="sd-boe-pieza" data-cat="{_attr(st.get("cat") or "otros")}">'
            '<div class="sd-boe-meta">'
            f'<span class="sd-kicker">{_esc(kicker)}</span>'
            + (f'<span class="sd-boe-id">{_esc(boe_id)}</span>' if boe_id else "")
            + '</div>'
            f'<h3 class="sd-boe-h"><a href="{_attr(href)}">{_esc(_titular_limpio(st))}</a></h3>'
            + (f'<p class="sd-boe-res">{_esc(res)}</p>' if res else "")
            + f'<a class="sd-boe-mas" href="{_attr(href)}">{_enlazar_flecha("Leer más")}</a>'
            '</article>'
        )

    bloque_1 = "".join(_articulo(i, st) for i, st in restantes[:4])
    bloque_2 = "".join(_articulo(i, st) for i, st in restantes[4:6])

    enlaces_guia = []
    for t in (temas or []):
        enlaces_guia.append(
            f'<li><a class="sd-dossier-a" href="{_attr(t["href"])}">'
            f'<span class="sd-dossier-t">{_esc(t.get("etiqueta") or t.get("titular") or "Guía")}</span>'
            f'<span class="sd-dossier-d">{_esc(t.get("descripcion") or t.get("titular") or "")}</span>'
            '<span class="sd-dossier-f" aria-hidden="true">→</span></a></li>'
        )
    enlaces_guia.extend([
        '<li><a class="sd-dossier-a" href="/empleo/sueldos-funcionarios.html">'
        '<span class="sd-dossier-t">Sueldos de funcionarios</span>'
        '<span class="sd-dossier-d">Retribuciones oficiales por grupo y complemento según el BOE.</span>'
        '<span class="sd-dossier-f" aria-hidden="true">→</span></a></li>',
        '<li><a class="sd-dossier-a" href="/plazos/">'
        '<span class="sd-dossier-t">Plazos abiertos</span>'
        '<span class="sd-dossier-d">Fechas límite vigentes de ayudas, becas y convocatorias.</span>'
        '<span class="sd-dossier-f" aria-hidden="true">→</span></a></li>',
    ])
    dossier = (
        '<aside class="sd-bloque sd-b-dossier sd-dossier" aria-labelledby="h-dossier">'
        '<p class="sd-eyebrow sd-eyebrow-marca">Lo que te cambia</p>'
        '<h3 id="h-dossier" class="sd-titular-bloque">Guías prácticas con la norma oficial</h3>'
        f'<ul class="sd-dossier-lista">{"".join(enlaces_guia)}</ul>'
        '</aside>'
    )

    nomb_bloque = (
        f'<div id="nombramientos" class="sd-nomb-bloque">{nomb_html}</div>'
        if nomb_html
        else ""
    )

    sec_boe1 = (
        '<section class="sd-bloque sd-b-boe1 sd-boe-col" aria-labelledby="h-boe">'
        '<div class="sd-col-top">'
        '<h2 id="h-boe" class="sd-titular-bloque">El BOE en detalle</h2>'
        f'<a class="sd-col-ed" href="{_attr(permalink)}">{_enlazar_flecha(num_txt, "↗")}</a>'
        '</div>'
        '<hr class="sd-regla-fuerte">'
        f'<nav class="sd-filtros-cat" aria-label="Categorías del día">{"".join(filtros)}</nav>'
        f'<div class="sd-boe-lista">{bloque_1}</div>'
        '</section>'
    )

    sec_boe2 = (
        '<section class="sd-bloque sd-b-boe2 sd-boe-col" aria-label="Más disposiciones del BOE">'
        + (f'<div class="sd-boe-lista">{bloque_2}</div>' if bloque_2 else "")
        + '<div class="sd-boe-pie">'
        f'<a class="sd-btn" href="{_attr(permalink)}">{_enlazar_flecha(f"Ver las {len(unicas)} disposiciones del {fecha_larga}")}</a>'
        '</div>'
        f'{nomb_bloque}'
        '</section>'
    )

    sec_decretos = (
        f'<section class="sd-bloque sd-b-decretos sd-dec-bloque">{decretos_html}</section>'
        if decretos_html
        else ""
    )

    sec_consultado = ""
    if destacados:
        filas_c = "".join(
            f'<li><a class="sd-cons-a" href="{_attr(e["href"])}">'
            f'<span class="sd-cons-t">{_esc(e["titulo"])}</span>'
            + (f'<span class="sd-cons-d">{_esc(e["descripcion"])}</span>' if e.get("descripcion") else "")
            + '</a></li>'
            for e in destacados[:4]
        )
        sec_consultado = (
            '<section class="sd-bloque sd-b-consultado" id="destacados" aria-labelledby="h-destacados">'
            '<h3 id="h-destacados" class="sd-rail-h">Lo más consultado</h3>'
            f'<ul class="sd-cons-lista">{filas_c}</ul>'
            '</section>'
        )

    return (
        '<div class="sd-col-izq">'
        f'{sec_boe1}'
        f'{sec_boe2}'
        f'{dossier}'
        f'{sec_decretos}'
        f'{sec_consultado}'
        '</div>'
    )


def _limpiar_ultimas_votaciones(html_raw: str) -> str:
    """Quita el punto suelto entre enlaces en .vt-pie y blinda las flechas."""
    h = re.sub(r"</a>\s*·\s*<a", "</a> <a", html_raw)
    h = re.sub(
        r"([^\s<>]+)(?:&nbsp;|\u00a0|\s+)→</a>",
        r'<span class="sd-no-partir">\1&nbsp;<span aria-hidden="true">→</span></span></a>',
        h,
    )
    # El enlace es flex: un texto suelto junto a un <span> pierde el espacio que
    # los separa. Se envuelve todo el contenido en un único <span>.
    def _envolver(m):
        if 'class="sd-enlace-txt"' in m.group(2):
            return m.group(0)
        return m.group(1) + '<span class="sd-enlace-txt">' + m.group(2) + "</span>" + m.group(3)
    def _pie(m):
        interior = re.sub(r"(<a\b[^>]*>)((?:(?!</a>).)*?)(</a>)", _envolver, m.group(2), flags=re.S)
        return m.group(1) + interior + m.group(3)
    h = re.sub(r'(<p class="vt-pie">)(.*?)(</p>)', _pie, h, flags=re.S)
    return h


def render_cortes_rail_sd(
    day0: dict,
    permalink: str,
    fecha_corta: str,
    *,
    datos_dir: pathlib.Path,
    decretos_html: str = "",
    destacados: list[dict] | None = None,
    banda_leg_html: str = "",
    campana_html: str = "",
    nombre_circ_fn=None,
) -> str:
    """Columna derecha (escritorio) y bloques intercalados (móvil): Las Cortes, votaciones, 3 diputados y buscador."""
    try:
        ultimas_html = _limpiar_ultimas_votaciones(
            (datos_dir / "ultimas-votaciones.html").read_text(encoding="utf-8")
        )
    except Exception:                                         # noqa: BLE001
        ultimas_html = ""

    dip_html = ""
    try:
        parl = json.loads((datos_dir / "parlamento.json").read_text(encoding="utf-8"))
        dips = sorted(parl.get("diputados") or [], key=lambda d: -(d.get("iv") or 0))[:3]
        if dips:
            filas = []
            for d in dips:
                circ = nombre_circ_fn(d.get("c", "")) if nombre_circ_fn else d.get("c", "")
                filas.append(
                    f'<li><a class="sd-dip-a" href="diputados/{_attr(d["s"])}.html">'
                    f'<span class="sd-dip-nom">{_esc(d["n"])}</span>'
                    f'<span class="sd-dip-meta">{_esc(d.get("g", ""))} · {_esc(circ)}</span>'
                    f'<span class="sd-dip-num">{int(d.get("iv") or 0)} intervenciones</span>'
                    '</a></li>'
                )
            dip_html = (
                '<section class="sd-bloque sd-b-diputados sd-rail-bloque">'
                '<div class="sd-rail-sub">'
                '<h3 class="sd-rail-h">Diputados destacados</h3>'
                f'<a class="sd-rail-ver" href="/diputados/">{_enlazar_flecha("Los 350")}</a>'
                '</div>'
                f'<ul class="sd-dip-lista">{"".join(filas)}</ul>'
                '</section>'
            )
    except Exception:                                         # noqa: BLE001
        dip_html = ""

    buscador_html = (
        '<section class="sd-bloque sd-b-buscar sd-rail-bloque sd-buscar-bloque">'
        '<h3 class="sd-rail-h">Buscar en el archivo</h3>'
        '<form class="sd-buscar-form" action="/buscar/" method="get" role="search">'
        '<label class="sd-sr" for="q-portada">Buscar normas, oposiciones o diputados</label>'
        '<input id="q-portada" class="sd-campo" type="search" name="q" placeholder="Pensiones, Policía Nacional, BOE-A…">'
        '<button class="sd-btn sd-btn-primario" type="submit">Buscar</button>'
        '</form>'
        '<p class="sd-buscar-atajos">'
        '<a href="/empleo/">Empleo público</a>'
        '<a href="/normas/">Normas</a>'
        '<a href="/investidura/">Investidura</a>'
        '<a href="/elecciones/2026/">Elecciones 29-N</a>'
        '<a href="/tramitacion/">Tramitación</a>'
        '<a href="/preguntas/">Preguntas</a>'
        '<a href="/sesiones/">Sesiones</a>'
        '<a href="/seguimiento/">Seguimiento</a>'
        '<a href="/semana/">Resumen semanal</a>'
        '</p>'
        '<div class="sd-rail-pie">'
        f'<a class="sd-enlace-dir" href="{_attr(permalink)}#cortes-1">{_enlazar_flecha("Auditoría completa de la edición")}</a>'
        '</div>'
        '</section>'
    )

    banda_limpia = re.sub(
        r"([^\s<>]+)(?:&nbsp;|\u00a0|\s+)→</a>",
        r'<span class="sd-no-partir">\1&nbsp;<span aria-hidden="true">→</span></span></a>',
        banda_leg_html or "",
    )
    banda = f'<div class="sd-leg-banda">{banda_limpia}</div>' if banda_limpia else ""
    campana = f'<div class="sd-campana">{campana_html}</div>' if campana_html else ""
    vot_bloque = (
        '<div class="sd-rail-bloque sd-vot-bloque">'
        '<div class="sd-rail-sub">'
        '<h3 class="sd-rail-h">Últimas votaciones</h3>'
        f'<a class="sd-rail-ver" href="/votaciones/">{_enlazar_flecha("Ver todas")}</a>'
        '</div>'
        f'{ultimas_html}'
        '</div>'
        if ultimas_html
        else ""
    )

    sec_cortes = (
        '<section class="sd-bloque sd-b-cortes">'
        '<div class="sd-col-top">'
        '<h2 id="h-cortes" class="sd-titular-bloque">Las Cortes</h2>'
        f'<span class="sd-eyebrow">{_esc(fecha_corta)}</span>'
        '</div>'
        '<hr class="sd-regla-fuerte">'
        f'{banda}'
        f'{campana}'
        f'{vot_bloque}'
        '</section>'
    )

    return (
        '<aside class="sd-col-der sd-cortes-rail" aria-labelledby="h-cortes">'
        f'{sec_cortes}'
        f'{dip_html}'
        f'{buscador_html}'
        '</aside>'
    )
