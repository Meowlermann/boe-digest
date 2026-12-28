"""Estado único de la legislatura (PR-U1, tanda urgente, 28-12-2026).

Un solo interruptor, ESTADO_LEGISLATURA, decide los textos que dependen del
momento parlamentario: el aviso de legislatura de /diputados/ y de las 52
fichas de provincia, el buscador de /diputados/, la nota del hemiciclo, el
bloque de Cortes de la portada y de las ediciones, el bloque de arriba de la
portada, la línea y el menú de la campaña del 29-N, el aviso de
/elecciones/2026/ y la entradilla del panel de decretos-ley.

Estados:
  disueltas     Cortes disueltas (del 6-10-2026 al 23-12-2026).
  constituidas  las nuevas Cortes se han constituido; aún no hay Gobierno
                investido ni proclamación publicada de electos.
  investidura   periodo de investidura.
  ordinaria     legislatura en marcha.

Frases temporales: cada frase de transición que se publica declara aquí su
fecha límite `valido_hasta`. tools/verificar.py falla (grave) si hoy es
posterior a esa fecha, sin leer el español de la frase. Así una frase de
transición no puede quedarse publicada cuando ya no vale.

Sin red, sin dependencias y sin nombres que no estén en fuente oficial.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from congreso_datos import LEG_NOMBRE

DISUELTAS = "disueltas"
CONSTITUIDAS = "constituidas"
INVESTIDURA = "investidura"
ORDINARIA = "ordinaria"
ESTADOS = (DISUELTAS, CONSTITUIDAS, INVESTIDURA, ORDINARIA)

# Estado actual. Cambiar solo aquí.
ESTADO_LEGISLATURA = CONSTITUIDAS

NUEVA = "XVI Legislatura"
FECHA_CONSTITUCION = "23 de diciembre de 2026"
RD_DISOLUCION_URL = "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-20742"


def estado(valor: str | None = None) -> str:
    e = ESTADO_LEGISLATURA if valor is None else valor
    if e not in ESTADOS:
        raise ValueError(f"estado de legislatura desconocido: {e!r}")
    return e


def disuelta(valor: str | None = None) -> bool:
    return estado(valor) == DISUELTAS


def campana_29n(valor: str | None = None) -> bool:
    """La campaña del 29-N (línea en la portada y «Elecciones 29-N» en el
    menú) solo tiene sentido con las Cortes disueltas."""
    return disuelta(valor)


def _enlace_rd(texto: str = "Real Decreto 806/2026 en el BOE") -> str:
    return (f'<a href="{RD_DISOLUCION_URL}" rel="noopener" target="_blank">'
            f'{texto}</a>')


# --- proclamación de la JEC ---------------------------------------------------

def proclamacion() -> tuple[bool, bool]:
    """(Congreso, Senado): qué copias válidas de la proclamación de la JEC hay
    cargadas. Sin fichero, (False, False)."""
    congreso = senado = False
    try:
        import resultados_29n as rs
        congreso = bool(rs.cargar())
    except Exception:                                          # noqa: BLE001
        pass
    try:
        import senadores as sn
        senado = bool(sn.cargar())
    except Exception:                                          # noqa: BLE001
        pass
    return congreso, senado


def frase_publicada(congreso: bool, senado: bool) -> str:
    if congreso and senado:
        return ("La Junta Electoral Central ha publicado en el BOE la proclamación oficial de "
                "diputados y senadores electos.")
    if congreso:
        return "La Junta Electoral Central ha publicado en el BOE la proclamación oficial de diputados electos."
    if senado:
        return ("La Junta Electoral Central ha publicado en el BOE la proclamación oficial de "
                "senadores electos.")
    return ""


# --- aviso de legislatura (/diputados/, fichas de diputado, grupo y provincia) --

def frase_constitucion(valor: str | None = None, procl: tuple | None = None) -> str:
    e = estado(valor)
    if e == DISUELTAS:
        return (f"Estos datos son de los diputados de la {LEG_NOMBRE}. "
                f"La sesión constitutiva de las Cortes de la {NUEVA} está fijada "
                f"para el {FECHA_CONSTITUCION}. ")
    congreso, senado = proclamacion() if procl is None else procl
    archivo = (f"Las 350 fichas de diputados publicadas corresponden a la {LEG_NOMBRE} "
               "(archivo), a la espera de la proclamación oficial de electos por la "
               "Junta Electoral Central en el BOE. ")
    if congreso or senado:
        archivo = (f"Las 350 fichas de diputados publicadas corresponden a la {LEG_NOMBRE} (archivo). "
                   + frase_publicada(congreso, senado) + " ")
    elif e == ORDINARIA:
        archivo = (f"Las 350 fichas de diputados publicadas corresponden a la {LEG_NOMBRE} "
                   "(archivo). ")
    return (f"Las Cortes de la {NUEVA} se constituyeron el {FECHA_CONSTITUCION}. " + archivo)


def etiqueta_aviso(valor: str | None = None) -> str:
    e = estado(valor)
    return {
        DISUELTAS: "Legislatura disuelta.",
        CONSTITUIDAS: f"{NUEVA} constituida.",
        INVESTIDURA: f"{NUEVA}: investidura.",
        ORDINARIA: f"{NUEVA}.",
    }[e]


def aviso_legislatura(valor: str | None = None, procl: tuple | None = None) -> str:
    return ('<p class="aviso-leg" role="note"><b>' + etiqueta_aviso(valor) + '</b> '
            + frase_constitucion(valor, procl) + _enlace_rd(etiqueta_decreto_aviso(valor)) + '</p>')


def etiqueta_buscador(valor: str | None = None) -> str:
    """Lo que va tras «Busca a tus diputados ·» en /diputados/."""
    if disuelta(valor):
        return f"{LEG_NOMBRE} (disuelta)"
    return f"{LEG_NOMBRE} (archivo) · {NUEVA} constituida"


# --- hemiciclo (portada y /diputados/) ---------------------------------------

def nota_hemiciclo(n: int, reparto: str, valor: str | None = None) -> str:
    """Nota bajo el hemiciclo de /diputados/ cuando se colorean los miembros
    de la Diputación Permanente."""
    if disuelta(valor):
        return (f'<p class="destacado nota-dp"><b>Cortes disueltas.</b> Desde el 6 de octubre de 2026 '
                f'(Real Decreto 806/2026) no hay Pleno: hasta que se constituya la nueva Cámara, la '
                f'<b>Diputación Permanente</b> ejerce sus funciones. En color, sus {n} miembros '
                f'({reparto}); atenuados, el resto de los 350 diputados de la {LEG_NOMBRE}, '
                f'cuyas fichas y votaciones se conservan.</p>')
    return (f'<p class="destacado nota-dp"><b>Archivo de la {LEG_NOMBRE}.</b> Este hemiciclo es el de la '
            f'{LEG_NOMBRE}. En color, los {n} miembros ({reparto}) de la Diputación Permanente, que ejerció '
            f'las funciones del Congreso mientras las Cortes estuvieron disueltas, del 6 de octubre al '
            f'{FECHA_CONSTITUCION} (Real Decreto 806/2026); atenuados, el resto de los 350 diputados de la '
            f'{LEG_NOMBRE}, cuyas fichas y votaciones se conservan como archivo. Las Cortes de la {NUEVA} '
            f'se constituyeron el {FECHA_CONSTITUCION}.</p>')


def pie_hemiciclo_portada(con_dp: bool, valor: str | None = None) -> str | None:
    """Pie del hemiciclo de la portada. None: se usa el pie de siempre."""
    if not con_dp:
        return None
    if disuelta(valor):
        return ("Cortes disueltas: en color, los miembros de la Diputación Permanente, que ejerce "
                "las funciones del Congreso hasta que se constituya la nueva Cámara.")
    return (f"Archivo de la {LEG_NOMBRE}: en color, los miembros de la Diputación Permanente, que ejerció "
            f"las funciones del Congreso mientras las Cortes estuvieron disueltas.")


def rotulo_archivo_portada(valor: str | None = None) -> str:
    """Rótulo de la sección de parlamentarios de la portada."""
    if disuelta(valor):
        return ""
    return (f'<p class="aside-note rotulo-archivo"><b>Archivo de la {LEG_NOMBRE}.</b> '
            f'El hemiciclo, las cifras y las últimas votaciones de esta sección son de la {LEG_NOMBRE}. '
            f'Las Cortes de la {NUEVA} se constituyeron el {FECHA_CONSTITUCION}.</p>')


# --- bloque de Cortes (portada y ediciones) ----------------------------------

def bloque_cortes_transicion(enlace_rd: str, literal: str, valor: str | None = None) -> str | None:
    """Texto del bloque de Cortes desde la disolución. None con las Cortes
    disueltas: se mantiene el texto de siempre. `enlace_rd` es el enlace ya
    pintado al Real Decreto 806/2026 y `literal` su referencia."""
    if disuelta(valor):
        return None
    return ('<p class="cortes-disueltas cortes-constituidas"><b>' + NUEVA + ' constituida.</b> '
            f'Las Cortes de la {NUEVA} se constituyeron el {FECHA_CONSTITUCION}. Antes, el '
            f'{enlace_rd} ({literal}) disolvió las Cortes de la {LEG_NOMBRE}. '
            'Los decretos-leyes los convalida o deroga el Pleno del Congreso. '
            f'<a href="/diputados/">Diputados de la {LEG_NOMBRE} (archivo)&nbsp;→</a></p>')


# --- bloque de arriba de la portada ------------------------------------------

def bloque_portada(valor: str | None = None) -> str | None:
    """Sustituye al escaparate «¿Qué votó tu diputado?» del último pleno de
    la XV. None con las Cortes disueltas: se mantiene el escaparate."""
    e = estado(valor)
    if e == DISUELTAS:
        return None
    congreso, senado = proclamacion()
    if congreso or senado:
        espera = " " + frase_publicada(congreso, senado)
    elif e == ORDINARIA:
        espera = ""
    else:
        espera = (" La proclamación oficial de electos por la Junta Electoral Central "
                  "en el BOE está pendiente.")
    return ('<section class="leg-portada" aria-labelledby="leg-h">'
            f'<p class="leg-k">{NUEVA}</p>'
            f'<h2 id="leg-h" class="leg-h">Las Cortes de la {NUEVA} se constituyeron el '
            f'{FECHA_CONSTITUCION}</h2>'
            f'<p class="leg-d">Las 350 fichas de diputados publicadas corresponden a la {LEG_NOMBRE} '
            f'(archivo).{espera}</p>'
            '<ul class="leg-accesos">'
            '<li><a href="#h-boe">El BOE de hoy&nbsp;→</a></li>'
            '<li><a href="/normas/">Normas, una a una&nbsp;→</a></li>'
            '<li><a href="/empleo/">Empleo público&nbsp;→</a></li>'
            '<li><a href="/elecciones/2026/">Elecciones del 29-N: candidaturas por provincia&nbsp;→</a></li>'
            '<li><a href="/investidura/">Investidura y Gobierno en funciones&nbsp;→</a></li>'
            '</ul></section>')


# --- elecciones ---------------------------------------------------------------

def aviso_elecciones(aviso_noche: str, valor: str | None = None) -> str:
    """Aviso de /elecciones/2026/ y de sus páginas por circunscripción."""
    if disuelta(valor):
        return aviso_noche
    return ('<p class="elec-aviso"><b>Resultados oficiales:</b> pendientes de la JEC en el BOE.'
            + mencion_constitucion_elecciones(valor) + '</p>')


def aviso_elecciones_publicado(resultados: dict, circ: str | None = None,
                               valor: str | None = None) -> str:
    """Aviso cuando la proclamación del Congreso ya está cargada."""
    import html
    import resultados_29n as rs
    f = resultados["fuente"]
    enlace = f'<a href="{html.escape(rs.url_boe(f["id"]), quote=True)}">BOE</a>'
    texto = f'<p class="elec-aviso"><b>Resultados oficiales:</b> publicados por la JEC en el {enlace}.'
    if circ is not None and not rs.hay_bloque(resultados, circ):
        texto += " Esta página no incluye los resultados de esta circunscripción; se pueden consultar en el BOE."
    elif circ is None:
        import elecciones as el
        datos = el.cargar() or {"circunscripciones": []}
        faltan = [c for c in datos["circunscripciones"]
                  if not rs.hay_bloque(resultados, c["circunscripcion"])]
        if faltan:
            texto += (f" Esta web no incluye los resultados de {len(faltan)} "
                      f'{"circunscripción" if len(faltan) == 1 else "circunscripciones"}; '
                      "se pueden consultar en el BOE.")
    return texto + mencion_constitucion_elecciones(valor) + "</p>"


def despues(valor: str | None = None) -> bool:
    """Estados posteriores a la constitución de las nuevas Cortes."""
    return not disuelta(valor)


def mencion_constitucion_elecciones(valor: str | None = None) -> str:
    """Frase para /elecciones/2026/ junto al aviso de resultados."""
    if not despues(valor):
        return ""
    return (f" Las Cortes de la {NUEVA} se constituyeron el {FECHA_CONSTITUCION}. "
            f"Las 350 fichas de diputados publicadas corresponden a la {LEG_NOMBRE} (archivo).")


def etiqueta_decreto_aviso(valor: str | None = None) -> str:
    """Texto del enlace al RD 806/2026 tras el aviso de legislatura. Después de
    la constitución, el aviso ya acaba en «en el BOE»: el enlace dice qué es."""
    if disuelta(valor):
        return "Real Decreto 806/2026 en el BOE"
    return "Real Decreto 806/2026, de disolución y convocatoria"


def resultados_pendientes(valor: str | None = None) -> bool:
    """Tras el 29-N, mientras no haya proclamación cargada, el aviso dice que
    los resultados oficiales están pendientes."""
    return not disuelta(valor)


# --- decretos-ley -------------------------------------------------------------

def entradilla_decretos_ley(valor: str | None = None) -> str:
    organo = ("el Congreso (con las Cortes disueltas, su Diputación Permanente)" if disuelta(valor)
              else "el Pleno del Congreso")
    return ("Qué ha pasado con cada decreto-ley que el Gobierno aprueba sin pasar antes por las Cortes: "
            f"{organo} tiene que convalidarlo o "
            "derogarlo. Desde el 14/2026 hasta el más reciente. El estado sale de la ficha del expediente "
            "en el Congreso o, si aún no la hay, de la resolución publicada en el BOE; si no hay ninguna "
            "de las dos, se dice.")


# --- /investidura/ -------------------------------------------------------------

ENLACE_INVESTIDURA = ('<p class="inv-acceso"><a href="/investidura/">'
                      'Investidura y Gobierno en funciones&nbsp;→</a></p>')

# Rondas, propuestas y votaciones de investidura de la XVI Legislatura.
# Solo hitos con fuente oficial concreta: (fecha ISO, texto, URL oficial, rótulo).
# Se añaden a mano en una PR; aquí no se deduce nada de otras fuentes.
HITOS_INVESTIDURA: tuple = ()

# Las fechas valido_hasta de /investidura/ son revisiones editoriales. No son
# plazos constitucionales ni se publican en la web.


def estado_investidura(valor: str | None = None) -> list[str]:
    """Frases temporales sobre la investidura, según el estado único."""
    e = estado(valor)
    if e == DISUELTAS:
        return ["Las Cortes están disueltas.",
                "Sin candidato propuesto oficialmente todavía."]
    if e == CONSTITUIDAS:
        return ["Sin candidato propuesto oficialmente todavía.",
                "Esta web no tiene registradas rondas de consultas ni votaciones de investidura."
                if not HITOS_INVESTIDURA else
                "Las rondas, propuestas y votaciones con fuente oficial figuran en la cronología."]
    if e == INVESTIDURA:
        return ["La XVI Legislatura está en periodo de investidura.",
                "Las rondas, propuestas y votaciones con fuente oficial figuran en la cronología."
                if HITOS_INVESTIDURA else
                "Esta web todavía no tiene registrada una propuesta de candidato ni una votación de investidura."]
    return ["La XVI Legislatura está en funcionamiento ordinario."]


def estado_gobierno(valor: str | None = None) -> str:
    e = estado(valor)
    if e == ORDINARIA:
        return ""
    return ("Tras las elecciones generales del 29 de noviembre de 2026, el Gobierno cesante "
            "continúa en funciones hasta la toma de posesión del nuevo Gobierno.")


# --- frases temporales --------------------------------------------------------

@dataclass(frozen=True)
class FraseTemporal:
    clave: str                 # identificador estable
    estados: tuple             # estados en los que la frase se publica
    valido_hasta: dt.date      # último día en que la frase puede publicarse
    donde: str                 # páginas donde aparece


# La Junta Electoral Central publica en el BOE los resultados generales en el
# periodo de cuarenta días desde la votación (LOREG, art. 108.6): desde el
# 29-11-2026, hasta el 8-1-2027. Margen hasta el 31-1-2027.
LIMITE_PROCLAMACION = dt.date(2027, 1, 31)

FRASES_TEMPORALES = (
    FraseTemporal("aviso-legislatura-espera-proclamacion", (CONSTITUIDAS, INVESTIDURA),
                  LIMITE_PROCLAMACION,
                  "aviso de legislatura en /diputados/, fichas de diputado, grupo y provincia"),
    FraseTemporal("portada-espera-proclamacion", (CONSTITUIDAS, INVESTIDURA),
                  LIMITE_PROCLAMACION, "bloque de arriba de la portada"),
    FraseTemporal("elecciones-resultados-pendientes", (CONSTITUIDAS, INVESTIDURA, ORDINARIA),
                  LIMITE_PROCLAMACION, "/elecciones/2026/ y sus 52 páginas por circunscripción"),
    FraseTemporal("investidura-sin-candidato", (DISUELTAS, CONSTITUIDAS),
                  dt.date(2027, 1, 31), "/investidura/: candidato, rondas y votaciones"),
    FraseTemporal("investidura-en-periodo", (INVESTIDURA,),
                  dt.date(2027, 1, 31), "/investidura/: periodo de investidura"),
    FraseTemporal("investidura-gobierno-en-funciones", (DISUELTAS, CONSTITUIDAS, INVESTIDURA),
                  dt.date(2027, 1, 31), "/investidura/: Gobierno en funciones"),
    FraseTemporal("constitucion-fijada", (DISUELTAS,), dt.date(2026, 12, 23),
                  "aviso de legislatura mientras las Cortes estaban disueltas"),
)


def frases_caducadas(hoy: dt.date, valor: str | None = None,
                     frases: tuple = FRASES_TEMPORALES, procl: tuple | None = None) -> list:
    """Frases publicadas en el estado dado cuya fecha límite ya pasó.
    Con la proclamación cargada, las frases de espera ya no se publican."""
    e = estado(valor)
    caducadas = [f for f in frases if e in f.estados and hoy > f.valido_hasta]
    espera = {"aviso-legislatura-espera-proclamacion", "portada-espera-proclamacion",
              "elecciones-resultados-pendientes"}
    if any(f.clave in espera for f in caducadas):
        congreso, senado = proclamacion() if procl is None else procl
        retiradas = set()
        if congreso:
            retiradas.add("elecciones-resultados-pendientes")
        if congreso or senado:
            retiradas.update({"aviso-legislatura-espera-proclamacion", "portada-espera-proclamacion"})
        caducadas = [f for f in caducadas if f.clave not in retiradas]
    return caducadas
