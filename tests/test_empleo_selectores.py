"""UX-2 (3): selectores de provincia y organismo arriba en /empleo/.
Son <details> con enlaces (funcionan sin JS) y van antes del listado. Sin red."""
import pathlib
import re
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import empleo as em  # noqa: E402
from test_empleo import TestPaginas, h_prueba  # noqa: E402


class TestSelectores(unittest.TestCase):
    setUp = TestPaginas.setUp
    tearDown = TestPaginas.tearDown

    def _cuerpo(self):
        h, _ = h_prueba(self.carpeta)
        em.generar_paginas(h, self.estado)
        return next(l for l in (self.carpeta / "index.html").read_text(encoding="utf-8").splitlines()
                    if l.startswith("CUERPO="))

    def test_antes_del_listado_y_sin_js(self):
        # PR-E1: accesos a provincias visibles (fuera de <details>) antes del listado.
        c = self._cuerpo()
        self.assertNotIn('<nav id="filtros"', c)
        bloque = c[c.index('<section aria-labelledby="provincias">'):]
        bloque = bloque[:bloque.index("</section>")]
        self.assertNotIn("<details", bloque)
        self.assertLess(c.index('id="provincias"'), c.index('<h2 id="t-'))
        self.assertIn('href="/empleo/provincias.html"', bloque)
        self.assertIn('href="/empleo/organismos.html"', bloque)
        self.assertIn('href="/empleo/index.xml"', bloque)

    def test_enlazan_a_todas_las_paginas_existentes(self):
        self._cuerpo()
        enl = set()
        for n in ("provincias.html", "organismos.html"):
            cu = next(l for l in (self.carpeta / n).read_text(encoding="utf-8").splitlines()
                      if l.startswith("CUERPO="))
            enl |= set(re.findall(r'href="([^"]+\.html)"', cu))
        # PR-E2: las fichas BOE-A-*.html se enlazan desde las listas, no desde estos índices.
        paginas = {p.name for p in self.carpeta.glob("*.html") if not p.name.startswith(("BOE-A-", "grupo-", "ambito-"))} - {"index.html", "provincias.html", "organismos.html",
                   "sueldos-funcionarios.html"}  # PR-E3: guía estática, enlazada desde /empleo/
        self.assertEqual(enl, paginas)

    def test_sin_datos_sin_selectores(self):
        self.assertEqual(em.selectores([], []), "")


class TestCSS(unittest.TestCase):
    def test_panel_ancho_no_desborda_en_la_franja_intermedia(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertIn(".em-filtros", css)
        self.assertRegex(css, r"@media \(min-width:721px\) and \(max-width:1240px\)\{[^}]*\.nav-pilares\{ position:relative; \}")

if __name__ == "__main__":
    unittest.main()
