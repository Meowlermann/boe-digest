"""Titulares generados que son un fragmento, y su sustituto oficial.

Se aplica al pintar, en memoria. No reescribe data/*.json.

Un titular se considera roto solo si cumple una señal mecánica:
- empieza por una preposición o una conjunción («POR EL QUE…», «PARA…»);
- empieza por una cola «X Y DE …» («INDUSTRIA Y DE FOMENTO EMPRESARIAL»);
- repite la preposición «DE DE»;
- lleva un relativo «por el/la que» sin antecedente: al principio, detrás
  de otra preposición, de dos puntos o de un verbo, o sin el tipo de norma
  del mismo género delante (decreto, acuerdo… / ley, orden, resolución…).

El sustituto es el título oficial completo del BOE, tal como lo publica,
con mayúsculas y minúsculas. No se inventa texto y no se usa ningún modelo.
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


def es_mixto(texto) -> bool:
    return isinstance(texto, str) and bool(texto.strip()) and not texto.isupper()


def titulo_desde_oficial(oficial: str) -> str:
    """El título oficial completo, sin convertir ni quitar nada."""
    return oficial if es_mixto(oficial) else ""


def titular_visible(headline: str, oficial: str) -> str:
    """El titular tal cual, o el título oficial completo si es un fragmento."""
    if not motivo_fragmento(headline):
        return headline
    return titulo_desde_oficial(oficial) or headline


def clase_tamano(titular: str) -> str:
    n = len(titular)
    if n <= 140:
        return "titular-normal"
    if n <= 300:
        return "titular-medio"
    return "titular-extenso"


def _igual(a: str, b: str) -> bool:
    return isinstance(a, str) and " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def alternativa_mixta(story: dict, oficial: str):
    """Otra copia oficial en mayúscula y minúscula dentro de la misma pieza."""
    for campo in ("titulo_oficial", "standfirst"):
        valor = story.get(campo)
        if es_mixto(valor) and _igual(valor, oficial):
            return valor
    return ""


_FECHA_TITULAR = re.compile(
    r"\b(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|"
    r"setiembre|octubre|noviembre|diciembre)\b"
    r"|\b\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})\b(?![.,]\d)"
    r"|\b\d{4}-\d{2}-\d{2}\b"
    r"|(?<![\d.,])(?:19|20)\d{2}(?!\d|[.,]\d|\s*(?:€|euros?\b))",
    re.I)


def contiene_fecha_o_anio(headline: str) -> bool:
    return bool(_FECHA_TITULAR.search(headline or ""))


def vigencia_con_fecha(s: dict) -> bool:
    return bool(s.get("_vigencia_motivo")) and contiene_fecha_o_anio(s.get("headline") or "")


def corregir_dias(dias: list[dict], titulo_oficial, buscar=None, candidatos=None) -> int:
    """Sustituye en memoria los titulares fragmento de las normas."""
    cambiados = 0
    vistos: set[int] = set()
    piezas = [
        s
        for dia in dias
        for s in ((dia.get("boe") or {}).get("stories") or [])
    ]
    for s in piezas:
        if id(s) in vistos:
            continue
        vistos.add(id(s))
        if "headline_fragmento" in s:
            continue
        actual = s.get("headline") or ""
        if candidatos is not None:
            if not candidatos(s):
                continue
        elif not motivo_fragmento(actual):
            continue
        oficial = titulo_oficial(s) or ""
        if not oficial:
            continue
        nuevo = titulo_desde_oficial(oficial)
        if not nuevo:
            candidatos = [s] + [
                o for o in piezas
                if o is not s and s.get("ref") and o.get("ref") == s.get("ref")
            ]
            for o in candidatos:
                nuevo = alternativa_mixta(o, oficial)
                if nuevo:
                    break
        if not nuevo and buscar:
            candidato = buscar(s, oficial)
            if es_mixto(candidato):
                nuevo = candidato
        if nuevo and nuevo != actual:
            s["headline_fragmento"] = actual
            s["headline"] = nuevo
            cambiados += 1
    return cambiados
