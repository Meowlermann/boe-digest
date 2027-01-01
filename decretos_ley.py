"""Panel «Decretos-ley» de la portada (bloque «Las Cortes hoy»).

Qué ha pasado en el Congreso con cada real decreto-ley de 2026 desde el
14/2026 (el primero de «¿Quién votó qué en tu provincia?»).

Estado, por este orden de fuentes (nada se deduce):
1. La ficha del expediente en el Congreso: campo «Resultado tramitación» o, si
   no está, «Situación actual», y el órgano («Pleno» o «Diputación
   Permanente»).
2. Si no hay ficha, la resolución del Congreso publicada en el BOE que ordena
   publicar el acuerdo de convalidación o derogación (la frase de la parte
   dispositiva: quién «acordó convalidar» o «acordó derogar», o el título y las
   referencias oficiales del BOE). Se cita y enlaza.
3. Si no hay ni una ni otra: «Aún sin votación publicada».

La etiqueta en llano sale de una correspondencia fija (ETIQUETAS_EXPEDIENTE y
ETIQUETAS_RESOLUCION) desde el texto oficial; lo que no esté en ella se muestra
literal (y un test lo avisa). El texto oficial va debajo, como detalle.

Los datos salen de una copia fija, curated/decretos_ley.json, que genera
tools/generar_decretos_ley.py. Al pintar, sin red, se completa con los reales
decretos-ley nuevos y las resoluciones de convalidación o derogación que
traigan las ediciones del sitio (data/*.json), tanto en piezas como en
referencias oficiales del BOE.
"""
from __future__ import annotations

import legislatura  # estado único de legislatura (PR-U1)
import html
import json
import pathlib
import re

from congreso_datos import LEG_ROMANO

RAIZ = pathlib.Path(__file__).resolve().parent
DATOS = RAIZ / "curated" / "decretos_ley.json"
VISIBLES = 6
RE_NUM = re.compile(r"^Real Decreto-ley (\d+)/(\d{4})")
RE_BOE_ID = re.compile(r"BOE-A-\d{4}-\d+")
EXPTE_URL = ("https://www.congreso.es/es/busqueda-de-iniciativas?p_p_id=iniciativas&p_p_lifecycle=0"
             "&p_p_state=normal&p_p_mode=view&_iniciativas_mode=mostrarDetalle"
             f"&_iniciativas_legislatura={LEG_ROMANO}&_iniciativas_id={{expte}}")
BOE_URL = "https://www.boe.es/diario_boe/txt.php?id={id}"

# Resolución del BOE: título y frase de la parte dispositiva.
RE_RESOLUCION = re.compile(
    r"^Resolución de .+?, del Congreso de los Diputados, por la que se ordena la "
    r"publicación del Acuerdo de (convalidación|derogación|no convalidación) del (Real Decreto-ley \d+/\d{4})"
)
RE_ACUERDO = re.compile(
    r"((?:la Diputación Permanente del Congreso de los Diputados|el Congreso de los Diputados)"
    r", en su sesión del día de hoy, acordó (?:convalidar|derogar)) (el (Real Decreto-ley \d+/\d{4}))"
)
# En referencias posteriores del BOE, una derogación parlamentaria se formula
# como «SE DEROGA» con texto «por Resolución de ...» (a diferencia de una
# derogación parcial por otra ley o real decreto-ley).
RE_REF_RESOLUCION = re.compile(r"^\s*,?\s*por\s+Resoluci[oó]n\b", re.I)

# Correspondencia fija: (texto oficial del campo, órgano) -> etiqueta en llano.
ETIQUETAS_EXPEDIENTE = {
    ("Convalidado", "Pleno"): "Convalidado por el Pleno",
    ("Convalidado", "Diputación Permanente"): "Convalidado por la Diputación Permanente",
    ("Derogado", "Pleno"): "Derogado por el Pleno",
    ("Derogado", "Diputación Permanente"): "Derogado por la Diputación Permanente",
    ("Convalidado y tramitado como proyecto de ley", "Pleno"):
        "Convalidado por el Pleno y tramitado como proyecto de ley",
    ("Convalidado y tramitado como proyecto de ley", "Diputación Permanente"):
        "Convalidado por la Diputación Permanente y tramitado como proyecto de ley",
    ("Concluido - (Convalidado)", "Pleno"): "Convalidado por el Pleno",
    ("Concluido - (Convalidado)", "Diputación Permanente"): "Convalidado por la Diputación Permanente",
    ("Concluido - (Derogado)", "Pleno"): "Derogado por el Pleno",
    ("Concluido - (Derogado)", "Diputación Permanente"): "Derogado por la Diputación Permanente",
}
# Frase de la resolución del BOE -> etiqueta en llano.
ETIQUETAS_RESOLUCION = {
    "la Diputación Permanente del Congreso de los Diputados, en su sesión del día de hoy, acordó convalidar":
        "Convalidado por la Diputación Permanente",
    "la Diputación Permanente del Congreso de los Diputados, en su sesión del día de hoy, acordó derogar":
        "Derogado por la Diputación Permanente",
    "el Congreso de los Diputados, en su sesión del día de hoy, acordó convalidar": "Convalidado por el Congreso",
    "el Congreso de los Diputados, en su sesión del día de hoy, acordó derogar": "Derogado por el Congreso",
    "Acuerdo de convalidación": "Convalidado por el Congreso",
    "Acuerdo de derogación": "Derogado por el Congreso",
    "Acuerdo de no convalidación": "Derogado por el Congreso",
}
SIN_VOTACION = "Aún sin votación publicada"

# Desde PR-U1, el órgano que convalida sale del estado único de legislatura
# (legislatura.py): la Diputación Permanente solo con las Cortes disueltas;
# después, el Pleno del Congreso.
ENTRADILLA = legislatura.entradilla_decretos_ley()


def _esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def cargar(ruta: pathlib.Path = DATOS) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def clave(numero: str) -> tuple[int, int]:
    """«Real Decreto-ley 23/2026» -> (2026, 23), para ordenar."""
    m = RE_NUM.match(numero or "")
    return (int(m.group(2)), int(m.group(1))) if m else (0, 0)


def resolucion_de_texto(titulo: str, cuerpo: str) -> dict | None:
    """Del título y la parte dispositiva de una resolución del BOE: el RDL y la
    frase literal del acuerdo. None si no es una de esas resoluciones."""
    t = RE_RESOLUCION.match(" ".join((titulo or "").split()))
    a = RE_ACUERDO.search(" ".join((cuerpo or "").split()))
    if not t or not a or a.group(3) != t.group(2):
        return None
    return {"numero": t.group(2), "acuerdo": a.group(1), "objeto": a.group(2)}


def resolucion_de_titulo(titulo: str) -> dict | None:
    """Del título oficial de una resolución del BOE (sin cuerpo): el RDL y el
    tipo de acuerdo. None si el título no encaja."""
    t = RE_RESOLUCION.match(" ".join((titulo or "").split()))
    if not t:
        return None
    return {"numero": t.group(2), "acuerdo": f"Acuerdo de {t.group(1)}", "objeto": f"el {t.group(2)}"}


def resolucion_de_referencias(numero: str, refs: dict | None) -> dict | None:
    """De las referencias posteriores oficiales del BOE de un RDL: si consta la
    resolución del Congreso de convalidación o derogación, devuelve la entrada
    de resolución determinista."""
    if not isinstance(refs, dict) or not numero:
        return None
    for item in refs.get("posteriores") or []:
        if not isinstance(item, dict):
            continue
        ref = str(item.get("referencia") or "").strip()
        if not RE_BOE_ID.fullmatch(ref):
            continue
        pal = " ".join(str(item.get("palabra") or "").split())
        pal_cf = pal.casefold()
        txt = " ".join(str(item.get("texto") or "").split())
        acuerdo = ""
        if "acuerdo de no convalidación" in pal_cf or "acuerdo de no convalidacion" in pal_cf:
            acuerdo = "Acuerdo de no convalidación"
        elif "acuerdo de derogación" in pal_cf or "acuerdo de derogacion" in pal_cf:
            acuerdo = "Acuerdo de derogación"
        elif "acuerdo de convalidación" in pal_cf or "acuerdo de convalidacion" in pal_cf:
            acuerdo = "Acuerdo de convalidación"
        elif pal.upper() == "SE DEROGA" and RE_REF_RESOLUCION.match(txt):
            acuerdo = "Acuerdo de derogación"
        if acuerdo:
            detalle_txt = re.sub(r"^\s*,?\s*por\s+", "", txt, flags=re.I).strip(" .")
            return {
                "id": ref,
                "boe": "",
                "acuerdo": acuerdo,
                "objeto": f"el {numero}",
                "texto": detalle_txt,
                "fuente": "referencias del BOE",
            }
    return None


def etiqueta(r: dict) -> tuple[str, str]:
    """(etiqueta en llano, fuente): fuente es «expediente», «resolucion» o ""."""
    if r.get("estado"):
        return ETIQUETAS_EXPEDIENTE.get((r["estado"], r.get("organo") or ""), r["estado"]), "expediente"
    res = r.get("resolucion") or {}
    if res.get("acuerdo"):
        return ETIQUETAS_RESOLUCION.get(res["acuerdo"], res["acuerdo"]), "resolucion"
    return SIN_VOTACION, ""


def sin_correspondencia(datos: dict | None) -> list[str]:
    """Textos oficiales de la copia que no están en la correspondencia."""
    fuera = []
    for r in (datos or {}).get("decretos") or []:
        if r.get("estado") and (r["estado"], r.get("organo") or "") not in ETIQUETAS_EXPEDIENTE:
            fuera.append(f'{r["numero"]}: {r["estado"]} ({r.get("organo") or "sin órgano"})')
        res = r.get("resolucion") or {}
        if not r.get("estado") and res.get("acuerdo") and res["acuerdo"] not in ETIQUETAS_RESOLUCION:
            fuera.append(f'{r["numero"]}: {res["acuerdo"]}')
    return fuera


def _boe_etiqueta(b: dict) -> str:
    fecha = b.get("fechaISO") or ""
    if b.get("numero") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
        a, m, dd = fecha.split("-")
        return f"BOE núm. {b['numero']}, de {dd}/{m}/{a}"
    return ""


def completar_con_ediciones(datos: dict | None, dias: list[dict]) -> dict | None:
    """Sin red: incorpora reales decretos-ley nuevos publicados en las ediciones
    del sitio (data/*.json) y completa con las resoluciones del BOE (piezas,
    referencias adicionales y referencias posteriores de cada RDL) los decretos
    que la copia deja sin estado."""
    if not datos:
        return datos
    existentes = list(datos.get("decretos") or [])
    por_num = {r["numero"]: r for r in existentes if r.get("numero")}
    inicio_num = min((clave(k) for k in por_num), default=(0, 0))

    nuevos_rdl: dict[str, dict] = {}
    res_texto: dict[str, dict] = {}
    res_titulo: dict[str, dict] = {}
    res_refs: dict[str, dict] = {}

    for d in dias or []:
        b = d.get("boe") or {}
        boe = _boe_etiqueta(b)
        for s in b.get("stories") or []:
            if not isinstance(s, dict):
                continue
            tit = " ".join((s.get("titulo_oficial") or "").split())
            ref = str(s.get("ref") or "").strip()
            ref_ok = bool(RE_BOE_ID.fullmatch(ref))

            # 1. Reales decretos-ley nuevos y sus referencias posteriores del BOE.
            m = RE_NUM.match(tit)
            if m:
                num = m.group(0)
                if clave(num) >= inicio_num and num not in por_num and num not in nuevos_rdl:
                    nuevos_rdl[num] = {
                        "numero": num,
                        "titulo": tit,
                        "boe": boe,
                        "boe_fuente": "edición del BOE" if boe else "",
                        "id_boe": ref if ref_ok else "",
                        "expediente": "",
                        "estado_campo": "",
                        "estado": "",
                        "organo": "",
                        "resolucion": {},
                    }
                if num not in res_refs:
                    rr = resolucion_de_referencias(num, s.get("referencias"))
                    if rr:
                        res_refs[num] = rr

            # 2. Resoluciones de convalidación o derogación en piezas del día.
            if not ref_ok:
                continue
            res = resolucion_de_texto(tit, s.get("materia") or "")
            if res:
                res_texto[res["numero"]] = {
                    "id": ref, "boe": boe, "acuerdo": res["acuerdo"],
                    "objeto": res["objeto"], "fuente": "edición del sitio",
                }
            else:
                rt = resolucion_de_titulo(tit)
                if rt and rt["numero"] not in res_titulo:
                    res_titulo[rt["numero"]] = {
                        "id": ref, "boe": boe, "acuerdo": rt["acuerdo"],
                        "objeto": rt["objeto"], "fuente": "edición del sitio",
                    }

        # 3. Resoluciones en referencias_adicionales del día.
        for a in b.get("referencias_adicionales") or []:
            if not isinstance(a, dict):
                continue
            ref = str(a.get("ref") or "").strip()
            if not RE_BOE_ID.fullmatch(ref):
                continue
            rt = resolucion_de_titulo(a.get("titulo_oficial") or "")
            if rt and rt["numero"] not in res_titulo:
                res_titulo[rt["numero"]] = {
                    "id": ref, "boe": boe, "acuerdo": rt["acuerdo"],
                    "objeto": rt["objeto"], "fuente": "edición del sitio",
                }

    cambio = bool(nuevos_rdl)
    combinados = existentes + [nuevos_rdl[k] for k in sorted(nuevos_rdl, key=clave)]
    salida = []
    for r in combinados:
        if not r.get("estado") and not (r.get("resolucion") or {}).get("acuerdo"):
            num = r["numero"]
            nueva = res_texto.get(num) or res_titulo.get(num) or res_refs.get(num)
            if nueva:
                r = dict(r, resolucion=nueva)
                cambio = True
        salida.append(r)

    if not cambio:
        return datos
    out = dict(datos)
    out["decretos"] = salida
    return out


def _detalle(r: dict, fuente: str) -> str:
    """El texto oficial, literal, como detalle secundario."""
    if fuente == "expediente":
        return (f'Ficha del expediente {_esc(r["expediente"])} en el Congreso: '
                f'«{_esc(r["estado_campo"])}: {_esc(r["estado"])}»'
                + (f' · {_esc(r["organo"])}' if r.get("organo") else ""))
    if fuente == "resolucion":
        res = r["resolucion"]
        meta = res.get("boe") or res.get("texto") or ""
        ac = str(res.get("acuerdo") or "")
        if ac.startswith("Acuerdo de "):
            return (f'Resolución del Congreso en el BOE ({_esc(res["id"])}'
                    + (f', {_esc(meta)}' if meta else "")
                    + f'): «{_esc(ac)}»')
        return (f'Resolución del Congreso en el BOE ({_esc(res["id"])}'
                + (f', {_esc(meta)}' if meta else "")
                + f'): «{_esc(ac)} {_esc(res.get("objeto") or "")}»')
    return "Ni ficha de expediente en el Congreso ni resolución en el BOE en la última consulta."


def _fila(r: dict, votacion: str, norma: str) -> str:
    texto, fuente = etiqueta(r)
    if votacion:
        destino = votacion
    elif fuente == "expediente":
        destino = EXPTE_URL.format(expte=r["expediente"])
    elif fuente == "resolucion":
        destino = BOE_URL.format(id=r["resolucion"]["id"])
    else:
        destino = ""
    estado = (f'<a class="dl-estado" href="{_esc(destino)}">{_esc(texto)}</a>' if destino
              else f'<span class="dl-estado dl-sin">{_esc(texto)}</span>')
    titulo = (f'<a href="{_esc(norma)}">{_esc(r["titulo"])}</a>' if norma else _esc(r["titulo"]))
    meta = f'<b class="dl-num">{_esc(r["numero"])}</b>'
    if r.get("boe"):
        meta += f' · <span class="dl-boe">{_esc(r["boe"])}</span>'
    return ('<li class="dl-fila">'
            f'<p class="dl-meta">{meta}</p>'
            f'<p class="dl-est">{estado}</p>'
            f'<p class="dl-tit">{titulo}</p>'
            f'<p class="dl-lit">{_detalle(r, fuente)}</p>'
            "</li>")


def panel_html(datos: dict | None, votos: dict | None, votacion_url, norma_url) -> str:
    """El panel. `votacion_url(url_json)` devuelve el enlace a la votación (o
    vacío); `norma_url(id_boe)` el de la ficha de la norma (o vacío)."""
    if not datos or not datos.get("decretos"):
        return ""
    por_num = {}
    for v in (votos or {}).get("votaciones") or []:
        m = RE_NUM.match(v.get("texto") or "")
        if m:
            por_num[m.group(0)] = v
    filas = []
    for r in sorted(datos["decretos"], key=lambda r: clave(r["numero"]), reverse=True):
        v = por_num.get(r["numero"])
        filas.append(_fila(r, votacion_url(v["json"]) if v else "", norma_url(r.get("id_boe") or "")))
    visibles, resto = filas[:VISIBLES], filas[VISIBLES:]
    return ('<div class="dl-panel" id="decretos-ley">'
            '<h3>Decretos-ley: qué ha pasado con cada uno</h3>'
            f'<p class="dl-nota">{_esc(ENTRADILLA)} Cómo votó cada diputado de tu provincia: '
            '<a href="/diputados/#circunscripciones">¿Quién votó qué en tu provincia?&nbsp;→</a></p>'
            f'<ul class="dl-lista">{"".join(visibles)}</ul>'
            + (f'<details class="dl-mas"><summary>Los {len(resto)} anteriores</summary>'
               f'<ul class="dl-lista">{"".join(resto)}</ul></details>' if resto else "")
            + "</div>")
