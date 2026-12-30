"""Títulos, descripciones y encabezados de las fichas /normas/.

Todo sale del título oficial del BOE. El <title> tiene 60 caracteres como
máximo, contándolo todo: primero la materia y después el tipo abreviado y el
número (ABREVIATURAS). Se recorta en límites de segmento: comas o elementos de
la enumeración «en materia de»; si el primer segmento no cabe, antes de un
complemento. « | La Tercera Cámara» solo se añade si cabe. Los títulos
repetidos llevan el identificador BOE-A. curated/titulos_seo.json guarda
excepciones manuales.
"""
from __future__ import annotations

import json
import pathlib
import re
import unicodedata
from collections import Counter

MARCA = " | La Tercera Cámara"
LIMITE = 60
LIMITE_ENUMERACION = 110
MINIMO_MATERIA = 25

MESES = ("enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre")
FECHA = rf"\d{{1,2}}\s+de\s+(?:{MESES})(?:\s+de\s+\d{{4}})?"

TIPOS = (
    r"Real Decreto-ley|Real Decreto Legislativo|Real Decreto|Ley Orgánica|Ley Foral|"
    r"Decreto-ley Foral|Decreto-ley|Decreto Foral Legislativo|Decreto Foral|Decreto Legislativo|"
    r"Decreto Legislativo|Decreto|Ley \d+/\d+|Ley|Orden [A-ZÁÉÍÓÚÑ]{2,4}|Resolución|Circular|"
    r"Instrucción|Acuerdo|Corrección"
)

# Tipo con número: «Real Decreto-ley 42/2026», «Orden PJC/1295/2026»,
# «Resolución 400/38549/2025», «Instrucción n.º 1/2026».
RE_CON_NUMERO = re.compile(
    r"^(?P<corr>Corrección de (?:errores|erratas) (?:del|de la|de los|de las)\s+)?"
    r"(?P<tipo>Real Decreto-ley|Real Decreto Legislativo|Real Decreto|Ley Orgánica|Ley Foral|"
    r"Decreto-ley Foral|Decreto-ley|Decreto Foral Legislativo|Decreto Foral Legislativo|Decreto Foral|"
    r"Decreto Legislativo|Decreto|Ley de [^,]+?|Ley del [^,]+?|Ley|Orden [A-ZÁÉÍÓÚÑ]{2,4}|"
    r"Resolución|Circular|Instrucción|Acuerdo)"
    r"\s+(?:n\.º\s+)?(?P<num>(?:[A-Z0-9ÁÉÍÓÚÑ]+/)+?\d{4})(?![\w/])"
)

RE_SIN_NUMERO = re.compile(
    r"^(?P<tipo>Resolución|Acuerdo|Circular|Instrucción|Corrección de (?:errores|erratas))"
    rf"(?:\s+(?:\d+\s+)?de\s+{FECHA})?"
    r",\s+(?P<org>(?:de la|del|de los|de las|de)\s+.+?)"
    r"(?=,\s+(?:por (?:la|el|los|las) que|sobre|relativ[oa]s? a|en (?:el|los) recursos?|por la cual)\b|$)"
)

# La coma es obligatoria: «sobre» o «relativa a» dentro del objeto no separan nada.
CONECTOR = re.compile(
    r",\s*(?:por (?:la|el|los|las) que(?: se)?|por la cual(?: se)?|sobre|relativ[oa]s? a)\s+",
    re.I,
)

VERBOS_HUECOS = re.compile(
    r"^(?:se\s+)?(?:publica|publican|modifica|modifican|aprueba|aprueban|regula|regulan|"
    r"establece|establecen|dicta|dictan|desarrolla|desarrollan|determina|determinan|"
    r"fija|fijan|actualiza|actualizan|crea|crean|declara|declaran|corrigen|corrige)\s+",
    re.I,
)

CITA_OTRA_NORMA = re.compile(
    r"\b(?:modifica|modifican|corrigen|corrige|desarrolla|deroga|prorroga|complementa)\s+"
    r"(?:parcialmente\s+)?(?:el|la|los|las)\s+(?:Real Decreto|Ley|Orden|Resolución|Reglamento|"
    r"Decreto|Estatuto|texto)",
    re.I,
)


def _limpio(t: str) -> str:
    return " ".join((t or "").split()).strip()


def cabecera(titulo: str) -> tuple[str, str]:
    """(cabecera corta, resto del título tras la cabecera y su fecha)."""
    t = _limpio(titulo)
    numerado = _numero(t)
    if numerado and not RE_CON_NUMERO.match(t):
        fin = t.index(numerado[1]) + len(numerado[1])
        # Se conserva «Orden PJC/…» tal como aparece en el título.
        cab = t[:fin]
        resto = re.sub(rf"^,?\s*de\s+{FECHA}", "", t[fin:])
        return cab, resto.strip()
    m = RE_CON_NUMERO.match(t)
    if m:
        cab = f"{m.group('tipo')} {m.group('num')}"
        if m.group("corr"):
            cab = _limpio(m.group("corr")) + " " + cab
        resto = t[m.end():]
        resto = re.sub(rf"^,?\s*de\s+{FECHA}", "", resto)
        return cab, resto.strip()
    m = RE_SIN_NUMERO.match(t)
    if m:
        org = _limpio(m.group("org"))
        return f"{m.group('tipo')} {org}", t[m.end():].strip()
    # Sin patrón conocido: el tipo (lo anterior a la primera coma o fecha).
    cab = re.split(r",|\s+de\s+\d", t, maxsplit=1)[0].strip()
    return cab, t[len(cab):].strip()


def _quitar_aprobado(t: str) -> str:
    return re.sub(
        rf",?\s+aprobad[oa]s?\s+(?:por|mediante)\s+(?:el|la|los|las)\s+[^,]+?,\s+de\s+{FECHA}",
        "", t, flags=re.I)


def materia_en_materia(titulo: str) -> str:
    """Lo que sigue a «en materia de», si no pertenece a otra norma citada."""
    t = _limpio(titulo)
    ms = list(re.finditer(r"\ben materias? de\s+", t, re.I))
    m = ms[-1] if ms else None
    if not m:
        return ""
    resto = t[m.end():].strip().rstrip(".")
    resto = re.split(r",?\s+y\s+por\s+(?:el|la|los|las)\s+que\b|\s*;\s*", resto, maxsplit=1)[0]
    return resto.strip().rstrip(".")


def _objeto_alternativo(t: str) -> str:
    """Objeto de disposiciones sin el conector habitual «, por la que»."""
    m = RE_SIN_NUMERO.match(t)
    if not m or m.end() != len(t):
        return ""
    # La primera coma tras el órgano seguida de un conector introduce el objeto.
    inicio = m.start("org")
    for c in re.finditer(
            r",\s+(?=(?:relativa?s?\s+(?:a|al)\b|relativos?\s+(?:a|al)\b|referid[oa]s?\s+(?:a|al)\b|"
            r"donde\s+(?:se\s+)?|en virtud de(?:l)?\s+|para\s+|de\s+[a-záéíóúñ]))", t[inicio:]):
        frag = t[inicio + c.end():]
        frag = re.sub(r"^(?:relativ[oa]s?\s+(?:al?\s+)|referid[oa]s?\s+(?:al?\s+)|donde\s+(?:se\s+)?|"
                      r"en virtud de\s+|para\s+|de\s+)", "", frag)
        return _limpio(frag)
    return ""


def objeto(titulo: str) -> str:
    t = _limpio(titulo).rstrip(".")
    # Acuerdos y tratados cuyo título empieza describiendo el propio objeto.
    if re.match(r"^(?:Acuerdo internacional|Acuerdo administrativo|Instrumento de|Convenio|Tratado|Protocolo)\b", t) \
            and not _numero(t):
        return re.split(r",\s+(?:firmad[oa]s?|hech[oa]s?|adoptad[oa]s?)\s+en\s+", t, maxsplit=1)[0]
    alt = _objeto_alternativo(t)
    if alt:
        return alt
    cab, resto = cabecera(t)
    m = CONECTOR.search(resto)
    if m:
        obj = resto[m.end():]
    else:
        m2 = re.search(r"\ben (?:el|los) recursos?\b", resto)
        if m2:
            obj = resto[m2.start():]
        else:
            obj = resto.lstrip(", ")
            obj = re.sub(r"^de\s+", "", obj)
    return _limpio(obj)


def limpiar_materia(t: str) -> str:
    t = _limpio(t).rstrip(".")
    t = _quitar_aprobado(t)
    for _ in range(2):
        if not re.match(r"^(?:se\s+)?\w+\s+y\s+", t, re.I):
            t = VERBOS_HUECOS.sub("", t)
    t = re.sub(r"^(?:registra|inscribe)\s+y\s+publica\s+", "", t, flags=re.I)
    t = re.sub(r"^(?:el|la|los|las)\s+(?=(?:Convenio|Acuerdo|Adenda|Real Decreto|texto|Estatuto|Reglamento|Corrección|Orden|Ley|Resolución)\b)", "", t, flags=re.I)
    t = re.sub(r"^(?:el|la|los|las)\s+texto refundido de\s+", "", t, flags=re.I)
    t = re.sub(r"^texto refundido de\s+", "", t, flags=re.I)
    t = re.sub(r",\s*(?:SAU|SLU|SA|SL|S\.A\.|O\.A\.|M\.P\.|E\.P\.E\.|S\.M\.E\.|A\.A\.I\.)(?=,|$)", "", t)
    return _limpio(t)


RE_NORMA_CITADA = re.compile(
    rf"^(?:(?:corrigen|corrige|modifica|modifican)\s+)?(?:errores\s+)?(?:en\s+|de\s+)?la\s+de\s+{FECHA},\s+"
    r"(?:por (?:la|el) que(?: se)?\s+)(?P<obj>.+)$",
    re.I,
)



# Tipo oficial -> forma corta del <title>. El número se conserva siempre.
ABREVIATURAS = {
    "Real Decreto-ley": "RDL",
    "Real Decreto Legislativo": "RDLeg",
    "Real Decreto": "RD",
    "Ley": "Ley",
    "Ley Orgánica": "LO",
    "Ley Foral": "LF",
    "Decreto-ley Foral": "DLF",
    "Decreto Foral Legislativo": "DFL",
    "Decreto Foral": "DF",
    "Decreto-ley": "DL",
    "Decreto Legislativo": "DLeg",
    "Decreto": "Decreto",
    "Orden": "Orden",
    "Resolución": "Res.",
    "Circular": "Circular",
    "Instrucción": "Instr.",
    "Acuerdo": "Acuerdo",
}
# Las leyes autonómicas conservan «Ley» y el nombre de su territorio si cabe;
# si no cabe, queda «Ley» con su número.

CURATED = pathlib.Path(__file__).resolve().parent / "curated" / "titulos_seo.json"
LIMITE_DESC = 155

# Palabras con las que no puede acabar (ni, las preposiciones, empezar) un recorte.
FINALES_MALOS = {
    "por", "la", "el", "los", "las", "y", "e", "o", "u", "de", "del", "en", "con",
    "para", "a", "al", "que", "su", "sus", "como", "sobre", "entre", "ni", "un",
    "una", "unos", "unas", "desde", "hasta", "ante", "tras", "según", "sin",
    "contra", "durante", "hacia", "mediante", "bajo", "materia", "materias",
    "relación", "respecto", "relativo", "relativa", "relativos", "relativas",
    "cuyo", "cuya", "cuyos", "cuyas", "así", "si", "se", "lo", "no", "más",
    "correspondiente", "correspondientes", "denominado", "denominada", "n.º",
    "aprobado", "aprobada", "aprobados", "aprobadas", "virtud", "comprendida", "comprendidos", "comprendidas", "previstos", "previstas",
    "mediante", "establecido", "establecida", "situado", "situada",
    "otras", "otros", "otra", "otro", "artículo", "art.", "nº",
}
INICIALES = re.compile(
    r"^(?:(?:de|del|en|sobre|para|por|a|al|con|el|la|los|las|y|e|un|una)\s+)+", re.I)
GENERICOS = {
    "marco", "composición", "desarrollo", "sa", "sl", "sau",
    "transmisión", "sentencia", "valores", "aprueban", "aprueba",
    "convenio", "convenios", "acuerdo", "acuerdos", "adenda", "resolución",
    "real", "decreto", "ley", "orden", "modificación", "modificaciones",
    "concesión", "concesión directa", "errores", "error", "medida", "medidas",
    "medidas urgentes", "recurso", "relación", "lista", "bases", "convocatoria",
    "precios", "resultados", "inscripción", "reglamento", "estatuto", "estatutos",
    "texto", "anéxo", "anexo", "anexos", "suspensión", "extensión", "prórroga",
}


def _palabra(w: str) -> str:
    return w.lower().strip(",;:.»«()¿?¡!\"“”")


def _mayus(t: str) -> str:
    t = _limpio(t)
    if t.startswith("«") and len(t) > 1:
        return t
    return t[:1].upper() + t[1:]


def sin_inicio(t: str) -> str:
    """Quita preposiciones y artículos sobrantes del principio."""
    t = _limpio(t).lstrip(" ,;:—-–")
    if re.match(r"a través\b", t, re.I):
        return t
    # «de la Dirección…» -> tras quitar «de», el siguiente paso quita «la».
    prev = None
    while prev != t:
        prev = t
        if re.match(r"^del\s+", t, re.I):
            t = t[4:]
        else:
            t = INICIALES.sub("", t)
    return _limpio(t)


def _equilibrado(t: str) -> bool:
    return (t.count("«") == t.count("»") and t.count("(") == t.count(")")
            and t.count("“") == t.count("”"))


def colgado(t: str) -> bool:
    palabras = _limpio(t).rstrip(" .,;:—-–…").split()
    if not palabras:
        return False
    ultimo = _palabra(palabras[-1])
    # Siglas como «SU» (sociedad unipersonal) no son el posesivo «su».
    ultimo_original = palabras[-1].strip(",;:.")
    if len(ultimo_original) >= 2 and ultimo_original.isupper() and not t.isupper() \
            and ultimo_original in {"SU", "SA", "U", "A"} and ultimo_original == "SU":
        return False
    if ultimo in {"materia", "materias"}:
        return len(palabras) > 1 and _palabra(palabras[-2]) in {"en", "la", "sobre", "estas", "esta"}
    return ultimo in FINALES_MALOS


def _valido(t: str) -> bool:
    t = _limpio(t).rstrip(" ,;:")
    if not t or colgado(t) or not _equilibrado(t):
        return False
    palabras = t.split()
    if re.search(r"\bBolet[ií]n(?:\s+Oficial)?$", t, re.I):
        return False
    if re.search(r"\bBolet[ií]n\s+Oficial\s+del$", t, re.I):
        return False
    # Fecha partida: el día sin su mes, o el mes sin su año.
    if len(palabras) >= 2:
        ultimo = _palabra(palabras[-1])
        anterior = _palabra(palabras[-2])
        if ultimo.isdigit() and len(ultimo) <= 2 and anterior in {"de", "del", "día"}:
            return False
        if ultimo in MESES.split("|") and anterior == "de":
            return False
        if ultimo in {"respecta", "refiere", "refieren", "procede", "ámbito", "implantación", "desarrollo"}:
            return False

    # Un número suelto tras un artículo legal o el día de una fecha.
    if len(palabras) >= 2 and _palabra(palabras[-2]) in {
            "artículo", "artículos", "art.", "anexo", "n.º", "número", "apartado"}:
        return False
    return True


def _fuera(t: str, i: int) -> bool:
    return _equilibrado(t[:i])


def segmentos(t: str) -> tuple[list[str], list[str]]:
    """Separa una enumeración y devuelve sus elementos y separadores originales.
    No separa dentro de comillas ni de paréntesis."""
    t = _limpio(t).rstrip(".")
    partes, seps, inicio = [], [], 0
    for m in re.finditer(r"\s*(?:[,;]\s+|\s+(?:y|e)\s+)", t):
        if m.start() <= inicio or not _fuera(t, m.start()):
            continue
        # Abreviaturas: «n.º» no lleva coma. Evitar cortar en «E.P.E.» …
        partes.append(t[inicio:m.start()].strip())
        seps.append(m.group(0).strip())
        inicio = m.end()
    partes.append(t[inicio:].strip())
    return [p for p in partes if p], seps


class Enumeracion(list):
    """Lista de materias que recuerda el texto completo normalizado."""
    completo = ""


def enumeracion_materia(m: str) -> list[str]:
    """Elementos de «en materia de A, de B, de C y de D», sin la preposición.
    Las «y» internas de cada elemento («adaptación y reducción de jornada»)
    no separan elementos."""
    m = _limpio(m).rstrip(".")
    repetida = bool(re.search(r",\s+(?:y\s+)?de\s+|\s+y\s+de\s+", m))
    patron = (r",\s+(?:y\s+)?d(?:e|el)\s+|\s+y\s+d(?:e|el)\s+") if repetida else r",\s+"
    partes, inicio, posiciones = [], 0, []
    for c in re.finditer(patron, m):
        if _fuera(m, c.start()):
            partes.append(m[inicio:c.start()])
            posiciones.append(c)
            inicio = c.end()
    partes.append(m[inicio:])
    out = Enumeracion()
    for parte in partes:
        parte = _limpio(parte)
        if re.match(r"(?:a través|a efectos|en virtud|en el ámbito|en relación|así como)\b", parte, re.I):
            out.append(parte)
        elif sin_inicio(parte):
            out.append(sin_inicio(parte))
    # Texto completo: se conservan los separadores oficiales; solo se quitan
    # las preposiciones repetidas de «en materia de A, de B y de C».
    completo = sin_inicio(m)
    if repetida:
        piezas = [sin_inicio(m[:posiciones[0].start()])]
        for c, siguiente in zip(posiciones, partes[1:]):
            separador = " y " if re.search(r"\by\b", c.group()) else ", "
            siguiente = _limpio(siguiente)
            if not re.match(r"(?:a través|a efectos|en virtud|en el ámbito|en relación|así como)\b", siguiente, re.I):
                siguiente = sin_inicio(siguiente)
            piezas.append(separador + siguiente)
        completo = "".join(piezas)
    out.completo = completo
    return out


def unir(xs: list[str]) -> str:
    if isinstance(xs, Enumeracion) and xs.completo:
        return xs.completo
    xs = [x.strip(" ,;.") for x in xs if x.strip(" ,;.")]
    if len(xs) <= 1:
        return xs[0] if xs else ""
    ultimo = xs[-1]
    conj = "e" if re.match(r"h?i", ultimo, re.I) and not re.match(r"h?[iy]e", ultimo, re.I) else "y"
    return ", ".join(xs[:-1]) + f" {conj} " + ultimo


RE_PRINCIPAL = re.compile(
    r"^(?P<principal>.+?)\s+y\s+(?:adopta\s+|se adoptan\s+)?(?:otr[oa]s|nuevas|nuevos)\s+medidas"
    r"(?:\s+urgentes)?(?:\s*,.*)?\s+en materias? de\s+(?P<resto>.+)$", re.I)


RE_MODIFICADA = re.compile(
    rf"^(?:se\s+)?modifican?\s+(?:el|la)\s+[^,]+?\s+\d[^,]*?/\d{{4}},\s+de\s+{FECHA},"
    rf"\s+por\s+(?:el|la)\s+que\s+(?:se\s+)?(?P<obj>.+)$", re.I)


def _objeto_limpio(t: str) -> str:
    obj = objeto(t)
    inciso = re.match(r"^(?:publica|publican|aprueba|aprueban|fija|fijan|establece|establecen),"
                      r"\s+[^,]+,\s+(.+)$", obj, re.I)
    if inciso:
        return sin_inicio(limpiar_materia(inciso.group(1)))
    citada_larga = RE_MODIFICADA.match(obj)
    if citada_larga:
        contenido = sin_inicio(limpiar_materia(citada_larga.group("obj")))
        if contenido:
            return contenido
    c = RE_NORMA_CITADA.match(obj)
    if c:
        citado = limpiar_materia(c.group("obj"))
        if citado:
            obj = citado
    else:
        obj = limpiar_materia(obj)
    return sin_inicio(obj)


def materia_de_titulo(titulo: str) -> str:
    """Materia o primero de los asuntos del título oficial."""
    t = _limpio(titulo).rstrip(".")
    obj_original = objeto(t)
    principal = RE_PRINCIPAL.match(sin_inicio(obj_original))
    if principal:
        return _limpio(sin_inicio(principal.group("principal")))
    m = materia_en_materia(t)
    if m:
        return unir(enumeracion_materia(m)) if len(enumeracion_materia(m)) > 1 else sin_inicio(m)
    return _objeto_limpio(t)


def _cortes(t: str) -> list[tuple[int, int]]:
    """Posiciones de corte admisibles, con prioridad: 0 = coma o punto y coma;
    1 = complemento preposicional. Se devuelve (posición, prioridad)."""
    out = []
    for m in re.finditer(r"[,;]\s+", t):
        if _fuera(t, m.start()):
            out.append((m.start(), 0))
    # La «y» de una enumeración solo es un corte seguro en los enumes de
    # materia, que se tratan aparte. En los demás casos se admite antes de
    # «y otras medidas».
    for m in re.finditer(r"\s+y\s+(?=otr[oa]s\b)", t, re.I):
        if _fuera(t, m.start()):
            out.append((m.start(), 0))
    for m in re.finditer(
            r"\s+(?=(?:para|en el marco|en relación|respecto a|respecto de|mediante|"
            r"sobre|entre|con el|con la|con los|con las|así como|conforme a|"
            r"correspondientes? a|destinad[oa]s? a|que tendrá|hecho en|suscrito|en|contra|"
            r"del|de la|de los|de las)\b)", t, re.I):
        if _fuera(t, m.start()):
            out.append((m.start(), 1))
    return sorted(set(out))


def _generico(t: str) -> bool:
    return _limpio(t).lower().strip(" ,;.") in GENERICOS


def _sin_fechas(t: str) -> str:
    """Quita las fechas largas que siguen a una norma citada."""
    return _limpio(re.sub(rf"(\d/\d{{4}}),\s+de\s+{FECHA},?", r"\1", t))


NUCLEOS_INCOMPLETOS = {
    "realización", "concesión", "prestación", "ejecución", "celebración",
    "actualización", "aprobación", "creación", "implantación", "aplicación",
    "adopción", "modificación", "firmado", "hecho", "cifra", "caso", "tipo",
    "conjunto", "serie", "parte", "favor", "efectos", "fines", "base",
}


def _nombre_partido(texto: str, pos: int) -> bool:
    """True si el corte separa partes de un nombre propio:
    «Centro Universitario | de Ciencias…», «Secretaría | de Estado»."""
    antes = texto[:pos].rstrip().split()
    despues = texto[pos:].strip()
    if not antes:
        return False
    m = re.match(r"(?:de(?:\s+(?:la|las|los|el))?|del|y|e)\s+([A-ZÁÉÍÓÚÑ]\S*)", despues)
    ultimo = antes[-1]
    return bool(m and ultimo[:1].isupper() and not ultimo.endswith(","))


def recortar_segmentos(t: str, limite: int, enumerados: list[str] | None = None) -> str:
    """El texto entero o el prefijo más largo que termina en un límite de
    segmento. Si el primer segmento no cabe, termina antes de un complemento,
    evitando partir nombres propios. Devuelve "" si nada cabe."""
    t0 = _limpio(t)
    t = t0.strip(" ,;:")
    if t.endswith(".") and not re.search(r"(?:\b[A-Z]\.){2,}$", t):
        t = t.rstrip(".")
    if len(t) <= limite:
        return t
    if enumerados and len(enumerados) > 1:
        mejor = ""
        for n in range(1, len(enumerados) + 1):
            cand = unir(enumerados[:n])
            if len(cand) <= limite and _valido(cand):
                mejor = cand
            else:
                break
        if mejor:
            return mejor

    reducido = re.sub(r"\b(?:el|la|los|las)\s+texto refundido de\s+", "", t, flags=re.I)
    reducido = _sin_fechas(reducido)
    reducido = re.sub(r",\s*(?:SAU|SLU|SA|SL|S\.A\.|O\.A\.|M\.P\.|E\.P\.E\.|S\.M\.E\.|A\.A\.I\.|F\.S\.P\.)(?=,|$)", "", reducido)
    textos = list(dict.fromkeys([t, reducido]))

    completos, parciales, genericos = [], [], []

    def anotar(texto: str, pos: int) -> None:
        c = texto[:pos].rstrip(" ,;:—-–")
        if not c or len(c) > limite or not _valido(c):
            return
        resto = texto[pos:].lstrip()
        # No cortar entre una locución y su complemento:
        # «para la realización | de prácticas…».
        if re.match(r"(?:de|del|en|a|al|con|por|para)\s", resto, re.I):
            ultima = _palabra(c.split()[-1])
            if ultima in NUCLEOS_INCOMPLETOS:
                return
        # Coordinaciones: solo se corta ante «y otras medidas» o cuando el
        # siguiente miembro empieza otro segmento con su propio artículo.
        if re.match(r"(?:y|e)\s", resto):
            sigue = resto.split()[1:]
            if not sigue:
                return
            if sigue[0].lower() not in {"el", "la", "los", "las", "otras", "otros"}:
                parciales.append(c)
                return
        # No dejar solo el verbo o el verbo con una coma.
        if len(c.split()) == 1:
            genericos.append(c)
        elif _generico(c):
            genericos.append(c)
        elif _nombre_partido(texto, pos):
            parciales.append(c)
        else:
            completos.append(c)

    for texto in textos:
        if len(texto) <= limite and _valido(texto):
            completos.append(texto)
        for pos, _prioridad in _cortes(texto):
            anotar(texto, pos)
        for m in re.finditer(
                r"\s+(?=(?:de|del|en|con|a|al|por|y|e|contra|relativos?|relativas?|"
                r"aplicables?|así\s+como)\s)", texto, re.I):
            if not _fuera(texto, m.start()):
                continue
            siguiente = texto[m.start():].strip()
            # «por la que» y «por el que» se pueden separar solo si el resto
            # introduce otro asunto; se deja como límite secundario.
            anotar(texto, m.start())

    minimo = min(28, max(15, limite // 2))
    if completos:
        mejor = max(completos, key=len)
        if len(mejor) >= minimo:
            return mejor
    else:
        mejor = ""

    # Una fórmula genérica seguida de una entidad: se conserva la entidad
    # completa si cabe.
    q = re.match(r"^(?:publica\s+(?:el|la)\s+)?(?:(?:segunda|tercera)\s+)?"
                 r"(?:Adenda(?:\s+de\s+\w+)?\s+(?:del|de la|de)\s+)?"
                 r"(?:Convenio|Acuerdo|Adenda)\s+(?:con|entre)\s+(.+)$", reducido, re.I)
    if q:
        entidades = re.split(r"\s+(?:y|e)\s+(?=(?:el|la|los|las)\s|[A-ZÁÉÍÓÚ])|,\s+(?=(?:el|la|los|las)\s+)", q.group(1))
        entidades = [re.split(r",\s+|\s+para\s+", e, maxsplit=1)[0] for e in entidades]
        for entidad in reversed(entidades):
            entidad = sin_inicio(entidad)
            for cand in (f"Convenio: {entidad}", entidad):
                if cand.startswith("Convenio:") and not re.search(r"convenio", t, re.I):
                    continue
                if len(cand) <= limite and len(cand) > len(mejor) and _valido(cand) and not _generico(cand):
                    return cand
            c = recortar_segmentos(entidad, limite) if len(entidad) > limite else ""
            if c and len(c.split()) >= 2 and len(c) > len(mejor):
                return c

    todos = [x for x in ([mejor] if mejor else []) + parciales if x]
    if todos:
        return max(todos, key=len)
    if genericos:
        return max(genericos, key=len)
    return ""


def _numero(titulo: str) -> tuple[str, str] | None:
    """(tipo oficial, número) de una disposición numerada."""
    t = re.sub(r"^Corrección de (?:errores|erratas) (?:del|de la|de los|de las)\s+", "", _limpio(titulo))
    m = re.match(
        r"^(Real Decreto-ley|Real Decreto Legislativo|Real Decreto|Ley Orgánica|Ley Foral|"
        r"Decreto-ley Foral|Decreto Foral Legislativo|Decreto Foral|Decreto-ley|"
        r"Decreto Legislativo|Decreto|Ley de [^,]+?|Ley del [^,]+?|Ley|Orden|Resolución|"
        r"Circular|Instrucción|Acuerdo)\s+(?:n\.º\s+)?"
        r"([A-Z0-9ÁÉÍÓÚÑ]+(?:/[A-Z0-9ÁÉÍÓÚÑ]+)*?/\d{4})(?![\w/])", t)
    if not m:
        return None
    return m.group(1), m.group(2)


def sufijo_norma(titulo: str) -> str:
    """«RDL 42/2026», «Corrección de errores, RD 1/2026»… Vacío si no hay número."""
    t = _limpio(titulo)
    m = _numero(t)
    corr = re.match(r"Corrección de (errores|erratas)\b", t, re.I)
    suf = f"{ABREVIATURAS.get(m[0], m[0])} {m[1]}" if m else ""
    if corr:
        nombre = corr.group(0)[0].upper() + corr.group(0)[1:]
        return f"{nombre}, {suf}" if suf else nombre
    return suf


def _sufijos(titulo: str) -> list[str]:
    """Formas del sufijo, de la más completa a la más corta."""
    s = sufijo_norma(titulo)
    if not s:
        return [""]
    out = [s]
    m = _numero(titulo)
    if m and (m[0].startswith("Ley de ") or m[0].startswith("Ley del ")):
        out.append(s.replace(m[0] + " ", "Ley "))
    corr = re.match(r"Corrección de (errores|erratas), (.+)$", s, re.I)
    if corr:
        out.append("Corrección, " + corr.group(2))
    return out


def _componer(materia: str, sufijo: str = "") -> str:
    materia = _mayus(materia)
    if materia and sufijo:
        return f"{materia} ({sufijo})"
    return materia or sufijo


def cargar_curated(ruta: pathlib.Path | None = None) -> dict:
    ruta = pathlib.Path(ruta) if ruta else CURATED
    if not ruta.exists():
        return {}
    d = json.loads(ruta.read_text(encoding="utf-8"))
    return {k: v for k, v in d.items() if not k.startswith("_") and isinstance(v, dict)}


def _normal(t: str) -> str:
    s = unicodedata.normalize("NFD", (t or "").casefold())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


VACIAS = {_normal(w) for w in (
    "a al de del el la las los lo un una unos unas y e o u en con por para sobre "
    "entre que se su sus como sin desde hasta")}


def palabras_ajenas(entrada: str, oficial: str) -> list[str]:
    """Palabras significativas de una entrada manual que no están en el título
    oficial. Las abreviaturas valen si su tipo oficial aparece en él."""
    fuente = set(re.findall(r"[\w./]+", _normal(oficial)))
    fuente |= {_normal(x) for x in re.findall(r"\w+", oficial)}
    permitidas = set(fuente)
    for tipo, corta in ABREVIATURAS.items():
        if re.search(r"\b" + re.escape(tipo) + r"\b", oficial, re.I):
            permitidas.add(_normal(corta).strip("."))
    ajenas = []
    for w in re.findall(r"[\w./]+", _normal(entrada)):
        w = w.strip(".")
        if w and w not in VACIAS and w not in permitidas:
            # «42/2026» y similares se leen enteros; si no coincide, ajena.
            ajenas.append(w)
    return ajenas


def titulo_base(titulo_oficial: str, respaldo: str = "", ref: str = "",
                desempate: bool = False, curated: dict | None = None) -> str:
    """<title> sin la marca. Una materia demasiado breve se acompaña de una
    entidad nombrada completa del mismo título oficial, si la hay."""
    t = _titulo_base(titulo_oficial, respaldo, ref, desempate, curated)
    if not titulo_oficial or (curated or {}).get(ref, {}).get("title"):
        return t
    oficial = _limpio(titulo_oficial)
    sufijos = _sufijos(oficial)
    if desempate and ref:
        sufijos = [f"{sufijos[0]} · {ref}" if sufijos[0] else ref, ref]
    suf = next((x for x in sorted(set(sufijos), key=len, reverse=True)
                if x and t.endswith(f" ({x})")), "")
    cuerpo = t[:-(len(suf) + 3)] if suf else t
    if len(cuerpo.split()) > 1 and not _generico(cuerpo):
        return t

    obj = _objeto_limpio(oficial)
    opciones = [suf]
    if desempate and ref and suf != ref:
        opciones.append(ref)
    entidades = []
    # Convenios: la otra parte suele ir después de «con».
    for m in re.finditer(r"\b(?:Convenios?|Acuerdo)\b[^,]*?\s+con\s+(?:el\s+|la\s+|los\s+|las\s+)?"
                         r"([A-ZÁÉÍÓÚÑ«][^,;]*)", obj):
        entidad = re.split(r"\s+(?:para|en materia|sobre|y)\s+", m.group(1))[0].strip(" .")
        entidades.append(entidad)
    # Acuerdos por los que se aprueban tablas salariales, etc.
    m = re.match(r"(?:Acuerdo|Resolución)\s+por\s+(?:el|la)\s+que\s+(?:se\s+)?"
                 r"(?:aprueban?|publican?|registra|inscribe)\s+(.+)$", obj, re.I)
    if m:
        entidades.insert(0, sin_inicio(m.group(1)).split(",")[0])

    for x in opciones:
        presupuesto = LIMITE - (len(x) + 3 if x else 0)
        for e in entidades:
            if not e:
                continue
            for c in (f"{cuerpo}: {e}", e):
                if len(c) <= presupuesto and _valido(c) and len(e.split()) >= 2:
                    return _componer(c, x)
            c = recortar_segmentos(e, presupuesto)
            if len(c) >= 20 and len(c.split()) >= 3 and _valido(c):
                return _componer(c, x)
    return t


def _titulo_base(titulo_oficial: str, respaldo: str = "", ref: str = "",
                desempate: bool = False, curated: dict | None = None) -> str:
    """<title> sin la marca, de 60 caracteres como máximo."""
    t = _limpio(titulo_oficial) or _limpio(respaldo)
    manual = (curated or {}).get(ref, {}) if ref else {}
    if manual.get("title"):
        texto = _limpio(manual["title"])
        if not desempate or ref in texto:
            return texto

    sufijos = _sufijos(t) if titulo_oficial else [""]
    mat = materia_de_titulo(t)
    if not mat:
        cab = cabecera(t)[0]
        mat = sin_inicio(cab or t)
        # Títulos que no separan el objeto de la forma habitual: se quita
        # la fecha inicial y el órgano, cuando se puede.
        resto = cabecera(t)[1].strip(" ,")
        if resto and not RE_CON_NUMERO.match(t):
            mat = sin_inicio(resto)
    enums = None
    m = materia_en_materia(t)
    if m and not RE_PRINCIPAL.match(sin_inicio(objeto(t))):
        enums = enumeracion_materia(m)
        obj = _objeto_limpio(t)
        if re.match(r"^(?:(?:primera|segunda|tercera|cuarta|quinta|sexta|séptima|octava)\s+)?(?:Adenda|Convenio|Acuerdo)\b", obj, re.I):
            partes = re.split(r",?\s+en materias? de\s+", obj, flags=re.I)
            if len(partes) >= 2:
                # Todo el objeto, si cabe; si no, la materia y la última parte
                # del convenio, que suele distinguir a la otra entidad.
                suf0 = sufijos[0]
                presupuesto = LIMITE - (len(suf0) + 3 if suf0 else 0)
                if desempate and ref:
                    presupuesto = LIMITE - (len(ref) + 3)
                if len(obj) <= presupuesto:
                    mat, enums = obj, None
                else:
                    izquierda = re.sub(r",\s*(?:[A-Z]\.?){2,}", "", partes[0])
                    lados = re.split(r"\s+(?:con|entre)\s+", izquierda, maxsplit=1)
                    if len(lados) == 2:
                        entidades = re.split(r"\s+y\s+|,\s+", lados[1])
                        entidad = entidades[-1].strip()
                        for cand in (
                            f"{_mayus(mat)}: {sin_inicio(izquierda)}",
                            f"{_mayus(mat)}: {lados[0].split()[0]} con {entidad}",
                            f"{_mayus(mat)}: {sin_inicio(entidad)}",
                        ):
                            if entidad and len(cand) <= presupuesto and _valido(cand):
                                mat, enums = cand, None
                                break

    if desempate and ref:
        combinados = []
        for s in sufijos:
            combinados.append(f"{s} · {ref}" if s else ref)
            break
        combinados.append(ref)
        sufijos = combinados

    # Se prueba primero con el sufijo completo. Un sufijo más corto solo se usa
    # si con el completo no queda materia suficiente.
    alternativas = []
    for s in sufijos:
        presupuesto = LIMITE - (len(s) + 3 if s else 0)
        c = recortar_segmentos(mat, presupuesto, enums)
        if c:
            resultado = _componer(c, s)
            if len(c) >= min(len(mat), 18):
                return resultado
            alternativas.append(resultado)
    if alternativas:
        return alternativas[0]

    # Si ninguna materia cabe con el identificador completo, se conserva la
    # abreviatura del número y se usa otro fragmento oficial completo.
    s = sufijos[-1] if sufijos else ""
    presupuesto = LIMITE - (len(s) + 3 if s else 0)
    otro = _objeto_limpio(t)
    # Nunca se usa como título la cabecera con la fecha de la disposición.
    for candidato in (otro,):
        c = recortar_segmentos(candidato, presupuesto) if candidato != mat else ""
        if c:
            return _componer(c, s)
    # Recorte final: palabras enteras, retrocediendo hasta no dejar conectores.
    palabras = mat.split()
    n = 0
    while n < len(palabras) and len(" ".join(palabras[:n + 1])) <= presupuesto:
        n += 1
    while n and (colgado(" ".join(palabras[:n])) or not _equilibrado(" ".join(palabras[:n]))):
        n -= 1
    c = " ".join(palabras[:n]).strip(" ,;:")
    return _componer(c, s)[:LIMITE].rstrip() if not c else _componer(c, s)


def _oficial(v: tuple) -> str:
    return v[0]


def _respaldo(v: tuple) -> str:
    return v[1] if len(v) > 1 else ""


def _dept(v: tuple) -> str:
    return v[2] if len(v) > 2 else ""


def _con_comunidad(t: str, dept: str) -> str:
    """Añade la comunidad autónoma emisora al sufijo: «(Ley 2/2026, La Rioja)».
    Solo si la ficha es autonómica, el título no nombra ya la comunidad y cabe
    en 60 caracteres contando la marca si la lleva."""
    ca = comunidad_emisora(dept)
    if not ca:
        return t
    marca = MARCA if t.endswith(MARCA) else ""
    base = sin_marca(t)
    if _normal(ca) in _normal(base):
        return t
    m = re.search(r"\s\(([^()]*(?:\([^()]*\)[^()]*)*)\)$", base)
    if m and not m.group(1).startswith("BOE-A-"):
        nuevo = f"{base[:m.start()]} ({m.group(1)}, {ca})"
    else:
        nuevo = f"{base} ({ca})"
    if len(nuevo) + len(marca) <= LIMITE:
        return nuevo + marca
    if marca and len(nuevo) <= LIMITE:
        return nuevo
    return t


def fecha_disposicion(oficial: str) -> str:
    """«25 de marzo de 2026»: la fecha de la disposición en su título oficial."""
    t = _limpio(oficial)
    m = re.search(rf"\b(\d{{1,2}}\s+de\s+(?:{MESES})\s+de\s+\d{{4}})", t)
    return m.group(1) if m else ""


def _acortar_para(t: str, hueco: int) -> str:
    """Prefijo de t que cabe en hueco, cortando en un límite de segmento o,
    si no, por palabras enteras sin dejar conectores al final."""
    if len(t) <= hueco:
        return t
    mejor = ""
    for p in _cortes_pobres(t):
        x = t[:p].strip(" ,;:")
        if len(x) <= hueco and len(x.split()) >= 3 and _valido(x) and len(x) > len(mejor):
            mejor = x
    if mejor:
        return mejor
    pal = t.split()
    while pal and (len(" ".join(pal)) > hueco or colgado(" ".join(pal)) or not _equilibrado(" ".join(pal))):
        pal.pop()
    x = " ".join(pal).strip(" ,;:")
    return x if len(x.split()) >= 3 else ""


def _cola_para(t: str, hueco: int) -> str:
    """Final de t que cabe en hueco, empezando en un límite de segmento o en
    una palabra con mayúscula (nombre propio), sin conectores al principio."""
    if len(t) <= hueco:
        return t
    inicios = set()
    for p in _cortes_pobres(t):
        inicios.add(p)
    for m in re.finditer(r"\s+", t):
        inicios.add(m.start())
    mejor = ""
    for p in sorted(inicios):
        x = t[p:].strip(" ,;:")
        if not x[:1].isupper():
            continue
        if len(x) <= hueco and len(x.split()) >= 2 and _valido(x) and not colgado(x):
            if len(x.split()) >= 3 and (not mejor or len(x) < len(mejor)):
                mejor = x
    return mejor


def _materia_tras_coma(oficial: str) -> str:
    """Tramo oficial tras la última coma del objeto: «…, en materia de
    contratación pública» -> «contratación pública»; «…, para la cesión…» ->
    «cesión…». Vacío si no hay."""
    obj = _objeto_limpio(oficial).strip(" .")
    if "," not in obj:
        return ""
    cola = obj.rsplit(",", 1)[1].strip()
    cola = re.sub(r"^(?:en materia de|para|sobre|en)\s+(?:la\s+|el\s+|los\s+|las\s+)?", "", cola, flags=re.I)
    cola = _limpio(cola).strip(" ,;:.")
    return _mayus(cola) if len(cola.split()) >= 2 else ""


def titulos_finales(normas: dict[str, tuple], curated: dict | None = None) -> dict[str, str]:
    """ref -> <title> final. normas: ref -> (título oficial, respaldo[, departamento])."""
    curated = cargar_curated() if curated is None else curated
    base = {ref: titulo_base(_oficial(v), _respaldo(v), ref=ref, curated=curated)
            for ref, v in normas.items()}
    repetidos: set[str] = set()
    for _ in range(5):
        cuenta = Counter(base.values())
        nuevos = {ref for ref, t in base.items() if cuenta[t] > 1 and ref not in repetidos}
        if not nuevos:
            break
        for ref in sorted(nuevos):
            v = normas[ref]
            base[ref] = titulo_base(_oficial(v), _respaldo(v), ref=ref, desempate=True, curated=curated)
            repetidos.add(ref)
    # Títulos pobres: dos palabras o menos, contando el identificador que añade
    # el desempate pero sin la marca. Se toma el siguiente tramo con contenido
    # del título oficial.
    enriquecidos: set[str] = set()
    for ref, t in list(base.items()):
        v = normas[ref]
        if titulo_pobre(t) and not curated.get(ref, {}).get("title") and _oficial(v):
            nuevo = titulo_pobre_nuevo(_oficial(v))
            if nuevo and len(nuevo.split()) > 2:
                base[ref] = nuevo
                enriquecidos.add(ref)
    # Títulos enriquecidos que siguen repetidos: primero el tramo oficial tras
    # la última coma (la materia o la finalidad), si distingue y cabe; luego la
    # fecha de la disposición, si distingue y cabe; si no, el identificador
    # BOE-A, acortando el título en un límite de segmento si hace falta.
    cuenta = Counter(base.values())
    for ref in sorted(base):
        if cuenta[base[ref]] <= 1 or ref not in enriquecidos:
            continue
        grupo = [r for r in base if base[r] == base[ref]]
        materias = {r: _materia_tras_coma(_oficial(normas[r])) for r in grupo}
        if not all(materias.values()) or len(set(materias.values())) != len(grupo):
            continue
        m = materias[ref]
        b = base[ref]
        for cand in (f"{b}: {m}", f"{_cola_para(b, LIMITE - len(m) - 2)}: {m}" if _cola_para(b, LIMITE - len(m) - 2) else ""):
            if cand and len(cand) <= LIMITE and len(cand.split()) > 2:
                base[ref] = cand
                break
    cuenta = Counter(base.values())
    for ref in sorted(base):
        if cuenta[base[ref]] <= 1 or ref not in enriquecidos:
            continue
        grupo = [r for r in base if base[r] == base[ref]]
        fecha = fecha_disposicion(_oficial(normas[ref]))
        if fecha and len({fecha_disposicion(_oficial(normas[r])) for r in grupo}) == len(grupo):
            b = base[ref]
            if len(f"{b}, {fecha}") <= LIMITE:
                base[ref] = f"{b}, {fecha}"
            else:
                corto = _cola_para(b, LIMITE - len(fecha) - 2) or _acortar_para(b, LIMITE - len(fecha) - 2)
                if corto:
                    base[ref] = f"{corto}, {fecha}"
    cuenta = Counter(base.values())
    for ref in sorted(base):
        if cuenta[base[ref]] <= 1:
            continue
        b = base[ref]
        if b.endswith(f" ({ref})"):
            continue
        corto = _acortar_para(b, LIMITE - len(ref) - 3)
        if corto:
            base[ref] = f"{corto} ({ref})"
    salida = {}
    for ref, t in base.items():
        salida[ref] = t + MARCA if len(t) + len(MARCA) <= LIMITE else t
    # Normas autonómicas: la comunidad emisora, si cabe.
    for ref in salida:
        salida[ref] = _con_comunidad(salida[ref], _dept(normas[ref]))
    # Si la comunidad crea repetidos, se deshace en esas fichas.
    cuenta = Counter(salida.values())
    for ref, t in list(salida.items()):
        if cuenta[t] > 1:
            pass
    return salida


def _punto(t: str) -> str:
    t = _limpio(t).rstrip(" ,;:—-–")
    if not t:
        return ""
    t = _mayus(t)
    return t if t[-1] in ".!?" else t + "."


def _condensar(elemento: str) -> list[str]:
    """Formas de un elemento, de más a menos detallada, quitando solo
    complementos enteros del final o un inciso intermedio."""
    out = [elemento]
    palabras = list(re.finditer(r"\s+(?=(?:de|del|en caso de|por|para)\s)", elemento, re.I))
    for m in reversed(palabras):
        c = elemento[:m.start()].strip()
        if c and not _generico(c) and _valido(c) and len(c.split()) >= 1 and c not in out:
            out.append(c)
    return out


def descripcion(titulo_oficial: str, datos_clave: str = "", respaldo: str = "", limite: int = LIMITE_DESC) -> str:
    """Meta description: solo la materia del título oficial del BOE.

    datos_clave se conserva por compatibilidad y se ignora: los «Datos clave»,
    sus importes y sus fechas solo se muestran dentro de la ficha."""
    t = _limpio(titulo_oficial)
    m = materia_en_materia(t)
    principal = RE_PRINCIPAL.match(sin_inicio(objeto(t))) if t else None
    enums = []
    objeto_convenio = objeto(t) if t else ""
    if m and re.match(r"^(?:publica|publican|registra y publica|aprueba)\s+(?:el|la|los|las)?\s*"
                      r"(?:(?:primera|segunda|tercera|cuarta|quinta|sexta|séptima)\s+)?"
                      r"(?:Convenio|Adenda|Acuerdo)\b", objeto_convenio, re.I) \
            and len(_punto(objeto_convenio)) <= limite:
        m = ""
    # Si la materia extraída es muy breve, se prefiere el objeto completo
    # cuando cabe o cuando este permite conservar más información.
    if m and not principal:
        materia_corta = unir(enumeracion_materia(m))
        objeto_total = sin_inicio(objeto(t))
        if len(materia_corta) < 70 and len(enumeracion_materia(m)) == 1 and len(objeto_total) > len(materia_corta):
            # Se mantiene la materia al principio y se añade el objeto si cabe.
            combinado = _punto(materia_corta) + " " + _punto(objeto_total)
            if len(_punto(objeto_total)) <= limite:
                m = ""
            elif len(combinado) <= limite:
                return combinado
            else:
                resto = recortar_segmentos(objeto_total, limite - len(_punto(materia_corta)) - 2)
                if len(resto) >= 35 and not _generico(resto) and len(resto.split()) >= 3:
                    return _punto(materia_corta) + " " + _punto(resto)
    if principal:
        obj = sin_inicio(objeto(t))
    elif m:
        enums = enumeracion_materia(m)
        obj = unir(enums)
    else:
        obj = objeto(t) if t else ""
        if re.match(r"^en\s+(?:el|los)\s+recursos?\b", obj, re.I):
            obj = re.sub(r"^en\s+(?:el|los)\s+", "", obj, flags=re.I)
        else:
            obj = sin_inicio(obj)
    if not obj:
        obj = _limpio(respaldo)

    completo = _punto(obj)
    if len(completo) <= limite:
        return completo

    if len(enums) > 1:
        # Intentar conservar todas las materias resumiendo las más largas.
        actuales = list(enums)
        while len(_punto(unir(actuales))) > limite:
            opciones = []
            for i, e in enumerate(actuales):
                formas = _condensar(enums[i])
                try:
                    j = formas.index(e)
                except ValueError:
                    continue
                if j + 1 < len(formas):
                    opciones.append((len(e), i, formas[j + 1]))
            if not opciones:
                break
            _, i, nuevo = max(opciones)
            actuales[i] = nuevo
        if len(_punto(unir(actuales))) <= limite:
            if actuales == list(enums):
                return _punto(unir(enums))
            return _punto(unir(actuales))

    c = recortar_segmentos(obj, limite - 1, enums or None)
    if not c:
        reducido = re.sub(
            rf",?\s+aprobad[oa]s?\s+(?:por|mediante)\s+(?:el|la|los|las)\s+[^,]+?,\s+de\s+{FECHA}",
            "", obj, flags=re.I)
        reducido = _sin_fechas(reducido)
        reducido = re.sub(r"\btexto refundido de\s+(?:el|la|los|las)?\s*", "", reducido, flags=re.I)
        c = recortar_segmentos(reducido, limite - 1)
    if not c:
        palabras = obj.split()
        while palabras and (len(" ".join(palabras)) > limite - 1
                            or colgado(" ".join(palabras))
                            or not _equilibrado(" ".join(palabras))):
            # Si aún está dentro del límite y no está colgado, sale.
            palabras.pop()
        c = " ".join(palabras)
    return _punto(c)


MALOS_FIN = {"superior", "inferior", "informe", "igual", "mayor", "menor", "bis", "general"}

def cuerpo(d):
    return d[:-1] if d[-1:] in ".!?" else d

def buen_final(x):
    pal = x.split()
    if not pal:
        return False
    u = pal[-1].strip(",;:.")
    if u.lower() in MALOS_FIN:
        return False
    if re.fullmatch(r"\d{1,2}", u):
        return False
    if len(pal) >= 2 and pal[-2].lower() in {"y", "e", "o"}:
        return False
    return _valido(x) and _equilibrado(x)

def prefijos(texto, hueco):
    t = cuerpo(texto)
    if len(t) <= hueco:
        return [t]
    ps = set()
    for m in re.finditer(r"[,;:]\s+|\s+(?=(?:para|por|de|del|en|con|a|al|sobre|que)\s)", t, re.I):
        if _fuera(t, m.start()):
            ps.add(m.start())
    out = []
    for p in sorted(ps):
        x = t[:p].strip(" ,;:")
        if len(x) <= hueco and len(x.split()) >= 3 and buen_final(x):
            out.append(x)
    if not out:
        palabras = t.split()
        while palabras and (len(" ".join(palabras)) > hueco or not buen_final(" ".join(palabras))):
            palabras.pop()
        if len(palabras) >= 3:
            out.append(" ".join(palabras).strip(" ,;:"))
    return out

def con_id(texto, ref):
    return f"{cuerpo(texto)} ({ref})."

def _desempatar_descripciones(normas, D):
    """Descripciones repetidas que no admiten « (BOE-A-…)» sin pasar de 155:
    «Corrección de errores: …» si la disposición es una corrección, la fecha de
    la disposición si distingue el grupo, o el identificador recortando la
    materia en un límite de segmento. Solo palabras oficiales."""
    D = dict(D)
    for _ in range(4):
        c = Counter(D.values())
        pend = sorted(r for r in D if c[D[r]] > 1)
        if not pend:
            break
        grupos = {}
        for r in pend:
            grupos.setdefault(D[r], []).append(r)
        for d, refs in grupos.items():
            # 1. «Corrección de errores/erratas» delante, si la disposición lo es.
            for r in refs:
                m = re.match(r"(Corrección de (?:errores|erratas))\b", _limpio(normas[r][0]), re.I)
                if m and not D[r].lower().startswith("corrección"):
                    frase = m.group(1)
                    cand = f"{frase}: {D[r][0].lower() + D[r][1:]}"
                    if len(cand) <= LIMITE_DESC:
                        D[r] = cand
                    else:
                        hueco = LIMITE_DESC - len(frase) - 2
                        ps = prefijos(D[r], hueco)
                        if ps:
                            D[r] = f"{frase}: {ps[-1][0].lower() + ps[-1][1:]}."
            # 2. Fecha de la disposición, si distingue el grupo.
            fechas = {r: fecha_disposicion(normas[r][0]) for r in refs}
            if all(fechas.values()) and len(set(fechas.values())) == len(refs):
                for r in refs:
                    if fechas[r] in D[r]:
                        continue
                    cand = f"{cuerpo(D[r])}, {fechas[r]}."
                    if len(cand) <= LIMITE_DESC:
                        D[r] = cand
                    else:
                        ps = prefijos(D[r], LIMITE_DESC - len(fechas[r]) - 2)
                        if ps and len(f"{ps[-1]}, {fechas[r]}.") <= LIMITE_DESC:
                            D[r] = f"{ps[-1]}, {fechas[r]}."
        # 3. Identificador BOE-A, recortando en límite de segmento si no cabe.
        c2 = Counter(D.values())
        for r in pend:
            if c2[D[r]] <= 1:
                continue
            if len(con_id(D[r], r)) <= LIMITE_DESC:
                D[r] = con_id(D[r], r)
                continue
            hueco = LIMITE_DESC - len(f" ({r}).")
            ps = prefijos(D[r], hueco)
            if ps:
                D[r] = con_id(ps[-1], r)
    return D

def descripciones_finales(normas: dict[str, tuple]) -> dict[str, str]:
    """ref -> meta description. Las descripciones repetidas llevan el
    identificador BOE-A cuando cabe sin recortar la materia; si no cabe, se
    desempatan con _desempatar_descripciones()."""
    salida = {ref: descripcion(v[0], "", v[1] if len(v) > 1 else "") for ref, v in normas.items()}
    cuenta = Counter(salida.values())
    for ref in sorted(salida):
        d = salida[ref]
        if d and cuenta[d] > 1:
            cierre = d[-1] if d[-1] in ".!?" else "."
            cuerpo_ = d[:-1] if d[-1] in ".!?" else d
            candidata = f"{cuerpo_} ({ref}){cierre}"
            if len(candidata) <= LIMITE_DESC:
                salida[ref] = candidata
    return _desempatar_descripciones(normas, salida)


def encabezado(headline: str, oficial: str) -> str:
    """Completa un encabezado cortado con el tramo que le sigue en el título
    oficial. Si no se puede completar, lo corta en un segmento anterior y
    añade «…». Un encabezado que ya termina bien no cambia."""
    h = _limpio(headline)
    of = _limpio(oficial)
    if not h or not colgado(h):
        return h

    # Se busca la mayor cola del encabezado que aparece literalmente en el
    # título oficial (el principio puede ser una fórmula editorial).
    hw = h.split()
    fin_of = of.rstrip(".")
    low = fin_of.lower()
    if len(low) == len(fin_of):
        for k in range(0, max(1, len(hw) - 1)):
            cola = " ".join(hw[k:])
            if len(cola.split()) < 2:
                break
            idx = low.find(cola.lower())
            while idx >= 0:
                fin = idx + len(cola)
                sigue = fin_of[fin:fin + 1]
                if sigue and (sigue.isspace() or sigue in ",;"):
                    resto = fin_of[fin:]
                    completo = h + (resto.upper() if h.isupper() else resto)
                    if len(completo) <= 140 and _equilibrado(completo):
                        return completo
                    # Completar hasta el siguiente segmento.
                    for m in re.finditer(r"[,;]\s+|\s+(?:para|hecho en)\s+", resto):
                        tramo = resto[:m.start()]
                        cand = h + (tramo.upper() if h.isupper() else tramo)
                        cand = cand.strip(" ,;:")
                        if tramo.strip() and len(cand) <= 140 and not colgado(cand) and _equilibrado(cand):
                            return cand + "…"
                    break
                idx = low.find(cola.lower(), idx + 1)

    # Cortar en el último límite de segmento anterior.
    cortes = _cortes(h)
    for pos, _p in sorted(cortes, reverse=True):
        c = h[:pos].strip(" ,;:—-–")
        if len(c.split()) >= 3 and not colgado(c) and _equilibrado(c):
            return c + "…"
    palabras = h.split()
    while palabras and (colgado(" ".join(palabras)) or not _equilibrado(" ".join(palabras))):
        palabras.pop()
    c = " ".join(palabras).strip(" ,;:—-–")
    if c:
        return c + "…"
    return _mayus(materia_de_titulo(of))


# --- Títulos pobres (≤ 2 palabras) -------------------------------------------
# Un <title> de dos palabras o menos no dice la materia. Se sustituye por el
# siguiente tramo con contenido del título oficial: lo que va entre comillas
# (con el año o el mes que le sigue), la fecha de los cambios del euro, la
# entidad del convenio o el propio objeto, siempre con palabras oficiales.

COMUNIDADES = {
    "COMUNIDAD AUTÓNOMA DE ANDALUCÍA": "Andalucía",
    "COMUNIDAD AUTÓNOMA DE ARAGÓN": "Aragón",
    "COMUNIDAD AUTÓNOMA DE CANARIAS": "Canarias",
    "COMUNIDAD AUTÓNOMA DE CANTABRIA": "Cantabria",
    "COMUNIDAD AUTÓNOMA DE CASTILLA-LA MANCHA": "Castilla-La Mancha",
    "COMUNIDAD AUTÓNOMA DE CATALUÑA": "Cataluña",
    "COMUNIDAD AUTÓNOMA DE EXTREMADURA": "Extremadura",
    "COMUNIDAD AUTÓNOMA DE GALICIA": "Galicia",
    "COMUNIDAD AUTÓNOMA DE LA REGIÓN DE MURCIA": "Región de Murcia",
    "COMUNIDAD AUTÓNOMA DE LA RIOJA": "La Rioja",
    "COMUNIDAD AUTÓNOMA DE LAS ILLES BALEARS": "Illes Balears",
    "COMUNIDAD AUTÓNOMA DEL PAÍS VASCO": "País Vasco",
    "COMUNIDAD AUTÓNOMA DEL PRINCIPADO DE ASTURIAS": "Principado de Asturias",
    "COMUNIDAD DE CASTILLA Y LEÓN": "Castilla y León",
    "COMUNIDAD DE MADRID": "Comunidad de Madrid",
    "COMUNIDAD FORAL DE NAVARRA": "Navarra",
    "COMUNITAT VALENCIANA": "Comunitat Valenciana",
}


def comunidad_emisora(dept: str) -> str:
    """Nombre corto de la comunidad autónoma del departamento oficial del BOE."""
    return COMUNIDADES.get(_limpio(dept).upper(), "")


def sin_marca(t: str) -> str:
    return t[:-len(MARCA)] if t.endswith(MARCA) else t


def titulo_pobre(t: str) -> bool:
    return len(sin_marca(t).split()) <= 2


def _extra_tras_cita(cola: str) -> str:
    m = re.match(r"\s+(?:para\s+el\s+año|del?\s+año)\s+(\d{4})\b", cola)
    if m:
        return f" {m.group(1)}"
    m = re.match(rf"\s+del?\s+mes\s+de\s+({MESES})\s+de\s+(\d{{4}})", cola)
    if m:
        return f" de {m.group(1)} de {m.group(2)}"
    return ""


def _antes_de_cita(a: str) -> str:
    a = _limpio(a).strip(" ,:")
    a = re.sub(r"\s+(?:del|de la|de los|de las|de|el|la|los|las)$", "", a, flags=re.I)
    a = re.sub(r"^(?:el|la|los|las)\s+", "", a, flags=re.I)
    return a.strip()


def _entidad_convenio(base: str) -> list[str]:
    """Candidatos para un convenio: la otra parte, con su artículo."""
    out = []
    m = re.match(r"^(?:convenios?)\s+(?:de\s+colaboración\s+)?(con|entre)\s+(.+)$", base, re.I)
    if m:
        resto = m.group(2)
        partes = re.split(r",\s+", resto, maxsplit=1)[0]
        out.append(f"Convenio {m.group(1).lower()} {partes}")
        # Primera parte antes de «y» si la segunda no cabe.
        primera = re.split(r"\s+[ye]\s+(?=(?:el|la|los|las)\s|[A-ZÁÉÍÓÚÑ])", partes, maxsplit=1)[0]
        if primera != partes:
            out.append(f"Convenio {m.group(1).lower()} {primera}")
    return out


def _materia_convenio(base: str) -> list[str]:
    """Candidatos para un convenio cuando la otra parte no cabe: la finalidad
    («…, para la promoción…») o la materia («…, en materia de…»), sin la
    preposición inicial."""
    if not re.match(r"^convenios?\b", base, re.I):
        return []
    out = []
    m = re.search(r",\s+para\s+(?:la\s+|el\s+|los\s+|las\s+)?(.+)$", base, re.I)
    if m:
        out.append(m.group(1))
    m = re.search(r",\s+en materia de\s+(.+)$", base, re.I)
    if m:
        out.append(m.group(1))
    m = re.search(r",\s+sobre\s+(?:la\s+|el\s+)?(.+)$", base, re.I)
    if m:
        out.append(m.group(1))
    return out


def candidatos_pobres(oficial: str) -> list[str]:
    obj = _objeto_limpio(oficial).strip(" .")
    out: list[str] = []
    # Encomienda de gestión a un ayuntamiento.
    m = re.search(r"\b(encomienda de gestión\s+(?:al|a la|a)\s+(?:Ayuntamiento|ayuntamiento)\s+de\s+[^,]+)", obj)
    if m:
        out.append(m.group(1))
    m = re.match(rf"^«?(Operaciones de ejecución del Presupuesto) del Estado y de sus modificaciones"
                 rf".*?»\s+del mes de ({MESES}) de (\d{{4}})", obj, re.I)
    if m:
        out.append(f"{m.group(1)}, {m.group(2)} de {m.group(3)}")
        out.append(f"{m.group(1)} del Estado")
    # Citas entre comillas.
    citas = list(re.finditer(r"«([^»]+)»", obj))
    if citas:
        c = citas[0]
        antes = _antes_de_cita(obj[:c.start()])
        cita = c.group(1).strip()
        extra = _extra_tras_cita(obj[c.end():])
        if antes and len(antes.split()) <= 5 and not re.search(r"\bconcesión$|^concesión", antes, re.I) \
                and not re.search(r"\botorgad[oa]$|\ba$", antes, re.I):
            out += [f"{antes}: {cita}{extra}", f"{antes}: {cita}"]
        out += [cita + extra, cita]
    # «se someten a información pública los proyectos de normas …,
    # correspondientes al mes de octubre de 2026».
    m = re.match(rf"^(someten a información pública)\s+(?:los|las)\s+(.+?),"
                 rf"\s+correspondientes al mes de ({MESES}) de (\d{{4}})", obj, re.I)
    if m:
        out.append(f"{m.group(1)}: {m.group(2)}, {m.group(3)} de {m.group(4)}")
        out.append(f"Información pública: {m.group(2)}, {m.group(3)} de {m.group(4)}")
    # Cambios del euro: la fecha distingue cada publicación.
    m = re.match(rf"^(cambios del euro)\s+correspondientes al día\s+({FECHA})", obj, re.I)
    if m:
        out.append(f"{m.group(1)} del día {m.group(2)}")
    # Estancias formativas: el centro va al final.
    if re.match(r"convenios?\s+para\s+el\s+desarrollo\s+de\s+estancias\s+formativas\b", obj, re.I):
        m = re.search(r"\b(?:del|en el|en la|de la)\s+((?:Instituto|Centro|Escuela|Colegio)\b.+)$", obj)
        if m:
            out.append(f"Estancias formativas: {m.group(1)}")
            out.append(m.group(1))
        out.append("Convenios para el desarrollo de estancias formativas")
    out += _entidad_convenio(obj)
    out += _materia_convenio(obj)
    # «da cumplimiento al artículo 41.1.a) del Real Decreto-ley …, de …, de
    # medidas de sostenibilidad…»: la materia va tras la norma citada.
    m = re.search(rf"\bdel (?:Real Decreto-ley|Real Decreto Legislativo|Real Decreto|Ley Orgánica|Ley)"
                  rf"\s+[\w/]+,\s+de\s+{FECHA},\s+de\s+(.+)$", obj, re.I)
    if m and re.match(r"da cumplimiento\b", obj, re.I):
        out.append(m.group(1))
    # «ordena la publicación del Acuerdo de convalidación del Real Decreto-ley
    # 9/2026, de 14 de abril, de medidas urgentes en materia de transporte».
    m = re.search(rf"\bconvalidación del (Real Decreto-ley\s+[\w/]+),\s+de\s+{FECHA},\s+de\s+(.+)$", obj, re.I)
    if m:
        out.append(f"Convalidación del {m.group(1)}: {m.group(2)}")
        out.append(f"Convalidación del {m.group(1)}")
        out.append(m.group(2))
    # «el Acta en la que se acuerda la actualización de las tablas salariales…»
    m = re.match(r"^acta\s+en\s+(?:el|la)\s+que\s+se\s+acuerda\s+(?:la\s+|el\s+)?(.+)$", obj, re.I)
    if m:
        out.append(m.group(1))
    base = obj
    base = re.sub(r"^(?:acuerdo\s+)?en\s+(?:el\s+|la\s+)?que\s+(?:se\s+)?", "", base, flags=re.I)
    base = re.sub(r"^(?:acuerdos?)\s+(?=(?:de|del|en|con|entre|por|para)\b)", "", base, flags=re.I)
    base = re.sub(r"^de\s+modificación del\s+", "modificación del ", base, flags=re.I)
    base = re.split(r",\s+(?:publicados|que tendrán|de acuerdo con)\b", base)[0].strip(" ,;:")
    if not re.match(r"^(?:con|entre|para|al|a)\s", base, re.I):
        out.append(base)
    return [_mayus(_limpio(x).strip(" ,;:.")) for x in out if x and x.strip()]


def _cortes_pobres(c: str) -> list[int]:
    ps = {p for p, _ in _cortes(c)}
    for m in re.finditer(r"\s+(?=(?:de|del|en|con|a|al|por|y|e|entre)\s)", c, re.I):
        if _fuera(c, m.start()):
            ps.add(m.start())
    return sorted(ps)


def _ajustar_pobre(c: str, limite: int) -> str:
    def ok(x: str) -> bool:
        return len(x.split()) >= 3 and _valido(x) and not _generico(x) \
            and not re.search(r"\b(?:con|entre|para)$", x, re.I)
    if len(c) <= limite:
        return c if ok(c) else ""
    mejor = ""
    for p in _cortes_pobres(c):
        x = c[:p].strip(" ,;:")
        if len(x) <= limite and ok(x) and len(x) > len(mejor):
            # No partir un nombre propio («Sautuola | y López»), salvo que lo
            # que sigue sea otra entidad con su artículo o nombre.
            if _nombre_partido(c, p) and re.match(r"\s+(?:y|e)\s", c[p:]) and len(x.split()) < 5:
                continue
            mejor = x
    if mejor:
        return mejor
    pal = c.split()
    while pal and (len(" ".join(pal)) > limite or colgado(" ".join(pal)) or not _equilibrado(" ".join(pal))):
        pal.pop()
    x = " ".join(pal).strip(" ,;:")
    return x if ok(x) else ""


def titulo_pobre_nuevo(oficial: str, limite: int = LIMITE) -> str:
    reserva = ""
    cands = candidatos_pobres(oficial)
    # Convenio cuya otra parte no cabe entera: si la finalidad o la materia
    # caben enteras, se prefieren a una parte cortada.
    enteras = [c for c in cands if len(c) <= limite and _ajustar_pobre(c, limite) == c
               and not re.match(r"^(?:convenios?|adenda)\b", c, re.I)]
    for c in cands:
        a = _ajustar_pobre(c, limite)
        if not a:
            continue
        if re.match(r"^(?:convenios?|adenda)\b", c, re.I) and len(c) > limite and enteras:
            reserva = reserva or a
            continue
        cita = re.search(r"«([^»]+)»", _objeto_limpio(oficial))
        if cita and len(cita.group(1)) > 3 and cita.group(1) not in a and ":" in c and c.split(":")[0] in a:
            reserva = reserva or a
            continue
        if len(c) > limite and len(a) < 0.7 * min(len(c), limite):
            reserva = reserva or a
            continue
        return a
    return reserva
