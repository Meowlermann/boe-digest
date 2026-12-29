"""Títulos y descripciones de las fichas /normas/ que dicen la materia.

Todo sale literal del título oficial del BOE: aquí solo se quitan fórmulas
huecas (fechas largas, «por el que se…», «texto refundido de…», «aprobado
por…») y se recorta sin partir sintagmas. No se redacta nada nuevo.

Reglas del <title> (antes de « | La Tercera Cámara»):

1. Cabecera: el tipo de norma y su número, sin la fecha larga.
   - «Real Decreto-ley 42/2026, de 24 de noviembre, …» -> «Real Decreto-ley 42/2026».
   - «Orden PJC/1295/2026, de …» -> «Orden PJC/1295/2026».
   - «Resolución 400/38549/2025, de …» -> «Resolución 400/38549/2025».
   - Sin número («Resolución de 2 de diciembre de 2026, de la Subsecretaría,
     por la que…»): el tipo y el órgano que la dicta, «Resolución de la
     Subsecretaría», porque es lo único que identifica la disposición.
   - «Corrección de errores de la Orden …» conserva «Corrección de errores».
2. Materia, por este orden:
   a) Si el título dice «en materia de X» (o «en materias de»), X, salvo que
      esa fórmula esté dentro del título de otra norma citada («…, por la que
      se modifica la Resolución …, en materia de …»): ahí la materia es la de
      la norma citada y se sigue con b).
   b) Si no, el objeto: lo que sigue a «, por la/el/los/las que», «, sobre»,
      «, relativa a», «, en el recurso…», o, en las leyes, lo que sigue al
      número y la fecha («Ley 6/2026, de 1 de octubre, de Espectáculos…»).
   c) Del objeto se quita el verbo hueco inicial («se publica el», «se
      modifican», «se aprueba la»…) y «texto refundido de», y las coletillas
      «, aprobado por …».
3. Se unen con «: » y se recorta con cerrar() (sin puntos suspensivos y sin
   partir sintagmas). Objetivo: unos 60 caracteres. Si la materia es una
   enumeración («A, de B, de C y de D»), se corta al final de un elemento y se
   admite llegar hasta 100 caracteres para que entren los elementos
   siguientes, que son los que distinguen normas que modifican el mismo texto.
4. Si aun así dos fichas tienen el mismo <title>, se añade « (BOE-A-…)».
"""
from __future__ import annotations

import re

MARCA = " | La Tercera Cámara"
LIMITE = 80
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
    r"\s+(?:n\.º\s+)?(?P<num>(?:[A-ZÁÉÍÓÚÑ]{2,4}/)?\d+/\d{2,4})\b"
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
    return t[m.end():].strip().rstrip(".")


def objeto(titulo: str) -> str:
    t = _limpio(titulo).rstrip(".")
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
    return _limpio(t)


RE_NORMA_CITADA = re.compile(
    rf"^(?:(?:corrigen|corrige|modifica|modifican)\s+)?(?:errores\s+)?(?:en\s+|de\s+)?la\s+de\s+{FECHA},\s+"
    r"(?:por (?:la|el) que(?: se)?\s+)(?P<obj>.+)$",
    re.I,
)


def materia_de_titulo(titulo: str) -> str:
    m = materia_en_materia(titulo)
    if m:
        return limpiar_materia(m)
    obj = objeto(titulo)
    c = RE_NORMA_CITADA.match(obj)
    if c:
        verbo = re.match(r"^(?:corrigen|corrige)\b", obj, re.I)
        citada = limpiar_materia(c.group("obj"))
        return _limpio(("errores: " if verbo else "modifica: ") + citada) if citada else limpiar_materia(obj)
    return limpiar_materia(obj)


def _cerrar(texto: str, limite: int) -> str:
    """cerrar() de build.py, pero sin pasar nunca del límite: si su holgura
    para terminar un sintagma se pasa, se retrocede palabra a palabra."""
    import build
    t = build.cerrar(texto, limite)
    palabras = t.split()
    while len(" ".join(palabras)) > limite and len(palabras) > 1:
        palabras.pop()
        while palabras and build._limpio(palabras[-1]) in build.CONECTORES_FINALES:
            palabras.pop()
    return " ".join(palabras).strip(" .,;:—-–")


def _enumeracion(materia: str) -> list[str]:
    """Elementos de una enumeración «A, de B, de C y de D». Vacío si no lo es."""
    partes = re.split(r",\s+(?:y\s+)?de\s+|\s+y\s+de\s+", materia)
    return partes if len(partes) > 1 else []


def recortar_materia(prefijo: str, materia: str, limite: int = LIMITE) -> str:
    completo = _limpio(f"{prefijo} {materia}" if prefijo else materia)
    if len(completo) <= limite:
        return completo
    elems = _enumeracion(materia)
    if elems:
        # Cortar al final de un elemento, admitiendo hasta LIMITE_ENUMERACION.
        mejor = ""
        acum = elems[0]
        for i in range(len(elems)):
            if i:
                sep = " y de " if i == len(elems) - 1 else ", de "
                acum = acum + sep + elems[i]
            cand = _limpio(f"{prefijo} {acum}")
            if len(cand) <= LIMITE_ENUMERACION:
                mejor = cand
            else:
                break
        if mejor and len(mejor) > len(prefijo) + 1:
            return mejor.rstrip(" ,;.")
    return podar_final(_cerrar(completo, limite), prefijo)


FINALES_MALOS = {"por", "la", "el", "los", "las", "y", "e", "o", "de", "del", "en", "con",
                "para", "a", "al", "que", "su", "sus", "como", "sobre"}


def podar_final(t: str, prefijo: str = "") -> str:
    """Quita del final conectores y «por la/el» sueltos que dejan la frase colgada."""
    palabras = t.split()
    minimo = len(prefijo.split()) + 1
    while len(palabras) > minimo and _palabra(palabras[-1]) in FINALES_MALOS:
        palabras.pop()
    return " ".join(palabras).strip(" .,;:—-–")


def _palabra(w: str) -> str:
    return w.lower().strip(",;:.»«()¿?¡!")


def titulo_base(titulo_oficial: str, respaldo: str = "") -> str:
    """<title> sin la marca ni el desempate."""
    t = _limpio(titulo_oficial)
    if not t:
        return _limpio(respaldo)
    cab, _ = cabecera(t)
    mat = materia_de_titulo(t)
    if not mat:
        return _cerrar(cab or t, LIMITE)
    prefijo = f"{cab}:" if cab else ""
    tipo = re.split(r"\s+(?:de|del)\s+", cab, maxsplit=1)[0]
    if tipo and tipo != cab and not re.search(r"\d", cab):
        prefijo = f"{tipo}:"
    return completar_boletin(podar_final(recortar_materia(prefijo, mat), prefijo), t)


def completar_boletin(titulo: str, oficial: str) -> str:
    """Si el recorte deja «Boletín» sin «Oficial del Estado», se completa con
    las palabras del título oficial: es el nombre del organismo, no otra cosa."""
    m = re.search(r"\bBolet[ií]n$", titulo)
    if not m:
        return titulo
    resto = re.search(r"\bBolet[ií]n(\s+Oficial(?:\s+del\s+Estado)?)", oficial)
    if resto:
        return titulo + resto.group(1)
    return titulo[:m.start()].rstrip(" ,;:")


def descripcion(titulo_oficial: str, datos_clave: str, respaldo: str = "", limite: int = 155) -> str:
    """Meta description: primero el objeto literal, después los datos clave."""
    t = _limpio(titulo_oficial)
    m = materia_en_materia(t)
    if m:
        obj = "En materia de " + m.rstrip(".")
    else:
        obj = objeto(t) if t else ""
        obj = obj[:1].upper() + obj[1:] if obj else ""
    if not obj:
        obj = _limpio(respaldo)
    if obj and obj[-1] not in ".!?»":
        obj += "."
    texto = _limpio(f"{obj} {datos_clave}")
    if len(texto) <= limite:
        return texto
    if len(obj) >= limite - 1:
        elems = _enumeracion(obj)
        if elems:
            acum, mejor = elems[0], ""
            for i in range(len(elems)):
                if i:
                    acum += (" y de " if i == len(elems) - 1 else ", de ") + elems[i]
                if len(acum) + 1 <= limite:
                    mejor = acum
            if mejor:
                return mejor.rstrip(" ,;.") + "."
        corte = _cerrar(obj, limite - 1)
        return corte if corte.endswith(".") else corte + "."
    resto = limite - len(obj) - 1
    cola = _cerrar(datos_clave, resto)
    return _limpio(f"{obj} {cola}") if cola else obj
