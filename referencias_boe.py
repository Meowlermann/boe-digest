"""Relaciones entre normas según el análisis oficial del BOE. Determinista.

El XML diario del BOE guarda <analisis><referencias> con <anterior referencia>
y <posterior referencia>, cada uno con <palabra> y <texto>. La API de legislación
consolidada usa <id_norma> y <relacion>. Las páginas HTML permitidas por robots.txt
(diario_boe/txt.php y buscar/doc.php) muestran el mismo análisis en #analisis.
"""
from __future__ import annotations

import html
import json
import pathlib
import re
import time
import unicodedata
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup, NavigableString

import robots_boe

URL_XML = "https://www.boe.es/diario_boe/xml.php?id={ident}"
URL_HTML = "https://www.boe.es/buscar/doc.php?id={ident}"
PAUSA = 1.5
MAX_DIARIO = 40
MAX_ADICIONALES = 20
UA = {"User-Agent": "TerceraCamara/1.0 (+https://terceracamara.es)"}
RE_ID = re.compile(r"(?:BOE-[A-Z]-\d{4}-\d+|DOUE-[A-Z]-\d{4}-\d+)")
RE_BOE = re.compile(r"BOE-[A-Z]-\d{4}-\d+")


def limpiar(x) -> str:
    return " ".join(str(x or "").split())


def vacias() -> dict:
    return {"anteriores": [], "posteriores": []}


def materias_de_story(story: dict) -> list[str]:
    """Materias oficiales guardadas con la norma, si las hay."""
    if not isinstance(story, dict):
        return []
    xs = story.get("materias_boe")
    if not isinstance(xs, list):
        refs = story.get("referencias")
        xs = refs.get("materias") if isinstance(refs, dict) else None
    if not isinstance(xs, list):
        return []
    out = []
    for x in xs:
        t = limpiar(x)
        if t and t not in out:
            out.append(t)
    return out


def _clave(x: str) -> str:
    s = unicodedata.normalize("NFD", limpiar(x).casefold())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


# Frases del BOE cuyo nombre incluye palabras en minúscula. Se reconocen por
# prefijo en el HTML, donde la acción y su texto van en la misma línea.
FRASES = (
    "PUBLICA Acuerdo de convalidación", "PUBLICA Acuerdo de derogación",
    "PUBLICA Acuerdo de no convalidación",
    "SE PUBLICA Acuerdo de convalidación", "SE PUBLICA Acuerdo de derogación",
    "SE PUBLICA Acuerdo de no convalidación",
    "CORRECCIÓN de errores", "CORRIGE errores", "CORRIGE error",
    "SE CORRIGEN errores", "SE CORRIGE errores", "SE CORRIGE error",
    "DE CONFORMIDAD con", "EN RELACIÓN con", "EN CUMPLIMIENTO de",
    "EN APLICACIÓN de", "EN VIRTUD de", "DE ACUERDO con",
    "SE DICTA DE CONFORMIDAD", "SE DICTA EN RELACIÓN",
    "SE DICTA EN CUMPLIMIENTO", "SE DICTA EN APLICACIÓN",
    "DEJA SIN EFECTO", "SE DEJA SIN EFECTO",
)

# Acción canónica -> (etiqueta activa, etiqueta pasiva).
ACCIONES = {
    "MODIFICA": ("Modifica", "Se modifica"),
    "DEROGA": ("Deroga", "Se deroga"),
    "PRORROGA": ("Prorroga", "Se prorroga"),
    "CORRIGE": ("Corrige", "Se corrige"),
    "CORRIGE ERRORES": ("Corrige errores", "Se corrigen errores"),
    "DESARROLLA": ("Desarrolla", "Se desarrolla"),
    "COMPLEMENTA": ("Complementa", "Se complementa"),
    "AÑADE": ("Añade", "Se añade"),
    "SUSTITUYE": ("Sustituye", "Se sustituye"),
    "ACTUALIZA": ("Actualiza", "Se actualiza"),
    "SUPRIME": ("Suprime", "Se suprime"),
    "TRANSPONE": ("Transpone", "Se transpone"),
    "APRUEBA": ("Aprueba", "Se aprueba"),
    "AMPLÍA": ("Amplía", "Se amplía"),
    "AMPLIA": ("Amplía", "Se amplía"),
    "SUSPENDE": ("Suspende", "Se suspende"),
    "ANULA": ("Anula", "Se anula"),
    "RESTABLECE": ("Restablece", "Se restablece"),
    "DEJA SIN EFECTO": ("Deja sin efecto", "Se deja sin efecto"),
    "REFUNDE": ("Refunde", "Se refunde"),
    "INCORPORA": ("Incorpora", "Se incorpora"),
    "RECTIFICA": ("Rectifica", "Se rectifica"),
    "CONVALIDA": ("Convalida", "Se convalida"),
    "EXTIENDE": ("Extiende", "Se extiende"),
    "REDUCE": ("Reduce", "Se reduce"),
    "RENUMERA": ("Renumera", "Se renumera"),
    "ADAPTA": ("Adapta", "Se adapta"),
    "LEVANTA": ("Levanta", "Se levanta"),
    "DECLARA": ("Declara", "Se declara"),
    "INTERPRETA": ("Interpreta", "Se interpreta"),
    "PUBLICA ACUERDO DE CONVALIDACIÓN": ("Publica el acuerdo de convalidación", "Se publica el acuerdo de convalidación"),
    "PUBLICA ACUERDO DE DEROGACIÓN": ("Publica el acuerdo de derogación", "Se publica el acuerdo de derogación"),
    "PUBLICA ACUERDO DE NO CONVALIDACIÓN": ("Publica el acuerdo de no convalidación", "Se publica el acuerdo de no convalidación"),
    "PUBLICA": ("Publica", "Se publica"),
}

_ALIAS = {
    "CORRECCION DE ERRORES": "CORRIGE ERRORES",
    "CORRIGE ERRORES": "CORRIGE ERRORES",
    "CORRIGEN ERRORES": "CORRIGE ERRORES",
    "CORRIGE ERROR": "CORRIGE ERRORES",
    "AMPLIA": "AMPLIA",
}
for _a in list(ACCIONES):
    _k = _clave(_a).upper()
    _ALIAS.setdefault(_k, _a)
    # Plurales pasivos habituales: SE MODIFICAN, SE DEROGAN, SE AÑADEN…
    if " " not in _a:
        _ALIAS.setdefault(_k + "N", _a)


def accion(palabra: str) -> str:
    """Acción normalizada: une la forma activa y la pasiva del BOE."""
    k = _clave(palabra).upper().rstrip(":., ")
    if k.startswith("SE "):
        k = k[3:]
    return _ALIAS.get(k, k)


def relevante(palabra: str) -> bool:
    return accion(palabra) in ACCIONES


def etiqueta(palabra: str, posterior: bool = False) -> str:
    a = accion(palabra)
    if a in ACCIONES:
        return ACCIONES[a][1 if posterior else 0]
    p = limpiar(palabra)
    if not p:
        return "Relación indicada por el BOE"
    # Acción desconocida: se conserva el texto del BOE, solo cambia la caja.
    return p[0].upper() + "".join(
        c.lower() if c.isupper() else c for c in p[1:]
    )


def _entrada(referencia, palabra, texto) -> dict | None:
    ref = limpiar(referencia)
    if not RE_ID.fullmatch(ref):
        return None
    return {"referencia": ref, "palabra": limpiar(palabra), "texto": limpiar(texto)}


def _texto_xml(e, nombre: str) -> str:
    x = e.find(nombre)
    return "".join(x.itertext()) if x is not None else ""


def extraer_xml(contenido) -> dict:
    """Extrae anteriores y posteriores del XML oficial. Lanza ValueError si no
    es un documento del BOE, para no guardar un error como lista vacía."""
    try:
        root = contenido if isinstance(contenido, ET.Element) else ET.fromstring(contenido)
    except ET.ParseError as exc:
        raise ValueError(f"XML del BOE ilegible: {exc}") from exc
    if root.tag == "documento":
        analisis = root.find("analisis")
    elif root.tag == "response":
        codigo = root.findtext("status/code")
        if codigo and codigo.strip() != "200":
            raise ValueError(f"la API del BOE respondió {codigo}")
        analisis = root.find("data/analisis")
    elif root.tag == "analisis":
        analisis = root
    else:
        raise ValueError(f"XML del BOE no reconocido: <{root.tag}>")
    out = vacias()
    out["materias"] = materias_xml(analisis)
    if analisis is None:
        return out
    for grupo, singular in (("anteriores", "anterior"), ("posteriores", "posterior")):
        for e in analisis.findall(f"referencias/{grupo}/{singular}"):
            ref = e.get("referencia") or _texto_xml(e, "id_norma") or _texto_xml(e, "referencia")
            palabra = _texto_xml(e, "palabra") or _texto_xml(e, "relacion")
            item = _entrada(ref, palabra, _texto_xml(e, "texto"))
            if item:
                out[grupo].append(item)
    return out


def _separar(texto: str) -> tuple[str, str]:
    """Separa la acción inicial del resto en una referencia del HTML."""
    t = limpiar(texto)
    for frase in sorted(FRASES, key=len, reverse=True):
        if t.casefold().startswith(frase.casefold()):
            resto = t[len(frase):]
            if not resto or resto[0] in " ,:;.(":
                return t[:len(frase)], resto.lstrip(" :")
    tokens = t.split(" ")
    n = 0
    for tok in tokens:
        limpio = tok.rstrip(",:;")
        if not limpio or not re.fullmatch(r"[A-ZÁÉÍÓÚÜÑ]+(?:-[A-ZÁÉÍÓÚÜÑ]+)*", limpio):
            break
        if len(limpio) == 1 and n == 0:
            break
        n += 1
        if limpio != tok:
            break
    if not n:
        return "", t
    palabra = " ".join(tokens[:n]).rstrip(",:;")
    resto = " ".join(tokens[n:])
    return palabra, resto


def _id_enlace(a) -> str:
    href = a.get("href") or ""
    q = parse_qs(urlsplit(href).query).get("id") or []
    for candidato in q + [a.get_text(" ", strip=True)]:
        candidato = limpiar(candidato)
        if RE_ID.fullmatch(candidato):
            return candidato
    return ""


def _texto_propio(li) -> str:
    partes = []
    for c in li.children:
        if getattr(c, "name", None) in ("ul", "ol"):
            continue
        partes.append(str(c) if isinstance(c, NavigableString) else c.get_text())
    return limpiar("".join(partes))


def _quitar_ref(texto: str, ref: str) -> str:
    t = re.sub(r"\s*\(\s*Ref\.?\s*" + re.escape(ref) + r"\s*\)\s*\.?\s*$", "", texto)
    return limpiar(t)


def materias_html(soup) -> list[str]:
    """Materias oficiales del bloque «Análisis» de txt.php o buscar/doc.php:
    el <h5>Materias</h5> y la lista que le sigue. Literales, sin repetir."""
    analisis = soup.find(id="analisis")
    if analisis is None:
        return []
    for h in analisis.find_all("h5"):
        if limpiar(h.get_text()).casefold() != "materias":
            continue
        ul = h.find_next_sibling(["ul", "ol"])
        if ul is None:
            return []
        out = []
        for li in ul.find_all("li", recursive=False):
            t = limpiar(li.get_text(" "))
            if t and t not in out:
                out.append(t)
        return out
    return []


def materias_xml(analisis) -> list[str]:
    if analisis is None:
        return []
    out = []
    for e in analisis.findall("materias/materia"):
        t = limpiar("".join(e.itertext()))
        if t and t not in out:
            out.append(t)
    return out


def extraer_html(contenido, ident: str = "") -> dict:
    """Extrae el análisis de txt.php o buscar/doc.php. Solo lee una de las dos
    vistas de «Referencias posteriores» (por fecha o por contenido)."""
    soup = contenido if isinstance(contenido, BeautifulSoup) else BeautifulSoup(contenido, "html.parser")
    titulo = limpiar(soup.title.get_text()) if soup.title else ""
    if ident and titulo and not titulo.startswith(ident):
        raise ValueError(f"la página del BOE no corresponde a {ident}")
    analisis = soup.find(id="analisis")
    out = vacias()
    if analisis is None:
        if soup.find(id="textoxslt") is not None and (not ident or titulo.startswith(ident)):
            out["materias"] = []
            return out
        raise ValueError("la página del BOE no contiene el documento esperado")
    out["materias"] = materias_html(soup)

    grupo = ""
    for nodo in analisis.children:
        nombre = getattr(nodo, "name", None)
        if not nombre:
            continue
        if nombre == "h5":
            h = limpiar(nodo.get_text()).casefold()
            grupo = {"referencias anteriores": "anteriores",
                     "referencias posteriores": "posteriores"}.get(h, "")
            continue
        if not grupo:
            continue
        clases = nodo.get("class") or []
        if "fuera" in clases:
            continue
        zona = nodo
        paneles = nodo.select(".refpost-panel")
        if paneles:
            zona = nodo.find(id="ver-panel-fecha") or paneles[0]
        if zona.name in ("ul", "ol"):
            raices = [zona]
        else:
            raices = []
            for u in zona.find_all(["ul", "ol"]):
                padre = u.find_parent(["ul", "ol"])
                if padre is None or (padre is not zona and zona not in padre.parents):
                    raices.append(u)
        for raiz in raices:
            for li in raiz.find_all("li", recursive=False):
                _leer_li(li, "", out[grupo])
    return out


def _leer_li(li, heredada: str, salida: list) -> None:
    propio = _texto_propio(li)
    sub = li.find(["ul", "ol"], recursive=False)
    enlaces = [a for a in li.find_all("a", href=True) if a.find_parent("li") is li]
    ids = [_id_enlace(a) for a in enlaces]
    ids = [x for x in ids if x]
    if sub is not None and not ids:
        accion_grupo = propio.rstrip(" :")
        for hijo in sub.find_all("li", recursive=False):
            _leer_li(hijo, limpiar(accion_grupo), salida)
        if not sub.find_all("li"):
            return
    if ids:
        ref = ids[-1]
        texto = _quitar_ref(propio, ref)
        palabra, resto = _separar(texto)
        if heredada:
            # Un elemento agrupado puede traer su propia acción (p. ej. AÑADE
            # dentro de MODIFICA). Si no, hereda la del grupo.
            if not (palabra and (relevante(palabra) or _es_protocolaria(palabra))):
                palabra, resto = heredada, texto
        item = _entrada(ref, palabra, resto)
        if item:
            salida.append(item)
    if sub is not None and ids:
        for hijo in sub.find_all("li", recursive=False):
            _leer_li(hijo, heredada, salida)


def _es_protocolaria(palabra: str) -> bool:
    k = _clave(palabra)
    return k.startswith(("de conformidad", "cita", "en relacion", "en cumplimiento",
                         "en aplicacion", "se dicta", "se cita"))


def extraer(contenido, ident: str = "") -> dict:
    """Detecta XML o HTML y extrae las referencias."""
    if isinstance(contenido, bytes):
        inicio = contenido.lstrip(b"\xef\xbb\xbf \t\r\n")[:200].lower()
    else:
        inicio = str(contenido).lstrip("\ufeff \t\r\n")[:200].lower().encode("utf-8", "ignore")
    if inicio.startswith(b"<?xml") or inicio.startswith(b"<documento") or inicio.startswith(b"<response"):
        root = ET.fromstring(contenido)
        if ident and root.tag == "documento":
            recibido = limpiar(root.findtext("metadatos/identificador"))
            if recibido and recibido != ident:
                raise ValueError(f"el XML del BOE es de {recibido}, no de {ident}")
        return extraer_xml(root)
    return extraer_html(contenido, ident)


class Bloqueo(RuntimeError):
    """El BOE ha denegado o limitado el acceso: se detiene la descarga."""


class Descargador:
    """Descarga con robots.txt vivo, pausas y sin seguir redirecciones a ciegas."""

    def __init__(self, pausa: float = PAUSA, sesion=None, dormir=time.sleep, log=print):
        self.pausa = max(1.0, float(pausa))
        self.sesion = sesion
        self.dormir = dormir
        self.log = log
        self.peticiones = 0
        self.robots_cargado = False

    def _sesion(self):
        if self.sesion is None:
            self.sesion = requests.Session()
            self.sesion.headers.update(UA)
        return self.sesion

    def _pedir(self, url: str):
        if self.peticiones:
            self.dormir(self.pausa)
        self.peticiones += 1
        r = self._sesion().get(url, timeout=45, allow_redirects=False, headers=UA)
        if r.status_code in (401, 403, 429):
            raise Bloqueo(f"{r.status_code} en {url}; se detiene la descarga")
        return r

    def _robots(self) -> None:
        if self.robots_cargado:
            return
        try:
            r = self._pedir(robots_boe.URL_ROBOTS)
            r.raise_for_status()
            robots_boe.cargar(r.text, "robots.txt vivo")
        except Bloqueo:
            raise
        except Exception as exc:  # noqa: BLE001
            self.log(f"robots.txt del BOE no disponible ({exc}); uso el extracto commiteado")
            robots_boe.cargar()
        self.robots_cargado = True

    def __call__(self, ident: str) -> dict:
        if not RE_BOE.fullmatch(ident or ""):
            raise ValueError(f"identificador no válido: {ident}")
        self._robots()
        xml = URL_XML.format(ident=ident)
        url = xml if robots_boe.permitido(xml) else URL_HTML.format(ident=ident)
        if not robots_boe.permitido(url):
            raise ValueError(f"{url} está excluida por el robots.txt del BOE")
        for _ in range(4):
            r = self._pedir(url)
            if r.status_code in (301, 302, 303, 307, 308):
                destino = urljoin(url, r.headers.get("Location", ""))
                p = urlsplit(destino)
                if p.scheme != "https" or p.netloc != "www.boe.es" or not robots_boe.permitido(destino):
                    raise ValueError(f"redirección no permitida desde {url}")
                url = destino
                continue
            r.raise_for_status()
            if r.status_code != 200:
                raise ValueError(f"{r.status_code} en {url}")
            return extraer(r.content, ident)
        raise ValueError(f"demasiadas redirecciones para {ident}")


def lista(story: dict, grupo: str) -> list[dict]:
    refs = story.get("referencias") if isinstance(story, dict) else None
    if not isinstance(refs, dict):
        return []
    xs = refs.get(grupo)
    if not isinstance(xs, list):
        return []
    out = []
    for x in xs:
        if isinstance(x, dict):
            item = _entrada(x.get("referencia"), x.get("palabra"), x.get("texto"))
            if item:
                out.append(item)
    return out


def leer_dias(data_dir: pathlib.Path, log=print) -> list[dict]:
    dias = []
    for f in sorted(pathlib.Path(data_dir).glob("*.json")):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f.name):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                dias.append(d)
        except Exception as exc:  # noqa: BLE001
            log(f"  referencias: {f.name} ilegible: {exc}")
    return dias


def indice(dias: list[dict]) -> dict:
    """Índice de todas las normas guardadas y cruce inverso de sus anteriores."""
    normas: dict[str, dict] = {}
    inversas: dict[str, list[dict]] = {}
    for d in sorted((x for x in dias if isinstance(x, dict)), key=lambda x: str(x.get("id", ""))):
        boe = d.get("boe") or {}
        if not isinstance(boe, dict):
            continue
        fecha = str(boe.get("fechaISO") or d.get("id") or "")
        fuentes = list(boe.get("stories") or []) + list(boe.get("referencias_adicionales") or [])
        for s in fuentes:
            if not isinstance(s, dict):
                continue
            ref = limpiar(s.get("ref"))
            if not RE_BOE.fullmatch(ref):
                continue
            info = normas.setdefault(ref, {"titulo": "", "fecha": fecha, "posteriores": [], "anteriores": []})
            if not info["titulo"] and s.get("titulo_oficial"):
                info["titulo"] = limpiar(s.get("titulo_oficial"))
            info["posteriores"].extend(lista(s, "posteriores"))
            info["anteriores"].extend(lista(s, "anteriores"))
            for a in lista(s, "anteriores"):
                if a["referencia"] == ref:
                    continue
                inversas.setdefault(a["referencia"], []).append({
                    "referencia": ref, "palabra": a["palabra"], "texto": a["texto"],
                    "inversa": True,
                })
    return {"normas": normas, "inversas": inversas}


def _deduplicar(items: list[dict]) -> list[dict]:
    salida: dict[tuple[str, str], dict] = {}
    for x in items:
        k = (x["referencia"], accion(x["palabra"]))
        if k not in salida:
            salida[k] = {**x, "textos": [x["texto"]] if x["texto"] else []}
            continue
        previo = salida[k]
        # Varias referencias directas de la misma norma pueden afectar a
        # artículos distintos: se conservan sus detalles en una sola fila.
        if bool(previo.get("inversa")) == bool(x.get("inversa")) and x["texto"]:
            if x["texto"] not in previo["textos"]:
                previo["textos"].append(x["texto"])
    return list(salida.values())


def relaciones(story: dict, idx: dict) -> dict:
    ref = limpiar(story.get("ref"))
    info = idx.get("normas", {}).get(ref, {})
    posteriores = lista(story, "posteriores") + list(info.get("posteriores") or [])
    posteriores += list(idx.get("inversas", {}).get(ref) or [])
    anteriores = lista(story, "anteriores") + list(info.get("anteriores") or [])
    posteriores = _deduplicar(posteriores)
    anteriores = _deduplicar(anteriores)
    normas = idx.get("normas", {})

    def orden(x):
        f = (normas.get(x["referencia"]) or {}).get("fecha") or ""
        return f

    # Las posteriores conocidas, de la más reciente a la más antigua; las que
    # no tienen fecha guardada conservan el orden del BOE al final.
    posteriores = sorted(posteriores, key=orden, reverse=True)
    return {
        "posteriores": [x for x in posteriores if relevante(x["palabra"])],
        "anteriores": [x for x in anteriores if relevante(x["palabra"])],
        "otras_posteriores": [x for x in posteriores if not relevante(x["palabra"])],
        "otras_anteriores": [x for x in anteriores if not relevante(x["palabra"])],
    }


def _e(x) -> str:
    return html.escape(str(x or ""), quote=True)


def fila_lista(x: dict, posterior: bool, existentes: set[str], normas: dict) -> str:
    ref = x["referencia"]
    oficial = URL_HTML.format(ident=ref)
    lab = etiqueta(x["palabra"], posterior)
    textos = [t.lstrip(" ,:;") for t in x.get("textos") or []]
    textos = [t for t in textos if t]
    # Una referencia inversa describe el cambio desde la otra norma. Se muestra
    # el título oficial de esa norma cuando está guardado.
    titulo = (normas.get(ref) or {}).get("titulo", "")
    partes = [f'<li><strong class="historial-accion">{_e(lab)}</strong>']
    if x.get("inversa"):
        if titulo:
            partes.append(f' <span class="historial-texto">{_e(titulo)}</span>')
        elif textos:
            partes.append(f' <span class="historial-texto">{_e("; ".join(textos))}</span>')
    elif textos:
        partes.append(f' <span class="historial-texto">{_e("; ".join(textos))}</span>')
    if ref in existentes:
        enlaces = (f'<a href="/normas/{_e(ref)}.html">{_e(ref)}</a>'
                   f' · <a href="{_e(oficial)}" rel="noopener">BOE oficial</a>')
    else:
        enlaces = f'<a href="{_e(oficial)}" rel="noopener">{_e(ref)} en el BOE oficial</a>'
    partes.append(f'<span class="historial-enlaces">{enlaces}</span></li>')
    return "".join(partes)


def render(story: dict, idx: dict, existentes: set[str]) -> str:
    rel = relaciones(story, idx)
    if not rel["posteriores"] and not rel["anteriores"]:
        return ""
    normas = idx.get("normas", {})

    def ul(xs, posterior):
        return '<ul class="historial-lista">' + "".join(
            fila_lista(x, posterior, existentes, normas) for x in xs) + "</ul>"

    partes = ['<section class="historial-boe" aria-labelledby="historial-boe-titulo">',
              '<h2 id="historial-boe-titulo">Historial y relaciones en el BOE</h2>']
    if rel["posteriores"]:
        partes += ["<h3>Qué ha pasado después</h3>", ul(rel["posteriores"], True)]
    if rel["anteriores"]:
        partes += ["<h3>Qué modifica o afecta esta norma</h3>", ul(rel["anteriores"], False)]
    otras = len(rel["otras_posteriores"]) + len(rel["otras_anteriores"])
    if otras:
        partes.append(f'<details class="historial-otras"><summary>Otras citas del BOE ({otras})</summary>')
        if rel["otras_posteriores"]:
            partes.append(ul(rel["otras_posteriores"], True))
        if rel["otras_anteriores"]:
            partes.append(ul(rel["otras_anteriores"], False))
        partes.append("</details>")
    partes.append("</section>")
    return "".join(partes)


# Convalidaciones, derogaciones y correcciones que quedan fuera de las 16
# piezas de la edición: se guardan solo sus referencias, sin crear una ficha.
RE_ADICIONAL = re.compile(
    r"acuerdo de (?:convalidaci[oó]n|derogaci[oó]n|no convalidaci[oó]n)"
    r"|^correcci[oó]n de (?:errores|error)",
    re.I,
)
