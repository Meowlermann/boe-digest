"""PR B «Indexación: provincias, elecciones, investidura y empleo».

Comprueba, sobre el sitio pintado (build.py --render), que:
- las 52 fichas /diputados/provincia-*.html llevan el nombre escrito de la
  provincia en el <title>, el <h1> y la entradilla, y esos tres textos son
  distintos entre provincias;
- cada ficha de provincia lleva arriba lo propio: escaños de la XV y del 29-N,
  los diputados del archivo de la XV y un enlace descriptivo a su página de
  /elecciones/2026/; el aviso común es breve;
- cada página clave recibe un enlace desde una página indexada (portada,
  /diputados/, fichas de provincia, /empleo/ y hubs de grupo);
- los títulos de las fichas /empleo/BOE-A-*.html no se repiten;
- IndexNow también sale en el repintado (publicar.yml) con las páginas clave.
"""
import glob
import itertools
import json
import os
import pathlib
import re
import sys
import unittest
from collections import Counter

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import build  # noqa: E402
import empleo  # noqa: E402

PROVINCIAS = sorted(glob.glob(str(RAIZ / "diputados" / "provincia-*.html")))


def leer(rel):
    return (RAIZ / rel).read_text(encoding="utf-8")


def titulo(h):
    return re.search(r"<title>(.*?)</title>", h, re.S).group(1).strip()


def h1(h):
    return re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S).group(1)).strip()


def entradilla(h):
    m = re.search(r'<p class="entradilla">(.*?)</p>', h, re.S)
    return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else ""


def enlaza(h, ruta):
    return re.search(r'href="(?:\.\./|\./|/)?' + re.escape(ruta.lstrip("/")) + r'(?:#[^"]*)?"', h) is not None


@unittest.skipUnless(len(PROVINCIAS) == 52, "sitio sin pintar (build.py --render)")
class Provincias(unittest.TestCase):
    def test_nombre_en_title_h1_y_entradilla(self):
        import provincias as pv
        nombres = {p["slug"]: p["nombre"] for p in pv.cargar_referencia()["provincias"]}
        vistos = {"t": [], "h": [], "e": []}
        for f in PROVINCIAS:
            slug = os.path.basename(f)[len("provincia-"):-len(".html")]
            nombre = nombres[slug]
            h = leer(f)
            t, cab, ent = titulo(h), h1(h), entradilla(h)
            self.assertIn(nombre, t, f)
            self.assertIn(nombre, cab, f)
            self.assertIn(nombre, ent, f)
            self.assertNotRegex(cab, r"\((?:A|La|Las|Los|Illes)\)|,", f)
            vistos["t"].append(t)
            vistos["h"].append(cab)
            vistos["e"].append(ent)
        for k, xs in vistos.items():
            self.assertEqual(len(set(xs)), 52, k)

    def test_bloque_propio_arriba(self):
        for f in PROVINCIAS:
            slug = os.path.basename(f)[len("provincia-"):-len(".html")]
            h = leer(f)
            self.assertEqual(h.count('<section class="prov-propia"'), 1, f)
            i = h.index('<section class="prov-propia"')
            self.assertLess(i, h.index('<ul class="rejilla-dip">'), f)
            j = h.find('<section class="elec-29n"')
            if j != -1:
                self.assertLess(i, j, f)
            bloque = h[i:h.index("</section>", i)]
            self.assertIn(f'href="/elecciones/2026/{slug}.html"', bloque, f)
            self.assertIn("Candidaturas al Congreso por ", bloque, f)
            self.assertRegex(bloque, r"archivo de la XV Legislatura \(\d+\)", f)
            self.assertIn("Escaños:", bloque, f)
            self.assertIn('href="/investidura/"', bloque, f)
            self.assertNotIn("<table", bloque, f)

    def test_escanos_oficiales(self):
        import elecciones as el
        datos = el.cargar()
        por = {el.circ_congreso(c["circunscripcion"]): c for c in datos["circunscripciones"]}
        import provincias as pv
        nombres = {p["slug"]: p["nombre"] for p in pv.cargar_referencia()["provincias"]}
        inv = {v: k for k, v in nombres.items()}
        for circ, c in por.items():
            slug = build._slug_txt(circ)
            h = leer(f"diputados/provincia-{slug}.html")
            i = h.index('<section class="prov-propia"')
            bloque = h[i:h.index("</section>", i)]
            self.assertIn(f'{c["escanos_anterior"]} en la XV Legislatura y {c["escanos"]} en las '
                          f'elecciones del 29-N de 2026', bloque, circ)
        self.assertTrue(inv)

    def test_aviso_breve(self):
        for f in PROVINCIAS:
            h = leer(f)
            m = re.search(r'<p class="aviso-leg[^"]*".*?</p>', h, re.S)
            self.assertIsNotNone(m, f)
            self.assertIn("aviso-leg-breve", m.group(0), f)
            texto = re.sub(r"<[^>]+>", "", m.group(0))
            self.assertLess(len(texto.split()), 40, f)
            self.assertIn("XV Legislatura (archivo)", texto, f)


@unittest.skipUnless((RAIZ / "index.html").exists() and (RAIZ / "empleo" / "index.html").exists(),
                    "sitio sin pintar (build.py --render)")
class Enlaces(unittest.TestCase):
    def test_hub_elecciones_desde_portada_y_diputados(self):
        self.assertTrue(enlaza(leer("index.html"), "/elecciones/2026/"))
        d = leer("diputados/index.html")
        self.assertTrue(enlaza(d, "/elecciones/2026/"))
        self.assertIn("Elecciones del 29-N: candidaturas al Congreso por provincia", d)

    def test_investidura_desde_paginas_indexadas(self):
        self.assertTrue(enlaza(leer("index.html"), "/investidura/"))
        self.assertTrue(enlaza(leer("diputados/index.html"), "/investidura/"))
        if len(PROVINCIAS) == 52:
            for f in PROVINCIAS:
                self.assertTrue(enlaza(leer(f), "/investidura/"), f)

    def test_elecciones_provincia_desde_ficha_de_diputados(self):
        if len(PROVINCIAS) != 52:
            self.skipTest("sin pintar")
        for f in PROVINCIAS:
            slug = os.path.basename(f)[len("provincia-"):-len(".html")]
            self.assertTrue(enlaza(leer(f), f"/elecciones/2026/{slug}.html"), f)
            self.assertTrue((RAIZ / "elecciones" / "2026" / f"{slug}.html").exists(), slug)

    def test_sueldos_desde_empleo_y_hubs_de_grupo(self):
        self.assertTrue(enlaza(leer("empleo/index.html"), "sueldos-funcionarios.html"))
        hubs = sorted(glob.glob(str(RAIZ / "empleo" / "grupo-*.html")))
        self.assertGreaterEqual(len(hubs), 4)
        for f in hubs:
            h = leer(f)
            self.assertIn('href="sueldos-funcionarios.html">Sueldos de funcionarios por grupo', h, f)


class TitulosEmpleo(unittest.TestCase):
    def test_funcion_desempata(self):
        bases = {"BOE-A-1": "Proceso selectivo", "BOE-A-2": "Proceso selectivo",
                 "BOE-A-3": "Proceso selectivo", "BOE-A-4": "Otra cosa",
                 "BOE-A-5": "Escala X", "BOE-A-6": "Escala X"}
        orgs = {"BOE-A-1": "Universidad de Oviedo", "BOE-A-2": "Universidad de Oviedo",
                "BOE-A-3": "Universidad de León", "BOE-A-5": "Universidad de Oviedo",
                "BOE-A-6": "Universidad de Oviedo"}
        r = empleo.titulos_ficha_unicos(bases, orgs)
        self.assertEqual(r["BOE-A-1"], "Proceso selectivo · Universidad de Oviedo (BOE-A-1)")
        self.assertEqual(r["BOE-A-3"], "Proceso selectivo · Universidad de León")
        self.assertEqual(r["BOE-A-4"], "Otra cosa")
        self.assertEqual(r["BOE-A-5"], "Escala X · Universidad de Oviedo (BOE-A-5)")
        self.assertEqual(len(set(r.values())), len(r))

    def test_titulos_unicos_en_el_sitio(self):
        fs = sorted(glob.glob(str(RAIZ / "empleo" / "BOE-A-*.html")))
        if not fs:
            self.skipTest("sin pintar")
        c = Counter(titulo(leer(f)) for f in fs)
        rep = {k: v for k, v in c.items() if v > 1}
        self.assertEqual(rep, {})
        sm = leer("sitemap-empleo.xml")
        urls = re.findall(r"<loc>https://terceracamara.es/empleo/(BOE-A-[^<]+)</loc>", sm)[:60]
        c60 = Counter(titulo(leer(f"empleo/{u}")) for u in urls)
        self.assertEqual(sum(v for v in c60.values() if v > 1), 0)


class IndexNow(unittest.TestCase):
    def test_workflow_avisa_tambien_en_render(self):
        y = leer(".github/workflows/publicar.yml")
        i = y.index("- name: Lista de IndexNow")
        paso = y[i:y.index("- name:", i + 10)] if "- name:" in y[i + 10:] else y[i:]
        self.assertNotIn("env.MODO != 'render'", paso)
        self.assertIn("steps.subir.outcome == 'success'", paso)

    def test_lista_repintado(self):
        urls = build.lista_indexnow_repintado([])
        for r in ("", "diputados/", "elecciones/2026/", "investidura/", "empleo/",
                  "empleo/sueldos-funcionarios.html"):
            self.assertIn(build.SITE_URL + r, urls)
        self.assertLessEqual(len(urls), build.INDEXNOW_TOPE)
        self.assertEqual(len(urls), len(set(urls)))
        if (RAIZ / "sitemap-prioritario.xml").exists():
            self.assertIn(build.SITE_URL + "diputados/provincia-coruna-a.html", urls)
            self.assertIn(build.SITE_URL + "elecciones/2026/coruna-a.html", urls)
        self.assertTrue(build.REPINTADO or True)


if __name__ == "__main__":
    unittest.main()
