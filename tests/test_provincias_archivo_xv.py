"""Revisión de las fichas /diputados/provincia-*.html: títulos y descripciones
de archivo de la XV con los escaños del 29-N, nombres naturales y lista plegada."""
import glob
import html
import json
import pathlib
import re
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import build  # noqa: E402
import elecciones as el  # noqa: E402
import provincias as pv  # noqa: E402

PROVINCIAS = sorted(glob.glob(str(RAIZ / "diputados" / "provincia-*.html")))
REF = pv.cargar_referencia()["provincias"]
INVERTIDOS = [p["circunscripcion"] for p in REF if p["circunscripcion"] != p["nombre"]]
PATRON_INVERTIDO = re.compile(r"[\wÀ-ÿ]+ \((?:A|As|O|Os|La|Las|Los|El|Les|Illes)\)")


def gente(n):
    return [{"slug": f"persona-{i}", "nombre": f"Persona {i:02d}", "natural": f"Persona {i:02d}",
             "partido": "Partido B" if i % 3 == 0 else "Partido A", "grupo": ""}
            for i in range(n)]


def meta(h, nombre):
    m = re.search(r'<meta (?:name|property)="' + re.escape(nombre) + r'" content="([^"]*)"', h)
    return html.unescape(m.group(1)) if m else None


class MetaProvincias(unittest.TestCase):
    def setUp(self):
        self.escanos = build._escanos_elecciones()

    def comprobar(self, prov, nombre):
        e16, e15 = self.escanos[prov]
        t, d = build.meta_provincia(prov, gente(e15), self.escanos)
        self.assertEqual((t, d), build.meta_provincia(prov, gente(e15), self.escanos))
        self.assertLessEqual(len(t), 60, t)
        self.assertLessEqual(len(d), 155, d)
        for x in (t, d):
            self.assertIn(nombre, x)
            self.assertIn("XV", x)
            self.assertIn("29-N", x)
            self.assertRegex(x, rf"(?<!\d){e16}(?!\d)")
            self.assertNotIn("…", x)
            self.assertNotIn("...", x)
        self.assertIn("archivo XV", t)
        self.assertTrue(d.startswith("Archivo de la XV Legislatura:"), d)
        self.assertTrue(d.endswith("."), d)
        self.assertIn(f"tenía {e15} ", d)
        self.assertNotRegex(d, r"\b(tiene|tienen|representa|representan|son)\b")
        return t, d

    def test_las_52_con_datos_oficiales(self):
        por_slug = {build._slug_txt(c): c for c in self.escanos}
        self.assertEqual(len(REF), 52)
        self.assertEqual(len(por_slug), 52)
        titulos, descs = set(), set()
        for p in REF:
            t, d = self.comprobar(por_slug[p["slug"]], p["nombre"])
            titulos.add(t)
            descs.add(d)
        self.assertEqual(len(titulos), 52)
        self.assertEqual(len(descs), 52)

    def test_ejemplo_madrid(self):
        e16, e15 = self.escanos["Madrid"]
        t, _d = build.meta_provincia("Madrid", gente(e15), self.escanos)
        self.assertEqual(t, f"Diputados por Madrid: archivo XV y {e16} escaños el 29-N")

    def test_singular_y_recortes(self):
        t, d = build.meta_provincia("Ceuta", gente(1), {"Ceuta": (1, 1)})
        self.assertEqual(t, "Diputado por Ceuta: archivo XV y 1 escaño el 29-N")
        self.assertEqual(d, "Archivo de la XV Legislatura: Ceuta tenía 1 escaño en el Congreso. "
                            "El 29-N eligió 1 diputado. Candidaturas, actividad y votos.")
        for largo in range(5, 36):
            nombre = "Provincia" + "x" * (largo - 9) if largo >= 9 else "A" * largo
            try:
                t, d = build.meta_provincia(nombre, gente(2), {nombre: (3, 2)})
            except ValueError:
                continue
            self.assertIn(nombre, t)
            self.assertIn(nombre, d)
            self.assertIn("archivo XV", t)
            self.assertLessEqual(len(t), 60)
            self.assertLessEqual(len(d), 155)
            self.assertTrue(d.endswith("."))
        largo = "Provincia" + "x" * 100
        with self.assertRaises(ValueError):
            build.meta_provincia(largo, [], {largo: (3, 2)})


class NombresYPlegado(unittest.TestCase):
    def test_tabla_de_nombres(self):
        self.assertEqual(
            {k: build.nombre_circunscripcion(k) for k in
             ("Coruña (A)", "Balears (Illes)", "Rioja (La)", "Palmas (Las)")},
            {"Coruña (A)": "A Coruña", "Balears (Illes)": "Illes Balears",
             "Rioja (La)": "La Rioja", "Palmas (Las)": "Las Palmas"})
        for p in REF:
            circ = p["circunscripcion"]
            g = gente(4)
            t, d = build.meta_provincia(circ, g, {circ: (4, 4)})
            bloque = build._bloque_propio_provincia(circ, p["slug"], g, {circ: (4, 4)})
            todo = html.unescape(" ".join((t, d, bloque)))
            self.assertIn(p["nombre"], todo)
            for inv in INVERTIDOS:
                self.assertNotIn(inv, todo)
            self.assertNotRegex(todo, PATRON_INVERTIDO)

    def test_resumen_por_partidos_y_lista_plegada(self):
        g = gente(37)
        bloque = build._bloque_propio_provincia("Madrid", "madrid", g, {"Madrid": (38, 37)})
        m = re.search(r'<details class="prov-propia-nombres">(.*?)</details>', bloque, re.S)
        self.assertIsNotNone(m)
        self.assertNotIn("<details class=\"prov-propia-nombres\" open", bloque)
        self.assertTrue(m.group(1).startswith("<summary>Ver los 37 diputados</summary>"))
        self.assertLess(bloque.index("por partido:"), bloque.index("<details"))
        esperado = el.reparto_xv(g, build.nombre_grupo)
        # Partido y cifra en un mismo <span> sin saltos, con espacio duro.
        self.assertIn(" · ".join(
            f'<span class="partido-cifra">{p.replace("-", "&#8209;")}&nbsp;{n}</span>'
            for p, n, _ in esperado), bloque[:m.start()])
        self.assertEqual(sum(n for _p, n, _ in esperado), 37)
        self.assertEqual(sorted(re.findall(r'href="(persona-\d+\.html)"', m.group(1))),
                         sorted(f'persona-{i}.html' for i in range(37)))
        self.assertNotRegex(bloque[:m.start()] + bloque[m.end():], r'href="persona-')
        self.assertNotIn("<script", bloque)
        uno = build._bloque_propio_provincia("Ceuta", "ceuta", gente(1), {"Ceuta": (1, 1)})
        self.assertIn("<summary>Ver el diputado</summary>", uno)

    def test_enlaces_en_negrita_sin_subrayado(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        reglas = re.findall(r"\.prov-propia[^{}]*\{([^}]*)\}", css)
        self.assertTrue(any("font-weight:700" in r and "var(--red-ink" in r for r in reglas))
        for r in reglas:
            self.assertNotIn("underline", r)


def textos_pagina(h):
    """Title, metas y resto del HTML: ninguna forma invertida debe quedar."""
    return html.unescape(h)


@unittest.skipUnless(len(PROVINCIAS) == 52, "sitio sin pintar (build.py --render)")
class PaginasPintadas(unittest.TestCase):
    def test_metadatos_nombres_y_plegado_en_el_sitio(self):
        escanos = build._escanos_elecciones()
        por_slug = {build._slug_txt(c): c for c in escanos}
        nombres = {p["slug"]: p["nombre"] for p in REF}
        for f in PROVINCIAS:
            path = pathlib.Path(f)
            slug = path.name[len("provincia-"):-len(".html")]
            h = path.read_text(encoding="utf-8")
            t = html.unescape(re.search(r"<title>(.*?)</title>", h, re.S).group(1).strip())
            d = meta(h, "description")
            esperado = build.meta_provincia(por_slug[slug], [], escanos)
            self.assertEqual((t, d), esperado, f)
            self.assertLessEqual(len(t), 60, f)
            self.assertLessEqual(len(d), 155, f)
            self.assertTrue(d.endswith("."), f)
            self.assertIn(nombres[slug], t)
            self.assertIn(nombres[slug], d)
            for k in ("og:title", "twitter:title"):
                self.assertEqual(meta(h, k), t, (f, k))
            for k in ("og:description", "twitter:description"):
                self.assertEqual(meta(h, k), d, (f, k))
            texto = textos_pagina(h)
            for inv in INVERTIDOS:
                self.assertNotIn(inv, texto, f)
            self.assertIsNone(PATRON_INVERTIDO.search(texto), f)
            i = h.index('<section class="prov-propia"')
            bloque = h[i:h.index("</section>", i)]
            m = re.search(r'<details class="prov-propia-nombres"><summary>.*?</summary><p>(.*?)</p></details>',
                          bloque, re.S)
            self.assertIsNotNone(m, f)
            self.assertLess(bloque.index("por partido:"), m.start(), f)
            abajo = h[h.index('<ul class="rejilla-dip">'):]
            abajo = abajo[:abajo.index("</ul>")]
            self.assertEqual(sorted(re.findall(r'href="([^"]+)"', m.group(1))),
                             sorted(re.findall(r'<li class="dip"><a href="([^"]+)"', abajo)), f)

    def test_sin_nombres_invertidos_en_el_resto_del_parlamento(self):
        rutas = [RAIZ / "index.html", RAIZ / "mapa" / "index.html"]
        for patron in ("diputados/*.html", "rankings/*.html"):
            rutas += [pathlib.Path(f) for f in sorted(glob.glob(str(RAIZ / patron)))]
        for ruta in rutas:
            if not ruta.exists():
                continue
            texto = html.unescape(ruta.read_text(encoding="utf-8"))
            for inv in INVERTIDOS:
                self.assertTrue(inv not in texto, f'{ruta}: {inv}')
        datos = RAIZ / "datos" / "parlamento.json"
        if datos.exists():
            texto = datos.read_text(encoding="utf-8")
            for inv in INVERTIDOS:
                self.assertNotIn(inv, texto)


if __name__ == "__main__":
    unittest.main()
