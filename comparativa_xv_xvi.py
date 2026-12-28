"""Comparativa de escaños del Congreso entre la XV y la XVI Legislatura.

XV: curated/censo_xv.json, los 350 diputados del Congreso al disolverse las
Cortes (campo «partido»: la formación por la que salió elegido cada uno).
XVI: curated/resultados_29n.json, la proclamación de la Junta Electoral Central.
Sin esta última copia válida no se pinta nada.

Emparejamiento: se toma la sigla final entre paréntesis del BOE (o el nombre
entero si no la hay) y se normalizan Unicode (NFKC), espacios y mayúsculas.
Solo se aplican las equivalencias cerradas de EQUIVALENCIAS, comprobadas contra
la proclamación de la JEC de 2023 (BOE-A-2023-18907): con ellas, las 52
circunscripciones del censo de la XV coinciden con aquella proclamación. No se
deducen fusiones, escisiones ni sucesiones: una sigla distinta es otra fila.
"""
from __future__ import annotations

import html
import json
import pathlib
import unicodedata

import resultados_29n as rs

RAIZ = pathlib.Path(__file__).resolve().parent
CENSO_XV = RAIZ / "curated" / "censo_xv.json"
ANCLA = "comparativa-xv-xvi"
JEC_2023 = "BOE-A-2023-18907"

# Denominación del Congreso (y variantes de la proclamación) → sigla con la que
# la JEC publicó los escaños de 2023. El PSC se publica aparte del PSOE.
EQUIVALENCIAS = {
    "PsdeG-PSOE": "PSOE",
    "PSE-EE (PSOE)": "PSOE",
    "PSIB-PSOE": "PSOE",
    "PSN-PSOE": "PSOE",
    "PSC-PSOE": "PSC",
    "JxCAT-JUNTS": "JUNTS",
}


def esc(t) -> str:
    return html.escape(str(t if t is not None else ""), quote=True)


def normalizar(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(t or "")).split()).casefold()


_ALIAS = {normalizar(k): v for k, v in EQUIVALENCIAS.items()}


def canonica(t: str) -> str:
    t = " ".join(str(t or "").split())
    return _ALIAS.get(normalizar(t), t)


def clave(t: str) -> str:
    return normalizar(canonica(t))


def entero(t) -> int:
    return int(str(t if t not in (None, "") else "0").replace(".", ""))


def diferencia(xv: int, xvi: int) -> str:
    d = xvi - xv
    return f"+{d}" if d > 0 else (f"−{-d}" if d < 0 else "=")


def cargar_xv(ruta: pathlib.Path | None = None) -> dict | None:
    """{circunscripción del Congreso: [diputados]} del censo fijo de la XV."""
    try:
        d = json.loads((ruta or CENSO_XV).read_text(encoding="utf-8"))
        censo = d["censo"]
        out: dict = {}
        for f in censo.values():
            if not f.get("circunscripcion") or not f.get("partido"):
                return None
            out.setdefault(f["circunscripcion"], []).append(f["partido"])
        return out or None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def comparar(xv: dict, resultados: dict, circs: list) -> dict:
    """Filas de las circunscripciones dadas (nombres del real decreto), todas
    presentes en la proclamación. Solo partidos con algún escaño en XV o XVI."""
    import elecciones as el

    filas: dict = {}
    usadas: dict = {}

    def fila(nombre):
        k = clave(nombre)
        if k not in filas:
            filas[k] = {"clave": k, "partido": canonica(nombre), "xv": 0, "xvi": 0,
                        "_xv": [], "_xvi": []}
        return filas[k]

    for c in circs:
        for p in xv.get(el.circ_congreso(c), []):
            f = fila(p)
            f["xv"] += 1
            f["_xv"].append(p)
            if normalizar(p) in _ALIAS:
                usadas[p] = canonica(p)
        for k in resultados["circunscripciones"][c].get("candidaturas") or []:
            n = entero(rs.escanos(k))
            if n <= 0:
                continue
            s = rs.sigla(k["nombre"])
            f = fila(s)
            f["xvi"] += n
            f["_xvi"].append(s)
            if normalizar(s) in _ALIAS:
                usadas[s] = canonica(s)

    out = []
    for f in filas.values():
        if f["_xvi"]:
            # La sigla de la XVI, tal como la escribe el BOE, salvo que sea una
            # de las variantes de la lista cerrada.
            s = f["_xvi"][0]
            f["partido"] = canonica(s) if normalizar(s) in _ALIAS else s
        elif f["_xv"] and all(normalizar(p) not in _ALIAS for p in f["_xv"]):
            f["partido"] = f["_xv"][0]
        out.append({"partido": f["partido"], "xv": f["xv"], "xvi": f["xvi"],
                    "dif": diferencia(f["xv"], f["xvi"]), "clave": f["clave"]})
    out.sort(key=lambda f: (-f["xvi"], -f["xv"], f["clave"], f["partido"]))
    return {"filas": out, "xv": sum(f["xv"] for f in out), "xvi": sum(f["xvi"] for f in out),
            "equivalencias": sorted(usadas.items(), key=lambda x: (normalizar(x[1]), normalizar(x[0])))}


def _cabecera(primera: str) -> str:
    return (f'<thead><tr><th scope="col">{esc(primera)}</th><th scope="col">XV</th>'
            f'<th scope="col">XVI</th><th scope="col">Dif.</th></tr></thead>')


def _celdas(xv: int, xvi: int) -> str:
    return f'<td>{xv}</td><td>{xvi}</td><td>{diferencia(xv, xvi)}</td>'


def tabla(c: dict, caption: str) -> str:
    tr = []
    for f in c["filas"]:
        nota = ""
        if f["xv"] == 0:
            nota = '<span class="cmp-detalle">Solo con escaños en la XVI</span>'
        elif f["xvi"] == 0:
            nota = '<span class="cmp-detalle">Solo con escaños en la XV</span>'
        tr.append(f'<tr><th scope="row">{esc(f["partido"])}{nota}</th>{_celdas(f["xv"], f["xvi"])}</tr>')
    return (f'<div class="cmp-tabla"><table><caption>{esc(caption)}</caption>{_cabecera("Partido")}'
            f'<tbody>{"".join(tr)}</tbody>'
            f'<tfoot><tr><th scope="row">Total</th>{_celdas(c["xv"], c["xvi"])}</tr></tfoot></table></div>')


def _notas(c: dict, resultados: dict, xv_fecha: str = "") -> str:
    f = resultados["fuente"]
    eq = ""
    if c["equivalencias"]:
        pares = "; ".join(f"{esc(a)} → {esc(b)}" for a, b in c["equivalencias"])
        eq = (f' Equivalencias entre las denominaciones del Congreso y las siglas de la JEC: {pares} '
              f'(<a href="{rs.url_boe(JEC_2023)}">proclamación de la JEC de 2023</a>).')
    return (
        '<p class="cmp-nota">Dif.: escaños de la XVI menos escaños de la XV; «=» indica que no cambian. '
        'Solo aparecen los partidos con escaños en alguna de las dos legislaturas. '
        'Se comparan las siglas sin distinguir mayúsculas ni espacios repetidos; las siglas distintas '
        f'se muestran por separado.{eq}</p>'
        f'<p class="cmp-nota cmp-fuente">Fuentes: XV, datos abiertos del Congreso de los Diputados'
        f'{esc(xv_fecha)} (formación por la que salió elegido cada diputado); XVI, '
        f'<a href="{esc(rs.url_boe(f["id"]))}">{esc(f.get("titulo") or f["id"])}</a> '
        f'({esc(f["literal"])}).</p>')


def fecha_xv() -> str:
    """Fecha del censo fijo, tal como está guardada, en formato día/mes/año."""
    try:
        fecha = str(json.loads(CENSO_XV.read_text(encoding="utf-8")).get("fecha") or "")
        a, m, d = fecha.split("-")
        if len(a) == 4 and a.isdigit() and m.isdigit() and d.isdigit():
            return f" del {d}/{m}/{a}"
    except (OSError, ValueError, AttributeError):
        pass
    return ""


def provincia_html(resultados: dict | None, circ: str, nombre: str, xv: dict | None,
                   fecha: str | None = None) -> str:
    if not xv or not rs.hay_bloque(resultados, circ):
        return ""
    import elecciones as el
    if not xv.get(el.circ_congreso(circ)):
        return ""
    c = comparar(xv, resultados, [circ])
    cambio = ""
    if c["xv"] != c["xvi"]:
        cambio = (f'<p class="cmp-cambio"><b>Cambió el número de escaños:</b> {esc(nombre)} tenía '
                  f'{c["xv"]} {"escaño" if c["xv"] == 1 else "escaños"} en la XV Legislatura y tiene '
                  f'{c["xvi"]} {"escaño" if c["xvi"] == 1 else "escaños"} en la XVI '
                  f'({diferencia(c["xv"], c["xvi"])}).</p>')
    return (f'<section class="cmp" id="{ANCLA}" aria-labelledby="cmp-tit">'
            f'<h2 id="cmp-tit">Escaños de la XV y de la XVI Legislatura</h2>'
            f'<p class="cmp-intro">Diputados por {esc(nombre)} en la XV Legislatura y diputados '
            f'proclamados electos para la XVI Legislatura.</p>'
            + cambio + tabla(c, f"Escaños por partido en {nombre}") + _notas(c, resultados, fecha_xv() if fecha is None else fecha)
            + "</section>")


def hub_html(resultados: dict | None, datos: dict, xv: dict | None, nombre, slug,
             fecha: str | None = None) -> str:
    if not resultados or not xv:
        return ""
    import elecciones as el
    todas = [c["circunscripcion"] for c in datos["circunscripciones"]]
    presentes = [c for c in todas if rs.hay_bloque(resultados, c) and xv.get(el.circ_congreso(c))]
    if not presentes:
        return ""
    c = comparar(xv, resultados, presentes)
    completo = len(presentes) == len(todas)
    if completo:
        intro = (f"Total de España: los escaños de las {len(todas)} circunscripciones en la XV Legislatura "
                 "y los diputados proclamados electos para la XVI Legislatura.")
        caption = "Escaños por partido en toda España"
    else:
        faltan = [nombre(el.circ_congreso(x)) for x in todas if x not in presentes]
        intro = (f"Comparativa parcial: suma de {len(presentes)} de las {len(todas)} circunscripciones, "
                 "las mismas en la XV y en la XVI. No es el total de España. Sin comparativa: "
                 + ", ".join(esc(x) for x in faltan) + ".")
        caption = "Escaños por partido en las circunscripciones disponibles"
    filas = []
    for circ in todas:
        cc = el.circ_congreso(circ)
        nm = esc(nombre(cc))
        if circ in presentes:
            a = len(xv[cc])
            b = entero(resultados["circunscripciones"][circ]["escanos"])
            filas.append(f'<tr><th scope="row"><a href="/{el.HUB}{esc(slug(cc))}.html#{ANCLA}">{nm}</a></th>'
                         f'{_celdas(a, b)}</tr>')
        else:
            a = len(xv.get(cc) or [])
            filas.append(f'<tr><th scope="row"><a href="/{el.HUB}{esc(slug(cc))}.html">{nm}</a>'
                         f'<span class="cmp-detalle">Sin comparativa en esta web</span></th>'
                         f'<td>{a if a else "—"}</td><td>—</td><td>—</td></tr>')
    desglose = (
        '<h3 id="cmp-circ">Comparativa por circunscripción</h3>'
        '<p class="cmp-intro">Total de escaños de cada circunscripción. Cada enlace lleva al reparto '
        'por partido de esa circunscripción.</p>'
        f'<div class="cmp-tabla"><table><caption>Total de escaños por circunscripción</caption>'
        f'{_cabecera("Circunscripción")}<tbody>{"".join(filas)}</tbody></table></div>')
    return (f'<section class="cmp" id="{ANCLA}" aria-labelledby="cmp-tit">'
            f'<h2 id="cmp-tit">Escaños de la XV y de la XVI Legislatura</h2>'
            f'<p class="cmp-intro">{intro}</p>'
            + tabla(c, caption) + _notas(c, resultados, fecha_xv() if fecha is None else fecha) + desglose + "</section>")
