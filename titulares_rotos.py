"""Titulares generados que son un fragmento, y su sustituto oficial.

Se aplica al pintar, en memoria. No reescribe data/*.json.

Un titular se considera roto solo si cumple una señal mecánica:
- empieza por una preposición o una conjunción («POR EL QUE…», «PARA…»);
- empieza por una cola «X Y DE …» («INDUSTRIA Y DE FOMENTO EMPRESARIAL»);
- repite la preposición «DE DE»;
- lleva un relativo «por el/la que» sin antecedente: al principio, detrás
  de otra preposición, de dos puntos o de un verbo, o sin el tipo de norma
  del mismo género delante (decreto, acuerdo… / ley, orden, resolución…).

El sustituto es el título oficial del BOE, en mayúsculas, o un recorte
determinista de ese título que conserva el tipo jurídico y la materia.
No se inventa texto y no se usa ningún modelo.
"""
from __future__ import annotations

import re

_INICIO = re.compile(
    r"^(?:DE|DEL|Y|E|O|U|EN|POR|PARA|CON|A|AL|QUE|SOBRE|ANTE|TRAS|DESDE|HASTA)\b"
)
_COLA_Y_DE = re.compile(r"^[A-ZÁÉÍÓÚÑ0-9]+\s+Y\s+DE\b")
_DE_DE = re.compile(r"\bDE\s+DE\b")
_REL = re.compile(r"\bPOR\s+(EL|LA|LOS|LAS)\s+(?:QUE|CUAL)\b")
_TRAS_ENLACE = re.compile(r"\b(?:PARA|EN|DE|DEL|A|AL|CON|POR|Y|E)$")
_VERBOS = frozenset({
    "CAMBIA", "CAMBIAN", "MODIFICA", "MODIFICAN", "DETERMINA", "DETERMINAN",
    "ESTABLECE", "ESTABLECEN", "APRUEBA", "APRUEBAN", "PUBLICA", "PUBLICAN",
    "REGULA", "REGULAN", "FIJA", "FIJAN", "DECLARA", "DECLARAN", "CONVOCA",
    "CONVOCAN", "DESARROLLA", "DESARROLLAN", "CERTIFICA", "CERTIFICAN",
    "ACUERDA", "ACUERDAN", "RESUELVE", "RESUELVEN", "DESIGNA", "DESIGNAN",
    "CONCEDE", "CONCEDEN", "AUTORIZA", "AUTORIZAN",
})
_ANT_M = re.compile(
    r"\b(?:REAL\s+DECRETO(?:-LEY)?|DECRETO-LEY|DECRETO|ACUERDO|REGLAMENTO|"
    r"CONVENIO|ESTATUTOS?|PLAN|CÓDIGO|ANEXO|MODELO|TEXTO)\b"
)
_ANT_F = re.compile(
    r"\b(?:LEY(?:\s+ORGÁNICA|\s+FORAL)?|ORDEN|RESOLUCIÓN|INSTRUCCIÓN|"
    r"CIRCULAR|CORRECCIÓN|ACTA|ADENDA|NORMA|DISPOSICIÓN)\b"
)
_LIMITE = 120


def motivo_fragmento(headline: str) -> str:
    """Motivo si el titular es un fragmento; cadena vacía si se sostiene."""
    t = " ".join((headline or "").split())
    if not t:
        return ""
    if _INICIO.search(t):
        return "empieza por preposición o conjunción"
    if _COLA_Y_DE.search(t):
        return "cola «y de»"
    if _DE_DE.search(t):
        return "«de de»"
    for m in _REL.finditer(t):
        antes = t[:m.start()].rstrip()
        genero = "m" if m.group(1) in {"EL", "LOS"} else "f"
        if not antes:
            return "relativo sin antecedente"
        if antes.endswith(":") or _TRAS_ENLACE.search(antes):
            return "relativo tras preposición o dos puntos"
        ultimo = antes.split()[-1].strip(" ,.;:")
        if ultimo in _VERBOS:
            return "relativo tras verbo"
        antecedente = _ANT_M if genero == "m" else _ANT_F
        if not antecedente.search(antes):
            return "relativo sin antecedente"
    return ""


# Límites naturales de un título oficial. El corte va ANTES del límite,
# salvo la coma y el punto y coma, que cierran el tramo anterior.
_LIMITE_NATURAL = re.compile(
    r"[,;]"
    r"|\s+(?=por\s+(?:el|la|los|las)\s+(?:que|cual)\b)"
    r"|\s+(?=de\s+\d{1,2}\s+de\s+[a-záéíóúñ]+)",
    re.I,
)
_COLGANTE = re.compile(
    r"\b(?:de|del|la|el|los|las|y|e|o|u|por|para|en|con|a|al|que|su|sus)$",
    re.I,
)


def _fuera_de_comillas(texto: str, pos: int) -> bool:
    antes = texto[:pos]
    return antes.count("«") == antes.count("»") and antes.count(chr(34)) % 2 == 0


def _cortes_naturales(texto: str, limite: int) -> list[int]:
    """Posiciones de fin de prefijo en un límite natural, dentro de `limite`."""
    cortes = []
    for m in _LIMITE_NATURAL.finditer(texto):
        if not _fuera_de_comillas(texto, m.start()):
            continue
        fin = m.start()
        pref = texto[:fin].rstrip(" ,;:")
        if 0 < len(pref) <= limite and not _COLGANTE.search(pref):
            cortes.append(len(pref))
    return cortes


def _sin_fechas_de_norma(texto: str) -> str:
    """Quita «, de 22 de enero» cuando sigue a un número de norma."""
    return re.sub(
        r"(?<=\d),\s+de\s+\d{1,2}\s+de\s+[a-záéíóúñ]+(?:\s+de\s+\d{4})?",
        "",
        texto,
        flags=re.I,
    )


# Lista cerrada de formas dispositivas. Las formas habituales exigen «se»;
# las adicionales también se reconocen sin «se» («... suspende la inscripción»).
_VERBOS_ASUNTO_BASE = (
    "aprueba", "aprueban", "regula", "regulan", "fija", "fijan",
    "certifica", "certifican", "establece", "establecen", "determina", "determinan",
    "publica", "publican", "convoca", "convocan", "modifica", "modifican",
    "crea", "crean", "dicta", "dictan", "actualiza", "actualizan",
    "renueva", "renuevan", "suspende", "suspenden", "emplaza", "emplazan",
    "formaliza", "formalizan", "desarrolla", "desarrollan", "corrige", "corrigen",
)
VERBOS_ASUNTO_ADICIONALES = (
    "suspende", "suspenden",
    "deja sin efecto", "dejan sin efecto",
    "declara", "declaran",
    "dispone", "disponen",
    "acuerda", "acuerdan",
    "autoriza", "autorizan",
    "nombra", "nombran",
    "convoca", "convocan",
    "publica", "publican",
    "corrige", "corrigen",
    "deroga", "derogan",
)


def _alternativas(verbos):
    return "|".join(re.escape(v).replace(r"\ ", r"\s+") for v in verbos)


_VERBO_ASUNTO = re.compile(
    r"\b(?:se\s+(?:" + _alternativas(_VERBOS_ASUNTO_BASE) + r")"
    r"|(?:se\s+)?(?:" + _alternativas(VERBOS_ASUNTO_ADICIONALES) + r"))\s+",
    re.I,
)


_VERBO_SECUNDARIO = re.compile(
    r"\bse\s+(?:" + _alternativas(_VERBOS_ASUNTO_BASE) + r")\s+",
    re.I,
)


def _fin_del_asunto(texto: str) -> int:
    """Posición a partir de la cual ya ha aparecido el sustantivo del asunto."""
    verbos = list(_VERBO_ASUNTO.finditer(texto))
    if not verbos:
        # Materia nominal de una ley: «Ley …, de Industria…», no el órgano emisor.
        m2 = re.search(
            r"\b(?:ley(?:\s+orgánica|\s+foral)?|decreto-ley)\b.*?\d/\d{4},\s+(?:de|del)\s+",
            texto,
            re.I,
        )
        if not m2:
            # Sin verbo ni materia reconocible: no cortar antes del final.
            return len(texto)
        resto = texto[m2.end():]
        palabra = re.match(r"\S+", resto)
        return m2.end() + (palabra.end() if palabra else 0)
    m = verbos[0]
    # «se modifica el Real Decreto X, por el que se establecen …»: el asunto
    # está en la cláusula siguiente, no en la norma modificada.
    if re.match(r"se\s+modifican?\b", m.group(0), re.I) and len(verbos) > 1:
        siguientes = [v for v in verbos[1:] if re.match(r"se\s+", v.group(0), re.I)]
        if siguientes:
            m = siguientes[0]
    elif re.match(r"(?:se\s+)?derogan?\b", m.group(0), re.I):
        siguiente = _VERBO_SECUNDARIO.search(texto, m.end())
        if siguiente and re.search(r"por\s+(?:el|la|los|las)\s+que\s+$", texto[m.end():siguiente.start()], re.I):
            m = siguiente
    resto = texto[m.end():]
    trozo = re.match(
        r"(?:(?:el|la|los|las|un|una)\s+)?\S+(?:\s+\d+[\w/]*)?",
        resto,
        re.I,
    )
    fin = m.end() + (trozo.end() if trozo else 0)
    # «se publica el Convenio por el que se formaliza la encomienda…»:
    # el asunto sigue en el relativo.
    if re.match(r"(?:el|la|los|las)\s+(?:convenio|acuerdo)\b", resto, re.I):
        sig = _VERBO_SECUNDARIO.search(texto, fin)
        if sig:
            resto2 = texto[sig.end():]
            trozo2 = re.match(
                r"(?:(?:el|la|los|las|un|una)\s+)?\S+(?:\s+\d+[\w/]*)?",
                resto2,
                re.I,
            )
            fin = sig.end() + (trozo2.end() if trozo2 else 0)
    # «corrigen errores en la de 1 de diciembre…, por la que se publica…»:
    # el asunto está en la cláusula siguiente.
    if re.search(r"\b(?:la|el|las|los)\s+de\s+\d{1,2}\s+de\s+", texto[m.end():fin+80], re.I):
        sig = _VERBO_SECUNDARIO.search(texto, fin)
        if sig:
            resto2 = texto[sig.end():]
            trozo2 = re.match(
                r"(?:(?:el|la|los|las|un|una)\s+)?\S+(?:\s+\d+[\w/]*)?",
                resto2,
                re.I,
            )
            fin = sig.end() + (trozo2.end() if trozo2 else 0)
    # Avanzar hasta el sustantivo: «se emplaza a las personas interesadas»,
    # «se crea y regula el Registro», «se actualiza parcialmente el Anexo I».
    while fin < len(texto):
        ultimo = texto[:fin].split()[-1].lower().strip(" ,;")
        if texto[:fin].lower().endswith(" crea y") and texto[fin:].lower().startswith(" regula "):
            fin += len(" regula")
            continue
        if ultimo == "crea" and texto[fin:].lower().startswith(" y regula "):
            fin += len(" y regula")
            continue
        if ultimo in {"a", "al", "de", "del", "en", "el", "la", "los", "las",
                      "un", "una", "unos", "unas", "parcialmente"} or texto[:fin].lower().endswith(" crea y regula"):
            siguiente = re.match(r"\s+\S+", texto[fin:])
            if not siguiente:
                break
            fin += siguiente.end()
            continue
        break
    if texto[:fin].lower().endswith("emplaza a las personas"):
        siguiente = re.match(r"\s+interesadas\b", texto[fin:], re.I)
        if siguiente:
            fin += siguiente.end()
    numero = re.match(r"\s+(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\b", texto[fin:])
    if numero and re.search(r"\banexo$", texto[:fin], re.I):
        fin += numero.end()

    if re.search(r"\breal$", texto[:fin], re.I):
        siguiente = re.match(r"\s+decreto(?:-ley)?(?:\s+\d+/\d{4})?", texto[fin:], re.I)
        if siguiente:
            fin += siguiente.end()
    # El nombre entre comillas forma parte del asunto («el producto «…»»).
    cierre = texto.find("»", fin)
    if cierre != -1 and re.search(r"producto\s*«", texto[fin:cierre+1], re.I):
        fin = cierre + 1
    return fin


def _recortar_con_asunto(t: str) -> str:
    """Título preparado como titular de respaldo, en mayúsculas.

    Orden: y se conserva
    la cadena de modificaciones en su orden, sin omitir «se modifica». Si el
    resultado supera 120 caracteres en 20 o menos, no se corta. Si hay que
    cortar, solo en un límite natural y nunca antes del asunto. Si el recorte
    deja el título incompleto, termina en «…».
    """
    if len(t) <= _LIMITE + 20:
        return t.upper()
    hueco = _LIMITE - 1
    asunto = _fin_del_asunto(t)
    cortes = [c for c in _cortes_naturales(t, hueco) if c >= asunto]
    if cortes:
        pref = t[:max(cortes)].rstrip(" ,;:")
        if len(t) - len(pref) <= 32:
            return t.upper()
        return pref.upper() + "…"
    # Si el asunto acaba antes del límite y no hay coma, se corta al final
    # del asunto, que es un límite de sintagma.
    if asunto <= hueco and asunto < len(t):
        pref = t[:asunto].rstrip(" ,;:")
        if pref and not _COLGANTE.search(pref):
            return pref.upper() + "…"
    # El asunto cae después del límite: no se corta antes de él.
    posteriores = [c for c in _cortes_naturales(t, len(t)) if c >= asunto]
    if posteriores and len(t) - len(t[:min(posteriores)].rstrip(" ,;:")) <= 32:
        return t.upper()
    candidatos = list(posteriores)
    if asunto < len(t):
        pref = t[:asunto].rstrip(" ,;:")
        if pref and not _COLGANTE.search(pref) and _fuera_de_comillas(t, asunto):
            candidatos.append(asunto)
    if candidatos:
        pref = t[:min(candidatos)].rstrip(" ,;:")
        if len(pref) < len(t):
            if len(t) - len(pref) <= 32:
                return t.upper()
            return pref.upper() + "…"
    return t.upper()


def _tiene_modificacion(texto: str) -> bool:
    bajo = texto.lower()
    return "modifica" in bajo or "modificación" in bajo


def _exige_modificacion(texto: str) -> bool:
    bajo = texto.lower()
    return any(x in bajo for x in ("se modifica", "se modifican", "modificación"))


_FECHA_ACTO = re.compile(
    r"^((?:corrección\s+de\s+errores\s+(?:de\s+la|del)\s+|extracto\s+(?:de\s+la|del)\s+)?"
    r"(?:resolución|acuerdo|instrucción))\s+de\s+\d{1,2}\s+de\s+"
    r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)"
    r"(?:\s+de\s+\d{4})?\s*,\s*",
    re.I,
)

_ORGANO_INICIAL = re.compile(
    r"^(?:corrección\s+de\s+errores\s+(?:de\s+la|del)\s+|extracto\s+(?:de\s+la|del)\s+)?"
    r"(?:resolución|acuerdo|instrucción|orden|circular|real\s+orden|decreto)\b",
    re.I,
)


def _sin_fecha_acto(texto: str) -> str:
    m = _FECHA_ACTO.match(texto)
    if not m:
        return texto
    resto = texto[m.end():]
    if re.match(r"(?:de|del)\s+", resto, re.I):
        return m.group(1) + " " + resto
    return m.group(1) + ", " + resto


def _sin_organo(texto: str) -> str:
    """Quita el órgano emisor situado entre la cabecera y la parte dispositiva."""
    if not _ORGANO_INICIAL.match(texto):
        return texto

    # Resolución DEL CONGRESO..., tras eliminar la fecha.
    m = re.match(
        r"^((?:corrección\s+de\s+errores\s+(?:de\s+la|del)\s+|extracto\s+(?:de\s+la|del)\s+)?"
        r"(?:[Rr]esolución|[Aa]cuerdo|[Ii]nstrucción))\s+(?=(?:de\s+la|de\s+las|de\s+los|del|de)\s+[A-ZÁÉÍÓÚÑ])",
        texto,
    )
    if m:
        inicio = m.end()
        cab = texto[:m.start(1) + len(m.group(1))]
    else:
        m = re.match(
            r"^([^,]+),\s+(?=(?i:de\s+la|de\s+las|de\s+los|del|de)\s+[A-ZÁÉÍÓÚÑ])",
            texto,
        )
        if not m:
            return texto
        inicio = m.end()
        cab = m.group(1)

    siguiente = re.search(
        r",\s+(?=(?:por\s+(?:el|la|los|las)|en\s+el\s+recurso|sobre|relativa|relativo|"
        r"mediante|que|para|en\s+relación|adoptad[oa]|referente)\b)",
        texto[inicio:],
        re.I,
    )
    if siguiente:
        fin = inicio + siguiente.end()
    else:
        coma = texto.find(",", inicio)
        if coma == -1:
            return texto
        fin = coma + 1
        while fin < len(texto) and texto[fin] == " ":
            fin += 1
    organo = texto[inicio:fin]
    if re.search(r"\bse\s+\w+", organo, re.I):
        return texto
    return cab + ", " + texto[fin:]


def _conserva_significado(oficial: str, titular: str) -> bool:
    return not _exige_modificacion(oficial) or _tiene_modificacion(titular)


def _contiene_asunto(texto: str, titular: str) -> bool:
    if not titular.endswith("…"):
        return True
    asunto = _fin_del_asunto(texto)
    return len(titular[:-1].rstrip(" ,;:")) >= len(texto[:asunto].upper().rstrip(" ,;:"))


def _cabe(texto: str, titular: str, oficial: str) -> bool:
    return (
        len(titular) <= 140
        and _conserva_significado(oficial, titular)
        and _contiene_asunto(texto, titular)
    )


def _preparar_etapas(oficial: str) -> list[tuple[str, str]]:
    t = " ".join((oficial or "").split()).strip().rstrip(".")
    a1 = _sin_fechas_de_norma(t)
    a2 = _sin_fecha_acto(a1)
    a3 = _sin_organo(a2)
    return [("a1", a1), ("a2", a2), ("a3", a3)]


def detalle_titulo(oficial: str) -> dict:
    etapas = _preparar_etapas(oficial)
    elegido = {"titular": "", "etapa": "", "texto": "", "excepcion": ""}
    previo = None
    for etapa, texto in etapas:
        if not texto:
            return elegido
        if texto != previo:
            titular = _recortar_con_asunto(texto)
            # La modificación tiene prioridad sobre el asunto y la longitud.
            if not _conserva_significado(oficial, titular):
                m = re.search(r"modifica\w*|modificación\w*", texto, re.I)
                if m:
                    candidatos = [c for c in _cortes_naturales(texto, len(texto)) if c >= m.end()]
                    if candidatos:
                        titular = texto[:min(candidatos)].rstrip(" ,;:").upper() + "…"
                    else:
                        titular = texto.upper()
            elegido = {"titular": titular, "etapa": etapa, "texto": texto, "excepcion": ""}
        previo = texto
        if _cabe(texto, elegido["titular"], oficial):
            return elegido

    elegido["etapa"] = "a3"
    titular = elegido["titular"]
    texto = elegido["texto"]
    if len(titular) > 140:
        if not _VERBO_ASUNTO.search(texto):
            motivo = "No se reconoce un verbo de asunto; se conserva el título para no cortar antes del asunto."
        elif not titular.endswith("…") and _fin_del_asunto(texto) < len(texto):
            motivo = "El asunto termina cerca del final del título; se conserva la cola para no dejar un recorte mínimo."
        elif _exige_modificacion(oficial):
            motivo = "Tras a1, a2 y a3, el asunto y la modificación siguen apareciendo después del límite de 140 caracteres."
        else:
            motivo = "Tras a1, a2 y a3, el asunto sigue apareciendo después del límite de 140 caracteres; no se corta antes de él."
        elegido["excepcion"] = "Excepción documentada: " + motivo + " En móvil, el H1 se limita a 5 líneas."
    return elegido


def titulo_desde_oficial(oficial: str) -> str:
    """Reduce por pasos: fechas tras números, fechas del acto y órgano emisor.
    Nunca cambia el sentido ni corta antes del asunto para cumplir la longitud.
    """
    return detalle_titulo(oficial)["titular"]


def titular_visible(headline: str, oficial: str) -> str:
    """El titular tal cual, o el título oficial si el titular es un fragmento."""
    if not motivo_fragmento(headline):
        return headline
    sustituto = titulo_desde_oficial(oficial)
    return sustituto or headline


def corregir_dias(dias: list[dict], titulo_oficial) -> int:
    """Sustituye en memoria los titulares fragmento de las normas."""
    cambiados = 0
    vistos: set[int] = set()
    for dia in dias:
        for s in ((dia.get("boe") or {}).get("stories") or []):
            if id(s) in vistos:
                continue
            vistos.add(id(s))
            actual = s.get("headline") or ""
            nuevo = titular_visible(actual, titulo_oficial(s))
            if nuevo != actual:
                s.setdefault("headline_fragmento", actual)
                s["headline"] = nuevo
                cambiados += 1
    return cambiados
