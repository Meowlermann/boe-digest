"""Páginas temáticas evergreen a partir de fuentes declaradas del BOE.

Plantilla reutilizable para guías temáticas (pensiones, permisos laborales,
salario mínimo, cambios fiscales…): cada guía se declara en un JSON dentro de
curated/temas/<slug>.json con sus fuentes oficiales del BOE, sus cifras
literales, sus preguntas frecuentes y las reglas deterministas de relación.

Reglas:
- 100 % determinista, sin LLM, sin red en build y sin cálculos ni estimaciones.
- Cada cifra se presenta con su artículo y enlace a la fuente oficial del BOE.
- El estado de convalidación de un real decreto-ley sale de referencias_boe
  (tanda #143) y nunca calcula plazos.
- La lista de normas relacionadas y los enlaces desde /normas/<ref>.html se
  actualizan solos cuando entra una norma nueva en datos.
"""

from __future__ import annotations

import datetime as dt
import html as html_mod
import json
import pathlib
import re
import unicodedata

import referencias_boe
from cifras_clave import cifras_clave

RAIZ = pathlib.Path(__file__).resolve().parent
CURATED_TEMAS_DIR = RAIZ / "curated" / "temas"

RE_FECHA_RESOLUCION = re.compile(
    r"\b(\d{1,2}\s+de\s+[a-záéíóúüñ]+\s+de\s+\d{4})\b",
    re.I,
)


def _esc(s: str) -> str:
    return html_mod.escape(str(s or ""), quote=False)


def _attr(s: str) -> str:
    return html_mod.escape(str(s or ""), quote=True)


def _clave(s: str) -> str:
    t = unicodedata.normalize("NFD", " ".join(str(s or "").split()).casefold())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


_CACHE_TEMAS: dict[str, list[dict]] = {}


def cargar_temas(carpeta: pathlib.Path | None = None) -> list[dict]:
    """Carga todas las guías temáticas declaradas en curated/temas/*.json."""
    base = carpeta or CURATED_TEMAS_DIR
    clave = str(base.resolve())
    if carpeta is None and clave in _CACHE_TEMAS:
        return _CACHE_TEMAS[clave]
    if not base.exists():
        return []
    salida = []
    for f in sorted(base.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:                                     # noqa: BLE001
            continue
        if isinstance(d, dict) and d.get("slug") and d.get("ruta"):
            salida.append(d)
    if carpeta is None:
        _CACHE_TEMAS[clave] = salida
    return salida


def rutas_publicables(carpeta: pathlib.Path | None = None) -> tuple[str, ...]:
    """Rutas relativas (p. ej. 'pensiones/') de todas las guías temáticas."""
    return tuple(str(t["ruta"]).lstrip("/") for t in cargar_temas(carpeta))


def _titulo_story(s: dict) -> str:
    return " ".join(str(s.get("titulo_oficial") or s.get("standfirst") or s.get("headline") or "").split())


def norma_encaja(story: dict, tema: dict) -> bool:
    """True si la norma encaja con las reglas deterministas de la guía temática."""
    if not isinstance(story, dict):
        return False
    reglas = tema.get("reglas_relacion") or {}
    ref = str(story.get("ref") or "").strip()
    if ref and ref in (reglas.get("refs_siempre") or []):
        return True
    titulo = _titulo_story(story)
    if not titulo:
        return False
    for pat in reglas.get("excluir_titulo") or []:
        if re.search(pat, titulo, re.I):
            return False
    for pat in reglas.get("regex_titulo") or []:
        if re.search(pat, titulo, re.I):
            return True
    mats_objetivo = {_clave(m) for m in (reglas.get("materias_boe") or []) if m}
    if mats_objetivo:
        mats_norma = {_clave(m) for m in referencias_boe.materias_de_story(story)}
        if mats_norma & mats_objetivo:
            return True
    return False


def temas_de_norma(story: dict, temas: list[dict] | None = None) -> list[dict]:
    """Guías temáticas a las que enlaza una ficha /normas/<ref>.html."""
    lista = temas if temas is not None else cargar_temas()
    return [t for t in lista if norma_encaja(story, t)]


def bloque_norma(story: dict, temas: list[dict] | None = None) -> str:
    """Párrafo discreto al final de una ficha /normas/ hacia su guía temática."""
    enlazados = temas_de_norma(story, temas)
    if not enlazados:
        return ""
    partes = []
    for t in enlazados:
        en = t.get("enlace_norma") or {}
        pref = en.get("prefijo") or "Guía BOE"
        txt = en.get("texto") or t.get("headline") or t.get("title") or t["slug"]
        ruta = "/" + str(t["ruta"]).lstrip("/")
        partes.append(
            f'<p class="norma-tema">{_esc(pref)}: '
            f'<a href="{_attr(ruta)}">{_esc(txt)}&nbsp;→</a></p>'
        )
    return "".join(partes)


def linea_portada(temas: list[dict] | None = None) -> str:
    """Línea discreta en portada para las guías temáticas activas (sin tarjeta ni subrayado)."""
    lista = temas if temas is not None else cargar_temas()
    out = []
    for t in lista:
        ep = t.get("enlace_portada") or {}
        if not ep.get("activo") or not ep.get("texto"):
            continue
        ruta = "/" + str(t["ruta"]).lstrip("/")
        out.append(
            f'<p class="tema-portada"><a href="{_attr(ruta)}">'
            f'{_esc(ep["texto"])}&nbsp;→</a></p>'
        )
    return "".join(out)


def _buscar_story(ref: str, todos: list[dict]) -> tuple[dict | None, str]:
    for d in todos:
        fecha = str(d.get("id") or "")
        for s in (d.get("boe") or {}).get("stories") or []:
            if str(s.get("ref") or "").strip() == ref:
                return s, fecha
    return None, ""


def estado_norma(tema: dict, todos: list[dict]) -> dict:
    """Estado de convalidación de la fuente principal usando referencias_boe (#143).

    Nunca calcula plazos ni fechas de vencimiento.
    """
    fp = tema.get("fuente_principal") or {}
    ref = str(fp.get("ref") or "").strip()
    if not fp.get("es_rdl") or not ref:
        return {"aplicable": False}

    story, fecha_pub = _buscar_story(ref, todos)
    idx = referencias_boe.indice(todos) if todos else {"normas": {}, "inversas": {}}
    rel = referencias_boe.relaciones(story, idx) if story else {"posteriores": [], "anteriores": []}

    for item in rel.get("posteriores") or []:
        palabra = str(item.get("palabra") or "")
        acc = referencias_boe.accion(palabra)
        pk = _clave(palabra)
        ref_post = str(item.get("referencia") or "").strip()
        textos = " ".join(item.get("textos") or ([item.get("texto")] if item.get("texto") else []))
        m_fecha = RE_FECHA_RESOLUCION.search(textos)
        fecha_acuerdo = m_fecha.group(1) if m_fecha else ""
        if not fecha_acuerdo and ref_post:
            info_post = (idx.get("normas") or {}).get(ref_post) or {}
            fecha_acuerdo = str(info_post.get("fecha") or "")
        if "no convalidacion" in pk or ("derogacion" in pk and "acuerdo" in pk):
            return {
                "aplicable": True,
                "estado": "derogado",
                "etiqueta": "No convalidado / derogado",
                "fecha": fecha_acuerdo,
                "ref_acuerdo": ref_post,
                "url_acuerdo": f"https://www.boe.es/diario_boe/txt.php?id={ref_post}" if ref_post else "",
                "texto_oficial": textos.strip(" ,."),
                "fecha_pub": fecha_pub or str(fp.get("fecha_boe") or ""),
            }
        if acc == "CONVALIDA" or ("acuerdo de convalidacion" in pk and "no convalidacion" not in pk):
            return {
                "aplicable": True,
                "estado": "convalidado",
                "etiqueta": "Convalidado por el Congreso",
                "fecha": fecha_acuerdo,
                "ref_acuerdo": ref_post,
                "url_acuerdo": f"https://www.boe.es/diario_boe/txt.php?id={ref_post}" if ref_post else "",
                "texto_oficial": textos.strip(" ,."),
                "fecha_pub": fecha_pub or str(fp.get("fecha_boe") or ""),
            }

    return {
        "aplicable": True,
        "estado": "pendiente",
        "etiqueta": "Pendiente de convalidación en el Congreso",
        "fecha": "",
        "ref_acuerdo": "",
        "url_acuerdo": "",
        "texto_oficial": "",
        "fecha_pub": fecha_pub or str(fp.get("fecha_boe") or ""),
    }


RELACIONADAS_VISIBLES = 5


def normas_relacionadas(tema: dict, todos: list[dict]) -> list[dict]:
    """Normas de datos (y fuentes adicionales, como la convalidación) que encajan
    con las reglas de la guía, excluyendo la propia fuente principal."""
    principal = str((tema.get("fuente_principal") or {}).get("ref") or "").strip()
    vistos: dict[str, dict] = {}
    for d in todos:
        fecha = str(d.get("id") or "")
        for s in (d.get("boe") or {}).get("stories") or []:
            ref = str(s.get("ref") or "").strip()
            if not ref or ref == principal or ref in vistos:
                continue
            if norma_encaja(s, tema):
                vistos[ref] = {
                    "ref": ref,
                    "fecha": fecha,
                    "titulo": _titulo_story(s),
                    "titulo_oficial": " ".join(str(s.get("titulo_oficial") or "").split()),
                    "url": f"/normas/{ref}.html",
                }
    for f in tema.get("fuentes_adicionales") or []:
        if not isinstance(f, dict):
            continue
        ref = str(f.get("ref") or "").strip()
        if not ref or ref == principal or ref in vistos:
            continue
        nombre = " ".join(str(f.get("nombre") or ref).split())
        url = str(f.get("url_boe") or f"https://www.boe.es/diario_boe/txt.php?id={ref}").strip()
        vistos[ref] = {
            "ref": ref,
            "fecha": str(f.get("fecha_boe") or "").strip(),
            "titulo": nombre,
            "titulo_oficial": nombre,
            "url": url,
            "externo": url.startswith("http"),
        }
    return sorted(vistos.values(), key=lambda x: (x["fecha"], x["ref"]), reverse=True)


def ordenar_relacionadas(tema: dict, rels: list[dict]) -> list[dict]:
    """Orden de presentación de «Normas relacionadas» (determinista).

    1. primero, las fuentes adicionales (p. ej. la convalidación del RDL);
    2. después, las normas cuyo título oficial coincide con orden_prioritario
       (en /pensiones/: «revalorización» o «pensiones públicas»);
    3. el resto de normas relacionadas generales;
    4. al final, las referencias en reglas_relacion.plegar_refs (van al <details>).
    Dentro de cada grupo: fecha descendente y, a igual fecha, referencia descendente.
    Solo afecta a la presentación; las fechas de actualización no cambian.
    """
    reglas = tema.get("reglas_relacion") or {}
    patrones = reglas.get("orden_prioritario") or []
    plegar = {str(x).strip() for x in (reglas.get("plegar_refs") or []) if str(x).strip()}
    adicionales = {
        str(f.get("ref") or "").strip()
        for f in (tema.get("fuentes_adicionales") or [])
        if isinstance(f, dict) and str(f.get("ref") or "").strip()
    }
    if not patrones and not plegar and not adicionales:
        return list(rels)

    def grupo(r: dict) -> int:
        ref = r["ref"]
        if ref in plegar:
            return 3
        if ref in adicionales:
            return 0
        if any(re.search(p, str(r.get("titulo_oficial", r.get("titulo")) or ""), re.I) for p in patrones):
            return 1
        return 2

    por_fecha = sorted(rels, key=lambda x: (x["fecha"], x["ref"]), reverse=True)
    return sorted(por_fecha, key=grupo)


def _nobr(texto: str) -> str:
    """Escapa y une con espacios duros para que un importe no se parta («13.906,20/N»)."""
    return _esc(texto).replace(" ", "&nbsp;").replace("/", "&#8288;/&#8288;")


def _render_tabla(tabla: dict) -> str:
    cols = tabla.get("columnas") or []
    filas = tabla.get("filas") or []
    cap = tabla.get("caption") or ""
    art_tabla = tabla.get("articulo") or ""
    url_tabla = tabla.get("url_boe") or ""
    resumen = bool(tabla.get("resumen"))

    ths = "".join(f'<th scope="col">{_esc(c)}</th>' for c in cols)
    trs = []
    for f in filas:
        celdas = f.get("celdas") or []
        if not celdas:
            continue
        colspan = int(f.get("colspan") or 1)
        articulo_movil = ""
        tds = []
        if colspan > 1 and len(celdas) >= 2:
            # Importe único que en el BOE abarca todas las columnas de importe (colspan).
            tds.append(f'<th scope="row">{_esc(celdas[0])}</th>')
            tds.append(f'<td class="num tema-colspan" colspan="{colspan}">{_nobr(celdas[1])}</td>')
        else:
            for i, c in enumerate(celdas):
                if i == 0:
                    continue
                if i == len(celdas) - 1 and f.get("url_boe") and len(cols) == 3 and "art" in cols[i].lower():
                    enlace = (f'<a class="tema-src" href="{_attr(f["url_boe"])}" '
                              f'target="_blank" rel="noopener">{_esc(c)}</a>')
                    tds.append(f'<td class="tema-art">{enlace}</td>')
                    if resumen:
                        articulo_movil = f'<span class="tema-art-movil">{enlace}</span>'
                else:
                    tds.append(f'<td class="num">{_nobr(c) if f.get("nowrap") else _esc(c)}</td>')
            tds.insert(0, f'<th scope="row">{_esc(celdas[0])}{articulo_movil}</th>')
        trs.append(f'<tr>{"".join(tds)}</tr>')

    pie = ""
    if art_tabla and url_tabla:
        pie = (
            f'<p class="tema-tabla-fuente">Fuente literal: '
            f'<a class="tema-src" href="{_attr(url_tabla)}" target="_blank" rel="noopener">'
            f'{_esc(art_tabla)} en el BOE&nbsp;↗</a></p>'
        )
    clase = "tema-tabla tema-tabla-resumen" if resumen else "tema-tabla"
    if not resumen and len(cols) == 4:
        clase += " tema-tabla-cuatro"
    elif not resumen and len(cols) == 2:
        clase += " tema-tabla-dos"
    attrs = f' aria-label="{_attr(tabla["aria_label"])}"' if tabla.get("aria_label") else ""
    wrap = f'<div class="tema-tabla-wrap" id="{_attr(tabla["id"])}">' if tabla.get("id") else '<div class="tema-tabla-wrap">'
    nota = (f'<p class="tema-tabla-nota">{_esc(tabla["nota_antes"])}</p>'
            if tabla.get("nota_antes") else "")
    return (
        wrap
        + nota
        + f'<table class="{clase}"{attrs}>'
        + (f'<caption>{_esc(cap)}</caption>' if cap else "")
        + f'<thead><tr>{ths}</tr></thead>'
        + f'<tbody>{"".join(trs)}</tbody>'
        + '</table>'
        + pie
        + '</div>'
    )


def _render_estado(tema: dict, est: dict) -> str:
    if not est.get("aplicable"):
        return ""
    fp = tema.get("fuente_principal") or {}
    ref = fp.get("ref") or ""
    nombre = fp.get("nombre_corto") or fp.get("nombre") or ref
    url_boe = fp.get("url_boe") or ""
    if est["estado"] == "convalidado":
        fecha_txt = f' el {est["fecha"]}' if est.get("fecha") else ""
        enlace_acuerdo = ""
        if est.get("ref_acuerdo") and est.get("url_acuerdo"):
            enlace_acuerdo = (
                f' (<a class="tema-src" href="{_attr(est["url_acuerdo"])}" '
                f'target="_blank" rel="noopener">{_esc(est["ref_acuerdo"])} en el BOE&nbsp;↗</a>)'
            )
        detalle = (
            f'<strong>{_esc(est["etiqueta"])}</strong>{_esc(fecha_txt)}{enlace_acuerdo}. '
            f'Norma base: <a class="tema-src" href="/normas/{_attr(ref)}.html">{_esc(nombre)}</a>'
            + (f' (<a class="tema-src" href="{_attr(url_boe)}" target="_blank" rel="noopener">'
               f'{_esc(ref)} en el BOE&nbsp;↗</a>).' if url_boe else ".")
        )
    elif est["estado"] == "derogado":
        fecha_txt = f' ({est["fecha"]})' if est.get("fecha") else ""
        enlace_acuerdo = (
            f' <a class="tema-src" href="{_attr(est["url_acuerdo"])}" '
            f'target="_blank" rel="noopener">{_esc(est["ref_acuerdo"])} en el BOE&nbsp;↗</a>'
            if est.get("ref_acuerdo") and est.get("url_acuerdo") else ""
        )
        detalle = (
            f'<strong>{_esc(est["etiqueta"])}</strong>{_esc(fecha_txt)}.{enlace_acuerdo}'
        )
    else:
        detalle = (
            f'<strong>{_esc(est["etiqueta"])}</strong>. '
            f'Aún no consta acuerdo de convalidación en las referencias oficiales del BOE para '
            f'<a class="tema-src" href="/normas/{_attr(ref)}.html">{_esc(nombre)}</a>.'
        )
    return (
        '<section class="tema-estado" aria-labelledby="estado-norma">'
        '<h2 id="estado-norma" class="tema-h2">Estado de la norma</h2>'
        f'<p>{detalle}</p>'
        '</section>'
    )


def _fecha_corta(iso: str) -> str:
    """«2026-12-16» -> «16-12-2026»."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else str(iso or "")


def render_cuerpo(tema: dict, todos: list[dict], fmt_date=None, ficha_linea: str = "") -> str:
    """Genera el HTML del cuerpo de la guía temática."""
    partes: list[str] = []

    # 1. Bloque de respuesta directa
    rd = tema.get("respuesta_directa") or {}
    if rd:
        partes.append('<section class="tema-respuesta" aria-labelledby="respuesta-directa">')
        partes.append('<h2 id="respuesta-directa" class="tema-h2">Respuesta directa (BOE)</h2>')
        if rd.get("resumen"):
            partes.append(f'<p class="tema-resumen">{_esc(rd["resumen"])}</p>')
        if rd.get("tabla"):
            partes.append(_render_tabla({**rd["tabla"], "resumen": True}))
        if ficha_linea:
            partes.append(ficha_linea)
        partes.append('</section>')

    # 2. Estado de convalidación (desde referencias_boe)
    est = estado_norma(tema, todos)
    est_html = _render_estado(tema, est)
    if est_html:
        partes.append(est_html)

    # 3. Secciones detalladas
    for sec in tema.get("secciones") or []:
        sid = _attr(sec.get("id") or "")
        partes.append(f'<section class="tema-sec" aria-labelledby="{sid}">')
        partes.append(f'<h2 id="{sid}" class="tema-h2">{_esc(sec.get("titulo") or "")}</h2>')
        if sec.get("intro"):
            partes.append(f'<p class="tema-intro">{_esc(sec["intro"])}</p>')
        if sec.get("puntos"):
            partes.append('<dl class="tema-dl">')
            for p in sec["puntos"]:
                ref_html = ""
                if p.get("articulo") and p.get("url_boe"):
                    ref_html = (
                        f' <span class="tema-cita">(<a class="tema-src" href="{_attr(p["url_boe"])}" '
                        f'target="_blank" rel="noopener">{_esc(p["articulo"])}&nbsp;↗</a>)</span>'
                    )
                partes.append(f'<dt>{_esc(p.get("etiqueta") or "")}</dt>')
                partes.append(f'<dd>{_esc(p.get("texto") or "")}{ref_html}</dd>')
            partes.append('</dl>')
        for tb in sec.get("tablas") or []:
            partes.append(_render_tabla(tb))
        partes.append('</section>')

    # 4. Qué no fija esta norma
    nf = tema.get("no_fijado") or []
    if nf:
        partes.append('<section class="tema-sec tema-omitido" aria-labelledby="no-fijado">')
        partes.append('<h2 id="no-fijado" class="tema-h2">Qué no fija esta norma</h2>')
        partes.append('<dl class="tema-dl">')
        for item in nf:
            partes.append(f'<dt>{_esc(item.get("concepto") or "")}</dt>')
            partes.append(f'<dd>{_esc(item.get("motivo") or "")}</dd>')
        partes.append('</dl></section>')

    # 5. Normas relacionadas (auto-actualizable desde datos)
    rels = ordenar_relacionadas(tema, normas_relacionadas(tema, todos))
    if rels:
        partes.append('<section class="tema-sec" aria-labelledby="normas-relacionadas">')
        partes.append('<h2 id="normas-relacionadas" class="tema-h2">Normas relacionadas en el BOE</h2>')
        def _li(r):
            fecha_txt = fmt_date(r["fecha"]) if (fmt_date and r.get("fecha")) else r.get("fecha", "")
            ext = ' target="_blank" rel="noopener"' if r.get("externo") or str(r.get("url") or "").startswith("http") else ""
            return (
                f'<li><a href="{_attr(r["url"])}"{ext}>{_esc(r["titulo"])}</a>'
                f'<span class="tema-rel-meta">{_esc(r["ref"])}'
                + (f' · {_esc(fecha_txt)}' if fecha_txt else "")
                + '</span></li>'
            )
        plegar = {
            str(x).strip()
            for x in ((tema.get("reglas_relacion") or {}).get("plegar_refs") or [])
            if str(x).strip()
        }
        principales = [r for r in rels if r["ref"] not in plegar]
        plegadas = [r for r in rels if r["ref"] in plegar]
        visibles = principales[:RELACIONADAS_VISIBLES]
        resto = principales[RELACIONADAS_VISIBLES:] + plegadas
        partes.append('<ul class="tema-rel">' + "".join(_li(r) for r in visibles) + '</ul>')
        if resto:
            partes.append(
                f'<details class="tema-rel-mas"><summary>Ver las otras {len(resto)} normas relacionadas</summary>'
                '<ul class="tema-rel">' + "".join(_li(r) for r in resto) + '</ul></details>'
            )
        partes.append('</section>')

    # 6. Preguntas frecuentes (FAQPage)
    faqs = tema.get("faqs") or []
    if faqs:
        partes.append('<section class="tema-sec tema-faq-sec" aria-labelledby="preguntas-frecuentes">')
        partes.append('<h2 id="preguntas-frecuentes" class="tema-h2">Preguntas frecuentes</h2>')
        partes.append('<dl class="tema-faq">')
        for q in faqs:
            cita = ""
            if q.get("articulo") and q.get("url_boe"):
                cita = (
                    f' <span class="tema-cita">(<a class="tema-src" href="{_attr(q["url_boe"])}" '
                    f'target="_blank" rel="noopener">{_esc(q["articulo"])}&nbsp;↗</a>)</span>'
                )
            partes.append(f'<dt>{_esc(q.get("pregunta") or "")}</dt>')
            partes.append(f'<dd>{_esc(q.get("respuesta") or "")}{cita}</dd>')
        partes.append('</dl></section>')

    return "\n".join(partes)


def jsonld_tema(tema: dict, site_url: str, lastmod: str) -> list[dict]:
    """Datos estructurados WebPage + FAQPage (solo respuestas literales)."""
    url = site_url.rstrip("/") + "/" + str(tema["ruta"]).lstrip("/")
    fecha_iso = f"{lastmod}T08:00:00+01:00" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(lastmod or "")) else ""
    nodos: list[dict] = [{
        "@type": "WebPage",
        "name": tema["title"],
        "headline": tema["headline"],
        "description": tema["description"],
        "url": url,
        "inLanguage": "es-ES",
        **({"dateModified": fecha_iso} if fecha_iso else {}),
        "publisher": {"@type": "Organization", "name": "La Tercera Cámara", "url": site_url},
    }]
    faqs = tema.get("faqs") or []
    if faqs:
        nodos.append({
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": q["pregunta"],
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": q["respuesta"],
                    },
                }
                for q in faqs
                if q.get("pregunta") and q.get("respuesta")
            ],
        })
    return nodos


MESES_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
            "agosto", "septiembre", "octubre", "noviembre", "diciembre")


RE_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _iso_desde_texto(fecha: str) -> str:
    """«22 de diciembre de 2026» -> «2026-12-22»; '' si no encaja."""
    m = re.fullmatch(r"\s*(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(\d{4})\s*", str(fecha or ""), re.I)
    if not m or m.group(2).lower() not in MESES_ES:
        return ""
    return f"{int(m.group(3)):04d}-{MESES_ES.index(m.group(2).lower()) + 1:02d}-{int(m.group(1)):02d}"


def fecha_actualizacion(tema: dict, todos: list[dict]) -> str:
    """Fecha ISO del último dato recogido por la guía.

    Es la más reciente entre: la publicación de la fuente principal, las fechas
    de publicación de las fuentes adicionales declaradas, la fecha del acuerdo
    de convalidación o derogación que conste en las referencias del BOE (#143)
    y la publicación de las normas relacionadas. No usa la fecha del pase.
    """
    fechas = []
    fp_fecha = str((tema.get("fuente_principal") or {}).get("fecha_boe") or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fp_fecha):
        fechas.append(fp_fecha)
    for fa in tema.get("fuentes_adicionales") or []:
        f = str(fa.get("fecha_boe") or "")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f):
            fechas.append(f)
    est = estado_norma(tema, todos)
    f_est = _iso_desde_texto(est.get("fecha") or "")
    if f_est:
        fechas.append(f_est)
    for r in normas_relacionadas(tema, todos):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(r.get("fecha") or "")):
            fechas.append(r["fecha"])
    return max(fechas) if fechas else "2026-12-16"


def _lastmod_tema(tema: dict, todos: list[dict]) -> str:
    fechas = []
    fp_fecha = str((tema.get("fuente_principal") or {}).get("fecha_boe") or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fp_fecha):
        fechas.append(fp_fecha)
    for r in normas_relacionadas(tema, todos):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(r.get("fecha") or "")):
            fechas.append(r["fecha"])
    return max(fechas) if fechas else "2026-12-16"


def generar_paginas(ctx: dict, todos: list[dict], carpeta_curated: pathlib.Path | None = None) -> list[dict]:
    """Genera todas las páginas temáticas declaradas en curated/temas/*.json."""
    temas = cargar_temas(carpeta_curated)
    if not temas:
        return []
    site_url = ctx["site_url"]
    raiz = pathlib.Path(ctx["raiz"])
    plantilla = ctx["plantilla"]
    pagina_suelta = ctx["pagina_suelta"]
    jsonld_script = ctx["jsonld_script"]
    fmt_date = ctx.get("fmt_date_es")

    salidas = []
    for tema in temas:
        ruta = str(tema["ruta"]).strip("/")
        canonical = f"{site_url.rstrip('/')}/{ruta}/"
        lastmod = fecha_actualizacion(tema, todos)
        hoy = dt.date.today().isoformat()
        fp = tema.get("fuente_principal") or {}
        est = estado_norma(tema, todos)

        # Ficha administrativa en una sola línea en escritorio, debajo de la tabla resumen.
        # El detalle completo sigue en la sección «Estado de la norma».
        def seg(texto: str) -> str:
            return f'<span class="tema-ficha-seg">{texto}</span>'

        trozos = [
            seg(f'<a class="tema-src" href="/normas/{_attr(fp.get("ref", ""))}.html">'
                f'{_esc(fp.get("abreviatura") or fp.get("nombre_corto") or fp.get("ref") or "")}</a>')
        ]
        if fp.get("fecha_boe"):
            trozos.append(seg("BOE " + _esc(_fecha_corta(fp["fecha_boe"]))))
        if est.get("aplicable"):
            if est["estado"] == "convalidado":
                fecha_est = est.get("fecha") or ""
                iso = _iso_desde_texto(fecha_est)
                if not iso and RE_ISO.fullmatch(fecha_est):
                    iso = fecha_est
                est_txt = "Convalidado" + (f' {_fecha_corta(iso) if iso else fecha_est}' if fecha_est else "")
                if est.get("ref_acuerdo") and est.get("url_acuerdo"):
                    trozos.append(seg(
                        f'<a class="tema-src" href="{_attr(est["url_acuerdo"])}" target="_blank" rel="noopener" '
                        f'title="{_attr(est["etiqueta"])}">{_esc(est_txt)}</a>'))
                else:
                    trozos.append(seg(_esc(est_txt)))
            else:
                trozos.append(f'<span class="tema-ficha-seg tema-ficha-flexible">{_esc(est["etiqueta"])}</span>')
        trozos.append(seg("Actualización: " + _esc(_fecha_corta(lastmod))))
        # En móvil: dos filas equilibradas (norma y estado / BOE y actualización), sin partir fechas.
        if fp.get("fecha_boe") and est.get("aplicable"):
            trozos[1], trozos[2] = trozos[2], trozos[1]
        corte = 2 if fp.get("fecha_boe") else 1
        ficha_linea = '<p class="tema-ficha-linea">'
        for i, trozo in enumerate(trozos):
            if i:
                ficha_linea += '<span class="tema-ficha-corte"> · </span><br class="tema-ficha-br">' if i == corte else " · "
            ficha_linea += trozo
        ficha_linea += "</p>"

        fuente_html = (
            f'Fuente oficial: <a class="srclink" href="{_attr(fp.get("url_boe", ""))}" '
            f'target="_blank" rel="noopener">{_esc(fp.get("ref", ""))} en el BOE&nbsp;↗</a>'
            if fp.get("url_boe") else "Fuente oficial: Agencia Estatal BOE."
        )

        frag = {
            "TITLE": _esc(tema["title"]),
            "META_DESC": _attr(tema["description"]),
            "CANONICAL": _attr(canonical),
            "JSONLD": jsonld_script(jsonld_tema(tema, site_url, lastmod)),
            "EDITION_DATE": _esc(fmt_date(hoy) if fmt_date else hoy),
            "MIGA": f'<a href="../">Inicio</a> › <span aria-current="page">{_esc(tema.get("miga") or tema["slug"])}</span>',
            "KICKER": _esc(tema.get("kicker") or "Guía BOE"),
            "HEADLINE": _esc(tema["headline"]),
            "IA_ETIQUETA": "",
            "IA_MARCA": cifras_clave(tema.get("cifras_clave") or []),
            "STANDFIRST": _esc(tema.get("standfirst") or ""),
            "MATERIAS_BOE": "",
            "FICHA": "",
            "CUERPO": render_cuerpo(tema, todos, fmt_date=fmt_date, ficha_linea=ficha_linea),
            "HISTORIAL": "",
            "FUENTE": fuente_html,
            "RELACIONADAS": "",
            "RELACIONADAS_HIDDEN": "hidden",
        }
        (raiz / ruta).mkdir(parents=True, exist_ok=True)
        pagina_suelta(plantilla, raiz / ruta, "index.html", frag)
        salidas.append({"url": canonical, "lastmod": lastmod})
    return salidas
