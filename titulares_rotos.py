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
_LIMITE = 180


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


def titulo_desde_oficial(oficial: str) -> str:
    """Título oficial, o un recorte en un límite natural, en mayúsculas.

    Si el título no cabe en 180 caracteres, se corta en el último límite
    natural anterior (coma, «por el/la que», «de» + fecha) y, como queda
    incompleto, se cierra con «…». El título entero sigue en la ficha.
    """
    t = " ".join((oficial or "").split()).strip().rstrip(".")
    if not t:
        return ""
    if len(t) <= _LIMITE:
        return t.upper()
    # El «…» cuenta dentro de los 180.
    hueco = _LIMITE - 1
    cortes = _cortes_naturales(t, hueco)
    if cortes:
        pref = t[:max(cortes)].rstrip(" ,;:")
    else:
        pref = t[:hueco].rsplit(" ", 1)[0].rstrip(" ,;:")
        while pref and _COLGANTE.search(pref):
            pref = pref.rsplit(" ", 1)[0].rstrip(" ,;:")
    return pref.upper() + "…"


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
