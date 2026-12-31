#!/usr/bin/env python3
"""Inventario de partida del rediseño «Sala y diario» y comparación determinista.

Genera, a partir de un sitio ya montado (por ejemplo `_site/`, lo que publica
`tools/montar_sitio.py`), un inventario estable de:

  - cada ruta pública HTML, con su familia, title, canonical, meta description,
    tipos de datos estructurados (JSON-LD), directiva robots y número de
    enlaces internos (elementos `<a href>` que apuntan al propio sitio);
  - cada sitemap y su número de URL;
  - los totales.

Después compara ese inventario con la línea base guardada en
`docs/rediseno/inventario-base.json` y falla (código 1) si:

  - se pierde una ruta de la base;
  - cambia o desaparece el title o el canonical de una ruta;
  - una ruta que estaba en un sitemap deja de estarlo;
  - una ruta pasa a llevar `noindex`;

salvo que el cambio esté justificado en
`docs/rediseno/cambios-justificados.json`, con un motivo por entrada.

Las rutas nuevas, los cambios de meta description, de tipos JSON-LD o del
número de enlaces internos se informan, pero no hacen fallar por sí solos
(salvo con `--estricto`, que también falla si bajan los enlaces internos de
una página o el total).

Sin red, sin dependencias fuera de la biblioteca estándar y sin LLM. El
resultado no depende de la fecha ni del orden del sistema de ficheros.

Uso:
    python3 tools/comparar_inventario.py generar --sitio _site --salida docs/rediseno/inventario-base.json
    python3 tools/comparar_inventario.py comparar --sitio _site [--base ...] [--justificados ...] [--estricto]
    python3 tools/comparar_inventario.py comparar --inventario otro.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BASE_POR_DEFECTO = RAIZ / "docs" / "rediseno" / "inventario-base.csv"
JUSTIFICADOS_POR_DEFECTO = RAIZ / "docs" / "rediseno" / "cambios-justificados.json"
DOMINIO = "terceracamara.es"
SITIO = "https://" + DOMINIO + "/"
ESQUEMA = 1
CAMPOS_QUE_FALLAN = ("ruta", "title", "canonical", "sitemap", "noindex")


# ----------------------------------------------------------------- lectura

class _Lector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str | None = None
        self.canonical: str | None = None
        self.description: str | None = None
        self.robots: list[str] = []
        self.enlaces: list[str] = []
        self.jsonld: list[str] = []
        self._en_title = False
        self._title: list[str] = []
        self._en_ld = False
        self._ld: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title" and self.title is None:
            self._en_title = True
            self._title = []
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel and self.canonical is None:
                self.canonical = a.get("href", "").strip()
        elif tag == "meta":
            nombre = a.get("name", "").lower()
            if nombre == "description" and self.description is None:
                self.description = a.get("content", "").strip()
            elif nombre in ("robots", "googlebot"):
                self.robots.append(a.get("content", "").strip())
        elif tag == "a" and "href" in a:
            self.enlaces.append(a["href"].strip())
        elif tag == "script" and a.get("type", "").lower().strip() == "application/ld+json":
            self._en_ld = True
            self._ld = []

    def handle_endtag(self, tag):
        if tag == "title" and self._en_title:
            self._en_title = False
            self.title = re.sub(r"\s+", " ", "".join(self._title)).strip()
        elif tag == "script" and self._en_ld:
            self._en_ld = False
            self.jsonld.append("".join(self._ld))

    def handle_data(self, data):
        if self._en_title:
            self._title.append(data)
        if self._en_ld:
            self._ld.append(data)


def _tipos(obj, salida: set[str]) -> None:
    if isinstance(obj, dict):
        t = obj.get("@type")
        if isinstance(t, str):
            salida.add(t)
        elif isinstance(t, list):
            salida.update(x for x in t if isinstance(x, str))
        for v in obj.values():
            _tipos(v, salida)
    elif isinstance(obj, list):
        for v in obj:
            _tipos(v, salida)


def tipos_jsonld(bloques: list[str]) -> list[str]:
    tipos: set[str] = set()
    for b in bloques:
        try:
            _tipos(json.loads(b), tipos)
        except ValueError:
            tipos.add("(JSON-LD no válido)")
    return sorted(tipos)


def ruta_de_fichero(rel: str) -> str:
    """'normas/index.html' -> '/normas/'; 'index.html' -> '/'; 'x.html' -> '/x.html'."""
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def familia_de(ruta: str) -> str:
    if ruta == "/":
        return "portada"
    partes = ruta.strip("/").split("/")
    if len(partes) == 1:
        if ruta.endswith("/"):
            return partes[0]
        if ruta in ("/404.html",):
            return "error"
        return "raiz"
    return partes[0]


def ruta_de_url(url: str) -> str | None:
    """Ruta interna normalizada de una URL absoluta o relativa al sitio; None si es externa."""
    p = urlsplit(url)
    if p.scheme and p.scheme not in ("http", "https"):
        return None
    if p.netloc and p.netloc.lower() not in (DOMINIO, "www." + DOMINIO):
        return None
    camino = unquote(p.path or "/")
    if not camino.startswith("/"):
        camino = "/" + camino
    return camino


def es_enlace_interno(href: str, ruta_pagina: str) -> bool:
    if not href:
        return False
    p = urlsplit(href)
    if p.scheme and p.scheme not in ("http", "https"):
        return False  # mailto:, tel:, javascript:…
    if p.netloc:
        return p.netloc.lower() in (DOMINIO, "www." + DOMINIO)
    if not p.path:
        return bool(p.fragment) or bool(p.query)  # '#seccion' en la misma página
    return True


def ficheros_html(sitio: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in sitio.rglob("*.html") if p.is_file())


def leer_sitemaps(sitio: pathlib.Path) -> tuple[list[dict], dict[str, list[str]]]:
    """Lista de sitemaps con su recuento y, por ruta, los sitemaps que la incluyen."""
    sitemaps = []
    por_ruta: dict[str, list[str]] = {}
    for f in sorted(sitio.glob("sitemap*.xml")):
        try:
            raiz = ET.parse(f).getroot()
        except ET.ParseError:
            sitemaps.append({"fichero": f.name, "tipo": "no válido", "urls": 0})
            continue
        etiqueta = raiz.tag.rsplit("}", 1)[-1]
        locs = [e.text.strip() for e in raiz.iter() if e.tag.rsplit("}", 1)[-1] == "loc" and e.text]
        tipo = "indice" if etiqueta == "sitemapindex" else "urls"
        sitemaps.append({"fichero": f.name, "tipo": tipo, "urls": len(locs)})
        if tipo == "urls":
            for loc in locs:
                r = ruta_de_url(loc)
                if r is not None:
                    por_ruta.setdefault(r, []).append(f.name)
    return sitemaps, por_ruta


def generar_inventario(sitio: pathlib.Path) -> dict:
    sitio = pathlib.Path(sitio)
    if not sitio.is_dir():
        raise SystemExit(f"No existe la carpeta del sitio: {sitio}")
    sitemaps, en_sitemap = leer_sitemaps(sitio)
    paginas = []
    for f in ficheros_html(sitio):
        rel = f.relative_to(sitio).as_posix()
        ruta = ruta_de_fichero(rel)
        lector = _Lector()
        lector.feed(f.read_text(encoding="utf-8", errors="replace"))
        lector.close()
        internos = sum(1 for h in lector.enlaces if es_enlace_interno(h, ruta))
        robots = ", ".join(lector.robots).lower()
        paginas.append({
            "ruta": ruta,
            "familia": familia_de(ruta),
            "title": lector.title,
            "canonical": lector.canonical,
            "description": lector.description,
            "jsonld": tipos_jsonld(lector.jsonld),
            "noindex": "noindex" in robots,
            "sitemaps": sorted(en_sitemap.get(ruta, [])),
            "enlaces_internos": internos,
        })
    paginas.sort(key=lambda p: p["ruta"])
    familias: dict[str, dict] = {}
    for p in paginas:
        fam = familias.setdefault(p["familia"], {"rutas": 0, "enlaces_internos": 0, "en_sitemap": 0, "noindex": 0})
        fam["rutas"] += 1
        fam["enlaces_internos"] += p["enlaces_internos"]
        fam["en_sitemap"] += 1 if p["sitemaps"] else 0
        fam["noindex"] += 1 if p["noindex"] else 0
    urls_sitemap = sum(s["urls"] for s in sitemaps if s["tipo"] == "urls")
    return {
        "esquema": ESQUEMA,
        "sitio": SITIO,
        "totales": {
            "rutas": len(paginas),
            "rutas_en_sitemap": sum(1 for p in paginas if p["sitemaps"]),
            "rutas_noindex": sum(1 for p in paginas if p["noindex"]),
            "enlaces_internos": sum(p["enlaces_internos"] for p in paginas),
            "sitemaps": len(sitemaps),
            "urls_en_sitemaps": urls_sitemap,
            "urls_distintas_en_sitemaps": len(en_sitemap),
        },
        "familias": dict(sorted(familias.items())),
        "sitemaps": sitemaps,
        "paginas": paginas,
    }


COLUMNAS = ("ruta", "familia", "title", "canonical", "description", "jsonld", "noindex", "sitemaps", "enlaces_internos")


def volcar(inv: dict) -> str:
    """JSON con una página por línea: legible en un diff y más pequeño que el indentado."""
    cabecera = {k: v for k, v in inv.items() if k != "paginas"}
    texto = json.dumps(cabecera, ensure_ascii=False, indent=1, sort_keys=True)
    assert texto.endswith("\n}")
    lineas = [json.dumps(p, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for p in inv["paginas"]]
    return texto[:-2] + ',\n "paginas": [\n  ' + ",\n  ".join(lineas) + "\n ]\n}\n"


def volcar_csv(inv: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNAS)
    for p in inv["paginas"]:
        w.writerow([
            p["ruta"], p["familia"],
            "" if p["title"] is None else p["title"],
            "" if p["canonical"] is None else p["canonical"],
            "" if p["description"] is None else p["description"],
            "|".join(p["jsonld"]),
            "1" if p["noindex"] else "0",
            "|".join(p["sitemaps"]),
            p["enlaces_internos"],
        ])
    return buf.getvalue()


def resumen(inv: dict) -> dict:
    return {k: v for k, v in inv.items() if k != "paginas"}


def escribir_inventario(inv: dict, salida: pathlib.Path) -> list[pathlib.Path]:
    """Escribe el inventario. Con «.csv» escribe además «<nombre>-resumen.json»."""
    salida = pathlib.Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    if salida.suffix == ".csv":
        salida.write_text(volcar_csv(inv), encoding="utf-8")
        r = salida.with_name(salida.stem + "-resumen.json")
        r.write_text(json.dumps(resumen(inv), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return [salida, r]
    salida.write_text(volcar(inv), encoding="utf-8")
    return [salida]


def leer_inventario(ruta: pathlib.Path) -> dict:
    ruta = pathlib.Path(ruta)
    if ruta.suffix != ".csv":
        return json.loads(ruta.read_text(encoding="utf-8"))
    r = ruta.with_name(ruta.stem + "-resumen.json")
    inv = json.loads(r.read_text(encoding="utf-8"))
    paginas = []
    with ruta.open(encoding="utf-8", newline="") as f:
        lector = csv.DictReader(f)
        if tuple(lector.fieldnames or ()) != COLUMNAS:
            raise SystemExit(f"{ruta}: columnas inesperadas: {lector.fieldnames}")
        for fila in lector:
            paginas.append({
                "ruta": fila["ruta"],
                "familia": fila["familia"],
                "title": fila["title"] or None,
                "canonical": fila["canonical"] or None,
                "description": fila["description"] or None,
                "jsonld": [x for x in fila["jsonld"].split("|") if x],
                "noindex": fila["noindex"] == "1",
                "sitemaps": [x for x in fila["sitemaps"].split("|") if x],
                "enlaces_internos": int(fila["enlaces_internos"]),
            })
    inv["paginas"] = paginas
    return inv


# -------------------------------------------------------------- comparación

def cargar_justificados(ruta: pathlib.Path | None) -> list[dict]:
    if ruta is None or not ruta.exists():
        return []
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    cambios = datos.get("cambios", []) if isinstance(datos, dict) else datos
    salida = []
    for i, c in enumerate(cambios):
        if not isinstance(c, dict) or not str(c.get("motivo", "")).strip():
            raise SystemExit(f"{ruta}: la entrada {i} no tiene «motivo».")
        if c.get("campo") not in CAMPOS_QUE_FALLAN:
            raise SystemExit(f"{ruta}: la entrada {i} tiene un «campo» no admitido: {c.get('campo')!r}.")
        if not c.get("ruta"):
            raise SystemExit(f"{ruta}: la entrada {i} no tiene «ruta».")
        salida.append(c)
    return salida


def _justificado(justificados: list[dict], ruta: str, campo: str, despues) -> bool:
    for c in justificados:
        if c["ruta"] != ruta or c["campo"] != campo:
            continue
        if "despues" in c and c["despues"] != despues:
            continue
        return True
    return False


def comparar(base: dict, nuevo: dict, justificados: list[dict], estricto: bool = False) -> dict:
    b = {p["ruta"]: p for p in base["paginas"]}
    n = {p["ruta"]: p for p in nuevo["paginas"]}
    fallos: list[dict] = []
    justificados_usados: list[dict] = []
    avisos: list[str] = []

    def anotar(ruta, campo, antes, despues, texto):
        entrada = {"ruta": ruta, "campo": campo, "antes": antes, "despues": despues, "texto": texto}
        if _justificado(justificados, ruta, campo, despues):
            justificados_usados.append(entrada)
        else:
            fallos.append(entrada)

    for ruta in sorted(b):
        pb = b[ruta]
        pn = n.get(ruta)
        if pn is None:
            anotar(ruta, "ruta", ruta, None, "ruta perdida")
            continue
        for campo in ("title", "canonical"):
            if pb.get(campo) != pn.get(campo):
                anotar(ruta, campo, pb.get(campo), pn.get(campo), f"{campo} cambiado")
        if pb.get("sitemaps") and not pn.get("sitemaps"):
            anotar(ruta, "sitemap", pb.get("sitemaps"), [], "la ruta sale de los sitemaps")
        if not pb.get("noindex") and pn.get("noindex"):
            anotar(ruta, "noindex", False, True, "la ruta pasa a noindex")
        if pb.get("description") != pn.get("description"):
            avisos.append(f"{ruta}: meta description cambiada")
        if pb.get("jsonld") != pn.get("jsonld"):
            avisos.append(f"{ruta}: tipos JSON-LD {pb.get('jsonld')} -> {pn.get('jsonld')}")
        if pn.get("enlaces_internos", 0) < pb.get("enlaces_internos", 0):
            texto = f"{ruta}: enlaces internos {pb.get('enlaces_internos')} -> {pn.get('enlaces_internos')}"
            if estricto:
                fallos.append({"ruta": ruta, "campo": "enlaces_internos", "antes": pb.get("enlaces_internos"),
                               "despues": pn.get("enlaces_internos"), "texto": texto})
            else:
                avisos.append(texto)
    nuevas = sorted(set(n) - set(b))
    tb = base["totales"]["enlaces_internos"]
    tn = nuevo["totales"]["enlaces_internos"]
    if tn < tb:
        texto = f"total de enlaces internos {tb} -> {tn}"
        if estricto:
            fallos.append({"ruta": "*", "campo": "enlaces_internos", "antes": tb, "despues": tn, "texto": texto})
        else:
            avisos.append(texto)
    sb = {s["fichero"] for s in base.get("sitemaps", [])}
    sn = {s["fichero"] for s in nuevo.get("sitemaps", [])}
    for f in sorted(sb - sn):
        avisos.append(f"sitemap perdido: {f}")
    return {"fallos": fallos, "justificados": justificados_usados, "avisos": avisos, "nuevas": nuevas}


def informar(res: dict, nuevo: dict, max_avisos: int = 40) -> None:
    t = nuevo["totales"]
    print(f"Sitio comparado: {t['rutas']} rutas, {t['urls_en_sitemaps']} URL en {t['sitemaps']} sitemaps, "
          f"{t['enlaces_internos']} enlaces internos.")
    print(f"Rutas nuevas: {len(res['nuevas'])}")
    for r in res["nuevas"][:max_avisos]:
        print(f"  + {r}")
    print(f"Cambios justificados: {len(res['justificados'])}")
    for f in res["justificados"]:
        print(f"  ~ {f['ruta']}: {f['texto']} (justificado)")
    print(f"Avisos: {len(res['avisos'])}")
    for a in res["avisos"][:max_avisos]:
        print(f"  ! {a}")
    if len(res["avisos"]) > max_avisos:
        print(f"  … y {len(res['avisos']) - max_avisos} avisos más")
    print(f"Fallos: {len(res['fallos'])}")
    for f in res["fallos"]:
        print(f"  x {f['ruta']}: {f['texto']}: {f['antes']!r} -> {f['despues']!r}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inventario de rutas del sitio y comparación con la línea base.")
    sub = ap.add_subparsers(dest="orden", required=True)
    g = sub.add_parser("generar", help="escribe el inventario de un sitio")
    g.add_argument("--sitio", default="_site")
    g.add_argument("--salida", required=True)
    g.add_argument("--datos-commit", help="commit de la rama datos usado para generar el sitio")
    g.add_argument("--codigo-commit", help="commit del código usado para generar el sitio")
    c = sub.add_parser("comparar", help="compara un sitio (o un inventario) con la línea base")
    c.add_argument("--sitio", default="_site")
    c.add_argument("--inventario", help="inventario ya generado, en vez de leer --sitio")
    c.add_argument("--base", default=str(BASE_POR_DEFECTO))
    c.add_argument("--justificados", default=str(JUSTIFICADOS_POR_DEFECTO))
    c.add_argument("--estricto", action="store_true", help="falla también si bajan los enlaces internos")
    c.add_argument("--guardar", help="guarda el inventario generado del sitio comparado")
    args = ap.parse_args(argv)

    if args.orden == "generar":
        for valor in (args.datos_commit, args.codigo_commit):
            if valor is not None and not re.fullmatch(r"[0-9a-f]{40}", valor):
                ap.error("el commit debe ser un SHA completo de 40 caracteres hexadecimales")
        inv = generar_inventario(pathlib.Path(args.sitio))
        if args.datos_commit or args.codigo_commit:
            inv["origen"] = {}
            if args.datos_commit:
                inv["origen"]["datos_commit"] = args.datos_commit
            if args.codigo_commit:
                inv["origen"]["codigo_commit"] = args.codigo_commit
        escritos = escribir_inventario(inv, pathlib.Path(args.salida))
        t = inv["totales"]
        print(f"Inventario escrito en {', '.join(str(e) for e in escritos)}: {t['rutas']} rutas, {t['urls_en_sitemaps']} URL en "
              f"{t['sitemaps']} sitemaps, {t['enlaces_internos']} enlaces internos.")
        return 0

    base = leer_inventario(pathlib.Path(args.base))
    if args.inventario:
        nuevo = leer_inventario(pathlib.Path(args.inventario))
    else:
        nuevo = generar_inventario(pathlib.Path(args.sitio))
    if args.guardar:
        escribir_inventario(nuevo, pathlib.Path(args.guardar))
    just = cargar_justificados(pathlib.Path(args.justificados) if args.justificados else None)
    res = comparar(base, nuevo, just, estricto=args.estricto)
    informar(res, nuevo)
    return 1 if res["fallos"] else 0


if __name__ == "__main__":
    sys.exit(main())
