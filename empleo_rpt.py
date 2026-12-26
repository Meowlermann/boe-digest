"""PR-E5: sueldo oficial inline en fichas estatales (Hacienda 2026 + RPT AGE + IV Convenio Único).

100 % determinista, sin red, sin LLM, sin estimar ni una cifra:
- Para toda ficha estatal con subgrupo EBEP verificado (A1, A2, B, C1, C2):
  horquilla bruta anual oficial de Hacienda 2026 (base + complemento de destino,
  14 pagas, sin trienios) + enlace a /empleo/sueldos-funcionarios.html#grupo-xx.
- Para la lista cerrada de 9 cuerpos exclusivos con código propio en la RPT AGE
  (curated/rpt_cuerpos_age.json, Portal de Transparencia, vigencia 01-10-2026):
  horquilla anual bruta oficial (base + destino + complemento específico RPT,
  sin trienios) en los puestos de nivel más bajo reservados a ese cuerpo.
  Carrera Diplomática (0001-01): solo puestos en España.
  Nunca se atribuye específico a cuerpos generales (EX11, grupos dobles) ni a
  Policía Nacional, Guardia Civil o Fuerzas Armadas.
- Para personal laboral estatal del IV Convenio Único con grupo profesional
  verificable en el título (M3, M2, M1, E2, E1): solo la retribución básica
  anual oficial de Hacienda 2026 (14 pagas, RDL 14/2025, +1,5 %), aclarando
  que faltan los complementos de puesto.
"""

from __future__ import annotations

import json
import pathlib
import re
from decimal import Decimal

import empleo_campos
import empleo_grupos
import empleo_sueldos

RUTA_RPT = pathlib.Path(__file__).resolve().parent / "curated" / "rpt_cuerpos_age.json"

# Lista cerrada de los 9 cuerpos exclusivos verificados en la RPT AGE.
# Orden y patrones comprobados uno a uno; solo se aplican a familia == "estado"
# y solo cuando casa exactamente UN cuerpo.
PATRONES_RPT = (
    ("0011-01", r"cuerpo superior de inspectores de hacienda del estado"),
    ("0014-01", r"cuerpo tecnico de hacienda\b"),
    ("0001-01", r"\bcarrera diplomatica\b"),
    ("0902-02", r"cuerpo superior de tecnicos de instituciones penitenciarias"),
    ("0913-01", r"cuerpo especial de instituciones penitenciarias"),
    ("0921-01", r"cuerpo de ayudantes de instituciones penitenciarias"),
    ("0903-01", r"cuerpo de abogados del estado"),
    ("1502-01", r"cuerpo superior de inspectores de trabajo y seguridad social"),
    ("0012-01", r"cuerpo superior de interventores y auditores del estado"),
)

# Retribuciones básicas oficiales 2026 (14 pagas) del personal laboral encuadrado
# en el IV Convenio Único de la AGE (Hacienda, RDL 14/2025, +1,5 %).
CONVENIO_UNICO_FUENTE = {
    "anio": 2026,
    "tabla": "Retribuciones básicas del personal laboral Convenio Único 2026 (RDL 14/2025, +1,5 %)",
    "url": ("https://www.sepg.pap.hacienda.gob.es/sitios/sepg/es-ES/CostesPersonal/"
            "EstadisticasInformes/Documents/A%c3%91O%202026/Retribuciones%20b%c3%a1sicas%20del%20"
            "personal%20laboral%20Convenio%20%c3%9anico%202026.%20%281%2c5%29.pdf"),
    "pagina": ("https://www.sepg.pap.hacienda.gob.es/sitios/sepg/es-ES/CostesPersonal/"
               "EstadisticasInformes/Paginas/RetribucionesPersonalLaboral.aspx"),
}
CONVENIO_UNICO_ORDEN = ("M3", "M2", "M1", "E2", "E1")
CONVENIO_UNICO_2026 = {
    "M3": "33941.46",
    "M2": "28178.78",
    "M1": "22274.14",
    "E2": "19269.04",
    "E1": "18738.44",
}

RE_IV_CONVENIO = re.compile(r"\biv\s+convenio\s+(?:colectivo\s+)?unico\b")
RE_GRUPO_PROF = re.compile(r"\bgrupos?\s+profesionales?\b")
RE_COD_LABORAL = re.compile(r"\b(M3|M2|M1|E2|E1)\b")


_cache_rpt: dict | None = None


def datos_rpt() -> dict:
    """Carga el JSON estático de los 9 cuerpos exclusivos de la RPT AGE."""
    global _cache_rpt
    if _cache_rpt is None:
        _cache_rpt = json.loads(RUTA_RPT.read_text(encoding="utf-8"))
    return _cache_rpt


def _d(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"))


def _nb(s: str) -> str:
    return s.replace(" €", "\u00a0€")


def _rango(a: str, b: str) -> str:
    return _nb(a) if a == b else f"{_nb(a)} – {_nb(b)}"


def _rango_de_a(a: str, b: str) -> str:
    return _nb(a) if a == b else f"de {_nb(a)} a {_nb(b)}"


def _entero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def cuerpo_rpt(reg: dict) -> dict | None:
    """Devuelve el registro de la RPT AGE si la ficha estatal casa en exclusiva
    con uno de los 9 cuerpos cerrados; None en caso contrario."""
    if empleo_campos.familia(reg) != "estado":
        return None
    p = empleo_campos.plano(reg.get("titulo") or "")
    matches = [cod for cod, pat in PATRONES_RPT if re.search(pat, p)]
    if len(matches) != 1:
        return None
    cod = matches[0]
    info = datos_rpt()["cuerpos"].get(cod)
    if not info:
        return None
    # Comprueba coherencia de grupo: tanto grupos_de() como el grupo explícito
    # del título/campos deben coincidir con el subgrupo del cuerpo en la RPT.
    gs_titulo = empleo_sueldos.grupos_de_ficha(empleo_campos.activos(reg).get("grupo"))
    if gs_titulo and gs_titulo != [info["subgrupo"]]:
        return None
    gs = empleo_grupos.grupos_de(reg)
    if gs != [info["subgrupo"]]:
        return None
    return info


def resumen_rpt(reg: dict) -> dict | None:
    """Calcula la horquilla anual bruta oficial (base + destino + CE RPT, sin
    trienios) en el nivel más bajo reservado al cuerpo en la RPT AGE."""
    info = cuerpo_rpt(reg)
    if not info:
        return None
    subg = info["subgrupo"]
    nivel = int(info["nivel_min"])
    base = _d(empleo_sueldos.GRUPOS[subg]["anual"])
    dest = _d(empleo_sueldos.DESTINO_ANUAL[nivel])
    ce_min = _d(info["ce_min"])
    ce_max = _d(info["ce_max"])
    tot_min = base + dest + ce_min
    tot_max = base + dest + ce_max
    meta = datos_rpt()
    return {
        **info,
        "vigencia": meta["vigencia"],
        "fuente_url": meta["fuente"]["url_pagina"],
        "base": base,
        "destino": dest,
        "ce_min_d": ce_min,
        "ce_max_d": ce_max,
        "total_min": tot_min,
        "total_max": tot_max,
        "ce_min_txt": empleo_sueldos.euros(ce_min),
        "ce_max_txt": empleo_sueldos.euros(ce_max),
        "total_min_txt": empleo_sueldos.euros(tot_min),
        "total_max_txt": empleo_sueldos.euros(tot_max),
    }


def comprobar_rpt() -> list[str]:
    """Comprueba integridad del JSON estático de la RPT AGE."""
    errores = []
    meta = datos_rpt()
    cuerpos = meta.get("cuerpos") or {}
    esperados = {c for c, _ in PATRONES_RPT}
    if set(cuerpos) != esperados:
        errores.append(f"cuerpos RPT distintos: {sorted(cuerpos)} != {sorted(esperados)}")
    for cod, info in cuerpos.items():
        if info.get("subgrupo") not in empleo_sueldos.GRUPOS:
            errores.append(f"{cod}: subgrupo desconocido {info.get('subgrupo')}")
        if int(info.get("nivel_min", 0)) not in empleo_sueldos.DESTINO_ANUAL:
            errores.append(f"{cod}: nivel_min fuera de tabla {info.get('nivel_min')}")
        if _d(info["ce_min"]) > _d(info["ce_max"]):
            errores.append(f"{cod}: ce_min > ce_max")
        if int(info.get("puestos_nivel_min", 0)) <= 0:
            errores.append(f"{cod}: puestos_nivel_min <= 0")
    if not cuerpos.get("0001-01", {}).get("solo_espana"):
        errores.append("0001-01: Carrera Diplomática debe filtrar solo puestos en España")
    return errores


def convenio_unico_grupos(reg: dict) -> list[str]:
    """Grupos profesionales verificables (M3–E1) si la ficha estatal cita
    expresamente el IV Convenio Único y nombra grupos profesionales concretos."""
    if empleo_campos.familia(reg) != "estado":
        return []
    titulo = reg.get("titulo") or ""
    p = empleo_campos.plano(titulo)
    if not RE_IV_CONVENIO.search(p):
        return []
    if not RE_GRUPO_PROF.search(p):
        return []
    encontrados = {m.upper() for m in RE_COD_LABORAL.findall(titulo)}
    return [g for g in CONVENIO_UNICO_ORDEN if g in encontrados]


def bloque_sueldo_ficha(reg: dict, esc, attr) -> str:
    """Bloque HTML discreto con el sueldo oficial inline para fichas estatales.

    Devuelve "" si la ficha no es estatal o no tiene subgrupo ni IV Convenio
    Único verificables. Sin tarjetas, sin subrayados, sin cifras estimadas.
    """
    if empleo_campos.familia(reg) != "estado":
        return ""

    grupos = [g for g in empleo_grupos.grupos_de(reg) if g in ("A1", "A2", "B", "C1", "C2")]
    if grupos:
        items = []
        for g in grupos:
            r = empleo_sueldos.resumen_grupo(g)
            if not r:
                continue
            href = empleo_sueldos.url_sueldos_grupo(g)[len("/empleo/"):]
            etq = "Grupo B" if g == "B" else f"Subgrupo {g}"
            rango = _rango(r["total_min_txt"], r["total_max_txt"])
            items.append(
                f'<p class="em-ficha-sueldo-linea">'
                f'<b>{esc(etq)}:</b> {rango} brutos al año '
                f'(sueldo base + complemento de destino, niveles {r["nivel_min"]} a {r["nivel_max"]}, '
                f'14 pagas, sin trienios). '
                f'<a href="{attr(href)}">Ver desglose oficial {esc(g)} →</a></p>'
            )
        rpt_html = ""
        rpt = resumen_rpt(reg)
        if rpt:
            ambito_txt = " en España" if rpt["solo_espana"] else ""
            nota_ext = (
                f' (se muestran solo los {_entero(rpt["puestos_ambito"])} puestos en España de los '
                f'{_entero(rpt["puestos_total"])} del cuerpo; los puestos en el extranjero llevan '
                f'indemnización por residencia que no figura en la RPT)'
                if rpt["solo_espana"] else ""
            )
            if rpt["total_min"] == rpt["total_max"]:
                tot_txt = f'es de <b>{_nb(rpt["total_min_txt"])}</b>'
                ce_txt = f'complemento específico de {_nb(rpt["ce_min_txt"])}'
            else:
                tot_txt = f'va <b>{_rango_de_a(rpt["total_min_txt"], rpt["total_max_txt"])}</b>'
                ce_txt = f'complemento específico {_rango_de_a(rpt["ce_min_txt"], rpt["ce_max_txt"])}'
            pl_puestos = "puesto" if rpt["puestos_nivel_min"] == 1 else "puestos"
            rpt_html = (
                f'<p class="em-ficha-sueldo-rpt">'
                f'<b>Con complemento específico (RPT AGE):</b> en los puestos de nivel más bajo '
                f'reservados a este cuerpo{ambito_txt} en la Relación de Puestos de Trabajo de la AGE '
                f'(nivel {rpt["nivel_min"]}, {_entero(rpt["puestos_nivel_min"])} {pl_puestos}), '
                f'el total anual bruto oficial (base + destino + específico, sin trienios) {tot_txt} '
                f'({ce_txt}){nota_ext}. '
                f'<span class="em-ficha-sueldo-fuente">Fuentes: tablas oficiales de Hacienda '
                f'{empleo_sueldos.FUENTE["anio"]} (RDL 14/2025) y RPT de la AGE '
                f'(Portal de Transparencia, vigencia {esc(rpt["vigencia"])}).</span></p>'
            )
            nota = (
                'El sueldo base + destino procede de las tablas oficiales de Hacienda 2026 (RDL 14/2025) '
                'y no incluye el complemento específico de cada puesto. La cifra con específico refleja '
                'los puestos de nivel más bajo observados en la RPT AGE, sin trienios ni productividad '
                'ni puestos de mayor nivel.'
            )
        else:
            nota = (
                'Corresponde solo al sueldo base y al complemento de destino de las tablas oficiales '
                'de Hacienda 2026 (RDL 14/2025). Falta el complemento específico de cada puesto, '
                'los trienios y otros complementos.'
            )
        return (
            '<section class="em-ficha-sueldo-bloque" aria-labelledby="em-ficha-sueldo-t">'
            '<h2 id="em-ficha-sueldo-t">Sueldo oficial (Hacienda 2026)</h2>'
            + "".join(items)
            + rpt_html
            + f'<p class="aside-note">{esc(nota)}</p>'
            '</section>'
        )

    lab = convenio_unico_grupos(reg)
    if lab:
        partes = [f'<b>{esc(g)}:</b> {_nb(empleo_sueldos.euros(CONVENIO_UNICO_2026[g]))}' for g in lab]
        return (
            '<section class="em-ficha-sueldo-bloque" aria-labelledby="em-ficha-sueldo-t">'
            '<h2 id="em-ficha-sueldo-t">Retribución básica oficial (IV Convenio Único, 2026)</h2>'
            f'<p class="em-ficha-sueldo-linea">{" · ".join(partes)} brutos al año (14 pagas).</p>'
            '<p class="aside-note">Corresponde solo a las retribuciones básicas de las tablas oficiales '
            'de Hacienda 2026 (RDL 14/2025) para el personal laboral del IV Convenio Único de la AGE. '
            'Faltan los complementos de cada puesto y la antigüedad (trienios).</p>'
            '</section>'
        )

    return ""
