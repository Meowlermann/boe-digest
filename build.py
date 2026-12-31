#!/usr/bin/env python3
"""
La Tercera Cámara — pipeline diario.

Se ejecuta en GitHub Actions. Hace tres cosas:

  1. RECOLECTA   el sumario del BOE del día y las publicaciones oficiales
                 del Congreso (BOCG y Diarios de Sesiones). El Senado está
                 fuera de la automatización: ver SENADO_ACTIVO.
  2. REDACTA     titulares y artículos. Si hay un modelo configurado (cualquier
                 proveedor compatible con la API de OpenAI) lo usa; si no, cae a
                 una redacción determinista que nunca inventa hechos.
  3. RENDERIZA   data/*.json -> index.html con la plantilla template.html.

Principios de diseño:
  - El sitio NUNCA debe romperse. Si la recolección falla, se conserva lo
    publicado y se deja constancia.
  - El trabajo curado a mano NUNCA se pierde: lo que haya en curated/ se
    fusiona por encima de lo generado automáticamente.
  - Cada ejecución deja un diagnóstico en debug/last-run.json.

Uso:
    python build.py              # recolecta el día de hoy y renderiza
    python build.py --render     # solo renderiza desde data/*.json
    python build.py --date 2026-09-17
    python build.py --render --sin-red   # integración continua: sin ninguna petición HTTP
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import html as html_mod
import json
import os
import pathlib
import re
from collections import Counter
import sys
import time
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

import robots_boe
import referencias_boe
import titulos_norma
from congreso_datos import INICIO_LEG, LEG_NOMBRE, LEG_NUMERO, LEG_ROMANO
import legislatura

ROOT = pathlib.Path(__file__).parent
DATA_DIR = ROOT / "data"
CURATED_DIR = ROOT / "curated"
DEBUG_DIR = ROOT / "debug"
TEMPLATE = ROOT / "template.html"
TEMPLATE_EDICION = ROOT / "template_edicion.html"
TEMPLATE_ARCHIVO = ROOT / "template_archivo.html"
OUTPUT = ROOT / "index.html"
EDICIONES_DIR = ROOT / "ediciones"
NORMAS_DIR = ROOT / "normas"
TEMAS_DIR = ROOT / "temas"
DIPUTADOS_DIR = ROOT / "diputados"
DATOS_DIR = ROOT / "datos"
PLAZOS_DIR = ROOT / "plazos"
BUSCAR_DIR = ROOT / "buscar"
MAPA_DIR = ROOT / "mapa"
RANKINGS_DIR = ROOT / "rankings"
PREGUNTAS_DIR = ROOT / "preguntas"
EMPLEO_DIR = ROOT / "empleo"
ELECCIONES_DIR = ROOT / "elecciones" / "2026"   # tanda E2: candidaturas del 29-N
SESIONES_DIR = ROOT / "sesiones"
PERSONAS_DIR = ROOT / "personas"
NOMBRAMIENTOS_DIR = ROOT / "nombramientos"
TRAMITACION_DIR = ROOT / "tramitacion"
SEGUIMIENTO_DIR = ROOT / "seguimiento"
PROVINCIAS_DIR = ROOT / "provincias"
SEMANA_DIR = ROOT / "semana"
TEMPLATE_NORMA = ROOT / "template_norma.html"
FEED_FILE = ROOT / "feed.xml"
FEED_ALIAS = ("rss.xml", "index.xml")      # copias idénticas de feed.xml

SITE_URL = "https://terceracamara.es/"
# Imagen por defecto para compartir (og:image, twitter:image y `image` del
# JSON-LD). PNG estático de 1200x630 generado una vez con tools/generar_og.py.
OG_IMAGE = f"{SITE_URL}assets/og-default.png"
MAX_DAYS = 30
MAX_FEED_ITEMS = 20

# IndexNow: avisa a Bing, Yandex, Seznam, Naver, Yep e Internet Archive de las
# URLs que han cambiado, sin cuenta ni verificación. El fichero de clave vive en
# la raíz del dominio, así que alcanza a cualquier URL del sitio. (Google no participa: ahí hace falta Search
# Console, porque retiró el ping de sitemaps en 2023.)
INDEXNOW_KEY = "d29eac49b00fed8432cc6c405d618f35"
INDEXNOW_HOST = "terceracamara.es"
INDEXNOW_JSON = ROOT / "indexnow.json"      # sin versionar: lo publica el workflow con curl
INDEXNOW_TOPE = 1000                       # máximo de URLs por aviso
# Repintado (--render, tras fusionar código en main): páginas clave que se avisan
# siempre, junto con sitemap-prioritario.xml y sitemap-empleo.xml.
INDEXNOW_CLAVE_REPINTADO = (
    "", "diputados/", "elecciones/2026/", "investidura/", "empleo/",
    "empleo/sueldos-funcionarios.html", "normas/", "pensiones/",
)
REPINTADO = False                          # True con --render (publicar.yml, modo render)
REQUEST_TIMEOUT = 45

# Cabeceras de navegador real: las webs del Congreso y del Senado rechazan
# con 403 a los clientes que se identifican como script.
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "application/pdf;q=0.9,image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
}

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
MES_ABBR = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN",
            "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]

DIAG: dict = {"inicio": dt.datetime.now(dt.timezone.utc).isoformat(), "peticiones": []}


def log(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Modo sin red (--sin-red): para la integración continua y las pruebas
# ---------------------------------------------------------------------------
#
# Con --sin-red ninguna petición HTTP sale del proceso: get() y post() lanzan
# SinRed antes de abrir sesión, y como red de seguridad se sustituye
# requests.Session.request, que es por donde pasan también requests.get/post
# de redaccion.py y de la capa LLM. Cada sección ya está en su try/except, así
# que lo que dependa de red se salta con su log(), igual que ante un fallo.
# Con --render --sin-red el sitio se regenera entero desde data/ y state/.

SIN_RED = False
# --sitio-completo: pintar todas las ediciones y normas, no solo la ventana
# (la web se publica como artefacto y no queda nada en el disco entre pases).
SITIO_COMPLETO = False


class SinRed(RuntimeError):
    """Se intentó una petición HTTP en modo --sin-red."""


def _comprobar_red(url: str) -> None:
    if SIN_RED:
        raise SinRed(f"modo sin red: no se pide {url}")


def activar_sin_red() -> None:
    """Corta toda la red de este proceso. No tiene vuelta atrás."""
    global SIN_RED
    SIN_RED = True

    def _bloqueada(self, method, url, *args, **kwargs):     # noqa: ANN001
        raise SinRed(f"modo sin red: no se pide {method} {url}")

    requests.sessions.Session.request = _bloqueada
    log("modo sin red: cualquier petición HTTP lanzará SinRed")


def post(url: str, data: dict, tries: int = 2) -> requests.Response | None:
    """POST tolerante, para el buscador de iniciativas del Congreso (el listado
    de preguntas escritas solo se sirve por POST). Mismo trato que get()."""
    _comprobar_red(url)
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
    if host == "www.boe.es" and not _boe_permitido(url):
        log(f"  {url} está excluida por el robots.txt del BOE ({robots_boe.origen}); no se pide")
        DIAG["peticiones"].append({"url": url, "status": "robots.txt"})
        return None
    if host in _BLOQUEADOS:
        return None
    s = sesion_para(url)
    for intento in range(1, tries + 1):
        try:
            r = s.post(url, data=data, timeout=REQUEST_TIMEOUT)
            if r.status_code == 200:
                DIAG["peticiones"].append({"url": url, "status": 200, "bytes": len(r.content)})
                return r
            log(f"  {r.status_code} en POST {url}")
            if r.status_code in (403, 404, 410):
                break
        except Exception as exc:                              # noqa: BLE001
            log(f"  error en POST {url}: {exc}")
        if intento < tries:
            time.sleep(2 * intento)
    DIAG["peticiones"].append({"url": url, "status": "fallo POST"})
    return None


# ---------------------------------------------------------------------------
# Capa de red — con calentamiento de sesión y cookies
# ---------------------------------------------------------------------------

_sesiones: dict[str, requests.Session] = {}


def sesion_para(url: str) -> requests.Session:
    """Una sesión por dominio. La primera vez visita la home para coger cookies."""
    _comprobar_red(url)
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
    if host in _sesiones:
        return _sesiones[host]
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        s.get(f"https://{host}/", timeout=REQUEST_TIMEOUT)
        log(f"  sesión iniciada en {host}")
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudo calentar la sesión de {host}: {exc}")
    _sesiones[host] = s
    return s


_BLOQUEADOS: set[str] = set()


# Respeto al robots.txt del BOE (TC-023): toda petición a www.boe.es pasa por
# aquí. Se descarga el robots.txt vivo una vez por ejecución; si no responde,
# vale el extracto commiteado (tools/robots_boe.txt). Entre dos peticiones al
# BOE hay al menos PAUSA_MINIMA_BOE segundos.
PAUSA_MINIMA_BOE = 1.0
_ultima_boe = 0.0


def _boe_permitido(url: str) -> bool:
    global _ultima_boe
    if robots_boe._reglas is None:
        try:
            r = sesion_para(robots_boe.URL_ROBOTS).get(robots_boe.URL_ROBOTS, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            robots_boe.cargar(r.text, "robots.txt vivo")
        except Exception as exc:                              # noqa: BLE001
            log(f"  robots.txt del BOE no disponible ({exc}); uso el extracto commiteado")
            robots_boe.cargar()
    if not robots_boe.permitido(url):
        return False
    espera = PAUSA_MINIMA_BOE - (time.monotonic() - _ultima_boe)
    if espera > 0:
        time.sleep(espera)
    _ultima_boe = time.monotonic()
    return True


def get(url: str, tries: int = 3, referer: str | None = None,
        headers: dict | None = None) -> requests.Response | None:
    """GET tolerante. Devuelve None en vez de reventar, y anota el diagnóstico.

    En modo --sin-red lanza SinRed (ver activar_sin_red)."""
    _comprobar_red(url)
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
    if host == "www.boe.es" and not _boe_permitido(url):
        log(f"  {url} está excluida por el robots.txt del BOE ({robots_boe.origen}); no se pide")
        DIAG["peticiones"].append({"url": url, "status": "robots.txt"})
        return None
    if host in _BLOQUEADOS:
        # Ya nos ha denegado el acceso en esta ejecución: no insistimos.
        log(f"  {host} ya denegó el acceso; no se reintenta")
        return None
    s = sesion_para(url)
    ultimo = None
    for intento in range(1, tries + 1):
        try:
            cab = dict(headers or {})
            if referer:
                cab["Referer"] = referer
            r = s.get(url, timeout=REQUEST_TIMEOUT, headers=cab, allow_redirects=True)
            ultimo = r.status_code
            if r.status_code == 200:
                DIAG["peticiones"].append({"url": url, "status": 200, "bytes": len(r.content)})
                return r
            log(f"  {r.status_code} en {url}")
            if r.status_code == 403:
                _BLOQUEADOS.add(re.sub(r"^https?://([^/]+).*$", r"\1", url))
            if r.status_code == 403 and "403" not in DIAG:
                # Guardamos una muestra del bloqueo: sirve para saber qué WAF responde
                DIAG["403"] = {
                    "url": url,
                    "server": r.headers.get("Server", ""),
                    "via": r.headers.get("Via", ""),
                    "set_cookie": r.headers.get("Set-Cookie", "")[:200],
                    "cuerpo": re.sub(r"\s+", " ", r.text[:400]),
                }
            if r.status_code in (404, 410):
                break
        except Exception as exc:                              # noqa: BLE001
            ultimo = str(exc)[:120]
            log(f"  error en {url}: {exc}")
        if intento < tries:
            time.sleep(2 * intento)
    DIAG["peticiones"].append({"url": url, "status": ultimo})
    return None


# ---------------------------------------------------------------------------
# BOE — recolección y limpieza
# ---------------------------------------------------------------------------

RUIDO = re.compile(
    r"\s*PDF\s*\(\s*(?P<id>BOE-[A-Z]-\d{4}-\d+)?[^)]*\)\s*(?:Otros\s+formatos)?\s*$",
    re.I)
ID_BOE = re.compile(r"BOE-[A-Z]-\d{4}-\d+")


def limpiar_titulo(texto: str) -> tuple[str, str]:
    """Devuelve (título limpio, identificador BOE-A-... si aparece)."""
    ident = ""
    m = ID_BOE.search(texto)
    if m:
        ident = m.group(0)
    limpio = RUIDO.sub("", texto).strip()
    limpio = re.sub(r"\s*PDF\s*\(.*$", "", limpio).strip()
    limpio = re.sub(r"\s*Otros\s+formatos\s*$", "", limpio, flags=re.I).strip()
    limpio = " ".join(limpio.split())
    return limpio, ident


def clave_dedup(titulo: str) -> str:
    return re.sub(r"[^a-z0-9]", "", titulo.lower())[:120]


# Sumario del BOE: API de datos abiertos (TC-023). Antes se leía el HTML de
# /boe/dias/AAAA/MM/DD/index.php, que el robots.txt del BOE excluye para
# algunos días (p. ej. el 2-3-2026). La API devuelve lo mismo en JSON.
API_SUMARIO_BOE = "https://www.boe.es/datosabiertos/api/boe/sumario/{aaaammdd}"
# Enlace para el lector a la portada del día en boe.es (no se descarga).
PORTADA_BOE = "https://www.boe.es/boe/dias/{a}/{m:02d}/{d:02d}/index.php"
# Tipos de disposición que entran en la edición (el resto, anuncios sobre
# todo, se queda fuera). Igual que cuando se leía el HTML.
RE_TIPO_DISPOSICION = re.compile(r"^(Orden|Resolución|Real Decreto|Ley|Ley Orgánica|Acuerdo|"
                                 r"Corrección|Extracto|Circular|Instrucción|Decreto)")


class ErrorApiBoe(Exception):
    """La API del BOE respondió algo que no es un sumario legible."""


def _lista(x):
    return x if isinstance(x, list) else ([x] if x else [])


def _hijos(nodo: dict, clave: str) -> list:
    """Los hijos `clave` de un nodo del sumario. La API a veces los mete en un
    objeto «texto» (contenido mixto pasado a JSON): el 2-3-2026, la Orden
    APA/150/2026 colgaba de departamento.texto.epigrafe y no de
    departamento.epigrafe."""
    texto = nodo.get("texto")
    return _lista(nodo.get(clave)) + (_lista(texto.get(clave)) if isinstance(texto, dict) else [])


def entradas_sumario_api(datos: dict) -> tuple[list[dict], list[str]]:
    """Entradas de un sumario de la API (data.sumario) en el formato de la
    edición, y los números de diario. Mismo filtro y deduplicado que antes:
    solo tipos de RE_TIPO_DISPOSICION, título de 40 caracteres o más, una vez
    por título."""
    entradas: list[dict] = []
    vistos: set[str] = set()
    numeros: list[str] = []
    for diario in _lista(datos.get("diario")):
        numeros.append(str(diario.get("numero", "")))
        for sec in _hijos(diario, "seccion"):
            seccion = " ".join(str(sec.get("nombre", "")).split())
            for dep in _hijos(sec, "departamento"):
                departamento = " ".join(str(dep.get("nombre", "")).split())
                grupos = [(" ".join(str(ep.get("nombre", "")).split()), _hijos(ep, "item"))
                          for ep in _hijos(dep, "epigrafe")]
                grupos.append(("", _hijos(dep, "item")))
                for epigrafe, items in grupos:
                    for it in items:
                        txt = " ".join(str(it.get("titulo", "")).split())
                        if not RE_TIPO_DISPOSICION.match(txt) or len(txt) < 40:
                            continue
                        titulo, ident = limpiar_titulo(txt)
                        ident = it.get("identificador") or ident
                        k = clave_dedup(titulo)
                        if not k or k in vistos:
                            continue
                        vistos.add(k)
                        pdf = it.get("url_pdf") or {}
                        enlace = (pdf.get("texto") if isinstance(pdf, dict) else pdf) or it.get("url_html") or ""
                        if ident and not enlace:
                            enlace = f"https://www.boe.es/diario_boe/txt.php?id={ident}"
                        entradas.append({"seccion": seccion, "dept": departamento, "epigrafe": epigrafe,
                                         "titulo": titulo, "ident": ident, "url": enlace})
    return entradas, numeros


def sumario_boe_api(d: dt.date) -> dict | None:
    """data.sumario de la API para el día `d`; None si ese día no hay BOE (404).
    Lanza ErrorApiBoe si la API falla de otra forma tras los reintentos."""
    url = API_SUMARIO_BOE.format(aaaammdd=d.strftime("%Y%m%d"))
    log(f"BOE: probando {url}")
    r = get(url, tries=3, headers={"Accept": "application/json"})
    if not r:
        estado = (DIAG["peticiones"][-1].get("status") if DIAG.get("peticiones") else None)
        if estado in (404, 410):
            log(f"BOE: no hay sumario del {d.isoformat()} (404)")
            return None
        raise ErrorApiBoe(f"la API de datos abiertos del BOE no respondió para el {d.isoformat()} "
                          f"(último estado: {estado}) en {url}")
    try:
        return r.json()["data"]["sumario"]
    except Exception as exc:                                  # noqa: BLE001
        raise ErrorApiBoe(f"la API del BOE no devolvió un sumario JSON legible en {url}: {exc}") from exc


def fetch_boe(fecha: dt.date, retroceder: bool = True) -> dict | None:
    """Sumario del BOE. Prueba la fecha dada y hasta 3 días hacia atrás.

    Con retroceder=False solo la fecha pedida: el archivo no puede rellenar
    un domingo con el BOE del sábado, que ya tiene su propia edición. Un día
    sin BOE (404) hace retroceder; un fallo de la API corta aquí y se anota
    en el log (no se publica el BOE de otro día como si fuera el de hoy)."""
    for delta in range(0, 4 if retroceder else 1):
        d = fecha - dt.timedelta(days=delta)
        try:
            datos = sumario_boe_api(d)
        except ErrorApiBoe as exc:
            log(f"BOE: ERROR: {exc}")
            DIAG["boe_error"] = str(exc)
            return None
        if datos is None:
            continue
        completo = datos          # sin recortar: empleo.py quiere toda la II.B del día
        if retroceder:
            # El pase diario cita solo el último número del día (como enseñaba
            # index.php); el archivo los junta todos, el ordinario primero.
            diarios = _lista(datos.get("diario"))
            datos = {**datos, "diario": diarios[-1:]}
        entradas, numeros = entradas_sumario_api(datos)
        nums = [int(n) for n in numeros if n.isdigit()]
        num = str(min(nums)) if nums else ""
        url = PORTADA_BOE.format(a=d.year, m=d.month, d=d.day)
        log(f"BOE: {len(entradas)} disposiciones únicas para {d.isoformat()}")
        if entradas:
            return {"fecha_boe": d, "numero": num, "sourceUrl": url, "entradas": entradas,
                    "sumario": completo}
    return None


# ---------------------------------------------------------------------------
# Congreso y Senado
# ---------------------------------------------------------------------------

def pdf_text(url: str, referer: str | None = None, max_chars: int = 120_000) -> str:
    r = get(url, tries=2, referer=referer)
    if not r:
        return ""
    try:
        # Los PDF de contestaciones del Congreso van cifrados con AES y pypdf
        # no los descifra sin `cryptography`: aes_puro lo hace sin dependencias.
        import aes_puro
        aes_puro.activar()
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(r.content))
        partes, total = [], 0
        for page in reader.pages:
            t = page.extract_text() or ""
            partes.append(t)
            total += len(t)
            if total > max_chars:
                break
        return "\n".join(partes)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudo leer el PDF {url}: {exc}")
        return ""


# El Senado contestó que no tiene API ni conexión para la reutilización
# automatizada de sus datos (docs/solicitud-acceso-senado.md), y su web
# devuelve 403 a las IP de GitHub Actions. Mientras sea False no se llama a
# fetch_senado(): serían peticiones condenadas al 403. La función se conserva
# para cuando cambie la situación.
SENADO_ACTIVO = False
NOTA_SENADO_INACTIVO = ("El Senado no ofrece por ahora acceso automatizado a sus datos, "
                        "así que esta sección cubre solo el Congreso.")

SENADO_IDX = ("https://www.senado.es/web/actividadparlamentaria/publicacionesoficiales/"
              "senado/boletinesoficiales/index.html")
SENADO_PDF = f"https://www.senado.es/legis{LEG_NUMERO}/publicaciones/pdf/senado/bocg/BOCG_T_{LEG_NUMERO}_{{n}}.PDF"
ESTADO = ROOT / "state"


def _ancla_senado() -> tuple[int, dt.date]:
    """Último boletín del Senado que se pudo leer, para estimar el siguiente."""
    f = ESTADO / "senado.json"
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            return int(d["numero"]), dt.date.fromisoformat(d["fecha"])
        except Exception:                                     # noqa: BLE001
            pass
    return 459, dt.date(2026, 9, 17)      # comprobado a mano


def _guardar_ancla(numero: int, fecha: dt.date) -> None:
    ESTADO.mkdir(exist_ok=True)
    (ESTADO / "senado.json").write_text(
        json.dumps({"numero": numero, "fecha": fecha.isoformat()}, indent=2),
        encoding="utf-8")


def _numeros_probables(hoy: dt.date) -> list[int]:
    """El Senado publica ~1 boletín por día hábil. Estimamos desde el último conocido."""
    base_n, base_f = _ancla_senado()
    habiles = sum(1 for i in range((hoy - base_f).days)
                  if (base_f + dt.timedelta(days=i + 1)).weekday() < 5)
    estimado = base_n + habiles
    # Probamos alrededor de la estimación, de mayor a menor: el más alto que exista es el actual
    candidatos = list(range(estimado + 2, max(base_n - 1, 0), -1))[:8]
    return candidatos


def fetch_senado() -> list[dict]:
    """Primero el índice; si el WAF lo bloquea, vamos directos al PDF por numeración."""
    docs: list[dict] = []
    hoy = dt.date.today()

    numeros: list[int] = []
    r = get(SENADO_IDX, tries=2)
    if r:
        vistos = {int(m.group(1)) for m in re.finditer(r"BOCG_T_15_(\d+)", r.text, re.I)}
        numeros = sorted(vistos, reverse=True)[:2]
        log(f"Senado: índice legible, boletines {numeros}")
    else:
        numeros = _numeros_probables(hoy)
        log(f"Senado: índice bloqueado; probando por numeración {numeros[:4]}…")
        DIAG["senado_fallback"] = numeros

    for n in numeros:
        url = SENADO_PDF.format(n=n)
        texto = pdf_text(url, referer=SENADO_IDX)
        if texto:
            log(f"Senado: boletín {n} leído ({len(texto)} caracteres)")
            _guardar_ancla(n, hoy)
            docs.append({"tipo": "BOCG Senado", "numero": n, "url": url,
                         "nombre": f"BOCG Senado núm. {n}", "texto": texto,
                         "chamber_hint": "senado"})
            break
        time.sleep(1)

    if not docs:
        log("Senado: no se pudo obtener ningún boletín")
    return docs


# ---------------------------------------------------------------------------
# Clasificación
# ---------------------------------------------------------------------------

REGLAS = [
    ("fiscal", ["hacienda", "tributar", "impuesto", "fiscal", "presupuesto", "banco de españa",
                "cambios del euro", "deuda pública", "tesoro público", "aduana", "iva",
                "irpf", "subvenci", "financiación", "ayudas", "crédito extraordinario"]),
    ("laboral", ["trabajo", "seguridad social", "empleo", "convenio colectivo", "salario",
                 "formación profesional", "aula mentor", "desempleo", "autónomo",
                 "jubilación", "pensiones", "relaciones laborales", "prevención de riesgos"]),
    ("mercantil", ["mercantil", "sociedades", "competencia", "auditoría", "contabilidad",
                   "concursal", "mercado de valores", "consumidores", "empresa",
                   "inversiones estratégicas", "industria"]),
]


def _patron(clave: str) -> re.Pattern:
    """Palabra completa para claves cortas ('iva' no debe casar con 'Universidad');
    prefijo para las largas ('subvenci' casa con 'subvenciones')."""
    fin = r"\b" if len(clave) <= 4 else ""
    return re.compile(r"\b" + re.escape(clave) + fin)


_REGLAS_C = [(cat, [_patron(k) for k in claves]) for cat, claves in REGLAS]


def clasificar(*textos: str) -> str:
    bajo = " ".join(t for t in textos if t).lower()
    mejor, puntos_mejor = "otros", 0
    for cat, patrones in _REGLAS_C:
        puntos = sum(1 for p in patrones if p.search(bajo))
        if puntos > puntos_mejor:
            mejor, puntos_mejor = cat, puntos
    return mejor


# ---------------------------------------------------------------------------
# Redacción determinista (sin modelo)
# ---------------------------------------------------------------------------

SEPARADORES = [", por la que se ", ", por el que se ", ", por los que se ",
               ", por la que ", ", por el que ", ", sobre ", ", relativa a ",
               ", de la que ", " por la que se ", " por el que se "]

# Verbo con el que arranca el objeto de la disposición -> gancho del titular.
# El verbo se elimina del objeto para que el titular no se repita a sí mismo
# ("NUEVAS REGLAS PARA: REGULA EL COMITÉ..." queda en "NUEVAS REGLAS PARA EL COMITÉ...").
VERBOS = [
    (r"^crean?\b", "NACE"),
    (r"^regulan?\b", "NUEVAS REGLAS PARA"),
    (r"^modifican?\b", "CAMBIA"),
    # «Concede» a secas no es dinero: casi siempre es una condecoración. Las
    # ayudas y subvenciones tienen su propia regla (_subvencion), que va antes.
    (r"^conceden?\b", "SE CONCEDE"),
    (r"^convocan?\b", "CONVOCATORIA ABIERTA:"),
    (r"^publican?\b", "SE PUBLICA"),
    (r"^apruebae?n?\b|^aprueban?\b", "APROBADO:"),
    (r"^declaran?\b", "SELLO OFICIAL PARA"),
    (r"^autorizan?\b", "LUZ VERDE A"),
    (r"^desarrollan?\b", "LETRA PEQUEÑA NUEVA:"),
    (r"^delegan?\b", "CAMBIA QUIEN FIRMA:"),
    (r"^fijan?\b|^establecen?\b", "QUEDA FIJADO:"),
    (r"^nombran?\b|^cesan?\b", "CAMBIO DE SILLAS:"),
    (r"^dispone[n]?\b|^ordenan?\b", "ORDENADO:"),
    (r"^prorrogan?\b", "SE ALARGA:"),
    (r"^suprimen?\b|^deroga[n]?\b", "SE ELIMINA:"),
]

INSTRUMENTOS = [
    (r"^Ley Orgánica", "Ley Orgánica",
     "Una ley orgánica regula derechos fundamentales o materias reservadas por la "
     "Constitución, y necesita mayoría absoluta del Congreso para salir adelante."),
    (r"^Ley\b", "Ley",
     "Una ley la aprueba un parlamento — el estatal o el autonómico — y se publica en el "
     "BOE para entrar en vigor."),
    (r"^Real Decreto-ley", "Real Decreto-ley",
     "Un real decreto-ley lo dicta el Gobierno por urgencia y tiene fuerza de ley, pero el "
     "Congreso debe convalidarlo en 30 días o decae."),
    (r"^Real Decreto", "Real Decreto",
     "Un real decreto es una norma del Gobierno aprobada en Consejo de Ministros: desarrolla "
     "lo que una ley deja abierto y es donde suele estar la letra pequeña que de verdad aplica."),
    (r"^Orden", "Orden ministerial",
     "Una orden ministerial la firma un ministerio y está por debajo del real decreto: "
     "concreta detalles técnicos y procedimientos sin pasar por el Consejo de Ministros."),
    (r"^Resolución", "Resolución",
     "Una resolución es un acto de un órgano concreto de la Administración. No crea normas "
     "generales: aplica las que ya existen a un caso determinado."),
    (r"^Corrección", "Corrección de errores",
     "Una corrección de errores enmienda lo ya publicado. Conviene mirarlas: a veces lo que "
     "se corrige cambia el sentido de la norma original."),
    (r"^Acuerdo", "Acuerdo",
     "Un acuerdo recoge lo pactado entre administraciones u órganos y se publica para que "
     "sea oponible a terceros."),
    (r"^Extracto", "Extracto de convocatoria",
     "Un extracto anuncia una convocatoria de ayudas: el texto completo vive en la Base de "
     "Datos Nacional de Subvenciones."),
]


_BILATERAL = re.compile(
    r"Comisi[óo]n Bilateral de Cooperaci[óo]n.*?Comunidad Aut[óo]noma de\s+"
    r"(?:las?\s+|los?\s+)?([^,]+?)\s*,\s*en relaci[óo]n con\s+(.+)$", re.I | re.S)

_FECHA_EN_TITULO = re.compile(r"de\s+\d{1,2}\s+de\s+[a-záéíóú]+(?:\s+de\s+\d{4})?\s*,\s*", re.I)


def materia_de(texto: str) -> str:
    """Lo que una norma regula de verdad, que en los títulos oficiales va
    detrás de la última fecha: «Ley 8/2026, de 23 de junio, de Ordenación del
    Transporte Marítimo» -> «Ordenación del Transporte Marítimo»."""
    cola = _FECHA_EN_TITULO.split(texto)[-1].strip()
    cola = re.sub(r"^por\s+(?:la|el|los|las)\s+que\s+se\s+\w+\s+", "", cola, flags=re.I)
    cola = re.sub(r"^(?:de|del|sobre|por)\s+", "", cola, flags=re.I)
    return cola.strip(" .;,")


def titular_bilateral(titulo: str) -> str:
    """Los acuerdos de las comisiones bilaterales Estado-comunidad llegan cuatro
    y cinco el mismo día, y su título solo se diferencia al final: la comunidad
    y la ley de la que tratan. Un titular cortado por los primeros 95 caracteres
    los deja idénticos en pantalla, así que a esta familia se le da la vuelta y
    se pone delante lo que los distingue."""
    m = _BILATERAL.search(titulo)
    if not m:
        return ""
    comunidad = " ".join(m.group(1).split()).strip(" .")
    materia = materia_de(m.group(2))
    # «Coordinación de Policías Locales de Cantabria» ya dice Cantabria arriba
    materia = re.sub(rf",?\s+de\s+(?:las?\s+|los?\s+)?{re.escape(comunidad)}\s*$", "",
                     materia, flags=re.I).strip(" .;,")
    if not comunidad or not materia:
        return ""
    return f"EL ESTADO Y {comunidad.upper()}, SOBRE {recortar(materia, 62).upper()}"


def desambiguar_titulares(articulos: list[dict]) -> None:
    """Red de seguridad: si dos titulares del día se ven iguales una vez
    recortados, se les añade lo que los diferencia. Dos piezas distintas nunca
    pueden aparecer como la misma noticia repetida."""
    vistos: dict[str, list[dict]] = {}
    for a in articulos:
        clave = re.sub(r"[^A-ZÁÉÍÓÚÑ0-9]", "", (a.get("headline") or "").upper())[:60]
        vistos.setdefault(clave, []).append(a)
    for grupo in vistos.values():
        if len(grupo) < 2:
            continue
        materias = [materia_de(a.get("titulo_oficial") or a.get("standfirst") or "") for a in grupo]
        for a, distinto in zip(grupo, lo_que_distingue(materias)):
            if not distinto:
                continue
            # Antes se pegaba la materia entera recortada con «…», y si las dos
            # empezaban igual salían otra vez idénticas y rotas (5-10-2026, dos
            # resoluciones de la Comisión Mixta para las Relaciones con el
            # Tribunal de Cuentas: «… PARA LAS: APROBADA POR LA COMISIÓN MIXTA
            # PARA LAS RELACIONES CON EL…»). Ahora va solo lo que las distingue,
            # cortado por palabra y pasado por la verja de siempre.
            base = cerrar(a.get("headline", ""), 50)
            for cand in (f"{base}: {distinto.upper()}", distinto.upper()):
                cand = sanear_titular(cand)
                if cand and not titular_valido(cand):
                    a["headline"] = cand
                    break


def lo_que_distingue(textos: list[str]) -> list[str]:
    """Para cada texto, lo que queda tras quitar las palabras iniciales que
    tienen todos en común (y los artículos o preposiciones que cuelguen al
    principio). "" si no hay diferencia o el texto está vacío."""
    palabras = [t.split() for t in textos]
    if not all(palabras):
        return [""] * len(textos)
    comun = 0
    for trozo in zip(*palabras):
        if len({_limpio(w) for w in trozo}) != 1:
            break
        comun += 1
    salida = []
    for ws in palabras:
        resto = ws[comun:]
        while resto and _limpio(resto[0]) in ABRIDORES:
            resto = resto[1:]
        salida.append(" ".join(resto).strip(" ,;:."))
    return salida



# ---------------------------------------------------------------------------
# Lectura del texto de la norma: lo relevante casi nunca está en el título
# ---------------------------------------------------------------------------
#
# El sumario del BOE solo trae títulos. Pero lo que le importa a quien lee
# —hasta cuándo dura una prórroga, cuánto dinero se reparte, qué plazo hay
# para pedir algo— está en el articulado. Ejemplo real: la orden que prorroga
# los controles fronterizos con Italia no dice en su título hasta cuándo; el
# «hasta las 24:00 horas del día 7 de octubre de 2026» está en el artículo 2.
#
# Así que para las piezas desarrolladas se descarga el texto íntegro y se
# extraen los datos duros. Son ~16 peticiones más al día a boe.es.

BOE_TXT = "https://www.boe.es/diario_boe/txt.php?id={ident}"
MESES_RE = ("enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
            "septiembre|octubre|noviembre|diciembre")


# Pausa entre peticiones a boe.es. En la edición diaria son una docena y no
# hace falta; al rellenar el archivo son cientos seguidas y sí.
_PAUSA_BOE = 0.0


_REFERENCIAS_LEIDAS: dict[str, dict] = {}


def completar_referencias(dia: dict, boe_raw: dict | None = None, descargar: bool = True) -> dict:
    """Añade referencias a una edición nueva. Nunca impide guardar la edición."""
    try:
        boe = dia.get("boe") or {}
        stories = boe.get("stories") or []
        previo = {}
        ruta = DATA_DIR / f"{dia.get('id', '')}.json"
        if ruta.exists():
            try:
                anterior = json.loads(ruta.read_text(encoding="utf-8"))
                ab = anterior.get("boe") or {}
                for x in list(ab.get("stories") or []) + list(ab.get("referencias_adicionales") or []):
                    if isinstance(x, dict) and isinstance(x.get("referencias"), dict):
                        previo[x.get("ref")] = x["referencias"]
                if ab.get("referencias_adicionales") and not boe.get("referencias_adicionales"):
                    boe["referencias_adicionales"] = ab["referencias_adicionales"]
            except Exception as exc:                          # noqa: BLE001
                log(f"  referencias anteriores de {ruta.name}: {exc}")

        descargador = referencias_boe.Descargador(log=log)
        pedidas = 0
        parado = not descargar or SIN_RED

        def obtener(ref):
            nonlocal pedidas, parado
            if ref in _REFERENCIAS_LEIDAS:
                return _REFERENCIAS_LEIDAS[ref]
            if ref in previo:
                return previo[ref]
            if parado or pedidas >= referencias_boe.MAX_DIARIO:
                return None
            pedidas += 1
            try:
                return descargador(ref)
            except referencias_boe.Bloqueo as exc:
                parado = True
                log(f"  referencias {ref}: {exc}")
            except Exception as exc:                          # noqa: BLE001
                log(f"  referencias {ref}: {exc}")
            return None

        for st in stories:
            ref = ref_norma(st)
            if not ref or isinstance(st.get("referencias"), dict):
                continue
            refs = obtener(ref)
            if refs is not None:
                refs = dict(refs)
                materias = refs.pop("materias", None)
                st["referencias"] = refs
                # Materias oficiales del análisis del BOE, leídas de la misma
                # página que las referencias (sin peticiones nuevas).
                if isinstance(materias, list) and not isinstance(st.get("materias_boe"), list):
                    st["materias_boe"] = [str(m) for m in materias]

        # Las convalidaciones y correcciones que no entran entre las piezas de
        # la edición también actualizan la ficha de la norma original.
        if boe_raw:
            vistas = {ref_norma(st) for st in stories}
            adicionales = list(boe.get("referencias_adicionales") or [])
            vistas.update(x.get("ref") for x in adicionales if isinstance(x, dict))
            n = 0
            for e in boe_raw.get("entradas") or []:
                ref = str(e.get("ident") or "")
                titulo = str(e.get("titulo") or "")
                if (ref in vistas or not referencias_boe.RE_BOE.fullmatch(ref)
                        or not referencias_boe.RE_ADICIONAL.search(titulo)):
                    continue
                if n >= referencias_boe.MAX_ADICIONALES:
                    log("  referencias adicionales: alcanzado el máximo de la edición")
                    break
                n += 1
                vistas.add(ref)
                refs = obtener(ref)
                if refs is not None:
                    adicionales.append({"ref": ref, "titulo_oficial": titulo, "referencias": refs})
            if adicionales:
                boe["referencias_adicionales"] = adicionales
    except Exception as exc:                                  # noqa: BLE001
        log(f"referencias: no se pudieron completar ({exc})")
    return dia


def texto_disposicion(ident: str) -> str:
    """Texto íntegro de una disposición, desde su versión consolidada en HTML."""
    if not re.fullmatch(r"BOE-[A-Z]-\d{4}-\d+", ident or ""):
        return ""
    if _PAUSA_BOE:
        time.sleep(_PAUSA_BOE)
    r = get(BOE_TXT.format(ident=ident), tries=2)
    if not r:
        return ""
    try:
        soup = BeautifulSoup(r.text, "html.parser")
        # La misma página ya descargada trae el análisis del BOE: se guardan
        # sus referencias sin hacer otra petición.
        try:
            _REFERENCIAS_LEIDAS[ident] = referencias_boe.extraer_html(soup, ident)
        except Exception as exc:                              # noqa: BLE001
            log(f"  no se pudieron leer las referencias de {ident}: {exc}")
        cuerpo = soup.find("div", id="textoxslt")
        if not cuerpo:
            return ""
        # Un párrafo por línea: la redacción necesita saber dónde empieza cada
        # apartado («Uno.», «Artículo 2.») y dónde acaba el preámbulo. Las
        # expresiones regulares de datos_clave() usan \s, así que el salto de
        # línea no les estorba.
        parrafos = [" ".join(el.get_text(" ", strip=True).split())
                    for el in cuerpo.find_all(["p", "h3", "h4", "h5"])]
        parrafos = [x for x in parrafos if x]
        if parrafos:
            return "\n".join(parrafos)
        return " ".join(cuerpo.get_text(" ", strip=True).split())
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudo leer el texto de {ident}: {exc}")
        return ""


def _fecha_larga(txt: str) -> str:
    return " ".join(txt.split()).strip(" .,")


_FIN_DISPOSITIVO = re.compile(
    r"(?:Contra (?:la|el) presente|Palacio del|Madrid,\s*\d|Disposici[óo]n (?:adicional|transitoria|"
    r"derogatoria|final)|La presente resoluci[óo]n (?:podr[áa]|ser[áa] recurrible)|"
    r"lo que se hace p[úu]blico)", re.I)


_PALABRA = re.compile(r"[a-záéíóúüñ0-9/]{4,}", re.I)


def _repite_titulo(frase: str, titulo: str) -> bool:
    """¿Esta frase solo repite el título? «Modificación de la Orden EHA/3947/2006,
    por la que se aprueban los modelos…» es el encabezado del artículo y no
    añade nada a quien ya ha leído el titular."""
    if not titulo:
        return False
    pf = {w.lower() for w in _PALABRA.findall(frase)}
    pt = {w.lower() for w in _PALABRA.findall(titulo)}
    if len(pf) < 4:
        return False
    return len(pf & pt) / len(pf) >= 0.6


# Frases puente: anuncian lo que viene sin decir nada.
_PUENTE = re.compile(r"(?:queda(?:n)?\s+(?:modificad|redactad)[oa]s?\s+(?:como\s+sigue|en\s+los\s+"
                     r"siguientes\s+t[ée]rminos|de\s+la\s+siguiente\s+(?:forma|manera))|"
                     r"se\s+introducen\s+las\s+siguientes\s+modificaciones)\s*:?\s*$", re.I)


def parte_dispositiva(texto: str, titulo: str = "") -> str:
    """Lo que la norma ORDENA. Casi nunca está en el título.

    «Se modifica la dirección electrónica de la sede electrónica» es lo que dice
    el título; cuál era y cuál pasa a ser está en el artículo único. Un artículo
    que no lo cuenta obliga a abrir el BOE, que es justo lo que veníamos a
    evitar.

    Se saltan el encabezado que repite el título y las frases puente («queda
    modificada como sigue:»): ocupaban todo el espacio y el lector se quedaba
    con el título dos veces y ningún dato."""
    if not texto:
        return ""
    m = re.search(r"(?:Art[íi]culo [úu]nico[.\s]|DISPONGO[:.\s]|RESUELVO[:.\s]|"
                  r"\bPrimero[.º]\s|\bAcuerdo [úu]nico[.\s])", texto)
    if not m:
        return ""
    cuerpo = texto[m.end():]
    anexo = re.search(r"\n\s*ANEXO\b", cuerpo)
    if anexo:
        cuerpo = cuerpo[:anexo.start()]
    corte = _FIN_DISPOSITIVO.search(cuerpo)
    if corte:
        cuerpo = cuerpo[:corte.start()]
    cuerpo = " ".join(cuerpo.split())
    if len(cuerpo) < 30:
        return ""
    todas = [f.strip() for f in re.split(r"(?<=[.:])\s+", cuerpo) if f.strip()]
    utiles = []
    for f in todas:
        if _PUENTE.search(f) or _repite_titulo(f, titulo):
            continue
        # «Uno.» o «Artículo 2.» sueltos: rótulos, no contenido.
        if re.fullmatch(r"(?:Uno|Dos|Tres|Cuatro|Cinco|Seis|Siete|Ocho|Nueve|Diez|"
                        r"Art[íi]culo\s+\d+(?:\s+bis)?|\d+)[.º:]?", f, re.I):
            continue
        utiles.append(f)
    if not utiles:
        return ""
    # Frases enteras hasta unos 700 caracteres: cortar a media frase una parte
    # dispositiva es peor que no ponerla.
    frases, total = [], 0
    for f in utiles:
        if total + len(f) > 700 and frases:
            break
        frases.append(f); total += len(f)
    # Si la norma da una dirección web, esa frase es EL dato: entra aunque el
    # presupuesto de caracteres se haya agotado antes de llegar a ella.
    if "http" in cuerpo and not any("http" in f for f in frases):
        con_url = next((f for f in utiles if "http" in f), "")
        if con_url:
            frases.append(con_url)
    salida = " ".join(frases).strip()
    # Un ordinal suelto al final («… transición. Cuarto.») es el encabezado del
    # apartado que no ha cabido: anuncia algo que no llega.
    salida = re.sub(r"\s+(?:Primero|Segundo|Tercero|Cuarto|Quinto|Sexto|S[ée]ptimo|Octavo|"
                    r"Noveno|D[ée]cimo|Uno|Dos|Tres|Cuatro|Cinco)[.º:]?\s*$", "", salida,
                    flags=re.I).strip()
    if len(salida) < 30:
        return ""
    return salida if salida.endswith((".", ":")) else salida + "."


# Párrafos del preámbulo que no cuentan nada: la liturgia de los principios de
# buena regulación, las habilitaciones y el trámite de audiencia. Están en
# todas las normas y se comen el espacio del texto que sí explica.
_LITURGIA = re.compile(
    r"principios? de (?:necesidad|eficacia|proporcionalidad|seguridad jur[íi]dica|"
    r"transparencia|eficiencia|buena regulaci[óo]n)|habilita(?:ci[óo]n|\b)|"
    r"atribuye competencias|tr[áa]mite de audiencia|informaci[óo]n p[úu]blica|"
    r"Memoria de An[áa]lisis|Consejo de Estado|En su virtud|previa aprobaci[óo]n|"
    r"de acuerdo con la nueva estructura|estructura ministerial|reestructuran", re.I)
# Y los que sí: dicen qué hace ESTA norma, desde cuándo, para quién, qué había.
_EXPLICA = re.compile(
    r"(?:esta|la presente)\s+(?:orden|resoluci[óo]n|norma|real decreto|ley|disposici[óo]n|"
    r"circular|instrucci[óo]n)|para ello|por (?:lo )?tanto|por primera vez|a partir del?|"
    r"hasta ahora|actualmente|en lugar de|se (?:modifica|sustituye|ampl[íi]a|reduce|eleva|"
    r"prorroga|suprime|introduce|crea|fija|establece)|tiene por objeto|finalidad|"
    r"nuevo|nueva|sustituir[áa]|resultar[áa] aplicable|plazo", re.I)


_EXPLICA_FUERTE = re.compile(
    r"(?:esta|la presente)\s+(?:orden|resoluci[óo]n|norma|real decreto|ley|disposici[óo]n|"
    r"circular|instrucci[óo]n)|para ello|por primera vez|a partir del?\s+\d|hasta ahora|"
    r"en lugar de|resultar[áa] aplicable|tiene por objeto", re.I)


def materia_redaccion(texto: str, titulo: str = "", limite: int = 3800) -> str:
    """El trozo de la norma que necesita quien la va a contar.

    El titular y el cuerpo de una pieza no pueden salir solo del título oficial:
    «por la que se aprueban los modelos, plazos, requisitos y condiciones…» es
    el nombre de la orden que se MODIFICA, no lo que cambia. Si al redactor solo
    le llega eso, escribe «cambian los plazos» aunque la orden no toque ningún
    plazo (pasó con el modelo 595 del impuesto sobre el carbón).

    Se entrega: los párrafos del preámbulo que explican qué hace la norma y
    desde cuándo, la parte dispositiva entera (hasta los anexos) y la entrada en
    vigor. Sin la liturgia de principios y habilitaciones."""
    if not texto:
        return ""
    lineas = [l.strip() for l in texto.split("\n") if l.strip()]
    if len(lineas) < 2:                   # texto sin párrafos: se trocea por frases
        lineas = [f for f in re.split(r"(?<=\.)\s+(?=[A-ZÁÉÍÓÚÑ])", texto) if f]
    # Dónde empieza el articulado
    ini = next((i for i, l in enumerate(lineas)
                if re.match(r"(?:Art[íi]culo\s+(?:[úu]nico|1|primero)\b|DISPONGO|RESUELVO|"
                            r"Primero[.º]|Acuerdo\s+[úu]nico|En su virtud)", l, re.I)), None)
    preambulo = lineas[:ini] if ini is not None else []
    dispositivo = lineas[ini:] if ini is not None else lineas
    # Hasta los anexos o la firma
    fin = next((i for i, l in enumerate(dispositivo)
                if re.match(r"(?:ANEXO\b|Madrid,\s*\d|Dado en\b|Palacio de)", l)), None)
    firma_vigor = ""
    resto = []
    if fin is not None:
        resto = dispositivo[fin:]
        dispositivo = dispositivo[:fin]
    # Solo fuera las frases puente. Lo que repite el título se queda: en una
    # convalidación o un acuerdo del CGPJ el dispositivo ES el título, y
    # quitarlo dejaba al redactor sin nada más que la firma.
    dispositivo = [l for l in dispositivo
                   if not re.match(r"En su virtud", l, re.I) and not _PUENTE.search(l)]

    # Cuando la resolución solo «publica» un convenio o un acuerdo, lo que hay
    # que contar está en el anexo: quién paga, cuánto y para qué. Sin él, el
    # redactor rellenaba con lo que sabía de fuera («el 12 de Octubre»).
    anexo_util: list[str] = []
    publica = re.search(r"figura como anexo|se publica como anexo|que se transcribe|"
                        r"cuyo texto (?:figura|se inserta)", "\n".join(dispositivo), re.I) or \
        re.search(r"se publica (?:el|la) (?:Convenio|Acuerdo|Adenda|Protocolo)", titulo, re.I)
    if publica and resto:
        i_anexo = next((i for i, l in enumerate(resto) if re.match(r"ANEXO\b", l)), None)
        if i_anexo is not None:
            cuerpo_anexo = resto[i_anexo + 1:]
            # Se salta la comparecencia («REUNIDOS», «De una parte…»): nombres
            # y cargos de quienes firman, que no son la noticia.
            # Primero las cláusulas (objeto, aportación, importe); si no hay,
            # la exposición de motivos del convenio.
            ini_a = next((i for i, l in enumerate(cuerpo_anexo)
                          if re.match(r"(?:CL[ÁA]USULAS|ESTIPULACIONES|ACUERDAN)\b", l)), None)
            if ini_a is None:
                ini_a = next((i for i, l in enumerate(cuerpo_anexo)
                              if re.match(r"(?:EXPONEN|MANIFIESTAN)\b", l)), 0)
            anexo_util = [l for l in cuerpo_anexo[ini_a:]
                          if not re.match(r"(?:Y en prueba de conformidad|Firmado|"
                                          r"En (?:prueba|testimonio) de)", l, re.I)]

    # Se puntúa cada párrafo del preámbulo: los que hablan de ESTA norma pesan
    # más que los antecedentes («La Ley 13/2023… introdujo…»). Se eligen los
    # mejores hasta llenar el presupuesto y se devuelven en su orden original.
    def _peso(l: str) -> int:
        if _LITURGIA.search(l):
            return 0
        fuerte = len(_EXPLICA_FUERTE.findall(l))
        return fuerte * 3 + (1 if _EXPLICA.search(l) else 0)
    candidatos = [(i, l, _peso(l)) for i, l in enumerate(preambulo)]
    candidatos = [c for c in candidatos if c[2] > 0]
    if not candidatos and preambulo:
        limpios = [(i, l, 1) for i, l in enumerate(preambulo) if not _LITURGIA.search(l)]
        candidatos = limpios[-2:]

    disp_txt = "\n".join(dispositivo)
    if anexo_util:
        # El preámbulo de estas resoluciones es pura liturgia: el espacio es
        # para el convenio.
        disp_txt += "\nANEXO (texto publicado):\n" + "\n".join(anexo_util)
    presupuesto_pre = max(900, limite - min(len(disp_txt), limite - 900))
    elegidos, total = [], 0
    for i, l, _ in sorted(candidatos, key=lambda c: (-c[2], c[0])):
        if total + len(l) > presupuesto_pre:
            continue
        elegidos.append((i, l)); total += len(l)
    pre = [l for _, l in sorted(elegidos)]
    salida = ""
    if pre:
        salida += "PREÁMBULO (lo que la norma dice de sí misma):\n" + "\n".join(pre) + "\n"
    salida += "PARTE DISPOSITIVA:\n" + disp_txt + firma_vigor
    if len(salida) > limite:
        salida = salida[:limite]
        salida = salida[:salida.rfind(" ")] + " […]"
    return salida


def datos_clave(texto: str) -> dict:
    """Los datos duros del articulado. Solo se extrae lo que aparece literal:
    fechas, importes y plazos. Nada se deduce ni se redondea."""
    if not texto:
        return {}
    d: dict = {}

    # Vigencia. Cuidado: el preámbulo de una prórroga recita las fechas de las
    # órdenes ANTERIORES, así que quedarse con la primera coincidencia da la
    # fecha equivocada. Se busca primero el par «surtirá efectos desde … hasta
    # …», que es el dispositivo; y si no aparece, la ÚLTIMA fecha del texto,
    # porque el articulado va después de los antecedentes.
    fecha = rf"(\d{{1,2}}\s+de\s+(?:{MESES_RE})\s+de\s+\d{{4}})"
    hora = r"(?:las?\s+[\d:.]+\s*horas\s+del\s+d[íi]a\s+|el\s+(?:d[íi]a\s+)?)"

    par = re.search(rf"(?:surtir[áa]\s+efectos|con\s+efectos|tendr[áa]\s+efectos|ser[áa]n?\s+"
                    rf"de\s+aplicaci[óo]n)\s+desde\s+{hora}{fecha}\s+hasta\s+{hora}{fecha}",
                    texto, re.I)
    if par:
        d["desde"], d["hasta"] = _fecha_larga(par.group(1)), _fecha_larga(par.group(2))
    else:
        finales = re.findall(rf"hasta\s+{hora}{fecha}", texto, re.I)
        if finales:
            d["hasta"] = _fecha_larga(finales[-1])
        inicios = re.findall(rf"(?:surtir[áa]\s+efectos|con\s+efectos)\s+desde\s+{hora}{fecha}",
                             texto, re.I)
        if inicios:
            d["desde"] = _fecha_larga(inicios[-1])

    # Importe. Desde que la cifra sube al titular hay que hilar más fino: en una
    # resolución de precios del tabaco hay cientos de importes y ninguno es «el»
    # importe de la norma. Primero se buscan las cifras ancladas a una palabra
    # que las declare como totales; solo si no hay ninguna se cae al máximo, y
    # únicamente cuando el texto no parece un tarifario.
    NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)\s*(?:euros|€)"
    ANCLA = (r"(?:importe|coste|cuant[íi]a|presupuesto|dotaci[óo]n|aportaci[óo]n|"
             r"asciende a|valorad[oa] en|por un total de|total de)")

    def _num(lit: str):
        try:
            return float(lit.replace(".", "").replace(",", "."))
        except ValueError:
            return None

    todos = [x for x in (_num(m.group(1)) for m in re.finditer(NUM, texto)) if x is not None]
    anclados = []
    for m in re.finditer(rf"{ANCLA}[^.;]{{0,80}}?{NUM}", texto, re.I):
        v = _num(m.group(1))
        if v is not None:
            anclados.append((v, m.group(1)))

    elegido = None
    if anclados:
        elegido = max(anclados)
    elif len(todos) <= 12:            # más de doce cifras ya es una tabla de tarifas
        crudos = [(v, m.group(1)) for m, v in
                  ((m, _num(m.group(1))) for m in re.finditer(NUM, texto)) if v is not None]
        elegido = max(crudos) if crudos else None
    if elegido and elegido[0] >= 1000:        # por debajo suele ser una tasa suelta
        d["importe"] = f"{elegido[1]} euros"

    m = re.search(r"plazo\s+de\s+(\w+|\d+)\s+(d[íi]as?|meses?|a[ñn]os?)", texto, re.I)
    if m:
        d["plazo"] = f"{m.group(1)} {m.group(2)}"

    # «el día siguiente al de su publicación en el «Boletín Oficial del
    # Estado»»: la frase se corta en el cierre de comillas, en «y» o en el
    # punto. Antes se cortaba a los 60 caracteres y salía «… Estado» y s.».
    m = re.search(rf"entrar[áa]\s+en\s+vigor\s+(el\s+(?:d[íi]a\s+)?"
                  rf"(?:\d{{1,2}}\s+de\s+(?:{MESES_RE})\s+de\s+\d{{4}}|"
                  rf"siguiente\s+al\s+de\s+su\s+publicaci[óo]n(?:\s+en\s+el\s+«[^»]{{1,40}}»)?|"
                  rf"siguiente[^.;«]{{0,50}}?(?=\s+y\s|[.;,]|$)))",
                  texto, re.I)
    if m:
        d["vigor"] = _fecha_larga(m.group(1))
    # Cuándo se aplica de verdad, que no siempre es cuando entra en vigor: la
    # orden del modelo 595 entra en vigor al día siguiente pero no se usa hasta
    # los periodos que empiezan el 1 de enero de 2027.
    m = re.search(rf"(?:se\s+aplicar[áa]\s+(?:por\s+primera\s+vez\s+)?|ser[áa]\s+de\s+aplicaci[óo]n\s+|"
                  rf"resultar[áa]\s+aplicable\s+(?:por\s+primera\s+vez\s+)?)"
                  rf"[^.;]{{0,160}}?a\s+partir\s+del?\s+(?:d[íi]a\s+)?"
                  rf"(\d{{1,2}}\s+de\s+(?:{MESES_RE})\s+de\s+\d{{4}})", texto, re.I)
    if m:
        d["aplica_desde"] = _fecha_larga(m.group(1))
    return d


def _euros_titular(importe: str) -> str:
    """«1.040.000 euros» -> «1.040.000 EUROS»; «27.991,89 euros» se deja igual.
    No se redondea: la cifra es la que dice el BOE."""
    return importe.upper().replace("EUROS", "EUROS").strip()


def enriquecer_titular(headline: str, d: dict, limite: int = 104) -> str:
    """El dato que convierte una nota administrativa en una noticia —cuánto
    dinero, hasta cuándo, cuánto plazo— está en el articulado, no en el título.
    Aquí se sube al titular, que es donde lo busca quien lee.

    Orden de importancia: el dinero manda; después la fecha límite; después el
    plazo para reaccionar. Solo se añade uno: dos datos en un titular ya son
    una ficha."""
    if not headline or not d:
        return headline
    plano = headline.upper()

    if d.get("importe") and not re.search(r"\bEUROS?\b|€", plano):
        cifra = _euros_titular(d["importe"])
        cand = f"{headline}: {cifra}"
        if len(cand) <= limite:
            return cand

    if d.get("hasta") and "HASTA" not in plano:
        cand = cerrar(headline + coletilla_fecha(d), limite)
        if "HASTA" in cand.upper():
            return cand

    # El plazo solo sube al titular cuando la norma abre de verdad una puerta
    # al ciudadano. En un convenio, «plazo de cinco días» es una cláusula
    # interna: ponerlo como «cinco días para reclamar» sería inventarse el
    # sentido de la norma.
    if (d.get("plazo") and d.get("_reclamable")
            and "PLAZO" not in plano and " DÍAS" not in plano and " MESES" not in plano):
        cand = f"{headline}: {d['plazo'].upper()} PARA {d.get('_accion', 'RECURRIR')}"
        if len(cand) <= limite:
            return cand

    if d.get("vigor") and re.search(r"\d", d["vigor"]) and "VIGOR" not in plano:
        corto = _SIN_MES.sub("", d["vigor"])
        cand = f"{headline}, EN VIGOR {corto.upper()}"
        if len(cand) <= limite:
            return cand
    return headline


def frase_datos_clave(d: dict) -> str:
    """Una línea con lo que hay que saber, en el orden en que importa."""
    trozos = []
    if d.get("desde") and d.get("hasta"):
        trozos.append(f"en vigor del {d['desde']} al {d['hasta']}")
    elif d.get("hasta"):
        trozos.append(f"con efecto hasta el {d['hasta']}")
    elif d.get("vigor"):
        vigor = re.sub(r"^el d[íi]a siguiente al de su publicaci[óo]n.*$",
                       "al día siguiente de publicarse", d["vigor"], flags=re.I)
        trozos.append(f"entra en vigor {vigor}")
    if d.get("aplica_desde"):
        trozos.append(f"se aplica a partir del {d['aplica_desde']}")
    if d.get("importe"):
        trozos.append(f"importe: {d['importe']}")
    if d.get("plazo"):
        trozos.append(f"plazo de {d['plazo']}")
    if not trozos:
        return ""
    return "Datos clave: " + "; ".join(trozos) + "."


_SIN_MES = re.compile(rf"\s+de\s+\d{{4}}$", re.I)


def coletilla_fecha(d: dict) -> str:
    """Para el titular: «HASTA EL 7 DE OCTUBRE». Sin el año, que en un titular
    del día sobra salvo que sea de otro año."""
    hasta = d.get("hasta", "")
    if not hasta:
        return ""
    corto = _SIN_MES.sub("", hasta)
    anio = re.search(r"(\d{4})$", hasta)
    if anio and anio.group(1) != str(dt.date.today().year):
        corto = hasta
    return f" HASTA EL {corto.upper()}"


# ---------------------------------------------------------------------------
# Titulares: buscar el núcleo noticioso, no cortar el título legal
# ---------------------------------------------------------------------------
#
# Un titular no puede ser el principio del título oficial rematado con «…».
# Estas reglas localizan lo noticioso de las familias que el BOE repite cada
# día —convalidaciones, subvenciones, convenios, retribuciones reguladas,
# listas de admitidos— y lo ponen delante, entero y corto. Lo que no encaja
# en ninguna cae al compositor genérico de más abajo, que tampoco trunca.
#
# El techo de esto son reglas: para titulares de verdad mordaces está la vía
# del modelo (LLM_BASE_URL / LLM_MODEL / LLM_API_KEY), que ya existe.

CONECTORES_FINALES = {
    "de","del","la","el","los","las","y","e","o","u","en","con","para","por","a","al",
    "que","se","su","sus","un","una","unos","unas","sobre","entre","desde","hasta",
    "como","ante","tras","segun","según","cuyo","cuya","lo","le","les","esta","este",
    # Toda preposición o nexo pide complemento: si se queda la última, la frase
    # está cortada. «...PROTECCIÓN LABORAL Y SOCIAL FRENTE» no es un titular.
    "frente","bajo","cabe","contra","durante","hacia","mediante","salvo","sin",
    "cuyos","cuyas","cual","cuales","ni","si","pero","aunque","mientras","cuando",
    "donde","quien","quienes","relativa","relativo","relativas","relativos",
    "respecto","correspondiente","correspondientes","denominada","denominado"}


# Palabras que ABREN un sintagma nuevo. Si el corte cae justo antes de una de
# ellas, la frase queda entera; si cae antes de cualquier otra cosa, estamos
# partiendo un sintagma por la mitad — y ahí es donde «el panel de personas
# expertas» se convierte en «el panel de personas», que significa otra cosa.
ABRIDORES = {
    "de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas",
    "y", "e", "o", "u", "ni", "en", "con", "por", "para", "a", "al",
    "que", "quien", "quienes", "cuyo", "cuya", "cuyos", "cuyas", "cual", "cuales",
    "sobre", "entre", "desde", "hasta", "ante", "bajo", "tras", "durante",
    "mediante", "segun", "según", "sin", "contra", "hacia", "so", "salvo",
    "cuando", "donde", "como", "si", "pero", "aunque", "mientras",
}

MESES_CORTE = {"enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
               "agosto", "septiembre", "setiembre", "octubre", "noviembre",
               "diciembre"}


def _limpio(w: str) -> str:
    return w.lower().strip(",;:.»«()¿?¡!")


def cerrar(texto: str, limite: int = 78) -> str:
    """Corta por palabra y cierra limpio. NUNCA deja puntos suspensivos:
    un titular que acaba en «…» no es un titular, es un texto cortado.

    Y nunca corta por la mitad de un sintagma. Un recorte que cae entre un
    sustantivo y su adjetivo no acorta la frase: la cambia. «Concurso para la
    constitución del panel de personas expertas» recortado a «del panel de
    personas» dice algo que la norma no dice, y además suena absurdo. Cuando
    el corte cae ahí, se retrocede hasta el principio del sintagma, aunque el
    titular salga más corto: más vale breve que falso."""
    t0 = " ".join((texto or "").split()).lstrip(" .,;:—-–»").rstrip(" .,;:—-–«")
    todas = t0.split()
    if not todas:
        return ""

    # Cuántas palabras caben.
    n, acc = 0, 0
    for i, w in enumerate(todas):
        add = len(w) + (1 if i else 0)
        if acc + add > limite:
            break
        acc += add
        n = i + 1
    recortado = n < len(todas)
    if not recortado:
        n = len(todas)

    def podar():
        m = n
        while m and _limpio(todas[m - 1]) in CONECTORES_FINALES:
            m -= 1
        return m

    n = podar()

    if recortado and n:
        # El corte ha caído donde ha caído, y lo que viene detrás puede estar
        # completando el sintagma («personas | expertas») en vez de abrir uno
        # nuevo. Partirlo ahí no acorta la frase: la cambia.
        #
        # Lo primero que se intenta es TERMINAR el sintagma, no amputarlo:
        # nueve caracteres de más son mejores que un titular que dice otra
        # cosa. Solo si completarlo se va de madre se retrocede al principio
        # del sintagma, aunque el titular salga corto.
        holgura = limite + max(22, limite // 4)
        m = n
        while (m < len(todas)
               and _limpio(todas[m]) not in ABRIDORES
               and not todas[m - 1].endswith(",")
               and len(" ".join(todas[:m + 1])) <= holgura):
            m += 1
        if m < len(todas) and _limpio(todas[m]) not in ABRIDORES and not todas[m - 1].endswith(","):
            # No cabía: retrocedemos hasta el último principio de sintagma.
            suelo = 2 if len(todas) > 3 else 1
            while (n > suelo and n < len(todas)
                   and _limpio(todas[n]) not in ABRIDORES
                   and not todas[n - 1].endswith(",")):
                n -= 1
        else:
            n = m
        n = podar()

    # Una fecha partida —«al día 22» sin el mes— es peor que una fecha larga:
    # el lector no puede fecharla. Si al cortar queda un número suelto y lo
    # que sigue es «de <mes>», se deja entrar aunque pase del límite.
    if (recortado and 0 < n < len(todas) - 1
            and todas[n - 1].strip(",;:.").isdigit()
            and _limpio(todas[n]) == "de"
            and _limpio(todas[n + 1]) in MESES_CORTE):
        n += 2

    t = " ".join(todas[:n]).strip(" .,;:—-–")

    # Si hemos recortado y lo último que queda es el arranque de una cláusula
    # subordinada («..., EN LA CATEGORÍA», «..., PUBLICADOS»), se tira entera:
    # una oración principal completa informa más que un apéndice a medias.
    if recortado and "," in t:
        cabeza, _, cola = t.rpartition(",")
        if cabeza and len(cola.split()) < 4:
            t = cabeza.strip(" .,;:—-–")

    # Lo mismo con las subordinadas de relativo: «...personas expertas que
    # colaborarán» deja el verbo esperando un complemento que ya no llega.
    if recortado:
        bajo = t.lower()
        for nexo in (" que ", " cuyo ", " cuya ", " donde ", " para ", " en el marco de "):
            i = bajo.rfind(nexo)
            if i > 0 and len(t[i + len(nexo):].split()) < 4:
                t = t[:i].strip(" .,;:—-–")
                break

    # «SEGRIA LEVANTE sin cerrar es una errata a la vista de todo el mundo.
    if t.count("«") > t.count("»"):
        t = t[:t.rfind("«")].strip(" .,;:—-–")
    return t.strip(" .,;:—-–")


def _limpiar(t: str) -> str:
    """Quita la chatarra identificativa: números de norma y fechas."""
    t = re.sub(r"\b(?:Real Decreto-ley|Real Decreto|Ley Orgánica|Ley|Orden|Resolución|"
               r"Circular|Instrucción|Decreto-ley|Decreto)\s+[A-Z]{0,4}/?[\d./]+/\d{4}\b", "", t)
    t = re.sub(r",?\s*de\s+\d{1,2}\s+de\s+[a-záéíóú]+(?:\s+de\s+\d{4})?", "", t, flags=re.I)
    return " ".join(t.split()).strip(" ,;")


def _materia_final(t: str) -> str:
    """Lo que la norma trata, que suele ir tras el último «, de » o «por el que se»."""
    m = re.search(r"por (?:el|la|los|las) que se\s+\w+\s+(.+)$", t, re.I)
    if m:
        return m.group(1)
    partes = re.split(r",\s*de\s+", t)
    return partes[-1] if len(partes) > 1 else t


def _proposito(t: str) -> str:
    """La cláusula de finalidad: «para <hacer algo>». Es lo más noticioso."""
    m = re.search(r"\bpara\s+(?!el|la|los|las|su|sus)([a-záéíóúñ]+(?:ar|er|ir)\b.+?)"
                  r"(?=,|;| y de | y la | y el |$)", t, re.I)
    return m.group(1) if m else ""


def _entidad(t: str) -> str:
    """Nombre propio del destinatario. Solo palabras con mayúscula inicial, o
    «Canarias para abaratar…» acaba dentro del nombre de la comunidad."""
    propio = r"[A-ZÁÉÍÓÚÑ][\wáéíóúñ]*(?:\s+(?:de|del|la|las|y)\s+[A-ZÁÉÍÓÚÑ][\wáéíóúñ]*)*"
    for patron in (rf"\b(?:Comunidad|Ciudad) Autónoma de\s+(?:las\s+|los\s+)?({propio})",
                   rf"\b(?:Universidad|Ayuntamiento|Diputación)\s+de\s+({propio})",
                   rf"\bMancomunidad de Municipios del\s+({propio})"):
        m = re.search(patron, t)
        if m:
            return m.group(1).strip()
    return ""


def _organo(t: str) -> str:
    """Quién dicta la norma: va entre la fecha y el «por la que se»."""
    m = re.search(r",\s*de\s+(?:la|el)\s+(.+?),\s*(?:AAI,\s*)?por (?:la|el) que se", t, re.I)
    if not m:
        return ""
    o = m.group(1).strip()
    # «Dirección General para la Eficiencia del Servicio Público de Justicia»
    # se lee como «Justicia»: el nombre del ramo está al final.
    if re.match(r"(?:Direcci[óo]n General|Subdirecci[óo]n|Secretar[íi]a)", o, re.I):
        cola = re.findall(r"\bde\s+([A-ZÁÉÍÓÚÑ][\wáéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)*)", o)
        if cola:
            return cerrar(cola[-1], 40)
    return cerrar(o, 48)


_COLETILLA_ENTE = re.compile(r",\s*(?:M\.?\s?P\.?|O\.?\s?A\.?|AAI|F\.?S\.?P\.?|"
                             r"E\.?P\.?E\.?)\.?(?=[,.]|\s|$)", re.I)


def _sin_para_interno(t: str) -> str:
    """«el Instituto para la Competitividad Empresarial de Castilla y León, para
    la mejora…»: el primer «para» es parte del nombre, el segundo es la
    finalidad. Solo corta el «para» que viene detrás de una coma."""
    t = _COLETILLA_ENTE.sub("", t)
    m = re.search(r",\s*(?:para|por|con el fin de|a fin de)\b", t)
    return (t[:m.start()] if m else t).strip(" ,;.")


REGLAS_TITULAR = []


def _regla_titular(patron):
    def deco(f):
        REGLAS_TITULAR.append((re.compile(patron, re.I | re.S), f))
        return f
    return deco


@_regla_titular(r"Acuerdo de (convalidación|derogación) del Real Decreto-ley\s*[\d/]*\s*,?\s*(.+)$")
def _convalidacion(m, t):
    verbo = "CONVALIDA" if m.group(1).lower().startswith("conval") else "DEROGA"
    # La materia es la del decreto convalidado, que va detrás de su referencia
    materia = cerrar(_limpiar(_materia_final(m.group(2))), 52)
    return f"EL CONGRESO {verbo} EL DECRETO DE {materia.upper()}" if materia else \
           f"EL CONGRESO {verbo} UN DECRETO-LEY"


@_regla_titular(r"se concede (?:la|el)\s+((?:Gran Cruz|Cruz|Medalla|Placa|Encomienda|Collar)[^,]{3,90}?)"
                r"\s+(?:a|al|a la)\s+(.+)$")
def _condecoracion(m, t):
    """«se concede la Gran Cruz de la Orden del Mérito de la Guardia Civil al
    Teniente General … don Carlos Jesús Melero Claudio» -> quién la recibe."""
    distincion = _limpiar(m.group(1))
    quien = m.group(2)
    nombre = re.search(r"\b(?:don|doña|D\.|D\.ª)\s+([A-ZÁÉÍÓÚÑ][\wáéíóúñü.\- ]{3,60}?)\s*\.?$",
                       quien.strip())
    destino = nombre.group(1) if nombre else cerrar(_limpiar(quien), 40)
    return f"{distincion.upper()} PARA {destino.upper()}"


@_regla_titular(r"se crea como\s+(Centro de Referencia Nacional[^,]*?)\s+(el|la)\s+"
                r"((?:Centro|Instituto|Escuela)[^,]{3,70})")
def _centro_referencia(m, t):
    return (f"{m.group(2).upper()} {m.group(3).upper()}, NUEVO "
            f"{cerrar(m.group(1), 70).upper()}")


@_regla_titular(r"concesión directa de (?:una |)(?:subvención|subvenciones|ayudas?)")
def _subvencion(m, t):
    quien = _entidad(t)
    fin = cerrar(_limpiar(_proposito(t)), 48)
    if quien and fin:
        return f"{quien.upper()} RECIBE DINERO PÚBLICO PARA {fin.upper()}"
    if quien:
        return f"DINERO PÚBLICO PARA {quien.upper()}"
    return f"DINERO PÚBLICO PARA {cerrar(_limpiar(_materia_final(t)), 50).upper()}"


@_regla_titular(r"metodolog[íi]a\s+(?:de retribución|para determinar la retribución)\s+(?:de\s+)?(.+)")
def _retribucion(m, t):
    return f"QUEDA FIJADO CUÁNTO SE COBRA POR {cerrar(_limpiar(m.group(1)), 50).upper()}"


@_regla_titular(r"tasa de retribución financiera aplicable a (?:las actividades de\s+)?(.+)")
def _tasa(m, t):
    return f"NUEVA TASA DE RETRIBUCIÓN PARA {cerrar(_limpiar(m.group(1)), 48).upper()}"


@_regla_titular(r"Adenda de (prórroga|modificación) del Convenio con ((?:la|el|los|las)\s+.+?|.+?)(?:,|\s+para\b|$)")
def _adenda(m, t):
    verbo = "SE PRORROGA" if m.group(1).lower().startswith("pr") else "CAMBIA"
    return f"{verbo} EL CONVENIO CON {cerrar(_limpiar(m.group(2)), 50).upper()}"


@_regla_titular(r"se incoa expediente (?:de declaraci[óo]n|para la declaraci[óo]n)"
       r"(?:\s+como|\s+de)?\s+bien de inter[ée]s cultural"
       r"(?:,\s*en la categor[íi]a de\s+([^,]+))?,?\s*"
       r"(?:a favor d\w+\s+|d\w+\s+)(.+)")
def _incoacion_bic(m, t):
    # El BOE deja el nombre del monumento para el final, detrás de toda la
    # maquinaria administrativa. Es justo lo único que le importa al lector:
    # sin él, el titular dice «se incoa expediente» y nada más.
    categoria = _limpiar((m.group(1) or "").strip())
    sujeto = cerrar(_limpiar(re.split(r"\s+y el vinculado\b|;", m.group(2))[0]), 62)
    if not sujeto:
        return ""
    cola = f" COMO {categoria.upper()}" if categoria else ""
    return f"{sujeto.upper()}, CAMINO DE SER BIEN DE INTERÉS CULTURAL{cola}"


@_regla_titular(r"relación de (?:personas |aspirantes |)admitid[oa]s y excluid[oa]s.*?"
       r"(?:para|de)\s+(?:el proceso selectivo de\s+|)([^,.]+)")
def _admitidos(m, t):
    return f"LISTA DE ADMITIDOS: {cerrar(_limpiar(m.group(1)), 52).upper()}"


@_regla_titular(r"se publica (?:el |la |)Convenio con (.+)$")
def _convenio(m, t):
    """El nombre de la entidad entero (el «para» de «Instituto para la
    Competitividad» no es el «para» de la finalidad) y, detrás, para qué es el
    acuerdo, que es lo que le importa a quien lo lee."""
    cola = m.group(1)
    quien = cerrar(_limpiar(_sin_para_interno(cola)), 78)
    fin = cerrar(_limpiar(_proposito(cola)), 46)
    if len(fin.split()) < 3:
        fin = ""
    # Si la finalidad no cabe entera, no se pone: media finalidad engaña más
    # que ninguna («…CIENTÍFICAS: COLABORAR» no dice en qué).
    if quien and fin and len(f"ACUERDO CON {quien}: {fin}") <= 94:
        return f"ACUERDO CON {quien.upper()}: {fin.upper()}"
    return f"ACUERDO CON {quien.upper()}" if quien else ""


@_regla_titular(r"se publica (?:el |la |)Convenio entre (.+?)\s+y\s+((?:la|el|los|las)\s+.+)$")
def _convenio_entre(m, t):
    uno = cerrar(_limpiar(_sin_para_interno(m.group(1))), 52)
    dos = cerrar(_limpiar(_sin_para_interno(m.group(2))), 52)
    if not (uno and dos):
        return ""
    return f"{uno.upper()} FIRMA CON {dos.upper()}"


@_regla_titular(r"se publica (?:el |la |)Anexo\s+([IVXΙ\d]+)\s+al Convenio con (.+)$")
def _anexo_convenio(m, t):
    quien = cerrar(_limpiar(_sin_para_interno(m.group(2))), 60)
    return f"SE AMPLÍA EL ACUERDO CON {quien.upper()}" if quien else ""


@_regla_titular(r"se concede el t[íi]tulo de\s+(.+?)\s+a la\s+(?:fiesta\s+)?«(.+?)»"
                r"(?:,?\s*de\s+([^,.]+))?")
def _concede_titulo(m, t):
    """La noticia es la fiesta que lo gana, no la categoría administrativa."""
    titulo_dado = cerrar(_limpiar(m.group(1)), 56)
    fiesta = cerrar(_limpiar(m.group(2)), 44)
    lugar = cerrar(_limpiar(m.group(3) or ""), 26)
    donde = f" DE {lugar.upper()}" if lugar else ""
    return f"«{fiesta.upper()}»{donde} YA ES {titulo_dado.upper()}"


@_regla_titular(r"se declara\s+Bien de Inter[ée]s Cultural"
                r"(?:,\s*con la categor[íi]a de\s+([^,]+))?,\s*(.+)$")
def _declara_bic(m, t):
    que = cerrar(_limpiar(m.group(2)), 62)
    cat = cerrar(_limpiar(m.group(1) or ""), 26)
    if not que:
        return ""
    coda = f", COMO {cat.upper()}" if cat else ""
    return f"{que.upper()} YA ES BIEN DE INTERÉS CULTURAL{coda}"


@_regla_titular(r"se emplaza a (?:las personas |los |)interesad[oa]s en el\s+(recurso[^,.]*)")
def _emplaza(m, t):
    quien = _organo(t)
    cabeza = f"{quien.upper()} LLAMA" if quien else "LA ADMINISTRACIÓN LLAMA"
    return f"{cabeza} A LOS AFECTADOS POR UN {cerrar(_limpiar(m.group(1)), 46).upper()}"


@_regla_titular(r"se publican? los precios de venta al p[úu]blico de determinadas labores"
                r"(?:\s+de\s+(tabaco))?")
def _precios_tabaco(m, t):
    return "CAMBIAN LOS PRECIOS DEL TABACO EN LOS ESTANCOS" if m.group(1) \
        else "CAMBIAN LOS PRECIOS DE VENTA AL PÚBLICO DE DETERMINADAS LABORES"


@_regla_titular(r"cambio de titularidad de\s+(.+?)(?:,\s*entre sus puntos[^,]*)?"
                r",?\s*a favor d(el|e la|e los|e las)\s+(.+?)(?:,|\.|$)")
def _cambio_titularidad(m, t):
    art = {"el": "EL", "e la": "LA", "e los": "LOS", "e las": "LAS"}.get(m.group(2).lower(), "EL")
    que = cerrar(_limpiar(m.group(1)), 50)
    quien = cerrar(_limpiar(m.group(3)), 46)
    quien = f"{art} {quien}" if quien else ""
    if not (que and quien):
        return ""
    return f"{quien.upper()} SE QUEDA {que.upper()}"


@_regla_titular(r"se cancela ((?:la|el|los|las)\s+.+|.+)$")
def _cancela(m, t):
    que = cerrar(_limpiar(m.group(1)), 80)
    return f"SE DISUELVE {que.upper()}" if que else ""


@_regla_titular(r"se publica el Acuerdo del Consejo de Ministros[^,]*,\s*"
                r"por el que se\s+(\w+)\s+(.+)$")
def _acuerdo_consejo(m, t):
    verbo = {"aprueba": "APRUEBA", "aprueban": "APRUEBA", "declara": "DECLARA",
             "modifica": "CAMBIA", "autoriza": "AUTORIZA"}.get(m.group(1).lower(),
                                                               m.group(1).upper())
    que = cerrar(_limpiar(m.group(2)), 58)
    return f"EL CONSEJO DE MINISTROS {verbo} {que.upper()}" if que else ""


@_regla_titular(r"se (?:modifica|modifican) (?:la|el|los|las)\s+.*?por (?:la|el) que se \w+\s+(.+)")
def _modifica(m, t):
    return f"CAMBIAN LAS REGLAS: {cerrar(_limpiar(m.group(1)), 52).upper()}"


@_regla_titular(r"se (?:regula|regulan|crea|crean)\s+((?:el|la|los|las|un|una)\s+.+)")
def _regula(m, t):
    nucleo = re.split(r"\s+y (?:el|la|los|las)\s+", m.group(1))[0]
    return f"NUEVAS REGLAS PARA {cerrar(_limpiar(nucleo), 52).upper()}"


@_regla_titular(r"actuaciones urgentes en materia de\s+(.+)")
def _urgentes(m, t):
    return f"MEDIDAS EXPRÉS EN {cerrar(_limpiar(m.group(1)), 54).upper()}"


@_regla_titular(r"se (?:determina|determinan|establece|establecen)\s+((?:el|la|los|las)\s+.+)")
def _determina(m, t):
    # El artículo se conserva: sin él salía «QUEDA FIJADA TEMARIO», que además
    # de perder la concordancia suena a telegrama. Y el gancho va en neutro con
    # dos puntos, así que da igual el género de lo que venga detrás.
    nucleo = re.split(r"\s+para\s+su\s+|\s+en función de\s+|,", m.group(1))[0]
    return f"QUEDA FIJADO: {cerrar(_limpiar(nucleo), 54).upper()}"


@_regla_titular(r"se publican?\s+(?:el|la|los|las)?\s*«(.+?)»")
def _entrecomillado(m, t):
    return f"SE PUBLICAN LAS CUENTAS: {cerrar(_limpiar(m.group(1)), 50).upper()}"


@_regla_titular(r"medidas (extraordinarias|urgentes|excepcionales)[^,]*?\s+(?:orientadas a|para|de)\s+(.+)")
def _medidas(m, t):
    return f"MEDIDAS {m.group(1).upper()}: {cerrar(_limpiar(m.group(2)), 52).upper()}"


# Gentilicios que aparecen en los títulos del BOE como «República X»
_PAISES = {"italiana": "Italia", "francesa": "Francia", "portuguesa": "Portugal",
           "alemana": "Alemania", "hel[ée]nica": "Grecia", "checa": "Chequia",
           "eslovaca": "Eslovaquia", "polaca": "Polonia", "argentina": "Argentina",
           "dominicana": "República Dominicana", "oriental del uruguay": "Uruguay",
           "bolivariana de venezuela": "Venezuela", "islámica de ir[áa]n": "Irán"}


def _pais_de(t: str) -> str:
    m = re.search(r"procedentes de (?:la |el |los |las )?(?:Rep[úu]blica\s+)?"
                  r"([A-Za-zÁÉÍÓÚÑáéíóúñ][\wáéíóúñ\s]{2,30}?)(?:[.,]|$)", t)
    if not m:
        return ""
    bruto = m.group(1).strip().lower()
    for patron, nombre in _PAISES.items():
        if re.fullmatch(patron, bruto):
            return nombre
    return m.group(1).strip()


@_regla_titular(r"se prorroga(?:n)?\s+((?:el|la|los|las)\s+.+)")
def _prorroga(m, t):
    """Una prórroga tiene dos datos y el título solo trae uno: qué se prorroga.
    El «con Italia» se rescata de la cola del título; el «hasta cuándo» lo pone
    después datos_clave(), que sí ha leído el articulado."""
    obj = re.split(r"\s+en las\s+|\s+con respecto a\s+|\s+respecto a\s+|,", m.group(1))[0]
    # «el restablecimiento temporal de los controles fronterizos» habla de los
    # controles, no del restablecimiento: se quita la nominalización de delante.
    sin_nominal = re.sub(r"^(?:el|la|los|las)\s+\w+(?:\s+(?:temporal|parcial|extraordinari[oa]|"
                         r"provisional))?\s+de\s+(?=(?:el|la|los|las)\s+\w{4,})", "", obj, flags=re.I)
    if len(sin_nominal.split()) >= 2:
        obj = sin_nominal
    pais = _pais_de(t)
    cola = f" CON {pais.upper()}" if pais else ""
    return f"SE PRORROGAN {cerrar(_limpiar(obj), 46).upper()}{cola}"


def titular_por_reglas(titulo: str) -> str:
    for patron, f in REGLAS_TITULAR:
        m = patron.search(titulo)
        if m:
            try:
                salida = f(m, titulo)
            except Exception:
                continue
            if salida and len(salida) > 18:
                return cerrar(salida, 96)
    return ""



# ---------------------------------------------------------------------------
# Última verja antes de publicar un titular
#
# Las reglas de titular son muchas y cada una recorta a su manera. Vigilar una
# por una es perder: lo que hace falta es un sitio por el que pasen todos y
# donde lo que no se sostiene no salga. Esto no embellece nada — corrige lo
# mecánico y, cuando el titular no tiene arreglo, avisa para que quien llama
# pruebe otra estrategia.

_PLURALIZA = {"PUBLICA": "PUBLICAN", "ESTABLECE": "ESTABLECEN", "APRUEBA": "APRUEBAN",
              "MODIFICA": "MODIFICAN", "FIJA": "FIJAN", "CONVOCA": "CONVOCAN",
              "REGULA": "REGULAN", "DECLARA": "DECLARAN", "CREA": "CREAN"}

_SINGULARIZA = {v: k for k, v in _PLURALIZA.items()}


def sanear_titular(h: str, limite: int = 104) -> str:
    """Arregla lo que es objetivamente incorrecto. No inventa contenido."""
    if not h:
        return ""
    t = " ".join(h.split())

    # Un titular jamás lleva puntos suspensivos: o cabe o se corta en seco.
    t = t.replace("…", " ").replace("...", " ")
    t = " ".join(t.split())

    # «SE PUBLICA LOS CAMBIOS» -> «SE PUBLICAN LOS CAMBIOS».
    def _concordar_se(m):
        verbo = _PLURALIZA.get(m.group(1).upper(), m.group(1).upper())
        return f"SE {verbo} {m.group(2)}"
    t = re.sub(r"^SE (PUBLICA|ESTABLECE|APRUEBA|MODIFICA|FIJA|CONVOCA|REGULA|DECLARA|CREA)"
               r"\s+(LOS|LAS|UNOS|UNAS)\b", _concordar_se, t)

    # Algunas reglas devuelven el verbo del título tal cual: «PUBLICAN LOS
    # CAMBIOS DEL EURO». Sin sujeto y sin «se», eso no es español.
    t = re.sub(r"^(PUBLICAN|ESTABLECEN|APRUEBAN|MODIFICAN|FIJAN|CONVOCAN|REGULAN"
               r"|DECLARAN|CREAN|DETERMINAN|DESIGNAN)\b", r"SE \1", t)

    # «EL CONSEJO DE MINISTROS ESTABLECEN» -> «ESTABLECE». Sujeto singular.
    def _concordar_sujeto(m):
        return f"{m.group(1)} {_SINGULARIZA.get(m.group(2).upper(), m.group(2))}"
    t = re.sub(r"^(EL CONSEJO DE MINISTROS|LA ADMINISTRACIÓN|EL MINISTERIO[^ ]*|EL GOBIERNO)"
               r"\s+(PUBLICAN|ESTABLECEN|APRUEBAN|MODIFICAN|FIJAN|CONVOCAN|REGULAN|DECLARAN|CREAN)\b",
               _concordar_sujeto, t)

    # Dos puntos que no introducen nada, y comas huérfanas detrás de artículo.
    t = re.sub(r"\s*:\s*$", "", t)
    # Un artículo al que se le ha comido el sustantivo («CAMBIA LA, SOBRE
    # EMISIÓN...») no se arregla quitando la coma: hay que quitarlo a él.
    t = re.sub(r"\b(LA|EL|LOS|LAS|DE|DEL)\s*,\s*(?=[A-ZÁÉÍÓÚÑ])", "", t)

    # «CORRESPONDIENTE AL AÑO» sin año detrás no informa de nada: fuera.
    t = re.sub(r",?\s+CORRESPONDIENTES?\s+AL\s+AÑO(?!\s+\d)", "", t)

    # El título oficial suele empezar por «de»: «Ley 4/2026, de …, de
    # presupuestos». Arrastrarla al titular deja «DE PRESUPUESTOS DE LA…».
    t = re.sub(r"^(?:DE|DEL)\s+(?=[A-ZÁÉÍÓÚÑ])", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" .,;:—-–")
    return cerrar(t, limite)


# Palabras con las que un titular no puede acabar sin quedar en el aire.
_COLGANTES = CONECTORES_FINALES | {"n", "n.º", "nº", "número", "numero"}

_CARDINALES = ("dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
               "diez", "once", "doce", "veinte", "treinta", "cien", "mil")


def titular_valido(h: str) -> str:
    """Devuelve "" si el titular es publicable, o el motivo por el que no.

    Se comprueba lo que un lector detecta sin abrir el BOE: frases cortadas,
    titulares que no dicen nada y concordancias rotas."""
    if not h:
        return "vacío"
    pal = h.split()
    if len(pal) < 5:
        return "menos de cinco palabras"
    if _limpio(pal[-1]) in _COLGANTES:
        return f"acaba en «{pal[-1]}», que pide complemento"
    # Un año tras preposición («… cotizados antes de 2003») es un dato cerrado;
    # un número suelto («… EL CONVENIO 12») no.
    anio_ok = (re.fullmatch(r"(?:19|20)\d\d", _limpio(pal[-1])) and len(pal) > 1
               and _limpio(pal[-2]).lower() in {"de", "en", "desde", "hasta", "del", "año"})
    if not anio_ok and re.fullmatch(r"\d+|" + "|".join(_CARDINALES), _limpio(pal[-1])):
        return f"acaba en el número «{pal[-1]}» sin decir de qué"
    if "…" in h or h.endswith("..."):
        return "acaba en puntos suspensivos"
    # «…, SA», «…, SL», «…, SAU»: forma jurídica de la empresa, no una frase
    # cortada.
    if ("," in h and len(h.rpartition(",")[2].split()) == 1
            and not re.fullmatch(r"S\.?\s?A\.?U?\.?|S\.?L\.?U?\.?|SLP|SCCL|S\.?COOP\.?|"
                                 r"GMBH|SPA|SRL|LTD|INC|AG|SE|NV|BV|SAS",
                                 h.rpartition(",")[2].strip().upper())):
        return "acaba en una cláusula de una sola palabra"
    if h.rstrip().endswith(":"):
        return "acaba en dos puntos sin contenido"
    # «APROBADO: APRUEBAN», «SE PUBLICA: SE PUBLICA»: el gancho repite el verbo
    # y el titular no aporta ni un dato.
    m = re.match(r"^([A-ZÁÉÍÓÚÑ]+)[^:]*:\s*(\S+)", h)
    if m and m.group(2).upper().startswith(m.group(1)[:5]):
        return "el gancho repite el verbo y no dice nada más"
    return ""


def instrumento(titulo: str) -> tuple[str, str]:
    for patron, nombre, explicacion in INSTRUMENTOS:
        if re.match(patron, titulo, re.I):
            return nombre, explicacion
    return "Disposición", "El texto íntegro está enlazado al pie de esta pieza."


def objeto_de(titulo: str) -> str:
    """Lo que la disposición HACE, que es lo informativo — no su número."""
    for sep in SEPARADORES:
        if sep in titulo:
            obj = titulo.split(sep, 1)[1]
            return obj.strip().rstrip(".")
    # Sin separador: quitamos la parte identificativa inicial si la hay
    sin_id = re.sub(r"^[^,]+,\s*de\s+\d{1,2}\s+de\s+\w+(?:\s+de\s+\d{4})?,\s*", "", titulo)
    sin_id = (sin_id or titulo).strip().rstrip(".")
    # "Ley 4/2026, de 22 de julio, de presupuestos..." -> "presupuestos..."
    sin_id = re.sub(r"^de\s+", "", sin_id)
    return sin_id


def titular_de(objeto: str, titulo: str) -> str:
    """Compone el titular sin repetir el verbo que ya expresa el gancho."""
    obj = objeto.strip()
    # Un titular dice una cosa: cortamos antes de la segunda oración encadenada.
    obj = re.split(r"\s+y\s+se\s+|\s*;\s*", obj, maxsplit=1)[0].strip().rstrip(",;")
    for patron, gancho in VERBOS:
        m = re.match(patron, obj, re.I)
        if m:
            resto = obj[m.end():].strip()
            # "publica el Convenio ..." merece un gancho más específico
            if gancho == "SE PUBLICA" and re.match(r"^el convenio\b", resto, re.I):
                gancho = "ACUERDO FIRMADO:"
                resto = re.sub(r"^el convenio\s*", "", resto, flags=re.I)
            # cerrar() en vez de recortar(): un titular nunca acaba en «…»,
            # se corta por palabra y se cierra en seco.
            return f"{gancho} {cerrar(_limpiar(resto or obj), 76).upper()}".strip()
    # Sin verbo reconocible: el objeto ya es informativo por sí solo
    return cerrar(_limpiar(obj or titulo), 88).upper()


def recortar(texto: str, limite: int = 95) -> str:
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    if " " in corte:
        corte = corte[:corte.rfind(" ")]
    return corte.rstrip(" ,;:") + "…"


FEMENINOS = {"Ley", "Ley Orgánica", "Orden ministerial", "Resolución",
             "Corrección de errores", "Disposición"}


def articulo_deterministico(e: dict) -> dict:
    titulo = e["titulo"]
    obj = objeto_de(titulo)
    nombre_inst, explicacion = instrumento(titulo)
    quien = (e.get("dept") or "").strip()
    epi = (e.get("epigrafe") or "").strip()

    # Se prueban las estrategias por orden de especificidad y se publica la
    # primera que pasa la verja. Antes se encadenaban con `or`, así que la
    # primera que devolviera *algo* ganaba aunque ese algo fuese «APROBADO:
    # APRUEBAN». Preferimos un titular genérico pero cierto a uno vistoso y
    # roto.
    headline = ""
    for intento in (titular_bilateral(titulo), titular_por_reglas(titulo),
                    titular_de(obj, titulo), cerrar(_limpiar(obj or titulo), 96).upper()):
        cand = sanear_titular(intento or "")
        motivo = titular_valido(cand) if cand else "vacío"
        if not motivo:
            headline = cand
            break
        if cand:
            DIAG.setdefault("titulares_descartados", []).append(f"{cand} — {motivo}")
    if not headline:
        # Nada ha pasado: el título oficial, recortado por sintagma. Feo pero
        # cierto, que es el orden correcto de prioridades.
        headline = sanear_titular(cerrar(_limpiar(titulo), 96).upper())

    # Lo relevante suele estar en el articulado, no en el título: se lee la
    # norma y, si trae fecha de fin, se pone en el titular, que es donde la
    # busca quien lee.
    texto = texto_disposicion(e.get("ident", ""))
    clave = datos_clave(texto)
    if clave.get("hasta") and re.search(r"PRORROG|RESTABLEC|SUSPEN|AMPL[IÍ]A|ALARG", headline):
        headline = cerrar(headline + coletilla_fecha(clave), 104)
    else:
        if re.search(r"emplaza|recurso contencioso|interposici[óo]n de recurso|"
                     r"alegaciones|informaci[óo]n p[úu]blica|convocatoria|concurso|"
                     r"subvenci[óo]n|solicitudes", titulo, re.I):
            clave["_reclamable"] = True
            clave["_accion"] = ("PERSONARSE" if re.search(r"emplaza|recurso", titulo, re.I)
                                else "PRESENTARSE")
        headline = enriquecer_titular(headline, clave)
        # Se conserva la marca: es lo que distingue un plazo que le corre a la
        # gente (alegar, concurrir, recurrir) de una cláusula interna de un
        # convenio. Solo los primeros entran en la agenda de vencimientos.
        if clave.pop("_reclamable", None):
            clave["plazo_publico"] = True
        clave.pop("_accion", None)

    # enriquecer_titular() y coletilla_fecha() añaden texto por detrás: se
    # vuelve a pasar la verja sobre el resultado final, no sobre el borrador.
    headline = sanear_titular(headline)

    participio = "publicada" if nombre_inst in FEMENINOS else "publicado"
    if quien and epi:
        origen = f"{participio} por {quien}, en el epígrafe «{epi}»"
    elif quien:
        origen = f"{participio} bajo el epígrafe «{quien}»" if quien.istitle() and len(quien) < 45 \
                 else f"{participio} por {quien}"
    else:
        origen = participio

    disp = parte_dispositiva(texto, titulo)
    if disp:
        # Con la parte dispositiva delante, «Lo que hace: <el título otra vez>»
        # sobra: el lector ya lo ha leído en el titular y en la entradilla.
        body = [f"{nombre_inst} {origen}.", explicacion]
        # Va en primer lugar y con sus palabras: aquí están las direcciones,
        # las cifras y los nombres que el título se calla.
        body.insert(0, "Lo que dice la norma: " + disp)
    else:
        # Sin articulado legible, el objeto es lo único que hay; entero o
        # cortado por frase, nunca a media palabra («colaboración e.»).
        que = obj if len(obj) <= 420 else cerrar(obj, 420)
        body = [f"{nombre_inst} {origen}. Lo que hace: {que.rstrip('.')}.", explicacion]
    frase = frase_datos_clave(clave)
    if frase:
        body.insert(0, frase)          # lo primero que se lee es el dato duro
    if e.get("seccion", "").startswith("I."):
        body.append(
            "Va en la Sección I del BOE, la de disposiciones generales: es donde aparece lo "
            "que cambia las reglas para todo el mundo, no solo para un expediente concreto.")

    return {
        "cat": clasificar(e.get("dept", ""), epi, titulo),
        "size": "sm",
        "headline": headline,
        "standfirst": recortar(titulo, 260),
        # El título oficial íntegro, sin recortar y sin tocar. El titular de la
        # casa es nuestro; esto es de la norma, y es lo que se declara como
        # nombre en los datos estructurados.
        "titulo_oficial": titulo,
        "datos": clave,
        "body": body,
        # Lo que se entrega a la redacción con Gemini: preámbulo útil y
        # articulado. No se publica tal cual; sirve para que el titular y los
        # puntos clave salgan de la norma y no solo de su título.
        "materia": materia_redaccion(texto, titulo),
        "materia_v": MATERIA_VERSION,
        "dept": quien,
        "ref": e.get("ident") or e.get("seccion") or "",
        "url": e.get("url", ""),
    }


# ---------------------------------------------------------------------------
# Redacción con modelo (cualquier proveedor compatible con OpenAI)
# ---------------------------------------------------------------------------

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "").rstrip("/")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "")

SYSTEM_PROMPT = """Eres la redacción de "La Tercera Cámara", una publicación
para el gran público que cuenta lo que publica el BOE y lo que hacen diputados y senadores,
con tono de tabloide inteligente: titulares mordaces y con gancho, pero SIEMPRE fieles a los
hechos.

REGLAS INQUEBRANTABLES:
- Nunca inventes datos, cifras, nombres ni citas. Solo puedes usar lo que aparece en el
  material que se te entrega.
- Nunca atribuyas a una persona una frase que no figure literalmente en el material.
- Equidad política: la mordacidad se reparte por igual entre gobierno, oposición,
  nacionalistas, regionalistas e independientes, izquierda y derecha. Ningún día puede
  quedar como un ataque desproporcionado a un solo partido.
- Baja siempre al detalle concreto: nombres propios, municipios, titulaciones, expedientes.
- La sátira va en el titular y en el ángulo, jamás en los hechos.

Responde SIEMPRE con JSON válido y nada más."""


def llm_disponible() -> bool:
    return bool(LLM_BASE_URL and LLM_API_KEY and LLM_MODEL)


def llm(prompt: str, max_tokens: int = 4000) -> dict | None:
    if not llm_disponible():
        return None
    try:
        r = requests.post(
            f"{LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {LLM_API_KEY}",
                     "Content-Type": "application/json"},
            json={"model": LLM_MODEL,
                  "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                               {"role": "user", "content": prompt}],
                  "temperature": 0.7,
                  "max_tokens": max_tokens},
            timeout=180,
        )
        if r.status_code != 200:
            log(f"  modelo no disponible ({r.status_code}): {r.text[:200]}")
            DIAG["llm"] = f"error {r.status_code}"
            return None
        contenido = r.json()["choices"][0]["message"]["content"]
        contenido = re.sub(r"^```(?:json)?|```$", "", contenido.strip(), flags=re.M).strip()
        DIAG["llm"] = "ok"
        return json.loads(contenido)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  fallo al redactar con modelo: {exc}")
        DIAG["llm"] = f"excepción: {str(exc)[:120]}"
        return None


# ---------------------------------------------------------------------------
# Composición de la edición
# ---------------------------------------------------------------------------

def recuento_resto(entradas: list, sustantivas: list, nombramientos: list | None) -> str:
    """Qué hay en lo que no se desarrolla, contado de verdad por sección. Antes
    decía «las otras N son nombramientos, oposiciones y anuncios» a ojo."""
    ids = {id(e) for e in sustantivas}
    resto = [e for e in entradas if id(e) not in ids]
    sec = lambda e: e.get("seccion") or ""
    personal_a = sum(1 for e in resto if re.match(r"II\.\s*Autoridades.*?-\s*A\b", sec(e)))
    oposiciones = sum(1 for e in resto if re.match(r"II\.\s*Autoridades.*?-\s*B\b", sec(e)))
    anuncios = sum(1 for e in resto if sec(e).startswith("V."))
    otras = len(resto) - personal_a - oposiciones - anuncios
    def n(x, s, p):
        return f"{x} {s if x == 1 else p}"
    partes = []
    if nombramientos is not None:
        # Los nombramientos con nombre salen de la II.A (y alguno de la II.B):
        # se restan de su sección para no contarlos dos veces.
        nom = len(nombramientos)
        if nom:
            partes.append(n(nom, "nombramiento o cese con nombre y apellidos (más abajo)",
                            "nombramientos y ceses con nombre y apellidos (más abajo)"))
        personal_a = max(0, personal_a - nom)
    if personal_a:
        partes.append(n(personal_a, "movimiento de personal", "movimientos de personal"))
    if oposiciones:
        partes.append(n(oposiciones, "de oposiciones y concursos", "de oposiciones y concursos"))
    if anuncios:
        partes.append(n(anuncios, "anuncio", "anuncios"))
    if otras:
        partes.append(n(otras, "disposición más", "disposiciones más"))
    if not partes:
        return ""
    lista = ", ".join(partes[:-1]) + " y " + partes[-1] if len(partes) > 1 else partes[0]
    return f"Del resto: {lista}."


def redactar_boe(boe: dict, determinista: bool = False,
                 nombramientos: list | None = None) -> dict:
    """`determinista=True` fuerza la redacción sin modelo aunque haya clave:
    es lo que usa el archivo histórico, donde no se admite ningún LLM."""
    entradas = boe["entradas"]
    sustantivas = [e for e in entradas if e["seccion"].startswith(("I.", "III."))] or entradas
    sustantivas = sustantivas[:16]
    otras = len(entradas) - len(sustantivas)

    articulos: list[dict] = []
    if llm_disponible() and not determinista:
        material = "\n".join(
            f"- [{e.get('seccion','')}] [{e.get('dept','')} / {e.get('epigrafe','')}] "
            f"{e['titulo']} ({e.get('ident','')})" for e in sustantivas)
        prompt = f"""Material del BOE de hoy (sumario oficial, títulos literales):

{material}

Escribe un artículo por cada entrada. Devuelve JSON:
{{"articulos": [{{"cat":"fiscal|laboral|mercantil|otros","size":"lead|md|sm",
 "headline":"TITULAR EN MAYÚSCULAS, mordaz pero fiel, con el dato concreto",
 "standfirst":"una o dos frases","body":["párrafo 1","párrafo 2","párrafo 3"],
 "dept":"organismo","ref":"identificador BOE-A o referencia"}}]}}

Exactamente una entrada lleva size "lead" (la más noticiable para el gran público), dos o
tres "md" y el resto "sm". En el cuerpo explica en lenguaje llano qué hace la norma y por
qué importa, incluido el mecanismo jurídico. No inventes importes ni datos que no estén."""
        resp = llm(prompt)
        if resp and isinstance(resp.get("articulos"), list):
            articulos = [a for a in resp["articulos"] if a.get("headline")]
            for a, e in zip(articulos, sustantivas):
                a.setdefault("url", e.get("url", ""))
                # El modelo escribe la entradilla; el título oficial no lo escribe
                # nadie, se copia del sumario. Nunca se deja que lo redacte.
                a["titulo_oficial"] = e["titulo"]
            log(f"BOE: {len(articulos)} artículos redactados con modelo")

    if not articulos:
        log("BOE: redacción determinista")
        articulos = [articulo_deterministico(e) for e in sustantivas]
        # El lead: preferimos la Sección I (disposiciones generales), que es lo que cambia reglas
        idx_lead = next((i for i, e in enumerate(sustantivas)
                         if e["seccion"].startswith("I.")), 0)
        articulos[idx_lead]["size"] = "lead"
        puestos = 0
        for i, a in enumerate(articulos):
            if i != idx_lead and puestos < 3:
                a["size"] = "md"
                puestos += 1

    desambiguar_titulares(articulos)

    counts = {"fiscal": 0, "laboral": 0, "mercantil": 0, "otros": 0}
    for a in articulos:
        cat = a.get("cat") if a.get("cat") in counts else "otros"
        counts[cat] += 1

    d = boe["fecha_boe"]
    extra = (f"El sumario completo {'de ese día' if determinista else 'de hoy'} trae {len(entradas)} disposiciones; aquí están "
             f"desarrolladas las {len(sustantivas)} con alcance general."
             + (" " + recuento_resto(entradas, sustantivas, nombramientos) if otras > 0 else ""))
    return {
        "numero": boe.get("numero", ""),
        "fecha": f"{d.day} de {MESES[d.month-1]} de {d.year}",
        # Fecha REAL del sumario leído. fetch_boe retrocede hasta 3 días si el
        # del día no está publicado todavía, así que no tiene por qué coincidir
        # con el id de la edición: los datos estructurados usan esta.
        "fechaISO": d.isoformat(),
        "sourceUrl": boe["sourceUrl"],
        "counts": counts,
        "extra": extra,
        "stories": articulos,
    }


def redactar_cortes(congreso: dict, senado: list[dict], anterior: dict | None) -> dict:
    """«Las Cortes hoy»: preguntas orales y escritas del Congreso (ya
    redactadas en cortes_congreso) y, si el Senado responde, sus boletines.

    Aquí ya no hay modelo: antes el Diario de Sesiones y el BOCG se resumían
    con un LLM, y el resultado era difícil de verificar. Ahora todo sale de
    plantillas sobre datos oficiales, y lo que va entre comillas es literal."""
    base = {
        "congreso": (anterior or {}).get("congreso", {
            "presidenta": "Francina Armengol Socias",
            "legislatura": f"{LEG_NOMBRE} ({INICIO_LEG.year}– )",
            "sede": "Plaza de las Cortes, 1, Madrid"}),
        "senado": (anterior or {}).get("senado", {
            "presidente": "Pedro Rollán",
            "legislatura": f"{LEG_NOMBRE} ({INICIO_LEG.year}– )",
            "sede": "Bailén, 3, Madrid"}),
        "scoreboard": congreso.get("scoreboard"),
        "feed": list(congreso.get("feed") or []),
    }

    # Transparencia de cobertura: en una auditoría, saber qué fuente no respondió
    # forma parte de la información.
    # Un aviso de «sin sesión nueva» también es que el Congreso ha respondido.
    hay_congreso = bool(base["feed"]) or bool(congreso.get("aviso"))
    hay_senado = bool(senado)
    if not SENADO_ACTIVO:
        # Nota fija y neutra: el Senado no está en la automatización.
        nota = NOTA_SENADO_INACTIVO
        if not hay_congreso:
            nota += " Hoy las fuentes del Congreso no han devuelto datos legibles."
    elif hay_congreso and hay_senado:
        nota = "Congreso y Senado han respondido; la edición cubre las dos cámaras."
    elif hay_congreso:
        nota = ("El Congreso ha respondido con normalidad. El Senado ha rechazado las "
                "peticiones automatizadas, así que hoy su actividad no está cubierta. "
                "Lo decimos en vez de disimularlo.")
    elif hay_senado:
        nota = ("El Senado ha respondido. Las fuentes del Congreso no han devuelto datos "
                "hoy, así que su actividad no está cubierta en esta edición.")
    else:
        nota = "Ninguna de las dos cámaras ha devuelto datos legibles hoy."
    if congreso.get("aviso"):
        nota += " " + congreso["aviso"]
    base["coverage"] = {"congreso": hay_congreso, "senado": hay_senado, "nota": nota}

    if not hay_congreso and not hay_senado:
        base["constructionNote"] = (
            ("Hoy no se pudo leer ningún dato oficial del Congreso. Antes que "
             "rellenar con ruido, lo decimos: volvemos mañana.") if not SENADO_ACTIVO else
            ("Hoy no se pudo leer ningún dato oficial del Congreso ni del Senado. Antes que "
             "rellenar con ruido, lo decimos: volvemos mañana."))
        return base

    # Boletines del Senado, con la lectura estructurada de siempre.
    hoy = dt.date.today()
    fecha_txt = f"{hoy.day} {MES_ABBR[hoy.month-1].lower()} {hoy.year}"
    for d in senado:
        try:
            datos = parsear_cortes(d.get("nombre", ""), d.get("tipo", ""), d.get("texto", ""))
            titulo, entradilla = titular_cortes(datos)
        except Exception as exc:                              # noqa: BLE001
            log(f"  no se pudo leer {d.get('nombre')}: {exc}")
            datos, titulo, entradilla = {}, "", ""
        if not titulo:
            continue          # antes que publicar un nombre de fichero, no se publica
        base["feed"].append({
            "chamber": d.get("chamber_hint", "senado"),
            "type": d["tipo"],
            "date": datos.get("fecha") or fecha_txt,
            "headline": titulo,
            "standfirst": entradilla,
            "body": cuerpo_cortes(datos, d),
            "source": {"label": d["nombre"], "url": d["url"]},
        })
    return base


# ---------------------------------------------------------------------------
# Cortes: del PDF al titular
# ---------------------------------------------------------------------------
#
# Antes esta sección publicaba «REGISTRADO HOY: BOCG-15-A-114-1.PDF», que es un
# nombre de fichero, no una noticia. Los boletines del Congreso tienen una
# estructura muy regular —expediente, autor, órgano, orden del día, acuerdos de
# la Mesa— y de ahí sale lo que de verdad importa: qué se tramita, quién lo
# trae y hasta cuándo se puede enmendar.

MESES_RE = ("enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
            "septiembre|octubre|noviembre|diciembre")

def _limpiar_c(t: str) -> str:
    t = t.replace("‑", "-").replace("\xad", "")
    t = re.sub(r"\.{3,}\s*\d*", " ", t)                 # puntos guía del índice
    t = re.sub(r"cve:\s*\S+", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()

def _grupo_c(t: str) -> str:
    m = re.search(r"Grupo Parlamentario\s+([A-ZÁÉÍÓÚÑ][\w\sáéíóúñ\-]{2,40}?)"
                  r"(?:,|\.|\s+en el Congreso|\s+relativa|\s+sobre|\s+para|$)", t)
    if not m:
        return ""
    g = " ".join(m.group(1).split())
    return {"Plurinacional SUMAR":"SUMAR","Popular":"PP","Socialista":"PSOE",
            "Republicano":"ERC","Vasco":"PNV","Mixto":"Grupo Mixto"}.get(g, g)

def _fecha_sesion(t: str) -> str:
    m = re.search(rf"celebrada el\s+\w+\s+(\d{{1,2}} de (?:{MESES_RE}) de \d{{4}})", t, re.I)
    return m.group(1) if m else ""

def _orden_del_dia(t: str) -> list:
    """Los puntos del orden del día: cada uno empieza por raya."""
    m = re.search(r"ORDEN DEL D[ÍI]A(.{0,6000})", t, re.S | re.I)
    if not m:
        return []
    bloque = m.group(1)
    puntos = []
    for trozo in re.split(r"\s—\s|\n—\s*|^—\s*", bloque, flags=re.M)[1:]:
        texto = _limpiar_c(trozo)
        texto = re.split(r"\(N[úu]mero de expediente", texto)[0]
        texto = re.sub(r"«BOCG.*?»", "", texto)
        texto = re.sub(r"serie [A-Z], n[úu]mero [\d‑\-]+, de .{0,30}\d{4}\.?", "", texto)
        texto = _limpiar_c(texto).strip(" ,.;")
        if 25 < len(texto) < 400:
            puntos.append(texto)
    # el cuerpo del diario repite el orden del día en mayúsculas
    vistos, unicos = set(), []
    for p in puntos:
        k = re.sub(r"[^a-záéíóúñ0-9]", "", p.lower())[:70]
        if k not in vistos:
            vistos.add(k); unicos.append(p)
    return unicos

def _asunto_c(punto: str) -> str:
    """Quita el «Del Grupo Parlamentario X,» de delante y deja el asunto."""
    s = re.sub(r"^Del?\s+(?:la\s+)?Grupo Parlamentario[^,]{0,45},\s*", "", punto, flags=re.I)
    s = re.sub(r"^(?:relativa a|sobre|para|por la que se)\s+", "", s, flags=re.I)
    s = re.sub(r"\s*A petici[óo]n del Grupo Parlamentario.*$", "", s, flags=re.I)
    return s.strip(" ,.;")

def _objeto_ley(t: str) -> str:
    """De qué va la ley, en una frase suya. Primero la fórmula ritual («tiene
    por objeto»), que es la declaración explícita; si no está, la primera frase
    de la exposición de motivos, que es donde el legislador cuenta el problema."""
    for patron in (r"tiene\s+por\s+objeto\s+([^.]{40,320}\.)",
                   r"El\s+objeto\s+de\s+(?:esta|la presente)\s+\w+\s+es\s+([^.]{40,320}\.)",
                   r"(?:se\s+)?regula(?:n)?\s+en\s+(?:esta|la presente)\s+\w+\s+([^.]{40,320}\.)"):
        m = re.search(patron, t, re.I)
        if m:
            return _limpiar_c(m.group(1)).strip(" .") + "."
    # La exposición de motivos empieza tras el título en mayúsculas y un «I».
    m = re.search(r"\bI\s+([A-ZÁÉÍÓÚÑ][^.]{80,560}\.)", t)
    if m:
        return _limpiar_c(m.group(1)).strip(" .") + "."
    return ""


def _votacion(t: str) -> str:
    """El resultado de una votación es el dato más noticioso de un pleno."""
    m = re.search(r"votos?\s+emitidos,?\s*(\d+)[^.]{0,60}?a\s+favor,?\s*(\d+)"
                  r"[^.]{0,60}?en\s+contra,?\s*(\d+)(?:[^.]{0,60}?abstenciones,?\s*(\d+))?",
                  t, re.I)
    if not m:
        return ""
    base = f"{m.group(2)} votos a favor, {m.group(3)} en contra"
    return base + (f" y {m.group(4)} abstenciones." if m.group(4) else ".")


def cuerpo_cortes(d: dict, doc: dict) -> list:
    """El cuerpo del artículo de Cortes.

    El objetivo de esta página es ahorrarle a la gente leerse el original. Un
    artículo que solo diga «procede de la publicación oficial enlazada» no
    ahorra nada: obliga a abrir el PDF, que es exactamente lo que veníamos a
    evitar. Aquí se cuenta lo que dice el boletín —de qué va, de dónde viene,
    quién lo tramita, hasta cuándo se puede tocar— con sus propias palabras."""
    c = []
    if d.get("clase") == "TOMA_EN_CONSIDERACION":
        estado = {"Rechazada": "la rechazó", "Aprobada": "la aprobó",
                  "Tomada en consideración": "la tomó en consideración",
                  "Retirada": "la dio por retirada",
                  "Caducada": "la dejó caducar"}.get(d.get("estado", ""), "la votó")
        quien = f", presentada por {d['autor']}," if d.get("autor") else ""
        cuando = f" en su sesión del {d['fecha']}" if d.get("fecha") else ""
        c.append(f"El Pleno del Congreso debatió la toma en consideración de la "
                 f"{d.get('titulo','proposición de ley')}{quien} y {estado}{cuando}.")
        if d.get("estado") == "Rechazada":
            c.append("Rechazada la toma en consideración, la proposición no llega a "
                     "tramitarse: se cierra el expediente y el texto no se debate ni "
                     "se enmienda. Para volver a intentarlo hay que registrarla de nuevo.")
        elif d.get("estado") in ("Aprobada", "Tomada en consideración"):
            c.append("Tomada en consideración, la proposición empieza su tramitación: "
                     "se abre plazo de enmiendas y pasa a comisión.")
        if d.get("expediente"):
            c.append(f"Fuente: {doc.get('nombre','publicación oficial')}, "
                     f"expediente {d['expediente']}.")
        return c

    if d.get("objeto"):
        c.append("De qué va: " + primera_mayuscula(d["objeto"]))

    if d.get("procedente"):
        origen = f"Viene del {d['procedente']}"
        if d.get("convalidado"):
            origen += (f", que el Congreso convalidó el {d['convalidado']} y decidió tramitar "
                       f"además como proyecto de ley")
            origen += (". Convalidar es dejarlo en vigor; tramitarlo como ley significa que "
                       "ahora sí se puede enmendar, y que el texto final puede no parecerse "
                       "al que aprobó el Gobierno.")
        else:
            origen += "."
        c.append(origen)
    elif d.get("autor"):
        quien = d["autor"]
        articulo = "el " if quien in ("Gobierno", "Senado", "Congreso") else ""
        c.append(f"Lo trae {articulo}{quien}.")

    if d.get("comision"):
        quien = f"Lo lleva la Comisión de {d['comision']}"
        if d.get("competencia_plena"):
            quien += (", con competencia legislativa plena: lo aprueba la comisión, "
                      "sin pasar por el Pleno.")
        else:
            quien += "."
        c.append(quien)

    if d.get("plazo_enmiendas"):
        plazo = (f"Quien quiera cambiar el texto tiene hasta el {d['plazo_enmiendas']} "
                 f"para registrar enmiendas")
        plazo += f" ({d['dias_plazo']})." if d.get("dias_plazo") else "."
        if d.get("urgencia"):
            plazo += (" Se tramita por el procedimiento de urgencia, que reduce los plazos "
                      "a la mitad.")
        c.append(plazo)
    elif d.get("urgencia"):
        c.append("Se tramita por el procedimiento de urgencia, que reduce los plazos a la mitad.")

    if d.get("puntos"):
        c.append("En el orden del día: " + "; ".join(
            _cerrar_c(_asunto_c(p), 150) for p in d["puntos"][:6]) + ".")
    if d.get("votacion"):
        c.append("Resultado de la votación: " + d["votacion"])

    # La procedencia va al final y con el dato concreto, no como coletilla: si
    # no hay nada más que contar, al menos se dice qué documento es.
    ident = d.get("expediente") or doc.get("nombre", "")
    sello = f"Fuente: {doc.get('nombre','publicación oficial')}"
    sello += f", expediente {ident}." if d.get("expediente") else "."
    c.append(sello)
    return c


def parsear_cortes(nombre: str, tipo: str, texto: str) -> dict:
    t = _limpiar_c(texto[:16000])
    fecha = _fecha_sesion(t)

    # --- BOCG serie B: tomas en consideración, que es donde se vota ---
    # Aquí está la noticia de verdad —el Pleno tumba o admite una proposición—
    # y antes caía al cajón genérico y salía como «SESIÓN DEL COMISIÓN».
    mb = re.search(r"(PROPOSICI[ÓO]N DE LEY)\s+(\d{3}/\d{6})\s+(.{10,300}?)\s+"
                   r"(Rechazada|Aprobada|Retirada|Caducada|Tomada en consideraci[óo]n)\b", t, re.I)
    if mb:
        titulo = _limpiar_c(mb.group(3)).strip(" .")
        estado = mb.group(4).capitalize()
        mg = re.search(r"presentada por (?:el|la)\s+(Grupo Parlamentario [^,.]{2,45}|"
                       r"[A-ZÁÉÍÓÚÑ][^,.]{2,45}?)(?=,|\.| publicada)", t)
        autor = mg.group(1).strip() if mg else ""
        if "Grupo Parlamentario" in autor:
            autor = _grupo_c(autor) or autor
        morig = re.search(rf"n[úu]m\.\s*[\d-]+,\s*de\s+(\d{{1,2}} de (?:{MESES_RE}) de \d{{4}})", t)
        return {"clase": "TOMA_EN_CONSIDERACION", "expediente": mb.group(2),
                "titulo": titulo, "nucleo": _materia_c(titulo), "estado": estado,
                "autor": autor, "registrada": morig.group(1) if morig else "",
                "organo": "Pleno", "fecha": fecha, "puntos": []}

    # --- BOCG serie A y B: proyectos y proposiciones de ley ---
    m = re.search(r"(PROYECTO DE LEY|PROPOSICI[ÓO]N DE LEY)\s+(\d{3}/\d{6})\s+(.{10,260}?)"
                  r"(?=\s+La Mesa|\s*\(procedente|\.\s+En cumplimiento)", t, re.I)
    if m:
        clase, exp, titulo = m.group(1).upper(), m.group(2), _limpiar_c(m.group(3)).strip(" .")
        autor = ""
        ma = re.search(r"Autor:\s*(Gobierno|Grupo Parlamentario [^,.]{2,40}|[A-ZÁÉÍÓÚÑ][^,.]{2,40}?)"
                       r"(?=\s+(?:Proyecto|Proposici|Acuerdo|Exposici|En ejecuci))", t)
        if ma:
            autor = ma.group(1).strip()
            if "Grupo Parlamentario" in autor:
                autor = _grupo_c(autor) or autor
        # La comisión puede acabar en punto («…a la Comisión de Sanidad.») o
        # seguir con la competencia («…y Migraciones, para su aprobación…»).
        com = re.search(r"(?:remisi[óo]n|env[íi]o)?\s*a la Comisi[óo]n de "
                        r"([A-ZÁÉÍÓÚÑ][\w\sáéíóúñ,]{2,90}?)"
                        r"(?=\.|,\s*(?:para|con|a fin)|\s+para su)", t)
        # Dos redacciones para lo mismo: «el plazo … finaliza el día X» y
        # «abrir un plazo de ocho días hábiles que expira el día X».
        plazo = re.search(rf"plazo de enmiendas.{{0,120}}?finaliza el d[íi]a\s+"
                          rf"(\d{{1,2}} de (?:{MESES_RE}) de \d{{4}})", t, re.I)
        if not plazo:
            plazo = re.search(rf"plazo\s+de\s+[\w\s]{{0,24}}?(?:que\s+)?(?:expira|finaliza|"
                              rf"termina|vence)\s+el\s+d[íi]a\s+"
                              rf"(\d{{1,2}} de (?:{MESES_RE}) de \d{{4}})", t, re.I)
        mdias = re.search(r"plazo de ([\w]+ d[íi]as?(?:\s+h[áa]biles)?)", t, re.I)
        mproc = re.search(rf"procedente del (Real Decreto-ley\s+[\d/]+,?\s*de\s+\d{{1,2}} de "
                          rf"(?:{MESES_RE}))", t, re.I)
        mconv = re.search(rf"sesi[óo]n\s+del\s+d[íi]a\s+(\d{{1,2}} de (?:{MESES_RE}) de \d{{4}}),"
                          rf"\s*en la que se acord[óo] su convalidaci[óo]n", t, re.I)
        nucleo = re.sub(r"^(?:Proyecto|Proposici[óo]n) de Ley\s+(?:Org[áa]nica\s+)?(?:del?\s+|sobre\s+)?",
                        "", titulo, flags=re.I)
        return {"clase": clase, "expediente": exp, "titulo": titulo, "nucleo": nucleo,
                "de_decreto": bool(re.search(r"procedente del Real Decreto-ley", t, re.I)),
                "autor": autor,
                "comision": " ".join(com.group(1).split()).strip(" ,.") if com else "",
                "plazo_enmiendas": plazo.group(1) if plazo else "",
                "dias_plazo": mdias.group(1).lower() if mdias else "",
                "procedente": mproc.group(1) if mproc else "",
                "convalidado": mconv.group(1) if mconv else "",
                "competencia_plena": bool(re.search(r"competencia legislativa plena", t, re.I)),
                "urgencia": bool(re.search(r"procedimiento de urgencia", t, re.I)),
                "objeto": _objeto_ley(t),
                "fecha": fecha, "puntos": []}

    # --- Diario de Sesiones ---
    puntos = _orden_del_dia(t)
    organo = ""
    if re.search(r"\bPLENO\b", t):
        organo = "Pleno"
    else:
        mc = re.search(r"SESI[ÓO]N DE LA COMISI[ÓO]N DE\s+([A-ZÁÉÍÓÚÑ\s,Y]{4,60}?)\s+CELEBRADA", t)
        if not mc:
            mc = re.search(r"N[úu]m\. \d+\s+([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ\s,Y]{4,55}?)\s+PRESIDENCIA", t)
        organo = ("Comisión de " + " ".join(mc.group(1).split()).title()) if mc else ""
    return {"clase": "DIARIO", "organo": organo, "fecha": fecha, "puntos": puntos,
            "votacion": _votacion(t),
            "grupos": [g for g in (_grupo_c(p) for p in puntos) if g]}


# --- De los datos al titular -------------------------------------------------

CONECTORES_C = {
    "de","del","la","el","los","las","y","e","o","u","en","con","para","por","a","al",
    "que","se","su","sus","un","una","unos","unas","lo",
    # Un titular cortado en «...PROTECCIÓN LABORAL Y SOCIAL FRENTE» no es un titular.
    # Toda preposición o nexo que pide complemento tiene que caer con él.
    "frente","ante","bajo","cabe","contra","desde","durante","entre","hacia","hasta",
    "mediante","salvo","según","segun","sin","sobre","tras","como","cuando","donde",
    "cuyo","cuya","cuyos","cuyas","cual","cuales","tanto","tan","más","mas","menos",
    "respecto","relativa","relativo","relativas","relativos","así","asi","no","ni",
}

def _cerrar_c(t, n=64):
    t = " ".join(t.split())
    cortado = len(t) > n
    if cortado:
        t = t[:n]
        if " " in t: t = t[:t.rfind(" ")]
    pal = t.split()
    # Si el corte dejó colgando el último elemento de una enumeración («A, B, C,
    # D» -> «A, B, C»), ese elemento suelto sobra: la coma anterior ya prometía
    # una lista que no se va a completar.
    if cortado and len(pal) > 2 and pal[-2].endswith(","):
        pal = pal[:-1]
    while pal and pal[-1].lower().strip(",;.:") in CONECTORES_C:
        pal.pop()
    salida = " ".join(pal).strip(" .,;:-–—")
    # Contracciones: al unir trozos sale «DE EL DERECHO», que no es español.
    salida = re.sub(r"\bDE EL\b", "DEL", salida)
    salida = re.sub(r"\bA EL\b", "AL", salida)
    salida = re.sub(r"\bde el\b", "del", salida)
    return salida

def _materia_c(t):
    """«Orgánica de modificación de la Ley Orgánica 5/2005, de 17 de noviembre,
    de la Defensa Nacional» -> «la Defensa Nacional»: lo que la ley regula va
    detrás de la última fecha."""
    partes = re.split(rf",\s*de\s+\d{{1,2}} de (?:{MESES_RE})(?: de \d{{4}})?,\s*", t)
    cola = partes[-1] if len(partes) > 1 else t
    cola = re.sub(r"^(?:por (?:la|el) que se \w+|de|sobre|para)\s+", "", cola, flags=re.I)
    return cola.strip(" .,;")

def _corto_c(t, n=64):
    t = " ".join(t.split())
    if len(t) <= n:
        return t.strip(" .,;")
    t = t[:n]
    return t[:t.rfind(" ")].strip(" .,;") if " " in t else t

def titular_cortes(d: dict) -> tuple:
    if d.get("clase") == "TOMA_EN_CONSIDERACION":
        materia = d.get("nucleo") or d.get("titulo", "")
        # «Ley 12/2023, por el derecho a la vivienda» -> «el derecho a la vivienda»:
        # el «por» es del título legal, no del titular.
        materia = re.sub(r"^por\s+(?=(?:el|la|los|las)\s)", "", materia, flags=re.I)
        materia = _cerrar_c(materia, 58)
        de_quien = f" DE {d['autor'].upper()}" if d.get("autor") else ""
        verbo = {"Rechazada": "TUMBA", "Aprobada": "APRUEBA",
                 "Tomada en consideración": "ADMITE A TRÁMITE",
                 "Retirada": "SE QUEDA SIN", "Caducada": "DEJA CADUCAR"}.get(
                     d.get("estado", ""), "VOTA")
        titulo = _cerrar_c(f"EL CONGRESO {verbo} LA REFORMA DE {materia.upper()}{de_quien}", 96)
        partes = []
        if d.get("autor"):
            partes.append(f"La presentó {d['autor']}")
        if d.get("registrada"):
            partes.append(f"estaba registrada desde el {d['registrada']}")
        entradilla = (", ".join(partes) + ".") if partes else ""
        return titulo, entradilla

    """Devuelve (titular, entradilla). Lo relevante delante: qué se tramita,
    quién lo trae y hasta cuándo se puede enmendar."""
    if d["clase"] in ("PROYECTO DE LEY", "PROPOSICIÓN DE LEY", "PROPOSICION DE LEY"):
        quien = d.get("autor") or ""
        crudo = d.get("nucleo") or d.get("titulo", "")
        crudo = re.sub(r"^(?:por (?:la|el) que se \w+)\s+", "", crudo, flags=re.I)
        nucleo = _cerrar_c(crudo, 70)
        if d.get("de_decreto"):
            cabeza = "SE TRAMITA COMO LEY EL DECRETO DE"
        elif quien.lower().startswith("gobierno"):
            cabeza = "EL GOBIERNO LLEVA AL CONGRESO"
        elif quien:
            cabeza = f"{quien.upper()} LLEVA AL CONGRESO"
        else:
            cabeza = "ENTRA EN EL CONGRESO"
        tit = f"{cabeza} {nucleo.upper()}"
        if d.get("plazo_enmiendas"):
            corta = re.sub(r"\s+de\s+\d{4}$", "", d["plazo_enmiendas"])
            tit += f": ENMIENDAS HASTA EL {corta.upper()}"
        partes = [f"Expediente {d['expediente']}"]
        if d.get("comision"):
            partes.append(f"se tramita en la Comisión de {d['comision']}")
        if d.get("plazo_enmiendas"):
            partes.append(f"el plazo de enmiendas acaba el {d['plazo_enmiendas']}")
        return tit, ", ".join(partes) + "."

    puntos = d.get("puntos", [])
    organo = d.get("organo", "El Pleno")
    if not puntos:
        return f"SESIÓN DEL {organo.upper()}", "Publicación oficial del Diario de Sesiones."
    asuntos = [_asunto_c(p) for p in puntos]
    grupos = [g for g in d.get("grupos", []) if g]
    if organo == "Pleno":
        primero = _cerrar_c(_materia_c(asuntos[0]), 54)
        g0 = grupos[0] if grupos else ""
        tit = (f"{g0.upper()} LLEVA AL PLENO {primero.upper()}" if g0
               else f"EL PLENO DEBATE {primero.upper()}")
        if len(asuntos) > 1:
            tit += f", Y {len(asuntos)-1} ASUNTOS MÁS"
    else:
        comparecientes = re.findall(r"(?:Del?|De la)\s+([a-záéíóúñ\s\-]{4,40}?)\s+(?:de la |de |del )"
                                    r"(?:organizaci[óo]n |Fundaci[óo]n |)([A-ZÁÉÍÓÚÑ][\w\s]{2,30})", " | ".join(puntos))
        quienes = ", ".join(dict.fromkeys(c[1].strip() for c in comparecientes))[:60]
        tit = (f"{organo.upper()} ESCUCHA A {quienes.upper()}" if quienes
               else f"{organo.upper()}: {_corto_c(asuntos[0], 52).upper()}")
    entradilla = f"Orden del día de la sesión: {len(puntos)} punto{'s' if len(puntos)>1 else ''}."
    if grupos:
        entradilla += " Intervienen " + ", ".join(dict.fromkeys(grupos)) + "."
    return tit, entradilla


def fusionar_curado(dia: dict) -> dict:
    """Lo curado a mano manda sobre lo generado. Nunca se pierde trabajo."""
    f = CURATED_DIR / f"{dia['id']}.json"
    if not f.exists():
        return dia
    try:
        cur = json.loads(f.read_text(encoding="utf-8"))
    except Exception as exc:                                  # noqa: BLE001
        log(f"curated/{f.name} ilegible: {exc}")
        return dia

    for seccion in ("boe", "cortes"):
        if seccion in cur:
            dia.setdefault(seccion, {})
            for k, v in cur[seccion].items():
                if k in ("feed_append", "stories_append"):
                    destino = "feed" if k == "feed_append" else "stories"
                    dia[seccion].setdefault(destino, [])
                    existentes = {a.get("headline") for a in dia[seccion][destino]}
                    dia[seccion][destino] += [a for a in v
                                              if a.get("headline") not in existentes]
                else:
                    dia[seccion][k] = v
    for k, v in cur.items():
        if k not in ("boe", "cortes"):
            dia[k] = v

    # Si lo curado aporta artículos, el aviso de "no se pudo descargar nada" sobra.
    if dia.get("cortes", {}).get("feed"):
        dia["cortes"].pop("constructionNote", None)

    dia["curated"] = True
    log(f"curated/{f.name} fusionado sobre la edición generada")
    return dia


# ---------------------------------------------------------------------------
# Renderizado estático (SSR) — SEO y accesibilidad para lectores sin JS
# ---------------------------------------------------------------------------
#
# El sitio es, de cara al humano, una SPA: el JS del template pinta el día
# activo a partir de __DIGEST_DATA__. Pero los rastreadores de las IAs
# (GPTBot, ClaudeBot, CCBot, PerplexityBot...) normalmente NO ejecutan
# JavaScript: solo leen el HTML que devuelve el servidor. Si el contenido
# solo existiera dentro del <script>, esos rastreadores verían una página
# casi vacía. Por eso estas funciones generan en Python el mismo HTML que
# el JS generaría para el día activo, y ese HTML va ya escrito en el
# documento: el navegador con JS lo vuelve a pintar igual (sin parpadeo
# visible) y el rastreador sin JS ya lo tiene desde la primera respuesta.

# ---------------------------------------------------------------------------
# Materias: una norma puede estar en varias
# ---------------------------------------------------------------------------
#
# `cat` pinta la tarjeta y es excluyente; esto es otra cosa: las materias por
# las que alguien buscaría o querría que le avisaran. Una orden de subvenciones
# a la contratación es a la vez «subvenciones» y «laboral», y tiene que salir
# en las dos secciones.

MATERIAS = [
    ("subvenciones", "Subvenciones y ayudas",
     ["subvenci", "ayudas", "concesión directa", "convocatoria", "bases reguladoras",
      "premios", "beca", "financiación de proyectos"]),
    ("fiscal", "Fiscal y tributario",
     ["tribut", "impuesto", "iva", "irpf", "sociedades", "hacienda", "aduana",
      "recaudación", "catastro", "tasa", "arancel"]),
    ("laboral", "Laboral y empleo",
     ["laboral", "trabajo", "empleo", "convenio colectivo", "salario", "salarios",
      "despido", "jornada", "prevención de riesgos", "autónomo", "desemple",
      "formación profesional para el empleo"]),
    ("seguridad-social", "Seguridad Social y pensiones",
     ["seguridad social", "pensión", "pensiones", "jubilación", "cotización",
      "incapacidad", "prestación"]),
    ("mercantil", "Mercantil y contable",
     ["mercantil", "sociedades de capital", "contabilidad", "auditoría", "concursal",
      "registro mercantil", "mercado de valores", "competencia", "consumidores"]),
    ("contratacion", "Contratación pública",
     ["contratación del sector público", "licitación", "pliego", "adjudicación",
      "encargo a medio propio", "contrato menor", "mesa de contratación"]),
    ("convenios", "Convenios y colaboración",
     ["convenio con", "convenio entre", "adenda", "protocolo general de actuación",
      "encomienda de gestión"]),
    ("administracion", "Administración y función pública",
     ["función pública", "personal estatutario", "oposicion", "proceso selectivo",
      "admitidos y excluidos", "cuerpo superior", "nombramiento", "sede electrónica",
      "administración digital"]),
    ("energia", "Energía",
     ["energía", "eléctric", "hidrocarburo", "renovable", "gas natural", "carburante"]),
    ("vivienda", "Vivienda y urbanismo",
     ["vivienda", "alquiler", "urbanis", "suelo", "edificación"]),
    ("sanidad", "Sanidad",
     ["sanidad", "sanitari", "medicamento", "farmac", "servicios de salud", "salud pública"]),
    ("educacion", "Educación",
     ["educación", "universidad", "enseñanza", "título universitario", "profesorado",
      "formación profesional"]),
    ("transporte", "Transporte e infraestructuras",
     ["transporte", "carretera", "ferroviari", "aeropuerto", "aviación", "puerto",
      "movilidad"]),
    ("agricultura", "Agricultura, pesca y alimentación",
     ["agricultura", "agrari", "pesca", "alimentación", "ganader", "denominación de origen"]),
    ("medioambiente", "Medio ambiente",
     ["medio ambiente", "ambiental", "residuos", "emisiones", "biodiversidad",
      "cambio climático", "incendios forestales", "agua"]),
    ("justicia", "Justicia e interior",
     ["justicia", "judicial", "penal", "penitenciari", "recurso contencioso",
      "seguridad ciudadana", "fronter", "extranjería", "guardia civil", "policía"]),
    ("cultura", "Cultura y patrimonio",
     ["cultura", "patrimonio histórico", "bien de interés cultural", "museo",
      "archivo", "artes escénicas", "cinematograf", "interés turístico"]),
]

_MATERIAS_C = [(slug, etiqueta, [_patron(k) for k in claves])
               for slug, etiqueta, claves in MATERIAS]
MATERIA_LABEL = {slug: etiqueta for slug, etiqueta, _ in MATERIAS}


def materias_de(*textos: str) -> list:
    """Todas las materias que toca un texto, no solo la principal."""
    bajo = " ".join(t for t in textos if t).lower()
    return [slug for slug, _, patrones in _MATERIAS_C if any(p.search(bajo) for p in patrones)]


CAT_LABEL = {"fiscal": "Fiscal / Hacienda", "laboral": "Laboral",
             "mercantil": "Mercantil / Contable", "otros": "Sociedad / Varios"}
CHAMBER_LABEL = {"congreso": "Congreso", "senado": "Senado"}
DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def esc_html(s) -> str:
    """Igual que la función esc() del JS: solo &, < y >."""
    if s is None:
        return ""
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def esc_attr(s) -> str:
    """Como esc_html, pero también apta para ir dentro de un atributo con comillas."""
    return esc_html(s).replace('"', "&quot;")


def fmt_date_es(iso: str) -> str:
    """Equivalente en Python de fmtDate() del JS (toLocaleDateString es-ES)."""
    try:
        d = dt.date.fromisoformat(iso)
        return f"{DIAS_SEMANA[d.weekday()]}, {d.day} de {MESES[d.month-1]} de {d.year}"
    except Exception:                                         # noqa: BLE001
        return iso


def cuerpo_boe_ssr(s: dict) -> str:
    """Cuerpo de una pieza del BOE. Si la redacción ha sacado los puntos clave
    del articulado, van primero y sustituyen a los párrafos genéricos («una
    orden ministerial es…»): el lector viene a saber qué cambia. Se conservan
    los datos clave deterministas y la cita literal de la norma, que son la
    prueba de lo que se cuenta."""
    claves = [c for c in (s.get("claves") or []) if isinstance(c, str) and c.strip()]
    if not claves:
        return body_html_ssr(s.get("body"))
    literales = [p for p in (s.get("body") or []) if isinstance(p, str)
                 and p.startswith(("Datos clave:", "Lo que dice la norma:"))]
    lista = "".join(f"<li>{esc_html(c)}</li>" for c in claves)
    resto = "".join(f"<p>{esc_html(p)}</p>" for p in literales)
    return (f'<div class="articlebody"><p class="claves-t">Qué cambia</p>'
            f'<ul class="claves">{lista}</ul>{resto}</div>')


def body_html_ssr(paras: list[str] | None) -> str:
    return '<div class="articlebody">' + "".join(
        f"<p>{esc_html(p)}</p>" for p in (paras or [])) + "</div>"


def render_ticker_ssr(day: dict) -> str:
    items = []
    for s in (day.get("boe", {}).get("stories") or [])[:5]:
        items.append(f"<span><b>BOE</b>{esc_html(s.get('headline'))}</span>")
    for f in (day.get("cortes", {}).get("feed") or [])[:4]:
        etiqueta = CHAMBER_LABEL.get(f.get("chamber"), "CORTES")
        items.append(f"<span><b>{esc_html(etiqueta)}</b>{esc_html(f.get('headline'))}</span>")
    if not items:
        items.append("<span><b>AVISO</b>Sin titulares en esta edición.</span>")
    html = "".join(items)
    return html + html


def render_daystrip_ssr(dias: list[dict], current_id: str) -> str:
    """Enlaces de verdad a cada edición, no pestañas de JavaScript: así el
    rastreador los sigue y cada día se alcanza con una URL propia."""
    out = []
    for d in dias[:14]:
        actual = d["id"] == current_id
        destino = "./" if actual else f'ediciones/{d["id"]}.html'
        aria = ' aria-current="page"' if actual else ""
        out.append(f'<a class="daypill" href="{destino}"{aria}>{esc_html(d.get("label"))}</a>')
    out.append('<a class="daypill archivo" href="ediciones/">ARCHIVO&nbsp;→</a>')
    return "".join(out)


def _entero(v) -> int:
    """curated/ lo escribe una persona a mano: un "3" con comillas no puede
    tumbar la publicación del día."""
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def render_boe_stats_ssr(day: dict) -> str:
    if not (day.get("boe", {}) or {}).get("stories"):
        return ""          # sin BOE propio: cuatro ceros no informan de nada
    c = day.get("boe", {}).get("counts") or {}
    orden = ["fiscal", "laboral", "mercantil", "otros"]
    maximo = max(1, *(_entero(c.get(k)) for k in orden))
    out = []
    for k in orden:
        n = _entero(c.get(k))
        pct = round((n / maximo) * 100)
        out.append(
            f'<div class="stat"><div class="label">{esc_html(CAT_LABEL[k])}</div>'
            f'<div class="n">{n}</div>'
            f'<div class="meter"><i style="width:{pct}%;background:var(--{k})"></i></div></div>')
    return "".join(out)


def render_boe_grid_ssr(day: dict) -> str:
    out = []
    for i, s in enumerate(day.get("boe", {}).get("stories") or []):
        is_lead = s.get("size") == "lead"
        cuerpo = cuerpo_boe_ssr(s)
        articulo = cuerpo if is_lead else (
            f'<details class="reader"><summary>Leer el artículo</summary>{cuerpo}</details>')
        cat = s.get("cat") or "otros"
        out.append(
            f'<article id="{esc_attr(ancla_de(s, i))}" class="story {esc_attr(s.get("size",""))}" '
            f'style="--cat:var(--{cat});--catsoft:var(--{cat}-soft)">'
            f'<div class="kicker"><span class="pill">{icono(cat)}{esc_html(CAT_LABEL.get(cat, "Varios"))}</span></div>'
            f'<h3>{esc_html(s.get("headline"))}</h3>'
            f'<p class="standfirst">{esc_html(s.get("standfirst"))}</p>'
            f'{articulo}'
            f'<div class="foot"><span>{esc_html(s.get("dept"))}</span>'
            f'{pie_enlaces_boe(s)}'
            f'<span class="ref">{esc_html(s.get("ref",""))}</span></div>'
            f'</article>')
    return "".join(out)


def render_boe_note_ssr(day: dict) -> str:
    b = day.get("boe", {}) or {}
    enlace = ""
    if b.get("sourceUrl"):
        enlace = (f' <a class="srclink" href="{esc_attr(b["sourceUrl"])}" target="_blank" '
                  f'rel="noopener">Ver el sumario oficial ↗</a>')
    if b.get("fechaISO") and _hay_nombramientos(b["fechaISO"]):
        enlace = (' <a class="srclink" href="#nombramientos">Ver los nombramientos y ceses ↓</a>'
                  + enlace)
    if not b.get("numero"):
        # Edición sin sumario propio (domingo, o aún no publicado): sin «BOE
        # núm.» vacío, y con enlace a la edición que sí lo tiene.
        if b.get("ultimo"):
            enlace = (f' <a class="srclink" href="/ediciones/{esc_attr(b["ultimo"])}.html">'
                      f'Ver la edición del {esc_html(fmt_date_es(b["ultimo"]))} →</a>')
        return f'{esc_html(b.get("extra",""))}{enlace}'
    return (f'<b>BOE núm. {esc_html(b.get("numero",""))}</b> · {esc_html(b.get("fecha",""))}. '
            f'{esc_html(b.get("extra",""))}{enlace}')


_NOMBRAMIENTOS_DIA: dict | None = None


def _hay_nombramientos(fecha_iso: str) -> bool:
    return bool(render_nombramientos_ssr_regs(fecha_iso))


def render_nombramientos_ssr_regs(fecha_iso: str) -> list:
    """Registros de un día, con el estado leído una sola vez por ejecución."""
    global _NOMBRAMIENTOS_DIA
    if _NOMBRAMIENTOS_DIA is None:
        _NOMBRAMIENTOS_DIA = {}
        try:
            import nombramientos as nb
            for k, v in nb.cargar()["registros"].items():
                _NOMBRAMIENTOS_DIA.setdefault(v.get("fecha"), []).append({"id": k, **v})
        except Exception as exc:                              # noqa: BLE001
            log(f"nombramientos: estado ilegible ({exc})")
    return _NOMBRAMIENTOS_DIA.get(fecha_iso) or []


def render_nombramientos_ssr(day: dict) -> str:
    """El bloque «Nombramientos y ceses» de una edición, dentro del BOE. Vacío
    si ese BOE no trae ninguno con nombre (y entonces no aparece)."""
    f = (day.get("boe") or {}).get("fechaISO") or ""
    if not f or not render_nombramientos_ssr_regs(f):
        return ""
    try:
        import nombramientos as nb
        return nb.bloque_edicion(f, {"esc_html": esc_html, "esc_attr": esc_attr})
    except Exception as exc:                                  # noqa: BLE001
        log(f"nombramientos: bloque no generado ({exc})")
        return ""


# Disolución de las Cortes: Real Decreto 806/2026, de 5 de octubre. Las
# ediciones con fecha igual o posterior a la de su BOE (la que figura en
# curated/elecciones_2026.json) ya no muestran la ficha de la XV Legislatura,
# sino este texto con la referencia oficial. No se calcula ninguna fecha.
CONSTITUCION_ART78 = "https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229#a78"
# Título oficial, tal cual en el BOE (BOE-A-2026-20742).
TITULO_RD_DISOLUCION = ("Real Decreto 806/2026, de 5 de octubre, de disolución del Congreso de los "
                        "Diputados y del Senado y de convocatoria de elecciones")


def _disolucion() -> dict:
    """Referencia oficial del real decreto de disolución, de la copia fija de
    elecciones. Vacío si no está (y entonces se pinta la ficha de siempre)."""
    try:
        import elecciones as el
        datos = json.loads(el.DATOS.read_text(encoding="utf-8"))
        pub = (datos.get("publicaciones") or {}).get(el.ID_RD) or {}
        if pub.get("fecha") and pub.get("literal"):
            return {"fecha": pub["fecha"], "literal": pub["literal"], "url": el.url_boe(el.ID_RD)}
    except Exception as exc:                                  # noqa: BLE001
        log(f"disolución: sin referencia ({exc})")
    return {}


def render_chamber_cards_ssr(day: dict) -> str:
    """Ficha del Congreso de la edición. El Senado no se muestra: está fuera de
    la automatización (SENADO_ACTIVO). Desde la disolución, en vez de ficha,
    un texto con la referencia del BOE y la Diputación Permanente."""
    dis = _disolucion()
    if dis and str(day.get("id") or "") >= dis["fecha"]:
        nuevo = legislatura.bloque_cortes_transicion(
            f'<a href="{esc_attr(dis["url"])}">{esc_html(TITULO_RD_DISOLUCION)}</a>',
            esc_html(dis["literal"]))
        if nuevo is not None:
            return nuevo
        return (
            '<p class="cortes-disueltas"><b>Cortes disueltas.</b> '
            f'<a href="{esc_attr(dis["url"])}">{esc_html(TITULO_RD_DISOLUCION)}</a> '
            f'({esc_html(dis["literal"])}). '
            'Hasta que se constituyan las nuevas Cortes Generales, la Diputación Permanente '
            'del Congreso sigue ejerciendo sus funciones; entre ellas, convalidar o derogar '
            f'los decretos-leyes (<a href="{CONSTITUCION_ART78}">artículo 78 de la Constitución</a>). '
            '<a href="/elecciones/2026/">Las elecciones del 29-N, por provincia&nbsp;→</a></p>')
    c = day.get("cortes", {}) or {}
    cong = c.get("congreso") or {}
    return (
        '<div class="chamber-card" style="--cc:var(--congreso)"><div class="h">CONGRESO DE LOS DIPUTADOS</div>'
        f'<div class="who">{esc_html(cong.get("presidenta","—"))}</div>'
        f'<div class="meta">Presidenta · {esc_html(cong.get("legislatura",""))}<br>{esc_html(cong.get("sede",""))}</div></div>')


def render_decretos_ley_ssr(dias: list | None = None) -> str:
    """Panel «Decretos-ley» de la portada (decretos_ley.py): número, BOE y
    estado en llano desde el texto oficial (ficha del expediente o resolución
    del BOE), con el literal debajo. Sin red: la copia fija se completa con las
    resoluciones que traigan las ediciones del sitio (`dias`)."""
    try:
        import decretos_ley as dl
        import votos_rdl as vr
    except Exception as exc:                                  # noqa: BLE001
        log(f"decretos-ley: panel no generado ({exc})")
        return ""
    det = CONGRESO_ESTADO.get("detalle") or {}

    def votacion(url_json: str) -> str:
        d = det.get(url_json)
        return ("/votaciones/" + pagina_votacion(d)) if d else url_json

    # Ficha propia solo si la norma está en alguna edición del sitio (si no, no
    # hay página /normas/); si no, el texto en el BOE.
    en_sitio = {ref_norma(s) for d in (dias or []) for s in ((d.get("boe") or {}).get("stories") or [])}

    def norma(ident: str) -> str:
        if not RE_REF_BOE.fullmatch(ident or ""):
            return ""
        return f"/normas/{ident}.html" if ident in en_sitio else f"https://www.boe.es/diario_boe/txt.php?id={ident}"

    return dl.panel_html(dl.completar_con_ediciones(dl.cargar(), dias or []), vr.cargar(), votacion, norma)


def render_scoreboard_ssr(day: dict) -> tuple[bool, str]:
    sb = (day.get("cortes", {}) or {}).get("scoreboard")
    if not sb or not sb.get("rows"):
        return True, ""
    maximo = max(1, *(_entero(r.get("n")) for r in sb["rows"]))
    filas = []
    for r in sb["rows"]:
        n = _entero(r.get("n"))
        pct = round((n / maximo) * 100)
        filas.append(
            f'<div class="scorerow"><span class="g">{esc_html(r.get("g"))}</span>'
            f'<span class="bar"><i style="width:{pct}%"></i></span>'
            f'<span class="v">{esc_html(n)}</span></div>')
    html = (f'<h3>Marcador del día</h3><p class="sub">{esc_html(sb.get("note",""))}</p>'
            + "".join(filas))
    return False, html


def render_coverage_note_ssr(day: dict) -> tuple[bool, str]:
    cov = (day.get("cortes", {}) or {}).get("coverage")
    if not cov or not cov.get("nota"):
        return True, ""
    # La nota fija del Senado sigue en el JSON del día (la escribe la
    # extracción, que no se toca), pero ya no se pinta: si no queda nada
    # más, no hay nota.
    nota = cov["nota"].replace(NOTA_SENADO_INACTIVO, "").strip()
    if not nota:
        return True, ""
    # PR-U1 (informe 77): tras la constitución, la nota habla de la última
    # sesión de control de la XV; «de hoy» confundía con el estado de la XVI.
    rotulo = "Cobertura de hoy:" if legislatura.disuelta() else "Cobertura del Congreso:"
    return False, f'<b>{rotulo}</b> {esc_html(nota)}'


def estado_cortes_sin_feed(day: dict) -> tuple[str, str, str]:
    """Sin piezas de Cortes ese día: (clase, título, nota).

    «sin publicaciones oficiales hoy» si la fuente del Congreso se leyó bien
    (coverage.congreso cierto) y no trajo nada: festivo o día sin actividad.
    «fallo al leer la fuente» si la fuente no se pudo leer."""
    cortes = day.get("cortes", {}) or {}
    cobertura = cortes.get("coverage") or {}
    if cobertura.get("congreso") is True:
        return ("sin-publicaciones", "Sin publicaciones oficiales hoy",
                "Las fuentes oficiales del Congreso se han leído bien y hoy no recogen "
                "publicaciones nuevas.")
    nota = cortes.get("constructionNote") or (
        "No se ha podido leer la fuente oficial del Congreso en esta edición. "
        "Antes que rellenar con ruido, lo decimos.")
    return "fallo-fuente", "Fallo al leer la fuente", nota


def render_cortes_feed_ssr(day: dict) -> str:
    feed = (day.get("cortes", {}) or {}).get("feed") or []
    if not feed:
        clase, titulo, nota = estado_cortes_sin_feed(day)
        etiqueta = "Sin publicaciones hoy" if clase == "sin-publicaciones" else "Fallo al leer la fuente"
        return (
            f'<div class="acard cortes-{clase}" style="--cc:var(--otros);--ccsoft:var(--otros-soft)">'
            f'<div class="row1"><span class="tag-cc">{etiqueta}</span></div>'
            f'<h3>{titulo}</h3>'
            f'<p class="standfirst">{esc_html(nota)}</p></div>')
    out = []
    for n, f in enumerate(feed, start=1):
        cc = "senado" if f.get("chamber") == "senado" else "congreso"
        cita = ""
        if f.get("quote"):
            cita = (f'<blockquote class="pull"><p>«{esc_html(f["quote"].get("text"))}»</p>'
                    f'<cite>{esc_html(f["quote"].get("author"))}</cite></blockquote>')
        fuente = ""
        if f.get("source"):
            fuente = (f'<a class="srclink" href="{esc_attr(f["source"].get("url"))}" '
                      f'target="_blank" rel="noopener">{esc_html(f["source"].get("label"))} ↗</a>')
        # Enlaces propios (la ficha del diputado que pregunta), si los hay.
        for enl in f.get("links") or []:
            fuente += (f' <a class="srclink" href="{esc_attr(enl.get("url"))}">'
                       f'{esc_html(enl.get("label"))}</a>')
        out.append(
            f'<article id="cortes-{n}" class="acard" style="--cc:var(--{cc});--ccsoft:var(--{cc}-soft)">'
            f'<div class="row1"><span class="tag-cc">{icono(cc)}{esc_html(CHAMBER_LABEL[cc])}</span>'
            f'<span class="tag-cc">{esc_html(f.get("type",""))}</span>'
            f'<span class="tstamp">{esc_html(f.get("date",""))}</span></div>'
            f'<h3>{esc_html(f.get("headline"))}</h3>'
            f'<p class="standfirst">{esc_html(f.get("standfirst",""))}</p>{cita}'
            f'<details class="reader"><summary>Leer la auditoría completa</summary>'
            f'{body_html_ssr(f.get("body"))}</details>'
            f'<div class="foot"><span>Verificado en fuente oficial</span>{fuente}</div>'
            f'</article>')
    return "".join(out)


# --- Iconografía ------------------------------------------------------------
# SVG en línea, trazo en currentColor: heredan el color de la categoría y
# funcionan igual en claro y en oscuro sin duplicar nada.

_SVG = ('<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" '
        'aria-hidden="true" focusable="false">{}</svg>')

ICONOS = {
    # Fiscal / Hacienda: moneda
    "fiscal": _SVG.format('<circle cx="12" cy="12" r="8"/><path d="M14.5 9.5a3.5 3.5 0 1 0 0 5"/>'
                          '<path d="M8.5 11.2h4.2M8.5 13.2h4.2"/>'),
    # Laboral: casco de trabajo
    "laboral": _SVG.format('<path d="M3 16h18"/><path d="M5 16a7 7 0 0 1 14 0"/>'
                           '<path d="M10 9.4V5.6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1v3.8"/>'
                           '<path d="M3 16v1.5a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1V16"/>'),
    # Mercantil / Contable: edificio de oficinas
    "mercantil": _SVG.format('<path d="M4 20V5.6a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1V20"/>'
                             '<path d="M15 10h4a1 1 0 0 1 1 1v9"/><path d="M2.5 20h19"/>'
                             '<path d="M7 8h1.5M11 8h1.5M7 11.5h1.5M11 11.5h1.5M7 15h1.5M11 15h1.5"/>'),
    # Sociedad / Varios: documento con sello
    "otros": _SVG.format('<path d="M14 3.5H7a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7.5z"/>'
                         '<path d="M14 3.5v4h4"/><circle cx="12" cy="14.5" r="2.2"/>'),
    # Congreso: hemiciclo
    "congreso": _SVG.format('<path d="M3 19h18"/><path d="M4.5 19v-6M9 19v-6M15 19v-6M19.5 19v-6"/>'
                            '<path d="M3 13h18"/><path d="M12 4.5 21 10H3z"/>'),
    # Senado: fachada con frontón
    "senado": _SVG.format('<path d="M3 19.5h18"/><path d="M5.5 16.5v-6M12 16.5v-6M18.5 16.5v-6"/>'
                          '<path d="M3.5 16.5h17"/><path d="M12 3.5l8 5H4z"/>'),
}


def icono(clave: str) -> str:
    return ICONOS.get(clave, ICONOS["otros"])


def ancla_de(story: dict, i: int) -> str:
    ref = (story.get("ref") or "").strip()
    return ref if ref.startswith("BOE-") else f"pieza-{i+1}"


def _normalizar(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFD", (t or "").lower())
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9 ]", " ", t)


def _parrafo(clase: str, texto: str) -> str:
    """Un <p> vacío deja un hueco raro en la maqueta; si no hay texto, no hay <p>."""
    return f'<p class="{clase}">{esc_html(texto)}</p>' if texto else ""


def una_linea(story: dict, limite: int = 150) -> str:
    """Qué hace la norma, en una línea y bien escrita. Sale del título oficial,
    que ya viene en mayúscula/minúscula correcta, no del titular en mayúsculas.

    Si acaba diciendo lo mismo que el titular —pasa con las leyes, cuyo título
    ya ES su objeto— se devuelve vacío: repetir la misma frase dos veces
    seguidas es justo el ruido que esta portada quiere quitarse."""
    # Si Gemini ha escrito la entradilla, esa es la línea: está pensada para
    # este hueco, ya viene verificada contra la fuente y no repite el titular.
    # Recortarla aquí la dejaría con puntos suspensivos, así que va entera.
    if story.get("redaccion_ia") and story.get("standfirst"):
        return story["standfirst"]
    texto = objeto_de(titulo_oficial_de(story)) or story.get("standfirst", "")
    corto = primera_mayuscula(recortar(texto, limite))

    # Comparar por el principio no sirve: el titular arranca con su gancho
    # («NUEVAS REGLAS PARA…») y la línea con el verbo («Regula…»), así que
    # empiezan distintos y siguen diciendo lo mismo. Se mide el solape de
    # palabras con carga, ignorando las vacías.
    vacias = {"de", "del", "la", "el", "los", "las", "y", "en", "para", "por",
              "que", "se", "al", "con", "un", "una", "lo", "su", "sus"}
    def cargadas(t: str) -> set:
        return {w for w in _normalizar(t).split() if len(w) > 2 and w not in vacias}
    a, b = cargadas(corto), cargadas(story.get("headline", ""))
    if a and b and len(a & b) / len(a) >= 0.7:
        return ""
    return corto


# --- Portada: jerarquía de periódico ----------------------------------------

def render_dateline_ssr(day: dict, permalink: str) -> str:
    """Cintillo de cabecera: número de boletín y fecha, como el de un periódico.
    Sin contadores: un número grande que nadie va a comparar con nada no informa,
    solo ocupa la primera pantalla."""
    boe = day.get("boe", {}) or {}
    piezas = []
    if boe.get("numero"):
        piezas.append(f'<b>BOE núm. {esc_html(boe["numero"])}</b>')
    piezas.append(esc_html(fmt_date_es(day["id"]).capitalize()))
    if boe.get("sourceUrl"):
        piezas.append(f'<a href="{esc_attr(boe["sourceUrl"])}" target="_blank" '
                      f'rel="noopener">Sumario oficial ↗</a>')
    piezas.append(f'<a href="{permalink}">Edición completa&nbsp;→</a>')
    return " <span class=\"sep\">·</span> ".join(piezas)


def render_boe_lead_ssr(day: dict, permalink: str) -> str:
    stories = (day.get("boe", {}) or {}).get("stories") or []
    if not stories:
        return ('<p class="aside-note">Hoy no se pudo leer el sumario del BOE.</p>')
    s = next((x for x in stories if x.get("size") == "lead"), stories[0])
    i = stories.index(s)
    cat = s.get("cat") or "otros"
    return (
        f'<article class="lead" style="--cat:var(--{cat});--catsoft:var(--{cat}-soft)">'
        f'<div class="lead-marca">{icono(cat)}</div>'
        f'<div class="kicker"><span class="pill">{icono(cat)}{esc_html(CAT_LABEL.get(cat,"Varios"))}</span>'
        f'<span class="ref mono">{esc_html(s.get("ref",""))}</span></div>'
        f'<h3 class="lead-h">{esc_html(s.get("headline"))}</h3>'
        f'{_parrafo("lead-sub", una_linea(s, 190))}'
        f'{("<p class=\"ia-pieza-wrap\">" + marca_ia_html(s) + "</p>") if s.get("redaccion_ia") else ""}'
        f'<div class="foot"><span>{esc_html(s.get("dept"))}</span>'
        f'<a class="srclink" href="{permalink}#{esc_attr(ancla_de(s,i))}">Leer la pieza completa&nbsp;→</a></div>'
        f'</article>')


def render_boe_destacados_ssr(day: dict, permalink: str) -> str:
    stories = (day.get("boe", {}) or {}).get("stories") or []
    lead = next((x for x in stories if x.get("size") == "lead"), stories[0] if stories else None)
    resto = [(i, x) for i, x in enumerate(stories) if x is not lead]
    destacados = [(i, x) for i, x in resto if x.get("size") == "md"][:3]
    if not destacados:
        destacados = resto[:3]
    out = []
    for i, s in destacados:
        cat = s.get("cat") or "otros"
        out.append(
            f'<article class="tarjeta" style="--cat:var(--{cat});--catsoft:var(--{cat}-soft)">'
            f'<div class="kicker"><span class="pill">{icono(cat)}{esc_html(CAT_LABEL.get(cat,"Varios"))}</span></div>'
            f'<h3>{esc_html(s.get("headline"))}</h3>'
            f'{_parrafo("linea", una_linea(s, 120))}'
            f'<div class="foot"><span>{esc_html(recortar(s.get("dept",""), 44))}</span>'
            f'{pie_enlaces_boe(s, "normas/")}'
            f'<a class="srclink" href="{permalink}#{esc_attr(ancla_de(s,i))}">Leer&nbsp;→</a></div>'
            f'</article>')
    return "".join(out)


def render_boe_resto_ssr(day: dict, permalink: str) -> str:
    """El resto del día no se vuelca como lista de titulares en el pie: se
    anuncia y se enlaza. La portada enseña, la edición contiene."""
    stories = (day.get("boe", {}) or {}).get("stories") or []
    n = max(len(stories) - 4, 0)
    if not n:
        return ""
    return (f'<p class="sigue"><a href="{permalink}">'
            f'<span class="sigue-n">+{n}</span>'
            f'<span>disposiciones más del BOE de hoy, desarrolladas una a una '
            f'en la edición completa</span><span class="sigue-f">→</span></a></p>')


def render_cortes_lead_ssr(day: dict, permalink: str) -> str:
    feed = (day.get("cortes", {}) or {}).get("feed") or []
    if not feed:
        clase, titulo, nota = estado_cortes_sin_feed(day)
        return (f'<article class="tarjeta cortes-{clase}" style="--cat:var(--otros);--catsoft:var(--otros-soft)">'
                f'<h3>{titulo}</h3>'
                f'<p class="linea">{esc_html(nota)}</p></article>')
    f = feed[0]
    cc = "senado" if f.get("chamber") == "senado" else "congreso"
    cita = ""
    if f.get("quote"):
        cita = (f'<blockquote class="pull"><p>«{esc_html(recortar(f["quote"].get("text",""), 240))}»</p>'
                f'<cite>{esc_html(f["quote"].get("author"))}</cite></blockquote>')
    return (
        f'<article class="lead cortes" style="--cat:var(--{cc});--catsoft:var(--{cc}-soft)">'
        f'<div class="lead-marca">{icono(cc)}</div>'
        f'<div class="kicker"><span class="pill">{icono(cc)}{esc_html(CHAMBER_LABEL[cc])}</span>'
        f'<span class="pill ghost">{esc_html(f.get("type",""))}</span>'
        f'<span class="ref mono">{esc_html(f.get("date",""))}</span></div>'
        f'<h3 class="lead-h">{esc_html(f.get("headline"))}</h3>'
        f'<p class="lead-sub">{esc_html(recortar(f.get("standfirst",""), 200))}</p>{cita}'
        f'<div class="foot"><span>Verificado en fuente oficial</span>'
        f'<a class="srclink" href="{permalink}#cortes-1">Leer la auditoría completa →</a></div>'
        f'</article>')


def render_cortes_resto_ssr(day: dict, permalink: str) -> str:
    feed = (day.get("cortes", {}) or {}).get("feed") or []
    n = max(len(feed) - 1, 0)
    if not n:
        return ""
    return (f'<p class="sigue cortes"><a href="{permalink}#cortes-2">'
            f'<span class="sigue-n">+{n}</span>'
            f'<span>piezas más de auditoría parlamentaria en la edición de hoy</span>'
            f'<span class="sigue-f">→</span></a></p>')


def lead_story(day: dict) -> dict | None:
    stories = (day.get("boe", {}) or {}).get("stories") or []
    return next((s for s in stories if s.get("size") == "lead"), stories[0] if stories else None)


def titulo_oficial_de(story: dict) -> str:
    """El título literal de la norma. En las ediciones antiguas no existe el
    campo, pero en modo determinista la entradilla ES el título oficial."""
    return (story.get("titulo_oficial") or story.get("standfirst") or "").strip()


def primera_mayuscula(texto: str) -> str:
    """Mayúscula inicial SIN tocar el resto. str.capitalize() pasa a minúscula
    todo lo demás y se lleva por delante los nombres propios: «PRESUPUESTOS DE
    LA GENERALITAT» acabaría como «Presupuestos de la generalitat»."""
    texto = texto.strip()
    return texto[:1].upper() + texto[1:] if texto else ""


def fecha_boe_iso(day: dict) -> str:
    """Fecha del sumario realmente leído; si no consta, la de la edición."""
    return (day.get("boe", {}) or {}).get("fechaISO") or day["id"]


# Marca por pieza (tanda 7b, 09-11-2026). Gemini escribe titular y entradilla;
# la línea global de página se retiró: la marca va en cada pieza con IA.
MARCA_IA_TEXTO = "Titular con IA · Texto oficial en el BOE\u00a0→"  # espacio duro: se escapa, no vale &nbsp;
MARCA_IA_CORTA = "Titular con IA"  # listas sin enlace BOE propio
ARCHIVO_NOTA_TITULARES = (
    "Títulos del resumen automático, sin IA; "
    "el titular de cada pieza puede variar dentro de la edición"
)
ARCHIVO_NOTA_TITULARES_MEZCLA = (
    "Los títulos del archivo son del resumen automático, "
    "salvo los que llevan la marca «Titular con IA»."
)
ARCHIVO_NOTA_TITULARES_TODO_IA = (
    "Títulos redactados con IA; cada fila lleva la marca «Titular con IA»."
)




def dia_con_ia(day: dict) -> bool:
    """¿Alguna disposición del BOE de este día trae redacción de Gemini?"""
    return any(s.get("redaccion_ia") for s in ((day.get("boe") or {}).get("stories") or []))


def _url_boe_pieza(story: dict) -> str:
    """Documento concreto en boe.es: txt.php por identificador, si no el url de la pieza."""
    ref = (story.get("ref") or "").strip()
    if ref.startswith("BOE-"):
        return f"https://www.boe.es/diario_boe/txt.php?id={ref}"
    return (story.get("url") or "").strip()


def marca_ia_html(story: dict) -> str:
    """Marca de una pieza con redacción de Gemini, o ''. Enlaza al BOE oficial
    (no sustituye «Ficha completa», que apunta a nuestra ficha)."""
    if not story.get("redaccion_ia"):
        return ""
    url = _url_boe_pieza(story)
    if url:
        return (f'<a class="srclink ia-pieza" href="{esc_attr(url)}" target="_blank" '
                f'rel="noopener">{esc_html(MARCA_IA_TEXTO)}</a>')
    return f'<span class="ia-pieza">{esc_html(MARCA_IA_TEXTO)}</span>'


def marca_ia_wrap(story: dict) -> str:
    """Párrafo con la marca completa, o ''."""
    m = marca_ia_html(story)
    return f'<p class="ia-pieza-wrap">{m}</p>' if m else ""


def marca_ia_corta_html(story: dict | None = None, *, con_ia: bool | None = None) -> str:
    """Marca corta sin enlace al BOE (filas de archivo/buscar sin URL propia)."""
    if con_ia is None:
        con_ia = bool(story and story.get("redaccion_ia"))
    if not con_ia:
        return ""
    return f'<span class="ia-pieza">{esc_html(MARCA_IA_CORTA)}</span>'


def _filas_archivo_con_ia(ids: list[str], por_dia: dict) -> tuple[int, int]:
    """(filas con lead, filas cuyo título mostrado es de IA)."""
    n = n_ia = 0
    for did in ids:
        d = por_dia.get(did)
        if not d:
            continue
        n += 1
        lead = lead_story(d)
        if lead and lead.get("redaccion_ia"):
            n_ia += 1
    return n, n_ia


def nota_archivo_titulares_html(ids: list[str], por_dia: dict) -> str:
    """Cabecera del archivo: un texto cierto según haya filas con IA o no.

    Nunca dice «sin IA» si alguna fila del listado lleva título de IA.
    La marca corta «Titular con IA» ya va en esas filas.
    """
    n, n_ia = _filas_archivo_con_ia(ids, por_dia)
    if n_ia == 0:
        texto = ARCHIVO_NOTA_TITULARES
    elif n_ia == n:
        texto = ARCHIVO_NOTA_TITULARES_TODO_IA
    else:
        texto = ARCHIVO_NOTA_TITULARES_MEZCLA
    return f'<p class="archivo-nota-ia">{esc_html(texto)}</p>'


def etiqueta_ia_html(con_ia: bool) -> str:
    """Compat: la línea global ya no se usa (marca por pieza). Siempre ''."""
    return ""


def build_title(day: dict, edicion: bool = False) -> str:
    fecha = fmt_date_es(day["id"])
    if edicion and day.get("archivo"):
        d = dt.date.fromisoformat(day["id"])
        return (f"BOE del {d.day} de {MESES[d.month-1]} de {d.year}: lo que se publicó "
                f"y a quién afecta")
    if edicion:
        return f"Edición del {fecha} — La Tercera Cámara"
    return "La Tercera Cámara: BOE, oposiciones y Cortes en claro"


SITE_DESC = "BOE, oposiciones y Cortes en lenguaje claro, con la fuente oficial."

_CAT_PLURAL = {"fiscal": ("fiscal", "fiscales"), "laboral": ("laboral", "laborales"),
               "mercantil": ("mercantil", "mercantiles")}


def _cifras_dia(day: dict):
    boe = day.get("boe", {}) or {}
    stories = boe.get("stories") or []
    m = len((day.get("cortes", {}) or {}).get("feed") or [])
    d = dt.date.fromisoformat(day["id"])
    return stories, len(stories), m, d, f"{d.day} de {MESES[d.month-1]}"


def build_portada_description(day: dict) -> str:
    """Portada y JSON-LD WebSite: marca, secciones clave y cifras del día (≤155 car.)."""
    _, n, m, _, fecha_corta = _cifras_dia(day)
    if n:
        ed = f" {fecha_corta.capitalize()}: {n} disposiciones desarrolladas"
        ed += f" y {m} piezas de las Cortes." if m else "."
    else:
        ed = f" Edición del {fecha_corta}."
    cand = f"{SITE_DESC}{ed}"
    if len(cand) <= 155:
        return cand
    corto = f"{SITE_DESC} {fecha_corta.capitalize()}: {n} disposiciones desarrolladas del BOE." if n else SITE_DESC
    return corto if len(corto) <= 155 else SITE_DESC


def _resumen_edicion(day: dict) -> str:
    """Resumen determinista de la edición, completo, con las materias contadas
    en los datos (sin «otros»). Se usa cuando el objeto de la disposición
    principal no cabe entero: nunca se parte una frase."""
    stories, n, m, _, fecha_corta = _cifras_dia(day)
    if not n:
        return f"Edición del {fecha_corta}" + (f": {m} piezas de las Cortes." if m else ".")
    cuenta: dict = {}
    for st in stories:
        c = st.get("cat")
        if c in _CAT_PLURAL:
            cuenta[c] = cuenta.get(c, 0) + 1
    partes = [f"{k} {_CAT_PLURAL[c][0 if k == 1 else 1]}"
              for c, k in sorted(cuenta.items(), key=lambda x: (-x[1], x[0]))]
    cola = f" Además, {m} piezas de las Cortes." if m else ""
    for usar in range(len(partes), -1, -1):
        mat = f" ({', '.join(partes[:usar])})" if usar else ""
        t = (f"El BOE del {fecha_corta}: {n} disposiciones{mat}, cada una con su dato "
             f"clave y enlace al texto oficial.{cola}")
        if len(t) <= 155:
            return t
    return f"El BOE del {fecha_corta}: {n} disposiciones.{cola}"


def build_meta_description(day: dict) -> str:
    """Máximo 155 caracteres: es lo que muestra Google. Lo concreto va primero.

    El gancho sale del título oficial y va ENTERO o no va: un recorte parcial
    con punto o con «…» puede partir un nombre propio o una cifra
    («346.333.»). Si no cabe entero, se usa el resumen determinista de la
    edición."""
    _, n, m, d, fecha_corta = _cifras_dia(day)
    lead = lead_story(day)
    gancho = _gancho_entero(lead) if lead else ""
    if day.get("archivo"):
        base = (f"El BOE del {fecha_corta} de {d.year} explicado: {n} disposiciones con su "
                f"dato clave y enlace al texto oficial.")
        if gancho and len(base) + 2 + len(gancho) <= 155:
            return f"{base} {gancho}."
        return base
    cola = f" {n} disposiciones del BOE del {fecha_corta}" if n else f" Edición del {fecha_corta}"
    cola += f" y {m} piezas de las Cortes." if m else "."
    if gancho and len(gancho) + 1 + len(cola) <= 155:
        return f"{gancho}.{cola}"
    return _resumen_edicion(day)


def _gancho_entero(lead) -> str:
    """Objeto completo del título oficial, o vacío si trae puntos suspensivos."""
    t = " ".join(objeto_de(titulo_oficial_de(lead)).split()).strip().rstrip(" .,;:")
    if not t or "…" in t or "..." in t:
        return ""
    return primera_mayuscula(t)


# Fechas JSON-LD: Google exige fecha y hora con zona en datePublished/dateModified.
# Los datos solo guardan el día (AAAA-MM-DD), así que se fija una hora determinista:
# 07:40 hora peninsular, la de la edición de la mañana (disparador del BOE). Así el
# HTML no cambia entre builds sin cambios de datos. El offset (+01:00/+02:00) sale de
# zoneinfo según el horario de verano de ese día.
ZONA_ES = ZoneInfo("Europe/Madrid")
HORA_EDICION = (7, 40)
CAMPOS_FECHA_LD = ("datePublished", "dateModified")


def fecha_ld(valor):
    """'2026-10-26' -> '2026-10-26T07:40:00+01:00'; respeta valores que ya traen zona."""
    if not isinstance(valor, str) or not valor:
        return valor
    try:
        if len(valor) == 10:
            d = dt.date.fromisoformat(valor)
            t = dt.datetime(d.year, d.month, d.day, *HORA_EDICION, tzinfo=ZONA_ES)
        else:
            t = dt.datetime.fromisoformat(valor)
            if t.tzinfo is None:
                t = t.replace(tzinfo=ZONA_ES)
    except ValueError:
        return valor
    return t.isoformat(timespec="seconds")


def _fechas_ld(x):
    if isinstance(x, dict):
        return {k: (fecha_ld(v) if k in CAMPOS_FECHA_LD else _fechas_ld(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [_fechas_ld(v) for v in x]
    return x


def jsonld_script(objetos: list[dict]) -> str:
    objetos = _fechas_ld(objetos)
    grafo = {"@context": "https://schema.org", "@graph": objetos}
    payload = json.dumps(grafo, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")           # nunca cerrar el <script> por accidente
    return f'<script type="application/ld+json">{payload}</script>'


def jsonld_portada(day: dict, permalink_abs: str) -> str:
    """Portada: describe lo que la portada enseña de verdad, que son titulares
    y enlaces, no los títulos oficiales completos. Esos se declaran en la página
    de la edición, que es donde están escritos. Los datos estructurados tienen
    que coincidir con el contenido visible."""
    editor = {"@type": "Organization", "name": "La Tercera Cámara", "url": SITE_URL}
    elementos = []
    stories = (day.get("boe", {}) or {}).get("stories") or []
    for i, s in enumerate(stories):
        elementos.append({
            "@type": "ListItem", "position": len(elementos) + 1,
            "name": s.get("headline", ""),
            "url": f"{permalink_abs}#{ancla_de(s, i)}",
        })
    for n, f in enumerate((day.get("cortes", {}) or {}).get("feed") or [], start=1):
        elementos.append({
            "@type": "ListItem", "position": len(elementos) + 1,
            "name": f.get("headline", ""),
            "url": f"{permalink_abs}#cortes-{n}",
        })
    return jsonld_script([
        {"@type": "WebSite", "name": "La Tercera Cámara", "url": SITE_URL,
         "description": build_portada_description(day), "inLanguage": "es-ES",
         "publisher": editor, "dateModified": day["id"]},
        {"@type": "CollectionPage", "url": SITE_URL,
         "name": build_title(day), "inLanguage": "es-ES",
         "mainEntity": {"@type": "ItemList", "numberOfItems": len(elementos),
                        "itemListElement": elementos}},
    ])


def jsonld_for_day(day: dict, page_url: str) -> str:
    """Datos estructurados de la edición.

    Regla: en `name` de una norma va SIEMPRE su título oficial. El titular de la
    casa es editorial y va en `alternativeHeadline`. Publicar el titular como
    nombre de la norma, junto a su identificador BOE-A-…, sería afirmar a una
    máquina que la norma se llama así — exactamente lo que este proyecto se
    prohíbe a sí mismo.
    """
    editor = {"@type": "Organization", "name": "La Tercera Cámara", "url": SITE_URL}
    objetos: list[dict] = [{
        "@type": "WebSite",
        "name": "La Tercera Cámara",
        "url": SITE_URL,
        "description": build_portada_description(day),
        "inLanguage": "es-ES",
        "publisher": editor,
        "dateModified": day["id"],
    }]

    # La edición como pieza: el artículo que Google y las redes enseñan de la
    # página. El titular es el <title> de la edición, sin adornos.
    objetos.append({
        "@type": "NewsArticle",
        "headline": recortar(build_title(day, edicion=True), 110),
        "description": build_meta_description(day),
        "datePublished": day["id"],
        "dateModified": day["id"],
        "inLanguage": "es-ES",
        "url": page_url,
        "image": [OG_IMAGE],
        "author": editor,
        "publisher": editor,
        "mainEntityOfPage": {"@type": "WebPage", "@id": page_url},
    })

    fecha_norma = fecha_boe_iso(day)          # la del sumario leído, no la de hoy
    for s in (day.get("boe", {}) or {}).get("stories") or []:
        oficial = titulo_oficial_de(s)
        item = {
            "@type": "Legislation",
            "name": oficial or s.get("headline", ""),
            "datePublished": fecha_norma,
            "inLanguage": "es-ES",
            "legislationJurisdiction": "ES",
            "isBasedOn": s.get("url") or page_url,
            "subjectOf": {"@type": "WebPage", "url": page_url},
        }
        if oficial and s.get("headline"):
            item["alternativeHeadline"] = s["headline"]
        if s.get("ref", "").startswith("BOE-"):
            item["legislationIdentifier"] = s["ref"]
        if s.get("url"):
            item["url"] = s["url"]
        if s.get("dept"):
            item["legislationPassedBy"] = {"@type": "GovernmentOrganization", "name": s["dept"]}
        objetos.append(item)

    for f in (day.get("cortes", {}) or {}).get("feed") or []:
        item = {
            "@type": "NewsArticle",
            "headline": recortar(f.get("headline", ""), 110),
            "description": f.get("standfirst", ""),
            "datePublished": day["id"],
            "inLanguage": "es-ES",
            "image": [OG_IMAGE],
            "author": editor,
            "publisher": editor,
            "mainEntityOfPage": {"@type": "WebPage", "@id": page_url},
        }
        if f.get("source", {}).get("url"):
            item["isBasedOn"] = f["source"]["url"]
        objetos.append(item)

    return jsonld_script(objetos)


def render_ssr_fragments(day: dict, dias: list[dict] | None = None) -> dict:
    """Todos los trozos de HTML/estado que hacen falta para pintar una edición."""
    cov_hidden, cov_html = render_coverage_note_ssr(day)
    sb_hidden, sb_html = render_scoreboard_ssr(day)
    frag = {
        "EDITION_DATE": fmt_date_es(day["id"]).upper(),
        "TICKER": render_ticker_ssr(day),
        "BOE_STATS": render_boe_stats_ssr(day),
        "BOE_GRID": render_boe_grid_ssr(day),
        "BOE_NOTE": render_boe_note_ssr(day),
        "NOMBRAMIENTOS": render_nombramientos_ssr(day),
        "COVERAGE_HIDDEN": "hidden" if cov_hidden else "",
        "COVERAGE_NOTE": cov_html,
        "CHAMBER_CARDS": render_chamber_cards_ssr(day),
        "SCOREBOARD_HIDDEN": "hidden" if sb_hidden else "",
        "SCOREBOARD": sb_html,
        "CORTES_FEED": render_cortes_feed_ssr(day),
    }
    if dias is not None:
        frag["DAYSTRIP"] = render_daystrip_ssr(dias, day["id"])
    return frag


# ---------------------------------------------------------------------------
# Construcción y renderizado
# ---------------------------------------------------------------------------

def cortes_congreso(fecha: dt.date) -> dict:
    """Lo que «Las Cortes hoy» cuenta del Congreso: preguntas orales de la
    última sesión de control y preguntas con respuesta escrita (contestadas
    hoy y pendientes). Todo determinista: plantillas sobre datos oficiales, sin
    modelo. Si una de las dos fuentes falla, se publica la otra."""
    import congreso_datos as cd
    import preguntas as pq
    feed: list = []
    scoreboard = None
    aviso = ""
    censo = {}
    try:
        censo = json.loads(ESTADO_CONGRESO.read_text(encoding="utf-8")).get("censo") or {}
    except Exception:                                         # noqa: BLE001
        pass
    censo = cd.elegir_censo(censo, {})
    try:
        filas = cd.descargar_intervenciones(get, log)
        # Antes de redactar: las piezas citan la contestación del Diario de
        # Sesiones si ya está leída. Un fallo aquí no quita las preguntas.
        try:
            import respuestas as rp
            rp.actualizar_orales(filas, censo, get, log)
        except Exception as exc:                              # noqa: BLE001
            log(f"Cortes: respuestas orales no disponibles ({exc})")
        orales, aviso = pq.feed_orales(filas, censo, fecha.isoformat(), fmt_date_es, SITE_URL)
        feed += orales
        log(f"Cortes: {len(orales)} piezas de preguntas orales")
    except Exception as exc:                                  # noqa: BLE001
        log(f"Cortes: preguntas orales no disponibles ({exc})")
    try:
        pq.actualizar_escritas(get, post, log)
        try:
            import respuestas as rp
            rp.actualizar_escritas(get, pdf_text, log)
        except Exception as exc:                              # noqa: BLE001
            log(f"Cortes: textos de respuestas escritas no disponibles ({exc})")
        escritas, scoreboard = pq.feed_escritas(pq.cargar_escritas(), fmt_date_es, SITE_URL)
        feed += escritas
        log(f"Cortes: {len(escritas)} piezas de preguntas escritas")
    except Exception as exc:                                  # noqa: BLE001
        log(f"Cortes: preguntas escritas no disponibles ({exc})")
    # Seguimiento legislativo: iniciativas nuevas y cambios de fase de hoy.
    try:
        import tramitacion as tr
        try:
            detalle = cd.detalle_ordenado(json.loads(ESTADO_CONGRESO.read_text(encoding="utf-8")))
        except Exception:                                     # noqa: BLE001
            detalle = []
        estado_tr, anterior_tr = tr.actualizar(get, log, detalle)
        tr.completar_terminos(estado_tr, pdf_text, log)
        tramites = tr.feed(estado_tr, anterior_tr, dt.date.today().isoformat(), fmt_date_es, SITE_URL)
        feed += tramites
        log(f"Cortes: {len(tramites)} piezas de tramitación")
    except Exception as exc:                                  # noqa: BLE001
        log(f"Cortes: seguimiento legislativo no disponible ({exc})")
    return {"feed": feed, "scoreboard": scoreboard, "aviso": aviso}


def capturar_nombramientos(boe_raw: dict | None) -> list | None:
    """Nombramientos y ceses del sumario, guardados en state/nombramientos.json
    ANTES de que redactar_boe() descarte la sección II. Un fallo aquí no puede
    tumbar la edición: se anota y se sigue sin ellos (None, no lista vacía,
    para que la nota del BOE no diga «0 nombramientos» cuando no lo sabe)."""
    if not boe_raw:
        return None
    try:
        import nombramientos as nb
        regs, fuente = nb.de_un_dia(boe_raw["fecha_boe"], get, log, boe_raw.get("entradas"))
        if fuente == "ninguna":
            return None
        nb.incorporar(regs, boe_raw["fecha_boe"], fuente)
        DIAG["nombramientos"] = {"fecha": boe_raw["fecha_boe"].isoformat(), "fuente": fuente,
                                 "incluidos": len(regs), "descartes": nb.extraer.ultimos_descartes}
        return regs
    except Exception as exc:                                  # noqa: BLE001
        log(f"nombramientos: no se pudieron capturar ({exc})")
        return None


def capturar_provincias(boe_raw: dict | None) -> None:
    """Disposiciones de las secciones I y III con impacto territorial, a
    state/provincias.json. Como capturar_nombramientos(): se hace con el
    sumario completo antes de que redactar_boe() se quede solo con lo que
    desarrolla, y un fallo aquí no tumba la edición."""
    if not boe_raw:
        return
    try:
        import provincias as pv
        regs = pv.extraer(boe_raw.get("entradas") or [], boe_raw["fecha_boe"], log)
        pv.incorporar(regs, boe_raw["fecha_boe"], "html")
        DIAG["provincias"] = {"fecha": boe_raw["fecha_boe"].isoformat(), "incluidos": len(regs),
                              "descartes": pv.extraer.ultimos_descartes}
    except Exception as exc:                                  # noqa: BLE001
        log(f"provincias: no se pudieron capturar ({exc})")


def capturar_empleo(boe_raw: dict | None) -> None:
    """Toda la sección II.B (oposiciones y concursos) a state/empleo.json
    (TC-013). Lee el sumario completo de la API, no las entradas filtradas de
    la edición. Como el resto de capturas, un fallo no tumba la edición."""
    if not boe_raw or not boe_raw.get("sumario"):
        return
    try:
        import empleo as em
        regs = em.extraer(em.entradas_de_sumario(boe_raw["sumario"]), boe_raw["fecha_boe"], log)
        try:
            em.enriquecer(regs, get, log, em.cargar()["registros"])
        except Exception as exc:                              # noqa: BLE001
            log(f"empleo: no se pudieron leer los textos ({exc}); van sin plazo")
        em.incorporar(regs, boe_raw["fecha_boe"], "api")
        DIAG["empleo"] = {"fecha": boe_raw["fecha_boe"].isoformat(), "incluidos": len(regs)}
    except Exception as exc:                                  # noqa: BLE001
        log(f"empleo: no se pudo capturar ({exc})")


def boe_vacio(fecha: dt.date, ultimo: dt.date | None) -> dict:
    """Sección BOE de una edición sin sumario propio. `ultimo` es la fecha del
    sumario más reciente, que tiene su edición: se enlaza, no se copia."""
    if ultimo:
        motivo = ("El BOE no se publica los domingos." if fecha.weekday() == 6
                  else "El BOE de hoy aún no está publicado.")
        extra = f"{motivo} El último es el del {fmt_date_es(ultimo.isoformat())}."
    else:
        extra = "Hoy no se pudo leer el sumario del BOE."
    return {"numero": "", "fecha": "", "fechaISO": "", "sourceUrl": "",
            "counts": {"fiscal": 0, "laboral": 0, "mercantil": 0, "otros": 0},
            "extra": extra, "stories": [],
            **({"ultimo": ultimo.isoformat()} if ultimo else {})}


def construir_dia(fecha: dt.date) -> dict | None:
    log(f"=== Edición del {fecha.isoformat()} ===")
    boe_raw = fetch_boe(fecha)
    nombres = capturar_nombramientos(boe_raw)
    capturar_provincias(boe_raw)
    capturar_empleo(boe_raw)
    congreso = cortes_congreso(fecha)
    if SENADO_ACTIVO:
        senado = fetch_senado()
    else:
        senado = []
        log("Senado: fuera de la automatización (SENADO_ACTIVO = False)")

    DIAG["resumen"] = {
        "boe_entradas": len(boe_raw["entradas"]) if boe_raw else 0,
        "congreso_piezas": len(congreso["feed"]),
        "senado_docs": len(senado),
    }

    anterior = None
    previos = sorted(DATA_DIR.glob("*.json"), reverse=True)
    if previos:
        try:
            anterior = json.loads(previos[0].read_text(encoding="utf-8")).get("cortes")
        except Exception:                                     # noqa: BLE001
            pass

    # fetch_boe retrocede hasta tres días si el sumario de hoy no existe (el
    # BOE no sale los domingos, o aún no se ha publicado). Ese sumario ya tiene
    # su propia edición: repetirlo aquí duplicaba cada disposición en materias,
    # plazos, el archivo y el buscador. La edición de hoy va sin BOE y lo dice.
    # Nombramientos y provincias ya se han capturado arriba: son idempotentes.
    boe_ajeno = None
    if boe_raw and boe_raw["fecha_boe"] != fecha:
        boe_ajeno, boe_raw = boe_raw["fecha_boe"], None
        log(f"BOE: el último sumario es del {boe_ajeno}; la edición de hoy va sin BOE")

    if not boe_raw and not congreso["feed"] and not senado:
        log("No se obtuvo NINGUNA fuente. No se escribe edición.")
        return None

    dia = {
        "id": fecha.isoformat(),
        "label": f"{fecha.day} {MES_ABBR[fecha.month-1]}",
        "boe": redactar_boe(boe_raw, nombramientos=nombres) if boe_raw else boe_vacio(fecha, boe_ajeno),
        "cortes": redactar_cortes(congreso, senado, anterior),
    }
    return completar_referencias(fusionar_curado(dia), boe_raw)


# ---------------------------------------------------------------------------
# Archivo histórico
# ---------------------------------------------------------------------------
#
# Una edición de archivo es SOLO el BOE de su fecha. construir_dia() mezcla
# el BOE con lo que el Congreso publica hoy (preguntas, votaciones, estado del
# Senado): usarlo para el 12 de marzo metería la actividad de hoy en una fecha
# pasada. Por eso aquí no se toca ninguna fuente de Cortes, ni ningún modelo.

NOTA_ARCHIVO = "Edición de archivo: solo incluye el BOE de esta fecha."


def cortes_de_archivo() -> dict:
    """Una sección de Cortes vacía pero con el mismo esquema que la de una
    edición normal: así todas las funciones render_* sirven sin cambios."""
    return {
        "congreso": {"presidenta": "Francina Armengol Socias",
                     "legislatura": f"{LEG_NOMBRE} ({INICIO_LEG.year}– )",
                     "sede": "Plaza de las Cortes, 1, Madrid"},
        "senado": {"presidente": "Pedro Rollán",
                   "legislatura": f"{LEG_NOMBRE} ({INICIO_LEG.year}– )",
                   "sede": "Bailén, 3, Madrid"},
        "scoreboard": None,
        "feed": [],
        "coverage": {"congreso": False, "senado": False, "nota": NOTA_ARCHIVO},
    }


def construir_dia_archivo(fecha: dt.date) -> dict | None:
    """El BOE de `fecha`, redactado sin modelo, o None si ese día no hubo BOE
    (los domingos, normalmente). No retrocede a días anteriores."""
    boe_raw = fetch_boe(fecha, retroceder=False)
    if not boe_raw or boe_raw["fecha_boe"] != fecha:
        return None
    nombres = capturar_nombramientos(boe_raw)
    capturar_provincias(boe_raw)
    capturar_empleo(boe_raw)
    dia = {
        "id": fecha.isoformat(),
        "label": f"{fecha.day} {MES_ABBR[fecha.month-1]}",
        "boe": redactar_boe(boe_raw, determinista=True, nombramientos=nombres),
        "cortes": cortes_de_archivo(),
        "archivo": True,
    }
    # El archivo solo aprovecha las páginas que ya ha leído. El resto queda
    # para el backfill manual, que requiere aprobación.
    return completar_referencias(dia, descargar=False)


def _es_edicion_archivo(ruta: pathlib.Path) -> bool:
    try:
        return bool(json.loads(ruta.read_text(encoding="utf-8")).get("archivo"))
    except Exception:                                         # noqa: BLE001
        return False


def rellenar_archivo(desde: dt.date, hasta: dt.date, lote: int = 30,
                     pausa: float = 1.5) -> list[str]:
    """Escribe ediciones de archivo de `desde` a `hasta`, en orden, hasta un
    máximo de `lote` nuevas. Nunca pisa una edición existente: cada ejecución
    es acotada y se puede reanudar con los mismos parámetros."""
    global _PAUSA_BOE
    _PAUSA_BOE = 1.0
    nuevas: list[str] = []
    d = desde
    while d <= hasta and len(nuevas) < lote:
        destino = DATA_DIR / f"{d.isoformat()}.json"
        if destino.exists():
            d += dt.timedelta(days=1)
            continue
        dia = construir_dia_archivo(d)
        if dia:
            destino.write_text(json.dumps(dia, ensure_ascii=False, indent=2), encoding="utf-8")
            nuevas.append(dia["id"])
            log(f"archivo: escrito data/{dia['id']}.json "
                f"({len(dia['boe']['stories'])} piezas)")
        else:
            log(f"archivo: {d.isoformat()} sin BOE, se salta")
        time.sleep(pausa)          # respeto a la web del BOE entre días
        d += dt.timedelta(days=1)
    log(f"archivo: {len(nuevas)} ediciones nuevas entre {desde} y {hasta}")
    return nuevas



# ---------------------------------------------------------------------------
# Navegación
#
# Una sola pieza de HTML para todas las páginas, con enlaces reales: funciona
# sin JavaScript y los buscadores la recorren entera. Tres pilares, que son las
# tres preguntas con las que llega la gente: qué ha pasado hoy, qué hacen los
# parlamentarios y dónde encuentro esto. En móvil la misma navegación pasa a
# una barra inferior al alcance del pulgar.
#
# Rutas absolutas desde la raíz: el sitio vive en la raíz de su dominio y así
# la misma pieza sirve igual en la portada que tres carpetas más abajo.

_NAV_HTML = ""


def _svg(d: str) -> str:
    return (f'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{d}</svg>')


_ICO = {
    "hoy": _svg('<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4"/>'),
    "parl": _svg('<path d="M3 20a9 9 0 0 1 18 0"/><path d="M7 20a5 5 0 0 1 10 0"/><path d="M2 20h20"/>'),
    "cons": _svg('<path d="M4 5h16M4 12h16M4 19h10"/>'),
    "bus": _svg('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'),
    "vot": _svg('<rect x="4" y="3" width="16" height="18" rx="2"/><path d="m8.5 12 2.5 2.5 4.5-5"/>'),
    "emp": _svg('<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 13h18"/>'),
    "seg": _svg('<circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/><path d="M7 12h3M14 12h3"/>'),
}


def preguntas_publicadas() -> bool:
    """¿Hay páginas en /preguntas/? Solo cuando el estado ya cubre el año
    entero (preguntas.datos_completos); hasta entonces no se generan, y
    enlazarlas desde el menú o el mapa llevaba a un 404."""
    try:
        import preguntas as pq
        e = pq.cargar_escritas()
        return bool(e.get("exp")) and pq.datos_completos(e)
    except Exception:                                         # noqa: BLE001
        return False


def semanas_publicadas() -> bool:
    return any((DATA_DIR / "semanas").glob("*-S*.json"))


MENU_MAX_ENLACES = 9          # UX-4: ningún nivel del menú con más enlaces


# Campaña de las elecciones generales del 29-N. Un solo interruptor: con True,
# el panel «Parlamento» enlaza al hub /elecciones/2026/ (en lugar de «Los 350
# diputados») y la portada lleva una línea discreta hacia él. Tras el
# escrutinio, ponerlo a False y volver a generar: todo vuelve a como estaba.
# Desde PR-U1 sale del estado único de legislatura (legislatura.py): solo con
# las Cortes disueltas. Con la XVI constituida vale False.
CAMPANA_29N = legislatura.campana_29n()


def linea_campana_portada() -> str:
    """Línea discreta en la portada hacia el hub (sin tarjeta ni subrayado)."""
    if not CAMPANA_29N:
        return ""
    return ('<p class="campana-29n"><a href="/elecciones/2026/">Elecciones generales del 29-N: '
            'escaños y candidaturas al Congreso, provincia a provincia&nbsp;→</a></p>')


def render_nav() -> str:
    global _NAV_HTML
    if _NAV_HTML:
        return _NAV_HTML
    import congreso_datos as cd

    def enlace(href, titulo, sub=""):
        sub = f'<span>{esc_html(sub)}</span>' if sub else ""
        return f'<li><a href="{href}"><b>{esc_html(titulo)}</b>{sub}</a></li>'

    # UX-4: cinco entradas (Hoy, Empleo, Parlamento, Buscar, Más), ningún nivel
    # con más de MENU_MAX_ENLACES enlaces y ninguna URL repetida en la barra.
    # Las entradas con panel son <button> (abren y cierran; aria-expanded
    # cierto): cada URL sale una sola vez, dentro de su panel. Sin JS el panel
    # se abre igual con el ratón o el tabulador (:hover / :focus-within) y en
    # móvil la barra inferior enlaza a la portada de cada sección. Los grupos
    # parlamentarios se listan en /diputados/ y las materias en /temas/.
    def pilar(clave, ico, nombre, titulo, enlaces):
        return (f'<li class="pilar" data-pilar="{clave}">'
                f'<button type="button" class="pilar-b" aria-expanded="false" aria-controls="panel-{clave}">'
                f'{_ICO[ico]}<span>{nombre}</span></button>'
                f'<div class="panel" id="panel-{clave}"><p class="panel-t">{titulo}</p>'
                f'<ul class="panel-l">{"".join(enlaces)}</ul></div></li>')

    def directo(clave, ico, nombre, href):
        return (f'<li class="pilar pilar-directo" data-pilar="{clave}">'
                f'<a class="pilar-b" href="{href}">{_ICO[ico]}<span>{nombre}</span></a></li>')

    hoy = [enlace("/", "Edición de hoy", "El BOE y las Cortes del día, explicados"),
           enlace("/#h-boe", "El BOE de hoy", "Lo que se publica y a quién afecta"),
           enlace("/#h-cortes", "Las Cortes hoy", "Qué registran, preguntan y votan")]
    if semanas_publicadas():
        hoy.append(enlace("/semana/", "La semana", "Cada lunes, la semana anterior en una página"))
    hoy += [enlace("/ediciones/", "Archivo de ediciones", "Todos los días publicados"),
            enlace("/seguir/", "Seguir con RSS", "Cada diputado, provincia, materia o ley, en tu lector")]
    # Campaña del 29-N (CAMPANA_29N): «Elecciones 29-N» ocupa el sitio de «Los
    # 350 diputados», que ya se enlaza desde /diputados/. El panel sigue con
    # MENU_MAX_ENLACES enlaces como máximo (UX-4). En primer nivel no cabe: a
    # 375 px la barra inferior y a 768 px la caja de búsqueda se rompen.
    parlamento = [enlace("/diputados/", "El hemiciclo", "Los 350 escaños, uno a uno, y cada grupo"),
                  (enlace("/elecciones/2026/", "Elecciones 29-N",
                          "Escaños y candidaturas al Congreso, provincia a provincia") if CAMPANA_29N else
                   enlace("/diputados/todos/", "Los 350 diputados", "Uno a uno, en orden alfabético de apellido")),
                  enlace("/seguimiento/", "Seguimiento", "Qué se tramita, cómo se vota y qué se pregunta"),
                  enlace("/votaciones/", "Votaciones", "Qué se votó y qué votó cada diputado"),
                  enlace("/tramitacion/", "Leyes en tramitación", "Qué se tramita, en qué fase y con qué plazos")]
    if preguntas_publicadas():
        parlamento.append(enlace("/preguntas/", "Preguntas al Gobierno", "Qué contesta el Gobierno y qué sigue pendiente"))
    if sesiones_publicadas():
        parlamento.append(enlace("/sesiones/", "Sesiones de control", "Qué se pregunta al Gobierno en el Pleno y qué contesta"))
    parlamento += [enlace("/rankings/", "Rankings", "Participación, disidencia, afinidad entre grupos"),
                   enlace("/provincias/", "Tu provincia", "Sus diputados, qué se pregunta sobre ella y qué publica el BOE")]
    mas = [enlace("/normas/", "Normas, una a una", "Una ficha por disposición del BOE"),
           enlace("/temas/", "Todas las materias", "El BOE ordenado por asunto"),
           enlace("/plazos/", "Plazos que vencen", "Lo que aún se puede recurrir o solicitar"),
           enlace("/nombramientos/", "Nombramientos y ceses", "Quién entra y quién sale de cada cargo público"),
           enlace("/mapa/", "Todo el sitio", "Cada sección y cada página, en un solo lugar")]

    pilares = (pilar("hoy", "hoy", "Hoy", "El día a día del Estado", hoy)
               + directo("empleo", "emp", "Empleo", "/empleo/")
               + pilar("parlamento", "parl", "Parlamento", "Así vota y así trabaja cada diputado", parlamento)
               + directo("buscar", "bus", "Buscar", "/buscar/")
               + pilar("mas", "cons", "Más", "Normas, materias, plazos y el resto del sitio", mas))

    _NAV_HTML = (
        '<nav class="nav" aria-label="Secciones"><div class="nav-in">'
        '<a class="nav-marca" href="/" aria-label="La Tercera Cámara, portada">LTC</a>'
        f'<ul class="nav-pilares">{pilares}</ul>'
        '<form class="nav-buscar" action="/buscar/" method="get" role="search">'
        f'{_ICO["bus"]}'
        '<input type="search" name="q" autocomplete="off" spellcheck="false" '
        'placeholder="Buscar normas, diputados, materias…" aria-label="Buscar en La Tercera Cámara">'
        '<kbd aria-hidden="true">/</kbd>'
        '<div class="nav-res" role="listbox" hidden></div></form>'
        '</div></nav>'
        '<nav class="tabbar" aria-label="Navegación principal">'
        f'<a href="/" data-pilar="hoy" data-abre="hoy">{_ICO["hoy"]}<span>Hoy</span></a>'
        f'<a href="/empleo/" data-pilar="empleo">{_ICO["emp"]}<span>Empleo</span></a>'
        f'<a href="/diputados/" data-pilar="parlamento" data-abre="parlamento">{_ICO["parl"]}<span>Parlamento</span></a>'
        f'<a href="/buscar/" data-pilar="buscar" data-abre="buscar">{_ICO["bus"]}<span>Buscar</span></a>'
        f'<a href="/mapa/" data-pilar="mas" data-abre="mas">{_ICO["cons"]}<span>Más</span></a>'
        '</nav>')
    return _NAV_HTML

TITULAR_LARGO = 80


# Analítica: Cloudflare Web Analytics, sin cookies ni almacenamiento en el
# navegador (comprobado en la web publicada, ARQUITECTURA.md §13). El token del
# sitio es PÚBLICO —viaja en el HTML de cada página— y lo da el panel de
# Cloudflare (Web Analytics › terceracamara.es › instalación manual). Vacío:
# no se inserta ninguna baliza.
CF_ANALYTICS_TOKEN = "bf1c995fc01d4b0abad70863ced6154d"


def baliza_analitica(token: str | None = None) -> str:
    token = CF_ANALYTICS_TOKEN if token is None else token
    if not re.fullmatch(r"[0-9A-Za-z]{16,64}", token or ""):
        if token:
            log(f"  AVISO: CF_ANALYTICS_TOKEN no tiene forma de token ({token!r}); sin baliza")
        return ""
    # Igual que el fragmento que da el panel: type="module" (se ejecuta
    # diferido, sin bloquear la lectura de la página).
    return ("<script type=\"module\" src=\"https://static.cloudflareinsights.com/beacon.min.js\" "
            f"data-cf-beacon='{{\"token\": \"{token}\"}}'></script>")


def jsonld_migas(miga_html: str, canonical: str) -> dict | None:
    """BreadcrumbList sacado de la miga visible (TC-005): mismos nombres, mismo
    orden y los enlaces resueltos contra la URL canónica de la página. El
    último elemento es la página actual (el <span aria-current="page">).
    Así los datos estructurados coinciden siempre con lo que se ve."""
    from urllib.parse import urljoin
    partes = re.findall(r'<a\s[^>]*href="([^"]*)"[^>]*>(.*?)</a>|<span[^>]*aria-current="page"[^>]*>(.*?)</span>',
                        miga_html or "", re.S)
    elementos = []
    for href, texto_a, texto_actual in partes:
        nombre = html_mod.unescape(re.sub(r"<[^>]+>", "", texto_a or texto_actual)).strip()
        if not nombre:
            continue
        url = urljoin(canonical, html_mod.unescape(href)) if href else canonical
        elementos.append({"@type": "ListItem", "position": len(elementos) + 1, "name": nombre, "item": url})
    if len(elementos) < 2:
        return None
    return {"@type": "BreadcrumbList", "itemListElement": elementos}


def _replace_placeholders(html: str, frag: dict) -> str:
    # Migas en JSON-LD (TC-005): toda página con miga visible y sin
    # BreadcrumbList propio lo recibe aquí, derivado de la miga.
    if frag.get("MIGA") and frag.get("CANONICAL") and "BreadcrumbList" not in frag.get("JSONLD", ""):
        miga_ld = jsonld_migas(frag["MIGA"], html_mod.unescape(frag["CANONICAL"]))
        if miga_ld:
            frag = {**frag, "JSONLD": frag.get("JSONLD", "") + "\n" + jsonld_script([miga_ld])}
    # La navegación es la misma en todas las páginas: se pone aquí para que
    # ninguna plantilla ni ningún generador de páginas pueda olvidarla.
    if "__SSR_NAV__" in html:
        html = html.replace("__SSR_NAV__", render_nav())
    if "__SSR_ANALITICA__" in html:
        html = html.replace("__SSR_ANALITICA__", baliza_analitica())
    # Etiqueta de IA: si la plantilla la pide y el render no la rellenó, se
    # quita el marcador SIN dejar línea en blanco (si no, cambian miles de
    # páginas que reutilizan template_norma sin texto de Gemini).
    frag.setdefault("IA_ETIQUETA", "")
    frag.setdefault("IA_MARCA", "")
    if not frag.get("MATERIAS_BOE"):
        html = re.sub(r"\n[ 	]*__SSR_MATERIAS_BOE__[ 	]*", "", html)
    frag.setdefault("MATERIAS_BOE", "")
    if not frag.get("HISTORIAL"):
        html = re.sub(r"\n[ \t]*__SSR_HISTORIAL__[ \t]*", "", html)
    frag.setdefault("HISTORIAL", "")
    if not frag.get("IA_MARCA"):
        html = re.sub(r"\n[ \t]*__SSR_IA_MARCA__[ \t]*", "", html)
    if not frag.get("IA_ETIQUETA"):
        html = re.sub(r"\n[ \t]*__SSR_IA_ETIQUETA__[ \t]*", "", html)
    # Un titular largo (un título oficial de ley, un asunto votado) no puede ir
    # en el cuerpo y las mayúsculas del de portada: se le pone una clase para
    # que vaya en letra normal y más pequeña. El umbral es de caracteres vistos.
    titular = frag.get("HEADLINE")
    if titular and len(html_mod.unescape(re.sub(r"<[^>]+>", "", titular))) > TITULAR_LARGO:
        html = html.replace('<h1 class="display">', '<h1 class="display display-largo">', 1)
    for clave, valor in frag.items():
        html = html.replace(f"__SSR_{clave}__", valor)
    # Red de seguridad: un marcador sin sustituir (una plantilla editada, una
    # clave que se renombra) no puede llegar al lector. Se avisa y se borra.
    sueltos = sorted(set(re.findall(r"__SSR_[A-Z_]+__", html)))
    if sueltos:
        log(f"  AVISO: marcadores sin sustituir, se eliminan: {', '.join(sueltos)}")
        for m in sueltos:
            html = html.replace(m, "")
    # Correcciones (TC-017): la página corregida enlaza a su entrada en
    # /correcciones/. El registro es editorial/correcciones.json.
    if frag.get("CANONICAL"):
        corr = _correcciones_por_pagina()
        if corr:
            import registro_correcciones as rc
            ruta = rc.ruta_de_canonical(html_mod.unescape(frag["CANONICAL"]))
            if ruta in corr:
                html = rc.marcar(html, corr[ruta], esc_html, fmt_date_es)
    return html


_CORRECCIONES: dict | None = None


def _correcciones_por_pagina() -> dict:
    """Registro de correcciones por ruta, leído una vez por pase. Si está mal
    formado se avisa y no se marca nada (el CI lo para en tests/test_correcciones.py)."""
    global _CORRECCIONES
    if _CORRECCIONES is None:
        try:
            import registro_correcciones as rc
            _CORRECCIONES = rc.por_pagina(rc.cargar())
        except Exception as exc:                              # noqa: BLE001
            log(f"correcciones: registro ilegible ({exc}); no se marcan páginas")
            _CORRECCIONES = {}
    return _CORRECCIONES


# --- Fechas de última modificación reales -----------------------------------
#
# No sirve el mtime del fichero: actions/checkout deja todo con la hora del
# checkout, así que cada día parecería que han cambiado las 300 ediciones. Y no
# sirve la fecha de la edición: cuando curated/ añade o corrige algo en un día
# ya publicado, esa página CAMBIA y hay que decírselo al buscador.
# Se lleva un registro propio: si el HTML generado difiere del que hay en disco,
# esa edición se modificó hoy; si no, conserva su fecha anterior.

MANIFIESTO = ESTADO / "ediciones.json"
# Huella (sha1) del HTML de cada edición la última vez que se pintó. Desde la
# publicación por artefacto no queda el HTML en el disco entre pases, así que
# el «¿ha cambiado?» se compara con la huella y no con el fichero.
HUELLAS = ESTADO / "ediciones_huellas.json"


def _cargar_huellas() -> dict:
    try:
        return json.loads(HUELLAS.read_text(encoding="utf-8")) if HUELLAS.exists() else {}
    except Exception as exc:                                  # noqa: BLE001
        log(f"  state/ediciones_huellas.json ilegible ({exc}); se reconstruye")
        return {}


def _cargar_manifiesto() -> dict:
    if MANIFIESTO.exists():
        try:
            return json.loads(MANIFIESTO.read_text(encoding="utf-8"))
        except Exception as exc:                              # noqa: BLE001
            log(f"  state/ediciones.json ilegible ({exc}); se reconstruye")
    return {}


def _guardar_manifiesto(m: dict) -> None:
    ESTADO.mkdir(exist_ok=True)
    MANIFIESTO.write_text(json.dumps(m, ensure_ascii=False, indent=2, sort_keys=True),
                          encoding="utf-8")


def ids_de_ediciones() -> list[str]:
    """Todas las ediciones publicadas alguna vez, no solo la ventana de render."""
    ids = set()
    for p in EDICIONES_DIR.glob("*.html"):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem):
            ids.add(p.stem)
    for p in DATA_DIR.glob("*.json"):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem):
            ids.add(p.stem)
    return sorted(ids)



def render_parlamento_ssr() -> tuple[bool, str]:
    """El bloque de parlamentarios en portada.

    Hasta ahora la sección solo se alcanzaba por el pie, que es donde va lo
    que no le importa a nadie. Es la única parte del sitio que no habla del
    día de hoy sino de los cuatro años: merece puerta propia."""
    try:
        datos = json.loads((DATOS_DIR / "parlamento.json").read_text(encoding="utf-8"))
        hemi = (DATOS_DIR / "hemiciclo.svg").read_text(encoding="utf-8")
    except Exception:                                         # noqa: BLE001
        return True, ""

    dip = datos.get("diputados") or []
    if not dip:
        return True, ""

    grupos = len({d.get("gs") for d in dip if d.get("gs")})
    circ = len({d.get("c") for d in dip if d.get("c")})
    hablaron = sum(1 for d in dip if d.get("ult"))
    disidentes = sum(1 for d in dip if d.get("ds"))
    u = datos.get("ultimaSesion") or ""
    fecha = f"{u[6:8]}/{u[4:6]}/{u[0:4]}" if len(u) == 8 else ""

    destacados = sorted(dip, key=lambda d: -(d.get("iv") or 0))[:4]
    filas = "".join(
        f'<li><a href="diputados/{esc_attr(d["s"])}.html">'
        f'<span class="dip-nombre">{esc_html(d["n"])}</span>'
        f'<span class="dip-meta">{esc_html(d.get("g",""))} · {esc_html(nombre_circunscripcion(d.get("c","")))}</span>'
        f'<span class="dip-cifras">{d.get("iv",0)} intervenciones</span></a></li>'
        for d in destacados)

    cifras = "".join(
        f'<div class="stat"><div class="label">{e}</div><div class="n">{v}</div></div>'
        for e, v in [("Diputados con ficha", len(dip)), ("Grupos", grupos),
                     ("Circunscripciones", circ),
                     ("Se apartaron de su grupo", disidentes)])

    import congreso_datos as cd
    dp = cd.diputacion_permanente(CONGRESO_ESTADO)
    pie = legislatura.pie_hemiciclo_portada(bool(dp))
    if pie is None:
        pie = (f"{hablaron} intervinieron en la última sesión de la que tenemos constancia, "
               f"la del {fecha}." if fecha and hablaron else
               "Recuentos sobre las publicaciones oficiales del Congreso, sin adjetivos.")

    # Los <title> se quitan (la ficha la pinta el script) pero los data-d se
    # quedan: son los que permiten ver quién ocupa cada escaño al pasar el
    # ratón, igual que en la página de diputados.
    hemi = re.sub(r"<title>.*?</title>", "", hemi, flags=re.S)

    try:
        ultimas = (DATOS_DIR / "ultimas-votaciones.html").read_text(encoding="utf-8")
    except Exception:                                         # noqa: BLE001
        ultimas = ""
    return False, (
        legislatura.rotulo_archivo_portada() +
        (f'<div class="portada-vt"><h3 class="rotulo">Lo último que se ha votado</h3>{ultimas}</div>'
         if ultimas else "") +
        f'<div class="stats">{cifras}</div>'
        f'<div class="portada-hemi">{hemi}'
        f'<div id="hemiciclo-app" data-src="datos/parlamento.json" data-base="diputados/" '
        f'data-compacto></div></div>'
        f'<script src="assets/parlamento.js" defer></script>'
        f'<p class="aside-note">{esc_html(pie)}</p>'
        f'<ul class="rejilla-dip portada-dip">{filas}</ul>')


def _leer_fragmento(nombre: str) -> str:
    try:
        return (DATOS_DIR / nombre).read_text(encoding="utf-8")
    except Exception:                                         # noqa: BLE001
        return ""


def render_empleo_portada_ssr(day0: dict, estado: dict | None = None) -> str:
    """UX-4 (8): módulo de empleo de la portada: cuántas convocatorias de
    procesos selectivos trae el BOE de la edición y un enlace a /empleo/. Sin
    convocatorias ese día no se pinta nada (sin JS). Qué es «del día»:
    empleo.convocatorias_del_dia."""
    try:
        import empleo as em
        estado = estado if estado is not None else em.cargar()
        fecha = str((day0.get("boe") or {}).get("fechaISO") or "")[:10]
        n = em.convocatorias_del_dia(estado, fecha)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  portada: sin módulo de empleo ({exc})")
        return ""
    if n <= 0:
        return ""
    cifra = "1 convocatoria" if n == 1 else f"{n} convocatorias"
    return (f'<section class="empleo-hoy" aria-labelledby="eh-h">'
            f'<h2 id="eh-h" class="eh-t"><b>{cifra}</b> de empleo público en el BOE del '
            f'{esc_html(fmt_date_es(fecha))}</h2>'
            f'<p class="eh-s">Oposiciones y procesos selectivos publicados ese día, por organismo '
            f'y provincia. <a href="/empleo/">Ver en Empleo&nbsp;→</a></p></section>')


def renderizar_index(dias: list[dict]) -> None:
    """Portada: escaparate, no archivo.

    Cada pieza aparece con titular y una línea de qué hace; el texto completo
    vive en la página de la edición, que es la que se indexa para ese día. Eso
    quita el muro de texto y, de paso, deja de competir consigo misma en el
    buscador con contenido duplicado.

    No lleva JavaScript: todo el contenido está en el HTML servido y cada día
    se alcanza por un enlace real, no por estado de una SPA."""
    import portada as _portada
    day0 = dias[0]
    permalink = f"ediciones/{day0['id']}.html"
    cov_hidden, cov_html = render_coverage_note_ssr(day0)
    sb_hidden, sb_html = render_scoreboard_ssr(day0)
    parl_hidden, parl_html = render_parlamento_ssr()

    emp_hoy = 0
    try:
        import empleo as _em
        _est = _em.cargar()
        _f_boe = str((day0.get("boe") or {}).get("fechaISO") or "")[:10]
        emp_hoy = _em.convocatorias_del_dia(_est, _f_boe)
    except Exception:                                         # noqa: BLE001
        pass
    _, _, _, _, _fecha_corta = _cifras_dia(day0)
    _f_nomb = (day0.get("boe") or {}).get("fechaISO") or ""
    _nomb_regs = render_nombramientos_ssr_regs(_f_nomb) if _f_nomb else []

    frag = {
        "TITLE": esc_html(build_title(day0)),
        "META_DESC": esc_attr(build_portada_description(day0)),
        "JSONLD": jsonld_portada(day0, f"{SITE_URL}{permalink}"),
        "EDITION_DATE": fmt_date_es(day0["id"]).upper(),
        "EDITION_DATE_CORTA": esc_html(_portada.fecha_corta_cabecera(day0["id"])),
        "PUERTA_ENTRADA": _portada.render_puerta_entrada(),
        "CIFRAS_PORTADA": _portada.render_cifras_portada(
            day0, empleo_hoy=emp_hoy, fecha_corta=_fecha_corta,
            nombramientos_hoy=len(_nomb_regs)
        ),
        "AHORA_BOE": _portada.render_ahora_boe(
            day0, permalink, ancla_fn=ancla_de, resumen_fn=una_linea, marca_fn=marca_ia_corta_html),
        "DESTACADOS_PORTADA": _portada.render_destacados(hoy=day0["id"]),
        "DAYSTRIP": _portada.render_daystrip_compacto(dias, day0["id"]),
        "DATELINE": render_dateline_ssr(day0, permalink),
        "BOE_LEAD": render_boe_lead_ssr(day0, permalink),
        "BOE_DESTACADOS": _portada.render_boe_destacados_portada(
            day0, permalink, cat_label=CAT_LABEL, una_linea_fn=una_linea, ancla_fn=ancla_de
        ),
        "BOE_RESTO": render_boe_resto_ssr(day0, permalink),
        "BOE_NOTE": render_boe_note_ssr(day0),
        "NOMBRAMIENTOS": _portada.render_nombramientos_portada(day0, permalink, _nomb_regs),
        "COVERAGE_HIDDEN": "hidden" if cov_hidden else "",
        "COVERAGE_NOTE": cov_html,
        "CHAMBER_CARDS": render_chamber_cards_ssr(day0),
        "DECRETOS_LEY": render_decretos_ley_ssr(dias),
        "SCOREBOARD_HIDDEN": "hidden" if sb_hidden else "",
        "SCOREBOARD": sb_html,
        "CORTES_LEAD": render_cortes_lead_ssr(day0, permalink),
        "CORTES_RESTO": render_cortes_resto_ssr(day0, permalink),
        "PERMALINK_HOY": permalink,
        "FECHA_HOY": esc_html(fmt_date_es(day0["id"])),
        "PARLAMENTO_HIDDEN": "hidden" if parl_hidden else "",
        "PARLAMENTO": parl_html,
        "VOTACIONES_BANNER": (legislatura.bloque_portada()
                              or _leer_fragmento("votaciones-banner.html")),
        "CAMPANA": linea_campana_portada(),
        "PIE_MATERIAS": pie_materias(),
        "IA_ETIQUETA": "",
    }
    html = _replace_placeholders(TEMPLATE.read_text(encoding="utf-8"), frag)
    escribir_si_cambia(OUTPUT, html)
    log(f"index.html generado ({len(html)} bytes, sin JavaScript)")


def renderizar_ediciones(dias: list[dict]) -> list[dict]:
    """Una página estática por edición (ediciones/AAAA-MM-DD.html): URL propia,
    indexable y enlazable por separado — la palanca principal para que cada día
    de contenido pueda encontrarse en buscadores y agentes de IA, no solo hoy.

    La cadena anterior/siguiente se teje sobre TODAS las ediciones publicadas,
    no sobre la ventana de render: si no, la más antigua de la ventana se queda
    sin enlace hacia atrás y todo el archivo anterior queda inalcanzable."""
    EDICIONES_DIR.mkdir(exist_ok=True)
    plantilla = TEMPLATE_EDICION.read_text(encoding="utf-8")
    manifiesto_prev = _cargar_manifiesto()
    manifiesto_nuevo = dict(manifiesto_prev)
    hoy = dt.date.today().isoformat()

    ids_todas = ids_de_ediciones()
    pos = {ident: i for i, ident in enumerate(ids_todas)}
    cambiadas = []
    huellas = _cargar_huellas()
    import hashlib

    for day in sorted(dias, key=lambda d: d["id"]):
        ident = day["id"]
        page_url = f"{SITE_URL}ediciones/{ident}.html"
        try:
            frag = render_ssr_fragments(day)
            if day.get("archivo"):
                # En el archivo no hay actividad de Cortes de ese día: en vez
                # de una sección vacía, un aviso con lo que sí está al día.
                frag["CORTES_HIDDEN"] = "hidden"
                frag["ARCHIVO_AVISO"] = (
                    '<section class="view"><p class="aside-note"><b>Edición de archivo.</b> '
                    'Incluye solo el BOE de este día. Lo que votan y preguntan los diputados '
                    'está en <a class="srclink" href="/votaciones/">Votaciones</a>'
                    + (' y en <a class="srclink" href="/preguntas/">Preguntas al Gobierno</a>'
                       if preguntas_publicadas() else
                       ' y en <a class="srclink" href="/seguimiento/">Seguimiento</a>')
                    + '.</p></section>')
            else:
                frag["CORTES_HIDDEN"] = ""
                frag["ARCHIVO_AVISO"] = ""
            frag["TITLE"] = esc_html(build_title(day, edicion=True))
            frag["META_DESC"] = esc_attr(build_meta_description(day))
            frag["CANONICAL"] = page_url
            frag["JSONLD"] = jsonld_for_day(day, page_url)
            frag["LABEL_LARGO"] = esc_html(fmt_date_es(ident))
            frag["IA_ETIQUETA"] = ""

            i = pos.get(ident, 0)
            anterior = ids_todas[i - 1] if i > 0 else None
            siguiente = ids_todas[i + 1] if i + 1 < len(ids_todas) else None
            frag["PREV_LINK"] = (f'<a class="srclink" rel="prev" href="{anterior}.html">← '
                                  f'{esc_html(fmt_date_es(anterior))}</a>') if anterior else ""
            frag["NEXT_LINK"] = (f'<a class="srclink" rel="next" href="{siguiente}.html">'
                                  f'{esc_html(fmt_date_es(siguiente))} →</a>') if siguiente else ""

            html = _replace_placeholders(plantilla, frag)
        except Exception as exc:                              # noqa: BLE001
            # Una edición con datos curados raros no puede tumbar la publicación
            # entera: se salta, se deja constancia y el resto sale.
            log(f"  ediciones/{ident}.html NO regenerada: {exc}")
            DIAG.setdefault("ediciones_fallidas", []).append({"id": ident, "error": str(exc)[:200]})
            continue

        destino = EDICIONES_DIR / f"{ident}.html"
        huella = hashlib.sha1(html.encode("utf-8")).hexdigest()
        if ident in huellas:
            cambio = huellas[ident] != huella
        else:
            # Sin huella previa: una edición nueva (no está en el manifiesto)
            # cambia; una ya publicada se compara con el disco si hay fichero
            # y, si no lo hay (primer pase con este registro), no se da por
            # cambiada, para no anunciar como nuevas cientos de ediciones.
            cambio = (ident not in manifiesto_prev
                      or (destino.exists() and _sin_version(destino.read_text(encoding="utf-8")) != html))
        huellas[ident] = huella
        escribir_si_cambia(destino, html)
        if cambio:
            # Una edición de archivo no «cambia» por reenlazarla con la
            # siguiente: su lastmod es su fecha, estable, para que el sitemap
            # no diga cada día que cientos de páginas son nuevas.
            manifiesto_nuevo[ident] = ident if day.get("archivo") else hoy
            cambiadas.append(page_url)
        else:
            manifiesto_nuevo.setdefault(ident, ident)

    for ident in ids_todas:
        manifiesto_nuevo.setdefault(ident, ident)
    _guardar_manifiesto(manifiesto_nuevo)
    HUELLAS.write_text(json.dumps(huellas, sort_keys=True, indent=0), encoding="utf-8")

    entradas = [{"id": i, "url": f"{SITE_URL}ediciones/{i}.html",
                 "lastmod": manifiesto_nuevo.get(i, i)} for i in ids_todas]
    log(f"ediciones/: {len(entradas)} en el archivo, {len(cambiadas)} regeneradas hoy")
    DIAG["urls_cambiadas"] = cambiadas
    return entradas


def renderizar_archivo(entradas: list[dict], dias: list[dict]) -> list[dict]:
    """ediciones/index.html y una página por mes (ediciones/AAAA-MM.html).

    GitHub Pages no sirve listados de directorio: sin estas páginas, /ediciones/
    devuelve un 404 y las ediciones que salen de la ventana de render se quedan
    sin ningún enlace que las alcance. Con el archivo histórico son cientos de
    ediciones, así que el índice lleva un índice de meses y el mes más reciente,
    y cada mes su propia página. Devuelve las páginas de mes para el sitemap."""
    titulares = {}
    for d in dias:
        lead = lead_story(d)
        if lead and lead.get("headline"):
            titulares[d["id"]] = lead["headline"]

    por_mes: dict[str, list[dict]] = {}
    for e in sorted(entradas, key=lambda x: x["id"], reverse=True):
        por_mes.setdefault(e["id"][:7], []).append(e)

    def nombre_mes(clave: str) -> str:
        a, m = clave.split("-")
        t = f"{MESES[int(m) - 1]} de {a}"
        return t[:1].upper() + t[1:]

    por_dia = {d["id"]: d for d in dias}

    def lista(clave: str) -> str:
        filas = [f'<h2>{esc_html(nombre_mes(clave))}</h2><ul class="archivo">']
        for e in por_mes[clave]:
            titular = titulares.get(e["id"], "")
            extra = f' — <span class="arch-tit">{esc_html(recortar(titular, 90))}</span>' if titular else ""
            # Solo si el titular mostrado viene de Gemini (redaccion_ia en el lead).
            lead = lead_story(por_dia[e["id"]]) if e["id"] in por_dia else None
            marca = (" " + marca_ia_corta_html(lead)) if lead and lead.get("redaccion_ia") else ""
            filas.append(f'<li><a href="{e["id"]}.html">{esc_html(fmt_date_es(e["id"]))}</a>{extra}{marca}</li>')
        filas.append("</ul>")
        return "\n".join(filas)

    meses = sorted(por_mes, reverse=True)
    indice_meses = ""
    if meses:
        items = "".join(
            f'<li><a href="{m}.html">{esc_html(nombre_mes(m))}</a> '
            f'<span class="ref">{len(por_mes[m])} ediciones</span></li>' for m in meses)
        indice_meses = f'<h2>Por meses</h2><ul class="archivo archivo-meses">{items}</ul>'

    def jsonld(nombre, url, partes):
        return jsonld_script([{
            "@type": "CollectionPage", "name": nombre, "url": url, "inLanguage": "es-ES",
            "isPartOf": {"@type": "WebSite", "url": SITE_URL},
            "hasPart": [{"@type": "WebPage", "url": e["url"],
                         "name": f"Edición del {fmt_date_es(e['id'])}"} for e in partes[:50]],
        }])

    plantilla = TEMPLATE_ARCHIVO.read_text(encoding="utf-8")
    ids_archivo = [e["id"] for e in entradas]
    ia_archivo = nota_archivo_titulares_html(ids_archivo, por_dia)
    desc = (f"Archivo completo de La Tercera Cámara: {len(entradas)} ediciones "
            f"diarias del BOE y las Cortes, cada una con su enlace permanente.")
    frag = {
        "TITLE": esc_html("Archivo de ediciones — La Tercera Cámara"),
        "META_DESC": esc_attr(recortar(desc, 155)),
        "CANONICAL": f"{SITE_URL}ediciones/",
        "H1": "Archivo de ediciones",
        "TOTAL": f"{len(entradas)} ediciones publicadas",
        "LISTA": indice_meses + ("\n" + lista(meses[0]) if meses else ""),
        "JSONLD": jsonld("Archivo de ediciones — La Tercera Cámara", f"{SITE_URL}ediciones/",
                         sorted(entradas, key=lambda x: x["id"], reverse=True)),
        "IA_ETIQUETA": ia_archivo,
    }
    escribir_si_cambia(EDICIONES_DIR / "index.html", _replace_placeholders(plantilla, frag))

    paginas = []
    for i, m in enumerate(meses):
        nav = []
        if i + 1 < len(meses):
            nav.append(f'<a class="srclink" href="{meses[i + 1]}.html">← {esc_html(nombre_mes(meses[i + 1]))}</a>')
        nav.append('<a class="srclink" href="./">Todos los meses</a>')
        if i > 0:
            nav.append(f'<a class="srclink" href="{meses[i - 1]}.html">{esc_html(nombre_mes(meses[i - 1]))} →</a>')
        titulo = f"Ediciones de {nombre_mes(m).lower()}: el BOE día a día"
        d_mes = (f"Las {len(por_mes[m])} ediciones de La Tercera Cámara de {nombre_mes(m).lower()}: "
                 "qué publicó el BOE cada día y a quién afecta, con enlace al texto oficial.")
        url = f"{SITE_URL}ediciones/{m}.html"
        frag_m = {
            "TITLE": esc_html(f"{titulo} — La Tercera Cámara"),
            "META_DESC": esc_attr(recortar(d_mes, 155)),
            "CANONICAL": url,
            "H1": esc_html(f"Ediciones de {nombre_mes(m).lower()}"),
            "TOTAL": f"{len(por_mes[m])} ediciones este mes",
            "LISTA": f'<p class="aside-note">{" · ".join(nav)}</p>\n' + lista(m),
            "JSONLD": jsonld(titulo, url, por_mes[m]),
            "IA_ETIQUETA": nota_archivo_titulares_html([e["id"] for e in por_mes[m]], por_dia),
        }
        escribir_si_cambia(EDICIONES_DIR / f"{m}.html", _replace_placeholders(plantilla, frag_m))
        # lastmod estable: la edición más reciente del mes.
        paginas.append({"url": url, "lastmod": por_mes[m][0]["id"]})
    log(f"ediciones/: índice con {len(entradas)} entradas y {len(meses)} páginas de mes")
    return paginas


RE_REF_BOE = re.compile(r"^BOE-[A-Z]-\d{4}-\d+$")


def ref_norma(story: dict) -> str:
    """El identificador oficial, que es lo que da una URL estable y única."""
    r = (story.get("ref") or "").strip()
    return r if RE_REF_BOE.fullmatch(r) else ""


def ficha_link(story: dict, prefijo: str = "../normas/") -> str:
    r = ref_norma(story)
    if not r:
        return ""
    return (f'<a class="srclink fichalink" href="{prefijo}{r}.html">Ficha completa</a>')


def pie_enlaces_boe(story: dict, prefijo_ficha: str = "../normas/") -> str:
    """Marca IA (si toca) + Ficha completa, sin duplicar enlaces."""
    partes = []
    m = marca_ia_html(story)
    if m:
        partes.append(m)
    f = ficha_link(story, prefijo_ficha)
    if f:
        partes.append(f)
    return "".join(partes)


def materias_enlaces(s: dict, prefijo: str = "../") -> str:
    """Fila «Materias» de la ficha de una norma: enlaces a /temas/<slug>.html
    de las materias en que cae (las mismas reglas que llenan esas páginas,
    materias_de), sin repetir ninguna. Vacío si no cae en ninguna."""
    nombres = {slug: nombre for slug, nombre, _ in MATERIAS}
    slugs = list(dict.fromkeys(materias_de(titulo_oficial_de(s), s.get("headline", ""))))
    enlaces = [f'<a href="{prefijo}temas/{slug}.html">{esc_html(nombres[slug])}</a>'
               for slug in slugs if slug in nombres]
    if not enlaces:
        return ""
    return f'<dt>Materias</dt><dd class="ficha-materias">{" · ".join(enlaces)}</dd>'


def pie_materias(prefijo: str = "") -> str:
    """Línea discreta del pie de la portada con las 17 materias, una vez cada
    una. El índice /temas/ ya está en la línea de enlaces del pie."""
    enlaces = " · ".join(f'<a class="srclink" href="{prefijo}temas/{slug}.html">{esc_html(nombre)}</a>'
                         for slug, nombre, _ in MATERIAS)
    return f'<nav class="pie-materias" aria-label="Materias">Por materias: {enlaces}</nav>'


def _ficha_filas(s: dict, day: dict) -> str:
    """La tabla de datos duros. Es lo que un buscador y un agente de IA pueden
    leer sin interpretar prosa, y lo que busca quien llega desde Google."""
    filas = []
    def fila(k, v):
        if v:
            filas.append(f"<dt>{esc_html(k)}</dt><dd>{esc_html(v)}</dd>")
    d = s.get("datos") or {}
    fila("Identificador", s.get("ref", ""))
    fila("Publicado", fmt_date_es(fecha_boe_iso(day)))
    fila("Organismo", s.get("dept", ""))
    if d.get("desde") and d.get("hasta"):
        fila("Vigencia", f"del {d['desde']} al {d['hasta']}")
    elif d.get("hasta"):
        fila("Hasta", d["hasta"])
    fila("Entrada en vigor", d.get("vigor", ""))
    fila("Importe", d.get("importe", ""))
    fila("Plazo", d.get("plazo", ""))
    return "".join(filas)


def jsonld_for_norma(s: dict, day: dict, page_url: str) -> str:
    oficial = titulo_oficial_de(s)
    editor = {"@type": "Organization", "name": "La Tercera Cámara", "url": SITE_URL}
    norma = {
        "@type": "Legislation",
        "name": oficial or s.get("headline", ""),
        "datePublished": fecha_boe_iso(day),
        "inLanguage": "es-ES",
        "legislationJurisdiction": "ES",
        "url": page_url,
    }
    if oficial and s.get("headline"):
        norma["alternativeHeadline"] = s["headline"]
    if ref_norma(s):
        norma["legislationIdentifier"] = s["ref"]
    if s.get("url"):
        norma["isBasedOn"] = s["url"]
    if s.get("dept"):
        norma["legislationPassedBy"] = {"@type": "GovernmentOrganization", "name": s["dept"]}

    articulo = {
        "@type": "NewsArticle",
        "headline": recortar(s.get("headline", ""), 110),
        "description": recortar(oficial, 260),
        "datePublished": fecha_boe_iso(day),
        "dateModified": day["id"],
        "inLanguage": "es-ES",
        "author": editor,
        "publisher": editor,
        "isBasedOn": s.get("url") or SITE_URL,
        "url": page_url,
        "image": [OG_IMAGE],
        "mainEntityOfPage": {"@type": "WebPage", "@id": page_url},
        "about": norma,
    }
    miga = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Portada", "item": SITE_URL},
            {"@type": "ListItem", "position": 2, "name": "Archivo",
             "item": f"{SITE_URL}ediciones/"},
            {"@type": "ListItem", "position": 3, "name": fmt_date_es(day["id"]),
             "item": f"{SITE_URL}ediciones/{day['id']}.html"},
            {"@type": "ListItem", "position": 4, "name": recortar(s.get("headline", ""), 90),
             "item": page_url},
        ],
    }
    return jsonld_script([articulo, miga])


def indice_normas(todos: list[dict]) -> list[dict]:
    """Todas las fichas de norma publicadas, para el sitemap, sin pintar
    ninguna. Antes el sitemap solo llevaba las de la ventana de render y una
    norma de hace dos meses desaparecía de él aunque su página siguiera ahí."""
    vistas, salida = set(), []
    for day in sorted(todos, key=lambda d: d["id"]):
        for s_ in (day.get("boe", {}) or {}).get("stories") or []:
            ref = ref_norma(s_)
            if ref and ref not in vistas and (NORMAS_DIR / f"{ref}.html").exists():
                vistas.add(ref)
                salida.append({"url": f"{SITE_URL}normas/{ref}.html", "lastmod": day["id"],
                               "id": ref})
    return salida


# PR-E6: bloque discreto hacia /empleo/ en las fichas /normas/ de materia
# «laboral» (las mismas que salen en /temas/laboral.html, materias_de) o que
# citan el Estatuto Básico del Empleado Público. Determinista, sin red.
# Cita del EBEP: la sigla con límites de palabra (EBEP o TREBEP), el nombre
# «Estatuto Básico del Empleado Público» (con o sin «texto refundido de la
# Ley del») o «Real Decreto Legislativo 5/2015». «5/2015» solo no vale:
# hay otras normas 5/2015 (Ley 5/2015, Real Decreto 925/2015…).
RE_CITA_EBEP = re.compile(
    r"\b(?:TR)?EBEP\b"
    r"|estatuto\s+b[aá]sico\s+del\s+empleado\s+p[uú]blico"
    r"|real\s+decreto\s+legislativo\s+5/2015\b",
    re.I)
ENLACE_EMPLEO_NORMA = "/empleo/"
ENLACE_SUELDOS_NORMA = "/empleo/sueldos-funcionarios.html"


def _textos_norma(s: dict) -> list[str]:
    """Todo el texto guardado de una norma: título oficial, titular,
    entradilla, cuerpo, claves y el texto de la disposición (materia)."""
    out = []
    for k in ("titulo_oficial", "headline", "standfirst", "materia"):
        v = s.get(k)
        if isinstance(v, str):
            out.append(v)
    for k in ("body", "claves"):
        v = s.get(k)
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, list):
            out.extend(x for x in v if isinstance(x, str))
    return out


def cita_ebep(s: dict) -> bool:
    return any(RE_CITA_EBEP.search(t) for t in _textos_norma(s))


def norma_enlaza_empleo(s: dict) -> bool:
    """True si la norma está en /temas/laboral.html o cita el EBEP."""
    if "laboral" in materias_de(titulo_oficial_de(s), s.get("headline", "")):
        return True
    return cita_ebep(s)


def _linea_temas_portada() -> str:
    try:
        import temas as _temas
        return _temas.linea_portada()
    except Exception:                                         # noqa: BLE001
        return ""


def bloque_tema_norma(s: dict, _cache: list | None = None) -> str:
    try:
        import temas as _temas
        return _temas.bloque_norma(s, _cache)
    except Exception:                                         # noqa: BLE001
        return ""


def bloque_empleo_norma(s: dict) -> str:
    """Párrafo discreto con enlaces a /empleo/ y a la guía de sueldos, o ''.

    Los enlaces son fijos: no dependen de que el fichero exista en el
    directorio de salida (empleo/ se genera antes que normas/, pero así no
    importa el orden ni si se regenera solo una parte)."""
    if not norma_enlaza_empleo(s):
        return ""
    return ('<p class="norma-empleo">Empleo público: '
            f'<a href="{ENLACE_EMPLEO_NORMA}">oposiciones y concursos publicados en el BOE</a> · '
            f'<a href="{ENLACE_SUELDOS_NORMA}">sueldos oficiales de funcionarios por grupo</a></p>')


def _historial_norma(s: dict, idx: dict, existentes: set[str]) -> str:
    try:
        return referencias_boe.render(s, idx, existentes)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  historial de {s.get('ref', '')}: {exc}")
        return ""


def titulos_seo_normas(dias: list[dict], todos: list[dict] | None = None) -> dict:
    """ref -> <title> de su ficha, con la materia del título oficial.

    El desempate mira todas las ediciones guardadas (todos), no solo las que
    se pintan en este pase, para que el título de una ficha no dependa de la
    ventana. Reglas en titulos_norma.py."""
    normas: dict[str, tuple[str, str]] = {}
    fuente = list(todos) if todos is not None else []
    vistos = {str(d.get("id")) for d in fuente}
    fuente += [d for d in dias if str(d.get("id")) not in vistos]
    for d in fuente:
        for s in (d.get("boe", {}) or {}).get("stories") or []:
            ref = ref_norma(s)
            if ref and ref not in normas:
                normas[ref] = (titulo_oficial_de(s), s.get("headline", ""), s.get("dept", ""))
    return titulos_norma.titulos_finales(normas)


def descripciones_seo_normas(dias: list[dict], todos: list[dict] | None = None) -> dict:
    """ref -> meta description, con desempate sobre todas las ediciones guardadas."""
    normas: dict[str, tuple[str, str]] = {}
    fuente = list(todos) if todos is not None else []
    vistos = {str(d.get("id")) for d in fuente}
    fuente += [d for d in dias if str(d.get("id")) not in vistos]
    for d in fuente:
        for s in (d.get("boe", {}) or {}).get("stories") or []:
            ref = ref_norma(s)
            if ref and ref not in normas:
                normas[ref] = (titulo_oficial_de(s), s.get("headline", ""))
    return titulos_norma.descripciones_finales(normas)


def linea_materias_boe(s: dict) -> str:
    """Línea «Materias de la norma: …» con las materias oficiales del análisis
    del BOE. Vacía si la norma no las tiene guardadas."""
    try:
        ms = referencias_boe.materias_de_story(s)
    except Exception:                                         # noqa: BLE001
        return ""
    if not ms:
        return ""
    return ('<p class="materias-boe"><span class="materias-boe-rotulo">Materias de la norma:</span> '
            + esc_html(" · ".join(ms)) + "</p>")


def renderizar_normas(dias: list[dict], todos: list[dict] | None = None) -> list[dict]:
    """Una página por disposición del BOE.

    Es la palanca de posicionamiento que faltaba: nadie busca «BOE del 19 de
    septiembre», la gente busca «Orden INT/977/2026» o «prórroga controles
    fronterizos Italia». Una URL por norma, con el título oficial en el
    <title>, el dato duro en una ficha legible por máquina y el enlace a la
    fuente, es lo que compite por esa consulta. Y son cientos de páginas nuevas
    con contenido distinto entre sí, no una sola que lo repite todo."""
    if not TEMPLATE_NORMA.exists():
        log("  template_norma.html no está; no se generan fichas por norma")
        return []
    NORMAS_DIR.mkdir(exist_ok=True)
    plantilla = TEMPLATE_NORMA.read_text(encoding="utf-8")
    fichas, escritas = [], 0
    try:
        fuente_refs = list(todos) if todos is not None else referencias_boe.leer_dias(DATA_DIR, log)
        # Las ediciones que se están pintando mandan sobre las del disco.
        por_id = {str(d.get("id")): d for d in fuente_refs}
        for d in dias:
            por_id[str(d.get("id"))] = d
        idx_refs = referencias_boe.indice(list(por_id.values()))
    except Exception as exc:                                  # noqa: BLE001
        log(f"  referencias: no se pudo construir el índice: {exc}")
        idx_refs = {"normas": {}, "inversas": {}}
    existentes_refs = {p.stem for p in NORMAS_DIR.glob("BOE-*.html")}
    for d in dias:
        for x in (d.get("boe", {}) or {}).get("stories") or []:
            if ref_norma(x):
                existentes_refs.add(ref_norma(x))

    titulos_seo = titulos_seo_normas(dias, todos)
    descripciones_seo = descripciones_seo_normas(dias, todos)
    for day in sorted(dias, key=lambda d: d["id"]):
        stories = (day.get("boe", {}) or {}).get("stories") or []
        conocidas = [x for x in stories if ref_norma(x)]
        for s in conocidas:
            ref = ref_norma(s)
            page_url = f"{SITE_URL}normas/{ref}.html"
            oficial = titulo_oficial_de(s)
            titulo_seo = titulos_seo.get(ref) or titulos_norma.titulo_base(oficial, s.get("headline", ""))
            try:
                relacionadas = "".join(
                    f'<li><a href="{esc_attr(ref_norma(o))}.html">{esc_html(o.get("headline",""))}</a>'
                    + (marca_ia_wrap(o) if o.get("redaccion_ia") else "")
                    + '</li>'
                    for o in conocidas if ref_norma(o) != ref)[:12000]
                frag = {
                    "TITLE": esc_html(titulo_seo),
                    "META_DESC": esc_attr(descripciones_seo.get(ref) or titulos_norma.descripcion(
                        oficial, "", s.get("headline", ""))),
                    "CANONICAL": page_url,
                    "JSONLD": jsonld_for_norma(s, day, page_url),
                    "EDITION_DATE": esc_html(fmt_date_es(day["id"])),
                    "MIGA": (f'<a href="../">Portada</a> › <a href="../ediciones/">Archivo</a> › '
                             f'<a href="../ediciones/{day["id"]}.html">{esc_html(fmt_date_es(day["id"]))}</a>'
                             f' › <span aria-current="page">{esc_html(s.get("ref",""))}</span>'),
                    "KICKER": esc_html(CAT_LABEL.get(s.get("cat") or "otros", "Varios")),
                    "HEADLINE": esc_html(titulos_norma.encabezado(s.get("headline", ""), oficial)),
                    "IA_ETIQUETA": "",
                    "IA_MARCA": (f'<p class="ia-pieza-wrap">{marca_ia_html(s)}</p>' if s.get("redaccion_ia") else ""),
                    "STANDFIRST": esc_html(primera_mayuscula(oficial)),
                    "MATERIAS_BOE": linea_materias_boe(s),
                    "FICHA": _ficha_filas(s, day) + materias_enlaces(s),
                    # PR-E6: enlace discreto a /empleo/ tras el texto, solo en
                    # normas de materia laboral o que citan el EBEP.
                    "CUERPO": cuerpo_boe_ssr(s) + bloque_empleo_norma(s) + bloque_tema_norma(s),
                    "HISTORIAL": _historial_norma(s, idx_refs, existentes_refs),
                    "FUENTE": (f'Texto oficial: <a class="srclink" href="{esc_attr(s.get("url",""))}" '
                               f'target="_blank" rel="noopener">{esc_html(s.get("ref",""))} en el BOE ↗</a>'
                               if s.get("url") else "Fuente: Boletín Oficial del Estado."),
                    "RELACIONADAS": relacionadas,
                    "RELACIONADAS_HIDDEN": "" if relacionadas else "hidden",
                }
                html = _replace_placeholders(plantilla, frag)
            except Exception as exc:                          # noqa: BLE001
                log(f"  normas/{ref}.html NO generada: {exc}")
                continue
            destino = NORMAS_DIR / f"{ref}.html"
            if escribir_si_cambia(destino, html):
                escritas += 1
            fichas.append({"url": page_url, "lastmod": day["id"], "id": ref})

    _indice_normas(dias, plantilla)
    log(f"normas/: {len(fichas)} fichas ({escritas} escritas o actualizadas)")
    return fichas


def _indice_normas(dias: list[dict], plantilla: str) -> None:
    """normas/index.html. GitHub Pages no lista directorios: sin esta página la
    carpeta devuelve 404 y el enlace del pie apunta a la nada."""
    import indices as ix
    bloques, vistas, cats, total = [], set(), {}, 0
    for day in sorted(dias, key=lambda d: d["id"], reverse=True):
        # Una norma, una vez: la edición del domingo no la repite.
        xs = []
        for x in (day.get("boe", {}) or {}).get("stories") or []:
            if ref_norma(x) and x["ref"] not in vistas:
                vistas.add(x["ref"])
                xs.append(x)
        if not xs:
            continue
        html = ""
        for g in ix.series(xs, lambda x: ix.firma_serie(titulo_oficial_de(x), x.get("dept", ""))):
            c = g[0].get("cat", "otros")
            cats[c] = cats.get(c, 0) + len(g)
            total += len(g)
            if len(g) > 1:
                html += ix.fila_serie(g, lambda x: x.get("headline", ""), lambda x: f'{ref_norma(x)}.html',
                                      lambda x: x.get("ref", ""), tipo=c, color=c,
                                      meta_extra=ix.organo(g[0].get("dept", "")),
                                      marca=lambda x: marca_ia_wrap(x))
                continue
            x = g[0]
            dept = ix.organo(x.get("dept", ""))
            html += ix.fila(f'{ref_norma(x)}.html', x.get("headline", ""),
                            [ix.etiqueta(CAT_LABEL.get(c, c), "ix-cat")]
                            + ([f'<span>{esc_html(dept)}</span>'] if dept else [])
                            + [f'<span class="ix-mono">{esc_html(x["ref"])}</span>'],
                            tipo=c, color=c, clase="ix-norma",
                            texto=ix.texto_filtro(x.get("headline", ""), dept, x["ref"]),
                            despues=marca_ia_wrap(x))
        bloques.append(ix.grupo(fmt_date_es(fecha_boe_iso(day) or day["id"]), len(xs), html))
    orden_c = sorted(cats.items(), key=lambda kv: -kv[1])
    cuerpo = ((ix.cifras([(total, f"normas en {len(bloques)} días", True)]
                         + [(n, CAT_LABEL.get(c, c), False) for c, n in orden_c[:3]])
               + ix.barra_filtro([("*", "Todas", total, "")] + [(c, CAT_LABEL.get(c, c), n, c) for c, n in orden_c],
                                 "Filtrar por palabra, ministerio o identificador BOE…")
               + "".join(bloques) + ix.SCRIPT)
              if bloques else "<p>Todavía no hay fichas publicadas.</p>")
    url = f"{SITE_URL}normas/"
    frag = {
        "TITLE": "Todas las normas del BOE, una a una | La Tercera Cámara",
        "META_DESC": esc_attr("Índice de las disposiciones del BOE cubiertas por La Tercera Cámara: "
                              "una ficha por norma, con el dato clave y el enlace oficial."),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{
            "@type": "CollectionPage", "name": "Fichas por norma", "url": url,
            "inLanguage": "es-ES",
            "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara",
                         "url": SITE_URL}}]),
        "EDITION_DATE": esc_html(fmt_date_es(dt.date.today().isoformat())),
        "MIGA": ('<a href="../">Portada</a> › <span aria-current="page">Normas</span>'),
        "KICKER": "Índice",
        "HEADLINE": "Una ficha por norma",
        "STANDFIRST": ("Cada disposición del BOE que hemos cubierto tiene su propia página, "
                       "con el dato duro por delante y el texto oficial a un clic."),
        "FICHA": "", "CUERPO": cuerpo, "FUENTE": "Fuente: Boletín Oficial del Estado.",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    }
    escribir_si_cambia(NORMAS_DIR / "index.html", _replace_placeholders(plantilla, frag))


MES_NUM = {m.lower(): i + 1 for i, m in enumerate(MESES)}
_NUM_PALABRA = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
                "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11,
                "doce": 12, "quince": 15, "veinte": 20, "treinta": 30}


def fecha_es_a_iso(texto: str) -> str:
    """«7 de octubre de 2026» -> «2026-10-07». Devuelve "" si no es una fecha."""
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóúñ]+)\s+de\s+(\d{4})", texto or "", re.I)
    if not m:
        return ""
    mes = MES_NUM.get(m.group(2).lower())
    if not mes:
        return ""
    try:
        return dt.date(int(m.group(3)), mes, int(m.group(1))).isoformat()
    except ValueError:
        return ""


def sumar_plazo(desde_iso: str, plazo: str) -> str:
    """«dos meses» desde la publicación -> fecha ISO. Cálculo de calendario, no
    de días hábiles: por eso en la página se marca como orientativo y se remite
    al texto oficial, que es el que manda."""
    if not (desde_iso and plazo):
        return ""
    m = re.match(r"(\w+)\s+(d[íi]as?|meses?|a[ñn]os?)", plazo.strip(), re.I)
    if not m:
        return ""
    bruto = m.group(1).lower()
    n = int(bruto) if bruto.isdigit() else _NUM_PALABRA.get(bruto, 0)
    if not n:
        return ""
    unidad = m.group(2).lower()
    try:
        d = dt.date.fromisoformat(desde_iso)
    except ValueError:
        return ""
    if unidad.startswith("d"):
        return (d + dt.timedelta(days=n)).isoformat()
    if unidad.startswith("a"):
        try:
            return d.replace(year=d.year + n).isoformat()
        except ValueError:
            return d.replace(year=d.year + n, day=28).isoformat()
    mes = d.month - 1 + n
    anio, mes = d.year + mes // 12, mes % 12 + 1
    import calendar
    return dt.date(anio, mes, min(d.day, calendar.monthrange(anio, mes)[1])).isoformat()


def recolectar_plazos(dias: list) -> list:
    """La agenda de vencimientos: todo lo que tiene fecha de caducidad y sigue
    abierto. Es la información más útil que da este sitio y la que nadie agrega:
    el BOE publica el plazo dentro de cada norma y nunca en una lista."""
    hoy = dt.date.today().isoformat()
    filas = []
    for day in dias:
        pub = fecha_boe_iso(day)
        for s_ in (day.get("boe", {}) or {}).get("stories") or []:
            d = s_.get("datos") or {}
            vence, clase, nota = "", "", ""
            if d.get("hasta"):
                vence, clase = fecha_es_a_iso(d["hasta"]), "Vigencia"
                nota = "Fecha que fija la propia norma."
            elif d.get("plazo") and d.get("plazo_publico"):
                vence = sumar_plazo(pub, d["plazo"])
                clase = "Plazo abierto"
                nota = f"{d['plazo']} desde la publicación ({fmt_date_es(pub)}). Cómputo orientativo."
            if not vence or vence < hoy:
                continue
            filas.append({"vence": vence, "clase": clase, "nota": nota,
                          "titular": s_.get("headline", ""), "ref": s_.get("ref", ""),
                          "url": (f"{SITE_URL}normas/{s_['ref']}.html"
                                  if ref_norma(s_) else f"{SITE_URL}ediciones/{day['id']}.html"),
                          "fuente": s_.get("url", ""), "origen": "BOE",
                          "dept": s_.get("dept", ""), "pub": pub})
        for f in (day.get("cortes", {}) or {}).get("feed") or []:
            m = re.search(rf"hasta el (\d{{1,2}} de (?:{MESES_RE}) de \d{{4}})",
                          " ".join(f.get("body") or []), re.I)
            if not m:
                continue
            vence = fecha_es_a_iso(m.group(1))
            if not vence or vence < hoy:
                continue
            filas.append({"vence": vence, "clase": "Enmiendas", "nota": "Plazo fijado por la Mesa.",
                          "titular": f.get("headline", ""), "ref": f.get("source", {}).get("label", ""),
                          "url": f"{SITE_URL}ediciones/{day['id']}.html",
                          "fuente": f.get("source", {}).get("url", ""),
                          "origen": "Congreso", "dept": "", "pub": day["id"]})
    vistos, unicas = set(), []
    for f in sorted(filas, key=lambda x: (x["vence"], x["titular"])):
        k = (f["vence"], f["ref"])
        if k not in vistos:
            vistos.add(k); unicas.append(f)
    return unicas


def _slug_txt(t: str) -> str:
    import unicodedata
    base = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:50] or "sin-nombre"



# ------------------------------------------------------------ versión de assets
# assets/ se sirve con caché de horas y la URL no cambiaba: tras un cambio de
# diseño se veía HTML nuevo con CSS viejo. Al final del pase, cada referencia a
# un CSS/JS propio en el HTML publicado lleva «?v=<hash corto del contenido>».
# Es determinista (mismo fichero, mismo hash) y se aplica sobre el disco, después
# de huellas, sitemap e IndexNow: esos siguen viendo el HTML sin versión, así que
# un cambio de CSS no marca páginas como nuevas.
ASSETS_DIR = ROOT / "assets"
_RE_ASSET = re.compile(r'((?:\.\./|\./|/)*assets/([\w.-]+\.(?:css|js)))(?:\?v=[0-9a-f]+)?(?=["\'])')


def _sin_version(html: str) -> str:
    return _RE_ASSET.sub(lambda m: m.group(1), html)


def huellas_assets(carpeta: pathlib.Path | None = None) -> dict:
    """{nombre: hash corto} de los CSS y JS de assets/."""
    import hashlib
    carpeta = carpeta or ASSETS_DIR
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest()[:10]
            for f in sorted(carpeta.glob("*")) if f.suffix in (".css", ".js") and f.is_file()}


def versionar_html(html: str, huellas: dict) -> str:
    def sub(m):
        h = huellas.get(m.group(2))
        return f"{m.group(1)}?v={h}" if h else m.group(0)
    return _RE_ASSET.sub(sub, html)


def versionar_assets(raiz: pathlib.Path = ROOT) -> int:
    """Pone ?v= en todo el HTML publicable. Devuelve cuántos ficheros cambian."""
    huellas = huellas_assets(raiz / "assets")
    sys.path.insert(0, str(raiz / "tools"))
    from montar_sitio import leer_publicables
    vistos, n = set(), 0
    for patron, _oblig in leer_publicables():
        for base in raiz.glob(patron):
            ficheros = base.rglob("*.html") if base.is_dir() else [base]
            for f in ficheros:
                if f.suffix != ".html" or f in vistos or not f.is_file():
                    continue
                vistos.add(f)
                texto = f.read_text(encoding="utf-8")
                if "assets/" in texto:
                    nuevo = versionar_html(texto, huellas)
                    if nuevo != texto:
                        f.write_text(nuevo, encoding="utf-8")
                        n += 1
    log(f"assets: ?v= en {n} páginas ({', '.join(f'{k}={v}' for k, v in huellas.items())})")
    return n

def escribir_si_cambia(ruta: pathlib.Path, texto: str) -> bool:
    """Escribe solo si el contenido es distinto. Git ya ignora los ficheros
    idénticos, pero así tampoco se toca el disco ni la fecha de modificación,
    y queda claro en el log cuántas páginas cambian de verdad en cada pase."""
    try:
        if ruta.exists() and ruta.read_text(encoding="utf-8") == texto:
            return False
    except Exception:                                         # noqa: BLE001
        pass
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    return True


# Canales Atom por entidad (feeds.py): {(carpeta, página): (fichero .xml, título)}.
# Lo llena renderizar_feeds() antes de pintar las páginas, y _pagina_suelta()
# anuncia el canal en la página que le corresponde: así ningún generador de
# páginas (tampoco los módulos que no importan build.py) tiene que acordarse.
FEEDS_PAGINA: dict = {}


def _anunciar_feed(html: str, carpeta: pathlib.Path, nombre: str) -> str:
    feed = FEEDS_PAGINA.get((carpeta.name, nombre))
    if not feed:
        return html
    import feeds as fd
    html = html.replace("</head>", fd.enlace_alternate(feed[0], feed[1]) + "\n</head>", 1)
    return html.replace('<dl class="ficha">', fd.boton(feed[0]) + '<dl class="ficha">', 1)


def fecha_datos_congreso() -> str:
    """Último día en que se consultaron los datos abiertos del Congreso
    (state/congreso.json, «dias_mirados»), como DD/MM/AAAA. Es un dato real del
    estado, no la fecha del pase: si hoy no se consultó, no se dice hoy. Sin
    estado legible devuelve "" y no se pinta ninguna fecha."""
    try:
        estado = json.loads(ESTADO_CONGRESO.read_text(encoding="utf-8"))
        dias = [dt.datetime.strptime(d, "%d/%m/%Y").date()
                for d in estado.get("dias_mirados") or []]
    except (OSError, ValueError, TypeError, AttributeError):
        return ""
    return max(dias).strftime("%d/%m/%Y") if dias else ""


def _fuente_con_fecha(fuente: str, fecha: str) -> str:
    """Condiciones de reutilización del Congreso (congreso.es/cem/aviso-legal):
    citar la fuente y la fecha de la última actualización. Si la línea de fuente
    cita al Congreso y aún no lleva fecha, se le añade una vez."""
    if not fecha or "Congreso" not in fuente or "actualizad" in fuente.lower():
        return fuente
    return f"{fuente} Datos del Congreso actualizados el {fecha}."


def _pagina_suelta(plantilla: str, carpeta: pathlib.Path, nombre: str, frag: dict) -> None:
    """Todas las páginas auxiliares comparten la plantilla de ficha: un diseño,
    un sitio donde tocarlo."""
    carpeta.mkdir(exist_ok=True)
    if frag.get("FUENTE"):
        frag = {**frag, "FUENTE": _fuente_con_fecha(frag["FUENTE"], fecha_datos_congreso())}
    escribir_si_cambia(carpeta / nombre,
                       _anunciar_feed(_replace_placeholders(plantilla, frag), carpeta, nombre))


def renderizar_plazos(dias: list) -> list:
    if not TEMPLATE_NORMA.exists():
        return []
    import indices as ix
    filas = recolectar_plazos(dias)
    hoy = dt.date.today()
    tramos = [("Hoy", 0, 0), ("Mañana", 1, 1), ("Esta semana", 2, 7),
              ("Este mes", 8, 31), ("Más adelante", 32, 10**6)]
    por_tramo = {n: [] for n, _a, _b in tramos}
    for f in filas[:300]:
        quedan = (dt.date.fromisoformat(f["vence"]) - hoy).days
        for n, desde, hasta in tramos:
            if desde <= quedan <= hasta:
                por_tramo[n].append((quedan, f))
                break
    bloques, anclados = [], set()
    for n, _a, _b in tramos:
        xs = por_tramo[n]
        if not xs:
            continue
        html = ""
        for quedan, f in xs:
            urg = "ix-u1" if quedan <= 1 else "ix-u2" if quedan <= 7 else ""
            cuenta = ("<b>HOY</b>" if quedan == 0 else
                      f'<b>{quedan}</b><small>{"día" if quedan == 1 else "días"}</small>')
            barra = ""
            if f.get("pub") and quedan > 1:
                total = (dt.date.fromisoformat(f["vence"]) - dt.date.fromisoformat(f["pub"])).days or 1
                hecho = min(100, max(2, (hoy - dt.date.fromisoformat(f["pub"])).days / total * 100))
                barra = (f'<div class="ix-prog" role="img" aria-label="Transcurrido el {hecho:.0f} % '
                         f'del plazo"><i style="width:{hecho:.0f}%"></i></div>')
            dept = ix.organo(f.get("dept", ""))
            ancla = "" if f["vence"] in anclados else f"v-{f['vence']}"
            anclados.add(f["vence"])
            html += ix.fila(
                "../" + f["url"].replace(SITE_URL, ""), f["titular"],
                [ix.etiqueta(f["clase"]), f'<span>vence el {esc_html(fmt_date_es(f["vence"]))}</span>']
                + ([f'<span>{esc_html(dept)}</span>'] if dept else []),
                tipo=f["clase"], texto=ix.texto_filtro(f["titular"], dept, f["clase"]),
                clase=f"ix-plazo {urg}".strip(), ancla=ancla,
                antes=f'<div class="ix-cuenta">{cuenta}</div>',
                despues=barra + (f'<p class="ix-nota">{esc_html(f["nota"])}</p>' if f.get("nota") else ""))
        bloques.append(ix.grupo(n, len(xs), html))
    if bloques:
        dias_h = 45
        conteo = [0] * dias_h
        for f in filas:
            q = (dt.date.fromisoformat(f["vence"]) - hoy).days
            if 0 <= q < dias_h:
                conteo[q] += 1
        fechas_h = [(hoy + dt.timedelta(days=i)) for i in range(dias_h)]
        hist = ix.histograma(
            conteo, [fmt_date_es(d.isoformat()) for d in fechas_h],
            [f"v-{d.isoformat()}" for d in fechas_h], f"Vencimientos en los próximos {dias_h} días",
            {i: f"{d.day} {MES_ABBR[d.month - 1].lower()}" for i, d in enumerate(fechas_h) if i % 7 == 0})
        tipos: dict = {}
        for f in filas:
            tipos[f["clase"]] = tipos.get(f["clase"], 0) + 1
        semana = sum(len(por_tramo[n]) for n in ("Hoy", "Mañana", "Esta semana"))
        cuerpo = (ix.cifras([(len(por_tramo["Hoy"]) + len(por_tramo["Mañana"]), "vencen hoy o mañana", True),
                             (semana, "en los próximos 7 días", False),
                             (len(por_tramo["Este mes"]), "entre 8 y 31 días", False),
                             (len(filas), "plazos abiertos", False)])
                  + hist
                  + ix.barra_filtro([("*", "Todos", len(filas), "")]
                                    + [(k, k, v, "") for k, v in sorted(tipos.items(), key=lambda x: -x[1])],
                                    "Filtrar plazos: «subvención», «Madrid», «recurso»…")
                  + "".join(bloques) + ix.SCRIPT)
    else:
        cuerpo = "<p>Ahora mismo no hay ningún plazo abierto en las ediciones publicadas.</p>"
    url = f"{SITE_URL}plazos/"
    _pagina_suelta(TEMPLATE_NORMA.read_text(encoding="utf-8"), PLAZOS_DIR, "index.html", {
        "TITLE": "Plazos del BOE que vencen | La Tercera Cámara",
        "META_DESC": esc_attr("Todos los plazos abiertos publicados en el BOE y en el Congreso, "
                              "ordenados por fecha de vencimiento: alegaciones, convocatorias, "
                              "recursos y enmiendas."),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{
            "@type": "CollectionPage", "name": "Plazos que vencen", "url": url,
            "inLanguage": "es-ES", "dateModified": hoy.isoformat(),
            "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara",
                         "url": SITE_URL}}]),
        "EDITION_DATE": esc_html(fmt_date_es(hoy.isoformat())),
        "MIGA": '<a href="../">Portada</a> › <span aria-current="page">Plazos</span>',
        "KICKER": "Agenda",
        "HEADLINE": "Plazos que vencen",
        "STANDFIRST": ("Lo que el BOE publica con fecha de caducidad —alegaciones, convocatorias, "
                       "recursos, vigencias— y lo que el Congreso abre a enmiendas, por orden "
                       "de urgencia."),
        "FICHA": "",
        "CUERPO": cuerpo,
        "FUENTE": ("Aviso: el cómputo marcado como orientativo es de días naturales sobre la fecha "
                   "de publicación. El plazo que vale es el del texto oficial enlazado en cada "
                   "ficha, que puede contar días hábiles o arrancar en otra fecha."),
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    log(f"plazos/: {len(filas)} plazos abiertos")
    return [{"url": url, "lastmod": hoy.isoformat()}]


def agrupar_materias(dias: list) -> tuple[dict, set]:
    """({slug: [(día, pieza)]}, claves vistas), de lo más reciente a lo más
    antiguo. Lo comparten /temas/ y sus canales: la misma lista en los dos."""
    por_materia: dict = {}
    vistas: set = set()
    for day in sorted(dias, key=lambda d: d["id"], reverse=True):
        for s_ in (day.get("boe", {}) or {}).get("stories") or []:
            # Una disposición cuenta una vez aunque salga en dos ediciones.
            clave = s_.get("ref") or s_.get("headline")
            if clave in vistas:
                continue
            vistas.add(clave)
            for slug in materias_de(titulo_oficial_de(s_), s_.get("headline", "")):
                por_materia.setdefault(slug, []).append((day, s_))
    return por_materia, vistas


def renderizar_temas(dias: list) -> list:
    """Una página por materia. Es la sección que la gente busca («subvenciones
    BOE», «plazos laborales») y el cimiento de las alertas: cuando haya correo,
    suscribirse será elegir estas mismas materias."""
    if not TEMPLATE_NORMA.exists():
        return []
    plantilla = TEMPLATE_NORMA.read_text(encoding="utf-8")
    hoy = dt.date.today().isoformat()
    import indices as ix
    por_materia, vistas = agrupar_materias(dias)
    hoy_d = dt.date.today()
    lunes = hoy_d - dt.timedelta(days=hoy_d.weekday())

    def semanas(piezas, n=16):
        cuenta = [0] * n
        for d, _x in piezas:
            f = dt.date.fromisoformat(fecha_boe_iso(d) or d["id"])
            w = (lunes - (f - dt.timedelta(days=f.weekday()))).days // 7
            if 0 <= w < n:
                cuenta[n - 1 - w] += 1
        return cuenta

    def en_30(piezas):
        lim = (hoy_d - dt.timedelta(days=30)).isoformat()
        return sum(1 for d, _x in piezas if (fecha_boe_iso(d) or d["id"]) >= lim)

    salidas = []
    for slug, etiqueta, _ in MATERIAS:
        piezas = por_materia.get(slug, [])
        if not piezas:
            continue
        por_mes: dict = {}
        for d, x in piezas[:150]:
            por_mes.setdefault((fecha_boe_iso(d) or d["id"])[:7], []).append((d, x))
        filas = ""
        for mes, xs in por_mes.items():
            anio, m = mes.split("-")
            filas += ix.grupo(f"{MESES[int(m) - 1]} de {anio}", len(xs), "".join(
                ix.fila(("../normas/" + ref_norma(x) + ".html") if ref_norma(x)
                        else ("../ediciones/" + d["id"] + ".html"),
                        x.get("headline", ""),
                        [f'<span>{esc_html(fmt_date_es(fecha_boe_iso(d) or d["id"]))}</span>']
                        + ([f'<span>{esc_html(ix.organo(x["dept"]))}</span>'] if x.get("dept") else [])
                        + ([f'<span class="ix-mono">{esc_html(x["ref"])}</span>'] if ref_norma(x) else []),
                        texto=ix.texto_filtro(x.get("headline", ""), ix.organo(x.get("dept", "")),
                                              x.get("ref", "")),
                        clase="ix-norma", color=x.get("cat", "otros"))
                for d, x in xs))
        organos: dict = {}
        for _d, x in piezas:
            if x.get("dept"):
                organos[x["dept"]] = organos.get(x["dept"], 0) + 1
        top = max(organos.items(), key=lambda kv: kv[1]) if organos else None
        cuerpo_m = (ix.cifras([(len(piezas), "disposiciones", False), (en_30(piezas), "en los últimos 30 días", True)]
                              + ([(top[1], ix.organo(top[0], 48) + ", el que más publica", False)] if top else []))
                    + ix.barra_filtro([("*", "Todas", min(150, len(piezas)), "")],
                                      f"Filtrar en {etiqueta.lower()}…")
                    + filas + ix.SCRIPT)
        otras = "".join(
            f'<a class="srclink" href="{o}.html">{esc_html(MATERIA_LABEL[o])}</a> '
            for o, _e, _k in MATERIAS if o != slug and por_materia.get(o))
        url = f"{SITE_URL}temas/{slug}.html"
        _pagina_suelta(plantilla, TEMAS_DIR, f"{slug}.html", {
            "TITLE": f"{etiqueta} en el BOE | La Tercera Cámara",
            "META_DESC": esc_attr(f"Todo lo que el BOE publica sobre {etiqueta.lower()}, "
                                  f"día a día, con el dato clave por delante y enlace al "
                                  f"texto oficial. {len(piezas)} disposiciones recogidas."),
            "CANONICAL": url,
            "JSONLD": jsonld_script([
                {"@type": "CollectionPage", "name": f"{etiqueta} en el BOE", "url": url,
                 "inLanguage": "es-ES", "dateModified": hoy,
                 "isPartOf": {"@type": "WebSite", "name": "La Tercera Cámara",
                              "url": SITE_URL}},
                {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Portada", "item": SITE_URL},
                    {"@type": "ListItem", "position": 2, "name": "Materias",
                     "item": f"{SITE_URL}temas/"},
                    {"@type": "ListItem", "position": 3, "name": etiqueta, "item": url}]}]),
            "EDITION_DATE": esc_html(fmt_date_es(hoy)),
            "MIGA": (f'<a href="../">Portada</a> › <a href="./">Materias</a> › '
                     f'<span aria-current="page">{esc_html(etiqueta)}</span>'),
            "KICKER": "Materia",
            "HEADLINE": etiqueta,
            "STANDFIRST": (f"Todo lo que hemos recogido del BOE en esta materia, de lo más "
                           f"reciente a lo más antiguo."),
            "FICHA": "",
            "CUERPO": cuerpo_m,
            "FUENTE": "Fuente: Boletín Oficial del Estado.",
            "RELACIONADAS": f'<li>{otras}</li>' if otras else "",
            "RELACIONADAS_HIDDEN": "" if otras else "hidden",
        })
        salidas.append({"url": url, "lastmod": hoy, "slug": slug,
                        "etiqueta": etiqueta, "n": len(piezas),
                        "semanas": semanas(piezas), "n30": en_30(piezas)})

    if salidas:
        mx = max(x["n"] for x in salidas) or 1
        losas = ""
        for x in sorted(salidas, key=lambda x: -x["n"]):
            smx = max(x["semanas"]) or 1
            barras = "".join(f'<i style="--h:{v / smx * 100:.0f}%" title="{v}"></i>' for v in x["semanas"])
            losas += (f'<a class="ix-losa" href="{esc_attr(x["slug"])}.html">'
                      f'<span class="ix-ln">{esc_html(x["etiqueta"])}</span>'
                      f'<span class="ix-big">{x["n"]}</span>'
                      f'<span class="ix-lsub">disposici{"ón" if x["n"] == 1 else "ones"} · '
                      f'<b>{x["n30"]}</b> en 30 días</span>'
                      f'<span class="ix-spark" role="img" aria-label="Disposiciones por semana, últimas '
                      f'16 semanas: {", ".join(map(str, x["semanas"]))}">{barras}</span>'
                      f'<span class="ix-peso"><i style="width:{x["n"] / mx * 100:.1f}%"></i></span></a>')
        lider = max(salidas, key=lambda x: x["n"])
        indice = (ix.cifras([(len(salidas), "materias", False),
                             (len(vistas), "disposiciones clasificadas", False),
                             (lider["n"], f'{lider["etiqueta"]}, la que más', True)])
                  + '<p class="ix-leyenda">Barras: disposiciones por semana en las últimas 16 semanas; '
                    'en <b>rojo</b>, la semana en curso, aún incompleta. Línea inferior: peso frente a '
                    'la materia con más.</p>'
                  + f'<div class="ix-losas">{losas}</div>')
        url = f"{SITE_URL}temas/"
        _pagina_suelta(plantilla, TEMAS_DIR, "index.html", {
            "TITLE": "El BOE por materias | La Tercera Cámara",
            "META_DESC": esc_attr("El BOE ordenado por materias: subvenciones, fiscal, laboral, "
                                  "seguridad social, contratación pública y once materias más."),
            "CANONICAL": url,
            "JSONLD": jsonld_script([{"@type": "CollectionPage", "name": "Materias", "url": url,
                                      "inLanguage": "es-ES", "dateModified": hoy}]),
            "EDITION_DATE": esc_html(fmt_date_es(hoy)),
            "MIGA": '<a href="../">Portada</a> › <span aria-current="page">Materias</span>',
            "KICKER": "Índice",
            "HEADLINE": "El BOE por materias",
            "STANDFIRST": ("Cada materia tiene su propia página con todo lo publicado en ella. "
                           "Una norma puede estar en varias: una subvención a la contratación "
                           "es subvención y es laboral."),
            "FICHA": "",
            "CUERPO": indice,
            "FUENTE": "Fuente: Boletín Oficial del Estado.",
            "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
        })
        salidas.append({"url": url, "lastmod": hoy})
    log(f"temas/: {len(salidas)} páginas de materia")
    return salidas


ESTADO_CONGRESO = ESTADO / "congreso.json"
# Lo que llega del Congreso y no es de la legislatura publicada (congreso_datos.LEG_*):
# se guarda aquí y no se publica (PR-1 «Legislatura: la XV, archivada»).
ESTADO_CONGRESO_XVI = ESTADO / "congreso_xvi.json"


def _pct(n, total):
    return f"{round(100 * n / total)} %" if total else "—"


CONGRESO_ESTADO: dict = {}      # lo deja cosechar_congreso() para las votaciones
VOTACIONES_DIR = ROOT / "votaciones"


def cosechar_congreso(sin_red: bool = False) -> list:
    """Censo, intervenciones y votaciones del Congreso, acumuladas en state/.

    Se hace aquí y no en construir_dia porque no es información de una edición:
    es una serie que crece. Si el portal falla un día, se sigue con lo que ya
    había en vez de publicar fichas vacías."""
    try:
        import congreso_datos as cd
    except Exception as exc:                                  # noqa: BLE001
        log(f"Congreso: módulo de datos no disponible ({exc})")
        return []

    estado = {}
    if ESTADO_CONGRESO.exists():
        try:
            estado = json.loads(ESTADO_CONGRESO.read_text(encoding="utf-8"))
        except Exception as exc:                              # noqa: BLE001
            log(f"  estado de Congreso ilegible, se empieza de cero: {exc}")

    # Los nombres pasaron a indexarse normalizados; el acumulado anterior está
    # en el formato viejo y no se puede mezclar. Se descarta y se reconstruye:
    # las votaciones se vuelven a cosechar solas.
    ESQUEMA = 4
    if estado.get("esquema") != ESQUEMA:
        if estado:
            log("  formato de estado antiguo: se reinicia el acumulado de votaciones")
        estado = {"esquema": ESQUEMA}

    if sin_red:
        # Pase de archivo: las fichas se rehacen con lo que ya hay en state/,
        # sin descargar nada. El archivo es BOE y nada más.
        guardado = estado.get("censo") or {}
        if guardado and len(guardado) < cd.CENSO_MINIMO and "diputacion_permanente" not in estado:
            # El estado ya traía el censo parcial (pases del 7-10-2026 antes de
            # este arreglo): ese parcial es la Diputación Permanente.
            estado["diputacion_permanente"] = {"fecha": "", "miembros": sorted(guardado)}
        censo = cd.elegir_censo(guardado, {}, log)
        if censo:
            estado["censo"] = censo
        CONGRESO_ESTADO.clear()
        CONGRESO_ESTADO.update(estado)
        return cd.fusionar(censo, estado, estado.get("intervenciones") or {}) if censo else []

    log("Congreso: datos abiertos de diputados, intervenciones y votaciones")
    # Lo que no es de la legislatura publicada va a ESTADO_CONGRESO_XVI y no se pinta.
    siguiente: dict = {}
    if ESTADO_CONGRESO_XVI.exists():
        try:
            siguiente = json.loads(ESTADO_CONGRESO_XVI.read_text(encoding="utf-8"))
        except Exception as exc:                              # noqa: BLE001
            log(f"  {ESTADO_CONGRESO_XVI.name} ilegible, se empieza de cero: {exc}")
    descargado = cd.censo(get, log)
    if descargado and cd.es_censo_posterior(descargado):
        log(f"  censo con altas posteriores a la disolución de la {cd.LEG_NOMBRE} "
            f"({len(descargado)}): se guarda en {ESTADO_CONGRESO_XVI.name} y no se publica")
        siguiente["censo"] = descargado
        siguiente["censo_fecha"] = dt.date.today().isoformat()
        descargado = {}
    if descargado and len(descargado) < cd.CENSO_MINIMO:
        # Cortes disueltas: lo que queda «en activo» es la Diputación Permanente.
        estado["diputacion_permanente"] = {"fecha": dt.date.today().isoformat(),
                                           "miembros": sorted(descargado)}
    elif len(descargado or {}) >= cd.CENSO_MINIMO:
        estado.pop("diputacion_permanente", None)
    censo = cd.elegir_censo(descargado, estado.get("censo") or {}, log)
    if censo:
        estado["censo"] = censo
    try:
        propias, otras = cd.separar_votaciones(cd.votaciones_publicadas(get, log))
        estado = cd.acumular(estado, propias, log)
        if otras:
            log(f"  {len(otras)} votaciones fuera de {cd.LEG_RUTA}: a {ESTADO_CONGRESO_XVI.name}")
            siguiente = cd.acumular(siguiente, otras, log)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudieron acumular votaciones: {exc}")
    # Y un trozo del histórico en cada ejecución, hasta completar la legislatura.
    try:
        estado = cd.acumular(estado, cd.separar_votaciones(cd.cosechar_historico(get, log, estado))[0], log)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudo cosechar el histórico: {exc}")

    # El voto nominal de las últimas votaciones, para poder enseñar quién votó
    # qué en cada una (no solo los totales por persona).
    try:
        cd.completar_detalle(get, log, estado)
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudo completar el detalle de votaciones: {exc}")
    CONGRESO_ESTADO.clear()
    CONGRESO_ESTADO.update(estado)

    # Las intervenciones son un volcado de decenas de megas: no se guarda
    # entero, solo el resumen por persona que cabe en el repositorio.
    intervs = {}
    try:
        intervs = cd.intervenciones(get, log)
        if intervs and cd.intervenciones_posteriores(cd.descargar_intervenciones(get, log)):
            log(f"  intervenciones posteriores a la disolución: a {ESTADO_CONGRESO_XVI.name}")
            siguiente["intervenciones"] = intervs
            intervs = {}
        if intervs:
            estado["intervenciones"] = intervs
    except Exception as exc:                                  # noqa: BLE001
        log(f"  no se pudieron leer las intervenciones: {exc}")
    if not intervs:
        intervs = estado.get("intervenciones") or {}

    ESTADO.mkdir(exist_ok=True)
    ESTADO_CONGRESO.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    if siguiente:
        ESTADO_CONGRESO_XVI.write_text(json.dumps(siguiente, ensure_ascii=False), encoding="utf-8")
    return cd.fusionar(censo, estado, intervs)


def _barra(n, total, etiqueta):
    """Una barra de porcentaje, con el dato crudo al lado. El porcentaje solo
    engaña si se esconde de qué sobre qué."""
    if not total:
        return ""
    # Redondear 429 de 430 a «100 %» es mentir en el último dígito: si falta
    # aunque sea uno, no está al 100.
    pct = round(100 * n / total)
    if pct == 100 and n < total:
        pct = 99
    if pct == 0 and n:
        pct = 1
    return (f'<div class="metrica"><div class="metrica-cab"><span>{esc_html(etiqueta)}</span>'
            f'<b>{pct} %</b></div>'
            f'<div class="barra"><i style="width:{pct}%"></i></div>'
            f'<div class="metrica-pie">{n} de {total}</div></div>')


_NOMBRES_PROVINCIA: dict = {}


def nombre_provincia(slug: str, por_defecto: str = "") -> str:
    """El nombre de la provincia como se escribe («A Coruña», no «Coruña (A)»),
    de curated/provincias.json. Si falta la referencia, lo que se pase."""
    if not _NOMBRES_PROVINCIA:
        try:
            import provincias as pv
            _NOMBRES_PROVINCIA.update({p["slug"]: p["nombre"] for p in pv.cargar_referencia()["provincias"]})
        except Exception:                                     # noqa: BLE001
            pass
    return _NOMBRES_PROVINCIA.get(slug, por_defecto)


def nombre_circunscripcion(circ: str) -> str:
    """El nombre como se escribe: «Las Palmas», no «Palmas (Las)».

    Sale de curated/provincias.json vía nombre_provincia. No altera slugs ni URLs.
    """
    circ = (circ or "").strip()
    if not circ:
        return ""
    return nombre_provincia(_slug_txt(circ), circ)


def _tarjeta_diputado(f, prefijo=""):
    sigla = f.get("sigla") or f.get("partido") or ""
    emitidos = f.get("si", 0) + f.get("no", 0) + f.get("abstencion", 0)
    return (f'<li class="dip"><a href="{prefijo}{esc_attr(f["slug"])}.html">'
            f'<span class="dip-nombre">{esc_html(f["natural"])}</span>'
            f'<span class="dip-meta">{esc_html(sigla)} · {esc_html(nombre_circunscripcion(f.get("circunscripcion") or ""))}</span>'
            f'<span class="dip-cifras">{f["intervenciones"]} intervenciones'
            # «votaciones» es el número de votaciones en las que figura en el
            # listado nominal, que es el mismo para casi toda la cámara: dicho
            # a secas parecía mérito propio. Lo que distingue a un diputado de
            # otro es cuántas veces emitió voto de verdad.
            + (f' · {emitidos} votos emitidos de {f["votaciones"]}'
               if f["votaciones"] else "")
            + '</span></a></li>')


def _lista_diputados_jsonld(prov: str, gente: list) -> list:
    try:
        import elecciones as el
        return [el.lista_diputados(nombre_circunscripcion(prov), gente, SITE_URL)]
    except Exception as exc:                                  # noqa: BLE001
        log(f"ItemList de {prov}: no disponible ({exc})")
        return []


def _pagina_listado(plantilla, carpeta, nombre, titulo, h1, entradilla, fichas,
                    url, miga, kicker, ficha_extra="", cuerpo_extra="", meta_desc=None,
                    lastmod=None, jsonld_extra=None):
    filas = "".join(_tarjeta_diputado(f, "") for f in fichas)   # misma carpeta: grupo-*.html y provincia-*.html viven en diputados/
    hoy = dt.date.today().isoformat()
    _pagina_suelta(plantilla, carpeta, nombre, {
        "TITLE": esc_html(titulo),
        "META_DESC": esc_attr((meta_desc or entradilla)[:155]),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{"@type": "CollectionPage", "name": h1, "url": url,
                                  "inLanguage": "es-ES", "dateModified": hoy}] + list(jsonld_extra or [])),
        "EDITION_DATE": esc_html(fmt_date_es(hoy)),
        "MIGA": miga,
        "KICKER": esc_html(kicker),
        "HEADLINE": esc_html(h1),
        "STANDFIRST": esc_html(entradilla),
        "FICHA": ficha_extra or f"<dt>Diputados</dt><dd>{len(fichas)}</dd>",
        "CUERPO": cuerpo_extra + f'<ul class="rejilla-dip">{filas}</ul>',
        "FUENTE": "Fuente: datos abiertos del Congreso de los Diputados.",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    # lastmod del sitemap: el máximo de las fichas. Si llega vacío, no
    # inventamos la fecha del barrido (hoy). El HTML visible no cambia.
    return {"url": url, "lastmod": lastmod if lastmod is not None else hoy}


def _datos_parlamento(orden: list, cd) -> None:
    """El JSON que consume la capa interactiva.

    Va aparte y no incrustado en el HTML por dos razones: la página sigue
    pesando lo mismo para quien solo quiere leerla, y el fichero se cachea
    entre visitas. Solo lleva lo que la interfaz necesita enseñar; la ficha
    completa sigue estando en su propia página."""
    ultima = ""
    for f in orden:
        for i in f.get("ultimas_intervenciones") or []:
            fecha = _fecha_int(i.get("fecha", ""))
            if fecha > ultima:
                ultima = fecha

    salida = []
    for f in orden:
        intervenciones = f.get("ultimas_intervenciones") or []
        reciente = next(iter(intervenciones), {})
        salida.append({
            "s": f["slug"],
            "n": f["natural"],
            "g": cd.GRUPO_CORTO.get(f.get("grupo", ""), f.get("partido", "")),
            "gs": cd.GRUPO_SLUG.get(f.get("grupo", ""), ""),
            "c": nombre_circunscripcion(f.get("circunscripcion", "")),
            "p": f.get("partido", ""),
            "iv": f.get("intervenciones", 0),
            "vt": f.get("votaciones", 0),
            "si": f.get("si", 0), "no": f.get("no", 0),
            "ab": f.get("abstencion", 0), "ds": f.get("disidencias", 0),
            "sa": f.get("sesiones_asistidas", 0), "st": f.get("sesiones_totales", 0),
            # ¿Intervino en la última sesión de la que tenemos constancia?
            "ult": bool(reciente and _fecha_int(reciente.get("fecha", "")) == ultima),
            "ua": " ".join((reciente.get("asunto") or "").split())[:110],
            "uf": reciente.get("fecha", ""),
        })
    DATOS_DIR.mkdir(exist_ok=True)
    (DATOS_DIR / "parlamento.json").write_text(json.dumps({
        "actualizado": dt.date.today().isoformat(),
        "ultimaSesion": ultima,
        "grupos": [{"n": corto, "s": slug, "c": color}
                   for _l, corto, slug, color in cd.GRUPOS],
        "diputados": salida,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"datos/parlamento.json: {len(salida)} diputados")


def _fecha_int(f: str) -> str:
    """«17/09/2026» -> «20260917», para comparar sin parsear."""
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", f or "")
    return f"{m.group(3)}{m.group(2)}{m.group(1)}" if m else ""


# ---------------------------------------------------------------------------
# Votaciones: quién votó qué, votación a votación
# ---------------------------------------------------------------------------

VOTO_TXT = {"S": "Sí", "N": "No", "A": "Abstención", "X": "No vota"}
VOTO_CLASE = {"S": "si", "N": "no", "A": "abs", "X": "nv"}


def _resultado_votacion(d: dict) -> tuple[str, str]:
    """(clase, texto). Mayoría simple salvo en la votación de conjunto de una
    ley orgánica, que pide 176 síes (artículo 81 de la Constitución)."""
    si, no = (d.get("tot") or [0, 0])[:2]
    si, no = si or 0, no or 0
    if d.get("asent"):
        return "aprobada", "Aprobada por asentimiento"
    texto = " ".join([d.get("t", ""), d.get("a", ""), d.get("sub", "")]).lower()
    if "orgánica" in texto and "conjunto" in texto:
        return (("aprobada", "Aprobada: supera los 176 síes que pide una ley orgánica")
                if si >= 176 else
                ("rechazada", "Rechazada: no llega a los 176 síes que pide una ley orgánica"))
    if si > no:
        return "aprobada", "Aprobada"
    if si == no:
        return "empate", "Empate"
    return "rechazada", "Rechazada"


def pagina_votacion(d: dict, cd=None) -> str:
    """Nombre del fichero de la página propia de una votación."""
    return f"{d['f']}-v{d.get('s') or 0}-{d.get('n') or 0}.html"


TITULO_VOTACION_TOPE = 65
_SUFIJO_MARCA_VOT = " | La Tercera Cámara"

_GRUPOS_VOTACION_CORTOS = (
    (r"Grupo Parlamentario Popular(?: en el Congreso)?", "PP"),
    (r"Grupo Parlamentario Socialista", "PSOE"),
    (r"Grupo Parlamentario VOX", "Vox"),
    (r"Grupo Parlamentario Plurinacional SUMAR", "Sumar"),
    (r"Grupo Parlamentario Republicano", "ERC"),
    (r"Grupo Parlamentario Junts per Catalunya", "Junts"),
    (r"Grupo Parlamentario Euskal Herria Bildu", "EH Bildu"),
    (r"Grupo Parlamentario Vasco \(EAJ-PNV\)", "PNV"),
    (r"Grupo Parlamentario Mixto(?:\s*\([^)]*\))?", "Mixto"),
)

_PALABRAS_HUECAS_VOT = {
    "moción", "consecuencia", "interpelación", "popular", "socialista", "vox",
    "sumar", "mixto", "plurinacional", "republicano", "catalunya", "euskal",
    "herria", "bildu", "vasco", "eaj-pnv", "junts", "sr", "sra", "excmos",
    "sres", "reino", "españa", "españoles", "españolas",
    "instrumento", "situación", "sistema", "sistemas", "medida", "medidas",
    "cuestión", "cuestiones", "aspecto", "aspectos", "marco", "régimen",
    "ámbito", "programa", "programas", "plan", "planes", "estrategia",
    "iniciativa", "iniciativas", "acción", "acciones", "política", "políticas",
    "gestión", "necesidad", "cumplimiento", "establecimiento", "principio",
    "refuerzo", "fortalecimiento", "consolidación", "promoción", "impulso",
    "uso", "interés", "carácter", "valoración", "desempeño", "piensa",
    "nefasta", "nefasto", "insostenible", "grave", "graves", "creciente",
    "excepcional", "excepcionales", "urgente", "urgentes", "extraordinaria",
    "extraordinarias", "extraordinarios", "determinada", "determinadas",
    "diversa", "diversas", "actual", "actuales", "reciente", "correcta",
    "correcto", "eventual", "directo", "directa", "subida", "subidas",
    "desorbitadas", "operación", "operaciones", "recurso", "recursos",
    "prestación", "servicio", "servicios", "público", "pública", "públicos",
    "públicas", "nacional", "español", "española", "europeo", "europea",
    "gobierno", "ministerio", "ciudad", "isla", "país", "territorio",
    "conjunto", "parte", "materia", "relación", "adopción", "puesta", "marcha",
    "garantizar", "evitar", "frenar", "aprobación", "defensa", "derecho",
    "derechos", "modificación", "reforma", "creación", "regulación",
    "protección", "concesión", "transferencia", "titularidad", "competencias",
    "penalizar", "contribución", "respuesta", "apoyo", "daños", "causados",
    "aportación", "usuarios", "beneficiarios", "autorización", "organismos",
    "entidades", "integrantes", "sector", "institucional", "acontecimientos",
    "impacto", "coste", "vida", "familias", "alumnos", "educativo",
    "procesales", "normativas", "disposiciones", "algunas", "algunos",
    "nivel", "global", "documentar", "reconocer", "compromiso", "combatir",
    "colapso", "provocado", "reversión", "decisiones", "incremento", "motivos",
    "prioridad", "licitar", "adjudicar", "obras", "construcción", "crisis",
    "ejecución", "inversiones", "superávits", "excesos", "pendientes",
    "aplicar", "ejercicios", "anteriores", "personal", "laboral",
    "administraciones", "complemento", "espacios", "establecimientos",
    "consecuencias", "analizar", "objeto", "conclusión", "trabajos", "plazo",
    "realización", "solicitud", "propuesta", "dictamen", "acuerdo", "convenio",
    "protocolo", "proyecto", "proposición", "ley", "orgánica", "real",
    "decreto-ley", "tramitación", "procedimiento", "urgencia", "votación",
    "conjunta", "separada", "enmienda", "enmiendas", "totalidad", "devolución",
    "presentada", "presentadas", "grupo", "parlamentario", "grupos",
    "parlamentarios", "congreso", "senado", "diputados", "cámara", "pleno",
    "comisión", "subcomisión", "estatal", "autónomas", "comunidades",
    "de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas",
    "y", "o", "e", "u", "en", "a", "al", "por", "para", "con", "sin", "sobre",
    "entre", "que", "su", "sus", "se", "va", "van", "como", "ante", "frente",
    "hacia", "así", "tendentes", "relativa", "relativo", "relativas",
    "relativos", "referida", "referido", "contra", "durante", "tras", "bajo",
    "según", "mediante", "respecto", "otros", "otras", "otra", "otro", "más",
    "menos", "esta", "este", "estas", "estos", "ese", "esa", "todo", "toda",
    "todos", "todas", "cual", "cuál", "cuándo", "qué", "quién", "donde",
    "términos", "resultantes", "incorporación", "transaccional", "artículo",
    "artículos", "disposición", "disposiciones", "adicional", "adicionales",
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre", "adopta", "adoptan",
    "adoptadas", "adoptar", "tomar", "aprueba", "aprueban", "establece",
    "establecen", "modifica", "modifican", "declara", "declaran", "explique",
    "asegurar", "mejorar", "resolver", "paliar", "abordar", "impulsar",
    "acabar", "reducir", "eliminar", "superar", "atender", "poner", "fin",
    "nuevo", "nueva", "nuevos", "nuevas", "principal", "principales",
    "distintas", "distintos",
}

_CONECTORES_CORTE_VOT = (
    CONECTORES_FINALES
    | {"y", "o", "e", "u", "de", "del", "la", "el", "los", "las", "un", "una",
       "en", "a", "al", "por", "para", "con", "sin", "sobre", "entre", "que",
       "su", "sus", "ante", "frente", "hacia", "como", "se", "va", "van",
       "algunas", "algunos", "contra", "durante"}
)

_TEMAS_DIRECTOS_VOT = (
    (r"derechos de las personas con discapacidad", "discapacidad"),
    (r"Ley General de la Seguridad Social|Real Decreto Legislativo 8/2015", "Seguridad Social"),
    (r"violencia vicaria", "violencia vicaria"),
    (r"empresas energéticas|beneficios extraordinarios.*energ", "energéticas"),
    (r"productos energéticos|precios.*energ", "energía"),
    (r"ciudad de Ceuta|\bCeuta\b", "Ceuta"),
    (r"isla de La Palma|\bLa Palma\b", "La Palma"),
    (r"educación afectivo-sexual", "educación sexual"),
    (r"materia educativa|correcta educación|sistema educativo|Ley Orgánica 2/2006.*Educación", "educación"),
    (r"Pacto Europeo sobre Migración|Migración y Asilo", "migración"),
    (r"emigración ilegal|inmigratoria|menores no acompañados", "inmigración"),
    (r"Código Penal|Ley Orgánica 10/1995", "Código Penal"),
    (r"Poder Judicial|Ley Orgánica 6/1985", "Poder Judicial"),
    (r"General Penitenciaria", "Penitenciaria"),
    (r"autopista del Atlántico|AP-9", "AP-9"),
    (r"economía social", "economía social"),
    (r"parque público de vivienda|derecho a la vivienda|especulación inmobiliaria|Ley 12/2023", "vivienda"),
    (r"ocupación ilegal de inmuebles", "okupación"),
    (r"cribado neonatal", "cribado neonatal"),
    (r"Régimen Electoral General|Ley Orgánica 5/1985", "electoral"),
    (r"sostenibilidad financiera", "sostenibilidad CCAA"),
    (r"Cine y de la Cultura Audiovisual", "Cine"),
    (r"multirreincidencia", "multirreincidencia"),
    (r"artículo 43 de la Constitución", "art. 43 CE"),
    (r"artículo 69\.3 de la Constitución|Formentera", "senador Formentera"),
    (r"morir dignamente", "morir dignamente"),
    (r"incendios forestales", "incendios"),
    (r"transporte público colectivo.*juventud|viajes.*juventud", "transporte joven"),
    (r"Autonomía y Atención a la Dependencia", "dependencia"),
    (r"jubilación parcial anticipada|jubilación sin penalización", "jubilación"),
    (r"Radio Televisión Española|RTVE", "RTVE"),
    (r"Oriente Medio", "Oriente Medio"),
    (r"financiación territorial", "financiación CCAA"),
    (r"prestación farmacéutica", "copago farmacia"),
    (r"suministro eléctrico|apagón", "apagón 28-A"),
    (r"polígono de tiro de Bardenas|\bBardenas\b", "Bardenas"),
    (r"Variante sur Ferroviaria|Y vasca", "Y vasca"),
    (r"discursos de odio en el deporte", "odio en deporte"),
    (r"Sistema Nacional de Salud", "sanidad"),
    (r"prioridad nacional en las prestaciones", "prestaciones"),
    (r"matrimonio forzado", "matrimonio forzado"),
    (r"bibliocausto", "bibliocausto"),
    (r"40 Aniversario de España en la Unión Europea", "40 años UE"),
    (r"necesidad de transparencia", "transparencia"),
    (r"Estados Unidos contra Cuba|\bCuba\b", "Cuba"),
    (r"Ley de Familias", "Familias"),
    (r"alimentos y bebidas saludables", "alimentación"),
    (r"velos integrales|velo integral", "velo integral"),
    (r"personas desaparecidas", "desaparecidos"),