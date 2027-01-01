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
    "empleo/policia-nacional/", "empleo/guardia-civil/", "empleo/agentes-hacienda-publica/",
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

    # No combinar fechas de frases distintas ni presentar periodos al revés.
    if d.get("hasta"):
        import vigencia
        d, _motivo_vigencia = vigencia.resolver(d, "", [texto], completo=True)
        if _motivo_vigencia:
            d["vigencia_cambio"] = "corregida" if _motivo_vigencia == "corregida" else "oculta"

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


def cuerpo_boe_ssr(s: dict, day: dict | None = None) -> str:
    """Cuerpo de una pieza del BOE. Si la redacción ha sacado los puntos clave
    del articulado, van primero y sustituyen a los párrafos genéricos («una
    orden ministerial es…»): el lector viene a saber qué cambia. Se conservan
    los datos clave deterministas y la cita literal de la norma, que son la
    prueba de lo que se cuenta."""
    cuerpo_original = s.get("body")
    if day is not None and not s.get("_vigencia_revisada"):
        d_antes = s.get("datos") or {}
        d_visible = _datos_vigencia(s, day)
        if d_visible != d_antes:
            import vigencia
            cuerpo_original = vigencia.cuerpo(cuerpo_original, d_antes, d_visible)
    claves = [c for c in (s.get("claves") or []) if isinstance(c, str) and c.strip()]
    if not claves:
        return body_html_ssr(cuerpo_original)
    literales = [p for p in (cuerpo_original or []) if isinstance(p, str)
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


def _cabecera_tarjeta_boe(s: dict, day: dict) -> str:
    if "headline_fragmento" in s:
        import titulares_rotos
        h = s.get("headline") or ""
        return (
            f'<h3 class="titular-oficial {titulares_rotos.clase_tamano(h)}">{esc_html(h)}</h3>'
            f'<p class="standfirst contexto-oficial">{esc_html(contexto_titulo_oficial(s, day))}</p>'
        )
    return (
        f'<h3>{esc_html(s.get("headline"))}</h3>'
        f'<p class="standfirst">{esc_html(s.get("standfirst"))}</p>'
    )


def render_boe_grid_ssr(day: dict) -> str:
    out = []
    for i, s in enumerate(day.get("boe", {}).get("stories") or []):
        is_lead = s.get("size") == "lead"
        cuerpo = cuerpo_boe_ssr(s, day)
        articulo = cuerpo if is_lead else (
            f'<details class="reader"><summary>Leer el artículo</summary>{cuerpo}</details>')
        cat = s.get("cat") or "otros"
        out.append(
            f'<article id="{esc_attr(ancla_de(s, i))}" class="story {esc_attr(s.get("size",""))}" '
            f'style="--cat:var(--{cat});--catsoft:var(--{cat}-soft)">'
            f'<div class="kicker"><span class="pill">{icono(cat)}{esc_html(CAT_LABEL.get(cat, "Varios"))}</span></div>'
            f'{_cabecera_tarjeta_boe(s, day)}'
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
    """La pieza principal se muestra solo en «Ahora en el BOE»; «El BOE de hoy»
    lista las piezas siguientes (portada.render_boe_destacados_portada)."""
    stories = (day.get("boe", {}) or {}).get("stories") or []
    if not stories:
        return '<p class="aside-note">Hoy no se pudo leer el sumario del BOE.</p>'
    return ""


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
    import portada as _portada
    stories = (day.get("boe", {}) or {}).get("stories") or []
    entrada, siguientes = _portada.repartir_noticias(day)
    # Piezas que no aparecen en ninguno de los dos bloques de noticias.
    n = max(len(stories) - len(entrada) - len(siguientes), 0)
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


def _datos_vigencia(s: dict, day: dict) -> dict:
    import vigencia
    d = s.get("datos") or {}
    if s.get("_vigencia_revisada") or not d.get("hasta"):
        return d
    return vigencia.resolver_pieza(s, fecha_boe_iso(day))[0]


def _corregir_vigencia_render(s: dict, day: dict) -> bool:
    import vigencia
    if s.get("_vigencia_revisada"):
        return False
    d = s.get("datos") or {}
    if d.get("vigencia_cambio"):
        s["_vigencia_motivo"] = d["vigencia_cambio"]
    if not d.get("hasta"):
        return False
    nuevos, motivo = vigencia.resolver_pieza(s, fecha_boe_iso(day))
    s["_vigencia_revisada"] = True
    if not motivo:
        return False
    s["_vigencia_motivo"] = motivo
    s["datos"] = nuevos
    s["body"] = vigencia.cuerpo(s.get("body"), d, nuevos)
    return True


def _ficha_filas(s: dict, day: dict) -> str:
    """La tabla de datos duros. Es lo que un buscador y un agente de IA pueden
    leer sin interpretar prosa, y lo que busca quien llega desde Google."""
    filas = []
    def fila(k, v):
        if v:
            filas.append(f"<dt>{esc_html(k)}</dt><dd>{esc_html(v)}</dd>")
    d = _datos_vigencia(s, day)
    fila("Identificador", s.get("ref", ""))
    fila("Publicado", fmt_date_es(fecha_boe_iso(day)))
    fila("Organismo", s.get("dept", ""))
    if d.get("desde") and d.get("hasta"):
        fila("Vigencia", f"del {d['desde']} al {d['hasta']}")
    elif d.get("hasta"):
        fila("Hasta", d["hasta"])
    else:
        import vigencia
        motivo = s.get("_vigencia_motivo") or (s.get("datos") or {}).get("vigencia_cambio")
        if not motivo and not s.get("_vigencia_revisada"):
            motivo = vigencia.resolver_pieza(s, fecha_boe_iso(day))[1]
        if motivo and motivo != "corregida":
            url = _url_boe_pieza(s)
            aviso = (
                f'<a class="vigencia-boe" href="{esc_attr(url)}" target="_blank" rel="noopener">'
                'consúltala en el texto del BOE</a>'
                if url else "consúltala en el texto del BOE"
            )
            filas.append(f"<dt>Vigencia</dt><dd>{aviso}</dd>")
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


def _buscador_titulo_mixto(dias: list[dict]):
    """Busca, solo si el título guardado está en mayúsculas, su versión oficial
    con mayúscula y minúscula: primero en los datos del repositorio y después
    en la página de texto del BOE permitida por robots.txt."""
    import titulares_rotos as tr
    cache: dict[tuple[str, str], str] = {}
    disco: list | None = None

    def buscar(s: dict, oficial: str) -> str:
        nonlocal disco
        ref = ref_norma(s)
        if not ref:
            return ""
        clave = (ref, oficial)
        if clave in cache:
            return cache[clave]
        encontrado = ""
        fuentes = [dias]
        for i in range(2):
            if i == 1:
                if disco is None:
                    disco = []
                    for ruta in sorted(DATA_DIR.glob("*.json")):
                        try:
                            d = json.loads(ruta.read_text(encoding="utf-8"))
                        except (OSError, ValueError):
                            continue
                        if isinstance(d, dict):
                            disco.append(d)
                fuentes.append(disco)
            for d in fuentes[i]:
                for o in ((d.get("boe") or {}).get("stories") or []):
                    if o.get("ref") == ref:
                        encontrado = tr.alternativa_mixta(o, oficial)
                        if encontrado:
                            break
                if encontrado:
                    break
            if encontrado:
                break
        if not encontrado and not SIN_RED:
            url = f"https://www.boe.es/diario_boe/txt.php?id={ref}"
            if _boe_permitido(url):
                try:
                    respuesta = get(url, tries=1)
                    if respuesta is not None:
                        from bs4 import BeautifulSoup
                        soup = BeautifulSoup(respuesta.content, "html.parser")
                        nodo = soup.find("h3", class_="documento-tit")
                        if nodo is not None:
                            candidato = " ".join(nodo.get_text(" ", strip=True).split())
                            if tr.es_mixto(candidato):
                                encontrado = candidato
                except Exception as exc:                      # noqa: BLE001
                    log(f"  {ref}: no se pudo leer el título oficial ({exc})")
        if not encontrado:
            log(f"  AVISO: {ref} no tiene título oficial en mayúscula y minúscula")
        cache[clave] = encontrado
        return encontrado

    return buscar


def contexto_titulo_oficial(s: dict, day: dict) -> str:
    """Organismo y fecha de publicación, tal como constan en los datos."""
    import indices as ix
    partes = []
    dept = s.get("dept") or ""
    if dept:
        partes.append(ix.organo(dept, limite=10**6))
    fecha = fecha_boe_iso(day)
    if fecha:
        partes.append(f"Publicado: {fmt_date_es(fecha)}")
    return " · ".join(partes)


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
                    "CUERPO": cuerpo_boe_ssr(s, day) + bloque_empleo_norma(s) + bloque_tema_norma(s),
                    "HISTORIAL": _historial_norma(s, idx_refs, existentes_refs),
                    "FUENTE": (f'Texto oficial: <a class="srclink" href="{esc_attr(s.get("url",""))}" '
                               f'target="_blank" rel="noopener">{esc_html(s.get("ref",""))} en el BOE ↗</a>'
                               if s.get("url") else "Fuente: Boletín Oficial del Estado."),
                    "RELACIONADAS": relacionadas,
                    "RELACIONADAS_HIDDEN": "" if relacionadas else "hidden",
                }
                plantilla_ficha = plantilla
                if "headline_fragmento" in s:
                    import titulares_rotos
                    completo = s["headline"]
                    frag["HEADLINE"] = esc_html(completo)
                    frag["STANDFIRST"] = esc_html(contexto_titulo_oficial(s, day))
                    clase = titulares_rotos.clase_tamano(completo)
                    plantilla_ficha = plantilla.replace(
                        '<h1 class="display">',
                        f'<h1 class="display titular-oficial {clase}">', 1)
                    plantilla_ficha = plantilla_ficha.replace(
                        '<p class="entradilla">',
                        '<p class="entradilla contexto-oficial">', 1)
                html = _replace_placeholders(plantilla_ficha, frag)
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
            d = _datos_vigencia(s_, day)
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
    (r"saharauis", "saharauis"),
    (r"estabilidad presupuestaria", "estabilidad fiscal"),
    (r"Cuenta General del Estado", "Cuenta General"),
    (r"declaración de actividades.*Diputados", "Estatuto diputados"),
    (r"Reglamento del Congreso", "Reglamento"),
)


def _fecha_corta_votacion(f: str) -> str:
    """«2026-09-30» -> «30/09/26»."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", f or "")
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)[2:]}" if m else (f or "")


def _grupo_corto_votacion(txt: str) -> str:
    if re.search(r"de los Grupos Parlamentarios\b", txt, re.I):
        return ""
    for pat, corto in _GRUPOS_VOTACION_CORTOS:
        if re.search(pat, txt, re.I):
            return corto
    return ""


def _cortar_palabras_votacion(txt: str, limite: int) -> str:
    """Corta limpio por palabras <= limite, sin palabras partidas ni conectores sueltos."""
    t = " ".join((txt or "").split()).strip(" .,;:—-–«»()")
    if limite <= 0:
        return ""
    if len(t) <= limite:
        return t
    palabras = t.split()
    out = []
    acc = 0
    for w in palabras:
        add = len(w) + (1 if out else 0)
        if acc + add > limite:
            break
        out.append(w)
        acc += add
    while len(out) > 1 and out[-1].lower().strip(",;:.()»«:-–") in _CONECTORES_CORTE_VOT:
        out.pop()
    res = " ".join(out).rstrip(" .,;:—-–«»(")
    if res.count("(") > res.count(")"):
        res = res.rsplit("(", 1)[0].rstrip(" .,;:—-–")
    return res


def _tema_concreto_votacion(txt: str) -> str:
    """Extrae el tema real de la votación saltando sustantivos vacíos y relleno burocrático."""
    for pat, tema in _TEMAS_DIRECTOS_VOT:
        if re.search(pat, txt, re.I):
            return tema
    limpio = re.sub(r"\([^)]*\)", " ", txt)
    tokens = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9-]+", limpio)
    for i, w in enumerate(tokens):
        wl = w.lower()
        if len(wl) < 3 or wl in _PALABRAS_HUECAS_VOT or wl.isdigit() or re.match(r"^\d+/\d+$", wl):
            continue
        frase = [w]
        if i + 1 < len(tokens):
            w2 = tokens[i + 1]
            if w2.lower() not in _PALABRAS_HUECAS_VOT and len(w2) >= 3 and not w2.isdigit():
                frase.append(w2)
            elif (w2.lower() in {"de", "del", "en"} and i + 2 < len(tokens)
                  and tokens[i + 2].lower() not in _PALABRAS_HUECAS_VOT and not tokens[i + 2].isdigit()):
                frase.extend([w2, tokens[i + 2]])
        return " ".join(frase)
    return " ".join(tokens[:2]) if tokens else "votación"


def _es_enmienda_senado(d: dict) -> bool:
    return "enmiendas del senado" in (d.get("t") or "").lower()


def _es_enmienda_votacion(d: dict) -> bool:
    a = (d.get("a") or "").lower()
    sub = (d.get("sub") or "").lower()
    t = (d.get("t") or "").lower()
    if _es_enmienda_senado(d):
        return True
    if ("enmienda" in sub or "corrección técnica" in sub
            or "enmiendas a la totalidad" in a or "enmienda a la totalidad" in a):
        return True
    if ("votación separada" in sub and t in {
        "dictámenes de comisiones sobre iniciativas legislativas.",
        "dictámenes de comisiones sobre iniciativas de reforma del reglamento del congreso.",
    }):
        return True
    return False


def _etiqueta_votacion(d: dict) -> tuple[str, str]:
    """Devuelve (etiqueta_completa, etiqueta_compacta) con tipo claro + tema real (sin LLM)."""
    a = " ".join((d.get("a") or d.get("t") or "Votación").split())
    a = re.sub(r"\.\s*Se vota\b.*$", "", a, flags=re.I)

    cuerpo_tema = a
    if re.match(r"(?:Moción consecuencia de interpelación urgente|Proposición no de Ley)\b", a, re.I):
        m_c = re.search(r",\s*(?:sobre|relativa al?|referida al?|para|contra|de)\s+(.*)", a, re.I)
        if m_c:
            cuerpo_tema = m_c.group(1)
    tema = _tema_concreto_votacion(cuerpo_tema)

    # 1. Enmiendas del Senado y enmiendas del Congreso / totalidad (nunca parecen la ley entera)
    if "voto particular" in (d.get("sub") or "").lower() or "votos particulares" in (d.get("sub") or "").lower():
        return f"Voto part. {tema}", "Voto part."
    if _es_enmienda_senado(d):
        return f"Enm. Senado {tema}", "Enm. Senado"
    if _es_enmienda_votacion(d):
        return f"Enm. {tema}", f"Enm. {tema}"

    # 2. Tramitación como Proyecto de Ley de un RDL (prioriza el tema real)
    if re.match(r"Tramitación como Proyecto de Ley.*?Real Decreto-ley\s+\d+/\d+", a, re.I):
        return f"Tramitar RDL {tema}", f"Tramitar {tema}"

    # 3. Convalidación o derogación de RDL (número + tema real)
    m = re.match(r"Real Decreto-ley\s+(\d+/\d+)", a, re.I)
    if m:
        num = m.group(1)
        return f"RDL {num}: {tema}", f"RDL {tema}"

    # 4. Moción consecuencia de interpelación urgente
    if re.match(r"Moción consecuencia de interpelación urgente\b", a, re.I):
        g = _grupo_corto_votacion(a)
        pref = f"Moción {g}" if g else "Moción"
        return f"{pref}: {tema}", f"Moción {tema}"

    # 5. Proposición no de Ley
    if re.match(r"Proposición no de Ley\b", a, re.I):
        g = _grupo_corto_votacion(a)
        pref = f"PNL {g}" if g else "PNL"
        return f"{pref}: {tema}", f"PNL {tema}"

    # 6. Convenios / Acuerdos / Protocolos internacionales
    m = re.search(
        r"entre el Reino de España y (?:el Gobierno de |el Reino de |la República (?:Árabe |Federativa )?de |"
        r"el Secretariado de |la Organización de las Naciones Unidas[^,]*\(UNESCO\)|el )?([^,]+?)(?:\s+(?:sobre|para|relativo|hecho)\b.*|$)",
        a, re.I)
    if m:
        pais = "UNESCO" if "UNESCO" in a else m.group(1).strip()
        if "Unión por el Mediterráneo" in pais:
            pais = "UpM"
        elif "Banco Asiático" in pais:
            pais = "BAD"
        return f"Convenio {pais}", f"Convenio {pais}"
    if re.match(r"Acuerdo entre el Gobierno de la República Francesa", a, re.I):
        return "Acuerdo multilateral UE", "Acuerdo UE"
    if re.match(r"Convenio por el que se establece una Comisión Internacional.*Ucrania", a, re.I):
        return "Convenio Ucrania", "Convenio Ucrania"
    if re.match(r"Protocolo Adicional a la Convención Iberoamericana", a, re.I):
        return "Protocolo Jóvenes", "Protocolo Jóvenes"
    if re.match(r"Acuerdo sobre Transporte Aéreo", a, re.I):
        m_p = re.search(r"República Federativa de (\w+)", a)
        return (f"Acuerdo aéreo {m_p.group(1)}", f"Aéreo {m_p.group(1)}") if m_p else ("Acuerdo aéreo", "Acuerdo aéreo")

    # 7. Comisiones, subcomisiones, prórrogas, Estatuto, estabilidad, Cuenta General
    if re.match(r"Solicitud.*prórroga.*Subcomisión", a, re.I):
        m_c = re.search(r"Comisión de ([^,]+)", a)
        return (f"Prórroga {m_c.group(1)}", f"Prórroga {m_c.group(1)}") if m_c else ("Prórroga Subcomisión", "Prórroga")
    if re.match(r"Solicitud de prórroga.*Investigación", a, re.I):
        return f"Prórroga {tema}", f"Prórroga {tema}"
    if re.match(r"Propuesta.*creación de una Subcomisión", a, re.I):
        return f"Subcomisión {tema}", f"Subcom. {tema}"
    if a.lower().startswith("dictamen de la comisión del estatuto"):
        return "Estatuto diputados", "Estatuto"
    if "estabilidad presupuestaria" in a.lower():
        return "Estabilidad fiscal", "Estabilidad"
    if "cuenta general del estado" in a.lower():
        return "Cuenta General", "Cuenta General"

    # 8. Leyes y Reglamento (sin «PL» ni «LO», que no distinguen Proyecto de Proposición)
    if re.search(r"Reglamento del Congreso", a, re.I):
        return "Reforma Reglamento", "Reglamento"
    if re.match(r"Votación del dictamen", a, re.I):
        return f"Dictamen {tema}", f"Ley {tema}"
    if re.match(r"Votación de conjunto", a, re.I):
        return f"Ley {tema}", f"Ley {tema}"
    if re.match(r"Votación de las solicitudes de avocación", a, re.I):
        return f"Avocación {tema}", f"Ley {tema}"
    if re.match(r"Acuerdo de tramitación directa", a, re.I):
        return f"Lectura única {tema}", f"Ley {tema}"
    if re.match(r"(?:Proyecto|Proposición) de (?:Ley Orgánica|Ley)\b", a, re.I):
        return f"Ley {tema}", f"Ley {tema}"

    return tema, tema


def _encajar_base_votacion(mat: str, compacta: str, disp: int) -> str:
    if len(mat) <= disp:
        return mat
    if len(compacta) <= disp:
        return compacta
    base = _cortar_palabras_votacion(compacta, disp)
    if not base or base in {"Enm.", "Ley", "Moción", "PNL", "RDL", "Tramitar"}:
        cand = _cortar_palabras_votacion(mat, disp)
        if len(cand) > len(base):
            base = cand
    return base or compacta[:disp].rstrip(" .,;:-–")


def titulos_votaciones(detalle: list, tope: int = TITULO_VOTACION_TOPE) -> dict:
    """Construye títulos únicos y deterministas (<= tope caracteres) para cada
    votación individual: primero tipo claro + tema real, después fecha corta
    (DD/MM/AA) y resultado (_resultado_votacion). Si dos coinciden, añade el
    número de votación (v<n>, o v<s>-<n> si coincidiera sesión)."""
    prelim = []
    for d in detalle:
        clave = pagina_votacion(d)
        clase, _ = _resultado_votacion(d)
        fc = _fecha_corta_votacion(d.get("f", ""))
        cola = f" ({fc}, {clase}){_SUFIJO_MARCA_VOT}"
        mat, comp = _etiqueta_votacion(d)
        base = _encajar_base_votacion(mat, comp, tope - len(cola))
        prelim.append((clave, d, mat, comp, fc, clase, base + cola))

    conteo = {}
    for *_, t in prelim:
        conteo[t] = conteo.get(t, 0) + 1

    paso2 = []
    for clave, d, mat, comp, fc, clase, t in prelim:
        if conteo[t] > 1:
            n = d.get("n") or 0
            cola = f" (v{n}, {fc}, {clase}){_SUFIJO_MARCA_VOT}"
            base = _encajar_base_votacion(mat, comp, tope - len(cola))
            t = base + cola
        paso2.append((clave, d, mat, comp, fc, clase, t))

    conteo2 = {}
    for *_, t in paso2:
        conteo2[t] = conteo2.get(t, 0) + 1

    salida = {}
    for clave, d, mat, comp, fc, clase, t in paso2:
        if conteo2[t] > 1:
            s = d.get("s") or 0
            n = d.get("n") or 0
            cola = f" (v{s}-{n}, {fc}, {clase}){_SUFIJO_MARCA_VOT}"
            base = _encajar_base_votacion(mat, comp, tope - len(cola))
            t = base + cola
        salida[clave] = t
    return salida


def _barra_votos(c: list, total: int | None = None) -> str:
    """Barra apilada Sí / No / Abstención / No vota, en proporción."""
    c = [x or 0 for x in (c or [0, 0, 0, 0])[:4]]
    total = total or sum(c) or 1
    trozos = "".join(
        f'<i class="vb-{VOTO_CLASE[k]}" style="width:{100 * n / total:.2f}%"></i>'
        for k, n in zip("SNAX", c) if n)
    return f'<span class="vbarra" aria-hidden="true">{trozos}</span>'


def _tarjeta_votacion(d: dict, cd, fichas_por_clave: dict, nombres: list,
                      compacta: bool = False) -> str:
    """Una votación: qué se votaba, el resultado, qué votó cada grupo y quién
    se apartó del suyo. Todo servido en HTML; el hemiciclo lo dibuja el
    script encima, si carga."""
    clase, veredicto = _resultado_votacion(d)
    tot = [x or 0 for x in (d.get("tot") or [0, 0, 0, 0])]
    asunto = d.get("a") or d.get("t") or "Votación"
    tipo = d.get("t") if d.get("a") and d.get("t") != d.get("a") else ""
    ancla = cd.ancla_votacion(d)
    cifras = (f'<span class="vt-c vt-si"><b>{tot[0]}</b> sí</span>'
              f'<span class="vt-c vt-no"><b>{tot[1]}</b> no</span>'
              f'<span class="vt-c vt-abs"><b>{tot[2]}</b> abst.</span>'
              f'<span class="vt-c vt-nv"><b>{tot[3]}</b> no votan</span>')
    cab = (f'<p class="vt-kicker">Votación {esc_html(d.get("n") or "")}'
           + (f' · {esc_html(tipo)}' if tipo else "") + '</p>'
           f'<h3 class="vt-h">{esc_html(asunto)}</h3>'
           + (f'<p class="vt-sub">{esc_html(d["sub"])}</p>' if d.get("sub") else ""))
    if compacta:
        return (f'<li class="vt-fila"><a href="{esc_attr(d["f"])}.html#{ancla}">'
                f'<span class="vt-res {clase}">{esc_html(veredicto.split(":")[0])}</span>'
                f'<span class="vt-fila-t">{esc_html(asunto)}'
                + (f' <em>{esc_html(d["sub"])}</em>' if d.get("sub") else "") + '</span>'
                f'{_barra_votos(tot)}<span class="vt-fila-n">{tot[0]}–{tot[1]}–{tot[2]}</span>'
                f'</a></li>')

    # Qué votó cada grupo, en el orden del hemiciclo
    pg = cd.postura_grupos(d.get("g"))
    filas = []
    orden_cod = sorted((d.get("g") or {}).keys(),
                       key=lambda c: cd.ORDEN_GRUPO.get(cd.COD_GRUPO.get(c, ""), 99))
    for cod in orden_cod:
        c = d["g"][cod]
        largo = cd.COD_GRUPO.get(cod, "")
        corto = cd.GRUPO_CORTO.get(largo, cod)
        color = cd.GRUPO_COLOR.get(largo, "#8d8d8d")
        mayor = VOTO_TXT.get(pg.get(cod, ""), "Dividido")
        clase_m = VOTO_CLASE.get(pg.get(cod, ""), "div")
        filas.append(
            f'<li><span class="vg-g"><i style="background:{color}"></i>{esc_html(corto)}</span>'
            f'<span class="vg-v vv-{clase_m}">{esc_html(mayor)}</span>'
            f'{_barra_votos(c)}'
            f'<span class="vg-n">{c[0]} sí · {c[1]} no · {c[2]} abst.'
            + (f' · {c[3]} no votan' if c[3] else "") + '</span></li>')

    # Nombres por sentido del voto, y quién se apartó de su grupo
    por_voto: dict = {"S": [], "N": [], "A": [], "X": []}
    disidentes = []
    for i, letra in enumerate(d.get("v") or ""):
        if letra == "-" or i >= len(nombres):
            continue
        f = fichas_por_clave.get(nombres[i])
        if not f:
            continue
        por_voto[letra].append(f)
        cods = [k for k, v in cd.COD_GRUPO.items() if v == f.get("grupo")]
        postura = next((pg[k] for k in cods if k in pg), None)
        if letra in "SNA" and postura and postura != letra:
            disidentes.append((f, letra, postura))

    def _nombre(f):
        corto = cd.GRUPO_CORTO.get(f.get("grupo", ""), "")
        return (f'<a href="../diputados/{esc_attr(f["slug"])}.html">{esc_html(f["natural"])}</a>'
                f'<span class="ref">{esc_html(corto)}</span>')

    disid = ""
    if disidentes:
        disid = ('<p class="vt-disid"><b>Votaron distinto que su grupo:</b> ' + "; ".join(
            f'<a href="../diputados/{esc_attr(f["slug"])}.html">{esc_html(f["natural"])}</a> '
            f'({esc_html(cd.GRUPO_CORTO.get(f.get("grupo", ""), ""))}: votó '
            f'{VOTO_TXT[l].lower()}, su grupo {VOTO_TXT[p].lower()})'
            for f, l, p in disidentes[:12])
            + (f' y {len(disidentes) - 12} más' if len(disidentes) > 12 else "") + '.</p>')

    return (
        f'<article class="votacion" id="{ancla}" data-v="{esc_attr(ancla)}">'
        f'<header class="vt-cab">{cab}</header>'
        f'<div class="vt-resumen"><span class="vt-res {clase}">{esc_html(veredicto)}</span>'
        f'<span class="vt-cifras">{cifras}</span></div>'
        f'{_barra_votos(tot)}'
        f'<div class="vt-cuerpo"><div class="vt-mio" hidden></div>'
        f'<div class="vt-hemi" aria-hidden="true"></div>'
        f'<ul class="vt-grupos">{"".join(filas)}</ul></div>'
        f'{disid}'
        f'<details class="vt-nombres"><summary>Quién votó qué, uno a uno</summary>'
        f'<div class="vn"></div></details>'
        f'<p class="vt-fuente"><a class="srclink vt-enlace" href="{esc_attr(pagina_votacion(d))}">'
        f'Enlace a esta votación</a> · <button type="button" class="vt-compartir" '
        f'data-url="{esc_attr(SITE_URL + "votaciones/" + pagina_votacion(d))}" '
        f'data-t="{esc_attr(cerrar(asunto, 90))}" hidden>Compartir</button>'
        f'<a class="srclink" href="{esc_attr(votaciones_dia_congreso(d))}" target="_blank" '
        f'rel="noopener">Votaciones de ese día en el Congreso ↗</a> · '
        f'<a class="srclink" href="{esc_attr(d["url"])}" target="_blank" '
        f'rel="noopener">Datos (JSON) ↗</a></p>'
        f'</article>')


def renderizar_votaciones(fichas: list) -> list:
    """/votaciones/: un índice por sesiones y una página por día de pleno con
    cada votación desplegada. Lo que se quería ver claro: qué votó cada
    diputado en cada votación, no solo sus totales."""
    if not TEMPLATE_NORMA.exists() or not CONGRESO_ESTADO.get("detalle"):
        return []
    import congreso_datos as cd
    plantilla = TEMPLATE_NORMA.read_text(encoding="utf-8")
    hoy = dt.date.today().isoformat()
    detalle = cd.detalle_ordenado(CONGRESO_ESTADO)
    nombres = CONGRESO_ESTADO.get("det_nombres") or []
    titulos_por_votacion = titulos_votaciones(detalle)
    por_clave = {f.get("clave"): f for f in fichas if f.get("clave")}

    # Asientos del hemiciclo, en el orden de la página de diputados, para que
    # el script pinte cada votación sin recalcular la geometría.
    orden = cd.orden_hemiciclo(fichas)
    puntos = cd.hemiciclo_puntos(len(orden))
    asientos = [[round(x, 1), round(y, 1), round(r, 1), f["slug"], f["natural"],
                 cd.GRUPO_CORTO.get(f.get("grupo", ""), ""),
                 cd.GRUPO_COLOR.get(f.get("grupo", ""), "#8d8d8d")]
                for (x, y, r), f in zip(puntos, orden)]
    idx_nombre = {n: i for i, n in enumerate(nombres)}
    pos_asiento = [idx_nombre.get(f.get("clave")) for f in orden]

    def _cadena_hemi(d):
        v = d.get("v") or ""
        return "".join(v[i] if i is not None and i < len(v) else "-" for i in pos_asiento)

    dias: dict = {}
    for d in detalle:
        dias.setdefault(d["f"], []).append(d)
    salidas = []
    VOTACIONES_DIR.mkdir(exist_ok=True)
    # Los asientos (posición, nombre, grupo) son iguales en todas las páginas:
    # van en un solo fichero que el navegador guarda en caché, y cada página
    # solo lleva su cadena de votos.
    DATOS_DIR.mkdir(exist_ok=True)
    (DATOS_DIR / "asientos.json").write_text(
        json.dumps({"asientos": asientos}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")
    buscador = (
        '<div class="vt-buscar"><label for="vt-quien">¿Qué votó tu diputado?</label>'
        '<input id="vt-quien" list="vt-lista" placeholder="Escribe un nombre…" autocomplete="off">'
        '<datalist id="vt-lista"></datalist>'
        '<button type="button" id="vt-borrar" hidden>Quitar</button></div>')
    leyenda = ('<p class="vt-leyenda"><span><i class="vb-si"></i>Sí</span>'
               '<span><i class="vb-no"></i>No</span><span><i class="vb-abs"></i>Abstención</span>'
               '<span><i class="vb-nv"></i>No vota</span></p>')
    fechas = sorted(dias, reverse=True)
    for n, fecha in enumerate(fechas):
        lista = sorted(dias[fecha], key=lambda d: (d.get("s") or 0, d.get("n") or 0))
        datos = {"votos": {cd.ancla_votacion(d): _cadena_hemi(d) for d in lista}}
        tarjetas = "".join(_tarjeta_votacion(d, cd, por_clave, nombres) for d in lista)
        vecinos = []
        if n + 1 < len(fechas):
            vecinos.append(f'<a class="srclink" href="{fechas[n + 1]}.html">← Pleno anterior '
                           f'({esc_html(fmt_date_es(fechas[n + 1]))})</a>')
        if n > 0:
            vecinos.append(f'<a class="srclink" href="{fechas[n - 1]}.html">Pleno siguiente '
                           f'({esc_html(fmt_date_es(fechas[n - 1]))}) →</a>')
        aprobadas = sum(1 for d in lista if _resultado_votacion(d)[0] == "aprobada")
        datos_json = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        cuerpo = (
            f'{buscador}{leyenda}'
            f'<div class="votaciones">{tarjetas}</div>'
            f'<p class="vt-vecinos">{" · ".join(vecinos)}</p>'
            f'<script type="application/json" id="vt-datos">'
            f'{datos_json}'
            f'</script><script src="/assets/votaciones.js" defer></script>')
        url = f"{SITE_URL}votaciones/{fecha}.html"
        _pagina_suelta(plantilla, VOTACIONES_DIR, f"{fecha}.html", {
            "TITLE": esc_html(f"Votaciones del {_fecha_corta_votacion(fecha)}: quién votó qué"
                              f"{_SUFIJO_MARCA_VOT}"),
            "META_DESC": esc_attr(
                f"Las {len(lista)} votaciones del Pleno del Congreso del {fmt_date_es(fecha)}: "
                f"resultado, qué votó cada grupo y cada diputado, y quién se apartó de su grupo."),
            "CANONICAL": url,
            "JSONLD": jsonld_script([{"@type": "WebPage", "url": url, "inLanguage": "es-ES",
                                      "dateModified": fecha,
                                      "name": f"Votaciones del Congreso del {fmt_date_es(fecha)}"}]),
            "EDITION_DATE": esc_html(fmt_date_es(fecha)),
            "MIGA": ('<a href="../">Portada</a> › <a href="../diputados/">Parlamento</a> › '
                     '<a href="./">Votaciones</a> › '
                     f'<span aria-current="page">{esc_html(fmt_date_es(fecha))}</span>'),
            "KICKER": "Votaciones del Pleno",
            "HEADLINE": esc_html(f"Qué se votó el {fmt_date_es(fecha)} y quién votó qué"),
            "STANDFIRST": esc_html(
                f"{len(lista)} votaciones en el Pleno del Congreso, {aprobadas} aprobadas. "
                "Para cada una: el resultado, lo que votó cada grupo, quién se apartó del suyo "
                "y el voto de cada diputado, escaño a escaño."),
            "FICHA": (f"<dt>Votaciones</dt><dd>{len(lista)}</dd>"
                      f"<dt>Aprobadas</dt><dd>{aprobadas}</dd>"
                      f"<dt>Rechazadas</dt><dd>{len(lista) - aprobadas}</dd>"),
            "CUERPO": cuerpo,
            "FUENTE": ("Fuente: datos abiertos de votaciones del Congreso de los Diputados. "
                       "El orden de los escaños dentro de cada grupo es alfabético, no el real."),
            "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
        })
        salidas.append({"url": url, "lastmod": fecha})

        # Una página por votación: es lo que se busca («qué votó el PNV en la
        # ley X») y lo que se comparte. Mismo contenido que la tarjeta del día,
        # con su propio título y dirección.
        for d in lista:
            nombre = pagina_votacion(d, cd)
            asunto = d.get("a") or d.get("t") or "Votación"
            clase, veredicto = _resultado_votacion(d)
            tot = [x or 0 for x in (d.get("tot") or [0, 0, 0, 0])]
            datos_uno = {"votos": {cd.ancla_votacion(d): _cadena_hemi(d)}}
            json_uno = json.dumps(datos_uno, ensure_ascii=False,
                                  separators=(",", ":")).replace("</", "<\\/")
            url_v = f"{SITE_URL}votaciones/{nombre}"
            _pagina_suelta(plantilla, VOTACIONES_DIR, nombre, {
                "TITLE": esc_html(titulos_por_votacion.get(nombre) or asunto),
                "META_DESC": esc_attr(
                    f"{veredicto} con {tot[0]} síes, {tot[1]} noes y {tot[2]} abstenciones "
                    f"({fmt_date_es(fecha)}). Qué votó cada grupo y cada diputado, y quién "
                    f"se apartó de su grupo."),
                "CANONICAL": url_v,
                "JSONLD": jsonld_script([{"@type": "WebPage", "url": url_v, "inLanguage": "es-ES",
                                          "dateModified": fecha, "name": asunto}]),
                "EDITION_DATE": esc_html(fmt_date_es(fecha)),
                "MIGA": ('<a href="../">Portada</a> › <a href="./">Votaciones</a> › '
                         f'<a href="{fecha}.html">{esc_html(fmt_date_es(fecha))}</a> › '
                         f'<span aria-current="page">Votación {esc_html(d.get("n") or "")}</span>'),
                "KICKER": f"Votación del Pleno · {esc_html(fmt_date_es(fecha))}",
                "HEADLINE": esc_html(cerrar(asunto, 100)),
                "STANDFIRST": esc_html(f"{veredicto}: {tot[0]} sí, {tot[1]} no, {tot[2]} abstenciones"
                                       f" y {tot[3]} no votan."),
                "FICHA": (f"<dt>Fecha</dt><dd>{esc_html(fmt_date_es(fecha))}</dd>"
                          f"<dt>Sesión</dt><dd>{esc_html(d.get('s') or '')}</dd>"
                          f"<dt>Votación</dt><dd>{esc_html(d.get('n') or '')}</dd>"),
                "CUERPO": (buscador + leyenda
                           + _tarjeta_votacion(d, cd, por_clave, nombres)
                           + f'<p class="vt-vecinos"><a class="srclink" href="{fecha}.html">'
                             f'Todas las votaciones de ese pleno →</a></p>'
                           + f'<script type="application/json" id="vt-datos">{json_uno}</script>'
                           + '<script src="/assets/votaciones.js" defer></script>'),
                "FUENTE": ("Fuente: datos abiertos de votaciones del Congreso de los Diputados."),
                "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
            })
            salidas.append({"url": url_v, "lastmod": fecha})

    # Índice: cada pleno con sus votaciones en una línea
    secciones = []
    for fecha in fechas:
        lista = sorted(dias[fecha], key=lambda d: (d.get("s") or 0, d.get("n") or 0))
        secciones.append(
            f'<h2 class="rotulo"><a href="{fecha}.html">{esc_html(fmt_date_es(fecha))}</a>'
            f' <span class="ref">{len(lista)} votaciones</span></h2>'
            f'<ul class="vt-filas">'
            + "".join(_tarjeta_votacion(d, cd, por_clave, nombres, compacta=True) for d in lista)
            + '</ul>')
    url = f"{SITE_URL}votaciones/"
    ultima = fechas[0] if fechas else hoy
    _pagina_suelta(plantilla, VOTACIONES_DIR, "index.html", {
        "TITLE": f"Votaciones del Congreso: quién votó qué{_SUFIJO_MARCA_VOT}",
        "META_DESC": esc_attr("Cada votación del Pleno del Congreso: resultado, voto de cada "
                              "grupo y de cada diputado, y quién se aparta de su grupo."),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{"@type": "CollectionPage", "name": "Votaciones del Congreso",
                                  "url": url, "inLanguage": "es-ES", "dateModified": hoy}]),
        "EDITION_DATE": esc_html(fmt_date_es(hoy)),
        "MIGA": ('<a href="../">Portada</a> › <a href="../diputados/">Parlamento</a> › '
                 '<span aria-current="page">Votaciones</span>'),
        "KICKER": "Parlamento",
        "HEADLINE": "Qué se vota en el Congreso y quién vota qué",
        "STANDFIRST": ("Todas las votaciones del Pleno, de la más reciente a la más antigua. "
                       "Entra en cualquier día para ver el voto de cada diputado."),
        "FICHA": (f"<dt>Último pleno</dt><dd>{esc_html(fmt_date_es(ultima))}</dd>"
                  f"<dt>Votaciones</dt><dd>{len(detalle)}</dd>"
                  f"<dt>Plenos</dt><dd>{len(fechas)}</dd>"),
        "CUERPO": leyenda + "".join(secciones),
        "FUENTE": "Fuente: datos abiertos de votaciones del Congreso de los Diputados.",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    salidas.append({"url": url, "lastmod": hoy})

    # Para la portada y la página de diputados: el último pleno, en corto.
    if fechas:
        lista = sorted(dias[fechas[0]], key=lambda d: (d.get("s") or 0, d.get("n") or 0))
        # Primero las más reñidas: son las que cuentan algo.
        destacadas = sorted(lista, key=lambda d: abs((d["tot"][0] or 0) - (d["tot"][1] or 0)))[:5]
        # Sin subrayados (regla de diseño): los enlaces del bloque van en
        # negrita y color, sin .srclink (informe 32).
        frag = (f'<p class="vt-ultimo">Último pleno con votaciones: '
                f'<a class="vt-a" href="/votaciones/{fechas[0]}.html">{esc_html(fmt_date_es(fechas[0]))}</a> · '
                f'{len(lista)} votaciones. Las más ajustadas:</p>'
                f'<ul class="vt-filas">'
                + "".join(_tarjeta_votacion(d, cd, por_clave, nombres, compacta=True)
                          .replace(f'href="{d["f"]}.html', f'href="/votaciones/{d["f"]}.html')
                          for d in destacadas)
                + f'</ul><p class="vt-pie"><a class="vt-a" href="/votaciones/{fechas[0]}.html">Ver qué votó '
                  f'cada diputado&nbsp;→</a> · <a class="vt-a" href="/votaciones/">Todas las '
                  f'votaciones&nbsp;→</a></p>')
        DATOS_DIR.mkdir(exist_ok=True)
        escribir_si_cambia(DATOS_DIR / "ultimas-votaciones.html", frag)

        # Escaparate en lo alto de la portada: la votación más ajustada del
        # último pleno, pintada escaño a escaño, y la pregunta que engancha.
        estrella = destacadas[0]
        clase, veredicto = _resultado_votacion(estrella)
        tot = [x or 0 for x in (estrella.get("tot") or [0, 0, 0, 0])]
        cad = _cadena_hemi(estrella)
        circ = "".join(
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" class="vs-{VOTO_CLASE.get(cad[i], "fuera") if i < len(cad) else "fuera"}"/>'
            for i, (x, y, r, *_rest) in enumerate(asientos))
        opciones = "".join(f'<option value="{esc_attr(f["natural"])}" data-s="{esc_attr(f["slug"])}">'
                           for f in sorted(fichas, key=lambda f: f.get("natural", "")))
        banner = (
            f'<section class="vt-banner" aria-labelledby="vtb-h">'
            f'<div class="vtb-txt">'
            f'<p class="vtb-k">{_ICO["vot"]} Votaciones del Congreso · pleno del '
            f'{esc_html(fmt_date_es(fechas[0]))}</p>'
            f'<h2 id="vtb-h" class="vtb-h">¿Qué votó tu diputado?</h2>'
            f'<p class="vtb-d">{len(lista)} votaciones en el último pleno. La más ajustada: '
            f'<a href="/votaciones/{pagina_votacion(estrella, cd)}">'
            f'{esc_html(cerrar(estrella.get("a") or estrella.get("t") or "", 110))}</a> '
            f'<span class="vt-res {clase}">{esc_html(veredicto.split(":")[0])}</span> '
            f'<span class="vtb-n">{tot[0]} sí · {tot[1]} no · {tot[2]} abst.</span></p>'
            f'<form class="vtb-f" action="/buscar/" method="get" role="search">'
            f'<input name="q" list="vtb-lista" placeholder="Escribe su nombre…" '
            f'aria-label="Nombre del diputado" autocomplete="off">'
            f'<datalist id="vtb-lista">{opciones}</datalist>'
            f'<button type="submit">Ver cómo vota</button></form>'
            f'<p class="vtb-mas"><a href="/votaciones/{fechas[0]}.html">Todas las votaciones '
            f'del pleno&nbsp;→</a></p></div>'
            f'<a class="vtb-hemi" href="/votaciones/{pagina_votacion(estrella, cd)}" '
            f'aria-label="Ver la votación escaño a escaño">'
            f'<svg viewBox="0 0 720 386" aria-hidden="true">{circ}</svg>'
            f'<span class="vt-leyenda"><span><i class="vb-si"></i>Sí</span>'
            f'<span><i class="vb-no"></i>No</span><span><i class="vb-abs"></i>Abst.</span>'
            f'<span><i class="vb-nv"></i>No vota</span></span></a>'
            f'</section>')
        escribir_si_cambia(DATOS_DIR / "votaciones-banner.html", banner)
    log(f"votaciones/: {len(fechas)} plenos, {len(detalle)} votaciones")
    return salidas


def renderizar_preguntas() -> list:
    """/preguntas/: preguntas escritas al Gobierno (respuestas, registradas,
    pendientes, por grupo) y su metodología. Lee el estado que deja
    preguntas.actualizar_escritas() al construir la edición."""
    if not TEMPLATE_NORMA.exists():
        return []
    import preguntas as pq
    salidas = pq.generar_paginas({
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "carpeta": PREGUNTAS_DIR,
    })
    log(f"preguntas/: {len(salidas)} páginas")
    return salidas


def renderizar_sesiones() -> list:
    """/sesiones/: cada sesión de control con sus preguntas y las citas del
    Diario de Sesiones. Lee state/respuestas/, que llena
    respuestas.actualizar_orales() al construir la edición."""
    if not TEMPLATE_NORMA.exists():
        return []
    import respuestas as rp
    salidas = rp.generar_paginas({
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "carpeta": SESIONES_DIR,
    })
    log(f"sesiones/: {len(salidas)} páginas")
    return salidas


def sesiones_publicadas() -> bool:
    """¿Hay /sesiones/? Se decide con el estado (respuestas.hay_sesiones), no
    con sesiones/index.html: el menú se pinta antes que /sesiones/ y en un
    checkout limpio el primer render lo omitía."""
    try:
        import respuestas as rp
        return rp.hay_sesiones()
    except Exception:                                         # noqa: BLE001
        return False


def renderizar_nombramientos(fichas_dip: list | None = None) -> list:
    """/personas/ y /nombramientos/, desde state/nombramientos.json. El cálculo y
    las páginas viven en nombramientos.py; aquí se le pasan las utilidades del
    sitio, como a preguntas.py y rankings.py."""
    if not TEMPLATE_NORMA.exists():
        return []
    import congreso_datos as cd
    import nombramientos as nb
    diputados = {cd.clave_nombre(f.get("natural") or cd.nombre_natural(f.get("nombre", ""))): f["slug"]
                 for f in fichas_dip or [] if f.get("slug")}
    salidas = nb.generar_paginas({
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "carpeta_personas": PERSONAS_DIR,
        "carpeta_nombramientos": NOMBRAMIENTOS_DIR, "diputados": diputados, "log": log,
    })
    log(f"nombramientos: {len(salidas)} páginas")
    return salidas


def renderizar_tramitacion(todos: list) -> list:
    """/tramitacion/: en qué punto está cada proyecto y proposición de ley. Los
    datos los deja tramitacion.actualizar() al construir la edición; aquí solo
    se pintan, con las votaciones y las normas que ya tiene el sitio.
    Devuelve [{"url", "lastmod"}] con lastmod = fecha del último hito."""
    if not TEMPLATE_NORMA.exists():
        return []
    import congreso_datos as cd
    import tramitacion as tr
    normas_por_ley = {}
    for day in todos:
        for s in (day.get("boe", {}) or {}).get("stories") or []:
            m = re.match(r"(Ley(?: Orgánica)? \d+/\d{4})", titulo_oficial_de(s) or "")
            if m and ref_norma(s):
                normas_por_ley.setdefault(m.group(1), f"normas/{ref_norma(s)}.html")
    salidas = tr.generar_paginas({
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "carpeta": TRAMITACION_DIR, "log": log,
        "detalle": cd.detalle_ordenado(CONGRESO_ESTADO) if CONGRESO_ESTADO else [],
        "pagina_votacion": pagina_votacion, "normas_por_ley": normas_por_ley,
    })
    log(f"tramitacion/: {len(salidas)} páginas")
    return salidas


def renderizar_semana() -> list:
    """/semana/: el resumen semanal (semana.py), pintado desde las semanas ya
    congeladas en data/semanas/. No construye ninguna: eso lo hace el pase
    diario (semana.asegurar), que es el que guarda en la rama datos."""
    if not TEMPLATE_NORMA.exists():
        return []
    import semana

    def registrar(pagina, fichero, titulo):
        FEEDS_PAGINA[(SEMANA_DIR.name, pagina)] = (fichero, titulo)

    salidas = semana.generar_paginas({
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "carpeta": SEMANA_DIR, "raiz": ROOT,
        "escribir": escribir_si_cambia, "registrar_feed": registrar,
    })
    log(f"semana/: {len(salidas)} páginas")
    return salidas


def orales_de_ediciones(dias: list) -> list:
    """Las preguntas orales tal como salen en las ediciones: texto, autor,
    quién contesta, fecha de la sesión y edición donde se publicaron."""
    salida = []
    for day in dias:
        for it in (day.get("cortes", {}) or {}).get("feed") or []:
            if it.get("type") != "Pregunta oral":
                continue
            quote = it.get("quote") or {}
            contesta = next((b[len("Contesta: "):].rstrip(".") for b in it.get("body") or []
                             if b.startswith("Contesta: ")), "")
            slug = next((l["url"].rsplit("/", 1)[-1][:-5] for l in it.get("links") or []
                         if "/diputados/" in (l.get("url") or "")), "")
            salida.append({"texto": quote.get("text") or it.get("headline", ""),
                           "autor": quote.get("author", ""),
                           "destinatario": f"contesta {contesta}" if contesta else "",
                           "slug": slug, "fecha": day["id"], "edicion": day["id"]})
    return salida


def renderizar_empleo() -> list:
    """/empleo/ (TC-013): sección II.B del BOE por organismo y provincia, con
    sus canales Atom. Lee state/empleo.json, que llena capturar_empleo()."""
    if not TEMPLATE_NORMA.exists():
        return []
    import empleo as em
    import provincias as pv
    h = {"esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
         "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
         "plantilla": re.sub(r'<meta name="robots" content="[^"]*">',
                             f'<meta name="robots" content="{em.ROBOTS}">',
                             TEMPLATE_NORMA.read_text(encoding="utf-8"), count=1),
         "site_url": SITE_URL, "carpeta": EMPLEO_DIR, "escribir": escribir_si_cambia,
         "ref_provincias": pv.cargar_referencia()["provincias"]}
    estado = em.cargar()
    FEEDS_PAGINA.update(em.canales(h, estado))
    salidas = em.generar_paginas(h, estado)
    log(f"empleo/: {len(salidas)} páginas; {em.generar_paginas.resumen}")
    # Al sitemap solo van las indexables: /empleo/ (tanda E1) y las fichas de
    # provincia con convocatorias (ROBOTS_INDEXABLE); el resto sigue en noindex.
    return [{"url": s["url"], "lastmod": s["lastmod"]} for s in salidas
            if s.get("indexable") or "noindex" not in em.ROBOTS]


# PR B (B2): {slug: resumen de /provincias/} para las fichas de provincia de
# /diputados/; lo llena preparar_resumen_fichas() antes de renderizar_diputados.
RESUMEN_FICHAS: dict = {}


def preparar_resumen_fichas(fichas_dip: list, dias: list) -> None:
    """Calcula con provincias.resumen_fichas() las cifras de «Qué se pregunta»
    y «Lo que el BOE publica» de cada provincia (las mismas de /provincias/).
    Si falla, las fichas salen sin esas dos secciones y se anota."""
    RESUMEN_FICHAS.clear()
    try:
        import congreso_datos as cd
        import preguntas as pq
        import provincias as pv
        RESUMEN_FICHAS.update(pv.resumen_fichas({
            "escritas": pq.cargar_escritas().get("exp") or {}, "orales": orales_de_ediciones(dias),
            "fichas": fichas_dip or [], "slug_txt": _slug_txt, "clave_nombre": cd.clave_nombre,
            "grupo_corto": pq.grupo_corto, "nombre_natural": cd.nombre_natural, "url_ficha": pq.url_ficha,
            "grupo_ficha": lambda f: cd.GRUPO_CORTO.get((f or {}).get("grupo") or "", ""),
        }))
    except Exception as exc:                                  # noqa: BLE001
        log(f"fichas de provincia: resumen de preguntas y BOE no disponible ({exc})")


def _resumen_provincia(prov: str) -> str:
    """PR B: las dos secciones del resumen en la ficha de provincia."""
    import provincias as pv
    ps = _slug_txt(prov)
    return pv.bloque_ficha_html(RESUMEN_FICHAS.get(ps), nombre_circunscripcion(prov), ps, esc_attr, fmt_date_es)



def _escanos_elecciones() -> dict:
    """{circunscripción del Congreso: (escaños del 29-N, escaños de la XV)} de
    curated/elecciones_2026.json (Real Decreto 806/2026 y Real Decreto 400/2023).
    Vacío si falta la copia: la ficha sale sin la línea de escaños."""
    try:
        import elecciones as el
        datos = el.cargar()
    except Exception as exc:                                  # noqa: BLE001
        log(f"escaños por circunscripción: no disponibles ({exc})")
        return {}
    if not datos:
        return {}
    return {el.circ_congreso(c["circunscripcion"]): (c.get("escanos"), c.get("escanos_anterior"))
            for c in datos.get("circunscripciones") or []}


def aviso_provincia_breve(aviso: str) -> str:
    """Aviso de legislatura de las fichas /diputados/provincia-*.html: la misma
    etiqueta de estado y el mismo dato de archivo o proclamación, pero sin la
    frase de la constitución ni el enlace al real decreto, para que el aviso
    común no ocupe la parte principal (PR B). Con las Cortes disueltas no cambia."""
    import legislatura as leg
    e = leg.estado()
    if e == leg.DISUELTAS:
        return aviso
    congreso, senado = leg.proclamacion()
    archivo = f"Las fichas de esta página son de la {leg.LEG_NOMBRE} (archivo)"
    if congreso or senado:
        frase = archivo + ". " + leg.frase_publicada(congreso, senado)
    elif e == leg.ORDINARIA:
        frase = archivo + "."
    else:
        frase = archivo + ", a la espera de la proclamación oficial de electos por la Junta Electoral Central en el BOE."
    return (f'<p class="aviso-leg aviso-leg-breve" role="note"><b>{leg.etiqueta_aviso()}</b> '
            f'{frase} <a href="/diputados/">Detalle en Parlamentarios</a></p>')


TITULO_PROV_MAX = 60
DESC_PROV_MAX = 155


def meta_provincia(prov: str, gente: list, escanos: dict) -> tuple:
    """(title, description) de /diputados/provincia-*.html para las 52 fichas.

    Dicen que la ficha es el archivo de la XV y dan los escaños oficiales del
    29-N (curated/elecciones_2026.json). Se elige la primera variante que cabe
    en 60 y 155 caracteres, en un orden fijo; nunca se corta el nombre de la
    provincia ni una frase. Sin el sufijo « | La Tercera Cámara»: no cabe."""
    nombre = nombre_circunscripcion(prov)
    e16, e15 = escanos.get(prov, (None, None))
    xv = e15 if e15 is not None else len(gente)

    def cuenta(n, uno, varios):
        return f"{n} {uno if n == 1 else varios}"

    dip = "Diputado" if xv == 1 else "Diputados"
    if e16 is not None:
        esc16 = cuenta(e16, "escaño", "escaños")
        titulos = [
            f"{dip} por {nombre}: archivo XV y {esc16} el 29-N",
            f"{dip} por {nombre}: archivo XV y {esc16} 29-N",
            f"{nombre}: {dip.lower()}, archivo XV y {esc16} 29-N",
            f"{nombre}: {dip.lower()}, archivo XV; 29-N, {esc16}",
            f"{nombre}: archivo XV y {esc16} el 29-N",
            f"{nombre}: archivo XV y {e16} el 29-N",
        ]
        e29 = f" El 29-N eligió {cuenta(e16, 'diputado', 'diputados')}."
    else:
        titulos = [f"{dip} por {nombre}: archivo de la {LEGISLATURA_DISUELTA}",
                   f"{nombre}: archivo de la {LEGISLATURA_DISUELTA}"]
        e29 = ""
    titulo = next((t for t in titulos if len(t) <= TITULO_PROV_MAX), None)

    escanos_xv = cuenta(xv, "escaño", "escaños")
    bases = [
        f"Archivo de la {LEGISLATURA_DISUELTA}: {nombre} tenía {escanos_xv} en el Congreso.{e29}",
        f"Archivo de la {LEGISLATURA_DISUELTA}: {nombre} tenía {escanos_xv}.{e29}",
        f"Archivo XV: {nombre} tenía {escanos_xv}.{e29}",
    ]
    desc = None
    base = next((x for x in bases if len(x) <= DESC_PROV_MAX), None)
    if base is not None:
        desc = base
        for cola in (" Candidaturas, actividad y votos.", " Candidaturas y votos."):
            if len(base + cola) <= DESC_PROV_MAX:
                desc = base + cola
                break
    if titulo is None or desc is None:
        raise ValueError(f"title o description demasiado largos para {nombre}")
    return titulo, desc


def _bloque_propio_provincia(prov: str, ps: str, gente: list, escanos: dict) -> str:
    """Lo propio de cada provincia, arriba de /diputados/provincia-<ps>.html:
    nombre escrito de la provincia, escaños de la XV y del 29-N (cifras
    oficiales de los reales decretos de convocatoria), enlace descriptivo a su
    página de elecciones y los diputados del archivo de la XV. Lista ligera,
    sin tarjetas."""
    nombre = nombre_circunscripcion(prov)
    n_xv = len(gente)
    e16, e15 = escanos.get(prov, (None, None))
    filas = []
    if e16 is not None:
        xv = e15 if e15 is not None else n_xv
        filas.append(f'<li><b>Escaños:</b> {xv} en la {esc_html(LEGISLATURA_DISUELTA)} '
                     f'y {e16} en las elecciones del 29-N de 2026 '
                     f'(<a href="https://www.boe.es/diario_boe/txt.php?id=BOE-A-2023-12663" '
                     f'rel="noopener" target="_blank">Real Decreto 400/2023</a> y '
                     f'<a href="{RD_DISOLUCION_URL}" rel="noopener" target="_blank">'
                     f'Real Decreto 806/2026</a>).</li>')
    else:
        filas.append(f'<li><b>Escaños:</b> {n_xv} en la {esc_html(LEGISLATURA_DISUELTA)}.</li>')
    orden = sorted(gente, key=lambda f: _sin_tildes(f.get("nombre") or f["natural"]))
    lista = ", ".join(f'<a href="{esc_attr(f["slug"])}.html">{esc_html(f["natural"])}</a>'
                      for f in orden)
    import elecciones as el
    partidos = el.reparto_xv(gente, nombre_grupo)
    # Cada partido y su cifra, juntos en la misma línea: el espacio es duro y
    # el guion del nombre no se parte («PsdeG-PSOE 2»).
    reparto = " · ".join(
        f'<span class="partido-cifra">{esc_html(partido).replace("-", "&#8209;")}&nbsp;{n}</span>'
        for partido, n, _gs in partidos)
    rotulo = "Diputado" if n_xv == 1 else "Diputados"
    ver = (f"Ver el {rotulo.lower()}" if n_xv == 1 else f"Ver los {n_xv} diputados")
    filas.append(f'<li><b>{rotulo} por {esc_html(nombre)} en el archivo de la '
                 f'{esc_html(LEGISLATURA_DISUELTA)} ({n_xv}), por partido:</b> {reparto}.'
                 f'<details class="prov-propia-nombres"><summary>{ver}</summary>'
                 f'<p>{lista}.</p></details></li>')
    filas.append(f'<li><a href="/elecciones/2026/{esc_attr(ps)}.html">Candidaturas al Congreso '
                 f'por {esc_html(nombre)} en las elecciones del 29-N</a></li>')
    filas.append('<li><a href="/elecciones/2026/">Elecciones del 29-N: candidaturas por provincia</a>'
                 ' · <a href="/investidura/">Investidura y Gobierno en funciones</a></li>')
    return (f'<section class="prov-propia" aria-labelledby="prov-propia">'
            f'<h2 id="prov-propia">{esc_html(nombre)} en el Congreso</h2>'
            f'<ul class="prov-propia-l">{"".join(filas)}</ul></section>')


def renderizar_provincias(fichas_dip: list, dias: list) -> list:
    """/provincias/: una página por circunscripción con sus diputados, lo que se
    pregunta y se tramita sobre ella, cómo votan y qué publica el BOE. Las
    cifras de diputados son las de /rankings/ (rankings.filas_personas y
    rankings.medias), no otro cálculo. Devuelve [{"url", "lastmod"}] con el
    lastmod del dato más reciente de cada provincia."""
    if not TEMPLATE_NORMA.exists():
        return []
    import congreso_datos as cd
    import nombramientos as nb
    import preguntas as pq
    import provincias as pv
    import rankings as rk
    import tramitacion as tr
    etiquetas = rk.cargar_etiquetas()
    filas = rk.filas_personas(CONGRESO_ESTADO, fichas_dip or [], etiquetas)
    regs_nb = [{"id": k, **v} for k, v in nb.cargar()["registros"].items()]
    por_persona: dict = {}
    for r in regs_nb:
        por_persona.setdefault(r["clave"], []).append(r)
    ref = pv.cargar_referencia()
    cuenta_ccaa: dict = {}
    for pr in ref["provincias"]:
        cuenta_ccaa[pr["ccaa"]] = cuenta_ccaa.get(pr["ccaa"], 0) + 1
    salidas = pv.generar_paginas({
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "carpeta": PROVINCIAS_DIR, "slug_txt": _slug_txt,
        "fichas": fichas_dip or [], "filas": filas, "etiquetas": etiquetas,
        "participacion_provincias": rk.participacion_provincias(filas),
        "medias_nacionales": rk.medias(filas), "pct": rk.pct, "umbral": rk.UMBRAL_VOTACIONES,
        "escritas": pq.cargar_escritas().get("exp") or {}, "orales": orales_de_ediciones(dias),
        "clave_nombre": cd.clave_nombre, "nombre_natural": cd.nombre_natural,
        "grupo_corto": pq.grupo_corto, "dias": pq._dias, "url_ficha": pq.url_ficha,
        "iniciativas": tr.cargar().get("ini") or {}, "ultima_fecha": tr.ultima_fecha,
        "slug_ini": tr.slug, "etiqueta_estado": tr.ETIQUETA, "votaciones_de": tr.votaciones_de,
        "detalle": cd.detalle_ordenado(CONGRESO_ESTADO) if CONGRESO_ESTADO else [],
        "det_nombres": CONGRESO_ESTADO.get("det_nombres") or [], "cod_voto": cd.COD_VOTO,
        "ventana": rk.ventana_detalle(CONGRESO_ESTADO), "pagina_votacion": pagina_votacion,
        "nombramientos": regs_nb, "slug_persona": nb.slugs_personas(por_persona),
        "etiqueta_nb": nb.etiqueta,
        "uniprovinciales": {c for c, n in cuenta_ccaa.items() if n == 1},
    })
    cob: dict = {}
    for r in pv.generar_paginas.resumen:
        for b in r["bloques"]:
            cob[b] = cob.get(b, 0) + 1
    DIAG["provincias_bloques"] = cob
    log(f"provincias/: {len(salidas)} páginas; provincias con cada bloque: {cob}")
    return salidas


def novedades_preguntas(dias: list, n: int = 5) -> list:
    """(fecha, texto, enlace) de las últimas preguntas: las orales que ya salen
    en las ediciones y las escritas contestadas o registradas."""
    filas = []
    for day in dias:
        for it in (day.get("cortes", {}) or {}).get("feed") or []:
            if (it.get("type") or "").startswith("Pregunta"):
                filas.append((day["id"], it.get("headline", ""), f"/ediciones/{day['id']}.html"))
            # Las orales con su sesión ya en /sesiones/ llevan allí, a la pregunta.
            for l in it.get("links") or []:
                if "/sesiones/" in (l.get("url") or "") and filas and filas[-1][1] == it.get("headline", ""):
                    filas[-1] = (filas[-1][0], filas[-1][1], "/" + l["url"].split(SITE_URL, 1)[-1].lstrip("/"))
    try:
        import preguntas as pq
        for exp, v in (pq.cargar_escritas().get("exp") or {}).items():
            f = v.get("c") or v.get("pr")
            if f and v.get("t"):
                filas.append((f, ("Contestada: " if v.get("c") else "Registrada: ") + v["t"].rstrip("."),
                              pq.url_ficha(exp)))
    except Exception as exc:                                  # noqa: BLE001
        log(f"seguimiento/: preguntas escritas no disponibles ({exc})")
    return sorted(filas, key=lambda x: x[0], reverse=True)[:n]


def renderizar_seguimiento(dias: list) -> list:
    """/seguimiento/: la puerta de entrada a lo que pasa en el Congreso, en tres
    bloques con las cinco últimas novedades de cada uno."""
    if not TEMPLATE_NORMA.exists():
        return []
    import congreso_datos as cd
    import tramitacion as tr
    hoy = dt.date.today().isoformat()

    def recortar(t, n=150):
        t = " ".join((t or "").split())
        return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"

    def bloque(titulo, entradilla, filas, mas, mas_txt):
        items = "".join(
            f'<li><a href="{esc_attr(u if u.startswith(("http", "/")) else "/" + u)}"'
            + (' target="_blank" rel="noopener"' if u.startswith("http") else "")
            + f'>{esc_html(recortar(t))}</a><span class="ref">{esc_html(fmt_date_es(f))}</span></li>'
            for f, t, u in filas)
        return (f'<h2 class="rotulo">{esc_html(titulo)}</h2><p>{esc_html(entradilla)}</p>'
                + (f'<ul class="indice">{items}</ul>' if items else '<p class="ref">Sin novedades todavía.</p>')
                + f'<p><a class="srclink" href="{mas}">{esc_html(mas_txt)} →</a></p>')

    e = tr.cargar()
    nov_tr = tr.novedades(e, 5)
    detalle = cd.detalle_ordenado(CONGRESO_ESTADO) if CONGRESO_ESTADO else []
    # Un asunto con varias votaciones (enmiendas, conjunto) sale una vez.
    nov_vot, vistos = [], set()
    for d in detalle:
        asunto = d.get("a") or d.get("t") or "Votación"
        if (d["f"], asunto) in vistos:
            continue
        vistos.add((d["f"], asunto))
        nov_vot.append((d["f"], asunto, f"votaciones/{pagina_votacion(d)}"))
        if len(nov_vot) == 5:
            break
    nov_pre = novedades_preguntas(dias, 5)
    fechas = [x[0] for x in nov_tr + nov_vot + nov_pre if x[0]]
    lastmod = max(fechas) if fechas else hoy
    cuenta: dict = {}
    for v in (e.get("ini") or {}).values():
        cuenta[v["est"]] = cuenta.get(v["est"], 0) + 1
    abiertas = sum(n for k, n in cuenta.items() if k in tr.ABIERTOS)
    try:
        import preguntas as pq
        n_escritas = len(pq.cargar_escritas().get("exp") or {})
    except Exception:                                         # noqa: BLE001
        n_escritas = 0
    ini = e.get("ini") or {}
    try:
        import preguntas as pq
        n_contestadas = sum(1 for v in (pq.cargar_escritas().get("exp") or {}).values() if v.get("c"))
    except Exception:                                         # noqa: BLE001
        n_contestadas = 0

    def filas_seg(filas):
        """filas (fecha, título, enlace, meta, chip, clase) con el aspecto de
        «Últimos movimientos» de /tramitacion/ (.tr-ix-movs)."""
        out = ""
        for f, t, u, meta, chip, cls in filas:
            u = u if u.startswith(("http", "/")) else "/" + u
            out += (f'<li><a href="{esc_attr(u)}"'
                    + (' target="_blank" rel="noopener"' if u.startswith("http") else "")
                    + f'><time class="tr-ix-f" datetime="{esc_attr(f)}">{esc_html(fmt_date_es(f))}</time>'
                    f'<span class="tr-ix-cuerpo"><span class="tr-ix-t">{esc_html(recortar(t))}</span>'
                    + (f'<span class="tr-ix-meta">{esc_html(meta)}</span>' if meta else "")
                    + '</span>'
                    + (f'<span class="tr-ix-chip {cls}">{esc_html(chip)}</span>' if chip else '<span></span>')
                    + '<span class="tr-ix-flecha" aria-hidden="true">→</span></a></li>')
        return (f'<ul class="tr-ix-movs">{out}</ul>' if out
                else '<p class="ref">Sin novedades todavía.</p>')

    def bloque(titulo, entradilla, filas, mas, mas_txt):
        return (f'<h2 class="rotulo">{esc_html(titulo)}</h2><p>{esc_html(entradilla)}</p>'
                + filas_seg(filas)
                + f'<p class="tr-ix-mas"><a href="{mas}">{esc_html(mas_txt)} →</a></p>')

    # Qué se tramita: el último paso de cada iniciativa (lo mismo que tr.novedades).
    f_tr = []
    for exp, v in ini.items():
        if v.get("hitos"):
            hh = v["hitos"][-1]
            f_tr.append((hh["f"], tr.titulo_corto(exp, v["t"]), f"tramitacion/{tr.slug(exp)}.html",
                         hh["h"], tr.ETIQUETA.get(v["est"], ""), f'tr-{v["est"]}'))
    f_tr = sorted(f_tr, key=lambda x: x[0], reverse=True)[:5]
    f_vot = []
    for f, asunto, u in nov_vot:
        d = next((x for x in detalle if x["f"] == f and (x.get("a") or x.get("t") or "Votación") == asunto), {})
        tot = d.get("tot") or []
        meta = ("Por asentimiento" if d.get("asent") else
                (f"Sí {tot[0]} · No {tot[1]} · Abstención {tot[2]}" if len(tot) >= 3 and tot[0] is not None else ""))
        f_vot.append((f, asunto, u, meta, "", ""))
    f_pre = []
    for f, t, u in nov_pre:
        chip = "Contestada" if t.startswith("Contestada: ") else ("Registrada" if t.startswith("Registrada: ") else "Oral")
        t = t.split(": ", 1)[1] if chip != "Oral" else t
        f_pre.append((f, t, u, "Pregunta escrita" if chip != "Oral" else "Pregunta oral", chip,
                      "tr-aprobada" if chip == "Contestada" else ""))
    tarjetas = "".join(
        f'<li><span class="tr-ix-et">{a_}</span><b>{n_}</b><span>{b_}</span></li>'
        for a_, n_, b_ in [("En tramitación", abiertas, "iniciativas"),
                           ("Aprobadas", cuenta.get("aprobada", 0), "leyes"),
                           ("Votaciones", len(detalle), "en el Pleno")]
        + ([("Preguntas escritas", n_escritas, "registradas")] if n_escritas else []))
    lado = ('<aside class="tr-ix-lado" aria-labelledby="seg-cifras"><h2 id="seg-cifras">En cifras</h2>'
            f'<p class="tr-ix-gr"><b>{len(ini)}</b><span>iniciativas en la legislatura</span></p>'
            f'<p class="tr-ix-gr"><b>{len(ini) - abiertas}</b><span>ya cerradas</span></p>'
            + (f'<p class="tr-ix-gr"><b>{n_contestadas}</b><span>preguntas escritas contestadas</span></p>'
               if n_escritas else "")
            + '<h3>Sobre el seguimiento</h3><p>Los datos salen de los datos abiertos del Congreso y se '
              'actualizan cada día: iniciativas, votaciones del Pleno y preguntas al Gobierno.</p>'
              '<p><a href="/tramitacion/metodologia.html">Cómo se hace →</a></p></aside>')
    ficha = ""
    cuerpo = (
        '<div class="tr-ix tr-ix-seg"><div class="tr-ix-main">'
        '<h2 class="rotulo">Resumen de cifras</h2>'
        f'<ul class="tr-ix-tarjetas">{tarjetas}</ul>'
        + bloque("Qué se tramita",
                 f"{abiertas} proyectos y proposiciones de ley siguen abiertos en el Congreso. "
                 "Los últimos pasos:", f_tr, "/tramitacion/", "Todas las iniciativas, por estado")
        + bloque("Cómo se vota", "Las últimas votaciones del Pleno, con el voto de cada diputado:",
                 f_vot, "/votaciones/", "Todas las votaciones")
        + bloque("Qué se pregunta", "Las últimas preguntas al Gobierno, orales y escritas:",
                 f_pre, "/preguntas/" if preguntas_publicadas() else
                 ("/sesiones/" if sesiones_publicadas() else "/diputados/"),
                 "Preguntas al Gobierno" if preguntas_publicadas() else
                 ("Sesiones de control" if sesiones_publicadas() else "Los diputados, uno a uno"))
        + '<h2 class="rotulo">Tu provincia</h2><p>Lo mismo, provincia a provincia: sus diputados, lo '
          'que se pregunta y se tramita sobre ella y lo que publica el BOE.</p>'
          '<p><a class="tr-ix-boton" href="/provincias/">Elegir provincia →</a></p>'
          '</div>' + lado + '</div>')
    url = f"{SITE_URL}seguimiento/"
    titulo = "Seguimiento del Congreso: qué se tramita, cómo se vota y qué se pregunta"
    desc = ("Las leyes en tramitación, las votaciones del Pleno y las preguntas al Gobierno, "
            "con datos oficiales del Congreso actualizados cada día.")
    _pagina_suelta(TEMPLATE_NORMA.read_text(encoding="utf-8"), SEGUIMIENTO_DIR, "index.html", {
        "TITLE": esc_html(f"{titulo} | La Tercera Cámara"), "META_DESC": esc_attr(desc[:155]),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{"@type": "CollectionPage", "name": titulo, "url": url,
                                  "description": desc, "inLanguage": "es-ES",
                                  "dateModified": lastmod}]),
        "EDITION_DATE": esc_html(f"Datos al {fmt_date_es(lastmod)}"),
        "MIGA": '<a href="../">Portada</a> › <span aria-current="page">Seguimiento</span>',
        "KICKER": "Seguimiento", "HEADLINE": "Qué se tramita, cómo se vota y qué se pregunta",
        "STANDFIRST": esc_html(desc), "FICHA": ficha, "CUERPO": cuerpo,
        "FUENTE": 'Fuente: datos abiertos del Congreso de los Diputados.',
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    log(f"seguimiento/: {len(nov_tr)} + {len(nov_vot)} + {len(nov_pre)} novedades")
    return [{"url": url, "lastmod": lastmod}]


def renderizar_rankings(fichas_dip: list) -> list:
    """/rankings/: clasificaciones de diputados y grupos. El cálculo vive en
    rankings.py; aquí solo se le pasan las utilidades de página del sitio para
    que use la misma plantilla, el mismo escape y el mismo sitemap."""
    if not TEMPLATE_NORMA.exists() or not CONGRESO_ESTADO.get("personas"):
        return []
    import rankings
    salidas = rankings.generar(fichas_dip, CONGRESO_ESTADO, {
        "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
        "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "slug_txt": _slug_txt, "pagina_votacion": pagina_votacion,
        "carpeta": RANKINGS_DIR,
        "nombre_circunscripcion": nombre_circunscripcion,
    })
    log(f"rankings/: {len(salidas)} páginas")
    return salidas


def nota_diputacion_permanente(fichas: list, dp: set | None, prefijo: str = "") -> str:
    """Con las Cortes disueltas: qué se ve en el hemiciclo y por qué. Vacío
    si la Cámara está constituida."""
    if not dp:
        return ""
    import congreso_datos as cd
    n = sum(1 for f in fichas if f.get("clave") in dp)
    por_grupo: dict = {}
    for f in fichas:
        if f.get("clave") in dp:
            corto = cd.GRUPO_CORTO.get(f.get("grupo", ""), "")
            por_grupo[corto] = por_grupo.get(corto, 0) + 1
    reparto = ", ".join(f"{g} {k}" for g, k in sorted(por_grupo.items(), key=lambda x: -x[1]) if g)
    return legislatura.nota_hemiciclo(n, esc_html(reparto))


# Prueba de títulos (docs/pruebas-titulos.md): desde la tanda SEO 1b vive en
# /diputados/provincia-X.html, que es la que recibe el tráfico de búsqueda. Solo
# cambia <title>, meta description y H1; el resto de provincias es el control.
PRUEBA_TITULOS_DIP = frozenset({"murcia", "asturias", "madrid", "ceuta", "burgos",
                                "cantabria", "melilla"})


def textos_prueba_dip(prov: str, reparto: list) -> tuple:
    """(título, descripción, H1) de la variante de prueba. reparto: [(n, grupo corto)]
    de mayor a menor, sacado de las mismas fichas que lista la página."""
    n = sum(k for k, _ in reparto)
    uno = n == 1
    titulo = (f"Diputado por {prov} (1): quién es y cómo vota | La Tercera Cámara" if uno else
              f"Diputados por {prov} ({n}): quiénes son y cómo votan | La Tercera Cámara")
    partes = [f"{g} {k}" for k, g in reparto]
    rep = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]
    cola = (" Su ficha, con intervenciones y votos en el Pleno." if uno else
            " Ficha de cada uno, con intervenciones y votos en el Pleno.")
    base = f"{prov} tiene {n} {'diputado' if uno else 'diputados'} en el Congreso"
    desc = f"{base}: {rep}.{cola}"
    if len(desc) > 155:
        desc = f"{base}.{cola}"
    h1 = f"Diputado por {prov}" if uno else f"Diputados por {prov}: quiénes son y cómo votan"
    return titulo, desc, h1


# Aviso de legislatura disuelta (tanda 1-B, 06-11-2026). Real Decreto 806/2026
# (BOE-A-2026-20742): disuelve las Cortes elegidas el 23-7-2023 y convoca
# elecciones el 29-11-2026. Plan de paso a electos en la descripción de la PR.
# Al constituirse la XVI Legislatura (23-12-2026) se quita o se cambia aquí.
RD_DISOLUCION_URL = "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-20742"
LEGISLATURA_DISUELTA = LEG_NOMBRE
# Texto del aviso tras la etiqueta «Legislatura disuelta.», aparte para poder
# cambiarlo solo. Vale antes y después del 23-12-2026: la sesión constitutiva
# «está fijada» para ese día (RD 806/2026, art. 5, BOE-A-2026-20742, enlazado
# justo después con RD_DISOLUCION_URL). Sin cálculo de fechas.
# Desde PR-U1 el texto sale del estado único de legislatura (legislatura.py).
FRASE_CONSTITUCION = legislatura.frase_constitucion()
AVISO_LEGISLATURA = legislatura.aviso_legislatura()


def _sin_tildes(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


def nombre_grupo(largo: str) -> str:
    """Un solo nombre visible por grupo en las fichas: «Grupo {corto}», el
    mismo de los titles de grupo («Grupo PSOE en el Congreso»)."""
    import congreso_datos as cd
    corto = cd.GRUPO_CORTO.get(largo or "")
    return f"Grupo {corto}" if corto else (largo or "")


def buscador_diputados(fichas: list, por_prov: dict) -> str:
    """Tanda 3-A: arriba de /diputados/, antes del hemiciclo. Formularios
    nativos con <label>; assets/dip-busca.js resuelve la navegación (no hay
    backend). Sin JS quedan #circunscripciones y el listado en /diputados/todos/."""
    provs = "".join(f'<option value="provincia-{esc_attr(_slug_txt(p))}.html">{esc_html(nombre_circunscripcion(p))}</option>'
                    for p in sorted(por_prov))
    nombres = "".join(
        f'<option value="{esc_attr(f.get("nombre") or f["natural"])}" data-s="{esc_attr(f["slug"])}">'
        for f in sorted(fichas, key=lambda f: _sin_tildes(f.get("nombre") or f["natural"])))
    return (
        '<section class="dip-busca" aria-labelledby="dip-busca-t">'
        f'<p class="dip-busca-leg" id="dip-busca-t"><b>Busca a tus diputados</b> · <b>{legislatura.etiqueta_buscador()}</b> · '
        f'<a href="{RD_DISOLUCION_URL}" rel="noopener" target="_blank">{legislatura.etiqueta_decreto_aviso()}</a></p>'
        '<form id="dip-busca-prov" class="dip-busca-f" action="#circunscripciones" role="search" aria-label="Por circunscripción">'
        '<label for="dip-prov">Provincia</label>'
        f'<span class="dip-busca-c"><select id="dip-prov" name="p"><option value="">Elige una…</option>{provs}</select>'
        '<button type="submit">Ir</button></span></form>'
        '<form id="dip-busca-nom" class="dip-busca-f" action="#circunscripciones" role="search" aria-label="Por nombre">'
        '<label for="dip-nom">Nombre</label>'
        '<span class="dip-busca-c"><input id="dip-nom" name="n" type="search" list="dip-nombres" autocomplete="off" '
        f'spellcheck="false"><button type="submit">Ir</button></span><datalist id="dip-nombres">{nombres}</datalist></form>'
        '<p id="dip-busca-msg" class="dip-busca-msg" role="status" aria-live="polite"></p>'
        f'<p class="dip-busca-sin"><a href="#circunscripciones">Las {len(por_prov)} circunscripciones, en lista →</a>'
        f' · <a href="todos/">Los {len(fichas)} diputados, uno a uno →</a>'
        ' · <a href="../elecciones/2026/">Elecciones del 29-N: candidaturas al Congreso por provincia →</a></p>'
        '<script src="../assets/dip-busca.js" defer></script></section>')




def letra_apellido(nombre: str) -> str:
    """Primera letra del apellido, tildes plegadas. Vacío si no es A–Z ni Ñ."""
    c = (_sin_tildes(nombre or "")[:1] or "").upper()
    if c == "Ñ" or ("A" <= c <= "Z"):
        return c
    return ""


def lista_completa_diputados(fichas: list, prefijo: str = "", con_cabecera: bool = True) -> str:
    """Todos los diputados, enlazados en el HTML, por apellido.
    Usa el campo oficial «nombre» («Santana Aguilera, Ada»). Sin JS ni details.
    `prefijo` antepone la ruta a cada ficha (p. ej. «../» en /diputados/todos/)."""
    if not fichas:
        return ""

    def mostrado(f):
        return (f.get("nombre") or f.get("natural") or "").strip()

    ordenadas = sorted(fichas, key=lambda f: (_sin_tildes(mostrado(f)), mostrado(f)))
    grupos: dict[str, list] = {}
    for f in ordenadas:
        grupos.setdefault(letra_apellido(mostrado(f)) or "#", []).append(f)

    def fila(f):
        grupo = esc_html(f.get("sigla") or f.get("partido") or "")
        circ = esc_html(nombre_circunscripcion(f.get("circunscripcion") or ""))
        meta = " · ".join(x for x in (grupo, circ) if x)
        return (
            f'<li><a href="{esc_attr(prefijo + f["slug"])}.html" title="{esc_attr(mostrado(f))}">{esc_html(mostrado(f))}</a>'
            + (f'<span class="ref">{meta}</span>' if meta else "")
            + "</li>")

    abecedario = [L for L in "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ" if L in grupos]
    if "#" in grupos:
        abecedario.append("#")
    az = "".join(
        f'<a href="#letra-{esc_attr(L.lower())}">{esc_html(L)}</a>' for L in abecedario)
    bloques = []
    for L in abecedario:
        lis = "".join(fila(f) for f in grupos[L])
        bloques.append(
            f'<div class="dip-letra" id="letra-{esc_attr(L.lower())}">'
            f'<h3 class="dip-letra-t">{esc_html(L)}'
            f'<a class="dip-volver" href="#todos">Volver arriba</a></h3>'
            f'<ul class="dip-lista">{lis}</ul>'
            "</div>")
    n = len(fichas)
    cuerpo = f'<nav class="dip-az" aria-label="Índice por letra">{az}</nav>' + "".join(bloques)
    if not con_cabecera:
        return f'<div id="todos">{cuerpo}</div>'
    return (
        f'<h2 class="rotulo" id="todos">Los {n} diputados</h2>'
        f'<p class="dip-lista-nota">Uno a uno, en orden alfabético de apellido.</p>'
        + cuerpo)


def aviso_legislatura_actual() -> str:
    """Aviso de legislatura según las copias de la proclamación cargadas ahora."""
    procl = legislatura.proclamacion()
    if not any(procl) and AVISO_LEGISLATURA == legislatura.aviso_legislatura(procl=(False, False)):
        return AVISO_LEGISLATURA
    return legislatura.aviso_legislatura(procl=procl)


def plantilla_con_aviso(plantilla: str) -> str:
    """El aviso va bajo la entradilla y antes de la tabla (dl.ficha), igual en
    las fichas de diputado, de grupo y de provincia."""
    return plantilla.replace('<dl class="ficha">', aviso_legislatura_actual() + '<dl class="ficha">', 1)


def frase_grupo(largo: str, gente: list, oficial: str = "") -> str:
    """«Cuántos diputados tiene X»: la cifra del censo y el reparto por
    circunscripción, sacados de las fichas (mismo formato para todos)."""
    cuenta: dict = {}
    for f in gente:
        if f.get("circunscripcion"):
            cuenta[f["circunscripcion"]] = cuenta.get(f["circunscripcion"], 0) + 1
    reparto = " · ".join(f"{esc_html(nombre_circunscripcion(p))} {n}" for p, n in
                         sorted(cuenta.items(), key=lambda x: (-x[1], _sin_tildes(x[0]))))
    n = len(gente)
    # `largo` es el nombre visible del grupo en la ficha («Grupo PSOE»).
    # Nombre oficial (congreso_datos.GRUPOS) una vez, entre paréntesis, salvo
    # que sea el mismo que el visible («Grupo Parlamentario Mixto» ~ «Grupo Mixto»).
    corto = largo[len("Grupo "):] if largo.startswith("Grupo ") else largo
    redundante = oficial.lower() in ("", largo.lower(), f"grupo parlamentario {corto}".lower())
    nombre = esc_html(largo) + ("" if redundante else f" ({esc_html(oficial)})")
    return (f'<p class="frase-grupo">El {nombre} tenía <b>{n}</b> '
            f'{"diputado" if n == 1 else "diputados"} en el Congreso al disolverse la '
            f'{LEGISLATURA_DISUELTA}.' + (f' Por circunscripción: {reparto}.' if reparto else "") + '</p>')


_RE_FECHA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_FECHA_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def fecha_iso_flex(fecha: str) -> str:
    """«2026-09-30», «30/9/2026» o «08/08/2023» a ISO. Vacío si no se entiende."""
    fecha = (fecha or "").strip()
    if _RE_FECHA_ISO.fullmatch(fecha):
        return fecha
    m = _RE_FECHA_DMY.fullmatch(fecha)
    if not m:
        return ""
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def lastmod_diputado(ficha: dict, resumen_preguntas: dict | None = None) -> str:
    """Lastmod del sitemap: última votación, pregunta o intervención.

    Si el diputado no tiene actividad, la fecha de alta en la legislatura.
    Nunca la del barrido de datos del Congreso.
    """
    fechas: list[str] = []
    for v in ficha.get("ultimos_votos") or []:
        fechas.append(fecha_iso_flex((v or {}).get("fecha") or ""))
    for i in ficha.get("ultimas_intervenciones") or []:
        fechas.append(fecha_iso_flex((i or {}).get("fecha") or ""))
    resumen = (resumen_preguntas or {}).get(ficha.get("clave") or "") or {}
    for _exp, dato in resumen.get("ultimas") or []:
        if not isinstance(dato, dict):
            continue
        # La actividad del diputado es presentar la pregunta (p / pr).
        fechas.append(fecha_iso_flex(dato.get("p") or ""))
        fechas.append(fecha_iso_flex(dato.get("pr") or ""))
    activas = [x for x in fechas if x]
    if activas:
        return max(activas)
    return fecha_iso_flex(ficha.get("alta") or "")


def lastmod_listado_diputados(fichas, resumen_preguntas=None) -> str:
    """Para /diputados/, /diputados/todos/ y los índices de grupo (y provincia): el máximo de sus fichas."""
    fechas = [lastmod_diputado(f, resumen_preguntas) for f in (fichas or [])]
    return max((x for x in fechas if x), default="")


def _reparto_provincia(gente: list, prov: str) -> str:
    try:
        import elecciones as el
        return el.reparto_html(gente, nombre_circunscripcion(prov), nombre_grupo)
    except Exception as exc:                                  # noqa: BLE001
        log(f"reparto de {prov}: no disponible ({exc})")
        return ""


FAQ_ELECCIONES: dict = {}   # {circunscripción: HTML de las preguntas frecuentes}, lo llena _bloques_elecciones


def plantilla_ficha_provincia(plantilla: str, ps: str, con_bloque: bool, og_elecciones: dict) -> str:
    """Plantilla de /diputados/provincia-<ps>.html. Con bloque 29-N, el pie
    precisa que ese bloque no usa IA (informe 30) y, tanda E5, og:image,
    twitter:image y og:image:alt pasan a la imagen de la provincia."""
    if not con_bloque:
        return plantilla
    import elecciones as el
    plantilla_p = plantilla.replace(el.LEMA_IA, el.LEMA_FICHA)
    og = og_elecciones.get(ps)
    if og:
        plantilla_p = el.og_plantilla(plantilla_p, SITE_URL, ps, og["alt"])
    return plantilla_p


def _og_elecciones() -> dict:
    """Tanda E5: {slug: textos de la imagen para redes} de cada circunscripción."""
    try:
        import elecciones as el
        datos = el.cargar()
        return el.textos_og(datos, nombre_circunscripcion, _slug_txt) if datos else {}
    except Exception as exc:                                  # noqa: BLE001
        log(f"elecciones: imágenes para redes no disponibles ({exc})")
        return {}


def _bloques_elecciones(fichas: list) -> dict:
    """Tanda E2: {circunscripción del Congreso: HTML del bloque «Elecciones 29-N»}.
    Lee curated/elecciones_2026.json (copia fija del BOE, sin red). Si falta o
    falla, las fichas salen sin bloque y se anota."""
    try:
        import elecciones as el
        datos = el.cargar()
        if not datos:
            log("elecciones: no hay curated/elecciones_2026.json; fichas sin bloque 29-N")
            return {}
        sal = el.cruzar_salientes(datos, fichas)
        fuera: dict = {}
        for circ_rd, xs in sal.items():
            for x in xs:
                origen = x["ficha"].get("circunscripcion") or ""
                if origen and origen != el.circ_congreso(circ_rd):
                    fuera.setdefault(origen, []).append(
                        {**x, "circ_nombre": nombre_circunscripcion(el.circ_congreso(circ_rd))})
        out = {}
        for c in datos["circunscripciones"]:
            cc = el.circ_congreso(c["circunscripcion"])
            out[cc] = el.bloque_ficha(datos, c["circunscripcion"], sal.get(c["circunscripcion"], []),
                                      nombre_circunscripcion(cc), _slug_txt(cc), fuera.get(cc, []))
            # Tanda E3: preguntas frecuentes deterministas (BOE y Congreso).
            gente = [f for f in fichas if f.get("circunscripcion") == cc]
            FAQ_ELECCIONES[cc] = el.faq_html(el.faq_provincia(
                datos, c["circunscripcion"], nombre_circunscripcion(cc), _slug_txt(cc), gente,
                sal.get(c["circunscripcion"], []), nombre_grupo, nombre_circunscripcion))
        return out
    except Exception as exc:                                  # noqa: BLE001
        log(f"elecciones: bloque 29-N no disponible ({exc})")
        return {}


def _resultados_29n() -> dict | None:
    """Copia fija de la proclamación de la JEC (resultados_29n.py), o None si no
    existe: entonces no se pinta el bloque «Resultados oficiales»."""
    try:
        import resultados_29n as rs
        datos = rs.cargar()
    except Exception as exc:                                  # noqa: BLE001
        log(f"resultados 29-N: no disponibles ({exc})")
        return None
    if datos:
        log(f"resultados 29-N: {len(datos['circunscripciones'])} circunscripciones ({datos['fuente']['id']})")
    return datos


def renderizar_elecciones(fichas: list) -> list:
    """/elecciones/2026/: hub y una página por circunscripción con las
    candidaturas al Congreso del 29-N (tanda E2). Sin red: curated/."""
    if not TEMPLATE_NORMA.exists():
        return []
    import elecciones as el
    datos = el.cargar()
    if not datos:
        log("elecciones/: falta curated/elecciones_2026.json; no se genera")
        return []
    ELECCIONES_DIR.mkdir(parents=True, exist_ok=True)
    salidas = el.generar_paginas({
        # Dos niveles por debajo de la raíz: los «../» de la plantilla suben uno más.
        "pagina_suelta": _pagina_suelta,
        "plantilla": (TEMPLATE_NORMA.read_text(encoding="utf-8")
                      .replace('href="../', 'href="../../').replace('src="../', 'src="../../')),
        "site_url": SITE_URL, "carpeta": ELECCIONES_DIR, "jsonld_script": jsonld_script,
        "nombre": nombre_circunscripcion, "slug": _slug_txt,
        "resultados": _resultados_29n(),
        # «Tus senadores ↓» junto a «Resultados oficiales ↓»: lleva a la ficha de provincia.
        "senadores": _senadores_29n(),
    }, datos, fichas)
    escribir_si_cambia(ELECCIONES_DIR.parent / "index.html", el.redireccion_html(SITE_URL))
    log(f"elecciones/2026/: {len(salidas)} páginas (y /elecciones/ redirige al hub)")
    return salidas


def _senadores_29n() -> dict | None:
    """Copia fija de los senadores electos (senadores.py), o None si no existe:
    entonces ninguna ficha de provincia lleva «Tus senadores»."""
    try:
        import senadores as sn
        datos = sn.cargar()
    except Exception as exc:                                  # noqa: BLE001
        log(f"senadores 29-N: no disponibles ({exc})")
        return None
    if datos:
        log(f"senadores 29-N: {len(datos['provincias'])} provincias ({datos['fuente']['id']})")
    return datos


def _prov_rd_senadores(datos: dict | None, prov: str) -> str:
    """Nombre del real decreto de convocatoria que corresponde a `prov`
    (nombre del Congreso) en la copia de senadores, o vacío."""
    if not datos:
        return ""
    import elecciones as el
    rd = [c for c in datos.get("provincias") or {} if el.circ_congreso(c) == prov]
    return rd[0] if len(rd) == 1 else ""


def _bloque_senadores(datos: dict | None, prov: str) -> str:
    """«Tus senadores» de la ficha de provincia. `prov` es el nombre del
    Congreso; la copia usa el del real decreto de convocatoria."""
    import senadores as sn
    rd = _prov_rd_senadores(datos, prov)
    return sn.bloque_html(datos, rd, nombre_circunscripcion(prov)) if rd else ""


def _salto_senadores(datos: dict | None, prov: str) -> str:
    """«Tus senadores ↓» arriba de la ficha (informe 52), solo si hay bloque."""
    import senadores as sn
    return sn.salto_html(datos, _prov_rd_senadores(datos, prov))


def plantilla_con_salto_senadores(plantilla: str, salto: str, aviso: str | None = None) -> str:
    """El salto va tras la entradilla, antes del aviso de legislatura disuelta,
    para que a 375×812 se vea en el primer pantallazo. Ni title ni H1 cambian."""
    if not salto:
        return plantilla
    aviso = AVISO_LEGISLATURA if aviso is None else aviso
    return plantilla.replace(aviso, salto + aviso, 1)


def _comparativa_ficha(datos: dict | None, prov: str, xv: dict | None, fecha: str = "") -> str:
    """Comparativa XV vs XVI en /diputados/provincia-*.html, tras el reparto de
    la XV. Vacía sin proclamación o si la provincia no está en ella."""
    if not datos or not xv:
        return ""
    import elecciones as el
    import comparativa_xv_xvi as cmp
    rd = [c for c in datos.get("circunscripciones") or {} if el.circ_congreso(c) == prov]
    if len(rd) != 1:
        return ""
    return cmp.provincia_html(datos, rd[0], nombre_circunscripcion(prov), xv, fecha)


def renderizar_diputados(fichas: list) -> list:
    """La sección de parlamentarios: hemiciclo, filtros y una ficha por persona.

    Los filtros son páginas de verdad —una por grupo y una por provincia— y no
    un desplegable de JavaScript. Cuesta lo mismo generarlas y la diferencia es
    que existen: se pueden enlazar, compartir e indexar. Un buscador ve sesenta
    listados en vez de una página con un menú que no sabe abrir."""
    if not (fichas and TEMPLATE_NORMA.exists()):
        return []
    try:
        import congreso_datos as cd
    except Exception:                                          # noqa: BLE001
        return []
    plantilla_base = TEMPLATE_NORMA.read_text(encoding="utf-8")
    aviso_leg = aviso_legislatura_actual()
    plantilla = plantilla_con_aviso(plantilla_base)
    hoy = dt.date.today().isoformat()
    salidas = []

    # Preguntas escritas de cada diputado, para su sección #preguntas.
    try:
        import preguntas as pq
        resumen_preguntas = pq.resumen_diputados(pq.cargar_escritas())
    except Exception as exc:                                  # noqa: BLE001
        log(f"  preguntas escritas no disponibles para las fichas ({exc})")
        pq, resumen_preguntas = None, {}

    # --- ficha individual -------------------------------------------------
    for f in fichas:
        url = f"{SITE_URL}diputados/{f['slug']}.html"
        organos = "".join(
            f"<dt>{esc_html(o)}</dt><dd>{n}</dd>"
            for o, n in sorted(f["organos"].items(), key=lambda x: -x[1])[:5])
        ficha = (
            f'<dt>Grupo</dt><dd>{esc_html(nombre_grupo(f["grupo"]) or "—")}</dd>'
            f'<dt>Partido</dt><dd>{esc_html(f["partido"] or "—")}</dd>'
            f'<dt>Circunscripción</dt><dd>{esc_html(nombre_circunscripcion(f["circunscripcion"]) or "—")}</dd>'
            f'<dt>Escaño desde</dt><dd>{esc_html(f["alta"] or "—")}</dd>'
            f'<dt>Intervenciones</dt><dd>{f["intervenciones"]}</dd>' + organos)

        metricas = []
        if f.get("sesiones_totales"):
            metricas.append(_barra(f.get("sesiones_asistidas", 0),
                                   f["sesiones_totales"], "Asistencia a sesiones"))
        if f["votaciones"]:
            metricas.append(_barra(f["emitidos"], f["votaciones"], "Votos emitidos"))
            metricas.append(_barra(f["si"], f["votaciones"], "A favor"))
            metricas.append(_barra(f["no"], f["votaciones"], "En contra"))
            if f["disidencias"]:
                metricas.append(_barra(f["disidencias"], f["votaciones"],
                                       "Votos distintos a su grupo"))

        cuerpo = []
        if metricas:
            cuerpo.append('<h2 class="rotulo">Su actividad en cifras</h2>'
                          '<div class="metricas">' + "".join(metricas) + "</div>")
        if f["ultimos_votos"]:
            etiqueta = {"si": "Sí", "no": "No", "abstencion": "Abstención", "no_vota": "No vota"}
            clase = {"si": "si", "no": "no", "abstencion": "abs", "no_vota": "nv"}
            cuerpo.append('<h2 class="rotulo" id="votos">Cómo ha votado</h2>'
                          '<p class="vt-leyenda-dip">Sus últimas votaciones en el Pleno, de la más '
                          'reciente a la más antigua. En rojo, cuando votó distinto que su grupo.</p>'
                          '<ul class="votos-dip">')
            for v in f["ultimos_votos"]:
                distinto = not v.get("con_su_grupo", True)
                asunto = esc_html(v.get("asunto") or "Votación")
                # Fragmento, no query: «#d=slug» no crea una URL rastreable nueva
                # (Search Console contaba cientos de «alternativas con canónica»);
                # votaciones.js lo lee y marca el voto del diputado.
                destino = (v.get("enlace") + "#d=" + f["slug"]) if v.get("enlace") else ""
                enlace = (f'<a href="../votaciones/{esc_attr(destino)}">{asunto}</a>'
                          if destino else asunto)
                que = (f'<span class="vd-que">{esc_html(v["que"])}</span>'
                       if v.get("que") and v.get("que") != v.get("asunto") else "")
                grupo = (f'<span class="vd-grupo">Su grupo votó '
                         f'{etiqueta.get(v.get("grupo_voto"), "").lower()}</span>'
                         if distinto and v.get("grupo_voto") else "")
                fecha = v.get("fecha", "")
                fecha_txt = (f"{fecha[8:10]}/{fecha[5:7]}/{fecha[0:4]}"
                             if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha) else fecha)
                cuerpo.append(
                    f'<li class="{"vd-distinto" if distinto else ""}">'
                    f'<span class="vd-voto vv-{clase.get(v["voto"], "nv")}">'
                    f'{etiqueta.get(v["voto"], v["voto"])}</span>'
                    f'<span class="vd-txt">{enlace}{que}{grupo}</span>'
                    f'<span class="vd-fecha">{esc_html(fecha_txt)}</span></li>')
            cuerpo.append("</ul>")
        if f["ultimas_intervenciones"]:
            cuerpo.append('<h2 class="rotulo">Últimas intervenciones</h2><ul class="indice">')
            for i in f["ultimas_intervenciones"]:
                # A la ficha oficial de la iniciativa (por expediente): el
                # enlace de vídeo de app.congreso.es acaba siempre en la
                # portada genérica del Archivo audiovisual.
                enlace = (f'<a href="{esc_attr(cd.ficha_iniciativa_url(i["exp"]))}" rel="noopener" '
                          f'target="_blank">{esc_html(i["asunto"] or "Intervención")}</a>'
                          if i.get("exp") else esc_html(i["asunto"] or "Intervención"))
                cuerpo.append(f'<li>{enlace}<span class="ref">'
                              f'{esc_html(i["fecha"])} · {esc_html(i["organo"])}'
                              + (f' · {esc_html(i["fase"])}' if i.get("fase") else "")
                              + '</span></li>')
            cuerpo.append("</ul>")
        seccion_preguntas = pq.seccion_diputado(resumen_preguntas.get(f.get("clave")),
                                                esc_html, fmt_date_es) if pq else ""
        if seccion_preguntas:
            cuerpo.append(seccion_preguntas)
        if not cuerpo:
            cuerpo = ["<p>Todavía no hay actividad registrada de este diputado en las "
                      "series que publicamos.</p>"]

        gslug = cd.GRUPO_SLUG.get(f["grupo"], "")
        rel = []
        if gslug:
            rel.append(f'<a class="srclink" href="grupo-{esc_attr(gslug)}.html">'
                       f'Todo el {esc_html(nombre_grupo(f["grupo"]))}</a>')
        if f["circunscripcion"]:
            ps_dip = _slug_txt(f["circunscripcion"])
            rel.append(f'<a class="srclink" href="provincia-{esc_attr(ps_dip)}.html">'
                       f'Diputados por {esc_html(nombre_circunscripcion(f["circunscripcion"]))}</a>')
            rel.append(f'<a class="srclink" href="../provincias/{esc_attr(ps_dip)}.html">'
                       f'Todo sobre {esc_html(nombre_provincia(ps_dip, f["circunscripcion"]))}</a>')
        rel.append(f'<a class="srclink" href="todos/">Los {len(fichas)} diputados, uno a uno</a>')

        _pagina_suelta(plantilla, DIPUTADOS_DIR, f"{f['slug']}.html", {
            "TITLE": esc_html(f"{f['natural']} — cómo vota y qué hace | La Tercera Cámara"),
            "META_DESC": esc_attr(
                f"{f['natural']} ({f['sigla'] or f['partido']}, {nombre_circunscripcion(f['circunscripcion'])}): "
                f"{f['intervenciones']} intervenciones y {f['votaciones']} votaciones "
                f"registradas, con enlace a la fuente oficial."),
            "CANONICAL": url,
            "JSONLD": jsonld_script([
                {"@type": "ProfilePage", "url": url, "inLanguage": "es-ES",
                 "dateModified": hoy,
                 "mainEntity": {"@type": "Person", "name": f["natural"], "url": url,
                                "jobTitle": "Diputado del Congreso de los Diputados",
                                "affiliation": {"@type": "Organization",
                                                "name": f["grupo"] or f["partido"]},
                                "workLocation": nombre_circunscripcion(f["circunscripcion"])}},
                {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Portada", "item": SITE_URL},
                    {"@type": "ListItem", "position": 2, "name": "Parlamentarios",
                     "item": f"{SITE_URL}diputados/"},
                    {"@type": "ListItem", "position": 3, "name": f["natural"], "item": url}]}]),
            "EDITION_DATE": esc_html(fmt_date_es(hoy)),
            "MIGA": (f'<a href="../">Portada</a> › <a href="./">Parlamentarios</a> › '
                     f'<span aria-current="page">{esc_html(f["natural"])}</span>'),
            "KICKER": esc_html(nombre_grupo(f["grupo"]) or f["partido"] or "Congreso"),
            "HEADLINE": esc_html(f["natural"]),
            "STANDFIRST": esc_html(
                f"Diputado por {nombre_circunscripcion(f['circunscripcion'])} en la {LEGISLATURA_DISUELTA}, con lo que "
                f"consta de su actividad en las publicaciones oficiales del Congreso."),
            "FICHA": ficha,
            "CUERPO": "".join(cuerpo),
            "FUENTE": ("Fuente: datos abiertos del Congreso de los Diputados. Recuentos de "
                       "actos públicos; ninguna cifra es una valoración."),
            "RELACIONADAS": ("<li>" + " ".join(rel) + "</li>") if rel else "",
            "RELACIONADAS_HIDDEN": "" if rel else "hidden",
        })
        salidas.append({"url": url, "lastmod": lastmod_diputado(f, resumen_preguntas)})

    # --- una página por grupo --------------------------------------------
    por_grupo = {}
    for f in fichas:
        por_grupo.setdefault(f["grupo"] or "Sin grupo", []).append(f)
    for largo, corto, slug, _color in cd.GRUPOS:
        gente = por_grupo.get(largo)
        if not gente:
            continue
        url = f"{SITE_URL}diputados/grupo-{slug}.html"
        salidas.append(_pagina_listado(
            plantilla, DIPUTADOS_DIR, f"grupo-{slug}.html",
            # Prueba de títulos (docs/pruebas-titulos.md, desde el 2026-11-02).
            f"Grupo {corto} en el Congreso: sus {len(gente)} diputados | La Tercera Cámara",
            f"Grupo {corto} en el Congreso",
            f"Diputados del Grupo {corto} en la {LEGISLATURA_DISUELTA}, con su actividad y sus votos.",
            gente, url,
            f'<a href="../">Portada</a> › <a href="./">Parlamentarios</a> › '
            f'<span aria-current="page">{esc_html(corto)}</span>',
            "Grupo parlamentario",
            f"<dt>Diputados</dt><dd>{len(gente)}</dd><dt>Grupo</dt><dd>Grupo {esc_html(corto)}</dd>",
            cuerpo_extra=frase_grupo(f"Grupo {corto}", gente, largo),
            # Description byte a byte como en main (prueba de títulos): solo cambia lo visible.
            meta_desc=(f"Ficha de cada uno de los {len(gente)} diputados del {largo}: sus "
                       f"intervenciones y sus votos en el Pleno."),
            lastmod=lastmod_listado_diputados(gente, resumen_preguntas)))

    # --- una página por provincia ----------------------------------------
    por_prov = {}
    for f in fichas:
        if f["circunscripcion"]:
            por_prov.setdefault(f["circunscripcion"], []).append(f)
    bloque_elecciones = _bloques_elecciones(fichas)
    escanos_circ = _escanos_elecciones()
    og_elecciones = _og_elecciones()
    # «¿Quién votó qué en tu provincia?»: copia fija curated/votos_rdl.json.
    import votos_rdl as vr
    datos_rdl = vr.cargar()
    if not datos_rdl:
        log("votos_rdl: no hay curated/votos_rdl.json; fichas de provincia sin «¿Quién votó qué?»")
    # «Tus senadores»: copia fija curated/senadores_29n.json (proclamación de la JEC).
    datos_sen = _senadores_29n()
    datos_res = _resultados_29n()
    xv_cmp = None
    fecha_cmp = ""
    if datos_res:
        import comparativa_xv_xvi as cmp
        xv_cmp = cmp.cargar_xv()
        fecha_cmp = cmp.fecha_xv()
    for prov, gente in sorted(por_prov.items()):
        ps = _slug_txt(prov)
        url = f"{SITE_URL}diputados/provincia-{ps}.html"
        nombre_p = nombre_circunscripcion(prov)
        h1_p = f"Diputados por {nombre_p}"
        if ps in PRUEBA_TITULOS_DIP:
            cortos = {largo: corto for largo, corto, _s, _c in cd.GRUPOS}
            cuenta = {}
            for f in gente:
                g = cortos.get(f["grupo"], f["grupo"] or "sin grupo")
                cuenta[g] = cuenta.get(g, 0) + 1
            reparto = sorted(((k, g) for g, k in cuenta.items()), key=lambda x: (-x[0], x[1]))
            # La prueba #75 conserva solo su H1; title y description son comunes a las 52.
            _t, _d, h1_p = textos_prueba_dip(nombre_p, reparto)
        titulo_p, desc_p = meta_provincia(prov, gente, escanos_circ)
        # Con bloque electoral, el pie precisa que ese bloque no usa IA (informe 30).
        plantilla_p = plantilla_ficha_provincia(plantilla, ps, bool(bloque_elecciones.get(prov)),
                                                og_elecciones)
        plantilla_p = plantilla_con_salto_senadores(plantilla_p, _salto_senadores(datos_sen, prov), aviso_leg)
        # PR B: aviso común breve en las fichas de provincia.
        breve = aviso_provincia_breve(aviso_leg)
        if breve != aviso_leg:
            plantilla_p = plantilla_p.replace(aviso_leg, breve, 1)
        salidas.append(_pagina_listado(
            plantilla_p, DIPUTADOS_DIR, f"provincia-{ps}.html",
            titulo_p,
            h1_p,
            # Singular con un solo escaño (Ceuta, Melilla): «Los 1 diputados» no.
            (f"El diputado por {nombre_p} en la {LEGISLATURA_DISUELTA}, con su actividad y sus votos."
             if len(gente) == 1 else
             f"Los {len(gente)} diputados por {nombre_p} en la {LEGISLATURA_DISUELTA}, "
             f"con su actividad y sus votos."),
            gente, url,
            f'<a href="../">Portada</a> › <a href="./">Parlamentarios</a> › '
            f'<span aria-current="page">{esc_html(nombre_p)}</span>',
            "Circunscripción",
            f"<dt>Diputados</dt><dd>{len(gente)}</dd>"
            f"<dt>Circunscripción</dt><dd>{esc_html(nombre_p)}</dd>",
            # Tanda E3: reparto por formación y preguntas frecuentes, tras el bloque 29-N.
            # PR B (B2): qué se pregunta y qué publica el BOE, tras el reparto.
            cuerpo_extra=_bloque_propio_provincia(prov, ps, gente, escanos_circ)
            + bloque_elecciones.get(prov, "") + _reparto_provincia(gente, prov)
            + _comparativa_ficha(datos_res, prov, xv_cmp, fecha_cmp) + _resumen_provincia(prov)
            + FAQ_ELECCIONES.get(prov, "")
            + vr.bloque_html(datos_rdl, gente, nombre_circunscripcion(prov), prov)
            + _bloque_senadores(datos_sen, prov)
            + (f'<p class="destacado"><a class="destacado-a" href="../provincias/{esc_attr(ps)}.html">'
                          f'Todo sobre {esc_html(nombre_provincia(ps, prov))}: qué se pregunta, qué se '
                          f'tramita, cómo votan y qué publica el BOE&nbsp;→</a></p>'),
            # Description desacoplada de la entradilla: el texto de main (prueba de #75).
            meta_desc=desc_p,
            lastmod=lastmod_listado_diputados(gente, resumen_preguntas),
            # Tanda E4: ItemList con los diputados de la ficha, en el orden de la página.
            jsonld_extra=_lista_diputados_jsonld(prov, gente)))

    # --- índice con hemiciclo --------------------------------------------
    conteo = {g: len(v) for g, v in por_grupo.items()}
    orden = cd.orden_hemiciclo(fichas)
    dp = cd.diputacion_permanente(CONGRESO_ESTADO)
    hemi = cd.hemiciclo_svg(orden, resaltar=dp)
    # La portada lo reutiliza tal cual: dibujarlo dos veces sería tener dos
    # geometrías que se separan en cuanto se toque una.
    DATOS_DIR.mkdir(exist_ok=True)
    escribir_si_cambia(DATOS_DIR / "hemiciclo.svg", hemi)
    _datos_parlamento(orden, cd)
    leyenda = "".join(
        f'<li><a href="grupo-{slug}.html"><i style="background:{color}"></i>'
        f'<span>{esc_html(corto)}</span><b>{conteo.get(largo, 0)}</b></a></li>'
        for largo, corto, slug, color in cd.GRUPOS if conteo.get(largo))
    provincias = "".join(
        f'<li><a href="provincia-{_slug_txt(p)}.html">{esc_html(nombre_circunscripcion(p))}'
        f'<span class="ref">{len(v)}</span></a></li>'
        for p, v in sorted(por_prov.items()))
    activos = sorted(fichas, key=lambda f: -f["intervenciones"])[:15]
    grupos_lista = "".join(
        f'<li><a href="grupo-{slug}.html">{esc_html(largo)}'
        f'<span class="ref">{conteo.get(largo, 0)}</span></a></li>'
        for largo, corto, slug, color in cd.GRUPOS if conteo.get(largo))

    try:
        ultimas_vt = (DATOS_DIR / "ultimas-votaciones.html").read_text(encoding="utf-8")
    except Exception:                                         # noqa: BLE001
        ultimas_vt = ""
    # El SVG y la leyenda ya van servidos; el <div> de la app y el script solo
    # añaden la capa interactiva encima. Si el script no carga, lo de debajo
    # sigue siendo una página completa.
    cuerpo = (
        nota_diputacion_permanente(fichas, dp) +
        f'<div class="hemi-caja">{hemi}<ul class="leyenda-grupos">{leyenda}</ul></div>'
        f'<div id="hemiciclo-app" data-src="../datos/parlamento.json"></div>'
        f'<p class="hemi-nota">Pasa el ratón por cualquier escaño para ver quién lo ocupa. '
        f'Dentro de cada grupo el orden es alfabético: el Congreso no publica el plano '
        f'de asientos, así que ninguna silla del dibujo es la de nadie en concreto.</p>'
        + (f'<h2 class="rotulo" id="votaciones">Lo último que se ha votado</h2>{ultimas_vt}'
           if ultimas_vt else "") +
        f'<h2 class="rotulo" id="activos">Los que más intervienen</h2>'
        f'<ul class="rejilla-dip">{"".join(_tarjeta_diputado(f) for f in activos)}</ul>'
        f'<h2 class="rotulo" id="grupos">Por grupo parlamentario</h2>'
        f'<ul class="provincias">{grupos_lista}</ul>'
        f'<h2 class="rotulo" id="circunscripciones">Por circunscripción</h2>'
        f'<ul class="provincias">{provincias}</ul>'
        + f'<script src="../assets/parlamento.js" defer></script>')
    url = f"{SITE_URL}diputados/"
    # SOLO en el índice: el aviso de legislatura y el único acceso a
    # /investidura/ van bajo la entradilla, antes del buscador y de la tabla
    # (fichas de provincia y grupo intactas: prueba #75).
    plantilla_indice = plantilla.replace(
        aviso_leg, aviso_leg + legislatura.ENLACE_INVESTIDURA
        + buscador_diputados(fichas, por_prov), 1)
    # Los mismos grupos que dibujan el hemiciclo y su leyenda; «Sin grupo» no
    # es un grupo parlamentario.
    grupos_archivo = sum(1 for largo, _c, _s, _col in cd.GRUPOS if conteo.get(largo))
    _pagina_suelta(plantilla_indice, DIPUTADOS_DIR, "index.html", {
        "TITLE": "Así vota y así trabaja cada diputado | La Tercera Cámara",
        "META_DESC": esc_attr("Los 350 diputados del Congreso, uno a uno: intervenciones, "
                              "votaciones, asistencia y votos distintos a los de su grupo, "
                              "con enlace a la publicación oficial."),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{"@type": "CollectionPage", "name": "Parlamentarios",
                                  "url": url, "inLanguage": "es-ES", "dateModified": hoy}]),
        "EDITION_DATE": esc_html(fmt_date_es(hoy)),
        "MIGA": '<a href="../">Portada</a> › <span aria-current="page">Parlamentarios</span>',
        "KICKER": "Seguimiento",
        "HEADLINE": "Así vota y así trabaja cada diputado",
        "STANDFIRST": ("Cuántas veces interviene, cómo vota, a cuántas sesiones asiste y "
                       "cuántas veces se aparta de su grupo. Recuentos sobre las "
                       "publicaciones oficiales del Congreso, sin adjetivos."),
        "FICHA": f"<dt>Diputados con ficha</dt><dd>{len(fichas)}</dd>"
                 f"<dt>Grupos</dt><dd>{grupos_archivo} (archivo {esc_html(cd.LEG_NOMBRE)})</dd>"
                 f"<dt>Circunscripciones</dt><dd>{len(por_prov)}</dd>"
                 f"<dt>Actualizado</dt><dd>{esc_html(fmt_date_es(hoy))}</dd>",
        "CUERPO": cuerpo,
        "FUENTE": ("Fuente: datos abiertos del Congreso de los Diputados. Las cifras de "
                   "votación se acumulan desde que empezamos a registrarlas; las de "
                   "intervenciones cubren toda la legislatura."),
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    lastmod_lista = lastmod_listado_diputados(fichas, resumen_preguntas)
    salidas.append({"url": url, "lastmod": lastmod_lista})

    # /diputados/todos/: el listado completo, indexable, con lastmod = máximo de las fichas.
    # Página nueva: no toca title, description, canonical ni robots de /diputados/ (prueba #75).
    n = len(fichas)
    url_todos = f"{SITE_URL}diputados/todos/"
    plantilla_todos = (plantilla.replace('href="../', 'href="../../')
                                 .replace('src="../', 'src="../../'))
    _pagina_suelta(plantilla_todos, DIPUTADOS_DIR / "todos", "index.html", {
        "TITLE": f"Los {n} diputados, uno a uno | La Tercera Cámara",
        "META_DESC": esc_attr(
            f"Los {n} diputados del Congreso, en orden alfabético de apellido, "
            f"con su grupo y circunscripción, y enlace a cada ficha."),
        "CANONICAL": url_todos,
        "JSONLD": jsonld_script([
            {"@type": "CollectionPage", "name": f"Los {n} diputados, uno a uno",
             "url": url_todos, "inLanguage": "es-ES", "dateModified": lastmod_lista or hoy},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Portada", "item": SITE_URL},
                {"@type": "ListItem", "position": 2, "name": "Parlamentarios",
                 "item": f"{SITE_URL}diputados/"},
                {"@type": "ListItem", "position": 3, "name": f"Los {n} diputados",
                 "item": url_todos}]}]),
        "EDITION_DATE": esc_html(fmt_date_es(hoy)),
        "MIGA": ('<a href="../../">Portada</a> › <a href="../">Parlamentarios</a> › '
                 f'<span aria-current="page">Los {n} diputados</span>'),
        "KICKER": "Parlamentarios",
        "HEADLINE": f"Los {n} diputados, uno a uno",
        "STANDFIRST": ("Uno a uno, en orden alfabético de apellido. Cada nombre abre su ficha, "
                       "con lo que consta de su actividad en el Congreso."),
        "FICHA": (f"<dt>Diputados</dt><dd>{n}</dd>"
                  f"<dt>Grupos</dt><dd>{len(conteo)}</dd>"
                  f"<dt>Circunscripciones</dt><dd>{len(por_prov)}</dd>"),
        "CUERPO": lista_completa_diputados(fichas, prefijo="../", con_cabecera=False),
        "FUENTE": ("Fuente: datos abiertos del Congreso de los Diputados. Las cifras de "
                   "votación se acumulan desde que empezamos a registrarlas; las de "
                   "intervenciones cubren toda la legislatura."),
        "RELACIONADAS": '<li><a class="srclink" href="../">El hemiciclo y el buscador de diputados</a></li>',
        "RELACIONADAS_HIDDEN": "",
    })
    salidas.append({"url": url_todos, "lastmod": lastmod_lista})
    log(f"diputados/: {len(fichas)} fichas, {len(conteo)} grupos, {len(por_prov)} provincias")
    return salidas


def _entrada_indice(titulo, sub, url, clase, fecha="", extra="", largo=90, ia=False):
    """Una fila del índice del buscador. Campos de una letra porque esto viaja
    por la red entero: con quinientas normas, cada nombre de campo largo son
    kilobytes que el lector paga sin ver nada a cambio. `ia` marca titulares
    de Gemini para la etiqueta corta en resultados y en «Lo más reciente»."""
    def cortar(t, n):
        t = " ".join((t or "").split())
        if len(t) <= n:
            return t
        corte = t[:n].rsplit(" ", 1)[0]
        return (corte or t[:n]).rstrip(" ,;:") + "…"
    e = {"t": cortar(titulo, 140), "s": cortar(sub, 120),
         "u": url, "k": clase, "d": fecha, "x": " ".join((extra or "").split())[:largo]}
    if ia:
        e["ia"] = 1
    return e


INDICE_PRINCIPALES = ("norma", "iniciativa", "diputado", "provincia")   # lo primero que se carga
INDICE_MAX_BYTES = 1_000_000


def escribir_indice(items: list, hoy: str) -> dict:
    """El índice partido: un datos/indice-<tipo>.json por tipo (por año si pasa
    de 1 MB, y por mes o quincena si aun así no cabe) y un datos/indice.json ligero que solo los lista, con cuántas
    entradas y cuántos bytes tiene cada uno. Así el navegador trae primero lo
    que más se busca y el resto detrás, y ningún fichero crece sin límite."""
    def volcar(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    DATOS_DIR.mkdir(exist_ok=True)
    por_tipo: dict = {}
    for e in items:
        por_tipo.setdefault(e["k"], []).append(e)
    tipos, escritos = [], set()
    for k in sorted(por_tipo, key=lambda k: (k not in INDICE_PRINCIPALES, k)):
        filas = por_tipo[k]
        partes = {f"indice-{k}.json": filas}
        # Por año si no cabe en uno; y si un año tampoco cabe, ese año por meses.
        if len(volcar({"k": k, "items": filas}).encode()) > INDICE_MAX_BYTES:
            partes = {}
            for e in filas:
                partes.setdefault(f"indice-{k}-{(e.get('d') or '')[:4] or 'sin-fecha'}.json", []).append(e)
            for nombre in list(partes):
                if len(volcar({"k": k, "items": partes[nombre]}).encode()) > INDICE_MAX_BYTES:
                    for e in partes.pop(nombre):
                        mes = (e.get("d") or "")[5:7]
                        partes.setdefault(nombre[:-5] + (f"-{mes}" if mes else "") + ".json", []).append(e)
            # Y si un mes tampoco cabe (preguntas de febrero de 2026: 1,2 MB),
            # ese mes por quincenas: -q1 (días 1 a 15) y -q2 (del 16 al final).
            for nombre in list(partes):
                if (re.search(r"-\d{4}-\d{2}\.json$", nombre)
                        and len(volcar({"k": k, "items": partes[nombre]}).encode()) > INDICE_MAX_BYTES):
                    for e in partes.pop(nombre):
                        q = "q1" if (e.get("d") or "")[8:10] <= "15" else "q2"
                        partes.setdefault(f"{nombre[:-5]}-{q}.json", []).append(e)
        ficheros, peso = [], 0
        for nombre, fs in sorted(partes.items()):
            texto = volcar({"k": k, "actualizado": hoy, "n": len(fs), "items": fs})
            if len(texto.encode()) > INDICE_MAX_BYTES:
                log(f"buscar/: {nombre} pasa de 1 MB ({len(texto.encode())} bytes)")
            escribir_si_cambia(DATOS_DIR / nombre, texto)
            escritos.add(nombre)
            ficheros.append(nombre)
            peso += len(texto.encode())
        tipos.append({"k": k, "n": len(filas), "bytes": peso, "ficheros": ficheros})
    # Los ficheros de tipos o años que ya no existen no se quedan colgando.
    for viejo in DATOS_DIR.glob("indice-*.json"):
        if viejo.name not in escritos:
            viejo.unlink()
    manifiesto = {"actualizado": hoy, "n": len(items), "principales": list(INDICE_PRINCIPALES),
                  "tipos": tipos}
    escribir_si_cambia(DATOS_DIR / "indice.json", volcar(manifiesto))
    log("buscar/: índice " + ", ".join(f"{t['k']} {t['n']} ({t['bytes'] // 1024} KB)" for t in tipos))
    DIAG["indice"] = tipos
    return manifiesto


def renderizar_buscador(dias: list, fichas_dip: list) -> list:
    """El metabuscador: una sola caja que busca a la vez en las normas del BOE,
    en los diputados, en las materias, en los plazos y en las ediciones.

    Hasta ahora, para encontrar algo había que saber de antemano en qué sección
    estaba. El índice se genera aquí, en el build, y se resuelve en el navegador:
    no hay servidor que mantener ni consulta que se caiga, y funciona igual de
    rápido con quinientas fichas que con cinco mil."""
    if not TEMPLATE_NORMA.exists():
        return []
    hoy = dt.date.today().isoformat()
    idx: list = []

    # Normas del BOE: lo que más gente busca y con el nombre más raro.
    for day in sorted(dias, key=lambda d: d["id"], reverse=True):
        for s in (day.get("boe", {}) or {}).get("stories") or []:
            ref = ref_norma(s)
            oficial = titulo_oficial_de(s)
            if ref:
                idx.append(_entrada_indice(
                    s.get("headline", ""), primera_mayuscula(oficial),
                    f"normas/{ref}.html", "norma", day["id"],
                    s.get("ref", "") + " " + (s.get("dept") or ""),
                    ia=bool(s.get("redaccion_ia"))))
                idx[-1]["_texto"] = oficial or ""
                if s.get("redaccion_ia") and ref:
                    idx[-1]["r"] = ref
            else:
                idx.append(_entrada_indice(
                    s.get("headline", ""), primera_mayuscula(oficial),
                    f"ediciones/{day['id']}.html", "norma", day["id"],
                    s.get("dept") or "",
                    ia=bool(s.get("redaccion_ia"))))
                if s.get("redaccion_ia") and s.get("ref"):
                    idx[-1]["r"] = s["ref"]
        # Las Cortes no van en «stories» sino en «feed», con otra forma: aquí
        # el subtítulo útil es el standfirst, que ya resume la sesión.
        for it in (day.get("cortes", {}) or {}).get("feed") or []:
            fuente = (it.get("source") or {}).get("label") or ""
            clase = "pregunta" if (it.get("type") or "").startswith("Pregunta") else "cortes"
            idx.append(_entrada_indice(
                it.get("headline", ""), it.get("standfirst", ""),
                f"ediciones/{day['id']}.html", clase, day["id"],
                f'{it.get("chamber", "")} {it.get("type", "")} {fuente}'))

    # Iniciativas legislativas: lo que se tramita, con los términos que más
    # se repiten en su texto para que se encuentre por el nombre popular.
    try:
        import tramitacion as tr
        idx += tr.entradas_buscador(_entrada_indice)
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: iniciativas no indexadas ({exc})")
    # Votaciones del Pleno: el asunto votado, con su página propia.
    try:
        import congreso_datos as cd
        for d in cd.detalle_ordenado(CONGRESO_ESTADO):
            idx.append(_entrada_indice(d.get("a") or d.get("t") or "Votación",
                                       f'{d.get("t") or "Votación"} · {fmt_date_es(d["f"])}',
                                       f"votaciones/{pagina_votacion(d)}", "votacion", d["f"]))
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: votaciones no indexadas ({exc})")

    # Preguntas escritas: no tienen página propia, van a la ficha del Congreso.
    try:
        import congreso_datos as cd
        import preguntas as pq
        for exp, v in (pq.cargar_escritas().get("exp") or {}).items():
            if not v.get("t"):
                continue
            autores = ", ".join(cd.nombre_natural(re.sub(r"<[^>]+>", " ", a)) for a in (v.get("a") or [])[:2])
            estado = f"contestada el {fmt_date_es(v['c'])}" if v.get("c") else "sin contestar"
            idx.append(_entrada_indice(v["t"], f"Pregunta escrita de {autores} · {estado}",
                                       pq.url_ficha(exp), "pregunta", v.get("pr") or "", exp))
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: preguntas escritas no indexadas ({exc})")
    # Las 52 provincias, con sus variantes para que «Gerona» encuentre Girona.
    try:
        import provincias as pv
        idx += pv.entradas_buscador(_entrada_indice)
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: provincias no indexadas ({exc})")
    # Personas y nombramientos del BOE.
    try:
        import nombramientos as nb
        idx += nb.entradas_buscador(_entrada_indice)
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: nombramientos no indexados ({exc})")

    # Diputados: el nombre propio es la consulta más natural que existe.
    for f in fichas_dip or []:
        sigla = f.get("sigla") or f.get("partido") or ""
        idx.append(_entrada_indice(
            f.get("natural", ""),
            f'{sigla} · {f.get("circunscripcion", "")}',
            f'diputados/{f.get("slug", "")}.html', "diputado", "",
            f'{f.get("partido", "")} {f.get("grupo", "")}'))

    # Materias y ediciones, para que la caja cubra también la navegación.
    for slug, etiqueta, claves in MATERIAS:
        idx.append(_entrada_indice(etiqueta, "Materia del BOE",
                                   f"temas/{slug}.html", "tema", "",
                                   " ".join(claves) if isinstance(claves, (list, tuple)) else str(claves)))
    for day in sorted(dias, key=lambda d: d["id"], reverse=True):
        idx.append(_entrada_indice(f'Edición del {fmt_date_es(day["id"])}',
                                   "Todo lo publicado ese día",
                                   f'ediciones/{day["id"]}.html', "edicion", day["id"]))

    # Nombres populares (curated/nombres_populares.json): se añaden al texto
    # buscable de las entradas que contienen las palabras oficiales, para que
    # «Verifactu» encuentre lo que el BOE llama «sistemas informáticos de
    # facturación». «_texto» (el título oficial entero) solo sirve para esto.
    try:
        import nombres
        for e in idx:
            extra = nombres.alias_para(" ".join([e.get("_texto", ""), e["t"], e["s"], e["x"]]))
            if extra:
                e["x"] = (e["x"] + " " + " ".join(extra)).strip()
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: nombres populares no aplicados ({exc})")
    for e in idx:
        e.pop("_texto", None)

    # Deduplicar por URL+titular: una norma citada dos días no es dos resultados.
    vistos, limpio = set(), []
    for e in idx:
        clave = (e["u"], e["t"])
        if clave in vistos:
            continue
        vistos.add(clave)
        limpio.append(e)

    escribir_indice(limpio, hoy)

    # La página. Sin JavaScript sigue siendo útil: lleva los enlaces a las
    # secciones y un formulario que delega en el buscador de Google acotado
    # al sitio. Con JavaScript, la caja resuelve en local y sin salir de aquí.
    por_clase: dict = {}
    for e in limpio:
        por_clase[e["k"]] = por_clase.get(e["k"], 0) + 1
    resumen = "".join(
        f'<dt>{esc_html(ETIQUETA_CLASE.get(k, k))}</dt><dd>{v}</dd>'
        for k, v in sorted(por_clase.items(), key=lambda kv: -kv[1]))
    recientes = "".join(
        f'<li><a href="{esc_attr(e["u"] if e["u"].startswith("http") else "../" + e["u"])}">{esc_html(e["t"])}</a>'
        + (f' {marca_ia_html({"redaccion_ia": True, "ref": e.get("r") or ""})}' if e.get("ia") else "")
        + f'<span class="ref">{esc_html(ETIQUETA_CLASE.get(e["k"], e["k"]))}'
        + (f' · {esc_html(fmt_date_es(e["d"]))}' if e["d"] else "") + '</span></li>'
        for e in limpio[:40])
    url = f"{SITE_URL}buscar/"
    cuerpo = (
        '<div id="buscador-app" data-src="../datos/indice.json"></div>'
        '<noscript><form class="buscador-fallback" action="https://www.google.com/search" '
        'method="get" target="_blank" rel="noopener">'
        '<input type="hidden" name="q" value="site:terceracamara.es">'
        '<label for="qg">Buscar en el sitio</label> '
        '<input id="qg" type="search" name="q" placeholder="Orden INT, subvenciones, Gamarra…">'
        '<button type="submit">Buscar</button></form></noscript>'
        f'<div id="buscar-recientes"><h2 class="rotulo">Lo más reciente</h2>'
        f'<ul class="indice">{recientes}</ul></div>'
        '<script src="../assets/buscar.js" defer></script>')
    _pagina_suelta(TEMPLATE_NORMA.read_text(encoding="utf-8"), BUSCAR_DIR, "index.html", {
        "TITLE": "Buscador: normas del BOE, diputados, materias y plazos | La Tercera Cámara",
        "META_DESC": esc_attr("Busca de una vez en las normas del BOE, en los 350 diputados, "
                              "en las materias y en los plazos abiertos. Sin registro."),
        "CANONICAL": url,
        "JSONLD": jsonld_script([
            {"@type": "WebSite", "name": "La Tercera Cámara", "url": SITE_URL,
             "potentialAction": {"@type": "SearchAction",
                                 "target": {"@type": "EntryPoint",
                                            "urlTemplate": f"{url}?q={{search_term_string}}"},
                                 "query-input": "required name=search_term_string"}},
            {"@type": "CollectionPage", "name": "Buscador", "url": url,
             "inLanguage": "es-ES", "dateModified": hoy},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Portada", "item": SITE_URL},
                {"@type": "ListItem", "position": 2, "name": "Buscador", "item": url}]}]),
        "EDITION_DATE": esc_html(fmt_date_es(hoy)),
        "MIGA": '<a href="../">Portada</a> › <span aria-current="page">Buscador</span>',
        "KICKER": "Buscador",
        "HEADLINE": "Todo el sitio en una sola caja",
        "STANDFIRST": ("Normas del BOE, leyes en tramitación, votaciones del Pleno, actividad de "
                       "las Cortes, los 350 diputados y las materias. Se busca en el navegador: ni se registra la "
                       "consulta ni sale de tu ordenador."),
        "FICHA": resumen,
        "CUERPO": cuerpo,
        "FUENTE": "Fuentes: Boletín Oficial del Estado y datos abiertos del Congreso.",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    log(f"buscar/: índice con {len(limpio)} entradas")
    return [{"url": url, "lastmod": hoy}]


ETIQUETA_CLASE = {"norma": "Norma del BOE", "cortes": "Cortes", "diputado": "Diputado",
                  "tema": "Materia", "plazo": "Plazo", "edicion": "Edición",
                  "iniciativa": "Iniciativa legislativa", "votacion": "Votación",
                  "pregunta": "Pregunta al Gobierno", "persona": "Persona",
                  "nombramiento": "Nombramiento o cese", "provincia": "Provincia"}



def renderizar_mapa(dias: list, fichas_dip: list) -> list:
    """/mapa/: todas las secciones y todas sus páginas índice en un solo sitio.

    Es la garantía de que ninguna página se queda sin camino: desde aquí se llega
    a cada edición, a cada materia, a cada grupo y a cada provincia, y desde
    esas a cada norma y a cada diputado. El sitemap.xml es para los buscadores;
    este es para las personas."""
    if not TEMPLATE_NORMA.exists():
        return []
    import congreso_datos as cd
    hoy = dt.date.today().isoformat()

    def lista(items):
        return '<ul class="indice">' + "".join(
            f'<li><a href="{h}">{esc_html(t)}</a>'
            + (f'<span class="ref">{esc_html(str(n))}</span>' if n not in ("", None) else "")
            + '</li>' for h, t, n in items) + '</ul>'

    ediciones = [(f"/ediciones/{d['id']}.html", f"Edición del {fmt_date_es(d['id'])}", "")
                 for d in sorted(dias, key=lambda d: d["id"], reverse=True)]
    por_grupo: dict = {}
    por_prov: dict = {}
    for f in fichas_dip or []:
        por_grupo[f.get("grupo", "")] = por_grupo.get(f.get("grupo", ""), 0) + 1
        c = f.get("circunscripcion", "")
        if c:
            por_prov[c] = por_prov.get(c, 0) + 1
    grupos = [(f"/diputados/grupo-{slug}.html", largo, por_grupo.get(largo, ""))
              for largo, _c, slug, _col in cd.GRUPOS if por_grupo.get(largo)]
    provs = [(f"/diputados/provincia-{_slug_txt(p)}.html", nombre_circunscripcion(p), n)
             for p, n in sorted(por_prov.items())]
    n_normas = len(list(NORMAS_DIR.glob("BOE-*.html"))) if NORMAS_DIR.exists() else ""
    materias = [(f"/temas/{slug}.html", et, "") for slug, et, _k in MATERIAS
                if (TEMAS_DIR / f"{slug}.html").exists()]

    cuerpo = (
        '<h2 class="rotulo">Hoy</h2>'
        + lista([("/", "Edición de hoy", ""), ("/ediciones/", "Archivo de ediciones", len(ediciones))]
                + ediciones)
        + '<h2 class="rotulo">Parlamento</h2>'
        + lista([("/diputados/", "El hemiciclo: los 350 diputados", len(fichas_dip or []) or ""),
                 ("/investidura/", "Investidura y Gobierno en funciones", ""),
                 ("/diputados/todos/", "Los 350 diputados, uno a uno", len(fichas_dip or []) or ""),
                 ("/votaciones/", "Votaciones del Pleno: quién votó qué", ""),
                 ("/seguimiento/", "Seguimiento: qué se tramita, cómo se vota y qué se pregunta", ""),
                 ("/provincias/", "Tu provincia en las Cortes y en el BOE", ""),
                 ("/provincias/metodologia.html", "Cómo se hacen las páginas de provincia", ""),
                 ("/tramitacion/", "Leyes en tramitación: en qué punto está cada iniciativa", ""),
                 ("/tramitacion/estado-aprobada.html", "Leyes aprobadas en la legislatura", ""),
                 ("/tramitacion/ampliaciones.html", "Plazos de enmiendas más ampliados", ""),
                 ("/tramitacion/antiguedad.html", "Iniciativas que más tiempo llevan en tramitación", ""),
                 ("/rankings/", "Rankings de diputados y grupos", "")]
                + ([("/preguntas/", "Preguntas escritas al Gobierno", "")]
                   if preguntas_publicadas() else [])
                + ([("/sesiones/", "Sesiones de control: preguntas orales y respuestas", ""),
                    ("/sesiones/metodologia.html", "Cómo citamos las sesiones de control", "")]
                   if sesiones_publicadas() else []))
        + '<h3 class="rotulo-sub">Por grupo</h3>' + lista(grupos)
        + '<h3 class="rotulo-sub">Por circunscripción</h3>' + lista(provs)
        + '<h2 class="rotulo">Consultar</h2>'
        + lista([("/buscar/", "Buscador", ""), ("/normas/", "Todas las normas, una a una", n_normas),
                 ("/plazos/", "Plazos que vencen", ""), ("/temas/", "Todas las materias", len(materias)),
                 ("/nombramientos/", "Nombramientos y ceses del BOE", ""),
                 ("/personas/", "Personas nombradas y cesadas, de la A a la Z", "")])
        + '<h3 class="rotulo-sub">Materias</h3>' + lista(materias)
        + '<h2 class="rotulo">Datos abiertos</h2>'
        + lista([("/feed.xml", "Feed RSS de ediciones", ""),
                 ("/datos/parlamento.json", "Parlamentarios en JSON", ""),
                 ("/datos/indice.json", "Índice completo del sitio en JSON", ""),
                 ("/sitemap.xml", "Sitemap para buscadores", ""),
                 ("/llms.txt", "Guía del sitio para asistentes de IA", "")]))

    url = f"{SITE_URL}mapa/"
    _pagina_suelta(TEMPLATE_NORMA.read_text(encoding="utf-8"), MAPA_DIR, "index.html", {
        "TITLE": "Todo el sitio | La Tercera Cámara",
        "META_DESC": esc_attr("Todas las secciones de La Tercera Cámara en una página: ediciones, "
                              "diputados por grupo y provincia, normas, materias y plazos."),
        "CANONICAL": url,
        "JSONLD": jsonld_script([{"@type": "CollectionPage", "name": "Mapa del sitio",
                                  "url": url, "inLanguage": "es-ES", "dateModified": hoy}]),
        "EDITION_DATE": esc_html(fmt_date_es(hoy)),
        "MIGA": '<a href="../">Portada</a> › <span aria-current="page">Todo el sitio</span>',
        "KICKER": "Índice",
        "HEADLINE": "Todo el sitio, en una página",
        "STANDFIRST": "Cada sección y cada índice. Desde aquí se llega a cualquier norma y a cualquier diputado en dos clics.",
        "FICHA": (f"<dt>Ediciones</dt><dd>{len(ediciones)}</dd>"
                  f"<dt>Diputados</dt><dd>{len(fichas_dip or [])}</dd>"
                  f"<dt>Normas</dt><dd>{n_normas}</dd>"),
        "CUERPO": cuerpo,
        "FUENTE": "Fuentes: Boletín Oficial del Estado y datos abiertos del Congreso.",
        "RELACIONADAS": "", "RELACIONADAS_HIDDEN": "hidden",
    })
    log("mapa/: página de todo el sitio")
    return [{"url": url, "lastmod": hoy}]

def _escribir_feed(carpeta: pathlib.Path, base: str, titulo: str, subtitulo: str,
                   entradas: list, contador: dict, tipo: str) -> None:
    """Escribe carpeta/base.xml si tiene entradas y lo registra para que la
    página carpeta/base.html lo anuncie. Si se queda sin entradas, lo borra."""
    import feeds as fd
    ruta = carpeta / f"{base}.xml"
    url_feed = f"{SITE_URL}{carpeta.name}/{base}.xml"
    url_pagina = f"{SITE_URL}{carpeta.name}/{base}.html"
    texto = fd.atom(titulo, subtitulo, url_feed, url_pagina, fd.ordenar(entradas))
    if not texto:
        if ruta.exists():
            ruta.unlink()
        return
    escribir_si_cambia(ruta, texto)
    FEEDS_PAGINA[(carpeta.name, f"{base}.html")] = (f"{base}.xml", titulo)
    contador[tipo] = contador.get(tipo, 0) + 1


def renderizar_feeds(fichas_dip: list, todos: list) -> dict:
    """Canales Atom por entidad (feeds.py), escritos junto a su página. Va
    ANTES de pintar las páginas: _pagina_suelta() anuncia cada canal en la suya.
    Cada tipo va en su propio try: un fallo deja sin canal ese tipo y nada más.
    Devuelve {tipo: canales escritos}."""
    import feeds as fd
    FEEDS_PAGINA.clear()
    cuenta: dict = {}
    refs_normas = {ref_norma(s) for d in todos for s in (d.get("boe", {}) or {}).get("stories") or []
                   if ref_norma(s)}

    def url_norma(ref: str, alternativa: str) -> str:
        return f"{SITE_URL}normas/{ref}.html" if ref in refs_normas else alternativa

    orales: dict = {}
    try:
        import respuestas as rp
        for a in rp.anios():
            orales.update(rp.cargar(a).get("orales") or {})
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales: preguntas orales no disponibles ({exc})")
    try:
        import preguntas as pq
        escritas = pq.cargar_escritas().get("exp") or {}
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales: preguntas escritas no disponibles ({exc})")
        pq, escritas = None, {}

    def e_escrita(exp: str, v: dict) -> list:
        """Dos hechos por pregunta escrita: el registro y, si la hay, la contestación."""
        url = pq.url_ficha(exp)
        firmantes = ", ".join(v.get("a") or [])
        sal = [fd.entrada(f"pregunta-escrita:{exp}:registro", f"Pregunta escrita: «{v.get('t') or exp}»",
                          v.get("pr") or v.get("p") or "", url,
                          f"Expediente {exp}. Firmada por {firmantes}." if firmantes else f"Expediente {exp}.")]
        if v.get("c"):
            import respuestas as rp
            pdf = (rp.escrita(exp) or {}).get("pdf") or url
            sal.append(fd.entrada(f"pregunta-escrita:{exp}:contestacion",
                                  f"Contestada: «{v.get('t') or exp}»", v["c"], pdf,
                                  f"El Gobierno registró su contestación a la pregunta {exp} "
                                  f"el {fmt_date_es(v['c'])}."))
        return sal

    def e_oral(exp: str, r: dict) -> dict | None:
        quien = f"Contesta {r['gob']}, {r.get('cargo', '')}".rstrip(", ") + "." if r.get("gob") else ""
        return fd.entrada(f"pregunta-oral:{exp}", f"Pregunta oral de {r.get('a', '')}: «{r.get('t') or exp}»",
                          r.get("s") or "", f"{SITE_URL}sesiones/{r.get('s')}.html", quien)

    # --- diputados ------------------------------------------------------
    try:
        import congreso_datos as cd
        fichas_por_clave = {frozenset(cd.clave_nombre(f.get("natural") or "").split()): f
                            for f in fichas_dip or []}
        esc_por: dict = {}
        for exp, v in escritas.items():
            for autor in v.get("a") or []:
                esc_por.setdefault(frozenset(cd.clave_nombre(autor).split()), []).append((exp, v))
        oral_por: dict = {}
        for exp, r in orales.items():
            oral_por.setdefault(frozenset(cd.clave_nombre(r.get("a") or "").split()), []).append((exp, r))
        voto_txt = {"si": "sí", "no": "no", "abstencion": "abstención", "no_vota": "no votó"}
        for clave, f in fichas_por_clave.items():
            ent = []
            for exp, v in esc_por.get(clave, []):
                ent += e_escrita(exp, v)
            ent += [e_oral(exp, r) for exp, r in oral_por.get(clave, [])]
            for i in f.get("ultimas_intervenciones") or []:
                fecha = fd.ddmmaaaa_a_iso(i.get("fecha", ""))
                ident = ":".join([i.get("exp") or "-", fecha, fd.slug(i.get("organo", "")),
                                  fd.slug(i.get("fase", "") or "-")])
                enlace = (cd.ficha_iniciativa_url(i["exp"]) if i.get("exp")
                          else f"{SITE_URL}diputados/{f['slug']}.html")
                ent.append(fd.entrada(f"intervencion:{ident}",
                                      f"Intervención: {i.get('asunto') or 'sin asunto en el dato oficial'}",
                                      fecha, enlace,
                                      " · ".join(x for x in (i.get("organo"), i.get("fase")) if x)))
            for v in f.get("ultimos_votos") or []:
                if v.get("con_su_grupo", True) or not v.get("enlace"):
                    continue
                ent.append(fd.entrada(
                    f"voto-distinto:{f['slug']}:{v['enlace']}",
                    f"Votó {voto_txt.get(v.get('voto'), v.get('voto', ''))} y su grupo, "
                    f"{voto_txt.get(v.get('grupo_voto'), v.get('grupo_voto') or '¿?')}: "
                    f"{v.get('asunto') or 'votación'}",
                    v.get("fecha") or "", f"{SITE_URL}votaciones/{v['enlace']}", v.get("que") or ""))
            _escribir_feed(DIPUTADOS_DIR, f["slug"], f"{f['natural']} — La Tercera Cámara",
                           f"Preguntas, intervenciones y votos distintos a su grupo de {f['natural']}.",
                           ent, cuenta, "diputados")
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales de diputados: {exc}")

    # --- provincias -----------------------------------------------------
    try:
        import provincias as pv
        estado = pv.cargar()
        boe_por: dict = {}
        for ident, r in estado["registros"].items():
            for s in r.get("provincias") or []:
                boe_por.setdefault(s, []).append((ident, r))
        preg_por: dict = {}
        for exp, v in escritas.items():
            for s in pv.menciones(v.get("t") or ""):
                preg_por.setdefault(s, []).append((exp, v))
        for p in pv.cargar_referencia()["provincias"]:
            ent = [fd.entrada(f"boe:{ident}", recortar(r.get("titulo", ident), 300), r.get("fecha", ""),
                              url_norma(ident, pv.url_boe(ident)), f"BOE, sección {r.get('seccion', '')}. {ident}.")
                   for ident, r in boe_por.get(p["slug"], [])]
            for exp, v in preg_por.get(p["slug"], []):
                ent += e_escrita(exp, v)
            _escribir_feed(PROVINCIAS_DIR, p["slug"], f"{p['nombre']} — La Tercera Cámara",
                           f"El BOE que nombra {p['nombre']} y las preguntas escritas que la citan.",
                           ent, cuenta, "provincias")
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales de provincias: {exc}")

    # --- materias -------------------------------------------------------
    try:
        por_materia, _vistas = agrupar_materias(todos)
        for slug, etiqueta, _ in MATERIAS:
            ent = []
            for d, x in por_materia.get(slug, [])[:fd.MAX_ENTRADAS * 2]:
                ref = ref_norma(x)
                ident = f"boe:{ref}" if ref else f"edicion:{d['id']}:{fd.slug(x.get('headline', ''))}"
                ent.append(fd.entrada(ident, x.get("headline", ""), fecha_boe_iso(d) or d["id"],
                                      url_norma(ref, f"{SITE_URL}ediciones/{d['id']}.html"),
                                      titulo_oficial_de(x)))
            _escribir_feed(TEMAS_DIR, slug, f"{etiqueta} en el BOE — La Tercera Cámara",
                           f"Lo que publica el BOE en la materia «{etiqueta}».", ent, cuenta, "materias")
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales de materias: {exc}")

    # --- iniciativas en tramitación -------------------------------------
    try:
        import tramitacion as tr
        for exp, v in (tr.cargar().get("ini") or {}).items():
            if tr.estado_de(v) not in tr.ABIERTOS:
                continue
            url = f"{SITE_URL}tramitacion/{tr.slug(exp)}.html"
            ent = []
            for paso in v.get("pasos") or []:
                hito, ini = paso[0], (paso[1] if len(paso) > 1 else "")
                fin = paso[2] if len(paso) > 2 else ""
                ent.append(fd.entrada(f"tramite:{exp}:{ini}:{fd.slug(hito)}", hito, ini, url,
                                      f"Desde el {fmt_date_es(ini)}"
                                      + (f" hasta el {fmt_date_es(fin)}." if fin else ".") if ini else ""))
            de_enm = [p for p in v.get("plazos") or [] if re.search(r"enmienda", p[2], re.I)]
            for anterior, p in zip(de_enm, de_enm[1:]):
                if not re.search(r"ampliaci", p[2], re.I):
                    continue
                ent.append(fd.entrada(
                    f"ampliacion:{exp}:{p[0]}", f"Plazo de enmiendas ampliado hasta el {fmt_date_es(p[0])}",
                    anterior[0], url,
                    f"{p[2]}. El Congreso no publica la fecha del acuerdo: se fecha el día en que "
                    f"vencía el plazo anterior ({fmt_date_es(anterior[0])}), el último en que pudo acordarse."))
            _escribir_feed(TRAMITACION_DIR, tr.slug(exp),
                           f"{tr.tipo_corto(v.get('tipo', ''))} {exp} — La Tercera Cámara",
                           recortar(v.get("t") or exp, 200), ent, cuenta, "iniciativas")
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales de tramitación: {exc}")

    # --- ministerios (preguntas orales de control) ----------------------
    try:
        for ms, m in fd.ministerios(orales).items():
            ent = [e_oral(exp, r) for exp, r in m["regs"]]
            _escribir_feed(PREGUNTAS_DIR, f"ministerio-{ms}",
                           f"Preguntas orales: {m['nombre']} — La Tercera Cámara",
                           f"Las preguntas de la sesión de control que contesta {m['nombre']}.",
                           ent, cuenta, "ministerios")
    except Exception as exc:                                  # noqa: BLE001
        log(f"  canales de ministerios: {exc}")

    log(f"canales Atom: {cuenta}")
    return cuenta


SITEMAP_ESTADO = ESTADO / "sitemap_lastmod.json"


def _fichero_de_url(url: str) -> pathlib.Path | None:
    if not url.startswith(SITE_URL):
        return None
    ruta = url[len(SITE_URL):]
    return ROOT / (ruta + "index.html" if ruta == "" or ruta.endswith("/") else ruta)


def renderizar_sitemap(entradas: list[dict], fichas: list[dict] | None = None) -> None:
    """Índice /sitemap.xml con un sitemap por sección (sitemap.py). lastmod es
    la fecha real de cada página, nunca la del pase."""
    import sitemap as sm
    hoy = dt.date.today().isoformat()
    fichas = fichas or []
    # Portada y /ediciones/: la fecha de la edición más reciente (su id), no
    # la del pase en que se repintó una edición antigua.
    ult_edicion = max((e.get("id") or e["lastmod"] for e in entradas), default=hoy)
    normas = [f["lastmod"] for f in fichas if "/normas/" in f["url"]]
    todas = [{"url": SITE_URL, "lastmod": ult_edicion},
             {"url": f"{SITE_URL}ediciones/", "lastmod": ult_edicion}]
    # Fecha de la edición (su id), no la del manifiesto: un cambio de plantilla
    # común (el pie, la navegación, ?v=) no debe poner «hoy» a ediciones antiguas.
    todas += [{"url": e["url"], "lastmod": e.get("id") or e["lastmod"]} for e in entradas]
    if fichas:
        todas.append({"url": f"{SITE_URL}normas/", "lastmod": max(normas, default=ult_edicion)})
    todas += [{"url": f["url"], "lastmod": f["lastmod"]} for f in fichas]

    try:
        estado = json.loads(SITEMAP_ESTADO.read_text(encoding="utf-8"))
    except Exception:                                         # noqa: BLE001
        estado = {}

    def leer(url):
        p = _fichero_de_url(url)
        try:
            return p.read_text(encoding="utf-8") if p and p.exists() else None
        except Exception:                                     # noqa: BLE001
            return None

    # Las ediciones no pasan por estabilizar: su lastmod ya es la fecha de la
    # edición (el id). El manifiesto puede llevar «hoy» si solo cambió el pie.
    reales = {e["url"] for e in entradas}
    propias = [x for x in todas if x["url"] in reales]
    otras, nuevo = sm.estabilizar([x for x in todas if x["url"] not in reales], hoy, leer, estado)
    todas = propias + otras
    # Se conserva lo de URLs que hoy no han pasado por aquí (no se pierde la fecha).
    estado.update(nuevo)
    SITEMAP_ESTADO.parent.mkdir(parents=True, exist_ok=True)
    SITEMAP_ESTADO.write_text(json.dumps(estado, ensure_ascii=False, sort_keys=True, indent=0),
                              encoding="utf-8")

    # Tanda E8: noticias de las últimas 48 horas (formato Google News). Solo se
    # leen las ediciones y normas con lastmod de los tres últimos días; la fecha
    # que cuenta es el datePublished de su propio NewsArticle, no la del pase.
    ahora = dt.datetime.now(ZONA_ES)
    corte = (ahora.date() - dt.timedelta(days=3)).isoformat()
    candidatas = [x["url"] for x in todas
                  if x["lastmod"] >= corte and (x["url"].startswith(f"{SITE_URL}ediciones/20")
                                                or x["url"].startswith(f"{SITE_URL}normas/BOE-"))]
    noticias = sm.noticias(candidatas, ahora, leer)

    ficheros = sm.generar(todas, SITE_URL, noticias)
    viejos = {p.name for p in ROOT.glob("sitemap-*.xml")}
    for nombre, xml in ficheros.items():
        escribir_si_cambia(ROOT / nombre, xml)
    for sobra in viejos - set(ficheros):
        (ROOT / sobra).unlink()
    n_urls = sum(x.count("<url>") for x in ficheros.values())
    con_hoy = sum(1 for x in todas if x["lastmod"] == hoy)
    log(f"sitemap.xml: índice con {len(ficheros) - 1} sitemaps y {n_urls} URLs "
        f"({con_hoy} con lastmod de hoy; {len(noticias)} noticias de las últimas "
        f"{sm.NOTICIAS_HORAS} horas)")


def renderizar_feed(dias: list[dict]) -> None:
    """RSS 2.0: descubrible por agregadores, lectores de feeds y bastantes
    pipelines de ingesta de IA que sí saben seguir un <link rel=alternate>."""
    from email.utils import format_datetime
    from xml.sax.saxutils import escape as xml_esc

    items = []
    for day in dias[:MAX_FEED_ITEMS]:
        link = f"{SITE_URL}ediciones/{day['id']}.html"
        pub_dt = dt.datetime.combine(dt.date.fromisoformat(day["id"]), dt.time(7, 0),
                                      tzinfo=dt.timezone.utc)
        items.append(
            "  <item>\n"
            f"    <title>{xml_esc(build_title(day, edicion=True))}</title>\n"
            f"    <link>{xml_esc(link)}</link>\n"
            f'    <guid isPermaLink="true">{xml_esc(link)}</guid>\n'
            f"    <pubDate>{format_datetime(pub_dt)}</pubDate>\n"
            f"    <description>{xml_esc(build_meta_description(day))}</description>\n"
            "  </item>")

    canal = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>\n'
        "  <title>La Tercera Cámara</title>\n"
        f"  <link>{SITE_URL}</link>\n"
        "  <description>Auditoría pública diaria del BOE y el Congreso, "
        "con enlace a la fuente oficial.</description>\n"
        "  <language>es-es</language>\n"
        f'  <atom:link href="{SITE_URL}feed.xml" rel="self" type="application/rss+xml"/>\n'
        + "\n".join(items) + "\n</channel></rss>\n")
    escribir_si_cambia(FEED_FILE, canal)
    # Alias que prueban los lectores RSS (daban 404 el 26-10-2026). GitHub
    # Pages no hace 301, así que son copias idénticas de feed.xml (TC-004).
    for alias in FEED_ALIAS:
        escribir_si_cambia(ROOT / alias, canal)
    log(f"feed.xml (y {', '.join(FEED_ALIAS)}) generado con {len(items)} ediciones")


def votaciones_dia_congreso(d: dict) -> str:
    """La página del Congreso con las votaciones de ese día: es la que ve un
    lector; el JSON de cada votación queda como enlace secundario."""
    import congreso_datos as cd
    f = d.get("f") or ""
    fecha = f"{f[8:10]}/{f[5:7]}/{f[:4]}" if len(f) == 10 else ""
    return cd.VOT_DIA.format(leg=LEG_ROMANO, fecha=fecha)


def arreglar_fuentes(dia: dict) -> dict:
    """Arreglos de presentación sobre ediciones ya guardadas (no se toca data/).

    Las ediciones ya guardadas enlazaban las preguntas orales a «Ver en
    vídeo» (app.congreso.es), que siempre acaba en la portada genérica del
    Archivo audiovisual; y a veces el dato traía dos direcciones pegadas. Al
    pintar se cambia por la ficha oficial de la pregunta, que sí lleva al
    detalle. No se toca data/: es un arreglo de presentación."""
    import congreso_datos as cd
    for it in (dia.get("cortes") or {}).get("feed") or []:
        src = it.get("source") or {}
        if "app.congreso.es/v1/" in (src.get("url") or "") and it.get("expediente"):
            exp = cd.ficha_iniciativa_url(it["expediente"])
            it["source"] = {"label": f"Ficha oficial de la pregunta {it['expediente'].split('/0000')[0]}",
                            "url": exp}
    # Las preguntas orales publicadas antes de leer el Diario de Sesiones
    # ganan la contestación citada en cuanto está en state/respuestas/.
    try:
        import preguntas as pq
        for it in (dia.get("cortes") or {}).get("feed") or []:
            if it.get("type") != "Pregunta oral" or not it.get("expediente"):
                continue
            if any(str(b).startswith("Respuesta de ") for b in it.get("body") or []):
                continue
            lineas, enlaces = pq.lineas_respuesta(it["expediente"], SITE_URL)
            if lineas or enlaces:
                it["body"] = list(it.get("body") or []) + lineas
                it["links"] = enlaces + list(it.get("links") or [])
    except Exception as exc:                                  # noqa: BLE001
        log(f"  respuestas orales al pintar: {exc}")
    return dia


def cargar_dias(limite: int | None = MAX_DAYS) -> list[dict]:
    """Ediciones de data/, de la más reciente a la más antigua (por fecha, que
    es el nombre del fichero; nunca por orden de escritura: el archivo
    histórico escribe días de marzo después que los de septiembre)."""
    dias = []
    ficheros = sorted(DATA_DIR.glob("*.json"), reverse=True)
    for f in ficheros[:limite] if limite else ficheros:
        try:
            dias.append(arreglar_fuentes(json.loads(f.read_text(encoding="utf-8"))))
        except Exception as exc:                              # noqa: BLE001
            log(f"  {f.name} ilegible: {exc}")
    return dias


def renderizar_investidura(todos: list[dict]) -> list[dict]:
    """/investidura/: después de las normas, para enlazar solo fichas que existen."""
    if not TEMPLATE_NORMA.exists():
        return []
    import investidura
    complementarios = investidura.cargar_complementarios(ROOT, DATA_DIR, log)
    return investidura.generar_paginas({
        "fmt_date_es": fmt_date_es, "jsonld_script": jsonld_script,
        "pagina_suelta": _pagina_suelta,
        "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
        "site_url": SITE_URL, "raiz": ROOT, "normas_dir": NORMAS_DIR,
    }, todos, complementarios)


def _locs_sitemap(nombre: str) -> list:
    try:
        xml = (ROOT / nombre).read_text(encoding="utf-8")
    except OSError:
        return []
    return re.findall(r"<loc>([^<]+)</loc>", xml)


def lista_indexnow_repintado(urls_ediciones: list) -> list:
    """Lista de IndexNow de un repintado (modo render de publicar.yml, tras
    fusionar código en main): las páginas clave (portada, /diputados/,
    /elecciones/2026/, /investidura/, /empleo/, sueldos e índice de normas),
    todo sitemap-prioritario.xml (las 52 fichas de provincia y las 53 páginas
    de elecciones), todo sitemap-empleo.xml (hubs y fichas de empleo) y las
    ediciones regeneradas. Sin repetidos y con el tope de INDEXNOW_TOPE.

    No se comparan huellas con state/sitemap_lastmod.json: estabilizar solo
    actualiza la huella cuando el lastmod de entrada es «hoy», así que la
    huella guardada de muchas páginas se queda antigua y las marcaría como
    cambiadas en cada repintado."""
    try:
        import temas as _temas
        rutas_temas = _temas.rutas_publicables()
    except Exception:                                         # noqa: BLE001
        rutas_temas = ()
    clave = [SITE_URL + r for r in dict.fromkeys((*INDEXNOW_CLAVE_REPINTADO, *rutas_temas))]
    urls = (clave + _locs_sitemap("sitemap-prioritario.xml")
            + _locs_sitemap("sitemap-empleo.xml") + list(urls_ediciones))
    return list(dict.fromkeys(urls))[:INDEXNOW_TOPE]


def renderizar(archivo_ids: list[str] | None = None) -> None:
    """Genera el sitio.

    `dias` es la ventana de las últimas MAX_DAYS ediciones: portada, RSS,
    buscador y redacción con Gemini. `todos` son todas las ediciones: archivo,
    materias, plazos y sitemap. Las páginas de edición y de norma se pintan
    para la ventana y, en un pase de archivo, también para los días nuevos y
    sus vecinos (para que los enlaces «anterior/siguiente» queden cosidos)."""
    dias = cargar_dias()
    if not dias:
        log("No hay datos que renderizar.")
        sys.exit(1)
    todos = cargar_dias(None)
    en_archivo = archivo_ids is not None
    # Redacción con Gemini: capa encima de la determinista. Si falla por lo que
    # sea, la edición sale con los titulares de siempre.
    # En un pase de archivo no se pide nada a Gemini: solo se aplica lo que ya
    # está en caché, para no cambiar los titulares de las ediciones normales.
    extra_ids = set()
    if en_archivo:
        ids = [d["id"] for d in todos]
        for ident in archivo_ids:
            if ident in ids:
                i = ids.index(ident)
                extra_ids.update(ids[max(0, i - 1):i + 2])
    if SITIO_COMPLETO:
        # La web ya no se guarda en ninguna rama (publicación por artefacto):
        # cada pase pinta TODAS las ediciones y sus normas desde data/, no solo
        # la ventana. Antes las de fuera de la ventana sobrevivían en el disco.
        extra_ids = {d["id"] for d in todos}
    ventana = {d["id"] for d in dias}
    a_pintar = dias + [d for d in todos if d["id"] in extra_ids and d["id"] not in ventana]
    try:
        import redaccion
        # Sin red tampoco se pide nada a Gemini: solo se aplica la caché. Y
        # fuera de la ventana nunca se pide: solo se aplica lo que ya hay en
        # caché, para que las ediciones viejas salgan con los titulares de siempre.
        DIAG["redaccion"] = redaccion.aplicar(dias if SITIO_COMPLETO else a_pintar,
                                              titular_valido, cerrar,
                                              pedir=not en_archivo and not SIN_RED)
        if SITIO_COMPLETO and len(a_pintar) > len(dias):
            redaccion.aplicar([d for d in a_pintar if d["id"] not in ventana],
                              titular_valido, cerrar, pedir=False)
        log(f"redacción IA: {DIAG['redaccion']}")
    except Exception as exc:                                  # noqa: BLE001
        log(f"redacción IA no disponible en este pase ({exc})")

    # Titulares deterministas que son un fragmento: al pintar, y solo en
    # memoria, se sustituyen por el título oficial. Si la redacción en caché
    # ya puso un titular que se sostiene, no se toca.
    import titulares_rotos
    buscar_mixto = _buscador_titulo_mixto(list(dias) + list(todos))
    def oficial_exacto(s):
        return s.get("titulo_oficial") or titulo_oficial_de(s)
    n_frag = titulares_rotos.corregir_dias(dias, oficial_exacto, buscar_mixto)
    n_frag += titulares_rotos.corregir_dias(todos, oficial_exacto, buscar_mixto)
    if n_frag:
        log(f"titulares fragmento sustituidos al pintar: {n_frag}")

    n_vigencia = 0
    for grupo in (dias, todos):
        for dia_v in grupo:
            for s_v in ((dia_v.get("boe") or {}).get("stories") or []):
                if _corregir_vigencia_render(s_v, dia_v):
                    n_vigencia += 1
    if n_vigencia:
        log(f"vigencias corregidas u ocultadas al pintar: {n_vigencia}")

    n_titulos_vigencia = titulares_rotos.corregir_dias(
        dias, oficial_exacto, buscar_mixto, candidatos=titulares_rotos.vigencia_con_fecha)
    n_titulos_vigencia += titulares_rotos.corregir_dias(
        todos, oficial_exacto, buscar_mixto, candidatos=titulares_rotos.vigencia_con_fecha)
    if n_titulos_vigencia:
        log(f"titulares con fecha sustituidos por cambio de vigencia: {n_titulos_vigencia}")

    # Los diputados van primero: la portada enseña el hemiciclo y las cifras,
    # y para eso datos/parlamento.json tiene que existir ya.
    fichas_dip: list = []
    extras: list = []
    try:
        # cosechar_congreso descarga censo y votaciones: es recolección, aunque
        # se llame desde aquí. En archivo y en --sin-red trabaja solo con state/.
        fichas_dip = cosechar_congreso(sin_red=en_archivo or SIN_RED)
    except Exception as exc:                                  # noqa: BLE001
        log(f"diputados/: no se pudieron cosechar los datos ({exc})")
    # Los canales Atom van antes que las páginas: cada página anuncia el suyo.
    try:
        DIAG["canales"] = renderizar_feeds(fichas_dip, todos)
    except Exception as exc:                                  # noqa: BLE001
        log(f"canales Atom: no se pudieron generar ({exc})")
    try:
        # Votaciones antes que diputados: /diputados/ incrusta el fragmento
        # datos/ultimas-votaciones.html que escribe renderizar_votaciones; en
        # el otro orden salía el de la pasada anterior.
        extras += renderizar_votaciones(fichas_dip)
        preparar_resumen_fichas(fichas_dip, todos)       # PR B: antes de las fichas de provincia
        extras += renderizar_diputados(fichas_dip)
        # Los rankings son un añadido: si fallan, la edición sale igual.
        try:
            extras += renderizar_rankings(fichas_dip)
        except Exception as exc:                              # noqa: BLE001
            log(f"rankings/: no se pudo generar ({exc})")
    except Exception as exc:                                  # noqa: BLE001
        log(f"diputados/: no se pudo generar ({exc})")
    # Elecciones del 29-N (tanda E2): su propio try.
    try:
        extras += renderizar_elecciones(fichas_dip)
    except Exception as exc:                                  # noqa: BLE001
        log(f"elecciones/: no se pudo generar ({exc})")
    # Preguntas al Gobierno: igual, un fallo aquí no tumba la edición.
    try:
        extras += renderizar_preguntas()
    except Exception as exc:                                  # noqa: BLE001
        log(f"preguntas/: no se pudo generar ({exc})")
    try:
        extras += renderizar_sesiones()
    except Exception as exc:                                  # noqa: BLE001
        log(f"sesiones/: no se pudo generar ({exc})")
    # Nombramientos y ceses: lo mismo.
    try:
        extras += renderizar_nombramientos(fichas_dip)
    except Exception as exc:                                  # noqa: BLE001
        log(f"nombramientos/: no se pudo generar ({exc})")
    # Seguimiento legislativo: lo mismo, cada parte con su propio try.
    try:
        extras += renderizar_tramitacion(todos)
    except Exception as exc:                                  # noqa: BLE001
        log(f"tramitacion/: no se pudo generar ({exc})")
    try:
        extras += renderizar_seguimiento(dias)
    except Exception as exc:                                  # noqa: BLE001
        log(f"seguimiento/: no se pudo generar ({exc})")
    # Tu provincia: su propio try, como el resto.
    try:
        extras += renderizar_provincias(fichas_dip, todos)
    except Exception as exc:                                  # noqa: BLE001
        log(f"provincias/: no se pudo generar ({exc})")

    # Empleo público (TC-013): su propio try.
    try:
        extras += renderizar_empleo()
    except Exception as exc:                                  # noqa: BLE001
        log(f"empleo/: no se pudo generar ({exc})")

    # Textos fijos: /seguir/, /privacidad.html y /aviso-legal.html.
    try:
        import paginas_fijas
        extras += paginas_fijas.generar_paginas({
            "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
            "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
            "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
            "site_url": SITE_URL, "raiz": ROOT,
        })
        # /404.html (E6): fuera del sitemap, por eso no suma a extras.
        paginas_fijas.generar_404({
            "esc_html": esc_html, "esc_attr": esc_attr, "pagina_suelta": _pagina_suelta,
            "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"), "raiz": ROOT,
            "site_url": SITE_URL,
        })
    except Exception as exc:                                  # noqa: BLE001
        log(f"páginas fijas: no se pudieron generar ({exc})")
    # /correcciones/ (TC-017): registro en editorial/correcciones.json.
    try:
        import registro_correcciones as rc
        extras += rc.generar_pagina({
            "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
            "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
            "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
            "site_url": SITE_URL, "raiz": ROOT,
        }, rc.cargar())
    except Exception as exc:                                  # noqa: BLE001
        log(f"correcciones/: no se pudo generar ({exc})")

    renderizar_index(dias)
    entradas = renderizar_ediciones(sorted(a_pintar, key=lambda d: d["id"], reverse=True))
    renderizar_normas(a_pintar, todos=todos)
    try:
        extras += renderizar_investidura(todos)
    except Exception as exc:                                  # noqa: BLE001
        log(f"investidura/: no se pudo generar ({exc})")
    try:
        import temas as _temas
        extras += _temas.generar_paginas({
            "esc_html": esc_html, "esc_attr": esc_attr, "fmt_date_es": fmt_date_es,
            "jsonld_script": jsonld_script, "pagina_suelta": _pagina_suelta,
            "plantilla": TEMPLATE_NORMA.read_text(encoding="utf-8"),
            "site_url": SITE_URL, "raiz": ROOT,
        }, todos)
    except Exception as exc:                                  # noqa: BLE001
        log(f"guías temáticas: no se pudieron generar ({exc})")
    fichas = indice_normas(todos)
    extras += renderizar_temas(todos) + renderizar_plazos(todos)
    try:
        extras += renderizar_buscador(dias, fichas_dip)
        extras += renderizar_mapa(dias, fichas_dip)
    except Exception as exc:                                  # noqa: BLE001
        log(f"buscar/: no se pudo generar ({exc})")
    extras += renderizar_archivo(entradas, todos)
    # La semana va al final: enlaza a páginas de otras secciones y comprueba
    # que existen (si no, enlaza a la fuente oficial).
    try:
        extras += renderizar_semana()
    except Exception as exc:                                  # noqa: BLE001
        log(f"semana/: no se pudo generar ({exc})")
    renderizar_sitemap(entradas, fichas + extras)
    renderizar_feed([d for d in dias if not d.get("archivo")])
    # Observabilidad (TC-009): días con BOE sin edición, por mes.
    try:
        import observabilidad
        observabilidad.escribir_cuenta(DATA_DIR, DATOS_DIR / "estado-ediciones.json", dt.date.today())
    except Exception as exc:                                  # noqa: BLE001
        log(f"datos/estado-ediciones.json: no se pudo generar ({exc})")

    # Portada y archivo cambian cada día; las ediciones, solo las que se han
    # regenerado de verdad. Se avisa de esas, no de las 300 del archivo.
    # El JSON se deja montado aquí para que el workflow solo tenga que hacer
    # un curl: así no hay que escribir Python dentro del YAML.
    hoy_iso = dt.date.today().isoformat()
    fichas_hoy = [f["url"] for f in fichas if f["lastmod"] == hoy_iso]
    urls = list(dict.fromkeys([SITE_URL, f"{SITE_URL}ediciones/"]
                              + DIAG.get("urls_cambiadas", []) + fichas_hoy
                              + [SITE_URL + r for r in (
                                  "empleo/policia-nacional/", "empleo/guardia-civil/",
                                  "empleo/agentes-hacienda-publica/")]))[:INDEXNOW_TOPE]
    if REPINTADO:
        urls = lista_indexnow_repintado(DIAG.get("urls_cambiadas", []))
    INDEXNOW_JSON.write_text(json.dumps({
        "host": INDEXNOW_HOST,
        "key": INDEXNOW_KEY,
        "keyLocation": f"{SITE_URL}{INDEXNOW_KEY}.txt",
        "urlList": urls,
    }, ensure_ascii=False), encoding="utf-8")
    log(f"indexnow.json: {len(urls)} URLs para notificar")
    versionar_assets()


# Sube cuando cambie lo que materia_redaccion() extrae: las piezas ya
# publicadas se vuelven a leer (40 por pase) y Gemini las redacta de nuevo.
# v2: anexo de los convenios; no se quita lo que repite el título.
MATERIA_VERSION = 2


def completar_materia(maximo: int = 40) -> int:
    """Pone al día las piezas publicadas antes de que existiera «materia».

    Las ediciones ya escritas no se regeneran: su data/*.json se queda como
    salió. Pero las piezas de esos días también merecen un cuerpo que cuente
    qué cambia. Así que en cada pase se completan unas cuantas, de la más
    reciente a la más antigua: se lee la norma, se guarda el extracto para la
    redacción y se rehace el cuerpo determinista (parte dispositiva sin el
    título repetido, datos clave sin cortar). El titular no se toca aquí: lo
    rehace Gemini en su pase, ya con el articulado delante."""
    hechas = 0
    for f in sorted(DATA_DIR.glob("*.json"), reverse=True)[:MAX_DAYS]:
        if hechas >= maximo:
            break
        try:
            dia = json.loads(f.read_text(encoding="utf-8"))
        except Exception:                                     # noqa: BLE001
            continue
        cambiado = False
        for s in (dia.get("boe") or {}).get("stories") or []:
            if hechas >= maximo:
                break
            ref, titulo = s.get("ref", ""), s.get("titulo_oficial", "")
            if s.get("materia_v") == MATERIA_VERSION or not re.fullmatch(r"BOE-[A-Z]-\d{4}-\d+", ref) or not titulo:
                continue
            hechas += 1
            texto = texto_disposicion(ref)
            if not texto:
                continue                     # se reintenta en otro pase
            s["materia"] = materia_redaccion(texto, titulo)
            s["materia_v"] = MATERIA_VERSION
            nuevos = datos_clave(texto)
            datos = s.setdefault("datos", {})
            for k in ("vigor", "aplica_desde"):
                if nuevos.get(k):
                    datos[k] = nuevos[k]
            disp = parte_dispositiva(texto, titulo)
            cuerpo = []
            frase = frase_datos_clave(datos)
            if frase:
                cuerpo.append(frase)
            if disp:
                cuerpo.append("Lo que dice la norma: " + disp)
            for par in s.get("body") or []:
                if not isinstance(par, str) or par.startswith(("Datos clave:", "Lo que dice la norma:")):
                    continue
                if disp and ". Lo que hace:" in par:
                    par = par.split(". Lo que hace:", 1)[0] + "."
                cuerpo.append(par)
            s["body"] = cuerpo
            cambiado = True
        if cambiado:
            f.write_text(json.dumps(dia, ensure_ascii=False, indent=2), encoding="utf-8")
    if hechas:
        log(f"materia: {hechas} piezas antiguas completadas con su articulado")
    return hechas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--date")
    # Archivo histórico: rellena ediciones pasadas solo con el BOE, sin LLM.
    ap.add_argument("--archivo-desde", help="primera fecha del archivo (AAAA-MM-DD)")
    ap.add_argument("--archivo-hasta", help="última fecha (por defecto, la víspera "
                    "de la primera edición que ya hay en data/)")
    ap.add_argument("--lote", type=int, default=30,
                    help="máximo de ediciones nuevas por ejecución (30)")
    # Repintado de todas las ediciones: tras cambiar la plantilla o los
    # enlaces, las de archivo no se vuelven a pintar solas (solo la ventana).
    ap.add_argument("--repintar-ediciones", action="store_true",
                    help="vuelve a pintar todas las ediciones de data/ sin descargar nada")
    # Reprocesado del histórico del BOE: solo los ficheros de state/ de los
    # extractores pedidos, con una sola descarga de sumario por día.
    ap.add_argument("--reprocesar-desde", help="primera fecha a reprocesar (AAAA-MM-DD)")
    ap.add_argument("--reprocesar-hasta", help="última fecha (por defecto, ayer)")
    ap.add_argument("--extractores", default="nombramientos",
                    help="extractores separados por comas: nombramientos,provincias")
    # Relectura puntual de fichas de empleo con versión de lectura antigua (leido < LECTURA_ESTADO).
    ap.add_argument("--releer-empleo", action="store_true",
                    help="relee fichas de state/empleo.json con lectura antigua (leido: 4 -> 5) sin tocar el pase diario")
    ap.add_argument("--releer-empleo-familia", choices=("estado", "universidad", "todas"), default="estado",
                    help="qué familia releer con --releer-empleo (por defecto: estado)")
    ap.add_argument("--releer-empleo-limite", type=int, default=0,
                    help="máximo de fichas a releer en una ejecución (0 = todas las pendientes en ventana)")
    # Alias de antes, para no romper archivo.yml ni a quien los use a mano.
    ap.add_argument("--nombramientos-desde", help="alias de --reprocesar-desde con nombramientos")
    ap.add_argument("--nombramientos-hasta", help="alias de --reprocesar-hasta")
    # Integración continua y pruebas: ninguna petición HTTP. Con --render (o
    # --repintar-ediciones) regenera el sitio desde data/ y state/.
    ap.add_argument("--sin-red", action="store_true",
                    help="no hace ninguna petición HTTP; solo con --render o --repintar-ediciones")
    ap.add_argument("--sitio-completo", action="store_true",
                    help="pinta todas las ediciones y normas, no solo la ventana de MAX_DAYS")
    args = ap.parse_args()
    if args.sitio_completo:
        global SITIO_COMPLETO
        SITIO_COMPLETO = True
    if args.render:
        global REPINTADO
        REPINTADO = True

    if args.sin_red:
        if not (args.render or args.repintar_ediciones):
            raise SystemExit("--sin-red solo sirve para pintar: úsalo con --render "
                             "o --repintar-ediciones")
        activar_sin_red()

    # Todas las carpetas del repositorio existen siempre: el paso de publicación del
    # workflow hace `git add` sobre ellas y falla si alguna no está creada.
    # Es uno de los tres sitios de ARQUITECTURA.md §8 (tools/verificar.py lo comprueba).
    for carpeta in (DATA_DIR, CURATED_DIR, DEBUG_DIR, ESTADO, EDICIONES_DIR,
                NORMAS_DIR, TEMAS_DIR, PLAZOS_DIR, DIPUTADOS_DIR, DATOS_DIR, VOTACIONES_DIR,
                RANKINGS_DIR, PREGUNTAS_DIR, SESIONES_DIR, PERSONAS_DIR, NOMBRAMIENTOS_DIR, TRAMITACION_DIR, SEGUIMIENTO_DIR, PROVINCIAS_DIR,
                BUSCAR_DIR, MAPA_DIR, SEMANA_DIR):
        carpeta.mkdir(exist_ok=True)

    if args.repintar_ediciones:
        ids = sorted(p.stem for p in DATA_DIR.glob("*.json")
                     if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem))
        log(f"repintado: {len(ids)} ediciones")
        renderizar(archivo_ids=ids)
        return

    if args.releer_empleo:
        import empleo as em
        fams = (em.FAMILIAS_FICHA if args.releer_empleo_familia == "todas"
                else (args.releer_empleo_familia,))
        DIAG["empleo_relectura"] = em.releer_pendientes(
            get=get, log=log, familias=fams, limite=args.releer_empleo_limite)
        DIAG["fin"] = dt.datetime.now(dt.timezone.utc).isoformat()
        (DEBUG_DIR / "reproceso-last-run.json").write_text(
            json.dumps(DIAG, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    if args.nombramientos_desde and not args.reprocesar_desde:
        args.reprocesar_desde, args.extractores = args.nombramientos_desde, "nombramientos"
        args.reprocesar_hasta = args.reprocesar_hasta or args.nombramientos_hasta
    if args.reprocesar_desde:
        # Las ediciones ya publicadas no tienen estos datos: se relee el
        # sumario de cada día y SOLO se actualiza el estado. Ni data/ ni las
        # ediciones: esas páginas se pintarán en la próxima edición diaria.
        import reproceso
        extractores = [x.strip() for x in args.extractores.split(",") if x.strip()]
        desconocidos = [x for x in extractores if x not in reproceso.EXTRACTORES]
        if desconocidos:
            raise SystemExit(f"extractores desconocidos: {desconocidos}; "
                             f"los válidos son {list(reproceso.EXTRACTORES)}")
        desde = dt.date.fromisoformat(args.reprocesar_desde)
        hasta = (dt.date.fromisoformat(args.reprocesar_hasta) if args.reprocesar_hasta
                 else dt.date.today() - dt.timedelta(days=1))
        DIAG["reproceso"] = reproceso.reprocesar(desde, hasta, get, log, pausa=1.5,
                                                 extractores=extractores)
        DIAG["fin"] = dt.datetime.now(dt.timezone.utc).isoformat()
        (DEBUG_DIR / "reproceso-last-run.json").write_text(
            json.dumps(DIAG, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    if args.archivo_desde or args.archivo_hasta:
        # La víspera de la primera edición DIARIA: las de archivo no cuentan,
        # porque si no, tras el primer lote el tope quedaría antes de «desde»
        # y relanzar con los mismos parámetros no haría nada.
        existentes = sorted(p.stem for p in DATA_DIR.glob("*.json")
                            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem)
                            and not _es_edicion_archivo(p))
        desde = dt.date.fromisoformat(args.archivo_desde or "2026-01-01")
        if args.archivo_hasta:
            hasta = dt.date.fromisoformat(args.archivo_hasta)
        elif existentes:
            hasta = dt.date.fromisoformat(existentes[0]) - dt.timedelta(days=1)
        else:
            hasta = dt.date.today() - dt.timedelta(days=1)
        # Nunca la edición de hoy: esa es cosa de la edición diaria.
        hasta = min(hasta, dt.date.today() - dt.timedelta(days=1))
        DIAG["archivo"] = {"desde": desde.isoformat(), "hasta": hasta.isoformat(),
                           "lote": args.lote}
        nuevas = rellenar_archivo(desde, hasta, lote=max(1, args.lote)) if desde <= hasta else []
        DIAG["archivo"]["nuevas"] = nuevas
        log(f"archivo: {len(nuevas)} ediciones nuevas entre {desde} y {hasta}")
        DIAG["fin"] = dt.datetime.now(dt.timezone.utc).isoformat()
        # Solo si ha habido ediciones nuevas: una ejecución repetida que no
        # añade nada no debe dejar ni un commit (el log queda en Actions).
        if nuevas:
            (DEBUG_DIR / "archivo-last-run.json").write_text(
                json.dumps(DIAG, ensure_ascii=False, indent=2), encoding="utf-8")
        renderizar(archivo_ids=nuevas)
        return

    if not args.render:
        fecha = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
        dia = construir_dia(fecha)
        if dia:
            (DATA_DIR / f"{dia['id']}.json").write_text(
                json.dumps(dia, ensure_ascii=False, indent=2), encoding="utf-8")
            log(f"escrito data/{dia['id']}.json")
        else:
            log("Edición no escrita; se conserva lo publicado.")
        try:
            completar_materia()
        except Exception as exc:                              # noqa: BLE001
            log(f"materia: no se pudo completar ({exc})")
        # Resumen semanal: el pase del lunes congela la semana que acaba de
        # cerrar (y cualquier otra que falte). Los demás pases no hacen nada.
        try:
            import semana
            DIAG["semanas"] = semana.asegurar(fecha, log)
        except Exception as exc:                              # noqa: BLE001
            log(f"semana: no se pudo construir ({exc})")
        DIAG["fin"] = dt.datetime.now(dt.timezone.utc).isoformat()
        (DEBUG_DIR / "last-run.json").write_text(
            json.dumps(DIAG, ensure_ascii=False, indent=2), encoding="utf-8")

    renderizar()


if __name__ == "__main__":
    main()
