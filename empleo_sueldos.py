"""Sueldos oficiales del personal funcionario por grupo/subgrupo (PR-E3).

Módulo de datos estáticos, determinista y sin red, reutilizable por otras
páginas de Empleo (PR-E4: hubs por grupo y ámbito). Todas las cifras son
importes brutos en euros copiados de tablas oficiales; nada se estima.

Fuentes (comprobadas el 24-12-2026):

* Retribuciones básicas (sueldo, trienios, pagas extra) y complemento de
  destino por nivel (1–30), año 2026: «Retribuciones del personal
  funcionario 2026. Real Decreto-ley 14/2025, de 2 de diciembre», Dirección
  General de Costes de Personal (Secretaría de Estado de Presupuestos y
  Gastos, Ministerio de Hacienda), y «Cuantías retributivas año 2026. Real
  Decreto-ley 14/2025, de 2 de diciembre» (art. 19.Cinco y art. 23.Uno.C de
  la Ley 31/2022 actualizados). Vigentes desde el 1 de enero de 2026.
  - El complemento de destino anual de la tabla de «Retribuciones» incluye
    14 percepciones; el de «Cuantías» es el de 12 mensualidades. Aquí se usa
    el anual de 14 percepciones (12 meses + 2 pagas extra).
* Norma que fija el incremento de 2026: Real Decreto-ley 14/2025, de 2 de
  diciembre (BOE-A-2025-24445), art. 2.1 (1,5 %). Su art. 2.2 prevé un 0,5 %
  adicional condicionado al IPC de 2026, que se aprobaría, en su caso, en
  2027; no está en estas tablas.
* Desde el 1 de enero de 2027: Real Decreto-ley 37/2026, de 17 de noviembre
  (BOE-A-2026-24119), +4,5 %. Hacienda ya publica tablas de 2027, que no se
  usan aquí porque aún no están vigentes en diciembre de 2026.
* Intervalos de niveles de complemento de destino: Real Decreto-ley 6/2023,
  de 19 de diciembre (BOE-A-2023-25758), disposición transitoria sexta
  (A1 24–30, A2 20–26, B 18–24, C1 16–22, C2 14–18). No tiene carácter
  básico: se aplica a la Administración del Estado. No fija intervalo para
  las Agrupaciones Profesionales.
* Agrupaciones Profesionales: Real Decreto 364/1995, art. 71 (grupo E:
  niveles 7–14), con la equivalencia «Grupo E: Agrupaciones Profesionales»
  de la disposición transitoria tercera del EBEP (RDL 5/2015).

No cubre: complemento específico, productividad, complementos autonómicos o
locales, trienios de cada persona, indemnización por residencia ni personal
laboral o estatutario con régimen propio.
"""

from __future__ import annotations

from decimal import Decimal

RUTA = "/empleo/sueldos-funcionarios.html"

FUENTE = {
    "anio": 2026,
    "vigencia": "Importes vigentes en 2026 (desde el 1 de enero de 2026)",
    "tabla": ("Retribuciones del personal funcionario 2026. Real Decreto-ley 14/2025, "
              "de 2 de diciembre"),
    "tabla_url": ("https://www.sepg.pap.hacienda.gob.es/sitios/sepg/es-ES/CostesPersonal/"
                  "EstadisticasInformes/Documents/A%c3%91O%202026/Retribuciones%20del%20personal%20"
                  "funcionario%202026.%20Real%20Decreto-ley%2014%202025%2c%20de%202%20de%20diciembre..pdf"),
    "cuantias": ("Cuantías retributivas año 2026. Real Decreto-ley 14/2025, de 2 de diciembre"),
    "cuantias_url": ("https://www.sepg.pap.hacienda.gob.es/sitios/sepg/es-ES/CostesPersonal/"
                     "EstadisticasInformes/Documents/A%c3%91O%202026/Cuant%c3%adas%20retributivas%20"
                     "a%c3%b1o%202026.%20Real%20Decreto-ley%2014%202025%2c%20de%202%20de%20diciembre.pdf"),
    "pagina_hacienda": ("https://www.sepg.pap.hacienda.gob.es/sitios/sepg/es-ES/CostesPersonal/"
                        "EstadisticasInformes/paginas/retribucionespersonalfuncionario.aspx"),
    "norma": "Real Decreto-ley 14/2025, de 2 de diciembre, de medidas urgentes en materia de retribuciones en el ámbito del sector público",
    "norma_id": "BOE-A-2025-24445",
    "norma_url": "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2025-24445",
    "norma_2027": "Real Decreto-ley 37/2026, de 17 de noviembre",
    "norma_2027_id": "BOE-A-2026-24119",
    "norma_2027_url": "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-24119",
    "niveles": "Real Decreto-ley 6/2023, de 19 de diciembre, disposición transitoria sexta",
    "niveles_url": "https://www.boe.es/buscar/act.php?id=BOE-A-2023-25758",
    "niveles_ap": "Real Decreto 364/1995, de 10 de marzo, artículo 71",
    "niveles_ap_url": "https://www.boe.es/buscar/act.php?id=BOE-A-1995-8729",
    "ebep_url": "https://www.boe.es/buscar/act.php?id=BOE-A-2015-11719",
}

AVISO = ("Estas cifras recogen solo el sueldo base y la horquilla oficial de complemento "
         "de destino de las tablas oficiales de Hacienda. El complemento específico, la "
         "productividad y los complementos autonómicos o locales dependen de cada puesto "
         "y no se estiman aquí. Tampoco se incluyen los trienios (la antigüedad) de cada persona.")

# Complemento de destino por nivel, anual (14 percepciones), tabla oficial 2026.
DESTINO_ANUAL = {
    30: "16964.78", 29: "15216.46", 28: "14577.08", 27: "13936.58", 26: "12227.32",
    25: "10848.04", 24: "10207.96", 23: "9568.72", 22: "8928.22", 21: "8289.54",
    20: "7700.14", 19: "7307.16", 18: "6914.04", 17: "6520.50", 16: "6128.22",
    15: "5734.26", 14: "5341.98", 13: "4948.16", 12: "4554.90", 11: "4161.36",
    10: "3768.80", 9: "3572.38", 8: "3375.26", 7: "3178.98", 6: "2982.28",
    5: "2785.58", 4: "2490.88", 3: "2196.74", 2: "1901.76", 1: "1607.34",
}

# Por grupo/subgrupo. Importes en euros, como texto decimal exacto.
#   mensual / extra: sueldo de una paga ordinaria / de cada paga extra
#   anual: total anual del sueldo (12 ordinarias + 2 extras)
#   trienio_*: un trienio, mensual y total anual (12 + 2 extras)
#   niveles: (mínimo, máximo) del intervalo oficial de niveles
GRUPOS = {
    "A1": {"nombre": "Subgrupo A1", "corto": "A1", "ancla": "grupo-a1",
           "titulacion": "título universitario de Grado (o el que exija la ley)",
           "mensual": "1387.24", "extra": "856.05", "anual": "18358.98",
           "trienio_mensual": "53.39", "trienio_extra": "32.96", "trienio_anual": "706.60",
           "niveles": (24, 30), "niveles_fuente": "rdl6/2023"},
    "A2": {"nombre": "Subgrupo A2", "corto": "A2", "ancla": "grupo-a2",
           "titulacion": "título universitario de Grado (o el que exija la ley)",
           "mensual": "1199.52", "extra": "874.83", "anual": "16143.90",
           "trienio_mensual": "43.54", "trienio_extra": "31.74", "trienio_anual": "585.96",
           "niveles": (20, 26), "niveles_fuente": "rdl6/2023"},
    "B": {"nombre": "Grupo B", "corto": "B", "ancla": "grupo-b",
          "titulacion": "título de Técnico Superior",
          "mensual": "1048.55", "extra": "906.26", "anual": "14395.12",
          "trienio_mensual": "38.20", "trienio_extra": "33.03", "trienio_anual": "524.46",
          "niveles": (18, 24), "niveles_fuente": "rdl6/2023"},
    "C1": {"nombre": "Subgrupo C1", "corto": "C1", "ancla": "grupo-c1",
           "titulacion": "título de Bachiller o Técnico",
           "mensual": "900.63", "extra": "778.42", "anual": "12364.40",
           "trienio_mensual": "32.96", "trienio_extra": "28.45", "trienio_anual": "452.42",
           "niveles": (16, 22), "niveles_fuente": "rdl6/2023"},
    "C2": {"nombre": "Subgrupo C2", "corto": "C2", "ancla": "grupo-c2",
           "titulacion": "título de Graduado en Educación Secundaria Obligatoria",
           "mensual": "749.58", "extra": "742.75", "anual": "10480.46",
           "trienio_mensual": "22.44", "trienio_extra": "22.20", "trienio_anual": "313.68",
           "niveles": (14, 18), "niveles_fuente": "rdl6/2023"},
    "AP": {"nombre": "Agrupaciones profesionales", "corto": "AP", "ancla": "agrupaciones-profesionales",
           "titulacion": "sin requisito de titulación (antiguo grupo E)",
           "mensual": "686.07", "extra": "686.07", "anual": "9604.98",
           "trienio_mensual": "16.90", "trienio_extra": "16.90", "trienio_anual": "236.60",
           "niveles": (7, 14), "niveles_fuente": "rd364/1995"},
}
ORDEN = ("A1", "A2", "B", "C1", "C2", "AP")


def _d(x) -> Decimal:
    return Decimal(str(x))


def euros(x) -> str:
    """«18358.98» → «18.358,98 €» (formato español, sin redondear)."""
    v = _d(x).quantize(Decimal("0.01"))
    entero, dec = f"{v:.2f}".split(".")
    signo = "-" if entero.startswith("-") else ""
    entero = entero.lstrip("-")
    grupos = []
    while len(entero) > 3:
        grupos.insert(0, entero[-3:])
        entero = entero[:-3]
    grupos.insert(0, entero)
    return f"{signo}{'.'.join(grupos)},{dec} €"


def normalizar(codigo: str | None) -> str | None:
    """Código canónico («a1» → «A1», «agrupaciones profesionales» → «AP») o None."""
    if not codigo:
        return None
    c = str(codigo).strip().upper().replace("SUBGRUPO", "").replace("GRUPO", "").strip()
    if c in ("E", "AGRUPACIONES PROFESIONALES", "AGRUPACIÓN PROFESIONAL"):
        c = "AP"
    return c if c in GRUPOS else None


def grupos_de_ficha(grupo: str | None) -> list[str]:
    """Códigos verificados de un campo «grupo» de ficha («A1», «A1, A2»…).
    Si alguna parte no es un código conocido, devuelve [] (no se enlaza)."""
    if not grupo:
        return []
    partes = [p for p in str(grupo).replace(" y ", ",").split(",") if p.strip()]
    cods = [normalizar(p) for p in partes]
    if not cods or any(c is None for c in cods):
        return []
    return [c for c in ORDEN if c in cods]


def ancla_grupo(codigo: str) -> str:
    c = normalizar(codigo)
    return GRUPOS[c]["ancla"] if c else ""


def url_sueldos_grupo(codigo: str | None = None) -> str:
    a = ancla_grupo(codigo) if codigo else ""
    return f"{RUTA}#{a}" if a else RUTA


def resumen_grupo(codigo: str) -> dict | None:
    """Datos oficiales del grupo con importes Decimal y textos formateados."""
    c = normalizar(codigo)
    if not c:
        return None
    g = GRUPOS[c]
    nmin, nmax = g["niveles"]
    dmin, dmax = _d(DESTINO_ANUAL[nmin]), _d(DESTINO_ANUAL[nmax])
    anual = _d(g["anual"])
    out = {
        "codigo": c, "nombre": g["nombre"], "ancla": g["ancla"], "titulacion": g["titulacion"],
        "mensual": _d(g["mensual"]), "extra": _d(g["extra"]), "anual": anual,
        "anual_12": _d(g["mensual"]) * 12,
        "trienio_mensual": _d(g["trienio_mensual"]), "trienio_extra": _d(g["trienio_extra"]),
        "trienio_anual": _d(g["trienio_anual"]),
        "nivel_min": nmin, "nivel_max": nmax,
        "destino_min": dmin, "destino_max": dmax,
        "total_min": anual + dmin, "total_max": anual + dmax,
        "niveles_fuente": g["niveles_fuente"],
        "url": url_sueldos_grupo(c), "anio": FUENTE["anio"],
    }
    for k in ("mensual", "extra", "anual", "anual_12", "trienio_mensual", "trienio_anual",
              "destino_min", "destino_max", "total_min", "total_max"):
        out[k + "_txt"] = euros(out[k])
    return out


def comprobar_aritmetica() -> list[str]:
    """Errores de coherencia entre las cifras (vacío si todo cuadra)."""
    errores = []
    for c in ORDEN:
        g = GRUPOS[c]
        if _d(g["mensual"]) * 12 + 2 * _d(g["extra"]) != _d(g["anual"]):
            errores.append(f"{c}: 12 mensualidades + 2 extras ≠ total anual")
        if _d(g["trienio_mensual"]) * 12 + 2 * _d(g["trienio_extra"]) != _d(g["trienio_anual"]):
            errores.append(f"{c}: trienio 12 + 2 extras ≠ trienio anual")
        r = resumen_grupo(c)
        if r["total_min"] != r["anual"] + r["destino_min"] or r["total_max"] != r["anual"] + r["destino_max"]:
            errores.append(f"{c}: total sin específico mal sumado")
        if not r["nivel_min"] < r["nivel_max"]:
            errores.append(f"{c}: intervalo de niveles invertido")
    return errores


def _nb(s: str) -> str:
    """Importe sin cortes de línea dentro de la cifra."""
    return s.replace(" ", "\u00a0")


def _rango(a: str, b: str) -> str:
    return _nb(a) if a == b else f"{_nb(a)} – {_nb(b)}"


def _etiqueta_corta(c: str) -> str:
    return "AP" if c == "AP" else c


def tabla_basicas_html(esc=str) -> str:
    """Tabla de retribuciones básicas (4 columnas): Grupo / Base anual /
    Paga extra / Trienio anual. Reutilizable por PR-E4."""
    filas = []
    for c in ORDEN:
        r = resumen_grupo(c)
        filas.append(
            f'<tr><th scope="row"><a href="#{r["ancla"]}">{esc(_etiqueta_corta(c))}</a></th>'
            f'<td>{_nb(r["anual_txt"])}</td><td>{_nb(r["extra_txt"])}</td><td>{_nb(r["trienio_anual_txt"])}</td></tr>')
    return ('<div class="em-sueldos-tabla"><table class="em-sueldos-t">'
            '<caption>Retribuciones básicas brutas de 2026</caption>'
            '<thead><tr><th scope="col">Grupo</th><th scope="col">Base anual</th>'
            '<th scope="col">Paga extra</th><th scope="col">Trienio anual</th></tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table></div>')


def tabla_destino_html(esc=str) -> str:
    """Tabla de complemento de destino y total sin específico (4 columnas)."""
    filas = []
    for c in ORDEN:
        r = resumen_grupo(c)
        filas.append(
            f'<tr><th scope="row"><a href="#{r["ancla"]}">{esc(_etiqueta_corta(c))}</a></th>'
            f'<td>{r["nivel_min"]}–{r["nivel_max"]}</td>'
            f'<td>{_rango(r["destino_min_txt"], r["destino_max_txt"])}</td>'
            f'<td>{_rango(r["total_min_txt"], r["total_max_txt"])}</td></tr>')
    return ('<div class="em-sueldos-tabla"><table class="em-sueldos-t">'
            '<caption>Complemento de destino y total anual sin complemento específico (2026)</caption>'
            '<thead><tr><th scope="col">Grupo</th><th scope="col">Niveles</th>'
            '<th scope="col">Destino anual</th><th scope="col">Total sin específico</th></tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table></div>')


def bloque_grupo_html(codigo: str, esc=str) -> str:
    """Sección de un grupo con su ancla: cifras oficiales en una lista de datos."""
    r = resumen_grupo(codigo)
    if not r:
        return ""
    c = r["codigo"]
    nombre = r["nombre"] if c != "AP" else "Agrupaciones profesionales (antiguo grupo E)"
    niveles_nota = ("intervalo de la Administración del Estado" if r["niveles_fuente"] == "rdl6/2023"
                    else "intervalo del grupo E en el Real Decreto 364/1995")
    return (
        f'<section class="em-sueldos-grupo" aria-labelledby="{r["ancla"]}">'
        f'<h3 id="{r["ancla"]}">{esc(nombre)}</h3>'
        f'<p>{esc("Sin requisito de titulación (antiguo grupo E)." if c == "AP" else "Para entrar se pide, como regla general, " + r["titulacion"] + ".")}</p>'
        '<dl class="em-sueldos-dl">'
        f'<dt>Sueldo base mensual</dt><dd>{r["mensual_txt"]} (12 pagas al año: {r["anual_12_txt"]})</dd>'
        f'<dt>Paga extra</dt><dd>{_nb(r["extra_txt"])} de sueldo base en cada una de las 2 pagas extra</dd>'
        f'<dt>Sueldo base anual</dt><dd>{_nb(r["anual_txt"])} (14 pagas)</dd>'
        f'<dt>Trienio</dt><dd>{r["trienio_mensual_txt"]} al mes; {_nb(r["trienio_anual_txt"])} al año por cada trienio</dd>'
        f'<dt>Niveles de destino</dt><dd>{r["nivel_min"]} a {r["nivel_max"]} ({niveles_nota})</dd>'
        f'<dt>Complemento de destino anual</dt><dd>{_rango(r["destino_min_txt"], r["destino_max_txt"])}</dd>'
        f'<dt>Total anual sin específico</dt><dd>{_rango(r["total_min_txt"], r["total_max_txt"])}</dd>'
        '</dl></section>')
