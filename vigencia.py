"""Vigencia visible de las normas. Solo fechas literales del BOE."""
from __future__ import annotations

import datetime as dt
import functools
import json
import pathlib
import re

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre")
_MES = {m: i + 1 for i, m in enumerate(MESES)}
_MES["setiembre"] = 9
F = r"(\d{1,2}\s+de\s+(?:" + "|".join(_MES) + r")\s+de\s+\d{4})"
H = r"(?:las?\s+[\d:.]+\s*horas\s+del\s+d[íi]a\s+|el\s+(?:d[íi]a\s+)?)?"
FIN = re.compile(r"\bhasta\s+" + H + F, re.I)

# Dos fechas unidas en la misma expresión del BOE.
PAR = re.compile(
    r"\b(?:desde|del|entre|per[ií]odo)\s+" + H + F
    + r"\s*(?:,\s*|\s+y\s+(?:con\s+)?(?:vigencia\s+)?(?:hasta\s+)?|"
      r"\s+y\s+el\s+|\s+hasta\s+|\s+al\s+)"
    + H + F, re.I)

# Declaraciones explícitas de vigencia o prórroga que permiten corregir
# una extracción anterior sin elegir entre fechas sueltas.
CORRECCION_PAR = re.compile(
    r"\b(?:(?:se\s+prorroga|acuerdan\s+prorrogar|acuerda\s+prorrogar|"
    r"estar[áa]n?\s+en\s+vigor|entrar[áa]n?\s+en\s+vigor|tendr[áa]n?\s+vigencia|"
    r"surtir[áa]\s+efectos|tendr[áa]\s+efectos))"
    r"\s+desde\s+" + H + F + r"\s+(?:y\s+)?hasta\s+" + H + F, re.I)
CORRECCION_FIN = re.compile(
    r"\b(?:tendr[áa]\s+vigencia|su\s+vigencia\s+se\s+extender[áa]|"
    r"la\s+vigencia\s+se\s+extender[áa]|estar[áa]\s+en\s+vigor|"
    r"se\s+prorroga|acuerdan\s+prorrogar)"
    r"\s+hasta\s+" + H + F, re.I)
CORRECCION_FINAL = re.compile(
    r"\bvigencia\s+de\s+(?:este|el)\s+convenio\s+ser[áa]\s+de\s+"
    r"[^.;]{1,40}?finalizando,\s+por\s+tanto,\s+el\s+" + F, re.I)

HISTORICO = pathlib.Path(__file__).resolve().parent / "curated" / "vigencia_boe.json"


def limpio(t: str) -> str:
    return " ".join((t or "").split())


def fecha(t) -> dt.date | None:
    if not isinstance(t, str):
        return None
    m = re.fullmatch(F, limpio(t), re.I)
    if not m:
        return None
    dia, _, mes, _, anio = re.split(r"\s+", m.group(1).lower())
    try:
        return dt.date(int(anio), _MES[mes], int(dia))
    except (KeyError, ValueError):
        return None


def iso(t: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(t)
    except (TypeError, ValueError):
        return None


def pares(texto: str) -> set[tuple]:
    out = set()
    for m in PAR.finditer(limpio(texto)):
        a, z = fecha(m.group(1)), fecha(m.group(2))
        # «entre X y Y» y «del X al Y» son parejas; comprobar solo que el
        # enlace contenga un conector válido no basta para «desde X y Y».
        expresion = m.group(0).lower()
        medio = re.search(re.escape(m.group(1).lower()) + r"(.*)" + re.escape(m.group(2).lower()), expresion)
        conector = medio.group(1) if medio else ""
        if "hasta" in conector or re.search(r"\bal\b", conector) or (
            expresion.startswith("entre") and re.search(r"\by\b", conector)
        ):
            out.add((a, z))
    return out


def cronologia(d: dict, publicacion: str = "") -> str:
    final = fecha(d.get("hasta"))
    if final is None:
        return "fecha final ilegible"
    if d.get("desde"):
        inicio = fecha(d.get("desde"))
        if inicio is None:
            return "fecha inicial ilegible"
        if final < inicio:
            return "final anterior al inicio"
    elif publicacion:
        pub = iso(publicacion)
        if pub and final < pub:
            return "final anterior a la publicación"
    return ""


def ambigua(d: dict, texto: str, completo: bool = False) -> bool:
    texto = limpio(texto)
    final = fecha(d.get("hasta"))
    if d.get("desde"):
        inicio = fecha(d.get("desde"))
        if (inicio, final) in pares(texto):
            return False
        if completo:
            return True
        # El fragmento guardado no siempre contiene la frase original. Solo
        # se marca como ambiguo si contiene ambas fechas y no las relaciona.
        fechas = {fecha(m.group(1)) for m in re.finditer(F, texto, re.I)}
        return inicio in fechas and final in fechas
    finales = {fecha(m.group(1)) for m in FIN.finditer(texto)}
    return len(finales) > 1


def alternativa(textos: list[str], publicacion: str) -> dict:
    candidatos = {}
    for texto in textos:
        texto = limpio(texto)
        for m in CORRECCION_PAR.finditer(texto):
            c = {"desde": limpio(m.group(1)), "hasta": limpio(m.group(2))}
            if not cronologia(c, publicacion) and not (
                publicacion and fecha(c["hasta"]) < iso(publicacion)
            ):
                candidatos[(fecha(c["desde"]), fecha(c["hasta"]))] = c
        for patron in (CORRECCION_FIN, CORRECCION_FINAL):
            for m in patron.finditer(texto):
                c = {"hasta": limpio(m.group(1))}
                if not cronologia(c, publicacion):
                    candidatos[(None, fecha(c["hasta"]))] = c
    # Si un intervalo completo y una fecha final aislada terminan el mismo día,
    # se prefiere el intervalo completo solo si no hay otros intervalos.
    if len(candidatos) > 1:
        finales = {k[1] for k in candidatos}
        completos = [k for k in candidatos if k[0] is not None]
        if len(finales) == 1 and len(completos) == 1:
            return candidatos[completos[0]]
        return {}
    return next(iter(candidatos.values()), {})


@functools.lru_cache(maxsize=1)
def historico() -> dict:
    try:
        return json.loads(HISTORICO.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def resolver(d: dict, publicacion: str = "", textos: list[str] | None = None,
             completo: bool = False, fuente: dict | None = None) -> tuple[dict, str]:
    """Devuelve los datos para mostrar y el motivo: '', 'corregida' o la causa
    por la que se oculta. No modifica el diccionario recibido."""
    resultado = dict(d or {})
    if not resultado.get("hasta"):
        return resultado, ""
    textos = [t for t in (textos or []) if t]
    fuente = fuente or {}
    motivo = cronologia(resultado, publicacion)
    if not motivo:
        if fuente.get("ambigua"):
            motivo = "extracción ambigua"
        elif textos and ambigua(resultado, "\n".join(textos), completo=completo and len(textos) == 1):
            motivo = "extracción ambigua"
    if not motivo:
        return resultado, ""

    otras = list(textos)
    otras.extend(fuente.get("extractos") or [])
    nueva = alternativa(otras, publicacion)
    if nueva and nueva.get("hasta") == d.get("hasta") and nueva.get("desde") == d.get("desde"):
        return dict(d), ""
    resultado.pop("desde", None)
    resultado.pop("hasta", None)
    if nueva:
        resultado.update(nueva)
        return resultado, "corregida"
    return resultado, motivo


def resolver_pieza(s: dict, publicacion: str) -> tuple[dict, str]:
    d = s.get("datos") or {}
    if not d.get("hasta"):
        return d, ""
    textos = []
    if s.get("materia"):
        textos.append(s["materia"])
    for p in s.get("body") or []:
        if isinstance(p, str) and not p.startswith("Datos clave:"):
            textos.append(p)
    if s.get("titulo_oficial"):
        textos.append(s["titulo_oficial"])
    fuente = historico().get(s.get("ref") or "", {})
    # La evidencia histórica solo vale para los mismos datos revisados.
    if fuente and (fuente.get("desde") != d.get("desde") or fuente.get("hasta") != d.get("hasta")):
        fuente = {}
    if fuente.get("explícita"):
        motivo = cronologia(d, publicacion)
        if not motivo:
            return dict(d), ""
    return resolver(d, publicacion, textos, fuente=fuente)


def cuerpo(body: list | None, antes: dict, despues: dict) -> list:
    """Actualiza solo el dato generado «Datos clave». Las citas literales de la
    norma se conservan."""
    salida = []
    for p in body or []:
        if not isinstance(p, str) or not p.startswith("Datos clave:"):
            salida.append(p)
            continue
        contenido = p[len("Datos clave:"):].strip()
        termina = contenido.endswith(".")
        if termina:
            contenido = contenido[:-1]
        partes = contenido.split("; ")
        if antes.get("desde") and antes.get("hasta"):
            viejo = f"en vigor del {antes['desde']} al {antes['hasta']}"
        elif antes.get("hasta"):
            viejo = f"con efecto hasta el {antes['hasta']}"
        else:
            salida.append(p)
            continue
        if not partes or partes[0] != viejo:
            salida.append(p)
            continue
        partes.pop(0)
        if despues.get("desde") and despues.get("hasta"):
            partes.insert(0, f"en vigor del {despues['desde']} al {despues['hasta']}")
        elif despues.get("hasta"):
            partes.insert(0, f"con efecto hasta el {despues['hasta']}")
        if partes:
            salida.append("Datos clave: " + "; ".join(partes) + ("." if termina else ""))
    return salida
